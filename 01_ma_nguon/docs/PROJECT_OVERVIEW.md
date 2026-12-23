# TỔNG QUAN DỰ ÁN & KHẢO SÁT HỆ THỐNG (PROJECT OVERVIEW)

**Tên dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc theo Lô tích hợp Bản sao số 3D (*Smart Warehouse Management & Batch Traceability System with 3D Digital Twin*)  
**Phiên bản tài liệu:** 1.1 (Phase 0 – Phase 1 Deliverable)  
**Ngày cập nhật:** 02/12/2026  
**Đối tượng áp dụng:** Nhóm phát triển (02 thành viên: `TV1`, `TV2`), Giảng viên hướng dẫn học phần Lập trình hướng đối tượng (`MI4090` / HTTTQL), và các bên liên quan thẩm định kiến trúc trước Phase 3.

---

## 1. Khảo sát Workspace & Phân tích Tài liệu Tham chiếu (Phase 0 Discovery)

### 1.1 Kiểm kê Hiện trạng Workspace (`/home/phanmh/Dự án/BTL LTHDT`)

Quá trình khảo sát thực địa thư mục dự án tại `/home/phanmh/Dự án/BTL LTHDT` được thực hiện vào ngày `02/12/2026` theo nguyên tắc **chỉ đọc (Read-only Discovery)**, không chỉnh sửa bất kỳ tệp tài liệu gốc nào. Kết quả kiểm kê chi tiết như sau:

| Đường dẫn tuyệt đối | Loại | Kích thước (Bytes) | Thời gian sửa đổi | Mô tả & Vai trò |
| :--- | :--- | ---: | :--- | :--- |
| `/home/phanmh/Dự án/BTL LTHDT` | Thư mục gốc | 4,096 | 02/12/2026 17:59 | Thư mục làm việc chính của dự án |
| `/home/phanmh/Dự án/BTL LTHDT/Tài liệu` | Thư mục | 4,096 | 02/12/2026 17:59 | Thư mục chứa tài liệu hướng dẫn và phiếu đánh giá BTL |
| `/home/phanmh/Dự án/BTL LTHDT/Tài liệu/Checklist_BTL_HTTTQL_v2026.pdf` | PDF (3 trang) | 217,214 | 01/12/2026 10:43 | *Phiếu đánh giá Bài tập lớn cuối kỳ – Lập trình hướng đối tượng (MI4090) – Loại đề tài: Xây dựng HTTTQL – Nhóm 02 người* |
| `/home/phanmh/Dự án/BTL LTHDT/Tài liệu/HuongdanXDHTTTQLv1_1 (1).pdf` | PDF (28 trang) | 1,553,938 | 01/12/2026 22:13 | *Hướng dẫn Xây dựng Hệ thống Thông tin Quản lý* (GV. Trần Ngọc Thăng – Viện Toán ứng dụng và Tin học, ĐH Bách Khoa Hà Nội) |

**Kết luận hiện trạng (Greenfield Finding):**
- Workspace hiện tại ở trạng thái **100% Greenfield**: chưa có mã nguồn ứng dụng (`backend/`, `frontend/`), chưa khởi tạo repository Git, chưa có `package.json`, `pyproject.toml`, `docker-compose.yml`, tệp migration CSDL hay thư mục `docs/`.
- Không có hệ thống kế thừa (legacy codebase) hay tech stack cũ nào cần bảo toàn hoặc chuyển đổi. Toàn bộ tài liệu trong `Tài liệu/` được giữ nguyên vẹn tuyệt đối làm chuẩn đối chiếu học thuật và kiểm định chất lượng (*Verification Reference*).

---

### 1.2 Phân tích Phương pháp luận & Tiêu chí Đánh giá (Rubric Mapping)

#### A. Chuẩn Phương pháp luận từ `HuongdanXDHTTTQLv1_1 (1).pdf` (28 trang, SAMI – HUST)
Tài liệu hướng dẫn quy định quy trình xây dựng Hệ thống Thông tin Quản lý gồm **5 bước chuẩn hóa**:
1. **Bước I – Khảo sát:** Thu thập yêu cầu theo mô hình **4W+1H** (*Who, What, Where, When, How*), làm rõ bài toán thực tế, chỉ ra nhược điểm của phương pháp quản lý thủ công/rời rạc và đề xuất phạm vi hệ thống mới. Đầu ra bắt buộc của khảo sát gồm 4 nhóm hiện vật làm đầu vào cho Phân tích: **Biểu mẫu** (*Forms/Vouchers*), **Báo cáo** (*Reports*), **Dữ liệu** (*Data*), và **Quy trình** (*Processes*).
2. **Bước II – Phân tích:** Chuyển hóa đầu ra khảo sát thành 3 mô hình cốt lõi:
   - *Sơ đồ phân cấp chức năng (BFD – Business Functional Diagram)* từ 3 cấp trở lên, phân tách rõ: Quản trị hệ thống, Quản lý danh mục, Nghiệp vụ vận hành, và Báo cáo thống kê.
   - *Sơ đồ luồng dữ liệu (DFD – Data Flow Diagram)* thể hiện Tác nhân ngoài (*External Entities*), Tiến trình (*Processes*), Luồng dữ liệu (*Data Flows*) và Kho dữ liệu (*Data Stores*).
   - *Sơ đồ thực thể liên kết (ERD)* gồm thực thể cụ thể/trừu tượng và các quan hệ `1–1`, `1–N`, `N–N` (trong đó các bảng liên kết `N–N` bắt buộc mang thuộc tính nghiệp vụ/lịch sử).
3. **Bước III – Thiết kế:**
   - *Thiết kế CSDL:* Chuẩn hóa sang dạng chuẩn 3NF, xác định tường minh khóa chính (`PK`), khóa ngoại (`FK`), bảng trung gian, kiểu dữ liệu và ràng buộc toàn vẹn (`CHECK`, `UNIQUE`).
   - *Thiết kế Giao diện:* Phân tách rõ **Form Danh mục (Master–Detail)** với **Form Nghiệp vụ (Operational/Transactional)** dưới một Main Shell thống nhất, có hộp thoại xác nhận và định dạng đồng bộ.
   - *Thiết kế Biểu mẫu:* Xuất/in được chứng từ nghiệp vụ và báo cáo thống kê phục vụ vận hành.
4. **Bước IV – Cài đặt – Xây dựng chương trình:** Kiến trúc phân tầng rõ ràng (*Presentation ↔ Business/Domain/DAL ↔ Database*), thống nhất quy chuẩn đặt tên, cấu trúc thư mục và Coding Convention giữa hai thành viên.
5. **Bước V – Kiểm thử:** Vận hành chu trình lặp *Develop → Test → Feedback → Release*.

#### B. Ánh xạ Tiêu chí Chấm điểm `Checklist_BTL_HTTTQL_v2026.pdf` (MI4090 Rubric)
Phiếu đánh giá chia làm hai trục: **Trục I – Hoàn thiện Sản phẩm (40% = 4.00 điểm)** và **Trục II – Độ hiểu sâu Phân tích – Thiết kế – Kiểm thử ↔ Code (60% = 6.00 điểm)**, kèm kiểm định hai chiều (`A ↔ B`) và hai cổng chất lượng (`G_Product`, `G_Epistemic`).

