# ĐẶC TẢ GIAO TIẾP API & WEBSOCKET (API SPECIFICATION)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc Lô hàng tích hợp 3D Digital Twin  
**Phiên bản tài liệu:** 2.0 (Theo `SPEC.md` & Migration `20261209_06` — Cookie HttpOnly, Recovery, Sessions & Warehouse Scope)  
**Giao thức:** RESTful JSON over HTTPS (`/api/v1`) & WebSocket (`/ws`)  
**Chuẩn tài liệu:** OpenAPI 3.1 (tự động sinh từ FastAPI + Pydantic v2)  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  

---

## 1. Quy chuẩn Chung của REST API (API Conventions)

### 1.1 Đường dẫn Cơ sở, Định danh & Xác thực
- **Base Prefix:** `/api/v1` (mọi endpoint nghiệp vụ bắt đầu bằng `/api/v1/...`).
- **Xác thực Dual-Mode (`BR-20`):** Mọi endpoint được bảo vệ (trừ `GET /api/v1/health`, `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`, `POST /api/v1/auth/forgot-password`, `GET /api/v1/auth/reset-password/validate`, `POST /api/v1/auth/reset-password`) chấp nhận **một trong hai cơ chế**:
  1. **HttpOnly Cookie (Mặc định cho Trình duyệt SPA):** Cookie `wms_access_token` (kèm `credentials: "include"`, `SameSite=lax`, `Secure` theo môi trường).
  2. **Bearer Header (API / Automated Tests):** Header:
     ```http
     Authorization: Bearer <access_jwt>
     ```
- **Kiểm tra Chuỗi Bảo mật tại Backend (`get_current_active_user`, `require_permissions`, `enforce_warehouse_scope`):**
  1. Giải mã & kiểm tra chữ ký JWT (`HS256`), `exp` (15 phút).
  2. Kiểm tra `users.is_active == true` và `jwt.tv == users.token_version`.
  3. Nếu token mang `sid`, kiểm tra bản ghi `user_sessions` tương ứng còn tồn tại, `revoked_at IS NULL`, `expires_at > now`, và cập nhật `last_activity_at` (nếu trễ > 120s).
  4. Nếu `users.must_change_password == true`, mọi endpoint nghiệp vụ sử dụng `require_permissions(...)` (bao gồm cả `/approvals/*`) từ chối với **`403 PASSWORD_CHANGE_REQUIRED`** (chỉ cho phép gọi `/auth/me`, `/auth/change-password`, `/auth/logout`, `/auth/logout-all`, `/auth/sessions*`, và `/auth/ws-ticket`; kết nối WebSocket vẫn bị từ chối mã `4403` cho tới khi đổi mật khẩu).
  5. Đối chiếu danh sách `permissions.code` hiệu lực qua `user_roles → role_permissions → permissions` và tập `warehouse_ids` từ `user_warehouses` (nếu người dùng không thuộc `SUPER_ADMIN` và có `>= 1` kho được gán, mọi truy vấn/thao tác ngoài phạm vi kho đều trả `403 SCOPE_FORBIDDEN`).
- **Chuẩn Thời gian & Địa phương hóa (`BR-23`):**
  - Toàn bộ payload JSON trên đường truyền sử dụng chuẩn **ISO 8601 UTC** (ví dụ: `"2026-12-02T11:00:00Z"`) hoặc `"YYYY-MM-DD"` cho trường `DATE` (`expiry_date`, `expected_date`).
  - Các số lượng và tiền tệ trả về dạng số hoặc chuỗi thập phân chuẩn xác, không làm tròn mất độ chính xác (`NUMERIC(14,3)` / `NUMERIC(15,2)`).

### 1.2 Cấu trúc Phong bì JSON Chuẩn (Standard Response Envelopes)

#### A. Phản hồi Thành công Đơn lẻ (`200 OK` / `201 Created`)
```json
{
  "success": true,
  "data": {
    "id": "01938a4e-1b2c-7d3e-8f4a-001122334455"
  },
  "meta": {
    "request_id": "req_01JEB4X7K9M2N8P0Q3R5",
    "timestamp": "2026-12-02T11:00:00Z"
  }
}
```

#### B. Phản hồi Danh sách Có Phân trang (`200 OK`)
```json
{
  "success": true,
  "data": [ "..." ],
  "meta": {
    "request_id": "req_01JEB4X7K9M2N8P0Q3R5",
    "timestamp": "2026-12-02T11:00:00Z",
    "pagination": {
      "page": 1,
      "page_size": 20,
      "total_items": 120,
      "total_pages": 6
    }
  }
}
```

#### C. Phản hồi Lỗi Chuẩn (`4xx` / `5xx`)
```json
{
  "success": false,
  "error": {
    "code": "BIN_CAPACITY_EXCEEDED",
    "message": "Sức chứa còn lại của Bin HCM-A01-L1-B01 không đủ.",
    "details": [
      {
        "field": "allocations[0].quantity",
        "issue": "exceeds max_weight_kg (remaining: 120.000 kg, required: 150.000 kg)"
      }
    ]
  },
  "meta": {
    "request_id": "req_01JEB4X7K9M2N8P0Q3R5",
    "timestamp": "2026-12-02T11:00:00Z"
  }
}
```

### 1.3 Tham số Lọc, Sắp xếp & Phân trang Chung
Mọi endpoint `GET` danh sách hỗ trợ các Query Params chuẩn sau:
- `page` (`int`, mặc định `1`, `>= 1`)
- `page_size` (`int`, mặc định `20`, tối đa `100`)
- `search` (`string`, tìm kiếm không phân biệt hoa thường trên mã/tên)
- `sort_by` (`string`, tên cột hợp lệ trong danh sách whitelist của tài nguyên)
- `sort_dir` (`enum: asc | desc`, mặc định `desc`)

### 1.4 Mã Trạng thái HTTP & Bảng Mã Lỗi Chuẩn (Canonical Error Codes)

| HTTP Status | Ý nghĩa | Các Mã lỗi Chuẩn (`error.code`) |
| :---: | :--- | :--- |
| **`200 OK`** | Thành công (đọc, cập nhật, chuyển trạng thái, xuất file) | — |
| **`201 Created`** | Tạo mới tài nguyên thành công | — |
| **`400 Bad Request`** | Payload sai định dạng JSON, tham số truy vấn không hợp lệ, mật khẩu yếu/trùng lịch sử, hoặc reset token không hợp lệ/hết hạn | `BAD_REQUEST`, `QR_TOKEN_INVALID`, `WEAK_PASSWORD`, `PASSWORD_REUSE_NOT_ALLOWED`, `RESET_TOKEN_INVALID`, `RESET_TOKEN_EXPIRED`, `ACCOUNT_DISABLED` *(khi admin gửi link reset cho user bị khóa)* |
| **`401 Unauthorized`** | Thiếu JWT, chữ ký sai, token hết hạn, `token_version`/`user_sessions` bị thu hồi, sai thông tin đăng nhập, hoặc tài khoản bị vô hiệu hóa | `AUTH_TOKEN_INVALID`, `AUTH_TOKEN_EXPIRED`, `TOKEN_REVOKED`, `INVALID_CREDENTIALS`, `ACCOUNT_DISABLED`, `WS_TICKET_EXPIRED`, `WS_TICKET_INVALID`, `WS_TICKET_SCOPE_MISMATCH` |
| **`403 Forbidden`** | Đã đăng nhập nhưng thiếu quyền RBAC, ngoài phạm vi kho, bắt buộc đổi mật khẩu, hoặc vi phạm Maker–Checker (`BR-15`) | `PERMISSION_DENIED`, `MAKER_CHECKER_VIOLATION`, `SCOPE_FORBIDDEN`, `PASSWORD_CHANGE_REQUIRED` |
| **`404 Not Found`** | Tài nguyên không tồn tại hoặc endpoint dev bị tắt trên Production | `RESOURCE_NOT_FOUND` |
| **`409 Conflict`** | Xung đột trạng thái nghiệp vụ, trùng mã duy nhất, thiếu tồn kho, vượt sức chứa, hoặc vi phạm bảo vệ xóa (`BR-24`) | `CONFLICT_DUPLICATE`, `INVENTORY_INSUFFICIENT_STOCK`, `INSUFFICIENT_ELIGIBLE_STOCK`, `ADJUSTMENT_BELOW_LOCKED_QTY`, `BIN_CAPACITY_EXCEEDED`, `MIXED_BATCH_NOT_ALLOWED`, `STORAGE_INCOMPATIBILITY`, `BATCH_RECALLED_OR_QUARANTINED`, `PUTAWAY_INCOMPLETE`, `PICK_TASKS_INCOMPLETE`, `OPTIMIZATION_STALE_SNAPSHOT`, `INVALID_STATE_TRANSITION`, `RESOURCE_IN_USE` |
| **`422 Unprocessable Entity`** | Lỗi kiểm tra hợp lệ Pydantic v2 (`BR-21`), danh sách dòng chứng từ rỗng, hoặc vượt dung sai nhập dư (`BR-12`) | `VALIDATION_ERROR`, `EMPTY_ITEMS`, `OVER_RECEIPT_NOT_ALLOWED` |
| **`429 Too Many Requests`** | Vượt ngưỡng giới hạn tốc độ truy cập (*Rate Limit* trên login, refresh, forgot/reset/change password) | `RATE_LIMIT_EXCEEDED` |
| **`500 Internal Server Error`** | Lỗi hệ thống không mong muốn (ẩn chi tiết stacktrace trên Production) | `INTERNAL_SERVER_ERROR` |

