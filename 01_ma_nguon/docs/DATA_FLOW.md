# SƠ ĐỒ LUỒNG DỮ LIỆU, TUẦN TỰ & MÁY TRẠNG THÁI (DATA FLOW, SEQUENCE & STATE DIAGRAMS)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc theo Lô tích hợp Bản sao số 3D  
**Phiên bản tài liệu:** 1.1 (Phase 2 Deliverable — Theo `SPEC.md` Rev 1.1)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  
**Tham chiếu đối soát:** `HuongdanXDHTTTQLv1_1 (1).pdf`, `Checklist_BTL_HTTTQL_v2026.pdf` (Tiêu chí 3.2, 4.2), `USE_CASES.md` (`UC-01`..`UC-24`), `BUSINESS_REQUIREMENTS.md` (`BR-01`..`BR-24`)

---

## 1. Sơ đồ Luồng Dữ liệu Mức Ngữ cảnh (Context DFD – Level 0)

Sơ đồ DFD Mức 0 mô tả ranh giới tổng thể của hệ thống (`0.0`) và luồng trao đổi thông tin hai chiều với **7 vai trò người dùng nội bộ**, **2 đối tác ngoài** (*Nhà cung cấp, Khách hàng*), cùng **2 tác nhân thiết bị/kết xuất** (*Thiết bị Quét QR*, *Trình duyệt 3D WebGL Renderer*).

```mermaid
flowchart LR
    %% External Entities
    SA["SUPER_ADMIN /<br/>VIEWER_AUDITOR"]
    WM["WAREHOUSE_MANAGER /<br/>INVENTORY_CONTROLLER"]
    OP["RECEIVING_STAFF /<br/>PICKING_DISPATCH_STAFF"]
    QC["QC_INSPECTOR"]
    SUP["Nhà cung cấp<br/>(Suppliers)"]
    CUS["Khách hàng<br/>(Customers)"]
    QR["Thiết bị Quét QR /<br/>Camera Browser"]
    TWIN["Trình duyệt 3D WebGL<br/>(Three.js InstancedMesh)"]

    %% Central System
    SYS(("0.0<br/>HỆ THỐNG QUẢN LÝ KHO<br/>THÔNG MINH & 3D TWIN"))

    %% Flows
    SA -->|"Tài khoản, RBAC 7 vai trò,<br/>Cấu hình hệ thống, Truy vấn Audit"| SYS
    SYS -->|"Audit Logs bất biến,<br/>Báo cáo Excel/PDF UTF-8"| SA

    WM -->|"Danh mục SKU/Kho 3D, Duyệt Nhập/Xuất/<br/>Điều chuyển/Điều chỉnh, Lệnh Tối ưu"| SYS
    SYS -->|"Dashboard KPI, Báo cáo, Đề xuất Tối ưu,<br/>Cảnh báo thời gian thực"| WM

    OP -->|"Tiếp nhận hàng, Split Putaway,<br/>Thực thi Pick Task / Short-Pick / Dispatch"| SYS
    SYS -->|"Tem nhãn QR, Lệnh Putaway,<br/>Danh sách Pick Task & Lộ trình FEFO"| OP

    QC -->|"Kết quả QC (Pass/Fail/Conditional),<br/>Khởi tạo Thu hồi Lô (Recall Hold)"| SYS
    SYS -->|"Hàng đợi PENDING_QC, Cảnh báo lô lỗi,<br/>Hồ sơ tác động Recall"| QC

    SUP -->|"Giao hàng thực tế & Mã lô NCC"| SYS
    SYS -->|"Phiếu nhập, Đánh giá NCC & Thông báo trả/thu hồi"| SUP

    CUS -->|"Đơn đặt hàng (Sales Order)"| SYS
    SYS -->|"Phiếu xuất giao hàng & Thông báo thu hồi"| CUS

    QR -->|"Chuỗi qr_token / batch_code"| SYS
    SYS -->|"Thông tin lô & Cây phả hệ 2 chiều"| QR

    SYS -->|"Scene Snapshot & WS Deltas<br/>(sequence, BIN_STOCK_UPDATED, RECALL)"| TWIN
    TWIN -->|"Click Inspect Bin & Cập nhật tọa độ Layout 3D"| SYS
```

---

## 2. Sơ đồ Luồng Dữ liệu Mức 1 & Mức 2 (Level 1 & Level 2 DFDs)

### 2.1 DFD Mức 1 (Level 1 DFD — 6 Nhánh BFD & 6 Kho Dữ liệu PostgreSQL)

