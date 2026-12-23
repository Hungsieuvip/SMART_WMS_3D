# KIẾN TRÚC XÁC THỰC, KHÔI PHỤC TÀI KHOẢN, PHIÊN ĐĂNG NHẬP & PHÂN QUYỀN (AUTHENTICATION ARCHITECTURE)

**Dự án:** SmartWMS 3D — Hệ thống Quản lý Kho Thông minh, Truy xuất Lô hàng & Bản sao số 3D  
**Phiên bản tài liệu:** 2.0 (Nâng cấp Xác thực, Khôi phục Tài khoản, Session & Warehouse Scope — Migration `20261209_06`)  
**Tài liệu liên quan:** [SECURITY_REQUIREMENTS.md](./SECURITY_REQUIREMENTS.md) · [API_SPECIFICATION.md](./API_SPECIFICATION.md) · [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) · [USER_GUIDE.md](./USER_GUIDE.md) · [SECURITY_TEST_PLAN.md](./SECURITY_TEST_PLAN.md)

---

## 1. Tổng quan & Nguyên tắc Kiến trúc

Kiến trúc xác thực của **SmartWMS 3D** được nâng cấp trực tiếp trên nền tảng hiện có (tái sử dụng bảng `users`, `roles`, `permissions`, `refresh_tokens`, Argon2id hasher, PyJWT provider và hệ thống RBAC 7 vai trò / 86 quyền), bảo toàn 100% tài khoản hiện hữu và tương thích ngược với các tích hợp API/kiểm thử qua hai nguyên tắc cốt lõi:

1. **Zero-Trust Dual-Mode Transport (Cookie HttpOnly + Bearer Compatibility):**
   - **Trình duyệt Web (Frontend SPA):** Sử dụng hoàn toàn cặp cookie `HttpOnly` (`wms_access_token` và `wms_refresh_token`) kèm `credentials: "include"`. Không lưu bất kỳ access token, refresh token hay mật khẩu nào trong `localStorage` hoặc `sessionStorage`.
   - **Tích hợp API / CLI / Automated Test:** `get_current_active_user` chấp nhận header `Authorization: Bearer <token>` trước, sau đó fallback sang cookie `wms_access_token`. Tương tự, `POST /api/v1/auth/refresh` và `POST /api/v1/auth/logout` chấp nhận `refresh_token` trong JSON body hoặc cookie `wms_refresh_token`.
2. **Xác thực Trạng thái Thực tại PostgreSQL trên Mọi Request (Zero Stale-JWT Window):**
   - Access JWT chỉ có thời hạn ngắn (`15 phút`), mang claim `sid` (ID của `user_sessions`) và `tv` (`token_version`).
   - Trên mỗi request REST/WebSocket, Backend truy vấn trực tiếp `users.is_active`, `users.token_version`, `user_sessions.revoked_at` / `expires_at`, tập `roles`/`permissions` và tập `user_warehouses`. Do đó, việc khóa tài khoản, thu hồi phiên, đổi vai trò hay thu hẹp phạm vi kho có **hiệu lực tức thì**.

---

## 2. Sơ đồ Luồng Xác thực & Giao thức Truyền tải

```
┌───────────────────────────┐         HTTPS / credentials: "include"         ┌──────────────────────────────┐
│   React SPA (Frontend)    │ ─────────────────────────────────────────────► │  FastAPI Backend (/api/v1)   │
│                           │                                                │                              │
│ • httpClient.ts           │ ◄─ Set-Cookie: wms_access_token  (HttpOnly)    │ • auth.py / users_roles.py   │
│   - credentials: include  │    Set-Cookie: wms_refresh_token (HttpOnly)    │ • get_current_active_user    │
│   - navigator.locks       │                                                │ • auth_service.py            │
│   - BroadcastChannel      │    POST /auth/refresh (rotated cookie)         │ • user_rbac_service.py       │
│ • AuthContext.tsx         │ ─────────────────────────────────────────────► │ • PostgreSQL (65 public tbl) │
└───────────────────────────┘                                                └──────────────────────────────┘
```

### 2.1 Cấu trúc JWT Claims & Cookie Attributes

