"""Milestone M3 Comprehensive Unit & E2E Tests:
- Track C: Replenishment -> PR -> 2-Level Approval -> PO -> 2 Partial GRN Receipts -> Over-Receipt Guard -> Scorecards
- Track F: Multi-Level Approval Engine (Maker-Checker & Duplicate Approver Guards), Operational Exceptions SCRAP Conservation, SLA Dashboard & Escalations, Cron Scheduled Reports XLSX Generation & Download
- Track D: Aisle-Aware 3D Picking Path (Zero Rack Clipping), Space Rebalance Solver, Enriched 3D Scene + ETag 304, Utilization Analytics, Real DB Playback, Read-Only What-If Simulation & Layout Child-Bin Synchronization
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.feature_flags import is_feature_enabled
from app.domain.solvers.optimization_solvers import (
    RackLoadSnapshot,
    RebalanceEmptyBin,
    RebalanceStockItem,
    build_aisle_aware_picking_path,
    rack_to_obstacle,
    rebalance_rack_loads,
    segment_intersects_rack,
)
from app.infrastructure.db.models import (
    InventoryStock,
    OutboundOrder,
    PickTask,
    Product,
    Supplier,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)

AuthHelper = Callable[[str, str], Coroutine[Any, Any, dict[str, str]]]


def test_m3_unit_aisle_aware_picking_path_never_clips_racks_and_rebalance_reduces_stddev() -> None:
    """Pure-Python unit tests verifying zero rack intersection on 3D aisle path & rack-load stddev drop."""
    racks = [
        rack_to_obstacle(code="R1", aisle_code="A1", pos_x=6.0, pos_z=10.0, width_m=8.0, depth_m=1.6),
        rack_to_obstacle(code="R2", aisle_code="A2", pos_x=6.0, pos_z=16.0, width_m=8.0, depth_m=1.6),
        rack_to_obstacle(code="R3", aisle_code="A1", pos_x=20.0, pos_z=10.0, width_m=8.0, depth_m=1.6),
        rack_to_obstacle(code="R4", aisle_code="A2", pos_x=20.0, pos_z=16.0, width_m=8.0, depth_m=1.6),
    ]
    stops = [
        {"bin_id": "b1", "bin_code": "B-01", "pos_x": 24.0, "pos_y": 1.5, "pos_z": 16.0},
        {"bin_id": "b2", "bin_code": "B-02", "pos_x": 8.0, "pos_y": 0.0, "pos_z": 10.0},
        {"bin_id": "b3", "bin_code": "B-03", "pos_x": 22.0, "pos_y": 3.0, "pos_z": 10.0},
        {"bin_id": "b4", "bin_code": "B-04", "pos_x": 10.0, "pos_y": 1.5, "pos_z": 16.0},
    ]
    res = build_aisle_aware_picking_path(
        dock_x=15.0,
        dock_z=2.0,
        floor_width_m=40.0,
        floor_depth_m=30.0,
        racks=racks,
        stops=stops,
    )
    assert res["stops_count"] == 4
    assert res["optimized_distance_m"] <= res["naive_distance_m"]
    poly = res["polyline_3d"]
    assert len(poly) >= 6
    # Verify every horizontal corridor segment avoids every rack interior
    for i in range(len(poly) - 1):
        p1, p2 = poly[i], poly[i + 1]
        if p1[0] == p2[0] and p1[2] == p2[2]:
            continue  # vertical pick-reach segment at bin
        for rk in racks:
            assert not segment_intersects_rack(p1[0], p1[2], p2[0], p2[2], rk), (
                f"Corridor segment {p1}->{p2} clipped through rack {rk.code}"
            )

    # Space Rebalance solver reduces rack load std-dev
    reb = rebalance_rack_loads(
        racks=[
            RackLoadSnapshot("r1", "R-HEAVY", "AMBIENT", Decimal("7500"), Decimal("8000")),
            RackLoadSnapshot("r2", "R-LIGHT", "AMBIENT", Decimal("500"), Decimal("8000")),
        ],
        stocks=[
            RebalanceStockItem(
                product_id="p1",
                sku="SKU-A",
                storage_type="AMBIENT",
                unit_weight_kg=Decimal("10"),
                unit_volume_m3=Decimal("0.01"),
                batch_id="bat1",
                from_bin_id="b-src",
                from_bin_code="B-SRC",
                from_rack_id="r1",
                from_pos=(6.0, 0.0, 10.0),
                qty_available=Decimal("200"),
            )
        ],
        empty_bins=[
            RebalanceEmptyBin(
                bin_id="b-dst",
                bin_code="B-DST",
                rack_id="r2",
                rack_code="R-LIGHT",
                zone_type="AMBIENT",
                pos=(20.0, 0.0, 10.0),
                max_weight_kg=Decimal("2500"),
                max_volume_m3=Decimal("10"),
            )
        ],
    )
    assert reb["moves_recommended"] == 1
    assert reb["rack_load_stddev_after"] < reb["rack_load_stddev_before"]
    assert reb["max_rack_load_pct_after"] < reb["max_rack_load_pct_before"]


@pytest.mark.asyncio
async def test_m3_e2e_procurement_two_level_approval_partial_receiving_and_scorecards(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Full M3 Track C + Track F E2E:
    Suggestion -> PR (> 50M VND -> 2-level Approval) -> Maker-Checker & Duplicate Guards
    -> Convert PR to PO -> Send PO -> 2 Partial GRNs (60% + 40%) -> Over-Receipt Guard
    -> Expected Receiving Schedule -> Persisted Supplier Evaluation Scorecards.
    """
    ctrl_hdr = await auth_headers("ctrl_tonkho", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    if not (is_feature_enabled("FEATURE_PROCUREMENT") and is_feature_enabled("FEATURE_WORKFLOWS")):
        assert (await client.get("/api/v1/purchase-requisitions", headers=ctrl_hdr)).status_code == 404
        assert (await client.get("/api/v1/approvals/pending", headers=mgr_hdr)).status_code == 404
        return
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    rec_hdr = await auth_headers("staff_nhap", "Password123!")

    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    prod = await db_session.scalar(select(Product).where(Product.is_active.is_(True)).order_by(Product.sku.asc()))
    sup = await db_session.scalar(select(Supplier).where(Supplier.is_active.is_(True)).order_by(Supplier.code.asc()))
    stg_bin = await db_session.scalar(
        select(WarehouseBin).where(
            WarehouseBin.warehouse_id == wh.id,  # type: ignore[union-attr]
            WarehouseBin.bin_type == "STAGING",
            WarehouseBin.status == "ACTIVE",
        )
    )
    assert wh is not None and prod is not None and sup is not None and stg_bin is not None

    # 1. Supplier-Product catalog upsert & read
    sp_resp = await client.post(
        f"/api/v1/suppliers/{sup.id}/products",
        headers=mgr_hdr,
        json={
            "product_id": str(prod.id),
            "supplier_sku": f"VEND-{prod.sku}",
            "unit_price": "1000000.00",
            "moq": "50",
            "order_multiple": "10",
            "lead_time_days": 5,
            "is_preferred": True,
        },
    )
    assert sp_resp.status_code == 201
    assert sp_resp.json()["data"]["supplier_sku"] == f"VEND-{prod.sku}"

    # 2. Replenishment suggestions refresh & listing
    sugg_resp = await client.get(f"/api/v1/replenishment/suggestions?warehouse_id={wh.id}", headers=ctrl_hdr)
    assert sugg_resp.status_code == 200
    assert isinstance(sugg_resp.json()["data"], list)

    # 3. Create high-value PR (100 units * 1,000,000 = 100M VND > 50M VND -> triggers 2-level rule!)
    pr_create = await client.post(
        "/api/v1/purchase-requisitions",
        headers=ctrl_hdr,
        json={
            "warehouse_id": str(wh.id),
            "needed_by": (date.today() + timedelta(days=7)).isoformat(),
            "notes": "M3 E2E high-value replenishment PR",
            "items": [
                {
                    "product_id": str(prod.id),
                    "preferred_supplier_id": str(sup.id),
                    "requested_qty": "100",
                    "est_unit_price": "1000000.00",
                }
            ],
        },
    )
    assert pr_create.status_code == 201
    pr_id = pr_create.json()["data"]["id"]
    assert pr_create.json()["data"]["status"] == "DRAFT"

    # 4. Submit PR -> triggers 2-level ApprovalRequest (L1: WAREHOUSE_MANAGER, L2: SUPER_ADMIN)
    pr_sub = await client.post(f"/api/v1/purchase-requisitions/{pr_id}/submit", headers=ctrl_hdr)
    assert pr_sub.status_code == 200
    sub_data = pr_sub.json()["data"]
    assert sub_data["status"] == "SUBMITTED"
    assert sub_data["approval_total_levels"] == 2
    apr_id = sub_data["approval_request_id"]
    assert apr_id is not None

    # 4a. Maker-Checker guard: requester cannot self-approve
    self_apr = await client.post(f"/api/v1/approvals/{apr_id}/approve", headers=ctrl_hdr, json={"note": "self"})
    assert self_apr.status_code == 403

    # 4b. Manager sees it in pending inbox and approves Level 1 -> still PENDING at Level 2!
    mgr_inbox = await client.get("/api/v1/approvals/pending", headers=mgr_hdr)
    assert mgr_inbox.status_code == 200
    assert any(r["id"] == apr_id for r in mgr_inbox.json()["data"])

    l1_resp = await client.post(f"/api/v1/approvals/{apr_id}/approve", headers=mgr_hdr, json={"note": "L1 OK"})
    assert l1_resp.status_code == 200
    assert l1_resp.json()["data"]["status"] == "PENDING"
    assert l1_resp.json()["data"]["current_level"] == 2

    # 4c. Same manager cannot approve Level 2 (duplicate approver + role check)
    dup_resp = await client.post(f"/api/v1/approvals/{apr_id}/approve", headers=mgr_hdr, json={"note": "L2 dup"})
    assert dup_resp.status_code == 403

    # 4d. SUPER_ADMIN approves Level 2 -> ApprovalRequest APPROVED & PR atomically transitions to APPROVED!
    l2_resp = await client.post(f"/api/v1/approvals/{apr_id}/approve", headers=admin_hdr, json={"note": "L2 Final"})
    assert l2_resp.status_code == 200
    assert l2_resp.json()["data"]["status"] == "APPROVED"

    pr_after = await client.get(f"/api/v1/purchase-requisitions/{pr_id}", headers=mgr_hdr)
    assert pr_after.json()["data"]["status"] == "APPROVED"

    # 5. Convert APPROVED PR to PO, Approve & Send PO
    conv_resp = await client.post(f"/api/v1/purchase-requisitions/{pr_id}/convert-to-po", headers=mgr_hdr)
    assert conv_resp.status_code == 201
    assert conv_resp.json()["data"]["status"] == "CONVERTED"
    po_id = conv_resp.json()["data"]["purchase_orders"][0]["id"]

    po_apr = await client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers=admin_hdr)
    assert po_apr.status_code == 200
    assert po_apr.json()["data"]["status"] == "APPROVED"

    po_send = await client.post(f"/api/v1/purchase-orders/{po_id}/send", headers=mgr_hdr)
    assert po_send.status_code == 200
    assert po_send.json()["data"]["status"] == "SENT"
    po_item_id = po_send.json()["data"]["items"][0]["id"]

    # 6. Partial Expected Receiving: Truck #1 (60 units out of 100)
    asn1 = await client.post(
        f"/api/v1/purchase-orders/{po_id}/create-inbound",
        headers=rec_hdr,
        json={
            "carrier_name": "Viettel Logistics",
            "vehicle_plate": "51C-123.45",
            "items": [{"purchase_order_item_id": po_item_id, "expected_qty": "60"}],
        },
    )
    assert asn1.status_code == 201
    inb1_id = asn1.json()["data"]["id"]
    inb1_item_id = asn1.json()["data"]["items"][0]["id"]

    # Expected Receiving Schedule shows open PO + ASN
    sched = await client.get(f"/api/v1/inbound-orders/expected-schedule?warehouse_id={wh.id}", headers=rec_hdr)
    assert sched.status_code == 200
    assert sched.json()["data"]["total_expected_arrivals"] >= 2

    rec1 = await client.post(
        f"/api/v1/inbound-orders/{inb1_id}/receive",
        headers=rec_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": inb1_item_id,
                    "batch_code": f"LOT-M3-TRK1-{uuid.uuid4().hex[:5].upper()}",
                    "received_qty": "60",
                    "staging_bin_id": str(stg_bin.id),
                    "manufactured_date": (date.today() - timedelta(days=5)).isoformat(),
                    "expiry_date": (date.today() + timedelta(days=180)).isoformat(),
                }
            ]
        },
    )
    assert rec1.status_code == 200
    assert rec1.json()["data"]["purchase_order_status"] == "PARTIALLY_RECEIVED"

    # 7. Partial Expected Receiving: Truck #2 (remaining 40 units) + cumulative over-receipt guard check
    asn2 = await client.post(
        f"/api/v1/purchase-orders/{po_id}/create-inbound",
        headers=rec_hdr,
        json={"items": [{"purchase_order_item_id": po_item_id, "expected_qty": "40"}]},
    )
    assert asn2.status_code == 201
    inb2_id = asn2.json()["data"]["id"]
    inb2_item_id = asn2.json()["data"]["items"][0]["id"]

    # Trying to receive 60 (cumulative 120 > 100 * 1.05) must fail cleanly
    over_rec = await client.post(
        f"/api/v1/inbound-orders/{inb2_id}/receive",
        headers=rec_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": inb2_item_id,
                    "batch_code": f"LOT-M3-OVR-{uuid.uuid4().hex[:5].upper()}",
                    "received_qty": "60",
                    "staging_bin_id": str(stg_bin.id),
                }
            ]
        },
    )
    assert over_rec.status_code == 422

    # Receiving exact remaining 40 transitions PO -> RECEIVED!
    rec2 = await client.post(
        f"/api/v1/inbound-orders/{inb2_id}/receive",
        headers=rec_hdr,
        json={
            "items": [
                {
                    "inbound_item_id": inb2_item_id,
                    "batch_code": f"LOT-M3-TRK2-{uuid.uuid4().hex[:5].upper()}",
                    "received_qty": "40",
                    "staging_bin_id": str(stg_bin.id),
                    "manufactured_date": (date.today() - timedelta(days=4)).isoformat(),
                    "expiry_date": (date.today() + timedelta(days=180)).isoformat(),
                }
            ]
        },
    )
    assert rec2.status_code == 200
    assert rec2.json()["data"]["purchase_order_status"] == "RECEIVED"

    po_final = await client.get(f"/api/v1/purchase-orders/{po_id}", headers=mgr_hdr)
    assert po_final.json()["data"]["status"] == "RECEIVED"
    assert po_final.json()["data"]["received_progress_pct"] == 100.0

    # 8. Persisted Supplier Evaluation Scorecards
    evals = await client.post("/api/v1/suppliers/evaluations/recalculate", headers=mgr_hdr)
    assert evals.status_code == 200
    assert evals.json()["data"]["records_processed"] >= 1
    sc_hist = await client.get(f"/api/v1/suppliers/{sup.id}/scorecard", headers=mgr_hdr)
    assert sc_hist.status_code == 200
    assert len(sc_hist.json()["data"]["history"]) >= 1


