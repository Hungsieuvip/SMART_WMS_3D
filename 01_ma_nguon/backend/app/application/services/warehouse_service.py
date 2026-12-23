"""Warehouse 4-level topology & 3D Digital Twin scene service (MOD-05 & MOD-13)."""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, joinedload, selectinload

from app.api.dependencies.auth import CurrentUser, enforce_warehouse_scope
from app.application.services.audit_helper import append_audit_log
from app.domain.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ResourceInUseException,
)
from app.domain.solvers.optimization_solvers import (
    EmptyBinCandidate,
    RackLoadSnapshot,
    RebalanceEmptyBin,
    RebalanceStockItem,
    SlottingItem,
    build_aisle_aware_picking_path,
    optimize_slotting,
    rack_to_obstacle,
    rebalance_rack_loads,
)
from app.infrastructure.db.models import (
    Batch,
    BatchEvent,
    InboundOrder,
    InboundOrderItem,
    InventoryStock,
    OutboundOrder,
    OutboundOrderItem,
    PickTask,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    SystemSetting,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)
from app.infrastructure.security.qr_tokens import generate_bin_qr_token
from app.infrastructure.websocket.connection_manager import ws_manager


def _ser_warehouse(w: Warehouse) -> dict[str, Any]:
    return {
        "id": str(w.id),
        "code": w.code,
        "name": w.name,
        "address": w.address,
        "total_area_m2": str(w.total_area_m2),
        "floor_width_m": str(w.floor_width_m),
        "floor_depth_m": str(w.floor_depth_m),
        "ceiling_height_m": str(w.ceiling_height_m),
        "inbound_dock_x": str(w.inbound_dock_x),
        "inbound_dock_z": str(w.inbound_dock_z),
        "outbound_dock_x": str(w.outbound_dock_x),
        "outbound_dock_z": str(w.outbound_dock_z),
        "is_active": w.is_active,
        "created_at": w.created_at.isoformat(),
    }


async def list_warehouses(
    session: AsyncSession,
    *,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> list[dict[str, Any]]:
    stmt = select(Warehouse)
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(Warehouse.id.in_(scoped_warehouse_ids))
    rows = (await session.execute(stmt.order_by(Warehouse.code.asc()))).scalars().all()
    return [_ser_warehouse(w) for w in rows]


async def create_warehouse(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any], ip: str | None, req_id: str | None
) -> dict[str, Any]:
    if await session.scalar(select(Warehouse).where(Warehouse.code == data["code"])):
        raise ConflictException("Mã kho đã tồn tại.")
    w = Warehouse(**data)
    session.add(w)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="warehouses",
        entity_id=w.id,
        new_values={"code": w.code, "name": w.name},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_warehouse(w)


async def update_warehouse(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    warehouse_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    req_id: str | None,
) -> dict[str, Any]:
    enforce_warehouse_scope(actor, warehouse_id)
    w = await session.get(Warehouse, warehouse_id)
    if not w:
        raise NotFoundException("Không tìm thấy kho.")
    old = {"name": w.name, "is_active": w.is_active}
    for k, v in data.items():
        if v is not None:
            setattr(w, k, v)
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="warehouses",
        entity_id=w.id,
        old_values=old,
        new_values={"name": w.name, "is_active": w.is_active},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_warehouse(w)


async def create_zone(
    session: AsyncSession, *, actor: CurrentUser, warehouse_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    enforce_warehouse_scope(actor, warehouse_id)
    if not await session.get(Warehouse, warehouse_id):
        raise NotFoundException("Không tìm thấy kho.")
    z = WarehouseZone(warehouse_id=warehouse_id, **data)
    session.add(z)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="warehouse_zones",
        entity_id=z.id,
        new_values={"warehouse_id": str(warehouse_id), "code": z.code},
    )
    await session.commit()
    return {
        "id": str(z.id),
        "warehouse_id": str(z.warehouse_id),
        "code": z.code,
        "name": z.name,
        "zone_type": z.zone_type,
    }


async def create_rack(
    session: AsyncSession, *, actor: CurrentUser, zone_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    zone = await session.get(WarehouseZone, zone_id)
    if not zone:
        raise NotFoundException("Không tìm thấy Zone.")
    enforce_warehouse_scope(actor, zone.warehouse_id)
    r = WarehouseRack(zone_id=zone_id, **data)
    session.add(r)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="warehouse_racks",
        entity_id=r.id,
        new_values={"zone_id": str(zone_id), "code": r.code},
    )
    await session.commit()
    return {"id": str(r.id), "zone_id": str(r.zone_id), "code": r.code, "aisle_code": r.aisle_code}


async def create_level(
    session: AsyncSession, *, actor: CurrentUser, rack_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    rack = await session.scalar(
        select(WarehouseRack).where(WarehouseRack.id == rack_id).options(joinedload(WarehouseRack.zone))
    )
    if not rack:
        raise NotFoundException("Không tìm thấy Rack.")
    enforce_warehouse_scope(actor, rack.zone.warehouse_id)
    lvl = WarehouseLevel(rack_id=rack_id, **data)
    session.add(lvl)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="warehouse_levels",
        entity_id=lvl.id,
        new_values={"rack_id": str(rack_id), "level_number": lvl.level_number},
    )
    await session.commit()
    return {"id": str(lvl.id), "rack_id": str(lvl.rack_id), "level_number": lvl.level_number, "code": lvl.code}


async def create_bin(
    session: AsyncSession, *, actor: CurrentUser, level_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    lvl = await session.scalar(
        select(WarehouseLevel)
        .where(WarehouseLevel.id == level_id)
        .options(
            joinedload(WarehouseLevel.rack).joinedload(WarehouseRack.zone).joinedload(WarehouseZone.warehouse)
        )
    )
    if not lvl:
        raise NotFoundException("Không tìm thấy Level.")
    wh = lvl.rack.zone.warehouse
    wh_id = wh.id
    enforce_warehouse_scope(actor, wh_id)
    bin_code = str(data["code"])
    bin_payload = dict(data)
    bin_payload.setdefault("location_qr_token", generate_bin_qr_token(wh.code, bin_code))
    bin_payload.setdefault("barcode", f"BIN-{bin_code}"[:64])
    b = WarehouseBin(level_id=level_id, warehouse_id=wh_id, **bin_payload)
    session.add(b)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="warehouse_bins",
        entity_id=b.id,
        new_values={"code": b.code, "warehouse_id": str(wh_id)},
    )
    await session.commit()
    return {
        "id": str(b.id),
        "level_id": str(b.level_id),
        "warehouse_id": str(b.warehouse_id),
        "code": b.code,
        "location_qr_token": b.location_qr_token,
        "barcode": b.barcode,
        "bin_type": b.bin_type,
        "status": b.status,
    }


