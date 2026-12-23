# THIẾT KẾ CƠ SỞ DỮ LIỆU (DATABASE DESIGN)

**Dự án:** Hệ thống Quản lý Kho Thông minh & Truy xuất Nguồn gốc Lô hàng tích hợp 3D Digital Twin  
**Phiên bản tài liệu:** 2.0 (Cập nhật đến Alembic Revision `20261209_06` — 65 bảng `public` + 11 bảng `analytics`)  
**Hệ quản trị CSDL:** PostgreSQL 15+  
**Ngôn ngữ:** Tiếng Việt kết hợp thuật ngữ kỹ thuật tiếng Anh tiêu chuẩn  

---

## 1. Quyết định Kiến trúc Cơ sở dữ liệu & Lý do Lựa chọn (Database Design Rationale)

Trước khi triển khai mã nguồn SQLAlchemy ORM và Alembic migrations ở các pha sau, toàn bộ các quyết định thiết kế cơ sở dữ liệu dưới đây được chốt thống nhất nhằm bảo đảm tính toàn vẹn giao dịch (**ACID**), khả năng truy xuất nguồn gốc bất biến (**Append-Only Ledger**), hiệu năng truy vấn cao (**Zero-N+1**), và hỗ trợ đồng bộ trực tiếp không gian **3D Digital Twin**.

### 1.1 Lựa chọn PostgreSQL 15+, Kiểu khóa `UUID`, Thời gian `TIMESTAMPTZ` và Số thập phân `NUMERIC`

1. **Hệ quản trị CSDL PostgreSQL 15+:**
   - Cung cấp hệ thống ràng buộc toàn vẹn quan hệ mạnh mẽ (`Primary Key`, `Foreign Key` với chính sách `ON DELETE` kiểm soát chặt, `UNIQUE`, `CHECK` liên cột như `qty_reserved + qty_quarantined <= qty_on_hand`).
   - Hỗ trợ **Row-Level Pessimistic Locking** (`SELECT ... FOR UPDATE`) có kiểm soát thứ tự khóa, giúp triệt tiêu hiện tượng bán âm (*Overselling*) và *Race Condition* khi nhiều nhân viên xuất/điều chuyển cùng lúc (`BR-02`).
   - Hỗ trợ kiểu **`JSONB`** kèm chỉ mục **GIN** (*Generalized Inverted Index*) cho các dữ liệu bán cấu trúc cần truy vấn linh hoạt như `checklist_json` (QC), `old_values`/`new_values` (`audit_logs`), `metadata` (`batch_events`), `input_params`/`summary_metrics` (`optimization_runs`), và `value` (`system_settings`).
   - Hỗ trợ **PL/pgSQL Triggers** (`BEFORE UPDATE OR DELETE`) để khóa bất biến tuyệt đối các bảng sổ cái lịch sử ở tầng Database, vượt qua cả quyền ứng dụng (`BR-03`, `BR-04`).
   - Hỗ trợ **Partial Indexes** (chỉ mục từng phần) và **Recursive CTEs** (*Common Table Expressions*) phục vụ truy vết cây danh mục và đồ thị thu hồi lô (`BR-11`).

2. **Khóa chính `UUID` (v4/v7) kết hợp `BIGINT GENERATED ALWAYS AS IDENTITY` cho chuỗi sự kiện:**
   - Toàn bộ 35/36 bảng nghiệp vụ (trừ `system_settings` dùng khóa tự nhiên `key VARCHAR(100)`) sử dụng **`UUID` Primary Key** (ưu tiên **UUID v7** sinh theo thời gian tại tầng ứng dụng hoặc `gen_random_uuid()` mặc định ở DB).
   - *Lý do:* (a) Chống lộ quy mô dữ liệu và ngăn tấn công dò ID tuần tự (*IDOR Enumeration*) trên REST API; (b) Cho phép khởi tạo ID trước khi flush DB trong các luồng nghiệp vụ phức tạp (nhận hàng sinh Batch + QR + Event trong cùng một Unit of Work); (c) UUID v7 giữ được tính đơn điệu tăng dần theo thời gian, tránh phân mảnh B-Tree Index (*Index Fragmentation*) như UUID v4 thuần túy.
   - *Bổ sung `sequence_no` cho sổ cái bất biến:* Riêng hai bảng `batch_events` và `audit_logs` bổ sung thêm cột **`sequence_no BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE`** nhằm bảo đảm thứ tự nhân quả tuyệt đối giữa các sự kiện xảy ra trong cùng một mili-giây, đồng thời hỗ trợ phân trang dạng keyset/cursor tốc độ `O(1)`.

3. **Chuẩn hóa Múi giờ `TIMESTAMPTZ` (UTC) (`BR-23`):**
   - Mọi cột thời điểm (`created_at`, `updated_at`, `received_at`, `occurred_at`, `expires_at`, `inspected_at`, v.v.) bắt buộc sử dụng kiểu **`TIMESTAMPTZ`** (*Timestamp with Time Zone*) và lưu trữ thống nhất theo **UTC** tại PostgreSQL (`DEFAULT now()`).
   - Các cột chỉ mang ý nghĩa ngày lịch nghiệp vụ (`manufactured_date`, `expiry_date`, `expected_date`, `due_date`) dùng kiểu **`DATE`** để tránh sai lệch ngày khi chuyển đổi múi giờ.
   - Tầng Frontend và Export Service (`MOD-15`) chịu trách nhiệm chuyển đổi từ UTC sang múi giờ hiển thị **`Asia/Ho_Chi_Minh`** (`UTC+7`, định dạng `dd/MM/yyyy` hoặc `dd/MM/yyyy HH:mm`).

4. **Kiểu số thập phân chính xác `NUMERIC(p, s)` (Zero Floating-Point Drift):**
   - Tuyệt đối **không dùng `FLOAT` / `REAL` / `DOUBLE PRECISION`** cho số lượng tồn kho, trọng lượng, thể tích và đơn giá tiền tệ do sai số dấu phẩy động IEEE-754 (ví dụ `0.1 + 0.2 != 0.3` gây lỗi đối soát sổ cái `BR-22`).
   - Quy chuẩn độ chính xác cố định:
     - Số lượng hàng hóa (`qty_on_hand`, `qty_reserved`, `qty_quarantined`, `quantity`, `initial_qty`, v.v.): **`NUMERIC(14, 3)`** (hỗ trợ cả đơn vị đếm nguyên và hàng cân đo lẻ tới `0.001`).
     - Đơn giá, thành tiền VND (`unit_cost`, `unit_price`, `total_amount`): **`NUMERIC(15, 2)`**.
     - Trọng lượng (`unit_weight_kg`, `max_weight_kg`, `max_load_kg`): **`NUMERIC(10, 3)`** / **`NUMERIC(10, 2)`** / **`NUMERIC(12, 2)`**.
     - Thể tích (`unit_volume_m3`, `max_volume_m3`): **`NUMERIC(10, 5)`** / **`NUMERIC(10, 4)`**.
     - Tọa độ & kích thước 3D (`pos_x`, `pos_y`, `pos_z`, `width_m`, `height_m`, `depth_m`): **`NUMERIC(8, 2)`** / **`NUMERIC(6, 2)`**.

---

### 1.2 Chuẩn hóa 3NF & Chiến lược Phi chuẩn hóa Có kiểm soát (3NF + Controlled Denormalization)

Toàn bộ **36 bảng lõi ban đầu** (và các bảng mở rộng đến **65 bảng `public` + 11 bảng `analytics`** tại revision `20261209_06`) trong hệ thống được thiết kế đạt chuẩn **Chuẩn 3 (3NF – Third Normal Form)**: mọi thuộc tính không khóa đều phụ thuộc hoàn toàn vào khóa chính và không có phụ thuộc bắc cầu giữa các thuộc tính nghiệp vụ (ví dụ: thông tin sản phẩm tách khỏi `batches`, thông tin nhà cung cấp tách khỏi `inbound_orders`, bảng chi tiết tách khỏi bảng chứng từ cha, bảng `n–n` tách thành thực thể liên kết có thuộc tính lịch sử).

Tuy nhiên, để đáp ứng yêu cầu hiệu năng thời gian thực của hệ thống kho và 3D Digital Twin (`NFR-PERF-01..05`), thiết kế chủ động áp dụng **3 điểm Phi chuẩn hóa Có kiểm soát (*Controlled Denormalization*)** đã được phê duyệt trong `SPEC.md` Mục 3.3:

| Bảng & Cột phi chuẩn hóa | Đường dẫn suy diễn 3NF gốc | Lý do Kỹ thuật Bắt buộc phải Phi chuẩn hóa | Cơ chế Bảo toàn Tính nhất quán (Consistency Invariant) |
| :--- | :--- | :--- | :--- |
| **1. `warehouse_bins.warehouse_id`** | `warehouse_bins.level_id → warehouse_levels.rack_id → warehouse_racks.zone_id → warehouse_zones.warehouse_id` | Dựng cảnh 3D Digital Twin (`GET /digital-twin/warehouses/{id}/scene`) và kiểm tra phạm vi kho trên `inventory_stocks` xảy ra với tần suất rất cao. Nếu thiếu `warehouse_id` trực tiếp trên Bin, mọi truy vấn lọc Bin theo kho đều phải JOIN qua 4 bảng (`bins → levels → racks → zones`). | 1) Khi tạo/di chuyển Bin tại Service layer (`MOD-05`), `warehouse_id` luôn được gán trực tiếp từ `level.rack.zone.warehouse_id`.<br>2) PostgreSQL Trigger `BEFORE INSERT OR UPDATE ON warehouse_bins` kiểm tra `NEW.warehouse_id = (SELECT z.warehouse_id FROM warehouse_levels l JOIN warehouse_racks r ON r.id = l.rack_id JOIN warehouse_zones z ON z.id = r.zone_id WHERE l.id = NEW.level_id)`, từ chối ngay nếu sai lệch. |
| **2. `inventory_stocks.warehouse_id` & `inventory_stocks.product_id`** | • `bin_id → warehouse_bins.warehouse_id`<br>• `batch_id → batches.product_id` | Bảng `inventory_stocks` là bảng "nóng" nhất hệ thống (chịu khóa bi quan FEFO/FIFO, kiểm tra tồn kho theo `(warehouse_id, product_id)` và cảnh báo tồn kho thấp). Việc lưu trực tiếp `warehouse_id` và `product_id` cho phép tạo **Composite B-Tree Index `(warehouse_id, product_id)`** đạt tốc độ `O(log N)` không cần JOIN sang `bins` và `batches` chỉ để lọc theo kho/sản phẩm, đồng thời phục vụ khóa ngoại hợp thành. | 1) Repository/Service chỉ ghi `inventory_stocks` thông qua Domain Entity `InventoryStock`, luôn trích xuất `warehouse_id` từ `bin` và `product_id` từ `batch`.<br>2) Ràng buộc kiểm tra nhất quán bằng Trigger `BEFORE INSERT OR UPDATE ON inventory_stocks` đối chiếu `NEW.warehouse_id = bin.warehouse_id` và `NEW.product_id = batch.product_id`. |
| **3. `inventory_adjustments.warehouse_id` & `inventory_adjustments.product_id`** | • `bin_id → warehouse_bins.warehouse_id`<br>• `batch_id → batches.product_id` | Phiếu kiểm kê/điều chỉnh tồn kho là chứng từ kế toán – kiểm toán cần lọc nhanh theo kho/sản phẩm và lưu **ảnh chụp bất biến (*Immutable Audit Snapshot*)** tại thời điểm lập/duyệt phiếu để đối soát báo cáo `BR-22` mà không phụ thuộc truy vấn đa tầng. | Tự động điền từ `bin.warehouse_id` và `batch.product_id` khi khởi tạo phiếu `DRAFT`/`PENDING`; khóa không cho sửa `bin_id`, `batch_id`, `warehouse_id`, `product_id` sau khi phiếu đã gửi duyệt (`PENDING`/`APPROVED`/`REJECTED`). |

---

