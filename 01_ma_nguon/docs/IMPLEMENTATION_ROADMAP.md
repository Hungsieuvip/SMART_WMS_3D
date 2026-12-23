# SmartWMS 3D — Master Prioritization & Implementation Roadmap

**Document Scope:** Phase 5 Prioritized Evolution Plan, Weighted Scoring Matrix, Scope Recommendations (`Implement Now` / `Postpone` / `Unnecessary`), Milestones, Exit Criteria, and Approval Gate
**Prerequisite Reading:** [SYSTEM_MATURITY_ASSESSMENT.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/SYSTEM_MATURITY_ASSESSMENT.md) · [FEATURE_GAP_ANALYSIS.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/FEATURE_GAP_ANALYSIS.md) · [ADVANCED_FEATURE_SPECIFICATION.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/ADVANCED_FEATURE_SPECIFICATION.md) · [DATABASE_EVOLUTION_PLAN.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/DATABASE_EVOLUTION_PLAN.md) · [API_EVOLUTION_PLAN.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/API_EVOLUTION_PLAN.md) · [DATA_ENGINEERING_ROADMAP.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/DATA_ENGINEERING_ROADMAP.md)

> [!IMPORTANT]
> **EXECUTION STATUS: PLANNING COMPLETE — AWAITING APPROVAL.**
> Zero application source code has been modified. Review the prioritization, scope boundaries, and milestone sequence below before approving Milestone M0 execution.

---

## 1. Weighted Prioritization Framework

Every proposed enhancement is scored on a **1–5 scale** across five weighted enterprise criteria:

| Criterion | Weight | What a Score of 5 Means |
|---|:---:|---|
| **1. Business Value (BV)** | **25%** | Directly reduces shrinkage, stockouts, expiry waste, labor cost, or unlocks core enterprise WMS workflows. |
| **2. Data Integrity (DI)** | **25%** | Prevents stock corruption, recall blind spots, overselling, deadlocks, or un-reconcilable financial ledgers. |
| **3. Security Importance (SEC)** | **20%** | Closes active DoS, IDOR, auth/session, injection, or multi-worker isolation vulnerabilities. |
| **4. Operational Usefulness (OPS)** | **15%** | Eliminates daily warehouse-floor friction for receivers, pickers, QC inspectors, and supervisors. |
| **5. Technical Feasibility (FEAS)** | **15%** | Clean fit into existing FastAPI + PostgreSQL 16 + React/R3F monolith with low regression risk. |

$$\text{Priority Score} = 0.25(\text{BV}) + 0.25(\text{DI}) + 0.20(\text{SEC}) + 0.15(\text{OPS}) + 0.15(\text{FEAS})$$

---

## 2. Master Feature Prioritization Matrix

