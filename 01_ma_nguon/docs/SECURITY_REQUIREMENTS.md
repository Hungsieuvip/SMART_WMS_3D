# YÊU CẦU BẢO MẬT HỆ THỐNG (SECURITY REQUIREMENTS)

**Dự án:** SmartWMS 3D — Hệ thống Quản lý Kho Thông minh, Truy xuất Lô hàng & Bản sao số 3D  
**Phiên bản tài liệu:** 2.0  
**Phạm vi áp dụng:** Backend API (`FastAPI`), PostgreSQL (`alembic 20261209_06`), Frontend SPA (`React/Vite`), Email Delivery & WebSocket

---

## 1. Mô hình Đe dọa & Biện pháp Giảm thiểu (Threat Model & Mitigations)

| Mã mối đe dọa | Kịch bản Tấn công / Rủi ro | Biện pháp Kiểm soát Đã Triển khai | Thành phần Thực thi |
| :--- | :--- | :--- | :--- |
| **THR-01** | **Dò quét tài khoản / Mật khẩu (Brute-force & Credential Stuffing)** | Rate limit 2 lớp: theo IP (`30/phút`) và theo cặp `IP + identifier` (`10/phút`); kết hợp in-memory sliding window và bảng PostgreSQL UNLOGGED `rate_limit_buckets`. Phản hồi `401 INVALID_CREDENTIALS` đồng nhất kèm xác minh giả Argon2id (`_DUMMY_HASH`) chống suy đoán qua độ trễ (*Timing Attack*). | `auth.py`, `auth_service.py`, `rate_limit.py`, `password_hasher.py` |
| **THR-02** | **Dò email hợp lệ qua Quên mật khẩu (Email Enumeration)** | `POST /auth/forgot-password` luôn trả `200 OK` cùng thông báo trung tính bất kể email tồn tại, bị khóa, hay gửi SMTP lỗi; bù độ trễ `asyncio.sleep(0.02)` cho nhánh không tồn tại; rate limit `5/phút` theo IP và `5/5 phút` theo email. | `auth.py`, `auth_service.py` |
| **THR-03** | **Đánh cắp Token qua XSS (`localStorage` theft)** | Loại bỏ hoàn toàn lưu trữ token trong `localStorage`/`sessionStorage`; toàn bộ Access JWT và Refresh Token được gắn qua cookie `HttpOnly` mà JavaScript không đọc được. | `httpClient.ts`, `auth.py` |
| **THR-04** | **Tấn công CSRF (Cross-Site Request Forgery)** | Cookie dùng `SameSite=lax` (có thể cấu hình `strict`), giới hạn `Path` hẹp (`/api/v1` và `/api/v1/auth`), `CORS_ORIGINS` cấm tuyệt đối wildcard `*` khi bật `allow_credentials=True`. | `config.py`, `main.py`, `auth.py` |
| **THR-05** | **Đánh cắp & Phát lại Refresh Token (Token Replay)** | Refresh token dạng `rt_<48B CSPRNG>`, chỉ lưu SHA-256 hex trong DB; xoay vòng dưới khóa `SELECT ... FOR UPDATE`; nếu phát hiện token đã bị thu hồi gửi lại, lập tức thu hồi cả `family_id` và `UserSession` (`TOKEN_REUSE`) và xóa cookie. | `auth_service.py`, `jwt_provider.py` |
| **THR-06** | **Chiếm quyền dài hạn sau đổi/khóa tài khoản (Stale Sessions)** | Mọi request REST/WS kiểm tra trực tiếp `users.is_active`, `users.token_version` và `user_sessions.revoked_at` trong DB. Đổi mật khẩu thu hồi tất cả phiên khác; đặt lại mật khẩu & khóa tài khoản thu hồi toàn bộ phiên. | `dependencies/auth.py`, `ws.py`, `user_rbac_service.py` |
| **THR-07** | **Đánh cắp / Tái sử dụng Link Đặt lại Mật khẩu** | Token đặt lại dùng `secrets.token_urlsafe(48)`, chỉ lưu SHA-256 hex (`password_reset_tokens`), hết hạn sau `20 phút` (`15..30 phút`), tiêu thụ đơn lần dưới khóa `FOR UPDATE` (`used_at`), hủy toàn bộ token cũ khi phát hành token mới. | `auth_service.py`, `identity.py` |
| **THR-08** | **Leo thang Đặc quyền & Truy cập Chéo Kho (IDOR / Cross-Warehouse)** | `require_permissions` kiểm tra tập quyền sống từ DB và chặn khi `must_change_password=True`; `enforce_warehouse_scope` & `resolve_scoped_warehouse_ids` cưỡng chế `user_warehouses` ở mọi router/service/WebSocket (`403 SCOPE_FORBIDDEN` / WS `4403`). | `dependencies/auth.py`, `ws.py`, all domain routers |
| **THR-09** | **Rò rỉ Token/Mật khẩu qua Log hoặc API Response** | `SensitiveDataFilter` tự động che `[REDACTED]` cho `Bearer`, query `?token=...` và khóa nhạy cảm; Dev Email Sink cấm tuyệt đối khi `APP_ENV=production` (`404` & validator chặn khởi động); quản trị viên không bao giờ xem/đặt mật khẩu rõ của user. | `logging.py`, `config.py`, `dev_emails.py`, `user_rbac_service.py` |

