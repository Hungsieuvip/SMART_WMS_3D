# ĐẶC TẢ YÊU CẦU CHỨC NĂNG (FUNCTIONAL REQUIREMENTS)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc Lô hàng tích hợp 3D Digital Twin  
**Phiên bản tài liệu:** 1.0 (Theo `SPEC.md` Rev 1.1)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  

---

## 1. Kiến trúc Giao diện Nghiệp vụ & Tiêu chuẩn Chức năng Chung

### 1.1 Phân loại Màn hình: Master–Detail Catalog Forms vs Operational Transaction Forms
Theo tiêu chuẩn Thiết kế Giao diện HTTTQL (`Rubric 1.2`, `Rubric 2.1`), hệ thống tách bạch rõ ràng các loại hình màn hình bên trong **Single Enterprise Main Shell** (Sidebar phân nhánh theo 6 nhánh BFD `F1.1`–`F1.6`, Topbar chọn Kho làm việc, Chuông cảnh báo Realtime, Chuyển đổi Light/Dark Mode):

| Loại màn hình (*Form Classification*) | Đặc điểm UX & Bố cục chuẩn | Các phân hệ / Màn hình áp dụng |
| :--- | :--- | :--- |
| **1. Master–Detail Catalog Forms** *(Form Danh mục cha–con)* | Bố cục 2 vùng (Split/Tree + Detail Table hoặc Header + Child Tabs), quản lý dữ liệu nền ít biến động tức thời nhưng có quan hệ phân cấp/ràng buộc khóa ngoại chặt chẽ, bảo vệ xóa an toàn (`BR-24`). | • `MOD-02`: Danh mục & Sản phẩm (`product_categories` ↔ `products`)<br>• `MOD-05`: Cấu trúc Kho 4 cấp (`warehouses → warehouse_zones → warehouse_racks → warehouse_levels → warehouse_bins`)<br>• `MOD-11`: Nhà cung cấp & Danh mục hàng cung ứng (`suppliers` ↔ `products`/`batches`) |
| **2. Operational Transaction Forms** *(Form Nghiệp vụ tác nghiệp)* | Bố cục chứng từ **Header (Master) + Line Items (Detail)** kèm thanh trạng thái (*State Stepper*), các nút chuyển trạng thái có kiểm soát (`State Guard`), hộp thoại xác nhận (*Confirmation Dialog*), và giao dịch ACID nguyên tử (`BR-02`). | • `MOD-07`: Phiếu Nhập kho (`inbound_orders` + `inbound_order_items` + Putaway Split)<br>• `MOD-08`: Phiếu Xuất kho (`outbound_orders` + `outbound_order_items` + `pick_tasks`)<br>• `MOD-09`: Lệnh Điều chuyển (`stock_transfers` + `stock_transfer_items`)<br>• `MOD-10`: Phiếu Kiểm tra QC (`quality_inspections`)<br>• `MOD-12`: Đơn Bán hàng (`sales_orders` + `sales_order_items`)<br>• `MOD-06` *(Adjustment)*: Phiếu Kiểm kê/Điều chỉnh (`inventory_adjustments`)<br>• `MOD-04` *(Recall)*: Hồ sơ Thu hồi Lô (`batch_recalls` + `batch_recall_impacts`) |
| **3. Core Ledger, 3D Twin & Intelligence Views** | Bảng sổ cái/phả hệ tương tác, Viewport WebGL 3D (`Three.js`/`R3F`), Bảng mô phỏng thuật toán tối ưu hóa. | • `MOD-03`: Quản lý Lô hàng (`batches`)<br>• `MOD-04`: Truy xuất & Quét QR (`batch_events` Timeline & Graph)<br>• `MOD-06`: Sổ cái Tồn kho (`inventory_stocks`)<br>• `MOD-13`: Bản sao số 3D Digital Twin<br>• `MOD-14`: Tối ưu hóa Thông minh (`optimization_runs`) |
| **4. Executive, Reporting & Governance Views** | Bảng điều khiển KPI (`Recharts`), Trung tâm xuất báo cáo (`.xlsx`/`.pdf`), Trung tâm cảnh báo, Quản trị RBAC & Audit Log. | • `MOD-01`: Dashboard Tổng quan<br>• `MOD-15`: Phân tích & Báo cáo<br>• `MOD-16`: Cảnh báo & Thông báo<br>• `MOD-17`: Người dùng & Phân quyền<br>• `MOD-18`: Nhật ký Kiểm toán & Cấu hình |

### 1.2 Quy chuẩn Định dạng, Tìm kiếm & Kiểm tra Hợp lệ 2 Lớp (2-Layer Validation)
1. **Định dạng & Địa phương hóa thống nhất (`BR-23`):**
   - Thời gian lưu ở DB dạng UTC (`TIMESTAMPTZ`), hiển thị thống nhất theo múi giờ `Asia/Ho_Chi_Minh` (`dd/MM/yyyy` cho ngày, `dd/MM/yyyy HH:mm` cho ngày giờ).
   - Số lượng định dạng `#,##0.###` (tối đa 3 chữ số thập phân); tiền tệ VND định dạng `#,##0 ₫`.
2. **Tìm kiếm đa tiêu chí & Phân trang chuẩn:**
   - Mọi danh sách sử dụng phân trang server-side (`page`, `page_size` mặc định `20`, tối đa `100`), sắp xếp (`sort_by`, `sort_dir`), và thanh bộ lọc đa tiêu chí (từ khóa, khoảng ngày, kho, trạng thái, danh mục).
3. **Kiểm tra hợp lệ 2 lớp (`BR-21`):**
   - **Lớp 1 (Frontend – Zod + React Hook Form):** Kiểm tra tức thì trường bắt buộc, kiểu dữ liệu, độ dài chuỗi, số dương (`qty > 0`), thứ tự ngày (`expiry_date > manufactured_date`), định dạng email/SĐT trước khi gửi request.
   - **Lớp 2 (Backend – Pydantic v2 + Domain Service Invariants):** Xác thực lại toàn bộ schema đầu vào, kiểm tra ràng buộc nghiệp vụ liên bảng trong giao dịch DB (tồn kho khả dụng `BR-01`, sức chứa Bin/Level/Rack `BR-05`, tương thích vùng lưu trữ `BR-06`, chính sách đơn lô `BR-07`, Maker–Checker `BR-15`, khóa bi quan `BR-02`).

---

## 2. Đặc tả Chức năng Chi tiết theo 18 Phân hệ (`MOD-01` .. `MOD-18`)

---