Tiến trình tổng thể được phân rã thành **6 tiến trình lớn tương ứng 6 nhánh BFD (`F1.1`..`F1.6`)**, trao đổi dữ liệu chuẩn hóa qua **6 Kho dữ liệu (Data Stores `D1`..`D6`)** đại diện cho 36 bảng PostgreSQL:
- **`D1`**: `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, `refresh_tokens`, `audit_logs`, `system_settings`
- **`D2`**: `suppliers`, `product_categories`, `products`, `warehouses`, `warehouse_zones`, `warehouse_racks`, `warehouse_levels`, `warehouse_bins`
- **`D3`**: `batches`, `inventory_stocks`, `inventory_adjustments`, `batch_recalls`, `batch_recall_impacts`
- **`D4`**: `batch_events` *(Sổ cái sự kiện bất biến Append-Only)*
- **`D5`**: `inbound_orders*`, `quality_inspections`, `sales_orders*`, `outbound_orders*`, `pick_tasks`, `stock_transfers*`
- **`D6`**: `alerts`, `alert_deliveries`, `optimization_runs`, `optimization_recommendations`

```mermaid
flowchart TB
    %% Actors (Compact)
    ACT_ADMIN["Quản trị & Kiểm toán<br/>(SUPER_ADMIN, VIEWER_AUDITOR)"]
    ACT_MGR["Quản lý & Kiểm soát<br/>(MANAGER, CONTROLLER)"]
    ACT_OPS["Vận hành & QC<br/>(RECEIVING, PICKING, QC)"]

    %% 6 Processes matching BFD
    P1(("1.0<br/>Quản trị RBAC<br/>& Audit Settings<br/>(MOD-17, 18)"))
    P2(("2.0<br/>Danh mục &<br/>Cấu trúc Kho 3D<br/>(MOD-02, 05, 11)"))
    P3(("3.0<br/>Lô hàng, Tồn kho<br/>& Truy xuất/Recall<br/>(MOD-03, 04, 06)"))
    P4(("4.0<br/>Vận hành Kho:<br/>Nhập, QC, Xuất, Chuyển<br/>(MOD-07..10, 12)"))
    P5(("5.0<br/>3D Digital Twin<br/>& Tối ưu Thông minh<br/>(MOD-13, 14)"))
    P6(("6.0<br/>Dashboard, Báo cáo<br/>& Cảnh báo<br/>(MOD-01, 15, 16)"))

    %% 6 Data Stores
    D1[("D1: Identity, RBAC,<br/>Audit & Settings")]
    D2[("D2: Master Data &<br/>4-Level 3D Topology")]
    D3[("D3: Batches, Stocks,<br/>Adjustments & Recalls")]
    D4[("D4: batch_events<br/>(Append-Only Ledger)")]
    D5[("D5: Inbound, QC, Sales,<br/>Outbound, Transfers")]
    D6[("D6: Alerts &<br/>Optimization Runs")]

    %% Flows
    ACT_ADMIN <-->|"Auth JWT, User/Roles, Settings, Audit"| P1
    P1 <--> D1

    ACT_MGR <-->|"CRUD SKU, NCC, Zone/Rack/Level/Bin"| P2
    P2 <--> D2
    P2 -->|"Audit Events"| D1

    ACT_MGR <-->|"Kiểm kê/Điều chỉnh, Phê duyệt Recall"| P3
    ACT_OPS <-->|"Quét QR, Khởi tạo Recall Hold"| P3
    P3 <--> D3
    P3 -->|"Append Events"| D4
    P3 -->|"Đọc chứng từ liên kết"| D5

    ACT_OPS <-->|"Receive, QC Inspect, Putaway, Pick/Dispatch"| P4
    ACT_MGR <-->|"Duyệt Nhập/Xuất/Chuyển, QC Override"| P4
    P4 <--> D5
    P4 <-->|"Khóa & Biến động Tồn (FOR UPDATE)"| D3
    P4 -->|"Append Batch Events"| D4
    P4 -->|"Kiểm tra Zone/Capacity"| D2

    ACT_MGR <-->|"Chỉnh Layout 3D, Chạy & Apply Tối ưu"| P5
    ACT_OPS -->|"Xem 3D & Lộ trình Pick"| P5
    P5 <--> D2
    P5 <--> D3
    P5 <--> D6
    P5 -->|"Sinh lệnh REBALANCE"| P4

    ACT_ADMIN & ACT_MGR & ACT_OPS <-->|"Dashboard, Excel/PDF, Ack/Resolve Alerts"| P6
    P6 -->|"Đọc dữ liệu gốc 100% (BR-22)"| D3 & D5
    P6 <--> D6
    P6 -->|"Log Export"| D1
```

### 2.2 DFD Mức 2 — Phân rã Nhánh `4.1 Nhập kho – QC – Putaway` & `4.2 Xuất kho FEFO – Điều chuyển`

```mermaid
flowchart LR
    RS["RECEIVING_STAFF"]
    QC["QC_INSPECTOR"]
    WM["WAREHOUSE_MANAGER"]
    PS["PICKING_DISPATCH_STAFF"]

    D2[("D2: Products & Bins")]
    D3[("D3: batches &<br/>inventory_stocks")]
    D4[("D4: batch_events")]
    D5[("D5: inbound_orders,<br/>qc, outbound, pick_tasks")]
    D6[("D6: alerts")]

    P41(("4.1.1<br/>Tiếp nhận vào<br/>STAGING / QUARANTINE<br/>(BR-06, BR-12)"))
    P42(("4.1.2<br/>Kiểm định QC &<br/>Maker-Checker Override<br/>(BR-08, BR-15)"))
    P43(("4.1.3<br/>Split Putaway &<br/>Kiểm tra Tải trọng<br/>(BR-05, BR-06, BR-07)"))

    P44(("4.2.1<br/>Phân bổ FEFO/FIFO<br/>& Sinh Pick Tasks<br/>(BR-09, BR-10)"))
    P45(("4.2.2<br/>Thực thi Pick /<br/>Short-Pick & Dispatch<br/>(BR-01, BR-13)"))

    RS -->|"received_qty, HSD"| P41
    P41 -->|"Tạo Batch + QR, cộng tồn Staging/Quarantine"| D3
    P41 -->|"Tạo QC Pending"| D5
    P41 -->|"RECEIVED"| D4

    QC -->|"PASS / FAIL / CONDITIONAL"| P42
    WM -->|"QC Override + Lý do"| P42
    P42 <--> D5
    P42 -->|"Giải phóng hoặc giữ qty_quarantined"| D3
    P42 -->|"QC_PASSED/FAILED/CONDITIONAL/OVERRIDDEN"| D4
    P42 -->|"QC_FAIL Alert"| D6

    RS -->|"allocations [{to_bin_id, qty}]"| P43
    D2 -->|"zone_type, max_weight/vol, allow_mixed"| P43
    P43 -->|"Trừ Staging, cộng Bin đích, cập nhật FULL"| D3
    P43 -->|"PUTAWAY"| D4

    WM -->|"Approve & Allocate"| P44
    D3 -->|"Chỉ lô RELEASED & chưa hết hạn"| P44
    P44 -->|"Tăng qty_reserved"| D3
    P44 -->|"Sinh pick_tasks theo tuyến tối ưu"| D5
    P44 -->|"RESERVED"| D4

    PS -->|"Scan QR, Complete / Short-Pick / Dispatch"| P45
    P45 <--> D5
    P45 -->|"Giải phóng short-pick / Trừ on_hand & reserved"| D3
    P45 -->|"PICKED / SHORT_PICKED / DISPATCHED"| D4
