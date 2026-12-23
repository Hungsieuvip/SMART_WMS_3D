"""Milestone M2 ORM models: Inventory Intelligence Policies, Forecasts, Job Runs & `analytics.*` Data Layer."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, UUIDPrimaryKeyMixin

# ==============================================================================
# OPERATIONAL (public.*) INTELLIGENCE & WORKER TABLES (3 NEW TABLES)
# ==============================================================================


class ProductWarehousePolicy(UUIDPrimaryKeyMixin, Base):
    """Per-warehouse inventory intelligence, service-level, safety stock, and ROP policy."""

    __tablename__ = "product_warehouse_policies"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "product_id", name="uq_product_wh_policy"),
        CheckConstraint("abc_class IN ('A','B','C')", name="abc_class_enum"),
        CheckConstraint("xyz_class IN ('X','Y','Z')", name="xyz_class_enum"),
        CheckConstraint(
            "target_service_level > 0.500 AND target_service_level < 1.000",
            name="target_service_level_range",
        ),
        CheckConstraint("lead_time_days >= 0", name="lead_time_non_negative"),
        CheckConstraint("lead_time_stddev_days >= 0", name="lead_time_stddev_non_negative"),
        CheckConstraint("safety_stock_computed >= 0", name="ss_computed_non_negative"),
        CheckConstraint(
            "safety_stock_override IS NULL OR safety_stock_override >= 0",
            name="ss_override_non_negative",
        ),
        CheckConstraint("rop_computed >= 0", name="rop_computed_non_negative"),
        CheckConstraint("rop_override IS NULL OR rop_override >= 0", name="rop_override_non_negative"),
        CheckConstraint("min_stock_level >= 0", name="min_stock_non_negative"),
        CheckConstraint(
            "max_stock_level IS NULL OR max_stock_level >= min_stock_level",
            name="max_ge_min_stock",
        ),
        CheckConstraint("moq > 0", name="moq_positive"),
        CheckConstraint("order_multiple > 0", name="order_multiple_positive"),
        Index("ix_product_wh_policies_wh_abc", "warehouse_id", "abc_class", "xyz_class"),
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
    abc_class: Mapped[str] = mapped_column(String(1), nullable=False, default="B", server_default=text("'B'"))
    xyz_class: Mapped[str] = mapped_column(String(1), nullable=False, default="Y", server_default=text("'Y'"))
    abc_override_locked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("FALSE")
    )
    target_service_level: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, default=Decimal("0.950"), server_default=text("0.950")
    )
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7, server_default=text("7"))
    lead_time_stddev_days: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("1.00"), server_default=text("1.00")
    )
    safety_stock_computed: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    safety_stock_override: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    rop_computed: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    rop_override: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    min_stock_level: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    max_stock_level: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    moq: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("1"), server_default=text("1")
    )
    order_multiple: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("1"), server_default=text("1")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    warehouse = relationship("Warehouse")
    product = relationship("Product")


class DemandForecast(UUIDPrimaryKeyMixin, Base):
    """Persisted demand forecast run results with Holt/Croston/EWMA backtest WAPE & Bias."""

    __tablename__ = "demand_forecasts"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "product_id", "forecast_date", "horizon_days", name="uq_demand_forecast_wh_prod_date"),
        CheckConstraint("method IN ('EWMA','HOLT_LINEAR','CROSTON_SBA')", name="method_enum"),
        CheckConstraint("window_days > 0", name="window_days_positive"),
        CheckConstraint("horizon_days > 0", name="horizon_days_positive"),
        Index("ix_demand_forecasts_date", "forecast_date", "warehouse_id"),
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
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False)
    method: Mapped[str] = mapped_column(String(24), nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    forecasted_daily_demand: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    forecast_total_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    demand_stddev: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    backtest_wape_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    backtest_bias_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    warehouse = relationship("Warehouse")
    product = relationship("Product")


class JobRun(UUIDPrimaryKeyMixin, Base):
    """Execution audit ledger for wms_worker scheduled/on-demand ELT, DQ & expiry jobs."""

    __tablename__ = "job_runs"
    __table_args__ = (
        CheckConstraint("status IN ('RUNNING','SUCCESS','FAILED','SKIPPED_LOCKED')", name="status_enum"),
        Index("ix_job_runs_name_started", "job_name", "started_at"),
    )

    job_name: Mapped[str] = mapped_column(String(80), nullable=False)
    worker_id: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    records_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


# ==============================================================================
# ANALYTICAL (analytics.*) SCHEMA TABLES (11 TABLES — OLTP/OLAP SEPARATION)
# ==============================================================================


class DimDate(Base):
    """Calendar dimension pre-populated 2024-01-01 through 2035-12-31."""

    __tablename__ = "dim_date"
    __table_args__ = ({"schema": "analytics"},)

    date_key: Mapped[date] = mapped_column(Date, primary_key=True)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    quarter: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    week_of_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_weekend: Mapped[bool] = mapped_column(Boolean, nullable=False)
    fiscal_period: Mapped[str] = mapped_column(String(12), nullable=False)


class EtlWatermark(Base):
    """Incremental ELT cursor & status state per pipeline."""

    __tablename__ = "etl_watermarks"
    __table_args__ = ({"schema": "analytics"},)

    pipeline_name: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_sequence_no: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default=text("0"))
    last_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_snapshot_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="IDLE", server_default=text("'IDLE'"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FactInventoryMovement(Base):
    """Normalized physical stock movement fact table watermarked by batch_events.sequence_no."""

    __tablename__ = "fact_inventory_movements"
    __table_args__ = (
        Index("ix_fact_mov_wh_date", "warehouse_id", "movement_date"),
        Index("ix_fact_mov_prod_date", "product_id", "movement_date"),
        Index("ix_fact_mov_batch_time", "batch_id", "occurred_at"),
        {"schema": "analytics"},
    )

    source_event_seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    leg_no: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1, server_default=text("1"))
    movement_date: Mapped[date] = mapped_column(Date, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    bin_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    product_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    batch_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(32), nullable=False)
    signed_physical_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0"))
    value_delta_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    reference_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)


class FactInventoryDailySnapshot(Base):
    """End-of-day inventory balance & valuation snapshot enabling historical trend and turnover BI."""

    __tablename__ = "fact_inventory_daily_snapshot"
    __table_args__ = (
        Index("ix_fact_snap_wh_date", "warehouse_id", "snapshot_date"),
        Index("ix_fact_snap_prod_date", "product_id", "snapshot_date"),
        {"schema": "analytics"},
    )

    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    batch_status: Mapped[str] = mapped_column(String(24), primary_key=True)
    qty_on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    qty_reserved: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    qty_quarantined: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    qty_available: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    inventory_value_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    occupied_bins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_age_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=Decimal("0"))
    expiring_30d_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    expiring_30d_value_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    expired_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    expired_value_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))


class FactBatchLifecycle(Base):
    """Per-batch lifecycle milestones, turnaround hours, waste valuation, and FEFO compliance."""

    __tablename__ = "fact_batch_lifecycle"
    __table_args__ = (
        Index("ix_fact_batch_wh_prod", "warehouse_id", "product_id"),
        {"schema": "analytics"},
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    qc_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_putaway_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_pick_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    depleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dock_to_stock_hours: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    qc_turnaround_hours: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    dwell_days: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    initial_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    dispatched_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    wasted_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    waste_value_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    recalled_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fefo_compliant_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class FactOrderFulfillment(Base):
    """Outbound order fulfillment KPI fact table (OTIF, Fill Rate, Pick Duration, Cycle Time)."""

    __tablename__ = "fact_order_fulfillment"
    __table_args__ = (
        Index("ix_fact_fulfill_wh_date", "warehouse_id", "order_date"),
        {"schema": "analytics"},
    )

    outbound_order_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    dispatched_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    sales_order_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    order_status: Mapped[str] = mapped_column(String(24), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="NORMAL")
    lines_requested: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lines_filled_in_full: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    units_requested: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    units_picked: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    units_short: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    on_time_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    in_full_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    otif_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    order_cycle_hours: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    pick_duration_minutes: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    order_value_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))


class FactReceivingQc(Base):
    """Inbound receiving & supplier quality fact table (OTD, Fill Rate, Dock-to-Stock, QC Pass)."""

    __tablename__ = "fact_receiving_qc"
    __table_args__ = (
        Index("ix_fact_recv_wh_date", "warehouse_id", "received_date"),
        Index("ix_fact_recv_sup_date", "supplier_id", "received_date"),
        {"schema": "analytics"},
    )

    inbound_order_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    inbound_order_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    expected_date: Mapped[date] = mapped_column(Date, nullable=False)
    received_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    putaway_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expected_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    received_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    accepted_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    rejected_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    on_time_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    in_full_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dock_to_stock_hours: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    lead_time_days: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)


class FactDailyWarehouseKpi(Base):
    """Pre-aggregated daily warehouse executive KPI fact table backing <50ms Dashboard & BI APIs."""

    __tablename__ = "fact_daily_warehouse_kpis"
    __table_args__ = (
        Index("ix_fact_kpi_date", "kpi_date"),
        {"schema": "analytics"},
    )

    kpi_date: Mapped[date] = mapped_column(Date, primary_key=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    total_on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    total_available: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    total_value_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    occupancy_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    inbound_units: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    outbound_units: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    otif_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    line_fill_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    qc_pass_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    ira_exact_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    ira_tolerance_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    picks_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    picks_per_hour: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    avg_dock_to_stock_hours: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    turnover_annualized: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    dio_days: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    expiry_exposure_30d_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    expiry_waste_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    open_critical_alerts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MartAbcXyzClassification(Base):
    """Curated 3x3 ABC-XYZ classification mart per warehouse and SKU."""

    __tablename__ = "mart_abc_xyz_classification"
    __table_args__ = (
        Index("ix_mart_abc_wh_cell", "warehouse_id", "matrix_cell"),
        {"schema": "analytics"},
    )

    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    usage_qty_90d: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    usage_value_90d: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    cumulative_value_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    weekly_demand_mean: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("0"))
    weekly_demand_cv: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    abc_class: Mapped[str] = mapped_column(String(1), nullable=False)
    xyz_class: Mapped[str] = mapped_column(String(1), nullable=False)
    matrix_cell: Mapped[str] = mapped_column(String(2), nullable=False)
    is_new_sku: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MartAgingDeadStock(Base):
    """Curated aging brackets, dead stock flags, and expiry-before-sellout waste mart."""

    __tablename__ = "mart_aging_dead_stock"
    __table_args__ = (
        Index("ix_mart_aging_wh_flag", "warehouse_id", "status_flag"),
        {"schema": "analytics"},
    )

    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    qty_0_30: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    qty_31_60: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    qty_61_90: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    qty_91_180: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    qty_180_plus: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    total_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    total_value_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    max_age_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    days_since_last_outbound: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status_flag: Mapped[str] = mapped_column(String(32), nullable=False, default="HEALTHY")
    projected_expiry_waste_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    projected_expiry_waste_vnd: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))


class DataQualityResult(UUIDPrimaryKeyMixin, Base):
    """Automated 8-check Data Quality verification log."""

    __tablename__ = "data_quality_results"
    __table_args__ = (
        CheckConstraint("severity IN ('CRITICAL','HIGH','WARNING','INFO')", name="dq_severity_enum"),
        CheckConstraint("status IN ('PASS','WARN','FAIL')", name="dq_status_enum"),
        Index("ix_dq_results_checked", "checked_at", "check_name"),
        {"schema": "analytics"},
    )

    run_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    check_name: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    expected_metric: Mapped[str | None] = mapped_column(String(120), nullable=True)
    actual_metric: Mapped[str | None] = mapped_column(String(120), nullable=True)
    discrepancy_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sample_details_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