| Nhóm tiêu chí Rubric | Ngưỡng tối thiểu bắt buộc | Thiết kế hệ thống đáp ứng & vượt chuẩn | Tài liệu Phase 1–2 đối chiếu |
| :--- | :--- | :--- | :--- |
| **1.1 Quy mô & Liên phân hệ** | ≥6 nhánh BFD cấp 2, ≥8 UC cốt lõi, ≥9 màn hình nghiệp vụ (≤40% danh mục đơn giản), ≥3 vai trò RBAC | **18 phân hệ (`MOD-01`..`MOD-18`)** gom vào **6 nhánh BFD (`F1.1`–`F1.6`)**, **24 Use Cases (`UC-01`..`UC-24`)** liên hoàn, 18+ màn hình nghiệp vụ chuyên sâu, **7 vai trò RBAC** | `PROJECT_OVERVIEW.md`, `FUNCTIONAL_REQUIREMENTS.md`, `USE_CASES.md`, `USER_ROLES.md` |
| **1.2 Master–Detail, Lọc & Báo cáo** | ≥4 màn hình Master–Detail, lọc đa tiêu chí, ≥5 báo cáo khớp 100% dữ liệu gốc, xuất Excel/PDF sạch | 5+ quy trình Master–Detail (Inbound, Outbound, Sales Order, Stock Transfer, Warehouse 4 cấp), lọc đa tiêu chí, **6+ báo cáo thống kê** + xuất Excel (`openpyxl`) & PDF tiếng Việt UTF-8 | `BUSINESS_REQUIREMENTS.md`, `FUNCTIONAL_REQUIREMENTS.md`, `API_SPECIFICATION.md` |
| **1.3 Dữ liệu mẫu (Seed Data)** | ≥120 bản ghi liên kết trên ≥11 bảng 3NF, trải 2–3 tháng/kỳ, đủ vai trò & trạng thái biên + bảng tính tay đối chiếu | **~450+ bản ghi liên kết** trên **36 bảng** trải đều **3 tháng liên tiếp**, bao phủ đủ 7 vai trò & mọi trạng thái biên (`RELEASED`, `PENDING_QC`, `QUARANTINED`, `EXPIRED`, `RECALLED`, `DEPLETED`, `CANCELLED`) + Bảng đối soát tính tay | `BUSINESS_REQUIREMENTS.md` (Mục 3) |
| **1.4 Clean-Room & Git** | Build/chạy trên máy sạch ≤3 phút (0 hard-code), README, `.gitignore`, ≥24 commits, Branch/PR/Merge | Bootstrap 1 lệnh `docker compose up --build` + `.env.example`, 0 hard-code đường dẫn/mật khẩu, quy chuẩn Git & phân công `TV1`/`TV2` | `NON_FUNCTIONAL_REQUIREMENTS.md`, `FOLDER_STRUCTURE.md`, `SYSTEM_ARCHITECTURE.md` |
| **2.1 UI/UX & Validation 2 lớp** | 1 Main Shell thống nhất, định dạng đồng nhất (`#,##0`, `dd/MM/yyyy`), tách Form Danh mục vs Nghiệp vụ, kiểm tra Form + Domain/Service | Enterprise SaaS Shell (Light & Dark Mode), định dạng `dd/MM/yyyy HH:mm` & `#,##0`, Layer 1 (React Hook Form + Zod) + Layer 2 (Pydantic v2 + Domain Service invariants) | `NON_FUNCTIONAL_REQUIREMENTS.md`, `FUNCTIONAL_REQUIREMENTS.md` |
| **2.2 Tin cậy, Ngoại lệ, Bảo mật, ACID** | Cây `CustomException` thống nhất (0 empty catch), băm mật khẩu, 100% SQL tham số hóa, ACID Rollback liên bảng | Cây `AppException` chuẩn hóa, Argon2id/Bcrypt, SQLAlchemy 2.0 parameterized queries, giao dịch ACID Unit of Work + `SELECT ... FOR UPDATE` | `NON_FUNCTIONAL_REQUIREMENTS.md`, `SYSTEM_ARCHITECTURE.md`, `DATABASE_DESIGN.md` |
| **2.3 Hiệu năng & Cấu hình thống nhất** | JOIN/lọc/báo cáo mượt trên ≥120 bản ghi (0 giật UI, 0 N+1), 1 cấu hình ngoài + 1-click reset/seed DB | Index tối ưu, `selectinload`/`joinedload` (0 N+1), Pydantic `Settings` đọc `.env`, Alembic + CLI seed 1 lệnh, 3D `InstancedMesh` ≥50–60 FPS | `NON_FUNCTIONAL_REQUIREMENTS.md`, `DATABASE_DESIGN.md` |
| **2.4 Clean Code & Quy chuẩn** | Đặt tên/cấu trúc nhất quán, DRY, 0 dead code, PR review | Chuẩn hóa `ruff`/`mypy` (Python) & `eslint`/`tsc --strict` (TS) và quy ước đặt tên thống nhất | `FOLDER_STRUCTURE.md` |
| **3.1–3.3 Truy vết Phân tích ↔ Code** | Khảo sát 4W+1H, biểu mẫu thực tế, BFD, DFD, ERD (≥3 bảng `N–N` có thuộc tính), ≥8 Business Rules (chống Anemic Model), RBAC backend | Đầy đủ 4W+1H, 7 biểu mẫu & 6 báo cáo, BFD/DFD/ERD (6+ bảng `N–N` có thuộc tính lịch sử), **24 Business Rules (`BR-01`..`BR-24`)**, thực thi RBAC nghiêm ngặt tại FastAPI | `PROJECT_OVERVIEW.md`, `BUSINESS_REQUIREMENTS.md`, `DATA_FLOW.md`, `ERD.md`, `USER_ROLES.md` |
| **4.1–4.6 Kiến trúc, UML, SOLID, GoF** | 1 UML Class Diagram (≥20 lớp, 6 quan hệ), 3NF ≥11 bảng, ≥4 Sequence/State Diagrams + State Guard, Package ≥3 tầng (0 vòng lặp, test headless), Encapsulation & LSP, SOLID (SRP/ISP/DIP/DI), ≥3 mẫu GoF | UML Class Diagram (≥25 lớp, đủ 6 quan hệ chuẩn UML), **36 bảng** (3NF + phi chuẩn hóa có kiểm soát), 6 Sequence & 4 State Diagrams có State Guard, 4 tầng Clean Architecture, ≥2 cây kế thừa thỏa LSP, chia dọc `TV1`/`TV2` qua Protocol/ABC & Domain Events, **5 mẫu GoF** (*Strategy, State, Observer/DomainEvent, Facade, Factory Method*) | `SYSTEM_ARCHITECTURE.md`, `DATA_FLOW.md`, `DATABASE_DESIGN.md` |
| **5.1–5.3 Truy vết Kiểm thử** | Ma trận Test (EP/BVA/State/Exception), ≥18 Unit Test AAA dùng Mock/Stub, ≥8 Integration Test trên Seed ≥120 dòng, Tổng ≥26 test kiểm chứng Rollback, RBAC 403 & đối soát báo cáo | Ma trận `TC-*` gắn kết `FR`/`BR`/`UC`: **≥18 Unit Tests** (AAA + Fake/Mock Repos) + **≥8 Integration Tests** trên PostgreSQL có **≥120 bản ghi seed** (**Tổng ≥26 tests**) + Frontend Vitest & Fault-Injection | `NON_FUNCTIONAL_REQUIREMENTS.md` (Mục 7) |

> **Ghi chú điều chỉnh Stack Công nghệ (Alignment Note):** Tài liệu hướng dẫn và Rubric học thuật lấy ví dụ minh họa trên `.NET WinForms` (như tiền tố `frm001_dm_*`) do ngữ cảnh bài giảng truyền thống, trong khi yêu cầu chính thức của dự án (`ORIGINAL_REQUEST.md`) chỉ định kiến trúc Web hiện đại (**React + TypeScript + Vite + Tailwind CSS + Three.js/R3F + FastAPI + PostgreSQL + Docker**). Do đó, thiết kế giữ nguyên **100% tech stack Web hiện đại** theo yêu cầu gốc, đồng thời tuân thủ triệt để mọi nguyên lý về khảo sát, phân tích BFD/DFD/ERD, chuẩn 3NF, phân tách Form Danh mục/Nghiệp vụ, OOP/SOLID/GoF, ACID, RBAC và truy vết kiểm thử của Rubric `MI4090`.

