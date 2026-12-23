"""Auth router: dual-mode login (Bearer + HttpOnly cookies), refresh rotation, logout, recovery & sessions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import (
    CurrentUser,
    LogoutContext,
    get_client_ip,
    get_current_active_user,
    get_logout_context,
)
from app.api.v1.schemas.common import ok_response
from app.api.v1.schemas.identity import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    ResetPasswordRequest,
)
from app.application.services import auth_service
from app.core.config import get_settings
from app.core.rate_limit import (
    check_distributed_rate_limit,
    forgot_password_email_rate_limiter,
    forgot_password_rate_limiter,
    login_account_rate_limiter,
    login_rate_limiter,
    reset_password_rate_limiter,
)
from app.domain.exceptions import UnauthorizedException
from app.infrastructure.db.session import get_async_session
from app.infrastructure.security.jwt_provider import create_ws_ticket

router = APIRouter(prefix="/auth", tags=["Auth"])


class WsTicketRequest(BaseModel):
    channel: str = Field(
        ...,
        min_length=1,
        max_length=120,
        pattern=r"^(alerts|warehouse:[0-9a-fA-F-]+|optimization:[0-9a-fA-F-]+)$",
    )


def _set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    remember_me: bool,
    remember_me_days: int | None = None,
) -> None:
    settings = get_settings()
    secure = settings.effective_cookie_secure
    samesite = settings.cookie_samesite
    days = remember_me_days if remember_me_days is not None else settings.remember_me_expire_days
    response.set_cookie(
        key=settings.access_cookie_name,
        value=access_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/api/v1",
        max_age=(settings.access_token_expire_minutes * 60 if remember_me else None),
    )
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/api/v1/auth",
        max_age=(days * 86400 if remember_me else None),
    )


def _clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    secure = settings.effective_cookie_secure
    samesite = settings.cookie_samesite
    for key, path in (
        (settings.access_cookie_name, "/api/v1"),
        (settings.refresh_cookie_name, "/api/v1/auth"),
    ):
        response.set_cookie(
            key=key,
            value="",
            max_age=0,
            expires=0,
            path=path,
            httponly=True,
            secure=secure,
            samesite=samesite,
        )


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    settings = get_settings()
    client_ip = get_client_ip(request) or "unknown"
    ip_limit = settings.login_rate_limit_per_minute
    acct_limit = settings.login_account_rate_limit_per_minute
    acct_key = f"{client_ip}:{body.username.strip().lower()}"

    login_rate_limiter.check(client_ip, ip_limit)
    login_account_rate_limiter.check(acct_key, acct_limit)
    await check_distributed_rate_limit(session, scope="auth_login", client_key=client_ip, max_requests=ip_limit)
    await check_distributed_rate_limit(session, scope="auth_login_acct", client_key=acct_key, max_requests=acct_limit)

    data = await auth_service.login_user(
        session,
        username_or_email=body.username,
        password=body.password,
        remember_me=body.remember_me,
        device_info=body.device_info,
        user_agent=request.headers.get("User-Agent"),
        ip_address=client_ip,
        request_id=getattr(request.state, "request_id", None),
    )
    _set_auth_cookies(
        response,
        access_token=str(data["access_token"]),
        refresh_token=str(data["refresh_token"]),
        remember_me=bool(data.get("remember_me", False)),
        remember_me_days=(
            int(data["remember_me_expire_days"])
            if isinstance(data.get("remember_me_expire_days"), int)
            else None
        ),
    )
    return ok_response(data, request=request)


@router.post("/refresh")
async def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = Body(default=None),
    session: AsyncSession = Depends(get_async_session),
) -> object:
    settings = get_settings()
    client_ip = get_client_ip(request) or "unknown"
    limit = max(60, settings.login_rate_limit_per_minute * 2)
    await check_distributed_rate_limit(session, scope="auth_refresh", client_key=client_ip, max_requests=limit)

    raw_refresh = (body.refresh_token if body and body.refresh_token else None) or request.cookies.get(
        settings.refresh_cookie_name
    )
    if not raw_refresh:
        resp = JSONResponse(
            status_code=401,
            content={
                "success": False,
                "error": {
                    "code": "TOKEN_REVOKED",
                    "message": "Thiếu refresh token hợp lệ.",
                    "details": [],
                },
                "meta": {
                    "request_id": getattr(request.state, "request_id", "req_unknown"),
                    "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                },
            },
        )
        _clear_auth_cookies(resp)
        return resp

    try:
        data = await auth_service.refresh_session(
            session,
            raw_refresh_token=raw_refresh,
            ip_address=client_ip,
        )
    except UnauthorizedException as exc:
        resp = JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                },
                "meta": {
                    "request_id": getattr(request.state, "request_id", "req_unknown"),
                    "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                },
            },
        )
        _clear_auth_cookies(resp)
        return resp

    _set_auth_cookies(
        response,
        access_token=str(data["access_token"]),
        refresh_token=str(data["refresh_token"]),
        remember_me=bool(data.get("remember_me", False)),
        remember_me_days=(
            int(data["remember_me_expire_days"])
            if isinstance(data.get("remember_me_expire_days"), int)
            else None
        ),
    )
    return ok_response(data, request=request)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    body: LogoutRequest | None = Body(default=None),
    logout_ctx: LogoutContext = Depends(get_logout_context),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await auth_service.logout_user(
        session,
        logout_ctx=logout_ctx,
        raw_refresh_token=body.refresh_token if body else None,
        all_sessions=bool(body.all_sessions) if body else False,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    _clear_auth_cookies(response)
    return ok_response(data, request=request)


@router.post("/logout-all")
async def logout_all(
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await auth_service.logout_all_sessions(
        session,
        actor=current_user,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    _clear_auth_cookies(response)
    return ok_response(data, request=request)


@router.get("/me")
async def get_me(
    request: Request,
    current_user: CurrentUser = Depends(get_current_active_user),
) -> dict[str, object]:
    wh_ids = sorted(str(w) for w in current_user.warehouse_ids)
    return ok_response(
        {
            "id": str(current_user.id),
            "username": current_user.username,
            "email": current_user.email,
            "full_name": current_user.full_name,
            "roles": current_user.roles,
            "permissions": sorted(current_user.permissions),
            "token_version": current_user.token_version,
            "must_change_password": current_user.must_change_password,
            "password_changed_at": (
                current_user.password_changed_at.isoformat() if current_user.password_changed_at else None
            ),
            "scoped_warehouse_ids": wh_ids,
            "warehouse_ids": wh_ids,
            "has_global_warehouse_scope": current_user.has_global_warehouse_scope,
            "current_session_id": str(current_user.current_session_id) if current_user.current_session_id else None,
        },
        request=request,
    )


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    client_ip = get_client_ip(request) or "unknown"
    await check_distributed_rate_limit(
        session,
        scope="auth_chpwd",
        client_key=f"{current_user.id}:{client_ip}",
        max_requests=10,
    )
    data = await auth_service.change_password(
        session,
        actor=current_user,
        current_password=body.current_password,
        new_password=body.new_password,
        ip_address=client_ip,
        request_id=getattr(request.state, "request_id", None),
    )
    if data.get("access_token") and data.get("refresh_token"):
        _set_auth_cookies(
            response,
            access_token=str(data["access_token"]),
            refresh_token=str(data["refresh_token"]),
            remember_me=bool(data.get("remember_me", False)),
        )
    return ok_response(data, request=request)


@router.post("/forgot-password")
async def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    settings = get_settings()
    client_ip = get_client_ip(request) or "unknown"
    norm_email = str(body.email).strip().lower()
    limit = settings.forgot_password_rate_limit_per_minute

    forgot_password_rate_limiter.check(client_ip, limit)
    forgot_password_email_rate_limiter.check(norm_email, limit)
    await check_distributed_rate_limit(
        session, scope="auth_forgot_ip", client_key=client_ip, max_requests=limit, window_seconds=60
    )
    await check_distributed_rate_limit(
        session, scope="auth_forgot_email", client_key=norm_email, max_requests=limit, window_seconds=300
    )

    data = await auth_service.forgot_password(
        session,
        email=norm_email,
        ip_address=client_ip,
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/reset-password/validate")
async def validate_reset_password_token(
    request: Request,
    token: str = Query(..., min_length=1, max_length=256),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    client_ip = get_client_ip(request) or "unknown"
    await check_distributed_rate_limit(
        session, scope="auth_reset_validate", client_key=client_ip, max_requests=20, window_seconds=60
    )
    data = await auth_service.validate_reset_token(session, raw_token=token)
    return ok_response(data, request=request)


@router.post("/reset-password")
async def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    settings = get_settings()
    client_ip = get_client_ip(request) or "unknown"
    limit = settings.reset_password_rate_limit_per_minute
    reset_password_rate_limiter.check(client_ip, limit)
    await check_distributed_rate_limit(
        session, scope="auth_reset", client_key=client_ip, max_requests=limit, window_seconds=60
    )
    data = await auth_service.reset_password_with_token(
        session,
        raw_token=body.token,
        new_password=body.new_password,
        ip_address=client_ip,
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/sessions")
async def list_my_sessions(
    request: Request,
    current_user: CurrentUser = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await auth_service.list_user_sessions(
        session,
        user_id=current_user.id,
        current_session_id=current_user.current_session_id,
    )
    return ok_response(data, request=request)


@router.delete("/sessions/{session_id}")
async def revoke_my_session(
    session_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await auth_service.revoke_user_session(
        session,
        actor=current_user,
        target_user_id=current_user.id,
        session_id=session_id,
        reason="USER_REVOKED",
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    if data.get("is_current"):
        _clear_auth_cookies(response)
    return ok_response(data, request=request)


@router.post("/sessions/revoke-others")
async def revoke_my_other_sessions(
    request: Request,
    current_user: CurrentUser = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await auth_service.revoke_other_user_sessions(
        session,
        actor=current_user,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.post("/ws-ticket")
async def issue_ws_ticket(
    body: WsTicketRequest,
    request: Request,
    current_user: CurrentUser = Depends(get_current_active_user),
) -> dict[str, object]:
    """Issue a short-lived (30s) channel-scoped WebSocket handshake ticket."""
    ticket, expires_in = create_ws_ticket(
        user_id=current_user.id,
        token_version=current_user.token_version,
        channel=body.channel,
        session_id=current_user.current_session_id,
    )
    return ok_response({"ticket": ticket, "expires_in": expires_in, "channel": body.channel}, request=request)
