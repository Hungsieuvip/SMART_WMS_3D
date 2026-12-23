# Bộ 16 Sơ đồ Vector PDF Chuẩn Học thuật — SmartWMS 3D (Nhóm 22)

Thư mục này lưu giữ bộ **16 sơ đồ kiến trúc và UML chuẩn hóa** theo bảng màu học thuật **SmartWMS 3D FaMI HUST** (Navy `#145388` · Teal `#0f766e` · Ink `#162436` · Paper `#f7f8fa`), được thiết kế ở dạng HTML/SVG độc lập tại [`html/`](html/) và kết xuất sang **PDF vector siêu nét** tại [`rendered/`](rendered/) để nhúng trực tiếp vào báo cáo LaTeX (`report/latex/main.tex` — biên dịch nhanh và không vỡ chữ trên Overleaf `pdfLaTeX`).

Các tệp PlantUML nguyên thủy ban đầu (`01..11.puml`) vẫn được giữ lại ở thư mục gốc này để đối chiếu lưu trữ.

## Danh mục 16 Sơ đồ theo đúng Thứ tự Chương Mục

| # | Mã tệp (`html/*.html` → `rendered/*.pdf`) | Vị trí trong báo cáo | Tỷ lệ W/H | Cỡ chữ thân trên A4 |
|---:|---|---|---:|---:|
| 01 | `01_use_case_overview` | Chương 2 — Mục 2.2.1 (trước Bảng 28 UC) | `1.24` | `6.1–7.1 pt` |
| 02 | `02_system_architecture` | Chương 3 — Mục 3.1.1 (Kiến trúc 4 tầng & Docker) | `1.27` | `6.1–7.1 pt` |
| 03 | `03_class_overview` | Chương 3 — Mục 3.2.2 (Tổng quan 5 cụm Lean Core) | `1.57` | `6.1–7.1 pt` |
| 04 | `04_class_identity_rbac` | Chương 3 — Mục 3.2.2 (Cụm 1: Định danh, RBAC & CurrentUser) | `1.34` | `6.1–7.1 pt` |
| 05 | `05_class_master_topology` | Chương 3 — Mục 3.2.2 (Cụm 2: Danh mục & Kho 4 cấp 3D) | `1.57` | `6.1–7.1 pt` |
| 06 | `06_class_batch_inventory` | Chương 3 — Mục 3.2.2 (Cụm 3: Lô, Sổ cái Tồn & Thu hồi) | `1.57` | `6.1–7.1 pt` |
| 07 | `07_class_operations_cycle` | Chương 3 — Mục 3.2.2 (Cụm 4: Nghiệp vụ Kho & Kiểm kê M1) | `1.41` | `6.1–7.1 pt` |
| 08 | `08_seq_inbound_qc` | Chương 3 — Mục 3.4.1 (Tuần tự 1A: Tiếp nhận, QR HMAC & QC) | `1.29` | `6.2–7.2 pt` |
| 09 | `09_seq_putaway_3d_sync` | Chương 3 — Mục 3.4.1 (Tuần tự 1B: Split Putaway, Khóa 3 cấp & 3D) | `1.46` | `6.2–7.2 pt` |
| 10 | `10_seq_outbound_fefo_pick` | Chương 3 — Mục 3.4.2 (Tuần tự 2: Xuất kho FEFO/FIFO & Dispatch) | `1.28` | `6.2–7.2 pt` |
| 11 | `11_seq_batch_recall_2step` | Chương 3 — Mục 3.4.3 (Tuần tự 3: Thu hồi Lô 2 bước) | `1.30` | `6.2–7.2 pt` |
| 12 | `12_state_batch_inbound` | Chương 3 — Mục 3.4.4 (Trạng thái A: `Batch` & `InboundOrder`) | `1.38` | `6.2–7.2 pt` |
| 13 | `13_state_outbound_transfer` | Chương 3 — Mục 3.4.4 (Trạng thái B: `OutboundOrder` & `StockTransfer`) | `1.60` | `6.2–7.2 pt` |
| 14 | `14_oop_exceptions_mixins` | Chương 4 — Mục 4.1.4 (Ngoại lệ 3 cấp, Đa hình & ORM Mixins) | `1.38` | `6.1–7.1 pt` |
| 15 | `15_pattern_strategy_ocp` | Chương 4 — Mục 4.3 (GoF Strategy + Open/Closed Registry) | `1.53` | `6.1–7.1 pt` |
| 16 | `16_pattern_observer_factory` | Chương 4 — Mục 4.3 (Observer/Pub-Sub, Logging Strategy & Factories) | `1.55` | `6.1–7.1 pt` |

## Kiểm định chất lượng tự động (21/12/2026)

- `self_check.py` (accessible SVG, viewBox bounds, width budget): **16 / 16 OK (0 lỗi)**.
- `verify_geometry.py` (orthogonal routing, corner clearance, mask overlap, node collisions): **16 / 16 tệp, 0 lỗi (0 findings)**.
- Kết xuất vector PDF qua Chromium (`1 CSS px = 1 viewBox unit`, nhúng phông `Be Vietnam Pro` & `Geist Mono`): **16 / 16 PDF**, tổng dung lượng **2,3 MB** (sắc nét tuyệt đối ở mọi mức thu phóng và in A4).
