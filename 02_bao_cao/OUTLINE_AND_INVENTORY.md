# ĐỀ CƯƠNG BÁO CÁO & KIỂM KÊ MÃ NGUỒN (BƯỚC 1)
## Đề tài: Hệ thống Quản lý Kho Hàng Thông minh, Truy xuất Nguồn gốc Theo Lô & Bản sao số 3D (SmartWMS 3D)

> **Trạng thái:** Đã duyệt **Bước 1** và hoàn tất **Giai đoạn A** (khắc phục triệt để 2 nguyên nhân Time-Drift, đạt **97/97 Pytest PASS** & **52/52 Vitest PASS**, cập nhật kiểm kê & chốt toàn bộ cấu hình Bước 2).  
> **Sẵn sàng sang Giai đoạn B** (sinh 11 sơ đồ PlantUML `.puml` trong `report/diagrams/` và viết báo cáo LaTeX trong `report/latex/`).  
> **Ngày kiểm chứng trực tiếp trên codebase:** 18–19/12/2026 (đã chuyển baseline `seed_data.py` sang mốc đồng hồ động `_resolve_seed_clock(reference_utc)` theo `(datetime.now(UTC), date.today())`).  
> **Cam kết trung thực:** 100% đường dẫn tệp, tên lớp, tên hàm, số dòng, quy tắc nghiệp vụ, số liệu CSDL và kết quả kiểm thử dưới đây được đọc và thực thi trực tiếp từ workspace `/home/phanmh/Dự án/BTL LTHDT`, tuyệt đối không bịa thêm thành phần không tồn tại.

---

## 1. Thông tin Hành chính đã chốt & Các mục `[CẦN BỔ SUNG]` còn lại

Người dùng đã chốt thông tin hành chính và lựa chọn xuất bản cho Bước 2; các mục chưa có dữ liệu thật trong workspace (Mã nhóm/Mã lớp, phân công chi tiết theo UC, lịch sử Git, URL repo, máy clean-room, ảnh chụp màn hình) tiếp tục giữ dạng placeholder `[CẦN BỔ SUNG: ...]`:

| STT | Hạng mục | Trạng thái / Giá trị đã chốt | Placeholder giữ lại nếu chưa điền |
| :---: | :--- | :--- | :--- |
| 1 | Trường / Khoa | **Đại học Bách khoa Hà Nội – Khoa Toán – Tin** | *(Đã chốt)* |
| 2 | Học phần | **Lập trình hướng đối tượng (MI4090)** | `[CẦN BỔ SUNG: Mã lớp / Mã nhóm]` |
| 3 | Giảng viên hướng dẫn | **Trần Ngọc Thăng** | *(Đã chốt)* |
| 4 | Nhóm & Thành viên (Nhóm 02 sinh viên) | **Thành viên 1:** Phan Mạnh Hùng (`202418908`)<br>**Thành viên 2:** Phan Tiến Hưng (`202418912`) | `[CẦN BỔ SUNG: Bảng phân công chi tiết từng UC/chương giữa 2 thành viên]` |
| 5 | Lịch sử Git (`git log`, nhánh, đóng góp) | **Không có thư mục `.git/` trong workspace hiện tại** | `[CẦN BỔ SUNG: Xuất git log --oneline --no-merges & git shortlog -sn từ kho Git gốc]` |
| 6 | Liên kết mã nguồn (Phụ lục D) | Chưa có URL repository | `[CẦN BỔ SUNG: URL kho mã nguồn GitHub/GitLab & commit hash bản nộp]` |
| 7 | Cấu hình máy test đóng gói Clean-Room | Chưa có ảnh chụp / log đo thời gian clean-room thực tế | `[CẦN BỔ SUNG: Cấu hình phần cứng/HĐH máy chấm & log chạy docker compose ≤ 3 phút]` |
| 8 | Ảnh chụp màn hình giao diện & 3D Twin | Chưa có tệp ảnh trong repo | `[CẦN BỔ SUNG: Ảnh chụp màn hình Login, Nhập/Xuất kho, 3D Digital Twin, Báo cáo Excel/PDF]` |
| 9 | **Định dạng xuất báo cáo Bước 2** | **Đã chốt: LaTeX** (`report/latex/main.tex` + `report/latex/chapters/`) | *(Lưu ý: máy chưa cài `pdflatex/xelatex`, biên dịch trên Overleaf hoặc TeXLive/MiKTeX)* |
| 10 | **Định dạng sơ đồ Bước 2** | **Đã chốt: PlantUML (`.puml`)** trong `report/diagrams/` | *(Lưu ý: máy chưa cài `plantuml`, xuất mã `.puml` chuẩn để render)* |
| 11 | **Phạm vi nội dung Bước 2** | **Đã chốt: Trọng tâm Lean Core WMS** (đẩy 4 phân hệ Flagged vào Mục 4.2 Điểm mở rộng) | *(Đã chốt)* |

---

## 2. Đối chiếu Tài liệu Chuẩn (`MI4090_Nhom10` & `Checklist_BTL_HTTTQL_v2026`)

### 2.1. Cấu trúc tham chiếu từ báo cáo mẫu `MI4090_Nhom10_BaoCaoCuoiKy_QuanLyNCKH (1).pdf` (59 trang)
- **Phần mở đầu (đánh số trang La Mã `i`, `ii`, `iii`):** Trang bìa → Mục lục (`i`) → Danh mục hình & Danh mục bảng (`ii`) → Lời mở đầu (`iii`).
- **8 Chương nội dung chính (đánh số trang Ả Rập `1`..`43`):**
  1. Chương 1: Giới thiệu bài tập lớn (`1.1` Bối cảnh và mục tiêu; `1.2` Phạm vi, công nghệ và phân công).
  2. Chương 2: Phân tích yêu cầu (`2.1` Tác nhân và quyền thao tác; `2.2` Ca sử dụng và quy tắc nghiệp vụ).
  3. Chương 3: Thiết kế hướng đối tượng (`3.1` Kiến trúc và lưu trữ dữ liệu; `3.2` Thực thể, thuộc tính và sơ đồ lớp; `3.3` Quan hệ giữa các lớp; `3.4` Sơ đồ tuần tự).
  4. Chương 4: Nguyên lý OOP và mẫu thiết kế (`4.1` Bốn đặc trưng OOP; `4.2` Thiết kế cơ sở và điểm mở rộng; `4.3` Các mẫu thiết kế thực tế + sơ đồ lớp từng mẫu; `4.4` Đánh giá thiết kế).
  5. Chương 5: Cài đặt các chức năng chính (`5.1` Luồng tích hợp cốt lõi; `5.2` Luồng xử lý tiêu biểu kèm trích đoạn code; `5.3` Xử lý ngoại lệ, validate và cấu hình/rollback).
  6. Chương 6: Kiểm thử và đánh giá (`6.1` Phương pháp và kết quả kiểm thử; `6.2` Kịch bản trình diễn end-to-end).
  7. Chương 7: Đóng gói và phối hợp nhóm (`7.1` Đóng gói và kiểm tra ứng dụng; `7.2` Quản lý mã nguồn và phối hợp nhóm).
  8. Chương 8: Kết luận và hướng phát triển (`8.1` Kết quả đạt được; `8.2` Giới hạn và hướng phát triển).
- **Phần cuối (`44`..`59`):** Tài liệu tham khảo → Phụ lục A (Hướng dẫn chạy) → Phụ lục B (Mã nguồn tiêu biểu) → Phụ lục C (Lịch sử commit) → Phụ lục D (Liên kết mã nguồn).

### 2.2. Đối chiếu `Checklist_BTL_HTTTQL_v2026.xlsx` (MI4090 — Nhánh 3: Spatial & Interactive MIS)
Dự án khớp trực tiếp **Phân nhánh 3: HTTTQL Lai Trực quan hóa Không gian 3D (Spatial & Interactive MIS)** (*"Quản lý kho hàng thông minh mô phỏng 3D"*). Phiếu đánh giá chia làm **2 trục** (`Trục I: Sản phẩm 4.00đ / 40%` và `Trục II: Độ hiểu sâu A↔B 6.00đ / 60%`) cùng **5 Khóa chặn chống đối phó**:

| Khóa / Tiêu chí Rubric | Yêu cầu của Checklist | Thực trạng kiểm chứng trên codebase SmartWMS 3D |
| :--- | :--- | :--- |
| **1.1 – 1.3** Quy mô, Master-Detail, Báo cáo, Seed | ≥4 nhánh BFD cấp 2, ≥5 UC cốt lõi, ≥2 Form M-D, ≥3 báo cáo Excel/PDF, Seed ≥60/120 dòng đa trạng thái | **Vượt chuẩn:** 6 nhánh BFD (`F1.1`–`F1.6`), 24–28 UC, nhiều màn hình Master-Detail (Inbound, Outbound, Transfer, Cycle Count, Procurement), 6 báo cáo Excel/PDF UTF-8 + 3D Digital Twin, Seed sạch **5.675 dòng** trên 42 bảng (1.292 dòng `public.*` + 4.383 `analytics.dim_date`). |
| **1.4 & Khóa 3** Clean-Room & Git thực chất | Build/run ≤3 phút, 0 đường dẫn cứng, Git ≥12 commits / ≥3 tuần | **Docker/Makefile/CI đầy đủ**, nhưng **thiếu `.git/` trong workspace hiện tại** → cần bổ sung từ kho Git thật trước khi nộp. |
| **2.1** Validation 2 lớp | FE + BE validation | **Có lỗ hổng tài liệu vs code:** `docs/` ghi dùng React Hook Form + Zod, nhưng `frontend/package.json` **không cài** `react-hook-form` hay `zod` (FE tự validate bằng state/HTML5; BE validate chặt bằng Pydantic v2 + DB CheckConstraints). |
| **Khóa 1 & 4.4–4.5** Chống Anemic Model, OOP, SOLID (SRP/ISP/DIP) | Bảo vệ bất biến trong lớp, không God Service/Router, DIP qua Constructor Injection | **Cần phân tích thẳng thắn ở Chương 4.4:** Backend dùng **Functional Services** (15 module hàm, 0 Service class, 0 Repository Interface `ABC`/`Protocol`); 5/15 router truy vấn SQLAlchemy trực tiếp (`intelligence.py` dài 1.533 dòng); phần lớn bất biến dữ liệu được ép tại PostgreSQL (`CheckConstraint` + 34 Triggers) và hàm Service thay vì đóng gói trong Domain Entity class. |
| **Khóa 5 & 4.6** GoF Design Patterns & Live OCP | ≥2 mẫu GoF (≥2 nhóm, loại trừ Singleton/MVC/Repository tầm thường), mở rộng OCP không sửa lớp cũ | **Cần phân tích thẳng thắn ở Chương 4.3–4.4:** Codebase có kế thừa & đa hình thật ở `AppException` (12 lớp), `logging.Formatter` (`JsonLogFormatter`/`ConsoleLogFormatter`), Mixins ORM (`Base`, `UUIDPrimaryKeyMixin`, `CreatedAtMixin`, `TimestampMixin`), Pub/Sub (`ConnectionManager` + PG `LISTEN/NOTIFY`), nhưng **chưa có mẫu GoF State/Strategy dạng cây kế thừa đa hình thuần túy cho luồng nghiệp vụ kho** (các luồng `outbound`/`transfer`/`optimization` đang dùng chuỗi trạng thái + nhánh `if/elif`). |
| **Khóa 4 & 5.1–5.3** Unit Test (không DB) & Integration Test | Nhóm 02 người: ≥18 Unit Test (không DB) + ≥8 Integration Test (Rollback, Báo cáo, RBAC), 100% PASS | **Đã đạt 100% PASS sau khi khắc phục Time-Drift:** Backend **97/97 Pytest ĐẠT** (**16/16 Unit Test không DB** + **81/81 Integration/Concurrency**), Frontend **52/52 Vitest ĐẠT** (tổng **68 Unit/UI tests không DB**), `ruff`/`mypy`/`tsc` 0 lỗi. *(Lưu ý: tính riêng Backend có 16 Unit Tests không DB, cần giải trình rõ khi đối chiếu định mức ≥18 của Nhóm 02 sinh viên).* |

---

## 3. Tổng quan Kiến trúc, Công nghệ, Feature Flags & Quy mô Codebase

