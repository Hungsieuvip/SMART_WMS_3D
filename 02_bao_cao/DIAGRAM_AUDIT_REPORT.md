# BÁO CÁO ĐÁNH GIÁ CHẤT LƯỢNG, THỨ TỰ & KHẢ NĂNG ĐỌC 11 BIỂU ĐỒ SMARTWMS 3D
*(Đối chiếu trực quan ảnh kết xuất, mã PlantUML, bố cục LaTeX A4 và quy chuẩn `/diagram-design`)*

> **Ngày kiểm định:** 21/12/2026
> **Phạm vi:** 11 tệp [`report/diagrams/*.puml`](diagrams/), 11 ảnh kết xuất PNG/JPG tại [`report/diagrams/rendered/`](diagrams/rendered/), 4 ảnh chụp màn hình tại [`report/latex/images/`](latex/images/), [`report/latex/main.tex`](latex/main.tex), các chương `ch02.tex`, `ch03.tex`, `ch04.tex`, `ch05.tex`, `ch06.tex` và gói [`SmartWMS3D_BaoCao_Nhom22_Overleaf.zip`](SmartWMS3D_BaoCao_Nhom22_Overleaf.zip).

---

## Tóm tắt Kết luận 4 Tiêu chí

| Tiêu chí | Đánh giá tổng thể | Mức nghiêm trọng |
|---|---|---|
| **1. Thứ tự sắp xếp biểu đồ** | Mạch chính xuyên suốt đúng logic (Use Case → Kiến trúc → Class → Sequence → State → OOP/Patterns → UI), nhưng có **6 lỗi thứ tự & trôi hình float LaTeX** (mã `07` nhảy sau `08–11`, `07` thiếu ở Mục 4.1, đảo nhánh `F1.1`/`Cụm 5`/Gói `4→1→2→3→5` trong ảnh, Bảng 28 UC đứng trước sơ đồ Use Case, thiếu `InboundOrder` trong `11`, và `0.76\textheight > \topfraction 0.70` ép 5 hình dọc trôi sang trang riêng). | **Trung bình – Cao** |
| **2. Biểu đồ đã gọn hay chưa?** | **CHƯA GỌN (10/11 hình quá tải phần tử & lãng phí 30%–82% khung A4).** Tỷ lệ khung cực đoan (`0.31:1` đến `4.62:1`), khoảng trắng chết `72.6%–94.1%`, nhồi 17–35 nút / 85–159 thành phần / 31–47 thông điệp. | **Cao** |
| **3. Nhìn có rối mắt hay không?** | **CÓ — RẤT RỐI VÀ MẮC 4 LỖI HIỂN THỊ CHÍ MẠNG:** (a) **`07` bị cắt cụt 95% Gói 5 (GoF Strategy + Registry OCP)** ở ranh giới `4096 px`; (b) **`03` và `07` vỡ toàn bộ khung package** thành 2–4 hộp lồng tên `py)` do thiếu `set separator none`; (c) **`01` thành lưới spaghetti 66 cạnh UML** + cắt khung + **26 oval Core/Flagged tô cùng 1 màu `#F1F1F1` trái ngược chú giải**; (d) **`06`, `08`, `09`, `10`, `11`** tràn viền hộp, nhãn đè mũi tên/cạnh lớp. | **Nghiêm trọng (Blocker)** |
| **4. Nằm trong hình A4 có nhìn được không?** | **KHÔNG ĐỌC ĐƯỢC KHI IN A4 trên 10/11 biểu đồ (cả 11/11 đều < 4 pt!).** Cỡ chữ thân thực tế trên A4 chỉ **`1.45–2.81 pt`** (hình tốt nhất `05` mới **`3.91 pt`**, chuẩn đọc A4 cần **`6.5–8 pt`**), chữ guard/phụ tụt xuống **`1.23–2.41 pt`**. Bản Overleaf ZIP đóng gói `.jpg` `2000 px` `4:2:0` làm chữ trên `01/07/08/09/11` chỉ còn **`4.9–5.9 px`** mờ nhòe kể cả khi zoom — trong khi 11 JPG (**2,27 MB**) lại **nặng gấp 1,85×** 11 PNG gốc (**1,23 MB**). | **Nghiêm trọng (Blocker)** |

---

## 1. Đánh giá Thứ tự Sắp xếp Biểu đồ

