"""CLI helper to backfill 90 days of historical analytics snapshots, marts, KPIs & run 8 DQ checks."""

from __future__ import annotations

import argparse
import asyncio
import json

from app.application.services.analytics_etl_service import (
    backfill_historical_analytics,
    execute_tracked_job,
    run_data_quality_checks,
)
from app.infrastructure.db.session import async_session_factory, engine


async def _run(days: int) -> None:
    async with async_session_factory() as session:
        bf = await execute_tracked_job(
            session,
            job_name="backfill_historical_analytics",
            worker_id="cli-backfill",
            runner=lambda s: backfill_historical_analytics(s, days=days),
        )
        dq = await execute_tracked_job(
            session,
            job_name="data_quality_checks",
            worker_id="cli-backfill",
            runner=run_data_quality_checks,
        )
        print(json.dumps({"backfill": bf, "data_quality": dq}, indent=2, default=str))
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill historical SmartWMS analytics.* snapshots and KPIs")
    parser.add_argument("--days", type=int, default=90, help="Number of historical days to reconstruct (default: 90)")
    args = parser.parse_args()
    asyncio.run(_run(max(1, args.days)))


if __name__ == "__main__":
    main()

