# KIẾN TRÚC HỆ THỐNG (SYSTEM ARCHITECTURE)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc theo Lô tích hợp Bản sao số 3D  
**Phiên bản tài liệu:** 1.1 (Phase 2 Deliverable — Theo `SPEC.md` Rev 1.1)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  
**Tham chiếu đối soát:** `ORIGINAL_REQUEST.md`, `HuongdanXDHTTTQLv1_1 (1).pdf`, `Checklist_BTL_HTTTQL_v2026.pdf` (Tiêu chí 4.1–4.6)

---

## 1. Kiến trúc Tổng thể & Triển khai Hệ thống (High-Level Architecture)

### 1.1 Định hướng Kiến trúc: Modular Monolith theo Clean Architecture
Hệ thống được thiết kế theo mô hình **Modular Monolith** áp dụng **4-Layer Clean Architecture** kết hợp **Event-Driven Domain Sync** trên nền tảng công nghệ hiện đại theo đúng `ORIGINAL_REQUEST.md`:

- **Frontend (SPA Desktop-First Enterprise SaaS):** React 18+, TypeScript 5+ (`strict: true`), Vite 5+, Tailwind CSS 3+ (Light/Dark Mode `class` strategy), React Router v6+, TanStack Query v5+ (server-state & cache invalidation), Zustand (isolated 3D & UI viewport state), Recharts (biểu đồ phân tích), Three.js / `@react-three/fiber` / `@react-three/drei` (`THREE.InstancedMesh` render ≥ 1.500 Bins ở ≥ 50–60 FPS), `qrcode.react` & `html5-qrcode`.
- **Backend (Async REST + WebSocket Engine):** Python 3.11+, FastAPI, Pydantic v2 (Layer 2 Input Validation), SQLAlchemy 2.0+ (`asyncpg` + Unit of Work), Alembic (Schema Migrations), PyJWT + `pwdlib[argon2]` / `passlib[bcrypt]` (Zero-Trust RBAC), `openpyxl` (Excel) + `reportlab` nhúng sẵn font `DejaVuSans.ttf` / `NotoSans-Regular.ttf` (PDF tiếng Việt UTF-8), `qrcode` (QR payload + SVG/PNG).
- **Cơ sở dữ liệu (Database):** PostgreSQL 15+ với **36 bảng chuẩn hóa 3NF** (kèm 4 cột phi chuẩn hóa có kiểm soát hiệu năng), khóa bi quan `SELECT ... FOR UPDATE`, ràng buộc `CHECK`/`UNIQUE`/`FK`, chỉ mục B-Tree/Partial/GIN, và PostgreSQL Triggers cưỡng chế bất biến (*append-only*) trên `batch_events` & `audit_logs`.
- **Hạ tầng Triển khai (Clean-Room Packaging):** Docker & Docker Compose (`postgres`, `backend`, `frontend`/Nginx) kèm healthcheck và CLI `alembic upgrade head` + `seed_data` khởi chạy hoàn chỉnh trên máy sạch trong `≤ 3 phút` (`Rubric 1.4`).

### 1.2 Sơ đồ Thành phần & Triển khai Hệ thống (System Component & Deployment Diagram)

```mermaid
flowchart TB
    subgraph Client["Trình duyệt Desktop / Tablet (Browser Client)"]
        UI["React 18 + TypeScript + Tailwind CSS<br/>Main Enterprise Shell (Light/Dark)"]
        TQ["TanStack Query v5<br/>Server Cache & Re-sync"]
        ZS["Zustand Store<br/>3D Camera / Selection / Overlay"]
        R3F["Three.js / React Three Fiber<br/>InstancedMesh 3D Digital Twin"]
        RC["Recharts & QR Scanner<br/>html5-qrcode / qrcode.react"]
        UI --> TQ
        UI --> ZS
        ZS --> R3F
        TQ --> UI
        UI --> RC
    end

    subgraph Infra["Docker Compose Network (wms_network)"]
        subgraph FE_Cont["Container: frontend (Nginx / Vite Build)"]
            NGX["Nginx Reverse Proxy & Static SPA<br/>/ -> Static Assets | /api/* & /ws/* -> Backend"]
        end

        subgraph BE_Cont["Container: backend (FastAPI + Uvicorn Async)"]
            API["API & Presentation Layer<br/>/api/v1/* REST Routers + /ws/* WebSocket<br/>JWT Auth & RBAC Guard"]
            APP["Application / Service Layer<br/>18 Module Services + Unit of Work + Domain Event Bus"]
            DOM["Domain Layer (Pure Python / Headless Testable)<br/>Entities, Policies, State Guards, 4 MOD-14 Solvers"]
            INF["Infrastructure Layer<br/>SQLAlchemy 2.0 Repos, WS ConnectionManager,<br/>QR Generator, Excel/PDF UTF-8 Exporters"]
            API --> APP
            APP --> DOM
            API -.->|Wires DI Container| INF
            INF -.->|Implements Ports/ABCs| DOM
            INF -.->|Implements UoW/Repos & EventBus| APP
        end

        subgraph DB_Cont["Container: postgres (PostgreSQL 15+)"]
            PG[("PostgreSQL 15+<br/>36 Tables, ACID + FOR UPDATE,<br/>Append-Only Triggers, B-Tree/GIN Indexes")]
        end
    end

    Client -->|"HTTPS / REST JSON (/api/v1/*)"| NGX
    Client <-->|"WSS / WebSocket (/ws/warehouse/{id}, /ws/alerts, /ws/optimization/{id})"| NGX
    NGX -->|"Proxy HTTP & WS Upgrade"| API
    INF -->|"asyncpg Pool (Parameterized SQL)"| PG
    APP -.->|"Publishes via IDomainEventBus (Post-Commit)"| DOM
```

### 1.3 Lý giải Các Quyết định Kiến trúc Cốt lõi (Architecture Decision Records)
1. **Tại sao chọn Modular Monolith thay vì Microservices?**
   - Hệ thống kho đòi hỏi **tính nhất quán ACID liên bảng chặt chẽ** (`BR-02`): một lệnh Putaway, Allocation hay Recall phải khóa `inventory_stocks`, cập nhật `warehouse_bins`, chèn `batch_events` và `audit_logs` trong cùng một transaction. Modular Monolith tránh được độ phức tạp của Saga/2PC phân tán, đảm bảo bootstrap Clean-Room `≤ 3 phút`, đồng thời vẫn tách ranh giới module qua `Ports/ABCs` và `Domain Events` để tránh coupling.
2. **Tại sao tách Zustand (UI/3D State) khỏi TanStack Query (Server State)?**
   - Cảnh 3D (`MOD-13`) có tương tác chuột/camera 60 lần/giây (*Raycasting, hover, camera lerp*). Nếu đưa trạng thái camera/selection vào Context/React state chung sẽ kích hoạt re-render toàn bộ bảng dữ liệu. Zustand cô lập hoàn toàn trạng thái 3D, trong khi TanStack Query quản lý cache DTO và tự động refetch khi có tín hiệu WebSocket hoặc khi reconnect.
3. **Tại sao phát WebSocket theo mô hình Post-Commit Domain Events?**
   - Theo `BR-16` và `RSK-02`, WebSocket Manager chỉ phát sự kiện `BIN_STOCK_UPDATED` / `BATCH_RECALLED_HIGHLIGHT` **sau khi `await uow.commit()` thành công**. Nếu giao dịch bị rollback, hàng đợi sự kiện trong Unit of Work bị hủy sạch, bảo đảm 3D Digital Twin không bao giờ hiển thị dữ liệu ảo (*phantom state*).

---

## 2. Kiến trúc 4 Tầng Clean/Modular & Sơ đồ Gói 0 Phụ thuộc Vòng

### 2.1 Quy tắc Phân tầng (4-Layer Clean Architecture)

| Tầng (Layer) | Trách nhiệm chính | Quy tắc Phụ thuộc (Dependency Rule) | Khả năng Kiểm thử (Testability) |
| :--- | :--- | :--- | :--- |
| **1. API / Presentation** (`app/api/`) | FastAPI REST Routers (`/api/v1/*`), WebSocket Handlers (`/ws/*`), Pydantic v2 Request/Response Schemas, JWT & `require_permissions(...)` Guards, Global `AppException` Handler. | Chỉ gọi vào **Application Layer** (Services/Use Cases) và DTO. Không chứa SQL hay logic nghiệp vụ. | Kiểm thử Integration qua `httpx.AsyncClient` / `TestClient` + Mock hoặc PostgreSQL thật. |
| **2. Application / Service** (`app/application/`) | Điều phối Use Case (`UC-01`..`UC-24`), kiểm tra Maker–Checker (`BR-15`), quản lý `IUnitOfWork` (ACID transaction + `SELECT ... FOR UPDATE`), phát `DomainEvents` sau commit, định nghĩa `Ports` (`Protocol`/`ABC`). | Phụ thuộc vào **Domain Layer** và các **Interface/Port** trừu tượng. Không phụ thuộc trực tiếp vào SQLAlchemy ORM hay FastAPI. | Kiểm thử Unit Test tốc độ cao với `FakeUnitOfWork` / Mock Repositories (*headless*). |
| **3. Domain Layer** (`app/domain/`) | Rich Entities (`Batch`, `InventoryStock`, `OutboundOrder`, `WarehouseBin`...), Value Objects (`Quantity`, `Coordinates3D`), Domain Policies (`BR-01`..`BR-14`), State Machines (`BR-13`), 4 Thuật toán tối ưu `MOD-14` (`solvers/`), Cây ngoại lệ `AppException`. | **Thuần Python 100% (Zero Framework Dependency)**. Không import `fastapi`, `sqlalchemy`, `pydantic`, hay `os/db`. | Kiểm thử Unit Test thuần túy (*headless testable* `Rubric 4.3`, `NFR-TEST-01`) không cần DB. |
| **4. Infrastructure Layer** (`app/infrastructure/`) | SQLAlchemy 2.0 ORM Models (36 bảng), Concrete Repositories, `SqlAlchemyUnitOfWork`, PostgreSQL CTE Traceability Adapter, `WebSocketConnectionManager`, `ExcelReportExporter` (`openpyxl`), `PdfReportExporter` (`reportlab`), `QrCodeService`, `Argon2Hasher`. | Cài đặt (*Implements*) các Ports/Interfaces được khai báo ở Domain & Application (**Dependency Inversion Principle – DIP**). | Kiểm thử Integration trên PostgreSQL container thật (`NFR-TEST-02`). |