### `MOD-01` — Tổng quan & Bảng điều khiển (*Dashboard & Executive Overview*)
- **Nhánh BFD:** `F1.6` Báo cáo & Điều hành | **Loại màn hình:** Executive View  
- **Bảng dữ liệu liên quan:** Đọc tổng hợp (*Read-only Facade*) từ `inventory_stocks`, `batches`, `inbound_orders`, `outbound_orders`, `quality_inspections`, `sales_orders`, `alerts`, `warehouse_bins`  
- **Use Case & Business Rules liên kết:** `UC-21` | `BR-22`, `BR-23`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-01-01`** | **Hiển thị Thẻ KPI Tổng quan** | Hiển thị tối thiểu 6 thẻ KPI theo kho đang chọn (hoặc toàn hệ thống): Tổng giá trị & số lượng tồn kho khả dụng (`qty_available`), Tỷ lệ lấp đầy không gian kho (`% Occupancy`), Số phiếu nhập/xuất đang xử lý trong ngày, Số lô chờ QC (`PENDING_QC`), Số lô cận hạn (`<= expiry_warning_days`) & hết hạn, Số cảnh báo `HIGH`/`CRITICAL` đang mở. |
| **`FR-01-02`** | **Biểu đồ Xu hướng & Sức chứa** | Sử dụng `Recharts` hiển thị: (1) Biểu đồ cột/đường lưu lượng Nhập – Xuất 14/30 ngày gần nhất; (2) Biểu đồ tỷ lệ lấp đầy theo từng `warehouse_zones` (`AMBIENT`, `COLD`, `FROZEN`, `HAZMAT`, `QUARANTINE`); (3) Phân bố trạng thái lô hàng (`RELEASED`, `PENDING_QC`, `QUARANTINED`, `EXPIRED`, `RECALLED`). |
| **`FR-01-03`** | **Danh sách Tác vụ Nhanh & Cảnh báo Nóng** | Hiển thị danh sách rút gọn các phiếu chờ phê duyệt, lô sắp hết hạn trong 7/30 ngày, và 5 cảnh báo mới nhất kèm liên kết điều hướng trực tiếp tới phân hệ xử lý (`MOD-04`, `MOD-07`, `MOD-08`, `MOD-10`, `MOD-16`). |
| **`FR-01-04`** | **Phân tách Phạm vi Hiển thị theo Vai trò (Role-Scoped Dashboard)** | Backend `GET /api/v1/dashboard/overview` tự động lọc KPI theo vai trò: `RECEIVING_STAFF` chỉ nhận KPI & hàng chờ Nhập kho/Putaway; `PICKING_DISPATCH_STAFF` chỉ nhận KPI `pick_tasks` & Xuất kho; `QC_INSPECTOR` chỉ nhận KPI QC/Cách ly/Thu hồi; các vai trò quản lý/kiểm toán xem toàn cảnh. |
| **`FR-01-05`** | **Bộ lọc Đa tiêu chí Dashboard** | Cho phép lọc theo `warehouse_id` (tất cả kho hoặc 1 kho cụ thể) và khoảng thời gian (`7d`, `30d`, `90d`, hoặc tùy chọn `from_date`–`to_date`). Dữ liệu KPI khớp 100% với báo cáo `MOD-15` (`BR-22`). |

---

### `MOD-02` — Quản lý Sản phẩm & Danh mục (*Product & Category Management*)
- **Nhánh BFD:** `F1.2` Quản lý Danh mục | **Loại màn hình:** Master–Detail Catalog Form  
- **Bảng dữ liệu liên quan:** `product_categories`, `products`, `suppliers`  
- **Use Case & Business Rules liên kết:** `UC-02` | `BR-06`, `BR-21`, `BR-24`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-02-01`** | **Quản lý Cây Danh mục Sản phẩm (`product_categories`)** | CRUD danh mục phân cấp cha–con (`parent_id`), cấu hình thuộc tính mặc định kế thừa xuống sản phẩm: `requires_qc` (bắt buộc kiểm tra chất lượng khi nhập), `requires_expiry` (bắt buộc có hạn sử dụng), và `storage_requirement` (`AMBIENT`, `COLD`, `FROZEN`, `HAZMAT`, `QUARANTINE`). |
| **`FR-02-02`** | **Quản lý Danh mục Sản phẩm (`products` Master–Detail)** | Tạo/sửa/xem chi tiết sản phẩm theo cấu trúc Master–Detail (thông tin chung, thông số vật lý `unit_weight_kg`, `unit_volume_m3`, cấu hình tồn kho `safety_stock`, `min_stock_level`, `reorder_point`, `lead_time_days`, `abc_class` A/B/C, `tracking_strategy` `FEFO`/`FIFO`, `default_supplier_id`). |
| **`FR-02-03`** | **Tìm kiếm & Lọc Đa tiêu chí Sản phẩm** | Tìm kiếm theo `sku`, `barcode`, `name`; lọc theo `category_id` (bao gồm danh mục con), `storage_type`, `tracking_strategy` (`FEFO`/`FIFO`), `abc_class`, `is_active`, và trạng thái tồn kho dưới mức tối thiểu (`below_min_stock`). |
| **`FR-02-04`** | **Kiểm tra Hợp lệ 2 Lớp Sản phẩm** | Layer 1 (Zod) + Layer 2 (Pydantic/Domain): `sku` và `barcode` duy nhất không trùng lặp (`409 CONFLICT`), `unit_weight_kg > 0`, `unit_volume_m3 > 0`, `lead_time_days >= 0`, `safety_stock >= 0`, `min_stock_level >= 0`, `reorder_point >= safety_stock`. |
| **`FR-02-05`** | **Bảo vệ Xóa An toàn (`BR-24`)** | Không cho phép xóa cứng (`DELETE`) sản phẩm đã có bản ghi `batches` hoặc `inventory_stocks` hoặc chứng từ liên quan (`409 CONFLICT`). Chỉ hỗ trợ vô hiệu hóa mềm (`is_active = false`) sau khi kiểm tra điều kiện an toàn. |

---

### `MOD-03` — Quản lý Lô hàng (*Batch & Lot Management*)
- **Nhánh BFD:** `F1.3` Tồn kho & Truy xuất | **Loại màn hình:** Core Domain Ledger View  
- **Bảng dữ liệu liên quan:** `batches`, `batch_events`, `products`, `suppliers`  
- **Use Case & Business Rules liên kết:** `UC-06`, `UC-07`, `UC-13`, `UC-14` | `BR-03`, `BR-08`, `BR-10`, `BR-17`, `BR-21`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-03-01`** | **Tạo & Quản lý Hồ sơ Lô hàng (`batches`)** | Tự động hoặc thủ công khởi tạo lô với `batch_code` duy nhất, liên kết `product_id`, `supplier_id`, `supplier_lot_code`, `manufactured_date`, `expiry_date`, `unit_cost`, `initial_qty`, và sinh token định danh duy nhất `qr_token` (`BR-17`). |
| **`FR-03-02`** | **Quản lý Vòng đời Trạng thái Lô & QC** | Theo dõi chặt chẽ hai trục trạng thái: `qc_status` (`PENDING_QC`, `PASSED`, `FAILED`, `CONDITIONAL`) và `status` (`PENDING_QC`, `RELEASED`, `QUARANTINED`, `EXPIRED`, `RECALLED`, `DEPLETED`). Mọi chuyển đổi trạng thái phải tuân theo State Guard và tự động ghi `batch_events`. |
| **`FR-03-03`** | **Cơ chế Tự động Khóa Hàng Hết Hạn (`BR-10`)** | Tác vụ nền định kỳ và kiểm tra tức thì khi đọc (*on-read guard*) đối với các lô có `expiry_date <= CURRENT_DATE`: tự động chuyển `batch.status = 'EXPIRED'`, chuyển toàn bộ `qty_available` sang `qty_quarantined` trong `inventory_stocks`, ghi `QUARANTINED` vào `batch_events`, và phát sinh cảnh báo `HIGH` (`MOD-16`). |
| **`FR-03-04`** | **Kiểm tra Hợp lệ Ngày & Số lượng Lô** | Nếu sản phẩm thuộc danh mục `requires_expiry = true` thì `expiry_date` bắt buộc nhập; nếu có cả `manufactured_date` và `expiry_date` thì bắt buộc `expiry_date > manufactured_date`; `initial_qty > 0`, `unit_cost >= 0`. |
| **`FR-03-05`** | **Tìm kiếm & Lọc Lô hàng** | Lọc theo `batch_code`, `supplier_lot_code`, `product_id`, `supplier_id`, `status`, `qc_status`, khoảng ngày hết hạn (`expiry_from`–`expiry_to`), chỉ lọc lô cận hạn (`expiring_within_days`). |

---

### `MOD-04` — Truy xuất Nguồn gốc & Mã QR (*Batch Traceability & QR Code*)
- **Nhánh BFD:** `F1.3` Tồn kho & Truy xuất | **Loại màn hình:** Core Domain Graph & Operational Recall Form  
- **Bảng dữ liệu liên quan:** `batches`, `batch_events`, `batch_recalls`, `batch_recall_impacts`, `inventory_stocks`, `stock_transfer_items`, `outbound_order_items`, `sales_orders`  
- **Use Case & Business Rules liên kết:** `UC-13`, `UC-14` | `BR-03`, `BR-11`, `BR-15`, `BR-17`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-04-01`** | **Sinh & In Nhãn Mã QR Chống Giả mạo (`BR-17`)** | Endpoint `GET /api/v1/batches/{id}/qr` trả về payload QR chứa `{batch_code, product_sku, qr_token}` (kèm chữ ký/HMAC prefix) dưới dạng SVG/PNG sẵn sàng in tem nhãn dán lên pallet/thùng hàng. |
| **`FR-04-02`** | **Quét QR & Tra cứu Nhanh (`Scan Lookup`)** | Hỗ trợ quét trực tiếp bằng camera (`html5-qrcode`) hoặc nhập mã/đầu đọc barcode vào `/api/v1/traceability/qr/{qr_token}` hoặc `/api/v1/traceability/{batch_code}`. Từ chối tức thì nếu `qr_token` không hợp lệ/giả mạo. |
| **`FR-04-03`** | **Hiển thị Đồ thị Phả hệ & Dòng thời gian Lô (`Batch Genealogy`)** | Dựng cây truy xuất 2 chiều từ dữ liệu bất biến `batch_events` (`BR-03`) + Read-only Traceability Port: **Truy ngược (Backward)** về Nhà cung cấp, Phiếu nhập (`MOD-07`), Phiếu QC (`MOD-10`), và **Truy xuôi (Forward)** qua từng lần Putaway, Điều chuyển (`MOD-09`), Vị trí Bin hiện tại (`MOD-06`), Phiếu xuất (`MOD-08`), và Đơn hàng khách hàng (`MOD-12`). |
| **`FR-04-04`** | **Quy trình Thu hồi Lô 2 Bước — Bước 1: Khởi tạo & Phong tỏa Tức thì (`RECALL_HOLD`)** | Khi `QC_INSPECTOR` / `WAREHOUSE_MANAGER` khởi tạo thu hồi (`POST /api/v1/traceability/recalls` với `severity`, `reason`), hệ thống tạo `batch_recalls` (`status = 'OPEN'`) và **ngay lập tức trong cùng transaction** khóa 100% `qty_available` còn lại của lô đó trên mọi `inventory_stocks` chuyển sang `qty_quarantined`, ghi sự kiện `RECALL_HOLD` vào `batch_events` để chặn tuyệt đối mọi phân bổ xuất kho mới (`BR-11`). |
| **`FR-04-05`** | **Quy trình Thu hồi Lô 2 Bước — Bước 2: Phê duyệt, Báo cáo Tác động & Đóng (`Approve & Close`)** | Người phê duyệt (`WAREHOUSE_MANAGER` / `SUPER_ADMIN`, khác `initiated_by` theo `BR-15`) gọi `POST /api/v1/traceability/recalls/{id}/approve`: chuyển `batch.status = 'RECALLED'`, thực thi truy vết CTE toàn đồ thị lưu kết quả vào `batch_recall_impacts` (`BIN_STOCK`, `TRANSFER`, `OUTBOUND_ORDER`, `SALES_ORDER`), chuyển `batch_recalls.status` → `'IN_PROGRESS'` / `'CONTAINED'`, ghi `RECALLED` vào `batch_events`, phát cảnh báo `CRITICAL` (`MOD-16`) và tín hiệu WebSocket làm nổi bật màu đỏ nhấp nháy trên 3D Digital Twin (`MOD-13`). Sau khi xử lý xong hậu quả, quản lý gọi `close` (`status = 'CLOSED'`, `closed_at`). |

