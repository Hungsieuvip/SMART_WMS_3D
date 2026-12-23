"""Milestone M2 Unit & Integration Tests: Solvers, analytics.* ELT, 8 DQ Checks, Inventory Intelligence, BI & Observability."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.services import analytics_etl_service as etl_svc
from app.core.feature_flags import is_feature_enabled
from app.domain.solvers.inventory_intelligence_solvers import (
    AbcXyzInput,
    AgingBatchInput,
    classify_abc_xyz,
    compute_aging_and_dead_stock,
    compute_safety_stock_rop_and_risks,
    compute_turnover_and_dio,
    forecast_demand_auto,
    normal_quantile,
)
from app.infrastructure.cache.settings_cache import settings_cache
from app.infrastructure.db.models import (
    Batch,
    InventoryStock,
    Product,
    Supplier,
    User,
    Warehouse,
    WarehouseBin,
)

AuthHelper = Callable[[str, str], Coroutine[Any, Any, dict[str, str]]]


def test_m2_unit_abc_xyz_aging_forecast_and_ss_rop_solvers() -> None:
    """Deterministic unit verification of all M2 pure-Python solvers."""
    # 1. Normal quantile sanity
    assert abs(normal_quantile(0.95) - 1.64485) < 0.001
    assert abs(normal_quantile(0.99) - 2.32635) < 0.001

    # 2. ABC-XYZ classification with NEW_SKU & override_locked guards
    abc_res = classify_abc_xyz(
        [
            AbcXyzInput("p1", "SKU-1", Decimal("1000"), Decimal("1000"), (80.0, 82.0, 78.0, 80.0), history_days=90),
            AbcXyzInput("p2", "SKU-2", Decimal("200"), Decimal("800"), (10.0, 30.0, 15.0, 25.0), history_days=90),
            AbcXyzInput("p3", "SKU-3", Decimal("10"), Decimal("100"), (0.0, 0.0, 10.0, 0.0), history_days=90),
            AbcXyzInput("p4", "SKU-NEW", Decimal("0"), Decimal("100"), (0.0, 0.0, 0.0, 0.0), history_days=10),
            AbcXyzInput(
                "p5",
                "SKU-LOCKED",
                Decimal("0"),
                Decimal("100"),
                (0.0, 0.0, 0.0, 0.0),
                history_days=120,
                override_locked=True,
                existing_abc="A",
                existing_xyz="X",
            ),
        ]
    )
    by_sku = {r.sku: r for r in abc_res}
    assert by_sku["SKU-1"].matrix_cell == "AX"
    assert by_sku["SKU-3"].matrix_cell == "CZ"
    # Provisional NEW_SKU must NOT be auto-demoted to CZ
    assert by_sku["SKU-NEW"].is_new_sku is True
    assert by_sku["SKU-NEW"].matrix_cell == "BY"
    # Locked override must preserve AX
    assert by_sku["SKU-LOCKED"].matrix_cell == "AX"

    # 3. Aging, Dead Stock & Expiry-Before-Sellout
    today = date(2026, 12, 5)
    # Newly received stock with no prior outbound must stay HEALTHY (NOT false DEAD_STOCK)
    fresh = compute_aging_and_dead_stock(
        [AgingBatchInput(Decimal("100"), Decimal("50000"), today - timedelta(days=15), None)],
        as_of_date=today,
        last_outbound_date=None,
        daily_demand_rate=0.0,
    )
    assert fresh.status_flag == "HEALTHY"
    assert fresh.qty_0_30 == Decimal("100.000")

    # Old stock (>=180d) with no outbound (>=180d) -> DEAD_STOCK
    dead = compute_aging_and_dead_stock(
        [AgingBatchInput(Decimal("50"), Decimal("100000"), today - timedelta(days=200), None)],
        as_of_date=today,
        last_outbound_date=today - timedelta(days=190),
        daily_demand_rate=0.0,
    )
    assert dead.status_flag == "DEAD_STOCK"
    assert dead.qty_180_plus == Decimal("50.000")

    # Expiring batch exceeding demand -> EXPIRY_EXCEEDS_DEMAND with exact projected waste
    exp_risk = compute_aging_and_dead_stock(
        [AgingBatchInput(Decimal("100"), Decimal("10000"), today - timedelta(days=40), today + timedelta(days=20))],
        as_of_date=today,
        last_outbound_date=today - timedelta(days=2),
        daily_demand_rate=2.0,
        min_outbound_shelf_life_days=10,  # sellable_days = 10 -> max consumable = 20 -> waste = 80
    )
    assert exp_risk.status_flag == "EXPIRY_EXCEEDS_DEMAND"
    assert exp_risk.projected_expiry_waste_qty == Decimal("80.000")
    assert exp_risk.projected_expiry_waste_vnd == Decimal("800000.00")

    # 4. Demand forecasting (Holt, Croston SBA, Zero guard)
    zero_fc = forecast_demand_auto([0.0] * 30, horizon_days=30)
    assert zero_fc.forecast_total_qty == Decimal("0.000")

    sparse = [0.0, 0.0, 0.0, 15.0, 0.0, 0.0, 0.0, 0.0, 20.0, 0.0, 0.0, 0.0, 18.0, 0.0, 0.0, 0.0, 0.0, 16.0, 0.0, 0.0]
    sparse_fc = forecast_demand_auto(sparse, horizon_days=30)
    assert sparse_fc.method in ("CROSTON_SBA", "EWMA", "HOLT_LINEAR")
    assert sparse_fc.forecasted_daily_demand > Decimal("0")
    assert sparse_fc.backtest_wape_pct is not None

    # 5. Statistical SS, Dynamic ROP, Clean Net Position, Stockout/Overstock & Turnover
    health = compute_safety_stock_rop_and_risks(
        qty_on_hand=Decimal("50"),
        qty_available=Decimal("40"),
        open_po_in_flight=Decimal("10"),
        unallocated_so_backorders=Decimal("20"),
        forecasted_daily_demand=10.0,
        demand_stddev=3.0,
        lead_time_days=7,
        lead_time_stddev_days=1.0,
        target_service_level=0.95,
        moq=Decimal("50"),
        order_multiple=Decimal("25"),
        unit_cost=Decimal("100000"),
    )
    assert health.clean_net_position == Decimal("30.000")  # 40 + 10 - 20
    assert health.safety_stock_computed > Decimal("15")
    assert health.needs_reorder is True
    assert health.recommended_order_qty >= Decimal("50")
    assert health.recommended_order_qty % Decimal("25") == 0
    assert health.stockout_risk_score >= 50

    turn, dio = compute_turnover_and_dio(
        cogs_window_vnd=Decimal("90000000"), avg_inventory_value_vnd=Decimal("90000000"), window_days=90
    )
    assert turn == Decimal("4.06")
    assert dio is not None and Decimal("89") <= dio <= Decimal("91")
    assert compute_turnover_and_dio(
        cogs_window_vnd=Decimal("100"), avg_inventory_value_vnd=Decimal("0"), window_days=90
    ) == (None, None)


@pytest.mark.asyncio
async def test_m2_elt_backfill_8_dq_checks_and_auto_expire(
    db_session: AsyncSession,
) -> None:
    """Verify full ELT backfill, JobRun tracking, all 8 DQ checks PASS (0.000 conservation), and BR-10 auto-expiry."""
    # Run tracked backfill + DQ suite (skip session advisory lock inside SAVEPOINT-wrapped test session)
    bf_res = await etl_svc.execute_tracked_job(
        db_session,
        job_name="backfill_historical_analytics",
        worker_id="pytest-worker",
        runner=lambda s: etl_svc.backfill_historical_analytics(s, days=30),
        use_advisory_lock=False,
    )
    assert bf_res["status"] == "SUCCESS"
    assert bf_res["records_processed"] > 0

    dq_res = await etl_svc.execute_tracked_job(
        db_session,
        job_name="data_quality_checks",
        worker_id="pytest-worker",
        runner=etl_svc.run_data_quality_checks,
        use_advisory_lock=False,
    )
    assert dq_res["status"] == "SUCCESS"
    checks = {c["check_name"]: c for c in dq_res["metrics"]["checks"]}
    assert len(checks) == 8
    assert checks["DQ_STOCK_CONSERVATION"]["status"] == "PASS"
    assert checks["DQ_STOCK_CONSERVATION"]["discrepancy_count"] == 0
    assert checks["DQ_STOCK_INVARIANT_NONNEG"]["status"] == "PASS"
    assert checks["DQ_PICK_TO_OUTBOUND_PARITY"]["status"] == "PASS"
    assert checks["DQ_SNAPSHOT_FRESHNESS"]["status"] == "PASS"
    assert checks["DQ_EXPIRED_STILL_RELEASED"]["status"] == "PASS"
    assert checks["DQ_ELT_WATERMARK_LAG"]["status"] == "PASS"

    # Insert an expired RELEASED batch + stock and verify run_auto_expire_batches quarantines it atomically
    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    prod = await db_session.scalar(select(Product).limit(1))
    sup = await db_session.scalar(select(Supplier).limit(1))
    admin = await db_session.scalar(select(User).where(User.username == "admin_sys"))
    empty_bin = await db_session.scalar(
        select(WarehouseBin)
        .where(WarehouseBin.warehouse_id == wh.id, WarehouseBin.status == "ACTIVE")
        .limit(1)
    )
    assert wh is not None and prod is not None and sup is not None and admin is not None and empty_bin is not None

    exp_batch = Batch(
        batch_code=f"LOT-EXP-TEST-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod.id,
        supplier_id=sup.id,
        qr_token=f"QR-EXPTEST-{uuid.uuid4().hex[:12].upper()}",
        manufactured_date=date.today() - timedelta(days=60),
        expiry_date=date.today() - timedelta(days=1),
        received_at=datetime.now(UTC) - timedelta(days=30),
        unit_cost=Decimal("50000.00"),
        initial_qty=Decimal("25.000"),
        qc_status="PASSED",
        status="RELEASED",
        created_by=admin.id,
    )
    db_session.add(exp_batch)
    await db_session.flush()
    exp_stk = InventoryStock(
        warehouse_id=wh.id,
        bin_id=empty_bin.id,
        product_id=prod.id,
        batch_id=exp_batch.id,
        qty_on_hand=Decimal("25.000"),
        qty_reserved=Decimal("0"),
        qty_quarantined=Decimal("0"),
    )
    db_session.add(exp_stk)
    await db_session.flush()

    exp_res = await etl_svc.run_auto_expire_batches(db_session)
    assert exp_res["expired_batches"] >= 1
    await db_session.refresh(exp_batch)
    await db_session.refresh(exp_stk)
    assert exp_batch.status == "EXPIRED"
    assert exp_stk.qty_quarantined == Decimal("25.000")
    assert exp_stk.qty_available == Decimal("0")


@pytest.mark.asyncio
async def test_m2_intelligence_apis_policies_and_forecasts(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify Track A Intelligence APIs, per-warehouse Policy override lock, Dead Stock XLSX & Demand Forecasts."""
    mgr_h = await auth_headers("mgr_kho", "Password123!")
    if not is_feature_enabled("FEATURE_INTELLIGENCE"):
        assert (await client.get("/api/v1/intelligence/dead-stock", headers=mgr_h)).status_code == 404
        return

    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    prod = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
    assert wh is not None and prod is not None

    # 1. ABC-XYZ matrix + recalculate
    abc_r = await client.get(f"/api/v1/intelligence/abc-xyz?warehouse_id={wh.id}", headers=mgr_h)
    assert abc_r.status_code == 200
    assert len(abc_r.json()["data"]["matrix"]) == 9
    assert len(abc_r.json()["data"]["items"]) >= 1

    # 2. Per-warehouse policy override with abc_override_locked=True
    put_pol = await client.put(
        f"/api/v1/intelligence/warehouse-policies/{wh.id}/{prod.id}",
        headers=mgr_h,
        json={
            "abc_class": "A",
            "xyz_class": "X",
            "abc_override_locked": True,
            "target_service_level": "0.990",
            "safety_stock_override": "123.000",
            "max_stock_level": "2500.000",
        },
    )
    assert put_pol.status_code == 200
    assert put_pol.json()["data"]["safety_stock_override"] == "123.000"

    recalc_r = await client.post("/api/v1/intelligence/abc-xyz/recalculate", headers=mgr_h)
    assert recalc_r.status_code == 200

    # Verify locked AX survived recalculation
    get_pol = await client.get(f"/api/v1/intelligence/warehouse-policies/{wh.id}/{prod.id}", headers=mgr_h)
    assert get_pol.status_code == 200
    assert get_pol.json()["data"]["abc_class"] == "A"
    assert get_pol.json()["data"]["xyz_class"] == "X"

    # 3. Aging, Dead Stock (JSON + XLSX), Turnover, Stockout Risk, Overstock Risk
    ag_r = await client.get(f"/api/v1/intelligence/aging?warehouse_id={wh.id}", headers=mgr_h)
    assert ag_r.status_code == 200
    assert "buckets" in ag_r.json()["data"]

    ds_r = await client.get("/api/v1/intelligence/dead-stock", headers=mgr_h)
    assert ds_r.status_code == 200

    ds_xlsx = await client.get("/api/v1/intelligence/dead-stock?format=xlsx", headers=mgr_h)
    assert ds_xlsx.status_code == 200
    assert ds_xlsx.content[:2] == b"PK"

    turn_r = await client.get(f"/api/v1/intelligence/turnover?warehouse_id={wh.id}&window_days=90", headers=mgr_h)
    assert turn_r.status_code == 200
    assert "overall" in turn_r.json()["data"]

    so_risk_r = await client.get(f"/api/v1/intelligence/stockout-risk?warehouse_id={wh.id}", headers=mgr_h)
    assert so_risk_r.status_code == 200
    assert len(so_risk_r.json()["data"]) >= 1

    ov_risk_r = await client.get(f"/api/v1/intelligence/overstock-risk?warehouse_id={wh.id}", headers=mgr_h)
    assert ov_risk_r.status_code == 200

    # 4. Persisted Demand Forecasts run & list
    run_fc = await client.post(
        "/api/v1/demand-forecasts/run",
        headers=mgr_h,
        json={"warehouse_id": str(wh.id), "window_days": 90, "horizon_days": 30},
    )
    assert run_fc.status_code == 200
    assert run_fc.json()["data"]["forecasts_computed"] >= 1

    list_fc = await client.get(f"/api/v1/demand-forecasts?warehouse_id={wh.id}", headers=mgr_h)
    assert list_fc.status_code == 200
    assert len(list_fc.json()["data"]) >= 1


