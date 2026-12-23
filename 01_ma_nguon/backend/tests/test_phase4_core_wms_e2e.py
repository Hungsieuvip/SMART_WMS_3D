"""Phase 4 Comprehensive End-to-End Regression Suite (9 Required Core WMS & Feature-Flag Scenarios).

Scenarios verified:
1. Direct Inbound -> QR Scan -> Receive -> Batch -> QC PASS -> Putaway -> Stock & BatchEvent Ledger
2. QC FAIL -> Batch Quarantined -> Blocked from Outbound Allocation
3. Direct Outbound -> FEFO Earliest-Expiry Batch -> Pick + QR Scan -> Dispatch -> Stock & Ledger
4. Bin-to-Bin Stock Transfer -> Accurate Stock on Source & Destination Bins
5. Cycle Count -> Variance -> Recount -> Adjustment Voucher Approved -> Stock Updated
6. Batch Recall -> Approved -> Stock Quarantined, Blocked from Outbound, & Crimson Red (RECALLED) in 3D Scene
7. Realtime WebSocket (/ws/alerts) Broadcast Fires Immediately on Batch Expiry Scan
8. Default Lean Mode (flags=false): Hidden APIs Return 404 while All Preserved Core APIs Return 200
9. Full Mode (all 7 flags=true): Restores All Hidden ERP/BI/BPM/Twin/Optimization Endpoints to Full Operation
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import ws as ws_mod
from app.core.config import get_settings
from app.core.rate_limit import reset_all_rate_limiters
from app.infrastructure.db.models import (
    Batch,
    BatchEvent,
    InventoryAdjustment,
    InventoryStock,
    Product,
    ProductCategory,
    Supplier,
    User,
    Warehouse,
    WarehouseBin,
)
from app.infrastructure.db.session import get_async_session
from app.infrastructure.websocket.connection_manager import ws_manager
from app.main import create_app

AuthHelper = Callable[[str, str], Coroutine[Any, Any, dict[str, str]]]


class _SubscriberWebSocket:
    """In-memory WebSocket test double capturing broadcast JSON frames and close codes."""

    def __init__(self, *, ticket: str | None = None) -> None:
        self.query_params: dict[str, str] = {"ticket": ticket} if ticket else {}
        self.cookies: dict[str, str] = {}
        self.accepted: bool = False
        self.closed_code: int | None = None
        self.closed_reason: str | None = None
        self.messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, payload: dict[str, Any]) -> None:
        self.messages.append(payload)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.closed_code = code
        self.closed_reason = reason


@asynccontextmanager
async def _phase4_client(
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


async def _login_hdr(ac: httpx.AsyncClient, username: str) -> dict[str, str]:
    r = await ac.post("/api/v1/auth/login", json={"username": username, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


async def _get_empty_amb_bins(
    db_session: AsyncSession, wh_id: uuid.UUID, count: int = 1
) -> list[WarehouseBin]:
    occupied = (
        select(InventoryStock.id)
        .where(InventoryStock.bin_id == WarehouseBin.id, InventoryStock.qty_on_hand > 0)
        .exists()
    )
    rows = (
        await db_session.execute(
            select(WarehouseBin)
            .where(
                WarehouseBin.warehouse_id == wh_id,
                WarehouseBin.bin_type == "STANDARD",
                WarehouseBin.status == "ACTIVE",
                WarehouseBin.code.contains("AMB04") | WarehouseBin.code.contains("AMB05"),
                ~occupied,
            )
            .order_by(WarehouseBin.code.asc())
            .limit(count)
        )
    ).scalars().all()
    assert len(rows) == count
    return list(rows)


async def _create_isolated_product(
    ac: httpx.AsyncClient,
    db_session: AsyncSession,
    mgr_hdr: dict[str, str],
    *,
    prefix: str,
    storage_type: str = "AMBIENT",
) -> dict[str, Any]:
    cat = await db_session.scalar(select(ProductCategory).limit(1))
    assert cat is not None
    sku = f"SKU-{prefix}-{uuid.uuid4().hex[:6].upper()}"
    resp = await ac.post(
        "/api/v1/products",
        headers=mgr_hdr,
        json={
            "sku": sku,
            "barcode": f"893{uuid.uuid4().int % 10_000_000_000:010d}",
            "name": f"Sản phẩm kiểm thử {sku}",
            "category_id": str(cat.id),
            "uom": "BOX",
            "storage_type": storage_type,
            "is_perishable": True,
            "shelf_life_days": 365,
            "unit_weight_kg": "0.500",
            "unit_volume_m3": "0.005",
            "min_stock_level": "10",
            "safety_stock": "5",
        },
    )
    assert resp.status_code == 201, resp.text
    created_id = resp.json()["data"]["id"]
    detail = await ac.get(f"/api/v1/products/{created_id}", headers=mgr_hdr)
    assert detail.status_code == 200
    return detail.json()["data"]


# ==============================================================================
# SCENARIO 1: Direct Inbound -> QR Scan -> Batch -> QC PASS -> Putaway -> Ledger
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_1_direct_inbound_qr_scan_qc_pass_putaway_and_ledger(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(db_session, monkeypatch) as ac:
        ctrl_hdr = await _login_hdr(ac, "ctrl_tonkho")
        mgr_hdr = await _login_hdr(ac, "mgr_kho")
        recv_hdr = await _login_hdr(ac, "staff_nhap")
        qc_hdr = await _login_hdr(ac, "qc_vien")

        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        sup = await db_session.scalar(select(Supplier).where(Supplier.is_active.is_(True)).limit(1))
        assert wh is not None and sup is not None

        qrt_bin = await db_session.scalar(
            select(WarehouseBin).where(
                WarehouseBin.warehouse_id == wh.id,
                WarehouseBin.bin_type == "QUARANTINE",
                WarehouseBin.status == "ACTIVE",
            )
        )
        std_bin = (await _get_empty_amb_bins(db_session, wh.id, 1))[0]
        assert qrt_bin is not None and std_bin is not None

        prod = await _create_isolated_product(ac, db_session, mgr_hdr, prefix="P4S1")

        # 1. Create direct Inbound Order (no PO) & confirm directly (no Workflow engine)
        inb_r = await ac.post(
            "/api/v1/inbound-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": str(wh.id),
                "supplier_id": str(sup.id),
                "expected_date": date.today().isoformat(),
                "notes": "Phase 4 Scenario 1 Direct Inbound",
                "items": [{"product_id": prod["id"], "expected_qty": "40", "unit_price": "120000"}],
            },
        )
        assert inb_r.status_code == 201, inb_r.text
        inb_id = inb_r.json()["data"]["id"]
        inb_item_id = inb_r.json()["data"]["item_ids"][0]

        conf_r = await ac.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)
        assert conf_r.status_code == 200
        assert conf_r.json()["data"]["status"] == "CONFIRMED"

        # 2. QR/Barcode Scan verification during RECEIVING
        scan_r = await ac.post(
            "/api/v1/scan/verify",
            headers=recv_hdr,
            json={
                "warehouse_id": str(wh.id),
                "operation_type": "RECEIVING",
                "scanned_code": prod["barcode"],
                "expected_entity_type": "PRODUCT",
                "expected_entity_id": prod["id"],
                "reference_type": "INBOUND_ORDER",
                "reference_id": inb_id,
            },
        )
        assert scan_r.status_code == 200
        assert scan_r.json()["data"]["match_result"] == "MATCH"

        # 3. Receive into quarantine bin -> creates Batch in PENDING_QC
        batch_code = f"LOT-P4S1-{uuid.uuid4().hex[:6].upper()}"
        rec_r = await ac.post(
            f"/api/v1/inbound-orders/{inb_id}/receive",
            headers=recv_hdr,
            json={
                "items": [
                    {
                        "inbound_item_id": inb_item_id,
                        "received_qty": "40",
                        "batch_code": batch_code,
                        "manufactured_date": (date.today() - timedelta(days=10)).isoformat(),
                        "expiry_date": (date.today() + timedelta(days=240)).isoformat(),
                        "staging_bin_id": str(qrt_bin.id),
                        "scan_proof": {
                            "scanned_bin_code": qrt_bin.location_qr_token,
                            "scanned_batch_or_barcode": prod["barcode"],
                        },
                    }
                ]
            },
        )
        assert rec_r.status_code == 200, rec_r.text
        inb_det = (await ac.get(f"/api/v1/inbound-orders/{inb_id}", headers=mgr_hdr)).json()["data"]
        batch_id = inb_det["items"][0]["batch_id"]
        assert batch_id is not None
        assert inb_det["items"][0]["verified_by_scan"] is True

        # 4. QC PASS -> releases batch
        qc_r = await ac.post(
            "/api/v1/qc-inspections",
            headers=qc_hdr,
            json={
                "batch_id": batch_id,
                "warehouse_id": str(wh.id),
                "bin_id": str(qrt_bin.id),
                "reference_type": "INBOUND",
                "reference_id": inb_id,
                "inspected_qty": "40",
                "passed_qty": "40",
                "failed_qty": "0",
                "result": "PASS",
            },
        )
        assert qc_r.status_code == 201, qc_r.text
        assert qc_r.json()["data"]["batch_status"] == "RELEASED"

        batch_obj = await db_session.get(Batch, uuid.UUID(batch_id))
        assert batch_obj is not None

        # 5. Scan Batch QR & Target Bin QR -> Putaway into STANDARD bin
        put_scan = await ac.post(
            "/api/v1/scan/verify",
            headers=recv_hdr,
            json={
                "warehouse_id": str(wh.id),
                "operation_type": "PUTAWAY",
                "scanned_code": batch_obj.qr_token,
                "expected_entity_type": "BATCH",
                "expected_entity_id": batch_id,
            },
        )
        assert put_scan.status_code == 200
        assert put_scan.json()["data"]["match_result"] == "MATCH"

        put_r = await ac.post(
            f"/api/v1/inbound-orders/{inb_id}/putaway",
            headers=recv_hdr,
            json={
                "allocations": [
                    {
                        "inbound_item_id": inb_item_id,
                        "from_bin_id": str(qrt_bin.id),
                        "to_bin_id": str(std_bin.id),
                        "quantity": "40",
                        "scan_proof": {
                            "scanned_bin_code": std_bin.location_qr_token,
                            "scanned_batch_or_barcode": batch_obj.qr_token,
                        },
                    }
                ]
            },
        )
        assert put_r.status_code == 200, put_r.text
        assert put_r.json()["data"]["status"] == "COMPLETED"

        # 6. Verify InventoryStock & BatchEvent ledger
        stk_dest = await db_session.scalar(
            select(InventoryStock)
            .where(InventoryStock.batch_id == batch_obj.id, InventoryStock.bin_id == std_bin.id)
            .execution_options(populate_existing=True)
        )
        assert stk_dest is not None
        assert stk_dest.qty_on_hand == Decimal("40.000")
        assert stk_dest.qty_quarantined == Decimal("0.000")
        assert stk_dest.qty_available == Decimal("40.000")

        events = (
            await db_session.execute(select(BatchEvent).where(BatchEvent.batch_id == batch_obj.id))
        ).scalars().all()
        event_types = {e.event_type for e in events}
        assert "RECEIVED" in event_types
        assert any(t in event_types for t in ("QC_PASSED", "RELEASED", "QC_INSPECTED"))
        assert "PUTAWAY" in event_types


# ==============================================================================
# SCENARIO 2: QC FAIL -> Quarantined -> Blocked from Outbound
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_2_qc_fail_quarantines_batch_and_blocks_outbound(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(db_session, monkeypatch) as ac:
        ctrl_hdr = await _login_hdr(ac, "ctrl_tonkho")
        mgr_hdr = await _login_hdr(ac, "mgr_kho")
        recv_hdr = await _login_hdr(ac, "staff_nhap")
        qc_hdr = await _login_hdr(ac, "qc_vien")

        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        sup = await db_session.scalar(select(Supplier).where(Supplier.is_active.is_(True)).limit(1))
        qrt_bin = await db_session.scalar(
            select(WarehouseBin).where(
                WarehouseBin.warehouse_id == wh.id,  # type: ignore[union-attr]
                WarehouseBin.bin_type == "QUARANTINE",
                WarehouseBin.status == "ACTIVE",
            )
        )
        assert wh is not None and sup is not None and qrt_bin is not None

        prod = await _create_isolated_product(ac, db_session, mgr_hdr, prefix="P4S2")

        inb_r = await ac.post(
            "/api/v1/inbound-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": str(wh.id),
                "supplier_id": str(sup.id),
                "expected_date": date.today().isoformat(),
                "items": [{"product_id": prod["id"], "expected_qty": "25", "unit_price": "90000"}],
            },
        )
        assert inb_r.status_code == 201
        inb_id = inb_r.json()["data"]["id"]
        inb_item_id = inb_r.json()["data"]["item_ids"][0]
        assert (await ac.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)).status_code == 200

        batch_code = f"LOT-P4S2-{uuid.uuid4().hex[:6].upper()}"
        assert (
            await ac.post(
                f"/api/v1/inbound-orders/{inb_id}/receive",
                headers=recv_hdr,
                json={
                    "items": [
                        {
                            "inbound_item_id": inb_item_id,
                            "received_qty": "25",
                            "batch_code": batch_code,
                            "manufactured_date": (date.today() - timedelta(days=5)).isoformat(),
                            "expiry_date": (date.today() + timedelta(days=180)).isoformat(),
                            "staging_bin_id": str(qrt_bin.id),
                        }
                    ]
                },
            )
        ).status_code == 200

        inb_det = (await ac.get(f"/api/v1/inbound-orders/{inb_id}", headers=mgr_hdr)).json()["data"]
        batch_id = inb_det["items"][0]["batch_id"]

        # QC FAIL -> 100% failed_qty
        qc_fail = await ac.post(
            "/api/v1/qc-inspections",
            headers=qc_hdr,
            json={
                "batch_id": batch_id,
                "warehouse_id": str(wh.id),
                "bin_id": str(qrt_bin.id),
                "reference_type": "INBOUND",
                "reference_id": inb_id,
                "inspected_qty": "25",
                "passed_qty": "0",
                "failed_qty": "25",
                "result": "FAIL",
                "notes": "Bao bì rách ẩm, không đạt QC",
            },
        )
        assert qc_fail.status_code == 201, qc_fail.text
        assert qc_fail.json()["data"]["batch_status"] in ("QUARANTINED", "REJECTED")

        stk = await db_session.scalar(
            select(InventoryStock)
            .where(InventoryStock.batch_id == uuid.UUID(batch_id))
            .execution_options(populate_existing=True)
        )
        assert stk is not None
        assert stk.qty_on_hand == Decimal("25.000")
        assert stk.qty_quarantined == Decimal("25.000")
        assert stk.qty_available == Decimal("0.000")

        # Attempt Outbound Allocation -> MUST fail with 409 INSUFFICIENT_ELIGIBLE_STOCK
        oo_r = await ac.post(
            "/api/v1/outbound-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": str(wh.id),
                "picking_strategy": "FEFO",
                "items": [{"product_id": prod["id"], "requested_qty": "5", "unit_price": "150000"}],
            },
        )
        assert oo_r.status_code == 201
        oo_id = oo_r.json()["data"]["id"]
        assert (await ac.post(f"/api/v1/outbound-orders/{oo_id}/approve", headers=mgr_hdr)).status_code == 200
        alloc_r = await ac.post(f"/api/v1/outbound-orders/{oo_id}/allocate", headers=mgr_hdr)
        assert alloc_r.status_code == 409
        assert alloc_r.json()["error"]["code"] == "INSUFFICIENT_ELIGIBLE_STOCK"


# ==============================================================================
# SCENARIO 3: Direct Outbound -> FEFO Earliest Expiry -> QR Pick -> Dispatch
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_3_direct_outbound_fefo_qr_pick_dispatch_and_ledger(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(db_session, monkeypatch) as ac:
        ctrl_hdr = await _login_hdr(ac, "ctrl_tonkho")
        mgr_hdr = await _login_hdr(ac, "mgr_kho")
        recv_hdr = await _login_hdr(ac, "staff_nhap")
        qc_hdr = await _login_hdr(ac, "qc_vien")
        pick_hdr = await _login_hdr(ac, "staff_xuat")

        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        sup = await db_session.scalar(select(Supplier).where(Supplier.is_active.is_(True)).limit(1))
        qrt_bin = await db_session.scalar(
            select(WarehouseBin).where(
                WarehouseBin.warehouse_id == wh.id,  # type: ignore[union-attr]
                WarehouseBin.bin_type == "QUARANTINE",
                WarehouseBin.status == "ACTIVE",
            )
        )
        assert wh is not None and sup is not None and qrt_bin is not None
        std_bins = await _get_empty_amb_bins(db_session, wh.id, 2)

        prod = await _create_isolated_product(ac, db_session, mgr_hdr, prefix="P4S3")

        async def _receive_release_putaway(lot_suffix: str, days_to_expiry: int, target_bin: WarehouseBin) -> Batch:
            inb = await ac.post(
                "/api/v1/inbound-orders",
                headers=ctrl_hdr,
                json={
                    "warehouse_id": str(wh.id),
                    "supplier_id": str(sup.id),
                    "expected_date": date.today().isoformat(),
                    "items": [{"product_id": prod["id"], "expected_qty": "30", "unit_price": "100000"}],
                },
            )
            inb_id = inb.json()["data"]["id"]
            item_id = inb.json()["data"]["item_ids"][0]
            await ac.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)
            lot_code = f"LOT-P4S3-{lot_suffix}-{uuid.uuid4().hex[:4].upper()}"
            await ac.post(
                f"/api/v1/inbound-orders/{inb_id}/receive",
                headers=recv_hdr,
                json={
                    "items": [
                        {
                            "inbound_item_id": item_id,
                            "received_qty": "30",
                            "batch_code": lot_code,
                            "manufactured_date": (date.today() - timedelta(days=15)).isoformat(),
                            "expiry_date": (date.today() + timedelta(days=days_to_expiry)).isoformat(),
                            "staging_bin_id": str(qrt_bin.id),
                        }
                    ]
                },
            )
            b_id = (await ac.get(f"/api/v1/inbound-orders/{inb_id}", headers=mgr_hdr)).json()["data"]["items"][0]["batch_id"]
            await ac.post(
                "/api/v1/qc-inspections",
                headers=qc_hdr,
                json={
                    "batch_id": b_id,
                    "warehouse_id": str(wh.id),
                    "bin_id": str(qrt_bin.id),
                    "reference_type": "INBOUND",
                    "reference_id": inb_id,
                    "inspected_qty": "30",
                    "passed_qty": "30",
                    "failed_qty": "0",
                    "result": "PASS",
                },
            )
            put_res = await ac.post(
                f"/api/v1/inbound-orders/{inb_id}/putaway",
                headers=recv_hdr,
                json={
                    "allocations": [
                        {
                            "inbound_item_id": item_id,
                            "from_bin_id": str(qrt_bin.id),
                            "to_bin_id": str(target_bin.id),
                            "quantity": "30",
                        }
                    ]
                },
            )
            assert put_res.status_code == 200, put_res.text
            batch_row = await db_session.get(Batch, uuid.UUID(b_id))
            assert batch_row is not None
            return batch_row

        # Receive LATE batch first (FIFO older, expiry +200d) and EARLY batch second (FEFO winner, expiry +45d)
        _batch_late = await _receive_release_putaway("LATE", 200, std_bins[0])
        batch_early = await _receive_release_putaway("EARLY", 45, std_bins[1])

        # Create direct Outbound (no SO) with FEFO
        oo_r = await ac.post(
            "/api/v1/outbound-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": str(wh.id),
                "picking_strategy": "FEFO",
                "items": [{"product_id": prod["id"], "requested_qty": "18", "unit_price": "180000"}],
            },
        )
        assert oo_r.status_code == 201
        oo_id = oo_r.json()["data"]["id"]
        oo_code = oo_r.json()["data"]["order_code"]

        assert (await ac.post(f"/api/v1/outbound-orders/{oo_id}/approve", headers=mgr_hdr)).status_code == 200
        alloc_r = await ac.post(f"/api/v1/outbound-orders/{oo_id}/allocate", headers=mgr_hdr)
        assert alloc_r.status_code == 200
        tasks = alloc_r.json()["data"]["pick_tasks"]
        assert len(tasks) == 1
        assert tasks[0]["batch_code"] == batch_early.batch_code

        # QR Scan verify during PICKING + Complete Pick + Dispatch
        scan_pick = await ac.post(
            "/api/v1/scan/verify",
            headers=pick_hdr,
            json={
                "warehouse_id": str(wh.id),
                "operation_type": "PICKING",
                "scanned_code": batch_early.qr_token,
                "expected_entity_type": "BATCH",
                "expected_entity_id": str(batch_early.id),
                "reference_type": "OUTBOUND_ORDER",
                "reference_id": oo_id,
            },
        )
        assert scan_pick.status_code == 200
        assert scan_pick.json()["data"]["match_result"] == "MATCH"

        comp_r = await ac.post(
            f"/api/v1/outbound-orders/{oo_id}/pick-tasks/{tasks[0]['task_id']}/complete",
            headers=pick_hdr,
            json={
                "qty_picked": "18",
                "scan_proof": {
                    "scanned_bin_code": std_bins[1].location_qr_token,
                    "scanned_batch_or_barcode": batch_early.qr_token,
                },
            },
        )
        assert comp_r.status_code == 200, comp_r.text

        disp_r = await ac.post(f"/api/v1/outbound-orders/{oo_id}/dispatch", headers=pick_hdr)
        assert disp_r.status_code == 200
        assert disp_r.json()["data"]["status"] == "DISPATCHED"

        # Verify stock decreased (30 - 18 = 12) & BatchEvent + Traceability ledger recorded
        stk_early = await db_session.scalar(
            select(InventoryStock)
            .where(InventoryStock.batch_id == batch_early.id, InventoryStock.bin_id == std_bins[1].id)
            .execution_options(populate_existing=True)
        )
        assert stk_early is not None
        assert stk_early.qty_on_hand == Decimal("12.000")
        assert stk_early.qty_reserved == Decimal("0.000")

        events = (
            await db_session.execute(select(BatchEvent).where(BatchEvent.batch_id == batch_early.id))
        ).scalars().all()
        assert any(e.event_type in ("PICKED", "DISPATCHED") for e in events)

        trace_r = await ac.get(f"/api/v1/traceability/batches/{batch_early.batch_code}", headers=mgr_hdr)
        assert trace_r.status_code == 200
        assert any(o["outbound_code"] == oo_code for o in trace_r.json()["data"]["forward"]["outbound_orders"])


# ==============================================================================
# SCENARIO 4: Bin-to-Bin Transfer -> Accurate Stock on Both Bins
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_4_bin_to_bin_transfer_updates_both_bins_accurately(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(db_session, monkeypatch) as ac:
        ctrl_hdr = await _login_hdr(ac, "ctrl_tonkho")
        mgr_hdr = await _login_hdr(ac, "mgr_kho")
        pick_hdr = await _login_hdr(ac, "staff_xuat")
        recv_hdr = await _login_hdr(ac, "staff_nhap")

        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        assert wh is not None

        src_row = (
            await db_session.execute(
                select(InventoryStock, Product, WarehouseBin)
                .join(Product, Product.id == InventoryStock.product_id)
                .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
                .where(
                    InventoryStock.warehouse_id == wh.id,
                    Product.storage_type == "AMBIENT",
                    WarehouseBin.bin_type == "STANDARD",
                    (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) >= 15,
                )
                .limit(1)
            )
        ).first()
        assert src_row is not None
        src_stk, src_prod, src_bin = src_row
        src_before = src_stk.qty_on_hand

        dst_bin = (await _get_empty_amb_bins(db_session, wh.id, 1))[0]
        assert dst_bin is not None
        dst_stk_before = await db_session.scalar(
            select(InventoryStock).where(
                InventoryStock.bin_id == dst_bin.id,
                InventoryStock.batch_id == src_stk.batch_id,
            )
        )
        dst_before = dst_stk_before.qty_on_hand if dst_stk_before else Decimal("0.000")

        trf_r = await ac.post(
            "/api/v1/stock-transfers",
            headers=ctrl_hdr,
            json={
                "source_warehouse_id": str(wh.id),
                "dest_warehouse_id": str(wh.id),
                "transfer_type": "INTRA_WAREHOUSE",
                "reason": "Phase 4 Scenario 4 Bin-to-Bin Transfer",
                "items": [
                    {
                        "product_id": str(src_prod.id),
                        "batch_id": str(src_stk.batch_id),
                        "from_bin_id": str(src_bin.id),
                        "to_bin_id": str(dst_bin.id),
                        "quantity": "10",
                    }
                ],
            },
        )
        assert trf_r.status_code == 201, trf_r.text
        trf_id = trf_r.json()["data"]["id"]
        ti_id = trf_r.json()["data"]["item_ids"][0]

        assert (await ac.post(f"/api/v1/stock-transfers/{trf_id}/approve", headers=mgr_hdr)).status_code == 200
        assert (await ac.post(f"/api/v1/stock-transfers/{trf_id}/dispatch", headers=pick_hdr)).status_code == 200
        comp_r = await ac.post(
            f"/api/v1/stock-transfers/{trf_id}/complete",
            headers=recv_hdr,
            json={"items": [{"transfer_item_id": ti_id, "received_qty": "10"}]},
        )
        assert comp_r.status_code == 200
        assert comp_r.json()["data"]["status"] == "COMPLETED"

        src_after = await db_session.scalar(
            select(InventoryStock)
            .where(InventoryStock.bin_id == src_bin.id, InventoryStock.batch_id == src_stk.batch_id)
            .execution_options(populate_existing=True)
        )
        dst_after = await db_session.scalar(
            select(InventoryStock)
            .where(InventoryStock.bin_id == dst_bin.id, InventoryStock.batch_id == src_stk.batch_id)
            .execution_options(populate_existing=True)
        )
        assert src_after is not None and dst_after is not None
        assert src_after.qty_on_hand == src_before - Decimal("10.000")
        assert dst_after.qty_on_hand == dst_before + Decimal("10.000")


# ==============================================================================
# SCENARIO 5: Cycle Count -> Variance -> Adjustment Voucher -> Approve -> Stock
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_5_cycle_count_variance_adjustment_approve_updates_stock(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(db_session, monkeypatch) as ac:
        ctrl_hdr = await _login_hdr(ac, "ctrl_tonkho")
        mgr_hdr = await _login_hdr(ac, "mgr_kho")
        admin_hdr = await _login_hdr(ac, "admin_sys")

        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        assert wh is not None

        target_stk = await db_session.scalar(
            select(InventoryStock)
            .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
            .where(
                InventoryStock.warehouse_id == wh.id,
                WarehouseBin.status == "ACTIVE",
                InventoryStock.qty_reserved == 0,
                InventoryStock.qty_quarantined == 0,
                InventoryStock.qty_on_hand >= 60,
            )
            .limit(1)
        )
        assert target_stk is not None
        expected_qty = target_stk.qty_on_hand
        counted_qty = expected_qty - Decimal("20.000")

        sess_r = await ac.post(
            "/api/v1/cycle-counts/sessions",
            headers=ctrl_hdr,
            json={
                "warehouse_id": str(wh.id),
                "bin_ids": [str(target_stk.bin_id)],
                "blind_count": False,
                "freeze_bins": True,
                "max_lines": 5,
            },
        )
        assert sess_r.status_code == 201, sess_r.text
        sess_id = sess_r.json()["data"]["id"]
        lines = sess_r.json()["data"]["lines"]
        assert len(lines) >= 1

        assert (await ac.post(f"/api/v1/cycle-counts/sessions/{sess_id}/start", headers=ctrl_hdr)).status_code == 200

        for ln in lines:
            qty_to_submit = str(counted_qty) if ln["batch_id"] == str(target_stk.batch_id) else ln["system_qty_snapshot"]
            c_resp = await ac.post(
                f"/api/v1/cycle-counts/sessions/{sess_id}/lines/{ln['id']}/count",
                headers=ctrl_hdr,
                json={"counted_qty": qty_to_submit},
            )
            assert c_resp.status_code == 200, c_resp.text
            if c_resp.json()["data"]["line_status"] == "RECOUNT_REQUIRED":
                rc_resp = await ac.post(
                    f"/api/v1/cycle-counts/sessions/{sess_id}/lines/{ln['id']}/recount",
                    headers=mgr_hdr,
                    json={"recount_qty": qty_to_submit},
                )
                assert rc_resp.status_code == 200, rc_resp.text

        appr_r = await ac.post(f"/api/v1/cycle-counts/sessions/{sess_id}/approve", headers=admin_hdr)
        assert appr_r.status_code == 200, appr_r.text
        appr_data = appr_r.json()["data"]
        assert appr_data["status"] == "COMPLETED"
        assert len(appr_data["adjustments_posted"]) >= 1

        posted_item = appr_data["adjustments_posted"][0]
        adj_code = posted_item["adjustment_code"] if isinstance(posted_item, dict) else str(posted_item)
        adj_row = await db_session.scalar(
            select(InventoryAdjustment).where(InventoryAdjustment.adjustment_code == adj_code)
        )
        assert adj_row is not None and adj_row.status == "APPROVED"

        refreshed_stk = await db_session.scalar(
            select(InventoryStock)
            .where(InventoryStock.id == target_stk.id)
            .execution_options(populate_existing=True)
        )
        assert refreshed_stk is not None
        assert refreshed_stk.qty_on_hand == counted_qty


# ==============================================================================
# SCENARIO 6: Recall -> Approve -> Quarantined, Blocked Outbound, Red in 3D
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_6_recall_approve_quarantines_blocks_outbound_and_red_in_3d(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(db_session, monkeypatch) as ac:
        ctrl_hdr = await _login_hdr(ac, "ctrl_tonkho")
        mgr_hdr = await _login_hdr(ac, "mgr_kho")
        recv_hdr = await _login_hdr(ac, "staff_nhap")
        qc_hdr = await _login_hdr(ac, "qc_vien")

        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        sup = await db_session.scalar(select(Supplier).where(Supplier.is_active.is_(True)).limit(1))
        qrt_bin = await db_session.scalar(
            select(WarehouseBin).where(
                WarehouseBin.warehouse_id == wh.id,  # type: ignore[union-attr]
                WarehouseBin.bin_type == "QUARANTINE",
                WarehouseBin.status == "ACTIVE",
            )
        )
        assert wh is not None and sup is not None and qrt_bin is not None
        std_bin = (await _get_empty_amb_bins(db_session, wh.id, 1))[0]

        prod = await _create_isolated_product(ac, db_session, mgr_hdr, prefix="P4S6")

        # Receive -> QC PASS -> Putaway into std_bin
        inb = await ac.post(
            "/api/v1/inbound-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": str(wh.id),
                "supplier_id": str(sup.id),
                "expected_date": date.today().isoformat(),
                "items": [{"product_id": prod["id"], "expected_qty": "35", "unit_price": "110000"}],
            },
        )
        inb_id = inb.json()["data"]["id"]
        item_id = inb.json()["data"]["item_ids"][0]
        await ac.post(f"/api/v1/inbound-orders/{inb_id}/confirm", headers=mgr_hdr)
        lot_code = f"LOT-P4S6-{uuid.uuid4().hex[:6].upper()}"
        await ac.post(
            f"/api/v1/inbound-orders/{inb_id}/receive",
            headers=recv_hdr,
            json={
                "items": [
                    {
                        "inbound_item_id": item_id,
                        "received_qty": "35",
                        "batch_code": lot_code,
                        "manufactured_date": (date.today() - timedelta(days=10)).isoformat(),
                        "expiry_date": (date.today() + timedelta(days=180)).isoformat(),
                        "staging_bin_id": str(qrt_bin.id),
                    }
                ]
            },
        )
        batch_id = (await ac.get(f"/api/v1/inbound-orders/{inb_id}", headers=mgr_hdr)).json()["data"]["items"][0]["batch_id"]
        await ac.post(
            "/api/v1/qc-inspections",
            headers=qc_hdr,
            json={
                "batch_id": batch_id,
                "warehouse_id": str(wh.id),
                "bin_id": str(qrt_bin.id),
                "reference_type": "INBOUND",
                "reference_id": inb_id,
                "inspected_qty": "35",
                "passed_qty": "35",
                "failed_qty": "0",
                "result": "PASS",
            },
        )
        await ac.post(
            f"/api/v1/inbound-orders/{inb_id}/putaway",
            headers=recv_hdr,
            json={
                "allocations": [
                    {
                        "inbound_item_id": item_id,
                        "from_bin_id": str(qrt_bin.id),
                        "to_bin_id": str(std_bin.id),
                        "quantity": "35",
                    }
                ]
            },
        )

        # Initiate & Approve Recall directly (no Workflow engine needed)
        rcl_r = await ac.post(
            "/api/v1/traceability/recalls",
            headers=qc_hdr,
            json={
                "batch_id": batch_id,
                "severity": "CRITICAL",
                "reason": "Cảnh báo thu hồi khẩn cấp từ nhà sản xuất (Phase 4 Scenario 6)",
            },
        )
        assert rcl_r.status_code == 201, rcl_r.text
        rcl_id = rcl_r.json()["data"]["id"]

        appr_r = await ac.post(f"/api/v1/traceability/recalls/{rcl_id}/approve", headers=mgr_hdr)
        assert appr_r.status_code == 200, appr_r.text
        assert appr_r.json()["data"]["batch_status"] == "RECALLED"

        # Verify stock quarantined & blocked from outbound
        stk = await db_session.scalar(
            select(InventoryStock)
            .where(InventoryStock.batch_id == uuid.UUID(batch_id), InventoryStock.bin_id == std_bin.id)
            .execution_options(populate_existing=True)
        )
        assert stk is not None
        assert stk.qty_quarantined == Decimal("35.000")
        assert stk.qty_available == Decimal("0.000")

        oo_r = await ac.post(
            "/api/v1/outbound-orders",
            headers=ctrl_hdr,
            json={
                "warehouse_id": str(wh.id),
                "picking_strategy": "FEFO",
                "items": [{"product_id": prod["id"], "requested_qty": "5", "unit_price": "150000"}],
            },
        )
        oo_id = oo_r.json()["data"]["id"]
        await ac.post(f"/api/v1/outbound-orders/{oo_id}/approve", headers=mgr_hdr)
        alloc_r = await ac.post(f"/api/v1/outbound-orders/{oo_id}/allocate", headers=mgr_hdr)
        assert alloc_r.status_code == 409
        assert alloc_r.json()["error"]["code"] == "INSUFFICIENT_ELIGIBLE_STOCK"

        # Verify 3D Digital Twin Scene marks the bin as RECALLED (rendered #be123c crimson red)
        scene_r = await ac.get(f"/api/v1/digital-twin/warehouses/{wh.id}/scene", headers=mgr_hdr)
        assert scene_r.status_code == 200
        twin_bin = next(b for b in scene_r.json()["data"]["bins"] if b["id"] == str(std_bin.id))
        assert twin_bin["visual_state"] == "RECALLED"


# ==============================================================================
# SCENARIO 7: Realtime WebSocket (/ws/alerts) Fires on Batch Expiry Scan
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_7_ws_alerts_fires_realtime_on_batch_expiry(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @asynccontextmanager
    async def _ws_sess_ctx() -> AsyncIterator[AsyncSession]:
        yield db_session

    monkeypatch.setattr(ws_mod, "_ws_session_override", _ws_sess_ctx)

    async with _phase4_client(db_session, monkeypatch) as ac:
        mgr_hdr = await _login_hdr(ac, "mgr_kho")

        # Obtain short-lived WS ticket for /ws/alerts and authenticate subscriber
        ticket_r = await ac.post("/api/v1/auth/ws-ticket", headers=mgr_hdr, json={"channel": "alerts"})
        assert ticket_r.status_code == 200
        ticket = ticket_r.json()["data"]["ticket"]

        sub_ws = _SubscriberWebSocket(ticket=ticket)
        ws_user = await ws_mod._authenticate_ws_user(
            sub_ws,  # type: ignore[arg-type]
            required_permission="alert:read",
            expected_channel="alerts",
        )
        assert ws_user is not None

        await ws_manager.connect_alerts(
            sub_ws,  # type: ignore[arg-type]
            has_global_scope=ws_user.has_global_warehouse_scope,
            warehouse_ids=ws_user.warehouse_ids,
        )
        try:
            wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
            prod = await db_session.scalar(select(Product).limit(1))
            sup = await db_session.scalar(select(Supplier).limit(1))
            mgr_user = await db_session.scalar(select(User).where(User.username == "mgr_kho"))
            std_bin = await db_session.scalar(
                select(WarehouseBin).where(
                    WarehouseBin.warehouse_id == wh.id,  # type: ignore[union-attr]
                    WarehouseBin.bin_type == "STANDARD",
                    WarehouseBin.status == "ACTIVE",
                )
            )
            assert wh and prod and sup and mgr_user and std_bin

            exp_code = f"LOT-P4EXP-{uuid.uuid4().hex[:6].upper()}"
            exp_batch = Batch(
                batch_code=exp_code,
                product_id=prod.id,
                supplier_id=sup.id,
                qr_token=f"QR-P4EXP-{uuid.uuid4().hex[:10].upper()}",
                manufactured_date=date.today() - timedelta(days=90),
                expiry_date=date.today() - timedelta(days=1),
                received_at=datetime.now(UTC) - timedelta(days=60),
                unit_cost=Decimal("75000.00"),
                initial_qty=Decimal("12.000"),
                qc_status="PASSED",
                status="RELEASED",
                created_by=mgr_user.id,
            )
            db_session.add(exp_batch)
            await db_session.flush()
            db_session.add(
                InventoryStock(
                    warehouse_id=wh.id,
                    bin_id=std_bin.id,
                    product_id=prod.id,
                    batch_id=exp_batch.id,
                    qty_on_hand=Decimal("12.000"),
                    qty_reserved=Decimal("0"),
                    qty_quarantined=Decimal("0"),
                )
            )
            await db_session.flush()

            scan_exp_r = await ac.post("/api/v1/batches/scan-expired", headers=mgr_hdr)
            assert scan_exp_r.status_code == 200
            assert exp_code in scan_exp_r.json()["data"]["batch_codes"]

            # Assert realtime WebSocket frame arrived on /ws/alerts subscriber
            matching_frames = [
                m
                for m in sub_ws.messages
                if m.get("event") == "ALERT_CREATED" and exp_code in str(m.get("payload", {}).get("title", ""))
            ]
            assert len(matching_frames) >= 1, f"Expected ALERT_CREATED frame for {exp_code}, got: {sub_ws.messages}"
        finally:
            ws_manager.disconnect_alerts(sub_ws)  # type: ignore[arg-type]


# ==============================================================================
# SCENARIO 8: Default Lean Mode (flags=false) -> 404 Hidden & 200 Core Preserved
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_8_hidden_apis_return_404_and_all_core_apis_work(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(
        db_session,
        monkeypatch,
        feature_procurement=False,
        feature_sales_orders=False,
        feature_workflows=False,
        feature_intelligence=False,
        feature_twin_playback=False,
        feature_twin_whatif=False,
        feature_opt_advanced=False,
    ) as ac:
        admin_hdr = await _login_hdr(ac, "admin_sys")
        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        prod = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
        assert wh is not None and prod is not None

        # 1. All hidden endpoints MUST return 404
        hidden_gets = [
            "/api/v1/purchase-requisitions",
            "/api/v1/purchase-orders",
            f"/api/v1/replenishment/suggestions?warehouse_id={wh.id}",
            f"/api/v1/inbound-orders/expected-schedule?warehouse_id={wh.id}",
            "/api/v1/suppliers/evaluations",
            "/api/v1/sales-orders",
            "/api/v1/approvals/pending",
            "/api/v1/approval-rules",
            "/api/v1/exceptions",
            "/api/v1/sla/policies",
            "/api/v1/scheduled-reports",
            f"/api/v1/intelligence/abc-xyz?warehouse_id={wh.id}",
            "/api/v1/intelligence/dead-stock",
            "/api/v1/bi/kpis/overview",
            "/api/v1/admin/jobs/runs",
            f"/api/v1/optimization/forecast-replenishment?warehouse_id={wh.id}",
            "/api/v1/optimization/recall-analysis/LOT-202609-001",
            f"/api/v1/digital-twin/warehouses/{wh.id}/playback",
        ]
        for path in hidden_gets:
            resp = await ac.get(path, headers=admin_hdr)
            assert resp.status_code == 404, f"Expected 404 for {path}, got {resp.status_code}"

        assert (
            await ac.post(
                "/api/v1/optimization/recommend-allocation",
                headers=admin_hdr,
                json={"warehouse_id": str(wh.id), "product_id": str(prod.id), "requested_qty": "5", "strategy": "FEFO"},
            )
        ).status_code == 404
        assert (
            await ac.post(
                f"/api/v1/digital-twin/warehouses/{wh.id}/simulate",
                headers=admin_hdr,
                json={"scenario_type": "SLOTTING_PREVIEW", "params": {}},
            )
        ).status_code == 404

        opt_ws = _SubscriberWebSocket()
        await ws_mod.optimization_ws(opt_ws, str(uuid.uuid4()))  # type: ignore[arg-type]
        assert opt_ws.closed_code == 4404

        # 2. All preserved core module APIs MUST return 200
        core_gets = [
            "/api/v1/auth/me",
            "/api/v1/auth/sessions",
            "/api/v1/users",
            "/api/v1/roles",
            "/api/v1/permissions",
            "/api/v1/audit-logs",
            "/api/v1/products",
            "/api/v1/categories",
            "/api/v1/suppliers",
            "/api/v1/warehouses",
            f"/api/v1/bins?warehouse_id={wh.id}",
            "/api/v1/batches",
            "/api/v1/inventory/stocks",
            "/api/v1/cycle-counts/sessions",
            "/api/v1/traceability/recalls",
            "/api/v1/inbound-orders",
            "/api/v1/qc-inspections",
            "/api/v1/outbound-orders",
            "/api/v1/stock-transfers",
            f"/api/v1/digital-twin/warehouses/{wh.id}/scene",
            f"/api/v1/digital-twin/warehouses/{wh.id}/utilization",
            "/api/v1/dashboard/overview",
            "/api/v1/reports/inventory-summary",
            "/api/v1/reports/batch-expiry",
            "/api/v1/reports/inbound-outbound",
            "/api/v1/reports/supplier-performance",
            "/api/v1/reports/qc-summary",
            "/api/v1/reports/recall-audit",
            "/api/v1/optimization/runs",
            "/api/v1/alerts",
            "/api/v1/settings",
        ]
        for path in core_gets:
            resp = await ac.get(path, headers=admin_hdr)
            assert resp.status_code == 200, f"Preserved core API {path} failed: {resp.status_code} {resp.text}"


# ==============================================================================
# SCENARIO 9: All 7 Feature Flags = True Restores Full Pre-Streamlining System
# ==============================================================================


@pytest.mark.asyncio
async def test_scenario_9_toggling_all_seven_flags_true_restores_full_system(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _phase4_client(
        db_session,
        monkeypatch,
        feature_procurement=True,
        feature_sales_orders=True,
        feature_workflows=True,
        feature_intelligence=True,
        feature_twin_playback=True,
        feature_twin_whatif=True,
        feature_opt_advanced=True,
    ) as ac:
        admin_hdr = await _login_hdr(ac, "admin_sys")
        wh = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
        prod = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
        assert wh is not None and prod is not None

        restored_gets = [
            "/api/v1/purchase-requisitions",
            "/api/v1/purchase-orders",
            f"/api/v1/replenishment/suggestions?warehouse_id={wh.id}",
            f"/api/v1/inbound-orders/expected-schedule?warehouse_id={wh.id}",
            "/api/v1/suppliers/evaluations",
            "/api/v1/sales-orders",
            "/api/v1/approvals/pending",
            "/api/v1/approval-rules",
            "/api/v1/exceptions",
            "/api/v1/sla/policies",
            "/api/v1/scheduled-reports",
            f"/api/v1/intelligence/abc-xyz?warehouse_id={wh.id}",
            "/api/v1/intelligence/dead-stock",
            "/api/v1/bi/kpis/overview",
            "/api/v1/admin/jobs/runs",
            f"/api/v1/optimization/forecast-replenishment?warehouse_id={wh.id}",
            "/api/v1/optimization/recall-analysis/LOT-202609-001",
            f"/api/v1/digital-twin/warehouses/{wh.id}/playback?limit=10",
        ]
        for path in restored_gets:
            resp = await ac.get(path, headers=admin_hdr)
            assert resp.status_code == 200, f"Restored API {path} failed when flags=true: {resp.status_code} {resp.text}"

        rec_alloc = await ac.post(
            "/api/v1/optimization/recommend-allocation",
            headers=admin_hdr,
            json={"warehouse_id": str(wh.id), "product_id": str(prod.id), "requested_qty": "5", "strategy": "FEFO"},
        )
        assert rec_alloc.status_code == 200

        sim_r = await ac.post(
            f"/api/v1/digital-twin/warehouses/{wh.id}/simulate",
            headers=admin_hdr,
            json={"scenario_type": "SLOTTING_PREVIEW", "params": {"max_moves": 3}},
        )
        assert sim_r.status_code == 200
        assert sim_r.json()["data"]["read_only"] is True
