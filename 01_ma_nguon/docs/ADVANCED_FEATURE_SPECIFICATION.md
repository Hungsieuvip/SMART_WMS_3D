# SmartWMS 3D — Advanced Feature Specification

**Document Scope:** Detailed Functional, Algorithmic & Engineering Specifications for All Proposed Enhancements (Tracks F0, A–F, and System Engineering Track G)
**Compliance:** Every proposed enhancement documents all 11 mandatory architectural dimensions: *Business Problem, Expected Value, Required Data, Database Impact, Backend Impact, Frontend Impact, API Impact, Dependencies, Implementation Complexity, Testing Requirements,* and *Risks*.
**Companion Documents:** [DATABASE_EVOLUTION_PLAN.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/DATABASE_EVOLUTION_PLAN.md) · [API_EVOLUTION_PLAN.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/API_EVOLUTION_PLAN.md) · [DATA_ENGINEERING_ROADMAP.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/DATA_ENGINEERING_ROADMAP.md)

---

## Track F0 — Foundation Hardening: Integrity, Security & Operational Completeness

### ENH-F0.1: Inventory Consistency, Lock-Order Safety & Multi-Batch Traceability Remediation

1. **Business Problem:** Seven live defects in existing transactional services jeopardize stock accuracy and recall safety: (a) `override_qc_inspection` does not update `qty_quarantined`, leaving overridden lots permanently blocked or unsafely shippable; (b) `dispatch_outbound_order` fails to mark exhausted batches `DEPLETED` due to `autoflush=False`; (c) multi-batch FEFO picks store only the 1st lot on `OutboundOrderItem.batch_id`, making 2nd+ lots invisible to traceability and recalls; (d) recall initiation leaves already-reserved pick tasks dispatchable; (e) inverted lock order (`WarehouseBin`↔`InventoryStock`) between putaway and transfers risks AB-BA deadlocks; (f) missing `FOR UPDATE` locks on document headers allow double-execution; (g) transfer transit loss breaks `BC03` conservation accounting.
2. **Expected Value:** Eliminates stock corruption, deadlocks, and regulatory recall blind spots before adding enterprise modules; guarantees 100% mathematical reconciliation between physical stock, pick tasks, adjustments, and recall exposure.
3. **Required Data:** Existing `inventory_stocks`, `batches`, `batch_events`, `pick_tasks`, `outbound_order_items`, `quality_inspections`, `stock_transfers`, `inventory_adjustments`, and new `row_version` columns + `idempotency_keys`.
4. **Database Impact:** Add `row_version INTEGER NOT NULL DEFAULT 1` to mutable operational document headers; add `idempotency_keys` table; fix triggers (`UPDATE OF` lists, `BEFORE TRUNCATE`, full post-approval immutability on `inventory_adjustments`, `audit_logs.actor_id` FK conflict); add `UNIQUE ... NULLS NOT DISTINCT` on `ix_alerts_active_dedup`; apply missing FK/query indexes (detailed in `DATABASE_EVOLUTION_PLAN.md` §1).
5. **Backend Impact:**
   - Enforce a strict global lock hierarchy across all services: **1) Parent Document Row → 2) `WarehouseRack`/`WarehouseLevel`/`WarehouseBin` (sorted by UUID) → 3) `InventoryStock` (sorted by `(bin_id, batch_id)` via single batched `SELECT ... FOR UPDATE`)**.
   - Rewrite `override_qc_inspection` to atomically reconcile `InventoryStock.qty_quarantined` and `InboundOrderItem.{accepted,rejected}_qty` under row locks.
   - Add explicit `await session.flush()` before `DEPLETED` sum checks and use PostgreSQL `INSERT ... ON CONFLICT DO UPDATE` for destination stock upserts.
   - Refactor `get_batch_traceability`, `approve_batch_recall`, and `get_batch_recall_analysis` to join `pick_tasks` (authoritative lot-level pick source) rather than `OutboundOrderItem.batch_id`; auto-cancel/hold open `PickTask`s during recall initiation.
   - Auto-create an approved `LOSS` `InventoryAdjustment` linked to `StockTransfer` when transfer transit variance occurs so `BC03` conservation holds identically.
   - Add `append_audit_log()` to all 10 currently unaudited mutating services and translate PostgreSQL `40P01`/`55P03`/`42501` into clean `409`/`503`/`403` responses.
6. **Frontend Impact:** Surface `409 VERSION_CONFLICT` reload prompts cleanly; fix `InboundPage.tsx` multi-item Create/Receive/Putaway and `OutboundPage.tsx` pick modal to display Bin Code, Batch Code, SKU, and Expiry Date; wire missing Edit/Delete/Detail drawers & `qc:inspect` permission check; apply `React.lazy` route splitting to cut initial `/login` bundle from 1.92 MB to < 450 KB.
7. **API Impact:** Support `Idempotency-Key` header and `row_version` / `If-Match` on state transitions; add missing `GET /{resource}/{id}` detail endpoints and `POST /stock-transfers/{id}/cancel`; wire dead `sort_by`, `sort_dir`, `search` query params and paginate all 8 unbounded list endpoints.
8. **Dependencies:** None (this is the foundational Milestone M0 prerequisite).
9. **Implementation Complexity:** **Medium–High** (touches core transactional paths; requires careful regression testing).
10. **Testing Requirements:** Multi-coroutine concurrency tests (`asyncio.gather`) for: AB-BA putaway+transfer deadlock freedom, concurrent duplicate `allocate`/`dispatch`/`receive`/`complete_pick_task`, Level/Rack concurrent capacity limit, multi-batch FEFO split-lot recall containment, QC override PASS↔FAIL stock parity, `DEPLETED` status transition, and idempotency key replay.
11. **Risks:** Stricter parent-row and rack/level locks could increase lock contention if transactions perform non-DB work inside locks. *Mitigation:* Keep all locking transactions purely SQL-only (zero HTTP/file/PDF/WS calls inside transactions), enforce `lock_timeout=5000ms`, and retry `40P01` idempotently where safe.

---

### ENH-F0.2: Multi-Worker Synchronization, Security & Auth Lifecycle Hardening

1. **Business Problem:** Production Docker runs `UVICORN_WORKERS=2`, yet WebSocket rooms and rate limiting live in process memory (~50% lost WS events, split sequence numbers, proxy IP collapse behind Nginx). Furthermore, `X-Request-ID` > 64 chars crashes audited routes with HTTP 500, WS passes JWTs in query strings, `httpClient.ts` logs users out on page reload when the 15-minute access token expires, `localStorage` exposes 7-day refresh tokens to XSS, and unhandled HTTP 500s are never logged.
2. **Expected Value:** Production-safe multi-worker reliability, elimination of trivial DoS/security findings, zero silent WebSocket disconnects, and seamless session continuity across browser reloads and tabs.
3. **Required Data:** `refresh_tokens` (extended with `family_id`, `replaced_by_id`), `ws_tickets` (or short-lived HMAC signed ticket), `rate_limit_buckets` (or unlogged PG table), `warehouses.scene_sequence`.
4. **Database Impact:** Add `warehouses.scene_sequence BIGINT NOT NULL DEFAULT 0`; add `refresh_tokens.family_id UUID` for reuse-detection family revocation; optional `UNLOGGED TABLE rate_limit_events` (or PG advisory/counter) to share rate limits across workers without Redis.
5. **Backend Impact:**
   - Replace in-memory `ws_manager` fan-out with a **PostgreSQL `LISTEN/NOTIFY` listener** per worker (`wms_events` channel) + atomic `UPDATE warehouses SET scene_sequence = scene_sequence + 1 RETURNING scene_sequence` for globally monotonic sequences.
   - Replace `?token=` WS auth with single-use 30-second WS tickets (`POST /api/v1/auth/ws-ticket`), server-side 30s ping/pong heartbeat, and periodic token-version validation.
   - Fix `backend/Dockerfile` Uvicorn flags with configurable `--forwarded-allow-ips="${TRUSTED_PROXY_IPS:-172.16.0.0/12,127.0.0.1}"`; apply shared rate limiter to `/auth/login`, `/auth/refresh`, `/auth/change-password`, reports, and optimization runs with memory-safe TTL pruning.
   - Enforce `FOR UPDATE` on refresh token rotation + automatic family revocation on token reuse; increment `token_version` on logout; add constant-time dummy Argon2 verify on unknown username; offload Argon2id/QR/PDF/XLSX to `asyncio.to_thread()`.
   - Sanitize `X-Request-ID` (max 64 safe ASCII chars); register DejaVuSans UTF-8 font in ReportLab and remove the 50-row PDF truncation; strip leading whitespace/tabs before checking Excel formula prefixes (`=+-@`); log all unhandled 500s with stack trace and sanitize `IntegrityError` responses; enforce schema validation on `PUT /settings/{key}` and warehouse ownership on `PATCH /digital-twin/warehouses/{id}/layout`.
