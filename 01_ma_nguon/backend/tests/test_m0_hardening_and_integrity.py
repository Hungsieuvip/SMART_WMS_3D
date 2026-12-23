"""Milestone M0 regression, concurrency, multi-worker WS, traceability & security tests."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable, Coroutine
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.ws import _authenticate_ws_ticket
from app.application.services.batch_inventory_service import lock_stocks_canonical
from app.core.config import get_settings
from app.core.feature_flags import is_feature_enabled
from app.core.logging import SensitiveDataFilter
from app.domain.exceptions import UnauthorizedException
from app.infrastructure.db.models import (
    Alert,
    Batch,
    InventoryAdjustment,
    InventoryStock,
    OutboundOrder,
    PickTask,
    Warehouse,
    WarehouseBin,
    WarehouseRack,
)
from app.infrastructure.exporters import _safe_excel_cell, export_rows_to_pdf
from app.infrastructure.websocket.connection_manager import ConnectionManager


class _FakeWebSocket:
    """Minimal in-memory WebSocket stub for testing multi-worker PG LISTEN/NOTIFY fan-out."""

    def __init__(self) -> None:
        self.accepted = False
        self.messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, payload: dict[str, Any]) -> None:
        self.messages.append(payload)


# ==============================================================================
# 1. INVENTORY INTEGRITY: QC OVERRIDE, BATCH DEPLETION, SPLIT-LOT TRACEABILITY
# ==============================================================================


@pytest.mark.asyncio
async def test_m0_qc_override_synchronizes_quarantined_stock(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """QC override FAIL -> PASS releases quarantined stock; PASS -> FAIL re-quarantines it."""
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    recv_hdr = await auth_headers("staff_nhap", "Password123!")
    qc_hdr = await auth_headers("qc_vien", "Password123!")

    wh_hcm = next(
        w for w in (await client.get("/api/v1/warehouses", headers=mgr_hdr)).json()["data"] if w["code"] == "WH-HCM-01"
    )
    sup = (await client.get("/api/v1/suppliers?search=SUP-PHARMA-01", headers=mgr_hdr)).json()["data"][0]
    prod = (await client.get("/api/v1/products?search=SKU-PHM-001", headers=mgr_hdr)).json()["data"][0]
    bins = (await client.get(f"/api/v1/bins?warehouse_id={wh_hcm['id']}", headers=mgr_hdr)).json()["data"]
    qrt_bin = next(b for b in bins if b["bin_type"] == "QUARANTINE" and b["status"] == "ACTIVE")

    inb = await client.post(
        "/api/v1/inbound-orders",
        headers=ctrl_hdr,
        json={
            "warehouse_id": wh_hcm["id"],
            "supplier_id": sup["id"],
            "expected_date": "2026-12-05",
            "items": [{"product_id": prod["id"], "expected_qty": "25", "unit_price": "100000"}],
        },
    )
    assert inb.status_code == 201
    inb_id = inb.json()["data"]["id"]
    item_id = inb.json()["data"]["item_ids"][0]
    assert (await client.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)).status_code == 200

    rec = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/receive",
        headers=recv_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": item_id,
                    "received_qty": "25",
                    "batch_code": "LOT-M0-QCOVR-01",
                    "manufactured_date": "2026-11-01",
                    "expiry_date": "2027-11-01",
                    "staging_bin_id": qrt_bin["id"],
                }
            ]
        },
    )
    assert rec.status_code == 200
    batch_id = rec.json()["data"]["batches"][0]["batch_id"]

    # Initial QC FAIL -> stock stays quarantined
    qc_res = await client.post(
        "/api/v1/qc-inspections",
        headers=qc_hdr,
        json={
            "batch_id": batch_id,
            "warehouse_id": wh_hcm["id"],
            "bin_id": qrt_bin["id"],
            "reference_type": "INBOUND",
            "reference_id": inb_id,
            "inspected_qty": "25",
            "passed_qty": "0",
            "failed_qty": "25",
            "result": "FAIL",
        },
    )
    assert qc_res.status_code == 201
    qc_id = qc_res.json()["data"]["id"]

    stk = await db_session.scalar(
        select(InventoryStock)
        .where(InventoryStock.batch_id == uuid.UUID(batch_id))
        .execution_options(populate_existing=True)
    )
    assert stk is not None and stk.qty_quarantined == Decimal("25.000")

    # Manager overrides FAIL -> PASS -> quarantined stock MUST drop to 0
    ovr_pass = await client.post(
        f"/api/v1/qc-inspections/{qc_id}/override",
        headers=mgr_hdr,
        json={
            "new_result": "PASS",
            "passed_qty": "25",
            "failed_qty": "0",
            "override_reason": "Tái kiểm nghiệm phòng lab đạt chuẩn GMP",
        },
    )
    assert ovr_pass.status_code == 200
    stk = await db_session.scalar(
        select(InventoryStock)
        .where(InventoryStock.batch_id == uuid.UUID(batch_id))
        .execution_options(populate_existing=True)
    )
    assert stk is not None and stk.qty_quarantined == Decimal("0.000")
    assert stk.qty_available == Decimal("25.000")

    # Override back PASS -> FAIL -> stock MUST re-quarantine to 25
    ovr_fail = await client.post(
        f"/api/v1/qc-inspections/{qc_id}/override",
        headers=mgr_hdr,
        json={
            "new_result": "FAIL",
            "passed_qty": "0",
            "failed_qty": "25",
            "override_reason": "Phát hiện lỗi bao bì khi tái kiểm tra lần 2",
        },
    )
    assert ovr_fail.status_code == 200
    stk = await db_session.scalar(
        select(InventoryStock)
        .where(InventoryStock.batch_id == uuid.UUID(batch_id))
        .execution_options(populate_existing=True)
    )
    assert stk is not None and stk.qty_quarantined == Decimal("25.000")


@pytest.mark.asyncio
async def test_m0_split_lot_fefo_traceability_depletion_and_recall_cancels_picks(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Verify split-lot FEFO pick records BOTH lots in traceability/recall, marks depleted lot DEPLETED,
    and recall initiation cancels open PickTasks and quarantines reserved stock."""
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    recv_hdr = await auth_headers("staff_nhap", "Password123!")
    qc_hdr = await auth_headers("qc_vien", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")

    wh_hcm = next(
        w for w in (await client.get("/api/v1/warehouses", headers=mgr_hdr)).json()["data"] if w["code"] == "WH-HCM-01"
    )
    sup = (await client.get("/api/v1/suppliers?search=SUP-PHARMA-01", headers=mgr_hdr)).json()["data"][0]
    cats = (await client.get("/api/v1/categories", headers=mgr_hdr)).json()["data"]
    # Create a dedicated fresh product so FEFO picks ONLY our 2 controlled lots
    cold_cat = next((c for c in cats if c.get("storage_requirement") == "COLD"), cats[0])
    prod_resp = await client.post(
        "/api/v1/products",
        headers=mgr_hdr,
        json={
            "sku": "SKU-M0-SPLIT-01",
            "name": "Sản phẩm kiểm thử FEFO 2 lô",
            "category_id": cold_cat["id"],
            "storage_type": "COLD",
            "uom": "Hộp",
            "unit_weight_kg": "0.500",
            "unit_volume_m3": "0.00200",
            "min_stock_level": "5",
            "reorder_point": "20",
        },
    )
    assert prod_resp.status_code == 201
    prod_id = prod_resp.json()["data"]["id"]

    bins = (await client.get(f"/api/v1/bins?warehouse_id={wh_hcm['id']}", headers=mgr_hdr)).json()["data"]
    qrt_bins = [b for b in bins if b["bin_type"] == "QUARANTINE" and b["status"] == "ACTIVE" and "QRT02" in b["code"]]
    cold_bins = [b for b in bins if b["bin_type"] == "COLD" and b["status"] == "ACTIVE" and ("COLD03" in b["code"] or "COLD04" in b["code"])]
    assert len(qrt_bins) >= 2 and len(cold_bins) >= 2

    # Create 2-line inbound order -> receive 2 distinct batches (Lot A exp +20d qty 10, Lot B exp +40d qty 10)
    inb = await client.post(
        "/api/v1/inbound-orders",
        headers=ctrl_hdr,
        json={
            "warehouse_id": wh_hcm["id"],
            "supplier_id": sup["id"],
            "expected_date": "2026-12-05",
            "items": [
                {"product_id": prod_id, "expected_qty": "10", "unit_price": "100000"},
                {"product_id": prod_id, "expected_qty": "10", "unit_price": "100000"},
            ],
        },
    )
    assert inb.status_code == 201
    inb_id = inb.json()["data"]["id"]
    item_a, item_b = inb.json()["data"]["item_ids"]
    assert (await client.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)).status_code == 200

    exp_a = (date.today() + timedelta(days=20)).isoformat()
    exp_b = (date.today() + timedelta(days=40)).isoformat()
    rec = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/receive",
        headers=recv_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": item_a,
                    "received_qty": "10",
                    "batch_code": "LOT-M0-SPLIT-A",
                    "expiry_date": exp_a,
                    "staging_bin_id": qrt_bins[0]["id"],
                },
                {
                    "inbound_item_id": item_b,
                    "received_qty": "10",
                    "batch_code": "LOT-M0-SPLIT-B",
                    "expiry_date": exp_b,
                    "staging_bin_id": qrt_bins[1]["id"],
                },
            ]
        },
    )
    assert rec.status_code == 200
    batch_a_id = rec.json()["data"]["batches"][0]["batch_id"]
    batch_b_id = rec.json()["data"]["batches"][1]["batch_id"]

    # Pass QC for both lots & putaway to 2 distinct empty cold bins
    for bid, qbin in ((batch_a_id, qrt_bins[0]), (batch_b_id, qrt_bins[1])):
        qc = await client.post(
            "/api/v1/qc-inspections",
            headers=qc_hdr,
            json={
                "batch_id": bid,
                "warehouse_id": wh_hcm["id"],
                "bin_id": qbin["id"],
                "reference_type": "INBOUND",
                "reference_id": inb_id,
                "inspected_qty": "10",
                "passed_qty": "10",
                "failed_qty": "0",
                "result": "PASS",
            },
        )
        assert qc.status_code == 201, qc.text

    put = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/putaway",
        headers=recv_hdr,
        json={
            "allocations": [
                {"inbound_item_id": item_a, "from_bin_id": qrt_bins[0]["id"], "to_bin_id": cold_bins[0]["id"], "quantity": "10"},
                {"inbound_item_id": item_b, "from_bin_id": qrt_bins[1]["id"], "to_bin_id": cold_bins[1]["id"], "quantity": "10"},
            ]
        },
    )
    assert put.status_code == 200, put.text

    # Outbound for 15 units -> splits 10 from Lot A (depleted) + 5 from Lot B (5 left)
    out = await client.post(
        "/api/v1/outbound-orders",
        headers=ctrl_hdr,
        json={
            "warehouse_id": wh_hcm["id"],
            "picking_strategy": "FEFO",
            "items": [{"product_id": prod_id, "requested_qty": "15", "unit_price": "150000"}],
        },
    )
    assert out.status_code == 201
    out_id = out.json()["data"]["id"]
    out_code = out.json()["data"]["order_code"]
    assert (await client.post(f"/api/v1/outbound-orders/{out_id}/approve", headers=mgr_hdr)).status_code == 200
    alloc = await client.post(f"/api/v1/outbound-orders/{out_id}/allocate", headers=mgr_hdr)
    assert alloc.status_code == 200
    tasks = alloc.json()["data"]["pick_tasks"]
    assert len(tasks) == 2

    for t in tasks:
        comp = await client.post(
            f"/api/v1/outbound-orders/{out_id}/pick-tasks/{t['task_id']}/complete",
            headers=pick_hdr,
            json={"qty_picked": t["qty_to_pick"]},
        )
        assert comp.status_code == 200, comp.text

    disp = await client.post(f"/api/v1/outbound-orders/{out_id}/dispatch", headers=pick_hdr)
    assert disp.status_code == 200

    # Verify Lot A transitioned to DEPLETED (autoflush=False bug fixed!)
    lot_a = await db_session.scalar(
        select(Batch).where(Batch.id == uuid.UUID(batch_a_id)).execution_options(populate_existing=True)
    )
    assert lot_a is not None and lot_a.status == "DEPLETED"

    # Verify Lot B (2nd lot in split pick) is captured in BOTH traceability AND recall analysis!
    trace_b = await client.get("/api/v1/traceability/batches/LOT-M0-SPLIT-B", headers=mgr_hdr)
    assert trace_b.status_code == 200
    fwd_codes = [o["outbound_code"] for o in trace_b.json()["data"]["forward"]["outbound_orders"]]
    assert out_code in fwd_codes

    recall_ana = await client.get("/api/v1/optimization/recall-analysis/LOT-M0-SPLIT-B", headers=mgr_hdr)
    if is_feature_enabled("FEATURE_OPT_ADVANCED"):
        assert recall_ana.status_code == 200
        assert any(o["outbound_code"] == out_code for o in recall_ana.json()["data"]["affected_customers"])
    else:
        assert recall_ana.status_code == 404

    # Now create a 2nd outbound reserving remaining 5 units of Lot B -> initiate recall -> open PickTask MUST cancel & stock MUST quarantine!
    out2 = await client.post(
        "/api/v1/outbound-orders",
        headers=ctrl_hdr,
        json={
            "warehouse_id": wh_hcm["id"],
            "picking_strategy": "FEFO",
            "items": [{"product_id": prod_id, "requested_qty": "5", "unit_price": "150000"}],
        },
    )
    out2_id = out2.json()["data"]["id"]
    assert (await client.post(f"/api/v1/outbound-orders/{out2_id}/approve", headers=mgr_hdr)).status_code == 200
    assert (await client.post(f"/api/v1/outbound-orders/{out2_id}/allocate", headers=mgr_hdr)).status_code == 200

    rec_init = await client.post(
        "/api/v1/traceability/recalls",
        headers=qc_hdr,
        json={
            "batch_id": batch_b_id,
            "severity": "CRITICAL",
            "reason": "Thu hồi khẩn cấp kiểm thử hủy PickTask đang giữ chỗ",
        },
    )
    assert rec_init.status_code == 201
    recall_id = rec_init.json()["data"]["id"]

    # Open PickTask for out2 must now be CANCELLED, and Lot B remaining 5 units must be 100% quarantined with 0 reserved
    open_tasks_left = (
        await db_session.execute(
            select(PickTask)
            .where(PickTask.outbound_order_id == uuid.UUID(out2_id), PickTask.status != "CANCELLED")
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    assert len(open_tasks_left) == 0

    stk_b = await db_session.scalar(
        select(InventoryStock)
        .where(InventoryStock.batch_id == uuid.UUID(batch_b_id), InventoryStock.qty_on_hand > 0)
        .execution_options(populate_existing=True)
    )
    assert stk_b is not None
    assert stk_b.qty_reserved == Decimal("0.000")
    assert stk_b.qty_quarantined == Decimal("5.000")

    # Approve recall -> transitions to CONTAINED, creates outbound impact for Lot B and RECALL alert
    rec_appr = await client.post(f"/api/v1/traceability/recalls/{recall_id}/approve", headers=mgr_hdr)
    assert rec_appr.status_code == 200
    assert rec_appr.json()["data"]["status"] == "CONTAINED"
    recall_alert = await db_session.scalar(
        select(Alert).where(Alert.alert_type == "RECALL", Alert.batch_id == uuid.UUID(batch_b_id))
    )
    assert recall_alert is not None


# ==============================================================================
# 2. STOCK TRANSFER TRANSIT LOSS CONSERVATION & CANCEL
# ==============================================================================


@pytest.mark.asyncio
async def test_m0_stock_transfer_cancel_and_transit_loss_conservation(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Transfer cancel releases reserved stock; transit loss auto-posts LOSS adjustment preserving BC03 conservation."""
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")
    recv_hdr = await auth_headers("staff_nhap", "Password123!")

    whs = (await client.get("/api/v1/warehouses", headers=mgr_hdr)).json()["data"]
    wh_hcm = next(w for w in whs if w["code"] == "WH-HCM-01")
    wh_hn = next(w for w in whs if w["code"] == "WH-HN-02")

    stks = (
        await client.get(f"/api/v1/inventory/stocks?warehouse_id={wh_hcm['id']}&only_available=true&page_size=50", headers=mgr_hdr)
    ).json()["data"]
    prods = (await client.get("/api/v1/products?page_size=50", headers=mgr_hdr)).json()["data"]
    ambient_skus = {p["sku"] for p in prods if p["storage_type"] == "AMBIENT"}
    # Pick an AMBIENT stock row with >= 20 available units so it matches WH-HN-02 STANDARD bins
    src = next(s for s in stks if s["sku"] in ambient_skus and Decimal(s["qty_available"]) >= Decimal("20"))
    hn_bins = (await client.get(f"/api/v1/bins?warehouse_id={wh_hn['id']}", headers=mgr_hdr)).json()["data"]
    dest_bin = next(b for b in hn_bins if b["bin_type"] == "STANDARD" and "AMB03" in b["code"] and b["status"] == "ACTIVE")

    # A. Create -> Approve -> Cancel (must release reserved stock back to original)
    trf1 = await client.post(
        "/api/v1/stock-transfers",
        headers=ctrl_hdr,
        json={
            "source_warehouse_id": wh_hcm["id"],
            "dest_warehouse_id": wh_hn["id"],
            "transfer_type": "INTER_WAREHOUSE",
            "items": [
                {
                    "product_id": src["product_id"],
                    "batch_id": src["batch_id"],
                    "from_bin_id": src["bin_id"],
                    "to_bin_id": dest_bin["id"],
                    "quantity": "10",
                }
            ],
        },
    )
    assert trf1.status_code == 201
    t1_id = trf1.json()["data"]["id"]
    assert (await client.post(f"/api/v1/stock-transfers/{t1_id}/approve", headers=mgr_hdr)).status_code == 200
    canc = await client.post(f"/api/v1/stock-transfers/{t1_id}/cancel", headers=mgr_hdr)
    assert canc.status_code == 200
    assert canc.json()["data"]["status"] == "CANCELLED"

    # B. Create -> Approve -> Dispatch -> Complete with transit loss (sent 10, received 8 -> loss 2)
    trf2 = await client.post(
        "/api/v1/stock-transfers",
        headers=ctrl_hdr,
        json={
            "source_warehouse_id": wh_hcm["id"],
            "dest_warehouse_id": wh_hn["id"],
            "transfer_type": "INTER_WAREHOUSE",
            "items": [
                {
                    "product_id": src["product_id"],
                    "batch_id": src["batch_id"],
                    "from_bin_id": src["bin_id"],
                    "to_bin_id": dest_bin["id"],
                    "quantity": "10",
                }
            ],
        },
    )
    assert trf2.status_code == 201
    t2_id = trf2.json()["data"]["id"]
    t2_item_id = trf2.json()["data"]["item_ids"][0]
    assert (await client.post(f"/api/v1/stock-transfers/{t2_id}/approve", headers=mgr_hdr)).status_code == 200
    assert (await client.post(f"/api/v1/stock-transfers/{t2_id}/dispatch", headers=pick_hdr)).status_code == 200

    comp = await client.post(
        f"/api/v1/stock-transfers/{t2_id}/complete",
        headers=recv_hdr,
        json={"items": [{"transfer_item_id": t2_item_id, "received_qty": "8"}]},
    )
    assert comp.status_code == 200, comp.text
    assert comp.json()["data"]["variances"] == 1

    # Auto-posted LOSS adjustment must exist and BC03 conservation MUST stay balanced!
    loss_adj = await db_session.scalar(
        select(InventoryAdjustment).where(
            InventoryAdjustment.adjustment_type == "LOSS",
            InventoryAdjustment.delta_qty == Decimal("-2.000"),
            InventoryAdjustment.status == "APPROVED",
        )
    )
    assert loss_adj is not None

    bc03 = await client.get("/api/v1/reports/inbound-outbound", headers=mgr_hdr)
    assert bc03.status_code == 200
    assert bc03.json()["data"]["conservation_balanced"] is True


# ==============================================================================
# 3. SECURITY, SETTINGS VALIDATION, DIGITAL TWIN IDOR, EXPORTERS & LOGGING
# ==============================================================================


@pytest.mark.asyncio
async def test_m0_security_auth_logout_family_revocation_and_ws_ticket(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Verify: (1) oversized X-Request-ID sanitized, (2) refresh reuse revokes entire token family,
    (3) logout immediately invalidates access JWT, (4) short-lived WS ticket scopes channels."""
    # 1. Oversized/malicious X-Request-ID never crashes audit_logs VARCHAR(64)
    login_resp = await client.post(
        "/api/v1/auth/login",
        headers={"X-Request-ID": "X" * 200 + "\r\ninjected"},
        json={"username": "mgr_kho", "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    assert len(login_resp.headers["X-Request-ID"]) <= 64
    tokens_1 = login_resp.json()["data"]
    hdr_1 = {"Authorization": f"Bearer {tokens_1['access_token']}"}

    # 2. WS ticket endpoint issues channel-scoped ticket; valid channel passes, mismatch fails
    wh_id = (await client.get("/api/v1/warehouses", headers=hdr_1)).json()["data"][0]["id"]
    ticket_resp = await client.post(
        "/api/v1/auth/ws-ticket",
        headers=hdr_1,
        json={"channel": f"warehouse:{wh_id}"},
    )
    assert ticket_resp.status_code == 200
    ws_ticket = ticket_resp.json()["data"]["ticket"]

    # Validate ticket on matching channel vs wrong channel
    authed_user = await _authenticate_ws_ticket(ws_ticket, expected_channel=f"warehouse:{wh_id}")
    assert authed_user.username == "mgr_kho"
    with pytest.raises(UnauthorizedException):
        await _authenticate_ws_ticket(ws_ticket, expected_channel="alerts")

    # 3. Refresh token rotation + replay of old token MUST revoke the newly issued sibling token too!
    rot = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens_1["refresh_token"]})
    assert rot.status_code == 200
    tokens_2 = rot.json()["data"]

    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens_1["refresh_token"]})
    assert replay.status_code == 401

    # Sibling refresh token from the compromised family is now revoked!
    sibling_use = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens_2["refresh_token"]})
    assert sibling_use.status_code == 401

    # 4. Logout bumps token_version -> active access JWT immediately returns 401 on /auth/me
    out_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {tokens_2['access_token']}"},
        json={},
    )
    assert out_resp.status_code == 200
    after_logout = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens_2['access_token']}"},
    )
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_m0_settings_type_validation_opt_detail_and_layout_idor(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Verify strict typed settings validation, optimization run detail API, and Digital Twin IDOR + bin shift."""
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")

    # 1. String "false" MUST be rejected with 422 for boolean setting enforce_maker_checker
    bad_set = await client.put(
        "/api/v1/settings/enforce_maker_checker",
        headers=admin_hdr,
        json={"value": "false"},
    )
    assert bad_set.status_code == 422

    ok_set = await client.put(
        "/api/v1/settings/expiry_warning_days",
        headers=admin_hdr,
        json={"value": 45},
    )
    assert ok_set.status_code == 200
    assert ok_set.json()["data"]["value"] == 45

    # 2. Optimization run detail endpoint returns recommendations array
    whs = (await client.get("/api/v1/warehouses", headers=mgr_hdr)).json()["data"]
    wh_hcm = next(w for w in whs if w["code"] == "WH-HCM-01")
    wh_hn = next(w for w in whs if w["code"] == "WH-HN-02")

    run_resp = await client.post(
        "/api/v1/optimization/run",
        headers=mgr_hdr,
        json={"warehouse_id": wh_hcm["id"], "algorithm_type": "SLOTTING"},
    )
    assert run_resp.status_code == 201
    run_id = run_resp.json()["data"]["id"]
    detail_resp = await client.get(f"/api/v1/optimization/runs/{run_id}", headers=mgr_hdr)
    assert detail_resp.status_code == 200
    assert "recommendations" in detail_resp.json()["data"]
    assert isinstance(detail_resp.json()["data"]["recommendations"], list)

    # 3. Cross-warehouse IDOR on Digital Twin layout PATCH returns 403
    hn_rack = await db_session.scalar(
        select(WarehouseRack)
        .join(WarehouseRack.zone)
        .where(WarehouseRack.zone.has(warehouse_id=uuid.UUID(wh_hn["id"])))
        .limit(1)
    )
    assert hn_rack is not None
    idor = await client.patch(
        f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/layout",
        headers=mgr_hdr,
        json={"racks": [{"rack_id": str(hn_rack.id), "pos_x": "1.00", "pos_z": "1.00"}]},
    )
    assert idor.status_code == 403

    # 4. Valid rack move shifts child WarehouseBin.{pos_x, pos_z} by identical delta
    hcm_rack = await db_session.scalar(
        select(WarehouseRack)
        .join(WarehouseRack.zone)
        .where(WarehouseRack.zone.has(warehouse_id=uuid.UUID(wh_hcm["id"])))
        .limit(1)
    )
    assert hcm_rack is not None
    sample_bin = await db_session.scalar(
        select(WarehouseBin).join(WarehouseBin.level).where(WarehouseBin.level.has(rack_id=hcm_rack.id)).limit(1)
    )
    assert sample_bin is not None
    old_bx, old_bz = sample_bin.pos_x, sample_bin.pos_z
    new_rx, new_rz = hcm_rack.pos_x + Decimal("2.50"), hcm_rack.pos_z + Decimal("1.50")

    move_resp = await client.patch(
        f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/layout",
        headers=mgr_hdr,
        json={"racks": [{"rack_id": str(hcm_rack.id), "pos_x": str(new_rx), "pos_z": str(new_rz)}]},
    )
    assert move_resp.status_code == 200
    moved_bin = await db_session.scalar(
        select(WarehouseBin).where(WarehouseBin.id == sample_bin.id).execution_options(populate_existing=True)
    )
    assert moved_bin is not None
    assert moved_bin.pos_x == old_bx + Decimal("2.50")
    assert moved_bin.pos_z == old_bz + Decimal("1.50")


def test_m0_exporters_formula_sanitization_utf8_pdf_and_log_filter() -> None:
    """Verify Excel formula injection guard, multi-page Vietnamese UTF-8 PDF, and log args redaction."""
    # 1. OWASP Excel formula injection bypasses neutralized, pure negative numbers preserved
    assert _safe_excel_cell("=CMD|' /C calc'!A0").startswith("'")
    assert _safe_excel_cell("\t=SUM(A1:A2)").startswith("'")
    assert _safe_excel_cell(" =1+1").startswith("'")
    assert _safe_excel_cell("-1+1").startswith("'")
    assert _safe_excel_cell("+2+2").startswith("'")
    assert _safe_excel_cell("@SUM(1+1)").startswith("'")
    assert _safe_excel_cell("-120.000") == "-120.000"

    # 2. Multi-page Vietnamese UTF-8 PDF with 75 rows (exceeding legacy 50-row cap)
    rows = [[f"LOT-VN-{i:03d}", "Kho Hà Nội — Sản phẩm Kiểm định", "RELEASED", f"{i * 10}.000"] for i in range(75)]
    pdf_bytes = export_rows_to_pdf(
        "Báo cáo Tồn kho Tổng hợp — SmartWMS 3D",
        ["Mã Lô", "Mô tả tiếng Việt", "Trạng thái", "Số lượng"],
        rows,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert pdf_bytes.count(b"/Type /Page\n") + pdf_bytes.count(b"/Type /Page ") >= 2

    # 3. SensitiveDataFilter redacts both msg and parameterized args
    flt = SensitiveDataFilter()
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Auth header=%s payload=%s",
        args=("Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig", {"password": "Password123!"}),
        exc_info=None,
    )
    assert flt.filter(rec) is True
    rendered = rec.getMessage()
    assert "eyJhbGciOiJIUzI1NiJ9" not in rendered
    assert "Password123!" not in rendered
    assert "[REDACTED]" in rendered


# ==============================================================================
# 4. CONCURRENCY LOCKING & MULTI-WORKER PG LISTEN/NOTIFY FAN-OUT
# ==============================================================================


@pytest.mark.asyncio
async def test_m0_canonical_stock_lock_and_header_for_update_isolation(test_engine: AsyncEngine) -> None:
    """Verify two concurrent DB connections enforce header FOR UPDATE and deadlock-free canonical stock locks."""
    factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    # Fetch 2 existing stocks and 1 existing outbound order
    async with factory() as s0:
        stocks = (await s0.execute(select(InventoryStock).limit(2))).scalars().all()
        oo = await s0.scalar(select(OutboundOrder).limit(1))
        assert len(stocks) == 2 and oo is not None
        pair_a = (stocks[0].bin_id, stocks[0].batch_id)
        pair_b = (stocks[1].bin_id, stocks[1].batch_id)
        oo_id = oo.id

    # A. Header FOR UPDATE blocks concurrent NOWAIT acquisition cleanly
    async with test_engine.connect() as c1, test_engine.connect() as c2:
        t1 = await c1.begin()
        t2 = await c2.begin()
        try:
            s1 = AsyncSession(bind=c1, expire_on_commit=False)
            s2 = AsyncSession(bind=c2, expire_on_commit=False)
            await s1.scalar(select(OutboundOrder).where(OutboundOrder.id == oo_id).with_for_update())
            with pytest.raises(DBAPIError):
                await s2.scalar(select(OutboundOrder).where(OutboundOrder.id == oo_id).with_for_update(nowait=True))
        finally:
            await t2.rollback()
            await t1.rollback()

    # B. Opposite-order lock_stocks_canonical across 2 connections produces zero deadlock
    async def _worker_lock(pairs: list[tuple[uuid.UUID, uuid.UUID]], hold_sec: float) -> int:
        async with test_engine.connect() as conn:
            trans = await conn.begin()
            try:
                sess = AsyncSession(bind=conn, expire_on_commit=False)
                locked = await lock_stocks_canonical(sess, pairs)
                if hold_sec > 0:
                    await asyncio.sleep(hold_sec)
                return len(locked)
            finally:
                await trans.rollback()

    res1, res2 = await asyncio.gather(
        _worker_lock([pair_b, pair_a], 0.15),
        _worker_lock([pair_a, pair_b], 0.0),
    )
    assert res1 == 2 and res2 == 2


@pytest.mark.asyncio
async def test_m0_multi_worker_pg_listen_notify_cross_worker_delivery(test_engine: AsyncEngine) -> None:
    """Two independent ConnectionManager instances share realtime broadcasts via PG LISTEN/NOTIFY."""
    db_url = get_settings().test_database_url
    async with async_sessionmaker(bind=test_engine, class_=AsyncSession)() as s0:
        wh = await s0.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        assert wh is not None
        wh_id = wh.id
        orig_seq = wh.scene_sequence

    test_factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)
    worker_a = ConnectionManager(session_factory=test_factory)
    worker_b = ConnectionManager(session_factory=test_factory)
    fake_ws = _FakeWebSocket()

    await worker_a.start_pg_listener(db_url)
    await worker_b.start_pg_listener(db_url)
    try:
        await worker_b.connect_warehouse(str(wh_id), fake_ws)  # type: ignore[arg-type]
        await worker_a.broadcast_warehouse(
            wh_id,
            "STOCK_UPDATED",
            {"bin_id": str(uuid.uuid4()), "batch_id": str(uuid.uuid4()), "qty_delta": "10.000"},
        )
        # Wait up to 2s for PG NOTIFY delivery to Worker B's socket
        for _ in range(40):
            if fake_ws.messages:
                break
            await asyncio.sleep(0.05)

        assert len(fake_ws.messages) == 1
        assert fake_ws.messages[0]["event"] == "STOCK_UPDATED"
        assert fake_ws.messages[0]["sequence"] == orig_seq + 1
    finally:
        await worker_a.stop_pg_listener()
        await worker_b.stop_pg_listener()
        # Restore warehouses.scene_sequence cleanly
        async with test_engine.begin() as conn:
            await conn.execute(
                text("UPDATE warehouses SET scene_sequence = :seq WHERE id = :wid"),
                {"seq": orig_seq, "wid": wh_id},
            )

