# YÊU CẦU PHI CHỨC NĂNG, TIÊU CHUẨN UI/UX & CHIẾN LƯỢC KIỂM THỬ (NON-FUNCTIONAL REQUIREMENTS)

**Tên dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc theo Lô tích hợp Bản sao số 3D  
**Phiên bản tài liệu:** 1.1 (Phase 1 Deliverable)  
**Tham chiếu chuẩn:** `SPEC.md` (Rev 1.1), `Checklist_BTL_HTTTQL_v2026.pdf` (Tiêu chí 1.4, 2.1–2.4, 5.1–5.3)

---

## 1. Tổng quan & Quy ước Mã định danh NFR

Các yêu cầu phi chức năng (*Non-Functional Requirements – NFR*) định nghĩa ranh giới kỹ thuật về hiệu năng, bảo mật, độ tin cậy, trải nghiệm người dùng, khả năng bảo trì và chiến lược kiểm chứng tự động. Mọi mã NFR tuân thủ quy ước thống nhất theo 6 nhóm:
- `NFR-PERF-*`: Hiệu năng & Khả năng mở rộng
- `NFR-SEC-*`: Bảo mật, Xác thực & Tuân thủ dữ liệu
- `NFR-REL-*`: Độ tin cậy, ACID & Phục hồi lỗi
- `NFR-USE-*`: Chuẩn mực Giao diện UI/UX & Bản địa hóa tiếng Việt
- `NFR-MAINT-*`: Khả năng bảo trì, Clean Architecture & Clean-Room Ops
- `NFR-TEST-*`: Chiến lược Kiểm thử & Truy vết Rubric 5.1–5.3

---

## 2. Yêu cầu Hiệu năng & Khả năng Mở rộng (`NFR-PERF-01` .. `NFR-PERF-06`)

| Mã NFR | Tiêu đề | Chỉ tiêu Định lượng & Ràng buộc Kỹ thuật | Phương thức Kiểm chứng |
| :--- | :--- | :--- | :--- |
| `NFR-PERF-01` | **Độ trễ Phản hồi REST API** | Với tập dữ liệu ≥450+ bản ghi seed (và mở rộng tới 10.000+ dòng tồn kho/lịch sử):<br>• Các truy vấn đọc/lọc danh sách phân trang đạt p95 **< 200 ms**.<br>• Các thao tác giao dịch ghi phức tạp (Putaway, FEFO Allocate, Recall Approval) đạt p95 **< 500 ms**. | Đo thời gian xử lý thông qua `X-Process-Time` header và test hiệu năng API trên container. |
| `NFR-PERF-02` | **Không Tồn tại N+1 Query** | Tuyệt đối không phát sinh truy vấn N+1 khi tải danh sách Master–Detail (`inbound_orders`, `outbound_orders`, `pick_tasks`, `warehouse_bins` 4 tầng). Mọi ORM query liên kết phải sử dụng `selectinload`, `joinedload` hoặc SQL aggregation trực tiếp. | Kiểm tra bộ đếm SQL queries của SQLAlchemy trong Integration Test (`assert query_count <= threshold`). |
| `NFR-PERF-03` | **Phân trang Server-side & Lọc Tối ưu** | Mọi endpoint danh sách (`/batches`, `/inventory/stocks`, `/audit-logs`, `/batch-events`, `/products`) đều hỗ trợ phân trang phía Server (`page`, `page_size` mặc định 20, tối đa 100) kèm các chỉ mục B-Tree/Partial/GIN phù hợp trên PostgreSQL. | Kiểm tra JSON envelope `meta.pagination` và `EXPLAIN ANALYZE` trên các truy vấn lọc chính. |
| `NFR-PERF-04` | **Hiệu năng Render 3D Digital Twin** | Giao diện 3D Three.js / React Three Fiber phải duy trì tốc độ khung hình **≥ 50–60 FPS** trên trình duyệt Desktop chuẩn khi hiển thị **≥ 1.500 Bins** đồng thời.<br>• Bắt buộc sử dụng `THREE.InstancedMesh` cho các khối Bin/Pallet (giữ tổng số WebGL draw calls ổn định ở mức thấp, không tạo 1.500 `<mesh>` React riêng lẻ).<br>• Áp dụng Frustum Culling, tối giản đổ bóng động và giải phóng geometry/material khi chuyển trang. | Kiểm tra Profiler/FPS counter của trình duyệt trên kịch bản stress 1.500+ Bins giả lập. |
| `NFR-PERF-05` | **Độ trễ Đồng bộ WebSocket** | Sự kiện biến động tồn kho (`BIN_STOCK_UPDATED`), đổi trạng thái Bin (`BIN_STATUS_CHANGED`) hoặc cảnh báo thu hồi (`BATCH_RECALLED_HIGHLIGHT`) phải được truyền từ Backend tới các client kết nối trong vòng **< 300 ms** kể từ thời điểm DB `COMMIT`. | Đo chênh lệch timestamp giữa thời điểm commit giao dịch và sự kiện WS client nhận được. |
| `NFR-PERF-06` | **Giới hạn Thời gian Thuật toán Tối ưu (`MOD-14`)** | 4 thuật toán tối ưu (*Slotting, FEFO Routing, Space Rebalance, Anomaly Risk*) xử lý trên snapshot 1 kho (tối đa 2.000 Bins / 1.000 SKUs) phải hoàn tất trong **< 2.0 giây** mà không làm nghẽn Event Loop của các request API khác. | Benchmark thời gian chạy Unit Test thuật toán với tập dữ liệu lớn. |