| Rank | ID | Enhancement | BV (25%) | DI (25%) | SEC (20%) | OPS (15%) | FEAS (15%) | **Weighted Score** | Complexity | Target Milestone | Recommendation |
|---:|---|---|---:|---:|---:|---:|---:|:---:|:---:|:---:|---|
| 1 | **ENH-F0.1** | Inventory Integrity, Lock Order, Multi-Batch Recall & DB Index/Trigger Hardening | 4.5 | **5.0** | 4.0 | 4.5 | 4.0 | **4.45** | Med–High | **M0** | **IMPLEMENT NOW** |
| 2 | **ENH-F0.2** | Multi-Worker PG `LISTEN/NOTIFY` WS Sync, Security, Auth Refresh & UTF-8 Exports | 4.0 | 4.0 | **5.0** | 4.5 | 4.0 | **4.28** | Medium | **M0** | **IMPLEMENT NOW** |
| 3 | **ENH-B.1–B.2** | Barcode / Batch QR / Location QR + Scan-Verified Receiving, Putaway, Pick & Transfer | **5.0** | 4.5 | 3.5 | **5.0** | 4.0 | **4.43** | Medium | **M1** | **IMPLEMENT NOW** |
| 4 | **ENH-F0.3** | Floor UI Fixes (Multi-Item Inbound, Pick Bin/Batch Display), 23 Missing UI Endpoints & `React.lazy` | 4.5 | 4.0 | 3.5 | **5.0** | 4.5 | **4.25** | Medium | **M1** | **IMPLEMENT NOW** |
| 5 | **ENH-B.3** | Structured Cycle Counting (Plans, Blind Counts, Recounts, IRA) | 4.5 | **5.0** | 3.0 | 4.5 | 4.0 | **4.25** | Medium | **M1** | **IMPLEMENT NOW** |
| 6 | **ENH-G.1** | CI/CD Pipeline, Coverage Gates, Prometheus `/metrics`, Backup Verification & E2E Tests | 3.5 | 4.5 | 4.5 | 3.5 | 4.5 | **4.10** | Low–Med | **M0–M1** | **IMPLEMENT NOW** |
| 7 | **DATA-M2** | PostgreSQL `analytics` Schema, Watermarked ELT (`wms_worker`), Daily Snapshots & 8 DQ Checks | 4.5 | **5.0** | 3.0 | 4.0 | 4.5 | **4.25** | Medium | **M2** | **IMPLEMENT NOW** |
| 8 | **ENH-A.1–A.3** | Advanced Inventory Intelligence (ABC–XYZ, Aging, Dead Stock, Stat SS/ROP, Turnover, Stockout/Overstock) | **5.0** | 4.0 | 2.0 | 4.5 | 4.5 | **4.00** | Medium | **M2** | **IMPLEMENT NOW** |
| 9 | **ENH-E.1** | Unified BI KPIs (OTIF, Productivity, Receiving/Dispatch, IRA, Expiry/Waste) & Report Overhaul | **5.0** | 4.0 | 2.5 | 4.5 | 4.5 | **4.10** | Medium | **M2** | **IMPLEMENT NOW** |
| 10 | **ENH-C.1–C.3** | Procurement (PR → PO → Partial Expected Receiving), Supplier Scorecards & Replenishment-to-PR | **5.0** | 4.0 | 3.0 | 4.5 | 3.5 | **4.05** | Med–High | **M3** | **IMPLEMENT NOW** |
| 11 | **ENH-F.1–F.2** | Multi-Level Approvals, Exceptions, Live `WS /ws/alerts`, SLA Tracking, Escalations & Scheduled Reports | 4.5 | 4.0 | 4.0 | 4.5 | 3.5 | **4.13** | Med–High | **M3** | **IMPLEMENT NOW** |
| 12 | **ENH-D.1–D.2** | Advanced 3D Digital Twin (Aisle Picking Paths, Real DB Playback, Velocity/Aging Heatmaps, What-If Preview, 3D Perf) | 4.0 | 3.5 | 2.5 | 4.5 | 3.0 | **3.50** | High | **M3** | **IMPLEMENT NOW** |
| 13 | **M4-OPS** | Packing Stations, Carrier Shipping, Customer Master/RMA, Multi-UOM GS1-128 | 3.5 | 3.0 | 2.0 | 3.5 | 3.0 | **3.00** | High | **M4** | **POSTPONE** |
| 14 | **M4-ML** | ML Demand Forecasting (Prophet/LightGBM) & Stochastic Discrete-Event 3D Simulator | 3.0 | 2.5 | 1.5 | 2.5 | 2.0 | **2.35** | High | **M4** | **POSTPONE** |
| 15 | **M4-SCALE** | Warehouse-Scoped Multi-Tenant RBAC, PG Read Replica, Table Partitioning, Redis | 3.0 | 3.0 | 3.5 | 2.5 | 3.0 | **3.03** | Medium | **M4** | **POSTPONE (Trigger-Based)** |

---

## 3. Clear Scope Recommendations: Now vs. Postpone vs. Unnecessary

### A. IMPLEMENT NOW (Milestones M0 → M3)
- **M0 (Safety & Production Readiness):** Fix every critical data-integrity, concurrency, multi-worker, security, and DB indexing defect discovered in Phase 1. Without M0, new features build on faulty foundations.
- **M1 (Operational & Floor Excellence):** Make daily warehouse operations genuinely usable end-to-end—fix multi-item receiving/putaway and pick-task display, wire the 23 missing UI endpoints, split the 1.92 MB frontend bundle, deploy Barcode/Batch QR/Location QR scanning verification, and add Structured Cycle Counting.
- **M2 (Data Engineering, Inventory Intelligence & BI):** Stand up the in-cluster PostgreSQL `analytics` schema + lightweight `wms_worker` + automated DQ suite, then deliver ABC–XYZ, Aging/Dead Stock, Statistical Safety Stock/ROP, Turnover, Stockout/Overstock Risk, and real BI KPIs replacing the stubbed `BC04` and 9-query OLTP dashboard.
- **M3 (Procurement, Workflow Automation & True 3D Digital Twin):** Close the replenishment loop with PR/PO/Partial Expected Receiving and Supplier Scorecards; automate governance with Multi-Level Approvals, Exceptions, SLA/Escalations, Live Alert Push, and Scheduled Reports; and upgrade the 3D Digital Twin from synthetic demos to real aisle-aware picking paths, real DB playback, multi-layer heatmaps, and deterministic what-if simulation.

