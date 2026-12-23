"""Batches, Traceability (QR & 2-Step Recall), and Inventory routers (MOD-03, MOD-04, MOD-06)."""

from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.api.dependencies.auth import (
    CurrentUser,
    get_client_ip,
    require_permissions,
    resolve_scoped_warehouse_ids,
)
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.batch_inventory import (
    AdjustmentCreateRequest,
    AdjustmentRejectRequest,
    BatchCreateRequest,
    RecallInitiateRequest,
)
from app.api.v1.schemas.common import ok_response
from app.application.services import batch_inventory_service as svc
from app.domain.exceptions import NotFoundException
from app.infrastructure.db.models import (
    Batch,
    BatchEvent,
    BatchRecall,
    InventoryAdjustment,
    InventoryStock,
    QualityInspection,
    WarehouseBin,
)
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Batches, Traceability & Inventory"])


# ---- MOD-03: Batches ----


@router.get("/batches")
async def list_batches(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    product_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    qc_status: str | None = Query(None),
    expiring_within_days: int | None = Query(None, ge=0),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("batch:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await svc.list_batches(
        session,
        pagination=pagination,
        product_id=product_id,
        status=status_filter,
        qc_status=qc_status,
        expiring_within_days=expiring_within_days,
        scoped_warehouse_ids=scoped_wh_ids,
    )
    return ok_response(
        items,
        request=request,
        page=pagination.page,
        page_size=pagination.page_size,
        total_items=total,
    )


@router.post("/batches", status_code=status.HTTP_201_CREATED)
async def create_batch(
    body: BatchCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("batch:create")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.create_batch(
        session,
        actor=actor,
        data=body.model_dump(),
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.get("/batches/{batch_id}")
async def get_batch_detail(
    batch_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("batch:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    batch = await session.scalar(
        select(Batch)
        .where(Batch.id == batch_id)
        .options(joinedload(Batch.product), joinedload(Batch.supplier))
    )
    if not batch:
        raise NotFoundException("Không tìm thấy lô hàng.")
    await svc.enforce_batch_warehouse_scope(session, user, batch.id)
    stk_stmt = (
        select(InventoryStock, WarehouseBin)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
        .where(InventoryStock.batch_id == batch.id, InventoryStock.qty_on_hand > 0)
    )
    if not user.has_global_warehouse_scope:
        stk_stmt = stk_stmt.where(InventoryStock.warehouse_id.in_(user.warehouse_ids))
    stocks = (await session.execute(stk_stmt)).all()
    qcs = (
        (
            await session.execute(
                select(QualityInspection)
                .where(QualityInspection.batch_id == batch.id)
                .order_by(QualityInspection.inspected_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return ok_response(
        {
            "id": str(batch.id),
            "batch_code": batch.batch_code,
            "qr_token": batch.qr_token,
            "product_id": str(batch.product_id),
            "sku": batch.product.sku if batch.product else None,
            "product_name": batch.product.name if batch.product else None,
            "supplier_id": str(batch.supplier_id),
            "supplier_name": batch.supplier.name if batch.supplier else None,
            "status": batch.status,
            "qc_status": batch.qc_status,
            "manufactured_date": batch.manufactured_date.isoformat() if batch.manufactured_date else None,
            "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
            "initial_qty": str(batch.initial_qty),
            "unit_cost": str(batch.unit_cost),
            "locations": [
                {
                    "bin_id": str(bn.id),
                    "bin_code": bn.code,
                    "warehouse_id": str(s.warehouse_id),
                    "qty_on_hand": str(s.qty_on_hand),
                    "qty_reserved": str(s.qty_reserved),
                    "qty_quarantined": str(s.qty_quarantined),
                    "qty_available": str(s.qty_available),
                }
                for s, bn in stocks
            ],
            "quality_inspections": [
                {
                    "id": str(q.id),
                    "inspection_code": q.inspection_code,
                    "result": q.result,
                    "passed_qty": str(q.passed_qty),
                    "failed_qty": str(q.failed_qty),
                    "inspected_at": q.inspected_at.isoformat(),
                }
                for q in qcs
            ],
        },
        request=request,
    )


@router.get("/batches/{batch_id}/qr")
async def get_batch_qr_png(
    batch_id: uuid.UUID,
    actor: CurrentUser = Depends(require_permissions("traceability:qr_generate")),
    session: AsyncSession = Depends(get_async_session),
) -> Response:
    batch = await session.get(Batch, batch_id)
    if not batch:
        raise NotFoundException("Không tìm thấy lô hàng.")
    await svc.enforce_batch_warehouse_scope(session, actor, batch.id)
    png_bytes = await asyncio.to_thread(svc.render_qr_png, batch.qr_token)
    return Response(content=png_bytes, media_type="image/png")


@router.post("/batches/scan-expired")
async def scan_expired_batches(
    request: Request,
    actor: CurrentUser = Depends(require_permissions("batch:update")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.scan_and_block_expired_batches(session, actor=actor)
    return ok_response(data, request=request)


# ---- MOD-04: Traceability & 2-Step Batch Recall ----


@router.get("/traceability/qr/{qr_token}")
async def trace_by_qr(
    qr_token: str,
    request: Request,
    user: CurrentUser = Depends(require_permissions("traceability:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.get_batch_traceability(session, qr_token=qr_token, actor=user)
    return ok_response(data, request=request)


@router.get("/traceability/batches/{batch_code}")
async def trace_by_batch_code(
    batch_code: str,
    request: Request,
    user: CurrentUser = Depends(require_permissions("traceability:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.get_batch_traceability(session, batch_code=batch_code, actor=user)
    return ok_response(data, request=request)


@router.get("/traceability/recalls")
async def list_recalls(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    severity: str | None = Query(None),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("traceability:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(BatchRecall).options(
        joinedload(BatchRecall.batch).joinedload(Batch.product),
        selectinload(BatchRecall.impacts),
    )
    cstmt = select(func.count()).select_from(BatchRecall)
    if scoped_wh_ids is not None:
        sub = select(InventoryStock.batch_id).where(InventoryStock.warehouse_id.in_(scoped_wh_ids))
        stmt = stmt.where(BatchRecall.batch_id.in_(sub))
        cstmt = cstmt.where(BatchRecall.batch_id.in_(sub))
    if status_filter:
        stmt = stmt.where(BatchRecall.status == status_filter)
        cstmt = cstmt.where(BatchRecall.status == status_filter)
    if severity:
        stmt = stmt.where(BatchRecall.severity == severity)
        cstmt = cstmt.where(BatchRecall.severity == severity)
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(BatchRecall.initiated_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(r.id),
            "recall_code": r.recall_code,
            "batch_id": str(r.batch_id),
            "batch_code": r.batch.batch_code if r.batch else None,
            "sku": r.batch.product.sku if r.batch and r.batch.product else None,
            "severity": r.severity,
            "status": r.status,
            "reason": r.reason,
            "impacts_count": len(r.impacts),
            "initiated_at": r.initiated_at.isoformat(),
            "approved_by": str(r.approved_by) if r.approved_by else None,
            "closed_at": r.closed_at.isoformat() if r.closed_at else None,
        }
        for r in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/traceability/recalls/{recall_id}")
async def get_recall_detail(
    recall_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(require_permissions("traceability:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    r = await session.scalar(
        select(BatchRecall)
        .where(BatchRecall.id == recall_id)
        .options(
            joinedload(BatchRecall.batch).joinedload(Batch.product),
            selectinload(BatchRecall.impacts),
        )
    )
    if not r:
        raise NotFoundException("Không tìm thấy hồ sơ thu hồi lô.")
    await svc.enforce_batch_warehouse_scope(session, user, r.batch_id)
    return ok_response(
        {
            "id": str(r.id),
            "recall_code": r.recall_code,
            "batch_id": str(r.batch_id),
            "batch_code": r.batch.batch_code if r.batch else None,
            "sku": r.batch.product.sku if r.batch and r.batch.product else None,
            "severity": r.severity,
            "status": r.status,
            "reason": r.reason,
            "initiated_at": r.initiated_at.isoformat(),
            "approved_by": str(r.approved_by) if r.approved_by else None,
            "closed_at": r.closed_at.isoformat() if r.closed_at else None,
            "impacts": [
                {
                    "id": str(imp.id),
                    "impact_type": imp.impact_type,
                    "reference_id": str(imp.reference_id),
                    "bin_id": str(imp.bin_id) if imp.bin_id else None,
                    "affected_qty": str(imp.affected_qty),
                    "action_taken": imp.action_taken,
                    "recorded_at": imp.recorded_at.isoformat(),
                }
                for imp in r.impacts
            ],
        },
        request=request,
    )


@router.post("/traceability/recalls", status_code=status.HTTP_201_CREATED)
async def initiate_recall(
    body: RecallInitiateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("recall:initiate")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.initiate_batch_recall(
        session,
        actor=actor,
        batch_id=body.batch_id,
        severity=body.severity,
        reason=body.reason,
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.post("/traceability/recalls/{recall_id}/approve")
async def approve_recall(
    recall_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("recall:approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.approve_batch_recall(
        session,
        actor=actor,
        recall_id=recall_id,
        ip=get_client_ip(request),
        req_id=getattr(request.state, "request_id", None),
    )
    return ok_response(data, request=request)


@router.post("/traceability/recalls/{recall_id}/close")
async def close_recall(
    recall_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("recall:close")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.close_batch_recall(session, actor=actor, recall_id=recall_id)
    return ok_response(data, request=request)


# ---- MOD-06: Inventory & Adjustments ----


@router.get("/inventory/stocks")
async def list_stocks(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    bin_id: uuid.UUID | None = Query(None),
    product_id: uuid.UUID | None = Query(None),
    batch_id: uuid.UUID | None = Query(None),
    only_available: bool = Query(False),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await svc.list_inventory_stocks(
        session,
        pagination=pagination,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        bin_id=bin_id,
        product_id=product_id,
        batch_id=batch_id,
        only_available=only_available,
    )
    return ok_response(
        items,
        request=request,
        page=pagination.page,
        page_size=pagination.page_size,
        total_items=total,
    )


@router.get("/inventory/summary")
async def inventory_summary(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    return ok_response(
        await svc.get_inventory_summary(session, warehouse_id=warehouse_id, scoped_warehouse_ids=scoped_wh_ids),
        request=request,
    )


@router.get("/inventory/ledger")
async def inventory_ledger(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    batch_id: uuid.UUID | None = Query(None),
    event_type: str | None = Query(None),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(BatchEvent)
    cstmt = select(func.count()).select_from(BatchEvent)
    if scoped_wh_ids is not None:
        bin_sub = select(WarehouseBin.id).where(WarehouseBin.warehouse_id.in_(scoped_wh_ids))
        wh_cond = BatchEvent.from_bin_id.in_(bin_sub) | BatchEvent.to_bin_id.in_(bin_sub)
        stmt = stmt.where(wh_cond)
        cstmt = cstmt.where(wh_cond)
    if batch_id:
        stmt = stmt.where(BatchEvent.batch_id == batch_id)
        cstmt = cstmt.where(BatchEvent.batch_id == batch_id)
    if event_type:
        stmt = stmt.where(BatchEvent.event_type == event_type)
        cstmt = cstmt.where(BatchEvent.event_type == event_type)
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(BatchEvent.sequence_no.desc()).offset(pagination.offset).limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(e.id),
            "sequence_no": e.sequence_no,
            "batch_id": str(e.batch_id),
            "event_type": e.event_type,
            "quantity_delta": str(e.quantity_delta),
            "reference_type": e.reference_type,
            "occurred_at": e.occurred_at.isoformat(),
        }
        for e in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.get("/inventory/adjustments")
async def list_adjustments(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    stmt = select(InventoryAdjustment)
    cstmt = select(func.count()).select_from(InventoryAdjustment)
    if scoped_wh_ids is not None:
        stmt = stmt.where(InventoryAdjustment.warehouse_id.in_(scoped_wh_ids))
        cstmt = cstmt.where(InventoryAdjustment.warehouse_id.in_(scoped_wh_ids))
    if status_filter:
        stmt = stmt.where(InventoryAdjustment.status == status_filter)
        cstmt = cstmt.where(InventoryAdjustment.status == status_filter)
    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(InventoryAdjustment.created_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(a.id),
            "adjustment_code": a.adjustment_code,
            "bin_id": str(a.bin_id),
            "batch_id": str(a.batch_id),
            "adjustment_type": a.adjustment_type,
            "system_qty": str(a.system_qty),
            "counted_qty": str(a.counted_qty),
            "delta_qty": str(a.delta_qty),
            "status": a.status,
            "reason": a.reason,
        }
        for a in rows
    ]
    return ok_response(data, request=request, page=pagination.page, page_size=pagination.page_size, total_items=total)


@router.post("/inventory/adjustments", status_code=status.HTTP_201_CREATED)
async def create_adjustment(
    body: AdjustmentCreateRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_request")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.create_inventory_adjustment(
        session,
        actor=actor,
        bin_id=body.bin_id,
        batch_id=body.batch_id,
        adjustment_type=body.adjustment_type,
        counted_qty=body.counted_qty,
        reason=body.reason,
    )
    return ok_response(data, request=request)


@router.post("/inventory/adjustments/{adjustment_id}/approve")
async def approve_adjustment(
    adjustment_id: uuid.UUID,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.approve_inventory_adjustment(session, actor=actor, adjustment_id=adjustment_id)
    return ok_response(data, request=request)


@router.post("/inventory/adjustments/{adjustment_id}/reject")
async def reject_adjustment(
    adjustment_id: uuid.UUID,
    body: AdjustmentRejectRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:adjust_approve")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    data = await svc.reject_inventory_adjustment(session, actor=actor, adjustment_id=adjustment_id, reason=body.reason)
    return ok_response(data, request=request)
