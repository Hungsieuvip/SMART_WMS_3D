# HƯỚNG DẪN BẢO MẬT TÀI KHOẢN, KHÔI PHỤC MẬT KHẨU & QUẢN LÝ PHIÊN (USER GUIDE)

**Hệ thống:** SmartWMS 3D — Quản lý Kho Thông minh, Truy xuất Lô hàng & Bản sao số 3D  
**Tài liệu nghiệp vụ vận hành kho:** Xem thêm [USER_MANUAL.md](./USER_MANUAL.md) cho quy trình Nhập kho, QC, Putaway, Xuất kho FEFO, Điều chuyển, Thu hồi lô & 3D Digital Twin.  
**Tài liệu kiến trúc:** [AUTHENTICATION_ARCHITECTURE.md](./AUTHENTICATION_ARCHITECTURE.md) · [SECURITY_REQUIREMENTS.md](./SECURITY_REQUIREMENTS.md)

---

## 1. Đăng nhập & Tùy chọn Ghi nhớ Đăng nhập (`/login`)

1. Truy cập ứng dụng tại `http://localhost:5173` (môi trường phát triển) hoặc `http://localhost:3000` (Docker).
2. Tại màn hình **Đăng nhập hệ thống**:
   - **Tên đăng nhập hoặc Email:** Nhập `username` (ví dụ `mgr_kho`) hoặc `email` doanh nghiệp (không phân biệt hoa thường, ví dụ `manager@smartwms.vn`).
   - **Mật khẩu:** Nhập mật khẩu. Có thể bấm biểu tượng con mắt (**Hiện mật khẩu / Ẩn mật khẩu**) để kiểm tra ký tự đã nhập.
   - **Ghi nhớ đăng nhập (30 ngày):**
     - **Khi KHÔNG tích:** Phiên sử dụng *session cookie* (`user_sessions` có hạn phía Server `12 giờ`). Khi bạn đóng hoàn toàn trình duyệt và mở lại, hệ thống yêu cầu đăng nhập lại để đảm bảo an toàn trên máy dùng chung.
     - **Khi CÓ tích:** Phiên được lưu bằng cookie `HttpOnly` bền vững **30 ngày** (`REMEMBER_ME_EXPIRE_DAYS=30`). Khi đóng và mở lại trình duyệt, hệ thống tự động khôi phục phiên đăng nhập của bạn.
3. Bấm **Đăng nhập**. Nút chuyển sang trạng thái **Đang xác thực...** trong khi kiểm tra thông tin.
   - Nếu sai tên đăng nhập hoặc mật khẩu, hệ thống hiển thị thông báo lỗi chung (`Tên đăng nhập hoặc mật khẩu không đúng.`) mà không tiết lộ tài khoản có tồn tại hay không.
   - Ở chế độ phát triển (`Dev Mode`), khung **Chọn nhanh 7 vai trò RBAC (Dev Mode · Password123!)** bên dưới cho phép điền nhanh 1 trong 7 tài khoản demo.

---

## 2. Quên mật khẩu & Đặt lại mật khẩu (`/forgot-password` & `/reset-password`)

### Bước 1: Gửi yêu cầu đặt lại mật khẩu
1. Tại màn hình `/login`, bấm liên kết **Quên mật khẩu?**.
2. Nhập **Email doanh nghiệp** đã đăng ký vào ô nhập liệu và bấm **Gửi hướng dẫn đặt lại mật khẩu**.
3. Để chống dò quét email, hệ thống luôn hiển thị màn hình **Yêu cầu đã được tiếp nhận** với thông báo trung tính:
   > *"Nếu email tồn tại trong hệ thống, hướng dẫn đặt lại mật khẩu đã được gửi."*
4. *(Trong môi trường Development/Test khi chưa cấu hình SMTP)*: Kiểm tra email được ghi nhận trong hộp thư nội bộ dev bằng `GET /api/v1/dev/emails` (hoặc tệp JSON trong `backend/.dev_emails/`) để lấy liên kết `/reset-password?token=...`.

### Bước 2: Mở liên kết và tạo mật khẩu mới
1. Mở liên kết đặt lại mật khẩu từ email (chỉ dùng **1 lần**, hiệu lực mặc định **20 phút**).
   - Nếu liên kết đã hết hạn, đã dùng hoặc không hợp lệ, màn hình **Liên kết không khả dụng** sẽ hiển thị kèm nút **Yêu cầu liên kết đặt lại mới** dẫn về `/forgot-password`.
2. Nhập **Mật khẩu mới** và **Xác nhận mật khẩu mới** (có nút Hiện/Ẩn ở cả hai ô).
3. Thanh **Độ mạnh mật khẩu** (*Weak / Medium / Strong / Very Strong* — `Yếu` / `Trung bình` / `Khá mạnh` / `Rất mạnh`) kiểm tra trực tiếp 5 tiêu chí bắt buộc:
   - Độ dài từ **8 đến 128 ký tự**
   - Có ít nhất **1 chữ hoa (`A–Z`)**
   - Có ít nhất **1 chữ thường (`a–z`)**
   - Có ít nhất **1 chữ số (`0–9`)**
   - Có ít nhất **1 ký tự đặc biệt** (`!@#$%...`)
   - Không chứa ký tự điều khiển, không chứa tên đăng nhập/phần tên email, và **không trùng với mật khẩu hiện tại hoặc 5 mật khẩu gần nhất**.
4. Bấm **Xác nhận đặt lại mật khẩu**. Sau khi thành công:
   - Toàn bộ phiên đăng nhập hiện có trên mọi thiết bị bị thu hồi tức thì.
   - Liên kết reset bị vô hiệu hóa ngay lập tức (không thể dùng lại).
   - Hệ thống tự chuyển hướng về `/login` để bạn đăng nhập bằng mật khẩu mới.

