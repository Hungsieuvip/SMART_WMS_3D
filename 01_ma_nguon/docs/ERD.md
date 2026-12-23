# SƠ ĐỒ THỰC THỂ LIÊN KẾT (ENTITY RELATIONSHIP DIAGRAM – ERD)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc Lô hàng tích hợp 3D Digital Twin  
**Phiên bản tài liệu:** 1.0 (Theo `SPEC.md` Rev 1.1 & `DATABASE_DESIGN.md`)  
**Phạm vi:** Đầy đủ **36 bảng (Entities)** chia thành 5 phân vùng miền nghiệp vụ + 1 sơ đồ cầu nối tổng thể (*Cross-Domain Master Bridge*)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  

---

## 1. Quy ước Ký hiệu ERD (Mermaid Crow's Foot Notation)

Tài liệu tuân thủ chuẩn ký hiệu chân quạ (**Crow's Foot**) theo hướng dẫn `HuongdanXDHTTTQLv1_1` và `Checklist_BTL_HTTTQL_v2026`:

| Ký hiệu Mermaid | Ý nghĩa Lực lượng (Cardinality) | Diễn giải Nghiệp vụ |
| :--- | :--- | :--- |
| `\|\|--\|\|` | **1 – 1** (*One-to-One*) | Một bản ghi A tương ứng đúng một bản ghi B |
| `\|\|--o\|` | **1 – 0..1** (*Zero or One*) | Một bản ghi A có thể liên kết tối đa một bản ghi B |
| `\|\|--o{` | **1 – 0..N** (*Zero or Many*) | Một bản ghi A có thể có 0 hoặc nhiều bản ghi con B |
| `\|\|--\|{` | **1 – 1..N** (*One or Many*) | Một bản ghi A bắt buộc có ít nhất 1 bản ghi con B |
| `PK` / `FK` / `UK` | *Primary Key* / *Foreign Key* / *Unique Key* | Khóa chính, khóa ngoại, khóa duy nhất |

---

## 2. Sơ đồ ERD Theo 5 Phân vùng Miền Nghiệp vụ (Domain Sub-Diagrams)

### 2.1 Nhóm A: Định danh & Phân quyền RBAC (*Identity & RBAC* — 6 bảng)
Bao gồm: `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, `refresh_tokens`.

```mermaid
erDiagram
    users {
        uuid id PK
        varchar username UK
        varchar email UK
        varchar password_hash
        varchar full_name
        varchar phone
        int token_version
        boolean is_active
        timestamptz last_login_at
        timestamptz created_at
        timestamptz updated_at
    }

    roles {
        uuid id PK
        varchar code UK
        varchar name
        text description
        boolean is_system
        timestamptz created_at
    }

    permissions {
        uuid id PK
        varchar code UK
        varchar module_id
        varchar action
        text description
    }

    user_roles {
        uuid user_id PK,FK
        uuid role_id PK,FK
        uuid assigned_by FK
        timestamptz assigned_at
    }

    role_permissions {
        uuid role_id PK,FK
        uuid permission_id PK,FK
        timestamptz granted_at
    }

    refresh_tokens {
        uuid id PK
        uuid user_id FK
        varchar token_hash UK
        timestamptz expires_at
        timestamptz revoked_at
        varchar device_info
        timestamptz created_at
    }

    users ||--o{ user_roles : "duoc gan (has)"
    roles ||--o{ user_roles : "gan cho (assigned to)"
    users o|--o{ user_roles : "assigned_by"
    roles ||--o{ role_permissions : "so huu (grants)"
    permissions ||--o{ role_permissions : "thuoc ve (included in)"
    users ||--o{ refresh_tokens : "quan ly phien (owns)"
```

---

### 2.2 Nhóm B: Dữ liệu Chủ & Cấu trúc Kho 3D 4 Cấp (*Master Data & 3D Topology* — 8 bảng)
Bao gồm: `suppliers`, `product_categories`, `products`, `warehouses`, `warehouse_zones`, `warehouse_racks`, `warehouse_levels`, `warehouse_bins`.

```mermaid
erDiagram
    suppliers {
        uuid id PK
        varchar code UK
        varchar name
        varchar tax_code
        varchar contact_name
        varchar phone
        varchar email
        text address
        numeric rating
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    product_categories {
        uuid id PK
        varchar code UK
        varchar name
        uuid parent_id FK
        boolean requires_qc
        boolean requires_expiry
        varchar storage_requirement
        timestamptz created_at
    }

    products {
        uuid id PK
        varchar sku UK
        varchar barcode UK
        varchar name
        uuid category_id FK
        uuid default_supplier_id FK
        varchar uom
        numeric unit_weight_kg
        numeric unit_volume_m3
        varchar storage_type
        int lead_time_days
        numeric safety_stock
        numeric min_stock_level
        numeric reorder_point
        char abc_class
        varchar tracking_strategy
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    warehouses {
        uuid id PK
        varchar code UK
        varchar name
        text address
        numeric total_area_m2
        numeric floor_width_m
        numeric floor_depth_m
        numeric ceiling_height_m
        numeric inbound_dock_x
        numeric inbound_dock_z
        numeric outbound_dock_x
        numeric outbound_dock_z
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    warehouse_zones {
        uuid id PK
        uuid warehouse_id FK
        varchar code
        varchar name
        varchar zone_type
        numeric temp_min_c
        numeric temp_max_c
        numeric pos_x
        numeric pos_z
        numeric width_m
        numeric depth_m
        varchar color_hex
        boolean is_active
    }

    warehouse_racks {
        uuid id PK
        uuid zone_id FK
        varchar code
        varchar aisle_code
        numeric pos_x
        numeric pos_y
        numeric pos_z
        numeric rotation_y_deg
        numeric width_m
        numeric depth_m
        numeric height_m
        numeric max_load_kg
        boolean is_active
    }

    warehouse_levels {
        uuid id PK
        uuid rack_id FK
        int level_number
        varchar code
        numeric elevation_y_m
        numeric level_height_m
        numeric max_load_kg
        boolean is_ergonomic_zone
    }

    warehouse_bins {
        uuid id PK
        uuid level_id FK
        uuid warehouse_id FK
        varchar code UK
        varchar bin_type
        varchar status
        numeric pos_x
        numeric pos_y
        numeric pos_z
        numeric width_m
        numeric height_m
        numeric depth_m
        numeric max_weight_kg
        numeric max_volume_m3
        boolean allow_mixed_batches
        timestamptz created_at
        timestamptz updated_at
    }

    product_categories o|--o{ product_categories : "danh muc cha-con (parent)"
    product_categories ||--o{ products : "phan loai (categorizes)"
    suppliers o|--o{ products : "cung ung mac dinh (default)"
    warehouses ||--o{ warehouse_zones : "chua (contains)"
    warehouse_zones ||--o{ warehouse_racks : "bo tri (holds)"
    warehouse_racks ||--o{ warehouse_levels : "chia tang (has)"
    warehouse_levels ||--o{ warehouse_bins : "chua o ke (contains)"
    warehouses ||--o{ warehouse_bins : "denorm_warehouse_id (scoped)"
```

---

### 2.3 Nhóm C: Lô hàng, Truy xuất Nguồn gốc, Tồn kho & Điều chỉnh (*Batch, Traceability, Inventory & Adjustments* — 6 bảng)
Bao gồm: `batches`, `batch_events`, `inventory_stocks`, `inventory_adjustments`, `batch_recalls`, `batch_recall_impacts`.

```mermaid
erDiagram
    batches {
        uuid id PK
        varchar batch_code UK
        uuid product_id FK
        uuid supplier_id FK
        varchar supplier_lot_code
        varchar qr_token UK
        date manufactured_date
        date expiry_date
        timestamptz received_at
        numeric unit_cost
        numeric initial_qty
        varchar qc_status
        varchar status
        text notes
        uuid created_by FK
        timestamptz created_at
        timestamptz updated_at
    }

    batch_events {
        uuid id PK
        bigint sequence_no UK
        uuid batch_id FK
        varchar event_type
        uuid from_bin_id FK
        uuid to_bin_id FK
        numeric quantity_delta
        varchar reference_type
        uuid reference_id
        uuid actor_id FK
        jsonb metadata
        timestamptz occurred_at
    }

    inventory_stocks {
        uuid id PK
        uuid warehouse_id FK
        uuid bin_id FK
        uuid product_id FK
        uuid batch_id FK
        numeric qty_on_hand
        numeric qty_reserved
        numeric qty_quarantined
        timestamptz last_movement_at
        timestamptz updated_at
    }

    inventory_adjustments {
        uuid id PK
        varchar adjustment_code UK
        uuid warehouse_id FK
        uuid bin_id FK
        uuid batch_id FK
        uuid product_id FK
        varchar adjustment_type
        numeric system_qty
        numeric counted_qty
        numeric delta_qty
        text reason
        varchar status
        uuid requested_by FK
        uuid approved_by FK
        timestamptz approved_at
        timestamptz created_at
    }

    batch_recalls {
        uuid id PK
        varchar recall_code UK
        uuid batch_id FK
        varchar severity
        text reason
        varchar status
        uuid initiated_by FK
        uuid approved_by FK
        timestamptz initiated_at
        timestamptz closed_at
    }

    batch_recall_impacts {
        uuid id PK
        uuid recall_id FK
        varchar impact_type
        uuid reference_id
        uuid bin_id FK
        numeric affected_qty
        varchar action_taken
        timestamptz recorded_at
    }

    batches ||--o{ batch_events : "ghi so cai (append-only)"
    batches ||--o{ inventory_stocks : "ton tai bin (stocked in)"
    batches ||--o{ inventory_adjustments : "kiem ke (adjusted)"
    batches ||--o{ batch_recalls : "thu hoi (recalled)"
    batch_recalls ||--o{ batch_recall_impacts : "pham vi anh huong (impacts)"
```

---

### 2.4 Nhóm D: Vận hành Kho, Đơn hàng & Kiểm soát Chất lượng (*Warehouse Operations & QC* — 10 bảng)
Bao gồm: `inbound_orders`, `inbound_order_items`, `sales_orders`, `sales_order_items`, `outbound_orders`, `outbound_order_items`, `pick_tasks`, `stock_transfers`, `stock_transfer_items`, `quality_inspections`.

```mermaid
erDiagram
    inbound_orders {
        uuid id PK
        varchar order_code UK
        uuid warehouse_id FK
        uuid supplier_id FK
        varchar status
        date expected_date
        timestamptz received_at
        numeric total_amount
        text notes
        uuid created_by FK
        uuid approved_by FK
        timestamptz created_at
        timestamptz updated_at
    }

    inbound_order_items {
        uuid id PK
        uuid inbound_order_id FK
        uuid product_id FK
        numeric expected_qty
        numeric received_qty
        numeric accepted_qty
        numeric rejected_qty
        numeric unit_price
        uuid batch_id FK
        uuid target_bin_id FK
    }

    sales_orders {
        uuid id PK
        varchar order_code UK
        varchar customer_name
        varchar customer_code
        varchar customer_phone
        text shipping_address
        uuid warehouse_id FK
        varchar priority
        varchar status
        timestamptz order_date
        date due_date
        numeric total_amount
        uuid created_by FK
        timestamptz created_at
        timestamptz updated_at
    }

    sales_order_items {
        uuid id PK
        uuid sales_order_id FK
        uuid product_id FK
        numeric ordered_qty
        numeric allocated_qty
        numeric shipped_qty
        numeric unit_price
    }

    outbound_orders {
        uuid id PK
        varchar order_code UK
        uuid warehouse_id FK
        uuid sales_order_id FK
        varchar picking_strategy
        varchar status
        uuid requested_by FK
        uuid approved_by FK
        timestamptz dispatched_at
        text notes
        timestamptz created_at
        timestamptz updated_at
    }

    outbound_order_items {
        uuid id PK
        uuid outbound_order_id FK
        uuid sales_order_item_id FK
        uuid product_id FK
        uuid batch_id FK
        numeric requested_qty
        numeric allocated_qty
        numeric picked_qty
        numeric unit_price
    }

    pick_tasks {
        uuid id PK
        varchar task_code UK
        uuid outbound_order_id FK
        uuid outbound_item_id FK
        uuid bin_id FK
        uuid batch_id FK
        int sequence_order
        numeric qty_to_pick
        numeric qty_picked
        uuid assigned_to FK
        varchar status
        timestamptz started_at
        timestamptz completed_at
    }

    stock_transfers {
        uuid id PK
        varchar transfer_code UK
        uuid source_warehouse_id FK
        uuid dest_warehouse_id FK
        varchar transfer_type
        varchar status
        text reason
        uuid requested_by FK
        uuid approved_by FK
        uuid executed_by FK
        timestamptz created_at
        timestamptz completed_at
    }

    stock_transfer_items {
        uuid id PK
        uuid transfer_id FK
        uuid product_id FK
        uuid batch_id FK
        uuid from_bin_id FK
        uuid to_bin_id FK
        numeric quantity
        numeric received_qty
    }

    quality_inspections {
        uuid id PK
        varchar inspection_code UK
        uuid batch_id FK
        uuid warehouse_id FK
        uuid bin_id FK
        varchar reference_type
        uuid reference_id
        numeric inspected_qty
        numeric passed_qty
        numeric failed_qty
        varchar result
        jsonb checklist_json
        text notes
        uuid inspector_id FK
        uuid overridden_by FK
        text override_reason
        timestamptz overridden_at
        timestamptz inspected_at
    }

    inbound_orders ||--|{ inbound_order_items : "chi tiet nhap (lines)"
    sales_orders ||--|{ sales_order_items : "chi tiet don ban (lines)"
    sales_orders o|--o{ outbound_orders : "sinh phieu xuat (fulfills)"
    sales_order_items o|--o{ outbound_order_items : "dong bo giao (tracks)"
    outbound_orders ||--|{ outbound_order_items : "chi tiet xuat (lines)"
    outbound_orders ||--o{ pick_tasks : "sinh tac vu nhat (creates)"
    outbound_order_items ||--o{ pick_tasks : "phan bo theo bin (splits)"
    stock_transfers ||--|{ stock_transfer_items : "chi tiet dieu chuyen (lines)"
```

---

### 2.5 Nhóm E: Tối ưu Thông minh, Cảnh báo, Kiểm toán & Cấu hình (*Intelligence, Alerts, Audit & Config* — 6 bảng)
Bao gồm: `alerts`, `alert_deliveries`, `optimization_runs`, `optimization_recommendations`, `audit_logs`, `system_settings`.

```mermaid
erDiagram
    alerts {
        uuid id PK
        varchar alert_code UK
        varchar alert_type
        varchar severity
        uuid warehouse_id FK
        uuid bin_id FK
        uuid product_id FK
        uuid batch_id FK
        varchar title
        text message
        varchar status
        varchar target_role_code
        timestamptz created_at
        timestamptz resolved_at
    }

    alert_deliveries {
        uuid alert_id PK,FK
        uuid user_id PK,FK
        boolean is_read
        timestamptz read_at
        timestamptz acknowledged_at
    }

    optimization_runs {
        uuid id PK
        varchar run_code UK
        uuid warehouse_id FK
        varchar algorithm_type
        varchar status
        jsonb input_params
        jsonb summary_metrics
        uuid triggered_by FK
        timestamptz started_at
        timestamptz completed_at
    }

    optimization_recommendations {
        uuid id PK
        uuid run_id FK
        varchar recommendation_type
        uuid product_id FK
        uuid batch_id FK
        uuid from_bin_id FK
        uuid to_bin_id FK
        numeric quantity
        numeric score_delta
        text rationale
        jsonb payload
        varchar approval_status
        uuid applied_transfer_id FK
    }

    audit_logs {
        uuid id PK
        bigint sequence_no UK
        uuid actor_id FK
        varchar actor_role
        varchar action
        varchar entity_type
        varchar entity_id
        jsonb old_values
        jsonb new_values
        varchar ip_address
        varchar request_id
        timestamptz created_at
    }

    system_settings {
        varchar key PK
        jsonb value
        varchar category
        text description
        boolean is_sensitive
        uuid updated_by FK
        timestamptz updated_at
    }

    alerts ||--o{ alert_deliveries : "phan phoi toi (delivered to)"
    optimization_runs ||--o{ optimization_recommendations : "de xuat (produces)"
```

---

## 3. Sơ đồ Cầu nối Liên miền Tổng thể (*Cross-Domain Master Bridge* — 36 bảng)

Sơ đồ dưới đây thể hiện bức tranh liên kết toàn cục qua khóa ngoại giữa **5 Nhóm Thực thể (Group A–E)**, minh họa cách dữ liệu Master & Topology (Group B) liên kết vào Tồn kho/Lô hàng (Group C), Vận hành (Group D), Phân quyền (Group A) và Trí tuệ/Kiểm toán (Group E):

```mermaid
erDiagram
    %% Group A (Identity)
    users ||--o{ user_roles : "N-N"
    roles ||--o{ user_roles : "N-N"
    roles ||--o{ role_permissions : "N-N"
    permissions ||--o{ role_permissions : "N-N"
    users ||--o{ refresh_tokens : "1-N"

    %% Group B (Master & 3D Topology)
    product_categories o|--o{ product_categories : "tree"
    product_categories ||--o{ products : "1-N"
    suppliers ||--o{ products : "1-N"
    warehouses ||--o{ warehouse_zones : "1-N"
    warehouse_zones ||--o{ warehouse_racks : "1-N"
    warehouse_racks ||--o{ warehouse_levels : "1-N"
    warehouse_levels ||--o{ warehouse_bins : "1-N"
    warehouses ||--o{ warehouse_bins : "denorm_1-N"

    %% Group B <-> Group C (Batch & Inventory)
    products ||--o{ batches : "1-N"
    suppliers ||--o{ batches : "1-N"
    users ||--o{ batches : "created_by"
    batches ||--o{ batch_events : "1-N"
    warehouse_bins o|--o{ batch_events : "from_to_bin"
    users ||--o{ batch_events : "actor"
    warehouse_bins ||--o{ inventory_stocks : "N-N_bin"
    batches ||--o{ inventory_stocks : "N-N_batch"
    warehouses ||--o{ inventory_stocks : "denorm"
    products ||--o{ inventory_stocks : "denorm"
    warehouse_bins ||--o{ inventory_adjustments : "1-N"
    batches ||--o{ inventory_adjustments : "1-N"
    users ||--o{ inventory_adjustments : "maker_checker"
    batches ||--o{ batch_recalls : "1-N"
    batch_recalls ||--o{ batch_recall_impacts : "1-N"
    warehouse_bins o|--o{ batch_recall_impacts : "bin"

    %% Group B/C <-> Group D (Operations & QC)
    warehouses ||--o{ inbound_orders : "1-N"
    suppliers ||--o{ inbound_orders : "1-N"
    inbound_orders ||--|{ inbound_order_items : "1-N"
    products ||--o{ inbound_order_items : "1-N"
    batches o|--o{ inbound_order_items : "1-1_0..1"
    warehouse_bins o|--o{ inbound_order_items : "target_bin"

    warehouses ||--o{ sales_orders : "1-N"
    sales_orders ||--|{ sales_order_items : "1-N"
    products ||--o{ sales_order_items : "1-N"

    warehouses ||--o{ outbound_orders : "1-N"
    sales_orders o|--o{ outbound_orders : "0..1-N"
    outbound_orders ||--|{ outbound_order_items : "1-N"
    sales_order_items o|--o{ outbound_order_items : "0..1-N"
    products ||--o{ outbound_order_items : "1-N"
    batches o|--o{ outbound_order_items : "optional_batch"
    outbound_orders ||--o{ pick_tasks : "1-N"
    outbound_order_items ||--o{ pick_tasks : "1-N"
    warehouse_bins ||--o{ pick_tasks : "1-N"
    batches ||--o{ pick_tasks : "1-N"
    users o|--o{ pick_tasks : "assigned_to"

    warehouses ||--o{ stock_transfers : "src_dest"
    stock_transfers ||--|{ stock_transfer_items : "1-N"
    products ||--o{ stock_transfer_items : "1-N"
    batches ||--o{ stock_transfer_items : "1-N"
    warehouse_bins ||--o{ stock_transfer_items : "from_to_bin"

    batches ||--o{ quality_inspections : "1-N"
    warehouses ||--o{ quality_inspections : "1-N"
    warehouse_bins o|--o{ quality_inspections : "bin"
    users ||--o{ quality_inspections : "inspector_override"

    %% Group E (Intelligence, Alerts, Audit, Settings)
    warehouses o|--o{ alerts : "scope"
    warehouse_bins o|--o{ alerts : "scope"
    products o|--o{ alerts : "scope"
    batches o|--o{ alerts : "scope"
    alerts ||--o{ alert_deliveries : "N-N"
    users ||--o{ alert_deliveries : "N-N"

    warehouses ||--o{ optimization_runs : "1-N"
    users ||--o{ optimization_runs : "triggered_by"
    optimization_runs ||--o{ optimization_recommendations : "1-N"
    products o|--o{ optimization_recommendations : "scope"
    batches o|--o{ optimization_recommendations : "scope"
    warehouse_bins o|--o{ optimization_recommendations : "from_to_bin"
    stock_transfers o|--o| optimization_recommendations : "applied_transfer"

    users o|--o{ audit_logs : "actor"
    users o|--o{ system_settings : "updated_by"
```

---

## 4. Danh mục Phân tích Quan hệ Chi tiết (`1–1`, `1–N`, `N–N`)

Theo yêu cầu của **`HuongdanXDHTTTQLv1_1`** và **`Checklist_BTL_HTTTQL_v2026`** (*bắt buộc có `>= 3` quan hệ `n–n` giải thích rõ thuộc tính lịch sử/dữ liệu trên thực thể liên kết*), bảng dưới đây liệt kê và giải thích chi tiết toàn bộ các quan hệ cốt lõi:

### 4.1 Quan hệ Một – Một / Tùy chọn `1–0..1` (*One-to-One / Optional Single*)

| Cặp Thực thể | Khóa liên kết | Ý nghĩa Nghiệp vụ |
| :--- | :--- | :--- |
| `optimization_recommendations` ↔ `stock_transfers` | `applied_transfer_id` (`FK -> stock_transfers.id`, `0..1`) | Mỗi đề xuất tái cân bằng (`REBALANCE_MOVE`) khi được Quản lý nhấn `Apply` (`BR-19`) sẽ sinh ra tối đa **01** lệnh điều chuyển tương ứng để theo dõi trạng thái thực thi ngoài hiện trường. |
| `inbound_order_items` ↔ `batches` | `batch_id` (`FK -> batches.id`, `0..1`) | Khi hàng của một dòng phiếu nhập được tiếp nhận vào kho (`UC-06`), hệ thống tạo lô hàng tương ứng và gắn liên kết 1–1 về dòng phiếu nhập gốc để truy xuất ngược chi phí nhập và nhà cung cấp. |

### 4.2 Quan hệ Một – Nhiều `1–N` (*One-to-Many* & Phân cấp Đệ quy)

| Cha (`1`) → Con (`N`) | Khóa ngoại | Chính sách `ON DELETE` & Ý nghĩa |
| :--- | :--- | :--- |
| `product_categories` → `product_categories` | `parent_id` | Quan hệ đệ quy (*Self-Referencing*) xây dựng cây danh mục đa cấp; `RESTRICT` cấm xóa danh mục đang có danh mục con. |
| `warehouses` → `warehouse_zones` → `warehouse_racks` → `warehouse_levels` → `warehouse_bins` | `warehouse_id`, `zone_id`, `rack_id`, `level_id` | Cây cấu trúc kho vật lý 4 cấp chuẩn `MOD-05` phục vụ 3D Digital Twin; áp dụng `RESTRICT` bảo vệ toàn vẹn cấu trúc (`BR-24`). |
| `products` / `suppliers` → `batches` | `product_id`, `supplier_id` | Mỗi SKU hoặc Nhà cung cấp phát sinh nhiều lô hàng theo thời gian (`RESTRICT`). |
| `batches` → `batch_events` | `batch_id` | Mỗi lô hàng có chuỗi sự kiện bất biến theo thứ tự `sequence_no` (`BR-03`). |
| `inbound_orders` → `inbound_order_items` | `inbound_order_id` | Chứng từ Master–Detail nhập kho (`CASCADE` khi xóa bản nháp). |
| `sales_orders` → `sales_order_items` | `sales_order_id` | Chứng từ Master–Detail đơn bán hàng. |
| `outbound_orders` → `outbound_order_items` → `pick_tasks` | `outbound_order_id`, `outbound_item_id` | Một dòng xuất kho có thể tách thành nhiều `pick_tasks` trên nhiều Bin/Batch khác nhau theo thuật toán FEFO (`BR-09`). |
| `stock_transfers` → `stock_transfer_items` | `transfer_id` | Chứng từ Master–Detail điều chuyển kho. |
| `batches` → `quality_inspections` / `batch_recalls` | `batch_id` | Một lô có thể qua nhiều lần kiểm tra QC (`INBOUND`, `TRANSFER`, `PERIODIC`) và hồ sơ thu hồi. |
| `optimization_runs` → `optimization_recommendations` | `run_id` | Một lần chạy thuật toán (`MOD-14`) sinh ra nhiều dòng đề xuất (`SLOTTING`, `PICK_STEP`, `REBALANCE`, `RISK`). |

### 4.3 Quan hệ Nhiều – Nhiều `N–N` với Thực thể Liên kết Có Thuộc tính (*Associative Entities with Payload/Historical Attributes*)

Hệ thống có **8 bảng liên kết `N–N`** được chuẩn hóa 3NF với đầy đủ khóa ngoại và **các thuộc tính nghiệp vụ/lịch sử phát sinh riêng trên mối quan hệ** (không thể đặt ở hai bảng cha đơn lẻ):

| STT | Cặp Thực thể Gốc (`N–N`) | Bảng Liên kết (*Associative Table*) | Khóa chính / Khóa duy nhất | Thuộc tính Lịch sử & Nghiệp vụ trên Liên kết (*Payload Attributes*) |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `roles` ↔ `permissions` | **`role_permissions`** | `PK(role_id, permission_id)` | • `granted_at`: Ghi nhận thời điểm quyền được cấp vào vai trò để phục vụ kiểm toán RBAC. |
| 2 | `users` ↔ `roles` | **`user_roles`** | `PK(user_id, role_id)` | • `assigned_by`: ID quản trị viên thực hiện gán vai trò.<br>• `assigned_at`: Thời điểm gán vai trò (lịch sử phân quyền người dùng). |
| 3 | `warehouse_bins` ↔ `batches` | **`inventory_stocks`** | `PK(id)`, `UNIQUE(bin_id, batch_id)` | Một Bin có thể chứa nhiều Batch (khi `allow_mixed_batches = true`) và một Batch có thể nằm rải rác ở nhiều Bin (do *Split Putaway* hoặc *Transfer*). Bảng liên kết lưu trạng thái tồn 3 thành phần (`qty_on_hand`, `qty_reserved`, `qty_quarantined`), `last_movement_at`, `updated_at`, kèm thuộc tính phi chuẩn hóa có kiểm soát (`warehouse_id`, `product_id`). |
| 4 | `inbound_orders` ↔ `products` | **`inbound_order_items`** | `PK(id)` (`inbound_order_id`, `product_id`) | Lưu lượng hàng theo từng vòng đời nhập trên dòng chứng từ: `expected_qty`, `received_qty`, `accepted_qty`, `rejected_qty`, `unit_price` (giá nhập tại thời điểm đặt để không bị biến động khi giá danh mục đổi), `batch_id`, `target_bin_id`. |
| 5 | `outbound_orders` ↔ `products` | **`outbound_order_items`** | `PK(id)` (`outbound_order_id`, `product_id`) | Lưu thông số thực thi xuất theo từng đơn: `requested_qty`, `allocated_qty`, `picked_qty`, `unit_price`, tham chiếu `sales_order_item_id` và `batch_id`. |
| 6 | `stock_transfers` ↔ `warehouse_bins` × `batches` | **`stock_transfer_items`** | `PK(id)` (`transfer_id`, `from_bin_id`, `to_bin_id`, `batch_id`) | Lưu cặp tọa độ di chuyển `from_bin_id → to_bin_id`, số lượng xuất `quantity` và số lượng thực nhận `received_qty` để phát hiện hao hụt vận chuyển (`BR-14`). |
| 7 | `alerts` ↔ `users` | **`alert_deliveries`** | `PK(alert_id, user_id)` | Một cảnh báo gửi tới nhiều nhân sự thuộc `target_role_code` và mỗi người dùng nhận nhiều cảnh báo. Bảng lưu trạng thái cá nhân hóa: `is_read`, `read_at`, `acknowledged_at`. |
| 8 | `batch_recalls` ↔ Đối tượng ảnh hưởng | **`batch_recall_impacts`** | `PK(id)` (`recall_id`, `impact_type`, `reference_id`) | Liên kết một đợt thu hồi lô với nhiều thực thể chịu ảnh hưởng (`BIN_STOCK`, `TRANSFER`, `OUTBOUND_ORDER`, `SALES_ORDER`), lưu `affected_qty`, `action_taken`, và `recorded_at` tại thời điểm khoanh vùng (`BR-11`). |