1. **Lệch đánh số `07` vs `08–11` và thiếu hình ở Mục 4.1:** Tệp `07_class_exceptions_patterns` nằm sau `08–11` ở Chương 4 (Mục 4.3), trong khi Cây ngoại lệ 3 cấp và Mixin được giảng ở Mục 4.1.3–4.1.4 mà không có hình. Thứ tự các mục trong `ch04.tex` (`Factory → Observer → Strategy → Mixin`), trong `.puml` (`1..5`) và trong ảnh kết xuất (`4 → 1 → 2 → 3 → 5[cắt]`) lệch nhau cả 3 nơi.
2. **Mục 2.2 đặt bảng dài trước hình tổng quan & đảo thứ tự bên trong `01`:** `ch02.tex` đặt Bảng 2.2 (28 UC dài ~2 trang) trước Hình 2.1 (`01_use_case_overview`). Bên trong ảnh `01`, Graphviz đẩy `F1.1` xuống đáy (`F1.2 → F1.3 → F1.4 → F1.5 → F1.6 → F1.1`) và xáo trộn thứ tự UC trong từng gói (`F1.2: 03→04→02`; `F1.4: 07→10→09→27→05→12→08→06→11`).
3. **Bất cân xứng Chương 3 (`03` vs `04–06`):** `03` chia 5 cụm (đẩy `Cụm 5` lên trên `Cụm 4`), nhưng chi tiết lại dồn Cụm 3 + Cụm 4 (18 lớp / 159 thành phần) vào chung 1 hình `06`.
4. **Sơ đồ State (`11`) đặt sau Sequence (`08–10`) và thiếu `InboundOrder`:** `08–10` đổi trạng thái liên tục nhưng bảng định nghĩa trạng thái nằm ở cuối Mục 3.4.4, bỏ sót hẳn `InboundOrder.status` và vẫn vẽ trạng thái dự phòng chưa dùng `PACKED` của `OutboundOrder`.
5. **Chứng minh lỗi trôi hình LaTeX (Float Piling):** `\includeDiagram` dùng `height=0.76\textheight` (`187.7 mm`) trong khi `\topfraction` mặc định của lớp `report` là **`0.70`** (và chưa có `placeins`/`\FloatBarrier`). Cộng caption, 5 hình dọc (`01`, `05`, `08`, `09`, `10`) đạt `0.82–0.84\textheight > 0.70\textheight`, chắc chắn bị LaTeX đẩy sang trang `[p]` riêng — làm 4 hình `08–11` bị dồn thành 3–4 trang toàn hình ở cuối Chương 3, tách lìa khỏi tiểu mục 3.4.1–3.4.4.
6. **Chương 5 trống hình & thiếu dẫn chiếu ngược:** `ch05.tex` (46 KB) không có sơ đồ và không dẫn chiếu `\ref{fig:...}` ngược về Hình 3.6–3.9.

---

## 2. Bảng Đo đạc Định lượng 11 Biểu đồ trên Khung A4 (`153.6 × 187.7 mm`)

