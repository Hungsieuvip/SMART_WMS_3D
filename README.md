# SmartWMS 3D — Hệ thống Quản lý Kho Hàng Thông minh

Bài tập lớn học phần **MI4090 — Lập trình hướng đối tượng** (Mã lớp `174374`, Nhóm `22`), Khoa Toán – Tin, Đại học Bách khoa Hà Nội.

- **Thành viên 1 (Nhóm trưởng):** Phan Mạnh Hùng — MSSV `202418908`
- **Thành viên 2:** Phan Tiến Hưng — MSSV `202418912`
- **Giảng viên hướng dẫn:** Trần Ngọc Thăng

## Cấu trúc kho lưu trữ

| Thư mục | Nội dung chính |
| :--- | :--- |
| `01_ma_nguon/` | Mã nguồn đầy đủ ứng dụng SmartWMS 3D (`backend/` FastAPI + PostgreSQL 16 + SQLAlchemy 2.0 + Alembic, `frontend/` React 18 + TypeScript + Three.js 3D Digital Twin, `docker-compose.yml`, `Makefile`, `scripts/`, `docs/`, `.github/workflows/ci.yml`). |
| `02_bao_cao/` | Báo cáo LaTeX cuối kỳ (`latex/main.tex` + 14 tệp `chapters/`), bộ 16 sơ đồ vector PDF/HTML/PlantUML (`diagrams/`), Checklist tự đánh giá Nhóm 22 (`.xlsx` & `.md`), tài liệu thuyết trình (`presentation_content/`) và các báo cáo kiểm kê/rà soát. |

## Khởi chạy nhanh

Xem hướng dẫn chi tiết tại [`01_ma_nguon/README.md`](01_ma_nguon/README.md) và Phụ lục A trong [`02_bao_cao/latex/chapters/appendix_a.tex`](02_bao_cao/latex/chapters/appendix_a.tex).

```bash
cd 01_ma_nguon
cp .env.example .env
docker compose up -d --build
```
