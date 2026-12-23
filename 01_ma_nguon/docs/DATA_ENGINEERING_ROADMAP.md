# SmartWMS 3D — Data Engineering Roadmap

**Document Scope:** Phase 4 Structured Analytical Data Layer, Operational-vs-Analytical Separation, Incremental ELT Pipeline, and Automated Data Quality Framework
**Target Stack:** PostgreSQL 16 (`analytics` schema inside existing cluster) + Lightweight Python Worker (`wms_worker` reusing `backend/Dockerfile`)
**Guiding Principle:** *Real business and technical value—zero "data warehouse theater."*

---

## 1. Architectural Rationale: Why Separate OLTP & Analytics—and Why NOT Deploy an External Data Warehouse Yet

### 1.1 Concrete Problems with Querying Operational Tables Directly Today
Auditing the existing codebase exposed four real analytical failures caused by running BI directly on operational (`public.*`) tables:
1. **Historical Point-in-Time Inventory Is Impossible:** `inventory_stocks` stores mutable current balances only. Management cannot answer *"What was our total inventory value or cold-zone occupancy on October 15?"* or compute true **Inventory Turnover** ($\text{COGS} / \text{Avg Inventory Value}$) because no daily snapshot exists.
2. **Event Ledger Deltas Are Non-Summable:** `batch_events.quantity_delta` mixes physical movements with reservations and double-counts putaways (`RECEIVED +Q`, `PUTAWAY +Q`, `RESERVED -Q`, `DISPATCHED -Q`, `TRANSFER_OUT -Q`, `TRANSFER_IN +R`, `ADJUSTED -(Q-R)`). Summing `batch_events` does not equal `inventory_stocks.qty_on_hand`.
3. **OLTP Load Amplification:** Loading `DashboardPage.tsx` fires **9 simultaneous queries** against transactional tables—including a full-SKU EWMA demand forecast across `outbound_order_items` and a 100-row client-side ledger scan (`DashboardPage.tsx:150-204`). Running heavy multi-month `BC01`–`BC06` joins concurrently with `SELECT ... FOR UPDATE` floor transactions degrades picking/putaway latency.
4. **Inconsistent Metric Definitions:** `dashboard_overview` hardcodes a 30-day expiry window, `BC02` includes zero-stock depleted batches, `BC04` dumps static `suppliers` master data, and `DashboardPage`'s movement chart drops all history beyond the latest 100 ledger rows across all warehouses.

### 1.2 Why an In-Cluster PostgreSQL `analytics` Schema Beats Snowflake / ClickHouse / Airflow at This Scale
For SmartWMS 3D's target enterprise SME/mid-market footprint (**1–10 warehouses, 1K–50K SKUs, 50K–5M stock movements/year, 50–500 users**):

| Option | Operational Cost & Complexity | Query Speed (< 5M rows) | Verdict |
|---|---|---|---|
| **PostgreSQL 16 `analytics` Schema + Incremental SQL ELT (`wms_worker`)** | Zero extra infrastructure; same Alembic migrations, backups, Docker Compose, and SQLAlchemy skills; isolated via `wms_analytics_ro` DB role | **< 20–50 ms** on indexed daily facts & marts | **RECOMMENDED NOW (M2)** |
| PostgreSQL Streaming Read Replica | 1 extra DB container; offloads heavy BI queries & exports without ETL duplication | **< 20–50 ms** with zero OLTP CPU impact | **POSTPONE (M4)** — trigger when BI read CPU > 30% or > 50 concurrent BI users |
| External DWH (ClickHouse / Snowflake / BigQuery) + Airflow + dbt + Kafka | 4–6 extra services, CDC connectors, schema-sync drift, cloud egress bills, dedicated Data Eng ops team | Overkill for < 10M rows (~2 GB total data) | **UNNECESSARY** — reject at current scale |