---

## 2. Đặc tả RESTful API Chi tiết cho 18 Phân hệ (`MOD-01` .. `MOD-18`)

### 2.0 Kiểm tra Sức khỏe Hệ thống (*Health Check*)
- **`GET /api/v1/health`** — **Public** (`Auth: None`)
  - Kiểm tra kết nối API Server và PostgreSQL (`SELECT 1`) phục vụ Docker healthcheck (`RSK-10`).
  - **Response `200 OK`:** `{"success": true, "data": {"status": "healthy", "database": "connected", "version": "1.0.0"}, "meta": {...}}`

---

### 2.1 `MOD-17`: Xác thực, Khôi phục Mật khẩu, Quản lý Phiên, Người dùng & Phân quyền (*Auth, Recovery, Sessions, Users, RBAC & Scope*)
- **Liên kết:** `FR-17-01`..`FR-17-04` | `UC-01`, `UC-24` | `BR-20` | [AUTHENTICATION_ARCHITECTURE.md](./AUTHENTICATION_ARCHITECTURE.md)

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ / Rate Limit | Mô tả Chức năng |
| :--- | :--- | :--- | :--- |
| `POST /api/v1/auth/login` | *Public* | IP `30/m`, `IP+ident` `10/m` | Đăng nhập bằng `username` hoặc `email` + `password` + `remember_me` (`bool`). Tạo `UserSession` + `RefreshToken`, gắn HttpOnly cookies (`wms_access_token`, `wms_refresh_token`) và trả JSON tokens + `user`. |
| `POST /api/v1/auth/refresh` | *Public (Refresh Cookie / Body)* | IP `max(60, 2*login)/m` | Xoay vòng Refresh Token dưới khóa `FOR UPDATE`, phát hiện tái sử dụng token thu hồi toàn bộ `family_id` & `UserSession` (`TOKEN_REUSE`), cấp lại cặp cookie & token mới. |
| `POST /api/v1/auth/logout` | *Logout Context (Bearer / Access Cookie / Refresh Cookie)* | Tất cả (Idempotent) | Thu hồi `UserSession` hiện tại (`LOGOUT`) và `RefreshToken` liên quan (hỗ trợ `{refresh_token?, all_sessions?: bool}`), xóa cookies. |
| `POST /api/v1/auth/logout-all` | *Authenticated* | Tất cả 7 vai trò | Thu hồi toàn bộ `UserSession` (`LOGOUT_ALL`) & `RefreshToken`, tăng `token_version += 1`, xóa cookies. |
| `GET /api/v1/auth/me` | *Authenticated* | Tất cả 7 vai trò | Trả thông tin hồ sơ, vai trò, `permissions`, `must_change_password`, `password_changed_at`, `scoped_warehouse_ids`, `warehouse_ids`, `has_global_warehouse_scope`, `current_session_id`. |
| `POST /api/v1/auth/change-password` | *Authenticated (cho phép cả khi `must_change_password=true`)* | `user_id:IP` `10/m` | Kiểm tra `current_password`, độ mạnh & lịch sử 5 mật khẩu; cập nhật mật khẩu, đặt `must_change_password=false`, tăng `token_version += 1`, **thu hồi các phiên khác**, cấp lại cookie/token cho phiên hiện tại. |
| `POST /api/v1/auth/forgot-password` | *Public* | IP `5/m`, Email `5/5m` | Chống dò email (luôn trả `200 OK`); sinh token ngẫu nhiên `48B`, lưu SHA-256 vào `password_reset_tokens` (20 phút), gửi email HTML+text qua SMTP hoặc Dev Email Sink. |
| `GET /api/v1/auth/reset-password/validate` | *Public* | IP `20/m` | Kiểm tra query `?token=...` còn hiệu lực, chưa sử dụng, chưa thu hồi, user còn `is_active=true`. |
| `POST /api/v1/auth/reset-password` | *Public* | IP `10/m` | Khóa `PasswordResetToken` `FOR UPDATE`, kiểm tra độ mạnh & lịch sử mật khẩu, đổi mật khẩu, đánh dấu `used_at`, tăng `token_version += 1`, **thu hồi toàn bộ phiên & refresh token**. |
| `GET /api/v1/auth/sessions` | *Authenticated* | Tất cả 7 vai trò | Liệt kê các `UserSession` đang hoạt động của bản thân kèm `device_label`, `ip_address`, `remember_me`, `last_activity_at`, `is_current`. |
| `DELETE /api/v1/auth/sessions/{session_id}` | *Authenticated* | Tất cả 7 vai trò | Thu hồi 1 phiên cụ thể của bản thân (`USER_REVOKED`); tự xóa cookie nếu thu hồi đúng phiên hiện tại. |
| `POST /api/v1/auth/sessions/revoke-others` | *Authenticated* | Tất cả 7 vai trò | Đăng xuất khỏi toàn bộ thiết bị khác (`USER_REVOKED_OTHERS`), giữ nguyên phiên hiện tại. |
| `POST /api/v1/auth/ws-ticket` | *Authenticated* | Tất cả 7 vai trò | Cấp vé kết nối WebSocket ngắn hạn (`30s`) giới hạn theo kênh (`alerts` \| `warehouse:<uuid>` \| `optimization:<uuid>`). |
| `GET /api/v1/users` | `user:read` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Danh sách nhân sự phân trang (`search`, `role_code`, `is_active`) kèm `must_change_password`, `warehouse_ids`, `has_global_warehouse_scope`. |
| `POST /api/v1/users` | `user:create` | `SUPER_ADMIN` | Tạo tài khoản mới (kiểm tra độ mạnh mật khẩu `validate_password_strength`) + gán vai trò ban đầu. |
| `GET /api/v1/users/{id}` | `user:read` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Xem chi tiết người dùng và phạm vi kho. |
| `PATCH /api/v1/users/{id}` | `user:update` | `SUPER_ADMIN` | Cập nhật hồ sơ, đổi `is_active` (khi `false` tự động tăng `token_version` và thu hồi mọi `user_sessions` + `refresh_tokens` với lý do `ACCOUNT_DISABLED`). |
| `DELETE /api/v1/users/{id}` | `user:delete` | `SUPER_ADMIN` | Vô hiệu hóa tài khoản (`is_active = false`, thu hồi toàn bộ phiên & token). |
| `POST /api/v1/users/{id}/roles` | `role:assign` | `SUPER_ADMIN` | Gán/cập nhật vai trò (`user_roles`), tăng `token_version += 1`. |
| `POST /api/v1/users/{id}/revoke-tokens` | `user:update` | `SUPER_ADMIN` | Thu hồi phiên tức thì (`token_version += 1`, thu hồi toàn bộ `user_sessions` với `ADMIN_REVOKED` & `refresh_tokens`). |
| `GET /api/v1/users/{id}/sessions` | `user:read` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Xem danh sách phiên đăng nhập đang hoạt động của một người dùng. |
| `DELETE /api/v1/users/{id}/sessions/{session_id}` | `user:update` | `SUPER_ADMIN` | Quản trị viên thu hồi một phiên cụ thể của người dùng (`ADMIN_REVOKED`), ghi `audit_logs`. |
| `POST /api/v1/users/{id}/force-password-reset` | `user:update` | `SUPER_ADMIN` | Bắt buộc đặt lại mật khẩu (`mode`: `require_change` \| `send_reset_link` \| `both`, `revoke_sessions`: `bool = true`). Không bao giờ trả về mật khẩu hay reset token. |
| `PUT /api/v1/users/{id}/warehouses` | `user:update` | `SUPER_ADMIN` | Gán danh sách `warehouse_ids` giới hạn phạm vi dữ liệu kho (`[]` = toàn hệ thống), ghi `audit_logs`. |
| `GET /api/v1/roles` | `user:read` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Danh sách 7 vai trò RBAC kèm tập quyền. |
| `GET /api/v1/permissions` | `user:read` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Danh sách 86 mã quyền chuẩn theo `MOD-01`..`MOD-18`. |
| `GET /api/v1/dev/emails` & `DELETE /api/v1/dev/emails` | *Dev/Test Only (`APP_ENV != production`)* | Public trong Dev; **`404` trên Production** | Đọc/xóa hộp thư `DevEmailSink` phục vụ kiểm thử luồng Quên mật khẩu khi chưa cấu hình SMTP. |