---

## 3. Yêu cầu Bảo mật & Tuân thủ (`NFR-SEC-01` .. `NFR-SEC-06`)

| Mã NFR | Tiêu đề | Yêu cầu Chi tiết & Cơ chế Bảo vệ | Tham chiếu Quy tắc / Rubric |
| :--- | :--- | :--- | :--- |
| `NFR-SEC-01` | **Xác thực JWT & Xoay vòng Refresh Token** | • Mật khẩu người dùng bắt buộc băm bằng **Argon2id** (hoặc Bcrypt cost ≥12) trước khi lưu DB; tuyệt đối không lưu hay ghi log mật khẩu dạng rõ.<br>• Access Token JWT có thời hạn ngắn (**15 phút**), chứa `sub`, `role`, `token_version`.<br>• Refresh Token lưu dạng băm (`token_hash`) trong bảng `refresh_tokens`, thực hiện xoay vòng (*rotation*) mỗi lần làm mới và thu hồi tức thời khi đăng xuất hoặc tăng `users.token_version`. | `Rubric 2.2`, `UC-01` |
| `NFR-SEC-02` | **Kiểm soát Truy cập Zero-Trust RBAC tại Backend** | • Mọi API (ngoại trừ `/api/v1/health`, `/api/v1/auth/login`, `/api/v1/auth/refresh`) và mọi kết nối WebSocket đều phải qua lớp xác thực danh tính và kiểm tra quyền (`require_permissions(...)`).<br>• Tuân thủ phân tách `MOD-18` `system_settings`: chỉ cho phép `VIEWER_AUDITOR`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` đọc các tham số `is_sensitive = false`; mọi tham số nhạy cảm và thao tác sửa đổi chỉ dành cho `SUPER_ADMIN`.<br>• Thực thi Maker-Checker (`BR-15`) ngay tại Backend Service. | `BR-15`, `BR-20`, `Rubric 3.3` |
| `NFR-SEC-03` | **Chống SQL Injection & Tham số hóa 100%** | 100% truy vấn cơ sở dữ liệu đi qua SQLAlchemy 2.0 ORM hoặc `text(...).bindparams(...)` có tham số hóa (*Parameterized Queries*). Cấm tuyệt đối việc nối chuỗi SQL động từ đầu vào người dùng. | `Rubric 2.2` |
| `NFR-SEC-04` | **Tính Bất biến Dữ liệu Kiểm toán & Lịch sử Lô** | Bảng `audit_logs` và `batch_events` được bảo vệ kép (không có phương thức Update/Delete ở Service + PostgreSQL Trigger chặn `BEFORE UPDATE OR DELETE`). Mọi ngoại lệ hoặc thao tác thất bại liên quan đến bảo mật đều để lại `request_id` truy vết. | `BR-03`, `BR-04` |
| `NFR-SEC-05` | **Bảo vệ Tầng Giao vận, CORS & Rate Limiting** | • Cấu hình CORS chặt chẽ theo danh sách origin từ `.env` (`CORS_ORIGINS`), không dùng `*` kèm credentials.<br>• Áp dụng Rate Limiting cho `/api/v1/auth/login` (ví dụ tối đa 10 lần/phút/IP) chống brute-force.<br>• Bổ sung Security Headers chuẩn (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`). | Tiêu chuẩn an toàn Web API |
| `NFR-SEC-06` | **An toàn Đầu vào & Xuất Tệp tiếng Việt** | • Kiểm tra kiểu tệp, giới hạn kích thước payload và làm sạch (*sanitize*) các chuỗi xuất ra Excel để chống lỗi *CSV/Formula Injection* (tiền tố `=`, `+`, `-`, `@` ở đầu ô chuỗi tự do).<br>• Hỗ trợ đầy đủ mã hóa UTF-8 cho tiếng Việt khi xuất `.xlsx` và `.pdf`. | `BR-21`, `RSK-07` |