```

---

## 3. Năm Sơ đồ Tuần tự Chi tiết (Sequence Diagrams)

### 3.1 Sequence 1: Nhập kho (`STAGING`/`QUARANTINE`) → QC (`PASS`/`FAIL`/`CONDITIONAL_PASS` & Override) → Split Putaway (`UC-06`..`UC-08`)

```mermaid
sequenceDiagram
    autonumber
    actor RS as RECEIVING_STAFF
    actor QC as QC_INSPECTOR
    actor WM as WAREHOUSE_MANAGER
    participant API as FastAPI Router (/inbound & /qc)
    participant SVC as InboundService / QcService
    participant UoW as SqlAlchemyUnitOfWork (PostgreSQL)
    participant BUS as PostCommitEventDispatcher (WS / Alerts)

    %% Step 1: Receive into STAGING or QUARANTINE (1 inbound_order_item = 1 batch)
    RS->>API: POST /api/v1/inbound-orders/{id}/receive (items, bin_id, supplier_lot, expiry)
    API->>SVC: receive_goods(order_id, payload, actor)
    SVC->>UoW: BEGIN ACID TRANSACTION
    UoW-->>SVC: Validate BR-12 (received <= expected * (1 + tol)) & BR-06 (bin_type STAGING/QUARANTINE)
    SVC->>UoW: INSERT batches (1 batch / inbound_order_item + qr_token) + UPSERT inventory_stocks
    alt Toàn bộ items cần kiểm tra hoặc có item requires_qc == true
        Note over SVC,UoW: Item cần QC: batch.status = 'PENDING_QC', qty_quarantined = received_qty
        SVC->>UoW: INSERT quality_inspections (PENDING) & aggregate inbound.status = 'QC_PENDING'
    else Tất cả items đều requires_qc == false
        Note over SVC,UoW: batch.status = 'RELEASED', qty_available = received_qty
        SVC->>UoW: UPDATE inbound.status = 'PUTAWAY'
    end
    SVC->>UoW: APPEND batch_events ('RECEIVED') + INSERT audit_logs
    SVC->>UoW: COMMIT
    UoW-->>BUS: Emit StockMutatedEvent (BIN_STOCK_UPDATED)
    API-->>RS: 200 OK (batches + qr_token sẵn sàng in)

    %% Step 2: QC Inspection (including Conditional Pass & Override)
    QC->>API: POST /api/v1/qc-inspections/{qc_id}/submit (result, inspected, passed, failed)
    API->>SVC: submit_inspection(qc_id, payload, actor)
    SVC->>UoW: BEGIN + SELECT inventory_stocks FOR UPDATE
    alt result == 'PASS'
        SVC->>UoW: batch='RELEASED', qty_quarantined -= passed_qty (to available), event='QC_PASSED'
    else result == 'CONDITIONAL_PASS' (Đạt một phần)
        Note over SVC,UoW: passed_qty -> qty_available (RELEASED); failed_qty giữ nguyên ở qty_quarantined
        SVC->>UoW: batch.qc_status='CONDITIONAL', batch.status='RELEASED', event='QC_CONDITIONAL'
    else result == 'FAIL'
        SVC->>UoW: batch.status='QUARANTINED', giữ 100% qty_quarantined, event='QC_FAILED' + Alert HIGH
    end
    SVC->>UoW: Tổng hợp tất cả inbound_order_items -> cập nhật inbound.status (PUTAWAY nếu có accepted_qty > 0 / COMPLETED nếu toàn bộ FAIL)
    SVC->>UoW: COMMIT
    BUS-->>API: Push WS BIN_STOCK_UPDATED & ALERT_CREATED (if FAIL)

    opt Maker-Checker QC Override (BR-08, BR-15)
        WM->>API: POST /api/v1/qc-inspections/{qc_id}/override (new_result, override_reason)
        API->>SVC: override_inspection(qc_id, actor)
        SVC->>SVC: Check actor.id != inspector_id (or SUPER_ADMIN emergency)
        SVC->>UoW: UPDATE quality_inspections, batches, stocks + APPEND 'QC_OVERRIDDEN' + audit_logs
        SVC->>UoW: COMMIT
    end

    %% Step 3: Split Putaway across multiple compatible bins
    RS->>API: POST /api/v1/inbound-orders/{id}/putaway (allocations: [{to_bin_id, qty}])
    API->>SVC: execute_split_putaway(order_id, allocations, actor)
    SVC->>UoW: BEGIN + Lock (bin_id ASC, batch_id ASC) FOR UPDATE (BR-02)
    loop Cho mỗi Bin đích trong allocations
        SVC->>SVC: Check BR-06 (zone_type == storage_type), BR-05 (Bin/Level/Rack cap), BR-07 (mixed_batches)
        alt Vi phạm sức chứa hoặc sai Zone
            SVC->>UoW: ROLLBACK (0 WS events emitted)
            API-->>RS: 409 BIN_CAPACITY_EXCEEDED / 409 STORAGE_INCOMPATIBILITY
        else Hợp lệ
            SVC->>UoW: Trừ qty_on_hand tại Staging, cộng tại to_bin, auto FULL nếu >=99%
            SVC->>UoW: APPEND batch_events ('PUTAWAY')
        end
    end
    SVC->>UoW: UPDATE inbound.status = 'COMPLETED' (chỉ khi TẤT CẢ inbound_order_items hết hàng chờ putaway & không còn item QC_PENDING) + COMMIT
    UoW-->>BUS: Emit StockMutatedEvent & BinStatusChangedEvent
    API-->>RS: 200 OK