### 2.2 Phân tầng Topo 5 Cấp (`Tier 0`..`Tier 4`) & Quy tắc Chống Phụ thuộc Vòng (0 Circular Dependencies)
Để thỏa mãn tuyệt đối `Rubric 4.3` (*Package Diagram ≥ 3 tầng, 0 phụ thuộc vòng*), **18 phân hệ (`MOD-01`..`MOD-18`)** được tổ chức vào **5 tầng topo** kết hợp **4 tầng Clean Architecture**:

- **Quy tắc 1 (Downward Dependency):** Module ở Tier cao hơn chỉ được gọi xuống Service/Port của Tier thấp hơn (`Tier 4 → Tier 3 → Tier 2 → Tier 1 → Tier 0`).
- **Quy tắc 2 (Anti-Circular Port cho `MOD-04` Traceability):** `MOD-04` nằm ở Tier 2 nhưng cần truy vết dữ liệu của các bảng Tier 3 (`inbound_orders`, `quality_inspections`, `stock_transfers`, `outbound_orders`, `sales_orders`). Thay vì import Service của `MOD-07/08/09/10/12`, `MOD-04` định nghĩa cổng trừu tượng **`ITraceabilityQueryPort`** (tại Tier 2/Domain), còn lớp **`SqlTraceabilityQueryAdapter`** tại tầng `Infrastructure` thực hiện truy vấn CTE liên bảng trực tiếp.
- **Quy tắc 3 (DIP Strategy Port cho `MOD-14` Optimization):** `MOD-08` (Tier 3) cần thuật toán phân bổ `FEFO`/`FIFO` của `MOD-14` (Tier 4). Để không tạo vòng lặp `Tier 3 → Tier 4`, Interface **`IAllocationStrategy`** và **`IRouteOptimizer`** đặt tại `app/domain/ports/`, được `MOD-14` cài đặt (`FefoAllocationStrategy`, `FifoAllocationStrategy`) và tiêm vào `MOD-08` qua FastAPI Dependency Injection container.
- **Quy tắc 4 (Observer/Domain Event Bus cho Giao tiếp Ngang & Lên trên):** Mọi phản hồi sang `MOD-13` (3D Twin WebSocket), `MOD-16` (Alerts) và `MOD-18` (Audit Log) từ Tier 1–3 đều đi qua **`IDomainEventBus`**, không import trực tiếp module đích.

### 2.3 Sơ đồ Gói Kiến trúc (Package Diagram — 4 Clean Layers × 5 Topological Tiers)

```mermaid
flowchart BT
    subgraph INF["4. Infrastructure Layer (Adapters & Drivers)"]
        INF_DB["infrastructure.db.repositories<br/>(SQLAlchemy 2.0 Repos + UoW + CTE Adapter)"]
        INF_WS["infrastructure.websocket<br/>(ConnectionManager + Outbox Dispatcher)"]
        INF_EXP["infrastructure.exporters & qr<br/>(openpyxl, reportlab UTF-8, qrcode)"]
        INF_SEC["infrastructure.security<br/>(PyJWT, Argon2id, RateLimiter)"]
    end

    subgraph DOM["3. Domain Layer (Pure Python — 0 Framework Imports)"]
        DOM_EXC["domain.exceptions<br/>(AppException Hierarchy)"]
        DOM_PORT["domain.ports<br/>(IUnitOfWork, IAllocationStrategy,<br/>ITraceabilityQueryPort, IReportExporter, IDomainEventBus)"]
        DOM_ENT["domain.entities & states<br/>(Rich Entities, State Guards, Policies BR-01..BR-15)"]
        DOM_SOL["domain.solvers (MOD-14 Core)<br/>(Slotting, FefoRouting, Rebalance, AnomalyRisk)"]
    end

    subgraph APP["2. Application / Service Layer (5 Topological Tiers)"]
        T0["Tier 0: MOD-17 (Auth/RBAC), MOD-18 (Audit/Settings)"]
        T1["Tier 1: MOD-02 (Product), MOD-05 (Warehouse 3D), MOD-11 (Supplier)"]
        T2["Tier 2: MOD-03 (Batch), MOD-06 (Inventory Ledger), MOD-04 (Traceability)"]
        T3["Tier 3: MOD-07 (Inbound), MOD-10 (QC), MOD-12 (Sales), MOD-08 (Outbound), MOD-09 (Transfer)"]
        T4["Tier 4: MOD-13 (3D Twin), MOD-14 (Optimization), MOD-15 (Reports), MOD-16 (Alerts), MOD-01 (Dashboard)"]

        T1 --> T0
        T2 --> T1
        T3 --> T2
        T4 --> T3
        T4 --> T2
    end

    subgraph API["1. API / Presentation Layer"]
        REST["api.v1.routers & schemas<br/>(18 Module Routers, Pydantic v2, RBAC Depends)"]
        WS["api.ws.handlers<br/>(/ws/warehouse, /ws/alerts, /ws/optimization)"]
    end

    API --> APP
    APP --> DOM
    INF -.->|Realizes / Implements DIP| DOM
    INF -.->|Injected via DI Container| API
```

---

## 3. Sơ đồ Lớp UML Thống nhất (Unified UML Class Diagram)

Sơ đồ dưới đây mô tả **29 lớp & giao diện cốt lõi** trên toàn hệ thống, thể hiện tường minh **đầy đủ 6 loại quan hệ chuẩn UML** theo `Rubric 4.1`:
1. **Association (`──` / `-->`)** — Liên kết nghiệp vụ giữa các thực thể (`Product` ↔ `ProductCategory`, `OutboundOrder` ↔ `SalesOrder`).
2. **Aggregation (`o--`)** — Quan hệ tổng thể–bộ phận lỏng lẻo (`WarehouseZone` tập hợp `WarehouseRack`, `OptimizationRun` tập hợp `OptimizationRecommendation`).
3. **Composition (`*--`)** — Quan hệ sở hữu vòng đời chặt chẽ (`Warehouse` sở hữu `WarehouseZone`, `InboundOrder` sở hữu `InboundOrderItem`, `OutboundOrder` sở hữu `OutboundOrderItem` và `PickTask`, `StockTransfer` sở hữu `StockTransferItem`).
4. **Generalization (`<|--`)** — Kế thừa lớp cha–con (`AbstractDomainEvent`, `BaseAllocationStrategy`, `AppException`, `BaseOrderState`).
5. **Realization (`<|..`)** — Cài đặt giao diện/hợp đồng (`IAllocationStrategy`, `IReportExporter`, `IUnitOfWork`, `ITraceabilityQueryPort`).
6. **Dependency (`<..`)** — Phụ thuộc sử dụng tạm thời/tiêm tham số (`OutboundService` dùng `IAllocationStrategy` & `IUnitOfWork`, `InboundService` dùng `StorageCompatibilityPolicy`).

