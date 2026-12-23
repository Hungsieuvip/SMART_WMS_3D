"""Database initialization script: runs Alembic upgrade head + idempotent seed."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

from app.infrastructure.db.session import async_session_factory
from scripts.seed_data import seed_database

BACKEND_DIR = Path(__file__).resolve().parents[1]


def run_alembic(*args: str) -> None:
    """Invoke Alembic CLI from backend directory."""
    alembic_bin = Path(sys.executable).parent / "alembic"
    cmd = [str(alembic_bin), *args]
    subprocess.run(cmd, cwd=str(BACKEND_DIR), check=True)


async def init_db() -> None:
    """Apply latest migrations and seed realistic demo data."""
    print("[init_db] Applying Alembic migrations (upgrade head)...")
    run_alembic("upgrade", "head")
    print("[init_db] Running idempotent seed_data...")
    async with async_session_factory() as session:
        result = await seed_database(session)
    print(f"[init_db] Done: {result}")


if __name__ == "__main__":
    asyncio.run(init_db())

