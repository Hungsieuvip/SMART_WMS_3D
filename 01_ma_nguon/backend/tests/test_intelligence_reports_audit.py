"""Unit & Integration tests for Modules 16-19: Alerts, Dashboard, Reports (Excel/PDF), Audit, Settings & Optimization."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest

from app.application.services.optimization_service import optimize_pick_route
from app.core.feature_flags import is_feature_enabled


def test_unit_fefo_routing_optimizer_reduces_distance() -> None:
    """Pure unit test for deterministic Nearest-Neighbor picking route optimizer."""
    stops = [
        {"bin_code": "B1", "pos_x": 50.0, "pos_z": 30.0},
        {"bin_code": "B2", "pos_x": 10.0, "pos_z": 5.0},
        {"bin_code": "B3", "pos_x": 48.0, "pos_z": 28.0},
        {"bin_code": "B4", "pos_x": 12.0, "pos_z": 6.0},
    ]
    ordered, naive_m, opt_m = optimize_pick_route(0.0, 0.0, stops)
    assert len(ordered) == 4
    assert opt_m <= naive_m
    assert ordered[0]["bin_code"] == "B2"


@pytest.mark.asyncio
async def test_dashboard_reports_and_excel_pdf_exports(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")

    # Dashboard real DB KPIs
    dash = await client.get("/api/v1/dashboard/overview", headers=mgr_hdr)
    assert dash.status_code == 200
    kpis = dash.json()["data"]["kpis"]
    assert kpis["total_qty_on_hand"] == "18500.000"
    assert kpis["total_qty_available"] == "14450.000"

    # BC-03 Inbound-Outbound conservation report
    io_rep = await client.get("/api/v1/reports/inbound-outbound", headers=mgr_hdr)
    assert io_rep.status_code == 200
    assert io_rep.json()["data"]["conservation_balanced"] is True

    # BC-05 QC summary report = 75.00%
    qc_rep = await client.get("/api/v1/reports/qc-summary", headers=mgr_hdr)
    assert qc_rep.status_code == 200
    assert qc_rep.json()["data"]["qc_pass_rate_pct"] == 75.0

    # Real Excel (.xlsx) & PDF (.pdf) exports
    xlsx = await client.get("/api/v1/reports/inventory-summary?format=xlsx", headers=mgr_hdr)
    assert xlsx.status_code == 200
    assert xlsx.content[:2] == b"PK"  # ZIP/XLSX signature

    pdf = await client.get("/api/v1/reports/inventory-summary?format=pdf", headers=mgr_hdr)
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"


@pytest.mark.asyncio
async def test_alerts_audit_logs_and_sensitive_settings_rbac(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    auditor_hdr = await auth_headers("auditor_xem", "Password123!")

    # Alerts acknowledge & resolve
    alerts = (await client.get("/api/v1/alerts?status=OPEN", headers=mgr_hdr)).json()["data"]
    assert len(alerts) >= 1
    aid = alerts[0]["id"]
    assert (await client.post(f"/api/v1/alerts/{aid}/acknowledge", headers=mgr_hdr)).status_code == 200
    assert (await client.post(f"/api/v1/alerts/{aid}/resolve", headers=mgr_hdr)).status_code == 200

    # Sensitive settings split: SUPER_ADMIN sees sensitive, MANAGER/AUDITOR do NOT
    admin_sets = (await client.get("/api/v1/settings", headers=admin_hdr)).json()["data"]
    mgr_sets = (await client.get("/api/v1/settings", headers=mgr_hdr)).json()["data"]
    assert any(s["is_sensitive"] for s in admin_sets)
    assert all(not s["is_sensitive"] for s in mgr_sets)

    # Non-admin cannot modify settings -> 403
    assert (
        await client.put("/api/v1/settings/expiry_warning_days", headers=mgr_hdr, json={"value": 45})
    ).status_code == 403
    assert (
        await client.put("/api/v1/settings/expiry_warning_days", headers=admin_hdr, json={"value": 45})
    ).status_code == 200

    # Audit logs readable by auditor
    aud = await client.get("/api/v1/audit-logs", headers=auditor_hdr)
    assert aud.status_code == 200
    assert len(aud.json()["data"]) >= 3


@pytest.mark.asyncio
async def test_intelligent_optimization_all_4_algorithms(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    wh_hcm = next(
        w for w in (await client.get("/api/v1/warehouses", headers=mgr_hdr)).json()["data"] if w["code"] == "WH-HCM-01"
    )

    opt_adv = is_feature_enabled("FEATURE_OPT_ADVANCED")
    for algo in ("SLOTTING", "FEFO_ROUTING", "SPACE_REBALANCE", "ANOMALY_RISK"):
        resp = await client.post(
            "/api/v1/optimization/run",
            headers=mgr_hdr,
            json={"warehouse_id": wh_hcm["id"], "algorithm_type": algo, "input_params": {}},
        )
        if algo == "SLOTTING" or opt_adv:
            assert resp.status_code == 201, f"{algo} failed: {resp.text}"
            data = resp.json()["data"]
            assert data["status"] == "COMPLETED"
            assert isinstance(data["summary_metrics"], dict)
        else:
            assert resp.status_code == 404, f"Expected 404 for {algo} when FEATURE_OPT_ADVANCED=false, got {resp.status_code}"
