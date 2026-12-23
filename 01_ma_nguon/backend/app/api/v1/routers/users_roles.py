"""Users, Roles & Permissions router (MOD-17)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser, get_client_ip, require_permissions
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.common import ok_response
from app.api.v1.schemas.identity import (
    AssignRolesRequest,
    AssignUserWarehousesRequest,
    ForcePasswordResetRequest,
    UserCreateRequest,
    UserUpdateRequest,
)
from app.application.services import auth_service, user_rbac_service
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Users & RBAC"])


@router.get("/users")
async def list_users(
    request: Request,
    role_code: str | None = Query(None),
    is_active: bool | None = Query(None),
    pagination: PaginationParams = Depends(),
    _user: CurrentUser = Depends(require_permissions("user:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    items, total = await user_rbac_service.list_users(
        session, pagination=pagination, role_code=role_code, is_active=is_active
    )
    return ok_response(
        items,
        request=request,
        page=pagination.page,
        page_size=pagination.page_size,
        total_items=total,
    )


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("user:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.create_user(
        session,
        actor=actor,
        username=body.username,
        email=str(body.email),
        password=body.password,
        full_name=body.full_name,
        phone=body.phone,
        role_codes=body.role_codes,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/users/{user_id}")
async def get_user(
    user_id: uuid.UUID,
    request: Request,
    _actor: CurrentUser = Depends(require_permissions("user:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.get_user_by_id(session, user_id)
    return ok_response(data, request=request)


@router.patch("/users/{user_id}")
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("user:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.update_user(
        session,
        actor=actor,
        user_id=user_id,
        full_name=body.full_name,
        phone=body.phone,
        email=str(body.email) if body.email else None,
        is_active=body.is_active,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.delete("/users/{user_id}")
async def deactivate_user(
    user_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("user:delete")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.update_user(
        session,
        actor=actor,
        user_id=user_id,
        is_active=False,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.post("/users/{user_id}/roles")
async def assign_roles(
    user_id: uuid.UUID,
    body: AssignRolesRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("role:assign")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.assign_user_roles(
        session,
        actor=actor,
        user_id=user_id,
        role_codes=body.role_codes,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.post("/users/{user_id}/revoke-tokens")
async def revoke_tokens(
    user_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("user:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.revoke_user_tokens(
        session,
        actor=actor,
        user_id=user_id,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/users/{user_id}/sessions")
async def list_user_sessions_admin(
    user_id: uuid.UUID,
    request: Request,
    _actor: CurrentUser = Depends(require_permissions("user:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    await user_rbac_service.get_user_by_id(session, user_id)
    data = await auth_service.list_user_sessions(session, user_id=user_id)
    return ok_response(data, request=request)


@router.delete("/users/{user_id}/sessions/{session_id}")
async def revoke_user_session_admin(
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("user:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await auth_service.revoke_user_session(
        session,
        actor=actor,
        target_user_id=user_id,
        session_id=session_id,
        reason="ADMIN_REVOKED",
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.post("/users/{user_id}/force-password-reset")
async def force_password_reset(
    user_id: uuid.UUID,
    body: ForcePasswordResetRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("user:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.force_password_reset(
        session,
        actor=actor,
        user_id=user_id,
        mode=body.mode,
        revoke_sessions=body.revoke_sessions,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.put("/users/{user_id}/warehouses")
async def assign_user_warehouses(
    user_id: uuid.UUID,
    body: AssignUserWarehousesRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("user:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.assign_user_warehouses(
        session,
        actor=actor,
        user_id=user_id,
        warehouse_ids=body.warehouse_ids,
        ip_address=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/roles")
async def list_roles(
    request: Request,
    _actor: CurrentUser = Depends(require_permissions("user:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.list_roles(session)
    return ok_response(data, request=request)


@router.get("/permissions")
async def list_permissions(
    request: Request,
    _actor: CurrentUser = Depends(require_permissions("user:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await user_rbac_service.list_permissions(session)
    return ok_response(data, request=request)