---

## 2. Bước I – Khảo sát Hiện trạng (4W+1H) & Đề xuất Phạm vi Hệ thống

### 2.1 Khảo sát Theo Mô hình 4W+1H

| Thành phần | Nội dung khảo sát chi tiết trong bối cảnh Quản lý Kho & Truy xuất Lô hàng |
| :--- | :--- |
| **WHO** *(Ai tham gia và vận hành hệ thống?)* | Bao gồm **07 nhóm vai trò nội bộ** và **02 nhóm đối tác ngoài**:<br>• *Nội bộ:* Quản trị hệ thống tối cao (`SUPER_ADMIN`), Quản lý kho (`WAREHOUSE_MANAGER`), Kiểm soát tồn kho (`INVENTORY_CONTROLLER`), Nhân viên nhập kho (`RECEIVING_STAFF`), Nhân viên soạn hàng & xuất kho (`PICKING_DISPATCH_STAFF`), Nhân viên kiểm soát chất lượng (`QC_INSPECTOR`), và Kiểm toán viên / Người xem báo cáo (`VIEWER_AUDITOR`).<br>• *Đối tác ngoài (External Entities):* Nhà cung cấp (*Suppliers* – giao hàng và liên đới khi thu hồi lô lỗi) và Khách hàng / Đơn vị nhận hàng (*Customers* – phát sinh đơn đặt hàng và là đích truy xuất xuôi khi thu hồi lô). |
| **WHAT** *(Hệ thống quản lý những đối tượng và nghiệp vụ gì?)* | • **Quản lý Danh mục & Cấu trúc Kho:** Sản phẩm/SKU, Danh mục phân loại, Nhà cung cấp, Hệ thống đa kho phân cấp 4 tầng (*Warehouse → Zone → Rack → Level → Bin*) kèm tọa độ không gian 3D `(x, y, z, width, height, depth)` và tải trọng.<br>• **Quản lý Lô hàng & Tồn kho:** Lô hàng (*Batch/Lot*) gắn mã QR định danh, hạn sử dụng, trạng thái QC; Sổ cái tồn kho theo từng `(bin_id, batch_id)` tách bạch `qty_on_hand`, `qty_reserved`, `qty_quarantined`, `qty_available`; Kiểm kê & điều chỉnh tồn kho.<br>• **Nghiệp vụ Vận hành Kho:** Nhập kho (tiếp nhận tại `STAGING`/`QUARANTINE`, kiểm định QC, xếp hàng lên kệ *Putaway*), Đơn đặt hàng, Xuất kho theo chiến lược **FEFO/FIFO** qua từng *Pick Task*, Điều chuyển nội bộ/liên kho.<br>• **Truy xuất, Bản sao số 3D & Trí tuệ vận hành:** Truy xuất nguồn gốc hai chiều & Thu hồi lô khẩn cấp (*Batch Recall*), Bản sao số 3D trực quan hóa trạng thái từng Bin theo thời gian thực, 4 thuật toán tối ưu hóa (*Slotting, FEFO Route, Space Rebalance, Anomaly Risk*), Cảnh báo đa kênh, Báo cáo Excel/PDF và Nhật ký kiểm toán bất biến. |
| **WHERE** *(Hệ thống triển khai và sử dụng ở đâu?)* | • Triển khai tập trung tại **Hệ thống Đa kho Doanh nghiệp** (mô hình mẫu gồm 2 kho chuẩn: `WH-HCM-01` – Kho Trung Tâm TP.HCM và `WH-HN-02` – Kho Miền Bắc Hà Nội), phân chia theo các phân khu nhiệt độ/tính chất (*AMBIENT, COLD, FROZEN, HAZMAT, QUARANTINE, STAGING*).<br>• Sử dụng tại bàn điều hành của Quản lý/Kiểm soát kho (Desktop Web Dashboard & 3D Digital Twin), khu vực cửa nhập/xuất (*Inbound/Outbound Dock*), phòng QC và hành lang kệ hàng (quét QR lô hàng & cập nhật Pick Task). |
| **WHEN** *(Các nghiệp vụ diễn ra khi nào và tần suất ra sao?)* | • *Liên tục theo thời gian thực (Real-time):* Tiếp nhận xe hàng nhập, kiểm tra QC, cấp phát xuất kho FEFO, di chuyển/đảo kệ và đồng bộ trạng thái lên 3D Digital Twin qua WebSocket.<br>• *Định kỳ theo ngày/tuần/tháng:* Quét tự động lô hết hạn (`EXPIRED`), chạy tối ưu sắp xếp vị trí (*Slotting/Rebalance*) và dự báo rủi ro thiếu hàng/cận hạn (*Anomaly Risk*), kiểm kê định kỳ (*Cycle Count*) và chốt báo cáo tổng hợp tháng/quý. |
| **HOW** *(Quy trình thực hiện như thế nào?)* | • Vận hành khép kín theo mô hình **Event-Driven & Transaction-Safe**: Mọi thao tác nhập/QC/xếp kệ/xuất/điều chuyển/thu hồi đều phải qua 2 lớp kiểm tra hợp lệ, khóa dòng dữ liệu (`SELECT ... FOR UPDATE`) chống xung đột, ghi nhận giao dịch ACID vào `inventory_stocks`, chèn bản ghi bất biến vào `batch_events` & `audit_logs`, và chỉ phát sự kiện cập nhật 3D/Cảnh báo lên WebSocket **sau khi Database `COMMIT` thành công**. |

---

### 2.2 Các Điểm nghẽn của Hệ thống Thủ công / Rời rạc (Legacy Pain Points)

Qua khảo sát quy trình quản lý kho truyền thống (sử dụng Excel rời rạc, phiếu giấy hoặc phần mềm kế toán đơn lẻ), 5 nhóm vấn đề nghiêm trọng sau đây được xác định là nguyên nhân trực tiếp gây thất thoát và rủi ro vận hành:

1. **Dữ liệu rời rạc trên Excel & giấy tờ, sai lệch tồn kho thực tế:** Phiếu nhập/xuất giấy nhập liệu chậm vào file Excel cục bộ dẫn đến tình trạng *"tồn trên sổ còn nhưng trên kệ hết"*, hoặc hai nhân viên cùng giữ hàng cho hai đơn khác nhau (*overselling/race condition*).
2. **Không truy xuất được nguồn gốc và phạm vi ảnh hưởng khi có lô lỗi:** Khi phát hiện một lô hàng từ nhà cung cấp bị lỗi hoặc quá hạn, việc dò tìm thủ công lô đó đang nằm ở những kệ nào, đã chuyển kho nào, đã xuất cho những đơn hàng/khách hàng nào mất nhiều giờ hoặc nhiều ngày, không thể phong tỏa tức thời phần tồn kho còn lại.
3. **Xuất hàng sai nguyên tắc FEFO/FIFO gây hủy hàng hết hạn:** Nhân viên soạn hàng có xu hướng lấy lô ở tầm tay thuận tiện hoặc lô mới nhập bên ngoài thay vì lô cận hạn (`expiry_date` sớm nhất), làm tăng tỷ lệ hàng quá hạn phải tiêu hủy và vi phạm cam kết chất lượng với khách hàng.
4. **Thiếu kiểm soát chất lượng (QC) và phân vùng lưu trữ an toàn:** Hàng mới nhập chưa qua kiểm định QC hoặc hàng lỗi dễ bị xuất nhầm ra thị trường; hàng đông lạnh (`FROZEN`) hoặc hóa chất (`HAZMAT`) có nguy cơ bị xếp nhầm vào khu vực thường (`AMBIENT`) hoặc vượt quá tải trọng kệ (`max_load_kg`).
5. **Thiếu trực quan không gian 3D & thiếu công cụ tối ưu đường đi/vị trí:** Quản lý kho không nhìn thấy được bức tranh lấp đầy từng tầng/kệ/ô theo thời gian thực để điều phối không gian; nhân viên soạn hàng di chuyển vòng vèo không tối ưu lộ trình (*pick route*) làm tăng thời gian xử lý đơn hàng.

