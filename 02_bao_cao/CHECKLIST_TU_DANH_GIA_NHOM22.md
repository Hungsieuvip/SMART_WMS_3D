# CHECKLIST TỰ ĐÁNH GIÁ BÀI TẬP LỚN CUỐI KỲ — NHÓM 22 (MI4090)

> **Tệp Excel điền sẵn (giữ nguyên toàn bộ công thức & style gốc):** [`report/Checklist_BTL_HTTTQL_v2026_Nhom22_Filled.xlsx`](file:///home/phanmh/Dự%20án/BTL%20LTHDT/report/Checklist_BTL_HTTTQL_v2026_Nhom22_Filled.xlsx) *(Sheet `Nhóm 02 người`, sao chép từ mẫu gốc `Checklist_BTL_HTTTQL_v2026.xlsx` mà không ghi đè file gốc, không chỉnh sửa `report/latex/`, `backend/` hay `frontend/`).*

---

## 1. Thông tin định danh & Tự kê khai khối lượng (đã kiểm chứng AST & chạy sống)

| Hạng mục | Thông tin xác thực từ mã nguồn & báo cáo |
| :--- | :--- |
| **Học phần / Lớp / Nhóm** | Lập trình hướng đối tượng (`MI4090`) — Mã lớp `174374` — **Nhóm 22 (02 sinh viên)** |
| **Giảng viên hướng dẫn** | Trần Ngọc Thăng |
| **Đề tài** | **SmartWMS 3D** — Hệ thống Quản lý Kho Hàng Thông minh (nhánh *HTTTQL Lai Trực quan hóa Không gian 3D*) |
| **Thành viên 1 (TV1 — Nhóm trưởng)** | **Phan Mạnh Hùng** — MSSV: `202418908` — Tỷ trọng ước tính **~70%** (`23 UC`: `UC-01`, `UC-04`–`UC-20`, `UC-24`–`UC-28`; kiến trúc 4 tầng, 76 bảng/6 migrations/34 triggers, lõi ACID, 3D Digital Twin WebGL + WebSocket, 6 solvers tối ưu, GoF Strategy/Registry, Docker/CI, 105 Pytest Backend) |
| **Thành viên 2 (TV2)** | **Phan Tiến Hưng** — MSSV: `202418912` — Tỷ trọng ước tính **~30%** (`5 UC`: `UC-02`, `UC-03`, `UC-21`, `UC-22`, `UC-23`; Danh mục Sản phẩm & Nhà cung cấp, Dashboard Điều hành, 6 Báo cáo Excel/PDF UTF-8, Trung tâm Cảnh báo, hỗ trợ 52 ca Vitest Frontend) |
| **Quy mô BFD & Use Case** | **6 nhánh BFD cấp 2** (`F1.1`–`F1.6`); **28 Use Cases** (`24 Core` + `4 Flagged`: `UC-09`, `UC-19`/`20`, `UC-27`, `UC-28`; $\ge 4$ luồng liên phân hệ TV1$\leftrightarrow$TV2) |
| **Giao diện & Báo cáo** | **29 tệp `*Page.tsx`**: **24 trang nghiệp vụ** + **1 màn hình 3D Digital Twin** (`DigitalTwinPage.tsx` / `InstancedBinsMesh.tsx`), tách riêng 4 trang Auth & `AccountSecurityPage.tsx`; **$\ge 6$ Form Master-Detail** (`InboundPage`, `OutboundPage`, `TransfersPage`, `OrdersPage`, `CycleCountPage`, `ProcurementPage`); **6 báo cáo** (`BC-01`..`BC-06`) xuất XLSX/PDF + `DashboardPage.tsx` gồm **4 biểu đồ Recharts** (`AreaChart`, `PieChart`, `2 × BarChart`) |
| **Kiểm kê lớp & CSDL 3NF** | **76 bảng PostgreSQL 16** (`65 public` + `11 analytics`), **6 Alembic migrations**, **158 FK** (`99 RESTRICT` / `26 CASCADE` / `33 SET NULL`), **185 `CheckConstraint`**, **47 Unique trong ORM** (`13 UniqueConstraint` + `34 unique=True`) / **46 Unique trong migrations** (`43` ràng buộc + `3` cột `unique=True`), **34 Triggers PL/pgSQL**.<br>Kiểm kê lớp thực tế: **76 ORM** (chỉ `InventoryStock.qty_available` có `@property`; `75/76` không có method), **31 lớp hành vi/khởi tạo** (`12 AppException`, `8 GoF Strategy/Registry`, `11 Core/Infra/API` + `LogoutContext` + `BatchCreateRequest.validate_dates`), **13 frozen VO** (`@dataclass(frozen=True)` trong `optimization_solvers.py` 1.087 dòng + `inventory_intelligence_solvers.py` 695 dòng = **1.782 dòng** thuần không DB/Web), **4 Base/Mixin**, **2 lớp TypeScript FE** (`ErrorBoundary`, `ApiClientError`), **98 Pydantic DTO** |
| **Quy tắc nghiệp vụ & RBAC** | **24 quy tắc (`BR-01`..`BR-24`)**; **7 vai trò RBAC** / **86 mã quyền** (`75 Core` + `11 Flagged`) / **277 bản ghi `role_permissions`** |
| **Dữ liệu mẫu (Seed Data)** | `backend/scripts/seed_data.py` (`_resolve_seed_clock`): **5.675 dòng / 42 bảng / trải dài 94 ngày** (`1.292` dòng trên 41 bảng `public.*` + `4.383` dòng `analytics.dim_date`); đối soát kế toán chính xác: tồn vật lý `18.500 = 24.000 (nhập) − 5.380 (xuất) − 120 (điều chỉnh ròng)`, khả dụng `14.450 = 18.500 − 1.450 (giữ chỗ) − 2.600 (cách ly)`, tỷ lệ đạt QC `9/12 = 75,00%` |
| **Kiểm thử tự động** | **168/168 ca PASS (100%)**: **24/24 Pure Unit BE** (`--noconftest`, chạy độc lập 2,44s không cần DB) + **52/52 Vitest FE** (11 tệp, 6,54s) + **81/81 Integration/Concurrency/Security BE** (`wms_test_db`) + **11/11 Playwright E2E**; Ruff `0` lỗi, Mypy `0` lỗi (88 tệp), `tsc --noEmit` `0` lỗi. **Lưu ý trung thực:** `0` Mock `IRepository` chéo TV1$\leftrightarrow$TV2 ở Backend |
| **Quản lý mã nguồn (Git)** | **Cảnh báo:** Thư mục làm việc cục bộ hiện **thiếu `.git/`** — cần kéo lại lịch sử commit/branch từ kho Git gốc trước khi in báo cáo nộp |

---

## 2. Tổng hợp điểm tự đánh giá — Đối chiếu song song 3 kịch bản

> [!IMPORTANT]
> **Kiểm toán công thức Excel (tính toán lại qua LibreOffice Calc — 0 lỗi công thức):**
> Với bộ **20 mức điểm chữ đã thống nhất** (`1.1=A, 1.2=B, 1.3=A, 1.4=C, 2.1=B, 2.2=A, 2.3=A, 2.4=B, 3.1=A, 3.2=C, 3.3=B, 4.1=B, 4.2=A, 4.3=B, 4.4=B, 4.5=C, 4.6=B, 5.1=B, 5.2=A, 5.3=B`) trên thang chuẩn `A=0.500, B=0.375, C=0.250, D=0.125, F=0.000`:
> - **Trục I** gồm `4×A + 3×B + 1×C = 2.000 + 1.125 + 0.250 = 3.375 / 4.000 (84.4%)`.
> - **Trục II** gồm `3×A + 7×B + 2×C = 1.500 + 2.625 + 0.500 = 4.625 / 6.000 (77.1%)` *(cộng tay nháp trước đó bị sót 1 mục `B` = `0.375` nên nhầm thành `4.250` → `7.625`; công thức `=SUM(F18:F29)` trong Excel tính chính xác là **`4.625` → Tổng `8.000`**).*
> - Tương tự, khi áp **Mức Chặt Khóa #1** (hạ 4 mục `3.3, 4.1, 4.4, 5.1` từ `B → C`, giảm đúng `4 × 0.125 = 0.500`), công thức Excel cho kết quả chính xác là **`7.500 → 7.5 (B)`** (thay vì `7.125`).
> - Bảng dưới đây trình bày song song cả **Mức Đề xuất** (đang điền trong Excel), **Mức Chặt Khóa #1**, và **Kịch bản Rất chặt / Rủi ro vấn đáp (`7.000 → 7.0 B`)** để nhóm chủ động ước lượng biên độ điểm thực tế.

| Trục / Nhóm tiêu chí | Điểm tối đa | **Mức Đề xuất** *(đã điền Excel)* | **Mức Chặt Khóa #1** *(hạ `3.3, 4.1, 4.4, 5.1 → C`)* | **Kịch bản Rất chặt** *(thêm rủi ro `1.4→D, 4.3/4.6/5.3→C`)* |
| :--- | :---: | :---: | :---: | :---: |
| **TRỤC I — Hoàn thiện Sản phẩm (40%)** | **4.000** | **3.375 (84.4%)** | **3.375 (84.4%)** | **3.250 (81.3%)** |
| 1) Khối lượng & Hoàn thiện Chức năng (`1.1`–`1.4`) | 2.000 | 1.625 (`A,B,A,C`) | 1.625 (`A,B,A,C`) | 1.500 (`A,B,A,D`) |
| 2) Chất lượng Sản phẩm, UX & Độ tin cậy (`2.1`–`2.4`) | 2.000 | 1.750 (`B,A,A,B`) | 1.750 (`B,A,A,B`) | 1.750 (`B,A,A,B`) |
| **TRỤC II — Độ hiểu sâu PT–TK–KT $\leftrightarrow$ Code (60%)** | **6.000** | **4.625 (77.1%)** | **4.125 (68.8%)** | **3.750 (62.5%)** |
| 3) Phân tích $\leftrightarrow$ Code (`3.1`–`3.3`) | 1.500 | 1.125 (`A,C,B`) | 1.000 (`A,C,C`) | 1.000 (`A,C,C`) |
| 4) Thiết kế, UML, OOP/SOLID & Pattern (`4.1`–`4.6`) | 3.000 | 2.250 (`B,A,B,B,C,B`) | 2.000 (`C,A,B,C,C,B`) | 1.750 (`C,A,C,C,C,C`) |
| 5) Kiểm thử & Kiểm chứng $\leftrightarrow$ Code (`5.1`–`5.3`) | 1.500 | 1.250 (`B,A,B`) | 1.125 (`C,A,B`) | 1.000 (`C,A,C`) |
| **Cổng 1 — `G_Product`** | Trần 10.0 | **PASS** (10.0) | **PASS** (10.0) | **PASS** (10.0) |
| **Cổng 2 — `G_Epistemic`** *(tự động từ Trục II $\ge 3.0$)* | Trần 10.0 | **PASS** (10.0) | **PASS** (10.0) | **PASS** (10.0) |
| **Tổng điểm thô / Thực tính (`F30` = `F33`)** | **10.000** | **8.000** *(Không bị chặn)* | **7.500** *(Không bị chặn)* | **7.000** *(Không bị chặn)* |
| **ĐIỂM CHỐT LÀM TRÒN (Bước 0.5 ĐHBK — `F34`)** | **10.0** | **8.0 — Xếp loại: B+** | **7.5 — Xếp loại: B** | **7.0 — Xếp loại: B** |
| **Số mục Check (`X`)** | 20 | **19/20** *(chưa check `1.4` vì chờ bổ sung `.git/`)* | 19/20 | 19/20 |