| # | Biểu đồ | Phần tử / cạnh (`.puml`) | PNG gốc (px) | JPG trong ZIP (px) | W/H | Kích thước A4 (mm) | Dùng khung | Nền trắng | Chữ thân A4 | Chữ phụ A4 | Cao chữ hoa JPG | PNG → JPG | Đọc trên A4 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 01 | `01_use_case_overview` | 8 actor, 26 UC, 6 pkg, 66 cạnh | `1081×3441` | `628×2000` | `0.31` | `59.0×187.7` | 38.4% | 85.5% | **2.16 pt** | 1.86 pt | 5.9 px | 241 → 233 KB | **KHÔNG ĐỌC ĐƯỢC** |
| 02 | `02_system_architecture` | 1 actor, 17 comp, 2 folder, 21 cạnh | `2300×1736` | `2000×1509` | `1.32` | `153.6×115.9` | 61.8% | 89.2% | **2.65 pt** | 2.27 pt | 8.9 px | 88 → 254 KB | **KHÔNG ĐỌC ĐƯỢC** |
| 03 | `03_class_overview` | 27 class, 5 pkg, 26 cạnh, 84 TP | `2888×1674` | `2000×1159` | `1.73` | `153.6×89.0` | 47.4% | 88.0% | **2.11 pt** | 1.81 pt | 7.1 px | 100 → 222 KB | **KHÔNG + VỠ KHUNG** |
| 04 | `04_class_identity_rbac` | 17 class, 23 cạnh, 85 TP | `2172×1148` | `2000×1057` | `1.89` | `153.6×81.2` | 43.2% | 79.4% | **2.81 pt** | 2.41 pt | 9.4 px | 79 → 230 KB | **KHÔNG ĐỌC ĐƯỢC** |
| 05 | `05_class_master_topology` | 8 class, 8 cạnh, 102 attr | `1087×1904` | `1087×1904` | `0.57` | `107.2×187.7` | 69.8% | 76.3% | **3.91 pt** | 3.35 pt | 10.2 px | 65 → 230 KB | **QUÁ NHỎ (<4 pt)** |
| 06 | `06_class_batch_inventory_ops` | 18 class, 18 cạnh, 159 TP | `2408×1185` | `2000×984` | `2.03` | `153.6×75.6` | 40.3% | 72.6% | **2.53 pt** | 2.17 pt | 8.5 px | 97 → 275 KB | **KHÔNG ĐỌC ĐƯỢC** |
| 07 | `07_class_exceptions_patterns` | 35 class, 5 pkg, 26 cạnh, 75 TP | **`4096×1107`** | `2000×540` | `3.70` | **`153.6×41.5`** | **22.1%** | 80.2% | **1.49 pt** | 1.28 pt | **5.0 px** | 99 → 142 KB | **CẮT CỤT GÓI 5 OCP** |
| 08 | `08_seq_inbound_qc_putaway` | 6 lifeline, 47 msg, 12 frag (lồng 3) | `1497×3744` | `799×2000` | `0.40` | `75.1×187.7` | 48.9% | 93.4% | **1.85 pt** | 1.56 pt | **5.1 px** | 147 → 205 KB | **KHÔNG ĐỌC ĐƯỢC** |
| 09 | `09_seq_outbound_fefo_pick` | 6 lifeline, 40 msg, 16 frag (lồng 3) | `1712×3833` | `893×2000` | `0.45` | `83.8×187.7` | 54.6% | 94.1% | **1.80 pt** | 1.53 pt | **4.9 px** | 150 → 207 KB | **KHÔNG ĐỌC ĐƯỢC** |
| 10 | `10_seq_batch_recall_2step` | 6 lifeline, 31 msg, 4 frag (`alt→alt`) | `1393×2669` | `1043×2000` | `0.52` | `98.0×187.7` | 63.8% | 92.9% | **2.59 pt** | 2.19 pt | 7.1 px | 107 → 241 KB | **KHÔNG ĐỌC ĐƯỢC** |
| 11 | `11_state_batch_and_orders` | 3 máy (18 state), 37 chuyển | `3893×842` | `2000×432` | **`4.62`** | **`153.6×33.2`** | **17.7%** | 91.7% | **1.45 pt** | 1.23 pt | **4.9 px** | 82 → 89 KB | **KHÔNG ĐỌC (3.3 cm)** |

---

## 3. Chi tiết Lỗi Trực quan & Rối mắt Trọng điểm Cần Sửa

