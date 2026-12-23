"""Services for Categories (MOD-02), Products (MOD-02), and Suppliers (MOD-11)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.pagination import PaginationParams
from app.application.services.audit_helper import append_audit_log
from app.domain.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
    ResourceInUseException,
)
from app.infrastructure.db.models import (
    Batch,
    InboundOrder,
    InventoryStock,
    OutboundOrder,
    OutboundOrderItem,
    Product,
    ProductCategory,
    QualityInspection,
    Supplier,
)


def _ser_cat(c: ProductCategory) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "code": c.code,
        "name": c.name,
        "parent_id": str(c.parent_id) if c.parent_id else None,
        "requires_qc": c.requires_qc,
        "requires_expiry": c.requires_expiry,
        "storage_requirement": c.storage_requirement,
        "created_at": c.created_at.isoformat(),
    }


async def list_categories(session: AsyncSession, *, as_tree: bool = False) -> list[dict[str, Any]]:
    rows = (await session.execute(select(ProductCategory).order_by(ProductCategory.code.asc()))).scalars().all()
    if not as_tree:
        return [_ser_cat(c) for c in rows]

    node_map: dict[str, dict[str, Any]] = {}
    for c in rows:
        item = _ser_cat(c)
        item["children"] = []
        node_map[item["id"]] = item

    roots: list[dict[str, Any]] = []
    for item in node_map.values():
        pid = item["parent_id"]
        if pid and pid in node_map:
            node_map[pid]["children"].append(item)
        else:
            roots.append(item)
    return roots


async def create_category(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any], ip: str | None, req_id: str | None
) -> dict[str, Any]:
    if await session.scalar(select(ProductCategory).where(ProductCategory.code == data["code"])):
        raise ConflictException("Mã danh mục đã tồn tại.")
    if data.get("parent_id"):
        if not await session.get(ProductCategory, data["parent_id"]):
            raise NotFoundException("Danh mục cha không tồn tại.")

    cat = ProductCategory(**data)
    session.add(cat)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="product_categories",
        entity_id=cat.id,
        new_values={"code": cat.code, "name": cat.name},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_cat(cat)


async def update_category(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    category_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    req_id: str | None,
) -> dict[str, Any]:
    cat = await session.get(ProductCategory, category_id)
    if not cat:
        raise NotFoundException("Không tìm thấy danh mục.")
    new_parent_id = data.get("parent_id")
    if new_parent_id is not None:
        if new_parent_id == category_id:
            raise BadRequestException("Danh mục không thể là cha của chính nó.")
        # Walk ancestor chain to block multi-hop circular hierarchies (A -> B -> A)
        cursor_id: uuid.UUID | None = new_parent_id
        visited: set[uuid.UUID] = {category_id}
        while cursor_id is not None:
            if cursor_id in visited:
                raise BadRequestException("Phát hiện vòng lặp trong cây danh mục cha-con.")
            visited.add(cursor_id)
            parent_row = await session.get(ProductCategory, cursor_id)
            if parent_row is None:
                raise NotFoundException("Danh mục cha không tồn tại.")
            cursor_id = parent_row.parent_id

    old = _ser_cat(cat)
    for k, v in data.items():
        if v is not None:
            setattr(cat, k, v)
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="product_categories",
        entity_id=cat.id,
        old_values=old,
        new_values=_ser_cat(cat),
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_cat(cat)


async def delete_category(
    session: AsyncSession, *, actor: CurrentUser, category_id: uuid.UUID, ip: str | None, req_id: str | None
) -> dict[str, Any]:
    cat = await session.get(ProductCategory, category_id)
    if not cat:
        raise NotFoundException("Không tìm thấy danh mục.")
    child_cnt = await session.scalar(
        select(func.count()).select_from(ProductCategory).where(ProductCategory.parent_id == category_id)
    )
    prod_cnt = await session.scalar(select(func.count()).select_from(Product).where(Product.category_id == category_id))
    if (child_cnt or 0) > 0 or (prod_cnt or 0) > 0:
        raise ResourceInUseException("Không thể xóa danh mục đang có danh mục con hoặc sản phẩm (BR-24).")
    await session.delete(cat)
    append_audit_log(
        session,
        actor=actor,
        action="DELETE",
        entity_type="product_categories",
        entity_id=category_id,
        old_values={"code": cat.code},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return {"deleted": True, "id": str(category_id)}


def _ser_product(p: Product, stock_qty: Decimal = Decimal("0")) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "sku": p.sku,
        "barcode": p.barcode,
        "name": p.name,
        "category_id": str(p.category_id),
        "default_supplier_id": str(p.default_supplier_id) if p.default_supplier_id else None,
        "uom": p.uom,
        "unit_weight_kg": str(p.unit_weight_kg),
        "unit_volume_m3": str(p.unit_volume_m3),
        "storage_type": p.storage_type,
        "lead_time_days": p.lead_time_days,
        "safety_stock": str(p.safety_stock),
        "min_stock_level": str(p.min_stock_level),
        "reorder_point": str(p.reorder_point),
        "abc_class": p.abc_class,
        "tracking_strategy": p.tracking_strategy,
        "is_active": p.is_active,
        "total_on_hand": str(stock_qty),
        "created_at": p.created_at.isoformat(),
    }


async def list_products(
    session: AsyncSession,
    *,
    pagination: PaginationParams,
    category_id: uuid.UUID | None = None,
    storage_type: str | None = None,
    tracking_strategy: str | None = None,
    abc_class: str | None = None,
    is_active: bool | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(Product)
    count_stmt = select(func.count()).select_from(Product)
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
        count_stmt = count_stmt.where(Product.category_id == category_id)
    if storage_type:
        stmt = stmt.where(Product.storage_type == storage_type)
        count_stmt = count_stmt.where(Product.storage_type == storage_type)
    if tracking_strategy:
        stmt = stmt.where(Product.tracking_strategy == tracking_strategy)
        count_stmt = count_stmt.where(Product.tracking_strategy == tracking_strategy)
    if abc_class:
        stmt = stmt.where(Product.abc_class == abc_class)
        count_stmt = count_stmt.where(Product.abc_class == abc_class)
    if is_active is not None:
        stmt = stmt.where(Product.is_active.is_(is_active))
        count_stmt = count_stmt.where(Product.is_active.is_(is_active))
    if pagination.search:
        pat = f"%{pagination.search}%"
        cond = or_(Product.sku.ilike(pat), Product.name.ilike(pat), Product.barcode.ilike(pat))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        (await session.execute(stmt.order_by(Product.sku.asc()).offset(pagination.offset).limit(pagination.page_size)))
        .scalars()
        .all()
    )

    prod_ids = [p.id for p in rows]
    stock_map: dict[uuid.UUID, Decimal] = {}
    if prod_ids:
        agg = await session.execute(
            select(InventoryStock.product_id, func.coalesce(func.sum(InventoryStock.qty_on_hand), 0))
            .where(InventoryStock.product_id.in_(prod_ids))
            .group_by(InventoryStock.product_id)
        )
        stock_map = {pid: Decimal(qty) for pid, qty in agg.all()}

    return [_ser_product(p, stock_map.get(p.id, Decimal("0"))) for p in rows], total


async def get_product_detail(session: AsyncSession, product_id: uuid.UUID) -> dict[str, Any]:
    prod = await session.get(Product, product_id)
    if not prod:
        raise NotFoundException("Không tìm thấy sản phẩm.")
    qty = await session.scalar(
        select(func.coalesce(func.sum(InventoryStock.qty_on_hand), 0)).where(InventoryStock.product_id == product_id)
    )
    return _ser_product(prod, Decimal(qty or 0))


async def create_product(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any], ip: str | None, req_id: str | None
) -> dict[str, Any]:
    if await session.scalar(select(Product).where(Product.sku == data["sku"])):
        raise ConflictException("Mã SKU đã tồn tại.")
    if data.get("barcode") and await session.scalar(select(Product).where(Product.barcode == data["barcode"])):
        raise ConflictException("Mã vạch (barcode) đã tồn tại.")
    if not await session.get(ProductCategory, data["category_id"]):
        raise NotFoundException("Danh mục sản phẩm không tồn tại.")

    prod = Product(**data)
    session.add(prod)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="products",
        entity_id=prod.id,
        new_values={"sku": prod.sku, "name": prod.name},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_product(prod)


async def update_product(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    product_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    req_id: str | None,
) -> dict[str, Any]:
    prod = await session.get(Product, product_id)
    if not prod:
        raise NotFoundException("Không tìm thấy sản phẩm.")
    if data.get("is_active") is False and prod.is_active:
        qty = await session.scalar(
            select(func.coalesce(func.sum(InventoryStock.qty_on_hand), 0)).where(InventoryStock.product_id == product_id)
        )
        if Decimal(qty or 0) > 0:
            raise ResourceInUseException("Không thể vô hiệu hóa sản phẩm vẫn đang còn tồn kho thực tế > 0 (BR-24).")
    old = {"name": prod.name, "is_active": prod.is_active, "storage_type": prod.storage_type}
    for k, v in data.items():
        if v is not None:
            setattr(prod, k, v)
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="products",
        entity_id=prod.id,
        old_values=old,
        new_values={"name": prod.name, "is_active": prod.is_active, "storage_type": prod.storage_type},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return await get_product_detail(session, product_id)


async def deactivate_product(
    session: AsyncSession, *, actor: CurrentUser, product_id: uuid.UUID, ip: str | None, req_id: str | None
) -> dict[str, Any]:
    prod = await session.get(Product, product_id)
    if not prod:
        raise NotFoundException("Không tìm thấy sản phẩm.")
    qty = await session.scalar(
        select(func.coalesce(func.sum(InventoryStock.qty_on_hand), 0)).where(InventoryStock.product_id == product_id)
    )
    if Decimal(qty or 0) > 0:
        raise ResourceInUseException("Không thể vô hiệu hóa sản phẩm vẫn đang còn tồn kho thực tế > 0 (BR-24).")
    prod.is_active = False
    append_audit_log(
        session,
        actor=actor,
        action="DELETE",
        entity_type="products",
        entity_id=prod.id,
        old_values={"is_active": True},
        new_values={"is_active": False},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_product(prod)


async def recalculate_product_abc_classes(
    session: AsyncSession,
    *,
    actor: CurrentUser | None = None,
    window_days: int = 90,
    ip: str | None = None,
    req_id: str | None = None,
) -> dict[str, Any]:
    """Recalculate `public.products.abc_class` using pure `public.*` Pareto 80/15/5 consumption value.

    Operates with zero dependency on `analytics.*` tables so Slotting and Cycle Count `ABC_ROTATION`
    remain accurate when `FEATURE_INTELLIGENCE=false`. Respects `abc_override_locked=True`.
    """
    window = max(7, min(365, window_days))
    now = datetime.now(UTC)
    since_dt = now - timedelta(days=window)

    usage_rows = (
        await session.execute(
            select(
                OutboundOrderItem.product_id,
                func.coalesce(func.sum(OutboundOrderItem.picked_qty), 0),
            )
            .select_from(OutboundOrderItem)
            .join(OutboundOrder, OutboundOrder.id == OutboundOrderItem.outbound_order_id)
            .where(
                OutboundOrder.status == "DISPATCHED",
                OutboundOrder.dispatched_at.is_not(None),
                OutboundOrder.dispatched_at >= since_dt,
            )
            .group_by(OutboundOrderItem.product_id)
        )
    ).all()
    usage_by_prod: dict[uuid.UUID, Decimal] = {pid: Decimal(qty) for pid, qty in usage_rows}

    batch_cost_rows = (
        await session.execute(
            select(
                InventoryStock.product_id,
                func.sum(InventoryStock.qty_on_hand * Batch.unit_cost),
                func.sum(InventoryStock.qty_on_hand),
            )
            .select_from(InventoryStock)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .where(InventoryStock.qty_on_hand > 0, Batch.unit_cost > 0)
            .group_by(InventoryStock.product_id)
        )
    ).all()
    fallback_cost_by_prod: dict[uuid.UUID, Decimal] = {}
    for pid, weighted_sum, tot_q in batch_cost_rows:
        if tot_q and Decimal(tot_q) > 0:
            fallback_cost_by_prod[pid] = Decimal(weighted_sum) / Decimal(tot_q)

    prods = (
        await session.execute(select(Product).where(Product.is_active.is_(True)).order_by(Product.sku.asc()))
    ).scalars().all()

    scored: list[tuple[Product, Decimal]] = []
    scale = Decimal(365) / Decimal(window)
    for p in prods:
        qty = usage_by_prod.get(p.id, Decimal("0"))
        unit_cost = (
            p.standard_cost
            if p.standard_cost > 0
            else fallback_cost_by_prod.get(p.id, Decimal("100000.00"))
        )
        annual_val = (qty * scale * unit_cost) if qty > 0 else Decimal("0")
        scored.append((p, annual_val))

    scored.sort(key=lambda item: (item[1], item[0].sku), reverse=True)
    total_val = sum((val for _, val in scored), Decimal("0"))

    counts = {"A": 0, "B": 0, "C": 0}
    updated = 0
    locked_skipped = 0
    cum_val = Decimal("0")

    for prod, val in scored:
        if val <= 0 or total_val <= 0:
            computed_cls = "C"
        else:
            prev_share = float(cum_val / total_val)
            cum_val += val
            if prev_share < 0.80:
                computed_cls = "A"
            elif prev_share < 0.95:
                computed_cls = "B"
            else:
                computed_cls = "C"

        if prod.abc_override_locked:
            locked_skipped += 1
            counts[prod.abc_class if prod.abc_class in counts else "B"] += 1
            continue

        if prod.abc_class != computed_cls:
            prod.abc_class = computed_cls
            updated += 1
        prod.abc_xyz_updated_at = now
        counts[computed_cls] += 1

    if actor is not None:
        append_audit_log(
            session,
            actor=actor,
            action="UPDATE",
            entity_type="products",
            entity_id="abc_recalculate",
            new_values={
                "window_days": window,
                "total_active_products": len(prods),
                "updated_count": updated,
                "locked_skipped": locked_skipped,
                "counts": counts,
            },
            ip_address=ip,
            request_id=req_id,
        )
    await session.commit()
    return {
        "window_days": window,
        "total_active_products": len(prods),
        "updated_count": updated,
        "locked_skipped": locked_skipped,
        "counts": counts,
    }


# ---- Suppliers (MOD-11) ----


def _ser_supplier(s: Supplier) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "code": s.code,
        "name": s.name,
        "tax_code": s.tax_code,
        "contact_name": s.contact_name,
        "phone": s.phone,
        "email": s.email,
        "address": s.address,
        "rating": str(s.rating),
        "is_active": s.is_active,
        "created_at": s.created_at.isoformat(),
    }


async def list_suppliers(
    session: AsyncSession, *, pagination: PaginationParams, is_active: bool | None = None
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(Supplier)
    count_stmt = select(func.count()).select_from(Supplier)
    if is_active is not None:
        stmt = stmt.where(Supplier.is_active.is_(is_active))
        count_stmt = count_stmt.where(Supplier.is_active.is_(is_active))
    if pagination.search:
        pat = f"%{pagination.search}%"
        cond = or_(Supplier.code.ilike(pat), Supplier.name.ilike(pat))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(Supplier.code.asc()).offset(pagination.offset).limit(pagination.page_size)
            )
        )
        .scalars()
        .all()
    )
    return [_ser_supplier(s) for s in rows], total


async def get_supplier_detail(session: AsyncSession, supplier_id: uuid.UUID) -> dict[str, Any]:
    sup = await session.get(Supplier, supplier_id)
    if not sup:
        raise NotFoundException("Không tìm thấy nhà cung cấp.")
    batch_count = await session.scalar(select(func.count()).select_from(Batch).where(Batch.supplier_id == supplier_id))
    qc_total = await session.scalar(
        select(func.count())
        .select_from(QualityInspection)
        .join(Batch, Batch.id == QualityInspection.batch_id)
        .where(Batch.supplier_id == supplier_id)
    )
    qc_pass = await session.scalar(
        select(func.count())
        .select_from(QualityInspection)
        .join(Batch, Batch.id == QualityInspection.batch_id)
        .where(Batch.supplier_id == supplier_id, QualityInspection.result.in_(("PASS", "CONDITIONAL_PASS")))
    )
    res = _ser_supplier(sup)
    res["metrics"] = {
        "total_batches": int(batch_count or 0),
        "qc_total": int(qc_total or 0),
        "qc_pass_rate": round((int(qc_pass or 0) / int(qc_total)) * 100, 2) if qc_total else 100.0,
    }
    return res


async def create_supplier(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any], ip: str | None, req_id: str | None
) -> dict[str, Any]:
    if await session.scalar(select(Supplier).where(Supplier.code == data["code"])):
        raise ConflictException("Mã nhà cung cấp đã tồn tại.")
    sup = Supplier(**data)
    session.add(sup)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="suppliers",
        entity_id=sup.id,
        new_values={"code": sup.code, "name": sup.name},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_supplier(sup)


async def update_supplier(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    supplier_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    req_id: str | None,
) -> dict[str, Any]:
    sup = await session.get(Supplier, supplier_id)
    if not sup:
        raise NotFoundException("Không tìm thấy nhà cung cấp.")
    if data.get("is_active") is False and sup.is_active:
        open_inb = await session.scalar(
            select(func.count())
            .select_from(InboundOrder)
            .where(
                InboundOrder.supplier_id == supplier_id,
                InboundOrder.status.notin_(("COMPLETED", "CANCELLED")),
            )
        )
        if (open_inb or 0) > 0:
            raise ResourceInUseException("Không thể vô hiệu hóa nhà cung cấp đang có phiếu nhập chưa hoàn tất (BR-24).")
    old = _ser_supplier(sup)
    for k, v in data.items():
        if v is not None:
            setattr(sup, k, v)
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="suppliers",
        entity_id=sup.id,
        old_values=old,
        new_values=_ser_supplier(sup),
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_supplier(sup)


async def deactivate_supplier(
    session: AsyncSession, *, actor: CurrentUser, supplier_id: uuid.UUID, ip: str | None, req_id: str | None
) -> dict[str, Any]:
    sup = await session.get(Supplier, supplier_id)
    if not sup:
        raise NotFoundException("Không tìm thấy nhà cung cấp.")
    open_inb = await session.scalar(
        select(func.count())
        .select_from(InboundOrder)
        .where(
            InboundOrder.supplier_id == supplier_id,
            InboundOrder.status.notin_(("COMPLETED", "CANCELLED")),
        )
    )
    if (open_inb or 0) > 0:
        raise ResourceInUseException("Không thể vô hiệu hóa nhà cung cấp đang có phiếu nhập chưa hoàn tất (BR-24).")
    sup.is_active = False
    append_audit_log(
        session,
        actor=actor,
        action="DELETE",
        entity_type="suppliers",
        entity_id=sup.id,
        old_values={"is_active": True},
        new_values={"is_active": False},
        ip_address=ip,
        request_id=req_id,
    )
    await session.commit()
    return _ser_supplier(sup)