@pytest.mark.asyncio
async def test_m3_exceptions_sla_and_scheduled_reports(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify Operational Exceptions (SCRAP conserving stock), SLA Dashboard, and Scheduled Reports XLSX download."""
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    if not is_feature_enabled("FEATURE_WORKFLOWS"):
        assert (await client.get("/api/v1/exceptions", headers=mgr_hdr)).status_code == 404
        assert (await client.get("/api/v1/sla/policies", headers=mgr_hdr)).status_code == 404
        assert (await client.get("/api/v1/scheduled-reports", headers=mgr_hdr)).status_code == 404
        return

    # Pick an available stock row for SCRAP exception disposition test
    stk = await db_session.scalar(
        select(InventoryStock).where(
            (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) >= 10
        )
    )
    assert stk is not None
    qty_before = stk.qty_on_hand

    # 1. Create & Resolve Operational Exception with SCRAP disposition
    exc_create = await client.post(
        "/api/v1/exceptions",
        headers=mgr_hdr,
        json={
            "exception_type": "QC_FAIL",
            "severity": "HIGH",
            "warehouse_id": str(stk.warehouse_id),
            "batch_id": str(stk.batch_id),
            "bin_id": str(stk.bin_id),
            "affected_qty": "2",
            "title": "Hư hỏng 2 đơn vị trong quá trình kiểm tra M3",
        },
    )
    assert exc_create.status_code == 201
    exc_id = exc_create.json()["data"]["id"]

    exc_res = await client.post(
        f"/api/v1/exceptions/{exc_id}/resolve",
        headers=mgr_hdr,
        json={"disposition": "SCRAP", "resolution_notes": "Đã lập biên bản hủy"},
    )
    assert exc_res.status_code == 200
    assert exc_res.json()["data"]["status"] == "RESOLVED"
    assert exc_res.json()["data"]["adjustment_code"] is not None

    await db_session.refresh(stk)
    assert stk.qty_on_hand == qty_before - Decimal("2")

    # 2. SLA Policies & Dashboard evaluation
    pol_resp = await client.get("/api/v1/sla/policies", headers=mgr_hdr)
    assert pol_resp.status_code == 200
    assert len(pol_resp.json()["data"]) >= 4

    sla_dash = await client.get("/api/v1/sla/dashboard?refresh=true", headers=mgr_hdr)
    assert sla_dash.status_code == 200
    assert "compliance_pct" in sla_dash.json()["data"]["summary"]

    # 3. Scheduled Reports: Create -> Run Now -> Download real XLSX binary
    sr_create = await client.post(
        "/api/v1/scheduled-reports",
        headers=mgr_hdr,
        json={
            "name": "BC01 Kiểm thử M3",
            "report_type": "BC01_INVENTORY_SUMMARY",
            "format": "xlsx",
            "cron_expression": "0 7 * * 1",
            "recipient_emails": ["ops@smartwms.vn"],
        },
    )
    assert sr_create.status_code == 201
    sr_id = sr_create.json()["data"]["id"]

    run_resp = await client.post(f"/api/v1/scheduled-reports/{sr_id}/run-now", headers=mgr_hdr)
    assert run_resp.status_code == 200
    run_data = run_resp.json()["data"]
    assert run_data["status"] == "SUCCESS"
    assert run_data["row_count"] > 0
    assert run_data["file_size_bytes"] > 100

    dl_resp = await client.get(f"/api/v1/scheduled-reports/runs/{run_data['id']}/download", headers=mgr_hdr)
    assert dl_resp.status_code == 200
    assert dl_resp.content[:2] == b"PK"  # Valid XLSX ZIP header


@pytest.mark.asyncio
async def test_m3_advanced_3d_digital_twin_endpoints_and_read_only_simulation(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: AuthHelper,
) -> None:
    """Verify Track D: Scene ETag 304, Utilization, Real Aisle Picking Path, Real DB Playback, Read-Only Simulation & Layout Sync."""
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")

    wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    assert wh is not None

    # 1. Enriched 3D Scene + ETag 304 Not Modified
    scene_resp = await client.get(f"/api/v1/digital-twin/warehouses/{wh.id}/scene", headers=mgr_hdr)
    assert scene_resp.status_code == 200
    etag = scene_resp.headers.get("etag")
    assert etag
    scene_data = scene_resp.json()["data"]
    assert len(scene_data["bins"]) > 0
    sample_bin = scene_data["bins"][0]
    assert "volumetric_pct" in sample_bin
    assert "weight_pct" in sample_bin
    assert "pick_count_30d" in sample_bin
    assert "max_age_days" in sample_bin
    assert "rack_load_pct" in sample_bin

    not_mod = await client.get(
        f"/api/v1/digital-twin/warehouses/{wh.id}/scene",
        headers={**mgr_hdr, "If-None-Match": etag},
    )
    assert not_mod.status_code == 304

    # 2. Spatial Utilization Analytics
    util_resp = await client.get(f"/api/v1/digital-twin/warehouses/{wh.id}/utilization", headers=mgr_hdr)
    assert util_resp.status_code == 200
    util = util_resp.json()["data"]["summary"]
    assert util["total_bins"] > 0
    assert 0.0 <= util["honeycombing_index_pct"] <= 100.0
    assert 0.0 <= util["ergonomic_a_class_pct"] <= 100.0

    # 3. Real Outbound Aisle-Aware 3D Picking Path
    oo_with_picks = await db_session.scalar(
        select(OutboundOrder)
        .join(PickTask, PickTask.outbound_order_id == OutboundOrder.id)
        .where(OutboundOrder.warehouse_id == wh.id)
        .limit(1)
    )
    assert oo_with_picks is not None
    path_resp = await client.get(
        f"/api/v1/digital-twin/warehouses/{wh.id}/picking-path/{oo_with_picks.id}",
        headers=mgr_hdr,
    )
    assert path_resp.status_code == 200
    path_data = path_resp.json()["data"]
    assert path_data["stops_count"] >= 1
    assert len(path_data["polyline_3d"]) >= 2
    assert path_data["optimized_distance_m"] <= path_data["naive_distance_m"]

    # 4. Real Chronological DB Playback (strictly scoped to warehouse)
    pb_resp = await client.get(f"/api/v1/digital-twin/warehouses/{wh.id}/playback?limit=50", headers=mgr_hdr)
    if is_feature_enabled("FEATURE_TWIN_PLAYBACK"):
        assert pb_resp.status_code == 200
        pb = pb_resp.json()["data"]
        assert pb["count"] > 0
        seqs = [e["sequence_no"] for e in pb["events"]]
        assert seqs == sorted(seqs)  # Strictly chronological ascending
        assert len(pb["events"][0]["from_pos"]) == 3
        assert len(pb["events"][0]["to_pos"]) == 3
    else:
        assert pb_resp.status_code == 404

    # 5. Deterministic What-If Simulation (SLOTTING, REBALANCE, INBOUND_WAVE_FIT) — ZERO stock mutation!
    total_oh_before = await db_session.scalar(select(func.sum(InventoryStock.qty_on_hand)))
    for scenario in ("SLOTTING_PREVIEW", "REBALANCE_PREVIEW", "INBOUND_WAVE_FIT"):
        sim_resp = await client.post(
            f"/api/v1/digital-twin/warehouses/{wh.id}/simulate",
            headers=mgr_hdr,
            json={"scenario_type": scenario, "params": {"max_moves": 5}},
        )
        if is_feature_enabled("FEATURE_TWIN_WHATIF"):
            assert sim_resp.status_code == 200
            assert sim_resp.json()["data"]["read_only"] is True
        else:
            assert sim_resp.status_code == 404
    total_oh_after = await db_session.scalar(select(func.sum(InventoryStock.qty_on_hand)))
    assert total_oh_before == total_oh_after

    # 6. SPACE_REBALANCE optimization run generates real moves & detail includes 3D coordinates
    opt_resp = await client.post(
        "/api/v1/optimization/run",
        headers=mgr_hdr,
        json={"warehouse_id": str(wh.id), "algorithm_type": "SPACE_REBALANCE", "input_params": {"max_moves": 5}},
    )
    if is_feature_enabled("FEATURE_OPT_ADVANCED"):
        assert opt_resp.status_code == 201
        opt_id = opt_resp.json()["data"]["id"]
        opt_detail = await client.get(f"/api/v1/optimization/runs/{opt_id}", headers=mgr_hdr)
        assert opt_detail.status_code == 200
        assert "rack_load_stddev_after" in opt_detail.json()["data"]["summary_metrics"]
    else:
        assert opt_resp.status_code == 404

    # 7. Layout Edit synchronizes child bin coordinates cleanly
    rack = await db_session.scalar(
        select(WarehouseRack)
        .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
        .where(WarehouseZone.warehouse_id == wh.id)
        .limit(1)
    )
    assert rack is not None
    child_bin = await db_session.scalar(
        select(WarehouseBin)
        .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
        .where(WarehouseLevel.rack_id == rack.id)
        .limit(1)
    )
    assert child_bin is not None
    old_bx = child_bin.pos_x
    old_rx = rack.pos_x

    lay_resp = await client.patch(
        f"/api/v1/digital-twin/warehouses/{wh.id}/layout",
        headers=mgr_hdr,
        json={
            "racks": [
                {
                    "rack_id": str(rack.id),
                    "pos_x": str(old_rx + Decimal("1.0")),
                    "pos_y": str(rack.pos_y),
                    "pos_z": str(rack.pos_z),
                    "rotation_y_deg": str(rack.rotation_y_deg),
                }
            ]
        },
    )
    assert lay_resp.status_code == 200
    await db_session.refresh(child_bin)
    assert child_bin.pos_x == old_bx + Decimal("1.0")

