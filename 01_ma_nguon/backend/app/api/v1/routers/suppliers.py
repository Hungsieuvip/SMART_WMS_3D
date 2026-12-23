"""Suppliers router (MOD-11)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser, get_client_ip, require_permissions
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.common import ok_response
from app.api.v1.schemas.master_warehouse import SupplierCreateRequest, SupplierUpdateRequest
from app.application.services import master_service
from app.infrastructure.db.session import get_async_session

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])


@router.get("")
async def list_suppliers(
    request: Request,
    is_active: bool | None = Query(None),
    pagination: PaginationParams = Depends(),
    _user: CurrentUser = Depends(require_permissions("supplier:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    items, total = await master_service.list_suppliers(session, pagination=pagination, is_active=is_active)
    return ok_response(
        items,
        request=request,
        page=pagination.page,
        page_size=pagination.page_size,
        total_items=total,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_supplier(
    body: SupplierCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("supplier:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.create_supplier(
        session,
        actor=actor,
        data=body.model_dump(),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/{supplier_id}")
async def get_supplier(
    supplier_id: uuid.UUID,
    request: Request,
    _user: CurrentUser = Depends(require_permissions("supplier:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.get_supplier_detail(session, supplier_id)
    return ok_response(data, request=request)


@router.patch("/{supplier_id}")
async def update_supplier(
    supplier_id: uuid.UUID,
    body: SupplierUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("supplier:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.update_supplier(
        session,
        actor=actor,
        supplier_id=supplier_id,
        data=body.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.delete("/{supplier_id}")
async def deactivate_supplier(
    supplier_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("supplier:delete")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.deactivate_supplier(
        session,
        actor=actor,
        supplier_id=supplier_id,
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)
