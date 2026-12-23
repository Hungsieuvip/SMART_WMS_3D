# SmartWMS 3D — System Maturity Assessment

**Document Scope:** Phase 1 End-to-End Technical & Functional Inspection
**System Assessed:** Smart Warehouse Management & Batch Traceability System with 3D Digital Twin (`SmartWMS 3D`)
**Assessment Date:** 2026-12-04
**Codebase Footprint Audited:** ~15,797 LOC Backend (Python 3.12 / FastAPI / SQLAlchemy 2.0 / PostgreSQL 16) · ~9,809 LOC Frontend (React 18 / TypeScript / Vite / Three.js R3F) · 36 Database Tables · 101 Endpoints (98 REST + 3 WebSocket) · 21 UI Pages · 63 Automated Tests (46 Backend + 17 Frontend)

---

## 1. Executive Summary

SmartWMS 3D already possesses an **unusually strong relational foundation** compared to typical academic or MVP warehouse applications: a normalized 36-table PostgreSQL schema with 101 `CHECK` constraints, 92 foreign keys, 5 PL/pgSQL triggers enforcing append-only ledgers and denormalization invariants, Zero-Trust RBAC on every business route, canonical `SELECT ... FOR UPDATE` stock locking, 6 deterministic pure-Python optimization solvers, an `InstancedMesh` 3D Digital Twin, and hardened multi-stage Docker packaging.

However, a line-by-line inspection of the live codebase—rather than relying on existing design documents—reveals that the system currently sits at **Maturity Level 2.4 / 5.0 (Functional Prototype / Pre-Production Beta)** and **is not yet safe for live enterprise warehouse operations**. Beneath the strong schema and polished UI shell lie:

1. **Critical Data-Integrity & Concurrency Defects:**
   - **Multi-batch FEFO traceability & recall blind spot:** `allocate_outbound_order` records only the *first* allocated batch on `OutboundOrderItem.batch_id` (`operations_service.py:736-737`), causing forward traceability and recall impact analysis to miss 2nd+ lots in split-lot outbound picks.
   - **QC override stock corruption:** `override_qc_inspection` (`operations_service.py:507-566`) flips `Batch.status` without updating `InventoryStock.qty_quarantined`, leaving overridden-to-PASS stock permanently frozen (`qty_available = 0`) and overridden-to-FAIL stock shippable.
   - **Silent `DEPLETED` status bug (`autoflush=False`):** `dispatch_outbound_order` (`operations_service.py:879-904`) queries `SUM(qty_on_hand)` before flushing deductions, so batches are never automatically marked `DEPLETED`.
   - **AB-BA Deadlock risk & missing parent-row locks:** `putaway_inbound_order` locks `WarehouseBin` → `InventoryStock`, whereas `approve_stock_transfer` / `complete_stock_transfer` lock `InventoryStock` → `WarehouseBin`. No order/task/adjustment/recall header acquires `FOR UPDATE` before state transitions.
2. **Production Runtime & Security Risks:**
   - **Multi-worker split-brain:** `docker-compose.yml:121` deploys `UVICORN_WORKERS=2`, while `ws_manager` (`connection_manager.py:103`) and `login_rate_limiter` (`rate_limit.py:41`) are process-local in-memory structures—dropping ~50% of WebSocket events and diverging 3D scene sequence counters.
   - **Docker proxy IP collapse:** `backend/Dockerfile:56` passes `--proxy-headers` without `--forwarded-allow-ips`, collapsing all users behind the Nginx container into one shared IP rate-limit bucket.
   - **Unvalidated `X-Request-ID` HTTP 500 crash:** Sending an `X-Request-ID` header > 64 characters crashes every audited endpoint with `StringDataRightTruncationError` (`main.py:69`, `models/intelligence.py:287`).
   - **Frontend auth & refresh defects:** Tokens reside in `localStorage`; `/auth/me` never refreshes expired access tokens (forcing logout on reload); WebSocket reconnects reuse stale expired tokens in URL query strings forever.
3. **Floor-Operation & Integration Gaps:**
   - `InboundPage.tsx:120,148` hardcodes `items[0]` for receiving and putaway; `OutboundPage.tsx:243-271` omits Bin Code and Batch Code in the pick-task completion modal; zero barcode/QR camera or wedge-scanner integration exists.
   - **23 implemented backend endpoints** (full Edit/Delete CRUD, 4-level topology creation, 3D layout editor, `change-password`, recall close, adjustment reject, `WS /ws/alerts`) have **zero frontend UI**, and **6 of 8 `system_settings`** plus **21 of 80 RBAC permissions** are inert.
   - **Digital Twin simulation & playback are synthetic/fabricated:** `stepHistoricalPlayback` (`DigitalTwinPage.tsx:204-228`) picks an arbitrary modulo bin rather than the ledger event's actual bin; `triggerSimulation` draws a mid-air parabolic arc between `empty[0]`/`occupied[0]`.
   - **Reporting & Analytics shallow spots:** `BC04` supplier report returns static master columns only; PDF exports mangle Vietnamese text to ASCII `???` and silently truncate at 50 rows (`exporters.py:41-48`); EWMA demand output is discarded in favor of a plain 90-day average (`optimization_service.py:180`); `SPACE_REBALANCE` generates zero recommendations.

### Overall Maturity Scorecard