**Quantitative Graduation Triggers (When to Evolve Beyond Single-Node PG `analytics`):**
- Add a **PostgreSQL Read Replica** when: `analytics.*` queries exceed 30% of primary CPU OR peak concurrent BI/export users > 50.
- Add **Monthly Declarative Partitioning** when: `batch_events` or `analytics.fact_inventory_movements` exceeds **10M rows**.
- Evaluate **DuckDB (embedded Parquet archive) or ClickHouse** ONLY if historical event retention surpasses **50M+ rows** with multi-year ad-hoc OLAP slicing.

---

## 2. End-to-End Incremental ELT Pipeline Architecture

```mermaid
flowchart LR
    subgraph OLTP["Operational Layer (public.* — ACID)"]
        BE["batch_events\n(sequence_no PK)"]
        IS["inventory_stocks\n(Live Balances)"]
        OPS["inbound / outbound /\npick_tasks / qc / transfers"]
        CC["cycle_count_lines /\ninventory_adjustments"]
    end

    subgraph ELT["Incremental ELT (wms_worker + pg_try_advisory_lock)"]
        WM["analytics.etl_watermarks\n(last_sequence_no / updated_at)"]
        MB["15-Min Micro-Batch\nMovements, Fulfillment,\nReceiving, Batch Lifecycle"]
        NG["Nightly 00:15 UTC\nEOD Snapshot, ABC-XYZ,\nAging, Scorecards, KPIs"]
        DQ["8-Check Automated\nData Quality Suite"]
    end

    subgraph OLAP["Analytical Layer (analytics.* — Read-Only BI Role)"]
        FM["fact_inventory_movements"]
        FS["fact_inventory_daily_snapshot"]
        FL["fact_batch_lifecycle"]
        FO["fact_order_fulfillment\n& fact_receiving_qc"]
        FK["fact_daily_warehouse_kpis"]
        MT["Curated Reporting Marts\n(ABC-XYZ, Aging, Scorecards)"]
        DQR["data_quality_results"]
    end

    subgraph Consumers["API & Reporting Consumers"]
        DASH["Dashboard & BI APIs\n(< 50ms)"]
        EXP["Unicode XLSX / PDF\n& Scheduled Reports"]
        TWIN["3D Digital Twin\nHeatmaps (Velocity/Aging)"]
        ALRT["System Alerts\n(on DQ FAIL)"]
    end

    BE --> WM --> MB
    OPS --> MB
    IS --> NG
    CC --> NG

    MB --> FM & FL & FO & FK
    NG --> FS & FK & MT
    FM & FS & FO & FK --> DQ --> DQR

    FK & FO & MT --> DASH & EXP
    MT --> TWIN
    DQR -->|"FAIL -> HIGH Alert"| ALRT
```

---

## 3. Core Data Engineering Components (8 Evaluated Areas)

### 3.1 Inventory Transaction Event History (`analytics.fact_inventory_movements`)
Because `public.batch_events` is append-only (protected by trigger) and historical rows must never be mutated, the ELT layer normalizes `batch_events` into a **clean, mathematically summable physical movement fact table** watermarked strictly by `batch_events.sequence_no`:

| Source `batch_events.event_type` | Physical Effect on Warehouse SOH | Normalized `movement_type` | `signed_physical_qty` Rule |
|---|---|---|---|
| `RECEIVED` | + Physical stock enters warehouse | `INBOUND_RECEIPT` | `+ABS(quantity_delta)` (at `to_bin_id`) |
| `PUTAWAY` | 0 Net warehouse change (bin-to-bin move) | `BIN_MOVE_OUT` + `BIN_MOVE_IN` | Emits paired bin rows: `-Q` at `from_bin_id`, `+Q` at `to_bin_id` (warehouse sum = `0`!) |
| `DISPATCHED` | − Physical stock leaves warehouse | `OUTBOUND_DISPATCH` | `-ABS(quantity_delta)` (at `from_bin_id`) |
| `TRANSFER_OUT` | − Stock leaves source bin/warehouse | `TRANSFER_OUT` | `-ABS(quantity_delta)` (at `from_bin_id`) |
| `TRANSFER_IN` | + Stock arrives at dest bin/warehouse | `TRANSFER_IN` | `+ABS(quantity_delta)` (at `to_bin_id`) |
| `ADJUSTED` | ± Physical variance (cycle count / damage / loss) | `ADJUSTMENT` | Signed `quantity_delta` (deduplicated against transfer transit variance so loss is counted **once**) |
| `RETURNED` | − Returned to vendor / + Customer return | `RETURN_OUT` / `RETURN_IN` | Signed `quantity_delta` |
| `RESERVED`, `RELEASED`, `PICKED`, `SHORT_PICKED`, `QC_*`, `QUARANTINED`, `RECALL_HOLD`, `RECALLED` | 0 Physical `qty_on_hand` change (status/reservation lifecycle only) | **Excluded from physical movement sum** *(routed to `fact_batch_lifecycle`)* | `0` (not inserted into physical sum) |

**Result:** For every warehouse and bin, `SUM(signed_physical_qty)` reconciles **100%** with `public.inventory_stocks.qty_on_hand`, enabling exact historical stock reconstruction and audit-proof stock valuation movements (`value_delta_vnd = signed_physical_qty * batches.unit_cost`).

### 3.2 Historical Inventory Snapshots (`analytics.fact_inventory_daily_snapshot`)
- **Capture Schedule:** Executed nightly at **00:15 UTC** (configurable via `system_settings.display_timezone` cutoff) under advisory lock `pg_try_advisory_lock(84290201)`.
- **Grain:** `(snapshot_date, warehouse_id, product_id, batch_status)` — compact (~2K–200K rows/year for 500–5,000 active SKU-warehouse pairs, < 40 MB/year!).
- **Metrics Captured:** `qty_on_hand`, `qty_reserved`, `qty_quarantined`, `qty_available`, `inventory_value_vnd` (`SUM(qty_on_hand * batch.unit_cost)`), `occupied_bins`, `avg_age_days`, `expiring_30d_qty`, `expiring_30d_value_vnd`, `expired_qty`, `expired_value_vnd`.
- **Idempotency & Backfill:** Uses `INSERT ... ON CONFLICT (snapshot_date, warehouse_id, product_id, batch_status) DO UPDATE` so re-running a date is safe. Includes a one-time **historical backfill script** (`scripts/backfill_analytics.py`) walking backward from live `inventory_stocks` via normalized `fact_inventory_movements` over the past 90 days so Inventory Turnover and trend charts work immediately upon deployment.

### 3.3 Batch Lifecycle Events (`analytics.fact_batch_lifecycle`)
- **Grain:** 1 row per `batch_id`, incrementally updated whenever new `batch_events` arrive for that batch.
- **Milestones & Cycle Times Extracted:**
  - `received_at` (`RECEIVED`) → `qc_completed_at` (`QC_PASSED`/`QC_FAILED`/`QC_CONDITIONAL`) → `first_putaway_at` (`PUTAWAY`) → `first_pick_at` (`PICKED`) → `depleted_at` (last `DISPATCHED` reaching 0).
  - Derived operational metrics: `qc_turnaround_hours`, `dock_to_stock_hours` (`first_putaway_at - received_at`), `dwell_days` (`COALESCE(depleted_at, now()) - received_at`), `wasted_qty` & `waste_value_vnd` (expired + scrapped + QC failed), `recalled_flag`, and **`fefo_compliant_flag`** (checks whether any earlier-expiring `RELEASED` batch of the same SKU in the same warehouse had available stock when this batch was picked!).

