# KẾ HOẠCH KIỂM THỬ BẢO MẬT, XÁC THỰC & KHÔI PHỤC TÀI KHOẢN (SECURITY TEST PLAN)

**Dự án:** SmartWMS 3D — Hệ thống Quản lý Kho Thông minh, Truy xuất Lô hàng & Bản sao số 3D  
**Phiên bản tài liệu:** 2.0  
**Tài liệu liên quan:** [AUTHENTICATION_ARCHITECTURE.md](./AUTHENTICATION_ARCHITECTURE.md) · [SECURITY_REQUIREMENTS.md](./SECURITY_REQUIREMENTS.md) · [API_SPECIFICATION.md](./API_SPECIFICATION.md)

---

## 1. Mục tiêu & Chiến lược Kiểm thử

Kế hoạch kiểm thử này xác minh toàn diện độ an toàn, tính đúng đắn và khả năng tương thích ngược của hệ thống Xác thực, Khôi phục Tài khoản, Quản lý Phiên, Remember Me, RBAC động và Phạm vi Dữ liệu Kho across 3 tầng:
1. **Backend Integration & Security Tests (`pytest` trên PostgreSQL `wms_test_db`):** Chạy `alembic downgrade base && alembic upgrade head`, seed đầy đủ 65 bảng `public` + 11 bảng `analytics`, 7 vai trò, 86 quyền, 7 tài khoản demo, và cô lập từng test bằng SAVEPOINT rollback.
2. **Frontend Unit & Component Tests (`Vitest` + `React Testing Library` + `jsdom`):** Kiểm thử `httpClient.ts` (HttpOnly cookie `credentials: "include"`, khóa refresh đa request), `AuthContext`, `LoginPage`, `ForgotPasswordPage`, `ResetPasswordPage`, `ForceChangePasswordPage`, `AccountSecurityPage`, `PasswordStrengthMeter`.
3. **End-to-End Browser Security Tests (`Playwright Chromium`):** Xác minh luồng thực tế từ giao diện web, persistence cookie qua đóng/mở lại `BrowserContext`, Dev Email Sink, thu hồi phiên và vô hiệu hóa tài khoản.

---

## 2. Cấu hình Môi trường & Xác minh Email (SMTP / Dev Email Sink)

- **PostgreSQL Test DB:** `TEST_DATABASE_URL=postgresql+asyncpg://wms_user:...@localhost:5432/wms_test_db`.
- **Cô lập Trạng thái giữa Các Test (`backend/tests/conftest.py`):**
  - Fixture `client` tự động gọi `reset_all_rate_limiters()` và `dev_email_sink.clear()` trước và sau mỗi test.
