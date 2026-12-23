"""Integration & unit tests for Modules 1 & 2: Authentication, JWT rotation & User RBAC."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest


@pytest.mark.asyncio
async def test_health_endpoint(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["status"] == "healthy"
    assert body["data"]["database"] == "connected"


@pytest.mark.asyncio
async def test_login_me_refresh_rotation_and_logout(client: httpx.AsyncClient) -> None:
    # 1. Invalid password -> 401
    bad = await client.post("/api/v1/auth/login", json={"username": "admin_sys", "password": "WrongPassword!"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # 2. Valid login -> 200 + access & refresh tokens
    login = await client.post("/api/v1/auth/login", json={"username": "mgr_kho", "password": "Password123!"})
    assert login.status_code == 200
    data = login.json()["data"]
    access = data["access_token"]
    refresh = data["refresh_token"]
    assert "WAREHOUSE_MANAGER" in data["user"]["roles"]

    # 3. GET /auth/me
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["data"]["username"] == "mgr_kho"

    # 4. Refresh rotation -> new pair issued, old refresh token revoked
    ref = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref.status_code == 200
    new_refresh = ref.json()["data"]["refresh_token"]
    assert new_refresh != refresh

    reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "TOKEN_REVOKED"

    # 5. Logout revokes active refresh token
    out = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_refresh},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert out.status_code == 200
    after_out = await client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert after_out.status_code == 401


@pytest.mark.asyncio
async def test_user_crud_rbac_and_token_revocation(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    staff_hdr = await auth_headers("staff_nhap", "Password123!")

    # Zero-Trust RBAC checks
    assert (await client.get("/api/v1/users", headers=admin_hdr)).status_code == 200
    assert (await client.get("/api/v1/users", headers=mgr_hdr)).status_code == 200
    assert (await client.get("/api/v1/users", headers=staff_hdr)).status_code == 403

    # Manager cannot create users -> 403
    forbidden_create = await client.post(
        "/api/v1/users",
        headers=mgr_hdr,
        json={
            "username": "new_staff_1",
            "email": "new1@smartwms.vn",
            "password": "Password123!",
            "full_name": "Nhân viên Mới",
            "role_codes": ["RECEIVING_STAFF"],
        },
    )
    assert forbidden_create.status_code == 403
    assert forbidden_create.json()["error"]["code"] == "PERMISSION_DENIED"

    # Admin creates user -> 201
    created = await client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "username": "new_staff_1",
            "email": "new1@smartwms.vn",
            "password": "Password123!",
            "full_name": "Nhân viên Mới",
            "role_codes": ["RECEIVING_STAFF"],
        },
    )
    assert created.status_code == 201
    uid = created.json()["data"]["id"]

    # New user logs in
    new_hdr = await auth_headers("new_staff_1", "Password123!")
    assert (await client.get("/api/v1/auth/me", headers=new_hdr)).status_code == 200

    # Admin reassigns role -> bumps token_version -> old access token immediately 401!
    reassigned = await client.post(
        f"/api/v1/users/{uid}/roles",
        headers=admin_hdr,
        json={"role_codes": ["QC_INSPECTOR"]},
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["data"]["roles"] == ["QC_INSPECTOR"]

    revoked_me = await client.get("/api/v1/auth/me", headers=new_hdr)
    assert revoked_me.status_code == 401
    assert revoked_me.json()["error"]["code"] == "TOKEN_REVOKED"

    # Roles & permissions endpoints
    roles_resp = await client.get("/api/v1/roles", headers=admin_hdr)
    assert roles_resp.status_code == 200
    assert len(roles_resp.json()["data"]) == 7

    perms_resp = await client.get("/api/v1/permissions", headers=admin_hdr)
    assert perms_resp.status_code == 200
    assert len(perms_resp.json()["data"]) == 86