---

### 2.3 Đề xuất Phạm vi Hệ thống & 4 Đầu ra Khảo sát (Survey Outputs)

Hệ thống mới được thiết kế nhằm giải quyết triệt để 5 điểm nghẽn trên thông qua kiến trúc **Web Enterprise SaaS** kết hợp **3D Digital Twin** và **Tối ưu hóa Thuật toán Xác định (Deterministic Optimization)**.

- **Trong phạm vi (In-Scope):**
  - *Giai đoạn hiện tại (Phase 0 – Phase 2):* Hoàn thiện 12 tài liệu phân tích, đặc tả nghiệp vụ, phân quyền, thiết kế CSDL 36 bảng, thiết kế kiến trúc OOP/SOLID/GoF, luồng dữ liệu DFD/Sequence/State và đặc tả REST API + WebSocket trong `docs/`.
  - *Giai đoạn triển khai mục tiêu (Phase 3 – Phase 9):* Xây dựng hoàn chỉnh hệ thống Full-stack (React/TS/Three.js + FastAPI/SQLAlchemy + PostgreSQL + Docker Compose) cho toàn bộ 18 phân hệ, 7 vai trò RBAC, 24 Use Cases, 4 thuật toán tối ưu và bộ ≥26 kiểm thử tự động.
- **Ngoài phạm vi (Out-of-Scope):** Kết nối phần cứng PLC/AGV tự hành vật lý thực tế, tích hợp hóa đơn điện tử/thuế quốc gia, cổng thanh toán trực tuyến và ứng dụng mobile native iOS/Android riêng biệt (giao diện Web hỗ trợ quét QR qua webcam/máy quét USB HID).
- **Tổng hợp 4 đầu ra khảo sát theo `HuongdanXDHTTTQLv1_1`:**
  1. **Biểu mẫu (*Forms/Vouchers*):** 7 nhóm chứng từ nghiệp vụ chuẩn hóa (*Phiếu Nhập kho, Phiếu Kiểm định QC, Phiếu Xếp kệ Putaway, Đơn Đặt hàng, Phiếu Xuất kho & Pick Task, Phiếu Điều chuyển kho, Biên bản Thu hồi Lô & Nhãn QR*) — chi tiết tại `BUSINESS_REQUIREMENTS.md`.
  2. **Báo cáo (*Reports*):** 6 báo cáo quản trị khớp 100% sổ cái (*Tổng hợp Tồn kho, Cảnh báo Cận hạn & Lô hàng, Lưu chuyển Nhập–Xuất, Hiệu suất Nhà cung cấp, Thống kê Chất lượng QC, Báo cáo Truy xuất & Thu hồi Lô*) hỗ trợ xuất `.xlsx` và `.pdf` tiếng Việt chuẩn UTF-8.
  3. **Dữ liệu (*Data*):** 36 thực thể quan hệ chuẩn hóa 3NF (kèm 4 cột phi chuẩn hóa có kiểm soát hiệu năng được giải trình rõ) trên PostgreSQL.
  4. **Quy trình (*Processes*):** Khép kín 5 luồng nghiệp vụ liên phân hệ: *Inbound → QC → Putaway*; *Sales Order → FEFO Allocation → Pick → Dispatch*; *Stock Transfer 2 pha*; *Cycle Count & Adjustment*; *QR Traceability → 2-Step Recall Hold & Containment*.

---

## 3. Tổng quan Hệ thống: 18 Phân hệ & Sơ đồ Phân cấp Chức năng (BFD 6 Nhánh)

Toàn bộ chức năng của hệ thống được tổ chức thành **18 phân hệ chuẩn (`MOD-01`..`MOD-18`)**, phân bổ vào **6 nhánh cấp 2 của Sơ đồ Phân cấp Chức năng (BFD – `F1.1`..`F1.6`)** tuân thủ chuẩn `HuongdanXDHTTTQLv1_1` và `Rubric 1.1`.

### 3.1 Sơ đồ Phân cấp Chức năng (BFD – 3 Cấp)

```mermaid
flowchart TD
    ROOT["F1. Hệ thống Quản lý Kho Thông minh &<br/>Truy xuất Lô hàng tích hợp 3D Digital Twin"]

    ROOT --> F11["F1.1 Quản trị Hệ thống"]
    ROOT --> F12["F1.2 Quản lý Danh mục (Master Data)"]
    ROOT --> F13["F1.3 Tồn kho & Truy xuất Lô"]
    ROOT --> F14["F1.4 Vận hành Kho & Đơn hàng"]
    ROOT --> F15["F1.5 Digital Twin & Tối ưu Thông minh"]
    ROOT --> F16["F1.6 Báo cáo & Điều hành"]

    F11 --> M17["MOD-17: Quản lý Người dùng & Phân quyền (RBAC)"]
    F11 --> M18["MOD-18: Nhật ký Kiểm toán & Cấu hình Hệ thống"]
    M17 --> M17_1["Đăng nhập / JWT Refresh / Đổi mật khẩu"]
    M17 --> M17_2["Quản lý Tài khoản, 7 Vai trò & Quyền hạn"]
    M18 --> M18_1["Tra cứu Audit Log bất biến"]
    M18 --> M18_2["Quản lý System Settings (Sensitive/Public)"]

    F12 --> M02["MOD-02: Quản lý Sản phẩm & Danh mục"]
    F12 --> M11["MOD-11: Quản lý Nhà cung cấp"]
    F12 --> M05["MOD-05: Quản lý Kho & Cấu trúc Zone/Rack/Level/Bin"]
    M02 --> M02_1["Danh mục phân cấp & Thuộc tính lưu trữ"]
    M02 --> M02_2["Hồ sơ SKU, Ngưỡng tồn & Chiến lược FEFO/FIFO"]
    M11 --> M11_1["Hồ sơ Nhà cung cấp & Đánh giá Rating"]
    M05 --> M05_1["Cấu hình 4 tầng Kho-Zone-Rack-Level-Bin & Tọa độ 3D"]

    F13 --> M03["MOD-03: Quản lý Lô hàng (Batch & Lot)"]
    F13 --> M06["MOD-06: Quản lý Tồn kho (Inventory Ledger)"]
    F13 --> M04["MOD-04: Truy xuất Nguồn gốc & Mã QR"]
    M03 --> M03_1["Vòng đời Lô & Tự động khóa Lô hết hạn"]
    M06 --> M06_1["Sổ cái On-hand / Reserved / Quarantined / Available"]
    M06 --> M06_2["Kiểm kê & Phê duyệt Điều chỉnh Tồn kho"]
    M04 --> M04_1["Sinh/Quét QR & Truy xuất Phả hệ 2 chiều"]
    M04 --> M04_2["Khởi tạo, Phê duyệt & Đóng Thu hồi Lô (Recall)"]

    F14 --> M07["MOD-07: Quản lý Nhập kho (Inbound)"]
    F14 --> M10["MOD-10: Kiểm soát Chất lượng (QC)"]
    F14 --> M12["MOD-12: Quản lý Đơn hàng (Sales Order)"]
    F14 --> M08["MOD-08: Quản lý Xuất kho (FIFO/FEFO)"]
    F14 --> M09["MOD-09: Quản lý Điều chuyển nội bộ"]
    M07 --> M07_1["Tạo/Duyệt Phiếu nhập, Receive Staging & Split Putaway"]
    M10 --> M10_1["Kiểm định Pass/Fail/Conditional & Maker-Checker Override"]
    M12 --> M12_1["Quản lý Đơn bán hàng & Đồng bộ Trạng thái giao"]
    M08 --> M08_1["Cấp phát FEFO/FIFO, Pick Task, Short-pick & Xuất kho"]
    M09 --> M09_1["Điều chuyển nội kho / liên kho 2 pha"]

    F15 --> M13["MOD-13: Bản sao số 3D (3D Digital Twin)"]
    F15 --> M14["MOD-14: Tối ưu hóa Thông minh"]
    M13 --> M13_1["Render 3D InstancedMesh, Heat-map & Đồng bộ WebSocket"]
    M13 --> M13_2["Chỉnh sửa Bố cục 3D & Highlight Tuyến nhặt / Thu hồi"]
    M14 --> M14_1["Slotting, FEFO Pick Route, Space Rebalance, Anomaly Risk"]

    F16 --> M01["MOD-01: Tổng quan & Bảng điều khiển (Dashboard)"]
    F16 --> M15["MOD-15: Phân tích & Báo cáo (Excel/PDF)"]
    F16 --> M16["MOD-16: Cảnh báo & Thông báo"]
    M01 --> M01_1["KPI Thời gian thực & Biểu đồ Vận hành"]
    M15 --> M15_1["6 Báo cáo chuẩn & Xuất Excel/PDF UTF-8"]
    M16 --> M16_1["Trung tâm Cảnh báo Realtime & Ghi nhận xử lý"]
```