| # | Evaluation Dimension | Score (1–5) | Status Summary |
|---:|---|:---:|---|
| 1 | Business Functionality | 2.8 / 5 | Core inbound/outbound/transfer/QC/recall flows exist; procurement, cycle counting, barcode floor ops, SLA/approvals, and multi-item UI are missing or partial. |
| 2 | Database Architecture | 3.7 / 5 | Strong 36-table relational design, CHECKs, and triggers; needs trigger optimization, missing query/FK indexes, optimistic locking, and analytical separation. |
| 3 | Backend Architecture | 2.6 / 5 | Clean FastAPI structure, but Transaction Script diverges from documented Clean Architecture; N+1 loops, sync event-loop blocking, dead pagination params, no background worker. |
| 4 | Frontend Architecture | 2.4 / 5 | Consistent TanStack Query & visual polish; 1.92 MB eager bundle (no `React.lazy`), auth refresh bugs, 23 unintegrated endpoints, broken multi-item/pick floor UX, zero ErrorBoundaries. |
| 5 | Authentication & RBAC | 3.1 / 5 | Strong Argon2id + JWT rotation + 80 permissions + Maker-Checker; missing refresh reuse containment, logout access-token revocation, warehouse scoping, and role CRUD. |
| 6 | Inventory Consistency | 2.5 / 5 | Solid canonical stock locks & DB CHECKs; compromised by QC override desync, AB-BA deadlock order, missing parent locks, non-summable ledger deltas, and `autoflush` bug. |
| 7 | Traceability | 2.9 / 5 | Strong immutable `batch_events` & QR PNG generation; undermined by multi-batch outbound blind spot, unverified QR HMAC, and non-blocking recall on active picks. |
| 8 | Digital Twin (3D) | 2.6 / 5 | Genuine DB-driven `InstancedMesh` 3D scene & 3 color modes; synthetic simulation/playback, `pos_y` mismatch, 380-draw-call rack frames, stale Inspector, multi-worker WS loss. |
| 9 | Analytics & Optimization | 2.3 / 5 | 6 unit-tested pure solvers exist; EWMA discarded, in-flight stock double-counted, `SPACE_REBALANCE` & `BC04` stubbed, no historical snapshots, 9-query OLTP dashboard. |
| 10 | Testing & QA | 2.4 / 5 | Strong real-PG DB invariant tests & 1 race test (46 backend tests); only 17 shallow frontend tests (0/21 pages, 0 E2E), no coverage enforcement, no CI pipeline. |
| 11 | Security | 2.5 / 5 | Hardened CORS & prod secret validator; exposed to `X-Request-ID` 500 DoS, proxy IP collapse, WS token in query string, `localStorage` tokens, raw DB error leakage, Excel formula bypass. |
| 12 | Performance & Scalability | 2.2 / 5 | Good DB pool/timeout hygiene; broken under multi-worker (in-memory WS & rate limiter), blocking Argon2/PDF/XLSX on event loop, unbounded endpoints, zero caching. |
| 13 | Deployment & Monitoring | 2.7 / 5 | Clean multi-stage Docker, non-root runtime, advisory-lock migration, SHA-256 backup/restore scripts; zero CI/CD, zero Prometheus/metrics, unlogged 500s, no scheduler/TLS. |
| — | **Weighted Composite** | **2.6 / 5** | **Pre-Production Functional Application — Ready for Targeted Enterprise Evolution (No Rebuild Needed)** |

---

## 2. Module-by-Module Classification Matrix

Every module is classified using the six standardized maturity states:
- **Complete:** End-to-end DB + API + UI + operational rules functioning reliably.
- **Partially implemented:** Core happy path exists, but critical workflows, edge cases, CRUD actions, or UI integration are incomplete.
- **Missing:** No functional implementation exists in schema, API, or UI.
- **Technically implemented but not integrated:** Backend/DB/solver capability exists in code, yet is disconnected from live workflows or frontend UI.
- **Implemented with mock data:** Relies on hardcoded, synthetic, stubbed, or fabricated client/server behavior rather than real operational data.
- **Needs architectural improvement:** Functional today, yet structurally fragile under concurrency, multi-worker scale, or maintenance.