```mermaid
classDiagram
    %% ===== 1. DOMAIN ENTITIES (COMPOSITION, AGGREGATION, ASSOCIATION) =====
    class Warehouse {
        +UUID id
        +String code
        +Decimal floorWidthM
        +Decimal floorDepthM
        +Point2D outboundDock
        +validateCoordinates(x, y, z) bool
    }
    class WarehouseZone {
        +UUID id
        +String code
        +ZoneType zoneType
        +Decimal tempMinC
        +Decimal tempMaxC
    }
    class WarehouseRack {
        +UUID id
        +String code
        +Decimal maxLoadKg
        +Decimal currentLoadKg()
    }
    class WarehouseBin {
        +UUID id
        +String code
        +BinType binType
        +BinStatus status
        +Decimal maxWeightKg
        +Decimal maxVolumeM3
        +Boolean allowMixedBatches
        +canAcceptStock(weight, vol, batchId) bool
        +recalculateFullStatus(currentWeight, currentVol) void
    }
    class ProductCategory {
        +UUID id
        +String code
        +Boolean requiresQc
        +Boolean requiresExpiry
        +ZoneType storageRequirement
    }
    class Product {
        +UUID id
        +String sku
        +Decimal unitWeightKg
        +Decimal unitVolumeM3
        +ZoneType storageType
        +TrackingStrategy trackingStrategy
    }
    class Batch {
        +UUID id
        +String batchCode
        +String qrToken
        +Date expiryDate
        +QcStatus qcStatus
        +BatchStatus status
        +applyQcOutcome(result, passedQty, failedQty) void
        +markExpired(today) bool
        +markRecalled() void
    }
    class InventoryStock {
        +UUID id
        +UUID binId
        +UUID batchId
        +Decimal qtyOnHand
        +Decimal qtyReserved
        +Decimal qtyQuarantined
        +qtyAvailable() Decimal
        +reserve(qty) void
        +releaseReservation(qty) void
        +moveToQuarantine(qty) void
        +deductPicked(qty) void
    }
    class InboundOrder {
        +UUID id
        +String orderCode
        +InboundStatus status
        +confirm(actorId, enforceMakerChecker) void
        +markCompleted() void
    }
    class InboundOrderItem {
        +UUID id
        +UUID productId
        +Decimal expectedQty
        +Decimal receivedQty
        +Decimal acceptedQty
    }
    class OutboundOrder {
        +UUID id
        +String orderCode
        +TrackingStrategy pickingStrategy
        +OutboundStatus status
        +approve(actorId, enforceMakerChecker) void
        +transitionTo(nextStatus, guard) void
    }
    class OutboundOrderItem {
        +UUID id
        +UUID productId
        +Decimal requestedQty
        +Decimal allocatedQty
        +Decimal pickedQty
    }
    class PickTask {
        +UUID id
        +String taskCode
        +Int sequenceOrder
        +Decimal qtyToPick
        +Decimal qtyPicked
        +PickTaskStatus status
        +complete(qtyPicked) void
        +shortPick(qtyPicked) Decimal
    }
    class SalesOrder {
        +UUID id
        +String orderCode
        +SalesOrderStatus status
        +syncShippedQuantities(items) void
    }

    %% ===== 2. INTERFACES / PORTS (REALIZATION & DIP) =====
    class IUnitOfWork {
        <<interface>>
        +begin()* void
        +commit()* void
        +rollback()* void
        +collectEvents()* List~AbstractDomainEvent~
    }
    class IAllocationStrategy {
        <<interface>>
        +strategyName()* String
        +allocate(requestedQty, candidates)* AllocationPlan
    }
    class ITraceabilityQueryPort {
        <<interface>>
        +getGenealogyGraph(batchId)* GenealogyGraphDTO
        +computeRecallImpacts(batchId)* List~RecallImpactDTO~
    }
    class IReportExporter {
        <<interface>>
        +contentType()* String
        +export(reportData)* bytes
    }

    %% ===== 3. GENERALIZATION HIERARCHIES (LSP & STATE & EXCEPTIONS) =====
    class BaseAllocationStrategy {
        <<abstract>>
        #filterEligibleCandidates(candidates, today) List
        +allocate(requestedQty, candidates) AllocationPlan
        #sortKey(candidate)* Tuple
    }
    class FefoAllocationStrategy {
        +strategyName() String
        #sortKey(candidate) Tuple
    }
    class FifoAllocationStrategy {
        +strategyName() String
        #sortKey(candidate) Tuple
    }

    class AbstractDomainEvent {
        <<abstract>>
        +UUID eventId
        +DateTime occurredAt
        +UUID warehouseId
        +eventType()* String
        +toPayload()* Dict
    }
    class StockMutatedEvent {
        +UUID binId
        +UUID batchId
        +Decimal qtyAvailable
        +eventType() String
        +toPayload() Dict
    }
    class BatchRecalledEvent {
        +UUID recallId
        +UUID batchId
        +List~UUID~ affectedBinIds
        +eventType() String
        +toPayload() Dict
    }

    class ExcelReportExporter {
        +contentType() String
        +export(reportData) bytes
    }
    class PdfReportExporter {
        -String fontPath
        +contentType() String
        +export(reportData) bytes
    }

    class AppException {
        <<abstract>>
        +String errorCode
        +Int httpStatus
        +String message
    }
    class InsufficientStockException {
        +Decimal requested
        +Decimal available
    }

    %% ===== 4. APPLICATION SERVICES & POLICIES & INFRASTRUCTURE =====
    class OutboundService {
        -IUnitOfWork uow
        -IAllocationStrategy strategy
        +allocateOrder(orderId, actorId) OutboundOrderDTO
        +dispatchOrder(orderId, actorId) void
    }
    class StorageCompatibilityPolicy {
        +ensureCompatible(product, zone) void
        +ensureCapacity(bin, level, rack, weight, vol) void
    }
    class SqlAlchemyUnitOfWork {
        -AsyncSession session
        +commit() void
        +rollback() void
    }
    class SqlTraceabilityQueryAdapter {
        -AsyncSession session
        +getGenealogyGraph(batchId) GenealogyGraphDTO
        +computeRecallImpacts(batchId) List~RecallImpactDTO~
    }

    %% ===== ALL 6 NAMED UML RELATIONSHIPS EXPLICITLY LABELED =====
    %% 1. Composition (*--)
    Warehouse "1" *-- "1..*" WarehouseZone : Composition
    InboundOrder "1" *-- "1..*" InboundOrderItem : Composition
    OutboundOrder "1" *-- "1..*" OutboundOrderItem : Composition
    OutboundOrder "1" *-- "0..*" PickTask : Composition

    %% 2. Aggregation (o--)
    WarehouseZone "1" o-- "0..*" WarehouseRack : Aggregation
    WarehouseRack "1" o-- "0..*" WarehouseBin : Aggregation

    %% 3. Association (-->)
    Product "0..*" --> "1" ProductCategory : Association
    Batch "0..*" --> "1" Product : Association
    InventoryStock "0..*" --> "1" WarehouseBin : Association
    InventoryStock "0..*" --> "1" Batch : Association
    OutboundOrder "0..*" --> "0..1" SalesOrder : Association

    %% 4. Realization (<|..)
    IAllocationStrategy <|.. BaseAllocationStrategy : Realization
    IReportExporter <|.. ExcelReportExporter : Realization
    IReportExporter <|.. PdfReportExporter : Realization
    IUnitOfWork <|.. SqlAlchemyUnitOfWork : Realization
    ITraceabilityQueryPort <|.. SqlTraceabilityQueryAdapter : Realization

    %% 5. Generalization (<|--)
    BaseAllocationStrategy <|-- FefoAllocationStrategy : Generalization
    BaseAllocationStrategy <|-- FifoAllocationStrategy : Generalization
    AbstractDomainEvent <|-- StockMutatedEvent : Generalization
    AbstractDomainEvent <|-- BatchRecalledEvent : Generalization
    AppException <|-- InsufficientStockException : Generalization

    %% 6. Dependency (..>)
    OutboundService ..> IUnitOfWork : Dependency
    OutboundService ..> IAllocationStrategy : Dependency
    OutboundService ..> StorageCompatibilityPolicy : Dependency
    InventoryStock ..> InsufficientStockException : Dependency
```

---

## 4. Nguyên lý OOP, SOLID, Cây Kế thừa LSP & 5 GoF Design Patterns

### 4.1 Đóng gói (Encapsulation) & Chống Anemic Domain Model (`Rubric 3.3`, `4.4`)
Thay vì để Service thao tác trực tiếp vào các cột số học của Entity (`stock.qty_reserved += qty`), mọi thực thể miền cốt lõi đều đóng gói bất biến bên trong phương thức:
- **`InventoryStock`:** Thuộc tính `qty_available` là phương thức tính dẫn xuất `qty_on_hand - qty_reserved - qty_quarantined`, không cho gán trực tiếp. Các phương thức `reserve(qty)`, `release_reservation(qty)`, `move_to_quarantine(qty)`, `deduct_picked(qty)` tự kiểm tra bất biến `BR-01` và ném `InsufficientStockException` nếu vi phạm.
- **`WarehouseBin`:** Phương thức `can_accept_stock(added_weight, added_volume, batch_id, existing_batches)` đóng gói kiểm tra `BR-05` (tải trọng/thể tích), `BR-07` (`allow_mixed_batches`) và tự động chuyển trạng thái `ACTIVE ↔ FULL`.
- **`Batch`:** Đóng gói máy trạng thái QC (`apply_qc_outcome`), tự động khóa hết hạn (`mark_expired`), và thu hồi (`mark_recalled`).

### 4.2 Ba Cây Kế thừa Liên Phân hệ Thỏa Nguyên lý Thay thế Liskov (LSP — `Rubric 4.5`)

