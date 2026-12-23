"""Pydantic v2 schemas for Inbound, QC, Sales Order, Outbound (FEFO/FIFO) & Stock Transfer."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


# ---- Reusable Floor Scan Proof (M1 ENH-B.2) ----
class ScanProofPayload(BaseModel):
    scanned_bin_code: str | None = Field(default=None, max_length=160)
    scanned_batch_or_barcode: str | None = Field(default=None, max_length=160)
    device_type: Literal["WEB_WEDGE", "MOBILE_CAMERA", "API"] = "WEB_WEDGE"
    override_reason: str | None = Field(default=None, max_length=300)


# ---- Inbound (MOD-07) ----
class InboundItemCreate(BaseModel):
    product_id: uuid.UUID
    expected_qty: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(default=Decimal("0.00"), ge=0)


class InboundOrderCreateRequest(BaseModel):
    warehouse_id: uuid.UUID
    supplier_id: uuid.UUID
    expected_date: date
    notes: str | None = None
    items: list[InboundItemCreate] = Field(..., min_length=1)


class InboundOrderUpdateRequest(BaseModel):
    expected_date: date | None = None
    notes: str | None = None
    items: list[InboundItemCreate] | None = Field(default=None, min_length=1)


class InboundReceiveItem(BaseModel):
    inbound_item_id: uuid.UUID
    received_qty: Decimal = Field(..., gt=0)
    batch_code: str = Field(..., min_length=3, max_length=64)
    supplier_lot_code: str | None = None
    manufactured_date: date | None = None
    expiry_date: date | None = None
    staging_bin_id: uuid.UUID
    scan_proof: ScanProofPayload | None = None


class InboundReceiveRequest(BaseModel):
    items: list[InboundReceiveItem] = Field(..., min_length=1)


class PutawayAllocation(BaseModel):
    inbound_item_id: uuid.UUID
    from_bin_id: uuid.UUID
    to_bin_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)
    scan_proof: ScanProofPayload | None = None


class InboundPutawayRequest(BaseModel):
    allocations: list[PutawayAllocation] = Field(..., min_length=1)


# ---- Quality Control (MOD-10) ----
class QcInspectRequest(BaseModel):
    batch_id: uuid.UUID
    warehouse_id: uuid.UUID
    bin_id: uuid.UUID | None = None
    reference_type: Literal["INBOUND", "TRANSFER", "PERIODIC", "COMPLAINT"] = "INBOUND"
    reference_id: uuid.UUID | None = None
    inspected_qty: Decimal = Field(..., gt=0)
    passed_qty: Decimal = Field(..., ge=0)
    failed_qty: Decimal = Field(..., ge=0)
    result: Literal["PASS", "FAIL", "CONDITIONAL_PASS"]
    checklist_json: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = None


class QcOverrideRequest(BaseModel):
    new_result: Literal["PASS", "FAIL", "CONDITIONAL_PASS"]
    passed_qty: Decimal = Field(..., ge=0)
    failed_qty: Decimal = Field(..., ge=0)
    override_reason: str = Field(..., min_length=10)


# ---- Sales Orders (MOD-12) ----
class SalesOrderItemCreate(BaseModel):
    product_id: uuid.UUID
    ordered_qty: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(default=Decimal("0.00"), ge=0)


class SalesOrderCreateRequest(BaseModel):
    warehouse_id: uuid.UUID
    customer_name: str = Field(..., min_length=2, max_length=200)
    customer_code: str = Field(..., min_length=2, max_length=40)
    customer_phone: str | None = None
    shipping_address: str = Field(..., min_length=3)
    priority: Literal["LOW", "NORMAL", "HIGH", "URGENT"] = "NORMAL"
    due_date: date
    items: list[SalesOrderItemCreate] = Field(..., min_length=1)


# ---- Outbound (MOD-08) ----
class OutboundItemCreate(BaseModel):
    product_id: uuid.UUID
    requested_qty: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(default=Decimal("0.00"), ge=0)
    sales_order_item_id: uuid.UUID | None = None


class OutboundOrderCreateRequest(BaseModel):
    warehouse_id: uuid.UUID
    sales_order_id: uuid.UUID | None = None
    picking_strategy: Literal["FEFO", "FIFO"] | None = None
    notes: str | None = None
    items: list[OutboundItemCreate] = Field(..., min_length=1)


class PickCompleteRequest(BaseModel):
    qty_picked: Decimal = Field(..., ge=0)
    short_pick_reason: str | None = None
    scan_proof: ScanProofPayload | None = None


class CreateOutboundFromSORequest(BaseModel):
    picking_strategy: Literal["FEFO", "FIFO"] = "FEFO"
    notes: str | None = None


# ---- Stock Transfers (MOD-09) ----
class TransferItemCreate(BaseModel):
    product_id: uuid.UUID
    batch_id: uuid.UUID
    from_bin_id: uuid.UUID
    to_bin_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)


class StockTransferCreateRequest(BaseModel):
    source_warehouse_id: uuid.UUID
    dest_warehouse_id: uuid.UUID
    transfer_type: Literal["INTRA_WAREHOUSE", "INTER_WAREHOUSE", "REBALANCE"] = "INTRA_WAREHOUSE"
    reason: str | None = None
    items: list[TransferItemCreate] = Field(..., min_length=1)


class TransferDispatchScanItem(BaseModel):
    transfer_item_id: uuid.UUID
    scan_proof: ScanProofPayload | None = None


class StockTransferDispatchRequest(BaseModel):
    items: list[TransferDispatchScanItem] = Field(default_factory=list)


class TransferCompleteItem(BaseModel):
    transfer_item_id: uuid.UUID
    received_qty: Decimal = Field(..., ge=0)
    scan_proof: ScanProofPayload | None = None


class StockTransferCompleteRequest(BaseModel):
    items: list[TransferCompleteItem] = Field(..., min_length=1)