| Module / Capability | Primary Classification | Secondary Classification(s) | Exact Codebase Evidence |
|---|---|---|---|
| **Auth & Session Management** | Partially implemented | Needs architectural improvement | Login/refresh/logout/me work (`auth_service.py`), but `change-password` has no UI (`auth.py:87`); `/auth/me` fails to refresh (`httpClient.ts:94`); refresh lacks `FOR UPDATE` & reuse containment (`auth_service.py:138`); logout keeps JWT alive 15m (`auth_service.py:184`). |
| **Users & RBAC Governance** | Partially implemented | Technically implemented but not integrated | 7 roles & 80 permissions seeded; backend `PATCH`/`DELETE /users/{id}`, `POST /users/{id}/roles`, `GET /permissions` have **zero UI** (`UsersRolesPage.tsx`); 21 seeded permissions have no endpoints; no role CRUD or warehouse scoping. |
| **Products & Categories Master** | Partially implemented | Technically implemented but not integrated | List/Create/Deactivate work; `PATCH /products/{id}`, `PATCH /categories/{id}`, `?as_tree=true` have no UI; `PATCH /products/{id}` bypasses `BR-24` stock check (`master_service.py:280`); category update lacks cycle detection (`master_service.py:104`). |
| **Suppliers Master & Scorecards** | Partially implemented | Implemented with mock data *(Report BC04)* | Supplier CRUD exists (`PATCH`/`DELETE` missing UI); `BC04` supplier performance report (`intelligence.py:450-467`) is a stub returning static `Supplier` master rows only (no OTIF, defect rate, or lead-time metrics). |
| **Warehouse & 4-Level 3D Topology** | Partially implemented | Technically implemented but not integrated | 4-tier schema (`warehouses→zones→racks→levels→bins`) complete; backend `POST` endpoints for zones/racks/levels/bins & `PATCH /warehouses/{id}` have **zero UI** (`StorageLocationsPage.tsx` only lists flat bins and toggles `BLOCKED`); `/bins` is unbounded. |
| **Batch Management & Expiry (BR-10)** | Partially implemented | Needs architectural improvement | List/Create/QR PNG work (`POST /batches` has no UI); `scan_and_block_expired_batches` (`batch_inventory_service.py:191`) is manual-only (no background job) and emits no alerts; `DEPLETED` never triggers on dispatch (`operations_service.py:898`). |
| **Batch Traceability & 2-Step Recall** | Partially implemented | Needs architectural improvement | Append-only `batch_events` + Maker-Checker recall work; **critical bug** misses 2nd+ batches in multi-batch FEFO picks (`operations_service.py:736`, `batch_inventory_service.py:307`); QR HMAC never verified (`:253`); `recall:close` & `batch_recall_impacts` details not exposed in UI; recall leaves reserved pick tasks active. |
| **Inventory Stocks, Ledger & Adjustments** | Partially implemented | Needs architectural improvement | Stock list + cycle-count adjustment Maker-Checker work; `InventoryPage.tsx` has **no Ledger tab** and no Reject button; `batch_events.quantity_delta` is non-summable; positive adjustments skip capacity checks (`batch_inventory_service.py:805`); stale `delta_qty` kept on approval. |
| **Inbound Receiving & Putaway** | Partially implemented | Needs architectural improvement | API handles create→confirm→receive→putaway with `BR-12` tolerance; **frontend hardcodes `items[0]`** (`InboundPage.tsx:120,148`) breaking multi-item orders; `receive` skips staging bin validation; `putaway` marks order `COMPLETED` even on partial putaway (`operations_service.py:379`); no cancel/edit DRAFT. |
| **Quality Control & Quarantine** | Partially implemented | Needs architectural improvement | Create & Override endpoints exist; **critical bug**: `override_qc_inspection` (`operations_service.py:507-566`) never updates `qty_quarantined`; UI checks `qc:create` while API enforces `qc:inspect` (`QualityControlPage.tsx:150`); no disposition/scrap/return flow. |
| **Sales Orders** | Partially implemented | — | Only List & 1-item Create exist (`OrdersPage.tsx`); `sales_order_items` never returned by API (`routers/operations.py:220`); zero confirm/cancel/edit/deliver endpoints; cannot spawn Outbound Order from Sales Order in UI; `so.status = "SHIPPED"` fires on partial dispatch (`operations_service.py:918`). |
| **Outbound & Picking (FEFO/FIFO)** | Partially implemented | Needs architectural improvement | FEFO/FIFO allocation & pick completion work in backend; **critical UI bug**: pick modal hides Bin Code & Batch Code (`OutboundPage.tsx:243-271`) and hardcodes `unit_price: "350000"`; `allocate` lacks `OutboundOrder` lock; no `PACKED` workflow; picking path solver not linked to `PickTask`s. |
| **Stock Transfers (2-Phase)** | Partially implemented | Needs architectural improvement | 2-phase dispatch/complete with variance alerts works; **no cancel endpoint** (stock locked forever if aborted); **AB-BA deadlock order** vs putaway (`operations_service.py:1027-1033`); transfer losses break `BC03` conservation check (`intelligence.py:374`). |
| **Cycle Counting (Structured)** | Missing | — | Only ad-hoc single-bin `CYCLE_COUNT` adjustment exists; zero count plans, ABC cadence schedules, blind counts, recount reconciliation, bin freeze, or IRA tracking. |
| **Barcode & QR Floor Operations** | Missing | Partially implemented *(Batch QR gen only)* | `products.barcode` & `batches.qr_token` exist in DB; zero camera/wedge scanning UI, zero location QR codes on bins, zero scan-verified receiving/picking/transfer/counting. |
| **Procurement (PR / PO / Expected Recv)** | Missing | — | No `purchase_requisitions`, `purchase_orders`, `supplier_products`, or multi-shipment partial receiving against POs; inbound starts directly at standalone `InboundOrder`. |
| **3D Digital Twin — Live Scene & Heatmaps** | Partially implemented | Needs architectural improvement | Genuine DB-driven `InstancedMesh` with Status/Occupancy/Expiry modes; ignores `bin.pos_y` (`InstancedBinsMesh.tsx:36`); 19 non-instanced meshes/rack (`WarehouseStructure3D.tsx:15-77`); stale Inspector; `PATCH /layout` unintegrated & doesn't move child bins; multi-worker WS drops ~50% of events. |
| **3D Digital Twin — Simulation & Playback** | Implemented with mock data | Missing *(Picking Path / Real Sim)* | `triggerSimulation` (`DigitalTwinPage.tsx:153-202`) picks `empty[0]`/`occupied[0]` with mid-air Bezier arc; `stepHistoricalPlayback` (`:204-228`) fabricates target bin via `occupied[nextIdx % length]`; zero real picking-path or slotting 3D overlay. |
| **Intelligent Optimization (6 Solvers)** | Technically implemented but not integrated | Partially implemented *(SPACE_REBALANCE stubbed)* | 6 deterministic solvers unit-tested (`optimization_solvers.py`), but mostly standalone advisory endpoints; `SPACE_REBALANCE` emits 0 recs (`optimization_service.py:437`); `FEFO_ROUTING` picks arbitrary 10 stocks; EWMA output discarded (`:180`); no `GET /optimization/runs/{id}` to view recs; `apply` allows duplicate runs. |
| **Advanced Inventory Intelligence** | Partially implemented *(ROP/EWMA)* | Missing *(ABC/XYZ, Aging, Dead Stock, Turnover, Overstock)* | Static `products.abc_class` exists; dynamic ABC/XYZ, aging buckets, dead stock, statistical safety stock, turnover, and overstock risk are missing; replenishment ignores `products.reorder_point` and double-counts `QC_PENDING`/`PUTAWAY` in-flight stock. |
| **Business Intelligence & Reporting** | Partially implemented | Implemented with mock data *(BC04)* | 6 reports (`BC01`–`BC06`) & Dashboard exist; no date/warehouse filters; `BC04` stubbed; PDF corrupts Unicode & caps at 50 rows; Dashboard fires 9 live OLTP queries & builds movement chart from last 100 unfiltered ledger rows; zero productivity/OTIF/IRA/waste KPIs. |
| **Alerts & Realtime Notifications** | Partially implemented | Technically implemented but not integrated *(WS /ws/alerts)* | Inline alerts created on QC fail, recall, transfer variance; `WS /ws/alerts` exists on backend but `broadcast_alert()` is **never called** and frontend never connects; `alert_deliveries` is write-only; wrong cache key in `NotificationsPage.tsx:46`; zero background expiry/low-stock alerting; `ix_alerts_active_dedup` is non-unique. |
| **Workflow Automation, SLA & Scheduled Jobs** | Missing | Partially implemented *(1-step Maker-Checker)* | Only binary Maker-Checker exists; zero multi-level approval rules, exception workflows, SLA deadlines, escalations, email/webhook outbox, scheduled reports, or background job runner. |
| **Audit Logs & System Settings** | Partially implemented | Needs architectural improvement | Immutable DB-triggered `audit_logs` works, but 10 mutating services never log audits and role-scoping fails open (`intelligence.py:517`); 6 of 8 `system_settings` are completely unread and `PUT /settings/{key}` accepts untyped `Any` (`:590`). |
| **Data Engineering / Analytical Layer** | Missing | — | Zero historical inventory snapshots, daily KPI marts, incremental ELT, or automated data quality checks; all analytics query live OLTP tables directly. |
| **Observability, CI/CD & Automated QA** | Partially implemented | Needs architectural improvement | Structured JSON access logging & 46 PG-backed backend tests exist; zero CI/CD (`.github/workflows` absent), zero Prometheus metrics, unlogged 500s (`exceptions.py:81`), only 17 shallow frontend tests, zero E2E tests. |

