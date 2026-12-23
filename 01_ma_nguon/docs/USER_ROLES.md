# PHÂN QUYỀN NGƯỜI DÙNG & MA TRẬN RBAC (USER ROLES & PERMISSIONS)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc Lô hàng tích hợp 3D Digital Twin  
**Phiên bản tài liệu:** 1.0 (Theo `SPEC.md` Rev 1.1)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  

---

## 1. Tổng quan Mô hình Bảo mật & Phân quyền (RBAC Architecture)

Hệ thống áp dụng mô hình **Role-Based Access Control (RBAC)** chuẩn kết hợp nguyên tắc **Zero-Trust Backend Enforcement (`BR-20`)** và **Maker–Checker Segregation of Duties (`BR-15`)**. Mọi quyền hạn được lưu trữ tường minh trong cơ sở dữ liệu PostgreSQL qua 5 bảng lõi (`users`, `roles`, `permissions`, `role_permissions`, `user_roles`) và một bảng quản lý phiên (`refresh_tokens`).

### 1.1 Nguyên tắc thiết kế cốt lõi
1. **Zero-Trust Backend Enforcement (`BR-20`):** Giao diện Frontend (React) sử dụng danh sách quyền để ẩn/hiện menu và nút bấm nhằm tối ưu trải nghiệm người dùng, nhưng **không bao giờ** là rào cản bảo mật. Mọi REST endpoint (`/api/v1/*`) và kênh WebSocket (`/ws/*`) đều phải xác thực JWT Access Token, kiểm tra trạng thái `users.is_active`, đối chiếu `users.token_version`, và kiểm tra quyền chi tiết (`module:action`) qua FastAPI dependency `Depends(require_permissions(...))`.
2. **Phân tách Trách nhiệm (Maker–Checker / Segregation of Duties – `BR-15`):** Người tạo/khởi xướng nghiệp vụ nhạy cảm (phiếu xuất kho, lệnh điều chuyển, phiếu điều chỉnh tồn kho, đề xuất thu hồi lô, kết quả kiểm tra QC) không được tự phê duyệt hoặc tự ghi đè (`override`) chính chứng từ của mình (ngoại trừ trường hợp khẩn cấp của `SUPER_ADMIN` được ghi log kiểm toán đặc biệt).
3. **Thu hồi phiên tức thì (`token_version` & `refresh_tokens`):** Khi quản trị viên thay đổi vai trò (`user_roles`), vô hiệu hóa tài khoản (`is_active = false`), hoặc thu hồi phiên của người dùng, `users.token_version` tăng lên `+1` và các `refresh_tokens` còn hiệu lực bị đánh dấu `revoked_at = now()`. Mọi Access Token cũ mang `token_version` cũ lập tức bị từ chối với mã `401 UNAUTHORIZED`.
4. **Phân tách dữ liệu cấu hình nhạy cảm (`MOD-18`):** Bảng `system_settings` có cờ `is_sensitive`. Các cấu hình vận hành không nhạy cảm (`is_sensitive = false`, ví dụ: định dạng ngày, ngưỡng cảnh báo cận hạn, chiến lược FEFO mặc định) được phép đọc bởi các vai trò quản lý/kiểm soát/kiểm toán; ngược lại, cấu hình nhạy cảm (`is_sensitive = true`, ví dụ: cấu hình bảo mật, webhook secrets, ngưỡng khóa phiên) và mọi thao tác ghi (`C, U, D`) chỉ dành riêng cho `SUPER_ADMIN`.

---

## 2. Hồ sơ Chi tiết 7 Vai trò RBAC Chuẩn (`roles.code`)

Hệ thống định nghĩa cố định (`is_system = true`) **7 vai trò RBAC** sau đây trong bảng `roles`:

| STT | Mã vai trò (`roles.code`) | Tên tiếng Việt | Nhóm chức năng chính | Phạm vi thao tác |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `SUPER_ADMIN` | Quản trị hệ thống tối cao | Quản trị hệ thống, RBAC, Cấu hình, Ghi đè khẩn cấp | Toàn hệ thống (All modules, All warehouses) |
| 2 | `WAREHOUSE_MANAGER` | Quản lý kho | Phê duyệt vận hành, Tối ưu hóa, Bố trí 3D, Quản lý danh mục | Toàn bộ kho được giao / Toàn hệ thống vận hành |
| 3 | `INVENTORY_CONTROLLER` | Kiểm soát tồn kho | Quản lý tồn kho, Điều chỉnh/Kiểm kê, Điều chuyển, Chạy mô phỏng tối ưu | Tồn kho, Lô hàng, Mô phỏng & Báo cáo |
| 4 | `RECEIVING_STAFF` | Nhân viên nhập kho | Tiếp nhận hàng vào `STAGING`/`QUARANTINE`, Tạo lô & QR, Cất hàng (Putaway) | Phân hệ Nhập kho, Lô hàng (tạo mới), In QR |
| 5 | `PICKING_DISPATCH_STAFF` | Nhân viên soạn hàng & xuất kho | Thực thi `pick_tasks` theo FEFO/FIFO, Quét QR, Báo thiếu (Short-pick), Đóng gói/Xuất kho, Thực hiện điều chuyển | Phân hệ Xuất kho, Điều chuyển, Lộ trình nhặt hàng 3D |
| 6 | `QC_INSPECTOR` | Nhân viên kiểm soát chất lượng (QC) | Kiểm tra QC (`PASS`/`FAIL`/`CONDITIONAL_PASS`), Cách ly hàng, Đề xuất thu hồi lô | Phân hệ QC, Lô hàng (cập nhật trạng thái QC), Khởi tạo Recall |
| 7 | `VIEWER_AUDITOR` | Kiểm toán viên / Người xem | Giám sát chỉ đọc toàn bộ tồn kho, Truy xuất nguồn gốc, 3D Twin, Báo cáo, Nhật ký kiểm toán | Chỉ đọc (`R`) và Xuất báo cáo (`X`), 0 quyền ghi |

