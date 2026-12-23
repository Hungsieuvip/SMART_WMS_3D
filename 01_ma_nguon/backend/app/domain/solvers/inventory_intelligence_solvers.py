"""Pure-Python deterministic solvers for Milestone M2 Advanced Inventory Intelligence & Demand Forecasting.

Zero database I/O, zero heavy ML dependencies:
1. ABC-XYZ 3x3 Pareto + Weekly CV Classification (with NEW_SKU & override-lock guards)
2. Inventory Aging Brackets, Dead Stock & Projected Expiry-Before-Sellout Waste
3. Demand Forecasting (EWMA, Damped Holt Linear, Croston SBA) with Rolling WAPE/Bias Backtesting
4. Statistical Safety Stock, Dynamic ROP, Clean Net Position, Turnover/DIO, Stockout & Overstock Risk
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Literal

ForecastMethod = Literal["EWMA", "HOLT_LINEAR", "CROSTON_SBA"]


# ==============================================================================
# STATISTICAL HELPERS
# ==============================================================================


def normal_quantile(p: float) -> float:
    """Compute standard normal inverse CDF z(p) using Peter Acklam's rational approximation."""
    if p <= 0.5:
        return 0.0
    if p >= 0.999999:
        return 4.753424
    # Rational approximation constants (accurate to ~1.15e-9)
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    p_high = 1.0 - 0.02425
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
    )


