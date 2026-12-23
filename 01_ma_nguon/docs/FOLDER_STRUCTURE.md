# CẤU TRÚC THƯ MỤC & QUY CHUẨN MÃ NGUỒN (FOLDER STRUCTURE & CONVENTIONS)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc theo Lô tích hợp Bản sao số 3D  
**Phiên bản tài liệu:** 1.1 (Phase 2 Deliverable — Theo `SPEC.md` Rev 1.1)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  
**Tham chiếu đối soát:** `SYSTEM_ARCHITECTURE.md`, `Checklist_BTL_HTTTQL_v2026.pdf` (Tiêu chí 1.4, 2.4, 4.3)

---

## 1. Cấu trúc Thư mục Gốc (Repository Root Structure)

Toàn bộ dự án được tổ chức dưới dạng Monorepo thống nhất (`backend/` + `frontend/` + `docs/`), bảo đảm cài đặt và khởi chạy Clean-Room trong `≤ 3 phút` chỉ bằng `docker compose up --build` hoặc `make dev` (`Rubric 1.4`):

```text
/home/phanmh/Dự án/BTL LTHDT/
├── .github/
│   ├── pull_request_template.md        # Checklist PR bắt buộc (ruff, mypy, pytest, eslint, tsc, STATUS.md)
│   └── workflows/
│       └── ci.yml                      # GitHub Actions: Lint + Typecheck + Unit/Integration Tests
├── .env.example                        # Mẫu biến môi trường chuẩn (0 hard-code secrets/paths)
├── .gitignore                          # Loại trừ .env, __pycache__, node_modules, dist, .venv, *.log
├── docker-compose.yml                  # Điều phối 3 dịch vụ: postgres, backend, frontend (kèm healthchecks)
├── Makefile                            # Lệnh tắt: make dev, make migrate, make seed, make reset-db, make test, make lint
├── README.md                           # Hướng dẫn kiến trúc, tài khoản mẫu 7 RBAC roles & khởi chạy ≤ 3 phút
├── STATUS.md                           # Bảng theo dõi tiến độ kỹ thuật Phase 3–9 ([ ], [/], [x], [!])
├── Tài liệu/                           # [CHỈ ĐỌC] Tài liệu học phần & Rubric MI4090 gốc
├── docs/                               # Tài liệu Phân tích & Thiết kế Phase 0–2 (12 files .md)
│   ├── PROJECT_OVERVIEW.md
│   ├── BUSINESS_REQUIREMENTS.md
│   ├── FUNCTIONAL_REQUIREMENTS.md
│   ├── NON_FUNCTIONAL_REQUIREMENTS.md
│   ├── USER_ROLES.md
│   ├── USE_CASES.md
│   ├── SYSTEM_ARCHITECTURE.md
│   ├── DATABASE_DESIGN.md
│   ├── ERD.md
│   ├── API_SPECIFICATION.md
│   ├── FOLDER_STRUCTURE.md
│   └── DATA_FLOW.md
├── backend/                            # Dịch vụ Backend Python / FastAPI (Clean Architecture)
└── frontend/                           # Ứng dụng Frontend React / TypeScript / Three.js R3F
```

---

## 2. Cấu trúc Chi tiết Backend (`backend/` — 4-Layer Clean Architecture)

Cấu trúc Backend phản ánh trực tiếp **4 tầng Clean Architecture** trong `SYSTEM_ARCHITECTURE.md`:
- `app/api/` → **Tầng 1: API / Presentation**
- `app/application/` → **Tầng 2: Application / Service**
- `app/domain/` → **Tầng 3: Domain** (*Thuần Python, 0 import SQLAlchemy/FastAPI*)
- `app/infrastructure/` → **Tầng 4: Infrastructure** (*SQLAlchemy 2.0 ORM, WebSocket, Exporters, QR, Security*)

