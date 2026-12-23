import { expect, test, type APIRequestContext, type BrowserContext } from "@playwright/test";

interface CreatedUser {
  id: string;
  username: string;
  email: string;
}

async function loginAsAdmin(request: APIRequestContext): Promise<void> {
  const res = await request.post("/api/v1/auth/login", {
    data: { username: "admin_sys", password: "Password123!" },
  });
  expect(res.ok(), `Admin login failed: ${res.status()} ${await res.text()}`).toBeTruthy();
}

async function createDisposableUser(
  request: APIRequestContext,
  suffix: string,
  password = "Password123!",
  roleCodes: string[] = ["RECEIVING_STAFF"],
): Promise<CreatedUser> {
  const username = `e2e_auth_${suffix}`;
  const email = `e2e_auth_${suffix}@smartwms.vn`;
  const res = await request.post("/api/v1/users", {
    data: {
      username,
      email,
      password,
      full_name: `E2E Auth ${suffix}`,
      role_codes: roleCodes,
    },
  });
  expect(res.ok(), `Create user failed: ${res.status()} ${await res.text()}`).toBeTruthy();
  const body = (await res.json()) as { data: CreatedUser };
  return body.data;
}

async function deactivateUser(request: APIRequestContext, userId: string): Promise<void> {
  await request.patch(`/api/v1/users/${userId}`, {
    data: { is_active: false },
  });
}

async function simulateBrowserRestart(
  browser: import("@playwright/test").Browser,
  oldContext: BrowserContext
): Promise<BrowserContext> {
  const state = await oldContext.storageState();
  // Real browser restarts discard session cookies (expires === -1) and preserve persistent cookies (expires > 0).
  const persistentCookies = state.cookies.filter((c) => c.expires > 0);
  await oldContext.close();
  return browser.newContext({
    storageState: {
      cookies: persistentCookies,
      origins: state.origins,
    },
    viewport: { width: 1440, height: 900 },
  });
}