---

## 4. Yêu cầu Độ tin cậy & Toàn vẹn Dữ liệu (`NFR-REL-01` .. `NFR-REL-05`)

| Mã NFR | Tiêu đề | Yêu cầu Chi tiết | Tham chiếu |
| :--- | :--- | :--- | :--- |
| `NFR-REL-01` | **Toàn vẹn Giao dịch ACID & Rollback Tuyệt đối** | Mọi quy trình ghi qua nhiều bảng (*Receive + Create Batch + Event; QC + Release + Alert; Putaway + Bin Status + Event; Outbound Dispatch + SalesOrder Sync; Stock Transfer Complete; Recall Hold/Approve*) bắt buộc gói gọn trong một Transaction. Nếu bất kỳ bước nào ném lỗi, toàn bộ thay đổi trên DB bị `ROLLBACK` 100%, đồng thời **không phát bất kỳ WebSocket event hay Notification nào**. | `BR-02`, `Rubric 2.2`, `RSK-01` |
| `NFR-REL-02` | **Cây Ngoại lệ Thống nhất & Cấm Empty Catch** | Toàn bộ Backend sử dụng cây phân cấp ngoại lệ kế thừa từ `AppException` (ví dụ: `DomainValidationError`, `PermissionDeniedError`, `ResourceNotFoundError`, `ConflictStateError`, `InventoryInsufficientError`, `CapacityExceededError`).<br>Global Exception Handler chuyển đổi mọi `AppException` thành JSON Error Envelope chuẩn (`success: false`, `error.code`, `error.message`, `meta.request_id`). **Cấm tuyệt đối khối `except: pass` hay `catch () {}` nuốt lỗi.** | `Rubric 2.2` |
| `NFR-REL-03` | **Chống Deadlock Đồng thời** | Mọi khóa dòng tồn kho nhiều bản ghi đều chuẩn hóa thứ tự khóa tăng dần `(bin_id ASC, batch_id ASC)`. Cấu hình `lock_timeout` hợp lý ở PostgreSQL để phát hiện và xử lý nhẹ nhàng xung đột hiếm gặp với HTTP `409 Conflict` có thể thử lại. | `BR-02`, `RSK-09` |
| `NFR-REL-04` | **Tự phục hồi WebSocket & Đồng bộ Snapshot** | Khi kết nối WebSocket bị gián đoạn: Client tự động kết nối lại theo chiến lược *Exponential Backoff* (1s, 2s, 4s, max 30s), hiển thị badge trạng thái kết nối cho người dùng, và ngay khi kết nối thành công (`onopen`) hoặc phát hiện nhảy số `sequence`, tự động gọi `queryClient.invalidateQueries()` để đồng bộ lại trạng thái mới nhất từ REST API. | `RSK-08` |
| `NFR-REL-05` | **Giám sát Sức khỏe Dịch vụ (Healthcheck & Graceful Shutdown)** | Endpoint `GET /api/v1/health` kiểm tra thực tế kết nối PostgreSQL (`SELECT 1`) trước khi trả HTTP `200 OK`. Docker Compose sử dụng healthcheck để bảo đảm thứ tự khởi động và tắt máy an toàn không làm đứt giao dịch đang xử lý. | `RSK-10`, `Rubric 1.4` |

---

## 5. Tiêu chuẩn Giao diện UI/UX (`NFR-USE-01` .. `NFR-USE-05`)