- **`07_class_exceptions_patterns` (Nặng nhất):** Chạm giới hạn cứng `4096 px` của PlantUML khiến **toàn bộ 8 lớp Gói 5 (`GoF Strategy + Registry OCP`) bị cắt cụt mất sạch** (chỉ còn 2 chữ `"Go"` ở biên phải); 5 gói xếp ngang đảo thứ tự `4→1→2→3→5`; tên gói chứa `.py` vỡ thành 3–4 khung lồng `py)`; nhãn `chọn runtime theo LOG_FORMAT` tràn khỏi 2 viền phải package.
- **`01_use_case_overview` (Rối nhất + sai chú giải):** 66 cạnh cắt chéo thành lưới spaghetti; `AuthUser` rơi xuống góc dưới-trái bắn dây ngược; hộp `note` cắt khung hệ thống; nhãn `<<extend>>`/`<<include>>` đè lên dây; và **cả 26 oval Core/Flagged đều tô cùng một màu `#F1F1F1`** (0 pixel màu `#F5F5F5`) trái ngược hoàn toàn chú giải *"nền trắng = Core, nền xám = Flagged"*.
- **`11_state_batch_and_orders` (Dải mỏng không đọc được):** 3 máy trạng thái xếp ngang `4.62:1` → chỉ cao `3.32 cm` trên A4; nhãn `scan_and_block_expired_batches()...` đè trực tiếp lên cung `PENDING_QC --> QUARANTINED`; lặp 4 cung → `RECALLED` và 5 cung → `CANCELLED` (vi phạm quy tắc *from any state*); thiếu `InboundOrder` và giữ trạng thái chết `PACKED`.
- **`03_class_overview`:** Vỡ cả 5 khung package tên `py)`; `Cụm 5` nhảy lên trên `Cụm 4`; góc `Warehouse` chồng đè 5 nhãn `1`/`0..1`; `User -- AuditLog` và `Product -- Batch` cắt ngang qua các cụm/lớp khác.
- **`02`, `04`, `05`, `06`:** `02` xếp 4 tầng lệch zigzag và mũi tên đứt cắt chéo tầng 2; `04` lặp `cascade delete-orphan` 7 lần và đè nhãn lên `LogoutContext o-- CurrentUser`; `05` sạch nhất (0 đường cắt) nhưng mang 102 cột ER không phương thức; `06` quá tải 18 lớp / 159 thành phần, đè nhãn `0..1` lên cạnh `InventoryAdjustment`.
- **`08`, `09`, `10` (Sequence):** Quá dài (31–47 thông điệp, 4–16 khung, lồng sâu 3 tầng), nhồi câu SQL cuộn **10–11 dòng** trên 1 mũi tên (`09` bước 6, `10` bước 21), có **8 chỗ tiêu đề khung `alt/opt/loop` tràn viền phải**, và 2 khung `alt` 1 nhánh không có `else` (`08:L87`, `09:L23`).
- **4 ảnh màn hình Chương 6 (`screen_02..05.jpg`):** Đọc rõ nét trên A4 (`150.4 × 94.0 mm`), nhưng `screen_02` dính toast *"Đăng nhập thành công"* + cắt `...` trên 3 thẻ KPI; `screen_02`/`screen_03` chụp trên dữ liệu seed cũ trước bản vá Time-Drift (`13,600 / 3,450` và `LOT-202609-001 EXPIRED` lệch với đối soát `14.450 / 2.600` ở Chương 3); `screen_01_login.png` thừa không dùng.

---

## 4. Lộ trình Khắc phục Đề xuất (P0 → P2)

1. **P0 (Sửa ngay để không mất điểm bảo vệ):**
   - Tách `07` thành **2–3 sơ đồ đúng chỗ** (thêm `set separator none`): (a) Cây ngoại lệ + Mixin đặt ở Mục 4.1; (b) **GoF Strategy + Registry OCP (`AllocationStrategy` & `ReportExportStrategy`)** đặt riêng thành 1 hình rõ nét ở Mục 4.3; (c) Observer `ConnectionManager` + Logging/Factory ở Mục 4.3.
   - Sửa `03` (thêm `set separator none`, ẩn thuộc tính giữ lớp hạt nhân + quan hệ liên cụm) và tách/xếp dọc `11` (thêm `InboundOrder`, gom cung `from any state`, bỏ `PACKED`).
   - Sửa `01` (sửa màu Core `#FFFFFF` vs Flagged `#E2E8F0` + viền nét đứt, khử spaghetti, cố định thứ tự `F1.1 → F1.6`).
   - Đổi ưu tiên `main.tex` sang **PDF vector / PNG gốc** thay vì JPG `2000 px` (11 PNG nhẹ hơn 11 JPG gần 2 lần mà nét tuyệt đối!).
2. **P1 (Đưa chữ trên A4 lên ≥ 6.5–8 pt & chống trôi hình):**
   - Sửa `main.tex`: tăng `\topfraction` lên `0.85`, `\textfraction` xuống `0.10`, nạp `\usepackage[section]{placeins}` và đặt `\FloatBarrier` sau các cụm hình Chương 3.
   - Tách `06` thành 2 hình (Cụm 3 Lô/Sổ cái & Cụm 4 Chứng từ nghiệp vụ), rút gọn cột FK lặp trên `04/05/06`, tách `08`/`09` thành các pha gọn (≤ 12–15 thông điệp, `hide footbox`, bỏ SQL 10 dòng), sắp thẳng 4 tầng trên `02`, đảo `01` lên trước Bảng 2.2.
   - Chuẩn kích thước để chữ đọc được 100% trên A4: dùng **`/diagram-design` HTML/SVG → PDF vector** (`viewBox 960` với thang `presentation` `16/12/12 px` → đạt `7.3 / 5.4 pt`, hoặc `viewBox 760` với `14/11/10 px` → `8.0 / 6.3 / 5.7 pt`, hoặc xoay ngang `pdflscape`), **hoặc** PlantUML tách nhỏ giữ bề rộng logic ≤ `900 px` với `defaultFontSize 16`–`18` và `-DPLANTUML_LIMIT_SIZE=8192` xuất SVG → PDF vector.