---

## 2. Yêu cầu Mật mã & Chính sách Mật khẩu (Cryptography & Password Policy)

### 2.1 Băm Mật khẩu & Token
- **Mật khẩu người dùng:** Băm bằng **Argon2id** (`argon2.PasswordHasher()` từ `argon2-cffi`), thực thi bất đồng bộ qua `asyncio.to_thread` để không nghẽn event loop.
- **Refresh Token & Password Reset Token:** Sinh từ bộ sinh số ngẫu nhiên mật mã học `secrets.token_urlsafe(48)` (384 bit entropy); chỉ lưu giá trị băm **SHA-256 (64 ký tự hex)** trong cột `refresh_tokens.token_hash` và `password_reset_tokens.token_hash`.
- **Access JWT & WebSocket Ticket:** Ký số bằng `HS256` với `JWT_SECRET_KEY` (bắt buộc tối thiểu 32 ký tự và không chứa chuỗi mẫu trên Production).

### 2.2 Chính sách Độ mạnh & Lịch sử Mật khẩu (`password_policy.py`)
Áp dụng đồng nhất trên `POST /users`, `POST /auth/change-password`, `POST /auth/reset-password` và phản hồi trực quan tại Frontend (`PasswordStrengthMeter.tsx`):

1. **Độ dài:** Từ `8` đến `128` ký tự.
2. **Độ phức tạp bắt buộc:** Phải chứa đồng thời tối thiểu:
   - `1` chữ cái viết hoa (`A–Z`)
   - `1` chữ cái viết thường (`a–z`)
   - `1` chữ số (`0–9`)
   - `1` ký tự đặc biệt (`[^A-Za-z0-9\s]`)
3. **Ký tự cấm:** Không chứa ký tự điều khiển (`ord < 32` hoặc `ord == 127`).
4. **Chống chứa định danh:** Không được chứa `username` hoặc phần local-part của `email` (khi độ dài >= 3 ký tự, không phân biệt hoa thường).
5. **Chống tái sử dụng (`password_history`):** Mật khẩu mới không được trùng với mật khẩu hiện tại và `PASSWORD_HISTORY_COUNT` (`5`) mật khẩu gần nhất (xác minh qua `verify_password_async`, từ chối với `400 Bad Request`, mã lỗi `PASSWORD_REUSE_NOT_ALLOWED`). Hệ thống tự động giữ tối thiểu 5 bản ghi lịch sử gần nhất và dọn các bản ghi cũ dư thừa.

---

## 3. Chính sách Cookie, CORS & Phiên Đăng nhập

| Tham số | Giá trị Mặc định (Dev) | Giá trị Bắt buộc / Mặc định (Production) | Mô tả Bảo mật |
| :--- | :--- | :--- | :--- |
| `ACCESS_COOKIE_NAME` | `wms_access_token` | `wms_access_token` | Cookie chứa Access JWT, `Path=/api/v1`, `HttpOnly=True` |
| `REFRESH_COOKIE_NAME` | `wms_refresh_token` | `wms_refresh_token` | Cookie chứa Refresh Token, `Path=/api/v1/auth`, `HttpOnly=True` |
| `COOKIE_SAMESITE` | `lax` | `lax` (hoặc `strict`) | Chống CSRF cho các request cross-site |
| `COOKIE_SECURE` | `None` (tự thành `False`) | `None` (tự thành `True`) | Chỉ truyền cookie qua HTTPS trên Production |
| `NORMAL_SESSION_EXPIRE_HOURS` | `12` | `12` (range `1..720`) | Thời hạn tối đa phía Server khi `remember_me=false` (cookie là session cookie) |
| `REMEMBER_ME_EXPIRE_DAYS` | `30` | `30` (range `1..365`) | Thời hạn cookie & `user_sessions` khi `remember_me=true` |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Danh sách origin chính xác | Cấm tuyệt đối `*` vì `allow_credentials=True` |

