# TÀI LIỆU GIAO DIỆN LẬP TRÌNH ỨNG DỤNG (API DOCUMENTATION)

**Base URL (REST):** `/api/v1`
**WebSocket URL:** `/ws`
**OpenAPI 3.1 Live Docs (Dev Mode):** `GET /docs` (Swagger UI), `GET /redoc`, `GET /openapi.json` *(Tự động vô hiệu hóa khi `APP_ENV=production` và `ENABLE_API_DOCS=false`)*
**Tài liệu Đặc tả Kiến trúc & Schema Chi tiết:** [API_SPECIFICATION.md](file:///home/phanmh/Dự%20án/BTL%20LTHDT/docs/API_SPECIFICATION.md)

---

## 1. Quy ước Chung & Xác thực

- **Xác thực Bearer JWT:** Gửi header `Authorization: Bearer <access_token>` (trừ `/api/v1/health`, `/api/v1/health/live`, `/api/v1/auth/login`, `/api/v1/auth/refresh`).
- **Response Envelope Chuẩn:**
  - Thành công: `{"success": true, "data": ..., "meta": {"request_id": "req_...", "timestamp": "...", "pagination": ...}}`
  - Lỗi (`4xx`/`5xx`): `{"success": false, "error": {"code": "...", "message": "...", "details": [...]}, "meta": {"request_id": "req_...", "timestamp": "..."}}`
- **Headers Truy vết & Bảo mật trên Mọi Phản hồi:** `X-Request-ID`, `X-Process-Time`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`.

### Ví dụ Nhanh (cURL)
```bash
# 1. Kiểm tra sức khỏe dịch vụ
curl -fsS http://localhost:8000/api/v1/health

# 2. Đăng nhập lấy Access Token & Refresh Token
curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "mgr_kho", "password": "Password123!"}'

# 3. Lấy Scene 3D của Kho
curl -s -H "Authorization: Bearer $ACCESS_TOKEN" \
  http://localhost:8000/api/v1/digital-twin/warehouses/<warehouse_id>/scene
```

---

## 2. Danh mục Toàn bộ REST API Endpoints (78 Paths / 97 Operations)

### 2.1. Health & Observability (`Health`)
| Method | Endpoint | Auth | Mô tả |
| :--- | :--- | :---: | :--- |
| `GET` | `/api/v1/health` | Public | Readiness check (kiểm tra PostgreSQL `SELECT 1`, trả `200` hoặc `503`) |
| `GET` | `/api/v1/health/live` | Public | Liveness probe nhẹ của tiến trình API (`200 OK`) |

### 2.2. Authentication & Session (`Auth`)
| Method | Endpoint | Auth | Mô tả |
| :--- | :--- | :---: | :--- |
| `POST` | `/api/v1/auth/login` | Public | Đăng nhập, phát hành Access JWT (15m) + Refresh Token (7d) |
| `POST` | `/api/v1/auth/refresh` | Public | Xoay vòng Refresh Token & cấp Access JWT mới |
| `POST` | `/api/v1/auth/logout` | Bearer | Thu hồi Refresh Token hiện tại |
| `GET` | `/api/v1/auth/me` | Bearer | Lấy hồ sơ, danh sách vai trò và 80 mã quyền của user hiện tại |
| `POST` | `/api/v1/auth/change-password` | Bearer | Đổi mật khẩu (Argon2id) & tăng `token_version` |

### 2.3. Users, Roles & Permissions (`Users & RBAC`)
| Method | Endpoint | Permission | Mô tả |
| :--- | :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/users` | `user:read` / `user:create` | Danh sách / Tạo mới người dùng |
| `GET` / `PATCH` / `DELETE` | `/api/v1/users/{user_id}` | `user:read` / `user:update` / `user:delete` | Xem / Cập nhật / Vô hiệu hóa mềm người dùng |
| `POST` | `/api/v1/users/{user_id}/roles` | `user:assign_role` | Gán danh sách vai trò RBAC cho người dùng |
| `POST` | `/api/v1/users/{user_id}/revoke-tokens` | `user:update` | Tăng `token_version`, thu hồi tức thì mọi phiên đăng nhập |
| `GET` | `/api/v1/roles` | `role:read` | Danh sách 7 vai trò chuẩn |
| `GET` | `/api/v1/permissions` | `role:read` | Danh sách toàn bộ 80 quyền trong hệ thống |

