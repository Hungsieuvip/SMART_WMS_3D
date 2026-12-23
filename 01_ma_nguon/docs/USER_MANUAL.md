# HƯỚNG DẪN SỬ DỤNG HỆ THỐNG (USER MANUAL)

**Hệ thống:** Smart Warehouse Management & Batch Traceability System with 3D Digital Twin
**Giao diện Web:** Hỗ trợ Light Mode / Dark Mode, Desktop 1280px+ & Tablet responsive

---

## 1. Tài khoản Mẫu & Phân quyền 7 Vai trò (RBAC)

Sau khi chạy khởi tạo dữ liệu mẫu (`db-init` / `seed_data`), hệ thống cung cấp 7 tài khoản tương ứng 7 vai trò nghiệp vụ với mật khẩu mặc định phục vụ kiểm thử: `Password123!` *(bắt buộc đổi mật khẩu ngay trên môi trường vận hành thực tế)*.

| Username | Email | Vai trò | Phạm vi Thao tác Chính |
| :--- | :--- | :--- | :--- |
| `admin_sys` | `admin@smartwms.vn` | **SUPER_ADMIN** | Toàn quyền hệ thống, quản lý User/Role, xem & sửa cấu hình nhạy cảm (`System Settings`), Audit Logs |
| `mgr_kho` | `manager@smartwms.vn` | **WAREHOUSE_MANAGER** | Điều hành kho, duyệt Inbound/Outbound/Transfer, phê duyệt Điều chỉnh/Thu hồi lô (Checker), 3D Digital Twin, Tối ưu hóa |
| `ctrl_tonkho` | `controller@smartwms.vn` | **INVENTORY_CONTROLLER** | Quản lý sản phẩm/lô, kiểm kê & tạo phiếu Điều chỉnh tồn kho, quét lô hết hạn, quét QR truy xuất |
| `staff_nhap` | `receiving@smartwms.vn` | **RECEIVING_STAFF** | Tạo/xác nhận nhận hàng Inbound, thực hiện xếp hàng vào Bin (Putaway), chuyển giao QC |
| `staff_xuat` | `picking@smartwms.vn` | **PICKING_DISPATCH_STAFF** | Thực hiện soạn hàng (Pick Task) theo đường đi FEFO, xuất kho (Dispatch), nhận/giao điều chuyển kho |
| `qc_vien` | `qc@smartwms.vn` | **QC_INSPECTOR** | Kiểm tra chất lượng lô hàng (`PASS` / `FAIL` / `CONDITIONAL_PASS`), khởi tạo lệnh thu hồi lô (Recall Maker), truy xuất QR |
| `auditor_xem` | `auditor@smartwms.vn` | **VIEWER_AUDITOR** | Xem Dashboard, tồn kho, 3D Digital Twin, Audit Logs, xuất báo cáo Excel/PDF (Chỉ đọc — bị chặn mọi thao tác ghi) |

---

## 2. Hướng dẫn Đăng nhập & Điều hướng Chung

1. Truy cập địa chỉ hệ thống (ví dụ `http://localhost:3000` khi chạy Docker hoặc `http://localhost:5173` khi chạy Dev).
2. Nhập **Username hoặc Email** và **Mật khẩu** (có thể chọn nhanh tài khoản demo ở khung gợi ý tại màn hình Login).
3. Thanh **Topbar** cung cấp:
   - **Chọn Kho đang làm việc (Warehouse Context Switcher):** Lọc nhanh dữ liệu vận hành/3D theo kho (`WH-HCM-01` hoặc `WH-HN-02`).
   - **Chuông Cảnh báo (Notifications):** Xem các cảnh báo tồn kho thấp, cận hạn/hết hạn, sai lệch điều chuyển theo thời gian thực.
   - **Nút Light / Dark Mode:** Đổi giao diện sáng/tối đồng bộ cả bảng biểu và không gian 3D.
4. **Sidebar Trái:** Nhóm theo 6 phân hệ; các mục không thuộc quyền của tài khoản hiện tại sẽ được tự động bảo vệ/ẩn.

---

## 3. Quy trình Vận hành Chuẩn (Standard Operating Procedures)

### 3.1. Nhập kho → Kiểm tra QC → Xếp hàng vào Kệ (`Inbound → QC → Putaway`)
1. **Nhân viên nhập kho (`staff_nhap`)** vào mục **Inbound** → **Tạo đơn nhập**, chọn Nhà cung cấp, Kho nhập và danh sách Sản phẩm/Số lượng dự kiến → Bấm **Confirm**.
2. Khi xe hàng tới bến, bấm **Receive**, nhập số lượng thực nhận, số lô nhà cung cấp (`supplier_lot_code`), ngày sản xuất & hạn sử dụng → Hệ thống tự sinh **Lô hàng (Batch)** và **Mã QR HMAC** ở trạng thái chờ kiểm định (`qty_quarantined`).
3. **Nhân viên QC (`qc_vien`)** vào **Quality Control** → Tạo phiếu kiểm tra cho lô vừa nhận:
   - Chọn **PASS** để giải phóng toàn bộ sang số lượng khả dụng (`qty_available`).
   - Chọn **FAIL** để giữ nguyên cách ly, chặn tuyệt đối mọi thao tác xuất kho.
