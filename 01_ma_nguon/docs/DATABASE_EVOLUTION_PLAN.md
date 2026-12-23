# SmartWMS 3D — Database Evolution Plan

**Document Scope:** Progressive Schema Hardening, Indexing, Concurrency Upgrades, New Enterprise Operational Tables, and PostgreSQL Analytical Layer (`analytics` Schema)
**Baseline:** PostgreSQL 16 (`postgres:16-alpine`), 36 tables, 92 FKs, 29 UQs, 101 CHECKs, 109 indexes, 5 PL/pgSQL triggers (`20261202_01_init_36_tables_and_triggers.py`)
**Guiding Principle:** Additive, zero-rebuild evolution preserving 100% compatibility with existing 36 tables, `NAMING_CONVENTION`, UUID PKs, `Decimal` precision, UTC `timestamptz`, and `alembic` reversible migrations.

---

## 1. Milestone M0 Migration: Schema Hardening, Triggers, Concurrency & Indexing

**Migration Target:** `20261205_02_hardening_indexes_triggers_concurrency.py`

### 1.1 Trigger & Constraint Fixes

| Issue Found in Audit | Corrective DDL Action | Rationale |
|---|---|---|
| `trg_inventory_stocks_consistency` & `trg_warehouse_bins_wh_consistency` fire on **every `UPDATE`** (no `OF` column filter) | Recreate triggers as `BEFORE INSERT OR UPDATE OF level_id, warehouse_id ON warehouse_bins` and `BEFORE INSERT OR UPDATE OF bin_id, warehouse_id, batch_id, product_id ON inventory_stocks` | Eliminates 2–3 redundant table lookups inside every stock quantity row lock (`putaway`, `reserve`, `pick`, `dispatch`, `transfer`). |
| `trg_batch_events_immutable` & `trg_audit_logs_immutable` do not block `TRUNCATE` | Add statement-level `BEFORE TRUNCATE ON batch_events` and `BEFORE TRUNCATE ON audit_logs` executing `fn_prevent_immutable_mutation()` | Closes superuser/role accidental truncation loophole on compliance ledgers. |
| `audit_logs.actor_id ON DELETE SET NULL` conflicts with `trg_audit_logs_immutable` | Alter FK `fk_audit_logs_actor_id_users` to `ON DELETE RESTRICT` (users are soft-deactivated via `is_active=FALSE`) | Aligns FK contract with append-only trigger (eliminates unexpected `42501` cascade failures). |
| `trg_inventory_adjustments_consistency` allows mutating `counted_qty`, `delta_qty`, `status`, or deleting rows after `APPROVED`/`REJECTED` | Extend trigger function to reject `DELETE` and reject **any** `UPDATE` when `OLD.status IN ('APPROVED', 'REJECTED')` (`ERRCODE = '42501'`) | Guarantees immutability of finalized financial inventory adjustments. |
| Parent reparenting (`warehouse_levels.rack_id`, `warehouse_racks.zone_id`, `warehouse_zones.warehouse_id`) bypasses child `warehouse_id` invariant | Add `BEFORE UPDATE OF warehouse_id ON warehouse_zones`, `BEFORE UPDATE OF zone_id ON warehouse_racks`, `BEFORE UPDATE OF rack_id ON warehouse_levels` rejecting reparenting if child bins exist across mismatched warehouses | Prevents silent topology denormalization drift. |
| 11 tables have ORM-only `updated_at` (`onupdate=func.now()`) | Create generic `fn_set_updated_at()` `BEFORE UPDATE` trigger on all 11 `TimestampMixin` tables + `inventory_stocks` + `system_settings` | Ensures `updated_at` stays accurate for Core `UPDATE`s, ELT incremental watermarks, and scripts. |
| `ix_alerts_active_dedup` is `unique=False` with nullable FKs (`BR-18` unenforced) | Drop non-unique index; create **`CREATE UNIQUE INDEX uq_alerts_active_dedup ON alerts (alert_type, warehouse_id, bin_id, product_id, batch_id) NULLS NOT DISTINCT WHERE status IN ('OPEN', 'ACKNOWLEDGED')`** (PostgreSQL 16 native!) | Truly enforces single active alert per incident at database level. |
| `alerts` uses `ON DELETE CASCADE` on operational FKs | Alter `alerts` FKs (`warehouse_id`, `bin_id`, `product_id`, `batch_id`) to `ON DELETE SET NULL` (or `RESTRICT`) | Prevents silent loss of historical alert records. |

### 1.2 Concurrency, Optimistic Locking & Idempotency Additions (M0)

