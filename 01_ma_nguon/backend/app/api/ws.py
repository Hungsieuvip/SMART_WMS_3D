"""WebSocket endpoints for 3D Digital Twin, Alerts, and Optimization progress (Zero-Trust RBAC + Scope)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import (
    CurrentUser,
    authenticate_raw_token,
    build_current_user,
    load_user_with_rbac_and_scope,
)
from app.core.config import get_settings
from app.core.feature_flags import is_feature_enabled
from app.domain.exceptions import AppException, UnauthorizedException
from app.infrastructure.db.models import OptimizationRun, UserSession
from app.infrastructure.db.session import async_session_factory
from app.infrastructure.security.jwt_provider import decode_ws_ticket
from app.infrastructure.websocket.connection_manager import ws_manager

ws_router = APIRouter()
_MAX_INCOMING_FRAME_BYTES = 4096
_ws_session_override: Callable[[], AbstractAsyncContextManager[AsyncSession]] | None = None


@asynccontextmanager
async def _open_ws_session() -> AsyncIterator[AsyncSession]:
    if _ws_session_override is not None:
        async with _ws_session_override() as session:
            yield session
    else:
        async with async_session_factory() as session:
            yield session


async def _authenticate_ws_ticket(ticket: str, *, expected_channel: str) -> CurrentUser:
    """Validate short-lived channel-scoped WS ticket against DB is_active, token_version, session & scope."""
    payload = decode_ws_ticket(ticket, expected_channel=expected_channel)
    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise UnauthorizedException("Ticket sub không hợp lệ.", code="WS_TICKET_INVALID") from exc

    sid: uuid.UUID | None = None
    if payload.get("sid"):
        try:
            sid = uuid.UUID(str(payload["sid"]))
        except ValueError as exc:
            raise UnauthorizedException("Ticket sid không hợp lệ.", code="WS_TICKET_INVALID") from exc

    async with _open_ws_session() as session:
        user = await load_user_with_rbac_and_scope(session, user_id)
        if user is None or not user.is_active or int(payload.get("tv", -1)) != user.token_version:
            raise UnauthorizedException("Phiên WebSocket đã bị thu hồi.", code="TOKEN_REVOKED")
        if sid is not None:
            now = datetime.now(UTC)
            sess = await session.scalar(
                select(UserSession)
                .where(UserSession.id == sid, UserSession.user_id == user.id)
                .execution_options(populate_existing=True)
            )
            if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
                raise UnauthorizedException("Phiên WebSocket đã bị thu hồi.", code="TOKEN_REVOKED")
        return build_current_user(user, current_session_id=sid)


async def _authenticate_ws_user(
    websocket: WebSocket,
    *,
    required_permission: str,
    expected_channel: str = "*",
    warehouse_id: uuid.UUID | None = None,
    optimization_run_id: uuid.UUID | None = None,
    optimization_run_invalid: bool = False,
) -> CurrentUser | None:
    """Validate short-lived WS ticket, query token, or HttpOnly cookie, DB status, RBAC & warehouse scope."""
    settings = get_settings()
    ticket = websocket.query_params.get("ticket")
    cookies = getattr(websocket, "cookies", None) or {}
    token = websocket.query_params.get("token") or cookies.get(settings.access_cookie_name)
    if not ticket and not token:
        await websocket.close(code=4401)
        return None
    try:
        if ticket:
            user = await _authenticate_ws_ticket(ticket, expected_channel=expected_channel)
        else:
            assert token is not None
            async with _open_ws_session() as session:
                user = await authenticate_raw_token(session, token)
    except AppException:
        await websocket.close(code=4401)
        return None

    if user.must_change_password or required_permission not in user.permissions:
        await websocket.close(code=4403)
        return None

    if warehouse_id is not None and not user.has_global_warehouse_scope and warehouse_id not in user.warehouse_ids:
        await websocket.close(code=4403)
        return None

    if optimization_run_invalid and not user.has_global_warehouse_scope:
        await websocket.close(code=4403)
        return None

    if optimization_run_id is not None and not user.has_global_warehouse_scope:
        async with _open_ws_session() as session:
            run = await session.get(OptimizationRun, optimization_run_id)
            if run is None or run.warehouse_id not in user.warehouse_ids:
                await websocket.close(code=4403)
                return None

    return user


async def _authenticate_ws(
    websocket: WebSocket,
    *,
    required_permission: str,
    expected_channel: str = "*",
    warehouse_id: uuid.UUID | None = None,
    optimization_run_id: uuid.UUID | None = None,
    optimization_run_invalid: bool = False,
) -> bool:
    return (
        await _authenticate_ws_user(
            websocket,
            required_permission=required_permission,
            expected_channel=expected_channel,
            warehouse_id=warehouse_id,
            optimization_run_id=optimization_run_id,
            optimization_run_invalid=optimization_run_invalid,
        )
        is not None
    )


async def _keepalive_loop(websocket: WebSocket) -> None:
    """Drain client frames safely with size limit and ping/pong keepalive."""
    while True:
        msg = await websocket.receive_text()
        if len(msg.encode("utf-8")) > _MAX_INCOMING_FRAME_BYTES:
            await websocket.close(code=1009)
            return
        if msg.strip().lower() == "ping":
            await websocket.send_json({"event": "PONG"})


@ws_router.websocket("/ws/warehouse/{warehouse_id}")
async def warehouse_twin_ws(websocket: WebSocket, warehouse_id: str) -> None:
    try:
        wh_uuid = uuid.UUID(warehouse_id)
    except ValueError:
        await websocket.close(code=4403)
        return

    if not await _authenticate_ws(
        websocket,
        required_permission="digital_twin:read",
        expected_channel=f"warehouse:{warehouse_id}",
        warehouse_id=wh_uuid,
    ):
        return
    await ws_manager.connect_warehouse(warehouse_id, websocket)
    try:
        await _keepalive_loop(websocket)
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect_warehouse(warehouse_id, websocket)


@ws_router.websocket("/ws/alerts")
async def alerts_ws(websocket: WebSocket) -> None:
    user = await _authenticate_ws_user(
        websocket,
        required_permission="alert:read",
        expected_channel="alerts",
    )
    if user is None:
        return
    await ws_manager.connect_alerts(
        websocket,
        has_global_scope=user.has_global_warehouse_scope,
        warehouse_ids=user.warehouse_ids,
    )
    try:
        await _keepalive_loop(websocket)
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect_alerts(websocket)


@ws_router.websocket("/ws/optimization/{run_id}")
async def optimization_ws(websocket: WebSocket, run_id: str) -> None:
    if not is_feature_enabled("FEATURE_OPT_ADVANCED"):
        await websocket.close(code=4404, reason="FEATURE_DISABLED")
        return

    run_uuid: uuid.UUID | None = None
    run_invalid = False
    try:
        run_uuid = uuid.UUID(run_id)
    except ValueError:
        run_invalid = True

    if not await _authenticate_ws(
        websocket,
        required_permission="optimization:read",
        expected_channel=f"optimization:{run_id}",
        optimization_run_id=run_uuid,
        optimization_run_invalid=run_invalid,
    ):
        return
    await ws_manager.connect_optimization(run_id, websocket)
    try:
        await _keepalive_loop(websocket)
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect_optimization(run_id, websocket)