### 2.4. Master Data (`Categories & Products`, `Suppliers`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/categories` | Danh sách cây danh mục / Tạo danh mục |
| `PATCH` / `DELETE` | `/api/v1/categories/{category_id}` | Sửa / Xóa an toàn danh mục (`BR-24`) |
| `GET` / `POST` | `/api/v1/products` | Danh sách / Tạo sản phẩm (unique SKU, Barcode) |
| `GET` / `PATCH` / `DELETE` | `/api/v1/products/{product_id}` | Chi tiết kèm tồn kho / Cập nhật / Vô hiệu hóa an toàn |
| `GET` / `POST` | `/api/v1/suppliers` | Danh sách / Tạo nhà cung cấp |
| `GET` / `PATCH` / `DELETE` | `/api/v1/suppliers/{supplier_id}` | Chi tiết hiệu suất giao hàng / Cập nhật / Ngừng kích hoạt |

### 2.5. Warehouses, 4-Level Topology & 3D Digital Twin
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/warehouses` | Danh sách / Tạo kho kèm kích thước không gian 3D |
| `PATCH` | `/api/v1/warehouses/{warehouse_id}` | Cập nhật thông tin kho |
| `POST` | `/api/v1/warehouses/{warehouse_id}/zones` | Tạo Storage Zone (`DRY`, `COLD`, `STAGING`, `QUARANTINE`...) |
| `POST` | `/api/v1/zones/{zone_id}/racks` | Tạo Rack (tọa độ X, Y, Z & góc quay 3D) |
| `POST` | `/api/v1/racks/{rack_id}/levels` | Tạo tầng kệ (`Rack Level`) |
| `POST` | `/api/v1/levels/{level_id}/bins` | Tạo vị trí Bin (sức chứa `max_weight_kg`, `max_volume_m3`, tọa độ 3D) |
| `GET` | `/api/v1/bins` | Danh sách Bin kèm bộ lọc kho/zone/trạng thái |
| `PATCH` | `/api/v1/bins/{bin_id}` | Cập nhật trạng thái/sức chứa Bin (`EMPTY`, `ACTIVE`, `BLOCKED`, `MAINTENANCE`) |
| `GET` | `/api/v1/digital-twin/warehouses/{warehouse_id}/scene` | Truy xuất toàn bộ đồ thị cảnh 3D (Zones, Racks, Bins, Stock, Risk Flags) |
| `PATCH` | `/api/v1/digital-twin/warehouses/{warehouse_id}/layout` | Lưu thay đổi vị trí tọa độ/xoay của Rack trong 3D Layout Editor |

### 2.6. Batches, QR Traceability, Recall & Inventory
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/batches` | Danh sách lô (lọc theo sản phẩm/status/cận hạn) / Tạo lô thủ công |
| `GET` | `/api/v1/batches/{batch_id}/qr` | Trả về hình ảnh **QR Code PNG** chứa token `HMAC-SHA256` |
| `POST` | `/api/v1/batches/scan-expired` | Quét các lô quá hạn `expiry_date` và tự động phong tỏa cách ly (`BR-10`) |
| `GET` | `/api/v1/traceability/qr/{qr_token}` | Quét & xác thực mã QR, trả thông tin lô + lịch sử vòng đời |
| `GET` | `/api/v1/traceability/batches/{batch_code}` | Truy xuất phả hệ & timeline đầy đủ của lô (`BatchEvent` + Đơn hàng) |
| `POST` | `/api/v1/traceability/recalls` | Bước 1 (Maker): Khởi tạo thu hồi lô & cách ly tức thì `qty_available` |
| `POST` | `/api/v1/traceability/recalls/{recall_id}/approve` | Bước 2 (Checker khác người tạo): Phê duyệt & lập bản đồ tác động `BatchRecallImpact` |
| `POST` | `/api/v1/traceability/recalls/{recall_id}/close` | Đóng lệnh thu hồi sau khi hoàn tất xử lý |
| `GET` | `/api/v1/inventory/stocks` | Danh sách tồn kho chi tiết theo Bin × Batch |
| `GET` | `/api/v1/inventory/summary` | Tổng hợp tồn kho `on_hand`, `reserved`, `quarantined`, `available` theo Kho/SKU |
| `GET` | `/api/v1/inventory/ledger` | Sổ cái biến động lô (`batch_events`) hỗ trợ Playback lịch sử 3D |
| `GET` / `POST` | `/api/v1/inventory/adjustments` | Danh sách / Tạo phiếu Điều chỉnh kiểm kê |
| `POST` | `/api/v1/inventory/adjustments/{adjustment_id}/approve` | Phê duyệt điều chỉnh (`Maker–Checker` + khóa `FOR UPDATE`) |
| `POST` | `/api/v1/inventory/adjustments/{adjustment_id}/reject` | Từ chối phiếu điều chỉnh |

