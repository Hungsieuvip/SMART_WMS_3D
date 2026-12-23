"""Milestone M2 Business Intelligence (Track E) & Admin Job/DQ Monitoring Service.

Reads pre-aggregated `analytics.*` facts (< 50ms) to power:
- Unified Dashboard Overview (`/bi/kpis/overview`)
- Fulfillment (OTIF, Fill Rate, Cycle Time)
- Receiving & Supplier Performance (Dock-to-Stock, OTD, QC Pass Rate — also backs upgraded BC04)
- Dispatch Performance
- Warehouse Productivity (Picks/hour, Units/hour, Operator breakdown)
- Inventory Record Accuracy (IRA % & Adjustment Root Causes)
- Expiry & Waste Analysis (30/60/90d exposure, scrap value, FEFO compliance %)
- Admin Worker Jobs, Watermarks & 8-Check Data Quality Inspector
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.application.services.inventory_intelligence_service import ensure_analytics_bootstrapped
from app.infrastructure.db.models import (
    Alert,
    Batch,
    CycleCountSession,
    DataQualityResult,
    EtlWatermark,
    FactBatchLifecycle,
    FactDailyWarehouseKpi,
    FactOrderFulfillment,
    FactReceivingQc,
    InventoryAdjustment,
    InventoryStock,
    JobRun,
    OutboundOrder,
    PickTask,
    Product,
    QualityInspection,
    Supplier,
    User,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)


def _date_bounds(from_date: date | None, to_date: date | None, default_days: int = 90) -> tuple[date, date]:
    end_d = to_date or date.today()
    start_d = from_date or (end_d - timedelta(days=default_days - 1))
    return start_d, end_d


# ==============================================================================
# 1. UNIFIED FAST DASHBOARD & BI KPI OVERVIEW (< 50ms)
# ==============================================================================


async def get_bi_kpis_overview(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    """Unified fast executive KPI overview reading live stock header + analytics.fact_daily_warehouse_kpis."""
    await ensure_analytics_bootstrapped(session)
    start_d, end_d = _date_bounds(from_date, to_date, default_days=90)
    today = date.today()

    # 1. Live stock 4-component header (single indexed aggregate query)
    stk_stmt = select(
        func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
        func.coalesce(func.sum(InventoryStock.qty_reserved), 0),
        func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
        func.coalesce(func.sum(InventoryStock.qty_on_hand * Batch.unit_cost), 0),
    ).join(Batch, Batch.id == InventoryStock.batch_id)
    if scoped_warehouse_ids is not None:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id == warehouse_id)
    oh, res, qr, total_val_vnd = (Decimal(x) for x in (await session.execute(stk_stmt)).one())
    avail = oh - res - qr

    # 2. Per-warehouse breakdown & zone occupancy
    wh_stk_stmt = (
        select(
            Warehouse.id,
            Warehouse.code,
            Warehouse.name,
            func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
            func.coalesce(func.sum(InventoryStock.qty_reserved), 0),
            func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
        )
        .join(InventoryStock, InventoryStock.warehouse_id == Warehouse.id)
        .group_by(Warehouse.id, Warehouse.code, Warehouse.name)
        .order_by(Warehouse.code.asc())
    )
    if scoped_warehouse_ids is not None:
        wh_stk_stmt = wh_stk_stmt.where(Warehouse.id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        wh_stk_stmt = wh_stk_stmt.where(Warehouse.id == warehouse_id)
    wh_breakdown = [
        {
            "warehouse_id": str(wid),
            "warehouse_code": wcode,
            "warehouse_name": wname,
            "qty_on_hand": str(Decimal(w_oh)),
            "qty_reserved": str(Decimal(w_rs)),
            "qty_quarantined": str(Decimal(w_qr)),
            "qty_available": str(Decimal(w_oh) - Decimal(w_rs) - Decimal(w_qr)),
        }
        for wid, wcode, wname, w_oh, w_rs, w_qr in (await session.execute(wh_stk_stmt)).all()
    ]

    bin_total_stmt = select(func.count()).select_from(WarehouseBin)
    bin_occ_stmt = select(func.count(func.distinct(InventoryStock.bin_id))).where(InventoryStock.qty_on_hand > 0)
    if scoped_warehouse_ids is not None:
        bin_total_stmt = bin_total_stmt.where(WarehouseBin.warehouse_id.in_(scoped_warehouse_ids))
        bin_occ_stmt = bin_occ_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        bin_total_stmt = bin_total_stmt.where(WarehouseBin.warehouse_id == warehouse_id)
        bin_occ_stmt = bin_occ_stmt.where(InventoryStock.warehouse_id == warehouse_id)
    total_bins = int(await session.scalar(bin_total_stmt) or 0)
    occ_bins = int(await session.scalar(bin_occ_stmt) or 0)
    occ_pct = round((occ_bins / total_bins) * 100.0, 2) if total_bins else 0.0

    zone_stmt = (
        select(
            WarehouseZone.code,
            WarehouseZone.zone_type,
            func.count(func.distinct(WarehouseBin.id)),
            func.count(func.distinct(InventoryStock.bin_id)),
        )
        .join(WarehouseRack, WarehouseRack.zone_id == WarehouseZone.id)
        .join(WarehouseLevel, WarehouseLevel.rack_id == WarehouseRack.id)
        .join(WarehouseBin, WarehouseBin.level_id == WarehouseLevel.id)
        .outerjoin(
            InventoryStock,
            (InventoryStock.bin_id == WarehouseBin.id) & (InventoryStock.qty_on_hand > 0),
        )
        .group_by(WarehouseZone.code, WarehouseZone.zone_type)
        .order_by(WarehouseZone.code.asc())
    )
    if scoped_warehouse_ids is not None:
        zone_stmt = zone_stmt.where(WarehouseZone.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        zone_stmt = zone_stmt.where(WarehouseZone.warehouse_id == warehouse_id)
    zone_occupancy = [
        {
            "zone_code": zc,
            "zone_type": zt,
            "occupancy_pct": round((int(ob) / int(tb)) * 100.0, 2) if tb else 0.0,
        }
        for zc, zt, tb, ob in (await session.execute(zone_stmt)).all()
    ]

    # 3. Pre-aggregated daily KPI time series from analytics.fact_daily_warehouse_kpis (1 indexed query!)
    kpi_stmt = (
        select(
            FactDailyWarehouseKpi.kpi_date,
            func.coalesce(func.sum(FactDailyWarehouseKpi.total_on_hand), 0),
            func.coalesce(func.sum(FactDailyWarehouseKpi.total_available), 0),
            func.coalesce(func.sum(FactDailyWarehouseKpi.total_value_vnd), 0),
            func.coalesce(func.sum(FactDailyWarehouseKpi.inbound_units), 0),
            func.coalesce(func.sum(FactDailyWarehouseKpi.outbound_units), 0),
            func.avg(FactDailyWarehouseKpi.otif_pct),
            func.avg(FactDailyWarehouseKpi.qc_pass_rate_pct),
            func.avg(FactDailyWarehouseKpi.ira_exact_pct),
            func.avg(FactDailyWarehouseKpi.turnover_annualized),
            func.avg(FactDailyWarehouseKpi.dio_days),
            func.avg(FactDailyWarehouseKpi.picks_per_hour),
            func.avg(FactDailyWarehouseKpi.avg_dock_to_stock_hours),
            func.coalesce(func.sum(FactDailyWarehouseKpi.expiry_exposure_30d_vnd), 0),
            func.coalesce(func.sum(FactDailyWarehouseKpi.expiry_waste_vnd), 0),
        )
        .where(FactDailyWarehouseKpi.kpi_date >= start_d, FactDailyWarehouseKpi.kpi_date <= end_d)
        .group_by(FactDailyWarehouseKpi.kpi_date)
        .order_by(FactDailyWarehouseKpi.kpi_date.asc())
    )
    if scoped_warehouse_ids is not None:
        kpi_stmt = kpi_stmt.where(FactDailyWarehouseKpi.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        kpi_stmt = kpi_stmt.where(FactDailyWarehouseKpi.warehouse_id == warehouse_id)
    kpi_rows = (await session.execute(kpi_stmt)).all()

    daily_series = [
        {
            "date": r[0].isoformat(),
            "total_on_hand": float(Decimal(r[1])),
            "total_available": float(Decimal(r[2])),
            "total_value_vnd": float(Decimal(r[3])),
            "inbound_units": float(Decimal(r[4])),
            "outbound_units": float(Decimal(r[5])),
        }
        for r in kpi_rows
    ]

    latest_kpi = kpi_rows[-1] if kpi_rows else None

    # Live operational alert & QC counts
    pending_qc_stmt = select(func.count(func.distinct(Batch.id))).join(InventoryStock, InventoryStock.batch_id == Batch.id).where(
        Batch.status == "PENDING_QC", InventoryStock.qty_on_hand > 0
    )
    exp_soon_stmt = select(func.count(func.distinct(Batch.id))).join(InventoryStock, InventoryStock.batch_id == Batch.id).where(
        Batch.status == "RELEASED",
        InventoryStock.qty_on_hand > 0,
        Batch.expiry_date.is_not(None),
        Batch.expiry_date <= today + timedelta(days=30),
    )
    alert_stmt = select(func.count()).select_from(Alert).where(
        Alert.status.in_(("OPEN", "ACKNOWLEDGED")), Alert.severity.in_(("HIGH", "CRITICAL"))
    )
    if scoped_warehouse_ids is not None:
        pending_qc_stmt = pending_qc_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
        exp_soon_stmt = exp_soon_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
        alert_stmt = alert_stmt.where(
            (Alert.warehouse_id.in_(scoped_warehouse_ids)) | (Alert.warehouse_id.is_(None))
        )
    elif warehouse_id:
        pending_qc_stmt = pending_qc_stmt.where(InventoryStock.warehouse_id == warehouse_id)
        exp_soon_stmt = exp_soon_stmt.where(InventoryStock.warehouse_id == warehouse_id)
        alert_stmt = alert_stmt.where((Alert.warehouse_id == warehouse_id) | (Alert.warehouse_id.is_(None)))

    pending_qc = int(await session.scalar(pending_qc_stmt) or 0)
    exp_soon = int(await session.scalar(exp_soon_stmt) or 0)
    open_alerts = int(await session.scalar(alert_stmt) or 0)

    return {
        "scope": str(warehouse_id) if warehouse_id else "ALL",
        "from_date": start_d.isoformat(),
        "to_date": end_d.isoformat(),
        "kpis": {
            "total_qty_on_hand": str(oh),
            "total_qty_available": str(avail),
            "total_qty_reserved": str(res),
            "total_qty_quarantined": str(qr),
            "total_inventory_value_vnd": str(total_val_vnd.quantize(Decimal("0.01"))),
            "space_occupancy_pct": occ_pct,
            "pending_qc_batches": pending_qc,
            "expiring_soon_batches": exp_soon,
            "open_high_critical_alerts": open_alerts,
            "otif_pct": round(float(latest_kpi[6]), 2) if latest_kpi and latest_kpi[6] is not None else None,
            "qc_pass_rate_pct": round(float(latest_kpi[7]), 2) if latest_kpi and latest_kpi[7] is not None else None,
            "ira_exact_pct": round(float(latest_kpi[8]), 2) if latest_kpi and latest_kpi[8] is not None else None,
            "turnover_annualized": round(float(latest_kpi[9]), 2) if latest_kpi and latest_kpi[9] is not None else None,
            "dio_days": round(float(latest_kpi[10]), 2) if latest_kpi and latest_kpi[10] is not None else None,
            "picks_per_hour": round(float(latest_kpi[11]), 2) if latest_kpi and latest_kpi[11] is not None else None,
            "avg_dock_to_stock_hours": round(float(latest_kpi[12]), 2) if latest_kpi and latest_kpi[12] is not None else None,
            "expiry_exposure_30d_vnd": str(Decimal(latest_kpi[13]).quantize(Decimal("0.01"))) if latest_kpi else "0.00",
            "expiry_waste_vnd": str(Decimal(latest_kpi[14]).quantize(Decimal("0.01"))) if latest_kpi else "0.00",
        },
        "zone_occupancy": zone_occupancy,
        "warehouses": wh_breakdown,
        "daily_series": daily_series,
    }


# ==============================================================================
# 2. FULFILLMENT & DISPATCH BI
# ==============================================================================


async def get_bi_fulfillment(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    await ensure_analytics_bootstrapped(session)
    start_d, end_d = _date_bounds(from_date, to_date, default_days=90)

    stmt = select(FactOrderFulfillment).where(
        FactOrderFulfillment.order_date >= start_d,
        FactOrderFulfillment.order_date <= end_d,
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(FactOrderFulfillment.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(FactOrderFulfillment.warehouse_id == warehouse_id)
    rows = (await session.execute(stmt.order_by(FactOrderFulfillment.order_date.asc()))).scalars().all()

    dispatched = [r for r in rows if r.order_status == "DISPATCHED"]
    disp_n = len(dispatched)
    otif_n = sum(1 for r in dispatched if r.otif_flag)
    ontime_n = sum(1 for r in dispatched if r.on_time_flag)
    infull_n = sum(1 for r in dispatched if r.in_full_flag)
    l_req = sum(r.lines_requested for r in dispatched)
    l_full = sum(r.lines_filled_in_full for r in dispatched)
    u_req = sum((r.units_requested for r in dispatched), Decimal("0"))
    u_pick = sum((r.units_picked for r in dispatched), Decimal("0"))
    u_short = sum((r.units_short for r in dispatched), Decimal("0"))
    cycles = [float(r.order_cycle_hours) for r in dispatched if r.order_cycle_hours is not None]

    trend_map: dict[date, dict[str, Any]] = {}
    for r in dispatched:
        dt = r.dispatched_date or r.order_date
        cur = trend_map.setdefault(dt, {"date": dt.isoformat(), "orders": 0, "otif": 0, "units_picked": 0.0, "units_short": 0.0})
        cur["orders"] += 1
        cur["otif"] += 1 if r.otif_flag else 0
        cur["units_picked"] += float(r.units_picked)
        cur["units_short"] += float(r.units_short)
    trend = [
        {**v, "otif_pct": round((v["otif"] / v["orders"]) * 100.0, 2) if v["orders"] else 0.0}
        for _, v in sorted(trend_map.items())
    ]

    return {
        "from_date": start_d.isoformat(),
        "to_date": end_d.isoformat(),
        "summary": {
            "total_orders": len(rows),
            "dispatched_orders": disp_n,
            "cancelled_orders": sum(1 for r in rows if r.order_status == "CANCELLED"),
            "otif_pct": round((otif_n / disp_n) * 100.0, 2) if disp_n else 0.0,
            "on_time_pct": round((ontime_n / disp_n) * 100.0, 2) if disp_n else 0.0,
            "in_full_pct": round((infull_n / disp_n) * 100.0, 2) if disp_n else 0.0,
            "line_fill_rate_pct": round((l_full / l_req) * 100.0, 2) if l_req else 0.0,
            "unit_fill_rate_pct": round((float(u_pick) / float(u_req)) * 100.0, 2) if u_req > 0 else 0.0,
            "short_pick_rate_pct": round((float(u_short) / float(u_req)) * 100.0, 2) if u_req > 0 else 0.0,
            "avg_order_cycle_hours": round(sum(cycles) / len(cycles), 2) if cycles else None,
        },
        "trend": trend,
    }


async def get_bi_dispatch(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    ful = await get_bi_fulfillment(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_warehouse_ids,
        from_date=from_date,
        to_date=to_date,
    )
    s = ful["summary"]
    total = s["total_orders"]
    cancel_pct = round((s["cancelled_orders"] / total) * 100.0, 2) if total else 0.0
    return {
        "from_date": ful["from_date"],
        "to_date": ful["to_date"],
        "summary": {
            "total_outbound_orders": total,
            "dispatched_orders": s["dispatched_orders"],
            "cancelled_orders": s["cancelled_orders"],
            "cancellation_rate_pct": cancel_pct,
            "on_time_dispatch_pct": s["on_time_pct"],
            "avg_order_cycle_hours": s["avg_order_cycle_hours"],
        },
        "daily_volume": ful["trend"],
    }


# ==============================================================================
# 3. RECEIVING & SUPPLIER PERFORMANCE BI (ALSO BACKS UPGRADED BC04)
# ==============================================================================


async def get_bi_receiving(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    await ensure_analytics_bootstrapped(session)
    start_d, end_d = _date_bounds(from_date, to_date, default_days=90)

    stmt = select(FactReceivingQc).where(
        FactReceivingQc.expected_date >= start_d,
        FactReceivingQc.expected_date <= end_d,
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(FactReceivingQc.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(FactReceivingQc.warehouse_id == warehouse_id)
    rows = (await session.execute(stmt)).scalars().all()

    received_rows = [r for r in rows if r.received_date is not None]
    n_recv = len(received_rows)
    on_time_n = sum(1 for r in received_rows if r.on_time_flag)
    in_full_n = sum(1 for r in received_rows if r.in_full_flag)
    tot_exp = sum((r.expected_qty for r in received_rows), Decimal("0"))
    tot_rec = sum((r.received_qty for r in received_rows), Decimal("0"))
    tot_acc = sum((r.accepted_qty for r in received_rows), Decimal("0"))
    tot_rej = sum((r.rejected_qty for r in received_rows), Decimal("0"))
    dts_vals = [float(r.dock_to_stock_hours) for r in received_rows if r.dock_to_stock_hours is not None]

    # QC turnaround from fact_batch_lifecycle
    qc_t_stmt = select(func.avg(FactBatchLifecycle.qc_turnaround_hours)).where(FactBatchLifecycle.qc_turnaround_hours.is_not(None))
    if scoped_warehouse_ids is not None:
        qc_t_stmt = qc_t_stmt.where(FactBatchLifecycle.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        qc_t_stmt = qc_t_stmt.where(FactBatchLifecycle.warehouse_id == warehouse_id)
    avg_qc_h = await session.scalar(qc_t_stmt)

    # Supplier scorecard aggregation
    sups = {s.id: s for s in (await session.execute(select(Supplier).order_by(Supplier.code.asc()))).scalars().all()}
    sup_buckets: dict[uuid.UUID, list[FactReceivingQc]] = defaultdict(list)
    for r in received_rows:
        sup_buckets[r.supplier_id].append(r)

    qc_sup_stmt = (
        select(
            Batch.supplier_id,
            func.count(),
            func.coalesce(
                func.sum(cast(QualityInspection.result.in_(("PASS", "CONDITIONAL_PASS")), Integer)),
                0,
            ),
        )
        .join(Batch, Batch.id == QualityInspection.batch_id)
        .group_by(Batch.supplier_id)
    )
    if scoped_warehouse_ids is not None:
        qc_sup_stmt = qc_sup_stmt.where(QualityInspection.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        qc_sup_stmt = qc_sup_stmt.where(QualityInspection.warehouse_id == warehouse_id)
    qc_by_sup_rows = (await session.execute(qc_sup_stmt)).all()
    qc_sup_map = {sid: (int(tot), int(pas)) for sid, tot, pas in qc_by_sup_rows}

    suppliers_out = []
    for sid, s_obj in sups.items():
        s_rows = sup_buckets.get(sid, [])
        cnt = len(s_rows)
        otd_pct = round((sum(1 for x in s_rows if x.on_time_flag) / cnt) * 100.0, 2) if cnt else None
        s_exp = sum((x.expected_qty for x in s_rows), Decimal("0"))
        s_acc = sum((x.accepted_qty for x in s_rows), Decimal("0"))
        fill_pct = round((float(s_acc) / float(s_exp)) * 100.0, 2) if s_exp > 0 else None
        lt_vals = [float(x.lead_time_days) for x in s_rows if x.lead_time_days is not None]
        avg_lt = round(sum(lt_vals) / len(lt_vals), 2) if lt_vals else None
        q_tot, q_pas = qc_sup_map.get(sid, (0, 0))
        qc_pass_pct = round((q_pas / q_tot) * 100.0, 2) if q_tot else None

        # Composite weighted score (40% OTD + 35% QC Pass + 25% Fill Rate)
        comps = []
        weights = []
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

        suppliers_out.append(
            {
                "supplier_id": str(sid),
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

    return {
        "from_date": start_d.isoformat(),
        "to_date": end_d.isoformat(),
        "summary": {
            "total_receipt_lines": n_recv,
            "on_time_receiving_pct": round((on_time_n / n_recv) * 100.0, 2) if n_recv else 0.0,
            "in_full_receiving_pct": round((in_full_n / n_recv) * 100.0, 2) if n_recv else 0.0,
            "receiving_accuracy_pct": round((float(tot_acc) / float(tot_exp)) * 100.0, 2) if tot_exp > 0 else 0.0,
            "rejection_rate_pct": round((float(tot_rej) / float(tot_rec)) * 100.0, 2) if tot_rec > 0 else 0.0,
            "avg_dock_to_stock_hours": round(sum(dts_vals) / len(dts_vals), 2) if dts_vals else None,
            "avg_qc_turnaround_hours": round(float(avg_qc_h), 2) if avg_qc_h is not None else None,
        },
        "suppliers": suppliers_out,
    }


# ==============================================================================
# 4. WAREHOUSE PRODUCTIVITY BI
# ==============================================================================


async def get_bi_productivity(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    start_d, end_d = _date_bounds(from_date, to_date, default_days=90)
    start_ts = datetime.combine(start_d, datetime.min.time(), tzinfo=UTC)
    end_ts = datetime.combine(end_d, datetime.max.time(), tzinfo=UTC)

    stmt = (
        select(PickTask, User.username, User.full_name)
        .join(OutboundOrder, OutboundOrder.id == PickTask.outbound_order_id)
        .outerjoin(User, User.id == PickTask.assigned_to)
        .where(
            PickTask.status.in_(("COMPLETED", "SHORT_PICKED")),
            PickTask.completed_at.is_not(None),
            PickTask.completed_at >= start_ts,
            PickTask.completed_at <= end_ts,
        )
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(OutboundOrder.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(OutboundOrder.warehouse_id == warehouse_id)
    rows = (await session.execute(stmt)).all()

    total_picks = len(rows)
    total_units = Decimal("0")
    total_hours = 0.0
    scan_verified_picks = 0
    by_op: dict[str, dict[str, Any]] = {}

    for pt, uname, fname in rows:
        total_units += pt.qty_picked
        if pt.verified_by_scan:
            scan_verified_picks += 1
        hrs = 0.0
        if pt.started_at and pt.completed_at and pt.completed_at >= pt.started_at:
            hrs = max(0.01, (pt.completed_at - pt.started_at).total_seconds() / 3600.0)
            total_hours += hrs
        op_key = uname or "unassigned"
        cur = by_op.setdefault(
            op_key,
            {"username": op_key, "full_name": fname or "Chưa gán", "picks": 0, "units": Decimal("0"), "hours": 0.0, "scan_verified": 0},
        )
        cur["picks"] += 1
        cur["units"] += pt.qty_picked
        cur["hours"] += hrs
        cur["scan_verified"] += 1 if pt.verified_by_scan else 0

    operators = [
        {
            "username": v["username"],
            "full_name": v["full_name"],
            "picks_completed": v["picks"],
            "units_picked": str(v["units"]),
            "picks_per_hour": round(v["picks"] / v["hours"], 2) if v["hours"] > 0 else None,
            "units_per_hour": round(float(v["units"]) / v["hours"], 2) if v["hours"] > 0 else None,
            "scan_verified_pct": round((v["scan_verified"] / v["picks"]) * 100.0, 2) if v["picks"] else 0.0,
        }
        for v in sorted(by_op.values(), key=lambda x: -x["picks"])
    ]

    return {
        "from_date": start_d.isoformat(),
        "to_date": end_d.isoformat(),
        "summary": {
            "total_picks_completed": total_picks,
            "total_units_picked": str(total_units),
            "picks_per_hour": round(total_picks / total_hours, 2) if total_hours > 0 else None,
            "units_per_hour": round(float(total_units) / total_hours, 2) if total_hours > 0 else None,
            "scan_verified_pick_pct": round((scan_verified_picks / total_picks) * 100.0, 2) if total_picks else 0.0,
        },
        "operators": operators,
    }


# ==============================================================================
# 5. INVENTORY RECORD ACCURACY (IRA) & ADJUSTMENT ROOT CAUSES BI
# ==============================================================================


async def get_bi_inventory_accuracy(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    start_d, end_d = _date_bounds(from_date, to_date, default_days=90)
    start_ts = datetime.combine(start_d, datetime.min.time(), tzinfo=UTC)
    end_ts = datetime.combine(end_d, datetime.max.time(), tzinfo=UTC)

    cc_stmt = (
        select(CycleCountSession)
        .where(
            CycleCountSession.status == "COMPLETED",
            CycleCountSession.completed_at >= start_ts,
            CycleCountSession.completed_at <= end_ts,
        )
        .options(selectinload(CycleCountSession.lines))
        .order_by(CycleCountSession.completed_at.asc())
    )
    if scoped_warehouse_ids is not None:
        cc_stmt = cc_stmt.where(CycleCountSession.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        cc_stmt = cc_stmt.where(CycleCountSession.warehouse_id == warehouse_id)
    sessions = (await session.execute(cc_stmt)).scalars().all()

    total_lines = 0
    exact_lines = 0
    tol_lines = 0
    abs_var_vnd = Decimal("0")
    session_trend: list[dict[str, Any]] = []
    for s in sessions:
        n_l = len(s.lines)
        ex = sum(1 for ln in s.lines if ln.variance_qty == 0)
        tl = sum(
            1
            for ln in s.lines
            if ln.variance_qty is not None
            and (
                ln.variance_qty == 0
                or (ln.system_qty_snapshot > 0 and abs(ln.variance_qty) / ln.system_qty_snapshot <= Decimal("0.01"))
            )
        )
        s_vnd = sum((abs(ln.variance_value_vnd or Decimal("0")) for ln in s.lines), Decimal("0"))
        total_lines += n_l
        exact_lines += ex
        tol_lines += tl
        abs_var_vnd += s_vnd
        session_trend.append(
            {
                "session_code": s.session_code,
                "completed_at": s.completed_at.isoformat() if s.completed_at else None,
                "total_lines": n_l,
                "ira_exact_pct": round((ex / n_l) * 100.0, 2) if n_l else 0.0,
                "ira_tolerance_pct": round((tl / n_l) * 100.0, 2) if n_l else 0.0,
                "abs_variance_vnd": str(s_vnd.quantize(Decimal("0.01"))),
            }
        )

    # Adjustment root-cause breakdown
    adj_stmt = (
        select(
            InventoryAdjustment.adjustment_type,
            func.count(),
            func.coalesce(func.sum(InventoryAdjustment.delta_qty), 0),
        )
        .where(
            InventoryAdjustment.status == "APPROVED",
            InventoryAdjustment.created_at >= start_ts,
            InventoryAdjustment.created_at <= end_ts,
        )
        .group_by(InventoryAdjustment.adjustment_type)
    )
    if scoped_warehouse_ids is not None:
        adj_stmt = adj_stmt.where(InventoryAdjustment.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        adj_stmt = adj_stmt.where(InventoryAdjustment.warehouse_id == warehouse_id)
    adj_causes = [
        {"adjustment_type": atype, "count": int(cnt), "net_delta_qty": str(Decimal(dq))}
        for atype, cnt, dq in (await session.execute(adj_stmt)).all()
    ]

    return {
        "from_date": start_d.isoformat(),
        "to_date": end_d.isoformat(),
        "summary": {
            "completed_sessions": len(sessions),
            "total_lines_counted": total_lines,
            "ira_exact_pct": round((exact_lines / total_lines) * 100.0, 2) if total_lines else None,
            "ira_tolerance_pct": round((tol_lines / total_lines) * 100.0, 2) if total_lines else None,
            "total_abs_variance_vnd": str(abs_var_vnd.quantize(Decimal("0.01"))),
        },
        "sessions": session_trend,
        "adjustment_causes": adj_causes,
    }


# ==============================================================================
# 6. EXPIRY & WASTE ANALYSIS BI
# ==============================================================================


async def get_bi_expiry_waste(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> dict[str, Any]:
    await ensure_analytics_bootstrapped(session)
    today = date.today()

    stk_stmt = (
        select(InventoryStock, Batch, Product, Warehouse)
        .join(Batch, Batch.id == InventoryStock.batch_id)
        .join(Product, Product.id == InventoryStock.product_id)
        .join(Warehouse, Warehouse.id == InventoryStock.warehouse_id)
        .where(InventoryStock.qty_on_hand > 0)
    )
    if scoped_warehouse_ids is not None:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id == warehouse_id)
    rows = (await session.execute(stk_stmt)).all()

    exp_30_q = exp_60_q = exp_90_q = expired_q = Decimal("0")
    exp_30_v = exp_60_v = exp_90_v = expired_v = Decimal("0")
    at_risk_batches: list[dict[str, Any]] = []

    for stk, b, p, w in rows:
        q = stk.qty_on_hand
        v = q * (b.unit_cost or p.standard_cost)
        if b.expiry_date is None:
            continue
        days_left = (b.expiry_date - today).days
        if days_left <= 0 or b.status == "EXPIRED":
            expired_q += q
            expired_v += v
        elif days_left <= 30:
            exp_30_q += q
            exp_30_v += v
        elif days_left <= 60:
            exp_60_q += q
            exp_60_v += v
        elif days_left <= 90:
            exp_90_q += q
            exp_90_v += v

        if days_left <= 90:
            at_risk_batches.append(
                {
                    "warehouse_code": w.code,
                    "batch_code": b.batch_code,
                    "sku": p.sku,
                    "product_name": p.name,
                    "status": b.status,
                    "expiry_date": b.expiry_date.isoformat(),
                    "days_to_expiry": days_left,
                    "qty_on_hand": str(q),
                    "value_vnd": str(v.quantize(Decimal("0.01"))),
                }
            )

    at_risk_batches.sort(key=lambda x: (int(x["days_to_expiry"]), -Decimal(x["value_vnd"])))

    # Lifecycle waste & FEFO compliance from analytics.fact_batch_lifecycle
    lc_stmt = select(
        func.count(),
        func.coalesce(func.sum(cast(FactBatchLifecycle.fefo_compliant_flag, Integer)), 0),
        func.coalesce(func.sum(FactBatchLifecycle.wasted_qty), 0),
        func.coalesce(func.sum(FactBatchLifecycle.waste_value_vnd), 0),
    )
    if scoped_warehouse_ids is not None:
        lc_stmt = lc_stmt.where(FactBatchLifecycle.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        lc_stmt = lc_stmt.where(FactBatchLifecycle.warehouse_id == warehouse_id)
    lc_tot, fefo_ok, waste_q, waste_v = (await session.execute(lc_stmt)).one()

    return {
        "as_of_date": today.isoformat(),
        "exposure": {
            "expired_qty": str(expired_q),
            "expired_value_vnd": str(expired_v.quantize(Decimal("0.01"))),
            "expiring_30d_qty": str(exp_30_q),
            "expiring_30d_value_vnd": str(exp_30_v.quantize(Decimal("0.01"))),
            "expiring_60d_qty": str(exp_60_q),
            "expiring_60d_value_vnd": str(exp_60_v.quantize(Decimal("0.01"))),
            "expiring_90d_qty": str(exp_90_q),
            "expiring_90d_value_vnd": str(exp_90_v.quantize(Decimal("0.01"))),
        },
        "waste_and_fefo": {
            "total_wasted_qty": str(Decimal(waste_q)),
            "total_waste_value_vnd": str(Decimal(waste_v).quantize(Decimal("0.01"))),
            "fefo_compliance_pct": round((int(fefo_ok) / int(lc_tot)) * 100.0, 2) if lc_tot else 100.0,
        },
        "at_risk_batches": at_risk_batches[:50],
    }


# ==============================================================================
# 7. ADMIN BACKGROUND JOBS, WATERMARKS & DATA QUALITY INSPECTOR
# ==============================================================================


async def get_admin_jobs_and_dq(session: AsyncSession, *, limit: int = 30) -> dict[str, Any]:
    runs = (
        (await session.execute(select(JobRun).order_by(JobRun.started_at.desc()).limit(limit))).scalars().all()
    )
    watermarks = (
        (await session.execute(select(EtlWatermark).order_by(EtlWatermark.pipeline_name.asc()))).scalars().all()
    )
    latest_dq_run_id = await session.scalar(
        select(DataQualityResult.run_id).order_by(DataQualityResult.checked_at.desc()).limit(1)
    )
    dq_rows: list[DataQualityResult] = []
    if latest_dq_run_id is not None:
        dq_rows = list(
            (
                await session.execute(
                    select(DataQualityResult)
                    .where(DataQualityResult.run_id == latest_dq_run_id)
                    .order_by(DataQualityResult.check_name.asc())
                )
            )
            .scalars()
            .all()
        )

    return {
        "job_runs": [
            {
                "id": str(r.id),
                "job_name": r.job_name,
                "worker_id": r.worker_id,
                "status": r.status,
                "started_at": r.started_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "duration_ms": r.duration_ms,
                "records_processed": r.records_processed,
                "metrics": r.metrics_json,
                "error_message": r.error_message,
            }
            for r in runs
        ],
        "watermarks": [
            {
                "pipeline_name": w.pipeline_name,
                "last_sequence_no": w.last_sequence_no,
                "last_updated_at": w.last_updated_at.isoformat() if w.last_updated_at else None,
                "last_snapshot_date": w.last_snapshot_date.isoformat() if w.last_snapshot_date else None,
                "status": w.status,
            }
            for w in watermarks
        ],
        "latest_data_quality": [
            {
                "id": str(d.id),
                "run_id": str(d.run_id),
                "check_name": d.check_name,
                "severity": d.severity,
                "status": d.status,
                "expected_metric": d.expected_metric,
                "actual_metric": d.actual_metric,
                "discrepancy_count": d.discrepancy_count,
                "details": d.sample_details_json,
                "checked_at": d.checked_at.isoformat(),
            }
            for d in dq_rows
        ],
    }

