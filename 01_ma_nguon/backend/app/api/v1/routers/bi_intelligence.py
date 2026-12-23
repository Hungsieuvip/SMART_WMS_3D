"""Milestone M2 Router: Advanced Inventory Intelligence (Track A), Executive BI (Track E) & Worker/DQ Admin."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser, require_permissions, resolve_scoped_warehouse_ids
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.common import ok_response
from app.application.services import analytics_etl_service as etl_svc
from app.application.services import bi_service as bi_svc
from app.application.services import inventory_intelligence_service as intel_svc
from app.domain.exceptions import ForbiddenException
from app.domain.solvers.inventory_intelligence_solvers import ForecastMethod
from app.infrastructure.db.session import get_async_session
from app.infrastructure.exporters import export_rows_to_xlsx

router = APIRouter(tags=["Inventory Intelligence & BI"])


# ==============================================================================
# REQUEST SCHEMAS
# ==============================================================================


class WarehousePolicyUpsertRequest(BaseModel):
    abc_class: Literal["A", "B", "C"] | None = None
    xyz_class: Literal["X", "Y", "Z"] | None = None
    abc_override_locked: bool | None = None
    target_service_level: Decimal | None = Field(default=None, gt=Decimal("0.500"), lt=Decimal("1.000"))
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    lead_time_stddev_days: Decimal | None = Field(default=None, ge=0, le=180)
    safety_stock_override: Decimal | None = Field(default=None, ge=0)
    rop_override: Decimal | None = Field(default=None, ge=0)
    min_stock_level: Decimal | None = Field(default=None, ge=0)
    max_stock_level: Decimal | None = Field(default=None, ge=0)
    moq: Decimal | None = Field(default=None, gt=0)
    order_multiple: Decimal | None = Field(default=None, gt=0)


class DemandForecastRunRequest(BaseModel):
    warehouse_id: uuid.UUID | None = None
    window_days: int = Field(default=90, ge=14, le=365)
    horizon_days: int = Field(default=30, ge=7, le=180)
    method: ForecastMethod | None = None


# ==============================================================================
# TRACK A: ADVANCED INVENTORY INTELLIGENCE
# ==============================================================================


@router.get("/intelligence/abc-xyz")
async def get_abc_xyz(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    abc_class: str | None = Query(None, pattern="^[ABCabc]$"),
    xyz_class: str | None = Query(None, pattern="^[XYZxyz]$"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data, total = await intel_svc.get_abc_xyz_report(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        abc_class=abc_class,
        xyz_class=xyz_class,
        search=pagination.search,
        pagination=pagination,
    )
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/intelligence/abc-xyz/recalculate")
async def recalculate_abc_xyz(
    request: Request,
    actor: CurrentUser = Depends(require_permissions("optimization:run")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await intel_svc.recalculate_abc_xyz(session, actor=actor)
    return ok_response(data, request=request)


@router.get("/intelligence/aging")
async def get_aging(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    category_id: uuid.UUID | None = Query(None),
    bucket: str | None = Query(None, pattern="^(0-30|31-60|61-90|91-180|180\\+)$"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data, total = await intel_svc.get_aging_report(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        category_id=category_id,
        bucket=bucket,
        pagination=pagination,
    )
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/intelligence/dead-stock")
async def get_dead_stock(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_flag: str | None = Query(None, pattern="^(SLOW_MOVING|DEAD_STOCK|EXPIRY_EXCEEDS_DEMAND)$"),
    fmt: str = Query("json", alias="format", pattern="^(json|xlsx)$"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    if fmt == "xlsx":
        if "report:export" not in user.permissions:
            raise ForbiddenException("Không đủ quyền xuất tệp (thiếu: report:export).", code="PERMISSION_DENIED")
        rows, _ = await intel_svc.get_dead_stock_report(
            session,
            warehouse_id=warehouse_id,
            scoped_warehouse_ids=scoped_wh_ids,
            status_flag=status_flag,
            pagination=pagination,
            unpaged=True,
        )
        headers = [
            "Warehouse",
            "SKU",
            "Product",
            "TotalQty",
            "ValueVND",
            "MaxAgeDays",
            "DaysSinceOutbound",
            "Flag",
            "ExpiryWasteQty",
            "ExpiryWasteVND",
        ]
        table = [
            [
                r["warehouse_code"],
                r["sku"],
                r["product_name"],
                r["total_qty"],
                r["total_value_vnd"],
                r["max_age_days"],
                r["days_since_last_outbound"] if r["days_since_last_outbound"] is not None else "-",
                r["status_flag"],
                r["projected_expiry_waste_qty"],
                r["projected_expiry_waste_vnd"],
            ]
            for r in rows
        ]
        content = await asyncio.to_thread(export_rows_to_xlsx, "Dead_Stock_Report", headers, table)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="Dead_Stock_Report.xlsx"'},
        )

    items, total = await intel_svc.get_dead_stock_report(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        status_flag=status_flag,
        pagination=pagination,
    )
    return ok_response(items, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/intelligence/turnover")
async def get_turnover(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    window_days: int = Query(90, ge=7, le=365),
    category_id: uuid.UUID | None = Query(None),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await intel_svc.get_turnover_report(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        window_days=window_days,
        category_id=category_id,
    )
    return ok_response(data, request=request)


@router.get("/intelligence/stockout-risk")
async def get_stockout_risk(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    urgency: str | None = Query(None, pattern="^(CRITICAL|HIGH|MEDIUM|LOW)$"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await intel_svc.get_stockout_risk_report(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        urgency=urgency,
        pagination=pagination,
    )
    return ok_response(items, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/intelligence/overstock-risk")
async def get_overstock_risk(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await intel_svc.get_overstock_risk_report(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        pagination=pagination,
    )
    return ok_response(items, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/intelligence/warehouse-policies/{warehouse_id}/{product_id}")
async def get_policy(
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("product:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await intel_svc.get_warehouse_policy(
        session, warehouse_id=warehouse_id, product_id=product_id, actor=user
    )
    return ok_response(data, request=request)


@router.put("/intelligence/warehouse-policies/{warehouse_id}/{product_id}")
async def put_policy(
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    body: WarehousePolicyUpsertRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("product:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await intel_svc.upsert_warehouse_policy(
        session,
        actor=actor,
        warehouse_id=warehouse_id,
        product_id=product_id,
        data=body.model_dump(exclude_unset=True),
    )
    return ok_response(data, request=request)


@router.get("/demand-forecasts")
async def list_forecasts(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    method: str | None = Query(None, pattern="^(EWMA|HOLT_LINEAR|CROSTON_SBA)$"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("optimization:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await intel_svc.list_demand_forecasts(
        session,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        method=method,
        search=pagination.search,
        pagination=pagination,
    )
    return ok_response(items, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/demand-forecasts/run")
async def trigger_forecasts(
    body: DemandForecastRunRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("optimization:run")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await intel_svc.run_demand_forecasts(
        session,
        actor=actor,
        warehouse_id=body.warehouse_id,
        window_days=body.window_days,
        horizon_days=body.horizon_days,
        forced_method=body.method,
    )
    return ok_response(data, request=request)


# ==============================================================================
# TRACK E: BUSINESS INTELLIGENCE KPIs
# ==============================================================================


@router.get("/bi/kpis/overview")
async def bi_overview(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    user: CurrentUser = Depends(require_permissions("dashboard:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await bi_svc.get_bi_kpis_overview(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, from_date=from_date, to_date=to_date
    )
    return ok_response(data, request=request)


@router.get("/bi/fulfillment")
async def bi_fulfillment(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await bi_svc.get_bi_fulfillment(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, from_date=from_date, to_date=to_date
    )
    return ok_response(data, request=request)


@router.get("/bi/receiving")
async def bi_receiving(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await bi_svc.get_bi_receiving(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, from_date=from_date, to_date=to_date
    )
    return ok_response(data, request=request)


@router.get("/bi/dispatch")
async def bi_dispatch(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await bi_svc.get_bi_dispatch(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, from_date=from_date, to_date=to_date
    )
    return ok_response(data, request=request)


@router.get("/bi/productivity")
async def bi_productivity(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await bi_svc.get_bi_productivity(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, from_date=from_date, to_date=to_date
    )
    return ok_response(data, request=request)


@router.get("/bi/inventory-accuracy")
async def bi_inventory_accuracy(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await bi_svc.get_bi_inventory_accuracy(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, from_date=from_date, to_date=to_date
    )
    return ok_response(data, request=request)


@router.get("/bi/expiry-waste")
async def bi_expiry_waste(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await bi_svc.get_bi_expiry_waste(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids
    )
    return ok_response(data, request=request)


# ==============================================================================
# ADMIN BACKGROUND JOBS, ELT & DATA QUALITY MONITORING
# ==============================================================================


@router.get("/admin/jobs/runs")
async def get_admin_jobs(
    request: Request,
    limit: int = Query(30, ge=1, le=200),
    _user: CurrentUser = Depends(require_permissions("settings:read_sensitive")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await bi_svc.get_admin_jobs_and_dq(session, limit=limit)
    return ok_response(data, request=request)


@router.post("/admin/jobs/elt-run")
async def trigger_admin_elt(
    request: Request,
    backfill_days: int = Query(0, ge=0, le=365),
    actor: CurrentUser = Depends(require_permissions("settings:write")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Trigger immediate advisory-locked ELT & analytics mart refresh."""
    if backfill_days > 0:
        res = await etl_svc.execute_tracked_job(
            session,
            job_name="backfill_historical_analytics",
            worker_id=f"api:{actor.username}",
            runner=lambda s: etl_svc.backfill_historical_analytics(s, days=backfill_days),
        )
    else:
        res = await etl_svc.execute_tracked_job(
            session,
            job_name="elt_nightly_snapshot_and_marts",
            worker_id=f"api:{actor.username}",
            runner=etl_svc.run_nightly_analytics_cycle,
        )
    return ok_response(res, request=request)


@router.post("/admin/jobs/dq-run")
async def trigger_admin_dq(
    request: Request,
    actor: CurrentUser = Depends(require_permissions("settings:write")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Trigger all 8 automated Data Quality checks on-demand."""
    res = await etl_svc.execute_tracked_job(
        session,
        job_name="data_quality_checks",
        worker_id=f"api:{actor.username}",
        runner=etl_svc.run_data_quality_checks,
    )
    return ok_response(res, request=request)

