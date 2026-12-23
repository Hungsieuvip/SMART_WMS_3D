"""Group C: Batch, Traceability, Inventory Ledger & Recalls ORM models (6 tables).

Tables:
15. batches
16. batch_events (APPEND-ONLY via PostgreSQL trigger)
17. inventory_stocks
18. inventory_adjustments
19. batch_recalls
20. batch_recall_impacts
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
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


class Batch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Lot/Batch master entity (MOD-03) with tamper-evident qr_token and dual lifecycle status."""

    __tablename__ = "batches"
    __table_args__ = (
        CheckConstraint(
            "expiry_date IS NULL OR manufactured_date IS NULL OR expiry_date > manufactured_date",
            name="expiry_after_mfg",
        ),
        CheckConstraint("unit_cost >= 0", name="unit_cost_non_negative"),
        CheckConstraint("initial_qty > 0", name="initial_qty_positive"),
        CheckConstraint(
            "qc_status IN ('PENDING_QC','PASSED','FAILED','CONDITIONAL')",
            name="qc_status_enum",
        ),
        CheckConstraint(
            "status IN ('PENDING_QC','RELEASED','QUARANTINED','EXPIRED','RECALLED','DEPLETED')",
            name="status_enum",
        ),
        Index("ix_batches_supplier", "supplier_id"),
        Index("ix_batches_created_by", "created_by"),
        Index("ix_batches_status_created", "status", text("created_at DESC")),
        Index("ix_batches_qc_status", "qc_status"),
        Index(
            "ix_batches_code_trgm",
            "batch_code",
            postgresql_using="gin",
            postgresql_ops={"batch_code": "gin_trgm_ops"},
        ),
        Index(
            "ix_batches_fefo_lookup",
            "product_id",
            "status",
            text("expiry_date ASC NULLS LAST"),
            text("received_at ASC"),
        ),
        Index(
            "ix_batches_fefo_released",
            "product_id",
            text("expiry_date ASC NULLS LAST"),
            text("received_at ASC"),
            postgresql_where=text("status = 'RELEASED'"),
        ),
        Index(
            "ix_batches_expiry_active",
            "expiry_date",
            postgresql_where=text("status IN ('RELEASED', 'PENDING_QC')"),
        ),
    )

    batch_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_lot_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    qr_token: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    manufactured_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    initial_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    qc_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING_QC", server_default=text("'PENDING_QC'")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING_QC", server_default=text("'PENDING_QC'")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Relationships
    product = relationship("Product")
    supplier = relationship("Supplier")
    creator = relationship("User", foreign_keys=[created_by])
    events: Mapped[list[BatchEvent]] = relationship("BatchEvent", back_populates="batch")
    stocks: Mapped[list[InventoryStock]] = relationship("InventoryStock", back_populates="batch")
    recalls: Mapped[list[BatchRecall]] = relationship("BatchRecall", back_populates="batch")


class BatchEvent(UUIDPrimaryKeyMixin, Base):
    """Immutable append-only batch event ledger (BR-03). Protected by DB trigger."""

    __tablename__ = "batch_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ("
            "'RECEIVED','QC_PASSED','QC_FAILED','QC_CONDITIONAL','QC_OVERRIDDEN',"
            "'PUTAWAY','RESERVED','RELEASED','PICKED','SHORT_PICKED','DISPATCHED',"
            "'TRANSFER_OUT','TRANSFER_IN','ADJUSTED','RECALL_HOLD','RECALLED',"
            "'QUARANTINED','RETURNED')",
            name="event_type_enum",
        ),
        Index("ix_batch_events_batch_seq", "batch_id", text("sequence_no ASC")),
        Index("ix_batch_events_ref", "reference_type", "reference_id"),
        Index("ix_batch_events_occurred", text("occurred_at DESC")),
        Index("ix_batch_events_from_bin", "from_bin_id"),
        Index("ix_batch_events_to_bin", "to_bin_id"),
        Index("ix_batch_events_actor", "actor_id"),
        Index("ix_batch_events_type_seq", "event_type", text("sequence_no DESC")),
    )

    sequence_no: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        nullable=False,
        unique=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    from_bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=True,
    )
    to_bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=True,
    )
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    reference_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # Relationships
    batch: Mapped[Batch] = relationship("Batch", back_populates="events")
    from_bin = relationship("WarehouseBin", foreign_keys=[from_bin_id])
    to_bin = relationship("WarehouseBin", foreign_keys=[to_bin_id])
    actor = relationship("User", foreign_keys=[actor_id])