---

## 4. Chính sách Giới hạn Tốc độ (Rate Limiting)

Hệ thống kết hợp `SlidingWindowRateLimiter` (in-memory, có tự động dọn khóa cũ theo `max_keys=10_000`) và `check_distributed_rate_limit` (PostgreSQL `UNLOGGED TABLE rate_limit_buckets`, sử dụng `INSERT ... ON CONFLICT DO UPDATE` + `commit()` ngay lập tức để không bị rollback vô hiệu hóa khi request trả về `401`/`400`):

| Endpoint | Scope / Khóa đếm | Ngưỡng Mặc định | Cửa sổ | Mã lỗi HTTP |
| :--- | :--- | :--- | :--- | :--- |
| `POST /api/v1/auth/login` | `auth_login` (Client IP) | `30` (`LOGIN_RATE_LIMIT_PER_MINUTE`) | `60s` | `429 RATE_LIMIT_EXCEEDED` |
| `POST /api/v1/auth/login` | `auth_login_acct` (`IP:username`) | `10` (`LOGIN_ACCOUNT_RATE_LIMIT_PER_MINUTE`) | `60s` | `429 RATE_LIMIT_EXCEEDED` |
| `POST /api/v1/auth/refresh` | `auth_refresh` (Client IP) | `max(60, login_limit * 2)` (`60`) | `60s` | `429 RATE_LIMIT_EXCEEDED` |
| `POST /api/v1/auth/change-password` | `auth_chpwd` (`user_id:IP`) | `10` | `60s` | `429 RATE_LIMIT_EXCEEDED` |
| `POST /api/v1/auth/forgot-password` | `auth_forgot_ip` (Client IP) | `5` (`FORGOT_PASSWORD_RATE_LIMIT_PER_MINUTE`) | `60s` | `429 RATE_LIMIT_EXCEEDED` |
| `POST /api/v1/auth/forgot-password` | `auth_forgot_email` (Email chuẩn hóa) | `5` (`FORGOT_PASSWORD_RATE_LIMIT_PER_MINUTE`) | `300s` | `429 RATE_LIMIT_EXCEEDED` |
| `GET /api/v1/auth/reset-password/validate` | `auth_reset_validate` (Client IP) | `20` | `60s` | `429 RATE_LIMIT_EXCEEDED` |
| `POST /api/v1/auth/reset-password` | `auth_reset` (Client IP) | `10` (`RESET_PASSWORD_RATE_LIMIT_PER_MINUTE`) | `60s` | `429 RATE_LIMIT_EXCEEDED` |

---

## 5. Bảo vệ Nhật ký, Email & Kiểm định Cấu hình Production

### 5.1 Che giấu Dữ liệu Nhạy cảm trong Log (`app/core/logging.py`)
`SensitiveDataFilter` được gắn vào root logger, xử lý cả `record.msg` và `record.args` (chuỗi, dict, list, tuple):
- Che giá trị sau `Bearer ...` thành `Bearer [REDACTED]`.
- Che tham số truy vấn URL `token=`, `reset_token=`, `access_token=`, `refresh_token=`, `ticket=` thành `...=[REDACTED]`.
- Che cặp key-value chứa `password`, `passwd`, `secret`, `token`, `jwt`, `api_key`, `authorization` thành `[REDACTED]`.

### 5.2 Quy tắc An toàn Email & Dev Sink
- Email khôi phục mật khẩu **chỉ** gửi liên kết chứa single-use token (`{FRONTEND_BASE_URL}/reset-password?token=...`), tuyệt đối không gửi mật khẩu dạng văn bản rõ hoặc sinh mật khẩu tạm qua email.
- Trên môi trường không phải Production (`APP_ENV != "production"`), nếu không cấu hình `SMTP_HOST`, email được ghi vào `DevEmailSink` (`backend/.dev_emails/` đã nằm trong `.gitignore`).
- Trên Production (`APP_ENV=production`), `Settings.validate_security_posture` từ chối khởi động nếu `ENABLE_DEV_EMAIL_SINK=true` hoặc `EMAIL_DELIVERY_MODE=dev_sink`; các route `/api/v1/dev/emails` luôn trả `404 Not Found`.