### B. POSTPONE (Milestone M4 — Only After Production Adoption / Volume Triggers)
1. **Warehouse-Scoped Multi-Tenant RBAC & Custom Role Builder UI:** Defer unless users operate legally separate warehouse branches requiring strict cross-warehouse access isolation immediately.
2. **ML Demand Forecasting (Prophet / LightGBM):** Defer until ≥ 12 months of clean `analytics.fact_inventory_daily_snapshot` history exist; Holt + Croston SBA + WAPE backtesting in M2 outperforms ML on short/sparse series.
3. **Stochastic Discrete-Event 3D Operational Simulation (Forklift Queues / Labor Monte Carlo):** Deterministic What-If Slotting/Rebalance/Capacity simulation in M3 delivers most practical value; build stochastic simulation only if layout engineering becomes a primary product focus.
4. **Packing Stations, Carrier Labels, Customer Master/RMA & Multi-UOM GS1-128:** Valuable for high-volume 3PL/e-commerce fulfillment, secondary to core inventory & warehouse management.
5. **Redis, PostgreSQL Read Replica & Declarative Table Partitioning:** Introduce strictly when telemetry triggers hit (`> 4` backend replicas, BI read CPU `> 30%`, or `batch_events > 10M` rows).

### C. UNNECESSARY FOR INTENDED SCALE (Explicitly Do Not Build)
- **Microservices / Kafka / RabbitMQ / Celery:** Modular FastAPI monolith + 1 lightweight `wms_worker` sharing PostgreSQL preserves ACID inventory transactions with 1/10th the failure modes.
- **External Data Warehouse (Snowflake / BigQuery / ClickHouse) & Apache Airflow / Spark:** Zero ROI below 10M+ events/year; PostgreSQL 16 `analytics.*` covers all BI/reporting requirements cleanly.
- **Kubernetes / Service Mesh:** Docker Compose + managed PostgreSQL (or single-cluster PaaS) matches project scale cleanly.
- **Blockchain Traceability / VR Headsets / ERP Accounting GL:** Out of scope and high maintenance drag.

---

## 4. Phased Milestone Delivery Plan

```mermaid
flowchart LR
    M0["M0: Hardening & Integrity\n(2–3 Weeks)\nFix 7 ACID Bugs, Security,\nMulti-Worker WS, Indexes, CI"]
    M1["M1: Floor Ops & Scanning\n(3–4 Weeks)\nMulti-Item UI, 23 APIs, Lazy Bundle,\nBarcode/QR Verify, Cycle Count"]
    M2["M2: Data Eng, Intel & BI\n(3–4 Weeks)\nanalytics.* ELT, wms_worker, DQ,\nABC-XYZ, Aging, SS/ROP, BI KPIs"]
    M3["M3: Procurement, 3D & Auto\n(4–5 Weeks)\nPR/PO, Scorecards, Real 3D Paths &\nPlayback, Multi-Approval, SLA"]
    M4["M4: Scale-Up (Optional)\nTrigger-Driven:\nRead Replica, ML, Packing/RMA"]

    M0 --> M1 --> M2 --> M3 -.->|"Volume / Business Triggers"| M4
```