---

## 3. Detailed Evaluation Across All 13 Technical Dimensions

### 3.1 Business Functionality
- **Strengths:** Complete happy-path domain coverage for basic warehouse execution—Product/Category/Supplier master data, 4-tier warehouse hierarchy, Inbound (Confirm → Receive → Putaway), QC (Pass/Fail/Conditional/Override), Outbound (Approve → FEFO/FIFO Allocate → Pick → Dispatch), 2-Phase Stock Transfers, Batch Traceability, and 2-Step Recall.
- **Critical Functional Deficiencies:**
  - **Broken Multi-Item Floor Operations:** `InboundPage.tsx:120,148` processes only `items[0]` during receive and putaway; `InboundPage`, `OrdersPage`, `OutboundPage`, and `TransfersPage` creation modals support only 1 line item; `OutboundPage.tsx:243-271` fails to display target Bin Code and Batch Code during picking.
  - **Missing Core Enterprise WMS Flows:** No Procurement lifecycle (Purchase Requisitions, Purchase Orders, partial ASN receipts against a single PO, supplier scorecards), no structured Cycle Counting (plans, blind count tasks, tolerance recounts, IRA), no Barcode/QR floor verification, no Packing/Shipping/RMA disposition, and no workflow approvals/SLA/escalations.
  - **Orphaned Lifecycle States:** Schema CHECK constraints define states never reachable through APIs: `inventory_adjustments.DRAFT`, `inbound_orders.RECEIVING`, `outbound_orders.PACKED`, `sales_orders.DELIVERED`, `pick_tasks.IN_PROGRESS`, `batch_recalls.IN_PROGRESS`, `alerts.DISMISSED`, `batch_events.RETURNED`, and `stock_transfers.CANCELLED` (creating a stock-lock trap when an approved transfer must be aborted).

### 3.2 Database Architecture
- **Strengths:** Zero DDL drift between SQLAlchemy ORM (`app/infrastructure/db/models/*.py`) and Alembic migration (`20261202_01_init_36_tables_and_triggers.py`). Strong `NAMING_CONVENTION`, `UUID` PKs (`gen_random_uuid()`), `Decimal` precision (`Numeric(14,3)` quantities, `Numeric(15,2)` currency), UTC `timestamptz`, 101 `CHECK` constraints, and 5 PL/pgSQL triggers.
- **Architectural Gaps & Technical Debt:**
  - **Trigger Performance & Correctness Gaps:**
    - `trg_inventory_stocks_consistency` and `trg_warehouse_bins_wh_consistency` fire on **every `UPDATE`** (missing `UPDATE OF ...` column filter), adding 2–3 extra queries inside every stock quantity update row lock.
    - `trg_audit_logs_immutable` (`mig:882`) conflicts with `audit_logs.actor_id ON DELETE SET NULL` (`mig:135`). Neither append-only trigger blocks `TRUNCATE TABLE`.
    - `trg_inventory_adjustments_consistency` fails to lock `counted_qty`, `delta_qty`, `status`, or `DELETE` after `APPROVED`/`REJECTED`.
    - Parent reparenting (`warehouse_levels.rack_id`, `warehouse_racks.zone_id`, `warehouse_zones.warehouse_id`) bypasses child denormalization checks.
    - `updated_at` relies solely on ORM `onupdate=func.now()` with no DB trigger.
  - **Indexing Mismatches:**
    - **3 unindexed/partially-indexed FKs:** `role_permissions.permission_id`, `stock_transfers.dest_warehouse_id`, `refresh_tokens.user_id` (partial only).
    - **3 redundant indexes:** `ix_batches_product`, `ix_warehouse_racks_zone`, `ix_warehouse_levels_rack`.
    - **6 unused `jsonb_ops` GIN indexes** on write-heavy tables (`audit_logs`, `batch_events`, `quality_inspections`, `optimization_*`)—zero JSONB containment queries exist in the codebase, creating write amplification for zero benefit.
    - **14 missing query-matching indexes** for actual API filters/sorts—most critically `outbound_orders(status, dispatched_at DESC)`, `(status, created_at DESC)` on all order/alert/adjustment tables, `batch_events(event_type, sequence_no DESC)`, partial `(warehouse_id, bin_id) WHERE qty_on_hand > 0`, and `pg_trgm` GIN indexes for `ILIKE '%...%'` search.
  - **Constraint & Cascade Defects:**
    - `ix_alerts_active_dedup` is declared `unique=False` without `NULLS NOT DISTINCT`, so `BR-18` deduplication is completely unenforced.
    - `alerts` uses `ON DELETE CASCADE` on `warehouse_id`/`bin_id`/`product_id`/`batch_id`, risking silent deletion of historical alert records.
  - **No Optimistic Locking & Not Partition-Ready:** Zero `row_version` columns exist. High-growth append-only tables (`batch_events`, `audit_logs`) have single-column `PK(id)` / `UQ(sequence_no)` without timestamp partition keys.

