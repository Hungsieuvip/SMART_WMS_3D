"""Core warehouse operations services: Inbound, QC, Sales Order, Outbound (FEFO/FIFO), Transfer."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.api.dependencies.auth import CurrentUser, enforce_maker_checker, enforce_warehouse_scope
from app.application.services.audit_helper import append_audit_log
from app.application.services.batch_inventory_service import (
    enforce_batch_warehouse_scope,
    generate_qr_token,
    lock_stocks_canonical,
    upsert_active_alert,
    validate_bin_putaway,
)
from app.application.services.scan_service import enforce_operational_scan_proof
from app.domain.exceptions import (
    BadRequestException,
    ConflictException,
    InsufficientStockException,
    InvalidStateTransitionException,
    NotFoundException,
    UnprocessableEntityException,
)
from app.infrastructure.db.models import (
    Batch,
    BatchEvent,
    InboundOrder,
    InboundOrderItem,
    InventoryAdjustment,
    InventoryStock,
    OutboundOrder,
    OutboundOrderItem,
    PickTask,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    QualityInspection,
    SalesOrder,
    SalesOrderItem,
    StockTransfer,
    StockTransferItem,
    SystemSetting,
    WarehouseBin,
)
from app.infrastructure.websocket.connection_manager import ws_manager

# ==============================================================================
# MODULE 11: INBOUND MANAGEMENT (MOD-07)
# ==============================================================================


async def create_inbound_order(session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["warehouse_id"])
    code = f"INB-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    total = sum(Decimal(i["expected_qty"]) * Decimal(i["unit_price"]) for i in data["items"])
    order = InboundOrder(
        order_code=code,
        warehouse_id=data["warehouse_id"],
        supplier_id=data["supplier_id"],
        status="DRAFT",
        expected_date=data["expected_date"],
        total_amount=total,
        notes=data.get("notes"),
        created_by=actor.id,
    )
    session.add(order)
    await session.flush()

    item_ids: list[str] = []
    for item in data["items"]:
        ioi = InboundOrderItem(
            inbound_order_id=order.id,
            product_id=item["product_id"],
            expected_qty=item["expected_qty"],
            unit_price=item["unit_price"],
        )
        session.add(ioi)
        await session.flush()
        item_ids.append(str(ioi.id))

    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="inbound_orders",
        entity_id=order.id,
        new_values={"order_code": code, "status": "DRAFT"},
    )
    await session.commit()
    return {"id": str(order.id), "order_code": code, "status": order.status, "item_ids": item_ids}


async def confirm_inbound_order(session: AsyncSession, *, actor: CurrentUser, order_id: uuid.UUID) -> dict[str, Any]:
    order = await session.scalar(
        select(InboundOrder).where(InboundOrder.id == order_id).with_for_update().execution_options(populate_existing=True)
    )
    if not order:
        raise NotFoundException("Không tìm thấy phiếu nhập.")
    enforce_warehouse_scope(actor, order.warehouse_id)
    if order.status != "DRAFT":
        raise InvalidStateTransitionException(f"Không thể duyệt phiếu nhập ở trạng thái {order.status}.")
    await enforce_maker_checker(session, actor=actor, maker_id=order.created_by)
    order.status = "CONFIRMED"
    order.approved_by = actor.id
    order.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="APPROVE",
        entity_type="inbound_orders",
        entity_id=order.id,
        old_values={"status": "DRAFT"},
        new_values={"status": "CONFIRMED"},
    )
    await session.commit()
    return {"id": str(order.id), "order_code": order.order_code, "status": order.status}


async def receive_inbound_order(
    session: AsyncSession, *, actor: CurrentUser, order_id: uuid.UUID, items_payload: list[dict[str, Any]]
) -> dict[str, Any]:
    """Receive goods into STAGING/QUARANTINE bin, create Batch & QR, check BR-12 tolerance."""
    order = await session.scalar(
        select(InboundOrder)
        .where(InboundOrder.id == order_id)
        .options(selectinload(InboundOrder.items))
        .with_for_update(of=InboundOrder)
        .execution_options(populate_existing=True)
    )
    if not order:
        raise NotFoundException("Không tìm thấy phiếu nhập.")
    enforce_warehouse_scope(actor, order.warehouse_id)
    if order.status not in ("CONFIRMED", "RECEIVING"):
        raise InvalidStateTransitionException(f"Không thể nhận hàng cho phiếu ở trạng thái {order.status}.")

    tol_setting = await session.get(SystemSetting, "inbound_over_tolerance_pct")
    tol_pct = Decimal(str(tol_setting.value)) if tol_setting is not None else Decimal("0")

    # M3: If linked to a PurchaseOrder, lock PO + items for cumulative partial-receipt accounting
    linked_po: PurchaseOrder | None = None
    po_items_by_id: dict[uuid.UUID, PurchaseOrderItem] = {}
    if order.purchase_order_id is not None:
        linked_po = await session.scalar(
            select(PurchaseOrder)
            .where(PurchaseOrder.id == order.purchase_order_id)
            .options(selectinload(PurchaseOrder.items))
            .with_for_update(of=PurchaseOrder)
            .execution_options(populate_existing=True)
        )
        if linked_po is not None:
            po_items_by_id = {pi.id: pi for pi in linked_po.items}

    items_by_id = {i.id: i for i in order.items}
    seen_item_ids: set[uuid.UUID] = set()
    any_requires_qc = False
    created_batches: list[dict[str, str]] = []

    for rec in items_payload:
        item_id = rec["inbound_item_id"]
        if item_id in seen_item_ids:
            raise BadRequestException("Dòng phiếu nhập bị trùng lặp trong payload tiếp nhận.")
        line = items_by_id.get(item_id)
        if not line:
            raise NotFoundException("Dòng phiếu nhập không tồn tại.")
        if line.batch_id is not None:
            raise ConflictException("Dòng phiếu nhập này đã được tiếp nhận trước đó.", code="LINE_ALREADY_RECEIVED")
        seen_item_ids.add(item_id)

        mfg_date = rec.get("manufactured_date")
        exp_date = rec.get("expiry_date")
        if mfg_date and exp_date and exp_date <= mfg_date:
            raise UnprocessableEntityException("Hạn sử dụng (expiry_date) phải lớn hơn ngày sản xuất (manufactured_date).")

        max_allowed = line.expected_qty * (Decimal("1") + tol_pct)
        if rec["received_qty"] > max_allowed:
            raise UnprocessableEntityException(
                f"Số lượng thực nhận ({rec['received_qty']}) vượt dung sai cho phép ({max_allowed}) (BR-12).",
                code="OVER_RECEIPT_NOT_ALLOWED",
            )

        # M3: Cumulative over-receipt validation across multiple partial GRNs against PO line
        linked_poi = po_items_by_id.get(line.purchase_order_item_id) if line.purchase_order_item_id else None
        if linked_poi is not None:
            po_max_allowed = max(Decimal("0"), linked_poi.ordered_qty - linked_poi.cancelled_qty) * (
                Decimal("1") + tol_pct
            )
            if linked_poi.received_qty + rec["received_qty"] > po_max_allowed:
                raise UnprocessableEntityException(
                    f"Tổng số lượng lũy kế nhận trên PO ({linked_poi.received_qty + rec['received_qty']}) "
                    f"vượt dung sai đặt hàng ({po_max_allowed}).",
                    code="PO_OVER_RECEIPT_NOT_ALLOWED",
                )
            linked_poi.received_qty += rec["received_qty"]

        prod = await session.scalar(
            select(Product).where(Product.id == line.product_id).options(joinedload(Product.category))
        )
        assert prod is not None
        req_qc = prod.category.requires_qc if prod.category else False
        if req_qc:
            any_requires_qc = True

        stg_bin = await session.scalar(
            select(WarehouseBin)
            .where(WarehouseBin.id == rec["staging_bin_id"])
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not stg_bin or stg_bin.warehouse_id != order.warehouse_id:
            raise BadRequestException("Staging/Quarantine Bin không thuộc kho của phiếu nhập.")
        if stg_bin.status in ("BLOCKED", "MAINTENANCE"):
            raise ConflictException(f"Staging Bin {stg_bin.code} đang ở trạng thái {stg_bin.status}, không thể tiếp nhận.")

        scan_ok = await enforce_operational_scan_proof(
            session,
            actor=actor,
            warehouse_id=order.warehouse_id,
            operation_type="RECEIVING",
            reference_type="INBOUND_ORDER",
            reference_id=order.id,
            scan_proof=rec.get("scan_proof"),
            expected_bin_id=stg_bin.id,
            expected_product_id=prod.id,
        )

        batch = Batch(
            batch_code=rec["batch_code"],
            product_id=prod.id,
            supplier_id=order.supplier_id,
            supplier_lot_code=rec.get("supplier_lot_code"),
            qr_token=generate_qr_token(rec["batch_code"], prod.sku),
            manufactured_date=mfg_date,
            expiry_date=exp_date,
            unit_cost=line.unit_price,
            initial_qty=rec["received_qty"],
            qc_status="PENDING_QC" if req_qc else "PASSED",
            status="PENDING_QC" if req_qc else "RELEASED",
            created_by=actor.id,
        )
        session.add(batch)
        await session.flush()

        line.batch_id = batch.id
        line.received_qty = rec["received_qty"]
        line.accepted_qty = Decimal("0") if req_qc else rec["received_qty"]
        line.target_bin_id = stg_bin.id
        if scan_ok:
            line.verified_by_scan = True

        session.add(
            InventoryStock(
                warehouse_id=order.warehouse_id,
                bin_id=stg_bin.id,
                product_id=prod.id,
                batch_id=batch.id,
                qty_on_hand=rec["received_qty"],
                qty_reserved=Decimal("0"),
                qty_quarantined=rec["received_qty"] if req_qc else Decimal("0"),
            )
        )
        session.add(
            BatchEvent(
                batch_id=batch.id,
                event_type="RECEIVED",
                from_bin_id=None,
                to_bin_id=stg_bin.id,
                quantity_delta=rec["received_qty"],
                reference_type="INBOUND_ORDER",
                reference_id=order.id,
                actor_id=actor.id,
                event_metadata={"order_code": order.order_code, "requires_qc": req_qc},
            )
        )
        created_batches.append({"batch_id": str(batch.id), "batch_code": batch.batch_code, "qr_token": batch.qr_token})

    all_received = all(item.batch_id is not None for item in order.items)
    order.received_at = datetime.now(UTC)
    if not all_received:
        order.status = "RECEIVING"
    else:
        any_pending_qc = any_requires_qc or any(
            item.accepted_qty == 0 and item.received_qty > 0 for item in order.items
        )
        order.status = "QC_PENDING" if any_pending_qc else "PUTAWAY"
    order.row_version += 1

    # M3: Update parent PurchaseOrder cumulative receiving status
    po_status_out: str | None = None
    if linked_po is not None and linked_po.status not in ("CLOSED", "CANCELLED"):
        all_po_fulfilled = all(
            (pi.received_qty + pi.cancelled_qty) >= pi.ordered_qty for pi in linked_po.items
        )
        any_po_received = any(pi.received_qty > 0 for pi in linked_po.items)
        if all_po_fulfilled:
            linked_po.status = "RECEIVED"
        elif any_po_received:
            linked_po.status = "PARTIALLY_RECEIVED"
        linked_po.row_version += 1
        po_status_out = linked_po.status

    append_audit_log(
        session,
        actor=actor,
        action="RECEIVE",
        entity_type="inbound_orders",
        entity_id=order.id,
        new_values={
            "order_code": order.order_code,
            "status": order.status,
            "batches_count": len(created_batches),
            "purchase_order_status": po_status_out,
        },
    )
    await session.commit()
    await ws_manager.broadcast_warehouse(
        order.warehouse_id, "INBOUND_RECEIVED", {"order_code": order.order_code, "batches": created_batches}
    )
    return {
        "id": str(order.id),
        "status": order.status,
        "purchase_order_status": po_status_out,
        "batches": created_batches,
    }


async def putaway_inbound_order(
    session: AsyncSession, *, actor: CurrentUser, order_id: uuid.UUID, allocations: list[dict[str, Any]]
) -> dict[str, Any]:
    """Split putaway from Staging/Quarantine to compatible storage bins (BR-05, BR-06, BR-07).

    Global Lock Order: InboundOrder -> Sorted Destination (Rack/Level/Bin) -> Sorted InventoryStock.
    """
    order = await session.scalar(
        select(InboundOrder)
        .where(InboundOrder.id == order_id)
        .options(selectinload(InboundOrder.items))
        .with_for_update(of=InboundOrder)
        .execution_options(populate_existing=True)
    )
    if not order:
        raise NotFoundException("Không tìm thấy phiếu nhập.")
    enforce_warehouse_scope(actor, order.warehouse_id)
    if order.status not in ("PUTAWAY", "QC_PENDING"):
        raise InvalidStateTransitionException(f"Không thể Putaway phiếu ở trạng thái {order.status}.")

    items_by_id = {i.id: i for i in order.items}

    # Resolve & validate lines, batches, products, and warehouse ownership before locking
    resolved: list[tuple[dict[str, Any], InboundOrderItem, Batch, Product]] = []
    stock_pairs: list[tuple[uuid.UUID, uuid.UUID]] = []
    for alloc in allocations:
        line = items_by_id.get(alloc["inbound_item_id"])
        if not line or not line.batch_id:
            raise NotFoundException("Dòng nhập chưa có lô hàng.")
        batch = await session.get(Batch, line.batch_id)
        prod = await session.get(Product, line.product_id)
        assert batch is not None and prod is not None
        if batch.status != "RELEASED":
            raise ConflictException(
                f"Lô {batch.batch_code} đang ở trạng thái {batch.status}, chưa được phép Putaway (BR-08).",
                code="BATCH_RECALLED_OR_QUARANTINED",
            )
        from_bn = await session.get(WarehouseBin, alloc["from_bin_id"])
        to_bn = await session.get(WarehouseBin, alloc["to_bin_id"])
        if not from_bn or from_bn.warehouse_id != order.warehouse_id:
            raise BadRequestException("Staging Bin nguồn không thuộc kho của phiếu nhập.")
        if not to_bn or to_bn.warehouse_id != order.warehouse_id:
            raise BadRequestException("Storage Bin đích không thuộc kho của phiếu nhập.")
        scan_ok = await enforce_operational_scan_proof(
            session,
            actor=actor,
            warehouse_id=order.warehouse_id,
            operation_type="PUTAWAY",
            reference_type="INBOUND_ORDER",
            reference_id=order.id,
            scan_proof=alloc.get("scan_proof"),
            expected_bin_id=to_bn.id,
            expected_batch_id=batch.id,
        )
        if scan_ok:
            line.verified_by_scan = True
        resolved.append((alloc, line, batch, prod))
        stock_pairs.append((alloc["from_bin_id"], batch.id))
        stock_pairs.append((alloc["to_bin_id"], batch.id))

    # Step 1 (Lock Order): Validate & lock destination bins in deterministic bin_id order
    for alloc, _line, batch, prod in sorted(resolved, key=lambda x: str(x[0]["to_bin_id"])):
        await validate_bin_putaway(
            session, bin_id=alloc["to_bin_id"], product=prod, batch_id=batch.id, quantity=alloc["quantity"]
        )

    # Step 2 (Lock Order): Batched canonical lock on all source & destination stock rows
    locked = await lock_stocks_canonical(session, stock_pairs)

    staging_bins_touched: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for alloc, line, batch, prod in resolved:
        src_key = (alloc["from_bin_id"], batch.id)
        dst_key = (alloc["to_bin_id"], batch.id)
        staging_bins_touched.add(src_key)

        src_stk = locked.get(src_key)
        if src_stk is None or src_stk.qty_available < alloc["quantity"]:
            raise InsufficientStockException("Số lượng khả dụng tại Staging Bin không đủ để Putaway.")

        src_stk.qty_on_hand -= alloc["quantity"]
        src_stk.last_movement_at = datetime.now(UTC)

        dst_stk = locked.get(dst_key)
        if dst_stk is None:
            dst_stk = InventoryStock(
                warehouse_id=order.warehouse_id,
                bin_id=alloc["to_bin_id"],
                product_id=prod.id,
                batch_id=batch.id,
                qty_on_hand=alloc["quantity"],
                qty_reserved=Decimal("0"),
                qty_quarantined=Decimal("0"),
            )
            session.add(dst_stk)
            await session.flush()
            locked[dst_key] = dst_stk
        else:
            dst_stk.qty_on_hand += alloc["quantity"]
            dst_stk.last_movement_at = datetime.now(UTC)

        line.target_bin_id = alloc["to_bin_id"]
        session.add(
            BatchEvent(
                batch_id=batch.id,
                event_type="PUTAWAY",
                from_bin_id=alloc["from_bin_id"],
                to_bin_id=alloc["to_bin_id"],
                quantity_delta=alloc["quantity"],
                reference_type="INBOUND_ORDER",
                reference_id=order.id,
                actor_id=actor.id,
                event_metadata={"order_code": order.order_code},
            )
        )

    await session.flush()
    # Mark COMPLETED only when all touched staging stocks have 0 available qty left (supports partial putaway)
    has_remaining_staging = any(
        (locked.get(k) is not None and locked[k].qty_available > 0) for k in staging_bins_touched
    )
    order.status = "PUTAWAY" if has_remaining_staging else "COMPLETED"
    order.row_version += 1

    append_audit_log(
        session,
        actor=actor,
        action="PUTAWAY",
        entity_type="inbound_orders",
        entity_id=order.id,
        new_values={"order_code": order.order_code, "status": order.status, "allocations_count": len(allocations)},
    )
    await session.commit()
    await ws_manager.broadcast_warehouse(order.warehouse_id, "PUTAWAY_COMPLETED", {"order_code": order.order_code})
    return {"id": str(order.id), "status": order.status}


# ==============================================================================
# MODULE 14: QUALITY CONTROL (MOD-10, BR-08)
# ==============================================================================


async def create_qc_inspection(session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["warehouse_id"])
    if data["passed_qty"] + data["failed_qty"] != data["inspected_qty"]:
        raise UnprocessableEntityException("passed_qty + failed_qty phải bằng inspected_qty.")

    batch = await session.scalar(
        select(Batch).where(Batch.id == data["batch_id"]).with_for_update().execution_options(populate_existing=True)
    )
    if not batch:
        raise NotFoundException("Không tìm thấy lô hàng.")
    await enforce_batch_warehouse_scope(session, actor, batch.id)

    if data.get("bin_id") is not None:
        qc_bin = await session.get(WarehouseBin, data["bin_id"])
        if not qc_bin or qc_bin.warehouse_id != data["warehouse_id"]:
            raise BadRequestException(
                "Vị trí Bin kiểm định không thuộc nhà kho được chỉ định.",
                code="BATCH_WAREHOUSE_MISMATCH",
            )

    has_stock_in_wh = await session.scalar(
        select(InventoryStock.id)
        .where(
            InventoryStock.batch_id == batch.id,
            InventoryStock.warehouse_id == data["warehouse_id"],
            InventoryStock.qty_on_hand > 0,
        )
        .limit(1)
    )
    if has_stock_in_wh is None:
        raise BadRequestException(
            "Lô hàng không có tồn kho tại nhà kho được chỉ định.",
            code="BATCH_WAREHOUSE_MISMATCH",
        )

    code = f"QC-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    qc = QualityInspection(
        inspection_code=code,
        batch_id=batch.id,
        warehouse_id=data["warehouse_id"],
        bin_id=data.get("bin_id"),
        reference_type=data["reference_type"],
        reference_id=data.get("reference_id"),
        inspected_qty=data["inspected_qty"],
        passed_qty=data["passed_qty"],
        failed_qty=data["failed_qty"],
        result=data["result"],
        checklist_json=data.get("checklist_json", {}),
        notes=data.get("notes"),
        inspector_id=actor.id,
    )
    session.add(qc)
    await session.flush()

    # Apply BR-08 stock & batch transitions (strictly scoped to data["warehouse_id"])
    stocks = (
        (
            await session.execute(
                select(InventoryStock)
                .where(
                    InventoryStock.batch_id == batch.id,
                    InventoryStock.warehouse_id == data["warehouse_id"],
                    InventoryStock.qty_on_hand > 0,
                )
                .order_by(InventoryStock.bin_id.asc(), InventoryStock.batch_id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )

    created_alert = None
    if data["result"] == "PASS":
        batch.qc_status = "PASSED"
        batch.status = "RELEASED"
        release_rem = data["passed_qty"]
        for stk in stocks:
            dec = min(stk.qty_quarantined, release_rem)
            stk.qty_quarantined -= dec
            release_rem -= dec
        ev_type = "QC_PASSED"
    elif data["result"] == "FAIL":
        batch.qc_status = "FAILED"
        batch.status = "QUARANTINED"
        for stk in stocks:
            stk.qty_quarantined = stk.qty_on_hand - stk.qty_reserved
        ev_type = "QC_FAILED"
        al, is_new = await upsert_active_alert(
            session,
            alert_code=f"ALT-QC-{uuid.uuid4().hex[:8].upper()}",
            alert_type="QC_FAIL",
            severity="HIGH",
            warehouse_id=data["warehouse_id"],
            bin_id=data.get("bin_id"),
            product_id=batch.product_id,
            batch_id=batch.id,
            title=f"Lô {batch.batch_code} không đạt kiểm định QC",
            message=f"Phiếu {code}: {data['failed_qty']} đơn vị bị cách ly.",
            target_role_code="QC_INSPECTOR",
        )
        if is_new:
            created_alert = al
    else:  # CONDITIONAL_PASS
        batch.qc_status = "CONDITIONAL"
        batch.status = "RELEASED"
        release_rem = data["passed_qty"]
        for stk in stocks:
            dec = min(stk.qty_quarantined, release_rem)
            stk.qty_quarantined -= dec
            release_rem -= dec
        ev_type = "QC_CONDITIONAL"

    # Update matching inbound_order_item accepted/rejected qty if linked within warehouse
    inb_item = await session.scalar(
        select(InboundOrderItem)
        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
        .where(InboundOrderItem.batch_id == batch.id, InboundOrder.warehouse_id == data["warehouse_id"])
    )
    if inb_item:
        inb_item.accepted_qty = data["passed_qty"]
        inb_item.rejected_qty = data["failed_qty"]

    session.add(
        BatchEvent(
            batch_id=batch.id,
            event_type=ev_type,
            from_bin_id=data.get("bin_id"),
            to_bin_id=data.get("bin_id"),
            quantity_delta=Decimal("0"),
            reference_type="QC_INSPECTION",
            reference_id=qc.id,
            actor_id=actor.id,
            event_metadata={
                "result": data["result"],
                "passed": str(data["passed_qty"]),
                "failed": str(data["failed_qty"]),
            },
        )
    )
    append_audit_log(
        session,
        actor=actor,
        action="QC_INSPECT",
        entity_type="quality_inspections",
        entity_id=qc.id,
        new_values={"inspection_code": code, "result": data["result"]},
    )
    await session.commit()
    await ws_manager.broadcast_warehouse(
        data["warehouse_id"], "QC_COMPLETED", {"batch_id": str(batch.id), "result": qc.result}
    )
    if created_alert is not None:
        await ws_manager.broadcast_alert(
            {
                "id": str(created_alert.id),
                "alert_code": created_alert.alert_code,
                "severity": created_alert.severity,
                "title": created_alert.title,
                "warehouse_id": str(created_alert.warehouse_id) if created_alert.warehouse_id else None,
            }
        )
    return {"id": str(qc.id), "inspection_code": code, "result": qc.result, "batch_status": batch.status}


async def override_qc_inspection(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    qc_id: uuid.UUID,
    new_result: str,
    passed_qty: Decimal,
    failed_qty: Decimal,
    override_reason: str,
) -> dict[str, Any]:
    """M0 Fix: Atomically synchronize InventoryStock.qty_quarantined & InboundOrderItem on QC override."""
    qc = await session.scalar(
        select(QualityInspection).where(QualityInspection.id == qc_id).with_for_update().execution_options(populate_existing=True)
    )
    if not qc:
        raise NotFoundException("Không tìm thấy phiếu kiểm định QC.")
    enforce_warehouse_scope(actor, qc.warehouse_id)
    if passed_qty + failed_qty != qc.inspected_qty:
        raise UnprocessableEntityException("passed_qty + failed_qty phải bằng inspected_qty.")

    await enforce_maker_checker(session, actor=actor, maker_id=qc.inspector_id)

    batch = await session.scalar(
        select(Batch).where(Batch.id == qc.batch_id).with_for_update().execution_options(populate_existing=True)
    )
    assert batch is not None
    await enforce_batch_warehouse_scope(session, actor, batch.id)

    stocks = (
        (
            await session.execute(
                select(InventoryStock)
                .where(
                    InventoryStock.batch_id == batch.id,
                    InventoryStock.warehouse_id == qc.warehouse_id,
                    InventoryStock.qty_on_hand > 0,
                )
                .order_by(InventoryStock.bin_id.asc(), InventoryStock.batch_id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )

    old_res = qc.result
    qc.result = new_result
    qc.passed_qty = passed_qty
    qc.failed_qty = failed_qty
    qc.overridden_by = actor.id
    qc.override_reason = override_reason
    qc.overridden_at = datetime.now(UTC)

    created_alert = None
    if new_result == "PASS":
        batch.qc_status = "PASSED"
        batch.status = "RELEASED"
        for stk in stocks:
            stk.qty_quarantined = Decimal("0")
            stk.last_movement_at = datetime.now(UTC)
    elif new_result == "FAIL":
        batch.qc_status = "FAILED"
        batch.status = "QUARANTINED"
        for stk in stocks:
            stk.qty_quarantined = stk.qty_on_hand - stk.qty_reserved
            stk.last_movement_at = datetime.now(UTC)
        al, is_new = await upsert_active_alert(
            session,
            alert_code=f"ALT-QCO-{uuid.uuid4().hex[:8].upper()}",
            alert_type="QC_FAIL",
            severity="HIGH",
            warehouse_id=qc.warehouse_id,
            bin_id=qc.bin_id,
            product_id=batch.product_id,
            batch_id=batch.id,
            title=f"Ghi đè QC FAIL cho lô {batch.batch_code}",
            message=f"Phiếu {qc.inspection_code} được ghi đè FAIL ({override_reason}).",
            target_role_code="QC_INSPECTOR",
        )
        if is_new:
            created_alert = al
    else:  # CONDITIONAL_PASS
        batch.qc_status = "CONDITIONAL"
        batch.status = "RELEASED"
        # Hold exactly `failed_qty` in quarantine across bins (bounded by non-reserved stock)
        rem_quar = failed_qty
        for stk in stocks:
            max_q = stk.qty_on_hand - stk.qty_reserved
            assign_q = min(max_q, rem_quar)
            stk.qty_quarantined = assign_q
            stk.last_movement_at = datetime.now(UTC)
            rem_quar -= assign_q

    inb_item = await session.scalar(select(InboundOrderItem).where(InboundOrderItem.batch_id == batch.id))
    if inb_item:
        inb_item.accepted_qty = passed_qty
        inb_item.rejected_qty = failed_qty

    session.add(
        BatchEvent(
            batch_id=batch.id,
            event_type="QC_OVERRIDDEN",
            quantity_delta=Decimal("0"),
            reference_type="QC_INSPECTION",
            reference_id=qc.id,
            actor_id=actor.id,
            event_metadata={
                "old_result": old_res,
                "new_result": new_result,
                "passed_qty": str(passed_qty),
                "failed_qty": str(failed_qty),
                "reason": override_reason,
            },
        )
    )
    append_audit_log(
        session,
        actor=actor,
        action="QC_OVERRIDE",
        entity_type="quality_inspections",
        entity_id=qc.id,
        old_values={"result": old_res},
        new_values={"result": new_result, "passed_qty": str(passed_qty), "failed_qty": str(failed_qty), "reason": override_reason},
    )
    await session.commit()
    for wh_id in {s.warehouse_id for s in stocks} | {qc.warehouse_id}:
        await ws_manager.broadcast_warehouse(
            wh_id, "QC_OVERRIDDEN", {"batch_id": str(batch.id), "new_result": new_result}
        )
    if created_alert is not None:
        await ws_manager.broadcast_alert(
            {
                "id": str(created_alert.id),
                "alert_code": created_alert.alert_code,
                "severity": created_alert.severity,
                "title": created_alert.title,
                "warehouse_id": str(created_alert.warehouse_id) if created_alert.warehouse_id else None,
            }
        )
    return {"id": str(qc.id), "result": qc.result, "batch_status": batch.status}


# ==============================================================================
# MODULE 15: SALES ORDER MANAGEMENT (MOD-12)
# ==============================================================================


async def create_sales_order(session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]) -> dict[str, Any]:
    if data.get("warehouse_id") is not None:
        enforce_warehouse_scope(actor, data["warehouse_id"])
    code = f"SO-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    total = sum(Decimal(i["ordered_qty"]) * Decimal(i["unit_price"]) for i in data["items"])
    so = SalesOrder(
        order_code=code,
        customer_name=data["customer_name"],
        customer_code=data["customer_code"],
        customer_phone=data.get("customer_phone"),
        shipping_address=data["shipping_address"],
        warehouse_id=data["warehouse_id"],
        priority=data["priority"],
        status="DRAFT",
        due_date=data["due_date"],
        total_amount=total,
        created_by=actor.id,
    )
    session.add(so)
    await session.flush()
    item_ids: list[str] = []
    for item in data["items"]:
        soi = SalesOrderItem(
            sales_order_id=so.id,
            product_id=item["product_id"],
            ordered_qty=item["ordered_qty"],
            unit_price=item["unit_price"],
        )
        session.add(soi)
        await session.flush()
        item_ids.append(str(soi.id))
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="sales_orders",
        entity_id=so.id,
        new_values={"order_code": code, "total_amount": str(total)},
    )
    await session.commit()
    return {"id": str(so.id), "order_code": code, "status": so.status, "item_ids": item_ids}


# ==============================================================================
# MODULE 12: OUTBOUND MANAGEMENT (MOD-08, FEFO/FIFO BR-09, BR-10, BR-13, BR-15)
# ==============================================================================


async def create_outbound_order(session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["warehouse_id"])
    strategy = data.get("picking_strategy")
    if strategy not in ("FEFO", "FIFO"):
        strat_row = await session.get(SystemSetting, "default_picking_strategy")
        strategy = (
            strat_row.value
            if strat_row is not None and strat_row.value in ("FEFO", "FIFO")
            else "FEFO"
        )
    code = f"OUT-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    oo = OutboundOrder(
        order_code=code,
        warehouse_id=data["warehouse_id"],
        sales_order_id=data.get("sales_order_id"),
        picking_strategy=strategy,
        status="DRAFT",
        requested_by=actor.id,
        notes=data.get("notes"),
    )
    session.add(oo)
    await session.flush()
    for item in data["items"]:
        session.add(
            OutboundOrderItem(
                outbound_order_id=oo.id,
                sales_order_item_id=item.get("sales_order_item_id"),
                product_id=item["product_id"],
                requested_qty=item["requested_qty"],
                unit_price=item["unit_price"],
            )
        )
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="outbound_orders",
        entity_id=oo.id,
        new_values={"order_code": code, "picking_strategy": oo.picking_strategy},
    )
    await session.commit()
    return {"id": str(oo.id), "order_code": code, "status": oo.status}


async def approve_outbound_order(session: AsyncSession, *, actor: CurrentUser, order_id: uuid.UUID) -> dict[str, Any]:
    oo = await session.scalar(
        select(OutboundOrder).where(OutboundOrder.id == order_id).with_for_update().execution_options(populate_existing=True)
    )
    if not oo:
        raise NotFoundException("Không tìm thấy phiếu xuất.")
    enforce_warehouse_scope(actor, oo.warehouse_id)
    if oo.status != "DRAFT":
        raise InvalidStateTransitionException(f"Không thể duyệt phiếu xuất ở trạng thái {oo.status}.")
    await enforce_maker_checker(session, actor=actor, maker_id=oo.requested_by)
    oo.status = "APPROVED"
    oo.approved_by = actor.id
    oo.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="APPROVE",
        entity_type="outbound_orders",
        entity_id=oo.id,
        old_values={"status": "DRAFT"},
        new_values={"status": "APPROVED"},
    )
    await session.commit()
    return {"id": str(oo.id), "order_code": oo.order_code, "status": oo.status}


async def allocate_outbound_order(session: AsyncSession, *, actor: CurrentUser, order_id: uuid.UUID) -> dict[str, Any]:
    """Allocate eligible stock using strict FEFO or FIFO (BR-09, BR-10, BR-02).

    M0 Hardening: Acquires FOR UPDATE on OutboundOrder header and executes a single global
    canonical stock lock pass across all line items to prevent duplicate allocation & deadlocks.
    """
    oo = await session.scalar(
        select(OutboundOrder)
        .where(OutboundOrder.id == order_id)
        .options(selectinload(OutboundOrder.items))
        .with_for_update(of=OutboundOrder)
        .execution_options(populate_existing=True)
    )
    if not oo:
        raise NotFoundException("Không tìm thấy phiếu xuất.")
    enforce_warehouse_scope(actor, oo.warehouse_id)
    if oo.status != "APPROVED":
        raise InvalidStateTransitionException(
            f"Chỉ phân bổ được phiếu xuất ở trạng thái APPROVED (hiện tại: {oo.status})."
        )

    today = date.today()
    # Gather all candidate rows across all items first, then lock in ONE canonical pass
    candidates_by_item: dict[uuid.UUID, list[tuple[InventoryStock, Batch, WarehouseBin]]] = {}
    all_pairs: list[tuple[uuid.UUID, uuid.UUID]] = []
    for item in oo.items:
        stmt = (
            select(InventoryStock, Batch, WarehouseBin)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
            .where(
                InventoryStock.warehouse_id == oo.warehouse_id,
                InventoryStock.product_id == item.product_id,
                Batch.status == "RELEASED",
                (Batch.expiry_date.is_(None)) | (Batch.expiry_date > today),
                (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) > 0,
            )
        )
        if oo.picking_strategy == "FEFO":
            stmt = stmt.order_by(Batch.expiry_date.asc().nulls_last(), Batch.received_at.asc(), WarehouseBin.code.asc())
        else:
            stmt = stmt.order_by(Batch.received_at.asc(), WarehouseBin.code.asc())

        cands: list[tuple[InventoryStock, Batch, WarehouseBin]] = [
            (s, b, bn) for s, b, bn in (await session.execute(stmt)).all()
        ]
        candidates_by_item[item.id] = cands
        all_pairs.extend((s.bin_id, s.batch_id) for s, _, _ in cands)

    locked_map = await lock_stocks_canonical(session, all_pairs)

    seq = 1
    created_tasks: list[dict[str, Any]] = []
    for item in oo.items:
        candidates = candidates_by_item[item.id]
        remaining = item.requested_qty
        alloc_plan: list[tuple[InventoryStock, Batch, WarehouseBin, Decimal]] = []
        for s_cand, b_cand, bn_cand in candidates:
            if remaining <= 0:
                break
            stk = locked_map.get((s_cand.bin_id, s_cand.batch_id))
            if stk is None:
                continue
            avail = stk.qty_available
            if avail <= 0:
                continue
            take = min(avail, remaining)
            alloc_plan.append((stk, b_cand, bn_cand, take))
            remaining -= take

        if remaining > 0:
            raise InsufficientStockException(
                f"Không đủ tồn kho khả dụng hợp lệ (FEFO/FIFO) cho sản phẩm {item.product_id} (thiếu {remaining}).",
                code="INSUFFICIENT_ELIGIBLE_STOCK",
            )

        for stk, b_cand, bn_cand, take in alloc_plan:
            stk.qty_reserved += take
            if item.batch_id is None:
                item.batch_id = b_cand.id
            pt = PickTask(
                task_code=f"PCK-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
                outbound_order_id=oo.id,
                outbound_item_id=item.id,
                bin_id=bn_cand.id,
                batch_id=b_cand.id,
                sequence_order=seq,
                qty_to_pick=take,
                status="PENDING",
            )
            session.add(pt)
            await session.flush()
            seq += 1
            session.add(
                BatchEvent(
                    batch_id=b_cand.id,
                    event_type="RESERVED",
                    from_bin_id=bn_cand.id,
                    to_bin_id=bn_cand.id,
                    quantity_delta=-take,
                    reference_type="OUTBOUND_ORDER",
                    reference_id=oo.id,
                    actor_id=actor.id,
                    event_metadata={"order_code": oo.order_code, "strategy": oo.picking_strategy},
                )
            )
            created_tasks.append(
                {
                    "task_id": str(pt.id),
                    "task_code": pt.task_code,
                    "bin_code": bn_cand.code,
                    "batch_code": b_cand.batch_code,
                    "expiry_date": b_cand.expiry_date.isoformat() if b_cand.expiry_date else None,
                    "qty_to_pick": str(take),
                }
            )

        item.allocated_qty = item.requested_qty
        if item.sales_order_item_id:
            soi = await session.get(SalesOrderItem, item.sales_order_item_id)
            if soi:
                soi.allocated_qty += item.requested_qty

    oo.status = "ALLOCATED"
    oo.row_version += 1
    if oo.sales_order_id:
        so = await session.get(SalesOrder, oo.sales_order_id)
        if so and so.status in ("DRAFT", "CONFIRMED"):
            so.status = "ALLOCATED"

    append_audit_log(
        session,
        actor=actor,
        action="ALLOCATE",
        entity_type="outbound_orders",
        entity_id=oo.id,
        old_values={"status": "APPROVED"},
        new_values={"status": "ALLOCATED", "pick_tasks_count": len(created_tasks)},
    )
    await session.commit()
    return {"id": str(oo.id), "status": oo.status, "pick_tasks": created_tasks}


async def start_pick_task(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    order_id: uuid.UUID,
    task_id: uuid.UUID,
) -> dict[str, Any]:
    """Transition PickTask PENDING -> IN_PROGRESS and record started_at for picker productivity KPIs."""
    oo = await session.scalar(
        select(OutboundOrder)
        .where(OutboundOrder.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not oo:
        raise NotFoundException("Không tìm thấy phiếu xuất.")
    enforce_warehouse_scope(actor, oo.warehouse_id)
    pt = await session.scalar(
        select(PickTask).where(PickTask.id == task_id).with_for_update().execution_options(populate_existing=True)
    )
    if not pt or pt.outbound_order_id != order_id:
        raise NotFoundException("Không tìm thấy tác vụ nhặt hàng.")
    if pt.status == "IN_PROGRESS":
        return {
            "task_id": str(pt.id),
            "status": pt.status,
            "started_at": pt.started_at.isoformat() if pt.started_at else None,
        }
    if pt.status != "PENDING":
        raise InvalidStateTransitionException(f"Chỉ bắt đầu được Pick Task ở trạng thái PENDING (hiện tại: {pt.status}).")

    now = datetime.now(UTC)
    pt.status = "IN_PROGRESS"
    pt.started_at = now
    pt.assigned_to = actor.id
    pt.row_version += 1
    if oo.status == "ALLOCATED":
        oo.status = "PICKING"
        oo.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="PICK_START",
        entity_type="pick_tasks",
        entity_id=pt.id,
        new_values={"status": "IN_PROGRESS", "started_at": now.isoformat()},
    )
    await session.commit()
    return {"task_id": str(pt.id), "status": pt.status, "started_at": now.isoformat()}


async def complete_pick_task(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    order_id: uuid.UUID,
    task_id: uuid.UUID,
    qty_picked: Decimal,
    short_pick_reason: str | None = None,
    scan_proof: dict[str, Any] | None = None,
) -> dict[str, Any]:
    oo = await session.scalar(
        select(OutboundOrder).where(OutboundOrder.id == order_id).with_for_update().execution_options(populate_existing=True)
    )
    if not oo:
        raise NotFoundException("Không tìm thấy phiếu xuất.")
    enforce_warehouse_scope(actor, oo.warehouse_id)
    pt = await session.scalar(
        select(PickTask).where(PickTask.id == task_id).with_for_update().execution_options(populate_existing=True)
    )
    if not pt or pt.outbound_order_id != order_id:
        raise NotFoundException("Không tìm thấy tác vụ nhặt hàng.")
    if pt.status not in ("PENDING", "IN_PROGRESS"):
        raise InvalidStateTransitionException(f"Tác vụ đã ở trạng thái {pt.status}.")
    if qty_picked > pt.qty_to_pick:
        raise BadRequestException("qty_picked không được vượt quá qty_to_pick.")

    scan_ok = await enforce_operational_scan_proof(
        session,
        actor=actor,
        warehouse_id=oo.warehouse_id,
        operation_type="PICKING",
        reference_type="PICK_TASK",
        reference_id=pt.id,
        scan_proof=scan_proof,
        expected_bin_id=pt.bin_id,
        expected_batch_id=pt.batch_id,
    )

    ooi = await session.get(OutboundOrderItem, pt.outbound_item_id)
    assert ooi is not None

    short_diff = pt.qty_to_pick - qty_picked
    now = datetime.now(UTC)
    if pt.started_at is None:
        pt.started_at = now
    pt.qty_picked = qty_picked
    pt.assigned_to = actor.id
    pt.completed_at = now
    if scan_ok:
        pt.verified_by_scan = True
    pt.row_version += 1

    if short_diff > 0:
        pt.status = "SHORT_PICKED"
        # BR-13: Immediately release unpicked reservation back to available
        locked = await lock_stocks_canonical(session, [(pt.bin_id, pt.batch_id)])
        stk = locked.get((pt.bin_id, pt.batch_id))
        if stk:
            stk.qty_reserved = max(Decimal("0"), stk.qty_reserved - short_diff)
        session.add(
            BatchEvent(
                batch_id=pt.batch_id,
                event_type="SHORT_PICKED",
                from_bin_id=pt.bin_id,
                to_bin_id=pt.bin_id,
                quantity_delta=Decimal("0"),
                reference_type="OUTBOUND_ORDER",
                reference_id=oo.id,
                actor_id=actor.id,
                event_metadata={"short_qty": str(short_diff), "reason": short_pick_reason or "Shortage"},
            )
        )
    else:
        pt.status = "COMPLETED"
        session.add(
            BatchEvent(
                batch_id=pt.batch_id,
                event_type="PICKED",
                from_bin_id=pt.bin_id,
                to_bin_id=pt.bin_id,
                quantity_delta=Decimal("0"),
                reference_type="OUTBOUND_ORDER",
                reference_id=oo.id,
                actor_id=actor.id,
                event_metadata={"qty_picked": str(qty_picked)},
            )
        )

    ooi.picked_qty += qty_picked
    oo.status = "PICKING"
    oo.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="PICK_COMPLETE",
        entity_type="pick_tasks",
        entity_id=pt.id,
        new_values={"status": pt.status, "qty_picked": str(qty_picked), "short_diff": str(short_diff)},
    )
    await session.commit()
    return {
        "task_id": str(pt.id),
        "status": pt.status,
        "qty_picked": str(pt.qty_picked),
        "verified_by_scan": pt.verified_by_scan,
    }


async def dispatch_outbound_order(session: AsyncSession, *, actor: CurrentUser, order_id: uuid.UUID) -> dict[str, Any]:
    oo = await session.scalar(
        select(OutboundOrder)
        .where(OutboundOrder.id == order_id)
        .options(selectinload(OutboundOrder.items), selectinload(OutboundOrder.pick_tasks))
        .with_for_update(of=OutboundOrder)
        .execution_options(populate_existing=True)
    )
    if not oo:
        raise NotFoundException("Không tìm thấy phiếu xuất.")
    enforce_warehouse_scope(actor, oo.warehouse_id)
    if oo.status not in ("PICKING", "PACKED"):
        raise InvalidStateTransitionException(f"Không thể xuất kho phiếu ở trạng thái {oo.status}.")

    open_tasks = [t for t in oo.pick_tasks if t.status in ("PENDING", "IN_PROGRESS")]
    if open_tasks:
        raise ConflictException("Còn tác vụ nhặt hàng chưa hoàn tất.", code="PICK_TASKS_INCOMPLETE")

    locked = await lock_stocks_canonical(session, [(t.bin_id, t.batch_id) for t in oo.pick_tasks if t.qty_picked > 0])
    dispatched_batch_ids: set[uuid.UUID] = set()
    for t in oo.pick_tasks:
        if t.qty_picked <= 0:
            continue
        stk = locked[(t.bin_id, t.batch_id)]
        stk.qty_on_hand -= t.qty_picked
        stk.qty_reserved -= t.qty_picked
        stk.last_movement_at = datetime.now(UTC)
        dispatched_batch_ids.add(t.batch_id)

        session.add(
            BatchEvent(
                batch_id=t.batch_id,
                event_type="DISPATCHED",
                from_bin_id=t.bin_id,
                to_bin_id=None,
                quantity_delta=-t.qty_picked,
                reference_type="OUTBOUND_ORDER",
                reference_id=oo.id,
                actor_id=actor.id,
                event_metadata={"order_code": oo.order_code},
            )
        )

    # M0 Fix: Flush stock deductions BEFORE checking remaining batch qty (autoflush=False!)
    await session.flush()
    for batch_id in sorted(dispatched_batch_ids, key=str):
        rem = await session.scalar(
            select(func.coalesce(func.sum(InventoryStock.qty_on_hand), 0)).where(InventoryStock.batch_id == batch_id)
        )
        if Decimal(rem or 0) == 0:
            bat = await session.get(Batch, batch_id)
            if bat and bat.status == "RELEASED":
                bat.status = "DEPLETED"

    oo.status = "DISPATCHED"
    oo.dispatched_at = datetime.now(UTC)
    oo.row_version += 1

    # BR-13: Sync SalesOrder shipped_qty & status (only mark SHIPPED when all lines fully shipped)
    if oo.sales_order_id:
        for item in oo.items:
            if item.sales_order_item_id:
                soi = await session.get(SalesOrderItem, item.sales_order_item_id)
                if soi:
                    soi.shipped_qty += item.picked_qty
        so = await session.scalar(
            select(SalesOrder).where(SalesOrder.id == oo.sales_order_id).options(selectinload(SalesOrder.items))
        )
        if so:
            all_shipped = len(so.items) > 0 and all(si.shipped_qty >= si.ordered_qty for si in so.items)
            so.status = "SHIPPED" if all_shipped else "PICKING"

    append_audit_log(
        session,
        actor=actor,
        action="DISPATCH",
        entity_type="outbound_orders",
        entity_id=oo.id,
        new_values={"status": "DISPATCHED"},
    )
    await session.commit()
    await ws_manager.broadcast_warehouse(oo.warehouse_id, "OUTBOUND_DISPATCHED", {"order_code": oo.order_code})
    return {"id": str(oo.id), "order_code": oo.order_code, "status": oo.status}


async def cancel_outbound_order(session: AsyncSession, *, actor: CurrentUser, order_id: uuid.UUID) -> dict[str, Any]:
    oo = await session.scalar(
        select(OutboundOrder)
        .where(OutboundOrder.id == order_id)
        .options(selectinload(OutboundOrder.items), selectinload(OutboundOrder.pick_tasks))
        .with_for_update(of=OutboundOrder)
        .execution_options(populate_existing=True)
    )
    if not oo:
        raise NotFoundException("Không tìm thấy phiếu xuất.")
    enforce_warehouse_scope(actor, oo.warehouse_id)
    if oo.status in ("DISPATCHED", "CANCELLED"):
        raise InvalidStateTransitionException(f"Không thể hủy phiếu ở trạng thái {oo.status}.")

    old_status = oo.status
    if oo.status in ("ALLOCATED", "PICKING", "PACKED"):
        pairs = [(t.bin_id, t.batch_id) for t in oo.pick_tasks if t.status != "CANCELLED"]
        locked = await lock_stocks_canonical(session, pairs)
        for t in oo.pick_tasks:
            if t.status == "CANCELLED":
                continue
            release_qty = t.qty_to_pick if t.status != "SHORT_PICKED" else t.qty_picked
            stk = locked.get((t.bin_id, t.batch_id))
            if stk and release_qty > 0:
                stk.qty_reserved = max(Decimal("0"), stk.qty_reserved - release_qty)
                session.add(
                    BatchEvent(
                        batch_id=t.batch_id,
                        event_type="RELEASED",
                        from_bin_id=t.bin_id,
                        to_bin_id=t.bin_id,
                        quantity_delta=release_qty,
                        reference_type="OUTBOUND_ORDER",
                        reference_id=oo.id,
                        actor_id=actor.id,
                        event_metadata={"reason": "OUTBOUND_CANCELLED"},
                    )
                )
            t.status = "CANCELLED"
            t.row_version += 1

        # M0 Fix: Revert SalesOrderItem allocated_qty when cancelling an allocated outbound order
        for item in oo.items:
            if item.sales_order_item_id and item.allocated_qty > 0:
                soi = await session.get(SalesOrderItem, item.sales_order_item_id)
                if soi:
                    soi.allocated_qty = max(Decimal("0"), soi.allocated_qty - item.allocated_qty)
            item.allocated_qty = Decimal("0")

        if oo.sales_order_id:
            so = await session.get(SalesOrder, oo.sales_order_id)
            if so and so.status == "ALLOCATED":
                so.status = "CONFIRMED"

    oo.status = "CANCELLED"
    oo.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="CANCEL",
        entity_type="outbound_orders",
        entity_id=oo.id,
        old_values={"status": old_status},
        new_values={"status": "CANCELLED"},
    )
    await session.commit()
    return {"id": str(oo.id), "status": oo.status}


# ==============================================================================
# MODULE 13: STOCK TRANSFER (MOD-09, 2-Phase BR-14)
# ==============================================================================


async def create_stock_transfer(session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]) -> dict[str, Any]:
    enforce_warehouse_scope(actor, data["source_warehouse_id"])
    code = f"TRF-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    trf = StockTransfer(
        transfer_code=code,
        source_warehouse_id=data["source_warehouse_id"],
        dest_warehouse_id=data["dest_warehouse_id"],
        transfer_type=data["transfer_type"],
        status="DRAFT",
        reason=data.get("reason"),
        requested_by=actor.id,
    )
    session.add(trf)
    await session.flush()
    item_ids: list[str] = []
    for item in data["items"]:
        ti = StockTransferItem(
            transfer_id=trf.id,
            product_id=item["product_id"],
            batch_id=item["batch_id"],
            from_bin_id=item["from_bin_id"],
            to_bin_id=item["to_bin_id"],
            quantity=item["quantity"],
        )
        session.add(ti)
        await session.flush()
        item_ids.append(str(ti.id))
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="stock_transfers",
        entity_id=trf.id,
        new_values={"transfer_code": code},
    )
    await session.commit()
    return {"id": str(trf.id), "transfer_code": code, "status": trf.status, "item_ids": item_ids}


async def approve_stock_transfer(
    session: AsyncSession, *, actor: CurrentUser, transfer_id: uuid.UUID
) -> dict[str, Any]:
    """Approve stock transfer under strict Global Lock Order: Transfer -> Sorted Dest Bins -> Sorted Stocks."""
    trf = await session.scalar(
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id)
        .options(selectinload(StockTransfer.items))
        .with_for_update(of=StockTransfer)
        .execution_options(populate_existing=True)
    )
    if not trf:
        raise NotFoundException("Không tìm thấy lệnh điều chuyển.")
    enforce_warehouse_scope(actor, trf.source_warehouse_id)
    enforce_warehouse_scope(actor, trf.dest_warehouse_id)
    if trf.status != "DRAFT":
        raise InvalidStateTransitionException(f"Không thể duyệt lệnh ở trạng thái {trf.status}.")
    await enforce_maker_checker(session, actor=actor, maker_id=trf.requested_by)

    # Step 1 (Lock Order): Validate & lock destination bins in deterministic bin_id order BEFORE locking stock
    for item in sorted(trf.items, key=lambda i: str(i.to_bin_id)):
        prod = await session.get(Product, item.product_id)
        assert prod is not None
        to_bn = await validate_bin_putaway(
            session, bin_id=item.to_bin_id, product=prod, batch_id=item.batch_id, quantity=item.quantity
        )
        if to_bn.warehouse_id != trf.dest_warehouse_id:
            raise BadRequestException("Bin đích không thuộc kho đích của lệnh điều chuyển.")

    # Step 2 (Lock Order): Batched canonical lock on source stocks
    locked = await lock_stocks_canonical(session, [(i.from_bin_id, i.batch_id) for i in trf.items])
    for item in trf.items:
        stk = locked.get((item.from_bin_id, item.batch_id))
        if stk is None or stk.warehouse_id != trf.source_warehouse_id or stk.qty_available < item.quantity:
            raise InsufficientStockException("Tồn kho khả dụng tại Bin nguồn không đủ để điều chuyển.")
        stk.qty_reserved += item.quantity

    trf.status = "APPROVED"
    trf.approved_by = actor.id
    trf.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="APPROVE",
        entity_type="stock_transfers",
        entity_id=trf.id,
        old_values={"status": "DRAFT"},
        new_values={"status": "APPROVED"},
    )
    await session.commit()
    return {"id": str(trf.id), "status": trf.status}


async def dispatch_stock_transfer(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    transfer_id: uuid.UUID,
    items_scan: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    trf = await session.scalar(
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id)
        .options(selectinload(StockTransfer.items))
        .with_for_update(of=StockTransfer)
        .execution_options(populate_existing=True)
    )
    if not trf:
        raise NotFoundException("Không tìm thấy lệnh điều chuyển.")
    enforce_warehouse_scope(actor, trf.source_warehouse_id)
    if trf.status != "APPROVED":
        raise InvalidStateTransitionException("Lệnh điều chuyển phải ở trạng thái APPROVED.")

    proof_by_item = {i["transfer_item_id"]: i.get("scan_proof") for i in (items_scan or [])}
    for item in trf.items:
        scan_ok = await enforce_operational_scan_proof(
            session,
            actor=actor,
            warehouse_id=trf.source_warehouse_id,
            operation_type="TRANSFER_OUT",
            reference_type="STOCK_TRANSFER",
            reference_id=trf.id,
            scan_proof=proof_by_item.get(item.id),
            expected_bin_id=item.from_bin_id,
            expected_batch_id=item.batch_id,
        )
        if scan_ok:
            item.verified_by_scan = True

    trf.status = "IN_TRANSIT"
    trf.executed_by = actor.id
    trf.row_version += 1
    for item in trf.items:
        session.add(
            BatchEvent(
                batch_id=item.batch_id,
                event_type="TRANSFER_OUT",
                from_bin_id=item.from_bin_id,
                to_bin_id=item.to_bin_id,
                quantity_delta=-item.quantity,
                reference_type="STOCK_TRANSFER",
                reference_id=trf.id,
                actor_id=actor.id,
                event_metadata={"transfer_code": trf.transfer_code},
            )
        )
    append_audit_log(
        session,
        actor=actor,
        action="DISPATCH",
        entity_type="stock_transfers",
        entity_id=trf.id,
        old_values={"status": "APPROVED"},
        new_values={"status": "IN_TRANSIT"},
    )
    await session.commit()
    return {"id": str(trf.id), "status": trf.status}


async def cancel_stock_transfer(
    session: AsyncSession, *, actor: CurrentUser, transfer_id: uuid.UUID
) -> dict[str, Any]:
    """Cancel a DRAFT or APPROVED transfer and release any reserved source stock."""
    trf = await session.scalar(
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id)
        .options(selectinload(StockTransfer.items))
        .with_for_update(of=StockTransfer)
        .execution_options(populate_existing=True)
    )
    if not trf:
        raise NotFoundException("Không tìm thấy lệnh điều chuyển.")
    enforce_warehouse_scope(actor, trf.source_warehouse_id)
    if trf.status not in ("DRAFT", "APPROVED"):
        raise InvalidStateTransitionException(f"Chỉ hủy được lệnh điều chuyển ở trạng thái DRAFT/APPROVED (hiện tại: {trf.status}).")

    old_status = trf.status
    if trf.status == "APPROVED":
        locked = await lock_stocks_canonical(session, [(i.from_bin_id, i.batch_id) for i in trf.items])
        for item in trf.items:
            stk = locked.get((item.from_bin_id, item.batch_id))
            if stk:
                stk.qty_reserved = max(Decimal("0"), stk.qty_reserved - item.quantity)
                session.add(
                    BatchEvent(
                        batch_id=item.batch_id,
                        event_type="RELEASED",
                        from_bin_id=item.from_bin_id,
                        to_bin_id=item.from_bin_id,
                        quantity_delta=item.quantity,
                        reference_type="STOCK_TRANSFER",
                        reference_id=trf.id,
                        actor_id=actor.id,
                        event_metadata={"transfer_code": trf.transfer_code, "reason": "TRANSFER_CANCELLED"},
                    )
                )

    trf.status = "CANCELLED"
    trf.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="CANCEL",
        entity_type="stock_transfers",
        entity_id=trf.id,
        old_values={"status": old_status},
        new_values={"status": "CANCELLED"},
    )
    await session.commit()
    return {"id": str(trf.id), "transfer_code": trf.transfer_code, "status": trf.status}


async def complete_stock_transfer(
    session: AsyncSession, *, actor: CurrentUser, transfer_id: uuid.UUID, items_payload: list[dict[str, Any]]
) -> dict[str, Any]:
    """BR-14 Phase 2: Global lock order (Transfer -> Dest Bins -> Stocks), move stock, log variance & preserve BR-22."""
    trf = await session.scalar(
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id)
        .options(selectinload(StockTransfer.items))
        .with_for_update(of=StockTransfer)
        .execution_options(populate_existing=True)
    )
    if not trf:
        raise NotFoundException("Không tìm thấy lệnh điều chuyển.")
    enforce_warehouse_scope(actor, trf.dest_warehouse_id)
    if trf.status != "IN_TRANSIT":
        raise InvalidStateTransitionException("Chỉ hoàn tất được lệnh ở trạng thái IN_TRANSIT.")

    items_by_id = {i.id: i for i in trf.items}
    validated_recs: list[tuple[StockTransferItem, Decimal]] = []
    seen_item_ids: set[uuid.UUID] = set()
    for rec in items_payload:
        item_id = rec["transfer_item_id"]
        if item_id in seen_item_ids:
            raise BadRequestException("Dòng điều chuyển bị trùng lặp trong payload hoàn tất.")
        matched_item = items_by_id.get(item_id)
        if matched_item is None:
            raise NotFoundException("Dòng điều chuyển không tồn tại.")
        seen_item_ids.add(item_id)
        rec_qty = Decimal(rec["received_qty"])
        if rec_qty < 0:
            raise BadRequestException("received_qty không được âm.")
        if rec_qty > matched_item.quantity:
            raise BadRequestException("received_qty không được vượt quá quantity xuất điều chuyển.")
        scan_ok = await enforce_operational_scan_proof(
            session,
            actor=actor,
            warehouse_id=trf.dest_warehouse_id,
            operation_type="TRANSFER_IN",
            reference_type="STOCK_TRANSFER",
            reference_id=trf.id,
            scan_proof=rec.get("scan_proof"),
            expected_bin_id=matched_item.to_bin_id,
            expected_batch_id=matched_item.batch_id,
        )
        if scan_ok:
            matched_item.verified_by_scan = True
        validated_recs.append((matched_item, rec_qty))

    if len(seen_item_ids) != len(trf.items):
        raise BadRequestException("Phải xác nhận đầy đủ tất cả các dòng hàng trong lệnh điều chuyển.")

    # Step 1 (Global Lock Order): Validate & lock destination bins sorted by to_bin_id FIRST
    for matched_item, rec_qty in sorted(validated_recs, key=lambda x: str(x[0].to_bin_id)):
        if rec_qty > 0:
            product = await session.get(Product, matched_item.product_id)
            if product is None:
                raise NotFoundException("Không tìm thấy sản phẩm của dòng điều chuyển.")
            await validate_bin_putaway(
                session,
                bin_id=matched_item.to_bin_id,
                product=product,
                batch_id=matched_item.batch_id,
                quantity=rec_qty,
            )

    # Step 2 (Global Lock Order): Batched canonical lock on source & destination stocks SECOND
    pairs: list[tuple[uuid.UUID, uuid.UUID]] = []
    for trf_item in trf.items:
        pairs.append((trf_item.from_bin_id, trf_item.batch_id))
        pairs.append((trf_item.to_bin_id, trf_item.batch_id))
    locked = await lock_stocks_canonical(session, pairs)

    variances = 0
    created_alerts = []
    for matched_item, rec_qty in validated_recs:
        src_stk = locked[(matched_item.from_bin_id, matched_item.batch_id)]
        src_stk.qty_on_hand -= matched_item.quantity
        src_stk.qty_reserved -= matched_item.quantity
        src_stk.last_movement_at = datetime.now(UTC)

        if rec_qty > 0:
            dst_key = (matched_item.to_bin_id, matched_item.batch_id)
            dst_stk = locked.get(dst_key)
            if dst_stk is None:
                dst_stk = InventoryStock(
                    warehouse_id=trf.dest_warehouse_id,
                    bin_id=matched_item.to_bin_id,
                    product_id=matched_item.product_id,
                    batch_id=matched_item.batch_id,
                    qty_on_hand=rec_qty,
                    qty_reserved=Decimal("0"),
                    qty_quarantined=Decimal("0"),
                )
                session.add(dst_stk)
                await session.flush()
                locked[dst_key] = dst_stk
            else:
                dst_stk.qty_on_hand += rec_qty
                dst_stk.last_movement_at = datetime.now(UTC)

        matched_item.received_qty = rec_qty
        session.add(
            BatchEvent(
                batch_id=matched_item.batch_id,
                event_type="TRANSFER_IN",
                from_bin_id=matched_item.from_bin_id,
                to_bin_id=matched_item.to_bin_id,
                quantity_delta=rec_qty,
                reference_type="STOCK_TRANSFER",
                reference_id=trf.id,
                actor_id=actor.id,
                event_metadata={"transfer_code": trf.transfer_code},
            )
        )

        loss = matched_item.quantity - rec_qty
        if loss > 0:
            variances += 1
            # M0 Fix: Record approved LOSS InventoryAdjustment so BR-22 stock conservation stays 100% balanced
            now_utc = datetime.now(UTC)
            session.add(
                InventoryAdjustment(
                    adjustment_code=f"ADJ-TRF-{uuid.uuid4().hex[:6].upper()}",
                    warehouse_id=trf.dest_warehouse_id,
                    bin_id=matched_item.to_bin_id,
                    batch_id=matched_item.batch_id,
                    product_id=matched_item.product_id,
                    adjustment_type="LOSS",
                    system_qty=matched_item.quantity,
                    counted_qty=rec_qty,
                    delta_qty=-loss,
                    reason=f"Hao hụt vận chuyển trên lệnh {trf.transfer_code} (BR-14)",
                    status="APPROVED",
                    requested_by=trf.requested_by,
                    approved_by=actor.id,
                    approved_at=now_utc,
                )
            )
            session.add(
                BatchEvent(
                    batch_id=matched_item.batch_id,
                    event_type="ADJUSTED",
                    from_bin_id=matched_item.from_bin_id,
                    to_bin_id=matched_item.to_bin_id,
                    quantity_delta=-loss,
                    reference_type="STOCK_TRANSFER",
                    reference_id=trf.id,
                    actor_id=actor.id,
                    event_metadata={"variance_loss": str(loss), "reason": "TRANSFER_DISCREPANCY"},
                )
            )
            al, is_new = await upsert_active_alert(
                session,
                alert_code=f"ALT-TRF-{uuid.uuid4().hex[:8].upper()}",
                alert_type="TRANSFER_VARIANCE",
                severity="HIGH",
                warehouse_id=trf.dest_warehouse_id,
                bin_id=matched_item.to_bin_id,
                product_id=matched_item.product_id,
                batch_id=matched_item.batch_id,
                title=f"Hao hụt {loss} đơn vị trên lệnh {trf.transfer_code}",
                message=f"Xuất {matched_item.quantity}, thực nhận {rec_qty}.",
                target_role_code="WAREHOUSE_MANAGER",
            )
            if is_new:
                created_alerts.append(al)

    trf.status = "COMPLETED"
    trf.completed_at = datetime.now(UTC)
    trf.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="COMPLETE",
        entity_type="stock_transfers",
        entity_id=trf.id,
        old_values={"status": "IN_TRANSIT"},
        new_values={"status": "COMPLETED", "variances": variances},
    )
    await session.commit()
    for wh_id in {trf.source_warehouse_id, trf.dest_warehouse_id}:
        await ws_manager.broadcast_warehouse(wh_id, "TRANSFER_COMPLETED", {"transfer_code": trf.transfer_code})
    for al in created_alerts:
        await ws_manager.broadcast_alert(
            {
                "id": str(al.id),
                "alert_code": al.alert_code,
                "severity": al.severity,
                "title": al.title,
                "warehouse_id": str(al.warehouse_id) if al.warehouse_id else None,
            }
        )
    return {"id": str(trf.id), "status": trf.status, "variances": variances}


# ==============================================================================
# M1 COMPLETIONS: INBOUND UPDATE/CANCEL & SALES ORDER LIFECYCLE
# ==============================================================================


async def update_inbound_order(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    order_id: uuid.UUID,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Edit a DRAFT inbound order (expected_date, notes, and optionally replace items)."""
    order = await session.scalar(
        select(InboundOrder)
        .where(InboundOrder.id == order_id)
        .options(selectinload(InboundOrder.items))
        .with_for_update(of=InboundOrder)
        .execution_options(populate_existing=True)
    )
    if not order:
        raise NotFoundException("Không tìm thấy phiếu nhập kho.")
    enforce_warehouse_scope(actor, order.warehouse_id)
    if order.status != "DRAFT":
        raise InvalidStateTransitionException(f"Chỉ chỉnh sửa được phiếu nhập ở trạng thái DRAFT (hiện tại: {order.status}).")

    if data.get("expected_date") is not None:
        order.expected_date = data["expected_date"]
    if "notes" in data:
        order.notes = data["notes"]
    if data.get("items") is not None:
        order.items.clear()
        await session.flush()
        total = Decimal("0.00")
        for it in data["items"]:
            line_total = Decimal(it["expected_qty"]) * Decimal(it["unit_price"])
            total += line_total
            order.items.append(
                InboundOrderItem(
                    inbound_order_id=order.id,
                    product_id=it["product_id"],
                    expected_qty=it["expected_qty"],
                    unit_price=it["unit_price"],
                )
            )
        order.total_amount = total

    order.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="inbound_orders",
        entity_id=order.id,
        new_values={"order_code": order.order_code, "total_amount": str(order.total_amount)},
    )
    await session.commit()
    return {
        "id": str(order.id),
        "order_code": order.order_code,
        "status": order.status,
        "total_amount": str(order.total_amount),
        "row_version": order.row_version,
    }