test.describe("SmartWMS 3D — Auth, Recovery, Remember Me & Session Management E2E", () => {
  test.setTimeout(90_000);

  test("Flow A: Login UI (show/hide, invalid parity), Remember Me session vs persistent browser restart", async ({
    browser,
    request,
  }) => {
    await loginAsAdmin(request);
    const suffix = `${Date.now()}_a`;
    const user = await createDisposableUser(request, suffix, "Password123!", ["WAREHOUSE_MANAGER"]);
    const floorUser = await createDisposableUser(request, `${suffix}_floor`, "Password123!", ["RECEIVING_STAFF"]);

    try {
      // 1. Remember Me UNCHECKED -> session cookies (expires === -1) cleared across browser restart
      const ctxShort = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const pageShort = await ctxShort.newPage();

      await pageShort.goto("/login");
      const pwdInput = pageShort.locator("#login-password");
      await expect(pwdInput).toHaveAttribute("type", "password");
      await pageShort.getByRole("button", { name: "Hiện mật khẩu" }).click();
      await expect(pwdInput).toHaveAttribute("type", "text");
      await pageShort.getByRole("button", { name: "Ẩn mật khẩu" }).click();
      await expect(pwdInput).toHaveAttribute("type", "password");

      // Invalid credentials parity
      await pageShort.fill("#login-username", user.username);
      await pageShort.fill("#login-password", "WrongPassword1!");
      await pageShort.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(pageShort.getByRole("alert")).toContainText("Tên đăng nhập hoặc mật khẩu không đúng");

      // Valid login via email with Remember Me unchecked
      await pageShort.fill("#login-username", user.email.toUpperCase());
      await pageShort.fill("#login-password", "Password123!");
      const rememberChk = pageShort.locator("#login-remember-me");
      await expect(rememberChk).not.toBeChecked();
      await pageShort.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(pageShort).toHaveURL(/\/dashboard/);

      // Zero tokens in localStorage/sessionStorage
      const storageTokens = await pageShort.evaluate(() => ({
        localKeys: Object.keys(window.localStorage),
        sessionKeys: Object.keys(window.sessionStorage),
      }));
      expect(storageTokens.localKeys.some((k) => k.includes("token"))).toBe(false);
      expect(storageTokens.sessionKeys.some((k) => k.includes("token"))).toBe(false);

      const shortCookies = await ctxShort.cookies();
      const shortRefresh = shortCookies.find((c) => c.name === "wms_refresh_token");
      expect(shortRefresh).toBeDefined();
      expect(shortRefresh!.httpOnly).toBe(true);
      expect(shortRefresh!.expires).toBe(-1);

      const ctxAfterShortRestart = await simulateBrowserRestart(browser, ctxShort);
      const pageAfterShortRestart = await ctxAfterShortRestart.newPage();
      await pageAfterShortRestart.goto("/dashboard");
      await expect(pageAfterShortRestart).toHaveURL(/\/login/);
      await ctxAfterShortRestart.close();

      // 2. Remember Me CHECKED -> persistent cookies survive browser restart
      const ctxLong = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const pageLong = await ctxLong.newPage();
      await pageLong.goto("/login");
      await pageLong.fill("#login-username", user.username);
      await pageLong.fill("#login-password", "Password123!");
      await pageLong.locator("#login-remember-me").check();
      await pageLong.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(pageLong).toHaveURL(/\/dashboard/);

      const longCookies = await ctxLong.cookies();
      const longRefresh = longCookies.find((c) => c.name === "wms_refresh_token");
      expect(longRefresh).toBeDefined();
      expect(longRefresh!.httpOnly).toBe(true);
      expect(longRefresh!.expires).toBeGreaterThan(Date.now() / 1000 + 25 * 86400);

      const ctxAfterLongRestart = await simulateBrowserRestart(browser, ctxLong);
      const pageAfterLongRestart = await ctxAfterLongRestart.newPage();
      await pageAfterLongRestart.goto("/dashboard");
      await expect(pageAfterLongRestart).toHaveURL(/\/dashboard/);
      await expect(pageAfterLongRestart.getByText(/Dashboard|Tổng quan/i).first()).toBeVisible();
      await ctxAfterLongRestart.close();

      // 3. Operational floor role (RECEIVING_STAFF) CANNOT receive 30-day persistent cookie even if Remember Me is checked
      const ctxFloor = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const pageFloor = await ctxFloor.newPage();
      await pageFloor.goto("/login");
      await pageFloor.fill("#login-username", floorUser.username);
      await pageFloor.fill("#login-password", "Password123!");
      await pageFloor.locator("#login-remember-me").check();
      await pageFloor.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(pageFloor).toHaveURL(/\/dashboard/);

      const floorCookies = await ctxFloor.cookies();
      const floorRefresh = floorCookies.find((c) => c.name === "wms_refresh_token");
      expect(floorRefresh).toBeDefined();
      expect(floorRefresh!.expires).toBe(-1);
      await ctxFloor.close();
    } finally {
      await loginAsAdmin(request);
      await deactivateUser(request, user.id);
      await deactivateUser(request, floorUser.id);
    }
  });

  test("Flow B: Forgot Password via Dev Email Sink -> Reset Password -> Old Session Revoked -> Login", async ({
    browser,
    request,
  }) => {
    await loginAsAdmin(request);
    await request.delete("/api/v1/dev/emails");
    const suffix = `${Date.now()}_b`;
    const user = await createDisposableUser(request, suffix);

    try {
      // Pre-reset active session in Context A
      const ctxExisting = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const pageExisting = await ctxExisting.newPage();
      await pageExisting.goto("/login");
      await pageExisting.fill("#login-username", user.username);
      await pageExisting.fill("#login-password", "Password123!");
      await pageExisting.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(pageExisting).toHaveURL(/\/dashboard/);

      // Forgot Password flow in Context B
      const ctxReset = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const pageReset = await ctxReset.newPage();
      await pageReset.goto("/login");
      await pageReset.getByRole("link", { name: /Quên mật khẩu\?/i }).click();
      await expect(pageReset).toHaveURL(/\/forgot-password/);

      await pageReset.fill("#forgot-email", user.email);
      await pageReset.getByRole("button", { name: /Gửi hướng dẫn đặt lại mật khẩu/i }).click();
      await expect(pageReset.getByText(/Yêu cầu đã được tiếp nhận/i)).toBeVisible();

      // Inspect captured email from DevEmailSink
      const emailsRes = await request.get(`/api/v1/dev/emails?recipient=${encodeURIComponent(user.email)}`);
      expect(emailsRes.ok()).toBeTruthy();
      const emailsBody = (await emailsRes.json()) as {
        data: Array<{ text_body: string; html_body: string; subject: string }>;
      };
      expect(emailsBody.data.length).toBeGreaterThanOrEqual(1);
      const match = emailsBody.data[0].text_body.match(/https?:\/\/[^\s]+\/reset-password\?token=([A-Za-z0-9_\-]+)/);
      expect(match).not.toBeNull();
      const resetPath = `/reset-password?token=${match![1]}`;

      // Open reset link & submit new password
      await pageReset.goto(resetPath);
      await expect(pageReset.getByRole("heading", { name: /Đặt lại mật khẩu mới/i })).toBeVisible();
      await pageReset.fill("#reset-new-password", "ResetPass#2026");
      await pageReset.fill("#reset-confirm-password", "ResetPass#2026");
      await pageReset.getByRole("button", { name: /Xác nhận đặt lại mật khẩu/i }).click();
      await expect(pageReset.getByRole("heading", { name: /Đặt lại mật khẩu thành công/i })).toBeVisible();
      await expect(pageReset).toHaveURL(/\/login/, { timeout: 10_000 });

      // Existing session in Context A was revoked by password reset!
      await pageExisting.reload();
      await expect(pageExisting).toHaveURL(/\/login/);

      // Login with NEW password succeeds
      await pageReset.fill("#login-username", user.username);
      await pageReset.fill("#login-password", "ResetPass#2026");
      await pageReset.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(pageReset).toHaveURL(/\/dashboard/);

      await ctxExisting.close();
      await ctxReset.close();
    } finally {
      await loginAsAdmin(request);
      await deactivateUser(request, user.id);
      await request.delete("/api/v1/dev/emails");
    }
  });

  test("Flow C: Session Management UI (view devices, revoke single, revoke others) & Change Password UI", async ({
    browser,
    request,
  }) => {
    await loginAsAdmin(request);
    const suffix = `${Date.now()}_c`;
    const user = await createDisposableUser(request, suffix);

    try {
      const ctx1 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const ctx2 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const p1 = await ctx1.newPage();
      const p2 = await ctx2.newPage();

      for (const p of [p1, p2]) {
        await p.goto("/login");
        await p.fill("#login-username", user.username);
        await p.fill("#login-password", "Password123!");
        await p.getByRole("button", { name: "Đăng nhập" }).click();
        await expect(p).toHaveURL(/\/dashboard/);
      }

      // Open /account/security in Context 1 -> should display 2 active sessions
      await p1.goto("/account/security");
      await expect(p1.getByText(/Phiên đăng nhập đang hoạt động \(2\)/i)).toBeVisible();
      await expect(p1.getByText("Hiện tại", { exact: true })).toBeVisible();

      // Revoke the non-current session (button labeled "Thu hồi")
      await p1.getByRole("button", { name: "Thu hồi", exact: true }).click();
      await expect(p1.getByText(/Phiên đăng nhập đang hoạt động \(1\)/i)).toBeVisible();

      // Context 2 is now unauthorized and redirected to /login
      await p2.reload();
      await expect(p2).toHaveURL(/\/login/);
      await ctx2.close();

      // Log in Context 2b, then test "Đăng xuất khỏi tất cả thiết bị khác"
      const ctx2b = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const p2b = await ctx2b.newPage();
      await p2b.goto("/login");
      await p2b.fill("#login-username", user.username);
      await p2b.fill("#login-password", "Password123!");
      await p2b.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(p2b).toHaveURL(/\/dashboard/);

      await p1.getByRole("button", { name: /Làm mới/i }).click();
      await expect(p1.getByText(/Phiên đăng nhập đang hoạt động \(2\)/i)).toBeVisible();
      await p1.getByRole("button", { name: /Đăng xuất khỏi tất cả thiết bị khác/i }).click();
      await expect(p1.getByText(/Phiên đăng nhập đang hoạt động \(1\)/i)).toBeVisible();
      await p2b.reload();
      await expect(p2b).toHaveURL(/\/login/);
      await ctx2b.close();

      // Log in Context 3, then test Change Password UI on Context 1 (which revokes Context 3 while keeping Context 1)
      const ctx3 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const p3 = await ctx3.newPage();
      await p3.goto("/login");
      await p3.fill("#login-username", user.username);
      await p3.fill("#login-password", "Password123!");
      await p3.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(p3).toHaveURL(/\/dashboard/);

      await p1.getByRole("button", { name: /Làm mới/i }).click();
      await expect(p1.getByText(/Phiên đăng nhập đang hoạt động \(2\)/i)).toBeVisible();

      await p1.fill("#sec-current-password", "Password123!");
      await p1.fill("#sec-new-password", "UpdatedSecPass#2026");
      await p1.fill("#sec-confirm-password", "UpdatedSecPass#2026");
      await p1.getByRole("button", { name: /Cập nhật mật khẩu/i }).click();
      await expect(p1.getByText(/Phiên đăng nhập đang hoạt động \(1\)/i)).toBeVisible();

      // Context 3 was revoked by password change; Context 1 remains authenticated
      await p3.reload();
      await expect(p3).toHaveURL(/\/login/);
      await p1.goto("/dashboard");
      await expect(p1).toHaveURL(/\/dashboard/);

      await ctx1.close();
      await ctx3.close();
    } finally {
      await loginAsAdmin(request);
      await deactivateUser(request, user.id);
    }
  });

  test("Flow D: Disabled account rejects active session immediately and blocks new login", async ({
    browser,
    request,
  }) => {
    await loginAsAdmin(request);
    const suffix = `${Date.now()}_d`;
    const user = await createDisposableUser(request, suffix);

    try {
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const page = await ctx.newPage();
      await page.goto("/login");
      await page.fill("#login-username", user.username);
      await page.fill("#login-password", "Password123!");
      await page.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(page).toHaveURL(/\/dashboard/);

      // Admin deactivates the account mid-session
      await loginAsAdmin(request);
      await deactivateUser(request, user.id);

      // Active session is immediately rejected on reload -> redirected to /login
      await page.reload();
      await expect(page).toHaveURL(/\/login/);

      // Attempting to log in again shows disabled account error
      await page.fill("#login-username", user.username);
      await page.fill("#login-password", "Password123!");
      await page.getByRole("button", { name: "Đăng nhập" }).click();
      await expect(page.getByRole("alert")).toContainText(/vô hiệu hóa/i);

      await ctx.close();
    } finally {
      await loginAsAdmin(request);
      await deactivateUser(request, user.id);
    }
  });
});