```

---

### 3.2 Sequence 2: Phê duyệt Xuất kho → Phân bổ FEFO (`FOR UPDATE`) → Pick / Short-Pick → Dispatch & Đồng bộ `sales_orders` (`UC-10`, `UC-11`)

```mermaid
sequenceDiagram
    autonumber
    actor WM as WAREHOUSE_MANAGER
    actor PS as PICKING_DISPATCH_STAFF
    participant API as FastAPI OutboundRouter
    participant SVC as OutboundService (MOD-08)
    participant ALG as FefoAllocationStrategy (MOD-14 DIP)
    participant UoW as SqlAlchemyUnitOfWork (PostgreSQL)
    participant BUS as PostCommitEventDispatcher

    %% Step 1: Approve & Allocate FEFO
    WM->>API: POST /api/v1/outbound-orders/{id}/approve
    API->>SVC: approve_order(id, actor)
    SVC->>SVC: Check BR-15 Maker-Checker (actor.id != requested_by)
    SVC->>UoW: UPDATE outbound_orders SET status='APPROVED' + COMMIT

    WM->>API: POST /api/v1/outbound-orders/{id}/allocate
    API->>SVC: allocate_fefo(id, actor)
    SVC->>UoW: BEGIN ACID TRANSACTION
    SVC->>UoW: On-Read Expiry Guard (BR-10): khóa lô có expiry_date <= today
    SVC->>UoW: Truy vấn ứng viên + Lock SELECT ... FOR UPDATE ORDER BY bin_id ASC, batch_id ASC (BR-02)
    SVC->>ALG: allocate(items, candidates, outbound_dock)
    ALG-->>SVC: Trả về AllocationPlan + PickTaskPlan[] (S-Shape sorted) + shortages[]
    alt shortages không rỗng
        SVC->>UoW: ROLLBACK (Hoàn tác 100%)
        API-->>WM: 409 INVENTORY_INSUFFICIENT_STOCK
    else Đủ hàng hợp lệ (RELEASED & chưa hết hạn)
        SVC->>UoW: Tăng qty_reserved trên inventory_stocks, kiểm tra BR-01
        SVC->>UoW: INSERT pick_tasks (PENDING, sequence_order) + APPEND 'RESERVED'
        SVC->>UoW: UPDATE outbound='ALLOCATED' & sales_orders='ALLOCATED' (BR-13) + COMMIT
        UoW-->>BUS: Emit BIN_STOCK_UPDATED & PICK_ROUTE_ACTIVE -> WS /ws/warehouse/{id}
        API-->>WM: 200 OK (pick_tasks)
    end

    %% Step 2: Guided Pick & Short-Pick Handling
    PS->>API: POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/start
    API->>UoW: pick_task='IN_PROGRESS', outbound='PICKING', sales_order='PICKING'

    alt Nhặt đủ số lượng sau khi quét QR
        PS->>API: POST .../pick-tasks/{task_id}/complete (qty_picked == qty_to_pick)
        API->>UoW: pick_task='COMPLETED', outbound_item.picked_qty += qty_picked
    else Nhặt thiếu thực tế (Short-Pick - BR-13)
        PS->>API: POST .../pick-tasks/{task_id}/short-pick (qty_picked < qty_to_pick, reason)
        API->>SVC: report_short_pick(...)
        SVC->>UoW: BEGIN + Lock (bin_id, batch_id) FOR UPDATE
        Note over SVC,UoW: Giải phóng ngay diff = qty_to_pick - qty_picked từ qty_reserved về qty_available
        SVC->>UoW: UPDATE inventory_stocks SET qty_reserved -= diff
        SVC->>UoW: pick_task='SHORT_PICKED', APPEND 'SHORT_PICKED' + Alert HIGH + COMMIT
        UoW-->>BUS: Emit BIN_STOCK_UPDATED & ALERT_CREATED
    end

    %% Step 3: Pack & Dispatch + Sales Order Sync
    PS->>API: POST /api/v1/outbound-orders/{id}/pack -> status='PACKED'
    PS->>API: POST /api/v1/outbound-orders/{id}/dispatch
    API->>SVC: dispatch_order(id, actor)
    SVC->>UoW: BEGIN + Lock (bin_id ASC, batch_id ASC) FOR UPDATE
    SVC->>UoW: Trừ đồng thời qty_on_hand -= picked & qty_reserved -= picked
    SVC->>UoW: Hồi phục bin.status 'FULL' -> 'ACTIVE' nếu dưới ngưỡng (BR-05)
    SVC->>UoW: APPEND 'PICKED' & 'DISPATCHED' vào batch_events
    SVC->>UoW: UPDATE sales_order_items.shipped_qty & sales_orders.status = 'SHIPPED' (BR-13) + COMMIT
    UoW-->>BUS: Emit BIN_STOCK_UPDATED & BIN_STATUS_CHANGED
    API-->>PS: 200 OK (DISPATCHED)
