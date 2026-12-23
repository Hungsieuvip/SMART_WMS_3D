"""Milestone M3 Track C: Procurement, Partial Expected Receiving & Supplier Evaluation Service.

Implements:
- Supplier-Product Catalog (`supplier_products`)
- Automated Replenishment Suggestions (`replenishment_suggestions`) + 1-click Convert to PR
- Purchase Requisitions (PR): DRAFT -> SUBMITTED (Multi-Level Approval) -> APPROVED -> CONVERTED
- Purchase Orders (PO): DRAFT -> APPROVED -> SENT -> PARTIALLY_RECEIVED -> RECEIVED -> CLOSED
- Multi-truck partial Expected Receiving (`POST /purchase-orders/{id}/create-inbound`)
- Expected Receiving Schedule (`GET /inbound-orders/expected-schedule`)
- Persisted Supplier Evaluation Scorecards (`supplier_scorecards`)
"""

from __future__ import annotations

import math
import statistics
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.api.dependencies.auth import CurrentUser, enforce_warehouse_scope
from app.api.dependencies.pagination import PaginationParams
from app.application.services.audit_helper import append_audit_log
from app.application.services.inventory_intelligence_service import get_stockout_risk_report
from app.application.services.workflow_service import enqueue_notification, initiate_approval_workflow
from app.core.config import get_settings
from app.domain.exceptions import (
    BadRequestException,
    ConflictException,
    InvalidStateTransitionException,
    NotFoundException,
    UnprocessableEntityException,
)
from app.infrastructure.db.models import (
    Batch,
    BatchRecall,
    InboundOrder,
    InboundOrderItem,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    QualityInspection,
    ReplenishmentSuggestion,
    Supplier,
    SupplierProduct,
    SupplierScorecard,
    Warehouse,
)


def _round_to_moq_and_multiple(qty: Decimal, moq: Decimal, multiple: Decimal) -> Decimal:
    base = max(qty, moq)
    if multiple <= 0:
        return base.quantize(Decimal("0.001"))
    steps = math.ceil(float(base / multiple))
    return (Decimal(steps) * multiple).quantize(Decimal("0.001"))


# ==============================================================================
# 1. SUPPLIER-PRODUCT CATALOG
# ==============================================================================


async def list_supplier_products(session: AsyncSession, *, supplier_id: uuid.UUID) -> list[dict[str, Any]]:
    if not await session.get(Supplier, supplier_id):
        raise NotFoundException("Không tìm thấy nhà cung cấp.")
    rows = (
        await session.execute(
            select(SupplierProduct)
            .where(SupplierProduct.supplier_id == supplier_id)
            .options(joinedload(SupplierProduct.product))
            .order_by(SupplierProduct.is_preferred.desc(), SupplierProduct.updated_at.desc())
        )
    ).scalars().all()
    return [
        {
            "id": str(sp.id),
            "supplier_id": str(sp.supplier_id),
            "product_id": str(sp.product_id),
            "sku": sp.product.sku if sp.product else None,
            "product_name": sp.product.name if sp.product else None,
            "supplier_sku": sp.supplier_sku,
            "unit_price": str(sp.unit_price),
            "moq": str(sp.moq),
            "order_multiple": str(sp.order_multiple),
            "lead_time_days": sp.lead_time_days,
            "is_preferred": sp.is_preferred,
            "is_active": sp.is_active,
        }
        for sp in rows
    ]


async def upsert_supplier_product(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    supplier_id: uuid.UUID,
    data: dict[str, Any],
) -> dict[str, Any]:
    if not await session.get(Supplier, supplier_id):
        raise NotFoundException("Không tìm thấy nhà cung cấp.")
    prod = await session.get(Product, data["product_id"])
    if not prod:
        raise NotFoundException("Không tìm thấy sản phẩm.")

    sp = await session.scalar(
        select(SupplierProduct).where(
            SupplierProduct.supplier_id == supplier_id,
            SupplierProduct.product_id == prod.id,
        )
    )
    if sp is None:
        sp = SupplierProduct(
            supplier_id=supplier_id,
            product_id=prod.id,
            supplier_sku=data.get("supplier_sku"),
            unit_price=Decimal(str(data.get("unit_price", prod.standard_cost))),
            moq=Decimal(str(data.get("moq", "1"))),
            order_multiple=Decimal(str(data.get("order_multiple", "1"))),
            lead_time_days=int(data.get("lead_time_days", prod.lead_time_days)),
            is_preferred=bool(data.get("is_preferred", False)),
            is_active=bool(data.get("is_active", True)),
        )
        session.add(sp)
    else:
        for k in ("supplier_sku", "lead_time_days", "is_preferred", "is_active"):
            if k in data and data[k] is not None:
                setattr(sp, k, data[k])
        for dk in ("unit_price", "moq", "order_multiple"):
            if dk in data and data[dk] is not None:
                setattr(sp, dk, Decimal(str(data[dk])))

    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="UPSERT",
        entity_type="supplier_products",
        entity_id=sp.id,
        new_values={"supplier_id": str(supplier_id), "sku": prod.sku, "unit_price": str(sp.unit_price)},
    )
    await session.commit()
    return {
        "id": str(sp.id),
        "supplier_id": str(sp.supplier_id),
        "product_id": str(sp.product_id),
        "sku": prod.sku,
        "product_name": prod.name,
        "supplier_sku": sp.supplier_sku,
        "unit_price": str(sp.unit_price),
        "moq": str(sp.moq),
        "order_multiple": str(sp.order_multiple),
        "lead_time_days": sp.lead_time_days,
        "is_preferred": sp.is_preferred,
        "is_active": sp.is_active,
    }


# ==============================================================================
# 2. REPLENISHMENT SUGGESTIONS & 1-CLICK CONVERT TO PR
# ==============================================================================