```text
backend/
├── Dockerfile                          # Multi-stage Python 3.11-slim + cài đặt font DejaVuSans/NotoSans cho PDF
├── pyproject.toml                      # Cấu hình dependencies, ruff, mypy (strict), pytest
├── alembic.ini                         # Cấu hình Alembic trỏ tới env.py đọc từ Pydantic Settings
├── alembic/
│   ├── env.py                          # Async Alembic migration runner
│   ├── script.py.mako
│   └── versions/                       # Các tệp migration (VD: 20261203_01_init_36_tables_and_triggers.py)
├── assets/
│   └── fonts/
│       ├── DejaVuSans.ttf              # Font UTF-8 chuẩn hiển thị dấu tiếng Việt cho ReportLab PDF
│       └── DejaVuSans-Bold.ttf
├── scripts/
│   ├── __init__.py
│   ├── seed_data.py                    # Script tạo ~450+ bản ghi mẫu 3 tháng khớp Bảng đối soát T0
│   └── reset_db.py                     # CLI 1-lệnh reset schema + migrate + seed phục vụ Rubric 2.3
├── app/
│   ├── __init__.py
│   ├── main.py                         # Khởi tạo FastAPI app, CORS, Security Headers, Exception Handlers, Routers & WS
│   ├── core/                           # Hạ tầng dùng chung (Shared Cross-Cutting Core)
│   │   ├── config.py                   # Pydantic BaseSettings duy nhất đọc từ .env (NFR-MAINT-02)
│   │   ├── logging.py                  # Structured JSON logging kèm request_id
│   │   ├── exceptions.py               # Global FastAPI exception handlers chuyển AppException -> JSON Error Envelope
│   │   └── container.py                # Composition Root / Dependency Injection wiring DIP Ports -> Adapters
│   ├── domain/                         # [TẦNG 3] Thuần Python (Headless Testable, 0 DB/Web Imports)
│   │   ├── exceptions.py               # Cây AppException thống nhất (InsufficientStock, CapacityExceeded, MakerChecker...)
│   │   ├── value_objects.py            # Coordinates3D, Quantity, Dimensions3D, TrackingStrategy, RoleCode
│   │   ├── events.py                   # AbstractDomainEvent + StockMutatedEvent, BatchRecalledEvent, QcCompletedEvent...
│   │   ├── ports/                      # DIP Interfaces (ABC / typing.Protocol)
│   │   │   ├── unit_of_work.py         # IUnitOfWork (begin, commit, rollback, collect_events)
│   │   │   ├── repositories.py         # IInventoryReadPort, IInventoryWritePort, IBatchRepository, IWarehouseRepository...
│   │   │   ├── allocation_strategy.py  # IAllocationStrategy (FEFO/FIFO DIP Port giữa MOD-08 và MOD-14)
│   │   │   ├── traceability_port.py    # ITraceabilityQueryPort (Chống circular dependency cho MOD-04)
│   │   │   ├── report_exporter.py      # IReportExporter (DIP Port cho Excel/PDF)
│   │   │   ├── event_bus.py            # IDomainEventBus
│   │   │   └── optimization_solver.py  # IOptimizationSolver + Snapshot DTOs bất biến
│   │   ├── entities/                   # Rich Domain Entities (Chống Anemic Model)
│   │   │   ├── warehouse.py            # Warehouse, WarehouseZone, WarehouseRack, WarehouseLevel, WarehouseBin
│   │   │   ├── product.py              # ProductCategory, Product
│   │   │   ├── supplier.py             # Supplier
│   │   │   ├── batch.py                # Batch, BatchEventFactory, BatchRecall
│   │   │   ├── inventory.py            # InventoryStock (reserve, release_reservation, move_to_quarantine, deduct_picked)
│   │   │   ├── inbound.py              # InboundOrder, InboundOrderItem
│   │   │   ├── outbound.py             # OutboundOrder, OutboundOrderItem, PickTask
│   │   │   ├── sales_order.py          # SalesOrder, SalesOrderItem
│   │   │   ├── stock_transfer.py       # StockTransfer, StockTransferItem
│   │   │   ├── quality_inspection.py   # QualityInspection
│   │   │   └── alert.py                # Alert, OptimizationRun
│   │   ├── policies/                   # Domain Business Rules (BR-01..BR-15)
│   │   │   ├── capacity_policy.py      # BR-05 (Bin/Level/Rack weight & volume + auto-FULL)
│   │   │   ├── storage_policy.py       # BR-06 (zone_type == storage_type) & BR-07 (allow_mixed_batches)
│   │   │   ├── maker_checker_policy.py # BR-15 (enforce_maker_checker & SUPER_ADMIN emergency override)
│   │   │   └── expiry_policy.py        # BR-09 & BR-10 (FEFO eligibility & auto-expire guard)
│   │   ├── states/                     # GoF State Pattern & State Transition Guards (BR-13)
│   │   │   ├── base_state.py
│   │   │   ├── batch_state.py          # PENDING_QC / RELEASED / QUARANTINED / EXPIRED / RECALLED / DEPLETED
│   │   │   ├── inbound_state.py        # DRAFT -> CONFIRMED -> RECEIVING -> QC_PENDING -> PUTAWAY -> COMPLETED
│   │   │   ├── outbound_state.py       # DRAFT -> APPROVED -> ALLOCATED -> PICKING -> PACKED -> DISPATCHED
│   │   │   └── transfer_state.py       # DRAFT -> APPROVED -> IN_TRANSIT -> COMPLETED
│   │   └── solvers/                    # MOD-14 Pure-Python Deterministic Solvers
│   │       ├── base_allocation.py      # BaseAllocationStrategy, FefoAllocationStrategy, FifoAllocationStrategy
│   │       ├── slotting_solver.py      # Algorithm 1: SLOTTING
│   │       ├── fefo_routing_solver.py  # Algorithm 2: FEFO_ROUTING (S-Shape + Nearest-Neighbor)
│   │       ├── rebalance_solver.py     # Algorithm 3: SPACE_REBALANCE
│   │       ├── anomaly_risk_solver.py  # Algorithm 4: ANOMALY_RISK (EWMA + Zero-Demand Guard)
│   │       └── factory.py              # OptimizationSolverFactory (GoF Factory Method)
│   ├── application/                    # [TẦNG 2] Use Case Services & Event Subscribers
│   │   ├── services/
│   │   │   ├── auth_service.py         # MOD-17: Login, Refresh rotation, Token Revocation
│   │   │   ├── user_rbac_service.py    # MOD-17: Users, 7 Roles, Permissions
│   │   │   ├── audit_settings_service.py # MOD-18: Audit query scoping & sensitive settings split
│   │   │   ├── product_service.py      # MOD-02: Categories & Products + BR-24 guard
│   │   │   ├── supplier_service.py     # MOD-11: Suppliers + BR-24 guard
│   │   │   ├── warehouse_service.py    # MOD-05: 4-level Zone/Rack/Level/Bin & 3D validation
│   │   │   ├── batch_service.py        # MOD-03: Batch lifecycle & Auto-Expire batch scan
│   │   │   ├── traceability_service.py # MOD-04: QR verify, Genealogy Facade & 2-Step Recall
│   │   │   ├── inventory_service.py    # MOD-06: Stock Ledger, Canonical Locking & Adjustments
│   │   │   ├── inbound_service.py      # MOD-07: Confirm, Receive (Staging/Quarantine), Split Putaway
│   │   │   ├── qc_service.py           # MOD-10: Pass/Fail/Conditional Pass & Maker-Checker Override
│   │   │   ├── sales_order_service.py  # MOD-12: Sales Orders & Sync
│   │   │   ├── outbound_service.py     # MOD-08: Approve, FEFO Allocate, Guided Pick/Short-Pick, Dispatch
│   │   │   ├── transfer_service.py     # MOD-09: Approve, Dispatch, Complete (2-phase + variance)
│   │   │   ├── digital_twin_service.py # MOD-13: Scene Snapshot, Bin Inspect, Layout Edit
│   │   │   ├── optimization_service.py # MOD-14: Snapshot builder, Run, Apply -> MOD-09 REBALANCE
│   │   │   ├── reporting_service.py    # MOD-15: ReportingQueryFacade (6 reports matching ledger 100%)
│   │   │   ├── alert_service.py        # MOD-16: Deduplicated alerts, Acknowledge, Resolve
│   │   │   └── dashboard_service.py    # MOD-01: Role-scoped DashboardOverviewFacade
│   │   └── subscribers/                # GoF Observer / Post-Commit Event Subscribers
│   │       ├── twin_ws_subscriber.py   # Chuyển StockMutatedEvent/Recall -> WS /ws/warehouse/{id}
│   │       ├── alert_subscriber.py     # Tự động phát sinh cảnh báo MOD-16
│   │       └── audit_subscriber.py     # Ghi dấu sự kiện trọng yếu vào MOD-18
│   ├── infrastructure/                 # [TẦNG 4] Concrete Implementations & Drivers
│   │   ├── db/
│   │   │   ├── session.py              # AsyncEngine, async_sessionmaker, lock_timeout config
│   │   │   ├── base.py                 # SQLAlchemy DeclarativeBase + UUID/Timestamp mixins
│   │   │   ├── unit_of_work.py         # SqlAlchemyUnitOfWork (ACID + collect_events post-commit)
│   │   │   ├── models/                 # 36 ORM Models chia theo 5 nhóm A–E (khớp DATABASE_DESIGN.md)
│   │   │   │   ├── identity.py         # users, roles, permissions, role_permissions, user_roles, refresh_tokens
│   │   │   │   ├── master_topology.py  # suppliers, product_categories, products, warehouses..bins
│   │   │   │   ├── batch_inventory.py  # batches, batch_events, inventory_stocks, adjustments, recalls
│   │   │   │   ├── operations.py       # inbound, sales, outbound, pick_tasks, transfers, qc
│   │   │   │   └── intelligence.py     # alerts, alert_deliveries, optimization_*, audit_logs, settings
│   │   │   └── repositories/           # Parameterized SQLAlchemy 2.0 Repositories (0 N+1 via selectinload)
│   │   │       ├── base_repo.py
│   │   │       ├── identity_repo.py
│   │   │       ├── master_repo.py
│   │   │       ├── warehouse_repo.py
│   │   │       ├── batch_repo.py
│   │   │       ├── inventory_repo.py   # Chuẩn hóa lock_stocks() sắp xếp (bin_id ASC, batch_id ASC)
│   │   │       ├── traceability_repo.py # SqlTraceabilityQueryAdapter (CTE Graph Traversal)
│   │   │       ├── inbound_repo.py
│   │   │       ├── outbound_repo.py
│   │   │       ├── transfer_repo.py
│   │   │       ├── qc_repo.py
│   │   │       ├── report_repo.py
│   │   │       └── alert_audit_repo.py
│   │   ├── security/
│   │   │   ├── password_hasher.py      # Argon2id / Bcrypt
│   │   │   ├── jwt_provider.py         # Access JWT (15m) + token_version + Refresh hash
│   │   │   └── rate_limiter.py         # Giới hạn tần suất /auth/login
│   │   ├── websocket/
│   │   │   ├── connection_manager.py   # Quản lý room /ws/warehouse/{id}, /ws/alerts, /ws/optimization/{id}
│   │   │   └── sequence_tracker.py     # Cấp phát sequence đơn điệu per-warehouse
│   │   ├── qr/
│   │   │   └── qr_generator.py         # Sinh HMAC token & render SVG/PNG label
│   │   └── exporters/
│   │       ├── factory.py              # ReportExporterFactory
│   │       ├── excel_exporter.py       # openpyxl + chống Formula Injection + formatting #,##0.###
│   │       └── pdf_exporter.py         # reportlab + nhúng DejaVuSans.ttf tiếng Việt UTF-8
│   └── api/                            # [TẦNG 1] FastAPI REST & WebSocket Presentation
│       ├── dependencies/
│       │   ├── auth.py                 # get_current_active_user, require_permissions(...)
│       │   └── pagination.py           # PaginationParams (page, page_size <= 100, sort_by, sort_dir)
│       ├── ws/
│       │   ├── warehouse_ws.py         # WS /ws/warehouse/{warehouse_id}
│       │   ├── alerts_ws.py            # WS /ws/alerts
│       │   └── optimization_ws.py      # WS /ws/optimization/{run_id}
│       └── v1/
│           ├── router.py               # Tổng hợp tất cả routers dưới tiền tố /api/v1
│           ├── schemas/                # Pydantic v2 Request/Response DTOs & Envelope chuẩn
│           │   ├── common.py           # ApiResponse[T], PaginatedMeta, ErrorResponse
│           │   └── ...                 # Schemas tương ứng 18 modules
│           └── routers/                # 18 Module Routers khớp API_SPECIFICATION.md
│               ├── health.py           # /api/v1/health
│               ├── auth.py             # /api/v1/auth/* (MOD-17)
│               ├── users_roles.py      # /api/v1/users/*, /roles/*, /permissions (MOD-17)
│               ├── audit_settings.py   # /api/v1/audit-logs, /settings (MOD-18)
│               ├── dashboard.py        # /api/v1/dashboard/overview (MOD-01)
│               ├── products.py         # /api/v1/categories/*, /products/* (MOD-02)
│               ├── batches.py          # /api/v1/batches/* (MOD-03)
│               ├── traceability.py     # /api/v1/traceability/* (MOD-04)
│               ├── warehouses.py       # /api/v1/warehouses/*, /zones/*, /racks/*, /levels/*, /bins/* (MOD-05)
│               ├── inventory.py        # /api/v1/inventory/* (MOD-06)
│               ├── inbound.py          # /api/v1/inbound-orders/* (MOD-07)
│               ├── outbound.py         # /api/v1/outbound-orders/* (MOD-08)
│               ├── transfers.py        # /api/v1/stock-transfers/* (MOD-09)
│               ├── qc.py               # /api/v1/qc-inspections/* (MOD-10)
│               ├── suppliers.py        # /api/v1/suppliers/* (MOD-11)
│               ├── sales_orders.py     # /api/v1/sales-orders/* (MOD-12)
│               ├── digital_twin.py     # /api/v1/digital-twin/* (MOD-13)
│               ├── optimization.py     # /api/v1/optimization/* (MOD-14)
│               ├── reports.py          # /api/v1/reports/* (MOD-15)
│               └── alerts.py           # /api/v1/alerts/* (MOD-16)
└── tests/
    ├── conftest.py                     # Fixtures: FakeUnitOfWork, Test DB Session, Auth Token Helpers
    ├── unit/                           # ≥ 18 Headless Unit Tests (AAA + Mock/Fake Repos, 0 DB)
    │   ├── test_inventory_invariants.py
    │   ├── test_capacity_storage_policies.py
    │   ├── test_qc_and_maker_checker.py
    │   ├── test_fefo_allocation_and_expiry.py
    │   ├── test_outbound_transfer_states.py
    │   ├── test_recall_and_alerts.py
    │   ├── test_optimization_solvers.py
    │   └── test_security_and_qr.py
    └── integration/                    # ≥ 8 Integration Tests trên PostgreSQL thật (~450+ seed rows)
        ├── test_acid_rollback_and_locks.py
        ├── test_deadlock_prevention.py
        ├── test_rbac_zero_trust.py
        ├── test_e2e_inbound_qc_outbound.py
        ├── test_batch_recall_cte.py
        ├── test_db_immutability_triggers.py
        ├── test_reports_reconciliation_export.py
        └── test_optimization_apply_and_settings.py
```