### Dự báo Tách điểm cá nhân TV1 / TV2 (Cổng Hệ số `E35` / `E36` — Sheet 3, Phần II)

- **TV1 — Phan Mạnh Hùng (`202418908`, ~70% khối lượng):** Đóng góp chính toàn bộ kiến trúc & lõi nghiệp vụ → Hệ số dự kiến **`1.00`** → Điểm cá nhân bằng điểm nhóm (**`8.0`** mức Đề xuất / **`7.5`** mức Chặt K1). Điều kiện giữ `1.00`: bổ sung bằng chứng Git trước khi nộp và trả lời trôi chảy phần TV2 (`UC-02, 03, 21–23`, `master_service.py`, `exporters.py`).
- **TV2 — Phan Tiến Hưng (`202418912`, ~30% khối lượng):** Theo Sheet 3 Phần II, đóng góp Git ở vùng `30%–<40%` có nguy cơ bị áp Hệ số **`0.85`** (khi đó: `8.000 × 0.85 = 6.80 → làm tròn 7.0 B`; hoặc mức Chặt K1 `7.500 × 0.85 = 6.375 → 6.5 C+`). Trong file Excel tự chấm, nhóm giữ nguyên mặc định `E36 = 1.00` kèm ghi chú cảnh báo minh bạch tại `G36`. Để bảo vệ hệ số `1.00` (hoặc tối thiểu `0.85` an toàn), TV2 **bắt buộc** nắm vững mục ôn chéo ở [`DE_CUONG_ON_THI_CUOI_KY_MI4090.md`](file:///home/phanmh/Dự%20án/BTL%20LTHDT/report/DE_CUONG_ON_THI_CUOI_KY_MI4090.md) (đặc biệt: `lock_stocks_canonical`, `ReportExportStrategy`, `ConnectionManager`, `enforce_maker_checker`, `BR-01..24`).

---

## 3. Bảng tự đánh giá chi tiết 20 tiêu chí (`1.1`–`5.3`)

| Mã | Tiêu chí tóm tắt | Đề xuất | Chặt K1 | Điểm ĐX | Check | Minh chứng `[TV1]/[TV2]` & Lý do chấm trung thực |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| **1.1** | Quy mô & hoàn thiện chức năng liên phân hệ ($\ge 6$ BFD, $\ge 8$ UC, $\ge 9$ Form, $\ge 3$ RBAC) | **A** | A | 0.500 | X | `[TV1+TV2]` Ch.1–2 (Bảng 1.2, 2.2) \| 15 routers, 24 trang NV + 1 màn 3D Digital Twin (`InstancedBinsMesh.tsx`), trừ 4 trang Auth & `AccountSecurityPage` \| Đạt **6 nhánh BFD (`F1.1`–`F1.6`)**, **28 UC** (`24 Core + 4 Flag`; TV1: 23, TV2: 5 `UC-02,03,21,22,23`), **7 vai trò RBAC / 86 quyền / 277 ánh xạ**. Vượt xa định mức nhóm 2 người. |
| **1.2** | Master-Detail ($\ge 4$), lọc đa tiêu chí & $\ge 5$ Báo cáo Excel/PDF | **B** | B | 0.375 | X | `[TV1+TV2]` Ch.2, 5 \| $\ge 6$ trang Master-Detail (`InboundPage`, `OutboundPage`, `TransfersPage`, `OrdersPage`, `CycleCountPage`, `ProcurementPage`), **6 báo cáo (`BC-01`..`BC-06`)** tại `intelligence.py:533-920` xuất XLSX/PDF qua `exporters.py` + `DashboardPage.tsx` có **4 biểu đồ Recharts** (`AreaChart`, `PieChart`, `2×BarChart`). **Lý do trừ A→B:** `export_rows_to_xlsx` (L80–91) và `export_rows_to_pdf` (L111–178) thiếu **ngày xuất** và **dòng tổng cộng số liệu** (PDF chỉ ghi `Trang X • Tổng N dòng`). |
| **1.3** | Seed Data liên thông ($\ge 120$ bản ghi, $\ge 11$ bảng 3NF, $\ge 2$–3 kỳ) | **A** | A | 0.500 | X | `[TV1+TV2]` Ch.3.1.2, 6.1.3 \| `backend/scripts/seed_data.py` (`_resolve_seed_clock`, L77–94) \| 1 lệnh tạo **5.675 dòng / 42 bảng / 94 ngày**, đủ 7 vai trò & mọi trạng thái biên (`QUARANTINE`, `RECALLED`, `EXPIRED`, `SHORT_PICKED`, `CANCELLED`). Khớp 100% đối soát tính tay: `18.500 = 24.000 − 5.380 − 120`, khả dụng `14.450`, giữ chỗ `1.450`, cách ly `2.600`, QC `9/12 = 75%`. |
| **1.4** | Clean-Room ($\le 3$p), Hồ sơ & Git nhóm (40–60%/TV, $\ge 24$ commits/3 tuần) | **C** | C | 0.250 | *(Chưa X)* | `[TV1+TV2]` Ch.7, PL A, C, D \| `docker-compose.yml` (6 dịch vụ), `.env.example`, `README.md`, `.github/workflows/ci.yml` \| Đóng gói Clean-room rất tốt (khởi chạy healthy $\approx 15\text{s} \le 3\text{p}$). **Lý do hạ C & chưa tick X:** Thư mục làm việc hiện **không có `.git/`**, `ch07.tex` & `appendix_c/d.tex` còn `\placeholder{...}`, và phân bổ đóng góp TV1 `~70%` / TV2 `~30%` lệch khung chuẩn `40%–60%`. |
| **2.1** | UI/UX đồng nhất 1 Shell & Validation 2 lớp FE + BE | **B** | B | 0.375 | X | `[TV1+TV2]` Ch.5.3.2 \| `MainLayout.tsx`, `formatters.ts`, 98 Pydantic v2 schemas (`BatchCreateRequest.validate_dates` ở `batch_inventory.py:24-31`) \| Hợp nhất 1 SPA Shell duy nhất cho cả TV1 & TV2, validate 2 lớp chặt chẽ. **Lý do trừ A→B:** `_safe_excel_cell(" -42.5")` thêm dấu nháy đơn bảo thủ vì khớp regex trên `value` thay vì `stripped` (`exporters.py:74`); một vài chi tiết bố cục/biên UI ở 29 trang chưa hoàn hảo tuyệt đối. |
| **2.2** | Độ ổn định End-to-End, Ngoại lệ, Bảo mật & ACID xuyên phân hệ | **A** | A | 0.500 | X | `[TV1+TV2]` Ch.5.3 \| `domain/exceptions.py` (12 lớp `AppException`), `core/exceptions.py` (ánh xạ SQLSTATE `23505`/`23514`/`40P01`/`42501`), Argon2id (`password_hasher.py`), SQLAlchemy parameterized 100%, `lock_stocks_canonical` (`batch_inventory_service.py:222-242`) \| 0 crash, 0 `catch` rỗng, Rollback ACID bảo toàn xuyên bảng, 34 triggers + 185 CheckConstraints. |
| **2.3** | Hiệu năng liên phân hệ, Cấu hình ngoài thống nhất & Tái lập | **A** | A | 0.500 | X | `[TV1+TV2]` Ch.3.1, 7.1 \| `core/config.py` (`Settings`), `.env.example`, 6 Alembic migrations, `InstancedBinsMesh.tsx` (1 draw-call WebGL `THREE.InstancedMesh`), `SettingsTTLCache` \| 1 nguồn cấu hình ngoài duy nhất, không hard-code, truy vấn tổng hợp mượt, script `reset_db.py`/`backup_db.sh`/`verify_backup_restore.sh` tái lập 1 lệnh. |
| **2.4** | Chất lượng mã nguồn, Clean Code & Đồng nhất TV1–TV2 | **B** | B | 0.375 | X | `[TV1+TV2]` Ch.4.4, 6.1 \| `ruff check` `0` lỗi, `mypy app` `0` lỗi (88 tệp), `tsc --noEmit` `0` lỗi \| Mã sạch, nhất quán kiểu Web SPA + FastAPI. **Lý do trừ A→B:** Dự án dùng quy ước Python/TS thay vì WinForms (`frm_dm_`/`frm_nv_`), thiếu bằng chứng PR review do thiếu `.git/`, và `intelligence.py` phình to `1.522` dòng. |
| **3.1** | Khảo sát, BFD ($\ge 6$ nhánh) & $\ge 8$ UC $\leftrightarrow$ Code | **A** | A | 0.500 | X | `[TV1+TV2]` Ch.2 (Hình 2.1, Bảng 2.2) \| Ánh xạ 1–1 toàn bộ 6 nhánh `F1.1`–`F1.6` và 28 UC tới đúng router, endpoint, hàm service và trang React của TV1 (23 UC) và TV2 (5 UC). Cả hai TV có đủ căn cứ truy vết ngược từ cột bảng/báo cáo về nguồn dữ liệu và BFD. |
| **3.2** | Mô hình miền chung (ERD $\ge 3$ n–n) $\leftrightarrow$ $\ge 13$ Entity thống nhất | **C** | C | 0.250 | X | `[TV1+TV2]` Ch.3.2 (Bảng 3.2) \| `backend/app/infrastructure/db/models/` (76 lớp ORM trên 9 tệp, 1 schema dùng chung TV1–TV2; $\ge 6$ bảng liên kết n–n có thuộc tính: `InventoryStock`, `UserRole`, `RolePermission`, `UserWarehouse`, `AlertDelivery`, `SupplierProduct`). **Lý do hạ C (Khóa #1):** **75/76 lớp ORM không có phương thức hành vi** (chỉ `InventoryStock.qty_available` có `@property` tại `batch_inventory.py:285-288`), thuộc diện Anemic ORM. |
| **3.3** | Quy tắc nghiệp vụ ($\ge 8$) & RBAC ($\ge 3$ vai trò) $\leftrightarrow$ Code | **B** | **C** | 0.375 | X | `[TV1+TV2]` Ch.2.2.4 (Bảng 2.3) \| Cài đủ **24 quy tắc (`BR-01`..`BR-24`)** và **7 vai trò / 86 quyền** Zero-Trust BE (`require_permissions`, `enforce_warehouse_scope`, `enforce_maker_checker` ở `auth.py:235-308`) + 185 CheckConstraints + 34 Triggers. **Lý do trừ A→B (Chặt K1→C):** Quy tắc tập trung ở Functional Services + DB Constraints thay vì nằm trong phương thức Entity ORM. |
| **4.1** | UML tổng ($\ge 20$ lớp), 6 quan hệ & CSDL 3NF ($\ge 11$ bảng) $\leftrightarrow$ Code | **B** | **C** | 0.375 | X | `[TV1+TV2]` Ch.3.2–3.3 (Bảng 3.3, 4 cụm Class Diagram + 2 sơ đồ OOP/Pattern) \| 76 bảng 3NF, 158 FK (`99R/26C/33SN`), 185 Check, 47 Unique (model), 34 Triggers; minh họa đủ 6 quan hệ UML. **Lý do trừ A→B (Chặt K1→C):** 75/76 ORM Anemic; mục kiểm kê `ch03.tex:59-66` sót nhóm 8 lớp GoF Strategy/Registry; lệch nhỏ con số Unique (`46` vs `47`/`43`). |
| **4.2** | $\ge 4$ Sơ đồ hành vi động (Sequence/State) $\leftrightarrow$ Debugger xuyên PH | **A** | A | 0.500 | X | `[TV1+TV2]` Ch.3.4 (Hình 3.7–3.12) \| **4 sơ đồ Sequence** (`Inbound/QC`, `Putaway+3D`, `Outbound FEFO`, `Recall 2 bước`) + **2 sơ đồ State** phủ 4 vòng đời (`Batch`, `InboundOrder`, `OutboundOrder`, `StockTransfer`) khớp 1–1 chuỗi hàm, nhánh `alt`/`loop`, `InvalidStateTransitionException` & `CheckConstraint`. |
| **4.3** | Kiến trúc phân tầng, chia module TV1–TV2 & đánh đổi | **B** | B | 0.375 | X | `[TV1+TV2]` Ch.3.1, 4.4 \| 4 tầng rõ ràng (`api`/`application`/`domain`/`infrastructure`); `domain/solvers/` (1.782 dòng, `0` import SQL/Web, 24/24 headless unit test PASS); 3D Digital Twin là View sạch không lẫn SQL. **Lý do trừ A→B:** 5/15 router truy vấn SQLAlchemy trực tiếp (nổi bật `intelligence.py` 1.522 dòng, 41 truy vấn). |
| **4.4** | Đóng gói bất biến chung, Đa hình & Cross-Module LSP | **B** | **C** | 0.375 | X | `[TV1+TV2]` Ch.4.1 \| **13 frozen VO** (`@dataclass(frozen=True)`), cây 12 `AppException`, đa hình ABC `AllocationStrategy` & `ReportExportStrategy`, đa hình `logging.Formatter` (`JsonLogFormatter`/`ConsoleLogFormatter`), triggers bảo vệ ledger bất biến. **Lý do trừ A→B (Chặt K1→C):** ORM cột public mutable, chuỗi Law of Demeter `bn.level.rack.max_load_kg` (`batch_inventory_service.py:216`), LSP chéo TV1$\leftrightarrow$TV2 ở tầng Exporter/API hơn là kế thừa ORM. |
| **4.5** | SOLID cấu trúc (SRP, ISP, DIP/DI) & Hợp đồng TV1$\leftrightarrow$TV2 | **C** | C | 0.250 | X | `[TV1+TV2]` Ch.4.4.2 \| **Nhìn nhận thẳng thắn mức C:** 15 Functional Services nhận trực tiếp `AsyncSession` (**0 `IRepository`/`Protocol`**), gọi trực tiếp `date.today()`/`datetime.now(UTC)` (**0 `IClock`**), God Router `intelligence.py` 1.522 dòng gánh 6 trách nhiệm (vi phạm SRP), và tầng báo cáo TV2 đọc trực tiếp bảng DB của TV1 thay vì qua Interface `IInventoryService`. |
| **4.6** | Design Pattern GoF ($\ge 3$ mẫu, cầu nối TV1$\leftrightarrow$TV2) & Live OCP | **B** | B | 0.375 | X | `[TV1+TV2]` Ch.4.3 (Hình 4.2–4.3) \| Cài thực chất **GoF Strategy + Registry** (`AllocationStrategy` 4 lớp + `ReportExportStrategy` 4 lớp, có test OCP mở rộng `LIFO`/`CSV`), **Observer/Pub-Sub** (`ConnectionManager` + PG `LISTEN/NOTIFY` + WS Hooks nối cảnh báo TV1$\leftrightarrow$TV2), **Logging Strategy** (`JsonLogFormatter`/`ConsoleLogFormatter`), kèm Simple/Closure Factory (`create_app`, `build_api_router`, `require_permissions`). **Lý do trừ A→B:** Core Outbound (`operations_service.py:945-948`) vẫn dùng SQL `if/else`; HTTP endpoint `intelligence.py:537` khóa regex `pattern="^(json\|xlsx\|pdf)$"` cản Live OCP qua HTTP nếu chưa mở regex; chưa có GoF State. |
| **5.1** | Ma trận ca test chung & $\ge 18$ Unit Tests AAA (Mock chéo) | **B** | **C** | 0.375 | X | `[TV1+TV2]` Ch.6.1 \| **24/24 Pure Unit BE** (`--noconftest`, `0` DB) + **52/52 Vitest FE** (mock `fetch`/`vi.fn`) = **76 Unit Tests PASS** ($\gg 18$). **Lý do trừ A→B (Chặt→C):** Backend **không có Mock `IRepository` chéo TV1$\leftrightarrow$TV2** (do Services phụ thuộc trực tiếp `AsyncSession`) và thiếu `git blame` trên thư mục `tests/`. |
| **5.2** | Integration Test liên phân hệ ($\ge 8$ ca), Rollback & RBAC | **A** | A | 0.500 | X | `[TV1+TV2]` Ch.6.1 (Bảng 6.1–6.2) \| **81/81 Backend Integration/Concurrency/Security Tests** trên PostgreSQL thật (`wms_test_db`) + **11/11 Playwright E2E** PASS 100%, phủ trọn vẹn giao dịch xuyên phân hệ, tranh chấp đồng thời (`400+400` trên tồn `500`), Rollback nguyên tử, đối soát Seed `18.500`, RBAC 7 vai trò và thu hồi phiên WebSocket (`test_crit01_...`). |
| **5.3** | Live Fault-Injection, Debug xuyên phân hệ & Hỏi chéo | **B** | B | 0.375 | X | `[TV1+TV2]` Ch.6.1.3 \| 168/168 PASS, chứng minh năng lực debug thực tế qua việc bắt và sửa triệt để 4 ca lỗi Time-Drift (`93/97 → 105/105`), lỗi `populate_existing=True`, `CRIT-01` WS & `HIGH-01` export RBAC. Sẵn sàng kịch bản Live Fault-Injection & Debug. **Lý do trừ A→B:** Chưa qua vòng vấn đáp trực tiếp & phân bổ 70/30 tạo rủi ro hỏi chéo cho TV2 nếu không ôn kỹ. |

---

## 4. Lập luận bảo vệ kiến trúc trước 5 Khóa chống gian lận (Sheet 3 — Phần IV)

### Khóa #1 — Anemic ORM (75/76 lớp ORM không có method)
- **Không ngụy biện:** Thừa nhận ngay với giảng viên rằng `75/76` lớp SQLAlchemy ORM trong `backend/app/infrastructure/db/models/` chỉ ánh xạ lược đồ dữ liệu và ràng buộc bảng (chỉ `InventoryStock.qty_available` có `@property`), nên nhóm chủ động tự hạ tiêu chí `3.2 = C` và `4.5 = C`.
- **Lập luận bảo vệ 3 trụ cột (để giữ `3.3, 4.1, 4.4` ở mức `B`, tránh bị kéo xuống `WARN_SCOPE`):**
  1. **Không phải Class Bloat / thổi phồng lớp:** 76 bảng phản ánh bài toán kho thông minh thực sự (`Lean Core` 45 bảng + `Flagged Enterprise` 31 bảng gồm Procurement, Workflows, BI Star Schema) với 158 FK, 185 Check và 34 Triggers.
  2. **Hành vi & bất biến hướng đối tượng nằm đúng chỗ trong Python hiện đại:** Hệ thống có **31 lớp hành vi/khởi tạo thực chất** (`12 AppException`, `8 GoF Strategy/Registry`, `11 Core/Infra/API`), **13 frozen Value Objects bất biến** (`@dataclass(frozen=True)`) và **1.782 dòng pure Domain Solvers** hoàn toàn không phụ thuộc DB/Web (24/24 Pure Unit Test chạy không DB).
  3. **Bảo vệ bất biến ở tầng sâu nhất (Defense-in-Depth):** Với hệ thống Async đa worker (`Uvicorn × 2`), nếu chỉ kiểm tra tồn kho trên đối tượng Python trong RAM sẽ vẫn bị Race Condition; do đó bất biến `qty_reserved + qty_quarantined <= qty_on_hand` và tính append-only của sổ cái `batch_events`/`audit_logs` phải được khóa cứng đồng thời bằng `lock_stocks_canonical` (`FOR UPDATE`) + `CheckConstraint` + Trigger `SQLSTATE 42501`.

### Khóa #2 — Chống Copy-paste CRUD đơn giản
- Các bảng danh mục đơn chiếm tỷ lệ nhỏ; trọng tâm là các giao dịch đa bảng Master-Detail có máy trạng thái & khóa đồng thời (`InboundOrder` → `Batch` → `QualityInspection` → `Split Putaway` 3 cấp tải trọng → `InventoryStock` → `BatchEvent` → WebSocket 3D).
- **24 quy tắc nghiệp vụ (`BR-01`..`BR-24`)** đều có kiểm chứng định lượng (VD: `BR-05` khóa `Rack → Level → Bin`, `BR-11` thu hồi 2 bước hủy `PickTask` đang mở, `BR-15` Maker-Checker).

### Khóa #3 — Git & Đóng góp TV1 (~70%) / TV2 (~30%)
- **Thừa nhận thẳng thắn:** Workspace hiện tại bị thiếu `.git/` (có thể do sao chép thư mục không kèm ẩn `.git`) và khối lượng code lệch `~70%/30%`.
- **Hành động bắt buộc trước ngày thi/vấn đáp:**
  1. Khôi phục `.git/` từ kho gốc (GitHub/GitLab), chạy `git shortlog -sn --no-merges`, `git branch -a`, `git log --oneline -n 30` để điền sạch các `\placeholder{...}` ở `ch07.tex`, `appendix_c.tex`, `appendix_d.tex`.
  2. TV2 phải tự luyện Live OCP (viết `CsvExportStrategy` kế thừa `ReportExportStrategy` trong 2–3 phút tắt AI) và trả lời trọn vẹn câu hỏi chéo về phần TV1 (`lock_stocks_canonical`, `AllocationStrategy`, 3D Digital Twin WebSocket).

### Khóa #4 — Mutation Check & 5 Test Quality Gates
- Bộ test **không có Vanity/Tautology Test**:
  - Tắt PostgreSQL hoàn toàn vẫn chạy xanh **24/24 Pure Unit BE** (`backend/.venv/bin/python -m pytest --noconftest ...`) và **52/52 Vitest FE** (`npm --prefix frontend run test`).
  - **4 kịch bản tiêm lỗi sống (Mutation Check 30 giây) chắc chắn làm đỏ test ngay lập tức:**
    1. Đổi `expiry_date > today` thành `>=` ở `operations_service.py:941` (hoặc `optimization_solvers.py`) → làm FAIL ngay test FEFO hết hạn (`test_unit_fifo_fefo_recommendation_strict_guards` / `test_e2e_outbound_fefo_short_pick_and_overstock_rejection`).
    2. Bỏ kiểm tra `if "report:export" not in user.permissions` ở `intelligence.py:519` → làm FAIL ngay `test_high01_report_export_enforces_report_export_permission`.
    3. Bỏ `if actor.id == maker_id: raise MakerCheckerViolationException()` ở `auth.py:304-307` → làm FAIL ngay `test_two_step_batch_recall_with_maker_checker` & `test_inventory_summary_and_adjustment_maker_checker`.
    4. Bỏ tiền tố `'` ở `_safe_excel_cell` (`exporters.py:76`) → làm FAIL ngay `test_m0_exporters_formula_sanitization_utf8_pdf_and_log_filter`.

### Khóa #5 — Live Breakpoint & Chống Dead Pattern (CẢNH BÁO ĐỎ!)
- **TUYỆT ĐỐI KHÔNG đặt Breakpoint demo sống tại `AllocationStrategy.sort_key()` khi chạy Core WMS mặc định!**
  - *Lý do thật trong code:*
    1. Luồng xuất kho lõi (`operations_service.py:945-948`) sắp xếp FEFO/FIFO trực tiếp bằng câu lệnh SQLAlchemy `if oo.picking_strategy == "FEFO": stmt.order_by(...) else: ...` chứ **không gọi** `AllocationStrategy`.
    2. Endpoint duy nhất gọi `AllocationStrategy` là `POST /api/v1/optimization/recommend-allocation` (`intelligence.py:1461`), nhưng bị khóa bởi cờ `FEATURE_OPT_ADVANCED` (mặc định `False`) **và** bị cứng 2 lớp: `pattern="^(FEFO|FIFO)$"` (L1457) + `strategy="FEFO" if body.strategy == "FEFO" else "FIFO"` (L1477).
  - Nếu giảng viên yêu cầu đặt Breakpoint vào `AllocationStrategy` rồi bấm tạo phiếu xuất ở UI Core, breakpoint sẽ **không bao giờ dừng** (dễ bị quy lỗi Khóa #5 Dead Pattern!).
- **KỊCH BẢN DEMO BREAKPOINT SỐNG CHUẨN 100% (PASS Khóa #5):**
  1. Đặt Breakpoint tại `ExcelExportStrategy.export()` (`backend/app/infrastructure/exporters.py:219`) hoặc `PdfExportStrategy.export()` (`exporters.py:238`) và tại `_maybe_export()` (`backend/app/api/v1/routers/intelligence.py:517,524`).
  2. Mở giao diện **Báo cáo (`AnalyticsPage`)**, chọn bất kỳ báo cáo nào trong 6 báo cáo (`BC-01`..`BC-06`), bấm **Xuất Excel (.xlsx)** hoặc **Xuất PDF (.pdf)** → Breakpoint dừng ngay lập tức, Call Stack hiển thị rõ: `report_inventory_summary()` → `_maybe_export()` → `DEFAULT_EXPORT_REGISTRY.get(fmt)` → `asyncio.to_thread(strategy.export, ...)` → `ExcelExportStrategy.export()` / `PdfExportStrategy.export()`!
  3. (Tùy chọn chứng minh `AllocationStrategy` chạy sống): Bật `FEATURE_OPT_ADVANCED=true` và gọi `POST /api/v1/optimization/recommend-allocation` → dừng đúng tại `FefoAllocationStrategy.sort_key()` (`optimization_solvers.py:66`), đồng thời thành thực giải thích với giảng viên rằng nhóm cố ý để Core Outbound dùng `ORDER BY` trên DB để tận dụng index & `SELECT ... FOR UPDATE` nguyên tử trong một truy vấn.

---

## 5. Danh sách 6 chỗ lệch số liệu & các `\placeholder{...}` cần lưu ý trước khi in nộp

> **Lưu ý phạm vi:** Theo yêu cầu đã chốt, thư mục `report/latex/` và tệp `report/SmartWMS3D_BaoCao_Nhom22_Overleaf.zip` **chưa bị chỉnh sửa**. Nhóm cần tự rà soát nhanh 6 điểm sau (và điền dữ liệu Git) trước khi biên dịch PDF đem in nộp buổi thi:

| STT | Vị trí trong báo cáo / tài liệu | Nội dung hiện đang ghi | Số liệu đúng đã kiểm chứng từ mã nguồn | Mức độ ưu tiên |
| :-: | :--- | :--- | :--- | :---: |
| **1** | `report/latex/chapters/ch01.tex:62` & `appendix_a.tex:81` | Ghi **`97 ca Pytest`** *(trong khi `ch01.tex:81`, `ch04.tex:411`, `ch06.tex:35` đã ghi **`105 ca Pytest`**)* | **`105 ca Pytest`** (`24` Pure Unit không DB + `81` Integration/Concurrency; tổng toàn dự án `168/168` gồm `105 + 52 Vitest + 11 Playwright`). Riêng mục `ch06.tex:46` (`93/97 → 97/97`) cần ghi chú rõ là mốc lịch sử trước khi bổ sung 8 ca trong `test_oop_strategies_and_security_unit.py`. | **Cao** |
| **2** | `report/latex/chapters/ch03.tex:13` | `optimization_solvers.py -- 1.021 dòng` | **`1.087 dòng`** (tăng 66 dòng sau khi bổ sung cụm `AllocationStrategy` & `AllocationStrategyRegistry`). | Trung bình |
| **3** | `report/latex/chapters/ch04.tex:401` | Tổng hai tệp solver là **`1.716 dòng`** | **`1.782 dòng`** (`1.087 + 695 = 1.782 dòng`). | Trung bình |
| **4** | `report/latex/chapters/ch03.tex:59-66` | Danh mục kiểm kê lớp thực tế liệt kê 4 Base/Mixin, 76 ORM, 12 Ngoại lệ, 13 VO, 12 Core/API/Infra, 98 DTO, 2 FE — **chưa cộng 8 lớp GoF Strategy/Registry** | Bổ sung mục: **8 lớp GoF Strategy & Registry** (`AllocationStrategy`, `FefoAllocationStrategy`, `FifoAllocationStrategy`, `AllocationStrategyRegistry`, `ReportExportStrategy`, `ExcelExportStrategy`, `PdfExportStrategy`, `ReportExportRegistry`) cho khớp Chương 4. | **Cao** |
| **5** | `report/latex/chapters/ch07.tex:57` | Ghi "nâng cấp **`5` migration** `db-migrate` mất 19s" | **`6` bản Alembic migration** trong `backend/alembic/versions/` (khớp Bảng 3.1 ở `ch03.tex:32-49`). | Trung bình |
| **6** | `report/latex/chapters/ch01.tex:59` & `ch03.tex:24` | Ghi **`46 UniqueConstraint`** | Giải thích rõ nguồn gốc (hoặc thống nhất): trong **6 migrations** có `43` `UniqueConstraint`/`create_unique_constraint` + `3` cột `unique=True` = **`46`**; trong **ORM models** có `13` `UniqueConstraint(...)` + `34` cột `unique=True` = **`47`**. | Thấp (cần biết để trả lời khi bị hỏi) |
| **7** | **Các `\placeholder{...}` Git & Ảnh** (`ch07.tex:76-78`, `appendix_c.tex:28,34`, `appendix_d.tex:15-18`, `ch06.tex:132,141,150,159`) | Còn 9 vị trí `\placeholder{...}` cho dữ liệu Git (`URL`, `branch`, `SHA`, `tag`, `git branch -a`, `git shortlog`, `git log`). 4 vị trí ở `ch06.tex` chỉ là nhánh fallback nếu thiếu ảnh (`screen_02..05.jpg` đã có đủ trong `report/latex/images/`). | Bắt buộc điền dữ liệu Git thật từ kho gốc trước khi in nộp; kiểm tra PDF biên dịch không còn khung vàng `\placeholder{...}`. | **Bắt buộc** |
| **8** | `presentation_content/SPEAKER_NOTES.md` | Ghi số liệu phiên bản cũ: `36 bảng`, `5 triggers`, `60/60 test` (`46 pytest`), `18 phân hệ`, `21 màn hình`, `98 REST API` | **Cảnh báo:** Đã lỗi thời toàn bộ so với codebase hiện tại (`76 bảng`, `34 triggers`, `168/168 test`, `29 *Page.tsx`, `150/223` API ops). Tuyệt đối không dùng file này để học thi hoặc đọc khi bảo vệ! | **Cao** |

---

## 6. Hướng dẫn in & đính kèm Checklist vào bản báo cáo nộp buổi kiểm tra

1. Mở tệp [`report/Checklist_BTL_HTTTQL_v2026_Nhom22_Filled.xlsx`](file:///home/phanmh/Dự%20án/BTL%20LTHDT/report/Checklist_BTL_HTTTQL_v2026_Nhom22_Filled.xlsx) bằng Excel hoặc LibreOffice Calc.
2. Chọn Sheet **`Nhóm 02 người`** (đã cấu hình sẵn khổ ngang **Landscape**, **Fit to 1 page wide**; xuất PDF chuẩn 3 trang gọn gàng, không cắt chữ, đã sửa lỗi gõ `'9r'` tại ô `A30` của mẫu gốc thành `TỔNG ĐIỂM THỰC TÍNH (Chưa áp cổng kiểm định) / 10.00`).
3. Trước khi in:
   - Nếu nhóm đã khôi phục xong `.git/` và điền đủ Phụ lục C & D, cập nhật ô **`A4`** (URL Git), **`A5`** (số commits thực tế) và đánh dấu **`X`** vào ô **`G13`** (tiêu chí `1.4`) — khi đó ô `G30` sẽ tự động chuyển từ `19` thành `20 / 20`.
   - Nếu muốn in kèm phương án tự đánh giá thận trọng hơn theo **Mức Chặt Khóa #1 (`7.500 → 7.5 B`)**, chỉ cần đổi 4 ô `E20` (`3.3`), `E21` (`4.1`), `E24` (`4.4`), `E27` (`5.1`) từ `B` sang `C` — toàn bộ bảng tổng hợp và xếp loại sẽ tự động cập nhật ngay.
4. Xuất Sheet `Nhóm 02 người` sang PDF và ghép in cùng bản in báo cáo LaTeX (đặt ngay sau Bìa/Mục lục hoặc thành Phụ lục E theo quy định lớp 174374).