**Ví dụ Request/Response `POST /api/v1/auth/login`:**
```json
// Request
{
  "username": "mgr_kho",
  "password": "Password123!",
  "remember_me": true
}
// Response 200 OK (+ Set-Cookie: wms_access_token=...; HttpOnly; SameSite=lax; Path=/api/v1; Max-Age=900
//                  + Set-Cookie: wms_refresh_token=...; HttpOnly; SameSite=lax; Path=/api/v1/auth; Max-Age=2592000)
{
  "success": true,
  "data": {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "refresh_token": "rt_9f8d7c6b5a4e...",
    "token_type": "bearer",
    "expires_in": 900,
    "remember_me": true,
    "session_id": "01938f55-...",
    "user": {
      "id": "01938a4e-...",
      "username": "mgr_kho",
      "email": "manager@smartwms.vn",
      "full_name": "Nguyễn Văn Quản Lý",
      "roles": ["WAREHOUSE_MANAGER"],
      "permissions": ["dashboard:read", "inbound:approve", "outbound:approve", "recall:approve"],
      "token_version": 1,
      "must_change_password": false,
      "password_changed_at": null,
      "scoped_warehouse_ids": [],
      "warehouse_ids": [],
      "has_global_warehouse_scope": true,
      "current_session_id": "01938f55-..."
    }
  },
  "meta": { "request_id": "req_01", "timestamp": "2026-12-09T11:00:00Z" }
}
```

**Ví dụ Request/Response các Luồng Khôi phục, Phiên & Phạm vi Kho:**
```json
// 1. POST /api/v1/auth/forgot-password
// Request:  { "email": "manager@smartwms.vn" }
// Response 200 OK (giống hệt cho cả email không tồn tại):
{
  "success": true,
  "data": {
    "submitted": true,
    "message": "Nếu email tồn tại trong hệ thống, hướng dẫn đặt lại mật khẩu đã được gửi."
  },
  "meta": { "request_id": "req_01a", "timestamp": "2026-12-09T11:05:00Z" }
}

// 2. POST /api/v1/auth/reset-password
// Request:  { "token": "<48B_urlsafe_token>", "new_password": "NewStrong@Password2026" }
// Response 200 OK:
{
  "success": true,
  "data": {
    "reset": true,
    "message": "Đặt lại mật khẩu thành công. Vui lòng đăng nhập lại."
  },
  "meta": { "request_id": "req_01b", "timestamp": "2026-12-09T11:07:00Z" }
}

// 3. GET /api/v1/auth/sessions
// Response 200 OK:
{
  "success": true,
  "data": [
    {
      "id": "01938f55-...",
      "device_label": "Chrome · Linux",
      "user_agent": "Mozilla/5.0 ...",
      "ip_address": "127.0.0.1",
      "remember_me": true,
      "created_at": "2026-12-09T11:00:00+00:00",
      "last_activity_at": "2026-12-09T11:04:00+00:00",
      "expires_at": "2027-01-08T11:00:00+00:00",
      "is_current": true
    }
  ],
  "meta": { "request_id": "req_01c", "timestamp": "2026-12-09T11:08:00Z" }
}

// 4. POST /api/v1/users/{id}/force-password-reset
// Request:  { "mode": "both", "revoke_sessions": true }
// Response 200 OK:
{
  "success": true,
  "data": {
    "user_id": "01938a4e-...",
    "mode": "both",
    "must_change_password": true,
    "sessions_revoked": true,
    "reset_link_sent": true
  },
  "meta": { "request_id": "req_01d", "timestamp": "2026-12-09T11:10:00Z" }
}

// 5. PUT /api/v1/users/{id}/warehouses
// Request:  { "warehouse_ids": ["01938a01-0000-7000-8000-000000000001"] }
// Response 200 OK -> trả về UserSummaryOut với scoped_warehouse_ids và has_global_warehouse_scope=false
```
- **Lỗi đặc trưng:** `401 INVALID_CREDENTIALS`, `401 ACCOUNT_DISABLED`, `401 TOKEN_REVOKED`, `400 WEAK_PASSWORD`, `400 PASSWORD_REUSE_NOT_ALLOWED`, `400 RESET_TOKEN_INVALID`, `400 RESET_TOKEN_EXPIRED`, `403 PASSWORD_CHANGE_REQUIRED`, `403 PERMISSION_DENIED`, `403 SCOPE_FORBIDDEN`, `409 CONFLICT_DUPLICATE`, `429 RATE_LIMIT_EXCEEDED`.

---

### 2.2 `MOD-18`: Nhật ký Kiểm toán & Cấu hình Hệ thống (*Audit Logs & Settings*)
- **Liên kết:** `FR-18-01`..`FR-18-03` | `UC-24` | `BR-04`, `BR-20`

| Method & Path | Permission Yêu cầu | Vai trò & Phạm vi Dữ liệu | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/audit-logs` | `audit:read` | `SUPER_ADMIN`, `VIEWER_AUDITOR` (Toàn bộ); `WAREHOUSE_MANAGER` (Kho); `INVENTORY_CONTROLLER` (Tồn/Lô); `QC_INSPECTOR` (QC/Recall) | Tra cứu `audit_logs` phân trang (`actor_id`, `action`, `entity_type`, `entity_id`, `from_date`, `to_date`) |
| `GET /api/v1/audit-logs/export` | `audit:export` | `SUPER_ADMIN` | Xuất file CSV/XLSX nhật ký kiểm toán |
| `GET /api/v1/settings` | `settings:read_non_sensitive` | `SUPER_ADMIN` (đọc cả `is_sensitive=true/false`); `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `VIEWER_AUDITOR` (chỉ đọc `is_sensitive=false`) | Lấy danh sách cấu hình (`category`) |
| `PUT /api/v1/settings/{key}` | `settings:write` | `SUPER_ADMIN` | Cập nhật giá trị cấu hình `JSONB` (ghi `audit_logs`) |
| `PATCH /api/v1/settings` | `settings:write` | `SUPER_ADMIN` | Cập nhật hàng loạt nhiều cấu hình trong 1 transaction |

**Ví dụ `GET /api/v1/settings` (khi gọi bởi `WAREHOUSE_MANAGER` hoặc `VIEWER_AUDITOR`):**
```json
// Response 200 OK (các dòng is_sensitive=true bị loại bỏ tự động ở Backend)
{
  "success": true,
  "data": [
    { "key": "expiry_warning_days", "value": 30, "category": "ALERTING", "is_sensitive": false },
    { "key": "default_picking_strategy", "value": "FEFO", "category": "OUTBOUND", "is_sensitive": false },
    { "key": "bin_full_threshold_pct", "value": 99, "category": "INVENTORY", "is_sensitive": false }
  ],
  "meta": { "request_id": "req_02", "timestamp": "2026-12-02T11:00:00Z" }
}
```
- **Lỗi đặc trưng:** `403 PERMISSION_DENIED` (khi `RECEIVING_STAFF`/`PICKING_DISPATCH_STAFF` gọi `GET /settings` hoặc `GET /audit-logs`; hoặc vai trò khác `SUPER_ADMIN` gọi `PUT /settings/{key}`), `403 SCOPE_FORBIDDEN` (`QC_INSPECTOR` truyền filter `entity_type=users`).

---