| Thành phần | Thuộc tính / Claims | Giá trị & Chính sách |
| :--- | :--- | :--- |
| **Access JWT (`jwt_provider.py`)** | Thuật toán & Thời hạn | `HS256`, TTL mặc định `15 phút` (`ACCESS_TOKEN_EXPIRE_MINUTES=15`, `900s`) |
| | Claims chuẩn | `jti` (UUID hex), `sub` (`user.id`), `username`, `tv` (`user.token_version`), `roles`, `sid` (`user_sessions.id`), `iat`, `exp`, `type="access"` |
| **Cookie `wms_access_token`** | Thuộc tính bảo mật | `HttpOnly=True`, `SameSite=lax` (`COOKIE_SAMESITE`), `Secure=effective_cookie_secure`, `Path="/api/v1"` |
| | `Max-Age` | `900` giây khi `remember_me=true`; `None` (Session Cookie) khi `remember_me=false` |
| **Refresh Token (`rt_<48B>`)** | Định dạng & Lưu trữ | Tiền tố `rt_` + `secrets.token_urlsafe(48)`; DB `refresh_tokens` chỉ lưu `SHA-256 hex` (`token_hash`) |
| **Cookie `wms_refresh_token`** | Thuộc tính bảo mật | `HttpOnly=True`, `SameSite=lax` (`COOKIE_SAMESITE`), `Secure=effective_cookie_secure`, `Path="/api/v1/auth"` |
| | `Max-Age` | `REMEMBER_ME_EXPIRE_DAYS * 86400` (`30 ngày`) khi `remember_me=true`; `None` (Session Cookie — trình duyệt tự xóa khi đóng hẳn browser) khi `remember_me=false` |
| **WebSocket Ticket (`ws_ticket`)** | Claims & TTL | `type="ws_ticket"`, `ch` (`alerts` \| `warehouse:<uuid>` \| `optimization:<uuid>`), `tv`, `sid` (`user_sessions.id`), TTL `30s` (`WS_TICKET_TTL_SECONDS`) |

> **Lưu ý về `COOKIE_SECURE`:** `Settings.effective_cookie_secure` tự động trả `True` khi `APP_ENV=production` và `False` khi `APP_ENV=development` (để `http://localhost:5173` và `http://127.0.0.1:5173` hoạt động không cần chứng chỉ TLS cục bộ). Nếu vận hành Docker Compose nội bộ qua HTTP không có reverse proxy HTTPS, cần khai báo `COOKIE_SECURE=false` tường minh.

---

## 3. Vòng đời Phiên (`user_sessions`), Xoay vòng Refresh Token & Remember Me

### 3.1 Liên kết 1–1 giữa `user_sessions` và Token Family
- Mỗi lần `POST /api/v1/auth/login` thành công tạo đồng thời:
  1. Một bản ghi `user_sessions` (`id = session_id`) lưu `user_agent` (tối đa 512 ký tự), `device_label` (phân tích trình duyệt & hệ điều hành qua `_parse_device_label`, VD: `"Chrome · Linux"`, hoặc `device_info` tùy chọn), `ip_address`, `remember_me`, `created_at`, `last_activity_at`, `expires_at`.
  2. Một bản ghi gốc trong `refresh_tokens` gắn `session_id` và `family_id` (UUID).
- Trong suốt phiên làm việc:
  - Khi Access Token hết hạn, `authenticate_raw_token` cập nhật `user_sessions.last_activity_at` (debounce tối thiểu 120 giây để tránh ghi DB thừa trên mỗi request).
  - Khi xoay vòng Refresh Token (`POST /api/v1/auth/refresh`), `auth_service.refresh_session` khóa dòng `RefreshToken` bằng `SELECT ... FOR UPDATE`, phát hành token mới cùng `family_id` & `session_id`, đánh dấu `revoked_at = now` và `replaced_by_id = new_rt.id` trên token cũ, đồng thời giữ nguyên cờ `remember_me` và `expires_at` của `UserSession`.

### 3.2 Phát hiện Tái sử dụng Token Bị đánh cắp (Token Reuse Detection)
Nếu một `refresh_token` đã có `revoked_at IS NOT NULL` tiếp tục bị gửi lên `POST /api/v1/auth/refresh`:
1. Backend coi đây là dấu hiệu rò rỉ/replay token.
2. Trong cùng transaction, toàn bộ token còn hiệu lực thuộc cùng `family_id` bị đánh dấu `revoked_at = now`.
3. Bản ghi `user_sessions` tương ứng bị thu hồi ngay lập tức với `revoke_reason = 'TOKEN_REUSE'`.
4. Response trả về `401 TOKEN_REVOKED` và gửi `Set-Cookie` xóa trắng cả `wms_access_token` lẫn `wms_refresh_token` (`max_age=0, expires=0`).