```

---

### 3.3 Sequence 3: Quy trình Thu hồi Lô 2 Bước — Phong tỏa Tức thì (`RECALL_HOLD`) → Phê duyệt & Truy vết Tác động CTE (`UC-14`)

```mermaid
sequenceDiagram
    autonumber
    actor QC as QC_INSPECTOR
    actor WM as WAREHOUSE_MANAGER
    participant API as FastAPI TraceabilityRouter
    participant SVC as TraceabilityService (MOD-04)
    participant PORT as SqlTraceabilityQueryAdapter (CTE)
    participant UoW as SqlAlchemyUnitOfWork (PostgreSQL)
    participant BUS as PostCommitEventDispatcher (WS / Alerts)

    %% Step 1: Initiate Recall -> Immediate Quarantine Hold
    QC->>API: POST /api/v1/traceability/recalls (batch_id, severity='CRITICAL', reason)
    API->>SVC: initiate_recall(batch_id, payload, actor)
    SVC->>UoW: BEGIN ACID TRANSACTION
    SVC->>UoW: Kiểm tra chưa có recall OPEN/IN_PROGRESS cho batch_id
    SVC->>UoW: INSERT batch_recalls (status='OPEN', initiated_by=QC.id)
    SVC->>UoW: SELECT inventory_stocks WHERE batch_id=... ORDER BY bin_id ASC FOR UPDATE
    Note over SVC,UoW: BR-11: Chuyển NGAY 100% qty_available -> qty_quarantined trên mọi Bin
    SVC->>UoW: UPDATE inventory_stocks SET qty_quarantined += qty_available
    SVC->>UoW: APPEND batch_events ('RECALL_HOLD') + INSERT audit_logs
    SVC->>UoW: COMMIT
    UoW-->>BUS: Emit StockMutatedEvent (ngăn chặn mọi phân bổ FEFO mới tức thì)
    API-->>QC: 201 Created (recall_id, status='OPEN')

    %% Step 2: Maker-Checker Approve -> CTE Impact Lookup + RECALLED + 3D Blink
    WM->>API: POST /api/v1/traceability/recalls/{id}/approve
    API->>SVC: approve_recall(recall_id, actor)
    SVC->>SVC: Check BR-15 Maker-Checker (WM.id != initiated_by)
    SVC->>UoW: BEGIN ACID TRANSACTION
    SVC->>UoW: UPDATE batches SET status = 'RECALLED'
    SVC->>PORT: compute_recall_impacts(batch_id) via PostgreSQL CTE
    Note over PORT: Quét ngược (NCC, Inbound, QC) & xuôi (inventory_stocks, transfers, outbound_items, sales_orders)
    PORT-->>SVC: List[RecallImpactDTO]
    SVC->>UoW: INSERT batch_recall_impacts (BIN_STOCK, TRANSFER, OUTBOUND_ORDER, SALES_ORDER)
    SVC->>UoW: UPDATE batch_recalls SET status='IN_PROGRESS' (hoặc 'CONTAINED'), approved_by=WM.id
    SVC->>UoW: APPEND batch_events ('RECALLED') + INSERT audit_logs + Alert CRITICAL
    SVC->>UoW: COMMIT
    UoW-->>BUS: Emit BatchRecalledEvent
    BUS->>BUS: Push WS /ws/warehouse/{id} (BATCH_RECALLED_HIGHLIGHT -> nhấp nháy đỏ 3D)
    BUS->>BUS: Push WS /ws/alerts (ALERT_CREATED severity='CRITICAL')
    API-->>WM: 200 OK (Hồ sơ tác động thu hồi đầy đủ)
```

---

### 3.4 Sequence 4: Đồng bộ Bản sao số 3D Digital Twin qua WebSocket & Phục hồi Mất kết nối (`BR-16`, `RSK-02`, `RSK-08`)

```mermaid
sequenceDiagram
    autonumber
    actor User as Người dùng (3D Viewport)
    participant R3F as Three.js / R3F InstancedMesh
    participant ZS as Zustand (useDigitalTwinStore)
    participant TQ as TanStack Query
    participant WS as WS Client (wsClient.ts)
    participant BE as FastAPI & WS ConnectionManager

    %% Initial Load
    User->>TQ: Mở màn hình 3D Digital Twin (warehouse_id)
    TQ->>BE: GET /api/v1/digital-twin/warehouses/{id}/scene
    BE-->>TQ: 200 OK (topology, bins[], current_sequence=104)
    TQ->>ZS: hydrateScene(bins, lastSequence=104)
    ZS->>R3F: Render InstancedMesh (1-3 draw calls, >=50 FPS)

    %% Establish WebSocket
    WS->>BE: Connect WS /ws/warehouse/{id}?token=JWT
    BE-->>WS: 101 Switching Protocols (Connected)

    %% Normal Real-time Sync (Post-Commit)
    Note over BE: Một giao dịch Putaway/Dispatch/Recall vừa COMMIT (sequence=105)
    BE-->>WS: Push {"event_type": "BIN_STOCK_UPDATED", "sequence": 105, "payload": {...}}
    WS->>ZS: Kiểm tra event.sequence == lastSequence + 1 (105 == 104 + 1)
    ZS->>ZS: Cập nhật binMap[binId] & lastSequence = 105
    ZS->>R3F: Update instanceMatrix (scale.y) & instanceColor (<16ms)

    %% Network Drop & Reconnect Resync
    Note over WS,BE: Mất kết nối mạng tạm thời (Trong lúc đứt, DB đã COMMIT sequence 106, 107)
    WS-xBE: Connection Closed (code 1006)
    WS->>ZS: setConnectionStatus('RECONNECTING')
    WS->>WS: Exponential Backoff (1s -> 2s -> 4s...)
    WS->>BE: Reconnect WS /ws/warehouse/{id}?token=JWT
    BE-->>WS: Connected
    WS->>TQ: onopen -> queryClient.invalidateQueries(['digital-twin', 'scene', id])
    TQ->>BE: GET /api/v1/digital-twin/warehouses/{id}/scene
    BE-->>TQ: 200 OK (Snapshot mới nhất kèm current_sequence=107)
    TQ->>ZS: hydrateScene(bins, lastSequence=107)
    ZS->>R3F: Đồng bộ lại chính xác 100% trạng thái DB (0 lệch dữ liệu)