### 3.1. Ngăn xếp công nghệ thực tế (đối chiếu `backend/pyproject.toml`, `frontend/package.json`, `docker-compose.yml`)
- **Backend:** Python 3.12 (`requires-python >= 3.11`), FastAPI `>=0.115.0`, Uvicorn `>=0.32.0`, SQLAlchemy 2.0 Async `>=2.0.36`, AsyncPG `>=0.30.0`, Psycopg 3 `>=3.2.0`, Alembic `>=1.14.0`, Pydantic v2 `>=2.10.0`, `pydantic-settings >=2.6.0`, `argon2-cffi >=23.1.0`, `PyJWT >=2.10.0`, `qrcode[pil] >=8.0`, `openpyxl >=3.1.5`, `reportlab >=4.2.5`. Dev tools: `pytest >=8.3.0`, `pytest-asyncio >=0.24.0`, `httpx >=0.28.0`, `ruff >=0.8.0`, `mypy >=1.13.0`.
- **Database:** PostgreSQL 16 (`postgres:16-alpine` trong Docker; 65 bảng `public` + 11 bảng `analytics`, 158 khóa ngoại, 185 `CheckConstraint`, 46 `UniqueConstraint`, 34 PL/pgSQL Triggers, Advisory Locks, `LISTEN/NOTIFY`).
- **Frontend:** React `^18.3.1`, TypeScript `^5.7.2` (strict), Vite `^6.0.3`, Tailwind CSS `^3.4.16`, React Router DOM `^6.28.0`, TanStack Query `^5.62.0`, Recharts `^2.15.0`, Lucide React `^0.468.0`, Three.js `^0.170.0`, `@react-three/fiber ^8.18.0`, `@react-three/drei ^9.122.0`. Dev/Test: Vitest `^2.1.8`, React Testing Library `^16.1.0`, jsdom `^25.0.1`, Playwright `^1.65.2`. *(Lưu ý: **KHÔNG cài** `react-hook-form`, **KHÔNG cài** `zod`, **KHÔNG dùng** Redis/Celery).*
- **Hạ tầng triển khai:** Multi-stage Docker (`backend/Dockerfile`, `frontend/Dockerfile`), Nginx reverse proxy (`frontend/nginx.conf`), 6 dịch vụ trong `docker-compose.yml` (`postgres`, `db-init`, `db-migrate`, `backend`, `wms_worker`, `frontend`), CI GitHub Actions (`.github/workflows/ci.yml`: 3 jobs `backend`, `frontend`, `e2e`), bộ script sao lưu/phục hồi (`scripts/backup_db.sh`, `scripts/restore_db.sh`, `scripts/verify_backup_restore.sh`).

### 3.2. Cấu trúc phân tầng Backend & Kiểm toán truy vấn trực tiếp ở Router
- **Tầng API (`backend/app/api/`):**
  - `backend/app/main.py` (133 dòng): Application Factory `create_app()`, `lifespan()`, middleware observability & security headers, `/metrics` (Prometheus text format).
  - `backend/app/api/dependencies/auth.py` (314 dòng) & `pagination.py` (56 dòng).
  - `backend/app/api/ws.py` (230 dòng): 3 kênh WebSocket (`/ws/warehouse/{warehouse_id}`, `/ws/alerts`, `/ws/optimization/{run_id}`).
  - `backend/app/api/v1/router.py` (100 dòng): Bộ lắp ráp `build_api_router(settings)` có gating theo Feature Flags.
  - **15 Routers** trong `backend/app/api/v1/routers/` (16 file nếu tính `__init__.py`):
    - **10 router ủy quyền hoàn toàn qua Service (0 truy vấn SQLAlchemy trực tiếp):** `auth.py` (450 dòng), `bi_intelligence.py` (482), `cycle_counts.py` (201), `dev_emails.py` (35), `procurement.py` (464), `products.py` (198), `suppliers.py` (99), `users_roles.py` (244), `warehouses.py` (358), `workflows.py` (455).
    - **5 router có truy vấn SQLAlchemy trực tiếp (`select/func/text`):**
      1. `intelligence.py` (1.533 dòng — **41 lượt** `select/func/text`: xử lý trực tiếp Dashboard, 6 báo cáo `BC-01`..`BC-06`, Alerts, Audit Logs, Settings).
      2. `operations.py` (969 dòng — **14 lượt**: truy vấn danh sách/chi tiết phiếu nhập, xuất, sales order, transfer, QC).
      3. `batch_inventory.py` (559 dòng — **12 lượt**: chi tiết batch, recall, adjustment, xuất nhãn).
      4. `health.py` (90 dòng — **4 lượt**: kiểm tra kết nối DB `SELECT 1` và readiness).
      5. `scan.py` (229 dòng — **2 lượt**: tra cứu nhanh thực thể khi quét).
- **Tầng Ứng dụng (`backend/app/application/services/`):** **15 module dịch vụ dạng hàm** (16 file nếu tính `__init__.py` 1 dòng), tổng cộng **16.718 dòng** mã nguồn Python (chi tiết tại Mục 7).
- **Tầng Miền (`backend/app/domain/`):**
  - `backend/app/domain/exceptions.py` (83 dòng): 12 lớp ngoại lệ miền.
  - `backend/app/domain/solvers/optimization_solvers.py` (1.021 dòng): 7 dataclass bất biến + 12 hàm thuật toán tối ưu thuần (11 public + 1 private `_point_inside_any`, không phụ thuộc DB/HTTP).
  - `backend/app/domain/solvers/inventory_intelligence_solvers.py` (695 dòng): 6 dataclass bất biến + 13 hàm phân tích ABC-XYZ, Aging/Dead Stock, Dự báo EWMA/Holt/Croston-SBA, Safety Stock/ROP thuần (7 public + 6 private).
- **Tầng Hạ tầng (`backend/app/infrastructure/`):** DB (`base.py`, `session.py`, 9 tệp `models/*.py` chứa 76 ORM classes), `exporters.py` (320 dòng — Excel OWASP formula sanitization + PDF UTF-8 DejaVuSans + QR labels), `email/email_service.py` (172 dòng — SMTP + `DevEmailSink`), `security/` (`jwt_provider.py`, `password_hasher.py`, `password_policy.py`, `qr_tokens.py`), `websocket/connection_manager.py` (274 dòng — multi-worker PG `LISTEN/NOTIFY`), `cache/settings_cache.py` (50 dòng — `SettingsTTLCache`).
- **Tầng Lõi (`backend/app/core/`):** `config.py`, `feature_flags.py`, `exceptions.py`, `logging.py`, `metrics.py`, `rate_limit.py`.
- **Background Worker (`backend/app/worker.py`, 269 dòng):** Tiến trình nền độc lập (không cần Redis/Celery), chạy chu kỳ `WORKER_INTERVAL_SECONDS` (mặc định 900s) gồm Auto-Expiry (`BR-10`), ELT Analytics, Data Quality, SLA & Scheduled Reports.

### 3.3. Kiến trúc 7 Feature Flags: Lean Core WMS vs Full Enterprise
Định nghĩa đồng bộ tại `backend/app/core/feature_flags.py` và `frontend/src/config/featureFlags.ts`. **Cả 7 cờ đều mặc định `False`** (chế độ *Lean Core WMS*):

| STT | Tên Feature Flag | Mức kiểm soát | Phạm vi bị tắt mặc định (Lean Core) |
| :---: | :--- | :--- | :--- |
| 1 | `FEATURE_PROCUREMENT` | Router-level (`router.py:68`) + FE `FeatureRoute` | Router `procurement.py` (PR/PO, Supplier Products, Replenishment Suggestions, Scorecards); bật guard router trả `404 FEATURE_DISABLED` thay vì `422` cho 3 static paths |
| 2 | `FEATURE_SALES_ORDERS` | Router-level (`router.py:84`) + FE `FeatureRoute` | `operations.sales_orders_router` (`/sales-orders/*`), trang `/orders` |
| 3 | `FEATURE_WORKFLOWS` | Router-level (`router.py:74`) + FE `FeatureRoute` | Router `workflows.py` (Approval Rules/Requests, Exceptions, SLA, Scheduled Reports), trang `/workflows` |
| 4 | `FEATURE_INTELLIGENCE` | Router-level (`router.py:91`) + FE `FeatureRoute` | Router `bi_intelligence.py` (`analytics.*` BI KPIs, ABC-XYZ, Aging, Forecast, Policies, ETL/DQ), trang `/intelligence` |
| 5 | `FEATURE_TWIN_PLAYBACK` | Endpoint-level (`warehouses.py:296`) | `GET /api/v1/digital-twin/warehouses/{warehouse_id}/playback` |
| 6 | `FEATURE_TWIN_WHATIF` | Endpoint-level (`warehouses.py:325`) | `POST /api/v1/digital-twin/warehouses/{warehouse_id}/simulate` |
| 7 | `FEATURE_OPT_ADVANCED` | Endpoint + Logic + WS (`intelligence.py:1318–1519`, `ws.py:205`) | Chỉ giữ `SLOTTING` ở Lean Core; tắt `FEFO_ROUTING`/`SPACE_REBALANCE`/`ANOMALY_RISK`, 3 endpoint advisory (`/recommend-allocation`, `/forecast-replenishment`, `/recall-analysis/{batch_code}`), và WS `/ws/optimization/{run_id}` (đóng mã `4404`) |

- **Đo trực tiếp trên OpenAPI (`build_api_router`):**
  - **Lean Core (7 cờ = `False`):** **127 paths / 150 OpenAPI HTTP operations** (đã tính 2 route `dev_emails.py`) + `GET /metrics` (ngoài schema) + **2 WebSocket hoạt động** (`/ws/warehouse/{id}`, `/ws/alerts`; `/ws/optimization/{run_id}` đóng `4404`).
  - **Full Enterprise (7 cờ = `True`):** **188 paths / 223 OpenAPI HTTP operations** + `GET /metrics` + **3 WebSocket hoạt động**.

### 3.4. Quy mô Frontend (`frontend/src/`)
- **Tổng số tệp trang (`*Page.tsx`):** **29 tệp** (100% đều được sử dụng — **0 trang mồ côi**):
  - **4 trang Auth công khai / cưỡng chế:** `LoginPage.tsx`, `ForgotPasswordPage.tsx`, `ResetPasswordPage.tsx`, `ForceChangePasswordPage.tsx`.
  - **1 trang bảo mật cá nhân sau đăng nhập:** `AccountSecurityPage.tsx` (`/account/security`).
  - **19 trang nghiệp vụ Core WMS luôn mở:** `DashboardPage.tsx`, `DigitalTwinPage.tsx`, `ProductsPage.tsx`, `SuppliersPage.tsx`, `WarehousesPage.tsx`, `StorageLocationsPage.tsx`, `BatchesPage.tsx`, `TraceabilityPage.tsx`, `InventoryPage.tsx`, `CycleCountPage.tsx`, `InboundPage.tsx`, `OutboundPage.tsx`, `TransfersPage.tsx`, `QualityControlPage.tsx`, `AnalyticsPage.tsx`, `NotificationsPage.tsx`, `UsersRolesPage.tsx`, `AuditLogsPage.tsx`, `SettingsPage.tsx`.
  - **4 trang mở rộng khóa bằng `FeatureRoute`:** `ProcurementPage.tsx` (`FEATURE_PROCUREMENT`), `WorkflowsPage.tsx` (`FEATURE_WORKFLOWS`), `OrdersPage.tsx` (`FEATURE_SALES_ORDERS`), `InventoryIntelligencePage.tsx` (`FEATURE_INTELLIGENCE`).
  - **1 trang nhúng (không có route riêng, `/categories` redirect về `/products?tab=categories`):** `CategoriesPage.tsx` được nhúng trực tiếp tại `frontend/src/features/products/ProductsPage.tsx:263` (`<CategoriesPage embedded />`).
- **Menu Sidebar (`frontend/src/components/shell/navConfig.tsx`):** Tổ chức thành **6 nhánh cấp 2 (`F1.1`–`F1.6`)**: `F1.1` Quản trị Hệ thống (3 mục), `F1.2` Quản lý Danh mục (4 mục), `F1.3` Lô, Tồn & Truy xuất (4 mục), `F1.4` Vận hành & Đơn hàng (6 mục; 4 Core + 2 Flagged), `F1.5` 3D Twin & Tối ưu (2 mục), `F1.6` Báo cáo & Cảnh báo (5 mục; 3 Core + 2 Flagged).

---

## 4. Tác nhân & Phân quyền RBAC Thực tế (`seed_data.py` & `auth.py`)

### 4.1. 7 Vai trò RBAC, Tài khoản Demo & Phân bổ 86 Mã quyền (`MOD-01`..`MOD-18`)
Tổng cộng **86 mã quyền** (`PERMISSIONS_DEF`, `backend/scripts/seed_data.py:122–209`) gồm **75 quyền Core** và **11 quyền Flagged** (`procurement:*` [4], `sales_order:*` [6], `workflow:manage` [1] — xác định tại `user_rbac_service.py:496–504`), với **277 bản ghi `role_permissions`** (`ROLE_PERM_MAP`, `seed_data.py:211–291`):

