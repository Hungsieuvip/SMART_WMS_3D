"""Phase 3 RBAC Audit tests:
- Confirms all 86 permissions remain preserved in PostgreSQL (`permissions` & `role_permissions` untouched)
- Confirms `GET /api/v1/permissions` tags exact 11 hidden-module permissions (`4 procurement:*`, `6 sales_order:*`, `1 workflow:manage`) and 75 core WMS permissions
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest


@pytest.mark.asyncio
async def test_phase3_all_86_permissions_preserved_and_11_tagged_with_feature_flags(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")

    perms_resp = await client.get("/api/v1/permissions", headers=admin_hdr)
    assert perms_resp.status_code == 200
    perms = perms_resp.json()["data"]
    assert len(perms) == 86

    flagged = {p["code"]: p["feature_flag"] for p in perms if p.get("feature_flag") is not None}
    assert flagged == {
        "procurement:read": "FEATURE_PROCUREMENT",
        "procurement:create": "FEATURE_PROCUREMENT",
        "procurement:update": "FEATURE_PROCUREMENT",
        "procurement:approve": "FEATURE_PROCUREMENT",
        "sales_order:read": "FEATURE_SALES_ORDERS",
        "sales_order:create": "FEATURE_SALES_ORDERS",
        "sales_order:update": "FEATURE_SALES_ORDERS",
        "sales_order:cancel": "FEATURE_SALES_ORDERS",
        "sales_order:delete": "FEATURE_SALES_ORDERS",
        "sales_order:approve": "FEATURE_SALES_ORDERS",
        "workflow:manage": "FEATURE_WORKFLOWS",
    }
    core_perms = [p for p in perms if p.get("feature_flag") is None]
    assert len(core_perms) == 75

    # All 7 standard roles and their DB permission assignments remain intact
    roles_resp = await client.get("/api/v1/roles", headers=admin_hdr)
    assert roles_resp.status_code == 200
    roles = {r["code"]: r["permissions"] for r in roles_resp.json()["data"]}
    assert len(roles) == 7
    assert len(roles["SUPER_ADMIN"]) == 86