6. **Frontend Impact:** Fix `httpClient.ts` so `/auth/me` triggers 401 token refresh (only excluding `/auth/login` and `/auth/refresh`), broadcast token refreshes across tabs via `BroadcastChannel`/`localStorage` lock, force auth state reset + redirect on refresh failure, add refresh retry to `apiDownloadBlob`/`apiFetchBlobUrl`, switch `useWarehouseWebSocket` to fetch fresh WS tickets on every reconnect, and add React `ErrorBoundary` wrappers. *(Optionally migrate refresh tokens to `HttpOnly; SameSite=Lax` cookie behind same-origin Nginx `/api/` proxy.)*
7. **API Impact:** Add `POST /api/v1/auth/ws-ticket`; support cookie-backed refresh option on `/auth/login` & `/auth/refresh`; sanitize error envelopes.
8. **Dependencies:** ENH-F0.1.
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Real multi-worker or dual-`ConnectionManager` PG `LISTEN/NOTIFY` integration test, real ASGI WebSocket ticket auth & expiry/revocation disconnect test, HTTP `/auth/login` 429 rate-limit test with `X-Forwarded-For`, `X-Request-ID` 200-char fuzz test, refresh-token reuse family-revocation test, Unicode Vietnamese PDF + >100-row export test, and Vitest tests for `httpClient` refresh/cross-tab/blob flows.
11. **Risks:** PG `NOTIFY` payloads are capped at 8,000 bytes. *Mitigation:* Send compact event metadata (`event_type`, `warehouse_id`, `sequence`, affected `bin_ids` ≤ 50) in `NOTIFY` and fall back to a resync signal if a bulk operation affects > 50 bins.

---

## Track A — Advanced Inventory Intelligence

### ENH-A.1: Automated ABC & XYZ Classification (3×3 Matrix)

1. **Business Problem:** `products.abc_class` is manually typed once at creation and never reflects real consumption value or demand volatility. Slotting, safety stock, and cycle counting therefore misallocate prime ergonomic locations and counting labor to slow or obsolete SKUs.
2. **Expected Value:** Focuses warehouse slotting, replenishment review, and high-frequency cycle counting on the ~20% of SKUs generating ~80% of throughput/value (`AX`/`AY` items), cutting travel distance by 15–25% and improving stock availability on critical items.
3. **Required Data:** Rolling 90/180/365-day dispatched quantities (`analytics.fact_inventory_movements` / `pick_tasks`), `batches.unit_cost` (or `products.standard_cost`), active SKU list per warehouse, and configurable Pareto thresholds (`A ≤ 80%`, `B ≤ 95%`, `C > 95%`) + CV thresholds (`X ≤ 0.5`, `Y ≤ 1.0`, `Z > 1.0`).
4. **Database Impact:**
   - Extend `products`: `xyz_class CHAR(1) DEFAULT 'Y'`, `standard_cost NUMERIC(15,2) DEFAULT 0`, `abc_override_locked BOOLEAN DEFAULT FALSE`, `abc_xyz_updated_at TIMESTAMPTZ`.
   - New table `product_warehouse_policies` (stores warehouse-specific `abc_class`, `xyz_class`, `abc_override_locked`, plus ROP/safety stock policies).
   - New analytical mart `analytics.mart_abc_xyz_classification` storing rolling snapshots (`snapshot_date`, `warehouse_id`, `product_id`, `annualized_usage_value`, `cumulative_value_pct`, `demand_mean`, `demand_stddev`, `demand_cv`, `abc_class`, `xyz_class`, `matrix_cell`).
5. **Backend Impact:** Pure-Python deterministic solver `classify_abc_xyz()` in `app/domain/solvers/inventory_intelligence_solvers.py` + nightly `wms_worker` job updating `mart_abc_xyz_classification` and syncing unlocked `product_warehouse_policies` / `products.{abc,xyz}_class`.
   - **Formulas:**
     - Consumption value: $V_i = \sum_{t} Q_{i,t} \cdot c_i$; sort descending; cumulative share $S_k = \frac{\sum_{j=1}^k V_j}{\sum V}$; `A` if $S_k \le 0.80$ (or first SKU), `B` if $S_k \le 0.95$, else `C`.
     - Demand variability (weekly buckets to avoid daily zero-noise distortion): $CV_i = \frac{\sigma(W_i)}{\mu(W_i)}$; `X` if $CV \le 0.50$, `Y` if $0.50 < CV \le 1.00$, `Z` if $CV > 1.00$ or zero-demand.
6. **Frontend Impact:** Add **Inventory Intelligence** workspace (`/intelligence` or upgraded Analytics tab) featuring an interactive 3×3 ABC–XYZ heatmap matrix (click any cell e.g. `AX` or `CZ` to filter SKUs), SKU drill-down drawer, and manual override lock toggle.
7. **API Impact:** `GET /api/v1/intelligence/abc-xyz` (matrix summary + paginated SKU breakdown), `POST /api/v1/intelligence/abc-xyz/recalculate` (on-demand run), `PATCH /api/v1/products/{id}/warehouse-policies/{warehouse_id}`.
8. **Dependencies:** Phase 4 `analytics.fact_inventory_movements` (M2), ENH-F0.1.
9. **Implementation Complexity:** **Low–Medium**.
10. **Testing Requirements:** Unit tests for edge cases (single SKU, zero-demand SKUs, tied values, override lock respected); integration test verifying recalculated classes propagate to `optimize_slotting`.
11. **Risks:** New SKUs with < 30 days history skew into `CZ`. *Mitigation:* Flag SKUs with age < `min_history_days` (default 30) as `NEW_SKU` provisional status excluded from automatic `C/Z` demotion until sufficient history accumulates.

---

### ENH-A.2: Inventory Aging, Dead Stock Detection & Expiry-Before-Sellout Analysis

1. **Business Problem:** Warehouse managers lack visibility into how long inventory has been sitting in bins, how much working capital is trapped in non-moving stock, or which batches will expire *before* forecasted demand can consume them. `inventory_stocks.last_movement_at` is recorded but never surfaced.
2. **Expected Value:** Frees 10–20% of wasted bin capacity and reduces expiry write-offs by surfacing slow-moving, dead, and at-risk stock early enough for promotions, inter-warehouse transfers, or vendor returns.
3. **Required Data:** `inventory_stocks` (`qty_on_hand`, `last_movement_at`), `batches` (`received_at`, `manufactured_date`, `expiry_date`, `unit_cost`), last outbound dispatch date per `(warehouse_id, product_id)`, and daily demand rate.
4. **Database Impact:**
   - Extend `products`: `shelf_life_days INTEGER`, `min_outbound_shelf_life_days INTEGER DEFAULT 0`, `slow_moving_days INTEGER DEFAULT 90`, `dead_stock_days INTEGER DEFAULT 180`.
   - Analytical mart `analytics.mart_aging_dead_stock` refreshed nightly with `age_days`, `days_since_last_outbound`, `aging_bucket` (`0-30`, `31-60`, `61-90`, `91-180`, `180+`), `remaining_shelf_life_pct`, `stock_value_vnd`, `stock_status_flag` (`HEALTHY`, `SLOW_MOVING`, `DEAD_STOCK`, `EXPIRY_EXCEEDS_DEMAND`).
5. **Backend Impact:** SQL + solver service computing aging distribution, dead stock detection (`days_since_last_outbound >= dead_stock_days` AND `qty_on_hand > 0`), and **Projected Expiry Waste**: $\text{AtRiskQty} = \max\left(0,\; Q_{\text{batch}} - \hat{D}_{\text{daily}} \cdot \max(0, \text{DaysToExpiry} - \text{MinOutboundShelfLife})\right)$.
6. **Frontend Impact:** Aging stacked bar chart (qty & VND by bracket), Dead Stock action table (filter by warehouse/category, 1-click "Create Rebalance Transfer" or "Flag for Disposition/Adjustment"), and 3D Digital Twin Aging/Dead-Stock heatmap mode.
7. **API Impact:** `GET /api/v1/intelligence/aging`, `GET /api/v1/intelligence/dead-stock` (with CSV/XLSX export).
8. **Dependencies:** Phase 4 `analytics.fact_inventory_movements` & `fact_inventory_daily_snapshot`.
9. **Implementation Complexity:** **Low–Medium**.
10. **Testing Requirements:** Unit tests for bracket boundaries (exact 30/60/90/180 days), non-expiring SKUs (`expiry_date IS NULL`), and projected expiry waste formula; integration test against seeded batches.
11. **Risks:** Newly received stock with no prior outbound could falsely trigger dead stock if only checking last outbound date. *Mitigation:* Require **both** `age_since_received >= dead_stock_days` AND `days_since_last_outbound >= dead_stock_days`.