### 3.2 Bảng Tổng hợp 18 Phân hệ Chức năng (`MOD-01` .. `MOD-18`)

| Mã phân hệ | Tên Tiếng Anh (Canonical) | Tên Tiếng Việt (Canonical) | Nhánh BFD | Loại màn hình | Tóm tắt trách nhiệm nghiệp vụ chính |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `MOD-01` | Dashboard & Executive Overview | Tổng quan & Bảng điều khiển | `F1.6` | Analytics / Shell | Tổng hợp KPI tồn kho, lấp đầy kho, đơn nhập/xuất, lô cận hạn, cảnh báo khẩn và biểu đồ xu hướng theo thời gian thực. |
| `MOD-02` | Product & Category Management | Quản lý Sản phẩm & Danh mục | `F1.2` | Master Data (M-D) | Quản lý cây danh mục sản phẩm (cờ `requires_qc`, `requires_expiry`, `storage_requirement`) và hồ sơ SKU (trọng lượng, thể tích, `abc_class`, `safety_stock`, `reorder_point`, `FEFO`/`FIFO`). |
| `MOD-03` | Batch & Lot Management | Quản lý Lô hàng | `F1.3` | Core Domain | Quản lý vòng đời lô hàng (`PENDING_QC`, `RELEASED`, `QUARANTINED`, `EXPIRED`, `RECALLED`, `DEPLETED`), hạn sử dụng, mã lô NCC và sinh mã QR. |
| `MOD-04` | Batch Traceability & QR Code | Truy xuất Nguồn gốc & Mã QR | `F1.3` | Core Domain | Giải mã/quét QR kiểm chứng token, truy xuất ngược–xuôi lịch sử lô qua `batch_events` bất biến, khởi tạo & phê duyệt thu hồi lô (`batch_recalls`). |
| `MOD-05` | Warehouse & 3D Topology Management | Quản lý Kho & Cấu trúc Zone/Rack/Level/Bin | `F1.2` | Master Data (M-D) | Cấu hình cây phân cấp 4 tầng (*Warehouse → Zone → Rack → Level → Bin*), tọa độ 3D, tải trọng/thể tích tối đa, quy tắc chứa hỗn hợp lô (`allow_mixed_batches`). |
| `MOD-06` | Inventory & Stock Ledger Management | Quản lý Tồn kho | `F1.3` | Core Domain | Sổ cái tồn kho theo `(bin_id, batch_id)` với khóa bi quan ACID, theo dõi 4 đại lượng (`on_hand`, `reserved`, `quarantined`, `available`), kiểm kê & phê duyệt điều chỉnh tồn kho. |
| `MOD-07` | Inbound Management | Quản lý Nhập kho | `F1.4` | Operations (M-D) | Lập/duyệt phiếu nhập hàng, tiếp nhận vào `STAGING`/`QUARANTINE` kèm kiểm tra ngưỡng vượt số lượng, sinh lô mới và phân bổ xếp kệ đa ô (*Split Putaway*). |
| `MOD-08` | Outbound Management (FIFO/FEFO) | Quản lý Xuất kho (FIFO/FEFO) | `F1.4` | Operations (M-D) | Tạo/duyệt phiếu xuất kho, cấp phát tự động chuẩn **FEFO/FIFO**, sinh danh sách `pick_tasks` theo thứ tự tối ưu, ghi nhận `short-pick`, đóng gói và xuất kho. |
| `MOD-09` | Stock Transfer Management | Quản lý Điều chuyển nội bộ | `F1.4` | Operations (M-D) | Yêu cầu, phê duyệt và thực thi điều chuyển 2 pha (*tạm giữ ở nguồn → xác nhận thực nhận ở đích*) trong cùng kho, liên kho hoặc từ đề xuất tái cân bằng. |
| `MOD-10` | Quality Control & Inspection | Kiểm soát Chất lượng (QC) | `F1.4` | Operations | Kiểm tra chất lượng đầu vào/định kỳ theo checklist, phân định kết quả `PASS`, `FAIL`, `CONDITIONAL_PASS` (tách phần đạt/lỗi), và quy trình `Override` có maker-checker. |
| `MOD-11` | Supplier Management | Quản lý Nhà cung cấp | `F1.2` | Master Data | Quản lý thông tin pháp lý, liên hệ, đánh giá điểm chất lượng (`rating`) nhà cung cấp và chặn xóa khi còn liên kết lô/phiếu nhập. |
| `MOD-12` | Sales & Order Management | Quản lý Đơn hàng | `F1.4` | Operations (M-D) | Quản lý đơn đặt hàng từ khách hàng (*Sales Order*), kiểm tra khả dụng tồn kho, liên kết phiếu xuất kho và tự động đồng bộ trạng thái `SHIPPED` / `DELIVERED`. |
| `MOD-13` | 3D Digital Twin Visualization | Bản sao số 3D (3D Digital Twin) | `F1.5` | Visualization | Mô hình hóa kho 3D tương tác (Three.js/R3F `InstancedMesh`), hiển thị mức lấp đầy, chế độ Heat-map/QC/Recall, tuyến đường nhặt hàng, chỉnh sửa bố cục kéo-thả và đồng bộ WebSocket. |
| `MOD-14` | Intelligent Optimization | Tối ưu hóa Thông minh | `F1.5` | Intelligence | Chạy mô phỏng xác định 4 bài toán: *Slotting*, *FEFO Pick Route*, *Space Rebalance*, *Stock-out & Expiry Anomaly Risk*, cho phép xem trước trên 3D và áp dụng thành lệnh điều chuyển an toàn. |
| `MOD-15` | Analytics & Reporting (Excel/PDF) | Phân tích & Báo cáo (Excel/PDF) | `F1.6` | Reporting | Cung cấp 6 báo cáo phân tích khớp 100% sổ cái giao dịch, biểu đồ Recharts trực quan và xuất tệp `.xlsx` (`openpyxl`) / `.pdf` (`reportlab` nhúng font tiếng Việt UTF-8). |
| `MOD-16` | Notification & Alert Center | Cảnh báo & Thông báo | `F1.6` | Monitoring | Phát sinh, gom nhóm chống trùng lặp (*deduplication*) và phân phối cảnh báo theo thời gian thực (`LOW_STOCK`, `EXPIRING_SOON`, `EXPIRED`, `QC_FAIL`, `RECALL_CRITICAL`, `TRANSFER_VARIANCE`). |
| `MOD-17` | User & Role Management (RBAC) | Quản lý Người dùng & Phân quyền | `F1.1` | Security | Xác thực JWT + Refresh Token rotation (`token_version`), băm mật khẩu Argon2id/Bcrypt, quản lý tài khoản, 7 vai trò hệ thống và ma trận quyền chi tiết trên từng API. |
| `MOD-18` | Audit Log & System Settings | Nhật ký Kiểm toán & Cấu hình Hệ thống | `F1.1` | Governance | Lưu trữ nhật ký kiểm toán bất biến (`old_values`/`new_values`, `request_id`, IP) và quản lý cấu hình hệ thống phân tách giữa tham số công khai (`is_sensitive=false`) và tham số nhạy cảm (`is_sensitive=true`). |

