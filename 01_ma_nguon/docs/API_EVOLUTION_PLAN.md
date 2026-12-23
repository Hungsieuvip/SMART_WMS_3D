# SmartWMS 3D — API Evolution Plan

**Document Scope:** Backward-Compatible REST (`/api/v1`) and WebSocket (`/ws`) Evolution Covering Platform Hardening, Missing CRUD Completions, Real-Time Delta Protocol, and New Enterprise Capability Endpoints
**Baseline:** 98 REST endpoints + 3 WebSocket channels (JSON envelope `{success, data, meta, error}`)
**Policy:** Strict additive evolution under `/api/v1`—no breaking changes to existing request/response payloads.

---

## 1. Cross-Cutting API Platform Standards (Milestone M0–M1)

### 1.1 Fix & Standardize Pagination, Search, and Sorting
Currently `sort_by`/`sort_dir` are ignored in **14/14** paginated endpoints, `search` is ignored in **10/14**, and **8 endpoints are unbounded**.

- **Unified Query Contract (`PaginationParams` v2):**
  - `page` (default `1`, min `1`), `page_size` (default `20`, max `100`).
  - `search` (trimmed, escaped for `%`/`_` wildcards before `ILIKE`).
  - `sort_by` validated against an explicit per-endpoint **allow-list** (returning `422 INVALID_SORT_FIELD` if invalid); `sort_dir` (`asc` | `desc`).
  - **Cursor / Keyset Pagination option** (`cursor=<last_sequence_no>&limit=50`) on append-only streams (`GET /inventory/ledger`, `GET /audit-logs`, `GET /digital-twin/warehouses/{id}/playback`) to avoid `OFFSET` degradation at high page numbers.
- **Paginate All Currently Unbounded Endpoints** (maintaining backward compatibility with `page=1&page_size=50` default and `meta.pagination`):
  - `GET /api/v1/bins` (+ filters: `warehouse_id`, `zone_id`, `rack_id`, `level_id`, `status`, `bin_type`, `has_stock`)
  - `GET /api/v1/optimization/runs` (+ filters: `warehouse_id`, `algorithm_type`, `status`)
  - `GET /api/v1/optimization/forecast-replenishment` (+ filters: `warehouse_id`, `urgency`, `needs_reorder`, `abc_class`, `search`)
  - `GET /api/v1/reports/batch-expiry` (+ `warehouse_id`, `only_in_stock=true`, `page`, `page_size` when `format=json`)
  - `GET /api/v1/reports/supplier-performance`, `GET /api/v1/reports/recall-audit`, `GET /api/v1/categories`, `GET /api/v1/warehouses`.

### 1.2 Idempotency, Optimistic Concurrency & Error Hygiene
- **`Idempotency-Key` Header:** Supported (and recommended in frontend `httpClient.ts` on retries) on all financial/stock state-mutating `POST` endpoints (`receive`, `putaway`, `allocate`, `complete_pick_task`, `dispatch`, `complete_transfer`, `adjustments`, `recalls`, `purchase-orders`, `approvals/*/approve`).
  - Identical key + matching SHA-256 request body within 24h → replays original status & JSON body with header `X-Idempotency-Replayed: true`.
  - Identical key + different request body → `409 IDEMPOTENCY_KEY_CONFLICT`.
- **Optimistic Concurrency:** All mutable document responses include `"row_version": <int>`. Mutating `PATCH`/`POST` actions accept optional `row_version` (body) or `If-Match: "<version>"` header → mismatch returns `409 VERSION_CONFLICT` with latest version metadata.
- **Sanitized Deterministic Error Translation (`app/core/exceptions.py`):**
  - PostgreSQL `40P01` (deadlock) → `503 CONCURRENCY_CONFLICT` + `Retry-After: 1`
  - PostgreSQL `55P03` (lock timeout) → `503 RESOURCE_LOCKED` + `Retry-After: 1`
  - PostgreSQL `42501` (immutability trigger) → `403 IMMUTABLE_RECORD`
  - PostgreSQL `IntegrityError` → mapped cleanly by constraint name (`23505` duplicate → `409 DUPLICATE_RESOURCE`, `23503` FK → `409 REFERENTIAL_INTEGRITY_VIOLATION`, `23514` CHECK → `422 CONSTRAINT_VIOLATION`) with **zero raw SQL or DB detail leaked** in production.
  - Unhandled exceptions → logged at `ERROR` with `exc_info=True` and `request_id`, returning clean `500 INTERNAL_SERVER_ERROR`.