```

---

### 3.5 Sequence 5: Chạy Mô phỏng Tối ưu hóa → Xem trước 3D → Áp dụng An toàn qua Điều chuyển `MOD-09` (`UC-17`, `UC-19`, `BR-19`)

```mermaid
sequenceDiagram
    autonumber
    actor IC as INVENTORY_CONTROLLER
    actor WM as WAREHOUSE_MANAGER
    participant API as FastAPI OptimizationRouter (MOD-14)
    participant SOL as Pure Python Solver (Slotting / Rebalance)
    participant TRF as StockTransferService (MOD-09)
    participant UoW as SqlAlchemyUnitOfWork (PostgreSQL)
    participant WS as WS /ws/optimization/{run_id}

    %% Step 1: Read-only Simulation
    IC->>API: POST /api/v1/optimization/slotting (warehouse_id, weights)
    API->>UoW: INSERT optimization_runs (status='RUNNING') + Snapshot DTO bất biến
    API-->>WS: OPTIMIZATION_PROGRESS (30% - Đang tính toán...)
    API->>SOL: solve(immutable_snapshot)
    Note over SOL: Chạy tất định (tie-breaker bin_code ASC), verify BR-05/06/07, không đụng DB
    SOL-->>API: SlottingResultDTO (recommendations[], score_delta, distance_saved_m)
    API->>UoW: UPDATE optimization_runs (status='COMPLETED') + INSERT optimization_recommendations + COMMIT
    API-->>WS: OPTIMIZATION_COMPLETED
    API-->>IC: 200 OK (Xem bảng đề xuất & mũi tên mô phỏng trên 3D Digital Twin)

    %% Step 2: Safe Apply by Warehouse Manager
    WM->>API: POST /api/v1/optimization/runs/{run_id}/apply (recommendation_ids[])
    API->>UoW: BEGIN ACID TRANSACTION
    API->>TRF: create_rebalance_transfers(recommendations, actor=WM)
    TRF->>UoW: Kiểm tra lại snapshot hiện hành: BR-05 (capacity), BR-06 (zone), qty_available
    alt Tồn kho đã đổi làm Bin đích không còn chỗ
        TRF->>UoW: ROLLBACK
        API-->>WM: 409 OPTIMIZATION_STALE_SNAPSHOT (Yêu cầu chạy lại mô phỏng)
    else Hợp lệ 100%
        TRF->>UoW: INSERT stock_transfers (transfer_type='REBALANCE', status='DRAFT'/'APPROVED')
        API->>UoW: UPDATE optimization_recommendations (status='APPLIED', applied_transfer_id)
        API->>UoW: UPDATE optimization_runs (status='APPLIED') + INSERT audit_logs + COMMIT
        API-->>WM: 200 OK (Danh sách phiếu điều chuyển REBALANCE chuẩn bị thực thi)
    end
```

---

## 4. Năm Sơ đồ Máy Trạng thái & State Guards (`Rubric 4.2`)

Mọi chuyển đổi trạng thái dưới đây được đóng gói trong tầng Domain (`app/domain/states/`) theo **GoF State Pattern**. Mọi request vi phạm **State Guard** đều bị từ chối với HTTP `409 INVALID_STATE_TRANSITION` (hoặc `403` nếu vi phạm quyền/Maker-Checker).

### 4.1 State Machine 1: Vòng đời Lô hàng (`Batch.status`)

```mermaid
stateDiagram-v2
    [*] --> PENDING_QC : Receive (requires_qc=true)
    [*] --> RELEASED : Receive (requires_qc=false)

    PENDING_QC --> RELEASED : QC PASS / CONDITIONAL_PASS (passed_qty > 0)
    PENDING_QC --> QUARANTINED : QC FAIL (passed_qty == 0)
    PENDING_QC --> RECALLED : Recall Approved

    QUARANTINED --> RELEASED : QC Override (PASS/CONDITIONAL + BR-15)
    QUARANTINED --> RECALLED : Recall Approved
    QUARANTINED --> EXPIRED : Auto-Expire (expiry_date <= today)

    RELEASED --> QUARANTINED : QC Periodic Fail / Manual Quarantine
    RELEASED --> EXPIRED : Auto-Expire Guard (BR-10)
    RELEASED --> RECALLED : Recall Approved (BR-11)
    RELEASED --> DEPLETED : Stock reaches qty_on_hand == 0

    EXPIRED --> RECALLED : Recall Approved
    RECALLED --> [*] : Recall Closed (Disposed/Returned)
    DEPLETED --> [*]
```

| Chuyển trạng thái (`Batch`) | Điều kiện Guard (*State Guard*) | Hệ quả Tồn kho & Sự kiện (`batch_events`) |
| :--- | :--- | :--- |
| `PENDING_QC → RELEASED` | `qc_result IN ('PASS', 'CONDITIONAL_PASS')` và `passed_qty > 0` | Giải phóng `passed_qty` khỏi `qty_quarantined` sang `qty_available`; ghi `QC_PASSED` / `QC_CONDITIONAL`. |
| `QUARANTINED → RELEASED` | Chỉ qua `QC Override` (`WAREHOUSE_MANAGER`/`SUPER_ADMIN`), `overridden_by != inspector_id` (`BR-15`), `override_reason >= 10` ký tự | Giải phóng lượng đạt khỏi `qty_quarantined`; ghi `QC_OVERRIDDEN` + `audit_logs`. |
| `RELEASED → EXPIRED` | `expiry_date IS NOT NULL AND expiry_date <= CURRENT_DATE` (`BR-10`) | Chuyển 100% `qty_available` → `qty_quarantined`; ghi `QUARANTINED`; phát Alert `HIGH`. |
| `Any (trừ DEPLETED) → RECALLED` | Đã qua Bước 1 (`RECALL_HOLD`) & Bước 2 `approved_by != initiated_by` (`BR-11`, `BR-15`) | Khóa 100% `qty_available` → `qty_quarantined`; chạy CTE lưu `batch_recall_impacts`; ghi `RECALLED`; phát Alert `CRITICAL` & WS 3D Blink. |
| `RELEASED → DEPLETED` | `SUM(qty_on_hand) == 0` trên mọi Bin sau `Dispatch`/`Adjustment` | Không cho phân bổ xuất kho mới; giữ nguyên lịch sử bất biến. |

---

### 4.2 State Machine 2: Phiếu Nhập kho (`InboundOrder.status`)

```mermaid
stateDiagram-v2
    [*] --> DRAFT : Create Inbound Order
    DRAFT --> CONFIRMED : Confirm (BR-15 Maker-Checker)
    DRAFT --> CANCELLED : Cancel

    CONFIRMED --> RECEIVING : Partial Receive (BR-12)
    CONFIRMED --> QC_PENDING : Full Receive (requires_qc=true)
    CONFIRMED --> PUTAWAY : Full Receive (requires_qc=false)
    CONFIRMED --> CANCELLED : Cancel (qty_received == 0)

    RECEIVING --> QC_PENDING : Receive items requiring QC
    RECEIVING --> PUTAWAY : All items received & released

    QC_PENDING --> PUTAWAY : QC PASS / CONDITIONAL_PASS (accepted_qty > 0)
    QC_PENDING --> COMPLETED : QC FAIL 100% (no putaway needed)

    PUTAWAY --> COMPLETED : All accepted_qty placed in Storage Bins
    CANCELLED --> [*]
    COMPLETED --> [*]
