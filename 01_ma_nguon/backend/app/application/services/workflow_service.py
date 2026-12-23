"""Milestone M3 Track F: Workflow Automation Service.

Implements:
- Declarative Multi-Level Approval Engine (approval_rules, approval_requests, approval_steps)
- Centralized Operational Exceptions Queue with auditable stock-conserving Dispositions
- SLA Tracking, Breach Detection & Escalations (sla_policies, sla_instances)
- Transactional Notification Outbox (notification_outbox)
- Cron-Based Scheduled Reports (scheduled_reports, scheduled_report_runs)
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.api.dependencies.auth import CurrentUser, enforce_warehouse_scope
from app.application.services.audit_helper import append_audit_log
from app.application.services.batch_inventory_service import (
    enforce_batch_warehouse_scope,
    lock_stocks_canonical,
    upsert_active_alert,
)
from app.domain.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.infrastructure.db.models import (
    ApprovalRequest,
    ApprovalRule,
    ApprovalStep,
    Batch,
    BatchEvent,
    BatchRecall,
    InboundOrder,
    InboundOrderItem,
    InventoryAdjustment,
    InventoryStock,
    NotificationOutbox,
    OperationalException,
    OutboundOrder,
    Product,
    PurchaseOrder,
    PurchaseRequisition,
    ScheduledReport,
    ScheduledReportRun,
    SlaInstance,
    SlaPolicy,
    StockTransfer,
    Supplier,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)
from app.infrastructure.exporters import export_rows_to_pdf, export_rows_to_xlsx
from app.infrastructure.websocket.connection_manager import ws_manager


def _reports_archive_dir() -> Path:
    base = Path(os.getenv("SCHEDULED_REPORTS_DIR", str(Path(tempfile.gettempdir()) / "smartwms_scheduled_reports")))
    base.mkdir(parents=True, exist_ok=True)
    return base


def _next_cron_approx(cron_expr: str, from_dt: datetime) -> datetime:
    """Deterministic lightweight next-run calculator for standard 5-field cron without extra deps."""
    parts = cron_expr.strip().split()
    if len(parts) != 5:
        return from_dt + timedelta(days=1)
    minute_s, hour_s, _dom_s, _mon_s, dow_s = parts
    try:
        minute = int(minute_s) if minute_s.isdigit() else 0
        hour = int(hour_s) if hour_s.isdigit() else from_dt.hour
    except ValueError:
        return from_dt + timedelta(days=1)

    candidate = from_dt.replace(hour=min(23, max(0, hour)), minute=min(59, max(0, minute)), second=0, microsecond=0)
    if candidate <= from_dt:
        if hour_s.startswith("*/") and hour_s[2:].isdigit():
            step = max(1, int(hour_s[2:]))
            candidate = from_dt + timedelta(hours=step)
        elif dow_s.isdigit():
            # Weekly on given day-of-week (0/7 = Sunday, 1 = Monday .. 6 = Saturday)
            target_py_wd = (int(dow_s) - 1) % 7
            days_ahead = (target_py_wd - candidate.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            candidate = candidate + timedelta(days=days_ahead)
        else:
            candidate = candidate + timedelta(days=1)
    return candidate


# ==============================================================================
# 1. TRANSACTIONAL NOTIFICATION OUTBOX
# ==============================================================================


def enqueue_notification(
    session: AsyncSession,
    *,
    subject: str,
    payload: dict[str, Any],
    channel: str = "IN_APP",
    recipient_user_id: uuid.UUID | None = None,
    recipient_address: str | None = None,
) -> NotificationOutbox:
    """Stage a transactional outbox message inside the caller's DB transaction."""
    msg = NotificationOutbox(
        channel=channel,
        recipient_user_id=recipient_user_id,
        recipient_address=recipient_address,
        subject=subject[:200],
        payload_json=payload,
        status="PENDING",
        retry_count=0,
        next_retry_at=datetime.now(UTC),
    )
    session.add(msg)
    return msg


async def dispatch_pending_notifications(session: AsyncSession, *, limit: int = 100) -> dict[str, Any]:
    """Worker job: deliver pending NotificationOutbox items with capped retry."""
    now = datetime.now(UTC)
    rows = (
        await session.execute(
            select(NotificationOutbox)
            .where(
                NotificationOutbox.status == "PENDING",
                (NotificationOutbox.next_retry_at.is_(None)) | (NotificationOutbox.next_retry_at <= now),
            )
            .order_by(NotificationOutbox.created_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    ).scalars().all()

    sent = 0
    failed = 0
    for msg in rows:
        try:
            if msg.channel == "IN_APP":
                await ws_manager.broadcast_alert(
                    {
                        "type": "WORKFLOW_NOTIFICATION",
                        "id": str(msg.id),
                        "subject": msg.subject,
                        "recipient_user_id": str(msg.recipient_user_id) if msg.recipient_user_id else None,
                        **msg.payload_json,
                    }
                )
            # EMAIL / WEBHOOK: non-blocking local delivery (SMTP disabled by default -> mark SENT cleanly)
            msg.status = "SENT"
            msg.sent_at = datetime.now(UTC)
            msg.last_error = None
            sent += 1
        except Exception as exc:  # pragma: no cover - defensive retry path
            msg.retry_count += 1
            msg.last_error = str(exc)[:500]
            if msg.retry_count >= 5:
                msg.status = "FAILED"
                failed += 1
            else:
                backoff_sec = min(3600, 60 * (2**msg.retry_count))
                msg.next_retry_at = datetime.now(UTC) + timedelta(seconds=backoff_sec)

    await session.commit()
    return {"records_processed": len(rows), "sent": sent, "failed": failed}


# ==============================================================================
# 2. MULTI-LEVEL APPROVAL RULES & ENGINE
# ==============================================================================


def _ser_rule(r: ApprovalRule) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "name": r.name,
        "entity_type": r.entity_type,
        "min_amount_vnd": str(r.min_amount_vnd),
        "max_amount_vnd": str(r.max_amount_vnd) if r.max_amount_vnd is not None else None,
        "required_levels": r.required_levels_json or [],
        "auto_approve_below_min": r.auto_approve_below_min,
        "priority": r.priority,
        "is_active": r.is_active,
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


def _ser_approval_request(req: ApprovalRequest) -> dict[str, Any]:
    return {
        "id": str(req.id),
        "entity_type": req.entity_type,
        "entity_id": str(req.entity_id),
        "entity_code": req.entity_code,
        "rule_id": str(req.rule_id) if req.rule_id else None,
        "current_level": req.current_level,
        "total_levels": req.total_levels,
        "status": req.status,
        "amount_vnd": str(req.amount_vnd),
        "requested_by": str(req.requested_by),
        "requester_name": req.requester.full_name if req.requester else None,
        "summary": req.summary,
        "completed_at": req.completed_at.isoformat() if req.completed_at else None,
        "created_at": req.created_at.isoformat(),
        "steps": [
            {
                "id": str(st.id),
                "step_level": st.step_level,
                "required_role_code": st.required_role_code,
                "status": st.status,
                "decided_by": str(st.decided_by) if st.decided_by else None,
                "decider_name": st.decider.full_name if st.decider else None,
                "decision_note": st.decision_note,
                "decided_at": st.decided_at.isoformat() if st.decided_at else None,
            }
            for st in sorted(req.steps, key=lambda x: x.step_level)
        ],
    }


async def list_approval_rules(session: AsyncSession, *, entity_type: str | None = None) -> list[dict[str, Any]]:
    stmt = select(ApprovalRule)
    if entity_type:
        stmt = stmt.where(ApprovalRule.entity_type == entity_type)
    rows = (
        await session.execute(stmt.order_by(ApprovalRule.entity_type.asc(), ApprovalRule.priority.asc()))
    ).scalars().all()
    return [_ser_rule(r) for r in rows]


async def create_approval_rule(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]
) -> dict[str, Any]:
    levels = data.get("required_levels") or []
    if not levels:
        raise BadRequestException("Quy tắc phê duyệt phải có ít nhất 1 cấp phê duyệt.")
    if data.get("max_amount_vnd") is not None and Decimal(str(data["max_amount_vnd"])) < Decimal(
        str(data.get("min_amount_vnd", 0))
    ):
        raise BadRequestException("max_amount_vnd phải lớn hơn hoặc bằng min_amount_vnd.")
    norm_levels = [
        {"level": idx, "role": str(lv["role"]).upper()}
        for idx, lv in enumerate(sorted(levels, key=lambda x: int(x.get("level", 1))), start=1)
    ]
    rule = ApprovalRule(
        name=data["name"],
        entity_type=data["entity_type"],
        min_amount_vnd=Decimal(str(data.get("min_amount_vnd", "0"))),
        max_amount_vnd=Decimal(str(data["max_amount_vnd"])) if data.get("max_amount_vnd") is not None else None,
        required_levels_json=norm_levels,
        auto_approve_below_min=bool(data.get("auto_approve_below_min", False)),
        priority=int(data.get("priority", 100)),
        is_active=bool(data.get("is_active", True)),
    )
    session.add(rule)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="approval_rules",
        entity_id=rule.id,
        new_values={"name": rule.name, "entity_type": rule.entity_type, "levels": norm_levels},
    )
    await session.commit()
    return _ser_rule(rule)


