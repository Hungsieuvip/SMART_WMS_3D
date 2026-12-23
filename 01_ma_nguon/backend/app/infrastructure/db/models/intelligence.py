"""Group E: Intelligence, Alerts, Audit Logs & System Settings ORM models (6 tables).

Tables:
31. alerts
32. alert_deliveries
33. optimization_runs
34. optimization_recommendations
35. audit_logs (APPEND-ONLY via PostgreSQL trigger)
36. system_settings
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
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
    UUIDPrimaryKeyMixin,
)


class Alert(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Operational alert center entity (MOD-16) with active deduplication index (BR-18)."""

    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("severity IN ('INFO','WARNING','HIGH','CRITICAL')", name="severity_enum"),
        CheckConstraint(
            "status IN ('OPEN','ACKNOWLEDGED','RESOLVED','DISMISSED')",
            name="status_enum",
        ),
        Index(
            "uq_alerts_active_dedup",
            "alert_type",
            "warehouse_id",
            "bin_id",
            "product_id",
            "batch_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("status IN ('OPEN', 'ACKNOWLEDGED')"),
        ),
        Index("ix_alerts_severity_status", "severity", "status", text("created_at DESC")),
        Index("ix_alerts_status_created", "status", text("created_at DESC")),
        Index("ix_alerts_warehouse", "warehouse_id"),
        Index("ix_alerts_bin", "bin_id"),
        Index("ix_alerts_product", "product_id"),
        Index("ix_alerts_batch", "batch_id"),
    )

    alert_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="SET NULL"),
        nullable=True,
    )
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="SET NULL"),
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN", server_default=text("'OPEN'"))
    target_role_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    warehouse = relationship("Warehouse")
    bin = relationship("WarehouseBin")
    product = relationship("Product")
    batch = relationship("Batch")
    deliveries: Mapped[list[AlertDelivery]] = relationship(
        "AlertDelivery",
        back_populates="alert",
        cascade="all, delete-orphan",
    )


class AlertDelivery(Base):
    """N-N associative entity tracking per-user read & acknowledgement state for alerts."""

    __tablename__ = "alert_deliveries"
    __table_args__ = (Index("ix_alert_deliveries_user_read", "user_id", "is_read"),)

    alert_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("alerts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    alert: Mapped[Alert] = relationship("Alert", back_populates="deliveries")
    user = relationship("User")


class OptimizationRun(UUIDPrimaryKeyMixin, Base):
    """Simulation history for the 4 intelligent optimization algorithms (MOD-14, BR-19)."""

    __tablename__ = "optimization_runs"
    __table_args__ = (
        CheckConstraint(
            "algorithm_type IN ('SLOTTING','FEFO_ROUTING','SPACE_REBALANCE','ANOMALY_RISK')",
            name="algorithm_type_enum",
        ),
        CheckConstraint(
            "status IN ('RUNNING','COMPLETED','FAILED','APPLIED')",
            name="status_enum",
        ),
        Index("ix_opt_runs_wh_algo", "warehouse_id", "algorithm_type", text("started_at DESC")),
        Index("ix_opt_runs_wh_started", "warehouse_id", text("started_at DESC")),
        Index("ix_opt_runs_triggered_by", "triggered_by"),
    )

    run_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    algorithm_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="RUNNING", server_default=text("'RUNNING'"))
    input_params: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    summary_metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    triggered_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    warehouse = relationship("Warehouse")
    trigger_user = relationship("User", foreign_keys=[triggered_by])
    recommendations: Mapped[list[OptimizationRecommendation]] = relationship(
        "OptimizationRecommendation",
        back_populates="run",
        cascade="all, delete-orphan",
    )


class OptimizationRecommendation(UUIDPrimaryKeyMixin, Base):
    """Individual optimization recommendation optionally linked to a REBALANCE StockTransfer."""

    __tablename__ = "optimization_recommendations"
    __table_args__ = (
        CheckConstraint("quantity IS NULL OR quantity > 0", name="quantity_positive_if_present"),
        CheckConstraint(
            "approval_status IN ('PENDING','APPROVED','REJECTED','APPLIED')",
            name="approval_status_enum",
        ),
        Index("ix_opt_recs_run", "run_id", "approval_status"),
        Index("ix_opt_recs_product", "product_id"),
        Index("ix_opt_recs_batch", "batch_id"),
        Index("ix_opt_recs_from_bin", "from_bin_id"),
        Index("ix_opt_recs_to_bin", "to_bin_id"),
        Index("ix_opt_recs_applied_transfer", "applied_transfer_id"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("optimization_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    recommendation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="SET NULL"),
        nullable=True,
    )
    from_bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="SET NULL"),
        nullable=True,
    )
    to_bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="SET NULL"),
        nullable=True,
    )
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    score_delta: Mapped[Decimal] = mapped_column(
        Numeric(12, 4), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    applied_transfer_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stock_transfers.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Relationships
    run: Mapped[OptimizationRun] = relationship("OptimizationRun", back_populates="recommendations")
    product = relationship("Product")
    batch = relationship("Batch")
    from_bin = relationship("WarehouseBin", foreign_keys=[from_bin_id])
    to_bin = relationship("WarehouseBin", foreign_keys=[to_bin_id])
    applied_transfer = relationship("StockTransfer", foreign_keys=[applied_transfer_id])


class AuditLog(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Immutable append-only system audit log (MOD-18, BR-04). Protected by DB trigger."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_entity", "entity_type", "entity_id", text("sequence_no DESC")),
        Index("ix_audit_logs_entity_type_seq", "entity_type", text("sequence_no DESC")),
        Index("ix_audit_logs_action_seq", "action", text("sequence_no DESC")),
        Index("ix_audit_logs_actor_time", "actor_id", text("created_at DESC")),
        Index("ix_audit_logs_req", "request_id"),
    )

    sequence_no: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        nullable=False,
        unique=True,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_role: Mapped[str] = mapped_column(String(50), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    old_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    new_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Relationships
    actor = relationship("User", foreign_keys=[actor_id])


class SystemSetting(Base):
    """Key-value JSONB system settings (MOD-18) with sensitivity split."""

    __tablename__ = "system_settings"
    __table_args__ = (
        Index("ix_system_settings_cat_sens", "category", "is_sensitive"),
        Index("ix_system_settings_updated_by", "updated_by"),
    )

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    updater = relationship("User", foreign_keys=[updated_by])


class IdempotencyKey(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """24-hour API idempotency replay store preventing duplicate stock/financial mutations."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("actor_id", "method", "path", "idempotency_key", name="uq_idempotency_actor_key"),
        Index("ix_idempotency_keys_expires", "expires_at"),
    )

    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    path: Mapped[str] = mapped_column(String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RateLimitBucket(Base):
    """Multi-worker shared sliding-window rate limit counter (PostgreSQL UNLOGGED table)."""

    __tablename__ = "rate_limit_buckets"
    __table_args__ = (
        Index("ix_rate_limit_buckets_window", "window_start"),
        {"prefixes": ["UNLOGGED"]},
    )

    bucket_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