async def update_bin(
    session: AsyncSession, *, actor: CurrentUser, bin_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    b = await session.get(WarehouseBin, bin_id)
    if not b:
        raise NotFoundException("Không tìm thấy Bin.")
    enforce_warehouse_scope(actor, b.warehouse_id)

    # BR-24: Cannot put bin into MAINTENANCE if it still holds stock or open pick tasks
    if data.get("status") == "MAINTENANCE":
        qty = await session.scalar(
            select(func.coalesce(func.sum(InventoryStock.qty_on_hand), 0)).where(InventoryStock.bin_id == bin_id)
        )
        open_picks = await session.scalar(
            select(func.count())
            .select_from(PickTask)
            .where(PickTask.bin_id == bin_id, PickTask.status.in_(("PENDING", "IN_PROGRESS")))
        )
        if Decimal(qty or 0) > 0 or (open_picks or 0) > 0:
            raise ResourceInUseException(
                "Không thể chuyển Bin sang MAINTENANCE khi còn tồn kho > 0 hoặc có pick task đang mở (BR-24)."
            )

    old = {"status": b.status, "allow_mixed_batches": b.allow_mixed_batches}
    for k, v in data.items():
        if v is not None:
            setattr(b, k, v)
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="warehouse_bins",
        entity_id=b.id,
        old_values=old,
        new_values={"status": b.status, "allow_mixed_batches": b.allow_mixed_batches},
    )
    await session.commit()
    return {
        "id": str(b.id),
        "code": b.code,
        "status": b.status,
        "bin_type": b.bin_type,
        "allow_mixed_batches": b.allow_mixed_batches,
    }


