import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { InventoryIntelligencePage } from "@/features/analytics/InventoryIntelligencePage";

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    hasPermission: () => true,
    user: { id: "u1", username: "admin_sys", full_name: "Admin", roles: ["SUPER_ADMIN"], permissions: [] },
  }),
}));

vi.mock("@/context/ToastContext", () => ({
  useToast: () => ({ toast: vi.fn() }),
}));

describe("InventoryIntelligencePage (M2)", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    const store = new Map<string, string>();
    const mockStorage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => store.set(k, String(v)),
      removeItem: (k: string) => store.delete(k),
      clear: () => store.clear(),
      key: (i: number) => Array.from(store.keys())[i] ?? null,
      get length() {
        return store.size;
      },
    };
    Object.defineProperty(globalThis, "localStorage", { value: mockStorage, configurable: true, writable: true });
    Object.defineProperty(window, "localStorage", { value: mockStorage, configurable: true, writable: true });
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it("renders 3x3 ABC-XYZ matrix and filters table when clicking cell AX", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      if (url.includes("/warehouses")) {
        return new Response(
          JSON.stringify({
            success: true,
            data: [{ id: "wh-1", code: "WH-HCM-01", name: "Kho HCM" }],
            meta: { request_id: "r1", timestamp: "2026-12-07T00:00:00Z" },
          }),
          { status: 200 }
        );
      }
      if (url.includes("/intelligence/abc-xyz")) {
        return new Response(
          JSON.stringify({
            success: true,
            data: {
              snapshot_date: "2026-12-07",
              matrix: {
                AX: { sku_count: 3, usage_value_90d: "950000000.00" },
                AY: { sku_count: 1, usage_value_90d: "120000000.00" },
                AZ: { sku_count: 0, usage_value_90d: "0.00" },
                BX: { sku_count: 2, usage_value_90d: "80000000.00" },
                BY: { sku_count: 2, usage_value_90d: "60000000.00" },
                BZ: { sku_count: 1, usage_value_90d: "10000000.00" },
                CX: { sku_count: 0, usage_value_90d: "0.00" },
                CY: { sku_count: 1, usage_value_90d: "5000000.00" },
                CZ: { sku_count: 4, usage_value_90d: "0.00" },
              },
              items: [
                {
                  warehouse_id: "wh-1",
                  warehouse_code: "WH-HCM-01",
                  product_id: "p-1",
                  sku: "SKU-PHM-001",
                  product_name: "Vaccine Cúm",
                  usage_qty_90d: "900.000",
                  usage_value_90d: "378000000.00",
                  cumulative_value_pct: "40.00",
                  weekly_demand_mean: "69.2300",
                  weekly_demand_cv: "0.3500",
                  abc_class: "A",
                  xyz_class: "X",
                  matrix_cell: "AX",
                  is_new_sku: false,
                  override_locked: false,
                },
              ],
            },
            meta: {
              request_id: "r2",
              timestamp: "2026-12-07T00:00:00Z",
              pagination: { page: 1, page_size: 15, total_items: 1, total_pages: 1 },
            },
          }),
          { status: 200 }
        );
      }
      return new Response(
        JSON.stringify({ success: true, data: {}, meta: { request_id: "r3", timestamp: "2026-12-07T00:00:00Z" } }),
        { status: 200 }
      );
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <InventoryIntelligencePage />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("SKU-PHM-001")).toBeInTheDocument();
    });
    expect(screen.getByText("3 SKU")).toBeInTheDocument();

    // Click AX cell and confirm filtered API call
    fireEvent.click(screen.getByText("3 SKU").closest("button")!);
    await waitFor(() => {
      const calledWithAx = fetchMock.mock.calls.some(
        (call) => typeof call[0] === "string" && call[0].includes("abc_class=A&xyz_class=X")
      );
      expect(calledWithAx).toBe(true);
    });
  });
});
