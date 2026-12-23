"""Authentication, Password Recovery, and Session Management service."""

from __future__ import annotations

import asyncio
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies.auth import (
    CurrentUser,
    LogoutContext,
    build_current_user,
    load_user_with_rbac_and_scope,
)
from app.application.services.audit_helper import append_audit_log
from app.core.config import get_settings
from app.domain.exceptions import BadRequestException, NotFoundException, UnauthorizedException
from app.infrastructure.db.models import (
    PasswordResetToken,
    RefreshToken,
    Role,
    RolePermission,
    SystemSetting,
    User,
    UserRole,
    UserSession,
)
from app.infrastructure.email import render_password_reset_email, send_email
from app.infrastructure.security.jwt_provider import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
)
from app.infrastructure.security.password_hasher import (
    hash_password_async,
    verify_dummy_password_async,
    verify_password_async,
)
from app.infrastructure.security.password_policy import (
    ensure_password_not_reused,
    record_password_history,
    validate_password_strength,
)

logger = logging.getLogger("wms.auth")


_DEFAULT_REMEMBER_ME_ROLES = frozenset({"SUPER_ADMIN", "WAREHOUSE_MANAGER"})


async def _resolve_remember_me_policy(session: AsyncSession) -> tuple[bool, int, set[str]]:
    """Load configurable Remember-Me policy from `system_settings` (defaults restrict to Manager/Admin)."""
    settings = get_settings()
    enabled = True
    days = settings.remember_me_expire_days
    allowed_roles: set[str] = set(_DEFAULT_REMEMBER_ME_ROLES)

    rows = (
        await session.execute(
            select(SystemSetting).where(
                SystemSetting.key.in_(
                    ("remember_me_enabled", "remember_me_expire_days", "remember_me_allowed_roles")
                )
            )
        )
    ).scalars().all()
    for row in rows:
        if row.key == "remember_me_enabled" and type(row.value) is bool:
            enabled = row.value
        elif row.key == "remember_me_expire_days" and type(row.value) is int:
            days = max(1, min(90, row.value))
        elif row.key == "remember_me_allowed_roles" and isinstance(row.value, list):
            allowed_roles = {str(r).strip().upper() for r in row.value if isinstance(r, str) and r.strip()}
    return enabled, days, allowed_roles


def _parse_device_label(user_agent: str | None, device_info: str | None = None) -> str:
    if device_info and device_info.strip():
        return device_info.strip()[:160]
    if not user_agent or not user_agent.strip():
        return "SmartWMS Client"
    ua = user_agent.lower()
    browser = "Browser"
    if "edg/" in ua or "edge/" in ua:
        browser = "Edge"
    elif "opr/" in ua or "opera" in ua:
        browser = "Opera"
    elif "chrome/" in ua or "chromium" in ua:
        browser = "Chrome"
    elif "firefox/" in ua:
        browser = "Firefox"
    elif "safari/" in ua and "chrome/" not in ua:
        browser = "Safari"
    elif "curl/" in ua:
        browser = "cURL"
    elif "httpx" in ua or "python" in ua:
        browser = "API Client"

    os_name = "Desktop"
    if "iphone" in ua or "ipad" in ua or "ios" in ua:
        os_name = "iOS"
    elif "android" in ua:
        os_name = "Android"
    elif "windows" in ua:
        os_name = "Windows"
    elif "mac os" in ua or "macintosh" in ua:
        os_name = "macOS"
    elif "linux" in ua:
        os_name = "Linux"

    return f"{browser} · {os_name}"[:160]


def _extract_roles_and_perms(user: User) -> tuple[list[str], list[str]]:
    roles: set[str] = set()
    perms: set[str] = set()
    for ur in user.user_roles:
        if ur.role:
            roles.add(ur.role.code)
            for rp in ur.role.role_permissions:
                if rp.permission:
                    perms.add(rp.permission.code)
    return sorted(roles), sorted(perms)