---

### ENH-A.3: Statistical Safety Stock, Dynamic ROP, Inventory Turnover, Stockout & Overstock Risk

1. **Business Problem:** Current replenishment (`optimization_service.py:172-182`) ignores `products.reorder_point`, throws away EWMA in favor of plain 90-day average, double-counts `QC_PENDING`/`PUTAWAY` stock as in-flight inbound, relies on a single global static `safety_stock`, and provides zero Inventory Turnover or Overstock detection.
2. **Expected Value:** Reduces emergency stockouts while preventing excess capital lockup and cold-storage overflow; enables warehouse-specific replenishment policies (e.g., HCM hub vs HN regional warehouse have different lead times and demand rates).
3. **Required Data:** Daily outbound demand history (`analytics.fact_inventory_movements`), historical daily inventory snapshots (`analytics.fact_inventory_daily_snapshot`), empirical supplier lead times (`inbound_orders` / `purchase_orders`), `product_warehouse_policies` (`target_service_level`, `min_stock_level`, `max_stock_level`, `lead_time_days`, `moq`, `order_multiple`).
4. **Database Impact:** New `product_warehouse_policies` table (`UNIQUE(warehouse_id, product_id)`) holding per-warehouse `target_service_level` (default mapped from ABC–XYZ: e.g., AX=99%, AY=97%, BX=95%, CZ=85%), `safety_stock_override`, `rop_override`, `min_stock_level`, `max_stock_level`, `lead_time_days`, `lead_time_stddev_days`, `moq`, `order_multiple`.
5. **Backend Impact:**
   - **Statistical Safety Stock:** $SS = z(\alpha) \cdot \sqrt{\bar{L}\cdot \sigma_D^2 + \hat{D}^2 \cdot \sigma_L^2}$ (where $z(\alpha)$ is standard normal quantile for service level $\alpha$, e.g., 1.645 for 95%, 2.326 for 99%).
   - **Dynamic Reorder Point:** $ROP = \max\left(\text{min\_stock\_level},\; \lceil \hat{D}_{\text{forecast}} \cdot \bar{L} \rceil + SS\right)$ using actual forecasted daily demand (not unweighted mean!).
   - **Clean Net Inventory Position:** $\text{NetPos} = Q_{\text{available}} + Q_{\text{open\_PO\_not\_yet\_received}} - Q_{\text{unallocated\_SO\_backorders}}$ (explicitly excluding `QC_PENDING`/`PUTAWAY` already in `inventory_stocks`!).
   - **Inventory Turnover & DIO:** $\text{Turnover} = \frac{\text{Annualized COGS Dispatched}}{\text{Avg Daily Inventory Value}}$, $\text{DIO} = \frac{365}{\text{Turnover}}$.
   - **Stockout Risk Score (0–100):** Weighted score from `DoS / LeadTime`, `NetPos / ROP`, open unallocated Sales Order shortfall, and supplier delay index; auto-creates deduplicated `LOW_STOCK` / `STOCKOUT_RISK` alerts.
   - **Overstock Risk:** Flags SKUs where `qty_on_hand > max_stock_level` OR `DoS > overstock_dos_threshold` (default 120d) OR `DoS > min_batch_days_to_expiry`, quantifying excess units, excess VND, and occupied bin share.
6. **Frontend Impact:** Unified Stock Health dashboard cards + paginated filterable SKU risk tables (Stockout Risk, Overstock Risk, Turnover Leaderboard) with per-warehouse policy editor drawer and 1-click "Generate Purchase Requisition" button.
7. **API Impact:** `GET /api/v1/intelligence/turnover`, `GET /api/v1/intelligence/stockout-risk`, `GET /api/v1/intelligence/overstock-risk`, `GET/PUT /api/v1/intelligence/warehouse-policies`, updated `GET /api/v1/optimization/forecast-replenishment` (paginated, fixed formulas).
8. **Dependencies:** ENH-A.1, Phase 4 Daily Snapshots (`analytics.fact_inventory_daily_snapshot`).
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Deterministic unit tests verifying $z$-score safety stock, clean net position (no `QC_PENDING` double-counting), turnover edge case (zero average inventory), overstock expiry-overlap detection, and warehouse-specific policy overrides.
11. **Risks:** Sparse early data may produce high $\sigma_D$ inflating safety stock. *Mitigation:* Winsorize extreme single-day outliers (> 3× IQR) and cap calculated $SS \le \text{max\_stock\_level} \times 0.5$ unless overridden.

---

## Track B — Barcode and QR Floor Operations

### ENH-B.1: Unified Barcode / Batch QR / Location QR Infrastructure & Scanner UX

1. **Business Problem:** Warehouse floor operators currently type 20-character batch codes manually and have no Location QR codes on bins or barcode lookup for products—causing mis-picks, wrong-bin putaways, and high data-entry friction on mobile devices/scanners.
2. **Expected Value:** Cuts floor transaction entry time by 60–75% and reduces picking/putaway location errors to < 0.2%.
3. **Required Data:** `products.barcode` (EAN-13 / UPC / Code128), `batches.qr_token` (HMAC-SHA256 verified), `warehouse_bins.location_qr_token` (new HMAC-signed bin token).
4. **Database Impact:**
   - Add `warehouse_bins.location_qr_token VARCHAR(128) UNIQUE` (backfilled in migration for all existing bins) and `warehouse_bins.barcode VARCHAR(64) UNIQUE`.
   - New immutable audit table `scan_verifications` (`id`, `warehouse_id`, `operation_type`, `reference_id`, `scanned_code`, `resolved_entity_type`, `resolved_entity_id`, `expected_entity_id`, `match_result` (`MATCH`/`MISMATCH`/`INVALID_SIGNATURE`), `actor_id`, `device_type`, `scanned_at`).
   - *(Defer multi-UOM `product_barcodes` packaging hierarchy to M4 unless required immediately; keep single primary `products.barcode` + optional JSONB `alt_barcodes` if needed.)*
5. **Backend Impact:**
   - Fix `batch_inventory_service.py` to cryptographically verify QR HMAC signatures using `hmac.compare_digest` (supporting `QR-BATCH-...` and `QR-BIN-...` prefixes + `key_version` for future secret rotation).
   - Build `POST /api/v1/scan/resolve` identifying any scanned string as `PRODUCT`, `BATCH`, or `BIN` with instant stock/status context.
   - Add `GET /api/v1/bins/{bin_id}/qr` (PNG) and `GET /api/v1/warehouses/{id}/bin-labels.pdf` (printable A4 grid of Location QR labels using DejaVuSans UTF-8) + `GET /api/v1/batches/{id}/label.pdf`.
6. **Frontend Impact:** Reusable `<ScanInput />` + `<CameraScannerModal />` component supporting **both** (a) USB/Bluetooth HID keyboard-wedge handheld scanners (fast Enter-terminated capture without opening camera) and (b) browser camera scanning via native `BarcodeDetector` API with `html5-qrcode` fallback for iOS/Firefox; mobile-friendly touch targets (≥ 44×44px); print-label buttons on Bins and Batches pages.
7. **API Impact:** `POST /api/v1/scan/resolve`, `GET /api/v1/bins/{bin_id}/qr`, `GET /api/v1/warehouses/{warehouse_id}/bin-labels.pdf`, `GET /api/v1/batches/{batch_id}/label.pdf`, `GET /api/v1/scan/verifications` (audit log).
8. **Dependencies:** ENH-F0.1, ENH-F0.2 (UTF-8 ReportLab font registration).
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Backend tests for HMAC signature tampering rejection, `scan/resolve` across product/batch/bin/unknown inputs, PDF label generation; frontend Vitest tests for keyboard-wedge scanner input capture and error feedback.
11. **Risks:** Mobile browsers block `getUserMedia` camera access on non-HTTPS origins (except `localhost`). *Mitigation:* Document HTTPS reverse-proxy setup in deployment guide and guarantee full keyboard-wedge / manual fallback when camera is unavailable.

---

### ENH-B.2: Scan-Verified Receiving, Putaway, Picking & Transfer Workflows