| STT | Mã Vai trò (`roles.code`) | Tài khoản Seed (mật khẩu `Password123!`) | Số quyền được cấp | Phạm vi trách nhiệm chính trong code |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `SUPER_ADMIN` | `admin_sys` | **86 / 86** | Toàn quyền hệ thống, quản trị RBAC/User/Settings nhạy cảm, ngoại lệ khẩn cấp Maker-Checker (`enforce_maker_checker`) |
| 2 | `WAREHOUSE_MANAGER` | `mgr_kho` | **66 / 86** | Điều hành kho, phê duyệt Nhập/Xuất/Điều chuyển/Điều chỉnh/Recall/QC Override/PR-PO, sửa bố cục 3D, chạy & áp dụng tối ưu |
| 3 | `INVENTORY_CONTROLLER` | `ctrl_tonkho` | **40 / 86** | Kiểm soát tồn kho, lập yêu cầu điều chỉnh & kiểm kê, duyệt điều chuyển, chạy mô phỏng tối ưu, xem/xuất báo cáo |
| 4 | `RECEIVING_STAFF` | `staff_nhap` | **23 / 86** | Tạo/nhận phiếu nhập, tạo lô/QR, thực thi Putaway, nhận điều chuyển đến |
| 5 | `PICKING_DISPATCH_STAFF` | `staff_xuat` | **19 / 86** | Thực thi pick tasks (`outbound:execute`), xuất/nhận điều chuyển, xem lộ trình tối ưu & 3D Twin |
| 6 | `QC_INSPECTOR` | `qc_vien` | **23 / 86** | Tạo/thực hiện kiểm định QC (`qc:inspect`), khởi tạo thu hồi lô (`recall:initiate`), in QR, xuất báo cáo |
| 7 | `VIEWER_AUDITOR` | `auditor_xem` | **20 / 86** | Chỉ đọc toàn hệ thống (`*:read`), đọc `audit_logs`, đọc cấu hình không nhạy cảm, xuất báo cáo (`report:export`) |

### 4.2. Cơ chế Phạm vi Kho (Warehouse Scope) & Lưu ý quan trọng
- Định nghĩa tại `backend/app/api/dependencies/auth.py:65–67`:
  ```python
  @property
  def has_global_warehouse_scope(self) -> bool:
      return self.is_super_admin or len(self.warehouse_ids) == 0
  ```
- Hàm cưỡng chế: `enforce_warehouse_scope(actor, warehouse_id)` (`auth.py:257–265`, trả `403 SCOPE_FORBIDDEN`) và `resolve_scoped_warehouse_ids(actor, requested_warehouse_id)` (`auth.py:268–278`).
- **Thực tế dữ liệu mẫu:** `backend/scripts/seed_data.py` **không chèn bất kỳ bản ghi nào vào `user_warehouses` (0 dòng)** → mặc định tất cả 7 tài khoản seed có `warehouse_ids = set()` nên đều có `has_global_warehouse_scope == True` cho tới khi `SUPER_ADMIN` gán phạm vi kho qua `PUT /api/v1/users/{user_id}/warehouses` (`user_rbac_service.py:284`). Điểm này được kiểm thử kỹ trong `test_auth_recovery_and_sessions.py` (Gate 2) và cần giải thích rõ ở Chương 2.1 & 5.3.

---

## 5. Danh sách Ca sử dụng (UC-01 → UC-28) & Ánh xạ Code thực tế

Ngoài **24 UC chuẩn** (`UC-01`..`UC-24`) trong `docs/USE_CASES.md`, mã nguồn thực tế còn cài đặt **4 nhóm chức năng mở rộng (M1–M3 & Auth Recovery)**, được đánh mã tiếp nối **`UC-25`..`UC-28`** để phản ánh trung thực 100% codebase:

| Mã UC | Tên Ca sử dụng | Nhánh BFD / Chế độ | Tác nhân chính | Router Endpoint chính | Hàm Service xử lý thực tế (Đường dẫn:Dòng) |
| :---: | :--- | :---: | :--- | :--- | :--- |
| **UC-01** | Đăng nhập, Refresh Rotation & Phiên RBAC | `F1.1` (Core) | 7 vai trò | `POST /auth/login`, `/auth/refresh`, `/auth/logout`, `GET /auth/me` (`auth.py`) | `auth_service.py`: `login_user(L159)`, `refresh_session(L275)`, `logout_user(L402)` |
| **UC-02** | Quản lý Danh mục & Sản phẩm | `F1.2` (Core) | `WM`, `IC`, `SA` | `GET/POST /categories`, `PATCH/DELETE /categories/{id}`, `GET/POST /products`, `GET/PATCH/DELETE /products/{id}`, `POST /products/recalculate-abc` (`products.py`) | `master_service.py`: `list_categories(L48)`..`delete_category(L142)`, `list_products(L193)`..`deactivate_product(L320)` |
| **UC-03** | Quản lý Nhà cung cấp | `F1.2` (Core) | `WM`, `SA` | `GET/POST /suppliers`, `GET/PATCH/DELETE /suppliers/{id}` (`suppliers.py`) | `master_service.py`: `list_suppliers(L494)`..`deactivate_supplier(L611)` |
| **UC-04** | Cấu hình Cấu trúc Kho 4 cấp & Tọa độ 3D | `F1.2` (Core) | `WM`, `SA` | `GET/POST /warehouses`, `PATCH /warehouses/{id}`, `POST /warehouses/{id}/zones`, `PATCH /zones/{id}`, `POST /zones/{id}/racks`, `PATCH /racks/{id}`, `POST /racks/{id}/levels`, `PATCH /levels/{id}`, `POST /levels/{id}/bins`, `GET /bins`, `PATCH /bins/{id}`, `PATCH /digital-twin/warehouses/{id}/layout` (`warehouses.py`) | `warehouse_service.py`: `create_warehouse(L91)`, `create_zone(L145)`, `create_rack(L172)`, `create_level(L194)`, `create_bin(L218)`, `update_warehouse_layout(L559)` |
| **UC-05** | Tạo, Sửa, Duyệt & Hủy Phiếu Nhập kho | `F1.4` (Core) | `RS`, `WM`, `IC` | `GET/POST /inbound-orders`, `GET/PATCH /inbound-orders/{id}`, `POST /inbound-orders/{id}/confirm`, `/cancel` (`operations.py`) | `operations_service.py`: `create_inbound_order(L60)`, `update_inbound_order(L1779)`, `confirm_inbound_order(L101)`, `cancel_inbound_order(L1840)` |
| **UC-06** | Tiếp nhận Hàng, Tạo Lô & Sinh mã QR | `F1.4` (Core) | `RS` | `POST /inbound-orders/{id}/receive` (`operations.py`), `GET /batches/{id}/qr`, `/label.pdf` (`batch_inventory.py`) | `operations_service.py:receive_inbound_order(L127)`, `batch_inventory_service.py:create_batch(L344)`, `render_qr_png(L59)`, `qr_tokens.py:generate_batch_qr_token(L11)` |
| **UC-07** | Kiểm định Chất lượng (QC), Đạt một phần & Override | `F1.4` (Core) | `QC`, `WM`, `SA` | `POST /qc-inspections`, `POST /qc-inspections/{id}/override` (`operations.py`) | `operations_service.py`: `create_qc_inspection(L475)`, `override_qc_inspection(L641)` |
| **UC-08** | Xếp kệ (Split Putaway) & Kiểm tra Sức chứa 3 cấp | `F1.4` (Core) | `RS` | `POST /inbound-orders/{id}/putaway` (`operations.py`) | `operations_service.py:putaway_inbound_order(L334)`, `batch_inventory_service.py:validate_bin_putaway(L116)` |
| **UC-09** | Tạo, Xác nhận & Hủy Đơn Bán hàng *(Flagged)* | `F1.4` (`FEATURE_SALES_ORDERS`) | `WM`, `IC` | `POST /sales-orders`, `/{id}/confirm`, `/{id}/cancel`, `/{id}/create-outbound` (`operations.py`) | `operations_service.py`: `create_sales_order(L789)`, `confirm_sales_order(L1880)`, `cancel_sales_order(L1914)`, `create_outbound_from_sales_order(L1956)` |
| **UC-10** | Tạo Phiếu Xuất, Duyệt & Cấp phát FEFO/FIFO | `F1.4` (Core) | `IC`, `WM` | `POST /outbound-orders`, `/{id}/approve`, `/{id}/allocate`, `/{id}/cancel` (`operations.py`) | `operations_service.py`: `create_outbound_order(L837)`, `approve_outbound_order(L881)`, `allocate_outbound_order(L907)`, `cancel_outbound_order(L1294)` |
| **UC-11** | Thực thi Pick Tasks (Complete / Short-Pick) & Xuất kho | `F1.4` (Core) | `PS` | `POST /outbound-orders/{order_id}/pick-tasks/{task_id}/start`, `/{task_id}/complete`, `POST /outbound-orders/{order_id}/dispatch` (`operations.py`) | `operations_service.py`: `start_pick_task(L1050)`, `complete_pick_task(L1101)`, `dispatch_outbound_order(L1209)` |
| **UC-12** | Điều chuyển Kho 2 pha (Nội kho / Liên kho / Hao hụt) | `F1.4` (Core) | `IC`, `WM`, `PS`, `RS` | `POST /stock-transfers`, `/{id}/approve`, `/{id}/dispatch`, `/{id}/complete`, `/{id}/cancel` (`operations.py`) | `operations_service.py`: `create_stock_transfer(L1368)`, `approve_stock_transfer(L1407)`, `dispatch_stock_transfer(L1460)`, `complete_stock_transfer(L1579)`, `cancel_stock_transfer(L1526)` |
| **UC-13** | Quét QR & Truy xuất Phả hệ Lô hàng 2 chiều | `F1.3` (Core) | `QC`, `PS`, `VA`, `RS`, `IC` | `GET /traceability/batches/{batch_code}`, `GET /traceability/qr/{qr_token}` (`batch_inventory.py`) | `batch_inventory_service.py:get_batch_traceability(L497)` |
| **UC-14** | Thu hồi Lô 2 bước (Hold tức thời, Duyệt, Đóng) | `F1.3` (Core) | `QC`, `WM`, `SA` | `POST /traceability/recalls`, `/{id}/approve`, `/{id}/close` (`batch_inventory.py`) | `batch_inventory_service.py`: `initiate_batch_recall(L725)`, `approve_batch_recall(L852)`, `close_batch_recall(L1039)` |
| **UC-15** | Sổ cái Tồn kho & Điều chỉnh Tồn kho (Maker-Checker) | `F1.3` (Core) | `IC`, `WM`, `SA` | `GET /inventory/stocks`, `/summary`, `POST /inventory/adjustments`, `/{id}/approve`, `/{id}/reject` (`batch_inventory.py`) | `batch_inventory_service.py`: `list_inventory_stocks(L1066)`, `get_inventory_summary(L1134)`, `create_inventory_adjustment(L1161)`, `approve_inventory_adjustment(L1218)`, `reject_inventory_adjustment(L1330)` |
| **UC-16** | Quan sát & Tương tác Bản sao số 3D Digital Twin | `F1.5` (Core + Flag Playback/WhatIf) | 7 vai trò | `GET /digital-twin/warehouses/{id}/scene`, `/utilization`, `/picking-path/{oo_id}`, `/playback`*(Flag)*, `POST /simulate`*(Flag)*, `WS /ws/warehouse/{id}` | `warehouse_service.py`: `get_digital_twin_scene(L346)`, `get_digital_twin_utilization(L764)`, `get_digital_twin_picking_path(L899)`, `get_digital_twin_playback(L982)`, `simulate_digital_twin_what_if(L1080)` |
| **UC-17** | Tối ưu hóa Slotting & Áp dụng thành Lệnh Điều chuyển | `F1.5` (Core) | `IC`, `WM` | `POST /optimization/run` (`SLOTTING`), `POST /optimization/runs/{id}/apply` (`intelligence.py`) | `optimization_service.py`: `run_optimization(L309)`, `apply_optimization_run(L659)`; `optimization_solvers.py:optimize_slotting(L156)` |
| **UC-18** | Tối ưu Lộ trình Soạn hàng FEFO 2-Opt & Aisle-Aware | `F1.5` (`FEATURE_OPT_ADVANCED` / 3D Pick Path Core) | `WM`, `IC`, `PS` | `POST /optimization/run` (`FEFO_ROUTING`), `GET /digital-twin/.../picking-path/{oo_id}` | `optimization_service.py:optimize_pick_route(L54)`, `optimization_solvers.py:optimize_picking_path(L249)`, `build_aisle_aware_picking_path(L778)` |
| **UC-19** | Tối ưu Cân bằng Tải kệ & Không gian *(Flagged)* | `F1.5` (`FEATURE_OPT_ADVANCED`) | `IC`, `WM` | `POST /optimization/run` (`SPACE_REBALANCE`) (`intelligence.py`) | `optimization_service.py:run_optimization(L488)`, `optimization_solvers.py:rebalance_rack_loads(L558)` |
| **UC-20** | Dự báo Rủi ro Hết hàng / Cận hạn & Advisory *(Flagged)* | `F1.5` (`FEATURE_OPT_ADVANCED`) | `IC`, `WM` | `POST /optimization/run` (`ANOMALY_RISK`), `POST /optimization/recommend-allocation`, `GET /optimization/forecast-replenishment`, `GET /optimization/recall-analysis/{batch_code}` (`intelligence.py`) | `optimization_service.py`: `recommend_allocation_for_product(L62)`, `get_demand_forecast_and_replenishment(L105)`, `get_batch_recall_analysis(L217)` |
| **UC-21** | Xem Dashboard Điều hành & KPIs Thời gian thực | `F1.6` (Core) | 7 vai trò | `GET /dashboard/overview` (`intelligence.py:69–70`) | `intelligence.py:dashboard_overview(L70)` (truy vấn trực tiếp SQLAlchemy) |
| **UC-22** | Tạo & Xuất 6 Báo cáo Thống kê (Excel/PDF UTF-8) | `F1.6` (Core) | `WM`, `IC`, `QC`, `VA` | `GET /reports/{inventory-summary,inbound-outbound,qc-summary,batch-expiry,supplier-performance,recall-audit}` (`intelligence.py`) | `intelligence.py` + `exporters.py`: `export_rows_to_xlsx(L79)`, `export_rows_to_pdf(L110)` |
| **UC-23** | Quản lý & Xử lý Cảnh báo Realtime | `F1.6` (Core) | 7 vai trò | `GET /alerts`, `/alerts/unread-count`, `POST /alerts/{id}/{acknowledge,resolve,dismiss}`, `WS /ws/alerts` | `intelligence.py` + `batch_inventory_service.py:upsert_active_alert(L67)` + `connection_manager.py:broadcast_alert(L253)` |
| **UC-24** | Quản trị Người dùng, Vai trò, Phạm vi Kho, Audit & Settings | `F1.1` (Core) | `SA`, `VA` (đọc Audit) | `/users/*`, `/roles`, `/permissions` (`users_roles.py`), `/audit-logs*`, `/settings*` (`intelligence.py`) | `user_rbac_service.py`: `create_user(L120)`..`force_password_reset(L366)` + `intelligence.py` + `settings_cache.py` |
| **UC-25** | *(M1 Core)* Quét Barcode/QR Xác thực Hiện trường & Kiểm kê Định kỳ (Cycle Count) | `F1.3` (Core) | `IC`, `WM`, `RS`, `PS` | `POST /scan/resolve`, `/scan/verify`, `GET /scan/verifications` (`scan.py`); `/cycle-counts/{plans,sessions}/*` (`cycle_counts.py`) | `scan_service.py`: `resolve_scanned_code(L50)`, `verify_scan_and_log(L316)`, `enforce_operational_scan_proof(L480)`; `cycle_count_service.py`: `create_plan(L130)`..`approve_session(L726)` |
| **UC-26** | *(M4 Core)* Quản lý Phiên Đa thiết bị, Remember Me & Khôi phục Mật khẩu | `F1.1` (Core) | 7 vai trò | `POST /auth/{forgot-password,reset-password,change-password,logout-all,ws-ticket}`, `GET /auth/reset-password/validate`, `GET/DELETE /auth/sessions*`, `POST /auth/sessions/revoke-others` (`auth.py`) | `auth_service.py`: `change_password(L553)`, `forgot_password(L673)`, `reset_password_with_token(L771)`, `list_user_sessions(L852)`, `revoke_user_session(L890)` |
| **UC-27** | *(M3 Flagged)* Mua hàng PR/PO, Đề xuất Bổ sung & Đánh giá NCC | `F1.4` (`FEATURE_PROCUREMENT`) | `WM`, `IC` | `/suppliers/{id}/products`, `/replenishment/suggestions/*`, `/purchase-requisitions/*`, `/purchase-orders/*`, `/suppliers/evaluations*`, `/suppliers/{id}/scorecard`, `/inbound-orders/expected-schedule` (`procurement.py`) | `procurement_service.py`: `generate_replenishment_suggestions(L172)`, `convert_suggestions_to_pr(L367)`, `convert_pr_to_pos(L726)`, `create_inbound_from_po(L1100)`, `compute_and_persist_supplier_scorecards(L1363)` |
| **UC-28** | *(M2/M3 Flagged)* Phê duyệt Đa cấp, SLA, Ngoại lệ, Báo cáo Định kỳ & BI Analytics | `F1.6` (`FEATURE_WORKFLOWS`, `FEATURE_INTELLIGENCE`) | `WM`, `SA`, `IC`, `VA` | `/approval-rules/*`, `/approvals/*`, `/exceptions/*`, `/sla/*`, `/scheduled-reports/*` (`workflows.py`); `/bi/*`, `/intelligence/*`, `/demand-forecasts*`, `/admin/jobs/{elt-run,dq-run,runs}` (`bi_intelligence.py`) | `workflow_service.py` (27 public / 43 tổng), `bi_service.py` (8 public / 9 tổng), `inventory_intelligence_service.py` (12 public / 13 tổng), `analytics_etl_service.py` (13 public / 14 tổng) |