---

### `MOD-05` — Quản lý Kho & Cấu trúc Zone/Rack/Level/Bin (*Warehouse & 3D Topology Management*)
- **Nhánh BFD:** `F1.2` Quản lý Danh mục | **Loại màn hình:** Master–Detail Catalog Form (4-Level Tree + 3D Config)  
- **Bảng dữ liệu liên quan:** `warehouses`, `warehouse_zones`, `warehouse_racks`, `warehouse_levels`, `warehouse_bins`, `inventory_stocks`  
- **Use Case & Business Rules liên kết:** `UC-04` | `BR-05`, `BR-06`, `BR-07`, `BR-16`, `BR-24`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-05-01`** | **Quản lý Phân cấp Kho 4 Cấp (`Zone → Rack → Level → Bin`)** | Quản lý đầy đủ thông tin kho (`warehouses` kèm kích thước sàn `floor_width_m`, `floor_depth_m`, `ceiling_height_m`, tọa độ cửa nhập `inbound_dock_x/z`, cửa xuất `outbound_dock_x/z`) và cấu trúc cây 4 cấp trực thuộc: `warehouse_zones` → `warehouse_racks` → `warehouse_levels` → `warehouse_bins`. |
| **`FR-05-02`** | **Quản lý Tọa độ 3D & Thuộc tính Vật lý** | Lưu trữ và validate tọa độ 3D (`pos_x`, `pos_y`, `pos_z`, `width_m`, `height_m`, `depth_m`, `rotation_y_deg`) cho Zone/Rack/Level/Bin phục vụ dựng cảnh 3D Digital Twin (`BR-16`). Đồng thời cấu hình giới hạn tải trọng/thể tích (`max_load_kg` ở Rack & Level; `max_weight_kg`, `max_volume_m3` ở Bin), cờ `is_ergonomic_zone` (cho thuật toán Slotting), và `allow_mixed_batches` (`BR-07`). |
| **`FR-05-03`** | **Phân loại Khu vực & Loại Bin** | Hỗ trợ `zone_type` (`AMBIENT`, `COLD`, `FROZEN`, `HAZMAT`, `QUARANTINE`, `STAGING`) kèm dải nhiệt độ `temp_min_c`–`temp_max_c`, và `bin_type` (`STANDARD`, `PALLET`, `COLD`, `QUARANTINE`, `PICK_FACE`, `STAGING`). |
| **`FR-05-04`** | **Quản lý Trạng thái Bin & Tự động chuyển `FULL` (`BR-05`)** | Cho phép khóa/bảo trì Bin (`BLOCKED`, `MAINTENANCE`) hoặc kích hoạt (`ACTIVE`). Hệ thống tự động cập nhật `bin.status = 'FULL'` khi sức chứa còn lại về `<= 0` (hoặc đạt ngưỡng `>= 99%`) và tự động hồi phục về `'ACTIVE'` khi tồn kho giảm xuống dưới ngưỡng (không ghi đè `'BLOCKED'`/`'MAINTENANCE'`). |
| **`FR-05-05`** | **Bảo vệ Xóa & Duy trì Toàn vẹn Tọa độ (`BR-24`)** | Cấm xóa Bin/Level/Rack/Zone/Kho nếu bất kỳ Bin con nào đang có `qty_on_hand > 0` hoặc tham chiếu trong chứng từ mở (`409 CONFLICT`). Duy trì đồng bộ cột `warehouse_bins.warehouse_id` nhất quán với `warehouse_zones.warehouse_id`. |

---

### `MOD-06` — Quản lý Tồn kho (*Inventory & Stock Ledger Management*)
- **Nhánh BFD:** `F1.3` Tồn kho & Truy xuất | **Loại màn hình:** Core Stock View + Operational Transaction Form (`inventory_adjustments`)  
- **Bảng dữ liệu liên quan:** `inventory_stocks`, `inventory_adjustments`, `batch_events`, `warehouse_bins`, `batches`, `products`  
- **Use Case & Business Rules liên kết:** `UC-15` | `BR-01`, `BR-02`, `BR-05`, `BR-15`, `BR-22`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-06-01`** | **Theo dõi Tồn kho 4 Thành phần theo Bin & Lô (`BR-01`)** | Hiển thị chi tiết tồn kho theo cặp `(bin_id, batch_id)`: `qty_on_hand` (tồn thực tế), `qty_reserved` (đã giữ chỗ cho đơn xuất/điều chuyển), `qty_quarantined` (đang cách ly QC/hết hạn/thu hồi), và `qty_available = qty_on_hand - qty_reserved - qty_quarantined`. Đảm bảo bất biến không âm tại cả Service và PostgreSQL `CHECK`. |
| **`FR-06-02`** | **Sổ cái Biến động Tồn kho Thời gian thực (`Stock Ledger`)** | Cung cấp màn hình tra cứu lịch sử xuất–nhập–tồn từ `batch_events` (`GET /api/v1/inventory/ledger`), lọc theo kho, sản phẩm, lô, bin, loại sự kiện (`RECEIVED`, `PUTAWAY`, `PICKED`, `DISPATCHED`, `TRANSFER_IN/OUT`, `ADJUSTED`...) và khoảng thời gian. |
| **`FR-06-03`** | **Kiểm kê Định kỳ & Yêu cầu Điều chỉnh Tồn kho (`Cycle Count & Adjustments`)** | Cho phép `INVENTORY_CONTROLLER` lập phiếu `inventory_adjustments` (`CYCLE_COUNT`, `DAMAGE`, `LOSS`, `CORRECTION`), tự động snapshot `system_qty` tại thời điểm lập, nhập `counted_qty`, tính `delta_qty = counted_qty - system_qty`, nhập `reason` và gửi duyệt (`DRAFT → PENDING`). |
| **`FR-06-04`** | **Phê duyệt/Từ chối Điều chỉnh theo Maker–Checker (`BR-15`, `BR-02`)** | `WAREHOUSE_MANAGER` (khác `requested_by`) phê duyệt (`APPROVED`) hoặc từ chối (`REJECTED`). Khi phê duyệt: dùng `SELECT ... FOR UPDATE` khóa hàng `(bin_id, batch_id)`, kiểm tra `counted_qty >= qty_reserved + qty_quarantined` (không được điều chỉnh giảm xuống dưới lượng đã giữ chỗ/cách ly), cập nhật `inventory_stocks`, tính lại `bin.status` (`BR-05`), ghi `ADJUSTED` vào `batch_events`, ghi `audit_logs`, và phát WS cập nhật 3D. |
| **`FR-06-05`** | **Tìm kiếm & Lọc Đa tiêu chí Tồn kho** | Lọc theo `warehouse_id`, `zone_id`, `bin_code`, `product_id`/`sku`, `batch_code`, `batch_status`, tình trạng `qty_available > 0`, `qty_quarantined > 0`, sắp xếp theo tồn kho giảm dần hoặc hạn sử dụng gần nhất. |

