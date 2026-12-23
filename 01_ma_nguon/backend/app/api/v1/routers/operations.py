"""Operations routers: Inbound, QC, Sales Orders, Outbound (FEFO/FIFO), Stock Transfers."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies.auth import (
    CurrentUser,
    enforce_warehouse_scope,
    require_permissions,
    resolve_scoped_warehouse_ids,
)
from app.api.dependencies.pagination import PaginationParams, apply_sorting, escape_like
from app.api.v1.schemas.common import ok_response
from app.api.v1.schemas.operations import (
    CreateOutboundFromSORequest,
    InboundOrderCreateRequest,
    InboundOrderUpdateRequest,
    InboundPutawayRequest,
    InboundReceiveRequest,
    OutboundOrderCreateRequest,
    PickCompleteRequest,
    QcInspectRequest,
    QcOverrideRequest,
    SalesOrderCreateRequest,
    StockTransferCompleteRequest,
    StockTransferCreateRequest,
    StockTransferDispatchRequest,
)
from app.application.services import operations_service as svc
from app.domain.exceptions import ForbiddenException, NotFoundException
from app.infrastructure.db.models import (
    Batch,
    InboundOrder,
    InboundOrderItem,
    OutboundOrder,
    OutboundOrderItem,
    PickTask,
    QualityInspection,
    SalesOrder,
    SalesOrderItem,
    StockTransfer,
    StockTransferItem,
)
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Warehouse Operations & QC"])
sales_orders_router = APIRouter(tags=["Sales Orders"])


# ---- MOD-07: Inbound ----
@router.get("/inbound-orders")
async def list_inbound(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("inbound:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(InboundOrder)
    cstmt = select(func.count()).select_from(InboundOrder)
    if scoped_wh_ids is not None:
        stmt = stmt.where(InboundOrder.warehouse_id.in_(scoped_wh_ids))
        cstmt = cstmt.where(InboundOrder.warehouse_id.in_(scoped_wh_ids))
    if status_filter:
        stmt = stmt.where(InboundOrder.status == status_filter)
        cstmt = cstmt.where(InboundOrder.status == status_filter)
    if pagination.search:
        pat = f"%{escape_like(pagination.search)}%"
        stmt = stmt.where(InboundOrder.order_code.ilike(pat))
        cstmt = cstmt.where(InboundOrder.order_code.ilike(pat))
    total = int(await session.scalar(cstmt) or 0)
    stmt = apply_sorting(
        stmt,
        {
            "created_at": InboundOrder.created_at,
            "expected_date": InboundOrder.expected_date,
            "order_code": InboundOrder.order_code,
            "total_amount": InboundOrder.total_amount,
            "status": InboundOrder.status,
        },
        sort_by=pagination.sort_by,
        sort_dir=pagination.sort_dir,
        default_order=InboundOrder.created_at.desc(),
    )
    rows = (
        (
            await session.execute(
                stmt.options(
                    selectinload(InboundOrder.items).joinedload(InboundOrderItem.product),
                    selectinload(InboundOrder.items).joinedload(InboundOrderItem.batch),
                    selectinload(InboundOrder.items).joinedload(InboundOrderItem.target_bin),
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(o.id),
            "order_code": o.order_code,
            "purchase_order_id": str(o.purchase_order_id) if o.purchase_order_id else None,
            "asn_number": o.asn_number,
            "carrier_name": o.carrier_name,
            "vehicle_plate": o.vehicle_plate,
            "warehouse_id": str(o.warehouse_id),
            "supplier_id": str(o.supplier_id),
            "status": o.status,
            "expected_date": o.expected_date.isoformat(),
            "total_amount": str(o.total_amount),
            "row_version": o.row_version,
            "items": [
                {
                    "id": str(it.id),
                    "product_id": str(it.product_id),
                    "sku": it.product.sku if it.product else None,
                    "product_name": it.product.name if it.product else None,
                    "batch_id": str(it.batch_id) if it.batch_id else None,
                    "batch_code": it.batch.batch_code if it.batch else None,
                    "target_bin_id": str(it.target_bin_id) if it.target_bin_id else None,
                    "target_bin_code": it.target_bin.code if it.target_bin else None,
                    "expected_qty": str(it.expected_qty),
                    "received_qty": str(it.received_qty),
                    "accepted_qty": str(it.accepted_qty),
                    "verified_by_scan": it.verified_by_scan,
                }
                for it in o.items
            ],
        }
        for o in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/inbound-orders", status_code=status.HTTP_201_CREATED)
async def create_inbound(
    body: InboundOrderCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inbound:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.create_inbound_order(session, actor=actor, data=body.model_dump()), request=request)


@router.get("/inbound-orders/{order_id}")
async def get_inbound_detail(
    order_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("inbound:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    o = await session.scalar(
        select(InboundOrder)
        .where(InboundOrder.id == order_id)
        .options(
            selectinload(InboundOrder.items).joinedload(InboundOrderItem.product),
            selectinload(InboundOrder.items).joinedload(InboundOrderItem.batch),
            selectinload(InboundOrder.items).joinedload(InboundOrderItem.target_bin),
        )
    )
    if not o:
        raise NotFoundException("Không tìm thấy phiếu nhập kho.")
    enforce_warehouse_scope(user, o.warehouse_id)
    return ok_response(
        {
            "id": str(o.id),
            "order_code": o.order_code,
            "purchase_order_id": str(o.purchase_order_id) if o.purchase_order_id else None,
            "asn_number": o.asn_number,
            "carrier_name": o.carrier_name,
            "vehicle_plate": o.vehicle_plate,
            "bol_number": o.bol_number,
            "warehouse_id": str(o.warehouse_id),
            "supplier_id": str(o.supplier_id),
            "status": o.status,
            "expected_date": o.expected_date.isoformat(),
            "received_at": o.received_at.isoformat() if o.received_at else None,
            "total_amount": str(o.total_amount),
            "notes": o.notes,
            "row_version": o.row_version,
            "items": [
                {
                    "id": str(it.id),
                    "product_id": str(it.product_id),
                    "sku": it.product.sku if it.product else None,
                    "product_name": it.product.name if it.product else None,
                    "batch_id": str(it.batch_id) if it.batch_id else None,
                    "batch_code": it.batch.batch_code if it.batch else None,
                    "target_bin_id": str(it.target_bin_id) if it.target_bin_id else None,
                    "target_bin_code": it.target_bin.code if it.target_bin else None,
                    "expected_qty": str(it.expected_qty),
                    "received_qty": str(it.received_qty),
                    "accepted_qty": str(it.accepted_qty),
                    "rejected_qty": str(it.rejected_qty),
                    "unit_price": str(it.unit_price),
                    "verified_by_scan": it.verified_by_scan,
                }
                for it in o.items
            ],
        },
        request=request,
    )


@router.patch("/inbound-orders/{order_id}")
async def update_inbound(
    order_id: uuid.UUID,
    body: InboundOrderUpdateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inbound:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.update_inbound_order(
            session, actor=actor, order_id=order_id, data=body.model_dump(exclude_unset=True)
        ),
        request=request,
    )


@router.post("/inbound-orders/{order_id}/cancel")
async def cancel_inbound(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inbound:cancel")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.cancel_inbound_order(session, actor=actor, order_id=order_id), request=request)


@router.post("/inbound-orders/{order_id}/confirm")
async def confirm_inbound(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inbound:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.confirm_inbound_order(session, actor=actor, order_id=order_id), request=request)


@router.post("/inbound-orders/{order_id}/receive")
async def receive_inbound(
    order_id: uuid.UUID,
    body: InboundReceiveRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inbound:receive")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.receive_inbound_order(
            session, actor=actor, order_id=order_id, items_payload=[i.model_dump() for i in body.items]
        ),
        request=request,
    )


@router.post("/inbound-orders/{order_id}/putaway")
async def putaway_inbound(
    order_id: uuid.UUID,
    body: InboundPutawayRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inbound:putaway")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.putaway_inbound_order(
            session, actor=actor, order_id=order_id, allocations=[a.model_dump() for a in body.allocations]
        ),
        request=request,
    )


# ---- MOD-10: Quality Control ----
@router.get("/qc-inspections")
async def list_qc(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    result_filter: str | None = Query(None, alias="result"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("qc:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(QualityInspection)
    cstmt = select(func.count()).select_from(QualityInspection)
    if scoped_wh_ids is not None:
        stmt = stmt.where(QualityInspection.warehouse_id.in_(scoped_wh_ids))
        cstmt = cstmt.where(QualityInspection.warehouse_id.in_(scoped_wh_ids))
    if result_filter:
        stmt = stmt.where(QualityInspection.result == result_filter)
        cstmt = cstmt.where(QualityInspection.result == result_filter)
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(QualityInspection.inspected_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(q.id),
            "inspection_code": q.inspection_code,
            "batch_id": str(q.batch_id),
            "result": q.result,
            "inspected_qty": str(q.inspected_qty),
            "passed_qty": str(q.passed_qty),
            "failed_qty": str(q.failed_qty),
            "overridden_by": str(q.overridden_by) if q.overridden_by else None,
        }
        for q in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/qc-inspections", status_code=status.HTTP_201_CREATED)
async def create_qc(
    body: QcInspectRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("qc:inspect")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.create_qc_inspection(session, actor=actor, data=body.model_dump()), request=request)


@router.post("/qc-inspections/{qc_id}/override")
async def override_qc(
    qc_id: uuid.UUID,
    body: QcOverrideRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("qc:override")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.override_qc_inspection(
            session,
            actor=actor,
            qc_id=qc_id,
            new_result=body.new_result,
            passed_qty=body.passed_qty,
            failed_qty=body.failed_qty,
            override_reason=body.override_reason,
        ),
        request=request,
    )


# ---- MOD-12: Sales Orders ----
@sales_orders_router.get("/sales-orders")
async def list_sales_orders(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("sales_order:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(SalesOrder)
    cstmt = select(func.count()).select_from(SalesOrder)
    if scoped_wh_ids is not None:
        stmt = stmt.where(SalesOrder.warehouse_id.in_(scoped_wh_ids))
        cstmt = cstmt.where(SalesOrder.warehouse_id.in_(scoped_wh_ids))
    if status_filter:
        stmt = stmt.where(SalesOrder.status == status_filter)
        cstmt = cstmt.where(SalesOrder.status == status_filter)
    if pagination.search:
        pat = f"%{escape_like(pagination.search)}%"
        cond = SalesOrder.order_code.ilike(pat) | SalesOrder.customer_name.ilike(pat) | SalesOrder.customer_code.ilike(pat)
        stmt = stmt.where(cond)
        cstmt = cstmt.where(cond)
    total = int(await session.scalar(cstmt) or 0)
    stmt = apply_sorting(
        stmt,
        {
            "created_at": SalesOrder.created_at,
            "due_date": SalesOrder.due_date,
            "order_code": SalesOrder.order_code,
            "total_amount": SalesOrder.total_amount,
            "priority": SalesOrder.priority,
            "status": SalesOrder.status,
        },
        sort_by=pagination.sort_by,
        sort_dir=pagination.sort_dir,
        default_order=SalesOrder.created_at.desc(),
    )
    rows = (
        (
            await session.execute(
                stmt.offset(pagination.offset).limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(o.id),
            "order_code": o.order_code,
            "warehouse_id": str(o.warehouse_id),
            "customer_code": o.customer_code,
            "customer_name": o.customer_name,
            "status": o.status,
            "priority": o.priority,
            "due_date": o.due_date.isoformat(),
            "total_amount": str(o.total_amount),
            "row_version": o.row_version,
        }
        for o in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@sales_orders_router.get("/sales-orders/{order_id}")
async def get_sales_order_detail(
    order_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("sales_order:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    so = await session.scalar(
        select(SalesOrder)
        .where(SalesOrder.id == order_id)
        .options(
            selectinload(SalesOrder.items).joinedload(SalesOrderItem.product),
            selectinload(SalesOrder.outbound_orders),
        )
    )
    if not so:
        raise NotFoundException("Không tìm thấy đơn bán hàng.")
    if so.warehouse_id is not None:
        enforce_warehouse_scope(user, so.warehouse_id)
    return ok_response(
        {
            "id": str(so.id),
            "order_code": so.order_code,
            "warehouse_id": str(so.warehouse_id),
            "customer_code": so.customer_code,
            "customer_name": so.customer_name,
            "customer_phone": so.customer_phone,
            "shipping_address": so.shipping_address,
            "priority": so.priority,
            "status": so.status,
            "due_date": so.due_date.isoformat(),
            "total_amount": str(so.total_amount),
            "row_version": so.row_version,
            "items": [
                {
                    "id": str(it.id),
                    "product_id": str(it.product_id),
                    "sku": it.product.sku if it.product else None,
                    "product_name": it.product.name if it.product else None,
                    "ordered_qty": str(it.ordered_qty),
                    "allocated_qty": str(it.allocated_qty),
                    "shipped_qty": str(it.shipped_qty),
                    "unit_price": str(it.unit_price),
                }
                for it in so.items
            ],
            "outbound_orders": [
                {"id": str(oo.id), "order_code": oo.order_code, "status": oo.status} for oo in so.outbound_orders
            ],
        },
        request=request,
    )


@sales_orders_router.post("/sales-orders/{order_id}/confirm")
async def confirm_sales_order(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("sales_order:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.confirm_sales_order(session, actor=actor, order_id=order_id), request=request)


@sales_orders_router.post("/sales-orders/{order_id}/cancel")
async def cancel_sales_order(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("sales_order:cancel")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.cancel_sales_order(session, actor=actor, order_id=order_id), request=request)


@sales_orders_router.post("/sales-orders/{order_id}/create-outbound", status_code=status.HTTP_201_CREATED)
async def spawn_outbound_from_so(
    order_id: uuid.UUID,
    request: Request,
    body: CreateOutboundFromSORequest | None = Body(default=None),
    actor: CurrentUser = Depends(require_permissions("outbound:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.create_outbound_from_sales_order(
            session,
            actor=actor,
            order_id=order_id,
            picking_strategy=body.picking_strategy if body else "FEFO",
            notes=body.notes if body else None,
        ),
        request=request,
    )


@sales_orders_router.post("/sales-orders", status_code=status.HTTP_201_CREATED)
async def create_sales_order(
    body: SalesOrderCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("sales_order:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.create_sales_order(session, actor=actor, data=body.model_dump()), request=request)


# ---- MOD-08: Outbound ----
@router.get("/outbound-orders")
async def list_outbound(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("outbound:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(OutboundOrder)
    cstmt = select(func.count()).select_from(OutboundOrder)
    if scoped_wh_ids is not None:
        stmt = stmt.where(OutboundOrder.warehouse_id.in_(scoped_wh_ids))
        cstmt = cstmt.where(OutboundOrder.warehouse_id.in_(scoped_wh_ids))
    if status_filter:
        stmt = stmt.where(OutboundOrder.status == status_filter)
        cstmt = cstmt.where(OutboundOrder.status == status_filter)
    if pagination.search:
        pat = f"%{escape_like(pagination.search)}%"
        stmt = stmt.where(OutboundOrder.order_code.ilike(pat))
        cstmt = cstmt.where(OutboundOrder.order_code.ilike(pat))
    total = int(await session.scalar(cstmt) or 0)
    stmt = apply_sorting(
        stmt,
        {
            "created_at": OutboundOrder.created_at,
            "order_code": OutboundOrder.order_code,
            "status": OutboundOrder.status,
            "dispatched_at": OutboundOrder.dispatched_at,
        },
        sort_by=pagination.sort_by,
        sort_dir=pagination.sort_dir,
        default_order=OutboundOrder.created_at.desc(),
    )
    rows = (
        (
            await session.execute(
                stmt.options(
                    selectinload(OutboundOrder.pick_tasks).joinedload(PickTask.bin),
                    selectinload(OutboundOrder.pick_tasks).joinedload(PickTask.batch).joinedload(Batch.product),
                    selectinload(OutboundOrder.items),
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(o.id),
            "order_code": o.order_code,
            "warehouse_id": str(o.warehouse_id),
            "picking_strategy": o.picking_strategy,
            "status": o.status,
            "row_version": o.row_version,
            "pick_tasks": [
                {
                    "id": str(pt.id),
                    "task_code": pt.task_code,
                    "sequence_order": pt.sequence_order,
                    "bin_id": str(pt.bin_id),
                    "bin_code": pt.bin.code if pt.bin else None,
                    "batch_id": str(pt.batch_id),
                    "batch_code": pt.batch.batch_code if pt.batch else None,
                    "expiry_date": pt.batch.expiry_date.isoformat() if pt.batch and pt.batch.expiry_date else None,
                    "sku": pt.batch.product.sku if pt.batch and pt.batch.product else None,
                    "product_name": pt.batch.product.name if pt.batch and pt.batch.product else None,
                    "qty_to_pick": str(pt.qty_to_pick),
                    "qty_picked": str(pt.qty_picked),
                    "status": pt.status,
                    "started_at": pt.started_at.isoformat() if pt.started_at else None,
                    "completed_at": pt.completed_at.isoformat() if pt.completed_at else None,
                    "verified_by_scan": pt.verified_by_scan,
                }
                for pt in sorted(o.pick_tasks, key=lambda x: x.sequence_order)
            ],
        }
        for o in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/outbound-orders", status_code=status.HTTP_201_CREATED)
async def create_outbound(
    body: OutboundOrderCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("outbound:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.create_outbound_order(session, actor=actor, data=body.model_dump()), request=request)


@router.get("/outbound-orders/{order_id}")
async def get_outbound_detail(
    order_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("outbound:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    o = await session.scalar(
        select(OutboundOrder)
        .where(OutboundOrder.id == order_id)
        .options(
            selectinload(OutboundOrder.items).joinedload(OutboundOrderItem.product),
            selectinload(OutboundOrder.pick_tasks).joinedload(PickTask.bin),
            selectinload(OutboundOrder.pick_tasks).joinedload(PickTask.batch).joinedload(Batch.product),
        )
    )
    if not o:
        raise NotFoundException("Không tìm thấy phiếu xuất kho.")
    enforce_warehouse_scope(user, o.warehouse_id)
    return ok_response(
        {
            "id": str(o.id),
            "order_code": o.order_code,
            "warehouse_id": str(o.warehouse_id),
            "sales_order_id": str(o.sales_order_id) if o.sales_order_id else None,
            "picking_strategy": o.picking_strategy,
            "status": o.status,
            "dispatched_at": o.dispatched_at.isoformat() if o.dispatched_at else None,
            "notes": o.notes,
            "row_version": o.row_version,
            "items": [
                {
                    "id": str(it.id),
                    "product_id": str(it.product_id),
                    "sku": it.product.sku if it.product else None,
                    "product_name": it.product.name if it.product else None,
                    "requested_qty": str(it.requested_qty),
                    "allocated_qty": str(it.allocated_qty),
                    "picked_qty": str(it.picked_qty),
                    "unit_price": str(it.unit_price),
                }
                for it in o.items
            ],
            "pick_tasks": [
                {
                    "id": str(pt.id),
                    "task_code": pt.task_code,
                    "sequence_order": pt.sequence_order,
                    "bin_id": str(pt.bin_id),
                    "bin_code": pt.bin.code if pt.bin else None,
                    "batch_id": str(pt.batch_id),
                    "batch_code": pt.batch.batch_code if pt.batch else None,
                    "expiry_date": pt.batch.expiry_date.isoformat() if pt.batch and pt.batch.expiry_date else None,
                    "sku": pt.batch.product.sku if pt.batch and pt.batch.product else None,
                    "product_name": pt.batch.product.name if pt.batch and pt.batch.product else None,
                    "qty_to_pick": str(pt.qty_to_pick),
                    "qty_picked": str(pt.qty_picked),
                    "status": pt.status,
                    "started_at": pt.started_at.isoformat() if pt.started_at else None,
                    "completed_at": pt.completed_at.isoformat() if pt.completed_at else None,
                    "verified_by_scan": pt.verified_by_scan,
                }
                for pt in sorted(o.pick_tasks, key=lambda x: x.sequence_order)
            ],
        },
        request=request,
    )


@router.post("/outbound-orders/{order_id}/approve")
async def approve_outbound(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("outbound:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.approve_outbound_order(session, actor=actor, order_id=order_id), request=request)


@router.post("/outbound-orders/{order_id}/allocate")
async def allocate_outbound(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("outbound:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.allocate_outbound_order(session, actor=actor, order_id=order_id), request=request)


@router.post("/outbound-orders/{order_id}/pick-tasks/{task_id}/start")
async def start_pick(
    order_id: uuid.UUID,
    task_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("outbound:execute")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.start_pick_task(session, actor=actor, order_id=order_id, task_id=task_id),
        request=request,
    )


@router.post("/outbound-orders/{order_id}/pick-tasks/{task_id}/complete")
async def complete_pick(
    order_id: uuid.UUID,
    task_id: uuid.UUID,
    body: PickCompleteRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("outbound:execute")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.complete_pick_task(
            session,
            actor=actor,
            order_id=order_id,
            task_id=task_id,
            qty_picked=body.qty_picked,
            short_pick_reason=body.short_pick_reason,
            scan_proof=body.scan_proof.model_dump() if body.scan_proof else None,
        ),
        request=request,
    )


@router.post("/outbound-orders/{order_id}/dispatch")
async def dispatch_outbound(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("outbound:execute")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.dispatch_outbound_order(session, actor=actor, order_id=order_id), request=request)


@router.post("/outbound-orders/{order_id}/cancel")
async def cancel_outbound(
    order_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("outbound:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.cancel_outbound_order(session, actor=actor, order_id=order_id), request=request)


# ---- MOD-09: Stock Transfers ----
@router.get("/stock-transfers")
async def list_transfers(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("transfer:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(StockTransfer)
    cstmt = select(func.count()).select_from(StockTransfer)
    if scoped_wh_ids is not None:
        cond = StockTransfer.source_warehouse_id.in_(scoped_wh_ids) | StockTransfer.dest_warehouse_id.in_(scoped_wh_ids)
        stmt = stmt.where(cond)
        cstmt = cstmt.where(cond)
    if status_filter:
        stmt = stmt.where(StockTransfer.status == status_filter)
        cstmt = cstmt.where(StockTransfer.status == status_filter)
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.options(
                    selectinload(StockTransfer.items).joinedload(StockTransferItem.product),
                    selectinload(StockTransfer.items).joinedload(StockTransferItem.batch),
                    selectinload(StockTransfer.items).joinedload(StockTransferItem.from_bin),
                    selectinload(StockTransfer.items).joinedload(StockTransferItem.to_bin),
                )
                .order_by(StockTransfer.created_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(t.id),
            "transfer_code": t.transfer_code,
            "transfer_type": t.transfer_type,
            "status": t.status,
            "source_warehouse_id": str(t.source_warehouse_id),
            "dest_warehouse_id": str(t.dest_warehouse_id),
            "row_version": t.row_version,
            "items": [
                {
                    "id": str(it.id),
                    "product_id": str(it.product_id),
                    "sku": it.product.sku if it.product else None,
                    "product_name": it.product.name if it.product else None,
                    "batch_id": str(it.batch_id),
                    "batch_code": it.batch.batch_code if it.batch else None,
                    "from_bin_id": str(it.from_bin_id),
                    "from_bin_code": it.from_bin.code if it.from_bin else None,
                    "to_bin_id": str(it.to_bin_id),
                    "to_bin_code": it.to_bin.code if it.to_bin else None,
                    "quantity": str(it.quantity),
                    "received_qty": str(it.received_qty),
                    "verified_by_scan": it.verified_by_scan,
                }
                for it in t.items
            ],
        }
        for t in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/stock-transfers", status_code=status.HTTP_201_CREATED)
async def create_transfer(
    body: StockTransferCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("transfer:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.create_stock_transfer(session, actor=actor, data=body.model_dump()), request=request)


@router.get("/stock-transfers/{transfer_id}")
async def get_transfer_detail(
    transfer_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("transfer:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    t = await session.scalar(
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id)
        .options(
            selectinload(StockTransfer.items).joinedload(StockTransferItem.product),
            selectinload(StockTransfer.items).joinedload(StockTransferItem.batch),
            selectinload(StockTransfer.items).joinedload(StockTransferItem.from_bin),
            selectinload(StockTransfer.items).joinedload(StockTransferItem.to_bin),
        )
    )
    if not t:
        raise NotFoundException("Không tìm thấy lệnh điều chuyển.")
    if (
        not user.has_global_warehouse_scope
        and t.source_warehouse_id not in user.warehouse_ids
        and t.dest_warehouse_id not in user.warehouse_ids
    ):
        raise ForbiddenException("Bạn không có quyền truy cập lệnh điều chuyển của kho này.", code="SCOPE_FORBIDDEN")
    return ok_response(
        {
            "id": str(t.id),
            "transfer_code": t.transfer_code,
            "transfer_type": t.transfer_type,
            "status": t.status,
            "source_warehouse_id": str(t.source_warehouse_id),
            "dest_warehouse_id": str(t.dest_warehouse_id),
            "reason": t.reason,
            "completed_at": t.completed_at.isoformat() if t.completed_at else None,
            "row_version": t.row_version,
            "items": [
                {
                    "id": str(it.id),
                    "product_id": str(it.product_id),
                    "sku": it.product.sku if it.product else None,
                    "product_name": it.product.name if it.product else None,
                    "batch_id": str(it.batch_id),
                    "batch_code": it.batch.batch_code if it.batch else None,
                    "from_bin_id": str(it.from_bin_id),
                    "from_bin_code": it.from_bin.code if it.from_bin else None,
                    "to_bin_id": str(it.to_bin_id),
                    "to_bin_code": it.to_bin.code if it.to_bin else None,
                    "quantity": str(it.quantity),
                    "received_qty": str(it.received_qty),
                    "verified_by_scan": it.verified_by_scan,
                }
                for it in t.items
            ],
        },
        request=request,
    )


@router.post("/stock-transfers/{transfer_id}/approve")
async def approve_transfer(
    transfer_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("transfer:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(await svc.approve_stock_transfer(session, actor=actor, transfer_id=transfer_id), request=request)


@router.post("/stock-transfers/{transfer_id}/dispatch")
async def dispatch_transfer(
    transfer_id: uuid.UUID,
    request: Request,
    body: StockTransferDispatchRequest | None = Body(default=None),
    actor: CurrentUser = Depends(require_permissions("transfer:dispatch")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.dispatch_stock_transfer(
            session,
            actor=actor,
            transfer_id=transfer_id,
            items_scan=[i.model_dump() for i in body.items] if body else None,
        ),
        request=request,
    )


@router.post("/stock-transfers/{transfer_id}/complete")
async def complete_transfer(
    transfer_id: uuid.UUID,
    body: StockTransferCompleteRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("transfer:receive")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.complete_stock_transfer(
            session, actor=actor, transfer_id=transfer_id, items_payload=[i.model_dump() for i in body.items]
        ),
        request=request,
    )


@router.post("/stock-transfers/{transfer_id}/cancel")
async def cancel_transfer(
    transfer_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("transfer:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    return ok_response(
        await svc.cancel_stock_transfer(session, actor=actor, transfer_id=transfer_id),
        request=request,
    )