#### Cây LSP 1: Chiến lược Cấp phát Tồn kho (`MOD-14` → `MOD-08`)
- **Cấu trúc:** `IAllocationStrategy` (Interface) ← `BaseAllocationStrategy` (Abstract Template) ← `FefoAllocationStrategy` & `FifoAllocationStrategy` (Concrete Subclasses).
- **Hợp đồng LSP (Contract):**
  - *Precondition không bị siết chặt:* Mọi lớp con đều nhận cùng danh sách `StockCandidate` và `requested_qty > 0`.
  - *Postcondition không bị nới lỏng:* `BaseAllocationStrategy.allocate()` thực thi bước lọc chung `_filter_eligible_candidates()` (bắt buộc `batch.status == 'RELEASED'`, `(expiry_date IS NULL OR expiry_date > today)`, `qty_available > 0` theo `BR-09`) trước khi gọi phương thức trừu tượng `_sort_key(candidate)` của lớp con.
  - *Đảm bảo thay thế đa hình:* `OutboundService` (`MOD-08`) chỉ làm việc với tham chiếu `IAllocationStrategy`. Dù tiêm `FefoAllocationStrategy` hay `FifoAllocationStrategy`, kết quả luôn bảo toàn `sum(allocated) <= requested_qty`, không bao giờ cấp phát hàng cách ly/hết hạn, và không ném ngoại lệ ngoài hợp đồng `InsufficientStockException`.

#### Cây LSP 2: Hệ thống Sự kiện Miền Liên Phân hệ (`MOD-03/04/06/08/10` → `MOD-13/16/18`)
- **Cấu trúc:** `AbstractDomainEvent` (Abstract Base) ← `StockMutatedEvent`, `BinStatusChangedEvent`, `BatchRecalledEvent`, `QcCompletedEvent`, `PickRouteActivatedEvent`.
- **Hợp đồng LSP:** Mọi lớp con đều cài đặt `event_type() -> str`, `warehouse_id: UUID | None`, và `to_payload() -> dict[str, Any]` trả về dữ liệu JSON-serializable chuẩn theo envelope WebSocket/Audit. `PostCommitEventDispatcher` duyệt danh sách `list[AbstractDomainEvent]` và xử lý đa hình mà không cần kiểm tra `isinstance(...)` rẽ nhánh.

#### Cây LSP 3: Bộ Xuất Báo cáo Đa Định dạng (`MOD-15`) & Cây Ngoại lệ (`AppException`)
- **Cấu trúc Báo cáo:** `IReportExporter` ← `ExcelReportExporter` (`.xlsx` qua `openpyxl` có chống Formula Injection) & `PdfReportExporter` (`.pdf` qua `reportlab` nhúng `DejaVuSans.ttf`). `ReportingFacade` gọi `exporter.export(report_data)` đa hình hoàn toàn.
- **Cấu trúc Ngoại lệ:** `AppException` ← `DomainValidationError` (422), `PermissionDeniedError` (403), `MakerCheckerViolationError` (403), `ResourceNotFoundError` (404), `ConflictStateError` (409), `InsufficientStockException` (409), `BinCapacityExceededException` (409). Global Exception Handler bắt duy nhất `AppException` để chuyển đổi sang JSON Error Envelope chuẩn.

### 4.3 Tổng hợp Áp dụng 5 Nguyên lý SOLID (`Rubric 4.5`)

| Nguyên lý SOLID | Cách hiện thực cụ thể trong mã nguồn |
| :--- | :--- |
| **S — Single Responsibility Principle** | Tách rạch ròi: Router chỉ parse HTTP/RBAC; `OutboundService` điều phối giao dịch; `StorageCompatibilityPolicy` chỉ kiểm tra `BR-05/06/07`; `FefoAllocationStrategy` chỉ tính thứ tự cấp phát; `PdfReportExporter` chỉ render PDF. |
| **O — Open/Closed Principle** | Bổ sung thuật toán tối ưu mới (`MOD-14`) hoặc định dạng xuất mới (`CSVReportExporter` ở `MOD-15`) chỉ cần thêm lớp con mới đăng ký vào Factory mà **không sửa** `OutboundService` hay `ReportingFacade`. |
| **L — Liskov Substitution Principle** | Bảo đảm qua 3 cây kế thừa liên phân hệ nêu tại Mục 4.2 (`BaseAllocationStrategy`, `AbstractDomainEvent`, `IReportExporter` / `AppException`). |
| **I — Interface Segregation Principle** | Không tạo "God Repository". Tách `IInventoryReadPort` (cho `MOD-01`, `MOD-13`, `MOD-15` chỉ đọc) khỏi `IInventoryWritePort` (cho `MOD-07`, `MOD-08`, `MOD-09` khóa ghi); tách `ITraceabilityQueryPort` cho `MOD-04`. |
| **D — Dependency Inversion Principle** | Tầng Application/Domain phụ thuộc vào `Protocol`/`ABC` (`IUnitOfWork`, `IAllocationStrategy`, `ITraceabilityQueryPort`, `IDomainEventBus`). Lớp Infrastructure cài đặt các cổng này và được tiêm vào qua FastAPI `Depends(...)`. |

### 4.4 Năm Mẫu Thiết kế GoF (5 GoF Design Patterns — `Rubric 4.6`)

| STT | Tên Mẫu GoF | Phân hệ áp dụng | Lớp / Thành phần cụ thể | Bài toán Nghiệp vụ Giải quyết |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Strategy Pattern** | `MOD-08`, `MOD-14` | `IAllocationStrategy` → `FefoAllocationStrategy`, `FifoAllocationStrategy`; `IOptimizationSolver` → 4 solvers (`SlottingSolver`, `FefoRoutingSolver`, `SpaceRebalanceSolver`, `AnomalyRiskSolver`). | Hoán đổi linh hoạt thuật toán xuất kho (`FEFO` vs `FIFO`) và các bộ giải tối ưu hóa tất định mà không sửa logic dịch vụ gọi. |
| **2** | **State Pattern** | `MOD-03`, `MOD-07`, `MOD-08`, `MOD-09`, `MOD-10`, `MOD-12` | `InboundOrderStateMachine`, `OutboundOrderStateMachine`, `StockTransferStateMachine`, `BatchLifecycleGuard`, `PickTaskStateGuard`. | Cưỡng chế chuyển trạng thái hợp lệ có hướng (`BR-13`), ví dụ cấm `cancel()` phiếu nhập sau khi đã `RECEIVING`, hoặc tự động hoàn trả `qty_reserved` khi hủy đơn `ALLOCATED`. |
| **3** | **Observer / Domain Event Pattern** | `MOD-04, 06, 07, 08, 09, 10` → `MOD-13, 16, 18` | `IDomainEventBus`, `PostCommitEventDispatcher`, `WebSocketTwinSubscriber`, `AlertGeneratorSubscriber`, `AuditTrailSubscriber`. | Tách rời giao dịch lõi khỏi hiệu ứng phụ: sau khi DB `COMMIT`, tự động đẩy delta 3D lên WebSocket (`MOD-13`), phát cảnh báo (`MOD-16`) và ghi log liên quan (`MOD-18`). |
| **4** | **Facade Pattern** | `MOD-01`, `MOD-04`, `MOD-15` | `DashboardOverviewFacade` (`MOD-01`), `ReportingQueryFacade` (`MOD-15`), `BatchTraceabilityFacade` (`MOD-04`). | Che giấu sự phức tạp khi tổng hợp dữ liệu chỉ đọc từ 6–10 bảng gốc (`BR-22`), bảo đảm Controller/Router chỉ gọi 1 phương thức duy nhất và trả về KPI/Báo cáo đồng nhất. |
| **5** | **Factory Method Pattern** | `MOD-03`, `MOD-14`, `MOD-15` | `ReportExporterFactory.create(format: 'xlsx' \| 'pdf')`, `OptimizationSolverFactory.create(algorithm_type)`, `BatchEventFactory.build(...)`. | Khởi tạo đúng đối tượng Exporter (Excel/PDF), Solver (4 thuật toán) hoặc bản ghi `BatchEvent` chuẩn hóa từ tham số cấu hình/request mà không rải rác `if/else` ở tầng API. |

---

## 5. Phân công Phát triển Theo Chiều Dọc 2 Thành viên (`TV1` vs `TV2` + `Shared Domain`)

Nhằm đáp ứng `Rubric 1.1, 4.3, 4.5, 4.6` (*Nhóm 02 người, phát triển song song độc lập, không xung đột file, giao tiếp qua DIP Interfaces & Domain Events*), toàn bộ 18 phân hệ được chia dọc (*Vertical Slice: Frontend Feature + API Router + Application Service + Repository*) như sau:

### 5.1 Bảng Phân chia Trách nhiệm 18 Phân hệ (`TV1` vs `TV2` vs `Shared`)

