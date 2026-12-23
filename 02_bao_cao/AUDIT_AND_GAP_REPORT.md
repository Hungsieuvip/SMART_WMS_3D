# BÁO CÁO KIỂM THỬ, ĐỐI CHIẾU & ĐÁNH GIÁ KHOẢNG TRỐNG (CẬP NHẬT SAU NÂNG CẤP P0/P1)
## Báo cáo Bài tập lớn MI4090 — Hệ thống Quản lý Kho Hàng Thông minh (SmartWMS 3D)

> **Ngày kiểm toán cập nhật:** 19/12/2026  
> **Trạng thái hiện tại:** Đã xử lý xong toàn bộ hạng mục kỹ thuật & kiểm chứng P0/P1 khả thi trên máy cục bộ (**GoF Strategy + Registry OCP**, **24/24 Unit Test BE không DB**, **105/105 Pytest**, **52/52 Vitest**, **11/11 Playwright E2E**, **11/11 sơ đồ PlantUML PNG**, **5/5 ảnh chụp màn hình thật 1440×900**, **4/4 Docker containers healthy**). Chỉ còn lại các dữ liệu hành chính / kho Git gốc chỉ người dùng mới có.

---

## 1. Kết quả Kiểm thử & Xác minh Trực tiếp (19/12/2026)

| Hạng mục | Lệnh thực thi | Kết quả xác minh thực tế | Trạng thái |
| :--- | :--- | :--- | :---: |
| Backend Lint | `cd backend && .venv/bin/ruff check app scripts tests` | `All checks passed!` (0 lỗi) | **ĐẠT** |
| Backend Typecheck | `cd backend && .venv/bin/mypy app` | `Success: no issues found in 88 source files` | **ĐẠT** |
| Backend Unit Tests (không DB) | Nằm trong `cd backend && .venv/bin/pytest -q` | **24 / 24 ĐẠT** *(vượt ngưỡng $\ge 18$ của Nhóm 02 SV)* | **ĐẠT 100%** |
| Backend Integration & Concurrency | `cd backend && .venv/bin/pytest -q` | **81 / 81 ĐẠT** (Tổng **105 / 105 ĐẠT**, `37.88s`, 20 tệp) | **ĐẠT 100%** |
| Frontend Typecheck | `cd frontend && npm run typecheck` | `tsc --noEmit` (0 lỗi, strict mode) | **ĐẠT** |
| Frontend Vitest | `cd frontend && npm run test` | **52 / 52 ĐẠT** (`11 files`, `5.10s`) | **ĐẠT 100%** |
| Browser E2E (Playwright Chromium) | `cd frontend && npm run test:e2e` (trên `wms_e2e_db`) | **11 / 11 ĐẠT** (`1.3m`, 3 tệp đặc tả, WebGL SwiftShader) | **ĐẠT 100%** |
| **TỔNG KIỂM THỬ TỰ ĐỘNG** | Toàn bộ Backend + Frontend + Browser E2E | **168 / 168 ĐẠT (100% PASS)** | **ĐẠT 100%** |
| Sơ đồ PlantUML (`.puml` → `.png`) | `docker run ... plantuml/plantuml -tpng` | **11 / 11 ảnh PNG** trong `report/diagrams/rendered/` (1,9 MB, 0 lỗi cú pháp) | **ĐẠT 100%** |
| Ảnh chụp màn hình thật | Playwright Chromium `1440×900` tại `http://localhost:3000` | **5 ảnh PNG thật** trong `report/latex/images/` (đã nhúng 4 hình vào Chương 6.2) | **ĐẠT 100%** |
| Đóng gói Docker Compose | `docker compose up -d --build` + `db-migrate` + `db-init` | **4 / 4 container `Up (healthy)`** (`wms_postgres`, `wms_backend`, `wms_worker`, `wms_frontend`), warm start ~15s ($\le 3$ phút) | **ĐẠT 100%** |

---

## 2. Các Hạng mục P0 / P1 Đã Được Giải quyết Hoàn toàn

