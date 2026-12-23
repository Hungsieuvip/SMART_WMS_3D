# ĐẶC TẢ CA SỬ DỤNG (USE CASES SPECIFICATION)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc Lô hàng tích hợp 3D Digital Twin  
**Phiên bản tài liệu:** 1.0 (Theo `SPEC.md` Rev 1.1)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  

---

## 1. Sơ đồ Ca sử dụng Tổng quan (Overview Use Case Diagram)

Sơ đồ dưới đây nhóm toàn bộ **24 Use Cases (`UC-01`..`UC-24`)** theo **6 nhánh phân cấp chức năng (`F1.1`..`F1.6`)** và **7 vai trò RBAC (`SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF`, `PICKING_DISPATCH_STAFF`, `QC_INSPECTOR`, `VIEWER_AUDITOR`)**.

```mermaid
flowchart LR
    %% 7 Primary Actors
    SA(["SUPER_ADMIN"])
    WM(["WAREHOUSE_MANAGER"])
    IC(["INVENTORY_CONTROLLER"])
    RS(["RECEIVING_STAFF"])
    PS(["PICKING_DISPATCH_STAFF"])
    QC(["QC_INSPECTOR"])
    VA(["VIEWER_AUDITOR"])

    subgraph F1_1["F1.1 Quản trị Hệ thống (MOD-17, MOD-18)"]
        UC01(["UC-01: Login, Refresh & RBAC Session"])
        UC24(["UC-24: Users, Roles, Audit Logs & Settings"])
    end

    subgraph F1_2["F1.2 Quản lý Danh mục (MOD-02, MOD-05, MOD-11)"]
        UC02(["UC-02: Manage Product Catalog & Categories"])
        UC03(["UC-03: Manage Suppliers"])
        UC04(["UC-04: Configure Warehouse Topology & 3D Coords"])
    end

    subgraph F1_3["F1.3 Tồn kho & Truy xuất (MOD-03, MOD-04, MOD-06)"]
        UC13(["UC-13: Scan QR & Trace Batch Genealogy"])
        UC14(["UC-14: Batch Recall Hold, Approve & Close"])
        UC15(["UC-15: Cycle Count & Stock Adjustment Approval"])
    end

    subgraph F1_4["F1.4 Vận hành Kho & Đơn hàng (MOD-07..MOD-10, MOD-12)"]
        UC05(["UC-05: Create & Approve Inbound Order"])
        UC06(["UC-06: Receive Goods, Create Batch & QR"])
        UC07(["UC-07: QC Inspection & Override"])
        UC08(["UC-08: Split Putaway & Capacity Check"])
        UC09(["UC-09: Create & Confirm Sales Order"])
        UC10(["UC-10: Outbound Order & FEFO/FIFO Allocate"])
        UC11(["UC-11: Guided Pick Tasks, Short-Pick & Dispatch"])
        UC12(["UC-12: Request, Approve & Execute Stock Transfer"])
    end

    subgraph F1_5["F1.5 Digital Twin & Tối ưu (MOD-13, MOD-14)"]
        UC16(["UC-16: Interactive 3D Digital Twin Inspection"])
        UC17(["UC-17: Slotting Optimization & Apply"])
        UC18(["UC-18: FEFO Pick-Route Optimization"])
        UC19(["UC-19: Space & Rack Load Rebalancing"])
        UC20(["UC-20: Stock-Out & Expiry Anomaly Risk"])
    end

    subgraph F1_6["F1.6 Báo cáo & Điều hành (MOD-01, MOD-15, MOD-16)"]
        UC21(["UC-21: View Executive Dashboard & KPIs"])
        UC22(["UC-22: Generate & Export Excel/PDF Reports"])
        UC23(["UC-23: Triage & Acknowledge System Alerts"])
    end

    %% Actor Connections
    SA --> UC01 & UC24 & UC02 & UC03 & UC04 & UC05 & UC07 & UC10 & UC12 & UC14 & UC15 & UC17
    WM --> UC01 & UC02 & UC03 & UC04 & UC05 & UC07 & UC09 & UC10 & UC12 & UC14 & UC15 & UC16 & UC17 & UC18 & UC19 & UC20 & UC21 & UC22 & UC23
    IC --> UC01 & UC02 & UC09 & UC10 & UC12 & UC13 & UC15 & UC16 & UC17 & UC18 & UC19 & UC20 & UC21 & UC22 & UC23
    RS --> UC01 & UC05 & UC06 & UC08 & UC12 & UC13 & UC16 & UC21 & UC23
    PS --> UC01 & UC11 & UC12 & UC13 & UC16 & UC18 & UC21 & UC23
    QC --> UC01 & UC07 & UC13 & UC14 & UC16 & UC21 & UC22 & UC23
    VA --> UC01 & UC13 & UC16 & UC21 & UC22 & UC24
```

---

## 2. Bảng Truy vết Tổng hợp 24 Use Cases (`UC-01` .. `UC-24`)

| Mã UC | Tên Use Case | Phân hệ | Nhánh BFD | Tác nhân chính | Business Rules |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `UC-01` | Login, Refresh & RBAC Session | `MOD-17` | `F1.1` | Tất cả 7 vai trò | `BR-20`, `BR-21` |
| `UC-02` | Manage Product Catalog & Categories | `MOD-02` | `F1.2` | `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | `BR-06`, `BR-21`, `BR-24` |
| `UC-03` | Manage Suppliers | `MOD-11` | `F1.2` | `WAREHOUSE_MANAGER`, `SUPER_ADMIN` | `BR-21`, `BR-24` |
| `UC-04` | Configure Warehouse Topology & 3D Coordinates | `MOD-05, MOD-13` | `F1.2` | `WAREHOUSE_MANAGER`, `SUPER_ADMIN` | `BR-05`, `BR-07`, `BR-16`, `BR-24` |
| `UC-05` | Create & Approve Inbound Order | `MOD-07` | `F1.4` | `RECEIVING_STAFF`, `WAREHOUSE_MANAGER` | `BR-13`, `BR-15`, `BR-21` |
| `UC-06` | Receive Goods into Staging/Quarantine, Create Batch & Generate QR | `MOD-07, MOD-03, MOD-04` | `F1.4` | `RECEIVING_STAFF` | `BR-02`, `BR-03`, `BR-06`, `BR-08`, `BR-12`, `BR-17` |
| `UC-07` | Perform QC Inspection, Partial/Conditional Pass & Override | `MOD-10, MOD-03, MOD-16` | `F1.4` | `QC_INSPECTOR`, `WAREHOUSE_MANAGER` | `BR-02`, `BR-03`, `BR-08`, `BR-15` |
| `UC-08` | Putaway from Staging to Compatible Storage Bin(s) with Split & Capacity Check | `MOD-07, MOD-06, MOD-05` | `F1.4` | `RECEIVING_STAFF` | `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-16` |
| `UC-09` | Create & Confirm Sales Order | `MOD-12` | `F1.4` | `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | `BR-13`, `BR-21` |
| `UC-10` | Create Outbound Order & Auto-Allocate FEFO/FIFO | `MOD-08, MOD-14, MOD-06` | `F1.4` | `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER` | `BR-01`, `BR-02`, `BR-09`, `BR-10`, `BR-13`, `BR-15` |
| `UC-11` | Execute Guided Pick Tasks (Complete / Short-Pick) & Dispatch Outbound | `MOD-08, MOD-12, MOD-13, MOD-04` | `F1.4` | `PICKING_DISPATCH_STAFF` | `BR-01`, `BR-02`, `BR-05`, `BR-13`, `BR-16` |
| `UC-12` | Request, Approve & Execute Stock Transfer | `MOD-09, MOD-06, MOD-13` | `F1.4` | `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER`, `PICKING_DISPATCH_STAFF`, `RECEIVING_STAFF` | `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-13`, `BR-14`, `BR-15` |
| `UC-13` | Scan QR & Trace End-to-End Batch Genealogy | `MOD-04, MOD-03` | `F1.3` | `QC_INSPECTOR`, `PICKING_DISPATCH_STAFF`, `VIEWER_AUDITOR` | `BR-03`, `BR-17` |
| `UC-14` | Initiate, Approve & Close Batch Recall with Immediate Hold & Impact Quarantine | `MOD-04, MOD-03, MOD-06, MOD-16, MOD-13` | `F1.3` | `QC_INSPECTOR`, `WAREHOUSE_MANAGER` | `BR-02`, `BR-03`, `BR-11`, `BR-15`, `BR-16` |
| `UC-15` | Cycle Count & Inventory Stock Adjustment Approval | `MOD-06, MOD-18` | `F1.3` | `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER` | `BR-01`, `BR-02`, `BR-04`, `BR-05`, `BR-15` |
| `UC-16` | Interactive 3D Digital Twin Inspection & Filtering | `MOD-13, MOD-05, MOD-06` | `F1.5` | Tất cả 7 vai trò | `BR-16` |
| `UC-17` | Run Slotting Optimization & Apply Rebalance Plan | `MOD-14, MOD-09, MOD-13` | `F1.5` | `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER` | `BR-05`, `BR-06`, `BR-19` |
| `UC-18` | Run FEFO Pick-Route Optimization | `MOD-14, MOD-08, MOD-13` | `F1.5` | `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` *(Trigger)*; `PICKING_DISPATCH_STAFF` *(View route)* | `BR-09`, `BR-16` |
| `UC-19` | Run Space Utilization & Rack Load Rebalancing | `MOD-14, MOD-05, MOD-09` | `F1.5` | `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER` | `BR-05`, `BR-06`, `BR-19` |
| `UC-20` | Run Stock-Out & Expiry Anomaly Risk Prediction | `MOD-14, MOD-16` | `F1.5` | `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER` | `BR-10`, `BR-18` |
| `UC-21` | View Executive Dashboard & Live KPIs | `MOD-01` | `F1.6` | Tất cả 7 vai trò | `BR-22`, `BR-23` |
| `UC-22` | Generate & Export Reports to Excel/PDF | `MOD-15` | `F1.6` | `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR`, `VIEWER_AUDITOR` | `BR-04`, `BR-22`, `BR-23` |
| `UC-23` | Triage & Acknowledge System Alerts | `MOD-16` | `F1.6` | Nhân viên kho, `WAREHOUSE_MANAGER`, `QC_INSPECTOR` | `BR-18` |
| `UC-24` | Manage Users, Roles, Permissions & Audit Logs / Settings | `MOD-17, MOD-18` | `F1.1` | `SUPER_ADMIN`, `VIEWER_AUDITOR` *(Audit read)* | `BR-04`, `BR-20`, `BR-21` |

---

## 3. Đặc tả Chi tiết 24 Use Cases (`UC-01` .. `UC-24`)