| Nhóm sở hữu | Phạm vi Phân hệ (`MOD-*`) & Thành phần | Nhánh BFD chính | Trách nhiệm chi tiết (Backend + Frontend + Tests) |
| :--- | :--- | :--- | :--- |
| **`Shared Core` (Đồng sở hữu / Khóa hợp đồng trước Phase 4)** | • `app/core/` (Config, Security JWT/RBAC, `AppException`)<br>• `app/domain/ports/` (`IUnitOfWork`, `IAllocationStrategy`, `ITraceabilityQueryPort`, `IDomainEventBus`)<br>• `app/domain/events/` (`AbstractDomainEvent` subclasses)<br>• `src/components/shell/` (Main Shell, Theme, AuthContext) | Nền tảng chung | Khởi tạo khung Docker, Alembic 36 bảng, `seed_data.py`, hợp đồng DTO/Interfaces chung giữa `TV1` và `TV2`. |
| **`TV1` (Thành viên 1 — Nền tảng, Danh mục, Kho 3D, Nhập kho, QC, Tối ưu & Dashboard)** | • `MOD-17` User & RBAC<br>• `MOD-18` Audit Log & Settings<br>• `MOD-02` Products & Categories<br>• `MOD-11` Suppliers<br>• `MOD-05` Warehouse & 3D Topology<br>• `MOD-07` Inbound Management<br>• `MOD-10` Quality Control (QC)<br>• `MOD-13` 3D Digital Twin (Three.js/R3F + Layout Editor)<br>• `MOD-14` Intelligent Optimization (4 Solvers)<br>• `MOD-01` Dashboard & Executive Overview | `F1.1`, `F1.2`, `F1.4` *(Nhập/QC)*, `F1.5`, `F1.6` *(Dashboard)* | • Xây dựng Auth/RBAC, Master Data 4 cấp kho 3D.<br>• Luồng Inbound → QC (`PASS/FAIL/CONDITIONAL_PASS`/Override) → Putaway.<br>• Bộ render `InstancedMesh` 3D Digital Twin & 4 thuật toán `MOD-14`.<br>• Dashboard KPI tổng hợp. |
| **`TV2` (Thành viên 2 — Lô hàng, Sổ cái Tồn kho, Truy xuất QR & Recall, Xuất kho FEFO, Đơn hàng, Điều chuyển, Báo cáo & Cảnh báo)** | • `MOD-03` Batch & Lot Management<br>• `MOD-06` Inventory & Stock Ledger + Adjustments<br>• `MOD-04` Traceability, QR Code & 2-Step Recall<br>• `MOD-12` Sales & Order Management<br>• `MOD-08` Outbound Management (FEFO/FIFO + Pick Tasks)<br>• `MOD-09` Stock Transfer Management<br>• `MOD-15` Analytics & Reporting (Excel/PDF UTF-8)<br>• `MOD-16` Notification & Alert Center | `F1.3`, `F1.4` *(Đơn/Xuất/Chuyển)*, `F1.6` *(Báo cáo/Cảnh báo)* | • Sổ cái tồn kho khóa bi quan `FOR UPDATE`, Cycle Count & Adjustments.<br>• Sinh/quét QR, đồ thị phả hệ CTE & Thu hồi lô 2 bước.<br>• Sales Order → Outbound FEFO/FIFO → Pick/Short-pick/Dispatch & Transfer 2 pha.<br>• 6 Báo cáo Excel/PDF tiếng Việt & Trung tâm Cảnh báo WS. |

### 5.2 Hợp đồng Giao tiếp DIP & Domain Events giữa `TV1` ↔ `TV2`

Để `TV1` và `TV2` không import chéo trực tiếp các lớp cụ thể (*Concrete Services*) của nhau, mọi tương tác liên biên giới đi qua **5 Hợp đồng Cổng DIP (Ports)** và **4 Sự kiện Miền (Domain Events)**:

```mermaid
flowchart LR
    subgraph TV1_Area["Phạm vi TV1 (MOD-01,02,05,07,10,11,13,14,17,18)"]
        TV1_INB["MOD-07 InboundService<br/>MOD-10 QcService"]
        TV1_OPT["MOD-14 FefoAllocationStrategy<br/>& Slotting/Rebalance"]
        TV1_3D["MOD-13 WebSocketTwinSubscriber<br/>& 3D Scene"]
        TV1_AUD["MOD-18 AuditTrailSubscriber"]
    end

    subgraph Contracts["Shared Domain Contracts (Ports & Events)"]
        P_INV["IInventoryMutationPort<br/>(lock_and_receive, lock_and_putaway,<br/>release_quarantine)"]
        P_BAT["IBatchLifecyclePort<br/>(create_batch, apply_qc_result)"]
        P_ALLOC["IAllocationStrategy<br/>(allocate FEFO/FIFO)"]
        P_TRF["ITransferCommandPort<br/>(create_rebalance_transfer)"]
        EV_BUS["IDomainEventBus<br/>(StockMutatedEvent, BatchRecalledEvent,<br/>QcCompletedEvent, AlertRaisedEvent)"]
    end

    subgraph TV2_Area["Phạm vi TV2 (MOD-03,04,06,08,09,12,15,16)"]
        TV2_INV["MOD-06 InventoryLedgerService<br/>MOD-03 BatchService"]
        TV2_OUT["MOD-08 OutboundService<br/>MOD-09 StockTransferService"]
        TV2_ALT["MOD-16 AlertGeneratorSubscriber"]
    end

    TV1_INB -->|Uses Port| P_INV
    TV1_INB -->|Uses Port| P_BAT
    P_INV -.->|Implemented by| TV2_INV
    P_BAT -.->|Implemented by| TV2_INV

    TV2_OUT -->|Injected Port| P_ALLOC
    P_ALLOC -.->|Implemented by| TV1_OPT

    TV1_OPT -->|Uses Port| P_TRF
    P_TRF -.->|Implemented by| TV2_OUT

    TV1_INB -->|Emits| EV_BUS
    TV2_INV -->|Emits| EV_BUS
    TV2_OUT -->|Emits| EV_BUS
    EV_BUS -->|Dispatches Post-Commit| TV1_3D
    EV_BUS -->|Dispatches Post-Commit| TV1_AUD
    EV_BUS -->|Dispatches Post-Commit| TV2_ALT
```

---

## 6. Kiến trúc Đồng bộ Bản sao số 3D Digital Twin từ Backend (`MOD-13`)

Hệ thống tuân thủ nguyên tắc **Backend-Driven Authoritative 3D Sync (`BR-16`, `RSK-02`, `RSK-08`)**:

### 6.1 Luồng Đồng bộ Post-Commit & Thứ tự Tuần tự (`sequence`)
1. **Tải Khởi tạo Cảnh 3D (`GET /api/v1/digital-twin/warehouses/{warehouse_id}/scene`):**
   - Trả về đầy đủ thông số kho (`floor_width_m`, `floor_depth_m`, `inbound_dock`, `outbound_dock`), danh sách `zones`, `racks`, `levels`, và mảng phẳng `bins[]` kèm vị trí `(pos_x, pos_y, pos_z)`, kích thước `(width_m, height_m, depth_m)`, `status`, `fill_weight_pct`, `fill_volume_pct`, `has_quarantined`, `has_recalled`, `min_expiry_days`, và `current_sequence`.
2. **Giao dịch Nghiệp vụ & Phát Tín hiệu Sau Commit:**
   - Khi bất kỳ thao tác nào làm thay đổi tồn kho/trạng thái (`Putaway`, `QC`, `Outbound Dispatch`, `Transfer Complete`, `Adjustment`, `Recall`, `Layout Edit`), Application Service gom các `AbstractDomainEvent` vào `uow.collect_events()`.
   - **Chỉ sau khi `await uow.commit()` thành công**, `PostCommitEventDispatcher` mới cấp phát số thứ tự đơn điệu `sequence` theo từng `warehouse_id` (được bảo vệ bởi khóa tăng dần hoặc atomic counter trên mỗi warehouse) và đẩy JSON Event qua `WebSocketConnectionManager` tới tất cả kết nối đang đăng ký kênh `WS /ws/warehouse/{warehouse_id}`.
   - Nếu Transaction bị lỗi và `rollback()`, **0 sự kiện WebSocket** được phát đi.
3. **Đồng bộ & Tự phục hồi tại Frontend (Zustand + TanStack Query Reconciliation):**
   - `useWarehouseWebSocket(warehouseId)` nhận sự kiện (`BIN_STOCK_UPDATED`, `BIN_STATUS_CHANGED`, `PICK_ROUTE_ACTIVE`, `BATCH_RECALLED_HIGHLIGHT`, `TOPOLOGY_UPDATED`).
   - Kiểm tra `event.sequence`:
     - Nếu `event.sequence == lastSequence + 1`: cập nhật trực tiếp bản ghi `bin` tương ứng trong Zustand store (`binMap[binId]`) → kích hoạt cập nhật màu `InstancedMesh` trong `< 16ms` mà không cần gọi lại toàn bộ `/scene`.
     - Nếu phát hiện hổng chuỗi (`event.sequence > lastSequence + 1`) hoặc vừa **Reconnect sau đứt mạng** (`onopen` sau Exponential Backoff 1s → 2s → 4s → max 30s): tự động gọi `queryClient.invalidateQueries(['digital-twin', 'scene', warehouseId])` để kéo lại snapshot chuẩn 100% từ PostgreSQL.

### 6.2 Kiến trúc Render Hiệu năng cao với `THREE.InstancedMesh` (`NFR-PERF-04`)
- **Gom nhóm Draw Calls:** Thay vì tạo 1.500 component React `<mesh>` gây nghẽn reconciliation và WebGL draw calls, toàn bộ các Bin lưu trữ được vẽ bằng **01–03 đối tượng `THREE.InstancedMesh`**:
  - `BinsFrameInstancedMesh`: Khung/hộp chứa Bin (1 draw call cho tới 5.000+ Bins).
  - `BinsFillInstancedMesh`: Khối thể tích hàng bên trong Bin, thay đổi chiều cao `scale.y` theo tỷ lệ lấp đầy thực tế (`max(fill_volume_pct, fill_weight_pct)`).
