import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { applyBinDeltaToScene, getBinColorHex, getLegendForMode } from "@/features/digital-twin/colorUtils";
import type { TwinBin, TwinSceneData } from "@/features/digital-twin/types";
import { ProcurementPage } from "@/features/procurement/ProcurementPage";
import { WorkflowsPage } from "@/features/workflows/WorkflowsPage";

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    hasPermission: () => true,
    user: { id: "u-admin", username: "admin_sys", full_name: "Admin", roles: ["SUPER_ADMIN"], permissions: [] },
  }),
}));

vi.mock("@/context/ToastContext", () => ({
  useToast: () => ({ toast: vi.fn() }),
}));

function makeBin(overrides: Partial<TwinBin> = {}): TwinBin {
  return {
    id: "bin-1",
    code: "HCM-AMB01-L1-B01",
    zone_code: "Z-AMB",
    zone_type: "AMBIENT",
    rack_code: "HCM-AMB01",
    level_number: 1,
    bin_type: "STORAGE",
    status: "ACTIVE",
    visual_state: "OCCUPIED",
    pos_x: 6,
    pos_y: 0,
    pos_z: 10,
    width_m: 1.2,
    height_m: 1.2,
    depth_m: 1.2,
    occupancy_pct: 55,
    pick_count_30d: 12,
    max_age_days: 195,
    rack_load_pct: 104,
    total_qty: "50.000",
    batches: [],
    ...overrides,
  };
}

describe("M3 Track D — Digital Twin 6 Heatmap Color Modes & Delta Reducer", () => {
  it("computes deterministic colors for all 6 heatmap modes and selection/highlight overrides", () => {
    const bin = makeBin();
    expect(getBinColorHex(bin, "STATUS", false, true)).toBe("#38bdf8");
    expect(getBinColorHex(bin, "STATUS", true, false)).toBe("#facc15");
    expect(getBinColorHex(bin, "OCCUPANCY_HEATMAP", false, false)).toBe("#22c55e");
    expect(getBinColorHex(bin, "PICK_VELOCITY", false, false)).toBe("#dc2626");
    expect(getBinColorHex(bin, "AGING_DEAD_STOCK", false, false)).toBe("#991b1b");
    expect(getBinColorHex(bin, "RACK_STRUCTURAL_LOAD", false, false)).toBe("#b91c1c");
    expect(getLegendForMode("PICK_VELOCITY").length).toBeGreaterThanOrEqual(4);
    expect(getLegendForMode("RACK_STRUCTURAL_LOAD").length).toBeGreaterThanOrEqual(4);
  });

  it("applies live WebSocket bin delta patches immutably without mutating original scene", () => {
    const scene: TwinSceneData = {
      warehouse: {
        id: "wh-1",
        code: "WH-HCM-01",
        name: "Kho HCM",
        floor_width_m: "40",
        floor_depth_m: "30",
        ceiling_height_m: "9",
        inbound_dock_x: "8",
        inbound_dock_z: "2",
        outbound_dock_x: "30",
        outbound_dock_z: "2",
      },
      sequence: 5,
      zones: [],
      bins: [makeBin()],
    };
    const next = applyBinDeltaToScene(
      scene,
      [{ bin_id: "bin-1", total_qty: "95.000", occupancy_pct: 92, visual_state: "FULL" }],
      6
    );
    expect(next.sequence).toBe(6);
    expect(next.bins[0].visual_state).toBe("FULL");
    expect(scene.bins[0].visual_state).toBe("OCCUPIED");
  });
});