---

### `UC-01`: Login, Refresh & RBAC Session
- **Phân hệ & Nhánh BFD:** `MOD-17` (`F1.1` Quản trị Hệ thống)
- **Tác nhân chính:** Bất kỳ người dùng hợp lệ nào thuộc 7 vai trò RBAC (`SUPER_ADMIN` .. `VIEWER_AUDITOR`)
- **Tác nhân phụ:** Hệ thống xác thực JWT & Bảng `users`, `refresh_tokens`, `audit_logs`
- **Điều kiện tiên quyết:** Tài khoản đã được tạo trong `users` với `is_active = true` và có ít nhất 1 vai trò trong `user_roles`.
- **Tác nhân kích hoạt:** Người dùng mở màn hình Đăng nhập hoặc Access Token sắp hết hạn (15 phút).
- **Luồng chính (Main Flow):**
  1. Người dùng nhập `username`/`email` và `password` trên form đăng nhập (Layer 1 Zod kiểm tra không rỗng).
  2. Frontend gọi `POST /api/v1/auth/login`.
  3. Backend xác minh mật khẩu bằng Argon2id/Bcrypt, kiểm tra `users.is_active == true`.
  4. Backend truy vấn danh sách `roles` và `permissions` hiệu lực của người dùng, sinh `access_token` (JWT chứa `sub`, `roles`, `token_version`, `exp = 15m`) và `refresh_token` ngẫu nhiên (lưu bản băm vào `refresh_tokens`).
  5. Backend cập nhật `users.last_login_at = now()`, ghi sự kiện đăng nhập vào `audit_logs`, trả về cặp token + thông tin hồ sơ + danh sách `permissions`.
  6. Frontend lưu phiên an toàn, nạp giao diện Main Shell theo quyền và mở kết nối WebSocket (`WS /ws/alerts`).
- **Luồng thay thế (Alternate Flows):**
  - **A1 – Làm mới phiên (Refresh Token Rotation):** Khi Access Token hết hạn, Frontend gọi `POST /api/v1/auth/refresh` với `refresh_token`. Backend xác minh token chưa thu hồi (`revoked_at IS NULL`) và `expires_at > now()`, thu hồi token cũ, phát hành cặp `access_token` + `refresh_token` mới.
  - **A2 – Đăng xuất (`Logout`):** Gọi `POST /api/v1/auth/logout`, Backend đánh dấu `revoked_at = now()` cho `refresh_token` hiện tại.
- **Luồng ngoại lệ (Exception Flows):**
  - **E1 – Sai mật khẩu / Tài khoản khóa:** Trả `401 AUTH_INVALID_CREDENTIALS` hoặc `403 ACCOUNT_INACTIVE`.
  - **E2 – Token bị thu hồi (`token_version` mismatch):** Nếu Admin đã thu hồi phiên (`MOD-17`), mọi request dùng token cũ trả `401 TOKEN_REVOKED`, buộc chuyển về trang đăng nhập.
- **Hậu điều kiện:** Phiên làm việc hợp lệ được thiết lập; `users.last_login_at`, `refresh_tokens` và `audit_logs` được cập nhật.
- **Liên kết:** `BR-20`, `BR-21` | `FR-17-01`

---

### `UC-02`: Manage Product Catalog & Categories
- **Phân hệ & Nhánh BFD:** `MOD-02` (`F1.2` Quản lý Danh mục)
- **Tác nhân chính:** `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` (hoặc `SUPER_ADMIN`)
- **Tác nhân phụ:** `MOD-18` (`audit_logs`)
- **Điều kiện tiên quyết:** Người dùng có quyền `product:create` / `product:update` / `product:delete`.
- **Tác nhân kích hoạt:** Người dùng mở màn hình Master–Detail Quản lý Sản phẩm & Danh mục.
- **Luồng chính (Main Flow):**
  1. Người dùng tạo hoặc chọn danh mục cha/con trong `product_categories` (cấu hình `requires_qc`, `requires_expiry`, `storage_requirement`).
  2. Người dùng nhấn "Thêm sản phẩm", điền thông tin: `sku`, `barcode`, `name`, `category_id`, `uom`, `unit_weight_kg`, `unit_volume_m3`, `storage_type`, `tracking_strategy` (`FEFO`/`FIFO`), `abc_class`, `lead_time_days`, `safety_stock`, `min_stock_level`, `reorder_point`.
  3. Frontend kiểm tra hợp lệ Layer 1 (Zod), gửi `POST /api/v1/products`.
  4. Backend kiểm tra Layer 2 (Pydantic), xác minh `category_id` tồn tại và tính duy nhất của `sku`/`barcode`, lưu vào `products`, ghi `audit_logs` (`old_values`/`new_values`), trả `201 Created`.
- **Luồng thay thế:**
  - **A1 – Tìm kiếm & lọc đa tiêu chí:** Lọc theo `category_id`, `storage_type`, `abc_class`, `tracking_strategy`, `below_min_stock`.
  - **A2 – Vô hiệu hóa sản phẩm:** `WAREHOUSE_MANAGER`/`SUPER_ADMIN` chuyển `is_active = false`.
- **Luồng ngoại lệ:**
  - **E1 – Trùng `sku` hoặc `barcode`:** Trả `409 DUPLICATE_SKU` / `409 DUPLICATE_BARCODE`.
  - **E2 – Xóa sản phẩm đã có lô/tồn kho (`BR-24`):** Gọi `DELETE` trên sản phẩm đã tham chiếu trong `batches`/`inventory_stocks` trả `409 RESOURCE_IN_USE`.
  - **E3 – Lỗi validation (`unit_weight_kg <= 0`):** Trả `422 VALIDATION_ERROR`.
- **Hậu điều kiện:** Dữ liệu danh mục/sản phẩm lưu tại `product_categories`/`products`; nhật ký ghi tại `audit_logs`.
- **Liên kết:** `BR-06`, `BR-21`, `BR-24` | `FR-02-01`..`FR-02-05`

---

### `UC-03`: Manage Suppliers
- **Phân hệ & Nhánh BFD:** `MOD-11` (`F1.2` Quản lý Danh mục)
- **Tác nhân chính:** `WAREHOUSE_MANAGER`, `SUPER_ADMIN`
- **Tác nhân phụ:** `MOD-18` (`audit_logs`)
- **Điều kiện tiên quyết:** Người dùng có quyền `supplier:create` / `supplier:update` / `supplier:delete`.
- **Tác nhân kích hoạt:** Người dùng mở màn hình Master–Detail Nhà cung cấp.
- **Luồng chính (Main Flow):**
  1. Người dùng xem danh sách nhà cung cấp hoặc click 1 nhà cung cấp để xem chi tiết danh mục sản phẩm/lô/phiếu nhập liên quan.
  2. Người dùng nhấn "Tạo nhà cung cấp", nhập `code`, `name`, `tax_code`, `contact_name`, `phone`, `email`, `address`, `rating`.
  3. Hệ thống validate 2 lớp (định dạng email, SĐT, `0 <= rating <= 5`), gửi `POST /api/v1/suppliers`.
  4. Backend lưu bản ghi vào `suppliers`, ghi `audit_logs`, trả kết quả.
- **Luồng thay thế:**
  - **A1 – Cập nhật đánh giá hoặc tạm ngưng hợp tác:** Sửa `rating` hoặc `is_active = false` qua `PATCH /api/v1/suppliers/{id}`.
- **Luồng ngoại lệ:**
  - **E1 – Trùng mã `suppliers.code`:** Trả `409 DUPLICATE_SUPPLIER_CODE`.
  - **E2 – Cố xóa nhà cung cấp đã có phiếu nhập/lô hàng (`BR-24`):** Trả `409 RESOURCE_IN_USE`.
- **Hậu điều kiện:** Bảng `suppliers` và `audit_logs` được cập nhật nhất quán.
- **Liên kết:** `BR-21`, `BR-24` | `FR-11-01`..`FR-11-03`

---

### `UC-04`: Configure Warehouse Topology & 3D Coordinates
- **Phân hệ & Nhánh BFD:** `MOD-05`, `MOD-13` (`F1.2` Quản lý Danh mục)
- **Tác nhân chính:** `WAREHOUSE_MANAGER`, `SUPER_ADMIN`
- **Tác nhân phụ:** `INVENTORY_CONTROLLER` (chỉ cập nhật trạng thái Bin), `MOD-13` (3D Digital Twin WebSocket)
- **Điều kiện tiên quyết:** Người dùng có quyền `warehouse:create`/`update` hoặc `digital_twin:layout_edit`.
- **Tác nhân kích hoạt:** Quản lý kho thiết lập kho mới hoặc chỉnh sửa sơ đồ `Zone → Rack → Level → Bin` và tọa độ 3D.
- **Luồng chính (Main Flow):**
  1. Người dùng chọn Kho (`warehouses`) hoặc tạo mới với kích thước sàn (`floor_width_m`, `floor_depth_m`, `ceiling_height_m`) và tọa độ cửa (`inbound_dock_x/z`, `outbound_dock_x/z`).
  2. Theo cây Master–Detail 4 cấp: tạo `warehouse_zones` (`zone_type`, `temp_min/max_c`, `pos_x/z`, `width/depth_m`, `color_hex`) → tạo `warehouse_racks` (`aisle_code`, tọa độ 3D, `rotation_y_deg`, `max_load_kg`) → tạo `warehouse_levels` (`level_number`, `elevation_y_m`, `max_load_kg`, `is_ergonomic_zone`) → sinh hàng loạt hoặc tạo đơn lẻ `warehouse_bins` (`code`, `bin_type`, `max_weight_kg`, `max_volume_m3`, `allow_mixed_batches`, tọa độ 3D).
  3. Backend đồng bộ `warehouse_bins.warehouse_id = warehouse.id`, kiểm tra các giới hạn vật lý hợp lệ, lưu transaction vào PostgreSQL, ghi `audit_logs`.
  4. Backend phát sự kiện `TOPOLOGY_UPDATED` qua `WS /ws/warehouse/{warehouse_id}` để 3D Digital Twin cập nhật tức thì.
- **Luồng thay thế:**
  - **A1 – Chỉnh sửa trực tiếp trên 3D Layout Editor (`MOD-13`):** Kéo thả vị trí Zone/Rack trên cảnh 3D và gọi `PUT /api/v1/digital-twin/warehouses/{id}/layout`.
  - **A2 – Khóa/Bảo trì Bin:** `INVENTORY_CONTROLLER` chuyển `bin.status` sang `BLOCKED` hoặc `MAINTENANCE`.