### 3.4 Order Fulfillment & Receiving Fact Tables (`fact_order_fulfillment`, `fact_receiving_qc`)
- **`analytics.fact_order_fulfillment`:** Incrementally upserted whenever `outbound_orders.updated_at > watermark`. Computes `lines_requested`, `lines_filled_in_full`, `units_requested`, `units_picked`, `units_short`, `on_time_flag` (`dispatched_at::date <= sales_orders.due_date`), `in_full_flag` (`units_picked >= units_requested`), `otif_flag` (`on_time AND in_full`), `order_cycle_hours` (`dispatched_at - created_at`), and `pick_duration_minutes` (`SUM(pick_tasks.completed_at - started_at)`).
- **`analytics.fact_receiving_qc`:** Incrementally upserted whenever `inbound_orders.updated_at > watermark` or `quality_inspections.inspected_at > watermark`. Computes `on_time_flag` (`received_at::date <= expected_date`), `in_full_flag` (`accepted_qty >= expected_qty`), `dock_to_stock_hours`, `qc_pass_rate`, and supplier empirical lead time (`received_at::date - purchase_orders.created_at::date`).

### 3.5 Daily Warehouse KPIs (`analytics.fact_daily_warehouse_kpis`)
Pre-aggregated daily summary table per `(kpi_date, warehouse_id)` consolidating:
- **Inventory:** `total_on_hand`, `total_available`, `total_value_vnd`, `occupancy_pct`, `turnover_annualized`, `dio_days`
- **Throughput & Productivity:** `inbound_units`, `outbound_units`, `picks_completed`, `picks_per_hour`, `avg_dock_to_stock_hours`
- **Service & Quality:** `otif_pct`, `line_fill_rate_pct`, `qc_pass_rate_pct`, `ira_exact_pct`, `ira_tolerance_pct`
- **Risk & Waste:** `expiry_exposure_30d_vnd`, `expiry_waste_vnd`, `open_critical_alerts`, `sla_compliance_pct`

**Performance Impact:** Replaces the 9-query OLTP `DashboardPage` waterfall with **1 indexed range scan (`< 15 ms`)** across any 30/90/365-day window and warehouse filter.

### 3.6 Curated Reporting Datasets (Marts)
1. **`analytics.mart_abc_xyz_classification`:** Nightly Pareto + weekly-CV 3×3 matrix powering Inventory Intelligence, 3D Velocity Heatmap, Slotting, and Cycle Count scheduling.
2. **`analytics.mart_aging_dead_stock`:** Nightly aging brackets (`0–30 / 31–60 / 61–90 / 91–180 / 180+`), dead stock flags, and expiry-before-sellout risk powering Aging BI and 3D Aging Heatmap.
3. **`public.supplier_scorecards` (fed by `fact_receiving_qc`):** Monthly/rolling 90-day vendor evaluation powering upgraded `BC04` and procurement supplier ranking.
4. **Curated Reporting Views (`analytics.vw_report_bc01` .. `vw_report_bc06`):** Clean, parameterized SQL views backing all XLSX/PDF exports and Scheduled Reports so UI cards, JSON responses, Excel files, and PDF files read identical reconciled figures.

### 3.7 Incremental Processing & Orchestration Rules
- **Watermarking (`analytics.etl_watermarks`):**
  - Append-only tables (`batch_events`, `audit_logs`): strictly monotonic `BIGINT` cursor (`WHERE sequence_no > last_sequence_no ORDER BY sequence_no ASC LIMIT 10000`). Zero missed late-arriving rows.
  - Mutable operational tables (`inbound_orders`, `outbound_orders`, `quality_inspections`, `cycle_count_sessions`): `updated_at` watermark with a **5-minute safety overlap window** (`WHERE updated_at >= last_updated_at - INTERVAL '5 minutes'`) paired with idempotent `ON CONFLICT DO UPDATE` so in-flight transactions committed out-of-order are never skipped!
