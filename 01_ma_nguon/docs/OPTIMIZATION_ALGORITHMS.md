# ĐẶC TẢ & ĐÁNH GIÁ 6 THUẬT TOÁN TỐI ƯU HÓA THÔNG MINH (PHASE 7)

**Module:** `MOD-14` Intelligent Optimization (`backend/app/domain/solvers/optimization_solvers.py`)
**Nguyên tắc thiết kế:** 100% thuật toán **xác định (deterministic)**, tách biệt hoàn toàn khỏi Database/Web, **chỉ tư vấn (advisory-only)** và không tự ý sửa tồn kho nếu chưa có phê duyệt (`BR-19`).

---

## 1. FIFO / FEFO Recommendation (`recommend_fifo_fefo_allocation`)
- **Business Problem:** Chọn chính xác các cặp `(bin_id, batch_id)` và số lượng cần lấy cho một đơn xuất nhằm triệt tiêu tồn kho hết hạn (FEFO) hoặc tồn lâu ngày (FIFO), đồng thời ngăn xuất nhầm lô cách ly/hết hạn/thu hồi.
- **Input Data:** `requested_qty: Decimal`, `strategy: "FEFO" | "FIFO"`, danh sách `AllocationCandidate(bin_id, bin_code, batch_id, batch_code, batch_status, expiry_date, received_at, qty_available)`, `as_of: date`.
- **Output Data:** `allocations[]` theo thứ tự ưu tiên kèm `days_to_expiry`, `allocated_qty`, `shortfall_qty`, `can_fulfill`, `fulfillment_pct`, `excluded_ineligible_rows`.
- **Constraints:** Chỉ chấp nhận `batch_status == 'RELEASED'`, `qty_available > 0`, và `(expiry_date IS NULL OR expiry_date > as_of)` (`BR-09`, `BR-10`).
- **Algorithm:** Lọc tập ứng viên hợp lệ → sắp xếp xác định theo `(expiry_date ASC NULLS LAST, received_at ASC, bin_code ASC)` (FEFO) hoặc `(received_at ASC, bin_code ASC)` (FIFO) → duyệt tham lam phân bổ `take = min(qty_available, remaining)`.
- **Complexity:** Thời gian $O(N \log N)$, Bộ nhớ $O(N)$ với $N$ là số dòng tồn kho của SKU.
- **Evaluation Metrics:** `fulfillment_pct` (%), `excluded_ineligible_rows` (0 lỗi xuất nhầm lô hết hạn/cách ly).
- **Test Cases:** `test_unit_fifo_fefo_recommendation_strict_guards`, `test_api_recommend_allocation_fifo_fefo`.

---

## 2. Intelligent Slotting Optimization (`optimize_slotting`)
- **Business Problem:** Đề xuất di chuyển hàng bán chạy (ABC hạng `A` / tần suất xuất cao) đang nằm ở tầng cao hoặc xa cửa xuất về các ô trống tầng ngang tầm tay (*ergonomic*) gần cửa xuất để rút ngắn thời gian soạn hàng.
- **Input Data:** Tọa độ cửa xuất `(dock_x, dock_z)`, danh sách `SlottingItem` (ABC class, `storage_type`, trọng lượng/thể tích, tần suất xuất, vị trí hiện tại), danh sách `EmptyBinCandidate`, `max_moves`.
- **Output Data:** `moves_recommended`, `total_distance_saved_m`, danh sách `moves[]` kèm `score_delta` và `rationale` dễ hiểu.
- **Constraints:** `zone_type == product.storage_type` (`BR-06`), tổng trọng lượng/thể tích chuyển không vượt `max_weight_kg`/`max_volume_m3` (`BR-05`), mỗi ô đích chỉ gán tối đa 1 đề xuất.
- **Algorithm:** Xếp hạng mặt hàng theo `(-abc_weight, -outbound_frequency, from_bin_code)`; chấm điểm chi phí vị trí $C = \text{Manhattan}(\text{dock}, \text{bin}) + (0 \text{ nếu ergonomic}, 6 \text{ nếu tầng cao})$; chọn ô đích trống hợp lệ có `gain = C_cur - C_new > 0` lớn nhất.
- **Complexity:** Thời gian $O(M \cdot B)$, Bộ nhớ $O(M + B)$ với $M$ số lô ứng viên và $B$ số ô trống.
- **Evaluation Metrics:** `total_distance_saved_m` (mét giảm được mỗi lượt lấy hàng), `moves_recommended`.
- **Test Cases:** `test_unit_slotting_respects_storage_and_capacity_constraints`, `POST /api/v1/optimization/run (SLOTTING)` + `POST /apply`.

---

## 3. Picking Path Optimization (`optimize_picking_path`)
- **Business Problem:** Giảm tổng quãng đường di chuyển của nhân viên soạn hàng từ cửa xuất (`Outbound Dock`) đi qua $K$ vị trí ô kệ rồi quay về cửa xuất.
- **Input Data:** `(dock_x, dock_z)` và danh sách `stops[]` mang tọa độ `(pos_x, pos_z, bin_code)`.
- **Output Data:** `ordered_stops[]`, `naive_distance_m`, `optimized_distance_m`, `distance_saved_m`, `distance_saved_pct`.
- **Constraints:** Thăm đủ 100% các điểm dừng đúng 1 lần; khoảng cách sử dụng chuẩn Manhattan $L_1$ phù hợp lối đi vuông góc trong kho.
- **Algorithm:** Hai giai đoạn xác định: (1) Khởi tạo bằng **Nearest-Neighbor** (phá hòa theo `bin_code`); (2) Tối ưu cục bộ **2-Opt** lặp đến hội tụ để loại bỏ các đoạn cắt chéo.
- **Complexity:** Thời gian $O(K^2)$, Bộ nhớ $O(K)$ với $K$ số điểm dừng (chạy `< 2 ms` cho $K \le 50$).
- **Evaluation Metrics:** `distance_saved_m` và `distance_saved_pct` (đảm bảo `optimized_distance_m <= naive_distance_m` với mọi đầu vào).
- **Test Cases:** `test_unit_picking_path_2opt_improves_or_matches_naive`.