async def generate_replenishment_suggestions(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> dict[str, Any]:
    """Generate fresh OPEN ReplenishmentSuggestions from M2 Stockout Risk + open PO net position."""
    wh_stmt = select(Warehouse)
    if scoped_warehouse_ids is not None:
        wh_stmt = wh_stmt.where(Warehouse.id.in_(scoped_warehouse_ids))
        if warehouse_id is None:
            wh_stmt = wh_stmt.where(Warehouse.is_active.is_(True))
    elif warehouse_id:
        wh_stmt = wh_stmt.where(Warehouse.id == warehouse_id)
    else:
        wh_stmt = wh_stmt.where(Warehouse.is_active.is_(True))
    warehouses = (await session.execute(wh_stmt)).scalars().all()

    # Preferred suppliers map
    pref_rows = (
        await session.execute(
            select(SupplierProduct)
            .where(SupplierProduct.is_active.is_(True))
            .order_by(SupplierProduct.is_preferred.desc(), SupplierProduct.unit_price.asc())
        )
    ).scalars().all()
    pref_by_prod: dict[uuid.UUID, SupplierProduct] = {}
    for sp in pref_rows:
        pref_by_prod.setdefault(sp.product_id, sp)

    # Open PO in-flight qty by (warehouse_id, product_id)
    po_rows = (
        await session.execute(
            select(
                PurchaseOrder.warehouse_id,
                PurchaseOrderItem.product_id,
                func.coalesce(
                    func.sum(PurchaseOrderItem.ordered_qty - PurchaseOrderItem.received_qty - PurchaseOrderItem.cancelled_qty),
                    0,
                ),
            )
            .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.po_id)
            .where(PurchaseOrder.status.in_(("APPROVED", "SENT", "PARTIALLY_RECEIVED")))
            .group_by(PurchaseOrder.warehouse_id, PurchaseOrderItem.product_id)
        )
    ).all()
    open_po_map: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = {
        (wid, pid): max(Decimal("0"), Decimal(qty)) for wid, pid, qty in po_rows
    }

    created = 0
    for wh in warehouses:
        # Expire stale OPEN suggestions for this warehouse before generating fresh set
        old_open = (
            await session.execute(
                select(ReplenishmentSuggestion).where(
                    ReplenishmentSuggestion.warehouse_id == wh.id,
                    ReplenishmentSuggestion.status == "OPEN",
                )
            )
        ).scalars().all()
        for old in old_open:
            old.status = "EXPIRED"

        risk_items, _risk_total = await get_stockout_risk_report(
            session,
            warehouse_id=wh.id,
            pagination=PaginationParams(page=1, page_size=500, search=None, sort_by=None, sort_dir="desc"),
        )
        for item in risk_items:
            pid = uuid.UUID(item["product_id"])
            avail = Decimal(item["qty_available"])
            in_flight_inb = Decimal(item["open_in_flight_qty"])
            in_flight_po = open_po_map.get((wh.id, pid), Decimal("0"))
            in_flight_total = max(in_flight_inb, in_flight_po)
            rop = Decimal(item["dynamic_rop"])
            raw_rec = Decimal(item["recommended_order_qty"])
            urgency = str(item.get("urgency", "OK"))

            # Adjust recommendation for in-flight open POs
            adj_rec = max(Decimal("0"), raw_rec - in_flight_po)
            if urgency not in ("CRITICAL", "HIGH", "MEDIUM"):
                continue
            if adj_rec <= 0 and avail + in_flight_total <= rop:
                adj_rec = max(Decimal("10.000"), rop - (avail + in_flight_total))
            if adj_rec <= 0:
                continue

            sp_pref = pref_by_prod.get(pid)
            moq = sp_pref.moq if sp_pref else Decimal("10.000")
            mult = sp_pref.order_multiple if sp_pref else Decimal("1.000")
            final_qty = _round_to_moq_and_multiple(adj_rec, moq, mult)

            session.add(
                ReplenishmentSuggestion(
                    warehouse_id=wh.id,
                    product_id=pid,
                    supplier_id=sp_pref.supplier_id if sp_pref else None,
                    available_qty=avail,
                    in_flight_po_qty=in_flight_total,
                    dynamic_rop=rop,
                    recommended_qty=final_qty,
                    urgency=urgency,
                    status="OPEN",
                    rationale=(
                        f"Khả dụng {avail} + đang về {in_flight_total} ≤ ROP động {rop} "
                        f"(DoS {item.get('days_of_supply', 0)} ngày, làm tròn theo MOQ {moq})."
                    ),
                )
            )
            created += 1

    await session.commit()
    return {"generated_count": created}


