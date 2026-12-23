# HƯỚNG DẪN TRIỂN KHAI HỆ THỐNG (DEPLOYMENT GUIDE)

**Hệ thống:** Smart Warehouse Management & Batch Traceability System with 3D Digital Twin
**Kiến trúc Đóng gói:** Multi-Container Docker Compose (`postgres` + `db-init`/`db-migrate` + `backend` + `frontend`)

---

## 1. Yêu cầu Hệ thống & Cổng Mạng

| Thành phần | Phiên bản Khuyến nghị | Tài nguyên Tối thiểu | Cổng Mặc định |
| :--- | :--- | :--- | :---: |
| **Docker Engine** | ≥ 24.0 + Compose v2 (`docker compose`) | 2 vCPU, 4 GB RAM, 10 GB Disk | — |
| **PostgreSQL Container** | `postgres:16-alpine` | 1 vCPU, 1 GB RAM | Container `5432` → Host `${POSTGRES_DOCKER_PORT:-5433}` |
| **Backend Container** | Python 3.12 + FastAPI + Uvicorn | 1 vCPU, 512 MB RAM | Container `8000` → Host `${BACKEND_PORT:-8000}` |
| **Frontend Container** | Nginx 1.27 Alpine + Vite SPA | 0.5 vCPU, 128 MB RAM | Container `80` → Host `${FRONTEND_PORT:-3000}` |

> **Lưu ý về cổng 5433:** `docker-compose.yml` ánh xạ PostgreSQL ra cổng host mặc định `5433` (thay vì `5432`) để tránh xung đột với PostgreSQL cài sẵn trên máy chủ, trong khi nội bộ mạng Docker `wms_net` vẫn giao tiếp chuẩn qua `postgres:5432`.

---

## 2. Danh mục Biến Môi trường (Environment Variables)

Khởi tạo cấu hình từ mẫu chuẩn:
```bash
cp .env.example .env
```

| Biến | Bắt buộc Prod | Giá trị Mẫu / Mặc định | Mô tả & Ràng buộc An toàn |
| :--- | :---: | :--- | :--- |
| `DOCKER_APP_ENV` | Có | `production` | Chế độ runtime trong Docker (`production` kích hoạt fail-fast validation) |
| `DOCKER_APP_DEBUG` | Có | `false` | **Bắt buộc `false`** trong production (khởi động thất bại nếu `true`) |
| `ENABLE_API_DOCS` | Tùy chọn | `false` | Tắt `/docs`, `/redoc`, `/openapi.json` trên môi trường production |
| `LOG_LEVEL` | Có | `INFO` | Mức log (`INFO`, `WARNING`, `ERROR`) |
| `LOG_FORMAT` | Có | `json` | Định dạng log (`json` cho container/ELK, `console` cho local dev) |
| `AUTO_MIGRATE` | Có | `false` | Luôn giữ `false`; migration chỉ chạy qua job kiểm soát `db-migrate`/`db-init` |
| `CORS_ORIGINS` | Có | `https://wms.company.vn` | Danh sách origin hợp lệ phân tách bằng dấu phẩy; **cấm tuyệt đối `*`** |
| `POSTGRES_USER` | Có | `wms_user` | Tên đăng nhập PostgreSQL |
| `POSTGRES_PASSWORD` | Có | *(Tự sinh mạnh)* | Mật khẩu DB mạnh; **không commit vào Git** |
| `POSTGRES_DB` | Có | `wms_db` | Tên cơ sở dữ liệu chính |
| `JWT_SECRET_KEY` | Có | *(≥ 32 ký tự ngẫu nhiên)* | Khóa ký JWT; Backend từ chối khởi động nếu chứa `change-me` hoặc `< 32` ký tự |
| `QR_HMAC_SECRET` | Có | *(≥ 16 ký tự ngẫu nhiên)* | Khóa HMAC ký mã QR truy xuất nguồn gốc |
| `UVICORN_WORKERS` | Tùy chọn | `2` | Số worker Uvicorn (khuyến nghị `2` – `min(4, CPU*2)`) |
| `FRONTEND_PORT` | Tùy chọn | `3000` | Cổng public của Nginx Frontend |

Sinh nhanh các khóa bí mật đạt chuẩn Production trên Linux/macOS:
```bash
openssl rand -hex 32   # Dùng cho JWT_SECRET_KEY
openssl rand -hex 24   # Dùng cho QR_HMAC_SECRET
openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 24  # Dùng cho POSTGRES_PASSWORD
```

---

## 3. Quy trình Triển khai Chuẩn Production (Step-by-Step)

### Bước 1: Chuẩn bị tệp `.env` an toàn
Chỉnh sửa `.env` với giá trị Production thực tế (`DOCKER_APP_ENV=production`, `DOCKER_APP_DEBUG=false`, `CORS_ORIGINS` chính xác domain/IP truy cập, các khóa bí mật vừa sinh bằng `openssl rand`).

### Bước 2: Build Image và Khởi động PostgreSQL
```bash
docker compose build
docker compose up -d postgres
```
Chờ container `wms_postgres` đạt trạng thái `(healthy)`:
```bash
docker compose ps
```

### Bước 3: Chạy Khởi tạo / Migration Có Kiểm soát (Controlled Migration)
Hệ thống **không bao giờ tự động chạy DDL migration** trong quá trình API khởi động để tránh race condition giữa các worker. Thay vào đó, hãy chạy job một lần có **PostgreSQL Advisory Lock (`84290123`)**:

- **Lần cài đặt đầu tiên (Migration + Seed dữ liệu mẫu 288 Bins / 36 Batches / 7 Roles):**
  ```bash
  docker compose --profile init run --rm db-init
  ```
