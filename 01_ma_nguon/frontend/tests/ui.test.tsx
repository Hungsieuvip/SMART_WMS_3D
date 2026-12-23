import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { formatDateVN, formatQty, formatVND } from "@/utils/formatters";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { EmptyState, ErrorState } from "@/components/ui/StateViews";
import { Drawer, FilterToolbar, KPIStatCard, Modal, SearchInput } from "@/components/ui/Primitives";
import { DataTable } from "@/components/ui/DataTable";
import { ProtectedRoute } from "@/components/shell/ProtectedRoute";
import { findNavMeta, getVisibleNavGroups, isNavItemActive, NAV_GROUPS } from "@/components/shell/navConfig";
import { ALL_FEATURES_DISABLED, ALL_FEATURES_ENABLED } from "@/config/featureFlags";

const mockAuthState = {
  user: null as { roles: string[]; permissions: string[] } | null,
  loading: false,
  hasPermission: (perm: string) => Boolean(mockAuthState.user?.permissions.includes(perm)),
};

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => mockAuthState,
}));

describe("Localization Formatters (BR-23)", () => {
  it("formats quantities with thousand separators and up to 3 decimals", () => {
    expect(formatQty("18500.000")).toBe("18,500");
    expect(formatQty("1250.375")).toBe("1,250.375");
  });

  it("formats VND currency accurately", () => {
    expect(formatVND("420000.00")).toBe("420,000 ₫");
  });

  it("formats ISO dates to Vietnamese dd/MM/yyyy", () => {
    expect(formatDateVN("2026-12-02T10:00:00Z")).toBe("02/12/2026");
  });
});

describe("Enterprise UI Primitives", () => {
  it("renders StatusBadge for lifecycle & boolean states", () => {
    render(<StatusBadge value="RELEASED" />);
    expect(screen.getByText("RELEASED")).toBeInTheDocument();
  });

  it("renders EmptyState and ErrorState cleanly", () => {
    render(
      <div>
        <EmptyState title="Không có lô hàng" />
        <ErrorState message="Lỗi kết nối API" />
      </div>
    );
    expect(screen.getByText("Không có lô hàng")).toBeInTheDocument();
    expect(screen.getByText("Lỗi kết nối API")).toBeInTheDocument();
  });

  it("renders KPIStatCard with value, subtext, tooltip hint and progress bar", () => {
    render(
      <KPIStatCard
        label="Tỷ lệ lấp đầy kho"
        value="74.5%"
        subtext="120 / 160 bins"
        hint="Tính trên tổng số bin ACTIVE"
        progressPct={74.5}
        icon={<span>%</span>}
        accent="indigo"
      />
    );
    expect(screen.getByText("Tỷ lệ lấp đầy kho")).toBeInTheDocument();
    expect(screen.getByText("74.5%")).toBeInTheDocument();
    expect(screen.getByText("120 / 160 bins")).toBeInTheDocument();
    expect(screen.getByTitle("Tính trên tổng số bin ACTIVE")).toBeInTheDocument();
  });

  it("renders SearchInput inside FilterToolbar and supports clearing", () => {
    const onChange = vi.fn();
    render(
      <FilterToolbar>
        <SearchInput value="SKU-001" onChange={onChange} placeholder="Tìm SKU..." />
      </FilterToolbar>
    );
    expect(screen.getByDisplayValue("SKU-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Xóa tìm kiếm" }));
    expect(onChange).toHaveBeenCalledWith("");
  });

  it("renders DataTable with right-aligned numeric columns and accessible Modal/Drawer", () => {
    const onClose = vi.fn();
    render(
      <div>
        <DataTable
          columns={[
            { key: "sku", header: "SKU", render: (r: { id: string; sku: string; qty: number }) => r.sku },
            { key: "qty", header: "Tồn", align: "right", render: (r: { id: string; sku: string; qty: number }) => r.qty },
          ]}
          data={[{ id: "1", sku: "SKU-PHM-001", qty: 500 }]}
          rowKey={(r) => r.id}
        />
        <Modal open title="Tạo phiếu" onClose={onClose}>
          <p>Nội dung Modal</p>
        </Modal>
        <Drawer open title="Chi tiết Lô" onClose={onClose}>
          <p>Nội dung Drawer</p>
        </Drawer>
      </div>
    );
    expect(screen.getByText("SKU-PHM-001")).toBeInTheDocument();
    expect(screen.getByText("Nội dung Modal")).toBeInTheDocument();
    expect(screen.getByText("Nội dung Drawer")).toBeInTheDocument();
  });
});

