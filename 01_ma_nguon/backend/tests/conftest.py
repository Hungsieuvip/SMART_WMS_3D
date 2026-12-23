"""Pytest fixtures for PostgreSQL database & FastAPI integration tests on wms_test_db."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api import ws as ws_mod
from app.core.config import get_settings
from app.core.rate_limit import reset_all_rate_limiters
from app.infrastructure.db.session import create_engine_from_url, get_async_session
from app.infrastructure.email import dev_email_sink
from app.main import app
from scripts.seed_data import seed_database

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _run_alembic_on_test_db(*args: str) -> None:
    """Run Alembic commands targeting TEST_DATABASE_URL."""
    settings = get_settings()
    alembic_bin = Path(sys.executable).parent / "alembic"
    env = os.environ.copy()
    env["DATABASE_URL"] = settings.test_database_url
    subprocess.run(
        [str(alembic_bin), "-x", f"url={settings.test_database_url}", *args],
        cwd=str(BACKEND_DIR),
        env=env,
        check=True,
    )


@pytest.fixture(scope="session")
def migrated_test_db() -> str:
    """Reset and migrate wms_test_db once per test session."""
    settings = get_settings()
    _run_alembic_on_test_db("downgrade", "base")
    _run_alembic_on_test_db("upgrade", "head")
    return settings.test_database_url


@pytest_asyncio.fixture(scope="session")
async def test_engine(migrated_test_db: str) -> AsyncIterator[AsyncEngine]:
    """Provide an AsyncEngine bound to wms_test_db and seed baseline data once."""
    engine = create_engine_from_url(migrated_test_db)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        await seed_database(session)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(test_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Provide an isolated AsyncSession wrapped in a SAVEPOINT rollback per test."""
    async with test_engine.connect() as conn:
        trans = await conn.begin()
        factory = async_sessionmaker(
            bind=conn,
            class_=AsyncSession,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        async with factory() as session:
            yield session
        await trans.rollback()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    """FastAPI AsyncClient bound to the SAVEPOINT-isolated db_session."""

    async def _override_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    @asynccontextmanager
    async def _override_ws_session_factory() -> AsyncIterator[AsyncSession]:
        yield db_session

    reset_all_rate_limiters()
    dev_email_sink.clear()
    orig_ws_factory = ws_mod.async_session_factory
    orig_ws_override = ws_mod._ws_session_override
    ws_mod.async_session_factory = _override_ws_session_factory  # type: ignore[assignment]
    ws_mod._ws_session_override = _override_ws_session_factory
    app.dependency_overrides[get_async_session] = _override_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
    dev_email_sink.clear()
    ws_mod._ws_session_override = orig_ws_override
    ws_mod.async_session_factory = orig_ws_factory
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers(
    client: httpx.AsyncClient,
) -> Callable[[str, str], Coroutine[Any, Any, dict[str, str]]]:
    """Return an async helper that logs in as a seeded user and returns Bearer headers."""

    async def _login(username: str, password: str = "Password123!") -> dict[str, str]:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
        assert resp.status_code == 200, f"Login failed for {username}: {resp.text}"
        token = resp.json()["data"]["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _login
