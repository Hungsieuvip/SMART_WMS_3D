"""Milestone M3 Track C Router: Procurement (PR/PO/ASN), Replenishment Suggestions & Supplier Scorecards."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser, require_permissions, resolve_scoped_warehouse_ids
from app.api.v1.schemas.common import ok_response
from app.application.services import procurement_service as svc
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Procurement & Supplier Evaluation"])


# ---- Pydantic Schemas ----


class SupplierProductUpsertRequest(BaseModel):
    product_id: uuid.UUID
    supplier_sku: str | None = Field(default=None, max_length=64)
    unit_price: Decimal = Field(default=Decimal("0"), ge=0)
    moq: Decimal = Field(default=Decimal("1"), gt=0)
    order_multiple: Decimal = Field(default=Decimal("1"), gt=0)
    lead_time_days: int = Field(default=7, ge=0, le=365)
    is_preferred: bool = False
    is_active: bool = True


class ConvertSuggestionsRequest(BaseModel):
    suggestion_ids: list[uuid.UUID] = Field(min_length=1)
    needed_by: date
    notes: str | None = None


class DismissSuggestionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class PrItemPayload(BaseModel):
    product_id: uuid.UUID
    preferred_supplier_id: uuid.UUID | None = None
    requested_qty: Decimal = Field(gt=0)
    est_unit_price: Decimal | None = Field(default=None, ge=0)


class PrCreateRequest(BaseModel):
    warehouse_id: uuid.UUID
    needed_by: date
    source_type: str = Field(default="MANUAL", pattern=r"^(MANUAL|REPLENISHMENT)$")
    notes: str | None = None
    items: list[PrItemPayload] = Field(min_length=1)


class PrUpdateRequest(BaseModel):
    needed_by: date | None = None
    notes: str | None = None
    items: list[PrItemPayload] | None = None


class PrConvertToPoRequest(BaseModel):
    default_supplier_id: uuid.UUID | None = None


class PoItemPayload(BaseModel):
    product_id: uuid.UUID
    ordered_qty: Decimal = Field(gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)


class PoCreateRequest(BaseModel):
    warehouse_id: uuid.UUID
    supplier_id: uuid.UUID
    pr_id: uuid.UUID | None = None
    expected_delivery_date: date
    notes: str | None = None
    items: list[PoItemPayload] = Field(min_length=1)


class PoUpdateRequest(BaseModel):
    expected_delivery_date: date | None = None
    notes: str | None = None
    items: list[PoItemPayload] | None = None


class PoApproveRequest(BaseModel):
    use_workflow: bool = False


class PoInboundLinePayload(BaseModel):
    purchase_order_item_id: uuid.UUID
    expected_qty: Decimal = Field(gt=0)


class PoCreateInboundRequest(BaseModel):
    expected_date: date | None = None
    asn_number: str | None = Field(default=None, max_length=64)
    carrier_name: str | None = Field(default=None, max_length=120)
    vehicle_plate: str | None = Field(default=None, max_length=32)
    bol_number: str | None = Field(default=None, max_length=64)
    notes: str | None = None
    items: list[PoInboundLinePayload] = Field(default_factory=list)


class PoCloseRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=400)


# ---- Replenishment Suggestions ----


@router.get("/replenishment/suggestions")
async def list_replenishment_suggestions(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str = Query("OPEN", alias="status"),
    user: CurrentUser = Depends(require_permissions("optimization:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await svc.list_replenishment_suggestions(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, status_filter=status_filter
    )
    return ok_response(data, request=request)


@router.post("/replenishment/suggestions/refresh")
async def refresh_replenishment_suggestions(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    user: CurrentUser = Depends(require_permissions("optimization:run")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    data = await svc.generate_replenishment_suggestions(
        session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids
    )
    return ok_response(data, request=request)


@router.post("/replenishment/suggestions/convert-to-pr", status_code=status.HTTP_201_CREATED)
async def convert_suggestions_to_pr(
    body: ConvertSuggestionsRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("procurement:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.convert_suggestions_to_pr(
        session,
        actor=actor,
        suggestion_ids=body.suggestion_ids,
        needed_by=body.needed_by,
        notes=body.notes,
    )
    return ok_response(data, request=request)


@router.post("/replenishment/suggestions/{suggestion_id}/dismiss")
async def dismiss_suggestion(
    suggestion_id: uuid.UUID,
    request: Request,
    body: DismissSuggestionRequest | None = None,
    actor: CurrentUser = Depends(require_permissions("procurement:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.dismiss_replenishment_suggestion(
        session, actor=actor, suggestion_id=suggestion_id, reason=body.reason if body else None
    )
    return ok_response(data, request=request)


# ---- Purchase Requisitions (PR) ----


@router.get("/purchase-requisitions")
async def list_prs(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(require_permissions("procurement:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    return ok_response(
        await svc.list_purchase_requisitions(
            session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, status_filter=status_filter
        ),
        request=request,
    )


@router.post("/purchase-requisitions", status_code=status.HTTP_201_CREATED)
async def create_pr(
    body: PrCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("procurement:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_purchase_requisition(session, actor=actor, data=body.model_dump()),
        request=request,
    )


@router.get("/purchase-requisitions/{pr_id}")
async def get_pr(
    pr_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("procurement:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.get_purchase_requisition(session, pr_id=pr_id, actor=user), request=request)


@router.patch("/purchase-requisitions/{pr_id}")
async def update_pr(
    pr_id: uuid.UUID,
    body: PrUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("procurement:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.update_purchase_requisition(session, actor=actor, pr_id=pr_id, data=body.model_dump(exclude_unset=True)),
        request=request,
    )


@router.post("/purchase-requisitions/{pr_id}/submit")
async def submit_pr(
    pr_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("procurement:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.submit_purchase_requisition(session, actor=actor, pr_id=pr_id), request=request)


@router.post("/purchase-requisitions/{pr_id}/convert-to-po", status_code=status.HTTP_201_CREATED)
async def convert_pr_to_po(
    pr_id: uuid.UUID,
    request: Request,
    body: PrConvertToPoRequest | None = None,
    actor: CurrentUser = Depends(require_permissions("procurement:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.convert_pr_to_pos(
            session,
            actor=actor,
            pr_id=pr_id,
            default_supplier_id=body.default_supplier_id if body else None,
        ),
        request=request,
    )


# ---- Purchase Orders (PO) ----


@router.get("/purchase-orders")
async def list_pos(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    supplier_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(require_permissions("procurement:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    return ok_response(
        await svc.list_purchase_orders(
            session,
            warehouse_id=warehouse_id,
            scoped_warehouse_ids=scoped_wh_ids,
            supplier_id=supplier_id,
            status_filter=status_filter,
        ),
        request=request,
    )


@router.post("/purchase-orders", status_code=status.HTTP_201_CREATED)
async def create_po(
    body: PoCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("procurement:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_purchase_order(session, actor=actor, data=body.model_dump()),
        request=request,
    )


@router.get("/purchase-orders/{po_id}")
async def get_po(
    po_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("procurement:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.get_purchase_order(session, po_id=po_id, actor=user), request=request)


@router.patch("/purchase-orders/{po_id}")
async def update_po(
    po_id: uuid.UUID,
    body: PoUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("procurement:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.update_purchase_order(session, actor=actor, po_id=po_id, data=body.model_dump(exclude_unset=True)),
        request=request,
    )


@router.post("/purchase-orders/{po_id}/approve")
async def approve_po(
    po_id: uuid.UUID,
    request: Request,
    body: PoApproveRequest | None = None,
    actor: CurrentUser = Depends(require_permissions("procurement:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.approve_purchase_order(
            session, actor=actor, po_id=po_id, use_workflow=bool(body.use_workflow) if body else False
        ),
        request=request,
    )


@router.post("/purchase-orders/{po_id}/send")
async def send_po(
    po_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("procurement:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.send_purchase_order(session, actor=actor, po_id=po_id), request=request)


@router.post("/purchase-orders/{po_id}/create-inbound", status_code=status.HTTP_201_CREATED)
async def create_inbound_from_po(
    po_id: uuid.UUID,
    request: Request,
    body: PoCreateInboundRequest | None = None,
    actor: CurrentUser = Depends(require_permissions("inbound:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_inbound_from_po(
            session, actor=actor, po_id=po_id, data=body.model_dump() if body else {}
        ),
        request=request,
    )


@router.post("/purchase-orders/{po_id}/close")
async def close_po(
    po_id: uuid.UUID,
    request: Request,
    body: PoCloseRequest | None = None,
    actor: CurrentUser = Depends(require_permissions("procurement:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.close_purchase_order(session, actor=actor, po_id=po_id, reason=body.reason if body else None),
        request=request,
    )


# ---- Expected Receiving Schedule (Registered before /inbound-orders/{order_id}) ----


@router.get("/inbound-orders/expected-schedule")
async def expected_receiving_schedule(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    days_ahead: int = Query(30, ge=1, le=180),
    user: CurrentUser = Depends(require_permissions("inbound:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    return ok_response(
        await svc.get_expected_receiving_schedule(
            session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids, days_ahead=days_ahead
        ),
        request=request,
    )


# ---- Supplier Catalog & Persisted Scorecards (Registered before /suppliers/{supplier_id}) ----


@router.get("/suppliers/evaluations")
async def list_supplier_evaluations(
    request: Request,
    period_start: date | None = Query(None),
    period_end: date | None = Query(None),
    _user: CurrentUser = Depends(require_permissions("supplier:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.list_supplier_evaluations(session, period_start=period_start, period_end=period_end),
        request=request,
    )


@router.post("/suppliers/evaluations/recalculate")
async def recalculate_supplier_evaluations(
    request: Request,
    period_start: date | None = Query(None),
    period_end: date | None = Query(None),
    _actor: CurrentUser = Depends(require_permissions("supplier:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.compute_and_persist_supplier_scorecards(session, period_start=period_start, period_end=period_end),
        request=request,
    )


@router.get("/suppliers/{supplier_id}/scorecard")
async def get_supplier_scorecard(
    supplier_id: uuid.UUID,
    request: Request,
    _user: CurrentUser = Depends(require_permissions("supplier:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.get_supplier_scorecard_history(session, supplier_id=supplier_id), request=request)


@router.get("/suppliers/{supplier_id}/products")
async def list_supplier_products(
    supplier_id: uuid.UUID,
    request: Request,
    _user: CurrentUser = Depends(require_permissions("supplier:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.list_supplier_products(session, supplier_id=supplier_id), request=request)


@router.post("/suppliers/{supplier_id}/products", status_code=status.HTTP_201_CREATED)
async def upsert_supplier_product(
    supplier_id: uuid.UUID,
    body: SupplierProductUpsertRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("supplier:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.upsert_supplier_product(session, actor=actor, supplier_id=supplier_id, data=body.model_dump()),
        request=request,
    )