- **4 Chế độ Tô màu Động (`Color-Coding Modes`):** Cập nhật trực tiếp bộ đệm `instanceColor` (`mesh.setColorAt(index, color)` + `instanceColor.needsUpdate = true`) không tạo lại Geometry/Material:
  1. `OCCUPANCY`: Xám nhạt (`0%`), Xanh ngọc (`1–50%`), Vàng hổ phách (`51–85%`), Cam (`86–98%`), Đỏ (`FULL / >=99%`), Xám đậm gạch chéo (`BLOCKED`/`MAINTENANCE`).
  2. `EXPIRY_HEATMAP`: Xanh lá (`> 60 ngày`), Vàng (`31–60 ngày`), Cam (`1–30 ngày` cận hạn), Đỏ tím (`EXPIRED`).
  3. `QC_QUARANTINE`: Nổi bật Tím/Cam cho các Bin chứa `PENDING_QC` / `QUARANTINED`, làm mờ các Bin `RELEASED` bình thường.
  4. `RECALL_HIGHLIGHT`: Nhấp nháy đỏ (`sin(clock.elapsedTime * 6)`) cho các Bin chứa lô đang `RECALL_HOLD` hoặc `RECALLED`.
- **Tương tác & Quản lý Bộ nhớ GPU:**
  - *Raycasting:* Sự kiện `onClick` trên `InstancedMesh` đọc `e.instanceId` ánh xạ $O(1)$ về `bin_id`, gọi `GET /api/v1/digital-twin/bins/{bin_id}/inspect` mở Drawer chi tiết.
  - *Pick Route & Optimization Overlay:* Vẽ đường gấp khúc 3D (`<Line>` / `TubeGeometry`) nối từ `outbound_dock` qua từng tọa độ tâm Bin theo `sequence_order`.
  - *Cleanup & Theme Sync:* Giải phóng `geometry.dispose()` và `material.dispose()` khi unmount; đồng bộ màu nền Scene, GridHelper và Ambient/Directional Light khi người dùng chuyển Light Mode ↔ Dark Mode (`NFR-USE-02`).

---

## 7. Đặc tả Chi tiết 4 Thuật toán Tối ưu hóa Thông minh (`MOD-14`)

Tất cả 4 thuật toán trong `app/domain/solvers/` được viết bằng **Python thuần túy (Pure Python)**, nhận vào **Snapshot DTO bất biến** (không gọi DB bên trong solver), không sử dụng hàm ngẫu nhiên chưa cố định seed, bảo đảm tính **tất định 100% (`Deterministic`)** và dễ dàng kiểm thử bằng Unit Test (`RSK-05`, `NFR-PERF-06`).

---

### 7.1 Thuật toán 1: Tối ưu Vị trí Sắp xếp Hàng (`SLOTTING`)

- **Mục tiêu:** Đưa các lô hàng có tần suất xuất cao (`ABC Class A`, `velocity` lớn) từ các Bin xa cửa xuất / tầng cao bất tiện về các Bin trống tương thích gần `outbound_dock` và nằm trong vùng thao tác thuận tiện (`is_ergonomic_zone = true`).
- **Đầu vào (`SlottingInputDTO`):**
  - `warehouse_id: UUID`, `outbound_dock: tuple[float, float]` `(x, z)`
  - `weights: tuple[float, float]` `(w1=0.7, w2=0.3)` (trọng số khoảng cách vs ergonomic)
  - `bins: list[BinSnapshot]` (id, `bin_code`, `zone_type`, `pos_x`, `pos_y`, `pos_z`, `is_ergonomic_zone`, `status`, `max_weight_kg`, `max_volume_m3`, `current_weight_kg`, `current_volume_m3`, `allow_mixed_batches`, `distinct_batch_ids`, `level_remaining_kg`, `rack_remaining_kg`)
  - `stocks: list[StockSnapshot]` (`bin_id`, `batch_id`, `product_id`, `sku`, `abc_class`, `storage_type`, `batch_status`, `qty_available`, `unit_weight_kg`, `unit_volume_m3`, `picks_30d`)
- **Logic Từng bước (Deterministic Steps):**
  1. **Lọc hàng ứng viên di chuyển:** Chỉ xét các `StockSnapshot` có `qty_available > 0`, `batch_status == 'RELEASED'`, và không có `qty_reserved > 0` tại Bin nguồn (tránh xung đột với đơn đang giữ chỗ).
  2. **Tính Điểm Tần suất Xuất ($V_p$) cho mỗi SKU:**
     $$V_p = \text{abc\_weight}(\text{abc\_class}) \times (1 + \text{picks\_30d})$$
     trong đó $\text{abc\_weight}(A)=3.0, (B)=2.0, (C)=1.0$. Sắp xếp hàng ứng viên giảm dần theo $V_p$, tie-breaker `sku ASC, batch_code ASC, bin_code ASC`.
  3. **Tính Chi phí Di chuyển của từng Bin ($C_b$):**
     $$d(b, \text{dock}) = |b.\text{pos\_x} - \text{dock}.x| + |b.\text{pos\_z} - \text{dock}.z|$$
     $$C_b = w_1 \cdot d(b, \text{dock}) + w_2 \cdot \begin{cases} 0 & \text{nếu } b.\text{is\_ergonomic\_zone} = \text{true} \\ 15.0 & \text{nếu } b.\text{is\_ergonomic\_zone} = \text{false} \end{cases}$$
  4. **Ghép cặp Tham lam Chi phí Tối thiểu (Greedy Min-Cost Assignment):**
     - Với mỗi lô hàng đang đứng ở Bin $b_{\text{from}}$ có chi phí $C_{\text{from}}$: tìm Bin đích $b_{\text{to}}$ có `status == 'ACTIVE'`, `zone_type == storage_type` (`BR-06`), thỏa sức chứa `BR-05` (Bin + Level + Rack), thỏa `allow_mixed_batches` (`BR-07`), và có $C_{\text{to}} < C_{\text{from}} - \delta_{\min}$ (ngưỡng cải thiện tối thiểu $\delta_{\min} = 2.0$ để tránh đề xuất di chuyển vô ích).
     - Chọn $b_{\text{to}}$ có $C_{\text{to}}$ nhỏ nhất (tie-breaker: `bin_code ASC`). Cập nhật trạng thái sức chứa giả lập trên snapshot sau mỗi phép gán.
- **Đầu ra (`SlottingResultDTO`):** `recommendations: list[SlottingRecommendation]` (`from_bin_id`, `to_bin_id`, `batch_id`, `product_id`, `quantity`, `score_before`, `score_after`, `estimated_travel_saved_m`), `total_score_before`, `total_score_after`, `total_distance_saved_m`.
- **Độ phức tạp:** $O(S \log S + B \log B + S \cdot B)$ — với $B \le 2.000, S \le 1.000$ hoàn tất trong `< 150 ms`.
- **Testable Invariants (`TC-UT-15`):**
  1. Chạy 2 lần trên cùng Snapshot cho kết quả giống nhau 100%.
  2. 100% đề xuất thỏa `storage_type == zone_type`, `weight <= max_weight_kg`, `volume <= max_volume_m3`, và `allow_mixed_batches`.
  3. Mọi đề xuất đều thỏa `score_after <= score_before`.
  4. Tổng số lượng sản phẩm không đổi (bảo toàn tồn kho).

---

### 7.2 Thuật toán 2: Phân bổ FEFO/FIFO & Tối ưu Lộ trình Nhặt hàng (`FEFO_ROUTING`)

- **Mục tiêu:** Phân bổ chính xác lô hàng hợp lệ theo kỷ luật `FEFO`/`FIFO` (`BR-09`) và sắp xếp thứ tự ghé Bin qua các dãy kệ sao cho tổng quãng đường di chuyển từ `outbound_dock` là ngắn nhất.
- **Đầu vào (`FefoRoutingInputDTO`):**
  - `strategy: Literal['FEFO', 'FIFO']`
  - `outbound_dock: tuple[float, float]` `(x, z)`
  - `order_items: list[RequestedItem]` (`product_id`, `requested_qty > 0`)
  - `candidates: list[StockCandidate]` (`bin_id`, `bin_code`, `aisle_code`, `pos_x`, `pos_z`, `batch_id`, `batch_code`, `product_id`, `batch_status`, `expiry_date`, `received_at`, `qty_available`)
  - `today: date`
