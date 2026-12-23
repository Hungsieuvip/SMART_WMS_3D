"""Structured Cycle Counting & Inventory Record Accuracy (IRA) router (M1 ENH-B.3)."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser, require_permissions, resolve_scoped_warehouse_ids
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.common import ok_response
from app.api.v1.schemas.operations import ScanProofPayload
from app.application.services import cycle_count_service as svc
from app.infrastructure.db.session import get_async_session

router = APIRouter(prefix="/cycle-counts", tags=["Cycle Counting & IRA"])


class CyclePlanCreateRequest(BaseModel):
    warehouse_id: uuid.UUID
    name: str = Field(..., min_length=2, max_length=150)
    strategy: Literal["ABC_ROTATION", "ZONE", "RANDOM", "ZERO_BALANCE", "EXCEPTION"] = "ABC_ROTATION"
    abc_cadence_days: dict[str, int] = Field(default_factory=lambda: {"A": 30, "B": 60, "C": 180})
    blind_count: bool = True
    variance_tolerance_pct: Decimal = Field(default=Decimal("1.00"), ge=0, le=100)
    variance_tolerance_vnd: Decimal = Field(default=Decimal("500000.00"), ge=0)


class CycleSessionCreateRequest(BaseModel):
    warehouse_id: uuid.UUID
    plan_id: uuid.UUID | None = None
    blind_count: bool | None = None
    freeze_bins: bool = False
    assigned_to: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None
    bin_ids: list[uuid.UUID] | None = None
    product_ids: list[uuid.UUID] | None = None
    abc_classes: list[Literal["A", "B", "C"]] | None = None
    max_lines: int = Field(default=30, ge=1, le=200)
    notes: str | None = Field(default=None, max_length=500)


class CycleLineCountRequest(BaseModel):
    counted_qty: Decimal = Field(..., ge=0)
    scan_proof: ScanProofPayload | None = None


class CycleLineRecountRequest(BaseModel):
    recount_qty: Decimal = Field(..., ge=0)
    scan_proof: ScanProofPayload | None = None


@router.get("/plans")
async def list_cycle_plans(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    is_active: bool | None = Query(None),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await svc.list_plans(
        session,
        pagination=pagination,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        is_active=is_active,
    )
    return ok_response(items, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/plans", status_code=status.HTTP_201_CREATED)
async def create_cycle_plan(
    body: CyclePlanCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.create_plan(session, actor=actor, data=body.model_dump())
    return ok_response(data, request=request)


@router.get("/sessions")
async def list_cycle_sessions(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await svc.list_sessions(
        session,
        pagination=pagination,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        status_filter=status_filter,
    )
    return ok_response(items, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def create_cycle_session(
    body: CycleSessionCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_request")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.create_session(session, actor=actor, data=body.model_dump())
    return ok_response(data, request=request)


@router.get("/sessions/{session_id}")
async def get_cycle_session(
    session_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.get_session_detail(session, actor=actor, session_id=session_id)
    return ok_response(data, request=request)


@router.post("/sessions/{session_id}/start")
async def start_cycle_session(
    session_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_request")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.start_session(session, actor=actor, session_id=session_id)
    return ok_response(data, request=request)


@router.post("/sessions/{session_id}/lines/{line_id}/count")
async def submit_cycle_line_count(
    session_id: uuid.UUID,
    line_id: uuid.UUID,
    body: CycleLineCountRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_request")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data: dict[str, Any] = await svc.submit_line_count(
        session,
        actor=actor,
        session_id=session_id,
        line_id=line_id,
        counted_qty=body.counted_qty,
        scan_proof=body.scan_proof.model_dump() if body.scan_proof else None,
    )
    return ok_response(data, request=request)


@router.post("/sessions/{session_id}/lines/{line_id}/recount")
async def submit_cycle_line_recount(
    session_id: uuid.UUID,
    line_id: uuid.UUID,
    body: CycleLineRecountRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_request")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.submit_line_recount(
        session,
        actor=actor,
        session_id=session_id,
        line_id=line_id,
        recount_qty=body.recount_qty,
        scan_proof=body.scan_proof.model_dump() if body.scan_proof else None,
    )
    return ok_response(data, request=request)


@router.post("/sessions/{session_id}/approve")
async def approve_cycle_session(
    session_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.approve_session(session, actor=actor, session_id=session_id)
    return ok_response(data, request=request)


@router.post("/sessions/{session_id}/cancel")
async def cancel_cycle_session(
    session_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.cancel_session(session, actor=actor, session_id=session_id)
    return ok_response(data, request=request)

