# KIỂM TOÁN 86 QUYỀN RBAC & ĐỀ XUẤT NHÓM QUYỀN `XEM / THAO TÁC / DUYỆT` (GIAI ĐOẠN 3)

**Phạm vi tài liệu:**
1. Liệt kê đầy đủ **toàn bộ 86 quyền RBAC** hiện có trong PostgreSQL (`permissions` & `role_permissions`), đánh dấu rõ **11 quyền thuộc phân hệ ẩn** (được bảo toàn 100% trong CSDL, chỉ ẩn tự động trên giao diện `Ma trận Phân quyền RBAC` tại `/users` khi cờ tính năng tắt).
2. Đề xuất thiết kế (chưa triển khai code — chờ quyết định nếu muốn áp dụng ở phiên bản sau) gom nhóm quyền theo từng phân hệ chuẩn **`Xem / Thao tác / Duyệt`**.

---

## 1. Tổng hợp Thực trạng 86 Quyền RBAC

- **Tổng số quyền trong CSDL:** **86 quyền** (`7` vai trò chuẩn: `SA`=SUPER_ADMIN `86`, `WM`=WAREHOUSE_MANAGER `66`, `IC`=INVENTORY_CONTROLLER `40`, `RS`=RECEIVING_STAFF `23`, `PDS`=PICKING_DISPATCH_STAFF `19`, `QC`=QC_INSPECTOR `23`, `VA`=VIEWER_AUDITOR `20`).
- **Số quyền hiển thị mặc định khi tắt cờ ERP/BPM (`FEATURE_*=false`):** **75 quyền cốt lõi** trên 16 nhóm chức năng WMS.
- **Số quyền tự động ẩn trên UI khi tắt cờ:** **11 quyền** (`4 procurement:*`, `6 sales_order:*`, `1 workflow:manage`) — bật cờ tương ứng lên `true` sẽ tự động hiển thị trở lại trên ma trận UI mà không cần đụng vào DB.
- *(Lưu ý về `MOD-14` `optimization:*`: 3 quyền `optimization:read`, `optimization:run`, `optimization:apply` vẫn được giữ hiển thị dưới nhãn **MOD-14 · Tối ưu Sắp xếp Kệ ABC (Slotting)** vì thuật toán cốt lõi ABC Slotting vẫn đang hoạt động).*

### Bảng Kiểm kê Toàn bộ 86 Quyền RBAC

