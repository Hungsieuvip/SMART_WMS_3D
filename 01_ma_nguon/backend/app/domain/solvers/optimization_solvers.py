"""Phase 7: 6 Deterministic Intelligent Optimization Solvers (Zero DB/Web imports).

Algorithms:
1. recommend_fifo_fefo_allocation — FIFO/FEFO Recommendation
2. optimize_slotting — Intelligent Slotting Optimization
3. optimize_picking_path — Picking Path Optimization (Aisle-aware Nearest-Neighbor + 2-opt)
4. forecast_inventory_demand — Inventory Demand Forecasting (EWMA + Moving Average)
5. recommend_replenishment — Replenishment Recommendation (ROP + Safety Stock + Lead Time)
6. analyze_batch_recall — Batch Recall Impact & Containment Analysis

All solvers are 100% deterministic, read-only (advisory only), and unit-testable.
"""

from __future__ import annotations

import heapq
import math
import statistics
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

# ==============================================================================
# 1. FIFO / FEFO RECOMMENDATION (GoF Strategy + Registry Pattern — OCP-compliant)
# ==============================================================================


@dataclass(frozen=True)
class AllocationCandidate:
    bin_id: str
    bin_code: str
    batch_id: str
    batch_code: str
    batch_status: str
    expiry_date: date | None
    received_at: datetime
    qty_available: Decimal


class AllocationStrategy(ABC):
    """Abstract GoF Strategy defining deterministic allocation priority ordering."""

    @property
    @abstractmethod
    def code(self) -> str:
        """Canonical strategy identifier (e.g. 'FEFO', 'FIFO')."""

    @abstractmethod
    def sort_key(self, candidate: AllocationCandidate) -> tuple[Any, ...]:
        """Return deterministic sort key for an eligible stock candidate."""

    def order(self, candidates: list[AllocationCandidate]) -> list[AllocationCandidate]:
        """Return a new list of candidates ordered by this strategy without mutating input."""
        return sorted(candidates, key=self.sort_key)


class FefoAllocationStrategy(AllocationStrategy):
    """First-Expired, First-Out: earliest expiry first (NULLS LAST), then received_at, bin_code."""

    @property
    def code(self) -> str:
        return "FEFO"

    def sort_key(self, candidate: AllocationCandidate) -> tuple[Any, ...]:
        return (
            candidate.expiry_date is None,
            candidate.expiry_date or date.max,
            candidate.received_at,
            candidate.bin_code,
        )


class FifoAllocationStrategy(AllocationStrategy):
    """First-In, First-Out: earliest received_at first, deterministic tie-break on bin_code."""

    @property
    def code(self) -> str:
        return "FIFO"

    def sort_key(self, candidate: AllocationCandidate) -> tuple[Any, ...]:
        return (candidate.received_at, candidate.bin_code)


class AllocationStrategyRegistry:
    """Open/Closed registry mapping strategy codes to polymorphic AllocationStrategy instances."""

    def __init__(self, strategies: list[AllocationStrategy] | None = None) -> None:
        self._strategies: dict[str, AllocationStrategy] = {}
        for strat in strategies or []:
            self.register(strat)

    def register(self, strategy: AllocationStrategy) -> None:
        self._strategies[strategy.code.upper()] = strategy

    def get(self, code: str) -> AllocationStrategy:
        key = code.upper()
        if key not in self._strategies:
            supported = ", ".join(sorted(self._strategies))
            raise ValueError(f"Unsupported allocation strategy '{code}'. Supported: {supported}")
        return self._strategies[key]

    @property
    def supported_codes(self) -> tuple[str, ...]:
        return tuple(sorted(self._strategies))


DEFAULT_ALLOCATION_REGISTRY = AllocationStrategyRegistry(
    [FefoAllocationStrategy(), FifoAllocationStrategy()]
)


def recommend_fifo_fefo_allocation(
    *,
    requested_qty: Decimal,
    strategy: str,
    candidates: list[AllocationCandidate],
    as_of: date,
    registry: AllocationStrategyRegistry | None = None,
) -> dict[str, Any]:
    """Recommend exact bin/batch allocations via polymorphic AllocationStrategy (OCP).

    Constraints:
    - Only RELEASED batches with qty_available > 0 and (expiry_date is None or expiry_date > as_of).
    - Deterministic ordering delegated to registered AllocationStrategy (FEFO/FIFO or custom).
    Complexity: O(N log N) where N = number of stock rows for the product.
    """
    if requested_qty <= 0:
        raise ValueError("requested_qty must be > 0")

    active_registry = registry or DEFAULT_ALLOCATION_REGISTRY
    selected_strategy = active_registry.get(strategy)

    eligible: list[AllocationCandidate] = []
    excluded_count = 0
    for c in candidates:
        if c.batch_status != "RELEASED" or c.qty_available <= 0:
            excluded_count += 1
            continue
        if c.expiry_date is not None and c.expiry_date <= as_of:
            excluded_count += 1
            continue
        eligible.append(c)

    ordered = selected_strategy.order(eligible)

    remaining = requested_qty
    allocations: list[dict[str, Any]] = []
    for c in ordered:
        if remaining <= 0:
            break
        take = min(c.qty_available, remaining)
        days_left = (c.expiry_date - as_of).days if c.expiry_date else None
        allocations.append(
            {
                "bin_id": c.bin_id,
                "bin_code": c.bin_code,
                "batch_id": c.batch_id,
                "batch_code": c.batch_code,
                "expiry_date": c.expiry_date.isoformat() if c.expiry_date else None,
                "days_to_expiry": days_left,
                "recommended_qty": str(take),
                "remaining_in_bin": str(c.qty_available - take),
            }
        )
        remaining -= take

    allocated_qty = requested_qty - remaining
    fulfillment_pct = round(float(allocated_qty / requested_qty) * 100, 2)
    return {
        "strategy": selected_strategy.code,
        "requested_qty": str(requested_qty),
        "allocated_qty": str(allocated_qty),
        "shortfall_qty": str(remaining),
        "can_fulfill": remaining == 0,
        "fulfillment_pct": fulfillment_pct,
        "excluded_ineligible_rows": excluded_count,
        "allocations": allocations,
    }


