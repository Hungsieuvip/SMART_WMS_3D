import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ALL_FEATURES_DISABLED, ALL_FEATURES_ENABLED } from "../src/config/featureFlags";
import {
  filterPermissionsByFlags,
  type PermissionCatalogItem,
} from "../src/features/admin/rbacMatrixUtils";
import { UsersRolesPage } from "../src/features/admin/UsersRolesPage";

const mockApiRequest = vi.fn();

vi.mock("@/services/api/httpClient", () => ({
  apiRequest: (...args: unknown[]) => mockApiRequest(...args),
  ApiClientError: class extends Error {},
}));

vi.mock("@/context/ToastContext", () => ({
  useToast: () => ({ toast: vi.fn() }),
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-admin", username: "admin_sys", roles: ["SUPER_ADMIN"], permissions: ["user:read", "user:create"] },
    loading: false,
    hasPermission: () => true,
  }),
}));

const SAMPLE_PERMS: PermissionCatalogItem[] = [
  { id: "1", code: "product:read", module_id: "MOD-02", action: "read", description: "Xem sản phẩm", feature_flag: null },
  { id: "2", code: "inbound:receive", module_id: "MOD-07", action: "execute", description: "Nhận hàng", feature_flag: null },
  { id: "3", code: "supplier:read", module_id: "MOD-11", action: "read", description: "Xem nhà cung cấp", feature_flag: null },
  { id: "4", code: "optimization:run", module_id: "MOD-14", action: "execute", description: "Chạy Slotting", feature_flag: null },
  { id: "5", code: "procurement:read", module_id: "MOD-11", action: "read", description: "Xem PR/PO", feature_flag: "FEATURE_PROCUREMENT" },
  { id: "6", code: "sales_order:read", module_id: "MOD-12", action: "read", description: "Xem đơn bán", feature_flag: "FEATURE_SALES_ORDERS" },
  { id: "7", code: "workflow:manage", module_id: "MOD-18", action: "update", description: "Quản trị SLA/Workflow", feature_flag: "FEATURE_WORKFLOWS" },
];

describe("Phase 3 RBAC Permission Matrix Filtering", () => {
  beforeEach(() => {
    mockApiRequest.mockReset();
  });

  it("hides procurement:*, sales_order:* and workflow:manage when flags are off while restoring all when flags are on", () => {
    const leanCodes = filterPermissionsByFlags(SAMPLE_PERMS, ALL_FEATURES_DISABLED).map((p) => p.code);
    expect(leanCodes).toEqual(["product:read", "inbound:receive", "supplier:read", "optimization:run"]);

    const fullCodes = filterPermissionsByFlags(SAMPLE_PERMS, ALL_FEATURES_ENABLED).map((p) => p.code);
    expect(fullCodes).toHaveLength(7);
    expect(fullCodes).toContain("procurement:read");
    expect(fullCodes).toContain("sales_order:read");
    expect(fullCodes).toContain("workflow:manage");
  });

  it("renders RBAC Permission Matrix tab on UsersRolesPage hiding disabled-module permissions by default", async () => {
    mockApiRequest.mockImplementation(async (path: string) => {
      if (path.startsWith("/users")) {
        return { data: [] };
      }
      if (path.startsWith("/roles")) {
        return {
          data: [
            { code: "SUPER_ADMIN", name: "Quản trị hệ thống", permissions: SAMPLE_PERMS.map((p) => p.code) },
            { code: "RECEIVING_STAFF", name: "Nhân viên nhập kho", permissions: ["product:read", "inbound:receive"] },
          ],
        };
      }
      if (path.startsWith("/warehouses")) {
        return { data: [] };
      }
      if (path.startsWith("/permissions")) {
        return { data: SAMPLE_PERMS };
      }
      return { data: [] };
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/users"]}>
          <UsersRolesPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("tab", { name: /Ma trận Phân quyền RBAC/i }));

    await waitFor(() => {
      expect(screen.getByText("inbound:receive")).toBeInTheDocument();
    });
    expect(screen.getByText("product:read")).toBeInTheDocument();
    expect(screen.getByText("supplier:read")).toBeInTheDocument();
    expect(screen.getByText("optimization:run")).toBeInTheDocument();
    expect(screen.queryByText("procurement:read")).not.toBeInTheDocument();
    expect(screen.queryByText("sales_order:read")).not.toBeInTheDocument();
    expect(screen.queryByText("workflow:manage")).not.toBeInTheDocument();
    expect(screen.getByText(/Đã ẩn 3 quyền thuộc phân hệ đang tắt cờ/i)).toBeInTheDocument();
  });
});

