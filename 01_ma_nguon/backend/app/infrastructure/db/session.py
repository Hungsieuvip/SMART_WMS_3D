"""Async SQLAlchemy engine and session factory."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


def create_engine_from_url(database_url: str | None = None, echo: bool = False) -> AsyncEngine:
    """Build an AsyncEngine configured with PostgreSQL timeouts and pool pre-ping."""
    settings = get_settings()
    url = database_url or settings.database_url
    return create_async_engine(
        url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        connect_args={
            "server_settings": {
                "timezone": "UTC",
                "lock_timeout": f"{settings.db_lock_timeout_ms}ms",
                "statement_timeout": f"{settings.db_statement_timeout_ms}ms",
            }
        },
    )


engine: AsyncEngine = create_engine_from_url()

async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_async_session() -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession for dependency injection."""
    async with async_session_factory() as session:
        yield session