| # | Mã quyền (`code`) | Module | Action | Mô tả | Vai trò được cấp | Trạng thái Feature Flag |
|---:|---|---|---|---|---|---|
| 1 | `dashboard:read` | MOD-01 | `read` | Xem Dashboard tổng quan | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 2 | `product:read` | MOD-02 | `read` | Xem danh mục và sản phẩm | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 3 | `product:create` | MOD-02 | `create` | Tạo sản phẩm và danh mục | SA,WM,IC | **Đang bật (Lõi)** |
| 4 | `product:update` | MOD-02 | `update` | Cập nhật sản phẩm/danh mục & tính lại ABC | SA,WM,IC | **Đang bật (Lõi)** |
| 5 | `product:delete` | MOD-02 | `delete` | Vô hiệu hóa sản phẩm/danh mục | SA,WM | **Đang bật (Lõi)** |
| 6 | `batch:read` | MOD-03 | `read` | Xem danh sách và chi tiết lô hàng | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 7 | `batch:create` | MOD-03 | `create` | Tạo lô hàng mới | SA,WM,IC,RS | **Đang bật (Lõi)** |
| 8 | `batch:update` | MOD-03 | `update` | Cập nhật thông tin/trạng thái lô | SA,WM,IC,QC | **Đang bật (Lõi)** |
| 9 | `batch:approve` | MOD-03 | `approve` | Phê duyệt thao tác lô hàng *(dự phòng DB)* | SA,WM | **Đang bật (Lõi)** |
| 10 | `batch:delete` | MOD-03 | `delete` | Xóa mềm lô hàng *(dự phòng DB)* | SA | **Đang bật (Lõi)** |
| 11 | `batch:export` | MOD-03 | `export` | Xuất dữ liệu lô hàng *(dự phòng DB)* | SA,WM | **Đang bật (Lõi)** |
| 12 | `traceability:read` | MOD-04 | `read` | Tra cứu phả hệ lô & quét QR | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 13 | `traceability:qr_generate` | MOD-04 | `create` | Sinh/in nhãn QR lô hàng | SA,WM,IC,RS,QC | **Đang bật (Lõi)** |
| 14 | `recall:initiate` | MOD-04 | `create` | Khởi tạo lệnh thu hồi lô (`RECALL_HOLD`) | SA,WM,QC | **Đang bật (Lõi)** |
| 15 | `recall:approve` | MOD-04 | `approve` | Phê duyệt thu hồi lô chính thức | SA,WM | **Đang bật (Lõi)** |
| 16 | `recall:close` | MOD-04 | `approve` | Đóng hồ sơ thu hồi lô | SA,WM | **Đang bật (Lõi)** |
| 17 | `warehouse:read` | MOD-05 | `read` | Xem cấu trúc kho 4 cấp | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 18 | `warehouse:create` | MOD-05 | `create` | Tạo kho/Zone/Rack/Level/Bin | SA,WM | **Đang bật (Lõi)** |
| 19 | `warehouse:update` | MOD-05 | `update` | Cập nhật cấu trúc kho hoặc trạng thái Bin | SA,WM,IC | **Đang bật (Lõi)** |
| 20 | `warehouse:delete` | MOD-05 | `delete` | Vô hiệu hóa cấu trúc kho *(dự phòng DB)* | SA,WM | **Đang bật (Lõi)** |
| 21 | `inventory:read` | MOD-06 | `read` | Xem tồn kho và sổ cái biến động | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 22 | `inventory:adjust_request` | MOD-06 | `create` | Lập yêu cầu kiểm kê/điều chỉnh tồn kho | SA,WM,IC | **Đang bật (Lõi)** |
| 23 | `inventory:adjust_approve` | MOD-06 | `approve` | Phê duyệt điều chỉnh tồn kho | SA,WM | **Đang bật (Lõi)** |
| 24 | `scan:override` | MOD-06 | `approve` | Ghi đè xác thực quét Barcode/QR khi tem hỏng | SA,WM | **Đang bật (Lõi)** |
| 25 | `inbound:read` | MOD-07 | `read` | Xem phiếu nhập kho | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 26 | `inbound:create` | MOD-07 | `create` | Tạo phiếu nhập kho | SA,WM,IC,RS | **Đang bật (Lõi)** |
| 27 | `inbound:update` | MOD-07 | `update` | Sửa phiếu nhập nháp | SA,WM,IC,RS | **Đang bật (Lõi)** |
| 28 | `inbound:cancel` | MOD-07 | `approve` | Hủy phiếu nhập kho | SA,WM | **Đang bật (Lõi)** |
| 29 | `inbound:delete` | MOD-07 | `delete` | Xóa phiếu nhập nháp *(dự phòng DB)* | SA | **Đang bật (Lõi)** |
| 30 | `inbound:approve` | MOD-07 | `approve` | Phê duyệt phiếu nhập kho | SA,WM | **Đang bật (Lõi)** |
| 31 | `inbound:receive` | MOD-07 | `execute` | Thực thi nhận hàng vào Staging/Quarantine | SA,RS | **Đang bật (Lõi)** |
| 32 | `inbound:putaway` | MOD-07 | `execute` | Thực thi xếp kệ (Putaway) | SA,RS | **Đang bật (Lõi)** |
| 33 | `outbound:read` | MOD-08 | `read` | Xem phiếu xuất và pick tasks | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 34 | `outbound:create` | MOD-08 | `create` | Tạo phiếu xuất kho | SA,WM,IC | **Đang bật (Lõi)** |
| 35 | `outbound:update` | MOD-08 | `update` | Cập nhật phiếu xuất kho *(dự phòng DB)* | SA,WM,IC | **Đang bật (Lõi)** |
| 36 | `outbound:delete` | MOD-08 | `delete` | Xóa phiếu xuất nháp *(dự phòng DB)* | SA | **Đang bật (Lõi)** |
| 37 | `outbound:approve` | MOD-08 | `approve` | Phê duyệt & phân bổ FEFO/FIFO | SA,WM | **Đang bật (Lõi)** |
| 38 | `outbound:execute` | MOD-08 | `execute` | Thực hiện pick/pack/dispatch | SA,PDS | **Đang bật (Lõi)** |
| 39 | `transfer:read` | MOD-09 | `read` | Xem lệnh điều chuyển | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 40 | `transfer:create` | MOD-09 | `create` | Tạo lệnh điều chuyển | SA,WM,IC | **Đang bật (Lõi)** |
| 41 | `transfer:update` | MOD-09 | `update` | Cập nhật lệnh điều chuyển *(dự phòng DB)* | SA,WM,IC | **Đang bật (Lõi)** |
| 42 | `transfer:delete` | MOD-09 | `delete` | Xóa lệnh điều chuyển nháp *(dự phòng DB)* | SA | **Đang bật (Lõi)** |
| 43 | `transfer:approve` | MOD-09 | `approve` | Phê duyệt điều chuyển | SA,WM,IC | **Đang bật (Lõi)** |
| 44 | `transfer:dispatch` | MOD-09 | `execute` | Xuất điều chuyển tại nguồn | SA,PDS | **Đang bật (Lõi)** |
| 45 | `transfer:receive` | MOD-09 | `execute` | Nhận hoàn tất điều chuyển tại đích | SA,RS,PDS | **Đang bật (Lõi)** |
| 46 | `qc:read` | MOD-10 | `read` | Xem hồ sơ kiểm định QC | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 47 | `qc:create` | MOD-10 | `create` | Tạo phiếu kiểm định QC *(dự phòng DB)* | SA,QC | **Đang bật (Lõi)** |
| 48 | `qc:update` | MOD-10 | `update` | Cập nhật phiếu QC *(dự phòng DB)* | SA,QC | **Đang bật (Lõi)** |
| 49 | `qc:inspect` | MOD-10 | `execute` | Thực hiện kết luận QC | SA,QC | **Đang bật (Lõi)** |
| 50 | `qc:approve` | MOD-10 | `approve` | Phê duyệt QC *(dự phòng DB)* | SA,WM | **Đang bật (Lõi)** |
| 51 | `qc:override` | MOD-10 | `export` | Ghi đè kết quả QC (Maker-Checker) | SA,WM | **Đang bật (Lõi)** |
| 52 | `supplier:read` | MOD-11 | `read` | Xem danh sách nhà cung cấp | SA,WM,IC,RS,QC,VA | **Đang bật (Lõi)** |
| 53 | `supplier:create` | MOD-11 | `create` | Tạo nhà cung cấp | SA,WM | **Đang bật (Lõi)** |
| 54 | `supplier:update` | MOD-11 | `update` | Cập nhật nhà cung cấp | SA,WM | **Đang bật (Lõi)** |
| 55 | `supplier:delete` | MOD-11 | `delete` | Vô hiệu hóa nhà cung cấp | SA,WM | **Đang bật (Lõi)** |
| 56 | `sales_order:read` | MOD-12 | `read` | Xem đơn bán hàng | SA,WM,IC,PDS,VA | **ẨN UI (`FEATURE_SALES_ORDERS=false`)** |
| 57 | `sales_order:create` | MOD-12 | `create` | Tạo đơn bán hàng | SA,WM,IC | **ẨN UI (`FEATURE_SALES_ORDERS=false`)** |
| 58 | `sales_order:update` | MOD-12 | `update` | Cập nhật đơn bán hàng *(dự phòng DB)* | SA,WM,IC | **ẨN UI (`FEATURE_SALES_ORDERS=false`)** |
| 59 | `sales_order:cancel` | MOD-12 | `approve` | Hủy đơn bán hàng | SA,WM | **ẨN UI (`FEATURE_SALES_ORDERS=false`)** |
| 60 | `sales_order:delete` | MOD-12 | `delete` | Xóa đơn bán hàng *(dự phòng DB)* | SA | **ẨN UI (`FEATURE_SALES_ORDERS=false`)** |
| 61 | `sales_order:approve` | MOD-12 | `approve` | Xác nhận đơn bán hàng | SA,WM | **ẨN UI (`FEATURE_SALES_ORDERS=false`)** |
| 62 | `digital_twin:read` | MOD-13 | `read` | Xem cảnh 3D Digital Twin & Pick Path | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 63 | `digital_twin:layout_edit` | MOD-13 | `update` | Chỉnh sửa tọa độ bố cục 3D | SA,WM | **Đang bật (Lõi)** |
| 64 | `optimization:read` | MOD-14 | `read` | Xem kết quả tối ưu ABC Slotting | SA,WM,IC,PDS,VA | **Đang bật (Slotting Lõi)** |
| 65 | `optimization:run` | MOD-14 | `execute` | Chạy mô phỏng ABC Slotting | SA,WM,IC | **Đang bật (Slotting Lõi)** |
| 66 | `optimization:apply` | MOD-14 | `approve` | Áp dụng đề xuất Slotting thành lệnh điều chuyển | SA,WM | **Đang bật (Slotting Lõi)** |
| 67 | `report:read` | MOD-15 | `read` | Xem 6 báo cáo thống kê | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 68 | `report:export` | MOD-15 | `export` | Xuất báo cáo Excel/PDF | SA,WM,IC,QC,VA | **Đang bật (Lõi)** |
| 69 | `alert:read` | MOD-16 | `read` | Xem danh sách cảnh báo | SA,WM,IC,RS,PDS,QC,VA | **Đang bật (Lõi)** |
| 70 | `alert:acknowledge` | MOD-16 | `update` | Xác nhận đã đọc/tiếp nhận cảnh báo | SA,WM,IC,RS,PDS,QC | **Đang bật (Lõi)** |
| 71 | `alert:resolve` | MOD-16 | `approve` | Giải quyết/đóng cảnh báo | SA,WM | **Đang bật (Lõi)** |
| 72 | `user:read` | MOD-17 | `read` | Xem danh sách nhân sự & ma trận RBAC | SA,WM | **Đang bật (Lõi)** |
| 73 | `user:create` | MOD-17 | `create` | Tạo tài khoản người dùng | SA | **Đang bật (Lõi)** |
| 74 | `user:update` | MOD-17 | `update` | Cập nhật/khóa tài khoản, thu hồi phiên, phạm vi kho | SA | **Đang bật (Lõi)** |
| 75 | `user:delete` | MOD-17 | `delete` | Vô hiệu hóa tài khoản | SA | **Đang bật (Lõi)** |
| 76 | `role:assign` | MOD-17 | `approve` | Gán và thu hồi vai trò RBAC | SA | **Đang bật (Lõi)** |
| 77 | `audit:read` | MOD-18 | `read` | Xem nhật ký kiểm toán | SA,WM,IC,QC,VA | **Đang bật (Lõi)** |
| 78 | `audit:export` | MOD-18 | `export` | Xuất nhật ký kiểm toán | SA | **Đang bật (Lõi)** |
| 79 | `settings:read_non_sensitive` | MOD-18 | `read` | Đọc cấu hình vận hành không nhạy cảm | SA,WM,IC,VA | **Đang bật (Lõi)** |
| 80 | `settings:read_sensitive` | MOD-18 | `read` | Đọc cấu hình bảo mật nhạy cảm | SA | **Đang bật (Lõi)** |
| 81 | `settings:write` | MOD-18 | `update` | Thay đổi cấu hình hệ thống | SA | **Đang bật (Lõi)** |
| 82 | `workflow:manage` | MOD-18 | `update` | Quản trị phê duyệt đa cấp, SLA & ngoại lệ | SA,WM | **ẨN UI (`FEATURE_WORKFLOWS=false`)** |
| 83 | `procurement:read` | MOD-11 | `read` | Xem PR/PO và lịch nhập dự kiến | SA,WM,IC,RS,VA | **ẨN UI (`FEATURE_PROCUREMENT=false`)** |
| 84 | `procurement:create` | MOD-11 | `create` | Tạo PR/PO & chuyển đổi đề xuất bổ sung | SA,WM,IC | **ẨN UI (`FEATURE_PROCUREMENT=false`)** |
| 85 | `procurement:update` | MOD-11 | `update` | Cập nhật PR/PO ở trạng thái nháp | SA,WM,IC | **ẨN UI (`FEATURE_PROCUREMENT=false`)** |
| 86 | `procurement:approve` | MOD-11 | `approve` | Phê duyệt PR/PO, gửi NCC & đóng PO | SA,WM | **ẨN UI (`FEATURE_PROCUREMENT=false`)** |

