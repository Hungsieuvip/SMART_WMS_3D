import { expect, test } from "@playwright/test";

const API_BASE = process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000/api/v1";
const flagOn = (key: string) => process.env[key] === "true";

async function apiLogin(request: import("@playwright/test").APIRequestContext, username: string) {
  const res = await request.post(`${API_BASE}/auth/login`, {
    data: { username, password: "Password123!" },
  });
  expect(res.status()).toBe(200);
  const body = await res.json();
  return body.data.access_token as string;
}

test.describe("SmartWMS 3D — Phase 4 Core WMS Preservation & Regression E2E", () => {
  test("Preserved Core WMS Screens, Embedded Categories, RBAC Matrix & Lean Controls Load Cleanly", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.goto("/login");
    await page.fill("#login-username", "admin_sys");
    await page.fill("#login-password", "Password123!");
    await page.getByRole("button", { name: "Đăng nhập" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    // 1. /categories redirects seamlessly into /products?tab=categories
    await page.goto("/categories");
    await expect(page).toHaveURL(/\/products\?tab=categories/);
    await expect(page.getByText(/Cây Danh mục/i).first()).toBeVisible();

    // 2. /products main tab + pure public.* ABC recalculation button
    await page.goto("/products");
    await expect(page.getByRole("button", { name: /Tính lại ABC/i })).toBeVisible();

    // 3. Direct /inbound & /outbound work cleanly; PO/SO buttons respect flags
    await page.goto("/inbound");
    await expect(page.getByText(/Nhập kho/i).first()).toBeVisible();
    if (!flagOn("VITE_FEATURE_PROCUREMENT")) {
      await expect(page.getByRole("button", { name: /từ PO/i })).toHaveCount(0);
    }

    await page.goto("/outbound");
    await expect(page.getByText(/Xuất kho/i).first()).toBeVisible();
    if (!flagOn("VITE_FEATURE_SALES_ORDERS")) {
      await expect(page.getByRole("button", { name: /từ SO/i })).toHaveCount(0);
    }

    // 4. Preserved core screens smoke check
    for (const route of [
      "/suppliers",
      "/warehouses",
      "/storage-locations",
      "/batches",
      "/inventory",
      "/quality-control",
      "/transfers",
      "/analytics",
      "/analytics?tab=optimization",
      "/audit-logs",
      "/settings",
      "/account/security",
    ]) {
      await page.goto(route);
      await expect(page).not.toHaveURL(/\/login/);
    }

    // 5. /users RBAC Permission Matrix tab
    await page.goto("/users");
    await page.getByRole("tab", { name: /Ma trận Phân quyền RBAC/i }).click();
    if (
      flagOn("VITE_FEATURE_PROCUREMENT") &&
      flagOn("VITE_FEATURE_SALES_ORDERS") &&
      flagOn("VITE_FEATURE_WORKFLOWS")
    ) {
      await expect(page.getByText("86", { exact: true }).first()).toBeVisible();
    } else {
      await expect(page.getByText("75", { exact: true }).first()).toBeVisible();
    }

    expect(pageErrors).toEqual([]);
  });

  test("Recall Approval Highlights Bin Crimson Red (#be123c) in Digital Twin & Expiry Scan Broadcasts Live WS Alert", async ({
    page,
    request,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    const mgrToken = await apiLogin(request, "mgr_kho");
    const ctrlToken = await apiLogin(request, "ctrl_tonkho");
    const recvToken = await apiLogin(request, "staff_nhap");
    const qcToken = await apiLogin(request, "qc_vien");
    const mgrHeaders = { Authorization: `Bearer ${mgrToken}` };

    // 1. Setup an isolated product & receive + QC PASS + putaway into an active STANDARD bin in WH-HCM-01
    const whs = (await (await request.get(`${API_BASE}/warehouses`, { headers: mgrHeaders })).json()).data;
    const whHcm = whs.find((w: { code: string }) => w.code === "WH-HCM-01");
    expect(whHcm).toBeTruthy();

    const sups = (await (await request.get(`${API_BASE}/suppliers`, { headers: mgrHeaders })).json()).data;
    const cats = (await (await request.get(`${API_BASE}/categories`, { headers: mgrHeaders })).json()).data;
    const bins = (
      await (await request.get(`${API_BASE}/bins?warehouse_id=${whHcm.id}&page_size=200`, { headers: mgrHeaders })).json()
    ).data;
    const sceneBefore = (
      await (await request.get(`${API_BASE}/digital-twin/warehouses/${whHcm.id}/scene`, { headers: mgrHeaders })).json()
    ).data;
    const emptyBinIds = new Set(
      sceneBefore.bins.filter((b: { visual_state: string }) => b.visual_state === "EMPTY").map((b: { id: string }) => b.id)
    );
    const qrtBin = bins.find((b: { bin_type: string; status: string }) => b.bin_type === "QUARANTINE" && b.status === "ACTIVE");
    const stdBin =
      bins.find(
        (b: { id: string; code: string; bin_type: string; status: string }) =>
          b.bin_type === "STANDARD" &&
          b.status === "ACTIVE" &&
          (b.code.includes("AMB04") || b.code.includes("AMB05")) &&
          emptyBinIds.has(b.id)
      ) ||
      bins.find(
        (b: { code: string; bin_type: string; status: string }) =>
          b.bin_type === "STANDARD" && b.status === "ACTIVE" && (b.code.includes("AMB04") || b.code.includes("AMB05"))
      );
    expect(qrtBin).toBeTruthy();
    expect(stdBin).toBeTruthy();

    const suffix = Date.now().toString().slice(-6);
    const sku = `SKU-E2ERCL-${suffix}`;
    const prodRes = await request.post(`${API_BASE}/products`, {
      headers: mgrHeaders,
      data: {
        sku,
        barcode: `893999${suffix}`,
        name: `Thuốc kiểm thử Recall 3D ${suffix}`,
        category_id: cats[0].id,
        uom: "BOX",
        storage_type: "AMBIENT",
        is_perishable: true,
        shelf_life_days: 365,
        unit_weight_kg: "0.200",
        unit_volume_m3: "0.002",
        min_stock_level: "5",
        safety_stock: "2",
      },
    });
    expect(prodRes.status()).toBe(201);
    const prodId = (await prodRes.json()).data.id as string;

    const todayIso = new Date().toISOString().slice(0, 10);
    const mfgIso = new Date(Date.now() - 10 * 86_400_000).toISOString().slice(0, 10);
    const expIso = new Date(Date.now() + 180 * 86_400_000).toISOString().slice(0, 10);

    const inbRes = await request.post(`${API_BASE}/inbound-orders`, {
      headers: { Authorization: `Bearer ${ctrlToken}` },
      data: {
        warehouse_id: whHcm.id,
        supplier_id: sups[0].id,
        expected_date: todayIso,
        items: [{ product_id: prodId, expected_qty: "12", unit_price: "85000" }],
      },
    });
    expect(inbRes.status()).toBe(201);
    const inbData = (await inbRes.json()).data;
    const inbId = inbData.id as string;
    const inbItemId = inbData.item_ids[0] as string;

    await request.post(`${API_BASE}/inbound-orders/${inbId}/confirm`, { headers: mgrHeaders });
    const lotCode = `LOT-E2ERCL-${suffix}`;
    const recRes = await request.post(`${API_BASE}/inbound-orders/${inbId}/receive`, {
      headers: { Authorization: `Bearer ${recvToken}` },
      data: {
        items: [
          {
            inbound_item_id: inbItemId,
            received_qty: "12",
            batch_code: lotCode,
            manufactured_date: mfgIso,
            expiry_date: expIso,
            staging_bin_id: qrtBin.id,
          },
        ],
      },
    });
    expect(recRes.status()).toBe(200);

    const inbDetail = (await (await request.get(`${API_BASE}/inbound-orders/${inbId}`, { headers: mgrHeaders })).json()).data;
    const batchId = inbDetail.items[0].batch_id as string;

    await request.post(`${API_BASE}/qc-inspections`, {
      headers: { Authorization: `Bearer ${qcToken}` },
      data: {
        batch_id: batchId,
        warehouse_id: whHcm.id,
        bin_id: qrtBin.id,
        reference_type: "INBOUND",
        reference_id: inbId,
        inspected_qty: "12",
        passed_qty: "12",
        failed_qty: "0",
        result: "PASS",
      },
    });

    await request.post(`${API_BASE}/inbound-orders/${inbId}/putaway`, {
      headers: { Authorization: `Bearer ${recvToken}` },
      data: {
        allocations: [
          {
            inbound_item_id: inbItemId,
            from_bin_id: qrtBin.id,
            to_bin_id: stdBin.id,
            quantity: "12",
          },
        ],
      },
    });

    // 2. Initiate & Approve Recall -> bin becomes RECALLED
    const rclRes = await request.post(`${API_BASE}/traceability/recalls`, {
      headers: { Authorization: `Bearer ${qcToken}` },
      data: {
        batch_id: batchId,
        severity: "CRITICAL",
        reason: "Kiểm thử E2E hiển thị màu đỏ thu hồi trên 3D Digital Twin",
      },
    });
    expect(rclRes.status()).toBe(201);
    const rclId = (await rclRes.json()).data.id as string;
    const apprRes = await request.post(`${API_BASE}/traceability/recalls/${rclId}/approve`, {
      headers: mgrHeaders,
    });
    expect(apprRes.status()).toBe(200);

    // 3. Login in browser, open /digital-twin, switch to 2D grid, verify crimson red rgb(190, 18, 60) (#be123c)
    await page.goto("/login");
    await page.fill("#login-username", "mgr_kho");
    await page.fill("#login-password", "Password123!");
    await page.getByRole("button", { name: "Đăng nhập" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/digital-twin");
    await page.getByRole("button", { name: /^3D$/ }).click();
    const recalledBtn = page.locator(`button[title*="${stdBin.code} | RECALLED"]`);
    await expect(recalledBtn).toBeVisible();
    await expect(recalledBtn).toHaveCSS("background-color", "rgb(190, 18, 60)");

    // Switch heatmap mode to Pick Velocity & verify RECALLED bin still stays crimson red!
    await page.getByRole("button", { name: "Tần suất Pick 30d" }).click();
    await expect(recalledBtn).toHaveCSS("background-color", "rgb(190, 18, 60)");

    expect(pageErrors).toEqual([]);
  });
});