| Mã NFR | Tiêu đề | Đặc tả Chuẩn mực Giao diện & Trải nghiệm | Tham chiếu |
| :--- | :--- | :--- | :--- |
| `NFR-USE-01` | **Phong cách Modern Enterprise SaaS & Desktop-First** | • Thiết kế theo phong cách **Modern Enterprise SaaS** tinh gọn, mật độ thông tin hợp lý cho vận hành kho chuyên nghiệp (*tương tự hệ thống WMS/ERP hiện đại*).<br>• Tối ưu **Desktop-first** cho màn hình **1280px – 1920px+** (đặc biệt cho bảng dữ liệu đa cột và không gian 3D Digital Twin chia panel Inspector); hỗ trợ responsive mượt mà trên Tablet (`≥768px`) cho thao tác kiểm tra/quét QR. | `ORIGINAL_REQUEST.md` |
| `NFR-USE-02` | **Hỗ trợ Light Mode & Dark Mode Đồng bộ** | Cung cấp nút chuyển đổi giao diện **Light Mode / Dark Mode** (Tailwind `class` strategy, lưu tùy chọn theo người dùng). Khi chuyển theme, cả giao diện UI, biểu đồ Recharts và **môi trường ánh sáng/nền của Canvas 3D Three.js** đều cập nhật đồng bộ bảo đảm độ tương phản đọc chữ đạt chuẩn WCAG AA (`≥ 4.5:1`). | `ORIGINAL_REQUEST.md` |
| `NFR-USE-03` | **Main Shell Thống nhất & Phân tách Form Danh mục vs Nghiệp vụ** | • **Một Main Shell duy nhất:** Sidebar điều hướng phân nhóm theo 6 nhánh BFD (ẩn/khóa mục theo RBAC), Topbar chứa Bộ chọn Kho đang làm việc (*Warehouse Context Switcher*), Chuông cảnh báo Realtime, Nút chuyển Light/Dark và Menu Tài khoản.<br>• **Phân tách rõ Form (`Rubric 2.1`):**<br>  – *Form Danh mục (Master–Detail Catalogs)* cho `MOD-02, MOD-05, MOD-11`: bố cục bảng danh sách kết hợp panel/modal chi tiết CRUD, tìm kiếm và vô hiệu hóa an toàn.<br>  – *Form Nghiệp vụ (Operational/Transactional)* cho `MOD-07, MOD-08, MOD-09, MOD-10, MOD-12`: tích hợp thanh trạng thái quy trình (*Workflow Stepper*), nút hành động theo State Guard (*Confirm, Receive, Approve, Allocate, Pick, Dispatch*), hộp thoại xác nhận cho mọi thao tác không thể đảo ngược (*Cancel, Recall, Override*) và vùng hiển thị lịch sử sự kiện. | `HuongdanXDHTTTQLv1_1`, `Rubric 2.1` |
| `NFR-USE-04` | **Validation 2 Lớp & Phản hồi Rõ ràng** | • **Lớp 1 (Frontend):** React Hook Form + Zod kiểm tra ngay khi nhập liệu, hiển thị thông báo lỗi tiếng Việt ngay dưới trường tương ứng.<br>• **Lớp 2 (Backend):** Khi Backend trả về HTTP `400`/`409`/`422` từ Pydantic v2 hoặc Domain Service, Frontend tự động ánh xạ `error.details` vào đúng trường form hoặc hiển thị Toast/Alert banner rõ ràng kèm mã lỗi.<br>• Mọi hành động bất đồng bộ có trạng thái Loading/Disabled tránh double-submit. | `BR-21`, `Rubric 2.1` |
| `NFR-USE-05` | **Bản địa hóa Tiếng Việt & Định dạng Đồng nhất** | • Toàn bộ nhãn giao diện, thông báo lỗi, chứng từ và báo cáo viết bằng tiếng Việt tự nhiên kết hợp thuật ngữ kho chuyên ngành chuẩn (*FEFO, FIFO, Bin, Rack, Zone, QR, QC*).<br>• **Định dạng cố định toàn hệ thống (`BR-23`):** Ngày `dd/MM/yyyy`, Ngày giờ `dd/MM/yyyy HH:mm` (múi giờ `Asia/Ho_Chi_Minh`), Số lượng `#,##0.###`, Tiền tệ `#,##0 ₫`. | `BR-23`, `Rubric 2.1` |

---

## 6. Yêu cầu Bảo trì, Clean Architecture & Clean-Room (`NFR-MAINT-01` .. `NFR-MAINT-05`)