### 1.3 Tách bạch Sổ cái Sự kiện (`batch_events`) vs Trạng thái Hiện hành (`inventory_stocks` & `batches`)

Thay vì dùng một cột `stock_qty` có thể sửa tùy tiện (mất dấu vết nguồn gốc) hoặc chỉ lưu luồng sự kiện thuần túy (*Event Sourcing* không có bảng snapshot, gây chậm khi cộng dồn hàng chục nghìn dòng mỗi lần xuất kho), hệ thống kết hợp **Mô hình Hai tầng Bổ trợ (Ledger + Snapshot)**:

1. **`inventory_stocks` (Current Snapshot Table):**
   - Lưu đúng 1 dòng cho mỗi cặp `(bin_id, batch_id)` với 3 cột thực tế (`qty_on_hand`, `qty_reserved`, `qty_quarantined`) và thuộc tính suy dẫn (`qty_available = qty_on_hand - qty_reserved - qty_quarantined`).
   - Cho phép `SELECT ... FOR UPDATE` khóa đúng 1 dòng cụ thể trong giao dịch đồng thời và truy vấn tức thì cho 3D Digital Twin / FEFO.
2. **`batches` (Lot Master & Lifecycle Snapshot):**
   - Lưu thông tin bất biến của lô (`batch_code`, `product_id`, `supplier_id`, `qr_token`, `expiry_date`, `initial_qty`) và trạng thái tổng hợp hiện tại (`qc_status`, `status`).
3. **`batch_events` (Immutable Append-Only Event Ledger):**
   - Ghi nhận mọi biến động làm thay đổi số lượng hoặc trạng thái của lô theo thời gian thực (`18 event_type` chuẩn).
   - Mọi thay đổi trên `inventory_stocks` hoặc `batches.status` trong tầng Application Service **bắt buộc** phải đi kèm lệnh `INSERT` tương ứng vào `batch_events` trong **cùng một ACID Transaction**, bảo đảm 100% khả năng truy xuất phả hệ hai chiều (`MOD-04`) và đối soát số liệu (`BR-22`).

---

### 1.4 Cơ chế Cưỡng chế Bất biến bằng PostgreSQL Trigger (`BR-03`, `BR-04`)

Hai bảng lịch sử trọng yếu là **`batch_events`** (`BR-03`) và **`audit_logs`** (`BR-04`) không chỉ bị chặn sửa/xóa ở tầng Service/Repository (không cung cấp hàm `update()`/`delete()`), mà còn bị khóa cứng ở tầng PostgreSQL bằng hàm Trigger dùng chung:

```sql
-- Hàm Trigger chặn tuyệt đối UPDATE và DELETE trên các bảng Append-Only
CREATE OR REPLACE FUNCTION fn_prevent_immutable_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION
        'Append-only violation: % on table "%" is strictly forbidden (BR-03/BR-04).',
        TG_OP, TG_TABLE_NAME
        USING ERRCODE = '42501'; -- insufficient_privilege
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_batch_events_immutable
BEFORE UPDATE OR DELETE ON batch_events
FOR EACH ROW EXECUTE FUNCTION fn_prevent_immutable_mutation();

CREATE TRIGGER trg_audit_logs_immutable
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION fn_prevent_immutable_mutation();
```

**18 giá trị `event_type` hợp lệ của `batch_events` (`SPEC.md` Mục 3.3):**
`RECEIVED`, `QC_PASSED`, `QC_FAILED`, `QC_CONDITIONAL`, `QC_OVERRIDDEN`, `PUTAWAY`, `RESERVED`, `RELEASED`, `PICKED`, `SHORT_PICKED`, `DISPATCHED`, `TRANSFER_OUT`, `TRANSFER_IN`, `ADJUSTED`, `RECALL_HOLD`, `RECALLED`, `QUARANTINED`, `RETURNED`.

---

### 1.5 Chiến lược Đồng thời & Khóa Bi quan Chống Deadlock (`BR-01`, `BR-02`, `RSK-01`, `RSK-09`)

1. **Bất biến không âm và không giữ chỗ vượt mức (`BR-01`):**
   - Bảng `inventory_stocks` cưỡng chế trực tiếp tại PostgreSQL:
     - `CHECK (qty_on_hand >= 0)`
     - `CHECK (qty_reserved >= 0)`
     - `CHECK (qty_quarantined >= 0)`
     - `CHECK (qty_reserved + qty_quarantined <= qty_on_hand)`
2. **Thứ tự Khóa Chuẩn xác (*Canonical Lock Ordering* – `BR-02`):**
   - Mọi tác vụ biến động nhiều dòng `inventory_stocks` (ví dụ: *Split Putaway*, *Outbound FEFO Allocation* qua nhiều Bin, *Stock Transfer* khóa đồng thời Bin nguồn và Bin đích, *Batch Recall* phong tỏa nhiều Bin) **bắt buộc** thu thập toàn bộ tập hợp `(bin_id, batch_id)` cần tác động, sắp xếp tăng dần theo thứ tự từ điển **`(bin_id ASC, batch_id ASC)`** trước khi thực thi:
     ```sql
     SELECT id, bin_id, batch_id, qty_on_hand, qty_reserved, qty_quarantined
     FROM inventory_stocks
     WHERE (bin_id, batch_id) IN ((:bin_1, :batch_1), (:bin_2, :batch_2), ...)
     ORDER BY bin_id ASC, batch_id ASC
     FOR UPDATE;
     ```
   - Khi hai giao dịch chạy song song trên các cặp Bin chéo nhau (ví dụ Điều chuyển `A → B` và Điều chuyển `B → A`), cả hai đều xin khóa theo cùng thứ tự `min(A, B)` trước rồi mới tới `max(A, B)`, loại bỏ hoàn toàn chu trình chờ vòng (*Circular Wait*) gây Deadlock (`RSK-09`).
3. **Kiểm tra Tải trọng 3 Cấp khi Putaway / Transfer (`BR-05`):**
   - Khi xếp hàng vào `target_bin`, Service khóa bản ghi `warehouse_bins` của `target_bin` (`FOR UPDATE`), tính tổng trọng lượng/thể tích hiện có trên `inventory_stocks JOIN batches JOIN products` của Bin đó, Level chứa nó và Rack chứa nó để bảo đảm không vượt `bin.max_weight_kg`, `bin.max_volume_m3`, `level.max_load_kg`, `rack.max_load_kg`.

---

### 1.6 Chiến lược Đánh chỉ mục (Indexing Strategy) & Kế hoạch Truy vấn

Hệ thống áp dụng 4 nhóm chỉ mục chuyên biệt nhằm tối ưu cho các truy vấn nóng (FEFO, 3D Scene, Recall, Audit, Search):

| Nhóm Chỉ mục | Bảng & Định nghĩa Index | Mục đích & Truy vấn hưởng lợi |
| :--- | :--- | :--- |
| **1. Composite B-Tree cho FEFO/FIFO & Sổ cái** | • `idx_batches_fefo_lookup ON batches (product_id, status, expiry_date ASC NULLS LAST, received_at ASC)`<br>• `idx_inv_stocks_wh_prod ON inventory_stocks (warehouse_id, product_id, bin_id)`<br>• `idx_batch_events_batch_seq ON batch_events (batch_id, sequence_no ASC)`<br>• `idx_batch_events_ref ON batch_events (reference_type, reference_id)` | • Thuật toán `FEFO_ROUTING` (`MOD-08`/`MOD-14`) tìm nhanh lô `RELEASED` có hạn sớm nhất theo `product_id` qua *Index Scan*.<br>• Truy xuất đồ thị phả hệ lô (`MOD-04`) theo thứ tự thời gian bất biến chỉ mất `< 5 ms`. |
| **2. Partial Indexes (Chỉ mục từng phần siêu gọn)** | • `idx_batches_released_partial ON batches (product_id, expiry_date ASC NULLS LAST) WHERE status = 'RELEASED'`<br>• `idx_inv_stocks_available_partial ON inventory_stocks (warehouse_id, product_id) WHERE (qty_on_hand - qty_reserved - qty_quarantined) > 0`<br>• `idx_alerts_active_dedup ON alerts (alert_type, warehouse_id, bin_id, product_id, batch_id) WHERE status IN ('OPEN', 'ACKNOWLEDGED')`<br>• `idx_refresh_tokens_active ON refresh_tokens (user_id, expires_at) WHERE revoked_at IS NULL`<br>• `idx_products_active_sku ON products (sku) WHERE is_active = TRUE` | • Loại bỏ các lô `DEPLETED`/`EXPIRED`/`RECALLED` khỏi chỉ mục FEFO, giữ kích thước index cực nhỏ dù dữ liệu lịch sử tăng qua nhiều năm.<br>• Tăng tốc cơ chế chống trùng lặp cảnh báo `BR-18` lên `O(log N)`. |
| **3. GIN Indexes cho Cột `JSONB`** | • `idx_qc_checklist_gin ON quality_inspections USING GIN (checklist_json)`<br>• `idx_batch_events_meta_gin ON batch_events USING GIN (metadata)`<br>• `idx_audit_old_gin ON audit_logs USING GIN (old_values)`<br>• `idx_audit_new_gin ON audit_logs USING GIN (new_values)`<br>• `idx_opt_runs_params_gin ON optimization_runs USING GIN (input_params)`<br>• `idx_opt_recs_payload_gin ON optimization_recommendations USING GIN (payload)` | • Hỗ trợ lọc nhanh các thuộc tính động trong nhật ký kiểm toán (`audit_logs`), lý do sai lệch (`batch_events.metadata`), và tiêu chí QC (`checklist_json`). |
| **4. Chỉ mục Khóa ngoại & Lọc Danh sách** | • Đánh chỉ mục B-Tree tường minh trên mọi cột FK (vì PostgreSQL **không tự động** tạo index cho FK ở bảng con), các cột `status`, `created_at DESC`, `due_date`, `actor_id`. | • Bảo đảm các phép `JOIN`, kiểm tra bảo vệ xóa `BR-24`, và màn hình lọc chứng từ phân trang luôn đạt độ trễ `< 50 ms`. |

**Phân tích Kế hoạch Truy vấn Kỳ vọng (*Expected Query Plans*):**
- *Truy vấn Phân bổ FEFO (`MOD-08`):* Kết hợp `idx_batches_released_partial` và `idx_inv_stocks_available_partial` cho phép PostgreSQL dùng **Nested Loop / Index Scan** đọc trực tiếp các lô hợp lệ theo thứ tự `expiry_date ASC NULLS LAST`, tránh hoàn toàn *Sequential Scan* trên toàn bảng `batches`.
- *Truy vấn Snapshot 3D Digital Twin (`MOD-13`):* Lọc `warehouse_bins` theo `warehouse_id` (index trực tiếp nhờ Controlled Denormalization) và `LEFT JOIN inventory_stocks` theo `bin_id` bằng **Hash Join** một lần duy nhất thay vì N+1 query cho từng Bin.

---

### 1.7 Chiến lược Alembic Migration & Quy chuẩn Zero-N+1 (`NFR-PERF-05`)

1. **Alembic Migration Strategy:**
   - Sử dụng **Alembic** quản lý phiên bản schema theo lịch sử tuyến tính (`alembic upgrade head`), gắn quy ước đặt tên constraint chuẩn (`pk_<table>`, `fk_<table>_<col>_<ref>`, `uq_<table>_<cols>`, `ck_<table>_<name>`, `ix_<table>_<cols>`) trong SQLAlchemy `MetaData.naming_convention`.
   - Các PL/pgSQL Triggers (`fn_prevent_immutable_mutation`, `fn_sync_bin_warehouse_consistency`) và Partial/GIN Indexes đặc thù được viết tường minh trong các tệp migration phiên bản hóa để môi trường sạch (*Clean-Room Docker*) tự động khởi tạo đồng nhất 100%.