4. **Nhân viên nhập kho** quay lại **Inbound** → Bấm **Putaway**, chọn các **Bin** đích phù hợp (hệ thống tự kiểm tra sức chứa trọng lượng/thể tích và độ tương thích loại lưu trữ `COLD`/`DRY`/`AMBIENT`). Sau Putaway, mô hình 3D cập nhật màu Bin tức thì qua WebSocket.

### 3.2. Phân bổ FEFO & Xuất kho (`Sales Order → Outbound FEFO → Dispatch`)
1. Vào **Orders** tạo **Sales Order** cho khách hàng (hoặc liên kết đơn hàng có sẵn).
2. Vào **Outbound** → Tạo phiếu xuất từ Sales Order → Quản lý kho (`mgr_kho`) bấm **Approve**.
3. Bấm **Allocate (FEFO/FIFO)**: Hệ thống tự động chọn các lô đạt chuẩn (`RELEASED`, chưa hết hạn, `qty_available > 0`) theo thứ tự **hết hạn sớm nhất trước (FEFO)** hoặc **nhập trước (FIFO)** và giữ chỗ (`qty_reserved`).
4. **Nhân viên soạn hàng (`staff_xuat`)** nhận danh sách **Pick Tasks**, thực hiện lấy hàng ở từng Bin (hỗ trợ *Short-Pick* nếu thực tế thiếu) → Bấm **Complete Pick** → Bấm **Dispatch** để trừ tồn kho, ghi lịch sử `DISPATCHED` và đồng bộ trạng thái đơn hàng.

### 3.3. Điều chuyển Kho 2 Pha (`Stock Transfer`)
1. Vào **Stock Transfer** → Tạo phiếu điều chuyển chọn Kho/Bin nguồn và Kho/Bin đích.
2. Quản lý bấm **Approve** → Kho nguồn bấm **Dispatch** (hàng chuyển sang trạng thái `IN_TRANSIT`).
3. Kho đích kiểm đếm thực tế và bấm **Complete**: Nếu số lượng thực nhận thấp hơn số lượng xuất, hệ thống tự động sinh **Cảnh báo chênh lệch (Variance Alert)** tới bộ phận kiểm soát.

### 3.4. Truy xuất Nguồn gốc, Quét QR & Thu hồi Lô 2 Bước (`Traceability & Recall`)
1. Vào **Traceability**, nhập **Mã Lô (`BATCH-...`)** hoặc quét/dán **QR Token (`QR-...`)** để xem toàn bộ **Timeline bất biến** (từ lúc nhập, QC, xếp kệ, điều chuyển đến các đơn hàng đã xuất).
2. Vào **Batches** bấm biểu tượng QR để tải trực tiếp ảnh **QR Code PNG** của lô.
3. Khi phát hiện lô lỗi:
   - **Maker (`qc_vien` / `ctrl_tonkho`)** tạo lệnh **Initiate Recall** → Toàn bộ tồn kho còn lại của lô bị phong tỏa cách ly tức thì (`qty_quarantined`).
   - **Checker (`mgr_kho`, bắt buộc khác người tạo)** vào phê duyệt **Approve Recall** → Hệ thống ghi nhận đầy đủ danh sách **Bin & Sales Order bị ảnh hưởng (`BatchRecallImpact`)** và bật cảnh báo đỏ trên **3D Digital Twin**.

### 3.5. Tương tác với Bản sao số Kho 3D (`3D Digital Twin`)
1. Mở trang **3D Digital Twin** (hoặc chọn kho ở Topbar).
2. **Điều hướng Camera:** Kéo chuột trái để xoay (**Orbit**), cuộn chuột để phóng to/thu nhỏ (**Zoom**), kéo chuột phải để trượt (**Pan**).
3. **Tìm kiếm & Bay Camera:** Nhập **Product SKU** hoặc **Batch Code** ở thanh tìm kiếm → Camera tự động bay mượt đến đúng Bin chứa hàng và tô sáng vị trí.
4. **Chế độ Bản đồ nhiệt (`View Modes`):**
   - `STATUS`: Phân biệt Bin trống, đang sử dụng, đầy, bảo trì/cách ly.
   - `OCCUPANCY_HEATMAP`: Hiển thị mật độ lấp đầy (%) theo dải màu xanh → vàng → đỏ.
   - `EXPIRY_RISK`: Cảnh báo trực quan lô sắp hết hạn (≤ 30 ngày), đã hết hạn hoặc đang cách ly.
5. **Mô phỏng & Playback Lịch sử:** Bật chế độ **Simulation / Playback** để chạy mô phỏng luồng Nhập/Xuất/Điều chuyển hoặc tua lại lịch sử giao dịch thực tế từ sổ cái Database.

### 3.6. Tối ưu hóa Thông minh (`Dashboard & Analytics`)
- Trên **Dashboard** và **Analytics**:
  - Chạy **Slotting Optimization**, **FEFO Routing**, **Space Rebalance**, **Anomaly Risk**, **Demand Forecasting (EWMA)** và **Replenishment (ROP)**.
  - Mọi kết quả chỉ ở trạng thái **Đề xuất (`Advisory`)** — tồn kho không tự thay đổi nếu Quản lý kho chưa bấm phê duyệt (**Safe Apply**).
  - Bấm nút **Xuất Excel (.xlsx)** hoặc **Xuất PDF (.pdf)** tại trang **Analytics** cho 6 mẫu báo cáo đối soát.