### 2.1 `SUPER_ADMIN` — Quản trị hệ thống tối cao
- **Mô tả vai trò:** Là người giữ quyền quản trị kỹ thuật và bảo mật cao nhất của hệ thống (`MOD-17`, `MOD-18`), đồng thời có khả năng thực hiện ghi đè khẩn cấp (`emergency override`) khi quy trình vận hành bị tắc nghẽn nghiêm trọng.
- **Trách nhiệm chính:**
  - Tạo, cập nhật, khóa/mở khóa tài khoản người dùng; gán và thu hồi vai trò (`user_roles`); buộc thu hồi token đăng nhập (`token_version` bump).
  - Quản trị cấu hình hệ thống (`system_settings`), bao gồm cả cấu hình nhạy cảm (`is_sensitive = true`) như chính sách `enforce_maker_checker`, `inbound_over_tolerance_pct`, thời gian hết hạn token.
  - Xem toàn bộ `audit_logs` và xuất dữ liệu phục vụ kiểm toán/pháp lý.
  - Thực hiện phê duyệt/ghi đè khẩn cấp trong các tình huống bất khả kháng (mọi hành động ghi đè đều bắt buộc ghi lý do và lưu vào `audit_logs` + `batch_events`).
- **Ranh giới bảo mật:** Không được phép xóa hoặc sửa đổi bất kỳ bản ghi nào trong `audit_logs` và `batch_events` (bị khóa ở tầng PostgreSQL trigger theo `BR-03`, `BR-04`).

### 2.2 `WAREHOUSE_MANAGER` — Quản lý kho
- **Mô tả vai trò:** Người chịu trách nhiệm điều hành toàn diện hoạt động nhập – xuất – tồn, bố cục kho 3D và chất lượng vận hành trong kho.
- **Trách nhiệm chính:**
  - Quản lý danh mục sản phẩm (`MOD-02`), nhà cung cấp (`MOD-11`), cấu trúc kho 4 cấp `Zone → Rack → Level → Bin` (`MOD-05`), và chỉnh sửa tọa độ/bố cục 3D Digital Twin (`MOD-13`).
  - Phê duyệt (`Approve`) các phiếu nhập kho (`MOD-07`), đơn bán hàng (`MOD-12`), phiếu xuất kho (`MOD-08`), lệnh điều chuyển (`MOD-09`), và đề xuất điều chỉnh tồn kho (`MOD-06`).
  - Phê duyệt hoặc ghi đè kết quả QC (`MOD-10` — Maker–Checker với `QC_INSPECTOR`) và phê duyệt lệnh thu hồi lô hàng (`MOD-04` — Maker–Checker với `QC_INSPECTOR` / `INVENTORY_CONTROLLER`).
  - Chạy và áp dụng (`Apply`) các phương án tối ưu hóa thông minh (`MOD-14`) thành lệnh điều chuyển `REBALANCE`.
  - Xem danh sách nhân sự (`MOD-17` chỉ đọc `R`), xem nhật ký kiểm toán vận hành kho và cấu hình không nhạy cảm (`MOD-18`), xử lý cảnh báo (`MOD-16`), xuất báo cáo (`MOD-15`).
- **Ranh giới bảo mật:** Không thể tự tạo/sửa/xóa tài khoản người dùng hoặc thay đổi ma trận RBAC (`MOD-17`), không thể xem/sửa `system_settings` nhạy cảm (`is_sensitive = true`), và không thể tự phê duyệt phiếu do chính mình lập khi `enforce_maker_checker = true` (`BR-15`).

### 2.3 `INVENTORY_CONTROLLER` — Kiểm soát tồn kho
- **Mô tả vai trò:** Chuyên viên theo dõi độ chính xác của sổ cái tồn kho, kiểm kê định kỳ, quản lý vòng đời lô hàng và tối ưu hóa không gian lưu trữ.
- **Trách nhiệm chính:**
  - Theo dõi chi tiết tồn kho theo Bin/Batch (`qty_on_hand`, `qty_reserved`, `qty_quarantined`, `qty_available`) và sổ cái biến động (`MOD-06`).
  - Lập phiếu kiểm kê (`CYCLE_COUNT`) và gửi yêu cầu điều chỉnh tồn kho (`inventory_adjustments` ở trạng thái `PENDING` chờ `WAREHOUSE_MANAGER` duyệt).
  - Tạo và cập nhật danh mục sản phẩm (`MOD-02`), quản lý thông tin lô (`MOD-03`), cập nhật trạng thái bảo trì/khóa Bin (`MOD-05`: `ACTIVE`/`BLOCKED`/`MAINTENANCE`).
  - Khởi tạo/tạo phiếu nhập (`MOD-07`), xuất (`MOD-08`), đơn hàng (`MOD-12`), và lập/duyệt điều chuyển cân bằng nội bộ (`MOD-09` theo giới hạn Maker–Checker).
  - Chạy mô phỏng các thuật toán tối ưu hóa `MOD-14` (`SLOTTING`, `SPACE_REBALANCE`, `ANOMALY_RISK`) ở chế độ mô phỏng (`Simulation`, không tự ý `Apply` làm thay đổi luồng điều chuyển lớn nếu thiếu phê duyệt).
  - Xem `audit_logs` liên quan đến tồn kho và cấu hình không nhạy cảm (`MOD-18`).