### 2.3 `MOD-01`: Tổng quan & Bảng điều khiển (*Dashboard*)
- **Liên kết:** `FR-01-01`..`FR-01-05` | `UC-21` | `BR-22`, `BR-23`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Query Params |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/dashboard/overview` | `dashboard:read` | Tất cả 7 vai trò *(Backend tự động scope dữ liệu cho `RECEIVING_STAFF`, `PICKING_DISPATCH_STAFF`, `QC_INSPECTOR`)* | `warehouse_id` (optional UUID), `period` (`7d\|30d\|90d`), `from_date`, `to_date` |

**Ví dụ Response `200 OK` (cho `WAREHOUSE_MANAGER` / `SUPER_ADMIN`):**
```json
{
  "success": true,
  "data": {
    "scope": "FULL",
    "kpis": {
      "total_qty_on_hand": "18500.000",
      "total_qty_available": "14450.000",
      "total_qty_reserved": "1450.000",
      "total_qty_quarantined": "2600.000",
      "space_occupancy_pct": 68.45,
      "pending_qc_batches": 4,
      "expiring_soon_batches": 6,
      "open_high_critical_alerts": 5
    },
    "inbound_outbound_series": [
      { "date": "2026-11-30", "inbound_qty": "1200.000", "outbound_qty": "450.000" }
    ],
    "zone_occupancy": [
      { "zone_code": "Z-AMB-A", "zone_type": "AMBIENT", "occupancy_pct": 72.5 }
    ],
    "recent_alerts": [ "..." ]
  },
  "meta": { "request_id": "req_03", "timestamp": "2026-12-02T11:00:00Z" }
}
```

---

### 2.4 `MOD-02`: Quản lý Sản phẩm & Danh mục (*Products & Categories*)
- **Liên kết:** `FR-02-01`..`FR-02-05` | `UC-02` | `BR-06`, `BR-21`, `BR-24`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả & Ghi chú |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/categories` | `product:read` | Tất cả 7 vai trò | Trả danh sách phẳng hoặc dạng cây (`?as_tree=true`) |
| `POST /api/v1/categories` | `product:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Tạo danh mục (`requires_qc`, `requires_expiry`, `storage_requirement`) |
| `PATCH /api/v1/categories/{id}` | `product:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Cập nhật danh mục |
| `DELETE /api/v1/categories/{id}` | `product:delete` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Cấm xóa nếu có sản phẩm/danh mục con (`409 RESOURCE_IN_USE`) |
| `GET /api/v1/products` | `product:read` | Tất cả 7 vai trò | Lọc: `category_id`, `storage_type`, `tracking_strategy`, `abc_class`, `is_active`, `below_min_stock` |
| `POST /api/v1/products` | `product:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Tạo SKU mới (validate `unit_weight_kg > 0`, `unit_volume_m3 > 0`) |
| `GET /api/v1/products/{id}` | `product:read` | Tất cả 7 vai trò | Chi tiết sản phẩm + tổng tồn hiện tại |
| `PATCH /api/v1/products/{id}` | `product:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Cập nhật thông số SKU |
| `DELETE /api/v1/products/{id}` | `product:delete` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Vô hiệu hóa mềm (`is_active=false`); trả `409 RESOURCE_IN_USE` nếu còn tồn kho (`BR-24`) |

---

### 2.5 `MOD-11`: Quản lý Nhà cung cấp (*Suppliers*)
- **Liên kết:** `FR-11-01`..`FR-11-03` | `UC-03` | `BR-21`, `BR-24`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả & Lỗi đặc trưng |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/suppliers` | `supplier:read` | 6 vai trò *(trừ `PICKING_DISPATCH_STAFF` → `403`)* | Lọc `search`, `is_active`, `min_rating` |
| `POST /api/v1/suppliers` | `supplier:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Tạo nhà cung cấp (`code` duy nhất → `409 CONFLICT_DUPLICATE`) |
| `GET /api/v1/suppliers/{id}` | `supplier:read` | 6 vai trò *(trừ `PICKING_DISPATCH_STAFF`)* | Chi tiết NCC kèm thống kê tỷ lệ đạt QC & phiếu nhập gần đây |
| `PATCH /api/v1/suppliers/{id}` | `supplier:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Cập nhật thông tin & `rating` (`0.00`–`5.00`) |
| `DELETE /api/v1/suppliers/{id}` | `supplier:delete` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Cấm xóa cứng nếu đã có `batches`/`inbound_orders` (`409 RESOURCE_IN_USE`) |

---

### 2.6 `MOD-05`: Quản lý Kho & Cấu trúc 4 Cấp (*Warehouses, Zones, Racks, Levels, Bins*)
- **Liên kết:** `FR-05-01`..`FR-05-05` | `UC-04` | `BR-05`, `BR-06`, `BR-07`, `BR-24`

| Resource Prefix | Endpoints | Permissions (`read` / `create` / `update` / `delete`) | Vai trò Ghi / Sửa |
| :--- | :--- | :--- | :--- |
| **Warehouses** | `GET /warehouses`, `POST /warehouses`, `GET/PATCH/DELETE /warehouses/{id}` | `warehouse:read`, `warehouse:create`, `warehouse:update`, `warehouse:delete` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| **Zones** | `GET /zones`, `POST /zones`, `PATCH/DELETE /zones/{id}` | `warehouse:read`, `warehouse:create`, `warehouse:update`, `warehouse:delete` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| **Racks** | `GET /racks`, `POST /racks`, `PATCH/DELETE /racks/{id}` | `warehouse:read`, `warehouse:create`, `warehouse:update`, `warehouse:delete` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| **Levels** | `GET /levels`, `POST /levels`, `PATCH/DELETE /levels/{id}` | `warehouse:read`, `warehouse:create`, `warehouse:update`, `warehouse:delete` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` |
| **Bins** | `GET /bins`, `POST /bins`, `GET/PATCH/DELETE /bins/{id}`, `PATCH /bins/{id}/status` | `warehouse:read` (7 roles), `warehouse:create/delete` (Admin/Mgr), `warehouse:update` (Admin/Mgr; riêng `PATCH /bins/{id}/status` cho phép thêm `INVENTORY_CONTROLLER`) | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` *(chỉ status Bin)* |

- **Lỗi đặc trưng:** `409 RESOURCE_IN_USE` khi xóa/đặt `MAINTENANCE` cho Bin đang có `qty_on_hand > 0` hoặc thuộc `pick_tasks` đang mở (`BR-24`); `422 VALIDATION_ERROR` nếu tọa độ 3D âm hoặc vượt kích thước sàn kho.

---

### 2.7 `MOD-03`: Quản lý Lô hàng (*Batches & QR Label*)
- **Liên kết:** `FR-03-01`..`FR-03-05` | `UC-06`, `UC-07` | `BR-03`, `BR-10`, `BR-17`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/batches` | `batch:read` | Tất cả 7 vai trò | Lọc `product_id`, `supplier_id`, `status`, `qc_status`, `expiring_within_days`, `expiry_from`, `expiry_to` |
| `POST /api/v1/batches` | `batch:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF` | Tạo lô thủ công hoặc từ nhận hàng, sinh `qr_token` duy nhất (`BR-17`) |
| `GET /api/v1/batches/{id}` | `batch:read` | Tất cả 7 vai trò | Chi tiết lô + tồn kho phân bổ tại các Bin |
| `PATCH /api/v1/batches/{id}` | `batch:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `QC_INSPECTOR` | Cập nhật ghi chú/trạng thái hợp lệ |
| `DELETE /api/v1/batches/{id}` | `batch:delete` | `SUPER_ADMIN` | Cấm xóa nếu đã có `batch_events` hoặc tồn kho (`409 RESOURCE_IN_USE`) |
| `GET /api/v1/batches/{id}/qr` | `traceability:qr_generate` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF`, `QC_INSPECTOR` | Sinh mã QR chống giả mạo (`?format=json\|svg\|png`) |

**Ví dụ Response `200 OK` cho `GET /api/v1/batches/{id}/qr?format=json`:**
```json
{
  "success": true,
  "data": {
    "batch_id": "01938b10-...",
    "batch_code": "LOT-202611-004",
    "product_sku": "PHM-VAC-001",
    "qr_token": "qrv1_8f9a2c4e1b0d7a6f3e5c9b2a1d4f8e7c",
    "qr_payload": "{\"batch_code\":\"LOT-202611-004\",\"sku\":\"PHM-VAC-001\",\"token\":\"qrv1_8f9a2c4e1b0d7a6f3e5c9b2a1d4f8e7c\"}",
    "svg_base64": "PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmci..."
  },
  "meta": { "request_id": "req_04", "timestamp": "2026-12-02T11:00:00Z" }
}
```

---

### 2.8 `MOD-04`: Truy xuất Nguồn gốc & Thu hồi Lô (*Traceability & Batch Recalls*)
- **Liên kết:** `FR-04-01`..`FR-04-05` | `UC-13`, `UC-14` | `BR-03`, `BR-11`, `BR-15`, `BR-17`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả & Quy tắc Nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/traceability/{batch_code}` | `traceability:read` | Tất cả 7 vai trò | Trả cây phả hệ 2 chiều (NCC → Phiếu nhập → QC → Putaway/Transfer → Bin hiện tại → Xuất kho/Đơn bán) & chuỗi `batch_events` |
| `GET /api/v1/traceability/qr/{qr_token}` | `traceability:read` | Tất cả 7 vai trò | Quét `qr_token` và trả phả hệ; trả `400 QR_TOKEN_INVALID` / `404` nếu token giả mạo (`BR-17`) |
| `GET /api/v1/traceability/recalls` | `traceability:read` | Tất cả 7 vai trò | Danh sách hồ sơ thu hồi lô (`status`, `severity`) |
| `POST /api/v1/traceability/recalls` | `recall:initiate` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `QC_INSPECTOR` | **Bước 1 (`BR-11`):** Tạo `batch_recalls` (`OPEN`), khóa toàn bộ `qty_available → qty_quarantined`, ghi `RECALL_HOLD` |
| `GET /api/v1/traceability/recalls/{id}` | `traceability:read` | Tất cả 7 vai trò | Xem chi tiết hồ sơ thu hồi |
| `POST /api/v1/traceability/recalls/{id}/approve` | `recall:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | **Bước 2 (`BR-11`, `BR-15`):** Kiểm tra `approved_by != initiated_by`, set `batch.status='RECALLED'`, chạy CTE tính `batch_recall_impacts`, cảnh báo `CRITICAL` + WS 3D |
| `POST /api/v1/traceability/recalls/{id}/close` | `recall:close` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | **Bước 3:** Đóng hồ sơ thu hồi (`status='CLOSED'`, `closed_at=now()`) |
| `GET /api/v1/traceability/recalls/{id}/impact` | `traceability:read` | Tất cả 7 vai trò | Danh sách `batch_recall_impacts` theo 4 loại (`BIN_STOCK`, `TRANSFER`, `OUTBOUND_ORDER`, `SALES_ORDER`) |

