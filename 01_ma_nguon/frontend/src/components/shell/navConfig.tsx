import React from "react";
import {
  FEATURE_FLAGS,
  isFeatureEnabled,
  type FeatureFlagKey,
  type FeatureFlagsMap,
} from "@/config/featureFlags";
import {
  LayoutDashboard,
  Box,
  Package,
  Layers,
  QrCode,
  Warehouse,
  Grid3X3,
  Boxes,
  ArrowDownToLine,
  ArrowUpFromLine,
  ArrowLeftRight,
  ShieldCheck,
  Truck,
  ShoppingCart,
  BarChart3,
  Bell,
  Users,
  FileSearch,
  Settings,
  Sparkles,
  ClipboardCheck,
  TrendingUp,
  FileSpreadsheet,
  GitPullRequest,
} from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  shortLabel?: string;
  icon: React.ReactNode;
  perm: string;
  /** Optional query param key/value discriminator for routes sharing a pathname (e.g. /analytics). */
  matchTab?: string | null;
  /** Optional feature flag gating visibility in sidebar navigation. */
  featureFlag?: FeatureFlagKey;
}

export interface NavGroup {
  code: string;
  title: string;
  items: NavItem[];
}

/**
 * 6 nhánh cấp 2 (F1.1 – F1.6) khớp 1-1 với Sơ đồ Phân cấp Chức năng (PCCN) SmartWMS 3D.
 * Lưu ý: Xác thực JWT (/login · refresh) thuộc F1.1 là cổng đăng nhập trước khi vào hệ thống
 * và thanh trạng thái phiên JWT trong menu tài khoản (AppHeader).
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    code: "F1.1",
    title: "Quản trị Hệ thống",
    items: [
      { to: "/users", label: "Người dùng & RBAC", icon: <Users className="h-4 w-4" />, perm: "user:read" },
      { to: "/audit-logs", label: "Nhật ký Kiểm toán", icon: <FileSearch className="h-4 w-4" />, perm: "audit:read" },
      { to: "/settings", label: "Cấu hình Hệ thống", icon: <Settings className="h-4 w-4" />, perm: "settings:read_non_sensitive" },
    ],
  },
  {
    code: "F1.2",
    title: "Quản lý Danh mục",
    items: [
      { to: "/products", label: "Sản phẩm & Danh mục", icon: <Package className="h-4 w-4" />, perm: "product:read" },
      { to: "/suppliers", label: "Nhà cung cấp", icon: <Truck className="h-4 w-4" />, perm: "supplier:read" },
      { to: "/warehouses", label: "Quản lý Nhà kho", icon: <Warehouse className="h-4 w-4" />, perm: "warehouse:read" },
      { to: "/storage-locations", label: "Vị trí 4 cấp 3D", icon: <Grid3X3 className="h-4 w-4" />, perm: "warehouse:read" },
    ],
  },
  {
    code: "F1.3",
    title: "Lô, Tồn & Truy xuất",
    items: [
      { to: "/batches", label: "Vòng đời Lô hàng", icon: <Layers className="h-4 w-4" />, perm: "batch:read" },
      { to: "/inventory", label: "Sổ cái & Kiểm kê", icon: <Boxes className="h-4 w-4" />, perm: "inventory:read" },
      { to: "/cycle-counts", label: "Kiểm kê Định kỳ & QR", icon: <ClipboardCheck className="h-4 w-4" />, perm: "inventory:read" },
      { to: "/traceability", label: "Truy xuất, QR, Recall", icon: <QrCode className="h-4 w-4" />, perm: "traceability:read" },
    ],
  },
  {
    code: "F1.4",
    title: "Vận hành & Đơn hàng",
    items: [
      {
        to: "/procurement",
        label: "Mua hàng (PR/PO)",
        icon: <FileSpreadsheet className="h-4 w-4" />,
        perm: "procurement:read",
        featureFlag: "FEATURE_PROCUREMENT",
      },
      { to: "/inbound", label: "Nhập kho & Putaway", icon: <ArrowDownToLine className="h-4 w-4" />, perm: "inbound:read" },
      { to: "/quality-control", label: "Kiểm soát Chất lượng", icon: <ShieldCheck className="h-4 w-4" />, perm: "qc:read" },
      {
        to: "/orders",
        label: "Đơn bán hàng",
        icon: <ShoppingCart className="h-4 w-4" />,
        perm: "sales_order:read",
        featureFlag: "FEATURE_SALES_ORDERS",
      },
      { to: "/outbound", label: "Xuất kho FEFO/FIFO", icon: <ArrowUpFromLine className="h-4 w-4" />, perm: "outbound:read" },
      { to: "/transfers", label: "Điều chuyển 2 pha", icon: <ArrowLeftRight className="h-4 w-4" />, perm: "transfer:read" },
    ],
  },
  {
    code: "F1.5",
    title: "3D Twin & Tối ưu",
    items: [
      { to: "/digital-twin", label: "Bản sao số 3D", icon: <Box className="h-4 w-4" />, perm: "digital_twin:read" },
      {
        to: "/analytics?tab=optimization",
        label: "6 Thuật toán Tối ưu",
        icon: <Sparkles className="h-4 w-4" />,
        perm: "optimization:read",
        matchTab: "optimization",
      },
    ],
  },
  {
    code: "F1.6",
    title: "Báo cáo & Cảnh báo",
    items: [
      { to: "/dashboard", label: "Dashboard Điều hành", icon: <LayoutDashboard className="h-4 w-4" />, perm: "dashboard:read" },
      {
        to: "/intelligence",
        label: "Phân tích & BI Tồn kho",
        icon: <TrendingUp className="h-4 w-4" />,
        perm: "report:read",
        featureFlag: "FEATURE_INTELLIGENCE",
      },
      {
        to: "/analytics",
        label: "6 Báo cáo Excel/PDF",
        icon: <BarChart3 className="h-4 w-4" />,
        perm: "report:read",
        matchTab: null,
      },
      { to: "/notifications", label: "Cảnh báo Realtime", icon: <Bell className="h-4 w-4" />, perm: "alert:read" },
      {
        to: "/workflows",
        label: "Phê duyệt, SLA & Ngoại lệ",
        icon: <GitPullRequest className="h-4 w-4" />,
        perm: "dashboard:read",
        featureFlag: "FEATURE_WORKFLOWS",
      },
    ],
  },
];

export function getVisibleNavGroups(flags: FeatureFlagsMap = FEATURE_FLAGS): NavGroup[] {
  return NAV_GROUPS.map((group) => ({
    ...group,
    items: group.items
      .filter((item) => !item.featureFlag || isFeatureEnabled(item.featureFlag, flags))
      .map((item) =>
        item.to === "/analytics?tab=optimization" && !isFeatureEnabled("FEATURE_OPT_ADVANCED", flags)
          ? { ...item, label: "Tối ưu Slotting & Pick 2-Opt" }
          : item,
      ),
  })).filter((group) => group.items.length > 0);
}

export function isNavItemActive(item: NavItem, pathname: string, search = ""): boolean {
  const [itemPath] = item.to.split("?");
  const pathMatched = pathname === itemPath || pathname.startsWith(`${itemPath}/`);
  if (!pathMatched) return false;

  if (item.matchTab !== undefined) {
    const currentTab = new URLSearchParams(search).get("tab");
    if (item.matchTab === null) {
      return currentTab !== "optimization";
    }
    return currentTab === item.matchTab;
  }

  return true;
}

export function findNavMeta(
  pathname: string,
  search = "",
  flags: FeatureFlagsMap = FEATURE_FLAGS,
): { groupCode: string; groupTitle: string; itemLabel: string } | null {
  for (const group of getVisibleNavGroups(flags)) {
    for (const item of group.items) {
      if (isNavItemActive(item, pathname, search)) {
        return { groupCode: group.code, groupTitle: group.title, itemLabel: item.label };
      }
    }
  }
  return null;
}