> **Lưu ý cho phân công thành viên:** Cột "Thành viên phụ trách" trong bảng ánh xạ UC của Chương 2.2 sẽ điền `[CẦN BỔ SUNG: Phân công chi tiết giữa Phan Mạnh Hùng (202418908) & Phan Tiến Hưng (202418912)]` cho đến khi nhóm chốt bảng phân công cụ thể.

---

## 6. Đối chiếu 24 Quy tắc Nghiệp vụ (`BR-01` → `BR-24`) với Mã nguồn Thực tế

| Mã | Quy tắc nghiệp vụ cốt lõi | Thực thi thực tế trong mã nguồn (Đường dẫn:Hàm/Lớp/Dòng) | Bảo vệ tại PostgreSQL (Constraint / Trigger) |
| :---: | :--- | :--- | :--- |
| **BR-01** | Không âm tồn kho & `reserved + quarantined <= on_hand` | `models/batch_inventory.py:InventoryStock(L207)` + property `qty_available(L286)`; ném `InsufficientStockException` | 4 `CheckConstraint` trên `inventory_stocks` (`L213–219`) |
| **BR-02** | Giao dịch ACID & Khóa chuẩn `(bin_id ASC, batch_id ASC)` chống Deadlock | `batch_inventory_service.py:lock_stocks_canonical(L222)` dùng `SELECT ... FOR UPDATE`; gọi tại **13 điểm trên 5 module service** (`operations_service.py` [8], `cycle_count_service.py` [2], `batch_inventory_service.py` [1], `analytics_etl_service.py` [1], `workflow_service.py` [1]) | `lock_timeout = 5000ms` (`docker-compose.yml:17`), `DBAPIError` `40P01`/`55P03` → `503` (`core/exceptions.py:117–146`) |
| **BR-03** | Sổ cái `batch_events` bất biến (Append-Only) | `models/batch_inventory.py:BatchEvent(L139)`; dịch vụ chỉ `session.add(BatchEvent(...))` | `trg_batch_events_immutable` (`20261202_01`) + `trg_batch_events_no_truncate` (`20261205_02`) |
| **BR-04** | Nhật ký `audit_logs` bất biến (Append-Only) | `audit_helper.py:append_audit_log(L14)`; `models/intelligence.py:AuditLog(L261)` | `trg_audit_logs_immutable` (`20261202_01`) + `trg_audit_logs_no_truncate` (`20261205_02`) |
| **BR-05** | Kiểm tra tải trọng 3 cấp (Bin/Level/Rack) & Auto-Full | `batch_inventory_service.py:validate_bin_putaway(L116–219)`; `optimization_solvers.py:optimize_slotting(L168)`; ném `BinCapacityExceededException` | `CheckConstraint` tải trọng/thể tích trên `warehouse_bins`, `warehouse_levels`, `warehouse_racks` |
| **BR-06** | Tương thích loại lưu trữ (`AMBIENT/COLD/FROZEN/HAZMAT`) & Staging/Putaway | `batch_inventory_service.py:validate_bin_putaway(L161)`; `operations_service.py:putaway_inbound_order(L334)` | `CheckConstraint` `storage_type` / `zone_type` |
| **BR-07** | Chính sách Đơn lô trên Bin (`allow_mixed_batches = false`) | `batch_inventory_service.py:validate_bin_putaway(L165–176)` & `approve_inventory_adjustment(L1247–1258)` *(ném `ConflictException` code `MIXED_BATCH_NOT_ALLOWED`, không phải lớp riêng)* | Kiểm tra trong transaction có khóa Bin |
| **BR-08** | Cổng kiểm định QC bắt buộc, `CONDITIONAL_PASS` & QC Override | `operations_service.py:create_qc_inspection(L475)`, `override_qc_inspection(L641)` | `CheckConstraint` `passed_qty + failed_qty <= inspected_qty` |
| **BR-09** | Cấp phát nghiêm ngặt FEFO (`expiry ASC`) / FIFO (`received ASC`) chỉ lô `RELEASED` còn hạn | `operations_service.py:allocate_outbound_order(L907)`; `optimization_solvers.py:recommend_fifo_fefo_allocation(L41)` | Index một phần `ix_inv_stocks_available_partial` |
| **BR-10** | Tự động khóa lô hết hạn (`expiry_date <= today`) | `batch_inventory_service.py:scan_and_block_expired_batches(L386)`; `analytics_etl_service.py:run_auto_expire_batches(L1615)`; `worker.py(L51, L164)` | Cập nhật `batches.status='EXPIRED'` + chuyển tồn sang `qty_quarantined` |
| **BR-11** | Quy trình Thu hồi lô 2 bước (Immediate Hold & Impact Graph) | `batch_inventory_service.py:initiate_batch_recall(L725)`, `approve_batch_recall(L852)`, `close_batch_recall(L1039)` | `batch_recalls` + `batch_recall_impacts` + khóa toàn bộ tồn kho lô |
| **BR-12** | Giới hạn dung sai nhập dư (`inbound_over_tolerance_pct`) | `operations_service.py:receive_inbound_order(L127–195)` *(vượt dung sai ném `UnprocessableEntityException` `422` tại `L184`, đọc từ `system_settings`; `BadRequestException` `L169` chặn trùng dòng payload)* | `CheckConstraint` `received_qty >= 0` |
| **BR-13** | State Guard đơn hàng, Short-Pick & Đồng bộ Sales Order | `operations_service.py:complete_pick_task(L1101)`, `dispatch_outbound_order(L1209)`, `cancel_outbound_order(L1294)` | `CheckConstraint` trạng thái trên `inbound_orders`, `outbound_orders`, `sales_orders`, `pick_tasks` |
| **BR-14** | Bảo toàn số lượng điều chuyển 2 pha & xử lý hao hụt khi nhận | `operations_service.py:approve_stock_transfer(L1407)`, `dispatch_stock_transfer(L1460)`, `complete_stock_transfer(L1579)` | `CheckConstraint` `received_qty <= quantity` trên `stock_transfer_items` |
| **BR-15** | Phân tách trách nhiệm Maker–Checker (cấu hình được + ngoại lệ khẩn cấp `SUPER_ADMIN`) | `api/dependencies/auth.py:enforce_maker_checker(L281–308)`; ném `MakerCheckerViolationException` (`domain/exceptions.py:40`) | Cấu hình `system_settings['enforce_maker_checker']` |
| **BR-16** | Đồng bộ 3D Digital Twin tin cậy sau khi DB Commit | `warehouse_service.py:get_digital_twin_scene(L346)`; `connection_manager.py:broadcast_warehouse(L187)` tăng `warehouses.scene_sequence` | `warehouses.scene_sequence` đơn điệu tăng + PG `LISTEN/NOTIFY` |
| **BR-17** | Mã QR chống giả mạo HMAC-SHA256 | `infrastructure/security/qr_tokens.py`: `generate_batch_qr_token(L11)`, `verify_batch_qr_token(L18)`, `generate_bin_qr_token(L24)` | `UNIQUE` trên `batches.qr_token` & `warehouse_bins.location_qr_token` |
| **BR-18** | Chống trùng lặp cảnh báo (Alert Deduplication) | `batch_inventory_service.py:upsert_active_alert(L67–113)` | Khóa tự nhiên `(alert_type, warehouse_id, bin_id, product_id, batch_id)` ở trạng thái `OPEN`/`ACKNOWLEDGED` |
| **BR-19** | Tách mô phỏng tối ưu (Read-only) và Áp dụng (sinh `StockTransfer`) | `optimization_service.py:run_optimization(L309)` & `apply_optimization_run(L659)` | Chỉ ghi `optimization_runs` + `optimization_recommendations` khi chạy; chỉ đổi tồn khi `apply` qua luồng Transfer |
| **BR-20** | Phân quyền Zero-Trust tại Backend (JWT + `token_version` + `user_sessions` + RBAC) | `api/dependencies/auth.py:authenticate_raw_token(L121)`, `require_permissions(L235)`; `api/ws.py:_authenticate_ws_user(L74)` | `users.token_version`, `users.is_active`, `user_sessions.revoked_at` |
| **BR-21** | Validate đầu vào 2 lớp | Backend: Pydantic v2 (`api/v1/schemas/*.py` + inline request schemas). **Frontend:** state/HTML5 tự viết *(KHÔNG dùng `react-hook-form`/`zod` như `docs/` cũ mô tả)* | `RequestValidationError` → `422 VALIDATION_ERROR` (`core/exceptions.py:57`) |
| **BR-22** | Nhất quán Báo cáo với Sổ cái & Kiểm tra Chất lượng Dữ liệu | `intelligence.py` truy vấn trực tiếp bảng giao dịch gốc; `analytics_etl_service.py:run_data_quality_checks(L1696)` (8 DQ checks) | Kiểm chứng bằng `test_seed_reconciliation_contract` & `test_m2_elt_backfill_8_dq_checks_and_auto_expire` |
| **BR-23** | Chuẩn hóa hiển thị, UTF-8 PDF & chống Excel Formula Injection | `infrastructure/exporters.py`: `_safe_excel_cell(L65)`, `export_rows_to_xlsx(L79)`, `export_rows_to_pdf(L110)`; `frontend/src/utils/formatters.ts` | Lưu `TIMESTAMPTZ` UTC tại PostgreSQL (`timezone=UTC`) |
| **BR-24** | Bảo vệ chống xóa dây chuyền an toàn (Safe Cascade Guard) | `master_service.py:delete_category(L142)`, `deactivate_product(L320)`, `deactivate_supplier(L611)`; ném `ResourceInUseException` | Khóa ngoại `ON DELETE RESTRICT` + 3 trigger chống reparent xuyên kho |

