"""Milestone M1 Integration Tests: Barcode/QR Verification, Printable Labels, Structured Cycle Counting & Missing Endpoints."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.feature_flags import is_feature_enabled
from app.infrastructure.db.models import (
    Batch,
    InventoryStock,
    Product,
    ScanVerification,
    Supplier,
    Warehouse,
    WarehouseBin,
    WarehouseZone,
)

AuthHelper = Callable[[str, str], Coroutine[Any, Any, dict[str, str]]]


@pytest.mark.asyncio
async def test_m1_scan_resolve_verify_override_and_pdf_labels(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify QR resolution, HMAC tamper detection, durable MISMATCH audit logging, manager override & PDF labels."""
    staff_h = await auth_headers("staff_xuat", "Password123!")
    mgr_h = await auth_headers("mgr_kho", "Password123!")

    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    assert wh is not None
    bins = (
        await db_session.execute(
            select(WarehouseBin).where(WarehouseBin.warehouse_id == wh.id).order_by(WarehouseBin.code.asc()).limit(2)
        )
    ).scalars().all()
    assert len(bins) == 2
    bin_a, bin_b = bins[0], bins[1]
    assert bin_a.location_qr_token.startswith("QR-BIN-")

    batch = await db_session.scalar(select(Batch).where(Batch.batch_code == "LOT-202609-001"))
    prod = await db_session.scalar(select(Product).limit(1))
    assert batch is not None and prod is not None

    # 1. Resolve valid signed Location QR, Batch QR, and Product SKU
    r_bin = await client.post("/api/v1/scan/resolve", headers=staff_h, json={"code": bin_a.location_qr_token})
    assert r_bin.status_code == 200
    assert r_bin.json()["data"]["entity_type"] == "BIN"
    assert r_bin.json()["data"]["entity_id"] == str(bin_a.id)
    assert r_bin.json()["data"]["signature_valid"] is True

    r_batch = await client.post("/api/v1/scan/resolve", headers=staff_h, json={"code": batch.qr_token})
    assert r_batch.status_code == 200
    assert r_batch.json()["data"]["entity_type"] == "BATCH"
    assert r_batch.json()["data"]["signature_valid"] is True

    r_prod = await client.post("/api/v1/scan/resolve", headers=staff_h, json={"code": prod.sku})
    assert r_prod.status_code == 200
    assert r_prod.json()["data"]["entity_type"] == "PRODUCT"

    # 2. Tampered Bin QR must fail HMAC check
    tampered = bin_a.location_qr_token[:-8] + "DEADBEEF"
    r_tamper = await client.post("/api/v1/scan/resolve", headers=staff_h, json={"code": tampered})
    assert r_tamper.status_code == 200
    assert r_tamper.json()["data"]["signature_valid"] is False

    # 3. Verify MATCH logs immutable row
    v_ok = await client.post(
        "/api/v1/scan/verify",
        headers=staff_h,
        json={
            "warehouse_id": str(wh.id),
            "operation_type": "PICKING",
            "scanned_code": bin_a.location_qr_token,
            "expected_entity_type": "BIN",
            "expected_entity_id": str(bin_a.id),
            "device_type": "WEB_WEDGE",
        },
    )
    assert v_ok.status_code == 200
    assert v_ok.json()["data"]["match_result"] == "MATCH"

    # 4. Verify MISMATCH returns 409 AND durably logs a MISMATCH row in scan_verifications
    v_mis = await client.post(
        "/api/v1/scan/verify",
        headers=staff_h,
        json={
            "warehouse_id": str(wh.id),
            "operation_type": "PICKING",
            "scanned_code": bin_b.location_qr_token,
            "expected_entity_type": "BIN",
            "expected_entity_id": str(bin_a.id),
        },
    )
    assert v_mis.status_code == 409
    assert v_mis.json()["error"]["code"] == "SCAN_MISMATCH"

    mismatch_count = len(
        (
            await db_session.execute(
                select(ScanVerification).where(
                    ScanVerification.expected_entity_id == bin_a.id,
                    ScanVerification.match_result == "MISMATCH",
                )
            )
        )
        .scalars()
        .all()
    )
    assert mismatch_count >= 1

    # 5. Tampered signature verify returns 409 INVALID_QR_SIGNATURE
    v_sig = await client.post(
        "/api/v1/scan/verify",
        headers=staff_h,
        json={
            "warehouse_id": str(wh.id),
            "operation_type": "PICKING",
            "scanned_code": tampered,
            "expected_entity_type": "BIN",
            "expected_entity_id": str(bin_a.id),
        },
    )
    assert v_sig.status_code == 409
    assert v_sig.json()["error"]["code"] == "INVALID_QR_SIGNATURE"

    # 6. Override permission check: staff_xuat lacks scan:override (403); mgr_kho succeeds (OVERRIDE)
    v_forbid = await client.post(
        "/api/v1/scan/verify",
        headers=staff_h,
        json={
            "warehouse_id": str(wh.id),
            "operation_type": "PICKING",
            "scanned_code": bin_b.location_qr_token,
            "expected_entity_type": "BIN",
            "expected_entity_id": str(bin_a.id),
            "override_reason": "Tem QR bị rách cần ngoại lệ",
        },
    )
    assert v_forbid.status_code == 403

    v_ovr = await client.post(
        "/api/v1/scan/verify",
        headers=mgr_h,
        json={
            "warehouse_id": str(wh.id),
            "operation_type": "PICKING",
            "scanned_code": bin_b.location_qr_token,
            "expected_entity_type": "BIN",
            "expected_entity_id": str(bin_a.id),
            "override_reason": "Tem QR bị mờ trong kho lạnh, quản lý xác nhận thủ công",
        },
    )
    assert v_ovr.status_code == 200
    assert v_ovr.json()["data"]["match_result"] == "OVERRIDE"

    # 7. Audit list endpoint + Printable QR PNG & Label PDFs
    v_list = await client.get("/api/v1/scan/verifications?page_size=20", headers=mgr_h)
    assert v_list.status_code == 200
    assert len(v_list.json()["data"]) >= 4

    png_r = await client.get(f"/api/v1/bins/{bin_a.id}/qr", headers=mgr_h)
    assert png_r.status_code == 200
    assert png_r.headers["content-type"].startswith("image/png")
    assert png_r.content.startswith(b"\x89PNG")

    bin_pdf_r = await client.get(f"/api/v1/warehouses/{wh.id}/bin-labels.pdf?limit=15", headers=mgr_h)
    assert bin_pdf_r.status_code == 200
    assert bin_pdf_r.headers["content-type"].startswith("application/pdf")
    assert bin_pdf_r.content.startswith(b"%PDF")

    batch_pdf_r = await client.get(f"/api/v1/batches/{batch.id}/label.pdf", headers=mgr_h)
    assert batch_pdf_r.status_code == 200
    assert batch_pdf_r.headers["content-type"].startswith("application/pdf")
    assert batch_pdf_r.content.startswith(b"%PDF")


