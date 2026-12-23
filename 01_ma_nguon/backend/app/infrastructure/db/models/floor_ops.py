"""Floor Operations models (M1): Scan Verifications & Structured Cycle Counting (4 tables)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ScanVerification(UUIDPrimaryKeyMixin, Base):
    """Immutable audit log of every Barcode / Batch QR / Location QR scan verification (ENH-B.1/B.2)."""

    __tablename__ = "scan_verifications"
    __table_args__ = (
        CheckConstraint(
            "operation_type IN ('RECEIVING','PUTAWAY','PICKING','TRANSFER_OUT','TRANSFER_IN','CYCLE_COUNT','LOOKUP')",
            name="operation_type_enum",
        ),
        CheckConstraint(
            "resolved_entity_type IS NULL OR resolved_entity_type IN ('PRODUCT','BATCH','BIN','UNKNOWN')",
            name="resolved_entity_type_enum",
        ),
        CheckConstraint(
            "match_result IN ('MATCH','MISMATCH','INVALID_SIGNATURE','OVERRIDE')",
            name="match_result_enum",
        ),
        CheckConstraint(
            "device_type IN ('WEB_WEDGE','MOBILE_CAMERA','API')",
            name="device_type_enum",
        ),
        Index("ix_scan_verifications_ref", "reference_type", "reference_id", text("scanned_at DESC")),
        Index("ix_scan_verifications_wh_time", "warehouse_id", text("scanned_at DESC")),
        Index(
            "ix_scan_verifications_mismatch",
            "warehouse_id",
            text("scanned_at DESC"),
            postgresql_where=text("match_result IN ('MISMATCH', 'INVALID_SIGNATURE')"),
        ),
    )

    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    operation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    scanned_code: Mapped[str] = mapped_column(String(160), nullable=False)
    resolved_entity_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    resolved_entity_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    expected_entity_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    match_result: Mapped[str] = mapped_column(String(24), nullable=False)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    device_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="WEB_WEDGE", server_default=text("'WEB_WEDGE'")
    )
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    warehouse = relationship("Warehouse")
    actor = relationship("User")


class CycleCountPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Recurring or targeted cycle counting policy (ABC rotation, zone, random, zero-balance)."""

    __tablename__ = "cycle_count_plans"
    __table_args__ = (
        CheckConstraint(
            "strategy IN ('ABC_ROTATION','ZONE','RANDOM','ZERO_BALANCE','EXCEPTION')",
            name="strategy_enum",
        ),
        CheckConstraint("variance_tolerance_pct >= 0", name="variance_tolerance_pct_non_negative"),
        CheckConstraint("variance_tolerance_vnd >= 0", name="variance_tolerance_vnd_non_negative"),
        Index("ix_cycle_plans_wh_active", "warehouse_id", "is_active"),
    )

    plan_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    strategy: Mapped[str] = mapped_column(String(24), nullable=False)
    abc_cadence_days: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: {"A": 30, "B": 60, "C": 180},
        server_default=text("'{\"A\": 30, \"B\": 60, \"C\": 180}'::jsonb"),
    )
    blind_count: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    variance_tolerance_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("1.00"), server_default=text("1.00")
    )
    variance_tolerance_vnd: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("500000.00"), server_default=text("500000.00")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    created_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    warehouse = relationship("Warehouse")
    creator = relationship("User")


class CycleCountSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Operational cycle count session with blind-count secrecy, recount & Maker-Checker approval."""

    __tablename__ = "cycle_count_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','IN_PROGRESS','RECOUNT_REQUIRED','PENDING_APPROVAL','COMPLETED','CANCELLED')",
            name="status_enum",
        ),
        Index("ix_cycle_sessions_wh_status", "warehouse_id", "status", text("created_at DESC")),
        Index("ix_cycle_sessions_plan", "plan_id"),
    )

    session_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("cycle_count_plans.id", ondelete="SET NULL"),
        nullable=True,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'"))
    blind_count: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    freeze_bins: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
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
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    plan = relationship("CycleCountPlan")
    warehouse = relationship("Warehouse")
    assignee = relationship("User", foreign_keys=[assigned_to])
    creator = relationship("User", foreign_keys=[created_by])
    approver = relationship("User", foreign_keys=[approved_by])
    lines: Mapped[list[CycleCountLine]] = relationship(
        "CycleCountLine",
        back_populates="session",
        cascade="all, delete-orphan",
    )


class CycleCountLine(UUIDPrimaryKeyMixin, Base):
    """Per-(bin, batch) count record within a CycleCountSession with snapshot, recount & adjustment link."""

    __tablename__ = "cycle_count_lines"
    __table_args__ = (
        UniqueConstraint("session_id", "bin_id", "batch_id", name="uq_cycle_line_session_bin_batch"),
        CheckConstraint("system_qty_snapshot >= 0", name="system_qty_snapshot_non_negative"),
        CheckConstraint("counted_qty IS NULL OR counted_qty >= 0", name="counted_qty_non_negative"),
        CheckConstraint("recount_qty IS NULL OR recount_qty >= 0", name="recount_qty_non_negative"),
        CheckConstraint("final_counted_qty IS NULL OR final_counted_qty >= 0", name="final_counted_qty_non_negative"),
        CheckConstraint(
            "status IN ('PENDING','MATCHED','RECOUNT_REQUIRED','COUNTED','APPROVED')",
            name="status_enum",
        ),
        Index("ix_cycle_lines_session_status", "session_id", "status"),
        Index("ix_cycle_lines_bin", "bin_id"),
        Index("ix_cycle_lines_batch", "batch_id"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("cycle_count_sessions.id", ondelete="CASCADE"),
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
    system_qty_snapshot: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    counted_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    recount_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    final_counted_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    variance_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    variance_value_vnd: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING", server_default=text("'PENDING'"))
    counted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    recounted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    verified_by_scan: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )
    adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("inventory_adjustments.id", ondelete="SET NULL"),
        nullable=True,
    )
    counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recounted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped[CycleCountSession] = relationship("CycleCountSession", back_populates="lines")
    bin = relationship("WarehouseBin")
    batch = relationship("Batch")
    product = relationship("Product")
    counter = relationship("User", foreign_keys=[counted_by])
    recounter = relationship("User", foreign_keys=[recounted_by])
    adjustment = relationship("InventoryAdjustment")