3. **P2 (Đánh bóng):**
   - Chụp lại `screen_02` & `screen_03` trên DB seed động sạch (ẩn toast, khớp `14.450 / 2.600`), xóa `screen_01_login.png` thừa, bổ sung `\ref{fig:...}` ngược từ Chương 5 về Chương 3.



---

## 5. Kết quả Hậu kiểm sau Nâng cấp Toàn diện — Hướng A (21/12/2026)

Toàn bộ các khiếm khuyết **P0, P1 và P2** nêu ở Mục 1–4 đã được xử lý triệt để bằng cách vẽ lại thành **16 sơ đồ biên tập vector PDF** theo chuẩn `/diagram-design` (profile `smartwms-fami`: Navy `#145388`, Teal `#0f766e`, Ink `#162436`, Paper `#f7f8fa`, phông tiếng Việt `Be Vietnam Pro` + `Geist Mono`), hiệu chỉnh cơ chế float LaTeX và làm mới ảnh chụp trên dữ liệu mẫu đồng hồ động.

| Hạng mục kiểm định | Trước khi sửa (11 PlantUML JPG) | Sau khi sửa — Hướng A (16 Vector PDF) | Trạng thái |
|---|---|---|---|
| **Số lượng & phân rã sơ đồ** | 11 hình (quá tải `06`, `07`, `08`, `09`, `11`; thiếu `InboundOrder`) | **16 hình tách pha/cụm gọn gàng** (`01`–`16`), đánh số tăng dần liên tục từ Ch2 → Ch3 → Ch4 | **ĐẠT** |
| **Gói 5 GoF Strategy + Registry (OCP)** | Cắt cụt 95% ở ranh giới `4096 px` (`07`) | **Tách thành hình riêng `15_pattern_strategy_ocp.pdf`** đặt ngay Mục 4.3, hiển thị 100% sắc nét | **ĐẠT** |
| **Lỗi vỡ khung `py)` & spaghetti `01`** | Vỡ khung ở `03`/`07`; 66 cạnh cắt chéo & sai màu Core/Flagged ở `01` | **0 lỗi vỡ khung**, `01` sắp chuẩn `F1.1 → F1.6`, tách bạch Core (nền trắng viền liền) vs Flagged (nền xám nét đứt) | **ĐẠT** |
| **Kiểm định tự động hình học & khung** | Nhiều nhãn đè dây/viền, `11` mỏng `3.3 cm` (`4.62:1`) | **`self_check.py`: 16/16 OK** · **`verify_geometry.py`: 0 finding(s)** · Tỷ lệ W/H chuẩn `1.24–1.60` | **ĐẠT** |
| **Khả năng đọc trên khổ A4** | `1.45–2.81 pt` (JPG `2000 px` mờ nhòe) | **`6.1–7.2 pt` vector PDF sắc nét tuyệt đối** ở mọi mức zoom & in ấn A4 (tổng 16 PDF chỉ `2,3 MB`) | **ĐẠT** |
| **Thứ tự & Chống trôi hình LaTeX** | `07` nhảy sau `08–11`, Bảng 28 UC trước `01`, 5 hình trôi sang `[p]` | `01` đứng trước Bảng 2.2; `14` đặt tại Mục 4.1; `main.tex` nạp `placeins` + `\topfraction=0.85` + `\FloatBarrier`; Chương 5 dẫn chiếu ngược về Chương 3 | **ĐẠT** |
| **Ảnh chụp UI Chương 6 (P2)** | `screen_02` dính toast & lệch số `13,600/3,450`; `screen_03` báo `EXPIRED`; thừa `screen_01_login.png` | Reset DB bằng đồng hồ động; chụp lại `screen_02` (`18,500 / 14,450 / 1,450 / 2,600`, không toast) & `screen_03` (`LOT-202609-001 RELEASED`, không toast); xóa `screen_01_login.png` & bản `.png` trùng | **ĐẠT** |