- **Request ID Sanitization:** Validate `X-Request-ID` against `^[A-Za-z0-9._-]{1,64}$`; replace invalid/oversized values with generated `req_<hex16>` (eliminates 500 `StringDataRightTruncationError`).

### 1.3 Auth & WebSocket Protocol Hardening
- **Short-Lived WS Ticket (`POST /api/v1/auth/ws-ticket`):**
  - Authenticated users request a 30-second single-use ticket scoped to a channel (`warehouse:{id}`, `alerts`, `optimization:{run_id}`), returning `{"ticket": "wst_...", "expires_in": 30}`.
  - Clients connect to `/ws/warehouse/{id}?ticket=wst_...` — **eliminating JWT access token leakage in Nginx/proxy logs**.
  - Server runs 30s WebSocket ping/pong keepalive and re-validates user `is_active` & `token_version` every 5 minutes (closing with `4401` on revocation).
- **Multi-Worker Delta Broadcast Protocol (via PostgreSQL `LISTEN/NOTIFY`):**
  - Every stock/layout mutation atomically increments `warehouses.scene_sequence` in the same DB transaction and emits `pg_notify('wms_events', ...)` post-commit.
  - **Compact Delta Frame (`WS /ws/warehouse/{warehouse_id}`):**
    ```json
    {
      "event": "BIN_DELTA",
      "action": "OUTBOUND_DISPATCHED",
      "warehouse_id": "uuid",
      "sequence": 42,
      "timestamp": "2026-12-05T10:15:00Z",
      "payload": {
        "order_code": "OUT-20261205-A1B2C3",
        "changed_bins": [
          {
            "bin_id": "uuid",
            "total_qty": "120.000",
            "occupancy_pct": 48.5,
            "visual_state": "OCCUPIED",
            "batches": [...]
          }
        ],
        "movement_hint": {
          "from_bin_id": "uuid",
          "to_dock": "OUTBOUND",
          "qty": "30.000"
        },
        "requires_full_resync": false
      }
    }
    ```
  - Frontend patches `changed_bins` directly in React Query cache and triggers a subtle 3D movement pulse; only if `msg.sequence > lastSequence + 1` (gap detected) or `requires_full_resync === true` does it re-fetch the full 3D scene!
- **Active Alert & Optimization Channels:**
  - `WS /ws/alerts`: emits `ALERT_CREATED`, `ALERT_ESCALATED`, `ALERT_RESOLVED` immediately via PG `LISTEN/NOTIFY`.
  - `WS /ws/optimization/{run_id}`: emits `OPTIMIZATION_PROGRESS` / `OPTIMIZATION_COMPLETED` when background worker finishes long runs.

---

## 2. Completing Missing Endpoints in Existing Modules (Milestone M0–M1)

