"""Group B: Master Data & 4-Level Warehouse 3D Topology ORM models (8 tables).

Tables:
7. suppliers
8. product_categories
9. products
10. warehouses
11. warehouse_zones
12. warehouse_racks
13. warehouse_levels
14. warehouse_bins
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class Supplier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Supplier master data (MOD-11) with soft deactivation protection (BR-24)."""

    __tablename__ = "suppliers"
    __table_args__ = (
        CheckConstraint("rating >= 0 AND rating <= 5", name="rating_range"),
        Index("ix_suppliers_active", "is_active", "name"),
        Index(
            "ix_suppliers_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
    )

    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    tax_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    rating: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("5.00"), server_default=text("5.00")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))

    # Relationships
    default_products: Mapped[list[Product]] = relationship("Product", back_populates="default_supplier")


class ProductCategory(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Self-referencing product category tree with QC, expiry, and storage policies."""

    __tablename__ = "product_categories"
    __table_args__ = (
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="no_self_parent"),
        CheckConstraint(
            "storage_requirement IN ('AMBIENT','COLD','FROZEN','HAZMAT','QUARANTINE')",
            name="storage_requirement_enum",
        ),
        Index("ix_product_categories_parent", "parent_id"),
    )

    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("product_categories.id", ondelete="RESTRICT"),
        nullable=True,
    )
    requires_qc: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    requires_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    storage_requirement: Mapped[str] = mapped_column(
        String(40), nullable=False, default="AMBIENT", server_default=text("'AMBIENT'")
    )

    # Relationships
    parent: Mapped[ProductCategory | None] = relationship(
        "ProductCategory",
        remote_side="ProductCategory.id",
        back_populates="children",
    )
    children: Mapped[list[ProductCategory]] = relationship(
        "ProductCategory",
        back_populates="parent",
    )
    products: Mapped[list[Product]] = relationship("Product", back_populates="category")


class Product(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Product SKU catalog (MOD-02) with physical dimensions, storage, and forecasting params."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("unit_weight_kg > 0", name="unit_weight_positive"),
        CheckConstraint("unit_volume_m3 > 0", name="unit_volume_positive"),
        CheckConstraint(
            "storage_type IN ('AMBIENT','COLD','FROZEN','HAZMAT','QUARANTINE')",
            name="storage_type_enum",
        ),
        CheckConstraint("lead_time_days >= 0", name="lead_time_non_negative"),
        CheckConstraint("safety_stock >= 0", name="safety_stock_non_negative"),
        CheckConstraint("min_stock_level >= 0", name="min_stock_non_negative"),
        CheckConstraint("reorder_point >= 0", name="reorder_point_non_negative"),
        CheckConstraint("abc_class IN ('A','B','C')", name="abc_class_enum"),
        CheckConstraint("xyz_class IN ('X','Y','Z')", name="xyz_class_enum"),
        CheckConstraint("standard_cost >= 0", name="standard_cost_non_negative"),
        CheckConstraint("shelf_life_days IS NULL OR shelf_life_days > 0", name="shelf_life_positive"),
        CheckConstraint("min_outbound_shelf_life_days >= 0", name="min_outbound_shelf_life_non_negative"),
        CheckConstraint("slow_moving_days > 0", name="slow_moving_days_positive"),
        CheckConstraint("dead_stock_days >= slow_moving_days", name="dead_stock_ge_slow_moving"),
        CheckConstraint("tracking_strategy IN ('FEFO','FIFO')", name="tracking_strategy_enum"),
        Index("ix_products_category", "category_id"),
        Index("ix_products_default_supplier", "default_supplier_id"),
        Index(
            "ix_products_storage_abc",
            "storage_type",
            "abc_class",
            postgresql_where=text("is_active = TRUE"),
        ),
        Index(
            "ix_products_active_sku",
            "sku",
            postgresql_where=text("is_active = TRUE"),
        ),
        Index(
            "ix_products_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        Index(
            "ix_products_sku_trgm",
            "sku",
            postgresql_using="gin",
            postgresql_ops={"sku": "gin_trgm_ops"},
        ),
    )

    sku: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("product_categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    default_supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
    )
    uom: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_weight_kg: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    unit_volume_m3: Mapped[Decimal] = mapped_column(Numeric(10, 5), nullable=False)
    storage_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="AMBIENT", server_default=text("'AMBIENT'")
    )
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7, server_default=text("7"))
    safety_stock: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    min_stock_level: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    reorder_point: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    abc_class: Mapped[str] = mapped_column(String(1), nullable=False, default="B", server_default=text("'B'"))
    xyz_class: Mapped[str] = mapped_column(String(1), nullable=False, default="Y", server_default=text("'Y'"))
    standard_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    shelf_life_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_outbound_shelf_life_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    slow_moving_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90, server_default=text("90"))
    dead_stock_days: Mapped[int] = mapped_column(Integer, nullable=False, default=180, server_default=text("180"))
    abc_override_locked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )
    abc_xyz_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tracking_strategy: Mapped[str] = mapped_column(
        String(16), nullable=False, default="FEFO", server_default=text("'FEFO'")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))

    # Relationships
    category: Mapped[ProductCategory] = relationship("ProductCategory", back_populates="products")
    default_supplier: Mapped[Supplier | None] = relationship("Supplier", back_populates="default_products")


class Warehouse(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Warehouse master entity with 3D floor/ceiling dimensions and dock coordinates."""

    __tablename__ = "warehouses"
    __table_args__ = (
        CheckConstraint("total_area_m2 > 0", name="total_area_positive"),
        CheckConstraint("floor_width_m > 0", name="floor_width_positive"),
        CheckConstraint("floor_depth_m > 0", name="floor_depth_positive"),
        CheckConstraint("ceiling_height_m > 0", name="ceiling_height_positive"),
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_area_m2: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    floor_width_m: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    floor_depth_m: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    ceiling_height_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    inbound_dock_x: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    inbound_dock_z: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    outbound_dock_x: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    outbound_dock_z: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    scene_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default=text("0"))

    # Relationships
    zones: Mapped[list[WarehouseZone]] = relationship("WarehouseZone", back_populates="warehouse")
    bins: Mapped[list[WarehouseBin]] = relationship("WarehouseBin", back_populates="warehouse")


class WarehouseZone(UUIDPrimaryKeyMixin, Base):
    """Level 1 of 4-tier warehouse hierarchy: functional zone with 3D floor bounds."""

    __tablename__ = "warehouse_zones"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "code", name="uq_warehouse_zones_wh_code"),
        CheckConstraint(
            "zone_type IN ('AMBIENT','COLD','FROZEN','HAZMAT','QUARANTINE','STAGING')",
            name="zone_type_enum",
        ),
        CheckConstraint(
            "temp_max_c IS NULL OR temp_min_c IS NULL OR temp_max_c >= temp_min_c",
            name="temp_range_valid",
        ),
        CheckConstraint("width_m > 0", name="width_positive"),
        CheckConstraint("depth_m > 0", name="depth_positive"),
        CheckConstraint("color_hex ~ '^#[0-9A-Fa-f]{6}$'", name="color_hex_format"),
        Index("ix_warehouse_zones_wh_type", "warehouse_id", "zone_type"),
    )

    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    zone_type: Mapped[str] = mapped_column(String(32), nullable=False)
    temp_min_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    temp_max_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    pos_x: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    pos_z: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    width_m: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    depth_m: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    color_hex: Mapped[str] = mapped_column(
        String(7), nullable=False, default="#3B82F6", server_default=text("'#3B82F6'")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))

    # Relationships
    warehouse: Mapped[Warehouse] = relationship("Warehouse", back_populates="zones")
    racks: Mapped[list[WarehouseRack]] = relationship("WarehouseRack", back_populates="zone")