- **Chiến lược Kiểm thử Email Khôi phục Mật khẩu:**
  1. **Mặc định Test / Dev (`EMAIL_DELIVERY_MODE=auto`, không set `SMTP_HOST`):** `send_email()` tự động ghi vào `DevEmailSink` (bộ đệm bộ nhớ + tệp JSON trong `backend/.dev_emails/`), cho phép cả `pytest` (in-process) và `Playwright` (multi-process) truy xuất liên kết reset qua `GET /api/v1/dev/emails?recipient=...` mà **không làm rò rỉ token** trong API `/auth/forgot-password` hay log.
  2. **Kiểm thử Giao thức SMTP (`SMTP_HOST` được cấu hình):** Dùng monkeypatch/mock `smtplib.SMTP` / `smtplib.SMTP_SSL` kiểm tra gửi cả phần `text/plain` và `text/html` theo cấu hình env var (`SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `SMTP_FROM_*`).
  3. **Kiểm thử Chặn Production:** Xác minh `Settings(app_env="production", enable_dev_email_sink=True, ...)` ném `ValueError` và `/api/v1/dev/emails` trả `404` khi `APP_ENV=production`.

---

## 3. Ma trận Bao phủ Kiểm thử theo Tiêu chí Nghiệm thu (Acceptance Criteria Coverage Matrix)

| ID | Kịch bản Kiểm thử | Điều kiện / Hành động | Kết quả Kỳ vọng (Assertions) | Bộ Test Phụ trách |
| :--- | :--- | :--- | :--- | :--- |
| **SEC-01** | **Đăng nhập hợp lệ (Username & Email)** | `POST /auth/login` với `mgr_kho` và `MANAGER@smartwms.vn` (không phân biệt hoa thường) | `200 OK`, trả `user` + tokens + gắn `Set-Cookie: wms_access_token` (`HttpOnly`, `Path=/api/v1`) và `wms_refresh_token` (`HttpOnly`, `Path=/api/v1/auth`). | `test_auth_and_rbac.py`, `test_auth_recovery_and_sessions.py`, `auth_recovery_sessions.spec.ts` |
| **SEC-02** | **Sai thông tin đăng nhập & Chống dò tài khoản** | Đăng nhập với username không tồn tại vs sai mật khẩu | Cả hai đều trả `401 INVALID_CREDENTIALS` với thông báo giống hệt; thực thi `_DUMMY_HASH` cân bằng thời gian. | `test_auth_and_rbac.py`, `test_auth_recovery_and_sessions.py` |
| **SEC-03** | **Đăng nhập tài khoản bị khóa** | Đăng nhập với tài khoản `is_active=false` | Trả `401 ACCOUNT_DISABLED`; không tạo `UserSession` hay gắn cookie. | `test_auth_recovery_and_sessions.py`, `auth_recovery_sessions.spec.ts` |
| **SEC-04** | **Remember Me — Checked vs Unchecked & Khởi động lại trình duyệt** | Đăng nhập với `remember_me=false` vs `remember_me=true`; kiểm tra `Max-Age` và giả lập đóng/mở lại Playwright `BrowserContext` | `remember_me=false`: `wms_refresh_token` là session cookie (không `Max-Age`), DB `expires_at ~ +12h`, đóng/mở browser quay về `/login`. `remember_me=true`: cookie có `Max-Age=2592000` (30 ngày), DB `expires_at ~ +30d`, đóng/mở browser giữ nguyên phiên. | `test_auth_recovery_and_sessions.py`, `auth_recovery_sessions.spec.ts` |
| **SEC-05** | **Forgot Password — Email hợp lệ & Email không tồn tại** | `POST /auth/forgot-password` với email hợp lệ vs email lạ | Cả hai trả `200 OK` cùng payload trung tính; chỉ email hợp lệ sinh 1 bản ghi SHA-256 trong `password_reset_tokens` và 1 email trong `DevEmailSink`; response & logs không chứa raw token. | `test_auth_recovery_and_sessions.py`, `auth_recovery_sessions.spec.ts` |
| **SEC-06** | **Reset Token không hợp lệ, đã hết hạn hoặc tái sử dụng** | `GET /auth/reset-password/validate` & `POST /auth/reset-password` với token sai, token quá hạn (`expires_at < now`), và token đã dùng (`used_at != null`) | Token sai/đã dùng -> `400 RESET_TOKEN_INVALID`; token hết hạn -> `400 RESET_TOKEN_EXPIRED`; mật khẩu không thay đổi. | `test_auth_recovery_and_sessions.py`, `auth_recovery_ui.test.tsx` |
| **SEC-07** | **Đặt lại mật khẩu thành công & Thu hồi toàn bộ phiên** | `POST /auth/reset-password` với token hợp lệ + mật khẩu mạnh mới | `200 OK`, mật khẩu mới đăng nhập thành công, mật khẩu cũ thất bại, token bị đánh dấu `used_at`, **tất cả `UserSession` và `RefreshToken` cũ trả `401 TOKEN_REVOKED`**. | `test_auth_recovery_and_sessions.py`, `auth_recovery_sessions.spec.ts` |
| **SEC-08** | **Đổi mật khẩu, Chính sách độ mạnh & Chống dùng lại lịch sử** | `POST /auth/change-password`: (a) mật khẩu yếu, (b) trùng mật khẩu hiện tại / 5 mật khẩu gần nhất, (c) mật khẩu mới hợp lệ khi có nhiều phiên đang mở | (a) `400 WEAK_PASSWORD`; (b) `400 PASSWORD_REUSE_NOT_ALLOWED`; (c) `200 OK`, phiên hiện tại nhận cookie/token mới và tiếp tục hoạt động, **các phiên khác bị thu hồi (`PASSWORD_CHANGE`)**. | `test_auth_recovery_and_sessions.py`, `auth_recovery_ui.test.tsx`, `auth_recovery_sessions.spec.ts` |
| **SEC-09** | **Admin Ép Đặt lại Mật khẩu (`force-password-reset`)** | Admin gọi `POST /users/{id}/force-password-reset` (`require_change` / `send_reset_link` / `both`) | User đăng nhập nhận `must_change_password=true`; mọi endpoint nghiệp vụ trả `403 PASSWORD_CHANGE_REQUIRED`, WS trả `4403`, Frontend chuyển hướng `/force-change-password`; sau khi đổi mật khẩu được mở khóa bình thường. | `test_auth_recovery_and_sessions.py` |
| **SEC-10** | **Refresh Token Rotation & Phát hiện Tái sử dụng (Token Reuse)** | Dùng `rt_1` xoay sang `rt_2`, sau đó cố gửi lại `rt_1` | Lần 1 (`rt_1 -> rt_2`) thành công `200 OK`; lần 2 (replay `rt_1`) trả `401 TOKEN_REVOKED`, xóa cookies và **thu hồi cả `rt_2` lẫn `UserSession` (`TOKEN_REUSE`)**. | `test_auth_and_rbac.py`, `test_auth_recovery_and_sessions.py`, `auth_and_client.test.tsx` |
| **SEC-11** | **Logout đơn phiên vs Logout All & Quản lý Phiên** | `POST /auth/logout`, `POST /auth/logout-all`, `GET /auth/sessions`, `DELETE /auth/sessions/{id}`, `POST /auth/sessions/revoke-others` | Logout đơn phiên giữ phiên thiết bị khác; `revoke-others` giữ phiên hiện tại; `logout-all` thu hồi mọi thiết bị và xóa cookie; Admin thu hồi phiên tại `/users/{id}/sessions/{sid}`. | `test_auth_recovery_and_sessions.py`, `auth_recovery_sessions.spec.ts` |
| **SEC-12** | **Giới hạn Tốc độ (Rate Limiting)** | Gửi vượt ngưỡng tới `/auth/login`, `/auth/forgot-password`, `/auth/reset-password` | Trả `429 RATE_LIMIT_EXCEEDED` khi vượt giới hạn cấu hình. | `test_auth_recovery_and_sessions.py` |
| **SEC-13** | **Khóa tài khoản giữa phiên, Thay đổi Vai trò & Phạm vi Kho** | Admin đặt `is_active=false` hoặc đổi vai trò hoặc gán `PUT /users/{id}/warehouses` cho user đang có session | Session/token cũ của user bị khóa trả `401 TOKEN_REVOKED`; đổi role tăng `token_version` trả `401 TOKEN_REVOKED`; user giới hạn kho truy cập kho khác bị `403 SCOPE_FORBIDDEN` và WS `/ws/warehouse/{other}` đóng mã `4403`. | `test_auth_and_rbac.py`, `test_auth_recovery_and_sessions.py` |
| **SEC-14** | **Kiểm tra Không Rò rỉ Log & Frontend Zero-LocalStorage** | Kiểm tra `SensitiveDataFilter` trên URL `?token=...`, `Bearer ...` và kiểm tra `localStorage`/`sessionStorage` trong trình duyệt | Log luôn hiển thị `[REDACTED]`; `localStorage` và `sessionStorage` không chứa `wms_access_token` hay `wms_refresh_token`. | `test_auth_recovery_and_sessions.py`, `auth_and_client.test.tsx`, `auth_recovery_sessions.spec.ts` |

---

## 4. Lệnh Chạy Kiểm thử Đầy đủ

### 4.1 Backend (`ruff`, `mypy`, `pytest`)
```bash
cd backend
.venv/bin/ruff check app scripts tests
.venv/bin/mypy app
.venv/bin/pytest -v
```

### 4.2 Frontend (`tsc`, `Vitest`, `vite build`)
```bash
cd frontend
npm run typecheck
npm run test
npm run build
```

### 4.3 Playwright Chromium End-to-End
*(Yêu cầu PostgreSQL đã chạy `alembic upgrade head` & seed, cùng Backend `uvicorn` và Frontend Vite dev server đang lắng nghe)*:
```bash
cd frontend
npx playwright test
```
