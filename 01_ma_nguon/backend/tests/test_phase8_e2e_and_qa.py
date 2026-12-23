"""Phase 8: Comprehensive End-to-End Scenarios (1-5) & Adversarial QA Test Suite.

Covers:
- Scenario 1: Create Product -> Inbound -> Batch -> QC -> Putaway -> Inventory -> 3D Digital Twin
- Scenario 2: Search Batch on 3D Scene -> Timeline -> QR Scan & PNG Label
- Scenario 3: Sales Order -> Outbound FEFO -> Pick -> Dispatch -> Inventory -> 3D Digital Twin
- Scenario 4: 2-Phase Stock Transfer -> Source/Dest Confirmation -> History -> 3D Digital Twin
- Scenario 5: Defective Batch -> QC Fail / Quarantine -> 2-Step Recall -> Downstream Impact & 3D
- Special QA: Concurrency Race Condition, Duplicate Transactions, Permission Bypass Matrix,
              Invalid Requests / 404 / 422, and Hot-Path Performance Benchmarks.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable, Coroutine
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.dependencies.auth import CurrentUser
from app.application.services import operations_service as ops_svc
from app.core.feature_flags import is_feature_enabled
from app.domain.exceptions import InsufficientStockException
from app.infrastructure.db.models import (
    Batch,
    InventoryStock,
    OutboundOrder,
    OutboundOrderItem,
    Product,
    Warehouse,
)


async def _get_wh_hcm(client: httpx.AsyncClient, hdr: dict[str, str]) -> dict[str, Any]:
    whs = (await client.get("/api/v1/warehouses", headers=hdr)).json()["data"]
    return next(w for w in whs if w["code"] == "WH-HCM-01")


@pytest.mark.asyncio
async def test_scenario_1_and_2_product_inbound_3d_sync_and_qr_traceability(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Scenario 1 + 2: Product -> Inbound -> Batch -> QC -> Putaway -> 3D Scene -> QR & Timeline."""
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    recv_hdr = await auth_headers("staff_nhap", "Password123!")
    qc_hdr = await auth_headers("qc_vien", "Password123!")

    wh_hcm = await _get_wh_hcm(client, mgr_hdr)
    cats = (await client.get("/api/v1/categories", headers=mgr_hdr)).json()["data"]
    cold_cat = next(c for c in cats if c["code"] == "CAT-PHARMA")
    sup = (await client.get("/api/v1/suppliers?search=SUP-PHARMA-01", headers=mgr_hdr)).json()["data"][0]

    # 1. Create brand new Product
    sku = f"SKU-P8-{uuid.uuid4().hex[:6].upper()}"
    p_resp = await client.post(
        "/api/v1/products",
        headers=mgr_hdr,
        json={
            "sku": sku,
            "name": "Thuốc Kiểm Thử Phase 8",
            "category_id": cold_cat["id"],
            "default_supplier_id": sup["id"],
            "uom": "BOX",
            "unit_weight_kg": "0.500",
            "unit_volume_m3": "0.00300",
            "storage_type": "COLD",
            "abc_class": "A",
            "tracking_strategy": "FEFO",
        },
    )
    assert p_resp.status_code == 201
    prod_id = p_resp.json()["data"]["id"]

    # 2. Inbound Create -> Confirm -> Receive -> QC PASS -> Putaway
    bins = (await client.get(f"/api/v1/bins?warehouse_id={wh_hcm['id']}", headers=mgr_hdr)).json()["data"]
    qrt_bin = next(b for b in bins if b["bin_type"] == "QUARANTINE" and b["status"] == "ACTIVE")
    cold_bin = next(b for b in bins if b["bin_type"] == "COLD" and b["code"].endswith("L4-B02"))

    inb = await client.post(
        "/api/v1/inbound-orders",
        headers=ctrl_hdr,
        json={
            "warehouse_id": wh_hcm["id"],
            "supplier_id": sup["id"],
            "expected_date": "2026-12-02",
            "items": [{"product_id": prod_id, "expected_qty": "60", "unit_price": "250000"}],
        },
    )
    assert inb.status_code == 201
    inb_id = inb.json()["data"]["id"]
    item_id = inb.json()["data"]["item_ids"][0]
    assert (await client.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)).status_code == 200

    bcode = f"LOT-P8-{uuid.uuid4().hex[:6].upper()}"
    rec = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/receive",
        headers=recv_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": item_id,
                    "received_qty": "60",
                    "batch_code": bcode,
                    "manufactured_date": "2026-11-10",
                    "expiry_date": "2027-11-10",
                    "staging_bin_id": qrt_bin["id"],
                }
            ]
        },
    )
    assert rec.status_code == 200
    batch_id = rec.json()["data"]["batches"][0]["batch_id"]
    qr_token = rec.json()["data"]["batches"][0]["qr_token"]

    qc = await client.post(
        "/api/v1/qc-inspections",
        headers=qc_hdr,
        json={
            "batch_id": batch_id,
            "warehouse_id": wh_hcm["id"],
            "bin_id": qrt_bin["id"],
            "reference_type": "INBOUND",
            "reference_id": inb_id,
            "inspected_qty": "60",
            "passed_qty": "60",
            "failed_qty": "0",
            "result": "PASS",
        },
    )
    assert qc.status_code == 201

    put = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/putaway",
        headers=recv_hdr,
        json={
            "allocations": [
                {
                    "inbound_item_id": item_id,
                    "from_bin_id": qrt_bin["id"],
                    "to_bin_id": cold_bin["id"],
                    "quantity": "60",
                }
            ]
        },
    )
    assert put.status_code == 200

    # 3. Verify 3D Digital Twin Scene immediately shows the new batch in cold_bin!
    scene = (await client.get(f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/scene", headers=mgr_hdr)).json()["data"]
    twin_bin = next(b for b in scene["bins"] if b["id"] == cold_bin["id"])
    assert any(bat["batch_code"] == bcode and bat["qty_on_hand"] == "60.000" for bat in twin_bin["batches"])

    # 4. Scenario 2: Trace by QR Token & Timeline verification + PNG QR label
    trace = (await client.get(f"/api/v1/traceability/qr/{qr_token}", headers=mgr_hdr)).json()["data"]
    assert trace["batch"]["batch_code"] == bcode
    assert trace["product"]["sku"] == sku
    ev_types = [e["event_type"] for e in trace["timeline"]]
    assert ev_types == ["RECEIVED", "QC_PASSED", "PUTAWAY"]

    qr_png = await client.get(f"/api/v1/batches/{batch_id}/qr", headers=mgr_hdr)
    assert qr_png.status_code == 200 and qr_png.content[:4] == b"\x89PNG"


@pytest.mark.asyncio
async def test_scenario_3_order_fefo_outbound_and_3d_sync(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Scenario 3: Sales Order -> FEFO Allocate -> Pick -> Dispatch -> Inventory & 3D Sync."""
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")

    wh_hcm = await _get_wh_hcm(client, mgr_hdr)
    prod = (await client.get("/api/v1/products?search=SKU-PHM-001", headers=mgr_hdr)).json()["data"][0]

    # Snapshot 3D total qty for LOT-202609-001 BEFORE dispatch
    scene_before = (await client.get(f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/scene", headers=mgr_hdr)).json()["data"]
    qty_before = sum(
        Decimal(bat["qty_on_hand"])
        for b in scene_before["bins"]
        for bat in b["batches"]
        if bat["batch_code"] == "LOT-202609-001"
    )

    so_id: str | None = None
    so_item_id: str | None = None
    if is_feature_enabled("FEATURE_SALES_ORDERS"):
        so = await client.post(
            "/api/v1/sales-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": wh_hcm["id"],
                "customer_name": "Bệnh viện Scenario 3",
                "customer_code": "CUS-SC3",
                "shipping_address": "Q.1, TP.HCM",
                "due_date": "2026-12-12",
                "items": [{"product_id": prod["id"], "ordered_qty": "30", "unit_price": "450000"}],
            },
        )
        assert so.status_code == 201
        so_id = so.json()["data"]["id"]
        so_item_id = so.json()["data"]["item_ids"][0]

    oo_item: dict[str, Any] = {"product_id": prod["id"], "requested_qty": "30", "unit_price": "450000"}
    if so_item_id is not None:
        oo_item["sales_order_item_id"] = so_item_id
    oo_payload: dict[str, Any] = {
        "warehouse_id": wh_hcm["id"],
        "picking_strategy": "FEFO",
        "items": [oo_item],
    }
    if so_id is not None:
        oo_payload["sales_order_id"] = so_id

    oo = await client.post(
        "/api/v1/outbound-orders",
        headers=ctrl_hdr,
        json=oo_payload,
    )
    oo_id = oo.json()["data"]["id"]
    assert (await client.post(f"/api/v1/outbound-orders/{oo_id}/approve", headers=mgr_hdr)).status_code == 200
    alloc = (await client.post(f"/api/v1/outbound-orders/{oo_id}/allocate", headers=mgr_hdr)).json()["data"]
    task_id = alloc["pick_tasks"][0]["task_id"]
    assert alloc["pick_tasks"][0]["batch_code"] == "LOT-202609-001"

    assert (
        await client.post(
            f"/api/v1/outbound-orders/{oo_id}/pick-tasks/{task_id}/complete",
            headers=pick_hdr,
            json={"qty_picked": "30"},
        )
    ).status_code == 200
    assert (await client.post(f"/api/v1/outbound-orders/{oo_id}/dispatch", headers=pick_hdr)).status_code == 200

    # Verify 3D Digital Twin Scene decreased by EXACTLY 30
    scene_after = (await client.get(f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/scene", headers=mgr_hdr)).json()["data"]
    qty_after = sum(
        Decimal(bat["qty_on_hand"])
        for b in scene_after["bins"]
        for bat in b["batches"]
        if bat["batch_code"] == "LOT-202609-001"
    )
    assert qty_before - qty_after == Decimal("30")


@pytest.mark.asyncio
async def test_scenario_4_transfer_and_3d_sync(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Scenario 4: Transfer -> Source Confirm -> Dest Confirm -> History -> 3D Sync."""
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")
    recv_hdr = await auth_headers("staff_nhap", "Password123!")

    stks = (await client.get("/api/v1/inventory/stocks?only_available=true", headers=mgr_hdr)).json()["data"]
    src = next(s for s in stks if s["sku"] == "SKU-AMB-005")
    bins = (await client.get(f"/api/v1/bins?warehouse_id={src['warehouse_id']}&bin_type=STANDARD", headers=mgr_hdr)).json()["data"]
    dst = next(b for b in bins if b["id"] != src["bin_id"] and b["status"] == "ACTIVE" and "AMB05" in b["code"])

    trf = await client.post(
        "/api/v1/stock-transfers",
        headers=ctrl_hdr,
        json={
            "source_warehouse_id": src["warehouse_id"],
            "dest_warehouse_id": src["warehouse_id"],
            "transfer_type": "INTRA_WAREHOUSE",
            "items": [
                {
                    "product_id": src["product_id"],
                    "batch_id": src["batch_id"],
                    "from_bin_id": src["bin_id"],
                    "to_bin_id": dst["id"],
                    "quantity": "15",
                }
            ],
        },
    )
    trf_id = trf.json()["data"]["id"]
    ti_id = trf.json()["data"]["item_ids"][0]
    assert (await client.post(f"/api/v1/stock-transfers/{trf_id}/approve", headers=mgr_hdr)).status_code == 200
    assert (await client.post(f"/api/v1/stock-transfers/{trf_id}/dispatch", headers=pick_hdr)).status_code == 200
    assert (
        await client.post(
            f"/api/v1/stock-transfers/{trf_id}/complete",
            headers=recv_hdr,
            json={"items": [{"transfer_item_id": ti_id, "received_qty": "15"}]},
        )
    ).status_code == 200

    # Verify 3D Scene shows 15 units in dst bin
    scene = (await client.get(f"/api/v1/digital-twin/warehouses/{src['warehouse_id']}/scene", headers=mgr_hdr)).json()["data"]
    dst_twin = next(b for b in scene["bins"] if b["id"] == dst["id"])
    assert any(bat["batch_id"] == src["batch_id"] and bat["qty_on_hand"] == "15.000" for bat in dst_twin["batches"])


@pytest.mark.asyncio
async def test_scenario_5_defective_quarantine_recall_and_3d_state(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Scenario 5: Defective batch -> Quarantine -> 2-Step Recall -> Downstream Impact & 3D."""
    qc_hdr = await auth_headers("qc_vien", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")

    # Use LOT-202610-005 (RELEASED in WH-HCM-01)
    bat = (await client.get("/api/v1/batches?search=LOT-202610-005", headers=qc_hdr)).json()["data"][0]
    rcl = await client.post(
        "/api/v1/traceability/recalls",
        headers=qc_hdr,
        json={"batch_id": bat["id"], "severity": "CRITICAL", "reason": "Phát hiện lỗi bao bì hàng loạt trên dây chuyền"},
    )
    assert rcl.status_code == 201
    rcl_id = rcl.json()["data"]["id"]

    # Maker-Checker check: QC inspector cannot approve own recall -> 403
    assert (await client.post(f"/api/v1/traceability/recalls/{rcl_id}/approve", headers=qc_hdr)).status_code == 403

    # Manager approves recall -> 200
    appr = await client.post(f"/api/v1/traceability/recalls/{rcl_id}/approve", headers=mgr_hdr)
    assert appr.status_code == 200
    assert appr.json()["data"]["batch_status"] == "RECALLED"

    # Recall analysis reports 100% warehouse containment when FEATURE_OPT_ADVANCED is enabled
    analysis_resp = await client.get("/api/v1/optimization/recall-analysis/LOT-202610-005", headers=mgr_hdr)
    if is_feature_enabled("FEATURE_OPT_ADVANCED"):
        assert analysis_resp.status_code == 200
        assert analysis_resp.json()["data"]["warehouse_containment_rate_pct"] == 100.0
    else:
        assert analysis_resp.status_code == 404

    # 3D Scene marks bin visual_state == RECALLED
    wh_hcm = await _get_wh_hcm(client, mgr_hdr)
    scene = (await client.get(f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/scene", headers=mgr_hdr)).json()["data"]
    recalled_bins = [
        b for b in scene["bins"] if any(x["batch_code"] == "LOT-202610-005" for x in b["batches"])
    ]
    assert len(recalled_bins) >= 1
    assert all(b["visual_state"] == "RECALLED" for b in recalled_bins)


@pytest.mark.asyncio
async def test_adversarial_permission_bypass_duplicates_and_invalid_inputs(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Adversarial QA: Permission bypass across roles, duplicate transitions, 404 & 422 checks."""
    auditor_hdr = await auth_headers("auditor_xem", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    recv_hdr = await auth_headers("staff_nhap", "Password123!")

    # 1. VIEWER_AUDITOR blocked from ALL write mutations (403)
    assert (await client.post("/api/v1/categories", headers=auditor_hdr, json={"code": "X", "name": "X"})).status_code == 403
    assert (await client.put("/api/v1/settings/expiry_warning_days", headers=auditor_hdr, json={"value": 10})).status_code == 403
    assert (await client.post("/api/v1/batches/scan-expired", headers=auditor_hdr)).status_code == 403

    # 2. RECEIVING_STAFF blocked from outbound & admin (403)
    assert (await client.get("/api/v1/users", headers=recv_hdr)).status_code == 403
    assert (await client.get("/api/v1/settings", headers=recv_hdr)).status_code == 403

    # 3. Invalid inputs (422) & Missing resources (404)
    assert (await client.get("/api/v1/products/not-a-uuid", headers=mgr_hdr)).status_code == 422
    assert (await client.get(f"/api/v1/products/{uuid.uuid4()}", headers=mgr_hdr)).status_code == 404
    assert (await client.get("/api/v1/traceability/qr/QR-FAKE-TOKEN-999", headers=mgr_hdr)).status_code == 404

    # 4. Duplicate SKU rejected (409)
    cats = (await client.get("/api/v1/categories", headers=mgr_hdr)).json()["data"]
    dup = await client.post(
        "/api/v1/products",
        headers=mgr_hdr,
        json={
            "sku": "SKU-PHM-001",
            "name": "Duplicate SKU",
            "category_id": cats[0]["id"],
            "uom": "BOX",
            "unit_weight_kg": "1",
            "unit_volume_m3": "0.01",
        },
    )
    assert dup.status_code == 409

    # 5. Hot-path Performance SLA (< 500ms each)
    wh_hcm = await _get_wh_hcm(client, mgr_hdr)
    for path in (
        "/api/v1/dashboard/overview",
        f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/scene",
        "/api/v1/traceability/batches/LOT-202609-001",
        "/api/v1/reports/inventory-summary",
    ):
        t0 = time.perf_counter()
        r = await client.get(path, headers=mgr_hdr)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert r.status_code == 200
        assert elapsed_ms < 500, f"{path} took {elapsed_ms:.1f}ms (> 500ms SLA)"


@pytest.mark.asyncio
async def test_concurrent_race_condition_zero_overselling(test_engine: AsyncEngine) -> None:
    """Concurrency QA (BR-02): Two concurrent allocations fighting for the exact same stock never oversell."""
    factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    # Set up 2 APPROVED outbound orders each requesting 400 units of SKU-PHM-004 (which has 500 available!)
    async with factory() as setup_sess:
        wh = await setup_sess.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        prod = await setup_sess.scalar(select(Product).where(Product.sku == "SKU-PHM-004"))
        batch = await setup_sess.scalar(select(Batch).where(Batch.batch_code == "LOT-202609-004"))
        assert wh and prod and batch
        orig_stk = await setup_sess.scalar(select(InventoryStock).where(InventoryStock.batch_id == batch.id))
        assert orig_stk is not None
        orig_reserved = orig_stk.qty_reserved

        # Use mgr_kho as approver
        o1 = OutboundOrder(
            order_code=f"OUT-RACE-1-{uuid.uuid4().hex[:6]}",
            warehouse_id=wh.id,
            picking_strategy="FEFO",
            status="APPROVED",
            requested_by=batch.created_by,
            approved_by=batch.created_by,
        )
        o2 = OutboundOrder(
            order_code=f"OUT-RACE-2-{uuid.uuid4().hex[:6]}",
            warehouse_id=wh.id,
            picking_strategy="FEFO",
            status="APPROVED",
            requested_by=batch.created_by,
            approved_by=batch.created_by,
        )
        setup_sess.add_all([o1, o2])
        await setup_sess.flush()
        setup_sess.add_all([
            OutboundOrderItem(outbound_order_id=o1.id, product_id=prod.id, requested_qty=Decimal("400"), unit_price=Decimal("100")),
            OutboundOrderItem(outbound_order_id=o2.id, product_id=prod.id, requested_qty=Decimal("400"), unit_price=Decimal("100")),
        ])
        await setup_sess.commit()
        o1_id, o2_id, actor_id, stk_id = o1.id, o2.id, batch.created_by, orig_stk.id

    actor = CurrentUser(
        id=actor_id, username="mgr_kho", email="m@wms", full_name="Mgr",
        roles=["WAREHOUSE_MANAGER"], permissions={"outbound:approve"}, token_version=1,
    )

    async def _try_allocate(order_id: uuid.UUID) -> str:
        async with factory() as sess:
            try:
                await ops_svc.allocate_outbound_order(sess, actor=actor, order_id=order_id)
                return "SUCCESS"
            except InsufficientStockException:
                await sess.rollback()
                return "INSUFFICIENT"

    try:
        results = await asyncio.gather(_try_allocate(o1_id), _try_allocate(o2_id))
        # Exactly ONE must succeed (400 <= 500) and the other MUST fail (400 > remaining 100)!
        assert sorted(results) == ["INSUFFICIENT", "SUCCESS"]

        async with factory() as verify_sess:
            stk = await verify_sess.get(InventoryStock, stk_id)
            assert stk is not None
            assert stk.qty_reserved <= stk.qty_on_hand
            assert stk.qty_reserved == orig_reserved + Decimal("400")
    finally:
        # Clean up test orders & restore reserved qty so baseline seed stays pristine
        async with factory() as clean_sess:
            for oid in (o1_id, o2_id):
                oo = await clean_sess.get(OutboundOrder, oid)
                if oo and oo.status == "ALLOCATED":
                    await ops_svc.cancel_outbound_order(clean_sess, actor=actor, order_id=oid)
                oo2 = await clean_sess.get(OutboundOrder, oid)
                if oo2:
                    await clean_sess.delete(oo2)
            await clean_sess.commit()