```sql
-- 1. Optimistic locking version column on mutable operational headers
ALTER TABLE inbound_orders        ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE outbound_orders       ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE sales_orders          ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE stock_transfers       ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE pick_tasks            ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE inventory_adjustments ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE batch_recalls         ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1;

-- 2. Globally monotonic 3D Digital Twin sequence (fixes multi-worker divergence)
ALTER TABLE warehouses ADD COLUMN scene_sequence BIGINT NOT NULL DEFAULT 0;

-- 3. Refresh token family tracking (enables stolen-token reuse containment)
ALTER TABLE refresh_tokens
  ADD COLUMN family_id UUID NOT NULL DEFAULT gen_random_uuid(),
  ADD COLUMN replaced_by_id UUID REFERENCES refresh_tokens(id) ON DELETE SET NULL;
CREATE INDEX ix_refresh_tokens_family ON refresh_tokens (family_id);

-- 4. API Idempotency Keys (24-hour replay protection on critical mutations)
CREATE TABLE idempotency_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    idempotency_key VARCHAR(128) NOT NULL,
    actor_id        UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    method          VARCHAR(10)  NOT NULL,
    path            VARCHAR(255) NOT NULL,
    request_hash    CHAR(64)     NOT NULL,
    response_status INTEGER      NOT NULL,
    response_body   JSONB        NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    expires_at      TIMESTAMPTZ  NOT NULL,
    CONSTRAINT uq_idempotency_actor_key UNIQUE (actor_id, method, path, idempotency_key)
);
CREATE INDEX ix_idempotency_keys_expires ON idempotency_keys (expires_at);

-- 5. Shared multi-worker rate-limit table (UNLOGGED for minimal WAL overhead, no Redis required)
CREATE UNLOGGED TABLE rate_limit_buckets (
    bucket_key   VARCHAR(160) PRIMARY KEY,
    window_start TIMESTAMPTZ  NOT NULL,
    hit_count    INTEGER      NOT NULL DEFAULT 1
);
CREATE INDEX ix_rate_limit_buckets_window ON rate_limit_buckets (window_start);
```

### 1.3 Indexing Overhaul (Add Missing, Drop Redundant & Unused Heavy GINs)

```sql
-- Enable trigram search extension for ILIKE '%...%' queries
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- A. Fix 3 Unindexed / Partially-Indexed Foreign Keys
CREATE INDEX ix_role_permissions_permission_id ON role_permissions (permission_id);
CREATE INDEX ix_stock_transfers_dest_wh        ON stock_transfers (dest_warehouse_id, status);
CREATE INDEX ix_refresh_tokens_user_id         ON refresh_tokens (user_id);
CREATE INDEX ix_refresh_tokens_expires_at      ON refresh_tokens (expires_at);

-- B. Drop 3 Strictly Redundant Indexes
DROP INDEX IF EXISTS ix_batches_product;         -- prefix of ix_batches_fefo_lookup
DROP INDEX IF EXISTS ix_warehouse_racks_zone;    -- prefix of uq_warehouse_racks_zone_code
DROP INDEX IF EXISTS ix_warehouse_levels_rack;   -- prefix of uq_warehouse_levels_rack_num

-- C. Prune 5 Unused Write-Amplifying jsonb_ops GIN Indexes (zero JSONB predicates exist)
DROP INDEX IF EXISTS ix_audit_logs_old_gin;
DROP INDEX IF EXISTS ix_audit_logs_new_gin;
DROP INDEX IF EXISTS ix_batch_events_meta_gin;
DROP INDEX IF EXISTS ix_opt_runs_params_gin;
DROP INDEX IF EXISTS ix_opt_recs_payload_gin;
-- Keep ix_qc_checklist_gin only if checklist search is added; otherwise drop as well.

-- D. Add 14 Missing Composite / Partial Indexes for Actual High-Frequency API Queries
CREATE INDEX ix_outbound_orders_dispatched     ON outbound_orders (status, dispatched_at DESC);
CREATE INDEX ix_outbound_orders_wh_dispatched  ON outbound_orders (warehouse_id, dispatched_at DESC)
    WHERE status = 'DISPATCHED';
CREATE INDEX ix_inbound_orders_status_created  ON inbound_orders (status, created_at DESC);
CREATE INDEX ix_sales_orders_status_created    ON sales_orders (status, created_at DESC);
CREATE INDEX ix_outbound_orders_status_created ON outbound_orders (status, created_at DESC);
CREATE INDEX ix_stock_transfers_status_created ON stock_transfers (status, created_at DESC);
CREATE INDEX ix_qc_result_inspected            ON quality_inspections (result, inspected_at DESC);
CREATE INDEX ix_inv_adj_status_created         ON inventory_adjustments (status, created_at DESC);
CREATE INDEX ix_batch_events_type_seq          ON batch_events (event_type, sequence_no DESC);
CREATE INDEX ix_alerts_status_created          ON alerts (status, created_at DESC);
CREATE INDEX ix_audit_logs_entity_type_seq     ON audit_logs (entity_type, sequence_no DESC);
CREATE INDEX ix_audit_logs_action_seq          ON audit_logs (action, sequence_no DESC);
CREATE INDEX ix_opt_runs_wh_started            ON optimization_runs (warehouse_id, started_at DESC);
CREATE INDEX ix_batches_status_created         ON batches (status, created_at DESC);
CREATE INDEX ix_batches_qc_status              ON batches (qc_status);
CREATE INDEX ix_inv_stocks_wh_updated          ON inventory_stocks (warehouse_id, updated_at DESC);
CREATE INDEX ix_inv_stocks_onhand_wh_bin       ON inventory_stocks (warehouse_id, bin_id) WHERE qty_on_hand > 0;
CREATE INDEX ix_inv_stocks_onhand_batch_bin    ON inventory_stocks (batch_id, bin_id)     WHERE qty_on_hand > 0;
CREATE INDEX ix_pick_tasks_open_bin            ON pick_tasks (bin_id) WHERE status IN ('PENDING', 'IN_PROGRESS');

-- E. Trigram GIN Indexes for Interactive Search Inputs
CREATE INDEX ix_products_name_trgm   ON products  USING gin (name gin_trgm_ops);
CREATE INDEX ix_products_sku_trgm    ON products  USING gin (sku gin_trgm_ops);
CREATE INDEX ix_batches_code_trgm    ON batches   USING gin (batch_code gin_trgm_ops);
CREATE INDEX ix_suppliers_name_trgm  ON suppliers USING gin (name gin_trgm_ops);
```