### 2.7. Warehouse Operations & Quality Control
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/inbound-orders` | Danh sách / Tạo đơn nhập kho |
| `POST` | `/api/v1/inbound-orders/{order_id}/confirm` | Xác nhận đơn nhập |
| `POST` | `/api/v1/inbound-orders/{order_id}/receive` | Nhận hàng thực tế (`BR-12` dung sai) + sinh Batch & QR |
| `POST` | `/api/v1/inbound-orders/{order_id}/putaway` | Xếp hàng vào nhiều Bin (`BR-05/06/07`) + phát sự kiện 3D |
| `GET` / `POST` | `/api/v1/qc-inspections` | Danh sách / Tạo phiếu kiểm tra chất lượng (`PASS`, `FAIL`, `CONDITIONAL_PASS`) |
| `POST` | `/api/v1/qc-inspections/{qc_id}/override` | Maker–Checker phê duyệt ngoại lệ QC |
| `GET` / `POST` | `/api/v1/sales-orders` | Danh sách / Tạo đơn bán hàng |
| `GET` / `POST` | `/api/v1/outbound-orders` | Danh sách / Tạo đơn xuất kho |
| `POST` | `/api/v1/outbound-orders/{order_id}/approve` | Phê duyệt đơn xuất |
| `POST` | `/api/v1/outbound-orders/{order_id}/allocate` | Phân bổ tự động FEFO/FIFO (`FOR UPDATE` chống overselling) |
| `POST` | `/api/v1/outbound-orders/{order_id}/pick-tasks/{task_id}/complete` | Hoàn tất Pick Task (hỗ trợ short-pick) |
| `POST` | `/api/v1/outbound-orders/{order_id}/dispatch` | Xuất kho thực tế, trừ tồn, đồng bộ Sales Order & 3D |
| `POST` | `/api/v1/outbound-orders/{order_id}/cancel` | Hủy đơn xuất & nhả giữ chỗ `qty_reserved` |
| `GET` / `POST` | `/api/v1/stock-transfers` | Danh sách / Tạo phiếu điều chuyển kho |
| `POST` | `/api/v1/stock-transfers/{transfer_id}/approve` | Duyệt điều chuyển |
| `POST` | `/api/v1/stock-transfers/{transfer_id}/dispatch` | Xuất khỏi Bin nguồn sang `IN_TRANSIT` |
| `POST` | `/api/v1/stock-transfers/{transfer_id}/complete` | Nhập vào Bin đích + sinh cảnh báo nếu có sai lệch (`BR-14`) |

### 2.8. Dashboard, Alerts, Reports, Audit, Settings & Intelligent Optimization
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/api/v1/dashboard/overview` | KPI tổng hợp, tồn kho theo kho/nhóm, xu hướng nhập-xuất, cảnh báo nổi bật |
| `GET` | `/api/v1/alerts` | Danh sách cảnh báo vận hành |
| `POST` | `/api/v1/alerts/{alert_id}/acknowledge` | Xác nhận đã tiếp nhận cảnh báo |
| `POST` | `/api/v1/alerts/{alert_id}/resolve` | Đóng cảnh báo sau xử lý |
| `GET` | `/api/v1/reports/inventory-summary` | Báo cáo Tổng hợp Tồn kho (`format=json \| xlsx \| pdf`) |
| `GET` | `/api/v1/reports/inbound-outbound` | Báo cáo Nhập – Xuất – Tồn (`format=json \| xlsx \| pdf`) |
| `GET` | `/api/v1/reports/qc-summary` | Báo cáo Chất lượng QC (`format=json \| xlsx \| pdf`) |
| `GET` | `/api/v1/reports/batch-expiry` | Báo cáo Lô sắp hết hạn / Đã hết hạn (`format=json \| xlsx \| pdf`) |
| `GET` | `/api/v1/reports/supplier-performance` | Báo cáo Đánh giá Nhà cung cấp (`format=json \| xlsx \| pdf`) |
| `GET` | `/api/v1/reports/recall-audit` | Báo cáo Kiểm toán Thu hồi Lô (`format=json \| xlsx \| pdf`) |
| `GET` | `/api/v1/audit-logs` | Nhật ký kiểm toán hệ thống (chỉ đọc, bất biến) |
| `GET` / `PUT` | `/api/v1/settings` / `/api/v1/settings/{key}` | Đọc (tách `is_sensitive`) / Cập nhật tham số hệ thống |
| `GET` | `/api/v1/optimization/runs` | Lịch sử các lần chạy tối ưu hóa |
| `POST` | `/api/v1/optimization/run` | Chạy tối ưu hóa (`SLOTTING`, `FEFO_ROUTING`, `SPACE_REBALANCE`, `ANOMALY_RISK`) |
| `POST` | `/api/v1/optimization/runs/{run_id}/apply` | Quản lý xác nhận Safe Apply đề xuất |
| `POST` | `/api/v1/optimization/recommend-allocation` | Đề xuất lô & lộ trình nhặt hàng FEFO + 2-Opt (`Picking Path Optimization`) |
| `GET` | `/api/v1/optimization/forecast-replenishment` | Dự báo nhu cầu EWMA & gợi ý đặt hàng bổ sung theo ROP |
| `GET` | `/api/v1/optimization/recall-analysis/{batch_code}` | Phân tích vùng ảnh hưởng và tỷ lệ thu hồi lô theo chuỗi cung ứng |

---

## 3. WebSocket Channels (`/ws`)

Mọi kết nối WebSocket bắt buộc đính kèm JWT hợp lệ qua query parameter `?token=<access_jwt>` (trả close code `4401` nếu không hợp lệ):

| Channel | Mục đích | Sự kiện Chính |
| :--- | :--- | :--- |
| `WS /ws/warehouse/{warehouse_id}?token=...` | Đồng bộ 3D Digital Twin tức thì theo từng kho | `BIN_STOCK_UPDATED`, `BIN_STATUS_CHANGED`, `PICK_ROUTE_ACTIVE`, `BATCH_RECALLED_HIGHLIGHT`, `TOPOLOGY_UPDATED` |
| `WS /ws/alerts?token=...` | Đẩy cảnh báo tồn kho/hạn dùng/QC/chênh lệch theo thời gian thực | `ALERT_CREATED`, `ALERT_UPDATED` |
| `WS /ws/optimization/{run_id}?token=...` | Theo dõi tiến trình chạy các tác vụ tối ưu | `OPTIMIZATION_COMPLETED`, `OPTIMIZATION_APPLIED` |