async def list_replenishment_suggestions(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    status_filter: str = "OPEN",
    auto_generate_if_empty: bool = True,
) -> list[dict[str, Any]]:
    stmt = (
        select(ReplenishmentSuggestion)
        .options(
            joinedload(ReplenishmentSuggestion.warehouse),
            joinedload(ReplenishmentSuggestion.product),
            joinedload(ReplenishmentSuggestion.supplier),
        )
        .order_by(ReplenishmentSuggestion.generated_at.desc())
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(ReplenishmentSuggestion.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(ReplenishmentSuggestion.warehouse_id == warehouse_id)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(ReplenishmentSuggestion.status == status_filter)

    rows = (await session.execute(stmt.limit(200))).scalars().all()
    if not rows and status_filter == "OPEN" and auto_generate_if_empty:
        await generate_replenishment_suggestions(
            session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_warehouse_ids
        )
        rows = (await session.execute(stmt.limit(200))).scalars().all()

    return [
        {
            "id": str(r.id),
            "warehouse_id": str(r.warehouse_id),
            "warehouse_code": r.warehouse.code if r.warehouse else None,
            "product_id": str(r.product_id),
            "sku": r.product.sku if r.product else None,
            "product_name": r.product.name if r.product else None,
            "supplier_id": str(r.supplier_id) if r.supplier_id else None,
            "supplier_name": r.supplier.name if r.supplier else None,
            "available_qty": str(r.available_qty),
            "in_flight_po_qty": str(r.in_flight_po_qty),
            "dynamic_rop": str(r.dynamic_rop),
            "recommended_qty": str(r.recommended_qty),
            "urgency": r.urgency,
            "status": r.status,
            "pr_id": str(r.pr_id) if r.pr_id else None,
            "rationale": r.rationale,
            "generated_at": r.generated_at.isoformat(),
        }
        for r in rows
    ]


async def dismiss_replenishment_suggestion(
    session: AsyncSession, *, actor: CurrentUser, suggestion_id: uuid.UUID, reason: str | None = None
) -> dict[str, Any]:
    s = await session.get(ReplenishmentSuggestion, suggestion_id)
    if not s:
        raise NotFoundException("Không tìm thấy đề xuất bổ sung tồn kho.")
    enforce_warehouse_scope(actor, s.warehouse_id)
    if s.status != "OPEN":
        raise ConflictException(f"Đề xuất đang ở trạng thái {s.status}, không thể bỏ qua.")
    s.status = "DISMISSED"
    if reason:
        s.rationale = f"{s.rationale or ''} | Bỏ qua: {reason}".strip()
    append_audit_log(
        session,
        actor=actor,
        action="DISMISS",
        entity_type="replenishment_suggestions",
        entity_id=s.id,
        new_values={"status": "DISMISSED", "reason": reason},
    )
    await session.commit()
    return {"id": str(s.id), "status": s.status}


async def convert_suggestions_to_pr(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    suggestion_ids: list[uuid.UUID],
    needed_by: date,
    notes: str | None = None,
) -> dict[str, Any]:
    """Group selected OPEN replenishment suggestions by warehouse into draft PurchaseRequisitions."""
    if not suggestion_ids:
        raise BadRequestException("Vui lòng chọn ít nhất 1 đề xuất bổ sung.")
    rows = (
        await session.execute(
            select(ReplenishmentSuggestion)
            .where(ReplenishmentSuggestion.id.in_(suggestion_ids))
            .options(joinedload(ReplenishmentSuggestion.product))
            .with_for_update(of=ReplenishmentSuggestion)
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    if len(rows) != len(set(suggestion_ids)):
        raise NotFoundException("Một hoặc nhiều đề xuất bổ sung không tồn tại.")
    for r in rows:
        enforce_warehouse_scope(actor, r.warehouse_id)
        if r.status != "OPEN":
            raise ConflictException(f"Đề xuất {r.id} không ở trạng thái OPEN ({r.status}).")

    # Fetch contracted unit prices if available
    sp_rows = (
        await session.execute(select(SupplierProduct).where(SupplierProduct.is_active.is_(True)))
    ).scalars().all()
    sp_price = {(sp.supplier_id, sp.product_id): sp.unit_price for sp in sp_rows}

    by_wh: dict[uuid.UUID, list[ReplenishmentSuggestion]] = {}
    for r in rows:
        by_wh.setdefault(r.warehouse_id, []).append(r)

    created_prs: list[dict[str, Any]] = []
    for wh_id, suggs in by_wh.items():
        pr_code = f"PR-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        total_est = Decimal("0.00")
        pr = PurchaseRequisition(
            pr_code=pr_code,
            warehouse_id=wh_id,
            source_type="REPLENISHMENT",
            status="DRAFT",
            needed_by=needed_by,
            total_est_vnd=Decimal("0.00"),
            notes=notes or f"Tự động tạo từ {len(suggs)} đề xuất bổ sung tồn kho.",
            requested_by=actor.id,
        )
        session.add(pr)
        await session.flush()

        for s in suggs:
            unit_p = (
                sp_price.get((s.supplier_id, s.product_id))
                if s.supplier_id
                else None
            )
            if unit_p is None:
                unit_p = s.product.standard_cost if (s.product and s.product.standard_cost > 0) else Decimal("100000.00")
            line_total = (s.recommended_qty * unit_p).quantize(Decimal("0.01"))
            total_est += line_total
            session.add(
                PurchaseRequisitionItem(
                    pr_id=pr.id,
                    product_id=s.product_id,
                    preferred_supplier_id=s.supplier_id,
                    requested_qty=s.recommended_qty,
                    est_unit_price=unit_p,
                )
            )
            s.status = "CONVERTED_TO_PR"
            s.pr_id = pr.id

        pr.total_est_vnd = total_est
        append_audit_log(
            session,
            actor=actor,
            action="CREATE",
            entity_type="purchase_requisitions",
            entity_id=pr.id,
            new_values={"pr_code": pr_code, "source_type": "REPLENISHMENT", "total_est_vnd": str(total_est)},
        )
        created_prs.append(
            {
                "id": str(pr.id),
                "pr_code": pr.pr_code,
                "warehouse_id": str(pr.warehouse_id),
                "status": pr.status,
                "total_est_vnd": str(pr.total_est_vnd),
                "items_count": len(suggs),
            }
        )

    await session.commit()
    return {"created_prs": created_prs, "count": len(created_prs)}


# ==============================================================================
# 3. PURCHASE REQUISITIONS (PR)
# ==============================================================================


def _ser_pr(pr: PurchaseRequisition) -> dict[str, Any]:
    return {
        "id": str(pr.id),
        "pr_code": pr.pr_code,
        "warehouse_id": str(pr.warehouse_id),
        "warehouse_code": pr.warehouse.code if pr.warehouse else None,
        "source_type": pr.source_type,
        "status": pr.status,
        "needed_by": pr.needed_by.isoformat(),
        "total_est_vnd": str(pr.total_est_vnd),
        "notes": pr.notes,
        "requested_by": str(pr.requested_by),
        "requester_name": pr.requester.full_name if pr.requester else None,
        "approved_by": str(pr.approved_by) if pr.approved_by else None,
        "row_version": pr.row_version,
        "created_at": pr.created_at.isoformat(),
        "items": [
            {
                "id": str(it.id),
                "product_id": str(it.product_id),
                "sku": it.product.sku if it.product else None,
                "product_name": it.product.name if it.product else None,
                "preferred_supplier_id": str(it.preferred_supplier_id) if it.preferred_supplier_id else None,
                "preferred_supplier_name": it.preferred_supplier.name if it.preferred_supplier else None,
                "requested_qty": str(it.requested_qty),
                "est_unit_price": str(it.est_unit_price),
            }
            for it in pr.items
        ],
    }


async def list_purchase_requisitions(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    status_filter: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    stmt = select(PurchaseRequisition).options(
        joinedload(PurchaseRequisition.warehouse),
        joinedload(PurchaseRequisition.requester),
        selectinload(PurchaseRequisition.items).joinedload(PurchaseRequisitionItem.product),
        selectinload(PurchaseRequisition.items).joinedload(PurchaseRequisitionItem.preferred_supplier),
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(PurchaseRequisition.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(PurchaseRequisition.warehouse_id == warehouse_id)
    if status_filter:
        stmt = stmt.where(PurchaseRequisition.status == status_filter)
    rows = (await session.execute(stmt.order_by(PurchaseRequisition.created_at.desc()).limit(limit))).scalars().all()
    return [_ser_pr(pr) for pr in rows]


async def get_purchase_requisition(
    session: AsyncSession, *, pr_id: uuid.UUID, actor: CurrentUser | None = None
) -> dict[str, Any]:
    pr = await session.scalar(
        select(PurchaseRequisition)
        .where(PurchaseRequisition.id == pr_id)
        .options(
            joinedload(PurchaseRequisition.warehouse),
            joinedload(PurchaseRequisition.requester),
            selectinload(PurchaseRequisition.items).joinedload(PurchaseRequisitionItem.product),
            selectinload(PurchaseRequisition.items).joinedload(PurchaseRequisitionItem.preferred_supplier),
        )
    )
    if not pr:
        raise NotFoundException("Không tìm thấy yêu cầu mua hàng (PR).")
    if actor is not None:
        enforce_warehouse_scope(actor, pr.warehouse_id)
    return _ser_pr(pr)


async def create_purchase_requisition(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]
) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["warehouse_id"])
    if not await session.get(Warehouse, data["warehouse_id"]):
        raise NotFoundException("Không tìm thấy nhà kho.")
    items_in = data.get("items") or []
    if not items_in:
        raise BadRequestException("Yêu cầu mua hàng phải có ít nhất 1 dòng sản phẩm.")

    pr_code = f"PR-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    pr = PurchaseRequisition(
        pr_code=pr_code,
        warehouse_id=data["warehouse_id"],
        source_type=data.get("source_type", "MANUAL"),
        status="DRAFT",
        needed_by=data["needed_by"],
        total_est_vnd=Decimal("0.00"),
        notes=data.get("notes"),
        requested_by=actor.id,
    )
    session.add(pr)
    await session.flush()

    total_est = Decimal("0.00")
    for line in items_in:
        prod = await session.get(Product, line["product_id"])
        if not prod:
            raise NotFoundException(f"Không tìm thấy sản phẩm {line['product_id']}.")
        qty = Decimal(str(line["requested_qty"]))
        price = (
            Decimal(str(line["est_unit_price"]))
            if line.get("est_unit_price") is not None
            else (prod.standard_cost if prod.standard_cost > 0 else Decimal("100000.00"))
        )
        pref_sup = line.get("preferred_supplier_id")
        if pref_sup is None:
            sp = await session.scalar(
                select(SupplierProduct)
                .where(SupplierProduct.product_id == prod.id, SupplierProduct.is_active.is_(True))
                .order_by(SupplierProduct.is_preferred.desc())
                .limit(1)
            )
            if sp:
                pref_sup = sp.supplier_id
        total_est += (qty * price).quantize(Decimal("0.01"))
        session.add(
            PurchaseRequisitionItem(
                pr_id=pr.id,
                product_id=prod.id,
                preferred_supplier_id=pref_sup,
                requested_qty=qty,
                est_unit_price=price,
            )
        )
    pr.total_est_vnd = total_est

    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="purchase_requisitions",
        entity_id=pr.id,
        new_values={"pr_code": pr_code, "total_est_vnd": str(total_est)},
    )
    await session.commit()
    return await get_purchase_requisition(session, pr_id=pr.id)


async def update_purchase_requisition(
    session: AsyncSession, *, actor: CurrentUser, pr_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    pr = await session.scalar(
        select(PurchaseRequisition)
        .where(PurchaseRequisition.id == pr_id)
        .options(selectinload(PurchaseRequisition.items))
        .with_for_update(of=PurchaseRequisition)
        .execution_options(populate_existing=True)
    )
    if not pr:
        raise NotFoundException("Không tìm thấy PR.")
    enforce_warehouse_scope(actor, pr.warehouse_id)
    if pr.status != "DRAFT":
        raise InvalidStateTransitionException(f"Chỉ chỉnh sửa được PR ở trạng thái DRAFT (hiện tại: {pr.status}).")
    if "needed_by" in data and data["needed_by"] is not None:
        pr.needed_by = data["needed_by"]
    if "notes" in data:
        pr.notes = data["notes"]
    if "items" in data and data["items"] is not None:
        if not data["items"]:
            raise BadRequestException("PR phải có ít nhất 1 dòng.")
        for old in list(pr.items):
            await session.delete(old)
        await session.flush()
        total_est = Decimal("0.00")
        for line in data["items"]:
            qty = Decimal(str(line["requested_qty"]))
            price = Decimal(str(line.get("est_unit_price", "0")))
            total_est += (qty * price).quantize(Decimal("0.01"))
            session.add(
                PurchaseRequisitionItem(
                    pr_id=pr.id,
                    product_id=line["product_id"],
                    preferred_supplier_id=line.get("preferred_supplier_id"),
                    requested_qty=qty,
                    est_unit_price=price,
                )
            )
        pr.total_est_vnd = total_est
    pr.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="purchase_requisitions",
        entity_id=pr.id,
        new_values={"total_est_vnd": str(pr.total_est_vnd)},
    )
    await session.commit()
    return await get_purchase_requisition(session, pr_id=pr.id)


async def submit_purchase_requisition(
    session: AsyncSession, *, actor: CurrentUser, pr_id: uuid.UUID
) -> dict[str, Any]:
    """Submit PR (DRAFT -> SUBMITTED) and trigger multi-level ApprovalRequest."""
    pr = await session.scalar(
        select(PurchaseRequisition)
        .where(PurchaseRequisition.id == pr_id)
        .options(selectinload(PurchaseRequisition.items))
        .with_for_update(of=PurchaseRequisition)
        .execution_options(populate_existing=True)
    )
    if not pr:
        raise NotFoundException("Không tìm thấy PR.")
    enforce_warehouse_scope(actor, pr.warehouse_id)
    if pr.status != "DRAFT":
        raise InvalidStateTransitionException(f"Chỉ gửi duyệt được PR ở trạng thái DRAFT (hiện tại: {pr.status}).")
    if not pr.items:
        raise BadRequestException("PR không có dòng hàng nào để gửi duyệt.")

    if get_settings().feature_workflows:
        auto_ok, apr_req = await initiate_approval_workflow(
            session,
            actor=actor,
            entity_type="PURCHASE_REQUISITION",
            entity_id=pr.id,
            entity_code=pr.pr_code,
            amount_vnd=pr.total_est_vnd,
            summary=f"Phê duyệt PR {pr.pr_code} ({len(pr.items)} dòng, ước tính {pr.total_est_vnd} VND)",
        )
    else:
        auto_ok, apr_req = True, None
    if auto_ok:
        pr.status = "APPROVED"
        pr.approved_by = actor.id
    else:
        pr.status = "SUBMITTED"
    pr.row_version += 1

    append_audit_log(
        session,
        actor=actor,
        action="SUBMIT",
        entity_type="purchase_requisitions",
        entity_id=pr.id,
        new_values={
            "status": pr.status,
            "approval_request_id": str(apr_req.id) if apr_req else None,
        },
    )
    await session.commit()
    res = await get_purchase_requisition(session, pr_id=pr.id)
    res["approval_request_id"] = str(apr_req.id) if apr_req else None
    res["approval_total_levels"] = apr_req.total_levels if apr_req else 0
    return res


async def convert_pr_to_pos(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    pr_id: uuid.UUID,
    default_supplier_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Split an APPROVED PurchaseRequisition's lines by preferred supplier into draft PurchaseOrders."""
    pr = await session.scalar(
        select(PurchaseRequisition)
        .where(PurchaseRequisition.id == pr_id)
        .options(selectinload(PurchaseRequisition.items))
        .with_for_update(of=PurchaseRequisition)
        .execution_options(populate_existing=True)
    )
    if not pr:
        raise NotFoundException("Không tìm thấy PR.")
    enforce_warehouse_scope(actor, pr.warehouse_id)
    if pr.status != "APPROVED":
        raise InvalidStateTransitionException(f"Chỉ chuyển đổi PR đã APPROVED thành PO (hiện tại: {pr.status}).")

    fallback_sup = default_supplier_id
    if fallback_sup is None:
        first_sup = await session.scalar(select(Supplier.id).where(Supplier.is_active.is_(True)).limit(1))
        fallback_sup = first_sup

    by_sup: dict[uuid.UUID, list[PurchaseRequisitionItem]] = {}
    for item in pr.items:
        sup_id = item.preferred_supplier_id or fallback_sup
        if not sup_id:
            raise BadRequestException("Không xác định được nhà cung cấp mặc định cho dòng hàng trong PR.")
        by_sup.setdefault(sup_id, []).append(item)

    created_pos: list[dict[str, Any]] = []
    for sup_id, lines in by_sup.items():
        po_code = f"PO-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        total_amt = sum(((ln.requested_qty * ln.est_unit_price).quantize(Decimal("0.01")) for ln in lines), Decimal("0.00"))
        po = PurchaseOrder(
            po_code=po_code,
            pr_id=pr.id,
            warehouse_id=pr.warehouse_id,
            supplier_id=sup_id,
            status="DRAFT",
            expected_delivery_date=pr.needed_by,
            total_amount=total_amt,
            notes=f"Tạo từ PR {pr.pr_code}",
            created_by=actor.id,
        )
        session.add(po)
        await session.flush()
        for ln in lines:
            session.add(
                PurchaseOrderItem(
                    po_id=po.id,
                    product_id=ln.product_id,
                    ordered_qty=ln.requested_qty,
                    unit_price=ln.est_unit_price,
                )
            )
        created_pos.append(
            {
                "id": str(po.id),
                "po_code": po.po_code,
                "supplier_id": str(sup_id),
                "status": po.status,
                "total_amount": str(po.total_amount),
                "items_count": len(lines),
            }
        )

    pr.status = "CONVERTED"
    pr.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="CONVERT_TO_PO",
        entity_type="purchase_requisitions",
        entity_id=pr.id,
        new_values={"pr_code": pr.pr_code, "created_po_codes": [p["po_code"] for p in created_pos]},
    )
    await session.commit()
    return {"pr_id": str(pr.id), "status": pr.status, "purchase_orders": created_pos}


# ==============================================================================
# 4. PURCHASE ORDERS (PO) & MULTI-TRUCK PARTIAL EXPECTED RECEIVING
# ==============================================================================


def _ser_po(po: PurchaseOrder) -> dict[str, Any]:
    total_ordered = sum((it.ordered_qty for it in po.items), Decimal("0"))
    total_received = sum((it.received_qty for it in po.items), Decimal("0"))
    pct = round(float(total_received / total_ordered) * 100.0, 2) if total_ordered > 0 else 0.0
    return {
        "id": str(po.id),
        "po_code": po.po_code,
        "pr_id": str(po.pr_id) if po.pr_id else None,
        "warehouse_id": str(po.warehouse_id),
        "warehouse_code": po.warehouse.code if po.warehouse else None,
        "supplier_id": str(po.supplier_id),
        "supplier_name": po.supplier.name if po.supplier else None,
        "status": po.status,
        "expected_delivery_date": po.expected_delivery_date.isoformat(),
        "total_amount": str(po.total_amount),
        "received_progress_pct": pct,
        "notes": po.notes,
        "created_by": str(po.created_by),
        "approved_by": str(po.approved_by) if po.approved_by else None,
        "sent_at": po.sent_at.isoformat() if po.sent_at else None,
        "row_version": po.row_version,
        "created_at": po.created_at.isoformat(),
        "items": [
            {
                "id": str(it.id),
                "product_id": str(it.product_id),
                "sku": it.product.sku if it.product else None,
                "product_name": it.product.name if it.product else None,
                "ordered_qty": str(it.ordered_qty),
                "received_qty": str(it.received_qty),
                "cancelled_qty": str(it.cancelled_qty),
                "remaining_qty": str(max(Decimal("0"), it.ordered_qty - it.received_qty - it.cancelled_qty)),
                "unit_price": str(it.unit_price),
            }
            for it in po.items
        ],
    }


async def list_purchase_orders(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    supplier_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    stmt = select(PurchaseOrder).options(
        joinedload(PurchaseOrder.warehouse),
        joinedload(PurchaseOrder.supplier),
        selectinload(PurchaseOrder.items).joinedload(PurchaseOrderItem.product),
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(PurchaseOrder.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(PurchaseOrder.warehouse_id == warehouse_id)
    if supplier_id:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status_filter:
        stmt = stmt.where(PurchaseOrder.status == status_filter)
    rows = (await session.execute(stmt.order_by(PurchaseOrder.created_at.desc()).limit(limit))).scalars().all()
    return [_ser_po(po) for po in rows]


async def get_purchase_order(
    session: AsyncSession, *, po_id: uuid.UUID, actor: CurrentUser | None = None
) -> dict[str, Any]:
    po = await session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .options(
            joinedload(PurchaseOrder.warehouse),
            joinedload(PurchaseOrder.supplier),
            selectinload(PurchaseOrder.items).joinedload(PurchaseOrderItem.product),
        )
    )
    if not po:
        raise NotFoundException("Không tìm thấy đơn đặt hàng (PO).")
    if actor is not None:
        enforce_warehouse_scope(actor, po.warehouse_id)
    return _ser_po(po)


async def create_purchase_order(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]
) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["warehouse_id"])
    if not await session.get(Warehouse, data["warehouse_id"]):
        raise NotFoundException("Không tìm thấy kho.")
    if not await session.get(Supplier, data["supplier_id"]):
        raise NotFoundException("Không tìm thấy nhà cung cấp.")
    items_in = data.get("items") or []
    if not items_in:
        raise BadRequestException("PO phải có ít nhất 1 dòng hàng.")

    po_code = f"PO-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    po = PurchaseOrder(
        po_code=po_code,
        pr_id=data.get("pr_id"),
        warehouse_id=data["warehouse_id"],
        supplier_id=data["supplier_id"],
        status="DRAFT",
        expected_delivery_date=data["expected_delivery_date"],
        total_amount=Decimal("0.00"),
        notes=data.get("notes"),
        created_by=actor.id,
    )
    session.add(po)
    await session.flush()

    total_amt = Decimal("0.00")
    for ln in items_in:
        prod = await session.get(Product, ln["product_id"])
        if not prod:
            raise NotFoundException(f"Không tìm thấy sản phẩm {ln['product_id']}.")
        qty = Decimal(str(ln["ordered_qty"]))
        price = (
            Decimal(str(ln["unit_price"]))
            if ln.get("unit_price") is not None
            else (prod.standard_cost if prod.standard_cost > 0 else Decimal("100000.00"))
        )
        total_amt += (qty * price).quantize(Decimal("0.01"))
        session.add(
            PurchaseOrderItem(po_id=po.id, product_id=prod.id, ordered_qty=qty, unit_price=price)
        )
    po.total_amount = total_amt

    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="purchase_orders",
        entity_id=po.id,
        new_values={"po_code": po_code, "total_amount": str(total_amt)},
    )
    await session.commit()
    return await get_purchase_order(session, po_id=po.id)


async def update_purchase_order(
    session: AsyncSession, *, actor: CurrentUser, po_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    po = await session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .options(selectinload(PurchaseOrder.items))
        .with_for_update(of=PurchaseOrder)
        .execution_options(populate_existing=True)
    )
    if not po:
        raise NotFoundException("Không tìm thấy PO.")
    enforce_warehouse_scope(actor, po.warehouse_id)
    if po.status != "DRAFT":
        raise InvalidStateTransitionException(f"Chỉ sửa được PO ở trạng thái DRAFT (hiện tại: {po.status}).")
    if "expected_delivery_date" in data and data["expected_delivery_date"] is not None:
        po.expected_delivery_date = data["expected_delivery_date"]
    if "notes" in data:
        po.notes = data["notes"]
    if "items" in data and data["items"] is not None:
        if not data["items"]:
            raise BadRequestException("PO phải có ít nhất 1 dòng hàng.")
        for old in list(po.items):
            await session.delete(old)
        await session.flush()
        total_amt = Decimal("0.00")
        for ln in data["items"]:
            qty = Decimal(str(ln["ordered_qty"]))
            price = Decimal(str(ln.get("unit_price", "0")))
            total_amt += (qty * price).quantize(Decimal("0.01"))
            session.add(PurchaseOrderItem(po_id=po.id, product_id=ln["product_id"], ordered_qty=qty, unit_price=price))
        po.total_amount = total_amt
    po.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="purchase_orders",
        entity_id=po.id,
        new_values={"total_amount": str(po.total_amount)},
    )
    await session.commit()
    return await get_purchase_order(session, po_id=po.id)