def winsorize_upper_iqr(values: Sequence[float], multiplier: float = 3.0) -> list[float]:
    """Winsorize extreme single-day demand spikes (> Q3 + multiplier * IQR) to stabilize stddev."""
    vals = [max(0.0, float(v)) for v in values]
    if len(vals) < 8:
        return vals
    s = sorted(vals)
    n = len(s)
    q1 = s[n // 4]
    q3 = s[(3 * n) // 4]
    iqr = q3 - q1
    if iqr <= 0.0:
        return vals
    cap = q3 + multiplier * iqr
    return [min(v, cap) for v in vals]


def _sample_stddev(values: Sequence[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    return math.sqrt(max(0.0, var))


# ==============================================================================
# 1. ABC-XYZ 3x3 CLASSIFICATION SOLVER (ENH-A.1)
# ==============================================================================


@dataclass(frozen=True)
class AbcXyzInput:
    product_id: str
    sku: str
    usage_qty_90d: Decimal
    unit_cost: Decimal
    weekly_demands: tuple[float, ...]
    history_days: int
    override_locked: bool = False
    existing_abc: str = "B"
    existing_xyz: str = "Y"


@dataclass(frozen=True)
class AbcXyzResult:
    product_id: str
    sku: str
    usage_qty_90d: Decimal
    usage_value_90d: Decimal
    cumulative_value_pct: Decimal
    weekly_demand_mean: Decimal
    weekly_demand_cv: Decimal | None
    abc_class: str
    xyz_class: str
    matrix_cell: str
    is_new_sku: bool


def classify_abc_xyz(
    items: Sequence[AbcXyzInput],
    *,
    a_threshold_pct: float = 80.0,
    b_threshold_pct: float = 95.0,
    x_cv_max: float = 0.50,
    y_cv_max: float = 1.00,
    min_history_days: int = 30,
) -> list[AbcXyzResult]:
    """Classify SKUs into 3x3 ABC-XYZ cells with NEW_SKU provisional and override-lock protection."""
    if not items:
        return []

    scored: list[tuple[AbcXyzInput, Decimal]] = []
    total_value = Decimal("0")
    for it in items:
        val = (max(Decimal("0"), it.usage_qty_90d) * max(Decimal("0"), it.unit_cost)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        scored.append((it, val))
        total_value += val

    # Deterministic descending sort by usage value, tie-breaking by SKU ascending
    scored.sort(key=lambda pair: (-pair[1], pair[0].sku))

    results: list[AbcXyzResult] = []
    cum_val = Decimal("0")
    for idx, (it, val) in enumerate(scored):
        prev_cum_pct = (cum_val / total_value * Decimal("100")) if total_value > 0 else Decimal("100")
        cum_val += val
        cum_pct = (
            (cum_val / total_value * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if total_value > 0
            else Decimal("100.00")
        )

        # Pareto ABC assignment
        if total_value <= 0 or val <= 0:
            computed_abc = "C"
        elif idx == 0 or float(prev_cum_pct) < a_threshold_pct and float(cum_pct) <= a_threshold_pct + 5.0:
            computed_abc = "A" if (idx == 0 or float(cum_pct) <= a_threshold_pct) else "B"
        elif float(cum_pct) <= b_threshold_pct:
            computed_abc = "B"
        else:
            computed_abc = "C"

        # Weekly CV for XYZ
        weeks = [max(0.0, float(w)) for w in it.weekly_demands]
        mean_w = (sum(weeks) / len(weeks)) if weeks else 0.0
        std_w = _sample_stddev(weeks) if len(weeks) >= 2 else 0.0
        cv_val: Decimal | None = None
        if mean_w > 0.0:
            cv_raw = std_w / mean_w
            cv_val = Decimal(f"{cv_raw:.4f}")
            if cv_raw <= x_cv_max:
                computed_xyz = "X"
            elif cv_raw <= y_cv_max:
                computed_xyz = "Y"
            else:
                computed_xyz = "Z"
        else:
            computed_xyz = "Z"

        is_new_sku = it.history_days < min_history_days
        if it.override_locked:
            final_abc = it.existing_abc if it.existing_abc in ("A", "B", "C") else computed_abc
            final_xyz = it.existing_xyz if it.existing_xyz in ("X", "Y", "Z") else computed_xyz
        elif is_new_sku and computed_abc == "C" and computed_xyz == "Z":
            # Prevent demoting newly launched SKUs with sparse history straight into CZ
            final_abc = it.existing_abc if it.existing_abc in ("A", "B") else "B"
            final_xyz = it.existing_xyz if it.existing_xyz in ("X", "Y") else "Y"
        else:
            final_abc = computed_abc
            final_xyz = computed_xyz

        results.append(
            AbcXyzResult(
                product_id=it.product_id,
                sku=it.sku,
                usage_qty_90d=it.usage_qty_90d.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
                usage_value_90d=val,
                cumulative_value_pct=cum_pct,
                weekly_demand_mean=Decimal(f"{mean_w:.4f}"),
                weekly_demand_cv=cv_val,
                abc_class=final_abc,
                xyz_class=final_xyz,
                matrix_cell=f"{final_abc}{final_xyz}",
                is_new_sku=is_new_sku,
            )
        )
    return results


# ==============================================================================
# 2. INVENTORY AGING, DEAD STOCK & EXPIRY-BEFORE-SELLOUT (ENH-A.2)
# ==============================================================================


@dataclass(frozen=True)
class AgingBatchInput:
    qty_on_hand: Decimal
    unit_cost: Decimal
    received_date: date
    expiry_date: date | None


@dataclass(frozen=True)
class AgingProductSummary:
    qty_0_30: Decimal
    qty_31_60: Decimal
    qty_61_90: Decimal
    qty_91_180: Decimal
    qty_180_plus: Decimal
    total_qty: Decimal
    total_value_vnd: Decimal
    max_age_days: int
    days_since_last_outbound: int | None
    status_flag: Literal["HEALTHY", "SLOW_MOVING", "DEAD_STOCK", "EXPIRY_EXCEEDS_DEMAND"]
    projected_expiry_waste_qty: Decimal
    projected_expiry_waste_vnd: Decimal


def compute_aging_and_dead_stock(
    batches: Sequence[AgingBatchInput],
    *,
    as_of_date: date,
    last_outbound_date: date | None,
    daily_demand_rate: float,
    slow_moving_days: int = 90,
    dead_stock_days: int = 180,
    min_outbound_shelf_life_days: int = 0,
) -> AgingProductSummary:
    """Bucket stock by age, detect slow/dead stock safely, and project expiry-before-sellout waste."""
    b0 = b31 = b61 = b91 = b180 = Decimal("0")
    total_qty = Decimal("0")
    total_val = Decimal("0")
    max_age = 0
    waste_qty = Decimal("0")
    waste_val = Decimal("0")
    demand_d = max(0.0, float(daily_demand_rate))

    for b in batches:
        qty = max(Decimal("0"), b.qty_on_hand)
        if qty <= 0:
            continue
        cost = max(Decimal("0"), b.unit_cost)
        age = max(0, (as_of_date - b.received_date).days)
        if age > max_age:
            max_age = age

        if age <= 30:
            b0 += qty
        elif age <= 60:
            b31 += qty
        elif age <= 90:
            b61 += qty
        elif age <= 180:
            b91 += qty
        else:
            b180 += qty

        total_qty += qty
        total_val += qty * cost

        if b.expiry_date is not None:
            days_to_exp = (b.expiry_date - as_of_date).days
            sellable_days = max(0, days_to_exp - max(0, min_outbound_shelf_life_days))
            max_consumable = Decimal(f"{demand_d * sellable_days:.3f}")
            at_risk = max(Decimal("0"), qty - max_consumable)
            if at_risk > 0:
                waste_qty += at_risk
                waste_val += at_risk * cost

    days_no_out = (as_of_date - last_outbound_date).days if last_outbound_date is not None else None
    inactive_days = days_no_out if days_no_out is not None else max_age

    # Dead stock requires BOTH stock age >= threshold AND outbound inactivity >= threshold
    status_flag: Literal["HEALTHY", "SLOW_MOVING", "DEAD_STOCK", "EXPIRY_EXCEEDS_DEMAND"] = "HEALTHY"
    if total_qty > 0:
        if max_age >= dead_stock_days and inactive_days >= dead_stock_days:
            status_flag = "DEAD_STOCK"
        elif waste_qty > 0:
            status_flag = "EXPIRY_EXCEEDS_DEMAND"
        elif max_age >= slow_moving_days and inactive_days >= slow_moving_days:
            status_flag = "SLOW_MOVING"

    return AgingProductSummary(
        qty_0_30=b0.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        qty_31_60=b31.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        qty_61_90=b61.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        qty_91_180=b91.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        qty_180_plus=b180.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        total_qty=total_qty.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        total_value_vnd=total_val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        max_age_days=max_age,
        days_since_last_outbound=days_no_out,
        status_flag=status_flag,
        projected_expiry_waste_qty=waste_qty.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        projected_expiry_waste_vnd=waste_val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
    )


# ==============================================================================
# 3. DEMAND FORECASTING: EWMA, HOLT LINEAR & CROSTON SBA + WAPE BACKTEST
# ==============================================================================


def _fit_ewma(series: Sequence[float], alpha: float = 0.30) -> float:
    if not series:
        return 0.0
    level = max(0.0, series[0])
    for v in series[1:]:
        level = alpha * max(0.0, v) + (1.0 - alpha) * level
    return max(0.0, level)


def _fit_holt_damped(
    series: Sequence[float], alpha: float = 0.30, beta: float = 0.10, phi: float = 0.90
) -> tuple[float, float]:
    """Damped Holt's linear exponential smoothing returning (level, trend)."""
    if not series:
        return 0.0, 0.0
    if len(series) == 1:
        return max(0.0, series[0]), 0.0
    level = max(0.0, series[0])
    trend = series[1] - series[0]
    for v in series[1:]:
        val = max(0.0, v)
        prev_level = level
        level = alpha * val + (1.0 - alpha) * (prev_level + phi * trend)
        trend = beta * (level - prev_level) + (1.0 - beta) * phi * trend
    return max(0.0, level), trend


def _predict_holt_daily(level: float, trend: float, horizon_days: int, phi: float = 0.90) -> float:
    if horizon_days <= 0:
        return max(0.0, level)
    total = 0.0
    damp = phi
    for _ in range(horizon_days):
        total += max(0.0, level + damp * trend)
        damp *= phi
    return total / horizon_days


def _fit_croston_sba(series: Sequence[float], alpha: float = 0.20) -> float:
    """Syntetos-Boylan Approximation (SBA) of Croston's intermittent demand forecast."""
    non_zero = [(i, v) for i, v in enumerate(series) if v > 0.0]
    if not non_zero:
        return 0.0
    if len(non_zero) == 1:
        return non_zero[0][1] / max(1, len(series))

    z_hat = non_zero[0][1]
    p_hat = float(max(1, non_zero[0][0] + 1))
    last_idx = non_zero[0][0]
    for idx, val in non_zero[1:]:
        interval = float(max(1, idx - last_idx))
        z_hat = alpha * val + (1.0 - alpha) * z_hat
        p_hat = alpha * interval + (1.0 - alpha) * p_hat
        last_idx = idx
    return max(0.0, (1.0 - alpha / 2.0) * (z_hat / max(1.0, p_hat)))


def _backtest_method(series: Sequence[float], method: ForecastMethod, holdout: int) -> tuple[float | None, float | None]:
    """Rolling 1-step holdout backtest returning (WAPE %, Bias %)."""
    n = len(series)
    if n < holdout + 4:
        return None, None
    start = n - holdout
    abs_err = 0.0
    signed_err = 0.0
    actual_sum = 0.0

    for t in range(start, n):
        hist = series[:t]
        actual = max(0.0, series[t])
        if method == "EWMA":
            pred = _fit_ewma(hist)
        elif method == "HOLT_LINEAR":
            lvl, trd = _fit_holt_damped(hist)
            pred = _predict_holt_daily(lvl, trd, 1)
        else:
            pred = _fit_croston_sba(hist)
        abs_err += abs(actual - pred)
        signed_err += pred - actual
        actual_sum += actual

    if actual_sum <= 0.0:
        return None, None
    wape = (abs_err / actual_sum) * 100.0
    bias = (signed_err / actual_sum) * 100.0
    return round(wape, 2), round(bias, 2)


@dataclass(frozen=True)
class ForecastOutput:
    method: ForecastMethod
    window_days: int
    horizon_days: int
    forecasted_daily_demand: Decimal
    forecast_total_qty: Decimal
    demand_stddev: Decimal
    backtest_wape_pct: Decimal | None
    backtest_bias_pct: Decimal | None


def forecast_demand_auto(
    daily_series: Sequence[float],
    *,
    horizon_days: int = 30,
    forced_method: ForecastMethod | None = None,
) -> ForecastOutput:
    """Auto-select best forecast method among EWMA, Damped Holt, and Croston SBA via WAPE backtest."""
    clean = [max(0.0, float(v)) for v in daily_series]
    window = max(1, len(clean))
    winsorized = winsorize_upper_iqr(clean)
    stddev = _sample_stddev(winsorized)

    if not clean or sum(clean) <= 0.0:
        method: ForecastMethod = forced_method or "EWMA"
        return ForecastOutput(
            method=method,
            window_days=window,
            horizon_days=horizon_days,
            forecasted_daily_demand=Decimal("0.0000"),
            forecast_total_qty=Decimal("0.000"),
            demand_stddev=Decimal("0.0000"),
            backtest_wape_pct=None,
            backtest_bias_pct=None,
        )

    zero_ratio = sum(1 for v in clean if v == 0.0) / len(clean)
    holdout = min(14, max(3, len(clean) // 4))

    candidates: list[ForecastMethod] = [forced_method] if forced_method else ["EWMA", "HOLT_LINEAR", "CROSTON_SBA"]
    scores: dict[ForecastMethod, tuple[float | None, float | None]] = {
        m: _backtest_method(clean, m, holdout) for m in candidates
    }

    if forced_method is not None:
        chosen = forced_method
    else:
        valid = [(m, sc[0]) for m, sc in scores.items() if sc[0] is not None]
        if valid:
            # Prefer Croston SBA for strongly intermittent demand when within 5% WAPE of best
            best_m, best_wape = min(valid, key=lambda pair: pair[1])
            croston_wape = scores["CROSTON_SBA"][0]
            if zero_ratio >= 0.40 and croston_wape is not None and best_wape is not None and croston_wape <= best_wape + 5.0:
                chosen = "CROSTON_SBA"
            else:
                chosen = best_m
        else:
            chosen = "CROSTON_SBA" if zero_ratio >= 0.40 else "EWMA"

    if chosen == "EWMA":
        daily_pred = _fit_ewma(clean)
    elif chosen == "HOLT_LINEAR":
        lvl, trd = _fit_holt_damped(clean)
        daily_pred = _predict_holt_daily(lvl, trd, horizon_days)
    else:
        daily_pred = _fit_croston_sba(clean)

    # Guard against near-zero forecast collapsing below 10% of historical mean when demand exists
    hist_mean = sum(clean) / len(clean)
    if daily_pred < hist_mean * 0.10:
        daily_pred = hist_mean * 0.10

    wape_val, bias_val = scores[chosen]
    daily_dec = Decimal(f"{daily_pred:.4f}")
    total_dec = (daily_dec * Decimal(horizon_days)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    return ForecastOutput(
        method=chosen,
        window_days=window,
        horizon_days=horizon_days,
        forecasted_daily_demand=daily_dec,
        forecast_total_qty=total_dec,
        demand_stddev=Decimal(f"{stddev:.4f}"),
        backtest_wape_pct=Decimal(f"{wape_val:.2f}") if wape_val is not None else None,
        backtest_bias_pct=Decimal(f"{bias_val:.2f}") if bias_val is not None else None,
    )


# ==============================================================================
# 4. STATISTICAL SAFETY STOCK, DYNAMIC ROP, TURNOVER, STOCKOUT & OVERSTOCK
# ==============================================================================


@dataclass(frozen=True)
class PolicyStockHealth:
    safety_stock_computed: Decimal
    effective_safety_stock: Decimal
    rop_computed: Decimal
    effective_rop: Decimal
    clean_net_position: Decimal
    days_of_supply: float
    needs_reorder: bool
    recommended_order_qty: Decimal
    stockout_risk_score: int
    stockout_urgency: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    is_overstocked: bool
    excess_qty: Decimal
    excess_value_vnd: Decimal
    overstock_reasons: tuple[str, ...]


def compute_safety_stock_rop_and_risks(
    *,
    qty_on_hand: Decimal,
    qty_available: Decimal,
    open_po_in_flight: Decimal,
    unallocated_so_backorders: Decimal,
    forecasted_daily_demand: float,
    demand_stddev: float,
    lead_time_days: int,
    lead_time_stddev_days: float,
    target_service_level: float = 0.95,
    min_stock_level: Decimal = Decimal("0"),
    max_stock_level: Decimal | None = None,
    safety_stock_override: Decimal | None = None,
    rop_override: Decimal | None = None,
    moq: Decimal = Decimal("1"),
    order_multiple: Decimal = Decimal("1"),
    unit_cost: Decimal = Decimal("0"),
    overstock_dos_threshold: float = 120.0,
    min_batch_days_to_expiry: int | None = None,
    supplier_delay_factor: float = 0.0,
) -> PolicyStockHealth:
    """Compute statistical Safety Stock, Dynamic ROP, clean Net Position, Stockout & Overstock risks."""
    d_hat = max(0.0, float(forecasted_daily_demand))
    sig_d = max(0.0, float(demand_stddev))
    lt = max(0.0, float(lead_time_days))
    sig_lt = max(0.0, float(lead_time_stddev_days))
    z = normal_quantile(float(target_service_level))

    # Statistical Safety Stock: SS = z(alpha) * sqrt(L * sigma_D^2 + D_hat^2 * sigma_L^2)
    ss_raw = z * math.sqrt(lt * (sig_d ** 2) + (d_hat ** 2) * (sig_lt ** 2))
    ss_computed = Decimal(f"{ss_raw:.3f}").quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    if max_stock_level is not None and max_stock_level > 0:
        ss_cap = (max_stock_level * Decimal("0.5")).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        ss_computed = min(ss_computed, ss_cap)

    eff_ss = safety_stock_override if safety_stock_override is not None else ss_computed

    # Dynamic Reorder Point: max(min_stock_level, ceil(D_hat * L) + SS)
    lead_demand = Decimal(math.ceil(d_hat * lt)) if (d_hat > 0 and lt > 0) else Decimal("0")
    rop_computed = max(min_stock_level, lead_demand + eff_ss).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    eff_rop = rop_override if rop_override is not None else rop_computed

    # Clean Net Inventory Position (strictly excluding QC_PENDING/PUTAWAY already in inventory_stocks!)
    net_pos = (qty_available + max(Decimal("0"), open_po_in_flight) - max(Decimal("0"), unallocated_so_backorders)).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP
    )

    dos = round(float(qty_available) / d_hat, 1) if d_hat > 0 else (999.0 if qty_available > 0 else 0.0)
    needs_reorder = net_pos < eff_rop

    rec_order = Decimal("0.000")
    if needs_reorder:
        # Target up to max_stock_level (if set and > eff_rop) else eff_rop + 30d demand
        target_stock = (
            max_stock_level
            if (max_stock_level is not None and max_stock_level > eff_rop)
            else eff_rop + Decimal(math.ceil(d_hat * 30.0))
        )
        raw_need = max(eff_rop - net_pos, target_stock - net_pos)
        if raw_need > 0:
            raw_need = max(raw_need, max(Decimal("1"), moq))
            mult = max(Decimal("1"), order_multiple)
            steps = (raw_need / mult).to_integral_value(rounding=ROUND_CEILING)
            rec_order = (steps * mult).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    # Stockout Risk Score (0-100)
    score = 0.0
    if d_hat > 0 or unallocated_so_backorders > 0:
        if qty_available <= 0:
            score += 55.0
        elif lt > 0:
            dos_ratio = dos / lt
            if dos_ratio <= 0.5:
                score += 45.0
            elif dos_ratio <= 1.0:
                score += 32.0
            elif dos_ratio <= 1.5:
                score += 18.0
            elif dos_ratio <= 2.0:
                score += 8.0
        if eff_rop > 0:
            if net_pos <= 0:
                score += 30.0
            elif net_pos < eff_rop:
                shortfall_ratio = float((eff_rop - net_pos) / eff_rop)
                score += 28.0 * min(1.0, shortfall_ratio)
        if unallocated_so_backorders > qty_available:
            score += 15.0
        score += min(10.0, max(0.0, supplier_delay_factor) * 10.0)

    risk_score = min(100, max(0, int(round(score))))
    urgency: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    if risk_score >= 75 or (qty_available <= 0 and (d_hat > 0 or unallocated_so_backorders > 0)):
        urgency = "CRITICAL"
    elif risk_score >= 50:
        urgency = "HIGH"
    elif risk_score >= 25:
        urgency = "MEDIUM"
    else:
        urgency = "LOW"

    # Overstock Risk
    reasons: list[str] = []
    excess_candidates: list[Decimal] = []
    if max_stock_level is not None and max_stock_level > 0 and qty_on_hand > max_stock_level:
        reasons.append("EXCEEDS_MAX_STOCK")
        excess_candidates.append(qty_on_hand - max_stock_level)
    if d_hat > 0 and dos > overstock_dos_threshold:
        reasons.append("EXCEEDS_DOS_THRESHOLD")
        excess_candidates.append(max(Decimal("0"), qty_on_hand - Decimal(f"{d_hat * overstock_dos_threshold:.3f}")))
    if d_hat > 0 and min_batch_days_to_expiry is not None and min_batch_days_to_expiry >= 0 and dos > min_batch_days_to_expiry:
        reasons.append("EXPIRY_BEFORE_SELLOUT")
        excess_candidates.append(max(Decimal("0"), qty_on_hand - Decimal(f"{d_hat * min_batch_days_to_expiry:.3f}")))

    excess_qty = max(excess_candidates, default=Decimal("0")).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    excess_val = (excess_qty * max(Decimal("0"), unit_cost)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return PolicyStockHealth(
        safety_stock_computed=ss_computed,
        effective_safety_stock=eff_ss.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        rop_computed=rop_computed,
        effective_rop=eff_rop.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        clean_net_position=net_pos,
        days_of_supply=dos,
        needs_reorder=needs_reorder,
        recommended_order_qty=rec_order,
        stockout_risk_score=risk_score,
        stockout_urgency=urgency,
        is_overstocked=len(reasons) > 0 and excess_qty > 0,
        excess_qty=excess_qty,
        excess_value_vnd=excess_val,
        overstock_reasons=tuple(reasons),
    )


def compute_turnover_and_dio(
    *,
    cogs_window_vnd: Decimal,
    avg_inventory_value_vnd: Decimal,
    window_days: int,
) -> tuple[Decimal | None, Decimal | None]:
    """Compute annualized Inventory Turnover Ratio and Days Inventory Outstanding (DIO)."""
    if avg_inventory_value_vnd <= 0 or window_days <= 0:
        return None, None
    annualized_cogs = cogs_window_vnd * (Decimal("365") / Decimal(window_days))
    turnover = (annualized_cogs / avg_inventory_value_vnd).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    dio = (
        (Decimal("365") / turnover).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if turnover > 0
        else None
    )
    return turnover, dio