1. **Business Problem:** Even with barcode lookup, workers can still physically put stock in the wrong bin, pick the wrong expiry lot, or deliver a transfer to the wrong rack unless operational endpoints verify scanned bin and batch codes against expected targets.
2. **Expected Value:** Enforces physical-to-digital twin truth at every stock touchpoint, directly protecting FEFO compliance, recall accuracy, and 3D Digital Twin fidelity.
3. **Required Data:** Expected line items (`InboundOrderItem`, `PickTask`, `StockTransferItem`), scanned `bin_qr_token`, scanned `batch_qr_token` / `product_barcode`, and configurable `system_settings.require_scan_verification` (boolean per operation type, default `false` for backward compatibility and `true` in strict floor mode).
4. **Database Impact:** Add optional `verified_by_scan BOOLEAN NOT NULL DEFAULT FALSE` and `scan_verification_id UUID REFERENCES scan_verifications(id)` on `pick_tasks`, `inbound_order_items`, and `stock_transfer_items`.
5. **Backend Impact:**
   - Extend `receive_inbound_order`, `putaway_inbound_order`, `complete_pick_task`, `dispatch_stock_transfer`, and `complete_stock_transfer` with optional `scan_proof` (`scanned_bin_code`, `scanned_batch_or_barcode`).
   - Always log attempts into `scan_verifications`; if `scan_proof` mismatches expected Bin/Batch/SKU, reject immediately with `409 SCAN_MISMATCH` and structured audio/visual mismatch details.
   - Add `POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/start` (`PENDING → IN_PROGRESS`, populating `started_at`) so picker execution time is accurately measured.
6. **Frontend Impact:** Dedicated mobile-responsive **"Floor Execution Mode"** steppers inside Receiving, Putaway, Guided Picking (showing ordered stops, Bin Code, Batch Code, Expiry, and live scan checkmarks), and Transfer Dispatch/Receive screens, with audio beep feedback (success/error).
7. **API Impact:** Backward-compatible optional `scan_proof` object on existing operational POST endpoints + `POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/start` + `POST /api/v1/scan/verify`.
8. **Dependencies:** ENH-B.1, ENH-F0.1.
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Integration tests verifying `MATCH` succeeds and sets `verified_by_scan=True`; wrong Bin QR or wrong Batch QR returns `409 SCAN_MISMATCH` and logs a `MISMATCH` row in `scan_verifications`; strict mode rejects unverified requests with `422 SCAN_REQUIRED`.
11. **Risks:** Damaged labels on pallets can block floor operations in strict mode. *Mitigation:* Allow Supervisor/Manager role (`scan:override`) to submit a reasoned manual override logged to `audit_logs` and `scan_verifications`.

---

### ENH-B.3: Structured Cycle Counting & Inventory Record Accuracy (IRA)

1. **Business Problem:** Currently, inventory counting is only an ad-hoc single-bin `InventoryAdjustment` with `adjustment_type="CYCLE_COUNT"`. There is no ABC-based counting schedule, no blind counting (counters see system qty, biasing counts), no variance recount workflow, and no Inventory Record Accuracy (IRA) tracking.
2. **Expected Value:** Sustains > 98–99% Inventory Record Accuracy without shutting down warehouse operations for annual physical inventory freezes; catches shrinkage, mis-slotting, and receiving errors within days.
3. **Required Data:** `inventory_stocks`, `warehouse_bins`, `products.abc_class`, variance tolerance settings (e.g., qty tolerance ±1% or value tolerance ±500,000 VND).
4. **Database Impact:**
   - `cycle_count_plans` (`id`, `plan_code`, `warehouse_id`, `name`, `strategy` (`ABC_ROTATION`/`ZONE`/`RANDOM`/`ZERO_BALANCE`/`EXCEPTION`), `abc_cadence_json` e.g. `{"A": 30, "B": 60, "C": 180}`, `blind_count BOOLEAN DEFAULT TRUE`, `variance_tolerance_pct`, `is_active`).
   - `cycle_count_sessions` (`id`, `session_code`, `plan_id`, `warehouse_id`, `status` (`DRAFT`/`IN_PROGRESS`/`RECOUNT_REQUIRED`/`PENDING_APPROVAL`/`COMPLETED`/`CANCELLED`), `freeze_bins BOOLEAN DEFAULT FALSE`, `assigned_to`, `created_by`, `approved_by`, `started_at`, `completed_at`).
   - `cycle_count_lines` (`id`, `session_id`, `bin_id`, `batch_id`, `product_id`, `system_qty_snapshot`, `counted_qty`, `recount_qty`, `variance_qty`, `variance_value_vnd`, `status` (`PENDING`/`COUNTED`/`RECOUNT_REQUIRED`/`APPROVED`/`MATCHED`), `counted_by`, `recounted_by`, `verified_by_scan`, `adjustment_id`).
5. **Backend Impact:**
   - State machine:
     ```mermaid
     stateDiagram-v2
       [*] --> DRAFT
       DRAFT --> IN_PROGRESS: Start Session (snapshot qty + optional bin freeze)
       IN_PROGRESS --> RECOUNT_REQUIRED: Variance > tolerance
       IN_PROGRESS --> PENDING_APPROVAL: All lines counted within tolerance or recounted
       RECOUNT_REQUIRED --> PENDING_APPROVAL: 2nd counter submits blind recount
       PENDING_APPROVAL --> COMPLETED: Approve (auto-post InventoryAdjustments + unfreeze)
       DRAFT --> CANCELLED
       IN_PROGRESS --> CANCELLED: Unfreeze bins
     ```
   - Blind-count security: API response **omits `system_qty_snapshot`** for counter roles while `blind_count=True` and status is `IN_PROGRESS`/`RECOUNT_REQUIRED`.
   - On `COMPLETED`, automatically creates & approves linked `InventoryAdjustment` records (respecting Maker-Checker and `lock_stocks_canonical`) and records exact IRA metrics (`exact_match_lines / total_lines` and `tolerance_match_lines / total_lines`).
6. **Frontend Impact:** New **Cycle Counting** page under Inventory navigation with Plan builder, Session execution screen (mobile scan-verified blind count form), Recount queue, and Variance Approval review table.
7. **API Impact:** `GET/POST /api/v1/cycle-counts/plans`, `GET/POST /api/v1/cycle-counts/sessions`, `POST /sessions/{id}/start`, `POST /sessions/{id}/lines/{line_id}/count`, `POST /sessions/{id}/lines/{line_id}/recount`, `POST /sessions/{id}/approve`, `POST /sessions/{id}/cancel`.
8. **Dependencies:** ENH-F0.1, ENH-B.1.
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Blind-count payload secrecy test (counter cannot read `system_qty`), recount trigger above threshold, Maker-Checker enforcement on variance approval, atomic stock/ledger reconciliation on session completion, and bin unfreeze on cancel.
11. **Risks:** Counting active picking bins without freezing can cause in-flight movement discrepancies. *Mitigation:* Compare live `qty_on_hand` at approval time and flag `MOVEMENT_DURING_COUNT` if `last_movement_at > session.started_at`, prompting quick verification before posting delta.

---

## Track C — Procurement and Demand Planning

### ENH-C.1: Purchase Requisitions (PR), Purchase Orders (PO) & Partial Expected Receiving

1. **Business Problem:** Currently `InboundOrder` conflates purchasing intent with physical warehouse arrival, preventing multi-delivery partial receipts against a single supplier order, open-PO tracking, purchase approval workflows, and seamless conversion of replenishment recommendations into supplier orders.
2. **Expected Value:** Bridges demand planning to warehouse dock execution; enables accurate open-PO net-inventory calculations, dock-arrival scheduling, and multi-truck partial receiving without duplicating paperwork.
3. **Required Data:** `suppliers`, `products`, `product_warehouse_policies`, `supplier_products` (vendor SKU, unit price, MOQ, contracted lead time), replenishment suggestions.
4. **Database Impact:**
   - `supplier_products` (`supplier_id`, `product_id`, `supplier_sku`, `unit_price`, `moq`, `order_multiple`, `lead_time_days`, `is_preferred`).
   - `purchase_requisitions` + `purchase_requisition_items` (`DRAFT → SUBMITTED → APPROVED → CONVERTED → REJECTED / CANCELLED`, `source_type` `MANUAL`/`REPLENISHMENT`).
   - `purchase_orders` + `purchase_order_items` (`DRAFT → APPROVED → SENT → PARTIALLY_RECEIVED → RECEIVED → CLOSED / CANCELLED`, tracking `ordered_qty`, `received_qty`, `cancelled_qty`, `unit_price`, `expected_delivery_date`, `pr_id`).
   - Extend `inbound_orders`: nullable `purchase_order_id UUID REFERENCES purchase_orders(id)`, `asn_number`, `carrier_name`, `vehicle_plate`, `bol_number`; extend `inbound_order_items`: nullable `purchase_order_item_id`. *(100% backward compatible—standalone `InboundOrder` creation still works.)*