- **Ranh giới bảo mật:** Không thể phê duyệt điều chỉnh tồn kho do mình tạo (`BR-15`), không thể phê duyệt thu hồi lô (`recall:approve`), không thể ghi đè kết quả QC (`qc:override`), không thể chỉnh sửa bố cục 3D (`digital_twin:layout_edit`), và không có quyền truy cập `MOD-17` (Users/Roles).

### 2.4 `RECEIVING_STAFF` — Nhân viên nhập kho
- **Mô tả vai trò:** Nhân sự tuyến đầu tại khu vực cửa nhập (`Inbound Dock`), thực hiện kiểm đếm hàng về từ nhà cung cấp, sinh mã lô/mã QR và cất hàng vào các Bin lưu trữ tương thích.
- **Trách nhiệm chính:**
  - Xem lịch nhập kho dự kiến (`MOD-07`), tạo nháp phiếu nhập khi hàng đến bất ngờ (nếu được phép) và thực hiện nghiệp vụ **Nhận hàng (`Receive`)** vào `STAGING` Bin hoặc `QUARANTINE` Bin (`BR-06`).
  - Khởi tạo bản ghi lô hàng (`MOD-03`), nhập `supplier_lot_code`, `manufactured_date`, `expiry_date`, và in nhãn **QR Code** (`MOD-04`).
  - Thực hiện nghiệp vụ **Cất hàng (`Putaway`)** cho các lô đã `RELEASED` từ `STAGING` vào một hoặc nhiều Bin lưu trữ (hỗ trợ chia tách nhiều Bin – *split putaway*) và thực hiện công đoạn nhận/cất hàng ở đầu đích của lệnh điều chuyển (`MOD-09`).
  - Xem Dashboard phạm vi nhập kho (`MOD-01 Scoped`), KPI nhập kho (`MOD-15`), xem 3D Twin chỉ đọc để định vị Bin trống, và xác nhận (`Acknowledge`) cảnh báo liên quan đến nhập kho (`MOD-16`).
- **Ranh giới bảo mật:** Không thể phê duyệt phiếu nhập, không thể xuất kho hoặc nhặt hàng (`MOD-08`), không thể tự chuyển trạng thái lô `PENDING_QC` sang `RELEASED` (`MOD-10`), không có quyền truy cập `MOD-12` (Đơn bán), `MOD-14`, `MOD-17`, `MOD-18`.

### 2.5 `PICKING_DISPATCH_STAFF` — Nhân viên soạn hàng & xuất kho
- **Mô tả vai trò:** Nhân sự thực thi tại khu vực kệ lưu trữ và cửa xuất (`Outbound Dock`), làm việc trực tiếp với danh sách `pick_tasks` đã được thuật toán FEFO/FIFO tối ưu hóa.
- **Trách nhiệm chính:**
  - Thực hiện `pick_tasks` theo thứ tự lộ trình (`Start → Scan QR → Complete` hoặc báo cáo `Short-Pick` khi thiếu hàng thực tế tại Bin).
  - Thực hiện đóng gói (`Pack`) và bàn giao xuất kho (`Dispatch`) cho đơn xuất hàng (`MOD-08`).
  - Thực hiện việc lấy hàng và di chuyển vật lý tại kho nguồn cho các lệnh điều chuyển đã được duyệt (`MOD-09`).
  - Quét mã QR (`MOD-04`) để kiểm tra đúng lô hàng (`batch_code`) tại Bin trước khi nhặt hàng.
  - Xem lớp phủ lộ trình nhặt hàng trên 3D Digital Twin (`MOD-13`) và kết quả tối ưu đường đi (`MOD-14` chỉ đọc), xem Dashboard phạm vi xuất kho (`MOD-01`), KPI xuất kho (`MOD-15`), và xác nhận cảnh báo công việc (`MOD-16`).
- **Ranh giới bảo mật:** Không thể tự thay đổi thuật toán phân bổ FEFO/FIFO hoặc tự chọn lô hết hạn/cách ly, không thể tạo/phê duyệt đơn xuất (`MOD-08`) hoặc đơn bán (`MOD-12`), không có quyền truy cập Nhà cung cấp (`MOD-11`), `MOD-17`, `MOD-18`.