---

## 3. Đổi mật khẩu Bắt buộc khi Đăng nhập (`/force-change-password`)

Khi tài khoản của bạn được Quản trị viên kích hoạt yêu cầu đổi mật khẩu (`must_change_password = true`):
1. Ngay sau khi đăng nhập thành công, hệ thống tự động đưa bạn tới trang **Bắt buộc đổi mật khẩu trước khi tiếp tục** (`/force-change-password`).
2. Các phân hệ nghiệp vụ và thanh thông báo sẽ bị khóa ở cả giao diện lẫn API (`403 PASSWORD_CHANGE_REQUIRED`) cho đến khi bạn hoàn tất đổi mật khẩu.
3. Nhập **Mật khẩu hiện tại**, **Mật khẩu mới** (đạt thanh Độ mạnh mật khẩu) và **Xác nhận mật khẩu mới**, sau đó bấm **Cập nhật mật khẩu & Tiếp tục** để vào `/dashboard`. Các phiên đăng nhập khác của bạn (nếu có) sẽ tự động bị đăng xuất.

---

## 4. Quản lý Bảo mật Tài khoản & Phiên Đăng nhập (`/account/security`)

Mở menu tài khoản ở góc trên bên phải thanh Topbar:
- Chọn **Đổi mật khẩu** để mở hộp thoại đổi mật khẩu nhanh ngay trên màn hình hiện tại.
- Chọn **Bảo mật & Phiên đăng nhập** để truy cập trang `/account/security`:

### 4.1 Đổi mật khẩu
- Nhập **Mật khẩu hiện tại**, **Mật khẩu mới**, **Xác nhận mật khẩu mới** và bấm **Cập nhật mật khẩu**.
- Chính sách tự động: phiên hiện tại trên trình duyệt bạn đang dùng được **giữ nguyên** (tự động cấp lại cookie mới), trong khi **tất cả các phiên trên thiết bị/trình duyệt khác bị thu hồi** (`PASSWORD_CHANGE`).

### 4.2 Theo dõi & Thu hồi Phiên đang hoạt động
Bảng **Phiên đăng nhập đang hoạt động** hiển thị từng phiên với các cột:
- **Thiết bị / Trình duyệt:** Ví dụ `Chrome · Linux`, kèm chuỗi User-Agent và huy hiệu **Hiện tại** cho trình duyệt đang dùng.
- **Địa chỉ IP:** IP truy cập gần nhất của phiên.
- **Thời hạn phiên:** `Remember Me (30 ngày)` hoặc `Phiên trình duyệt`.
- **Khởi tạo** & **Hoạt động gần nhất:** Thời gian theo múi giờ Việt Nam (`dd/MM/yyyy HH:mm`).

Các thao tác hỗ trợ:
- **Thu hồi** (trên từng dòng phiên khác) hoặc **Đăng xuất phiên này** (trên phiên hiện tại).
- **Đăng xuất khỏi tất cả thiết bị khác:** Thu hồi toàn bộ phiên khác, giữ nguyên phiên bạn đang thao tác.
- **Đăng xuất tất cả thiết bị:** Thu hồi mọi phiên bao gồm phiên hiện tại (`POST /api/v1/auth/logout-all`) và đưa bạn về màn hình `/login`.

---

## 5. Hướng dẫn Dành cho Quản trị viên (`/users`)

Người dùng có quyền `user:read` / `user:update` (như `SUPER_ADMIN`) tại trang **Người dùng & Phân quyền RBAC** (`/users`) có menu **Quản lý** trên từng tài khoản với các tính năng bảo mật nâng cao:

1. **Phiên đăng nhập (`GET/DELETE /users/{id}/sessions`):**
   - Xem toàn bộ thiết bị, IP, loại phiên và hoạt động gần nhất của nhân sự.
   - Bấm **Thu hồi** trên một phiên đáng ngờ cụ thể, hoặc **Thu hồi tất cả phiên** để chấm dứt mọi kết nối ngay lập tức (tăng `token_version += 1`).
2. **Yêu cầu đặt lại mật khẩu (`POST /users/{id}/force-password-reset`):**
   - Quản trị viên **không thể xem** mật khẩu cũ và **không tự đặt** mật khẩu văn bản rõ cho người dùng.
   - Chọn một trong 3 hình thức:
     - **Bắt buộc đổi mật khẩu ở lần đăng nhập tiếp theo** (`require_change` — đặt `must_change_password = true`).
     - **Gửi liên kết đặt lại mật khẩu qua Email** (`send_reset_link` — chỉ khả dụng với tài khoản đang hoạt động).
     - **Kết hợp cả hai** (`both` — khuyến nghị khi xử lý sự cố bảo mật khẩn cấp).
   - Tích/bỏ chọn **Thu hồi ngay tất cả phiên đăng nhập hiện có của người dùng** (mặc định bật).
3. **Phạm vi kho truy cập (`PUT /users/{id}/warehouses`):**
   - Chọn **Toàn bộ kho (Global Warehouse Scope)** để tài khoản truy cập mọi kho (`warehouse_ids = []`).
   - Hoặc bỏ tích và chọn đích danh một/nhiều kho (VD: chỉ `WH-HCM-01`). Mọi truy vấn API, chi tiết chứng từ và WebSocket 3D ngoài kho được gán sẽ bị Backend chặn với `403 SCOPE_FORBIDDEN` / WS `4403`.
4. **Thu hồi phiên (`POST /users/{id}/revoke-tokens`):** Tăng `token_version` và thu hồi toàn bộ `user_sessions` + `refresh_tokens` tức thì trong tình huống khẩn cấp.