---

## 7. Kiểm kê Đầy đủ Các Lớp (Class Inventory) & Thực thể ORM

### 7.1. Thống kê tổng hợp các lớp thực sự tồn tại trong Repo
- **Backend — 4 lớp nền tảng ORM (`backend/app/infrastructure/db/base.py`):** `Base(DeclarativeBase)` (L22), `UUIDPrimaryKeyMixin` (L28), `CreatedAtMixin` (L39), `TimestampMixin(CreatedAtMixin)` (L49).
- **Backend — 76 lớp ORM Entity (`backend/app/infrastructure/db/models/`, 65 `public` + 11 `analytics`):**
  1. `identity.py` (**10 lớp**): `User`, `Role`, `Permission`, `RolePermission`, `UserRole`, `RefreshToken`, `UserSession`, `PasswordResetToken`, `PasswordHistory`, `UserWarehouse`.
  2. `master_topology.py` (**8 lớp**): `Supplier`, `ProductCategory`, `Product`, `Warehouse`, `WarehouseZone`, `WarehouseRack`, `WarehouseLevel`, `WarehouseBin`.
  3. `batch_inventory.py` (**6 lớp**): `Batch`, `BatchEvent`, `InventoryStock` *(có `@property qty_available`)*, `InventoryAdjustment`, `BatchRecall`, `BatchRecallImpact`.
  4. `operations.py` (**10 lớp**): `InboundOrder`, `InboundOrderItem`, `SalesOrder`, `SalesOrderItem`, `OutboundOrder`, `OutboundOrderItem`, `PickTask`, `StockTransfer`, `StockTransferItem`, `QualityInspection`.
  5. `floor_ops.py` (**4 lớp**): `ScanVerification`, `CycleCountPlan`, `CycleCountSession`, `CycleCountLine`.
  6. `intelligence.py` (**8 lớp**): `Alert`, `AlertDelivery`, `OptimizationRun`, `OptimizationRecommendation`, `AuditLog`, `SystemSetting`, `IdempotencyKey`, `RateLimitBucket`.
  7. `procurement.py` (**7 lớp**): `SupplierProduct`, `PurchaseRequisition`, `PurchaseRequisitionItem`, `PurchaseOrder`, `PurchaseOrderItem`, `SupplierScorecard`, `ReplenishmentSuggestion`.
  8. `workflows.py` (**9 lớp**): `ApprovalRule`, `ApprovalRequest`, `ApprovalStep`, `OperationalException`, `SlaPolicy`, `SlaInstance`, `NotificationOutbox`, `ScheduledReport`, `ScheduledReportRun`.
  9. `analytics.py` (**14 lớp** = 3 `public` + 11 `analytics`): `ProductWarehousePolicy`, `DemandForecast`, `JobRun` (`public`); `DimDate`, `EtlWatermark`, `FactInventoryMovement`, `FactInventoryDailySnapshot`, `FactBatchLifecycle`, `FactOrderFulfillment`, `FactReceivingQc`, `FactDailyWarehouseKpi`, `MartAbcXyzClassification`, `MartAgingDeadStock`, `DataQualityResult` (`analytics`).
- **Backend — 12 lớp Ngoại lệ miền (`backend/app/domain/exceptions.py`):**
  - Gốc: `AppException(Exception)` (L8).
  - Cấp 1: `BadRequestException` (400), `UnauthorizedException` (401), `ForbiddenException` (403), `NotFoundException` (404), `ConflictException` (409), `UnprocessableEntityException` (422).
  - Cấp 2: `MakerCheckerViolationException(ForbiddenException)` (L40); `InsufficientStockException(ConflictException)` (L59), `BinCapacityExceededException(ConflictException)` (L64), `InvalidStateTransitionException(ConflictException)` (L69), `ResourceInUseException(ConflictException)` (L74).
- **Backend — 13 Value Objects bất biến (`@dataclass(frozen=True)`) trong `backend/app/domain/solvers/`:**
  - `optimization_solvers.py` (**7 lớp**): `AllocationCandidate` (L30), `SlottingItem` (L123), `EmptyBinCandidate` (L141), `RackLoadSnapshot` (L523), `RebalanceStockItem` (L532), `RebalanceEmptyBin` (L547), `RackObstacle` (L699).
  - `inventory_intelligence_solvers.py` (**6 lớp**): `AbcXyzInput` (L109), `AbcXyzResult` (L122), `AgingBatchInput` (L235), `AgingProductSummary` (L243), `ForecastOutput` (L432), `PolicyStockHealth` (L526).
- **Backend — 12 lớp Core / API / Infrastructure:**
  - `Settings(BaseSettings)` (`core/config.py:17`)
  - `SensitiveDataFilter(logging.Filter)` (`core/logging.py:47`), `JsonLogFormatter(logging.Formatter)` (`core/logging.py:62`), `ConsoleLogFormatter(logging.Formatter)` (`core/logging.py:81`)
  - `MetricsRegistry` (`core/metrics.py:14`)
  - `SlidingWindowRateLimiter` (`core/rate_limit.py:15`)
  - `CurrentUser` (`@dataclass(slots=True)`, `api/dependencies/auth.py:42`), `LogoutContext` (`@dataclass(slots=True)`, `api/dependencies/auth.py:71`), `PaginationParams` (`api/dependencies/pagination.py:40`)
  - `SettingsTTLCache` (`infrastructure/cache/settings_cache.py:13`)
  - `DevEmailSink` (`infrastructure/email/email_service.py:19`)
  - `ConnectionManager` (`infrastructure/websocket/connection_manager.py:30`)
- **Backend — 98 lớp Pydantic DTO / Request-Response Schemas (tầng API Validation):**
  - **56 lớp** trong `backend/app/api/v1/schemas/` (`common.py`: 3, `identity.py`: 12, `master_warehouse.py`: 15, `batch_inventory.py`: 4, `operations.py`: 22).
  - **42 lớp** inline request schema đặt trực tiếp trong 8 tệp router (`procurement.py`: 14, `workflows.py`: 12, `cycle_counts.py`: 4, `warehouses.py`: 4, `intelligence.py`: 3, `bi_intelligence.py`: 2, `scan.py`: 2, `auth.py`: 1).
- **Backend — 15 Service modules (`backend/app/application/services/`) & 4 Security modules (`backend/app/infrastructure/security/`):** Toàn bộ cài đặt theo mô hình **Functional Modules (0 Service/Security class)**; 15 tệp service tổng cộng **16.718 dòng** (không tính `__init__.py` 1 dòng): `analytics_etl_service.py` (2.013L), `operations_service.py` (2.006L), `workflow_service.py` (1.918L), `procurement_service.py` (1.613L), `warehouse_service.py` (1.417L), `batch_inventory_service.py` (1.359L), `inventory_intelligence_service.py` (1.063L), `auth_service.py` (972L), `cycle_count_service.py` (918L), `bi_service.py` (860L), `optimization_service.py` (733L), `scan_service.py` (644L), `master_service.py` (640L), `user_rbac_service.py` (523L), `audit_helper.py` (39L).
- **Frontend — 2 lớp TypeScript:** `ErrorBoundary extends React.Component` (`frontend/src/components/ui/ErrorBoundary.tsx`), `ApiClientError extends Error` (`frontend/src/services/api/httpClient.ts`). Các phần còn lại dùng React Functional Components, Context Providers (`AuthContext`, `ThemeContext`, `ToastContext`), Custom Hooks (`useAlertsWebSocket`, `useWarehouseWebSocket`).

### 7.2. Sai khác tên lớp giữa tài liệu cũ (`docs/`) và mã nguồn thực tế (KHÔNG đưa tên lớp giả vào báo cáo)
Các tên lớp xuất hiện trong `docs/BUSINESS_REQUIREMENTS.md` nhưng **KHÔNG tồn tại** trong code: `StorageCompatibilityPolicy`, `FefoAllocationStrategy`, `FifoAllocationStrategy`, `MixedBatchNotAllowedException`, `OverReceiptNotAllowedException`, `QcService`, `AlertService`, `StockTransferService`. Báo cáo Bước 2 sẽ **tuyệt đối không dùng** các tên lớp này mà chỉ trích dẫn đúng tên lớp/hàm thực tế ở Mục 6 & 7.1.

---

## 8. Kiểm kê Nguyên lý OOP & Mẫu Thiết kế (Design Patterns) Thực tế

### 8.1. Bốn đặc trưng OOP có minh chứng code thật (cho Chương 4.1)
1. **Đóng gói (Encapsulation):**
   - `InventoryStock.qty_available` (`models/batch_inventory.py:285–288`): thuộc tính suy diễn chỉ đọc (`@property`) bảo toàn công thức `qty_on_hand - qty_reserved - qty_quarantined`.
   - `CurrentUser` (`api/dependencies/auth.py:42–67`): dùng `@dataclass(slots=True)` cùng 3 `@property` (`primary_role`, `is_super_admin`, `has_global_warehouse_scope`).
   - `SettingsTTLCache` (`infrastructure/cache/settings_cache.py:13–46`), `DevEmailSink` (`email_service.py:19–99`, dùng `threading.Lock` + `deque` nội bộ `_buffer`), `ConnectionManager` (`connection_manager.py:30–44`, ẩn toàn bộ cấu trúc phòng `_warehouse_rooms`, `_alert_sockets`, `_alert_scopes`, `_pg_conn`), `SlidingWindowRateLimiter` (`core/rate_limit.py:15–54`).
   - 13 Value Objects `@dataclass(frozen=True)` trong `domain/solvers/` đảm bảo bất biến hoàn toàn cho dữ liệu đầu vào/đầu ra thuật toán.
   - `Settings.validate_security_posture` (`core/config.py:144–145`): Pydantic `@model_validator(mode="after")` tự đóng gói quy tắc từ chối khởi động production nếu secret yếu hoặc bật debug/`CORS=*`.
2. **Trừu tượng hóa (Abstraction):**
   - Tách biệt hoàn toàn tầng thuật toán thuần (`domain/solvers/optimization_solvers.py`, `inventory_intelligence_solvers.py`) khỏi FastAPI/SQLAlchemy — cho phép chạy 16 Unit Test không cần CSDL.
   - `Base(DeclarativeBase)` + `NAMING_CONVENTION` (`infrastructure/db/base.py:13–25`) trừu tượng hóa ánh xạ ORM và quy ước đặt tên ràng buộc trên toàn bộ 76 bảng.
   - `AppException` (`domain/exceptions.py:8–22`) trừu tượng hóa mọi lỗi nghiệp vụ về cùng 1 hợp đồng JSON Envelope (`code`, `message`, `status_code`, `details`).
3. **Kế thừa (Inheritance):**
   - **Cây kế thừa 3 cấp Ngoại lệ miền:** `Exception` → `AppException` → `ForbiddenException` / `ConflictException` → `MakerCheckerViolationException`, `InsufficientStockException`, `BinCapacityExceededException`, `InvalidStateTransitionException`, `ResourceInUseException` (`domain/exceptions.py:8–83`).
   - **Đa kế thừa Mixin trong ORM:** `CreatedAtMixin` → `TimestampMixin`; các Entity kế thừa tổ hợp `(UUIDPrimaryKeyMixin, TimestampMixin, Base)` (`infrastructure/db/base.py:28–57`).
   - **Kế thừa từ chuẩn Python/Framework:** `JsonLogFormatter(logging.Formatter)` & `ConsoleLogFormatter(logging.Formatter)` (`core/logging.py:62–90`); `SensitiveDataFilter(logging.Filter)` (`core/logging.py:47`); `Settings(BaseSettings)` (`core/config.py:17`); `ErrorBoundary(React.Component)` & `ApiClientError(Error)` (Frontend).
4. **Đa hình (Polymorphism):**
   - **Đa hình xử lý ngoại lệ (Runtime Dispatch):** Một handler duy nhất `app_exception_handler(request, exc: AppException)` (`core/exceptions.py:42–55`) xử lý đa hình toàn bộ 12 lớp ngoại lệ con, tự đọc `exc.status_code`, `exc.code`, `exc.message`, `exc.details`.
   - **Đa hình định dạng log (`logging.Formatter`):** `setup_logging()` (`core/logging.py:93–103`) gắn `ConsoleLogFormatter` hoặc `JsonLogFormatter` lên cùng `logging.StreamHandler`, gọi đa hình `.format(record)` tại runtime theo biến môi trường `LOG_FORMAT`.
   - **Đa hình giao diện React (`ErrorBoundary` + `ProtectedRoute` + `FeatureRoute`):** Bao bọc đa hình mọi cây con `React.ReactNode`.