class WarehouseRack(UUIDPrimaryKeyMixin, Base):
    """Level 2 of 4-tier warehouse hierarchy: storage rack with 3D pose & load limit."""

    __tablename__ = "warehouse_racks"
    __table_args__ = (
        UniqueConstraint("zone_id", "code", name="uq_warehouse_racks_zone_code"),
        CheckConstraint("rotation_y_deg >= 0 AND rotation_y_deg < 360", name="rotation_range"),
        CheckConstraint("width_m > 0", name="width_positive"),
        CheckConstraint("depth_m > 0", name="depth_positive"),
        CheckConstraint("height_m > 0", name="height_positive"),
        CheckConstraint("max_load_kg > 0", name="max_load_positive"),
        Index("ix_warehouse_racks_aisle", "aisle_code"),
    )

    zone_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_zones.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    aisle_code: Mapped[str] = mapped_column(String(16), nullable=False)
    pos_x: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    pos_y: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    pos_z: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    rotation_y_deg: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    width_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    depth_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    height_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    max_load_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))

    # Relationships
    zone: Mapped[WarehouseZone] = relationship("WarehouseZone", back_populates="racks")
    levels: Mapped[list[WarehouseLevel]] = relationship("WarehouseLevel", back_populates="rack")


class WarehouseLevel(UUIDPrimaryKeyMixin, Base):
    """Level 3 of 4-tier warehouse hierarchy: shelf level within a rack."""

    __tablename__ = "warehouse_levels"
    __table_args__ = (
        UniqueConstraint("rack_id", "level_number", name="uq_warehouse_levels_rack_num"),
        CheckConstraint("level_number >= 1", name="level_number_positive"),
        CheckConstraint("elevation_y_m >= 0", name="elevation_non_negative"),
        CheckConstraint("level_height_m > 0", name="level_height_positive"),
        CheckConstraint("max_load_kg > 0", name="max_load_positive"),
    )

    rack_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_racks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    level_number: Mapped[int] = mapped_column(Integer, nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    elevation_y_m: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    level_height_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    max_load_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    is_ergonomic_zone: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )

    # Relationships
    rack: Mapped[WarehouseRack] = relationship("WarehouseRack", back_populates="levels")
    bins: Mapped[list[WarehouseBin]] = relationship("WarehouseBin", back_populates="level")