```

| Chuyển trạng thái (`InboundOrder`) | Điều kiện Guard (*State Guard*) | Ngoại lệ nếu Vi phạm |
| :--- | :--- | :--- |
| `DRAFT → CONFIRMED` | Có ít nhất 1 `inbound_order_item` (`expected_qty > 0`); `approved_by != created_by` (`BR-15`) | `403 MAKER_CHECKER_VIOLATION` / `422 EMPTY_ITEMS` |
| `CONFIRMED/RECEIVING → Receive` | Quy ước `1 inbound_order_item = 1 batch` (nếu NCC giao nhiều lô thì tách nhiều dòng `inbound_order_items`); `total_received <= expected_qty * (1 + inbound_over_tolerance_pct)` (`BR-12`); Bin nhận là `STAGING` hoặc `QUARANTINE` (`BR-06`) | `422 OVER_RECEIPT_NOT_ALLOWED` / `409 STORAGE_INCOMPATIBILITY` |
| `QC_PENDING → PUTAWAY / COMPLETED` | **Tổng hợp trên TẤT CẢ `inbound_order_items`:** chỉ chuyển `PUTAWAY` khi mọi dòng cần QC đã có kết quả và tồn tại ít nhất 1 dòng có `accepted_qty > 0` chờ xếp kệ; chỉ chuyển `COMPLETED` từ `QC_PENDING` khi **toàn bộ** các dòng đều `FAIL` 100% (không có `accepted_qty > 0` và không còn dòng nào `PENDING_QC`). Một dòng `FAIL` đơn lẻ **không** được kết thúc toàn phiếu nếu dòng anh em vẫn còn hàng chờ QC hoặc chờ Putaway. | `409 INVALID_STATE_TRANSITION` |
| `PUTAWAY → COMPLETED` | **Tổng hợp trên TẤT CẢ `inbound_order_items`:** tổng lượng đã Putaway bằng tổng `accepted_qty` của toàn bộ các dòng trong phiếu và không còn dòng nào `PENDING_QC`; thỏa `BR-05`, `BR-06`, `BR-07` | `409 PUTAWAY_INCOMPLETE` / `409 BIN_CAPACITY_EXCEEDED` / `409 STORAGE_INCOMPATIBILITY` |
| `Any → CANCELLED` | Chỉ hợp lệ khi `status IN ('DRAFT', 'CONFIRMED')` và chưa có hàng thực nhận | `409 INVALID_STATE_TRANSITION` |

---

### 4.3 State Machine 3: Phiếu Xuất kho (`OutboundOrder.status`) & Tác vụ Nhặt hàng (`PickTask.status`)

```mermaid
stateDiagram-v2
    [*] --> DRAFT : Create Outbound Order
    DRAFT --> APPROVED : Approve (BR-15 Maker-Checker)
    DRAFT --> CANCELLED : Cancel

    APPROVED --> ALLOCATED : FEFO/FIFO Allocate (BR-09 FOR UPDATE)
    APPROVED --> CANCELLED : Cancel

    ALLOCATED --> PICKING : First PickTask Started
    ALLOCATED --> CANCELLED : Cancel & Release 100% qty_reserved (BR-13)

    PICKING --> PACKED : All PickTasks COMPLETED or SHORT_PICKED
    PACKED --> DISPATCHED : Deduct on_hand & reserved + Sync SalesOrder (BR-13)

    DISPATCHED --> [*]
    CANCELLED --> [*]
```

*Trạng thái con của `PickTask`:* `PENDING` → `IN_PROGRESS` → `COMPLETED` (hoặc `SHORT_PICKED` nếu thiếu hàng thực tế, giải phóng ngay `qty_to_pick - qty_picked` từ `qty_reserved` về `qty_available`); hủy từ `PENDING` → `CANCELLED` khi đơn xuất bị hủy.

| Chuyển trạng thái (`OutboundOrder` / `PickTask`) | Điều kiện Guard (*State Guard*) | Hệ quả & Ngoại lệ |
| :--- | :--- | :--- |
| `DRAFT → APPROVED` | `approved_by != requested_by` (`BR-15`) | `403 MAKER_CHECKER_VIOLATION` |
| `APPROVED → ALLOCATED` | Đủ 100% tồn khả dụng từ lô `RELEASED` & chưa hết hạn (`BR-09`, `BR-10`); khóa `(bin_id, batch_id)` tăng dần (`BR-02`) | `409 INVENTORY_INSUFFICIENT_STOCK` (rollback toàn bộ) |
| `ALLOCATED → CANCELLED` | Chưa phát sinh `DISPATCHED`; giải phóng 100% `qty_reserved` (`BR-13`), hủy toàn bộ `pick_tasks` mở | Ghi `RELEASED` vào `batch_events` |
| `PickTask: IN_PROGRESS → COMPLETED` | Khớp QR `batch_code` & `bin_code`, `qty_picked == qty_to_pick` | `400 QR_TOKEN_INVALID` |
| `PickTask: IN_PROGRESS → SHORT_PICKED` | `0 <= qty_picked < qty_to_pick` kèm lý do bắt buộc | Giải phóng ngay phần thiếu về `qty_available`, tạo Alert `HIGH` |
| `PICKING → PACKED → DISPATCHED` | **Không còn** `pick_task` ở trạng thái `PENDING` hoặc `IN_PROGRESS` | `409 PICK_TASKS_INCOMPLETE`; khi `DISPATCHED` đồng bộ `sales_orders.status = 'SHIPPED'` |

---

### 4.4 State Machine 4: Lệnh Điều chuyển (`StockTransfer.status`)

```mermaid
stateDiagram-v2
    [*] --> DRAFT : Create Transfer (INTRA / INTER / REBALANCE)
    DRAFT --> APPROVED : Approve & Reserve Source + Check Dest (BR-05,06,07,15)
    DRAFT --> CANCELLED : Cancel

    APPROVED --> IN_TRANSIT : Dispatch from Source Bin (TRANSFER_OUT)
    APPROVED --> CANCELLED : Cancel & Release qty_reserved (BR-13)

    IN_TRANSIT --> COMPLETED : Receive at Dest (0 <= received_qty <= quantity, BR-14)
    COMPLETED --> [*]
    CANCELLED --> [*]
