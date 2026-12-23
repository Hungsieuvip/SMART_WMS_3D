"""Unified Barcode, Batch QR & Location Bin QR resolution and floor verification service (M1 ENH-B.1/B.2)."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api.dependencies.auth import CurrentUser, enforce_warehouse_scope
from app.api.dependencies.pagination import PaginationParams
from app.application.services.audit_helper import append_audit_log
from app.application.services.batch_inventory_service import enforce_batch_warehouse_scope
from app.domain.exceptions import (
    ConflictException,
    ForbiddenException,
    UnprocessableEntityException,
)
from app.infrastructure.db.models import (
    Batch,
    InventoryStock,
    Product,
    ScanVerification,
    SystemSetting,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
)
from app.infrastructure.security.qr_tokens import (
    verify_batch_qr_token,
    verify_bin_qr_token,
)


async def is_scan_verification_required(session: AsyncSession) -> bool:
    """Check whether system_settings.require_scan_verification is enabled."""
    setting = await session.get(SystemSetting, "require_scan_verification")
    if setting is None:
        return False
    if isinstance(setting.value, bool):
        return setting.value
    if isinstance(setting.value, str):
        return setting.value.strip().lower() in ("true", "1", "yes", "on")
    return bool(setting.value)


async def resolve_scanned_code(
    session: AsyncSession,
    *,
    code: str,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    actor: CurrentUser | None = None,
) -> dict[str, Any]:
    """Resolve any scanned Barcode, Batch QR, or Bin Location QR into live WMS entity context."""
    raw = code.strip()
    if not raw:
        return {
            "scanned_code": raw,
            "entity_type": "UNKNOWN",
            "entity_id": None,
            "signature_valid": None,
            "entity": None,
            "message": "Mã quét rỗng.",
        }

    # 1. Signed Location Bin QR: QR-BIN-<bin_code>-<hmac16>
    if raw.startswith("QR-BIN-"):
        bn = await session.scalar(
            select(WarehouseBin)
            .where(WarehouseBin.location_qr_token == raw)
            .options(
                joinedload(WarehouseBin.warehouse),
                joinedload(WarehouseBin.level).joinedload(WarehouseLevel.rack).joinedload(WarehouseRack.zone),
            )
        )
        if bn is not None:
            sig_ok = verify_bin_qr_token(raw, bn.warehouse.code, bn.code)
            if not sig_ok:
                return {
                    "scanned_code": raw,
                    "entity_type": "BIN",
                    "entity_id": str(bn.id),
                    "signature_valid": False,
                    "entity": None,
                    "message": "Chữ ký HMAC của mã Location QR không hợp lệ.",
                }
            return await _build_bin_resolution(session, raw, bn, signature_valid=True)

        # Unknown or tampered QR-BIN-* token
        return {
            "scanned_code": raw,
            "entity_type": "UNKNOWN",
            "entity_id": None,
            "signature_valid": False,
            "entity": None,
            "message": "Mã Location QR không hợp lệ hoặc đã bị chỉnh sửa.",
        }

    # 2. Signed Batch QR: QR-<batch_code>-<hmac16>
    if raw.startswith("QR-"):
        batch = await session.scalar(
            select(Batch)
            .where(Batch.qr_token == raw)
            .options(joinedload(Batch.product), joinedload(Batch.supplier))
        )
        if batch is not None:
            sig_ok = verify_batch_qr_token(raw, batch.batch_code, batch.product.sku)
            if not sig_ok:
                return {
                    "scanned_code": raw,
                    "entity_type": "BATCH",
                    "entity_id": str(batch.id),
                    "signature_valid": False,
                    "entity": None,
                    "message": "Chữ ký HMAC của mã Batch QR không hợp lệ.",
                }
            if actor is not None:
                await enforce_batch_warehouse_scope(session, actor, batch.id)
            return await _build_batch_resolution(
                session,
                raw,
                batch,
                signature_valid=True,
                warehouse_id=warehouse_id,
                scoped_warehouse_ids=scoped_warehouse_ids,
            )

        return {
            "scanned_code": raw,
            "entity_type": "UNKNOWN",
            "entity_id": None,
            "signature_valid": False,
            "entity": None,
            "message": "Mã Batch QR không hợp lệ hoặc đã bị chỉnh sửa.",
        }

    # 3. Plain Bin barcode or Bin code
    bin_stmt = (
        select(WarehouseBin)
        .where(or_(WarehouseBin.barcode == raw, WarehouseBin.code == raw))
        .options(
            joinedload(WarehouseBin.warehouse),
            joinedload(WarehouseBin.level).joinedload(WarehouseLevel.rack).joinedload(WarehouseRack.zone),
        )
    )
    if warehouse_id is not None:
        bin_stmt = bin_stmt.order_by((WarehouseBin.warehouse_id == warehouse_id).desc())
    elif scoped_warehouse_ids is not None:
        bin_stmt = bin_stmt.order_by((WarehouseBin.warehouse_id.in_(scoped_warehouse_ids)).desc())
    bn = await session.scalar(bin_stmt.limit(1))
    if bn is not None:
        return await _build_bin_resolution(session, raw, bn, signature_valid=None)

    # 4. Plain Batch code
    batch = await session.scalar(
        select(Batch)
        .where(Batch.batch_code == raw)
        .options(joinedload(Batch.product), joinedload(Batch.supplier))
    )
    if batch is not None:
        if actor is not None:
            await enforce_batch_warehouse_scope(session, actor, batch.id)
        return await _build_batch_resolution(
            session,
            raw,
            batch,
            signature_valid=None,
            warehouse_id=warehouse_id,
            scoped_warehouse_ids=scoped_warehouse_ids,
        )

    # 5. Product barcode or SKU
    prod = await session.scalar(
        select(Product)
        .where(or_(Product.barcode == raw, Product.sku == raw))
        .options(joinedload(Product.category))
    )
    if prod is not None:
        stk_stmt = select(
            func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
            func.coalesce(func.sum(InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined), 0),
        ).where(InventoryStock.product_id == prod.id)
        if warehouse_id is not None:
            stk_stmt = stk_stmt.where(InventoryStock.warehouse_id == warehouse_id)
        elif scoped_warehouse_ids is not None:
            stk_stmt = stk_stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
        oh, avail = (await session.execute(stk_stmt)).one()
        return {
            "scanned_code": raw,
            "entity_type": "PRODUCT",
            "entity_id": str(prod.id),
            "signature_valid": None,
            "entity": {
                "id": str(prod.id),
                "sku": prod.sku,
                "barcode": prod.barcode,
                "name": prod.name,
                "uom": prod.uom,
                "storage_type": prod.storage_type,
                "is_active": prod.is_active,
                "qty_on_hand": str(Decimal(oh)),
                "qty_available": str(Decimal(avail)),
            },
            "message": f"Sản phẩm {prod.sku} — {prod.name}",
        }

    return {
        "scanned_code": raw,
        "entity_type": "UNKNOWN",
        "entity_id": None,
        "signature_valid": None,
        "entity": None,
        "message": f"Không tìm thấy đối tượng khớp với mã '{raw}'.",
    }


async def _build_bin_resolution(
    session: AsyncSession, raw: str, bn: WarehouseBin, *, signature_valid: bool | None
) -> dict[str, Any]:
    stocks = (
        await session.execute(
            select(InventoryStock, Batch, Product)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .join(Product, Product.id == InventoryStock.product_id)
            .where(InventoryStock.bin_id == bn.id, InventoryStock.qty_on_hand > 0)
            .order_by(Batch.expiry_date.asc().nulls_last())
        )
    ).all()
    return {
        "scanned_code": raw,
        "entity_type": "BIN",
        "entity_id": str(bn.id),
        "signature_valid": signature_valid,
        "entity": {
            "id": str(bn.id),
            "code": bn.code,
            "barcode": bn.barcode,
            "location_qr_token": bn.location_qr_token,
            "warehouse_id": str(bn.warehouse_id),
            "warehouse_code": bn.warehouse.code if bn.warehouse else None,
            "zone_code": bn.level.rack.zone.code if bn.level and bn.level.rack and bn.level.rack.zone else None,
            "rack_code": bn.level.rack.code if bn.level and bn.level.rack else None,
            "level_code": bn.level.code if bn.level else None,
            "bin_type": bn.bin_type,
            "status": bn.status,
            "stocks": [
                {
                    "batch_id": str(b.id),
                    "batch_code": b.batch_code,
                    "sku": p.sku,
                    "product_name": p.name,
                    "qty_on_hand": str(s.qty_on_hand),
                    "qty_available": str(s.qty_available),
                    "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
                }
                for s, b, p in stocks
            ],
        },
        "message": f"Vị trí Bin {bn.code} ({bn.status})",
    }


async def _build_batch_resolution(
    session: AsyncSession,
    raw: str,
    batch: Batch,
    *,
    signature_valid: bool | None,
    warehouse_id: uuid.UUID | None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> dict[str, Any]:
    stmt = (
        select(InventoryStock, WarehouseBin)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
        .where(InventoryStock.batch_id == batch.id, InventoryStock.qty_on_hand > 0)
    )
    if warehouse_id is not None:
        stmt = stmt.where(InventoryStock.warehouse_id == warehouse_id)
    elif scoped_warehouse_ids is not None:
        stmt = stmt.where(InventoryStock.warehouse_id.in_(scoped_warehouse_ids))
    locs = (await session.execute(stmt)).all()
    return {
        "scanned_code": raw,
        "entity_type": "BATCH",
        "entity_id": str(batch.id),
        "signature_valid": signature_valid,
        "entity": {
            "id": str(batch.id),
            "batch_code": batch.batch_code,
            "qr_token": batch.qr_token,
            "product_id": str(batch.product_id),
            "sku": batch.product.sku if batch.product else None,
            "product_name": batch.product.name if batch.product else None,
            "status": batch.status,
            "qc_status": batch.qc_status,
            "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
            "locations": [
                {
                    "bin_id": str(bn.id),
                    "bin_code": bn.code,
                    "warehouse_id": str(s.warehouse_id),
                    "qty_on_hand": str(s.qty_on_hand),
                    "qty_available": str(s.qty_available),
                }
                for s, bn in locs
            ],
        },
        "message": f"Lô {batch.batch_code} ({batch.status})",
    }


async def verify_scan_and_log(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    warehouse_id: uuid.UUID,
    operation_type: str,
    scanned_code: str,
    expected_entity_type: str,
    expected_entity_id: uuid.UUID,
    reference_type: str | None = None,
    reference_id: uuid.UUID | None = None,
    device_type: str = "WEB_WEDGE",
    override_reason: str | None = None,
    commit_on_success: bool = True,
) -> dict[str, Any]:
    """Verify a scanned code against an expected entity, persist immutable ScanVerification, and enforce guards.

    On MISMATCH or INVALID_SIGNATURE, commits the audit log row before raising HTTP 409 so
    rejected floor scan errors are never lost to transaction rollback.
    """
    enforce_warehouse_scope(actor, warehouse_id)
    resolved = await resolve_scanned_code(session, code=scanned_code, warehouse_id=warehouse_id)
    res_type = resolved["entity_type"]
    res_id_str = resolved["entity_id"]
    res_id = uuid.UUID(res_id_str) if res_id_str else None
    sig_valid = resolved["signature_valid"]

    # 1. Tampered HMAC QR signature — ALWAYS rejected (never overridable)
    if sig_valid is False:
        sv = ScanVerification(
            warehouse_id=warehouse_id,
            operation_type=operation_type,
            reference_type=reference_type,
            reference_id=reference_id,
            scanned_code=scanned_code[:160],
            resolved_entity_type=res_type if res_type in ("PRODUCT", "BATCH", "BIN", "UNKNOWN") else "UNKNOWN",
            resolved_entity_id=res_id,
            expected_entity_id=expected_entity_id,
            match_result="INVALID_SIGNATURE",
            actor_id=actor.id,
            device_type=device_type,
        )
        session.add(sv)
        await session.commit()
        raise ConflictException(
            "Chữ ký HMAC trên mã QR không hợp lệ hoặc đã bị giả mạo.",
            code="INVALID_QR_SIGNATURE",
            details=[{"scanned_code": scanned_code, "expected_entity_type": expected_entity_type}],
        )

    # 2. Check entity match
    matched = res_type == expected_entity_type and res_id == expected_entity_id
    # For BIN scans, also verify the bin belongs to the target warehouse
    if matched and expected_entity_type == "BIN":
        ent = resolved.get("entity") or {}
        if ent.get("warehouse_id") and str(ent["warehouse_id"]) != str(warehouse_id):
            matched = False

    if matched:
        sv = ScanVerification(
            warehouse_id=warehouse_id,
            operation_type=operation_type,
            reference_type=reference_type,
            reference_id=reference_id,
            scanned_code=scanned_code[:160],
            resolved_entity_type=res_type,
            resolved_entity_id=res_id,
            expected_entity_id=expected_entity_id,
            match_result="MATCH",
            actor_id=actor.id,
            device_type=device_type,
        )
        session.add(sv)
        await session.flush()
        if commit_on_success:
            await session.commit()
        return {
            "verification_id": str(sv.id),
            "match_result": "MATCH",
            "resolved_entity_type": res_type,
            "resolved_entity_id": res_id_str,
            "entity": resolved.get("entity"),
        }

    # 3. Mismatch -> check authorized supervisor override (scan:override)
    if override_reason is not None and override_reason.strip():
        if "scan:override" not in actor.permissions:
            raise ForbiddenException(
                "Không đủ quyền ghi đè xác thực quét (thiếu: scan:override).",
                code="PERMISSION_DENIED",
            )
        if len(override_reason.strip()) < 5:
            raise UnprocessableEntityException("Lý do ghi đè xác thực quét phải tối thiểu 5 ký tự.")
        sv = ScanVerification(
            warehouse_id=warehouse_id,
            operation_type=operation_type,
            reference_type=reference_type,
            reference_id=reference_id,
            scanned_code=scanned_code[:160],
            resolved_entity_type=res_type if res_type in ("PRODUCT", "BATCH", "BIN", "UNKNOWN") else "UNKNOWN",
            resolved_entity_id=res_id,
            expected_entity_id=expected_entity_id,
            match_result="OVERRIDE",
            override_reason=override_reason.strip(),
            actor_id=actor.id,
            device_type=device_type,
        )
        session.add(sv)
        await session.flush()
        append_audit_log(
            session,
            actor=actor,
            action="SCAN_OVERRIDE",
            entity_type="scan_verifications",
            entity_id=sv.id,
            new_values={
                "operation_type": operation_type,
                "scanned_code": scanned_code,
                "expected_entity_type": expected_entity_type,
                "expected_entity_id": str(expected_entity_id),
                "override_reason": override_reason.strip(),
            },
        )
        if commit_on_success:
            await session.commit()
        return {
            "verification_id": str(sv.id),
            "match_result": "OVERRIDE",
            "resolved_entity_type": res_type,
            "resolved_entity_id": res_id_str,
            "override_reason": override_reason.strip(),
        }

    # 4. Unapproved mismatch -> persist immutable MISMATCH record and raise 409 SCAN_MISMATCH
    sv = ScanVerification(
        warehouse_id=warehouse_id,
        operation_type=operation_type,
        reference_type=reference_type,
        reference_id=reference_id,
        scanned_code=scanned_code[:160],
        resolved_entity_type=res_type if res_type in ("PRODUCT", "BATCH", "BIN", "UNKNOWN") else "UNKNOWN",
        resolved_entity_id=res_id,
        expected_entity_id=expected_entity_id,
        match_result="MISMATCH",
        actor_id=actor.id,
        device_type=device_type,
    )
    session.add(sv)
    await session.commit()
    raise ConflictException(
        f"Mã quét '{scanned_code}' không khớp với {expected_entity_type} mục tiêu.",
        code="SCAN_MISMATCH",
        details=[
            {
                "scanned_code": scanned_code,
                "expected_entity_type": expected_entity_type,
                "expected_entity_id": str(expected_entity_id),
                "resolved_entity_type": res_type,
                "resolved_entity_id": res_id_str,
            }
        ],
    )


async def enforce_operational_scan_proof(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    warehouse_id: uuid.UUID,
    operation_type: str,
    reference_type: str,
    reference_id: uuid.UUID,
    scan_proof: dict[str, Any] | None,
    expected_bin_id: uuid.UUID | None = None,
    expected_batch_id: uuid.UUID | None = None,
    expected_product_id: uuid.UUID | None = None,
) -> bool:
    """Validate optional/required scan_proof during floor operations BEFORE mutating inventory."""
    required = await is_scan_verification_required(session)
    if not scan_proof:
        if required:
            raise UnprocessableEntityException(
                "Hệ thống đang yêu cầu quét xác thực Barcode/QR cho thao tác kho (require_scan_verification=true).",
                code="SCAN_REQUIRED",
            )
        return False

    device_type = str(scan_proof.get("device_type") or "WEB_WEDGE")
    override_reason = scan_proof.get("override_reason")
    scanned_bin = scan_proof.get("scanned_bin_code")
    scanned_item = scan_proof.get("scanned_batch_or_barcode")

    verified_any = False
    if expected_bin_id is not None:
        if scanned_bin:
            await verify_scan_and_log(
                session,
                actor=actor,
                warehouse_id=warehouse_id,
                operation_type=operation_type,
                reference_type=reference_type,
                reference_id=reference_id,
                scanned_code=str(scanned_bin),
                expected_entity_type="BIN",
                expected_entity_id=expected_bin_id,
                device_type=device_type,
                override_reason=override_reason,
                commit_on_success=False,
            )
            verified_any = True
        elif required:
            raise UnprocessableEntityException(
                "Thiếu mã quét vị trí Bin (scanned_bin_code).",
                code="SCAN_REQUIRED",
            )

    if expected_batch_id is not None:
        if scanned_item:
            await verify_scan_and_log(
                session,
                actor=actor,
                warehouse_id=warehouse_id,
                operation_type=operation_type,
                reference_type=reference_type,
                reference_id=reference_id,
                scanned_code=str(scanned_item),
                expected_entity_type="BATCH",
                expected_entity_id=expected_batch_id,
                device_type=device_type,
                override_reason=override_reason,
                commit_on_success=False,
            )
            verified_any = True
        elif required:
            raise UnprocessableEntityException(
                "Thiếu mã quét Lô hàng (scanned_batch_or_barcode).",
                code="SCAN_REQUIRED",
            )
    elif expected_product_id is not None:
        if scanned_item:
            await verify_scan_and_log(
                session,
                actor=actor,
                warehouse_id=warehouse_id,
                operation_type=operation_type,
                reference_type=reference_type,
                reference_id=reference_id,
                scanned_code=str(scanned_item),
                expected_entity_type="PRODUCT",
                expected_entity_id=expected_product_id,
                device_type=device_type,
                override_reason=override_reason,
                commit_on_success=False,
            )
            verified_any = True
        elif required:
            raise UnprocessableEntityException(
                "Thiếu mã vạch/SKU sản phẩm (scanned_batch_or_barcode).",
                code="SCAN_REQUIRED",
            )

    return verified_any


async def list_scan_verifications(
    session: AsyncSession,
    *,
    pagination: PaginationParams,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    operation_type: str | None = None,
    match_result: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(ScanVerification)
        .options(joinedload(ScanVerification.warehouse), joinedload(ScanVerification.actor))
    )
    cstmt = select(func.count()).select_from(ScanVerification)
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(ScanVerification.warehouse_id.in_(scoped_warehouse_ids))
        cstmt = cstmt.where(ScanVerification.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(ScanVerification.warehouse_id == warehouse_id)
        cstmt = cstmt.where(ScanVerification.warehouse_id == warehouse_id)
    if operation_type:
        stmt = stmt.where(ScanVerification.operation_type == operation_type)
        cstmt = cstmt.where(ScanVerification.operation_type == operation_type)
    if match_result:
        stmt = stmt.where(ScanVerification.match_result == match_result)
        cstmt = cstmt.where(ScanVerification.match_result == match_result)
    if pagination.search:
        pattern = f"%{pagination.search}%"
        stmt = stmt.where(ScanVerification.scanned_code.ilike(pattern))
        cstmt = cstmt.where(ScanVerification.scanned_code.ilike(pattern))

    total = int(await session.scalar(cstmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(ScanVerification.scanned_at.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    data = [
        {
            "id": str(sv.id),
            "warehouse_id": str(sv.warehouse_id),
            "warehouse_code": sv.warehouse.code if sv.warehouse else None,
            "operation_type": sv.operation_type,
            "reference_type": sv.reference_type,
            "reference_id": str(sv.reference_id) if sv.reference_id else None,
            "scanned_code": sv.scanned_code,
            "resolved_entity_type": sv.resolved_entity_type,
            "resolved_entity_id": str(sv.resolved_entity_id) if sv.resolved_entity_id else None,
            "expected_entity_id": str(sv.expected_entity_id) if sv.expected_entity_id else None,
            "match_result": sv.match_result,
            "override_reason": sv.override_reason,
            "actor_id": str(sv.actor_id),
            "actor_username": sv.actor.username if sv.actor else None,
            "device_type": sv.device_type,
            "scanned_at": sv.scanned_at.isoformat(),
        }
        for sv in rows
    ]
    return data, total