### 3.3 Backend Architecture
- **Design-vs-Implementation Drift:** `docs/FOLDER_STRUCTURE.md` describes a 4-layer Clean Architecture (`domain/entities/`, `domain/policies/`, `domain/states/`, `domain/ports/`, `core/container.py`). In reality, `app/domain/` contains only `exceptions.py` and `solvers/optimization_solvers.py`. Business logic is implemented as **Layered FastAPI Transaction Scripts** directly coupled to SQLAlchemy ORM models and `ws_manager`, and `routers/intelligence.py` embeds raw SQL queries directly inside route handlers. *Assessment:* A clean modular monolith (Routers → Services → Domain Policies/Solvers → Repositories/ORM) is completely appropriate for this project's scale; do **not** over-engineer Clean Architecture ceremony, but **do** extract `intelligence.py` queries into services and centralize duplicated state/stock guards.
- **API Hygiene & Completeness Defects:**
  - `PaginationParams` (`api/dependencies/pagination.py:15-24`) accepts `sort_by` and `sort_dir` across all 14 paginated endpoints and **ignores them in 14/14**; `search` is ignored in **10/14**.
  - **8 endpoints are completely unbounded:** `GET /bins`, `GET /optimization/runs`, `GET /optimization/forecast-replenishment`, `GET /reports/batch-expiry`, `GET /reports/supplier-performance`, `GET /reports/recall-audit`, `GET /categories`, `GET /warehouses`.
  - **No Idempotency Keys** on any mutating endpoint; **no background job worker/scheduler** (`docker-compose.yml` has only postgres, backend, frontend).
  - **Severe N+1 Query Loops:** `lock_stocks_canonical` executes N sequential `FOR UPDATE` queries; `putaway_inbound_order` executes ~9 SQL queries per allocation line; `receive`, `allocate`, `dispatch`, `transfer`, `scan_expired`, and `update_warehouse_layout` all query inside item loops.

### 3.4 Frontend Architecture
- **Strengths:** Strict TypeScript (`0` type errors), consistent TanStack Query v5 server-state adoption across all 20 authenticated pages, dark/light theme support, toast accessibility (`aria-live="polite"`), and clean visual hierarchy.
- **Critical Weaknesses:**
  - **1.92 MB Eager Bundle on `/login`:** `App.tsx:9-29` statically imports all 21 pages (zero `React.lazy`), forcing Vite (`dist/index.html:14-17`) to preload **960 KB** of Three.js/R3F and **461 KB** of Recharts before a user even logs in.
  - **Auth Lifecycle & Cache Bugs:** `httpClient.ts:94` skips 401 token refresh for `/auth/*`, causing `AuthContext` `/auth/me` to log users out on reload once the 15-minute access token expires; refresh failure clears `localStorage` without clearing `AuthContext.user`; blob downloads (`apiDownloadBlob`/`apiFetchBlobUrl`) skip refresh; concurrent multi-tab refresh triggers single-use token rotation collision. `NotificationsPage.tsx:46` invalidates `["header-alerts"]` instead of `["header-open-alerts"]`; `NotificationPanel.tsx:30` caps badge count at `page_size=6`.
  - **Unconditional Cross-Permission Calls & Capped Dropdowns:** Multiple pages eagerly query `/suppliers`, `/products`, or `/warehouses` with `page_size=50` without checking permissions (causing spurious 403s for restricted floor roles) or providing async search.
  - **Zero Error Boundaries & Floor Usability Gaps:** No React `ErrorBoundary` anywhere; destructive actions lack confirmation dialogs; `FormField` lacks `htmlFor`; modals lack focus traps; zero mobile barcode/QR camera scanning; `DigitalTwinPage` drawers overlap mobile viewports by default.

### 3.5 Authentication and RBAC
- **Strengths:** Argon2id password hashing, JWT HS256 with `token_version` invalidation on role change/admin revoke, refresh token rotation hashed in PostgreSQL, 7 roles & 80 granular permissions enforced via `require_permissions(...)` on 100% of business routes, and configurable Maker-Checker (`enforce_maker_checker`).
- **Gaps:**
  - **No Refresh Token Reuse Detection / Family Revocation:** Presenting an already-revoked refresh token returns 401 without revoking the user's active session family or bumping `token_version` (`auth_service.py:138-142`).
  - **Logout Leaves Access Tokens Alive:** `logout_user` (`auth_service.py:184-206`) does not bump `token_version`, leaving logged-out JWTs valid up to 15 minutes.
  - **Zero Warehouse-Level Access Scoping:** Any user with `outbound:execute` or `digital_twin:layout_edit` can operate on *any* warehouse UUID.
  - **Permission & Policy Inconsistencies:** `QualityControlPage.tsx:150` checks `qc:create` while `POST /qc-inspections` checks `qc:inspect`; 21 seeded permissions have no backing endpoints; `list_audit_logs` (`intelligence.py:517-527`) fails open for unenumerated roles; no protection against self-deactivation or removing the last `SUPER_ADMIN`.