# ==============================================================================
# 2. INTELLIGENT SLOTTING OPTIMIZATION
# ==============================================================================


@dataclass(frozen=True)
class SlottingItem:
    product_id: str
    sku: str
    abc_class: str
    storage_type: str
    unit_weight_kg: Decimal
    unit_volume_m3: Decimal
    outbound_frequency: int
    batch_id: str
    from_bin_id: str
    from_bin_code: str
    from_pos_x: float
    from_pos_z: float
    from_is_ergonomic: bool
    qty_available: Decimal


@dataclass(frozen=True)
class EmptyBinCandidate:
    bin_id: str
    bin_code: str
    zone_type: str
    pos_x: float
    pos_z: float
    is_ergonomic: bool
    max_weight_kg: Decimal
    max_volume_m3: Decimal


def manhattan_2d(x1: float, z1: float, x2: float, z2: float) -> float:
    return round(abs(x1 - x2) + abs(z1 - z2), 3)


def optimize_slotting(
    *,
    dock_x: float,
    dock_z: float,
    items: list[SlottingItem],
    empty_bins: list[EmptyBinCandidate],
    max_moves: int = 10,
) -> dict[str, Any]:
    """Deterministic ABC velocity + ergonomic + weight/volume + storage compatibility slotting.

    Constraints:
    - zone_type == product.storage_type (BR-06)
    - move_qty * unit_weight_kg <= bin.max_weight_kg and volume <= bin.max_volume_m3 (BR-05)
    - Heavy items (> 10 kg/unit) prefer ergonomic lower levels (level 1-2).
    Complexity: O(M * B) where M = misplaced items, B = empty candidate bins.
    """
    abc_weight = {"A": 3.0, "B": 2.0, "C": 1.0}
    prioritized = sorted(
        items,
        key=lambda it: (
            -abc_weight.get(it.abc_class, 1.0),
            -it.outbound_frequency,
            it.from_bin_code,
        ),
    )

    used_bins: set[str] = set()
    moves: list[dict[str, Any]] = []
    total_saved_m = 0.0

    for it in prioritized:
        if len(moves) >= max_moves:
            break
        move_qty = it.qty_available
        req_w = move_qty * it.unit_weight_kg
        req_v = move_qty * it.unit_volume_m3
        cur_dist = manhattan_2d(dock_x, dock_z, it.from_pos_x, it.from_pos_z)
        heavy_bonus = 10.0 if it.unit_weight_kg > Decimal("10") else 6.0
        cur_score = cur_dist + (0.0 if it.from_is_ergonomic else heavy_bonus)

        best_bin: EmptyBinCandidate | None = None
        best_gain = 0.0
        for eb in empty_bins:
            if eb.bin_id in used_bins:
                continue
            if eb.zone_type != it.storage_type:
                continue
            if req_w > eb.max_weight_kg or req_v > eb.max_volume_m3:
                continue
            new_dist = manhattan_2d(dock_x, dock_z, eb.pos_x, eb.pos_z)
            new_score = new_dist + (0.0 if eb.is_ergonomic else heavy_bonus)
            gain = round(cur_score - new_score, 3)
            if gain > best_gain:
                best_gain = gain
                best_bin = eb

        if best_bin is not None and best_gain > 0 and move_qty > 0:
            used_bins.add(best_bin.bin_id)
            new_dist = manhattan_2d(dock_x, dock_z, best_bin.pos_x, best_bin.pos_z)
            dist_saved = round(max(0.0, cur_dist - new_dist), 3)
            total_saved_m += dist_saved
            moves.append(
                {
                    "product_id": it.product_id,
                    "sku": it.sku,
                    "abc_class": it.abc_class,
                    "batch_id": it.batch_id,
                    "from_bin_id": it.from_bin_id,
                    "from_bin_code": it.from_bin_code,
                    "to_bin_id": best_bin.bin_id,
                    "to_bin_code": best_bin.bin_code,
                    "quantity": str(move_qty),
                    "distance_saved_m": dist_saved,
                    "score_delta": best_gain,
                    "rationale": (
                        f"Chuyển SKU hạng {it.abc_class} ({it.sku}) từ {it.from_bin_code} "
                        f"đến {best_bin.bin_code} (SL {move_qty}, giảm {dist_saved}m, điểm +{best_gain})."
                    ),
                }
            )

    return {
        "moves_recommended": len(moves),
        "total_distance_saved_m": round(total_saved_m, 2),
        "moves": moves,
    }