---

## 3. Cấu trúc Chi tiết Frontend (`frontend/` — Feature-Sliced Modular React + TypeScript)

Giao diện áp dụng mô hình **Feature-Sliced Design** kết hợp **Single Enterprise Main Shell** (`NFR-USE-01..05`), tách rõ màn hình **Master–Detail Catalog** (`MOD-02`, `MOD-05`, `MOD-11`) với **Operational Transaction Forms** (`MOD-07`..`MOD-10`, `MOD-12`) và khu vực **3D Digital Twin** (`MOD-13`):

```text
frontend/
├── Dockerfile                          # Node 20 build -> Nginx static serve + reverse proxy
├── nginx.conf                          # Proxy /api/v1 -> backend:8000 & /ws -> backend:8000 (WS Upgrade)
├── package.json                        # React 18, TS 5, Vite 5, Tailwind, R3F, Three, Recharts, TanStack Query, Zustand, Zod
├── tsconfig.json                       # Bật "strict": true, "noImplicitAny": true, path alias "@/*"
├── vite.config.ts                      # Alias "@/" & cấu hình Vitest
├── tailwind.config.ts                  # darkMode: 'class', Enterprise SaaS color tokens
├── index.html
├── src/
│   ├── main.tsx                        # Mount App + QueryClientProvider + ThemeProvider
│   ├── app/
│   │   ├── App.tsx                     # Root ErrorBoundary + Toaster + RouterProvider
│   │   ├── router.tsx                  # React Router v6 routes + ProtectedRoute (RBAC permission guard)
│   │   └── queryClient.ts              # TanStack Query v5 defaults (retry, staleTime)
│   ├── components/
│   │   ├── shell/                      # Single Enterprise Main Shell
│   │   │   ├── MainLayout.tsx          # Sidebar (6 nhánh BFD) + Topbar + Content Outlet
│   │   │   ├── SidebarNav.tsx          # Tự động lọc menu theo permissions của 7 vai trò
│   │   │   ├── Topbar.tsx              # Warehouse Context Switcher, Alert Bell Badge, Light/Dark Toggle, User Menu
│   │   │   └── ConnectionStatusBadge.tsx # Trạng thái kết nối WebSocket (Live / Reconnecting...)
│   │   ├── ui/                         # Base UI Primitives (DataTable, FilterBar, StatusBadge, StateStepper, ConfirmDialog, Modal, Drawer, EmptyState)
│   │   └── forms/                      # Form helpers: Layer 1 Zod error mapper, Vietnamese Date/Number Inputs
│   ├── hooks/
│   │   ├── useAuth.ts                  # Session, permissions.includes(), role checks
│   │   ├── useWarehouseWebSocket.ts    # WS /ws/warehouse/{id} + Exponential Backoff + TanStack Query resync
│   │   ├── useAlertsWebSocket.ts       # WS /ws/alerts realtime badge & toast
│   │   └── useTheme.ts                 # Light / Dark mode sync (DOM class + 3D Scene lighting)
│   ├── services/
│   │   ├── api/
│   │   │   ├── httpClient.ts           # Axios/Fetch interceptor gắn Bearer JWT + Auto Refresh Rotation + Parse Error Envelope
│   │   │   └── endpoints/              # Typed API modules tương ứng 18 phân hệ (khớp API_SPECIFICATION.md)
│   │   └── ws/
│   │       └── wsClient.ts             # Reconnecting WebSocket wrapper với sequence tracking
│   ├── stores/
│   │   ├── useAuthStore.ts             # Access token trong memory, user profile, role & permissions
│   │   ├── useAppContextStore.ts       # activeWarehouseId, theme ('light' | 'dark')
│   │   └── useDigitalTwinStore.ts      # Zustand cô lập: binMap, colorMode, selectedBinId, cameraTarget, pickRoutePath, layoutDraft
│   ├── types/
│   │   ├── api.ts                      # ApiResponse<T>, PaginatedResponse<T>, ApiError
│   │   ├── enums.ts                    # Canonical enums (7 RoleCodes, BatchStatus, OrderStatus, ZoneType...)
│   │   └── models.ts                   # TypeScript interfaces khớp 100% Pydantic v2 schemas
│   ├── utils/
│   │   ├── formatters.ts               # formatDateVN (dd/MM/yyyy), formatDateTimeVN, formatQty (#,##0.###), formatVND (#,##0 ₫)
│   │   └── validators.ts               # Reusable Zod schemas (positiveQty, expiryAfterMfg...)
│   └── features/                       # 18 Feature Modules (Vertical Slices)
│       ├── dashboard/                  # MOD-01: KPI Cards, Recharts Charts, Role-scoped widgets
│       ├── products/                   # MOD-02: Master-Detail Category Tree + Product CRUD
│       ├── batches/                    # MOD-03: Batch Ledger, Expiry Watchlist & Lifecycle Badges
│       ├── traceability/               # MOD-04: QR Scanner (html5-qrcode), QR Label Print, Genealogy Graph, 2-Step Recall Modal
│       ├── warehouses/                 # MOD-05: 4-Level Master-Detail (Warehouse -> Zone -> Rack -> Level -> Bin)
│       ├── inventory/                  # MOD-06: 4-Component Stock Table, Ledger Timeline, Cycle Count Adjustments
│       ├── inbound/                    # MOD-07: Operational Master-Detail Inbound, Receive Staging, Split Putaway
│       ├── outbound/                   # MOD-08: Operational Master-Detail Outbound, FEFO Allocate, Guided Pick & Short-Pick
│       ├── transfers/                  # MOD-09: Operational Stock Transfer 2-Phase & Variance View
│       ├── qc/                         # MOD-10: QC Queue, Checklist, Pass/Fail/Conditional Split & Override Dialog
│       ├── suppliers/                  # MOD-11: Master-Detail Supplier CRUD & QC Performance Tab
│       ├── sales-orders/               # MOD-12: Operational Sales Order Master-Detail & Fulfillment Link
│       ├── digital-twin/               # MOD-13: Three.js / React Three Fiber 3D Viewport
│       │   ├── DigitalTwinPage.tsx
│       │   ├── components/
│       │   │   ├── WarehouseCanvas.tsx # R3F <Canvas>, OrbitControls, Theme-aware Lights & Floor
│       │   │   ├── ZoneRackStructures.tsx # Vẽ vùng Zone, Dock nhập/xuất, khung Rack
│       │   │   ├── InstancedBinsMesh.tsx  # THREE.InstancedMesh cho 1.500+ Bins (fill height + instanceColor + raycasting)
│       │   │   ├── PickRouteOverlay.tsx   # 3D Line/Tube & arrows cho lộ trình Pick / Slotting preview
│       │   │   ├── BinInspectDrawer.tsx   # Drawer chi tiết khi click Bin trên 3D
│       │   │   ├── TwinToolbar.tsx        # Chuyển 4 chế độ màu, tìm kiếm Camera Focus, Filter Zone
│       │   │   └── LayoutEditorPanel.tsx  # Chế độ chỉnh sửa tọa độ 3D (WAREHOUSE_MANAGER / SUPER_ADMIN)
│       ├── optimization/               # MOD-14: Tabs cho 4 thuật toán, Preview 3D & Safe Apply -> MOD-09
│       ├── reports/                    # MOD-15: 6 Báo cáo Recharts + Xuất Excel (.xlsx) & PDF (UTF-8)
│       ├── alerts/                     # MOD-16: Alert Inbox, Severity Filter, Acknowledge & Resolve
│       ├── users-rbac/                 # MOD-17: User CRUD, 7-Role Matrix, Session Revocation
│       └── audit-settings/             # MOD-18: Audit Log Diff Viewer & Settings (Public vs Sensitive)
└── tests/                              # Vitest + React Testing Library (TC-FE-01..05)
    ├── setup.ts
    ├── formatters.test.ts              # Kiểm chứng dd/MM/yyyy, #,##0.###, #,##0 ₫
    ├── validation-zod.test.ts          # Kiểm chứng Layer 1 Validation
    ├── rbac-guards.test.tsx            # Kiểm chứng ẩn/chặn route theo 7 vai trò
    └── digital-twin-ws.test.ts         # Kiểm chứng Zustand sequence reconciliation & reconnect resync
```