1. **GoF Strategy + Open/Closed Registry (khắc phục điểm yếu Live OCP & Khóa #5):**
   - Bổ sung `AllocationStrategy(ABC)` (`FefoAllocationStrategy`, `FifoAllocationStrategy`, `AllocationStrategyRegistry`, `DEFAULT_ALLOCATION_REGISTRY`) trong `backend/app/domain/solvers/optimization_solvers.py`.
   - Bổ sung `ReportExportStrategy(ABC)` (`ExcelExportStrategy`, `PdfExportStrategy`, `ReportExportRegistry`, `DEFAULT_EXPORT_REGISTRY`) trong `backend/app/infrastructure/exporters.py` và đấu nối đa hình trực tiếp tại `_maybe_export` + `export_audit_logs` trong `backend/app/api/v1/routers/intelligence.py`.
   - Chứng minh OCP bằng 2 Unit Test đăng ký động `LifoAllocationStrategy` và `CsvExportStrategy` không sửa bất kỳ lớp/hàm cũ nào (`backend/tests/test_oop_strategies_and_security_unit.py`).
2. **Vượt ngưỡng Unit Test Backend không DB cho Nhóm 02 sinh viên (`24 / 18`):**
   - Tăng từ 16 → **24 ca Unit Test thuần không DB** riêng Backend (+52 ca Vitest Frontend = **76 ca không DB**).
3. **Kết xuất 11/11 sơ đồ PlantUML PNG thật & Chụp 5 ảnh màn hình thật:**
   - Toàn bộ 11 ảnh nằm tại `report/diagrams/rendered/*.png`; 4 ảnh màn hình giao diện thực tế đã được nhúng trực tiếp vào Chương 6.2 (`screen_02_dashboard.png`..`screen_05_reports.png`).
4. **Chạy trực tiếp 11/11 Playwright E2E + Sửa healthcheck `wms_worker` + Đo Docker thực tế:**
   - Cả 4 container runtime đều báo `Up (healthy)` và ghi đầy đủ thông số máy + thời gian thực thi vào Chương 7.1 (`tab:runtime-env`).

---

## 3. Các Hạng mục Còn lại Cần Người dùng Bổ sung (Chỉ còn dữ liệu từ kho Git gốc)

> Đã điền hoàn tất Mã lớp **`174374` -- Nhóm `22`** và bảng phân công chi tiết **Phan Mạnh Hùng (`202418908`, $\approx 70\%$)** / **Phan Tiến Hưng (`202418912`, $\approx 30\%$)** tại `frontmatter.tex`, `ch01.tex`, `ch02.tex` (28/28 UC) và `ch07.tex`.

| Tệp LaTeX | Vị trí cần điền | Nội dung |
| :--- | :---: | :--- |
| `report/latex/chapters/ch07.tex` | L76–78 | Kết quả `git branch -a`, `git shortlog -sn --all`, trích `git log --oneline --no-merges` từ kho Git gốc |
| `report/latex/chapters/appendix_c.tex` | L28, L34 | Dán lịch sử `git log --oneline --no-merges` và `git shortlog -sn --no-merges --all` từ kho Git gốc |
| `report/latex/chapters/appendix_d.tex` | L15–18 | URL kho GitHub/GitLab, tên nhánh, commit hash 40 ký tự và tag phát hành |

---

## 4. Hạn chế Kỹ thuật Dài hạn (Tùy chọn P2 — Đã giải trình thẳng trong Chương 4.4 & 8.2)
- 15 Service modules vẫn viết dạng hàm thao tác trên `AsyncSession` (chưa tách `IRepository` DIP & `IClock`).
- 5/15 router (nổi bật `intelligence.py` 1.522 dòng) vẫn còn truy vấn SQLAlchemy trực tiếp.
- Máy trạng thái đơn hàng (`OutboundOrder`, `StockTransfer`) vẫn dùng chuỗi trạng thái + `if/elif`.
- Frontend chưa cài `zod`/`react-hook-form` và chưa có quét QR bằng camera WebRTC.
- `seed_data.py` để trống `user_warehouses` (0 dòng).
