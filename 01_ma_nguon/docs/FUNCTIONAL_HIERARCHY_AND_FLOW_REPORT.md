# BÁO CÁO SƠ ĐỒ PHÂN CẤP CHỨC NĂNG & SƠ ĐỒ LUỒNG CHỨC NĂNG — SMARTWMS 3D (PHẠM VI WMS TINH GỌN)

**Mục đích tài liệu:** Phản ánh chính xác kiến trúc chức năng (BFD — *Business Function Decomposition*), các luồng nghiệp vụ cốt lõi và cơ chế điều khiển **7 cờ tính năng (`Feature Flags`)** của **SmartWMS 3D** sau khi hoàn tất tinh gọn phạm vi về đúng chuẩn một hệ thống **WMS thực tế + Truy xuất Lô QR + 3D Digital Twin**.

**Quy mô hiện trạng sau tinh gọn (chế độ mặc định `FEATURE_* = false`, đối chiếu trực tiếp từ mã nguồn):**
- **6 nhánh nghiệp vụ Cấp 1 (`F1.1` – `F1.6`)** + **Cổng Xác thực & Bảo mật Tài khoản (`F1.0`)**
- **24 màn hình giao diện đang hoạt động** *(giảm từ 29 màn hình)*:
  - `4` màn hình trước đăng nhập / cổng bắt buộc (`/login`, `/forgot-password`, `/reset-password`, `/force-change-password`)
  - `1` trang bảo mật tài khoản cá nhân (`/account/security`)
  - **`19` màn hình nghiệp vụ WMS hoạt động** tương ứng **20 mục trên thanh điều hướng Sidebar** (`[3, 4, 4, 4, 2, 3]`)
  - `4` route ERP/BI/BPM đã ẩn và tự động chuyển hướng về `/dashboard`: `/procurement`, `/orders`, `/workflows`, `/intelligence`
  - `1` route danh mục `/categories` đã gộp trực tiếp thành tab trong `/products?tab=categories` *(vẫn tự động redirect nếu truy cập URL cũ)*
- **145 `/api/v1` REST API endpoints đang hoạt động** trên **12 router** *(tổng cộng **223** REST endpoints trên 15 router khi bật đủ 7 cờ; **78** endpoints thuộc phân hệ ẩn trả về `HTTP 404` khi cờ tắt; kèm endpoint nội bộ `/metrics`)*
- **2 kênh WebSocket realtime đang hoạt động** (`/ws/warehouse/{warehouse_id}`, `/ws/alerts`; kênh `/ws/optimization/{run_id}` đóng với mã `4404` khi `FEATURE_OPT_ADVANCED=false`)
- **7 vai trò RBAC** · **86 quyền nguyên vẹn trong DB** (**75 quyền** hiển thị trên Ma trận Phân quyền UI mặc định, **11 quyền** tự động ẩn theo cờ) · **65 bảng `public` + 11 bảng `analytics` được bảo toàn 100%** *(không xóa bảng, không xóa dữ liệu)*

> [!TIP]
> **Quy ước màu sắc trên các sơ đồ BFD bên dưới:**
> - **Xanh lá (`core` — Đang hoạt động, Lõi WMS bắt buộc):** Luồng xương sống Nhập → QC → Tồn → Xuất → Truy xuất → 3D Digital Twin + Bảo mật Auth/RBAC.
> - **Xanh dương (`kept` — Đang hoạt động, Đã tinh gọn phần trùng lặp):** Phân hệ giữ lại nhưng đã lọc bớt thuật toán/tab/tham số dư thừa (`3D Twin`, `Tối ưu 2 thuật toán`, `Settings 9 tham số`).
> - **Vàng (`merged` — Đã gộp màn hình):** `/categories` đã gộp vào `/products?tab=categories` (giữ nguyên API `/api/v1/categories`).
> - **Xám viền nét đứt (`hiddenFlag` — Đang ẩn mặc định bằng Feature Flag `= false`):** Các phân hệ ERP/BI/BPM hoặc tab nâng cao đang tắt (ẩn menu, redirect `/dashboard`, API trả `404`, tắt tác vụ nền), có thể bật lại tức thì qua `.env`.

---

## PHẦN 1: SƠ ĐỒ PHÂN CẤP CHỨC NĂNG (FUNCTIONAL HIERARCHY / BFD)

### 1.1 Sơ đồ Tổng thể Cấp 0 → Cấp 1 → Cấp 2 (Đánh dấu Phần Hoạt động / Đã Gộp / Đã Ẩn)

