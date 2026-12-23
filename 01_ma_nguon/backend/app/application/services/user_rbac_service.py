"""User, Session, Recovery & RBAC management service (MOD-17)."""

from __future__ import annotations

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.pagination import PaginationParams
from app.application.services.audit_helper import append_audit_log
from app.core.config import get_settings
from app.domain.exceptions import BadRequestException, ConflictException, NotFoundException
from app.infrastructure.db.models import (
    PasswordResetToken,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
    UserWarehouse,
    Warehouse,
)
from app.infrastructure.email import render_password_reset_email, send_email
from app.infrastructure.security.jwt_provider import hash_refresh_token
from app.infrastructure.security.password_hasher import hash_password_async
from app.infrastructure.security.password_policy import validate_password_strength

logger = logging.getLogger("wms.rbac")


def _serialize_user(user: User) -> dict[str, Any]:
    roles = sorted({ur.role.code for ur in user.user_roles if ur.role})
    wh_ids = sorted(str(uw.warehouse_id) for uw in (user.user_warehouses or []))
    return {
        "id": str(user.id),
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "is_active": user.is_active,
        "must_change_password": bool(user.must_change_password),
        "password_changed_at": user.password_changed_at.isoformat() if user.password_changed_at else None,
        "token_version": user.token_version,
        "roles": roles,
        "warehouse_ids": wh_ids,
        "scoped_warehouse_ids": wh_ids,
        "has_global_warehouse_scope": ("SUPER_ADMIN" in roles) or (len(wh_ids) == 0),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat(),
    }