### 3.6 Inventory Consistency
- **Strengths:** `uq_inventory_stocks_bin_batch` + 4 DB CHECK constraints (`qty_reserved + qty_quarantined <= qty_on_hand`), derived `qty_available`, `lock_stocks_canonical` with `populate_existing=True` (verified by a passing real-concurrency race test `test_concurrent_race_condition_zero_overselling`), and post-commit WebSocket broadcasts.
- **Critical Defects Threatening Stock Integrity:**
  1. **`override_qc_inspection` Stock Desync (`operations_service.py:507-566`):** Fails to release or quarantine `InventoryStock.qty_quarantined` and fails to update `InboundOrderItem.accepted_qty`/`rejected_qty`.
  2. **`dispatch_outbound_order` `autoflush=False` Bug (`operations_service.py:898-904`):** Queries pre-flush DB stock sum, so depleted batches stay `RELEASED` instead of transitioning to `DEPLETED`.
  3. **AB-BA Deadlock Order (`operations_service.py:334-340` vs `:1027-1033, 1092-1120`):** Putaway locks `WarehouseBin` → `InventoryStock`; Transfers lock `InventoryStock` → `WarehouseBin`. Multi-item loops also lock bins/stocks in unsorted payload order.
  4. **Missing Parent Document Locks & Optimistic Versions:** Concurrent `allocate`, `receive`, `dispatch`, `complete_pick_task`, `approve_adjustment`, or `complete_stock_transfer` calls on the same document can double-execute.
  5. **3-Tier Capacity TOCTOU (`operations_service.py:63-136`):** Locks only `WarehouseBin`, allowing concurrent putaways into adjacent bins on the same Level or Rack to exceed `max_load_kg`.
  6. **Upsert & `autoflush=False` Duplicate-Key Crashes:** Creating new `(to_bin_id, batch_id)` rows in multi-line putaway/transfer payloads or concurrent positive adjustments lacks `ON CONFLICT DO UPDATE` or `flush()`.
  7. **Non-Summable Ledger & Broken `BC03` Conservation:** `batch_events.quantity_delta` double-counts putaway (`+Q` after `RECEIVED +Q`), mixes reservation deltas (`-Q` on `RESERVED` + `-Q` on `DISPATCHED`), and double-counts transfer loss (`TRANSFER_OUT -Q`, `TRANSFER_IN +R`, `ADJUSTED -(Q-R)`). Meanwhile `complete_stock_transfer` deducts transit loss without an `InventoryAdjustment`, breaking `BC03`'s `total_inb - total_out + net_adj == total_stock` invariant.

### 3.7 Traceability
- **Strengths:** Append-only `batch_events` table protected by DB trigger with `BIGINT IDENTITY ALWAYS` sequence numbers; backward/forward genealogy API (`/traceability/batches/{code}`, `/traceability/qr/{token}`); QR PNG generator; 2-step recall hold + Maker-Checker approval.
- **Critical Defects:**
  - **Multi-Batch Outbound Attribution Blind Spot (`operations_service.py:736-737`, `batch_inventory_service.py:302-309`, `optimization_service.py:216-223`):** When FEFO splits one `OutboundOrderItem` across ≥ 2 batches, `OutboundOrderItem.batch_id` records only the 1st batch while `OutboundOrderItem.picked_qty` sums *all* batches. Consequently, 2nd+ batches vanish from forward traceability and recall impact reports, while the 1st batch is over-attributed. *Fix:* Join through `PickTask` (`pick_tasks.batch_id`, `pick_tasks.qty_picked`) as the authoritative lot-level outbound link.
  - **Recall Leaves Active Pick Tasks Reserved (`batch_inventory_service.py:466-484`):** Initiating a recall quarantines only `qty_available`, leaving already-reserved `PickTask`s pickable and dispatchable!
  - **QR HMAC Never Verified (`batch_inventory_service.py:253-262`):** `hmac.compare_digest` is never called on QR scans; token is checked only via DB equality.
  - **Incomplete Recall Lifecycle:** `batch_recall_impacts` never records `TRANSFER` or `SALES_ORDER` rows and is never returned by any API; `POST /traceability/recalls/{id}/close` has no UI.

### 3.8 Digital Twin (3D)
- **Strengths:** Real PostgreSQL-backed 3D coordinates (`GET /digital-twin/warehouses/{id}/scene`), single-draw-call `InstancedMesh` for bins (`InstancedBinsMesh.tsx`), 3 semantic visualization modes (`STATUS`, `OCCUPANCY_HEATMAP`, `EXPIRY_RISK`), zone filtering, SKU/Batch/Bin search with pulsing beacon highlight, camera presets, and click inspection for Zone/Rack/Bin.
- **Architectural & Functional Deficiencies:**
  - **Synthetic Simulation & Fake Historical Playback:** `triggerSimulation` (`DigitalTwinPage.tsx:153-202`) ignores operational/optimization APIs and flies a cube over racks between `empty[0]` and `occupied[0]`. `stepHistoricalPlayback` (`:204-228`) queries 25 unfiltered ledger events and assigns fake bins via `occupied[nextIdx % length]`.
  - **Zero Optimization Overlays:** Picking paths (`FEFO_ROUTING`), slotting relocation arrows (`SLOTTING`), and rack-load heatmaps (`SPACE_REBALANCE`) are never rendered in 3D.
  - **Rendering & Geometry Bugs:** `InstancedBinsMesh.tsx:36` hardcodes `(level_number - 1) * 1.5` instead of `bin.pos_y`, ignores rack `rotation_y_deg`, and renders a ghost cube when a zone has 0 bins; `RackFrame3D` (`WarehouseStructure3D.tsx:15-77`) spawns **19 unshared meshes per rack** (380 draw calls for 20 racks); `directionalLight` shadow frustum clips beyond 10m×10m (`WarehouseCanvas.tsx:115`); continuous 60 FPS `frameloop="always"` wastes GPU; no `ErrorBoundary` or `webglcontextlost` fallback.
  - **Broken Real-Time Sync:** In-memory `ws_manager` breaks under `UVICORN_WORKERS=2`; client WS reconnects with stale JWT; every WS event forces a full-scene REST reload instead of delta patching; `selected` state holds a stale object snapshot instead of a bin ID lookup.
  - **Broken Layout Persistence:** `PATCH /digital-twin/warehouses/{id}/layout` has no UI, does not validate that racks belong to `warehouse_id` (`warehouse_service.py:441`), and fails to recalculate child `WarehouseBin.pos_x/z` when a rack moves.