```mermaid
flowchart TD
    ROOT["F0: HỆ THỐNG SMARTWMS 3D (WMS TINH GỌN)"]

    F0["F1.0 Xác thực & Bảo mật Tài khoản"]
    F1["F1.1 Quản trị Hệ thống"]
    F2["F1.2 Quản lý Danh mục"]
    F3["F1.3 Lô, Tồn & Truy xuất"]
    F4["F1.4 Vận hành Kho"]
    F5["F1.5 3D Twin & Tối ưu"]
    F6["F1.6 Điều hành, Báo cáo & Cảnh báo"]

    ROOT --> F0
    ROOT --> F1
    ROOT --> F2
    ROOT --> F3
    ROOT --> F4
    ROOT --> F5
    ROOT --> F6

    %% F1.0
    F0 --> F01["F1.0.1 Đăng nhập & Remember Me theo Vai trò (/login)"]
    F0 --> F02["F1.0.2 Quên & Đặt lại MK (/forgot-password, /reset-password)"]
    F0 --> F03["F1.0.3 Đổi MK bắt buộc (/force-change-password)"]
    F0 --> F04["F1.0.4 Quản lý Phiên & Đổi MK (/account/security)"]

    %% F1.1
    F1 --> F11["F1.1.1 Người dùng, Scope & Ma trận 75/86 Quyền (/users)"]
    F1 --> F12["F1.1.2 Nhật ký Kiểm toán (/audit-logs)"]
    F1 --> F13["F1.1.3 Cấu hình 9 Tham số Vận hành & Bảo mật (/settings)"]

    %% F1.2
    F2 --> F21["F1.2.1 Sản phẩm, Cây Danh mục & Tính ABC 90d (/products)"]
    F2 --> F22["F1.2.2 [ĐÃ GỘP VÀO /products?tab=categories] Danh mục (/categories)"]
    F2 --> F23["F1.2.3 Nhà cung cấp (/suppliers)"]
    F2 --> F24["F1.2.4 Quản lý Nhà kho (/warehouses)"]
    F2 --> F25["F1.2.5 Vị trí 4 cấp 3D (/storage-locations)"]

    %% F1.3
    F3 --> F31["F1.3.1 Vòng đời Lô hàng (/batches)"]
    F3 --> F32["F1.3.2 Sổ cái & Điều chỉnh Tồn (/inventory)"]
    F3 --> F33["F1.3.3 Kiểm kê Định kỳ & QR (/cycle-counts)"]
    F3 --> F34["F1.3.4 Truy xuất, QR & Recall (/traceability)"]

    %% F1.4
    F4 -.-> F41["F1.4.1 [ẨN: FEATURE_PROCUREMENT] Mua hàng PR/PO (/procurement)"]
    F4 --> F42["F1.4.2 Nhập kho Trực tiếp & Putaway (/inbound)"]
    F4 --> F43["F1.4.3 Kiểm soát Chất lượng QC (/quality-control)"]
    F4 -.-> F44["F1.4.4 [ẨN: FEATURE_SALES_ORDERS] Đơn bán hàng SO (/orders)"]
    F4 --> F45["F1.4.5 Xuất kho Trực tiếp FEFO/FIFO (/outbound)"]
    F4 --> F46["F1.4.6 Điều chuyển 2 pha (/transfers)"]

    %% F1.5
    F5 --> F51["F1.5.1 Bản sao số 3D: Scene, 2D, 3 Heatmap, Pick Path (/digital-twin)"]
    F5 --> F52["F1.5.2 Tối ưu Kho: Pick Path 2-Opt & ABC Slotting (/analytics?tab=optimization)"]

    %% F1.6
    F6 --> F61["F1.6.1 Dashboard Điều hành từ public.* (/dashboard)"]
    F6 -.-> F62["F1.6.2 [ẨN: FEATURE_INTELLIGENCE] BI & ELT analytics.* (/intelligence)"]
    F6 --> F63["F1.6.3 6 Báo cáo Excel/PDF từ public.* (/analytics)"]
    F6 --> F64["F1.6.4 Cảnh báo Realtime (/notifications)"]
    F6 -.-> F65["F1.6.5 [ẨN: FEATURE_WORKFLOWS] Duyệt đa cấp, SLA & Ngoại lệ (/workflows)"]

    classDef root fill:#1e293b,stroke:#0f172a,color:#f8fafc,stroke-width:2px
    classDef core fill:#dcfce7,stroke:#15803d,color:#14532d,stroke-width:1.5px
    classDef kept fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a,stroke-width:1.5px
    classDef merged fill:#fef9c3,stroke:#ca8a04,color:#854d0e,stroke-width:1.5px
    classDef hiddenFlag fill:#f1f5f9,stroke:#94a3b8,color:#64748b,stroke-width:1.5px,stroke-dasharray: 5 5

    class ROOT root
    class F01,F02,F03,F04,F11,F12,F21,F23,F24,F25,F31,F32,F33,F34,F42,F43,F45,F46,F61,F63,F64 core
    class F13,F51,F52 kept
    class F22 merged
    class F41,F44,F62,F65 hiddenFlag
```