class InventoryStock(UUIDPrimaryKeyMixin, Base):
    """Real-time inventory snapshot per (bin_id, batch_id) enforcing BR-01 invariants."""

    __tablename__ = "inventory_stocks"
    __table_args__ = (
        UniqueConstraint("bin_id", "batch_id", name="uq_inventory_stocks_bin_batch"),
        CheckConstraint("qty_on_hand >= 0", name="qty_on_hand_non_negative"),
        CheckConstraint("qty_reserved >= 0", name="qty_reserved_non_negative"),
        CheckConstraint("qty_quarantined >= 0", name="qty_quarantined_non_negative"),
        CheckConstraint(
            "qty_reserved + qty_quarantined <= qty_on_hand",
            name="qty_allocated_within_on_hand",
        ),
        Index("ix_inv_stocks_wh_prod", "warehouse_id", "product_id", "bin_id"),
        Index(
            "ix_inv_stocks_available_partial",
            "warehouse_id",
            "product_id",
            postgresql_where=text("(qty_on_hand - qty_reserved - qty_quarantined) > 0"),
        ),
        Index("ix_inv_stocks_batch", "batch_id"),
        Index("ix_inv_stocks_product", "product_id"),
        Index("ix_inv_stocks_wh_updated", "warehouse_id", text("updated_at DESC")),
        Index(
            "ix_inv_stocks_onhand_wh_bin",
            "warehouse_id",
            "bin_id",
            postgresql_where=text("qty_on_hand > 0"),
        ),
        Index(
            "ix_inv_stocks_onhand_batch_bin",
            "batch_id",
            "bin_id",
            postgresql_where=text("qty_on_hand > 0"),
        ),
    )

    # Controlled Denormalization (enforced via DB trigger)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bin_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Controlled Denormalization (enforced via DB trigger)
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
    qty_on_hand: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    qty_reserved: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    qty_quarantined: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    last_movement_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    @property
    def qty_available(self) -> Decimal:
        """Derived available stock (never stored redundantly): on_hand - reserved - quarantined."""
        return self.qty_on_hand - self.qty_reserved - self.qty_quarantined

    # Relationships
    warehouse = relationship("Warehouse")
    bin = relationship("WarehouseBin")
    product = relationship("Product")
    batch: Mapped[Batch] = relationship("Batch", back_populates="stocks")


class InventoryAdjustment(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Cycle count and inventory adjustment voucher with Maker-Checker workflow."""

    __tablename__ = "inventory_adjustments"
    __table_args__ = (
        CheckConstraint(
            "adjustment_type IN ('CYCLE_COUNT','DAMAGE','LOSS','CORRECTION')",
            name="adjustment_type_enum",
        ),
        CheckConstraint("system_qty >= 0", name="system_qty_non_negative"),
        CheckConstraint("counted_qty >= 0", name="counted_qty_non_negative"),
        CheckConstraint("delta_qty = counted_qty - system_qty", name="delta_qty_exact"),
        CheckConstraint(
            "status IN ('DRAFT','PENDING','APPROVED','REJECTED')",
            name="status_enum",
        ),
        Index("ix_inv_adj_wh_status", "warehouse_id", "status", text("created_at DESC")),
        Index("ix_inv_adj_status_created", "status", text("created_at DESC")),
        Index("ix_inv_adj_bin", "bin_id"),
        Index("ix_inv_adj_batch", "batch_id"),
        Index("ix_inv_adj_product", "product_id"),
        Index("ix_inv_adj_requested_by", "requested_by"),
        Index("ix_inv_adj_approved_by", "approved_by"),
    )

    adjustment_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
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
    product_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    adjustment_type: Mapped[str] = mapped_column(String(24), nullable=False)
    system_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    counted_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    delta_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT", server_default=text("'DRAFT'"))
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
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    # Relationships
    warehouse = relationship("Warehouse")
    bin = relationship("WarehouseBin")
    batch = relationship("Batch")
    product = relationship("Product")
    requester = relationship("User", foreign_keys=[requested_by])
    approver = relationship("User", foreign_keys=[approved_by])


class BatchRecall(UUIDPrimaryKeyMixin, Base):
    """2-step emergency batch recall dossier (BR-11, BR-15)."""

    __tablename__ = "batch_recalls"
    __table_args__ = (
        CheckConstraint("severity IN ('LOW','MEDIUM','HIGH','CRITICAL')", name="severity_enum"),
        CheckConstraint(
            "status IN ('OPEN','IN_PROGRESS','CONTAINED','CLOSED')",
            name="status_enum",
        ),
        Index("ix_batch_recalls_batch_status", "batch_id", "status"),
        Index("ix_batch_recalls_initiated_by", "initiated_by"),
        Index("ix_batch_recalls_approved_by", "approved_by"),
    )

    recall_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN", server_default=text("'OPEN'"))
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    initiated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    # Relationships
    batch: Mapped[Batch] = relationship("Batch", back_populates="recalls")
    initiator = relationship("User", foreign_keys=[initiated_by])
    approver = relationship("User", foreign_keys=[approved_by])
    impacts: Mapped[list[BatchRecallImpact]] = relationship(
        "BatchRecallImpact",
        back_populates="recall",
        cascade="all, delete-orphan",
    )


class BatchRecallImpact(UUIDPrimaryKeyMixin, Base):
    """Downstream impacted entities recorded when a batch recall is approved."""

    __tablename__ = "batch_recall_impacts"
    __table_args__ = (
        CheckConstraint(
            "impact_type IN ('BIN_STOCK','TRANSFER','OUTBOUND_ORDER','SALES_ORDER')",
            name="impact_type_enum",
        ),
        CheckConstraint("affected_qty >= 0", name="affected_qty_non_negative"),
        Index("ix_recall_impacts_recall", "recall_id", "impact_type"),
        Index("ix_recall_impacts_bin", "bin_id"),
    )

    recall_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batch_recalls.id", ondelete="CASCADE"),
        nullable=False,
    )
    impact_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="RESTRICT"),
        nullable=True,
    )
    affected_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    action_taken: Mapped[str] = mapped_column(String(40), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # Relationships
    recall: Mapped[BatchRecall] = relationship("BatchRecall", back_populates="impacts")
    bin = relationship("WarehouseBin")