- **Luồng ngoại lệ:**
  - **E1 – Trùng `bin.code` hoặc `(zone_id, rack.code)`:** Trả `409 CONFLICT`.
  - **E2 – Cố xóa Bin/Rack/Zone đang chứa hàng (`qty_on_hand > 0`, `BR-24`):** Trả `409 BIN_NOT_EMPTY`.
  - **E3 – Tọa độ vượt ngoài kích thước sàn kho hoặc thông số sức chứa `<= 0`:** Trả `422 VALIDATION_ERROR`.
- **Hậu điều kiện:** Cấu trúc 4 cấp và tọa độ 3D lưu bền vững trong PostgreSQL; WebSocket phát `TOPOLOGY_UPDATED`.
- **Liên kết:** `BR-05`, `BR-07`, `BR-16`, `BR-24` | `FR-05-01`..`FR-05-05`, `FR-13-05`

---

### `UC-05`: Create & Approve Inbound Order
- **Phân hệ & Nhánh BFD:** `MOD-07` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `RECEIVING_STAFF` / `INVENTORY_CONTROLLER` (Lập phiếu), `WAREHOUSE_MANAGER` (Phê duyệt)
- **Tác nhân phụ:** `MOD-11` (`suppliers`), `MOD-02` (`products`), `MOD-18` (`audit_logs`)
- **Điều kiện tiên quyết:** Kho, Nhà cung cấp và Sản phẩm đều đang `is_active = true`.
- **Tác nhân kích hoạt:** Có kế hoạch nhập hàng từ nhà cung cấp.
- **Luồng chính (Main Flow):**
  1. Người lập phiếu mở Form Nghiệp vụ Master–Detail `MOD-07`, chọn `warehouse_id`, `supplier_id`, `expected_date`, `notes` (Master).
  2. Thêm các dòng chi tiết `inbound_order_items` (`product_id`, `expected_qty > 0`, `unit_price >= 0`, và tùy chọn `target_bin_id`).
  3. Gửi `POST /api/v1/inbound-orders`: Backend tính `total_amount`, sinh `order_code`, lưu trạng thái `DRAFT`, ghi `audit_logs`.
  4. `WAREHOUSE_MANAGER` (người khác `created_by` theo `BR-15`) kiểm tra phiếu và nhấn "Xác nhận (`Confirm`)" → gọi `POST /api/v1/inbound-orders/{id}/confirm`.
  5. Backend kiểm tra State Guard (`DRAFT → CONFIRMED`), gán `approved_by`, lưu DB và ghi `audit_logs`.
- **Luồng thay thế:**
  - **A1 – Hủy phiếu trước khi nhận hàng:** Gọi `POST .../cancel` khi ở `DRAFT` hoặc `CONFIRMED` → `CANCELLED`.
- **Luồng ngoại lệ:**
  - **E1 – Vi phạm Maker–Checker (`approved_by == created_by`, `BR-15`):** Trả `403 MAKER_CHECKER_VIOLATION`.
  - **E2 – Cố hủy phiếu đã có hàng nhận (`RECEIVING` trở đi):** Trả `409 INVALID_STATE_TRANSITION`.
- **Hậu điều kiện:** `inbound_orders` ở trạng thái `CONFIRMED`, sẵn sàng tiếp nhận hàng tại cửa nhập.
- **Liên kết:** `BR-13`, `BR-15`, `BR-21` | `FR-07-01`, `FR-07-04`

---

### `UC-06`: Receive Goods into Staging/Quarantine, Create Batch & Generate QR
- **Phân hệ & Nhánh BFD:** `MOD-07`, `MOD-03`, `MOD-04` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `RECEIVING_STAFF`
- **Tác nhân phụ:** `MOD-06` (`inventory_stocks`), `MOD-10` (`quality_inspections`), `MOD-13` (3D Twin WS)
- **Điều kiện tiên quyết:** Phiếu nhập ở trạng thái `CONFIRMED` (hoặc `RECEIVING`); kho có sẵn ít nhất 1 `STAGING` Bin và 1 `QUARANTINE` Bin hoạt động.
- **Tác nhân kích hoạt:** Xe hàng từ nhà cung cấp cập bến cửa nhập kho (`Inbound Dock`).
- **Luồng chính (Main Flow):**
  1. Nhân viên nhập kho mở phiếu nhập `CONFIRMED`, chọn chức năng "Nhận hàng (`Receive`)".
  2. Với từng dòng `inbound_order_items`, nhập `received_qty`, `supplier_lot_code`, `manufactured_date`, `expiry_date` (bắt buộc nếu `requires_expiry = true`), và chọn Bin tiếp nhận (`STAGING` hoặc `QUARANTINE`).
  3. Gửi `POST /api/v1/inbound-orders/{id}/receive`.
  4. Trong **1 ACID Transaction** (`BR-02`):
     - Kiểm tra dung sai nhận dư: `received_qty <= expected_qty * (1 + inbound_over_tolerance_pct)` (`BR-12`).
     - Tạo bản ghi `batches` với `batch_code` và `qr_token` chống giả mạo (`BR-17`).
     - Kiểm tra thuộc tính `category.requires_qc`:
       - Nếu `requires_qc = true`: đặt `batch.status = 'PENDING_QC'`, `batch.qc_status = 'PENDING_QC'`, đưa hàng vào `QUARANTINE` Bin (`qty_on_hand += received_qty`, `qty_quarantined += received_qty`), tự động tạo bản ghi chờ kiểm tra trong `quality_inspections` (`MOD-10`), chuyển phiếu nhập sang `QC_PENDING` (`BR-06`, `BR-08`).
       - Nếu `requires_qc = false`: đặt `batch.status = 'RELEASED'`, `batch.qc_status = 'PASSED'`, đưa hàng vào `STAGING` Bin (`qty_on_hand += received_qty`, `qty_available = received_qty`), chuyển phiếu nhập sang `PUTAWAY`.
     - Ghi sự kiện `RECEIVED` vào `batch_events` (`BR-03`) và ghi `audit_logs`.
  5. Sau khi `COMMIT`, Backend phát `BIN_STOCK_UPDATED` qua `WS /ws/warehouse/{warehouse_id}`. Nhân viên in tem QR Code từ `GET /api/v1/batches/{id}/qr`.
- **Luồng thay thế:**
  - **A1 – Nhận từng phần & Tách dòng theo nhiều lô nhà cung cấp (Partial Receiving & Multi-Batch Split):** Cho phép nhận nhiều đợt trước khi hoàn tất, cộng dồn `received_qty` không vượt ngưỡng dung sai. Do quan hệ `inbound_order_items.batch_id` là `1–0..1` trên mỗi dòng hàng, nếu một SKU được giao tách thành nhiều lô nhà cung cấp (`supplier_lot_code`) khác nhau khi hàng về, bước nhận hàng sẽ tự động tách/tạo các dòng `inbound_order_items` riêng biệt tương ứng với từng lô (`batch_id`).
- **Luồng ngoại lệ:**
  - **E1 – Vượt ngưỡng nhận dư (`BR-12`):** Trả `422 OVER_RECEIPT_NOT_ALLOWED`, rollback toàn bộ.
  - **E2 – Thiếu `expiry_date` hoặc `expiry_date <= manufactured_date`:** Trả `422 VALIDATION_ERROR`.
  - **E3 – Chọn nhầm Bin lưu trữ thường thay vì `STAGING`/`QUARANTINE` (`BR-06`):** Trả `422 INVALID_RECEIVING_BIN_TYPE`.
- **Hậu điều kiện:** `batches`, `inventory_stocks`, `batch_events` (`RECEIVED`), `quality_inspections` (nếu cần QC), `audit_logs` được lưu nguyên tử; tem QR sẵn sàng; 3D Twin cập nhật Bin Staging/Quarantine.
- **Liên kết:** `BR-02`, `BR-03`, `BR-06`, `BR-08`, `BR-12`, `BR-17` | `FR-03-01`, `FR-04-01`, `FR-07-02`

---

### `UC-07`: Perform QC Inspection, Partial/Conditional Pass & Override
- **Phân hệ & Nhánh BFD:** `MOD-10`, `MOD-03`, `MOD-16` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `QC_INSPECTOR` (Kiểm tra), `WAREHOUSE_MANAGER` / `SUPER_ADMIN` (Override)
- **Tác nhân phụ:** `MOD-06` (`inventory_stocks`), `MOD-04` (`batch_events`), `MOD-13` (3D Twin WS)
- **Điều kiện tiên quyết:** Lô hàng đang ở trạng thái `PENDING_QC` (tại `QUARANTINE` Bin) hoặc có yêu cầu kiểm tra QC (`INBOUND`/`TRANSFER`/`PERIODIC`/`COMPLAINT`).
- **Tác nhân kích hoạt:** `QC_INSPECTOR` mở danh sách chờ QC hoặc quét QR lô hàng cần kiểm định.
- **Luồng chính (Main Flow):**
  1. `QC_INSPECTOR` mở phiếu `quality_inspections`, điền `checklist_json` (ngoại quan, nhiệt độ, COA, nhãn mác), nhập `inspected_qty`, `passed_qty`, `failed_qty`, chọn kết quả (`PASS`, `FAIL`, hoặc `CONDITIONAL_PASS`) và ghi chú.
  2. Gửi `POST /api/v1/qc-inspections/{id}/submit`.
  3. Trong **1 ACID Transaction** (`BR-02`, `BR-08`):
     - Khóa `inventory_stocks` của lô tại Bin hiện tại.
     - Nếu `PASS` (`failed_qty == 0`): cập nhật `batch.qc_status = 'PASSED'`, `batch.status = 'RELEASED'`, giảm `qty_quarantined` về `0` (chuyển sang `qty_available`), cập nhật `inbound_orders.status = 'PUTAWAY'` (nếu gắn phiếu nhập), ghi `QC_PASSED` vào `batch_events`.
     - Ghi `audit_logs`.
  4. Phát `BIN_STOCK_UPDATED` qua WebSocket cập nhật màu sắc Bin trên 3D Digital Twin.
- **Luồng thay thế:**
  - **A1 – Kết quả `FAIL` (Không đạt toàn bộ):** `passed_qty == 0`. Đặt `batch.qc_status = 'FAILED'`, `batch.status = 'QUARANTINED'`, giữ 100% ở `qty_quarantined`, ghi `QC_FAILED` vào `batch_events`, sinh cảnh báo `HIGH` (`QC_FAIL`) đẩy qua `WS /ws/alerts` (`MOD-16`).
  - **A2 – Kết quả `CONDITIONAL_PASS` (Đạt một phần):** `passed_qty > 0` và `failed_qty > 0` (`passed_qty + failed_qty == inspected_qty`). Đặt `batch.qc_status = 'CONDITIONAL'`, `batch.status = 'RELEASED'` cho phần `passed_qty` (giảm `qty_quarantined` tương ứng để chuyển sang `qty_available` chuẩn bị Putaway), giữ nguyên `failed_qty` trong `qty_quarantined` tại khu `QUARANTINE`, ghi `QC_CONDITIONAL` vào `batch_events`.
  - **A3 – Ghi đè QC theo Maker–Checker (`QC Override`):** `WAREHOUSE_MANAGER` hoặc `SUPER_ADMIN` gọi `POST /api/v1/qc-inspections/{id}/override` kèm `override_reason` (`>= 10` ký tự) để chuyển kết quả QC. Hệ thống kiểm tra `overridden_by != inspector_id` (`BR-15`), cập nhật trạng thái lô/tồn kho tương ứng, ghi `QC_OVERRIDDEN` vào `batch_events` và `audit_logs`.
