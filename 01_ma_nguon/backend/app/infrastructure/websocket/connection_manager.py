"""Multi-worker WebSocket connection manager backed by PostgreSQL LISTEN/NOTIFY & DB sequence."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import asyncpg
from fastapi import WebSocket
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.infrastructure.db.models import Warehouse
from app.infrastructure.db.session import async_session_factory

logger = logging.getLogger("wms.ws")
PG_WS_CHANNEL = "wms_events"


def _asyncpg_dsn(sqlalchemy_url: str) -> str:
    return sqlalchemy_url.replace("postgresql+asyncpg://", "postgresql://", 1)


class ConnectionManager:
    """Manages WebSocket rooms across multiple Uvicorn workers via PostgreSQL LISTEN/NOTIFY."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._session_factory = session_factory or async_session_factory
        self._worker_id: str = uuid.uuid4().hex[:12]
        self._warehouse_rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self._alert_sockets: set[WebSocket] = set()
        self._alert_scopes: dict[WebSocket, tuple[bool, set[str]]] = {}
        self._opt_rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self._warehouse_seq: dict[str, int] = defaultdict(int)
        self._pg_conn: asyncpg.Connection | None = None
        self._listener_loop: asyncio.AbstractEventLoop | None = None
        self._pending_tasks: set[asyncio.Task[Any]] = set()

    def current_sequence(self, warehouse_id: uuid.UUID | str) -> int:
        return self._warehouse_seq[str(warehouse_id)]

    def active_connection_count(self) -> int:
        return (
            sum(len(s) for s in self._warehouse_rooms.values())
            + len(self._alert_sockets)
            + sum(len(s) for s in self._opt_rooms.values())
        )

    async def start_pg_listener(self, database_url: str | None = None) -> bool:
        """Start background PostgreSQL LISTEN subscription for multi-worker event fan-out."""
        if self._pg_conn is not None and not self._pg_conn.is_closed():
            return True
        dsn = _asyncpg_dsn(database_url or get_settings().database_url)
        try:
            self._listener_loop = asyncio.get_running_loop()
            self._pg_conn = await asyncpg.connect(dsn, timeout=5)
            await self._pg_conn.add_listener(PG_WS_CHANNEL, self._on_pg_notification)
            logger.info("WebSocket PG LISTEN/NOTIFY active (worker=%s, channel=%s)", self._worker_id, PG_WS_CHANNEL)
            return True
        except Exception as exc:
            logger.warning("WebSocket PG LISTEN/NOTIFY unavailable (fallback to local-only): %s", exc)
            self._pg_conn = None
            return False

    async def stop_pg_listener(self) -> None:
        """Close PostgreSQL LISTEN connection cleanly on shutdown."""
        if self._pg_conn is not None:
            try:
                if not self._pg_conn.is_closed():
                    await self._pg_conn.remove_listener(PG_WS_CHANNEL, self._on_pg_notification)
                    await self._pg_conn.close()
            except Exception as exc:
                logger.debug("Ignoring PG listener close error: %s", exc)
            finally:
                self._pg_conn = None

    def _on_pg_notification(
        self,
        _connection: asyncpg.Connection,
        _pid: int,
        _channel: str,
        payload: str,
    ) -> None:
        """Handle incoming PostgreSQL NOTIFY from peer workers and dispatch to local WS clients."""
        try:
            envelope = json.loads(payload)
        except json.JSONDecodeError:
            return
        if envelope.get("origin") == self._worker_id:
            return
        if self._listener_loop is None or self._listener_loop.is_closed():
            return
        task = self._listener_loop.create_task(self._dispatch_envelope_locally(envelope))
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    async def _dispatch_envelope_locally(self, envelope: dict[str, Any]) -> None:
        kind = envelope.get("kind")
        message = envelope.get("message")
        if not isinstance(message, dict):
            return
        if kind == "warehouse":
            wh_key = str(envelope.get("target", ""))
            seq = message.get("sequence")
            if isinstance(seq, int) and seq > self._warehouse_seq[wh_key]:
                self._warehouse_seq[wh_key] = seq
            await self._send_to_set(self._warehouse_rooms.get(wh_key, set()), message)
        elif kind == "alerts":
            await self._send_alert_to_subscribers(message)
        elif kind == "optimization":
            run_id = str(envelope.get("target", ""))
            await self._send_to_set(self._opt_rooms.get(run_id, set()), message)

    async def _send_to_set(self, sockets: set[WebSocket], message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(sockets):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            sockets.discard(ws)

    async def _publish_pg_notify(
        self,
        *,
        kind: str,
        target: str,
        message: dict[str, Any],
        warehouse_id_for_seq: uuid.UUID | None = None,
    ) -> int | None:
        """Atomically increment warehouse scene_sequence (if provided) and NOTIFY all workers."""
        new_seq: int | None = None
        try:
            async with self._session_factory() as session:
                if warehouse_id_for_seq is not None:
                    seq_val = await session.scalar(
                        update(Warehouse)
                        .where(Warehouse.id == warehouse_id_for_seq)
                        .values(scene_sequence=Warehouse.scene_sequence + 1)
                        .returning(Warehouse.scene_sequence)
                    )
                    if seq_val is not None:
                        new_seq = int(seq_val)
                        message["sequence"] = new_seq
                wire_payload = json.dumps(
                    {"origin": self._worker_id, "kind": kind, "target": target, "message": message},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                # Guard PG NOTIFY 8000-byte payload limit by degrading oversized messages to resync hint
                if len(wire_payload.encode("utf-8")) > 7500 and kind == "warehouse":
                    compact_msg = {
                        "event": message.get("event", "RESYNC_REQUIRED"),
                        "warehouse_id": target,
                        "sequence": message.get("sequence", 0),
                        "timestamp": message.get("timestamp"),
                        "payload": {"requires_full_resync": True},
                    }
                    wire_payload = json.dumps(
                        {"origin": self._worker_id, "kind": kind, "target": target, "message": compact_msg},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                await session.execute(
                    text("SELECT pg_notify(:ch, :payload)"),
                    {"ch": PG_WS_CHANNEL, "payload": wire_payload},
                )
                await session.commit()
        except Exception as exc:
            logger.debug("Skipping PG NOTIFY publish (falling back to local counter): %s", exc)
        return new_seq

    async def connect_warehouse(self, warehouse_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._warehouse_rooms[warehouse_id].add(ws)

    def disconnect_warehouse(self, warehouse_id: str, ws: WebSocket) -> None:
        self._warehouse_rooms[warehouse_id].discard(ws)

    async def broadcast_warehouse(
        self,
        warehouse_id: uuid.UUID | str,
        event_type: str,
        payload: dict[str, Any],
    ) -> int:
        """Broadcast a post-commit 3D Digital Twin event across all workers with monotonic sequence."""
        wh_key = str(warehouse_id)
        try:
            wh_uuid: uuid.UUID | None = warehouse_id if isinstance(warehouse_id, uuid.UUID) else uuid.UUID(wh_key)
        except ValueError:
            wh_uuid = None

        fallback_seq = self._warehouse_seq[wh_key] + 1
        message: dict[str, Any] = {
            "event": event_type,
            "warehouse_id": wh_key,
            "sequence": fallback_seq,
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "payload": payload,
        }
        db_seq = await self._publish_pg_notify(
            kind="warehouse",
            target=wh_key,
            message=message,
            warehouse_id_for_seq=wh_uuid,
        )
        seq = db_seq if db_seq is not None else fallback_seq
        message["sequence"] = seq
        if seq > self._warehouse_seq[wh_key]:
            self._warehouse_seq[wh_key] = seq
        await self._send_to_set(self._warehouse_rooms.get(wh_key, set()), message)
        return seq

    async def _send_alert_to_subscribers(self, message: dict[str, Any]) -> None:
        payload = message.get("payload")
        wh_id = payload.get("warehouse_id") if isinstance(payload, dict) else None
        target_wh = str(wh_id) if wh_id else None
        dead: list[WebSocket] = []
        for ws in list(self._alert_sockets):
            if target_wh is not None:
                has_global, allowed_whs = self._alert_scopes.get(ws, (True, set()))
                if not has_global and target_wh not in allowed_whs:
                    continue
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect_alerts(ws)

    async def connect_alerts(
        self,
        ws: WebSocket,
        *,
        has_global_scope: bool = True,
        warehouse_ids: set[uuid.UUID] | None = None,
    ) -> None:
        await ws.accept()
        self._alert_sockets.add(ws)
        self._alert_scopes[ws] = (has_global_scope, {str(w) for w in (warehouse_ids or set())})

    def disconnect_alerts(self, ws: WebSocket) -> None:
        self._alert_sockets.discard(ws)
        self._alert_scopes.pop(ws, None)

    async def broadcast_alert(self, payload: dict[str, Any]) -> None:
        message = {
            "event": "ALERT_CREATED",
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "payload": payload,
        }
        await self._publish_pg_notify(kind="alerts", target="alerts", message=message)
        await self._send_alert_to_subscribers(message)

    async def connect_optimization(self, run_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._opt_rooms[run_id].add(ws)

    def disconnect_optimization(self, run_id: str, ws: WebSocket) -> None:
        self._opt_rooms[run_id].discard(ws)

    async def broadcast_optimization(self, run_id: str, payload: dict[str, Any]) -> None:
        await self._publish_pg_notify(kind="optimization", target=run_id, message=payload)
        await self._send_to_set(self._opt_rooms.get(run_id, set()), payload)


ws_manager = ConnectionManager()