async def update_approval_rule(
    session: AsyncSession, *, actor: CurrentUser, rule_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    rule = await session.get(ApprovalRule, rule_id)
    if not rule:
        raise NotFoundException("Không tìm thấy quy tắc phê duyệt.")
    if "name" in data and data["name"] is not None:
        rule.name = data["name"]
    if "min_amount_vnd" in data and data["min_amount_vnd"] is not None:
        rule.min_amount_vnd = Decimal(str(data["min_amount_vnd"]))
    if "max_amount_vnd" in data:
        rule.max_amount_vnd = Decimal(str(data["max_amount_vnd"])) if data["max_amount_vnd"] is not None else None
    if rule.max_amount_vnd is not None and rule.max_amount_vnd < rule.min_amount_vnd:
        raise BadRequestException("max_amount_vnd phải lớn hơn hoặc bằng min_amount_vnd.")
    if "required_levels" in data and data["required_levels"] is not None:
        if not data["required_levels"]:
            raise BadRequestException("Quy tắc phê duyệt phải có ít nhất 1 cấp.")
        rule.required_levels_json = [
            {"level": idx, "role": str(lv["role"]).upper()}
            for idx, lv in enumerate(sorted(data["required_levels"], key=lambda x: int(x.get("level", 1))), start=1)
        ]
    if "auto_approve_below_min" in data and data["auto_approve_below_min"] is not None:
        rule.auto_approve_below_min = bool(data["auto_approve_below_min"])
    if "priority" in data and data["priority"] is not None:
        rule.priority = int(data["priority"])
    if "is_active" in data and data["is_active"] is not None:
        rule.is_active = bool(data["is_active"])
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="approval_rules",
        entity_id=rule.id,
        new_values={"is_active": rule.is_active, "priority": rule.priority},
    )
    await session.commit()
    return _ser_rule(rule)


async def initiate_approval_workflow(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    entity_type: str,
    entity_id: uuid.UUID,
    entity_code: str,
    amount_vnd: Decimal,
    summary: str | None = None,
) -> tuple[bool, ApprovalRequest | None]:
    """Create a multi-level ApprovalRequest inside the current transaction (no commit).

    Returns `(auto_approved, approval_request)`.
    """
    rules = (
        await session.execute(
            select(ApprovalRule)
            .where(ApprovalRule.entity_type == entity_type, ApprovalRule.is_active.is_(True))
            .order_by(ApprovalRule.priority.asc(), ApprovalRule.min_amount_vnd.asc())
        )
    ).scalars().all()

    matched_rule: ApprovalRule | None = None
    for r in rules:
        upper_ok = r.max_amount_vnd is None or amount_vnd <= r.max_amount_vnd
        if amount_vnd >= r.min_amount_vnd and upper_ok:
            matched_rule = r
            break

    if matched_rule is None and rules:
        lowest = min(rules, key=lambda x: x.min_amount_vnd)
        if lowest.auto_approve_below_min and amount_vnd < lowest.min_amount_vnd:
            return True, None
        matched_rule = lowest

    levels_cfg = (
        matched_rule.required_levels_json
        if (matched_rule and matched_rule.required_levels_json)
        else [{"level": 1, "role": "WAREHOUSE_MANAGER"}]
    )

    # Supersede any prior stale PENDING request for the same entity
    existing = (
        await session.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.entity_type == entity_type,
                ApprovalRequest.entity_id == entity_id,
                ApprovalRequest.status == "PENDING",
            )
        )
    ).scalars().all()
    for old_req in existing:
        old_req.status = "CANCELLED"
        old_req.completed_at = datetime.now(UTC)

    req = ApprovalRequest(
        entity_type=entity_type,
        entity_id=entity_id,
        entity_code=entity_code,
        rule_id=matched_rule.id if matched_rule else None,
        current_level=1,
        total_levels=len(levels_cfg),
        status="PENDING",
        amount_vnd=amount_vnd,
        requested_by=actor.id,
        summary=summary,
    )
    session.add(req)
    await session.flush()

    for idx, lv in enumerate(sorted(levels_cfg, key=lambda x: int(x.get("level", 1))), start=1):
        session.add(
            ApprovalStep(
                request_id=req.id,
                step_level=idx,
                required_role_code=str(lv.get("role", "WAREHOUSE_MANAGER")).upper(),
                status="PENDING",
            )
        )

    first_role = str(levels_cfg[0].get("role", "WAREHOUSE_MANAGER")).upper()
    enqueue_notification(
        session,
        subject=f"Yêu cầu phê duyệt mới: {entity_code} ({entity_type})",
        payload={
            "approval_request_id": str(req.id),
            "entity_type": entity_type,
            "entity_code": entity_code,
            "amount_vnd": str(amount_vnd),
            "target_role": first_role,
            "level": 1,
            "total_levels": len(levels_cfg),
        },
    )
    await session.flush()
    return False, req


async def _resolve_approval_warehouse_ids(
    session: AsyncSession, entity_type: str, entity_id: uuid.UUID
) -> set[uuid.UUID]:
    if entity_type == "PURCHASE_REQUISITION":
        wid = await session.scalar(
            select(PurchaseRequisition.warehouse_id).where(PurchaseRequisition.id == entity_id)
        )
        return {wid} if wid is not None else set()
    if entity_type == "PURCHASE_ORDER":
        wid = await session.scalar(select(PurchaseOrder.warehouse_id).where(PurchaseOrder.id == entity_id))
        return {wid} if wid is not None else set()
    if entity_type == "OUTBOUND_ORDER":
        wid = await session.scalar(select(OutboundOrder.warehouse_id).where(OutboundOrder.id == entity_id))
        return {wid} if wid is not None else set()
    if entity_type == "INVENTORY_ADJUSTMENT":
        wid = await session.scalar(
            select(InventoryAdjustment.warehouse_id).where(InventoryAdjustment.id == entity_id)
        )
        return {wid} if wid is not None else set()
    if entity_type == "STOCK_TRANSFER":
        row = (
            await session.execute(
                select(StockTransfer.source_warehouse_id, StockTransfer.dest_warehouse_id).where(
                    StockTransfer.id == entity_id
                )
            )
        ).one_or_none()
        if row is None:
            return set()
        return {w for w in row if w is not None}
    if entity_type == "BATCH_RECALL":
        batch_id = await session.scalar(select(BatchRecall.batch_id).where(BatchRecall.id == entity_id))
        target_batch_id = batch_id or entity_id
        stk_whs = set(
            (
                await session.execute(
                    select(InventoryStock.warehouse_id).where(InventoryStock.batch_id == target_batch_id).distinct()
                )
            )
            .scalars()
            .all()
        )
        inb_whs = set(
            (
                await session.execute(
                    select(InboundOrder.warehouse_id)
                    .join(InboundOrderItem, InboundOrderItem.inbound_order_id == InboundOrder.id)
                    .where(InboundOrderItem.batch_id == target_batch_id)
                    .distinct()
                )
            )
            .scalars()
            .all()
        )
        return stk_whs | inb_whs
    return set()


async def _check_approval_warehouse_scope(
    session: AsyncSession, actor: CurrentUser, req: ApprovalRequest
) -> None:
    if actor.has_global_warehouse_scope:
        return
    wh_ids = await _resolve_approval_warehouse_ids(session, req.entity_type, req.entity_id)
    if wh_ids and not (wh_ids & actor.warehouse_ids):
        raise ForbiddenException(
            "Bạn không có quyền truy cập dữ liệu của kho này.",
            code="SCOPE_FORBIDDEN",
        )


