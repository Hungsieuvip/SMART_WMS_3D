"""Structured Cycle Counting & Inventory Record Accuracy (IRA) service (M1 ENH-B.3)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.api.dependencies.auth import CurrentUser, enforce_maker_checker, enforce_warehouse_scope
from app.api.dependencies.pagination import PaginationParams
from app.application.services.audit_helper import append_audit_log
from app.application.services.batch_inventory_service import lock_stocks_canonical
from app.application.services.scan_service import enforce_operational_scan_proof
from app.domain.exceptions import (
    BadRequestException,
    ConflictException,
    InvalidStateTransitionException,
    NotFoundException,
)
from app.infrastructure.db.models import (
    Batch,
    BatchEvent,
    CycleCountLine,
    CycleCountPlan,
    CycleCountSession,
    InventoryAdjustment,
    InventoryStock,
    Product,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
)
from app.infrastructure.websocket.connection_manager import ws_manager

_DEFAULT_TOL_PCT = Decimal("1.00")
_DEFAULT_TOL_VND = Decimal("500000.00")


def _ser_plan(p: CycleCountPlan) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "plan_code": p.plan_code,
        "warehouse_id": str(p.warehouse_id),
        "warehouse_code": p.warehouse.code if p.warehouse else None,
        "name": p.name,
        "strategy": p.strategy,
        "abc_cadence_days": p.abc_cadence_days,
        "blind_count": p.blind_count,
        "variance_tolerance_pct": str(p.variance_tolerance_pct),
        "variance_tolerance_vnd": str(p.variance_tolerance_vnd),
        "is_active": p.is_active,
        "created_at": p.created_at.isoformat(),
    }


def _compute_ira(
    lines: list[CycleCountLine],
    tol_pct: Decimal,
    tol_vnd: Decimal,
) -> dict[str, Any]:
    total = len(lines)
    counted = [ln for ln in lines if ln.final_counted_qty is not None]
    exact_matches = sum(1 for ln in counted if ln.final_counted_qty == ln.system_qty_snapshot)
    tol_matches = 0
    for ln in counted:
        assert ln.final_counted_qty is not None
        diff = abs(ln.final_counted_qty - ln.system_qty_snapshot)
        pct = (diff / ln.system_qty_snapshot * Decimal("100")) if ln.system_qty_snapshot > 0 else (
            Decimal("0") if diff == 0 else Decimal("100")
        )
        val = abs(ln.variance_value_vnd or Decimal("0"))
        if diff == 0 or (pct <= tol_pct and val <= tol_vnd):
            tol_matches += 1
    denom = len(counted)
    return {
        "total_lines": total,
        "counted_lines": denom,
        "exact_match_lines": exact_matches,
        "tolerance_match_lines": tol_matches,
        "recount_required_lines": sum(1 for ln in lines if ln.status == "RECOUNT_REQUIRED"),
        "ira_exact_pct": round((exact_matches / denom) * 100, 2) if denom > 0 else None,
        "ira_tolerance_pct": round((tol_matches / denom) * 100, 2) if denom > 0 else None,
    }


async def list_plans(
    session: AsyncSession,
    *,
    pagination: PaginationParams,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    is_active: bool | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(CycleCountPlan).options(joinedload(CycleCountPlan.warehouse))
    cstmt = select(func.count()).select_from(CycleCountPlan)
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(CycleCountPlan.warehouse_id.in_(scoped_warehouse_ids))
        cstmt = cstmt.where(CycleCountPlan.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(CycleCountPlan.warehouse_id == warehouse_id)
        cstmt = cstmt.where(CycleCountPlan.warehouse_id == warehouse_id)
    if is_active is not None:
        stmt = stmt.where(CycleCountPlan.is_active.is_(is_active))
        cstmt = cstmt.where(CycleCountPlan.is_active.is_(is_active))
    if pagination.search:
        pat = f"%{pagination.search}%"
        stmt = stmt.where(CycleCountPlan.name.ilike(pat) | CycleCountPlan.plan_code.ilike(pat))
        cstmt = cstmt.where(CycleCountPlan.name.ilike(pat) | CycleCountPlan.plan_code.ilike(pat))
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(CycleCountPlan.created_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    return [_ser_plan(p) for p in rows], total


async def create_plan(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    data: dict[str, Any],
) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["warehouse_id"])
    wh = await session.get(Warehouse, data["warehouse_id"])
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")
    code = f"CCP-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    plan = CycleCountPlan(
        plan_code=code,
        warehouse_id=wh.id,
        name=data["name"],
        strategy=data["strategy"],
        abc_cadence_days=data.get("abc_cadence_days") or {"A": 30, "B": 60, "C": 180},
        blind_count=bool(data.get("blind_count", True)),
        variance_tolerance_pct=Decimal(str(data.get("variance_tolerance_pct", "1.00"))),
        variance_tolerance_vnd=Decimal(str(data.get("variance_tolerance_vnd", "500000.00"))),
        is_active=True,
        created_by=actor.id,
    )
    session.add(plan)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="cycle_count_plans",
        entity_id=plan.id,
        new_values={"plan_code": code, "strategy": plan.strategy, "warehouse_id": str(wh.id)},
    )
    await session.commit()
    plan.warehouse = wh
    return _ser_plan(plan)


async def list_sessions(
    session: AsyncSession,
    *,
    pagination: PaginationParams,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    status_filter: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(CycleCountSession)
        .options(
            joinedload(CycleCountSession.warehouse),
            joinedload(CycleCountSession.plan),
            selectinload(CycleCountSession.lines),
        )
    )
    cstmt = select(func.count()).select_from(CycleCountSession)
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(CycleCountSession.warehouse_id.in_(scoped_warehouse_ids))
        cstmt = cstmt.where(CycleCountSession.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(CycleCountSession.warehouse_id == warehouse_id)
        cstmt = cstmt.where(CycleCountSession.warehouse_id == warehouse_id)
    if status_filter:
        stmt = stmt.where(CycleCountSession.status == status_filter)
        cstmt = cstmt.where(CycleCountSession.status == status_filter)
    if pagination.search:
        pat = f"%{pagination.search}%"
        stmt = stmt.where(CycleCountSession.session_code.ilike(pat))
        cstmt = cstmt.where(CycleCountSession.session_code.ilike(pat))
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(CycleCountSession.created_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = []
    for cc in rows:
        tol_pct = cc.plan.variance_tolerance_pct if cc.plan else _DEFAULT_TOL_PCT
        tol_vnd = cc.plan.variance_tolerance_vnd if cc.plan else _DEFAULT_TOL_VND
        ira = _compute_ira(cc.lines, tol_pct, tol_vnd)
        data.append(
            {
                "id": str(cc.id),
                "session_code": cc.session_code,
                "plan_id": str(cc.plan_id) if cc.plan_id else None,
                "plan_name": cc.plan.name if cc.plan else None,
                "warehouse_id": str(cc.warehouse_id),
                "warehouse_code": cc.warehouse.code if cc.warehouse else None,
                "status": cc.status,
                "blind_count": cc.blind_count,
                "freeze_bins": cc.freeze_bins,
                "assigned_to": str(cc.assigned_to) if cc.assigned_to else None,
                "created_by": str(cc.created_by),
                "started_at": cc.started_at.isoformat() if cc.started_at else None,
                "completed_at": cc.completed_at.isoformat() if cc.completed_at else None,
                "created_at": cc.created_at.isoformat(),
                "total_lines": ira["total_lines"],
                "counted_lines": ira["counted_lines"],
                "recount_required_lines": ira["recount_required_lines"],
                "ira_exact_pct": ira["ira_exact_pct"] if cc.status in ("PENDING_APPROVAL", "COMPLETED") else None,
                "ira_tolerance_pct": ira["ira_tolerance_pct"] if cc.status in ("PENDING_APPROVAL", "COMPLETED") else None,
            }
        )
    return data, total


async def create_session(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    data: dict[str, Any],
) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["warehouse_id"])
    wh = await session.get(Warehouse, data["warehouse_id"])
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")

    plan: CycleCountPlan | None = None
    if data.get("plan_id"):
        plan = await session.get(CycleCountPlan, data["plan_id"])
        if not plan or plan.warehouse_id != wh.id:
            raise NotFoundException("Không tìm thấy kế hoạch kiểm kê thuộc kho đã chọn.")

    blind_count = data["blind_count"] if data.get("blind_count") is not None else (plan.blind_count if plan else True)
    freeze_bins = bool(data.get("freeze_bins", False))
    max_lines = int(data.get("max_lines") or 30)

    stk_stmt = (
        select(InventoryStock)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
        .join(Product, Product.id == InventoryStock.product_id)
        .where(InventoryStock.warehouse_id == wh.id)
    )

    strategy = plan.strategy if plan else None
    if data.get("zone_id"):
        stk_stmt = (
            stk_stmt.join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
            .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
            .where(WarehouseRack.zone_id == data["zone_id"])
        )
    if data.get("bin_ids"):
        stk_stmt = stk_stmt.where(InventoryStock.bin_id.in_(data["bin_ids"]))
    if data.get("product_ids"):
        stk_stmt = stk_stmt.where(InventoryStock.product_id.in_(data["product_ids"]))
    if data.get("abc_classes"):
        stk_stmt = stk_stmt.where(Product.abc_class.in_(data["abc_classes"]))
    elif strategy == "ABC_ROTATION" and not data.get("bin_ids") and not data.get("product_ids"):
        stk_stmt = stk_stmt.where(Product.abc_class == "A")

    if strategy == "ZERO_BALANCE":
        stk_stmt = stk_stmt.order_by(InventoryStock.qty_on_hand.asc(), WarehouseBin.code.asc())
    elif strategy == "RANDOM":
        stk_stmt = stk_stmt.where(InventoryStock.qty_on_hand > 0).order_by(func.random())
    else:
        stk_stmt = stk_stmt.where(InventoryStock.qty_on_hand > 0).order_by(
            Product.abc_class.asc(), WarehouseBin.code.asc()
        )

    stocks = (await session.execute(stk_stmt.limit(max_lines))).scalars().all()
    if not stocks:
        raise BadRequestException("Không có dòng tồn kho nào khớp phạm vi kiểm kê đã chọn.")

    code = f"CCS-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    cc = CycleCountSession(
        session_code=code,
        plan_id=plan.id if plan else None,
        warehouse_id=wh.id,
        status="DRAFT",
        blind_count=blind_count,
        freeze_bins=freeze_bins,
        assigned_to=data.get("assigned_to"),
        created_by=actor.id,
        notes=data.get("notes"),
    )
    session.add(cc)
    await session.flush()

    seen_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for stk in stocks:
        pair = (stk.bin_id, stk.batch_id)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        session.add(
            CycleCountLine(
                session_id=cc.id,
                bin_id=stk.bin_id,
                batch_id=stk.batch_id,
                product_id=stk.product_id,
                system_qty_snapshot=stk.qty_on_hand,
                status="PENDING",
            )
        )

    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="cycle_count_sessions",
        entity_id=cc.id,
        new_values={"session_code": code, "lines_count": len(seen_pairs), "blind_count": blind_count},
    )
    await session.commit()
    return await get_session_detail(session, actor=actor, session_id=cc.id)


async def get_session_detail(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    cc = await session.scalar(
        select(CycleCountSession)
        .where(CycleCountSession.id == session_id)
        .options(
            joinedload(CycleCountSession.warehouse),
            joinedload(CycleCountSession.plan),
            selectinload(CycleCountSession.lines).joinedload(CycleCountLine.bin),
            selectinload(CycleCountSession.lines).joinedload(CycleCountLine.batch),
            selectinload(CycleCountSession.lines).joinedload(CycleCountLine.product),
        )
        .execution_options(populate_existing=True)
    )
    if not cc:
        raise NotFoundException("Không tìm thấy phiên kiểm kê.")
    enforce_warehouse_scope(actor, cc.warehouse_id)

    # Blind-count secrecy: redact system_qty & variance from counter roles while session is active
    hide_system = (
        cc.blind_count
        and cc.status in ("DRAFT", "IN_PROGRESS", "RECOUNT_REQUIRED")
        and ("inventory:adjust_approve" not in actor.permissions)
    )
    tol_pct = cc.plan.variance_tolerance_pct if cc.plan else _DEFAULT_TOL_PCT
    tol_vnd = cc.plan.variance_tolerance_vnd if cc.plan else _DEFAULT_TOL_VND
    ira = _compute_ira(cc.lines, tol_pct, tol_vnd)

    lines_out = []
    for ln in sorted(cc.lines, key=lambda x: (x.bin.code if x.bin else "", x.batch.batch_code if x.batch else "")):
        lines_out.append(
            {
                "id": str(ln.id),
                "bin_id": str(ln.bin_id),
                "bin_code": ln.bin.code if ln.bin else None,
                "bin_qr_token": ln.bin.location_qr_token if ln.bin else None,
                "batch_id": str(ln.batch_id),
                "batch_code": ln.batch.batch_code if ln.batch else None,
                "product_id": str(ln.product_id),
                "sku": ln.product.sku if ln.product else None,
                "product_name": ln.product.name if ln.product else None,
                "system_qty_snapshot": None if hide_system else str(ln.system_qty_snapshot),
                "counted_qty": str(ln.counted_qty) if ln.counted_qty is not None else None,
                "recount_qty": str(ln.recount_qty) if ln.recount_qty is not None else None,
                "final_counted_qty": str(ln.final_counted_qty) if ln.final_counted_qty is not None else None,
                "variance_qty": None if hide_system else (str(ln.variance_qty) if ln.variance_qty is not None else None),
                "variance_value_vnd": (
                    None if hide_system else (str(ln.variance_value_vnd) if ln.variance_value_vnd is not None else None)
                ),
                "status": ln.status,
                "counted_by": str(ln.counted_by) if ln.counted_by else None,
                "recounted_by": str(ln.recounted_by) if ln.recounted_by else None,
                "verified_by_scan": ln.verified_by_scan,
                "adjustment_id": str(ln.adjustment_id) if ln.adjustment_id else None,
            }
        )

    return {
        "id": str(cc.id),
        "session_code": cc.session_code,
        "plan_id": str(cc.plan_id) if cc.plan_id else None,
        "plan_name": cc.plan.name if cc.plan else None,
        "warehouse_id": str(cc.warehouse_id),
        "warehouse_code": cc.warehouse.code if cc.warehouse else None,
        "status": cc.status,
        "blind_count": cc.blind_count,
        "blind_redacted": hide_system,
        "freeze_bins": cc.freeze_bins,
        "assigned_to": str(cc.assigned_to) if cc.assigned_to else None,
        "created_by": str(cc.created_by),
        "approved_by": str(cc.approved_by) if cc.approved_by else None,
        "started_at": cc.started_at.isoformat() if cc.started_at else None,
        "completed_at": cc.completed_at.isoformat() if cc.completed_at else None,
        "notes": cc.notes,
        "row_version": cc.row_version,
        "ira": {
            "total_lines": ira["total_lines"],
            "counted_lines": ira["counted_lines"],
            "recount_required_lines": ira["recount_required_lines"],
            "exact_match_lines": None if hide_system else ira["exact_match_lines"],
            "tolerance_match_lines": None if hide_system else ira["tolerance_match_lines"],
            "ira_exact_pct": None if hide_system else ira["ira_exact_pct"],
            "ira_tolerance_pct": None if hide_system else ira["ira_tolerance_pct"],
        },
        "lines": lines_out,
    }


async def start_session(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    cc = await session.scalar(
        select(CycleCountSession)
        .where(CycleCountSession.id == session_id)
        .options(selectinload(CycleCountSession.lines))
        .with_for_update(of=CycleCountSession)
        .execution_options(populate_existing=True)
    )
    if not cc:
        raise NotFoundException("Không tìm thấy phiên kiểm kê.")
    enforce_warehouse_scope(actor, cc.warehouse_id)
    if cc.status != "DRAFT":
        raise InvalidStateTransitionException(f"Chỉ bắt đầu được phiên kiểm kê ở trạng thái DRAFT (hiện tại: {cc.status}).")

    # Lock Bins -> Stocks in canonical global lock order and refresh live snapshot
    bin_ids = sorted({ln.bin_id for ln in cc.lines}, key=str)
    bins = (
        (
            await session.execute(
                select(WarehouseBin).where(WarehouseBin.id.in_(bin_ids)).order_by(WarehouseBin.id.asc()).with_for_update()
            )
        )
        .scalars()
        .all()
    )
    if cc.freeze_bins:
        for bn in bins:
            if bn.status in ("ACTIVE", "FULL"):
                bn.status = "BLOCKED"

    locked = await lock_stocks_canonical(session, [(ln.bin_id, ln.batch_id) for ln in cc.lines])
    for ln in cc.lines:
        stk = locked.get((ln.bin_id, ln.batch_id))
        ln.system_qty_snapshot = stk.qty_on_hand if stk else Decimal("0")

    cc.status = "IN_PROGRESS"
    cc.started_at = datetime.now(UTC)
    cc.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="START",
        entity_type="cycle_count_sessions",
        entity_id=cc.id,
        new_values={"status": "IN_PROGRESS", "freeze_bins": cc.freeze_bins},
    )
    await session.commit()
    return await get_session_detail(session, actor=actor, session_id=cc.id)


async def submit_line_count(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    session_id: uuid.UUID,
    line_id: uuid.UUID,
    counted_qty: Decimal,
    scan_proof: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cc = await session.scalar(
        select(CycleCountSession)
        .where(CycleCountSession.id == session_id)
        .options(joinedload(CycleCountSession.plan), selectinload(CycleCountSession.lines))
        .with_for_update(of=CycleCountSession)
        .execution_options(populate_existing=True)
    )
    if not cc:
        raise NotFoundException("Không tìm thấy phiên kiểm kê.")
    enforce_warehouse_scope(actor, cc.warehouse_id)
    if cc.status not in ("IN_PROGRESS", "RECOUNT_REQUIRED"):
        raise InvalidStateTransitionException(f"Không thể ghi nhận kiểm đếm khi phiên ở trạng thái {cc.status}.")

    line = next((ln for ln in cc.lines if ln.id == line_id), None)
    if line is None:
        raise NotFoundException("Không tìm thấy dòng kiểm kê.")
    if line.status != "PENDING":
        raise InvalidStateTransitionException(f"Dòng kiểm kê này đã ở trạng thái {line.status}.")

    scan_ok = await enforce_operational_scan_proof(
        session,
        actor=actor,
        warehouse_id=cc.warehouse_id,
        operation_type="CYCLE_COUNT",
        reference_type="CYCLE_COUNT_LINE",
        reference_id=line.id,
        scan_proof=scan_proof,
        expected_bin_id=line.bin_id,
        expected_batch_id=line.batch_id,
    )

    batch = await session.get(Batch, line.batch_id)
    unit_cost = batch.unit_cost if batch else Decimal("0")
    tol_pct = cc.plan.variance_tolerance_pct if cc.plan else _DEFAULT_TOL_PCT
    tol_vnd = cc.plan.variance_tolerance_vnd if cc.plan else _DEFAULT_TOL_VND

    variance_qty = counted_qty - line.system_qty_snapshot
    variance_vnd = (variance_qty * unit_cost).quantize(Decimal("0.01"))
    abs_pct = (
        (abs(variance_qty) / line.system_qty_snapshot * Decimal("100"))
        if line.system_qty_snapshot > 0
        else (Decimal("0") if variance_qty == 0 else Decimal("100"))
    )

    now = datetime.now(UTC)
    line.counted_qty = counted_qty
    line.variance_qty = variance_qty
    line.variance_value_vnd = variance_vnd
    line.counted_by = actor.id
    line.counted_at = now
    if scan_ok:
        line.verified_by_scan = True

    if variance_qty == 0:
        line.status = "MATCHED"
        line.final_counted_qty = counted_qty
    elif abs_pct > tol_pct or abs(variance_vnd) > tol_vnd:
        line.status = "RECOUNT_REQUIRED"
        cc.status = "RECOUNT_REQUIRED"
    else:
        line.status = "COUNTED"
        line.final_counted_qty = counted_qty

    if all(ln.status in ("MATCHED", "COUNTED", "APPROVED") for ln in cc.lines):
        cc.status = "PENDING_APPROVAL"
    cc.row_version += 1

    append_audit_log(
        session,
        actor=actor,
        action="COUNT_SUBMIT",
        entity_type="cycle_count_lines",
        entity_id=line.id,
        new_values={"counted_qty": str(counted_qty), "line_status": line.status, "verified_by_scan": line.verified_by_scan},
    )
    await session.commit()
    return {
        "line_id": str(line.id),
        "line_status": line.status,
        "session_status": cc.status,
        "verified_by_scan": line.verified_by_scan,
        "recount_required": line.status == "RECOUNT_REQUIRED",
    }


async def submit_line_recount(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    session_id: uuid.UUID,
    line_id: uuid.UUID,
    recount_qty: Decimal,
    scan_proof: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cc = await session.scalar(
        select(CycleCountSession)
        .where(CycleCountSession.id == session_id)
        .options(selectinload(CycleCountSession.lines))
        .with_for_update(of=CycleCountSession)
        .execution_options(populate_existing=True)
    )
    if not cc:
        raise NotFoundException("Không tìm thấy phiên kiểm kê.")
    enforce_warehouse_scope(actor, cc.warehouse_id)
    if cc.status not in ("IN_PROGRESS", "RECOUNT_REQUIRED"):
        raise InvalidStateTransitionException(f"Không thể kiểm đếm lại ở trạng thái {cc.status}.")

    line = next((ln for ln in cc.lines if ln.id == line_id), None)
    if line is None:
        raise NotFoundException("Không tìm thấy dòng kiểm kê.")
    if line.status != "RECOUNT_REQUIRED":
        raise InvalidStateTransitionException(f"Dòng kiểm kê không yêu cầu đếm lại (trạng thái: {line.status}).")

    # Independent 2nd counter rule (unless SUPER_ADMIN emergency override)
    if line.counted_by == actor.id and not actor.is_super_admin:
        raise ConflictException(
            "Người kiểm đếm lại (Recount) phải khác nhân sự đã kiểm đếm lần 1.",
            code="RECOUNT_SAME_COUNTER",
        )

    scan_ok = await enforce_operational_scan_proof(
        session,
        actor=actor,
        warehouse_id=cc.warehouse_id,
        operation_type="CYCLE_COUNT",
        reference_type="CYCLE_COUNT_LINE",
        reference_id=line.id,
        scan_proof=scan_proof,
        expected_bin_id=line.bin_id,
        expected_batch_id=line.batch_id,
    )

    batch = await session.get(Batch, line.batch_id)
    unit_cost = batch.unit_cost if batch else Decimal("0")
    variance_qty = recount_qty - line.system_qty_snapshot
    variance_vnd = (variance_qty * unit_cost).quantize(Decimal("0.01"))

    line.recount_qty = recount_qty
    line.final_counted_qty = recount_qty
    line.variance_qty = variance_qty
    line.variance_value_vnd = variance_vnd
    line.recounted_by = actor.id
    line.recounted_at = datetime.now(UTC)
    if scan_ok:
        line.verified_by_scan = True
    line.status = "MATCHED" if variance_qty == 0 else "COUNTED"

    if all(ln.status in ("MATCHED", "COUNTED", "APPROVED") for ln in cc.lines):
        cc.status = "PENDING_APPROVAL"
    elif not any(ln.status == "RECOUNT_REQUIRED" for ln in cc.lines):
        cc.status = "IN_PROGRESS"
    cc.row_version += 1

    append_audit_log(
        session,
        actor=actor,
        action="RECOUNT_SUBMIT",
        entity_type="cycle_count_lines",
        entity_id=line.id,
        new_values={"recount_qty": str(recount_qty), "line_status": line.status, "verified_by_scan": line.verified_by_scan},
    )
    await session.commit()
    return {
        "line_id": str(line.id),
        "line_status": line.status,
        "session_status": cc.status,
        "verified_by_scan": line.verified_by_scan,
    }


async def _unfreeze_session_bins(session: AsyncSession, cc: CycleCountSession) -> None:
    if not cc.freeze_bins or not cc.lines:
        return
    bin_ids = sorted({ln.bin_id for ln in cc.lines}, key=str)
    # Keep bin frozen if another active freeze session still covers it
    other_frozen = set(
        (
            await session.execute(
                select(CycleCountLine.bin_id)
                .join(CycleCountSession, CycleCountSession.id == CycleCountLine.session_id)
                .where(
                    CycleCountSession.id != cc.id,
                    CycleCountSession.freeze_bins.is_(True),
                    CycleCountSession.status.in_(("IN_PROGRESS", "RECOUNT_REQUIRED", "PENDING_APPROVAL")),
                    CycleCountLine.bin_id.in_(bin_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    to_release = [bid for bid in bin_ids if bid not in other_frozen]
    if not to_release:
        return
    bins = (
        (
            await session.execute(
                select(WarehouseBin)
                .where(WarehouseBin.id.in_(to_release))
                .order_by(WarehouseBin.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    load_rows = (
        await session.execute(
            select(
                InventoryStock.bin_id,
                func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_weight_kg), 0),
                func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_volume_m3), 0),
            )
            .join(Product, Product.id == InventoryStock.product_id)
            .where(InventoryStock.bin_id.in_(to_release), InventoryStock.qty_on_hand > 0)
            .group_by(InventoryStock.bin_id)
        )
    ).all()
    load_map = {bid: (Decimal(w), Decimal(v)) for bid, w, v in load_rows}
    for bn in bins:
        if bn.status == "BLOCKED":
            w, v = load_map.get(bn.id, (Decimal("0"), Decimal("0")))
            is_full = (bn.max_weight_kg > 0 and w >= bn.max_weight_kg) or (
                bn.max_volume_m3 > 0 and v >= bn.max_volume_m3
            )
            bn.status = "FULL" if is_full else "ACTIVE"


async def approve_session(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Maker-Checker approval: post net InventoryAdjustments, preserve BR-22 conservation, unfreeze bins & return IRA."""
    cc = await session.scalar(
        select(CycleCountSession)
        .where(CycleCountSession.id == session_id)
        .options(joinedload(CycleCountSession.plan), selectinload(CycleCountSession.lines))
        .with_for_update(of=CycleCountSession)
        .execution_options(populate_existing=True)
    )
    if not cc:
        raise NotFoundException("Không tìm thấy phiên kiểm kê.")
    enforce_warehouse_scope(actor, cc.warehouse_id)
    if cc.status != "PENDING_APPROVAL":
        raise InvalidStateTransitionException(
            f"Chỉ phê duyệt được phiên ở trạng thái PENDING_APPROVAL (hiện tại: {cc.status})."
        )

    is_emergency = await enforce_maker_checker(session, actor=actor, maker_id=cc.created_by)

    # Global Lock Order: Session -> Sorted Bins -> Sorted Stocks
    bin_ids = sorted({ln.bin_id for ln in cc.lines}, key=str)
    await session.execute(
        select(WarehouseBin.id).where(WarehouseBin.id.in_(bin_ids)).order_by(WarehouseBin.id.asc()).with_for_update()
    )
    locked = await lock_stocks_canonical(session, [(ln.bin_id, ln.batch_id) for ln in cc.lines])

    now = datetime.now(UTC)
    adjustments_posted: list[str] = []
    movement_warnings: list[dict[str, str]] = []

    for ln in cc.lines:
        assert ln.final_counted_qty is not None
        stk = locked.get((ln.bin_id, ln.batch_id))
        if stk is None:
            stk = InventoryStock(
                warehouse_id=cc.warehouse_id,
                bin_id=ln.bin_id,
                product_id=ln.product_id,
                batch_id=ln.batch_id,
                qty_on_hand=Decimal("0"),
                qty_reserved=Decimal("0"),
                qty_quarantined=Decimal("0"),
            )
            session.add(stk)
            await session.flush()
            locked[(ln.bin_id, ln.batch_id)] = stk

        if cc.started_at and stk.last_movement_at and stk.last_movement_at > cc.started_at:
            movement_warnings.append(
                {
                    "line_id": str(ln.id),
                    "bin_id": str(ln.bin_id),
                    "batch_id": str(ln.batch_id),
                    "warning": "MOVEMENT_DURING_COUNT",
                }
            )

        locked_qty = stk.qty_reserved + stk.qty_quarantined
        if ln.final_counted_qty < locked_qty:
            raise ConflictException(
                f"Số lượng kiểm kê ({ln.final_counted_qty}) nhỏ hơn tồn đang giữ chỗ + cách ly ({locked_qty}).",
                code="ADJUSTMENT_BELOW_LOCKED_QTY",
            )

        old_qty = stk.qty_on_hand
        real_delta = ln.final_counted_qty - old_qty
        if real_delta != 0:
            adj = InventoryAdjustment(
                adjustment_code=f"ADJ-CC-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
                warehouse_id=cc.warehouse_id,
                bin_id=ln.bin_id,
                batch_id=ln.batch_id,
                product_id=ln.product_id,
                adjustment_type="CYCLE_COUNT",
                system_qty=old_qty,
                counted_qty=ln.final_counted_qty,
                delta_qty=real_delta,
                reason=f"Tự động ghi nhận từ phiên kiểm kê định kỳ {cc.session_code}",
                status="APPROVED",
                requested_by=ln.recounted_by or ln.counted_by or cc.created_by,
                approved_by=actor.id,
                approved_at=now,
            )
            session.add(adj)
            await session.flush()
            ln.adjustment_id = adj.id
            adjustments_posted.append(adj.adjustment_code)

            stk.qty_on_hand = ln.final_counted_qty
            stk.last_movement_at = now
            session.add(
                BatchEvent(
                    batch_id=ln.batch_id,
                    event_type="ADJUSTED",
                    from_bin_id=ln.bin_id,
                    to_bin_id=ln.bin_id,
                    quantity_delta=real_delta,
                    reference_type="CYCLE_COUNT_SESSION",
                    reference_id=cc.id,
                    actor_id=actor.id,
                    event_metadata={
                        "session_code": cc.session_code,
                        "adjustment_code": adj.adjustment_code,
                        "old_qty": str(old_qty),
                        "new_qty": str(ln.final_counted_qty),
                    },
                )
            )
        ln.status = "APPROVED"

    cc.status = "COMPLETED"
    cc.approved_by = actor.id
    cc.completed_at = now
    cc.row_version += 1

    await _unfreeze_session_bins(session, cc)

    tol_pct = cc.plan.variance_tolerance_pct if cc.plan else _DEFAULT_TOL_PCT
    tol_vnd = cc.plan.variance_tolerance_vnd if cc.plan else _DEFAULT_TOL_VND
    ira = _compute_ira(cc.lines, tol_pct, tol_vnd)

    append_audit_log(
        session,
        actor=actor,
        action="EMERGENCY_APPROVE" if is_emergency else "APPROVE",
        entity_type="cycle_count_sessions",
        entity_id=cc.id,
        new_values={
            "session_code": cc.session_code,
            "status": "COMPLETED",
            "adjustments_count": len(adjustments_posted),
            "ira_exact_pct": ira["ira_exact_pct"],
            "ira_tolerance_pct": ira["ira_tolerance_pct"],
            "movement_warnings": len(movement_warnings),
        },
    )
    await session.commit()
    await ws_manager.broadcast_warehouse(
        cc.warehouse_id,
        "CYCLE_COUNT_COMPLETED",
        {"session_code": cc.session_code, "adjustments_count": len(adjustments_posted)},
    )
    return {
        "id": str(cc.id),
        "session_code": cc.session_code,
        "status": cc.status,
        "adjustments_posted": adjustments_posted,
        "movement_warnings": movement_warnings,
        "ira": ira,
    }


async def cancel_session(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    cc = await session.scalar(
        select(CycleCountSession)
        .where(CycleCountSession.id == session_id)
        .options(selectinload(CycleCountSession.lines))
        .with_for_update(of=CycleCountSession)
        .execution_options(populate_existing=True)
    )
    if not cc:
        raise NotFoundException("Không tìm thấy phiên kiểm kê.")
    enforce_warehouse_scope(actor, cc.warehouse_id)
    if cc.status in ("COMPLETED", "CANCELLED"):
        raise InvalidStateTransitionException(f"Không thể hủy phiên kiểm kê đã ở trạng thái {cc.status}.")

    old_status = cc.status
    cc.status = "CANCELLED"
    cc.row_version += 1
    await _unfreeze_session_bins(session, cc)

    append_audit_log(
        session,
        actor=actor,
        action="CANCEL",
        entity_type="cycle_count_sessions",
        entity_id=cc.id,
        old_values={"status": old_status},
        new_values={"status": "CANCELLED"},
    )
    await session.commit()
    return {"id": str(cc.id), "session_code": cc.session_code, "status": cc.status}

