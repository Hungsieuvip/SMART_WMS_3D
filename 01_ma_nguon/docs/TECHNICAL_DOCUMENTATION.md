# TÀI LIỆU KỸ THUẬT HỆ THỐNG (TECHNICAL DOCUMENTATION)

**Hệ thống:** Smart Warehouse Management & Batch Traceability System with 3D Digital Twin
**Ngăn xếp Công nghệ:** Python 3.12 · FastAPI · SQLAlchemy 2.0 (Async) · PostgreSQL 16/18 · Alembic · React 18 · TypeScript (Strict) · Vite · Tailwind CSS · Three.js / React Three Fiber · Recharts

---

## 1. Tổng quan Kiến trúc Hệ thống

Hệ thống được thiết kế theo chuẩn **Clean Architecture 4 tầng** kết hợp **Modular Monolith** (19 phân hệ nghiệp vụ Backend, 20 trang Frontend) và **Event-Driven Real-time Sync** cho Bản sao số 3D:

```
┌──────────────────────────────────────────────────────────────────────┐
│                   Frontend SPA (React 18 + TS + Three.js)            │
│   20 Pages · TanStack Query · RBAC Guards · InstancedMesh 3D Twin   │
└─────────────────────────┬───────────────────────▲────────────────────┘
                          │ REST (/api/v1/*)      │ WebSocket (/ws/*)
┌─────────────────────────▼───────────────────────┴────────────────────┐
│               Nginx Reverse Proxy (Production Container)             │
└─────────────────────────┬───────────────────────▲────────────────────┘
                          │                       │
┌─────────────────────────▼───────────────────────┴────────────────────┐
│  1. API Layer       (backend/app/api/v1/routers, api/ws.py, schemas) │
│  2. Application Layer (backend/app/application/services/*)           │
│  3. Domain Layer    (exceptions.py, solvers/optimization_solvers.py) │
│  4. Infrastructure  (db/models/* 36 tables, security/*, exporters)   │
└─────────────────────────┬────────────────────────────────────────────┘
                          │ Asyncpg Pool + Explicit Row Locks (FOR UPDATE)
┌─────────────────────────▼────────────────────────────────────────────┐
│           PostgreSQL (36 Tables · 5 Triggers · Advisory Locks)       │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 2. Thiết kế Backend & Các Cơ chế Bảo vệ Cốt lõi

### 2.1. Cấu trúc Mã nguồn Backend (`backend/`)
- `app/core/config.py`: `Pydantic Settings` đọc `.env` tập trung, kèm `@model_validator` từ chối khởi động Production nếu `APP_DEBUG=true`, `CORS_ORIGINS` chứa `*` hoặc dùng secret mặc định.
- `app/core/logging.py`: Ghi log JSON có cấu trúc (`request_id`, `duration_ms`, `status_code`) và `SensitiveDataFilter` che token/password.
- `app/core/exceptions.py`: Chuẩn hóa mọi ngoại lệ nghiệp vụ kế thừa `AppException` sang JSON Error Envelope (`success: false`, `error.code`, `error.message`, `details`, `meta.request_id`).
- `app/domain/solvers/optimization_solvers.py`: 6 bộ giải tối ưu tất định thuần Python (không phụ thuộc DB/FastAPI): `solve_fifo_fefo_recommendation`, `solve_slotting_optimization`, `solve_picking_path_optimization`, `solve_inventory_demand_forecasting`, `solve_replenishment_recommendation`, `solve_batch_recall_analysis`.
- `app/application/services/`: Các dịch vụ nghiệp vụ đóng gói giao dịch ACID (`auth_service.py`, `user_rbac_service.py`, `master_service.py`, `warehouse_service.py`, `batch_inventory_service.py`, `operations_service.py`, `intelligence_service.py`, `optimization_service.py`).
- `app/infrastructure/db/models/`: 36 ORM model SQLAlchemy 2.0 phân chia rõ ràng theo miền nghiệp vụ.
- `app/infrastructure/exporters.py`: Xuất Excel `.xlsx` (chống Formula Injection OWASP `=`, `+`, `-`, `@`) và PDF (`ReportLab`).

### 2.2. Kiểm soát Đồng thời & Toàn vẹn Giao dịch (ACID & Zero Overselling)
Mọi giao dịch thay đổi tồn kho (`Inbound Putaway`, `Outbound Allocate/Pick/Dispatch`, `Stock Transfer`, `Inventory Adjustment`, `QC Inspection`, `Batch Recall`) đều thực thi qua các nguyên tắc:
1. **Mô hình Tồn kho 4 Thành phần (`BR-01`):** `qty_available = qty_on_hand - qty_reserved - qty_quarantined >= 0` (được bảo vệ đồng thời tại tầng Domain Service và PostgreSQL `CHECK` constraints).
2. **Thứ tự Khóa Chuẩn Chống Deadlock (`BR-02`):** Hàm `lock_stocks_canonical()` sắp xếp khóa `(bin_id ASC, batch_id ASC)` trước khi thực thi `SELECT ... FOR UPDATE`.
3. **Đồng bộ Identity Map sau Khóa (`populate_existing=True`):** Toàn bộ truy vấn `.with_for_update()` sử dụng `.execution_options(populate_existing=True)` để ép SQLAlchemy cập nhật lại dữ liệu thực từ PostgreSQL sau khi giành được khóa dòng, loại bỏ triệt để nguy cơ ghi đè giữ chỗ khi nhiều yêu cầu phân bổ chạy song song.

### 2.3. Bảo mật Xác thực & Phân quyền
- **Password Hashing:** `Argon2id` (`argon2-cffi`).
- **JWT + Refresh Token Rotation:** Access Token ngắn hạn (15 phút) chứa `token_version`; Refresh Token lưu bản băm `SHA-256` trong bảng `refresh_tokens`, xoay vòng sau mỗi lần `/auth/refresh` và bị thu hồi đồng loạt khi tăng `users.token_version`.
- **RBAC 7 Vai trò / 80 Quyền:** Middleware `require_permissions(...)` kiểm tra trực tiếp trên Backend cho toàn bộ API & WebSocket (`401`/`403`).
- **Maker–Checker (`BR-15`):** Người khởi tạo phiếu Điều chỉnh tồn kho hoặc Lệnh Thu hồi lô (`BatchRecall`) không thể tự phê duyệt phiếu do chính mình tạo.
- **QR Chống giả mạo (`BR-17`):** Mã QR của lô hàng được ký bằng `HMAC-SHA256` sử dụng `QR_HMAC_SECRET`.

### 2.4. Cơ chế Bất biến Dữ liệu tại PostgreSQL (5 Triggers)
- `trg_batch_events_immutable` & `trg_audit_logs_immutable`: `BEFORE UPDATE OR DELETE` ném ngoại lệ ở tầng DBMS, bảo đảm dấu vết lịch sử lô hàng và kiểm toán chỉ được phép chèn mới (`append-only`).
- `trg_warehouse_bins_wh_consistency`, `trg_inventory_stocks_consistency`, `trg_inventory_adjustments_consistency`: Bảo đảm nhất quán `warehouse_id` xuyên suốt hệ phân cấp Kho → Zone → Rack → Level → Bin → InventoryStock / Adjustment.

---

## 3. Thiết kế Frontend & 3D Digital Twin (`frontend/`)

- **Quản lý State & Server Cache:** `@tanstack/react-query` kết hợp wrapper `httpClient.ts` tự động đính kèm Bearer JWT và tự động làm mới token khi nhận `401` (với cơ chế mutex tránh gọi `/auth/refresh` trùng lặp).
- **Bảo vệ Route & UI theo Quyền:** `ProtectedRoute` và `PermissionGuard` ẩn/khóa hành động người dùng không có quyền tương ứng.
- **3D Digital Twin (`src/features/digital-twin/`):**
  - Render hàng trăm/hàng nghìn ô chứa (`WarehouseBin`) bằng **`THREE.InstancedMesh`** để duy trì 1 draw call duy nhất cho khối Bin (đạt 60 FPS ổn định).
  - Hỗ trợ 3 chế độ hiển thị màu dữ liệu thực tế từ PostgreSQL: **Status** (Trạng thái Bin/Lô), **Occupancy Heatmap** (Tỷ lệ lấp đầy), và **Expiry Risk** (Nguy cơ cận hạn / hết hạn / cách ly).
  - Cho phép click trực tiếp vào Bin/Rack/Zone trong không gian 3D, tìm kiếm theo SKU hoặc Batch Code với chuyển động camera mượt mà (`Lerp`), mô phỏng luồng Inbound / Outbound / Transfer và **Playback lịch sử vận hành từ sổ cái Batch Events**.
  - **Đồng bộ Thời gian thực:** Hook `useWarehouseWebSocket(warehouseId)` kết nối `/ws/warehouse/{id}`, tự động kết nối lại theo Exponential Backoff và đồng bộ snapshot từ REST API ngay khi có biến động kho.

---

## 4. Quy trình Migration & Khởi tạo Cơ sở Dữ liệu

- Mọi thay đổi DDL quản lý qua `backend/alembic/` (`20261202_01_init_36_tables_and_triggers.py`).
- Startup của API Worker (`backend/entrypoint.sh` → `scripts/check_db_ready.py`) **chỉ kiểm tra** sự khớp nhau giữa `alembic_version` trong DB và `head` revision; không bao giờ âm thầm chạy migration ngoài kiểm soát.
- Việc nâng cấp schema thực thi tập trung qua `scripts/migrate_controlled.py` dưới khóa **PostgreSQL Advisory Lock (`pg_advisory_lock`)**.