### 3.9 Analytics & Optimization
- **Strengths:** Pure, unit-tested deterministic solver module (`domain/solvers/optimization_solvers.py`) with zero framework dependencies covering 6 classic WMS algorithms, plus JSON/XLSX/PDF report export structure.
- **Critical Defects:**
  - **Algorithmic & Integration Bugs:**
    - `get_demand_forecast_and_replenishment` (`optimization_service.py:180`) discards EWMA (`ewma_daily_demand` / `blended_daily`) and feeds plain 90-day `avg_daily_demand` into replenishment; double-counts `QC_PENDING` & `PUTAWAY` inbound orders already present in `InventoryStock` (`:128-130`); ignores `Product.reorder_point`.
    - `SPACE_REBALANCE` (`optimization_service.py:437-461`) is **stubbed**—computes rack load stddev only and emits 0 recommendations.
    - `optimize_slotting` caps moves at hardcoded `50` units (`optimization_solvers.py:187`), ignores `unit_weight_kg` in ergonomic scoring despite docstring claim, ignores Level/Rack load limits, and computes `freq_map` across all warehouses/statuses/history.
    - `optimize_picking_path` ignores `aisle_code` (Euclidean/Manhattan through racks), runs uncapped `O(K^3)` 2-opt, and `FEFO_ROUTING` grabs 10 arbitrary non-filtered stocks (not even excluding expired lots!).
    - `analyze_batch_recall` double-counts `in_transit_qty` in financial exposure (`optimization_solvers.py:469`) and reports 100% warehouse containment when 100% of stock was shipped to customers.
    - No `GET /optimization/runs/{run_id}` endpoint exists to inspect recommendations; `apply_optimization_run` lacks duplicate-apply protection and audit logging.
  - **BI & Reporting Gaps:** No historical snapshots, no date-range or warehouse filtering on `BC01`–`BC06`, `BC04` is a static stub, `BC02` includes zero-stock depleted batches, `DashboardPage.tsx` fires 9 live OLTP queries on load and builds its trend chart from only the latest 100 unfiltered ledger rows, and `export_rows_to_pdf` destroys Vietnamese characters (`ascii`) and truncates at 50 rows.

### 3.10 Testing
- **Strengths:** Real PostgreSQL test database with Alembic `downgrade`/`upgrade` verification, savepoint transaction rollback isolation, 46 backend tests covering schema constraints, triggers, seed reconciliation, RBAC, 6 pure solvers, 4 full E2E lifecycles, and 1 real `asyncio.gather` allocation race test.
- **Severe QA Blind Spots:**
  - **Frontend Virtually Untested:** Only 17 unit tests across 2 files (`digital-twin.test.ts`, `ui.test.tsx`). **0 of 21 feature pages**, 0 API/auth refresh flows, 0 WebSocket hooks, 0 3D components, and **0 browser E2E tests** (no Playwright/Cypress).
  - **Backend Coverage Gaps:** `test_e2e_outbound_fefo_short_pick_and_overstock_rejection` (`test_operations_e2e.py:151`) never actually tests short-picking (picks 50/50); Maker-Checker self-approval is tested only on Recall (not Inbound/Outbound/Transfer/Adjustment/QC override); `scan-expired`, `qc/override`, `outbound/cancel`, `optimization/apply`, `change-password`, `PATCH` routes, duplicate state transitions, multi-SKU deadlock races, HTTP login rate limiting, and real ASGI WebSockets are untested.
  - **No Quality Gates:** Zero `pytest-cov` / Vitest coverage thresholds and **zero CI/CD workflows** (`.github/workflows/` absent).