### 2.6 `QC_INSPECTOR` — Nhân viên kiểm soát chất lượng (QC)
- **Mô tả vai trò:** Chuyên viên đảm bảo chất lượng, giữ vai trò "cổng kiểm soát" (*Quality Gate – `BR-08`*) đối với hàng mới nhập, hàng điều chuyển nghi ngờ hư hỏng, hoặc hàng có cảnh báo chất lượng.
- **Trách nhiệm chính:**
  - Tiếp nhận danh sách lô `PENDING_QC`, thực hiện kiểm tra theo checklist và ghi nhận kết quả `quality_inspections`: **`PASS`**, **`FAIL`**, hoặc **`CONDITIONAL_PASS`** (đạt một phần: tách `passed_qty` để đưa vào lưu trữ và giữ `failed_qty` ở khu vực `QUARANTINE`).
  - Cập nhật trạng thái QC của lô (`MOD-03`), cách ly các lô nghi ngờ lỗi.
  - Thực hiện quét QR truy xuất nguồn gốc (`MOD-04`) để điều tra lô lỗi và **Khởi tạo đề xuất Thu hồi lô (`Initiate Batch Recall`)** nhằm phong tỏa ngay lập tức lượng hàng tồn khả dụng (`RECALL_HOLD` theo `BR-11`).
  - Xem bản đồ 3D tập trung vào chế độ hiển thị hàng cách ly/cận hạn (`MOD-13`), xem và xuất báo cáo QC (`MOD-15`), xem `audit_logs` liên quan đến QC (`MOD-18`), và xác nhận cảnh báo QC/Recall (`MOD-16`).
- **Ranh giới bảo mật:** Không thể tự phê duyệt lệnh Thu hồi lô do chính mình khởi tạo (`recall:approve` thuộc về `WAREHOUSE_MANAGER`/`SUPER_ADMIN` theo `BR-15`), không thể tự ghi đè (`override`) kết quả QC của chính mình, và không có quyền thao tác trực tiếp trên tồn kho xuất/nhập (`MOD-07`, `MOD-08`, `MOD-09`, `MOD-12`).

### 2.7 `VIEWER_AUDITOR` — Kiểm toán viên / Người xem
- **Mô tả vai trò:** Kiểm toán viên nội bộ, kiểm toán viên độc lập, hoặc lãnh đạo cấp cao cần giám sát toàn diện dữ liệu và tính tuân thủ nhưng hoàn toàn không can thiệp vào vận hành.
- **Trách nhiệm chính:**
  - Truy cập chỉ đọc (`R`) trên hầu hết các phân hệ: Dashboard (`MOD-01`), Sản phẩm (`MOD-02`), Lô hàng (`MOD-03`), Truy xuất nguồn gốc & Cây phả hệ QR (`MOD-04`), Cấu trúc kho (`MOD-05`), Sổ cái tồn kho (`MOD-06`), Phiếu nhập/xuất/điều chuyển/QC/Nhà cung cấp/Đơn bán (`MOD-07`..`MOD-12`), 3D Digital Twin (`MOD-13`), Kết quả tối ưu (`MOD-14`), Cảnh báo (`MOD-16`).
  - Xem toàn bộ Nhật ký kiểm toán (`audit_logs`) và cấu hình hệ thống không nhạy cảm (`system_settings` với `is_sensitive = false`) trong `MOD-18`.
  - Xem và xuất các báo cáo thống kê đối soát Excel (`.xlsx`) và PDF (`MOD-15`).
- **Ranh giới bảo mật:** Tuyệt đối không có quyền `C`, `U`, `D`, `A`, `E` trên bất kỳ dữ liệu nghiệp vụ nào (`0 write mutations`), không truy cập `MOD-17` (quản trị tài khoản), và không xem được `system_settings` có `is_sensitive = true`.

---

## 3. Ma trận Phân quyền Đầy đủ trên 18 Phân hệ (18-Module Permission Matrix)

Quy ước ký hiệu quyền hạn (khớp tuyệt đối với `SPEC.md` Mục 3.2):
- **`R`** (*Read/View*): Xem danh sách, chi tiết, tra cứu.
- **`C`** (*Create*): Tạo mới bản ghi/chứng từ.
- **`U`** (*Update*): Chỉnh sửa thông tin bản ghi/chứng từ.
- **`D`** (*Delete/Deactivate*): Xóa mềm / Vô hiệu hóa (hoặc xóa bản ghi nháp hợp lệ).
- **`A`** (*Approve/Authorize*): Phê duyệt, xác nhận cấp quản lý, đóng quy trình.
- **`E`** (*Execute*): Thực thi tác vụ hiện trường/thuật toán (Nhận hàng, Putaway, Pick, Dispatch, Kiểm tra QC, Chạy tối ưu).
- **`X`** (*Export/Recall/Admin Override*): Xuất tệp Excel/PDF, Khởi tạo/Ghi đè thu hồi lô hoặc QC override đặc biệt.
- **`—`**: Không có quyền truy cập (API trả về `403 FORBIDDEN`).

