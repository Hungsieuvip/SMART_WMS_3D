"""Zero-Trust dual-mode (Bearer + HttpOnly cookie) JWT authentication, RBAC guards, Warehouse Scope & Maker-Checker."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.domain.exceptions import (
    ForbiddenException,
    MakerCheckerViolationException,
    UnauthorizedException,
)
from app.infrastructure.db.models import (
    RefreshToken,
    Role,
    RolePermission,
    SystemSetting,
    User,
    UserRole,
    UserSession,
)
from app.infrastructure.db.session import get_async_session
from app.infrastructure.security.jwt_provider import (
    decode_access_token,
    decode_access_token_for_logout,
    hash_refresh_token,
)

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(slots=True)
class CurrentUser:
    """Authenticated user principal with resolved RBAC roles, permissions & warehouse scope."""

    id: uuid.UUID
    username: str
    email: str
    full_name: str
    roles: list[str]
    permissions: set[str]
    token_version: int
    must_change_password: bool = False
    password_changed_at: datetime | None = None
    warehouse_ids: set[uuid.UUID] = field(default_factory=set)
    current_session_id: uuid.UUID | None = None

    @property
    def primary_role(self) -> str:
        return self.roles[0] if self.roles else "VIEWER_AUDITOR"

    @property
    def is_super_admin(self) -> bool:
        return "SUPER_ADMIN" in self.roles

    @property
    def has_global_warehouse_scope(self) -> bool:
        return self.is_super_admin or len(self.warehouse_ids) == 0


@dataclass(slots=True)
class LogoutContext:
    """Credential context for idempotent POST /auth/logout (works even post-TOKEN_REUSE)."""

    actor: CurrentUser | None = None
    session_id: uuid.UUID | None = None
    cookie_refresh_token: str | None = None


def build_current_user(user: User, *, current_session_id: uuid.UUID | None = None) -> CurrentUser:
    """Build CurrentUser principal from an eagerly loaded User ORM object."""
    roles: list[str] = []
    perms: set[str] = set()
    for ur in user.user_roles:
        if ur.role:
            roles.append(ur.role.code)
            for rp in ur.role.role_permissions:
                if rp.permission:
                    perms.add(rp.permission.code)
    wh_ids = {uw.warehouse_id for uw in (user.user_warehouses or [])}
    return CurrentUser(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        roles=sorted(set(roles)),
        permissions=perms,
        token_version=user.token_version,
        must_change_password=bool(user.must_change_password),
        password_changed_at=user.password_changed_at,
        warehouse_ids=wh_ids,
        current_session_id=current_session_id,
    )


async def load_user_with_rbac_and_scope(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    """Load User with live RBAC roles/permissions and user_warehouses scope."""
    return await session.scalar(
        select(User)
        .where(User.id == user_id)
        .options(
            selectinload(User.user_roles)
            .joinedload(UserRole.role)
            .selectinload(Role.role_permissions)
            .joinedload(RolePermission.permission),
            selectinload(User.user_warehouses),
        )
        .execution_options(populate_existing=True)
    )


async def authenticate_raw_token(session: AsyncSession, raw_token: str) -> CurrentUser:
    """Validate raw JWT against DB (users.is_active, token_version, user_sessions, RBAC & scope)."""
    payload = decode_access_token(raw_token)
    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise UnauthorizedException("Token sub không hợp lệ.", code="AUTH_TOKEN_INVALID") from exc

    sid: uuid.UUID | None = None
    if payload.get("sid"):
        try:
            sid = uuid.UUID(str(payload["sid"]))
        except ValueError as exc:
            raise UnauthorizedException("Token sid không hợp lệ.", code="AUTH_TOKEN_INVALID") from exc

    user = await load_user_with_rbac_and_scope(session, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedException("Tài khoản không tồn tại hoặc đã bị khóa.", code="TOKEN_REVOKED")

    if int(payload.get("tv", -1)) != user.token_version:
        raise UnauthorizedException("Phiên đăng nhập đã bị thu hồi.", code="TOKEN_REVOKED")

    if sid is not None:
        now = datetime.now(UTC)
        sess = await session.scalar(
            select(UserSession)
            .where(UserSession.id == sid, UserSession.user_id == user.id)
            .execution_options(populate_existing=True)
        )
        if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
            raise UnauthorizedException("Phiên đăng nhập đã hết hạn hoặc bị thu hồi.", code="TOKEN_REVOKED")
        if (now - sess.last_activity_at).total_seconds() > 120:
            await session.execute(
                update(UserSession).where(UserSession.id == sess.id).values(last_activity_at=now)
            )
            await session.commit()

    return build_current_user(user, current_session_id=sid)


async def get_current_active_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: AsyncSession = Depends(get_async_session),
) -> CurrentUser:
    """Validate Bearer JWT or HttpOnly access cookie, check is_active/token_version/session, and load RBAC."""
    raw_token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        raw_token = credentials.credentials
    else:
        settings = get_settings()
        raw_token = request.cookies.get(settings.access_cookie_name)

    if not raw_token:
        raise UnauthorizedException("Thiếu mã xác thực đăng nhập.", code="AUTH_TOKEN_INVALID")
    return await authenticate_raw_token(session, raw_token)


async def get_current_operational_user(
    current_user: CurrentUser = Depends(get_current_active_user),
) -> CurrentUser:
    """Require an active user who is not blocked by a pending forced password rotation."""
    if current_user.must_change_password:
        raise ForbiddenException(
            "Bạn phải đổi mật khẩu trước khi tiếp tục sử dụng hệ thống.",
            code="PASSWORD_CHANGE_REQUIRED",
        )
    return current_user


async def get_logout_context(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: AsyncSession = Depends(get_async_session),
) -> LogoutContext:
    """Resolve logout context from Bearer JWT, access cookie, or refresh cookie without failing on revoked sessions."""
    settings = get_settings()
    raw_token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        raw_token = credentials.credentials
    else:
        raw_token = request.cookies.get(settings.access_cookie_name)

    cookie_refresh = request.cookies.get(settings.refresh_cookie_name)
    actor: CurrentUser | None = None
    sid: uuid.UUID | None = None

    if raw_token:
        payload = decode_access_token_for_logout(raw_token)
        try:
            user_id = uuid.UUID(str(payload["sub"]))
        except ValueError as exc:
            raise UnauthorizedException("Token sub không hợp lệ.", code="AUTH_TOKEN_INVALID") from exc
        if payload.get("sid"):
            try:
                sid = uuid.UUID(str(payload["sid"]))
            except ValueError:
                sid = None
        user = await load_user_with_rbac_and_scope(session, user_id)
        if user is not None:
            actor = build_current_user(user, current_session_id=sid)

    if actor is None and cookie_refresh:
        rt_hash = hash_refresh_token(cookie_refresh)
        rt = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == rt_hash))
        if rt is not None:
            sid = rt.session_id
            user = await load_user_with_rbac_and_scope(session, rt.user_id)
            if user is not None:
                actor = build_current_user(user, current_session_id=sid)

    return LogoutContext(actor=actor, session_id=sid, cookie_refresh_token=cookie_refresh)


def require_permissions(*required_codes: str) -> Callable[..., Awaitable[CurrentUser]]:
    """FastAPI dependency enforcing Zero-Trust backend RBAC (BR-20) and forced password change guard."""

    async def _checker(
        current_user: CurrentUser = Depends(get_current_active_user),
    ) -> CurrentUser:
        if current_user.must_change_password:
            raise ForbiddenException(
                "Bạn phải đổi mật khẩu trước khi tiếp tục sử dụng hệ thống.",
                code="PASSWORD_CHANGE_REQUIRED",
            )
        missing = [code for code in required_codes if code not in current_user.permissions]
        if missing:
            raise ForbiddenException(
                f"Không đủ quyền thực hiện thao tác này (thiếu: {', '.join(missing)}).",
                code="PERMISSION_DENIED",
            )
        return current_user

    return _checker


def enforce_warehouse_scope(actor: CurrentUser, warehouse_id: uuid.UUID) -> None:
    """Enforce server-side warehouse data scope (403 SCOPE_FORBIDDEN)."""
    if actor.has_global_warehouse_scope:
        return
    if warehouse_id not in actor.warehouse_ids:
        raise ForbiddenException(
            "Bạn không có quyền truy cập dữ liệu của kho này.",
            code="SCOPE_FORBIDDEN",
        )


def resolve_scoped_warehouse_ids(
    actor: CurrentUser,
    requested_warehouse_id: uuid.UUID | None,
) -> set[uuid.UUID] | None:
    """Resolve effective warehouse ID filter for list/aggregate endpoints (None = global unfiltered)."""
    if requested_warehouse_id is not None:
        enforce_warehouse_scope(actor, requested_warehouse_id)
        return {requested_warehouse_id}
    if actor.has_global_warehouse_scope:
        return None
    return set(actor.warehouse_ids)


async def enforce_maker_checker(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    maker_id: uuid.UUID,
    allow_super_admin_emergency: bool = True,
) -> bool:
    """Enforce BR-15 Maker-Checker segregation of duties.

    Returns True if this is an emergency self-approval by SUPER_ADMIN.
    """
    setting = await session.get(SystemSetting, "enforce_maker_checker")
    if setting is None:
        enforced = True
    elif isinstance(setting.value, bool):
        enforced = setting.value
    elif isinstance(setting.value, str):
        enforced = setting.value.strip().lower() not in ("false", "0", "no", "off", "")
    else:
        enforced = bool(setting.value)
    if not enforced:
        return False

    if actor.id == maker_id:
        if allow_super_admin_emergency and actor.is_super_admin:
            return True
        raise MakerCheckerViolationException()
    return False


def get_client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return request.client.host