- **Luồng ngoại lệ:**
  - **E1 – Tổng `passed_qty + failed_qty != inspected_qty`:** Trả `422 QC_QUANTITY_MISMATCH`.
  - **E2 – `QC_INSPECTOR` cố gọi `override` hoặc Manager tự override phiếu do chính mình inspect (`BR-15`):** Trả `403 PERMISSION_DENIED` / `403 MAKER_CHECKER_VIOLATION`.
- **Hậu điều kiện:** Kết quả QC, trạng thái `batches`, `qty_quarantined`/`qty_available` và `batch_events` được cập nhật đồng bộ.
- **Liên kết:** `BR-02`, `BR-03`, `BR-08`, `BR-15` | `FR-10-01`..`FR-10-03`

---

### `UC-08`: Putaway from Staging to Compatible Storage Bin(s) with Split & Capacity Check
- **Phân hệ & Nhánh BFD:** `MOD-07`, `MOD-06`, `MOD-05` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `RECEIVING_STAFF`
- **Tác nhân phụ:** `MOD-04` (`batch_events`), `MOD-13` (3D Twin WS)
- **Điều kiện tiên quyết:** Lô hàng đã có `batch.status == 'RELEASED'` và đang còn `qty_available > 0` tại `STAGING` (hoặc `QUARANTINE` sau khi `PASS`/`CONDITIONAL_PASS`).
- **Tác nhân kích hoạt:** Nhân viên nhập kho thực hiện di chuyển hàng từ khu tạm lên kệ lưu trữ chính thức.
- **Luồng chính (Main Flow):**
  1. Nhân viên chọn dòng hàng cần cất trên phiếu nhập (`PUTAWAY` / `QC_PENDING` có `accepted_qty > 0`).
  2. Hệ thống gợi ý các Bin phù hợp (`zone_type == product.storage_type`, trạng thái `ACTIVE`, còn đủ tải trọng & thể tích, thỏa `allow_mixed_batches`).
  3. Nhân viên phân bổ số lượng vào 1 hoặc nhiều Bin đích (*Split Putaway*, ví dụ 60 thùng vào `A-01-01` và 40 thùng vào `A-01-02`), gọi `POST /api/v1/inbound-orders/{id}/putaway`.
  4. Trong **1 ACID Transaction**:
     - Sắp xếp danh sách khóa `(bin_id, batch_id)` tăng dần rồi thực hiện `SELECT ... FOR UPDATE` (`BR-02`).
     - Với từng Bin đích: kiểm tra `bin.status NOT IN ('BLOCKED', 'MAINTENANCE', 'FULL')`, kiểm tra tải trọng Bin + Level + Rack (`BR-05`), kiểm tra thể tích Bin (`BR-05`), kiểm tra tương thích `zone_type == product.storage_type` (`BR-06`), và kiểm tra `allow_mixed_batches` (`BR-07`).
     - Trừ `qty_on_hand` tại Bin `STAGING` và cộng `qty_on_hand` tại từng Bin đích; tự động chuyển `bin.status = 'FULL'` nếu đạt ngưỡng đầy (`>= 99%` hoặc sức chứa còn `<= 0`).
     - Ghi các dòng `PUTAWAY` vào `batch_events` (`from_bin_id`, `to_bin_id`, `quantity_delta`). Nếu toàn bộ lượng hàng đạt chuẩn của phiếu đã cất xong, chuyển `inbound_orders.status = 'COMPLETED'`.
  5. Phát WS `BIN_STOCK_UPDATED` và `BIN_STATUS_CHANGED` lên 3D Digital Twin.
- **Luồng thay thế:**
  - **A1 – Cất hàng từng phần:** Có thể putaway một phần trước; phiếu giữ trạng thái `PUTAWAY` cho tới khi hết hàng chờ cất.
- **Luồng ngoại lệ:**
  - **E1 – Quá tải trọng Bin/Level/Rack hoặc quá thể tích (`BR-05`):** Trả `409 BIN_CAPACITY_EXCEEDED`, rollback 100%.
  - **E2 – Sai điều kiện bảo quản (VD: Hàng `COLD` cất vào Zone `AMBIENT`, `BR-06`):** Trả `409 STORAGE_INCOMPATIBILITY`.
  - **E3 – Vi phạm chính sách đơn lô (`allow_mixed_batches = false`, `BR-07`):** Trả `409 MIXED_BATCH_NOT_ALLOWED`.
- **Hậu điều kiện:** Hàng được ghi nhận chính xác trên từng Bin lưu trữ; trạng thái Bin & 3D Twin đồng bộ.
- **Liên kết:** `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-16` | `FR-07-03`, `FR-05-04`

---

