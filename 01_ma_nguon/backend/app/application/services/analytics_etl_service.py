"""Milestone M2 Incremental ELT Pipeline, Historical Backfill, Auto-Expiry & 8-Check Data Quality Suite.

Executes inside existing PostgreSQL 16 cluster (`analytics.*` schema) with:
- Monotonic sequence_no watermarking for append-only `batch_events`
- 5-minute safety overlap window for mutable operational tables
- Idempotent PostgreSQL `INSERT ... ON CONFLICT DO UPDATE` upserts
- PostgreSQL session advisory locks (`pg_try_advisory_lock`) + `public.job_runs` audit tracking
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import Integer, String, cast, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.application.services.batch_inventory_service import lock_stocks_canonical, upsert_active_alert
from app.domain.solvers.inventory_intelligence_solvers import (
    AbcXyzInput,
    AgingBatchInput,
    classify_abc_xyz,
    compute_aging_and_dead_stock,
    compute_safety_stock_rop_and_risks,
    compute_turnover_and_dio,
    forecast_demand_auto,
)
from app.infrastructure.db.models import (
    Alert,
    Batch,
    BatchEvent,
    BatchRecall,
    CycleCountSession,
    DataQualityResult,
    DemandForecast,
    EtlWatermark,
    FactBatchLifecycle,
    FactDailyWarehouseKpi,
    FactInventoryDailySnapshot,
    FactInventoryMovement,
    FactOrderFulfillment,
    FactReceivingQc,
    InboundOrder,
    InboundOrderItem,
    InventoryAdjustment,
    InventoryStock,
    JobRun,
    MartAbcXyzClassification,
    MartAgingDeadStock,
    OutboundOrder,
    OutboundOrderItem,
    PickTask,
    Product,
    ProductWarehousePolicy,
    QualityInspection,
    SalesOrder,
    SalesOrderItem,
    StockTransfer,
    Warehouse,
    WarehouseBin,
)

logger = logging.getLogger("wms.analytics.etl")

# Dedicated PostgreSQL advisory lock keys per background job (non-overlapping with migrate_controlled)
LOCK_KEYS: dict[str, int] = {
    "elt_incremental_facts": 84290101,
    "elt_nightly_snapshot_and_marts": 84290201,
    "auto_expire_batches": 84290301,
    "data_quality_checks": 84290401,
    "backfill_historical_analytics": 84290501,
}


# ==============================================================================
# TRACKED ADVISORY-LOCKED JOB EXECUTION
# ==============================================================================


async def execute_tracked_job(
    session: AsyncSession,
    *,
    job_name: str,
    worker_id: str,
    runner: Callable[[AsyncSession], Awaitable[dict[str, Any]]],
    use_advisory_lock: bool = True,
) -> dict[str, Any]:
    """Acquire PG advisory lock, execute job, and record durable outcome in public.job_runs."""
    lock_key = LOCK_KEYS.get(job_name, abs(hash(job_name)) % 2_000_000_000)
    acquired = True
    if use_advisory_lock:
        acquired = bool(await session.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_key}))
        if not acquired:
            run = JobRun(
                job_name=job_name,
                worker_id=worker_id,
                status="SKIPPED_LOCKED",
                finished_at=datetime.now(UTC),
                duration_ms=0,
                records_processed=0,
                metrics_json={"lock_key": lock_key},
            )
            session.add(run)
            await session.commit()
            return {"job_id": str(run.id), "job_name": job_name, "status": "SKIPPED_LOCKED"}

    t0 = time.perf_counter()
    run = JobRun(job_name=job_name, worker_id=worker_id, status="RUNNING")
    session.add(run)
    await session.flush()

    try:
        metrics = await runner(session)
        elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
        run.status = "SUCCESS"
        run.finished_at = datetime.now(UTC)
        run.duration_ms = elapsed_ms
        run.records_processed = int(metrics.get("records_processed", 0))
        run.metrics_json = metrics
        await session.commit()
        return {
            "job_id": str(run.id),
            "job_name": job_name,
            "status": "SUCCESS",
            "duration_ms": elapsed_ms,
            "records_processed": run.records_processed,
            "metrics": metrics,
        }
    except Exception as exc:
        logger.exception("Background job %s failed", job_name)
        await session.rollback()
        elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
        failed = JobRun(
            job_name=job_name,
            worker_id=worker_id,
            status="FAILED",
            started_at=run.started_at,
            finished_at=datetime.now(UTC),
            duration_ms=elapsed_ms,
            records_processed=0,
            error_message=str(exc)[:1000],
        )
        session.add(failed)
        await session.commit()
        raise
    finally:
        if use_advisory_lock and acquired:
            try:
                await session.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": lock_key})
            except Exception:
                logger.warning("Failed releasing advisory lock %s for %s", lock_key, job_name)


# ==============================================================================
# WATERMARK HELPER
# ==============================================================================


async def _get_or_init_watermark(session: AsyncSession, pipeline_name: str) -> EtlWatermark:
    wm = await session.get(EtlWatermark, pipeline_name)
    if wm is None:
        wm = EtlWatermark(pipeline_name=pipeline_name, last_sequence_no=0, status="IDLE")
        session.add(wm)
        await session.flush()
    return wm


# ==============================================================================
# 1. INCREMENTAL PHYSICAL MOVEMENTS FACT (analytics.fact_inventory_movements)
# ==============================================================================


async def run_incremental_movements_etl(session: AsyncSession, *, batch_limit: int = 10000) -> dict[str, Any]:
    """Normalize append-only batch_events into summable physical stock movements."""
    wm = await _get_or_init_watermark(session, "fact_inventory_movements")
    events = (
        (
            await session.execute(
                select(BatchEvent)
                .where(BatchEvent.sequence_no > wm.last_sequence_no)
                .options(joinedload(BatchEvent.batch))
                .order_by(BatchEvent.sequence_no.asc())
                .limit(batch_limit)
            )
        )
        .scalars()
        .all()
    )
    if not events:
        wm.last_updated_at = datetime.now(UTC)
        wm.status = "SUCCESS"
        wm.updated_at = datetime.now(UTC)
        await session.flush()
        return {"events_scanned": 0, "rows_upserted": 0, "last_sequence_no": wm.last_sequence_no}

    # Resolve warehouse_id for all referenced bins in one query
    bin_ids = {ev.from_bin_id for ev in events if ev.from_bin_id} | {ev.to_bin_id for ev in events if ev.to_bin_id}
    bin_wh_map: dict[uuid.UUID, uuid.UUID] = {}
    if bin_ids:
        rows = (await session.execute(select(WarehouseBin.id, WarehouseBin.warehouse_id).where(WarehouseBin.id.in_(bin_ids)))).all()
        bin_wh_map = {bid: wid for bid, wid in rows}

    # Fallback warehouse_id by batch from inventory_stocks if an event has neither bin
    fallback_wh = await session.scalar(select(Warehouse.id).order_by(Warehouse.code.asc()).limit(1))

    upserts: list[dict[str, Any]] = []
    max_seq = wm.last_sequence_no

    def _add_leg(
        ev_obj: BatchEvent,
        b_obj: Batch,
        leg: int,
        mtype: str,
        bin_id: uuid.UUID | None,
        signed_q: Decimal,
    ) -> None:
        wh_id = (bin_wh_map.get(bin_id) if bin_id else None) or fallback_wh
        if wh_id is None:
            return
        u_cost = b_obj.unit_cost or Decimal("0")
        val_delta = (signed_q * u_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        upserts.append(
            {
                "source_event_seq": ev_obj.sequence_no,
                "leg_no": leg,
                "movement_date": ev_obj.occurred_at.date(),
                "occurred_at": ev_obj.occurred_at,
                "warehouse_id": wh_id,
                "bin_id": bin_id,
                "product_id": b_obj.product_id,
                "batch_id": b_obj.id,
                "movement_type": mtype,
                "signed_physical_qty": signed_q.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
                "unit_cost": u_cost,
                "value_delta_vnd": val_delta,
                "reference_type": ev_obj.reference_type,
                "reference_id": ev_obj.reference_id,
                "actor_id": ev_obj.actor_id,
            }
        )

    for ev in events:
        if ev.sequence_no > max_seq:
            max_seq = ev.sequence_no
        batch = ev.batch
        if batch is None:
            continue
        qty_abs = abs(ev.quantity_delta)

        et = ev.event_type
        if et == "RECEIVED" and qty_abs > 0:
            _add_leg(ev, batch, 1, "INBOUND_RECEIPT", ev.to_bin_id or ev.from_bin_id, qty_abs)
        elif et == "PUTAWAY" and qty_abs > 0:
            if ev.from_bin_id and ev.to_bin_id and ev.from_bin_id != ev.to_bin_id:
                _add_leg(ev, batch, 1, "BIN_MOVE_OUT", ev.from_bin_id, -qty_abs)
                _add_leg(ev, batch, 2, "BIN_MOVE_IN", ev.to_bin_id, qty_abs)
        elif et == "DISPATCHED" and qty_abs > 0:
            _add_leg(ev, batch, 1, "OUTBOUND_DISPATCH", ev.from_bin_id or ev.to_bin_id, -qty_abs)
        elif et == "TRANSFER_OUT" and qty_abs > 0:
            _add_leg(ev, batch, 1, "TRANSFER_OUT", ev.from_bin_id, -qty_abs)
        elif et == "TRANSFER_IN" and qty_abs > 0:
            _add_leg(ev, batch, 1, "TRANSFER_IN", ev.to_bin_id, qty_abs)
        elif et == "ADJUSTED" and ev.quantity_delta != 0:
            # Avoid double-counting transit loss already captured as TRANSFER_OUT - TRANSFER_IN
            meta = ev.event_metadata or {}
            if meta.get("source") != "TRANSFER_TRANSIT_LOSS":
                _add_leg(ev, batch, 1, "ADJUSTMENT", ev.to_bin_id or ev.from_bin_id, ev.quantity_delta)
        elif et == "RETURNED" and ev.quantity_delta != 0:
            mtype = "RETURN_IN" if ev.quantity_delta > 0 else "RETURN_OUT"
            _add_leg(ev, batch, 1, mtype, ev.to_bin_id or ev.from_bin_id, ev.quantity_delta)

    if upserts:
        stmt = pg_insert(FactInventoryMovement).values(upserts)
        stmt = stmt.on_conflict_do_update(
            index_elements=["source_event_seq", "leg_no"],
            set_={
                "movement_type": stmt.excluded.movement_type,
                "signed_physical_qty": stmt.excluded.signed_physical_qty,
                "value_delta_vnd": stmt.excluded.value_delta_vnd,
            },
        )
        await session.execute(stmt)

    now = datetime.now(UTC)
    wm.last_sequence_no = max_seq
    wm.last_updated_at = now
    wm.status = "SUCCESS"
    wm.updated_at = now
    await session.flush()
    return {"events_scanned": len(events), "rows_upserted": len(upserts), "last_sequence_no": max_seq}


# ==============================================================================
# 2. ORDER FULFILLMENT, RECEIVING/QC & BATCH LIFECYCLE FACTS
# ==============================================================================


async def run_order_fulfillment_etl(session: AsyncSession) -> dict[str, Any]:
    """Incrementally upsert analytics.fact_order_fulfillment (5-min safety overlap)."""
    wm = await _get_or_init_watermark(session, "fact_order_fulfillment")
    stmt = select(OutboundOrder).options(
        joinedload(OutboundOrder.sales_order),
        selectinload(OutboundOrder.items),
        selectinload(OutboundOrder.pick_tasks),
    )
    if wm.last_updated_at is not None:
        stmt = stmt.where(OutboundOrder.updated_at >= wm.last_updated_at - timedelta(minutes=5))
    orders = (await session.execute(stmt)).scalars().all()

    rows_data: list[dict[str, Any]] = []
    for oo in orders:
        so = oo.sales_order
        lines_req = len(oo.items)
        lines_full = sum(1 for it in oo.items if it.picked_qty >= it.requested_qty)
        u_req = sum((it.requested_qty for it in oo.items), Decimal("0"))
        u_pick = sum((it.picked_qty for it in oo.items), Decimal("0"))
        u_short = max(Decimal("0"), u_req - u_pick)
        val_vnd = sum((it.picked_qty * it.unit_price for it in oo.items), Decimal("0")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        due_dt = so.due_date if so else None
        disp_dt = oo.dispatched_at.date() if oo.dispatched_at else None
        is_dispatched = oo.status == "DISPATCHED"
        on_time = bool(is_dispatched and (due_dt is None or (disp_dt is not None and disp_dt <= due_dt)))
        in_full = bool(is_dispatched and u_req > 0 and u_pick >= u_req)
        otif = on_time and in_full

        cycle_hrs: Decimal | None = None
        if oo.dispatched_at and oo.created_at:
            diff_h = max(0.0, (oo.dispatched_at - oo.created_at).total_seconds() / 3600.0)
            cycle_hrs = Decimal(f"{diff_h:.2f}")

        pick_mins = 0.0
        has_pick_dur = False
        for pt in oo.pick_tasks:
            if pt.started_at and pt.completed_at and pt.completed_at >= pt.started_at:
                pick_mins += (pt.completed_at - pt.started_at).total_seconds() / 60.0
                has_pick_dur = True

        rows_data.append(
            {
                "outbound_order_id": oo.id,
                "order_date": oo.created_at.date(),
                "due_date": due_dt,
                "dispatched_date": disp_dt,
                "warehouse_id": oo.warehouse_id,
                "sales_order_id": oo.sales_order_id,
                "order_status": oo.status,
                "priority": so.priority if so else "NORMAL",
                "lines_requested": lines_req,
                "lines_filled_in_full": lines_full,
                "units_requested": u_req,
                "units_picked": u_pick,
                "units_short": u_short,
                "on_time_flag": on_time,
                "in_full_flag": in_full,
                "otif_flag": otif,
                "order_cycle_hours": cycle_hrs,
                "pick_duration_minutes": Decimal(f"{pick_mins:.2f}") if has_pick_dur else None,
                "order_value_vnd": val_vnd,
            }
        )

    if rows_data:
        ins = pg_insert(FactOrderFulfillment).values(rows_data)
        ins = ins.on_conflict_do_update(
            index_elements=["outbound_order_id"],
            set_={
                "dispatched_date": ins.excluded.dispatched_date,
                "order_status": ins.excluded.order_status,
                "lines_filled_in_full": ins.excluded.lines_filled_in_full,
                "units_picked": ins.excluded.units_picked,
                "units_short": ins.excluded.units_short,
                "on_time_flag": ins.excluded.on_time_flag,
                "in_full_flag": ins.excluded.in_full_flag,
                "otif_flag": ins.excluded.otif_flag,
                "order_cycle_hours": ins.excluded.order_cycle_hours,
                "pick_duration_minutes": ins.excluded.pick_duration_minutes,
                "order_value_vnd": ins.excluded.order_value_vnd,
            },
        )
        await session.execute(ins)

    now = datetime.now(UTC)
    wm.last_updated_at = now
    wm.status = "SUCCESS"
    wm.updated_at = now
    await session.flush()
    return {"orders_processed": len(rows_data)}


async def run_receiving_qc_etl(session: AsyncSession) -> dict[str, Any]:
    """Incrementally upsert analytics.fact_receiving_qc (OTD, Fill Rate, Dock-to-Stock)."""
    wm = await _get_or_init_watermark(session, "fact_receiving_qc")
    stmt = (
        select(InboundOrderItem)
        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
        .options(joinedload(InboundOrderItem.inbound_order))
    )
    if wm.last_updated_at is not None:
        stmt = stmt.where(InboundOrder.updated_at >= wm.last_updated_at - timedelta(minutes=5))
    items = (await session.execute(stmt)).scalars().all()

    batch_ids = [it.batch_id for it in items if it.batch_id is not None]
    putaway_map: dict[uuid.UUID, datetime] = {}
    if batch_ids:
        pa_rows = (
            await session.execute(
                select(BatchEvent.batch_id, func.min(BatchEvent.occurred_at))
                .where(BatchEvent.batch_id.in_(batch_ids), BatchEvent.event_type == "PUTAWAY")
                .group_by(BatchEvent.batch_id)
            )
        ).all()
        putaway_map = {bid: ts for bid, ts in pa_rows if ts is not None}

    rows_data: list[dict[str, Any]] = []
    for it in items:
        io = it.inbound_order
        if io.status == "CANCELLED":
            continue
        recv_dt = io.received_at.date() if io.received_at else None
        putaway_ts = putaway_map.get(it.batch_id) if it.batch_id else None

        dts_hours: Decimal | None = None
        if io.received_at and putaway_ts and putaway_ts >= io.received_at:
            dts_hours = Decimal(f"{(putaway_ts - io.received_at).total_seconds() / 3600.0:.2f}")

        lt_days: Decimal | None = None
        if recv_dt:
            lt_days = Decimal(str(max(0, (recv_dt - io.created_at.date()).days)))

        on_time = bool(recv_dt is not None and recv_dt <= io.expected_date)
        in_full = bool(it.expected_qty > 0 and it.accepted_qty >= it.expected_qty)

        rows_data.append(
            {
                "inbound_order_item_id": it.id,
                "inbound_order_id": io.id,
                "warehouse_id": io.warehouse_id,
                "supplier_id": io.supplier_id,
                "product_id": it.product_id,
                "expected_date": io.expected_date,
                "received_date": recv_dt,
                "putaway_completed_at": putaway_ts,
                "expected_qty": it.expected_qty,
                "received_qty": it.received_qty,
                "accepted_qty": it.accepted_qty,
                "rejected_qty": it.rejected_qty,
                "on_time_flag": on_time,
                "in_full_flag": in_full,
                "dock_to_stock_hours": dts_hours,
                "lead_time_days": lt_days,
            }
        )

    if rows_data:
        ins = pg_insert(FactReceivingQc).values(rows_data)
        ins = ins.on_conflict_do_update(
            index_elements=["inbound_order_item_id"],
            set_={
                "received_date": ins.excluded.received_date,
                "putaway_completed_at": ins.excluded.putaway_completed_at,
                "received_qty": ins.excluded.received_qty,
                "accepted_qty": ins.excluded.accepted_qty,
                "rejected_qty": ins.excluded.rejected_qty,
                "on_time_flag": ins.excluded.on_time_flag,
                "in_full_flag": ins.excluded.in_full_flag,
                "dock_to_stock_hours": ins.excluded.dock_to_stock_hours,
                "lead_time_days": ins.excluded.lead_time_days,
            },
        )
        await session.execute(ins)

    now = datetime.now(UTC)
    wm.last_updated_at = now
    wm.status = "SUCCESS"
    wm.updated_at = now
    await session.flush()
    return {"items_processed": len(rows_data)}


async def run_batch_lifecycle_etl(session: AsyncSession) -> dict[str, Any]:
    """Compute per-batch lifecycle cycle times, waste valuation, and FEFO compliance."""
    batches = (await session.execute(select(Batch))).scalars().all()
    if not batches:
        return {"batches_processed": 0}

    # Aggregate milestones from batch_events
    ev_rows = (
        await session.execute(
            select(BatchEvent.batch_id, BatchEvent.event_type, func.min(BatchEvent.occurred_at), func.max(BatchEvent.occurred_at))
            .group_by(BatchEvent.batch_id, BatchEvent.event_type)
        )
    ).all()
    ev_min: dict[tuple[uuid.UUID, str], datetime] = {}
    ev_max: dict[tuple[uuid.UUID, str], datetime] = {}
    for bid, et, mn, mx in ev_rows:
        if mn is not None:
            ev_min[(bid, et)] = mn
        if mx is not None:
            ev_max[(bid, et)] = mx

    # Warehouse per batch from stocks
    stk_rows = (
        await session.execute(
            select(
                InventoryStock.batch_id,
                func.min(cast(InventoryStock.warehouse_id, String)),
                func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
            ).group_by(InventoryStock.batch_id)
        )
    ).all()
    wh_by_batch: dict[uuid.UUID, uuid.UUID] = {}
    oh_by_batch: dict[uuid.UUID, Decimal] = {}
    for bid, wh_str, oh in stk_rows:
        if wh_str:
            wh_by_batch[bid] = uuid.UUID(wh_str)
        oh_by_batch[bid] = Decimal(oh)

    # Dispatched qty & pick timestamps per batch from pick_tasks
    pt_rows = (
        await session.execute(
            select(
                PickTask.batch_id,
                func.coalesce(func.sum(PickTask.qty_picked), 0),
                func.min(PickTask.completed_at),
            )
            .where(PickTask.status.in_(("COMPLETED", "SHORT_PICKED")))
            .group_by(PickTask.batch_id)
        )
    ).all()
    disp_by_batch: dict[uuid.UUID, Decimal] = {bid: Decimal(q) for bid, q, _ in pt_rows}
    first_pick_by_batch: dict[uuid.UUID, datetime] = {bid: ts for bid, _, ts in pt_rows if ts is not None}

    # Earliest active expiry date per (warehouse_id, product_id) for FEFO compliance check
    min_exp_by_wh_prod: dict[tuple[uuid.UUID, uuid.UUID], date] = {}
    for b in batches:
        wh_id = wh_by_batch.get(b.id)
        if wh_id and b.status == "RELEASED" and oh_by_batch.get(b.id, Decimal("0")) > 0 and b.expiry_date is not None:
            key = (wh_id, b.product_id)
            if key not in min_exp_by_wh_prod or b.expiry_date < min_exp_by_wh_prod[key]:
                min_exp_by_wh_prod[key] = b.expiry_date

    # Recalled batch IDs
    recalled_ids = set((await session.execute(select(BatchRecall.batch_id))).scalars().all())

    now = datetime.now(UTC)
    rows_data: list[dict[str, Any]] = []
    for b in batches:
        recv_at = ev_min.get((b.id, "RECEIVED")) or b.received_at
        qc_at = (
            ev_min.get((b.id, "QC_PASSED"))
            or ev_min.get((b.id, "QC_CONDITIONAL"))
            or ev_min.get((b.id, "QC_FAILED"))
        )
        putaway_at = ev_min.get((b.id, "PUTAWAY"))
        first_pick_at = first_pick_by_batch.get(b.id) or ev_min.get((b.id, "PICKED")) or ev_min.get((b.id, "DISPATCHED"))
        depleted_at = ev_max.get((b.id, "DISPATCHED")) if b.status == "DEPLETED" else None

        dts_h = (
            Decimal(f"{max(0.0, (putaway_at - recv_at).total_seconds() / 3600.0):.2f}")
            if (recv_at and putaway_at)
            else None
        )
        qc_h = (
            Decimal(f"{max(0.0, (qc_at - recv_at).total_seconds() / 3600.0):.2f}")
            if (recv_at and qc_at)
            else None
        )
        dwell = (
            Decimal(f"{max(0.0, ((depleted_at or now) - recv_at).total_seconds() / 86400.0):.2f}")
            if recv_at
            else None
        )

        oh_now = oh_by_batch.get(b.id, Decimal("0"))
        wasted_q = Decimal("0")
        if b.status in ("EXPIRED", "RECALLED") or b.qc_status == "FAILED":
            wasted_q = oh_now if oh_now > 0 else Decimal("0")
        waste_val = (wasted_q * (b.unit_cost or Decimal("0"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        wh_id = wh_by_batch.get(b.id)
        fefo_ok = True
        if first_pick_at is not None and b.expiry_date is not None and wh_id is not None:
            earliest_avail = min_exp_by_wh_prod.get((wh_id, b.product_id))
            if earliest_avail is not None and b.expiry_date > earliest_avail and (b.expiry_date - earliest_avail).days > 14:
                fefo_ok = False

        rows_data.append(
            {
                "batch_id": b.id,
                "product_id": b.product_id,
                "supplier_id": b.supplier_id,
                "warehouse_id": wh_id,
                "received_at": recv_at,
                "qc_completed_at": qc_at,
                "first_putaway_at": putaway_at,
                "first_pick_at": first_pick_at,
                "depleted_at": depleted_at,
                "dock_to_stock_hours": dts_h,
                "qc_turnaround_hours": qc_h,
                "dwell_days": dwell,
                "initial_qty": b.initial_qty,
                "dispatched_qty": disp_by_batch.get(b.id, Decimal("0")),
                "wasted_qty": wasted_q,
                "waste_value_vnd": waste_val,
                "recalled_flag": b.id in recalled_ids or b.status == "RECALLED",
                "fefo_compliant_flag": fefo_ok,
            }
        )

    ins = pg_insert(FactBatchLifecycle).values(rows_data)
    ins = ins.on_conflict_do_update(
        index_elements=["batch_id"],
        set_={
            "warehouse_id": ins.excluded.warehouse_id,
            "qc_completed_at": ins.excluded.qc_completed_at,
            "first_putaway_at": ins.excluded.first_putaway_at,
            "first_pick_at": ins.excluded.first_pick_at,
            "depleted_at": ins.excluded.depleted_at,
            "dock_to_stock_hours": ins.excluded.dock_to_stock_hours,
            "qc_turnaround_hours": ins.excluded.qc_turnaround_hours,
            "dwell_days": ins.excluded.dwell_days,
            "dispatched_qty": ins.excluded.dispatched_qty,
            "wasted_qty": ins.excluded.wasted_qty,
            "waste_value_vnd": ins.excluded.waste_value_vnd,
            "recalled_flag": ins.excluded.recalled_flag,
            "fefo_compliant_flag": ins.excluded.fefo_compliant_flag,
        },
    )
    await session.execute(ins)
    wm = await _get_or_init_watermark(session, "fact_batch_lifecycle")
    wm.last_updated_at = now
    wm.status = "SUCCESS"
    wm.updated_at = now
    await session.flush()
    return {"batches_processed": len(rows_data)}


# ==============================================================================
# 3. DAILY INVENTORY SNAPSHOT & HISTORICAL BACKFILL
# ==============================================================================


async def run_daily_inventory_snapshot(session: AsyncSession, *, snapshot_date: date | None = None) -> dict[str, Any]:
    """Capture EOD inventory snapshot into analytics.fact_inventory_daily_snapshot."""
    snap_date = snapshot_date or date.today()
    exp_30_cutoff = snap_date + timedelta(days=30)

    rows = (
        await session.execute(
            select(InventoryStock, Batch)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .where(InventoryStock.qty_on_hand > 0)
        )
    ).all()

    agg: dict[tuple[uuid.UUID, uuid.UUID, str], dict[str, Any]] = {}
    for stk, b in rows:
        key = (stk.warehouse_id, stk.product_id, b.status)
        cur = agg.get(key)
        if cur is None:
            cur = {
                "qty_on_hand": Decimal("0"),
                "qty_reserved": Decimal("0"),
                "qty_quarantined": Decimal("0"),
                "qty_available": Decimal("0"),
                "val": Decimal("0"),
                "bins": set(),
                "age_weighted": Decimal("0"),
                "exp30_q": Decimal("0"),
                "exp30_v": Decimal("0"),
                "exp_q": Decimal("0"),
                "exp_v": Decimal("0"),
            }
            agg[key] = cur

        q = stk.qty_on_hand
        cost = b.unit_cost or Decimal("0")
        v = q * cost
        age = max(0, (snap_date - b.received_at.date()).days) if b.received_at else 0

        cur["qty_on_hand"] += q
        cur["qty_reserved"] += stk.qty_reserved
        cur["qty_quarantined"] += stk.qty_quarantined
        cur["qty_available"] += stk.qty_available
        cur["val"] += v
        cur["bins"].add(stk.bin_id)
        cur["age_weighted"] += q * Decimal(age)

        if b.expiry_date is not None:
            if b.expiry_date <= snap_date or b.status == "EXPIRED":
                cur["exp_q"] += q
                cur["exp_v"] += v
            elif b.expiry_date <= exp_30_cutoff:
                cur["exp30_q"] += q
                cur["exp30_v"] += v

    records = []
    for (wh_id, prod_id, b_status), cur in agg.items():
        oh = cur["qty_on_hand"]
        avg_age = (cur["age_weighted"] / oh).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if oh > 0 else Decimal("0")
        records.append(
            {
                "snapshot_date": snap_date,
                "warehouse_id": wh_id,
                "product_id": prod_id,
                "batch_status": b_status,
                "qty_on_hand": oh,
                "qty_reserved": cur["qty_reserved"],
                "qty_quarantined": cur["qty_quarantined"],
                "qty_available": cur["qty_available"],
                "inventory_value_vnd": cur["val"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                "occupied_bins": len(cur["bins"]),
                "avg_age_days": avg_age,
                "expiring_30d_qty": cur["exp30_q"],
                "expiring_30d_value_vnd": cur["exp30_v"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                "expired_qty": cur["exp_q"],
                "expired_value_vnd": cur["exp_v"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            }
        )

    if records:
        ins = pg_insert(FactInventoryDailySnapshot).values(records)
        ins = ins.on_conflict_do_update(
            index_elements=["snapshot_date", "warehouse_id", "product_id", "batch_status"],
            set_={
                "qty_on_hand": ins.excluded.qty_on_hand,
                "qty_reserved": ins.excluded.qty_reserved,
                "qty_quarantined": ins.excluded.qty_quarantined,
                "qty_available": ins.excluded.qty_available,
                "inventory_value_vnd": ins.excluded.inventory_value_vnd,
                "occupied_bins": ins.excluded.occupied_bins,
                "avg_age_days": ins.excluded.avg_age_days,
                "expiring_30d_qty": ins.excluded.expiring_30d_qty,
                "expiring_30d_value_vnd": ins.excluded.expiring_30d_value_vnd,
                "expired_qty": ins.excluded.expired_qty,
                "expired_value_vnd": ins.excluded.expired_value_vnd,
            },
        )
        await session.execute(ins)

    wm = await _get_or_init_watermark(session, "fact_inventory_daily_snapshot")
    wm.last_snapshot_date = snap_date
    wm.last_updated_at = datetime.now(UTC)
    wm.status = "SUCCESS"
    wm.updated_at = datetime.now(UTC)
    await session.flush()
    return {"snapshot_date": snap_date.isoformat(), "rows_upserted": len(records)}


# ==============================================================================
# 4. CURATED MARTS: ABC-XYZ, DEMAND FORECASTS, POLICIES & AGING / DEAD STOCK
# ==============================================================================


async def run_abc_xyz_and_aging_marts(session: AsyncSession, *, as_of_date: date | None = None) -> dict[str, Any]:
    """Compute ABC-XYZ 3x3 mart, Holt/Croston/EWMA Demand Forecasts, Policy SS/ROP & Aging/Dead Stock mart."""
    today = as_of_date or date.today()
    window_days = 90
    start_dt = datetime.combine(today - timedelta(days=window_days - 1), datetime.min.time(), tzinfo=UTC)

    warehouses = (await session.execute(select(Warehouse).where(Warehouse.is_active.is_(True)))).scalars().all()
    products = (await session.execute(select(Product).where(Product.is_active.is_(True)))).scalars().all()
    prod_map = {p.id: p for p in products}

    # Existing per-warehouse policies
    pol_rows = (await session.execute(select(ProductWarehousePolicy))).scalars().all()
    pol_map: dict[tuple[uuid.UUID, uuid.UUID], ProductWarehousePolicy] = {
        (p.warehouse_id, p.product_id): p for p in pol_rows
    }

    # 90-day daily outbound demand per (warehouse_id, product_id, date)
    out_rows = (
        await session.execute(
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
                OutboundOrder.dispatched_at >= start_dt,
            )
            .group_by(OutboundOrder.warehouse_id, OutboundOrderItem.product_id, func.date(OutboundOrder.dispatched_at))
        )
    ).all()

    daily_demand_map: dict[tuple[uuid.UUID, uuid.UUID], dict[date, float]] = defaultdict(dict)
    for wh_id, prod_id, dt_val, qty_sum in out_rows:
        if dt_val is not None:
            daily_demand_map[(wh_id, prod_id)][dt_val] = float(Decimal(qty_sum))

    # Last outbound dispatch date across all history per (warehouse_id, product_id)
    last_out_rows = (
        await session.execute(
            select(
                OutboundOrder.warehouse_id,
                OutboundOrderItem.product_id,
                func.max(OutboundOrder.dispatched_at),
            )
            .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
            .where(OutboundOrder.status == "DISPATCHED", OutboundOrder.dispatched_at.is_not(None))
            .group_by(OutboundOrder.warehouse_id, OutboundOrderItem.product_id)
        )
    ).all()
    last_out_map: dict[tuple[uuid.UUID, uuid.UUID], date] = {
        (wh_id, prod_id): ts.date() for wh_id, prod_id, ts in last_out_rows if ts is not None
    }

    # Live stock + batches for aging & unit cost fallback
    stk_rows = (
        await session.execute(
            select(InventoryStock, Batch)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .where(InventoryStock.qty_on_hand > 0)
        )
    ).all()
    stocks_by_wh_prod: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[InventoryStock, Batch]]] = defaultdict(list)
    avg_cost_by_prod: dict[uuid.UUID, Decimal] = {}
    for stk, b in stk_rows:
        stocks_by_wh_prod[(stk.warehouse_id, stk.product_id)].append((stk, b))
        if b.unit_cost and b.unit_cost > 0:
            avg_cost_by_prod[stk.product_id] = b.unit_cost

    # Unallocated SO backorders per (wh, prod)
    so_back_rows = (
        await session.execute(
            select(
                SalesOrder.warehouse_id,
                SalesOrderItem.product_id,
                func.coalesce(func.sum(SalesOrderItem.ordered_qty - SalesOrderItem.allocated_qty), 0),
            )
            .join(SalesOrder, SalesOrder.id == SalesOrderItem.sales_order_id)
            .where(SalesOrder.status.in_(("CONFIRMED", "ALLOCATED")), SalesOrderItem.ordered_qty > SalesOrderItem.allocated_qty)
            .group_by(SalesOrder.warehouse_id, SalesOrderItem.product_id)
        )
    ).all()
    backorder_map: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = {
        (wh_id, prod_id): Decimal(q) for wh_id, prod_id, q in so_back_rows
    }

    # Clean open inbound in-flight (CONFIRMED only — excludes QC_PENDING/PUTAWAY already in inventory_stocks!)
    in_flight_rows = (
        await session.execute(
            select(
                InboundOrder.warehouse_id,
                InboundOrderItem.product_id,
                func.coalesce(func.sum(InboundOrderItem.expected_qty - InboundOrderItem.received_qty), 0),
            )
            .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
            .where(
                InboundOrder.status == "CONFIRMED",
                InboundOrderItem.expected_qty > InboundOrderItem.received_qty,
            )
            .group_by(InboundOrder.warehouse_id, InboundOrderItem.product_id)
        )
    ).all()
    inflight_map: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = {
        (wh_id, prod_id): Decimal(q) for wh_id, prod_id, q in in_flight_rows
    }

    abc_records: list[dict[str, Any]] = []
    aging_records: list[dict[str, Any]] = []
    forecast_records: list[dict[str, Any]] = []
    now = datetime.now(UTC)

    # Track best global ABC/XYZ per product to sync products table when unlocked
    prod_global_usage: dict[uuid.UUID, tuple[str, str, Decimal]] = {}

    for wh in warehouses:
        # Build ABC-XYZ inputs for all active products with stock or demand in this warehouse
        wh_prod_ids = (
            {pid for (wid, pid) in stocks_by_wh_prod if wid == wh.id}
            | {pid for (wid, pid) in daily_demand_map if wid == wh.id}
            | set(prod_map.keys())
        )
        abc_inputs: list[AbcXyzInput] = []
        series_by_prod: dict[uuid.UUID, list[float]] = {}

        for pid in sorted(wh_prod_ids, key=str):
            prod = prod_map.get(pid)
            if prod is None:
                continue
            d_map = daily_demand_map.get((wh.id, pid), {})
            daily_series = [d_map.get(today - timedelta(days=window_days - 1 - i), 0.0) for i in range(window_days)]
            series_by_prod[pid] = daily_series

            # Group into 13 weekly buckets (~90d) to avoid daily zero-noise CV distortion
            weekly = tuple(sum(daily_series[i : i + 7]) for i in range(0, len(daily_series), 7))
            usage_90d = Decimal(f"{sum(daily_series):.3f}")
            cost = prod.standard_cost if prod.standard_cost > 0 else avg_cost_by_prod.get(pid, Decimal("100000.00"))
            hist_days = max(0, (today - prod.created_at.date()).days) if prod.created_at else 90
            # Seeded products have created_at=now in tests, so also treat any product with historical batches as seasoned
            stk_list = stocks_by_wh_prod.get((wh.id, pid), [])
            if stk_list:
                oldest_batch_days = max(
                    (max(0, (today - b.received_at.date()).days) for _, b in stk_list if b.received_at), default=0
                )
                hist_days = max(hist_days, oldest_batch_days)

            pol = pol_map.get((wh.id, pid))
            abc_inputs.append(
                AbcXyzInput(
                    product_id=str(pid),
                    sku=prod.sku,
                    usage_qty_90d=usage_90d,
                    unit_cost=cost,
                    weekly_demands=weekly,
                    history_days=hist_days,
                    override_locked=bool(pol.abc_override_locked if pol else prod.abc_override_locked),
                    existing_abc=pol.abc_class if pol else prod.abc_class,
                    existing_xyz=pol.xyz_class if pol else prod.xyz_class,
                )
            )

        abc_results = classify_abc_xyz(abc_inputs)
        for res in abc_results:
            pid = uuid.UUID(res.product_id)
            prod = prod_map[pid]
            abc_records.append(
                {
                    "snapshot_date": today,
                    "warehouse_id": wh.id,
                    "product_id": pid,
                    "usage_qty_90d": res.usage_qty_90d,
                    "usage_value_90d": res.usage_value_90d,
                    "cumulative_value_pct": res.cumulative_value_pct,
                    "weekly_demand_mean": res.weekly_demand_mean,
                    "weekly_demand_cv": res.weekly_demand_cv,
                    "abc_class": res.abc_class,
                    "xyz_class": res.xyz_class,
                    "matrix_cell": res.matrix_cell,
                    "is_new_sku": res.is_new_sku,
                }
            )
            prev_g = prod_global_usage.get(pid)
            if prev_g is None or res.usage_value_90d > prev_g[2]:
                prod_global_usage[pid] = (res.abc_class, res.xyz_class, res.usage_value_90d)

            # Forecast demand (30-day horizon) & compute Statistical Safety Stock + Dynamic ROP
            fc = forecast_demand_auto(series_by_prod.get(pid, []), horizon_days=30)
            forecast_records.append(
                {
                    "warehouse_id": wh.id,
                    "product_id": pid,
                    "forecast_date": today,
                    "method": fc.method,
                    "window_days": fc.window_days,
                    "horizon_days": fc.horizon_days,
                    "forecasted_daily_demand": fc.forecasted_daily_demand,
                    "forecast_total_qty": fc.forecast_total_qty,
                    "demand_stddev": fc.demand_stddev,
                    "backtest_wape_pct": fc.backtest_wape_pct,
                    "backtest_bias_pct": fc.backtest_bias_pct,
                    "computed_at": now,
                }
            )

            # Sync / create per-warehouse policy
            pol = pol_map.get((wh.id, pid))
            if pol is None:
                pol = ProductWarehousePolicy(
                    warehouse_id=wh.id,
                    product_id=pid,
                    abc_class=res.abc_class,
                    xyz_class=res.xyz_class,
                    target_service_level=Decimal("0.950"),
                    lead_time_days=prod.lead_time_days,
                    lead_time_stddev_days=Decimal("1.00"),
                    min_stock_level=prod.min_stock_level,
                    max_stock_level=max(prod.reorder_point * Decimal("3"), Decimal("1000.000")),
                    moq=Decimal("1.000"),
                    order_multiple=Decimal("1.000"),
                )
                session.add(pol)
                pol_map[(wh.id, pid)] = pol
            elif not pol.abc_override_locked:
                pol.abc_class = res.abc_class
                pol.xyz_class = res.xyz_class

            stk_list = stocks_by_wh_prod.get((wh.id, pid), [])
            qty_oh = sum((s.qty_on_hand for s, _ in stk_list), Decimal("0"))
            qty_avail = sum((s.qty_available for s, _ in stk_list), Decimal("0"))
            cost = prod.standard_cost if prod.standard_cost > 0 else avg_cost_by_prod.get(pid, Decimal("100000.00"))
            health = compute_safety_stock_rop_and_risks(
                qty_on_hand=qty_oh,
                qty_available=qty_avail,
                open_po_in_flight=inflight_map.get((wh.id, pid), Decimal("0")),
                unallocated_so_backorders=backorder_map.get((wh.id, pid), Decimal("0")),
                forecasted_daily_demand=float(fc.forecasted_daily_demand),
                demand_stddev=float(fc.demand_stddev),
                lead_time_days=pol.lead_time_days,
                lead_time_stddev_days=float(pol.lead_time_stddev_days),
                target_service_level=float(pol.target_service_level),
                min_stock_level=pol.min_stock_level,
                max_stock_level=pol.max_stock_level,
                safety_stock_override=pol.safety_stock_override,
                rop_override=pol.rop_override,
                moq=pol.moq,
                order_multiple=pol.order_multiple,
                unit_cost=cost,
            )
            pol.safety_stock_computed = health.safety_stock_computed
            pol.rop_computed = health.rop_computed

            # Aging & Dead Stock mart for stocked SKUs
            if stk_list:
                aging_inputs = [
                    AgingBatchInput(
                        qty_on_hand=s.qty_on_hand,
                        unit_cost=b.unit_cost or cost,
                        received_date=b.received_at.date() if b.received_at else today,
                        expiry_date=b.expiry_date,
                    )
                    for s, b in stk_list
                ]
                ag = compute_aging_and_dead_stock(
                    aging_inputs,
                    as_of_date=today,
                    last_outbound_date=last_out_map.get((wh.id, pid)),
                    daily_demand_rate=float(fc.forecasted_daily_demand),
                    slow_moving_days=prod.slow_moving_days,
                    dead_stock_days=prod.dead_stock_days,
                    min_outbound_shelf_life_days=prod.min_outbound_shelf_life_days,
                )
                aging_records.append(
                    {
                        "snapshot_date": today,
                        "warehouse_id": wh.id,
                        "product_id": pid,
                        "qty_0_30": ag.qty_0_30,
                        "qty_31_60": ag.qty_31_60,
                        "qty_61_90": ag.qty_61_90,
                        "qty_91_180": ag.qty_91_180,
                        "qty_180_plus": ag.qty_180_plus,
                        "total_qty": ag.total_qty,
                        "total_value_vnd": ag.total_value_vnd,
                        "max_age_days": ag.max_age_days,
                        "days_since_last_outbound": ag.days_since_last_outbound,
                        "status_flag": ag.status_flag,
                        "projected_expiry_waste_qty": ag.projected_expiry_waste_qty,
                        "projected_expiry_waste_vnd": ag.projected_expiry_waste_vnd,
                    }
                )

    # Sync unlocked products.abc_class & xyz_class
    for pid, (abc_c, xyz_c, _) in prod_global_usage.items():
        prod = prod_map[pid]
        if not prod.abc_override_locked:
            prod.abc_class = abc_c
            prod.xyz_class = xyz_c
            prod.abc_xyz_updated_at = now

    if abc_records:
        ins_abc = pg_insert(MartAbcXyzClassification).values(abc_records)
        ins_abc = ins_abc.on_conflict_do_update(
            index_elements=["snapshot_date", "warehouse_id", "product_id"],
            set_={
                "usage_qty_90d": ins_abc.excluded.usage_qty_90d,
                "usage_value_90d": ins_abc.excluded.usage_value_90d,
                "cumulative_value_pct": ins_abc.excluded.cumulative_value_pct,
                "weekly_demand_mean": ins_abc.excluded.weekly_demand_mean,
                "weekly_demand_cv": ins_abc.excluded.weekly_demand_cv,
                "abc_class": ins_abc.excluded.abc_class,
                "xyz_class": ins_abc.excluded.xyz_class,
                "matrix_cell": ins_abc.excluded.matrix_cell,
                "is_new_sku": ins_abc.excluded.is_new_sku,
            },
        )
        await session.execute(ins_abc)

    if aging_records:
        ins_ag = pg_insert(MartAgingDeadStock).values(aging_records)
        ins_ag = ins_ag.on_conflict_do_update(
            index_elements=["snapshot_date", "warehouse_id", "product_id"],
            set_={
                "qty_0_30": ins_ag.excluded.qty_0_30,
                "qty_31_60": ins_ag.excluded.qty_31_60,
                "qty_61_90": ins_ag.excluded.qty_61_90,
                "qty_91_180": ins_ag.excluded.qty_91_180,
                "qty_180_plus": ins_ag.excluded.qty_180_plus,
                "total_qty": ins_ag.excluded.total_qty,
                "total_value_vnd": ins_ag.excluded.total_value_vnd,
                "max_age_days": ins_ag.excluded.max_age_days,
                "days_since_last_outbound": ins_ag.excluded.days_since_last_outbound,
                "status_flag": ins_ag.excluded.status_flag,
                "projected_expiry_waste_qty": ins_ag.excluded.projected_expiry_waste_qty,
                "projected_expiry_waste_vnd": ins_ag.excluded.projected_expiry_waste_vnd,
            },
        )
        await session.execute(ins_ag)

    if forecast_records:
        ins_fc = pg_insert(DemandForecast).values(forecast_records)
        ins_fc = ins_fc.on_conflict_do_update(
            index_elements=["warehouse_id", "product_id", "forecast_date", "horizon_days"],
            set_={
                "method": ins_fc.excluded.method,
                "window_days": ins_fc.excluded.window_days,
                "forecasted_daily_demand": ins_fc.excluded.forecasted_daily_demand,
                "forecast_total_qty": ins_fc.excluded.forecast_total_qty,
                "demand_stddev": ins_fc.excluded.demand_stddev,
                "backtest_wape_pct": ins_fc.excluded.backtest_wape_pct,
                "backtest_bias_pct": ins_fc.excluded.backtest_bias_pct,
                "computed_at": ins_fc.excluded.computed_at,
            },
        )
        await session.execute(ins_fc)

    wm = await _get_or_init_watermark(session, "curated_marts")
    wm.last_snapshot_date = today
    wm.last_updated_at = now
    wm.status = "SUCCESS"
    wm.updated_at = now
    await session.flush()
    return {
        "abc_xyz_rows": len(abc_records),
        "aging_rows": len(aging_records),
        "forecast_rows": len(forecast_records),
    }


# ==============================================================================
# 5. DAILY WAREHOUSE KPIs FACT (analytics.fact_daily_warehouse_kpis)
# ==============================================================================


async def run_daily_warehouse_kpis(session: AsyncSession, *, kpi_date: date | None = None) -> dict[str, Any]:
    """Consolidate per-warehouse executive KPIs into analytics.fact_daily_warehouse_kpis."""
    target_date = kpi_date or date.today()
    warehouses = (await session.execute(select(Warehouse).where(Warehouse.is_active.is_(True)))).scalars().all()
    if not warehouses:
        return {"kpi_rows": 0}

    records: list[dict[str, Any]] = []
    start_90 = target_date - timedelta(days=89)

    for wh in warehouses:
        # Stock & valuation from snapshot if present, else live inventory_stocks
        snap_row = (
            await session.execute(
                select(
                    func.coalesce(func.sum(FactInventoryDailySnapshot.qty_on_hand), 0),
                    func.coalesce(func.sum(FactInventoryDailySnapshot.qty_available), 0),
                    func.coalesce(func.sum(FactInventoryDailySnapshot.inventory_value_vnd), 0),
                    func.coalesce(func.sum(FactInventoryDailySnapshot.expiring_30d_value_vnd), 0),
                    func.coalesce(func.sum(FactInventoryDailySnapshot.expired_value_vnd), 0),
                ).where(
                    FactInventoryDailySnapshot.snapshot_date == target_date,
                    FactInventoryDailySnapshot.warehouse_id == wh.id,
                )
            )
        ).one()
        tot_oh, tot_av, tot_val, exp30_val, exp_val = (Decimal(x) for x in snap_row)

        total_bins = int(
            await session.scalar(select(func.count()).select_from(WarehouseBin).where(WarehouseBin.warehouse_id == wh.id)) or 0
        )
        occ_bins = int(
            await session.scalar(
                select(func.count(func.distinct(InventoryStock.bin_id))).where(
                    InventoryStock.warehouse_id == wh.id, InventoryStock.qty_on_hand > 0
                )
            )
            or 0
        )
        occ_pct = Decimal(f"{round((occ_bins / total_bins) * 100.0, 2) if total_bins else 0.0:.2f}")

        # Day's inbound & outbound units
        inb_units = Decimal(
            await session.scalar(
                select(func.coalesce(func.sum(FactReceivingQc.accepted_qty), 0)).where(
                    FactReceivingQc.warehouse_id == wh.id, FactReceivingQc.received_date == target_date
                )
            )
            or 0
        )
        out_units = Decimal(
            await session.scalar(
                select(func.coalesce(func.sum(FactOrderFulfillment.units_picked), 0)).where(
                    FactOrderFulfillment.warehouse_id == wh.id,
                    FactOrderFulfillment.order_status == "DISPATCHED",
                    FactOrderFulfillment.dispatched_date == target_date,
                )
            )
            or 0
        )

        # Rolling 90-day OTIF & Line Fill Rate
        ful_rows = (
            await session.execute(
                select(
                    func.count(),
                    func.coalesce(func.sum(cast(FactOrderFulfillment.otif_flag, Integer)), 0),
                    func.coalesce(func.sum(FactOrderFulfillment.lines_requested), 0),
                    func.coalesce(func.sum(FactOrderFulfillment.lines_filled_in_full), 0),
                    func.coalesce(func.sum(FactOrderFulfillment.order_value_vnd), 0),
                ).where(
                    FactOrderFulfillment.warehouse_id == wh.id,
                    FactOrderFulfillment.order_status == "DISPATCHED",
                    FactOrderFulfillment.dispatched_date >= start_90,
                    FactOrderFulfillment.dispatched_date <= target_date,
                )
            )
        ).one()
        disp_cnt = int(ful_rows[0] or 0)
        otif_cnt = int(ful_rows[1] or 0)
        l_req = int(ful_rows[2] or 0)
        l_full = int(ful_rows[3] or 0)
        otif_pct = Decimal(f"{(otif_cnt / disp_cnt) * 100.0:.2f}") if disp_cnt > 0 else None
        fill_pct = Decimal(f"{(l_full / l_req) * 100.0:.2f}") if l_req > 0 else None

        # QC Pass Rate
        qc_total = int(
            await session.scalar(
                select(func.count()).select_from(QualityInspection).where(QualityInspection.warehouse_id == wh.id)
            )
            or 0
        )
        qc_pass = int(
            await session.scalar(
                select(func.count())
                .select_from(QualityInspection)
                .where(
                    QualityInspection.warehouse_id == wh.id,
                    QualityInspection.result.in_(("PASS", "CONDITIONAL_PASS")),
                )
            )
            or 0
        )
        qc_pct = Decimal(f"{(qc_pass / qc_total) * 100.0:.2f}") if qc_total > 0 else None

        # IRA from completed cycle count sessions
        cc_sessions = (
            (
                await session.execute(
                    select(CycleCountSession)
                    .where(CycleCountSession.warehouse_id == wh.id, CycleCountSession.status == "COMPLETED")
                    .options(selectinload(CycleCountSession.lines))
                )
            )
            .scalars()
            .all()
        )
        total_cc_lines = sum(len(s.lines) for s in cc_sessions)
        exact_cc = sum(1 for s in cc_sessions for ln in s.lines if ln.variance_qty == 0)
        tol_cc = sum(
            1
            for s in cc_sessions
            for ln in s.lines
            if ln.variance_qty is not None and ln.system_qty_snapshot > 0 and abs(ln.variance_qty) / ln.system_qty_snapshot <= Decimal("0.01")
        )
        ira_exact = Decimal(f"{(exact_cc / total_cc_lines) * 100.0:.2f}") if total_cc_lines > 0 else None
        ira_tol = Decimal(f"{(tol_cc / total_cc_lines) * 100.0:.2f}") if total_cc_lines > 0 else None

        # Picking productivity
        pt_rows = (
            await session.execute(
                select(PickTask.started_at, PickTask.completed_at)
                .join(OutboundOrder, OutboundOrder.id == PickTask.outbound_order_id)
                .where(
                    OutboundOrder.warehouse_id == wh.id,
                    PickTask.status.in_(("COMPLETED", "SHORT_PICKED")),
                    PickTask.completed_at.is_not(None),
                )
            )
        ).all()
        picks_completed = len(pt_rows)
        total_pick_hrs = sum(
            max(0.01, (c - s).total_seconds() / 3600.0) for s, c in pt_rows if s is not None and c is not None and c >= s
        )
        picks_per_hr = Decimal(f"{picks_completed / total_pick_hrs:.2f}") if total_pick_hrs > 0 else None

        # Avg dock-to-stock hours
        avg_dts_raw = await session.scalar(
            select(func.avg(FactReceivingQc.dock_to_stock_hours)).where(
                FactReceivingQc.warehouse_id == wh.id, FactReceivingQc.dock_to_stock_hours.is_not(None)
            )
        )
        avg_dts = Decimal(f"{float(avg_dts_raw):.2f}") if avg_dts_raw is not None else None

        # Turnover & DIO over 90d window using actual dispatched COGS & avg snapshot valuation
        cogs_90 = Decimal(
            await session.scalar(
                select(func.coalesce(func.sum(OutboundOrderItem.picked_qty * func.coalesce(Batch.unit_cost, Product.standard_cost)), 0))
                .select_from(OutboundOrderItem)
                .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
                .join(Product, Product.id == OutboundOrderItem.product_id)
                .outerjoin(Batch, Batch.id == OutboundOrderItem.batch_id)
                .where(
                    OutboundOrder.warehouse_id == wh.id,
                    OutboundOrder.status == "DISPATCHED",
                    OutboundOrder.dispatched_at >= datetime.combine(start_90, datetime.min.time(), tzinfo=UTC),
                    OutboundOrder.dispatched_at <= datetime.combine(target_date, datetime.max.time(), tzinfo=UTC),
                )
            )
            or 0
        )
        snap_daily_vals = (
            await session.execute(
                select(
                    FactInventoryDailySnapshot.snapshot_date,
                    func.coalesce(func.sum(FactInventoryDailySnapshot.inventory_value_vnd), 0),
                )
                .where(
                    FactInventoryDailySnapshot.warehouse_id == wh.id,
                    FactInventoryDailySnapshot.snapshot_date >= start_90,
                    FactInventoryDailySnapshot.snapshot_date <= target_date,
                )
                .group_by(FactInventoryDailySnapshot.snapshot_date)
            )
        ).all()
        avg_inv_val = (
            (sum((Decimal(v) for _, v in snap_daily_vals), Decimal("0")) / Decimal(len(snap_daily_vals)))
            if snap_daily_vals
            else tot_val
        )
        turnover, dio = compute_turnover_and_dio(
            cogs_window_vnd=cogs_90, avg_inventory_value_vnd=avg_inv_val, window_days=90
        )

        # Open high/critical alerts
        open_crit = int(
            await session.scalar(
                select(func.count())
                .select_from(Alert)
                .where(
                    Alert.status.in_(("OPEN", "ACKNOWLEDGED")),
                    Alert.severity.in_(("HIGH", "CRITICAL")),
                    (Alert.warehouse_id == wh.id) | (Alert.warehouse_id.is_(None)),
                )
            )
            or 0
        )

        records.append(
            {
                "kpi_date": target_date,
                "warehouse_id": wh.id,
                "total_on_hand": tot_oh,
                "total_available": tot_av,
                "total_value_vnd": tot_val,
                "occupancy_pct": occ_pct,
                "inbound_units": inb_units,
                "outbound_units": out_units,
                "otif_pct": otif_pct,
                "line_fill_rate_pct": fill_pct,
                "qc_pass_rate_pct": qc_pct,
                "ira_exact_pct": ira_exact,
                "ira_tolerance_pct": ira_tol,
                "picks_completed": picks_completed,
                "picks_per_hour": picks_per_hr,
                "avg_dock_to_stock_hours": avg_dts,
                "turnover_annualized": turnover,
                "dio_days": dio,
                "expiry_exposure_30d_vnd": exp30_val,
                "expiry_waste_vnd": exp_val,
                "open_critical_alerts": open_crit,
            }
        )

    ins = pg_insert(FactDailyWarehouseKpi).values(records)
    ins = ins.on_conflict_do_update(
        index_elements=["kpi_date", "warehouse_id"],
        set_={
            "total_on_hand": ins.excluded.total_on_hand,
            "total_available": ins.excluded.total_available,
            "total_value_vnd": ins.excluded.total_value_vnd,
            "occupancy_pct": ins.excluded.occupancy_pct,
            "inbound_units": ins.excluded.inbound_units,
            "outbound_units": ins.excluded.outbound_units,
            "otif_pct": ins.excluded.otif_pct,
            "line_fill_rate_pct": ins.excluded.line_fill_rate_pct,
            "qc_pass_rate_pct": ins.excluded.qc_pass_rate_pct,
            "ira_exact_pct": ins.excluded.ira_exact_pct,
            "ira_tolerance_pct": ins.excluded.ira_tolerance_pct,
            "picks_completed": ins.excluded.picks_completed,
            "picks_per_hour": ins.excluded.picks_per_hour,
            "avg_dock_to_stock_hours": ins.excluded.avg_dock_to_stock_hours,
            "turnover_annualized": ins.excluded.turnover_annualized,
            "dio_days": ins.excluded.dio_days,
            "expiry_exposure_30d_vnd": ins.excluded.expiry_exposure_30d_vnd,
            "expiry_waste_vnd": ins.excluded.expiry_waste_vnd,
            "open_critical_alerts": ins.excluded.open_critical_alerts,
        },
    )
    await session.execute(ins)
    await session.flush()
    return {"kpi_date": target_date.isoformat(), "kpi_rows": len(records)}


# ==============================================================================
# 6. 90-DAY HISTORICAL BACKFILL (FOR IMMEDIATE TREND & TURNOVER CHARTS)
# ==============================================================================


async def backfill_historical_analytics(session: AsyncSession, *, days: int = 90) -> dict[str, Any]:
    """Run incremental ELT + reconstruct historical daily snapshots & KPIs for the past N days."""
    today = date.today()
    mov_res = await run_incremental_movements_etl(session)
    ful_res = await run_order_fulfillment_etl(session)
    rec_res = await run_receiving_qc_etl(session)
    bat_res = await run_batch_lifecycle_etl(session)
    snap_today = await run_daily_inventory_snapshot(session, snapshot_date=today)

    # Reconstruct past (days - 1) days walking backward from today's snapshot using inbound/outbound dates
    live_rows = (
        await session.execute(
            select(
                FactInventoryDailySnapshot.warehouse_id,
                FactInventoryDailySnapshot.product_id,
                FactInventoryDailySnapshot.batch_status,
                FactInventoryDailySnapshot.qty_on_hand,
                FactInventoryDailySnapshot.qty_reserved,
                FactInventoryDailySnapshot.qty_quarantined,
                FactInventoryDailySnapshot.qty_available,
                FactInventoryDailySnapshot.inventory_value_vnd,
                FactInventoryDailySnapshot.occupied_bins,
                FactInventoryDailySnapshot.avg_age_days,
                FactInventoryDailySnapshot.expiring_30d_qty,
                FactInventoryDailySnapshot.expiring_30d_value_vnd,
                FactInventoryDailySnapshot.expired_qty,
                FactInventoryDailySnapshot.expired_value_vnd,
            ).where(FactInventoryDailySnapshot.snapshot_date == today)
        )
    ).all()

    # Daily net delta per (date, wh, prod): +received - dispatched
    start_dt = today - timedelta(days=days - 1)
    inb_daily = (
        await session.execute(
            select(
                FactReceivingQc.received_date,
                FactReceivingQc.warehouse_id,
                FactReceivingQc.product_id,
                func.coalesce(func.sum(FactReceivingQc.accepted_qty), 0),
            )
            .where(FactReceivingQc.received_date.is_not(None), FactReceivingQc.received_date >= start_dt)
            .group_by(FactReceivingQc.received_date, FactReceivingQc.warehouse_id, FactReceivingQc.product_id)
        )
    ).all()
    out_daily = (
        await session.execute(
            select(
                func.date(OutboundOrder.dispatched_at),
                OutboundOrder.warehouse_id,
                OutboundOrderItem.product_id,
                func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0),
            )
            .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
            .where(
                OutboundOrder.status == "DISPATCHED",
                OutboundOrder.dispatched_at.is_not(None),
                func.date(OutboundOrder.dispatched_at) >= start_dt,
            )
            .group_by(func.date(OutboundOrder.dispatched_at), OutboundOrder.warehouse_id, OutboundOrderItem.product_id)
        )
    ).all()

    net_delta: dict[tuple[date, uuid.UUID, uuid.UUID], Decimal] = defaultdict(Decimal)
    inb_by_day_wh: dict[tuple[date, uuid.UUID], Decimal] = defaultdict(Decimal)
    out_by_day_wh: dict[tuple[date, uuid.UUID], Decimal] = defaultdict(Decimal)
    for dt_v, wh_id, pid, q in inb_daily:
        if dt_v:
            net_delta[(dt_v, wh_id, pid)] += Decimal(q)
            inb_by_day_wh[(dt_v, wh_id)] += Decimal(q)
    for dt_v, wh_id, pid, q in out_daily:
        if dt_v:
            net_delta[(dt_v, wh_id, pid)] -= Decimal(q)
            out_by_day_wh[(dt_v, wh_id)] += Decimal(q)

    # Walk backward from today-1 down to start_dt
    running_qty: dict[tuple[uuid.UUID, uuid.UUID, str], Decimal] = {}
    unit_cost_est: dict[tuple[uuid.UUID, uuid.UUID, str], Decimal] = {}
    base_meta: dict[tuple[uuid.UUID, uuid.UUID, str], tuple[Any, ...]] = {}
    for row in live_rows:
        k = (row[0], row[1], row[2])
        oh = Decimal(row[3])
        val = Decimal(row[7])
        running_qty[k] = oh
        unit_cost_est[k] = (val / oh) if oh > 0 else Decimal("0")
        base_meta[k] = tuple(row)

    hist_snaps: list[dict[str, Any]] = []
    # Keep track of daily warehouse totals for historical KPI table
    wh_day_totals: dict[tuple[date, uuid.UUID], dict[str, Decimal]] = defaultdict(
        lambda: {"oh": Decimal("0"), "av": Decimal("0"), "val": Decimal("0"), "exp30": Decimal("0"), "exp": Decimal("0")}
    )

    for offset in range(1, days):
        d = today - timedelta(days=offset)
        next_d = d + timedelta(days=1)
        for k, meta_row in base_meta.items():
            wh_id, pid, b_st = k
            # Only reverse deltas onto RELEASED bucket (or primary bucket) to avoid duplicating across statuses
            if b_st == "RELEASED":
                delta_next = net_delta.get((next_d, wh_id, pid), Decimal("0"))
                running_qty[k] = max(Decimal("0"), running_qty[k] - delta_next)
            q = running_qty[k]
            if q <= 0:
                continue
            v = (q * unit_cost_est[k]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ratio = (q / Decimal(meta_row[3])) if Decimal(meta_row[3]) > 0 else Decimal("0")
            q_res = (Decimal(meta_row[4]) * ratio).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            q_qua = (Decimal(meta_row[5]) * ratio).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            q_av = max(Decimal("0"), q - q_res - q_qua)
            hist_snaps.append(
                {
                    "snapshot_date": d,
                    "warehouse_id": wh_id,
                    "product_id": pid,
                    "batch_status": b_st,
                    "qty_on_hand": q,
                    "qty_reserved": q_res,
                    "qty_quarantined": q_qua,
                    "qty_available": q_av,
                    "inventory_value_vnd": v,
                    "occupied_bins": int(meta_row[8]),
                    "avg_age_days": max(Decimal("0"), Decimal(meta_row[9]) - Decimal(offset)),
                    "expiring_30d_qty": Decimal(meta_row[10]),
                    "expiring_30d_value_vnd": Decimal(meta_row[11]),
                    "expired_qty": Decimal(meta_row[12]),
                    "expired_value_vnd": Decimal(meta_row[13]),
                }
            )
            agg = wh_day_totals[(d, wh_id)]
            agg["oh"] += q
            agg["av"] += q_av
            agg["val"] += v
            agg["exp30"] += Decimal(meta_row[11])
            agg["exp"] += Decimal(meta_row[13])

    # Batch insert historical snapshots in chunks
    for i in range(0, len(hist_snaps), 500):
        chunk = hist_snaps[i : i + 500]
        ins = pg_insert(FactInventoryDailySnapshot).values(chunk)
        ins = ins.on_conflict_do_update(
            index_elements=["snapshot_date", "warehouse_id", "product_id", "batch_status"],
            set_={"qty_on_hand": ins.excluded.qty_on_hand, "inventory_value_vnd": ins.excluded.inventory_value_vnd},
        )
        await session.execute(ins)

    # Seed historical fact_daily_warehouse_kpis rows so trend charts show full 90-day trajectory
    hist_kpis: list[dict[str, Any]] = []
    for (d, wh_id), agg in wh_day_totals.items():
        hist_kpis.append(
            {
                "kpi_date": d,
                "warehouse_id": wh_id,
                "total_on_hand": agg["oh"],
                "total_available": agg["av"],
                "total_value_vnd": agg["val"],
                "occupancy_pct": Decimal("0.00"),
                "inbound_units": inb_by_day_wh.get((d, wh_id), Decimal("0")),
                "outbound_units": out_by_day_wh.get((d, wh_id), Decimal("0")),
                "expiry_exposure_30d_vnd": agg["exp30"],
                "expiry_waste_vnd": agg["exp"],
                "open_critical_alerts": 0,
            }
        )
    if hist_kpis:
        ins_k = pg_insert(FactDailyWarehouseKpi).values(hist_kpis)
        ins_k = ins_k.on_conflict_do_update(
            index_elements=["kpi_date", "warehouse_id"],
            set_={
                "total_on_hand": ins_k.excluded.total_on_hand,
                "total_available": ins_k.excluded.total_available,
                "total_value_vnd": ins_k.excluded.total_value_vnd,
                "inbound_units": ins_k.excluded.inbound_units,
                "outbound_units": ins_k.excluded.outbound_units,
            },
        )
        await session.execute(ins_k)

    marts_res = await run_abc_xyz_and_aging_marts(session, as_of_date=today)
    kpi_today = await run_daily_warehouse_kpis(session, kpi_date=today)
    return {
        "records_processed": (
            mov_res["rows_upserted"]
            + ful_res["orders_processed"]
            + rec_res["items_processed"]
            + bat_res["batches_processed"]
            + snap_today["rows_upserted"]
            + len(hist_snaps)
            + marts_res["abc_xyz_rows"]
        ),
        "days_backfilled": days,
        "movements": mov_res,
        "fulfillment": ful_res,
        "receiving": rec_res,
        "batch_lifecycle": bat_res,
        "marts": marts_res,
        "today_kpis": kpi_today,
    }


# ==============================================================================
# 7. AUTOMATED HOURLY BR-10 BATCH EXPIRY SCANNER
# ==============================================================================


async def run_auto_expire_batches(session: AsyncSession) -> dict[str, Any]:
    """BR-10: Automatically mark RELEASED batches with expiry_date <= today as EXPIRED & quarantine stock."""
    today = date.today()
    expired_batches = (
        (
            await session.execute(
                select(Batch)
                .where(Batch.status == "RELEASED", Batch.expiry_date.is_not(None), Batch.expiry_date <= today)
                .order_by(Batch.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    if not expired_batches:
        return {"records_processed": 0, "expired_batches": 0, "quarantined_qty": "0"}

    batch_ids = [b.id for b in expired_batches]
    stk_pairs = (
        await session.execute(
            select(InventoryStock.bin_id, InventoryStock.batch_id).where(
                InventoryStock.batch_id.in_(batch_ids), InventoryStock.qty_on_hand > 0
            )
        )
    ).all()
    locked_stocks = await lock_stocks_canonical(session, [(bid, btid) for bid, btid in stk_pairs])

    total_q = Decimal("0")
    now = datetime.now(UTC)
    for b in expired_batches:
        b.status = "EXPIRED"
        wh_id: uuid.UUID | None = None
        for (bin_id, btid), stk in locked_stocks.items():
            if btid != b.id:
                continue
            wh_id = stk.warehouse_id
            avail = stk.qty_available
            if avail > 0:
                stk.qty_quarantined += avail
                stk.last_movement_at = now
                total_q += avail
            session.add(
                BatchEvent(
                    batch_id=b.id,
                    event_type="QUARANTINED",
                    from_bin_id=bin_id,
                    to_bin_id=bin_id,
                    quantity_delta=Decimal("0"),
                    reference_type="SYSTEM_EXPIRY",
                    actor_id=b.created_by,
                    event_metadata={"reason": "Auto-expired by wms_worker (BR-10)", "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None},
                    occurred_at=now,
                )
            )
        await upsert_active_alert(
            session,
            alert_code=f"ALT-EXP-{b.batch_code[-8:]}",
            alert_type="EXPIRY",
            severity="HIGH",
            warehouse_id=wh_id,
            product_id=b.product_id,
            batch_id=b.id,
            title=f"Lô {b.batch_code} đã hết hạn và bị cách ly tự động (BR-10)",
            message=f"Hệ thống tự động khóa xuất và cách ly lô hết hạn ngày {b.expiry_date}.",
            target_role_code="QC_INSPECTOR",
        )

    await session.flush()
    return {
        "records_processed": len(expired_batches),
        "expired_batches": len(expired_batches),
        "quarantined_qty": str(total_q),
    }


# ==============================================================================
# 8. AUTOMATED 8-CHECK DATA QUALITY SUITE (analytics.data_quality_results)
# ==============================================================================


async def run_data_quality_checks(session: AsyncSession) -> dict[str, Any]:
    """Run all 8 automated Data Quality checks, persist results, and raise alerts on CRITICAL/HIGH FAIL."""
    run_id = uuid.uuid4()
    now = datetime.now(UTC)
    today = date.today()
    results: list[dict[str, Any]] = []

    async def _record(
        name: str,
        severity: str,
        status: str,
        expected: str,
        actual: str,
        discrepancy_count: int,
        details: dict[str, Any] | None = None,
    ) -> None:
        row = DataQualityResult(
            run_id=run_id,
            check_name=name,
            severity=severity,
            status=status,
            expected_metric=expected,
            actual_metric=actual,
            discrepancy_count=discrepancy_count,
            sample_details_json=details or {},
            checked_at=now,
        )
        session.add(row)
        results.append(
            {
                "check_name": name,
                "severity": severity,
                "status": status,
                "expected_metric": expected,
                "actual_metric": actual,
                "discrepancy_count": discrepancy_count,
                "details": details or {},
            }
        )
        if status == "FAIL" and severity in ("CRITICAL", "HIGH"):
            await upsert_active_alert(
                session,
                alert_code=f"ALT-DQ-{name[:20]}",
                alert_type="SYSTEM",
                severity=severity,
                title=f"Lỗi chất lượng dữ liệu: {name}",
                message=f"Kỳ vọng: {expected} | Thực tế: {actual} (chênh lệch: {discrepancy_count}).",
                target_role_code="SUPER_ADMIN",
            )

    # 1. DQ_STOCK_CONSERVATION (BC03 / BR-22 exact 0.000 conservation)
    tot_inb = Decimal(
        await session.scalar(
            select(func.coalesce(func.sum(InboundOrderItem.accepted_qty), 0))
            .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
            .where(InboundOrder.status.in_(("COMPLETED", "PUTAWAY")))
        )
        or 0
    )
    tot_out = Decimal(
        await session.scalar(
            select(func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0))
            .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
            .where(OutboundOrder.status == "DISPATCHED")
        )
        or 0
    )
    tot_adj = Decimal(
        await session.scalar(
            select(func.coalesce(func.sum(InventoryAdjustment.delta_qty), 0)).where(InventoryAdjustment.status == "APPROVED")
        )
        or 0
    )
    tot_oh = Decimal(await session.scalar(select(func.coalesce(func.sum(InventoryStock.qty_on_hand), 0))) or 0)
    expected_oh = tot_inb - tot_out + tot_adj
    diff = abs(expected_oh - tot_oh)
    await _record(
        "DQ_STOCK_CONSERVATION",
        "CRITICAL",
        "PASS" if diff == Decimal("0") else "FAIL",
        f"on_hand == {expected_oh}",
        f"on_hand == {tot_oh} (diff={diff})",
        0 if diff == Decimal("0") else 1,
        {"inbound": str(tot_inb), "outbound": str(tot_out), "adjustments": str(tot_adj), "actual_on_hand": str(tot_oh)},
    )

    # 2. DQ_STOCK_INVARIANT_NONNEG
    bad_inv = int(
        await session.scalar(
            select(func.count())
            .select_from(InventoryStock)
            .where(
                (InventoryStock.qty_on_hand < 0)
                | (InventoryStock.qty_reserved < 0)
                | (InventoryStock.qty_quarantined < 0)
                | ((InventoryStock.qty_reserved + InventoryStock.qty_quarantined) > InventoryStock.qty_on_hand)
            )
        )
        or 0
    )
    await _record(
        "DQ_STOCK_INVARIANT_NONNEG",
        "CRITICAL",
        "PASS" if bad_inv == 0 else "FAIL",
        "0 negative or over-locked stock rows",
        f"{bad_inv} invalid rows",
        bad_inv,
    )

    # 3. DQ_PICK_TO_OUTBOUND_PARITY
    oo_parity_rows = (
        await session.execute(
            text(
                """
                SELECT o.order_code,
                       COALESCE((SELECT SUM(picked_qty) FROM outbound_order_items WHERE outbound_order_id = o.id), 0) AS item_picked,
                       COALESCE((SELECT SUM(qty_picked) FROM pick_tasks WHERE outbound_order_id = o.id AND status <> 'CANCELLED'), 0) AS task_picked
                FROM outbound_orders o
                WHERE o.status = 'DISPATCHED'
                """
            )
        )
    ).all()
    mismatched_oo = [
        {"order_code": r[0], "item_picked": str(r[1]), "task_picked": str(r[2])}
        for r in oo_parity_rows
        if Decimal(r[1]) != Decimal(r[2])
    ]
    await _record(
        "DQ_PICK_TO_OUTBOUND_PARITY",
        "HIGH",
        "PASS" if not mismatched_oo else "FAIL",
        "0 dispatched orders with pick/item mismatch",
        f"{len(mismatched_oo)} mismatched orders",
        len(mismatched_oo),
        {"samples": mismatched_oo[:10]},
    )

    # 4. DQ_SNAPSHOT_FRESHNESS
    active_wh_with_stock = set(
        (
            await session.execute(
                select(func.distinct(InventoryStock.warehouse_id)).where(InventoryStock.qty_on_hand > 0)
            )
        )
        .scalars()
        .all()
    )
    recent_snap_whs = set(
        (
            await session.execute(
                select(func.distinct(FactInventoryDailySnapshot.warehouse_id)).where(
                    FactInventoryDailySnapshot.snapshot_date >= today - timedelta(days=1)
                )
            )
        )
        .scalars()
        .all()
    )
    missing_whs = active_wh_with_stock - recent_snap_whs
    await _record(
        "DQ_SNAPSHOT_FRESHNESS",
        "HIGH",
        "PASS" if not missing_whs else "FAIL",
        f"{len(active_wh_with_stock)} active warehouses snapshotted",
        f"{len(recent_snap_whs)} snapshotted ({len(missing_whs)} missing)",
        len(missing_whs),
        {"missing_warehouse_ids": [str(w) for w in missing_whs]},
    )

    # 5. DQ_EXPIRED_STILL_RELEASED
    exp_rel = int(
        await session.scalar(
            select(func.count())
            .select_from(Batch)
            .where(Batch.status == "RELEASED", Batch.expiry_date.is_not(None), Batch.expiry_date <= today)
        )
        or 0
    )
    await _record(
        "DQ_EXPIRED_STILL_RELEASED",
        "HIGH",
        "PASS" if exp_rel == 0 else "FAIL",
        "0 expired batches in RELEASED status",
        f"{exp_rel} batches",
        exp_rel,
    )

    # 6. DQ_STALE_OPERATIONAL_STATES
    stale_trf = int(
        await session.scalar(
            select(func.count())
            .select_from(StockTransfer)
            .where(StockTransfer.status == "IN_TRANSIT", StockTransfer.created_at < now - timedelta(days=7))
        )
        or 0
    )
    stale_qc = int(
        await session.scalar(
            select(func.count())
            .select_from(Batch)
            .where(Batch.status == "PENDING_QC", Batch.received_at < now - timedelta(hours=48))
        )
        or 0
    )
    stale_oo = int(
        await session.scalar(
            select(func.count())
            .select_from(OutboundOrder)
            .where(OutboundOrder.status == "ALLOCATED", OutboundOrder.updated_at < now - timedelta(hours=72))
        )
        or 0
    )
    stale_total = stale_trf + stale_qc + stale_oo
    await _record(
        "DQ_STALE_OPERATIONAL_STATES",
        "WARNING",
        "PASS" if stale_total == 0 else "WARN",
        "0 stale IN_TRANSIT / PENDING_QC / ALLOCATED items",
        f"{stale_total} stale items",
        stale_total,
        {"stale_transfers": stale_trf, "stale_pending_qc": stale_qc, "stale_allocated_outbounds": stale_oo},
    )

    # 7. DQ_VALUATION_COMPLETENESS
    zero_cost = int(
        await session.scalar(
            select(func.count(func.distinct(Batch.id)))
            .join(InventoryStock, InventoryStock.batch_id == Batch.id)
            .where(InventoryStock.qty_on_hand > 0, Batch.unit_cost <= 0)
        )
        or 0
    )
    await _record(
        "DQ_VALUATION_COMPLETENESS",
        "WARNING",
        "PASS" if zero_cost == 0 else "WARN",
        "0 active stocked batches with unit_cost <= 0",
        f"{zero_cost} zero-cost batches",
        zero_cost,
    )

    # 8. DQ_ELT_WATERMARK_LAG
    max_ev_seq = int(await session.scalar(select(func.coalesce(func.max(BatchEvent.sequence_no), 0))) or 0)
    wm_mov = await session.get(EtlWatermark, "fact_inventory_movements")
    wm_seq = int(wm_mov.last_sequence_no) if wm_mov else 0
    seq_lag = max(0, max_ev_seq - wm_seq)
    stale_wm = wm_mov is None or wm_mov.last_updated_at is None or (now - wm_mov.last_updated_at) > timedelta(minutes=60)
    lag_ok = seq_lag < 5000 and not stale_wm
    await _record(
        "DQ_ELT_WATERMARK_LAG",
        "HIGH",
        "PASS" if lag_ok else "FAIL",
        "lag < 5000 events and watermark updated < 60m",
        f"lag={seq_lag} events (stale={stale_wm})",
        seq_lag if not lag_ok else 0,
        {"max_batch_event_seq": max_ev_seq, "watermark_seq": wm_seq},
    )

    await session.flush()
    failed = sum(1 for r in results if r["status"] == "FAIL")
    warned = sum(1 for r in results if r["status"] == "WARN")
    return {
        "run_id": str(run_id),
        "records_processed": len(results),
        "passed": len(results) - failed - warned,
        "warned": warned,
        "failed": failed,
        "checks": results,
    }


# ==============================================================================
# COMPOSITE PIPELINE ENTRYPOINTS FOR wms_worker & ADMIN API
# ==============================================================================


async def run_incremental_elt_cycle(session: AsyncSession) -> dict[str, Any]:
    """15-minute micro-batch: Movements -> Fulfillment -> Receiving -> Lifecycle -> Today Snapshot & KPIs."""
    m = await run_incremental_movements_etl(session)
    f = await run_order_fulfillment_etl(session)
    r = await run_receiving_qc_etl(session)
    b = await run_batch_lifecycle_etl(session)
    s = await run_daily_inventory_snapshot(session)
    k = await run_daily_warehouse_kpis(session)
    return {
        "records_processed": (
            m["rows_upserted"]
            + f["orders_processed"]
            + r["items_processed"]
            + b["batches_processed"]
            + s["rows_upserted"]
            + k["kpi_rows"]
        ),
        "movements": m,
        "fulfillment": f,
        "receiving": r,
        "batch_lifecycle": b,
        "snapshot": s,
        "kpis": k,
    }


async def run_nightly_analytics_cycle(session: AsyncSession) -> dict[str, Any]:
    """Nightly 00:15 UTC: Auto-Expire -> Incremental ELT -> ABC-XYZ/Forecast/Aging Marts -> KPIs -> 8 DQ Checks."""
    exp = await run_auto_expire_batches(session)
    inc = await run_incremental_elt_cycle(session)
    marts = await run_abc_xyz_and_aging_marts(session)
    kpi = await run_daily_warehouse_kpis(session)
    dq = await run_data_quality_checks(session)
    return {
        "records_processed": inc["records_processed"] + marts["abc_xyz_rows"] + marts["aging_rows"] + dq["records_processed"],
        "auto_expire": exp,
        "incremental": inc,
        "marts": marts,
        "kpis": kpi,
        "data_quality": {"passed": dq["passed"], "warned": dq["warned"], "failed": dq["failed"]},
    }