---

### `MOD-07` — Quản lý Nhập kho (*Inbound Management*)
- **Nhánh BFD:** `F1.4` Vận hành Kho & Đơn hàng | **Loại màn hình:** Operational Transaction Form (Master–Detail)  
- **Bảng dữ liệu liên quan:** `inbound_orders`, `inbound_order_items`, `batches`, `batch_events`, `inventory_stocks`, `quality_inspections`, `warehouse_bins`  
- **Use Case & Business Rules liên kết:** `UC-05`, `UC-06`, `UC-08` | `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-08`, `BR-12`, `BR-13`, `BR-15`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-07-01`** | **Lập & Phê duyệt Phiếu Nhập kho (`DRAFT → CONFIRMED`)** | Tạo phiếu nhập (`inbound_orders` + danh sách `inbound_order_items` gồm sản phẩm, `expected_qty`, `unit_price`, `target_bin_id` gợi ý), tự động tính `total_amount`. Phê duyệt phiếu chuyển trạng thái `DRAFT → CONFIRMED` (áp dụng `BR-15` nếu bật Maker–Checker). |
| **`FR-07-02`** | **Tiếp nhận Hàng vào Khu vực `STAGING`/`QUARANTINE` (`Receive`)** | Nhân viên nhập kho thực hiện nhận hàng (`CONFIRMED → RECEIVING`). Hệ thống kiểm tra dung sai nhận dư (`received_qty <= expected_qty * (1 + inbound_over_tolerance_pct)` theo `BR-12`). Mỗi dòng hàng nhận tạo bản ghi `batches` + `qr_token` (`MOD-03`/`MOD-04`), cộng `qty_on_hand` vào `STAGING` Bin (nếu `requires_qc = false`, `batch.status = 'RELEASED'`) hoặc `QUARANTINE` Bin với `qty_quarantined = received_qty` (nếu `requires_qc = true`, chuyển phiếu sang `QC_PENDING` và tự động tạo phiếu chờ QC ở `MOD-10` theo `BR-06`, `BR-08`). Ghi `RECEIVED` vào `batch_events`. |
| **`FR-07-03`** | **Cất hàng Lên Kệ & Hỗ trợ Chia nhiều Bin (`Split Putaway`)** | Đối với lượng hàng đã đạt chuẩn (`RELEASED` / `accepted_qty > 0`), nhân viên chọn 1 hoặc nhiều Bin lưu trữ đích (`allocations: [{to_bin_id, quantity}]`). Hệ thống kiểm tra nghiêm ngặt: tổng lượng Putaway không vượt lượng đang chờ ở `STAGING`/`QUARANTINE`, tương thích `storage_type == zone_type` (`BR-06`), tải trọng & thể tích Bin/Level/Rack (`BR-05`), và chính sách `allow_mixed_batches` (`BR-07`). Chuyển hàng trong 1 ACID transaction, ghi từng dòng `PUTAWAY` vào `batch_events`, đồng thời phát WS cập nhật 3D Digital Twin. Khi toàn bộ hàng hợp lệ đã cất xong, phiếu chuyển `PUTAWAY → COMPLETED`. |
| **`FR-07-04`** | **Hủy Phiếu Nhập Hợp lệ** | Cho phép hủy (`CANCELLED`) chỉ khi phiếu đang ở `DRAFT` hoặc `CONFIRMED` (chưa phát sinh nhận hàng vật lý). Chặn hủy với `409 CONFLICT` nếu đã có hàng nhận (`RECEIVING`/`QC_PENDING`/`PUTAWAY`/`COMPLETED`). |
| **`FR-07-05`** | **Tìm kiếm & Lọc Phiếu Nhập kho** | Tìm theo `order_code`, nhà cung cấp (`supplier_id`), kho (`warehouse_id`), trạng thái (`status`), khoảng ngày dự kiến (`expected_date`) và ngày nhận (`received_at`). |

---

### `MOD-08` — Quản lý Xuất kho FIFO/FEFO (*Outbound Management*)
- **Nhánh BFD:** `F1.4` Vận hành Kho & Đơn hàng | **Loại màn hình:** Operational Transaction Form (Master–Detail)  
- **Bảng dữ liệu liên quan:** `outbound_orders`, `outbound_order_items`, `pick_tasks`, `inventory_stocks`, `batch_events`, `sales_orders`, `sales_order_items`  
- **Use Case & Business Rules liên kết:** `UC-10`, `UC-11`, `UC-18` | `BR-01`, `BR-02`, `BR-09`, `BR-13`, `BR-15`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-08-01`** | **Lập & Phê duyệt Phiếu Xuất kho (`DRAFT → APPROVED`)** | Tạo phiếu xuất độc lập hoặc sinh từ Đơn bán hàng `MOD-12` (`sales_order_id`), chọn chiến lược lấy hàng `FEFO` (mặc định cho hàng có hạn dùng) hoặc `FIFO`. Phê duyệt theo Maker–Checker (`approved_by != requested_by`, `BR-15`). |
| **`FR-08-02`** | **Phân bổ Tồn kho Tự động theo FEFO/FIFO (`Allocate`)** | Khi gọi `POST /api/v1/outbound-orders/{id}/allocate`, hệ thống khóa bi quan các dòng `inventory_stocks` khả dụng (`BR-02`), chỉ chọn lô `status == 'RELEASED'` và chưa hết hạn (`BR-09`), sắp xếp theo `(expiry_date ASC NULLS LAST, received_at ASC, bin_code ASC)` cho `FEFO` (hoặc `received_at ASC` cho `FIFO`), tự động chia tách qua nhiều Bin nếu 1 Bin không đủ. Tăng `qty_reserved`, sinh danh sách `pick_tasks` theo thứ tự lộ trình tối ưu từ `MOD-14` (`sequence_order`), ghi `RESERVED` vào `batch_events`, chuyển phiếu sang `ALLOCATED`. Nếu tổng `qty_available` không đủ → rollback 100% và trả `409 INVENTORY_INSUFFICIENT_STOCK`. |
| **`FR-08-03`** | **Thực thi Tác vụ Nhặt hàng có Hướng dẫn (`Guided Pick Tasks`)** | Nhân viên kho bắt đầu tác vụ (`start` → `IN_PROGRESS`, chuyển phiếu sang `PICKING`), quét QR xác nhận đúng `batch_code` & `bin_code`, sau đó xác nhận hoàn thành (`complete` → `COMPLETED`) hoặc báo thiếu hàng thực tế (`short-pick` → `SHORT_PICKED`). Khi `SHORT_PICKED` (`qty_picked < qty_to_pick`), hệ thống **ngay lập tức giải phóng** phần chênh lệch `qty_to_pick - qty_picked` từ `qty_reserved` về `qty_available`, ghi `SHORT_PICKED` vào `batch_events` và tạo cảnh báo `HIGH` (`BR-13`). |
| **`FR-08-04`** | **Đóng gói, Xuất kho & Đồng bộ Đơn bán (`Pack & Dispatch`)** | Khi tất cả `pick_tasks` đã kết thúc (`COMPLETED`/`SHORT_PICKED`), nhân viên thực hiện `pack` (`PACKED`) và `dispatch` (`DISPATCHED`). Tại bước `dispatch`: trừ đồng thời `qty_on_hand` và `qty_reserved` theo `qty_picked`, cập nhật lại `bin.status` nếu hết `FULL` (`BR-05`), ghi `PICKED` & `DISPATCHED` vào `batch_events`, cập nhật `sales_order_items.shipped_qty` & `sales_orders.status = 'SHIPPED'` (`BR-13`), và phát WS cập nhật 3D Digital Twin. |
| **`FR-08-05`** | **Hủy Phiếu Xuất & Hoàn trả Giữ chỗ (`Cancel Release`)** | Nếu hủy phiếu ở trạng thái `ALLOCATED` (trước khi `DISPATCHED`), hệ thống giải phóng toàn bộ `qty_reserved` còn lại về `qty_available`, hủy các `pick_tasks` mở, và ghi `RELEASED` vào `batch_events` (`BR-13`). |