def _serialize_auth_user(
    user: User,
    roles: list[str],
    perms: list[str],
    *,
    current_session_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    wh_ids = sorted(str(uw.warehouse_id) for uw in (user.user_warehouses or []))
    has_global = ("SUPER_ADMIN" in roles) or (len(wh_ids) == 0)
    return {
        "id": str(user.id),
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "roles": roles,
        "permissions": perms,
        "token_version": user.token_version,
        "must_change_password": bool(user.must_change_password),
        "password_changed_at": user.password_changed_at.isoformat() if user.password_changed_at else None,
        "scoped_warehouse_ids": wh_ids,
        "warehouse_ids": wh_ids,
        "has_global_warehouse_scope": has_global,
        "current_session_id": str(current_session_id) if current_session_id else None,
    }


async def login_user(
    session: AsyncSession,
    *,
    username_or_email: str,
    password: str,
    remember_me: bool = False,
    device_info: str | None = None,
    user_agent: str | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Authenticate user (username or case-insensitive email, constant-time Argon2id) and issue session + tokens."""
    ident = username_or_email.strip()
    user = await session.scalar(
        select(User)
        .where(or_(User.username == ident, func.lower(User.email) == ident.lower()))
        .options(
            selectinload(User.user_roles)
            .joinedload(UserRole.role)
            .selectinload(Role.role_permissions)
            .joinedload(RolePermission.permission),
            selectinload(User.user_warehouses),
        )
    )
    if user is None:
        await verify_dummy_password_async(password)
        raise UnauthorizedException("Tên đăng nhập hoặc mật khẩu không đúng.", code="INVALID_CREDENTIALS")
    if not await verify_password_async(password, user.password_hash):
        raise UnauthorizedException("Tên đăng nhập hoặc mật khẩu không đúng.", code="INVALID_CREDENTIALS")
    if not user.is_active:
        raise UnauthorizedException("Tài khoản đã bị vô hiệu hóa.", code="ACCOUNT_DISABLED")

    settings = get_settings()
    now = datetime.now(UTC)
    roles, perms = _extract_roles_and_perms(user)
    rm_enabled, rm_days, allowed_rm_roles = await _resolve_remember_me_policy(session)
    role_eligible = rm_enabled and bool(set(roles) & allowed_rm_roles)
    effective_remember_me = bool(remember_me and role_eligible)
    remember_me_restricted = bool(remember_me and not role_eligible)

    session_ttl = (
        timedelta(days=rm_days)
        if effective_remember_me
        else timedelta(hours=settings.normal_session_expire_hours)
    )
    expires_at = now + session_ttl
    session_id = uuid.uuid4()
    family_id = uuid.uuid4()
    device_label = _parse_device_label(user_agent, device_info)

    access_token, expires_in = create_access_token(
        user_id=user.id,
        username=user.username,
        token_version=user.token_version,
        roles=roles,
        session_id=session_id,
    )
    raw_refresh, refresh_hash = generate_refresh_token()

    user.last_login_at = now
    session.add(
        UserSession(
            id=session_id,
            user_id=user.id,
            user_agent=user_agent[:512] if user_agent else None,
            device_label=device_label,
            ip_address=ip_address,
            remember_me=effective_remember_me,
            created_at=now,
            last_activity_at=now,
            expires_at=expires_at,
        )
    )
    await session.flush()
    session.add(
        RefreshToken(
            user_id=user.id,
            session_id=session_id,
            token_hash=refresh_hash,
            family_id=family_id,
            remember_me=effective_remember_me,
            expires_at=expires_at,
            device_info=device_info or device_label,
        )
    )
    actor = build_current_user(user, current_session_id=session_id)
    append_audit_log(
        session,
        actor=actor,
        action="LOGIN",
        entity_type="users",
        entity_id=user.id,
        new_values={
            "username": user.username,
            "remember_me": effective_remember_me,
            "remember_me_restricted": remember_me_restricted,
            "session_id": str(session_id),
        },
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()

    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": expires_in,
        "remember_me": effective_remember_me,
        "remember_me_expire_days": rm_days,
        "remember_me_restricted": remember_me_restricted,
        "session_id": str(session_id),
        "user": _serialize_auth_user(user, roles, perms, current_session_id=session_id),
    }


async def refresh_session(
    session: AsyncSession,
    *,
    raw_refresh_token: str,
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Rotate refresh token under FOR UPDATE lock with stolen-token reuse family & session revocation."""
    token_hash = hash_refresh_token(raw_refresh_token)
    rt = await session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)

    if rt is None:
        raise UnauthorizedException("Refresh token không hợp lệ hoặc đã bị thu hồi.", code="TOKEN_REVOKED")

    # Replay of an already-revoked refresh token revokes the entire token family & UserSession
    if rt.revoked_at is not None:
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        if rt.session_id is not None:
            await session.execute(
                update(UserSession)
                .where(UserSession.id == rt.session_id, UserSession.revoked_at.is_(None))
                .values(revoked_at=now, revoke_reason="TOKEN_REUSE")
            )
        await session.commit()
        raise UnauthorizedException("Refresh token không hợp lệ hoặc đã bị thu hồi.", code="TOKEN_REVOKED")

    if rt.expires_at <= now:
        rt.revoked_at = now
        if rt.session_id is not None:
            await session.execute(
                update(UserSession)
                .where(UserSession.id == rt.session_id, UserSession.revoked_at.is_(None))
                .values(revoked_at=now, revoke_reason="EXPIRED")
            )
        await session.commit()
        raise UnauthorizedException("Refresh token đã hết hạn.", code="TOKEN_REVOKED")

    sess: UserSession | None = None
    if rt.session_id is not None:
        sess = await session.scalar(
            select(UserSession)
            .where(UserSession.id == rt.session_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
            rt.revoked_at = now
            await session.commit()
            raise UnauthorizedException("Phiên đăng nhập đã hết hạn hoặc bị thu hồi.", code="TOKEN_REVOKED")

    user = await load_user_with_rbac_and_scope(session, rt.user_id)
    if user is None or not user.is_active:
        rt.revoked_at = now
        if sess is not None and sess.revoked_at is None:
            sess.revoked_at = now
            sess.revoke_reason = "ACCOUNT_DISABLED"
        await session.commit()
        raise UnauthorizedException("Tài khoản đã bị khóa.", code="TOKEN_REVOKED")

    roles, perms = _extract_roles_and_perms(user)
    rm_enabled, rm_days, allowed_rm_roles = await _resolve_remember_me_policy(session)
    role_eligible = rm_enabled and bool(set(roles) & allowed_rm_roles)
    was_remember_me = bool(rt.remember_me or (sess.remember_me if sess else False))
    remember_me = bool(was_remember_me and role_eligible)
    settings = get_settings()
    normal_cap = now + timedelta(hours=settings.normal_session_expire_hours)
    fallback_exp = now + (
        timedelta(days=rm_days)
        if remember_me
        else timedelta(hours=settings.normal_session_expire_hours)
    )
    if sess is not None:
        if sess.remember_me and not remember_me:
            sess.remember_me = False
            sess.expires_at = min(sess.expires_at, normal_cap)
        next_expires_at = sess.expires_at
        sess.last_activity_at = now
        if ip_address:
            sess.ip_address = ip_address
    else:
        next_expires_at = fallback_exp

    access_token, expires_in = create_access_token(
        user_id=user.id,
        username=user.username,
        token_version=user.token_version,
        roles=roles,
        session_id=rt.session_id,
    )
    new_raw, new_hash = generate_refresh_token()
    new_rt = RefreshToken(
        user_id=user.id,
        session_id=rt.session_id,
        token_hash=new_hash,
        family_id=rt.family_id,
        remember_me=remember_me,
        expires_at=next_expires_at,
        device_info=rt.device_info,
    )
    session.add(new_rt)
    await session.flush()

    rt.revoked_at = now
    rt.replaced_by_id = new_rt.id
    await session.commit()

    return {
        "access_token": access_token,
        "refresh_token": new_raw,
        "token_type": "bearer",
        "expires_in": expires_in,
        "remember_me": remember_me,
        "remember_me_expire_days": rm_days,
        "session_id": str(rt.session_id) if rt.session_id else None,
        "user": _serialize_auth_user(user, roles, perms, current_session_id=rt.session_id),
    }


async def logout_user(
    session: AsyncSession,
    *,
    logout_ctx: LogoutContext,
    raw_refresh_token: str | None = None,
    all_sessions: bool = False,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Idempotently revoke current UserSession (or all sessions if all_sessions=True)."""
    now = datetime.now(UTC)
    effective_rt = raw_refresh_token or logout_ctx.cookie_refresh_token
    actor = logout_ctx.actor
    target_sid = logout_ctx.session_id

    if actor is None and effective_rt:
        rt = await session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(effective_rt))
        )
        if rt is not None:
            target_sid = rt.session_id
            user_obj = await load_user_with_rbac_and_scope(session, rt.user_id)
            if user_obj is not None:
                actor = build_current_user(user_obj, current_session_id=target_sid)

    if actor is None:
        raise UnauthorizedException("Thiếu mã xác thực đăng nhập hợp lệ.", code="AUTH_TOKEN_INVALID")

    if all_sessions:
        await session.execute(
            update(UserSession)
            .where(UserSession.user_id == actor.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="LOGOUT_ALL")
        )
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == actor.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        user = await session.get(User, actor.id)
        if user is not None:
            user.token_version += 1
    else:
        if target_sid is None and effective_rt:
            rt_row = await session.scalar(
                select(RefreshToken).where(
                    RefreshToken.user_id == actor.id,
                    RefreshToken.token_hash == hash_refresh_token(effective_rt),
                )
            )
            if rt_row is not None:
                target_sid = rt_row.session_id

        if target_sid is not None:
            await session.execute(
                update(UserSession)
                .where(
                    UserSession.id == target_sid,
                    UserSession.user_id == actor.id,
                    UserSession.revoked_at.is_(None),
                )
                .values(revoked_at=now, revoke_reason="LOGOUT")
            )
            await session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id == actor.id,
                    RefreshToken.session_id == target_sid,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
        if effective_rt:
            await session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id == actor.id,
                    RefreshToken.token_hash == hash_refresh_token(effective_rt),
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
        if target_sid is None and not effective_rt:
            await session.execute(
                update(UserSession)
                .where(UserSession.user_id == actor.id, UserSession.revoked_at.is_(None))
                .values(revoked_at=now, revoke_reason="LOGOUT")
            )
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == actor.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
            user = await session.get(User, actor.id)
            if user is not None:
                user.token_version += 1

    append_audit_log(
        session,
        actor=actor,
        action="LOGOUT_ALL" if all_sessions else "LOGOUT",
        entity_type="users",
        entity_id=actor.id,
        new_values={
            "username": actor.username,
            "all_sessions": all_sessions,
            "session_id": str(target_sid) if target_sid else None,
        },
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return {"logged_out": True, "all_sessions": all_sessions}


async def logout_all_sessions(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Revoke all active sessions & refresh tokens for actor and bump token_version."""
    now = datetime.now(UTC)
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == actor.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoke_reason="LOGOUT_ALL")
    )
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == actor.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    user = await session.get(User, actor.id)
    if user is not None:
        user.token_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="LOGOUT_ALL",
        entity_type="users",
        entity_id=actor.id,
        new_values={"username": actor.username},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return {"logged_out": True, "all_sessions": True}


async def change_password(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    current_password: str,
    new_password: str,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Change user password, enforce strength & reuse policy, revoke other sessions, refresh current session."""
    await session.scalar(
        select(User.id).where(User.id == actor.id).with_for_update()
    )
    user = await load_user_with_rbac_and_scope(session, actor.id)
    if user is None or not await verify_password_async(current_password, user.password_hash):
        raise UnauthorizedException("Mật khẩu hiện tại không chính xác.", code="INVALID_CREDENTIALS")

    validate_password_strength(new_password, username=user.username, email=user.email)
    await ensure_password_not_reused(session, user=user, new_password=new_password)

    now = datetime.now(UTC)
    await record_password_history(session, user_id=user.id, old_password_hash=user.password_hash)

    user.password_hash = await hash_password_async(new_password)
    user.password_changed_at = now
    user.must_change_password = False
    user.token_version += 1

    # Revoke OTHER active sessions and refresh tokens
    if actor.current_session_id is not None:
        await session.execute(
            update(UserSession)
            .where(
                UserSession.user_id == user.id,
                UserSession.id != actor.current_session_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now, revoke_reason="PASSWORD_CHANGE")
        )
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    else:
        await session.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="PASSWORD_CHANGE")
        )
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    new_access_token: str | None = None
    new_refresh_token: str | None = None
    expires_in: int | None = None
    remember_me = False

    if actor.current_session_id is not None:
        cur_sess = await session.scalar(
            select(UserSession).where(
                UserSession.id == actor.current_session_id,
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
        )
        if cur_sess is not None:
            remember_me = cur_sess.remember_me
            cur_sess.last_activity_at = now
            roles, _perms = _extract_roles_and_perms(user)
            new_access_token, expires_in = create_access_token(
                user_id=user.id,
                username=user.username,
                token_version=user.token_version,
                roles=roles,
                session_id=cur_sess.id,
            )
            new_refresh_token, new_rt_hash = generate_refresh_token()
            session.add(
                RefreshToken(
                    user_id=user.id,
                    session_id=cur_sess.id,
                    token_hash=new_rt_hash,
                    family_id=uuid.uuid4(),
                    remember_me=remember_me,
                    expires_at=cur_sess.expires_at,
                    device_info=cur_sess.device_label,
                )
            )

    append_audit_log(
        session,
        actor=actor,
        action="PASSWORD_CHANGE",
        entity_type="users",
        entity_id=user.id,
        new_values={"other_sessions_revoked": True, "token_version": user.token_version},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()

    result: dict[str, Any] = {
        "password_changed": True,
        "token_version": user.token_version,
        "must_change_password": False,
    }
    if new_access_token and new_refresh_token:
        result["access_token"] = new_access_token
        result["refresh_token"] = new_refresh_token
        result["token_type"] = "bearer"
        result["expires_in"] = expires_in
        result["remember_me"] = remember_me
    return result


async def forgot_password(
    session: AsyncSession,
    *,
    email: str,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Issue a single-use SHA-256 hashed reset token and send recovery email with anti-enumeration parity."""
    normalized_email = email.strip().lower()
    user = await session.scalar(select(User).where(func.lower(User.email) == normalized_email))
    settings = get_settings()

    if user is not None and user.is_active:
        now = datetime.now(UTC)
        await session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
                PasswordResetToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        raw_token = secrets.token_urlsafe(48)
        token_hash = hash_refresh_token(raw_token)
        expire_mins = settings.password_reset_expire_minutes
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=now + timedelta(minutes=expire_mins),
                requested_ip=ip_address,
            )
        )
        append_audit_log(
            session,
            actor=None,
            action="PASSWORD_RESET_REQUESTED",
            entity_type="users",
            entity_id=user.id,
            new_values={"channel": "email"},
            ip_address=ip_address,
            request_id=request_id,
        )
        await session.commit()

        reset_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={raw_token}"
        subject, html_body, text_body = render_password_reset_email(
            full_name=user.full_name,
            username=user.username,
            reset_url=reset_url,
            expire_minutes=expire_mins,
        )
        try:
            await send_email(
                to_email=user.email,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
            )
        except Exception:
            logger.warning("Password reset email delivery failed for user_id=%s", user.id)
    else:
        await asyncio.sleep(0.02)

    return {
        "submitted": True,
        "message": "Nếu email tồn tại trong hệ thống, hướng dẫn đặt lại mật khẩu đã được gửi.",
    }


async def validate_reset_token(session: AsyncSession, *, raw_token: str) -> dict[str, Any]:
    """Validate whether a password reset token is unused, unrevoked, unexpired, and belongs to an active user."""
    cleaned = raw_token.strip()
    if not cleaned:
        raise BadRequestException("Liên kết đặt lại mật khẩu không hợp lệ.", code="RESET_TOKEN_INVALID")
    token_hash = hash_refresh_token(cleaned)
    prt = await session.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash)
        .options(selectinload(PasswordResetToken.user))
    )
    if (
        prt is None
        or prt.used_at is not None
        or prt.revoked_at is not None
        or prt.user is None
        or not prt.user.is_active
    ):
        raise BadRequestException(
            "Liên kết đặt lại mật khẩu không hợp lệ hoặc đã được sử dụng.",
            code="RESET_TOKEN_INVALID",
        )
    if prt.expires_at <= datetime.now(UTC):
        raise BadRequestException("Liên kết đặt lại mật khẩu đã hết hạn.", code="RESET_TOKEN_EXPIRED")
    return {"valid": True}