### 8.2. Các Mẫu Thiết kế (Design Patterns) & Mẫu Kiến trúc thực sự hiện diện trong Repo (cho Chương 4.3)
1. **Factory Method / Application Factory & Dependency Factory (Creational):**
   - `create_app()` (`backend/app/main.py:52–130`) + `build_api_router(settings)` (`backend/app/api/v1/router.py:55–96`): khởi tạo động ứng dụng FastAPI & tập router theo 7 Feature Flags.
   - Higher-order Dependency Factories: `require_permissions(*required_codes)` (`auth.py:235–254`), `require_feature(flag)` (`feature_flags.py:49–62`).
2. **Observer / Publish–Subscribe Pattern (Behavioral):**
   - `ConnectionManager` (`infrastructure/websocket/connection_manager.py:30–274`) quản lý danh sách subscriber theo phòng (`_warehouse_rooms`, `_alert_sockets`, `_opt_rooms`) và đồng bộ đa tiến trình qua PostgreSQL `LISTEN/NOTIFY` (`PG_WS_CHANNEL = "wms_events"`).
   - Frontend: `frontend/src/services/api/httpClient.ts` duy trì 2 tập subscriber `invalidatedListeners` (`L33`) & `loginSyncListeners` (`L34`) thông qua `subscribeAuthInvalidated()` (`L103`) / `subscribeAuthLoginSync()` (`L110`) kết hợp `BroadcastChannel("wms_auth_sync")` (`L4, L78–97`) để đồng bộ trạng thái đăng nhập/đăng xuất đa tab với `AuthContext`; `frontend/src/hooks/useWarehouseWebSocket.ts` & `useAlertsWebSocket.ts` đăng ký lắng nghe sự kiện realtime.
3. **Strategy Pattern (dạng hàm / Formatter đa hình — Behavioral):**
   - Dạng OOP chuẩn: `logging.Formatter` → `JsonLogFormatter` vs `ConsoleLogFormatter` chọn tại runtime (`core/logging.py:99–102`).
   - Dạng Functional Strategy: `recommend_fifo_fefo_allocation(..., strategy="FEFO"|"FIFO")` (`optimization_solvers.py:41`), `forecast_demand_auto()` chọn tự động giữa 3 chiến lược `_fit_ewma`, `_fit_holt_damped`, `_fit_croston_sba` theo lỗi backtest (`inventory_intelligence_solvers.py:443`), `send_email()` chọn kênh `smtp` vs `dev_sink` vs `disabled` (`email_service.py:139`).
4. **Mixin Composition & Decorator / Chain of Middleware (Structural):**
   - ORM Mixins (`UUIDPrimaryKeyMixin`, `CreatedAtMixin`, `TimestampMixin`) tránh lặp cột khóa/thời gian trên 76 bảng.
   - HTTP Middleware (`CORSMiddleware` → `attach_observability_and_security_headers`) + FastAPI `Depends` chain (`get_current_active_user` → `require_permissions` → `enforce_warehouse_scope` → `enforce_maker_checker`).
5. **Singleton / Process-Scoped Shared Registry (Creational — lưu ý không tính là GoF đa hình theo Rubric 4.6):**
   - `ws_manager`, `settings_cache`, `metrics_registry`, `dev_email_sink`, `get_settings()` (`@lru_cache`).
6. **Architectural / Enterprise Patterns:**
   - **Unit of Work + Canonical Lock Ordering** (`AsyncSession` transaction + `lock_stocks_canonical` `SELECT ... FOR UPDATE`).
   - **Outbox & Append-Only Event Ledger** (`NotificationOutbox`, `BatchEvent`, `AuditLog`, `ScanVerification`).

### 8.3. Đánh giá thẳng thắn Ưu điểm & Hạn chế OOP/SOLID (cho Chương 4.4 & Chương 8.2)
- **Ưu điểm:** Kiến trúc phân tầng rõ ràng ở tầng Domain Solvers (100% thuần, test không DB); toàn vẹn dữ liệu ACID cực mạnh (158 FK + 185 Check + 34 Triggers + Canonical Lock); Feature Flags cho phép thu gọn/mở rộng hệ thống không sửa code nghiệp vụ; bảo mật Zero-Trust chuẩn doanh nghiệp.
- **Hạn chế cần thừa nhận trung thực:**
  1. **Functional Services thay vì OOP Service + Repository Interface (chưa đạt DIP thuần túy theo Rubric 4.5):** 15 tệp service đều là hàm module-level gọi trực tiếp SQLAlchemy `AsyncSession`, chưa tách `IRepository` (`Protocol`/`ABC`) và chưa tiêm phụ thuộc qua Constructor Injection.
  2. **Rò rỉ tầng truy cập dữ liệu lên Router:** 5/15 router có truy vấn SQLAlchemy trực tiếp, đặc biệt `intelligence.py` (1.533 dòng) đóng vai trò God Router gom cả Dashboard, 6 Báo cáo, Alerts, Audit, Settings và Optimization.
  3. **Thiếu GoF State/Strategy đa hình ở luồng nghiệp vụ:** Máy trạng thái `InboundOrder`, `OutboundOrder`, `StockTransfer` và điều phối 4 thuật toán trong `optimization_service.py:run_optimization(L339–640)` đang dùng chuỗi `if/elif`, chưa đạt OCP thuần túy khi thêm trạng thái hoặc thuật toán mới.
  4. **Phụ thuộc đồng hồ hệ thống trực tiếp (`date.today()` / `datetime.now(UTC)`) ở tầng Application Services:** Mặc dù lỗi Time-Drift ở dữ liệu mẫu & kiểm thử đã được khắc phục triệt để thông qua `_resolve_seed_clock(reference_utc)` trong `seed_data.py` và bộ lọc cửa sổ 30 ngày trong `test_phase2_streamlining.py` (đạt 97/97 PASS), các hàm dịch vụ (`operations_service.py`, `analytics_etl_service.py`, `warehouse_service.py`, ...) vẫn gọi trực tiếp đồng hồ hệ thống thay vì tiêm `IClock` abstraction.

---

## 9. Kiểm kê Cơ sở dữ liệu, 6 Migrations, 34 Triggers & Dữ liệu Mẫu

### 9.1. Chuỗi 6 Alembic Migrations (`backend/alembic/versions/`)
1. `20261202_01_init_36_tables_and_triggers.py` (1.168 dòng): Khởi tạo 36 bảng lõi `public.*`, toàn bộ Check/Unique/FK và các trigger `updated_at`, `immutable` (`batch_events`, `audit_logs`), đồng nhất phi chuẩn hóa (`warehouse_bins`, `inventory_stocks`, `inventory_adjustments`).
2. `20261205_02_m0_hardening_indexes_triggers_concurrency.py` (586 dòng): Gia cố M0 — bổ sung `no_truncate` trigger, 3 trigger cấm reparent xuyên kho (`warehouse_zones`, `warehouse_racks`, `warehouse_levels`), bảng `idempotency_keys` & `rate_limit_buckets`, cột `scene_sequence`, tối ưu index đồng thời.
3. `20261206_03_m1_barcode_qr_and_cycle_counting.py` (292 dòng): M1 — bảng `scan_verifications` (+2 trigger immutable/no-truncate), `cycle_count_plans`, `cycle_count_sessions`, `cycle_count_lines`, cột `location_qr_token` & `barcode` cho `warehouse_bins`.
4. `20261207_04_m2_intelligence_and_analytics_schema.py` (482 dòng): M2 — tạo schema `analytics` (11 bảng gồm `dim_date` nạp sẵn 4.383 ngày `2024-01-01`–`2035-12-31`, `etl_watermarks`, 6 bảng `fact_*`, 2 bảng `mart_*`, `data_quality_results`) và 3 bảng `public` (`product_warehouse_policies`, `demand_forecasts`, `job_runs`).
5. `20261208_05_m3_procurement_and_workflow_automation.py` (531 dòng): M3 — 7 bảng Procurement (`supplier_products`, `purchase_requisitions*`, `purchase_orders*`, `supplier_scorecards`, `replenishment_suggestions`) và 9 bảng Workflows/SLA/Scheduled Reports.
6. `20261209_06_auth_sessions_recovery_and_scope.py` (166 dòng): M4 Auth — 4 bảng (`user_sessions`, `password_reset_tokens`, `password_history`, `user_warehouses`) và các cột `must_change_password`, `password_changed_at`.

### 9.2. Phân loại 34 PostgreSQL Triggers (đã truy vấn trực tiếp từ `pg_trigger` trên DB sống)
- **22 triggers `*_set_updated_at`** (tự động cập nhật `updated_at` trên 22 bảng có cột `updated_at`).
- **6 triggers bất biến & cấm `TRUNCATE`** (`trg_batch_events_immutable`, `trg_batch_events_no_truncate`, `trg_audit_logs_immutable`, `trg_audit_logs_no_truncate`, `trg_scan_verifications_immutable`, `trg_scan_verifications_no_truncate`).
- **3 triggers bảo toàn phi chuẩn hóa có kiểm soát** (`trg_warehouse_bins_wh_consistency`, `trg_inventory_stocks_consistency`, `trg_inventory_adjustments_consistency`).
- **3 triggers cấm reparent xuyên kho** (`trg_zones_no_cross_wh_reparent`, `trg_racks_no_cross_wh_reparent`, `trg_levels_no_cross_wh_reparent`).

### 9.3. Dữ liệu Mẫu (`backend/scripts/seed_data.py`, mốc động `_resolve_seed_clock(reference_utc)`)
- **Kết quả đo trực tiếp sau migrate + seed sạch trên `wms_test_db`:**
  - **Tổng cộng 5.675 bản ghi** trên **42 bảng có dữ liệu** (không tính `alembic_version`), gồm:
    - **4.383 dòng** trong `analytics.dim_date` (1 bảng `analytics.*`, tạo sẵn bởi migration `20261207_04`).
    - **1.292 dòng** trên **41 bảng `public.*`**, tiêu biểu: `warehouse_bins` (288), `role_permissions` (277), `batch_events` (**119**), `warehouse_levels` (96), `permissions` (86), `product_warehouse_policies` (50), `inventory_stocks` (48), `batches` (36), `products` (25), `supplier_products` (25), `warehouse_racks` (24), `inbound_order_items` (18), `system_settings` (13), `outbound_orders` (12), `outbound_order_items` (12), `sales_orders` (12), `sales_order_items` (12), `quality_inspections` (12), `inbound_orders` (10), `pick_tasks` (10), `warehouse_zones` (8), `users`/`roles`/`user_roles`/`user_sessions`/`refresh_tokens` (7 mỗi bảng), `suppliers`/`product_categories`/`alerts`/`alert_deliveries`/`stock_transfers`/`stock_transfer_items` (6 mỗi bảng), `inventory_adjustments`/`approval_rules` (5), `sla_policies` (4), `audit_logs` (**3**), `batch_recall_impacts` (3), `warehouses`/`batch_recalls`/`optimization_runs`/`optimization_recommendations` (2 mỗi bảng), `user_warehouses` (**0**).
  - *(Ghi chú kiểm toán: Sau khi chạy toàn bộ 97 ca `pytest`, bảng `wms_test_db` tăng thêm đúng 5 dòng bất biến lên **5.680 dòng** — gồm +3 `audit_logs` và +2 `batch_events` — do 2 ca kiểm thử đồng thời mở phiên DB trực tiếp trên `test_engine` ngoài SAVEPOINT rollback).*
- **Hợp đồng đối soát tồn kho tính tay (`test_seed_reconciliation_contract` ĐẠT 100%):**
  - Tổng tồn vật lý (`qty_on_hand`): **18.500** (`WH-HCM-01`: 12.800 + `WH-HN-02`: 5.700).
  - Đang giữ chỗ (`qty_reserved`): **1.450** | Đang cách ly (`qty_quarantined`): **2.600** (1.200 `PENDING_QC` + 650 `QUARANTINED` + 300 `EXPIRED` + 450 `RECALLED`).
  - Khả dụng (`qty_available`): **14.450** (`18.500 - 1.450 - 2.600`).
  - Bảo toàn sổ cái: **Nhập hoàn tất `24.000` − Xuất hoàn tất `5.380` + Điều chỉnh ròng `(-120)` = `18.500`** (sai số = `0`).
  - Tỷ lệ đạt QC: **9 / 12 = 75,00%** (7 `PASS`, 2 `CONDITIONAL_PASS`, 3 `FAIL`).

---

## 10. Kết quả Kiểm thử Thực tế (Chạy trực tiếp ngày 18–19/12/2026)

### 10.1. Bảng tổng hợp kiểm thử tĩnh & tự động

