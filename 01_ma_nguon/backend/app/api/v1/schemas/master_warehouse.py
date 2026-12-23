"""Pydantic v2 schemas for Categories, Products, Suppliers, Warehouses & 3D Topology."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

StorageType = Literal["AMBIENT", "COLD", "FROZEN", "HAZMAT", "QUARANTINE"]
ZoneType = Literal["AMBIENT", "COLD", "FROZEN", "HAZMAT", "QUARANTINE", "STAGING"]
BinType = Literal["STANDARD", "PALLET", "COLD", "QUARANTINE", "PICK_FACE", "STAGING"]
BinStatus = Literal["ACTIVE", "FULL", "RESERVED", "BLOCKED", "MAINTENANCE"]


class CategoryCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=150)
    parent_id: uuid.UUID | None = None
    requires_qc: bool = False
    requires_expiry: bool = True
    storage_requirement: StorageType = "AMBIENT"


class CategoryUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    parent_id: uuid.UUID | None = None
    requires_qc: bool | None = None
    requires_expiry: bool | None = None
    storage_requirement: StorageType | None = None


class ProductCreateRequest(BaseModel):
    sku: str = Field(..., min_length=2, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    category_id: uuid.UUID
    default_supplier_id: uuid.UUID | None = None
    uom: str = Field(..., min_length=1, max_length=32)
    unit_weight_kg: Decimal = Field(..., gt=0)
    unit_volume_m3: Decimal = Field(..., gt=0)
    storage_type: StorageType = "AMBIENT"
    lead_time_days: int = Field(default=7, ge=0)
    safety_stock: Decimal = Field(default=Decimal("0"), ge=0)
    min_stock_level: Decimal = Field(default=Decimal("0"), ge=0)
    reorder_point: Decimal = Field(default=Decimal("0"), ge=0)
    abc_class: Literal["A", "B", "C"] = "B"
    tracking_strategy: Literal["FEFO", "FIFO"] = "FEFO"


class ProductUpdateRequest(BaseModel):
    barcode: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, min_length=2, max_length=200)
    category_id: uuid.UUID | None = None
    default_supplier_id: uuid.UUID | None = None
    uom: str | None = Field(default=None, min_length=1, max_length=32)
    unit_weight_kg: Decimal | None = Field(default=None, gt=0)
    unit_volume_m3: Decimal | None = Field(default=None, gt=0)
    storage_type: StorageType | None = None
    lead_time_days: int | None = Field(default=None, ge=0)
    safety_stock: Decimal | None = Field(default=None, ge=0)
    min_stock_level: Decimal | None = Field(default=None, ge=0)
    reorder_point: Decimal | None = Field(default=None, ge=0)
    abc_class: Literal["A", "B", "C"] | None = None
    tracking_strategy: Literal["FEFO", "FIFO"] | None = None
    is_active: bool | None = None


class SupplierCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=200)
    tax_code: str | None = Field(default=None, max_length=40)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = None
    rating: Decimal = Field(default=Decimal("5.00"), ge=0, le=5)


class SupplierUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    tax_code: str | None = Field(default=None, max_length=40)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = None
    rating: Decimal | None = Field(default=None, ge=0, le=5)
    is_active: bool | None = None


class WarehouseCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=150)
    address: str | None = None
    total_area_m2: Decimal = Field(..., gt=0)
    floor_width_m: Decimal = Field(..., gt=0)
    floor_depth_m: Decimal = Field(..., gt=0)
    ceiling_height_m: Decimal = Field(..., gt=0)
    inbound_dock_x: Decimal = Decimal("0")
    inbound_dock_z: Decimal = Decimal("0")
    outbound_dock_x: Decimal = Decimal("0")
    outbound_dock_z: Decimal = Decimal("0")


class WarehouseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    address: str | None = None
    total_area_m2: Decimal | None = Field(default=None, gt=0)
    is_active: bool | None = None


class ZoneCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    zone_type: ZoneType
    temp_min_c: Decimal | None = None
    temp_max_c: Decimal | None = None
    pos_x: Decimal = Decimal("0")
    pos_z: Decimal = Decimal("0")
    width_m: Decimal = Field(..., gt=0)
    depth_m: Decimal = Field(..., gt=0)
    color_hex: str = Field(default="#3B82F6", pattern=r"^#[0-9A-Fa-f]{6}$")


class RackCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    aisle_code: str = Field(..., min_length=1, max_length=16)
    pos_x: Decimal = Decimal("0")
    pos_y: Decimal = Decimal("0")
    pos_z: Decimal = Decimal("0")
    rotation_y_deg: Decimal = Field(default=Decimal("0"), ge=0, lt=360)
    width_m: Decimal = Field(..., gt=0)
    depth_m: Decimal = Field(..., gt=0)
    height_m: Decimal = Field(..., gt=0)
    max_load_kg: Decimal = Field(..., gt=0)


class LevelCreateRequest(BaseModel):
    level_number: int = Field(..., ge=1)
    code: str = Field(..., min_length=1, max_length=32)
    elevation_y_m: Decimal = Field(default=Decimal("0"), ge=0)
    level_height_m: Decimal = Field(..., gt=0)
    max_load_kg: Decimal = Field(..., gt=0)
    is_ergonomic_zone: bool = False


class BinCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=48)
    bin_type: BinType = "STANDARD"
    status: BinStatus = "ACTIVE"
    pos_x: Decimal = Decimal("0")
    pos_y: Decimal = Decimal("0")
    pos_z: Decimal = Decimal("0")
    width_m: Decimal = Field(..., gt=0)
    height_m: Decimal = Field(..., gt=0)
    depth_m: Decimal = Field(..., gt=0)
    max_weight_kg: Decimal = Field(..., gt=0)
    max_volume_m3: Decimal = Field(..., gt=0)
    allow_mixed_batches: bool = True


class BinUpdateRequest(BaseModel):
    status: BinStatus | None = None
    bin_type: BinType | None = None
    max_weight_kg: Decimal | None = Field(default=None, gt=0)
    max_volume_m3: Decimal | None = Field(default=None, gt=0)
    allow_mixed_batches: bool | None = None


class RackLayoutItem(BaseModel):
    rack_id: uuid.UUID
    pos_x: Decimal
    pos_y: Decimal = Decimal("0")
    pos_z: Decimal
    rotation_y_deg: Decimal = Field(default=Decimal("0"), ge=0, lt=360)


class LayoutUpdateRequest(BaseModel):
    racks: list[RackLayoutItem] = Field(..., min_length=1)