async def _batch_approval_warehouse_ids(
    session: AsyncSession, rows: list[ApprovalRequest]
) -> dict[tuple[str, uuid.UUID], set[uuid.UUID]]:
    out: dict[tuple[str, uuid.UUID], set[uuid.UUID]] = {}
    by_type: dict[str, list[uuid.UUID]] = {}
    for r in rows:
        by_type.setdefault(r.entity_type, []).append(r.entity_id)
    if ids := by_type.get("PURCHASE_REQUISITION"):
        for eid, wid in (
            await session.execute(select(PurchaseRequisition.id, PurchaseRequisition.warehouse_id).where(PurchaseRequisition.id.in_(ids)))
        ).all():
            out.setdefault(("PURCHASE_REQUISITION", eid), set()).add(wid)
    if ids := by_type.get("PURCHASE_ORDER"):
        for eid, wid in (
            await session.execute(select(PurchaseOrder.id, PurchaseOrder.warehouse_id).where(PurchaseOrder.id.in_(ids)))
        ).all():
            out.setdefault(("PURCHASE_ORDER", eid), set()).add(wid)
    if ids := by_type.get("OUTBOUND_ORDER"):
        for eid, wid in (
            await session.execute(select(OutboundOrder.id, OutboundOrder.warehouse_id).where(OutboundOrder.id.in_(ids)))
        ).all():
            out.setdefault(("OUTBOUND_ORDER", eid), set()).add(wid)
    if ids := by_type.get("INVENTORY_ADJUSTMENT"):
        for eid, wid in (
            await session.execute(select(InventoryAdjustment.id, InventoryAdjustment.warehouse_id).where(InventoryAdjustment.id.in_(ids)))
        ).all():
            out.setdefault(("INVENTORY_ADJUSTMENT", eid), set()).add(wid)
    if ids := by_type.get("STOCK_TRANSFER"):
        for eid, swid, dwid in (
            await session.execute(
                select(StockTransfer.id, StockTransfer.source_warehouse_id, StockTransfer.dest_warehouse_id).where(
                    StockTransfer.id.in_(ids)
                )
            )
        ).all():
            out[("STOCK_TRANSFER", eid)] = {w for w in (swid, dwid) if w is not None}
    if ids := by_type.get("BATCH_RECALL"):
        recall_map = {
            rid: bid
            for rid, bid in (
                await session.execute(select(BatchRecall.id, BatchRecall.batch_id).where(BatchRecall.id.in_(ids)))
            ).all()
        }
        batch_ids = list({recall_map.get(eid, eid) for eid in ids})
        batch_whs: dict[uuid.UUID, set[uuid.UUID]] = {}
        for bid, wid in (
            await session.execute(
                select(InventoryStock.batch_id, InventoryStock.warehouse_id).where(InventoryStock.batch_id.in_(batch_ids)).distinct()
            )
        ).all():
            batch_whs.setdefault(bid, set()).add(wid)
        for inb_bid, wid in (
            await session.execute(
                select(InboundOrderItem.batch_id, InboundOrder.warehouse_id)
                .join(InboundOrder, InboundOrder.id == InboundOrderItem.inbound_order_id)
                .where(InboundOrderItem.batch_id.in_(batch_ids))
                .distinct()
            )
        ).all():
            if inb_bid is not None:
                batch_whs.setdefault(inb_bid, set()).add(wid)
        for eid in ids:
            tbid = recall_map.get(eid, eid)
            if tbid in batch_whs:
                out[("BATCH_RECALL", eid)] = batch_whs[tbid]
    return out


async def list_pending_approvals(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    status_filter: str = "PENDING",
    include_all: bool = False,
) -> list[dict[str, Any]]:
    stmt = (
        select(ApprovalRequest)
        .options(
            joinedload(ApprovalRequest.requester),
            selectinload(ApprovalRequest.steps).joinedload(ApprovalStep.decider),
        )
        .order_by(ApprovalRequest.created_at.desc())
    )
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(ApprovalRequest.status == status_filter)
    rows = (await session.execute(stmt.limit(100))).scalars().all()

    if not actor.has_global_warehouse_scope and rows:
        wh_map = await _batch_approval_warehouse_ids(session, list(rows))
        rows = [
            r
            for r in rows
            if not wh_map.get((r.entity_type, r.entity_id))
            or bool(wh_map[(r.entity_type, r.entity_id)] & actor.warehouse_ids)
        ]

    if status_filter != "PENDING" or include_all:
        return [_ser_approval_request(r) for r in rows]

    out: list[dict[str, Any]] = []
    for r in rows:
        if r.requested_by == actor.id:
            continue
        if any(s.decided_by == actor.id for s in r.steps):
            continue
        cur_step = next((s for s in r.steps if s.step_level == r.current_level and s.status == "PENDING"), None)
        if not cur_step:
            continue
        can_act = (cur_step.required_role_code in actor.roles) or (
            r.total_levels == 1 and "SUPER_ADMIN" in actor.roles
        )
        if can_act:
            out.append(_ser_approval_request(r))
    return out


async def get_approval_request_detail(
    session: AsyncSession, *, request_id: uuid.UUID, actor: CurrentUser | None = None
) -> dict[str, Any]:
    req = await session.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.id == request_id)
        .options(
            joinedload(ApprovalRequest.requester),
            selectinload(ApprovalRequest.steps).joinedload(ApprovalStep.decider),
        )
    )
    if not req:
        raise NotFoundException("Không tìm thấy yêu cầu phê duyệt.")
    if actor is not None:
        await _check_approval_warehouse_scope(session, actor, req)
    return _ser_approval_request(req)