### `UC-09`: Create & Confirm Sales Order
- **Phân hệ & Nhánh BFD:** `MOD-12` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`
- **Tác nhân phụ:** `MOD-08` (Outbound Order), `MOD-18` (`audit_logs`)
- **Điều kiện tiên quyết:** Sản phẩm và Kho tồn tại và đang `is_active = true`.
- **Tác nhân kích hoạt:** Có đơn đặt hàng từ khách hàng cần xuất từ kho.
- **Luồng chính (Main Flow):**
  1. Người dùng mở Form Nghiệp vụ Master–Detail Đơn bán hàng (`MOD-12`), nhập thông tin khách hàng (`customer_name`, `customer_code`, `customer_phone`, `shipping_address`), chọn `warehouse_id`, `priority` (`LOW`/`NORMAL`/`HIGH`/`URGENT`), `due_date`.
  2. Thêm các dòng `sales_order_items` (`product_id`, `ordered_qty > 0`, `unit_price >= 0`).
  3. Gửi `POST /api/v1/sales-orders` → lưu `sales_orders` ở trạng thái `DRAFT`.
  4. Quản lý rà soát tồn kho ước tính và gọi `POST /api/v1/sales-orders/{id}/confirm` → chuyển trạng thái `DRAFT → CONFIRMED`, ghi `audit_logs`.
- **Luồng thay thế:**
  - **A1 – Hủy đơn hàng:** Gọi `POST .../cancel` khi đơn chưa `SHIPPED`/`DELIVERED` → `CANCELLED`.
- **Luồng ngoại lệ:**
  - **E1 – `due_date < order_date` hoặc `ordered_qty <= 0`:** Trả `422 VALIDATION_ERROR`.
  - **E2 – Cố hủy đơn đã giao (`SHIPPED`/`DELIVERED`):** Trả `409 INVALID_STATE_TRANSITION`.
- **Hậu điều kiện:** Đơn bán ở trạng thái `CONFIRMED`, sẵn sàng để `UC-10` sinh phiếu xuất kho.
- **Liên kết:** `BR-13`, `BR-21` | `FR-12-01`..`FR-12-04`

---

### `UC-10`: Create Outbound Order & Auto-Allocate FEFO/FIFO
- **Phân hệ & Nhánh BFD:** `MOD-08`, `MOD-14`, `MOD-06` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `INVENTORY_CONTROLLER` (Tạo), `WAREHOUSE_MANAGER` (Phê duyệt & Phân bổ)
- **Tác nhân phụ:** `MOD-12` (`sales_orders`), `MOD-04` (`batch_events`), `MOD-13` (3D Twin WS)
- **Điều kiện tiên quyết:** Có tồn kho khả dụng (`qty_available > 0`) thuộc các lô `RELEASED` chưa hết hạn.
- **Tác nhân kích hoạt:** Tạo phiếu xuất từ đơn bán `CONFIRMED` hoặc tạo phiếu xuất nội bộ.
- **Luồng chính (Main Flow):**
  1. Người lập phiếu chọn `warehouse_id`, liên kết `sales_order_id` (tùy chọn), chọn `picking_strategy` (`FEFO` hoặc `FIFO`), nhập danh sách `outbound_order_items`, lưu nháp (`DRAFT`).
  2. `WAREHOUSE_MANAGER` (khác `requested_by`, `BR-15`) phê duyệt phiếu (`DRAFT → APPROVED`).
  3. Quản lý nhấn "Phân bổ tự động (`Allocate`)" → `POST /api/v1/outbound-orders/{id}/allocate`.
  4. Trong **1 ACID Transaction**:
     - Thực thi on-read expiry guard (`BR-10`) khóa các lô vừa hết hạn nếu có.
     - Gọi `FefoAllocationStrategy` / `FifoAllocationStrategy` (`MOD-14`): lọc `batch.status == 'RELEASED'`, `(expiry_date IS NULL OR expiry_date > CURRENT_DATE)`, `qty_available > 0`; sắp xếp theo `(expiry_date ASC NULLS LAST, received_at ASC, bin_code ASC)` cho `FEFO` (hoặc `received_at ASC` cho `FIFO`), tự động chia tách lấy đủ số lượng qua nhiều Bin.
     - Khóa `SELECT ... FOR UPDATE` theo thứ tự `(bin_id ASC, batch_id ASC)` (`BR-02`), tăng `qty_reserved`, kiểm tra bất biến `BR-01`.
     - Sắp xếp thứ tự ghé Bin tối ưu (`Algorithm 2`), sinh các `pick_tasks` (`PENDING`, `sequence_order`), ghi `RESERVED` vào `batch_events`, cập nhật `outbound_orders.status = 'ALLOCATED'` và `sales_orders.status = 'ALLOCATED'` (`BR-13`).
  5. Phát WS `BIN_STOCK_UPDATED` và `PICK_ROUTE_ACTIVE` lên 3D Digital Twin.
- **Luồng thay thế:**
  - **A1 – Hủy phiếu xuất đã phân bổ:** Gọi `POST .../cancel` → hoàn trả 100% `qty_reserved` về `qty_available` (`RELEASED`), hủy `pick_tasks` (`BR-13`).
- **Luồng ngoại lệ:**
  - **E1 – Tồn kho khả dụng (không tính hàng `QUARANTINED`/`EXPIRED`/`RECALLED`) không đủ (`BR-09`):** Rollback 100% giao dịch, trả `409 INVENTORY_INSUFFICIENT_STOCK` kèm chi tiết lượng thiếu theo SKU.
  - **E2 – Đụng độ đồng thời (2 đơn cùng phân bổ 1 lô cuối):** Đơn đến sau bị khóa chờ hoặc nhận `409 INVENTORY_INSUFFICIENT_STOCK` (không bao giờ âm tồn kho `BR-01`).
  - **E3 – Vi phạm Maker–Checker (`BR-15`):** Trả `403 MAKER_CHECKER_VIOLATION`.
- **Hậu điều kiện:** `qty_reserved` được giữ chỗ an toàn; `pick_tasks` được sinh theo lộ trình FEFO/FIFO; 3D Twin hiển thị đường dẫn nhặt hàng.
- **Liên kết:** `BR-01`, `BR-02`, `BR-09`, `BR-10`, `BR-13`, `BR-15` | `FR-08-01`, `FR-08-02`, `FR-08-05`

---

### `UC-11`: Execute Guided Pick Tasks (Complete / Short-Pick) & Dispatch Outbound
- **Phân hệ & Nhánh BFD:** `MOD-08`, `MOD-12`, `MOD-13`, `MOD-04` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `PICKING_DISPATCH_STAFF`
- **Tác nhân phụ:** `MOD-06` (`inventory_stocks`), `MOD-16` (`alerts`)
- **Điều kiện tiên quyết:** Phiếu xuất đang ở trạng thái `ALLOCATED` và có các `pick_tasks` ở trạng thái `PENDING`.
- **Tác nhân kích hoạt:** Nhân viên soạn hàng nhận lệnh nhặt hàng trên màn hình tác vụ và xem đường đi trên 3D Digital Twin.
- **Luồng chính (Main Flow):**
  1. Nhân viên chọn `pick_task` theo `sequence_order`, nhấn "Bắt đầu (`Start`)" → `POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/start` (`pick_tasks.status = 'IN_PROGRESS'`, `outbound_orders.status = 'PICKING'`, `sales_orders.status = 'PICKING'`).
  2. Nhân viên di chuyển theo lộ trình 3D tới Bin chỉ định, quét mã QR của lô hàng (`MOD-04`) để xác nhận đúng `batch_code` & `bin_code`.
  3. Nhặt đủ số lượng `qty_to_pick`, gọi `POST .../complete` (`status = 'COMPLETED'`, `qty_picked = qty_to_pick`).
  4. Sau khi tất cả `pick_tasks` hoàn tất, nhân viên thực hiện Đóng gói (`POST .../pack` → `PACKED`) và Xuất kho (`POST .../dispatch` → `DISPATCHED`).
  5. Tại bước `dispatch` (trong **1 ACID Transaction**): khóa `inventory_stocks`, trừ đồng thời `qty_on_hand` và `qty_reserved` theo `qty_picked`, tự động chuyển `bin.status` từ `FULL` về `ACTIVE` nếu dưới ngưỡng (`BR-05`), ghi `PICKED` & `DISPATCHED` vào `batch_events`, cập nhật `sales_order_items.shipped_qty` và `sales_orders.status = 'SHIPPED'` (`BR-13`).
  6. Phát WS `BIN_STOCK_UPDATED` và `BIN_STATUS_CHANGED` lên 3D Digital Twin.
- **Luồng thay thế:**
  - **A1 – Báo cáo Nhặt thiếu (`Short-Pick`):** Tại Bin thực tế chỉ còn ít hơn `qty_to_pick` (VD: hư hỏng bao bì chưa kịp kiểm kê). Nhân viên gọi `POST .../short-pick` với `qty_picked < qty_to_pick` và lý do. Trong 1 ACID transaction: đặt `pick_tasks.status = 'SHORT_PICKED'`, **giải phóng ngay lập tức** phần chênh lệch `qty_to_pick - qty_picked` từ `qty_reserved` về `qty_available`, ghi `SHORT_PICKED` vào `batch_events`, và tạo cảnh báo `HIGH` (`SHORT_PICK`) gửi cho `WAREHOUSE_MANAGER` & `INVENTORY_CONTROLLER` (`BR-13`).
- **Luồng ngoại lệ:**
  - **E1 – Quét nhầm mã QR của lô khác / lô đang `RECALLED`:** Frontend/Backend cảnh báo lỗi `422 BATCH_QR_MISMATCH`, không cho hoàn thành task.
  - **E2 – Cố `pack`/`dispatch` khi còn `pick_task` ở trạng thái `PENDING`/`IN_PROGRESS`:** Trả `409 PICK_TASKS_INCOMPLETE`.
- **Hậu điều kiện:** Tồn kho giảm chính xác tại từng Bin; `batch_events` lưu đủ `PICKED`/`SHORT_PICKED`/`DISPATCHED`; `sales_orders` đồng bộ `SHIPPED`; 3D Twin cập nhật thời gian thực.
- **Liên kết:** `BR-01`, `BR-02`, `BR-05`, `BR-13`, `BR-16` | `FR-08-03`, `FR-08-04`

---

### `UC-12`: Request, Approve & Execute Stock Transfer
- **Phân hệ & Nhánh BFD:** `MOD-09`, `MOD-06`, `MOD-13` (`F1.4` Vận hành Kho & Đơn hàng)
- **Tác nhân chính:** `INVENTORY_CONTROLLER` (Yêu cầu), `WAREHOUSE_MANAGER` (Phê duyệt), `PICKING_DISPATCH_STAFF` (Xuất nguồn), `RECEIVING_STAFF` (Nhận đích)
- **Tác nhân phụ:** `MOD-04` (`batch_events`), `MOD-16` (`alerts`)
- **Điều kiện tiên quyết:** Bin nguồn có `qty_available >= quantity`; Bin đích hoạt động (`ACTIVE`) và tương thích loại vùng lưu trữ.
- **Tác nhân kích hoạt:** Cần điều chuyển hàng giữa các Bin/Zone trong kho (`INTRA_WAREHOUSE`), giữa 2 kho (`INTER_WAREHOUSE`), hoặc từ kết quả tối ưu (`REBALANCE`).
- **Luồng chính (Main Flow):**
  1. Người yêu cầu tạo `stock_transfers` + `stock_transfer_items` (`product_id`, `batch_id`, `from_bin_id`, `to_bin_id`, `quantity > 0`), lưu `DRAFT`.
  2. Người duyệt (khác `requested_by`, `BR-15`) gọi `POST /api/v1/stock-transfers/{id}/approve`: khóa `(from_bin_id, batch_id)`, kiểm tra `qty_available >= quantity`, kiểm tra điều kiện Bin đích (`BR-05`, `BR-06`, `BR-07`), tăng `qty_reserved` tại nguồn, ghi `RESERVED`, chuyển `APPROVED`.
  3. Nhân viên xuất nguồn gọi `POST .../dispatch`: chuyển `IN_TRANSIT`, ghi `TRANSFER_OUT` vào `batch_events`.
  4. Nhân viên nhận đích gọi `POST .../complete` với `received_qty`:
     - Khóa **cả hai đầu** `(bin_id ASC, batch_id ASC)` (`BR-02` tránh deadlock).
     - Trừ `qty_on_hand` và `qty_reserved` tại `from_bin_id` đi `quantity`.
     - Cộng `qty_on_hand` tại `to_bin_id` thêm `received_qty` (kiểm tra lại sức chứa `BR-05` & đơn lô `BR-07`).
     - Cập nhật `bin.status` tại nguồn và đích; ghi `TRANSFER_IN` vào `batch_events`; chuyển `COMPLETED`.
  5. Phát WS `BIN_STOCK_UPDATED` cho kho nguồn và kho đích trên 3D Digital Twin.
- **Luồng thay thế:**
  - **A1 – Nhận thiếu tại đích (Partial Receipt Discrepancy – `BR-14`):** Nếu `received_qty < quantity` (hư hỏng/thất thoát trên đường vận chuyển), hệ thống cộng đúng `received_qty` vào đích, giải phóng hết `qty_reserved` tại nguồn, ghi phần chênh lệch `quantity - received_qty` vào `batch_events` (metadata sai lệch) và tự động tạo cảnh báo `HIGH` (`TRANSFER_VARIANCE`).
  - **A2 – Hủy lệnh khi đang `APPROVED`:** Hoàn trả 100% `qty_reserved` tại nguồn về `qty_available` (`RELEASED`, `BR-13`).
- **Luồng ngoại lệ:**
  - **E1 – Deadlock hoặc xung đột khóa:** Được loại bỏ bằng quy tắc thứ tự khóa tăng dần `(bin_id ASC, batch_id ASC)` (`BR-02`).
  - **E2 – Bin đích đầy hoặc không tương thích nhiệt độ (`BR-05`, `BR-06`):** Trả `409 BIN_CAPACITY_EXCEEDED` / `409 STORAGE_INCOMPATIBILITY`.
  - **E3 – Vi phạm Maker–Checker (`BR-15`):** Trả `403 MAKER_CHECKER_VIOLATION`.
- **Hậu điều kiện:** Tồn kho bảo toàn theo `BR-14`; `batch_events` lưu đầy đủ lịch sử `TRANSFER_OUT`/`TRANSFER_IN`; 3D Twin đồng bộ.
- **Liên kết:** `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-13`, `BR-14`, `BR-15` | `FR-09-01`..`FR-09-04`

---

### `UC-13`: Scan QR & Trace End-to-End Batch Genealogy
- **Phân hệ & Nhánh BFD:** `MOD-04`, `MOD-03` (`F1.3` Tồn kho & Truy xuất)
- **Tác nhân chính:** `QC_INSPECTOR`, `PICKING_DISPATCH_STAFF`, `VIEWER_AUDITOR` (và mọi vai trò có `traceability:read`)
- **Tác nhân phụ:** `MOD-02`, `MOD-05`, `MOD-06`, `MOD-11`
- **Điều kiện tiên quyết:** Lô hàng đã được tạo và có `qr_token` hợp lệ.
- **Tác nhân kích hoạt:** Người dùng quét mã QR trên thùng/pallet hoặc nhập `batch_code`.
- **Luồng chính (Main Flow):**
  1. Người dùng dùng camera (`html5-qrcode`) quét tem QR hoặc nhập mã vào thanh tìm kiếm.
  2. Frontend gọi `GET /api/v1/traceability/qr/{qr_token}` (hoặc `GET /api/v1/traceability/{batch_code}`).
  3. Backend xác thực `qr_token` (`BR-17`), truy vấn thông tin tổng quan lô (`batches`, `products`, `suppliers`), tồn kho hiện tại trên các Bin (`inventory_stocks`), và toàn bộ chuỗi sự kiện bất biến `batch_events` sắp theo `sequence_no ASC`.
  4. Trả về cấu trúc Đồ thị Phả hệ 2 chiều (Backward: Nhà cung cấp → Phiếu nhập → QC; Forward: Putaway → Điều chuyển → Phiếu xuất → Đơn bán hàng) kèm Dòng thời gian chi tiết.
  5. Giao diện hiển thị sơ đồ phả hệ tương tác và cho phép click vào từng Bin để định vị trên 3D Digital Twin (`MOD-13`).
- **Luồng ngoại lệ:**
  - **E1 – `qr_token` giả mạo hoặc không khớp (`BR-17`):** Trả `400 QR_TOKEN_INVALID`.
- **Hậu điều kiện:** Dữ liệu truy xuất đầy đủ 100% chặng đường lô hàng được hiển thị (chỉ đọc, không sửa đổi DB).
- **Liên kết:** `BR-03`, `BR-17` | `FR-04-01`..`FR-04-03`

---

### `UC-14`: Initiate, Approve & Close Batch Recall with Immediate Hold & Impact Quarantine
- **Phân hệ & Nhánh BFD:** `MOD-04`, `MOD-03`, `MOD-06`, `MOD-16`, `MOD-13` (`F1.3` Tồn kho & Truy xuất)
- **Tác nhân chính:** `QC_INSPECTOR` (Khởi tạo), `WAREHOUSE_MANAGER` / `SUPER_ADMIN` (Phê duyệt & Đóng)
- **Tác nhân phụ:** `MOD-18` (`audit_logs`)
- **Điều kiện tiên quyết:** Lô hàng tồn tại trong hệ thống và phát hiện sự cố chất lượng/an toàn nghiêm trọng (cảnh báo từ nhà cung cấp hoặc kiểm định nội bộ).
- **Tác nhân kích hoạt:** `QC_INSPECTOR` hoặc `WAREHOUSE_MANAGER` kích hoạt quy trình thu hồi khẩn cấp cho `batch_id`.
- **Luồng chính (Main Flow):**
  1. **Bước 1 – Khởi tạo & Phong tỏa Tức thì (`Initiate Recall Hold`):**
     - `QC_INSPECTOR` chọn lô hàng, mức độ (`LOW`/`MEDIUM`/`HIGH`/`CRITICAL`) và nhập `reason`, gọi `POST /api/v1/traceability/recalls`.
     - Trong **1 ACID Transaction**: tạo `batch_recalls` (`status = 'OPEN'`), khóa toàn bộ dòng `inventory_stocks` của `batch_id` theo thứ tự `(bin_id ASC, batch_id ASC)`, **chuyển ngay 100% `qty_available` sang `qty_quarantined`** (chặn đứng mọi phân bổ mới tức thì), ghi `RECALL_HOLD` vào `batch_events` và ghi `audit_logs` (`BR-11`).
  2. **Bước 2 – Phê duyệt & Truy vết Tác động Toàn đồ thị (`Approve Recall`):**
     - `WAREHOUSE_MANAGER` (hoặc `SUPER_ADMIN`, khác `initiated_by` theo `BR-15`) gọi `POST /api/v1/traceability/recalls/{id}/approve`.
     - Trong **1 ACID Transaction**: đặt `batch.status = 'RECALLED'`, thực thi truy vấn CTE toàn đồ thị ngược & xuôi trên `inventory_stocks`, `stock_transfer_items`, `outbound_order_items`, `sales_orders`, ghi toàn bộ nút bị ảnh hưởng vào `batch_recall_impacts`, cập nhật `batch_recalls.status = 'IN_PROGRESS'` (hoặc `'CONTAINED'` nếu 100% chưa xuất ra ngoài), ghi `RECALLED` vào `batch_events` và `audit_logs`.
     - Phát cảnh báo mức `CRITICAL` (`WS /ws/alerts`) và sự kiện `BATCH_RECALLED_HIGHLIGHT` (`WS /ws/warehouse/{warehouse_id}`) làm nhấp nháy đỏ toàn bộ Bin chứa lô bị thu hồi trên 3D Digital Twin (`MOD-13`).
  3. **Bước 3 – Đóng Hồ sơ Thu hồi (`Close Recall`):**
     - Sau khi xử lý tiêu hủy/trả nhà cung cấp hoặc thu hồi từ khách hàng xong, quản lý gọi `POST .../close` → `status = 'CLOSED'`, ghi `closed_at`.
- **Luồng ngoại lệ:**
  - **E1 – Vi phạm Maker–Checker (`approved_by == initiated_by`, `BR-15`):** Trả `403 MAKER_CHECKER_VIOLATION`.
  - **E2 – Tạo trùng lệnh thu hồi đang `OPEN`/`IN_PROGRESS` cho cùng 1 lô:** Trả `409 RECALL_ALREADY_ACTIVE`.
- **Hậu điều kiện:** 100% tồn kho khả dụng bị phong tỏa; báo cáo tác động `batch_recall_impacts` đầy đủ đơn hàng/điều chuyển/Bin; cảnh báo `CRITICAL` và hiệu ứng 3D được kích hoạt.
- **Liên kết:** `BR-02`, `BR-03`, `BR-11`, `BR-15`, `BR-16` | `FR-04-04`, `FR-04-05`

---

### `UC-15`: Cycle Count & Inventory Stock Adjustment Approval
- **Phân hệ & Nhánh BFD:** `MOD-06`, `MOD-18` (`F1.3` Tồn kho & Truy xuất)
- **Tác nhân chính:** `INVENTORY_CONTROLLER` (Lập kiểm kê), `WAREHOUSE_MANAGER` (Phê duyệt)
- **Tác nhân phụ:** `MOD-04` (`batch_events`), `MOD-13` (3D Twin WS)
- **Điều kiện tiên quyết:** Cặp `(bin_id, batch_id)` tồn tại trong kho.
- **Tác nhân kích hoạt:** Kiểm kê định kỳ phát hiện chênh lệch hoặc phát hiện hàng hư hỏng/thất thoát tại Bin.
- **Luồng chính (Main Flow):**
  1. `INVENTORY_CONTROLLER` chọn loại điều chỉnh (`CYCLE_COUNT`, `DAMAGE`, `LOSS`, `CORRECTION`), chọn `(bin_id, batch_id)`, nhập số lượng kiểm đếm thực tế `counted_qty >= 0` và `reason`.
  2. Gửi `POST /api/v1/inventory/adjustments`: Backend snapshot `system_qty = qty_on_hand`, tính `delta_qty = counted_qty - system_qty`, lưu `inventory_adjustments` ở trạng thái `PENDING` (hoặc `DRAFT → PENDING`).
  3. `WAREHOUSE_MANAGER` (khác `requested_by`, `BR-15`) xem xét lý do và gọi `POST /api/v1/inventory/adjustments/{id}/approve`.
  4. Trong **1 ACID Transaction** (`BR-02`):
     - Khóa `inventory_stocks` tại `(bin_id, batch_id)`.
     - Kiểm tra bất biến `BR-01`: `counted_qty >= qty_reserved + qty_quarantined` (không thể điều chỉnh giảm xuống thấp hơn hàng đã giữ chỗ/cách ly). Nếu tăng tồn kho (`delta_qty > 0`), kiểm tra sức chứa `BR-05`.
     - Cập nhật `qty_on_hand = counted_qty`, cập nhật `bin.status` (`BR-05`), đánh dấu `inventory_adjustments.status = 'APPROVED'`, `approved_by`, `approved_at`.
     - Ghi `ADJUSTED` vào `batch_events` và snapshot trước/sau vào `audit_logs` (`BR-04`).
  5. Phát WS `BIN_STOCK_UPDATED` lên 3D Digital Twin.
- **Luồng thay thế:**
  - **A1 – Từ chối điều chỉnh:** Quản lý gọi `POST .../reject` → `REJECTED`, tồn kho không đổi.
- **Luồng ngoại lệ:**
  - **E1 – `counted_qty < qty_reserved + qty_quarantined` (`BR-01`):** Trả `409 ADJUSTMENT_BELOW_LOCKED_QTY`.
  - **E2 – Vi phạm Maker–Checker (`approved_by == requested_by`, `BR-15`):** Trả `403 MAKER_CHECKER_VIOLATION`.
- **Hậu điều kiện:** `inventory_stocks`, `inventory_adjustments`, `batch_events` và `audit_logs` khớp 100%; 3D Twin cập nhật.
- **Liên kết:** `BR-01`, `BR-02`, `BR-04`, `BR-05`, `BR-15` | `FR-06-03`, `FR-06-04`

---

### `UC-16`: Interactive 3D Digital Twin Inspection & Filtering
- **Phân hệ & Nhánh BFD:** `MOD-13`, `MOD-05`, `MOD-06` (`F1.5` Digital Twin & Tối ưu thông minh)
- **Tác nhân chính:** Tất cả 7 vai trò có quyền `digital_twin:read`
- **Tác nhân phụ:** WebSocket Server (`WS /ws/warehouse/{warehouse_id}`)
- **Điều kiện tiên quyết:** Kho đã được cấu hình tọa độ 3D (`UC-04`).
- **Tác nhân kích hoạt:** Người dùng mở màn hình 3D Digital Twin và chọn kho làm việc.
- **Luồng chính (Main Flow):**
  1. Frontend gọi `GET /api/v1/digital-twin/warehouses/{warehouse_id}/scene` lấy toàn bộ topology 3D và trạng thái tồn kho hiện hành.
  2. `Three.js` / `React Three Fiber` dựng sàn, docks, zones, racks và toàn bộ bins qua `InstancedMesh` đạt `>= 50 FPS`.
  3. Frontend kết nối `WS /ws/warehouse/{warehouse_id}` để lắng nghe cập nhật thời gian thực từ Backend (`BR-16`).
  4. Người dùng chuyển đổi chế độ màu: `Occupancy %`, `Expiry Heatmap`, `QC/Quarantine`, hoặc `Recall Highlight`, hoặc lọc theo Zone / Sản phẩm / Mã lô.
  5. Người dùng click vào 1 Bin cụ thể trên mô hình 3D → Frontend gọi `GET /api/v1/digital-twin/bins/{bin_id}/inspect` mở Panel chi tiết (tải trọng, thể tích, các lô đang chứa, trạng thái QC, liên kết truy xuất QR).
- **Luồng thay thế:**
  - **A1 – Camera Focus Search:** Nhập `bin_code` hoặc `batch_code` để camera bay mượt đến đúng vị trí Bin trong không gian 3D.
- **Luồng ngoại lệ:**
  - **E1 – Đứt kết nối WebSocket:** Hiển thị huy hiệu "Đang kết nối lại...", tự động reconnect theo exponential backoff và gọi lại API `/scene` để đồng bộ lại trạng thái chuẩn từ DB (`BR-16`).
- **Hậu điều kiện:** Người dùng quan sát chính xác trạng thái vật lý và tồn kho thực tế của kho dưới dạng 3D trực quan.
- **Liên kết:** `BR-16` | `FR-13-01`..`FR-13-06`

---

### `UC-17`: Run Slotting Optimization & Apply Rebalance Plan
- **Phân hệ & Nhánh BFD:** `MOD-14`, `MOD-09`, `MOD-13` (`F1.5` Digital Twin & Tối ưu thông minh)
- **Tác nhân chính:** `INVENTORY_CONTROLLER` (Chạy mô phỏng), `WAREHOUSE_MANAGER` (Chạy & Áp dụng)
- **Tác nhân phụ:** `MOD-18` (`audit_logs`)
- **Điều kiện tiên quyết:** Kho có dữ liệu sản phẩm (`abc_class`), lịch sử xuất 30 ngày và các Bin có tọa độ 3D.
- **Tác nhân kích hoạt:** Quản lý muốn tối ưu lại vị trí hàng bán chạy (nhóm A) ra gần cửa xuất và tầng vừa tầm tay (`is_ergonomic_zone`).
- **Luồng chính (Main Flow):**
  1. Người dùng chọn kho, chọn thuật toán `SLOTTING`, thiết lập trọng số (`w1` khoảng cách, `w2` ergonomic), nhấn "Chạy mô phỏng".
  2. Gửi `POST /api/v1/optimization/slotting`: Backend chụp snapshot bất biến, chạy Thuật toán 1 (`SLOTTING`) một cách tất định (`deterministic`), lưu `optimization_runs` (`COMPLETED`) và danh sách `optimization_recommendations` (`from_bin_id`, `to_bin_id`, `batch_id`, `qty`, `score_delta`, `estimated_travel_saved_m`).
  3. Giao diện hiển thị bảng đề xuất (chỉ số trước/sau, quãng đường tiết kiệm) và vẽ mũi tên mô phỏng trên 3D Digital Twin (`MOD-13`).
  4. `WAREHOUSE_MANAGER` chọn các đề xuất phù hợp và nhấn "Áp dụng kế hoạch" (`POST /api/v1/optimization/runs/{id}/apply`).
  5. Hệ thống kiểm tra lại sức chứa/vùng tương thích hiện tại, tự động sinh các lệnh điều chuyển `stock_transfers` (`transfer_type = 'REBALANCE'`, `MOD-09`), đánh dấu `optimization_runs.status = 'APPLIED'` và ghi `audit_logs` (`BR-19`).
- **Luồng thay thế:**
  - **A1 – Chỉ xem mô phỏng (`INVENTORY_CONTROLLER`):** Dừng ở bước 3 để phân tích mà không sinh lệnh điều chuyển.
- **Luồng ngoại lệ:**
  - **E1 – `INVENTORY_CONTROLLER` cố gọi `/apply`:** Trả `403 PERMISSION_DENIED`.
  - **E2 – Tồn kho đã thay đổi từ lúc mô phỏng đến lúc bấm `Apply` làm Bin đích hết chỗ:** Trả `409 OPTIMIZATION_STALE_SNAPSHOT`, yêu cầu chạy lại mô phỏng.
- **Hậu điều kiện:** Tạo ra các lệnh điều chuyển `REBALANCE` hợp lệ đi qua quy trình chuẩn của `MOD-09` (`UC-12`).
- **Liên kết:** `BR-05`, `BR-06`, `BR-19` | `FR-14-01`, `FR-14-05`

---

### `UC-18`: Run FEFO Pick-Route Optimization
- **Phân hệ & Nhánh BFD:** `MOD-14`, `MOD-08`, `MOD-13` (`F1.5` Digital Twin & Tối ưu thông minh)
- **Tác nhân chính:** `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` (kích hoạt tính toán qua `optimization:run`), `PICKING_DISPATCH_STAFF` (xem lộ trình nhặt hàng qua `optimization:read`)
- **Tác nhân phụ:** `MOD-05` (`outbound_dock_x/z`, `warehouse_bins`)
- **Điều kiện tiên quyết:** Có phiếu xuất hoặc danh sách SKU/lô cần nhặt trong kho có tọa độ 3D.
- **Tác nhân kích hoạt:** Khi phân bổ phiếu xuất (`UC-10`) hoặc `WAREHOUSE_MANAGER` / `INVENTORY_CONTROLLER` cần tính lại lộ trình nhặt hàng tối ưu nhất.
- **Luồng chính (Main Flow):**
  1. `WAREHOUSE_MANAGER` / `INVENTORY_CONTROLLER` (hoặc hệ thống `MOD-08` khi phân bổ) gửi `POST /api/v1/optimization/picking-route` (`optimization:run`) với danh sách hàng cần nhặt và chiến lược `FEFO`/`FIFO`.
  2. Thuật toán 2 (`FEFO_ROUTING`) thực hiện 2 pha: Pha A chọn lô hợp lệ theo thứ tự FEFO/FIFO (`BR-09`); Pha B sắp xếp thứ tự ghé Bin theo thuật toán S-Shape + Nearest-Neighbor xuất phát và kết thúc tại `outbound_dock`.
  3. Trả về `PickTaskPlan[]` theo `sequence_order`, `total_distance_m`, `naive_distance_m` và `% quãng đường tiết kiệm`.
  4. `PICKING_DISPATCH_STAFF` chỉ xem kết quả lộ trình đã sinh qua `GET /api/v1/optimization/runs/{id}` hoặc `GET /api/v1/outbound-orders/{id}` (`optimization:read`) cùng đường đi 3D trực quan trên `MOD-13` để thực hiện (`UC-11`).
- **Luồng ngoại lệ:**
  - **E1 – Không có lô `RELEASED` khả dụng:** Trả về danh sách `shortages[]` rõ ràng, tuyệt đối không phân bổ lô `QUARANTINED`/`EXPIRED`.
  - **E2 – `PICKING_DISPATCH_STAFF` gọi trực tiếp `POST /api/v1/optimization/picking-route`:** Trả `403 PERMISSION_DENIED` (chỉ có quyền `optimization:read`).
- **Hậu điều kiện:** Lộ trình nhặt hàng tối ưu được lưu trong `optimization_runs` (hoặc gán vào `pick_tasks.sequence_order`) và hiển thị trên 3D.
- **Liên kết:** `BR-09`, `BR-16` | `FR-14-02`, `FR-13-04`

---

### `UC-19`: Run Space Utilization & Rack Load Rebalancing
- **Phân hệ & Nhánh BFD:** `MOD-14`, `MOD-05`, `MOD-09` (`F1.5` Digital Twin & Tối ưu thông minh)
- **Tác nhân chính:** `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER`
- **Tác nhân phụ:** `MOD-13` (3D Twin)
- **Điều kiện tiên quyết:** Kho có nhiều Rack và nhiều Bin chứa hàng lẻ/tải trọng lệch nhau.
- **Tác nhân kích hoạt:** Quản lý chạy phân tích tối ưu không gian và cân bằng tải trọng kệ định kỳ.
- **Luồng chính (Main Flow):**
  1. Người dùng gửi `POST /api/v1/optimization/rebalance` cho `warehouse_id`.
  2. Thuật toán 3 (`SPACE_REBALANCE`) rà soát toàn bộ `warehouse_bins` và `warehouse_racks`:
     - Tìm các Bin lẻ cùng `(product_id, batch_id)` có thể dồn chung để giải phóng Bin trống (`bins_freed_count`).
     - Tìm các Rack quá tải (`load_pct > 85%`) để đề xuất chuyển sang Rack tải thấp (`load_pct < 35%`) cùng `zone_type`.
  3. Lưu `optimization_runs` & `optimization_recommendations`, trả về chỉ số `bins_freed_count`, `avg_utilization_before/after`, `rack_load_stddev_before/after`.
  4. `WAREHOUSE_MANAGER` xem trước trên 3D và nhấn `Apply` (`POST .../apply`) để tạo lệnh `stock_transfers` (`REBALANCE`).
- **Luồng ngoại lệ:**
  - **E1 – Không tìm được chuyển dịch nào cải thiện hoặc vi phạm `allow_mixed_batches`:** Trả kết quả rỗng kèm thông báo kho đã cân bằng tốt.
- **Hậu điều kiện:** Đề xuất dồn Bin/giảm lệch tải kệ được ghi nhận; nếu `Apply` sẽ sinh `stock_transfers` hợp lệ (`BR-19`).
- **Liên kết:** `BR-05`, `BR-06`, `BR-19` | `FR-14-03`, `FR-14-05`

---

### `UC-20`: Run Stock-Out & Expiry Anomaly Risk Prediction
- **Phân hệ & Nhánh BFD:** `MOD-14`, `MOD-16` (`F1.5` Digital Twin & Tối ưu thông minh)
- **Tác nhân chính:** `INVENTORY_CONTROLLER`, `WAREHOUSE_MANAGER`
- **Tác nhân phụ:** `MOD-03`, `MOD-06`, `MOD-07`, `MOD-08`
- **Điều kiện tiên quyết:** Có dữ liệu sản phẩm, tồn kho hiện tại và lịch sử nhu cầu xuất kho (hoặc đơn hàng 60 ngày).
- **Tác nhân kích hoạt:** Người dùng chạy phân tích dự báo rủi ro hoặc tác vụ định kỳ kích hoạt.
- **Luồng chính (Main Flow):**
  1. Người dùng gọi `POST /api/v1/optimization/risk-prediction` cho `warehouse_id`.
  2. Thuật toán 4 (`ANOMALY_RISK`) tính EWMA nhu cầu ngày ($\hat{d}, \sigma_d$), `days_of_supply`, `reorder_point` động, chấm điểm `stockout_risk_score` $\in [0, 100]$ cho từng SKU và `expiry_waste_risk_score` $\in [0, 100]$ cho từng lô đang tồn có `expiry_date`.
  3. Hệ thống lưu kết quả vào `optimization_runs` (`COMPLETED`), hiển thị danh sách SKU có nguy cơ đứt hàng trước khi hàng nhập mới về kịp và các lô có nguy cơ hết hạn trước khi tiêu thụ hết.
  4. Với các SKU/lô vượt ngưỡng rủi ro cao (`>= 80`), hệ thống phát sinh cảnh báo tương ứng vào `MOD-16` (tuân thủ chống trùng lặp `BR-18`).
- **Luồng ngoại lệ:**
  - **E1 – SKU chưa có lịch sử xuất kho (`d_hat == 0`):** Trả `days_of_supply = null` an toàn, không phát sinh lỗi chia cho 0 (`ZeroDivisionError`).
- **Hậu điều kiện:** Báo cáo điểm rủi ro định lượng được lưu trữ và cảnh báo sớm được đẩy tới bộ phận kiểm soát tồn kho.
- **Liên kết:** `BR-10`, `BR-18` | `FR-14-04`

---

### `UC-21`: View Executive Dashboard & Live KPIs
- **Phân hệ & Nhánh BFD:** `MOD-01` (`F1.6` Báo cáo & Điều hành)
- **Tác nhân chính:** Tất cả 7 vai trò (dữ liệu tự động phân phạm vi theo vai trò)
- **Tác nhân phụ:** `MOD-06`, `MOD-07`, `MOD-08`, `MOD-10`, `MOD-12`, `MOD-15`, `MOD-16`
- **Điều kiện tiên quyết:** Người dùng đã đăng nhập thành công (`UC-01`).
- **Tác nhân kích hoạt:** Người dùng truy cập trang chủ `/` sau khi đăng nhập hoặc đổi bộ lọc Kho/Thời gian.
- **Luồng chính (Main Flow):**
  1. Frontend gọi `GET /api/v1/dashboard/overview?warehouse_id=...&range=30d`.
  2. Backend kiểm tra vai trò người dùng để xác định phạm vi (`Full` cho Admin/Manager/IC/Auditor; `Scoped` cho Receiving/Picking/QC).
  3. Truy vấn tổng hợp trực tiếp từ các bảng giao dịch gốc (`BR-22`), trả về các thẻ KPI, dữ liệu biểu đồ `Recharts` (xu hướng Nhập–Xuất, lấp đầy theo Zone, cơ cấu trạng thái lô), và danh sách cảnh báo nóng.
  4. Frontend hiển thị theo đúng định dạng `dd/MM/yyyy`, `#,##0.###`, `#,##0 ₫` (`BR-23`).