| Method & Path | RBAC Permission | Purpose / Gap Closed |
|---|---|---|
| `POST /api/v1/auth/ws-ticket` | Authenticated | Issue 30s single-use WebSocket handshake ticket (replaces `?token=`). |
| `GET /api/v1/inbound-orders/{order_id}` | `inbound:read` | Full detail with line items, SKU/product names, batch codes, staging/target bins, PO link. |
| `PATCH /api/v1/inbound-orders/{order_id}` | `inbound:update` *(existing unused perm)* | Edit `DRAFT` inbound order items/notes/expected date. |
| `POST /api/v1/inbound-orders/{order_id}/cancel` | `inbound:cancel` *(existing unused perm)* | Cancel `DRAFT`/`CONFIRMED` inbound order before receipt. |
| `GET /api/v1/sales-orders/{order_id}` | `sales_order:read` | Full detail including `sales_order_items` (currently never serialized!). |
| `POST /api/v1/sales-orders/{order_id}/confirm` | `sales_order:approve` *(existing perm)* | Confirm `DRAFT → CONFIRMED` sales order. |
| `POST /api/v1/sales-orders/{order_id}/cancel` | `sales_order:cancel` *(existing perm)* | Cancel unshipped sales order cleanly. |
| `POST /api/v1/sales-orders/{order_id}/create-outbound` | `outbound:create` | 1-click spawn linked `OutboundOrder` for remaining unallocated SO quantities. |
| `GET /api/v1/outbound-orders/{order_id}` | `outbound:read` | Full detail with items, `pick_tasks` (including **Bin Code, Batch Code, Expiry, Sequence**). |
| `POST /api/v1/outbound-orders/{order_id}/pick-tasks/{task_id}/start` | `outbound:execute` | Transition `PENDING → IN_PROGRESS`, record `started_at` for picker productivity KPIs. |
| `GET /api/v1/stock-transfers/{transfer_id}` | `transfer:read` | Full detail with items, SKU, batch code, source/dest bin codes. |
| `POST /api/v1/stock-transfers/{transfer_id}/cancel` | `transfer:approve` | Cancel `DRAFT`/`APPROVED` transfer and release `qty_reserved` (closes stock-lock trap!). |
| `GET /api/v1/batches/{batch_id}` | `batch:read` | Single batch detail with current bin distribution & QC history. |
| `GET /api/v1/traceability/recalls` | `traceability:read` | Paginated recall register with `batch_recall_impacts` counts & containment rates. |
| `GET /api/v1/traceability/recalls/{recall_id}` | `traceability:read` | Detailed recall view returning full `batch_recall_impacts` rows (bins, transfers, outbounds, customers). |
| `GET /api/v1/optimization/runs/{run_id}` | `optimization:read` | Returns persisted `optimization_recommendations` with 3D coordinates & rationale (currently unreadable!). |
| `GET /api/v1/alerts/unread-count` | `alert:read` | Accurate per-user unread alert count from `alert_deliveries` (fixes bell badge capped at 6). |
| `POST /api/v1/alerts/{alert_id}/dismiss` | `alert:resolve` | Dismiss false-positive/informational alert cleanly. |
| `GET /api/v1/warehouses/{warehouse_id}/topology` | `warehouse:read` | Hierarchical `Zone → Rack → Level → Bin` tree for 4-level location management UI. |
| `PATCH /api/v1/zones/{id}`, `/racks/{id}`, `/levels/{id}` | `warehouse:update` | Complete topology maintenance CRUD (including guarded updates). |
| `GET /api/v1/audit-logs/export` | `audit:export` *(existing unused perm)* | Export filtered audit trail to XLSX/CSV for compliance audits. |

---

## 3. New Domain API Catalog (Tracks A–F & Data Engineering)

### 3.1 Track B — Barcode, QR & Cycle Counting (Milestone M1)

| Method & Path | RBAC Permission | Summary & Key Contract Details |
|---|---|---|
| `POST /api/v1/scan/resolve` | `inventory:read` | Body `{code, warehouse_id}`. Verifies QR HMAC if `QR-*`, resolves `PRODUCT`/`BATCH`/`BIN`, returns live entity summary & stock. |
| `POST /api/v1/scan/verify` | `inventory:read` | Body `{warehouse_id, operation_type, reference_id, scanned_code, expected_entity_type, expected_entity_id, device_type}`. Persists `scan_verifications` row; returns `MATCH` or `409 SCAN_MISMATCH`. |
| `GET /api/v1/bins/{bin_id}/qr` | `warehouse:read` | Returns PNG QR image for `location_qr_token`. |
| `GET /api/v1/warehouses/{warehouse_id}/bin-labels.pdf` | `warehouse:read` | Printable A4 PDF sheet of Location QR labels filtered by `zone_id` / `rack_id`. |
| `GET /api/v1/batches/{batch_id}/label.pdf` | `traceability:qr_generate` | Printable Batch Label PDF (QR + Batch Code + SKU + Expiry + Storage Type). |
| `GET /api/v1/cycle-counts/plans` | `inventory:read` | List cycle count plans (paginated). |
| `POST /api/v1/cycle-counts/plans` | `inventory:adjust_approve` | Create ABC/Zone/Random cycle count plan. |
| `GET /api/v1/cycle-counts/sessions` | `inventory:read` | Paginated count sessions filtered by `warehouse_id`, `status`. |
| `POST /api/v1/cycle-counts/sessions` | `inventory:adjust_request` | Generate session from plan or selected zones/bins/SKUs. |
| `GET /api/v1/cycle-counts/sessions/{id}` | `inventory:read` | Returns session + lines; **redacts `system_qty_snapshot`** when `blind_count=true` for non-approver counters. |
| `POST /api/v1/cycle-counts/sessions/{id}/start` | `inventory:adjust_request` | Snapshots live stock (`DRAFT → IN_PROGRESS`), optionally freezes bins. |
| `POST /api/v1/cycle-counts/sessions/{id}/lines/{line_id}/count` | `inventory:adjust_request` | Submit 1st count (+ optional `scan_proof`); auto-flags `RECOUNT_REQUIRED` if variance exceeds tolerance. |
| `POST /api/v1/cycle-counts/sessions/{id}/lines/{line_id}/recount` | `inventory:adjust_request` | Submit 2nd blind count (enforces different user from 1st counter when available). |
| `POST /api/v1/cycle-counts/sessions/{id}/approve` | `inventory:adjust_approve` | Maker-Checker approval: posts net `InventoryAdjustment` records, updates IRA, unfreezes bins. |
| `POST /api/v1/cycle-counts/sessions/{id}/cancel` | `inventory:adjust_approve` | Cancels session and unfreezes bins. |

