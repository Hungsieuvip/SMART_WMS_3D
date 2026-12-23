"""Integration tests for Modules 8-10: Batches, QR Traceability, 2-Step Recall & Inventory."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest


@pytest.mark.asyncio
async def test_batch_qr_generation_and_traceability(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")

    # List batches & grab LOT-202609-001
    resp = await client.get("/api/v1/batches?search=LOT-202609-001", headers=mgr_hdr)
    assert resp.status_code == 200
    b = resp.json()["data"][0]
    assert b["batch_code"] == "LOT-202609-001"

    # QR PNG generation requires traceability:qr_generate (PICKING_DISPATCH_STAFF -> 403, MGR -> 200 PNG)
    assert (await client.get(f"/api/v1/batches/{b['id']}/qr", headers=pick_hdr)).status_code == 403
    qr_resp = await client.get(f"/api/v1/batches/{b['id']}/qr", headers=mgr_hdr)
    assert qr_resp.status_code == 200
    assert qr_resp.headers["content-type"] == "image/png"
    assert qr_resp.content[:4] == b"\x89PNG"

    # Trace by QR token returns full forward + backward genealogy
    trace = await client.get(f"/api/v1/traceability/qr/{b['qr_token']}", headers=pick_hdr)
    assert trace.status_code == 200
    tdata = trace.json()["data"]
    assert tdata["batch"]["batch_code"] == "LOT-202609-001"
    assert tdata["product"]["sku"] == "SKU-PHM-001"
    assert len(tdata["timeline"]) >= 3
    assert len(tdata["backward"]["inbound_orders"]) >= 1
    assert len(tdata["forward"]["outbound_orders"]) >= 1


@pytest.mark.asyncio
async def test_two_step_batch_recall_with_maker_checker(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    qc_hdr = await auth_headers("qc_vien", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")

    # Pick a RELEASED batch with available stock: LOT-202609-004 (500 on_hand, 0 reserved)
    b_resp = await client.get("/api/v1/batches?search=LOT-202609-004", headers=qc_hdr)
    batch = b_resp.json()["data"][0]

    # Step 1: QC_INSPECTOR initiates recall -> immediately quarantines 500 available units!
    init_resp = await client.post(
        "/api/v1/traceability/recalls",
        headers=qc_hdr,
        json={
            "batch_id": batch["id"],
            "severity": "CRITICAL",
            "reason": "Phát hiện nghi ngờ nhiễm khuẩn trong kiểm nghiệm bổ sung",
        },
    )
    assert init_resp.status_code == 201
    recall_data = init_resp.json()["data"]
    assert recall_data["status"] == "OPEN"
    assert recall_data["held_qty"] == "500.000"

    # Verify stock is now 100% quarantined (0 available)
    stk_resp = await client.get(f"/api/v1/inventory/stocks?batch_id={batch['id']}", headers=mgr_hdr)
    assert stk_resp.json()["data"][0]["qty_available"] == "0.000"
    assert stk_resp.json()["data"][0]["qty_quarantined"] == "500.000"

    # Step 2: WAREHOUSE_MANAGER approves recall (Maker-Checker satisfied: qc_vien != mgr_kho)
    appr = await client.post(
        f"/api/v1/traceability/recalls/{recall_data['id']}/approve",
        headers=mgr_hdr,
    )
    assert appr.status_code == 200
    assert appr.json()["data"]["batch_status"] == "RECALLED"
    assert appr.json()["data"]["impacts_count"] >= 1


@pytest.mark.asyncio
async def test_inventory_summary_and_adjustment_maker_checker(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")

    # Verify baseline reconciliation summary
    summ = await client.get("/api/v1/inventory/summary", headers=ctrl_hdr)
    assert summ.status_code == 200
    assert summ.json()["data"]["total_qty_on_hand"] == "18500.000"
    assert summ.json()["data"]["total_qty_available"] == "14450.000"

    # Pick a stock row and create an adjustment as ctrl_tonkho
    stks = (await client.get("/api/v1/inventory/stocks?only_available=true", headers=ctrl_hdr)).json()["data"]
    target = stks[0]
    new_counted = str(float(target["qty_on_hand"]) + 10)

    adj_resp = await client.post(
        "/api/v1/inventory/adjustments",
        headers=ctrl_hdr,
        json={
            "bin_id": target["bin_id"],
            "batch_id": target["batch_id"],
            "adjustment_type": "CYCLE_COUNT",
            "counted_qty": new_counted,
            "reason": "Kiểm kê thực tế dư 10 đơn vị",
        },
    )
    assert adj_resp.status_code == 201
    adj_id = adj_resp.json()["data"]["id"]

    # WAREHOUSE_MANAGER approves -> stock updates & summary rises by 10!
    appr = await client.post(f"/api/v1/inventory/adjustments/{adj_id}/approve", headers=mgr_hdr)
    assert appr.status_code == 200
    summ_after = (await client.get("/api/v1/inventory/summary", headers=ctrl_hdr)).json()["data"]
    assert summ_after["total_qty_on_hand"] == "18510.000"