2. **Quy chuẩn Zero-N+1 trong SQLAlchemy 2.0:**
   - Mọi truy vấn đọc cây phân cấp hoặc Master–Detail (như `InboundOrder → items → product`, `Warehouse → zones → racks → levels → bins`, `OutboundOrder → items & pick_tasks`) **bắt buộc** khai báo tường minh chiến lược nạp trước:
     - `selectinload(...)` cho quan hệ `1–N` (tránh nhân bản dòng khi có nhiều con).
     - `joinedload(...)` cho quan hệ `N–1` / `1–1`.
   - Cấu hình `lazy="raise"` (hoặc kiểm soát trong môi trường test) trên các relationship quan trọng để phát hiện sớm mọi lỗi N+1 query phát sinh trong quá trình phát triển.

---

## 2. Từ điển Lược đồ Chi tiết (Schema Dictionary)

Hệ thống khởi tạo với **36 bảng lõi (Nhóm A – Nhóm E)** tại revision `20261202_01` và mở rộng tuyến tính qua các migration `20261205_02`..`20261209_06` lên **65 bảng `public` + 11 bảng `analytics`**. Dưới đây là đặc tả đầy đủ Nhóm A (10 bảng — đã cập nhật đầy đủ theo `20261209_06`), các bảng lõi Nhóm B–E, và bảng tổng hợp mở rộng tại Mục 3.

---

### Nhóm A: Định danh, Phiên đăng nhập, Khôi phục Mật khẩu, RBAC & Phạm vi Kho (*Identity, Sessions, Recovery & Scope* — 10 bảng)