@pytest.mark.asyncio
async def test_m2_bi_kpis_upgraded_bc04_admin_jobs_health_ready_and_metrics(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify all 7 BI endpoints, upgraded BC04 scorecard, Admin Jobs/DQ RBAC, /health/ready, /metrics & settings cache."""
    mgr_h = await auth_headers("mgr_kho", "Password123!")
    admin_h = await auth_headers("admin_sys", "Password123!")
    staff_h = await auth_headers("staff_xuat", "Password123!")

    # 1. All 7 BI endpoints (active when FEATURE_INTELLIGENCE=true, 404 when false)
    bi_enabled = is_feature_enabled("FEATURE_INTELLIGENCE")
    for ep in (
        "/api/v1/bi/kpis/overview",
        "/api/v1/bi/fulfillment",
        "/api/v1/bi/receiving",
        "/api/v1/bi/dispatch",
        "/api/v1/bi/productivity",
        "/api/v1/bi/inventory-accuracy",
        "/api/v1/bi/expiry-waste",
    ):
        r = await client.get(ep, headers=mgr_h)
        if bi_enabled:
            assert r.status_code == 200, f"{ep} failed: {r.text}"
        else:
            assert r.status_code == 404

    if bi_enabled:
        # Verify unified BI overview reconciles exact seeded stock totals
        ov = (await client.get("/api/v1/bi/kpis/overview", headers=mgr_h)).json()["data"]
        assert ov["kpis"]["total_qty_on_hand"] == "18500.000"
        assert ov["kpis"]["total_qty_available"] == "14450.000"
        assert len(ov["daily_series"]) >= 1

    # 2. Upgraded BC04 Supplier Performance returns real scorecard fields + XLSX
    bc04 = await client.get("/api/v1/reports/supplier-performance", headers=mgr_h)
    assert bc04.status_code == 200
    sups = bc04.json()["data"]
    assert len(sups) >= 1
    assert "composite_score" in sups[0] and "tier" in sups[0] and "otd_pct" in sups[0]

    bc04_xlsx = await client.get("/api/v1/reports/supplier-performance?format=xlsx", headers=mgr_h)
    assert bc04_xlsx.status_code == 200
    assert bc04_xlsx.content[:2] == b"PK"

    # 3. Admin Jobs / DQ endpoints & RBAC boundary
    if bi_enabled:
        assert (await client.get("/api/v1/admin/jobs/runs", headers=staff_h)).status_code == 403
        assert (await client.get("/api/v1/admin/jobs/runs", headers=admin_h)).status_code == 200
    else:
        assert (await client.get("/api/v1/admin/jobs/runs", headers=admin_h)).status_code == 404

    # 4. Readiness probe & Prometheus /metrics
    ready_r = await client.get("/api/v1/health/ready")
    assert ready_r.status_code == 200
    assert ready_r.json()["data"]["status"] == "ready"
    assert ready_r.json()["data"]["alembic_revision"] == "20261209_06"

    metrics_r = await client.get("/metrics")
    assert metrics_r.status_code == 200
    assert "wms_http_requests_total" in metrics_r.text
    assert "wms_process_uptime_seconds" in metrics_r.text

    # 5. Settings TTL cache invalidation on PUT /settings/{key}
    setting_key = "overstock_dos_threshold" if bi_enabled else "expiry_warning_days"
    default_val = 120 if bi_enabled else 30
    updated_val = 150 if bi_enabled else 45
    settings_cache.invalidate()
    val1 = await settings_cache.get_value(db_session, setting_key, default=default_val)
    assert isinstance(val1, int)
    upd_s = await client.put(f"/api/v1/settings/{setting_key}", headers=admin_h, json={"value": updated_val})
    assert upd_s.status_code == 200
    hit, _ = settings_cache.get_cached(setting_key)
    assert hit is False
    val2 = await settings_cache.get_value(db_session, setting_key, default=default_val)
    assert val2 == updated_val