**Ví dụ Request/Response `POST /api/v1/traceability/recalls`:**
```json
// Request
{
  "batch_id": "01938b10-...",
  "severity": "CRITICAL",
  "reason": "Phát hiện sai lệch nhiệt độ bảo quản từ lô sản xuất NCC-2026-99"
}
// Response 201 Created
{
  "success": true,
  "data": {
    "id": "01938c01-...",
    "recall_code": "RCL-202612-001",
    "batch_id": "01938b10-...",
    "status": "OPEN",
    "severity": "CRITICAL",
    "held_qty_total": "450.000",
    "affected_bins_count": 3
  },
  "meta": { "request_id": "req_05", "timestamp": "2026-12-02T11:00:00Z" }
}
```
- **Lỗi đặc trưng:** `403 MAKER_CHECKER_VIOLATION` nếu người khởi tạo tự gọi `approve`, `409 INVALID_STATE_TRANSITION` nếu đóng recall khi chưa approve.

---

### 2.9 `MOD-06`: Quản lý Tồn kho & Điều chỉnh (*Inventory Ledger & Adjustments*)
- **Liên kết:** `FR-06-01`..`FR-06-05` | `UC-15` | `BR-01`, `BR-02`, `BR-15`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/inventory/stocks` | `inventory:read` | Tất cả 7 vai trò | Danh sách tồn theo `(bin_id, batch_id)` kèm `qty_on_hand`, `qty_reserved`, `qty_quarantined`, `qty_available` |
| `GET /api/v1/inventory/summary` | `inventory:read` | Tất cả 7 vai trò | Tổng hợp tồn kho theo `warehouse_id` và `product_id` |
| `GET /api/v1/inventory/ledger` | `inventory:read` | Tất cả 7 vai trò | Sổ cái biến động đọc từ `batch_events` (`event_type`, `from_date`, `to_date`) |
| `GET /api/v1/inventory/adjustments` | `inventory:read` | Tất cả 7 vai trò | Danh sách phiếu kiểm kê/điều chỉnh |
| `POST /api/v1/inventory/adjustments` | `inventory:adjust_request` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Lập phiếu điều chỉnh (`DRAFT`), tự snapshot `system_qty` |
| `GET /api/v1/inventory/adjustments/{id}` | `inventory:read` | Tất cả 7 vai trò | Chi tiết phiếu điều chỉnh |
| `POST /api/v1/inventory/adjustments/{id}/submit` | `inventory:adjust_request` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Gửi duyệt (`DRAFT → PENDING`) |
| `POST /api/v1/inventory/adjustments/{id}/approve` | `inventory:adjust_approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Duyệt điều chỉnh (`BR-15`, `BR-02` `FOR UPDATE`, `counted_qty >= qty_reserved + qty_quarantined`) |
| `POST /api/v1/inventory/adjustments/{id}/reject` | `inventory:adjust_approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Từ chối phiếu điều chỉnh (`PENDING → REJECTED`) |

**Ví dụ Request `POST /api/v1/inventory/adjustments`:**
```json
{
  "bin_id": "01938a11-...",
  "batch_id": "01938b10-...",
  "adjustment_type": "CYCLE_COUNT",
  "counted_qty": "95.000",
  "reason": "Kiểm kê định kỳ tháng 11 phát hiện vỡ 5 thùng"
}
```
- **Lỗi đặc trưng:** `403 MAKER_CHECKER_VIOLATION` (tự duyệt phiếu mình tạo), `409 ADJUSTMENT_BELOW_LOCKED_QTY` (khi `counted_qty < qty_reserved + qty_quarantined` vi phạm `BR-01`, khớp `UC-15`).

---

### 2.10 `MOD-07`: Quản lý Nhập kho (*Inbound Management*)
- **Liên kết:** `FR-07-01`..`FR-07-05` | `UC-05`, `UC-06`, `UC-08` | `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-08`, `BR-12`, `BR-15`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/inbound-orders` | `inbound:read` | Tất cả 7 vai trò | Danh sách phiếu nhập (`warehouse_id`, `supplier_id`, `status`) |
| `POST /api/v1/inbound-orders` | `inbound:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF` | Tạo phiếu nhập nháp Master–Detail (`DRAFT`) |
| `GET /api/v1/inbound-orders/{id}` | `inbound:read` | Tất cả 7 vai trò | Chi tiết phiếu nhập kèm `items` & tiến độ nhận/putaway |
| `PATCH /api/v1/inbound-orders/{id}` | `inbound:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF` | Sửa phiếu khi đang `DRAFT` |
| `DELETE /api/v1/inbound-orders/{id}` | `inbound:delete` | `SUPER_ADMIN` | Xóa phiếu nhập khi ở `DRAFT` |
| `POST /api/v1/inbound-orders/{id}/confirm` | `inbound:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Duyệt phiếu (`DRAFT → CONFIRMED`, áp dụng `BR-15`) |
| `POST /api/v1/inbound-orders/{id}/receive` | `inbound:receive` | `SUPER_ADMIN`, `RECEIVING_STAFF` | Nhận hàng vào `STAGING`/`QUARANTINE`, kiểm tra `BR-12`, tạo `batches` + `qr_token` + phiếu chờ QC (`BR-08`) |
| `POST /api/v1/inbound-orders/{id}/putaway` | `inbound:putaway` | `SUPER_ADMIN`, `RECEIVING_STAFF` | Cất hàng từ `STAGING`/`QUARANTINE` vào 1 hoặc nhiều Bin lưu trữ (*Split Putaway*, kiểm tra `BR-05`, `BR-06`, `BR-07`) |
| `POST /api/v1/inbound-orders/{id}/cancel` | `inbound:cancel` *(hoặc `inbound:approve`)* | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Hủy khi chưa nhận hàng (`DRAFT`/`CONFIRMED`) |

**Ví dụ Request `POST /api/v1/inbound-orders/{id}/putaway` (Split Putaway đa Bin):**
```json
{
  "item_id": "01938d01-...",
  "from_bin_id": "01938a99-...",
  "allocations": [
    { "to_bin_id": "01938a11-...", "quantity": "150.000" },
    { "to_bin_id": "01938a12-...", "quantity": "50.000" }
  ]
}
```
- **Lỗi đặc trưng:** `422 EMPTY_ITEMS` (tạo phiếu không có dòng hàng), `422 OVER_RECEIPT_NOT_ALLOWED` (`BR-12`), `409 BIN_CAPACITY_EXCEEDED` (`BR-05`), `409 STORAGE_INCOMPATIBILITY` (`BR-06`), `409 MIXED_BATCH_NOT_ALLOWED` (`BR-07`), `409 BATCH_RECALLED_OR_QUARANTINED` (cố putaway lô đang `PENDING_QC`), `409 PUTAWAY_INCOMPLETE` (chuyển hoàn tất khi còn tồn chưa cất hết).

---

### 2.11 `MOD-12`: Quản lý Đơn bán hàng (*Sales Orders*)
- **Liên kết:** `FR-12-01`..`FR-12-04` | `UC-09` | `BR-13`, `BR-21`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/sales-orders` | `sales_order:read` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `PICKING_DISPATCH_STAFF`, `VIEWER_AUDITOR` | Danh sách đơn bán (`RECEIVING_STAFF` & `QC_INSPECTOR` → `403`) |
| `POST /api/v1/sales-orders` | `sales_order:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Tạo đơn bán (`DRAFT`) |
| `GET /api/v1/sales-orders/{id}` | `sales_order:read` | Nhóm trên | Chi tiết đơn bán + các phiếu xuất liên kết |
| `PATCH /api/v1/sales-orders/{id}` | `sales_order:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Sửa đơn khi ở `DRAFT` |
| `DELETE /api/v1/sales-orders/{id}` | `sales_order:delete` | `SUPER_ADMIN` | Xóa đơn nháp `DRAFT` |
| `POST /api/v1/sales-orders/{id}/confirm` | `sales_order:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Xác nhận đơn (`DRAFT → CONFIRMED`) |
| `POST /api/v1/sales-orders/{id}/deliver` | `sales_order:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Xác nhận đã giao khách (`SHIPPED → DELIVERED`) |
| `POST /api/v1/sales-orders/{id}/cancel` | `sales_order:cancel` *(hoặc `sales_order:approve`)* | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Hủy đơn trước khi `SHIPPED`, giải phóng giữ chỗ liên quan (`BR-13`) |

