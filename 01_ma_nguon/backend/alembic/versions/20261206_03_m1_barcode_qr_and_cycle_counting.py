"""M1: Barcode/QR Location tokens, scan_verifications, and structured cycle counting tables.

Revision ID: 20261206_03
Revises: 20261205_02
Create Date: 2026-12-06 00:00:00+00:00
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "20261206_03"
down_revision: str | None = "20261205_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _compute_bin_qr(secret: bytes, wh_code: str, bin_code: str) -> str:
    digest = hmac.new(secret, f"BIN:{wh_code}:{bin_code}".encode(), hashlib.sha256).hexdigest()
    return f"QR-BIN-{bin_code}-{digest[:16].upper()}"


def upgrade() -> None:
    # 1. Extend warehouse_bins with location_qr_token & barcode
    op.add_column("warehouse_bins", sa.Column("location_qr_token", sa.String(length=128), nullable=True))
    op.add_column("warehouse_bins", sa.Column("barcode", sa.String(length=64), nullable=True))

    # Backfill existing bins deterministically with HMAC-SHA256 Location QR tokens & barcodes
    conn = op.get_bind()
    secret = get_settings().qr_hmac_secret.encode("utf-8")
    existing_bins = conn.execute(
        sa.text(
            "SELECT b.id, b.code, w.code FROM warehouse_bins b "
            "JOIN warehouses w ON w.id = b.warehouse_id"
        )
    ).fetchall()
    for bin_id, bin_code, wh_code in existing_bins:
        token = _compute_bin_qr(secret, str(wh_code), str(bin_code))
        barcode = f"BIN-{bin_code}"[:64]
        conn.execute(
            sa.text(
                "UPDATE warehouse_bins SET location_qr_token = :tok, barcode = :bc WHERE id = :bid"
            ),
            {"tok": token, "bc": barcode, "bid": bin_id},
        )

    op.alter_column("warehouse_bins", "location_qr_token", nullable=False)
    op.create_unique_constraint("uq_warehouse_bins_location_qr_token", "warehouse_bins", ["location_qr_token"])
    op.create_unique_constraint("uq_warehouse_bins_barcode", "warehouse_bins", ["barcode"])

    # 2. Extend operational line tables with verified_by_scan
    for tbl in ("inbound_order_items", "pick_tasks", "stock_transfer_items"):
        op.add_column(
            tbl,
            sa.Column(
                "verified_by_scan",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("FALSE"),
            ),
        )

    # 3. Create scan_verifications (append-only scan audit log)
    op.create_table(
        "scan_verifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation_type", sa.String(length=32), nullable=False),
        sa.Column("reference_type", sa.String(length=40), nullable=True),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("scanned_code", sa.String(length=160), nullable=False),
        sa.Column("resolved_entity_type", sa.String(length=24), nullable=True),
        sa.Column("resolved_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("expected_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("match_result", sa.String(length=24), nullable=False),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("device_type", sa.String(length=24), server_default=sa.text("'WEB_WEDGE'"), nullable=False),
        sa.Column("scanned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "operation_type IN ('RECEIVING','PUTAWAY','PICKING','TRANSFER_OUT','TRANSFER_IN','CYCLE_COUNT','LOOKUP')",
            name="ck_scan_verifications_operation_type_enum",
        ),
        sa.CheckConstraint(
            "resolved_entity_type IS NULL OR resolved_entity_type IN ('PRODUCT','BATCH','BIN','UNKNOWN')",
            name="ck_scan_verifications_resolved_entity_type_enum",
        ),
        sa.CheckConstraint(
            "match_result IN ('MATCH','MISMATCH','INVALID_SIGNATURE','OVERRIDE')",
            name="ck_scan_verifications_match_result_enum",
        ),
        sa.CheckConstraint(
            "device_type IN ('WEB_WEDGE','MOBILE_CAMERA','API')",
            name="ck_scan_verifications_device_type_enum",
        ),
        sa.ForeignKeyConstraint(["warehouse_id"], ["warehouses.id"], name="fk_scan_verifications_wh", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name="fk_scan_verifications_actor", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_scan_verifications"),
    )
    op.create_index(
        "ix_scan_verifications_ref",
        "scan_verifications",
        ["reference_type", "reference_id", sa.literal_column("scanned_at DESC")],
    )
    op.create_index(
        "ix_scan_verifications_wh_time",
        "scan_verifications",
        ["warehouse_id", sa.literal_column("scanned_at DESC")],
    )
    op.create_index(
        "ix_scan_verifications_mismatch",
        "scan_verifications",
        ["warehouse_id", sa.literal_column("scanned_at DESC")],
        postgresql_where=sa.text("match_result IN ('MISMATCH', 'INVALID_SIGNATURE')"),
    )
    # Protect scan_verifications as an immutable compliance log
    op.execute(
        """
        CREATE TRIGGER trg_scan_verifications_immutable
        BEFORE UPDATE OR DELETE ON scan_verifications
        FOR EACH ROW EXECUTE FUNCTION fn_prevent_immutable_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_scan_verifications_no_truncate
        BEFORE TRUNCATE ON scan_verifications
        FOR EACH STATEMENT EXECUTE FUNCTION fn_prevent_immutable_mutation();
        """
    )

    # 4. Create cycle_count_plans
    op.create_table(
        "cycle_count_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("plan_code", sa.String(length=40), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("strategy", sa.String(length=24), nullable=False),
        sa.Column(
            "abc_cadence_days",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{\"A\": 30, \"B\": 60, \"C\": 180}'::jsonb"),
            nullable=False,
        ),
        sa.Column("blind_count", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column("variance_tolerance_pct", sa.Numeric(5, 2), server_default=sa.text("1.00"), nullable=False),
        sa.Column("variance_tolerance_vnd", sa.Numeric(15, 2), server_default=sa.text("500000.00"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "strategy IN ('ABC_ROTATION','ZONE','RANDOM','ZERO_BALANCE','EXCEPTION')",
            name="ck_cycle_count_plans_strategy_enum",
        ),
        sa.CheckConstraint("variance_tolerance_pct >= 0", name="ck_cycle_count_plans_variance_tolerance_pct_non_negative"),
        sa.CheckConstraint("variance_tolerance_vnd >= 0", name="ck_cycle_count_plans_variance_tolerance_vnd_non_negative"),
        sa.ForeignKeyConstraint(["warehouse_id"], ["warehouses.id"], name="fk_cycle_plans_wh", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_cycle_plans_creator", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_cycle_count_plans"),
        sa.UniqueConstraint("plan_code", name="uq_cycle_count_plans_plan_code"),
    )
    op.create_index("ix_cycle_plans_wh_active", "cycle_count_plans", ["warehouse_id", "is_active"])
    op.execute(
        """
        CREATE TRIGGER trg_cycle_count_plans_set_updated_at
        BEFORE UPDATE ON cycle_count_plans
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    # 5. Create cycle_count_sessions
    op.create_table(
        "cycle_count_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("session_code", sa.String(length=40), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), server_default=sa.text("'DRAFT'"), nullable=False),
        sa.Column("blind_count", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column("freeze_bins", sa.Boolean(), server_default=sa.text("FALSE"), nullable=False),
        sa.Column("assigned_to", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('DRAFT','IN_PROGRESS','RECOUNT_REQUIRED','PENDING_APPROVAL','COMPLETED','CANCELLED')",
            name="ck_cycle_count_sessions_status_enum",
        ),
        sa.ForeignKeyConstraint(["plan_id"], ["cycle_count_plans.id"], name="fk_cycle_sessions_plan", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["warehouse_id"], ["warehouses.id"], name="fk_cycle_sessions_wh", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], name="fk_cycle_sessions_assignee", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_cycle_sessions_creator", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], name="fk_cycle_sessions_approver", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_cycle_count_sessions"),
        sa.UniqueConstraint("session_code", name="uq_cycle_count_sessions_session_code"),
    )
    op.create_index(
        "ix_cycle_sessions_wh_status",
        "cycle_count_sessions",
        ["warehouse_id", "status", sa.literal_column("created_at DESC")],
    )
    op.create_index("ix_cycle_sessions_plan", "cycle_count_sessions", ["plan_id"])
    op.execute(
        """
        CREATE TRIGGER trg_cycle_count_sessions_set_updated_at
        BEFORE UPDATE ON cycle_count_sessions
        FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
        """
    )

    # 6. Create cycle_count_lines
    op.create_table(
        "cycle_count_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("system_qty_snapshot", sa.Numeric(14, 3), nullable=False),
        sa.Column("counted_qty", sa.Numeric(14, 3), nullable=True),
        sa.Column("recount_qty", sa.Numeric(14, 3), nullable=True),
        sa.Column("final_counted_qty", sa.Numeric(14, 3), nullable=True),
        sa.Column("variance_qty", sa.Numeric(14, 3), nullable=True),
        sa.Column("variance_value_vnd", sa.Numeric(15, 2), nullable=True),
        sa.Column("status", sa.String(length=24), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("counted_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recounted_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_by_scan", sa.Boolean(), server_default=sa.text("FALSE"), nullable=False),
        sa.Column("adjustment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recounted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("system_qty_snapshot >= 0", name="ck_cycle_count_lines_system_qty_snapshot_non_negative"),
        sa.CheckConstraint("counted_qty IS NULL OR counted_qty >= 0", name="ck_cycle_count_lines_counted_qty_non_negative"),
        sa.CheckConstraint("recount_qty IS NULL OR recount_qty >= 0", name="ck_cycle_count_lines_recount_qty_non_negative"),
        sa.CheckConstraint(
            "final_counted_qty IS NULL OR final_counted_qty >= 0",
            name="ck_cycle_count_lines_final_counted_qty_non_negative",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','MATCHED','RECOUNT_REQUIRED','COUNTED','APPROVED')",
            name="ck_cycle_count_lines_status_enum",
        ),
        sa.ForeignKeyConstraint(["session_id"], ["cycle_count_sessions.id"], name="fk_cycle_lines_session", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bin_id"], ["warehouse_bins.id"], name="fk_cycle_lines_bin", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["batch_id"], ["batches.id"], name="fk_cycle_lines_batch", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_cycle_lines_product", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["counted_by"], ["users.id"], name="fk_cycle_lines_counter", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recounted_by"], ["users.id"], name="fk_cycle_lines_recounter", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["adjustment_id"], ["inventory_adjustments.id"], name="fk_cycle_lines_adjustment", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cycle_count_lines"),
        sa.UniqueConstraint("session_id", "bin_id", "batch_id", name="uq_cycle_line_session_bin_batch"),
    )
    op.create_index("ix_cycle_lines_session_status", "cycle_count_lines", ["session_id", "status"])
    op.create_index("ix_cycle_lines_bin", "cycle_count_lines", ["bin_id"])
    op.create_index("ix_cycle_lines_batch", "cycle_count_lines", ["batch_id"])


def downgrade() -> None:
    op.drop_table("cycle_count_lines")
    op.execute("DROP TRIGGER IF EXISTS trg_cycle_count_sessions_set_updated_at ON cycle_count_sessions;")
    op.drop_table("cycle_count_sessions")
    op.execute("DROP TRIGGER IF EXISTS trg_cycle_count_plans_set_updated_at ON cycle_count_plans;")
    op.drop_table("cycle_count_plans")
    op.execute("DROP TRIGGER IF EXISTS trg_scan_verifications_no_truncate ON scan_verifications;")
    op.execute("DROP TRIGGER IF EXISTS trg_scan_verifications_immutable ON scan_verifications;")
    op.drop_table("scan_verifications")

    for tbl in ("stock_transfer_items", "pick_tasks", "inbound_order_items"):
        op.drop_column(tbl, "verified_by_scan")

    op.drop_constraint("uq_warehouse_bins_barcode", "warehouse_bins", type_="unique")
    op.drop_constraint("uq_warehouse_bins_location_qr_token", "warehouse_bins", type_="unique")
    op.drop_column("warehouse_bins", "barcode")
    op.drop_column("warehouse_bins", "location_qr_token")