### 1.4 Migration Script Reliability Fix (`migrate_controlled.py`)
Move `seed_database(session)` inside the `pg_advisory_lock(84290123)` block so concurrent `db-init` executions cannot race past the `COUNT(roles) > 0` check.

---

## 2. Milestone M1 Migration: Barcode/QR Floor Verification & Cycle Counting

**Migration Target:** `20261206_03_barcode_qr_and_cycle_counting.py`

### 2.1 Additive Column Extensions
- `warehouse_bins`:
  - `location_qr_token VARCHAR(128) UNIQUE` (backfilled deterministically via HMAC for all existing bins, then `SET NOT NULL`)
  - `barcode VARCHAR(64) UNIQUE` (optional human-readable 1D location label e.g. `BIN-WHHCM01-Z01-R01-L1-B1`)
- `pick_tasks`, `inbound_order_items`, `stock_transfer_items`:
  - `verified_by_scan BOOLEAN NOT NULL DEFAULT FALSE`

### 2.2 New Tables (4 Operational Tables)

```sql
CREATE TABLE scan_verifications (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    warehouse_id         UUID         NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    operation_type       VARCHAR(32)  NOT NULL CHECK (operation_type IN (
                           'RECEIVING','PUTAWAY','PICKING','TRANSFER_OUT','TRANSFER_IN','CYCLE_COUNT','LOOKUP')),
    reference_type       VARCHAR(40),
    reference_id         UUID,
    scanned_code         VARCHAR(160) NOT NULL,
    resolved_entity_type VARCHAR(24)  CHECK (resolved_entity_type IN ('PRODUCT','BATCH','BIN','UNKNOWN')),
    resolved_entity_id   UUID,
    expected_entity_id   UUID,
    match_result         VARCHAR(24)  NOT NULL CHECK (match_result IN ('MATCH','MISMATCH','INVALID_SIGNATURE','OVERRIDE')),
    override_reason      TEXT,
    actor_id             UUID         NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    device_type          VARCHAR(24)  NOT NULL DEFAULT 'WEB_WEDGE' CHECK (device_type IN ('WEB_WEDGE','MOBILE_CAMERA','API')),
    scanned_at           TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_scan_verifications_ref       ON scan_verifications (reference_type, reference_id, scanned_at DESC);
CREATE INDEX ix_scan_verifications_wh_time   ON scan_verifications (warehouse_id, scanned_at DESC);
CREATE INDEX ix_scan_verifications_mismatch  ON scan_verifications (warehouse_id, scanned_at DESC)
    WHERE match_result IN ('MISMATCH', 'INVALID_SIGNATURE');

CREATE TABLE cycle_count_plans (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    plan_code              VARCHAR(40)  NOT NULL UNIQUE,
    warehouse_id           UUID         NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    name                   VARCHAR(150) NOT NULL,
    strategy               VARCHAR(24)  NOT NULL CHECK (strategy IN ('ABC_ROTATION','ZONE','RANDOM','ZERO_BALANCE','EXCEPTION')),
    abc_cadence_days       JSONB        NOT NULL DEFAULT '{"A": 30, "B": 60, "C": 180}'::jsonb,
    blind_count            BOOLEAN      NOT NULL DEFAULT TRUE,
    variance_tolerance_pct NUMERIC(5,2) NOT NULL DEFAULT 1.00 CHECK (variance_tolerance_pct >= 0),
    variance_tolerance_vnd NUMERIC(15,2) NOT NULL DEFAULT 500000.00 CHECK (variance_tolerance_vnd >= 0),
    is_active              BOOLEAN      NOT NULL DEFAULT TRUE,
    created_by             UUID         NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at             TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE cycle_count_sessions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_code      VARCHAR(40) NOT NULL UNIQUE,
    plan_id           UUID        REFERENCES cycle_count_plans(id) ON DELETE SET NULL,
    warehouse_id      UUID        NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    status            VARCHAR(24) NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
                        'DRAFT','IN_PROGRESS','RECOUNT_REQUIRED','PENDING_APPROVAL','COMPLETED','CANCELLED')),
    blind_count       BOOLEAN     NOT NULL DEFAULT TRUE,
    freeze_bins       BOOLEAN     NOT NULL DEFAULT FALSE,
    assigned_to       UUID        REFERENCES users(id) ON DELETE SET NULL,
    created_by        UUID        NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    approved_by       UUID        REFERENCES users(id) ON DELETE RESTRICT,
    started_at        TIMESTAMPTZ,
    completed_at      TIMESTAMPTZ,
    notes             TEXT,
    row_version       INTEGER     NOT NULL DEFAULT 1,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_cycle_sessions_wh_status ON cycle_count_sessions (warehouse_id, status, created_at DESC);

CREATE TABLE cycle_count_lines (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID          NOT NULL REFERENCES cycle_count_sessions(id) ON DELETE CASCADE,
    bin_id              UUID          NOT NULL REFERENCES warehouse_bins(id) ON DELETE RESTRICT,
    batch_id            UUID          NOT NULL REFERENCES batches(id) ON DELETE RESTRICT,
    product_id          UUID          NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    system_qty_snapshot NUMERIC(14,3) NOT NULL CHECK (system_qty_snapshot >= 0),
    counted_qty         NUMERIC(14,3) CHECK (counted_qty >= 0),
    recount_qty         NUMERIC(14,3) CHECK (recount_qty >= 0),
    final_counted_qty   NUMERIC(14,3) CHECK (final_counted_qty >= 0),
    variance_qty        NUMERIC(14,3),
    variance_value_vnd  NUMERIC(15,2),
    status              VARCHAR(24)   NOT NULL DEFAULT 'PENDING' CHECK (status IN (
                          'PENDING','MATCHED','RECOUNT_REQUIRED','COUNTED','APPROVED')),
    counted_by          UUID          REFERENCES users(id) ON DELETE RESTRICT,
    recounted_by        UUID          REFERENCES users(id) ON DELETE RESTRICT,
    verified_by_scan    BOOLEAN       NOT NULL DEFAULT FALSE,
    adjustment_id       UUID          REFERENCES inventory_adjustments(id) ON DELETE SET NULL,
    counted_at          TIMESTAMPTZ,
    recounted_at        TIMESTAMPTZ,
    CONSTRAINT uq_cycle_line_session_bin_batch UNIQUE (session_id, bin_id, batch_id)
);
CREATE INDEX ix_cycle_lines_session_status ON cycle_count_lines (session_id, status);
```