---

## 2. Đề xuất Phương án Nhóm Quyền Theo Phân hệ: `Xem / Thao tác / Duyệt` *(Chưa triển khai code)*

### 2.1 Vấn đề của mô hình 86 quyền chi tiết hiện tại
- Nhiều phân hệ tách nhỏ tới 6–8 quyền (`create`, `update`, `delete`, `execute`, `cancel`, `approve`) trong khi có **14 quyền dự phòng trong DB chưa có route riêng** và trên thực tế vận hành kho, người quản trị phân quyền theo đúng **3 cấp độ trách nhiệm (Maker – Checker – Viewer)**:
  1. **`Xem` (`VIEW`):** Tra cứu danh sách, xem chi tiết, quét tra cứu, tải/xuất báo cáo (`read`, `export`).
  2. **`Thao tác` (`OPERATE`):** Tạo phiếu nháp, cập nhật thông tin, thực thi nghiệp vụ sàn kho như nhận hàng, xếp kệ, lấy hàng, kiểm định QC, chạy mô phỏng (`create`, `update`, `execute`, `delete`).
  3. **`Duyệt` (`APPROVE`):** Phê duyệt chứng từ, hủy chứng từ đã xác nhận, ghi đè ngoại lệ Maker–Checker (`approve`, `cancel`, `override`, `assign`).