async def reset_password_with_token(
    session: AsyncSession,
    *,
    raw_token: str,
    new_password: str,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Reset password using a single-use token, invalidate token, and revoke all user sessions."""
    cleaned = raw_token.strip()
    if not cleaned:
        raise BadRequestException("Liên kết đặt lại mật khẩu không hợp lệ.", code="RESET_TOKEN_INVALID")

    token_hash = hash_refresh_token(cleaned)
    prt = await session.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if prt is None or prt.used_at is not None or prt.revoked_at is not None:
        raise BadRequestException(
            "Liên kết đặt lại mật khẩu không hợp lệ hoặc đã được sử dụng.",
            code="RESET_TOKEN_INVALID",
        )

    now = datetime.now(UTC)
    if prt.expires_at <= now:
        raise BadRequestException("Liên kết đặt lại mật khẩu đã hết hạn.", code="RESET_TOKEN_EXPIRED")

    user = await session.scalar(
        select(User).where(User.id == prt.user_id).with_for_update().execution_options(populate_existing=True)
    )
    if user is None or not user.is_active:
        raise BadRequestException("Tài khoản không tồn tại hoặc đã bị vô hiệu hóa.", code="RESET_TOKEN_INVALID")

    validate_password_strength(new_password, username=user.username, email=user.email)
    await ensure_password_not_reused(session, user=user, new_password=new_password)

    await record_password_history(session, user_id=user.id, old_password_hash=user.password_hash)
    user.password_hash = await hash_password_async(new_password)
    user.password_changed_at = now
    user.must_change_password = False
    user.token_version += 1

    prt.used_at = now
    prt.used_ip = ip_address
    await session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.id != prt.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoke_reason="PASSWORD_RESET")
    )
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    append_audit_log(
        session,
        actor=None,
        action="PASSWORD_RESET_COMPLETED",
        entity_type="users",
        entity_id=user.id,
        new_values={"username": user.username, "sessions_revoked": True},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return {"reset": True, "message": "Đặt lại mật khẩu thành công. Vui lòng đăng nhập lại."}


async def list_user_sessions(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    current_session_id: uuid.UUID | None = None,
) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    rows = (
        (
            await session.execute(
                select(UserSession)
                .where(
                    UserSession.user_id == user_id,
                    UserSession.revoked_at.is_(None),
                    UserSession.expires_at > now,
                )
                .order_by(UserSession.last_activity_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(s.id),
            "device_label": s.device_label,
            "user_agent": s.user_agent,
            "ip_address": s.ip_address,
            "remember_me": s.remember_me,
            "created_at": s.created_at.isoformat(),
            "last_activity_at": s.last_activity_at.isoformat(),
            "expires_at": s.expires_at.isoformat(),
            "is_current": (current_session_id is not None and s.id == current_session_id),
        }
        for s in rows
    ]


async def revoke_user_session(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    target_user_id: uuid.UUID,
    session_id: uuid.UUID,
    reason: str = "USER_REVOKED",
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    sess = await session.scalar(
        select(UserSession).where(UserSession.id == session_id, UserSession.user_id == target_user_id)
    )
    if sess is None:
        raise NotFoundException("Không tìm thấy phiên đăng nhập.")

    now = datetime.now(UTC)
    if sess.revoked_at is None:
        sess.revoked_at = now
        sess.revoke_reason = reason
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.session_id == sess.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        append_audit_log(
            session,
            actor=actor,
            action="SESSION_REVOKED",
            entity_type="user_sessions",
            entity_id=sess.id,
            new_values={"target_user_id": str(target_user_id), "reason": reason},
            ip_address=ip_address,
            request_id=request_id,
        )
        await session.commit()

    return {
        "revoked": True,
        "session_id": str(sess.id),
        "is_current": (actor.current_session_id is not None and sess.id == actor.current_session_id),
    }


async def revoke_other_user_sessions(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    sess_stmt = (
        update(UserSession)
        .where(UserSession.user_id == actor.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoke_reason="USER_REVOKED_OTHERS")
    )
    rt_stmt = (
        update(RefreshToken)
        .where(RefreshToken.user_id == actor.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    if actor.current_session_id is not None:
        sess_stmt = sess_stmt.where(UserSession.id != actor.current_session_id)
        rt_stmt = rt_stmt.where(
            or_(RefreshToken.session_id.is_(None), RefreshToken.session_id != actor.current_session_id)
        )

    res = await session.execute(sess_stmt)
    await session.execute(rt_stmt)
    revoked_count = int(getattr(res, "rowcount", 0) or 0)
    append_audit_log(
        session,
        actor=actor,
        action="REVOKE_OTHER_SESSIONS",
        entity_type="users",
        entity_id=actor.id,
        new_values={"revoked_count": revoked_count},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return {"revoked_count": revoked_count}