### 3.2 Track A & E — Inventory Intelligence & Business Intelligence (Milestone M2)

| Method & Path | RBAC Permission | Summary & Key Contract Details |
|---|---|---|
| `GET /api/v1/intelligence/abc-xyz` | `report:read` | Filters: `warehouse_id`, `abc_class`, `xyz_class`, `search`, pagination. Returns 3×3 matrix summary + SKU detail rows. |
| `POST /api/v1/intelligence/abc-xyz/recalculate` | `optimization:run` | Triggers immediate ABC–XYZ recomputation into `analytics.mart_abc_xyz_classification`. |
| `GET /api/v1/intelligence/aging` | `report:read` | Filters: `warehouse_id`, `category_id`, `bucket`. Returns qty & VND aging bracket distribution + paginated batch/SKU rows. |
| `GET /api/v1/intelligence/dead-stock` | `report:read` | Filters: `warehouse_id`, `status_flag` (`SLOW_MOVING`/`DEAD_STOCK`/`EXPIRY_EXCEEDS_DEMAND`). Paginated + `?format=xlsx`. |
| `GET /api/v1/intelligence/turnover` | `report:read` | Filters: `warehouse_id`, `window_days` (`30`/`90`/`365`), `category_id`. Returns annualized turnover ratio & DIO by warehouse/category/SKU. |
| `GET /api/v1/intelligence/stockout-risk` | `report:read` | Filters: `warehouse_id`, `urgency`. Paginated SKU list with Risk Score (0–100), DoS, clean Net Position, Dynamic ROP, Statistical SS. |
| `GET /api/v1/intelligence/overstock-risk` | `report:read` | Filters: `warehouse_id`. Excess units, excess VND, bin occupancy share, expiry-before-sellout risk. |
| `GET/PUT /api/v1/intelligence/warehouse-policies/{warehouse_id}/{product_id}` | `product:update` | Read/update per-warehouse service level, safety stock/ROP overrides, min/max, MOQ, lead time. |
| `GET /api/v1/demand-forecasts` | `optimization:read` | Paginated persisted forecasts with `method`, `backtest_wape_pct`, `backtest_bias_pct`, and historical actuals series. |
| `POST /api/v1/demand-forecasts/run` | `optimization:run` | Runs Holt/Croston/EWMA forecaster and persists into `demand_forecasts`. |
| `GET /api/v1/bi/kpis/overview` | `dashboard:read` | Unified fast (< 50ms) Dashboard payload from `analytics.fact_daily_warehouse_kpis` + live stock header; supports `warehouse_id`, `from_date`, `to_date`. |
| `GET /api/v1/bi/fulfillment` | `report:read` | OTIF %, On-Time Dispatch %, Line/Unit Fill Rate %, Short-Pick %, Order Cycle Time trends. |
| `GET /api/v1/bi/receiving` | `report:read` | Dock-to-Stock hours, Receiving Accuracy %, Over/Under-Receipt %, QC Turnaround trends. |
| `GET /api/v1/bi/dispatch` | `report:read` | On-Time Dispatch %, Pick-to-Dispatch hours, Cancellation %, daily volume trends. |
| `GET /api/v1/bi/productivity` | `report:read` | Picks/hour, Units/hour, Putaways/hour, operator & shift productivity breakdown. |
| `GET /api/v1/bi/inventory-accuracy` | `report:read` | Exact & Tolerance IRA %, variance VND trends, adjustment root-cause distribution. |
| `GET /api/v1/bi/expiry-waste` | `report:read` | 30/60/90d expiry exposure (qty & VND), actual expired/damaged/recalled scrap value, FEFO compliance %. |
| `GET /api/v1/reports/*` *(Upgraded BC01–BC06)* | `report:read` (+`report:export`) | Add optional `warehouse_id`, `from_date`, `to_date` across all 6 reports; fix `BC04` to use `supplier_scorecards` / `fact_receiving_qc`. |

