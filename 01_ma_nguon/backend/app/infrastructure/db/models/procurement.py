"""Group H (Milestone M3): Procurement, Replenishment & Supplier Scorecards ORM models (7 tables).

Tables:
46. supplier_products
47. purchase_requisitions
48. purchase_requisition_items
49. purchase_orders
50. purchase_order_items
51. supplier_scorecards
52. replenishment_suggestions
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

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
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class SupplierProduct(UUIDPrimaryKeyMixin, Base):
    """Supplier-SKU catalog mapping contracted price, MOQ, order multiple & lead time."""

    __tablename__ = "supplier_products"
    __table_args__ = (
        UniqueConstraint("supplier_id", "product_id", name="uq_supplier_product"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("moq > 0", name="moq_positive"),
        CheckConstraint("order_multiple > 0", name="order_multiple_positive"),
        CheckConstraint("lead_time_days >= 0", name="lead_time_non_negative"),
        Index("ix_supplier_products_product_pref", "product_id", "is_preferred", "is_active"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_sku: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    moq: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("1.000"), server_default=text("1")
    )
    order_multiple: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("1.000"), server_default=text("1")
    )
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7, server_default=text("7"))
    is_preferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    supplier = relationship("Supplier")
    product = relationship("Product")


class PurchaseRequisition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Internal purchasing request (manual or generated from Replenishment Suggestions)."""

    __tablename__ = "purchase_requisitions"
    __table_args__ = (
        CheckConstraint("source_type IN ('MANUAL','REPLENISHMENT')", name="source_type_enum"),
        CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','APPROVED','CONVERTED','REJECTED','CANCELLED')",
            name="status_enum",
        ),
        CheckConstraint("total_est_vnd >= 0", name="total_est_non_negative"),
        Index("ix_pr_wh_status_created", "warehouse_id", "status", text("created_at DESC")),
    )

    pr_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="MANUAL", server_default=text("'MANUAL'")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'"))
    needed_by: Mapped[date] = mapped_column(Date, nullable=False)
    total_est_vnd: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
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
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    warehouse = relationship("Warehouse")
    requester = relationship("User", foreign_keys=[requested_by])
    approver = relationship("User", foreign_keys=[approved_by])
    items: Mapped[list[PurchaseRequisitionItem]] = relationship(
        "PurchaseRequisitionItem",
        back_populates="purchase_requisition",
        cascade="all, delete-orphan",
    )


class PurchaseRequisitionItem(UUIDPrimaryKeyMixin, Base):
    """Line item belonging to a PurchaseRequisition."""

    __tablename__ = "purchase_requisition_items"
    __table_args__ = (
        CheckConstraint("requested_qty > 0", name="requested_qty_positive"),
        CheckConstraint("est_unit_price >= 0", name="est_unit_price_non_negative"),
        Index("ix_pr_items_pr", "pr_id"),
        Index("ix_pr_items_product", "product_id"),
    )

    pr_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("purchase_requisitions.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    preferred_supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
    )
    requested_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    est_unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )

    purchase_requisition: Mapped[PurchaseRequisition] = relationship("PurchaseRequisition", back_populates="items")
    product = relationship("Product")
    preferred_supplier = relationship("Supplier")


class PurchaseOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Supplier Purchase Order supporting multi-truck partial Expected Receiving."""

    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','APPROVED','SENT','PARTIALLY_RECEIVED','RECEIVED','CLOSED','CANCELLED')",
            name="status_enum",
        ),
        CheckConstraint("total_amount >= 0", name="total_amount_non_negative"),
        Index("ix_po_wh_status_eta", "warehouse_id", "status", "expected_delivery_date"),
        Index("ix_po_supplier", "supplier_id", "status"),
    )

    po_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    pr_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("purchase_requisitions.id", ondelete="SET NULL"),
        nullable=True,
    )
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
    expected_delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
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
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    warehouse = relationship("Warehouse")
    supplier = relationship("Supplier")
    purchase_requisition = relationship("PurchaseRequisition")
    creator = relationship("User", foreign_keys=[created_by])
    approver = relationship("User", foreign_keys=[approved_by])
    items: Mapped[list[PurchaseOrderItem]] = relationship(
        "PurchaseOrderItem",
        back_populates="purchase_order",
        cascade="all, delete-orphan",
    )


class PurchaseOrderItem(UUIDPrimaryKeyMixin, Base):
    """Line item of a PurchaseOrder tracking cumulative received & cancelled quantities."""

    __tablename__ = "purchase_order_items"
    __table_args__ = (
        CheckConstraint("ordered_qty > 0", name="ordered_qty_positive"),
        CheckConstraint("received_qty >= 0", name="received_qty_non_negative"),
        CheckConstraint("cancelled_qty >= 0", name="cancelled_qty_non_negative"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        Index("ix_po_items_po_prod", "po_id", "product_id"),
    )

    po_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    received_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0.000"), server_default=text("0")
    )
    cancelled_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0.000"), server_default=text("0")
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )

    purchase_order: Mapped[PurchaseOrder] = relationship("PurchaseOrder", back_populates="items")
    product = relationship("Product")


class SupplierScorecard(UUIDPrimaryKeyMixin, Base):
    """Persisted multi-period objective supplier performance evaluation scorecard."""

    __tablename__ = "supplier_scorecards"
    __table_args__ = (
        UniqueConstraint("supplier_id", "period_start", "period_end", name="uq_supplier_scorecard_period"),
        CheckConstraint("composite_score >= 0 AND composite_score <= 100", name="composite_score_range"),
        CheckConstraint(
            "tier IN ('A','B','C','WATCHLIST','INSUFFICIENT_DATA')",
            name="tier_enum",
        ),
        Index("ix_supplier_scorecards_period", "period_end", "tier"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    total_orders: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    on_time_delivery_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    fill_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    qc_pass_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    avg_lead_time_days: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    lead_time_stddev_days: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    recall_incidents: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    composite_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    supplier = relationship("Supplier")


class ReplenishmentSuggestion(UUIDPrimaryKeyMixin, Base):
    """Actionable automated replenishment recommendation convertible to draft Purchase Requisitions."""

    __tablename__ = "replenishment_suggestions"
    __table_args__ = (
        CheckConstraint("recommended_qty > 0", name="recommended_qty_positive"),
        CheckConstraint("urgency IN ('CRITICAL','HIGH','MEDIUM')", name="urgency_enum"),
        CheckConstraint(
            "status IN ('OPEN','CONVERTED_TO_PR','DISMISSED','EXPIRED')",
            name="status_enum",
        ),
        Index(
            "ix_replenishment_open",
            "warehouse_id",
            "status",
            "urgency",
            postgresql_where=text("status = 'OPEN'"),
        ),
    )

    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
    )
    available_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    in_flight_po_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0.000"), server_default=text("0")
    )
    dynamic_rop: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    recommended_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    urgency: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN", server_default=text("'OPEN'"))
    pr_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("purchase_requisitions.id", ondelete="SET NULL"),
        nullable=True,
    )
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    warehouse = relationship("Warehouse")
    product = relationship("Product")
    supplier = relationship("Supplier")
    purchase_requisition = relationship("PurchaseRequisition")

