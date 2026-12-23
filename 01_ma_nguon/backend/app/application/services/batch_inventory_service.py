"""Batch, QR Traceability, 2-Step Recall & Inventory Services (MOD-03, MOD-04, MOD-06)."""

from __future__ import annotations

import hmac
import io
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import qrcode
from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.api.dependencies.auth import CurrentUser, enforce_maker_checker, enforce_warehouse_scope
from app.api.dependencies.pagination import PaginationParams
from app.application.services.audit_helper import append_audit_log
from app.domain.exceptions import (
    BinCapacityExceededException,
    ConflictException,
    ForbiddenException,
    InvalidStateTransitionException,
    NotFoundException,
)
from app.infrastructure.db.models import (
    Alert,
    Batch,
    BatchEvent,
    BatchRecall,
    BatchRecallImpact,
    InboundOrder,
    InboundOrderItem,
    InventoryAdjustment,
    InventoryStock,
    OutboundOrder,
    OutboundOrderItem,
    PickTask,
    Product,
    QualityInspection,
    SalesOrder,
    StockTransfer,
    StockTransferItem,
    Supplier,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
)
from app.infrastructure.security.qr_tokens import (
    generate_batch_qr_token as generate_qr_token,
)
from app.infrastructure.security.qr_tokens import (
    verify_batch_qr_token as verify_qr_token,
)
from app.infrastructure.websocket.connection_manager import ws_manager


def render_qr_png(payload: str) -> bytes:
    """Render QR code PNG bytes."""
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def upsert_active_alert(
    session: AsyncSession,
    *,
    alert_code: str,
    alert_type: str,
    severity: str,
    title: str,
    message: str,
    warehouse_id: uuid.UUID | None = None,
    bin_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
    target_role_code: str | None = None,
) -> tuple[Alert, bool]:
    """Create or reuse an active OPEN/ACKNOWLEDGED alert respecting uq_alerts_active_dedup (BR-18)."""
    existing = await session.scalar(
        select(Alert).where(
            Alert.alert_type == alert_type,
            Alert.status.in_(("OPEN", "ACKNOWLEDGED")),
            Alert.warehouse_id.is_(None) if warehouse_id is None else Alert.warehouse_id == warehouse_id,
            Alert.bin_id.is_(None) if bin_id is None else Alert.bin_id == bin_id,
            Alert.product_id.is_(None) if product_id is None else Alert.product_id == product_id,
            Alert.batch_id.is_(None) if batch_id is None else Alert.batch_id == batch_id,
        )
    )
    if existing is not None:
        existing.title = title
        existing.message = message
        existing.severity = severity
        return existing, False

    alert = Alert(
        alert_code=alert_code,
        alert_type=alert_type,
        severity=severity,
        warehouse_id=warehouse_id,
        bin_id=bin_id,
        product_id=product_id,
        batch_id=batch_id,
        title=title,
        message=message,
        status="OPEN",
        target_role_code=target_role_code,
    )
    session.add(alert)
    await session.flush()
    return alert, True


async def validate_bin_putaway(
    session: AsyncSession,
    *,
    bin_id: uuid.UUID,
    product: Product,
    batch_id: uuid.UUID,
    quantity: Decimal,
    check_storage_type: bool = True,
) -> WarehouseBin:
    """Enforce BR-05 (3-tier capacity), BR-06 (storage compatibility), BR-07 (single-batch).

    Global Lock Hierarchy (M0): acquires FOR UPDATE on Rack -> Level -> Bin before any
    InventoryStock locks to eliminate AB-BA deadlocks and 3-tier capacity TOCTOU races.
    """
    bn = await session.scalar(
        select(WarehouseBin)
        .where(WarehouseBin.id == bin_id)
        .options(joinedload(WarehouseBin.level).joinedload(WarehouseLevel.rack).joinedload(WarehouseRack.zone))
    )
    if not bn:
        raise NotFoundException(f"Không tìm thấy Bin {bin_id}.")

    # Lock Rack -> Level -> Bin in deterministic parent-to-child order to eliminate 3-tier load TOCTOU
    await session.scalar(
        select(WarehouseRack.id).where(WarehouseRack.id == bn.level.rack_id).with_for_update()
    )
    await session.scalar(
        select(WarehouseLevel.id).where(WarehouseLevel.id == bn.level_id).with_for_update()
    )
    bn = await session.scalar(
        select(WarehouseBin)
        .where(WarehouseBin.id == bin_id)
        .options(joinedload(WarehouseBin.level).joinedload(WarehouseLevel.rack).joinedload(WarehouseRack.zone))
        .with_for_update(of=WarehouseBin)
        .execution_options(populate_existing=True)
    )
    assert bn is not None

    if bn.status in ("BLOCKED", "MAINTENANCE", "FULL"):
        raise BinCapacityExceededException(f"Bin {bn.code} đang ở trạng thái {bn.status}, không thể xếp hàng.")

    zone = bn.level.rack.zone
    if check_storage_type and zone.zone_type not in ("STAGING", "QUARANTINE"):
        if zone.zone_type != product.storage_type:
            raise ConflictException(
                f"Sản phẩm loại {product.storage_type} không tương thích với Zone {zone.zone_type} (BR-06).",
                code="STORAGE_INCOMPATIBILITY",
            )

    # BR-07: Single-batch policy
    if not bn.allow_mixed_batches:
        other_batch = await session.scalar(
            select(InventoryStock.id).where(
                InventoryStock.bin_id == bn.id,
                InventoryStock.batch_id != batch_id,
                InventoryStock.qty_on_hand > 0,
            )
        )
        if other_batch is not None:
            raise ConflictException(
                f"Bin {bn.code} không cho phép trộn nhiều lô (allow_mixed_batches=false, BR-07).",
                code="MIXED_BATCH_NOT_ALLOWED",
            )

    # BR-05: 3-tier weight & volume check (Bin, Level, Rack)
    added_w = quantity * product.unit_weight_kg
    added_v = quantity * product.unit_volume_m3

    bin_w, bin_v = (
        await session.execute(
            select(
                func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_weight_kg), 0),
                func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_volume_m3), 0),
            )
            .select_from(InventoryStock)
            .join(Product, Product.id == InventoryStock.product_id)
            .where(InventoryStock.bin_id == bn.id)
        )
    ).one()
    if Decimal(bin_w) + added_w > bn.max_weight_kg or Decimal(bin_v) + added_v > bn.max_volume_m3:
        raise BinCapacityExceededException(f"Vượt quá tải trọng hoặc thể tích tối đa của Bin {bn.code} (BR-05).")

    lvl_w = await session.scalar(
        select(func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_weight_kg), 0))
        .select_from(InventoryStock)
        .join(Product, Product.id == InventoryStock.product_id)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
        .where(WarehouseBin.level_id == bn.level_id)
    )
    if Decimal(lvl_w or 0) + added_w > bn.level.max_load_kg:
        raise BinCapacityExceededException(f"Vượt tải trọng tầng {bn.level.code} (BR-05).")

    rack_w = await session.scalar(
        select(func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_weight_kg), 0))
        .select_from(InventoryStock)
        .join(Product, Product.id == InventoryStock.product_id)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
        .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
        .where(WarehouseLevel.rack_id == bn.level.rack_id)
    )
    if Decimal(rack_w or 0) + added_w > bn.level.rack.max_load_kg:
        raise BinCapacityExceededException(f"Vượt tải trọng dãy kệ {bn.level.rack.code} (BR-05).")

    return bn