---

### 1.2 Sơ đồ Phân rã Chi tiết Cấp 3 theo Từng Nhánh

#### A. Nhánh `F1.0` & `F1.1` — Xác thực, Bảo mật & Quản trị Hệ thống (Hoạt động 100%)

```mermaid
flowchart LR
    G1["F1.0 & F1.1 Quản trị & Bảo mật"]

    G1 --> A1["F1.0.1 Đăng nhập & Cookie HttpOnly"]
    A1 --> A1a["Username hoặc Email + Hiện/Ẩn MK"]
    A1 --> A1b["Remember Me 30d (Chỉ Quản lý/Admin; Khóa với NV sàn kho)"]
    A1 --> A1c["Xoay vòng Refresh Token & Chống tái sử dụng"]

    G1 --> A2["F1.0.2–F1.0.4 Khôi phục & Phiên"]
    A2 --> A2a["Quên mật khẩu (Email SMTP / Dev Sink)"]
    A2 --> A2b["Đặt lại mật khẩu (Token đơn lần 20p)"]
    A2 --> A2c["Đổi MK & Chặn trùng 5 MK gần nhất"]
    A2 --> A2d["Xem & Thu hồi Phiên theo thiết bị"]

    G1 --> A3["F1.1.1 Người dùng, RBAC & Scope"]
    A3 --> A3a["CRUD Tài khoản & Khóa/Mở khóa"]
    A3 --> A3b["Ma trận Phân quyền động (75 Quyền hoạt động / 11 Quyền ẩn theo cờ)"]
    A3 --> A3c["Admin Ép đổi mật khẩu / Gửi link reset"]
    A3 --> A3d["Admin Thu hồi phiên & Giới hạn Phạm vi Kho"]

    G1 --> A4["F1.1.2–F1.1.3 Audit & Cấu hình"]
    A4 --> A4a["Nhật ký Kiểm toán Append-only + Xuất XLSX/CSV"]
    A4 --> A4b["9 Tham số Vận hành & Bảo mật thiết yếu (/settings)"]
```

#### B. Nhánh `F1.2` & `F1.3` — Danh mục, Lô hàng, Tồn kho & Truy xuất (Hoạt động 100%)

```mermaid
flowchart LR
    G2["F1.2 & F1.3 Danh mục, Lô & Tồn kho"]

    G2 --> B1["F1.2 Danh mục Chuẩn"]
    B1 --> B1a["Sản phẩm / SKU + Tính lại phân loại ABC 90 ngày từ public.*"]
    B1 --> B1b["Tab Cây Danh mục sản phẩm đa cấp (Gộp trong /products)"]
    B1 --> B1c["Hồ sơ Nhà cung cấp (/suppliers)"]
    B1 --> B1d["Nhà kho & Cấu trúc 4 cấp Zone-Rack-Level-Bin"]

    G2 --> B2["F1.3.1 Vòng đời Lô hàng"]
    B2 --> B2a["Quản lý Lô (NSX, HSD, Trạng thái QC/Recall)"]
    B2 --> B2b["Quét tự động Lô hết hạn (Scan Expired + Worker định kỳ)"]
    B2 --> B2c["Tạo mã QR Lô & In nhãn PDF"]

    G2 --> B3["F1.3.2–F1.3.3 Tồn kho & Kiểm kê"]
    B3 --> B3a["Tồn kho đa chiều (On-hand, Reserved, Quarantined)"]
    B3 --> B3b["Sổ cái Sự kiện Lô Bất biến (BatchEvent Ledger)"]
    B3 --> B3c["Phiếu Điều chỉnh Tồn kho (Duyệt trực tiếp Maker-Checker)"]
    B3 --> B3d["Kế hoạch & Phiên Kiểm kê Định kỳ + Quét QR"]

    G2 --> B4["F1.3.4 Truy xuất & Thu hồi"]
    B4 --> B4a["Quét QR / Tra cứu chuỗi cung ứng ngược & xuôi"]
    B4 --> B4b["Chiến dịch Thu hồi Lô (Duyệt trực tiếp + Cách ly tự động)"]
    B4 --> B4c["In nhãn QR Vị trí Bin hàng loạt (PDF)"]
```

#### C. Nhánh `F1.4` — Vận hành Kho (Luồng Lõi Hoạt động Độc lập, Ẩn PR/PO & SO)