---

## 4. Đánh giá Tính khả thi Kỹ thuật, Ma trận Phụ thuộc & Quản trị Rủi ro

### 4.1 Đánh giá Tính khả thi Công nghệ (Technology Stack Feasibility)

Kiến trúc công nghệ được ấn định theo `ORIGINAL_REQUEST.md` được đánh giá chi tiết về mức độ khả thi, lý do kiến trúc và các ràng buộc triển khai:

| Tầng hệ thống | Công nghệ chỉ định | Mức khả thi | Lý giải Kiến trúc & Ràng buộc Kỹ thuật |
| :--- | :--- | :--- | :--- |
| **Frontend Core** | React 18+, TypeScript 5+, Vite 5+, Tailwind CSS 3+ | **Cao** | Bật `strict: true` trong TypeScript giúp loại bỏ sai lệch DTO giữa FE và BE; Vite tối ưu hóa tốc độ build/HMR; Tailwind CSS kết hợp chiến lược `class` hỗ trợ chuẩn xác thiết kế Enterprise SaaS và Light/Dark Mode. |
| **Routing & State Management** | React Router v6+, TanStack Query v5+, Zustand | **Cao** | TanStack Query quản lý cache server-state và làm mới dữ liệu khi có sự kiện WebSocket; Zustand tách biệt hoàn toàn trạng thái giao diện 3D (*camera, bin đang chọn, filter overlay*) giúp cây DOM React không bị re-render dư thừa. |
| **Data Viz & 3D Digital Twin** | Recharts + Three.js (`three`, `@react-three/fiber`, `@react-three/drei`) | **Trung bình – Cao** | Recharts phù hợp cho biểu đồ KPI, ABC và tồn kho. Với cảnh 3D chứa hàng trăm đến hàng nghìn Bin, **bắt buộc dùng `THREE.InstancedMesh`** (gom về 1–3 draw calls thay vì hàng nghìn `<mesh>` rời rạc), kết hợp Frustum Culling và giải phóng GPU geometry/material khi unmount để giữ ≥50–60 FPS. |
| **QR Code (FE & BE)** | `qrcode` (Python) + `qrcode.react` / `html5-qrcode` (FE) | **Cao** | Backend tạo chuỗi payload chuẩn hóa kèm token kiểm chứng HMAC/UUID và xuất SVG/PNG cho nhãn in; Frontend hiển thị mã QR và hỗ trợ quét qua camera hoặc máy quét mã vạch giả lập bàn phím (USB HID). |
| **Backend API & Realtime** | Python 3.11+, FastAPI, Pydantic v2, Uvicorn, WebSocket | **Cao** | Hỗ trợ async I/O hiệu suất cao, tự động sinh OpenAPI 3.1 khớp `API_SPECIFICATION.md`, Pydantic v2 thực thi Layer 2 validation chặt chẽ, cùng WebSocket ConnectionManager phát tín hiệu theo từng `warehouse_id` và vai trò. |
| **ORM & Database Migrations** | SQLAlchemy 2.0+ (`asyncpg`/`psycopg` + Unit of Work), Alembic | **Cao** | Kiểm soát giao dịch ACID tường minh, hỗ trợ khóa bi quan `SELECT ... FOR UPDATE`, dùng `selectinload`/`joinedload` triệt tiêu triệt để lỗi N+1 queries, quản lý phiên bản schema nhất quán qua Alembic. |
| **Database Engine** | PostgreSQL 15+ | **Cao** | Đảm bảo toàn vẹn dữ liệu mức tối đa với `PK`, `FK`, `UNIQUE`, `CHECK`, kiểu `UUID` và `JSONB`, chỉ mục B-Tree/Partial/GIN, cùng Database Triggers cưỡng chế tính bất biến (*append-only*) trên `batch_events` và `audit_logs`. |
| **Bảo mật & Xác thực** | PyJWT, `pwdlib[argon2]` / `passlib[bcrypt]`, RBAC | **Cao** | Access Token JWT ngắn hạn (15 phút) kết hợp Refresh Token có trạng thái (`refresh_tokens`) + cơ chế thu hồi tức thời qua `users.token_version`, bảo vệ mọi route bằng `Depends(require_permissions(...))`. |
| **Xuất Báo cáo (Export)** | `openpyxl` (Excel) + `reportlab` / `weasyprint` (PDF) | **Trung bình – Cao** | Xuất Excel sử dụng `openpyxl` chế độ tối ưu bộ nhớ và định dạng cột rõ ràng; xuất PDF **bắt buộc nhúng font `Noto Sans` / `DejaVu Sans` (.ttf)** trong Docker image để hiển thị dấu tiếng Việt UTF-8 sắc nét, không bị lỗi ký tự ô vuông (`□`). |
| **Testing & Đóng gói** | `pytest`, `pytest-asyncio`, `httpx`, `vitest`, Docker Compose | **Cao** | Đóng gói 1 lệnh `docker compose up --build` (Postgres + Backend + Frontend) đạt ngưỡng Clean-Room ≤3 phút; Domain/Service thuần Python cho phép chạy Unit Test không cần khởi động CSDL (*headless testable*). |

---

### 4.2 Ma trận Phụ thuộc Liên Phân hệ (5-Tier Dependency Matrix)

Để ngăn chặn hoàn toàn phụ thuộc vòng (*Circular Dependency* – `Rubric 4.3`) và cho phép phát triển song song sạch sẽ giữa 2 thành viên, 18 phân hệ được sắp xếp thành **5 tầng topo (Tier 0 → Tier 4)**. Phụ thuộc trực tiếp chỉ được phép đi **từ tầng cao xuống tầng thấp**; giao tiếp ngược hoặc liên vùng thông qua **DIP Port Interfaces** và **Domain Events**.

```mermaid
flowchart BT
    subgraph T0["Tier 0: Foundation (Security & Governance)"]
        MOD17["MOD-17: Users & RBAC"]
        MOD18["MOD-18: Audit Log & Settings"]
    end

    subgraph T1["Tier 1: Master Data & 3D Topology"]
        MOD11["MOD-11: Suppliers"]
        MOD02["MOD-02: Products & Categories"]
        MOD05["MOD-05: Warehouse & 3D Topology"]
    end

    subgraph T2["Tier 2: Core Ledger & Traceability"]
        MOD03["MOD-03: Batch & Lot"]
        MOD06["MOD-06: Inventory Ledger"]
        MOD04["MOD-04: Traceability & QR"]
    end

    subgraph T3["Tier 3: Warehouse Operations"]
        MOD07["MOD-07: Inbound"]
        MOD10["MOD-10: Quality Control"]
        MOD12["MOD-12: Sales Orders"]
        MOD08["MOD-08: Outbound (FEFO/FIFO)"]
        MOD09["MOD-09: Stock Transfer"]
    end

    subgraph T4["Tier 4: Intelligence, Digital Twin & Executive Views"]
        MOD13["MOD-13: 3D Digital Twin"]
        MOD14["MOD-14: Intelligent Optimization"]
        MOD16["MOD-16: Notification & Alert"]
        MOD15["MOD-15: Analytics & Reporting"]
        MOD01["MOD-01: Dashboard"]
    end

    T1 --> T0
    T2 --> T1
    T3 --> T2
    T4 --> T3
    T4 --> T2
```