### 2.2 Bảng Ánh xạ Đề xuất 16 Phân hệ Lõi sang Mô hình 3 Cấp (`Xem / Thao tác / Duyệt`)

| Phân hệ | Quyền `Xem` (`*:view`) | Quyền `Thao tác` (`*:operate`) | Quyền `Duyệt` (`*:approve`) |
| :--- | :--- | :--- | :--- |
| **1. Dashboard** | `dashboard:read` | — | — |
| **2. Sản phẩm & Danh mục** | `product:read` | `product:create`, `product:update`, `product:delete` | — |
| **3. Nhà cung cấp** | `supplier:read` | `supplier:create`, `supplier:update`, `supplier:delete` | — |
| **4. Nhà kho & Vị trí 3D** | `warehouse:read` | `warehouse:create`, `warehouse:update`, `warehouse:delete` | — |
| **5. Lô hàng (Batches)** | `batch:read`, `batch:export` | `batch:create`, `batch:update`, `batch:delete` | `batch:approve` |
| **6. Truy xuất & Thu hồi** | `traceability:read` | `traceability:qr_generate`, `recall:initiate` | `recall:approve`, `recall:close` |
| **7. Tồn kho & Kiểm kê** | `inventory:read` | `inventory:adjust_request` | `inventory:adjust_approve`, `scan:override` |
| **8. Nhập kho & Putaway** | `inbound:read` | `inbound:create`, `inbound:update`, `inbound:delete`, `inbound:receive`, `inbound:putaway` | `inbound:approve`, `inbound:cancel` |
| **9. Kiểm soát Chất lượng** | `qc:read` | `qc:create`, `qc:update`, `qc:inspect` | `qc:approve`, `qc:override` |
| **10. Xuất kho FEFO/FIFO** | `outbound:read` | `outbound:create`, `outbound:update`, `outbound:delete`, `outbound:execute` | `outbound:approve` |
| **11. Điều chuyển 2 pha** | `transfer:read` | `transfer:create`, `transfer:update`, `transfer:delete`, `transfer:dispatch`, `transfer:receive` | `transfer:approve` |
| **12. Bản sao số 3D** | `digital_twin:read` | `digital_twin:layout_edit` | — |
| **13. Tối ưu Slotting** | `optimization:read` | `optimization:run` | `optimization:apply` |
| **14. Báo cáo Thống kê** | `report:read`, `report:export` | — | — |
| **15. Cảnh báo Hệ thống** | `alert:read` | `alert:acknowledge` | `alert:resolve` |
| **16. Quản trị, Audit & Cấu hình** | `user:read`, `audit:read`, `settings:read_non_sensitive` | `user:create`, `user:update`, `user:delete`, `settings:write` | `role:assign`, `audit:export`, `settings:read_sensitive` |

### 2.3 Cách áp dụng không phá vỡ Backend hiện tại (nếu triển khai ở giai đoạn tiếp theo)
- **Tầng giao diện Quản trị Vai trò (UI Grouping):** Không cần đổi tên 86 mã quyền ở các router Backend; chỉ cần hiển thị mỗi phân hệ dưới dạng **3 ô gạt (`Xem` / `Thao tác` / `Duyệt`)** trên UI, khi bật/tắt 1 ô sẽ tự động gán/thu hồi nhóm mã quyền con tương ứng qua `PUT /api/v1/roles/{role_id}/permissions` (tăng `token_version` cho các tài khoản thuộc vai trò đó).
- **Lợi ích:** Giảm từ 75 dòng quyền kỹ thuật xuống **16 dòng phân hệ × 3 cột (`Xem / Thao tác / Duyệt`)** cực kỳ dễ hiểu với quản lý kho, trong khi giữ nguyên 100% tính chặt chẽ ở tầng API (ví dụ vẫn tách riêng nhân viên nhận hàng `RECEIVING_STAFF` với nhân viên lấy hàng `PICKING_DISPATCH_STAFF` nếu cần chế độ nâng cao).