```mermaid
flowchart LR
    G3["F1.4 Vận hành Kho"]

    G3 -.-> C1["F1.4.1 [ẨN: FEATURE_PROCUREMENT] Mua hàng"]
    C1 -.-> C1a["[ẨN] Replenishment, PR, PO, Lịch nhập dự kiến & Scorecard NCC"]

    G3 --> C2["F1.4.2–F1.4.3 Nhập kho & QC (Hoạt động)"]
    C2 --> C2a["Phiếu Nhập kho trực tiếp (Tạo, Xác nhận trực tiếp, Tiếp nhận)"]
    C2 --> C2b["Xác thực Quét QR/Barcode khi Nhận hàng"]
    C2 --> C2c["Kiểm soát Chất lượng (Pass/Fail/Override)"]
    C2 --> C2d["Cất hàng lên kệ (Putaway vào Bin 3D)"]

    G3 -.-> C3_HIDE["F1.4.4 [ẨN: FEATURE_SALES_ORDERS] Đơn bán hàng"]
    C3_HIDE -.-> C3a["[ẨN] Đơn Bán hàng (SO) & Nút tạo phiếu xuất từ SO"]

    G3 --> C3["F1.4.5 Xuất kho FEFO/FIFO (Hoạt động)"]
    C3 --> C3b["Tạo Phiếu Xuất trực tiếp + Duyệt trực tiếp + Phân bổ FEFO/FIFO"]
    C3 --> C3c["Tác vụ Lấy hàng (Pick Task + Quét QR)"]
    C3 --> C3d["Xuất kho giao vận (Dispatch)"]

    G3 --> C4["F1.4.6 Điều chuyển 2 pha (Hoạt động)"]
    C4 --> C4a["Tạo & Phê duyệt trực tiếp Lệnh Điều chuyển"]
    C4 --> C4b["Pha 1: Xuất chuyển (In-Transit)"]
    C4 --> C4c["Pha 2: Nhận tại Bin/Kho đích + Quét QR"]

    classDef hiddenFlag fill:#f1f5f9,stroke:#94a3b8,color:#64748b,stroke-dasharray: 5 5
    class C1,C1a,C3_HIDE,C3a hiddenFlag
```

#### D. Nhánh `F1.5` & `F1.6` — 3D Digital Twin, Tối ưu, Báo cáo & Cảnh báo

```mermaid
flowchart LR
    G4["F1.5 & F1.6 3D, Tối ưu & Điều hành"]

    G4 --> D1["F1.5.1 Bản sao số 3D (/digital-twin)"]
    D1 --> D1a["Cảnh 3D WebGL + Lưới 2D dự phòng + Cảnh báo Đỏ Recall (#be123c)"]
    D1 --> D1b["3 Heatmap giữ lại: Mức lấp đầy, HSD sắp hết, Tần suất pick 30d"]
    D1 --> D1c["Tuyến đường Lấy hàng 3D (Picking Path) & Mức sử dụng Không gian"]
    D1 -.-> D1d["[ẨN: FEATURE_TWIN_PLAYBACK / WHATIF] Tab Playback & What-If"]
    D1 -.-> D1f["[ẨN: FEATURE_OPT_ADVANCED] 3 Heatmap phụ: Trạng thái, Tuổi tồn, Tải kệ"]

    G4 --> D2["F1.5.2 Tối ưu Kho (/analytics?tab=optimization)"]
    D2 --> D2a["2 Thuật toán giữ lại: Pick Path 2-Opt & ABC Slotting"]
    D2 -.-> D2b["[ẨN: FEATURE_OPT_ADVANCED] FEFO tư vấn, Recall Impact, EWMA/ROP, Rebalance & WS Opt"]

    G4 --> D3["F1.6.1, F1.6.3, F1.6.4 Điều hành & Báo cáo (Hoạt động)"]
    D3 --> D3a["Dashboard Điều hành trực tiếp từ public.* (/dashboard)"]
    D3 --> D3b["6 Báo cáo Nghiệp vụ Excel/PDF trực tiếp từ public.* (/analytics)"]
    D3 --> D3c["Trung tâm Cảnh báo & Push WebSocket /ws/alerts (/notifications)"]

    G4 -.-> D4["F1.6.2 & F1.6.5 [ẨN: FEATURE_INTELLIGENCE / WORKFLOWS]"]
    D4 -.-> D4a["[ẨN] ABC-XYZ, Aging, Dead Stock, Risk, BI KPIs & Job ELT/DQ"]
    D4 -.-> D4b["[ẨN] Duyệt đa cấp, Quy tắc duyệt, Ngoại lệ, SLA & Báo cáo định kỳ"]

    classDef hiddenFlag fill:#f1f5f9,stroke:#94a3b8,color:#64748b,stroke-dasharray: 5 5
    class D1d,D1f,D2b,D4,D4a,D4b hiddenFlag
```