---

### `MOD-09` — Quản lý Điều chuyển Nội bộ (*Stock Transfer Management*)
- **Nhánh BFD:** `F1.4` Vận hành Kho & Đơn hàng | **Loại màn hình:** Operational Transaction Form (Master–Detail)  
- **Bảng dữ liệu liên quan:** `stock_transfers`, `stock_transfer_items`, `inventory_stocks`, `batch_events`, `warehouse_bins`  
- **Use Case & Business Rules liên kết:** `UC-12`, `UC-17`, `UC-19` | `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-13`, `BR-14`, `BR-15`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-09-01`** | **Tạo Lệnh Điều chuyển Đa loại hình** | Hỗ trợ 3 loại hình: `INTRA_WAREHOUSE` (chuyển Bin trong cùng kho), `INTER_WAREHOUSE` (chuyển giữa 2 kho, ví dụ `WH-HCM-01 ↔ WH-HN-02`), và `REBALANCE` (tự động tạo từ kết quả áp dụng tối ưu `MOD-14`). |
| **`FR-09-02`** | **Phê duyệt & Giữ chỗ Tồn kho Nguồn (`Approve & Reserve`)** | Khi phê duyệt (`DRAFT → APPROVED`, tuân thủ `BR-15`), hệ thống khóa bi quan `(from_bin_id, batch_id)`, kiểm tra `qty_available >= quantity`, đồng thời kiểm tra trước điều kiện tương thích vùng (`BR-06`), đơn lô (`BR-07`) và sức chứa của `to_bin_id` (`BR-05`), sau đó tăng `qty_reserved` tại `from_bin_id` và ghi `RESERVED` (`BR-14`). |
| **`FR-09-03`** | **Xuất Điều chuyển (`Dispatch / IN_TRANSIT`) & Hủy Giải phóng** | Chuyển lệnh sang `IN_TRANSIT` khi hàng rời Bin nguồn (ghi `TRANSFER_OUT`). Nếu hủy khi đang `APPROVED`, hoàn trả 100% `qty_reserved` về `qty_available` (`RELEASED`, `BR-13`). |
| **`FR-09-04`** | **Nhận hàng tại Đích & Xử lý Sai lệch Nhận thiếu (`Complete & Variance`)** | Tại kho/Bin đích, nhân viên xác nhận thực nhận `received_qty <= quantity` (`COMPLETED`). Trong 1 ACID transaction (khóa `(bin_id, batch_id)` theo thứ tự tăng dần `BR-02` tránh deadlock): trừ `qty_on_hand` và `qty_reserved` tại nguồn đi `quantity`; cộng `qty_on_hand` tại đích thêm `received_qty`; cập nhật `bin.status` hai đầu (`BR-05`); ghi `TRANSFER_IN` vào `batch_events`. Nếu `received_qty < quantity`, phần chênh lệch `quantity - received_qty` được ghi nhận minh bạch trong `batch_events` (kèm metadata sai lệch) và tự động tạo cảnh báo mức `HIGH` (`BR-14`). |

---

### `MOD-10` — Kiểm soát Chất lượng (*Quality Control & Inspection*)
- **Nhánh BFD:** `F1.4` Vận hành Kho & Đơn hàng | **Loại màn hình:** Operational Transaction Form  
- **Bảng dữ liệu liên quan:** `quality_inspections`, `batches`, `batch_events`, `inventory_stocks`, `alerts`  
- **Use Case & Business Rules liên kết:** `UC-07` | `BR-02`, `BR-08`, `BR-15`, `BR-16`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-10-01`** | **Quản lý Hàng đợi & Checklist Kiểm tra QC** | Tự động tạo hoặc cho phép tạo phiếu `quality_inspections` (`INBOUND`, `TRANSFER`, `PERIODIC`, `COMPLAINT`) với `checklist_json` linh hoạt (cảm quan bao bì, nhiệt độ bảo quản, chứng từ COA, hạn sử dụng). |
| **`FR-10-02`** | **Xử lý 3 Kết quả QC (`PASS`, `FAIL`, `CONDITIONAL_PASS`) (`BR-08`)** | • **`PASS`** (`failed_qty == 0`, `passed_qty == inspected_qty`): Cập nhật `batch.qc_status = 'PASSED'`, `batch.status = 'RELEASED'`, giải phóng `qty_quarantined` về `qty_available`, ghi `QC_PASSED` vào `batch_events`.<br>• **`FAIL`** (`passed_qty == 0`): Cập nhật `batch.qc_status = 'FAILED'`, `batch.status = 'QUARANTINED'`, giữ nguyên toàn bộ trong `qty_quarantined`, ghi `QC_FAILED` vào `batch_events`, sinh cảnh báo `HIGH` (`MOD-16`).<br>• **`CONDITIONAL_PASS` (Đạt một phần)**: `passed_qty > 0` và `failed_qty >= 0` (`passed_qty + failed_qty == inspected_qty`). Hệ thống tách: giải phóng `passed_qty` sang `qty_available` để cho phép Putaway (`batch.qc_status = 'CONDITIONAL'`, `batch.status = 'RELEASED'`), giữ nguyên `failed_qty` trong `qty_quarantined` tại `QUARANTINE` Bin, ghi `QC_CONDITIONAL` vào `batch_events`. |
| **`FR-10-03`** | **Ghi đè Kết quả QC theo Maker–Checker (`QC Override`)** | Cho phép `WAREHOUSE_MANAGER` hoặc `SUPER_ADMIN` gọi `POST /api/v1/qc-inspections/{id}/override` với `override_reason` bắt buộc (`>= 10` ký tự) để thay đổi kết quả QC. Bắt buộc `overridden_by != inspector_id` (trừ `SUPER_ADMIN` khẩn cấp theo `BR-15`), cập nhật `overridden_by`, `overridden_at`, điều chỉnh lại `qty_quarantined`/`qty_available`, ghi `QC_OVERRIDDEN` vào `batch_events` và ghi snapshot đầy đủ vào `audit_logs`. |

---