| Hạng mục kiểm thử | Lệnh thực thi | Phạm vi | Kết quả | Ghi chú |
| :--- | :--- | :--- | :---: | :--- |
| Backend Linter | `.venv/bin/ruff check app scripts tests` | Toàn bộ backend | **ĐẠT (0 lỗi)** | All checks passed |
| Backend Typecheck | `.venv/bin/mypy app` | 88 tệp nguồn | **ĐẠT (0 lỗi)** | Success: no issues found |
| Backend Unit Test (không DB) | Nằm trong `.venv/bin/pytest -v` | 16 ca thuần (solvers, exporters, feature flags, security, rate limit) | **16 / 16 ĐẠT** | Chạy không cần DB fixture |
| Backend Integration Test (có DB) | `.venv/bin/pytest -v --tb=short` (tổng 19 tệp, 97 ca, ~47s) | 81 ca tích hợp/đồng thời + E2E API trên `wms_test_db` (gồm 4 ca concurrency/PG-notify mở `test_engine` trực tiếp) | **81 / 81 ĐẠT** (Tổng **97 / 97 ĐẠT**) | **100% PASS** sau khi khắc phục 2 nguyên nhân gốc Time-Drift |
| Frontend Typecheck | `npm run typecheck` (`tsc --noEmit`) | Toàn bộ `frontend/src` & `tests` | **ĐẠT (0 lỗi)** | TypeScript strict |
| Frontend Unit/UI Tests | `npm run test` (`vitest run`) | 11 tệp kiểm thử (~8.5s) | **52 / 52 ĐẠT** | 100% pass |
| Browser E2E (Playwright) | `frontend/e2e/*.spec.ts` (3 tệp, 11 ca) | `auth_recovery_sessions` (4), `lean_wms_streamlined` (2), `smartwms_critical_flows` (5) | **Chưa chạy lại ngày 18–19/12/2026** | `frontend/test-results/.last-run.json` lần chạy trước ghi `"status": "passed", "failedTests": []` |

### 10.2. Lịch sử Phát hiện & Khắc phục 4 ca Integration Test lỗi Time-Drift (93/97 → 97/97 PASS)
Trong lần kiểm chứng ban đầu ngày **18–19/12/2026**, bộ test phát sinh **2 cơ chế Time-Drift riêng biệt** gây 4 ca thất bại; sau khi được người dùng phê duyệt khắc phục ở Giai đoạn A, cả 2 nguyên nhân gốc đã được xử lý triệt để:

- **Nguyên nhân A (đã khắc phục) — Hardcode `T0_DATE = date(2026, 12, 2)` làm 2 lô `RELEASED` quá hạn so với `date.today()` (từng gây 3 ca FAIL):**
  - Trước khi sửa, `LOT-202609-001` (`+12 ngày` → `2026-12-14`) và `LOT-202610-006` (`+15 ngày` → `2026-12-17`) bị quá hạn khi chạy vào `18–19/12/2026`, làm fail `test_m2_elt_backfill_8_dq_checks_and_auto_expire`, `test_e2e_outbound_fefo_short_pick_and_overstock_rejection` và `test_scenario_3_order_fefo_outbound_and_3d_sync`.
  - **Giải pháp thực tế (`backend/scripts/seed_data.py:77–94, 294–303`):** Thay cặp hằng cố định `T0_UTC`/`T0_DATE` bằng hàm `_resolve_seed_clock(reference_utc: datetime | None = None)` tính mốc thời gian động tại thời điểm seed `(datetime.now(UTC).replace(microsecond=0), date.today())` (có hỗ trợ tham số `reference_utc` cho kiểm thử xác định). Toàn bộ hợp đồng đối soát (`18.500 = 24.000 - 5.380 - 120`, QC `9/12 = 75,00%`), phạm vi `analytics.dim_date` (`2024-01-01`–`2035-12-31`) và 24 quy tắc `BR-01`..`BR-24` được bảo toàn 100%.

- **Nguyên nhân B (đã khắc phục) — Truy vấn chọn mẫu `PickTask` trong `test_phase2_streamlining.py` không lọc cửa sổ 30 ngày `since_30d` (từng gây 1 ca FAIL):**
  - Trước khi sửa, `test_phase2_digital_twin_flags_and_pick_velocity_bugfix` (`L195–204`) truy vấn `PickTask` hoàn tất mà không lọc `PickTask.completed_at >= datetime.now(UTC) - timedelta(days=30)` và không `ORDER BY`, nên lấy trúng tác vụ cũ (`40–70 ngày` trước) ngoài cửa sổ trượt 30 ngày của `warehouse_service.py:376`, khiến `assert matched_bin["pick_count_30d"] >= 1` thất bại (`0 >= 1`).
  - **Giải pháp thực tế (`backend/tests/test_phase2_streamlining.py:194–207, 237–250`):** Bổ sung điều kiện lọc `PickTask.completed_at >= datetime.now(UTC) - timedelta(days=30)` và `.order_by(PickTask.completed_at.desc())` khớp đúng định nghĩa `pick_count_30d`, đồng thời bổ sung `task_code="PCK-PICKVEL-001"` bắt buộc (`NOT NULL`) cho nhánh fallback tạo `PickTask` mới (`L238`) và giữ nguyên assertion `matched_bin["pick_count_30d"] >= 1`.

- **Kết quả sau khắc phục:** Toàn bộ **97/97 ca Pytest ĐẠT (100% PASS)**, `ruff check` 0 lỗi, `mypy app` 0 lỗi (88 tệp), `npm run typecheck` 0 lỗi, `npm run test` **52/52 ĐẠT**. Quá trình phát hiện và xử lý lỗi Time-Drift này sẽ được trình bày minh bạch trong Chương 6.1 và Chương 8.2 (đồng thời giữ kiến nghị trừu tượng hóa `IClock` cho tầng Application Services).

---

## 11. Kiểm kê Git, Đóng gói & Công cụ Cục bộ

- **Lịch sử Git:** **Không tồn tại thư mục `.git/`** trong `/home/phanmh/Dự án/BTL LTHDT`. Không thể trích xuất `git log --oneline --no-merges` hay `git shortlog -sn`. Chương 7.2 và Phụ lục C sẽ đặt placeholder `[CẦN BỔ SUNG: ...]` rõ ràng và hướng dẫn lệnh lấy log.
- **Đóng gói & Vận hành:**
  - `docker-compose.yml`: 6 services (`postgres:16-alpine` cổng host `5433`, `db-init` profile `init`, `db-migrate` profile `ops`, `backend` cổng `8000` với `UVICORN_WORKERS=2`, `wms_worker` chạy `python -m app.worker`, `frontend` Nginx cổng `3000`).
  - `Makefile`: 13 target (`migrate`, `seed`, `init-db`, `reset-db`, `test-db`, `lint-backend`, `docker-build`, `docker-init`, `docker-migrate`, `docker-up`, `docker-down`, `docker-logs`, `backup-db`).
  - `scripts/`: `backup_db.sh` (`pg_dump -Fc` + SHA-256), `restore_db.sh`, `verify_backup_restore.sh`.
  - `.github/workflows/ci.yml`: 3 job CI tự động (`backend`, `frontend`, `e2e`).
- **Công cụ cục bộ hiện có trên máy:**
  - **Có sẵn:** `python3`, `node`, `npm`, `docker`, `libreoffice`, `pdftotext`, `pdfinfo`, `git`.
  - **Chưa cài đặt:** `pdflatex`, `xelatex`, `lualatex`, `latexmk`, `plantuml`, `mmdc` (Mermaid CLI), `pandoc`.
  - **Hệ quả cho Bước 2 (đã chốt LaTeX + PlantUML `.puml`):**
    - Dự án **LaTeX (`report/latex/`)** sẽ được sinh đầy đủ (`main.tex` + `chapters/ch01.tex`..`ch08.tex` + phụ lục) để biên dịch thành PDF trên Overleaf hoặc máy có MiKTeX/TeXLive; **không biên dịch được PDF cục bộ** trên máy hiện tại do thiếu `pdflatex`/`xelatex`.
    - Bộ sơ đồ **PlantUML (`report/diagrams/*.puml`)** được xuất chuẩn mã nguồn `.puml` để render qua PlantUML server/CLI hoặc extension IDE do máy hiện tại chưa cài `plantuml`.

---

## 12. Đánh giá Sai khác, Điểm chưa ổn & Nội dung còn thiếu (Gap Audit để lập kế hoạch chỉnh sửa)

Bảng dưới đây tổng hợp đầy đủ các sai khác giữa **tài liệu `docs/` cũ ↔ mã nguồn thực tế ↔ phiếu đánh giá `Checklist_BTL_HTTTQL_v2026.xlsx` ↔ báo cáo mẫu `MI4090_Nhom10`** nhằm giúp người dùng lên kế hoạch chỉnh sửa (hoặc quyết định cách trình bày trung thực ở Bước 2):

| Mức độ | Nhóm vấn đề | Hiện trạng kiểm chứng trực tiếp | Tác động tới Rubric MI4090 / Báo cáo | Gợi ý kế hoạch xử lý |
| :---: | :--- | :--- | :--- | :--- |
| **Đã xử lý** | **4/97 Backend Integration Tests FAIL (Time-Drift)** | **ĐÃ KHẮC PHỤC → 97/97 PASS (100%).** Đã thay mốc tĩnh `2026-12-02` bằng `_resolve_seed_clock(reference_utc)` trong `seed_data.py` và bổ sung lọc `since_30d` trong `test_phase2_streamlining.py` | Đạt tiêu chí **5.3** (`100% PASS`) & **Khóa 4** | Ghi nhận quá trình phát hiện & khắc phục vào Chương 6.1; vẫn giữ kiến nghị tiêm `IClock` cho tầng Application Services tại Chương 8.2 |
| **Cao** | **Thiếu `.git/` trong workspace** | Không có lịch sử commit (`git log` / `git shortlog -sn`) để trích vào Chương 7.2 & Phụ lục C | Chạm **1.4** & **Khóa 3** (Git ≥12 commits / ≥3 tuần) | Xuất `git log --oneline --no-merges` & `git shortlog -sn` từ kho Git gốc trước khi hoàn thiện bản nộp |
| **Cao** | **Thiếu kiến trúc OOP/SOLID thuần túy & GoF State/Strategy đa hình ở Backend** | 15 Service là hàm module-level (0 Service class, 0 `IRepository`/`Protocol` DIP); 5/15 router truy vấn SQL trực tiếp (`intelligence.py` 1.533 dòng); luồng trạng thái dùng chuỗi + `if/elif` | Rủi ro bị soi mạnh ở **Khóa 1**, **Khóa 5**, tiêu chí **4.4–4.6** & bài thi **Live OCP** (Cổng 2 `G_Epistemic`) | Phân tích thẳng thắn ở Chương 4.4 + nhấn mạnh OOP thật ở `AppException`, `logging.Formatter`, Mixins ORM, Domain Solvers & `ConnectionManager`; đề xuất refactor `IRepository` + Strategy/State tại Chương 8.2 |
| **Trung bình** | **Sai lệch giữa `docs/` cũ và code thật** | `docs/` ghi có `react-hook-form`, `zod`, `FefoAllocationStrategy`, `FifoAllocationStrategy`, `StorageCompatibilityPolicy`, `QcService`, `AlertService`, `StockTransferService`, `MixedBatchNotAllowedException`, `OverReceiptNotAllowedException` — **đều không tồn tại trong code** | Vi phạm nguyên tắc 1 (không bịa lớp/thư viện) & bị trừ nặng lỗi *Diagram–Code Drift* (Rubric 4.1, 4.3) | **Tuyệt đối không lấy từ `docs/` cũ**; báo cáo Bước 2 chỉ bám 100% mã nguồn thật đã kiểm kê ở Mục 5–9 |
| **Trung bình** | **Định mức Nhóm 02 sinh viên (đã chốt)** | Nhóm 02 thành viên (Phan Mạnh Hùng `202418908`, Phan Tiến Hưng `202418912`). Tổng cộng có **68 Unit/UI Tests không DB** (16 Backend thuần + 52 Frontend Vitest) và **81 Backend Integration Tests** (vượt ≥8). Riêng Backend chỉ có **16 Unit Tests không DB** (< ngưỡng 18 nếu chấm tách riêng BE) và chưa có bảng phân công chi tiết từng UC / ranh giới Interface TV1↔TV2 | Ảnh hưởng tới mục tiêu định mức Nhóm 02 người & bảng phân công Chương 1.2 / 2.2 | Ghi rõ số liệu 16 BE + 52 FE Vitest ở Chương 6.1 và giữ `[CẦN BỔ SUNG: Bảng phân công chi tiết từng UC giữa 2 thành viên]` cho đến khi nhóm bổ sung |
| **Thấp** | **Chưa gán `user_warehouses` trong dữ liệu seed** | `seed_data.py` chèn `0` dòng `user_warehouses` → cả 7 tài khoản demo mặc định có `has_global_warehouse_scope == True` | Cần giải thích rõ để tránh hiểu nhầm cơ chế phân quyền theo kho bị bỏ qua | Trình bày rõ tại Chương 2.1 & 5.3, kèm dẫn chứng kiểm thử Gate 2 ở `test_auth_recovery_and_sessions.py` |
| **Thấp** | **Thiếu minh chứng vận hành trực quan & công cụ biên dịch cục bộ** | Chưa có ảnh chụp màn hình UI/3D Twin, chưa chạy lại 11 ca Playwright E2E và `docker compose` Clean-Room (≤3 phút) trong phiên này; máy chưa cài `pdflatex`/`xelatex`/`plantuml` | Cần bổ sung vào Chương 6.2, Chương 7.1; cần biên dịch LaTeX/PlantUML trên Overleaf hoặc máy có TeXLive/PlantUML | Giữ placeholder `[CẦN BỔ SUNG: ...]` cho ảnh chụp/log máy sạch và hướng dẫn biên dịch LaTeX/PlantUML trong dự án |

