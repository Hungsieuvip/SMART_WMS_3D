"""Categories & Products router (MOD-02)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser, get_client_ip, require_permissions
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.common import ok_response
from app.api.v1.schemas.master_warehouse import (
    CategoryCreateRequest,
    CategoryUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
)
from app.application.services import master_service
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Categories & Products"])


@router.get("/categories")
async def list_categories(
    request: Request,
    as_tree: bool = Query(False),
    _user: CurrentUser = Depends(require_permissions("product:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.list_categories(session, as_tree=as_tree)
    return ok_response(data, request=request)


@router.post("/categories", status_code=status.HTTP_201_CREATED)
async def create_category(
    body: CategoryCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("product:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.create_category(
        session,
        actor=actor,
        data=body.model_dump(),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.patch("/categories/{category_id}")
async def update_category(
    category_id: uuid.UUID,
    body: CategoryUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("product:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.update_category(
        session,
        actor=actor,
        category_id=category_id,
        data=body.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.delete("/categories/{category_id}")
async def delete_category(
    category_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("product:delete")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.delete_category(
        session,
        actor=actor,
        category_id=category_id,
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/products")
async def list_products(
    request: Request,
    category_id: uuid.UUID | None = Query(None),
    storage_type: str | None = Query(None),
    tracking_strategy: str | None = Query(None),
    abc_class: str | None = Query(None),
    is_active: bool | None = Query(None),
    pagination: PaginationParams = Depends(),
    _user: CurrentUser = Depends(require_permissions("product:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    items, total = await master_service.list_products(
        session,
        pagination=pagination,
        category_id=category_id,
        storage_type=storage_type,
        tracking_strategy=tracking_strategy,
        abc_class=abc_class,
        is_active=is_active,
    )
    return ok_response(
        items,
        request=request,
        page=pagination.page,
        page_size=pagination.page_size,
        total_items=total,
    )


@router.post("/products", status_code=status.HTTP_201_CREATED)
async def create_product(
    body: ProductCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("product:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.create_product(
        session,
        actor=actor,
        data=body.model_dump(),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.post("/products/recalculate-abc")
async def recalculate_products_abc(
    request: Request,
    window_days: int = Query(90, ge=7, le=365),
    actor: CurrentUser = Depends(require_permissions("product:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Recalculate `public.products.abc_class` using pure `public.*` Pareto 80/15/5 consumption value."""
    data = await master_service.recalculate_product_abc_classes(
        session,
        actor=actor,
        window_days=window_days,
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/products/{product_id}")
async def get_product(
    product_id: uuid.UUID,
    request: Request,
    _user: CurrentUser = Depends(require_permissions("product:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.get_product_detail(session, product_id)
    return ok_response(data, request=request)


@router.patch("/products/{product_id}")
async def update_product(
    product_id: uuid.UUID,
    body: ProductUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("product:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.update_product(
        session,
        actor=actor,
        product_id=product_id,
        data=body.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.delete("/products/{product_id}")
async def deactivate_product(
    product_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("product:delete")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await master_service.deactivate_product(
        session,
        actor=actor,
        product_id=product_id,
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)