async def list_users(
    session: AsyncSession,
    *,
    pagination: PaginationParams,
    role_code: str | None = None,
    is_active: bool | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(User).options(
        selectinload(User.user_roles).joinedload(UserRole.role),
        selectinload(User.user_warehouses),
    )
    count_stmt = select(func.count(func.distinct(User.id))).select_from(User)

    if role_code:
        stmt = stmt.join(User.user_roles).join(UserRole.role).where(Role.code == role_code)
        count_stmt = count_stmt.join(User.user_roles).join(UserRole.role).where(Role.code == role_code)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
        count_stmt = count_stmt.where(User.is_active.is_(is_active))
    if pagination.search:
        pattern = f"%{pagination.search}%"
        cond = or_(
            User.username.ilike(pattern),
            User.full_name.ilike(pattern),
            User.email.ilike(pattern),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(User.created_at.desc()).offset(pagination.offset).limit(pagination.page_size)
            )
        )
        .scalars()
        .unique()
        .all()
    )
    return [_serialize_user(u) for u in rows], total


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    user = await session.scalar(
        select(User)
        .where(User.id == user_id)
        .options(
            selectinload(User.user_roles).joinedload(UserRole.role),
            selectinload(User.user_warehouses),
        )
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise NotFoundException("Không tìm thấy người dùng.")
    return _serialize_user(user)


async def create_user(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    username: str,
    email: str,
    password: str,
    full_name: str,
    phone: str | None,
    role_codes: list[str],
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    validate_password_strength(password, username=username, email=email)
    dup = await session.scalar(
        select(User).where(or_(User.username == username, func.lower(User.email) == email.strip().lower()))
    )
    if dup is not None:
        raise ConflictException("Tên đăng nhập hoặc email đã tồn tại.", code="CONFLICT_DUPLICATE")

    roles = (await session.execute(select(Role).where(Role.code.in_(role_codes)))).scalars().all()
    if len(roles) != len(set(role_codes)):
        raise BadRequestException("Một hoặc nhiều mã vai trò không tồn tại.")

    user = User(
        username=username.strip(),
        email=email.strip(),
        password_hash=await hash_password_async(password),
        full_name=full_name.strip(),
        phone=phone,
        token_version=1,
        is_active=True,
        must_change_password=False,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()

    for role in roles:
        session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=actor.id))

    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="users",
        entity_id=user.id,
        new_values={"username": user.username, "email": user.email, "roles": sorted(set(role_codes))},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return await get_user_by_id(session, user.id)


async def update_user(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    user_id: uuid.UUID,
    full_name: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    is_active: bool | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundException("Không tìm thấy người dùng.")

    old_vals = {
        "full_name": user.full_name,
        "phone": user.phone,
        "email": user.email,
        "is_active": user.is_active,
    }
    if full_name is not None:
        user.full_name = full_name
    if phone is not None:
        user.phone = phone
    if email is not None and email.strip().lower() != user.email.lower():
        dup = await session.scalar(
            select(User).where(func.lower(User.email) == email.strip().lower(), User.id != user_id)
        )
        if dup is not None:
            raise ConflictException("Email đã được sử dụng.", code="CONFLICT_DUPLICATE")
        user.email = email.strip()
    if is_active is not None and is_active != user.is_active:
        user.is_active = is_active
        if not is_active:
            now = datetime.now(UTC)
            user.token_version += 1
            await session.execute(
                update(UserSession)
                .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
                .values(revoked_at=now, revoke_reason="ACCOUNT_DISABLED")
            )
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )

    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="users",
        entity_id=user.id,
        old_values=old_vals,
        new_values={
            "full_name": user.full_name,
            "phone": user.phone,
            "email": user.email,
            "is_active": user.is_active,
        },
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return await get_user_by_id(session, user.id)


async def assign_user_roles(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    user_id: uuid.UUID,
    role_codes: list[str],
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    user = await session.scalar(
        select(User).where(User.id == user_id).options(selectinload(User.user_roles).joinedload(UserRole.role))
    )
    if user is None:
        raise NotFoundException("Không tìm thấy người dùng.")

    roles = (await session.execute(select(Role).where(Role.code.in_(role_codes)))).scalars().all()
    if len(roles) != len(set(role_codes)):
        raise BadRequestException("Một hoặc nhiều mã vai trò không hợp lệ.")

    old_roles = sorted({ur.role.code for ur in user.user_roles if ur.role})
    await session.execute(delete(UserRole).where(UserRole.user_id == user.id))
    for role in roles:
        session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=actor.id))

    user.token_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="ROLE_ASSIGN",
        entity_type="users",
        entity_id=user.id,
        old_values={"roles": old_roles},
        new_values={"roles": sorted(set(role_codes)), "token_version": user.token_version},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return await get_user_by_id(session, user.id)


