# QA & INTEGRATION TEST REPORT — PHASE 8

**Hệ thống:** Smart Warehouse Management & Batch Traceability System with 3D Digital Twin
**Vai trò kiểm thử:** Senior QA Engineer & Software Architect
**Ngày thực hiện:** 2026-12-02
**Môi trường kiểm thử:**
- **OS / Runtime:** Linux, Python 3.12.14 (`pytest 9.2.0`, `ruff`), Node.js v26.8.2 (`TypeScript`, `Vitest 2.1.9`, `Vite 6.4.6`)
- **Database:** PostgreSQL 18.6 (`wms_test_db`, 36 tables, 5 PL/pgSQL triggers, Alembic head)
- **Trạng thái tổng thể:** **PASS (45/45 Automated Tests Passed, 0 Failed, 0 Critical Bugs Remaining)**

---

## 1. Test Coverage Matrix (15 Functional Modules)

Toàn bộ 15 phân hệ nghiệp vụ từ Frontend → FastAPI REST/WebSocket → PostgreSQL đều đã được phủ kiểm thử tự động:

| # | Phân hệ (Module) | Test Suites Liên Quan | Kết quả |
| :---: | :--- | :--- | :---: |
| 1 | **Authentication** | `test_auth_and_rbac.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 2 | **Authorization (RBAC + Maker-Checker)** | `test_auth_and_rbac.py`, `test_batch_traceability_inventory.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 3 | **Product & Master Management** | `test_master_and_warehouse.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 4 | **Batch Management** | `test_batch_traceability_inventory.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 5 | **Inventory & Concurrency Locks** | `test_database_schema_and_relationships.py`, `test_batch_traceability_inventory.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 6 | **Inbound Management** | `test_operations_e2e.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 7 | **Outbound Management (FEFO/FIFO)** | `test_operations_e2e.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 8 | **Stock Transfer (2-Phase)** | `test_operations_e2e.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 9 | **Traceability & QR Code** | `test_batch_traceability_inventory.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 10 | **Quality Control (QC)** | `test_operations_e2e.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 11 | **Order Management (Sales Orders)** | `test_operations_e2e.py`, `test_phase8_e2e_and_qa.py` | PASS |
| 12 | **Analytics & Reporting (Excel/PDF)** | `test_intelligence_reports_audit.py` | PASS |
| 13 | **Notifications & Alerts** | `test_intelligence_reports_audit.py`, `test_operations_e2e.py` | PASS |
| 14 | **3D Digital Twin & Synchronization** | `test_master_and_warehouse.py`, `test_phase8_e2e_and_qa.py`, `frontend/tests/digital-twin.test.ts` | PASS |
| 15 | **Intelligent Optimization (6 Solvers)** | `test_optimization_phase7.py`, `test_intelligence_reports_audit.py` | PASS |

---

## 2. End-to-End Scenarios Verification (5 Core Scenarios)

Tất cả 5 kịch bản End-to-End cốt lõi đều được kiểm chứng toàn trình qua HTTP API thực tế + PostgreSQL thực tế trong `backend/tests/test_phase8_e2e_and_qa.py`:

| Scenario | Luồng nghiệp vụ kiểm thử | Kết quả |
| :--- | :--- | :---: |
| **Scenario 1** | Tạo sản phẩm (`POST /products`) → Tạo đơn nhập & Lô hàng (`POST /inbound-orders` → `confirm` → `receive`) → QC Pass (`POST /qc-inspections`) → Putaway vào Bin → Cập nhật `inventory_stocks` → Đồng bộ hiển thị SKU & số lượng trên API 3D Digital Twin (`/digital-twin/warehouses/{id}/scene`) | **PASS** |
| **Scenario 2** | Tìm Batch ID trong 3D Scene (đối chiếu tọa độ `x, y, z` & `bin_code`) → Truy xuất Timeline (`GET /traceability/batches/{code}` gồm chuỗi `RECEIVED → QC_PASSED → PUTAWAY`) → Quét QR Token (`GET /traceability/qr/{token}`) & kiểm tra ảnh PNG (`GET /batches/{id}/qr`) | **PASS** |
| **Scenario 3** | Tạo Sales Order (`POST /sales-orders`) → Tạo Outbound Order (`POST /outbound-orders`) → Approve → Phân bổ tự động theo **FEFO** (`allocate` chọn lô hết hạn sớm nhất) → Pick → Dispatch → Cập nhật giảm tồn kho & đồng bộ trạng thái/tồn kho trên 3D Digital Twin | **PASS** |
| **Scenario 4** | Tạo phiếu điều chuyển (`POST /stock-transfers`) → Approve → Xác nhận xuất vị trí nguồn (`dispatch`, hàng vào `IN_TRANSIT`) → Xác nhận nhập vị trí đích (`complete`) → Ghi lịch sử `TRANSFER_OUT` / `TRANSFER_IN` → Đồng bộ 3D (Bin nguồn giảm, Bin đích tăng) | **PASS** |
| **Scenario 5** | Phát hiện lô lỗi → QC `FAIL` / Cách ly (`qty_quarantined` tăng, `qty_available = 0`) → Chặn xuất kho lô bị cách ly → Khởi tạo & phê duyệt 2 bước **Batch Recall** (`POST /recalls` → Maker–Checker `approve`) → Truy xuất danh sách đơn hàng/bin bị ảnh hưởng (`BatchRecallImpact`) & đồng bộ cờ `has_quarantined` lên 3D Scene | **PASS** |

