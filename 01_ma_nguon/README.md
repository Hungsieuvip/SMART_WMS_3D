# Smart Warehouse Management & Batch Traceability System with 3D Digital Twin

Hệ thống **Quản lý Kho Hàng Thông minh, Truy xuất Nguồn gốc Theo Lô & Bản sao số 3D (3D Digital Twin)** đạt chuẩn doanh nghiệp, tích hợp kiểm soát đồng thời ACID (`SELECT ... FOR UPDATE`), truy xuất lịch sử bất biến (`Append-only Ledger + PostgreSQL Triggers`), 6 thuật toán tối ưu hóa tất định và mô phỏng kho 3D thời gian thực bằng Three.js / React Three Fiber.

---

## 1. Ngăn xếp Công nghệ (Tech Stack)

- **Backend:** Python 3.12 · FastAPI · SQLAlchemy 2.0 (AsyncPG) · Pydantic v2 · Alembic (`20261209_06`) · Argon2id + HttpOnly Cookie/JWT Rotation + Password Recovery + Structured JSON Logging
- **Database:** PostgreSQL 16/18 (65 bảng `public` + 11 bảng `analytics`, PL/pgSQL Append-Only Triggers, Advisory Locks)
- **Frontend & 3D:** React 18 · TypeScript (Strict) · Vite · Tailwind CSS · TanStack Query · Recharts · Three.js (`InstancedMesh`) · React Three Fiber & Drei
- **Infrastructure:** Multi-stage Docker · Nginx Reverse Proxy (REST + WebSocket `/ws/`) · Automated `pg_dump`/`pg_restore` scripts

---

## 2. Khởi chạy Nhanh từ Đầu bằng Docker Compose (Khuyến nghị)

Quy trình khởi chạy từ môi trường sạch (*Clean-Room Setup*), mất dưới 3 phút:

### Bước 1: Tạo tệp cấu hình `.env` từ mẫu
```bash
cp .env.example .env
```
Sinh các khóa bí mật an toàn và cập nhật vào `.env` (thay thế các giá trị `change-me-...` cho `POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, `QR_HMAC_SECRET`):
```bash
openssl rand -hex 32   # dán vào JWT_SECRET_KEY
openssl rand -hex 24   # dán vào QR_HMAC_SECRET
```
> **Lưu ý:** Backend tự động từ chối khởi động ở chế độ Production (`DOCKER_APP_ENV=production`) nếu `DOCKER_APP_DEBUG=true`, dùng secret mặc định `change-me...` hoặc mở `CORS_ORIGINS=*`.

### Bước 2: Build Image & Khởi động PostgreSQL
```bash
docker compose build
docker compose up -d postgres
```

### Bước 3: Khởi tạo Schema & Dữ liệu Mẫu Có Kiểm soát (Controlled Init)
*(API server không tự động chạy migration khi khởi động để tránh race condition; chạy lệnh init một lần với PostgreSQL Advisory Lock)*:
```bash
docker compose --profile init run --rm db-init
```
Lệnh trên sẽ:
1. Chạy `alembic upgrade head` (tạo đủ 65 bảng `public` + 11 bảng `analytics` & Triggers).
2. Nạp dữ liệu mẫu chuẩn xác (`seed_data.py`: 2 Kho `WH-HCM-01`/`WH-HN-02`, 288 Bins, 36 Lô, 7 vai trò RBAC, 86 quyền, đối soát tồn kho chuẩn `18,500`).

### Bước 4: Khởi động Backend & Frontend
```bash
docker compose up -d backend frontend
```
Kiểm tra trạng thái các container và mở ứng dụng:
- **Giao diện Web & 3D Digital Twin:** `http://localhost:3000` (hoặc cổng `FRONTEND_PORT`)
- **Health Check:** `http://localhost:3000/api/v1/health`
- **Tài khoản demo (mật khẩu `Password123!`):** `admin_sys`, `mgr_kho`, `ctrl_tonkho`, `staff_nhap`, `staff_xuat`, `qc_vien`, `auditor_xem`.

---

## 3. Khởi chạy Môi trường Phát triển Cục bộ (Local Development)

Phù hợp cho phát triển và chạy toàn bộ bộ kiểm thử tự động:

### 3.1. Cơ sở dữ liệu PostgreSQL
Đảm bảo PostgreSQL đang chạy trên `localhost:5432`, có DB `wms_db` và `wms_test_db` thuộc user `wms_user` (xem `.env`), sau đó chạy:
```bash
make init-db
# Hoặc thủ công:
# cd backend && .venv/bin/python -m scripts.migrate_controlled --seed
```

### 3.2. Backend API (Dev Mode có Swagger `/docs`)
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- Swagger UI: `http://127.0.0.1:8000/docs`

### 3.3. Frontend Vite Dev Server
```bash
cd frontend
npm ci
npm run dev
```
- Trình duyệt: `http://localhost:5173` (tự động proxy `/api/*` và `/ws/*` tới `127.0.0.1:8000`).

---

## 4. Chạy Kiểm thử Tự động (QA & Regression Suite)

```bash
# Backend Linter, Type Check & Full Pytest (Unit, Integration, E2E Scenarios, Race Condition, Security)
cd backend
.venv/bin/ruff check app scripts tests
.venv/bin/mypy app
.venv/bin/pytest -v

# Frontend TypeScript Strict Check, Vitest Unit Tests & Production Build
cd frontend
npm run typecheck
npm run test
npm run build

# Playwright Chromium E2E (khi backend + frontend dev server đang chạy)
cd frontend
npx playwright test
```

---

## 5. Vận hành Backup, Restore & Migration

- **Sao lưu DB (tạo `.dump` + kiểm tra `.sha256`):**
  ```bash
  ./scripts/backup_db.sh
  ```
- **Phục hồi DB:**
  ```bash
  ./scripts/restore_db.sh backups/wms_wms_db_<timestamp>.dump --yes
  ```
- **Nâng cấp Schema khi cập nhật code mới (không seed đè):**
  ```bash
  docker compose --profile ops run --rm db-migrate
  ```

---

## 6. Thư mục Tài liệu Đầy đủ (`docs/`)

| Tài liệu | Nội dung |
| :--- | :--- |
| [AUTHENTICATION_ARCHITECTURE.md](docs/AUTHENTICATION_ARCHITECTURE.md) | Kiến trúc Xác thực Dual-Mode HttpOnly Cookie + JWT, Refresh Rotation, `user_sessions`, Remember Me, Khôi phục Mật khẩu & Warehouse Scope |
| [SECURITY_REQUIREMENTS.md](docs/SECURITY_REQUIREMENTS.md) | Mô hình Đe dọa, Chính sách Argon2id & Mật khẩu, Cookie Flags, Rate Limiting, Chống Enumeration, Redaction & Biến môi trường |
| [SECURITY_TEST_PLAN.md](docs/SECURITY_TEST_PLAN.md) | Ma trận Kiểm thử Bảo mật, SMTP / Dev Email Sink, Backend Pytest, Vitest & Playwright E2E |
| [USER_GUIDE.md](docs/USER_GUIDE.md) | Hướng dẫn Đăng nhập, Remember Me, Quên/Đặt lại mật khẩu, Đổi mật khẩu bắt buộc, Quản lý Phiên & Quản trị Bảo mật |
| [USER_MANUAL.md](docs/USER_MANUAL.md) | Hướng dẫn sử dụng nghiệp vụ kho cho cả 7 vai trò & tương tác 3D Digital Twin |
| [API_SPECIFICATION.md](docs/API_SPECIFICATION.md) | Đặc tả giao tiếp RESTful JSON Envelopes, Error Codes, Auth/Recovery/Session/Scope Endpoints & WebSocket |
| [API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Danh mục chi tiết các nhóm REST API + WebSocket Channels + Ví dụ cURL |
| [DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) & [ERD.md](docs/ERD.md) | Thiết kế 65 bảng `public` + 11 bảng `analytics` PostgreSQL (đến `20261209_06`), Ràng buộc & Sơ đồ Thực thể Kết hợp |
| [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | Hướng dẫn triển khai Production Docker Compose, CORS, Logging, Healthcheck, TLS |
| [BACKUP_AND_RESTORE.md](docs/BACKUP_AND_RESTORE.md) | Quy trình Backup/Restore PostgreSQL an toàn với Append-only Triggers |
| [TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md) | Kiến trúc Clean Architecture, khóa đồng thời `FOR UPDATE`, bảo mật & WebGL 3D |
| [OPTIMIZATION_ALGORITHMS.md](docs/OPTIMIZATION_ALGORITHMS.md) | Phân tích toán học, độ phức tạp & benchmark 6 thuật toán tối ưu Phase 7 |
| [QA_TEST_REPORT.md](docs/QA_TEST_REPORT.md) | Báo cáo kiểm thử E2E Phase 8 |