---

## 4. Quy chuẩn Đặt tên & Mã nguồn Thống nhất (Naming & Coding Conventions — `Rubric 2.4`)

Nhằm giữ tính đồng nhất tuyệt đối giữa hai thành viên `TV1` và `TV2` trên toàn bộ codebase:

### 4.1 Quy chuẩn Backend (Python 3.11+ / FastAPI / SQLAlchemy 2.0)
- **Định dạng & Kiểm tĩnh:** Tuân thủ PEP 8, kiểm tra bắt buộc qua **`ruff check`** (line-length = 100) và **`mypy --strict`** trước mỗi commit/PR.
- **Đặt tên thành phần:**
  - *Tệp & Thư mục / Biến / Hàm / Tham số:* `snake_case` (VD: `inbound_service.py`, `lock_stocks_canonical()`).
  - *Lớp (Classes) / Protocols / Exceptions / Pydantic Schemas:* `PascalCase` (VD: `FefoAllocationStrategy`, `IUnitOfWork`, `InboundOrderCreateRequest`, `InsufficientStockException`).
  - *Hằng số & Enum Values:* `UPPER_SNAKE_CASE` (VD: `PENDING_QC`, `CONDITIONAL_PASS`, `MAKER_CHECKER_VIOLATION`).
  - *Alembic Migrations:* `YYYYMMDD_NN_<short_snake_description>.py` (VD: `20261203_01_init_36_tables.py`).