describe("M3 Track C & F — ProcurementPage & WorkflowsPage Integration", () => {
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

  it("renders ProcurementPage replenishment suggestions and switches to PR tab", async () => {
    globalThis.fetch = vi.fn().mockImplementation(async (url: string) => {
      const ok = (data: unknown) =>
        new Response(JSON.stringify({ success: true, data, meta: { request_id: "r1", timestamp: "2026-12-08T00:00:00Z" } }), {
          status: 200,
        });
      if (url.includes("/replenishment/suggestions")) {
        return ok([
          {
            id: "sg-1",
            warehouse_id: "wh-1",
            warehouse_code: "WH-HCM-01",
            product_id: "p-1",
            sku: "SKU-PHM-001",
            product_name: "Vaccine Cúm",
            supplier_name: "PharmaCorp",
            available_qty: "10.000",
            in_flight_po_qty: "0.000",
            dynamic_rop: "100.000",
            recommended_qty: "120.000",
            urgency: "CRITICAL",
            status: "OPEN",
            rationale: "Stockout risk",
          },
        ]);
      }
      if (url.includes("/purchase-requisitions")) {
        return ok([
          {
            id: "pr-1",
            pr_code: "PR-20261208-AAA111",
            warehouse_code: "WH-HCM-01",
            source_type: "REPLENISHMENT",
            status: "APPROVED",
            needed_by: "2026-12-15",
            total_est_vnd: "15000000.00",
            requester_name: "Admin",
            items: [{ id: "i1", sku: "SKU-PHM-001", requested_qty: "120", est_unit_price: "125000" }],
          },
        ]);
      }
      if (url.includes("/inbound-orders/expected-schedule")) {
        return ok({ as_of: "2026-12-08", overdue_count: 0, total_expected_arrivals: 0, arrivals: [] });
      }
      if (url.includes("/suppliers/evaluations")) {
        return ok({ period_start: "2026-09-09", period_end: "2026-12-08", evaluations: [] });
      }
      return ok([]);
    }) as typeof fetch;

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ProcurementPage />
      </QueryClientProvider>
    );

    await waitFor(() => expect(screen.getByText("SKU-PHM-001")).toBeTruthy());
    fireEvent.click(screen.getByText("2. Yêu cầu Mua (PR)"));
    await waitFor(() => expect(screen.getByText("PR-20261208-AAA111")).toBeTruthy());
  });

  it("renders WorkflowsPage pending multi-level approval inbox and approves step", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      const ok = (data: unknown) =>
        new Response(JSON.stringify({ success: true, data, meta: { request_id: "r2", timestamp: "2026-12-08T00:00:00Z" } }), {
          status: 200,
        });
      if (url.includes("/approvals/apr-1/approve") && init?.method === "POST") {
        return ok({ id: "apr-1", status: "APPROVED" });
      }
      if (url.includes("/approvals/pending")) {
        return ok([
          {
            id: "apr-1",
            entity_type: "PURCHASE_REQUISITION",
            entity_code: "PR-20261208-HIGH01",
            current_level: 1,
            total_levels: 2,
            status: "PENDING",
            amount_vnd: "100000000.00",
            requester_name: "Lê Hoàng Nam",
            summary: "PR giá trị cao",
            created_at: "2026-12-08T01:00:00Z",
            steps: [
              { id: "s1", step_level: 1, required_role_code: "WAREHOUSE_MANAGER", status: "PENDING", decider_name: null, decision_note: null },
              { id: "s2", step_level: 2, required_role_code: "SUPER_ADMIN", status: "PENDING", decider_name: null, decision_note: null },
            ],
          },
        ]);
      }
      if (url.includes("/sla/dashboard")) {
        return ok({
          summary: { total_tracked: 2, on_track: 2, at_risk: 0, breached: 0, met: 0, compliance_pct: 100 },
          active_items: [],
        });
      }
      return ok([]);
    });
    globalThis.fetch = fetchMock as typeof fetch;

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <WorkflowsPage />
      </QueryClientProvider>
    );

    await waitFor(() => expect(screen.getByText("PR-20261208-HIGH01")).toBeTruthy());
    fireEvent.click(screen.getByText("Phê duyệt"));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/approvals/apr-1/approve"),
        expect.objectContaining({ method: "POST" })
      )
    );
  });
});

