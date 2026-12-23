"""Barcode, Batch QR & Location Bin QR Scan Resolution, Verification & Label PDF Router (M1 ENH-B.1/B.2)."""

from __future__ import annotations

import asyncio
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api.dependencies.auth import (
    CurrentUser,
    enforce_warehouse_scope,
    require_permissions,
    resolve_scoped_warehouse_ids,
)
from app.api.dependencies.pagination import PaginationParams
from app.api.v1.schemas.common import ok_response
from app.application.services import batch_inventory_service as inv_svc
from app.application.services import scan_service as svc
from app.domain.exceptions import NotFoundException
from app.infrastructure.db.models import (
    Batch,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
)
from app.infrastructure.db.session import get_async_session
from app.infrastructure.exporters import export_batch_label_pdf, export_bin_labels_pdf

router = APIRouter(tags=["Barcode & QR Floor Scanning"])


class ScanResolveRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=160)
    warehouse_id: uuid.UUID | None = None


class ScanVerifyRequest(BaseModel):
    warehouse_id: uuid.UUID
    operation_type: Literal[
        "RECEIVING", "PUTAWAY", "PICKING", "TRANSFER_OUT", "TRANSFER_IN", "CYCLE_COUNT", "LOOKUP"
    ]
    scanned_code: str = Field(..., min_length=1, max_length=160)
    expected_entity_type: Literal["PRODUCT", "BATCH", "BIN"]
    expected_entity_id: uuid.UUID
    reference_type: str | None = Field(default=None, max_length=40)
    reference_id: uuid.UUID | None = None
    device_type: Literal["WEB_WEDGE", "MOBILE_CAMERA", "API"] = "WEB_WEDGE"
    override_reason: str | None = Field(default=None, max_length=300)


@router.post("/scan/resolve")
async def resolve_scan(
    body: ScanResolveRequest,
    request: Request,
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Resolve any scanned Barcode, Batch QR, or Bin Location QR into live WMS entity context."""
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, body.warehouse_id)
    data = await svc.resolve_scanned_code(
        session,
        code=body.code,
        warehouse_id=body.warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        actor=user,
    )
    if data.get("entity_type") == "BIN" and isinstance(data.get("entity"), dict):
        wh_id_str = data["entity"].get("warehouse_id")
        if wh_id_str:
            enforce_warehouse_scope(user, uuid.UUID(str(wh_id_str)))
    return ok_response(data, request=request)


@router.post("/scan/verify")
async def verify_scan(
    body: ScanVerifyRequest,
    request: Request,
    actor: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    """Verify scanned code against an expected entity and persist immutable scan audit log."""
    data = await svc.verify_scan_and_log(
        session,
        actor=actor,
        warehouse_id=body.warehouse_id,
        operation_type=body.operation_type,
        reference_type=body.reference_type,
        reference_id=body.reference_id,
        scanned_code=body.scanned_code,
        expected_entity_type=body.expected_entity_type,
        expected_entity_id=body.expected_entity_id,
        device_type=body.device_type,
        override_reason=body.override_reason,
    )
    return ok_response(data, request=request)


@router.get("/scan/verifications")
async def list_scan_verifications(
    request: Request,
    warehouse_id: uuid.UUID | None = Query(None),
    operation_type: str | None = Query(None),
    match_result: str | None = Query(None),
    pagination: PaginationParams = Depends(),
    user: CurrentUser = Depends(require_permissions("inventory:read")),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, object]:
    scoped_wh_ids = resolve_scoped_warehouse_ids(user, warehouse_id)
    items, total = await svc.list_scan_verifications(
        session,
        pagination=pagination,
        warehouse_id=warehouse_id,
        scoped_warehouse_ids=scoped_wh_ids,
        operation_type=operation_type,
        match_result=match_result,
    )
    return ok_response(
        items,
        request=request,
        page=pagination.page,
        page_size=pagination.page_size,
        total_items=total,
    )


@router.get("/bins/{bin_id}/qr")
async def get_bin_qr_png(
    bin_id: uuid.UUID,
    user: CurrentUser = Depends(require_permissions("warehouse:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Response:
    """Render Location QR PNG image for a WarehouseBin."""
    bn = await session.get(WarehouseBin, bin_id)
    if not bn:
        raise NotFoundException("Không tìm thấy vị trí Bin.")
    enforce_warehouse_scope(user, bn.warehouse_id)
    png_bytes = await asyncio.to_thread(inv_svc.render_qr_png, bn.location_qr_token)
    return Response(content=png_bytes, media_type="image/png")


@router.get("/warehouses/{warehouse_id}/bin-labels.pdf")
async def export_warehouse_bin_labels(
    warehouse_id: uuid.UUID,
    zone_id: uuid.UUID | None = Query(None),
    rack_id: uuid.UUID | None = Query(None),
    limit: int = Query(150, ge=1, le=500),
    user: CurrentUser = Depends(require_permissions("warehouse:read")),
    session: AsyncSession = Depends(get_async_session),
) -> Response:
    """Export printable A4 grid of Location QR labels for bins in a warehouse/zone/rack."""
    enforce_warehouse_scope(user, warehouse_id)
    wh = await session.get(Warehouse, warehouse_id)
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")

    stmt = (
        select(WarehouseBin)
        .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
        .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
        .where(WarehouseBin.warehouse_id == warehouse_id)
        .options(joinedload(WarehouseBin.level).joinedload(WarehouseLevel.rack).joinedload(WarehouseRack.zone))
        .order_by(WarehouseBin.code.asc())
        .limit(limit)
    )
    if zone_id:
        stmt = stmt.where(WarehouseRack.zone_id == zone_id)
    if rack_id:
        stmt = stmt.where(WarehouseRack.id == rack_id)

    bins = (await session.execute(stmt)).scalars().all()
    payload = [
        {
            "code": b.code,
            "barcode": b.barcode,
            "location_qr_token": b.location_qr_token,
            "bin_type": b.bin_type,
            "zone_code": b.level.rack.zone.code if b.level and b.level.rack and b.level.rack.zone else None,
            "rack_code": b.level.rack.code if b.level and b.level.rack else None,
        }
        for b in bins
    ]
    pdf_bytes = await asyncio.to_thread(export_bin_labels_pdf, wh.code, payload)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="BinLabels_{wh.code}.pdf"'},
    )


@router.get("/batches/{batch_id}/label.pdf")
async def export_batch_label(
    batch_id: uuid.UUID,
    user: CurrentUser = Depends(require_permissions("traceability:qr_generate")),
    session: AsyncSession = Depends(get_async_session),
) -> Response:
    """Export printable Batch QR label PDF."""
    batch = await session.scalar(
        select(Batch)
        .where(Batch.id == batch_id)
        .options(joinedload(Batch.product), joinedload(Batch.supplier))
    )
    if not batch:
        raise NotFoundException("Không tìm thấy lô hàng.")
    await inv_svc.enforce_batch_warehouse_scope(session, user, batch.id)
    info = {
        "batch_code": batch.batch_code,
        "qr_token": batch.qr_token,
        "sku": batch.product.sku if batch.product else "",
        "product_name": batch.product.name if batch.product else "",
        "storage_type": batch.product.storage_type if batch.product else "",
        "supplier_name": batch.supplier.name if batch.supplier else "",
        "status": batch.status,
        "manufactured_date": batch.manufactured_date.isoformat() if batch.manufactured_date else None,
        "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
    }
    pdf_bytes = await asyncio.to_thread(export_batch_label_pdf, info)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="BatchLabel_{batch.batch_code}.pdf"'},
    )