```

| Chuyển trạng thái (`StockTransfer`) | Điều kiện Guard (*State Guard*) | Hệ quả & Ngoại lệ |
| :--- | :--- | :--- |
| `DRAFT → APPROVED` | `approved_by != requested_by` (`BR-15`); nguồn có `qty_available >= quantity`; đích thỏa `BR-05`, `BR-06`, `BR-07` | Tăng `qty_reserved` ở nguồn; `409` nếu thiếu tồn/quá tải đích |
| `APPROVED → CANCELLED` | Hoàn trả 100% `qty_reserved` ở nguồn về `qty_available` (`BR-13`) | Ghi `RELEASED` vào `batch_events` |
| `IN_TRANSIT → COMPLETED` | Khóa đồng thời nguồn và đích theo `(bin_id ASC, batch_id ASC)` (`BR-02`); `0 <= received_qty <= quantity` | Trừ nguồn `quantity`, cộng đích `received_qty`; nếu thiếu ghi biến động sai lệch + Alert `HIGH` (`BR-14`) |

---

### 4.5 State Machine 5: Phiếu Kiểm định QC (`QualityInspection`) & Hồ sơ Thu hồi (`BatchRecall`)

```mermaid
stateDiagram-v2
    state "QualityInspection.result" as QI {
        [*] --> PENDING : Created on Inbound/Transfer/Periodic
        PENDING --> PASS : passed_qty == inspected_qty
        PENDING --> CONDITIONAL_PASS : passed_qty > 0 AND failed_qty > 0
        PENDING --> FAIL : passed_qty == 0
        FAIL --> PASS : QC Override (BR-08, BR-15)
        FAIL --> CONDITIONAL_PASS : QC Override (BR-08, BR-15)
        CONDITIONAL_PASS --> PASS : QC Override (BR-08, BR-15)
        PASS --> FAIL : Reverse QC Override (BR-08, BR-15 + Immediate Quarantine)
        PASS --> CONDITIONAL_PASS : Reverse QC Override (BR-08, BR-15 + Partial Quarantine)
    }

    state "BatchRecall.status" as BR {
        [*] --> OPEN : Step 1 Initiate (Immediate RECALL_HOLD)
        OPEN --> IN_PROGRESS : Step 2 Approve (Has downstream Transfer/Outbound impacts)
        OPEN --> CONTAINED : Step 2 Approve (100% stock still in Warehouse)
        IN_PROGRESS --> CONTAINED : Downstream lots retrieved/quarantined
        CONTAINED --> CLOSED : Step 3 Close Recall (closed_at)
        IN_PROGRESS --> CLOSED : Step 3 Close Recall (closed_at)
    }
```

| Thực thể & Chuyển đổi | Điều kiện Guard (*State Guard*) | Ngoại lệ nếu Vi phạm |
| :--- | :--- | :--- |
| `QualityInspection: PENDING → Submit` | `passed_qty + failed_qty == inspected_qty` và `inspected_qty > 0` (`BR-08`) | `422 QC_QUANTITY_MISMATCH` |
| `QualityInspection: Override` (`FAIL/CONDITIONAL → PASS` & Reverse `PASS → FAIL/CONDITIONAL_PASS`) | Chỉ `WAREHOUSE_MANAGER` (`A`) hoặc `SUPER_ADMIN` (`X`) gọi `POST /qc-inspections/{id}/override`; `overridden_by != inspector_id` (trừ `SUPER_ADMIN`); `len(override_reason) >= 10`. **Lưu ý Reverse Override (`PASS → FAIL/CONDITIONAL_PASS`):** nếu lô hàng đã được Putaway lên kệ lưu trữ, lệnh Override lập tức khóa giữ (`QUARANTINED` hold chuyển `qty_available` → `qty_quarantined`), ghi `QC_OVERRIDDEN` + `QUARANTINED` và phát cảnh báo cách ly `HIGH` (`MOD-16`). | `403 MAKER_CHECKER_VIOLATION` / `422 VALIDATION_ERROR` |
| `BatchRecall: OPEN → Approve` | `approved_by != initiated_by` (`BR-15`); thực thi CTE truy vết vào `batch_recall_impacts` (`BR-11`) | `403 MAKER_CHECKER_VIOLATION` |
| `BatchRecall: → CLOSED` | Đã qua bước `Approve` (`IN_PROGRESS` hoặc `CONTAINED`), chỉ `WAREHOUSE_MANAGER` / `SUPER_ADMIN` | `409 INVALID_STATE_TRANSITION` |
