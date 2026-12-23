"""One-command clean database reset: downgrade base -> upgrade head -> seed_data."""

from __future__ import annotations

import asyncio

from app.infrastructure.db.session import async_session_factory
from scripts.init_db import run_alembic
from scripts.seed_data import seed_database


async def reset_db() -> None:
    """Rebuild schema cleanly and re-seed baseline data."""
    print("[reset_db] Downgrading schema to base...")
    run_alembic("downgrade", "base")
    print("[reset_db] Upgrading schema to head...")
    run_alembic("upgrade", "head")
    print("[reset_db] Seeding fresh demo dataset...")
    async with async_session_factory() as session:
        result = await seed_database(session)
    print(f"[reset_db] Completed cleanly: {result}")


if __name__ == "__main__":
    asyncio.run(reset_db())