### Milestone M0 — Production Safety, Data Integrity & Security Hardening (~2–3 Weeks)
- **Objectives:** Eliminate all critical stock corruption, deadlock, security, and multi-worker failure modes; establish automated CI quality gates.
- **Key Deliverables:**
  1. Alembic Migration `02`: trigger fixes (`UPDATE OF`, `BEFORE TRUNCATE`, `updated_at`, approved-adjustment immutability, `UNIQUE NULLS NOT DISTINCT` alert dedup), `row_version`, `warehouses.scene_sequence`, `idempotency_keys`, `rate_limit_buckets`, `refresh_tokens.family_id`, +22 missing indexes & pruning 8 redundant/unused indexes.
  2. Backend ACID & Traceability fixes: canonical global lock hierarchy (fixing AB-BA deadlock + Level/Rack TOCTOU + document header `FOR UPDATE`), `override_qc_inspection` quarantine sync, `dispatch_outbound_order` `flush()` `DEPLETED` fix, multi-batch `PickTask`-based traceability & recall + active-pick cancellation on recall, transfer loss `InventoryAdjustment` auto-posting, `stock-transfers/{id}/cancel`, and 10 missing audit logs.
  3. Security & Multi-Worker fixes: PostgreSQL `LISTEN/NOTIFY` cross-worker WS sync + short-lived WS ticket auth (`POST /auth/ws-ticket`), `--forwarded-allow-ips` + shared rate limiter, `X-Request-ID` sanitization, refresh token `FOR UPDATE` + reuse family revocation + logout `token_version` bump, sanitized error handler + full 500 logging, strict Excel formula sanitizer, UTF-8 DejaVuSans unlimited-row PDF exporter, `asyncio.to_thread()` for Argon2/QR/PDF/XLSX, typed `system_settings`, layout warehouse ownership check.
  4. Frontend auth & stability fixes: fix `/auth/me` refresh bug + cross-tab token refresh lock + blob refresh retry, add React `ErrorBoundary`, `React.lazy` code splitting (cutting initial bundle from 1.92 MB → < 450 KB), fix `NotificationsPage` cache key & `QualityControlPage` `qc:inspect` permission check.
  5. DevOps/QA: `.github/workflows/ci.yml` (`ruff`, `mypy`, `pytest --cov`, `tsc`, `vitest`, `vite build`), fix `migrate_controlled.py` advisory lock scope, close critical backend concurrency/security test gaps + Vitest `httpClient` tests.
- **Exit Criteria (Definition of Done):**
  - Zero AB-BA deadlocks and zero overselling under 10-way concurrent `asyncio.gather` tests.
  - 2-worker Docker Compose test proves 100% of WS events reach clients across workers with monotonic sequence numbers.
  - Multi-batch FEFO split-lot recall test captures 100% of affected batches/customers and cancels open picks.
  - CI pipeline green; backend coverage ≥ 75%; initial `/login` JS payload < 500 KB.

### Milestone M1 — Operational Completeness, Barcode/QR Floor Ops & Cycle Counting (~3–4 Weeks)
- **Objectives:** Make every warehouse floor workflow fast, accurate, scan-verified, and fully integrated between backend and UI.
- **Key Deliverables:**
  1. Fix & complete existing operational UX: multi-item Create/Receive/Putaway in `InboundPage` (fixing partial receive/putaway status bugs), guided Pick modal displaying Bin Code + Batch Code + Expiry + `start` timestamp in `OutboundPage`, full `SalesOrder` detail/confirm/cancel/spawn-outbound workflow, wire all remaining unintegrated backend CRUD endpoints (`PATCH`/`DELETE`, 4-level topology manager, `change-password`, `InventoryPage` Ledger tab & Reject adjustment, Recall close, `GET /optimization/runs/{id}`), wire all pagination `search`/`sort_by`/`sort_dir` parameters & paginate all 8 unbounded endpoints.
  2. Alembic Migration `03`: `warehouse_bins.location_qr_token`, `scan_verifications`, `cycle_count_plans`, `cycle_count_sessions`, `cycle_count_lines`.
  3. Barcode & QR Floor Operations: HMAC-verified `POST /scan/resolve` & `/scan/verify`, printable Bin & Batch QR PDF label sheets, reusable `<ScanInput />` (keyboard-wedge + mobile camera), scan-verified Receiving, Putaway, Picking, and Transfer modes with `scan:override` audit trail.
  4. Structured Cycle Counting: ABC/Zone count plans, blind count sessions (redacting `system_qty` from counter API responses), automatic recount triggers above tolerance, Maker-Checker variance posting, and IRA metrics.
  5. QA & Backup: Playwright browser E2E suite for 5 core flows + `scripts/verify_backup_restore.sh` automated backup verification + retention rotation.
