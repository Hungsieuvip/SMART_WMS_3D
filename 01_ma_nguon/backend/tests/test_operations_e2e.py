"""E2E integration tests for Modules 11-15: Inbound, QC, Sales Order, Outbound FEFO & Transfer."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest

from app.core.feature_flags import is_feature_enabled


@pytest.mark.asyncio
async def test_e2e_inbound_qc_putaway_and_br06_br12_guards(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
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
    cold_bin = next(b for b in bins if b["bin_type"] == "COLD" and b["code"].endswith("L4-B03"))
    amb_bin = next(b for b in bins if b["bin_type"] == "STANDARD" and b["code"].endswith("L4-B03"))

    # 1. Create Inbound DRAFT (as ctrl_tonkho)
    inb = await client.post(
        "/api/v1/inbound-orders",
        headers=ctrl_hdr,
        json={
            "warehouse_id": wh_hcm["id"],
            "supplier_id": sup["id"],
            "expected_date": "2026-12-02",
            "items": [{"product_id": prod["id"], "expected_qty": "100", "unit_price": "420000"}],
        },
    )
    assert inb.status_code == 201
    inb_id = inb.json()["data"]["id"]
    item_id = inb.json()["data"]["item_ids"][0]

    # 2. Confirm (as mgr_kho — Maker-Checker satisfied)
    conf = await client.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)
    assert conf.status_code == 200
    assert conf.json()["data"]["status"] == "CONFIRMED"

    # 3. BR-12: Over-receipt (> 105% of 100) rejected with 422
    over = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/receive",
        headers=recv_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": item_id,
                    "received_qty": "120",
                    "batch_code": "LOT-TEST-OVER",
                    "manufactured_date": "2026-11-01",
                    "expiry_date": "2027-11-01",
                    "staging_bin_id": qrt_bin["id"],
                }
            ]
        },
    )
    assert over.status_code == 422
    assert over.json()["error"]["code"] == "OVER_RECEIPT_NOT_ALLOWED"

    # 4. Receive 100 units into QUARANTINE bin -> QC_PENDING
    rec = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/receive",
        headers=recv_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": item_id,
                    "received_qty": "100",
                    "batch_code": "LOT-E2E-INB-001",
                    "manufactured_date": "2026-11-01",
                    "expiry_date": "2027-11-01",
                    "staging_bin_id": qrt_bin["id"],
                }
            ]
        },
    )
    assert rec.status_code == 200
    assert rec.json()["data"]["status"] == "QC_PENDING"
    batch_id = rec.json()["data"]["batches"][0]["batch_id"]

    # 5. QC PASS (as qc_vien) -> releases batch to RELEASED
    qc = await client.post(
        "/api/v1/qc-inspections",
        headers=qc_hdr,
        json={
            "batch_id": batch_id,
            "warehouse_id": wh_hcm["id"],
            "bin_id": qrt_bin["id"],
            "reference_type": "INBOUND",
            "reference_id": inb_id,
            "inspected_qty": "100",
            "passed_qty": "100",
            "failed_qty": "0",
            "result": "PASS",
        },
    )
    assert qc.status_code == 201
    assert qc.json()["data"]["batch_status"] == "RELEASED"

    # 6. BR-06: Putaway COLD product into AMBIENT bin -> 409 STORAGE_INCOMPATIBILITY
    bad_put = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/putaway",
        headers=recv_hdr,
        json={
            "allocations": [
                {
                    "inbound_item_id": item_id,
                    "from_bin_id": qrt_bin["id"],
                    "to_bin_id": amb_bin["id"],
                    "quantity": "100",
                }
            ]
        },
    )
    assert bad_put.status_code == 409
    assert bad_put.json()["error"]["code"] == "STORAGE_INCOMPATIBILITY"

    # 7. Putaway COLD product into COLD bin -> COMPLETED
    ok_put = await client.post(
        f"/api/v1/inbound-orders/{inb_id}/putaway",
        headers=recv_hdr,
        json={
            "allocations": [
                {
                    "inbound_item_id": item_id,
                    "from_bin_id": qrt_bin["id"],
                    "to_bin_id": cold_bin["id"],
                    "quantity": "100",
                }
            ]
        },
    )
    assert ok_put.status_code == 200
    assert ok_put.json()["data"]["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_e2e_outbound_fefo_short_pick_and_overstock_rejection(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")

    wh_hcm = next(
        w for w in (await client.get("/api/v1/warehouses", headers=mgr_hdr)).json()["data"] if w["code"] == "WH-HCM-01"
    )
    prod = (await client.get("/api/v1/products?search=SKU-PHM-001", headers=mgr_hdr)).json()["data"][0]

    # 1. Create Outbound Order (with Sales Order when FEATURE_SALES_ORDERS=true, or direct when false) for 50 units
    so_id: str | None = None
    so_item_id: str | None = None
    if is_feature_enabled("FEATURE_SALES_ORDERS"):
        so = await client.post(
            "/api/v1/sales-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": wh_hcm["id"],
                "customer_name": "Bệnh viện E2E Test",
                "customer_code": "CUS-E2E",
                "shipping_address": "TP.HCM",
                "due_date": "2026-12-10",
                "items": [{"product_id": prod["id"], "ordered_qty": "50", "unit_price": "500000"}],
            },
        )
        assert so.status_code == 201
        so_id = so.json()["data"]["id"]
        so_item_id = so.json()["data"]["item_ids"][0]

    oo_item: dict[str, Any] = {
        "product_id": prod["id"],
        "requested_qty": "50",
        "unit_price": "500000",
    }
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
    assert oo.status_code == 201
    oo_id = oo.json()["data"]["id"]

    # 2. Approve (Maker-Checker: ctrl_tonkho != mgr_kho) & FEFO Allocate
    assert (await client.post(f"/api/v1/outbound-orders/{oo_id}/approve", headers=mgr_hdr)).status_code == 200
    alloc = await client.post(f"/api/v1/outbound-orders/{oo_id}/allocate", headers=mgr_hdr)
    assert alloc.status_code == 200
    tasks = alloc.json()["data"]["pick_tasks"]
    assert len(tasks) == 1
    assert tasks[0]["batch_code"] == "LOT-202609-001"  # Earliest-expiring RELEASED batch!

    # 3. Complete pick task (50 picked) & Dispatch -> SalesOrder becomes SHIPPED
    p_resp = await client.post(
        f"/api/v1/outbound-orders/{oo_id}/pick-tasks/{tasks[0]['task_id']}/complete",
        headers=pick_hdr,
        json={"qty_picked": "50"},
    )
    assert p_resp.status_code == 200
    disp = await client.post(f"/api/v1/outbound-orders/{oo_id}/dispatch", headers=pick_hdr)
    assert disp.status_code == 200
    assert disp.json()["data"]["status"] == "DISPATCHED"

    # 4. Over-stock allocation (> available) rejected with 409 INSUFFICIENT_ELIGIBLE_STOCK
    huge = await client.post(
        "/api/v1/outbound-orders",
        headers=ctrl_hdr,
        json={
            "warehouse_id": wh_hcm["id"],
            "picking_strategy": "FEFO",
            "items": [{"product_id": prod["id"], "requested_qty": "99999", "unit_price": "500000"}],
        },
    )
    huge_id = huge.json()["data"]["id"]
    await client.post(f"/api/v1/outbound-orders/{huge_id}/approve", headers=mgr_hdr)
    fail_alloc = await client.post(f"/api/v1/outbound-orders/{huge_id}/allocate", headers=mgr_hdr)
    assert fail_alloc.status_code == 409
    assert fail_alloc.json()["error"]["code"] == "INSUFFICIENT_ELIGIBLE_STOCK"


@pytest.mark.asyncio
async def test_two_phase_stock_transfer_with_variance(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")
    recv_hdr = await auth_headers("staff_nhap", "Password123!")

    # Grab an available AMBIENT stock in WH-HCM-01 and an empty AMBIENT bin in WH-HCM-01
    stks = (await client.get("/api/v1/inventory/stocks?only_available=true", headers=mgr_hdr)).json()["data"]
    src = next(s for s in stks if s["sku"] == "SKU-AMB-006" or s["sku"] == "SKU-AMB-005")
    bins = (
        await client.get(f"/api/v1/bins?warehouse_id={src['warehouse_id']}&bin_type=STANDARD", headers=mgr_hdr)
    ).json()["data"]
    dst_bin = next(b for b in bins if b["id"] != src["bin_id"] and b["status"] == "ACTIVE" and "AMB04" in b["code"])

    trf = await client.post(
        "/api/v1/stock-transfers",
        headers=ctrl_hdr,
        json={
            "source_warehouse_id": src["warehouse_id"],
            "dest_warehouse_id": src["warehouse_id"],
            "transfer_type": "INTRA_WAREHOUSE",
            "reason": "Điều chuyển kiểm thử 2 pha có hao hụt",
            "items": [
                {
                    "product_id": src["product_id"],
                    "batch_id": src["batch_id"],
                    "from_bin_id": src["bin_id"],
                    "to_bin_id": dst_bin["id"],
                    "quantity": "20",
                }
            ],
        },
    )
    assert trf.status_code == 201
    trf_id = trf.json()["data"]["id"]
    ti_id = trf.json()["data"]["item_ids"][0]

    assert (await client.post(f"/api/v1/stock-transfers/{trf_id}/approve", headers=mgr_hdr)).status_code == 200
    assert (await client.post(f"/api/v1/stock-transfers/{trf_id}/dispatch", headers=pick_hdr)).status_code == 200

    # Complete with 18 received out of 20 -> triggers variance=1 + TRANSFER_VARIANCE alert!
    comp = await client.post(
        f"/api/v1/stock-transfers/{trf_id}/complete",
        headers=recv_hdr,
        json={"items": [{"transfer_item_id": ti_id, "received_qty": "18"}]},
    )
    assert comp.status_code == 200
    assert comp.json()["data"]["status"] == "COMPLETED"
    assert comp.json()["data"]["variances"] == 1
