"""Comprehensive Phase 3 database, constraint, trigger, relationship, and seed tests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

import app.infrastructure.db.models  # noqa: F401
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import (
    AuditLog,
    Batch,
    BatchEvent,
    BatchRecall,
    InboundOrder,
    InboundOrderItem,
    InventoryAdjustment,
    InventoryStock,
    OutboundOrder,
    OutboundOrderItem,
    Product,
    ProductCategory,
    QualityInspection,
    Role,
    RolePermission,
    StockTransfer,
    StockTransferItem,
    Supplier,
    SystemSetting,
    User,
    UserRole,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)


@pytest.mark.asyncio
async def test_all_36_tables_and_5_triggers_exist(db_session: AsyncSession) -> None:
    """Verify exact 65 public tables + 11 analytics tables and PL/pgSQL triggers exist in PostgreSQL."""
    result = await db_session.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
            "AND table_name <> 'alembic_version' ORDER BY table_name"
        )
    )
    db_public_tables = sorted(row[0] for row in result.all())
    metadata_public_tables = sorted(k for k in Base.metadata.tables if "." not in k)
    assert len(db_public_tables) == 65
    assert db_public_tables == metadata_public_tables

    an_result = await db_session.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'analytics' AND table_type = 'BASE TABLE' "
            "ORDER BY table_name"
        )
    )
    db_analytics_tables = sorted(f"analytics.{row[0]}" for row in an_result.all())
    metadata_analytics_tables = sorted(k for k in Base.metadata.tables if k.startswith("analytics."))
    assert len(db_analytics_tables) == 11
    assert db_analytics_tables == metadata_analytics_tables

    dim_date_count = int(await db_session.scalar(text("SELECT count(*) FROM analytics.dim_date")) or 0)
    assert dim_date_count >= 4380

    trig_result = await db_session.execute(
        text(
            "SELECT DISTINCT t.tgname FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND NOT t.tgisinternal "
            "ORDER BY t.tgname"
        )
    )
    triggers = {row[0] for row in trig_result.all()}
    expected_triggers = {
        "trg_audit_logs_immutable",
        "trg_audit_logs_no_truncate",
        "trg_batch_events_immutable",
        "trg_batch_events_no_truncate",
        "trg_scan_verifications_immutable",
        "trg_scan_verifications_no_truncate",
        "trg_inventory_adjustments_consistency",
        "trg_inventory_stocks_consistency",
        "trg_inventory_stocks_set_updated_at",
        "trg_cycle_count_plans_set_updated_at",
        "trg_cycle_count_sessions_set_updated_at",
        "trg_product_warehouse_policies_set_updated_at",
        "trg_supplier_products_set_updated_at",
        "trg_purchase_requisitions_set_updated_at",
        "trg_purchase_orders_set_updated_at",
        "trg_approval_rules_set_updated_at",
        "trg_approval_requests_set_updated_at",
        "trg_operational_exceptions_set_updated_at",
        "trg_sla_policies_set_updated_at",
        "trg_scheduled_reports_set_updated_at",
        "trg_warehouse_bins_wh_consistency",
        "trg_zones_no_cross_wh_reparent",
        "trg_racks_no_cross_wh_reparent",
        "trg_levels_no_cross_wh_reparent",
    }
    assert expected_triggers.issubset(triggers)


@pytest.mark.asyncio
async def test_seed_reconciliation_contract(db_session: AsyncSession) -> None:
    """Verify hand-verifiable reconciliation numbers from BUSINESS_REQUIREMENTS.md Section 3.2."""
    # 1. Total stock components
    stk_row = (
        await db_session.execute(
            select(
                func.sum(InventoryStock.qty_on_hand),
                func.sum(InventoryStock.qty_reserved),
                func.sum(InventoryStock.qty_quarantined),
            )
        )
    ).one()
    total_on_hand, total_reserved, total_quarantined = stk_row
    assert total_on_hand == Decimal("18500.000")
    assert total_reserved == Decimal("1450.000")
    assert total_quarantined == Decimal("2600.000")
    assert (total_on_hand - total_reserved - total_quarantined) == Decimal("14450.000")

    # 2. Per-warehouse breakdown (12,800 HCM + 5,700 HN)
    wh_totals = dict(
        (
            await db_session.execute(
                select(Warehouse.code, func.sum(InventoryStock.qty_on_hand))
                .join(InventoryStock, InventoryStock.warehouse_id == Warehouse.id)
                .group_by(Warehouse.code)
            )
        ).all()
    )
    assert wh_totals["WH-HCM-01"] == Decimal("12800.000")
    assert wh_totals["WH-HN-02"] == Decimal("5700.000")

    # 3. Conservation check: 24,000 - 5,380 + (-120) = 18,500
    total_inbound = await db_session.scalar(
        select(func.sum(InboundOrderItem.accepted_qty))
        .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
        .where(InboundOrder.status.in_(("COMPLETED", "PUTAWAY")))
    )
    total_outbound = await db_session.scalar(
        select(func.sum(OutboundOrderItem.picked_qty))
        .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
        .where(OutboundOrder.status == "DISPATCHED")
    )
    net_adj = await db_session.scalar(
        select(func.sum(InventoryAdjustment.delta_qty)).where(InventoryAdjustment.status == "APPROVED")
    )
    assert total_inbound == Decimal("24000.000")
    assert total_outbound == Decimal("5380.000")
    assert net_adj == Decimal("-120.000")
    assert total_inbound - total_outbound + net_adj == total_on_hand

    # 4. QC Pass Rate: 9 / 12 = 75.00%
    total_qc = await db_session.scalar(select(func.count()).select_from(QualityInspection))
    passed_qc = await db_session.scalar(
        select(func.count())
        .select_from(QualityInspection)
        .where(QualityInspection.result.in_(("PASS", "CONDITIONAL_PASS")))
    )
    assert total_qc == 12
    assert passed_qc == 9

    # 5. Entity counts & edge-case coverage
    assert await db_session.scalar(select(func.count()).select_from(Role)) == 7
    assert await db_session.scalar(select(func.count()).select_from(User)) == 7
    assert await db_session.scalar(select(func.count()).select_from(Warehouse)) == 2
    assert await db_session.scalar(select(func.count()).select_from(WarehouseBin)) == 288
    assert await db_session.scalar(select(func.count()).select_from(Batch)) == 36
    assert await db_session.scalar(select(func.count()).select_from(Product)) == 25

    # All 6 batch statuses represented
    batch_statuses = {row[0] for row in (await db_session.execute(select(Batch.status).distinct())).all()}
    assert batch_statuses == {
        "PENDING_QC",
        "RELEASED",
        "QUARANTINED",
        "EXPIRED",
        "RECALLED",
        "DEPLETED",
    }


@pytest.mark.asyncio
async def test_decimal_and_timezone_aware_types(db_session: AsyncSession) -> None:
    """Ensure monetary/qty fields return Decimal and timestamps are timezone-aware UTC."""
    batch = await db_session.scalar(select(Batch).limit(1))
    assert batch is not None
    assert isinstance(batch.unit_cost, Decimal)
    assert isinstance(batch.initial_qty, Decimal)
    assert isinstance(batch.created_at, datetime)
    assert batch.created_at.tzinfo is not None
    assert batch.created_at.utcoffset() == UTC.utcoffset(None)


@pytest.mark.asyncio
async def test_append_only_triggers_block_update_and_delete(db_session: AsyncSession) -> None:
    """BR-03 & BR-04: UPDATE and DELETE on batch_events and audit_logs must fail at DB level."""
    ev = await db_session.scalar(select(BatchEvent).limit(1))
    assert ev is not None

    with pytest.raises(DBAPIError, match="Append-only violation"):
        async with db_session.begin_nested():
            await db_session.execute(
                update(BatchEvent).where(BatchEvent.id == ev.id).values(quantity_delta=Decimal("999"))
            )

    with pytest.raises(DBAPIError, match="Append-only violation"):
        async with db_session.begin_nested():
            await db_session.execute(delete(BatchEvent).where(BatchEvent.id == ev.id))

    log = await db_session.scalar(select(AuditLog).limit(1))
    assert log is not None

    with pytest.raises(DBAPIError, match="Append-only violation"):
        async with db_session.begin_nested():
            await db_session.execute(update(AuditLog).where(AuditLog.id == log.id).values(action="TAMPERED"))

    with pytest.raises(DBAPIError, match="Append-only violation"):
        async with db_session.begin_nested():
            await db_session.execute(delete(AuditLog).where(AuditLog.id == log.id))


@pytest.mark.asyncio
async def test_controlled_denormalization_triggers(db_session: AsyncSession) -> None:
    """Verify PostgreSQL triggers reject mismatched denormalized warehouse_id/product_id."""
    wh_hcm = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HCM-01"))
    wh_hn = await db_session.scalar(select(Warehouse).where(Warehouse.code == "WH-HN-02"))
    assert wh_hcm is not None and wh_hn is not None

    # 1. warehouse_bins with level from HCM but warehouse_id = HN -> MUST FAIL
    hcm_level = await db_session.scalar(
        select(WarehouseLevel)
        .join(WarehouseRack)
        .join(WarehouseZone)
        .where(WarehouseZone.warehouse_id == wh_hcm.id)
        .limit(1)
    )
    assert hcm_level is not None
    with pytest.raises(DBAPIError, match="Denormalization violation on warehouse_bins"):
        async with db_session.begin_nested():
            db_session.add(
                WarehouseBin(
                    level_id=hcm_level.id,
                    warehouse_id=wh_hn.id,  # mismatch!
                    code="BAD-BIN-MISMATCH",
                    width_m=Decimal("1.00"),
                    height_m=Decimal("1.00"),
                    depth_m=Decimal("1.00"),
                    max_weight_kg=Decimal("500.00"),
                    max_volume_m3=Decimal("1.0000"),
                )
            )
            await db_session.flush()

    # 2. inventory_stocks with mismatched product_id -> MUST FAIL
    batch = await db_session.scalar(select(Batch).limit(1))
    other_product = await db_session.scalar(select(Product).where(Product.id != batch.product_id).limit(1))
    empty_bin = await db_session.scalar(
        select(WarehouseBin).where(WarehouseBin.warehouse_id == wh_hcm.id).offset(50).limit(1)
    )
    assert batch is not None and other_product is not None and empty_bin is not None

    with pytest.raises(DBAPIError, match="Denormalization violation on inventory_stocks"):
        async with db_session.begin_nested():
            db_session.add(
                InventoryStock(
                    warehouse_id=empty_bin.warehouse_id,
                    bin_id=empty_bin.id,
                    product_id=other_product.id,  # mismatch!
                    batch_id=batch.id,
                    qty_on_hand=Decimal("10"),
                )
            )
            await db_session.flush()

    # 3. inventory_adjustments snapshot lock after status leaves DRAFT -> MUST FAIL
    approved_adj = await db_session.scalar(
        select(InventoryAdjustment).where(InventoryAdjustment.status == "APPROVED").limit(1)
    )
    assert approved_adj is not None
    with pytest.raises(DBAPIError, match="Immutable snapshot violation"):
        async with db_session.begin_nested():
            await db_session.execute(
                update(InventoryAdjustment).where(InventoryAdjustment.id == approved_adj.id).values(bin_id=empty_bin.id)
            )


@pytest.mark.asyncio
async def test_inventory_and_domain_check_constraints(db_session: AsyncSession) -> None:
    """BR-01 & domain CHECK constraints reject invalid quantities and dates."""
    stk = await db_session.scalar(select(InventoryStock).where(InventoryStock.qty_on_hand > 0).limit(1))
    assert stk is not None

    # Over-reserved (qty_reserved + qty_quarantined > qty_on_hand) -> MUST FAIL
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(InventoryStock)
                .where(InventoryStock.id == stk.id)
                .values(qty_reserved=stk.qty_on_hand + Decimal("1"))
            )

    # Negative qty_on_hand -> MUST FAIL
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(InventoryStock).where(InventoryStock.id == stk.id).values(qty_on_hand=Decimal("-1"))
            )

    # Batch expiry_date <= manufactured_date -> MUST FAIL
    prod = await db_session.scalar(select(Product).limit(1))
    sup = await db_session.scalar(select(Supplier).limit(1))
    user = await db_session.scalar(select(User).limit(1))
    assert prod is not None and sup is not None and user is not None

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Batch(
                    batch_code="LOT-BAD-DATE",
                    product_id=prod.id,
                    supplier_id=sup.id,
                    qr_token="QR-BAD-DATE-TOKEN",
                    manufactured_date=date(2026, 12, 1),
                    expiry_date=date(2026, 11, 1),  # invalid!
                    initial_qty=Decimal("10"),
                    created_by=user.id,
                )
            )
            await db_session.flush()

    # Transfer item with to_bin_id == from_bin_id -> MUST FAIL
    trf = await db_session.scalar(select(StockTransfer).limit(1))
    batch = await db_session.scalar(select(Batch).limit(1))
    bn = await db_session.scalar(select(WarehouseBin).limit(1))
    assert trf is not None and batch is not None and bn is not None

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                StockTransferItem(
                    transfer_id=trf.id,
                    product_id=batch.product_id,
                    batch_id=batch.id,
                    from_bin_id=bn.id,
                    to_bin_id=bn.id,  # same bin!
                    quantity=Decimal("5"),
                )
            )
            await db_session.flush()


@pytest.mark.asyncio
async def test_fk_restrict_protects_referenced_master_data(db_session: AsyncSession) -> None:
    """BR-24: Hard-deleting a referenced Product or Supplier is blocked by ON DELETE RESTRICT."""
    prod = await db_session.scalar(select(Product).where(Product.sku == "SKU-PHM-001"))
    assert prod is not None

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(delete(Product).where(Product.id == prod.id))


@pytest.mark.asyncio
async def test_orm_relationships_and_eager_loading(db_session: AsyncSession) -> None:
    """Verify 1-1, 1-N, self-referencing, and N-N SQLAlchemy relationships load cleanly."""
    # 1. RBAC chain: User -> UserRole -> Role -> RolePermission -> Permission
    admin = await db_session.scalar(
        select(User)
        .where(User.username == "admin_sys")
        .options(
            selectinload(User.user_roles)
            .joinedload(UserRole.role)
            .selectinload(Role.role_permissions)
            .joinedload(RolePermission.permission)
        )
    )
    assert admin is not None
    assert len(admin.user_roles) == 1
    assert admin.user_roles[0].role.code == "SUPER_ADMIN"
    assert len(admin.user_roles[0].role.role_permissions) == 86

    # 2. 4-level Warehouse 3D topology: Warehouse -> Zone -> Rack -> Level -> Bin
    wh = await db_session.scalar(
        select(Warehouse)
        .where(Warehouse.code == "WH-HCM-01")
        .options(
            selectinload(Warehouse.zones)
            .selectinload(WarehouseZone.racks)
            .selectinload(WarehouseRack.levels)
            .selectinload(WarehouseLevel.bins)
        )
    )
    assert wh is not None
    assert len(wh.zones) == 5
    total_hcm_bins = sum(len(lvl.bins) for z in wh.zones for r in z.racks for lvl in r.levels)
    assert total_hcm_bins == 192

    # 3. Self-referencing ProductCategory tree
    cat_parent = await db_session.scalar(
        select(ProductCategory)
        .where(ProductCategory.code == "CAT-PHARMA")
        .options(selectinload(ProductCategory.children))
    )
    assert cat_parent is not None
    assert len(cat_parent.children) == 1
    assert cat_parent.children[0].code == "CAT-PHARMA-VAC"

    # 4. OutboundOrder -> OutboundOrderItem -> PickTask
    oo = await db_session.scalar(
        select(OutboundOrder)
        .where(OutboundOrder.order_code == "OUT-202609-001")
        .options(
            selectinload(OutboundOrder.items).selectinload(OutboundOrderItem.pick_tasks),
            joinedload(OutboundOrder.sales_order),
        )
    )
    assert oo is not None
    assert oo.sales_order is not None
    assert oo.sales_order.order_code == "SO-202609-001"
    assert len(oo.items) == 1
    assert len(oo.items[0].pick_tasks) == 1

    # 5. BatchRecall -> BatchRecallImpact
    recall = await db_session.scalar(
        select(BatchRecall)
        .where(BatchRecall.recall_code == "RCL-202611-001")
        .options(selectinload(BatchRecall.impacts))
    )
    assert recall is not None
    assert len(recall.impacts) == 2

    # 6. SystemSettings sensitivity split
    sens_count = await db_session.scalar(
        select(func.count()).select_from(SystemSetting).where(SystemSetting.is_sensitive.is_(True))
    )
    non_sens_count = await db_session.scalar(
        select(func.count()).select_from(SystemSetting).where(SystemSetting.is_sensitive.is_(False))
    )
    assert sens_count >= 2
    assert non_sens_count >= 5


@pytest.mark.asyncio
async def test_canonical_for_update_locking_and_atomic_rollback(db_session: AsyncSession) -> None:
    """BR-02: Verify canonical (bin_id ASC, batch_id ASC) FOR UPDATE lock & rollback atomicity."""
    rows = (
        (
            await db_session.execute(
                select(InventoryStock)
                .where(InventoryStock.qty_on_hand > 0)
                .order_by(InventoryStock.bin_id.asc(), InventoryStock.batch_id.asc())
                .limit(2)
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 2
    assert (rows[0].bin_id, rows[0].batch_id) <= (rows[1].bin_id, rows[1].batch_id)

    orig_qty = rows[0].qty_reserved
    try:
        async with db_session.begin_nested():
            rows[0].qty_reserved = orig_qty + Decimal("1")
            await db_session.flush()
            raise RuntimeError("Simulated mid-transaction failure")
    except RuntimeError:
        pass

    await db_session.refresh(rows[0])
    assert rows[0].qty_reserved == orig_qty