---

## 4. Inventory Demand Forecasting (`forecast_inventory_demand`)
- **Business Problem:** Dự báo nhu cầu xuất kho trong chân trời `horizon_days` (mặc định 14 ngày) từ chuỗi lịch sử xuất kho thực tế (`outbound_order_items` đã `DISPATCHED` trong 90 ngày).
- **Input Data:** Chuỗi nhu cầu theo ngày `daily_demand_series: list[float]`, `horizon_days: int`, hệ số làm mượt `alpha = 0.3`.
- **Output Data:** `avg_daily_demand`, `ewma_daily_demand`, `forecast_total_qty`, `demand_stddev`, `has_demand_history`.
- **Constraints:** Xử lý an toàn chuỗi rỗng hoặc toàn `0` (*Zero-Demand Guard* không chia cho 0).
- **Algorithm:** Tính trung bình trượt $\bar{d}$, độ lệch chuẩn $\sigma$, và **EWMA** $E_t = \alpha d_t + (1-\alpha) E_{t-1}$; ước lượng nhu cầu ngày pha trộn $\hat{d} = \max(E_T, 0.8 \cdot \bar{d})$ để chống nhiễu khi đơn xuất thưa.
- **Complexity:** Thời gian $O(T)$, Bộ nhớ $O(1)$ phụ trội với $T$ độ dài cửa sổ ngày.
- **Evaluation Metrics:** `demand_stddev`, `forecast_total_qty`, độ ổn định trên dữ liệu thưa.
- **Test Cases:** `test_unit_demand_forecasting_ewma_and_zero_guard`.

---

## 5. Replenishment Recommendation (`recommend_replenishment`)
- **Business Problem:** Cảnh báo sớm nguy cơ hết hàng (*Stockout*) và đề xuất chính xác số lượng cần đặt mua bổ sung cho từng SKU.
- **Input Data:** `available_qty`, `in_flight_inbound_qty` (hàng đang trên đường nhập), `lead_time_days`, `safety_stock`, `min_stock_level`, `forecasted_daily_demand`, `review_period_days`.
- **Output Data:** `days_of_supply`, `dynamic_rop`, `needs_reorder`, `recommended_order_qty`, `urgency` (`CRITICAL` / `HIGH` / `MEDIUM` / `OK`).
- **Constraints:** Tính đến cả tồn khả dụng lẫn lượng hàng đang nhập (`net_position = available + in_flight`) để tránh đặt hàng trùng lặp; `recommended_order_qty >= 0`.
- **Algorithm:**
  - $\text{ROP}_{\text{động}} = \max(\text{min\_stock\_level}, \lceil \hat{d} \cdot L \rceil + SS)$
  - Nếu $\text{net\_position} \le \text{ROP}_{\text{động}}$: đề xuất đặt $\max(0, \lceil \hat{d}(L + R) \rceil + SS - \text{net\_position})$.
- **Complexity:** $O(1)$ mỗi SKU ($O(S)$ cho toàn kho với $S$ số SKU).
- **Evaluation Metrics:** `critical_risk_count`, `skus_needing_reorder`, `days_of_supply`.
- **Test Cases:** `test_unit_replenishment_rop_and_in_flight_deduction`, `test_api_forecast_and_replenishment`.

---

## 6. Batch Recall Analysis (`analyze_batch_recall`)
- **Business Problem:** Định lượng tức thời mức độ rủi ro, tỷ lệ cô lập trong kho, danh sách khách hàng/lệnh chuyển bị ảnh hưởng và tổng thiệt hại tài chính ước tính (VND) khi cần thu hồi một lô hàng.
- **Input Data:** `batch_code`, `sku`, `unit_cost`, `initial_qty`, `in_warehouse_on_hand`, `in_warehouse_quarantined`, `dispatched_orders[]`, `active_transfers[]`.
- **Output Data:** `risk_level` (`CRITICAL`/`HIGH`/`CONTAINED`), `warehouse_containment_rate_pct`, `financial_exposure_vnd`, `uncontained_in_warehouse`, `dispatched_to_customers_qty`, `recommended_actions[]`.
- **Constraints:** Sử dụng `Decimal` chính xác tuyệt đối cho số lượng và tiền tệ VND (`quantize(0.01)`).
- **Algorithm:** Tổng hợp số lượng đã xuất, đang vận chuyển, chưa cách ly; tính `containment_rate = (quarantined / on_hand) * 100%`, `exposure = (on_hand + dispatched + in_transit) * unit_cost`, và sinh checklist hành động ưu tiên.
- **Complexity:** $O(O + T)$ với $O$ số đơn xuất và $T$ số lệnh điều chuyển liên quan lô.
- **Evaluation Metrics:** `warehouse_containment_rate_pct` (mục tiêu `100%`), `financial_exposure_vnd`.
- **Test Cases:** `test_unit_batch_recall_analysis_containment_and_exposure`, `test_api_batch_recall_analysis`.