- **Luồng ngoại lệ:**
  - **E1 – Kho chưa phát sinh giao dịch trong kỳ lọc:** Trả giá trị `0` và trạng thái biểu đồ rỗng sạch sẽ (không lỗi null).
- **Hậu điều kiện:** Dashboard hiển thị số liệu khớp 100% với báo cáo chi tiết ở `MOD-15`.
- **Liên kết:** `BR-22`, `BR-23` | `FR-01-01`..`FR-01-05`

---

### `UC-22`: Generate & Export Reports to Excel/PDF
- **Phân hệ & Nhánh BFD:** `MOD-15` (`F1.6` Báo cáo & Điều hành)
- **Tác nhân chính:** `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR` *(QC)*, `VIEWER_AUDITOR`, `SUPER_ADMIN`
- **Tác nhân phụ:** `MOD-18` (`audit_logs`)
- **Điều kiện tiên quyết:** Người dùng có quyền `report:read` và `report:export` (cho thao tác tải tệp).
- **Tác nhân kích hoạt:** Người dùng vào Trung tâm Báo cáo chọn một trong 6 loại báo cáo (`inventory-summary`, `batch-expiry`, `inbound-outbound`, `supplier-performance`, `qc-summary`, `recall-audit`).
- **Luồng chính (Main Flow):**
  1. Người dùng chọn loại báo cáo, nhập bộ lọc đa tiêu chí (`warehouse_id`, `from_date`, `to_date`, `category_id`, `supplier_id`, `status`) và nhấn "Xem báo cáo".
  2. Backend truy vấn trực tiếp bảng giao dịch gốc bằng `selectinload`/`JOIN` tối ưu (0 N+1 query), trả về dữ liệu chi tiết kèm dòng tổng hợp khớp 100% (`BR-22`).
  3. Người dùng nhấn "Xuất Excel (`.xlsx`)" hoặc "Xuất PDF (`.pdf`)" → `GET /api/v1/reports/export?type=...&format=xlsx|pdf`.
  4. Backend dựng file `.xlsx` bằng `openpyxl` hoặc dựng `.pdf` bằng `reportlab`/`weasyprint` đã nhúng font UTF-8 `DejaVuSans`/`NotoSans` để hiển thị chuẩn 100% dấu tiếng Việt.
  5. Ghi lịch sử xuất báo cáo vào `audit_logs` và trả luồng tải tệp về trình duyệt.
