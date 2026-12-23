import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { LoginPage } from "@/features/auth/LoginPage";
import { ForgotPasswordPage } from "@/features/auth/ForgotPasswordPage";
import { ResetPasswordPage } from "@/features/auth/ResetPasswordPage";
import { ForceChangePasswordPage } from "@/features/auth/ForceChangePasswordPage";
import { AccountSecurityPage } from "@/features/auth/AccountSecurityPage";
import { PasswordStrengthMeter } from "@/features/auth/PasswordStrengthMeter";
import { UsersRolesPage } from "@/features/admin/UsersRolesPage";
import { ApiClientError, resetAuthClientState } from "@/services/api/httpClient";

const mockLogin = vi.fn();
const mockLogout = vi.fn();
const mockRefreshUser = vi.fn();
const mockToast = vi.fn();

let mockUserState: {
  id: string;
  username: string;
  email: string;
  full_name: string;
  roles: string[];
  permissions: string[];
  must_change_password?: boolean;
} | null = null;
let mockAuthLoading = false;

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: mockUserState,
    loading: mockAuthLoading,
    login: mockLogin,
    logout: mockLogout,
    refreshUser: mockRefreshUser,
    hasPermission: (perm: string) => Boolean(mockUserState?.permissions?.includes(perm)),
    hasAnyPermission: (perms: string[]) =>
      perms.some((p) => Boolean(mockUserState?.permissions?.includes(p))),
  }),
}));

vi.mock("@/context/ToastContext", () => ({
  useToast: () => ({ toast: mockToast }),
}));

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