### 3.3 Đồng bộ Đa Tab ở Frontend (`httpClient.ts` & `AuthContext.tsx`)
Để hai tab cùng gặp `401` không đồng thời gửi cùng một `wms_refresh_token` (gây kích hoạt nhầm `TOKEN_REUSE`), `httpClient.ts` phối hợp 3 lớp:
1. **In-tab Single-Flight Lock (`refreshPromise`):** Mọi request `401` đồng thời trong cùng 1 tab dùng chung một Promise refresh.
2. **Cross-tab Web Locks API (`navigator.locks.request("wms_auth_refresh", ...)`):** Tuần tự hóa lời gọi `/auth/refresh` giữa các tab trình duyệt (tự fallback về `refreshPromise` trên môi trường không có `navigator.locks` như Vitest/jsdom).
3. **Cooldown & BroadcastChannel (`wms_auth_sync`):** Sau khi tab A refresh thành công, tab A phát thông điệp `{ type: "AUTH_REFRESHED", ts }` qua `BroadcastChannel("wms_auth_sync")`; các tab khác trong cửa sổ `REFRESH_COOLDOWN_MS = 3000ms` bỏ qua việc gọi lại `/auth/refresh` và thực hiện lại request gốc với cookie mới. Khi có `{ type: "LOGOUT" }` hoặc `{ type: "LOGIN" }`, toàn bộ các tab cập nhật `AuthContext` tức thì.

### 3.4 Chính sách Thời hạn Remember Me & Đăng xuất
| Tình huống | Cookie `wms_refresh_token` | `user_sessions.expires_at` | Hành vi khi đóng & mở lại trình duyệt |
| :--- | :--- | :--- | :--- |
| **`remember_me = false`** | Session cookie (không có `Max-Age`) | `now + 12 giờ` (`NORMAL_SESSION_EXPIRE_HOURS`) | Trình duyệt xóa cookie -> `/auth/me` & `/auth/refresh` trả `401` -> chuyển về `/login`. |
| **`remember_me = true`** | Persistent cookie (`Max-Age = 30 ngày`) | `now + 30 ngày` (`REMEMBER_ME_EXPIRE_DAYS`) | Cookie còn hiệu lực -> `AuthContext.loadMe()` gọi `/auth/me` (tự động xoay vòng qua `/auth/refresh` nếu Access Cookie hết hạn) -> khôi phục phiên mượt mà. |

- **`POST /api/v1/auth/logout` (Idempotent Logout):** Dùng dependency chuyên biệt `get_logout_context` (cho phép Access JWT đã hết hạn qua `decode_access_token_for_logout`, hoặc cookie `wms_refresh_token`, hoặc body `refresh_token`) nên vẫn thu hồi phiên sạch sẽ kể cả khi `sid`/`tv` đã bị thu hồi trước đó. Mặc định chỉ thu hồi **phiên hiện tại** (`revoke_reason='LOGOUT'`, giữ các thiết bị khác); nếu truyền `{"all_sessions": true}` sẽ thu hồi toàn bộ phiên và tăng `token_version += 1`.
- **`POST /api/v1/auth/logout-all`:** Thu hồi toàn bộ `UserSession` (`revoke_reason='LOGOUT_ALL'`) và `RefreshToken`, tăng `users.token_version += 1`, xóa cookies.

### 3.5 Các Lý do Thu hồi Phiên Chuẩn (`user_sessions.revoke_reason`)
`LOGOUT`, `LOGOUT_ALL`, `USER_REVOKED`, `USER_REVOKED_OTHERS`, `ADMIN_REVOKED`, `ADMIN_FORCED_RESET`, `TOKEN_REUSE`, `PASSWORD_RESET`, `PASSWORD_CHANGE`, `ACCOUNT_DISABLED`, `EXPIRED`.

---

## 4. Kiến trúc Khôi phục Mật khẩu & Quản lý Mật khẩu