---

## 3. Milestone M2 Migration: Inventory Intelligence Policies & Analytical Schema (`analytics.*`)

**Migration Target:** `20261207_04_intelligence_policies_and_analytics_schema.py`

### 3.1 Operational Intelligence Tables & Columns (in `public` schema)

```sql
-- Extend products with intelligence defaults
ALTER TABLE products
  ADD COLUMN xyz_class                  CHAR(1)       NOT NULL DEFAULT 'Y' CHECK (xyz_class IN ('X','Y','Z')),
  ADD COLUMN standard_cost              NUMERIC(15,2) NOT NULL DEFAULT 0 CHECK (standard_cost >= 0),
  ADD COLUMN shelf_life_days            INTEGER       CHECK (shelf_life_days IS NULL OR shelf_life_days > 0),
  ADD COLUMN min_outbound_shelf_life_days INTEGER     NOT NULL DEFAULT 0 CHECK (min_outbound_shelf_life_days >= 0),
  ADD COLUMN slow_moving_days           INTEGER       NOT NULL DEFAULT 90 CHECK (slow_moving_days > 0),
  ADD COLUMN dead_stock_days            INTEGER       NOT NULL DEFAULT 180 CHECK (dead_stock_days >= slow_moving_days),
  ADD COLUMN abc_override_locked        BOOLEAN       NOT NULL DEFAULT FALSE,
  ADD COLUMN abc_xyz_updated_at         TIMESTAMPTZ;

-- Per-warehouse replenishment & inventory policy table
CREATE TABLE product_warehouse_policies (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    warehouse_id           UUID          NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    product_id             UUID          NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    abc_class              CHAR(1)       NOT NULL DEFAULT 'B' CHECK (abc_class IN ('A','B','C')),
    xyz_class              CHAR(1)       NOT NULL DEFAULT 'Y' CHECK (xyz_class IN ('X','Y','Z')),
    abc_override_locked    BOOLEAN       NOT NULL DEFAULT FALSE,
    target_service_level   NUMERIC(4,3)  NOT NULL DEFAULT 0.950 CHECK (target_service_level > 0.500 AND target_service_level < 1.000),
    lead_time_days         INTEGER       NOT NULL DEFAULT 7 CHECK (lead_time_days >= 0),
    lead_time_stddev_days  NUMERIC(6,2)  NOT NULL DEFAULT 1.00 CHECK (lead_time_stddev_days >= 0),
    safety_stock_computed  NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (safety_stock_computed >= 0),
    safety_stock_override  NUMERIC(14,3) CHECK (safety_stock_override IS NULL OR safety_stock_override >= 0),
    rop_computed           NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (rop_computed >= 0),
    rop_override           NUMERIC(14,3) CHECK (rop_override IS NULL OR rop_override >= 0),
    min_stock_level        NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (min_stock_level >= 0),
    max_stock_level        NUMERIC(14,3) CHECK (max_stock_level IS NULL OR max_stock_level >= min_stock_level),
    moq                    NUMERIC(14,3) NOT NULL DEFAULT 1 CHECK (moq > 0),
    order_multiple         NUMERIC(14,3) NOT NULL DEFAULT 1 CHECK (order_multiple > 0),
    updated_at             TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT uq_product_wh_policy UNIQUE (warehouse_id, product_id)
);

-- Persisted demand forecast runs & accuracy tracking
CREATE TABLE demand_forecasts (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    warehouse_id           UUID          NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    product_id             UUID          NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    forecast_date          DATE          NOT NULL,
    method                 VARCHAR(24)   NOT NULL CHECK (method IN ('EWMA','HOLT_LINEAR','CROSTON_SBA')),
    window_days            INTEGER       NOT NULL,
    horizon_days           INTEGER       NOT NULL,
    forecasted_daily_demand NUMERIC(14,4) NOT NULL DEFAULT 0,
    forecast_total_qty     NUMERIC(14,3) NOT NULL DEFAULT 0,
    demand_stddev          NUMERIC(14,4) NOT NULL DEFAULT 0,
    backtest_wape_pct      NUMERIC(7,2),
    backtest_bias_pct      NUMERIC(7,2),
    computed_at            TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT uq_demand_forecast_wh_prod_date UNIQUE (warehouse_id, product_id, forecast_date, horizon_days)
);
CREATE INDEX ix_demand_forecasts_date ON demand_forecasts (forecast_date DESC, warehouse_id);

-- Background job execution log (also used by M2 ELT & M3 workflow jobs)
CREATE TABLE job_runs (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_name          VARCHAR(80) NOT NULL,
    worker_id         VARCHAR(80) NOT NULL,
    status            VARCHAR(20) NOT NULL CHECK (status IN ('RUNNING','SUCCESS','FAILED','SKIPPED_LOCKED')),
    started_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at       TIMESTAMPTZ,
    duration_ms       INTEGER,
    records_processed INTEGER     NOT NULL DEFAULT 0,
    metrics_json      JSONB       NOT NULL DEFAULT '{}'::jsonb,
    error_message     TEXT
);
CREATE INDEX ix_job_runs_name_started ON job_runs (job_name, started_at DESC);
```

