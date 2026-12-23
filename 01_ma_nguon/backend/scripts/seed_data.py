"""Realistic 3-month seed data generator matching BUSINESS_REQUIREMENTS.md Section 3.

Baseline T0 = dynamic clock at seed time (UTC timestamp + local calendar date, injectable via reference_utc).
Hand-Verifiable Reconciliation Contract:
  - Total on-hand stock:     18,500 (12,800 WH-HCM-01 + 5,700 WH-HN-02)
  - Total reserved stock:     1,450
  - Total quarantined stock:  2,600 (1,200 PENDING_QC + 650 QUARANTINED + 300 EXPIRED + 450 RECALLED)
  - Total available stock:   14,450 (18,500 - 1,450 - 2,600)
  - Total completed inbound: 24,000 (8 COMPLETED/PUTAWAY orders out of 10 total)
  - Total dispatched out:     5,380 (7 DISPATCHED orders out of 12 total)
  - Net approved adjustments:  -120 (3 APPROVED out of 5 total)
  - Conservation check:      24,000 - 5,380 + (-120) = 18,500
  - QC Pass Rate:            9 / 12 = 75.00% (7 PASS, 2 CONDITIONAL_PASS, 3 FAIL)
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from argon2 import PasswordHasher
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.infrastructure.db.models import (
    Alert,
    AlertDelivery,
    ApprovalRule,
    AuditLog,
    Batch,
    BatchEvent,
    BatchRecall,
    BatchRecallImpact,
    InboundOrder,
    InboundOrderItem,
    InventoryAdjustment,
    InventoryStock,
    OptimizationRecommendation,
    OptimizationRun,
    OutboundOrder,
    OutboundOrderItem,
    Permission,
    PickTask,
    Product,
    ProductCategory,
    ProductWarehousePolicy,
    QualityInspection,
    RefreshToken,
    Role,
    RolePermission,
    SalesOrder,
    SalesOrderItem,
    SlaPolicy,
    StockTransfer,
    StockTransferItem,
    Supplier,
    SupplierProduct,
    SystemSetting,
    User,
    UserRole,
    UserSession,
    Warehouse,
    WarehouseBin,
    WarehouseLevel,
    WarehouseRack,
    WarehouseZone,
)
from app.infrastructure.db.session import async_session_factory
from app.infrastructure.security.qr_tokens import generate_bin_qr_token


def _resolve_seed_clock(reference_utc: datetime | None = None) -> tuple[datetime, date]:
    """Resolve dynamic baseline UTC timestamp and calendar date for seeding.

    Anchoring seed offsets to the seeding clock prevents time-drift on near-expiry
    RELEASED batches (+12d/+15d), active sessions (+7d), and 30-day rolling windows
    while preserving the exact hand-verifiable reconciliation contract.
    """
    if reference_utc is not None:
        normalized = (
            reference_utc.replace(tzinfo=UTC)
            if reference_utc.tzinfo is None
            else reference_utc.astimezone(UTC)
        )
        t0_utc = normalized.replace(microsecond=0)
        return t0_utc, t0_utc.date()
    t0_utc = datetime.now(UTC).replace(microsecond=0)
    return t0_utc, date.today()

_NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def det_uuid(name: str) -> uuid.UUID:
    """Deterministic UUIDv5 for reproducible seed data."""
    return uuid.uuid5(_NS, f"smart-wms-seed:{name}")


def make_qr_token(batch_code: str, sku: str) -> str:
    """Generate deterministic HMAC-SHA256 QR token (BR-17)."""
    secret = get_settings().qr_hmac_secret.encode("utf-8")
    digest = hmac.new(secret, f"{batch_code}:{sku}".encode(), hashlib.sha256).hexdigest()
    return f"QR-{batch_code}-{digest[:16].upper()}"


# 7 Canonical RBAC Roles (USER_ROLES.md)
ROLES_DEF = [
    ("SUPER_ADMIN", "Quản trị hệ thống tối cao", "Toàn quyền quản trị hệ thống, RBAC và cấu hình"),
    ("WAREHOUSE_MANAGER", "Quản lý kho", "Điều hành kho, phê duyệt nghiệp vụ, 3D layout, tối ưu"),
    ("INVENTORY_CONTROLLER", "Kiểm soát tồn kho", "Kiểm kê, điều chỉnh tồn kho, mô phỏng tối ưu"),
    ("RECEIVING_STAFF", "Nhân viên nhập kho", "Tiếp nhận hàng, tạo lô/QR, cất hàng (Putaway)"),
    ("PICKING_DISPATCH_STAFF", "Nhân viên soạn & xuất kho", "Thực thi pick tasks FEFO/FIFO, xuất kho"),
    ("QC_INSPECTOR", "Nhân viên kiểm soát chất lượng", "Kiểm định QC, cách ly, khởi tạo thu hồi lô"),
    ("VIEWER_AUDITOR", "Kiểm toán viên / Người xem", "Chỉ đọc toàn hệ thống và xuất báo cáo"),
]

# Fine-grained permissions across MOD-01..MOD-18 (USER_ROLES.md Section 4)
PERMISSIONS_DEF: list[tuple[str, str, str, str]] = [
    ("dashboard:read", "MOD-01", "read", "Xem Dashboard tổng quan"),
    ("product:read", "MOD-02", "read", "Xem danh mục và sản phẩm"),
    ("product:create", "MOD-02", "create", "Tạo sản phẩm và danh mục"),
    ("product:update", "MOD-02", "update", "Cập nhật sản phẩm và danh mục"),
    ("product:delete", "MOD-02", "delete", "Vô hiệu hóa sản phẩm/danh mục"),
    ("batch:read", "MOD-03", "read", "Xem danh sách và chi tiết lô hàng"),
    ("batch:create", "MOD-03", "create", "Tạo lô hàng mới"),
    ("batch:update", "MOD-03", "update", "Cập nhật thông tin/trạng thái lô"),
    ("batch:approve", "MOD-03", "approve", "Phê duyệt thao tác lô hàng"),
    ("batch:delete", "MOD-03", "delete", "Xóa mềm lô hàng"),
    ("batch:export", "MOD-03", "export", "Xuất dữ liệu lô hàng"),
    ("traceability:read", "MOD-04", "read", "Tra cứu phả hệ lô & quét QR"),
    ("traceability:qr_generate", "MOD-04", "create", "Sinh/in nhãn QR lô hàng"),
    ("recall:initiate", "MOD-04", "create", "Khởi tạo lệnh thu hồi lô (RECALL_HOLD)"),
    ("recall:approve", "MOD-04", "approve", "Phê duyệt thu hồi lô chính thức"),
    ("recall:close", "MOD-04", "approve", "Đóng hồ sơ thu hồi lô"),
    ("warehouse:read", "MOD-05", "read", "Xem cấu trúc kho 4 cấp"),
    ("warehouse:create", "MOD-05", "create", "Tạo kho/Zone/Rack/Level/Bin"),
    ("warehouse:update", "MOD-05", "update", "Cập nhật cấu trúc kho hoặc trạng thái Bin"),
    ("warehouse:delete", "MOD-05", "delete", "Vô hiệu hóa cấu trúc kho"),
    ("inventory:read", "MOD-06", "read", "Xem tồn kho và sổ cái biến động"),
    ("inventory:adjust_request", "MOD-06", "create", "Lập yêu cầu kiểm kê/điều chỉnh tồn kho"),
    ("inventory:adjust_approve", "MOD-06", "approve", "Phê duyệt điều chỉnh tồn kho"),
    ("scan:override", "MOD-06", "approve", "Ghi đè xác thực quét Barcode/QR khi tem hỏng (M1)"),
    ("inbound:read", "MOD-07", "read", "Xem phiếu nhập kho"),
    ("inbound:create", "MOD-07", "create", "Tạo phiếu nhập kho"),
    ("inbound:update", "MOD-07", "update", "Sửa phiếu nhập nháp"),
    ("inbound:cancel", "MOD-07", "approve", "Hủy phiếu nhập kho"),
    ("inbound:delete", "MOD-07", "delete", "Xóa phiếu nhập nháp"),
    ("inbound:approve", "MOD-07", "approve", "Phê duyệt phiếu nhập kho"),
    ("inbound:receive", "MOD-07", "execute", "Thực thi nhận hàng vào Staging/Quarantine"),
    ("inbound:putaway", "MOD-07", "execute", "Thực thi xếp kệ (Putaway)"),
    ("outbound:read", "MOD-08", "read", "Xem phiếu xuất và pick tasks"),
    ("outbound:create", "MOD-08", "create", "Tạo phiếu xuất kho"),
    ("outbound:update", "MOD-08", "update", "Cập nhật phiếu xuất kho"),
    ("outbound:delete", "MOD-08", "delete", "Xóa phiếu xuất nháp"),
    ("outbound:approve", "MOD-08", "approve", "Phê duyệt & phân bổ FEFO/FIFO"),
    ("outbound:execute", "MOD-08", "execute", "Thực hiện pick/pack/dispatch"),
    ("transfer:read", "MOD-09", "read", "Xem lệnh điều chuyển"),
    ("transfer:create", "MOD-09", "create", "Tạo lệnh điều chuyển"),
    ("transfer:update", "MOD-09", "update", "Cập nhật lệnh điều chuyển"),
    ("transfer:delete", "MOD-09", "delete", "Xóa lệnh điều chuyển nháp"),
    ("transfer:approve", "MOD-09", "approve", "Phê duyệt điều chuyển"),
    ("transfer:dispatch", "MOD-09", "execute", "Xuất điều chuyển tại nguồn"),
    ("transfer:receive", "MOD-09", "execute", "Nhận hoàn tất điều chuyển tại đích"),
    ("qc:read", "MOD-10", "read", "Xem hồ sơ kiểm định QC"),
    ("qc:create", "MOD-10", "create", "Tạo phiếu kiểm định QC"),
    ("qc:update", "MOD-10", "update", "Cập nhật phiếu QC"),
    ("qc:inspect", "MOD-10", "execute", "Thực hiện kết luận QC"),
    ("qc:approve", "MOD-10", "approve", "Phê duyệt QC"),
    ("qc:override", "MOD-10", "export", "Ghi đè kết quả QC (Maker-Checker)"),
    ("supplier:read", "MOD-11", "read", "Xem danh sách nhà cung cấp"),
    ("supplier:create", "MOD-11", "create", "Tạo nhà cung cấp"),
    ("supplier:update", "MOD-11", "update", "Cập nhật nhà cung cấp"),
    ("supplier:delete", "MOD-11", "delete", "Vô hiệu hóa nhà cung cấp"),
    ("sales_order:read", "MOD-12", "read", "Xem đơn bán hàng"),
    ("sales_order:create", "MOD-12", "create", "Tạo đơn bán hàng"),
    ("sales_order:update", "MOD-12", "update", "Cập nhật đơn bán hàng"),
    ("sales_order:cancel", "MOD-12", "approve", "Hủy đơn bán hàng"),
    ("sales_order:delete", "MOD-12", "delete", "Xóa đơn bán hàng"),
    ("sales_order:approve", "MOD-12", "approve", "Xác nhận đơn bán hàng"),
    ("digital_twin:read", "MOD-13", "read", "Xem cảnh 3D Digital Twin"),
    ("digital_twin:layout_edit", "MOD-13", "update", "Chỉnh sửa tọa độ bố cục 3D"),
    ("optimization:read", "MOD-14", "read", "Xem kết quả tối ưu hóa"),
    ("optimization:run", "MOD-14", "execute", "Chạy mô phỏng 4 thuật toán tối ưu"),
    ("optimization:apply", "MOD-14", "approve", "Áp dụng đề xuất thành lệnh điều chuyển"),
    ("report:read", "MOD-15", "read", "Xem báo cáo thống kê"),
    ("report:export", "MOD-15", "export", "Xuất báo cáo Excel/PDF"),
    ("alert:read", "MOD-16", "read", "Xem danh sách cảnh báo"),
    ("alert:acknowledge", "MOD-16", "update", "Xác nhận đã đọc/tiếp nhận cảnh báo"),
    ("alert:resolve", "MOD-16", "approve", "Giải quyết/đóng cảnh báo"),
    ("user:read", "MOD-17", "read", "Xem danh sách nhân sự"),
    ("user:create", "MOD-17", "create", "Tạo tài khoản người dùng"),
    ("user:update", "MOD-17", "update", "Cập nhật/khóa tài khoản"),
    ("user:delete", "MOD-17", "delete", "Vô hiệu hóa tài khoản"),
    ("role:assign", "MOD-17", "approve", "Gán và thu hồi vai trò RBAC"),
    ("audit:read", "MOD-18", "read", "Xem nhật ký kiểm toán"),
    ("audit:export", "MOD-18", "export", "Xuất nhật ký kiểm toán"),
    ("settings:read_non_sensitive", "MOD-18", "read", "Đọc cấu hình hệ thống không nhạy cảm"),
    ("settings:read_sensitive", "MOD-18", "read", "Đọc cấu hình bảo mật nhạy cảm"),
    ("settings:write", "MOD-18", "update", "Thay đổi cấu hình hệ thống"),
    ("workflow:manage", "MOD-18", "update", "Quản trị quy tắc phê duyệt đa cấp, SLA và xử lý ngoại lệ (M3)"),
    ("procurement:read", "MOD-11", "read", "Xem yêu cầu mua hàng, đơn đặt hàng (PR/PO) và lịch nhập dự kiến (M3)"),
    ("procurement:create", "MOD-11", "create", "Tạo PR/PO và chuyển đổi đề xuất bổ sung tồn kho (M3)"),
    ("procurement:update", "MOD-11", "update", "Cập nhật PR/PO ở trạng thái nháp (M3)"),
    ("procurement:approve", "MOD-11", "approve", "Phê duyệt PR/PO, gửi nhà cung cấp và đóng PO (M3)"),
]

ROLE_PERM_MAP: dict[str, set[str]] = {
    "SUPER_ADMIN": {p[0] for p in PERMISSIONS_DEF},
    "WAREHOUSE_MANAGER": {
        "dashboard:read",
        "product:read", "product:create", "product:update", "product:delete",
        "batch:read", "batch:create", "batch:update", "batch:approve", "batch:export",
        "traceability:read", "traceability:qr_generate", "recall:initiate", "recall:approve", "recall:close",
        "warehouse:read", "warehouse:create", "warehouse:update", "warehouse:delete",
        "inventory:read", "inventory:adjust_request", "inventory:adjust_approve", "scan:override",
        "inbound:read", "inbound:create", "inbound:update", "inbound:cancel", "inbound:approve",
        "outbound:read", "outbound:create", "outbound:update", "outbound:approve",
        "transfer:read", "transfer:create", "transfer:update", "transfer:approve",
        "qc:read", "qc:approve", "qc:override",
        "supplier:read", "supplier:create", "supplier:update", "supplier:delete",
        "sales_order:read", "sales_order:create", "sales_order:update", "sales_order:cancel", "sales_order:approve",
        "digital_twin:read", "digital_twin:layout_edit",
        "optimization:read", "optimization:run", "optimization:apply",
        "report:read", "report:export",
        "alert:read", "alert:acknowledge", "alert:resolve",
        "user:read",
        "audit:read", "settings:read_non_sensitive",
        "workflow:manage",
        "procurement:read", "procurement:create", "procurement:update", "procurement:approve",
    },
    "INVENTORY_CONTROLLER": {
        "dashboard:read",
        "product:read", "product:create", "product:update",
        "batch:read", "batch:create", "batch:update",
        "traceability:read", "traceability:qr_generate",
        "warehouse:read", "warehouse:update",
        "inventory:read", "inventory:adjust_request",
        "inbound:read", "inbound:create", "inbound:update",
        "outbound:read", "outbound:create", "outbound:update",
        "transfer:read", "transfer:create", "transfer:update", "transfer:approve",
        "qc:read", "supplier:read",
        "sales_order:read", "sales_order:create", "sales_order:update",
        "digital_twin:read",
        "optimization:read", "optimization:run",
        "report:read", "report:export",
        "alert:read", "alert:acknowledge",
        "audit:read", "settings:read_non_sensitive",
        "procurement:read", "procurement:create", "procurement:update",
    },
    "RECEIVING_STAFF": {
        "dashboard:read", "product:read",
        "batch:read", "batch:create",
        "traceability:read", "traceability:qr_generate",
        "warehouse:read", "inventory:read",
        "inbound:read", "inbound:create", "inbound:update", "inbound:receive", "inbound:putaway",
        "outbound:read", "transfer:read", "transfer:receive",
        "qc:read", "supplier:read", "procurement:read",
        "digital_twin:read", "report:read",
        "alert:read", "alert:acknowledge",
    },
    "PICKING_DISPATCH_STAFF": {
        "dashboard:read", "product:read", "batch:read",
        "traceability:read", "warehouse:read", "inventory:read",
        "inbound:read", "outbound:read", "outbound:execute",
        "transfer:read", "transfer:dispatch", "transfer:receive",
        "qc:read", "sales_order:read",
        "digital_twin:read", "optimization:read", "report:read",
        "alert:read", "alert:acknowledge",
    },
    "QC_INSPECTOR": {
        "dashboard:read", "product:read",
        "batch:read", "batch:update",
        "traceability:read", "traceability:qr_generate", "recall:initiate",
        "warehouse:read", "inventory:read", "inbound:read", "outbound:read", "transfer:read",
        "qc:read", "qc:create", "qc:update", "qc:inspect",
        "supplier:read", "digital_twin:read",
        "report:read", "report:export",
        "alert:read", "alert:acknowledge", "audit:read",
    },
    "VIEWER_AUDITOR": {
        "dashboard:read", "product:read", "batch:read", "traceability:read",
        "warehouse:read", "inventory:read", "inbound:read", "outbound:read",
        "transfer:read", "qc:read", "supplier:read", "sales_order:read", "procurement:read",
        "digital_twin:read", "optimization:read", "report:read", "report:export",
        "alert:read", "audit:read", "settings:read_non_sensitive",
    },
}


async def seed_database(
    session: AsyncSession,
    *,
    reference_utc: datetime | None = None,
) -> dict[str, int]:
    """Populate all 36 tables with deterministic, hand-reconciled demo data.

    Idempotent: skips if roles already exist.
    """
    t0_utc, t0_date = _resolve_seed_clock(reference_utc)
    existing_roles = await session.scalar(select(func.count()).select_from(Role))
    if existing_roles and existing_roles > 0:
        # Idempotent sync for existing databases: ensure new M1–M3 RBAC permissions, ApprovalRules & SlaPolicies exist
        existing_roles_map = {r.code: r for r in (await session.execute(select(Role))).scalars().all()}
        existing_perms_map = {p.code: p for p in (await session.execute(select(Permission))).scalars().all()}
        added_perms = 0
        for code, mod_id, action, desc in PERMISSIONS_DEF:
            if code not in existing_perms_map:
                p = Permission(id=det_uuid(f"perm:{code}"), code=code, module_id=mod_id, action=action, description=desc)
                session.add(p)
                existing_perms_map[code] = p
                added_perms += 1
        await session.flush()

        existing_rp = {
            (rp.role_id, rp.permission_id)
            for rp in (await session.execute(select(RolePermission))).scalars().all()
        }
        added_rp = 0
        for role_code, perm_codes in ROLE_PERM_MAP.items():
            role_obj = existing_roles_map.get(role_code)
            if not role_obj:
                continue
            for pcode in sorted(perm_codes):
                perm_obj = existing_perms_map.get(pcode)
                if perm_obj and (role_obj.id, perm_obj.id) not in existing_rp:
                    session.add(RolePermission(role_id=role_obj.id, permission_id=perm_obj.id, granted_at=t0_utc))
                    added_rp += 1

        if (await session.scalar(select(func.count()).select_from(ApprovalRule)) or 0) == 0:
            session.add_all(
                [
                    ApprovalRule(
                        id=det_uuid("apr_rule:pr_std"),
                        name="Phê duyệt PR tiêu chuẩn (≤ 50 triệu VND)",
                        entity_type="PURCHASE_REQUISITION",
                        min_amount_vnd=Decimal("0.00"),
                        max_amount_vnd=Decimal("50000000.00"),
                        required_levels_json=[{"level": 1, "role": "WAREHOUSE_MANAGER"}],
                        priority=10,
                        is_active=True,
                    ),
                    ApprovalRule(
                        id=det_uuid("apr_rule:pr_high"),
                        name="Phê duyệt PR giá trị cao (> 50 triệu VND — 2 cấp)",
                        entity_type="PURCHASE_REQUISITION",
                        min_amount_vnd=Decimal("50000000.01"),
                        max_amount_vnd=None,
                        required_levels_json=[
                            {"level": 1, "role": "WAREHOUSE_MANAGER"},
                            {"level": 2, "role": "SUPER_ADMIN"},
                        ],
                        priority=20,
                        is_active=True,
                    ),
                    ApprovalRule(
                        id=det_uuid("apr_rule:po_std"),
                        name="Phê duyệt PO tiêu chuẩn (≤ 100 triệu VND)",
                        entity_type="PURCHASE_ORDER",
                        min_amount_vnd=Decimal("0.00"),
                        max_amount_vnd=Decimal("100000000.00"),
                        required_levels_json=[{"level": 1, "role": "WAREHOUSE_MANAGER"}],
                        priority=10,
                        is_active=True,
                    ),
                    ApprovalRule(
                        id=det_uuid("apr_rule:po_high"),
                        name="Phê duyệt PO giá trị cao (> 100 triệu VND — 2 cấp)",
                        entity_type="PURCHASE_ORDER",
                        min_amount_vnd=Decimal("100000000.01"),
                        max_amount_vnd=None,
                        required_levels_json=[
                            {"level": 1, "role": "WAREHOUSE_MANAGER"},
                            {"level": 2, "role": "SUPER_ADMIN"},
                        ],
                        priority=20,
                        is_active=True,
                    ),
                ]
            )
        if (await session.scalar(select(func.count()).select_from(SlaPolicy)) or 0) == 0:
            session.add_all(
                [
                    SlaPolicy(
                        id=det_uuid("sla:inbound_putaway"),
                        name="SLA Cất hàng (Dock-to-Stock Putaway ≤ 4h)",
                        entity_type="INBOUND_PUTAWAY",
                        trigger_status="PUTAWAY",
                        warning_minutes=120,
                        target_minutes=240,
                        escalation_chain_json=[{"after_minutes": 180, "target_role": "WAREHOUSE_MANAGER"}],
                        is_active=True,
                    ),
                    SlaPolicy(
                        id=det_uuid("sla:qc_inspection"),
                        name="SLA Kiểm định QC (≤ 6h)",
                        entity_type="QC_INSPECTION",
                        trigger_status="PENDING",
                        warning_minutes=180,
                        target_minutes=360,
                        escalation_chain_json=[{"after_minutes": 240, "target_role": "WAREHOUSE_MANAGER"}],
                        is_active=True,
                    ),
                    SlaPolicy(
                        id=det_uuid("sla:outbound_dispatch"),
                        name="SLA Soạn & Xuất kho (≤ 4h)",
                        entity_type="OUTBOUND_DISPATCH",
                        trigger_status="PICKING",
                        warning_minutes=120,
                        target_minutes=240,
                        escalation_chain_json=[{"after_minutes": 180, "target_role": "WAREHOUSE_MANAGER"}],
                        is_active=True,
                    ),
                    SlaPolicy(
                        id=det_uuid("sla:recall_containment"),
                        name="SLA Cô lập Thu hồi Lô khẩn cấp (≤ 1h)",
                        entity_type="RECALL_CONTAINMENT",
                        trigger_status="OPEN",
                        warning_minutes=30,
                        target_minutes=60,
                        escalation_chain_json=[{"after_minutes": 30, "target_role": "WAREHOUSE_MANAGER"}],
                        is_active=True,
                    ),
                ]
            )
        await session.commit()
        return {"skipped": 1, "synced_permissions": added_perms, "synced_role_permissions": added_rp}

    ph = PasswordHasher()
    default_pw_hash = ph.hash("Password123!")

    # ------------------------------------------------------------------
    # 1. GROUP A: Roles, Permissions, Users, UserRoles, RefreshTokens
    # ------------------------------------------------------------------
    roles: dict[str, Role] = {}
    for code, name, desc in ROLES_DEF:
        r = Role(id=det_uuid(f"role:{code}"), code=code, name=name, description=desc, is_system=True)
        roles[code] = r
        session.add(r)

    perms: dict[str, Permission] = {}
    for code, mod_id, action, desc in PERMISSIONS_DEF:
        p = Permission(
            id=det_uuid(f"perm:{code}"),
            code=code,
            module_id=mod_id,
            action=action,
            description=desc,
        )
        perms[code] = p
        session.add(p)

    await session.flush()

    for role_code, perm_codes in ROLE_PERM_MAP.items():
        for pcode in sorted(perm_codes):
            session.add(
                RolePermission(
                    role_id=roles[role_code].id,
                    permission_id=perms[pcode].id,
                    granted_at=t0_utc - timedelta(days=95),
                )
            )

    users_def = [
        ("admin_sys", "admin@smartwms.vn", "Nguyễn Minh Quân", "0901000001", "SUPER_ADMIN"),
        ("mgr_kho", "manager@smartwms.vn", "Trần Thị Lan Anh", "0901000002", "WAREHOUSE_MANAGER"),
        ("ctrl_tonkho", "controller@smartwms.vn", "Lê Hoàng Nam", "0901000003", "INVENTORY_CONTROLLER"),
        ("staff_nhap", "receiving@smartwms.vn", "Phạm Văn Hùng", "0901000004", "RECEIVING_STAFF"),
        ("staff_xuat", "picking@smartwms.vn", "Đỗ Thanh Tùng", "0901000005", "PICKING_DISPATCH_STAFF"),
        ("qc_vien", "qc@smartwms.vn", "Vũ Thị Thu Hà", "0901000006", "QC_INSPECTOR"),
        ("auditor_xem", "auditor@smartwms.vn", "Hoàng Đức Kiên", "0901000007", "VIEWER_AUDITOR"),
    ]
    users: dict[str, User] = {}
    for uname, email, full_name, phone, _role_code in users_def:
        u = User(
            id=det_uuid(f"user:{uname}"),
            username=uname,
            email=email,
            password_hash=default_pw_hash,
            full_name=full_name,
            phone=phone,
            token_version=1,
            is_active=True,
            last_login_at=t0_utc - timedelta(hours=2),
        )
        users[uname] = u
        session.add(u)

    await session.flush()

    for uname, _e, _fn, _ph, role_code in users_def:
        session.add(
            UserRole(
                user_id=users[uname].id,
                role_id=roles[role_code].id,
                assigned_by=users["admin_sys"].id if uname != "admin_sys" else None,
                assigned_at=t0_utc - timedelta(days=92),
            )
        )
        sess_id = det_uuid(f"sess:{uname}")
        session.add(
            UserSession(
                id=sess_id,
                user_id=users[uname].id,
                user_agent="Mozilla/5.0 (SmartWMS Seed)",
                device_label="Chrome Desktop · Enterprise WMS",
                ip_address="127.0.0.1",
                remember_me=False,
                created_at=t0_utc - timedelta(hours=2),
                last_activity_at=t0_utc - timedelta(hours=2),
                expires_at=t0_utc + timedelta(days=7),
            )
        )
        session.add(
            RefreshToken(
                id=det_uuid(f"rt:{uname}"),
                user_id=users[uname].id,
                session_id=sess_id,
                family_id=sess_id,
                remember_me=False,
                token_hash=hashlib.sha256(f"seed-refresh-{uname}".encode()).hexdigest(),
                expires_at=t0_utc + timedelta(days=7),
                device_info="Chrome Desktop / Enterprise WMS",
            )
        )

    # ------------------------------------------------------------------
    # 2. GROUP B: Suppliers, Categories, Products, 2 Warehouses & 288 Bins
    # ------------------------------------------------------------------
    suppliers_def = [
        ("SUP-PHARMA-01", "Công ty CP Dược phẩm MediViet", "0312001001", "BS. Nguyễn Hải", "02838001001", "supply@mediviet.vn", "KCN Tân Bình, TP.HCM", Decimal("4.90")),
        ("SUP-COLD-02", "Tổng Công ty Thực phẩm Lạnh Đông Nam", "0312002002", "Lê Quốc Bảo", "02838002002", "sales@dongnamcold.vn", "Quận 7, TP.HCM", Decimal("4.75")),
        ("SUP-FMCG-03", "Tập đoàn Tiêu dùng Xanh Việt", "0102003003", "Trần Mỹ Linh", "02439003003", "order@xanhviet.vn", "Long Biên, Hà Nội", Decimal("4.85")),
        ("SUP-CHEM-04", "Hóa chất Công nghiệp Bách Khoa", "0102004004", "Phạm Gia Huy", "02439004004", "chem@bkchem.vn", "KCN Thăng Long, Hà Nội", Decimal("4.50")),
        ("SUP-PACK-05", "Bao bì & Vật tư Đóng gói Sài Gòn", "0312005005", "Ngô Thanh Sơn", "02838005005", "info@sgpack.vn", "Bình Dương", Decimal("4.60")),
        ("SUP-MED-06", "Thiết bị Y tế Sinh học Hà Nội", "0102006006", "Đặng Thu Trang", "02439006006", "contact@biomedhn.vn", "Cầu Giấy, Hà Nội", Decimal("4.40")),
    ]
    suppliers: dict[str, Supplier] = {}
    for code, name, tax, contact, phone, email, addr, rating in suppliers_def:
        s = Supplier(
            id=det_uuid(f"sup:{code}"),
            code=code,
            name=name,
            tax_code=tax,
            contact_name=contact,
            phone=phone,
            email=email,
            address=addr,
            rating=rating,
            is_active=True,
        )
        suppliers[code] = s
        session.add(s)

    categories_def = [
        ("CAT-PHARMA", "Dược phẩm & Sinh phẩm Y tế", None, True, True, "COLD"),
        ("CAT-PHARMA-VAC", "Vắc-xin & Huyết thanh", "CAT-PHARMA", True, True, "COLD"),
        ("CAT-FROZEN", "Thực phẩm Đông lạnh", None, True, True, "FROZEN"),
        ("CAT-FMCG", "Hàng Tiêu dùng Khô", None, False, True, "AMBIENT"),
        ("CAT-HAZMAT", "Hóa chất & Dung môi Công nghiệp", None, True, True, "HAZMAT"),
        ("CAT-PACK", "Vật tư & Bao bì Đóng gói", None, False, False, "AMBIENT"),
    ]
    categories: dict[str, ProductCategory] = {}
    for code, name, parent_code, req_qc, req_exp, storage_req in categories_def:
        c = ProductCategory(
            id=det_uuid(f"cat:{code}"),
            code=code,
            name=name,
            parent_id=categories[parent_code].id if parent_code else None,
            requires_qc=req_qc,
            requires_expiry=req_exp,
            storage_requirement=storage_req,
        )
        categories[code] = c
        session.add(c)

    await session.flush()

    # 25 SKUs across A/B/C, FEFO/FIFO, AMBIENT/COLD/FROZEN/HAZMAT
    products_def = [
        # COLD (Pharma - 6 SKUs)
        ("SKU-PHM-001", "8935000100011", "Vắc-xin Cúm Tứ giá Hộp 10 Liều", "CAT-PHARMA-VAC", "SUP-PHARMA-01", "BOX", Decimal("0.450"), Decimal("0.00300"), "COLD", 5, Decimal("120"), Decimal("200"), Decimal("300"), "A", "FEFO"),
        ("SKU-PHM-002", "8935000100028", "Insulin Glargine Bút Tiêm 100U/ml", "CAT-PHARMA", "SUP-PHARMA-01", "BOX", Decimal("0.320"), Decimal("0.00250"), "COLD", 7, Decimal("150"), Decimal("250"), Decimal("350"), "A", "FEFO"),
        ("SKU-PHM-003", "8935000100035", "Kháng sinh Amoxicillin 500mg Hộp 100V", "CAT-PHARMA", "SUP-PHARMA-01", "BOX", Decimal("0.600"), Decimal("0.00400"), "COLD", 7, Decimal("200"), Decimal("300"), Decimal("450"), "A", "FEFO"),
        ("SKU-PHM-004", "8935000100042", "Huyết thanh Kháng Độc Tố 1500UI", "CAT-PHARMA-VAC", "SUP-MED-06", "BOX", Decimal("0.500"), Decimal("0.00350"), "COLD", 10, Decimal("80"), Decimal("150"), Decimal("220"), "B", "FEFO"),
        ("SKU-PHM-005", "8935000100059", "Dung dịch Truyền Tĩnh mạch NaCl 0.9%", "CAT-PHARMA", "SUP-MED-06", "CARTON", Decimal("5.200"), Decimal("0.01800"), "COLD", 5, Decimal("100"), Decimal("180"), Decimal("260"), "B", "FEFO"),
        ("SKU-PHM-006", "8935000100066", "Vitamin D3+K2 Nhỏ Giọt Lọ 20ml", "CAT-PHARMA", "SUP-PHARMA-01", "BOX", Decimal("0.250"), Decimal("0.00180"), "COLD", 7, Decimal("100"), Decimal("150"), Decimal("240"), "C", "FEFO"),
        # FROZEN (Food - 4 SKUs)
        ("SKU-FRZ-001", "8935000200018", "Cá Hồi Na Uy Phi Lê Đông Lạnh 5kg", "CAT-FROZEN", "SUP-COLD-02", "CARTON", Decimal("5.300"), Decimal("0.01500"), "FROZEN", 4, Decimal("100"), Decimal("180"), Decimal("250"), "A", "FEFO"),
        ("SKU-FRZ-002", "8935000200025", "Tôm Sú Xuất Khẩu Size 20 Thùng 10kg", "CAT-FROZEN", "SUP-COLD-02", "CARTON", Decimal("10.500"), Decimal("0.02500"), "FROZEN", 5, Decimal("80"), Decimal("140"), Decimal("200"), "A", "FEFO"),
        ("SKU-FRZ-003", "8935000200032", "Thịt Bò Úc Cắt Lát Đông Lạnh 5kg", "CAT-FROZEN", "SUP-COLD-02", "CARTON", Decimal("5.400"), Decimal("0.01600"), "FROZEN", 6, Decimal("70"), Decimal("120"), Decimal("180"), "B", "FEFO"),
        ("SKU-FRZ-004", "8935000200049", "Sữa Chua Hy Lạp Cấp Đông Thùng 24H", "CAT-FROZEN", "SUP-COLD-02", "CARTON", Decimal("3.800"), Decimal("0.01200"), "FROZEN", 3, Decimal("90"), Decimal("150"), Decimal("220"), "C", "FEFO"),
        # AMBIENT (FMCG - 8 SKUs)
        ("SKU-AMB-001", "8935000300015", "Sữa Bột Dinh Dưỡng Lon 900g (Thùng 6)", "CAT-FMCG", "SUP-FMCG-03", "CARTON", Decimal("6.200"), Decimal("0.02200"), "AMBIENT", 5, Decimal("250"), Decimal("400"), Decimal("600"), "A", "FEFO"),
        ("SKU-AMB-002", "8935000300022", "Cà Phê Hòa Tan Cao Cấp Thùng 24 Hộp", "CAT-FMCG", "SUP-FMCG-03", "CARTON", Decimal("4.800"), Decimal("0.02000"), "AMBIENT", 5, Decimal("200"), Decimal("350"), Decimal("500"), "A", "FEFO"),
        ("SKU-AMB-003", "8935000300039", "Dầu Ăn Hướng Dương Chai 1L (Thùng 12)", "CAT-FMCG", "SUP-FMCG-03", "CARTON", Decimal("12.400"), Decimal("0.02800"), "AMBIENT", 6, Decimal("180"), Decimal("300"), Decimal("450"), "A", "FIFO"),
        ("SKU-AMB-004", "8935000300046", "Gạo ST25 Thượng Hạng Bao 10kg", "CAT-FMCG", "SUP-FMCG-03", "UNIT", Decimal("10.100"), Decimal("0.01600"), "AMBIENT", 4, Decimal("300"), Decimal("500"), Decimal("700"), "A", "FEFO"),
        ("SKU-AMB-005", "8935000300053", "Nước Yến Sào Chưng Đường Phèn Thùng 30", "CAT-FMCG", "SUP-FMCG-03", "CARTON", Decimal("4.500"), Decimal("0.01400"), "AMBIENT", 7, Decimal("120"), Decimal("200"), Decimal("320"), "B", "FEFO"),
        ("SKU-AMB-006", "8935000300060", "Trà Xanh Hữu Cơ Hộp 50 Túi Lọc", "CAT-FMCG", "SUP-FMCG-03", "BOX", Decimal("0.350"), Decimal("0.00250"), "AMBIENT", 7, Decimal("150"), Decimal("250"), Decimal("380"), "B", "FEFO"),
        ("SKU-AMB-007", "8935000300077", "Mật Ong Rừng Nguyên Chất Chai 500ml", "CAT-FMCG", "SUP-FMCG-03", "BOX", Decimal("0.850"), Decimal("0.00300"), "AMBIENT", 10, Decimal("100"), Decimal("160"), Decimal("240"), "C", "FIFO"),
        ("SKU-AMB-008", "8935000300084", "Ngũ Cốc Yến Mạch Hữu Cơ Thùng 12 Gói", "CAT-FMCG", "SUP-FMCG-03", "CARTON", Decimal("6.500"), Decimal("0.02400"), "AMBIENT", 6, Decimal("140"), Decimal("220"), Decimal("330"), "B", "FEFO"),
        # HAZMAT (3 SKUs)
        ("SKU-HAZ-001", "8935000400012", "Cồn Y tế Ethanol 96% Can 20 Lít", "CAT-HAZMAT", "SUP-CHEM-04", "UNIT", Decimal("17.500"), Decimal("0.02500"), "HAZMAT", 10, Decimal("60"), Decimal("100"), Decimal("160"), "B", "FIFO"),
        ("SKU-HAZ-002", "8935000400029", "Dung dịch Khử khuẩn Cloramin B Thùng 25kg", "CAT-HAZMAT", "SUP-CHEM-04", "UNIT", Decimal("25.500"), Decimal("0.03200"), "HAZMAT", 12, Decimal("50"), Decimal("80"), Decimal("130"), "B", "FEFO"),
        ("SKU-HAZ-003", "8935000400036", "Dung môi Isopropyl Alcohol 99.9% Can 10L", "CAT-HAZMAT", "SUP-CHEM-04", "UNIT", Decimal("8.400"), Decimal("0.01400"), "HAZMAT", 14, Decimal("40"), Decimal("70"), Decimal("110"), "C", "FIFO"),
        # PACKAGING (AMBIENT, no expiry - 4 SKUs)
        ("SKU-PCK-001", "8935000500019", "Thùng Carton 5 Lớp 40x30x30cm (Kiện 50)", "CAT-PACK", "SUP-PACK-05", "PALLET", Decimal("18.000"), Decimal("0.09000"), "AMBIENT", 3, Decimal("200"), Decimal("350"), Decimal("500"), "A", "FIFO"),
        ("SKU-PCK-002", "8935000500026", "Màng Co PE Quấn Pallet Cuộn 3kg", "CAT-PACK", "SUP-PACK-05", "UNIT", Decimal("3.100"), Decimal("0.00800"), "AMBIENT", 3, Decimal("150"), Decimal("250"), Decimal("380"), "B", "FIFO"),
        ("SKU-PCK-003", "8935000500033", "Nhãn Decal Nhiệt In Mã QR Cuộn 2000 Tem", "CAT-PACK", "SUP-PACK-05", "UNIT", Decimal("0.650"), Decimal("0.00200"), "AMBIENT", 4, Decimal("100"), Decimal("180"), Decimal("260"), "B", "FIFO"),
        ("SKU-PCK-004", "8935000500040", "Băng Keo Trong Công Nghiệp Thùng 36 Cuộn", "CAT-PACK", "SUP-PACK-05", "CARTON", Decimal("7.200"), Decimal("0.01900"), "AMBIENT", 3, Decimal("120"), Decimal("200"), Decimal("300"), "C", "FIFO"),
    ]
    products: dict[str, Product] = {}
    for (
        sku, barcode, name, cat_code, sup_code, uom, weight, vol,
        st_type, lt, safety, min_stk, rop, abc, strat
    ) in products_def:
        p = Product(
            id=det_uuid(f"prod:{sku}"),
            sku=sku,
            barcode=barcode,
            name=name,
            category_id=categories[cat_code].id,
            default_supplier_id=suppliers[sup_code].id,
            uom=uom,
            unit_weight_kg=weight,
            unit_volume_m3=vol,
            storage_type=st_type,
            lead_time_days=lt,
            safety_stock=safety,
            min_stock_level=min_stk,
            reorder_point=rop,
            abc_class=abc,
            tracking_strategy=strat,
            is_active=True,
        )
        products[sku] = p
        session.add(p)

    # 2 Warehouses
    wh_hcm = Warehouse(
        id=det_uuid("wh:WH-HCM-01"),
        code="WH-HCM-01",
        name="Kho Trung Tâm TP.HCM",
        address="Lô C2, KCN Hiệp Phước, Nhà Bè, TP.HCM",
        total_area_m2=Decimal("2400.00"),
        floor_width_m=Decimal("60.00"),
        floor_depth_m=Decimal("40.00"),
        ceiling_height_m=Decimal("10.00"),
        inbound_dock_x=Decimal("5.00"),
        inbound_dock_z=Decimal("2.00"),
        outbound_dock_x=Decimal("55.00"),
        outbound_dock_z=Decimal("2.00"),
        is_active=True,
    )
    wh_hn = Warehouse(
        id=det_uuid("wh:WH-HN-02"),
        code="WH-HN-02",
        name="Kho Miền Bắc Hà Nội",
        address="KCN Quang Minh, Mê Linh, Hà Nội",
        total_area_m2=Decimal("1200.00"),
        floor_width_m=Decimal("40.00"),
        floor_depth_m=Decimal("30.00"),
        ceiling_height_m=Decimal("9.00"),
        inbound_dock_x=Decimal("4.00"),
        inbound_dock_z=Decimal("2.00"),
        outbound_dock_x=Decimal("36.00"),
        outbound_dock_z=Decimal("2.00"),
        is_active=True,
    )
    session.add_all([wh_hcm, wh_hn])
    await session.flush()

    # 8 Zones -> 24 Racks -> 96 Levels -> 288 Bins with non-overlapping 3D coordinates
    zones_spec = [
        # WH-HCM-01: 5 Zones, 16 Racks -> 192 Bins
        (wh_hcm, "Z-HCM-AMB", "Khu Hàng Khô HCM", "AMBIENT", Decimal("18.00"), Decimal("28.00"), Decimal("4.00"), Decimal("8.00"), Decimal("24.00"), Decimal("28.00"), "#3B82F6", 6, "STANDARD"),
        (wh_hcm, "Z-HCM-COLD", "Khu Kho Lạnh Dược phẩm", "COLD", Decimal("2.00"), Decimal("8.00"), Decimal("30.00"), Decimal("8.00"), Decimal("14.00"), Decimal("16.00"), "#06B6D4", 4, "COLD"),
        (wh_hcm, "Z-HCM-FRZ", "Khu Cấp Đông Sâu", "FROZEN", Decimal("-22.00"), Decimal("-18.00"), Decimal("30.00"), Decimal("26.00"), Decimal("14.00"), Decimal("10.00"), "#6366F1", 2, "COLD"),
        (wh_hcm, "Z-HCM-STG", "Khu Tiếp nhận Staging HCM", "STAGING", Decimal("18.00"), Decimal("30.00"), Decimal("46.00"), Decimal("8.00"), Decimal("10.00"), Decimal("12.00"), "#F59E0B", 2, "STAGING"),
        (wh_hcm, "Z-HCM-QRT", "Khu Cách ly QC HCM", "QUARANTINE", Decimal("15.00"), Decimal("25.00"), Decimal("46.00"), Decimal("22.00"), Decimal("10.00"), Decimal("12.00"), "#EF4444", 2, "QUARANTINE"),
        # WH-HN-02: 3 Zones, 8 Racks -> 96 Bins
        (wh_hn, "Z-HN-AMB", "Khu Hàng Khô Hà Nội", "AMBIENT", Decimal("18.00"), Decimal("28.00"), Decimal("4.00"), Decimal("6.00"), Decimal("18.00"), Decimal("20.00"), "#3B82F6", 4, "STANDARD"),
        (wh_hn, "Z-HN-STG", "Khu Tiếp nhận Staging HN", "STAGING", Decimal("18.00"), Decimal("30.00"), Decimal("24.00"), Decimal("6.00"), Decimal("12.00"), Decimal("10.00"), "#F59E0B", 2, "STAGING"),
        (wh_hn, "Z-HN-QRT", "Khu Cách ly QC HN", "QUARANTINE", Decimal("15.00"), Decimal("25.00"), Decimal("24.00"), Decimal("18.00"), Decimal("12.00"), Decimal("10.00"), "#EF4444", 2, "QUARANTINE"),
    ]

    bins_by_zone: dict[str, list[WarehouseBin]] = {}
    all_bins: dict[str, WarehouseBin] = {}

    for wh, zcode, zname, ztype, tmin, tmax, zx, zz, zw, zd, color, num_racks, default_btype in zones_spec:
        zone = WarehouseZone(
            id=det_uuid(f"zone:{wh.code}:{zcode}"),
            warehouse_id=wh.id,
            code=zcode,
            name=zname,
            zone_type=ztype,
            temp_min_c=tmin,
            temp_max_c=tmax,
            pos_x=zx,
            pos_z=zz,
            width_m=zw,
            depth_m=zd,
            color_hex=color,
            is_active=True,
        )
        session.add(zone)
        await session.flush()

        zone_bins: list[WarehouseBin] = []
        wh_short = "HCM" if wh.code == "WH-HCM-01" else "HN"
        z_short = zcode.split("-")[-1]

        for r_idx in range(1, num_racks + 1):
            rack_code = f"R-{z_short}{r_idx:02d}"
            aisle_code = f"A{(r_idx + 1) // 2:02d}"
            rack_x = zx + Decimal(str((r_idx - 1) * 3.6))
            rack_z = zz + Decimal("1.50")
            rack = WarehouseRack(
                id=det_uuid(f"rack:{wh.code}:{zcode}:{rack_code}"),
                zone_id=zone.id,
                code=rack_code,
                aisle_code=aisle_code,
                pos_x=rack_x,
                pos_y=Decimal("0.00"),
                pos_z=rack_z,
                rotation_y_deg=Decimal("0.00"),
                width_m=Decimal("3.00"),
                depth_m=Decimal("1.20"),
                height_m=Decimal("6.40"),
                max_load_kg=Decimal("8000.00"),
                is_active=True,
            )
            session.add(rack)
            await session.flush()

            for lvl_num in range(1, 5):
                lvl = WarehouseLevel(
                    id=det_uuid(f"lvl:{wh.code}:{zcode}:{rack_code}:L{lvl_num}"),
                    rack_id=rack.id,
                    level_number=lvl_num,
                    code=f"L0{lvl_num}",
                    elevation_y_m=Decimal(str((lvl_num - 1) * 1.50)),
                    level_height_m=Decimal("1.40"),
                    max_load_kg=Decimal("2000.00"),
                    is_ergonomic_zone=(lvl_num in (1, 2)),
                )
                session.add(lvl)
                await session.flush()

                for b_idx in range(1, 4):
                    bin_code = f"{wh_short}-{z_short}{r_idx:02d}-L{lvl_num}-B{b_idx:02d}"
                    bx = rack_x + Decimal(str((b_idx - 1) * 1.00))
                    by = Decimal(str((lvl_num - 1) * 1.50 + 0.70))
                    bz = rack_z

                    # Include all 5 bin statuses & single-batch bins for realistic demo
                    b_status = "ACTIVE"
                    allow_mixed = True
                    if zcode == "Z-HCM-AMB" and r_idx == 6 and lvl_num == 4 and b_idx == 1:
                        b_status = "BLOCKED"
                    elif zcode == "Z-HCM-AMB" and r_idx == 6 and lvl_num == 4 and b_idx == 2:
                        b_status = "MAINTENANCE"
                    elif zcode == "Z-HCM-COLD" and lvl_num == 1:
                        allow_mixed = False  # Single-batch pharma policy (BR-07)

                    b = WarehouseBin(
                        id=det_uuid(f"bin:{bin_code}"),
                        level_id=lvl.id,
                        warehouse_id=wh.id,
                        code=bin_code,
                        location_qr_token=generate_bin_qr_token(wh.code, bin_code),
                        barcode=f"BIN-{bin_code}",
                        bin_type=default_btype,
                        status=b_status,
                        pos_x=bx,
                        pos_y=by,
                        pos_z=bz,
                        width_m=Decimal("0.95"),
                        height_m=Decimal("1.30"),
                        depth_m=Decimal("1.15"),
                        max_weight_kg=Decimal("650.00"),
                        max_volume_m3=Decimal("1.4000"),
                        allow_mixed_batches=allow_mixed,
                    )
                    session.add(b)
                    zone_bins.append(b)
                    all_bins[bin_code] = b

        bins_by_zone[zcode] = zone_bins

    await session.flush()

    # ------------------------------------------------------------------
    # 3. GROUP C: 36 Batches + InventoryStocks (Exact 18,500 Reconciliation)
    # ------------------------------------------------------------------
    # Target totals:
    #   WH-HCM-01 on_hand = 12,800 | WH-HN-02 on_hand = 5,700 | TOTAL = 18,500
    #   RESERVED = 1,450 (HCM: 1,000 + HN: 450)
    #   QUARANTINED = 2,600 (4 PENDING_QC=1,200; 3 QUARANTINED=650; 2 EXPIRED=300; 2 RECALLED=450)
    #   AVAILABLE = 14,450 (only on 22 RELEASED batches)
    # Format:
    # (bcode, sku, sup, mfg_days_ago, exp_days_from_t0, recv_days_ago, unit_cost,
    #  init_qty, qc_status, status, zone_code, bin_idx, on_hand, reserved, quarantined)
    batches_spec: list[
        tuple[
            str, str, str, int, int | None, int, Decimal,
            Decimal, str, str, str, int, Decimal, Decimal, Decimal
        ]
    ] = [
        # --- 22 RELEASED BATCHES (on_hand = 15,900, reserved = 1,450, quarantined = 0, avail = 14,450) ---
        # WH-HCM-01 RELEASED (15 batches, on_hand = 10,800, reserved = 1,000)
        ("LOT-202609-001", "SKU-PHM-001", "SUP-PHARMA-01", 110, 12, 85, Decimal("420000.00"), Decimal("1000"), "PASSED", "RELEASED", "Z-HCM-COLD", 0, Decimal("600"), Decimal("150"), Decimal("0")),
        ("LOT-202609-002", "SKU-PHM-002", "SUP-PHARMA-01", 100, 18, 80, Decimal("310000.00"), Decimal("1000"), "PASSED", "RELEASED", "Z-HCM-COLD", 1, Decimal("700"), Decimal("100"), Decimal("0")),
        ("LOT-202609-003", "SKU-PHM-003", "SUP-PHARMA-01", 95, 25, 78, Decimal("185000.00"), Decimal("1200"), "PASSED", "RELEASED", "Z-HCM-COLD", 2, Decimal("800"), Decimal("150"), Decimal("0")),
        ("LOT-202609-004", "SKU-PHM-004", "SUP-MED-06", 90, 140, 75, Decimal("540000.00"), Decimal("600"), "PASSED", "RELEASED", "Z-HCM-COLD", 3, Decimal("500"), Decimal("0"), Decimal("0")),
        ("LOT-202610-005", "SKU-PHM-005", "SUP-MED-06", 80, 210, 60, Decimal("95000.00"), Decimal("800"), "PASSED", "RELEASED", "Z-HCM-COLD", 4, Decimal("600"), Decimal("0"), Decimal("0")),
        ("LOT-202610-006", "SKU-FRZ-001", "SUP-COLD-02", 70, 15, 55, Decimal("890000.00"), Decimal("800"), "PASSED", "RELEASED", "Z-HCM-FRZ", 0, Decimal("500"), Decimal("100"), Decimal("0")),
        ("LOT-202610-007", "SKU-FRZ-002", "SUP-COLD-02", 65, 90, 50, Decimal("1250000.00"), Decimal("600"), "PASSED", "RELEASED", "Z-HCM-FRZ", 1, Decimal("450"), Decimal("0"), Decimal("0")),
        ("LOT-202610-008", "SKU-FRZ-003", "SUP-COLD-02", 60, 120, 48, Decimal("920000.00"), Decimal("700"), "CONDITIONAL", "RELEASED", "Z-HCM-FRZ", 2, Decimal("550"), Decimal("0"), Decimal("0")),
        ("LOT-202610-009", "SKU-AMB-001", "SUP-FMCG-03", 75, 240, 58, Decimal("450000.00"), Decimal("1500"), "PASSED", "RELEASED", "Z-HCM-AMB", 0, Decimal("1100"), Decimal("200"), Decimal("0")),
        ("LOT-202610-010", "SKU-AMB-002", "SUP-FMCG-03", 68, 180, 52, Decimal("320000.00"), Decimal("1200"), "PASSED", "RELEASED", "Z-HCM-AMB", 1, Decimal("900"), Decimal("100"), Decimal("0")),
        ("LOT-202610-011", "SKU-AMB-003", "SUP-FMCG-03", 62, 300, 46, Decimal("280000.00"), Decimal("1000"), "PASSED", "RELEASED", "Z-HCM-AMB", 2, Decimal("800"), Decimal("0"), Decimal("0")),
        ("LOT-202611-012", "SKU-AMB-004", "SUP-FMCG-03", 45, 200, 30, Decimal("210000.00"), Decimal("1400"), "PASSED", "RELEASED", "Z-HCM-AMB", 3, Decimal("1100"), Decimal("150"), Decimal("0")),
        ("LOT-202611-013", "SKU-AMB-005", "SUP-FMCG-03", 40, 260, 28, Decimal("360000.00"), Decimal("900"), "PASSED", "RELEASED", "Z-HCM-AMB", 4, Decimal("700"), Decimal("50"), Decimal("0")),
        ("LOT-202611-014", "SKU-PCK-001", "SUP-PACK-05", 50, None, 25, Decimal("145000.00"), Decimal("1000"), "PASSED", "RELEASED", "Z-HCM-AMB", 5, Decimal("900"), Decimal("0"), Decimal("0")),
        ("LOT-202611-015", "SKU-PCK-002", "SUP-PACK-05", 35, None, 20, Decimal("115000.00"), Decimal("700"), "PASSED", "RELEASED", "Z-HCM-AMB", 6, Decimal("600"), Decimal("0"), Decimal("0")),
        # WH-HN-02 RELEASED (7 batches, on_hand = 5,100, reserved = 450)
        ("LOT-202609-016", "SKU-AMB-001", "SUP-FMCG-03", 90, 22, 72, Decimal("450000.00"), Decimal("1200"), "PASSED", "RELEASED", "Z-HN-AMB", 0, Decimal("850"), Decimal("150"), Decimal("0")),
        ("LOT-202610-017", "SKU-AMB-002", "SUP-FMCG-03", 72, 160, 56, Decimal("320000.00"), Decimal("1000"), "PASSED", "RELEASED", "Z-HN-AMB", 1, Decimal("750"), Decimal("100"), Decimal("0")),
        ("LOT-202610-018", "SKU-AMB-004", "SUP-FMCG-03", 64, 190, 49, Decimal("210000.00"), Decimal("1100"), "PASSED", "RELEASED", "Z-HN-AMB", 2, Decimal("900"), Decimal("100"), Decimal("0")),
        ("LOT-202610-019", "SKU-AMB-006", "SUP-FMCG-03", 55, 220, 40, Decimal("85000.00"), Decimal("800"), "PASSED", "RELEASED", "Z-HN-AMB", 3, Decimal("650"), Decimal("0"), Decimal("0")),
        ("LOT-202611-020", "SKU-AMB-008", "SUP-FMCG-03", 38, 250, 24, Decimal("290000.00"), Decimal("900"), "PASSED", "RELEASED", "Z-HN-AMB", 4, Decimal("750"), Decimal("100"), Decimal("0")),
        ("LOT-202611-021", "SKU-PCK-003", "SUP-PACK-05", 30, None, 18, Decimal("68000.00"), Decimal("700"), "PASSED", "RELEASED", "Z-HN-AMB", 5, Decimal("650"), Decimal("0"), Decimal("0")),
        ("LOT-202611-022", "SKU-PCK-004", "SUP-PACK-05", 28, None, 15, Decimal("125000.00"), Decimal("600"), "PASSED", "RELEASED", "Z-HN-AMB", 6, Decimal("550"), Decimal("0"), Decimal("0")),
        # --- 4 PENDING_QC BATCHES (quarantined = 1,200: HCM 900 + HN 300) ---
        ("LOT-202611-023", "SKU-PHM-001", "SUP-PHARMA-01", 15, 340, 2, Decimal("425000.00"), Decimal("350"), "PENDING_QC", "PENDING_QC", "Z-HCM-QRT", 0, Decimal("350"), Decimal("0"), Decimal("350")),
        ("LOT-202611-024", "SKU-FRZ-001", "SUP-COLD-02", 12, 180, 2, Decimal("895000.00"), Decimal("300"), "PENDING_QC", "PENDING_QC", "Z-HCM-QRT", 1, Decimal("300"), Decimal("0"), Decimal("300")),
        ("LOT-202611-025", "SKU-HAZ-001", "SUP-CHEM-04", 20, 360, 1, Decimal("520000.00"), Decimal("250"), "PENDING_QC", "PENDING_QC", "Z-HCM-QRT", 2, Decimal("250"), Decimal("0"), Decimal("250")),
        ("LOT-202611-026", "SKU-HAZ-002", "SUP-CHEM-04", 18, 320, 1, Decimal("780000.00"), Decimal("300"), "PENDING_QC", "PENDING_QC", "Z-HN-QRT", 0, Decimal("300"), Decimal("0"), Decimal("300")),
        # --- 3 QUARANTINED BATCHES (quarantined = 650: HCM 450 + HN 200) ---
        ("LOT-202610-027", "SKU-PHM-006", "SUP-PHARMA-01", 65, 190, 42, Decimal("160000.00"), Decimal("250"), "FAILED", "QUARANTINED", "Z-HCM-QRT", 3, Decimal("250"), Decimal("0"), Decimal("250")),
        ("LOT-202611-028", "SKU-FRZ-004", "SUP-COLD-02", 40, 90, 22, Decimal("240000.00"), Decimal("200"), "FAILED", "QUARANTINED", "Z-HCM-QRT", 4, Decimal("200"), Decimal("0"), Decimal("200")),
        ("LOT-202611-029", "SKU-HAZ-003", "SUP-CHEM-04", 35, 280, 18, Decimal("410000.00"), Decimal("200"), "CONDITIONAL", "QUARANTINED", "Z-HN-QRT", 1, Decimal("200"), Decimal("0"), Decimal("200")),
        # --- 2 EXPIRED BATCHES (expiry_date <= T0, quarantined = 300: HCM 200 + HN 100) ---
        ("LOT-202609-030", "SKU-PHM-002", "SUP-PHARMA-01", 180, -5, 82, Decimal("305000.00"), Decimal("200"), "PASSED", "EXPIRED", "Z-HCM-QRT", 5, Decimal("200"), Decimal("0"), Decimal("200")),
        ("LOT-202609-031", "SKU-AMB-007", "SUP-FMCG-03", 200, -2, 79, Decimal("175000.00"), Decimal("100"), "PASSED", "EXPIRED", "Z-HN-QRT", 2, Decimal("100"), Decimal("0"), Decimal("100")),
        # --- 2 RECALLED BATCHES (quarantined = 450: HCM 450) ---
        ("LOT-202610-032", "SKU-PHM-003", "SUP-PHARMA-01", 75, 150, 54, Decimal("185000.00"), Decimal("400"), "PASSED", "RECALLED", "Z-HCM-QRT", 6, Decimal("250"), Decimal("0"), Decimal("250")),
        ("LOT-202610-033", "SKU-FRZ-002", "SUP-COLD-02", 68, 110, 47, Decimal("1250000.00"), Decimal("350"), "PASSED", "RECALLED", "Z-HCM-QRT", 7, Decimal("200"), Decimal("0"), Decimal("200")),
        # --- 3 DEPLETED BATCHES (on_hand = 0) ---
        ("LOT-202609-034", "SKU-AMB-001", "SUP-FMCG-03", 120, 180, 88, Decimal("440000.00"), Decimal("600"), "PASSED", "DEPLETED", "Z-HCM-AMB", 7, Decimal("0"), Decimal("0"), Decimal("0")),
        ("LOT-202609-035", "SKU-AMB-004", "SUP-FMCG-03", 115, 160, 86, Decimal("205000.00"), Decimal("500"), "PASSED", "DEPLETED", "Z-HN-AMB", 7, Decimal("0"), Decimal("0"), Decimal("0")),
        ("LOT-202609-036", "SKU-PCK-001", "SUP-PACK-05", 110, None, 84, Decimal("140000.00"), Decimal("400"), "PASSED", "DEPLETED", "Z-HCM-AMB", 8, Decimal("0"), Decimal("0"), Decimal("0")),
    ]

    # Mark 2 bins FULL and 2 bins RESERVED to cover all 5 bin statuses in 3D Twin
    bins_by_zone["Z-HCM-AMB"][0].status = "FULL"
    bins_by_zone["Z-HN-AMB"][0].status = "FULL"
    bins_by_zone["Z-HCM-COLD"][0].status = "RESERVED"
    bins_by_zone["Z-HN-AMB"][1].status = "RESERVED"

    batches: dict[str, Batch] = {}
    batch_bins: dict[str, WarehouseBin] = {}
    events_count = 0

    for (
        bcode, sku, sup_code, mfg_ago, exp_offset, recv_ago, cost,
        init_qty, qc_st, st, zcode, b_idx, on_hand, reserved, quarantined
    ) in batches_spec:
        mfg_dt = t0_date - timedelta(days=mfg_ago)
        exp_dt = (t0_date + timedelta(days=exp_offset)) if exp_offset is not None else None
        recv_ts = t0_utc - timedelta(days=recv_ago)

        batch = Batch(
            id=det_uuid(f"batch:{bcode}"),
            batch_code=bcode,
            product_id=products[sku].id,
            supplier_id=suppliers[sup_code].id,
            supplier_lot_code=f"SL-{bcode}",
            qr_token=make_qr_token(bcode, sku),
            manufactured_date=mfg_dt,
            expiry_date=exp_dt,
            received_at=recv_ts,
            unit_cost=cost,
            initial_qty=init_qty,
            qc_status=qc_st,
            status=st,
            notes=f"Lô mẫu {bcode} ({st})",
            created_by=users["staff_nhap"].id,
        )
        batches[bcode] = batch
        session.add(batch)

        target_bin = bins_by_zone[zcode][b_idx]
        batch_bins[bcode] = target_bin

        # Split stock across 2 bins for 12 RELEASED batches so we have ~48 inventory_stocks rows
        await session.flush()

        if on_hand > 0 and st == "RELEASED" and on_hand >= Decimal("700"):
            split_b = bins_by_zone[zcode][b_idx + 12]
            qty_b = Decimal("200")
            qty_a = on_hand - qty_b
            session.add(
                InventoryStock(
                    id=det_uuid(f"stk:{bcode}:A"),
                    warehouse_id=target_bin.warehouse_id,
                    bin_id=target_bin.id,
                    product_id=products[sku].id,
                    batch_id=batch.id,
                    qty_on_hand=qty_a,
                    qty_reserved=reserved,
                    qty_quarantined=Decimal("0"),
                    last_movement_at=recv_ts + timedelta(hours=3),
                )
            )
            session.add(
                InventoryStock(
                    id=det_uuid(f"stk:{bcode}:B"),
                    warehouse_id=split_b.warehouse_id,
                    bin_id=split_b.id,
                    product_id=products[sku].id,
                    batch_id=batch.id,
                    qty_on_hand=qty_b,
                    qty_reserved=Decimal("0"),
                    qty_quarantined=Decimal("0"),
                    last_movement_at=recv_ts + timedelta(hours=4),
                )
            )
        else:
            session.add(
                InventoryStock(
                    id=det_uuid(f"stk:{bcode}:A"),
                    warehouse_id=target_bin.warehouse_id,
                    bin_id=target_bin.id,
                    product_id=products[sku].id,
                    batch_id=batch.id,
                    qty_on_hand=on_hand,
                    qty_reserved=reserved,
                    qty_quarantined=quarantined,
                    last_movement_at=recv_ts + timedelta(hours=2),
                )
            )

        # Append lifecycle events for every batch (~140+ events total)
        stg_bin = bins_by_zone["Z-HCM-STG" if target_bin.warehouse_id == wh_hcm.id else "Z-HN-STG"][0]
        session.add(
            BatchEvent(
                id=det_uuid(f"ev:{bcode}:1"),
                batch_id=batch.id,
                event_type="RECEIVED",
                from_bin_id=None,
                to_bin_id=stg_bin.id,
                quantity_delta=init_qty,
                reference_type="INBOUND_ORDER",
                actor_id=users["staff_nhap"].id,
                event_metadata={"source": "seed", "supplier_lot": f"SL-{bcode}"},
                occurred_at=recv_ts,
            )
        )
        events_count += 1

        if qc_st in ("PASSED", "CONDITIONAL"):
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:2"),
                    batch_id=batch.id,
                    event_type="QC_PASSED" if qc_st == "PASSED" else "QC_CONDITIONAL",
                    from_bin_id=stg_bin.id,
                    to_bin_id=stg_bin.id,
                    quantity_delta=Decimal("0"),
                    reference_type="QC_INSPECTION",
                    actor_id=users["qc_vien"].id,
                    event_metadata={"qc_status": qc_st},
                    occurred_at=recv_ts + timedelta(hours=1),
                )
            )
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:3"),
                    batch_id=batch.id,
                    event_type="PUTAWAY",
                    from_bin_id=stg_bin.id,
                    to_bin_id=target_bin.id,
                    quantity_delta=init_qty,
                    reference_type="INBOUND_ORDER",
                    actor_id=users["staff_nhap"].id,
                    event_metadata={"target_bin": target_bin.code},
                    occurred_at=recv_ts + timedelta(hours=2),
                )
            )
            events_count += 2
        elif qc_st == "FAILED":
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:2"),
                    batch_id=batch.id,
                    event_type="QC_FAILED",
                    from_bin_id=stg_bin.id,
                    to_bin_id=target_bin.id,
                    quantity_delta=Decimal("0"),
                    reference_type="QC_INSPECTION",
                    actor_id=users["qc_vien"].id,
                    event_metadata={"reason": "Không đạt chỉ tiêu cảm quan/nhiệt độ"},
                    occurred_at=recv_ts + timedelta(hours=1),
                )
            )
            events_count += 1

        if reserved > 0:
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:4"),
                    batch_id=batch.id,
                    event_type="RESERVED",
                    from_bin_id=target_bin.id,
                    to_bin_id=target_bin.id,
                    quantity_delta=-reserved,
                    reference_type="OUTBOUND_ORDER",
                    actor_id=users["mgr_kho"].id,
                    event_metadata={"reserved_qty": str(reserved)},
                    occurred_at=t0_utc - timedelta(days=1),
                )
            )
            events_count += 1

        if st == "EXPIRED":
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:5"),
                    batch_id=batch.id,
                    event_type="QUARANTINED",
                    from_bin_id=target_bin.id,
                    to_bin_id=target_bin.id,
                    quantity_delta=Decimal("0"),
                    reference_type="SYSTEM_EXPIRY",
                    actor_id=users["admin_sys"].id,
                    event_metadata={"reason": "Auto-expired per BR-10"},
                    occurred_at=t0_utc - timedelta(days=1),
                )
            )
            events_count += 1
        elif st == "RECALLED":
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:5"),
                    batch_id=batch.id,
                    event_type="RECALL_HOLD",
                    from_bin_id=target_bin.id,
                    to_bin_id=target_bin.id,
                    quantity_delta=Decimal("0"),
                    reference_type="BATCH_RECALL",
                    actor_id=users["qc_vien"].id,
                    event_metadata={"step": "INITIATED"},
                    occurred_at=t0_utc - timedelta(days=3),
                )
            )
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:6"),
                    batch_id=batch.id,
                    event_type="RECALLED",
                    from_bin_id=target_bin.id,
                    to_bin_id=target_bin.id,
                    quantity_delta=Decimal("0"),
                    reference_type="BATCH_RECALL",
                    actor_id=users["mgr_kho"].id,
                    event_metadata={"step": "APPROVED"},
                    occurred_at=t0_utc - timedelta(days=2),
                )
            )
            events_count += 2
        elif st == "DEPLETED":
            session.add(
                BatchEvent(
                    id=det_uuid(f"ev:{bcode}:5"),
                    batch_id=batch.id,
                    event_type="DISPATCHED",
                    from_bin_id=target_bin.id,
                    to_bin_id=None,
                    quantity_delta=-init_qty,
                    reference_type="OUTBOUND_ORDER",
                    actor_id=users["staff_xuat"].id,
                    event_metadata={"status": "DEPLETED"},
                    occurred_at=recv_ts + timedelta(days=15),
                )
            )
            events_count += 1

    # ------------------------------------------------------------------
    # 4. GROUP D: Inbound Orders (10 total; 8 COMPLETED/PUTAWAY = 24,000)
    # ------------------------------------------------------------------
    inbound_spec = [
        ("INB-202609-001", wh_hcm, "SUP-PHARMA-01", "COMPLETED", 85, [("SKU-PHM-001", Decimal("1500"), "LOT-202609-001"), ("SKU-PHM-002", Decimal("1500"), "LOT-202609-002")]),
        ("INB-202609-002", wh_hcm, "SUP-FMCG-03", "COMPLETED", 80, [("SKU-AMB-001", Decimal("2000"), "LOT-202609-034"), ("SKU-AMB-002", Decimal("1500"), "LOT-202610-010")]),
        ("INB-202609-003", wh_hn, "SUP-FMCG-03", "COMPLETED", 72, [("SKU-AMB-001", Decimal("1800"), "LOT-202609-016"), ("SKU-AMB-004", Decimal("1700"), "LOT-202609-035")]),
        ("INB-202610-004", wh_hcm, "SUP-COLD-02", "COMPLETED", 55, [("SKU-FRZ-001", Decimal("1500"), "LOT-202610-006"), ("SKU-FRZ-002", Decimal("1500"), "LOT-202610-007")]),
        ("INB-202610-005", wh_hcm, "SUP-PHARMA-01", "COMPLETED", 50, [("SKU-PHM-003", Decimal("1800"), "LOT-202609-003"), ("SKU-PHM-004", Decimal("1200"), "LOT-202609-004")]),
        ("INB-202610-006", wh_hn, "SUP-FMCG-03", "COMPLETED", 42, [("SKU-AMB-002", Decimal("1500"), "LOT-202610-017"), ("SKU-AMB-006", Decimal("1500"), "LOT-202610-019")]),
        ("INB-202611-007", wh_hcm, "SUP-PACK-05", "COMPLETED", 25, [("SKU-PCK-001", Decimal("1800"), "LOT-202611-014"), ("SKU-PCK-002", Decimal("1200"), "LOT-202611-015")]),
        ("INB-202611-008", wh_hn, "SUP-PACK-05", "PUTAWAY", 15, [("SKU-PCK-003", Decimal("1100"), "LOT-202611-021"), ("SKU-PCK-004", Decimal("900"), "LOT-202611-022")]),
        # Non-completed (not counted in 24,000 accepted_qty):
        ("INB-202611-009", wh_hcm, "SUP-PHARMA-01", "QC_PENDING", 2, [("SKU-PHM-001", Decimal("350"), "LOT-202611-023")]),
        ("INB-202611-010", wh_hn, "SUP-CHEM-04", "CANCELLED", 5, [("SKU-HAZ-002", Decimal("200"), None)]),
    ]
    # Sum of accepted_qty for 8 COMPLETED/PUTAWAY orders:
    # 3000 + 3500 + 3500 + 3000 + 3000 + 3000 + 3000 + 2000 = 24,000!
    for ocode, wh, sup_code, st, days_ago, items in inbound_spec:
        total_amt = sum(qty * Decimal("200000.00") for _s, qty, _b in items)
        io = InboundOrder(
            id=det_uuid(f"inb:{ocode}"),
            order_code=ocode,
            warehouse_id=wh.id,
            supplier_id=suppliers[sup_code].id,
            status=st,
            expected_date=t0_date - timedelta(days=days_ago),
            received_at=(t0_utc - timedelta(days=days_ago)) if st != "CANCELLED" else None,
            total_amount=total_amt,
            notes=f"Phiếu nhập {ocode}",
            created_by=users["ctrl_tonkho"].id,
            approved_by=users["mgr_kho"].id if st != "CANCELLED" else None,
        )
        session.add(io)
        await session.flush()
        for idx, (sku, qty, bcode) in enumerate(items):
            is_completed_or_putaway = st in ("COMPLETED", "PUTAWAY")
            rec_qty = qty if st != "CANCELLED" else Decimal("0")
            acc_qty = qty if is_completed_or_putaway else Decimal("0")
            session.add(
                InboundOrderItem(
                    id=det_uuid(f"inbi:{ocode}:{idx}"),
                    inbound_order_id=io.id,
                    product_id=products[sku].id,
                    expected_qty=qty,
                    received_qty=rec_qty,
                    accepted_qty=acc_qty,
                    rejected_qty=Decimal("0"),
                    unit_price=Decimal("200000.00"),
                    batch_id=batches[bcode].id if bcode else None,
                    target_bin_id=batch_bins[bcode].id if bcode else None,
                )
            )

    # ------------------------------------------------------------------
    # 5. GROUP D: 12 Sales Orders + 12 Outbound Orders (7 DISPATCHED = 5,380) + Pick Tasks
    # ------------------------------------------------------------------
    # 7 DISPATCHED picked_qty: 900 + 800 + 750 + 830 + 700 + 750 + 650 = 5,380!
    outbound_spec = [
        ("SO-202609-001", "OUT-202609-001", wh_hcm, "Bệnh viện Chợ Rẫy", "CUS-BVCR", "HIGH", "DELIVERED", "DISPATCHED", 70, "SKU-PHM-001", "LOT-202609-001", Decimal("900"), Decimal("900"), Decimal("900")),
        ("SO-202609-002", "OUT-202609-002", wh_hcm, "Hệ thống Nhà thuốc Long Châu", "CUS-NTLC", "NORMAL", "DELIVERED", "DISPATCHED", 62, "SKU-AMB-001", "LOT-202609-034", Decimal("800"), Decimal("800"), Decimal("800")),
        ("SO-202610-003", "OUT-202610-003", wh_hn, "Bệnh viện Bạch Mai", "CUS-BVBM", "URGENT", "DELIVERED", "DISPATCHED", 50, "SKU-AMB-004", "LOT-202609-035", Decimal("750"), Decimal("750"), Decimal("750")),
        ("SO-202610-004", "OUT-202610-004", wh_hcm, "Chuỗi Siêu thị Co.opmart", "CUS-COOP", "NORMAL", "SHIPPED", "DISPATCHED", 40, "SKU-FRZ-001", "LOT-202610-006", Decimal("830"), Decimal("830"), Decimal("830")),
        ("SO-202610-005", "OUT-202610-005", wh_hn, "Hệ thống WinMart Miền Bắc", "CUS-WINM", "HIGH", "SHIPPED", "DISPATCHED", 32, "SKU-AMB-002", "LOT-202610-017", Decimal("700"), Decimal("700"), Decimal("700")),
        ("SO-202611-006", "OUT-202611-006", wh_hcm, "Trung tâm Phân phối Y Dược HCM", "CUS-YDHCM", "NORMAL", "SHIPPED", "DISPATCHED", 20, "SKU-PHM-003", "LOT-202609-003", Decimal("750"), Decimal("750"), Decimal("750")),
        ("SO-202611-007", "OUT-202611-007", wh_hcm, "Công ty Logistics Việt Phát", "CUS-VPLOG", "LOW", "SHIPPED", "DISPATCHED", 12, "SKU-PCK-001", "LOT-202609-036", Decimal("650"), Decimal("650"), Decimal("650")),
        # Active / In-progress / Draft / Cancelled (5 orders)
        ("SO-202611-008", "OUT-202611-008", wh_hcm, "Bệnh viện Đại học Y Dược", "CUS-UMC", "URGENT", "PICKING", "PICKING", 2, "SKU-PHM-001", "LOT-202609-001", Decimal("250"), Decimal("250"), Decimal("150")),
        ("SO-202611-009", "OUT-202611-009", wh_hcm, "Siêu thị AEON Mall Tân Phú", "CUS-AEON", "HIGH", "ALLOCATED", "ALLOCATED", 1, "SKU-AMB-001", "LOT-202610-009", Decimal("300"), Decimal("300"), Decimal("0")),
        ("SO-202611-010", "OUT-202611-010", wh_hn, "Bệnh viện Việt Đức", "CUS-BVVD", "HIGH", "ALLOCATED", "ALLOCATED", 1, "SKU-AMB-001", "LOT-202609-016", Decimal("250"), Decimal("250"), Decimal("0")),
        ("SO-202612-011", "OUT-202612-011", wh_hn, "Nhà thuốc Pharmacity HN", "CUS-PHMC", "NORMAL", "CONFIRMED", "DRAFT", 0, "SKU-AMB-008", "LOT-202611-020", Decimal("150"), Decimal("0"), Decimal("0")),
        ("SO-202611-012", "OUT-202611-012", wh_hcm, "Khách hàng Hủy Đơn Demo", "CUS-CNCL", "LOW", "CANCELLED", "CANCELLED", 8, "SKU-AMB-002", "LOT-202610-010", Decimal("100"), Decimal("0"), Decimal("0")),
    ]

    sales_orders_map: dict[str, SalesOrder] = {}
    outbound_orders_map: dict[str, OutboundOrder] = {}
    for (
        so_code, out_code, wh, cname, ccode, prio, so_st, out_st, days_ago,
        sku, bcode, req_qty, alloc_qty, pick_qty
    ) in outbound_spec:
        unit_p = Decimal("350000.00")
        so = SalesOrder(
            id=det_uuid(f"so:{so_code}"),
            order_code=so_code,
            customer_name=cname,
            customer_code=ccode,
            customer_phone="02839998888",
            shipping_address=f"Địa chỉ giao hàng {cname}",
            warehouse_id=wh.id,
            priority=prio,
            status=so_st,
            order_date=t0_utc - timedelta(days=days_ago + 1),
            due_date=t0_date - timedelta(days=days_ago - 2),
            total_amount=req_qty * unit_p,
            created_by=users["ctrl_tonkho"].id,
        )
        sales_orders_map[so_code] = so
        session.add(so)
        await session.flush()

        soi = SalesOrderItem(
            id=det_uuid(f"soi:{so_code}:0"),
            sales_order_id=so.id,
            product_id=products[sku].id,
            ordered_qty=req_qty,
            allocated_qty=alloc_qty,
            shipped_qty=pick_qty if out_st == "DISPATCHED" else Decimal("0"),
            unit_price=unit_p,
        )
        session.add(soi)
        await session.flush()

        oo = OutboundOrder(
            id=det_uuid(f"out:{out_code}"),
            order_code=out_code,
            warehouse_id=wh.id,
            sales_order_id=so.id,
            picking_strategy=products[sku].tracking_strategy,
            status=out_st,
            requested_by=users["ctrl_tonkho"].id,
            approved_by=users["mgr_kho"].id if out_st not in ("DRAFT", "CANCELLED") else None,
            dispatched_at=(t0_utc - timedelta(days=days_ago)) if out_st == "DISPATCHED" else None,
            notes=f"Phiếu xuất {out_code}",
        )
        outbound_orders_map[out_code] = oo
        session.add(oo)
        await session.flush()

        ooi = OutboundOrderItem(
            id=det_uuid(f"ooi:{out_code}:0"),
            outbound_order_id=oo.id,
            sales_order_item_id=soi.id,
            product_id=products[sku].id,
            batch_id=batches[bcode].id,
            requested_qty=req_qty,
            allocated_qty=alloc_qty,
            picked_qty=pick_qty,
            unit_price=unit_p,
        )
        session.add(ooi)
        await session.flush()

        if out_st in ("DISPATCHED", "PICKING", "ALLOCATED"):
            pt_status = "COMPLETED" if out_st == "DISPATCHED" else ("SHORT_PICKED" if out_st == "PICKING" else "PENDING")
            session.add(
                PickTask(
                    id=det_uuid(f"pt:{out_code}:1"),
                    task_code=f"PCK-{out_code.split('-', 1)[1]}",
                    outbound_order_id=oo.id,
                    outbound_item_id=ooi.id,
                    bin_id=batch_bins[bcode].id,
                    batch_id=batches[bcode].id,
                    sequence_order=1,
                    qty_to_pick=alloc_qty,
                    qty_picked=pick_qty,
                    assigned_to=users["staff_xuat"].id,
                    status=pt_status,
                    started_at=t0_utc - timedelta(days=days_ago, hours=3) if pt_status != "PENDING" else None,
                    completed_at=t0_utc - timedelta(days=days_ago, hours=1) if pt_status in ("COMPLETED", "SHORT_PICKED") else None,
                )
            )

    # ------------------------------------------------------------------
    # 6. GROUP D: 6 Stock Transfers (Intra, Inter IN_TRANSIT, Rebalance, Variance)
    # ------------------------------------------------------------------
    transfers_spec = [
        ("TRF-202610-001", wh_hcm, wh_hcm, "INTRA_WAREHOUSE", "COMPLETED", "Tối ưu khoảng cách cửa xuất", "SKU-AMB-001", "LOT-202610-009", bins_by_zone["Z-HCM-AMB"][0], bins_by_zone["Z-HCM-AMB"][10], Decimal("100"), Decimal("100")),
        ("TRF-202610-002", wh_hcm, wh_hn, "INTER_WAREHOUSE", "COMPLETED", "Điều phối hàng sang miền Bắc", "SKU-AMB-002", "LOT-202610-010", bins_by_zone["Z-HCM-AMB"][1], bins_by_zone["Z-HN-AMB"][10], Decimal("150"), Decimal("145")),  # Variance!
        ("TRF-202611-003", wh_hcm, wh_hn, "INTER_WAREHOUSE", "IN_TRANSIT", "Bổ sung tồn kho Hà Nội", "SKU-AMB-004", "LOT-202611-012", bins_by_zone["Z-HCM-AMB"][3], bins_by_zone["Z-HN-AMB"][11], Decimal("150"), Decimal("0")),
        ("TRF-202611-004", wh_hcm, wh_hcm, "REBALANCE", "APPROVED", "Áp dụng đề xuất tối ưu Slotting", "SKU-AMB-005", "LOT-202611-013", bins_by_zone["Z-HCM-AMB"][4], bins_by_zone["Z-HCM-AMB"][11], Decimal("50"), Decimal("0")),
        ("TRF-202611-005", wh_hn, wh_hn, "INTRA_WAREHOUSE", "DRAFT", "Chuyển sang tầng ergonomic", "SKU-AMB-008", "LOT-202611-020", bins_by_zone["Z-HN-AMB"][4], bins_by_zone["Z-HN-AMB"][12], Decimal("80"), Decimal("0")),
        ("TRF-202610-006", wh_hn, wh_hcm, "INTER_WAREHOUSE", "CANCELLED", "Hủy điều chuyển do đủ hàng HCM", "SKU-PCK-003", "LOT-202611-021", bins_by_zone["Z-HN-AMB"][5], bins_by_zone["Z-HCM-AMB"][12], Decimal("60"), Decimal("0")),
    ]
    transfers_map: dict[str, StockTransfer] = {}
    for tcode, swh, dwh, ttype, tst, reason, sku, bcode, fbin, tbin, qty, rqty in transfers_spec:
        trf = StockTransfer(
            id=det_uuid(f"trf:{tcode}"),
            transfer_code=tcode,
            source_warehouse_id=swh.id,
            dest_warehouse_id=dwh.id,
            transfer_type=ttype,
            status=tst,
            reason=reason,
            requested_by=users["ctrl_tonkho"].id,
            approved_by=users["mgr_kho"].id if tst not in ("DRAFT", "CANCELLED") else None,
            executed_by=users["staff_xuat"].id if tst in ("IN_TRANSIT", "COMPLETED") else None,
            completed_at=(t0_utc - timedelta(days=10)) if tst == "COMPLETED" else None,
        )
        transfers_map[tcode] = trf
        session.add(trf)
        await session.flush()
        session.add(
            StockTransferItem(
                id=det_uuid(f"trfi:{tcode}:0"),
                transfer_id=trf.id,
                product_id=products[sku].id,
                batch_id=batches[bcode].id,
                from_bin_id=fbin.id,
                to_bin_id=tbin.id,
                quantity=qty,
                received_qty=rqty,
            )
        )

    # ------------------------------------------------------------------
    # 7. GROUP D: 12 Quality Inspections (7 PASS, 2 CONDITIONAL_PASS, 3 FAIL -> 9/12 = 75.00%)
    # ------------------------------------------------------------------
    qc_spec = [
        ("QC-202609-001", "LOT-202609-001", wh_hcm, "INBOUND", Decimal("1000"), Decimal("1000"), Decimal("0"), "PASS", False),
        ("QC-202609-002", "LOT-202609-002", wh_hcm, "INBOUND", Decimal("1000"), Decimal("1000"), Decimal("0"), "PASS", False),
        ("QC-202609-003", "LOT-202609-003", wh_hcm, "INBOUND", Decimal("1200"), Decimal("1200"), Decimal("0"), "PASS", False),
        ("QC-202609-004", "LOT-202609-004", wh_hcm, "INBOUND", Decimal("600"), Decimal("600"), Decimal("0"), "PASS", False),
        ("QC-202610-005", "LOT-202610-005", wh_hcm, "INBOUND", Decimal("800"), Decimal("800"), Decimal("0"), "PASS", False),
        ("QC-202610-006", "LOT-202610-006", wh_hcm, "INBOUND", Decimal("800"), Decimal("800"), Decimal("0"), "PASS", False),
        ("QC-202610-007", "LOT-202610-007", wh_hcm, "INBOUND", Decimal("600"), Decimal("600"), Decimal("0"), "PASS", False),
        ("QC-202610-008", "LOT-202610-008", wh_hcm, "INBOUND", Decimal("700"), Decimal("650"), Decimal("50"), "CONDITIONAL_PASS", True),  # Overridden!
        ("QC-202611-009", "LOT-202611-029", wh_hn, "INBOUND", Decimal("200"), Decimal("150"), Decimal("50"), "CONDITIONAL_PASS", False),
        ("QC-202610-010", "LOT-202610-027", wh_hcm, "INBOUND", Decimal("250"), Decimal("0"), Decimal("250"), "FAIL", False),
        ("QC-202611-011", "LOT-202611-028", wh_hcm, "INBOUND", Decimal("200"), Decimal("0"), Decimal("200"), "FAIL", False),
        ("QC-202611-012", "LOT-202610-032", wh_hcm, "COMPLAINT", Decimal("250"), Decimal("0"), Decimal("250"), "FAIL", False),
    ]
    for idx, (qcode, bcode, wh, rtype, iqty, pqty, fqty, res, has_override) in enumerate(qc_spec):
        session.add(
            QualityInspection(
                id=det_uuid(f"qc:{qcode}"),
                inspection_code=qcode,
                batch_id=batches[bcode].id,
                warehouse_id=wh.id,
                bin_id=batch_bins[bcode].id,
                reference_type=rtype,
                inspected_qty=iqty,
                passed_qty=pqty,
                failed_qty=fqty,
                result=res,
                checklist_json={
                    "packaging_intact": res != "FAIL",
                    "temperature_within_spec": res != "FAIL",
                    "label_legible": True,
                },
                notes=f"Kết quả kiểm định {qcode}: {res}",
                inspector_id=users["qc_vien"].id,
                overridden_by=users["mgr_kho"].id if has_override else None,
                override_reason="Quản lý phê duyệt tách phần đạt chuẩn sau kiểm định bổ sung" if has_override else None,
                overridden_at=(t0_utc - timedelta(days=45)) if has_override else None,
                inspected_at=t0_utc - timedelta(days=60 - idx * 4),
            )
        )

    # ------------------------------------------------------------------
    # 8. GROUP C: 5 Inventory Adjustments (3 APPROVED summing to -120) + 2 Batch Recalls
    # ------------------------------------------------------------------
    adjustments_spec = [
        ("ADJ-202610-001", "LOT-202610-009", "DAMAGE", Decimal("1150"), Decimal("1100"), Decimal("-50"), "Vỡ 50 thùng khi bốc xếp", "APPROVED", True),
        ("ADJ-202610-002", "LOT-202610-010", "LOSS", Decimal("940"), Decimal("900"), Decimal("-40"), "Hao hụt kiểm kê định kỳ tháng 10", "APPROVED", True),
        ("ADJ-202611-003", "LOT-202610-017", "CYCLE_COUNT", Decimal("780"), Decimal("750"), Decimal("-30"), "Chênh lệch kiểm kê chu kỳ HN", "APPROVED", True),
        ("ADJ-202611-004", "LOT-202611-012", "CORRECTION", Decimal("1100"), Decimal("1120"), Decimal("20"), "Đang chờ duyệt điều chỉnh dư", "PENDING", False),
        ("ADJ-202611-005", "LOT-202611-014", "CYCLE_COUNT", Decimal("900"), Decimal("880"), Decimal("-20"), "Từ chối do kiểm đếm lại khớp sổ", "REJECTED", True),
    ]
    for acode, bcode, atype, sqty, cqty, dqty, reason, ast, has_approver in adjustments_spec:
        b = batches[bcode]
        bn = batch_bins[bcode]
        session.add(
            InventoryAdjustment(
                id=det_uuid(f"adj:{acode}"),
                adjustment_code=acode,
                warehouse_id=bn.warehouse_id,
                bin_id=bn.id,
                batch_id=b.id,
                product_id=b.product_id,
                adjustment_type=atype,
                system_qty=sqty,
                counted_qty=cqty,
                delta_qty=dqty,
                reason=reason,
                status=ast,
                requested_by=users["ctrl_tonkho"].id,
                approved_by=users["mgr_kho"].id if has_approver else None,
                approved_at=(t0_utc - timedelta(days=15)) if has_approver else None,
            )
        )

    # 2 Batch Recalls + Impacts
    rcl1 = BatchRecall(
        id=det_uuid("rcl:RCL-202611-001"),
        recall_code="RCL-202611-001",
        batch_id=batches["LOT-202610-032"].id,
        severity="CRITICAL",
        reason="Phát hiện sai lệch hoạt chất từ nhà sản xuất trên lô Amoxicillin LOT-202610-032",
        status="CONTAINED",
        initiated_by=users["qc_vien"].id,
        approved_by=users["mgr_kho"].id,
        initiated_at=t0_utc - timedelta(days=3),
    )
    rcl2 = BatchRecall(
        id=det_uuid("rcl:RCL-202611-002"),
        recall_code="RCL-202611-002",
        batch_id=batches["LOT-202610-033"].id,
        severity="HIGH",
        reason="Cảnh báo đứt gãy chuỗi lạnh trong vận chuyển lô Tôm Sú LOT-202610-033",
        status="IN_PROGRESS",
        initiated_by=users["qc_vien"].id,
        approved_by=users["mgr_kho"].id,
        initiated_at=t0_utc - timedelta(days=2),
    )
    session.add_all([rcl1, rcl2])
    await session.flush()

    session.add_all([
        BatchRecallImpact(
            id=det_uuid("rcli:1:1"),
            recall_id=rcl1.id,
            impact_type="BIN_STOCK",
            reference_id=det_uuid("stk:LOT-202610-032:A"),
            bin_id=batch_bins["LOT-202610-032"].id,
            affected_qty=Decimal("250"),
            action_taken="QUARANTINED",
        ),
        BatchRecallImpact(
            id=det_uuid("rcli:1:2"),
            recall_id=rcl1.id,
            impact_type="OUTBOUND_ORDER",
            reference_id=outbound_orders_map["OUT-202611-006"].id,
            bin_id=None,
            affected_qty=Decimal("150"),
            action_taken="CUSTOMER_NOTIFIED",
        ),
        BatchRecallImpact(
            id=det_uuid("rcli:2:1"),
            recall_id=rcl2.id,
            impact_type="BIN_STOCK",
            reference_id=det_uuid("stk:LOT-202610-033:A"),
            bin_id=batch_bins["LOT-202610-033"].id,
            affected_qty=Decimal("200"),
            action_taken="QUARANTINED",
        ),
    ])

    # ------------------------------------------------------------------
    # 9. GROUP E: Alerts, Optimization Runs, Audit Logs, System Settings
    # ------------------------------------------------------------------
    alerts_spec = [
        ("ALT-202612-001", "RECALL", "CRITICAL", wh_hcm.id, batch_bins["LOT-202610-032"].id, products["SKU-PHM-003"].id, batches["LOT-202610-032"].id, "Thu hồi khẩn cấp lô LOT-202610-032", "Đã phong tỏa 250 hộp tại khu cách ly HCM.", "OPEN", "WAREHOUSE_MANAGER"),
        ("ALT-202612-002", "EXPIRED", "HIGH", wh_hcm.id, batch_bins["LOT-202609-030"].id, products["SKU-PHM-002"].id, batches["LOT-202609-030"].id, "Lô LOT-202609-030 đã hết hạn sử dụng", "Hệ thống tự động khóa 200 hộp sang cách ly (BR-10).", "OPEN", "INVENTORY_CONTROLLER"),
        ("ALT-202612-003", "EXPIRING_SOON", "WARNING", wh_hcm.id, batch_bins["LOT-202609-001"].id, products["SKU-PHM-001"].id, batches["LOT-202609-001"].id, "Lô LOT-202609-001 sắp hết hạn (còn 12 ngày)", "Ưu tiên xuất kho theo chiến lược FEFO.", "OPEN", "WAREHOUSE_MANAGER"),
        ("ALT-202612-004", "QC_FAIL", "HIGH", wh_hcm.id, batch_bins["LOT-202610-027"].id, products["SKU-PHM-006"].id, batches["LOT-202610-027"].id, "Lô LOT-202610-027 không đạt QC", "250 hộp đang bị cách ly tại khu Quarantine HCM.", "ACKNOWLEDGED", "QC_INSPECTOR"),
        ("ALT-202612-005", "LOW_STOCK", "WARNING", wh_hn.id, None, products["SKU-HAZ-003"].id, None, "Tồn kho khả dụng SKU-HAZ-003 dưới ngưỡng tối thiểu", "Cần lập đơn đặt hàng bổ sung cho kho Hà Nội.", "OPEN", "INVENTORY_CONTROLLER"),
        ("ALT-202612-006", "TRANSFER_VARIANCE", "HIGH", wh_hn.id, bins_by_zone["Z-HN-AMB"][10].id, products["SKU-AMB-002"].id, batches["LOT-202610-010"].id, "Hao hụt 5 thùng trên lệnh TRF-202610-002", "Xuất 150 thùng, thực nhận 145 thùng tại Hà Nội.", "RESOLVED", "WAREHOUSE_MANAGER"),
    ]
    for acode, atype, sev, whid, bid, pid, batid, title, msg, ast, trole in alerts_spec:
        al = Alert(
            id=det_uuid(f"alt:{acode}"),
            alert_code=acode,
            alert_type=atype,
            severity=sev,
            warehouse_id=whid,
            bin_id=bid,
            product_id=pid,
            batch_id=batid,
            title=title,
            message=msg,
            status=ast,
            target_role_code=trole,
            resolved_at=(t0_utc - timedelta(days=5)) if ast == "RESOLVED" else None,
        )
        session.add(al)
        await session.flush()
        session.add(
            AlertDelivery(
                alert_id=al.id,
                user_id=users["mgr_kho"].id,
                is_read=(ast != "OPEN"),
                read_at=(t0_utc - timedelta(hours=1)) if ast != "OPEN" else None,
                acknowledged_at=(t0_utc - timedelta(hours=1)) if ast in ("ACKNOWLEDGED", "RESOLVED") else None,
            )
        )

    # 2 Optimization Runs + Recommendations
    opt1 = OptimizationRun(
        id=det_uuid("opt:OPT-SLOT-001"),
        run_code="OPT-SLOT-001",
        warehouse_id=wh_hcm.id,
        algorithm_type="SLOTTING",
        status="APPLIED",
        input_params={"abc_weight": 0.6, "ergonomic_bonus": 0.25, "dock_proximity_weight": 0.15},
        summary_metrics={"distance_saved_pct": 18.4, "moves_recommended": 2},
        triggered_by=users["mgr_kho"].id,
        started_at=t0_utc - timedelta(days=5),
        completed_at=t0_utc - timedelta(days=5) + timedelta(seconds=3),
    )
    opt2 = OptimizationRun(
        id=det_uuid("opt:OPT-RISK-001"),
        run_code="OPT-RISK-001",
        warehouse_id=wh_hcm.id,
        algorithm_type="ANOMALY_RISK",
        status="COMPLETED",
        input_params={"ewma_alpha": 0.3, "horizon_days": 14},
        summary_metrics={"stockout_risk_skus": 2, "expiry_risk_batches": 4},
        triggered_by=users["ctrl_tonkho"].id,
        started_at=t0_utc - timedelta(days=1),
        completed_at=t0_utc - timedelta(days=1) + timedelta(seconds=2),
    )
    session.add_all([opt1, opt2])
    await session.flush()

    session.add_all([
        OptimizationRecommendation(
            id=det_uuid("optrec:1"),
            run_id=opt1.id,
            recommendation_type="SLOTTING_MOVE",
            product_id=products["SKU-AMB-005"].id,
            batch_id=batches["LOT-202611-013"].id,
            from_bin_id=bins_by_zone["Z-HCM-AMB"][4].id,
            to_bin_id=bins_by_zone["Z-HCM-AMB"][11].id,
            quantity=Decimal("50"),
            score_delta=Decimal("14.2500"),
            rationale="Di chuyển SKU tần suất xuất cao về tầng ergonomic gần cửa xuất.",
            payload={"estimated_distance_reduction_m": 12.5},
            approval_status="APPLIED",
            applied_transfer_id=transfers_map["TRF-202611-004"].id,
        ),
        OptimizationRecommendation(
            id=det_uuid("optrec:2"),
            run_id=opt2.id,
            recommendation_type="RISK_ALERT",
            product_id=products["SKU-PHM-001"].id,
            batch_id=batches["LOT-202609-001"].id,
            from_bin_id=batch_bins["LOT-202609-001"].id,
            to_bin_id=None,
            quantity=None,
            score_delta=Decimal("0.8800"),
            rationale="Lô LOT-202609-001 còn 12 ngày hạn dùng, cần ưu tiên FEFO.",
            payload={"days_to_expiry": 12, "risk_score": 0.88},
            approval_status="PENDING",
        ),
    ])

    # Audit Logs (append-only)
    session.add_all([
        AuditLog(
            id=det_uuid("aud:1"),
            actor_id=users["admin_sys"].id,
            actor_role="SUPER_ADMIN",
            action="CREATE",
            entity_type="warehouses",
            entity_id=str(wh_hcm.id),
            old_values=None,
            new_values={"code": "WH-HCM-01", "name": "Kho Trung Tâm TP.HCM"},
            ip_address="127.0.0.1",
            request_id="seed-init-001",
        ),
        AuditLog(
            id=det_uuid("aud:2"),
            actor_id=users["mgr_kho"].id,
            actor_role="WAREHOUSE_MANAGER",
            action="RECALL_APPROVE",
            entity_type="batch_recalls",
            entity_id=str(rcl1.id),
            old_values={"status": "OPEN"},
            new_values={"status": "CONTAINED", "approved_by": str(users["mgr_kho"].id)},
            ip_address="10.0.0.15",
            request_id="seed-rcl-001",
        ),
        AuditLog(
            id=det_uuid("aud:3"),
            actor_id=users["mgr_kho"].id,
            actor_role="WAREHOUSE_MANAGER",
            action="QC_OVERRIDE",
            entity_type="quality_inspections",
            entity_id=str(det_uuid("qc:QC-202610-008")),
            old_values={"result": "FAIL"},
            new_values={"result": "CONDITIONAL_PASS", "passed_qty": 650, "failed_qty": 50},
            ip_address="10.0.0.15",
            request_id="seed-qc-008",
        ),
    ])

    # System Settings (non-sensitive & sensitive split per MOD-18)
    settings_def = [
        ("enforce_maker_checker", True, "SECURITY", "Bắt buộc phân tách trách nhiệm Maker-Checker (BR-15)", True),
        ("jwt_access_expire_minutes", 15, "SECURITY", "Thời hạn JWT Access Token (phút)", True),
        ("inbound_over_tolerance_pct", 0.05, "INBOUND", "Dung sai nhận dư tối đa khi nhập kho (BR-12)", False),
        ("expiry_warning_days", 30, "ALERTING", "Số ngày cảnh báo lô hàng sắp hết hạn", False),
        ("default_picking_strategy", "FEFO", "OUTBOUND", "Chiến lược xuất kho mặc định toàn hệ thống", False),
        ("bin_full_threshold_pct", 99, "INVENTORY", "Ngưỡng % sức chứa tự động đánh dấu Bin FULL (BR-05)", False),
        ("display_timezone", "Asia/Ho_Chi_Minh", "UI_FORMAT", "Múi giờ hiển thị giao diện và báo cáo (BR-23)", False),
        ("company_name", "SmartWMS Enterprise Logistics JSC", "UI_FORMAT", "Tên doanh nghiệp hiển thị trên biểu mẫu in", False),
        ("require_scan_verification", False, "OPERATIONS", "Bắt buộc xác thực quét Barcode/QR khi vận hành kho (M1)", False),
        ("overstock_dos_threshold", 120, "INVENTORY", "Ngưỡng số ngày tồn kho (DoS) cảnh báo tồn dư thừa (M2)", False),
        ("remember_me_enabled", True, "SECURITY", "Cho phép tính năng Ghi nhớ đăng nhập dài hạn trên trình duyệt", True),
        ("remember_me_expire_days", 30, "SECURITY", "Số ngày hiệu lực phiên Ghi nhớ đăng nhập (1–90 ngày)", True),
        (
            "remember_me_allowed_roles",
            ["SUPER_ADMIN", "WAREHOUSE_MANAGER"],
            "SECURITY",
            "Danh sách vai trò được phép dùng Ghi nhớ đăng nhập 30 ngày (tắt cho nhân viên vận hành kho)",
            True,
        ),
    ]
    for key, val, cat, desc, is_sens in settings_def:
        session.add(
            SystemSetting(
                key=key,
                value=val,
                category=cat,
                description=desc,
                is_sensitive=is_sens,
                updated_by=users["admin_sys"].id,
            )
        )

    # Populate M2 Product standard_cost from seeded batches & baseline ProductWarehousePolicies
    cost_by_sku: dict[str, Decimal] = {}
    for b_row in batches_spec:
        cost_by_sku[b_row[1]] = b_row[6]
    svc_level_by_abc = {"A": Decimal("0.990"), "B": Decimal("0.950"), "C": Decimal("0.900")}
    for sku, prod_obj in products.items():
        if sku in cost_by_sku:
            prod_obj.standard_cost = cost_by_sku[sku]
        else:
            prod_obj.standard_cost = Decimal("150000.00")
        if prod_obj.storage_type in ("COLD", "FROZEN"):
            prod_obj.shelf_life_days = 180
            prod_obj.min_outbound_shelf_life_days = 15
        for wh_obj in (wh_hcm, wh_hn):
            session.add(
                ProductWarehousePolicy(
                    id=det_uuid(f"pwp:{wh_obj.code}:{sku}"),
                    warehouse_id=wh_obj.id,
                    product_id=prod_obj.id,
                    abc_class=prod_obj.abc_class,
                    xyz_class="Y",
                    target_service_level=svc_level_by_abc.get(prod_obj.abc_class, Decimal("0.950")),
                    lead_time_days=prod_obj.lead_time_days,
                    lead_time_stddev_days=Decimal("1.50"),
                    safety_stock_computed=prod_obj.safety_stock,
                    rop_computed=prod_obj.reorder_point,
                    min_stock_level=prod_obj.min_stock_level,
                    max_stock_level=max(prod_obj.reorder_point * Decimal("3"), Decimal("1000.000")),
                    moq=Decimal("50.000"),
                    order_multiple=Decimal("10.000"),
                )
            )

    # Seed M3 Supplier-Product preferred catalog entries (zero stock impact)
    supplier_list = [suppliers[k] for k in sorted(suppliers.keys())]
    for idx, sku in enumerate(sorted(products.keys())):
        prod_obj = products[sku]
        pref_sup = supplier_list[idx % len(supplier_list)]
        session.add(
            SupplierProduct(
                id=det_uuid(f"sp:{pref_sup.code}:{sku}"),
                supplier_id=pref_sup.id,
                product_id=prod_obj.id,
                supplier_sku=f"{pref_sup.code}-{sku}"[:64],
                unit_price=prod_obj.standard_cost if prod_obj.standard_cost > 0 else Decimal("150000.00"),
                moq=Decimal("50.000"),
                order_multiple=Decimal("10.000"),
                lead_time_days=prod_obj.lead_time_days,
                is_preferred=True,
                is_active=True,
            )
        )

    # Seed M3 Default Multi-Level Approval Rules
    session.add_all(
        [
            ApprovalRule(
                id=det_uuid("apr_rule:pr_std"),
                name="Phê duyệt PR tiêu chuẩn (≤ 50 triệu VND)",
                entity_type="PURCHASE_REQUISITION",
                min_amount_vnd=Decimal("0.00"),
                max_amount_vnd=Decimal("50000000.00"),
                required_levels_json=[{"level": 1, "role": "WAREHOUSE_MANAGER"}],
                auto_approve_below_min=False,
                priority=10,
                is_active=True,
            ),
            ApprovalRule(
                id=det_uuid("apr_rule:pr_high"),
                name="Phê duyệt PR giá trị cao (> 50 triệu VND — 2 cấp)",
                entity_type="PURCHASE_REQUISITION",
                min_amount_vnd=Decimal("50000000.01"),
                max_amount_vnd=None,
                required_levels_json=[
                    {"level": 1, "role": "WAREHOUSE_MANAGER"},
                    {"level": 2, "role": "SUPER_ADMIN"},
                ],
                auto_approve_below_min=False,
                priority=20,
                is_active=True,
            ),
            ApprovalRule(
                id=det_uuid("apr_rule:po_std"),
                name="Phê duyệt PO tiêu chuẩn (≤ 100 triệu VND)",
                entity_type="PURCHASE_ORDER",
                min_amount_vnd=Decimal("0.00"),
                max_amount_vnd=Decimal("100000000.00"),
                required_levels_json=[{"level": 1, "role": "WAREHOUSE_MANAGER"}],
                auto_approve_below_min=False,
                priority=10,
                is_active=True,
            ),
            ApprovalRule(
                id=det_uuid("apr_rule:po_high"),
                name="Phê duyệt PO giá trị cao (> 100 triệu VND — 2 cấp)",
                entity_type="PURCHASE_ORDER",
                min_amount_vnd=Decimal("100000000.01"),
                max_amount_vnd=None,
                required_levels_json=[
                    {"level": 1, "role": "WAREHOUSE_MANAGER"},
                    {"level": 2, "role": "SUPER_ADMIN"},
                ],
                auto_approve_below_min=False,
                priority=20,
                is_active=True,
            ),
            ApprovalRule(
                id=det_uuid("apr_rule:adj_high"),
                name="Phê duyệt Điều chỉnh tồn kho giá trị lớn (≥ 20 triệu VND)",
                entity_type="INVENTORY_ADJUSTMENT",
                min_amount_vnd=Decimal("20000000.00"),
                max_amount_vnd=None,
                required_levels_json=[
                    {"level": 1, "role": "WAREHOUSE_MANAGER"},
                    {"level": 2, "role": "SUPER_ADMIN"},
                ],
                auto_approve_below_min=False,
                priority=10,
                is_active=True,
            ),
        ]
    )

    # Seed M3 Default SLA Policies
    session.add_all(
        [
            SlaPolicy(
                id=det_uuid("sla:inbound_putaway"),
                name="SLA Cất hàng (Dock-to-Stock Putaway ≤ 4h)",
                entity_type="INBOUND_PUTAWAY",
                trigger_status="PUTAWAY",
                warning_minutes=120,
                target_minutes=240,
                escalation_chain_json=[
                    {"after_minutes": 180, "target_role": "WAREHOUSE_MANAGER"},
                    {"after_minutes": 300, "target_role": "SUPER_ADMIN"},
                ],
                is_active=True,
            ),
            SlaPolicy(
                id=det_uuid("sla:qc_inspection"),
                name="SLA Kiểm định QC (≤ 6h)",
                entity_type="QC_INSPECTION",
                trigger_status="PENDING",
                warning_minutes=180,
                target_minutes=360,
                escalation_chain_json=[
                    {"after_minutes": 240, "target_role": "WAREHOUSE_MANAGER"},
                    {"after_minutes": 480, "target_role": "SUPER_ADMIN"},
                ],
                is_active=True,
            ),
            SlaPolicy(
                id=det_uuid("sla:outbound_dispatch"),
                name="SLA Soạn & Xuất kho (≤ 4h)",
                entity_type="OUTBOUND_DISPATCH",
                trigger_status="PICKING",
                warning_minutes=120,
                target_minutes=240,
                escalation_chain_json=[
                    {"after_minutes": 180, "target_role": "WAREHOUSE_MANAGER"},
                    {"after_minutes": 300, "target_role": "SUPER_ADMIN"},
                ],
                is_active=True,
            ),
            SlaPolicy(
                id=det_uuid("sla:recall_containment"),
                name="SLA Cô lập Thu hồi Lô khẩn cấp (≤ 1h)",
                entity_type="RECALL_CONTAINMENT",
                trigger_status="OPEN",
                warning_minutes=30,
                target_minutes=60,
                escalation_chain_json=[
                    {"after_minutes": 30, "target_role": "WAREHOUSE_MANAGER"},
                    {"after_minutes": 60, "target_role": "SUPER_ADMIN"},
                ],
                is_active=True,
            ),
        ]
    )

    await session.commit()
    return {
        "roles": len(roles),
        "permissions": len(perms),
        "users": len(users),
        "suppliers": len(suppliers),
        "categories": len(categories),
        "products": len(products),
        "warehouses": 2,
        "bins": len(all_bins),
        "batches": len(batches),
        "batch_events": events_count,
    }


async def _main() -> None:
    async with async_session_factory() as session:
        summary = await seed_database(session)
        print("Seed summary:", summary)


if __name__ == "__main__":
    asyncio.run(_main())