- **Single-Leader Execution:** `wms_worker` acquires a dedicated PostgreSQL session advisory lock (`pg_try_advisory_lock`) per job name and logs every execution into `public.job_runs` (`started_at`, `duration_ms`, `records_processed`, `status`, `error_message`).
- **Cadence:**
  - **Every 15 minutes:** `elt_incremental_facts` (movements, fulfillment, receiving, batch lifecycle, today's KPIs).
  - **Nightly 00:15 UTC:** `elt_nightly_snapshot_and_marts` (EOD inventory snapshot, ABC–XYZ, aging/dead stock, supplier scorecards, forecast refresh, full DQ suite).

### 3.8 Automated Data Quality (DQ) Framework (`analytics.data_quality_results`)
Executed automatically after every nightly ELT run (and runnable on-demand by `SUPER_ADMIN` / `VIEWER_AUDITOR`):

| # | DQ Check Name | Validation Rule | Severity | Auto-Remediation / Action |
|---:|---|---|---:|---|
| 1 | `DQ_STOCK_CONSERVATION` | `SUM(fact_inventory_movements.signed_physical_qty)` per warehouse == `SUM(inventory_stocks.qty_on_hand)` (tolerance `0.000`) | **CRITICAL** | Emit deduplicated `DATA_QUALITY_BREACH` alert to `SUPER_ADMIN` & `INVENTORY_CONTROLLER` |
| 2 | `DQ_STOCK_INVARIANT_NONNEG` | Zero rows where `qty_available < 0` or `qty_reserved + qty_quarantined > qty_on_hand` | **CRITICAL** | Alert `SUPER_ADMIN` immediately |
| 3 | `DQ_PICK_TO_OUTBOUND_PARITY` | For every `DISPATCHED` outbound order: `SUM(pick_tasks.qty_picked) == SUM(outbound_order_items.picked_qty)` | **HIGH** | Flag discrepant orders in `sample_details_json` |
| 4 | `DQ_SNAPSHOT_FRESHNESS` | Yesterday's `fact_inventory_daily_snapshot` exists for 100% of active warehouses with stock | **HIGH** | Auto-retry snapshot job once; alert if still missing |
| 5 | `DQ_EXPIRED_STILL_RELEASED` | Zero `batches` with `expiry_date <= CURRENT_DATE` and `status = 'RELEASED'` (verifies auto-expire worker health) | **HIGH** | Trigger `auto_expire_batches` job + alert `QC_INSPECTOR` |
| 6 | `DQ_STALE_OPERATIONAL_STATES` | Detects `IN_TRANSIT` transfers > 7d, `PENDING_QC` > 48h, `ALLOCATED` outbounds > 72h | **WARNING** | Feed SLA breach & exception queue |
| 7 | `DQ_VALUATION_COMPLETENESS` | Active stock batches (`qty_on_hand > 0`) with `unit_cost = 0` or > 10× category median | **WARNING** | Alert `WAREHOUSE_MANAGER` to review cost accuracy |
| 8 | `DQ_ELT_WATERMARK_LAG` | `MAX(batch_events.sequence_no) - etl_watermarks.last_sequence_no < 5000` and last run < 60 min | **HIGH** | Alert `SUPER_ADMIN` (`wms_worker` health warning) |

---

## 4. Analytical Rollout Sequence (Integrated into Master Roadmap)

1. **M0 Prerequisite:** Fix `updated_at` DB triggers, fix `override_qc_inspection` / `dispatch_outbound_order` / transfer variance accounting so source OLTP data is clean before building analytics on top of it.
2. **M2 Core Build:** Create `analytics` schema + `wms_analytics_ro` role, deploy `wms_worker`, run historical 90-day backfill, wire incremental 15-min & nightly ELT jobs, activate all 8 automated DQ checks, and re-point Dashboard + BI + Inventory Intelligence APIs to `analytics.*`.
3. **M3 Expansion:** Connect `supplier_scorecards`, `scheduled_reports`, and 3D Digital Twin Velocity/Aging heatmaps directly to `analytics.*` curated marts.