| Phân hệ (`Module ID`) | `SUPER_ADMIN` | `WAREHOUSE_MANAGER` | `INVENTORY_CONTROLLER` | `RECEIVING_STAFF` | `PICKING_DISPATCH_STAFF` | `QC_INSPECTOR` | `VIEWER_AUDITOR` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`MOD-01`** Dashboard & Executive Overview | `R` | `R` | `R` | `R` *(Scoped)* | `R` *(Scoped)* | `R` *(Scoped)* | `R` |
| **`MOD-02`** Product & Category Management | `R,C,U,D` | `R,C,U,D` | `R,C,U` | `R` | `R` | `R` | `R` |
| **`MOD-03`** Batch & Lot Management | `R,C,U,D,X` | `R,C,U,A,X` | `R,C,U` | `R,C` *(Khi nhập kho)* | `R` | `R,U` *(Status/QC)* | `R` |
| **`MOD-04`** Batch Traceability & QR Code | `R,C,A,X` | `R,C,A,X` | `R,C` | `R,C` *(In nhãn QR)* | `R` *(Quét QR)* | `R,C,X` *(Khởi tạo Recall)* | `R` |
| **`MOD-05`** Warehouse & 3D Topology | `R,C,U,D` | `R,C,U,D` | `R,U` *(Trạng thái Bin)* | `R` | `R` | `R` | `R` |
| **`MOD-06`** Inventory & Stock Ledger | `R,C,U,A` | `R,U,A` | `R,C,U` *(Yêu cầu điều chỉnh)* | `R` | `R` | `R` | `R` |
| **`MOD-07`** Inbound Management | `R,C,U,D,A,E` | `R,C,U,A` | `R,C,U` | `R,C,U,E` *(Receive/Putaway)* | `R` | `R` | `R` |
| **`MOD-08`** Outbound Management (FIFO/FEFO) | `R,C,U,D,A,E` | `R,C,U,A` | `R,C,U` | `R` | `R,E` *(Pick/Short-pick/Dispatch)* | `R` | `R` |
| **`MOD-09`** Stock Transfer Management | `R,C,U,D,A,E` | `R,C,U,A` | `R,C,U,A` | `R,E` *(Putaway đích)* | `R,E` *(Move/Pick nguồn)* | `R` | `R` |
| **`MOD-10`** Quality Control & Inspection (QC) | `R,C,U,A,E,X` | `R,A` *(Approve/Override)* | `R` | `R` | `R` | `R,C,U,E` *(Inspect/Hold)* | `R` |
| **`MOD-11`** Supplier Management | `R,C,U,D` | `R,C,U,D` | `R` | `R` | `—` | `R` | `R` |
| **`MOD-12`** Sales & Order Management | `R,C,U,D,A` | `R,C,U,A` | `R,C,U` | `—` | `R` | `—` | `R` |
| **`MOD-13`** 3D Digital Twin Visualization | `R,U` *(Layout edit)* | `R,U` *(Layout edit)* | `R` | `R` *(Chỉ xem)* | `R` *(Xem lộ trình Pick)* | `R` *(Xem Quarantine)* | `R` |
| **`MOD-14`** Intelligent Optimization | `R,E,A` | `R,E,A` *(Chạy & Áp dụng)* | `R,E` *(Chạy mô phỏng)* | `—` | `R` *(Xem lộ trình Pick)* | `—` | `R` |
| **`MOD-15`** Analytics & Reporting (Excel/PDF) | `R,X` | `R,X` | `R,X` | `R` *(KPI Nhập kho)* | `R` *(KPI Xuất kho)* | `R,X` *(Báo cáo QC)* | `R,X` |
| **`MOD-16`** Notification & Alert Center | `R,U,A` | `R,U,A` | `R,U` *(Ack)* | `R,U` *(Ack của mình)* | `R,U` *(Ack của mình)* | `R,U` *(Ack QC/Recall)* | `R` |
| **`MOD-17`** User & Role Management (RBAC) | `R,C,U,D,A` | `R` *(Xem danh sách NV)* | `—` | `—` | `—` | `—` | `—` |
| **`MOD-18`** Audit Log & System Settings | `R,C,U,D,X` | `R` *(Audit kho + Settings `is_sensitive=false`)* | `R` *(Audit tồn kho + Settings `is_sensitive=false`)* | `—` | `—` | `R` *(Audit QC)* | `R` *(Full Audit + Settings `is_sensitive=false`)* |

