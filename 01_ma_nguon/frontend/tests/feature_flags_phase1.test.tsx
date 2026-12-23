import { describe, expect, it, vi, beforeAll, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  ALL_FEATURES_DISABLED,
  ALL_FEATURES_ENABLED,
  FEATURE_FLAGS,
  readFeatureFlags,
} from "../src/config/featureFlags";
import { getVisibleNavGroups, findNavMeta } from "../src/components/shell/navConfig";
import { DashboardPage } from "../src/features/dashboard/DashboardPage";
import { FeatureRoute } from "../src/App";

const mockApiRequest = vi.fn();

vi.mock("@/services/api/httpClient", () => ({
  apiRequest: (...args: unknown[]) => mockApiRequest(...args),
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: {
      id: "u-1",
      username: "mgr_kho",
      roles: ["WAREHOUSE_MANAGER"],
      permissions: ["dashboard:read", "warehouse:read", "alert:read", "report:read"],
    },
    isLoading: false,
    hasPermission: () => true,
  }),
}));

vi.mock("@/context/ThemeContext", () => ({
  useTheme: () => ({ theme: "light", toggleTheme: vi.fn() }),
}));

describe("Phase 1 Centralized Feature Flags (ERP/BI/BPM Hiding)", () => {
  beforeAll(() => {
    if (typeof globalThis.ResizeObserver === "undefined") {
      globalThis.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
      };
    }
  });

  beforeEach(() => {
    mockApiRequest.mockReset();
  });

  it("defaults all 7 centralized feature flags to false", () => {
    expect(FEATURE_FLAGS).toEqual(ALL_FEATURES_DISABLED);
    expect(readFeatureFlags({})).toEqual(ALL_FEATURES_DISABLED);
    expect(
      readFeatureFlags({
        VITE_FEATURE_PROCUREMENT: "true",
        VITE_FEATURE_SALES_ORDERS: "1",
        VITE_FEATURE_WORKFLOWS: "yes",
        VITE_FEATURE_INTELLIGENCE: "true",
        VITE_FEATURE_TWIN_PLAYBACK: "true",
        VITE_FEATURE_TWIN_WHATIF: "true",
        VITE_FEATURE_OPT_ADVANCED: "true",
      }),
    ).toEqual(ALL_FEATURES_ENABLED);
  });

  it("hides Procurement, Sales Orders, Intelligence and Workflows from sidebar when flags are off", () => {
    const leanGroups = getVisibleNavGroups(ALL_FEATURES_DISABLED);
    const leanPaths = leanGroups.flatMap((g) => g.items.map((i) => i.to));

    expect(leanPaths).not.toContain("/procurement");
    expect(leanPaths).not.toContain("/orders");
    expect(leanPaths).not.toContain("/intelligence");
    expect(leanPaths).not.toContain("/workflows");
    expect(leanPaths).toContain("/inbound");
    expect(leanPaths).toContain("/outbound");
    expect(leanPaths).toContain("/suppliers");
    expect(leanPaths).toContain("/dashboard");
    expect(leanPaths).toContain("/analytics");
    expect(leanPaths).not.toContain("/categories");
    expect(leanGroups.map((g) => g.items.length)).toEqual([3, 4, 4, 4, 2, 3]);

    expect(findNavMeta("/procurement", "", ALL_FEATURES_DISABLED)).toBeNull();
    expect(findNavMeta("/orders", "", ALL_FEATURES_DISABLED)).toBeNull();
    expect(findNavMeta("/intelligence", "", ALL_FEATURES_DISABLED)).toBeNull();
    expect(findNavMeta("/workflows", "", ALL_FEATURES_DISABLED)).toBeNull();

    // Restoring all flags brings back optional modules while /categories stays merged into /products
    const fullGroups = getVisibleNavGroups(ALL_FEATURES_ENABLED);
    expect(fullGroups.map((g) => g.items.length)).toEqual([3, 4, 4, 6, 2, 5]);
  });

  it("runs DashboardPage strictly on /dashboard/overview (public.*) without calling BI/Intelligence endpoints when FEATURE_INTELLIGENCE=false", async () => {
    mockApiRequest.mockImplementation(async (path: string) => {
      if (path.startsWith("/warehouses")) {
        return { data: [{ id: "wh-1", code: "WH-HCM-01", name: "Kho HCM" }] };
      }
      if (path.startsWith("/dashboard/overview")) {
        return {
          data: {
            scope: "FULL",
            kpis: {
              total_qty_on_hand: "18500.000",
              total_qty_available: "14450.000",
              total_qty_reserved: "3500.000",
              total_qty_quarantined: "550.000",
              total_inventory_value_vnd: "1500000000.00",
              space_occupancy_pct: 64.5,
              pending_qc_batches: 2,
              expiring_soon_batches: 1,
              expiry_warning_days: 30,
              open_high_critical_alerts: 1,
            },
            zone_occupancy: [{ zone_code: "Z-HCM-COLD", zone_type: "COLD", occupancy_pct: 70 }],
            warehouses: [
              {
                warehouse_id: "wh-1",
                warehouse_code: "WH-HCM-01",
                warehouse_name: "Kho HCM",
                qty_on_hand: "18500",
                qty_reserved: "3500",
                qty_quarantined: "550",
                qty_available: "14450",
              },
            ],
            daily_movements: [{ date: "2026-12-05", inbound_units: 120, outbound_units: 80 }],
            low_stock_products: [
              {
                product_id: "p-1",
                sku: "SKU-LOW-01",
                product_name: "Thuốc thử cận mức",
                qty_available: "10",
                min_stock_level: "50",
                shortage_qty: "40",
              },
            ],
          },
        };
      }
      if (path.startsWith("/alerts")) {
        return { data: [] };
      }
      throw new Error(`Unexpected API call when FEATURE_INTELLIGENCE=false: ${path}`);
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/dashboard"]}>
          <DashboardPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("SKU Dưới Mức Tồn Tối Thiểu")).toBeInTheDocument();
    });
    expect(screen.getByText("Tổng quan Điều hành Kho")).toBeInTheDocument();
    expect(screen.getByText("SKU-LOW-01")).toBeInTheDocument();

    const calledPaths = mockApiRequest.mock.calls.map((c) => String(c[0]));
    expect(calledPaths.some((p) => p.startsWith("/dashboard/overview"))).toBe(true);
    expect(calledPaths.some((p) => p.includes("/bi/kpis/overview"))).toBe(false);
    expect(calledPaths.some((p) => p.includes("/intelligence/stockout-risk"))).toBe(false);

    // Zero links to /intelligence rendered
    const links = screen.getAllByRole("link").map((el) => el.getAttribute("href"));
    expect(links).not.toContain("/intelligence");
  });

  it("redirects disabled Phase 1 routes (/procurement, /orders, /workflows, /intelligence) to /dashboard", () => {
    const cases: Array<[string, "FEATURE_PROCUREMENT" | "FEATURE_SALES_ORDERS" | "FEATURE_WORKFLOWS" | "FEATURE_INTELLIGENCE"]> = [
      ["/procurement", "FEATURE_PROCUREMENT"],
      ["/orders", "FEATURE_SALES_ORDERS"],
      ["/workflows", "FEATURE_WORKFLOWS"],
      ["/intelligence", "FEATURE_INTELLIGENCE"],
    ];

    for (const [path, flag] of cases) {
      const { unmount } = render(
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/dashboard" element={<div>DASHBOARD_LANDING</div>} />
            <Route
              path={path}
              element={
                <FeatureRoute flag={flag}>
                  <div>HIDDEN_MODULE</div>
                </FeatureRoute>
              }
            />
          </Routes>
        </MemoryRouter>,
      );
      expect(screen.getByText("DASHBOARD_LANDING")).toBeInTheDocument();
      expect(screen.queryByText("HIDDEN_MODULE")).not.toBeInTheDocument();
      unmount();
    }
  });
});
