"""Routers for Alerts (MOD-16), Dashboard (MOD-01), Reports (MOD-15), Audit/Settings (MOD-18), Optimization (MOD-14)."""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import Integer, cast, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.api.dependencies.auth import (
    CurrentUser,
    enforce_warehouse_scope,
    get_client_ip,
    require_permissions,
    resolve_scoped_warehouse_ids,
)
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.common import ok_response
from app.application.services import optimization_service as opt_svc
from app.application.services.audit_helper import append_audit_log
from app.application.services.batch_inventory_service import enforce_batch_warehouse_scope
from app.core.feature_flags import is_feature_enabled, require_feature
from app.domain.exceptions import ForbiddenException, NotFoundException, UnprocessableEntityException
from app.infrastructure.cache.settings_cache import settings_cache
from app.infrastructure.db.models import (
    Alert,
    AlertDelivery,
    AuditLog,
    Batch,
    BatchRecall,
    InboundOrder,
    InboundOrderItem,
    InventoryAdjustment,
    InventoryStock,
    OptimizationRecommendation,
    OptimizationRun,
    OutboundOrder,
    OutboundOrderItem,
    Product,
    QualityInspection,
    Supplier,
    SystemSetting,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)
from app.infrastructure.db.session import get_async_session
from app.infrastructure.exporters import DEFAULT_EXPORT_REGISTRY

router = APIRouter(tags=["Dashboard, Alerts, Reports, Audit & Optimization"])


# ==============================================================================
# MOD-01: DASHBOARD OVERVIEW
# ==============================================================================