async def approve_purchase_order(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    po_id: uuid.UUID,
    use_workflow: bool = False,
) -> dict[str, Any]:
    """Approve PO directly (with Maker-Checker) or initiate multi-level ApprovalRequest."""
    po = await session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not po:
        raise NotFoundException("Không tìm thấy PO.")
    enforce_warehouse_scope(actor, po.warehouse_id)
    if po.status != "DRAFT":
        raise InvalidStateTransitionException(f"Chỉ phê duyệt được PO ở trạng thái DRAFT (hiện tại: {po.status}).")

    if use_workflow and get_settings().feature_workflows:
        auto_ok, apr_req = await initiate_approval_workflow(
            session,
            actor=actor,
            entity_type="PURCHASE_ORDER",
            entity_id=po.id,
            entity_code=po.po_code,
            amount_vnd=po.total_amount,
            summary=f"Phê duyệt PO {po.po_code} ({po.total_amount} VND)",
        )
        if auto_ok:
            po.status = "APPROVED"
            po.approved_by = actor.id
            po.row_version += 1
        await session.commit()
        res = await get_purchase_order(session, po_id=po.id)
        res["approval_request_id"] = str(apr_req.id) if apr_req else None
        return res

    if po.created_by == actor.id and "SUPER_ADMIN" not in actor.roles:
        raise ConflictException("Maker-Checker: Người tạo PO không thể tự phê duyệt.", code="MAKER_CHECKER_VIOLATION")

    po.status = "APPROVED"
    po.approved_by = actor.id
    po.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="APPROVE",
        entity_type="purchase_orders",
        entity_id=po.id,
        new_values={"po_code": po.po_code, "status": "APPROVED"},
    )
    await session.commit()
    return await get_purchase_order(session, po_id=po.id)