### 3.11 Security
- **Strengths:** Zero-wildcard CORS enforced at startup; production fail-fast validator blocking `APP_DEBUG=True` and placeholder secrets; parameterized SQLAlchemy queries (no raw SQLi); Argon2id hashing; basic security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`); sensitive system-setting permission split.
- **Vulnerabilities & Hardening Gaps (Ranked):**
  1. **[High] Unvalidated `X-Request-ID` DoS (`main.py:69`):** Header > 64 chars triggers unhandled DB `StringDataRightTruncationError` (HTTP 500) on audited endpoints.
  2. **[High] Proxy IP Collapse on Rate Limiter (`Dockerfile:56`, `dependencies/auth.py:148`):** `--proxy-headers` without `--forwarded-allow-ips` causes all users behind Docker Nginx to share a single 30 req/min login bucket (trivial global login DoS); rate limiter also leaks memory per unique IP and does not guard `/auth/refresh`, `/auth/change-password`, reports, or optimization endpoints.
  3. **[High] Cross-Warehouse Layout IDOR (`warehouse_service.py:441-449`):** `PATCH /digital-twin/warehouses/{id}/layout` modifies any `rack_id` without checking ownership by `warehouse_id`.
  4. **[High] `localStorage` Refresh Tokens + WS JWT in Query String (`httpClient.ts:23`, `ws.py:17`):** XSS exposes 7-day refresh tokens; `?token=` leaks JWTs into Nginx/proxy logs; WS connections never re-check token expiry/revocation after handshake.
  5. **[Medium] Raw DB Exception Leakage & Unlogged 500s (`core/exceptions.py:75,81`):** `IntegrityError` leaks raw PostgreSQL constraint/key details (`raw[:200]`); unhandled 500 exceptions are swallowed without logging; `SensitiveDataFilter` skips `record.args` (`core/logging.py:19`).
  6. **[Medium] Untyped `system_settings` Bypass (`intelligence.py:590`, `dependencies/auth.py:137`):** Storing string `"false"` evaluates `bool("false") == True` for `enforce_maker_checker`; storing invalid JSON breaks `Decimal(...)` parsing in `receive_inbound_order`.
  7. **[Medium] Excel Formula Injection Bypass (`exporters.py:13-17`):** Leading whitespace/tab/CR (`" =CMD..."`, `"\t=..."`) bypasses `value[0] in ("=", "+", "-", "@")`.
  8. **[Medium] Auth Hygiene & Headers:** Timing-based username enumeration on login (`auth_service.py:70`), weak 8-char password policy with no complexity check, fail-open `audit_logs` role scoping (`intelligence.py:517`), missing `HSTS` and `Content-Security-Policy` headers, and `PATCH /products` / `PATCH /suppliers` bypassing `BR-24` deactivation guards.

### 3.12 Performance and Scalability
- **Strengths:** Async FastAPI + AsyncPG connection pooling with `pool_pre_ping`, `lock_timeout=5000ms`, `statement_timeout=30000ms`, `idle_in_transaction_session_timeout=30000ms`, `log_min_duration_statement=500ms`, and `InstancedMesh` bin rendering.
- **Bottlenecks:**
  - **Multi-Worker State Breakage:** In-memory `ws_manager` and `login_rate_limiter` fail whenever `UVICORN_WORKERS > 1` (the current Docker default is `2`).
  - **Event-Loop Blocking:** Synchronous Argon2id (~50–150ms), `qrcode` PNG generation, `openpyxl` XLSX, `reportlab` PDF, and Python optimization solvers execute directly on the `asyncio` event loop without `asyncio.to_thread()`.
  - **Zero Caching:** 4-table RBAC join executes on every authenticated request (`dependencies/auth.py:62`); full 3D scene and 7-query dashboard overview hit PostgreSQL uncached on every poll/WS event.
  - **Connection Pool Math:** `UVICORN_WORKERS=2 × (pool_size=10 + max_overflow=20) = 60` connections vs `max_connections=100`; scaling to 4 workers or 2 backend containers exhausts PostgreSQL connections.
  - **Unbounded Endpoints & N+1 Loops:** `GET /bins`, `GET /optimization/forecast-replenishment`, and `GET /reports/batch-expiry` degrade linearly/super-linearly as SKUs and bins scale from hundreds to tens of thousands.

### 3.13 Deployment and Monitoring
- **Strengths:** Clean multi-stage Dockerfiles (`backend/Dockerfile`, `frontend/Dockerfile`), non-root `wmsuser` (UID 10001), explicit controlled migration profile (`--profile init` / `--profile ops`) avoiding startup migration races, container healthchecks (`/api/v1/health`, `/nginx-health`), Nginx gzip + static caching + WS proxy timeout (`3600s`), and verified `pg_dump`/`pg_restore` scripts with SHA-256 checksums (`scripts/backup_db.sh`, `scripts/restore_db.sh`).
- **Operational Gaps:**
  - **Advisory Lock Race in `migrate_controlled.py:75-84`:** Releases `pg_advisory_lock` before running `seed_database()`.
  - **No Background Worker / Cron Container:** Expiry auto-blocking, alert evaluation, refresh-token pruning, daily analytical snapshots, and scheduled backups have no automated execution mechanism.
  - **Zero Observability Beyond Access Logs:** No Prometheus `/metrics` endpoint, no DB pool/latency/WS gauges, no error alerting (500s are not even logged!), no OpenTelemetry hooks.
  - **No CI/CD Automation or TLS Termination:** No GitHub Actions workflow enforcing lint/typecheck/tests/build; Nginx serves HTTP port 80 only (TLS left external without HSTS).
  - **Manual-Only Backups:** `backup_db.sh` has no retention rotation, offsite upload, automated restore drill, or WAL/PITR archiving strategy.

---

## 4. Architectural Verdict: Evolve, Do Not Rebuild

The existing PostgreSQL schema, FastAPI API structure, deterministic solver layer, React + TanStack Query frontend, and Three.js `InstancedMesh` 3D engine provide **70%+ of the structural scaffolding** required for an enterprise-grade SME/mid-market WMS. Rebuilding from scratch or fracturing into microservices would destroy working domain logic while introducing distributed-transaction complexity that this system's scale does not warrant.

The correct path is a **staged, backward-compatible evolution** of the existing modular monolith:
1. **Stabilize First (M0):** Fix the 7 data-integrity/concurrency bugs, 5 high-impact security/multi-worker flaws, and missing DB indexes/triggers before expanding scope.
2. **Complete Core Operations & Floor Scanning (M1):** Wire the 23 missing UI capabilities, fix multi-item inbound/outbound floor workflows, and add barcode/QR verification + structured cycle counting.
3. **Add Pragmatic Data Engineering & Inventory Intelligence (M2):** Introduce an in-cluster PostgreSQL `analytics` schema with watermarked incremental ELT, daily snapshots, automated DQ checks, ABC/XYZ, aging/dead stock, and real BI KPIs.
4. **Deliver Procurement, True 3D Digital Twin & Workflow Automation (M3):** Add PR/PO/Supplier Scorecards, real 3D picking paths & DB transaction playback, multi-level approvals, SLA/escalations, and lightweight background jobs.