---

### 2.12 `MOD-08`: Quản lý Xuất kho FIFO/FEFO (*Outbound Orders & Pick Tasks*)
- **Liên kết:** `FR-08-01`..`FR-08-05` | `UC-10`, `UC-11` | `BR-01`, `BR-02`, `BR-09`, `BR-13`, `BR-15`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/outbound-orders` | `outbound:read` | Tất cả 7 vai trò | Danh sách phiếu xuất kho |
| `POST /api/v1/outbound-orders` | `outbound:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Tạo phiếu xuất (`FEFO` hoặc `FIFO`, tùy chọn gắn `sales_order_id`) |
| `GET /api/v1/outbound-orders/{id}` | `outbound:read` | Tất cả 7 vai trò | Chi tiết phiếu xuất kèm danh sách `pick_tasks` theo `sequence_order` |
| `PATCH /api/v1/outbound-orders/{id}` | `outbound:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Cập nhật phiếu khi ở `DRAFT` |
| `DELETE /api/v1/outbound-orders/{id}` | `outbound:delete` | `SUPER_ADMIN` | Xóa phiếu nháp `DRAFT` |
| `POST /api/v1/outbound-orders/{id}/approve` | `outbound:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Duyệt phiếu xuất (`DRAFT → APPROVED`, Maker–Checker `BR-15`) |
| `POST /api/v1/outbound-orders/{id}/allocate` | `outbound:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Phân bổ tự động FEFO/FIFO (`BR-09`), khóa `FOR UPDATE` (`BR-02`), sinh `pick_tasks` tối ưu lộ trình (`MOD-14`) |
| `POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/start` | `outbound:execute` | `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` | Bắt đầu nhặt (`PENDING → IN_PROGRESS`) |
| `POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/complete` | `outbound:execute` | `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` | Quét QR xác nhận đúng lô & hoàn tất đủ `qty_to_pick` |
| `POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/short-pick` | `outbound:execute` | `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` | Báo thiếu hàng thực tế (`qty_picked < qty_to_pick`), giải phóng chênh lệch `qty_reserved`, ghi `SHORT_PICKED` + cảnh báo (`BR-13`) |
| `POST /api/v1/outbound-orders/{id}/pack` | `outbound:execute` | `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` | Đóng gói (`PICKING → PACKED`) |
| `POST /api/v1/outbound-orders/{id}/dispatch` | `outbound:execute` | `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` | Xuất kho (`PACKED → DISPATCHED`), trừ `qty_on_hand` & `qty_reserved`, đồng bộ `sales_orders` (`BR-13`) & WS 3D |
| `POST /api/v1/outbound-orders/{id}/cancel` | `outbound:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Hủy phiếu trước `DISPATCHED`, hoàn trả 100% `qty_reserved` nếu đang `ALLOCATED` |

**Ví dụ Request `POST /api/v1/outbound-orders/{id}/pick-tasks/{task_id}/short-pick`:**
```json
{
  "scanned_qr_token": "qrv1_8f9a2c4e1b0d7a6f3e5c9b2a1d4f8e7c",
  "qty_picked": "35.000",
  "reason": "Thùng bị móp 5 đơn vị tại Bin HCM-A01-L1-B02"
}
```
- **Lỗi đặc trưng:** `409 INSUFFICIENT_ELIGIBLE_STOCK` (chỉ có lô `EXPIRED`/`QUARANTINED` nên không đủ hàng `RELEASED`), `409 PICK_TASKS_INCOMPLETE` (gọi `pack`/`dispatch` khi còn `pick_tasks` ở trạng thái `PENDING`/`IN_PROGRESS`), `403 MAKER_CHECKER_VIOLATION`, `400 QR_TOKEN_INVALID` (quét nhầm lô).

---

### 2.13 `MOD-09`: Quản lý Điều chuyển Nội bộ (*Stock Transfers*)
- **Liên kết:** `FR-09-01`..`FR-09-04` | `UC-12` | `BR-02`, `BR-05`, `BR-06`, `BR-07`, `BR-14`, `BR-15`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/stock-transfers` | `transfer:read` | Tất cả 7 vai trò | Danh sách lệnh điều chuyển (`transfer_type`, `status`) |
| `POST /api/v1/stock-transfers` | `transfer:create` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Tạo lệnh điều chuyển (`INTRA_WAREHOUSE`, `INTER_WAREHOUSE`, `REBALANCE`) |
| `GET /api/v1/stock-transfers/{id}` | `transfer:read` | Tất cả 7 vai trò | Chi tiết lệnh điều chuyển |
| `PATCH /api/v1/stock-transfers/{id}` | `transfer:update` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Cập nhật khi ở `DRAFT` |
| `DELETE /api/v1/stock-transfers/{id}` | `transfer:delete` | `SUPER_ADMIN` | Xóa lệnh nháp `DRAFT` |
| `POST /api/v1/stock-transfers/{id}/approve` | `transfer:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Duyệt lệnh (Maker–Checker `BR-15`), giữ chỗ `qty_reserved` nguồn, kiểm tra trước `BR-05`, `BR-06`, `BR-07` |
| `POST /api/v1/stock-transfers/{id}/dispatch` | `transfer:dispatch` | `SUPER_ADMIN`, `PICKING_DISPATCH_STAFF` | Xuất rời Bin nguồn (`APPROVED → IN_TRANSIT`), ghi `TRANSFER_OUT` |
| `POST /api/v1/stock-transfers/{id}/complete` | `transfer:receive` | `SUPER_ADMIN`, `RECEIVING_STAFF`, `PICKING_DISPATCH_STAFF` | Xác nhận nhận tại đích (`received_qty <= quantity`), khóa `(bin_id, batch_id)` theo thứ tự tăng dần (`BR-02`), xử lý sai lệch (`BR-14`) |
| `POST /api/v1/stock-transfers/{id}/cancel` | `transfer:approve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Hủy khi `DRAFT`/`APPROVED`, giải phóng `qty_reserved` |

---

### 2.14 `MOD-10`: Kiểm soát Chất lượng (*Quality Control & Override*)
- **Liên kết:** `FR-10-01`..`FR-10-03` | `UC-07` | `BR-08`, `BR-15`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/qc-inspections` | `qc:read` | Tất cả 7 vai trò | Danh sách phiếu kiểm tra QC (`result`, `reference_type`, `warehouse_id`) |
| `POST /api/v1/qc-inspections` | `qc:create` | `SUPER_ADMIN`, `QC_INSPECTOR` | Tạo phiếu kiểm tra định kỳ/khiếu nại |
| `GET /api/v1/qc-inspections/{id}` | `qc:read` | Tất cả 7 vai trò | Chi tiết phiếu QC kèm `checklist_json` và thông tin override |
| `POST /api/v1/qc-inspections/{id}/submit` | `qc:inspect` | `SUPER_ADMIN`, `QC_INSPECTOR` | Chốt kết quả `PASS` / `FAIL` / `CONDITIONAL_PASS` (`passed_qty + failed_qty == inspected_qty`, `BR-08`) |
| `POST /api/v1/qc-inspections/{id}/override` | `qc:override` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Ghi đè kết quả QC theo Maker–Checker (`overridden_by != inspector_id`, bắt buộc `override_reason >= 10` ký tự, `BR-08`, `BR-15`) |

**Ví dụ Request `POST /api/v1/qc-inspections/{id}/override`:**
```json
{
  "new_result": "CONDITIONAL_PASS",
  "passed_qty": "180.000",
  "failed_qty": "20.000",
  "override_reason": "Đã kiểm tra lại chứng thư COA bổ sung từ nhà sản xuất, 180 thùng đạt chuẩn."
}
```
- **Lỗi đặc trưng:** `403 MAKER_CHECKER_VIOLATION` (nếu `QC_INSPECTOR` hoặc người tự kiểm định cố gọi `override`), `422 VALIDATION_ERROR` (`override_reason` < 10 ký tự hoặc `passed_qty + failed_qty != inspected_qty`).

---