async def send_purchase_order(
    session: AsyncSession, *, actor: CurrentUser, po_id: uuid.UUID
) -> dict[str, Any]:
    po = await session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .options(joinedload(PurchaseOrder.supplier))
        .with_for_update(of=PurchaseOrder)
        .execution_options(populate_existing=True)
    )
    if not po:
        raise NotFoundException("Không tìm thấy PO.")
    enforce_warehouse_scope(actor, po.warehouse_id)
    if po.status != "APPROVED":
        raise InvalidStateTransitionException(f"Chỉ gửi được PO đã APPROVED cho nhà cung cấp (hiện tại: {po.status}).")
    po.status = "SENT"
    po.sent_at = datetime.now(UTC)
    po.row_version += 1

    enqueue_notification(
        session,
        channel="EMAIL",
        recipient_address=po.supplier.email if po.supplier else None,
        subject=f"Đơn đặt hàng mới {po.po_code} từ SmartWMS",
        payload={
            "po_id": str(po.id),
            "po_code": po.po_code,
            "expected_delivery_date": po.expected_delivery_date.isoformat(),
            "total_amount": str(po.total_amount),
        },
    )
    append_audit_log(
        session,
        actor=actor,
        action="SEND_TO_SUPPLIER",
        entity_type="purchase_orders",
        entity_id=po.id,
        new_values={"po_code": po.po_code, "status": "SENT"},
    )
    await session.commit()
    return await get_purchase_order(session, po_id=po.id)