### `MOD-11` — Quản lý Nhà cung cấp (*Supplier Management*)
- **Nhánh BFD:** `F1.2` Quản lý Danh mục | **Loại màn hình:** Master–Detail Catalog Form  
- **Bảng dữ liệu liên quan:** `suppliers`, `products`, `batches`, `inbound_orders`  
- **Use Case & Business Rules liên kết:** `UC-03` | `BR-21`, `BR-24`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-11-01`** | **Quản lý Hồ sơ Nhà cung cấp (`suppliers`)** | CRUD thông tin nhà cung cấp: `code` (duy nhất), `name`, `tax_code`, `contact_name`, `phone`, `email`, `address`, `rating` (`0.00`–`5.00`), `is_active`. |
| **`FR-11-02`** | **Xem Chi tiết Liên kết & Đánh giá Hiệu suất** | Tại màn hình Detail của nhà cung cấp, hiển thị các sản phẩm mặc định, các lô hàng đã cung cấp, lịch sử phiếu nhập kho và tỷ lệ QC `PASS`/`FAIL` để hỗ trợ đánh giá chất lượng nguồn cung (`MOD-15`). |
| **`FR-11-03`** | **Tìm kiếm & Bảo vệ Xóa An toàn (`BR-24`)** | Tìm kiếm theo `code`, `name`, `tax_code`, `phone`; lọc theo `is_active` và khoảng `rating`. Cấm xóa cứng nếu nhà cung cấp đã gắn với `inbound_orders` hoặc `batches` (`409 CONFLICT`), chỉ cho phép `is_active = false`. |

---

### `MOD-12` — Quản lý Đơn hàng (*Sales & Order Management*)
- **Nhánh BFD:** `F1.4` Vận hành Kho & Đơn hàng | **Loại màn hình:** Operational Transaction Form (Master–Detail)  
- **Bảng dữ liệu liên quan:** `sales_orders`, `sales_order_items`, `outbound_orders`, `products`  
- **Use Case & Business Rules liên kết:** `UC-09`, `UC-10`, `UC-11` | `BR-13`, `BR-21`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-12-01`** | **Lập & Xác nhận Đơn Bán hàng (`sales_orders`)** | Tạo đơn hàng gồm thông tin khách hàng (`customer_name`, `customer_code`, `customer_phone`, `shipping_address`), `warehouse_id`, độ ưu tiên (`LOW`, `NORMAL`, `HIGH`, `URGENT`), `due_date`, và danh sách `sales_order_items` (`product_id`, `ordered_qty`, `unit_price`). Xác nhận đơn chuyển `DRAFT → CONFIRMED`. |
| **`FR-12-02`** | **Sinh Phiếu Xuất kho Liên kết & Theo dõi Giao hàng** | Từ đơn `CONFIRMED`, cho phép khởi tạo trực tiếp `outbound_orders` (`MOD-08`). Hệ thống tự động đồng bộ trạng thái ngược từ `MOD-08`: khi phân bổ xong → `ALLOCATED`; khi bắt đầu nhặt → `PICKING`; khi xuất kho (`DISPATCHED`) → tăng `shipped_qty` và chuyển `sales_orders.status = 'SHIPPED'`, sau đó xác nhận giao thành công → `DELIVERED` (`BR-13`). |
| **`FR-12-03`** | **Hủy Đơn hàng Có Kiểm soát** | Cho phép hủy (`CANCELLED`) khi đơn chưa `SHIPPED`/`DELIVERED`; nếu đã có phiếu xuất ở trạng thái `ALLOCATED`, hệ thống yêu cầu hoặc tự động hủy liên hoàn giải phóng `qty_reserved` (`BR-13`). |
| **`FR-12-04`** | **Tìm kiếm & Lọc Đơn Bán hàng** | Tìm theo `order_code`, `customer_name`, `customer_code`; lọc theo `warehouse_id`, `priority`, `status`, khoảng `order_date` và `due_date` (đánh dấu đơn quá hạn `due_date`). |

---

### `MOD-13` — Bản sao số 3D (*3D Digital Twin Visualization*)
- **Nhánh BFD:** `F1.5` Digital Twin & Tối ưu thông minh | **Loại màn hình:** 3D Interactive Viewport (`Three.js` / `R3F`)  
- **Bảng dữ liệu liên quan:** `warehouses`, `warehouse_zones`, `warehouse_racks`, `warehouse_levels`, `warehouse_bins`, `inventory_stocks`, `batches`, `pick_tasks`, `alerts`  
- **Use Case & Business Rules liên kết:** `UC-04`, `UC-11`, `UC-14`, `UC-16`, `UC-17`, `UC-18` | `BR-16`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-13-01`** | **Dựng Cảnh Kho 3D Hiệu năng cao từ Database (`BR-16`)** | Tải snapshot toàn bộ topology và tồn kho từ `GET /api/v1/digital-twin/warehouses/{warehouse_id}/scene`. Vẽ mặt sàn, cửa nhập/xuất (`inbound_dock`, `outbound_dock`), phân vùng (`warehouse_zones`), khung kệ (`warehouse_racks`), tầng (`warehouse_levels`), và hàng trăm/nghìn `warehouse_bins` bằng `THREE.InstancedMesh` để đạt tốc độ khung hình mượt (`>= 50 FPS`). |
| **`FR-13-02`** | **4 Chế độ Tô màu Trạng thái (Color-Coding & Heatmaps)** | Cho phép chuyển đổi tức thì các chế độ trực quan hóa trên 3D Twin: (1) **Mức độ lấp đầy (`Occupancy Heatmap`)**: Trống → Xanh lá → Vàng → Cam → Đỏ (`FULL`); (2) **Cảnh báo Hạn dùng (`Expiry Heatmap`)**: Bình thường / Cận hạn <30 ngày / Hết hạn (`EXPIRED`); (3) **Kiểm soát Chất lượng (`QC/Quarantine`)**: Tô nổi bật Bin chứa hàng `PENDING_QC` hoặc `QUARANTINED`; (4) **Thu hồi Lô (`Recall Highlight`)**: Nhấp nháy đỏ (`CRITICAL`) toàn bộ Bin chứa lô đang `RECALLED`/`RECALL_HOLD`. |
| **`FR-13-03`** | **Tương tác Chọn Bin & Inspect Chi tiết (`Raycasting`)** | Click vào bất kỳ Bin nào trong không gian 3D (hoặc tìm theo `bin_code`/`batch_code` để camera tự động bay tới – *Camera Focus*) sẽ gọi `GET /api/v1/digital-twin/bins/{bin_id}/inspect` mở Drawer hiển thị thông số tải trọng/thể tích hiện tại, danh sách lô hàng trong Bin, trạng thái QC và nút truy xuất nhanh QR (`MOD-04`). |
| **`FR-13-04`** | **Lớp phủ Lộ trình Nhặt hàng & Đề xuất Tối ưu (`Pick Path & Optimization Overlay`)** | Vẽ đường dẫn 3D (`3D Line/Tube` có mũi tên hướng đi) nối từ `outbound_dock` qua từng Bin trong `pick_tasks` theo `sequence_order` (`MOD-08`/`MOD-14`), hoặc hiển thị mũi tên di chuyển `from_bin → to_bin` khi xem trước mô phỏng `SLOTTING` / `SPACE_REBALANCE`. |
| **`FR-13-05`** | **Trình Chỉnh sửa Bố cục 3D (`3D Layout Editor`)** | Dành riêng cho `WAREHOUSE_MANAGER` và `SUPER_ADMIN`: kéo/chỉnh tọa độ `(pos_x, pos_y, pos_z, rotation_y_deg)` của Zone và Rack trên mặt bằng 3D, kiểm tra chống chồng lấn kích thước, và lưu đồng bộ về PostgreSQL qua `PUT /api/v1/digital-twin/warehouses/{warehouse_id}/layout`. |
| **`FR-13-06`** | **Đồng bộ Thời gian thực qua WebSocket (`Backend-Authoritative Sync`)** | Kết nối `WS /ws/warehouse/{warehouse_id}` để nhận sự kiện sau khi DB `COMMIT` thành công (`BIN_STOCK_UPDATED`, `BIN_STATUS_CHANGED`, `PICK_ROUTE_ACTIVE`, `BATCH_RECALLED_HIGHLIGHT`, `TOPOLOGY_UPDATED`). Nếu mất kết nối WS, tự động reconnect kèm đồng bộ lại snapshot mới nhất từ REST API. |

---

### `MOD-14` — Tối ưu hóa Thông minh (*Intelligent Optimization*)
- **Nhánh BFD:** `F1.5` Digital Twin & Tối ưu thông minh | **Loại màn hình:** Intelligence Simulation & Decision View  
- **Bảng dữ liệu liên quan:** `optimization_runs`, `optimization_recommendations`, `stock_transfers`, `inventory_stocks`, `warehouse_bins`, `products`, `batches`, `outbound_order_items`  
- **Use Case & Business Rules liên kết:** `UC-17`, `UC-18`, `UC-19`, `UC-20` | `BR-05`, `BR-06`, `BR-19`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-14-01`** | **Thuật toán 1 — Tối ưu Vị trí Sắp xếp Hàng (`SLOTTING`)** | Phân tích tần suất xuất 30 ngày, phân loại `abc_class`, khoảng cách từ Bin tới `outbound_dock` và thuộc tính `is_ergonomic_zone` để đề xuất chuyển các lô hàng quay vòng nhanh (`A`) về các Bin gần cửa xuất và vừa tầm tay nhất, bảo toàn 100% `storage_type == zone_type` và giới hạn tải trọng/thể tích. |
| **`FR-14-02`** | **Thuật toán 2 — Tối ưu Lộ trình Nhặt hàng FEFO/FIFO (`FEFO_ROUTING`)** | Kết hợp phân bổ lô chuẩn `FEFO`/`FIFO` (tuyệt đối loại trừ `QUARANTINED`/`EXPIRED`/`RECALLED`) và sắp xếp thứ tự ghé Bin theo chiến lược lối đi S-Shape + Nearest-Neighbor xuất phát/kết thúc tại `outbound_dock`, tính toán quãng đường tiết kiệm (`total_distance_m` vs `naive_distance_m`, `distance_saved_pct`). |
| **`FR-14-03`** | **Thuật toán 3 — Cân bằng Không gian & Tải trọng Kệ (`SPACE_REBALANCE`)** | Phát hiện (a) các Bin lẻ cùng `(product_id, batch_id)` có thể gom gọn để giải phóng Bin trống (`bins_freed_count`), và (b) các Rack quá tải (`load_pct > 85%`) để điều chuyển bớt sang Rack tải thấp (`load_pct < 35%`) cùng loại vùng, giúp giảm độ lệch chuẩn tải trọng kệ (`rack_load_stddev_after <= rack_load_stddev_before`). |
| **`FR-14-04`** | **Thuật toán 4 — Dự báo Rủi ro Thiếu hàng & Cận hạn (`ANOMALY_RISK`)** | Sử dụng EWMA trên chuỗi nhu cầu 60 ngày ($\hat{d}, \sigma_d$) kết hợp `lead_time_days`, `safety_stock`, hàng đang về (`inbound_orders`), và `expiry_date` để tính `days_of_supply`, `reorder_point` động, `stockout_risk_score` $\in [0, 100]$, và `expiry_waste_risk_score` $\in [0, 100]$ (xử lý an toàn trường hợp nhu cầu = 0). |
| **`FR-14-05`** | **Xem trước Mô phỏng & Áp dụng An toàn qua `MOD-09` (`BR-19`)** | Mọi lần chạy được lưu ở `optimization_runs` (`RUNNING → COMPLETED`, phát tiến độ qua `WS /ws/optimization/{run_id}`). Người dùng xem bảng `optimization_recommendations` và trực quan hóa trên 3D (`MOD-13`). Khi `WAREHOUSE_MANAGER`/`SUPER_ADMIN` nhấn `Apply` (`POST .../runs/{id}/apply`), hệ thống chỉ sinh các lệnh `stock_transfers` loại `REBALANCE` (`MOD-09`) phải đi qua đầy đủ kiểm tra `BR-05`, `BR-06`, `BR-14` (không tự ý sửa trực tiếp `inventory_stocks`). |