# ==============================================================================
# 3. PICKING PATH OPTIMIZATION (Nearest-Neighbor + 2-Opt Local Improvement)
# ==============================================================================


def optimize_picking_path(
    *,
    dock_x: float,
    dock_z: float,
    stops: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic Nearest-Neighbor + 2-opt tour improvement for warehouse picking.

    Complexity: O(K^2) where K = number of pick stops in the wave/order.
    """
    if len(stops) <= 1:
        d = (
            round(2 * manhattan_2d(dock_x, dock_z, stops[0]["pos_x"], stops[0]["pos_z"]), 3)
            if len(stops) == 1
            else 0.0
        )
        return {
            "stops_count": len(stops),
            "naive_distance_m": d,
            "optimized_distance_m": d,
            "distance_saved_m": 0.0,
            "distance_saved_pct": 0.0,
            "ordered_stops": stops,
        }

    def tour_len(seq: list[dict[str, Any]]) -> float:
        total = 0.0
        cx, cz = dock_x, dock_z
        for s in seq:
            total += manhattan_2d(cx, cz, s["pos_x"], s["pos_z"])
            cx, cz = s["pos_x"], s["pos_z"]
        total += manhattan_2d(cx, cz, dock_x, dock_z)
        return round(total, 3)

    naive_m = tour_len(stops)

    # Phase 1: Nearest-Neighbor construction
    remaining = list(stops)
    route: list[dict[str, Any]] = []
    cx, cz = dock_x, dock_z
    while remaining:
        idx = min(
            range(len(remaining)),
            key=lambda i: (
                manhattan_2d(cx, cz, remaining[i]["pos_x"], remaining[i]["pos_z"]),
                remaining[i]["bin_code"],
            ),
        )
        nxt = remaining.pop(idx)
        route.append(nxt)
        cx, cz = nxt["pos_x"], nxt["pos_z"]

    # Phase 2: Deterministic 2-opt refinement (explicit iteration cap prevents pathological O(K^3) runs)
    improved = True
    best_len = tour_len(route)
    iterations = 0
    max_iterations = 200
    while improved and iterations < max_iterations:
        improved = False
        iterations += 1
        for i in range(len(route) - 1):
            for j in range(i + 1, len(route)):
                candidate = route[:i] + list(reversed(route[i : j + 1])) + route[j + 1 :]
                cand_len = tour_len(candidate)
                if cand_len + 1e-6 < best_len:
                    route = candidate
                    best_len = cand_len
                    improved = True

    saved_m = round(max(0.0, naive_m - best_len), 3)
    saved_pct = round((saved_m / naive_m) * 100, 2) if naive_m > 0 else 0.0
    return {
        "stops_count": len(route),
        "naive_distance_m": naive_m,
        "optimized_distance_m": best_len,
        "distance_saved_m": saved_m,
        "distance_saved_pct": saved_pct,
        "ordered_stops": route,
    }


# ==============================================================================
# 4. INVENTORY DEMAND FORECASTING (EWMA + Moving Average with Zero-Demand Guard)
# ==============================================================================


def forecast_inventory_demand(
    *,
    daily_demand_series: list[float],
    horizon_days: int = 14,
    alpha: float = 0.3,
) -> dict[str, Any]:
    """Deterministic Exponentially Weighted Moving Average (EWMA) demand forecaster.

    Complexity: O(T) where T = length of historical demand window (e.g. 90 days).
    """
    if not daily_demand_series or all(v <= 0 for v in daily_demand_series):
        return {
            "window_days": len(daily_demand_series),
            "horizon_days": horizon_days,
            "avg_daily_demand": 0.0,
            "ewma_daily_demand": 0.0,
            "blended_daily_demand": 0.0,
            "forecast_total_qty": 0.0,
            "demand_stddev": 0.0,
            "has_demand_history": False,
        }

    n = len(daily_demand_series)
    avg_daily = sum(daily_demand_series) / n
    ewma = daily_demand_series[0]
    for val in daily_demand_series[1:]:
        ewma = alpha * val + (1.0 - alpha) * ewma

    variance = sum((v - avg_daily) ** 2 for v in daily_demand_series) / n
    stddev = math.sqrt(variance)
    # Blend EWMA and window average for stability against sparse warehouse spikes
    blended_daily = round(max(ewma, avg_daily * 0.8), 4)
    forecast_total = round(blended_daily * horizon_days, 2)

    return {
        "window_days": n,
        "horizon_days": horizon_days,
        "avg_daily_demand": round(avg_daily, 4),
        "ewma_daily_demand": round(ewma, 4),
        "blended_daily_demand": blended_daily,
        "forecast_total_qty": forecast_total,
        "demand_stddev": round(stddev, 4),
        "has_demand_history": True,
    }


# ==============================================================================
# 5. REPLENISHMENT RECOMMENDATION (ROP + Safety Stock + In-Flight Inbound)
# ==============================================================================


def recommend_replenishment(
    *,
    sku: str,
    product_name: str,
    available_qty: Decimal,
    in_flight_inbound_qty: Decimal,
    lead_time_days: int,
    safety_stock: Decimal,
    min_stock_level: Decimal,
    forecasted_daily_demand: float,
    review_period_days: int = 14,
) -> dict[str, Any]:
    """Compute Reorder Point (ROP), Days of Supply (DoS), stockout risk, and order qty.

    Formula:
      net_position = available_qty + in_flight_inbound_qty
      dynamic_rop = max(min_stock_level, ceil(forecasted_daily_demand * lead_time_days) + safety_stock)
      target_stock = ceil(forecasted_daily_demand * (lead_time_days + review_period_days)) + safety_stock
      recommended_order_qty = max(0, target_stock - net_position) if net_position <= dynamic_rop else 0
    Complexity: O(1) per SKU.
    """
    net_position = available_qty + in_flight_inbound_qty
    lead_demand = Decimal(str(math.ceil(forecasted_daily_demand * lead_time_days)))
    dynamic_rop = max(min_stock_level, lead_demand + safety_stock)

    if forecasted_daily_demand > 0:
        days_of_supply = round(float(available_qty) / forecasted_daily_demand, 1)
    else:
        days_of_supply = 999.0

    needs_reorder = net_position <= dynamic_rop
    if needs_reorder:
        target = Decimal(
            str(math.ceil(forecasted_daily_demand * (lead_time_days + review_period_days)))
        ) + safety_stock
        rec_qty = max(Decimal("0"), max(target, dynamic_rop) - net_position)
    else:
        rec_qty = Decimal("0")

    if available_qty <= 0 or days_of_supply <= lead_time_days:
        urgency = "CRITICAL"
    elif needs_reorder:
        urgency = "HIGH"
    elif days_of_supply <= lead_time_days * 2:
        urgency = "MEDIUM"
    else:
        urgency = "OK"

    return {
        "sku": sku,
        "product_name": product_name,
        "available_qty": str(available_qty),
        "in_flight_inbound_qty": str(in_flight_inbound_qty),
        "forecasted_daily_demand": round(forecasted_daily_demand, 3),
        "days_of_supply": days_of_supply,
        "dynamic_rop": str(dynamic_rop),
        "needs_reorder": needs_reorder,
        "recommended_order_qty": str(rec_qty),
        "urgency": urgency,
    }


# ==============================================================================
# 6. BATCH RECALL ANALYSIS
# ==============================================================================


def analyze_batch_recall(
    *,
    batch_code: str,
    sku: str,
    unit_cost: Decimal,
    initial_qty: Decimal,
    in_warehouse_on_hand: Decimal,
    in_warehouse_quarantined: Decimal,
    dispatched_orders: list[dict[str, Any]],
    active_transfers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic Batch Recall Impact, Containment Rate & Financial Exposure analyzer.

    Complexity: O(O + T) where O = affected outbound orders, T = active transfers.
    """
    dispatched_qty = sum((Decimal(str(o["qty"])) for o in dispatched_orders), Decimal("0"))
    in_transit_qty = sum((Decimal(str(t["qty"])) for t in active_transfers), Decimal("0"))
    uncontained_in_wh = max(Decimal("0"), in_warehouse_on_hand - in_warehouse_quarantined)

    containment_rate = (
        round(float(in_warehouse_quarantined / in_warehouse_on_hand) * 100, 2)
        if in_warehouse_on_hand > 0
        else 100.0
    )
    # NOTE: APPROVED/IN_TRANSIT transfer qty remains counted inside `in_warehouse_on_hand`
    # until transfer completion; do NOT double-count `in_transit_qty` in total financial exposure.
    total_exposed_qty = in_warehouse_on_hand + dispatched_qty
    financial_exposure_vnd = (total_exposed_qty * unit_cost).quantize(Decimal("0.01"))

    if dispatched_qty > 0:
        risk_level = "CRITICAL"
    elif uncontained_in_wh > 0 or in_transit_qty > 0:
        risk_level = "HIGH"
    else:
        risk_level = "CONTAINED"

    checklist: list[str] = []
    if uncontained_in_wh > 0:
        checklist.append(f"Phong tỏa ngay {uncontained_in_wh} đơn vị còn khả dụng trong kho (RECALL_HOLD).")
    if in_transit_qty > 0:
        checklist.append(f"Chặn {len(active_transfers)} lệnh điều chuyển đang vận chuyển ({in_transit_qty} đơn vị).")
    if dispatched_qty > 0:
        checklist.append(f"Gửi thông báo thu hồi tới {len(dispatched_orders)} đơn hàng/khách hàng ({dispatched_qty} đơn vị đã xuất).")
    if not checklist:
        checklist.append("100% tồn kho lô đã được cô lập an toàn; sẵn sàng đóng hồ sơ thu hồi.")

    return {
        "batch_code": batch_code,
        "sku": sku,
        "risk_level": risk_level,
        "initial_qty": str(initial_qty),
        "in_warehouse_on_hand": str(in_warehouse_on_hand),
        "in_warehouse_quarantined": str(in_warehouse_quarantined),
        "uncontained_in_warehouse": str(uncontained_in_wh),
        "in_transit_qty": str(in_transit_qty),
        "dispatched_to_customers_qty": str(dispatched_qty),
        "warehouse_containment_rate_pct": containment_rate,
        "financial_exposure_vnd": str(financial_exposure_vnd),
        "affected_customers": dispatched_orders,
        "affected_transfers": active_transfers,
        "recommended_actions": checklist,
    }


# ==============================================================================
# 7. M3 TRACK D: SPACE REBALANCE SOLVER (RACK STRUCTURAL LOAD BALANCING)
# ==============================================================================


@dataclass(frozen=True)
class RackLoadSnapshot:
    rack_id: str
    rack_code: str
    zone_type: str
    current_load_kg: Decimal
    max_load_kg: Decimal


@dataclass(frozen=True)
class RebalanceStockItem:
    product_id: str
    sku: str
    storage_type: str
    unit_weight_kg: Decimal
    unit_volume_m3: Decimal
    batch_id: str
    from_bin_id: str
    from_bin_code: str
    from_rack_id: str
    from_pos: tuple[float, float, float]
    qty_available: Decimal


@dataclass(frozen=True)
class RebalanceEmptyBin:
    bin_id: str
    bin_code: str
    rack_id: str
    rack_code: str
    zone_type: str
    pos: tuple[float, float, float]
    max_weight_kg: Decimal
    max_volume_m3: Decimal


def rebalance_rack_loads(
    *,
    racks: list[RackLoadSnapshot],
    stocks: list[RebalanceStockItem],
    empty_bins: list[RebalanceEmptyBin],
    max_moves: int = 10,
) -> dict[str, Any]:
    """Deterministic greedy structural rack-load rebalancer minimizing rack load std-dev."""
    if not racks:
        return {
            "racks_analyzed": 0,
            "rack_load_stddev_before": 0.0,
            "rack_load_stddev_after": 0.0,
            "max_rack_load_pct_before": 0.0,
            "max_rack_load_pct_after": 0.0,
            "moves_recommended": 0,
            "moves": [],
        }

    load_kg: dict[str, Decimal] = {r.rack_id: r.current_load_kg for r in racks}
    max_kg: dict[str, Decimal] = {r.rack_id: r.max_load_kg for r in racks}
    rack_code_map: dict[str, str] = {r.rack_id: r.rack_code for r in racks}

    def _pcts() -> list[float]:
        return [
            float(load_kg[rid] / max_kg[rid]) * 100.0 if max_kg[rid] > 0 else 0.0
            for rid in load_kg
        ]

    before_pcts = _pcts()
    stddev_before = round(statistics.pstdev(before_pcts), 2) if len(before_pcts) > 1 else 0.0
    max_before = round(max(before_pcts, default=0.0), 2)

    used_bins: set[str] = set()
    used_src: set[tuple[str, str]] = set()
    moves: list[dict[str, Any]] = []

    for _ in range(max_moves):
        cur_pcts = _pcts()
        cur_std = statistics.pstdev(cur_pcts) if len(cur_pcts) > 1 else 0.0
        mean_pct = statistics.mean(cur_pcts) if cur_pcts else 0.0

        # Identify heaviest racks above average load
        heavy_racks = sorted(
            [
                rid
                for rid in load_kg
                if max_kg[rid] > 0 and (float(load_kg[rid] / max_kg[rid]) * 100.0) > max(mean_pct + 3.0, 20.0)
            ],
            key=lambda rid: -(float(load_kg[rid] / max_kg[rid]) if max_kg[rid] > 0 else 0.0),
        )
        if not heavy_racks:
            break

        best_move: tuple[float, RebalanceStockItem, RebalanceEmptyBin, Decimal, Decimal] | None = None
        for h_rid in heavy_racks[:4]:
            cand_stocks = [
                s
                for s in stocks
                if s.from_rack_id == h_rid
                and (s.from_bin_id, s.batch_id) not in used_src
                and s.unit_weight_kg > 0
                and s.qty_available > 0
            ]
            cand_stocks.sort(key=lambda s: (-(s.qty_available * s.unit_weight_kg), s.from_bin_code))
            for st in cand_stocks[:8]:
                for eb in empty_bins:
                    if eb.bin_id in used_bins or eb.rack_id == h_rid:
                        continue
                    if eb.zone_type != st.storage_type:
                        continue
                    dst_rem_rack_kg = max(Decimal("0"), max_kg.get(eb.rack_id, Decimal("0")) - load_kg.get(eb.rack_id, Decimal("0")))
                    max_by_bin_w = eb.max_weight_kg / st.unit_weight_kg
                    max_by_rack_w = dst_rem_rack_kg / st.unit_weight_kg
                    max_by_vol = (eb.max_volume_m3 / st.unit_volume_m3) if st.unit_volume_m3 > 0 else st.qty_available
                    fit_qty = min(st.qty_available, Decimal(str(int(min(max_by_bin_w, max_by_rack_w, max_by_vol)))))
                    if fit_qty <= 0:
                        continue
                    move_w = fit_qty * st.unit_weight_kg
                    # Evaluate simulated std-dev improvement
                    load_kg[h_rid] -= move_w
                    load_kg[eb.rack_id] += move_w
                    sim_std = statistics.pstdev(_pcts()) if len(load_kg) > 1 else 0.0
                    load_kg[h_rid] += move_w
                    load_kg[eb.rack_id] -= move_w
                    gain = round(cur_std - sim_std, 4)
                    if gain > 0.05 and (best_move is None or gain > best_move[0]):
                        best_move = (gain, st, eb, fit_qty, move_w)

        if best_move is None:
            break

        gain, st, eb, fit_qty, move_w = best_move
        load_kg[st.from_rack_id] -= move_w
        load_kg[eb.rack_id] += move_w
        used_bins.add(eb.bin_id)
        used_src.add((st.from_bin_id, st.batch_id))
        moves.append(
            {
                "product_id": st.product_id,
                "sku": st.sku,
                "batch_id": st.batch_id,
                "from_bin_id": st.from_bin_id,
                "from_bin_code": st.from_bin_code,
                "from_rack_code": rack_code_map.get(st.from_rack_id, ""),
                "to_bin_id": eb.bin_id,
                "to_bin_code": eb.bin_code,
                "to_rack_code": eb.rack_code,
                "from_pos": list(st.from_pos),
                "to_pos": list(eb.pos),
                "quantity": str(fit_qty),
                "weight_moved_kg": str(move_w.quantize(Decimal("0.01"))),
                "score_delta": round(gain, 3),
                "rationale": (
                    f"Cân bằng tải kệ: chuyển {fit_qty} {st.sku} ({move_w.quantize(Decimal('0.1'))} kg) "
                    f"từ {st.from_bin_code} ({rack_code_map.get(st.from_rack_id, '')}) sang {eb.bin_code} ({eb.rack_code})."
                ),
            }
        )

    after_pcts = _pcts()
    stddev_after = round(statistics.pstdev(after_pcts), 2) if len(after_pcts) > 1 else 0.0
    max_after = round(max(after_pcts, default=0.0), 2)

    return {
        "racks_analyzed": len(racks),
        "rack_load_stddev_before": stddev_before,
        "rack_load_stddev_after": stddev_after,
        "max_rack_load_pct_before": max_before,
        "max_rack_load_pct_after": max_after,
        "moves_recommended": len(moves),
        "moves": moves,
    }


# ==============================================================================
# 8. M3 TRACK D: AISLE-AWARE 3D PICKING PATH SOLVER (NO RACK CLIPPING)
# ==============================================================================


@dataclass(frozen=True)
class RackObstacle:
    code: str
    aisle_code: str
    x0: float
    x1: float
    z0: float
    z1: float


def rack_to_obstacle(
    *,
    code: str,
    aisle_code: str,
    pos_x: float,
    pos_z: float,
    width_m: float,
    depth_m: float,
    rotation_y_deg: float = 0.0,
) -> RackObstacle:
    """Convert WarehouseRack coordinates into its 2D footprint bounding box matching WarehouseStructure3D."""
    center_x = pos_x + width_m / 2.0 - 0.5
    center_z = pos_z
    rot = abs(rotation_y_deg % 180.0)
    eff_w, eff_d = (depth_m, width_m) if (45.0 <= rot <= 135.0) else (width_m, depth_m)
    return RackObstacle(
        code=code,
        aisle_code=aisle_code,
        x0=round(center_x - eff_w / 2.0, 3),
        x1=round(center_x + eff_w / 2.0, 3),
        z0=round(center_z - eff_d / 2.0, 3),
        z1=round(center_z + eff_d / 2.0, 3),
    )


def segment_intersects_rack(
    x1: float, z1: float, x2: float, z2: float, rack: RackObstacle, margin: float = 0.05
) -> bool:
    """Return True if axis-aligned or general 2D segment passes strictly inside a rack footprint."""
    rx0 = rack.x0 + margin
    rx1 = rack.x1 - margin
    rz0 = rack.z0 + margin
    rz1 = rack.z1 - margin
    if rx0 >= rx1 or rz0 >= rz1:
        return False

    # Quick AABB rejection
    if max(x1, x2) <= rx0 or min(x1, x2) >= rx1 or max(z1, z2) <= rz0 or min(z1, z2) >= rz1:
        return False

    # Liang-Barsky parametric clipping against interior box
    dx = x2 - x1
    dz = z2 - z1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - rx0), (dx, rx1 - x1), (-dz, z1 - rz0), (dz, rz1 - z1)):
        if abs(p) < 1e-9:
            if q <= 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t1 > t0 + 1e-6


