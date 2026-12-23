import {
  FEATURE_FLAGS,
  isFeatureEnabled,
  type FeatureFlagKey,
  type FeatureFlagsMap,
} from "@/config/featureFlags";

export interface PermissionCatalogItem {
  id: string;
  code: string;
  module_id: string;
  action: string;
  description: string | null;
  feature_flag?: string | null;
}

export interface RoleCatalogItem {
  id?: string;
  code: string;
  name: string;
  description?: string | null;
  permissions?: string[];
}

export function getPermissionFeatureFlag(code: string): FeatureFlagKey | null {
  if (code.startsWith("procurement:")) return "FEATURE_PROCUREMENT";
  if (code.startsWith("sales_order:")) return "FEATURE_SALES_ORDERS";
  if (code === "workflow:manage") return "FEATURE_WORKFLOWS";
  return null;
}

export function filterPermissionsByFlags(
  permissions: PermissionCatalogItem[],
  flags: FeatureFlagsMap = FEATURE_FLAGS,
): PermissionCatalogItem[] {
  return permissions.filter((perm) => {
    const flag = getPermissionFeatureFlag(perm.code);
    return !flag || isFeatureEnabled(flag, flags);
  });
}

export function getModuleLabel(
  moduleId: string,
  permCode: string,
  flags: FeatureFlagsMap = FEATURE_FLAGS,
): string {
  if (permCode.startsWith("procurement:")) return "MOD-11B · Mua hàng (PR / PO)";
  if (permCode === "workflow:manage") return "MOD-18B · Tự động hóa Quy trình & SLA";

  const labels: Record<string, string> = {
    "MOD-01": "MOD-01 · Dashboard Điều hành",
    "MOD-02": "MOD-02 · Sản phẩm & Cây Danh mục",
    "MOD-03": "MOD-03 · Vòng đời Lô hàng",
    "MOD-04": "MOD-04 · Truy xuất QR & Thu hồi Lô",
    "MOD-05": "MOD-05 · Nhà kho & Vị trí 4 cấp 3D",
    "MOD-06": "MOD-06 · Tồn kho, Kiểm kê & Quét QR",
    "MOD-07": "MOD-07 · Nhập kho & Putaway",
    "MOD-08": "MOD-08 · Xuất kho FEFO/FIFO",
    "MOD-09": "MOD-09 · Điều chuyển 2 pha",
    "MOD-10": "MOD-10 · Kiểm soát Chất lượng (QC)",
    "MOD-11": "MOD-11 · Nhà cung cấp",
    "MOD-12": "MOD-12 · Đơn bán hàng",
    "MOD-13": "MOD-13 · Bản sao số 3D Digital Twin",
    "MOD-14": isFeatureEnabled("FEATURE_OPT_ADVANCED", flags)
      ? "MOD-14 · 6 Thuật toán Tối ưu"
      : "MOD-14 · Tối ưu Sắp xếp Kệ ABC (Slotting)",
    "MOD-15": "MOD-15 · 6 Báo cáo Thống kê (Excel/PDF)",
    "MOD-16": "MOD-16 · Cảnh báo Hệ thống Realtime",
    "MOD-17": "MOD-17 · Người dùng & Vai trò RBAC",
    "MOD-18": "MOD-18 · Nhật ký Kiểm toán & Cấu hình",
  };
  return labels[moduleId] ?? moduleId;
}

export const ROLE_SHORT_LABELS: Array<{ code: string; short: string; title: string }> = [
  { code: "SUPER_ADMIN", short: "SA", title: "Super Admin" },
  { code: "WAREHOUSE_MANAGER", short: "WM", title: "Warehouse Manager" },
  { code: "INVENTORY_CONTROLLER", short: "IC", title: "Inventory Controller" },
  { code: "RECEIVING_STAFF", short: "RS", title: "Receiving Staff" },
  { code: "PICKING_DISPATCH_STAFF", short: "PDS", title: "Picking & Dispatch Staff" },
  { code: "QC_INSPECTOR", short: "QC", title: "QC Inspector" },
  { code: "VIEWER_AUDITOR", short: "VA", title: "Viewer / Auditor" },
];