---

## PHẦN 2: SƠ ĐỒ LUỒNG CHỨC NĂNG SAU TINH GỌN

### 2.1 Luồng Lõi Vận hành Kho Khép kín: Nhập → QC → Tồn → Xuất → Truy xuất → 3D

```mermaid
flowchart LR
    subgraph HIDDEN_ERP ["PHÂN HỆ ĐÃ ẨN MẶC ĐỊNH (FEATURE_* = false)"]
        P_HIDE["Mua hàng PR/PO (/procurement - 404)"]
        SO_HIDE["Đơn Bán hàng SO (/orders - 404)"]
        WF_HIDE["Workflow Duyệt đa cấp (/workflows - 404)"]
    end

    subgraph CORE_IN ["1. NHẬP KHO TRỰC TIẾP & QC"]
        I1["Tạo & Xác nhận Phiếu Nhập trực tiếp (/inbound)"] --> I2["Tiếp nhận + Quét QR/Barcode"]
        I2 --> I3["Tạo Lô (PENDING_QC) tại Bin Cách ly"]
        I3 --> I4{"Kiểm định QC (/quality-control)"}
        I4 -- "PASS" --> I5["Quét QR Lô/Bin + Putaway lên Kệ"]
        I4 -- "FAIL" --> I6["Cách ly Lô (Chặn tuyệt đối Xuất kho)"]
    end

    subgraph CORE_INV ["2. TỒN KHO, KIỂM KÊ & THU HỒI"]
        S1["Inventory Stocks & BatchEvent Ledger"]
        S2["Kiểm kê Định kỳ -> Phiếu Điều chỉnh -> Duyệt trực tiếp"]
        S3["Điều chuyển 2 pha giữa các Bin/Kho"]
        S4["Recall 2 bước -> Cách ly tồn + Đỏ rực (#be123c) trên 3D"]
    end

    subgraph CORE_OUT ["3. XUẤT KHO TRỰC TIẾP FEFO/FIFO"]
        O1["Tạo & Duyệt Phiếu Xuất trực tiếp (/outbound)"] --> O2["Phân bổ tự động FEFO (Ưu tiên HSD gần nhất)"]
        O2 --> O3["Pick Task + Quét QR + Lộ trình 3D 2-Opt"]
        O3 --> O4["Xuất kho Giao vận (Dispatch)"]
    end

    P_HIDE -. "Tắt mặc định" .-> I1
    SO_HIDE -. "Tắt mặc định" .-> O1
    WF_HIDE -. "Duyệt trực tiếp không phụ thuộc WF" .-> CORE_IN
    I5 --> S1
    S1 <--> S2
    S1 <--> S3
    S1 <--> S4
    S1 --> O2
    O4 --> S1

    classDef hiddenFlag fill:#f1f5f9,stroke:#94a3b8,color:#64748b,stroke-dasharray: 5 5
    class P_HIDE,SO_HIDE,WF_HIDE hiddenFlag
```

### 2.2 Luồng Dữ liệu Thời gian thực, Báo cáo `public.*`, Phân loại ABC & Cảnh báo

```mermaid
flowchart LR
    OP["PostgreSQL public.* (65 bảng vận hành lõi)"]

    OP --> WS["PG LISTEN/NOTIFY -> 2 Kênh WebSocket Hoạt động"]
    WS --> DT["/digital-twin: Scene 3D, Lưới 2D, 3 Heatmap, Pick Path (/ws/warehouse/{id})"]
    WS --> AL["/notifications & Chuông Topbar: Cảnh báo Lô hết hạn/Recall (/ws/alerts)"]

    OP --> ABC["Tính phân loại ABC Pareto 90 ngày trực tiếp từ public.* (API + Worker đêm)"]
    ABC --> OPT["/analytics?tab=optimization: ABC Slotting & Pick Path 2-Opt"]

    OP --> DASH["/dashboard: KPI Tồn kho, Giá trị tồn, Biến động 7d & Cảnh báo thiếu hàng"]
    OP --> REP["/analytics: Đầy đủ 6 Báo cáo Excel/PDF (BC01–BC06 chạy từ public.*)"]

    OP -. "Tắt mặc định (FEATURE_INTELLIGENCE=false)" .-> BI_HIDE["ELT Pipeline & Schema analytics.* (11 bảng bảo toàn trong DB)"]

    classDef hiddenFlag fill:#f1f5f9,stroke:#94a3b8,color:#64748b,stroke-dasharray: 5 5
    class BI_HIDE hiddenFlag
```

---