### 5.3 Kiểm định Khởi động Production (`Settings.validate_security_posture`)
Backend tự động nâng `ValueError` và ngừng khởi động nếu `APP_ENV=production` vi phạm bất kỳ điều kiện nào:
1. `APP_DEBUG=true`
2. `CORS_ORIGINS` rỗng hoặc chứa `*`
3. `ENABLE_DEV_EMAIL_SINK=true` hoặc `EMAIL_DELIVERY_MODE=dev_sink`
4. `JWT_SECRET_KEY` < 32 ký tự hoặc chứa từ khóa mẫu (`change-me`, `dev-local`, `secret-key-here`, `example`)
5. `QR_HMAC_SECRET` < 16 ký tự hoặc chứa từ khóa mẫu

---

## 6. Danh mục Biến Môi trường Bảo mật, Xác thực & Email

| Biến môi trường | Mặc định | Mô tả |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Môi trường chạy (`development` \| `production`) |
| `JWT_SECRET_KEY` | *(dev placeholder)* | Khóa bí mật ký HS256 (`>= 32` ký tự trên Production) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Thời hạn Access JWT (phút) |
| `NORMAL_SESSION_EXPIRE_HOURS` | `12` | Thời hạn phiên thường khi không tích Remember Me (giờ, `1..720`) |
| `REMEMBER_ME_EXPIRE_DAYS` | `30` | Thời hạn phiên Remember Me (ngày, `1..365`) |
| `ACCESS_COOKIE_NAME` | `wms_access_token` | Tên HttpOnly cookie chứa Access Token |
| `REFRESH_COOKIE_NAME` | `wms_refresh_token` | Tên HttpOnly cookie chứa Refresh Token |
| `COOKIE_SAMESITE` | `lax` | Chính sách SameSite (`lax` \| `strict` \| `none`) |
| `COOKIE_SECURE` | `None` (auto) | Ép cờ `Secure` trên cookie (`True` mặc định ở Production) |
| `PASSWORD_RESET_EXPIRE_MINUTES` | `20` | Thời hạn hiệu lực của liên kết đặt lại mật khẩu (phút, `15..30`) |
| `PASSWORD_HISTORY_COUNT` | `5` | Số mật khẩu gần nhất bị cấm dùng lại (`0..24`) |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | `30` | Giới hạn `/auth/login` theo IP/phút |
| `LOGIN_ACCOUNT_RATE_LIMIT_PER_MINUTE` | `10` | Giới hạn `/auth/login` theo `IP + username`/phút |
| `FORGOT_PASSWORD_RATE_LIMIT_PER_MINUTE` | `5` | Giới hạn `/auth/forgot-password` (IP/phút & Email/5 phút) |
| `RESET_PASSWORD_RATE_LIMIT_PER_MINUTE` | `10` | Giới hạn `/auth/reset-password` theo IP/phút |
| `FRONTEND_BASE_URL` | `http://localhost:5173` | URL gốc để tạo liên kết `/reset-password?token=...` trong email |
| `EMAIL_DELIVERY_MODE` | `auto` | Chế độ gửi mail: `auto` \| `smtp` \| `dev_sink` \| `disabled` |
| `ENABLE_DEV_EMAIL_SINK` | `true` (dev) | Bật/tắt DevEmailSink ở chế độ `auto` (cấm ở Production) |
| `DEV_EMAIL_SINK_DIR` | `""` (`backend/.dev_emails`) | Thư mục lưu tệp JSON DevEmailSink ở non-production |
| `SMTP_HOST`, `SMTP_PORT` | `""`, `587` | Máy chủ & cổng SMTP |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | `""`, `""` | Thông tin đăng nhập SMTP |
| `SMTP_USE_TLS`, `SMTP_USE_SSL` | `true`, `false` | Bật STARTTLS (cổng 587) hoặc SMTPS SSL (cổng 465) |
| `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` | `no-reply@smartwms.local`, `SmartWMS 3D Security` | Địa chỉ và tên hiển thị người gửi email |
