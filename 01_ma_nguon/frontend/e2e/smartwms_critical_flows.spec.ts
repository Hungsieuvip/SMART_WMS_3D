import { expect, test } from "@playwright/test";

const flagOn = (key: string) => process.env[key] === "true";

test.describe("SmartWMS 3D — Enterprise Critical Browser E2E Flows (Dual-Mode Flag Aware)", () => {
  test("Flow 1: Login, Operational Dashboard & Live WS Alerts Bell", async ({ page }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    // Unauthenticated access redirects to /login
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);

    // Login as SUPER_ADMIN
    await page.fill("#login-username", "admin_sys");
    await page.fill("#login-password", "Password123!");
    await page.getByRole("button", { name: "Đăng nhập" }).click();

    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.getByText(/Dashboard|Tổng quan/i).first()).toBeVisible();

    // Open Notification Bell & verify live alerts panel + LIVE WebSocket status
    const bellBtn = page.getByRole("button", { name: /^Thông báo \(/i });
    await expect(bellBtn).toBeVisible();
    await bellBtn.click();
    await expect(page.getByText(/Cảnh báo Vận hành/i).first()).toBeVisible();
    await expect(page.getByText("LIVE")).toBeVisible({ timeout: 10_000 });

    expect(pageErrors).toEqual([]);
  });

  test("Flow 2: Inventory Intelligence Route Behavior (Redirect in Lean Mode / Matrix in Full Mode)", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.fill("#login-username", "mgr_kho");
    await page.fill("#login-password", "Password123!");
    await page.getByRole("button", { name: "Đăng nhập" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/intelligence");
    if (flagOn("VITE_FEATURE_INTELLIGENCE")) {
      await expect(page.getByText(/Phân tích Tồn kho Nâng cao|ABC/i).first()).toBeVisible();
      await expect(page.getByText("AX").first()).toBeVisible();
      await expect(page.getByText("CZ").first()).toBeVisible();
    } else {
      await expect(page).toHaveURL(/\/dashboard/);
    }
  });

  test("Flow 3: Procurement, Sales Orders & Workflows Route Behavior (Redirect vs Full Workspace)", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.fill("#login-username", "admin_sys");
    await page.fill("#login-password", "Password123!");
    await page.getByRole("button", { name: "Đăng nhập" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    if (flagOn("VITE_FEATURE_PROCUREMENT")) {
      await page.goto("/procurement");
      await expect(page.getByText(/Mua hàng & Cung ứng/i)).toBeVisible();
      await page.getByRole("button", { name: "2. Yêu cầu Mua (PR)" }).click();
      await page.getByRole("button", { name: "3. Đơn Đặt hàng (PO)" }).click();
      await page.getByRole("button", { name: "4. Lịch Nhập Dự kiến" }).click();
      await page.getByRole("button", { name: "5. Bảng điểm NCC" }).click();
      await expect(page.getByText(/Kỳ đánh giá:/i)).toBeVisible();
    } else {
      await page.goto("/procurement");
      await expect(page).toHaveURL(/\/dashboard/);
    }

    if (!flagOn("VITE_FEATURE_SALES_ORDERS")) {
      await page.goto("/orders");
      await expect(page).toHaveURL(/\/dashboard/);
    }

    if (flagOn("VITE_FEATURE_WORKFLOWS")) {
      await page.goto("/workflows");
      await expect(page.getByText(/Tự động hóa Quy trình/i)).toBeVisible();
      await page.getByRole("button", { name: "Quy tắc Phê duyệt" }).click();
      await expect(page.getByText(/Phê duyệt PR tiêu chuẩn/i)).toBeVisible();
      await page.getByRole("button", { name: "Giám sát SLA" }).click();
      await expect(page.getByText(/Tuân thủ SLA/i)).toBeVisible();
      await page.getByRole("button", { name: "Báo cáo Định kỳ" }).click();
      await expect(page.getByText(/Lịch Báo cáo Tự động/i)).toBeVisible();
    } else {
      await page.goto("/workflows");
      await expect(page).toHaveURL(/\/dashboard/);
    }
  });

  test("Flow 4: 3D Digital Twin (Heatmaps, 2D Grid Fallback, Pick Path/Utilization & Flagged Tabs)", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.fill("#login-username", "mgr_kho");
    await page.fill("#login-password", "Password123!");
    await page.getByRole("button", { name: "Đăng nhập" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/digital-twin");
    if (flagOn("VITE_FEATURE_OPT_ADVANCED")) {
      await expect(page.getByText(/6 Chế độ Heatmap 3D/i)).toBeVisible();
      await page.getByRole("button", { name: "Tần suất Pick 30d" }).click();
      await page.getByRole("button", { name: "Tải trọng Kệ (%)" }).click();
    } else {
      await expect(page.getByText(/3 Chế độ Heatmap 3D/i)).toBeVisible();
      await page.getByRole("button", { name: "Tần suất Pick 30d" }).click();
      await page.getByRole("button", { name: /HSD|Cận Hạn/i }).click();
      await expect(page.getByRole("button", { name: "Tải trọng Kệ (%)" })).toHaveCount(0);
    }

    // Toggle 2D resilient grid fallback
    await page.getByRole("button", { name: /^3D$/ }).click();
    await expect(page.getByText(/Chế độ bản đồ lưới 2D/i)).toBeVisible();

    if (flagOn("VITE_FEATURE_TWIN_PLAYBACK")) {
      await page.getByRole("button", { name: "Playback" }).click();
      await expect(page.getByText(/Phát lại lịch sử biến động thực/i)).toBeVisible();
    } else {
      await expect(page.getByRole("button", { name: "Playback" })).toHaveCount(0);
    }

    if (flagOn("VITE_FEATURE_TWIN_WHATIF")) {
      await page.getByRole("button", { name: "What-If" }).click();
      await page.getByRole("button", { name: /Xem trước Cân bằng Tải trọng Kệ/i }).click();
      await expect(page.getByText("REBALANCE_PREVIEW", { exact: true })).toBeVisible();
    } else {
      await expect(page.getByRole("button", { name: "What-If" })).toHaveCount(0);
    }

    // Open Utilization Analytics tab
    await page.getByRole("button", { name: "Tải/Space" }).click();
    await expect(page.getByText(/Honeycombing/i)).toBeVisible();
  });

  test("Flow 5: Cycle Count, Traceability, Notifications & Clean Logout Guard", async ({ page }) => {
    await page.goto("/login");
    await page.fill("#login-username", "admin_sys");
    await page.fill("#login-password", "Password123!");
    await page.getByRole("button", { name: "Đăng nhập" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/cycle-counts");
    await expect(page.getByText(/Kiểm kê Định kỳ/i).first()).toBeVisible();

    await page.goto("/traceability");
    await expect(page.getByText(/Truy xuất/i).first()).toBeVisible();

    await page.goto("/notifications");
    await expect(page.getByText(/Trung tâm Thông báo & Cảnh báo/i)).toBeVisible();

    // Logout via account menu & confirm protected route redirects back to /login
    await page.getByRole("button", { name: /Nguyễn Minh Quân/i }).click();
    await page.getByRole("menuitem", { name: /Đăng xuất/i }).click();
    await expect(page).toHaveURL(/\/login/);

    await page.goto("/inbound");
    await expect(page).toHaveURL(/\/login/);
  });
});
