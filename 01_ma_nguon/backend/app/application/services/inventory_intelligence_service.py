"""Milestone M2 Advanced Inventory Intelligence Service (Track A).

Provides:
- ABC-XYZ 3x3 matrix query & on-demand recalculation
- Inventory Aging & Dead Stock / Expiry-Before-Sellout analysis
- Inventory Turnover Ratio & DIO (30 / 90 / 365 day windows)
- Stockout Risk & Overstock Risk workspaces (clean Net Position, Statistical SS, Dynamic ROP)
- Per-warehouse Policy CRUD (`product_warehouse_policies`)
- Persisted Holt/Croston/EWMA Demand Forecasts & on-demand runner
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser, enforce_warehouse_scope, resolve_scoped_warehouse_ids
from app.api.dependencies.pagination import PaginationParams, escape_like
from app.application.services.analytics_etl_service import (
    backfill_historical_analytics,
    run_abc_xyz_and_aging_marts,
)
from app.application.services.audit_helper import append_audit_log
from app.domain.exceptions import NotFoundException
from app.domain.solvers.inventory_intelligence_solvers import (
    ForecastMethod,
    compute_safety_stock_rop_and_risks,
    compute_turnover_and_dio,
    forecast_demand_auto,
)
from app.infrastructure.db.models import (
    Batch,
    DemandForecast,
    FactInventoryDailySnapshot,
    InboundOrder,
    InboundOrderItem,
    InventoryStock,
    MartAbcXyzClassification,
    MartAgingDeadStock,
    OutboundOrder,
    OutboundOrderItem,
    Product,
    ProductCategory,
    ProductWarehousePolicy,
    SalesOrder,
    SalesOrderItem,
    SystemSetting,
    Warehouse,
    WarehouseBin,
)


async def ensure_analytics_bootstrapped(session: AsyncSession) -> None:
    """Lazily populate analytics marts & snapshots if empty (e.g. fresh DB before worker first tick)."""
    has_abc = await session.scalar(select(func.count()).select_from(MartAbcXyzClassification))
    has_snap = await session.scalar(select(func.count()).select_from(FactInventoryDailySnapshot))
    if not has_abc or not has_snap:
        await backfill_historical_analytics(session, days=30)
        await session.commit()


# ==============================================================================
# 1. ABC-XYZ 3x3 CLASSIFICATION
# ==============================================================================


async def get_abc_xyz_report(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    abc_class: str | None = None,
    xyz_class: str | None = None,
    search: str | None = None,
    pagination: PaginationParams,
) -> tuple[dict[str, Any], int]:
    """Return 3x3 ABC-XYZ matrix summary plus paginated SKU breakdown."""
    await ensure_analytics_bootstrapped(session)
    latest_dt = await session.scalar(select(func.max(MartAbcXyzClassification.snapshot_date)))
    if latest_dt is None:
        return {"snapshot_date": None, "matrix": {}, "items": []}, 0

    base = (
        select(MartAbcXyzClassification, Product, Warehouse, ProductWarehousePolicy)
        .join(Product, Product.id == MartAbcXyzClassification.product_id)
        .join(Warehouse, Warehouse.id == MartAbcXyzClassification.warehouse_id)
        .outerjoin(
            ProductWarehousePolicy,
            (ProductWarehousePolicy.warehouse_id == MartAbcXyzClassification.warehouse_id)
            & (ProductWarehousePolicy.product_id == MartAbcXyzClassification.product_id),
        )
        .where(MartAbcXyzClassification.snapshot_date == latest_dt)
    )
    if scoped_warehouse_ids is not None:
        base = base.where(MartAbcXyzClassification.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        base = base.where(MartAbcXyzClassification.warehouse_id == warehouse_id)

    # Full matrix counts across warehouse scope (before cell filter)
    mat_stmt = (
        select(
            MartAbcXyzClassification.matrix_cell,
            func.count(),
            func.coalesce(func.sum(MartAbcXyzClassification.usage_value_90d), 0),
        )
        .where(MartAbcXyzClassification.snapshot_date == latest_dt)
        .group_by(MartAbcXyzClassification.matrix_cell)
    )
    if scoped_warehouse_ids is not None:
        mat_stmt = mat_stmt.where(MartAbcXyzClassification.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        mat_stmt = mat_stmt.where(MartAbcXyzClassification.warehouse_id == warehouse_id)
    mat_rows = (await session.execute(mat_stmt)).all()
    matrix: dict[str, dict[str, Any]] = {
        f"{a}{x}": {"sku_count": 0, "usage_value_90d": "0.00"} for a in ("A", "B", "C") for x in ("X", "Y", "Z")
    }
    for cell, cnt, val_sum in mat_rows:
        if cell in matrix:
            matrix[cell] = {"sku_count": int(cnt), "usage_value_90d": str(Decimal(val_sum).quantize(Decimal("0.01")))}

    # Filtered detail query
    filtered = base
    if abc_class:
        filtered = filtered.where(MartAbcXyzClassification.abc_class == abc_class.upper())
    if xyz_class:
        filtered = filtered.where(MartAbcXyzClassification.xyz_class == xyz_class.upper())
    if search:
        pat = f"%{escape_like(search)}%"
        filtered = filtered.where(Product.sku.ilike(pat) | Product.name.ilike(pat))

    total = int(await session.scalar(select(func.count()).select_from(filtered.subquery())) or 0)
    rows = (
        await session.execute(
            filtered.order_by(MartAbcXyzClassification.usage_value_90d.desc(), Product.sku.asc())
            .offset(pagination.offset)
            .limit(pagination.page_size)
        )
    ).all()

    items = [
        {
            "warehouse_id": str(m.warehouse_id),
            "warehouse_code": w.code,
            "product_id": str(m.product_id),
            "sku": p.sku,
            "product_name": p.name,
            "usage_qty_90d": str(m.usage_qty_90d),
            "usage_value_90d": str(m.usage_value_90d),
            "cumulative_value_pct": str(m.cumulative_value_pct),
            "weekly_demand_mean": str(m.weekly_demand_mean),
            "weekly_demand_cv": str(m.weekly_demand_cv) if m.weekly_demand_cv is not None else None,
            "abc_class": m.abc_class,
            "xyz_class": m.xyz_class,
            "matrix_cell": m.matrix_cell,
            "is_new_sku": m.is_new_sku,
            "override_locked": bool(pol.abc_override_locked if pol else p.abc_override_locked),
        }
        for m, p, w, pol in rows
    ]
    return {"snapshot_date": latest_dt.isoformat(), "matrix": matrix, "items": items}, total


async def recalculate_abc_xyz(session: AsyncSession, *, actor: CurrentUser) -> dict[str, Any]:
    """On-demand recomputation of ABC-XYZ, Demand Forecasts, and Aging marts."""
    res = await run_abc_xyz_and_aging_marts(session)
    append_audit_log(
        session,
        actor=actor,
        action="RECALCULATE_ABC_XYZ",
        entity_type="mart_abc_xyz_classification",
        entity_id="all",
        new_values=res,
    )
    await session.commit()
    return res


# ==============================================================================
# 2. INVENTORY AGING & DEAD STOCK (ENH-A.2)
# ==============================================================================


async def get_aging_report(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    category_id: uuid.UUID | None = None,
    bucket: str | None = None,
    pagination: PaginationParams,
) -> tuple[dict[str, Any], int]:
    """Return aging bracket summary (0-30 / 31-60 / 61-90 / 91-180 / 180+) and paginated SKU rows."""
    await ensure_analytics_bootstrapped(session)
    latest_dt = await session.scalar(select(func.max(MartAgingDeadStock.snapshot_date)))
    if latest_dt is None:
        return {"snapshot_date": None, "buckets": {}, "items": []}, 0

    base = (
        select(MartAgingDeadStock, Product, Warehouse, ProductCategory)
        .join(Product, Product.id == MartAgingDeadStock.product_id)
        .join(Warehouse, Warehouse.id == MartAgingDeadStock.warehouse_id)
        .join(ProductCategory, ProductCategory.id == Product.category_id)
        .where(MartAgingDeadStock.snapshot_date == latest_dt)
    )
    if scoped_warehouse_ids is not None:
        base = base.where(MartAgingDeadStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        base = base.where(MartAgingDeadStock.warehouse_id == warehouse_id)
    if category_id:
        base = base.where(Product.category_id == category_id)

    # Aggregate bucket summary across matching scope
    sum_stmt = (
        select(
            func.coalesce(func.sum(MartAgingDeadStock.qty_0_30), 0),
            func.coalesce(func.sum(MartAgingDeadStock.qty_31_60), 0),
            func.coalesce(func.sum(MartAgingDeadStock.qty_61_90), 0),
            func.coalesce(func.sum(MartAgingDeadStock.qty_91_180), 0),
            func.coalesce(func.sum(MartAgingDeadStock.qty_180_plus), 0),
            func.coalesce(func.sum(MartAgingDeadStock.total_value_vnd), 0),
            func.coalesce(func.sum(MartAgingDeadStock.projected_expiry_waste_qty), 0),
            func.coalesce(func.sum(MartAgingDeadStock.projected_expiry_waste_vnd), 0),
        )
        .join(Product, Product.id == MartAgingDeadStock.product_id)
        .where(MartAgingDeadStock.snapshot_date == latest_dt)
    )
    if scoped_warehouse_ids is not None:
        sum_stmt = sum_stmt.where(MartAgingDeadStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        sum_stmt = sum_stmt.where(MartAgingDeadStock.warehouse_id == warehouse_id)
    if category_id:
        sum_stmt = sum_stmt.where(Product.category_id == category_id)
    s_row = (await session.execute(sum_stmt)).one()

    bucket_col_map = {
        "0-30": MartAgingDeadStock.qty_0_30,
        "31-60": MartAgingDeadStock.qty_31_60,
        "61-90": MartAgingDeadStock.qty_61_90,
        "91-180": MartAgingDeadStock.qty_91_180,
        "180+": MartAgingDeadStock.qty_180_plus,
    }
    if bucket and bucket in bucket_col_map:
        base = base.where(bucket_col_map[bucket] > 0)

    total = int(await session.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = (
        await session.execute(
            base.order_by(MartAgingDeadStock.max_age_days.desc(), MartAgingDeadStock.total_value_vnd.desc())
            .offset(pagination.offset)
            .limit(pagination.page_size)
        )
    ).all()

    items = [
        {
            "warehouse_id": str(m.warehouse_id),
            "warehouse_code": w.code,
            "product_id": str(m.product_id),
            "sku": p.sku,
            "product_name": p.name,
            "category_name": cat.name,
            "qty_0_30": str(m.qty_0_30),
            "qty_31_60": str(m.qty_31_60),
            "qty_61_90": str(m.qty_61_90),
            "qty_91_180": str(m.qty_91_180),
            "qty_180_plus": str(m.qty_180_plus),
            "total_qty": str(m.total_qty),
            "total_value_vnd": str(m.total_value_vnd),
            "max_age_days": m.max_age_days,
            "days_since_last_outbound": m.days_since_last_outbound,
            "status_flag": m.status_flag,
            "projected_expiry_waste_qty": str(m.projected_expiry_waste_qty),
            "projected_expiry_waste_vnd": str(m.projected_expiry_waste_vnd),
        }
        for m, p, w, cat in rows
    ]

    return {
        "snapshot_date": latest_dt.isoformat(),
        "buckets": {
            "0-30": str(Decimal(s_row[0])),
            "31-60": str(Decimal(s_row[1])),
            "61-90": str(Decimal(s_row[2])),
            "91-180": str(Decimal(s_row[3])),
            "180+": str(Decimal(s_row[4])),
        },
        "total_value_vnd": str(Decimal(s_row[5]).quantize(Decimal("0.01"))),
        "projected_expiry_waste_qty": str(Decimal(s_row[6])),
        "projected_expiry_waste_vnd": str(Decimal(s_row[7]).quantize(Decimal("0.01"))),
        "items": items,
    }, total


async def get_dead_stock_report(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    status_flag: str | None = None,
    pagination: PaginationParams,
    unpaged: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """Return SKUs flagged as SLOW_MOVING, DEAD_STOCK, or EXPIRY_EXCEEDS_DEMAND."""
    await ensure_analytics_bootstrapped(session)
    latest_dt = await session.scalar(select(func.max(MartAgingDeadStock.snapshot_date)))
    if latest_dt is None:
        return [], 0

    stmt = (
        select(MartAgingDeadStock, Product, Warehouse)
        .join(Product, Product.id == MartAgingDeadStock.product_id)
        .join(Warehouse, Warehouse.id == MartAgingDeadStock.warehouse_id)
        .where(MartAgingDeadStock.snapshot_date == latest_dt)
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(MartAgingDeadStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(MartAgingDeadStock.warehouse_id == warehouse_id)
    if status_flag:
        stmt = stmt.where(MartAgingDeadStock.status_flag == status_flag)
    else:
        stmt = stmt.where(MartAgingDeadStock.status_flag.in_(("SLOW_MOVING", "DEAD_STOCK", "EXPIRY_EXCEEDS_DEMAND")))

    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(MartAgingDeadStock.projected_expiry_waste_vnd.desc(), MartAgingDeadStock.total_value_vnd.desc())
    if not unpaged:
        ordered = ordered.offset(pagination.offset).limit(pagination.page_size)
    rows = (await session.execute(ordered)).all()

    items = [
        {
            "warehouse_id": str(m.warehouse_id),
            "warehouse_code": w.code,
            "product_id": str(m.product_id),
            "sku": p.sku,
            "product_name": p.name,
            "total_qty": str(m.total_qty),
            "total_value_vnd": str(m.total_value_vnd),
            "max_age_days": m.max_age_days,
            "days_since_last_outbound": m.days_since_last_outbound,
            "status_flag": m.status_flag,
            "projected_expiry_waste_qty": str(m.projected_expiry_waste_qty),
            "projected_expiry_waste_vnd": str(m.projected_expiry_waste_vnd),
        }
        for m, p, w in rows
    ]
    return items, total


# ==============================================================================
# 3. INVENTORY TURNOVER & DIO (ENH-A.3)
# ==============================================================================


async def get_turnover_report(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    window_days: int = 90,
    category_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Compute annualized Inventory Turnover Ratio & DIO overall, by warehouse, category, and SKU."""
    await ensure_analytics_bootstrapped(session)
    today = date.today()
    start_dt = today - timedelta(days=window_days - 1)
    start_ts = datetime.combine(start_dt, datetime.min.time(), tzinfo=UTC)

    # Dispatched COGS per (wh, prod)
    cogs_stmt = (
        select(
            OutboundOrder.warehouse_id,
            OutboundOrderItem.product_id,
            func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0),
            func.coalesce(func.sum(OutboundOrderItem.picked_qty * func.coalesce(Batch.unit_cost, Product.standard_cost)), 0),
        )
        .select_from(OutboundOrderItem)
        .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
        .join(Product, Product.id == OutboundOrderItem.product_id)
        .outerjoin(Batch, Batch.id == OutboundOrderItem.batch_id)
        .where(
            OutboundOrder.status == "DISPATCHED",
            OutboundOrder.dispatched_at.is_not(None),
            OutboundOrder.dispatched_at >= start_ts,
        )
        .group_by(OutboundOrder.warehouse_id, OutboundOrderItem.product_id)
    )
    if scoped_warehouse_ids is not None:
        cogs_stmt = cogs_stmt.where(OutboundOrder.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        cogs_stmt = cogs_stmt.where(OutboundOrder.warehouse_id == warehouse_id)
    if category_id:
        cogs_stmt = cogs_stmt.where(Product.category_id == category_id)
    cogs_rows = (await session.execute(cogs_stmt)).all()
    cogs_map: dict[tuple[uuid.UUID, uuid.UUID], tuple[Decimal, Decimal]] = {
        (wid, pid): (Decimal(q), Decimal(v)) for wid, pid, q, v in cogs_rows
    }

    # Avg daily inventory value from analytics.fact_inventory_daily_snapshot
    snap_stmt = (
        select(
            FactInventoryDailySnapshot.warehouse_id,
            FactInventoryDailySnapshot.product_id,
            FactInventoryDailySnapshot.snapshot_date,
            func.coalesce(func.sum(FactInventoryDailySnapshot.inventory_value_vnd), 0),
        )
        .join(Product, Product.id == FactInventoryDailySnapshot.product_id)
        .where(FactInventoryDailySnapshot.snapshot_date >= start_dt)
        .group_by(
            FactInventoryDailySnapshot.warehouse_id,
            FactInventoryDailySnapshot.product_id,
            FactInventoryDailySnapshot.snapshot_date,
        )
    )
    if scoped_warehouse_ids is not None:
        snap_stmt = snap_stmt.where(FactInventoryDailySnapshot.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        snap_stmt = snap_stmt.where(FactInventoryDailySnapshot.warehouse_id == warehouse_id)
    if category_id:
        snap_stmt = snap_stmt.where(Product.category_id == category_id)
    snap_rows = (await session.execute(snap_stmt)).all()

    val_series: dict[tuple[uuid.UUID, uuid.UUID], list[Decimal]] = defaultdict(list)
    for wid, pid, _d, v in snap_rows:
        val_series[(wid, pid)].append(Decimal(v))

    whs = {w.id: w for w in (await session.execute(select(Warehouse))).scalars().all()}
    prods = {p.id: p for p in (await session.execute(select(Product))).scalars().all()}
    cats = {c.id: c for c in (await session.execute(select(ProductCategory))).scalars().all()}

    all_keys = set(val_series.keys()) | set(cogs_map.keys())
    sku_rows: list[dict[str, Any]] = []
    wh_agg: dict[uuid.UUID, list[Decimal]] = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    cat_agg: dict[uuid.UUID, list[Decimal]] = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    total_cogs = Decimal("0")
    total_avg_inv = Decimal("0")

    for wid, pid in all_keys:
        prod = prods.get(pid)
        wh = whs.get(wid)
        if not prod or not wh:
            continue
        disp_q, cogs_v = cogs_map.get((wid, pid), (Decimal("0"), Decimal("0")))
        vals = val_series.get((wid, pid), [])
        avg_v = (sum(vals, Decimal("0")) / Decimal(len(vals))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if vals else Decimal("0")
        t_ratio, dio = compute_turnover_and_dio(cogs_window_vnd=cogs_v, avg_inventory_value_vnd=avg_v, window_days=window_days)

        total_cogs += cogs_v
        total_avg_inv += avg_v
        wh_agg[wid][0] += cogs_v
        wh_agg[wid][1] += avg_v
        cat_agg[prod.category_id][0] += cogs_v
        cat_agg[prod.category_id][1] += avg_v

        sku_rows.append(
            {
                "warehouse_id": str(wid),
                "warehouse_code": wh.code,
                "product_id": str(pid),
                "sku": prod.sku,
                "product_name": prod.name,
                "category_name": cats[prod.category_id].name if prod.category_id in cats else "",
                "dispatched_qty": str(disp_q),
                "cogs_window_vnd": str(cogs_v.quantize(Decimal("0.01"))),
                "avg_inventory_value_vnd": str(avg_v),
                "turnover_annualized": float(t_ratio) if t_ratio is not None else None,
                "dio_days": float(dio) if dio is not None else None,
            }
        )

    sku_rows.sort(key=lambda r: (r["turnover_annualized"] is None, -(r["turnover_annualized"] or 0.0), r["sku"]))
    ov_turn, ov_dio = compute_turnover_and_dio(
        cogs_window_vnd=total_cogs, avg_inventory_value_vnd=total_avg_inv, window_days=window_days
    )

    by_warehouse = []
    for wid, (c_v, a_v) in wh_agg.items():
        tr, dd = compute_turnover_and_dio(cogs_window_vnd=c_v, avg_inventory_value_vnd=a_v, window_days=window_days)
        by_warehouse.append(
            {
                "warehouse_id": str(wid),
                "warehouse_code": whs[wid].code,
                "cogs_window_vnd": str(c_v.quantize(Decimal("0.01"))),
                "avg_inventory_value_vnd": str(a_v.quantize(Decimal("0.01"))),
                "turnover_annualized": float(tr) if tr is not None else None,
                "dio_days": float(dd) if dd is not None else None,
            }
        )

    by_category = []
    for cid, (c_v, a_v) in cat_agg.items():
        tr, dd = compute_turnover_and_dio(cogs_window_vnd=c_v, avg_inventory_value_vnd=a_v, window_days=window_days)
        by_category.append(
            {
                "category_id": str(cid),
                "category_name": cats[cid].name if cid in cats else str(cid),
                "cogs_window_vnd": str(c_v.quantize(Decimal("0.01"))),
                "avg_inventory_value_vnd": str(a_v.quantize(Decimal("0.01"))),
                "turnover_annualized": float(tr) if tr is not None else None,
                "dio_days": float(dd) if dd is not None else None,
            }
        )

    return {
        "window_days": window_days,
        "overall": {
            "cogs_window_vnd": str(total_cogs.quantize(Decimal("0.01"))),
            "avg_inventory_value_vnd": str(total_avg_inv.quantize(Decimal("0.01"))),
            "turnover_annualized": float(ov_turn) if ov_turn is not None else None,
            "dio_days": float(ov_dio) if ov_dio is not None else None,
        },
        "by_warehouse": by_warehouse,
        "by_category": by_category,
        "skus": sku_rows,
    }


# ==============================================================================
# 4. STOCKOUT RISK & OVERSTOCK RISK (ENH-A.3)
# ==============================================================================


async def _evaluate_warehouse_stock_health(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> list[dict[str, Any]]:
    await ensure_analytics_bootstrapped(session)
    today = date.today()
    wh_stmt = select(Warehouse).where(Warehouse.is_active.is_(True))
    if scoped_warehouse_ids is not None:
        wh_stmt = wh_stmt.where(Warehouse.id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        wh_stmt = wh_stmt.where(Warehouse.id == warehouse_id)
    warehouses = (await session.execute(wh_stmt)).scalars().all()
    wh_ids = [w.id for w in warehouses]
    wh_map = {w.id: w for w in warehouses}
    if not wh_ids:
        return []

    dos_setting = await session.get(SystemSetting, "overstock_dos_threshold")
    overstock_dos = float(dos_setting.value) if dos_setting is not None else 120.0

    products = (await session.execute(select(Product).where(Product.is_active.is_(True)))).scalars().all()
    prod_map = {p.id: p for p in products}

    # Policies
    pols = (
        (await session.execute(select(ProductWarehousePolicy).where(ProductWarehousePolicy.warehouse_id.in_(wh_ids))))
        .scalars()
        .all()
    )
    pol_map = {(p.warehouse_id, p.product_id): p for p in pols}

    # Latest forecasts per (wh, prod)
    fc_latest = await session.scalar(select(func.max(DemandForecast.forecast_date)))
    fc_map: dict[tuple[uuid.UUID, uuid.UUID], DemandForecast] = {}
    if fc_latest is not None:
        fcs = (
            (
                await session.execute(
                    select(DemandForecast).where(
                        DemandForecast.warehouse_id.in_(wh_ids), DemandForecast.forecast_date == fc_latest
                    )
                )
            )
            .scalars()
            .all()
        )
        fc_map = {(f.warehouse_id, f.product_id): f for f in fcs}

    # Live stocks + min batch expiry + bin counts
    stk_rows = (
        await session.execute(
            select(InventoryStock, Batch)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .where(InventoryStock.warehouse_id.in_(wh_ids), InventoryStock.qty_on_hand > 0)
        )
    ).all()
    oh_map: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = defaultdict(Decimal)
    avail_map: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = defaultdict(Decimal)
    min_exp_map: dict[tuple[uuid.UUID, uuid.UUID], int] = {}
    bins_used_map: dict[tuple[uuid.UUID, uuid.UUID], set[uuid.UUID]] = defaultdict(set)
    for stk, b in stk_rows:
        k = (stk.warehouse_id, stk.product_id)
        oh_map[k] += stk.qty_on_hand
        avail_map[k] += stk.qty_available
        bins_used_map[k].add(stk.bin_id)
        if b.expiry_date is not None:
            d_exp = (b.expiry_date - today).days
            if k not in min_exp_map or d_exp < min_exp_map[k]:
                min_exp_map[k] = d_exp

    total_bins_by_wh = dict(
        (
            await session.execute(
                select(WarehouseBin.warehouse_id, func.count()).where(WarehouseBin.warehouse_id.in_(wh_ids)).group_by(WarehouseBin.warehouse_id)
            )
        ).all()
    )

    # Clean in-flight inbound (CONFIRMED / RECEIVING unreceived delta ONLY — excludes QC_PENDING & PUTAWAY!)
    inb_rows = (
        await session.execute(
            select(
                InboundOrder.warehouse_id,
                InboundOrderItem.product_id,
                func.coalesce(func.sum(InboundOrderItem.expected_qty - InboundOrderItem.received_qty), 0),
            )
            .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
            .where(
                InboundOrder.warehouse_id.in_(wh_ids),
                InboundOrder.status.in_(("CONFIRMED", "RECEIVING")),
                InboundOrderItem.expected_qty > InboundOrderItem.received_qty,
            )
            .group_by(InboundOrder.warehouse_id, InboundOrderItem.product_id)
        )
    ).all()
    inflight_map = {(wid, pid): Decimal(q) for wid, pid, q in inb_rows}

    # Unallocated SO backorders
    bo_rows = (
        await session.execute(
            select(
                SalesOrder.warehouse_id,
                SalesOrderItem.product_id,
                func.coalesce(func.sum(SalesOrderItem.ordered_qty - SalesOrderItem.allocated_qty), 0),
            )
            .join(SalesOrder, SalesOrder.id == SalesOrderItem.sales_order_id)
            .where(
                SalesOrder.warehouse_id.in_(wh_ids),
                SalesOrder.status.in_(("CONFIRMED", "ALLOCATED")),
                SalesOrderItem.ordered_qty > SalesOrderItem.allocated_qty,
            )
            .group_by(SalesOrder.warehouse_id, SalesOrderItem.product_id)
        )
    ).all()
    bo_map = {(wid, pid): Decimal(q) for wid, pid, q in bo_rows}

    evaluated: list[dict[str, Any]] = []
    for wid in wh_ids:
        wh = wh_map[wid]
        t_bins = max(1, int(total_bins_by_wh.get(wid, 1)))
        for pid, prod in prod_map.items():
            k = (wid, pid)
            oh = oh_map.get(k, Decimal("0"))
            avail = avail_map.get(k, Decimal("0"))
            fc = fc_map.get(k)
            pol = pol_map.get(k)
            d_hat = float(fc.forecasted_daily_demand) if fc else 0.0
            sig_d = float(fc.demand_stddev) if fc else 0.0

            # Skip pairs with zero stock, zero demand, and zero backorders to keep risk list clean
            if oh <= 0 and d_hat <= 0 and bo_map.get(k, Decimal("0")) <= 0:
                continue

            health = compute_safety_stock_rop_and_risks(
                qty_on_hand=oh,
                qty_available=avail,
                open_po_in_flight=inflight_map.get(k, Decimal("0")),
                unallocated_so_backorders=bo_map.get(k, Decimal("0")),
                forecasted_daily_demand=d_hat,
                demand_stddev=sig_d,
                lead_time_days=pol.lead_time_days if pol else prod.lead_time_days,
                lead_time_stddev_days=float(pol.lead_time_stddev_days) if pol else 1.0,
                target_service_level=float(pol.target_service_level) if pol else 0.95,
                min_stock_level=pol.min_stock_level if pol else prod.min_stock_level,
                max_stock_level=pol.max_stock_level if pol else None,
                safety_stock_override=pol.safety_stock_override if pol else None,
                rop_override=pol.rop_override if pol else None,
                moq=pol.moq if pol else Decimal("1"),
                order_multiple=pol.order_multiple if pol else Decimal("1"),
                unit_cost=prod.standard_cost,
                overstock_dos_threshold=overstock_dos,
                min_batch_days_to_expiry=min_exp_map.get(k),
            )
            evaluated.append(
                {
                    "warehouse_id": str(wid),
                    "warehouse_code": wh.code,
                    "product_id": str(pid),
                    "sku": prod.sku,
                    "product_name": prod.name,
                    "abc_class": pol.abc_class if pol else prod.abc_class,
                    "xyz_class": pol.xyz_class if pol else prod.xyz_class,
                    "qty_on_hand": str(oh),
                    "qty_available": str(avail),
                    "open_in_flight_qty": str(inflight_map.get(k, Decimal("0"))),
                    "unallocated_backorder_qty": str(bo_map.get(k, Decimal("0"))),
                    "clean_net_position": str(health.clean_net_position),
                    "forecasted_daily_demand": round(d_hat, 3),
                    "forecast_method": fc.method if fc else "EWMA",
                    "safety_stock": str(health.effective_safety_stock),
                    "dynamic_rop": str(health.effective_rop),
                    "max_stock_level": str(pol.max_stock_level) if pol and pol.max_stock_level is not None else None,
                    "days_of_supply": health.days_of_supply,
                    "needs_reorder": health.needs_reorder,
                    "recommended_order_qty": str(health.recommended_order_qty),
                    "stockout_risk_score": health.stockout_risk_score,
                    "urgency": health.stockout_urgency,
                    "is_overstocked": health.is_overstocked,
                    "excess_qty": str(health.excess_qty),
                    "excess_value_vnd": str(health.excess_value_vnd),
                    "overstock_reasons": list(health.overstock_reasons),
                    "occupied_bins": len(bins_used_map.get(k, set())),
                    "bin_occupancy_share_pct": round((len(bins_used_map.get(k, set())) / t_bins) * 100.0, 2),
                }
            )
    return evaluated


async def get_stockout_risk_report(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    urgency: str | None = None,
    pagination: PaginationParams,
) -> tuple[list[dict[str, Any]], int]:
    rows = await _evaluate_warehouse_stock_health(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_warehouse_ids
    )
    if urgency:
        rows = [r for r in rows if r["urgency"] == urgency.upper()]
    rows.sort(key=lambda r: (-int(r["stockout_risk_score"]), float(r["days_of_supply"]), r["sku"]))
    total = len(rows)
    return rows[pagination.offset : pagination.offset + pagination.page_size], total


async def get_overstock_risk_report(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    pagination: PaginationParams,
) -> tuple[list[dict[str, Any]], int]:
    rows = await _evaluate_warehouse_stock_health(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_warehouse_ids
    )
    over = [r for r in rows if r["is_overstocked"]]
    over.sort(key=lambda r: (-Decimal(r["excess_value_vnd"]), -float(r["days_of_supply"]), r["sku"]))
    total = len(over)
    return over[pagination.offset : pagination.offset + pagination.page_size], total


# ==============================================================================
# 5. PER-WAREHOUSE POLICY CRUD & PERSISTED DEMAND FORECASTS
# ==============================================================================


async def get_warehouse_policy(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    actor: CurrentUser | None = None,
) -> dict[str, Any]:
    if actor is not None:
        enforce_warehouse_scope(actor, warehouse_id)
    wh = await session.get(Warehouse, warehouse_id)
    prod = await session.get(Product, product_id)
    if not wh or not prod:
        raise NotFoundException("Không tìm thấy kho hoặc sản phẩm.")
    pol = await session.scalar(
        select(ProductWarehousePolicy).where(
            ProductWarehousePolicy.warehouse_id == warehouse_id,
            ProductWarehousePolicy.product_id == product_id,
        )
    )
    if pol is None:
        return {
            "warehouse_id": str(warehouse_id),
            "warehouse_code": wh.code,
            "product_id": str(product_id),
            "sku": prod.sku,
            "product_name": prod.name,
            "abc_class": prod.abc_class,
            "xyz_class": prod.xyz_class,
            "abc_override_locked": prod.abc_override_locked,
            "target_service_level": "0.950",
            "lead_time_days": prod.lead_time_days,
            "lead_time_stddev_days": "1.00",
            "safety_stock_computed": str(prod.safety_stock),
            "safety_stock_override": None,
            "rop_computed": str(prod.reorder_point),
            "rop_override": None,
            "min_stock_level": str(prod.min_stock_level),
            "max_stock_level": None,
            "moq": "1.000",
            "order_multiple": "1.000",
        }
    return {
        "id": str(pol.id),
        "warehouse_id": str(pol.warehouse_id),
        "warehouse_code": wh.code,
        "product_id": str(pol.product_id),
        "sku": prod.sku,
        "product_name": prod.name,
        "abc_class": pol.abc_class,
        "xyz_class": pol.xyz_class,
        "abc_override_locked": pol.abc_override_locked,
        "target_service_level": str(pol.target_service_level),
        "lead_time_days": pol.lead_time_days,
        "lead_time_stddev_days": str(pol.lead_time_stddev_days),
        "safety_stock_computed": str(pol.safety_stock_computed),
        "safety_stock_override": str(pol.safety_stock_override) if pol.safety_stock_override is not None else None,
        "rop_computed": str(pol.rop_computed),
        "rop_override": str(pol.rop_override) if pol.rop_override is not None else None,
        "min_stock_level": str(pol.min_stock_level),
        "max_stock_level": str(pol.max_stock_level) if pol.max_stock_level is not None else None,
        "moq": str(pol.moq),
        "order_multiple": str(pol.order_multiple),
        "updated_at": pol.updated_at.isoformat(),
    }


async def upsert_warehouse_policy(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    data: dict[str, Any],
) -> dict[str, Any]:
    enforce_warehouse_scope(actor, warehouse_id)
    wh = await session.get(Warehouse, warehouse_id)
    prod = await session.get(Product, product_id)
    if not wh or not prod:
        raise NotFoundException("Không tìm thấy kho hoặc sản phẩm.")

    pol = await session.scalar(
        select(ProductWarehousePolicy)
        .where(
            ProductWarehousePolicy.warehouse_id == warehouse_id,
            ProductWarehousePolicy.product_id == product_id,
        )
        .with_for_update()
    )
    if pol is None:
        pol = ProductWarehousePolicy(
            warehouse_id=warehouse_id,
            product_id=product_id,
            abc_class=prod.abc_class,
            xyz_class=prod.xyz_class,
            lead_time_days=prod.lead_time_days,
            min_stock_level=prod.min_stock_level,
        )
        session.add(pol)
        await session.flush()

    updatable = (
        "abc_class",
        "xyz_class",
        "abc_override_locked",
        "target_service_level",
        "lead_time_days",
        "lead_time_stddev_days",
        "safety_stock_override",
        "rop_override",
        "min_stock_level",
        "max_stock_level",
        "moq",
        "order_multiple",
    )
    for field in updatable:
        if field in data:
            setattr(pol, field, data[field])

    append_audit_log(
        session,
        actor=actor,
        action="UPDATE_WAREHOUSE_POLICY",
        entity_type="product_warehouse_policies",
        entity_id=pol.id,
        new_values={k: str(v) if v is not None else None for k, v in data.items()},
    )
    await session.commit()
    return await get_warehouse_policy(session, warehouse_id=warehouse_id, product_id=product_id)


async def list_demand_forecasts(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    method: str | None = None,
    search: str | None = None,
    pagination: PaginationParams,
) -> tuple[list[dict[str, Any]], int]:
    await ensure_analytics_bootstrapped(session)
    latest_dt = await session.scalar(select(func.max(DemandForecast.forecast_date)))
    if latest_dt is None:
        return [], 0

    stmt = (
        select(DemandForecast, Product, Warehouse)
        .join(Product, Product.id == DemandForecast.product_id)
        .join(Warehouse, Warehouse.id == DemandForecast.warehouse_id)
        .where(DemandForecast.forecast_date == latest_dt)
    )
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(DemandForecast.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(DemandForecast.warehouse_id == warehouse_id)
    if method:
        stmt = stmt.where(DemandForecast.method == method)
    if search:
        pat = f"%{escape_like(search)}%"
        stmt = stmt.where(Product.sku.ilike(pat) | Product.name.ilike(pat))

    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (
        await session.execute(
            stmt.order_by(DemandForecast.forecast_total_qty.desc(), Product.sku.asc())
            .offset(pagination.offset)
            .limit(pagination.page_size)
        )
    ).all()

    items = [
        {
            "id": str(f.id),
            "warehouse_id": str(f.warehouse_id),
            "warehouse_code": w.code,
            "product_id": str(f.product_id),
            "sku": p.sku,
            "product_name": p.name,
            "forecast_date": f.forecast_date.isoformat(),
            "method": f.method,
            "window_days": f.window_days,
            "horizon_days": f.horizon_days,
            "forecasted_daily_demand": str(f.forecasted_daily_demand),
            "forecast_total_qty": str(f.forecast_total_qty),
            "demand_stddev": str(f.demand_stddev),
            "backtest_wape_pct": str(f.backtest_wape_pct) if f.backtest_wape_pct is not None else None,
            "backtest_bias_pct": str(f.backtest_bias_pct) if f.backtest_bias_pct is not None else None,
            "computed_at": f.computed_at.isoformat(),
        }
        for f, p, w in rows
    ]
    return items, total


async def run_demand_forecasts(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    window_days: int = 90,
    horizon_days: int = 30,
    forced_method: ForecastMethod | None = None,
) -> dict[str, Any]:
    """Run Holt/Croston/EWMA demand forecaster on historical dispatches and persist into demand_forecasts."""
    effective_scope = (
        scoped_warehouse_ids
        if scoped_warehouse_ids is not None
        else resolve_scoped_warehouse_ids(actor, warehouse_id)
    )
    today = date.today()
    start_ts = datetime.combine(today - timedelta(days=window_days - 1), datetime.min.time(), tzinfo=UTC)
    wh_stmt = select(Warehouse).where(Warehouse.is_active.is_(True))
    if effective_scope is not None:
        wh_stmt = wh_stmt.where(Warehouse.id.in_(effective_scope))
    elif warehouse_id:
        wh_stmt = wh_stmt.where(Warehouse.id == warehouse_id)
    warehouses = (await session.execute(wh_stmt)).scalars().all()
    products = (await session.execute(select(Product).where(Product.is_active.is_(True)))).scalars().all()

    out_stmt = (
        select(
            OutboundOrder.warehouse_id,
            OutboundOrderItem.product_id,
            func.date(OutboundOrder.dispatched_at),
            func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0),
        )
        .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
        .where(
            OutboundOrder.status == "DISPATCHED",
            OutboundOrder.dispatched_at.is_not(None),
            OutboundOrder.dispatched_at >= start_ts,
        )
        .group_by(OutboundOrder.warehouse_id, OutboundOrderItem.product_id, func.date(OutboundOrder.dispatched_at))
    )
    if effective_scope is not None:
        out_stmt = out_stmt.where(OutboundOrder.warehouse_id.in_(effective_scope))
    elif warehouse_id:
        out_stmt = out_stmt.where(OutboundOrder.warehouse_id == warehouse_id)
    out_rows = (await session.execute(out_stmt)).all()

    daily_map: dict[tuple[uuid.UUID, uuid.UUID], dict[date, float]] = defaultdict(dict)
    for wid, pid, dt_val, q in out_rows:
        if dt_val:
            daily_map[(wid, pid)][dt_val] = float(Decimal(q))

    now = datetime.now(UTC)
    records: list[dict[str, Any]] = []
    method_counts: dict[str, int] = defaultdict(int)
    for wh in warehouses:
        for prod in products:
            dm = daily_map.get((wh.id, prod.id), {})
            series = [dm.get(today - timedelta(days=window_days - 1 - i), 0.0) for i in range(window_days)]
            fc = forecast_demand_auto(series, horizon_days=horizon_days, forced_method=forced_method)
            method_counts[fc.method] += 1
            records.append(
                {
                    "warehouse_id": wh.id,
                    "product_id": prod.id,
                    "forecast_date": today,
                    "method": fc.method,
                    "window_days": window_days,
                    "horizon_days": horizon_days,
                    "forecasted_daily_demand": fc.forecasted_daily_demand,
                    "forecast_total_qty": fc.forecast_total_qty,
                    "demand_stddev": fc.demand_stddev,
                    "backtest_wape_pct": fc.backtest_wape_pct,
                    "backtest_bias_pct": fc.backtest_bias_pct,
                    "computed_at": now,
                }
            )

    if records:
        ins = pg_insert(DemandForecast).values(records)
        ins = ins.on_conflict_do_update(
            index_elements=["warehouse_id", "product_id", "forecast_date", "horizon_days"],
            set_={
                "method": ins.excluded.method,
                "window_days": ins.excluded.window_days,
                "forecasted_daily_demand": ins.excluded.forecasted_daily_demand,
                "forecast_total_qty": ins.excluded.forecast_total_qty,
                "demand_stddev": ins.excluded.demand_stddev,
                "backtest_wape_pct": ins.excluded.backtest_wape_pct,
                "backtest_bias_pct": ins.excluded.backtest_bias_pct,
                "computed_at": ins.excluded.computed_at,
            },
        )
        await session.execute(ins)

    append_audit_log(
        session,
        actor=actor,
        action="RUN_DEMAND_FORECAST",
        entity_type="demand_forecasts",
        entity_id=str(warehouse_id) if warehouse_id else "all",
        new_values={"records": len(records), "horizon_days": horizon_days, "methods": dict(method_counts)},
    )
    await session.commit()
    return {
        "forecast_date": today.isoformat(),
        "window_days": window_days,
        "horizon_days": horizon_days,
        "forecasts_computed": len(records),
        "methods_selected": dict(method_counts),
    }