function renderWithRouter(ui: React.ReactElement, initialEntries: string[] = ["/"]) {
  const qc = makeQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("M4 Auth, Recovery & Security UI Components", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    mockUserState = null;
    mockAuthLoading = false;
    mockLogin.mockReset();
    mockLogout.mockReset();
    mockRefreshUser.mockReset();
    mockToast.mockReset();
    resetAuthClientState();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it("LoginPage supports password show/hide toggle, Remember Me, validation, loading state & generic errors", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/forgot-password" element={<div>Forgot Screen</div>} />
        <Route path="/dashboard" element={<div>Dashboard Screen</div>} />
      </Routes>,
      ["/login"]
    );

    const usernameInput = screen.getByLabelText(/Tên đăng nhập hoặc Email/i) as HTMLInputElement;
    const passwordInput = screen.getByLabelText("Mật khẩu") as HTMLInputElement;
    const toggleBtn = screen.getByRole("button", { name: "Hiện mật khẩu" });
    const rememberCheckbox = screen.getByLabelText(/Ghi nhớ đăng nhập/i) as HTMLInputElement;
    const forgotLink = screen.getByRole("link", { name: /Quên mật khẩu\?/i });

    expect(forgotLink).toHaveAttribute("href", "/forgot-password");
    expect(passwordInput.type).toBe("password");
    fireEvent.click(toggleBtn);
    expect(passwordInput.type).toBe("text");
    expect(screen.getByRole("button", { name: "Ẩn mật khẩu" })).toBeInTheDocument();

    // Client validation (<3 chars username)
    fireEvent.change(usernameInput, { target: { value: "ab" } });
    fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/ít nhất 3 ký tự/i);
    expect(mockLogin).not.toHaveBeenCalled();

    // Loading state + Remember Me + generic API error
    let rejectLogin: ((err: unknown) => void) | undefined;
    mockLogin.mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          rejectLogin = reject;
        })
    );

    fireEvent.change(usernameInput, { target: { value: "mgr_kho@smartwms.vn" } });
    fireEvent.change(passwordInput, { target: { value: "WrongPassword1!" } });
    fireEvent.click(rememberCheckbox);
    expect(rememberCheckbox.checked).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
    expect(screen.getByRole("button", { name: /Đang xác thực/i })).toBeDisabled();
    expect(mockLogin).toHaveBeenCalledWith("mgr_kho@smartwms.vn", "WrongPassword1!", true);

    rejectLogin?.(new ApiClientError(401, "INVALID_CREDENTIALS", "Tên đăng nhập hoặc mật khẩu không đúng."));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Tên đăng nhập hoặc mật khẩu không đúng.");
    });
  });

  it("ForgotPasswordPage validates email, displays non-enumerating success state, and handles 429 rate limiting", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            success: true,
            data: {
              submitted: true,
              message: "Nếu email tồn tại trong hệ thống, hướng dẫn đặt lại mật khẩu đã được gửi.",
            },
          }),
          { status: 200 }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            success: false,
            error: { code: "RATE_LIMIT_EXCEEDED", message: "Too many requests" },
          }),
          { status: 429 }
        )
      );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    renderWithRouter(
      <Routes>
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      </Routes>,
      ["/forgot-password"]
    );

    const emailInput = screen.getByLabelText(/Email doanh nghiệp/i);
    fireEvent.change(emailInput, { target: { value: "invalid-email" } });
    fireEvent.click(screen.getByRole("button", { name: /Gửi hướng dẫn đặt lại mật khẩu/i }));
    expect(screen.getByRole("alert")).toHaveTextContent(/hợp lệ/i);
    expect(fetchMock).not.toHaveBeenCalled();

    // Valid email -> non-enumerating success view
    fireEvent.change(emailInput, { target: { value: "unknown@smartwms.vn" } });
    fireEvent.click(screen.getByRole("button", { name: /Gửi hướng dẫn đặt lại mật khẩu/i }));
    await waitFor(() => {
      expect(screen.getByText(/Yêu cầu đã được tiếp nhận/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Nếu email tồn tại trong hệ thống/i)).toBeInTheDocument();

    // Reset back to form & trigger 429 rate-limit message
    fireEvent.click(screen.getByRole("button", { name: /Gửi lại bằng địa chỉ email khác/i }));
    fireEvent.change(screen.getByLabelText(/Email doanh nghiệp/i), {
      target: { value: "spam@smartwms.vn" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Gửi hướng dẫn đặt lại mật khẩu/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/quá nhiều yêu cầu/i);
    });
  });

  it("PasswordStrengthMeter & ResetPasswordPage validate token, mismatch, and submit reset", async () => {
    const { rerender } = render(<PasswordStrengthMeter password="abc" username="admin_sys" />);
    expect(screen.getByText("Yếu")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toBeInTheDocument();

    rerender(<PasswordStrengthMeter password="StrongPass#2026" username="admin_sys" />);
    expect(screen.getByText("Rất mạnh")).toBeInTheDocument();

    const fetchMock = vi
      .fn()
      // 1. Validate token -> 200
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ success: true, data: { valid: true } }), { status: 200 })
      )
      // 2. Submit reset -> 200
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ success: true, data: { reset: true } }), { status: 200 })
      );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    renderWithRouter(
      <Routes>
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/login" element={<div>Login Page</div>} />
      </Routes>,
      ["/reset-password?token=valid_reset_token_0123456789abcdef"]
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /Đặt lại mật khẩu mới/i })).toBeInTheDocument();
    });

    const newPwInput = screen.getByLabelText("Mật khẩu mới");
    const confirmInput = screen.getByLabelText("Xác nhận mật khẩu mới");

    // Confirm mismatch error
    fireEvent.change(newPwInput, { target: { value: "ValidNewPass#2026" } });
    fireEvent.change(confirmInput, { target: { value: "MismatchPass#2026" } });
    fireEvent.click(screen.getByRole("button", { name: /Xác nhận đặt lại mật khẩu/i }));
    expect(screen.getByRole("alert")).toHaveTextContent(/không khớp/i);

    // Matching password submits /auth/reset-password
    fireEvent.change(confirmInput, { target: { value: "ValidNewPass#2026" } });
    fireEvent.click(screen.getByRole("button", { name: /Xác nhận đặt lại mật khẩu/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /Đặt lại mật khẩu thành công/i })).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[1][0])).toContain("/auth/reset-password");
  });

  it("ForceChangePasswordPage enforces password change and refreshes user state", async () => {
    mockUserState = {
      id: "u-force",
      username: "force_user",
      email: "force@smartwms.vn",
      full_name: "Forced User",
      roles: ["RECEIVING_STAFF"],
      permissions: ["warehouse:read"],
      must_change_password: true,
    };
    mockRefreshUser.mockResolvedValueOnce({ ...mockUserState, must_change_password: false });

    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(
        JSON.stringify({ success: true, data: { password_changed: true, must_change_password: false } }),
        { status: 200 }
      )
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    renderWithRouter(
      <Routes>
        <Route path="/force-change-password" element={<ForceChangePasswordPage />} />
        <Route path="/dashboard" element={<div>Dashboard Reached</div>} />
      </Routes>,
      ["/force-change-password"]
    );

    expect(screen.getByText(/Bắt buộc đổi mật khẩu trước khi tiếp tục/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Mật khẩu hiện tại"), { target: { value: "Password123!" } });
    fireEvent.change(screen.getByLabelText("Mật khẩu mới"), { target: { value: "NewStrongPass#2026" } });
    fireEvent.change(screen.getByLabelText("Xác nhận mật khẩu mới"), {
      target: { value: "NewStrongPass#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Cập nhật mật khẩu & Tiếp tục/i }));

    await waitFor(() => {
      expect(mockRefreshUser).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Dashboard Reached")).toBeInTheDocument();
    });
  });

  it("AccountSecurityPage renders sessions, revokes single session, revokes others, and logs out all devices", async () => {
    mockUserState = {
      id: "u-sec",
      username: "mgr_kho",
      email: "mgr@smartwms.vn",
      full_name: "Trần Văn Quản Lý",
      roles: ["WAREHOUSE_MANAGER"],
      permissions: ["warehouse:read"],
      must_change_password: false,
    };

    const sessionsPayload = [
      {
        id: "sess-cur",
        device_label: "Chrome · Linux",
        user_agent: "Mozilla/5.0 Chrome/131.0",
        ip_address: "127.0.0.1",
        remember_me: true,
        created_at: "2026-12-05T07:00:00Z",
        last_activity_at: "2026-12-05T07:15:00Z",
        expires_at: "2027-01-04T07:00:00Z",
        is_current: true,
      },
      {
        id: "sess-other",
        device_label: "Firefox · Windows",
        user_agent: "Mozilla/5.0 Firefox/133.0",
        ip_address: "10.0.0.14",
        remember_me: false,
        created_at: "2026-12-05T06:00:00Z",
        last_activity_at: "2026-12-05T06:30:00Z",
        expires_at: "2026-12-05T18:00:00Z",
        is_current: false,
      },
    ];

    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/auth/sessions") && (!init?.method || init.method === "GET")) {
        return new Response(JSON.stringify({ success: true, data: sessionsPayload }), { status: 200 });
      }
      if (url.endsWith("/auth/sessions/sess-other") && init?.method === "DELETE") {
        return new Response(JSON.stringify({ success: true, data: { revoked: true } }), { status: 200 });
      }
      if (url.endsWith("/auth/sessions/revoke-others") && init?.method === "POST") {
        return new Response(JSON.stringify({ success: true, data: { revoked_count: 1 } }), { status: 200 });
      }
      if (url.endsWith("/auth/change-password") && init?.method === "POST") {
        return new Response(JSON.stringify({ success: true, data: { password_changed: true } }), {
          status: 200,
        });
      }
      return new Response(JSON.stringify({ success: true, data: {} }), { status: 200 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    renderWithRouter(
      <Routes>
        <Route path="/account/security" element={<AccountSecurityPage />} />
        <Route path="/login" element={<div>Login Redirected</div>} />
      </Routes>,
      ["/account/security"]
    );

    await waitFor(() => {
      expect(screen.getByText("Chrome · Linux")).toBeInTheDocument();
      expect(screen.getByText("Firefox · Windows")).toBeInTheDocument();
    });

    // Revoke single non-current session
    fireEvent.click(screen.getByRole("button", { name: /^Thu hồi$/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          (c) => String(c[0]).endsWith("/auth/sessions/sess-other") && (c[1] as RequestInit)?.method === "DELETE"
        )
      ).toBe(true);
    });

    // Logout other devices
    fireEvent.click(screen.getByRole("button", { name: /Đăng xuất khỏi tất cả thiết bị khác/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          (c) => String(c[0]).endsWith("/auth/sessions/revoke-others") && (c[1] as RequestInit)?.method === "POST"
        )
      ).toBe(true);
    });

    // Logout all devices calls logout(true)
    fireEvent.click(screen.getByRole("button", { name: /Đăng xuất tất cả thiết bị/i }));
    await waitFor(() => {
      expect(mockLogout).toHaveBeenCalledWith(true);
    });
  });

  it("UsersRolesPage exposes admin force password reset, session revocation, and warehouse scope controls", async () => {
    mockUserState = {
      id: "u-admin",
      username: "admin_sys",
      email: "admin@smartwms.vn",
      full_name: "Nguyễn Minh Quân",
      roles: ["SUPER_ADMIN"],
      permissions: ["user:read", "user:create", "user:update", "warehouse:read"],
    };

    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/users?page_size=50")) {
        return new Response(
          JSON.stringify({
            success: true,
            data: [
              {
                id: "u-staff-1",
                username: "staff_nhap",
                email: "receiving@smartwms.vn",
                full_name: "Lê Văn Nhập",
                roles: ["RECEIVING_STAFF"],
                is_active: true,
                token_version: 1,
                must_change_password: false,
                warehouse_ids: [],
                has_global_warehouse_scope: true,
              },
            ],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/roles")) {
        return new Response(
          JSON.stringify({ success: true, data: [{ code: "RECEIVING_STAFF", name: "Nhân viên Nhập kho" }] }),
          { status: 200 }
        );
      }
      if (url.endsWith("/warehouses")) {
        return new Response(
          JSON.stringify({
            success: true,
            data: [{ id: "wh-1", code: "WH-HCM-01", name: "Kho Trung tâm HCM" }],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/users/u-staff-1/sessions")) {
        return new Response(
          JSON.stringify({
            success: true,
            data: [
              {
                id: "s-1",
                device_label: "Chrome · Windows",
                ip_address: "10.1.2.3",
                remember_me: false,
                created_at: "2026-12-05T06:00:00Z",
                last_activity_at: "2026-12-05T06:10:00Z",
                expires_at: "2026-12-05T18:00:00Z",
                is_current: false,
              },
            ],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/users/u-staff-1/force-password-reset") && init?.method === "POST") {
        return new Response(
          JSON.stringify({ success: true, data: { must_change_password: true, reset_link_sent: true } }),
          { status: 200 }
        );
      }
      if (url.endsWith("/users/u-staff-1/warehouses") && init?.method === "PUT") {
        return new Response(
          JSON.stringify({ success: true, data: { warehouse_ids: ["wh-1"], has_global_warehouse_scope: false } }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({ success: true, data: {} }), { status: 200 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    renderWithRouter(
      <Routes>
        <Route path="/users" element={<UsersRolesPage />} />
      </Routes>,
      ["/users"]
    );

    await waitFor(() => {
      expect(screen.getByText("staff_nhap")).toBeInTheDocument();
    });

    // 1. Open ActionMenu -> Force Password Reset modal
    fireEvent.click(screen.getByRole("button", { name: /Quản lý/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Yêu cầu đặt lại mật khẩu/i }));
    expect(screen.getByRole("dialog", { name: /Yêu cầu đặt lại mật khẩu/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Xác nhận yêu cầu/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).endsWith("/users/u-staff-1/force-password-reset"))
      ).toBe(true);
    });

    // 2. Open ActionMenu -> User Sessions modal
    fireEvent.click(screen.getByRole("button", { name: /Quản lý/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Phiên đăng nhập/i }));
    await waitFor(() => {
      expect(screen.getByText("Chrome · Windows")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Đóng hộp thoại/i }));

    // 3. Open ActionMenu -> Warehouse Scope modal & assign WH-HCM-01
    fireEvent.click(screen.getByRole("button", { name: /Quản lý/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Phạm vi kho/i }));
    expect(screen.getByRole("dialog", { name: /Phạm vi kho truy cập/i })).toBeInTheDocument();
    const globalChk = screen.getByLabelText(/Toàn bộ kho/i);
    fireEvent.click(globalChk);
    await waitFor(() => {
      expect(screen.getByText("WH-HCM-01")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByLabelText(/WH-HCM-01/i));
    fireEvent.click(screen.getByRole("button", { name: /Lưu phạm vi kho/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          (c) => String(c[0]).endsWith("/users/u-staff-1/warehouses") && (c[1] as RequestInit)?.method === "PUT"
        )
      ).toBe(true);
    });
  });

  it("ResetPasswordPage prevents duplicate POST /auth/reset-password on rapid double-submit", async () => {
    let resolveReset: ((res: Response) => void) | undefined;
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/auth/reset-password/validate")) {
        return new Response(JSON.stringify({ success: true, data: { valid: true } }), { status: 200 });
      }
      if (url.endsWith("/auth/reset-password") && init?.method === "POST") {
        return new Promise<Response>((resolve) => {
          resolveReset = resolve;
        });
      }
      return new Response("{}", { status: 404 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    renderWithRouter(
      <Routes>
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/login" element={<div>Login Page</div>} />
      </Routes>,
      ["/reset-password?token=valid_reset_token_double_submit_123456"]
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /Đặt lại mật khẩu mới/i })).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Mật khẩu mới"), { target: { value: "ValidNewPass#2026" } });
    fireEvent.change(screen.getByLabelText("Xác nhận mật khẩu mới"), {
      target: { value: "ValidNewPass#2026" },
    });

    const form = screen.getByRole("button", { name: /Xác nhận đặt lại mật khẩu/i }).closest("form")!;
    fireEvent.submit(form);
    fireEvent.submit(form);

    await waitFor(() => {
      const resetCalls = fetchMock.mock.calls.filter(
        (c) => String(c[0]).endsWith("/auth/reset-password") && (c[1] as RequestInit)?.method === "POST"
      );
      expect(resetCalls).toHaveLength(1);
    });

    resolveReset?.(new Response(JSON.stringify({ success: true, data: { reset: true } }), { status: 200 }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /Đặt lại mật khẩu thành công/i })).toBeInTheDocument();
    });
  });

  it("AccountSecurityPage revoking current session navigates to /login without firing POST /auth/logout", async () => {
    mockUserState = {
      id: "u-sec-cur",
      username: "mgr_kho",
      email: "mgr@smartwms.vn",
      full_name: "Trần Văn Quản Lý",
      roles: ["WAREHOUSE_MANAGER"],
      permissions: ["warehouse:read"],
      must_change_password: false,
    };

    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/auth/sessions") && (!init?.method || init.method === "GET")) {
        return new Response(
          JSON.stringify({
            success: true,
            data: [
              {
                id: "sess-cur-only",
                device_label: "Chrome · Linux",
                user_agent: "Mozilla/5.0 Chrome/131.0",
                ip_address: "127.0.0.1",
                remember_me: false,
                created_at: "2026-12-05T07:00:00Z",
                last_activity_at: "2026-12-05T07:15:00Z",
                expires_at: "2026-12-05T19:00:00Z",
                is_current: true,
              },
            ],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/auth/sessions/sess-cur-only") && init?.method === "DELETE") {
        return new Response(JSON.stringify({ success: true, data: { revoked: true, is_current: true } }), {
          status: 200,
        });
      }
      return new Response(JSON.stringify({ success: true, data: {} }), { status: 200 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    renderWithRouter(
      <Routes>
        <Route path="/account/security" element={<AccountSecurityPage />} />
        <Route path="/login" element={<div>Login Redirected Cleanly</div>} />
      </Routes>,
      ["/account/security"]
    );

    await waitFor(() => {
      expect(screen.getByText("Chrome · Linux")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Đăng xuất phiên này/i }));

    await waitFor(() => {
      expect(screen.getByText("Login Redirected Cleanly")).toBeInTheDocument();
    });
    expect(mockLogout).not.toHaveBeenCalled();
    expect(fetchMock.mock.calls.some((c) => String(c[0]).endsWith("/auth/logout"))).toBe(false);
  });
});