async def list_bins(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    status: str | None = None,
    bin_type: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(WarehouseBin)
    if scoped_warehouse_ids is not None:
        stmt = stmt.where(WarehouseBin.warehouse_id.in_(scoped_warehouse_ids))
    elif warehouse_id:
        stmt = stmt.where(WarehouseBin.warehouse_id == warehouse_id)
    if status:
        stmt = stmt.where(WarehouseBin.status == status)
    if bin_type:
        stmt = stmt.where(WarehouseBin.bin_type == bin_type)
    rows = (await session.execute(stmt.order_by(WarehouseBin.code.asc()))).scalars().all()
    return [
        {
            "id": str(b.id),
            "warehouse_id": str(b.warehouse_id),
            "level_id": str(b.level_id),
            "code": b.code,
            "location_qr_token": b.location_qr_token,
            "barcode": b.barcode,
            "bin_type": b.bin_type,
            "status": b.status,
            "pos_x": float(b.pos_x),
            "pos_y": float(b.pos_y),
            "pos_z": float(b.pos_z),
            "max_weight_kg": str(b.max_weight_kg),
            "max_volume_m3": str(b.max_volume_m3),
            "allow_mixed_batches": b.allow_mixed_batches,
        }
        for b in rows
    ]


async def get_digital_twin_scene(session: AsyncSession, warehouse_id: uuid.UUID) -> dict[str, Any]:
    """Build complete database-driven 3D Digital Twin scene snapshot (MOD-13, BR-16)."""
    wh = await session.scalar(
        select(Warehouse)
        .where(Warehouse.id == warehouse_id)
        .options(
            selectinload(Warehouse.zones)
            .selectinload(WarehouseZone.racks)
            .selectinload(WarehouseRack.levels)
            .selectinload(WarehouseLevel.bins)
        )
    )
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")

    # Single query for all active stock in this warehouse (Zero-N+1)
    stocks_rows = (
        await session.execute(
            select(InventoryStock, Batch, Product)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .join(Product, Product.id == InventoryStock.product_id)
            .where(InventoryStock.warehouse_id == warehouse_id, InventoryStock.qty_on_hand > 0)
        )
    ).all()

    bin_stocks: dict[uuid.UUID, list[tuple[InventoryStock, Batch, Product]]] = {}
    for stk, bat, prod in stocks_rows:
        bin_stocks.setdefault(stk.bin_id, []).append((stk, bat, prod))

    # M3/Phase 2 fix: 30-day pick velocity per bin (PickTask valid completed statuses are COMPLETED / SHORT_PICKED)
    since_30d = datetime.now(UTC) - timedelta(days=30)
    pick_vel_rows = (
        await session.execute(
            select(PickTask.bin_id, func.count(PickTask.id))
            .join(WarehouseBin, WarehouseBin.id == PickTask.bin_id)
            .where(
                WarehouseBin.warehouse_id == warehouse_id,
                PickTask.status.in_(("COMPLETED", "SHORT_PICKED")),
                PickTask.qty_picked > 0,
                PickTask.completed_at.is_not(None),
                PickTask.completed_at >= since_30d,
            )
            .group_by(PickTask.bin_id)
        )
    ).all()
    pick_vel_map: dict[uuid.UUID, int] = {bid: int(cnt) for bid, cnt in pick_vel_rows}

    full_thresh_setting = await session.get(SystemSetting, "bin_full_threshold_pct")
    full_threshold_pct = 90
    if (
        full_thresh_setting is not None
        and isinstance(full_thresh_setting.value, int)
        and not isinstance(full_thresh_setting.value, bool)
    ):
        full_threshold_pct = max(50, min(100, full_thresh_setting.value))

    today = date.today()
    zones_out: list[dict[str, Any]] = []
    bins_out: list[dict[str, Any]] = []
    total_qty_sig = Decimal("0")

    for z in sorted(wh.zones, key=lambda x: x.code):
        racks_out: list[dict[str, Any]] = []
        for r in sorted(z.racks, key=lambda x: x.code):
            rack_weight_kg = Decimal("0")
            for lvl in r.levels:
                for b in lvl.bins:
                    for s, _bat, p in bin_stocks.get(b.id, []):
                        rack_weight_kg += s.qty_on_hand * p.unit_weight_kg
            rack_load_pct = round(float(rack_weight_kg / r.max_load_kg) * 100.0, 2) if r.max_load_kg > 0 else 0.0

            racks_out.append(
                {
                    "id": str(r.id),
                    "code": r.code,
                    "aisle_code": r.aisle_code,
                    "pos_x": float(r.pos_x),
                    "pos_y": float(r.pos_y),
                    "pos_z": float(r.pos_z),
                    "rotation_y_deg": float(r.rotation_y_deg),
                    "width_m": float(r.width_m),
                    "depth_m": float(r.depth_m),
                    "height_m": float(r.height_m),
                    "max_load_kg": float(r.max_load_kg),
                    "current_load_kg": round(float(rack_weight_kg), 2),
                    "load_pct": rack_load_pct,
                }
            )
            for lvl in sorted(r.levels, key=lambda x: x.level_number):
                for b in sorted(lvl.bins, key=lambda x: x.code):
                    items = bin_stocks.get(b.id, [])
                    total_qty = sum((s.qty_on_hand for s, _, _ in items), Decimal("0"))
                    total_qty_sig += total_qty
                    total_weight = sum((s.qty_on_hand * p.unit_weight_kg for s, _, p in items), Decimal("0"))
                    total_vol = sum((s.qty_on_hand * p.unit_volume_m3 for s, _, p in items), Decimal("0"))
                    weight_pct = round(float((total_weight / b.max_weight_kg) * 100), 2) if b.max_weight_kg > 0 else 0.0
                    vol_pct = round(float((total_vol / b.max_volume_m3) * 100), 2) if b.max_volume_m3 > 0 else 0.0
                    occ_pct = round(min(max(weight_pct, vol_pct), 100.0), 2)

                    has_recalled = any(bat.status == "RECALLED" for _, bat, _ in items)
                    has_expired = any(
                        bat.status == "EXPIRED" or (bat.expiry_date and bat.expiry_date <= today) for _, bat, _ in items
                    )
                    has_quarantined = any(s.qty_quarantined > 0 for s, _, _ in items)
                    has_expiring_soon = any(
                        bat.expiry_date and 0 < (bat.expiry_date - today).days <= 30 for _, bat, _ in items
                    )
                    mixed_flags = sorted({bat.status for _, bat, _ in items})
                    max_age_days = max(
                        (max(0, (today - bat.received_at.date()).days) for _, bat, _ in items),
                        default=0,
                    )

                    visual_state = "EMPTY"
                    if b.status in ("BLOCKED", "MAINTENANCE"):
                        visual_state = b.status
                    elif has_recalled:
                        visual_state = "RECALLED"
                    elif has_expired:
                        visual_state = "EXPIRED"
                    elif has_quarantined:
                        visual_state = "QUARANTINED"
                    elif has_expiring_soon:
                        visual_state = "EXPIRING_SOON"
                    elif total_qty > 0:
                        visual_state = "FULL" if occ_pct >= full_threshold_pct else "OCCUPIED"

                    bins_out.append(
                        {
                            "id": str(b.id),
                            "code": b.code,
                            "zone_code": z.code,
                            "zone_type": z.zone_type,
                            "rack_code": r.code,
                            "rack_rotation_y_deg": float(r.rotation_y_deg),
                            "level_number": lvl.level_number,
                            "bin_type": b.bin_type,
                            "status": b.status,
                            "visual_state": visual_state,
                            "pos_x": float(b.pos_x),
                            "pos_y": float(b.pos_y),
                            "pos_z": float(b.pos_z),
                            "width_m": float(b.width_m),
                            "height_m": float(b.height_m),
                            "depth_m": float(b.depth_m),
                            "occupancy_pct": occ_pct,
                            "volumetric_pct": min(vol_pct, 100.0),
                            "weight_pct": min(weight_pct, 100.0),
                            "pick_count_30d": pick_vel_map.get(b.id, 0),
                            "max_age_days": max_age_days,
                            "batch_count": len(items),
                            "mixed_status_flags": mixed_flags,
                            "rack_load_pct": rack_load_pct,
                            "total_qty": str(total_qty),
                            "batches": [
                                {
                                    "batch_id": str(bat.id),
                                    "batch_code": bat.batch_code,
                                    "sku": p.sku,
                                    "product_name": p.name,
                                    "status": bat.status,
                                    "expiry_date": bat.expiry_date.isoformat() if bat.expiry_date else None,
                                    "qty_on_hand": str(s.qty_on_hand),
                                    "qty_reserved": str(s.qty_reserved),
                                    "qty_quarantined": str(s.qty_quarantined),
                                    "qty_available": str(s.qty_available),
                                }
                                for s, bat, p in items
                            ],
                        }
                    )

        zones_out.append(
            {
                "id": str(z.id),
                "code": z.code,
                "name": z.name,
                "zone_type": z.zone_type,
                "pos_x": float(z.pos_x),
                "pos_z": float(z.pos_z),
                "width_m": float(z.width_m),
                "depth_m": float(z.depth_m),
                "color_hex": z.color_hex,
                "racks": racks_out,
            }
        )

    seq = max(int(wh.scene_sequence), ws_manager.current_sequence(wh.id))
    etag_src = json.dumps(
        {
            "wh": str(wh.id),
            "seq": seq,
            "bins": len(bins_out),
            "qty": str(total_qty_sig),
            "rack_coords": [
                (rk["id"], rk["pos_x"], rk["pos_z"], rk["rotation_y_deg"], rk["load_pct"])
                for z_item in zones_out
                for rk in z_item["racks"]
            ],
        },
        sort_keys=True,
    )
    etag = f'W/"{hashlib.sha256(etag_src.encode("utf-8")).hexdigest()[:16]}"'

    return {
        "warehouse": _ser_warehouse(wh),
        "sequence": seq,
        "etag": etag,
        "zones": zones_out,
        "bins": bins_out,
    }


async def update_warehouse_layout(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    warehouse_id: uuid.UUID,
    racks_payload: list[dict[str, Any]],
) -> dict[str, Any]:
    """Update 3D rack coordinates (MOD-13 layout edit), enforce warehouse ownership, & shift child bins."""
    enforce_warehouse_scope(actor, warehouse_id)
    if not await session.get(Warehouse, warehouse_id):
        raise NotFoundException("Không tìm thấy kho.")
    updated_ids: list[str] = []
    for item in racks_payload:
        rack = await session.scalar(
            select(WarehouseRack)
            .where(WarehouseRack.id == item["rack_id"])
            .options(
                joinedload(WarehouseRack.zone),
                selectinload(WarehouseRack.levels).selectinload(WarehouseLevel.bins),
            )
            .with_for_update(of=WarehouseRack)
            .execution_options(populate_existing=True)
        )
        if not rack:
            raise NotFoundException(f"Không tìm thấy Rack {item['rack_id']}.")
        if rack.zone is None or rack.zone.warehouse_id != warehouse_id:
            raise ForbiddenException(
                f"Rack {rack.code} không thuộc nhà kho được chỉ định.",
                code="CROSS_WAREHOUSE_ACCESS_DENIED",
            )
        dx = Decimal(str(item["pos_x"])) - rack.pos_x
        dy = Decimal(str(item["pos_y"])) - rack.pos_y
        dz = Decimal(str(item["pos_z"])) - rack.pos_z
        old_cx = float(rack.pos_x) + float(rack.width_m) / 2.0 - 0.5
        old_cz = float(rack.pos_z)
        d_rot_deg = float(item["rotation_y_deg"]) - float(rack.rotation_y_deg)

        rack.pos_x = Decimal(str(item["pos_x"]))
        rack.pos_y = Decimal(str(item["pos_y"]))
        rack.pos_z = Decimal(str(item["pos_z"]))
        rack.rotation_y_deg = Decimal(str(item["rotation_y_deg"]))
        new_cx = float(rack.pos_x) + float(rack.width_m) / 2.0 - 0.5
        new_cz = float(rack.pos_z)

        # Keep child bin 3D coordinates synchronized with rack translation & rotation
        if dx != 0 or dy != 0 or dz != 0 or abs(d_rot_deg) > 1e-6:
            rad = math.radians(-d_rot_deg)
            cos_r, sin_r = math.cos(rad), math.sin(rad)
            for lvl in rack.levels:
                for bn in lvl.bins:
                    rel_x = float(bn.pos_x) - old_cx
                    rel_z = float(bn.pos_z) - old_cz
                    rot_x = rel_x * cos_r - rel_z * sin_r
                    rot_z = rel_x * sin_r + rel_z * cos_r
                    bn.pos_x = Decimal(str(round(new_cx + rot_x, 3)))
                    bn.pos_y += dy
                    bn.pos_z = Decimal(str(round(new_cz + rot_z, 3)))
        updated_ids.append(str(rack.id))

    append_audit_log(
        session,
        actor=actor,
        action="LAYOUT_EDIT",
        entity_type="warehouses",
        entity_id=warehouse_id,
        new_values={"updated_rack_ids": updated_ids},
    )
    await session.commit()
    seq = await ws_manager.broadcast_warehouse(warehouse_id, "LAYOUT_UPDATED", {"updated_rack_ids": updated_ids})
    return {"warehouse_id": str(warehouse_id), "updated_racks": len(updated_ids), "sequence": seq}


async def get_warehouse_topology(session: AsyncSession, warehouse_id: uuid.UUID) -> dict[str, Any]:
    """Return full 4-level hierarchical tree (Warehouse -> Zone -> Rack -> Level -> Bin)."""
    wh = await session.scalar(
        select(Warehouse)
        .where(Warehouse.id == warehouse_id)
        .options(
            selectinload(Warehouse.zones)
            .selectinload(WarehouseZone.racks)
            .selectinload(WarehouseRack.levels)
            .selectinload(WarehouseLevel.bins)
        )
    )
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")
    return {
        **_ser_warehouse(wh),
        "zones": [
            {
                "id": str(z.id),
                "code": z.code,
                "name": z.name,
                "zone_type": z.zone_type,
                "color_hex": z.color_hex,
                "is_active": z.is_active,
                "racks": [
                    {
                        "id": str(r.id),
                        "code": r.code,
                        "aisle_code": r.aisle_code,
                        "pos_x": float(r.pos_x),
                        "pos_z": float(r.pos_z),
                        "max_load_kg": str(r.max_load_kg),
                        "levels": [
                            {
                                "id": str(lv.id),
                                "level_number": lv.level_number,
                                "code": lv.code,
                                "max_load_kg": str(lv.max_load_kg),
                                "is_ergonomic_zone": lv.is_ergonomic_zone,
                                "bins": [
                                    {
                                        "id": str(b.id),
                                        "code": b.code,
                                        "barcode": b.barcode,
                                        "location_qr_token": b.location_qr_token,
                                        "bin_type": b.bin_type,
                                        "status": b.status,
                                        "max_weight_kg": str(b.max_weight_kg),
                                        "max_volume_m3": str(b.max_volume_m3),
                                        "allow_mixed_batches": b.allow_mixed_batches,
                                    }
                                    for b in sorted(lv.bins, key=lambda x: x.code)
                                ],
                            }
                            for lv in sorted(r.levels, key=lambda x: x.level_number)
                        ],
                    }
                    for r in sorted(z.racks, key=lambda x: x.code)
                ],
            }
            for z in sorted(wh.zones, key=lambda x: x.code)
        ],
    }


async def update_zone(
    session: AsyncSession, *, actor: CurrentUser, zone_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    z = await session.get(WarehouseZone, zone_id)
    if not z:
        raise NotFoundException("Không tìm thấy Zone.")
    enforce_warehouse_scope(actor, z.warehouse_id)
    for k in ("name", "color_hex", "temp_min_c", "temp_max_c", "is_active"):
        if k in data and data[k] is not None:
            setattr(z, k, data[k])
    append_audit_log(
        session, actor=actor, action="UPDATE", entity_type="warehouse_zones", entity_id=z.id, new_values=data
    )
    await session.commit()
    return {"id": str(z.id), "code": z.code, "name": z.name, "zone_type": z.zone_type, "is_active": z.is_active}


async def update_rack(
    session: AsyncSession, *, actor: CurrentUser, rack_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    r = await session.scalar(
        select(WarehouseRack).where(WarehouseRack.id == rack_id).options(joinedload(WarehouseRack.zone))
    )
    if not r:
        raise NotFoundException("Không tìm thấy Rack.")
    enforce_warehouse_scope(actor, r.zone.warehouse_id)
    for k in ("aisle_code", "max_load_kg", "rotation_y_deg"):
        if k in data and data[k] is not None:
            setattr(r, k, data[k])
    append_audit_log(
        session, actor=actor, action="UPDATE", entity_type="warehouse_racks", entity_id=r.id, new_values=data
    )
    await session.commit()
    return {"id": str(r.id), "code": r.code, "aisle_code": r.aisle_code, "max_load_kg": str(r.max_load_kg)}


async def update_level(
    session: AsyncSession, *, actor: CurrentUser, level_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    lv = await session.scalar(
        select(WarehouseLevel)
        .where(WarehouseLevel.id == level_id)
        .options(joinedload(WarehouseLevel.rack).joinedload(WarehouseRack.zone))
    )
    if not lv:
        raise NotFoundException("Không tìm thấy Level.")
    enforce_warehouse_scope(actor, lv.rack.zone.warehouse_id)
    for k in ("max_load_kg", "is_ergonomic_zone"):
        if k in data and data[k] is not None:
            setattr(lv, k, data[k])
    append_audit_log(
        session, actor=actor, action="UPDATE", entity_type="warehouse_levels", entity_id=lv.id, new_values=data
    )
    await session.commit()
    return {
        "id": str(lv.id),
        "code": lv.code,
        "level_number": lv.level_number,
        "max_load_kg": str(lv.max_load_kg),
        "is_ergonomic_zone": lv.is_ergonomic_zone,
    }


# ==============================================================================
# M3 TRACK D: UTILIZATION, AISLE-AWARE PICKING PATH, REAL PLAYBACK & WHAT-IF
# ==============================================================================


async def get_digital_twin_utilization(session: AsyncSession, warehouse_id: uuid.UUID) -> dict[str, Any]:
    """Compute deep spatial utilization analytics: volumetric vs weight, honeycombing & ergonomic A-class %."""
    wh = await session.scalar(
        select(Warehouse)
        .where(Warehouse.id == warehouse_id)
        .options(
            selectinload(Warehouse.zones)
            .selectinload(WarehouseZone.racks)
            .selectinload(WarehouseRack.levels)
            .selectinload(WarehouseLevel.bins)
        )
    )
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")

    stock_rows = (
        await session.execute(
            select(InventoryStock, Product)
            .join(Product, Product.id == InventoryStock.product_id)
            .where(InventoryStock.warehouse_id == warehouse_id, InventoryStock.qty_on_hand > 0)
        )
    ).all()
    by_bin: dict[uuid.UUID, list[tuple[InventoryStock, Product]]] = {}
    for s, p in stock_rows:
        by_bin.setdefault(s.bin_id, []).append((s, p))

    total_bins = 0
    occupied_bins = 0
    honeycombed_bins = 0
    total_max_vol = Decimal("0")
    total_used_vol = Decimal("0")
    total_max_wt = Decimal("0")
    total_used_wt = Decimal("0")
    a_class_qty_total = Decimal("0")
    a_class_qty_ergo = Decimal("0")

    zones_summary: list[dict[str, Any]] = []
    underutilized_racks: list[dict[str, Any]] = []
    overutilized_racks: list[dict[str, Any]] = []

    for z in sorted(wh.zones, key=lambda x: x.code):
        z_bins = 0
        z_occ = 0
        z_used_vol = Decimal("0")
        z_max_vol = Decimal("0")
        for r in sorted(z.racks, key=lambda x: x.code):
            r_wt = Decimal("0")
            r_bins = 0
            r_occ = 0
            for lv in r.levels:
                for b in lv.bins:
                    total_bins += 1
                    z_bins += 1
                    r_bins += 1
                    total_max_vol += b.max_volume_m3
                    z_max_vol += b.max_volume_m3
                    total_max_wt += b.max_weight_kg

                    items = by_bin.get(b.id, [])
                    if items:
                        occupied_bins += 1
                        z_occ += 1
                        r_occ += 1
                        b_wt = sum((s.qty_on_hand * p.unit_weight_kg for s, p in items), Decimal("0"))
                        b_vol = sum((s.qty_on_hand * p.unit_volume_m3 for s, p in items), Decimal("0"))
                        r_wt += b_wt
                        total_used_wt += b_wt
                        total_used_vol += b_vol
                        z_used_vol += b_vol
                        w_pct = float(b_wt / b.max_weight_kg) * 100.0 if b.max_weight_kg > 0 else 0.0
                        v_pct = float(b_vol / b.max_volume_m3) * 100.0 if b.max_volume_m3 > 0 else 0.0
                        eff_occ = max(w_pct, v_pct)
                        if 0.0 < eff_occ < 50.0:
                            honeycombed_bins += 1
                        for s, p in items:
                            if p.abc_class == "A":
                                a_class_qty_total += s.qty_on_hand
                                if lv.is_ergonomic_zone:
                                    a_class_qty_ergo += s.qty_on_hand

            rack_load_pct = round(float(r_wt / r.max_load_kg) * 100.0, 2) if r.max_load_kg > 0 else 0.0
            rack_slot_pct = round((r_occ / r_bins) * 100.0, 2) if r_bins > 0 else 0.0
            r_info = {
                "rack_id": str(r.id),
                "rack_code": r.code,
                "zone_code": z.code,
                "current_load_kg": round(float(r_wt), 2),
                "max_load_kg": float(r.max_load_kg),
                "load_pct": rack_load_pct,
                "slot_occupancy_pct": rack_slot_pct,
            }
            if rack_load_pct >= 85.0:
                overutilized_racks.append(r_info)
            elif rack_load_pct < 25.0 and rack_slot_pct < 30.0:
                underutilized_racks.append(r_info)

        zones_summary.append(
            {
                "zone_code": z.code,
                "zone_type": z.zone_type,
                "total_bins": z_bins,
                "occupied_bins": z_occ,
                "slot_occupancy_pct": round((z_occ / z_bins) * 100.0, 2) if z_bins > 0 else 0.0,
                "volumetric_utilization_pct": (
                    round(min(100.0, float(z_used_vol / z_max_vol) * 100.0), 2) if z_max_vol > 0 else 0.0
                ),
            }
        )

    slot_occ_pct = round((occupied_bins / total_bins) * 100.0, 2) if total_bins > 0 else 0.0
    vol_util_pct = round(min(100.0, float(total_used_vol / total_max_vol) * 100.0), 2) if total_max_vol > 0 else 0.0
    wt_util_pct = round(min(100.0, float(total_used_wt / total_max_wt) * 100.0), 2) if total_max_wt > 0 else 0.0
    honeycombing_index_pct = round((honeycombed_bins / occupied_bins) * 100.0, 2) if occupied_bins > 0 else 0.0
    ergonomic_a_pct = (
        round(float(a_class_qty_ergo / a_class_qty_total) * 100.0, 2) if a_class_qty_total > 0 else 100.0
    )

    return {
        "warehouse_id": str(wh.id),
        "warehouse_code": wh.code,
        "summary": {
            "total_bins": total_bins,
            "occupied_bins": occupied_bins,
            "slot_occupancy_pct": slot_occ_pct,
            "volumetric_utilization_pct": vol_util_pct,
            "weight_utilization_pct": wt_util_pct,
            "honeycombing_index_pct": honeycombing_index_pct,
            "ergonomic_a_class_pct": ergonomic_a_pct,
        },
        "zones": zones_summary,
        "overutilized_racks": sorted(overutilized_racks, key=lambda x: -x["load_pct"]),
        "underutilized_racks": sorted(underutilized_racks, key=lambda x: x["load_pct"]),
    }


async def get_digital_twin_picking_path(
    session: AsyncSession, *, warehouse_id: uuid.UUID, outbound_order_id: uuid.UUID
) -> dict[str, Any]:
    """Compute real obstacle-free aisle-routed 3D picking path for an OutboundOrder's PickTasks."""
    wh = await session.get(Warehouse, warehouse_id)
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")
    oo = await session.get(OutboundOrder, outbound_order_id)
    if not oo or oo.warehouse_id != warehouse_id:
        raise NotFoundException("Không tìm thấy phiếu xuất kho thuộc nhà kho này.")

    rack_rows = (
        await session.execute(
            select(WarehouseRack)
            .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
            .where(WarehouseZone.warehouse_id == warehouse_id)
        )
    ).scalars().all()
    obstacles = [
        rack_to_obstacle(
            code=r.code,
            aisle_code=r.aisle_code,
            pos_x=float(r.pos_x),
            pos_z=float(r.pos_z),
            width_m=float(r.width_m),
            depth_m=float(r.depth_m),
            rotation_y_deg=float(r.rotation_y_deg),
        )
        for r in rack_rows
    ]

    task_rows = (
        await session.execute(
            select(PickTask, WarehouseBin, Batch, Product, WarehouseRack)
            .join(WarehouseBin, WarehouseBin.id == PickTask.bin_id)
            .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
            .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
            .join(Batch, Batch.id == PickTask.batch_id)
            .join(Product, Product.id == Batch.product_id)
            .where(PickTask.outbound_order_id == outbound_order_id)
            .order_by(PickTask.sequence_order.asc(), WarehouseBin.code.asc())
        )
    ).all()

    stops: list[dict[str, Any]] = [
        {
            "pick_task_id": str(pt.id),
            "bin_id": str(bn.id),
            "bin_code": bn.code,
            "rack_code": rk.code,
            "aisle_code": rk.aisle_code,
            "batch_id": str(bat.id),
            "batch_code": bat.batch_code,
            "sku": prod.sku,
            "product_name": prod.name,
            "qty_to_pick": str(pt.qty_to_pick),
            "qty_picked": str(pt.qty_picked),
            "status": pt.status,
            "pos_x": float(bn.pos_x),
            "pos_y": float(bn.pos_y),
            "pos_z": float(bn.pos_z),
        }
        for pt, bn, bat, prod, rk in task_rows
    ]

    path_res = build_aisle_aware_picking_path(
        dock_x=float(wh.outbound_dock_x),
        dock_z=float(wh.outbound_dock_z),
        floor_width_m=float(wh.floor_width_m),
        floor_depth_m=float(wh.floor_depth_m),
        racks=obstacles,
        stops=stops,
    )
    return {
        "warehouse_id": str(wh.id),
        "outbound_order_id": str(oo.id),
        "outbound_order_code": oo.order_code,
        "outbound_status": oo.status,
        "dock_pos": [float(wh.outbound_dock_x), 0.35, float(wh.outbound_dock_z)],
        **path_res,
    }


async def get_digital_twin_playback(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    event_types: list[str] | None = None,
    cursor_seq: int | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Return real chronological DB movement events for a warehouse with true source/dest 3D coordinates."""
    wh = await session.get(Warehouse, warehouse_id)
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")

    from_bin_alias = aliased(WarehouseBin)
    to_bin_alias = aliased(WarehouseBin)

    stmt = (
        select(BatchEvent, Batch, Product, from_bin_alias, to_bin_alias)
        .join(Batch, Batch.id == BatchEvent.batch_id)
        .join(Product, Product.id == Batch.product_id)
        .outerjoin(from_bin_alias, from_bin_alias.id == BatchEvent.from_bin_id)
        .outerjoin(to_bin_alias, to_bin_alias.id == BatchEvent.to_bin_id)
        .where(or_(from_bin_alias.warehouse_id == warehouse_id, to_bin_alias.warehouse_id == warehouse_id))
    )
    if from_ts:
        stmt = stmt.where(BatchEvent.occurred_at >= from_ts)
    if to_ts:
        stmt = stmt.where(BatchEvent.occurred_at <= to_ts)
    if event_types:
        stmt = stmt.where(BatchEvent.event_type.in_(event_types))
    if cursor_seq is not None:
        stmt = stmt.where(BatchEvent.sequence_no > cursor_seq)

    rows = (
        await session.execute(stmt.order_by(BatchEvent.sequence_no.asc()).limit(min(500, max(1, limit)) + 1))
    ).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    in_dock = [float(wh.inbound_dock_x), 0.6, float(wh.inbound_dock_z)]
    out_dock = [float(wh.outbound_dock_x), 0.6, float(wh.outbound_dock_z)]

    events_out: list[dict[str, Any]] = []
    for ev, bat, prod, fb, tb in rows:
        if fb and fb.warehouse_id == warehouse_id:
            from_pos = [float(fb.pos_x), float(fb.pos_y) + 0.4, float(fb.pos_z)]
            from_code = fb.code
        elif ev.event_type in ("RECEIVED", "PUTAWAY"):
            from_pos = in_dock
            from_code = "INBOUND_DOCK"
        else:
            from_pos = in_dock
            from_code = fb.code if fb else "EXTERNAL"

        if tb and tb.warehouse_id == warehouse_id:
            to_pos = [float(tb.pos_x), float(tb.pos_y) + 0.4, float(tb.pos_z)]
            to_code = tb.code
        elif ev.event_type in ("DISPATCHED", "PICKED", "RETURNED"):
            to_pos = out_dock
            to_code = "OUTBOUND_DOCK"
        else:
            to_pos = from_pos
            to_code = tb.code if tb else from_code

        events_out.append(
            {
                "id": str(ev.id),
                "sequence_no": ev.sequence_no,
                "event_type": ev.event_type,
                "batch_id": str(bat.id),
                "batch_code": bat.batch_code,
                "sku": prod.sku,
                "product_name": prod.name,
                "quantity_delta": str(ev.quantity_delta),
                "reference_type": ev.reference_type,
                "from_bin_id": str(ev.from_bin_id) if ev.from_bin_id else None,
                "from_bin_code": from_code,
                "from_pos": from_pos,
                "to_bin_id": str(ev.to_bin_id) if ev.to_bin_id else None,
                "to_bin_code": to_code,
                "to_pos": to_pos,
                "occurred_at": ev.occurred_at.isoformat(),
            }
        )

    next_cursor = events_out[-1]["sequence_no"] if (has_more and events_out) else None
    return {
        "warehouse_id": str(wh.id),
        "warehouse_code": wh.code,
        "count": len(events_out),
        "has_more": has_more,
        "next_cursor": next_cursor,
        "events": events_out,
    }


async def simulate_digital_twin_what_if(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID,
    scenario_type: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic READ-ONLY What-If 3D simulation (SLOTTING_PREVIEW / REBALANCE_PREVIEW / INBOUND_WAVE_FIT)."""
    wh = await session.get(Warehouse, warehouse_id)
    if not wh:
        raise NotFoundException("Không tìm thấy nhà kho.")
    max_moves = max(1, min(30, int(params.get("max_moves", 10))))

    if scenario_type == "SLOTTING_PREVIEW":
        freq_map = dict(
            (
                await session.execute(
                    select(OutboundOrderItem.product_id, func.count(OutboundOrderItem.id))
                    .group_by(OutboundOrderItem.product_id)
                )
            ).all()
        )
        rows = (
            await session.execute(
                select(InventoryStock, Product, WarehouseBin, WarehouseLevel)
                .join(Product, Product.id == InventoryStock.product_id)
                .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .where(
                    InventoryStock.warehouse_id == warehouse_id,
                    (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) > 0,
                )
            )
        ).all()
        bin_pos_map = {str(bn.id): [float(bn.pos_x), float(bn.pos_y) + 0.4, float(bn.pos_z)] for _, _, bn, _ in rows}

        empty_rows = (
            await session.execute(
                select(WarehouseBin, WarehouseLevel, WarehouseZone)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
                .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
                .where(
                    WarehouseBin.warehouse_id == warehouse_id,
                    WarehouseBin.status == "ACTIVE",
                    ~WarehouseBin.id.in_(select(InventoryStock.bin_id).where(InventoryStock.qty_on_hand > 0)),
                )
                .order_by(WarehouseBin.code.asc())
            )
        ).all()
        for eb, _, _ in empty_rows:
            bin_pos_map[str(eb.id)] = [float(eb.pos_x), float(eb.pos_y) + 0.4, float(eb.pos_z)]

        res = optimize_slotting(
            dock_x=float(wh.outbound_dock_x),
            dock_z=float(wh.outbound_dock_z),
            items=[
                SlottingItem(
                    product_id=str(p.id),
                    sku=p.sku,
                    abc_class=p.abc_class,
                    storage_type=p.storage_type,
                    unit_weight_kg=p.unit_weight_kg,
                    unit_volume_m3=p.unit_volume_m3,
                    outbound_frequency=int(freq_map.get(p.id, 0)),
                    batch_id=str(s.batch_id),
                    from_bin_id=str(bn.id),
                    from_bin_code=bn.code,
                    from_pos_x=float(bn.pos_x),
                    from_pos_z=float(bn.pos_z),
                    from_is_ergonomic=lvl.is_ergonomic_zone,
                    qty_available=s.qty_available,
                )
                for s, p, bn, lvl in rows
            ],
            empty_bins=[
                EmptyBinCandidate(
                    bin_id=str(eb.id),
                    bin_code=eb.code,
                    zone_type=ez.zone_type,
                    pos_x=float(eb.pos_x),
                    pos_z=float(eb.pos_z),
                    is_ergonomic=el.is_ergonomic_zone,
                    max_weight_kg=eb.max_weight_kg,
                    max_volume_m3=eb.max_volume_m3,
                )
                for eb, el, ez in empty_rows
            ],
            max_moves=max_moves,
        )
        vectors = [
            {
                **mv,
                "from_pos": bin_pos_map.get(mv["from_bin_id"], [0.0, 0.5, 0.0]),
                "to_pos": bin_pos_map.get(mv["to_bin_id"], [0.0, 0.5, 0.0]),
            }
            for mv in res["moves"]
        ]
        return {
            "scenario_type": "SLOTTING_PREVIEW",
            "warehouse_id": str(wh.id),
            "read_only": True,
            "kpis": {
                "moves_recommended": res["moves_recommended"],
                "total_distance_saved_m": res["total_distance_saved_m"],
            },
            "vectors": vectors,
        }

    if scenario_type == "REBALANCE_PREVIEW":
        rack_loads = (
            await session.execute(
                select(
                    WarehouseRack.id,
                    WarehouseRack.code,
                    WarehouseZone.zone_type,
                    WarehouseRack.max_load_kg,
                    func.coalesce(func.sum(InventoryStock.qty_on_hand * Product.unit_weight_kg), 0),
                )
                .select_from(WarehouseRack)
                .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
                .outerjoin(WarehouseLevel, WarehouseLevel.rack_id == WarehouseRack.id)
                .outerjoin(WarehouseBin, WarehouseBin.level_id == WarehouseLevel.id)
                .outerjoin(InventoryStock, InventoryStock.bin_id == WarehouseBin.id)
                .outerjoin(Product, Product.id == InventoryStock.product_id)
                .where(WarehouseZone.warehouse_id == warehouse_id)
                .group_by(WarehouseRack.id, WarehouseRack.code, WarehouseZone.zone_type, WarehouseRack.max_load_kg)
            )
        ).all()
        movable_rows = (
            await session.execute(
                select(InventoryStock, Product, WarehouseBin, WarehouseLevel)
                .join(Product, Product.id == InventoryStock.product_id)
                .join(WarehouseBin, WarehouseBin.id == InventoryStock.bin_id)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .where(
                    InventoryStock.warehouse_id == warehouse_id,
                    (InventoryStock.qty_on_hand - InventoryStock.qty_reserved - InventoryStock.qty_quarantined) > 0,
                )
            )
        ).all()
        empty_reb_rows = (
            await session.execute(
                select(WarehouseBin, WarehouseLevel, WarehouseRack, WarehouseZone)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
                .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
                .where(
                    WarehouseBin.warehouse_id == warehouse_id,
                    WarehouseBin.status == "ACTIVE",
                    ~WarehouseBin.id.in_(select(InventoryStock.bin_id).where(InventoryStock.qty_on_hand > 0)),
                )
                .order_by(WarehouseBin.code.asc())
            )
        ).all()

        reb = rebalance_rack_loads(
            racks=[
                RackLoadSnapshot(str(rid), rc, zt, Decimal(ld), Decimal(ml))
                for rid, rc, zt, ml, ld in rack_loads
            ],
            stocks=[
                RebalanceStockItem(
                    product_id=str(p.id),
                    sku=p.sku,
                    storage_type=p.storage_type,
                    unit_weight_kg=p.unit_weight_kg,
                    unit_volume_m3=p.unit_volume_m3,
                    batch_id=str(s.batch_id),
                    from_bin_id=str(bn.id),
                    from_bin_code=bn.code,
                    from_rack_id=str(lv.rack_id),
                    from_pos=(float(bn.pos_x), float(bn.pos_y) + 0.4, float(bn.pos_z)),
                    qty_available=s.qty_available,
                )
                for s, p, bn, lv in movable_rows
            ],
            empty_bins=[
                RebalanceEmptyBin(
                    bin_id=str(eb.id),
                    bin_code=eb.code,
                    rack_id=str(rk.id),
                    rack_code=rk.code,
                    zone_type=ez.zone_type,
                    pos=(float(eb.pos_x), float(eb.pos_y) + 0.4, float(eb.pos_z)),
                    max_weight_kg=eb.max_weight_kg,
                    max_volume_m3=eb.max_volume_m3,
                )
                for eb, _lv, rk, ez in empty_reb_rows
            ],
            max_moves=max_moves,
        )
        return {
            "scenario_type": "REBALANCE_PREVIEW",
            "warehouse_id": str(wh.id),
            "read_only": True,
            "kpis": {
                "racks_analyzed": reb["racks_analyzed"],
                "rack_load_stddev_before": reb["rack_load_stddev_before"],
                "rack_load_stddev_after": reb["rack_load_stddev_after"],
                "max_rack_load_pct_before": reb["max_rack_load_pct_before"],
                "max_rack_load_pct_after": reb["max_rack_load_pct_after"],
                "moves_recommended": reb["moves_recommended"],
            },
            "vectors": reb["moves"],
        }

    if scenario_type == "INBOUND_WAVE_FIT":
        # Gather requested wave lines or default to open PO + CONFIRMED inbound lines for this warehouse
        wave_lines: list[tuple[Product, Decimal]] = []
        raw_lines = params.get("lines") or []
        if raw_lines:
            for rl in raw_lines:
                prod = await session.get(Product, uuid.UUID(str(rl["product_id"])))
                if prod and Decimal(str(rl.get("quantity", 0))) > 0:
                    wave_lines.append((prod, Decimal(str(rl["quantity"]))))
        else:
            po_open = (
                await session.execute(
                    select(Product, func.sum(PurchaseOrderItem.ordered_qty - PurchaseOrderItem.received_qty - PurchaseOrderItem.cancelled_qty))
                    .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.po_id)
                    .join(Product, Product.id == PurchaseOrderItem.product_id)
                    .where(
                        PurchaseOrder.warehouse_id == warehouse_id,
                        PurchaseOrder.status.in_(("APPROVED", "SENT", "PARTIALLY_RECEIVED")),
                    )
                    .group_by(Product.id)
                )
            ).all()
            for prod, rem_q in po_open:
                if Decimal(rem_q or 0) > 0:
                    wave_lines.append((prod, Decimal(rem_q)))
            if not wave_lines:
                inb_open = (
                    await session.execute(
                        select(Product, func.sum(InboundOrderItem.expected_qty - InboundOrderItem.received_qty))
                        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
                        .join(Product, Product.id == InboundOrderItem.product_id)
                        .where(
                            InboundOrder.warehouse_id == warehouse_id,
                            InboundOrder.status.in_(("DRAFT", "CONFIRMED", "RECEIVING")),
                        )
                        .group_by(Product.id)
                    )
                ).all()
                for prod, rem_q in inb_open:
                    if Decimal(rem_q or 0) > 0:
                        wave_lines.append((prod, Decimal(rem_q)))

        total_bins_cnt = int(
            await session.scalar(select(func.count()).select_from(WarehouseBin).where(WarehouseBin.warehouse_id == warehouse_id))
            or 0
        )
        occ_before = int(
            await session.scalar(
                select(func.count(func.distinct(InventoryStock.bin_id))).where(
                    InventoryStock.warehouse_id == warehouse_id, InventoryStock.qty_on_hand > 0
                )
            )
            or 0
        )
        empty_wave_rows = (
            await session.execute(
                select(WarehouseBin, WarehouseZone)
                .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
                .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
                .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
                .where(
                    WarehouseBin.warehouse_id == warehouse_id,
                    WarehouseBin.status == "ACTIVE",
                    ~WarehouseBin.id.in_(select(InventoryStock.bin_id).where(InventoryStock.qty_on_hand > 0)),
                )
                .order_by(WarehouseBin.code.asc())
            )
        ).all()

        used_bin_ids: set[uuid.UUID] = set()
        in_dock = [float(wh.inbound_dock_x), 0.6, float(wh.inbound_dock_z)]
        vectors_wave: list[dict[str, Any]] = []
        overflow: list[dict[str, Any]] = []
        total_req = Decimal("0")
        total_fit = Decimal("0")

        for prod, qty in wave_lines:
            total_req += qty
            rem = qty
            for eb, ez in empty_wave_rows:
                if rem <= 0:
                    break
                if eb.id in used_bin_ids or ez.zone_type != prod.storage_type:
                    continue
                cap_w = (eb.max_weight_kg / prod.unit_weight_kg) if prod.unit_weight_kg > 0 else rem
                cap_v = (eb.max_volume_m3 / prod.unit_volume_m3) if prod.unit_volume_m3 > 0 else rem
                fit = min(rem, Decimal(str(int(min(cap_w, cap_v)))))
                if fit <= 0:
                    continue
                used_bin_ids.add(eb.id)
                rem -= fit
                total_fit += fit
                vectors_wave.append(
                    {
                        "sku": prod.sku,
                        "product_id": str(prod.id),
                        "from_bin_code": "INBOUND_DOCK",
                        "to_bin_id": str(eb.id),
                        "to_bin_code": eb.code,
                        "from_pos": in_dock,
                        "to_pos": [float(eb.pos_x), float(eb.pos_y) + 0.4, float(eb.pos_z)],
                        "quantity": str(fit),
                        "rationale": f"Dự kiến xếp {fit} {prod.sku} vào {eb.code} (Zone {ez.code}).",
                    }
                )
            if rem > 0:
                overflow.append({"sku": prod.sku, "product_id": str(prod.id), "unfit_qty": str(rem)})

        occ_before_pct = round((occ_before / total_bins_cnt) * 100.0, 2) if total_bins_cnt > 0 else 0.0
        occ_after_pct = round(((occ_before + len(used_bin_ids)) / total_bins_cnt) * 100.0, 2) if total_bins_cnt > 0 else 0.0
        fit_pct = round(float(total_fit / total_req) * 100.0, 2) if total_req > 0 else 100.0

        return {
            "scenario_type": "INBOUND_WAVE_FIT",
            "warehouse_id": str(wh.id),
            "read_only": True,
            "kpis": {
                "wave_lines_evaluated": len(wave_lines),
                "can_fit_all": len(overflow) == 0,
                "fit_pct": fit_pct,
                "bins_needed": len(used_bin_ids),
                "occupancy_before_pct": occ_before_pct,
                "occupancy_after_pct": occ_after_pct,
            },
            "vectors": vectors_wave,
            "overflow_lines": overflow,
        }

    raise BadRequestException(
        f"Kịch bản mô phỏng không hợp lệ: {scenario_type}. Hỗ trợ SLOTTING_PREVIEW, REBALANCE_PREVIEW, INBOUND_WAVE_FIT."
    )