- **Exit Criteria (Definition of Done):**
  - Zero remaining "technically implemented but unintegrated" core CRUD endpoints.
  - End-to-end floor receiving → putaway → picking → transfer passes with Location QR + Batch QR verification and rejects mismatched scans with `409 SCAN_MISMATCH`.
  - Blind cycle count hides system qty from counter role, triggers recount above tolerance, and reconciles stock 100% on approval.
  - Playwright E2E + backend coverage ≥ 80% green in CI.

### Milestone M2 — Data Engineering Core, Advanced Inventory Intelligence & BI (~3–4 Weeks)
- **Objectives:** Establish clean operational-vs-analytical separation and deliver high-ROI inventory intelligence and executive BI.
- **Key Deliverables:**
  1. Alembic Migration `04`: `products` intelligence columns, `product_warehouse_policies`, `demand_forecasts`, `job_runs`, and the 11-table `analytics.*` schema + `wms_analytics_ro` DB role.
  2. Lightweight Background Worker (`wms_worker` container in `docker-compose.yml` reusing backend image): advisory-locked incremental 15-minute ELT (`fact_inventory_movements`, `fact_order_fulfillment`, `fact_receiving_qc`, `fact_batch_lifecycle`, `fact_daily_warehouse_kpis`), nightly EOD `fact_inventory_daily_snapshot`, automated hourly BR-10 expiry blocking, 8-check automated Data Quality suite, and 90-day historical backfill script.
  3. Advanced Inventory Intelligence: automated 3×3 ABC–XYZ classification, Inventory Aging & Dead Stock detection (with expiry-before-sellout risk), fixed Holt/Croston/EWMA Demand Forecasting with WAPE backtesting, per-warehouse statistical Safety Stock & Dynamic ROP (fixing in-flight double-counting!), Inventory Turnover/DIO, Stockout & Overstock Risk workspaces.
  4. Business Intelligence & Observability: refactor `DashboardPage` from 9 OLTP queries to 2 fast `analytics.*` calls (< 50ms) with consistent warehouse/date filtering; build BI views (Fulfillment/OTIF, Receiving, Dispatch, Productivity, Inventory Accuracy, Expiry & Waste); replace stubbed `BC04` supplier report and add date/warehouse filters across `BC01`–`BC06`; expose Prometheus `/metrics` & PG-invalidated lightweight TTL settings cache.
- **Exit Criteria (Definition of Done):**
  - All 8 automated DQ checks pass (`DQ_STOCK_CONSERVATION` exact `0.000` discrepancy).
  - Dashboard overview responds in < 100ms p95 with identical filtered numbers across charts, tables, and XLSX/PDF exports.
  - ABC–XYZ, Aging, Dead Stock, Turnover, Safety Stock/ROP, Stockout/Overstock, and all 8 BI KPI groups verified by unit + integration tests against known fixture values.

### Milestone M3 — Procurement, Advanced 3D Digital Twin & Workflow Automation (~4–5 Weeks)
- **Objectives:** Close the planning-to-receiving procurement loop, transform the 3D Digital Twin into a genuine operational tool, and automate enterprise governance.
- **Key Deliverables:**
  1. Alembic Migration `05`: Procurement (`supplier_products`, `purchase_requisitions`, `purchase_orders`, `supplier_scorecards`, `replenishment_suggestions`, `inbound_orders.purchase_order_id`), Approvals (`approval_rules`, `approval_requests`, `approval_steps`), Exceptions (`operational_exceptions`), SLA & Notifications (`sla_policies`, `sla_instances`, `notification_outbox`, `scheduled_reports`).
  2. Procurement & Demand Loop: PR → multi-level Approval → PO → multi-truck partial Expected Receiving (`InboundOrder` GRNs) + Expected Arrival calendar + 1-click Replenishment-to-PR + automated weighted Supplier Scorecards.
  3. Advanced 3D Digital Twin: fix `pos_y`/rack rotation/shadow frustum/ghost cube, instanced rack frames (380 → 3 draw calls), `frameloop="demand"`, WebGL `ErrorBoundary` + 2D fallback, delta WS patching + reactive Inspector, **aisle-aware 3D picking path visualization** linked to real `OutboundOrder`s, **real DB chronological transaction playback** using actual bin coordinates, Velocity/Aging/Rack-Load heatmaps + Utilization Analytics, completed `SPACE_REBALANCE` + fixed `SLOTTING` solver with 3D before/after What-If preview, and fixed 3D Layout Editor moving child bins.
  4. Workflow Automation: declarative multi-level approval inbox & rules UI, centralized operational exception disposition queue (`SCRAP`/`RETURN_TO_VENDOR`/`REALLOCATE`/`RECOUNT`), live `WS /ws/alerts` push & per-user unread count, SLA tracking & automated multi-tier escalations, and cron-based Scheduled Reports (`notification_outbox` SMTP/Webhook).