- **Luồng ngoại lệ:**
  - **E1 – `RECEIVING_STAFF` hoặc `PICKING_DISPATCH_STAFF` gọi endpoint `/export`:** Trả `403 PERMISSION_DENIED`.
  - **E2 – Khoảng ngày lọc không hợp lệ (`from_date > to_date`):** Trả `422 VALIDATION_ERROR`.
- **Hậu điều kiện:** Tệp `.xlsx` hoặc `.pdf` tiếng Việt chuẩn được tải xuống thành công; sự kiện xuất được lưu vào `audit_logs`.
- **Liên kết:** `BR-04`, `BR-22`, `BR-23` | `FR-15-01`..`FR-15-03`

---

### `UC-23`: Triage & Acknowledge System Alerts
- **Phân hệ & Nhánh BFD:** `MOD-16` (`F1.6` Báo cáo & Điều hành)
- **Tác nhân chính:** `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF`, `PICKING_DISPATCH_STAFF`, `QC_INSPECTOR`
- **Tác nhân phụ:** WebSocket Server (`WS /ws/alerts`)
- **Điều kiện tiên quyết:** Có cảnh báo được phát sinh trong `alerts` và phân phối qua `alert_deliveries`.
- **Tác nhân kích hoạt:** Chuông thông báo trên Topbar nhận sự kiện `ALERT_CREATED` qua WebSocket hoặc người dùng mở Trung tâm Cảnh báo.
- **Luồng chính (Main Flow):**
  1. Người dùng xem danh sách cảnh báo lọc theo mức độ (`CRITICAL`, `HIGH`, `WARNING`, `INFO`), loại cảnh báo và trạng thái (`OPEN`, `ACKNOWLEDGED`, `RESOLVED`).
  2. Click vào cảnh báo để xem chi tiết đối tượng liên quan (Bin, Sản phẩm, Lô hàng) và đánh dấu đã đọc (`alert_deliveries.is_read = true`).
  3. Nhân viên nhấn "Xác nhận tiếp nhận (`Acknowledge`)" → `POST /api/v1/alerts/{id}/acknowledge`: cập nhật `alerts.status = 'ACKNOWLEDGED'` và `alert_deliveries.acknowledged_at = now()`.
  4. Sau khi sự cố đã được xử lý xong (VD: đã nhập bổ sung, đã cách ly lô lỗi), `WAREHOUSE_MANAGER` nhấn "Đóng cảnh báo (`Resolve`)" → `POST /api/v1/alerts/{id}/resolve`: đặt `alerts.status = 'RESOLVED'`, `resolved_at = now()`.
  5. Phát `ALERT_UPDATED` qua `WS /ws/alerts` để đồng bộ huy hiệu số lượng cảnh báo chưa xử lý.
