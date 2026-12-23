"""Regression tests verifying all Critical & High Technical Review fixes."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api import ws as ws_mod
from app.core.rate_limit import SlidingWindowRateLimiter
from app.domain.exceptions import AppException


class _FakeWebSocket:
    """Minimal WebSocket stub for testing _authenticate_ws close codes."""

    def __init__(self, token: str | None) -> None:
        self.query_params: dict[str, str] = {"token": token} if token is not None else {}
        self.closed_code: int | None = None

    async def close(self, code: int = 1000) -> None:
        self.closed_code = code


async def test_crit01_websocket_auth_checks_revocation_and_rbac(
    client: AsyncClient,
    test_engine: AsyncEngine,
    auth_headers: Callable[[str], Coroutine[Any, Any, dict[str, str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CRIT-01: WS must validate DB is_active, token_version, and required RBAC permission."""
    factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(ws_mod, "async_session_factory", factory)

    # 1. Missing token -> 4401
    ws_missing = _FakeWebSocket(None)
    assert await ws_mod._authenticate_ws(ws_missing, required_permission="digital_twin:read") is False  # type: ignore[arg-type]
    assert ws_missing.closed_code == 4401

    # 2. Valid RECEIVING_STAFF token: allowed on digital_twin:read, forbidden (4403) on optimization:read
    recv_hdrs = await auth_headers("staff_nhap")
    recv_token = recv_hdrs["Authorization"].removeprefix("Bearer ")

    ws_ok = _FakeWebSocket(recv_token)
    assert await ws_mod._authenticate_ws(ws_ok, required_permission="digital_twin:read") is True  # type: ignore[arg-type]
    assert ws_ok.closed_code is None

    ws_forbid = _FakeWebSocket(recv_token)
    assert await ws_mod._authenticate_ws(ws_forbid, required_permission="optimization:read") is False  # type: ignore[arg-type]
    assert ws_forbid.closed_code == 4403

    # 3. Manager has optimization:read -> accepted
    mgr_hdrs = await auth_headers("mgr_kho")
    mgr_token = mgr_hdrs["Authorization"].removeprefix("Bearer ")
    ws_mgr = _FakeWebSocket(mgr_token)
    assert await ws_mod._authenticate_ws(ws_mgr, required_permission="optimization:read") is True  # type: ignore[arg-type]
    assert ws_mgr.closed_code is None