| Tầng (Tier) | Mã phân hệ | Tên phân hệ | Phụ thuộc trực tiếp (Đọc / Gọi xuống) | Phát Sự kiện / Cổng giao tiếp (Observer / DIP Port) |
| :--- | :--- | :--- | :--- | :--- |
| **Tier 0** | `MOD-17` | User & Role Management (RBAC) | — *(Nền tảng xác thực & phân quyền)* | Phát `MOD-18` (Audit thay đổi quyền/tài khoản) |
| **Tier 0** | `MOD-18` | Audit Log & System Settings | `MOD-17` (Ngữ cảnh người thực hiện) | — *(Đích ghi nhật ký kiểm toán)* |
| **Tier 1** | `MOD-11` | Supplier Management | `MOD-17`, `MOD-18` | Phát `MOD-18` |
| **Tier 1** | `MOD-02` | Product & Category Management | `MOD-17`, `MOD-18` | Phát `MOD-18` |
| **Tier 1** | `MOD-05` | Warehouse & 3D Topology | `MOD-17`, `MOD-18` | Phát `MOD-13` (Cập nhật bố cục 3D), `MOD-18` |
| **Tier 2** | `MOD-03` | Batch & Lot Management | `MOD-02`, `MOD-11`, `MOD-17` | Phát `MOD-04`, `MOD-16`, `MOD-18` |
| **Tier 2** | `MOD-06` | Inventory & Stock Ledger | `MOD-02`, `MOD-03`, `MOD-05`, `MOD-17` | Phát `MOD-13` (Biến động tồn 3D), `MOD-16` (Tồn thấp), `MOD-18` |
| **Tier 2** | `MOD-04` | Batch Traceability & QR Code | `MOD-02`, `MOD-03`, `MOD-05`, `MOD-06`, `MOD-11` *(đọc `MOD-07/08/09/10/12` qua `ITraceabilityQueryPort`)* | Phát `MOD-13` (Highlight thu hồi 3D), `MOD-16` (Recall khẩn), `MOD-18` |
| **Tier 3** | `MOD-07` | Inbound Management | `MOD-02`, `MOD-03`, `MOD-05`, `MOD-06`, `MOD-11`, `MOD-17` | Phát `MOD-04`, `MOD-10` (Kích hoạt QC), `MOD-13`, `MOD-18` |
| **Tier 3** | `MOD-10` | Quality Control & Inspection | `MOD-03`, `MOD-05`, `MOD-06`, `MOD-07`, `MOD-09`, `MOD-17` | Phát `MOD-04`, `MOD-13`, `MOD-16` (QC Fail), `MOD-18` |
| **Tier 3** | `MOD-12` | Sales & Order Management | `MOD-02`, `MOD-06`, `MOD-17` | Phát `MOD-08` (Yêu cầu xuất hàng), `MOD-18` |
| **Tier 3** | `MOD-08` | Outbound Management (FIFO/FEFO) | `MOD-02`, `MOD-03`, `MOD-05`, `MOD-06`, `MOD-12`, `MOD-17` *(dùng `IAllocationStrategy` Port do `MOD-14` cài đặt)* | Phát `MOD-04`, `MOD-13`, `MOD-16` (Short-pick), `MOD-18` |
| **Tier 3** | `MOD-09` | Stock Transfer Management | `MOD-03`, `MOD-05`, `MOD-06`, `MOD-17` | Phát `MOD-04`, `MOD-10` (QC tùy chọn), `MOD-13`, `MOD-18` |
| **Tier 4** | `MOD-13` | 3D Digital Twin Visualization | `MOD-05`, `MOD-06`, `MOD-03`, `MOD-16`, `MOD-14` *(chỉ đọc overlay)* | — *(Nhận WebSocket delta & State)* |
| **Tier 4** | `MOD-14` | Intelligent Optimization | `MOD-02`, `MOD-03`, `MOD-05`, `MOD-06`, `MOD-08`, `MOD-12` *(đọc snapshot; áp dụng lệnh chuyển qua `MOD-09`)* | Phát `MOD-13` (Xem trước tuyến/slotting), `MOD-18` |
| **Tier 4** | `MOD-16` | Notification & Alert Center | `MOD-03`, `MOD-05`, `MOD-06`, `MOD-17` | Phát `MOD-13` (Huy hiệu cảnh báo trên Bin 3D) |
| **Tier 4** | `MOD-15` | Analytics & Reporting (Excel/PDF) | Facade chỉ đọc trên `MOD-02..MOD-12`, `MOD-14`, `MOD-16` | Phát `MOD-18` (Log xuất báo cáo) |
| **Tier 4** | `MOD-01` | Dashboard & Executive Overview | Facade tổng hợp chỉ đọc trên `MOD-06`, `MOD-07`, `MOD-08`, `MOD-10`, `MOD-12`, `MOD-15`, `MOD-16` | — |

> **Quy tắc Chống Phụ thuộc Vòng (Anti-Circular Rule):** `MOD-04` (Truy xuất) và `MOD-14` (Tối ưu) tuyệt đối **không import trực tiếp** các lớp Service cụ thể của `MOD-07/08/09`. Thay vào đó, `MOD-04` đọc từ bảng bất biến `batch_events` qua cổng trừu tượng `ITraceabilityQueryPort`, còn `MOD-14` cung cấp chiến lược thông qua `IAllocationStrategy` / `ISlottingSolver` được tiêm phụ thuộc (*Dependency Injection*) vào `MOD-08` và `MOD-09`.

---

### 4.3 Sổ đăng ký Rủi ro Kỹ thuật & Biện pháp Giảm thiểu (`RSK-01` .. `RSK-10`)