| Mã NFR | Tiêu đề | Tiêu chuẩn Kỹ thuật | Tham chiếu |
| :--- | :--- | :--- | :--- |
| `NFR-MAINT-01` | **Kiến trúc Phân tầng & Tách rời Module (No Circular Deps)** | Mã nguồn Backend tuân thủ nghiêm ngặt 4 tầng (*API Routers → Application Services/Use Cases → Domain Entities/Policies/Interfaces → Infrastructure Repositories/ORM*), không phụ thuộc vòng giữa các module (`MOD-01`..`MOD-18`). Lớp Domain hoàn toàn thuần Python (không import FastAPI hay SQLAlchemy Session) để **kiểm thử được ở chế độ headless**. | `Rubric 4.3`, `4.4`, `4.5` |
| `NFR-MAINT-02` | **Cấu hình Tập trung & Zero Hard-code** | Mọi chuỗi kết nối DB, khóa bí mật JWT, cổng CORS, thông số mặc định đều được quản lý qua một lớp Pydantic `BaseSettings` duy nhất đọc từ biến môi trường (`.env`). Tuyệt đối không hard-code đường dẫn máy cá nhân, IP hay mật khẩu trong code. | `Rubric 1.4`, `2.3` |
| `NFR-MAINT-03` | **Đóng gói Clean-Room ≤ 3 Phút & Reset/Seed 1 Lệnh** | Cung cấp `docker-compose.yml`, `.env.example`, `Dockerfile` (có sẵn font UTF-8 tiếng Việt cho PDF) và script/CLI bootstrap tự động chạy `alembic upgrade head` + `seed_data` + `reset-db` để khởi chạy sạch toàn hệ thống trong ≤3 phút. | `Rubric 1.4`, `2.3`, `RSK-10` |
| `NFR-MAINT-04` | **Chuẩn hóa Chất lượng Mã nguồn (Lint & Strict Typing)** | • Backend: vượt qua `ruff check` và `mypy` không lỗi.<br>• Frontend: vượt qua `eslint` và `tsc --noEmit` với cấu hình `"strict": true`. | `Rubric 2.4` |
| `NFR-MAINT-05` | **Khả năng Mở rộng Xuất Tệp Tiếng Việt UTF-8** | Bộ xuất báo cáo Excel (`openpyxl`) và PDF (`reportlab` nhúng sẵn `NotoSans` / `DejaVuSans`) được đóng gói qua Abstraction Interface (`IReportExporter`) để dễ dàng bổ sung mẫu biểu mới mà không sửa lõi truy vấn. | `RSK-07`, `Rubric 1.2` |

---

## 7. Chiến lược Kiểm thử & Ma trận Truy vết Rubric 5.1–5.3 (`NFR-TEST-01` .. `NFR-TEST-04`)

### 7.1 Nguyên tắc & Ngưỡng Số lượng Kiểm thử Bắt buộc

Hệ thống áp dụng chiến lược kiểm thử đa tầng bảo đảm truy vết trực tiếp từ Yêu cầu (`FR`/`BR`/`UC`) → Ca kiểm thử (`TC-*`) → Mã nguồn kiểm thử tự động:

| Mã NFR | Tầng Kiểm thử | Ngưỡng Bắt buộc Tối thiểu | Phạm vi & Yêu cầu Kỹ thuật Bắt buộc |
| :--- | :--- | :---: | :--- |
| `NFR-TEST-01` | **Backend Unit Tests (Headless)** | **≥ 18 Unit Tests** | • Tuân thủ cấu trúc **AAA (Arrange – Act – Assert)**.<br>• Sử dụng **Mock / Fake Repositories** (in-memory), chạy hoàn toàn không cần kết nối PostgreSQL hay FastAPI server.<br>• Áp dụng đủ kỹ thuật **Phân hoạch tương đương (EP)**, **Phân tích giá trị biên (BVA)**, **Kiểm thử bảng chuyển trạng thái (State Guards)** và **Kiểm thử ngoại lệ (`AppException`)** cho 24 Business Rules và 4 thuật toán tối ưu (`MOD-14`). |
| `NFR-TEST-02` | **Backend Integration Tests (Real PostgreSQL)** | **≥ 8 Integration Tests** | • Chạy qua `httpx.AsyncClient` / `TestClient` kết nối tới **PostgreSQL thật đã seed đầy đủ dữ liệu mẫu (≥ 120 bản ghi liên kết, chuẩn là ~450+ bản ghi)**.<br>• Bắt buộc kiểm chứng thành công: (1) **ACID Rollback liên bảng**, (2) **Đồng thời `SELECT ... FOR UPDATE`** chống âm kho/deadlock, (3) **RBAC `403 FORBIDDEN`** trên tất cả nhóm quyền, (4) **Thu hồi lô 2 bước & đồ thị tác động**, (5) **Đối soát 100% số liệu Báo cáo khớp bảng tính tay**, (6) **Xuất Excel/PDF tiếng Việt UTF-8**. |
| `NFR-TEST-03` | **Tổng hợp Tự động hóa Backend & Frontend** | **Tổng ≥ 26 Tests Backend** + **Frontend Vitest** | • Tổng số ca kiểm thử Backend tự động (Unit + Integration) đạt tối thiểu **26+ ca vượt chuẩn Rubric 5.2**.<br>• Frontend dùng **Vitest + React Testing Library** kiểm thử Form Validation (Layer 1 Zod), RBAC Route/Button Guards, bộ định dạng `dd/MM/yyyy` & `#,##0 ₫`, và hook đồng bộ WebSocket 3D. |
| `NFR-TEST-04` | **Kiểm thử Tiêm lỗi & Hồi quy (Fault-Injection & Regression)** | **≥ 4 Kịch bản Fault-Injection** | Kiểm chứng hệ thống tự phục hồi an toàn khi: (a) ngắt kết nối WebSocket giữa chừng; (b) lỗi DB giữa chuỗi Putaway/Transfer dẫn tới rollback sạch và không phát WS event; (c) giả lập tấn công sửa `audit_logs`/`batch_events` bị DB Trigger chặn; (d) quét mã QR giả mạo bị từ chối. |