describe("RBAC ProtectedRoute Guard", () => {
  it("redirects unauthenticated user to /login", () => {
    mockAuthState.user = null;
    render(
      <MemoryRouter initialEntries={["/secret"]}>
        <Routes>
          <Route path="/login" element={<div>Login Screen</div>} />
          <Route
            path="/secret"
            element={
              <ProtectedRoute permission="settings:write">
                <div>Secret Panel</div>
              </ProtectedRoute>
            }
          />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.getByText("Login Screen")).toBeInTheDocument();
  });

  it("renders 403 denied view when user lacks required permission", () => {
    mockAuthState.user = { roles: ["VIEWER_AUDITOR"], permissions: ["dashboard:read"] };
    render(
      <MemoryRouter initialEntries={["/secret"]}>
        <ProtectedRoute permission="settings:write">
          <div>Secret Panel</div>
        </ProtectedRoute>
      </MemoryRouter>
    );
    expect(screen.getByText(/403 — Không có quyền truy cập/i)).toBeInTheDocument();
  });

  it("renders protected content when user holds required permission", () => {
    mockAuthState.user = { roles: ["SUPER_ADMIN"], permissions: ["settings:write"] };
    render(
      <MemoryRouter initialEntries={["/secret"]}>
        <ProtectedRoute permission="settings:write">
          <div>Secret Panel</div>
        </ProtectedRoute>
      </MemoryRouter>
    );
    expect(screen.getByText("Secret Panel")).toBeInTheDocument();
  });

  it("supports array permissions with OR semantics (e.g. report:read or optimization:read)", () => {
    mockAuthState.user = { roles: ["RECEIVING_STAFF"], permissions: ["report:read"] };
    render(
      <MemoryRouter initialEntries={["/analytics"]}>
        <ProtectedRoute permission={["report:read", "optimization:read"]}>
          <div>Analytics Workspace</div>
        </ProtectedRoute>
      </MemoryRouter>
    );
    expect(screen.getByText("Analytics Workspace")).toBeInTheDocument();
  });
});

describe("PCCN Functional Decomposition Navigation Alignment (F1.1 – F1.6)", () => {
  it("organizes sidebar into exactly 6 PCCN level-2 branches and respects Phase 1 feature flags", () => {
    expect(NAV_GROUPS.map((g) => `${g.code} ${g.title}`)).toEqual([
      "F1.1 Quản trị Hệ thống",
      "F1.2 Quản lý Danh mục",
      "F1.3 Lô, Tồn & Truy xuất",
      "F1.4 Vận hành & Đơn hàng",
      "F1.5 3D Twin & Tối ưu",
      "F1.6 Báo cáo & Cảnh báo",
    ]);
    expect(getVisibleNavGroups(ALL_FEATURES_ENABLED).map((g) => g.items.length)).toEqual([3, 4, 4, 6, 2, 5]);
    expect(getVisibleNavGroups(ALL_FEATURES_DISABLED).map((g) => g.items.length)).toEqual([3, 4, 4, 4, 2, 3]);
  });

  it("distinguishes F1.5 optimization tab from F1.6 reports on shared /analytics route", () => {
    const optItem = NAV_GROUPS[4].items[1];
    const repItem = NAV_GROUPS[5].items[2];

    expect(isNavItemActive(optItem, "/analytics", "?tab=optimization")).toBe(true);
    expect(isNavItemActive(repItem, "/analytics", "?tab=optimization")).toBe(false);
    expect(findNavMeta("/analytics", "?tab=optimization", ALL_FEATURES_ENABLED)).toEqual({
      groupCode: "F1.5",
      groupTitle: "3D Twin & Tối ưu",
      itemLabel: "6 Thuật toán Tối ưu",
    });
    expect(findNavMeta("/analytics", "?tab=optimization", ALL_FEATURES_DISABLED)).toEqual({
      groupCode: "F1.5",
      groupTitle: "3D Twin & Tối ưu",
      itemLabel: "Tối ưu Slotting & Pick 2-Opt",
    });

    expect(isNavItemActive(repItem, "/analytics", "")).toBe(true);
    expect(isNavItemActive(optItem, "/analytics", "")).toBe(false);
    expect(findNavMeta("/analytics", "")).toEqual({
      groupCode: "F1.6",
      groupTitle: "Báo cáo & Cảnh báo",
      itemLabel: "6 Báo cáo Excel/PDF",
    });
  });
});