async def create_inbound_from_po(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    po_id: uuid.UUID,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Spawn a CONFIRMED InboundOrder (ASN/GRN) for selected remaining quantities of an open PO."""
    po = await session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .options(selectinload(PurchaseOrder.items))
        .with_for_update(of=PurchaseOrder)
        .execution_options(populate_existing=True)
    )
    if not po:
        raise NotFoundException("Không tìm thấy PO.")
    enforce_warehouse_scope(actor, po.warehouse_id)
    if po.status not in ("APPROVED", "SENT", "PARTIALLY_RECEIVED"):
        raise InvalidStateTransitionException(
            f"Chỉ tạo phiếu nhập từ PO ở trạng thái APPROVED/SENT/PARTIALLY_RECEIVED (hiện tại: {po.status})."
        )

    po_items_map = {it.id: it for it in po.items}
    req_lines = data.get("items") or []
    if not req_lines:
        # Default: receive all remaining open quantities on the PO
        req_lines = [
            {
                "purchase_order_item_id": it.id,
                "expected_qty": max(Decimal("0"), it.ordered_qty - it.received_qty - it.cancelled_qty),
            }
            for it in po.items
            if (it.ordered_qty - it.received_qty - it.cancelled_qty) > 0
        ]
    if not req_lines:
        raise BadRequestException("PO không còn số lượng mở nào để tạo phiếu nhập.")

    order_code = f"INB-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    inb = InboundOrder(
        order_code=order_code,
        purchase_order_id=po.id,
        warehouse_id=po.warehouse_id,
        supplier_id=po.supplier_id,
        status="CONFIRMED",
        expected_date=data.get("expected_date") or po.expected_delivery_date,
        asn_number=data.get("asn_number") or f"ASN-{po.po_code}-{uuid.uuid4().hex[:4].upper()}",
        carrier_name=data.get("carrier_name"),
        vehicle_plate=data.get("vehicle_plate"),
        bol_number=data.get("bol_number"),
        total_amount=Decimal("0.00"),
        notes=data.get("notes") or f"Phiếu nhập từ {po.po_code}",
        created_by=actor.id,
        approved_by=actor.id,
    )
    session.add(inb)
    await session.flush()

    total_amt = Decimal("0.00")
    created_items: list[dict[str, Any]] = []
    for ln in req_lines:
        poi = po_items_map.get(ln["purchase_order_item_id"])
        if not poi:
            raise NotFoundException(f"Dòng PO {ln['purchase_order_item_id']} không thuộc {po.po_code}.")
        qty = Decimal(str(ln["expected_qty"]))
        remaining = max(Decimal("0"), poi.ordered_qty - poi.received_qty - poi.cancelled_qty)
        if qty <= 0:
            raise BadRequestException("Số lượng dự kiến nhập phải > 0.")
        if qty > remaining * Decimal("1.10"):
            raise UnprocessableEntityException(
                f"Số lượng tạo ASN ({qty}) vượt quá phần còn lại của PO ({remaining})."
            )
        it = InboundOrderItem(
            inbound_order_id=inb.id,
            purchase_order_item_id=poi.id,
            product_id=poi.product_id,
            expected_qty=qty,
            unit_price=poi.unit_price,
        )
        session.add(it)
        await session.flush()
        total_amt += (qty * poi.unit_price).quantize(Decimal("0.01"))
        created_items.append(
            {
                "id": str(it.id),
                "purchase_order_item_id": str(poi.id),
                "product_id": str(poi.product_id),
                "expected_qty": str(qty),
                "unit_price": str(poi.unit_price),
            }
        )

    inb.total_amount = total_amt
    if po.status == "APPROVED":
        po.status = "SENT"
        po.sent_at = po.sent_at or datetime.now(UTC)

    append_audit_log(
        session,
        actor=actor,
        action="CREATE_INBOUND_FROM_PO",
        entity_type="purchase_orders",
        entity_id=po.id,
        new_values={"po_code": po.po_code, "inbound_order_code": order_code, "asn_number": inb.asn_number},
    )
    await session.commit()
    return {
        "id": str(inb.id),
        "order_code": inb.order_code,
        "purchase_order_id": str(po.id),
        "po_code": po.po_code,
        "asn_number": inb.asn_number,
        "status": inb.status,
        "expected_date": inb.expected_date.isoformat(),
        "total_amount": str(inb.total_amount),
        "items": created_items,
    }


async def close_purchase_order(
    session: AsyncSession, *, actor: CurrentUser, po_id: uuid.UUID, reason: str | None = None
) -> dict[str, Any]:
    po = await session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .options(selectinload(PurchaseOrder.items))
        .with_for_update(of=PurchaseOrder)
        .execution_options(populate_existing=True)
    )
    if not po:
        raise NotFoundException("Không tìm thấy PO.")
    enforce_warehouse_scope(actor, po.warehouse_id)
    if po.status in ("CLOSED", "CANCELLED"):
        raise ConflictException(f"PO đã ở trạng thái {po.status}.")

    for it in po.items:
        rem = max(Decimal("0"), it.ordered_qty - it.received_qty - it.cancelled_qty)
        if rem > 0:
            it.cancelled_qty += rem
    po.status = "CLOSED"
    if reason:
        po.notes = f"{po.notes or ''}\n[Đóng PO]: {reason}".strip()
    po.row_version += 1

    append_audit_log(
        session,
        actor=actor,
        action="CLOSE",
        entity_type="purchase_orders",
        entity_id=po.id,
        new_values={"po_code": po.po_code, "status": "CLOSED", "reason": reason},
    )
    await session.commit()
    return await get_purchase_order(session, po_id=po.id)


async def get_expected_receiving_schedule(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    days_ahead: int = 30,
) -> dict[str, Any]:
    """Aggregate upcoming expected arrivals from open POs and CONFIRMED/RECEIVING InboundOrders sorted by ETA."""
    today = date.today()
    horizon = today + timedelta(days=days_ahead)

    po_stmt = (
        select(PurchaseOrder)
        .where(
            PurchaseOrder.status.in_(("APPROVED", "SENT", "PARTIALLY_RECEIVED")),
            PurchaseOrder.expected_delivery_date <= horizon,
        )
        .options(
            joinedload(PurchaseOrder.warehouse),
            joinedload(PurchaseOrder.supplier),
            selectinload(PurchaseOrder.items),
        )
        .order_by(PurchaseOrder.expected_delivery_date.asc())
    )
    if scoped_warehouse_ids is not None:
        po_stmt = po_stmt.where(PurchaseOrder.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        po_stmt = po_stmt.where(PurchaseOrder.warehouse_id == warehouse_id)
    open_pos = (await session.execute(po_stmt)).scalars().all()

    inb_stmt = (
        select(InboundOrder)
        .where(
            InboundOrder.status.in_(("CONFIRMED", "RECEIVING")),
            InboundOrder.expected_date <= horizon,
        )
        .options(
            joinedload(InboundOrder.warehouse),
            joinedload(InboundOrder.supplier),
            selectinload(InboundOrder.items),
        )
        .order_by(InboundOrder.expected_date.asc())
    )
    if scoped_warehouse_ids is not None:
        inb_stmt = inb_stmt.where(InboundOrder.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        inb_stmt = inb_stmt.where(InboundOrder.warehouse_id == warehouse_id)
    open_inbs = (await session.execute(inb_stmt)).scalars().all()

    arrivals: list[dict[str, Any]] = []
    for po in open_pos:
        rem_qty = sum(
            (max(Decimal("0"), it.ordered_qty - it.received_qty - it.cancelled_qty) for it in po.items),
            Decimal("0"),
        )
        if rem_qty <= 0:
            continue
        arrivals.append(
            {
                "kind": "PURCHASE_ORDER",
                "id": str(po.id),
                "code": po.po_code,
                "warehouse_code": po.warehouse.code if po.warehouse else None,
                "supplier_name": po.supplier.name if po.supplier else None,
                "status": po.status,
                "expected_date": po.expected_delivery_date.isoformat(),
                "is_overdue": po.expected_delivery_date < today,
                "remaining_qty": str(rem_qty),
                "lines_count": len(po.items),
            }
        )

    for inb in open_inbs:
        rem_qty = sum((max(Decimal("0"), it.expected_qty - it.received_qty) for it in inb.items), Decimal("0"))
        arrivals.append(
            {
                "kind": "INBOUND_ASN",
                "id": str(inb.id),
                "code": inb.order_code,
                "asn_number": inb.asn_number,
                "carrier_name": inb.carrier_name,
                "vehicle_plate": inb.vehicle_plate,
                "warehouse_code": inb.warehouse.code if inb.warehouse else None,
                "supplier_name": inb.supplier.name if inb.supplier else None,
                "status": inb.status,
                "expected_date": inb.expected_date.isoformat(),
                "is_overdue": inb.expected_date < today,
                "remaining_qty": str(rem_qty),
                "lines_count": len(inb.items),
            }
        )

    arrivals.sort(key=lambda x: (x["expected_date"], x["code"]))
    return {
        "as_of": today.isoformat(),
        "days_ahead": days_ahead,
        "overdue_count": sum(1 for a in arrivals if a["is_overdue"]),
        "total_expected_arrivals": len(arrivals),
        "arrivals": arrivals,
    }


# ==============================================================================
# 5. PERSISTED SUPPLIER EVALUATION SCORECARDS
# ==============================================================================


async def compute_and_persist_supplier_scorecards(
    session: AsyncSession,
    *,
    period_start: date | None = None,
    period_end: date | None = None,
) -> dict[str, Any]:
    """Compute objective SupplierScorecards (35% QC + 30% OTD + 25% Fill Rate + 10% Recall-Free)."""
    end_d = period_end or date.today()
    start_d = period_start or (end_d - timedelta(days=90))

    suppliers = (await session.execute(select(Supplier).order_by(Supplier.code.asc()))).scalars().all()
    upserted = 0
    results: list[dict[str, Any]] = []

    for sup in suppliers:
        inbs = (
            await session.execute(
                select(InboundOrder)
                .where(
                    InboundOrder.supplier_id == sup.id,
                    InboundOrder.status.in_(("RECEIVING", "QC_PENDING", "PUTAWAY", "COMPLETED")),
                    InboundOrder.expected_date >= start_d,
                    InboundOrder.expected_date <= end_d,
                )
                .options(selectinload(InboundOrder.items))
            )
        ).scalars().all()

        total_orders = len(inbs)
        on_time = 0
        expected_sum = Decimal("0")
        received_sum = Decimal("0")
        lead_times: list[float] = []

        for o in inbs:
            rec_d = o.received_at.date() if o.received_at else o.expected_date
            if rec_d <= o.expected_date:
                on_time += 1
            lt = max(0.0, (rec_d - o.created_at.date()).days)
            lead_times.append(float(lt))
            for it in o.items:
                expected_sum += it.expected_qty
                received_sum += it.received_qty

        otd_pct = round((on_time / total_orders) * 100.0, 2) if total_orders > 0 else 0.0
        fill_pct = round(min(100.0, float(received_sum / expected_sum) * 100.0), 2) if expected_sum > 0 else 0.0

        qc_rows = (
            await session.execute(
                select(QualityInspection.result)
                .join(Batch, Batch.id == QualityInspection.batch_id)
                .where(
                    Batch.supplier_id == sup.id,
                    func.date(QualityInspection.inspected_at) >= start_d,
                    func.date(QualityInspection.inspected_at) <= end_d,
                )
            )
        ).scalars().all()
        if qc_rows:
            qc_pass = sum(1 for r in qc_rows if r in ("PASS", "CONDITIONAL_PASS"))
            qc_pct = round((qc_pass / len(qc_rows)) * 100.0, 2)
        else:
            qc_pct = 100.0 if total_orders > 0 else 0.0

        recalls_cnt = int(
            (
                await session.scalar(
                    select(func.count(BatchRecall.id))
                    .join(Batch, Batch.id == BatchRecall.batch_id)
                    .where(
                        Batch.supplier_id == sup.id,
                        func.date(BatchRecall.initiated_at) >= start_d,
                        func.date(BatchRecall.initiated_at) <= end_d,
                    )
                )
            )
            or 0
        )

        recall_score = max(0.0, 100.0 - recalls_cnt * 50.0)
        if total_orders == 0:
            composite = 0.0
            tier = "INSUFFICIENT_DATA"
        else:
            composite = round(0.35 * qc_pct + 0.30 * otd_pct + 0.25 * fill_pct + 0.10 * recall_score, 2)
            if total_orders < 2:
                tier = "INSUFFICIENT_DATA"
            elif composite >= 90.0:
                tier = "A"
            elif composite >= 75.0:
                tier = "B"
            elif composite >= 60.0:
                tier = "C"
            else:
                tier = "WATCHLIST"

        avg_lt = Decimal(str(round(statistics.mean(lead_times), 2))) if lead_times else None
        std_lt = Decimal(str(round(statistics.pstdev(lead_times), 2))) if len(lead_times) > 1 else Decimal("0.00")

        sc = await session.scalar(
            select(SupplierScorecard).where(
                SupplierScorecard.supplier_id == sup.id,
                SupplierScorecard.period_start == start_d,
                SupplierScorecard.period_end == end_d,
            )
        )
        if sc is None:
            sc = SupplierScorecard(
                supplier_id=sup.id,
                period_start=start_d,
                period_end=end_d,
                tier=tier,
            )
            session.add(sc)

        sc.total_orders = total_orders
        sc.on_time_delivery_pct = Decimal(str(otd_pct))
        sc.fill_rate_pct = Decimal(str(fill_pct))
        sc.qc_pass_rate_pct = Decimal(str(qc_pct))
        sc.avg_lead_time_days = avg_lt
        sc.lead_time_stddev_days = std_lt if lead_times else None
        sc.recall_incidents = recalls_cnt
        sc.composite_score = Decimal(str(composite))
        sc.tier = tier
        sc.computed_at = datetime.now(UTC)

        if total_orders >= 2:
            sup.rating = Decimal(str(round(composite / 20.0, 2)))

        upserted += 1
        results.append(
            {
                "supplier_id": str(sup.id),
                "supplier_code": sup.code,
                "supplier_name": sup.name,
                "period_start": start_d.isoformat(),
                "period_end": end_d.isoformat(),
                "total_orders": total_orders,
                "on_time_delivery_pct": otd_pct,
                "fill_rate_pct": fill_pct,
                "qc_pass_rate_pct": qc_pct,
                "avg_lead_time_days": float(avg_lt) if avg_lt is not None else None,
                "lead_time_stddev_days": float(std_lt) if lead_times else None,
                "recall_incidents": recalls_cnt,
                "composite_score": composite,
                "tier": tier,
            }
        )

    await session.commit()
    return {
        "period_start": start_d.isoformat(),
        "period_end": end_d.isoformat(),
        "records_processed": upserted,
        "evaluations": results,
    }


async def list_supplier_evaluations(
    session: AsyncSession,
    *,
    period_start: date | None = None,
    period_end: date | None = None,
) -> dict[str, Any]:
    """Return latest persisted supplier scorecards, auto-computing if none exist for the period."""
    end_d = period_end or date.today()
    start_d = period_start or (end_d - timedelta(days=90))
    rows = (
        await session.execute(
            select(SupplierScorecard)
            .where(SupplierScorecard.period_start == start_d, SupplierScorecard.period_end == end_d)
            .options(joinedload(SupplierScorecard.supplier))
            .order_by(SupplierScorecard.composite_score.desc())
        )
    ).scalars().all()
    if not rows:
        return await compute_and_persist_supplier_scorecards(session, period_start=start_d, period_end=end_d)

    return {
        "period_start": start_d.isoformat(),
        "period_end": end_d.isoformat(),
        "records_processed": len(rows),
        "evaluations": [
            {
                "id": str(sc.id),
                "supplier_id": str(sc.supplier_id),
                "supplier_code": sc.supplier.code if sc.supplier else None,
                "supplier_name": sc.supplier.name if sc.supplier else None,
                "period_start": sc.period_start.isoformat(),
                "period_end": sc.period_end.isoformat(),
                "total_orders": sc.total_orders,
                "on_time_delivery_pct": float(sc.on_time_delivery_pct),
                "fill_rate_pct": float(sc.fill_rate_pct),
                "qc_pass_rate_pct": float(sc.qc_pass_rate_pct),
                "avg_lead_time_days": float(sc.avg_lead_time_days) if sc.avg_lead_time_days is not None else None,
                "lead_time_stddev_days": float(sc.lead_time_stddev_days) if sc.lead_time_stddev_days is not None else None,
                "recall_incidents": sc.recall_incidents,
                "composite_score": float(sc.composite_score),
                "tier": sc.tier,
                "computed_at": sc.computed_at.isoformat(),
            }
            for sc in rows
        ],
    }


async def get_supplier_scorecard_history(session: AsyncSession, *, supplier_id: uuid.UUID) -> dict[str, Any]:
    sup = await session.get(Supplier, supplier_id)
    if not sup:
        raise NotFoundException("Không tìm thấy nhà cung cấp.")
    rows = (
        await session.execute(
            select(SupplierScorecard)
            .where(SupplierScorecard.supplier_id == supplier_id)
            .order_by(SupplierScorecard.period_end.desc())
            .limit(12)
        )
    ).scalars().all()
    if not rows:
        await compute_and_persist_supplier_scorecards(session)
        rows = (
            await session.execute(
                select(SupplierScorecard)
                .where(SupplierScorecard.supplier_id == supplier_id)
                .order_by(SupplierScorecard.period_end.desc())
                .limit(12)
            )
        ).scalars().all()

    return {
        "supplier_id": str(sup.id),
        "supplier_code": sup.code,
        "supplier_name": sup.name,
        "current_rating": str(sup.rating),
        "history": [
            {
                "id": str(sc.id),
                "period_start": sc.period_start.isoformat(),
                "period_end": sc.period_end.isoformat(),
                "total_orders": sc.total_orders,
                "on_time_delivery_pct": float(sc.on_time_delivery_pct),
                "fill_rate_pct": float(sc.fill_rate_pct),
                "qc_pass_rate_pct": float(sc.qc_pass_rate_pct),
                "avg_lead_time_days": float(sc.avg_lead_time_days) if sc.avg_lead_time_days is not None else None,
                "recall_incidents": sc.recall_incidents,
                "composite_score": float(sc.composite_score),
                "tier": sc.tier,
            }
            for sc in rows
        ],
    }