#### 1. `users`
- **Mục đích nghiệp vụ:** Lưu trữ thông tin tài khoản người dùng, thông tin xác thực mật khẩu băm (Argon2id), trạng thái ép đổi mật khẩu (`must_change_password`), thời điểm đổi mật khẩu gần nhất (`password_changed_at`), và bộ đếm `token_version` phục vụ thu hồi JWT tức thì (`MOD-17`, `BR-20`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc (`PK`/`FK`/`UNIQUE`/`CHECK`) | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh duy nhất người dùng |
| `username` | `VARCHAR(64)` | `NOT NULL` | — | `UNIQUE`, `CHECK (char_length(trim(username)) >= 3)` | Tên đăng nhập |
| `email` | `VARCHAR(255)` | `NOT NULL` | — | `UNIQUE` | Email công việc |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | — | — | Chuỗi mật khẩu đã băm Argon2id |
| `full_name` | `VARCHAR(150)` | `NOT NULL` | — | — | Họ tên hiển thị đầy đủ |
| `phone` | `VARCHAR(30)` | `NULL` | `NULL` | — | Số điện thoại liên hệ |
| `token_version` | `INT` | `NOT NULL` | `1` | `CHECK (token_version >= 1)` | Phiên bản token để vô hiệu hóa JWT cũ tức thì |
| `is_active` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Trạng thái hoạt động tài khoản |
| `must_change_password` | `BOOLEAN` | `NOT NULL` | `FALSE` | — | Cờ ép người dùng đổi mật khẩu trước khi truy cập nghiệp vụ *(thêm ở `20261209_06`)* |
| `password_changed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm đổi/đặt lại mật khẩu gần nhất *(thêm ở `20261209_06`)* |
| `last_login_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Lần đăng nhập gần nhất (UTC) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật gần nhất |

- **Chỉ mục:** `uq_users_username`, `uq_users_email`, `ix_users_active` (`WHERE is_active = TRUE`).

#### 2. `roles`
- **Mục đích nghiệp vụ:** Danh mục 7 vai trò RBAC chuẩn của hệ thống (`SUPER_ADMIN`, `WAREHOUSE_MANAGER`, `INVENTORY_CONTROLLER`, `RECEIVING_STAFF`, `PICKING_DISPATCH_STAFF`, `QC_INSPECTOR`, `VIEWER_AUDITOR`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh vai trò |
| `code` | `VARCHAR(50)` | `NOT NULL` | — | `UNIQUE` | Mã vai trò chuẩn (VD: `WAREHOUSE_MANAGER`) |
| `name` | `VARCHAR(100)` | `NOT NULL` | — | — | Tên vai trò tiếng Việt/Anh |
| `description` | `TEXT` | `NULL` | `NULL` | — | Mô tả phạm vi trách nhiệm |
| `is_system` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Cờ bảo vệ vai trò hệ thống không cho xóa |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm khởi tạo |

#### 3. `permissions`
- **Mục đích nghiệp vụ:** Danh mục 86 quyền chi tiết dạng `<domain>:<action>` ánh xạ tới 18 phân hệ `MOD-01`..`MOD-18` (`docs/USER_ROLES.md`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh quyền |
| `code` | `VARCHAR(80)` | `NOT NULL` | — | `UNIQUE` | Mã quyền chuẩn (VD: `outbound:approve`, `qc:override`) |
| `module_id` | `VARCHAR(16)` | `NOT NULL` | — | `CHECK (module_id ~ '^MOD-(0[1-9]|1[0-8])$')` | Mã phân hệ (`MOD-01`..`MOD-18`) |
| `action` | `VARCHAR(32)` | `NOT NULL` | — | — | Hành động (`read`, `create`, `update`, `delete`, `approve`, `execute`, `export`) |
| `description` | `TEXT` | `NULL` | `NULL` | — | Mô tả chi tiết quyền |

- **Chỉ mục:** `ix_permissions_module_id (module_id)`.

#### 4. `role_permissions`
- **Mục đích nghiệp vụ:** Bảng liên kết `N–N` giữa `roles` và `permissions`, lưu dấu vết thời điểm cấp quyền (`granted_at`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `role_id` | `UUID` | `NOT NULL` | — | `PK (role_id, permission_id)`, `FK -> roles.id ON DELETE CASCADE` | Khóa ngoại vai trò |
| `permission_id` | `UUID` | `NOT NULL` | — | `PK (role_id, permission_id)`, `FK -> permissions.id ON DELETE CASCADE` | Khóa ngoại quyền |
| `granted_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cấp quyền cho vai trò |

#### 5. `user_roles`
- **Mục đích nghiệp vụ:** Bảng liên kết `N–N` giữa `users` và `roles`, lưu thông tin lịch sử người gán quyền (`assigned_by`, `assigned_at`) phục vụ truy vết bảo mật.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `user_id` | `UUID` | `NOT NULL` | — | `PK (user_id, role_id)`, `FK -> users.id ON DELETE CASCADE` | Người dùng được gán vai trò |
| `role_id` | `UUID` | `NOT NULL` | — | `PK (user_id, role_id)`, `FK -> roles.id ON DELETE RESTRICT` | Vai trò được gán |
| `assigned_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE SET NULL` | Quản trị viên thực hiện gán (`NULL` nếu seed hệ thống) |
| `assigned_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm gán vai trò |

#### 6. `refresh_tokens`
- **Mục đích nghiệp vụ:** Lưu trữ Refresh Token dạng băm (SHA-256) hỗ trợ xoay vòng token (*Token Rotation*), phát hiện tái sử dụng theo `family_id`, liên kết với `user_sessions`, và cờ `remember_me`.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh token |
| `user_id` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE CASCADE` | Chủ sở hữu token |
| `session_id` | `UUID` | `NULL` | `NULL` | `FK -> user_sessions.id ON DELETE CASCADE` | Phiên đăng nhập logic gắn 1–1 *(thêm ở `20261209_06`)* |
| `token_hash` | `VARCHAR(255)` | `NOT NULL` | — | `UNIQUE` | Giá trị băm SHA-256 của refresh token |
| `family_id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | — | Định danh chuỗi xoay vòng token (*Token Family*) *(thêm ở `20261205_02`)* |
| `replaced_by_id` | `UUID` | `NULL` | `NULL` | `FK -> refresh_tokens.id ON DELETE SET NULL` | Token kế nhiệm sau khi xoay vòng *(thêm ở `20261205_02`)* |
| `remember_me` | `BOOLEAN` | `NOT NULL` | `FALSE` | — | Phiên Remember Me dài hạn *(thêm ở `20261209_06`)* |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | — | — | Thời điểm hết hạn |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm bị thu hồi (`NULL` nếu đang hiệu lực) |
| `device_info` | `VARCHAR(255)` | `NULL` | `NULL` | — | Thông tin trình duyệt/thiết bị |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm phát hành |

- **Chỉ mục:** `ix_refresh_tokens_active (user_id, expires_at) WHERE revoked_at IS NULL`, `ix_refresh_tokens_user_id`, `ix_refresh_tokens_expires_at`, `ix_refresh_tokens_family (family_id)`, `ix_refresh_tokens_session_id (session_id)`.

#### 6a. `user_sessions` *(Mới — Migration `20261209_06`)*
- **Mục đích nghiệp vụ:** Quản lý phiên đăng nhập logic theo thiết bị/trình duyệt (1–1 với `refresh_tokens.family_id`), phục vụ giao diện tự quản lý phiên của người dùng và thu hồi phiên bởi quản trị viên.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh phiên (gắn vào JWT claim `sid`) |
| `user_id` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE CASCADE` | Chủ sở hữu phiên |
| `user_agent` | `VARCHAR(512)` | `NULL` | `NULL` | — | Chuỗi User-Agent gốc |
| `device_label` | `VARCHAR(160)` | `NULL` | `NULL` | — | Nhãn thiết bị/trình duyệt dễ đọc (VD: `Chrome · Linux`) |
| `ip_address` | `VARCHAR(45)` | `NULL` | `NULL` | — | Địa chỉ IP gần nhất |
| `remember_me` | `BOOLEAN` | `NOT NULL` | `FALSE` | — | Chế độ Remember Me (30 ngày vs 12 giờ) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm khởi tạo phiên |
| `last_activity_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Lần hoạt động gần nhất |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | — | — | Hạn tối đa phía Server |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm thu hồi phiên |
| `revoke_reason` | `VARCHAR(40)` | `NULL` | `NULL` | `CHECK (revoke_reason IS NULL OR revoke_reason IN ('LOGOUT','LOGOUT_ALL','USER_REVOKED','USER_REVOKED_OTHERS','ADMIN_REVOKED','ADMIN_FORCED_RESET','TOKEN_REUSE','PASSWORD_RESET','PASSWORD_CHANGE','ACCOUNT_DISABLED','EXPIRED'))` | Lý do thu hồi chuẩn |

- **Chỉ mục:** `ix_user_sessions_user_active (user_id, expires_at) WHERE revoked_at IS NULL`, `ix_user_sessions_user_activity (user_id, last_activity_at DESC)`.

#### 6b. `password_reset_tokens` *(Mới — Migration `20261209_06`)*
- **Mục đích nghiệp vụ:** Lưu giá trị băm SHA-256 của token đặt lại mật khẩu dùng 1 lần (*single-use CSPRNG token*, mặc định hết hạn sau 20 phút).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh bản ghi reset |
| `user_id` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE CASCADE` | Tài khoản yêu cầu khôi phục |
| `token_hash` | `VARCHAR(64)` | `NOT NULL` | — | `UNIQUE` (`uq_password_reset_tokens_token_hash`) | SHA-256 hex digest của raw token |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | — | — | Thời điểm hết hạn (`15..30` phút) |
| `used_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm token đã được sử dụng |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm bị hủy do phát hành token mới hoặc hoàn tất reset |
| `requested_ip` | `VARCHAR(45)` | `NULL` | `NULL` | — | IP gửi yêu cầu quên mật khẩu |
| `used_ip` | `VARCHAR(45)` | `NULL` | `NULL` | — | IP thực hiện đặt lại mật khẩu |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |

- **Chỉ mục:** `ix_pwd_reset_tokens_user_active (user_id, expires_at) WHERE used_at IS NULL AND revoked_at IS NULL`.

#### 6c. `password_history` *(Mới — Migration `20261209_06`)*
- **Mục đích nghiệp vụ:** Lưu lịch sử các chuỗi băm Argon2id mật khẩu cũ để ngăn tái sử dụng `PASSWORD_HISTORY_COUNT` (`5`) mật khẩu gần nhất.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh bản ghi lịch sử |
| `user_id` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE CASCADE` | Người dùng |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | — | — | Chuỗi băm Argon2id của mật khẩu cũ |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm lưu vào lịch sử |

- **Chỉ mục:** `ix_password_history_user_created (user_id, created_at DESC)`.

#### 6d. `user_warehouses` *(Mới — Migration `20261209_06`)*
- **Mục đích nghiệp vụ:** Bảng phân quyền phạm vi dữ liệu theo kho (*Server-Side Warehouse Data Scope*). Khi người dùng không phải `SUPER_ADMIN` và có `>= 1` bản ghi tại đây, mọi truy vấn/thao tác/WebSocket bị giới hạn trong tập kho được gán; khi có `0` bản ghi hoặc giữ `SUPER_ADMIN`, người dùng có phạm vi toàn hệ thống.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `user_id` | `UUID` | `NOT NULL` | — | `PK (user_id, warehouse_id)`, `FK -> users.id ON DELETE CASCADE` | Người dùng |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `PK (user_id, warehouse_id)`, `FK -> warehouses.id ON DELETE CASCADE` | Kho được phép truy cập |
| `assigned_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE SET NULL` | Quản trị viên gán phạm vi |
| `assigned_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm gán |

- **Chỉ mục:** `ix_user_warehouses_warehouse_id (warehouse_id)`.

---

### Nhóm B: Dữ liệu Chủ & Cấu trúc Kho 3D 4 Cấp (*Master Data & Warehouse 3D Topology* — 8 bảng)

#### 7. `suppliers`
- **Mục đích nghiệp vụ:** Quản lý hồ sơ nhà cung cấp (`MOD-11`), gắn với sản phẩm mặc định, lô hàng và phiếu nhập kho; bảo vệ xóa cứng theo `BR-24`.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh nhà cung cấp |
| `code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã nhà cung cấp (VD: `SUP-PHARMA-01`) |
| `name` | `VARCHAR(200)` | `NOT NULL` | — | — | Tên nhà cung cấp |
| `tax_code` | `VARCHAR(40)` | `NULL` | `NULL` | — | Mã số thuế |
| `contact_name` | `VARCHAR(120)` | `NULL` | `NULL` | — | Người liên hệ |
| `phone` | `VARCHAR(30)` | `NULL` | `NULL` | — | Số điện thoại |
| `email` | `VARCHAR(255)` | `NULL` | `NULL` | — | Email liên hệ |
| `address` | `TEXT` | `NULL` | `NULL` | — | Địa chỉ trụ sở/kho |
| `rating` | `NUMERIC(3,2)` | `NOT NULL` | `5.00` | `CHECK (rating >= 0 AND rating <= 5)` | Điểm đánh giá chất lượng (`0.00`–`5.00`) |
| `is_active` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Trạng thái hoạt động |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_suppliers_active (is_active, name)`.

#### 8. `product_categories`
- **Mục đích nghiệp vụ:** Cây danh mục sản phẩm phân cấp cha–con (`parent_id`), quy định chính sách QC bắt buộc (`requires_qc`), hạn dùng (`requires_expiry`) và môi trường lưu trữ (`storage_requirement`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh danh mục |
| `code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã danh mục |
| `name` | `VARCHAR(150)` | `NOT NULL` | — | — | Tên danh mục |
| `parent_id` | `UUID` | `NULL` | `NULL` | `FK -> product_categories.id ON DELETE RESTRICT`, `CHECK (parent_id IS NULL OR parent_id <> id)` | Danh mục cha |
| `requires_qc` | `BOOLEAN` | `NOT NULL` | `FALSE` | — | Bắt buộc kiểm định QC khi nhập kho (`BR-08`) |
| `requires_expiry` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Bắt buộc nhập `expiry_date` cho lô hàng |
| `storage_requirement` | `VARCHAR(40)` | `NOT NULL` | `'AMBIENT'` | `CHECK (storage_requirement IN ('AMBIENT','COLD','FROZEN','HAZMAT','QUARANTINE'))` | Yêu cầu môi trường bảo quản |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |

- **Chỉ mục:** `ix_product_categories_parent (parent_id)`.

#### 9. `products`
- **Mục đích nghiệp vụ:** Danh mục SKU sản phẩm (`MOD-02`), thông số vật lý phục vụ kiểm tra sức chứa (`BR-05`), chiến lược xuất kho (`FEFO`/`FIFO` – `BR-09`), và ngưỡng dự báo rủi ro (`Algorithm 4`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh sản phẩm |
| `sku` | `VARCHAR(64)` | `NOT NULL` | — | `UNIQUE` | Mã SKU duy nhất |
| `barcode` | `VARCHAR(64)` | `NULL` | `NULL` | `UNIQUE` | Mã vạch EAN/UPC (nếu có) |
| `name` | `VARCHAR(200)` | `NOT NULL` | — | — | Tên sản phẩm |
| `category_id` | `UUID` | `NOT NULL` | — | `FK -> product_categories.id ON DELETE RESTRICT` | Thuộc danh mục |
| `default_supplier_id` | `UUID` | `NULL` | `NULL` | `FK -> suppliers.id ON DELETE SET NULL` | Nhà cung cấp mặc định |
| `uom` | `VARCHAR(32)` | `NOT NULL` | — | — | Đơn vị tính (`BOX`, `CARTON`, `UNIT`, `KG`, `PALLET`) |
| `unit_weight_kg` | `NUMERIC(10,3)` | `NOT NULL` | — | `CHECK (unit_weight_kg > 0)` | Trọng lượng 1 đơn vị (kg) |
| `unit_volume_m3` | `NUMERIC(10,5)` | `NOT NULL` | — | `CHECK (unit_volume_m3 > 0)` | Thể tích 1 đơn vị ($m^3$) |
| `storage_type` | `VARCHAR(40)` | `NOT NULL` | `'AMBIENT'` | `CHECK (storage_type IN ('AMBIENT','COLD','FROZEN','HAZMAT','QUARANTINE'))` | Điều kiện lưu trữ (`BR-06`) |
| `lead_time_days` | `INT` | `NOT NULL` | `7` | `CHECK (lead_time_days >= 0)` | Thời gian cung ứng (ngày) dùng cho `Algorithm 4` |
| `safety_stock` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (safety_stock >= 0)` | Tồn kho an toàn đệm thống kê (`Algorithm 4`) |
| `min_stock_level` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (min_stock_level >= 0)` | Ngưỡng phát cảnh báo `LOW_STOCK` |
| `reorder_point` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (reorder_point >= 0)` | Điểm đặt hàng lại (`avg_daily_demand * lead_time_days + safety_stock`) |
| `abc_class` | `CHAR(1)` | `NOT NULL` | `'B'` | `CHECK (abc_class IN ('A','B','C'))` | Phân loại ABC phục vụ thuật toán `SLOTTING` |
| `tracking_strategy` | `VARCHAR(16)` | `NOT NULL` | `'FEFO'` | `CHECK (tracking_strategy IN ('FEFO','FIFO'))` | Chiến lược xuất kho mặc định (`BR-09`) |
| `is_active` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Trạng thái kinh doanh (`BR-24`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_products_category (category_id)`, `ix_products_storage_abc (storage_type, abc_class) WHERE is_active = TRUE`.

#### 10. `warehouses`
- **Mục đích nghiệp vụ:** Thông tin kho hàng và kích thước tổng thể không gian 3D (mặt sàn, trần, tọa độ cửa nhập/xuất phục vụ 3D Digital Twin và tính quãng đường tối ưu `MOD-14`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh kho |
| `code` | `VARCHAR(32)` | `NOT NULL` | — | `UNIQUE` | Mã kho (VD: `WH-HCM-01`, `WH-HN-02`) |
| `name` | `VARCHAR(150)` | `NOT NULL` | — | — | Tên kho |
| `address` | `TEXT` | `NULL` | `NULL` | — | Địa chỉ vật lý |
| `total_area_m2` | `NUMERIC(10,2)` | `NOT NULL` | — | `CHECK (total_area_m2 > 0)` | Tổng diện tích ($m^2$) |
| `floor_width_m` | `NUMERIC(8,2)` | `NOT NULL` | — | `CHECK (floor_width_m > 0)` | Chiều rộng sàn 3D (trục X, mét) |
| `floor_depth_m` | `NUMERIC(8,2)` | `NOT NULL` | — | `CHECK (floor_depth_m > 0)` | Chiều sâu sàn 3D (trục Z, mét) |
| `ceiling_height_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (ceiling_height_m > 0)` | Chiều cao trần 3D (trục Y, mét) |
| `inbound_dock_x` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ X cửa nhập hàng |
| `inbound_dock_z` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ Z cửa nhập hàng |
| `outbound_dock_x` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ X cửa xuất hàng |
| `outbound_dock_z` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ Z cửa xuất hàng |
| `is_active` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Trạng thái hoạt động |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

#### 11. `warehouse_zones`
- **Mục đích nghiệp vụ:** Phân khu chức năng trong kho (Cấp 1 của cây kho 4 cấp), xác định loại môi trường bảo quản (`BR-06`) và vùng sàn 3D.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh Zone |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT`, `UNIQUE (warehouse_id, code)` | Thuộc kho |
| `code` | `VARCHAR(32)` | `NOT NULL` | — | `UNIQUE (warehouse_id, code)` | Mã Zone trong kho (VD: `Z-AMB-A`, `Z-COLD-1`) |
| `name` | `VARCHAR(120)` | `NOT NULL` | — | — | Tên phân khu |
| `zone_type` | `VARCHAR(32)` | `NOT NULL` | — | `CHECK (zone_type IN ('AMBIENT','COLD','FROZEN','HAZMAT','QUARANTINE','STAGING'))` | Loại khu vực lưu trữ (`BR-06`) |
| `temp_min_c` | `NUMERIC(5,2)` | `NULL` | `NULL` | — | Ngưỡng nhiệt độ tối thiểu (°C) |
| `temp_max_c` | `NUMERIC(5,2)` | `NULL` | `NULL` | `CHECK (temp_max_c IS NULL OR temp_min_c IS NULL OR temp_max_c >= temp_min_c)` | Ngưỡng nhiệt độ tối đa (°C) |
| `pos_x` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ tâm/gốc X trên sàn 3D |
| `pos_z` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ tâm/gốc Z trên sàn 3D |
| `width_m` | `NUMERIC(8,2)` | `NOT NULL` | — | `CHECK (width_m > 0)` | Chiều rộng Zone (mét) |
| `depth_m` | `NUMERIC(8,2)` | `NOT NULL` | — | `CHECK (depth_m > 0)` | Chiều sâu Zone (mét) |
| `color_hex` | `VARCHAR(7)` | `NOT NULL` | `'#3B82F6'` | `CHECK (color_hex ~ '^#[0-9A-Fa-f]{6}$')` | Màu viền phân khu trên bản đồ 3D |
| `is_active` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Trạng thái hoạt động |

- **Chỉ mục:** `ix_warehouse_zones_wh_type (warehouse_id, zone_type)`.

#### 12. `warehouse_racks`
- **Mục đích nghiệp vụ:** Dãy kệ lưu trữ thuộc từng Zone (Cấp 2), mang tọa độ 3D, góc xoay `rotation_y_deg`, mã lối đi `aisle_code` (cho thuật toán định tuyến `FEFO_ROUTING`), và tải trọng tối đa `max_load_kg` (`BR-05`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh Rack |
| `zone_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_zones.id ON DELETE RESTRICT`, `UNIQUE (zone_id, code)` | Thuộc Zone |
| `code` | `VARCHAR(32)` | `NOT NULL` | — | `UNIQUE (zone_id, code)` | Mã dãy kệ (VD: `R-A01`) |
| `aisle_code` | `VARCHAR(16)` | `NOT NULL` | — | — | Mã lối đi phục vụ định tuyến S-Shape (`MOD-14`) |
| `pos_x` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ X trong kho |
| `pos_y` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Cao độ chân kệ Y |
| `pos_z` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ Z trong kho |
| `rotation_y_deg` | `NUMERIC(6,2)` | `NOT NULL` | `0` | `CHECK (rotation_y_deg >= 0 AND rotation_y_deg < 360)` | Góc xoay quanh trục đứng Y (độ) |
| `width_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (width_m > 0)` | Chiều rộng kệ |
| `depth_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (depth_m > 0)` | Chiều sâu kệ |
| `height_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (height_m > 0)` | Tổng chiều cao kệ |
| `max_load_kg` | `NUMERIC(12,2)` | `NOT NULL` | — | `CHECK (max_load_kg > 0)` | Giới hạn tổng tải trọng toàn kệ (`BR-05`) |
| `is_active` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Trạng thái hoạt động |

- **Chỉ mục:** `ix_warehouse_racks_zone (zone_id)`, `ix_warehouse_racks_aisle (aisle_code)`.

#### 13. `warehouse_levels`
- **Mục đích nghiệp vụ:** Tầng kệ thuộc Rack (Cấp 3), lưu cao độ `elevation_y_m`, giới hạn tải trọng tầng `max_load_kg` (`BR-05`) và cờ `is_ergonomic_zone` (vùng lấy hàng vừa tầm tay cho thuật toán `SLOTTING`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh Level |
| `rack_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_racks.id ON DELETE RESTRICT`, `UNIQUE (rack_id, level_number)` | Thuộc Rack |
| `level_number` | `INT` | `NOT NULL` | — | `CHECK (level_number >= 1)`, `UNIQUE (rack_id, level_number)` | Số thứ tự tầng từ dưới lên (`1, 2, 3, 4`) |
| `code` | `VARCHAR(32)` | `NOT NULL` | — | — | Mã tầng (VD: `L01`, `L02`) |
| `elevation_y_m` | `NUMERIC(6,2)` | `NOT NULL` | `0` | `CHECK (elevation_y_m >= 0)` | Cao độ mặt tầng so với sàn (mét) |
| `level_height_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (level_height_m > 0)` | Chiều cao khoang tầng |
| `max_load_kg` | `NUMERIC(10,2)` | `NOT NULL` | — | `CHECK (max_load_kg > 0)` | Giới hạn tải trọng tầng (`BR-05`) |
| `is_ergonomic_zone` | `BOOLEAN` | `NOT NULL` | `FALSE` | — | Tầng ngang tầm tay (ưu tiên cho SKU hạng `A`) |

#### 14. `warehouse_bins`
- **Mục đích nghiệp vụ:** Ô kệ lưu trữ nhỏ nhất (Cấp 4), mang tọa độ 3D chính xác cho `InstancedMesh`, giới hạn trọng lượng/thể tích (`BR-05`), chính sách đơn lô `allow_mixed_batches` (`BR-07`), và cột phi chuẩn hóa có kiểm soát `warehouse_id`.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh Bin |
| `level_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_levels.id ON DELETE RESTRICT` | Thuộc Level |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | *(Controlled Denormalization)* Kho sở hữu |
| `code` | `VARCHAR(48)` | `NOT NULL` | — | `UNIQUE` | Mã Bin duy nhất (VD: `HCM-A01-L1-B01`) |
| `bin_type` | `VARCHAR(32)` | `NOT NULL` | `'STANDARD'` | `CHECK (bin_type IN ('STANDARD','PALLET','COLD','QUARANTINE','PICK_FACE','STAGING'))` | Phân loại chức năng Bin |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'ACTIVE'` | `CHECK (status IN ('ACTIVE','FULL','RESERVED','BLOCKED','MAINTENANCE'))` | Trạng thái vận hành (`BR-05`, `BR-24`) |
| `pos_x` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ tâm X trong không gian 3D |
| `pos_y` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ tâm Y trong không gian 3D |
| `pos_z` | `NUMERIC(8,2)` | `NOT NULL` | `0` | — | Tọa độ tâm Z trong không gian 3D |
| `width_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (width_m > 0)` | Chiều rộng Bin |
| `height_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (height_m > 0)` | Chiều cao Bin |
| `depth_m` | `NUMERIC(6,2)` | `NOT NULL` | — | `CHECK (depth_m > 0)` | Chiều sâu Bin |
| `max_weight_kg` | `NUMERIC(10,2)` | `NOT NULL` | — | `CHECK (max_weight_kg > 0)` | Tải trọng tối đa của Bin (`BR-05`) |
| `max_volume_m3` | `NUMERIC(10,4)` | `NOT NULL` | — | `CHECK (max_volume_m3 > 0)` | Thể tích tối đa của Bin (`BR-05`) |
| `allow_mixed_batches` | `BOOLEAN` | `NOT NULL` | `TRUE` | — | Cho phép trộn nhiều lô (`FALSE` kích hoạt `BR-07`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_warehouse_bins_wh_status (warehouse_id, status, bin_type)`, `ix_warehouse_bins_level (level_id)`.

---

### Nhóm C: Lô hàng, Truy xuất Nguồn gốc & Sổ cái Tồn kho (*Batch, Traceability & Inventory Ledger* — 6 bảng)

#### 15. `batches`
- **Mục đích nghiệp vụ:** Hồ sơ lô hàng (`MOD-03`), lưu mã định danh QR chống giả mạo (`qr_token` – `BR-17`), hạn sử dụng phục vụ `FEFO`/`BR-10`, và hai trục trạng thái `qc_status` / `status`.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh lô |
| `batch_code` | `VARCHAR(64)` | `NOT NULL` | — | `UNIQUE` | Mã lô nội bộ duy nhất (VD: `LOT-202610-001`) |
| `product_id` | `UUID` | `NOT NULL` | — | `FK -> products.id ON DELETE RESTRICT` | Sản phẩm của lô |
| `supplier_id` | `UUID` | `NOT NULL` | — | `FK -> suppliers.id ON DELETE RESTRICT` | Nhà cung cấp gốc |
| `supplier_lot_code` | `VARCHAR(64)` | `NULL` | `NULL` | — | Mã lô của nhà sản xuất/NCC |
| `qr_token` | `VARCHAR(128)` | `NOT NULL` | — | `UNIQUE` | Token QR bảo mật (`BR-17`) |
| `manufactured_date` | `DATE` | `NULL` | `NULL` | — | Ngày sản xuất |
| `expiry_date` | `DATE` | `NULL` | `NULL` | `CHECK (expiry_date IS NULL OR manufactured_date IS NULL OR expiry_date > manufactured_date)` | Hạn sử dụng (`BR-21`) |
| `received_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm nhập kho (cơ sở sắp xếp `FIFO`) |
| `unit_cost` | `NUMERIC(15,2)` | `NOT NULL` | `0` | `CHECK (unit_cost >= 0)` | Giá vốn đơn vị |
| `initial_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (initial_qty > 0)` | Tổng số lượng nhập ban đầu của lô |
| `qc_status` | `VARCHAR(24)` | `NOT NULL` | `'PENDING_QC'` | `CHECK (qc_status IN ('PENDING_QC','PASSED','FAILED','CONDITIONAL'))` | Trạng thái kiểm định QC (`BR-08`) |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'PENDING_QC'` | `CHECK (status IN ('PENDING_QC','RELEASED','QUARANTINED','EXPIRED','RECALLED','DEPLETED'))` | Trạng thái vòng đời lô |
| `notes` | `TEXT` | `NULL` | `NULL` | — | Ghi chú bổ sung |
| `created_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người tạo hồ sơ lô |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_batches_fefo_released (product_id, expiry_date ASC NULLS LAST, received_at ASC) WHERE status = 'RELEASED'` (Partial Index), `ix_batches_expiry_active (expiry_date) WHERE status IN ('RELEASED', 'PENDING_QC')`.

#### 16. `batch_events` *(APPEND-ONLY)*
- **Mục đích nghiệp vụ:** Sổ cái bất biến ghi lại toàn bộ lịch sử vòng đời và di chuyển của từng lô hàng phục vụ truy xuất nguồn gốc 2 chiều (`MOD-04`, `BR-03`). **Bị chặn `UPDATE`/`DELETE` bằng Trigger PostgreSQL.**

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh sự kiện |
| `sequence_no` | `BIGINT` | `NOT NULL` | `GENERATED ALWAYS AS IDENTITY` | `UNIQUE` | Số thứ tự tăng tuyệt đối toàn cục |
| `batch_id` | `UUID` | `NOT NULL` | — | `FK -> batches.id ON DELETE RESTRICT` | Lô hàng phát sinh sự kiện |
| `event_type` | `VARCHAR(40)` | `NOT NULL` | — | `CHECK (event_type IN ('RECEIVED','QC_PASSED','QC_FAILED','QC_CONDITIONAL','QC_OVERRIDDEN','PUTAWAY','RESERVED','RELEASED','PICKED','SHORT_PICKED','DISPATCHED','TRANSFER_OUT','TRANSFER_IN','ADJUSTED','RECALL_HOLD','RECALLED','QUARANTINED','RETURNED'))` | 18 loại sự kiện chuẩn |
| `from_bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE RESTRICT` | Bin nguồn (nếu có) |
| `to_bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE RESTRICT` | Bin đích (nếu có) |
| `quantity_delta` | `NUMERIC(14,3)` | `NOT NULL` | — | — | Số lượng biến động (dương/âm/0 tùy loại sự kiện) |
| `reference_type` | `VARCHAR(40)` | `NOT NULL` | — | — | Loại chứng từ tham chiếu (`INBOUND_ORDER`, `QC_INSPECTION`, `OUTBOUND_ORDER`, `STOCK_TRANSFER`, `ADJUSTMENT`, `BATCH_RECALL`, `SYSTEM_EXPIRY`) |
| `reference_id` | `UUID` | `NULL` | `NULL` | — | ID chứng từ tham chiếu |
| `actor_id` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người thực hiện hoặc hệ thống |
| `metadata` | `JSONB` | `NOT NULL` | `'{}'::jsonb` | — | Thông tin ngữ cảnh mở rộng (lý do, sai lệch, ghi chú) |
| `occurred_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm phát sinh sự kiện (UTC) |

- **Chỉ mục:** `ix_batch_events_batch_seq (batch_id, sequence_no ASC)`, `ix_batch_events_ref (reference_type, reference_id)`, `ix_batch_events_occurred (occurred_at DESC)`, `ix_batch_events_meta_gin USING GIN (metadata)`.

#### 17. `inventory_stocks`
- **Mục đích nghiệp vụ:** Bảng Snapshot tồn kho thời gian thực theo từng cặp `(bin_id, batch_id)`, cưỡng chế bất biến `BR-01` và khóa bi quan `BR-02`. Chứa 2 cột phi chuẩn hóa có kiểm soát (`warehouse_id`, `product_id`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh dòng tồn kho |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | *(Controlled Denormalization)* Kho sở hữu |
| `bin_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_bins.id ON DELETE RESTRICT`, `UNIQUE (bin_id, batch_id)` | Bin đang chứa hàng |
| `product_id` | `UUID` | `NOT NULL` | — | `FK -> products.id ON DELETE RESTRICT` | *(Controlled Denormalization)* Sản phẩm của lô |
| `batch_id` | `UUID` | `NOT NULL` | — | `FK -> batches.id ON DELETE RESTRICT`, `UNIQUE (bin_id, batch_id)` | Lô hàng |
| `qty_on_hand` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (qty_on_hand >= 0)` | Tổng tồn thực tế trong Bin |
| `qty_reserved` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (qty_reserved >= 0)` | Số lượng đã giữ chỗ cho Xuất/Điều chuyển |
| `qty_quarantined` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (qty_quarantined >= 0)` | Số lượng đang cách ly (QC/Hết hạn/Thu hồi) |
| `last_movement_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Lần biến động vật lý cuối |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật dòng |

- **Ràng buộc bảng:** `CHECK (qty_reserved + qty_quarantined <= qty_on_hand)` (`BR-01`), `UNIQUE (bin_id, batch_id)`.
- **Chỉ mục:** `ix_inv_stocks_wh_prod (warehouse_id, product_id, bin_id)`, `ix_inv_stocks_available_partial (warehouse_id, product_id) WHERE (qty_on_hand - qty_reserved - qty_quarantined) > 0`, `ix_inv_stocks_batch (batch_id)`.

#### 18. `inventory_adjustments`
- **Mục đích nghiệp vụ:** Phiếu kiểm kê và điều chỉnh tồn kho (`MOD-06`, `UC-15`), áp dụng quy trình Maker–Checker (`BR-15`) và lưu snapshot `warehouse_id`, `product_id` phục vụ đối soát.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh phiếu điều chỉnh |
| `adjustment_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã phiếu điều chỉnh (VD: `ADJ-202611-001`) |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | *(Controlled Denormalization)* Kho kiểm kê |
| `bin_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_bins.id ON DELETE RESTRICT` | Bin kiểm kê |
| `batch_id` | `UUID` | `NOT NULL` | — | `FK -> batches.id ON DELETE RESTRICT` | Lô kiểm kê |
| `product_id` | `UUID` | `NOT NULL` | — | `FK -> products.id ON DELETE RESTRICT` | *(Controlled Denormalization)* Sản phẩm |
| `adjustment_type` | `VARCHAR(24)` | `NOT NULL` | — | `CHECK (adjustment_type IN ('CYCLE_COUNT','DAMAGE','LOSS','CORRECTION'))` | Loại điều chỉnh |
| `system_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (system_qty >= 0)` | Số lượng sổ sách tại thời điểm lập phiếu |
| `counted_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (counted_qty >= 0)` | Số lượng đếm thực tế |
| `delta_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (delta_qty = counted_qty - system_qty)` | Chênh lệch (`counted_qty - system_qty`) |
| `reason` | `TEXT` | `NOT NULL` | — | — | Lý do điều chỉnh |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'DRAFT'` | `CHECK (status IN ('DRAFT','PENDING','APPROVED','REJECTED'))` | Trạng thái phê duyệt |
| `requested_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người lập yêu cầu (Maker) |
| `approved_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE RESTRICT` | Người phê duyệt/từ chối (Checker) |
| `approved_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm duyệt |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm lập |

- **Chỉ mục:** `ix_inv_adj_wh_status (warehouse_id, status, created_at DESC)`.

#### 19. `batch_recalls`
- **Mục đích nghiệp vụ:** Hồ sơ thu hồi lô hàng khẩn cấp 2 bước (`MOD-04`, `BR-11`, `BR-15`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh đợt thu hồi |
| `recall_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã thu hồi (VD: `RCL-202611-001`) |
| `batch_id` | `UUID` | `NOT NULL` | — | `FK -> batches.id ON DELETE RESTRICT` | Lô bị thu hồi |
| `severity` | `VARCHAR(20)` | `NOT NULL` | — | `CHECK (severity IN ('LOW','MEDIUM','HIGH','CRITICAL'))` | Mức độ nghiêm trọng |
| `reason` | `TEXT` | `NOT NULL` | — | — | Nguyên nhân thu hồi |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'OPEN'` | `CHECK (status IN ('OPEN','IN_PROGRESS','CONTAINED','CLOSED'))` | Trạng thái xử lý thu hồi |
| `initiated_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người khởi tạo phong tỏa (Maker) |
| `approved_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE RESTRICT` | Quản lý phê duyệt thu hồi (Checker) |
| `initiated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm khởi tạo (`RECALL_HOLD`) |
| `closed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm đóng hồ sơ thu hồi |

- **Chỉ mục:** `ix_batch_recalls_batch_status (batch_id, status)`.

#### 20. `batch_recall_impacts`
- **Mục đích nghiệp vụ:** Danh sách toàn bộ đối tượng chịu ảnh hưởng (tồn kho Bin, phiếu điều chuyển, phiếu xuất, đơn hàng khách hàng) được sinh ra khi phê duyệt thu hồi (`BR-11`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh bản ghi tác động |
| `recall_id` | `UUID` | `NOT NULL` | — | `FK -> batch_recalls.id ON DELETE CASCADE` | Thuộc đợt thu hồi |
| `impact_type` | `VARCHAR(32)` | `NOT NULL` | — | `CHECK (impact_type IN ('BIN_STOCK','TRANSFER','OUTBOUND_ORDER','SALES_ORDER'))` | Loại đối tượng chịu ảnh hưởng |
| `reference_id` | `UUID` | `NOT NULL` | — | — | ID của đối tượng tương ứng |
| `bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE RESTRICT` | Bin liên quan (nếu là tồn kho/chuyển kho) |
| `affected_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (affected_qty >= 0)` | Số lượng bị ảnh hưởng |
| `action_taken` | `VARCHAR(40)` | `NOT NULL` | — | — | Hành động xử lý (`QUARANTINED`, `TRANSFER_CANCELLED`, `CUSTOMER_NOTIFIED`, v.v.) |
| `recorded_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm ghi nhận tác động |

- **Chỉ mục:** `ix_recall_impacts_recall (recall_id, impact_type)`.

---

### Nhóm D: Vận hành Kho, Đơn hàng & Kiểm soát Chất lượng (*Warehouse Operations, Orders & QC* — 10 bảng)

#### 21. `inbound_orders`
- **Mục đích nghiệp vụ:** Chứng từ Master của quy trình Nhập kho (`MOD-07`), quản lý vòng đời từ lập nháp đến tiếp nhận, chờ QC, cất hàng và hoàn tất.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh phiếu nhập |
| `order_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã phiếu nhập (VD: `INB-202611-001`) |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | Kho tiếp nhận |
| `supplier_id` | `UUID` | `NOT NULL` | — | `FK -> suppliers.id ON DELETE RESTRICT` | Nhà cung cấp giao hàng |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'DRAFT'` | `CHECK (status IN ('DRAFT','CONFIRMED','RECEIVING','QC_PENDING','PUTAWAY','COMPLETED','CANCELLED'))` | Trạng thái phiếu nhập |
| `expected_date` | `DATE` | `NOT NULL` | — | — | Ngày dự kiến hàng về |
| `received_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm bắt đầu/hoàn thành nhận thực tế |
| `total_amount` | `NUMERIC(15,2)` | `NOT NULL` | `0` | `CHECK (total_amount >= 0)` | Tổng giá trị đơn nhập |
| `notes` | `TEXT` | `NULL` | `NULL` | — | Ghi chú chứng từ |
| `created_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người lập phiếu |
| `approved_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE RESTRICT` | Người xác nhận/duyệt phiếu (`CONFIRMED`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_inbound_orders_wh_status (warehouse_id, status, expected_date DESC)`, `ix_inbound_orders_supplier (supplier_id)`.

#### 22. `inbound_order_items`
- **Mục đích nghiệp vụ:** Chi tiết từng mặt hàng trong phiếu nhập (`Detail`), theo dõi số lượng dự kiến, thực nhận (`BR-12`), đạt QC, từ chối, và gợi ý `target_bin_id` (lưu ý: phân bổ chia nhiều Bin khi Putaway thực tế được lưu trong `inventory_stocks` và `batch_events`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh dòng nhập |
| `inbound_order_id` | `UUID` | `NOT NULL` | — | `FK -> inbound_orders.id ON DELETE CASCADE` | Thuộc phiếu nhập |
| `product_id` | `UUID` | `NOT NULL` | — | `FK -> products.id ON DELETE RESTRICT` | Sản phẩm nhập |
| `expected_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (expected_qty > 0)` | Số lượng đặt dự kiến |
| `received_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (received_qty >= 0)` | Số lượng thực nhận |
| `accepted_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (accepted_qty >= 0)` | Số lượng đạt chuẩn cho phép Putaway |
| `rejected_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (rejected_qty >= 0)` | Số lượng bị từ chối/cách ly |
| `unit_price` | `NUMERIC(15,2)` | `NOT NULL` | `0` | `CHECK (unit_price >= 0)` | Đơn giá nhập |
| `batch_id` | `UUID` | `NULL` | `NULL` | `FK -> batches.id ON DELETE RESTRICT` | Lô hàng được tạo khi nhận *(quy tắc lực lượng `1–0..1`: mỗi dòng `inbound_order_items` gắn tối đa 01 lô hàng; nếu một dòng đơn nhập giao tách nhiều lô NCC khi nhận hàng, hệ thống tự động tách/bổ sung thành các dòng `inbound_order_items` riêng cho từng lô)* |
| `target_bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE SET NULL` | Bin gợi ý/chính (*split putaway lưu ở `inventory_stocks` & `batch_events`*) |

- **Ràng buộc bảng:** `CHECK (accepted_qty + rejected_qty <= received_qty)`.
- **Chỉ mục:** `ix_inbound_items_order (inbound_order_id)`, `ix_inbound_items_batch (batch_id)`.

#### 23. `sales_orders`
- **Mục đích nghiệp vụ:** Đơn đặt hàng từ khách hàng (`MOD-12`), đồng bộ trạng thái tự động từ quy trình xuất kho (`MOD-08`, `BR-13`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh đơn bán |
| `order_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã đơn bán (VD: `SO-202611-001`) |
| `customer_name` | `VARCHAR(200)` | `NOT NULL` | — | — | Tên khách hàng/đối tác |
| `customer_code` | `VARCHAR(40)` | `NOT NULL` | — | — | Mã khách hàng |
| `customer_phone` | `VARCHAR(30)` | `NULL` | `NULL` | — | SĐT nhận hàng |
| `shipping_address` | `TEXT` | `NOT NULL` | — | — | Địa chỉ giao hàng |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | Kho phụ trách xuất giao |
| `priority` | `VARCHAR(16)` | `NOT NULL` | `'NORMAL'` | `CHECK (priority IN ('LOW','NORMAL','HIGH','URGENT'))` | Độ ưu tiên xử lý |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'DRAFT'` | `CHECK (status IN ('DRAFT','CONFIRMED','ALLOCATED','PICKING','SHIPPED','DELIVERED','CANCELLED'))` | Trạng thái đơn bán |
| `order_date` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Ngày giờ đặt hàng |
| `due_date` | `DATE` | `NOT NULL` | — | — | Hạn chót giao hàng |
| `total_amount` | `NUMERIC(15,2)` | `NOT NULL` | `0` | `CHECK (total_amount >= 0)` | Tổng giá trị đơn hàng |
| `created_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người lập đơn |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_sales_orders_wh_status (warehouse_id, status, due_date ASC)`.

#### 24. `sales_order_items`
- **Mục đích nghiệp vụ:** Chi tiết SKU đặt mua trong đơn bán hàng, theo dõi tiến độ giữ chỗ và thực giao (`BR-13`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh dòng đơn bán |
| `sales_order_id` | `UUID` | `NOT NULL` | — | `FK -> sales_orders.id ON DELETE CASCADE` | Thuộc đơn bán |
| `product_id` | `UUID` | `NOT NULL` | — | `FK -> products.id ON DELETE RESTRICT` | Sản phẩm đặt |
| `ordered_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (ordered_qty > 0)` | Số lượng khách đặt |
| `allocated_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (allocated_qty >= 0)` | Số lượng đã phân bổ xuất kho |
| `shipped_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (shipped_qty >= 0)` | Số lượng đã xuất giao |
| `unit_price` | `NUMERIC(15,2)` | `NOT NULL` | `0` | `CHECK (unit_price >= 0)` | Đơn giá bán |

- **Chỉ mục:** `ix_sales_order_items_order (sales_order_id)`.

#### 25. `outbound_orders`
- **Mục đích nghiệp vụ:** Phiếu xuất kho (`MOD-08`), áp dụng chiến lược cấp phát `FEFO`/`FIFO` (`BR-09`) và Maker–Checker phê duyệt (`BR-15`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh phiếu xuất |
| `order_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã phiếu xuất (VD: `OUT-202611-001`) |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | Kho xuất |
| `sales_order_id` | `UUID` | `NULL` | `NULL` | `FK -> sales_orders.id ON DELETE RESTRICT` | Đơn bán liên kết (tùy chọn) |
| `picking_strategy` | `VARCHAR(16)` | `NOT NULL` | `'FEFO'` | `CHECK (picking_strategy IN ('FEFO','FIFO'))` | Chiến lược chọn lô (`BR-09`) |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'DRAFT'` | `CHECK (status IN ('DRAFT','APPROVED','ALLOCATED','PICKING','PACKED','DISPATCHED','CANCELLED'))` | Trạng thái xuất kho |
| `requested_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người lập phiếu xuất (Maker) |
| `approved_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE RESTRICT` | Quản lý duyệt xuất (Checker) |
| `dispatched_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm xuất khỏi kho |
| `notes` | `TEXT` | `NULL` | `NULL` | — | Ghi chú xuất kho |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_outbound_orders_wh_status (warehouse_id, status, created_at DESC)`, `ix_outbound_orders_so (sales_order_id)`.

#### 26. `outbound_order_items`
- **Mục đích nghiệp vụ:** Chi tiết yêu cầu xuất theo sản phẩm (và lô cụ thể sau hoặc trước phân bổ), đối chiếu số lượng yêu cầu – phân bổ – thực nhặt.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh dòng xuất |
| `outbound_order_id` | `UUID` | `NOT NULL` | — | `FK -> outbound_orders.id ON DELETE CASCADE` | Thuộc phiếu xuất |
| `sales_order_item_id` | `UUID` | `NULL` | `NULL` | `FK -> sales_order_items.id ON DELETE SET NULL` | Dòng đơn bán tương ứng |
| `product_id` | `UUID` | `NOT NULL` | — | `FK -> products.id ON DELETE RESTRICT` | Sản phẩm cần xuất |
| `batch_id` | `UUID` | `NULL` | `NULL` | `FK -> batches.id ON DELETE RESTRICT` | Lô chỉ định (nếu 1 lô) hoặc `NULL` nếu phân bổ nhiều lô qua `pick_tasks` |
| `requested_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (requested_qty > 0)` | Số lượng yêu cầu xuất |
| `allocated_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (allocated_qty >= 0)` | Số lượng đã giữ chỗ |
| `picked_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (picked_qty >= 0)` | Tổng số lượng thực nhặt từ các `pick_tasks` |
| `unit_price` | `NUMERIC(15,2)` | `NOT NULL` | `0` | `CHECK (unit_price >= 0)` | Đơn giá xuất |

- **Chỉ mục:** `ix_outbound_items_order (outbound_order_id)`.

#### 27. `pick_tasks`
- **Mục đích nghiệp vụ:** Nhiệm vụ nhặt hàng chi tiết tại từng `(bin_id, batch_id)` theo thứ tự lộ trình tối ưu `sequence_order` (`MOD-08`, `MOD-14`, `BR-13`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh tác vụ nhặt |
| `task_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã tác vụ (VD: `PCK-202611-0001`) |
| `outbound_order_id` | `UUID` | `NOT NULL` | — | `FK -> outbound_orders.id ON DELETE CASCADE` | Thuộc phiếu xuất |
| `outbound_item_id` | `UUID` | `NOT NULL` | — | `FK -> outbound_order_items.id ON DELETE CASCADE` | Thuộc dòng xuất |
| `bin_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_bins.id ON DELETE RESTRICT` | Bin cần tới lấy hàng |
| `batch_id` | `UUID` | `NOT NULL` | — | `FK -> batches.id ON DELETE RESTRICT` | Lô hàng phải lấy (đã xác thực FEFO) |
| `sequence_order` | `INT` | `NOT NULL` | `1` | `CHECK (sequence_order >= 1)` | Thứ tự ghé Bin tối ưu (`Algorithm 2`) |
| `qty_to_pick` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (qty_to_pick > 0)` | Số lượng cần nhặt |
| `qty_picked` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (qty_picked >= 0 AND qty_picked <= qty_to_pick)` | Số lượng thực nhặt |
| `assigned_to` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE SET NULL` | Nhân viên thực hiện nhặt |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'PENDING'` | `CHECK (status IN ('PENDING','IN_PROGRESS','COMPLETED','SHORT_PICKED','CANCELLED'))` | Trạng thái tác vụ |
| `started_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm bắt đầu |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm hoàn thành/short-pick |

- **Chỉ mục:** `ix_pick_tasks_order_seq (outbound_order_id, sequence_order ASC)`, `ix_pick_tasks_assignee_status (assigned_to, status)`.

#### 28. `stock_transfers`
- **Mục đích nghiệp vụ:** Lệnh điều chuyển nội bộ trong cùng kho, liên kho, hoặc từ đề xuất tái cân bằng `MOD-14` (`MOD-09`, `BR-14`, `BR-15`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh lệnh điều chuyển |
| `transfer_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã điều chuyển (VD: `TRF-202611-001`) |
| `source_warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | Kho nguồn |
| `dest_warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | Kho đích |
| `transfer_type` | `VARCHAR(24)` | `NOT NULL` | — | `CHECK (transfer_type IN ('INTRA_WAREHOUSE','INTER_WAREHOUSE','REBALANCE'))` | Loại hình điều chuyển |
| `status` | `VARCHAR(24)` | `NOT NULL` | `'DRAFT'` | `CHECK (status IN ('DRAFT','APPROVED','IN_TRANSIT','COMPLETED','CANCELLED'))` | Trạng thái lệnh |
| `reason` | `TEXT` | `NULL` | `NULL` | — | Lý do điều chuyển |
| `requested_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người đề nghị (Maker) |
| `approved_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE RESTRICT` | Người phê duyệt (Checker) |
| `executed_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE RESTRICT` | Nhân viên xác nhận thực hiện |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm tạo |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm hoàn thành nhận hàng tại đích |

- **Chỉ mục:** `ix_stock_transfers_warehouses (source_warehouse_id, dest_warehouse_id, status)`.

#### 29. `stock_transfer_items`
- **Mục đích nghiệp vụ:** Chi tiết di chuyển từng `(batch_id, from_bin_id → to_bin_id)`, hỗ trợ ghi nhận thiếu hụt khi nhận hàng `received_qty < quantity` (`BR-14`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh dòng điều chuyển |
| `transfer_id` | `UUID` | `NOT NULL` | — | `FK -> stock_transfers.id ON DELETE CASCADE` | Thuộc lệnh điều chuyển |
| `product_id` | `UUID` | `NOT NULL` | — | `FK -> products.id ON DELETE RESTRICT` | Sản phẩm |
| `batch_id` | `UUID` | `NOT NULL` | — | `FK -> batches.id ON DELETE RESTRICT` | Lô hàng |
| `from_bin_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_bins.id ON DELETE RESTRICT` | Bin nguồn |
| `to_bin_id` | `UUID` | `NOT NULL` | — | `FK -> warehouse_bins.id ON DELETE RESTRICT`, `CHECK (to_bin_id <> from_bin_id)` | Bin đích (khác Bin nguồn) |
| `quantity` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (quantity > 0)` | Số lượng xuất điều chuyển |
| `received_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (received_qty >= 0 AND received_qty <= quantity)` | Số lượng thực nhận tại đích |

- **Chỉ mục:** `ix_transfer_items_transfer (transfer_id)`.

#### 30. `quality_inspections`
- **Mục đích nghiệp vụ:** Hồ sơ kiểm định chất lượng (`MOD-10`), lưu checklist dạng `JSONB`, kết quả đạt toàn phần/trượt/đạt một phần (`CONDITIONAL_PASS`), và thông tin ghi đè Maker–Checker (`overridden_by`, `override_reason`, `overridden_at` – `BR-08`, `BR-15`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh phiếu QC |
| `inspection_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã phiếu kiểm định (VD: `QC-202611-001`) |
| `batch_id` | `UUID` | `NOT NULL` | — | `FK -> batches.id ON DELETE RESTRICT` | Lô hàng được kiểm định |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | Kho thực hiện kiểm định |
| `bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE RESTRICT` | Bin nơi lô đang nằm (`STAGING`/`QUARANTINE`) |
| `reference_type` | `VARCHAR(32)` | `NOT NULL` | — | `CHECK (reference_type IN ('INBOUND','TRANSFER','PERIODIC','COMPLAINT'))` | Nguồn phát sinh kiểm tra |
| `reference_id` | `UUID` | `NULL` | `NULL` | — | ID chứng từ gốc (nếu có) |
| `inspected_qty` | `NUMERIC(14,3)` | `NOT NULL` | — | `CHECK (inspected_qty > 0)` | Tổng số lượng mẫu/lô kiểm tra |
| `passed_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (passed_qty >= 0)` | Số lượng đạt chuẩn |
| `failed_qty` | `NUMERIC(14,3)` | `NOT NULL` | `0` | `CHECK (failed_qty >= 0)` | Số lượng không đạt |
| `result` | `VARCHAR(24)` | `NOT NULL` | `'PENDING'` | `CHECK (result IN ('PENDING','PASS','FAIL','CONDITIONAL_PASS'))` | Kết luận kiểm định |
| `checklist_json` | `JSONB` | `NOT NULL` | `'{}'::jsonb` | — | Chi tiết các tiêu chí kiểm tra QC |
| `notes` | `TEXT` | `NULL` | `NULL` | — | Ghi chú chuyên môn QC |
| `inspector_id` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Kiểm định viên thực hiện (Maker) |
| `overridden_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE RESTRICT` | Quản lý ghi đè kết quả (Checker) |
| `override_reason` | `TEXT` | `NULL` | `NULL` | — | Lý do ghi đè bắt buộc (>= 10 ký tự khi override) |
| `overridden_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm ghi đè |
| `inspected_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm kết luận kiểm định |

- **Ràng buộc bảng:** `CHECK (result = 'PENDING' OR (passed_qty + failed_qty = inspected_qty))`.
- **Chỉ mục:** `ix_qc_batch_result (batch_id, result)`, `ix_qc_wh_status (warehouse_id, result, inspected_at DESC)`, `ix_qc_checklist_gin USING GIN (checklist_json)`.
- **Quy tắc Nghiệp vụ Ghi đè ngược (*Reverse Override*):** Khi quản lý thực hiện ghi đè ngược từ `PASS` sang `FAIL` hoặc `CONDITIONAL_PASS` đối với lô hàng đã Putaway lên kệ lưu trữ, giao dịch khóa các dòng `inventory_stocks` liên quan (`BR-02`), chuyển phần số lượng bị ảnh hưởng (nếu chưa giữ chỗ/xuất) sang `qty_quarantined`, cập nhật trạng thái `batches`, ghi sự kiện `QC_OVERRIDDEN` vào `batch_events` và phát cảnh báo cách ly (`QC_FAIL`/`QUARANTINE`) tới `MOD-16`.

---

### Nhóm E: Tối ưu Thông minh, Cảnh báo, Kiểm toán & Cấu hình (*Intelligence, Alerts, Audit & Config* — 6 bảng)

#### 31. `alerts`
- **Mục đích nghiệp vụ:** Trung tâm cảnh báo sự kiện vận hành (`MOD-16`), hỗ trợ chống trùng lặp cảnh báo theo bộ khóa tự nhiên (`BR-18`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh cảnh báo |
| `alert_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã cảnh báo (VD: `ALT-202611-001`) |
| `alert_type` | `VARCHAR(40)` | `NOT NULL` | — | — | Loại cảnh báo (`LOW_STOCK`, `EXPIRING_SOON`, `EXPIRED`, `QC_FAIL`, `RECALL`, `CAPACITY_OVERLOAD`, `SHORT_PICK`, `TRANSFER_VARIANCE`) |
| `severity` | `VARCHAR(16)` | `NOT NULL` | — | `CHECK (severity IN ('INFO','WARNING','HIGH','CRITICAL'))` | Mức độ khẩn cấp |
| `warehouse_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouses.id ON DELETE CASCADE` | Kho liên quan |
| `bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE CASCADE` | Bin liên quan |
| `product_id` | `UUID` | `NULL` | `NULL` | `FK -> products.id ON DELETE CASCADE` | Sản phẩm liên quan |
| `batch_id` | `UUID` | `NULL` | `NULL` | `FK -> batches.id ON DELETE CASCADE` | Lô hàng liên quan |
| `title` | `VARCHAR(200)` | `NOT NULL` | — | — | Tiêu đề ngắn gọn |
| `message` | `TEXT` | `NOT NULL` | — | — | Nội dung chi tiết |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'OPEN'` | `CHECK (status IN ('OPEN','ACKNOWLEDGED','RESOLVED','DISMISSED'))` | Trạng thái xử lý |
| `target_role_code` | `VARCHAR(50)` | `NULL` | `NULL` | — | Nhóm vai trò nhận ưu tiên qua WS |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm phát sinh |
| `resolved_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm giải quyết dứt điểm |

- **Chỉ mục:** `ix_alerts_active_dedup (alert_type, warehouse_id, bin_id, product_id, batch_id) WHERE status IN ('OPEN', 'ACKNOWLEDGED')` (Partial Index), `ix_alerts_severity_status (severity, status, created_at DESC)`.

#### 32. `alert_deliveries`
- **Mục đích nghiệp vụ:** Bảng liên kết `N–N` theo dõi trạng thái đọc và xác nhận riêng lẻ của từng người dùng đối với mỗi cảnh báo (`MOD-16`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `alert_id` | `UUID` | `NOT NULL` | — | `PK (alert_id, user_id)`, `FK -> alerts.id ON DELETE CASCADE` | Khóa ngoại cảnh báo |
| `user_id` | `UUID` | `NOT NULL` | — | `PK (alert_id, user_id)`, `FK -> users.id ON DELETE CASCADE` | Người nhận cảnh báo |
| `is_read` | `BOOLEAN` | `NOT NULL` | `FALSE` | — | Cờ đã xem |
| `read_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm mở xem |
| `acknowledged_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm nhân viên xác nhận tiếp nhận |

#### 33. `optimization_runs`
- **Mục đích nghiệp vụ:** Lưu lịch sử các lần chạy mô phỏng 4 thuật toán tối ưu hóa thông minh (`MOD-14`, `BR-19`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh lượt chạy |
| `run_code` | `VARCHAR(40)` | `NOT NULL` | — | `UNIQUE` | Mã lượt chạy (VD: `OPT-SLOT-001`) |
| `warehouse_id` | `UUID` | `NOT NULL` | — | `FK -> warehouses.id ON DELETE RESTRICT` | Kho mục tiêu tối ưu |
| `algorithm_type` | `VARCHAR(32)` | `NOT NULL` | — | `CHECK (algorithm_type IN ('SLOTTING','FEFO_ROUTING','SPACE_REBALANCE','ANOMALY_RISK'))` | 1 trong 4 thuật toán chuẩn |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'RUNNING'` | `CHECK (status IN ('RUNNING','COMPLETED','FAILED','APPLIED'))` | Trạng thái xử lý |
| `input_params` | `JSONB` | `NOT NULL` | `'{}'::jsonb` | — | Tham số đầu vào của thuật toán |
| `summary_metrics` | `JSONB` | `NOT NULL` | `'{}'::jsonb` | — | Các chỉ số tổng hợp đầu ra (`distance_saved_pct`, `rack_load_stddev_after`, v.v.) |
| `triggered_by` | `UUID` | `NOT NULL` | — | `FK -> users.id ON DELETE RESTRICT` | Người kích hoạt mô phỏng |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm bắt đầu |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Thời điểm hoàn thành |

- **Chỉ mục:** `ix_opt_runs_wh_algo (warehouse_id, algorithm_type, started_at DESC)`, `ix_opt_runs_params_gin USING GIN (input_params)`.

#### 34. `optimization_recommendations`
- **Mục đích nghiệp vụ:** Lưu chi tiết từng đề xuất di chuyển kệ, lộ trình hoặc cảnh báo rủi ro được sinh ra bởi `optimization_runs`, và liên kết tới `applied_transfer_id` khi được áp dụng an toàn (`BR-19`).

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh đề xuất |
| `run_id` | `UUID` | `NOT NULL` | — | `FK -> optimization_runs.id ON DELETE CASCADE` | Thuộc lượt chạy tối ưu |
| `recommendation_type` | `VARCHAR(32)` | `NOT NULL` | — | — | Loại đề xuất (`SLOTTING_MOVE`, `PICK_STEP`, `REBALANCE_MOVE`, `RISK_ALERT`) |
| `product_id` | `UUID` | `NULL` | `NULL` | `FK -> products.id ON DELETE SET NULL` | Sản phẩm liên quan |
| `batch_id` | `UUID` | `NULL` | `NULL` | `FK -> batches.id ON DELETE SET NULL` | Lô hàng liên quan |
| `from_bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE SET NULL` | Bin nguồn |
| `to_bin_id` | `UUID` | `NULL` | `NULL` | `FK -> warehouse_bins.id ON DELETE SET NULL` | Bin đích |
| `quantity` | `NUMERIC(14,3)` | `NULL` | `NULL` | `CHECK (quantity IS NULL OR quantity > 0)` | Số lượng đề xuất chuyển |
| `score_delta` | `NUMERIC(12,4)` | `NOT NULL` | `0` | — | Mức cải thiện điểm/quãng đường/rủi ro |
| `rationale` | `TEXT` | `NOT NULL` | — | — | Giải thích lý do toán học dễ hiểu |
| `payload` | `JSONB` | `NOT NULL` | `'{}'::jsonb` | — | Dữ liệu chi tiết bổ sung (tọa độ, rủi ro) |
| `approval_status` | `VARCHAR(20)` | `NOT NULL` | `'PENDING'` | `CHECK (approval_status IN ('PENDING','APPROVED','REJECTED','APPLIED'))` | Trạng thái duyệt đề xuất |
| `applied_transfer_id` | `UUID` | `NULL` | `NULL` | `FK -> stock_transfers.id ON DELETE SET NULL` | Lệnh điều chuyển `REBALANCE` sinh ra khi Apply |

- **Chỉ mục:** `ix_opt_recs_run (run_id, approval_status)`, `ix_opt_recs_payload_gin USING GIN (payload)`.

#### 35. `audit_logs` *(APPEND-ONLY)*
- **Mục đích nghiệp vụ:** Nhật ký kiểm toán hệ thống bất biến (`MOD-18`, `BR-04`), lưu snapshot JSON trước/sau cho mọi thao tác nhạy cảm và thay đổi dữ liệu. **Bị chặn `UPDATE`/`DELETE` bằng Trigger PostgreSQL.**

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PK` | Định danh log |
| `sequence_no` | `BIGINT` | `NOT NULL` | `GENERATED ALWAYS AS IDENTITY` | `UNIQUE` | Số thứ tự tăng tuyệt đối |
| `actor_id` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE SET NULL` | Người thực hiện (`NULL` nếu system job) |
| `actor_role` | `VARCHAR(50)` | `NOT NULL` | — | — | Vai trò tại thời điểm thực hiện |
| `action` | `VARCHAR(64)` | `NOT NULL` | — | — | Hành động (`CREATE`, `UPDATE`, `DELETE`, `APPROVE`, `REJECT`, `QC_OVERRIDE`, `RECALL_INITIATE`, `RECALL_APPROVE`, `EMERGENCY_SELF_APPROVE`, `EXPORT`, `ROLE_ASSIGN`) |
| `entity_type` | `VARCHAR(64)` | `NOT NULL` | — | — | Tên thực thể tác động (`inbound_orders`, `inventory_stocks`, `users`, `system_settings`...) |
| `entity_id` | `VARCHAR(64)` | `NOT NULL` | — | — | ID/Key của thực thể |
| `old_values` | `JSONB` | `NULL` | `NULL` | — | Ảnh chụp giá trị trước thay đổi |
| `new_values` | `JSONB` | `NULL` | `NULL` | — | Ảnh chụp giá trị sau thay đổi |
| `ip_address` | `VARCHAR(45)` | `NULL` | `NULL` | — | Địa chỉ IP client (IPv4/IPv6) |
| `request_id` | `VARCHAR(64)` | `NULL` | `NULL` | — | Mã truy vết HTTP Request |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm ghi nhận (UTC) |

- **Chỉ mục:** `ix_audit_logs_entity (entity_type, entity_id, sequence_no DESC)`, `ix_audit_logs_actor_time (actor_id, created_at DESC)`, `ix_audit_logs_req (request_id)`, `ix_audit_logs_old_gin USING GIN (old_values)`, `ix_audit_logs_new_gin USING GIN (new_values)`.

#### 36. `system_settings`
- **Mục đích nghiệp vụ:** Bảng cấu hình tham số hệ thống dạng Key–Value `JSONB` (`MOD-18`), tách bạch nhóm tham số thường (`is_sensitive = false`) và tham số bảo mật nhạy cảm (`is_sensitive = true`) phục vụ phân quyền đọc trên `GET /api/v1/settings`.

| Tên cột | Kiểu dữ liệu PostgreSQL | Null | Mặc định | Ràng buộc | Mô tả |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `key` | `VARCHAR(100)` | `NOT NULL` | — | `PK` | Tên khóa cấu hình (VD: `enforce_maker_checker`, `inbound_over_tolerance_pct`, `expiry_warning_days`) |
| `value` | `JSONB` | `NOT NULL` | — | — | Giá trị cấu hình (boolean, number, string, object) |
| `category` | `VARCHAR(40)` | `NOT NULL` | — | — | Phân nhóm (`SECURITY`, `INVENTORY`, `INBOUND`, `OUTBOUND`, `UI_FORMAT`, `ALERTING`) |
| `description` | `TEXT` | `NULL` | `NULL` | — | Giải thích ý nghĩa cấu hình |
| `is_sensitive` | `BOOLEAN` | `NOT NULL` | `FALSE` | — | `TRUE` chỉ `SUPER_ADMIN` được đọc/sửa; `FALSE` cho phép Manager/Controller/Auditor đọc |
| `updated_by` | `UUID` | `NULL` | `NULL` | `FK -> users.id ON DELETE SET NULL` | Quản trị viên cập nhật gần nhất |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Thời điểm cập nhật |

- **Chỉ mục:** `ix_system_settings_cat_sens (category, is_sensitive)`.

---

## 3. Tiến hóa Lược đồ qua Các Alembic Revisions (`20261202_01` → `20261209_06`)

Tại revision hiện hành **`20261209_06`**, cơ sở dữ liệu gồm **65 bảng thuộc schema `public`** và **11 bảng thuộc schema `analytics`**, được kiểm chứng tự động bởi `backend/tests/test_database_schema_and_relationships.py`:

| Revision | Nội dung Thay đổi Chính | Nhóm & Số bảng Sau Migration |
| :--- | :--- | :--- |
| `20261202_01` | Khởi tạo 36 bảng lõi (Nhóm A–E) + PL/pgSQL triggers bất biến & đồng bộ | `36` bảng `public` |
| `20261205_02` | Hardening M0: bổ sung `idempotency_keys`, `rate_limit_buckets` (`UNLOGGED`), `family_id`/`replaced_by_id` trên `refresh_tokens`, `TRUNCATE` triggers | `38` bảng `public` |
| `20261206_03` | Floor Operations M1: `scan_verifications` (append-only), `cycle_count_plans`, `cycle_count_sessions`, `cycle_count_lines` | `42` bảng `public` |
| `20261207_04` | Intelligence & Analytics M2: `product_warehouse_policies`, `demand_forecasts`, `job_runs` (`public`) + 11 bảng `analytics.*` (`dim_date`, `etl_watermarks`, `fact_*`, `mart_*`, `data_quality_results`) | `45` `public` + `11` `analytics` |
| `20261208_05` | Procurement & Workflow Automation M3: 7 bảng Procurement (`supplier_products`, `purchase_requisitions*`, `purchase_orders*`, `supplier_scorecards`, `replenishment_suggestions`) + 9 bảng Workflow/SLA (`approval_rules/requests/steps`, `operational_exceptions`, `sla_policies/instances`, `notification_outbox`, `scheduled_reports/runs`) | `61` bảng `public` + `11` `analytics` |
| `20261209_06` | **Auth, Sessions, Recovery & Scope:** mở rộng `users` (`must_change_password`, `password_changed_at`) và `refresh_tokens` (`session_id`, `remember_me`), tạo mới `user_sessions`, `password_reset_tokens`, `password_history`, `user_warehouses` | **`65` bảng `public` + `11` bảng `analytics`** |