### 2.15 `MOD-13`: Bản sao số 3D (*3D Digital Twin*)
- **Liên kết:** `FR-13-01`..`FR-13-06` | `UC-04`, `UC-16` | `BR-16`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/digital-twin/warehouses/{warehouse_id}/scene` | `digital_twin:read` | Tất cả 7 vai trò *(Warehouse-scoped)* | Trả toàn bộ snapshot 3D (hỗ trợ `ETag` / `304`): thông số kho, zones, racks, levels, bins kèm `fill_pct`, `status`, `has_expiring`, `has_quarantine`, `has_recall`, `last_sequence` |
| `PATCH /api/v1/digital-twin/warehouses/{warehouse_id}/layout` | `digital_twin:layout_edit` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Cập nhật hàng loạt tọa độ 3D (`pos_x`, `pos_y`, `pos_z`, `rotation_y_deg`) của `racks`, phát `TOPOLOGY_UPDATED` qua WS |
| `GET /api/v1/digital-twin/warehouses/{warehouse_id}/utilization` | `digital_twin:read` | Tất cả 7 vai trò *(Warehouse-scoped)* | Thống kê tỷ lệ lấp đầy theo khu vực/kệ trong kho |
| `GET /api/v1/digital-twin/warehouses/{warehouse_id}/picking-path/{outbound_order_id}` | `digital_twin:read` | Tất cả 7 vai trò *(Warehouse-scoped)* | Dữ liệu tọa độ lộ trình nhặt hàng 3D của phiếu xuất |
| `GET /api/v1/digital-twin/warehouses/{warehouse_id}/playback` | `digital_twin:read` | Tất cả 7 vai trò *(Warehouse-scoped)* | Tua lại lịch sử sự kiện biến động tồn kho 3D từ `batch_events` |
| `POST /api/v1/digital-twin/warehouses/{warehouse_id}/simulate` | `optimization:run` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Mô phỏng kịch bản what-if (`SLOTTING_PREVIEW`, `REBALANCE_PREVIEW`, `INBOUND_WAVE_FIT`) |

**Ví dụ Request `PATCH /api/v1/digital-twin/warehouses/{warehouse_id}/layout`:**
```json
{
  "racks": [
    { "rack_id": "01938a30-...", "pos_x": 14.00, "pos_y": 0.00, "pos_z": 10.50, "rotation_y_deg": 90.00 }
  ]
}
```

---

### 2.16 `MOD-14`: Tối ưu hóa Thông minh (*Intelligent Optimization*)
- **Liên kết:** `FR-14-01`..`FR-14-05` | `UC-17`..`UC-20` | `BR-19`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `POST /api/v1/optimization/run` | `optimization:run` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER` | Chạy mô phỏng theo `algorithm_type` (`SLOTTING` \| `FEFO_ROUTING` \| `SPACE_REBALANCE` \| `ANOMALY_RISK`), trả `run_id` & danh sách đề xuất |
| `GET /api/v1/optimization/runs` | `optimization:read` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `PICKING_DISPATCH_STAFF`, `VIEWER_AUDITOR` | Lịch sử các lần chạy mô phỏng (`RECEIVING_STAFF` & `QC_INSPECTOR` → `403`) |
| `GET /api/v1/optimization/runs/{run_id}` | `optimization:read` | Nhóm trên | Chi tiết kết quả & danh sách `optimization_recommendations` |
| `POST /api/v1/optimization/runs/{run_id}/apply` | `optimization:apply` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Áp dụng các đề xuất được chọn thành lệnh `stock_transfers` (`type='REBALANCE'`, `BR-19`) |
| `POST /api/v1/optimization/recommend-allocation` | `optimization:read` | Nhóm trên | Đề xuất phân bổ FEFO/FIFO (*Advisory*, không khóa/thay đổi tồn kho) |
| `GET /api/v1/optimization/forecast-replenishment` | `optimization:read` | Nhóm trên | Dự báo nhu cầu EWMA & đề xuất bổ sung tồn kho (*Algorithms 4 & 5*) |
| `GET /api/v1/optimization/recall-analysis/{batch_code}` | `traceability:read` | Tất cả 7 vai trò *(Warehouse-scoped)* | Phân tích tác động & rủi ro tài chính khi thu hồi lô (*Algorithm 6*) |

**Ví dụ Request/Response `POST /api/v1/optimization/runs/{id}/apply`:**
```json
// Request
{
  "recommendation_ids": ["01938f10-...", "01938f11-..."]
}
// Response 201 Created
{
  "success": true,
  "data": {
    "run_id": "01938f00-...",
    "status": "APPLIED",
    "created_transfers": [
      { "transfer_id": "01938e50-...", "transfer_code": "TRF-202612-004", "transfer_type": "REBALANCE", "status": "DRAFT" }
    ]
  },
  "meta": { "request_id": "req_06", "timestamp": "2026-12-02T11:00:00Z" }
}
```
- **Lỗi đặc trưng:** `409 OPTIMIZATION_STALE_SNAPSHOT` khi tồn kho tại Bin nguồn/đích đã thay đổi kể từ thời điểm mô phỏng nên không thể `apply` an toàn (`BR-19`).

---

### 2.17 `MOD-15`: Phân tích & Báo cáo (*Analytics & Reports + Excel/PDF Export*)
- **Liên kết:** `FR-15-01`..`FR-15-03` | `UC-22` | `BR-22`, `BR-23`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/reports/inventory-summary` | `report:read` *(thêm `report:export` nếu `format=xlsx\|pdf`)* | 7 vai trò *(Warehouse-scoped)* | `BC-01`: Tổng hợp tồn kho theo Kho (`?warehouse_id=&format=json\|xlsx\|pdf`, `BR-22`) |
| `GET /api/v1/reports/batch-expiry` | `report:read` *(thêm `report:export` nếu `format=xlsx\|pdf`)* | 7 vai trò *(Warehouse-scoped)* | `BC-02`: Tuổi lô & Cảnh báo cận hạn/hết hạn (`?days=30&warehouse_id=&only_in_stock=&format=json\|xlsx\|pdf`) |
| `GET /api/v1/reports/inbound-outbound` | `report:read` *(thêm `report:export` nếu `format=xlsx\|pdf`)* | 7 vai trò *(Warehouse-scoped)* | `BC-03`: Lưu lượng Nhập – Xuất – Tồn & đối soát bảo toàn (`?warehouse_id=&from_date=&to_date=&format=json\|xlsx\|pdf`) |
| `GET /api/v1/reports/supplier-performance` | `report:read` *(thêm `report:export` nếu `format=xlsx\|pdf`)* | 7 vai trò có `report:read` *(Warehouse-scoped)* | `BC-04`: Hiệu suất giao hàng OTD %, Fill Rate % & QC Pass % theo Nhà cung cấp (`?warehouse_id=&from_date=&to_date=&format=json\|xlsx\|pdf`) |
| `GET /api/v1/reports/qc-summary` | `report:read` *(thêm `report:export` nếu `format=xlsx\|pdf`)* | 7 vai trò có `report:read` *(Warehouse-scoped)* | `BC-05`: Tổng hợp kiểm định QC (`?warehouse_id=&from_date=&to_date=&format=json\|xlsx\|pdf`) |
| `GET /api/v1/reports/recall-audit` | `report:read` *(thêm `report:export` nếu `format=xlsx\|pdf`)* | 7 vai trò có `report:read` | `BC-06`: Kiểm toán thu hồi lô (`?from_date=&to_date=&format=json\|xlsx\|pdf`) |

- **Xuất File trực tiếp trên từng Báo cáo (`?format=xlsx|pdf`):** Khi truyền `format=xlsx` hoặc `format=pdf`, Backend kiểm tra bổ sung quyền `report:export` và trả về `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` (hoặc `application/pdf`), `Content-Disposition: attachment; filename="BC01_Inventory_Summary.xlsx"` (hỗ trợ đầy đủ tiếng Việt UTF-8).

---

### 2.18 `MOD-16`: Trung tâm Cảnh báo & Thông báo (*Notifications & Alerts*)
- **Liên kết:** `FR-16-01`..`FR-16-03` | `UC-23` | `BR-18`

| Method & Path | Permission Yêu cầu | Vai trò Hợp lệ | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/alerts` | `alert:read` | Tất cả 7 vai trò | Danh sách cảnh báo (`severity`, `status`, `alert_type`, `unread_only=true`) kèm trạng thái `is_read` từ `alert_deliveries` |
| `GET /api/v1/alerts/{id}` | `alert:read` | Tất cả 7 vai trò | Xem chi tiết cảnh báo (tự đánh dấu `is_read=true`, `read_at=now()`) |
| `POST /api/v1/alerts/{id}/acknowledge` | `alert:acknowledge` | 6 vai trò *(trừ `VIEWER_AUDITOR` → `403`)* | Ghi nhận `acknowledged_at` trong `alert_deliveries` và chuyển `alerts.status` → `ACKNOWLEDGED` |
| `POST /api/v1/alerts/{id}/resolve` | `alert:resolve` | `SUPER_ADMIN`, `WAREHOUSE_MANAGER` | Đóng dứt điểm cảnh báo (`RESOLVED`, `resolved_at=now()`) |

