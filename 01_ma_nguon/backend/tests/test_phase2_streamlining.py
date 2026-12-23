"""Phase 2 Streamlining verification tests:
- Optimization gating (`FEATURE_OPT_ADVANCED`) + `/ws/optimization/{run_id}` gating
- Pure `public.*` Product ABC Pareto recalculation (`POST /products/recalculate-abc`)
- 3D Digital Twin Playback (`FEATURE_TWIN_PLAYBACK`), What-If (`FEATURE_TWIN_WHATIF`), & `pick_count_30d` bug fix
- `/settings` filtering, `default_picking_strategy` wiring, & role-based 30-day Remember Me restriction
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import ws as ws_mod
from app.core.config import get_settings
from app.core.rate_limit import reset_all_rate_limiters
from app.infrastructure.db.models import OutboundOrder, OutboundOrderItem, PickTask, Product, Warehouse, WarehouseBin
from app.infrastructure.db.session import get_async_session
from app.main import create_app


class _FakeWebSocket:
    def __init__(self) -> None:
        self.closed_code: int | None = None
        self.closed_reason: str | None = None

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.closed_code = code
        self.closed_reason = reason


@asynccontextmanager
async def _phase2_client(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    **flag_overrides: bool,
) -> AsyncIterator[httpx.AsyncClient]:
    reset_all_rate_limiters()
    custom_settings = get_settings().model_copy(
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


async def _login_hdr(ac: httpx.AsyncClient, username: str = "admin_sys") -> dict[str, str]:
    r = await ac.post("/api/v1/auth/login", json={"username": username, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


@pytest.mark.asyncio
async def test_phase2_optimization_and_ws_gating_plus_public_abc_recalc(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase2_client(
        db_session,
        monkeypatch,
        feature_opt_advanced=False,
        feature_intelligence=False,
    ) as ac:
        admin_hdr = await _login_hdr(ac, "admin_sys")
        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        prod_a = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
        prod_lock = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-002"))
        assert wh is not None and prod_a is not None and prod_lock is not None

        # 1. SLOTTING stays active (201), while advanced optimization endpoints/algos return 404
        slot_res = await ac.post(
            "/api/v1/optimization/run",
            headers=admin_hdr,
            json={"warehouse_id": str(wh.id), "algorithm_type": "SLOTTING", "input_params": {}},
        )
        assert slot_res.status_code == 201, slot_res.text

        for adv_algo in ("FEFO_ROUTING", "SPACE_REBALANCE", "ANOMALY_RISK"):
            r_adv = await ac.post(
                "/api/v1/optimization/run",
                headers=admin_hdr,
                json={"warehouse_id": str(wh.id), "algorithm_type": adv_algo, "input_params": {}},
            )
            assert r_adv.status_code == 404

        assert (
            await ac.post(
                "/api/v1/optimization/recommend-allocation",
                headers=admin_hdr,
                json={
                    "warehouse_id": str(wh.id),
                    "product_id": str(prod_a.id),
                    "requested_qty": "10",
                    "strategy": "FEFO",
                },
            )
        ).status_code == 404
        assert (await ac.get("/api/v1/optimization/forecast-replenishment", headers=admin_hdr)).status_code == 404
        assert (await ac.get("/api/v1/optimization/recall-analysis/LOT-202609-001", headers=admin_hdr)).status_code == 404

        # /ws/optimization/{run_id} rejects immediately with 4404 when FEATURE_OPT_ADVANCED=false
        fake_ws = _FakeWebSocket()
        await ws_mod.optimization_ws(fake_ws, slot_res.json()["data"]["id"])  # type: ignore[arg-type]
        assert fake_ws.closed_code == 4404

        # 2. Pure `public.*` ABC recalculation updates top dispatched SKU -> A and respects abc_override_locked
        prod_lock.abc_class = "B"
        prod_lock.abc_override_locked = True
        oo = OutboundOrder(
            order_code="OUT-ABC-P2-001",
            warehouse_id=wh.id,
            picking_strategy="FEFO",
            status="DISPATCHED",
            dispatched_at=datetime.now(UTC),
            requested_by=wh.id,  # overwritten below with valid user id
        )
        # Fetch admin user id from /auth/me
        me_id = (await ac.get("/api/v1/auth/me", headers=admin_hdr)).json()["data"]["id"]
        import uuid as _uuid

        oo.requested_by = _uuid.UUID(me_id)
        db_session.add(oo)
        await db_session.flush()
        db_session.add(
            OutboundOrderItem(
                outbound_order_id=oo.id,
                product_id=prod_a.id,
                requested_qty=Decimal("5000"),
                allocated_qty=Decimal("5000"),
                picked_qty=Decimal("5000"),
                unit_price=Decimal("500000"),
            )
        )
        await db_session.flush()

        abc_resp = await ac.post("/api/v1/products/recalculate-abc?window_days=90", headers=admin_hdr)
        assert abc_resp.status_code == 200, abc_resp.text
        abc_body = abc_resp.json()["data"]
        assert abc_body["locked_skipped"] >= 1
        await db_session.refresh(prod_a)
        await db_session.refresh(prod_lock)
        assert prod_a.abc_class == "A"
        assert prod_lock.abc_class == "B"


@pytest.mark.asyncio
async def test_phase2_digital_twin_flags_and_pick_velocity_bugfix(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase2_client(
        db_session,
        monkeypatch,
        feature_twin_playback=False,
        feature_twin_whatif=False,
    ) as ac:
        admin_hdr = await _login_hdr(ac, "admin_sys")
        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        assert wh is not None

        # Playback & Simulate return 404 when flags are off
        assert (await ac.get(f"/api/v1/digital-twin/warehouses/{wh.id}/playback", headers=admin_hdr)).status_code == 404
        assert (
            await ac.post(
                f"/api/v1/digital-twin/warehouses/{wh.id}/simulate",
                headers=admin_hdr,
                json={"scenario_type": "SLOTTING_PREVIEW", "params": {}},
            )
        ).status_code == 404

        # Verify PickTask COMPLETED / SHORT_PICKED within the last 30 days increments pick_count_30d in 3D scene
        since_30d = datetime.now(UTC) - timedelta(days=30)
        completed_task = await db_session.scalar(
            select(PickTask)
            .join(WarehouseBin, WarehouseBin.id == PickTask.bin_id)
            .where(
                WarehouseBin.warehouse_id == wh.id,
                PickTask.status.in_(("COMPLETED", "SHORT_PICKED")),
                PickTask.qty_picked > 0,
                PickTask.completed_at.is_not(None),
                PickTask.completed_at >= since_30d,
            )
            .order_by(PickTask.completed_at.desc())
        )
        if completed_task is None:
            # Create one completed pick task on an existing outbound order / bin in WH-HCM-01
            target_bin = await db_session.scalar(select(WarehouseBin).where(WarehouseBin.warehouse_id == wh.id))
            prod = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
            from app.infrastructure.db.models import Batch

            bat = await db_session.scalar(select(Batch).where(Batch.product_id == prod.id))  # type: ignore[union-attr]
            me_id = (await ac.get("/api/v1/auth/me", headers=admin_hdr)).json()["data"]["id"]
            import uuid as _uuid

            oo = OutboundOrder(
                order_code="OUT-PICKVEL-001",
                warehouse_id=wh.id,
                picking_strategy="FEFO",
                status="DISPATCHED",
                requested_by=_uuid.UUID(me_id),
            )
            db_session.add(oo)
            await db_session.flush()
            ooi = OutboundOrderItem(
                outbound_order_id=oo.id,
                product_id=prod.id,  # type: ignore[union-attr]
                requested_qty=Decimal("5"),
                allocated_qty=Decimal("5"),
                picked_qty=Decimal("5"),
                unit_price=Decimal("0"),
            )
            db_session.add(ooi)
            await db_session.flush()
            completed_task = PickTask(
                task_code="PCK-PICKVEL-001",
                outbound_order_id=oo.id,
                outbound_item_id=ooi.id,
                bin_id=target_bin.id,  # type: ignore[union-attr]
                batch_id=bat.id,  # type: ignore[union-attr]
                qty_to_pick=Decimal("5"),
                qty_picked=Decimal("5"),
                sequence_order=1,
                status="COMPLETED",
                completed_at=datetime.now(UTC),
            )
            db_session.add(completed_task)
            await db_session.flush()

        scene_resp = await ac.get(f"/api/v1/digital-twin/warehouses/{wh.id}/scene", headers=admin_hdr)
        assert scene_resp.status_code == 200
        bins = scene_resp.json()["data"]["bins"]
        matched_bin = next(b for b in bins if b["id"] == str(completed_task.bin_id))
        assert matched_bin["pick_count_30d"] >= 1


@pytest.mark.asyncio
async def test_phase2_settings_filtering_picking_strategy_and_role_remember_me(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase2_client(
        db_session,
        monkeypatch,
        feature_intelligence=False,
        feature_opt_advanced=False,
    ) as ac:
        admin_hdr = await _login_hdr(ac, "admin_sys")

        # 1. Lean /settings hides unwired & intelligence-only keys while keeping essential WMS + Remember-Me keys
        sets_resp = await ac.get("/api/v1/settings", headers=admin_hdr)
        assert sets_resp.status_code == 200
        keys = {s["key"] for s in sets_resp.json()["data"]}
        assert {
            "expiry_warning_days",
            "default_picking_strategy",
            "inbound_over_tolerance_pct",
            "require_scan_verification",
            "bin_full_threshold_pct",
            "enforce_maker_checker",
            "remember_me_enabled",
            "remember_me_expire_days",
            "remember_me_allowed_roles",
        }.issubset(keys)
        assert "overstock_dos_threshold" not in keys
        assert "display_timezone" not in keys
        assert "company_name" not in keys
        assert "jwt_access_expire_minutes" not in keys

        # 2. Wiring default_picking_strategy -> FIFO applies when creating outbound without explicit picking_strategy
        upd_strat = await ac.put(
            "/api/v1/settings/default_picking_strategy",
            headers=admin_hdr,
            json={"value": "FIFO"},
        )
        assert upd_strat.status_code == 200
        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        prod = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
        assert wh is not None and prod is not None
        out_res = await ac.post(
            "/api/v1/outbound-orders",
            headers=admin_hdr,
            json={
                "warehouse_id": str(wh.id),
                "items": [{"product_id": str(prod.id), "requested_qty": "5"}],
            },
        )
        assert out_res.status_code == 201, out_res.text
        out_id = out_res.json()["data"]["id"]
        out_detail = await ac.get(f"/api/v1/outbound-orders/{out_id}", headers=admin_hdr)
        assert out_detail.status_code == 200
        assert out_detail.json()["data"]["picking_strategy"] == "FIFO"

        # 3. Operational roles (staff_nhap, staff_xuat, ctrl_tonkho) CANNOT get 30-day Remember Me cookie
        settings = get_settings()
        for floor_user in ("staff_nhap", "staff_xuat", "ctrl_tonkho"):
            r_floor = await ac.post(
                "/api/v1/auth/login",
                json={"username": floor_user, "password": "Password123!", "remember_me": True},
            )
            assert r_floor.status_code == 200
            body_floor = r_floor.json()["data"]
            assert body_floor["remember_me"] is False
            assert body_floor["remember_me_restricted"] is True
            set_cookies = r_floor.headers.get_list("set-cookie")
            refresh_hdr = next(c for c in set_cookies if c.startswith(f"{settings.refresh_cookie_name}="))
            assert "Max-Age=" not in refresh_hdr

        # 4. Manager role (`mgr_kho`) DOES get persistent Remember Me cookie by default
        r_mgr = await ac.post(
            "/api/v1/auth/login",
            json={"username": "mgr_kho", "password": "Password123!", "remember_me": True},
        )
        assert r_mgr.status_code == 200
        assert r_mgr.json()["data"]["remember_me"] is True
        mgr_refresh_hdr = next(
            c for c in r_mgr.headers.get_list("set-cookie") if c.startswith(f"{settings.refresh_cookie_name}=")
        )
        assert "Max-Age=" in mgr_refresh_hdr

        # 5. Admin can disable Remember Me globally in Settings -> even Manager is downgraded
        assert (
            await ac.put("/api/v1/settings/remember_me_enabled", headers=admin_hdr, json={"value": False})
        ).status_code == 200
        r_mgr_off = await ac.post(
            "/api/v1/auth/login",
            json={"username": "mgr_kho", "password": "Password123!", "remember_me": True},
        )
        assert r_mgr_off.json()["data"]["remember_me"] is False
        assert r_mgr_off.json()["data"]["remember_me_restricted"] is True
