"""Group D: Warehouse Operations, Orders & Quality Control ORM models (10 tables).

Tables:
21. inbound_orders
22. inbound_order_items
23. sales_orders
24. sales_order_items
25. outbound_orders
26. outbound_order_items
27. pick_tasks
28. stock_transfers
29. stock_transfer_items
30. quality_inspections
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class InboundOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Inbound receipt master voucher (MOD-07)."""

    __tablename__ = "inbound_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','CONFIRMED','RECEIVING','QC_PENDING','PUTAWAY','COMPLETED','CANCELLED')",
            name="status_enum",
        ),
        CheckConstraint("total_amount >= 0", name="total_amount_non_negative"),
        Index("ix_inbound_orders_wh_status", "warehouse_id", "status", text("expected_date DESC")),
        Index("ix_inbound_orders_status_created", "status", text("created_at DESC")),
        Index("ix_inbound_orders_supplier", "supplier_id"),
        Index("ix_inbound_orders_created_by", "created_by"),
        Index("ix_inbound_orders_approved_by", "approved_by"),
        Index(
            "ix_inbound_orders_po",
            "purchase_order_id",
            postgresql_where=text("purchase_order_id IS NOT NULL"),
        ),
    )

    order_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("purchase_orders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    asn_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    carrier_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    vehicle_plate: Mapped[str | None] = mapped_column(String(32), nullable=True)
    bol_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'"))
    expected_date: Mapped[date] = mapped_column(Date, nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    # Relationships
    warehouse = relationship("Warehouse")
    supplier = relationship("Supplier")
    purchase_order = relationship("PurchaseOrder")
    creator = relationship("User", foreign_keys=[created_by])
    approver = relationship("User", foreign_keys=[approved_by])
    items: Mapped[list[InboundOrderItem]] = relationship(
        "InboundOrderItem",
        back_populates="inbound_order",
        cascade="all, delete-orphan",
    )


class InboundOrderItem(UUIDPrimaryKeyMixin, Base):
    """Inbound receipt line item (Detail) tracking expected, received, accepted, rejected qty."""

    __tablename__ = "inbound_order_items"
    __table_args__ = (
        CheckConstraint("expected_qty > 0", name="expected_qty_positive"),
        CheckConstraint("received_qty >= 0", name="received_qty_non_negative"),
        CheckConstraint("accepted_qty >= 0", name="accepted_qty_non_negative"),
        CheckConstraint("rejected_qty >= 0", name="rejected_qty_non_negative"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("accepted_qty + rejected_qty <= received_qty", name="qty_split_valid"),
        Index("ix_inbound_items_order", "inbound_order_id"),
        Index("ix_inbound_items_product", "product_id"),
        Index("ix_inbound_items_batch", "batch_id"),
        Index("ix_inbound_items_target_bin", "target_bin_id"),
        Index(
            "ix_inbound_items_po_item",
            "purchase_order_item_id",
            postgresql_where=text("purchase_order_item_id IS NOT NULL"),
        ),
    )

    inbound_order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("inbound_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    purchase_order_item_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("purchase_order_items.id", ondelete="RESTRICT"),
        nullable=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    expected_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    received_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    accepted_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    rejected_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    target_bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_by_scan: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )

    # Relationships
    inbound_order: Mapped[InboundOrder] = relationship("InboundOrder", back_populates="items")
    product = relationship("Product")
    batch = relationship("Batch")
    target_bin = relationship("WarehouseBin")


class SalesOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer sales order (MOD-12) synchronized with outbound fulfillment (BR-13)."""

    __tablename__ = "sales_orders"
    __table_args__ = (
        CheckConstraint("priority IN ('LOW','NORMAL','HIGH','URGENT')", name="priority_enum"),
        CheckConstraint(
            "status IN ('DRAFT','CONFIRMED','ALLOCATED','PICKING','SHIPPED','DELIVERED','CANCELLED')",
            name="status_enum",
        ),
        CheckConstraint("total_amount >= 0", name="total_amount_non_negative"),
        Index("ix_sales_orders_wh_status", "warehouse_id", "status", text("due_date ASC")),
        Index("ix_sales_orders_status_created", "status", text("created_at DESC")),
        Index("ix_sales_orders_created_by", "created_by"),
    )

    order_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    customer_code: Mapped[str] = mapped_column(String(40), nullable=False)
    customer_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    shipping_address: Mapped[str] = mapped_column(Text, nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="NORMAL", server_default=text("'NORMAL'"))
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'"))
    order_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    # Relationships
    warehouse = relationship("Warehouse")
    creator = relationship("User", foreign_keys=[created_by])
    items: Mapped[list[SalesOrderItem]] = relationship(
        "SalesOrderItem",
        back_populates="sales_order",
        cascade="all, delete-orphan",
    )
    outbound_orders: Mapped[list[OutboundOrder]] = relationship("OutboundOrder", back_populates="sales_order")


class SalesOrderItem(UUIDPrimaryKeyMixin, Base):
    """Sales order line item tracking ordered, allocated, and shipped quantities."""

    __tablename__ = "sales_order_items"
    __table_args__ = (
        CheckConstraint("ordered_qty > 0", name="ordered_qty_positive"),
        CheckConstraint("allocated_qty >= 0", name="allocated_qty_non_negative"),
        CheckConstraint("shipped_qty >= 0", name="shipped_qty_non_negative"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        Index("ix_sales_order_items_order", "sales_order_id"),
        Index("ix_sales_order_items_product", "product_id"),
    )

    sales_order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sales_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    allocated_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    shipped_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )

    # Relationships
    sales_order: Mapped[SalesOrder] = relationship("SalesOrder", back_populates="items")
    product = relationship("Product")


class OutboundOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Outbound dispatch voucher (MOD-08) enforcing FEFO/FIFO and Maker-Checker."""

    __tablename__ = "outbound_orders"
    __table_args__ = (
        CheckConstraint("picking_strategy IN ('FEFO','FIFO')", name="picking_strategy_enum"),
        CheckConstraint(
            "status IN ('DRAFT','APPROVED','ALLOCATED','PICKING','PACKED','DISPATCHED','CANCELLED')",
            name="status_enum",
        ),
        Index("ix_outbound_orders_wh_status", "warehouse_id", "status", text("created_at DESC")),
        Index("ix_outbound_orders_status_created", "status", text("created_at DESC")),
        Index("ix_outbound_orders_dispatched", "status", text("dispatched_at DESC")),
        Index(
            "ix_outbound_orders_wh_dispatched",
            "warehouse_id",
            text("dispatched_at DESC"),
            postgresql_where=text("status = 'DISPATCHED'"),
        ),
        Index("ix_outbound_orders_so", "sales_order_id"),
        Index("ix_outbound_orders_requested_by", "requested_by"),
        Index("ix_outbound_orders_approved_by", "approved_by"),
    )

    order_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sales_order_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sales_orders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    picking_strategy: Mapped[str] = mapped_column(
        String(16), nullable=False, default="FEFO", server_default=text("'FEFO'")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'"))
    requested_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    # Relationships
    warehouse = relationship("Warehouse")
    sales_order: Mapped[SalesOrder | None] = relationship("SalesOrder", back_populates="outbound_orders")
    requester = relationship("User", foreign_keys=[requested_by])
    approver = relationship("User", foreign_keys=[approved_by])
    items: Mapped[list[OutboundOrderItem]] = relationship(
        "OutboundOrderItem",
        back_populates="outbound_order",
        cascade="all, delete-orphan",
    )
    pick_tasks: Mapped[list[PickTask]] = relationship(
        "PickTask",
        back_populates="outbound_order",
        cascade="all, delete-orphan",
    )


class OutboundOrderItem(UUIDPrimaryKeyMixin, Base):
    """Outbound order line item."""

    __tablename__ = "outbound_order_items"
    __table_args__ = (
        CheckConstraint("requested_qty > 0", name="requested_qty_positive"),
        CheckConstraint("allocated_qty >= 0", name="allocated_qty_non_negative"),
        CheckConstraint("picked_qty >= 0", name="picked_qty_non_negative"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        Index("ix_outbound_items_order", "outbound_order_id"),
        Index("ix_outbound_items_so_item", "sales_order_item_id"),
        Index("ix_outbound_items_product", "product_id"),
        Index("ix_outbound_items_batch", "batch_id"),
    )

    outbound_order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("outbound_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    sales_order_item_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sales_order_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    requested_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    allocated_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    picked_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )

    # Relationships
    outbound_order: Mapped[OutboundOrder] = relationship("OutboundOrder", back_populates="items")
    sales_order_item = relationship("SalesOrderItem")
    product = relationship("Product")
    batch = relationship("Batch")
    pick_tasks: Mapped[list[PickTask]] = relationship(
        "PickTask",
        back_populates="outbound_item",
        cascade="all, delete-orphan",
    )


class PickTask(UUIDPrimaryKeyMixin, Base):
    """Guided pick task per (bin_id, batch_id) ordered by route sequence_order."""

    __tablename__ = "pick_tasks"
    __table_args__ = (
        CheckConstraint("sequence_order >= 1", name="sequence_order_positive"),
        CheckConstraint("qty_to_pick > 0", name="qty_to_pick_positive"),
        CheckConstraint("qty_picked >= 0 AND qty_picked <= qty_to_pick", name="qty_picked_range"),
        CheckConstraint(
            "status IN ('PENDING','IN_PROGRESS','COMPLETED','SHORT_PICKED','CANCELLED')",
            name="status_enum",
        ),
        Index("ix_pick_tasks_order_seq", "outbound_order_id", text("sequence_order ASC")),
        Index("ix_pick_tasks_assignee_status", "assigned_to", "status"),
        Index("ix_pick_tasks_outbound_item", "outbound_item_id"),
        Index("ix_pick_tasks_bin", "bin_id"),
        Index(
            "ix_pick_tasks_open_bin",
            "bin_id",
            postgresql_where=text("status IN ('PENDING', 'IN_PROGRESS')"),
        ),
        Index("ix_pick_tasks_batch", "batch_id"),
    )

    task_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    outbound_order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("outbound_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    outbound_item_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("outbound_order_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    bin_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    qty_to_pick: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    qty_picked: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING", server_default=text("'PENDING'"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_scan: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    # Relationships
    outbound_order: Mapped[OutboundOrder] = relationship("OutboundOrder", back_populates="pick_tasks")
    outbound_item: Mapped[OutboundOrderItem] = relationship("OutboundOrderItem", back_populates="pick_tasks")
    bin = relationship("WarehouseBin")
    batch = relationship("Batch")
    assignee = relationship("User", foreign_keys=[assigned_to])


class StockTransfer(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """2-phase intra-warehouse, inter-warehouse, or rebalance transfer order (MOD-09)."""

    __tablename__ = "stock_transfers"
    __table_args__ = (
        CheckConstraint(
            "transfer_type IN ('INTRA_WAREHOUSE','INTER_WAREHOUSE','REBALANCE')",
            name="transfer_type_enum",
        ),
        CheckConstraint(
            "status IN ('DRAFT','APPROVED','IN_TRANSIT','COMPLETED','CANCELLED')",
            name="status_enum",
        ),
        Index(
            "ix_stock_transfers_warehouses",
            "source_warehouse_id",
            "dest_warehouse_id",
            "status",
        ),
        Index("ix_stock_transfers_dest_wh", "dest_warehouse_id", "status"),
        Index("ix_stock_transfers_status_created", "status", text("created_at DESC")),
        Index("ix_stock_transfers_requested_by", "requested_by"),
        Index("ix_stock_transfers_approved_by", "approved_by"),
        Index("ix_stock_transfers_executed_by", "executed_by"),
    )

    transfer_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    source_warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dest_warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transfer_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'"))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    executed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    # Relationships
    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id])
    dest_warehouse = relationship("Warehouse", foreign_keys=[dest_warehouse_id])
    requester = relationship("User", foreign_keys=[requested_by])
    approver = relationship("User", foreign_keys=[approved_by])
    executor = relationship("User", foreign_keys=[executed_by])
    items: Mapped[list[StockTransferItem]] = relationship(
        "StockTransferItem",
        back_populates="transfer",
        cascade="all, delete-orphan",
    )


class StockTransferItem(UUIDPrimaryKeyMixin, Base):
    """Stock transfer line tracking (from_bin -> to_bin) and variance on receipt (BR-14)."""

    __tablename__ = "stock_transfer_items"
    __table_args__ = (
        CheckConstraint("to_bin_id <> from_bin_id", name="distinct_source_dest_bin"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "received_qty >= 0 AND received_qty <= quantity",
            name="received_qty_range",
        ),
        Index("ix_transfer_items_transfer", "transfer_id"),
        Index("ix_transfer_items_product", "product_id"),
        Index("ix_transfer_items_batch", "batch_id"),
        Index("ix_transfer_items_from_bin", "from_bin_id"),
        Index("ix_transfer_items_to_bin", "to_bin_id"),
    )

    transfer_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stock_transfers.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    from_bin_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=False,
    )
    to_bin_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=False,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    received_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    verified_by_scan: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )

    # Relationships
    transfer: Mapped[StockTransfer] = relationship("StockTransfer", back_populates="items")
    product = relationship("Product")
    batch = relationship("Batch")
    from_bin = relationship("WarehouseBin", foreign_keys=[from_bin_id])
    to_bin = relationship("WarehouseBin", foreign_keys=[to_bin_id])


class QualityInspection(UUIDPrimaryKeyMixin, Base):
    """Quality control inspection certificate (MOD-10) supporting partial pass & override."""

    __tablename__ = "quality_inspections"
    __table_args__ = (
        CheckConstraint(
            "reference_type IN ('INBOUND','TRANSFER','PERIODIC','COMPLAINT')",
            name="reference_type_enum",
        ),
        CheckConstraint("inspected_qty > 0", name="inspected_qty_positive"),
        CheckConstraint("passed_qty >= 0", name="passed_qty_non_negative"),
        CheckConstraint("failed_qty >= 0", name="failed_qty_non_negative"),
        CheckConstraint(
            "result IN ('PENDING','PASS','FAIL','CONDITIONAL_PASS')",
            name="result_enum",
        ),
        CheckConstraint(
            "result = 'PENDING' OR (passed_qty + failed_qty = inspected_qty)",
            name="qty_sum_matches_inspected",
        ),
        Index("ix_qc_batch_result", "batch_id", "result"),
        Index("ix_qc_wh_status", "warehouse_id", "result", text("inspected_at DESC")),
        Index("ix_qc_result_inspected", "result", text("inspected_at DESC")),
        Index("ix_qc_bin", "bin_id"),
        Index("ix_qc_inspector", "inspector_id"),
        Index("ix_qc_overridden_by", "overridden_by"),
        Index("ix_qc_checklist_gin", "checklist_json", postgresql_using="gin"),
    )

    inspection_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reference_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    inspected_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    passed_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    failed_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    result: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING", server_default=text("'PENDING'"))
    checklist_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    inspector_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    overridden_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    overridden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    inspected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # Relationships
    batch = relationship("Batch")
    warehouse = relationship("Warehouse")
    bin = relationship("WarehouseBin")
    inspector = relationship("User", foreign_keys=[inspector_id])
    overrider = relationship("User", foreign_keys=[overridden_by])
