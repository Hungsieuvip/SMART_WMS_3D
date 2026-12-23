"""Warehouses, 4-Level Storage Locations & 3D Digital Twin router (MOD-05 & MOD-13)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import (
    CurrentUser,
    enforce_warehouse_scope,
    get_client_ip,
    require_permissions,
    resolve_scoped_warehouse_ids,
)
from app.api.v1.schemas.common import ok_response
from app.api.v1.schemas.master_warehouse import (
    BinCreateRequest,
    BinUpdateRequest,
    LayoutUpdateRequest,
    LevelCreateRequest,
    RackCreateRequest,
    WarehouseCreateRequest,
    WarehouseUpdateRequest,
    ZoneCreateRequest,
)
from app.application.services import warehouse_service
from app.core.feature_flags import require_feature
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Warehouses & 3D Digital Twin"])


class ZoneUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    color_hex: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    temp_min_c: Decimal | None = None
    temp_max_c: Decimal | None = None
    is_active: bool | None = None


class RackUpdateRequest(BaseModel):
    aisle_code: str | None = Field(default=None, min_length=1, max_length=16)
    max_load_kg: Decimal | None = Field(default=None, gt=0)
    rotation_y_deg: Decimal | None = Field(default=None, ge=0, lt=360)


class LevelUpdateRequest(BaseModel):
    max_load_kg: Decimal | None = Field(default=None, gt=0)
    is_ergonomic_zone: bool | None = None


@router.get("/warehouses")
async def list_warehouses(
    request: Request,
    user: CurrentUser = Depends(require_permissions("warehouse:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, None)
    return ok_response(
        await warehouse_service.list_warehouses(session, scoped_warehouse_ids=scoped_wh_ids),
        request=request,
    )


@router.post("/warehouses", status_code=status.HTTP_201_CREATED)
async def create_warehouse(
    body: WarehouseCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.create_warehouse(
        session,
        actor=actor,
        data=body.model_dump(),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.patch("/warehouses/{warehouse_id}")
async def update_warehouse(
    warehouse_id: uuid.UUID,
    body: WarehouseUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.update_warehouse(
        session,
        actor=actor,
        warehouse_id=warehouse_id,
        data=body.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/warehouses/{warehouse_id}/topology")
async def get_warehouse_topology(
    warehouse_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("warehouse:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    enforce_warehouse_scope(user, warehouse_id)
    data = await warehouse_service.get_warehouse_topology(session, warehouse_id)
    return ok_response(data, request=request)


@router.patch("/zones/{zone_id}")
async def update_zone(
    zone_id: uuid.UUID,
    body: ZoneUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.update_zone(
        session, actor=actor, zone_id=zone_id, data=body.model_dump(exclude_unset=True)
    )
    return ok_response(data, request=request)


@router.patch("/racks/{rack_id}")
async def update_rack(
    rack_id: uuid.UUID,
    body: RackUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.update_rack(
        session, actor=actor, rack_id=rack_id, data=body.model_dump(exclude_unset=True)
    )
    return ok_response(data, request=request)


@router.patch("/levels/{level_id}")
async def update_level(
    level_id: uuid.UUID,
    body: LevelUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.update_level(
        session, actor=actor, level_id=level_id, data=body.model_dump(exclude_unset=True)
    )
    return ok_response(data, request=request)


@router.post("/warehouses/{warehouse_id}/zones", status_code=status.HTTP_201_CREATED)
async def create_zone(
    warehouse_id: uuid.UUID,
    body: ZoneCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.create_zone(session, actor=actor, warehouse_id=warehouse_id, data=body.model_dump())
    return ok_response(data, request=request)


@router.post("/zones/{zone_id}/racks", status_code=status.HTTP_201_CREATED)
async def create_rack(
    zone_id: uuid.UUID,
    body: RackCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.create_rack(session, actor=actor, zone_id=zone_id, data=body.model_dump())
    return ok_response(data, request=request)


@router.post("/racks/{rack_id}/levels", status_code=status.HTTP_201_CREATED)
async def create_level(
    rack_id: uuid.UUID,
    body: LevelCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.create_level(session, actor=actor, rack_id=rack_id, data=body.model_dump())
    return ok_response(data, request=request)


@router.post("/levels/{level_id}/bins", status_code=status.HTTP_201_CREATED)
async def create_bin(
    level_id: uuid.UUID,
    body: BinCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.create_bin(session, actor=actor, level_id=level_id, data=body.model_dump())
    return ok_response(data, request=request)


@router.get("/bins")
async def list_bins(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    bin_type: str | None = Query(None),
    user: CurrentUser = Depends(require_permissions("warehouse:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await warehouse_service.list_bins(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        status=status_filter,
        bin_type=bin_type,
    )
    return ok_response(data, request=request)


@router.patch("/bins/{bin_id}")
async def update_bin(
    bin_id: uuid.UUID,
    body: BinUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("warehouse:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.update_bin(
        session, actor=actor, bin_id=bin_id, data=body.model_dump(exclude_unset=True)
    )
    return ok_response(data, request=request)


class TwinSimulateRequest(BaseModel):
    scenario_type: str = Field(pattern=r"^(SLOTTING_PREVIEW|REBALANCE_PREVIEW|INBOUND_WAVE_FIT)$")
    params: dict[str, Any] = Field(default_factory=dict)


@router.get("/digital-twin/warehouses/{warehouse_id}/scene")
async def get_3d_scene(
    warehouse_id: uuid.UUID,
    request: Request,
    response: Response,
    user: CurrentUser = Depends(require_permissions("digital_twin:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    enforce_warehouse_scope(user, warehouse_id)
    data = await warehouse_service.get_digital_twin_scene(session, warehouse_id)
    etag = str(data.get("etag", ""))
    if etag:
        response.headers["ETag"] = etag
        inm = request.headers.get("if-none-match")
        if inm and inm.strip() == etag:
            return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})
    return ok_response(data, request=request)


@router.get("/digital-twin/warehouses/{warehouse_id}/utilization")
async def get_3d_utilization(
    warehouse_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("digital_twin:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    enforce_warehouse_scope(user, warehouse_id)
    data = await warehouse_service.get_digital_twin_utilization(session, warehouse_id)
    return ok_response(data, request=request)


@router.get("/digital-twin/warehouses/{warehouse_id}/picking-path/{outbound_order_id}")
async def get_3d_picking_path(
    warehouse_id: uuid.UUID,
    outbound_order_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("digital_twin:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    enforce_warehouse_scope(user, warehouse_id)
    data = await warehouse_service.get_digital_twin_picking_path(
        session, warehouse_id=warehouse_id, outbound_order_id=outbound_order_id
    )
    return ok_response(data, request=request)


@router.get(
    "/digital-twin/warehouses/{warehouse_id}/playback",
    dependencies=[Depends(require_feature("FEATURE_TWIN_PLAYBACK"))],
)
async def get_3d_playback(
    warehouse_id: uuid.UUID,
    request: Request,
    from_ts: datetime | None = Query(None),
    to_ts: datetime | None = Query(None),
    event_types: str | None = Query(None, description="Comma-separated event types"),
    cursor: int | None = Query(None),
    limit: int = Query(150, ge=1, le=500),
    user: CurrentUser = Depends(require_permissions("digital_twin:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    enforce_warehouse_scope(user, warehouse_id)
    types_list = [t.strip().upper() for t in event_types.split(",") if t.strip()] if event_types else None
    data = await warehouse_service.get_digital_twin_playback(
        session,
        warehouse_id=warehouse_id,
        from_ts=from_ts,
        to_ts=to_ts,
        event_types=types_list,
        cursor_seq=cursor,
        limit=limit,
    )
    return ok_response(data, request=request)


@router.post(
    "/digital-twin/warehouses/{warehouse_id}/simulate",
    dependencies=[Depends(require_feature("FEATURE_TWIN_WHATIF"))],
)
async def simulate_3d_what_if(
    warehouse_id: uuid.UUID,
    body: TwinSimulateRequest,
    request: Request,
    user: CurrentUser = Depends(require_permissions("optimization:run")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    enforce_warehouse_scope(user, warehouse_id)
    data = await warehouse_service.simulate_digital_twin_what_if(
        session,
        warehouse_id=warehouse_id,
        scenario_type=body.scenario_type,
        params=body.params,
    )
    return ok_response(data, request=request)


@router.patch("/digital-twin/warehouses/{warehouse_id}/layout")
async def update_3d_layout(
    warehouse_id: uuid.UUID,
    body: LayoutUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("digital_twin:layout_edit")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await warehouse_service.update_warehouse_layout(
        session,
        actor=actor,
        warehouse_id=warehouse_id,
        racks_payload=[r.model_dump() for r in body.racks],
    )
    return ok_response(data, request=request)