async def assign_user_warehouses(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    user_id: uuid.UUID,
    warehouse_ids: list[uuid.UUID],
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Assign server-side warehouse scope for a user (empty list = global scope)."""
    user = await session.scalar(
        select(User).where(User.id == user_id).options(selectinload(User.user_warehouses))
    )
    if user is None:
        raise NotFoundException("Không tìm thấy người dùng.")

    unique_wh_ids = list(dict.fromkeys(warehouse_ids))
    if unique_wh_ids:
        found_whs = (
            await session.execute(select(Warehouse.id).where(Warehouse.id.in_(unique_wh_ids)))
        ).scalars().all()
        if len(found_whs) != len(unique_wh_ids):
            raise BadRequestException("Một hoặc nhiều kho được chọn không tồn tại.")

    old_wh_ids = sorted(str(uw.warehouse_id) for uw in user.user_warehouses)
    await session.execute(delete(UserWarehouse).where(UserWarehouse.user_id == user.id))
    for wid in unique_wh_ids:
        session.add(UserWarehouse(user_id=user.id, warehouse_id=wid, assigned_by=actor.id))

    append_audit_log(
        session,
        actor=actor,
        action="WAREHOUSE_SCOPE_ASSIGN",
        entity_type="users",
        entity_id=user.id,
        old_values={"warehouse_ids": old_wh_ids},
        new_values={"warehouse_ids": sorted(str(w) for w in unique_wh_ids)},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return await get_user_by_id(session, user.id)


async def revoke_user_tokens(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    user_id: uuid.UUID,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundException("Không tìm thấy người dùng.")

    now = datetime.now(UTC)
    user.token_version += 1
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoke_reason="ADMIN_REVOKED")
    )
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    append_audit_log(
        session,
        actor=actor,
        action="REVOKE_TOKENS",
        entity_type="users",
        entity_id=user.id,
        new_values={"token_version": user.token_version},
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()
    return {"user_id": str(user.id), "token_version": user.token_version}


async def force_password_reset(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    user_id: uuid.UUID,
    mode: str,
    revoke_sessions: bool = True,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Admin-initiated password reset: require change on next login and/or send reset link (never exposes passwords)."""
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundException("Không tìm thấy người dùng.")

    if mode in ("send_reset_link", "both") and not user.is_active:
        raise BadRequestException(
            "Không thể gửi liên kết đặt lại mật khẩu cho tài khoản đang bị vô hiệu hóa.",
            code="ACCOUNT_DISABLED",
        )

    now = datetime.now(UTC)
    if mode in ("require_change", "both"):
        user.must_change_password = True

    if revoke_sessions:
        user.token_version += 1
        await session.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="ADMIN_FORCED_RESET")
        )
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    raw_reset_token: str | None = None
    settings = get_settings()
    if mode in ("send_reset_link", "both"):
        await session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
                PasswordResetToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        raw_reset_token = secrets.token_urlsafe(48)
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_refresh_token(raw_reset_token),
                expires_at=now + timedelta(minutes=settings.password_reset_expire_minutes),
                requested_ip=ip_address,
            )
        )

    append_audit_log(
        session,
        actor=actor,
        action="ADMIN_FORCE_PASSWORD_RESET",
        entity_type="users",
        entity_id=user.id,
        new_values={
            "mode": mode,
            "must_change_password": user.must_change_password,
            "revoke_sessions": revoke_sessions,
        },
        ip_address=ip_address,
        request_id=request_id,
    )
    await session.commit()

    email_dispatched = False
    if raw_reset_token is not None:
        reset_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={raw_reset_token}"
        subject, html_body, text_body = render_password_reset_email(
            full_name=user.full_name,
            username=user.username,
            reset_url=reset_url,
            expire_minutes=settings.password_reset_expire_minutes,
        )
        try:
            delivery = await send_email(
                to_email=user.email,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
            )
            email_dispatched = delivery in ("smtp", "dev_sink")
        except Exception:
            logger.warning("Admin force reset email delivery failed for user_id=%s", user.id)

    return {
        "user_id": str(user.id),
        "mode": mode,
        "must_change_password": user.must_change_password,
        "sessions_revoked": revoke_sessions,
        "reset_link_sent": email_dispatched,
    }


async def list_roles(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        (
            await session.execute(
                select(Role)
                .options(selectinload(Role.role_permissions).joinedload(RolePermission.permission))
                .order_by(Role.code.asc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "code": r.code,
            "name": r.name,
            "description": r.description,
            "is_system": r.is_system,
            "permissions": sorted(rp.permission.code for rp in r.role_permissions if rp.permission),
        }
        for r in rows
    ]


def permission_feature_flag(code: str) -> str | None:
    """Return the centralized feature flag governing a permission code, or None for core WMS permissions."""
    if code.startswith("procurement:"):
        return "FEATURE_PROCUREMENT"
    if code.startswith("sales_order:"):
        return "FEATURE_SALES_ORDERS"
    if code == "workflow:manage":
        return "FEATURE_WORKFLOWS"
    return None


async def list_permissions(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        (await session.execute(select(Permission).order_by(Permission.module_id.asc(), Permission.code.asc())))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(p.id),
            "code": p.code,
            "module_id": p.module_id,
            "action": p.action,
            "description": p.description,
            "feature_flag": permission_feature_flag(p.code),
        }
        for p in rows
    ]