@pytest.mark.asyncio
async def test_m1_pick_task_start_scan_proof_and_strict_mode(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify pick-task start timer, wrong-bin scan block, valid QR pick verification, and strict scan mode (422)."""
    mgr_h = await auth_headers("mgr_kho", "Password123!")
    staff_h = await auth_headers("staff_xuat", "Password123!")
    admin_h = await auth_headers("admin_sys", "Password123!")

    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    assert wh is not None
    prod = await db_session.scalar(
        select(Product)
        .join(InventoryStock, InventoryStock.product_id == Product.id)
        .join(Batch, Batch.id == InventoryStock.batch_id)
        .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
        .where(
            InventoryStock.warehouse_id == wh.id,
            Batch.status == "RELEASED",
            Batch.qc_status == "PASSED",
            or_(Batch.expiry_date.is_(None), Batch.expiry_date > date.today()),
            WarehouseBin.status.in_(("ACTIVE", "FULL")),
            WarehouseBin.bin_type != "QUARANTINE",
            (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) >= 20,
        )
        .limit(1)
    )
    assert prod is not None

    # Create (mgr_kho) -> Approve (admin_sys, Maker-Checker) -> Allocate OutboundOrder
    create_r = await client.post(
        "/api/v1/outbound-orders",
        headers=mgr_h,
        json={
            "warehouse_id": str(wh.id),
            "picking_strategy": "FEFO",
            "items": [{"product_id": str(prod.id), "requested_qty": "10"}],
        },
    )
    assert create_r.status_code == 201
    oo_id = create_r.json()["data"]["id"]

    approve_r = await client.post(f"/api/v1/outbound-orders/{oo_id}/approve", headers=admin_h)
    assert approve_r.status_code == 200, approve_r.text

    alloc_r = await client.post(f"/api/v1/outbound-orders/{oo_id}/allocate", headers=mgr_h)
    assert alloc_r.status_code == 200, alloc_r.text
    tasks = alloc_r.json()["data"]["pick_tasks"]
    assert len(tasks) >= 1
    task = tasks[0]
    task_id = task["task_id"]

    # Fetch exact Bin & Batch QR tokens + a wrong bin
    target_bin = await db_session.scalar(select(WarehouseBin).where(WarehouseBin.code == task["bin_code"]))
    target_batch = await db_session.scalar(select(Batch).where(Batch.batch_code == task["batch_code"]))
    wrong_bin = await db_session.scalar(
        select(WarehouseBin).where(WarehouseBin.warehouse_id == wh.id, WarehouseBin.code != task["bin_code"]).limit(1)
    )
    assert target_bin is not None and target_batch is not None and wrong_bin is not None

    # 1. Start pick task timer (PENDING -> IN_PROGRESS)
    start_r = await client.post(
        f"/api/v1/outbound-orders/{oo_id}/pick-tasks/{task_id}/start",
        headers=staff_h,
    )
    assert start_r.status_code == 200
    assert start_r.json()["data"]["status"] == "IN_PROGRESS"
    assert start_r.json()["data"]["started_at"] is not None

    # 2. Wrong Bin QR must block pick completion with 409 SCAN_MISMATCH
    bad_pick = await client.post(
        f"/api/v1/outbound-orders/{oo_id}/pick-tasks/{task_id}/complete",
        headers=staff_h,
        json={
            "qty_picked": task["qty_to_pick"],
            "scan_proof": {
                "scanned_bin_code": wrong_bin.location_qr_token,
                "scanned_batch_or_barcode": target_batch.qr_token,
            },
        },
    )
    assert bad_pick.status_code == 409
    assert bad_pick.json()["error"]["code"] == "SCAN_MISMATCH"

    # 3. Enable strict mode require_scan_verification=true -> missing scan_proof returns 422 SCAN_REQUIRED
    set_r = await client.put(
        "/api/v1/settings/require_scan_verification",
        headers=admin_h,
        json={"value": True},
    )
    assert set_r.status_code == 200

    no_scan_pick = await client.post(
        f"/api/v1/outbound-orders/{oo_id}/pick-tasks/{task_id}/complete",
        headers=staff_h,
        json={"qty_picked": task["qty_to_pick"]},
    )
    assert no_scan_pick.status_code == 422
    assert no_scan_pick.json()["error"]["code"] == "SCAN_REQUIRED"

    # 4. Valid Bin QR + Batch QR succeeds under strict mode and marks verified_by_scan=True
    good_pick = await client.post(
        f"/api/v1/outbound-orders/{oo_id}/pick-tasks/{task_id}/complete",
        headers=staff_h,
        json={
            "qty_picked": task["qty_to_pick"],
            "scan_proof": {
                "scanned_bin_code": target_bin.location_qr_token,
                "scanned_batch_or_barcode": target_batch.qr_token,
                "device_type": "WEB_WEDGE",
            },
        },
    )
    assert good_pick.status_code == 200
    assert good_pick.json()["data"]["verified_by_scan"] is True


@pytest.mark.asyncio
async def test_m1_structured_cycle_count_blind_recount_ira_and_unfreeze(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify full M1 Cycle Count lifecycle: Plan -> Blind Session -> Bin Freeze -> Blind Secrecy -> Recount -> Maker-Checker Approve -> IRA & BC03."""
    ctrl_h = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_h = await auth_headers("mgr_kho", "Password123!")

    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    assert wh is not None

    # 1. Manager creates ABC_ROTATION Cycle Count Plan
    plan_r = await client.post(
        "/api/v1/cycle-counts/plans",
        headers=mgr_h,
        json={
            "warehouse_id": str(wh.id),
            "name": "Kiểm kê nhóm A hàng tháng",
            "strategy": "ABC_ROTATION",
            "blind_count": True,
            "variance_tolerance_pct": "1.00",
            "variance_tolerance_vnd": "500000.00",
        },
    )
    assert plan_r.status_code == 201
    plan_id = plan_r.json()["data"]["id"]

    # 2. Inventory Controller creates a blind session with freeze_bins=True and max_lines=2
    sess_r = await client.post(
        "/api/v1/cycle-counts/sessions",
        headers=ctrl_h,
        json={
            "warehouse_id": str(wh.id),
            "plan_id": plan_id,
            "blind_count": True,
            "freeze_bins": True,
            "max_lines": 2,
            "notes": "Phiên kiểm kê mù M1",
        },
    )
    assert sess_r.status_code == 201
    sess_data = sess_r.json()["data"]
    session_id = sess_data["id"]
    assert sess_data["blind_redacted"] is True
    assert len(sess_data["lines"]) == 2
    assert all(ln["system_qty_snapshot"] is None for ln in sess_data["lines"])

    # 3. Start session -> freezes ACTIVE bins to BLOCKED
    start_r = await client.post(f"/api/v1/cycle-counts/sessions/{session_id}/start", headers=ctrl_h)
    assert start_r.status_code == 200
    assert start_r.json()["data"]["status"] == "IN_PROGRESS"

    # Manager (approver) can inspect real system_qty_snapshot while counter cannot
    mgr_detail = await client.get(f"/api/v1/cycle-counts/sessions/{session_id}", headers=mgr_h)
    assert mgr_detail.status_code == 200
    assert mgr_detail.json()["data"]["blind_redacted"] is False
    lines_real = mgr_detail.json()["data"]["lines"]
    ln1, ln2 = lines_real[0], lines_real[1]
    assert ln1["system_qty_snapshot"] is not None and ln2["system_qty_snapshot"] is not None

    # Confirm bin 1 is frozen (BLOCKED) if it was originally ACTIVE
    bin1_obj = await db_session.get(WarehouseBin, ln1["bin_id"])
    assert bin1_obj is not None
    assert bin1_obj.status == "BLOCKED"

    # 4. Line 1: exact match with QR scan_proof -> MATCHED + verified_by_scan=True
    batch1 = await db_session.get(Batch, ln1["batch_id"])
    assert batch1 is not None
    c1 = await client.post(
        f"/api/v1/cycle-counts/sessions/{session_id}/lines/{ln1['id']}/count",
        headers=ctrl_h,
        json={
            "counted_qty": ln1["system_qty_snapshot"],
            "scan_proof": {
                "scanned_bin_code": bin1_obj.location_qr_token,
                "scanned_batch_or_barcode": batch1.qr_token,
            },
        },
    )
    assert c1.status_code == 200
    assert c1.json()["data"]["line_status"] == "MATCHED"
    assert c1.json()["data"]["verified_by_scan"] is True

    # 5. Line 2: large variance (-50 units > 1% tolerance) -> triggers RECOUNT_REQUIRED
    sys2 = Decimal(ln2["system_qty_snapshot"])
    new_qty2 = max(Decimal("0"), sys2 - Decimal("50"))
    c2 = await client.post(
        f"/api/v1/cycle-counts/sessions/{session_id}/lines/{ln2['id']}/count",
        headers=ctrl_h,
        json={"counted_qty": str(new_qty2)},
    )
    assert c2.status_code == 200
    assert c2.json()["data"]["line_status"] == "RECOUNT_REQUIRED"
    assert c2.json()["data"]["session_status"] == "RECOUNT_REQUIRED"

    # 6. Same counter attempting recount must be blocked (409 RECOUNT_SAME_COUNTER)
    same_rc = await client.post(
        f"/api/v1/cycle-counts/sessions/{session_id}/lines/{ln2['id']}/recount",
        headers=ctrl_h,
        json={"recount_qty": str(new_qty2)},
    )
    assert same_rc.status_code == 409
    assert same_rc.json()["error"]["code"] == "RECOUNT_SAME_COUNTER"

    # 7. Independent 2nd counter (mgr_kho) submits recount -> session advances to PENDING_APPROVAL
    indep_rc = await client.post(
        f"/api/v1/cycle-counts/sessions/{session_id}/lines/{ln2['id']}/recount",
        headers=mgr_h,
        json={"recount_qty": str(new_qty2)},
    )
    assert indep_rc.status_code == 200
    assert indep_rc.json()["data"]["session_status"] == "PENDING_APPROVAL"

    # 8. Manager approves session (Maker-Checker vs ctrl_tonkho) -> auto-posts InventoryAdjustment, unfreezes bins, returns IRA
    app_r = await client.post(f"/api/v1/cycle-counts/sessions/{session_id}/approve", headers=mgr_h)
    assert app_r.status_code == 200
    app_data = app_r.json()["data"]
    assert app_data["status"] == "COMPLETED"
    assert len(app_data["adjustments_posted"]) == 1
    assert app_data["ira"]["ira_exact_pct"] == 50.0

    # Verify bin 1 unfrozen (no longer BLOCKED) & stock 2 updated to new_qty2
    await db_session.refresh(bin1_obj)
    assert bin1_obj.status in ("ACTIVE", "FULL")
    stk2 = await db_session.scalar(
        select(InventoryStock).where(
            InventoryStock.bin_id == ln2["bin_id"],
            InventoryStock.batch_id == ln2["batch_id"],
        )
    )
    assert stk2 is not None
    assert stk2.qty_on_hand == new_qty2

    # 9. Verify BC03 inventory conservation remains balanced after cycle-count adjustment
    bc03 = await client.get("/api/v1/reports/inbound-outbound", headers=mgr_h)
    assert bc03.status_code == 200
    assert bc03.json()["data"]["conservation_balanced"] is True

    # 10. Cancel session test: creating, starting with freeze_bins=True, and cancelling restores bin ACTIVE
    s_cancel = await client.post(
        "/api/v1/cycle-counts/sessions",
        headers=ctrl_h,
        json={"warehouse_id": str(wh.id), "freeze_bins": True, "max_lines": 1},
    )
    assert s_cancel.status_code == 201
    cid = s_cancel.json()["data"]["id"]
    c_bin_id = s_cancel.json()["data"]["lines"][0]["bin_id"]
    assert (await client.post(f"/api/v1/cycle-counts/sessions/{cid}/start", headers=ctrl_h)).status_code == 200
    assert (await client.post(f"/api/v1/cycle-counts/sessions/{cid}/cancel", headers=mgr_h)).status_code == 200
    c_bin_obj = await db_session.get(WarehouseBin, c_bin_id)
    assert c_bin_obj is not None and c_bin_obj.status in ("ACTIVE", "FULL")


@pytest.mark.asyncio
async def test_m1_missing_operational_endpoints_and_sorting_guard(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify M1 Sales Order confirm/cancel/create-outbound, Inbound update/cancel, Topology, Recalls list, Alerts, Audit export & sort guard."""
    mgr_h = await auth_headers("mgr_kho", "Password123!")
    admin_h = await auth_headers("admin_sys", "Password123!")

    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    assert wh is not None
    sup = await db_session.scalar(select(Supplier).limit(1))
    prod = await db_session.scalar(
        select(Product)
        .join(InventoryStock, InventoryStock.product_id == Product.id)
        .where(
            InventoryStock.warehouse_id == wh.id,
            (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) >= 20,
        )
        .limit(1)
    )
    zone = await db_session.scalar(select(WarehouseZone).where(WarehouseZone.warehouse_id == wh.id).limit(1))
    assert sup is not None and prod is not None and zone is not None

    # 1. Sales Order: Create -> Detail -> Confirm -> 1-click Create Outbound (when FEATURE_SALES_ORDERS=true)
    so_r = await client.post(
        "/api/v1/sales-orders",
        headers=mgr_h,
        json={
            "warehouse_id": str(wh.id),
            "customer_code": "CUS-M1-01",
            "customer_name": "Siêu thị M1 Test",
            "shipping_address": "123 Nguyễn Huệ, TP.HCM",
            "priority": "HIGH",
            "due_date": (date.today() + timedelta(days=3)).isoformat(),
            "items": [{"product_id": str(prod.id), "ordered_qty": "15", "unit_price": "200000"}],
        },
    )
    if is_feature_enabled("FEATURE_SALES_ORDERS"):
        assert so_r.status_code == 201
        so_id = so_r.json()["data"]["id"]

        so_det = await client.get(f"/api/v1/sales-orders/{so_id}", headers=mgr_h)
        assert so_det.status_code == 200
        assert len(so_det.json()["data"]["items"]) == 1

        so_conf = await client.post(f"/api/v1/sales-orders/{so_id}/confirm", headers=mgr_h)
        assert so_conf.status_code == 200
        assert so_conf.json()["data"]["status"] == "CONFIRMED"

        spawn_r = await client.post(f"/api/v1/sales-orders/{so_id}/create-outbound", headers=mgr_h)
        assert spawn_r.status_code == 201
        spawned_oo_id = spawn_r.json()["data"]["id"]

        oo_det = await client.get(f"/api/v1/outbound-orders/{spawned_oo_id}", headers=mgr_h)
        assert oo_det.status_code == 200
        assert oo_det.json()["data"]["sales_order_id"] == so_id

        # Cancel a fresh DRAFT Sales Order
        so2_r = await client.post(
            "/api/v1/sales-orders",
            headers=mgr_h,
            json={
                "warehouse_id": str(wh.id),
                "customer_code": "CUS-M1-02",
                "customer_name": "Khách hủy đơn",
                "shipping_address": "456 Lê Lợi, TP.HCM",
                "priority": "NORMAL",
                "due_date": (date.today() + timedelta(days=4)).isoformat(),
                "items": [{"product_id": str(prod.id), "ordered_qty": "5", "unit_price": "100000"}],
            },
        )
        assert so2_r.status_code == 201
        so2_cancel = await client.post(f"/api/v1/sales-orders/{so2_r.json()['data']['id']}/cancel", headers=mgr_h)
        assert so2_cancel.status_code == 200
        assert so2_cancel.json()["data"]["status"] == "CANCELLED"
    else:
        assert so_r.status_code == 404

    # 2. Inbound Order: Create -> Detail -> PATCH (DRAFT) -> Cancel
    inb_r = await client.post(
        "/api/v1/inbound-orders",
        headers=mgr_h,
        json={
            "warehouse_id": str(wh.id),
            "supplier_id": str(sup.id),
            "expected_date": (date.today() + timedelta(days=2)).isoformat(),
            "notes": "Bản nháp M1",
            "items": [{"product_id": str(prod.id), "expected_qty": "20", "unit_price": "120000"}],
        },
    )
    assert inb_r.status_code == 201
    inb_id = inb_r.json()["data"]["id"]

    assert (await client.get(f"/api/v1/inbound-orders/{inb_id}", headers=mgr_h)).status_code == 200
    upd_r = await client.patch(f"/api/v1/inbound-orders/{inb_id}", headers=mgr_h, json={"notes": "Cập nhật ghi chú M1"})
    assert upd_r.status_code == 200
    inb_det = await client.get(f"/api/v1/inbound-orders/{inb_id}", headers=mgr_h)
    assert inb_det.status_code == 200
    assert inb_det.json()["data"]["notes"] == "Cập nhật ghi chú M1"

    can_r = await client.post(f"/api/v1/inbound-orders/{inb_id}/cancel", headers=mgr_h)
    assert can_r.status_code == 200
    assert can_r.json()["data"]["status"] == "CANCELLED"

    # 3. Topology, Zone PATCH, Recalls list, Alerts unread-count & dismiss, Audit Logs export
    topo_r = await client.get(f"/api/v1/warehouses/{wh.id}/topology", headers=mgr_h)
    assert topo_r.status_code == 200
    assert len(topo_r.json()["data"]["zones"]) == 5

    z_patch = await client.patch(f"/api/v1/zones/{zone.id}", headers=admin_h, json={"name": f"{zone.name} (M1)"})
    assert z_patch.status_code == 200

    recalls_r = await client.get("/api/v1/traceability/recalls", headers=mgr_h)
    assert recalls_r.status_code == 200

    unread_r = await client.get("/api/v1/alerts/unread-count", headers=mgr_h)
    assert unread_r.status_code == 200
    assert "unread_count" in unread_r.json()["data"]

    audit_xlsx = await client.get("/api/v1/audit-logs/export?format=xlsx", headers=admin_h)
    assert audit_xlsx.status_code == 200
    assert audit_xlsx.content[:2] == b"PK"

    # 4. Allow-listed sort_by validation rejects invalid SQL/column names with 422
    bad_sort = await client.get("/api/v1/inbound-orders?sort_by=drop_table", headers=mgr_h)
    assert bad_sort.status_code == 422
    assert bad_sort.json()["error"]["code"] == "INVALID_SORT_FIELD"