async def cancel_inbound_order(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    order_id: uuid.UUID,
) -> dict[str, Any]:
    """Cancel a DRAFT or CONFIRMED inbound order prior to any physical receipt."""
    order = await session.scalar(
        select(InboundOrder)
        .where(InboundOrder.id == order_id)
        .options(selectinload(InboundOrder.items))
        .with_for_update(of=InboundOrder)
        .execution_options(populate_existing=True)
    )
    if not order:
        raise NotFoundException("Không tìm thấy phiếu nhập kho.")
    enforce_warehouse_scope(actor, order.warehouse_id)
    if order.status not in ("DRAFT", "CONFIRMED"):
        raise InvalidStateTransitionException(
            f"Chỉ hủy được phiếu nhập ở trạng thái DRAFT hoặc CONFIRMED (hiện tại: {order.status})."
        )
    if any(it.received_qty > 0 for it in order.items):
        raise ConflictException("Không thể hủy phiếu nhập đã tiếp nhận hàng.", code="INBOUND_ALREADY_RECEIVED")

    old_status = order.status
    order.status = "CANCELLED"
    order.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="CANCEL",
        entity_type="inbound_orders",
        entity_id=order.id,
        old_values={"status": old_status},
        new_values={"status": "CANCELLED"},
    )
    await session.commit()
    return {"id": str(order.id), "order_code": order.order_code, "status": order.status}