5. **Backend Impact:**
   - Full PR→PO→ASN/InboundOrder orchestration service (`procurement_service.py`) wired to Approval Workflows (Track F).
   - When an `InboundOrder` linked to a PO receives stock, atomically increment `purchase_order_items.received_qty` under `FOR UPDATE`, validate cumulative receipts against PO `ordered_qty × (1 + tolerance)`, and transition PO between `PARTIALLY_RECEIVED` and `RECEIVED`.
   - Fix `receive_inbound_order` & `putaway_inbound_order` to properly support partial multi-item receiving (`RECEIVING` status) and partial putaway (marking `COMPLETED` only when all accepted qty is put away from staging!).
   - Expected Receiving schedule query aggregating open PO lines by `expected_delivery_date` & warehouse.
6. **Frontend Impact:** New **Procurement** navigation group with:
   - `PurchaseRequisitionsPage` (create manually or 1-click from Replenishment Suggestions)
   - `PurchaseOrdersPage` (create from approved PRs or direct, track partial delivery progress bars, 1-click "Create Receiving / ASN" spawning a pre-filled `InboundOrder`)
   - **Expected Receiving Calendar/Queue** tab on `InboundPage` showing upcoming truck arrivals and overdue POs.
7. **API Impact:** Full CRUD + lifecycle endpoints under `/api/v1/purchase-requisitions/*`, `/api/v1/purchase-orders/*`, `/api/v1/suppliers/{id}/products`, and `GET /api/v1/inbound-orders/expected-schedule`.
8. **Dependencies:** ENH-F0.1, ENH-A.3 (clean PO in-flight net position), ENH-F.1 (multi-level approval for high-value POs, optional/progressive).
9. **Implementation Complexity:** **Medium–High**.
10. **Testing Requirements:** Full E2E test: Replenishment Suggestion → PR → Approve → Convert to PO → 2 partial `InboundOrder` receipts (60% + 40%) → over-receipt guard across cumulative receipts → PO status transitions `SENT → PARTIALLY_RECEIVED → RECEIVED`; backward compatibility test for standalone `InboundOrder` without PO.
11. **Risks:** Over-building an ERP procurement suite (invoices, 3-way AP matching, tax ledger). *Mitigation:* Strictly scope to WMS-relevant purchasing & receiving (PR, PO, ASN/Expected Receiving, Supplier Lead Time/Price); leave financial invoicing/AP to external ERP integration.

---

### ENH-C.2: Data-Driven Supplier Evaluation Scorecards

1. **Business Problem:** `BC04_Supplier_Performance` is a stub dumping static `suppliers` master fields (`rating` is manually entered and never reflects actual delivery lateness, short shipments, or QC defects).
2. **Expected Value:** Gives procurement and quality teams objective vendor accountability, lowering QC rejection costs and lead-time volatility.
3. **Required Data:** Completed/received `inbound_orders` & `purchase_orders` (`expected_date` vs `received_at`, `expected_qty` vs `received_qty` vs `accepted_qty`), `quality_inspections`, `batch_recalls`.
4. **Database Impact:** New `supplier_scorecards` table (`supplier_id`, `period_start`, `period_end`, `total_orders`, `on_time_delivery_pct`, `fill_rate_pct`, `qc_pass_rate_pct`, `avg_lead_time_days`, `lead_time_stddev_days`, `recall_incidents`, `composite_score` `0–100`, `tier` `'A'/'B'/'C'/'WATCHLIST'`, `computed_at`).
5. **Backend Impact:**
   - Replace stubbed `BC04` and add `supplier_evaluation_service.py` computing weighted composite score (configurable weights in `system_settings`, default: 35% QC Pass Rate + 30% On-Time Delivery + 25% Fill Rate + 10% Recall-Free Score).
   - Nightly/monthly `wms_worker` job persists scorecards, optionally refreshes `suppliers.rating` (scaled 0–5), and feeds empirical `lead_time_stddev_days` back into Safety Stock (ENH-A.3).
6. **Frontend Impact:** Upgrade `SuppliersPage` detail drawer + BI Supplier Performance view with trend charts (OTD %, QC %, Fill Rate %), tier badges, and date-range comparison exportable to XLSX/PDF.
7. **API Impact:** `GET /api/v1/suppliers/evaluations`, `GET /api/v1/suppliers/{id}/scorecard`, `POST /api/v1/suppliers/evaluations/recalculate`, upgraded `GET /api/v1/reports/supplier-performance` (with `from_date`, `to_date`, `warehouse_id`).
8. **Dependencies:** ENH-C.1 (for PO lead-time accuracy; works with existing `InboundOrder` data immediately), Phase 4 `analytics.fact_receiving_qc`.
9. **Implementation Complexity:** **Low–Medium**.
10. **Testing Requirements:** Deterministic score calculation unit tests across 0-order, 100%-perfect, late-delivery, short-ship, and recall-penalized suppliers; XLSX/PDF report export tests.
11. **Risks:** Suppliers with very few orders (e.g., 1 order) show extreme 0% or 100% volatility. *Mitigation:* Display `sample_size` prominently and mark suppliers with `< 3` receipts in the period as `INSUFFICIENT_DATA`.

---

### ENH-C.3: Upgraded Demand Forecasting & Automated Replenishment-to-PR

1. **Business Problem:** Current EWMA solver output is thrown away (`optimization_service.py:180`), no trend or intermittent-demand handling exists, forecasts are never saved or accuracy-measured, and replenishment suggestions cannot trigger procurement actions.
2. **Expected Value:** Improves forecast accuracy on both steady-moving (X/Y) and intermittent (Z) SKUs, exposes forecast error (WAPE/MAPE) transparently, and automates replenishment execution.
3. **Required Data:** `analytics.fact_inventory_movements` (daily outbound demand), `product_warehouse_policies`, `supplier_products`, open `purchase_orders`, unallocated `sales_orders`, `batches` expiry dates.
4. **Database Impact:** New `demand_forecasts` table (`run_id`, `warehouse_id`, `product_id`, `method` (`EWMA`/`HOLT_LINEAR`/`CROSTON`), `window_days`, `horizon_days`, `forecasted_daily_demand`, `forecast_total_qty`, `demand_stddev`, `backtest_wape_pct`, `backtest_bias_pct`, `computed_at`) + `replenishment_suggestions` table (`status`: `OPEN`/`CONVERTED_TO_PR`/`DISMISSED`, `pr_id`, `recommended_qty`, `urgency`, `rationale`).
5. **Backend Impact:**
   - Upgrade `forecast_inventory_demand` in `optimization_solvers.py` to select method by XYZ class: **Holt's Double Exponential Smoothing** (level + damped trend) for `X/Y` SKUs, **Croston's SBA (Syntetos-Boylan Approximation)** for intermittent `Z` SKUs, with rolling holdout backtest computing WAPE (`SUM(|actual - forecast|) / SUM(actual)`).
   - Fix `optimization_service.py:180` to use `blended_daily` / forecasted daily demand, add shelf-life cap (`max_order_qty <= forecasted_daily * shelf_life_days * 0.8`), round up to `moq` & `order_multiple`, and add `POST /api/v1/replenishment/suggestions/convert-to-pr`.
6. **Frontend Impact:** Upgrade Forecast & Replenishment view with interactive Forecast vs Actual chart, WAPE accuracy badges, selectable checkboxes to bulk-convert replenishment rows into draft Purchase Requisitions, and paginated SKU search (removing `.slice(0, 12)` truncation).
7. **API Impact:** `GET /api/v1/demand-forecasts`, `POST /api/v1/demand-forecasts/run`, `GET /api/v1/replenishment/suggestions`, `POST /api/v1/replenishment/suggestions/convert-to-pr`, `POST /api/v1/replenishment/suggestions/{id}/dismiss`.
8. **Dependencies:** ENH-A.1, ENH-A.3, ENH-C.1, Phase 4 `analytics.fact_inventory_movements`.
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Pure-Python solver unit tests for trending demand (Holt), intermittent sparse demand (Croston SBA), zero demand, shelf-life capping, MOQ rounding, and integration test converting suggestions to PRs.
11. **Risks:** Stockout periods distort historical demand downward ("censored demand"). *Mitigation:* Use `analytics.fact_inventory_daily_snapshot` to exclude zero-available-stockout days from the demand average denominator!

---

## Track D — Advanced Digital Twin (3D)

### ENH-D.1: Multi-Layer 3D Heatmaps, Utilization Analytics & Rendering Optimization

