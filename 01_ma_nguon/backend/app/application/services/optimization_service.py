"""Intelligent Optimization application service delegating to pure-Python deterministic solvers."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api.dependencies.auth import CurrentUser, enforce_warehouse_scope
from app.application.services.audit_helper import append_audit_log
from app.domain.exceptions import BadRequestException, ConflictException, NotFoundException
from app.domain.solvers.optimization_solvers import (
    AllocationCandidate,
    EmptyBinCandidate,
    RackLoadSnapshot,
    RebalanceEmptyBin,
    RebalanceStockItem,
    SlottingItem,
    analyze_batch_recall,
    forecast_inventory_demand,
    optimize_picking_path,
    optimize_slotting,
    rebalance_rack_loads,
    recommend_fifo_fefo_allocation,
    recommend_replenishment,
)
from app.infrastructure.db.models import (
    Batch,
    InboundOrder,
    InboundOrderItem,
    InventoryStock,
    OptimizationRecommendation,
    OptimizationRun,
    OutboundOrder,
    OutboundOrderItem,
    PickTask,
    Product,
    SalesOrder,
    StockTransfer,
    StockTransferItem,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)


def optimize_pick_route(
    dock_x: float, dock_z: float, stops: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], float, float]:
    """Backwards-compatible wrapper around optimize_picking_path."""
    res = optimize_picking_path(dock_x=dock_x, dock_z=dock_z, stops=stops)
    return res["ordered_stops"], res["naive_distance_m"], res["optimized_distance_m"]


async def recommend_allocation_for_product(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    requested_qty: Decimal,
    strategy: Literal["FEFO", "FIFO"] = "FEFO",
) -> dict[str, Any]:
    """Algorithm 1 (Advisory): Recommend exact FEFO/FIFO picks without mutating stock."""
    rows = (
        await session.execute(
            select(InventoryStock, Batch, WarehouseBin)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
            .where(
                InventoryStock.warehouse_id == warehouse_id,
                InventoryStock.product_id == product_id,
                InventoryStock.qty_on_hand > 0,
            )
        )
    ).all()

    candidates = [
        AllocationCandidate(
            bin_id=str(bn.id),
            bin_code=bn.code,
            batch_id=str(b.id),
            batch_code=b.batch_code,
            batch_status=b.status,
            expiry_date=b.expiry_date,
            received_at=b.received_at,
            qty_available=s.qty_available,
        )
        for s, b, bn in rows
    ]
    return recommend_fifo_fefo_allocation(
        requested_qty=requested_qty,
        strategy=strategy,
        candidates=candidates,
        as_of=date.today(),
    )


async def get_demand_forecast_and_replenishment(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    window_days: int = 90,
    horizon_days: int = 14,
) -> dict[str, Any]:
    """Algorithms 4 & 5 (Advisory): Demand Forecasting (EWMA) + Replenishment Recommendation."""
    prods = (
        await session.execute(
            select(Product).where(Product.is_active.is_(True)).order_by(Product.abc_class.asc(), Product.sku.asc())
        )
    ).scalars().all()

    stk_stmt = select(
        InventoryStock.product_id,
        func.coalesce(
            func.sum(InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined),
            0,
        ),
    )
    if scoped_warehouse_ids is not None:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id == warehouse_id)
    avail_map = dict((await session.execute(stk_stmt.group_by(InventoryStock.product_id))).all())

    # M0 Fix: Only count CONFIRMED/RECEIVING inbound orders not yet received into inventory_stocks
    # (QC_PENDING and PUTAWAY stock already resides in InventoryStock; including them double-counted stock).
    inb_stmt = (
        select(
            InboundOrderItem.product_id,
            func.coalesce(func.sum(InboundOrderItem.expected_qty - InboundOrderItem.received_qty), 0),
        )
        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
        .where(
            InboundOrder.status.in_(("CONFIRMED", "RECEIVING")),
            InboundOrderItem.expected_qty > InboundOrderItem.received_qty,
        )
    )
    if scoped_warehouse_ids is not None:
        inb_stmt = inb_stmt.where(InboundOrder.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        inb_stmt = inb_stmt.where(InboundOrder.warehouse_id == warehouse_id)
    in_flight_map = dict((await session.execute(inb_stmt.group_by(InboundOrderItem.product_id))).all())

    # Real historical outbound dispatch demand over window_days
    today = date.today()
    start_dt = datetime.combine(today - timedelta(days=window_days - 1), datetime.min.time(), tzinfo=UTC)
    out_stmt = (
        select(
            OutboundOrderItem.product_id,
            func.date(OutboundOrder.dispatched_at),
            func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0),
        )
        .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
        .where(
            OutboundOrder.status == "DISPATCHED",
            OutboundOrder.dispatched_at.is_not(None),
            OutboundOrder.dispatched_at >= start_dt,
        )
    )
    if scoped_warehouse_ids is not None:
        out_stmt = out_stmt.where(OutboundOrder.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        out_stmt = out_stmt.where(OutboundOrder.warehouse_id == warehouse_id)
    out_rows = (
        await session.execute(
            out_stmt.group_by(OutboundOrderItem.product_id, func.date(OutboundOrder.dispatched_at))
        )
    ).all()

    daily_by_prod: dict[uuid.UUID, dict[date, float]] = {}
    for pid, d_val, qty_val in out_rows:
        daily_by_prod.setdefault(pid, {})[d_val] = float(qty_val)

    items_out: list[dict[str, Any]] = []
    critical_count = 0
    reorder_count = 0

    for p in prods:
        day_map = daily_by_prod.get(p.id, {})
        series = [day_map.get(today - timedelta(days=offset), 0.0) for offset in range(window_days - 1, -1, -1)]
        fc = forecast_inventory_demand(daily_demand_series=series, horizon_days=horizon_days)
        rep = recommend_replenishment(
            sku=p.sku,
            product_name=p.name,
            available_qty=Decimal(avail_map.get(p.id, 0)),
            in_flight_inbound_qty=Decimal(in_flight_map.get(p.id, 0)),
            lead_time_days=p.lead_time_days,
            safety_stock=p.safety_stock,
            min_stock_level=max(p.min_stock_level, p.reorder_point),
            forecasted_daily_demand=fc["blended_daily_demand"],
            review_period_days=horizon_days,
        )
        if rep["urgency"] == "CRITICAL":
            critical_count += 1
        if rep["needs_reorder"]:
            reorder_count += 1
        items_out.append({**rep, "forecast": fc})

    return {
        "window_days": window_days,
        "horizon_days": horizon_days,
        "total_skus_analyzed": len(items_out),
        "critical_risk_count": critical_count,
        "skus_needing_reorder": reorder_count,
        "items": items_out,
    }


async def get_batch_recall_analysis(session: AsyncSession, *, batch_code: str) -> dict[str, Any]:
    """Algorithm 6 (Advisory): Deterministic Batch Recall Impact & Financial Exposure Analysis."""
    batch = await session.scalar(
        select(Batch).where(Batch.batch_code == batch_code).options(joinedload(Batch.product))
    )
    if not batch:
        raise NotFoundException(f"Không tìm thấy lô hàng {batch_code}.")

    wh_oh, wh_qr = (
        await session.execute(
            select(
                func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
                func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
            ).where(InventoryStock.batch_id == batch.id)
        )
    ).one()

    # M0 Fix: Query PickTask as authoritative multi-batch outbound dispatch link (+ fallback for seeded legacy rows)
    pick_out_rows = (
        await session.execute(
            select(
                OutboundOrder.id,
                OutboundOrder.order_code,
                SalesOrder.order_code,
                SalesOrder.customer_name,
                func.coalesce(func.sum(PickTask.qty_picked), 0),
            )
            .select_from(PickTask)
            .join(OutboundOrder, OutboundOrder.id == PickTask.outbound_order_id)
            .outerjoin(SalesOrder, SalesOrder.id == OutboundOrder.sales_order_id)
            .where(PickTask.batch_id == batch.id, OutboundOrder.status == "DISPATCHED", PickTask.qty_picked > 0)
            .group_by(OutboundOrder.id, OutboundOrder.order_code, SalesOrder.order_code, SalesOrder.customer_name)
        )
    ).all()
    seen_oo_ids = {r[0] for r in pick_out_rows}
    dispatched_orders: list[dict[str, Any]] = [
        {
            "outbound_code": oo_code,
            "sales_order_code": so_code,
            "customer_name": cust_name or "Nội bộ",
            "qty": str(Decimal(qty_sum)),
        }
        for _oo_id, oo_code, so_code, cust_name, qty_sum in pick_out_rows
    ]

    out_rows = (
        await session.execute(
            select(OutboundOrder, OutboundOrderItem, SalesOrder)
            .join(OutboundOrderItem, OutboundOrderItem.outbound_order_id == OutboundOrder.id)
            .outerjoin(SalesOrder, SalesOrder.id == OutboundOrder.sales_order_id)
            .where(OutboundOrderItem.batch_id == batch.id, OutboundOrder.status == "DISPATCHED")
        )
    ).all()
    for oo, oi, so in out_rows:
        if oo.id not in seen_oo_ids:
            seen_oo_ids.add(oo.id)
            dispatched_orders.append(
                {
                    "outbound_code": oo.order_code,
                    "sales_order_code": so.order_code if so else None,
                    "customer_name": so.customer_name if so else "Nội bộ",
                    "qty": str(oi.picked_qty),
                }
            )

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
    active_transfers = [
        {"transfer_code": t.transfer_code, "status": t.status, "qty": str(ti.quantity)}
        for t, ti in trf_rows
    ]

    return analyze_batch_recall(
        batch_code=batch.batch_code,
        sku=batch.product.sku,
        unit_cost=batch.unit_cost,
        initial_qty=batch.initial_qty,
        in_warehouse_on_hand=Decimal(wh_oh),
        in_warehouse_quarantined=Decimal(wh_qr),
        dispatched_orders=dispatched_orders,
        active_transfers=active_transfers,
    )


async def run_optimization(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    warehouse_id: uuid.UUID,
    algorithm_type: str,
    input_params: dict[str, Any],
) -> dict[str, Any]:
    """Run and persist a read-only optimization simulation run (MOD-14, BR-19)."""
    enforce_warehouse_scope(actor, warehouse_id)
    wh = await session.get(Warehouse, warehouse_id)
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")

    run_code = f"OPT-{algorithm_type[:4]}-{uuid.uuid4().hex[:6].upper()}"
    run = OptimizationRun(
        run_code=run_code,
        warehouse_id=warehouse_id,
        algorithm_type=algorithm_type,
        status="RUNNING",
        input_params=input_params,
        summary_metrics={},
        triggered_by=actor.id,
    )
    session.add(run)
    await session.flush()

    recs: list[OptimizationRecommendation] = []
    metrics: dict[str, Any] = {}

    if algorithm_type == "SLOTTING":
        freq_map = dict(
            (
                await session.execute(
                    select(OutboundOrderItem.product_id, func.count(OutboundOrderItem.id))
                    .group_by(OutboundOrderItem.product_id)
                )
            ).all()
        )
        rows = (
            await session.execute(
                select(InventoryStock, Product, WarehouseBin, WarehouseLevel)
                .join(Product, Product.id == InventoryStock.product_id)
                .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .where(
                    InventoryStock.warehouse_id == warehouse_id,
                    (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) > 0,
                )
            )
        ).all()

        empty_rows = (
            await session.execute(
                select(WarehouseBin, WarehouseLevel, WarehouseZone)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
                .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
                .where(
                    WarehouseBin.warehouse_id == warehouse_id,
                    WarehouseBin.status == "ACTIVE",
                    ~WarehouseBin.id.in_(select(InventoryStock.bin_id).where(InventoryStock.qty_on_hand > 0)),
                )
                .order_by(WarehouseBin.code.asc())
            )
        ).all()

        slot_items = [
            SlottingItem(
                product_id=str(p.id),
                sku=p.sku,
                abc_class=p.abc_class,
                storage_type=p.storage_type,
                unit_weight_kg=p.unit_weight_kg,
                unit_volume_m3=p.unit_volume_m3,
                outbound_frequency=int(freq_map.get(p.id, 0)),
                batch_id=str(s.batch_id),
                from_bin_id=str(bn.id),
                from_bin_code=bn.code,
                from_pos_x=float(bn.pos_x),
                from_pos_z=float(bn.pos_z),
                from_is_ergonomic=lvl.is_ergonomic_zone,
                qty_available=s.qty_available,
            )
            for s, p, bn, lvl in rows
        ]
        empty_cands = [
            EmptyBinCandidate(
                bin_id=str(eb.id),
                bin_code=eb.code,
                zone_type=ez.zone_type,
                pos_x=float(eb.pos_x),
                pos_z=float(eb.pos_z),
                is_ergonomic=el.is_ergonomic_zone,
                max_weight_kg=eb.max_weight_kg,
                max_volume_m3=eb.max_volume_m3,
            )
            for eb, el, ez in empty_rows
        ]
        result = optimize_slotting(
            dock_x=float(wh.outbound_dock_x),
            dock_z=float(wh.outbound_dock_z),
            items=slot_items,
            empty_bins=empty_cands,
            max_moves=int(input_params.get("max_moves", 8)),
        )
        for mv in result["moves"]:
            recs.append(
                OptimizationRecommendation(
                    run_id=run.id,
                    recommendation_type="SLOTTING_MOVE",
                    product_id=uuid.UUID(mv["product_id"]),
                    batch_id=uuid.UUID(mv["batch_id"]),
                    from_bin_id=uuid.UUID(mv["from_bin_id"]),
                    to_bin_id=uuid.UUID(mv["to_bin_id"]),
                    quantity=Decimal(mv["quantity"]),
                    score_delta=Decimal(str(mv["score_delta"])),
                    rationale=mv["rationale"],
                    payload={"distance_saved_m": mv["distance_saved_m"]},
                )
            )
        metrics = {
            "moves_recommended": result["moves_recommended"],
            "total_distance_saved_m": result["total_distance_saved_m"],
        }

    elif algorithm_type == "FEFO_ROUTING":
        today = date.today()
        fefo_rows = (
            await session.execute(
                select(InventoryStock, Batch, WarehouseBin)
                .join(Batch, Batch.id == InventoryStock.batch_id)
                .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
                .where(
                    InventoryStock.warehouse_id == warehouse_id,
                    Batch.status == "RELEASED",
                    (Batch.expiry_date.is_(None)) | (Batch.expiry_date > today),
                    (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) > 0,
                )
                .order_by(Batch.expiry_date.asc().nulls_last(), WarehouseBin.code.asc())
                .limit(10)
            )
        ).all()
        stops = [
            {
                "bin_id": str(bn.id),
                "bin_code": bn.code,
                "batch_id": str(b.id),
                "product_id": str(s.product_id),
                "pos_x": float(bn.pos_x),
                "pos_z": float(bn.pos_z),
            }
            for s, b, bn in fefo_rows
        ]
        res = optimize_picking_path(
            dock_x=float(wh.outbound_dock_x),
            dock_z=float(wh.outbound_dock_z),
            stops=stops,
        )
        for idx, stp in enumerate(res["ordered_stops"], start=1):
            recs.append(
                OptimizationRecommendation(
                    run_id=run.id,
                    recommendation_type="PICK_STEP",
                    product_id=uuid.UUID(stp["product_id"]),
                    batch_id=uuid.UUID(stp["batch_id"]),
                    from_bin_id=uuid.UUID(stp["bin_id"]),
                    score_delta=Decimal(str(idx)),
                    rationale=f"Bước {idx}: lấy hàng tại {stp['bin_code']}.",
                    payload={"sequence_order": idx, "bin_code": stp["bin_code"]},
                )
            )
        metrics = {
            "stops_count": res["stops_count"],
            "naive_distance_m": res["naive_distance_m"],
            "optimized_distance_m": res["optimized_distance_m"],
            "distance_saved_pct": res["distance_saved_pct"],
        }

    elif algorithm_type == "SPACE_REBALANCE":
        rack_loads = (
            await session.execute(
                select(
                    WarehouseRack.id,
                    WarehouseRack.code,
                    WarehouseZone.zone_type,
                    WarehouseRack.max_load_kg,
                    func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_weight_kg), 0),
                )
                .select_from(WarehouseRack)
                .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
                .outerjoin(WarehouseLevel, WarehouseLevel.rack_id == WarehouseRack.id)
                .outerjoin(WarehouseBin, WarehouseBin.level_id == WarehouseLevel.id)
                .outerjoin(InventoryStock, InventoryStock.bin_id == WarehouseBin.id)
                .outerjoin(Product, Product.id == InventoryStock.product_id)
                .where(WarehouseZone.warehouse_id == warehouse_id)
                .group_by(WarehouseRack.id, WarehouseRack.code, WarehouseZone.zone_type, WarehouseRack.max_load_kg)
            )
        ).all()
        rack_snaps = [
            RackLoadSnapshot(
                rack_id=str(rid),
                rack_code=rc,
                zone_type=zt,
                current_load_kg=Decimal(load),
                max_load_kg=Decimal(max_l),
            )
            for rid, rc, zt, max_l, load in rack_loads
        ]
        movable_rows = (
            await session.execute(
                select(InventoryStock, Product, WarehouseBin, WarehouseLevel)
                .join(Product, Product.id == InventoryStock.product_id)
                .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .where(
                    InventoryStock.warehouse_id == warehouse_id,
                    (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) > 0,
                )
            )
        ).all()
        rebal_stocks = [
            RebalanceStockItem(
                product_id=str(p.id),
                sku=p.sku,
                storage_type=p.storage_type,
                unit_weight_kg=p.unit_weight_kg,
                unit_volume_m3=p.unit_volume_m3,
                batch_id=str(s.batch_id),
                from_bin_id=str(bn.id),
                from_bin_code=bn.code,
                from_rack_id=str(lvl.rack_id),
                from_pos=(float(bn.pos_x), float(bn.pos_y), float(bn.pos_z)),
                qty_available=s.qty_available,
            )
            for s, p, bn, lvl in movable_rows
        ]
        empty_reb_rows = (
            await session.execute(
                select(WarehouseBin, WarehouseLevel, WarehouseRack, WarehouseZone)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
                .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
                .where(
                    WarehouseBin.warehouse_id == warehouse_id,
                    WarehouseBin.status == "ACTIVE",
                    ~WarehouseBin.id.in_(select(InventoryStock.bin_id).where(InventoryStock.qty_on_hand > 0)),
                )
                .order_by(WarehouseBin.code.asc())
            )
        ).all()
        rebal_empties = [
            RebalanceEmptyBin(
                bin_id=str(eb.id),
                bin_code=eb.code,
                rack_id=str(rk.id),
                rack_code=rk.code,
                zone_type=ez.zone_type,
                pos=(float(eb.pos_x), float(eb.pos_y), float(eb.pos_z)),
                max_weight_kg=eb.max_weight_kg,
                max_volume_m3=eb.max_volume_m3,
            )
            for eb, _el, rk, ez in empty_reb_rows
        ]
        reb_res = rebalance_rack_loads(
            racks=rack_snaps,
            stocks=rebal_stocks,
            empty_bins=rebal_empties,
            max_moves=int(input_params.get("max_moves", 8)),
        )
        for mv in reb_res["moves"]:
            recs.append(
                OptimizationRecommendation(
                    run_id=run.id,
                    recommendation_type="REBALANCE_MOVE",
                    product_id=uuid.UUID(mv["product_id"]),
                    batch_id=uuid.UUID(mv["batch_id"]),
                    from_bin_id=uuid.UUID(mv["from_bin_id"]),
                    to_bin_id=uuid.UUID(mv["to_bin_id"]),
                    quantity=Decimal(mv["quantity"]),
                    score_delta=Decimal(str(mv["score_delta"])),
                    rationale=mv["rationale"],
                    payload={
                        "weight_moved_kg": mv["weight_moved_kg"],
                        "from_rack_code": mv["from_rack_code"],
                        "to_rack_code": mv["to_rack_code"],
                    },
                )
            )
        metrics = {
            "racks_analyzed": reb_res["racks_analyzed"],
            "rack_load_stddev_before": reb_res["rack_load_stddev_before"],
            "rack_load_stddev_after": reb_res["rack_load_stddev_after"],
            "max_rack_load_pct": reb_res["max_rack_load_pct_before"],
            "max_rack_load_pct_after": reb_res["max_rack_load_pct_after"],
            "moves_recommended": reb_res["moves_recommended"],
        }

    else:  # ANOMALY_RISK
        fc_rep = await get_demand_forecast_and_replenishment(
            session,
            warehouse_id=warehouse_id,
            window_days=int(input_params.get("window_days", 90)),
            horizon_days=int(input_params.get("horizon_days", 14)),
        )
        for item in fc_rep["items"]:
            if item["needs_reorder"]:
                recs.append(
                    OptimizationRecommendation(
                        run_id=run.id,
                        recommendation_type="RISK_ALERT",
                        score_delta=Decimal(str(item["days_of_supply"])),
                        rationale=(
                            f"SKU {item['sku']} ({item['urgency']}): khả dụng {item['available_qty']}, "
                            f"đề xuất nhập {item['recommended_order_qty']}."
                        ),
                        payload=item,
                    )
                )
        metrics = {
            "total_skus_analyzed": fc_rep["total_skus_analyzed"],
            "critical_risk_count": fc_rep["critical_risk_count"],
            "skus_needing_reorder": fc_rep["skus_needing_reorder"],
        }

    for r in recs:
        session.add(r)

    run.status = "COMPLETED"
    run.summary_metrics = metrics
    run.completed_at = datetime.now(UTC)
    append_audit_log(
        session,
        actor=actor,
        action="OPTIMIZATION_RUN",
        entity_type="optimization_runs",
        entity_id=run.id,
        new_values={"run_code": run_code, "algorithm_type": algorithm_type, "metrics": metrics},
    )
    await session.commit()
    return {
        "id": str(run.id),
        "run_code": run.run_code,
        "algorithm_type": run.algorithm_type,
        "status": run.status,
        "summary_metrics": run.summary_metrics,
        "recommendations_count": len(recs),
    }


async def apply_optimization_run(
    session: AsyncSession, *, actor: CurrentUser, run_id: uuid.UUID
) -> dict[str, Any]:
    """BR-19 Safe Apply: Convert move recommendations into a DRAFT REBALANCE StockTransfer (idempotent guard)."""
    run = await session.scalar(
        select(OptimizationRun)
        .where(OptimizationRun.id == run_id)
        .options(joinedload(OptimizationRun.recommendations))
        .with_for_update(of=OptimizationRun)
        .execution_options(populate_existing=True)
    )
    if not run:
        raise NotFoundException("Không tìm thấy lượt chạy tối ưu.")
    enforce_warehouse_scope(actor, run.warehouse_id)
    if run.status == "APPLIED":
        raise ConflictException("Lượt chạy tối ưu này đã được áp dụng trước đó.", code="OPTIMIZATION_ALREADY_APPLIED")
    if run.status != "COMPLETED":
        raise BadRequestException(f"Chỉ áp dụng được lượt tối ưu ở trạng thái COMPLETED (hiện tại: {run.status}).")
    move_recs = [
        r
        for r in run.recommendations
        if r.recommendation_type in ("SLOTTING_MOVE", "REBALANCE_MOVE")
        and r.from_bin_id
        and r.to_bin_id
        and r.batch_id
        and r.product_id
        and r.quantity
    ]
    if not move_recs:
        raise BadRequestException("Lượt chạy này không có đề xuất di chuyển nào để áp dụng.")

    tcode = f"TRF-OPT-{uuid.uuid4().hex[:6].upper()}"
    trf = StockTransfer(
        transfer_code=tcode,
        source_warehouse_id=run.warehouse_id,
        dest_warehouse_id=run.warehouse_id,
        transfer_type="REBALANCE",
        status="DRAFT",
        reason=f"Tự động tạo từ lượt tối ưu {run.run_code} (BR-19)",
        requested_by=actor.id,
    )
    session.add(trf)
    await session.flush()

    for r in move_recs:
        session.add(
            StockTransferItem(
                transfer_id=trf.id,
                product_id=r.product_id,
                batch_id=r.batch_id,
                from_bin_id=r.from_bin_id,
                to_bin_id=r.to_bin_id,
                quantity=r.quantity,
            )
        )
        r.approval_status = "APPLIED"
        r.applied_transfer_id = trf.id

    run.status = "APPLIED"
    append_audit_log(
        session,
        actor=actor,
        action="OPTIMIZATION_APPLY",
        entity_type="optimization_runs",
        entity_id=run.id,
        old_values={"status": "COMPLETED"},
        new_values={"status": "APPLIED", "transfer_code": tcode, "moves_count": len(move_recs)},
    )
    await session.commit()
    return {
        "run_id": str(run.id),
        "status": run.status,
        "created_transfer_id": str(trf.id),
        "transfer_code": tcode,
    }
