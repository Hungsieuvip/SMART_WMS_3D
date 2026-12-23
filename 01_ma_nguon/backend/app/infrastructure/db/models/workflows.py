"""Group I (Milestone M3): Workflow Automation, Multi-Level Approvals, Exceptions, SLA & Scheduled Reports (9 tables).

Tables:
53. approval_rules
54. approval_requests
55. approval_steps
56. operational_exceptions
57. sla_policies
58. sla_instances
59. notification_outbox
60. scheduled_reports
61. scheduled_report_runs
"""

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

from app.infrastructure.db.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class ApprovalRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Declarative threshold-based multi-level approval rule by entity type & VND amount."""

    __tablename__ = "approval_rules"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('PURCHASE_REQUISITION','PURCHASE_ORDER','INVENTORY_ADJUSTMENT','STOCK_TRANSFER','BATCH_RECALL','OUTBOUND_ORDER')",
            name="entity_type_enum",
        ),
        CheckConstraint("min_amount_vnd >= 0", name="min_amount_non_negative"),
        CheckConstraint(
            "max_amount_vnd IS NULL OR max_amount_vnd >= min_amount_vnd",
            name="max_ge_min_amount",
        ),
        Index("ix_approval_rules_entity_active", "entity_type", "is_active", "priority"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    min_amount_vnd: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    max_amount_vnd: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    required_levels_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    auto_approve_below_min: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100, server_default=text("100"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))


class ApprovalRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Active or completed multi-level approval workflow instance linked to a domain document."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('PURCHASE_REQUISITION','PURCHASE_ORDER','INVENTORY_ADJUSTMENT','STOCK_TRANSFER','BATCH_RECALL','OUTBOUND_ORDER')",
            name="entity_type_enum",
        ),
        CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','CANCELLED')", name="status_enum"),
        CheckConstraint("current_level >= 1", name="current_level_positive"),
        CheckConstraint("total_levels >= 1", name="total_levels_positive"),
        CheckConstraint("amount_vnd >= 0", name="amount_non_negative"),
        Index("ix_approval_requests_entity", "entity_type", "entity_id"),
        Index("ix_approval_requests_status", "status", text("created_at DESC")),
    )

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    entity_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    current_level: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    total_levels: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    amount_vnd: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00"), server_default=text("0")
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    rule = relationship("ApprovalRule")
    requester = relationship("User", foreign_keys=[requested_by])
    steps: Mapped[list[ApprovalStep]] = relationship(
        "ApprovalStep",
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="ApprovalStep.step_level",
    )


class ApprovalStep(UUIDPrimaryKeyMixin, Base):
    """Individual sequential level inside an ApprovalRequest."""

    __tablename__ = "approval_steps"
    __table_args__ = (
        UniqueConstraint("request_id", "step_level", name="uq_approval_step_level"),
        CheckConstraint("step_level >= 1", name="step_level_positive"),
        CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','SKIPPED')", name="status_enum"),
        Index("ix_approval_steps_role_status", "required_role_code", "status"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="CASCADE"),
        nullable=False,
    )
    step_level: Mapped[int] = mapped_column(Integer, nullable=False)
    required_role_code: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    request: Mapped[ApprovalRequest] = relationship("ApprovalRequest", back_populates="steps")
    decider = relationship("User", foreign_keys=[decided_by])


class OperationalException(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Centralized operational exception triage & disposition workflow queue."""

    __tablename__ = "operational_exceptions"
    __table_args__ = (
        CheckConstraint(
            "exception_type IN ('SHORT_PICK','QC_FAIL','TRANSFER_VARIANCE','OVER_RECEIPT','EXPIRED_STOCK','SCAN_MISMATCH')",
            name="exception_type_enum",
        ),
        CheckConstraint("severity IN ('LOW','MEDIUM','HIGH','CRITICAL')", name="severity_enum"),
        CheckConstraint("status IN ('OPEN','IN_REVIEW','RESOLVED','CLOSED')", name="status_enum"),
        CheckConstraint(
            "disposition IS NULL OR disposition IN ('REALLOCATE','SCRAP','RETURN_TO_VENDOR','REWORK','WRITE_OFF','RECOUNT')",
            name="disposition_enum",
        ),
        Index("ix_exceptions_wh_status", "warehouse_id", "status", "severity"),
        Index("ix_exceptions_ref", "reference_type", "reference_id"),
    )

    exception_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    exception_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="HIGH", server_default=text("'HIGH'"))
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="SET NULL"),
        nullable=True,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="SET NULL"),
        nullable=True,
    )
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouse_bins.id", ondelete="SET NULL"),
        nullable=True,
    )
    reference_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    affected_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0.000"), server_default=text("0")
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN", server_default=text("'OPEN'"))
    disposition: Mapped[str | None] = mapped_column(String(24), nullable=True)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    warehouse = relationship("Warehouse")
    batch = relationship("Batch")
    bin = relationship("WarehouseBin")


class SlaPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Service-Level Agreement policy with warning/breach deadlines and escalation chain."""

    __tablename__ = "sla_policies"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('INBOUND_PUTAWAY','QC_INSPECTION','OUTBOUND_DISPATCH','RECALL_CONTAINMENT','APPROVAL_REQUEST')",
            name="entity_type_enum",
        ),
        CheckConstraint("target_minutes > 0", name="target_minutes_positive"),
        CheckConstraint("warning_minutes > 0 AND warning_minutes <= target_minutes", name="warning_le_target"),
        UniqueConstraint("entity_type", "trigger_status", name="uq_sla_policy_entity_status"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger_status: Mapped[str] = mapped_column(String(32), nullable=False)
    target_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    warning_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    escalation_chain_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))


class SlaInstance(UUIDPrimaryKeyMixin, Base):
    """Tracked SLA execution timer for a live operational entity."""

    __tablename__ = "sla_instances"
    __table_args__ = (
        UniqueConstraint("policy_id", "entity_id", name="uq_sla_instance_policy_entity"),
        CheckConstraint("status IN ('ON_TRACK','AT_RISK','BREACHED','MET')", name="status_enum"),
        CheckConstraint("escalation_level >= 0", name="escalation_level_non_negative"),
        Index("ix_sla_instances_status_due", "status", "due_at"),
        Index("ix_sla_instances_wh_status", "warehouse_id", "status"),
    )

    policy_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sla_policies.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    entity_code: Mapped[str] = mapped_column(String(64), nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    warning_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ON_TRACK", server_default=text("'ON_TRACK'")
    )
    escalation_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    last_escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    policy = relationship("SlaPolicy")
    warehouse = relationship("Warehouse")


class NotificationOutbox(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Transactional notification outbox for decoupled in-app, email, and webhook delivery."""

    __tablename__ = "notification_outbox"
    __table_args__ = (
        CheckConstraint("channel IN ('IN_APP','EMAIL','WEBHOOK')", name="channel_enum"),
        CheckConstraint("status IN ('PENDING','SENT','FAILED')", name="status_enum"),
        CheckConstraint("retry_count >= 0", name="retry_count_non_negative"),
        Index(
            "ix_outbox_pending_retry",
            "status",
            "next_retry_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="IN_APP", server_default=text("'IN_APP'"))
    recipient_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    recipient_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class ScheduledReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cron-driven scheduled XLSX/PDF report configuration."""

    __tablename__ = "scheduled_reports"
    __table_args__ = (
        CheckConstraint(
            "report_type IN ('BC01_INVENTORY_SUMMARY','BC02_EXPIRY_RISK','BC03_MOVEMENT_LEDGER','BC04_SUPPLIER_PERFORMANCE','BC05_SPACE_UTILIZATION','BC06_RECALL_TRACEABILITY')",
            name="report_type_enum",
        ),
        CheckConstraint("format IN ('xlsx','pdf')", name="format_enum"),
        Index("ix_scheduled_reports_active_next", "is_active", "next_run_at"),
    )

    name: Mapped[str] = mapped_column(String(140), nullable=False)
    report_type: Mapped[str] = mapped_column(String(40), nullable=False)
    format: Mapped[str] = mapped_column(String(8), nullable=False, default="xlsx", server_default=text("'xlsx'"))
    filters_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    cron_expression: Mapped[str] = mapped_column(String(64), nullable=False, default="0 7 * * 1")
    recipient_emails_json: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    creator = relationship("User", foreign_keys=[created_by])
    runs: Mapped[list[ScheduledReportRun]] = relationship(
        "ScheduledReportRun",
        back_populates="scheduled_report",
        cascade="all, delete-orphan",
        order_by="ScheduledReportRun.started_at.desc()",
    )


class ScheduledReportRun(UUIDPrimaryKeyMixin, Base):
    """Execution history & generated file archive for a ScheduledReport."""

    __tablename__ = "scheduled_report_runs"
    __table_args__ = (
        CheckConstraint("status IN ('RUNNING','SUCCESS','FAILED')", name="status_enum"),
        Index("ix_scheduled_report_runs_rep_started", "scheduled_report_id", text("started_at DESC")),
    )

    scheduled_report_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("scheduled_reports.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING", server_default=text("'RUNNING'"))
    file_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(400), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    scheduled_report: Mapped[ScheduledReport] = relationship("ScheduledReport", back_populates="runs")

