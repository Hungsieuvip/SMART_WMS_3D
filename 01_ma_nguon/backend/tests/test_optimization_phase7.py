"""Phase 7: Unit & Integration tests for all 6 deterministic Intelligent Optimization algorithms."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.core.feature_flags import is_feature_enabled
from app.domain.solvers.optimization_solvers import (
    AllocationCandidate,
    EmptyBinCandidate,
    SlottingItem,
    analyze_batch_recall,
    forecast_inventory_demand,
    optimize_picking_path,
    optimize_slotting,
    recommend_fifo_fefo_allocation,
    recommend_replenishment,
)


def test_unit_fifo_fefo_recommendation_strict_guards() -> None:
    today = date(2026, 12, 2)
    t0 = datetime(2026, 10, 1, tzinfo=UTC)
    cands = [
        # Expired -> MUST be excluded
        AllocationCandidate("b0", "BIN-0", "bat0", "LOT-EXP", "RELEASED", date(2026, 11, 30), t0, Decimal("500")),
        # Quarantined -> MUST be excluded
        AllocationCandidate("b1", "BIN-1", "bat1", "LOT-QRT", "QUARANTINED", date(2027, 1, 1), t0, Decimal("500")),
        # Valid later expiry, earlier received (FIFO winner)
        AllocationCandidate("b2", "BIN-2", "bat2", "LOT-OLD-RECV", "RELEASED", date(2027, 6, 1), t0, Decimal("80")),
        # Valid earlier expiry, later received (FEFO winner)
        AllocationCandidate("b3", "BIN-3", "bat3", "LOT-SOON-EXP", "RELEASED", date(2026, 12, 20), t0 + timedelta(days=10), Decimal("60")),
    ]

    fefo = recommend_fifo_fefo_allocation(requested_qty=Decimal("100"), strategy="FEFO", candidates=cands, as_of=today)
    assert fefo["can_fulfill"] is True
    assert fefo["excluded_ineligible_rows"] == 2
    assert fefo["allocations"][0]["batch_code"] == "LOT-SOON-EXP"
    assert fefo["allocations"][0]["recommended_qty"] == "60"
    assert fefo["allocations"][1]["batch_code"] == "LOT-OLD-RECV"
    assert fefo["allocations"][1]["recommended_qty"] == "40"

    fifo = recommend_fifo_fefo_allocation(requested_qty=Decimal("100"), strategy="FIFO", candidates=cands, as_of=today)
    assert fifo["allocations"][0]["batch_code"] == "LOT-OLD-RECV"
    assert fifo["allocations"][0]["recommended_qty"] == "80"


def test_unit_slotting_respects_storage_and_capacity_constraints() -> None:
    items = [
        SlottingItem(
            product_id="p1",
            sku="SKU-A",
            abc_class="A",
            storage_type="COLD",
            unit_weight_kg=Decimal("5.0"),
            unit_volume_m3=Decimal("0.01"),
            outbound_frequency=20,
            batch_id="bat1",
            from_bin_id="bin-far",
            from_bin_code="BIN-FAR",
            from_pos_x=10.0,
            from_pos_z=30.0,
            from_is_ergonomic=False,
            qty_available=Decimal("40"),
        )
    ]
    empty_bins = [
        # Closer but wrong storage_type (AMBIENT) -> MUST be skipped
        EmptyBinCandidate("eb-amb", "BIN-AMB", "AMBIENT", 54.0, 3.0, True, Decimal("500"), Decimal("2")),
        # Compatible COLD but too small max_weight (100kg < 40*5=200kg) -> MUST be skipped
        EmptyBinCandidate("eb-small", "BIN-COLD-SM", "COLD", 52.0, 4.0, True, Decimal("100"), Decimal("2")),
        # Compatible COLD & sufficient capacity & closer ergonomic -> WINNER
        EmptyBinCandidate("eb-ok", "BIN-COLD-OK", "COLD", 48.0, 6.0, True, Decimal("500"), Decimal("2")),
    ]
    res = optimize_slotting(dock_x=55.0, dock_z=2.0, items=items, empty_bins=empty_bins)
    assert res["moves_recommended"] == 1
    assert res["moves"][0]["to_bin_code"] == "BIN-COLD-OK"
    assert res["total_distance_saved_m"] > 0


def test_unit_picking_path_2opt_improves_or_matches_naive() -> None:
    stops = [
        {"bin_code": "B1", "pos_x": 50.0, "pos_z": 35.0},
        {"bin_code": "B2", "pos_x": 5.0, "pos_z": 4.0},
        {"bin_code": "B3", "pos_x": 48.0, "pos_z": 32.0},
        {"bin_code": "B4", "pos_x": 8.0, "pos_z": 6.0},
        {"bin_code": "B5", "pos_x": 25.0, "pos_z": 20.0},
    ]
    res = optimize_picking_path(dock_x=0.0, dock_z=0.0, stops=stops)
    assert res["stops_count"] == 5
    assert res["optimized_distance_m"] < res["naive_distance_m"]
    assert res["distance_saved_pct"] > 0


def test_unit_demand_forecasting_ewma_and_zero_guard() -> None:
    zero = forecast_inventory_demand(daily_demand_series=[0.0] * 30, horizon_days=14)
    assert zero["has_demand_history"] is False
    assert zero["forecast_total_qty"] == 0.0

    rising = forecast_inventory_demand(daily_demand_series=[10.0] * 20 + [25.0] * 10, horizon_days=14, alpha=0.3)
    assert rising["has_demand_history"] is True
    assert rising["ewma_daily_demand"] > rising["avg_daily_demand"]
    assert rising["forecast_total_qty"] > 0


def test_unit_replenishment_rop_and_in_flight_deduction() -> None:
    rep = recommend_replenishment(
        sku="SKU-TEST",
        product_name="Test Product",
        available_qty=Decimal("50"),
        in_flight_inbound_qty=Decimal("20"),
        lead_time_days=5,
        safety_stock=Decimal("60"),
        min_stock_level=Decimal("100"),
        forecasted_daily_demand=15.0,
        review_period_days=14,
    )
    assert rep["needs_reorder"] is True
    assert rep["urgency"] == "CRITICAL"  # 50 / 15 = 3.3 days <= 5 lead_time_days
    assert Decimal(rep["recommended_order_qty"]) > 0


def test_unit_batch_recall_analysis_containment_and_exposure() -> None:
    res = analyze_batch_recall(
        batch_code="LOT-RCL-1",
        sku="SKU-PHM-003",
        unit_cost=Decimal("185000.00"),
        initial_qty=Decimal("400"),
        in_warehouse_on_hand=Decimal("250"),
        in_warehouse_quarantined=Decimal("250"),
        dispatched_orders=[{"outbound_code": "OUT-1", "customer_name": "Hospital A", "qty": "150"}],
        active_transfers=[],
    )
    assert res["risk_level"] == "CRITICAL"
    assert res["warehouse_containment_rate_pct"] == 100.0
    assert res["financial_exposure_vnd"] == "74000000.00"
    assert len(res["recommended_actions"]) >= 1


@pytest.mark.asyncio
async def test_phase7_optimization_apis_advisory_only(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    wh_hcm = next(
        w for w in (await client.get("/api/v1/warehouses", headers=mgr_hdr)).json()["data"]
        if w["code"] == "WH-HCM-01"
    )
    prod = (await client.get("/api/v1/products?search=SKU-PHM-001", headers=mgr_hdr)).json()["data"][0]

    # Algo 1: FIFO/FEFO recommendation API
    rec = await client.post(
        "/api/v1/optimization/recommend-allocation",
        headers=mgr_hdr,
        json={"warehouse_id": wh_hcm["id"], "product_id": prod["id"], "requested_qty": "100", "strategy": "FEFO"},
    )
    if not is_feature_enabled("FEATURE_OPT_ADVANCED"):
        assert rec.status_code == 404
        assert (
            await client.get(f"/api/v1/optimization/forecast-replenishment?warehouse_id={wh_hcm['id']}", headers=mgr_hdr)
        ).status_code == 404
        assert (await client.get("/api/v1/optimization/recall-analysis/LOT-202610-032", headers=mgr_hdr)).status_code == 404
        return
    assert rec.status_code == 200
    assert rec.json()["data"]["can_fulfill"] is True
    assert rec.json()["data"]["allocations"][0]["batch_code"] == "LOT-202609-001"

    # Algo 4 & 5: Forecast & Replenishment API
    fc = await client.get(f"/api/v1/optimization/forecast-replenishment?warehouse_id={wh_hcm['id']}", headers=mgr_hdr)
    assert fc.status_code == 200
    assert fc.json()["data"]["total_skus_analyzed"] == 25

    # Algo 6: Batch Recall Analysis API
    rcl = await client.get("/api/v1/optimization/recall-analysis/LOT-202610-032", headers=mgr_hdr)
    assert rcl.status_code == 200
    assert rcl.json()["data"]["warehouse_containment_rate_pct"] == 100.0