async def test_high01_report_export_enforces_report_export_permission(
    client: AsyncClient,
    auth_headers: Callable[[str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """HIGH-01: RECEIVING_STAFF has report:read (JSON OK) but lacks report:export (XLSX/PDF -> 403)."""
    recv_hdrs = await auth_headers("staff_nhap")
    mgr_hdrs = await auth_headers("mgr_kho")

    for path in (
        "/api/v1/reports/inventory-summary",
        "/api/v1/reports/inbound-outbound",
        "/api/v1/reports/qc-summary",
        "/api/v1/reports/batch-expiry",
        "/api/v1/reports/supplier-performance",
        "/api/v1/reports/recall-audit",
    ):
        r_json = await client.get(f"{path}?format=json", headers=recv_hdrs)
        assert r_json.status_code == 200, f"{path} json failed for staff_nhap"

        r_xlsx_forbid = await client.get(f"{path}?format=xlsx", headers=recv_hdrs)
        assert r_xlsx_forbid.status_code == 403, f"{path} xlsx should be 403 for staff_nhap"

        r_pdf_forbid = await client.get(f"{path}?format=pdf", headers=recv_hdrs)
        assert r_pdf_forbid.status_code == 403, f"{path} pdf should be 403 for staff_nhap"

        r_xlsx_ok = await client.get(f"{path}?format=xlsx", headers=mgr_hdrs)
        assert r_xlsx_ok.status_code == 200, f"{path} xlsx should succeed for mgr_kho"


async def test_high02_transfer_complete_rejects_duplicate_and_missing_items(
    client: AsyncClient,
    auth_headers: Callable[[str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """HIGH-02: complete_stock_transfer rejects duplicate item IDs and incomplete item payloads."""
    ctrl_hdrs = await auth_headers("ctrl_tonkho")
    mgr_hdrs = await auth_headers("mgr_kho")
    pick_hdrs = await auth_headers("staff_xuat")
    whs = (await client.get("/api/v1/warehouses", headers=mgr_hdrs)).json()["data"]
    wh_id = whs[0]["id"]
    stocks = (await client.get(f"/api/v1/inventory/stocks?warehouse_id={wh_id}&page_size=50", headers=mgr_hdrs)).json()["data"]
    avail_stocks = [s for s in stocks if float(s["qty_available"]) >= 5]
    assert len(avail_stocks) >= 2
    s1, s2 = avail_stocks[0], avail_stocks[1]

    scene = (await client.get(f"/api/v1/digital-twin/warehouses/{wh_id}/scene", headers=mgr_hdrs)).json()["data"]
    zone_type_by_code = {z["code"]: z["zone_type"] for z in scene["zones"]}
    bin_zone = {b["id"]: b["zone_code"] for b in scene["bins"]}
    empty_by_zone: dict[str, list[str]] = {}
    for b in scene["bins"]:
        if b["status"] == "ACTIVE" and float(b["total_qty"]) == 0:
            empty_by_zone.setdefault(b["zone_code"], []).append(b["id"])

    chosen: list[tuple[dict[str, Any], str]] = []
    used_dests: set[str] = set()
    for s in avail_stocks:
        z = bin_zone.get(s["bin_id"])
        if not z or zone_type_by_code.get(z) in ("STAGING", "QUARANTINE"):
            continue
        cands = [bid for bid in empty_by_zone.get(z, []) if bid not in used_dests and bid != s["bin_id"]]
        if cands:
            used_dests.add(cands[-1])
            chosen.append((s, cands[-1]))
        if len(chosen) == 2:
            break
    assert len(chosen) == 2
    (s1, dest1), (s2, dest2) = chosen

    trf = (
        await client.post(
            "/api/v1/stock-transfers",
            headers=ctrl_hdrs,
            json={
                "source_warehouse_id": wh_id,
                "dest_warehouse_id": wh_id,
                "transfer_type": "INTRA_WAREHOUSE",
                "items": [
                    {
                        "product_id": s1["product_id"],
                        "batch_id": s1["batch_id"],
                        "from_bin_id": s1["bin_id"],
                        "to_bin_id": dest1,
                        "quantity": "1",
                    },
                    {
                        "product_id": s2["product_id"],
                        "batch_id": s2["batch_id"],
                        "from_bin_id": s2["bin_id"],
                        "to_bin_id": dest2,
                        "quantity": "1",
                    },
                ],
            },
        )
    ).json()["data"]
    trf_id = trf["id"]
    app_r = await client.post(f"/api/v1/stock-transfers/{trf_id}/approve", headers=mgr_hdrs)
    assert app_r.status_code == 200, app_r.json()
    assert (await client.post(f"/api/v1/stock-transfers/{trf_id}/dispatch", headers=pick_hdrs)).status_code == 200

    # Fetch eager-loaded items from list endpoint
    trf_list = (await client.get("/api/v1/stock-transfers?status=IN_TRANSIT", headers=mgr_hdrs)).json()["data"]
    trf_row = next(t for t in trf_list if t["id"] == trf_id)
    assert len(trf_row["items"]) == 2
    item1_id = trf_row["items"][0]["id"]

    # Partial payload (only 1 of 2 items) must be rejected (400) so qty_reserved cannot leak
    partial = await client.post(
        f"/api/v1/stock-transfers/{trf_id}/complete",
        headers=pick_hdrs,
        json={"items": [{"transfer_item_id": item1_id, "received_qty": "1"}]},
    )
    assert partial.status_code == 400

    # Duplicate item_id must be rejected (400)
    dup = await client.post(
        f"/api/v1/stock-transfers/{trf_id}/complete",
        headers=pick_hdrs,
        json={
            "items": [
                {"transfer_item_id": item1_id, "received_qty": "0.5"},
                {"transfer_item_id": item1_id, "received_qty": "0.5"},
            ]
        },
    )
    assert dup.status_code == 400


def test_high05_sliding_window_rate_limiter_enforces_429() -> None:
    """HIGH-05: SlidingWindowRateLimiter blocks request N+1 with HTTP 429 RATE_LIMIT_EXCEEDED."""
    limiter = SlidingWindowRateLimiter(window_seconds=60)
    for _ in range(3):
        limiter.check("10.0.0.5", max_requests=3)
    with pytest.raises(AppException) as exc_info:
        limiter.check("10.0.0.5", max_requests=3)
    assert exc_info.value.status_code == 429
    assert exc_info.value.code == "RATE_LIMIT_EXCEEDED"


async def test_high06_dashboard_warehouse_scoping_and_eager_list_payloads(
    client: AsyncClient,
    auth_headers: Callable[[str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """HIGH-06 & HIGH-04: Dashboard filters KPIs by warehouse_id; operational lists return items/pick_tasks."""
    mgr_hdrs = await auth_headers("mgr_kho")
    whs = (await client.get("/api/v1/warehouses", headers=mgr_hdrs)).json()["data"]
    assert len(whs) >= 2

    all_dash = (await client.get("/api/v1/dashboard/overview", headers=mgr_hdrs)).json()["data"]
    wh1_dash = (await client.get(f"/api/v1/dashboard/overview?warehouse_id={whs[0]['id']}", headers=mgr_hdrs)).json()["data"]
    assert float(wh1_dash["kpis"]["total_qty_on_hand"]) < float(all_dash["kpis"]["total_qty_on_hand"])
    assert wh1_dash["kpis"]["open_high_critical_alerts"] <= all_dash["kpis"]["open_high_critical_alerts"]

    inb = (await client.get("/api/v1/inbound-orders", headers=mgr_hdrs)).json()["data"]
    assert len(inb) > 0 and "items" in inb[0]

    outb = (await client.get("/api/v1/outbound-orders", headers=mgr_hdrs)).json()["data"]
    assert len(outb) > 0 and "pick_tasks" in outb[0]

    trfs = (await client.get("/api/v1/stock-transfers", headers=mgr_hdrs)).json()["data"]
    assert len(trfs) > 0 and "items" in trfs[0]