> **Làm rõ quy tắc `MOD-18` (`system_settings`):**  
> - Endpoint `GET /api/v1/settings` tự động lọc chỉ trả về các cấu hình có `is_sensitive = false` đối với `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, và `VIEWER_AUDITOR`.  
> - Các cấu hình có `is_sensitive = true` và mọi thao tác tạo/cập nhật/xóa (`C, U, D` qua `PUT /api/v1/settings/{key}` / `PATCH /api/v1/settings`) được bảo vệ bởi quyền `settings:read_sensitive` và `settings:write`, chỉ cấp cho `SUPER_ADMIN`.

---

## 4. Danh mục Mã Quyền Chuẩn (`permissions.code`)

Bảng `permissions` sử dụng quy ước đặt tên `<domain>:<action>` nhất quán để gắn vào FastAPI decorators (`require_permissions(...)`). Dưới đây là ánh xạ đầy đủ các mã quyền chuẩn theo 18 phân hệ:

| Module ID | Mã quyền chuẩn (`permissions.code`) | Hành động (`action`) | Mô tả & Các vai trò được gán |
| :--- | :--- | :--- | :--- |
| `MOD-01` | `dashboard:read` | `read` | Xem tổng quan KPI (Backend tự động lọc theo phạm vi vai trò đối với nhân viên vận hành) — *Tất cả 7 vai trò* |
| `MOD-02` | `product:read` | `read` | Xem danh mục & sản phẩm — *Tất cả 7 vai trò* |
| `MOD-02` | `product:create`, `product:update` | `create`, `update` | Tạo & sửa sản phẩm/danh mục — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` |
| `MOD-02` | `product:delete` | `delete` | Vô hiệu hóa sản phẩm/danh mục (`BR-24`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-03` | `batch:read` | `read` | Xem danh sách & chi tiết lô hàng — *Tất cả 7 vai trò* |
| `MOD-03` | `batch:create` | `create` | Tạo lô hàng mới (hoặc khi nhận hàng) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF` |
| `MOD-03` | `batch:update` | `update` | Cập nhật thông tin/trạng thái lô — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR` |
| `MOD-03` | `batch:approve`, `batch:delete`, `batch:export` | `approve`, `delete`, `export` | Phê duyệt/xuất dữ liệu lô (`A, X`: `SUPER_ADMIN`, `WAREHOUSE_MANAGER`); xóa mềm (`D`: `SUPER_ADMIN`) |
| `MOD-04` | `traceability:read` | `read` | Tra cứu phả hệ lô & quét QR — *Tất cả 7 vai trò* |
| `MOD-04` | `traceability:qr_generate` | `create` | Sinh/in nhãn QR Code lô hàng (`GET /api/v1/batches/{id}/qr`, không gộp chung vào `batch:read`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF`, `QC_INSPECTOR` |
| `MOD-04` | `recall:initiate` | `create` / `export` | Khởi tạo lệnh thu hồi lô (giữ hàng `RECALL_HOLD`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `QC_INSPECTOR` |
| `MOD-04` | `recall:approve`, `recall:close` | `approve` | Phê duyệt thu hồi chính thức & đóng thu hồi (`BR-11`, `BR-15`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-05` | `warehouse:read` | `read` | Xem kho, Zone, Rack, Level, Bin — *Tất cả 7 vai trò* |
| `MOD-05` | `warehouse:create`, `warehouse:delete` | `create`, `delete` | Tạo/vô hiệu hóa cấu trúc kho 4 cấp — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-05` | `warehouse:update` | `update` | Cập nhật cấu trúc kho (`SUPER_ADMIN`, `WAREHOUSE_MANAGER`) hoặc cập nhật trạng thái Bin (`INVENTORY_CONTROLLER`) |
| `MOD-06` | `inventory:read` | `read` | Xem tồn kho & sổ cái biến động — *Tất cả 7 vai trò* |
| `MOD-06` | `inventory:adjust_request` | `create` / `update` | Lập & gửi yêu cầu kiểm kê/điều chỉnh tồn kho — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` (`U`), `INVENTORY_CONTROLLER` |
| `MOD-06` | `inventory:adjust_approve` | `approve` | Phê duyệt/từ chối điều chỉnh tồn kho (`BR-15`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-07` | `inbound:read` | `read` | Xem phiếu nhập kho — *Tất cả 7 vai trò* |
| `MOD-07` | `inbound:create`, `inbound:update` | `create`, `update` | Tạo & sửa phiếu nhập kho (chỉ nháp, không bao gồm hủy phiếu đã duyệt) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF` |
| `MOD-07` | `inbound:cancel` | `approve` / `update` | Hủy phiếu nhập kho (`POST /api/v1/inbound-orders/{id}/cancel`, tách riêng khỏi `inbound:update`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-07` | `inbound:delete` | `delete` | Xóa phiếu nhập nháp — `SUPER_ADMIN` |
| `MOD-07` | `inbound:approve` | `approve` | Xác nhận/duyệt phiếu nhập (`CONFIRMED`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-07` | `inbound:receive`, `inbound:putaway` | `execute` | Thực thi nhận hàng vào Staging/Quarantine & Putaway lên kệ — `SUPER_ADMIN`, `RECEIVING_STAFF` |
| `MOD-08` | `outbound:read` | `read` | Xem phiếu xuất & pick tasks — *Tất cả 7 vai trò* |
| `MOD-08` | `outbound:create`, `outbound:update` | `create`, `update` | Tạo & cập nhật phiếu xuất kho — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` |
| `MOD-08` | `outbound:delete` | `delete` | Xóa phiếu xuất nháp — `SUPER_ADMIN` |
| `MOD-08` | `outbound:approve` | `approve` | Phê duyệt & phân bổ FEFO/FIFO (`BR-15`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-08` | `outbound:execute` | `execute` | Thực hiện `pick_tasks` (`start`, `complete`, `short-pick`), `pack`, `dispatch` — `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` |
| `MOD-09` | `transfer:read` | `read` | Xem lệnh điều chuyển — *Tất cả 7 vai trò* |
| `MOD-09` | `transfer:create`, `transfer:update` | `create`, `update` | Tạo & sửa lệnh điều chuyển — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` |
| `MOD-09` | `transfer:delete` | `delete` | Xóa lệnh điều chuyển nháp — `SUPER_ADMIN` |
| `MOD-09` | `transfer:approve` | `approve` | Phê duyệt điều chuyển (`BR-15`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` |
| `MOD-09` | `transfer:dispatch` | `execute` | Xuất điều chuyển tại nguồn (`POST /api/v1/stock-transfers/{id}/dispatch`) — `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` |
| `MOD-09` | `transfer:receive` | `execute` | Nhận & hoàn tất điều chuyển tại đích (`POST /api/v1/stock-transfers/{id}/complete`) — `SUPER_ADMIN`, `RECEIVING_STAFF`, `PICKING_DISPATCH_STAFF` |
| `MOD-10` | `qc:read` | `read` | Xem hồ sơ kiểm tra chất lượng — *Tất cả 7 vai trò* |
| `MOD-10` | `qc:create`, `qc:update`, `qc:inspect` | `create`, `update`, `execute` | Thực hiện kiểm tra QC (`PASS`/`FAIL`/`CONDITIONAL_PASS`) — `SUPER_ADMIN`, `QC_INSPECTOR` |
| `MOD-10` | `qc:approve`, `qc:override` | `approve`, `export` | Phê duyệt hoặc ghi đè kết quả QC (`BR-08`, `BR-15`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-11` | `supplier:read` | `read` | Xem danh sách nhà cung cấp — *6 vai trò* (trừ `PICKING_DISPATCH_STAFF`) |
| `MOD-11` | `supplier:create`, `supplier:update`, `supplier:delete` | `create`, `update`, `delete` | Quản trị nhà cung cấp — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-12` | `sales_order:read` | `read` | Xem đơn bán hàng — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `PICKING_DISPATCH_STAFF`, `VIEWER_AUDITOR` |
| `MOD-12` | `sales_order:create`, `sales_order:update` | `create`, `update` | Tạo & cập nhật đơn bán (không bao gồm hủy đơn đã xác nhận/phân bổ) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` |
| `MOD-12` | `sales_order:cancel` | `approve` / `update` | Hủy đơn bán hàng (`POST /api/v1/sales-orders/{id}/cancel`, tách riêng khỏi `sales_order:update`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-12` | `sales_order:delete`, `sales_order:approve` | `delete`, `approve` | Xóa (`SUPER_ADMIN`); Phê duyệt/xác nhận đơn (`SUPER_ADMIN`, `WAREHOUSE_MANAGER`) |
| `MOD-13` | `digital_twin:read` | `read` | Xem cảnh 3D Digital Twin & inspect Bin — *Tất cả 7 vai trò* |
| `MOD-13` | `digital_twin:layout_edit` | `update` | Chỉnh sửa bố cục/tọa độ 3D Zone & Rack — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-14` | `optimization:read` | `read` | Xem lịch sử & kết quả tối ưu — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `PICKING_DISPATCH_STAFF`, `VIEWER_AUDITOR` |
| `MOD-14` | `optimization:run` | `execute` | Chạy mô phỏng 4 thuật toán tối ưu — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` |
| `MOD-14` | `optimization:apply` | `approve` | Áp dụng đề xuất thành lệnh điều chuyển `REBALANCE` — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-15` | `report:read` | `read` | Xem báo cáo (phạm vi theo vai trò) — *Tất cả 7 vai trò* |
| `MOD-15` | `report:export` | `export` | Xuất tệp `.xlsx` & `.pdf` — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR` *(Báo cáo QC)*, `VIEWER_AUDITOR` |
| `MOD-16` | `alert:read`, `alert:acknowledge` | `read`, `update` | Xem & xác nhận đã đọc cảnh báo (`alert:read` cho cả 7 vai trò; `alert:acknowledge` trừ `VIEWER_AUDITOR`) |
| `MOD-16` | `alert:resolve` | `approve` | Đóng/giải quyết dứt điểm cảnh báo — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-17` | `user:read` | `read` | Xem danh sách nhân sự — `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| `MOD-17` | `user:create`, `user:update`, `user:delete`, `role:assign` | `create`, `update`, `delete`, `approve` | Quản trị người dùng, vai trò & thu hồi token — `SUPER_ADMIN` |
| `MOD-18` | `audit:read` | `read` | Xem nhật ký kiểm toán (lọc phạm vi cho Manager/IC/QC; toàn bộ cho Admin/Auditor) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR`, `VIEWER_AUDITOR` |
| `MOD-18` | `audit:export` | `export` | Xuất nhật ký kiểm toán — `SUPER_ADMIN` |
| `MOD-18` | `settings:read_non_sensitive` | `read` | Đọc `system_settings` (`is_sensitive = false`) — `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `VIEWER_AUDITOR` |
| `MOD-18` | `settings:read_sensitive`, `settings:write` | `read`, `create`, `update`, `delete` | Đọc cấu hình nhạy cảm & thay đổi mọi `system_settings` — `SUPER_ADMIN` |

---

## 5. Quy tắc Phân tách Trách nhiệm (Maker–Checker / Segregation of Duties – `BR-15`)

Khi tham số hệ thống `system_settings.enforce_maker_checker = true` (mặc định bật ở môi trường vận hành chuẩn), Domain Service bắt buộc kiểm tra bất biến `checker_id != maker_id` trên các luồng nghiệp vụ trọng yếu sau:

| Luồng nghiệp vụ | Maker (Người khởi xướng) | Checker (Người phê duyệt / Ghi đè) | Ràng buộc DB & Service | Ngoại lệ khẩn cấp |
| :--- | :--- | :--- | :--- | :--- |
| **Phê duyệt Phiếu xuất kho (`MOD-08`)** | `outbound_orders.requested_by` | `outbound_orders.approved_by` | `approved_by != requested_by` | `SUPER_ADMIN` (ghi log `EMERGENCY_SELF_APPROVE` vào `audit_logs`) |
| **Phê duyệt Lệnh điều chuyển (`MOD-09`)** | `stock_transfers.requested_by` | `stock_transfers.approved_by` | `approved_by != requested_by` | `SUPER_ADMIN` (ghi log đặc biệt) |
| **Phê duyệt Điều chỉnh tồn kho (`MOD-06`)** | `inventory_adjustments.requested_by` | `inventory_adjustments.approved_by` | `approved_by != requested_by` | `SUPER_ADMIN` (ghi log đặc biệt) |
| **Ghi đè kết quả QC (`MOD-10`)** | `quality_inspections.inspector_id` | `quality_inspections.overridden_by` | `overridden_by != inspector_id` + bắt buộc `override_reason` (`min_length=10`) | `SUPER_ADMIN` (ghi log `QC_OVERRIDDEN` + `audit_logs`) |
| **Phê duyệt Thu hồi lô (`MOD-04`)** | `batch_recalls.initiated_by` | `batch_recalls.approved_by` | `approved_by != initiated_by` | `SUPER_ADMIN` (ghi log `RECALL_EMERGENCY_APPROVE`) |
| **Xác nhận Phiếu nhập (`MOD-07`)** | `inbound_orders.created_by` | `inbound_orders.approved_by` | `approved_by != created_by` (khi duyệt từ `DRAFT → CONFIRMED`) | `SUPER_ADMIN` (ghi log đặc biệt) |

Nếu vi phạm quy tắc Maker–Checker, Backend lập tức từ chối giao dịch và trả về HTTP `403 FORBIDDEN` với mã lỗi chuẩn `MAKER_CHECKER_VIOLATION`.

---

## 6. Quy tắc Thực thi Bảo mật tại Backend (Zero-Trust Backend Enforcement)

1. **Chuỗi xác thực JWT (`get_current_active_user`):**
   - Tách `Authorization: Bearer <access_jwt>` từ HTTP Header (hoặc `token` query/subprotocol cho WebSocket handshake).
   - Xác minh chữ ký JWT (thuật toán `HS256`/`RS256`), `exp` (15 phút), và `sub` (`user_id`). Nếu thiếu/sai/hết hạn → trả `401 UNAUTHORIZED` (`AUTH_TOKEN_INVALID` hoặc `AUTH_TOKEN_EXPIRED`).
   - Truy vấn `users` (kèm cache ngắn hoặc query trực tiếp có index PK): kiểm tra `users.is_active == true` và `jwt.token_version == users.token_version`. Nếu không khớp → trả `401 UNAUTHORIZED` (`TOKEN_REVOKED`).
2. **Kiểm tra phân quyền (`require_permissions(*required_codes)`):**
   - Nạp tập hợp `permissions.code` hiệu lực của user từ `user_roles → role_permissions → permissions`.
   - Nếu thiếu bất kỳ mã quyền yêu cầu nào → trả `403 FORBIDDEN` (`PERMISSION_DENIED`), đồng thời ghi log cảnh báo bảo mật nếu phát hiện truy cập trái phép lặp lại.
3. **Phân biệt rõ ràng `401` vs `403`:**
   - **`401 Unauthorized`**: Chưa đăng nhập, token giả mạo, token hết hạn, tài khoản đã bị vô hiệu hóa, hoặc `token_version` đã bị thu hồi.
   - **`403 Forbidden`**: Đã xác thực hợp lệ nhưng vai trò hiện tại không có quyền trên tài nguyên/hành động (`MOD-17`, `MOD-18`, nút Approve...), vi phạm phạm vi kho/dữ liệu (ví dụ `QC_INSPECTOR` gọi `GET /api/v1/audit-logs` với filter ngoài QC), hoặc vi phạm Maker–Checker (`BR-15`).
4. **Kiểm soát phạm vi dữ liệu theo vai trò (Row/Domain Scoping):**
   - `MOD-01` & `MOD-15`: `RECEIVING_STAFF` chỉ nhận dữ liệu KPI nhập kho; `PICKING_DISPATCH_STAFF` chỉ nhận dữ liệu KPI xuất kho/lộ trình nhặt hàng; `QC_INSPECTOR` chỉ nhận dữ liệu kiểm tra chất lượng & lô cách ly.
   - `MOD-18` `GET /api/v1/audit-logs`: `WAREHOUSE_MANAGER` chỉ đọc log vận hành kho; `INVENTORY_CONTROLLER` chỉ đọc log biến động tồn kho/lô/điều chuyển; `QC_INSPECTOR` chỉ đọc log kiểm tra QC & Recall; `SUPER_ADMIN` và `VIEWER_AUDITOR` đọc toàn bộ.
   - `MOD-18` `GET /api/v1/settings`: tự động ẩn hoàn toàn các dòng có `is_sensitive = true` đối với mọi vai trò khác `SUPER_ADMIN`.
5. **Bất biến bảng lịch sử ở tầng Cơ sở dữ liệu:**
   - Trigger PostgreSQL `BEFORE UPDATE OR DELETE` trên `batch_events` (`BR-03`) và `audit_logs` (`BR-04`) đảm bảo ngay cả tài khoản `SUPER_ADMIN` hoặc kết nối SQL trực tiếp từ ứng dụng cũng không thể sửa/xóa dấu vết lịch sử.
