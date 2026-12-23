import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { getBinColorHex } from "../src/features/digital-twin/colorUtils";
import type { TwinBin } from "../src/features/digital-twin/types";
import { ProductsPage } from "../src/features/products/ProductsPage";
import { LoginPage } from "../src/features/auth/LoginPage";
import { SettingsPage } from "../src/features/admin/SettingsPage";

const mockApiRequest = vi.fn();
const mockToast = vi.fn();
const mockLogin = vi.fn();

vi.mock("@/services/api/httpClient", () => ({
  apiRequest: (...args: unknown[]) => mockApiRequest(...args),
  ApiClientError: class extends Error {},
}));

vi.mock("@/context/ToastContext", () => ({
  useToast: () => ({ toast: mockToast }),
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: null,
    loading: false,
    login: mockLogin,
    hasPermission: () => true,
  }),
}));

describe("Phase 2 Streamlining UI & 3D Safety Invariants", () => {
  beforeEach(() => {
    mockApiRequest.mockReset();
    mockToast.mockReset();
    mockLogin.mockReset();
  });

  it("renders RECALLED bins in crimson red (#be123c) across all 3 kept heatmap modes", () => {
    const recalledBin: TwinBin = {
      id: "b-1",
      code: "BIN-A-01",
      zone_code: "Z-COLD",
      zone_type: "COLD",
      rack_code: "R-01",
      level_number: 1,
      bin_type: "STANDARD",
      status: "AVAILABLE",
      visual_state: "RECALLED",
      pos_x: 0,
      pos_y: 0,
      pos_z: 0,
      width_m: 1,
      height_m: 1,
      depth_m: 1,
      occupancy_pct: 45,
      pick_count_30d: 8,
      total_qty: "100",
      batches: [
        {
          batch_id: "bat-1",
          batch_code: "LOT-RECALL-01",
          sku: "SKU-01",
          product_name: "SP 01",
          status: "RECALLED",
          expiry_date: "2027-06-01",
          qty_on_hand: "100",
          qty_reserved: "0",
          qty_quarantined: "100",
          qty_available: "0",
        },
      ],
    };

    expect(getBinColorHex(recalledBin, "OCCUPANCY_HEATMAP", false, false)).toBe("#be123c");
    expect(getBinColorHex(recalledBin, "EXPIRY_RISK", false, false)).toBe("#be123c");
    expect(getBinColorHex(recalledBin, "PICK_VELOCITY", false, false)).toBe("#be123c");
  });

  it("embeds Category Tree tab inside /products and supports ?tab=categories", async () => {
    mockApiRequest.mockImplementation(async (path: string) => {
      if (path.startsWith("/categories")) {
        return {
          data: [
            {
              id: "cat-1",
              code: "CAT-PHARMA",
              name: "Dược phẩm",
              parent_id: null,
              requires_qc: true,
              requires_expiry: true,
              storage_requirement: "COLD",
            },
            {
              id: "cat-2",
              code: "CAT-VACCINE",
              name: "Vắc-xin lạnh sâu",
              parent_id: "cat-1",
              requires_qc: true,
              requires_expiry: true,
              storage_requirement: "FROZEN",
            },
          ],
        };
      }
      if (path.startsWith("/products")) {
        return { data: [], meta: { pagination: { page: 1, page_size: 15, total_items: 0, total_pages: 1 } } };
      }
      return { data: [] };
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/products?tab=categories"]}>
          <Routes>
            <Route path="/products" element={<ProductsPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("CAT-PHARMA")).toBeInTheDocument();
    });
    expect(screen.getByText("CAT-VACCINE")).toBeInTheDocument();
    expect(screen.getByText(/Cha: CAT-PHARMA/)).toBeInTheDocument();
  });

  it("disables 30-day Remember Me checkbox on LoginPage when operational floor account is selected", () => {
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <LoginPage />
      </MemoryRouter>,
    );

    const rememberCheckbox = screen.getByLabelText(/Ghi nhớ đăng nhập/i) as HTMLInputElement;
    // Default demo account mgr_kho (Manager) can check Remember Me
    expect(rememberCheckbox.disabled).toBe(false);
    fireEvent.click(rememberCheckbox);
    expect(rememberCheckbox.checked).toBe(true);

    // Selecting Receiving Staff quick-fill unchecks and disables Remember Me
    fireEvent.click(screen.getByRole("button", { name: "Receiving Staff" }));
    expect(rememberCheckbox.checked).toBe(false);
    expect(rememberCheckbox.disabled).toBe(true);
    expect(screen.getByText(/Đã tắt Remember Me dài hạn cho vai trò vận hành kho/i)).toBeInTheDocument();
  });

  it("renders operational & Remember-Me role controls cleanly in SettingsPage", async () => {
    mockApiRequest.mockResolvedValue({
      data: [
        {
          key: "default_picking_strategy",
          value: "FEFO",
          category: "OUTBOUND",
          description: "Chiến lược xuất kho mặc định",
          is_sensitive: false,
        },
        {
          key: "remember_me_allowed_roles",
          value: ["SUPER_ADMIN", "WAREHOUSE_MANAGER"],
          category: "SECURITY",
          description: "Vai trò được phép dùng Ghi nhớ đăng nhập",
          is_sensitive: true,
        },
      ],
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("remember_me_allowed_roles")).toBeInTheDocument();
    });
    expect(screen.getByText(/Nhân viên nhập kho \(RECEIVING_STAFF\)/)).toBeInTheDocument();
    expect(screen.getByDisplayValue(/FEFO/)).toBeInTheDocument();
  });
});