- **Khi nâng cấp phiên bản mới trên Production đã có dữ liệu (chỉ Migration, KHÔNG seed lại):**
  1. Backup DB trước: `./scripts/backup_db.sh --docker`
  2. Chạy migration:
     ```bash
     docker compose --profile ops run --rm db-migrate
     ```

### Bước 4: Khởi động Backend & Frontend
```bash
docker compose up -d backend frontend
```

Kiểm tra trạng thái sức khỏe toàn bộ stack:
```bash
docker compose ps
curl -fsS http://localhost:${FRONTEND_PORT:-3000}/nginx-health
curl -fsS http://localhost:${FRONTEND_PORT:-3000}/api/v1/health
```

---

## 4. Cấu hình Production Build, Logging, Health Checks & TLS

### 4.1. Multi-stage Production Build
- **Backend (`backend/Dockerfile`):** Tách stage build (`python:3.12-slim` + `/opt/venv`) và runtime tối giản chạy dưới non-root user `wmsuser` (UID `10001`), tích hợp `fonts-dejavu-core` cho xuất PDF, loại bỏ mã test và `.env` thông qua `.dockerignore`.
- **Frontend (`frontend/Dockerfile`):** Stage 1 (`node:22-alpine`) biên dịch `tsc --noEmit && vite build` (tắt sourcemap, tách `vendor-react`, `vendor-three-core`, `vendor-three-r3f`, `vendor-charts`). Stage 2 (`nginx:1.27-alpine`) chỉ chứa file tĩnh `dist/` và cấu hình reverse proxy `nginx.conf` cho `/api/` và WebSocket `/ws/`.

### 4.2. Structured Logging & Chống Rò rỉ Bí mật
- Khi `LOG_FORMAT=json`, mọi request HTTP và log ứng dụng được xuất ra `stdout` dạng JSON 1 dòng chứa: `timestamp`, `level`, `logger`, `message`, `request_id`, `method`, `path`, `status_code`, `duration_ms`.
- Bộ lọc `SensitiveDataFilter` tự động che (`[REDACTED]`) token `Bearer ...` và tham số `password`/`secret`/`token` nếu vô tình xuất hiện trong log.
- Theo dõi log trực tiếp:
  ```bash
  docker compose logs -f --tail=100 backend frontend postgres
  ```

### 4.3. Health Checks & Graceful Shutdown
- **Liveness Probe:** `GET /api/v1/health/live` → `200 OK` (`{"status": "alive"}`, không truy vấn DB).
- **Readiness Probe:** `GET /api/v1/health` → Kiểm tra `SELECT 1` trên PostgreSQL; trả `200 OK` hoặc `503 Service Unavailable`.
- **Nginx Probe:** `GET /nginx-health` → `200 ok`.
- **Graceful Shutdown:** Container `backend` thiết lập `stop_grace_period: 30s` và FastAPI `lifespan` tự động gọi `await engine.dispose()` để đóng sạch pool kết nối DB khi dừng container.

### 4.4. Triển khai HTTPS / TLS Phía Trước (Reverse Proxy)
Trên môi trường Internet công cộng, đặt Nginx/Caddy/Traefik có chứng chỉ TLS (Let's Encrypt) đứng trước cổng Frontend (`3000`) và cập nhật `CORS_ORIGINS=https://wms.yourdomain.com`:
- Truyền header `Upgrade` & `Connection "upgrade"` cho `/ws/` để WebSocket `wss://` hoạt động ổn định cho 3D Digital Twin và Alert theo thời gian thực.

---

## 5. Danh mục Kiểm tra An toàn Trước khi Go-Live (Pre-Flight Security Checklist)

- [ ] `.env` nằm ngoài Git (`git status` không theo dõi `.env`, chỉ theo dõi `.env.example`).
- [ ] `DOCKER_APP_ENV=production` và `DOCKER_APP_DEBUG=false`.
- [ ] `JWT_SECRET_KEY` (≥ 32 ký tự), `QR_HMAC_SECRET` (≥ 16 ký tự) và `POSTGRES_PASSWORD` đã thay mới hoàn toàn bằng chuỗi ngẫu nhiên.
- [ ] `CORS_ORIGINS` chỉ liệt kê đúng domain/cổng thực tế, không dùng `*`.
- [ ] `ENABLE_API_DOCS=false` trên Production để ẩn Swagger `/docs` và `/openapi.json`.
- [ ] Đã kiểm tra backup & restore thử nghiệm theo [BACKUP_AND_RESTORE.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/BACKUP_AND_RESTORE.md).

---

## 6. Xử lý Sự cố Thường Gặp (Troubleshooting)

| Triệu chứng | Nguyên nhân | Cách khắc phục |
| :--- | :--- | :--- |
| Backend thoát ngay khi khởi động kèm lỗi `Database is reachable but uninitialized` | Chưa chạy Alembic migration trên volume DB mới | Chạy `docker compose --profile init run --rm db-init` (hoặc `db-migrate` nếu chỉ nâng cấp schema). |
| Backend báo `ValidationError: JWT_SECRET_KEY must be >= 32 chars...` | Dùng placeholder trong `.env` khi bật `APP_ENV=production` | Sinh khóa mới bằng `openssl rand -hex 32`, cập nhật `.env` rồi `docker compose up -d backend`. |
| Trình duyệt bị chặn CORS khi gọi API | Domain truy cập khác với danh sách `CORS_ORIGINS` | Thêm đúng `http(s)://domain:port` vào `CORS_ORIGINS` và khởi động lại `backend`. |
| Cổng `5432` hoặc `3000` đã được dịch vụ khác chiếm | Xung đột port trên máy host | Đổi `POSTGRES_DOCKER_PORT=5434` hoặc `FRONTEND_PORT=3080` trong `.env`. |