---

## 13. Dàn ý Chi tiết Báo cáo & Danh sách Sơ đồ Dự kiến (Bước 2)

### 13.1. Cấu trúc tệp đã chốt (LaTeX + PlantUML)
- **Dự án LaTeX (`report/latex/`):** `main.tex` (mục lục, danh mục hình, danh mục bảng, lời mở đầu đánh số trang La Mã) + các chương tách riêng trong `report/latex/chapters/`.
- **Thư mục sơ đồ (`report/diagrams/`):**
  1. `01_use_case_overview.puml`: Sơ đồ Use Case tổng thể (7 tác nhân × 6 nhánh `F1.1`–`F1.6`, trọng tâm Lean Core WMS + chú thích Flagged).
  2. `02_system_architecture.puml`: Kiến trúc phân tầng & triển khai (React/Three.js ↔ Nginx ↔ FastAPI Routers/Services/Solvers ↔ PostgreSQL `public`/`analytics` + PG `LISTEN/NOTIFY` + `wms_worker`).
  3. `03_class_overview.puml`: Sơ đồ lớp tổng quan liên kết các cụm miền chính (Core WMS).
  4. `04_class_identity_rbac.puml`: Cụm lớp Định danh, RBAC, Phiên & Phạm vi kho (`identity.py` + `CurrentUser`).
  5. `05_class_master_topology.puml`: Cụm lớp Danh mục & Cấu trúc Kho 4 cấp 3D (`master_topology.py`).
  6. `06_class_batch_inventory_ops.puml`: Cụm lớp Lô, Sổ cái, Nhập–QC–Xuất–Điều chuyển–Kiểm kê (`batch_inventory.py`, `operations.py`, `floor_ops.py`).
  7. `07_class_exceptions_patterns.puml`: Cây kế thừa 12 lớp `AppException`, Mixins ORM, `logging.Formatter` (Strategy), `ConnectionManager` (Observer/Pub-Sub).
  8. `08_seq_inbound_qc_putaway.puml`: Sequence Diagram luồng Nhập kho → Tạo Lô/QR → Kiểm định QC (`alt`: PASS / FAIL / CONDITIONAL / OVERRIDE) → Split Putaway (`loop` kiểm tải 3 cấp + `opt` Auto-Full + WS Broadcast).
  9. `09_seq_outbound_fefo_pick.puml`: Sequence Diagram luồng Xuất kho FEFO/FIFO (`lock_stocks_canonical`, `alt` đủ/thiếu tồn, `loop` Pick Task `opt` Short-Pick, Dispatch + đồng bộ 3D Twin).
  10. `10_seq_batch_recall_2step.puml`: Sequence Diagram Thu hồi lô 2 bước (Immediate Hold → Maker-Checker Approve → Impact Graph → Critical Alert + 3D Crimson Highlight).
  11. `11_state_batch_and_orders.puml`: State Machine vòng đời `Batch` (6 trạng thái) & `OutboundOrder` / `StockTransfer` kèm Guard.

### 13.2. Dàn ý chi tiết từng Chương & Phụ lục (bám sát báo cáo mẫu)
- **Trang bìa:** Đại học Bách khoa Hà Nội – Khoa Toán – Tin; Học phần Lập trình hướng đối tượng (MI4090); GVHD: Trần Ngọc Thăng; Nhóm 02 sinh viên: Phan Mạnh Hùng (`202418908`), Phan Tiến Hưng (`202418912`); giữ `[CẦN BỔ SUNG: Mã lớp / Mã nhóm]`.
- **Mục lục, Danh mục hình (11 hình + ảnh màn hình placeholder), Danh mục bảng (~15 bảng), Lời mở đầu** (đánh số La Mã `i`, `ii`, `iii`).
- **Chương 1. Giới thiệu bài tập lớn**
  - `1.1` Bối cảnh quản lý kho, truy xuất lô hàng & mục tiêu 3D Digital Twin (`BO-01`..`BO-06`).
  - `1.2` Phạm vi (Lean Core vs Full Enterprise qua 7 Feature Flags), ngăn xếp công nghệ thực tế & Bảng 1 phân công công việc (`[CẦN BỔ SUNG]`).
- **Chương 2. Phân tích yêu cầu**
  - `2.1` 7 Tác nhân RBAC, ma trận 86 quyền (`MOD-01`..`MOD-18`, 277 ánh xạ) & cơ chế Warehouse Scope.
  - `2.2` Ca sử dụng (`UC-01`..`UC-28`), Bảng 2 ánh xạ UC → Thành viên → Endpoint/Service, Hình 1 Sơ đồ Use Case tổng thể, mô tả chi tiết các UC cốt lõi, Bảng 3 đối chiếu 24 Quy tắc nghiệp vụ (`BR-01`..`BR-24`) với vị trí kiểm tra thực tế trong code & PostgreSQL.
- **Chương 3. Thiết kế hướng đối tượng**
  - `3.1` Kiến trúc 4 tầng (API / Application Functional Services / Domain Solvers & Exceptions / Infrastructure DB-WS-Exporters) + thiết kế lưu trữ 76 bảng (65 `public` + 11 `analytics`), 34 triggers, 6 migrations (Hình 2).
  - `3.2` Thực thể, thuộc tính trọng yếu và sơ đồ lớp tổng thể + tách 3 cụm nghiệp vụ (Hình 3–6).
  - `3.3` Phân tích quan hệ giữa các lớp (Kết tập, Hợp thành, Kế thừa/Mixin, Đa-đa có thuộc tính như `RolePermission`, `UserRole`, `InventoryStock(bin,batch)`, `InboundOrderItem`, bội số và `ON DELETE RESTRICT`).
  - `3.4` Sơ đồ tuần tự (`opt`/`alt`/`loop`) cho 3 luồng giao dịch đa bảng cốt lõi & Sơ đồ trạng thái vòng đời lô/chứng từ (Hình 8–11).
- **Chương 4. Nguyên lý OOP và mẫu thiết kế**
  - `4.1` Bốn đặc trưng OOP (Đóng gói, Trừu tượng hóa, Kế thừa, Đa hình) với trích đoạn mã nguồn thật ghi rõ `"Đường dẫn/file, tên lớp/phương thức"`.
  - `4.2` Thiết kế cơ sở (Phase 1–3: 36 bảng lõi, Lean Core WMS) và các điểm mở rộng (M0–M4: 76 bảng, 7 Feature Flags, Barcode/Cycle Count, Analytics/BI, Procurement/Workflows, Dual-mode Auth Recovery) — Bảng 4 so sánh 1.0 vs mở rộng.
  - `4.3` Các mẫu thiết kế thực tế trong repo (Application/Dependency Factory, Observer/Pub-Sub `ConnectionManager`, Strategy `logging.Formatter` & Solver dispatch, Mixin Composition, Unit of Work + Canonical Lock) kèm sơ đồ lớp (Hình 7).
  - `4.4` Đánh giá thiết kế khách quan: ưu điểm (ACID, 3D real-time, domain solvers thuần) và 4 hạn chế mở rộng thực tế (Functional Services chưa DIP/IRepository, 5 router truy vấn SQL trực tiếp / God Router `intelligence.py`, thiếu GoF State/Strategy đa hình cho đơn hàng, chưa tiêm `IClock`).
- **Chương 5. Cài đặt các chức năng chính**
  - `5.1` Luồng tích hợp cốt lõi đa phân hệ (Nhập → QC → Putaway → Tồn kho → WebSocket 3D Digital Twin; Xuất FEFO → Pick Task → Dispatch → Báo cáo/Audit).
  - `5.2` Luồng xử lý tiêu biểu theo từng UC chính kèm trích đoạn mã nguồn thật (`lock_stocks_canonical`, `validate_bin_putaway`, `allocate_outbound_order`, `initiate_batch_recall`, `enforce_maker_checker`, `InstancedBinsMesh`).
  - `5.3` Xử lý ngoại lệ tập trung (`core/exceptions.py`), validate 2 lớp (chỉ rõ thực tế FE tự validate + BE Pydantic v2), cấu hình động (`Settings`, `SettingsTTLCache`) và cơ chế hoàn tác/rollback giao dịch ACID.
- **Chương 6. Kiểm thử và đánh giá**
  - `6.1` Phương pháp & Kết quả kiểm thử thực tế (Bảng 5 tổng hợp `ruff`, `mypy`, `pytest` **97/97 PASS**, `tsc`, Vitest **52/52 PASS**, Playwright 11 ca; ghi nhận quá trình phát hiện & khắc phục 4 ca Time-Drift đạt 100% PASS; Bảng 6 các ca kiểm thử tiêu biểu Unit/Integration/Security/Concurrency).
  - `6.2` Kịch bản trình diễn end-to-end (Bảng 7 các bước thao tác đa vai trò từ Đăng nhập → Nhập/QC/Putaway → 3D Twin → Xuất FEFO → Thu hồi lô → Báo cáo Excel/PDF + `[CẦN BỔ SUNG: Ảnh chụp / Log]`).
- **Chương 7. Đóng gói và phối hợp nhóm**
  - `7.1` Đóng gói Docker Compose 6 dịch vụ, Controlled Migration + Advisory Lock, Backup/Restore SHA-256, CI GitHub Actions & Bảng 8 môi trường chạy (`[CẦN BỔ SUNG: Cấu hình & kết quả máy sạch]`).
  - `7.2` Quản lý mã nguồn & phối hợp nhóm (`[CẦN BỔ SUNG: Dữ liệu từ kho Git gốc vì workspace không chứa .git/]`).
- **Chương 8. Kết luận và hướng phát triển**
  - `8.1` Kết quả đạt được (đối chiếu mục tiêu `BO-01`..`BO-06` và số liệu kiểm chứng).
  - `8.2` Giới hạn hiện tại (Time-Drift thiếu `IClock`, 5 router gọi SQL trực tiếp, chưa tách `IRepository`/GoF State-Strategy đa hình, thiếu Zod ở FE, chưa gán `user_warehouses` trong seed) & hướng phát triển cụ thể.
- **Tài liệu tham khảo:** Chỉ liệt kê tài liệu chính thức của các framework/thư viện dự án thực sự dùng (FastAPI, SQLAlchemy 2.0, PostgreSQL 16, Alembic, Pydantic v2, Argon2/OWASP, React 18, TypeScript, TanStack Query, Three.js / React Three Fiber, ReportLab, OpenPyXL, Pytest, Vitest, Playwright).
- **Phụ lục A:** Hướng dẫn chạy chương trình (Cách 1: Docker Compose Clean-Room; Cách 2: Local Dev Backend + Frontend; Cách 3: Chạy bộ kiểm thử & kiểm tra nhanh).
- **Phụ lục B:** Một số mã nguồn tiêu biểu (chia 3 tiểu mục: Cây ngoại lệ & OOP/Mixin; Mẫu thiết kế Observer/Factory/Strategy; Tích hợp ACID Lock + Putaway + FEFO Allocation).
- **Phụ lục C:** Lịch sử commit (`[CẦN BỔ SUNG: Chạy git log --oneline --no-merges trên repo gốc]`).
- **Phụ lục D:** Liên kết mã nguồn (`[CẦN BỔ SUNG: URL repository & thẻ phát hành]`).

---

## 14. Tổng hợp Quyết định đã chốt cho Bước 2 (Giai đoạn B)

Người dùng đã duyệt Bước 1 và chốt toàn bộ cấu hình triển khai Bước 2:
1. **Định dạng báo cáo:** **LaTeX** (`report/latex/main.tex` + `report/latex/chapters/`).
2. **Định dạng sơ đồ:** **PlantUML (`.puml`)** trong `report/diagrams/`.
3. **Phạm vi trình bày:** Trọng tâm **Lean Core WMS** (đẩy 4 phân hệ Flagged `FEATURE_PROCUREMENT`, `FEATURE_SALES_ORDERS`, `FEATURE_WORKFLOWS`, `FEATURE_INTELLIGENCE` cùng các cờ 3D/Opt nâng cao vào **Mục 4.2 Điểm mở rộng**).
4. **Thông tin hành chính:** Đại học Bách khoa Hà Nội – Khoa Toán – Tin; Học phần Lập trình hướng đối tượng (MI4090); GVHD: **Trần Ngọc Thăng**; **Nhóm 02 sinh viên**: **Phan Mạnh Hùng** (`202418908`) & **Phan Tiến Hưng** (`202418912`). Giữ `[CẦN BỔ SUNG: ...]` cho Mã lớp/Mã nhóm, bảng phân công chi tiết từng UC giữa 2 thành viên, lịch sử Git, URL repo, cấu hình máy clean-room, ảnh chụp màn hình.
5. **Trạng thái Giai đoạn A:** Hoàn tất khắc phục 2 nguyên nhân gốc Time-Drift (`seed_data.py` & `test_phase2_streamlining.py`), xác minh xanh **100%**: `ruff` 0 lỗi, `mypy` 0 lỗi, **Pytest 97/97 PASSED**, `tsc --noEmit` 0 lỗi, **Vitest 52/52 PASSED**. Sẵn sàng chuyển sang Giai đoạn B.