## PHẦN 3: BẢNG TRẠNG THÁI TOÀN BỘ PHÂN HỆ & API TRONG PHẠM VI MỚI

| Mã | Phân hệ / Chức năng | Route UI | API Hoạt động / Tổng | Trạng thái mặc định (`flags=false`) |
| :--- | :--- | :--- | :---: | :--- |
| **F1.0.1** | Đăng nhập + Chính sách khóa Remember Me 30d cho vai trò sàn kho | `/login` | `4 / 4` | **Đang hoạt động** |
| **F1.0.2** | Quên mật khẩu & Đặt lại mật khẩu qua Email / Dev Sink | `/forgot-password`, `/reset-password` | `3 / 3` (+2 dev) | **Đang hoạt động** |
| **F1.0.3** | Bắt buộc đổi mật khẩu khi Admin yêu cầu | `/force-change-password` | `1 / 1` | **Đang hoạt động** |
| **F1.0.4** | Bảo mật cá nhân: Đổi mật khẩu, Quản lý & Thu hồi Phiên thiết bị | `/account/security` | `5 / 5` | **Đang hoạt động** |
| **F1.1.1** | Người dùng, Phạm vi Kho & Ma trận Phân quyền động (`75/86` quyền) | `/users` | `13 / 13` | **Đang hoạt động** |
| **F1.1.2** | Nhật ký Kiểm toán bất biến (Audit Logs) & Xuất XLSX/CSV | `/audit-logs` | `2 / 2` | **Đang hoạt động** |
| **F1.1.3** | Cấu hình Hệ thống (lọc còn `9` tham số vận hành & bảo mật cốt lõi) | `/settings` | `2 / 2` | **Đang hoạt động (Đã tinh gọn)** |
| **F1.2.1** | Sản phẩm, Tính lại ABC 90 ngày (`public.*`) & Tab Cây Danh mục | `/products` (`?tab=categories`) | `7 / 7` | **Đang hoạt động (Đã gộp Categories)** |
| **F1.2.2** | API Danh mục sản phẩm phân cấp (UI redirect về `/products?tab=categories`) | `/categories` → redirect | `3 / 3` | **Đã gộp UI, Giữ nguyên API** |
| **F1.2.3** | Quản lý Nhà cung cấp | `/suppliers` | `5 / 5` | **Đang hoạt động** |
| **F1.2.4** | Quản lý Nhà kho & Health/Ready Probes | `/warehouses` | `6 / 6` | **Đang hoạt động** |
| **F1.2.5** | Vị trí lưu trữ 4 cấp 3D (Zone → Rack → Level → Bin) | `/storage-locations` | `10 / 10` | **Đang hoạt động** |
| **F1.3.1** | Vòng đời Lô hàng, Quét hết hạn & In nhãn QR Lô | `/batches` | `5 / 5` | **Đang hoạt động** |
| **F1.3.2** | Tồn kho đa chiều, Sổ cái bất biến & Điều chỉnh Tồn | `/inventory` | `7 / 7` | **Đang hoạt động** |
| **F1.3.3** | Kiểm kê Định kỳ (Cycle Count) & Quét QR Sàn kho | `/cycle-counts` | `16 / 16` | **Đang hoạt động** |
| **F1.3.4** | Truy xuất nguồn gốc (Ngược/Xuôi), Quét QR & Thu hồi Lô (Recall) | `/traceability` | `7 / 7` | **Đang hoạt động** |
| **F1.4.1** | Mua hàng (Replenishment, PR, PO, Lịch nhập dự kiến, Scorecard NCC) | `/procurement` → `/dashboard` | `0 / 24` | **Đang ẩn (`FEATURE_PROCUREMENT=false`)** |
| **F1.4.2** | Nhập kho trực tiếp & Cất hàng lên kệ (Putaway) | `/inbound` | `8 / 8` | **Đang hoạt động** |
| **F1.4.3** | Kiểm soát Chất lượng (QC Inspection & Override) | `/quality-control` | `3 / 3` | **Đang hoạt động** |
| **F1.4.4** | Đơn bán hàng (Sales Orders) | `/orders` → `/dashboard` | `0 / 6` | **Đang ẩn (`FEATURE_SALES_ORDERS=false`)** |
| **F1.4.5** | Xuất kho trực tiếp FEFO/FIFO, Pick Task & Dispatch | `/outbound` | `9 / 9` | **Đang hoạt động** |
| **F1.4.6** | Điều chuyển nội bộ / liên kho 2 pha | `/transfers` | `7 / 7` | **Đang hoạt động** |
| **F1.5.1** | Bản sao số 3D (Scene, 2D Grid, 3 Heatmap, Pick Path, Space, Layout) | `/digital-twin` | `4 / 6` (+1 WS) | **Đang hoạt động (Ẩn Playback & What-If)** |
| **F1.5.2** | Tối ưu Kho (giữ Pick Path 2-Opt & ABC Slotting) | `/analytics?tab=optimization` | `4 / 7` (WS đóng) | **Đang hoạt động (Ẩn 4 thuật toán phụ)** |
| **F1.6.1** | Dashboard Điều hành KPI (chạy 100% trên `public.*`) | `/dashboard` | `1 / 1` | **Đang hoạt động** |
| **F1.6.2** | Phân tích & BI Tồn kho (`analytics.*`, ABC-XYZ, Aging, Dead Stock, BI, ELT) | `/intelligence` → `/dashboard` | `0 / 21` | **Đang ẩn (`FEATURE_INTELLIGENCE=false`)** |
| **F1.6.3** | 6 Báo cáo Thống kê Xuất Excel / PDF (`BC01`–`BC06` trên `public.*`) | `/analytics` | `6 / 6` | **Đang hoạt động** |
| **F1.6.4** | Trung tâm Cảnh báo Realtime & WebSocket `/ws/alerts` | `/notifications` | `5 / 5` (+1 WS) | **Đang hoạt động** |
| **F1.6.5** | Tự động hóa Quy trình (Duyệt đa cấp, Ngoại lệ, SLA, Báo cáo định kỳ) | `/workflows` → `/dashboard` | `0 / 22` | **Đang ẩn (`FEATURE_WORKFLOWS=false`)** |
| **Tổng** | **24 màn hình hoạt động (20 mục Sidebar)** | — | **145 / 223 API** (+2/3 WS) | **Tinh gọn chuẩn WMS thực tế** |