### 3.3 Track C — Procurement & Supplier Evaluation (Milestone M3)

| Method & Path | RBAC Permission | Summary & Key Contract Details |
|---|---|---|
| `GET /api/v1/replenishment/suggestions` | `optimization:read` | Paginated open replenishment recommendations with urgency, net position, preferred supplier, MOQ-adjusted order qty. |
| `POST /api/v1/replenishment/suggestions/convert-to-pr` | `procurement:create` | Body `{suggestion_ids: [...], needed_by}` → creates grouped draft `PurchaseRequisition`s by warehouse. |
| `POST /api/v1/replenishment/suggestions/{id}/dismiss` | `procurement:create` | Dismisses suggestion with reason. |
| `GET/POST /api/v1/purchase-requisitions` | `procurement:read` / `create` | Paginated PR list & manual PR creation. |
| `GET/PATCH /api/v1/purchase-requisitions/{id}` | `procurement:read` / `update` | PR detail & edit while `DRAFT`. |
| `POST /api/v1/purchase-requisitions/{id}/submit` | `procurement:create` | `DRAFT → SUBMITTED` (triggers multi-level approval workflow). |
| `POST /api/v1/purchase-requisitions/{id}/convert-to-po` | `procurement:approve` | Splits approved PR lines by supplier into draft `PurchaseOrder`s. |
| `GET/POST /api/v1/purchase-orders` | `procurement:read` / `create` | Paginated PO register & creation. |
| `GET/PATCH /api/v1/purchase-orders/{id}` | `procurement:read` / `update` | PO detail with cumulative received vs remaining qty per line. |
| `POST /api/v1/purchase-orders/{id}/approve` | `procurement:approve` | Approves PO (or routes through multi-level `approval_requests`). |
| `POST /api/v1/purchase-orders/{id}/send` | `procurement:approve` | Marks PO `SENT` to supplier + optional email via `notification_outbox`. |
| `POST /api/v1/purchase-orders/{id}/create-inbound` | `inbound:create` | Spawns an `InboundOrder` (ASN/GRN) for selected remaining PO quantities (supports multi-truck partial receipts). |
| `POST /api/v1/purchase-orders/{id}/close` | `procurement:approve` | Short-closes or completes PO cleanly. |
| `GET /api/v1/inbound-orders/expected-schedule` | `inbound:read` | Upcoming expected arrivals from open POs & `CONFIRMED` inbounds sorted by ETA. |
| `GET/POST/PATCH /api/v1/suppliers/{id}/products` | `supplier:read` / `update` | Manage supplier SKU catalog, price, MOQ, contracted lead time. |
| `GET /api/v1/suppliers/evaluations` | `supplier:read` | Paginated supplier scorecards (`OTD %`, `Fill Rate %`, `QC Pass %`, `Composite Score`, `Tier`). |
| `GET /api/v1/suppliers/{id}/scorecard` | `supplier:read` | Multi-period scorecard trend for a single supplier. |

### 3.4 Track D — Advanced 3D Digital Twin (Milestone M3)