---

## 3. Special & Adversarial QA Checks

| Hạng mục kiểm tra đặc biệt | Phương pháp kiểm thử | Kết quả |
| :--- | :--- | :---: |
| **Race Conditions (Zero Overselling)** | 2 phiên làm việc (`AsyncSession`) độc lập đồng thời gọi `allocate_outbound_order` trên cùng 1 lô có `qty_available = 500`, mỗi đơn yêu cầu `400` (`asyncio.gather`) → Bắt buộc chính xác 1 đơn `SUCCESS` và 1 đơn bị từ chối `InsufficientStockException`; `qty_reserved` cuối cùng = `400`, `qty_available = 100` | **PASS** (đã phát hiện & sửa bug chí mạng `BUG-P8-01`) |
| **Duplicate Transactions** | Tạo trùng SKU sản phẩm (`409 Conflict`), gửi lại lệnh `confirm` / `approve` ở trạng thái không hợp lệ (`409 / 422`) | **PASS** |
| **Inventory Consistency** | Đối soát sổ cái `24,000 - 5,380 - 120 = 18,500`, kiểm tra bất biến `qty_available = qty_on_hand - qty_reserved - qty_quarantined >= 0` sau mọi giao dịch | **PASS** |
| **Database Constraints & Triggers** | Kiểm thử trực tiếp 5 PL/pgSQL triggers (`batch_events` & `audit_logs` bất biến chặn `UPDATE/DELETE`, đồng bộ `warehouse_id` giữa Bin/Stock/Adjustment), `CHECK` constraints và `FK RESTRICT` | **PASS** |
| **Permission Bypass (RBAC)** | Tài khoản `VIEWER` cố truy cập tạo sản phẩm, duyệt xuất kho, quản lý User, xem cài đặt nhạy cảm (`is_sensitive`) → Bị chặn `403 Forbidden`; người không đăng nhập hoặc dùng token đã revoke → `401 Unauthorized`; Maker tự duyệt Recall/Adjustment của chính mình → `403` | **PASS** |
| **Invalid API Requests & Missing Data** | Gửi UUID không tồn tại (`404`), số lượng âm hoặc bằng 0 (`422`), sai kiểu dữ liệu (`422`), truy vấn QR token giả mạo (`404`) | **PASS** |
| **3D Synchronization** | Đối chiếu trực tiếp payload `GET /digital-twin/warehouses/{id}/scene` trước & sau Inbound, Outbound, Transfer, Quarantine/Recall + kiểm thử Vitest cho `InstancedMesh` color/occupancy/expiry mapping & simulation playback | **PASS** |
| **Performance** | Toàn bộ 37 integration/E2E/concurrency tests (bao gồm build 3D scene 288 bins & chạy 6 thuật toán tối ưu) hoàn tất trong **19.27s** (~0.52s/test); API đọc 3D scene phản hồi dưới `500ms` | **PASS** |

---

## 4. Test Execution Summary

### 4.1. Passed & Failed Tests

| Layer | Command | Total | Passed | Failed | Duration |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Backend Linter** | `.venv/bin/ruff check app scripts tests` | — | **All checks passed** | **0** | < 1s |
| **Backend Test Suite** | `.venv/bin/pytest -v` | **37** | **37** | **0** | 19.27s |
| **Frontend TypeCheck** | `npm run typecheck` (`tsc --noEmit`) | — | **0 errors** | **0** | ~2s |
| **Frontend Unit Tests** | `npm run test` (`vitest run`) | **8** | **8** | **0** | 2.64s |
| **Frontend Prod Build** | `npm run build` (`tsc && vite build`) | — | **Built cleanly** | **0** | 15.30s |
| **TỔNG CỘNG** | — | **45** | **45 (100%)** | **0** | — |

