"""Phase 1 Feature Flag verification tests (ERP/BI/BPM hiding, 404 guards, BC04/Dashboard public.*, worker gating)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import worker as worker_mod
from app.core.config import Settings, get_settings
from app.core.feature_flags import get_feature_flags_map
from app.core.rate_limit import reset_all_rate_limiters
from app.infrastructure.db.models import Product, Warehouse
from app.infrastructure.db.session import get_async_session
from app.main import create_app


@asynccontextmanager
async def _app_client_for_settings(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    **flag_overrides: bool,
) -> AsyncIterator[httpx.AsyncClient]:
    """Build a fresh FastAPI app with explicit feature-flag overrides bound to SAVEPOINT db_session."""
    reset_all_rate_limiters()
    base_settings = get_settings()
    custom_settings = base_settings.model_copy(
        update={
            "login_rate_limit_per_minute": 200,
            "login_account_rate_limit_per_minute": 200,
            **flag_overrides,
        }
    )

    monkeypatch.setattr("app.core.config.get_settings", lambda: custom_settings)
    monkeypatch.setattr("app.core.feature_flags.get_settings", lambda: custom_settings)
    monkeypatch.setattr("app.main.get_settings", lambda: custom_settings)
    monkeypatch.setattr("app.api.v1.router.get_settings", lambda: custom_settings)
    monkeypatch.setattr("app.api.v1.routers.auth.get_settings", lambda: custom_settings)

    scoped_app = create_app()

    async def _override_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    scoped_app.dependency_overrides[get_async_session] = _override_session
    transport = httpx.ASGITransport(app=scoped_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
    scoped_app.dependency_overrides.clear()


async def _login_headers(ac: httpx.AsyncClient, username: str = "admin_sys") -> dict[str, str]:
    resp = await ac.post("/api/v1/auth/login", json={"username": username, "password": "Password123!"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


def test_all_seven_feature_flags_default_to_false(monkeypatch: pytest.MonkeyPatch) -> None:
    for env_key in (
        "FEATURE_PROCUREMENT",
        "FEATURE_SALES_ORDERS",
        "FEATURE_WORKFLOWS",
        "FEATURE_INTELLIGENCE",
        "FEATURE_TWIN_PLAYBACK",
        "FEATURE_TWIN_WHATIF",
        "FEATURE_OPT_ADVANCED",
    ):
        monkeypatch.delenv(env_key, raising=False)
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    flags = get_feature_flags_map(s)
    assert flags == {
        "FEATURE_PROCUREMENT": False,
        "FEATURE_SALES_ORDERS": False,
        "FEATURE_WORKFLOWS": False,
        "FEATURE_INTELLIGENCE": False,
        "FEATURE_TWIN_PLAYBACK": False,
        "FEATURE_TWIN_WHATIF": False,
        "FEATURE_OPT_ADVANCED": False,
    }


@pytest.mark.asyncio
async def test_phase1_disabled_flags_return_404_and_core_stays_operational(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _app_client_for_settings(
        db_session,
        monkeypatch,
        feature_procurement=False,
        feature_sales_orders=False,
        feature_workflows=False,
        feature_intelligence=False,
    ) as ac:
        headers = await _login_headers(ac, "admin_sys")

        # 1. Hidden Phase 1 routes MUST return 404 (including collision paths expected-schedule & evaluations, never 422!)
        hidden_gets = [
            "/api/v1/replenishment/suggestions",
            "/api/v1/purchase-requisitions",
            "/api/v1/purchase-orders",
            "/api/v1/inbound-orders/expected-schedule",
            "/api/v1/suppliers/evaluations",
            "/api/v1/sales-orders",
            "/api/v1/approvals/pending",
            "/api/v1/approval-rules",
            "/api/v1/exceptions",
            "/api/v1/sla/policies",
            "/api/v1/sla/dashboard",
            "/api/v1/scheduled-reports",
            "/api/v1/intelligence/abc-xyz",
            "/api/v1/intelligence/stockout-risk",
            "/api/v1/demand-forecasts",
            "/api/v1/bi/kpis/overview",
            "/api/v1/admin/jobs/runs",
        ]
        for path in hidden_gets:
            resp = await ac.get(path, headers=headers)
            assert resp.status_code == 404, f"Expected 404 for hidden GET {path}, got {resp.status_code}: {resp.text}"

        recalc_resp = await ac.post("/api/v1/suppliers/evaluations/recalculate", headers=headers)
        assert recalc_resp.status_code == 404, f"Expected 404 for evaluations/recalculate, got {recalc_resp.status_code}"

        # 2. Core Dashboard & all 6 Excel/PDF reports (including BC04 supplier-performance) MUST run cleanly from public.*
        dash = await ac.get("/api/v1/dashboard/overview", headers=headers)
        assert dash.status_code == 200, dash.text
        dash_data = dash.json()["data"]
        assert "kpis" in dash_data
        assert "total_inventory_value_vnd" in dash_data["kpis"]
        assert "warehouses" in dash_data
        assert "daily_movements" in dash_data
        assert "low_stock_products" in dash_data

        for report_path in [
            "/api/v1/reports/inventory-summary",
            "/api/v1/reports/inbound-outbound",
            "/api/v1/reports/qc-summary",
            "/api/v1/reports/batch-expiry",
            "/api/v1/reports/supplier-performance",
            "/api/v1/reports/recall-audit",
        ]:
            r = await ac.get(report_path, headers=headers)
            assert r.status_code == 200, f"Core report {report_path} failed: {r.status_code} {r.text}"

        bc04_json = (await ac.get("/api/v1/reports/supplier-performance", headers=headers)).json()["data"]
        assert len(bc04_json) > 0
        for col in ("supplier_id", "code", "name", "deliveries_count", "composite_score", "tier"):
            assert col in bc04_json[0]
        bc04_xlsx = await ac.get("/api/v1/reports/supplier-performance?format=xlsx", headers=headers)
        assert bc04_xlsx.status_code == 200
        bc04_pdf = await ac.get("/api/v1/reports/supplier-performance?format=pdf", headers=headers)
        assert bc04_pdf.status_code == 200

        # 3. Core Suppliers, Inbound, Direct Outbound (without SO) MUST remain intact
        assert (await ac.get("/api/v1/suppliers", headers=headers)).status_code == 200
        assert (await ac.get("/api/v1/inbound-orders", headers=headers)).status_code == 200

        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        prod = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
        assert wh is not None and prod is not None
        out_create = await ac.post(
            "/api/v1/outbound-orders",
            headers=headers,
            json={
                "warehouse_id": str(wh.id),
                "picking_strategy": "FEFO",
                "notes": "Direct outbound without SO (Phase 1 test)",
                "items": [{"product_id": str(prod.id), "requested_qty": "10"}],
            },
        )
        assert out_create.status_code == 201, out_create.text
        out_id = out_create.json()["data"]["id"]
        assert (await ac.post(f"/api/v1/outbound-orders/{out_id}/approve", headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_phase1_enabled_flags_restore_all_hidden_endpoints(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _app_client_for_settings(
        db_session,
        monkeypatch,
        feature_procurement=True,
        feature_sales_orders=True,
        feature_workflows=True,
        feature_intelligence=True,
    ) as ac:
        headers = await _login_headers(ac, "admin_sys")
        for path in [
            "/api/v1/purchase-requisitions",
            "/api/v1/purchase-orders",
            "/api/v1/inbound-orders/expected-schedule",
            "/api/v1/suppliers/evaluations",
            "/api/v1/sales-orders",
            "/api/v1/approvals/pending",
            "/api/v1/sla/dashboard",
            "/api/v1/scheduled-reports",
            "/api/v1/bi/kpis/overview",
        ]:
            resp = await ac.get(path, headers=headers)
            assert resp.status_code == 200, f"Expected 200 when flag=true for {path}, got {resp.status_code}"


@pytest.mark.asyncio
async def test_worker_run_once_respects_phase1_feature_flags(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @asynccontextmanager
    async def _fake_session_factory() -> AsyncIterator[AsyncSession]:
        yield db_session

    called_jobs: list[str] = []

    async def _fake_execute_tracked_job(
        _session: AsyncSession,
        *,
        job_name: str,
        worker_id: str,
        runner: Any,
    ) -> dict[str, str]:
        _ = (worker_id, runner)
        called_jobs.append(job_name)
        return {"status": "SUCCESS"}

    monkeypatch.setattr(worker_mod, "async_session_factory", _fake_session_factory)
    monkeypatch.setattr(worker_mod, "execute_tracked_job", _fake_execute_tracked_job)

    # All flags off -> only auto_expire_batches executes
    off_settings = get_settings().model_copy(
        update={
            "feature_procurement": False,
            "feature_workflows": False,
            "feature_intelligence": False,
        }
    )
    monkeypatch.setattr(worker_mod, "get_settings", lambda: off_settings)
    summary_off = await worker_mod.run_once(backfill_days=7)
    assert called_jobs == ["auto_expire_batches", "product_abc_recalculate"]
    assert summary_off["executed"] == ["auto_expire_batches", "product_abc_recalculate"]
    assert set(summary_off["skipped"]) == {
        "backfill_historical_analytics",
        "elt_nightly_snapshot_and_marts",
        "sla_escalation_evaluator",
        "notification_outbox_dispatcher",
        "scheduled_reports_executor",
        "supplier_scorecards_refresh",
    }

    # All flags on -> all jobs execute
    called_jobs.clear()
    on_settings = get_settings().model_copy(
        update={
            "feature_procurement": True,
            "feature_workflows": True,
            "feature_intelligence": True,
        }
    )
    monkeypatch.setattr(worker_mod, "get_settings", lambda: on_settings)
    summary_on = await worker_mod.run_once(backfill_days=7)
    assert summary_on["skipped"] == []
    assert set(called_jobs) == {
        "auto_expire_batches",
        "backfill_historical_analytics",
        "elt_nightly_snapshot_and_marts",
        "sla_escalation_evaluator",
        "notification_outbox_dispatcher",
        "scheduled_reports_executor",
        "supplier_scorecards_refresh",
    }