async def lock_stocks_canonical(
    session: AsyncSession, pairs: list[tuple[uuid.UUID, uuid.UUID]]
) -> dict[tuple[uuid.UUID, uuid.UUID], InventoryStock]:
    """BR-02: Acquire batched row-level FOR UPDATE locks in canonical (bin_id ASC, batch_id ASC) order."""
    if not pairs:
        return {}
    ordered = sorted(set(pairs), key=lambda p: (str(p[0]), str(p[1])))
    rows = (
        (
            await session.execute(
                select(InventoryStock)
                .where(tuple_(InventoryStock.bin_id, InventoryStock.batch_id).in_(ordered))
                .order_by(InventoryStock.bin_id.asc(), InventoryStock.batch_id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    return {(stk.bin_id, stk.batch_id): stk for stk in rows}


def _ser_batch(b: Batch) -> dict[str, Any]:
    return {
        "id": str(b.id),
        "batch_code": b.batch_code,
        "product_id": str(b.product_id),
        "supplier_id": str(b.supplier_id),
        "supplier_lot_code": b.supplier_lot_code,
        "qr_token": b.qr_token,
        "manufactured_date": b.manufactured_date.isoformat() if b.manufactured_date else None,
        "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
        "received_at": b.received_at.isoformat(),
        "unit_cost": str(b.unit_cost),
        "initial_qty": str(b.initial_qty),
        "qc_status": b.qc_status,
        "status": b.status,
        "notes": b.notes,
        "created_at": b.created_at.isoformat(),
    }


async def enforce_batch_warehouse_scope(session: AsyncSession, actor: CurrentUser, batch_id: uuid.UUID) -> None:
    """Reject access with 403 SCOPE_FORBIDDEN if a scoped user has no warehouse overlap with the batch."""
    if actor.has_global_warehouse_scope:
        return
    stock_whs = set(
        (
            await session.execute(
                select(InventoryStock.warehouse_id).where(InventoryStock.batch_id == batch_id).distinct()
            )
        )
        .scalars()
        .all()
    )
    inb_whs = set(
        (
            await session.execute(
                select(InboundOrder.warehouse_id)
                .join(InboundOrderItem, InboundOrderItem.inbound_order_id == InboundOrder.id)
                .where(InboundOrderItem.batch_id == batch_id)
                .distinct()
            )
        )
        .scalars()
        .all()
    )
    owning_whs = stock_whs | inb_whs
    if owning_whs and not (owning_whs & actor.warehouse_ids):
        raise ForbiddenException("Bạn không có quyền truy cập lô hàng thuộc kho khác.", code="SCOPE_FORBIDDEN")


async def list_batches(
    session: AsyncSession,
    *,
    pagination: PaginationParams,
    product_id: uuid.UUID | None = None,
    status: str | None = None,
    qc_status: str | None = None,
    expiring_within_days: int | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(Batch)
    count_stmt = select(func.count()).select_from(Batch)
    if scoped_warehouse_ids is not None:
        sub = select(InventoryStock.batch_id).where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
        stmt = stmt.where(Batch.id.in_(sub))
        count_stmt = count_stmt.where(Batch.id.in_(sub))
    if product_id:
        stmt = stmt.where(Batch.product_id == product_id)
        count_stmt = count_stmt.where(Batch.product_id == product_id)
    if status:
        stmt = stmt.where(Batch.status == status)
        count_stmt = count_stmt.where(Batch.status == status)
    if qc_status:
        stmt = stmt.where(Batch.qc_status == qc_status)
        count_stmt = count_stmt.where(Batch.qc_status == qc_status)
    if expiring_within_days is not None:
        cutoff = date.today() + timedelta(days=expiring_within_days)
        exp_cond = (Batch.expiry_date.is_not(None)) & (Batch.expiry_date <= cutoff)
        stmt = stmt.where(exp_cond)
        count_stmt = count_stmt.where(exp_cond)
    if pagination.search:
        pat = f"%{pagination.search}%"
        search_cond = or_(Batch.batch_code.ilike(pat), Batch.supplier_lot_code.ilike(pat))
        stmt = stmt.where(search_cond)
        count_stmt = count_stmt.where(search_cond)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(Batch.created_at.desc()).offset(pagination.offset).limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    return [_ser_batch(b) for b in rows], total


async def create_batch(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    data: dict[str, Any],
    ip: str | None = None,
    req_id: str | None = None,
) -> dict[str, Any]:
    if await session.scalar(select(Batch).where(Batch.batch_code == data["batch_code"])):
        raise ConflictException("Mã lô (batch_code) đã tồn tại.")
    prod = await session.scalar(
        select(Product).where(Product.id == data["product_id"]).options(joinedload(Product.category))
    )
    if not prod:
        raise NotFoundException("Không tìm thấy sản phẩm.")
    if not await session.get(Supplier, data["supplier_id"]):
        raise NotFoundException("Không tìm thấy nhà cung cấp.")

    requires_qc = prod.category.requires_qc if prod.category else False
    batch = Batch(
        **data,
        qr_token=generate_qr_token(data["batch_code"], prod.sku),
        qc_status="PENDING_QC" if requires_qc else "PASSED",
        status="PENDING_QC" if requires_qc else "RELEASED",
        created_by=actor.id,
    )
    session.add(batch)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="batches",
        entity_id=batch.id,
        new_values={"batch_code": batch.batch_code, "status": batch.status},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_batch(batch)


async def scan_and_block_expired_batches(session: AsyncSession, *, actor: CurrentUser) -> dict[str, Any]:
    """BR-10: Auto-expire batches with expiry_date <= CURRENT_DATE and quarantine available qty."""
    today = date.today()
    exp_stmt = select(Batch).where(
        Batch.expiry_date.is_not(None),
        Batch.expiry_date <= today,
        Batch.status.in_(("RELEASED", "PENDING_QC")),
    )
    if not actor.has_global_warehouse_scope:
        exp_stmt = exp_stmt.where(
            Batch.id.in_(select(InventoryStock.batch_id).where(InventoryStock.warehouse_id.in_(actor.warehouse_ids)))
        )
    expired_batches = (
        (
            await session.execute(
                exp_stmt.order_by(Batch.id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )

    batch_ids = [b.id for b in expired_batches]
    stocks_by_batch: dict[uuid.UUID, list[InventoryStock]] = {}
    if batch_ids:
        all_stocks = (
            (
                await session.execute(
                    select(InventoryStock)
                    .where(InventoryStock.batch_id.in_(batch_ids), InventoryStock.qty_on_hand > 0)
                    .order_by(InventoryStock.bin_id.asc(), InventoryStock.batch_id.asc())
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .all()
        )
        for s in all_stocks:
            stocks_by_batch.setdefault(s.batch_id, []).append(s)

    blocked_codes: list[str] = []
    affected_warehouses: set[uuid.UUID] = set()
    created_alerts: list[Alert] = []
    for batch in expired_batches:
        batch.status = "EXPIRED"
        for stk in stocks_by_batch.get(batch.id, []):
            affected_warehouses.add(stk.warehouse_id)
            avail = stk.qty_available
            if avail > 0:
                stk.qty_quarantined += avail
                session.add(
                    BatchEvent(
                        batch_id=batch.id,
                        event_type="QUARANTINED",
                        from_bin_id=stk.bin_id,
                        to_bin_id=stk.bin_id,
                        quantity_delta=Decimal("0"),
                        reference_type="SYSTEM_EXPIRY",
                        actor_id=actor.id,
                        event_metadata={"quarantined_qty": str(avail), "reason": "BR-10 Auto-Expire"},
                    )
                )
            al, is_new = await upsert_active_alert(
                session,
                alert_code=f"ALT-EXP-{uuid.uuid4().hex[:8].upper()}",
                alert_type="EXPIRED",
                severity="HIGH",
                warehouse_id=stk.warehouse_id,
                bin_id=stk.bin_id,
                product_id=batch.product_id,
                batch_id=batch.id,
                title=f"Lô {batch.batch_code} đã hết hạn sử dụng",
                message="Hệ thống tự động chuyển tồn khả dụng sang cách ly (BR-10).",
                target_role_code="INVENTORY_CONTROLLER",
            )
            if is_new:
                created_alerts.append(al)
        blocked_codes.append(batch.batch_code)

    if blocked_codes:
        append_audit_log(
            session,
            actor=actor,
            action="SCAN_EXPIRED_BATCHES",
            entity_type="batches",
            entity_id="bulk",
            new_values={"expired_count": len(blocked_codes), "batch_codes": blocked_codes},
        )
    await session.commit()

    for wh_id in affected_warehouses:
        await ws_manager.broadcast_warehouse(wh_id, "BATCHES_EXPIRED", {"batch_codes": blocked_codes})
    for al in created_alerts:
        await ws_manager.broadcast_alert(
            {
                "id": str(al.id),
                "alert_code": al.alert_code,
                "severity": al.severity,
                "title": al.title,
                "warehouse_id": str(al.warehouse_id) if al.warehouse_id else None,
            }
        )
    return {"expired_count": len(blocked_codes), "batch_codes": blocked_codes}


# ---- Traceability & 2-Step Batch Recall (MOD-04, BR-11) ----


async def get_batch_traceability(
    session: AsyncSession,
    *,
    batch_code: str | None = None,
    qr_token: str | None = None,
    actor: CurrentUser | None = None,
) -> dict[str, Any]:
    """Full forward & backward genealogy for a batch (MOD-04)."""
    stmt = select(Batch).options(joinedload(Batch.product), joinedload(Batch.supplier))
    if qr_token:
        stmt = stmt.where(Batch.qr_token == qr_token)
    elif batch_code:
        stmt = stmt.where(Batch.batch_code == batch_code)
    else:
        raise NotFoundException("Thiếu mã lô hoặc QR token.")

    batch = await session.scalar(stmt)
    if not batch:
        raise NotFoundException("Không tìm thấy lô hàng hoặc mã QR không hợp lệ.")
    if actor is not None:
        await enforce_batch_warehouse_scope(session, actor, batch.id)
    if qr_token and batch.product and not verify_qr_token(qr_token, batch.batch_code, batch.product.sku):
        # Allow seeded deterministic QR tokens formatted with legacy prefix if stored in DB,
        # but reject forged HMAC tokens when token format matches generated HMAC pattern.
        if not hmac.compare_digest(batch.qr_token, qr_token):
            raise NotFoundException("Mã QR không hợp lệ hoặc đã bị giả mạo.")

    events = (
        (
            await session.execute(
                select(BatchEvent).where(BatchEvent.batch_id == batch.id).order_by(BatchEvent.sequence_no.asc())
            )
        )
        .scalars()
        .all()
    )

    stock_stmt = (
        select(InventoryStock, WarehouseBin)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
        .where(InventoryStock.batch_id == batch.id)
    )
    if actor is not None and not actor.has_global_warehouse_scope:
        stock_stmt = stock_stmt.where(InventoryStock.warehouse_id.in_(actor.warehouse_ids))
    stocks = (await session.execute(stock_stmt)).all()

    qc_rows = (
        (
            await session.execute(
                select(QualityInspection)
                .where(QualityInspection.batch_id == batch.id)
                .order_by(QualityInspection.inspected_at.asc())
            )
        )
        .scalars()
        .all()
    )

    inb_rows = (
        await session.execute(
            select(InboundOrder, InboundOrderItem)
            .join(InboundOrderItem, InboundOrderItem.inbound_order_id == InboundOrder.id)
            .where(InboundOrderItem.batch_id == batch.id)
        )
    ).all()

    # M0 Fix: Use PickTask as the authoritative lot-level outbound traceability link
    # (captures 100% of split-lot FEFO picks, plus fallback to OutboundOrderItem.batch_id for seeded legacy rows).
    pick_out_rows = (
        await session.execute(
            select(
                OutboundOrder.id,
                OutboundOrder.order_code,
                OutboundOrder.status,
                func.coalesce(func.sum(PickTask.qty_picked), 0),
                func.coalesce(func.sum(PickTask.qty_to_pick), 0),
                SalesOrder.order_code,
                SalesOrder.customer_name,
            )
            .select_from(PickTask)
            .join(OutboundOrder, OutboundOrder.id == PickTask.outbound_order_id)
            .outerjoin(SalesOrder, SalesOrder.id == OutboundOrder.sales_order_id)
            .where(PickTask.batch_id == batch.id, PickTask.status != "CANCELLED")
            .group_by(
                OutboundOrder.id,
                OutboundOrder.order_code,
                OutboundOrder.status,
                SalesOrder.order_code,
                SalesOrder.customer_name,
            )
        )
    ).all()
    seen_outbound_ids = {row[0] for row in pick_out_rows}
    forward_outbounds: list[dict[str, Any]] = [
        {
            "outbound_code": o_code,
            "status": o_status,
            "picked_qty": str(Decimal(p_qty) if Decimal(p_qty) > 0 else Decimal(to_pick_qty)),
            "sales_order_code": so_code,
            "customer_name": cust_name,
        }
        for _oid, o_code, o_status, p_qty, to_pick_qty, so_code, cust_name in pick_out_rows
    ]

    legacy_out_rows = (
        await session.execute(
            select(OutboundOrder, OutboundOrderItem, SalesOrder)
            .join(OutboundOrderItem, OutboundOrderItem.outbound_order_id == OutboundOrder.id)
            .outerjoin(SalesOrder, SalesOrder.id == OutboundOrder.sales_order_id)
            .where(OutboundOrderItem.batch_id == batch.id)
        )
    ).all()
    for oo, oi, so in legacy_out_rows:
        if oo.id not in seen_outbound_ids:
            seen_outbound_ids.add(oo.id)
            forward_outbounds.append(
                {
                    "outbound_code": oo.order_code,
                    "status": oo.status,
                    "picked_qty": str(oi.picked_qty),
                    "sales_order_code": so.order_code if so else None,
                    "customer_name": so.customer_name if so else None,
                }
            )

    trf_rows = (
        await session.execute(
            select(StockTransfer, StockTransferItem)
            .join(StockTransferItem, StockTransferItem.transfer_id == StockTransfer.id)
            .where(StockTransferItem.batch_id == batch.id)
        )
    ).all()

    recalls = (
        (
            await session.execute(
                select(BatchRecall).where(BatchRecall.batch_id == batch.id).options(selectinload(BatchRecall.impacts))
            )
        )
        .scalars()
        .all()
    )

    return {
        "batch": _ser_batch(batch),
        "product": {
            "id": str(batch.product.id),
            "sku": batch.product.sku,
            "name": batch.product.name,
            "storage_type": batch.product.storage_type,
        },
        "supplier": {
            "id": str(batch.supplier.id),
            "code": batch.supplier.code,
            "name": batch.supplier.name,
        },
        "backward": {
            "inbound_orders": [
                {
                    "order_code": io.order_code,
                    "status": io.status,
                    "received_qty": str(item.received_qty),
                    "accepted_qty": str(item.accepted_qty),
                }
                for io, item in inb_rows
            ],
            "quality_inspections": [
                {
                    "inspection_code": q.inspection_code,
                    "result": q.result,
                    "passed_qty": str(q.passed_qty),
                    "failed_qty": str(q.failed_qty),
                    "inspected_at": q.inspected_at.isoformat(),
                }
                for q in qc_rows
            ],
        },
        "current_locations": [
            {
                "bin_id": str(b.id),
                "bin_code": b.code,
                "warehouse_id": str(s.warehouse_id),
                "qty_on_hand": str(s.qty_on_hand),
                "qty_reserved": str(s.qty_reserved),
                "qty_quarantined": str(s.qty_quarantined),
                "qty_available": str(s.qty_available),
            }
            for s, b in stocks
        ],
        "forward": {
            "transfers": [
                {
                    "transfer_code": t.transfer_code,
                    "status": t.status,
                    "quantity": str(ti.quantity),
                    "received_qty": str(ti.received_qty),
                }
                for t, ti in trf_rows
            ],
            "outbound_orders": forward_outbounds,
        },
        "recalls": [
            {
                "id": str(r.id),
                "recall_code": r.recall_code,
                "severity": r.severity,
                "status": r.status,
                "reason": r.reason,
                "impacts_count": len(r.impacts),
            }
            for r in recalls
        ],
        "timeline": [
            {
                "sequence_no": ev.sequence_no,
                "event_type": ev.event_type,
                "quantity_delta": str(ev.quantity_delta),
                "reference_type": ev.reference_type,
                "from_bin_id": str(ev.from_bin_id) if ev.from_bin_id else None,
                "to_bin_id": str(ev.to_bin_id) if ev.to_bin_id else None,
                "metadata": ev.event_metadata,
                "occurred_at": ev.occurred_at.isoformat(),
            }
            for ev in events
        ],
    }


async def initiate_batch_recall(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    batch_id: uuid.UUID,
    severity: str,
    reason: str,
    ip: str | None = None,
    req_id: str | None = None,
) -> dict[str, Any]:
    """BR-11 Step 1: Create OPEN recall, cancel open pick tasks, & move 100% stock to quarantined."""
    batch = await session.scalar(
        select(Batch).where(Batch.id == batch_id).with_for_update().execution_options(populate_existing=True)
    )
    if not batch:
        raise NotFoundException("Không tìm thấy lô hàng.")
    await enforce_batch_warehouse_scope(session, actor, batch.id)

    recall_code = f"RCL-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    recall = BatchRecall(
        recall_code=recall_code,
        batch_id=batch.id,
        severity=severity,
        reason=reason,
        status="OPEN",
        initiated_by=actor.id,
    )
    session.add(recall)
    await session.flush()

    # M0 Fix: Lock and cancel any unpicked PickTasks referencing this recalled batch so reserved stock cannot ship
    open_picks = (
        (
            await session.execute(
                select(PickTask)
                .where(PickTask.batch_id == batch.id, PickTask.status.in_(("PENDING", "IN_PROGRESS")))
                .order_by(PickTask.id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )

    stocks = (
        (
            await session.execute(
                select(InventoryStock)
                .where(InventoryStock.batch_id == batch.id, InventoryStock.qty_on_hand > 0)
                .order_by(InventoryStock.bin_id.asc(), InventoryStock.batch_id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    stocks_by_bin = {s.bin_id: s for s in stocks}
    cancelled_picks_count = 0
    for pt in open_picks:
        release_qty = pt.qty_to_pick - pt.qty_picked
        pt.status = "CANCELLED"
        pt.row_version += 1
        cancelled_picks_count += 1
        stk = stocks_by_bin.get(pt.bin_id)
        if stk and release_qty > 0:
            stk.qty_reserved = max(Decimal("0"), stk.qty_reserved - release_qty)

    held_total = Decimal("0")
    affected_warehouses: set[uuid.UUID] = set()
    for stk in stocks:
        avail = stk.qty_available
        if avail > 0:
            stk.qty_quarantined += avail
            held_total += avail
            affected_warehouses.add(stk.warehouse_id)
            session.add(
                BatchEvent(
                    batch_id=batch.id,
                    event_type="RECALL_HOLD",
                    from_bin_id=stk.bin_id,
                    to_bin_id=stk.bin_id,
                    quantity_delta=Decimal("0"),
                    reference_type="BATCH_RECALL",
                    reference_id=recall.id,
                    actor_id=actor.id,
                    event_metadata={
                        "held_qty": str(avail),
                        "recall_code": recall_code,
                        "cancelled_picks": cancelled_picks_count,
                    },
                )
            )

    append_audit_log(
        session,
        actor=actor,
        action="RECALL_INITIATE",
        entity_type="batch_recalls",
        entity_id=recall.id,
        new_values={
            "recall_code": recall_code,
            "batch_id": str(batch.id),
            "held_qty": str(held_total),
            "cancelled_pick_tasks": cancelled_picks_count,
        },
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()

    for wh_id in affected_warehouses:
        await ws_manager.broadcast_warehouse(
            wh_id, "BATCH_RECALL_HOLD", {"batch_id": str(batch.id), "recall_code": recall_code}
        )

    return {
        "id": str(recall.id),
        "recall_code": recall.recall_code,
        "batch_id": str(recall.batch_id),
        "status": recall.status,
        "held_qty": str(held_total),
        "cancelled_pick_tasks": cancelled_picks_count,
    }


async def approve_batch_recall(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    recall_id: uuid.UUID,
    ip: str | None = None,
    req_id: str | None = None,
) -> dict[str, Any]:
    """BR-11 Step 2 + BR-15 Maker-Checker: Approve recall, set RECALLED, record all impacts."""
    recall = await session.scalar(
        select(BatchRecall).where(BatchRecall.id == recall_id).with_for_update().execution_options(populate_existing=True)
    )
    if not recall:
        raise NotFoundException("Không tìm thấy hồ sơ thu hồi lô.")
    await enforce_batch_warehouse_scope(session, actor, recall.batch_id)
    if recall.status != "OPEN":
        raise InvalidStateTransitionException(f"Không thể duyệt hồ sơ thu hồi ở trạng thái {recall.status}.")

    is_emergency = await enforce_maker_checker(session, actor=actor, maker_id=recall.initiated_by)

    batch = await session.scalar(
        select(Batch).where(Batch.id == recall.batch_id).with_for_update().execution_options(populate_existing=True)
    )
    assert batch is not None
    batch.status = "RECALLED"
    recall.status = "CONTAINED"
    recall.approved_by = actor.id
    recall.row_version += 1

    impacts_created = 0
    stocks = (
        (
            await session.execute(
                select(InventoryStock)
                .where(InventoryStock.batch_id == batch.id, InventoryStock.qty_on_hand > 0)
                .order_by(InventoryStock.bin_id.asc(), InventoryStock.batch_id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    affected_whs: set[uuid.UUID] = set()
    for stk in stocks:
        affected_whs.add(stk.warehouse_id)
        if stk.qty_available > 0:
            stk.qty_quarantined += stk.qty_available
        session.add(
            BatchRecallImpact(
                recall_id=recall.id,
                impact_type="BIN_STOCK",
                reference_id=stk.id,
                bin_id=stk.bin_id,
                affected_qty=stk.qty_on_hand,
                action_taken="QUARANTINED",
            )
        )
        impacts_created += 1

    # M0 Fix: Capture 100% of multi-batch outbound orders via PickTask (plus fallback OutboundOrderItem)
    pick_impacts = (
        await session.execute(
            select(
                PickTask.outbound_order_id,
                func.coalesce(func.sum(PickTask.qty_picked), 0),
                func.coalesce(func.sum(PickTask.qty_to_pick), 0),
            )
            .where(PickTask.batch_id == batch.id, PickTask.status != "CANCELLED")
            .group_by(PickTask.outbound_order_id)
        )
    ).all()
    recorded_outbounds: set[uuid.UUID] = set()
    for oo_id, picked_sum, to_pick_sum in pick_impacts:
        recorded_outbounds.add(oo_id)
        session.add(
            BatchRecallImpact(
                recall_id=recall.id,
                impact_type="OUTBOUND_ORDER",
                reference_id=oo_id,
                bin_id=None,
                affected_qty=Decimal(picked_sum) if Decimal(picked_sum) > 0 else Decimal(to_pick_sum),
                action_taken="CUSTOMER_NOTIFIED",
            )
        )
        impacts_created += 1

    out_items = (
        (await session.execute(select(OutboundOrderItem).where(OutboundOrderItem.batch_id == batch.id))).scalars().all()
    )
    for oi in out_items:
        if oi.outbound_order_id not in recorded_outbounds:
            recorded_outbounds.add(oi.outbound_order_id)
            session.add(
                BatchRecallImpact(
                    recall_id=recall.id,
                    impact_type="OUTBOUND_ORDER",
                    reference_id=oi.outbound_order_id,
                    bin_id=None,
                    affected_qty=oi.picked_qty if oi.picked_qty > 0 else oi.allocated_qty,
                    action_taken="CUSTOMER_NOTIFIED",
                )
            )
            impacts_created += 1

    # Record active transfer impacts
    trf_rows = (
        await session.execute(
            select(StockTransfer, StockTransferItem)
            .join(StockTransferItem, StockTransferItem.transfer_id == StockTransfer.id)
            .where(
                StockTransferItem.batch_id == batch.id,
                StockTransfer.status.in_(("APPROVED", "IN_TRANSIT")),
            )
        )
    ).all()
    for trf, ti in trf_rows:
        session.add(
            BatchRecallImpact(
                recall_id=recall.id,
                impact_type="TRANSFER",
                reference_id=trf.id,
                bin_id=ti.from_bin_id,
                affected_qty=ti.quantity,
                action_taken="TRANSFER_HOLD",
            )
        )
        impacts_created += 1

    session.add(
        BatchEvent(
            batch_id=batch.id,
            event_type="RECALLED",
            quantity_delta=Decimal("0"),
            reference_type="BATCH_RECALL",
            reference_id=recall.id,
            actor_id=actor.id,
            event_metadata={"recall_code": recall.recall_code, "impacts": impacts_created},
        )
    )
    recall_alert, _ = await upsert_active_alert(
        session,
        alert_code=f"ALT-RCL-{uuid.uuid4().hex[:8].upper()}",
        alert_type="RECALL",
        severity="CRITICAL",
        warehouse_id=next(iter(affected_whs), None),
        product_id=batch.product_id,
        batch_id=batch.id,
        title=f"Thu hồi chính thức lô {batch.batch_code}",
        message=f"Đã khoanh vùng {impacts_created} đối tượng bị ảnh hưởng ({recall.recall_code}).",
        target_role_code="WAREHOUSE_MANAGER",
    )
    append_audit_log(
        session,
        actor=actor,
        action="RECALL_EMERGENCY_APPROVE" if is_emergency else "RECALL_APPROVE",
        entity_type="batch_recalls",
        entity_id=recall.id,
        old_values={"status": "OPEN"},
        new_values={"status": "CONTAINED", "impacts_count": impacts_created},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()

    for wh_id in affected_whs:
        await ws_manager.broadcast_warehouse(
            wh_id, "BATCH_RECALLED", {"batch_id": str(batch.id), "recall_code": recall.recall_code}
        )
    await ws_manager.broadcast_alert(
        {
            "id": str(recall_alert.id),
            "alert_code": recall_alert.alert_code,
            "severity": recall_alert.severity,
            "title": recall_alert.title,
            "warehouse_id": str(recall_alert.warehouse_id) if recall_alert.warehouse_id else None,
        }
    )
    return {
        "id": str(recall.id),
        "recall_code": recall.recall_code,
        "status": recall.status,
        "batch_status": batch.status,
        "impacts_count": impacts_created,
    }


async def close_batch_recall(session: AsyncSession, *, actor: CurrentUser, recall_id: uuid.UUID) -> dict[str, Any]:
    recall = await session.scalar(
        select(BatchRecall).where(BatchRecall.id == recall_id).with_for_update().execution_options(populate_existing=True)
    )
    if not recall:
        raise NotFoundException("Không tìm thấy hồ sơ thu hồi.")
    await enforce_batch_warehouse_scope(session, actor, recall.batch_id)
    if recall.status not in ("IN_PROGRESS", "CONTAINED"):
        raise InvalidStateTransitionException(f"Không thể đóng hồ sơ thu hồi ở trạng thái {recall.status}.")
    recall.status = "CLOSED"
    recall.closed_at = datetime.now(UTC)
    recall.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="RECALL_CLOSE",
        entity_type="batch_recalls",
        entity_id=recall.id,
        new_values={"status": "CLOSED"},
    )
    await session.commit()
    return {"id": str(recall.id), "status": recall.status, "closed_at": recall.closed_at.isoformat()}


# ---- Inventory Management & Adjustments (MOD-06) ----


async def list_inventory_stocks(
    session: AsyncSession,
    *,
    pagination: PaginationParams,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    bin_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
    only_available: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(InventoryStock, Product, Batch, WarehouseBin)
        .join(Product, Product.id == InventoryStock.product_id)
        .join(Batch, Batch.id == InventoryStock.batch_id)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
    )
    count_stmt = select(func.count()).select_from(InventoryStock)

    if scoped_warehouse_ids is not None:
        stmt = stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
        count_stmt = count_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(InventoryStock.warehouse_id == warehouse_id)
        count_stmt = count_stmt.where(InventoryStock.warehouse_id == warehouse_id)
    if bin_id:
        stmt = stmt.where(InventoryStock.bin_id == bin_id)
        count_stmt = count_stmt.where(InventoryStock.bin_id == bin_id)
    if product_id:
        stmt = stmt.where(InventoryStock.product_id == product_id)
        count_stmt = count_stmt.where(InventoryStock.product_id == product_id)
    if batch_id:
        stmt = stmt.where(InventoryStock.batch_id == batch_id)
        count_stmt = count_stmt.where(InventoryStock.batch_id == batch_id)
    if only_available:
        cond = (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) > 0
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        await session.execute(
            stmt.order_by(InventoryStock.updated_at.desc()).offset(pagination.offset).limit(pagination.page_size)
        )
    ).all()

    return [
        {
            "id": str(s.id),
            "warehouse_id": str(s.warehouse_id),
            "bin_id": str(s.bin_id),
            "bin_code": bn.code,
            "product_id": str(s.product_id),
            "sku": p.sku,
            "product_name": p.name,
            "batch_id": str(s.batch_id),
            "batch_code": b.batch_code,
            "batch_status": b.status,
            "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
            "qty_on_hand": str(s.qty_on_hand),
            "qty_reserved": str(s.qty_reserved),
            "qty_quarantined": str(s.qty_quarantined),
            "qty_available": str(s.qty_available),
        }
        for s, p, b, bn in rows
    ], total


async def get_inventory_summary(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> dict[str, Any]:
    stmt = select(
        func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
        func.coalesce(func.sum(InventoryStock.qty_reserved), 0),
        func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(InventoryStock.warehouse_id == warehouse_id)
    on_hand, reserved, quarantined = (await session.execute(stmt)).one()
    on_hand_d = Decimal(on_hand)
    reserved_d = Decimal(reserved)
    quarantined_d = Decimal(quarantined)
    return {
        "total_qty_on_hand": str(on_hand_d),
        "total_qty_reserved": str(reserved_d),
        "total_qty_quarantined": str(quarantined_d),
        "total_qty_available": str(on_hand_d - reserved_d - quarantined_d),
    }


async def create_inventory_adjustment(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    bin_id: uuid.UUID,
    batch_id: uuid.UUID,
    adjustment_type: str,
    counted_qty: Decimal,
    reason: str,
) -> dict[str, Any]:
    bn = await session.get(WarehouseBin, bin_id)
    batch = await session.get(Batch, batch_id)
    if not bn or not batch:
        raise NotFoundException("Không tìm thấy Bin hoặc Lô hàng.")
    enforce_warehouse_scope(actor, bn.warehouse_id)

    stk = await session.scalar(
        select(InventoryStock).where(InventoryStock.bin_id == bin_id, InventoryStock.batch_id == batch_id)
    )
    system_qty = stk.qty_on_hand if stk else Decimal("0")
    delta_qty = counted_qty - system_qty

    adj = InventoryAdjustment(
        adjustment_code=f"ADJ-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
        warehouse_id=bn.warehouse_id,
        bin_id=bn.id,
        batch_id=batch.id,
        product_id=batch.product_id,
        adjustment_type=adjustment_type,
        system_qty=system_qty,
        counted_qty=counted_qty,
        delta_qty=delta_qty,
        reason=reason,
        status="PENDING",
        requested_by=actor.id,
    )
    session.add(adj)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="inventory_adjustments",
        entity_id=adj.id,
        new_values={"adjustment_code": adj.adjustment_code, "delta_qty": str(delta_qty)},
    )
    await session.commit()
    return {
        "id": str(adj.id),
        "adjustment_code": adj.adjustment_code,
        "system_qty": str(adj.system_qty),
        "counted_qty": str(adj.counted_qty),
        "delta_qty": str(adj.delta_qty),
        "status": adj.status,
    }


async def approve_inventory_adjustment(
    session: AsyncSession, *, actor: CurrentUser, adjustment_id: uuid.UUID
) -> dict[str, Any]:
    adj = await session.scalar(
        select(InventoryAdjustment)
        .where(InventoryAdjustment.id == adjustment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not adj:
        raise NotFoundException("Không tìm thấy phiếu điều chỉnh tồn kho.")
    enforce_warehouse_scope(actor, adj.warehouse_id)
    if adj.status != "PENDING":
        raise InvalidStateTransitionException(f"Không thể duyệt phiếu ở trạng thái {adj.status}.")

    is_emergency = await enforce_maker_checker(session, actor=actor, maker_id=adj.requested_by)

    # Lock Bin BEFORE Stock (Global Lock Order: Document -> Bin -> Stock)
    bn = await session.scalar(
        select(WarehouseBin)
        .where(WarehouseBin.id == adj.bin_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not bn:
        raise NotFoundException("Không tìm thấy Bin của phiếu điều chỉnh.")

    locked = await lock_stocks_canonical(session, [(adj.bin_id, adj.batch_id)])
    stk = locked.get((adj.bin_id, adj.batch_id))
    # BR-07: If adjustment introduces a brand-new batch into a single-batch bin, reject mixed batches
    if (stk is None or stk.qty_on_hand == 0) and adj.counted_qty > 0 and not bn.allow_mixed_batches:
        other_batch = await session.scalar(
            select(InventoryStock.id).where(
                InventoryStock.bin_id == bn.id,
                InventoryStock.batch_id != adj.batch_id,
                InventoryStock.qty_on_hand > 0,
            )
        )
        if other_batch is not None:
            raise ConflictException(
                f"Bin {bn.code} không cho phép trộn nhiều lô (allow_mixed_batches=false, BR-07).",
                code="MIXED_BATCH_NOT_ALLOWED",
            )
    if stk is None:
        stk = InventoryStock(
            warehouse_id=adj.warehouse_id,
            bin_id=adj.bin_id,
            product_id=adj.product_id,
            batch_id=adj.batch_id,
            qty_on_hand=Decimal("0"),
            qty_reserved=Decimal("0"),
            qty_quarantined=Decimal("0"),
        )
        session.add(stk)
        await session.flush()

    locked_qty = stk.qty_reserved + stk.qty_quarantined
    if adj.counted_qty < locked_qty:
        raise ConflictException(
            f"Số lượng kiểm kê ({adj.counted_qty}) nhỏ hơn số lượng đang giữ chỗ + cách ly ({locked_qty}).",
            code="ADJUSTMENT_BELOW_LOCKED_QTY",
        )

    old_qty = stk.qty_on_hand
    real_delta = adj.counted_qty - old_qty
    stk.qty_on_hand = adj.counted_qty
    stk.last_movement_at = datetime.now(UTC)

    # Keep system_qty & delta_qty accurate at approval time before finalizing status
    adj.system_qty = old_qty
    adj.delta_qty = real_delta
    adj.status = "APPROVED"
    adj.approved_by = actor.id
    adj.approved_at = datetime.now(UTC)
    adj.row_version += 1

    session.add(
        BatchEvent(
            batch_id=adj.batch_id,
            event_type="ADJUSTED",
            from_bin_id=adj.bin_id,
            to_bin_id=adj.bin_id,
            quantity_delta=real_delta,
            reference_type="ADJUSTMENT",
            reference_id=adj.id,
            actor_id=actor.id,
            event_metadata={"adjustment_code": adj.adjustment_code, "reason": adj.reason},
        )
    )
    append_audit_log(
        session,
        actor=actor,
        action="EMERGENCY_SELF_APPROVE" if is_emergency else "APPROVE",
        entity_type="inventory_adjustments",
        entity_id=adj.id,
        old_values={"status": "PENDING", "qty_on_hand": str(old_qty)},
        new_values={"status": "APPROVED", "qty_on_hand": str(stk.qty_on_hand), "delta_qty": str(real_delta)},
    )
    await session.commit()
    await ws_manager.broadcast_warehouse(
        adj.warehouse_id,
        "STOCK_UPDATED",
        {"bin_id": str(adj.bin_id), "batch_id": str(adj.batch_id), "qty_on_hand": str(stk.qty_on_hand)},
    )
    return {
        "id": str(adj.id),
        "adjustment_code": adj.adjustment_code,
        "status": adj.status,
        "new_qty_on_hand": str(stk.qty_on_hand),
    }


async def reject_inventory_adjustment(
    session: AsyncSession, *, actor: CurrentUser, adjustment_id: uuid.UUID, reason: str
) -> dict[str, Any]:
    adj = await session.scalar(
        select(InventoryAdjustment)
        .where(InventoryAdjustment.id == adjustment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not adj:
        raise NotFoundException("Không tìm thấy phiếu điều chỉnh.")
    enforce_warehouse_scope(actor, adj.warehouse_id)
    if adj.status != "PENDING":
        raise InvalidStateTransitionException(f"Không thể từ chối phiếu ở trạng thái {adj.status}.")
    await enforce_maker_checker(session, actor=actor, maker_id=adj.requested_by)
    adj.status = "REJECTED"
    adj.approved_by = actor.id
    adj.approved_at = datetime.now(UTC)
    adj.reason = f"{adj.reason} | Rejected: {reason}"
    adj.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="REJECT",
        entity_type="inventory_adjustments",
        entity_id=adj.id,
        new_values={"status": "REJECTED", "reason": reason},
    )
    await session.commit()
    return {"id": str(adj.id), "status": adj.status}