| Method & Path | RBAC Permission | Summary & Key Contract Details |
|---|---|---|
| `GET /api/v1/digital-twin/warehouses/{id}/scene` *(Enhanced)* | `digital_twin:read` | Adds `ETag` support, per-bin `volumetric_pct`, `weight_pct`, `pick_count_30d`, `max_age_days`, `mixed_status_flags`, and per-rack `load_pct`. |
| `GET /api/v1/digital-twin/warehouses/{id}/utilization` | `digital_twin:read` | Volumetric vs weight utilization, honeycombing index, ergonomic A-class %, under/over-utilized rack list. |
| `GET /api/v1/digital-twin/warehouses/{id}/picking-path/{outbound_order_id}` | `digital_twin:read` | Returns aisle-routed 3D polyline waypoints `[x,y,z]`, ordered stops (Bin/Batch/SKU/Qty), naive vs optimized distance saved. |
| `GET /api/v1/digital-twin/warehouses/{id}/playback` | `digital_twin:read` | Query: `from_ts`, `to_ts`, `event_types`, `cursor`, `limit`. Returns chronological DB movements with true source/dest 3D coordinates and bin qty deltas. |
| `POST /api/v1/digital-twin/warehouses/{id}/simulate` | `optimization:run` | Deterministic What-If preview (`SLOTTING_PREVIEW`, `REBALANCE_PREVIEW`, `INBOUND_WAVE_FIT`) returning proposed 3D vectors and before/after KPI deltas (zero DB stock mutation). |

### 3.5 Track F & G — Workflow Automation, SLA, Scheduled Reports & Ops (Milestone M2–M3)

| Method & Path | RBAC Permission | Summary & Key Contract Details |
|---|---|---|
| `GET /api/v1/approvals/pending` | Authenticated *(role-filtered)* | Inbox of approval steps awaiting the current user's role(s) (excluding self-created requests). |
| `GET /api/v1/approvals/{request_id}` | Authenticated | Approval chain status, step history, and linked entity preview. |
| `POST /api/v1/approvals/{request_id}/approve` | Role-checked via step | Approves current level; advances to next level or executes domain finalization atomically. |
| `POST /api/v1/approvals/{request_id}/reject` | Role-checked via step | Rejects request with mandatory reason and rolls back entity status to `REJECTED`. |
| `GET/POST/PATCH /api/v1/approval-rules` | `settings:write` | Configure threshold-based multi-level approval rules. |
| `GET/POST/PATCH /api/v1/exceptions` | `inventory:read` / `qc:inspect` | List/triage operational exceptions; `POST /exceptions/{id}/resolve` executes chosen disposition (`SCRAP`, `RETURN_TO_VENDOR`, `REALLOCATE`, `RECOUNT`). |
| `GET/POST/PATCH /api/v1/sla/policies` | `settings:write` | Manage SLA targets & escalation chains. |
| `GET /api/v1/sla/dashboard` | `dashboard:read` | Live SLA health (`ON_TRACK`, `AT_RISK`, `BREACHED`) & compliance % by workflow type. |
| `GET/POST/PATCH/DELETE /api/v1/scheduled-reports` | `report:export` | Manage cron-scheduled XLSX/PDF reports + `POST /{id}/run-now` + `GET /{id}/runs` download archive. |
| `GET /api/v1/admin/jobs/runs` | `settings:read_sensitive` | Inspect `wms_worker` background job logs, ELT watermarks, and `analytics.data_quality_results`. |
| `GET /api/v1/health/ready` | Public | Verifies PostgreSQL connectivity, Alembic head, and recent `wms_worker` heartbeat. |

---

## 4. New RBAC Permissions Added (Minimal, Cohesive)

Rather than fragmenting RBAC, reuse existing permissions wherever possible (including activating the unused `inbound:update`, `inbound:cancel`, `sales_order:approve`, `sales_order:cancel`, `audit:export`) and introduce only **7 new permissions**:
- `procurement:read`, `procurement:create`, `procurement:update`, `procurement:approve`
- `cycle_count:execute`, `cycle_count:approve` *(or map to `inventory:adjust_request` / `inventory:adjust_approve` if simpler)*
- `scan:override` *(supervisor bypass for damaged labels)*
- `workflow:manage` *(manage approval rules & SLA policies — assigned to `SUPER_ADMIN` and `WAREHOUSE_MANAGER`)*