### 3.2 Dedicated Analytical Schema (`analytics.*`) — Separation Without External DWH Bloat

Create PostgreSQL schema `analytics` + read-only DB role `wms_analytics_ro` (`GRANT USAGE ON SCHEMA analytics; GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO wms_analytics_ro;`):

| Analytical Table | Grain / Primary Key | Core Columns | Update Cadence |
|---|---|---|---|
| `analytics.dim_date` | `date_key DATE PRIMARY KEY` | `year`, `quarter`, `month`, `week_of_year`, `day_of_week`, `is_weekend`, `fiscal_period` | Static pre-populated (2024–2035) |
| `analytics.etl_watermarks` | `pipeline_name VARCHAR(80) PK` | `last_sequence_no BIGINT`, `last_updated_at TIMESTAMPTZ`, `last_snapshot_date DATE`, `status` | Updated atomically per ELT batch |
| `analytics.fact_inventory_movements` | `source_event_seq BIGINT PK` | `movement_date`, `occurred_at`, `warehouse_id`, `bin_id`, `product_id`, `batch_id`, `movement_type`, `signed_physical_qty`, `unit_cost`, `value_delta_vnd`, `reference_type`, `reference_id`, `actor_id` | Incremental every 15 min (watermarked by `batch_events.sequence_no`) |
| `analytics.fact_inventory_daily_snapshot` | `(snapshot_date, warehouse_id, product_id, batch_status)` | `qty_on_hand`, `qty_reserved`, `qty_quarantined`, `qty_available`, `inventory_value_vnd`, `occupied_bins`, `avg_age_days`, `expiring_30d_qty`, `expiring_30d_value_vnd`, `expired_qty`, `expired_value_vnd` | Nightly 00:15 UTC (`INSERT ... ON CONFLICT DO UPDATE`) |
| `analytics.fact_batch_lifecycle` | `batch_id UUID PK` | `product_id`, `supplier_id`, `warehouse_id`, `received_at`, `qc_completed_at`, `first_putaway_at`, `first_pick_at`, `depleted_at`, `dock_to_stock_hours`, `qc_turnaround_hours`, `dwell_days`, `initial_qty`, `dispatched_qty`, `wasted_qty`, `waste_value_vnd`, `recalled_flag`, `fefo_compliant_flag` | Incremental every 15 min / nightly |
| `analytics.fact_order_fulfillment` | `outbound_order_id UUID PK` | `order_date`, `due_date`, `dispatched_date`, `warehouse_id`, `sales_order_id`, `priority`, `lines_requested`, `lines_filled_in_full`, `units_requested`, `units_picked`, `units_short`, `on_time_flag`, `in_full_flag`, `otif_flag`, `order_cycle_hours`, `pick_duration_minutes`, `order_value_vnd` | Incremental every 15 min |
| `analytics.fact_receiving_qc` | `inbound_order_item_id UUID PK` | `warehouse_id`, `supplier_id`, `product_id`, `expected_date`, `received_date`, `putaway_completed_at`, `expected_qty`, `received_qty`, `accepted_qty`, `rejected_qty`, `on_time_flag`, `in_full_flag`, `dock_to_stock_hours`, `lead_time_days` | Incremental every 15 min |
| `analytics.fact_daily_warehouse_kpis` | `(kpi_date, warehouse_id)` | `total_on_hand`, `total_available`, `total_value_vnd`, `occupancy_pct`, `inbound_units`, `outbound_units`, `otif_pct`, `line_fill_rate_pct`, `qc_pass_rate_pct`, `ira_exact_pct`, `picks_per_hour`, `avg_dock_to_stock_hours`, `turnover_annualized`, `expiry_waste_vnd`, `open_critical_alerts` | Micro-batch (today) + Nightly finalization |
| `analytics.mart_abc_xyz_classification` | `(snapshot_date, warehouse_id, product_id)` | `usage_qty_90d`, `usage_value_90d`, `cumulative_value_pct`, `weekly_demand_mean`, `weekly_demand_cv`, `abc_class`, `xyz_class`, `matrix_cell` | Nightly |
| `analytics.mart_aging_dead_stock` | `(snapshot_date, warehouse_id, product_id)` | `qty_0_30`, `qty_31_60`, `qty_61_90`, `qty_91_180`, `qty_180_plus`, `total_value_vnd`, `days_since_last_outbound`, `status_flag`, `projected_expiry_waste_qty`, `projected_expiry_waste_vnd` | Nightly |
| `analytics.data_quality_results` | `id UUID PK` | `run_id`, `check_name`, `severity`, `status` (`PASS`/`WARN`/`FAIL`), `expected_metric`, `actual_metric`, `discrepancy_count`, `sample_details_json`, `checked_at` | Post-ELT & Nightly |