1. **Business Problem:** The 3D scene has geometry bugs (`InstancedBinsMesh` ignores `bin.pos_y` and rack `rotation_y_deg`, ghost cube on empty filter), draw-call bloat (19 non-instanced meshes per rack = 380+ draw calls), clipped shadows, stale Inspector data after WS updates, continuous 60 FPS GPU waste, zero WebGL fallback, and limited visualization layers (missing Pick Velocity, Aging/Dead-Stock, and Rack Load heatmaps).
2. **Expected Value:** Scales smoothly from 288 bins to 5,000+ bins at 60 FPS on standard laptops/tablets while giving managers instant spatial insight into bottlenecks, honeycombing, structural rack overload, and slow/dead stock pockets.
3. **Required Data:** `warehouse_bins` (3D coordinates, capacity), `inventory_stocks`, `products`, `batches`, plus analytical metrics from Track A (`pick_velocity_30d`, `max_age_days`, `abc_class`, `rack_load_pct`).
4. **Database Impact:** No mandatory operational tables; reads precomputed velocity/aging attributes from `analytics.mart_aging_dead_stock` and `analytics.mart_abc_xyz_classification` via lightweight left join in scene builder.
5. **Backend Impact:**
   - Enrich `GET /api/v1/digital-twin/warehouses/{id}/scene` with per-bin `volumetric_pct`, `weight_pct`, `pick_count_30d`, `max_age_days`, `batch_count`, `mixed_status_flags`, and per-rack `current_load_kg` / `load_pct`.
   - Fix `update_warehouse_layout` (`warehouse_service.py:441`) to enforce warehouse ownership AND atomically translate child `WarehouseBin.{pos_x, pos_z}` when a rack moves.
   - Add `GET /api/v1/digital-twin/warehouses/{id}/utilization` returning volumetric vs weight utilization, honeycombing index, ergonomic A-class score, and zone/rack breakdown.
   - Stream compact bin-delta payloads via PostgreSQL `LISTEN/NOTIFY` WebSocket updates.
6. **Frontend Impact:**
   - Fix `InstancedBinsMesh` to use authoritative `bin.pos_y`, respect rack rotation, guard `bins.length === 0`, and render instanced rack frames (`InstancedMesh` for posts/beams/decks cutting 380 draw calls → 3 draw calls!).
   - Fix directional shadow camera frustum to warehouse dimensions (`floor_width_m × floor_depth_m`), bundle local Troika font (offline-safe), switch to `frameloop="demand"` (auto-invalidating on OrbitControls/animations/WS), cap `dpr={[1, 2]}`, add `ErrorBoundary` + `webglcontextlost` 2D grid fallback.
   - Store `selectedId` (not stale object) so Inspector live-updates on WS delta patches; add 3 new heatmap modes (`PICK_VELOCITY`, `AGING_DEAD_STOCK`, `RACK_STRUCTURAL_LOAD`) + status filter chips + Utilization KPI drawer + optional 3D Layout Edit mode for admins.
7. **API Impact:** Additive fields on `GET /api/v1/digital-twin/warehouses/{id}/scene`, new `GET /api/v1/digital-twin/warehouses/{id}/utilization`, hardened `PATCH /api/v1/digital-twin/warehouses/{id}/layout`, and WS delta event schema (`BIN_DELTA`).
8. **Dependencies:** ENH-F0.2 (PG `LISTEN/NOTIFY` WS sync), ENH-A.1/A.2 (for Velocity & Aging modes).
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Vitest unit tests for all 6 color modes & bin delta reducer; backend integration test confirming rack move updates child bin coordinates and rejects cross-warehouse rack IDs; performance benchmark confirming < 300ms scene API for 2,000 bins.
11. **Risks:** WebGL driver crashes on older warehouse PCs. *Mitigation:* Dedicated `ErrorBoundary` + 2D interactive zone/rack map fallback.

---

### ENH-D.2: Real Aisle-Aware Picking Path 3D Visualization, Transaction Playback & What-If Simulation

1. **Business Problem:** Current 3D simulation (`triggerSimulation`) and historical playback (`stepHistoricalPlayback`) are synthetic/fabricated demos (`DigitalTwinPage.tsx:153-228`), picking paths ignore warehouse aisles (cutting straight through racks) and are not connected to real `OutboundOrder`s, and `SPACE_REBALANCE` generates zero recommendations.
2. **Expected Value:** Turns the 3D Digital Twin from a visual showcase into a genuine operational decision tool: supervisors can visually verify optimal FEFO pick routes, audit real historical stock movements chronologically, and preview Slotting/Rebalance improvements before approving transfers.
3. **Required Data:** `warehouses` (dock coordinates), `warehouse_racks` (`aisle_code`, bounds), `warehouse_bins` (3D coordinates), `pick_tasks` (per `OutboundOrder`), `batch_events` (chronological movements with actual `from_bin_id`/`to_bin_id`), `optimization_runs` + `optimization_recommendations`.
4. **Database Impact:** No heavy navigation-mesh tables required at current scale—derive the aisle corridor graph deterministically from `warehouse_racks` (`aisle_code`, `pos_x`, `pos_z`, `width_m`, `depth_m`) and `warehouses` (cross-aisle corridors at `z_front` and `z_back`), with optional `warehouses.layout_metadata JSONB` for custom cross-aisles.
5. **Backend Impact:**
   - **Aisle-Aware Routing Solver:** Upgrade `optimize_picking_path` in `optimization_solvers.py` to build a deterministic 2D aisle-waypoint graph (docks → cross-aisles → rack aisles → bin access points) using Dijkstra pairwise distances + Nearest-Neighbor + bounded 2-opt (`max_iters=200`, `O(1)` incremental delta check instead of `O(K)` full tour recalc), returning ordered stops AND full polyline waypoints `[x, y, z]` that never clip through racks!
   - **Real Outbound Integration:** Automatically sequence `PickTask.sequence_order` using aisle-aware routing during `allocate_outbound_order` (configurable toggle) and expose `GET /api/v1/digital-twin/warehouses/{id}/picking-path/{outbound_order_id}`.
   - **Real Transaction Playback API:** `GET /api/v1/digital-twin/warehouses/{id}/playback?from_ts=...&to_ts=...&limit=200` returning chronological `batch_events` filtered to the selected warehouse with resolved actual `from_bin` / `to_bin` 3D coordinates, dock coordinates, batch/SKU info, and incremental bin qty deltas.
   - **Complete `SPACE_REBALANCE` Solver + What-If Preview API:** Implement real rack-load balancing move generation in `optimization_solvers.py` (`rebalance_rack_loads`), fix `optimize_slotting` (remove hardcoded 50-unit cap, weight-adjusted ergonomic bonus for > 10kg items, enforce Level/Rack capacity), expose `GET /api/v1/optimization/runs/{run_id}` with full recommendation coordinates, and add `POST /api/v1/digital-twin/warehouses/{id}/simulate` (deterministic what-if for Slotting, Rebalance, or Incoming Wave Capacity Fit).
6. **Frontend Impact:**
   - Replace synthetic `SimulationOverlay3D` with multi-segment **Aisle-Path 3D Renderer** (`PickingPathOverlay3D`: numbered stop markers, glowing aisle-routed polyline, animated picker avatar, naive vs optimized distance comparison badge).
   - Replace fake `stepHistoricalPlayback` with real **Timeline Playback Scrubber** (date-range selector, play/pause, 1×/2×/5× speed, event feed, real bin-to-bin/dock movement animations, dynamic bin highlight & delta badge).
   - Add **"Preview in 3D"** action on `SLOTTING` and `SPACE_REBALANCE` runs (rendering source → destination relocation arrows & projected before/after rack load metrics before clicking "Apply → Draft Transfer").
   - Trigger brief real-time aisle movement pulse animations automatically when live WS events arrive.
7. **API Impact:** `GET /api/v1/digital-twin/warehouses/{id}/picking-path/{outbound_order_id}`, `GET /api/v1/digital-twin/warehouses/{id}/playback`, `POST /api/v1/digital-twin/warehouses/{id}/simulate`, `GET /api/v1/optimization/runs/{run_id}`.
8. **Dependencies:** ENH-D.1, ENH-F0.1, ENH-F0.2.
9. **Implementation Complexity:** **High** (aisle-graph pathing + 3D polyline/playback synchronization).
10. **Testing Requirements:** Unit tests proving aisle-aware paths never intersect rack bounding boxes and strictly improve or equal naive distance; unit tests for `rebalance_rack_loads` reducing rack stddev; integration test verifying playback returns exact `from_bin_id`/`to_bin_id` matching `batch_events` for the requested warehouse only; Vitest tests for playback timeline reducer.
11. **Risks:** Irregular custom rack layouts could create disconnected aisle graphs. *Mitigation:* Automatically connect cross-aisle perimeter corridors around zone boundaries and fall back cleanly to obstacle-avoiding L-shaped corridor segments if an isolated rack exists.