- **Quy tắc API & Xử lý lỗi:**
  - Mọi JSON field của API sử dụng `snake_case` đồng nhất với schema PostgreSQL và OpenAPI 3.1.
  - Mọi Router phải khai báo tường minh `dependencies=[Depends(require_permissions("..."))]` và `response_model=ApiResponse[...]`.
  - **Cấm tuyệt đối `except Exception: pass` (`empty catch`)**: mọi lỗi nghiệp vụ ném lớp con của `AppException`; lỗi hệ thống chưa dự kiến được log kèm `request_id` và trả `500 INTERNAL_SERVER_ERROR` qua Global Handler.
  - **Cấm N+1 Query (`NFR-PERF-02`):** Mọi hàm lấy danh sách có quan hệ cha–con bắt buộc dùng `.options(selectinload(...))` hoặc `.options(joinedload(...))`.

### 4.2 Quy chuẩn Frontend (React 18 / TypeScript 5 / Tailwind CSS)
- **Định dạng & Kiểm tĩnh:** Bật `"strict": true` trong `tsconfig.json`; vượt qua **`tsc --noEmit`** và **`eslint`** với `0 warnings` trên các quy tắc type-safety (cấm dùng `any` tùy tiện).
- **Đặt tên thành phần:**
  - *React Components & Page Files:* `PascalCase.tsx` (VD: `InstancedBinsMesh.tsx`, `InboundOrderDetailPage.tsx`).
  - *Hooks:* `use` + `PascalCase.ts` (VD: `useWarehouseWebSocket.ts`).
  - *Stores / Services / Utils:* `camelCase.ts` hoặc `use*Store.ts` (VD: `formatters.ts`, `useDigitalTwinStore.ts`).
  - *Biến, hàm, props TypeScript:* `camelCase`; *Interfaces & Types:* `PascalCase` (không dùng tiền tố `I` ở Frontend, VD: `InboundOrderDto`, `BinSceneNode`).