- **Luồng ngoại lệ:**
  - **E1 – `VIEWER_AUDITOR` gọi `acknowledge` hoặc `resolve`:** Trả `403 PERMISSION_DENIED`.
  - **E2 – Nhân viên vận hành cố gọi `resolve`:** Trả `403 PERMISSION_DENIED` (chỉ có quyền `acknowledge`).
- **Hậu điều kiện:** Trạng thái `alerts` và `alert_deliveries` được cập nhật nhất quán theo thời gian thực.
- **Liên kết:** `BR-18` | `FR-16-01`..`FR-16-03`

---

### `UC-24`: Manage Users, Roles, Permissions & Audit Logs / Settings
- **Phân hệ & Nhánh BFD:** `MOD-17`, `MOD-18` (`F1.1` Quản trị Hệ thống)
- **Tác nhân chính:** `SUPER_ADMIN` (Quản trị toàn phần), `VIEWER_AUDITOR` (Chỉ đọc Audit Log & cấu hình không nhạy cảm)
- **Tác nhân phụ:** `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR` (Chỉ đọc phạm vi được cấp)
- **Điều kiện tiên quyết:** Đã đăng nhập với quyền hợp lệ (`user:*`, `audit:read`, `settings:*`).
- **Tác nhân kích hoạt:** Quản trị viên cần tạo nhân sự mới, thay đổi phân quyền, thu hồi phiên đăng nhập, kiểm tra nhật ký kiểm toán hoặc chỉnh cấu hình hệ thống.
- **Luồng chính (Main Flow):**
  1. **Quản trị Người dùng & RBAC (`MOD-17`):**
     - `SUPER_ADMIN` tạo user mới (`POST /api/v1/users`), gán vai trò trong 7 vai trò chuẩn (`user_roles` kèm `assigned_by`, `assigned_at`).
     - Khi cập nhật vai trò, khóa tài khoản (`is_active = false`), hoặc nhấn "Thu hồi phiên", Backend tăng `users.token_version += 1` và thu hồi toàn bộ `refresh_tokens` của user đó (`BR-20`), đồng thời ghi `audit_logs`.
  2. **Tra cứu Nhật ký Kiểm toán (`MOD-18`):**
     - Người dùng được phép gọi `GET /api/v1/audit-logs` lọc theo `actor_id`, `action`, `entity_type`, `request_id`, ngày giờ; xem JSON diff `old_values` vs `new_values`.
     - Backend tự động giới hạn phạm vi bản ghi trả về theo vai trò (`WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR`).
  3. **Quản lý Cấu hình Hệ thống (`MOD-18`):**
     - `GET /api/v1/settings`: trả về các dòng `is_sensitive = false` cho các vai trò quản lý/kiểm soát/kiểm toán; chỉ trả thêm `is_sensitive = true` cho `SUPER_ADMIN`.
     - `SUPER_ADMIN` cập nhật cấu hình (VD: `enforce_maker_checker`, `inbound_over_tolerance_pct`, `expiry_warning_days`) qua `PUT /api/v1/settings/{key}` / `PATCH /api/v1/settings`, hệ thống ghi snapshot vào `audit_logs`.
- **Luồng ngoại lệ:**
  - **E1 – Bất kỳ vai trò nào khác `SUPER_ADMIN` gọi `POST/PUT/DELETE` trên `/users`, `/roles`, `/settings`:** Trả `403 PERMISSION_DENIED`.
  - **E2 – Bất kỳ hành động nào cố `UPDATE`/`DELETE` trên bảng `audit_logs` (`BR-04`):** Bị chặn tuyệt đối ở cả API (không có endpoint) và PostgreSQL Trigger.
- **Hậu điều kiện:** Quyền hạn RBAC mới có hiệu lực ngay lập tức thông qua `token_version`; mọi thay đổi được ghi dấu vĩnh viễn trong `audit_logs`.
- **Liên kết:** `BR-04`, `BR-15`, `BR-20`, `BR-21` | `FR-17-01`..`FR-17-04`, `FR-18-01`..`FR-18-03`