---

## PHẦN 4: BẢNG TỔNG KẾT 7 FEATURE FLAGS & HƯỚNG DẪN BẬT LẠI KHI MỞ RỘNG

### 4.1 Bảng Tổng kết 7 Cờ Tính năng Tập trung

Cấu hình tập trung nằm tại:
- **Backend:** `.env` / `backend/app/core/config.py` & `backend/app/core/feature_flags.py`
- **Frontend:** `.env` (`VITE_*`) / `frontend/src/config/featureFlags.ts`

| STT | Biến Backend (`.env`) | Biến Frontend (`.env`) | Mặc định | Thành phần bị ẩn / tắt khi `= false` | Thành phần khôi phục khi `= true` |
| :---: | :--- | :--- | :---: | :--- | :--- |
| **1** | `FEATURE_PROCUREMENT` | `VITE_FEATURE_PROCUREMENT` | `false` | Ẩn menu & chặn `/procurement` → `/dashboard`; ẩn nút *"Tạo phiếu nhập từ PO"* trên `/inbound`; trả `404` cho `24` API PR/PO/Replenishment/Scorecard/Expected Schedule; tắt job nền `supplier_scorecards`; ẩn `4` quyền `procurement:*` trên UI ma trận RBAC. | Mở lại toàn bộ phân hệ Mua hàng PR/PO, Lịch nhập dự kiến, Bảng điểm NCC, nút nhận hàng từ PO và job tính điểm NCC. |
| **2** | `FEATURE_SALES_ORDERS` | `VITE_FEATURE_SALES_ORDERS` | `false` | Ẩn menu & chặn `/orders` → `/dashboard`; ẩn nút *"Tạo phiếu xuất từ SO"* trên `/outbound`; trả `404` cho `6` API `/sales-orders*`; ẩn `6` quyền `sales_order:*` trên UI ma trận RBAC. | Mở lại quản lý Đơn bán hàng (SO) và luồng sinh Phiếu xuất kho 1-chạm từ SO. |
| **3** | `FEATURE_WORKFLOWS` | `VITE_FEATURE_WORKFLOWS` | `false` | Ẩn menu & chặn `/workflows` → `/dashboard`; trả `404` cho `22` API duyệt đa cấp, quy tắc duyệt, ngoại lệ, SLA & báo cáo định kỳ; tắt job nền SLA, Outbox & Scheduled Reports; ẩn quyền `workflow:manage` trên UI ma trận RBAC. *(Duyệt trực tiếp trên Inbound/Outbound/Transfer/Adjustment/Recall vẫn chạy độc lập).* | Mở lại Engine Phê duyệt Đa cấp, Giám sát SLA, Quản lý Ngoại lệ và Lịch gửi Báo cáo Tự động. |
| **4** | `FEATURE_INTELLIGENCE` | `VITE_FEATURE_INTELLIGENCE` | `false` | Ẩn menu & chặn `/intelligence` → `/dashboard`; trả `404` cho `21` API `/intelligence/*`, `/bi/*`, `/demand-forecasts*`, `/admin/jobs/*`; tắt pipeline ELT & Data Quality trên `analytics.*` (thay bằng job tính ABC trực tiếp trên `public.*`); ẩn các tham số ELT/BI nâng cao trong `/settings`. *(Dashboard & 6 báo cáo Excel/PDF vẫn chạy từ `public.*`).* | Mở lại toàn bộ kho dữ liệu `analytics.*`, Ma trận ABC-XYZ 9 ô, Aging/Dead Stock, Dự báo Holt/Croston, Executive BI KPIs và giám sát Job ELT/DQ. |
| **5** | `FEATURE_TWIN_PLAYBACK` | `VITE_FEATURE_TWIN_PLAYBACK` | `false` | Ẩn tab **Playback** trên `/digital-twin`; trả `404` cho `GET /api/v1/digital-twin/warehouses/{id}/playback`. | Mở lại trình phát lại lịch sử biến động tồn kho 3D theo chuỗi thời gian thực. |
| **6** | `FEATURE_TWIN_WHATIF` | `VITE_FEATURE_TWIN_WHATIF` | `false` | Ẩn tab **What-If** trên `/digital-twin`; trả `404` cho `POST /api/v1/digital-twin/warehouses/{id}/simulate`. | Mở lại công cụ mô phỏng kịch bản 3D chỉ đọc (`SLOTTING_PREVIEW`, `REBALANCE_PREVIEW`, `INBOUND_WAVE_FIT`). |
| **7** | `FEATURE_OPT_ADVANCED` | `VITE_FEATURE_OPT_ADVANCED` | `false` | Trên `/analytics?tab=optimization`: chỉ giữ **Pick Path 2-Opt** & **ABC Slotting**, ẩn 4 thuật toán phụ (`FEFO_ROUTING`, `SPACE_REBALANCE`, `ANOMALY_RISK`, EWMA/ROP, Recall Analysis — trả `404`); đóng `/ws/optimization/{run_id}` (`4404`); trên `/digital-twin`: ẩn 3 Heatmap phụ (Trạng thái, Tuổi tồn, Tải kệ). | Mở lại đầy đủ 6 thuật toán tối ưu hóa, kênh WebSocket tiến độ tối ưu và đủ 6 chế độ Heatmap trên 3D Digital Twin. |