---

### `MOD-15` — Phân tích & Báo cáo (*Analytics & Reporting – Excel/PDF*)
- **Nhánh BFD:** `F1.6` Báo cáo & Điều hành | **Loại màn hình:** Analytical Reporting View  
- **Bảng dữ liệu liên quan:** Query Facade chỉ đọc trên `inventory_stocks`, `batches`, `inbound_orders`, `outbound_orders`, `suppliers`, `quality_inspections`, `batch_recalls`, `inventory_adjustments`  
- **Use Case & Business Rules liên kết:** `UC-22` | `BR-22`, `BR-23`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-15-01`** | **Bộ 6 Báo cáo Thống kê Chuẩn Khớp 100% Sổ cái (`BR-22`)** | Cung cấp tối thiểu 6 báo cáo:<br>1. **Tổng hợp Xuất–Nhập–Tồn (`inventory-summary`)**<br>2. **Tuổi lô & Cảnh báo Hết hạn (`batch-expiry`)**<br>3. **Lưu lượng & Hiệu suất Nhập–Xuất (`inbound-outbound`)**<br>4. **Đánh giá Hiệu suất Nhà cung cấp (`supplier-performance`)**<br>5. **Tổng hợp Chất lượng QC (`qc-summary`)**<br>6. **Báo cáo Kiểm toán Thu hồi Lô (`recall-audit`)** |
| **`FR-15-02`** | **Bộ lọc Đa tiêu chí & Đối soát Số liệu** | Cho phép lọc báo cáo theo `warehouse_id`, `category_id`, `product_id`, `supplier_id`, khoảng thời gian (`from_date`–`to_date`), `batch_status`. Tổng cộng ở chân bảng phải khớp tuyệt đối với từng dòng chi tiết và sổ cái giao dịch gốc. |
| **`FR-15-03`** | **Xuất Excel (`.xlsx`) & PDF Tiếng Việt Chuẩn UTF-8** | Hỗ trợ tải xuống định dạng `.xlsx` (qua `openpyxl` với độ rộng cột tự động, tiêu đề in đậm, định dạng số `#,##0.###` và ngày `dd/MM/yyyy`) và `.pdf` (nhúng font `DejaVu Sans` / `Noto Sans` UTF-8 hiển thị đầy đủ dấu tiếng Việt không lỗi font `□`, kèm tiêu đề doanh nghiệp, ngày giờ xuất và tên người xuất). Mọi thao tác xuất được ghi vào `audit_logs`. |

---