### 4.1 Luồng Quên mật khẩu & Đặt lại mật khẩu (Forgot / Reset Password)
1. **Yêu cầu khôi phục (`POST /api/v1/auth/forgot-password`):**
   - Kiểm tra Rate Limit đa tầng (IP `5/phút` và Email `5/5 phút` trên cả sliding-window bộ nhớ và bảng PostgreSQL `rate_limit_buckets`).
   - Tìm người dùng theo `lower(email)`. Nếu tồn tại và `is_active = True`:
     - Thu hồi mọi token đặt lại chưa dùng trước đó của user (`revoked_at = now`).
     - Sinh raw token CSPRNG `secrets.token_urlsafe(48)`, chỉ lưu **SHA-256 hex** (`token_hash`) vào bảng `password_reset_tokens` với `expires_at = now + PASSWORD_RESET_EXPIRE_MINUTES` (mặc định `20 phút`, giới hạn cấu hình `15..30 phút`).
     - Ghi `AuditLog(action="PASSWORD_RESET_REQUESTED")` (không chứa token).
     - Gửi email HTML + text mang thương hiệu SmartWMS 3D kèm liên kết `{FRONTEND_BASE_URL}/reset-password?token={raw_token}`. Mọi lỗi kết nối SMTP đều được bắt và ghi log an toàn (ẩn token), **không bao giờ** làm lộ lỗi `500` ra API.
   - Nếu email không tồn tại hoặc tài khoản bị vô hiệu hóa: thực hiện `asyncio.sleep(0.02)` cân bằng thời gian và trả về cùng phản hồi `200 OK` trung tính (`"Nếu email tồn tại trong hệ thống, hướng dẫn đặt lại mật khẩu đã được gửi."`).
2. **Xác thực liên kết (`GET /api/v1/auth/reset-password/validate?token=...`):**
   - Hash token bằng SHA-256, kiểm tra chưa dùng (`used_at IS NULL`), chưa bị thu hồi (`revoked_at IS NULL`), còn hạn (`expires_at > now`), và user còn `is_active = True`. Trả `400 RESET_TOKEN_INVALID` hoặc `400 RESET_TOKEN_EXPIRED` nếu không đạt.
3. **Đặt lại mật khẩu (`POST /api/v1/auth/reset-password`):**
   - Khóa dòng `PasswordResetToken` bằng `SELECT ... FOR UPDATE` để chống dùng lặp song song (*race condition*).
   - Kiểm tra độ mạnh (`validate_password_strength`) và lịch sử mật khẩu (`ensure_password_not_reused` đối chiếu hash hiện tại + `5` bản ghi gần nhất trong `password_history`).
   - Lưu hash cũ vào `password_history`, cập nhật `password_hash` (Argon2id), `password_changed_at = now`, đặt `must_change_password = False`, tăng `token_version += 1`.
   - Đánh dấu `used_at = now` + `used_ip`, thu hồi các reset token còn lại, và **thu hồi toàn bộ `UserSession` + `RefreshToken`** (`revoke_reason = 'PASSWORD_RESET'`).

### 4.2 Dịch vụ Gửi Email (SMTP & Non-Production Dev Email Sink)
- `backend/app/infrastructure/email/email_service.py` định tuyến gửi thư theo `EMAIL_DELIVERY_MODE` (`auto | smtp | dev_sink | disabled`):
  - **Production (`APP_ENV=production`):** Sử dụng `smtplib.SMTP` / `smtplib.SMTP_SSL` qua `asyncio.to_thread`. Cấu hình `ENABLE_DEV_EMAIL_SINK=true` hoặc `EMAIL_DELIVERY_MODE=dev_sink` trong Production bị `Settings.validate_security_posture` từ chối khởi động ngay lập tức.
  - **Development / Test (`APP_ENV != production`):** Khi chưa cấu hình `SMTP_HOST`, email được ghi vào `DevEmailSink` (bộ đệm vòng 200 phần tử an toàn luồng + tệp JSON trong `DEV_EMAIL_SINK_DIR`, mặc định `backend/.dev_emails/`) để phục vụ kiểm thử tự động qua `GET /api/v1/dev/emails` và `DELETE /api/v1/dev/emails`. Trên Production, router `/api/v1/dev/emails` trả về `404 Not Found`.