---

### 4.2 Hướng dẫn Bật lại Từng Phân hệ (hoặc Khôi phục Toàn bộ Hệ thống Enterprise)

Vì toàn bộ bảng CSDL (`65 public + 11 analytics`), dữ liệu, quyền RBAC (`86 quyền`) và mã nguồn nghiệp vụ đều được **bảo toàn nguyên vẹn**, bạn có thể bật lại bất kỳ phân hệ nào chỉ với 3 bước cấu hình:

1. **Cập nhật tệp `.env` ở thư mục gốc dự án** *(chọn đúng cặp cờ `FEATURE_*` và `VITE_FEATURE_*` của phân hệ muốn mở, đổi từ `false` sang `true`)*:
   ```dotenv
   # Ví dụ bật lại Mua hàng (PR/PO) và Mô phỏng 3D What-If:
   FEATURE_PROCUREMENT=true
   VITE_FEATURE_PROCUREMENT=true

   FEATURE_TWIN_WHATIF=true
   VITE_FEATURE_TWIN_WHATIF=true
   ```
   *(Lưu ý: Nếu bật `FEATURE_PROCUREMENT=true` và muốn dùng quy trình duyệt PR 2 cấp > 50 triệu VNĐ, hãy bật kèm `FEATURE_WORKFLOWS=true` và `VITE_FEATURE_WORKFLOWS=true`; nếu chỉ bật `FEATURE_PROCUREMENT=true` độc lập, hệ thống vẫn an toàn bỏ qua engine workflow đa cấp).*

2. **Khởi động lại Backend API & Worker nền** để FastAPI gắn lại router tương ứng và kích hoạt lại job định kỳ:
   ```bash
   # Môi trường phát triển local:
   cd backend && .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   # (Tùy chọn) Chạy worker nền nếu bật FEATURE_INTELLIGENCE hoặc FEATURE_WORKFLOWS:
   cd backend && .venv/bin/python -m app.worker --once
   ```

3. **Khởi động lại Vite Dev Server (hoặc Build lại Frontend Production)** để giao diện cập nhật biến `VITE_FEATURE_*`:
   ```bash
   # Dev server:
   cd frontend && npm run dev -- --host 0.0.0.0 --port 5173 --strictPort
   # Hoặc build gói production:
   cd frontend && npm run build
   ```