- **Quy tắc Định dạng & UI (`BR-23`, `NFR-USE-05`):**
  - Tuyệt đối không tự gọi `new Date().toLocaleDateString()` rải rác trong component; mọi hiển thị ngày, số lượng và tiền tệ bắt buộc gọi qua `src/utils/formatters.ts` (`dd/MM/yyyy`, `dd/MM/yyyy HH:mm` múi giờ `Asia/Ho_Chi_Minh`, `#,##0.###`, `#,##0 ₫`).
  - Mọi Form bắt buộc dùng `React Hook Form` + `Zod` (Layer 1) và ánh xạ lỗi `error.details` từ Backend (Layer 2).

### 4.3 Quy chuẩn Git Commit & Sở hữu Thư mục (`TV1` vs `TV2`)
- **Định dạng Commit (Conventional Commits):** `<type>(<scope>): <short description>`
  - Ví dụ: `feat(mod-08): implement FEFO allocation with canonical FOR UPDATE lock`, `test(mod-04): add integration test for 2-step batch recall CTE`, `fix(mod-13): dispose instanced mesh geometry on unmount`.
- **Phân định Ranh giới Chỉnh sửa File giữa 2 Thành viên (Chống Merge Conflict):**
  - `TV1` sở hữu các router/service/feature tương ứng `MOD-01, MOD-02, MOD-05, MOD-07, MOD-10, MOD-11, MOD-13, MOD-14, MOD-17, MOD-18`.
  - `TV2` sở hữu các router/service/feature tương ứng `MOD-03, MOD-04, MOD-06, MOD-08, MOD-09, MOD-12, MOD-15, MOD-16`.
  - Các tệp thuộc `Shared Core` (`app/core/`, `app/domain/ports/`, `app/domain/events.py`, `alembic/`, `src/components/shell/`, `src/app/router.tsx`) chỉ cập nhật thông qua Pull Request được cả `TV1` và `TV2` duyệt.
