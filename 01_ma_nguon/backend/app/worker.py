"""Lightweight standalone background worker (`python -m app.worker`) for Milestone M2 ELT, DQ & Auto-Expiry.

Reuses the existing backend container image with zero extra broker infrastructure (no Redis/Celery/Kafka).
Uses PostgreSQL session advisory locks (`pg_try_advisory_lock`) for safe single-leader execution across restarts.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import socket
from datetime import UTC, datetime

from app.application.services.analytics_etl_service import (
    backfill_historical_analytics,
    execute_tracked_job,
    run_auto_expire_batches,
    run_data_quality_checks,
    run_incremental_elt_cycle,
    run_nightly_analytics_cycle,
)
from app.application.services.master_service import recalculate_product_abc_classes
from app.application.services.procurement_service import compute_and_persist_supplier_scorecards
from app.application.services.workflow_service import (
    dispatch_pending_notifications,
    evaluate_sla_instances,
    process_due_scheduled_reports,
)
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.infrastructure.db.session import async_session_factory, engine

logger = logging.getLogger("wms.worker")


def _worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


async def run_once(*, backfill_days: int = 0) -> dict[str, list[str]]:
    """Execute a full synchronous worker cycle once, honoring centralized feature flags."""
    wid = _worker_id()
    settings = get_settings()
    executed: list[str] = []
    skipped: list[str] = []

    async with async_session_factory() as session:
        # Always-on Core BR-10 Auto-Expiry check
        await execute_tracked_job(
            session,
            job_name="auto_expire_batches",
            worker_id=wid,
            runner=run_auto_expire_batches,
        )
        executed.append("auto_expire_batches")

        if settings.feature_intelligence:
            if backfill_days > 0:
                res = await execute_tracked_job(
                    session,
                    job_name="backfill_historical_analytics",
                    worker_id=wid,
                    runner=lambda s: backfill_historical_analytics(s, days=backfill_days),
                )
                executed.append("backfill_historical_analytics")
                logger.info("Backfill complete: %s", res.get("status"))
            res_nightly = await execute_tracked_job(
                session,
                job_name="elt_nightly_snapshot_and_marts",
                worker_id=wid,
                runner=run_nightly_analytics_cycle,
            )
            executed.append("elt_nightly_snapshot_and_marts")
            logger.info("Nightly ELT complete: %s", res_nightly.get("status"))
        else:
            if backfill_days > 0:
                skipped.append("backfill_historical_analytics")
            skipped.append("elt_nightly_snapshot_and_marts")
            await execute_tracked_job(
                session,
                job_name="product_abc_recalculate",
                worker_id=wid,
                runner=recalculate_product_abc_classes,
            )
            executed.append("product_abc_recalculate")

        if settings.feature_workflows:
            await execute_tracked_job(
                session,
                job_name="sla_escalation_evaluator",
                worker_id=wid,
                runner=evaluate_sla_instances,
            )
            await execute_tracked_job(
                session,
                job_name="notification_outbox_dispatcher",
                worker_id=wid,
                runner=dispatch_pending_notifications,
            )
            await execute_tracked_job(
                session,
                job_name="scheduled_reports_executor",
                worker_id=wid,
                runner=process_due_scheduled_reports,
            )
            executed.extend(
                [
                    "sla_escalation_evaluator",
                    "notification_outbox_dispatcher",
                    "scheduled_reports_executor",
                ]
            )
        else:
            skipped.extend(
                [
                    "sla_escalation_evaluator",
                    "notification_outbox_dispatcher",
                    "scheduled_reports_executor",
                ]
            )

        if settings.feature_procurement:
            await execute_tracked_job(
                session,
                job_name="supplier_scorecards_refresh",
                worker_id=wid,
                runner=compute_and_persist_supplier_scorecards,
            )
            executed.append("supplier_scorecards_refresh")
        else:
            skipped.append("supplier_scorecards_refresh")

        logger.info("Worker one-shot cycle completed (executed=%s, skipped=%s)", executed, skipped)
    return {"executed": executed, "skipped": skipped}


async def run_loop(*, interval_seconds: int = 900) -> None:
    """Run continuous advisory-locked scheduling loop with graceful SIGTERM/SIGINT shutdown."""
    wid = _worker_id()
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    logger.info("wms_worker starting (worker_id=%s, interval=%ss)", wid, interval_seconds)
    last_nightly_date: str | None = None
    last_expiry_hour: str | None = None

    while not stop_event.is_set():
        now = datetime.now(UTC)
        today_key = now.strftime("%Y-%m-%d")
        hour_key = now.strftime("%Y-%m-%d:%H")

        try:
            settings = get_settings()
            async with async_session_factory() as session:
                # 1. Hourly BR-10 Auto-Expiry check (ALWAYS ON — Core WMS)
                if last_expiry_hour != hour_key:
                    await execute_tracked_job(
                        session,
                        job_name="auto_expire_batches",
                        worker_id=wid,
                        runner=run_auto_expire_batches,
                    )
                    last_expiry_hour = hour_key

                # 2. Nightly 00:15 UTC (or initial bootstrap once per UTC day)
                if last_nightly_date != today_key and (now.hour > 0 or now.minute >= 15 or last_nightly_date is None):
                    if settings.feature_intelligence:
                        await execute_tracked_job(
                            session,
                            job_name="elt_nightly_snapshot_and_marts",
                            worker_id=wid,
                            runner=run_nightly_analytics_cycle,
                        )
                    else:
                        await execute_tracked_job(
                            session,
                            job_name="product_abc_recalculate",
                            worker_id=wid,
                            runner=recalculate_product_abc_classes,
                        )
                    if settings.feature_procurement:
                        await execute_tracked_job(
                            session,
                            job_name="supplier_scorecards_refresh",
                            worker_id=wid,
                            runner=compute_and_persist_supplier_scorecards,
                        )
                    last_nightly_date = today_key
                elif settings.feature_intelligence:
                    # 3. 15-minute incremental micro-batch ELT + lightweight DQ check
                    await execute_tracked_job(
                        session,
                        job_name="elt_incremental_facts",
                        worker_id=wid,
                        runner=run_incremental_elt_cycle,
                    )
                    await execute_tracked_job(
                        session,
                        job_name="data_quality_checks",
                        worker_id=wid,
                        runner=run_data_quality_checks,
                    )

                # 4. M3 Workflow Automation: SLA escalations, Outbox dispatch & Scheduled Reports
                if settings.feature_workflows:
                    await execute_tracked_job(
                        session,
                        job_name="sla_escalation_evaluator",
                        worker_id=wid,
                        runner=evaluate_sla_instances,
                    )
                    await execute_tracked_job(
                        session,
                        job_name="notification_outbox_dispatcher",
                        worker_id=wid,
                        runner=dispatch_pending_notifications,
                    )
                    await execute_tracked_job(
                        session,
                        job_name="scheduled_reports_executor",
                        worker_id=wid,
                        runner=process_due_scheduled_reports,
                    )
        except Exception:
            logger.exception("wms_worker cycle error; will retry next interval")

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except TimeoutError:
            continue

    logger.info("wms_worker received shutdown signal; disposing DB engine...")
    await engine.dispose()
    logger.info("wms_worker stopped cleanly.")


def main() -> None:
    parser = argparse.ArgumentParser(description="SmartWMS 3D Background Worker (ELT, DQ, Auto-Expiry)")
    parser.add_argument("--once", action="store_true", help="Run one full cycle and exit")
    parser.add_argument("--backfill-days", type=int, default=0, help="Run historical snapshot backfill for N days")
    parser.add_argument(
        "--interval",
        type=int,
        default=int(os.getenv("WORKER_INTERVAL_SECONDS", "900")),
        help="Micro-batch polling interval in seconds (default 900 = 15 min)",
    )
    args = parser.parse_args()

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)

    if args.once:
        asyncio.run(run_once(backfill_days=args.backfill_days))
    else:
        asyncio.run(run_loop(interval_seconds=max(30, args.interval)))


if __name__ == "__main__":
    main()

