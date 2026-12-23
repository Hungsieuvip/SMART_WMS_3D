"""Milestone M2: Inventory Intelligence Policies, Demand Forecasts, Job Runs & `analytics.*` Data Layer.

Revision ID: 20261207_04
Revises: 20261206_03
Create Date: 2026-12-07 00:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261207_04"
down_revision = "20261206_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Create dedicated analytical schema `analytics` (+ read-only BI role if permitted)
    # ------------------------------------------------------------------
    op.execute("CREATE SCHEMA IF NOT EXISTS analytics;")
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wms_analytics_ro') THEN
                CREATE ROLE wms_analytics_ro NOLOGIN;
            END IF;
            GRANT USAGE ON SCHEMA analytics TO wms_analytics_ro;
        EXCEPTION
            WHEN insufficient_privilege THEN
                NULL;
        END $$;
        """
    )

    # ------------------------------------------------------------------
    # 2. Extend public.products with M2 Inventory Intelligence defaults
    # ------------------------------------------------------------------
    op.add_column("products", sa.Column("xyz_class", sa.String(length=1), nullable=False, server_default=sa.text("'Y'")))
    op.add_column(
        "products",
        sa.Column("standard_cost", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("products", sa.Column("shelf_life_days", sa.Integer(), nullable=True))
    op.add_column(
        "products",
        sa.Column("min_outbound_shelf_life_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "products",
        sa.Column("slow_moving_days", sa.Integer(), nullable=False, server_default=sa.text("90")),
    )
    op.add_column(
        "products",
        sa.Column("dead_stock_days", sa.Integer(), nullable=False, server_default=sa.text("180")),
    )
    op.add_column(
        "products",
        sa.Column("abc_override_locked", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
    )
    op.add_column("products", sa.Column("abc_xyz_updated_at", sa.DateTime(timezone=True), nullable=True))

    op.create_check_constraint("ck_products_xyz_class_enum", "products", "xyz_class IN ('X','Y','Z')")
    op.create_check_constraint("ck_products_standard_cost_non_negative", "products", "standard_cost >= 0")
    op.create_check_constraint(
        "ck_products_shelf_life_positive", "products", "shelf_life_days IS NULL OR shelf_life_days > 0"
    )
    op.create_check_constraint(
        "ck_products_min_outbound_shelf_life_non_negative", "products", "min_outbound_shelf_life_days >= 0"
    )
    op.create_check_constraint("ck_products_slow_moving_days_positive", "products", "slow_moving_days > 0")
    op.create_check_constraint("ck_products_dead_stock_ge_slow_moving", "products", "dead_stock_days >= slow_moving_days")

    # Backfill standard_cost from latest batch unit_cost for existing products
    op.execute(
        """
        UPDATE products p
        SET standard_cost = sub.unit_cost
        FROM (
            SELECT DISTINCT ON (product_id) product_id, unit_cost
            FROM batches
            WHERE unit_cost > 0
            ORDER BY product_id, received_at DESC
        ) sub
        WHERE p.id = sub.product_id AND p.standard_cost = 0;
        """
    )

    # ------------------------------------------------------------------
    # 3. Create 3 new operational (public.*) tables
    # ------------------------------------------------------------------
    op.create_table(
        "product_warehouse_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("abc_class", sa.String(length=1), nullable=False, server_default=sa.text("'B'")),
        sa.Column("xyz_class", sa.String(length=1), nullable=False, server_default=sa.text("'Y'")),
        sa.Column("abc_override_locked", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("target_service_level", sa.Numeric(4, 3), nullable=False, server_default=sa.text("0.950")),
        sa.Column("lead_time_days", sa.Integer(), nullable=False, server_default=sa.text("7")),
        sa.Column("lead_time_stddev_days", sa.Numeric(6, 2), nullable=False, server_default=sa.text("1.00")),
        sa.Column("safety_stock_computed", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("safety_stock_override", sa.Numeric(14, 3), nullable=True),
        sa.Column("rop_computed", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("rop_override", sa.Numeric(14, 3), nullable=True),
        sa.Column("min_stock_level", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("max_stock_level", sa.Numeric(14, 3), nullable=True),
        sa.Column("moq", sa.Numeric(14, 3), nullable=False, server_default=sa.text("1")),
        sa.Column("order_multiple", sa.Numeric(14, 3), nullable=False, server_default=sa.text("1")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("warehouse_id", "product_id", name="uq_product_wh_policy"),
        sa.CheckConstraint("abc_class IN ('A','B','C')", name="ck_product_warehouse_policies_abc_class_enum"),
        sa.CheckConstraint("xyz_class IN ('X','Y','Z')", name="ck_product_warehouse_policies_xyz_class_enum"),
        sa.CheckConstraint(
            "target_service_level > 0.500 AND target_service_level < 1.000",
            name="ck_product_warehouse_policies_target_service_level_range",
        ),
        sa.CheckConstraint("lead_time_days >= 0", name="ck_product_warehouse_policies_lead_time_non_negative"),
        sa.CheckConstraint("lead_time_stddev_days >= 0", name="ck_product_warehouse_policies_lead_time_stddev_non_negative"),
        sa.CheckConstraint("safety_stock_computed >= 0", name="ck_product_warehouse_policies_ss_computed_non_negative"),
        sa.CheckConstraint(
            "safety_stock_override IS NULL OR safety_stock_override >= 0",
            name="ck_product_warehouse_policies_ss_override_non_negative",
        ),
        sa.CheckConstraint("rop_computed >= 0", name="ck_product_warehouse_policies_rop_computed_non_negative"),
        sa.CheckConstraint("rop_override IS NULL OR rop_override >= 0", name="ck_product_warehouse_policies_rop_override_non_negative"),
        sa.CheckConstraint("min_stock_level >= 0", name="ck_product_warehouse_policies_min_stock_non_negative"),
        sa.CheckConstraint(
            "max_stock_level IS NULL OR max_stock_level >= min_stock_level",
            name="ck_product_warehouse_policies_max_ge_min_stock",
        ),
        sa.CheckConstraint("moq > 0", name="ck_product_warehouse_policies_moq_positive"),
        sa.CheckConstraint("order_multiple > 0", name="ck_product_warehouse_policies_order_multiple_positive"),
    )
    op.create_index(
        "ix_product_wh_policies_wh_abc",
        "product_warehouse_policies",
        ["warehouse_id", "abc_class", "xyz_class"],
    )
    op.execute(
        """
        CREATE TRIGGER trg_product_warehouse_policies_set_updated_at
        BEFORE UPDATE ON product_warehouse_policies
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "demand_forecasts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("forecast_date", sa.Date(), nullable=False),
        sa.Column("method", sa.String(length=24), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("forecasted_daily_demand", sa.Numeric(14, 4), nullable=False, server_default=sa.text("0")),
        sa.Column("forecast_total_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("demand_stddev", sa.Numeric(14, 4), nullable=False, server_default=sa.text("0")),
        sa.Column("backtest_wape_pct", sa.Numeric(7, 2), nullable=True),
        sa.Column("backtest_bias_pct", sa.Numeric(7, 2), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("warehouse_id", "product_id", "forecast_date", "horizon_days", name="uq_demand_forecast_wh_prod_date"),
        sa.CheckConstraint("method IN ('EWMA','HOLT_LINEAR','CROSTON_SBA')", name="ck_demand_forecasts_method_enum"),
        sa.CheckConstraint("window_days > 0", name="ck_demand_forecasts_window_days_positive"),
        sa.CheckConstraint("horizon_days > 0", name="ck_demand_forecasts_horizon_days_positive"),
    )
    op.create_index("ix_demand_forecasts_date", "demand_forecasts", ["forecast_date", "warehouse_id"])

    op.create_table(
        "job_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("job_name", sa.String(length=80), nullable=False),
        sa.Column("worker_id", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("records_processed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("metrics_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('RUNNING','SUCCESS','FAILED','SKIPPED_LOCKED')", name="ck_job_runs_status_enum"),
    )
    op.create_index("ix_job_runs_name_started", "job_runs", ["job_name", "started_at"])

    # ------------------------------------------------------------------
    # 4. Create 11 analytical tables inside `analytics` schema
    # ------------------------------------------------------------------
    op.create_table(
        "dim_date",
        sa.Column("date_key", sa.Date(), primary_key=True),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("quarter", sa.SmallInteger(), nullable=False),
        sa.Column("month", sa.SmallInteger(), nullable=False),
        sa.Column("week_of_year", sa.SmallInteger(), nullable=False),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column("is_weekend", sa.Boolean(), nullable=False),
        sa.Column("fiscal_period", sa.String(length=12), nullable=False),
        schema="analytics",
    )
    # Pre-populate calendar dimension 2024-01-01 .. 2035-12-31
    op.execute(
        """
        INSERT INTO analytics.dim_date
            (date_key, year, quarter, month, week_of_year, day_of_week, is_weekend, fiscal_period)
        SELECT
            d::date AS date_key,
            EXTRACT(YEAR FROM d)::smallint AS year,
            EXTRACT(QUARTER FROM d)::smallint AS quarter,
            EXTRACT(MONTH FROM d)::smallint AS month,
            EXTRACT(WEEK FROM d)::smallint AS week_of_year,
            EXTRACT(ISODOW FROM d)::smallint AS day_of_week,
            (EXTRACT(ISODOW FROM d) IN (6, 7)) AS is_weekend,
            TO_CHAR(d, 'YYYY-MM') AS fiscal_period
        FROM generate_series('2024-01-01'::date, '2035-12-31'::date, interval '1 day') AS d
        ON CONFLICT (date_key) DO NOTHING;
        """
    )

    op.create_table(
        "etl_watermarks",
        sa.Column("pipeline_name", sa.String(length=80), primary_key=True),
        sa.Column("last_sequence_no", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_snapshot_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'IDLE'")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="analytics",
    )

    op.create_table(
        "fact_inventory_movements",
        sa.Column("source_event_seq", sa.BigInteger(), primary_key=True),
        sa.Column("leg_no", sa.SmallInteger(), primary_key=True, server_default=sa.text("1")),
        sa.Column("movement_date", sa.Date(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bin_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("movement_type", sa.String(length=32), nullable=False),
        sa.Column("signed_physical_qty", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("value_delta_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("reference_type", sa.String(length=40), nullable=True),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema="analytics",
    )
    op.create_index("ix_fact_mov_wh_date", "fact_inventory_movements", ["warehouse_id", "movement_date"], schema="analytics")
    op.create_index("ix_fact_mov_prod_date", "fact_inventory_movements", ["product_id", "movement_date"], schema="analytics")
    op.create_index("ix_fact_mov_batch_time", "fact_inventory_movements", ["batch_id", "occurred_at"], schema="analytics")

    op.create_table(
        "fact_inventory_daily_snapshot",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("batch_status", sa.String(length=24), primary_key=True),
        sa.Column("qty_on_hand", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("qty_reserved", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("qty_quarantined", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("qty_available", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("inventory_value_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("occupied_bins", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("avg_age_days", sa.Numeric(8, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("expiring_30d_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("expiring_30d_value_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("expired_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("expired_value_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        schema="analytics",
    )
    op.create_index("ix_fact_snap_wh_date", "fact_inventory_daily_snapshot", ["warehouse_id", "snapshot_date"], schema="analytics")
    op.create_index("ix_fact_snap_prod_date", "fact_inventory_daily_snapshot", ["product_id", "snapshot_date"], schema="analytics")

    op.create_table(
        "fact_batch_lifecycle",
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("qc_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_putaway_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_pick_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("depleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dock_to_stock_hours", sa.Numeric(10, 2), nullable=True),
        sa.Column("qc_turnaround_hours", sa.Numeric(10, 2), nullable=True),
        sa.Column("dwell_days", sa.Numeric(10, 2), nullable=True),
        sa.Column("initial_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("dispatched_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("wasted_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("waste_value_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("recalled_flag", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("fefo_compliant_flag", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        schema="analytics",
    )
    op.create_index("ix_fact_batch_wh_prod", "fact_batch_lifecycle", ["warehouse_id", "product_id"], schema="analytics")

    op.create_table(
        "fact_order_fulfillment",
        sa.Column("outbound_order_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("dispatched_date", sa.Date(), nullable=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sales_order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("order_status", sa.String(length=24), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default=sa.text("'NORMAL'")),
        sa.Column("lines_requested", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("lines_filled_in_full", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("units_requested", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("units_picked", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("units_short", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("on_time_flag", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("in_full_flag", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("otif_flag", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("order_cycle_hours", sa.Numeric(10, 2), nullable=True),
        sa.Column("pick_duration_minutes", sa.Numeric(10, 2), nullable=True),
        sa.Column("order_value_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        schema="analytics",
    )
    op.create_index("ix_fact_fulfill_wh_date", "fact_order_fulfillment", ["warehouse_id", "order_date"], schema="analytics")

    op.create_table(
        "fact_receiving_qc",
        sa.Column("inbound_order_item_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("inbound_order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expected_date", sa.Date(), nullable=False),
        sa.Column("received_date", sa.Date(), nullable=True),
        sa.Column("putaway_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expected_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("received_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("accepted_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("rejected_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("on_time_flag", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("in_full_flag", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("dock_to_stock_hours", sa.Numeric(10, 2), nullable=True),
        sa.Column("lead_time_days", sa.Numeric(8, 2), nullable=True),
        schema="analytics",
    )
    op.create_index("ix_fact_recv_wh_date", "fact_receiving_qc", ["warehouse_id", "received_date"], schema="analytics")
    op.create_index("ix_fact_recv_sup_date", "fact_receiving_qc", ["supplier_id", "received_date"], schema="analytics")

    op.create_table(
        "fact_daily_warehouse_kpis",
        sa.Column("kpi_date", sa.Date(), primary_key=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("total_on_hand", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("total_available", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("total_value_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("occupancy_pct", sa.Numeric(6, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("inbound_units", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("outbound_units", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("otif_pct", sa.Numeric(6, 2), nullable=True),
        sa.Column("line_fill_rate_pct", sa.Numeric(6, 2), nullable=True),
        sa.Column("qc_pass_rate_pct", sa.Numeric(6, 2), nullable=True),
        sa.Column("ira_exact_pct", sa.Numeric(6, 2), nullable=True),
        sa.Column("ira_tolerance_pct", sa.Numeric(6, 2), nullable=True),
        sa.Column("picks_completed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("picks_per_hour", sa.Numeric(8, 2), nullable=True),
        sa.Column("avg_dock_to_stock_hours", sa.Numeric(8, 2), nullable=True),
        sa.Column("turnover_annualized", sa.Numeric(8, 2), nullable=True),
        sa.Column("dio_days", sa.Numeric(8, 2), nullable=True),
        sa.Column("expiry_exposure_30d_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("expiry_waste_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("open_critical_alerts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        schema="analytics",
    )
    op.create_index("ix_fact_kpi_date", "fact_daily_warehouse_kpis", ["kpi_date"], schema="analytics")

    op.create_table(
        "mart_abc_xyz_classification",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("usage_qty_90d", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("usage_value_90d", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("cumulative_value_pct", sa.Numeric(6, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("weekly_demand_mean", sa.Numeric(14, 4), nullable=False, server_default=sa.text("0")),
        sa.Column("weekly_demand_cv", sa.Numeric(8, 4), nullable=True),
        sa.Column("abc_class", sa.String(length=1), nullable=False),
        sa.Column("xyz_class", sa.String(length=1), nullable=False),
        sa.Column("matrix_cell", sa.String(length=2), nullable=False),
        sa.Column("is_new_sku", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        schema="analytics",
    )
    op.create_index("ix_mart_abc_wh_cell", "mart_abc_xyz_classification", ["warehouse_id", "matrix_cell"], schema="analytics")

    op.create_table(
        "mart_aging_dead_stock",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("qty_0_30", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("qty_31_60", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("qty_61_90", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("qty_91_180", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("qty_180_plus", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("total_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("total_value_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("max_age_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("days_since_last_outbound", sa.Integer(), nullable=True),
        sa.Column("status_flag", sa.String(length=32), nullable=False, server_default=sa.text("'HEALTHY'")),
        sa.Column("projected_expiry_waste_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("projected_expiry_waste_vnd", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0")),
        schema="analytics",
    )
    op.create_index("ix_mart_aging_wh_flag", "mart_aging_dead_stock", ["warehouse_id", "status_flag"], schema="analytics")

    op.create_table(
        "data_quality_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("check_name", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expected_metric", sa.String(length=120), nullable=True),
        sa.Column("actual_metric", sa.String(length=120), nullable=True),
        sa.Column("discrepancy_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("sample_details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("severity IN ('CRITICAL','HIGH','WARNING','INFO')", name="ck_data_quality_results_dq_severity_enum"),
        sa.CheckConstraint("status IN ('PASS','WARN','FAIL')", name="ck_data_quality_results_dq_status_enum"),
        schema="analytics",
    )
    op.create_index("ix_dq_results_checked", "data_quality_results", ["checked_at", "check_name"], schema="analytics")

    # Grant read-only SELECT on analytics schema tables to wms_analytics_ro when permitted
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wms_analytics_ro') THEN
                GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO wms_analytics_ro;
                ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT ON TABLES TO wms_analytics_ro;
            END IF;
        EXCEPTION
            WHEN insufficient_privilege THEN
                NULL;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS analytics CASCADE;")

    op.drop_index("ix_job_runs_name_started", table_name="job_runs")
    op.drop_table("job_runs")

    op.drop_index("ix_demand_forecasts_date", table_name="demand_forecasts")
    op.drop_table("demand_forecasts")

    op.execute("DROP TRIGGER IF EXISTS trg_product_warehouse_policies_set_updated_at ON product_warehouse_policies;")
    op.drop_index("ix_product_wh_policies_wh_abc", table_name="product_warehouse_policies")
    op.drop_table("product_warehouse_policies")

    op.drop_constraint("ck_products_dead_stock_ge_slow_moving", "products", type_="check")
    op.drop_constraint("ck_products_slow_moving_days_positive", "products", type_="check")
    op.drop_constraint("ck_products_min_outbound_shelf_life_non_negative", "products", type_="check")
    op.drop_constraint("ck_products_shelf_life_positive", "products", type_="check")
    op.drop_constraint("ck_products_standard_cost_non_negative", "products", type_="check")
    op.drop_constraint("ck_products_xyz_class_enum", "products", type_="check")

    op.drop_column("products", "abc_xyz_updated_at")
    op.drop_column("products", "abc_override_locked")
    op.drop_column("products", "dead_stock_days")
    op.drop_column("products", "slow_moving_days")
    op.drop_column("products", "min_outbound_shelf_life_days")
    op.drop_column("products", "shelf_life_days")
    op.drop_column("products", "standard_cost")
    op.drop_column("products", "xyz_class")