---

## 3. Đặc tả Giao thức WebSocket Thời gian thực (`/ws/*`)

### 3.1 Xác thực Handshake, Phân quyền & Phạm vi Kho WebSocket (`BR-20`)
1. Client kết nối qua một trong ba hình thức theo thứ tự ưu tiên:
   - **Vé WS ngắn hạn (Khuyến nghị — dùng bởi SPA):** Gọi `POST /api/v1/auth/ws-ticket` (với HttpOnly cookie) để nhận ticket `30s` gắn đúng kênh, rồi mở WebSocket kèm `?ticket=<ws_ticket>`.
   - **Query Token hoặc HttpOnly Cookie:** `?token=<access_jwt>` hoặc tự động đọc cookie `wms_access_token` nếu có.
2. Backend chạy `_authenticate_ws` trước khi `websocket.accept()`:
   - Kiểm tra chữ ký ticket/JWT, `exp`, kênh đích (`ch`), `users.is_active == true`, `tv == users.token_version`, và `user_sessions` (nếu dùng cookie/JWT). Nếu lỗi → đóng kết nối với WebSocket close code **`4401` (Unauthorized)**.
   - Kiểm tra `must_change_password == false`, quyền RBAC tương ứng theo kênh (`digital_twin:read`, `alert:read`, `optimization:read`), và **Phạm vi Kho (`user_warehouses`)** đối với `/ws/warehouse/{warehouse_id}` và `/ws/optimization/{run_id}`. Nếu vi phạm → đóng kết nối với close code **`4403` (Forbidden)**.

### 3.2 Danh mục 3 Kênh WebSocket Chuẩn

| Kênh WebSocket | Permission Bắt buộc | Cơ chế Phát tin (Broadcast Scope) |
| :--- | :--- | :--- |
| **`WS /ws/warehouse/{warehouse_id}`** | `digital_twin:read` | Phát tới tất cả client đang mở 3D Digital Twin của `warehouse_id` *chỉ sau khi DB transaction đã `COMMIT` thành công (`BR-16`)* |
| **`WS /ws/alerts`** | `alert:read` | Phát cảnh báo mới/cập nhật tới đúng các phiên người dùng có `role` khớp `target_role_code` (hoặc quản lý/kiểm toán toàn hệ thống) |
| **`WS /ws/optimization/{run_id}`** | `optimization:read` | Phát tiến trình chạy (`%`) và kết quả hoàn thành của `optimization_runs.id = run_id` |

### 3.3 Phong bì Sự kiện Chuẩn (*Standard WebSocket Event Envelope*)
Mọi thông điệp JSON do Server đẩy xuống Client đều tuân thủ cấu trúc cố định (`SPEC.md` Mục 3.6):
```json
{
  "event_id": "01938f99-1122-7334-8556-778899aabbcc",
  "event_type": "BIN_STOCK_UPDATED",
  "sequence": 105,
  "warehouse_id": "01938a01-0000-7000-8000-000000000001",
  "timestamp": "2026-12-02T11:02:15.230Z",
  "payload": {}
}
```
- Trường `sequence` tăng đơn điệu theo từng kênh (`warehouse_id` hoặc `run_id`), cho phép Frontend phát hiện mất gói tin nếu `new_seq > last_seq + 1`.

### 3.4 Chi tiết Schema Payload của Tất cả Sự kiện WebSocket

#### A. Kênh `WS /ws/warehouse/{warehouse_id}` (5 sự kiện)
1. **`BIN_STOCK_UPDATED`** (khi Putaway, Pick, Dispatch, Transfer, Adjustment, QC Release):
   ```json
   {
     "bin_id": "01938a11-...",
     "bin_code": "HCM-A01-L1-B01",
     "status": "ACTIVE",
     "fill_pct": 78.5,
     "total_weight_kg": "785.000",
     "total_volume_m3": "1.5700",
     "qty_on_hand_total": "200.000",
     "qty_available_total": "150.000",
     "qty_reserved_total": "50.000",
     "qty_quarantined_total": "0.000"
   }
   ```
2. **`BIN_STATUS_CHANGED`** (khi tự động chuyển `FULL` ↔ `ACTIVE` theo `BR-05`, hoặc `BLOCKED`/`MAINTENANCE`):
   ```json
   {
     "bin_id": "01938a11-...",
     "bin_code": "HCM-A01-L1-B01",
     "old_status": "ACTIVE",
     "new_status": "FULL",
     "reason": "CAPACITY_THRESHOLD_REACHED"
   }
   ```
3. **`PICK_ROUTE_ACTIVE`** (khi kích hoạt/cập nhật lộ trình nhặt hàng 3D cho `outbound_order`):
   ```json
   {
     "outbound_order_id": "01938e10-...",
     "order_code": "OUT-202612-001",
     "ordered_waypoints": [
       { "sequence_order": 1, "bin_id": "01938a11-...", "bin_code": "HCM-A01-L1-B01", "pos_x": 14.0, "pos_y": 1.2, "pos_z": 10.5, "status": "PENDING" }
     ]
   }
   ```
4. **`BATCH_RECALLED_HIGHLIGHT`** (khi `RECALL_HOLD` hoặc `RECALLED` – `BR-11`):
   ```json
   {
     "recall_id": "01938c01-...",
     "batch_id": "01938b10-...",
     "batch_code": "LOT-202611-004",
     "severity": "CRITICAL",
     "affected_bin_ids": ["01938a11-...", "01938a12-..."],
     "highlight_mode": "PULSE_RED"
   }
   ```
5. **`TOPOLOGY_UPDATED`** (khi `PUT /digital-twin/warehouses/{id}/layout` thành công):
   ```json
   {
     "updated_zones_count": 1,
     "updated_racks_count": 3,
     "requires_scene_reload": true
   }
   ```

#### B. Kênh `WS /ws/alerts` (2 sự kiện)
1. **`ALERT_CREATED`**:
   ```json
   {
     "alert_id": "01938f20-...",
     "alert_code": "ALT-202612-012",
     "alert_type": "RECALL",
     "severity": "CRITICAL",
     "warehouse_id": "01938a01-...",
     "title": "Thu hồi khẩn cấp lô LOT-202611-004",
     "status": "OPEN",
     "target_role_code": "WAREHOUSE_MANAGER"
   }
   ```
2. **`ALERT_UPDATED`** (khi gộp trùng lặp `BR-18`, hoặc `ACKNOWLEDGED`/`RESOLVED`):
   ```json
   {
     "alert_id": "01938f20-...",
     "status": "ACKNOWLEDGED",
     "updated_message": "Đã phong tỏa 450 đơn vị tại 3 Bin.",
     "resolved_at": null
   }
   ```

#### C. Kênh `WS /ws/optimization/{run_id}` (2 sự kiện)
1. **`OPTIMIZATION_PROGRESS`**:
   ```json
   {
     "run_id": "01938f00-...",
     "algorithm_type": "SLOTTING",
     "progress_pct": 65,
     "stage": "EVALUATING_ERGONOMIC_COSTS"
   }
   ```
2. **`OPTIMIZATION_COMPLETED`**:
   ```json
   {
     "run_id": "01938f00-...",
     "status": "COMPLETED",
     "recommendations_count": 14,
     "summary_metrics": { "score_before": 1420.5, "score_after": 985.2, "estimated_travel_saved_m": 435.3 }
   }
   ```

### 3.5 Heartbeat (Ping/Pong) & Cơ chế Đồng bộ lại khi Mất kết nối (*Reconnect Snapshot Resync* – `RSK-08`)
1. **Heartbeat Ping/Pong:**
   - Server gửi WebSocket `ping` frame (hoặc JSON `{"type": "PING", "timestamp": "..."}`) mỗi **30 giây**; Client phản hồi `pong` (`{"type": "PONG"}`). Nếu quá **90 giây** không nhận được phản hồi, Server chủ động đóng kết nối để giải phóng tài nguyên.
2. **Client Reconnect & Snapshot Resync Protocol:**
   - Khi mất kết nối (`onclose` với mã khác `4401`/`4403`), Frontend thực hiện kết nối lại theo chiến lược **Exponential Backoff with Jitter** (`1s → 2s → 4s → 8s → tối đa 30s`).
   - Ngay khi kết nối lại thành công (`onopen`), hoặc khi phát hiện lỗ hổng `sequence` (`received_seq != expected_seq + 1`), Frontend tự động gọi `queryClient.invalidateQueries(...)` kích hoạt REST API lấy lại snapshot mới nhất (`GET /api/v1/digital-twin/warehouses/{warehouse_id}/scene` hoặc `GET /api/v1/alerts`) nhằm bảo đảm trạng thái hiển thị khớp **100%** với PostgreSQL (`BR-16`).