### 4.2. Breakdown of Backend Test Files (37 Tests)
1. `tests/test_auth_and_rbac.py`: 3/3 PASSED
2. `tests/test_batch_traceability_inventory.py`: 3/3 PASSED
3. `tests/test_database_schema_and_relationships.py`: 9/9 PASSED
4. `tests/test_intelligence_reports_audit.py`: 4/4 PASSED
5. `tests/test_master_and_warehouse.py`: 2/2 PASSED
6. `tests/test_operations_e2e.py`: 3/3 PASSED
7. `tests/test_optimization_phase7.py`: 7/7 PASSED
8. `tests/test_phase8_e2e_and_qa.py`: 6/6 PASSED

### 4.3. Breakdown of Frontend Test Files (8 Tests)
1. `frontend/tests/digital-twin.test.ts`: 3/3 PASSED
2. `frontend/tests/ui.test.tsx`: 5/5 PASSED

---

## 5. Critical Bugs Found & Fixed

| Bug ID | Mức độ | Mô tả lỗi & Nguyên nhân gốc rễ (Root Cause) | Cách khắc phục (Fix) | Trạng thái |
| :--- | :---: | :--- | :--- | :---: |
| **BUG-P8-01** | **CRITICAL** | **Race Condition / Overselling khi 2 giao dịch cùng phân bổ tồn kho:** Trong `allocate_outbound_order` (`operations_service.py`), truy vấn tìm ứng viên FEFO tải sẵn `InventoryStock` vào SQLAlchemy Session Identity Map (không lock). Khi `lock_stocks_canonical()` (`batch_inventory_service.py`) thực thi `SELECT ... FOR UPDATE`, do thiếu `.execution_options(populate_existing=True)`, SQLAlchemy giữ nguyên giá trị cũ `qty_reserved = 0` trong bộ nhớ Python sau khi Session 2 chờ Session 1 commit xong → cả 2 đơn cùng `SUCCESS` và ghi đè giữ chỗ của nhau. | Thêm `.execution_options(populate_existing=True)` vào toàn bộ 6 truy vấn `.with_for_update()` trong `batch_inventory_service.py` và `operations_service.py` để buộc SQLAlchemy nạp lại dữ liệu mới nhất từ PostgreSQL sau khi nhận row lock. Xác minh lại bằng `test_concurrent_race_condition_zero_overselling`: **PASS**. | **FIXED** |
| **BUG-P4-01** | **HIGH** | **PostgreSQL `FOR UPDATE` lỗi trên `LEFT OUTER JOIN`:** Trong `validate_bin_putaway`, `joinedload` tạo `LEFT OUTER JOIN` kết hợp `.with_for_update()` gây lỗi `FOR UPDATE cannot be applied to the nullable side of an outer join`. | Đổi sang `.with_for_update(of=WarehouseBin).execution_options(populate_existing=True)`. | **FIXED** |
| **BUG-P4-02** | **MEDIUM** | **Stale Role Cache sau `assign_user_roles`:** `get_user_by_id` trả về danh sách vai trò cũ trong cùng session sau khi cập nhật phân quyền. | Thêm `.execution_options(populate_existing=True)` vào `get_user_by_id`. | **FIXED** |

---

## 6. Remaining Issues (Non-Blocking)

Không còn bất kỳ lỗi Critical, High hay Medium nào ảnh hưởng đến nghiệp vụ, tính toàn vẹn dữ liệu hoặc bảo mật. Một số hạng mục tối ưu kỹ thuật không chặn (non-blocking) sẽ được xử lý ở **Phase 9 – Deployment & Documentation**:

1. **Frontend Bundle Code-Splitting:** `vite build` hiển thị cảnh báo chunk `index-*.js` lớn hơn 500 kB (503.28 kB gzip) do gom chung `three` / `@react-three/fiber` và `recharts` vào main bundle. Khuyến nghị tách `manualChunks` hoặc lazy-load trang 3D Digital Twin trong Phase 9.
2. **Containerized Full-Stack Packaging:** Hiện kiểm thử chạy trực tiếp trên PostgreSQL local + venv + Node local; cần đóng gói `docker-compose.yml` (PostgreSQL + Backend + Frontend/Nginx) và tài liệu triển khai ở Phase 9.

