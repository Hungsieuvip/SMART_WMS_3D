"""m0_hardening_indexes_triggers_concurrency

Revision ID: 20261205_02
Revises: 20261202_01
Create Date: 2026-12-05 00:00:00.000000

Milestone M0 Database Evolution:
- Optimistic locking row_version on 7 mutable operational tables
- Monotonic warehouses.scene_sequence for multi-worker 3D Digital Twin sync
- refresh_tokens.family_id & replaced_by_id for stolen-token reuse detection
- idempotency_keys & UNLOGGED rate_limit_buckets tables
- Trigger hardening: UPDATE OF filters, BEFORE TRUNCATE immutability, approved adjustment lock,
  parent reparenting guards, DB-enforced updated_at triggers
- Constraint hardening: uq_alerts_active_dedup (UNIQUE NULLS NOT DISTINCT), safe FK deletes
- Index overhaul: pg_trgm, +22 missing FK/composite/partial/trigram indexes, -8 redundant/unused GINs
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261205_02"
down_revision: str | None = "20261202_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UPDATED_AT_TABLES = (
    "users",
    "suppliers",
    "products",
    "warehouses",
    "warehouse_bins",
    "batches",
    "inventory_stocks",
    "inbound_orders",
    "sales_orders",
    "outbound_orders",
    "system_settings",
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")

    # 1. Optimistic locking row_version + scene_sequence + refresh token family tracking
    for tbl in (
        "inbound_orders",
        "outbound_orders",
        "sales_orders",
        "stock_transfers",
        "pick_tasks",
        "inventory_adjustments",
        "batch_recalls",
    ):
        op.add_column(tbl, sa.Column("row_version", sa.Integer(), nullable=False, server_default=sa.text("1")))

    op.add_column("warehouses", sa.Column("scene_sequence", sa.BigInteger(), nullable=False, server_default=sa.text("0")))

    op.add_column(
        "refresh_tokens",
        sa.Column("family_id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
    )
    op.add_column("refresh_tokens", sa.Column("replaced_by_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_refresh_tokens_replaced_by_id_refresh_tokens"),
        "refresh_tokens",
        "refresh_tokens",
        ["replaced_by_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 2. Infrastructure tables: idempotency_keys & UNLOGGED rate_limit_buckets
    op.create_table(
        "idempotency_keys",
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_idempotency_keys_actor_id_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotency_keys")),
        sa.UniqueConstraint("actor_id", "method", "path", "idempotency_key", name="uq_idempotency_actor_key"),
    )
    op.create_index("ix_idempotency_keys_expires", "idempotency_keys", ["expires_at"], unique=False)

    op.create_table(
        "rate_limit_buckets",
        sa.Column("bucket_key", sa.String(length=160), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("hit_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.PrimaryKeyConstraint("bucket_key", name=op.f("pk_rate_limit_buckets")),
        prefixes=["UNLOGGED"],
    )
    op.create_index("ix_rate_limit_buckets_window", "rate_limit_buckets", ["window_start"], unique=False)

    # 3. FK constraint hardening on audit_logs & alerts
    op.drop_constraint(op.f("fk_audit_logs_actor_id_users"), "audit_logs", type_="foreignkey")
    op.create_foreign_key(
        op.f("fk_audit_logs_actor_id_users"),
        "audit_logs",
        "users",
        ["actor_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    for col, ref_tbl, cname in (
        ("warehouse_id", "warehouses", "fk_alerts_warehouse_id_warehouses"),
        ("bin_id", "warehouse_bins", "fk_alerts_bin_id_warehouse_bins"),
        ("product_id", "products", "fk_alerts_product_id_products"),
        ("batch_id", "batches", "fk_alerts_batch_id_batches"),
    ):
        op.drop_constraint(op.f(cname), "alerts", type_="foreignkey")
        op.create_foreign_key(op.f(cname), "alerts", ref_tbl, [col], ["id"], ondelete="SET NULL")

    # Upgrade alert deduplication index to UNIQUE NULLS NOT DISTINCT (PostgreSQL 15+)
    op.drop_index("ix_alerts_active_dedup", table_name="alerts")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_alerts_active_dedup
        ON alerts (alert_type, warehouse_id, bin_id, product_id, batch_id)
        NULLS NOT DISTINCT
        WHERE status IN ('OPEN', 'ACKNOWLEDGED');
        """
    )

    # 4. Drop 3 strictly redundant indexes + 5 unused heavy jsonb_ops GIN indexes
    op.drop_index("ix_batches_product", table_name="batches")
    op.drop_index("ix_warehouse_racks_zone", table_name="warehouse_racks")
    op.drop_index("ix_warehouse_levels_rack", table_name="warehouse_levels")
    op.drop_index("ix_audit_logs_old_gin", table_name="audit_logs")
    op.drop_index("ix_audit_logs_new_gin", table_name="audit_logs")
    op.drop_index("ix_batch_events_meta_gin", table_name="batch_events")
    op.drop_index("ix_opt_runs_params_gin", table_name="optimization_runs")
    op.drop_index("ix_opt_recs_payload_gin", table_name="optimization_recommendations")

    # 5. Add missing FK, composite, partial, and trigram indexes
    op.create_index("ix_role_permissions_permission_id", "role_permissions", ["permission_id"], unique=False)
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], unique=False)
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"], unique=False)
    op.create_index("ix_refresh_tokens_family", "refresh_tokens", ["family_id"], unique=False)
    op.create_index("ix_stock_transfers_dest_wh", "stock_transfers", ["dest_warehouse_id", "status"], unique=False)
    op.create_index(
        "ix_stock_transfers_status_created",
        "stock_transfers",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_inbound_orders_status_created",
        "inbound_orders",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_sales_orders_status_created",
        "sales_orders",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_outbound_orders_status_created",
        "outbound_orders",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_outbound_orders_dispatched",
        "outbound_orders",
        ["status", sa.literal_column("dispatched_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_outbound_orders_wh_dispatched",
        "outbound_orders",
        ["warehouse_id", sa.literal_column("dispatched_at DESC")],
        unique=False,
        postgresql_where=sa.text("status = 'DISPATCHED'"),
    )
    op.create_index(
        "ix_pick_tasks_open_bin",
        "pick_tasks",
        ["bin_id"],
        unique=False,
        postgresql_where=sa.text("status IN ('PENDING', 'IN_PROGRESS')"),
    )
    op.create_index(
        "ix_qc_result_inspected",
        "quality_inspections",
        ["result", sa.literal_column("inspected_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_inv_adj_status_created",
        "inventory_adjustments",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_batch_events_type_seq",
        "batch_events",
        ["event_type", sa.literal_column("sequence_no DESC")],
        unique=False,
    )
    op.create_index(
        "ix_alerts_status_created",
        "alerts",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_entity_type_seq",
        "audit_logs",
        ["entity_type", sa.literal_column("sequence_no DESC")],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_action_seq",
        "audit_logs",
        ["action", sa.literal_column("sequence_no DESC")],
        unique=False,
    )
    op.create_index(
        "ix_opt_runs_wh_started",
        "optimization_runs",
        ["warehouse_id", sa.literal_column("started_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_batches_status_created",
        "batches",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index("ix_batches_qc_status", "batches", ["qc_status"], unique=False)
    op.create_index(
        "ix_inv_stocks_wh_updated",
        "inventory_stocks",
        ["warehouse_id", sa.literal_column("updated_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_inv_stocks_onhand_wh_bin",
        "inventory_stocks",
        ["warehouse_id", "bin_id"],
        unique=False,
        postgresql_where=sa.text("qty_on_hand > 0"),
    )
    op.create_index(
        "ix_inv_stocks_onhand_batch_bin",
        "inventory_stocks",
        ["batch_id", "bin_id"],
        unique=False,
        postgresql_where=sa.text("qty_on_hand > 0"),
    )
    op.execute("CREATE INDEX ix_products_name_trgm ON products USING gin (name gin_trgm_ops);")
    op.execute("CREATE INDEX ix_products_sku_trgm ON products USING gin (sku gin_trgm_ops);")
    op.execute("CREATE INDEX ix_batches_code_trgm ON batches USING gin (batch_code gin_trgm_ops);")
    op.execute("CREATE INDEX ix_suppliers_name_trgm ON suppliers USING gin (name gin_trgm_ops);")

    # 6. Trigger Hardening & Performance Optimization
    # 6a. Block TRUNCATE on append-only tables
    op.execute(
        """
        CREATE TRIGGER trg_batch_events_no_truncate
        BEFORE TRUNCATE ON batch_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION fn_prevent_immutable_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_logs_no_truncate
        BEFORE TRUNCATE ON audit_logs
        FOR EACH STATEMENT
        EXECUTE FUNCTION fn_prevent_immutable_mutation();
        """
    )

    # 6b. Restrict hot-path consistency triggers to FK columns only (UPDATE OF ...)
    op.execute("DROP TRIGGER IF EXISTS trg_warehouse_bins_wh_consistency ON warehouse_bins;")
    op.execute(
        """
        CREATE TRIGGER trg_warehouse_bins_wh_consistency
        BEFORE INSERT OR UPDATE OF level_id, warehouse_id ON warehouse_bins
        FOR EACH ROW
        EXECUTE FUNCTION fn_check_bin_warehouse_consistency();
        """
    )

    op.execute("DROP TRIGGER IF EXISTS trg_inventory_stocks_consistency ON inventory_stocks;")
    op.execute(
        """
        CREATE TRIGGER trg_inventory_stocks_consistency
        BEFORE INSERT OR UPDATE OF bin_id, warehouse_id, batch_id, product_id ON inventory_stocks
        FOR EACH ROW
        EXECUTE FUNCTION fn_check_stock_consistency();
        """
    )

    # 6c. Full post-finalization immutability on inventory_adjustments (UPDATE & DELETE blocked)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_check_adjustment_consistency()
        RETURNS TRIGGER AS $$
        DECLARE
            v_bin_wh_id UUID;
            v_batch_prod_id UUID;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.status IN ('APPROVED', 'REJECTED') THEN
                    RAISE EXCEPTION 'Immutable snapshot violation: cannot delete finalized inventory_adjustments row (status=%)', OLD.status
                        USING ERRCODE = '42501';
                END IF;
                RETURN OLD;
            END IF;

            IF TG_OP = 'UPDATE' AND OLD.status IN ('APPROVED', 'REJECTED') THEN
                RAISE EXCEPTION 'Immutable snapshot violation: cannot modify finalized inventory_adjustments row (status=%)', OLD.status
                    USING ERRCODE = '42501';
            END IF;

            IF TG_OP = 'UPDATE' AND OLD.status <> 'DRAFT' THEN
                IF NEW.bin_id IS DISTINCT FROM OLD.bin_id
                   OR NEW.batch_id IS DISTINCT FROM OLD.batch_id
                   OR NEW.warehouse_id IS DISTINCT FROM OLD.warehouse_id
                   OR NEW.product_id IS DISTINCT FROM OLD.product_id THEN
                    RAISE EXCEPTION 'Immutable snapshot violation: cannot mutate bin_id/batch_id/warehouse_id/product_id on non-DRAFT inventory_adjustments'
                        USING ERRCODE = '42501';
                END IF;
            END IF;

            SELECT warehouse_id INTO v_bin_wh_id
            FROM warehouse_bins
            WHERE id = NEW.bin_id;

            IF v_bin_wh_id IS NULL OR NEW.warehouse_id <> v_bin_wh_id THEN
                RAISE EXCEPTION 'inventory_adjustments.warehouse_id (%) does not match bin warehouse_id (%)',
                    NEW.warehouse_id, v_bin_wh_id
                    USING ERRCODE = '23514';
            END IF;

            SELECT product_id INTO v_batch_prod_id
            FROM batches
            WHERE id = NEW.batch_id;

            IF v_batch_prod_id IS NULL OR NEW.product_id <> v_batch_prod_id THEN
                RAISE EXCEPTION 'inventory_adjustments.product_id (%) does not match batch product_id (%)',
                    NEW.product_id, v_batch_prod_id
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_inventory_adjustments_consistency ON inventory_adjustments;")
    op.execute(
        """
        CREATE TRIGGER trg_inventory_adjustments_consistency
        BEFORE INSERT OR UPDATE OR DELETE ON inventory_adjustments
        FOR EACH ROW
        EXECUTE FUNCTION fn_check_adjustment_consistency();
        """
    )

    # 6d. Prevent parent reparenting that would desynchronize warehouse_bins.warehouse_id
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_prevent_cross_wh_reparent()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_TABLE_NAME = 'warehouse_zones' AND NEW.warehouse_id IS DISTINCT FROM OLD.warehouse_id THEN
                IF EXISTS (
                    SELECT 1 FROM warehouse_bins b
                    JOIN warehouse_levels l ON l.id = b.level_id
                    JOIN warehouse_racks r ON r.id = l.rack_id
                    WHERE r.zone_id = OLD.id
                ) THEN
                    RAISE EXCEPTION 'Cannot move warehouse_zone with existing bins to another warehouse'
                        USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'warehouse_racks' AND NEW.zone_id IS DISTINCT FROM OLD.zone_id THEN
                IF EXISTS (
                    SELECT 1 FROM warehouse_bins b
                    JOIN warehouse_levels l ON l.id = b.level_id
                    JOIN warehouse_zones nz ON nz.id = NEW.zone_id
                    WHERE l.rack_id = OLD.id AND b.warehouse_id <> nz.warehouse_id
                ) THEN
                    RAISE EXCEPTION 'Cannot move warehouse_rack with existing bins to a zone in another warehouse'
                        USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'warehouse_levels' AND NEW.rack_id IS DISTINCT FROM OLD.rack_id THEN
                IF EXISTS (
                    SELECT 1 FROM warehouse_bins b
                    JOIN warehouse_racks nr ON nr.id = NEW.rack_id
                    JOIN warehouse_zones nz ON nz.id = nr.zone_id
                    WHERE b.level_id = OLD.id AND b.warehouse_id <> nz.warehouse_id
                ) THEN
                    RAISE EXCEPTION 'Cannot move warehouse_level with existing bins to a rack in another warehouse'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_zones_no_cross_wh_reparent
        BEFORE UPDATE OF warehouse_id ON warehouse_zones
        FOR EACH ROW EXECUTE FUNCTION fn_prevent_cross_wh_reparent();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_racks_no_cross_wh_reparent
        BEFORE UPDATE OF zone_id ON warehouse_racks
        FOR EACH ROW EXECUTE FUNCTION fn_prevent_cross_wh_reparent();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_levels_no_cross_wh_reparent
        BEFORE UPDATE OF rack_id ON warehouse_levels
        FOR EACH ROW EXECUTE FUNCTION fn_prevent_cross_wh_reparent();
        """
    )

    # 6e. DB-enforced updated_at trigger across all tables with updated_at
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_set_updated_at()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for tbl in _UPDATED_AT_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER trg_{tbl}_set_updated_at
            BEFORE UPDATE ON {tbl}
            FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
            """
        )


def downgrade() -> None:
    for tbl in _UPDATED_AT_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{tbl}_set_updated_at ON {tbl};")
    op.execute("DROP FUNCTION IF EXISTS fn_set_updated_at();")

    op.execute("DROP TRIGGER IF EXISTS trg_levels_no_cross_wh_reparent ON warehouse_levels;")
    op.execute("DROP TRIGGER IF EXISTS trg_racks_no_cross_wh_reparent ON warehouse_racks;")
    op.execute("DROP TRIGGER IF EXISTS trg_zones_no_cross_wh_reparent ON warehouse_zones;")
    op.execute("DROP FUNCTION IF EXISTS fn_prevent_cross_wh_reparent();")

    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs;")
    op.execute("DROP TRIGGER IF EXISTS trg_batch_events_no_truncate ON batch_events;")

    op.execute("DROP TRIGGER IF EXISTS trg_warehouse_bins_wh_consistency ON warehouse_bins;")
    op.execute(
        """
        CREATE TRIGGER trg_warehouse_bins_wh_consistency
        BEFORE INSERT OR UPDATE ON warehouse_bins
        FOR EACH ROW EXECUTE FUNCTION fn_check_bin_warehouse_consistency();
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_inventory_stocks_consistency ON inventory_stocks;")
    op.execute(
        """
        CREATE TRIGGER trg_inventory_stocks_consistency
        BEFORE INSERT OR UPDATE ON inventory_stocks
        FOR EACH ROW EXECUTE FUNCTION fn_check_stock_consistency();
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_inventory_adjustments_consistency ON inventory_adjustments;")
    op.execute(
        """
        CREATE TRIGGER trg_inventory_adjustments_consistency
        BEFORE INSERT OR UPDATE ON inventory_adjustments
        FOR EACH ROW EXECUTE FUNCTION fn_check_adjustment_consistency();
        """
    )

    for idx_name, tbl in (
        ("ix_suppliers_name_trgm", "suppliers"),
        ("ix_batches_code_trgm", "batches"),
        ("ix_products_sku_trgm", "products"),
        ("ix_products_name_trgm", "products"),
        ("ix_inv_stocks_onhand_batch_bin", "inventory_stocks"),
        ("ix_inv_stocks_onhand_wh_bin", "inventory_stocks"),
        ("ix_inv_stocks_wh_updated", "inventory_stocks"),
        ("ix_batches_qc_status", "batches"),
        ("ix_batches_status_created", "batches"),
        ("ix_opt_runs_wh_started", "optimization_runs"),
        ("ix_audit_logs_action_seq", "audit_logs"),
        ("ix_audit_logs_entity_type_seq", "audit_logs"),
        ("ix_alerts_status_created", "alerts"),
        ("ix_batch_events_type_seq", "batch_events"),
        ("ix_inv_adj_status_created", "inventory_adjustments"),
        ("ix_qc_result_inspected", "quality_inspections"),
        ("ix_pick_tasks_open_bin", "pick_tasks"),
        ("ix_outbound_orders_wh_dispatched", "outbound_orders"),
        ("ix_outbound_orders_dispatched", "outbound_orders"),
        ("ix_outbound_orders_status_created", "outbound_orders"),
        ("ix_sales_orders_status_created", "sales_orders"),
        ("ix_inbound_orders_status_created", "inbound_orders"),
        ("ix_stock_transfers_status_created", "stock_transfers"),
        ("ix_stock_transfers_dest_wh", "stock_transfers"),
        ("ix_refresh_tokens_family", "refresh_tokens"),
        ("ix_refresh_tokens_expires_at", "refresh_tokens"),
        ("ix_refresh_tokens_user_id", "refresh_tokens"),
        ("ix_role_permissions_permission_id", "role_permissions"),
    ):
        op.drop_index(idx_name, table_name=tbl)

    # Restore original dropped indexes
    op.create_index("ix_opt_recs_payload_gin", "optimization_recommendations", ["payload"], unique=False, postgresql_using="gin")
    op.create_index("ix_opt_runs_params_gin", "optimization_runs", ["input_params"], unique=False, postgresql_using="gin")
    op.create_index("ix_batch_events_meta_gin", "batch_events", ["metadata"], unique=False, postgresql_using="gin")
    op.create_index("ix_audit_logs_new_gin", "audit_logs", ["new_values"], unique=False, postgresql_using="gin")
    op.create_index("ix_audit_logs_old_gin", "audit_logs", ["old_values"], unique=False, postgresql_using="gin")
    op.create_index("ix_warehouse_levels_rack", "warehouse_levels", ["rack_id"], unique=False)
    op.create_index("ix_warehouse_racks_zone", "warehouse_racks", ["zone_id"], unique=False)
    op.create_index("ix_batches_product", "batches", ["product_id"], unique=False)

    op.drop_index("uq_alerts_active_dedup", table_name="alerts")
    op.create_index(
        "ix_alerts_active_dedup",
        "alerts",
        ["alert_type", "warehouse_id", "bin_id", "product_id", "batch_id"],
        unique=False,
        postgresql_where=sa.text("status IN ('OPEN', 'ACKNOWLEDGED')"),
    )

    for col, ref_tbl, cname in (
        ("batch_id", "batches", "fk_alerts_batch_id_batches"),
        ("product_id", "products", "fk_alerts_product_id_products"),
        ("bin_id", "warehouse_bins", "fk_alerts_bin_id_warehouse_bins"),
        ("warehouse_id", "warehouses", "fk_alerts_warehouse_id_warehouses"),
    ):
        op.drop_constraint(op.f(cname), "alerts", type_="foreignkey")
        op.create_foreign_key(op.f(cname), "alerts", ref_tbl, [col], ["id"], ondelete="CASCADE")

    op.drop_constraint(op.f("fk_audit_logs_actor_id_users"), "audit_logs", type_="foreignkey")
    op.create_foreign_key(
        op.f("fk_audit_logs_actor_id_users"), "audit_logs", "users", ["actor_id"], ["id"], ondelete="SET NULL"
    )

    op.drop_index("ix_rate_limit_buckets_window", table_name="rate_limit_buckets")
    op.drop_table("rate_limit_buckets")
    op.drop_index("ix_idempotency_keys_expires", table_name="idempotency_keys")
    op.drop_table("idempotency_keys")

    op.drop_constraint(op.f("fk_refresh_tokens_replaced_by_id_refresh_tokens"), "refresh_tokens", type_="foreignkey")
    op.drop_column("refresh_tokens", "replaced_by_id")
    op.drop_column("refresh_tokens", "family_id")
    op.drop_column("warehouses", "scene_sequence")

    for tbl in (
        "batch_recalls",
        "inventory_adjustments",
        "pick_tasks",
        "stock_transfers",
        "sales_orders",
        "outbound_orders",
        "inbound_orders",
    ):
        op.drop_column(tbl, "row_version")