---

## 4. Milestone M3 Migration: Procurement, Supplier Scorecards & Workflow Automation

**Migration Target:** `20261208_05_procurement_and_workflow_automation.py`

### 4.1 Procurement & Supplier Evaluation Tables (6 Operational Tables + `inbound_orders` Extension)

```sql
CREATE TABLE supplier_products (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    supplier_id    UUID          NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    product_id     UUID          NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    supplier_sku   VARCHAR(64),
    unit_price     NUMERIC(15,2) NOT NULL DEFAULT 0 CHECK (unit_price >= 0),
    moq            NUMERIC(14,3) NOT NULL DEFAULT 1 CHECK (moq > 0),
    order_multiple NUMERIC(14,3) NOT NULL DEFAULT 1 CHECK (order_multiple > 0),
    lead_time_days INTEGER       NOT NULL DEFAULT 7 CHECK (lead_time_days >= 0),
    is_preferred   BOOLEAN       NOT NULL DEFAULT FALSE,
    is_active      BOOLEAN       NOT NULL DEFAULT TRUE,
    updated_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT uq_supplier_product UNIQUE (supplier_id, product_id)
);

CREATE TABLE purchase_requisitions (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pr_code       VARCHAR(40)   NOT NULL UNIQUE,
    warehouse_id  UUID          NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    source_type   VARCHAR(24)   NOT NULL DEFAULT 'MANUAL' CHECK (source_type IN ('MANUAL','REPLENISHMENT')),
    status        VARCHAR(24)   NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
                    'DRAFT','SUBMITTED','APPROVED','CONVERTED','REJECTED','CANCELLED')),
    needed_by     DATE          NOT NULL,
    total_est_vnd NUMERIC(15,2) NOT NULL DEFAULT 0 CHECK (total_est_vnd >= 0),
    notes         TEXT,
    requested_by  UUID          NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    approved_by   UUID          REFERENCES users(id) ON DELETE RESTRICT,
    row_version   INTEGER       NOT NULL DEFAULT 1,
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE TABLE purchase_requisition_items (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pr_id                 UUID          NOT NULL REFERENCES purchase_requisitions(id) ON DELETE CASCADE,
    product_id            UUID          NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    preferred_supplier_id UUID          REFERENCES suppliers(id) ON DELETE SET NULL,
    requested_qty         NUMERIC(14,3) NOT NULL CHECK (requested_qty > 0),
    est_unit_price        NUMERIC(15,2) NOT NULL DEFAULT 0 CHECK (est_unit_price >= 0)
);

CREATE TABLE purchase_orders (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    po_code                VARCHAR(40)   NOT NULL UNIQUE,
    pr_id                  UUID          REFERENCES purchase_requisitions(id) ON DELETE SET NULL,
    warehouse_id           UUID          NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    supplier_id            UUID          NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    status                 VARCHAR(24)   NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
                             'DRAFT','APPROVED','SENT','PARTIALLY_RECEIVED','RECEIVED','CLOSED','CANCELLED')),
    expected_delivery_date DATE          NOT NULL,
    total_amount           NUMERIC(15,2) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    notes                  TEXT,
    created_by             UUID          NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    approved_by            UUID          REFERENCES users(id) ON DELETE RESTRICT,
    sent_at                TIMESTAMPTZ,
    row_version            INTEGER       NOT NULL DEFAULT 1,
    created_at             TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX ix_po_wh_status_eta ON purchase_orders (warehouse_id, status, expected_delivery_date ASC);
CREATE INDEX ix_po_supplier      ON purchase_orders (supplier_id, status);

CREATE TABLE purchase_order_items (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    po_id         UUID          NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
    product_id    UUID          NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    ordered_qty   NUMERIC(14,3) NOT NULL CHECK (ordered_qty > 0),
    received_qty  NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (received_qty >= 0),
    cancelled_qty NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (cancelled_qty >= 0),
    unit_price    NUMERIC(15,2) NOT NULL DEFAULT 0 CHECK (unit_price >= 0)
);
CREATE INDEX ix_po_items_po_prod ON purchase_order_items (po_id, product_id);

-- Link existing inbound_orders to purchase_orders (backward compatible, nullable)
ALTER TABLE inbound_orders
  ADD COLUMN purchase_order_id UUID REFERENCES purchase_orders(id) ON DELETE RESTRICT,
  ADD COLUMN asn_number        VARCHAR(64),
  ADD COLUMN carrier_name      VARCHAR(120),
  ADD COLUMN vehicle_plate     VARCHAR(32);
CREATE INDEX ix_inbound_orders_po ON inbound_orders (purchase_order_id) WHERE purchase_order_id IS NOT NULL;

ALTER TABLE inbound_order_items
  ADD COLUMN purchase_order_item_id UUID REFERENCES purchase_order_items(id) ON DELETE RESTRICT;

CREATE TABLE supplier_scorecards (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    supplier_id           UUID         NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    period_start          DATE         NOT NULL,
    period_end            DATE         NOT NULL,
    total_orders          INTEGER      NOT NULL DEFAULT 0,
    on_time_delivery_pct  NUMERIC(5,2) NOT NULL DEFAULT 0,
    fill_rate_pct         NUMERIC(5,2) NOT NULL DEFAULT 0,
    qc_pass_rate_pct      NUMERIC(5,2) NOT NULL DEFAULT 0,
    avg_lead_time_days    NUMERIC(6,2),
    lead_time_stddev_days NUMERIC(6,2),
    recall_incidents      INTEGER      NOT NULL DEFAULT 0,
    composite_score       NUMERIC(5,2) NOT NULL DEFAULT 0 CHECK (composite_score >= 0 AND composite_score <= 100),
    tier                  VARCHAR(16)  NOT NULL CHECK (tier IN ('A','B','C','WATCHLIST','INSUFFICIENT_DATA')),
    computed_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_supplier_scorecard_period UNIQUE (supplier_id, period_start, period_end)
);

CREATE TABLE replenishment_suggestions (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    warehouse_id       UUID          NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    product_id         UUID          NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    supplier_id        UUID          REFERENCES suppliers(id) ON DELETE SET NULL,
    available_qty      NUMERIC(14,3) NOT NULL,
    in_flight_po_qty   NUMERIC(14,3) NOT NULL DEFAULT 0,
    dynamic_rop        NUMERIC(14,3) NOT NULL,
    recommended_qty    NUMERIC(14,3) NOT NULL CHECK (recommended_qty > 0),
    urgency            VARCHAR(16)   NOT NULL CHECK (urgency IN ('CRITICAL','HIGH','MEDIUM')),
    status             VARCHAR(24)   NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','CONVERTED_TO_PR','DISMISSED','EXPIRED')),
    pr_id              UUID          REFERENCES purchase_requisitions(id) ON DELETE SET NULL,
    rationale          TEXT,
    generated_at       TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX ix_replenishment_open ON replenishment_suggestions (warehouse_id, status, urgency) WHERE status = 'OPEN';
```