| Mã rủi ro | Nhóm rủi ro | Mô tả chi tiết Rủi ro | Mức độ | Biện pháp Giảm thiểu Cụ thể | Tiêu chí Kiểm chứng (Verification) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `RSK-01` | Đồng thời / Toàn vẹn dữ liệu | **Race Condition & Xuất âm tồn kho:** Hai đơn xuất kho hoặc điều chuyển chạy đồng thời cùng giữ/trừ trên một cặp `(bin_id, batch_id)`, gây ra âm `qty_available` hoặc mất cập nhật (*lost update*). | **Nghiêm trọng (Critical)** | 1) Cưỡng chế ràng buộc `CHECK (qty_on_hand >= 0 AND qty_reserved >= 0 AND qty_quarantined >= 0 AND qty_reserved + qty_quarantined <= qty_on_hand)` tại PostgreSQL.<br>2) Mọi mutation tồn kho chạy trong 1 ACID transaction sử dụng khóa bi quan `SELECT ... FROM inventory_stocks ... ORDER BY bin_id ASC, batch_id ASC FOR UPDATE`. | Integration test chạy đồng thời `asyncio.gather` giữ `80 + 80` đơn vị từ tồn `100`: chính xác 1 lệnh thành công, 1 lệnh trả lỗi `409 INVENTORY_INSUFFICIENT_STOCK`. |
| `RSK-02` | Hiệu năng 3D & Đồng bộ | **Giật lag 3D Digital Twin & Lệch dữ liệu DB:** Render hơn 1.000 node `<mesh>` React rời rạc làm FPS tụt dưới 20; hoặc cập nhật lạc quan ở FE hiển thị tồn ảo khi BE rollback. | **Cao (High)** | 1) Dùng `THREE.InstancedMesh` cho toàn bộ Bin/Pallet (1–3 draw calls cho >2.000 Bin), kết hợp Frustum Culling và LOD cho nhãn.<br>2) **Đồng bộ theo Backend:** WebSocket chỉ phát `BIN_STOCK_UPDATED` *sau khi* DB `COMMIT` thành công; FE đối chiếu `sequence` + đồng bộ snapshot khi kết nối lại. | Đo FPS đạt ≥50 FPS với 1.500 Bin; kịch bản mô phỏng DB rollback không phát sự kiện WS và trạng thái 3D không đổi. |
| `RSK-03` | Logic Nghiệp vụ | **Sai lệch Cấp phát FEFO & Lọt hàng Cách ly:** Đơn nhiều ô kệ vô tình cấp phát lô `PENDING_QC`/`QUARANTINED`/`EXPIRED` hoặc chia tách đa ô bị sai số lượng. | **Nghiêm trọng (Critical)** | Tập trung hóa `FefoAllocationStrategy`: chỉ lọc `batch.status == 'RELEASED'` AND `(expiry_date IS NULL OR expiry_date > CURRENT_DATE)` AND `qty_available > 0`, sắp xếp chặt theo `(expiry_date ASC NULLS LAST, received_at ASC, bin_code ASC)`, chia đa ô nguyên tử hoặc trả về `INSUFFICIENT_ELIGIBLE_STOCK`. | Unit & Integration BVA tests với lô hết hạn/cách ly có ngày sớm nhất: thuật toán bỏ qua chính xác và chia đều sang các lô hợp lệ kế tiếp. |
| `RSK-04` | Truy xuất & Thu hồi | **Duyệt đồ thị Thu hồi Lô chậm hoặc Sót nhánh:** Một lô lỗi từ NCC đã được chia vào nhiều Bin, điều chuyển qua nhiều Zone và xuất cho nhiều đơn hàng; bỏ sót 1 nhánh sẽ gây mất an toàn thu hồi. | **Cao (High)** | 1) Mọi biến động lô đều ghi dòng bất biến `batch_events` nối `from_bin_id → to_bin_id` và `reference_type/id`.<br>2) Bước khởi tạo thu hồi chuyển ngay toàn bộ `qty_available` sang `qty_quarantined` (`RECALL_HOLD`); bước phê duyệt dùng truy vấn đồ thị CTE quét `inventory_stocks`, `stock_transfer_items`, `outbound_order_items`, `sales_orders`, lưu `batch_recall_impacts`, cập nhật `batch.status = 'RECALLED'`. | Integration test truy vết 1 lô qua *Inbound → Putaway → Transfer → Partial Outbound → Recall*: 100% tồn còn lại chuyển vào cách ly và toàn bộ đơn liên quan xuất hiện trong báo cáo tác động. |
| `RSK-05` | Khả năng kiểm thử Thuật toán | **Đầu ra Tối ưu Không xác định (Non-deterministic):** Dùng hàm ngẫu nhiên hoặc thứ tự dict/SQL không ổn định khiến kết quả tối ưu thay đổi mỗi lần chạy, không thể kiểm thử tự động. | **Trung bình (Medium)** | Toàn bộ solver trong `MOD-14` viết bằng pure Python nhận snapshot DTO bất biến, dùng tie-breaker xác định (`bin_code ASC, batch_code ASC`), không dùng `random` chưa seed hay `now()` trôi nổi, tự kiểm tra ràng buộc sức chứa/tương thích trước khi xuất đề xuất. | Headless Unit Tests khẳng định đầu ra giống hệt nhau qua nhiều lần chạy và thỏa mãn mọi bất biến sức chứa, bảo toàn số lượng, cải thiện điểm số. |
| `RSK-06` | Bảo mật / Phân quyền | **Vượt quyền RBAC (Privilege Escalation):** Giao diện ẩn nút với `RECEIVING_STAFF`, nhưng người dùng gọi trực tiếp API `POST /api/v1/outbound-orders/{id}/approve` hoặc sửa `audit_logs`. | **Nghiêm trọng (Critical)** | Thực thi phân quyền Zero-Trust tại Backend bằng `Depends(require_permissions(...))`; xác thực chữ ký JWT + `users.token_version` + trạng thái `is_active`; Trigger PostgreSQL cấm `UPDATE`/`DELETE` trên `audit_logs` và `batch_events`. | Integration RBAC tests kiểm chứng mọi vai trò không có quyền đều nhận HTTP `403 FORBIDDEN` trên các endpoint ghi/duyệt/quản trị. |
| `RSK-07` | Xuất file / Mã hóa ký tự | **Lỗi font tiếng Việt trong PDF & Tràn RAM khi xuất lớn:** Font mặc định Helvetica biến tiếng Việt thành ô vuông `■`/`?`; bảng quá lớn gây OOM. | **Trung bình (Medium)** | Đóng gói sẵn font `DejaVuSans.ttf` / `NotoSans-Regular.ttf` trong backend container và đăng ký khi khởi động; xuất Excel dùng chế độ `write_only` của `openpyxl` kèm giới hạn dòng an toàn. | Automated export test đọc byte của file `.xlsx` và `.pdf` sinh ra, xác nhận chuỗi tiếng Việt (*"Nhập kho"*, *"Truy xuất lô"*) hiển thị nguyên vẹn. |
| `RSK-08` | Realtime / Mạng | **Đứt kết nối WebSocket & Mất đồng bộ sự kiện:** Mạng chập chờn làm 3D Twin hiển thị tồn cũ hoặc bỏ lỡ cảnh báo `CRITICAL` khi thu hồi lô. | **Trung bình (Medium)** | Gắn số thứ tự đơn điệu (`sequence`) theo kho cho sự kiện WS + tự động kết nối lại (*exponential backoff*) + kích hoạt `invalidateQueries` của TanStack Query ngay tại `onopen` để đồng bộ lại snapshot mới nhất từ DB. | Test mô phỏng ngắt WS → biến động DB → kết nối lại WS xác nhận FE tự động tải lại trạng thái mới nhất. |
| `RSK-09` | Deadlock / Transaction | **Deadlock khóa chéo (Cross-Table Lock Deadlock):** Hai lệnh điều chuyển ngược chiều `Bin A → Bin B` và `Bin B → Bin A` chạy song song gây kẹt khóa vòng. | **Cao (High)** | Thực thi quy tắc sắp xếp khóa chuẩn (`BR-02`): luôn sắp xếp danh sách tuple `(bin_id, batch_id)` tăng dần trước khi thực hiện `SELECT ... FOR UPDATE`. | Stress test chạy đồng thời các lệnh điều chuyển ngược chiều hoàn tất thành công mà không phát sinh lỗi PostgreSQL `deadlock_detected`. |
| `RSK-10` | Triển khai Clean-Room | **Cài đặt Máy sạch Chậm hoặc Lỗi môi trường:** Thiếu `.env`, sai đường dẫn font hoặc lỗi thứ tự chạy migration làm trượt tiêu chí Rubric 1.4 (`≤3 phút`). | **Trung bình (Medium)** | Cung cấp `.env.example` chuẩn, `docker-compose.yml` có `healthcheck` tuần tự (`postgres` healthy → `alembic upgrade head` → `seed_data` CLI → `uvicorn`), khởi chạy chỉ với 1 lệnh `docker compose up --build`. | Clean-container smoke check xác nhận chạy migration, seed ≥120+ bản ghi và `/api/v1/health` trả `200 OK` dưới 3 phút. |