### `MOD-16` — Cảnh báo & Thông báo (*Notification & Alert Center*)
- **Nhánh BFD:** `F1.6` Báo cáo & Điều hành | **Loại màn hình:** Monitoring & Alert Inbox  
- **Bảng dữ liệu liên quan:** `alerts`, `alert_deliveries`, `users`  
- **Use Case & Business Rules liên kết:** `UC-23` | `BR-10`, `BR-11`, `BR-13`, `BR-14`, `BR-18`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-16-01`** | **Sinh Cảnh báo Tự động theo Sự kiện & Định kỳ** | Tự động phát sinh cảnh báo phân mức `INFO`, `WARNING`, `HIGH`, `CRITICAL` cho các tình huống: Tồn kho thấp (`LOW_STOCK`), Lô sắp hết hạn (`EXPIRING_SOON`), Lô đã hết hạn (`EXPIRED`), QC không đạt (`QC_FAIL`), Thu hồi lô (`RECALL`), Bin quá tải/đầy (`CAPACITY_OVERLOAD`), Nhặt thiếu (`SHORT_PICK`), và Sai lệch điều chuyển (`TRANSFER_VARIANCE`). |
| **`FR-16-02`** | **Chống Trùng lặp Cảnh báo (`Alert Deduplication – BR-18`)** | Trước khi tạo dòng `alerts` mới, hệ thống kiểm tra nếu đang tồn tại cảnh báo trạng thái `OPEN` hoặc `ACKNOWLEDGED` có cùng `(alert_type, warehouse_id, bin_id, product_id, batch_id)` thì cập nhật nội dung/thời gian thay vì tạo bản ghi trùng lặp gây nhiễu. |
| **`FR-16-03`** | **Quy trình Tiếp nhận & Xử lý (`Acknowledge & Resolve`) + WS Push** | Theo dõi trạng thái đọc/xác nhận riêng từng người dùng qua `alert_deliveries` (`is_read`, `read_at`, `acknowledged_at`). Nhân viên vận hành xác nhận (`acknowledge`), quản lý kho đóng dứt điểm (`resolve` → `RESOLVED`, ghi `resolved_at`). Cảnh báo mới được đẩy tức thì qua `WS /ws/alerts` đến đúng các vai trò liên quan (`target_role_code`). |

---

### `MOD-17` — Quản lý Người dùng & Phân quyền (*User & Role Management – RBAC*)
- **Nhánh BFD:** `F1.1` Quản trị Hệ thống | **Loại màn hình:** Governance & Admin View  
- **Bảng dữ liệu liên quan:** `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, `refresh_tokens`  
- **Use Case & Business Rules liên kết:** `UC-01`, `UC-24` | `BR-15`, `BR-20`, `BR-21`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-17-01`** | **Xác thực Đăng nhập, Refresh Token & Bảo mật Mật khẩu** | Đăng nhập bằng `username`/`email` + mật khẩu (băm bằng Argon2id hoặc Bcrypt), cấp Access JWT ngắn hạn (15 phút) và Refresh Token lưu hash trong `refresh_tokens` (xoay vòng token khi refresh). Đăng xuất thu hồi refresh token hiện tại. |
| **`FR-17-02`** | **Quản lý Tài khoản Người dùng (`users`)** | `SUPER_ADMIN` tạo, cập nhật thông tin (`full_name`, `phone`, `email`), đặt lại mật khẩu, kích hoạt/vô hiệu hóa tài khoản (`is_active`). `WAREHOUSE_MANAGER` chỉ xem danh sách nhân sự (`R`). |
| **`FR-17-03`** | **Gán Vai trò & Ma trận Quyền (`user_roles`, `role_permissions`)** | Hiển thị 7 vai trò RBAC chuẩn và danh sách mã quyền chi tiết (`permissions`). Ghi nhận `assigned_by` và `assigned_at` khi thay đổi vai trò của người dùng. |
| **`FR-17-04`** | **Thu hồi Phiên Tức thì (`Token Revocation`)** | Khi thay đổi vai trò, đổi mật khẩu, vô hiệu hóa user, hoặc admin bấm nút "Thu hồi phiên", hệ thống tăng `users.token_version += 1` và đánh dấu `revoked_at` trên `refresh_tokens`, buộc người dùng đăng nhập lại và áp dụng quyền mới ngay lập tức (`BR-20`). |

---

### `MOD-18` — Nhật ký Kiểm toán & Cấu hình Hệ thống (*Audit Log & System Settings*)
- **Nhánh BFD:** `F1.1` Quản trị Hệ thống | **Loại màn hình:** Governance & Audit View  
- **Bảng dữ liệu liên quan:** `audit_logs`, `system_settings`, `users`  
- **Use Case & Business Rules liên kết:** `UC-24` | `BR-04`, `BR-15`, `BR-20`

| Mã FR | Tên chức năng | Đặc tả chi tiết |
| :--- | :--- | :--- |
| **`FR-18-01`** | **Ghi Nhật ký Kiểm toán Bất biến (`Append-Only Audit Trail – BR-04`)** | Tự động ghi nhận mọi thao tác Tạo/Sửa/Xóa (`C, U, D`), Phê duyệt (`A`), Thu hồi lô (`RECALL`), Ghi đè QC (`QC_OVERRIDE`), Điều chỉnh tồn kho, Xuất báo cáo, Thay đổi RBAC và Cấu hình vào `audit_logs` kèm `actor_id`, `actor_role`, `old_values`, `new_values` (JSONB), `ip_address`, `request_id`. Bảng bị khóa sửa/xóa ở mức PostgreSQL trigger. |
| **`FR-18-02`** | **Tra cứu, Lọc & Xuất Nhật ký Kiểm toán** | Lọc nhật ký theo `actor_id`, `actor_role`, `action`, `entity_type`, `entity_id`, `request_id`, khoảng thời gian `created_at`; hiển thị giao diện so sánh trực quan Diff giữa `old_values` và `new_values`. Phạm vi đọc tự động giới hạn theo vai trò (`WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR` xem phần liên quan; `SUPER_ADMIN` và `VIEWER_AUDITOR` xem toàn bộ). Chỉ `SUPER_ADMIN` được xuất log. |
| **`FR-18-03`** | **Quản lý Cấu hình Hệ thống Phân tách Độ nhạy (`system_settings`)** | Lưu cấu hình dạng key–value JSONB phân nhóm (`category`): `enforce_maker_checker`, `inbound_over_tolerance_pct`, `expiry_warning_days`, `default_picking_strategy`, `bin_full_threshold_pct`, v.v. Các vai trò được phép (`WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `VIEWER_AUDITOR`) chỉ đọc được cấu hình `is_sensitive = false`; mọi cấu hình `is_sensitive = true` và mọi thao tác thay đổi (`PUT /api/v1/settings/{key}` / `PATCH /api/v1/settings`) chỉ dành cho `SUPER_ADMIN` và phải ghi `audit_logs`. |

---

## 3. Ma trận Liên kết Chéo Phân hệ (Cross-Module Trigger Matrix)

| Sự kiện Nguồn (Triggering Action) | Phân hệ Nguồn | Phân hệ Đích Bị tác động (Downstream / Event Subscribers) | Cơ chế Đồng bộ & Quy tắc Áp dụng |
| :--- | :---: | :--- | :--- |
| **Nhận hàng (`Receive`)** | `MOD-07` | `MOD-03` (Tạo Batch), `MOD-04` (Sinh `qr_token` & ghi `RECEIVED`), `MOD-06` (Tăng tồn `STAGING`/`QUARANTINE`), `MOD-10` (Tạo phiếu chờ QC nếu `requires_qc`), `MOD-13` (WS cập nhật Bin), `MOD-18` (Audit) | ACID Transaction + Domain Events (`BR-02`, `BR-06`, `BR-08`, `BR-16`) |
| **Đưa ra Kết quả QC (`PASS`/`CONDITIONAL`/`FAIL`) & Override** | `MOD-10` | `MOD-03` (Cập nhật `qc_status`/`status`), `MOD-04` (Ghi `QC_*` vào `batch_events`), `MOD-06` (Chuyển `qty_quarantined` ↔ `qty_available`), `MOD-16` (Tạo cảnh báo nếu `FAIL`), `MOD-13` (WS), `MOD-18` (Audit) | ACID Transaction (`BR-08`, `BR-15`) |
| **Cất hàng (`Putaway`)** | `MOD-07` | `MOD-06` (Giảm Staging, tăng Bin đích), `MOD-05` (Cập nhật `bin.status = 'FULL'` nếu đầy), `MOD-04` (Ghi `PUTAWAY`), `MOD-13` (WS), `MOD-18` (Audit) | ACID Transaction + Lock Order `(bin_id, batch_id)` (`BR-02`, `BR-05`, `BR-06`, `BR-07`) |
| **Phân bổ & Xuất kho (`Allocate / Short-Pick / Dispatch`)** | `MOD-08` | `MOD-14` (Lấy lộ trình FEFO/FIFO), `MOD-06` (Tăng/giảm `qty_reserved`, giảm `qty_on_hand`), `MOD-05` (Hồi phục `FULL → ACTIVE`), `MOD-12` (Cập nhật `shipped_qty` & `SHIPPED`), `MOD-04` (Ghi `RESERVED`/`PICKED`/`SHORT_PICKED`/`DISPATCHED`), `MOD-16` (Cảnh báo nếu `SHORT_PICK` hoặc `LOW_STOCK`), `MOD-13` (WS) | ACID Transaction (`BR-01`, `BR-02`, `BR-09`, `BR-13`) |
| **Thu hồi Lô (`Recall Initiate & Approve`)** | `MOD-04` | `MOD-03` (`status = 'RECALLED'`), `MOD-06` (Chuyển toàn bộ `qty_available → qty_quarantined`), `MOD-16` (Cảnh báo `CRITICAL`), `MOD-13` (WS nhấp nháy đỏ 3D), `MOD-18` (Audit) | ACID Transaction + CTE Graph Traversal (`BR-11`, `BR-15`, `BR-16`) |
| **Áp dụng Tối ưu (`Apply Optimization`)** | `MOD-14` | `MOD-09` (Tạo `stock_transfers` loại `REBALANCE`), `MOD-13` (Xem trước 3D), `MOD-18` (Audit) | Safe Apply (`BR-19`) |