class WarehouseBin(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Level 4 of 4-tier warehouse hierarchy: individual 3D storage bin/slot."""

    __tablename__ = "warehouse_bins"
    __table_args__ = (
        CheckConstraint(
            "bin_type IN ('STANDARD','PALLET','COLD','QUARANTINE','PICK_FACE','STAGING')",
            name="bin_type_enum",
        ),
        CheckConstraint(
            "status IN ('ACTIVE','FULL','RESERVED','BLOCKED','MAINTENANCE')",
            name="status_enum",
        ),
        CheckConstraint("width_m > 0", name="width_positive"),
        CheckConstraint("height_m > 0", name="height_positive"),
        CheckConstraint("depth_m > 0", name="depth_positive"),
        CheckConstraint("max_weight_kg > 0", name="max_weight_positive"),
        CheckConstraint("max_volume_m3 > 0", name="max_volume_positive"),
        Index("ix_warehouse_bins_wh_status", "warehouse_id", "status", "bin_type"),
        Index("ix_warehouse_bins_level", "level_id"),
    )

    level_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_levels.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Controlled Denormalization (DATABASE_DESIGN.md Section 1.2) — enforced via DB trigger
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(48), nullable=False, unique=True)
    location_qr_token: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        unique=True,
        default=lambda: f"QR-BIN-{uuid.uuid4().hex[:16].upper()}",
    )
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    bin_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="STANDARD", server_default=text("'STANDARD'")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE", server_default=text("'ACTIVE'"))
    pos_x: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    pos_y: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    pos_z: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    width_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    height_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    depth_m: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    max_weight_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    max_volume_m3: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    allow_mixed_batches: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("TRUE")
    )

    # Relationships
    level: Mapped[WarehouseLevel] = relationship("WarehouseLevel", back_populates="bins")
    warehouse: Mapped[Warehouse] = relationship("Warehouse", back_populates="bins")