### 4.3 Đổi mật khẩu & Quản trị viên Ép đổi mật khẩu
- **Đổi mật khẩu (`POST /api/v1/auth/change-password`):** Cho phép gọi kể cả khi `must_change_password=True` (dùng `get_current_active_user` trực tiếp, không qua `require_permissions`). Sau khi xác thực mật khẩu hiện tại, độ mạnh và `password_history`, hệ thống cập nhật mật khẩu, tăng `token_version += 1`, **thu hồi toàn bộ phiên trên các thiết bị khác** (`revoke_reason='PASSWORD_CHANGE'`), đồng thời cấp lại cặp Access/Refresh cookie & token mới cho phiên hiện tại để người dùng không bị văng khỏi trình duyệt đang thao tác.
- **Ép đặt lại mật khẩu bởi Admin (`POST /api/v1/users/{user_id}/force-password-reset`, quyền `user:update`):**
  - Quản trị viên **không bao giờ** xem được hoặc tự đặt mật khẩu dạng văn bản rõ cho người dùng.
  - Hỗ trợ 3 chế độ: `require_change` (đặt `must_change_password = True`), `send_reset_link` (gửi email single-use token 20 phút — bị từ chối `400 ACCOUNT_DISABLED` nếu user đang bị khóa), hoặc `both`. Mặc định thu hồi toàn bộ phiên (`revoke_sessions=True`, `revoke_reason='ADMIN_FORCED_RESET'`).
  - Khi `must_change_password = True`, mọi endpoint nghiệp vụ bảo vệ bởi `require_permissions(...)` đều chặn với `403 PASSWORD_CHANGE_REQUIRED`, các kênh WebSocket đóng với mã `4403`, và Frontend `ProtectedRoute` chuyển hướng người dùng về trang độc lập `/force-change-password` (nằm ngoài `MainLayout` để không kích hoạt header/notification API khi chưa đổi mật khẩu).

---

## 5. Tích hợp RBAC Động & Phạm vi Dữ liệu Theo Kho (Warehouse Data Scope)

### 5.1 Chính sách Làm mới Quyền & Thu hồi Tức thì
- **Khi vai trò thay đổi (`POST /api/v1/users/{id}/roles`):** Backend ghi lại `user_roles`, tăng `users.token_version += 1` và ghi `AuditLog(ROLE_ASSIGN)`. Token cũ bị từ chối `401 TOKEN_REVOKED` ngay ở request tiếp theo.
- **Khi quyền trong vai trò thay đổi hoặc tài khoản bị khóa (`is_active = False`):**
  - `update_user(is_active=False)` và `revoke_user_tokens` đồng bộ thu hồi cả `user_sessions` (`ACCOUNT_DISABLED` / `ADMIN_REVOKED`), `refresh_tokens` và tăng `token_version += 1`.
  - Mọi request hợp lệ đều tải lại quyền từ `user_roles -> role_permissions -> permissions` và phạm vi kho từ `user_warehouses` qua `load_user_with_rbac_and_scope`.

### 5.2 Cơ chế Kiểm soát Phạm vi Kho (`user_warehouses`)
- **Quy tắc suy diễn phạm vi (`CurrentUser.has_global_warehouse_scope`):**
  - Người dùng giữ vai trò `SUPER_ADMIN` **hoặc** có `0` dòng trong bảng `user_warehouses` -> **Phạm vi Toàn hệ thống** (`has_global_warehouse_scope = True`), đảm bảo tương thích hoàn toàn với 7 tài khoản demo mặc định.
  - Người dùng không phải `SUPER_ADMIN` và có `>= 1` dòng trong `user_warehouses` -> **Phạm vi Giới hạn theo Kho** (`warehouse_ids`).
- **Thực thi tại Backend (`app/api/dependencies/auth.py` & Routers/Services):**
  - **Endpoint danh sách / tổng hợp:** Hàm `resolve_scoped_warehouse_ids(actor, requested_warehouse_id)` tự động lọc theo `actor.warehouse_ids` khi không truyền `warehouse_id`; nếu truyền `warehouse_id` ngoài phạm vi sẽ ném `403 Forbidden (SCOPE_FORBIDDEN)`.
  - **Endpoint chi tiết theo ID (`enforce_warehouse_scope`):** Kiểm tra `warehouse_id` sở hữu của thực thể (`Warehouses`, `Zones/Racks/Levels/Bins`, `InventoryStocks`, `Adjustments`, `Inbound/Outbound/SalesOrders`, `PickTasks`, `QualityInspections`, `CycleCounts`, `OptimizationRuns`, `Alerts`, `PurchaseRequisitions/Orders`, `OperationalExceptions/SLA`, `StockTransfers` nguồn/đích). Vi phạm trả về `403 SCOPE_FORBIDDEN`.
  - **WebSocket (`app/api/ws.py`):** `_authenticate_ws` kiểm tra quyền + `must_change_password` + trạng thái hoạt động của `sid` (`user_sessions`) + phạm vi kho cho `/ws/warehouse/{warehouse_id}` và `/ws/optimization/{run_id}`, đóng kết nối với mã `4403` nếu vượt phạm vi hoặc `4401` nếu phiên đã bị thu hồi.

