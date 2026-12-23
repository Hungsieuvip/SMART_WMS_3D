"""Milestone M3: Procurement (PR/PO/ASN/Scorecards) & Workflow Automation (Approvals, Exceptions, SLA, Reports).

Revision ID: 20261208_05
Revises: 20261207_04
Create Date: 2026-12-08 00:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261208_05"
down_revision = "20261207_04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Procurement & Supplier Evaluation Tables (7 operational tables)
    # ------------------------------------------------------------------
    op.create_table(
        "supplier_products",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_sku", sa.String(length=64), nullable=True),
        sa.Column("unit_price", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("moq", sa.Numeric(14, 3), nullable=False, server_default=sa.text("1")),
        sa.Column("order_multiple", sa.Numeric(14, 3), nullable=False, server_default=sa.text("1")),
        sa.Column("lead_time_days", sa.Integer(), nullable=False, server_default=sa.text("7")),
        sa.Column("is_preferred", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("supplier_id", "product_id", name="uq_supplier_product"),
        sa.CheckConstraint("unit_price >= 0", name="ck_supplier_products_unit_price_non_negative"),
        sa.CheckConstraint("moq > 0", name="ck_supplier_products_moq_positive"),
        sa.CheckConstraint("order_multiple > 0", name="ck_supplier_products_order_multiple_positive"),
        sa.CheckConstraint("lead_time_days >= 0", name="ck_supplier_products_lead_time_non_negative"),
    )
    op.create_index("ix_supplier_products_product_pref", "supplier_products", ["product_id", "is_preferred", "is_active"])
    op.execute(
        """
        CREATE TRIGGER trg_supplier_products_set_updated_at
        BEFORE UPDATE ON supplier_products
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "purchase_requisitions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("pr_code", sa.String(length=40), nullable=False, unique=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False, server_default=sa.text("'MANUAL'")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'DRAFT'")),
        sa.Column("needed_by", sa.Date(), nullable=False),
        sa.Column("total_est_vnd", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("source_type IN ('MANUAL','REPLENISHMENT')", name="ck_purchase_requisitions_source_type_enum"),
        sa.CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','APPROVED','CONVERTED','REJECTED','CANCELLED')",
            name="ck_purchase_requisitions_status_enum",
        ),
        sa.CheckConstraint("total_est_vnd >= 0", name="ck_purchase_requisitions_total_est_non_negative"),
    )
    op.create_index(
        "ix_pr_wh_status_created",
        "purchase_requisitions",
        ["warehouse_id", "status", sa.text("created_at DESC")],
    )
    op.execute(
        """
        CREATE TRIGGER trg_purchase_requisitions_set_updated_at
        BEFORE UPDATE ON purchase_requisitions
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "purchase_requisition_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("pr_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("purchase_requisitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("preferred_supplier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("requested_qty", sa.Numeric(14, 3), nullable=False),
        sa.Column("est_unit_price", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.CheckConstraint("requested_qty > 0", name="ck_purchase_requisition_items_requested_qty_positive"),
        sa.CheckConstraint("est_unit_price >= 0", name="ck_purchase_requisition_items_est_unit_price_non_negative"),
    )
    op.create_index("ix_pr_items_pr", "purchase_requisition_items", ["pr_id"])
    op.create_index("ix_pr_items_product", "purchase_requisition_items", ["product_id"])

    op.create_table(
        "purchase_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("po_code", sa.String(length=40), nullable=False, unique=True),
        sa.Column("pr_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("purchase_requisitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'DRAFT'")),
        sa.Column("expected_delivery_date", sa.Date(), nullable=False),
        sa.Column("total_amount", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('DRAFT','APPROVED','SENT','PARTIALLY_RECEIVED','RECEIVED','CLOSED','CANCELLED')",
            name="ck_purchase_orders_status_enum",
        ),
        sa.CheckConstraint("total_amount >= 0", name="ck_purchase_orders_total_amount_non_negative"),
    )
    op.create_index("ix_po_wh_status_eta", "purchase_orders", ["warehouse_id", "status", "expected_delivery_date"])
    op.create_index("ix_po_supplier", "purchase_orders", ["supplier_id", "status"])
    op.execute(
        """
        CREATE TRIGGER trg_purchase_orders_set_updated_at
        BEFORE UPDATE ON purchase_orders
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "purchase_order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("po_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("ordered_qty", sa.Numeric(14, 3), nullable=False),
        sa.Column("received_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("cancelled_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("unit_price", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.CheckConstraint("ordered_qty > 0", name="ck_purchase_order_items_ordered_qty_positive"),
        sa.CheckConstraint("received_qty >= 0", name="ck_purchase_order_items_received_qty_non_negative"),
        sa.CheckConstraint("cancelled_qty >= 0", name="ck_purchase_order_items_cancelled_qty_non_negative"),
        sa.CheckConstraint("unit_price >= 0", name="ck_purchase_order_items_unit_price_non_negative"),
    )
    op.create_index("ix_po_items_po_prod", "purchase_order_items", ["po_id", "product_id"])

    # Extend existing inbound_orders & inbound_order_items (nullable = 100% backward compatible)
    op.add_column(
        "inbound_orders",
        sa.Column(
            "purchase_order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("purchase_orders.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column("inbound_orders", sa.Column("asn_number", sa.String(length=64), nullable=True))
    op.add_column("inbound_orders", sa.Column("carrier_name", sa.String(length=120), nullable=True))
    op.add_column("inbound_orders", sa.Column("vehicle_plate", sa.String(length=32), nullable=True))
    op.add_column("inbound_orders", sa.Column("bol_number", sa.String(length=64), nullable=True))
    op.create_index(
        "ix_inbound_orders_po",
        "inbound_orders",
        ["purchase_order_id"],
        postgresql_where=sa.text("purchase_order_id IS NOT NULL"),
    )

    op.add_column(
        "inbound_order_items",
        sa.Column(
            "purchase_order_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("purchase_order_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_inbound_items_po_item",
        "inbound_order_items",
        ["purchase_order_item_id"],
        postgresql_where=sa.text("purchase_order_item_id IS NOT NULL"),
    )

    op.create_table(
        "supplier_scorecards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("total_orders", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("on_time_delivery_pct", sa.Numeric(5, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("fill_rate_pct", sa.Numeric(5, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("qc_pass_rate_pct", sa.Numeric(5, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("avg_lead_time_days", sa.Numeric(6, 2), nullable=True),
        sa.Column("lead_time_stddev_days", sa.Numeric(6, 2), nullable=True),
        sa.Column("recall_incidents", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("composite_score", sa.Numeric(5, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("tier", sa.String(length=20), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("supplier_id", "period_start", "period_end", name="uq_supplier_scorecard_period"),
        sa.CheckConstraint("composite_score >= 0 AND composite_score <= 100", name="ck_supplier_scorecards_composite_score_range"),
        sa.CheckConstraint("tier IN ('A','B','C','WATCHLIST','INSUFFICIENT_DATA')", name="ck_supplier_scorecards_tier_enum"),
    )
    op.create_index("ix_supplier_scorecards_period", "supplier_scorecards", ["period_end", "tier"])

    op.create_table(
        "replenishment_suggestions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("available_qty", sa.Numeric(14, 3), nullable=False),
        sa.Column("in_flight_po_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("dynamic_rop", sa.Numeric(14, 3), nullable=False),
        sa.Column("recommended_qty", sa.Numeric(14, 3), nullable=False),
        sa.Column("urgency", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'OPEN'")),
        sa.Column("pr_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("purchase_requisitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("recommended_qty > 0", name="ck_replenishment_suggestions_recommended_qty_positive"),
        sa.CheckConstraint("urgency IN ('CRITICAL','HIGH','MEDIUM')", name="ck_replenishment_suggestions_urgency_enum"),
        sa.CheckConstraint(
            "status IN ('OPEN','CONVERTED_TO_PR','DISMISSED','EXPIRED')",
            name="ck_replenishment_suggestions_status_enum",
        ),
    )
    op.create_index(
        "ix_replenishment_open",
        "replenishment_suggestions",
        ["warehouse_id", "status", "urgency"],
        postgresql_where=sa.text("status = 'OPEN'"),
    )

    # ------------------------------------------------------------------
    # 2. Workflow Automation, Exceptions, SLA, Outbox & Scheduled Reports (9 tables)
    # ------------------------------------------------------------------
    op.create_table(
        "approval_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("min_amount_vnd", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("max_amount_vnd", sa.Numeric(15, 2), nullable=True),
        sa.Column("required_levels_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("auto_approve_below_min", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("priority", sa.Integer(), nullable=False, server_default=sa.text("100")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "entity_type IN ('PURCHASE_REQUISITION','PURCHASE_ORDER','INVENTORY_ADJUSTMENT','STOCK_TRANSFER','BATCH_RECALL','OUTBOUND_ORDER')",
            name="ck_approval_rules_entity_type_enum",
        ),
        sa.CheckConstraint("min_amount_vnd >= 0", name="ck_approval_rules_min_amount_non_negative"),
        sa.CheckConstraint(
            "max_amount_vnd IS NULL OR max_amount_vnd >= min_amount_vnd",
            name="ck_approval_rules_max_ge_min_amount",
        ),
    )
    op.create_index("ix_approval_rules_entity_active", "approval_rules", ["entity_type", "is_active", "priority"])
    op.execute(
        """
        CREATE TRIGGER trg_approval_rules_set_updated_at
        BEFORE UPDATE ON approval_rules
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "approval_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_code", sa.String(length=64), nullable=False),
        sa.Column("rule_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("approval_rules.id", ondelete="SET NULL"), nullable=True),
        sa.Column("current_level", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("total_levels", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("status", sa.String(length=20), nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("amount_vnd", sa.Numeric(15, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "entity_type IN ('PURCHASE_REQUISITION','PURCHASE_ORDER','INVENTORY_ADJUSTMENT','STOCK_TRANSFER','BATCH_RECALL','OUTBOUND_ORDER')",
            name="ck_approval_requests_entity_type_enum",
        ),
        sa.CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','CANCELLED')", name="ck_approval_requests_status_enum"),
        sa.CheckConstraint("current_level >= 1", name="ck_approval_requests_current_level_positive"),
        sa.CheckConstraint("total_levels >= 1", name="ck_approval_requests_total_levels_positive"),
        sa.CheckConstraint("amount_vnd >= 0", name="ck_approval_requests_amount_non_negative"),
    )
    op.create_index("ix_approval_requests_entity", "approval_requests", ["entity_type", "entity_id"])
    op.create_index("ix_approval_requests_status", "approval_requests", ["status", sa.text("created_at DESC")])
    op.execute(
        """
        CREATE TRIGGER trg_approval_requests_set_updated_at
        BEFORE UPDATE ON approval_requests
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "approval_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("approval_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_level", sa.Integer(), nullable=False),
        sa.Column("required_role_code", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("request_id", "step_level", name="uq_approval_step_level"),
        sa.CheckConstraint("step_level >= 1", name="ck_approval_steps_step_level_positive"),
        sa.CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','SKIPPED')", name="ck_approval_steps_status_enum"),
    )
    op.create_index("ix_approval_steps_role_status", "approval_steps", ["required_role_code", "status"])

    op.create_table(
        "operational_exceptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("exception_code", sa.String(length=40), nullable=False, unique=True),
        sa.Column("exception_type", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default=sa.text("'HIGH'")),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("bin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouse_bins.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reference_type", sa.String(length=40), nullable=False),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("affected_qty", sa.Numeric(14, 3), nullable=False, server_default=sa.text("0")),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default=sa.text("'OPEN'")),
        sa.Column("disposition", sa.String(length=24), nullable=True),
        sa.Column("assigned_to", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "exception_type IN ('SHORT_PICK','QC_FAIL','TRANSFER_VARIANCE','OVER_RECEIPT','EXPIRED_STOCK','SCAN_MISMATCH')",
            name="ck_operational_exceptions_exception_type_enum",
        ),
        sa.CheckConstraint("severity IN ('LOW','MEDIUM','HIGH','CRITICAL')", name="ck_operational_exceptions_severity_enum"),
        sa.CheckConstraint("status IN ('OPEN','IN_REVIEW','RESOLVED','CLOSED')", name="ck_operational_exceptions_status_enum"),
        sa.CheckConstraint(
            "disposition IS NULL OR disposition IN ('REALLOCATE','SCRAP','RETURN_TO_VENDOR','REWORK','WRITE_OFF','RECOUNT')",
            name="ck_operational_exceptions_disposition_enum",
        ),
    )
    op.create_index("ix_exceptions_wh_status", "operational_exceptions", ["warehouse_id", "status", "severity"])
    op.create_index("ix_exceptions_ref", "operational_exceptions", ["reference_type", "reference_id"])
    op.execute(
        """
        CREATE TRIGGER trg_operational_exceptions_set_updated_at
        BEFORE UPDATE ON operational_exceptions
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "sla_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("trigger_status", sa.String(length=32), nullable=False),
        sa.Column("target_minutes", sa.Integer(), nullable=False),
        sa.Column("warning_minutes", sa.Integer(), nullable=False),
        sa.Column("escalation_chain_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("entity_type", "trigger_status", name="uq_sla_policy_entity_status"),
        sa.CheckConstraint(
            "entity_type IN ('INBOUND_PUTAWAY','QC_INSPECTION','OUTBOUND_DISPATCH','RECALL_CONTAINMENT','APPROVAL_REQUEST')",
            name="ck_sla_policies_entity_type_enum",
        ),
        sa.CheckConstraint("target_minutes > 0", name="ck_sla_policies_target_minutes_positive"),
        sa.CheckConstraint("warning_minutes > 0 AND warning_minutes <= target_minutes", name="ck_sla_policies_warning_le_target"),
    )
    op.execute(
        """
        CREATE TRIGGER trg_sla_policies_set_updated_at
        BEFORE UPDATE ON sla_policies
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "sla_instances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("policy_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sla_policies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_code", sa.String(length=64), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("warning_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default=sa.text("'ON_TRACK'")),
        sa.Column("escalation_level", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("policy_id", "entity_id", name="uq_sla_instance_policy_entity"),
        sa.CheckConstraint("status IN ('ON_TRACK','AT_RISK','BREACHED','MET')", name="ck_sla_instances_status_enum"),
        sa.CheckConstraint("escalation_level >= 0", name="ck_sla_instances_escalation_level_non_negative"),
    )
    op.create_index("ix_sla_instances_status_due", "sla_instances", ["status", "due_at"])
    op.create_index("ix_sla_instances_wh_status", "sla_instances", ["warehouse_id", "status"])

    op.create_table(
        "notification_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("channel", sa.String(length=16), nullable=False, server_default=sa.text("'IN_APP'")),
        sa.Column("recipient_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("recipient_address", sa.String(length=255), nullable=True),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=16), nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("channel IN ('IN_APP','EMAIL','WEBHOOK')", name="ck_notification_outbox_channel_enum"),
        sa.CheckConstraint("status IN ('PENDING','SENT','FAILED')", name="ck_notification_outbox_status_enum"),
        sa.CheckConstraint("retry_count >= 0", name="ck_notification_outbox_retry_count_non_negative"),
    )
    op.create_index(
        "ix_outbox_pending_retry",
        "notification_outbox",
        ["status", "next_retry_at"],
        postgresql_where=sa.text("status = 'PENDING'"),
    )

    op.create_table(
        "scheduled_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("report_type", sa.String(length=40), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False, server_default=sa.text("'xlsx'")),
        sa.Column("filters_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("cron_expression", sa.String(length=64), nullable=False, server_default=sa.text("'0 7 * * 1'")),
        sa.Column("recipient_emails_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "report_type IN ('BC01_INVENTORY_SUMMARY','BC02_EXPIRY_RISK','BC03_MOVEMENT_LEDGER','BC04_SUPPLIER_PERFORMANCE','BC05_SPACE_UTILIZATION','BC06_RECALL_TRACEABILITY')",
            name="ck_scheduled_reports_report_type_enum",
        ),
        sa.CheckConstraint("format IN ('xlsx','pdf')", name="ck_scheduled_reports_format_enum"),
    )
    op.create_index("ix_scheduled_reports_active_next", "scheduled_reports", ["is_active", "next_run_at"])
    op.execute(
        """
        CREATE TRIGGER trg_scheduled_reports_set_updated_at
        BEFORE UPDATE ON scheduled_reports
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    op.create_table(
        "scheduled_report_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("scheduled_report_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("scheduled_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default=sa.text("'RUNNING'")),
        sa.Column("file_name", sa.String(length=200), nullable=True),
        sa.Column("file_path", sa.String(length=400), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('RUNNING','SUCCESS','FAILED')", name="ck_scheduled_report_runs_status_enum"),
    )
    op.create_index(
        "ix_scheduled_report_runs_rep_started",
        "scheduled_report_runs",
        ["scheduled_report_id", sa.text("started_at DESC")],
    )


def downgrade() -> None:
    op.drop_table("scheduled_report_runs")
    op.execute("DROP TRIGGER IF EXISTS trg_scheduled_reports_set_updated_at ON scheduled_reports;")
    op.drop_table("scheduled_reports")
    op.drop_table("notification_outbox")
    op.drop_table("sla_instances")
    op.execute("DROP TRIGGER IF EXISTS trg_sla_policies_set_updated_at ON sla_policies;")
    op.drop_table("sla_policies")
    op.execute("DROP TRIGGER IF EXISTS trg_operational_exceptions_set_updated_at ON operational_exceptions;")
    op.drop_table("operational_exceptions")
    op.drop_table("approval_steps")
    op.execute("DROP TRIGGER IF EXISTS trg_approval_requests_set_updated_at ON approval_requests;")
    op.drop_table("approval_requests")
    op.execute("DROP TRIGGER IF EXISTS trg_approval_rules_set_updated_at ON approval_rules;")
    op.drop_table("approval_rules")

    op.drop_table("replenishment_suggestions")
    op.drop_table("supplier_scorecards")

    op.drop_index("ix_inbound_items_po_item", table_name="inbound_order_items")
    op.drop_column("inbound_order_items", "purchase_order_item_id")

    op.drop_index("ix_inbound_orders_po", table_name="inbound_orders")
    op.drop_column("inbound_orders", "bol_number")
    op.drop_column("inbound_orders", "vehicle_plate")
    op.drop_column("inbound_orders", "carrier_name")
    op.drop_column("inbound_orders", "asn_number")
    op.drop_column("inbound_orders", "purchase_order_id")

    op.drop_table("purchase_order_items")
    op.execute("DROP TRIGGER IF EXISTS trg_purchase_orders_set_updated_at ON purchase_orders;")
    op.drop_table("purchase_orders")
    op.drop_table("purchase_requisition_items")
    op.execute("DROP TRIGGER IF EXISTS trg_purchase_requisitions_set_updated_at ON purchase_requisitions;")
    op.drop_table("purchase_requisitions")
    op.execute("DROP TRIGGER IF EXISTS trg_supplier_products_set_updated_at ON supplier_products;")
    op.drop_table("supplier_products")

