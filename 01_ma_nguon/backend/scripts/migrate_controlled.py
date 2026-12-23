"""Controlled Alembic migration & optional idempotent seeding runner.

Acquires a PostgreSQL session advisory lock so concurrent invocations cannot race.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import subprocess
import sys
import time
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.infrastructure.db.session import async_session_factory
from scripts.seed_data import seed_database

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATION_LOCK_KEY = 84290123
logger = logging.getLogger("wms.migrate")


async def _wait_for_pg(engine: AsyncEngine, timeout_sec: int = 30) -> None:
    deadline = time.monotonic() + timeout_sec
    while True:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return
        except Exception as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"PostgreSQL unreachable after {timeout_sec}s: {exc}") from exc
            logger.info("Waiting for PostgreSQL before controlled migration...")
            await asyncio.sleep(2)


async def run_controlled_migration(*, seed: bool = False) -> None:
    """Apply Alembic upgrade head under PostgreSQL advisory lock, optionally seed."""
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    head_rev = ScriptDirectory.from_config(alembic_cfg).get_current_head()

    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    try:
        await _wait_for_pg(engine)
        async with engine.connect() as lock_conn:
            logger.info("Acquiring PostgreSQL advisory lock (%s)...", MIGRATION_LOCK_KEY)
            await lock_conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK_KEY})
            try:
                has_ver = await lock_conn.scalar(text("SELECT to_regclass('public.alembic_version')"))
                cur_rev = (
                    await lock_conn.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
                    if has_ver
                    else None
                )
                logger.info("Current DB revision=%r, target Alembic head=%r", cur_rev, head_rev)
                if cur_rev == head_rev:
                    logger.info("Schema already at Alembic head (%s); skipping DDL upgrade.", head_rev)
                else:
                    alembic_bin = Path(sys.executable).parent / "alembic"
                    subprocess.run([str(alembic_bin), "upgrade", "head"], cwd=str(BACKEND_DIR), check=True)
                    logger.info("Controlled Alembic upgrade head completed.")

                if seed:
                    logger.info("Running idempotent baseline seed_database() under advisory lock...")
                    async with async_session_factory() as session:
                        result = await seed_database(session)
                    logger.info("Database initialization & seed complete: %s", result)
            finally:
                await lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_KEY})
                logger.info("Released PostgreSQL advisory lock.")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlled Alembic migration & optional seed runner.")
    parser.add_argument("--seed", action="store_true", help="Run idempotent seed_data after upgrade head.")
    args = parser.parse_args()
    asyncio.run(run_controlled_migration(seed=args.seed))


if __name__ == "__main__":
    main()