async def confirm_sales_order(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    order_id: uuid.UUID,
) -> dict[str, Any]:
    """Confirm a DRAFT SalesOrder (DRAFT -> CONFIRMED)."""
    so = await session.scalar(
        select(SalesOrder)
        .where(SalesOrder.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not so:
        raise NotFoundException("Không tìm thấy đơn bán hàng.")
    if so.warehouse_id is not None:
        enforce_warehouse_scope(actor, so.warehouse_id)
    if so.status != "DRAFT":
        raise InvalidStateTransitionException(f"Chỉ xác nhận được đơn hàng ở trạng thái DRAFT (hiện tại: {so.status}).")
    so.status = "CONFIRMED"
    so.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="CONFIRM",
        entity_type="sales_orders",
        entity_id=so.id,
        old_values={"status": "DRAFT"},
        new_values={"status": "CONFIRMED"},
    )
    await session.commit()
    return {"id": str(so.id), "order_code": so.order_code, "status": so.status}


async def cancel_sales_order(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    order_id: uuid.UUID,
) -> dict[str, Any]:
    """Cancel an unshipped SalesOrder if it has no active/dispatched outbound orders."""
    so = await session.scalar(
        select(SalesOrder)
        .where(SalesOrder.id == order_id)
        .options(selectinload(SalesOrder.outbound_orders))
        .with_for_update(of=SalesOrder)
        .execution_options(populate_existing=True)
    )
    if not so:
        raise NotFoundException("Không tìm thấy đơn bán hàng.")
    if so.warehouse_id is not None:
        enforce_warehouse_scope(actor, so.warehouse_id)
    if so.status in ("SHIPPED", "COMPLETED", "CANCELLED"):
        raise InvalidStateTransitionException(f"Không thể hủy đơn hàng ở trạng thái {so.status}.")
    active_outbounds = [oo for oo in so.outbound_orders if oo.status != "CANCELLED"]
    if active_outbounds:
        raise ConflictException(
            "Vui lòng hủy các phiếu xuất kho liên kết trước khi hủy đơn bán hàng.",
            code="SALES_ORDER_HAS_ACTIVE_OUTBOUND",
        )
    old_status = so.status
    so.status = "CANCELLED"
    so.row_version += 1
    append_audit_log(
        session,
        actor=actor,
        action="CANCEL",
        entity_type="sales_orders",
        entity_id=so.id,
        old_values={"status": old_status},
        new_values={"status": "CANCELLED"},
    )
    await session.commit()
    return {"id": str(so.id), "order_code": so.order_code, "status": so.status}


async def create_outbound_from_sales_order(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    order_id: uuid.UUID,
    picking_strategy: str = "FEFO",
    notes: str | None = None,
) -> dict[str, Any]:
    """1-click spawn a linked DRAFT OutboundOrder for remaining unallocated SalesOrder quantities."""
    so = await session.scalar(
        select(SalesOrder)
        .where(SalesOrder.id == order_id)
        .options(selectinload(SalesOrder.items))
        .with_for_update(of=SalesOrder)
        .execution_options(populate_existing=True)
    )
    if not so:
        raise NotFoundException("Không tìm thấy đơn bán hàng.")
    if so.warehouse_id is not None:
        enforce_warehouse_scope(actor, so.warehouse_id)
    if so.status not in ("CONFIRMED", "ALLOCATED"):
        raise InvalidStateTransitionException(
            f"Đơn bán hàng cần ở trạng thái CONFIRMED để tạo phiếu xuất (hiện tại: {so.status})."
        )

    pending_items: list[dict[str, Any]] = []
    for soi in so.items:
        remaining = soi.ordered_qty - soi.allocated_qty
        if remaining > 0:
            pending_items.append(
                {
                    "product_id": soi.product_id,
                    "requested_qty": remaining,
                    "unit_price": soi.unit_price,
                    "sales_order_item_id": soi.id,
                }
            )
    if not pending_items:
        raise ConflictException("Tất cả dòng hàng của đơn bán đã được phân bổ xuất kho.", code="SO_FULLY_ALLOCATED")

    return await create_outbound_order(
        session,
        actor=actor,
        data={
            "warehouse_id": so.warehouse_id,
            "sales_order_id": so.id,
            "picking_strategy": picking_strategy,
            "notes": notes or f"Xuất kho từ đơn hàng {so.order_code} ({so.customer_name})",
            "items": pending_items,
        },
    )