### 4.2 Workflow Automation, SLA, Exceptions & Scheduled Reports Tables (8 Tables)

- `approval_rules`, `approval_requests`, `approval_steps` (multi-level role thresholds & audit trail)
- `operational_exceptions` (short-pick / QC fail / transfer loss / expiry / scan mismatch disposition queue)
- `sla_policies`, `sla_instances` (deadline & escalation level tracker)
- `notification_outbox` (transactional email/webhook delivery queue with retry)
- `scheduled_reports`, `scheduled_report_runs` (cron-driven XLSX/PDF generation & history)

*(Exact columns match Track F specifications in [ADVANCED_FEATURE_SPECIFICATION.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/ADVANCED_FEATURE_SPECIFICATION.md).)*

---

## 5. Target Evolved Architecture ERD (Core + New Domains)

```mermaid
erDiagram
    WAREHOUSES ||--o{ WAREHOUSE_ZONES : contains
    WAREHOUSES ||--o{ PRODUCT_WAREHOUSE_POLICIES : configures
    WAREHOUSES ||--o{ PURCHASE_ORDERS : receives_for
    WAREHOUSES ||--o{ CYCLE_COUNT_SESSIONS : audits

    PRODUCTS ||--o{ PRODUCT_WAREHOUSE_POLICIES : has_policy
    PRODUCTS ||--o{ SUPPLIER_PRODUCTS : sourced_from
    PRODUCTS ||--o{ BATCHES : tracked_as
    SUPPLIERS ||--o{ SUPPLIER_PRODUCTS : supplies
    SUPPLIERS ||--o{ SUPPLIER_SCORECARDS : evaluated_by
    SUPPLIERS ||--o{ PURCHASE_ORDERS : fulfills

    PURCHASE_REQUISITIONS ||--o{ PURCHASE_ORDERS : converts_to
    REPLENISHMENT_SUGGESTIONS }o--o| PURCHASE_REQUISITIONS : generates
    PURCHASE_ORDERS ||--o{ INBOUND_ORDERS : partial_receives

    INBOUND_ORDERS ||--o{ BATCHES : creates
    BATCHES ||--o{ INVENTORY_STOCKS : stored_in
    WAREHOUSE_BINS ||--o{ INVENTORY_STOCKS : holds
    WAREHOUSE_BINS ||--o{ SCAN_VERIFICATIONS : verified_by

    CYCLE_COUNT_PLANS ||--o{ CYCLE_COUNT_SESSIONS : schedules
    CYCLE_COUNT_SESSIONS ||--o{ CYCLE_COUNT_LINES : counts
    CYCLE_COUNT_LINES }o--o| INVENTORY_ADJUSTMENTS : posts

    OUTBOUND_ORDERS ||--o{ PICK_TASKS : executes
    PICK_TASKS }o--|| BATCHES : authoritative_lot_link

    APPROVAL_RULES ||--o{ APPROVAL_REQUESTS : governs
    APPROVAL_REQUESTS ||--o{ APPROVAL_STEPS : sequences
    SLA_POLICIES ||--o{ SLA_INSTANCES : tracks

    BATCH_EVENTS ||--|| ANALYTICS_FACT_MOVEMENTS : watermark_elt
    INVENTORY_STOCKS ||--o{ ANALYTICS_DAILY_SNAPSHOT : nightly_eod
```

