"""Integration tests for Modules 3-7: Categories, Products, Suppliers, Warehouses & 3D Scene."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest


@pytest.mark.asyncio
async def test_category_product_supplier_crud_and_br24_guards(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    pick_hdr = await auth_headers("staff_xuat", "Password123!")

    # 1. Category tree
    cats = await client.get("/api/v1/categories?as_tree=true", headers=mgr_hdr)
    assert cats.status_code == 200
    assert len(cats.json()["data"]) == 5  # 5 root categories (CAT-PHARMA-VAC nested under CAT-PHARMA)

    # Create + Delete empty category
    c_new = await client.post(
        "/api/v1/categories",
        headers=mgr_hdr,
        json={"code": "CAT-TEMP-01", "name": "Danh mục tạm", "storage_requirement": "AMBIENT"},
    )
    assert c_new.status_code == 201
    cid = c_new.json()["data"]["id"]
    assert (await client.delete(f"/api/v1/categories/{cid}", headers=mgr_hdr)).status_code == 200

    # 2. Product CRUD + BR-24 guard on product with stock
    prods = await client.get("/api/v1/products?search=SKU-PHM-001", headers=mgr_hdr)
    assert prods.status_code == 200
    phm001 = prods.json()["data"][0]
    assert phm001["sku"] == "SKU-PHM-001"
    # BR-24: Cannot deactivate product with stock > 0
    del_in_use = await client.delete(f"/api/v1/products/{phm001['id']}", headers=mgr_hdr)
    assert del_in_use.status_code == 409
    assert del_in_use.json()["error"]["code"] == "RESOURCE_IN_USE"

    # 3. Supplier RBAC: PICKING_DISPATCH_STAFF has no supplier:read -> 403
    assert (await client.get("/api/v1/suppliers", headers=pick_hdr)).status_code == 403
    sups = await client.get("/api/v1/suppliers", headers=mgr_hdr)
    assert sups.status_code == 200
    assert len(sups.json()["data"]) == 6


@pytest.mark.asyncio
async def test_warehouse_topology_and_3d_digital_twin_scene(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    mgr_hdr = await auth_headers("mgr_kho", "Password123!")
    staff_hdr = await auth_headers("staff_nhap", "Password123!")

    whs = await client.get("/api/v1/warehouses", headers=mgr_hdr)
    assert whs.status_code == 200
    wh_hcm = next(w for w in whs.json()["data"] if w["code"] == "WH-HCM-01")

    # 3D Digital Twin Scene returns all 5 zones & 192 bins directly from PostgreSQL
    scene = await client.get(f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/scene", headers=mgr_hdr)
    assert scene.status_code == 200
    sdata = scene.json()["data"]
    assert len(sdata["zones"]) == 5
    assert len(sdata["bins"]) == 192
    # Verify real batch stock is attached to occupied bins
    occupied = [b for b in sdata["bins"] if float(b["total_qty"]) > 0]
    assert len(occupied) > 15

    # Layout edit RBAC: RECEIVING_STAFF -> 403, WAREHOUSE_MANAGER -> 200
    first_rack_id = sdata["zones"][0]["racks"][0]["id"]
    payload = {
        "racks": [
            {"rack_id": first_rack_id, "pos_x": "5.50", "pos_y": "0.00", "pos_z": "9.50", "rotation_y_deg": "0.00"}
        ]
    }
    assert (
        await client.patch(
            f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/layout",
            headers=staff_hdr,
            json=payload,
        )
    ).status_code == 403
    ok_edit = await client.patch(
        f"/api/v1/digital-twin/warehouses/{wh_hcm['id']}/layout",
        headers=mgr_hdr,
        json=payload,
    )
    assert ok_edit.status_code == 200
    assert ok_edit.json()["data"]["updated_racks"] == 1