- **Logic Từng bước (2 Pha Xác định):**
  - **Pha A — Phân bổ Lô Nghiêm ngặt (`BR-09`):**
    1. Lọc ứng viên: `batch_status == 'RELEASED'`, `(expiry_date is None or expiry_date > today)`, `qty_available > 0`.
    2. Sắp xếp ứng viên của từng `product_id`:
       - Nếu `FEFO`: `(expiry_date is None, expiry_date or date.max, received_at, bin_code)` tăng dần.
       - Nếu `FIFO`: `(received_at, bin_code)` tăng dần.
    3. Cấp phát tham lam từng ứng viên (hỗ trợ chia tách nhiều Bin) cho tới khi đủ `requested_qty`; nếu thiếu ghi nhận vào `shortages[]`.
  - **Pha B — Tối ưu Thứ tự Ghé Bin (Warehouse Aisle S-Shape + Nearest-Neighbor):**
    1. Gom tập các Bin cần ghé duy nhất $P = \{b_1, b_2, \dots, b_k\}$. Tính `naive_distance_m` theo thứ tự bảng chữ cái/cấp phát mặc định đi từ `outbound_dock` và quay về `outbound_dock`.
    2. Phân nhóm các Bin theo `aisle_code` tăng dần. Với từng lối đi (*aisle*), xác định điểm vào/ra theo hướng S-Shape (lối lẻ đi theo `pos_z` tăng dần, lối chẵn đi theo `pos_z` giảm dần) để tránh quay đầu giữa dãy kệ; sau đó tinh chỉnh cục bộ (*2-opt / Nearest-Neighbor* theo khoảng cách Manhattan giữa các lối đi) bắt đầu và kết thúc tại `outbound_dock`.
    3. Gán `sequence_order = 1, 2, ...` cho danh sách `PickTaskPlan[]` và tính `total_distance_m`, `distance_saved_pct = (naive - total) / max(naive, 1e-9) * 100`.
- **Đầu ra (`FefoRoutingResultDTO`):** `allocations[]`, `pick_tasks_plan[]` (có `sequence_order`), `total_distance_m`, `naive_distance_m`, `distance_saved_pct`, `shortages[]`.
- **Độ phức tạp:** $O(C \log C + k^2)$ với $k$ là số Bin cần ghé ($k \ll 200$).
- **Testable Invariants (`TC-UT-07`, `TC-UT-16`):**
  1. 0% lô `QUARANTINED`, `PENDING_QC`, `EXPIRED`, `RECALLED` được chọn.
  2. Tính đơn điệu FEFO: mọi lô có `expiry_date` sớm hơn được lấy cạn trước khi lấy lô có `expiry_date` muộn hơn.
  3. `sum(allocated_qty) <= requested_qty` cho từng SKU.
  4. `total_distance_m <= naive_distance_m` (lấy giá trị tốt nhất giữa S-Shape và thứ tự ngây thơ để đảm bảo bất biến không tệ hơn).

---

### 7.3 Thuật toán 3: Cân bằng Không gian & Tải trọng Kệ (`SPACE_REBALANCE`)

- **Mục tiêu:** (a) Gom các Bin chứa lượng hàng lẻ cùng `(product_id, batch_id)` để giải phóng Bin trống (`bins_freed_count`), và (b) San tải trọng từ các Rack quá tải (`load_pct > 85%`) sang các Rack tải thấp (`load_pct < 35%`) trong cùng loại Zone.
- **Đầu vào (`SpaceRebalanceInputDTO`):**
  - `racks: list[RackSnapshot]` (`rack_id`, `rack_code`, `zone_id`, `zone_type`, `max_load_kg`, `current_load_kg`)
  - `bins: list[BinSnapshot]` (tương tự Alg 1)
  - `stocks: list[StockSnapshot]` (`bin_id`, `batch_id`, `product_id`, `qty_available`, `qty_reserved`, `qty_quarantined`, `unit_weight_kg`, `unit_volume_m3`, `storage_type`)
- **Logic Từng bước:**
  1. **Giai đoạn 1 — Gom Bin lẻ (Bin Consolidation):**
     - Chỉ xét các tồn kho có `qty_reserved == 0` và `qty_quarantined == 0` (chỉ di chuyển hàng tự do hoàn toàn).
     - Nhóm theo `(zone_type, product_id, batch_id)`. Sắp xếp các Bin trong nhóm theo `qty_available ASC, bin_code ASC`.
     - Thử chuyển toàn bộ hàng từ Bin ít nhất sang Bin nhiều nhất còn đủ sức chứa (`BR-05` Bin/Level/Rack). Nếu chuyển hết `100%` lượng hàng ở Bin nguồn thì tăng `bins_freed_count += 1`.
  2. **Giai đoạn 2 — Cân bằng Tải trọng Rack (Rack Load Balancing):**
     - Tính $\mu$ và độ lệch chuẩn tải trọng các Rack: nếu `len(racks) < 2` thì đặt `rack_load_stddev = 0.0` (tránh lỗi `StatisticsError` với kho có 0 hoặc 1 Rack); ngược lại tính $\sigma_{\text{before}} = \text{stddev}(\text{load\_pct}_r)$.
     - Liệt kê các Rack quá tải (`load_pct > 85%`) theo `load_pct DESC, rack_code ASC` và Rack tải thấp (`load_pct < 35%`) theo `load_pct ASC, rack_code ASC`.
     - Chọn các khối hàng tự do (`qty_reserved == 0, qty_quarantined == 0`) trên Rack quá tải chuyển sang Bin trống tương thích (`zone_type`, `BR-05`, `BR-07`) thuộc Rack tải thấp sao cho cải thiện $\sigma_{\text{after}} < \sigma_{\text{before}}$ và Rack nhận không vượt quá `75%` tải trọng.
- **Đầu ra (`SpaceRebalanceResultDTO`):** `moves: list[RebalanceMove]`, `bins_freed_count`, `avg_utilization_before`, `avg_utilization_after`, `rack_load_stddev_before`, `rack_load_stddev_after`.
- **Độ phức tạp:** $O(B \log B + R^2)$ — hoàn tất `< 200 ms`.
- **Testable Invariants (`TC-UT-17`):**
  1. `bins_freed_count >= 0`.
  2. `rack_load_stddev_after <= rack_load_stddev_before` *khi có các bước điều chuyển cân bằng tải Giai đoạn 2 phát sinh* (lưu ý: riêng Giai đoạn 1 gom Bin lẻ trong cùng/khác Rack để giải phóng Bin trống có thể làm độ lệch chuẩn tải trọng tạm thời tăng nhẹ trước khi Giai đoạn 2 xử lý).
  3. 0 vi phạm tải trọng `BR-05`, vùng lưu trữ `BR-06`, hay đơn lô `BR-07`.
  4. Tổng tồn kho toàn kho trước và sau khi áp dụng giả lập bằng nhau tuyệt đối (`sum_before == sum_after`).

---

### 7.4 Thuật toán 4: Dự báo Rủi ro Thiếu hàng & Cận hạn (`ANOMALY_RISK`)

- **Mục tiêu:** Phát hiện sớm các SKU sắp đứt hàng (*Stock-Out Risk*) và các lô có nguy cơ hết hạn trước khi tiêu thụ hết (*Expiry Waste Risk*) dựa trên dữ liệu lịch sử 60 ngày.
- **Đầu vào (`AnomalyRiskInputDTO`):**
  - `as_of_date: date`, `ewma_alpha: float = 0.25`
  - `skus: list[SkuRiskInput]` (`product_id`, `sku`, `lead_time_days`, `safety_stock`, `qty_available`, `incoming_inbound_qty`, `incoming_eta_date`, `daily_demand_60d: list[float]`)
  - `batches: list[BatchRiskInput]` (`batch_id`, `batch_code`, `product_id`, `qty_available`, `expiry_date: date | None`)
- **Công thức Toán học & Logic Từng bước:**
  1. **Ước lượng Nhu cầu ngày bằng EWMA (Exponentially Weighted Moving Average):**
     - Khởi tạo $\hat{d}_0 = d_0$; với $t = 1 \dots 59$: $\hat{d}_t = \alpha \cdot d_t + (1 - \alpha) \cdot \hat{d}_{t-1}$.
     - Tính độ lệch chuẩn nhu cầu $\sigma_d$ trên chuỗi 60 ngày và phát hiện bất thường (*Demand Spike* nếu $d_{59} > \hat{d} + 2.5 \cdot \sigma_d$).
  2. **Chỉ số Thiếu hàng cho từng SKU (`SkuRiskItem`):**
     - **Xử lý biên nhu cầu bằng 0:** Nếu $\hat{d} \le 10^{-6}$ → `days_of_supply = None` (tuyệt đối không chia cho 0), và tính `stockout_risk_score` phủ đầy đủ mọi khoảng `qty_available`:
       - `0.0` nếu `qty_available > safety_stock`
       - `50.0 * (1.0 - qty_available / safety_stock)` nếu `0 < qty_available <= safety_stock` (với `safety_stock > 0`)
       - `50.0` nếu `qty_available == 0`
     - Nếu $\hat{d} > 10^{-6}$:
       $$\text{days\_of\_supply} = \frac{\text{qty\_available}}{\hat{d}}$$
       Xác định `effective_lead = lead_time_days` (hoặc rút ngắn về `min(lead_time_days, max(0, (incoming_eta_date - as_of_date).days))` nếu có đơn nhập đang về đủ bù phần thiếu, chặn dưới bằng `0` khi đơn nhập bị trễ hạn `incoming_eta_date < as_of_date`):
       $$\text{dynamic\_rop} = \hat{d} \cdot \text{effective\_lead} + \max\left(\text{safety\_stock},\ 1.65 \cdot \sigma_d \cdot \sqrt{\max(\text{effective\_lead}, 1)}\right)$$
       Điểm rủi ro chuẩn hóa về $[0, 100]$ dựa trên `effective_lead` & `dynamic_rop`:
       $$\text{stockout\_risk\_score} = \text{clamp}\left(100 \times \left(1 - \frac{\text{qty\_available}}{\max(\text{dynamic\_rop}, 10^{-6})}\right),\ 0,\ 100\right)$$
       (nếu `qty_available == 0` và $\hat{d} > 0$ thì bằng `100.0`).
  3. **Chỉ số Lãng phí Hết hạn cho từng Lô (`BatchExpiryRiskItem`):**
     - Với lô có `expiry_date`: tính `days_to_expiry = (expiry_date - as_of_date).days`.
     - Nếu `days_to_expiry <= 0`: `expiry_waste_risk_score = 100.0`.
     - Ngược lại, ước lượng lượng tiêu thụ dự kiến trước khi hết hạn: `projected_consumed = d_hat * days_to_expiry`. Tỷ lệ tồn dư có nguy cơ bỏ đi:
       $$\text{waste\_ratio} = \frac{\max(0,\ \text{qty\_available} - \text{projected\_consumed})}{\max(\text{qty\_available}, 10^{-6})}$$
       Kết hợp trọng số cận ngày (`urgency = clamp(1 - days_to_expiry / 60, 0, 1)`):
       $$\text{expiry\_waste\_risk\_score} = \text{clamp}\left(100 \times (0.7 \cdot \text{waste\_ratio} + 0.3 \cdot \text{urgency}),\ 0,\ 100\right)$$