---

## Track E — Business Intelligence & Executive Reporting

### ENH-E.1: Unified Warehouse KPI Suite & Curated Reporting Overhaul

1. **Business Problem:** Management cannot measure Order Fulfillment (OTIF), Receiving Dock-to-Stock time, Dispatch punctuality, Warehouse Picker Productivity, Inventory Record Accuracy (IRA), or Expiry Waste Value. Existing reports (`BC01`–`BC06`) have no date/warehouse filters, `BC04` is a stub, PDF exports mangle Vietnamese text and drop rows past 50, and `DashboardPage` executes 9 live OLTP queries including an inaccurate 100-row client-side movement chart.
2. **Expected Value:** Delivers single-source-of-truth executive & operational KPIs with sub-100ms load times, accurate multi-period trending, audit-ready Unicode exports, and zero OLTP contention during peak floor shifts.
3. **Required Data:** Phase 4 analytical facts (`analytics.fact_inventory_daily_snapshot`, `fact_inventory_movements`, `fact_order_fulfillment`, `fact_receiving_qc`, `fact_batch_lifecycle`, `fact_daily_warehouse_kpis`) + Cycle Count IRA records.
4. **Database Impact:** Entirely served from the `analytics` schema defined in `DATA_ENGINEERING_ROADMAP.md` (zero additional load on OLTP tables beyond incremental watermark reads).
5. **Backend Impact:**
   - Extract all analytics/report SQL out of `routers/intelligence.py` into dedicated `bi_service.py` and `report_export_service.py`.
   - Implement KPI calculators:
     - **Inventory KPIs:** Valuation (VND), Availability %, Occupancy %, Turnover, DIO, ABC/XYZ split.
     - **Warehouse Productivity:** Picks/Hour, Units/Hour, Putaways/Hour, Avg Pick Duration (`completed_at - started_at`), Dock-to-Stock Hours.
     - **Order Fulfillment:** OTIF %, On-Time Dispatch % (`dispatched_at::date <= sales_orders.due_date`), Line Fill Rate %, Unit Fill Rate %, Short-Pick Rate %, Order Cycle Time.
     - **Receiving Performance:** Receiving Accuracy %, Over/Under-Receipt %, Dock-to-Stock Hours, QC Turnaround Hours.
     - **Dispatch Performance:** On-Time Dispatch %, Pick-to-Dispatch Hours, Cancellation Rate %, Daily Shipped Volume.
     - **Inventory Accuracy (IRA):** Exact Bin IRA %, Tolerance IRA %, Gross/Net Variance VND, Adjustment Root-Cause mix.
     - **Expiry & Waste Analysis:** 30/60/90d Expiry Exposure (qty & VND), Projected Unsellable Risk, Actual Expired/Damaged/Recalled Waste VND & % of Inventory, FEFO Compliance %.
   - Upgrade `BC01`–`BC06` with `warehouse_id`, `from_date`, `to_date` filters, real data for `BC04`, stock-holding filter for `BC02`, full recall impact detail for `BC06`, streaming/chunked XLSX, and UTF-8 DejaVuSans paginated PDF (unlimited rows, styled tables, headers/footers, offloaded via `asyncio.to_thread()`).
6. **Frontend Impact:**
   - Refactor `DashboardPage` from 9 live OLTP queries down to **2 fast calls** (`GET /api/v1/bi/kpis/overview` + open alerts/action queue) where `warehouseId` and `dateRangeDays` filter *every* card and chart consistently!
   - Build full **Business Intelligence** workspace (tabs: Executive Overview, Fulfillment & Dispatch, Receiving & Suppliers, Productivity & Accuracy, Expiry & Waste, Reports Export Center with date/warehouse pickers and full preview tables for all reports).
7. **API Impact:** `GET /api/v1/bi/kpis/overview`, `/bi/productivity`, `/bi/fulfillment`, `/bi/receiving`, `/bi/dispatch`, `/bi/inventory-accuracy`, `/bi/expiry-waste`, plus upgraded query parameters on `/api/v1/reports/*`.
8. **Dependencies:** Phase 4 Analytical ELT (`DATA_ENGINEERING_ROADMAP.md`), ENH-B.3 (for IRA), ENH-C.2 (for Supplier KPIs), ENH-B.2 (for `pick_tasks.started_at`).
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Metric accuracy verification tests against known seeded fixture datasets (verifying OTIF, IRA, Turnover, Waste VND, Dock-to-Stock hours); Vietnamese UTF-8 PDF rendering & > 200-row pagination test; filter scoping tests (`warehouse_id`, `from_date`, `to_date`).
11. **Risks:** Historical KPIs prior to snapshot deployment will be empty for past dates. *Mitigation:* Include a deterministic backfill script reconstructing approximate historical daily snapshots from `batch_events` & seeded baseline `T0` so day-one charts are populated cleanly.

---

## Track F — Workflow Automation & Governance

### ENH-F.1: Configurable Multi-Level Approval Engine & Exception Handling

1. **Business Problem:** Current approvals are hardcoded 1-step Maker-Checker checks regardless of financial impact (a 50,000 VND count correction follows the exact same rule as a 500,000,000 VND write-off or high-value PO). Operational exceptions (QC failures, short-picks, over-receipts, transfer losses) lack structured resolution workflows.
2. **Expected Value:** Enforces enterprise financial governance without slowing routine low-risk floor operations; ensures every inventory exception reaches auditable closure.
3. **Required Data:** Document type (`INVENTORY_ADJUSTMENT`, `PURCHASE_REQUISITION`, `PURCHASE_ORDER`, `STOCK_TRANSFER`, `BATCH_RECALL`, `OUTBOUND_ORDER`), monetary value (`total_amount` or `abs(delta_qty) * unit_cost`), variance %, requester role.
4. **Database Impact:**
   - `approval_rules` (`entity_type`, `min_amount_vnd`, `max_amount_vnd`, `required_levels_json` e.g. `[{"level": 1, "role": "WAREHOUSE_MANAGER"}, {"level": 2, "role": "SUPER_ADMIN"}]`, `auto_approve_below_min BOOLEAN`, `priority`, `is_active`).
   - `approval_requests` (`entity_type`, `entity_id`, `rule_id`, `current_level`, `total_levels`, `status` (`PENDING`/`APPROVED`/`REJECTED`/`CANCELLED`), `amount_vnd`, `requested_by`, `completed_at`).
   - `approval_steps` (`request_id`, `step_level`, `required_role_code`, `status`, `decided_by`, `decision_note`, `decided_at`).
   - `operational_exceptions` (`exception_code`, `exception_type` (`SHORT_PICK`/`QC_FAIL`/`TRANSFER_VARIANCE`/`OVER_RECEIPT`/`EXPIRED_STOCK`/`SCAN_MISMATCH`), `severity`, `warehouse_id`, `reference_type`, `reference_id`, `status` (`OPEN`/`IN_REVIEW`/`RESOLVED`/`CLOSED`), `disposition` (`REALLOCATE`/`SCRAP`/`RETURN_TO_VENDOR`/`REWORK`/`WRITE_OFF`/`RECOUNT`), `assigned_to`, `resolved_by`, `resolution_notes`).
5. **Backend Impact:**
   - Centralized `approval_service.py`: evaluates matching `approval_rules`, spawns ordered `approval_steps`, enforces Maker-Checker (requester cannot approve *any* level; same approver cannot approve two consecutive levels), and executes registered domain callback atomically on final level approval.
   - `exception_service.py`: auto-opens `operational_exceptions` on short-pick, QC fail, transfer loss, or expiry block, with guided disposition handlers (e.g., `SCRAP` creates adjustment + `ADJUSTED` event; `RETURN_TO_VENDOR` logs `RETURNED` event and deducts quarantined stock).
6. **Frontend Impact:** Unified **"My Approvals Inbox"** page (accessible to Managers/Admins with badge count in sidebar), visual step progress tracker inside document drawers, **Approval Rules Admin** settings tab, and **Exceptions Queue** page with disposition modal.
7. **API Impact:** `GET /api/v1/approvals/pending`, `GET /api/v1/approvals/{request_id}`, `POST /api/v1/approvals/{request_id}/approve`, `POST /api/v1/approvals/{request_id}/reject`, `GET/POST/PATCH /api/v1/approval-rules`, `GET/POST/PATCH /api/v1/exceptions/*`.
8. **Dependencies:** ENH-F0.1, ENH-C.1 (for PR/PO approvals).
9. **Implementation Complexity:** **Medium–High**.
10. **Testing Requirements:** Multi-level sequence tests (L1 pass → still `PENDING` for L2 → L2 pass executes domain action), self-approval rejection at L1 & L2, duplicate approver across L1/L2 blocked, rejection at L1 terminates request cleanly, exception `RETURN_TO_VENDOR` & `SCRAP` stock accounting tests.
11. **Risks:** Overly complex workflow builder (BPMN/drag-and-drop) delays delivery and confuses admins. *Mitigation:* Keep `approval_rules` strictly declarative (entity type + VND/qty threshold + ordered role list)—covers 95% of real WMS governance with minimal complexity.