@router.get("/dashboard/overview")
async def dashboard_overview(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    user: CurrentUser = Depends(require_permissions("dashboard:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stk_stmt = select(
        func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
        func.coalesce(func.sum(InventoryStock.qty_reserved), 0),
        func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
    )
    if scoped_wh_ids is not None:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
    on_hand, reserved, quarantined = (await session.execute(stk_stmt)).one()
    on_hand_d, reserved_d, quarantined_d = Decimal(on_hand), Decimal(reserved), Decimal(quarantined)

    exp_setting = await session.get(SystemSetting, "expiry_warning_days")
    expiry_warning_days = 30
    if exp_setting is not None and isinstance(exp_setting.value, int) and not isinstance(exp_setting.value, bool):
        expiry_warning_days = max(1, min(365, exp_setting.value))

    pending_qc_stmt = select(func.count(func.distinct(Batch.id))).select_from(Batch).where(Batch.status == "PENDING_QC")
    exp_soon_stmt = (
        select(func.count(func.distinct(Batch.id)))
        .select_from(Batch)
        .where(
            Batch.status == "RELEASED",
            Batch.expiry_date.is_not(None),
            Batch.expiry_date <= date.today() + timedelta(days=expiry_warning_days),
        )
    )
    open_alerts_stmt = (
        select(func.count())
        .select_from(Alert)
        .where(Alert.status.in_(("OPEN", "ACKNOWLEDGED")), Alert.severity.in_(("HIGH", "CRITICAL")))
    )
    total_bins_stmt = select(func.count()).select_from(WarehouseBin)
    occ_bins_stmt = select(func.count(func.distinct(InventoryStock.bin_id))).select_from(InventoryStock).where(
        InventoryStock.qty_on_hand > 0
    )
    zone_stmt = (
        select(
            WarehouseZone.code,
            WarehouseZone.zone_type,
            func.count(func.distinct(WarehouseBin.id)),
            func.count(func.distinct(InventoryStock.bin_id)),
        )
        .select_from(WarehouseZone)
        .join(WarehouseRack, WarehouseRack.zone_id == WarehouseZone.id)
        .join(WarehouseLevel, WarehouseLevel.rack_id == WarehouseRack.id)
        .join(WarehouseBin, WarehouseBin.level_id == WarehouseLevel.id)
        .outerjoin(
            InventoryStock,
            (InventoryStock.bin_id == WarehouseBin.id) & (InventoryStock.qty_on_hand > 0),
        )
    )
    if scoped_wh_ids is not None:
        pending_qc_stmt = pending_qc_stmt.join(InventoryStock, InventoryStock.batch_id == Batch.id).where(
            InventoryStock.warehouse_id.in_(scoped_wh_ids), InventoryStock.qty_on_hand > 0
        )
        exp_soon_stmt = exp_soon_stmt.join(InventoryStock, InventoryStock.batch_id == Batch.id).where(
            InventoryStock.warehouse_id.in_(scoped_wh_ids), InventoryStock.qty_on_hand > 0
        )
        if warehouse_id is not None:
            open_alerts_stmt = open_alerts_stmt.where(Alert.warehouse_id == warehouse_id)
        else:
            open_alerts_stmt = open_alerts_stmt.where(
                Alert.warehouse_id.in_(scoped_wh_ids) | Alert.warehouse_id.is_(None)
            )
        total_bins_stmt = total_bins_stmt.where(WarehouseBin.warehouse_id.in_(scoped_wh_ids))
        occ_bins_stmt = occ_bins_stmt.where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
        zone_stmt = zone_stmt.where(WarehouseZone.warehouse_id.in_(scoped_wh_ids))

    pending_qc = await session.scalar(pending_qc_stmt)
    exp_soon = await session.scalar(exp_soon_stmt)
    open_alerts = await session.scalar(open_alerts_stmt)
    total_bins = int(await session.scalar(total_bins_stmt) or 0)
    occ_bins = int(await session.scalar(occ_bins_stmt) or 0)
    occ_pct = round((occ_bins / total_bins) * 100, 2) if total_bins else 0.0

    # Zone occupancy breakdown
    zone_rows = (await session.execute(zone_stmt.group_by(WarehouseZone.code, WarehouseZone.zone_type))).all()

    # Pure public.* inventory value (Batch.unit_cost fallback Product.standard_cost)
    val_stmt = (
        select(
            func.coalesce(
                func.sum(
                    InventoryStock.qty_on_hand
                    * func.coalesce(func.nullif(Batch.unit_cost, 0), Product.standard_cost, Decimal("0"))
                ),
                0,
            )
        )
        .select_from(InventoryStock)
        .join(Batch, Batch.id == InventoryStock.batch_id)
        .join(Product, Product.id == InventoryStock.product_id)
    )
    if scoped_wh_ids is not None:
        val_stmt = val_stmt.where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
    total_value_vnd = Decimal(await session.scalar(val_stmt) or 0).quantize(Decimal("0.01"))

    # Per-warehouse stock breakdown (public.warehouses + public.inventory_stocks)
    wh_stmt = (
        select(
            Warehouse.id,
            Warehouse.code,
            Warehouse.name,
            func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
            func.coalesce(func.sum(InventoryStock.qty_reserved), 0),
            func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
        )
        .select_from(Warehouse)
        .outerjoin(InventoryStock, InventoryStock.warehouse_id == Warehouse.id)
        .where(Warehouse.is_active.is_(True))
        .group_by(Warehouse.id, Warehouse.code, Warehouse.name)
        .order_by(Warehouse.code.asc())
    )
    if scoped_wh_ids is not None:
        wh_stmt = wh_stmt.where(Warehouse.id.in_(scoped_wh_ids))
    wh_rows = (await session.execute(wh_stmt)).all()
    warehouses_breakdown = []
    for wid, wcode, wname, woh, wres, wq in wh_rows:
        woh_d, wres_d, wq_d = Decimal(woh), Decimal(wres), Decimal(wq)
        warehouses_breakdown.append(
            {
                "warehouse_id": str(wid),
                "warehouse_code": wcode,
                "warehouse_name": wname,
                "qty_on_hand": str(woh_d),
                "qty_reserved": str(wres_d),
                "qty_quarantined": str(wq_d),
                "qty_available": str(woh_d - wres_d - wq_d),
            }
        )

    # 30-day operational inbound/outbound movement trend (pure public.*)
    today_d = date.today()
    start_30d = today_d - timedelta(days=29)
    in_day_col = func.date(InboundOrder.received_at)
    in_mov_stmt = (
        select(in_day_col, func.coalesce(func.sum(InboundOrderItem.received_qty), 0))
        .select_from(InboundOrderItem)
        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
        .where(InboundOrder.received_at.is_not(None), in_day_col >= start_30d)
        .group_by(in_day_col)
    )
    out_day_col = func.date(OutboundOrder.dispatched_at)
    out_mov_stmt = (
        select(out_day_col, func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0))
        .select_from(OutboundOrderItem)
        .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
        .where(OutboundOrder.dispatched_at.is_not(None), out_day_col >= start_30d)
        .group_by(out_day_col)
    )
    if scoped_wh_ids is not None:
        in_mov_stmt = in_mov_stmt.where(InboundOrder.warehouse_id.in_(scoped_wh_ids))
        out_mov_stmt = out_mov_stmt.where(OutboundOrder.warehouse_id.in_(scoped_wh_ids))
    in_by_day = {d: float(q) for d, q in (await session.execute(in_mov_stmt)).all() if d is not None}
    out_by_day = {d: float(q) for d, q in (await session.execute(out_mov_stmt)).all() if d is not None}
    daily_movements = []
    for offset in range(30):
        day_cur = start_30d + timedelta(days=offset)
        daily_movements.append(
            {
                "date": day_cur.isoformat(),
                "inbound_units": round(in_by_day.get(day_cur, 0.0), 3),
                "outbound_units": round(out_by_day.get(day_cur, 0.0), 3),
            }
        )

    # Low-stock products below public.products.min_stock_level (pure public.*)
    prod_avail_stmt = (
        select(
            InventoryStock.product_id,
            func.coalesce(
                func.sum(
                    InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined
                ),
                0,
            ),
        )
        .group_by(InventoryStock.product_id)
    )
    if scoped_wh_ids is not None:
        prod_avail_stmt = prod_avail_stmt.where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
    avail_by_prod = {pid: Decimal(qty) for pid, qty in (await session.execute(prod_avail_stmt)).all()}
    min_prods = (
        (
            await session.execute(
                select(Product)
                .where(Product.is_active.is_(True), Product.min_stock_level > 0)
                .order_by(Product.sku.asc())
            )
        )
        .scalars()
        .all()
    )
    low_stock_products = []
    for p in min_prods:
        avail_p = avail_by_prod.get(p.id, Decimal("0"))
        if avail_p < p.min_stock_level:
            shortage = p.min_stock_level - avail_p
            low_stock_products.append(
                {
                    "product_id": str(p.id),
                    "sku": p.sku,
                    "product_name": p.name,
                    "qty_available": str(avail_p),
                    "min_stock_level": str(p.min_stock_level),
                    "shortage_qty": str(shortage),
                }
            )
    low_stock_products.sort(key=lambda item: Decimal(item["shortage_qty"]), reverse=True)

    scope = "FULL"
    if user.primary_role in ("RECEIVING_STAFF", "PICKING_DISPATCH_STAFF", "QC_INSPECTOR"):
        scope = user.primary_role

    return ok_response(
        {
            "scope": scope,
            "kpis": {
                "total_qty_on_hand": str(on_hand_d),
                "total_qty_available": str(on_hand_d - reserved_d - quarantined_d),
                "total_qty_reserved": str(reserved_d),
                "total_qty_quarantined": str(quarantined_d),
                "total_inventory_value_vnd": str(total_value_vnd),
                "space_occupancy_pct": occ_pct,
                "pending_qc_batches": int(pending_qc or 0),
                "expiring_soon_batches": int(exp_soon or 0),
                "expiry_warning_days": expiry_warning_days,
                "open_high_critical_alerts": int(open_alerts or 0),
            },
            "zone_occupancy": [
                {
                    "zone_code": zc,
                    "zone_type": zt,
                    "occupancy_pct": round((ob / tb) * 100, 2) if tb else 0.0,
                }
                for zc, zt, tb, ob in zone_rows
            ],
            "warehouses": warehouses_breakdown,
            "daily_movements": daily_movements,
            "low_stock_products": low_stock_products[:8],
        },
        request=request,
    )


# ==============================================================================
# MOD-16: ALERTS & NOTIFICATIONS
# ==============================================================================


@router.get("/alerts")
async def list_alerts(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    severity: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    actor: CurrentUser = Depends(require_permissions("alert:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(actor, warehouse_id)
    stmt = select(Alert)
    cstmt = select(func.count()).select_from(Alert)
    if scoped_wh_ids is not None:
        if warehouse_id is not None:
            cond = Alert.warehouse_id == warehouse_id
        else:
            cond = Alert.warehouse_id.in_(scoped_wh_ids) | Alert.warehouse_id.is_(None)
        stmt = stmt.where(cond)
        cstmt = cstmt.where(cond)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
        cstmt = cstmt.where(Alert.severity == severity)
    if status_filter:
        stmt = stmt.where(Alert.status == status_filter)
        cstmt = cstmt.where(Alert.status == status_filter)
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(Alert.created_at.desc()).offset(pagination.offset).limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    alert_ids = [a.id for a in rows]
    read_ids: set[uuid.UUID] = set()
    if alert_ids:
        deliv_rows = (
            await session.execute(
                select(AlertDelivery.alert_id).where(
                    AlertDelivery.user_id == actor.id,
                    AlertDelivery.is_read.is_(True),
                    AlertDelivery.alert_id.in_(alert_ids),
                )
            )
        ).scalars().all()
        read_ids = set(deliv_rows)
    data = [
        {
            "id": str(a.id),
            "alert_code": a.alert_code,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "title": a.title,
            "message": a.message,
            "status": a.status,
            "is_read": a.id in read_ids,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/alerts/unread-count")
async def alerts_unread_count(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    actor: CurrentUser = Depends(require_permissions("alert:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Return accurate per-user unread open/acknowledged alert count."""
    scoped_wh_ids = resolve_scoped_warehouse_ids(actor, warehouse_id)
    read_subq = (
        select(AlertDelivery.alert_id)
        .where(AlertDelivery.user_id == actor.id, AlertDelivery.is_read.is_(True))
        .scalar_subquery()
    )
    unread_stmt = (
        select(func.count())
        .select_from(Alert)
        .where(Alert.status.in_(("OPEN", "ACKNOWLEDGED")), Alert.id.notin_(read_subq))
    )
    open_stmt = select(func.count()).select_from(Alert).where(Alert.status == "OPEN")
    if scoped_wh_ids is not None:
        if warehouse_id is not None:
            cond = Alert.warehouse_id == warehouse_id
        else:
            cond = Alert.warehouse_id.in_(scoped_wh_ids) | Alert.warehouse_id.is_(None)
        unread_stmt = unread_stmt.where(cond)
        open_stmt = open_stmt.where(cond)
    unread = int(await session.scalar(unread_stmt) or 0)
    open_total = int(await session.scalar(open_stmt) or 0)
    return ok_response({"unread_count": unread, "open_count": open_total}, request=request)


@router.post("/alerts/{alert_id}/dismiss")
async def dismiss_alert(
    alert_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("alert:resolve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    al = await session.get(Alert, alert_id)
    if not al:
        raise NotFoundException("Không tìm thấy cảnh báo.")
    if al.warehouse_id is not None:
        enforce_warehouse_scope(actor, al.warehouse_id)
    al.status = "RESOLVED"
    al.resolved_at = datetime.now(UTC)
    append_audit_log(
        session,
        actor=actor,
        action="ALERT_DISMISS",
        entity_type="alerts",
        entity_id=al.id,
        new_values={"status": "RESOLVED", "dismissed": True},
    )
    await session.commit()
    return ok_response({"id": str(al.id), "status": al.status}, request=request)


@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("alert:acknowledge")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    al = await session.get(Alert, alert_id)
    if not al:
        raise NotFoundException("Không tìm thấy cảnh báo.")
    if al.warehouse_id is not None:
        enforce_warehouse_scope(actor, al.warehouse_id)
    now = datetime.now(UTC)
    if al.status == "OPEN":
        al.status = "ACKNOWLEDGED"
    delivery = await session.get(AlertDelivery, (alert_id, actor.id))
    if delivery is None:
        session.add(AlertDelivery(alert_id=alert_id, user_id=actor.id, is_read=True, read_at=now, acknowledged_at=now))
    else:
        delivery.is_read = True
        delivery.read_at = now
        delivery.acknowledged_at = now
    await session.commit()
    return ok_response({"id": str(al.id), "status": al.status}, request=request)


@router.post("/alerts/{alert_id}/resolve")
async def resolve_alert(
    alert_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("alert:resolve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    al = await session.get(Alert, alert_id)
    if not al:
        raise NotFoundException("Không tìm thấy cảnh báo.")
    if al.warehouse_id is not None:
        enforce_warehouse_scope(actor, al.warehouse_id)
    al.status = "RESOLVED"
    al.resolved_at = datetime.now(UTC)
    append_audit_log(
        session,
        actor=actor,
        action="ALERT_RESOLVE",
        entity_type="alerts",
        entity_id=al.id,
        new_values={"status": "RESOLVED"},
    )
    await session.commit()
    return ok_response({"id": str(al.id), "status": al.status}, request=request)


# ==============================================================================
# MOD-15: ANALYTICS & 6 STATISTICAL REPORTS (JSON / XLSX / PDF)
# ==============================================================================


async def _maybe_export(
    fmt: str,
    title: str,
    headers: list[str],
    rows: list[list[Any]],
    data: Any,
    request: Request,
    *,
    user: CurrentUser,
) -> Any:
    strategy = DEFAULT_EXPORT_REGISTRY.get(fmt)
    if strategy is not None:
        if "report:export" not in user.permissions:
            raise ForbiddenException(
                "Không đủ quyền xuất tệp báo cáo (thiếu: report:export).",
                code="PERMISSION_DENIED",
            )
        content = await asyncio.to_thread(strategy.export, title, headers, rows)
        return Response(
            content=content,
            media_type=strategy.media_type,
            headers={"Content-Disposition": f'attachment; filename="{title}.{strategy.file_extension}"'},
        )
    return ok_response(data, request=request)


@router.get("/reports/inventory-summary")
async def report_inventory_summary(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    fmt: str = Query("json", alias="format", pattern="^(json|xlsx|pdf)$"),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = (
        select(
            Warehouse.code,
            func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
            func.coalesce(func.sum(InventoryStock.qty_reserved), 0),
            func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
        )
        .join(InventoryStock, InventoryStock.warehouse_id == Warehouse.id)
        .group_by(Warehouse.code)
        .order_by(Warehouse.code.asc())
    )
    if scoped_wh_ids is not None:
        stmt = stmt.where(Warehouse.id.in_(scoped_wh_ids))
    rows = (await session.execute(stmt)).all()
    by_wh = [
        {
            "warehouse_code": wc,
            "qty_on_hand": str(Decimal(oh)),
            "qty_reserved": str(Decimal(rs)),
            "qty_quarantined": str(Decimal(qr)),
            "qty_available": str(Decimal(oh) - Decimal(rs) - Decimal(qr)),
        }
        for wc, oh, rs, qr in rows
    ]
    total_oh = sum((Decimal(r["qty_on_hand"]) for r in by_wh), Decimal("0"))
    payload = {"total_qty_on_hand": str(total_oh), "warehouses": by_wh}
    table = [
        [r["warehouse_code"], r["qty_on_hand"], r["qty_reserved"], r["qty_quarantined"], r["qty_available"]]
        for r in by_wh
    ]
    return await _maybe_export(
        fmt,
        "BC01_Inventory_Summary",
        ["Warehouse", "OnHand", "Reserved", "Quarantined", "Available"],
        table,
        payload,
        request,
        user=user,
    )


@router.get("/reports/inbound-outbound")
async def report_inbound_outbound(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    fmt: str = Query("json", alias="format", pattern="^(json|xlsx|pdf)$"),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    inb_stmt = (
        select(func.coalesce(func.sum(InboundOrderItem.accepted_qty), 0))
        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
        .where(InboundOrder.status.in_(("COMPLETED", "PUTAWAY")))
    )
    out_stmt = (
        select(func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0))
        .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
        .where(OutboundOrder.status == "DISPATCHED")
    )
    adj_stmt = select(func.coalesce(func.sum(InventoryAdjustment.delta_qty), 0)).where(
        InventoryAdjustment.status == "APPROVED"
    )
    stk_stmt = select(func.coalesce(func.sum(InventoryStock.qty_on_hand), 0))
    if scoped_wh_ids is not None:
        inb_stmt = inb_stmt.where(InboundOrder.warehouse_id.in_(scoped_wh_ids))
        out_stmt = out_stmt.where(OutboundOrder.warehouse_id.in_(scoped_wh_ids))
        adj_stmt = adj_stmt.where(InventoryAdjustment.warehouse_id.in_(scoped_wh_ids))
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
    if from_date:
        from_ts = datetime.combine(from_date, datetime.min.time(), tzinfo=UTC)
        inb_stmt = inb_stmt.where(InboundOrder.received_at >= from_ts)
        out_stmt = out_stmt.where(OutboundOrder.dispatched_at >= from_ts)
        adj_stmt = adj_stmt.where(InventoryAdjustment.approved_at >= from_ts)
    if to_date:
        to_ts = datetime.combine(to_date, datetime.max.time(), tzinfo=UTC)
        inb_stmt = inb_stmt.where(InboundOrder.received_at <= to_ts)
        out_stmt = out_stmt.where(OutboundOrder.dispatched_at <= to_ts)
        adj_stmt = adj_stmt.where(InventoryAdjustment.approved_at <= to_ts)

    total_inb = Decimal(await session.scalar(inb_stmt) or 0)
    total_out = Decimal(await session.scalar(out_stmt) or 0)
    net_adj = Decimal(await session.scalar(adj_stmt) or 0)
    total_stock = Decimal(await session.scalar(stk_stmt) or 0)
    payload = {
        "total_inbound_accepted": str(total_inb),
        "total_outbound_dispatched": str(total_out),
        "net_approved_adjustments": str(net_adj),
        "current_total_on_hand": str(total_stock),
        "conservation_balanced": (total_inb - total_out + net_adj == total_stock),
    }
    return await _maybe_export(
        fmt,
        "BC03_Inbound_Outbound",
        ["Inbound", "Outbound", "NetAdjustments", "CurrentStock", "Balanced"],
        [[str(total_inb), str(total_out), str(net_adj), str(total_stock), str(payload["conservation_balanced"])]],
        payload,
        request,
        user=user,
    )


@router.get("/reports/qc-summary")
async def report_qc_summary(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    fmt: str = Query("json", alias="format", pattern="^(json|xlsx|pdf)$"),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(QualityInspection.result, func.count()).group_by(QualityInspection.result)
    if scoped_wh_ids is not None:
        stmt = stmt.where(QualityInspection.warehouse_id.in_(scoped_wh_ids))
    if from_date:
        stmt = stmt.where(QualityInspection.inspected_at >= datetime.combine(from_date, datetime.min.time(), tzinfo=UTC))
    if to_date:
        stmt = stmt.where(QualityInspection.inspected_at <= datetime.combine(to_date, datetime.max.time(), tzinfo=UTC))
    rows = (await session.execute(stmt)).all()
    counts = {r: int(c) for r, c in rows}
    total = sum(counts.values())
    passed = counts.get("PASS", 0) + counts.get("CONDITIONAL_PASS", 0)
    pass_rate = round((passed / total) * 100, 2) if total else 0.0
    payload = {"total_inspections": total, "passed_count": passed, "qc_pass_rate_pct": pass_rate, "breakdown": counts}
    return await _maybe_export(
        fmt,
        "BC05_QC_Summary",
        ["Result", "Count"],
        [[k, v] for k, v in counts.items()],
        payload,
        request,
        user=user,
    )


@router.get("/reports/batch-expiry")
async def report_batch_expiry(
    request: Request,
    days: int | None = Query(None, ge=0),
    warehouse_id: uuid.UUID | None = Query(None),
    only_in_stock: bool = Query(False),
    fmt: str = Query("json", alias="format", pattern="^(json|xlsx|pdf)$"),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    effective_days = days
    if effective_days is None:
        exp_setting = await session.get(SystemSetting, "expiry_warning_days")
        if exp_setting is not None and isinstance(exp_setting.value, int) and not isinstance(exp_setting.value, bool):
            effective_days = max(1, min(365, exp_setting.value))
        else:
            effective_days = 30
    cutoff = date.today() + timedelta(days=effective_days)
    stmt = (
        select(Batch, Product)
        .join(Product, Product.id == Batch.product_id)
        .where(Batch.expiry_date.is_not(None), Batch.expiry_date <= cutoff)
        .order_by(Batch.expiry_date.asc())
    )
    if scoped_wh_ids is not None or only_in_stock:
        sub = select(InventoryStock.batch_id).where(InventoryStock.qty_on_hand > 0)
        if scoped_wh_ids is not None:
            sub = sub.where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
        stmt = stmt.where(Batch.id.in_(sub))
    rows = (await session.execute(stmt)).all()
    data = [
        {
            "batch_code": b.batch_code,
            "sku": p.sku,
            "status": b.status,
            "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
        }
        for b, p in rows
    ]
    return await _maybe_export(
        fmt,
        "BC02_Batch_Expiry",
        ["BatchCode", "SKU", "Status", "ExpiryDate"],
        [[r["batch_code"], r["sku"], r["status"], r["expiry_date"] or ""] for r in data],
        data,
        request,
        user=user,
    )


@router.get("/reports/supplier-performance")
async def report_supplier_performance(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    fmt: str = Query("json", alias="format", pattern="^(json|xlsx|pdf)$"),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    """BC04: Supplier OTD %, Fill Rate %, QC Pass %, Lead Time & Composite Score aggregated directly from public.*."""
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    end_d = to_date or date.today()
    start_d = from_date or (end_d - timedelta(days=89))

    sups = (await session.execute(select(Supplier).order_by(Supplier.code.asc()))).scalars().all()

    in_stmt = (
        select(
            InboundOrder.supplier_id,
            InboundOrder.expected_date,
            InboundOrder.received_at,
            InboundOrder.created_at,
            InboundOrderItem.expected_qty,
            InboundOrderItem.accepted_qty,
            InboundOrderItem.received_qty,
        )
        .select_from(InboundOrderItem)
        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
        .where(
            InboundOrder.received_at.is_not(None),
            InboundOrder.status != "CANCELLED",
            InboundOrder.expected_date >= start_d,
            InboundOrder.expected_date <= end_d,
        )
    )
    if scoped_wh_ids is not None:
        in_stmt = in_stmt.where(InboundOrder.warehouse_id.in_(scoped_wh_ids))
    elif warehouse_id is not None:
        in_stmt = in_stmt.where(InboundOrder.warehouse_id == warehouse_id)
    in_rows = (await session.execute(in_stmt)).all()

    sup_buckets: dict[uuid.UUID, list[tuple[date, datetime, datetime, Decimal, Decimal, Decimal]]] = defaultdict(list)
    for sid, exp_d, rec_at, cr_at, exp_q, acc_q, rec_q in in_rows:
        if rec_at is not None:
            sup_buckets[sid].append((exp_d, rec_at, cr_at, Decimal(exp_q), Decimal(acc_q), Decimal(rec_q)))

    qc_sup_stmt = (
        select(
            Batch.supplier_id,
            func.count(),
            func.coalesce(
                func.sum(cast(QualityInspection.result.in_(("PASS", "CONDITIONAL_PASS")), Integer)),
                0,
            ),
        )
        .select_from(QualityInspection)
        .join(Batch, Batch.id == QualityInspection.batch_id)
        .group_by(Batch.supplier_id)
    )
    if scoped_wh_ids is not None:
        qc_sup_stmt = qc_sup_stmt.where(QualityInspection.warehouse_id.in_(scoped_wh_ids))
    elif warehouse_id is not None:
        qc_sup_stmt = qc_sup_stmt.where(QualityInspection.warehouse_id == warehouse_id)
    qc_sup_map = {sid: (int(tot), int(pas)) for sid, tot, pas in (await session.execute(qc_sup_stmt)).all()}

    data: list[dict[str, Any]] = []
    for s_obj in sups:
        s_rows = sup_buckets.get(s_obj.id, [])
        cnt = len(s_rows)
        on_time_cnt = sum(1 for exp_d, rec_at, *_ in s_rows if rec_at.date() <= exp_d)
        otd_pct = round((on_time_cnt / cnt) * 100.0, 2) if cnt else None

        s_exp = sum((exp_q for _, _, _, exp_q, _, _ in s_rows), Decimal("0"))
        # Use accepted_qty if QC completed, otherwise received_qty fallback mirrors analytics ETL
        s_acc = sum((acc_q if acc_q > 0 else rec_q for _, _, _, _, acc_q, rec_q in s_rows), Decimal("0"))
        fill_pct = round((float(s_acc) / float(s_exp)) * 100.0, 2) if s_exp > 0 else None

        lt_vals = [max(0.0, float((rec_at.date() - cr_at.date()).days)) for _, rec_at, cr_at, *_ in s_rows if cr_at]
        avg_lt = round(sum(lt_vals) / len(lt_vals), 2) if lt_vals else None

        q_tot, q_pas = qc_sup_map.get(s_obj.id, (0, 0))
        qc_pass_pct = round((q_pas / q_tot) * 100.0, 2) if q_tot else None

        comps: list[float] = []
        weights: list[float] = []
        if otd_pct is not None:
            comps.append(otd_pct * 0.40)
            weights.append(0.40)
        if qc_pass_pct is not None:
            comps.append(qc_pass_pct * 0.35)
            weights.append(0.35)
        if fill_pct is not None:
            comps.append(min(100.0, fill_pct) * 0.25)
            weights.append(0.25)
        composite = round(sum(comps) / sum(weights), 2) if weights else float(s_obj.rating) * 20.0
        tier = "GOLD" if composite >= 90 else ("SILVER" if composite >= 75 else "WATCH")

        data.append(
            {
                "supplier_id": str(s_obj.id),
                "code": s_obj.code,
                "name": s_obj.name,
                "rating": str(s_obj.rating),
                "is_active": s_obj.is_active,
                "deliveries_count": cnt,
                "otd_pct": otd_pct,
                "fill_rate_pct": fill_pct,
                "qc_pass_rate_pct": qc_pass_pct,
                "avg_lead_time_days": avg_lt,
                "composite_score": composite,
                "tier": tier,
            }
        )

    return await _maybe_export(
        fmt,
        "BC04_Supplier_Performance",
        ["Code", "Name", "Rating", "Deliveries", "OTD %", "FillRate %", "QCPass %", "Score", "Tier"],
        [
            [
                r["code"],
                r["name"],
                r["rating"],
                r["deliveries_count"],
                r["otd_pct"] if r["otd_pct"] is not None else "-",
                r["fill_rate_pct"] if r["fill_rate_pct"] is not None else "-",
                r["qc_pass_rate_pct"] if r["qc_pass_rate_pct"] is not None else "-",
                r["composite_score"],
                r["tier"],
            ]
            for r in data
        ],
        data,
        request,
        user=user,
    )


@router.get("/reports/recall-audit")
async def report_recall_audit(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    fmt: str = Query("json", alias="format", pattern="^(json|xlsx|pdf)$"),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(BatchRecall).order_by(BatchRecall.initiated_at.desc())
    if scoped_wh_ids is not None:
        stmt = stmt.where(
            BatchRecall.batch_id.in_(
                select(InventoryStock.batch_id).where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
            )
        )
    if from_date:
        stmt = stmt.where(BatchRecall.initiated_at >= datetime.combine(from_date, datetime.min.time(), tzinfo=UTC))
    if to_date:
        stmt = stmt.where(BatchRecall.initiated_at <= datetime.combine(to_date, datetime.max.time(), tzinfo=UTC))
    recalls = (await session.execute(stmt)).scalars().all()
    data = [
        {
            "recall_code": r.recall_code,
            "batch_id": str(r.batch_id),
            "severity": r.severity,
            "status": r.status,
            "reason": r.reason,
        }
        for r in recalls
    ]
    return await _maybe_export(
        fmt,
        "BC06_Recall_Audit",
        ["RecallCode", "BatchID", "Severity", "Status", "Reason"],
        [[r["recall_code"], r["batch_id"], r["severity"], r["status"], r["reason"]] for r in data],
        data,
        request,
        user=user,
    )


# ==============================================================================
# MOD-18: AUDIT LOGS & SYSTEM SETTINGS
# ==============================================================================


@router.get("/audit-logs")
async def list_audit_logs(
    request: Request,
    entity_type: str | None = Query(None),
    action: str | None = Query(None),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("audit:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    stmt = select(AuditLog)
    cstmt = select(func.count()).select_from(AuditLog)

    # Role-based domain scoping (USER_ROLES.md Section 6) — safe for multi-role accounts
    full_audit_roles = {"SUPER_ADMIN", "WAREHOUSE_MANAGER", "VIEWER_AUDITOR"}
    if not (full_audit_roles & set(user.roles)):
        allowed_entities: set[str] = set()
        if "QC_INSPECTOR" in user.roles:
            allowed_entities.update(("quality_inspections", "batch_recalls", "batches"))
        if "INVENTORY_CONTROLLER" in user.roles:
            allowed_entities.update(("inventory_stocks", "inventory_adjustments", "batches", "stock_transfers"))
        if allowed_entities:
            stmt = stmt.where(AuditLog.entity_type.in_(allowed_entities))
            cstmt = cstmt.where(AuditLog.entity_type.in_(allowed_entities))
        else:
            # Fail-closed: any custom role granted audit:read without an explicit domain scope sees nothing
            stmt = stmt.where(false())
            cstmt = cstmt.where(false())

    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
        cstmt = cstmt.where(AuditLog.entity_type == entity_type)
    if action:
        stmt = stmt.where(AuditLog.action == action)
        cstmt = cstmt.where(AuditLog.action == action)

    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(AuditLog.sequence_no.desc()).offset(pagination.offset).limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(a.id),
            "sequence_no": a.sequence_no,
            "actor_id": str(a.actor_id) if a.actor_id else None,
            "actor_role": a.actor_role,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "old_values": a.old_values,
            "new_values": a.new_values,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/audit-logs/export")
async def export_audit_logs(
    request: Request,
    entity_type: str | None = Query(None),
    action: str | None = Query(None),
    fmt: str = Query("xlsx", alias="format", pattern="^(xlsx|pdf)$"),
    user: CurrentUser = Depends(require_permissions("audit:read", "audit:export")),
    session: AsyncSession = Depends(get_async_session),
) -> Response:
    """Export scoped immutable audit trail to XLSX or UTF-8 PDF (MOD-18)."""
    stmt = select(AuditLog)
    full_audit_roles = {"SUPER_ADMIN", "WAREHOUSE_MANAGER", "VIEWER_AUDITOR"}
    if not (full_audit_roles & set(user.roles)):
        allowed_entities: set[str] = set()
        if "QC_INSPECTOR" in user.roles:
            allowed_entities.update(("quality_inspections", "batch_recalls", "batches"))
        if "INVENTORY_CONTROLLER" in user.roles:
            allowed_entities.update(("inventory_stocks", "inventory_adjustments", "batches", "stock_transfers"))
        stmt = stmt.where(AuditLog.entity_type.in_(allowed_entities)) if allowed_entities else stmt.where(false())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if action:
        stmt = stmt.where(AuditLog.action == action)

    rows = (await session.execute(stmt.order_by(AuditLog.sequence_no.desc()).limit(2000))).scalars().all()
    headers = ["Seq", "Timestamp", "ActorRole", "Action", "EntityType", "EntityID"]
    table = [
        [a.sequence_no, a.created_at.isoformat(), a.actor_role, a.action, a.entity_type, a.entity_id]
        for a in rows
    ]
    strategy = DEFAULT_EXPORT_REGISTRY.get(fmt) or DEFAULT_EXPORT_REGISTRY.get("xlsx")
    assert strategy is not None
    content = await asyncio.to_thread(strategy.export, "Audit_Logs_Export", headers, table)
    return Response(
        content=content,
        media_type=strategy.media_type,
        headers={"Content-Disposition": f'attachment; filename="Audit_Logs_Export.{strategy.file_extension}"'},
    )


_CORE_OPERATIONAL_SETTING_KEYS = frozenset(
    {
        "expiry_warning_days",
        "default_picking_strategy",
        "inbound_over_tolerance_pct",
        "require_scan_verification",
        "bin_full_threshold_pct",
        "enforce_maker_checker",
        "remember_me_enabled",
        "remember_me_expire_days",
        "remember_me_allowed_roles",
    }
)

_CANONICAL_ROLE_CODES = frozenset(
    {
        "SUPER_ADMIN",
        "WAREHOUSE_MANAGER",
        "INVENTORY_CONTROLLER",
        "RECEIVING_STAFF",
        "PICKING_DISPATCH_STAFF",
        "QC_INSPECTOR",
        "VIEWER_AUDITOR",
    }
)

_REMEMBER_ME_DEFAULT_SETTINGS: tuple[tuple[str, Any, str, str, bool], ...] = (
    (
        "remember_me_enabled",
        True,
        "SECURITY",
        "Cho phép tính năng Ghi nhớ đăng nhập dài hạn trên trình duyệt",
        True,
    ),
    (
        "remember_me_expire_days",
        30,
        "SECURITY",
        "Số ngày hiệu lực phiên Ghi nhớ đăng nhập (1–90 ngày)",
        True,
    ),
    (
        "remember_me_allowed_roles",
        ["SUPER_ADMIN", "WAREHOUSE_MANAGER"],
        "SECURITY",
        "Danh sách vai trò được phép dùng Ghi nhớ đăng nhập 30 ngày (tắt cho nhân viên vận hành kho)",
        True,
    ),
)


async def _ensure_remember_me_settings(session: AsyncSession) -> None:
    """Idempotently bootstrap Remember-Me security settings in existing databases without migrations."""
    inserted = False
    for key, val, cat, desc, is_sens in _REMEMBER_ME_DEFAULT_SETTINGS:
        existing = await session.get(SystemSetting, key)
        if existing is None:
            session.add(
                SystemSetting(
                    key=key,
                    value=val,
                    category=cat,
                    description=desc,
                    is_sensitive=is_sens,
                )
            )
            inserted = True
    if inserted:
        await session.commit()


@router.get("/settings")
async def list_settings(
    request: Request,
    category: str | None = Query(None),
    include_all: bool = Query(False),
    user: CurrentUser = Depends(require_permissions("settings:read_non_sensitive")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    await _ensure_remember_me_settings(session)
    stmt = select(SystemSetting).order_by(SystemSetting.category.asc(), SystemSetting.key.asc())
    if category:
        stmt = stmt.where(SystemSetting.category == category)
    if "settings:read_sensitive" not in user.permissions:
        stmt = stmt.where(SystemSetting.is_sensitive.is_(False))
    rows = (await session.execute(stmt)).scalars().all()

    intel_on = is_feature_enabled("FEATURE_INTELLIGENCE")
    opt_adv_on = is_feature_enabled("FEATURE_OPT_ADVANCED")
    show_legacy_extra = include_all or (intel_on and opt_adv_on)

    visible_rows = []
    for s in rows:
        if s.key in _CORE_OPERATIONAL_SETTING_KEYS:
            visible_rows.append(s)
        elif s.key == "overstock_dos_threshold" and (intel_on or include_all):
            visible_rows.append(s)
        elif show_legacy_extra:
            visible_rows.append(s)

    data = [
        {
            "key": s.key,
            "value": s.value,
            "category": s.category,
            "description": s.description,
            "is_sensitive": s.is_sensitive,
        }
        for s in visible_rows
    ]
    return ok_response(data, request=request)


class SettingUpdateRequest(BaseModel):
    value: Any


def _validate_setting_value(key: str, value: Any) -> Any:
    """Enforce strict typed validation on known system settings to prevent silent coercion bugs."""
    if key == "enforce_maker_checker":
        if type(value) is not bool:
            raise UnprocessableEntityException(
                "Giá trị enforce_maker_checker phải là boolean (true/false).",
                details=[{"field": "value", "issue": "Expected strict JSON boolean"}],
            )
        return value
    if key == "require_scan_verification":
        if type(value) is not bool:
            raise UnprocessableEntityException(
                "Giá trị require_scan_verification phải là boolean (true/false).",
                details=[{"field": "value", "issue": "Expected strict JSON boolean"}],
            )
        return value
    if key == "jwt_access_expire_minutes":
        if type(value) is not int or not (5 <= value <= 1440):
            raise UnprocessableEntityException(
                "jwt_access_expire_minutes phải là số nguyên từ 5 đến 1440 phút.",
                details=[{"field": "value", "issue": "Expected int in [5, 1440]"}],
            )
        return value
    if key == "inbound_over_tolerance_pct":
        if type(value) not in (int, float) or not (0.0 <= float(value) <= 1.0):
            raise UnprocessableEntityException(
                "inbound_over_tolerance_pct phải là số thập phân trong đoạn [0, 1].",
                details=[{"field": "value", "issue": "Expected float in [0.0, 1.0]"}],
            )
        return float(value)
    if key == "expiry_warning_days":
        if type(value) is not int or not (1 <= value <= 365):
            raise UnprocessableEntityException(
                "expiry_warning_days phải là số nguyên từ 1 đến 365 ngày.",
                details=[{"field": "value", "issue": "Expected int in [1, 365]"}],
            )
        return value
    if key == "bin_full_threshold_pct":
        if type(value) is not int or not (50 <= value <= 100):
            raise UnprocessableEntityException(
                "bin_full_threshold_pct phải là số nguyên từ 50 đến 100.",
                details=[{"field": "value", "issue": "Expected int in [50, 100]"}],
            )
        return value
    if key == "overstock_dos_threshold":
        if type(value) is not int or not (7 <= value <= 730):
            raise UnprocessableEntityException(
                "overstock_dos_threshold phải là số nguyên từ 7 đến 730 ngày.",
                details=[{"field": "value", "issue": "Expected int in [7, 730]"}],
            )
        return value
    if key == "default_picking_strategy":
        if not isinstance(value, str) or value not in ("FEFO", "FIFO"):
            raise UnprocessableEntityException(
                "default_picking_strategy chỉ nhận 'FEFO' hoặc 'FIFO'.",
                details=[{"field": "value", "issue": "Expected 'FEFO' or 'FIFO'"}],
            )
        return value
    if key == "display_timezone":
        if not isinstance(value, str) or not value.strip() or len(value) > 64:
            raise UnprocessableEntityException("display_timezone phải là tên múi giờ IANA hợp lệ.")
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise UnprocessableEntityException(f"Múi giờ không hợp lệ: {value}.") from exc
        return value
    if key == "company_name":
        if not isinstance(value, str) or not (1 <= len(value.strip()) <= 200):
            raise UnprocessableEntityException("company_name phải là chuỗi từ 1 đến 200 ký tự.")
        return value.strip()
    if key == "remember_me_enabled":
        if type(value) is not bool:
            raise UnprocessableEntityException(
                "Giá trị remember_me_enabled phải là boolean (true/false).",
                details=[{"field": "value", "issue": "Expected strict JSON boolean"}],
            )
        return value
    if key == "remember_me_expire_days":
        if type(value) is not int or not (1 <= value <= 90):
            raise UnprocessableEntityException(
                "remember_me_expire_days phải là số nguyên từ 1 đến 90 ngày.",
                details=[{"field": "value", "issue": "Expected int in [1, 90]"}],
            )
        return value
    if key == "remember_me_allowed_roles":
        if not isinstance(value, list) or not all(isinstance(r, str) for r in value):
            raise UnprocessableEntityException(
                "remember_me_allowed_roles phải là mảng mã vai trò hợp lệ.",
                details=[{"field": "value", "issue": "Expected list of role code strings"}],
            )
        normalized = sorted({r.strip().upper() for r in value if r.strip()})
        invalid = [r for r in normalized if r not in _CANONICAL_ROLE_CODES]
        if invalid:
            raise UnprocessableEntityException(
                f"Vai trò không hợp lệ trong remember_me_allowed_roles: {', '.join(invalid)}.",
                details=[{"field": "value", "issue": f"Unknown roles: {invalid}"}],
            )
        return normalized
    return value


@router.put("/settings/{key}")
async def update_setting(
    key: str,
    body: SettingUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("settings:write")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    await _ensure_remember_me_settings(session)
    s = await session.get(SystemSetting, key)
    if not s:
        raise NotFoundException(f"Không tìm thấy cấu hình {key}.")
    validated_val = _validate_setting_value(key, body.value)
    old_val = s.value
    s.value = validated_val
    s.updated_by = actor.id
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="system_settings",
        entity_id=key,
        old_values={"value": old_val},
        new_values={"value": validated_val},
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    await session.commit()
    settings_cache.invalidate(key)
    return ok_response({"key": s.key, "value": s.value, "is_sensitive": s.is_sensitive}, request=request)


# ==============================================================================
# MOD-14: INTELLIGENT OPTIMIZATION
# ==============================================================================


class OptimizationRunRequest(BaseModel):
    warehouse_id: uuid.UUID
    algorithm_type: str = Field(..., pattern="^(SLOTTING|FEFO_ROUTING|SPACE_REBALANCE|ANOMALY_RISK)$")
    input_params: dict[str, Any] = Field(default_factory=dict)


def _raise_opt_advanced_disabled() -> None:
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "FEATURE_DISABLED",
            "message": "Thuật toán tối ưu nâng cao (FEATURE_OPT_ADVANCED) hiện đang tắt.",
        },
    )


@router.get("/optimization/runs")
async def list_optimization_runs(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    algorithm_type: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("optimization:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(OptimizationRun)
    cstmt = select(func.count()).select_from(OptimizationRun)
    if not is_feature_enabled("FEATURE_OPT_ADVANCED"):
        stmt = stmt.where(OptimizationRun.algorithm_type == "SLOTTING")
        cstmt = cstmt.where(OptimizationRun.algorithm_type == "SLOTTING")
    if scoped_wh_ids is not None:
        stmt = stmt.where(OptimizationRun.warehouse_id.in_(scoped_wh_ids))
        cstmt = cstmt.where(OptimizationRun.warehouse_id.in_(scoped_wh_ids))
    if algorithm_type:
        stmt = stmt.where(OptimizationRun.algorithm_type == algorithm_type)
        cstmt = cstmt.where(OptimizationRun.algorithm_type == algorithm_type)
    if status_filter:
        stmt = stmt.where(OptimizationRun.status == status_filter)
        cstmt = cstmt.where(OptimizationRun.status == status_filter)
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(OptimizationRun.started_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(r.id),
            "run_code": r.run_code,
            "warehouse_id": str(r.warehouse_id),
            "algorithm_type": r.algorithm_type,
            "status": r.status,
            "summary_metrics": r.summary_metrics,
            "started_at": r.started_at.isoformat(),
        }
        for r in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/optimization/runs/{run_id}")
async def get_optimization_run_detail(
    run_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("optimization:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    run = await session.scalar(
        select(OptimizationRun)
        .where(OptimizationRun.id == run_id)
        .options(
            selectinload(OptimizationRun.recommendations).joinedload(OptimizationRecommendation.product),
            selectinload(OptimizationRun.recommendations).joinedload(OptimizationRecommendation.batch),
            selectinload(OptimizationRun.recommendations).joinedload(OptimizationRecommendation.from_bin),
            selectinload(OptimizationRun.recommendations).joinedload(OptimizationRecommendation.to_bin),
            joinedload(OptimizationRun.warehouse),
        )
    )
    if not run:
        raise NotFoundException("Không tìm thấy phiên tối ưu hóa.")
    if run.algorithm_type != "SLOTTING" and not is_feature_enabled("FEATURE_OPT_ADVANCED"):
        _raise_opt_advanced_disabled()
    enforce_warehouse_scope(user, run.warehouse_id)
    recs = [
        {
            "id": str(rec.id),
            "recommendation_type": rec.recommendation_type,
            "product_id": str(rec.product_id) if rec.product_id else None,
            "sku": rec.product.sku if rec.product else None,
            "product_name": rec.product.name if rec.product else None,
            "batch_id": str(rec.batch_id) if rec.batch_id else None,
            "batch_code": rec.batch.batch_code if rec.batch else None,
            "from_bin_id": str(rec.from_bin_id) if rec.from_bin_id else None,
            "from_bin_code": rec.from_bin.code if rec.from_bin else None,
            "from_pos": (
                [float(rec.from_bin.pos_x), float(rec.from_bin.pos_y), float(rec.from_bin.pos_z)]
                if rec.from_bin
                else None
            ),
            "to_bin_id": str(rec.to_bin_id) if rec.to_bin_id else None,
            "to_bin_code": rec.to_bin.code if rec.to_bin else None,
            "to_pos": (
                [float(rec.to_bin.pos_x), float(rec.to_bin.pos_y), float(rec.to_bin.pos_z)]
                if rec.to_bin
                else None
            ),
            "quantity": str(rec.quantity) if rec.quantity is not None else None,
            "score_delta": str(rec.score_delta),
            "rationale": rec.rationale,
            "payload": rec.payload,
            "approval_status": rec.approval_status,
            "applied_transfer_id": str(rec.applied_transfer_id) if rec.applied_transfer_id else None,
        }
        for rec in run.recommendations
    ]
    return ok_response(
        {
            "id": str(run.id),
            "run_code": run.run_code,
            "warehouse_id": str(run.warehouse_id),
            "warehouse_code": run.warehouse.code if run.warehouse else None,
            "algorithm_type": run.algorithm_type,
            "status": run.status,
            "input_params": run.input_params,
            "summary_metrics": run.summary_metrics,
            "started_at": run.started_at.isoformat(),
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "recommendations": recs,
        },
        request=request,
    )


@router.post("/optimization/run", status_code=status.HTTP_201_CREATED)
async def trigger_optimization(
    body: OptimizationRunRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("optimization:run")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    if body.algorithm_type != "SLOTTING" and not is_feature_enabled("FEATURE_OPT_ADVANCED"):
        _raise_opt_advanced_disabled()
    data = await opt_svc.run_optimization(
        session,
        actor=actor,
        warehouse_id=body.warehouse_id,
        algorithm_type=body.algorithm_type,
        input_params=body.input_params,
    )
    return ok_response(data, request=request)


@router.post("/optimization/runs/{run_id}/apply")
async def apply_optimization(
    run_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("optimization:apply")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    if not is_feature_enabled("FEATURE_OPT_ADVANCED"):
        run_algo = await session.scalar(select(OptimizationRun.algorithm_type).where(OptimizationRun.id == run_id))
        if run_algo is not None and run_algo != "SLOTTING":
            _raise_opt_advanced_disabled()
    data = await opt_svc.apply_optimization_run(session, actor=actor, run_id=run_id)
    return ok_response(data, request=request)


class AllocationRecommendRequest(BaseModel):
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    requested_qty: Decimal = Field(..., gt=0)
    strategy: str = Field("FEFO", pattern="^(FEFO|FIFO)$")


@router.post(
    "/optimization/recommend-allocation",
    dependencies=[Depends(require_feature("FEATURE_OPT_ADVANCED"))],
)
async def recommend_allocation(
    body: AllocationRecommendRequest,
    request: Request,
    user: CurrentUser = Depends(require_permissions("optimization:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Algorithm 1 (Advisory): Recommend exact FEFO/FIFO picks without mutating stock."""
    enforce_warehouse_scope(user, body.warehouse_id)
    data = await opt_svc.recommend_allocation_for_product(
        session,
        warehouse_id=body.warehouse_id,
        product_id=body.product_id,
        requested_qty=body.requested_qty,
        strategy="FEFO" if body.strategy == "FEFO" else "FIFO",
    )
    return ok_response(data, request=request)


@router.get(
    "/optimization/forecast-replenishment",
    dependencies=[Depends(require_feature("FEATURE_OPT_ADVANCED"))],
)
async def forecast_and_replenishment(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    window_days: int = Query(90, ge=7, le=365),
    horizon_days: int = Query(14, ge=1, le=90),
    user: CurrentUser = Depends(require_permissions("optimization:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Algorithms 4 & 5 (Advisory): Demand Forecasting (EWMA) + Replenishment Recommendation."""
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await opt_svc.get_demand_forecast_and_replenishment(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        window_days=window_days,
        horizon_days=horizon_days,
    )
    return ok_response(data, request=request)


@router.get(
    "/optimization/recall-analysis/{batch_code}",
    dependencies=[Depends(require_feature("FEATURE_OPT_ADVANCED"))],
)
async def recall_analysis(
    batch_code: str,
    request: Request,
    user: CurrentUser = Depends(require_permissions("traceability:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Algorithm 6 (Advisory): Deterministic Batch Recall Impact & Financial Exposure Analysis."""
    if not user.has_global_warehouse_scope:
        batch_id = await session.scalar(select(Batch.id).where(Batch.batch_code == batch_code))
        if batch_id is not None:
            await enforce_batch_warehouse_scope(session, user, batch_id)
    data = await opt_svc.get_batch_recall_analysis(session, batch_code=batch_code)
    return ok_response(data, request=request)