---

## 6. Kế hoạch Di chuyển & Tương thích Ngược (Migration Plan)

Quá trình nâng cấp từ nền tảng JWT/RBAC hiện hữu lên kiến trúc Xác thực, Khôi phục Tài khoản & Quản lý Phiên hoàn chỉnh được thực thi tăng dần, **không tạo hệ thống xác thực song song và không làm gián đoạn 7 tài khoản hiện có**:

1. **Giai đoạn 1 — Mở rộng Lược đồ CSDL (`alembic revision 20261209_06`):**
   - Bổ sung cột `users.must_change_password` (`DEFAULT FALSE`) và `users.password_changed_at` (`NULL`) để mọi tài khoản hiện có tiếp tục đăng nhập bình thường.
   - Bổ sung cột `refresh_tokens.session_id` (`NULL`, `FK -> user_sessions.id`) và `refresh_tokens.remember_me` (`DEFAULT FALSE`) để các refresh token cũ vẫn hợp lệ theo chuẩn tương thích ngược.
   - Tạo 4 bảng mới `user_sessions`, `password_reset_tokens`, `password_history`, `user_warehouses` cùng các chỉ mục tối ưu.
2. **Giai đoạn 2 — Backend Auth, Recovery, Session & Warehouse Scope:**
   - Giữ nguyên Argon2id, bảng `users`/`roles`/`permissions` và chế độ nhận `Authorization: Bearer` cho CLI/test tự động; bổ sung phát hành cookie `HttpOnly` song hành.
   - Triển khai Forgot/Reset password (token 48B băm SHA-256, TTL 20 phút, SMTP + Dev Email Sink), Change Password kèm kiểm tra 5 mật khẩu gần nhất, Admin Force Password Reset, quản lý phiên và cưỡng chế `user_warehouses` ở REST + WebSocket.
3. **Giai đoạn 3 — Frontend SPA (`credentials: "include"`, Zero-LocalStorage):**
   - Loại bỏ lưu trữ token khỏi `localStorage`/`sessionStorage`; bổ sung giao diện Đăng nhập nâng cao, Quên/Đặt lại mật khẩu, Đổi mật khẩu bắt buộc, Bảo mật & Phiên đăng nhập (`/account/security`) và bảng điều khiển bảo mật Quản trị viên (`/users`).
4. **Giai đoạn 4 — Kiểm định Tự động & Cập nhật Tài liệu:**
   - Xác minh toàn bộ 80 bài test Backend (`pytest`), 42 bài test Frontend (`Vitest`), 9 luồng trình duyệt thật (`Playwright Chromium`), cùng bộ 6 tài liệu kiến trúc/bảo mật/API/CSDL/hướng dẫn/kiểm thử.

---

## 7. Các Giới hạn Còn lại & Khuyến nghị Vận hành Production

- **HTTPS & `COOKIE_SECURE`:** `COOKIE_SECURE` tự động là `false` khi `APP_ENV=development` và `true` khi `APP_ENV=production`. Khi triển khai Docker cục bộ qua HTTP không có TLS reverse proxy, cần bật reverse proxy HTTPS hoặc cấu hình tường minh `COOKIE_SECURE=false`.
- **Rate Limiting Phân tán:** Chế độ phân tán sử dụng bảng PostgreSQL `UNLOGGED TABLE rate_limit_buckets`; với hệ thống không dùng PostgreSQL sẽ tự dự phòng về bộ đếm trong bộ nhớ tiến trình (`SlidingWindowRateLimiter`).
- **Hộp thư Dev Email Sink:** Chỉ hoạt động khi `APP_ENV != "production"` (`backend/.dev_emails`); trên Production bắt buộc cấu hình máy chủ SMTP thật (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USE_TLS`/`SMTP_USE_SSL`, `SMTP_USERNAME`, `SMTP_PASSWORD`) và `FRONTEND_BASE_URL` HTTPS.