---

## 6. Partitioning, Archival & Zero-Downtime Migration Guidelines

1. **When to Partition (`batch_events`, `audit_logs`, `analytics.fact_inventory_movements`, `analytics.fact_inventory_daily_snapshot`):**
   - **Do NOT partition in M0–M3** while table sizes remain `< 10M rows` (~2–4 GB); well-chosen B-tree composite/partial indexes easily deliver `< 10ms` queries at this scale without partition-pruning overhead or PK rewrites.
   - **Trigger threshold (M4):** Once `batch_events` or `audit_logs` exceeds **10M rows** (or > 50% of `shared_buffers`), introduce monthly declarative range partitioning (`occurred_at` / `snapshot_date`) with `pg_partman` or a lightweight partition-creator job in `wms_worker`.
   - **Immediate retention hygiene (M0/M2):** Prune expired `refresh_tokens` (> 30d revoked/expired), `idempotency_keys` (> 24h), `rate_limit_buckets` (> 1h), and `job_runs` (> 90d) automatically via `wms_worker`.
2. **Zero-Downtime Alembic Execution Rules:**
   - All new columns added to existing 36 tables MUST be nullable OR provide a fast PostgreSQL 11+ metadata-only constant `DEFAULT` (never rewriting existing table heaps).
   - For production deployments with live traffic, create new indexes inside `with op.get_context().autocommit_block(): op.create_index(..., postgresql_concurrently=True)` and set `lock_timeout = '3s'` on `ALTER TABLE` migrations.
   - Every migration MUST implement a clean `downgrade()` tested via `alembic downgrade` → `alembic upgrade` in CI.
3. **Total Table Footprint Summary:**
   - Current: **36 tables** (`public`)
   - M0: +2 infrastructure tables (`idempotency_keys`, `rate_limit_buckets`) = **38 tables**
   - M1: +4 operational tables (`scan_verifications`, `cycle_count_*`) = **42 tables**
   - M2: +3 operational (`product_warehouse_policies`, `demand_forecasts`, `job_runs`) + 11 `analytics.*` tables = **45 `public` + 11 `analytics`**
   - M3: +7 procurement + 9 workflow/SLA/reports = **61 `public` + 11 `analytics`** (lean, normalized, zero microservices databases).