- **Exit Criteria (Definition of Done):**
  - Full E2E test passes: Replenishment Suggestion → PR → 2-Level Approval → PO → 2 Partial Scan-Verified Receipts → QC → Putaway → Outbound FEFO Aisle-Routed Pick → Dispatch → Real 3D Playback & BI OTIF Update.
  - 3D Digital Twin renders 2,000+ bins smoothly with zero synthetic/mock playback or simulation logic left in `DigitalTwinPage.tsx`.
  - SLA breach escalations, deduplicated real-time WS alerts, and scheduled XLSX/PDF report runs verified end-to-end in `wms_worker`.

---

## 5. Key Cross-Cutting Risks & Mitigations

| Risk | Severity | Likelihood | Mitigation Strategy |
|---|---:|---:|---|
| Regression in core stock invariants while refactoring locking & QC/dispatch flows in M0 | High | Medium | Write failing regression tests for every M0 bug *first* (TDD); preserve existing 46 backend tests green at every PR; verify BR-22 stock conservation in CI. |
| Lock contention from adding document-header & Level/Rack locks | Medium | Low | Keep all transactions strictly SQL-only (move WS notify, PDF/XLSX, and SMTP strictly post-commit); enforce `lock_timeout=5s` and canonical lock order. |
| Schema bloat / migration failure on existing data | Medium | Low | Strictly additive migrations with safe constant defaults; test `alembic downgrade` + `upgrade` on a copy of seeded DB in CI before merge. |
| 3D Aisle-Graph routing edge cases on irregular custom warehouse layouts | Medium | Medium | Derive perimeter cross-aisle corridors automatically with deterministic obstacle-free fallback; unit-test against both seeded warehouses (`WH-HCM-01`, `WH-HN-02`) and custom layouts. |
| Scope creep into ERP financials (invoicing, AP/AR, payroll) or over-engineered infra | High | Medium | Enforce strict WMS boundary documented in Section 3C; reject microservices/Kafka/Airflow/Snowflake until quantitative telemetry triggers are met. |

---

## 6. Approval Gate — Next Steps

Please review all seven evolution documents in `docs/`:
1. [SYSTEM_MATURITY_ASSESSMENT.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/SYSTEM_MATURITY_ASSESSMENT.md)
2. [FEATURE_GAP_ANALYSIS.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/FEATURE_GAP_ANALYSIS.md)
3. [ADVANCED_FEATURE_SPECIFICATION.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/ADVANCED_FEATURE_SPECIFICATION.md)
4. [DATABASE_EVOLUTION_PLAN.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/DATABASE_EVOLUTION_PLAN.md)
5. [API_EVOLUTION_PLAN.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/API_EVOLUTION_PLAN.md)
6. [DATA_ENGINEERING_ROADMAP.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/DATA_ENGINEERING_ROADMAP.md)
7. [IMPLEMENTATION_ROADMAP.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/IMPLEMENTATION_ROADMAP.md)

**Decisions requested before starting implementation:**
1. Do you approve starting sequentially with **Milestone M0** (Integrity, Concurrency, Multi-Worker WS, Security, Indexes & CI)?
2. Are there any items currently marked **POSTPONE (M4)** (e.g., warehouse-scoped multi-tenant RBAC or packing/RMA) that your deployment needs pulled forward into M1–M3?
3. For browser auth tokens in M0, do you prefer migrating refresh tokens to `HttpOnly; SameSite=Lax` cookies (higher XSS security behind Nginx) or keeping hardened `localStorage` + cross-tab lock for simpler external API client compatibility?