---

### ENH-F.2: SLA Tracking, Escalation Rules, Automated Notifications & Scheduled Reports

1. **Business Problem:** Expired batches sit `RELEASED` unless someone manually calls `/batches/scan-expired`; `WS /ws/alerts` never emits; `alert_deliveries` is write-only; overdue putaways, stuck QC lots, and unacknowledged critical alerts never escalate; and management must log in and click export manually every week.
2. **Expected Value:** Shifts SmartWMS 3D from reactive lookup to proactive exception-driven operations—catching expiry risks, SLA breaches, and stockouts automatically before customers are impacted.
3. **Required Data:** `sla_policies`, active operational records (`inbound_orders`, `quality_inspections`, `outbound_orders`, `sales_orders`, `alerts`, `approval_requests`), `scheduled_reports`, SMTP/Webhook config.
4. **Database Impact:**
   - `sla_policies` (`entity_type`, `trigger_status`, `target_minutes`, `warning_minutes`, `escalation_chain_json` e.g. `[{"after_minutes": 120, "target_role": "WAREHOUSE_MANAGER"}, {"after_minutes": 240, "target_role": "SUPER_ADMIN"}]`, `is_active`).
   - `sla_instances` (`policy_id`, `entity_type`, `entity_id`, `warehouse_id`, `started_at`, `warning_at`, `due_at`, `completed_at`, `status` (`ON_TRACK`/`AT_RISK`/`BREACHED`/`MET`), `escalation_level`, `last_escalated_at`).
   - `notification_outbox` (`id`, `channel` (`IN_APP`/`EMAIL`/`WEBHOOK`), `recipient_user_id`, `recipient_address`, `subject`, `payload_json`, `status` (`PENDING`/`SENT`/`FAILED`), `retry_count`, `next_retry_at`, `last_error`, `created_at`).
   - `scheduled_reports` (`name`, `report_type`, `format` (`xlsx`/`pdf`), `filters_json`, `cron_expression`, `recipient_emails_json`, `is_active`, `last_run_at`, `next_run_at`, `created_by`) + `scheduled_report_runs`.
   - `job_runs` (`job_name`, `started_at`, `finished_at`, `status`, `records_processed`, `error_message`, `worker_id`).
5. **Backend Impact:**
   - Deploy **one lightweight background worker container** (`wms_worker` using the *same* `backend/Dockerfile` image with `CMD ["python", "-m", "app.worker"]`) utilizing PostgreSQL advisory locks (`pg_try_advisory_lock`) + APScheduler to run:
     - **Every 1 min:** `notification_outbox` dispatcher (SMTP/Webhook with exponential retry) & `sla_escalation_evaluator`.
     - **Every 15 min:** `alert_rule_evaluator` (expiring batches using `expiry_warning_days`, low stock, overcapacity, overdue orders) pushing deduplicated alerts + live `WS /ws/alerts` via PG `LISTEN/NOTIFY`.
     - **Hourly:** `auto_expire_batches` (BR-10 automated), `refresh_token_pruner`.
     - **Daily 00:15 UTC:** Analytical ELT pipeline (Phase 4) + `scheduled_reports` executor.
   - Fix `GET /alerts` to join `alert_deliveries` for per-user `is_read` & accurate `unread_count`, and wire `NotificationsPage` + `NotificationPanel` to `WS /ws/alerts` with consistent React Query keys!
6. **Frontend Impact:**
   - Live `useAlertsWebSocket` hook updating `NotificationPanel` bell badge and popping real-time toast alerts for `HIGH`/`CRITICAL` events.
   - SLA status badges (`ON_TRACK` / `AT_RISK` / `BREACHED`) on Inbound, QC, Outbound, and Approvals screens + SLA Compliance dashboard panel.
   - **Scheduled Reports** manager tab on Reports page (create/toggle/run-now/download history).
7. **API Impact:** `GET/POST/PATCH /api/v1/sla/policies`, `GET /api/v1/sla/dashboard`, `GET /api/v1/alerts/unread-count`, `POST /api/v1/alerts/{id}/dismiss`, `GET/POST/PATCH/DELETE /api/v1/scheduled-reports`, `POST /api/v1/scheduled-reports/{id}/run-now`, `GET /api/v1/jobs/runs`.
8. **Dependencies:** ENH-F0.2 (PG `LISTEN/NOTIFY`), ENH-E.1 (report generators).
9. **Implementation Complexity:** **Medium**.
10. **Testing Requirements:** Worker advisory-lock mutual exclusion test (2 worker loops cannot double-run a job), SLA breach → L1/L2 escalation progression test using frozen clock, alert deduplication (`UNIQUE NULLS NOT DISTINCT`) test, `notification_outbox` retry & dead-letter test, scheduled report file generation test.
11. **Risks:** Email/SMTP misconfiguration could block worker loop or flood inboxes. *Mitigation:* Strictly decouple alert creation from delivery via `notification_outbox`, enforce per-alert cooldown/dedup, cap retries at 5 with dead-letter `FAILED` status, and treat SMTP as optional (`SMTP_ENABLED=false` defaults cleanly to in-app + WS).

---

## Track G — Pragmatic System Engineering (Cross-Cutting)

### ENH-G.1: Observability, Lightweight Caching, Backup Automation & Full-Stack QA/CI

1. **Business Problem:** Unhandled HTTP 500s disappear unlogged; there is zero `/metrics` telemetry for latency, DB pool saturation, or worker health; 4-table RBAC joins and `system_settings` hit PostgreSQL uncached on every request; backups are manual-only without automated restore verification; and CI/CD + frontend/E2E test coverage are absent.
2. **Expected Value:** Prevents silent production regressions, cuts p95 API latency by 30–50%, guarantees verifiable disaster recovery (RPO ≤ 24h, RTO ≤ 30m), and establishes automated quality gates on every commit.
3. **Required Data:** Runtime telemetry, `system_settings`, backup artifacts, test fixtures.
4. **Database Impact:** None beyond `job_runs` (ENH-F.2) and index optimizations (ENH-F0.1).
5. **Backend Impact:**
   - Add `prometheus-fastapi-instrumentator` (or custom lightweight Prometheus text formatter) exposing `/metrics` (restricted to internal network / `SUPER_ADMIN` or separate metrics port): request latency histograms, error rates, asyncpg pool checked-out/overflow gauges, active WS connections, and `wms_worker` job success/duration gauges.
   - Add in-process TTL cache (`cachetools.TTLCache`, max 10s–60s) for `system_settings` and role→permission maps, immediately invalidated across all workers via PG `NOTIFY wms_cache_invalidate` on `PUT /settings/{key}` or `POST /users/{id}/roles`—achieving shared cache coherence **without adding Redis**!
   - Add `scripts/verify_backup_restore.sh` (automated monthly/CI restore into ephemeral test DB verifying `alembic_version`, table count, trigger count, and BR-22 stock integrity) + scheduled backup retention rotation (keep 7 daily, 4 weekly, 3 monthly).
6. **Frontend Impact:** Zero user-facing UI clutter; add **System Health & Jobs** tab inside Admin Settings (`SUPER_ADMIN` only) displaying `job_runs` history, ELT watermarks, and DQ status.
7. **API Impact:** `GET /metrics` (internal), `GET /api/v1/health/ready` (DB + worker heartbeat check), `GET /api/v1/admin/jobs/runs`.
8. **Dependencies:** ENH-F0.2.
9. **Implementation Complexity:** **Low–Medium**.
10. **Testing Requirements:** Add `.github/workflows/ci.yml` running `ruff`, `mypy`, `pytest --cov=app --cov-fail-under=80`, `npm run typecheck`, `npm run test` (Vitest with coverage on `httpClient`, `AuthContext`, `DigitalTwin`, and critical pages), `npm run build`, plus Playwright browser E2E suite covering Login → Inbound → QC → Putaway → Outbound FEFO → 3D Twin Verification → Traceability Recall.
11. **Risks:** Overly strict CI coverage gates on day one could block urgent fixes. *Mitigation:* Ramp coverage gate progressively (70% in M0 → 80% in M1+) and keep Playwright E2E focused on 5–6 high-value critical paths so CI finishes in < 5 minutes.

