"""Aggregate API v1 router with centralized feature-flag gating for optional ERP/BI/BPM modules."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.api.v1.routers import (
    auth,
    batch_inventory,
    bi_intelligence,
    cycle_counts,
    dev_emails,
    health,
    intelligence,
    operations,
    procurement,
    products,
    scan,
    suppliers,
    users_roles,
    warehouses,
    workflows,
)
from app.core.config import Settings, get_settings


def _build_disabled_procurement_guard_router() -> APIRouter:
    """Guard static paths that otherwise collide with `/{id:uuid}` routes (returning 404 instead of 422)."""
    guard = APIRouter(include_in_schema=False)

    def _raise_404() -> None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "FEATURE_DISABLED",
                "message": "Tính năng FEATURE_PROCUREMENT hiện đang tắt trong cấu hình hệ thống.",
            },
        )

    @guard.get("/inbound-orders/expected-schedule")
    async def disabled_expected_schedule() -> None:
        _raise_404()

    @guard.get("/suppliers/evaluations")
    async def disabled_supplier_evaluations() -> None:
        _raise_404()

    @guard.post("/suppliers/evaluations/recalculate")
    async def disabled_supplier_evaluations_recalc() -> None:
        _raise_404()

    return guard


def build_api_router(settings: Settings | None = None) -> APIRouter:
    """Build API v1 router dynamically according to centralized feature flags."""
    s = settings if settings is not None else get_settings()
    router = APIRouter()

    # Always-on Core Auth, Identity & Master Data routers
    router.include_router(health.router)
    router.include_router(auth.router)
    router.include_router(dev_emails.router)
    router.include_router(users_roles.router)
    router.include_router(products.router)

    # Phase 1: Procurement (register before suppliers & operations so static routes match before `/{id}`)
    if s.feature_procurement:
        router.include_router(procurement.router)
    else:
        router.include_router(_build_disabled_procurement_guard_router())

    # Phase 1: Workflows (Multi-level Approvals, SLA, Exceptions, Scheduled Reports)
    if s.feature_workflows:
        router.include_router(workflows.router)

    # Always-on Core WMS Operations, Topology, Batch, Traceability, Scan & Cycle Count routers
    router.include_router(suppliers.router)
    router.include_router(warehouses.router)
    router.include_router(batch_inventory.router)
    router.include_router(operations.router)

    # Phase 1: Sales Orders
    if s.feature_sales_orders:
        router.include_router(operations.sales_orders_router)

    router.include_router(scan.router)
    router.include_router(cycle_counts.router)

    # Phase 1: BI & Inventory Intelligence (analytics.* schema)
    if s.feature_intelligence:
        router.include_router(bi_intelligence.router)

    # Always-on Core Dashboard, Alerts, 6 Reports (public.*), Audit, Settings & Optimization
    router.include_router(intelligence.router)
    return router


# Default module-level router for backwards-compatible imports
api_router = build_api_router()