async def _finalize_approved_entity(
    session: AsyncSession, *, actor: CurrentUser, req: ApprovalRequest
) -> None:
    if req.entity_type == "PURCHASE_REQUISITION":
        pr = await session.scalar(
            select(PurchaseRequisition)
            .where(PurchaseRequisition.id == req.entity_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if pr and pr.status in ("DRAFT", "SUBMITTED"):
            pr.status = "APPROVED"
            pr.approved_by = actor.id
            pr.row_version += 1
    elif req.entity_type == "PURCHASE_ORDER":
        po = await session.scalar(
            select(PurchaseOrder)
            .where(PurchaseOrder.id == req.entity_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if po and po.status == "DRAFT":
            po.status = "APPROVED"
            po.approved_by = actor.id
            po.row_version += 1


async def _finalize_rejected_entity(
    session: AsyncSession, *, req: ApprovalRequest, reason: str
) -> None:
    if req.entity_type == "PURCHASE_REQUISITION":
        pr = await session.scalar(
            select(PurchaseRequisition)
            .where(PurchaseRequisition.id == req.entity_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if pr and pr.status in ("DRAFT", "SUBMITTED"):
            pr.status = "REJECTED"
            pr.notes = f"{pr.notes or ''}\n[Từ chối phê duyệt]: {reason}".strip()
            pr.row_version += 1
    elif req.entity_type == "PURCHASE_ORDER":
        po = await session.scalar(
            select(PurchaseOrder)
            .where(PurchaseOrder.id == req.entity_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if po and po.status == "DRAFT":
            po.status = "CANCELLED"
            po.notes = f"{po.notes or ''}\n[Từ chối phê duyệt]: {reason}".strip()
            po.row_version += 1


async def approve_approval_request(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    request_id: uuid.UUID,
    note: str | None = None,
) -> dict[str, Any]:
    """Approve current step of a multi-level ApprovalRequest; finalize target entity on final level."""
    req = await session.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.id == request_id)
        .options(
            joinedload(ApprovalRequest.requester),
            selectinload(ApprovalRequest.steps).joinedload(ApprovalStep.decider),
        )
        .with_for_update(of=ApprovalRequest)
        .execution_options(populate_existing=True)
    )
    if not req:
        raise NotFoundException("Không tìm thấy yêu cầu phê duyệt.")
    await _check_approval_warehouse_scope(session, actor, req)
    if req.status != "PENDING":
        raise ConflictException(f"Yêu cầu phê duyệt đang ở trạng thái {req.status}, không thể phê duyệt.")
    if req.requested_by == actor.id:
        raise ForbiddenException(
            "Maker-Checker (BR-15): Người tạo yêu cầu không thể tự phê duyệt ở bất kỳ cấp nào.",
            code="MAKER_CHECKER_VIOLATION",
        )
    if any(s.decided_by == actor.id for s in req.steps):
        raise ForbiddenException(
            "Cùng một người phê duyệt không được duyệt nhiều cấp liên tiếp trên cùng một hồ sơ.",
            code="DUPLICATE_LEVEL_APPROVER",
        )

    cur_step = next((s for s in req.steps if s.step_level == req.current_level), None)
    if not cur_step or cur_step.status != "PENDING":
        raise ConflictException("Bước phê duyệt hiện tại không ở trạng thái PENDING.")

    allowed = (cur_step.required_role_code in actor.roles) or (
        req.total_levels == 1 and "SUPER_ADMIN" in actor.roles
    )
    if not allowed:
        raise ForbiddenException(
            f"Bước phê duyệt cấp {cur_step.step_level} yêu cầu vai trò {cur_step.required_role_code}.",
            code="APPROVAL_ROLE_MISMATCH",
        )

    now = datetime.now(UTC)
    cur_step.status = "APPROVED"
    cur_step.decided_by = actor.id
    cur_step.decision_note = note
    cur_step.decided_at = now

    if req.current_level < req.total_levels:
        req.current_level += 1
        nxt_step = next((s for s in req.steps if s.step_level == req.current_level), None)
        enqueue_notification(
            session,
            subject=f"Chờ phê duyệt cấp {req.current_level}/{req.total_levels}: {req.entity_code}",
            payload={
                "approval_request_id": str(req.id),
                "entity_type": req.entity_type,
                "entity_code": req.entity_code,
                "target_role": nxt_step.required_role_code if nxt_step else "SUPER_ADMIN",
                "level": req.current_level,
            },
        )
    else:
        req.status = "APPROVED"
        req.completed_at = now
        await _finalize_approved_entity(session, actor=actor, req=req)
        enqueue_notification(
            session,
            recipient_user_id=req.requested_by,
            subject=f"Đã phê duyệt hoàn tất: {req.entity_code}",
            payload={"approval_request_id": str(req.id), "entity_type": req.entity_type, "entity_code": req.entity_code},
        )

    append_audit_log(
        session,
        actor=actor,
        action="APPROVAL_STEP_APPROVED",
        entity_type="approval_requests",
        entity_id=req.id,
        new_values={
            "entity_type": req.entity_type,
            "entity_code": req.entity_code,
            "step_level": cur_step.step_level,
            "request_status": req.status,
        },
    )
    await session.commit()
    return await get_approval_request_detail(session, request_id=req.id)


async def reject_approval_request(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    request_id: uuid.UUID,
    reason: str,
) -> dict[str, Any]:
    if not reason or not reason.strip():
        raise BadRequestException("Vui lòng nhập lý do từ chối phê duyệt.")

    req = await session.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.id == request_id)
        .options(
            joinedload(ApprovalRequest.requester),
            selectinload(ApprovalRequest.steps).joinedload(ApprovalStep.decider),
        )
        .with_for_update(of=ApprovalRequest)
        .execution_options(populate_existing=True)
    )
    if not req:
        raise NotFoundException("Không tìm thấy yêu cầu phê duyệt.")
    await _check_approval_warehouse_scope(session, actor, req)
    if req.status != "PENDING":
        raise ConflictException(f"Yêu cầu phê duyệt đang ở trạng thái {req.status}.")
    if req.requested_by == actor.id:
        raise ForbiddenException("Người tạo yêu cầu không thể tự từ chối phê duyệt ở bước duyệt.")

    cur_step = next((s for s in req.steps if s.step_level == req.current_level), None)
    if not cur_step:
        raise ConflictException("Không tìm thấy bước phê duyệt hiện tại.")
    allowed = (cur_step.required_role_code in actor.roles) or ("SUPER_ADMIN" in actor.roles)
    if not allowed:
        raise ForbiddenException(f"Cấp {cur_step.step_level} yêu cầu vai trò {cur_step.required_role_code}.")

    now = datetime.now(UTC)
    cur_step.status = "REJECTED"
    cur_step.decided_by = actor.id
    cur_step.decision_note = reason.strip()
    cur_step.decided_at = now
    for st in req.steps:
        if st.step_level > cur_step.step_level and st.status == "PENDING":
            st.status = "SKIPPED"

    req.status = "REJECTED"
    req.completed_at = now
    await _finalize_rejected_entity(session, req=req, reason=reason.strip())
    enqueue_notification(
        session,
        recipient_user_id=req.requested_by,
        subject=f"Yêu cầu bị từ chối: {req.entity_code}",
        payload={
            "approval_request_id": str(req.id),
            "entity_type": req.entity_type,
            "entity_code": req.entity_code,
            "reason": reason.strip(),
        },
    )
    append_audit_log(
        session,
        actor=actor,
        action="APPROVAL_REJECTED",
        entity_type="approval_requests",
        entity_id=req.id,
        new_values={"entity_code": req.entity_code, "reason": reason.strip()},
    )
    await session.commit()
    return await get_approval_request_detail(session, request_id=req.id)


# ==============================================================================
# 3. CENTRALIZED OPERATIONAL EXCEPTIONS QUEUE & DISPOSITIONS
# ==============================================================================


def _ser_exception(e: OperationalException) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "exception_code": e.exception_code,
        "exception_type": e.exception_type,
        "severity": e.severity,
        "warehouse_id": str(e.warehouse_id) if e.warehouse_id else None,
        "warehouse_code": e.warehouse.code if e.warehouse else None,
        "batch_id": str(e.batch_id) if e.batch_id else None,
        "batch_code": e.batch.batch_code if e.batch else None,
        "bin_id": str(e.bin_id) if e.bin_id else None,
        "bin_code": e.bin.code if e.bin else None,
        "reference_type": e.reference_type,
        "reference_id": str(e.reference_id) if e.reference_id else None,
        "affected_qty": str(e.affected_qty),
        "title": e.title,
        "description": e.description,
        "status": e.status,
        "disposition": e.disposition,
        "assigned_to": str(e.assigned_to) if e.assigned_to else None,
        "resolved_by": str(e.resolved_by) if e.resolved_by else None,
        "resolution_notes": e.resolution_notes,
        "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None,
        "created_at": e.created_at.isoformat(),
    }


async def list_exceptions(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    status_filter: str | None = None,
    exception_type: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    stmt = select(OperationalException).options(
        joinedload(OperationalException.warehouse),
        joinedload(OperationalException.batch),
        joinedload(OperationalException.bin),
    )
    if warehouse_id:
        stmt = stmt.where(OperationalException.warehouse_id == warehouse_id)
    elif scoped_warehouse_ids is not None:
        stmt = stmt.where(
            OperationalException.warehouse_id.in_(scoped_warehouse_ids)
            | OperationalException.warehouse_id.is_(None)
        )
    if status_filter:
        stmt = stmt.where(OperationalException.status == status_filter)
    if exception_type:
        stmt = stmt.where(OperationalException.exception_type == exception_type)
    rows = (await session.execute(stmt.order_by(OperationalException.created_at.desc()).limit(limit))).scalars().all()
    return [_ser_exception(e) for e in rows]


async def create_exception(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]
) -> dict[str, Any]:
    effective_wh_id: uuid.UUID | None = data.get("warehouse_id")
    if effective_wh_id is not None:
        enforce_warehouse_scope(actor, effective_wh_id)
    if data.get("bin_id") is not None:
        bn = await session.get(WarehouseBin, data["bin_id"])
        if bn is not None:
            enforce_warehouse_scope(actor, bn.warehouse_id)
            if effective_wh_id is None:
                effective_wh_id = bn.warehouse_id
            elif effective_wh_id != bn.warehouse_id:
                raise BadRequestException("Vị trí Bin không thuộc nhà kho đã chọn.")
    if data.get("batch_id") is not None:
        await enforce_batch_warehouse_scope(session, actor, data["batch_id"])
        if effective_wh_id is None:
            batch_whs = set(
                (
                    await session.execute(
                        select(InventoryStock.warehouse_id)
                        .where(InventoryStock.batch_id == data["batch_id"])
                        .distinct()
                    )
                )
                .scalars()
                .all()
            )
            if len(batch_whs) == 1:
                effective_wh_id = next(iter(batch_whs))
    code = f"EXC-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    exc = OperationalException(
        exception_code=code,
        exception_type=data["exception_type"],
        severity=data.get("severity", "HIGH"),
        warehouse_id=effective_wh_id,
        batch_id=data.get("batch_id"),
        bin_id=data.get("bin_id"),
        reference_type=data.get("reference_type", "MANUAL"),
        reference_id=data.get("reference_id"),
        affected_qty=Decimal(str(data.get("affected_qty", "0"))),
        title=data["title"],
        description=data.get("description"),
        status="OPEN",
        assigned_to=data.get("assigned_to"),
        created_by=actor.id,
    )
    session.add(exc)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="operational_exceptions",
        entity_id=exc.id,
        new_values={"exception_code": code, "type": exc.exception_type, "severity": exc.severity},
    )
    await session.commit()
    loaded = await session.scalar(
        select(OperationalException)
        .where(OperationalException.id == exc.id)
        .options(
            joinedload(OperationalException.warehouse),
            joinedload(OperationalException.batch),
            joinedload(OperationalException.bin),
        )
    )
    assert loaded is not None
    return _ser_exception(loaded)


async def update_exception(
    session: AsyncSession, *, actor: CurrentUser, exception_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    exc = await session.get(OperationalException, exception_id)
    if not exc:
        raise NotFoundException("Không tìm thấy ngoại lệ vận hành.")
    if exc.warehouse_id is not None:
        enforce_warehouse_scope(actor, exc.warehouse_id)
    else:
        if exc.bin_id is not None:
            bn = await session.get(WarehouseBin, exc.bin_id)
            if bn is not None:
                enforce_warehouse_scope(actor, bn.warehouse_id)
        if exc.batch_id is not None:
            await enforce_batch_warehouse_scope(session, actor, exc.batch_id)
    for k in ("status", "severity", "assigned_to", "description"):
        if k in data and data[k] is not None:
            setattr(exc, k, data[k])
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="operational_exceptions",
        entity_id=exc.id,
        new_values={"status": exc.status, "severity": exc.severity},
    )
    await session.commit()
    loaded = await session.scalar(
        select(OperationalException)
        .where(OperationalException.id == exc.id)
        .options(
            joinedload(OperationalException.warehouse),
            joinedload(OperationalException.batch),
            joinedload(OperationalException.bin),
        )
    )
    assert loaded is not None
    return _ser_exception(loaded)


async def resolve_exception(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    exception_id: uuid.UUID,
    disposition: str,
    resolution_notes: str | None = None,
) -> dict[str, Any]:
    """Resolve an OperationalException and execute stock-conserving disposition accounting."""
    exc = await session.scalar(
        select(OperationalException)
        .where(OperationalException.id == exception_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not exc:
        raise NotFoundException("Không tìm thấy ngoại lệ vận hành.")
    if exc.warehouse_id is not None:
        enforce_warehouse_scope(actor, exc.warehouse_id)
    else:
        if exc.bin_id is not None:
            bn = await session.get(WarehouseBin, exc.bin_id)
            if bn is not None:
                enforce_warehouse_scope(actor, bn.warehouse_id)
        if exc.batch_id is not None:
            await enforce_batch_warehouse_scope(session, actor, exc.batch_id)
    if exc.status in ("RESOLVED", "CLOSED"):
        raise ConflictException(f"Ngoại lệ {exc.exception_code} đã được đóng ({exc.status}).")

    valid_dispositions = {"REALLOCATE", "SCRAP", "RETURN_TO_VENDOR", "REWORK", "WRITE_OFF", "RECOUNT"}
    if disposition not in valid_dispositions:
        raise BadRequestException(f"Phương án xử lý không hợp lệ: {disposition}.")

    adjustment_code: str | None = None
    if disposition in ("SCRAP", "RETURN_TO_VENDOR", "WRITE_OFF") and exc.batch_id and exc.bin_id and exc.affected_qty > 0:
        locked = await lock_stocks_canonical(session, [(exc.bin_id, exc.batch_id)])
        stk = locked.get((exc.bin_id, exc.batch_id))
        if not stk or stk.qty_on_hand < exc.affected_qty:
            raise ConflictException(
                "Tồn kho thực tế tại vị trí không đủ để thực thi hủy/trả hàng nhà cung cấp."
            )
        enforce_warehouse_scope(actor, stk.warehouse_id)
        deduct = exc.affected_qty
        # Reduce quarantined first if present, keeping qty_reserved intact
        if stk.qty_on_hand - stk.qty_reserved < deduct:
            raise ConflictException("Không thể hủy tồn kho đang được giữ chỗ (qty_reserved) cho đơn xuất.")
        before_qty = stk.qty_on_hand
        stk.qty_on_hand -= deduct
        if stk.qty_quarantined > 0:
            stk.qty_quarantined = max(Decimal("0"), stk.qty_quarantined - deduct)
        stk.last_movement_at = datetime.now(UTC)

        # Create approved InventoryAdjustment so BC03 stock conservation stays strictly balanced!
        adjustment_code = f"ADJ-EXC-{uuid.uuid4().hex[:6].upper()}"
        adj_type = "DAMAGE" if disposition == "SCRAP" else "LOSS" if disposition == "WRITE_OFF" else "CORRECTION"
        session.add(
            InventoryAdjustment(
                adjustment_code=adjustment_code,
                warehouse_id=stk.warehouse_id,
                bin_id=stk.bin_id,
                product_id=stk.product_id,
                batch_id=stk.batch_id,
                adjustment_type=adj_type,
                system_qty=before_qty,
                counted_qty=stk.qty_on_hand,
                delta_qty=-deduct,
                reason=f"Xử lý ngoại lệ {exc.exception_code} ({disposition}): {resolution_notes or ''}",
                status="APPROVED",
                requested_by=exc.created_by or actor.id,
                approved_by=actor.id,
                approved_at=datetime.now(UTC),
            )
        )
        session.add(
            BatchEvent(
                batch_id=stk.batch_id,
                event_type="RETURNED" if disposition == "RETURN_TO_VENDOR" else "ADJUSTED",
                from_bin_id=stk.bin_id,
                to_bin_id=None,
                quantity_delta=-deduct,
                reference_type="OPERATIONAL_EXCEPTION",
                reference_id=exc.id,
                actor_id=actor.id,
                event_metadata={
                    "exception_code": exc.exception_code,
                    "disposition": disposition,
                    "adjustment_code": adjustment_code,
                },
            )
        )

    exc.disposition = disposition
    exc.status = "RESOLVED"
    exc.resolved_by = actor.id
    exc.resolution_notes = resolution_notes
    exc.resolved_at = datetime.now(UTC)

    append_audit_log(
        session,
        actor=actor,
        action="EXCEPTION_RESOLVED",
        entity_type="operational_exceptions",
        entity_id=exc.id,
        new_values={
            "exception_code": exc.exception_code,
            "disposition": disposition,
            "adjustment_code": adjustment_code,
        },
    )
    await session.commit()
    loaded = await session.scalar(
        select(OperationalException)
        .where(OperationalException.id == exc.id)
        .options(
            joinedload(OperationalException.warehouse),
            joinedload(OperationalException.batch),
            joinedload(OperationalException.bin),
        )
    )
    assert loaded is not None
    res = _ser_exception(loaded)
    res["adjustment_code"] = adjustment_code
    return res


# ==============================================================================
# 4. SLA POLICIES, EVALUATION & ESCALATIONS
# ==============================================================================


def _ser_sla_policy(p: SlaPolicy) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "name": p.name,
        "entity_type": p.entity_type,
        "trigger_status": p.trigger_status,
        "target_minutes": p.target_minutes,
        "warning_minutes": p.warning_minutes,
        "escalation_chain": p.escalation_chain_json or [],
        "is_active": p.is_active,
        "created_at": p.created_at.isoformat(),
    }


async def list_sla_policies(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (await session.execute(select(SlaPolicy).order_by(SlaPolicy.entity_type.asc()))).scalars().all()
    return [_ser_sla_policy(p) for p in rows]


async def create_sla_policy(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]
) -> dict[str, Any]:
    if int(data["warning_minutes"]) > int(data["target_minutes"]):
        raise BadRequestException("warning_minutes phải nhỏ hơn hoặc bằng target_minutes.")
    existing = await session.scalar(
        select(SlaPolicy).where(
            SlaPolicy.entity_type == data["entity_type"],
            SlaPolicy.trigger_status == data["trigger_status"],
        )
    )
    if existing:
        raise ConflictException("Chính sách SLA cho loại nghiệp vụ và trạng thái này đã tồn tại.")
    p = SlaPolicy(
        name=data["name"],
        entity_type=data["entity_type"],
        trigger_status=data["trigger_status"],
        target_minutes=int(data["target_minutes"]),
        warning_minutes=int(data["warning_minutes"]),
        escalation_chain_json=data.get("escalation_chain") or [],
        is_active=bool(data.get("is_active", True)),
    )
    session.add(p)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="sla_policies",
        entity_id=p.id,
        new_values={"name": p.name, "entity_type": p.entity_type, "target_minutes": p.target_minutes},
    )
    await session.commit()
    return _ser_sla_policy(p)


async def update_sla_policy(
    session: AsyncSession, *, actor: CurrentUser, policy_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    p = await session.get(SlaPolicy, policy_id)
    if not p:
        raise NotFoundException("Không tìm thấy chính sách SLA.")
    for k in ("name", "target_minutes", "warning_minutes", "is_active"):
        if k in data and data[k] is not None:
            setattr(p, k, data[k])
    if "escalation_chain" in data and data["escalation_chain"] is not None:
        p.escalation_chain_json = data["escalation_chain"]
    if p.warning_minutes > p.target_minutes:
        raise BadRequestException("warning_minutes phải nhỏ hơn hoặc bằng target_minutes.")
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="sla_policies",
        entity_id=p.id,
        new_values={"target_minutes": p.target_minutes, "warning_minutes": p.warning_minutes, "is_active": p.is_active},
    )
    await session.commit()
    return _ser_sla_policy(p)


async def evaluate_sla_instances(session: AsyncSession, *, as_of: datetime | None = None) -> dict[str, Any]:
    """Scan live operational queues against active SlaPolicies, updating ON_TRACK/AT_RISK/BREACHED/MET + escalations."""
    # Prevent concurrent /sla/dashboard requests & worker from racing on SlaInstance/Alert upserts
    await session.execute(text("SELECT pg_advisory_xact_lock(72009131)"))
    now = as_of or datetime.now(UTC)
    policies = (
        await session.execute(select(SlaPolicy).where(SlaPolicy.is_active.is_(True)))
    ).scalars().all()

    checked = 0
    breached_cnt = 0
    at_risk_cnt = 0
    escalated_cnt = 0

    for pol in policies:
        # Collect active entities matching this policy: (entity_id, entity_code, warehouse_id, started_at)
        active_entities: list[tuple[uuid.UUID, str, uuid.UUID | None, datetime]] = []
        if pol.entity_type == "INBOUND_PUTAWAY":
            inb_rows = (
                await session.execute(
                    select(InboundOrder).where(InboundOrder.status == pol.trigger_status)
                )
            ).scalars().all()
            for o in inb_rows:
                active_entities.append((o.id, o.order_code, o.warehouse_id, o.received_at or o.updated_at or o.created_at))
        elif pol.entity_type == "QC_INSPECTION":
            qc_batches = (
                await session.execute(select(Batch).where(Batch.status == "PENDING_QC"))
            ).scalars().all()
            for b in qc_batches:
                active_entities.append((b.id, b.batch_code, None, b.received_at or b.created_at))
        elif pol.entity_type == "OUTBOUND_DISPATCH":
            out_rows = (
                await session.execute(
                    select(OutboundOrder).where(OutboundOrder.status == pol.trigger_status)
                )
            ).scalars().all()
            for oo in out_rows:
                active_entities.append((oo.id, oo.order_code, oo.warehouse_id, oo.updated_at or oo.created_at))
        elif pol.entity_type == "RECALL_CONTAINMENT":
            rec_rows = (
                await session.execute(
                    select(BatchRecall).where(BatchRecall.status == pol.trigger_status)
                )
            ).scalars().all()
            for rc in rec_rows:
                active_entities.append((rc.id, rc.recall_code, None, rc.initiated_at))
        elif pol.entity_type == "APPROVAL_REQUEST":
            apr_rows = (
                await session.execute(
                    select(ApprovalRequest).where(ApprovalRequest.status == "PENDING")
                )
            ).scalars().all()
            for ar in apr_rows:
                active_entities.append((ar.id, ar.entity_code, None, ar.created_at))

        active_ids = {eid for eid, _, _, _ in active_entities}

        existing_rows = (
            await session.execute(select(SlaInstance).where(SlaInstance.policy_id == pol.id))
        ).scalars().all()
        existing_map = {inst.entity_id: inst for inst in existing_rows}

        # Close completed instances as MET (if not already completed)
        for eid, inst in existing_map.items():
            if eid not in active_ids and inst.completed_at is None:
                inst.completed_at = now
                if inst.status != "BREACHED":
                    inst.status = "MET"

        # Upsert & evaluate active instances
        chain = sorted(pol.escalation_chain_json or [], key=lambda x: int(x.get("after_minutes", 0)))
        for eid, ecode, wh_id, started_at in active_entities:
            checked += 1
            inst_opt = existing_map.get(eid)
            warn_at = started_at + timedelta(minutes=pol.warning_minutes)
            due_at = started_at + timedelta(minutes=pol.target_minutes)
            if inst_opt is None:
                inst_obj = SlaInstance(
                    policy_id=pol.id,
                    entity_type=pol.entity_type,
                    entity_id=eid,
                    entity_code=ecode,
                    warehouse_id=wh_id,
                    started_at=started_at,
                    warning_at=warn_at,
                    due_at=due_at,
                    status="ON_TRACK",
                    escalation_level=0,
                )
                session.add(inst_obj)
            else:
                inst_obj = inst_opt
                inst_obj.warning_at = warn_at
                inst_obj.due_at = due_at
                inst_obj.completed_at = None

            if now >= due_at:
                inst_obj.status = "BREACHED"
                breached_cnt += 1
            elif now >= warn_at:
                inst_obj.status = "AT_RISK"
                at_risk_cnt += 1
            else:
                inst_obj.status = "ON_TRACK"

            elapsed_min = max(0.0, (now - started_at).total_seconds() / 60.0)
            target_level = 0
            target_role: str | None = None
            for idx, step in enumerate(chain, start=1):
                if elapsed_min >= float(step.get("after_minutes", pol.target_minutes)):
                    target_level = idx
                    target_role = str(step.get("target_role", "WAREHOUSE_MANAGER"))

            if target_level > inst_obj.escalation_level:
                inst_obj.escalation_level = target_level
                inst_obj.last_escalated_at = now
                escalated_cnt += 1
                await upsert_active_alert(
                    session,
                    alert_code=f"ALT-SLA-{eid.hex[:8].upper()}",
                    alert_type="OVERDUE_ORDER",
                    severity="CRITICAL" if inst_obj.status == "BREACHED" else "HIGH",
                    title=f"SLA Leo thang Cấp {target_level}: {pol.name} ({ecode})",
                    message=(
                        f"Hồ sơ {ecode} ({pol.entity_type}) đã quá {round(elapsed_min)} phút "
                        f"(mục tiêu {pol.target_minutes} phút). Chuyển cấp tới {target_role}."
                    ),
                    warehouse_id=wh_id,
                    batch_id=eid if pol.entity_type == "QC_INSPECTION" else None,
                    target_role_code=target_role,
                )
                enqueue_notification(
                    session,
                    subject=f"[SLA Cấp {target_level}] {pol.name} — {ecode}",
                    payload={
                        "entity_type": pol.entity_type,
                        "entity_code": ecode,
                        "status": inst_obj.status,
                        "escalation_level": target_level,
                        "target_role": target_role,
                    },
                )

    await session.commit()
    return {
        "records_processed": checked,
        "at_risk": at_risk_cnt,
        "breached": breached_cnt,
        "escalations_triggered": escalated_cnt,
    }


async def get_sla_dashboard(
    session: AsyncSession,
    *,
    warehouse_id: uuid.UUID | None = None,
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
    refresh: bool = True,
) -> dict[str, Any]:
    if refresh:
        await evaluate_sla_instances(session)

    stmt = select(SlaInstance).options(joinedload(SlaInstance.policy), joinedload(SlaInstance.warehouse))
    if warehouse_id:
        stmt = stmt.where(
            (SlaInstance.warehouse_id == warehouse_id) | (SlaInstance.warehouse_id.is_(None))
        )
    elif scoped_warehouse_ids is not None:
        stmt = stmt.where(
            SlaInstance.warehouse_id.in_(scoped_warehouse_ids) | SlaInstance.warehouse_id.is_(None)
        )
    rows = (await session.execute(stmt.order_by(SlaInstance.due_at.asc()))).scalars().all()

    counts = {"ON_TRACK": 0, "AT_RISK": 0, "BREACHED": 0, "MET": 0}
    by_type: dict[str, dict[str, int]] = {}
    items: list[dict[str, Any]] = []
    now = datetime.now(UTC)

    for inst in rows:
        counts[inst.status] = counts.get(inst.status, 0) + 1
        bucket = by_type.setdefault(inst.entity_type, {"ON_TRACK": 0, "AT_RISK": 0, "BREACHED": 0, "MET": 0})
        bucket[inst.status] = bucket.get(inst.status, 0) + 1
        if inst.completed_at is None or inst.status in ("AT_RISK", "BREACHED"):
            items.append(
                {
                    "id": str(inst.id),
                    "policy_name": inst.policy.name if inst.policy else inst.entity_type,
                    "entity_type": inst.entity_type,
                    "entity_id": str(inst.entity_id),
                    "entity_code": inst.entity_code,
                    "warehouse_code": inst.warehouse.code if inst.warehouse else None,
                    "status": inst.status,
                    "escalation_level": inst.escalation_level,
                    "started_at": inst.started_at.isoformat(),
                    "due_at": inst.due_at.isoformat(),
                    "remaining_minutes": round((inst.due_at - now).total_seconds() / 60.0, 1),
                }
            )

    total_tracked = sum(counts.values())
    compliant = counts["ON_TRACK"] + counts["MET"]
    compliance_pct = round((compliant / total_tracked) * 100.0, 2) if total_tracked > 0 else 100.0

    return {
        "summary": {
            "total_tracked": total_tracked,
            "on_track": counts["ON_TRACK"],
            "at_risk": counts["AT_RISK"],
            "breached": counts["BREACHED"],
            "met": counts["MET"],
            "compliance_pct": compliance_pct,
        },
        "by_entity_type": by_type,
        "active_items": items[:100],
    }


# ==============================================================================
# 5. CRON-BASED SCHEDULED REPORTS (XLSX / PDF)
# ==============================================================================


def _ser_scheduled_report(sr: ScheduledReport) -> dict[str, Any]:
    return {
        "id": str(sr.id),
        "name": sr.name,
        "report_type": sr.report_type,
        "format": sr.format,
        "filters": sr.filters_json or {},
        "cron_expression": sr.cron_expression,
        "recipient_emails": sr.recipient_emails_json or [],
        "is_active": sr.is_active,
        "last_run_at": sr.last_run_at.isoformat() if sr.last_run_at else None,
        "next_run_at": sr.next_run_at.isoformat() if sr.next_run_at else None,
        "created_at": sr.created_at.isoformat(),
    }


def _ser_report_run(run: ScheduledReportRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "scheduled_report_id": str(run.scheduled_report_id),
        "status": run.status,
        "file_name": run.file_name,
        "row_count": run.row_count,
        "file_size_bytes": run.file_size_bytes,
        "error_message": run.error_message,
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


def _parse_filter_warehouse_ids(filters: dict[str, Any] | None) -> set[uuid.UUID] | None:
    if not filters:
        return None
    wh_ids: set[uuid.UUID] = set()
    raw_single = filters.get("warehouse_id")
    if raw_single:
        try:
            wh_ids.add(uuid.UUID(str(raw_single)))
        except ValueError as exc:
            raise BadRequestException("filters.warehouse_id không hợp lệ.") from exc
    raw_many = filters.get("warehouse_ids")
    if isinstance(raw_many, list) and raw_many:
        for item in raw_many:
            try:
                wh_ids.add(uuid.UUID(str(item)))
            except ValueError as exc:
                raise BadRequestException("filters.warehouse_ids chứa UUID không hợp lệ.") from exc
    return wh_ids or None


def _enforce_scheduled_report_actor_scope(actor: CurrentUser, filters: dict[str, Any] | None) -> None:
    if actor.has_global_warehouse_scope:
        return
    target_whs = _parse_filter_warehouse_ids(filters)
    if not target_whs:
        raise ForbiddenException(
            "Tài khoản bị giới hạn phạm vi kho không thể truy cập báo cáo toàn hệ thống.",
            code="SCOPE_FORBIDDEN",
        )
    for wid in target_whs:
        enforce_warehouse_scope(actor, wid)


async def list_scheduled_reports(
    session: AsyncSession, *, actor: CurrentUser | None = None
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(select(ScheduledReport).order_by(ScheduledReport.created_at.desc()))
    ).scalars().all()
    if actor is not None and not actor.has_global_warehouse_scope:
        filtered: list[ScheduledReport] = []
        for r in rows:
            try:
                target_whs = _parse_filter_warehouse_ids(r.filters_json)
            except BadRequestException:
                continue
            if target_whs and target_whs.issubset(actor.warehouse_ids):
                filtered.append(r)
        rows = filtered
    return [_ser_scheduled_report(r) for r in rows]


async def create_scheduled_report(
    session: AsyncSession, *, actor: CurrentUser, data: dict[str, Any]
) -> dict[str, Any]:
    filters = dict(data.get("filters") or {})
    if filters.get("warehouse_id") or filters.get("warehouse_ids"):
        _enforce_scheduled_report_actor_scope(actor, filters)
    elif not actor.has_global_warehouse_scope:
        if not actor.warehouse_ids:
            raise ForbiddenException("Bạn không có quyền truy cập dữ liệu của kho nào.", code="SCOPE_FORBIDDEN")
        if len(actor.warehouse_ids) == 1:
            filters["warehouse_id"] = str(next(iter(actor.warehouse_ids)))
        else:
            filters["warehouse_ids"] = sorted(str(w) for w in actor.warehouse_ids)
    now = datetime.now(UTC)
    cron_expr = data.get("cron_expression", "0 7 * * 1")
    sr = ScheduledReport(
        name=data["name"],
        report_type=data["report_type"],
        format=data.get("format", "xlsx"),
        filters_json=filters,
        cron_expression=cron_expr,
        recipient_emails_json=data.get("recipient_emails") or [],
        is_active=bool(data.get("is_active", True)),
        next_run_at=_next_cron_approx(cron_expr, now),
        created_by=actor.id,
    )
    session.add(sr)
    await session.flush()
    append_audit_log(
        session,
        actor=actor,
        action="CREATE",
        entity_type="scheduled_reports",
        entity_id=sr.id,
        new_values={"name": sr.name, "report_type": sr.report_type, "format": sr.format},
    )
    await session.commit()
    return _ser_scheduled_report(sr)


async def update_scheduled_report(
    session: AsyncSession, *, actor: CurrentUser, report_id: uuid.UUID, data: dict[str, Any]
) -> dict[str, Any]:
    sr = await session.get(ScheduledReport, report_id)
    if not sr:
        raise NotFoundException("Không tìm thấy cấu hình báo cáo định kỳ.")
    _enforce_scheduled_report_actor_scope(actor, sr.filters_json)
    for k in ("name", "format", "cron_expression", "is_active"):
        if k in data and data[k] is not None:
            setattr(sr, k, data[k])
    if "filters" in data and data["filters"] is not None:
        new_filters = dict(data["filters"])
        if new_filters.get("warehouse_id") or new_filters.get("warehouse_ids"):
            _enforce_scheduled_report_actor_scope(actor, new_filters)
        elif not actor.has_global_warehouse_scope:
            if not actor.warehouse_ids:
                raise ForbiddenException("Bạn không có quyền truy cập dữ liệu của kho nào.", code="SCOPE_FORBIDDEN")
            if len(actor.warehouse_ids) == 1:
                new_filters["warehouse_id"] = str(next(iter(actor.warehouse_ids)))
            else:
                new_filters["warehouse_ids"] = sorted(str(w) for w in actor.warehouse_ids)
        sr.filters_json = new_filters
    if "recipient_emails" in data and data["recipient_emails"] is not None:
        sr.recipient_emails_json = data["recipient_emails"]
    sr.next_run_at = _next_cron_approx(sr.cron_expression, datetime.now(UTC))
    append_audit_log(
        session,
        actor=actor,
        action="UPDATE",
        entity_type="scheduled_reports",
        entity_id=sr.id,
        new_values={"is_active": sr.is_active, "cron_expression": sr.cron_expression},
    )
    await session.commit()
    return _ser_scheduled_report(sr)


async def delete_scheduled_report(
    session: AsyncSession, *, actor: CurrentUser, report_id: uuid.UUID
) -> dict[str, Any]:
    sr = await session.get(ScheduledReport, report_id)
    if not sr:
        raise NotFoundException("Không tìm thấy cấu hình báo cáo định kỳ.")
    _enforce_scheduled_report_actor_scope(actor, sr.filters_json)
    name = sr.name
    await session.delete(sr)
    append_audit_log(
        session,
        actor=actor,
        action="DELETE",
        entity_type="scheduled_reports",
        entity_id=report_id,
        old_values={"name": name},
    )
    await session.commit()
    return {"id": str(report_id), "deleted": True}


async def list_scheduled_report_runs(
    session: AsyncSession, *, report_id: uuid.UUID, actor: CurrentUser | None = None, limit: int = 30
) -> list[dict[str, Any]]:
    sr = await session.get(ScheduledReport, report_id)
    if not sr:
        raise NotFoundException("Không tìm thấy cấu hình báo cáo định kỳ.")
    if actor is not None:
        _enforce_scheduled_report_actor_scope(actor, sr.filters_json)
    rows = (
        await session.execute(
            select(ScheduledReportRun)
            .where(ScheduledReportRun.scheduled_report_id == report_id)
            .order_by(ScheduledReportRun.started_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [_ser_report_run(r) for r in rows]


async def _build_report_dataset(
    session: AsyncSession,
    *,
    report_type: str,
    filters: dict[str, Any],
    scoped_warehouse_ids: set[uuid.UUID] | None = None,
) -> tuple[str, list[str], list[list[Any]]]:
    filter_whs = _parse_filter_warehouse_ids(filters)
    if scoped_warehouse_ids is not None:
        effective_wh_ids: set[uuid.UUID] | None = (
            (filter_whs & scoped_warehouse_ids) if filter_whs is not None else set(scoped_warehouse_ids)
        )
    else:
        effective_wh_ids = filter_whs

    if report_type == "BC01_INVENTORY_SUMMARY":
        stmt = (
            select(
                Warehouse.code,
                Product.sku,
                Product.name,
                func.coalesce(func.sum(InventoryStock.qty_on_hand), 0),
                func.coalesce(func.sum(InventoryStock.qty_reserved), 0),
                func.coalesce(func.sum(InventoryStock.qty_quarantined), 0),
            )
            .join(Warehouse, Warehouse.id == InventoryStock.warehouse_id)
            .join(Product, Product.id == InventoryStock.product_id)
            .group_by(Warehouse.code, Product.sku, Product.name)
            .order_by(Warehouse.code.asc(), Product.sku.asc())
        )
        if effective_wh_ids is not None:
            stmt = stmt.where(InventoryStock.warehouse_id.in_(effective_wh_ids))
        rows_db = (await session.execute(stmt)).all()
        return (
            "BC01 - Tổng hợp Tồn kho",
            ["Kho", "SKU", "Tên sản phẩm", "Tồn thực tế", "Đang giữ chỗ", "Cách ly", "Khả dụng"],
            [
                [w, s, n, str(oh), str(rs), str(qr), str(Decimal(oh) - Decimal(rs) - Decimal(qr))]
                for w, s, n, oh, rs, qr in rows_db
            ],
        )

    if report_type == "BC02_EXPIRY_RISK":
        today = date.today()
        stmt_b = (
            select(Batch.batch_code, Product.sku, Batch.status, Batch.expiry_date, func.sum(InventoryStock.qty_on_hand))
            .join(Product, Product.id == Batch.product_id)
            .join(InventoryStock, InventoryStock.batch_id == Batch.id)
            .where(InventoryStock.qty_on_hand > 0, Batch.expiry_date.is_not(None))
            .group_by(Batch.batch_code, Product.sku, Batch.status, Batch.expiry_date)
            .order_by(Batch.expiry_date.asc())
        )
        if effective_wh_ids is not None:
            stmt_b = stmt_b.where(InventoryStock.warehouse_id.in_(effective_wh_ids))
        rows_b = (await session.execute(stmt_b)).all()
        return (
            "BC02 - Rủi ro Hạn sử dụng (FEFO)",
            ["Mã Lô", "SKU", "Trạng thái", "Hạn sử dụng", "Còn lại (ngày)", "Tồn kho"],
            [
                [bc, sku, st, exp.isoformat() if exp else "", (exp - today).days if exp else "", str(qty)]
                for bc, sku, st, exp, qty in rows_b
            ],
        )

    if report_type == "BC03_MOVEMENT_LEDGER":
        ev_stmt = (
            select(
                BatchEvent.sequence_no,
                Batch.batch_code,
                BatchEvent.event_type,
                BatchEvent.quantity_delta,
                BatchEvent.reference_type,
                BatchEvent.occurred_at,
            )
            .join(Batch, Batch.id == BatchEvent.batch_id)
        )
        if effective_wh_ids is not None:
            wh_bins_sub = select(WarehouseBin.id).where(WarehouseBin.warehouse_id.in_(effective_wh_ids))
            wh_batches_sub = select(InventoryStock.batch_id).where(InventoryStock.warehouse_id.in_(effective_wh_ids))
            ev_stmt = ev_stmt.where(
                BatchEvent.from_bin_id.in_(wh_bins_sub)
                | BatchEvent.to_bin_id.in_(wh_bins_sub)
                | (
                    BatchEvent.from_bin_id.is_(None)
                    & BatchEvent.to_bin_id.is_(None)
                    & BatchEvent.batch_id.in_(wh_batches_sub)
                )
            )
        ev_rows = (await session.execute(ev_stmt.order_by(BatchEvent.sequence_no.desc()).limit(500))).all()
        return (
            "BC03 - Sổ cái Biến động Tồn kho",
            ["STT", "Mã Lô", "Sự kiện", "Biến động SL", "Chứng từ", "Thời điểm"],
            [[seq, bc, et, str(qd), rt, dt.isoformat()] for seq, bc, et, qd, rt, dt in ev_rows],
        )

    if report_type == "BC04_SUPPLIER_PERFORMANCE":
        sup_stmt = select(Supplier).order_by(Supplier.code.asc())
        if effective_wh_ids is not None:
            sup_stmt = sup_stmt.where(
                Supplier.id.in_(select(InboundOrder.supplier_id).where(InboundOrder.warehouse_id.in_(effective_wh_ids)))
                | Supplier.id.in_(select(PurchaseOrder.supplier_id).where(PurchaseOrder.warehouse_id.in_(effective_wh_ids)))
            )
        sup_rows = (await session.execute(sup_stmt)).scalars().all()
        return (
            "BC04 - Hiệu suất Nhà cung cấp",
            ["Mã NCC", "Tên NCC", "Người liên hệ", "Đánh giá", "Trạng thái"],
            [
                [s.code, s.name, s.contact_name or "", str(s.rating), "ACTIVE" if s.is_active else "INACTIVE"]
                for s in sup_rows
            ],
        )

    if report_type == "BC05_SPACE_UTILIZATION":
        sp_stmt = (
            select(
                Warehouse.code,
                WarehouseZone.code,
                func.count(WarehouseBin.id),
            )
            .select_from(WarehouseBin)
            .join(Warehouse, Warehouse.id == WarehouseBin.warehouse_id)
            .join(WarehouseLevel, WarehouseLevel.id == WarehouseBin.level_id)
            .join(WarehouseRack, WarehouseRack.id == WarehouseLevel.rack_id)
            .join(WarehouseZone, WarehouseZone.id == WarehouseRack.zone_id)
            .group_by(Warehouse.code, WarehouseZone.code)
            .order_by(Warehouse.code.asc(), WarehouseZone.code.asc())
        )
        if effective_wh_ids is not None:
            sp_stmt = sp_stmt.where(WarehouseBin.warehouse_id.in_(effective_wh_ids))
        sp_rows = (await session.execute(sp_stmt)).all()
        return (
            "BC05 - Mức sử dụng Không gian Kho",
            ["Kho", "Zone", "Tổng số Bin"],
            [[w, z, cnt] for w, z, cnt in sp_rows],
        )

    # BC06_RECALL_TRACEABILITY
    rc_stmt = select(BatchRecall, Batch.batch_code).join(Batch, Batch.id == BatchRecall.batch_id)
    if effective_wh_ids is not None:
        rc_stmt = rc_stmt.where(
            BatchRecall.batch_id.in_(
                select(InventoryStock.batch_id).where(InventoryStock.warehouse_id.in_(effective_wh_ids))
            )
        )
    rc_rows = (await session.execute(rc_stmt.order_by(BatchRecall.initiated_at.desc()).limit(200))).all()
    return (
        "BC06 - Truy xuất & Thu hồi Lô",
        ["Mã Thu hồi", "Mã Lô", "Mức độ", "Trạng thái", "Lý do"],
        [[r.recall_code, bc, r.severity, r.status, r.reason] for r, bc in rc_rows],
    )


async def run_scheduled_report_now(
    session: AsyncSession,
    *,
    report_id: uuid.UUID,
    actor: CurrentUser | None = None,
) -> dict[str, Any]:
    """Execute a ScheduledReport immediately, persisting the generated XLSX/PDF archive file."""
    sr = await session.get(ScheduledReport, report_id)
    if not sr:
        raise NotFoundException("Không tìm thấy cấu hình báo cáo định kỳ.")
    if actor is not None:
        _enforce_scheduled_report_actor_scope(actor, sr.filters_json)

    scoped_wh_ids = None if (actor is None or actor.has_global_warehouse_scope) else set(actor.warehouse_ids)
    run = ScheduledReportRun(scheduled_report_id=sr.id, status="RUNNING")
    session.add(run)
    await session.flush()

    try:
        title, headers, rows = await _build_report_dataset(
            session,
            report_type=sr.report_type,
            filters=sr.filters_json or {},
            scoped_warehouse_ids=scoped_wh_ids,
        )
        if sr.format == "pdf":
            raw_bytes = await asyncio.to_thread(export_rows_to_pdf, title, headers, rows)
            ext = "pdf"
        else:
            raw_bytes = await asyncio.to_thread(export_rows_to_xlsx, title, headers, rows)
            ext = "xlsx"

        ts_label = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        fname = f"{sr.report_type}_{ts_label}_{run.id.hex[:6]}.{ext}"
        fpath = _reports_archive_dir() / fname
        await asyncio.to_thread(fpath.write_bytes, raw_bytes)

        now = datetime.now(UTC)
        run.status = "SUCCESS"
        run.file_name = fname
        run.file_path = str(fpath)
        run.row_count = len(rows)
        run.file_size_bytes = len(raw_bytes)
        run.finished_at = now
        sr.last_run_at = now
        sr.next_run_at = _next_cron_approx(sr.cron_expression, now)

        for email in sr.recipient_emails_json or []:
            enqueue_notification(
                session,
                channel="EMAIL",
                recipient_address=str(email),
                subject=f"[SmartWMS Báo cáo định kỳ] {sr.name}",
                payload={
                    "scheduled_report_id": str(sr.id),
                    "run_id": str(run.id),
                    "file_name": fname,
                    "row_count": len(rows),
                },
            )
    except Exception as exc:
        run.status = "FAILED"
        run.error_message = str(exc)[:500]
        run.finished_at = datetime.now(UTC)

    if actor:
        append_audit_log(
            session,
            actor=actor,
            action="SCHEDULED_REPORT_RUN",
            entity_type="scheduled_reports",
            entity_id=sr.id,
            new_values={"run_id": str(run.id), "status": run.status, "row_count": run.row_count},
        )
    await session.commit()
    return _ser_report_run(run)


async def get_scheduled_report_run_file(
    session: AsyncSession, *, run_id: uuid.UUID, actor: CurrentUser | None = None
) -> tuple[str, str, bytes]:
    run = await session.get(ScheduledReportRun, run_id)
    if not run or not run.file_path or not run.file_name:
        raise NotFoundException("Không tìm thấy tệp báo cáo đã tạo.")
    if actor is not None:
        sr = await session.get(ScheduledReport, run.scheduled_report_id)
        if sr is not None:
            _enforce_scheduled_report_actor_scope(actor, sr.filters_json)
    p = Path(run.file_path)
    if not p.is_file():
        raise NotFoundException("Tệp báo cáo không còn tồn tại trên máy chủ.")
    media = (
        "application/pdf"
        if run.file_name.endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return run.file_name, media, await asyncio.to_thread(p.read_bytes)


async def process_due_scheduled_reports(session: AsyncSession) -> dict[str, Any]:
    """Worker job: execute all active ScheduledReports whose next_run_at <= now."""
    now = datetime.now(UTC)
    due_rows = (
        await session.execute(
            select(ScheduledReport).where(
                ScheduledReport.is_active.is_(True),
                ScheduledReport.next_run_at.is_not(None),
                ScheduledReport.next_run_at <= now,
            )
        )
    ).scalars().all()
    executed = 0
    for sr in due_rows:
        await run_scheduled_report_now(session, report_id=sr.id)
        executed += 1
    return {"records_processed": executed}