- **Đầu ra (`AnomalyRiskResultDTO`):** `sku_risks: list[SkuRiskItem]`, `batch_expiry_risks: list[BatchExpiryRiskItem]`, `anomaly_flags: list[AnomalyFlag]`.
- **Độ phức tạp:** $O(S \cdot 60 + L)$ — hoàn tất `< 50 ms`.
- **Testable Invariants (`TC-UT-18`):**
  1. Mọi điểm rủi ro đều nằm trong khoảng đóng `[0.0, 100.0]`.
  2. Trường hợp `daily_demand_60d = [0]*60` không ném `ZeroDivisionError` và trả `days_of_supply = None`.
  3. Tính đơn điệu: khi `qty_available` giảm (giữ nguyên các tham số khác), `stockout_risk_score` không giảm; khi `days_to_expiry` giảm, `expiry_waste_risk_score` không giảm.

---

## 8. Lộ trình Triển khai Phase 3–9 & Quy chuẩn Theo dõi Tiến độ (`STATUS.md`)

### 8.1 Lộ trình Triển khai Chi tiết (Phase 3 – Phase 9)

| Giai đoạn (Phase) | Phạm vi Công việc Cốt lõi | Phụ thuộc | Tiêu chí Cổng Nghiệm thu (Exit Gate) |
| :--- | :--- | :--- | :--- |
| **Phase 3: Repo & Infra Bootstrap** | Khởi tạo Git repo, `.gitignore`, `Makefile`, `docker-compose.yml`, `.env.example`, khung FastAPI + React/Vite/Tailwind + ESLint/Ruff/Mypy, Alembic 36 bảng + Triggers bất biến + `seed_data.py` (~450+ bản ghi khớp Bảng đối soát T0). | Phê duyệt Phase 0–2 | `docker compose up --build` chạy sạch `≤ 3 phút`; `GET /api/v1/health` trả `200 OK`; DB có đủ 36 bảng & ~450+ bản ghi seed. |
| **Phase 4: Foundation Modules (`Tier 0 & Tier 1`)** | `TV1`: `MOD-17` (Auth/JWT/7 RBAC roles), `MOD-18` (Audit Log + Settings `is_sensitive`), `MOD-02` (Products), `MOD-11` (Suppliers), `MOD-05` (Warehouse 4-level + 3D coords). `Shared`: Main Shell, Light/Dark Mode, `IUnitOfWork` & Ports. | Phase 3 | Đăng nhập 7 vai trò thành công; `require_permissions` chặn `403`; CRUD Master–Detail chạy đủ Validation 2 lớp. |
| **Phase 5: Core Inventory & Traceability (`Tier 2`)** | `TV2`: `MOD-03` (Batches + Auto-Expire Guard), `MOD-06` (Inventory 4-component + `FOR UPDATE` + Adjustments Maker-Checker), `MOD-04` (QR Generation/Scan, CTE Genealogy, 2-Step Recall). | Phase 4 | Unit test `BR-01`, `BR-02`, `BR-03`, `BR-10`, `BR-11` đạt 100%; Quét QR & Recall phong tỏa tức thì `qty_available`. |
| **Phase 6: Operations (`Tier 3`)** | `TV1`: `MOD-07` (Inbound + Staging + Split Putaway), `MOD-10` (QC Pass/Fail/Conditional + Override). `TV2`: `MOD-12` (Sales Orders), `MOD-08` (Outbound FEFO/FIFO + Pick/Short-Pick/Dispatch), `MOD-09` (Stock Transfers 2 pha). | Phase 5 | Chuỗi khép kín Inbound → QC → Putaway → Sales → FEFO Outbound → Dispatch chạy thành công trên PostgreSQL. |
| **Phase 7: Digital Twin & Intelligence (`Tier 4`)** | `TV1`: `MOD-13` (Three.js/R3F `InstancedMesh` + 4 Heatmaps + Pick Overlay + Layout Editor + WS sync), `MOD-14` (4 Solvers + Safe Apply `MOD-09`). `TV2`: `MOD-16` (Alert Deduplication + `WS /ws/alerts`). | Phase 6 | 3D đạt ≥ 50 FPS trên 1.500+ Bins; WS cập nhật `< 300ms` sau commit; 4 thuật toán đạt 100% invariants. |
| **Phase 8: Executive Views & Reporting (`Tier 4`)** | `TV1`: `MOD-01` (Role-scoped Dashboard + Recharts). `TV2`: `MOD-15` (6 Báo cáo chuẩn khớp 100% Sổ cái + Export `.xlsx` & `.pdf` tiếng Việt UTF-8). | Phase 6, 7 | Số liệu Dashboard & Báo cáo khớp 100% bảng đối soát tính tay (`18,500`, `14,450`, `2,600`, `1,450`). |
| **Phase 9: Verification, Hardening & Demo** | Hoàn thiện `≥ 18 Unit Tests` + `≥ 8 Integration Tests` (`≥ 26 Backend Tests`) + Vitest FE + 4 Fault-Injection scenarios; kiểm tra `ruff`/`mypy`/`eslint`/`tsc`; kiểm thử Clean-Room `≤ 3 phút` & đóng gói demo. | Phase 8 | 100% test matrix `TC-UT-01..20`, `TC-IT-01..09`, `TC-FE-01..05` PASS; 0 lỗi lint/typecheck. |

### 8.2 Quy trình Git Branching & Pull Request (`Rubric 1.4`)
- **Nhánh chính:** `main` (chỉ nhận merge từ `dev` khi pass CI/tests), `dev` (nhánh tích hợp chung của `TV1` và `TV2`).
- **Nhánh tính năng:** `feat/tv1-mod07-inbound`, `feat/tv2-mod08-outbound`, `fix/tv2-fefo-lock`, `chore/phase3-bootstrap`.
- **Quy tắc PR & Commit:** Sử dụng *Conventional Commits* (`feat(mod-08): ...`, `fix(mod-06): ...`, `test(mod-14): ...`). Mọi PR vào `dev` phải có chéo thành viên review (hoặc checklist pass `ruff`, `mypy`, `pytest`, `tsc --noEmit`), bảo đảm tối thiểu `≥ 24 commits` phân bổ đều cho cả `TV1` và `TV2`.

### 8.3 Quy chuẩn Theo dõi Tiến độ Kỹ thuật (`STATUS.md`)
Tệp `STATUS.md` tại thư mục gốc là nguồn sự thật duy nhất (*Single Source of Truth*) về trạng thái hoàn thiện các hạng mục từ Phase 3 đến Phase 9, sử dụng **4 ký hiệu chuẩn bắt buộc**:

| Ký hiệu | Trạng thái | Điều kiện Hợp lệ để Chuyển trạng thái |
| :---: | :--- | :--- |
| **`[ ]`** | **Not Started** *(Chưa bắt đầu)* | Hạng mục đã nằm trong kế hoạch nhưng chưa khởi tạo nhánh/mã nguồn. |
| **`[/]`** | **In Progress** *(Đang triển khai)* | Đang viết mã nguồn hoặc test trên nhánh tính năng tương ứng. |
| **`[x]`** | **Implemented & Verified** *(Hoàn thành & Đã kiểm chứng)* | **Bắt buộc** đã implement đầy đủ Backend + Frontend, vượt qua `ruff` + `mypy` + `eslint` + `tsc --noEmit`, và các ca kiểm thử Unit/Integration tương ứng đều **PASS**. Tuyệt đối không đánh dấu `[x]` nếu mới chỉ code xong mà chưa có bằng chứng test chạy qua. |
| **`[!]`** | **Blocked** *(Đang bị chặn)* | Bị chặn bởi lỗi kỹ thuật hoặc phụ thuộc chưa hoàn thành; bắt buộc ghi rõ nguyên nhân và người xử lý ngay bên cạnh. |