### 7.2 Ma trận Truy vết Kiểm thử (Rubric 5.1–5.3 Traceability Matrix)

Bảng dưới đây xác lập hợp đồng truy vết bắt buộc giữa các phân hệ/quy tắc và bộ ca kiểm thử sẽ được hiện thực ở Phase 9:

| Mã Ca kiểm thử (`TC-*`) | Tầng Test | Kỹ thuật Thiết kế (EP / BVA / State / Exception) | Quy tắc & UC được kiểm chứng | Kết quả Kỳ vọng (Oracle / Assertion) |
| :--- | :--- | :--- | :--- | :--- |
| **`TC-UT-01`** | Unit (AAA + FakeRepo) | BVA (`qty_available = 0`, âm, vượt ngưỡng) | `BR-01` (`MOD-06`) | Từ chối trừ/giữ khi `qty_reserved + qty_quarantined > qty_on_hand`, ném `InsufficientStockException`. |
| **`TC-UT-02`** | Unit (AAA + FakeRepo) | BVA (tải trọng `99.9%`, `100%`, `+0.1kg` vượt Bin/Level/Rack) | `BR-05` (`MOD-05, 07`) | Cho phép tới `max_weight_kg` và tự chuyển `bin.status = 'FULL'`; vượt mức 0.1kg ở cấp Rack ném `CapacityExceededException`. |
| **`TC-UT-03`** | Unit (AAA + FakeRepo) | EP (khớp/lệch `storage_type` vs `zone_type`) | `BR-06` (`MOD-02, 05, 07`) | Hàng `FROZEN` đưa vào Zone `AMBIENT` bị từ chối với `StorageIncompatibleException`. |
| **`TC-UT-04`** | Unit (AAA + FakeRepo) | EP (`allow_mixed_batches = false`) | `BR-07` (`MOD-05`) | Đưa `batch_2` vào Bin đã có `batch_1` (`qty > 0`) ném `MixedBatchNotAllowedException`; nếu `batch_1` có `qty == 0` thì cho phép. |
| **`TC-UT-05`** | Unit (AAA + FakeRepo) | State & EP (`PASS`, `FAIL`, `CONDITIONAL_PASS`) | `BR-08`, `UC-07` (`MOD-10`) | `CONDITIONAL_PASS` (80 đạt / 20 lỗi): 80 chuyển sang `RELEASED`, 20 giữ nguyên ở `qty_quarantined` tại `QUARANTINE`. |
| **`TC-UT-06`** | Unit (AAA + FakeRepo) | State & Exception (Maker-Checker Override) | `BR-08`, `BR-15` (`MOD-10`) | `inspector_id == overridden_by` với vai trò `WAREHOUSE_MANAGER` ném `MakerCheckerViolationException` (`403`). |
| **`TC-UT-07`** | Unit (AAA + FakeRepo) | BVA & Ordering (FEFO với lô hết hạn/cách ly) | `BR-09`, `BR-10` (`MOD-08, 14`) | Bỏ qua lô `EXPIRED`/`QUARANTINED`/`PENDING_QC` dù hạn sớm hơn; cấp phát chính xác theo `(expiry_date ASC, received_at ASC, bin_code ASC)`. |
| **`TC-UT-08`** | Unit (AAA + FakeRepo) | State Transition (Hủy đơn & `SHORT_PICKED`) | `BR-13`, `UC-11` (`MOD-08, 12`) | `SHORT_PICKED` (nhặt 7/10) trả ngay 3 đơn vị từ `qty_reserved` về `qty_available` và ghi sự kiện `SHORT_PICKED`. |
| **`TC-UT-09`** | Unit (AAA + FakeRepo) | BVA (`received_qty` vs `expected_qty * (1 + tol)`) | `BR-12`, `UC-06` (`MOD-07`) | Nhận vượt quá ngưỡng dung sai cấu hình ném `OverReceiptNotAllowedException`. |
| **`TC-UT-10`** | Unit (AAA + FakeRepo) | EP & State (Transfer 2 pha có hao hụt) | `BR-14`, `UC-12` (`MOD-09`) | Xuất 100, nhận 95: trừ 100 ở nguồn, cộng 95 ở đích, ghi biến động thiếu 5 và phát cảnh báo `HIGH`. |
| **`TC-UT-11`** | Unit (AAA + FakeRepo) | State Guard (Khởi tạo & Duyệt Thu hồi) | `BR-11`, `BR-15` (`MOD-04`) | Bước 1 chuyển 100% `qty_available` → `qty_quarantined`; bước 2 không cho `initiated_by == approved_by`. |
| **`TC-UT-12`** | Unit (AAA + FakeRepo) | Exception (Xóa sản phẩm/NCC/Bin đang có tồn) | `BR-24` (`MOD-02, 05, 11`) | Ném `ResourceInUseException` (`409`) khi xóa Bin còn `qty_on_hand > 0` hoặc SKU đã có Batch. |
| **`TC-UT-13`** | Unit (AAA + FakeRepo) | EP (Chống trùng lặp cảnh báo) | `BR-18` (`MOD-16`) | Phát 2 cảnh báo cùng `(type, wh, bin, prod, batch)` khi còn `OPEN`: chỉ tồn tại 1 bản ghi được cập nhật. |
| **`TC-UT-14`** | Unit (AAA + FakeRepo) | BVA (`expiry_date == today`, `today + 1`) | `BR-10` (`MOD-03`) | `expiry_date <= today` bị đánh dấu `EXPIRED` và khóa tồn; `today + 1` vẫn hợp lệ để cấp phát. |
| **`TC-UT-15`** | Unit (Headless Solver) | Invariant & Determinism (Slotting) | `MOD-14` Alg 1, `UC-17` | Kết quả lặp lại 2 lần giống nhau 100%; `score_after <= score_before`; không vi phạm `storage_type` & tải trọng. |
| **`TC-UT-16`** | Unit (Headless Solver) | Invariant & Determinism (FEFO Pick Route) | `MOD-14` Alg 2, `UC-18` | `total_distance_m <= naive_distance_m`; 100% lộ trình chỉ gồm lô `RELEASED` hợp lệ. |
| **`TC-UT-17`** | Unit (Headless Solver) | Invariant & Conservation (Space Rebalance) | `MOD-14` Alg 3, `UC-19` | Tổng tồn kho trước và sau đề xuất bằng nhau (`sum_before == sum_after`); `bins_freed_count >= 0`; `rack_load_stddev_after <= rack_load_stddev_before` *khi phát sinh lệnh cân bằng tải (Stage 2 load-balancing moves)*; không vi phạm sức chứa. |
| **`TC-UT-18`** | Unit (Headless Solver) | BVA (`demand = 0` tránh chia 0) | `MOD-14` Alg 4, `UC-20` | Điểm rủi ro nằm trong `[0, 100]`; khi `avg_daily_demand == 0`, trả `days_of_supply = None` không văng `ZeroDivisionError`. |
| **`TC-UT-19`** | Unit (AAA + FakeRepo) | Validation (`expiry_date <= mfg_date`, `qty <= 0`) | `BR-21` (`MOD-03, 07`) | Từ chối tạo Batch hoặc OrderItem với ngày/số lượng bất hợp lệ. |
| **`TC-UT-20`** | Unit (AAA + FakeRepo) | Security (Token version & `qr_token` verify) | `BR-17`, `BR-20` (`MOD-04, 17`) | Từ chối JWT có `token_version` cũ hơn DB; từ chối `qr_token` giả mạo. |
| **`TC-IT-01`** | Integration (Postgres Seed) | ACID Cross-Table Rollback | `BR-02`, `NFR-REL-01` | Gây lỗi ở bước cuối của Putaway/Transfer Complete: 100% thay đổi ở `inventory_stocks`, `warehouse_bins`, `batch_events` được rollback sạch, 0 WS event được phát. |
| **`TC-IT-02`** | Integration (Postgres Seed) | Concurrency Race Condition (`FOR UPDATE`) | `BR-02`, `RSK-01` | Dùng `asyncio.gather` xuất đồng thời 80 + 80 từ tồn 100: đúng 1 thành công, 1 trả HTTP `409`; tồn cuối cùng chính xác là 20. |
| **`TC-IT-03`** | Integration (Postgres Seed) | Deadlock Prevention (Opposite Transfers) | `BR-02`, `RSK-09` | Chạy song song điều chuyển `Bin A → Bin B` và `Bin B → Bin A`: cả hai hoàn thành không phát sinh `deadlock_detected`. |
| **`TC-IT-04`** | Integration (Postgres Seed) | End-to-End RBAC 7 Roles Enforcement | `BR-20`, `RSK-06` | Gọi các endpoint nhạy cảm (`approve`, `override`, `users`, `settings` write, `VIEWER_AUDITOR` write) với vai trò sai: trả HTTP `403 FORBIDDEN`. |
| **`TC-IT-05`** | Integration (Postgres Seed) | Full Workflow: Inbound → QC → Split Putaway → FEFO Outbound → Sales Sync | `UC-05..11`, `BR-06, 08, 09, 13` | Thực thi chuỗi nghiệp vụ khép kín trên PostgreSQL; xác nhận `batch_events` đủ chuỗi sự kiện và `sales_orders.status == 'SHIPPED'`. |
| **`TC-IT-06`** | Integration (Postgres Seed) | 2-Step Batch Recall Graph Traversal & Impact | `UC-14`, `BR-11`, `RSK-04` | Thu hồi 1 lô đã qua chuyển kho và xuất kho: tồn còn lại bị khóa ngay vào `qty_quarantined`; `batch_recall_impacts` liệt kê đủ Bin, Transfer, Outbound, Sales Order. |
| **`TC-IT-07`** | Integration (Postgres Seed) | DB Immutability Triggers (`batch_events` & `audit_logs`) | `BR-03`, `BR-04`, `NFR-SEC-04` | Thực hiện câu lệnh SQL `UPDATE`/`DELETE` trực tiếp vào `batch_events` và `audit_logs` bị PostgreSQL trigger từ chối ném lỗi. |
| **`TC-IT-08`** | Integration (Postgres Seed) | Report Reconciliation & UTF-8 Excel/PDF Export | `BR-22`, `BR-23`, `RSK-07`, `UC-22` | Đối chiếu API `/reports/inventory-summary` & `/inbound-outbound` khớp 100% bảng tính tay (`18,500`, `14,450`, `2,600`, `1,450`); kiểm chứng byte `.xlsx` & `.pdf` chứa đúng chuỗi tiếng Việt UTF-8. |
| **`TC-IT-09`** | Integration (Postgres Seed) | `MOD-14` Simulate & Safe Apply + `MOD-18` `is_sensitive` Settings | `BR-19`, `UC-17`, `UC-24` | Chạy `SLOTTING` → `apply` tạo đúng `StockTransfer(REBALANCE)`; `VIEWER_AUDITOR` đọc `GET /settings` chỉ nhận khóa `is_sensitive=false`. |
| **`TC-FE-01..05`** | Frontend (Vitest + RTL) | Zod Validation, RBAC Guard, Formatting `dd/MM/yyyy` & `#,##0 ₫`, WS Resync | `NFR-USE-03..05`, `RSK-08` | Xác nhận form chặn nhập âm/sai ngày, ẩn thao tác không có quyền, format đúng `02/12/2026`, `18,500` (`#,##0.###`) và `18,500 ₫` (`#,##0 ₫`), và invalidate query khi WS reconnect. |

---

## 8. Kết luận & Cam kết Tuân thủ

Tài liệu `NON_FUNCTIONAL_REQUIREMENTS.md` cùng với `PROJECT_OVERVIEW.md` và `BUSINESS_REQUIREMENTS.md` thiết lập đầy đủ khung kiểm soát chất lượng cho toàn bộ Phase 2 (Kiến trúc & Thiết kế) và các giai đoạn cài đặt Phase 3–9, bảo đảm hệ thống đạt chuẩn sản phẩm doanh nghiệp và vượt mọi ngưỡng đánh giá của Rubric `MI4090`.
