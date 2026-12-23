"""Lightweight in-process TTL cache for read-heavy SystemSettings (zero Redis dependency)."""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.models import SystemSetting


class SettingsTTLCache:
    """Thread/async-safe simple TTL cache with immediate key invalidation on writes."""

    def __init__(self, ttl_seconds: float = 30.0) -> None:
        self._ttl = ttl_seconds
        self._store: dict[str, tuple[float, Any]] = {}

    def get_cached(self, key: str) -> tuple[bool, Any]:
        entry = self._store.get(key)
        if entry is None:
            return False, None
        expires_at, val = entry
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return False, None
        return True, val

    def set(self, key: str, value: Any) -> None:
        self._store[key] = (time.monotonic() + self._ttl, value)

    def invalidate(self, key: str | None = None) -> None:
        if key is None:
            self._store.clear()
        else:
            self._store.pop(key, None)

    async def get_value(self, session: AsyncSession, key: str, default: Any = None) -> Any:
        hit, val = self.get_cached(key)
        if hit:
            return val
        row = await session.get(SystemSetting, key)
        resolved = row.value if row is not None else default
        self.set(key, resolved)
        return resolved


settings_cache = SettingsTTLCache(ttl_seconds=30.0)

