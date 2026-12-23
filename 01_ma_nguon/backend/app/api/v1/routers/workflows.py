"""Milestone M3 Track F Router: Multi-Level Approvals, Operational Exceptions, SLA & Scheduled Reports."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import (
    CurrentUser,
    get_current_operational_user,
    require_permissions,
    resolve_scoped_warehouse_ids,
)
from app.api.v1.schemas.common import ok_response
from app.application.services import workflow_service as svc
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Workflow Automation, Approvals, Exceptions & SLA"])


# ---- Schemas ----


class ApprovalLevelSpec(BaseModel):
    level: int = Field(ge=1, le=5)
    role: str = Field(min_length=2, max_length=40)


class ApprovalRuleCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    entity_type: str = Field(
        pattern=r"^(PURCHASE_REQUISITION|PURCHASE_ORDER|INVENTORY_ADJUSTMENT|STOCK_TRANSFER|BATCH_RECALL|OUTBOUND_ORDER)$"
    )
    min_amount_vnd: Decimal = Field(default=Decimal("0"), ge=0)
    max_amount_vnd: Decimal | None = Field(default=None, ge=0)
    required_levels: list[ApprovalLevelSpec] = Field(min_length=1)
    auto_approve_below_min: bool = False
    priority: int = Field(default=100, ge=1, le=1000)
    is_active: bool = True


class ApprovalRuleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    min_amount_vnd: Decimal | None = Field(default=None, ge=0)
    max_amount_vnd: Decimal | None = Field(default=None, ge=0)
    required_levels: list[ApprovalLevelSpec] | None = None
    auto_approve_below_min: bool | None = None
    priority: int | None = Field(default=None, ge=1, le=1000)
    is_active: bool | None = None


class ApprovalDecisionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class ApprovalRejectRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class ExceptionCreateRequest(BaseModel):
    exception_type: str = Field(
        pattern=r"^(SHORT_PICK|QC_FAIL|TRANSFER_VARIANCE|OVER_RECEIPT|EXPIRED_STOCK|SCAN_MISMATCH)$"
    )
    severity: str = Field(default="HIGH", pattern=r"^(LOW|MEDIUM|HIGH|CRITICAL)$")
    warehouse_id: uuid.UUID | None = None
    batch_id: uuid.UUID | None = None
    bin_id: uuid.UUID | None = None
    reference_type: str = Field(default="MANUAL", max_length=40)
    reference_id: uuid.UUID | None = None
    affected_qty: Decimal = Field(default=Decimal("0"), ge=0)
    title: str = Field(min_length=3, max_length=200)
    description: str | None = None
    assigned_to: uuid.UUID | None = None


class ExceptionUpdateRequest(BaseModel):
    status: str | None = Field(default=None, pattern=r"^(OPEN|IN_REVIEW|RESOLVED|CLOSED)$")
    severity: str | None = Field(default=None, pattern=r"^(LOW|MEDIUM|HIGH|CRITICAL)$")
    assigned_to: uuid.UUID | None = None
    description: str | None = None


class ExceptionResolveRequest(BaseModel):
    disposition: str = Field(pattern=r"^(REALLOCATE|SCRAP|RETURN_TO_VENDOR|REWORK|WRITE_OFF|RECOUNT)$")
    resolution_notes: str | None = Field(default=None, max_length=1000)


class SlaPolicyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    entity_type: str = Field(
        pattern=r"^(INBOUND_PUTAWAY|QC_INSPECTION|OUTBOUND_DISPATCH|RECALL_CONTAINMENT|APPROVAL_REQUEST)$"
    )
    trigger_status: str = Field(min_length=2, max_length=32)
    target_minutes: int = Field(gt=0)
    warning_minutes: int = Field(gt=0)
    escalation_chain: list[dict[str, Any]] = Field(default_factory=list)
    is_active: bool = True


class SlaPolicyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    target_minutes: int | None = Field(default=None, gt=0)
    warning_minutes: int | None = Field(default=None, gt=0)
    escalation_chain: list[dict[str, Any]] | None = None
    is_active: bool | None = None


class ScheduledReportCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    report_type: str = Field(
        pattern=r"^(BC01_INVENTORY_SUMMARY|BC02_EXPIRY_RISK|BC03_MOVEMENT_LEDGER|BC04_SUPPLIER_PERFORMANCE|BC05_SPACE_UTILIZATION|BC06_RECALL_TRACEABILITY)$"
    )
    format: str = Field(default="xlsx", pattern=r"^(xlsx|pdf)$")
    filters: dict[str, Any] = Field(default_factory=dict)
    cron_expression: str = Field(default="0 7 * * 1", min_length=5, max_length=64)
    recipient_emails: list[str] = Field(default_factory=list)
    is_active: bool = True


class ScheduledReportUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    format: str | None = Field(default=None, pattern=r"^(xlsx|pdf)$")
    filters: dict[str, Any] | None = None
    cron_expression: str | None = Field(default=None, min_length=5, max_length=64)
    recipient_emails: list[str] | None = None
    is_active: bool | None = None


# ---- Multi-Level Approvals ----


@router.get("/approvals/pending")
async def list_pending_approvals(
    request: Request,
    status_filter: str = Query("PENDING", alias="status"),
    include_all: bool = Query(False),
    actor: CurrentUser = Depends(get_current_operational_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.list_pending_approvals(
            session, actor=actor, status_filter=status_filter, include_all=include_all
        ),
        request=request,
    )


@router.get("/approvals/{request_id}")
async def get_approval_detail(
    request_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(get_current_operational_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.get_approval_request_detail(session, request_id=request_id, actor=actor),
        request=request,
    )


@router.post("/approvals/{request_id}/approve")
async def approve_request(
    request_id: uuid.UUID,
    request: Request,
    body: ApprovalDecisionRequest | None = None,
    actor: CurrentUser = Depends(get_current_operational_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.approve_approval_request(
            session, actor=actor, request_id=request_id, note=body.note if body else None
        ),
        request=request,
    )


@router.post("/approvals/{request_id}/reject")
async def reject_request(
    request_id: uuid.UUID,
    body: ApprovalRejectRequest,
    request: Request,
    actor: CurrentUser = Depends(get_current_operational_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.reject_approval_request(session, actor=actor, request_id=request_id, reason=body.reason),
        request=request,
    )


@router.get("/approval-rules")
async def list_approval_rules(
    request: Request,
    entity_type: str | None = Query(None),
    _actor: CurrentUser = Depends(require_permissions("dashboard:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.list_approval_rules(session, entity_type=entity_type), request=request)


@router.post("/approval-rules", status_code=status.HTTP_201_CREATED)
async def create_approval_rule(
    body: ApprovalRuleCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("workflow:manage")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_approval_rule(session, actor=actor, data=body.model_dump()),
        request=request,
    )


@router.patch("/approval-rules/{rule_id}")
async def update_approval_rule(
    rule_id: uuid.UUID,
    body: ApprovalRuleUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("workflow:manage")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.update_approval_rule(
            session, actor=actor, rule_id=rule_id, data=body.model_dump(exclude_unset=True)
        ),
        request=request,
    )


# ---- Operational Exceptions Queue ----


@router.get("/exceptions")
async def list_exceptions(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    exception_type: str | None = Query(None),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    return ok_response(
        await svc.list_exceptions(
            session,
            warehouse_id=warehouse_id,
            scoped_warehouse_ids=scoped_wh_ids,
            status_filter=status_filter,
            exception_type=exception_type,
        ),
        request=request,
    )


@router.post("/exceptions", status_code=status.HTTP_201_CREATED)
async def create_exception(
    body: ExceptionCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_exception(session, actor=actor, data=body.model_dump()),
        request=request,
    )


@router.patch("/exceptions/{exception_id}")
async def update_exception(
    exception_id: uuid.UUID,
    body: ExceptionUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("workflow:manage")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.update_exception(
            session, actor=actor, exception_id=exception_id, data=body.model_dump(exclude_unset=True)
        ),
        request=request,
    )


@router.post("/exceptions/{exception_id}/resolve")
async def resolve_exception(
    exception_id: uuid.UUID,
    body: ExceptionResolveRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("workflow:manage")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.resolve_exception(
            session,
            actor=actor,
            exception_id=exception_id,
            disposition=body.disposition,
            resolution_notes=body.resolution_notes,
        ),
        request=request,
    )


# ---- SLA Policies & Dashboard ----


@router.get("/sla/policies")
async def list_sla_policies(
    request: Request,
    _user: CurrentUser = Depends(require_permissions("dashboard:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.list_sla_policies(session), request=request)


@router.post("/sla/policies", status_code=status.HTTP_201_CREATED)
async def create_sla_policy(
    body: SlaPolicyCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("workflow:manage")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_sla_policy(session, actor=actor, data=body.model_dump()),
        request=request,
    )


@router.patch("/sla/policies/{policy_id}")
async def update_sla_policy(
    policy_id: uuid.UUID,
    body: SlaPolicyUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("workflow:manage")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.update_sla_policy(
            session, actor=actor, policy_id=policy_id, data=body.model_dump(exclude_unset=True)
        ),
        request=request,
    )


@router.get("/sla/dashboard")
async def sla_dashboard(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    refresh: bool = Query(True),
    user: CurrentUser = Depends(require_permissions("dashboard:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    return ok_response(
        await svc.get_sla_dashboard(
            session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, refresh=refresh
        ),
        request=request,
    )


# ---- Scheduled Reports ----


@router.get("/scheduled-reports")
async def list_scheduled_reports(
    request: Request,
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.list_scheduled_reports(session, actor=user), request=request)


@router.post("/scheduled-reports", status_code=status.HTTP_201_CREATED)
async def create_scheduled_report(
    body: ScheduledReportCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("report:export")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_scheduled_report(session, actor=actor, data=body.model_dump()),
        request=request,
    )


@router.patch("/scheduled-reports/{report_id}")
async def update_scheduled_report(
    report_id: uuid.UUID,
    body: ScheduledReportUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("report:export")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.update_scheduled_report(
            session, actor=actor, report_id=report_id, data=body.model_dump(exclude_unset=True)
        ),
        request=request,
    )


@router.delete("/scheduled-reports/{report_id}")
async def delete_scheduled_report(
    report_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("report:export")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.delete_scheduled_report(session, actor=actor, report_id=report_id),
        request=request,
    )


@router.post("/scheduled-reports/{report_id}/run-now")
async def run_scheduled_report_now(
    report_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("report:export")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.run_scheduled_report_now(session, report_id=report_id, actor=actor),
        request=request,
    )


@router.get("/scheduled-reports/{report_id}/runs")
async def list_scheduled_report_runs(
    report_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("report:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.list_scheduled_report_runs(session, report_id=report_id, actor=user), request=request)


@router.get("/scheduled-reports/runs/{run_id}/download")
async def download_scheduled_report_run(
    run_id: uuid.UUID,
    user: CurrentUser = Depends(require_permissions("report:export")),
    session: AsyncSession = Depends(get_async_session),
) -> Response:
    fname, media_type, content = await svc.get_scheduled_report_run_file(session, run_id=run_id, actor=user)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )
