"""Controlled startup readiness guard: ensures PostgreSQL is up and Alembic is at head.

This script NEVER runs automatic migrations on application container boot.
If the schema is missing or behind Alembic head, it exits non-zero with clear instructions.
"""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.logging import setup_logging

BACKEND_DIR = Path(__file__).resolve().parents[1]
logger = logging.getLogger("wms.db_ready")


async def check_once(database_url: str, expected_head: str) -> tuple[bool, str]:
    """Check PostgreSQL connectivity and verify alembic_version == expected_head."""
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            exists = await conn.scalar(text("SELECT to_regclass('public.alembic_version')"))
            if not exists:
                return (
                    False,
                    "Database is reachable but uninitialized (missing alembic_version). "
                    "Run controlled initialization: `docker compose --profile init run --rm db-init` "
                    "or `python -m scripts.migrate_controlled --seed`.",
                )
            current_rev = await conn.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
            if current_rev != expected_head:
                return (
                    False,
                    f"Database schema revision mismatch: current={current_rev!r}, expected={expected_head!r}. "
                    "Run controlled migration: `docker compose --profile ops run --rm db-migrate` "
                    "or `python -m scripts.migrate_controlled`.",
                )
            return True, f"Database ready at Alembic revision {current_rev}."
    except Exception as exc:
        return False, f"PostgreSQL unavailable: {exc}"
    finally:
        await engine.dispose()


async def wait_for_db_ready(wait_seconds: int = 30) -> int:
    """Validate settings and wait for PostgreSQL + schema readiness."""
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    expected_head = ScriptDirectory.from_config(alembic_cfg).get_current_head()
    if not expected_head:
        logger.error("No Alembic head revision found.")
        return 1

    deadline = time.monotonic() + wait_seconds
    last_msg = "Unknown error"
    while time.monotonic() < deadline:
        ok, msg = await check_once(settings.database_url, expected_head)
        last_msg = msg
        if ok:
            logger.info(msg)
            return 0
        if "alembic_version" in msg or "revision mismatch" in msg:
            # DB is already reachable, schema needs explicit human/ops migration.
            logger.error(msg)
            return 1
        logger.warning("Waiting for PostgreSQL... (%s)", msg)
        await asyncio.sleep(2)

    logger.error("Timed out waiting for PostgreSQL readiness: %s", last_msg)
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(wait_for_db_ready()))