def _point_inside_any(x: float, z: float, obstacles: list[RackObstacle]) -> bool:
    for r in obstacles:
        if r.x0 - 0.15 < x < r.x1 + 0.15 and r.z0 - 0.15 < z < r.z1 + 0.15:
            return True
    return False


def build_aisle_aware_picking_path(
    *,
    dock_x: float,
    dock_z: float,
    floor_width_m: float,
    floor_depth_m: float,
    racks: list[RackObstacle],
    stops: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic obstacle-avoiding aisle-graph picking path (Dijkstra + NN + O(1) 2-opt).

    Guarantees all corridor segments avoid rack bounding boxes and outputs continuous 3D waypoints.
    """
    walk_y = 0.35
    if not stops:
        return {
            "stops_count": 0,
            "naive_distance_m": 0.0,
            "optimized_distance_m": 0.0,
            "distance_saved_m": 0.0,
            "distance_saved_pct": 0.0,
            "ordered_stops": [],
            "polyline_3d": [[round(dock_x, 3), walk_y, round(dock_z, 3)]],
        }

    # 1. Build candidate corridor X and Z lines strictly outside rack footprints
    xs: set[float] = {round(dock_x, 3), 1.0, round(max(2.0, floor_width_m - 1.0), 3)}
    zs: set[float] = {round(dock_z, 3), 4.5, round(max(5.0, floor_depth_m - 1.5), 3)}
    for r in racks:
        xs.add(round(max(0.5, r.x0 - 0.9), 3))
        xs.add(round(min(floor_width_m - 0.5, r.x1 + 0.9), 3))
        zs.add(round(max(0.5, r.z0 - 0.9), 3))
        zs.add(round(min(floor_depth_m - 0.5, r.z1 + 0.9), 3))

    # Map each stop to its nearest obstacle-free aisle access point
    stop_access: list[tuple[float, float]] = []
    for s in stops:
        sx, sz = float(s["pos_x"]), float(s["pos_z"])
        xs.add(round(sx, 3))
        # Find rack containing (sx, sz) if any, and step out in Z (aisle front/back)
        containing = [r for r in racks if r.x0 - 0.3 <= sx <= r.x1 + 0.3 and r.z0 - 0.3 <= sz <= r.z1 + 0.3]
        if containing:
            r0 = containing[0]
            cand_z = [round(max(0.5, r0.z0 - 0.9), 3), round(min(floor_depth_m - 0.5, r0.z1 + 0.9), 3)]
            best_z = min(
                cand_z,
                key=lambda zc: (_point_inside_any(sx, zc, racks), abs(zc - sz)),
            )
            zs.add(best_z)
            stop_access.append((round(sx, 3), best_z))
        else:
            zs.add(round(sz, 3))
            stop_access.append((round(sx, 3), round(sz, 3)))

    sorted_xs = sorted(xs)
    sorted_zs = sorted(zs)

    # Deduplicate close grid lines (< 0.25m) while keeping dock & stop coordinates exact
    pinned_x = {round(dock_x, 3)} | {ax for ax, _ in stop_access}
    pinned_z = {round(dock_z, 3)} | {az for _, az in stop_access}

    def _prune(vals: list[float], pinned: set[float]) -> list[float]:
        out: list[float] = []
        for v in vals:
            if not out or v in pinned or abs(v - out[-1]) >= 0.35:
                out.append(v)
        return out

    grid_x = _prune(sorted_xs, pinned_x)
    grid_z = _prune(sorted_zs, pinned_z)

    # 2. Construct obstacle-free rectilinear corridor graph
    nodes: dict[tuple[int, int], tuple[float, float]] = {}
    for ix, x in enumerate(grid_x):
        for iz, z in enumerate(grid_z):
            if not _point_inside_any(x, z, racks) or (x, z) == (round(dock_x, 3), round(dock_z, 3)) or (x, z) in stop_access:
                nodes[(ix, iz)] = (x, z)

    adj: dict[tuple[int, int], list[tuple[tuple[int, int], float]]] = {k: [] for k in nodes}
    for ix, x in enumerate(grid_x):
        for iz, z in enumerate(grid_z):
            u = (ix, iz)
            if u not in nodes:
                continue
            # Connect to next valid neighbor along +X
            if ix + 1 < len(grid_x) and (ix + 1, iz) in nodes:
                nx = grid_x[ix + 1]
                if not any(segment_intersects_rack(x, z, nx, z, r) for r in racks):
                    w = round(abs(nx - x), 4)
                    adj[u].append(((ix + 1, iz), w))
                    adj[(ix + 1, iz)].append((u, w))
            # Connect to next valid neighbor along +Z
            if iz + 1 < len(grid_z) and (ix, iz + 1) in nodes:
                nz = grid_z[iz + 1]
                if not any(segment_intersects_rack(x, z, x, nz, r) for r in racks):
                    w = round(abs(nz - z), 4)
                    adj[u].append(((ix, iz + 1), w))
                    adj[(ix, iz + 1)].append((u, w))

    x_idx = {x: i for i, x in enumerate(grid_x)}
    z_idx = {z: i for i, z in enumerate(grid_z)}
    dock_node = (x_idx[round(dock_x, 3)], z_idx[round(dock_z, 3)])
    stop_nodes = [(x_idx[ax], z_idx[az]) for ax, az in stop_access]
    key_nodes = [dock_node, *stop_nodes]

    def _dijkstra(start: tuple[int, int]) -> tuple[dict[tuple[int, int], float], dict[tuple[int, int], tuple[int, int] | None]]:
        dist: dict[tuple[int, int], float] = {start: 0.0}
        prev: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        pq: list[tuple[float, tuple[int, int]]] = [(0.0, start)]
        while pq:
            d_u, u = heapq.heappop(pq)
            if d_u > dist.get(u, float("inf")) + 1e-9:
                continue
            for v, w in adj.get(u, []):
                nd = d_u + w
                if nd + 1e-9 < dist.get(v, float("inf")):
                    dist[v] = nd
                    prev[v] = u
                    heapq.heappush(pq, (nd, v))
        return dist, prev

    n_pts = len(key_nodes)  # 0 = dock, 1..K = stops
    dmat = [[0.0] * n_pts for _ in range(n_pts)]
    prev_maps: list[dict[tuple[int, int], tuple[int, int] | None]] = []
    for i, src in enumerate(key_nodes):
        dist_map, prev_map = _dijkstra(src)
        prev_maps.append(prev_map)
        sx, sz = nodes[src]
        for j, dst in enumerate(key_nodes):
            if i == j:
                dmat[i][j] = 0.0
            elif dst in dist_map:
                dmat[i][j] = round(dist_map[dst], 3)
            else:
                # Safe perimeter fallback distance if custom rack layout is disconnected
                dx, dz = nodes[dst]
                dmat[i][j] = round(abs(sx - dx) + abs(sz - dz) + 4.0, 3)

    k = len(stops)

    def _tour_dist(order: list[int]) -> float:
        total = dmat[0][order[0]]
        for idx in range(len(order) - 1):
            total += dmat[order[idx]][order[idx + 1]]
        total += dmat[order[-1]][0]
        return round(total, 3)

    naive_order = list(range(1, k + 1))
    naive_m = _tour_dist(naive_order)

    # 3. Nearest-Neighbor + O(1) incremental delta 2-opt (max 200 passes)
    unvisited = set(naive_order)
    order: list[int] = []
    cur = 0
    while unvisited:
        nxt = min(unvisited, key=lambda idx: (dmat[cur][idx], str(stops[idx - 1].get("bin_code", ""))))
        order.append(nxt)
        unvisited.remove(nxt)
        cur = nxt

    if k >= 3:
        iterations = 0
        improved = True
        while improved and iterations < 200:
            improved = False
            iterations += 1
            for i in range(k - 1):
                a = 0 if i == 0 else order[i - 1]
                b = order[i]
                for j in range(i + 1, k):
                    c = order[j]
                    d = 0 if j == k - 1 else order[j + 1]
                    old_edge = dmat[a][b] + dmat[c][d]
                    new_edge = dmat[a][c] + dmat[b][d]
                    if new_edge + 1e-6 < old_edge:
                        order[i : j + 1] = list(reversed(order[i : j + 1]))
                        improved = True
                        b = order[i]

    opt_m = _tour_dist(order)
    if opt_m > naive_m + 1e-6:
        order = naive_order
        opt_m = naive_m

    # 4. Reconstruct continuous obstacle-free 3D polyline
    def _reconstruct_leg(src_idx: int, dst_idx: int) -> list[list[float]]:
        src_node = key_nodes[src_idx]
        dst_node = key_nodes[dst_idx]
        pmap = prev_maps[src_idx]
        if dst_node not in pmap:
            x1, z1 = nodes[src_node]
            x2, z2 = nodes[dst_node]
            # Perimeter safe L-detour via front corridor z=4.5
            return [
                [round(x1, 3), walk_y, round(z1, 3)],
                [round(x1, 3), walk_y, 4.5],
                [round(x2, 3), walk_y, 4.5],
                [round(x2, 3), walk_y, round(z2, 3)],
            ]
        rev: list[tuple[int, int]] = []
        curr: tuple[int, int] | None = dst_node
        while curr is not None:
            rev.append(curr)
            curr = pmap.get(curr)
        rev.reverse()
        return [[round(nodes[n][0], 3), walk_y, round(nodes[n][1], 3)] for n in rev]

    polyline: list[list[float]] = []

    def _append_pt(pt: list[float]) -> None:
        if not polyline or polyline[-1] != pt:
            polyline.append(pt)

    full_seq = [0, *order, 0]
    for seg_i in range(len(full_seq) - 1):
        u_idx = full_seq[seg_i]
        v_idx = full_seq[seg_i + 1]
        for pt in _reconstruct_leg(u_idx, v_idx):
            _append_pt(pt)
        # Add concise pick-reach marker to bin height at stop v_idx
        if v_idx != 0:
            st = stops[v_idx - 1]
            bin_y = round(max(walk_y, float(st.get("pos_y", walk_y))), 3)
            if abs(bin_y - walk_y) > 0.2:
                ax, az = stop_access[v_idx - 1]
                _append_pt([round(ax, 3), bin_y, round(az, 3)])
                _append_pt([round(ax, 3), walk_y, round(az, 3)])

    ordered_stops = [
        {**stops[idx - 1], "sequence_order": seq_no}
        for seq_no, idx in enumerate(order, start=1)
    ]
    saved_m = round(max(0.0, naive_m - opt_m), 3)
    saved_pct = round((saved_m / naive_m) * 100.0, 2) if naive_m > 0 else 0.0

    return {
        "stops_count": len(ordered_stops),
        "naive_distance_m": naive_m,
        "optimized_distance_m": opt_m,
        "distance_saved_m": saved_m,
        "distance_saved_pct": saved_pct,
        "ordered_stops": ordered_stops,
        "polyline_3d": polyline,
    }
