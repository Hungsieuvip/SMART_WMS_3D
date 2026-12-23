import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Clock,
  Database,
  FileSpreadsheet,
  Gauge,
  Grid3X3,
  Layers,
  Play,
  RefreshCw,
  ShieldCheck,
  Sliders,
  TrendingUp,
} from "lucide-react";
import { apiDownloadBlob, apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ChartCard, FilterToolbar, FormField, KPIStatCard, Modal, PageHeader, SearchInput } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateTimeVN, formatQty, formatVND } from "@/utils/formatters";

interface WarehouseItem {
  id: string;
  code: string;
  name: string;
}

interface AbcXyzRow {
  warehouse_id: string;
  warehouse_code: string;
  product_id: string;
  sku: string;
  product_name: string;
  usage_qty_90d: string;
  usage_value_90d: string;
  cumulative_value_pct: string;
  weekly_demand_mean: string;
  weekly_demand_cv: string | null;
  abc_class: string;
  xyz_class: string;
  matrix_cell: string;
  is_new_sku: boolean;
  override_locked: boolean;
}

interface AbcXyzPayload {
  snapshot_date: string | null;
  matrix: Record<string, { sku_count: number; usage_value_90d: string }>;
  items: AbcXyzRow[];
}

interface AgingRow {
  warehouse_id: string;
  warehouse_code: string;
  product_id: string;
  sku: string;
  product_name: string;
  category_name: string;
  qty_0_30: string;
  qty_31_60: string;
  qty_61_90: string;
  qty_91_180: string;
  qty_180_plus: string;
  total_qty: string;
  total_value_vnd: string;
  max_age_days: number;
  days_since_last_outbound: number | null;
  status_flag: string;
  projected_expiry_waste_qty: string;
  projected_expiry_waste_vnd: string;
}

interface AgingPayload {
  snapshot_date: string | null;
  buckets: Record<string, string>;
  total_value_vnd: string;
  projected_expiry_waste_qty: string;
  projected_expiry_waste_vnd: string;
  items: AgingRow[];
}

interface StockHealthRow {
  warehouse_id: string;
  warehouse_code: string;
  product_id: string;
  sku: string;
  product_name: string;
  abc_class: string;
  xyz_class: string;
  qty_on_hand: string;
  qty_available: string;
  open_in_flight_qty: string;
  unallocated_backorder_qty: string;
  clean_net_position: string;
  forecasted_daily_demand: number;
  forecast_method: string;
  safety_stock: string;
  dynamic_rop: string;
  days_of_supply: number;
  needs_reorder: boolean;
  recommended_order_qty: string;
  stockout_risk_score: number;
  urgency: string;
  is_overstocked: boolean;
  excess_qty: string;
  excess_value_vnd: string;
  overstock_reasons: string[];
  bin_occupancy_share_pct: number;
}

interface TurnoverPayload {
  window_days: number;
  overall: {
    cogs_window_vnd: string;
    avg_inventory_value_vnd: string;
    turnover_annualized: number | null;
    dio_days: number | null;
  };
  by_warehouse: Array<{
    warehouse_code: string;
    cogs_window_vnd: string;
    avg_inventory_value_vnd: string;
    turnover_annualized: number | null;
    dio_days: number | null;
  }>;
  skus: Array<{
    warehouse_code: string;
    sku: string;
    product_name: string;
    category_name: string;
    dispatched_qty: string;
    cogs_window_vnd: string;
    avg_inventory_value_vnd: string;
    turnover_annualized: number | null;
    dio_days: number | null;
  }>;
}

interface ForecastRow {
  id: string;
  warehouse_code: string;
  sku: string;
  product_name: string;
  forecast_date: string;
  method: string;
  window_days: number;
  horizon_days: number;
  forecasted_daily_demand: string;
  forecast_total_qty: string;
  demand_stddev: string;
  backtest_wape_pct: string | null;
  backtest_bias_pct: string | null;
}

interface AdminJobsPayload {
  job_runs: Array<{
    id: string;
    job_name: string;
    worker_id: string;
    status: string;
    started_at: string;
    duration_ms: number | null;
    records_processed: number;
    error_message: string | null;
  }>;
  watermarks: Array<{
    pipeline_name: string;
    last_sequence_no: number;
    last_updated_at: string | null;
    last_snapshot_date: string | null;
    status: string;
  }>;
  latest_data_quality: Array<{
    id: string;
    check_name: string;
    severity: string;
    status: string;
    expected_metric: string | null;
    actual_metric: string | null;
    discrepancy_count: number;
    checked_at: string;
  }>;
}

const CELL_COLORS: Record<string, string> = {
  AX: "border-emerald-300 bg-emerald-50/90 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200",
  AY: "border-teal-300 bg-teal-50/90 text-teal-900 dark:border-teal-900 dark:bg-teal-950/40 dark:text-teal-200",
  AZ: "border-amber-300 bg-amber-50/90 text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200",
  BX: "border-sky-300 bg-sky-50/90 text-sky-900 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-200",
  BY: "border-indigo-300 bg-indigo-50/90 text-indigo-900 dark:border-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-200",
  BZ: "border-orange-300 bg-orange-50/90 text-orange-900 dark:border-orange-900 dark:bg-orange-950/40 dark:text-orange-200",
  CX: "border-slate-300 bg-slate-50/90 text-slate-800 dark:border-slate-700 dark:bg-slate-800/50 dark:text-slate-200",
  CY: "border-slate-300 bg-slate-100/80 text-slate-800 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-200",
  CZ: "border-rose-300 bg-rose-50/90 text-rose-900 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200",
};

type IntelTab = "abc" | "aging" | "risk" | "bi" | "dq";

export const InventoryIntelligencePage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();

  const [tab, setTab] = useState<IntelTab>("abc");
  const [warehouseId, setWarehouseId] = useState("");
  const [selectedCell, setSelectedCell] = useState<string>("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [riskView, setRiskView] = useState<"stockout" | "overstock" | "turnover" | "forecasts">("stockout");
  const [turnoverDays, setTurnoverDays] = useState(90);

  // Per-warehouse policy editor modal state
  const [policyTarget, setPolicyTarget] = useState<{ warehouseId: string; productId: string; sku: string; whCode: string } | null>(null);
  const [polServiceLevel, setPolServiceLevel] = useState("0.950");
  const [polLeadTime, setPolLeadTime] = useState("7");
  const [polMaxStock, setPolMaxStock] = useState("");
  const [polSsOverride, setPolSsOverride] = useState("");
  const [polRopOverride, setPolRopOverride] = useState("");
  const [polLocked, setPolLocked] = useState(false);

  const canRunOpt = hasPermission("optimization:run");
  const canUpdateProd = hasPermission("product:update");
  const canReadAdminJobs = hasPermission("settings:read_sensitive");
  const canWriteSettings = hasPermission("settings:write");

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<WarehouseItem[]>("/warehouses")).data,
    enabled: hasPermission("warehouse:read"),
  });

  // Tab 1: ABC-XYZ
  const abcQ = useQuery({
    queryKey: ["intel-abc-xyz", warehouseId, selectedCell, search, page],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: "15" });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      if (selectedCell.length === 2) {
        p.set("abc_class", selectedCell[0]);
        p.set("xyz_class", selectedCell[1]);
      }
      if (search.trim()) p.set("search", search.trim());
      return apiRequest<AbcXyzPayload>(`/intelligence/abc-xyz?${p.toString()}`);
    },
    enabled: tab === "abc",
  });

  // Tab 2: Aging & Dead Stock
  const agingQ = useQuery({
    queryKey: ["intel-aging", warehouseId, page],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: "15" });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      return apiRequest<AgingPayload>(`/intelligence/aging?${p.toString()}`);
    },
    enabled: tab === "aging",
  });

  // Tab 3: Risk, Turnover & Forecasts
  const stockoutQ = useQuery({
    queryKey: ["intel-stockout", warehouseId, page],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: "15" });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      return apiRequest<StockHealthRow[]>(`/intelligence/stockout-risk?${p.toString()}`);
    },
    enabled: tab === "risk" && riskView === "stockout",
  });

  const overstockQ = useQuery({
    queryKey: ["intel-overstock", warehouseId, page],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: "15" });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      return apiRequest<StockHealthRow[]>(`/intelligence/overstock-risk?${p.toString()}`);
    },
    enabled: tab === "risk" && riskView === "overstock",
  });

  const turnoverQ = useQuery({
    queryKey: ["intel-turnover", warehouseId, turnoverDays],
    queryFn: async () => {
      const p = new URLSearchParams({ window_days: String(turnoverDays) });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      return (await apiRequest<TurnoverPayload>(`/intelligence/turnover?${p.toString()}`)).data;
    },
    enabled: tab === "risk" && riskView === "turnover",
  });

  const forecastsQ = useQuery({
    queryKey: ["intel-forecasts", warehouseId, page],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: "15" });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      return apiRequest<ForecastRow[]>(`/demand-forecasts?${p.toString()}`);
    },
    enabled: tab === "risk" && riskView === "forecasts" && hasPermission("optimization:read"),
  });

  // Tab 4: Executive BI KPIs
  const biFulQ = useQuery({
    queryKey: ["bi-fulfillment", warehouseId],
    queryFn: async () => {
      const q = warehouseId ? `?warehouse_id=${warehouseId}` : "";
      return (
        await apiRequest<{
          summary: {
            dispatched_orders: number;
            otif_pct: number;
            on_time_pct: number;
            line_fill_rate_pct: number;
            unit_fill_rate_pct: number;
            short_pick_rate_pct: number;
            avg_order_cycle_hours: number | null;
          };
        }>(`/bi/fulfillment${q}`)
      ).data;
    },
    enabled: tab === "bi",
  });

  const biRecvQ = useQuery({
    queryKey: ["bi-receiving", warehouseId],
    queryFn: async () => {
      const q = warehouseId ? `?warehouse_id=${warehouseId}` : "";
      return (
        await apiRequest<{
          summary: {
            total_receipt_lines: number;
            on_time_receiving_pct: number;
            receiving_accuracy_pct: number;
            avg_dock_to_stock_hours: number | null;
            avg_qc_turnaround_hours: number | null;
          };
        }>(`/bi/receiving${q}`)
      ).data;
    },
    enabled: tab === "bi",
  });

  const biProdQ = useQuery({
    queryKey: ["bi-productivity", warehouseId],
    queryFn: async () => {
      const q = warehouseId ? `?warehouse_id=${warehouseId}` : "";
      return (
        await apiRequest<{
          summary: {
            total_picks_completed: number;
            total_units_picked: string;
            picks_per_hour: number | null;
            scan_verified_pick_pct: number;
          };
          operators: Array<{
            username: string;
            full_name: string;
            picks_completed: number;
            units_picked: string;
            picks_per_hour: number | null;
            scan_verified_pct: number;
          }>;
        }>(`/bi/productivity${q}`)
      ).data;
    },
    enabled: tab === "bi",
  });

  const biIraQ = useQuery({
    queryKey: ["bi-ira", warehouseId],
    queryFn: async () => {
      const q = warehouseId ? `?warehouse_id=${warehouseId}` : "";
      return (
        await apiRequest<{
          summary: {
            completed_sessions: number;
            total_lines_counted: number;
            ira_exact_pct: number | null;
            ira_tolerance_pct: number | null;
            total_abs_variance_vnd: string;
          };
          adjustment_causes: Array<{ adjustment_type: string; count: number; net_delta_qty: string }>;
        }>(`/bi/inventory-accuracy${q}`)
      ).data;
    },
    enabled: tab === "bi",
  });

  const biWasteQ = useQuery({
    queryKey: ["bi-expiry-waste", warehouseId],
    queryFn: async () => {
      const q = warehouseId ? `?warehouse_id=${warehouseId}` : "";
      return (
        await apiRequest<{
          exposure: {
            expired_value_vnd: string;
            expiring_30d_value_vnd: string;
            expiring_60d_value_vnd: string;
            expiring_90d_value_vnd: string;
          };
          waste_and_fefo: {
            total_wasted_qty: string;
            total_waste_value_vnd: string;
            fefo_compliance_pct: number;
          };
        }>(`/bi/expiry-waste${q}`)
      ).data;
    },
    enabled: tab === "bi",
  });

  // Tab 5: Admin Worker Jobs & DQ
  const adminJobsQ = useQuery({
    queryKey: ["admin-jobs-dq"],
    queryFn: async () => (await apiRequest<AdminJobsPayload>("/admin/jobs/runs?limit=25")).data,
    enabled: tab === "dq" && canReadAdminJobs,
  });

  // Mutations
  const recalcAbcMut = useMutation({
    mutationFn: async () => apiRequest("/intelligence/abc-xyz/recalculate", { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã tính toán lại Ma trận ABC–XYZ, Tuổi tồn & Dự báo");
      void qc.invalidateQueries({ queryKey: ["intel-abc-xyz"] });
      void qc.invalidateQueries({ queryKey: ["intel-aging"] });
    },
    onError: (err) => toast("error", "Không thể tính toán lại", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const runForecastMut = useMutation({
    mutationFn: async () =>
      apiRequest("/demand-forecasts/run", {
        method: "POST",
        body: JSON.stringify({ warehouse_id: warehouseId || null, window_days: 90, horizon_days: 30 }),
      }),
    onSuccess: () => {
      toast("success", "Đã chạy dự báo Holt / Croston SBA / EWMA & WAPE Backtest");
      void qc.invalidateQueries({ queryKey: ["intel-forecasts"] });
      void qc.invalidateQueries({ queryKey: ["intel-stockout"] });
    },
    onError: (err) => toast("error", "Lỗi chạy dự báo", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const savePolicyMut = useMutation({
    mutationFn: async () => {
      if (!policyTarget) return;
      await apiRequest(`/intelligence/warehouse-policies/${policyTarget.warehouseId}/${policyTarget.productId}`, {
        method: "PUT",
        body: JSON.stringify({
          abc_override_locked: polLocked,
          target_service_level: polServiceLevel,
          lead_time_days: Number(polLeadTime),
          max_stock_level: polMaxStock.trim() ? polMaxStock.trim() : null,
          safety_stock_override: polSsOverride.trim() ? polSsOverride.trim() : null,
          rop_override: polRopOverride.trim() ? polRopOverride.trim() : null,
        }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã lưu chính sách tồn kho theo nhà kho");
      setPolicyTarget(null);
      void qc.invalidateQueries({ queryKey: ["intel-abc-xyz"] });
      void qc.invalidateQueries({ queryKey: ["intel-stockout"] });
      void qc.invalidateQueries({ queryKey: ["intel-overstock"] });
    },
    onError: (err) => toast("error", "Lỗi lưu chính sách", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const runEltMut = useMutation({
    mutationFn: async () => apiRequest("/admin/jobs/elt-run", { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã hoàn tất chu kỳ ELT & cập nhật analytics.*");
      void qc.invalidateQueries({ queryKey: ["admin-jobs-dq"] });
    },
    onError: (err) => toast("error", "Lỗi chạy ELT", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const runDqMut = useMutation({
    mutationFn: async () => apiRequest("/admin/jobs/dq-run", { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã hoàn tất 8 bài kiểm tra Chất lượng Dữ liệu (DQ)");
      void qc.invalidateQueries({ queryKey: ["admin-jobs-dq"] });
    },
    onError: (err) => toast("error", "Lỗi chạy DQ", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const openPolicyEditor = async (whId: string, prodId: string, sku: string, whCode: string) => {
    setPolicyTarget({ warehouseId: whId, productId: prodId, sku, whCode });
    try {
      const res = await apiRequest<{
        abc_override_locked: boolean;
        target_service_level: string;
        lead_time_days: number;
        max_stock_level: string | null;
        safety_stock_override: string | null;
        rop_override: string | null;
      }>(`/intelligence/warehouse-policies/${whId}/${prodId}`);
      setPolLocked(res.data.abc_override_locked);
      setPolServiceLevel(res.data.target_service_level);
      setPolLeadTime(String(res.data.lead_time_days));
      setPolMaxStock(res.data.max_stock_level ?? "");
      setPolSsOverride(res.data.safety_stock_override ?? "");
      setPolRopOverride(res.data.rop_override ?? "");
    } catch {
      // keep defaults
    }
  };

  const handleExportDeadStock = async () => {
    try {
      const q = warehouseId ? `&warehouse_id=${warehouseId}` : "";
      await apiDownloadBlob(`/intelligence/dead-stock?format=xlsx${q}`, "Dead_Stock_Report.xlsx");
      toast("success", "Đã xuất danh sách tồn chậm / Dead Stock (Excel)");
    } catch (err) {
      toast("error", "Xuất Excel thất bại", err instanceof ApiClientError ? err.message : "Lỗi API");
    }
  };

  const abcCols: Column<AbcXyzRow>[] = [
    { key: "wh", header: "Kho", render: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
    {
      key: "sku",
      header: "SKU / Sản phẩm",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.sku}</p>
          <p className="text-xs text-slate-500">{r.product_name}</p>
        </div>
      ),
    },
    {
      key: "cell",
      header: "Ô ABC–XYZ",
      render: (r) => (
        <span className="inline-flex items-center gap-1.5">
          <span className={`rounded border px-2 py-0.5 font-mono text-xs font-bold ${CELL_COLORS[r.matrix_cell] ?? ""}`}>
            {r.matrix_cell}
          </span>
          {r.is_new_sku && <span className="rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">NEW</span>}
        </span>
      ),
    },
    { key: "qty", header: "Xuất 90 ngày", align: "right", render: (r) => formatQty(r.usage_qty_90d) },
    { key: "val", header: "Giá trị tiêu thụ 90d", align: "right", render: (r) => formatVND(r.usage_value_90d) },
    { key: "cum", header: "Tích lũy %", align: "right", render: (r) => <span className="tabular-nums text-xs">{r.cumulative_value_pct}%</span> },
    { key: "cv", header: "CV tuần", align: "right", render: (r) => <span className="font-mono text-xs">{r.weekly_demand_cv ?? "—"}</span> },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) =>
        canUpdateProd ? (
          <button
            type="button"
            onClick={() => void openPolicyEditor(r.warehouse_id, r.product_id, r.sku, r.warehouse_code)}
            className="btn-ghost px-2 py-1 text-xs"
          >
            <Sliders className="h-3.5 w-3.5" /> Chính sách
          </button>
        ) : null,
    },
  ];

  const agingCols: Column<AgingRow>[] = [
    { key: "wh", header: "Kho", render: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
    {
      key: "sku",
      header: "Sản phẩm",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold">{r.sku}</p>
          <p className="text-[11px] text-slate-500">{r.product_name}</p>
        </div>
      ),
    },
    { key: "b0", header: "0–30d", align: "right", render: (r) => formatQty(r.qty_0_30) },
    { key: "b31", header: "31–90d", align: "right", render: (r) => formatQty(Number(r.qty_31_60) + Number(r.qty_61_90)) },
    { key: "b91", header: "91–180d", align: "right", render: (r) => formatQty(r.qty_91_180) },
    { key: "b180", header: "180+d", align: "right", render: (r) => <span className="font-semibold text-rose-600">{formatQty(r.qty_180_plus)}</span> },
    { key: "val", header: "Giá trị tồn", align: "right", render: (r) => formatVND(r.total_value_vnd) },
    {
      key: "waste",
      header: "Nguy cơ hết hạn",
      align: "right",
      render: (r) =>
        Number(r.projected_expiry_waste_vnd) > 0 ? (
          <span className="font-semibold text-amber-600">{formatVND(r.projected_expiry_waste_vnd)}</span>
        ) : (
          <span className="text-slate-400">—</span>
        ),
    },
    { key: "flag", header: "Phân loại", render: (r) => <StatusBadge value={r.status_flag} /> },
  ];

  const stockoutCols: Column<StockHealthRow>[] = [
    { key: "wh", header: "Kho", render: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
    {
      key: "sku",
      header: "SKU / Nhóm",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold">{r.sku} <span className="text-[10px] text-slate-400">({r.abc_class}{r.xyz_class})</span></p>
          <p className="text-[11px] text-slate-500">{r.product_name}</p>
        </div>
      ),
    },
    { key: "net", header: "Vị thế ròng", align: "right", render: (r) => <span className="font-mono font-semibold">{formatQty(r.clean_net_position)}</span> },
    { key: "ss", header: "Safety Stock", align: "right", render: (r) => formatQty(r.safety_stock) },
    { key: "rop", header: "Dynamic ROP", align: "right", render: (r) => formatQty(r.dynamic_rop) },
    { key: "dos", header: "DoS (ngày)", align: "right", render: (r) => <span className="tabular-nums font-medium">{r.days_of_supply}</span> },
    {
      key: "score",
      header: "Risk Score",
      align: "right",
      render: (r) => (
        <span className={`font-mono font-bold ${r.stockout_risk_score >= 75 ? "text-red-600" : r.stockout_risk_score >= 50 ? "text-amber-600" : "text-emerald-600"}`}>
          {r.stockout_risk_score}/100
        </span>
      ),
    },
    { key: "urg", header: "Mức độ", render: (r) => <StatusBadge value={r.urgency} /> },
    {
      key: "rec",
      header: "Đề xuất đặt",
      align: "right",
      render: (r) => (Number(r.recommended_order_qty) > 0 ? <strong className="text-indigo-600">{formatQty(r.recommended_order_qty)}</strong> : "—"),
    },
  ];

  const overstockCols: Column<StockHealthRow>[] = [
    { key: "wh", header: "Kho", render: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
    {
      key: "sku",
      header: "SKU",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold">{r.sku}</p>
          <p className="text-[11px] text-slate-500">{r.product_name}</p>
        </div>
      ),
    },
    { key: "oh", header: "Tồn thực tế", align: "right", render: (r) => formatQty(r.qty_on_hand) },
    { key: "dos", header: "DoS (ngày)", align: "right", render: (r) => r.days_of_supply },
    { key: "exq", header: "SL dư thừa", align: "right", render: (r) => <span className="font-semibold text-amber-600">{formatQty(r.excess_qty)}</span> },
    { key: "exv", header: "Vốn tồn dư", align: "right", render: (r) => <span className="font-semibold text-rose-600">{formatVND(r.excess_value_vnd)}</span> },
    { key: "bin", header: "Chiếm Bin %", align: "right", render: (r) => `${r.bin_occupancy_share_pct}%` },
    { key: "rsn", header: "Nguyên nhân", render: (r) => <span className="font-mono text-[11px] text-slate-500">{r.overstock_reasons.join(", ")}</span> },
  ];

  const forecastCols: Column<ForecastRow>[] = [
    { key: "wh", header: "Kho", render: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
    {
      key: "sku",
      header: "Sản phẩm",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold">{r.sku}</p>
          <p className="text-[11px] text-slate-500">{r.product_name}</p>
        </div>
      ),
    },
    { key: "m", header: "Thuật toán", render: (r) => <StatusBadge value={r.method} showDot={false} /> },
    { key: "d", header: "Nhu cầu/ngày", align: "right", render: (r) => <span className="font-mono">{Number(r.forecasted_daily_demand).toFixed(2)}</span> },
    { key: "tot", header: "Dự báo 30d", align: "right", render: (r) => <strong>{formatQty(r.forecast_total_qty)}</strong> },
    { key: "wape", header: "Backtest WAPE", align: "right", render: (r) => (r.backtest_wape_pct ? `${r.backtest_wape_pct}%` : "—") },
    { key: "bias", header: "Bias %", align: "right", render: (r) => (r.backtest_bias_pct ? `${r.backtest_bias_pct}%` : "—") },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Phân tích Thông minh & BI Tồn kho (M2)"
        subtitle="Tầng dữ liệu analytics.* tách biệt OLTP: Ma trận ABC–XYZ, Tuổi tồn, Safety Stock/ROP, Dự báo Holt/Croston & KPI BI"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Lọc nhà kho"
              value={warehouseId}
              onChange={(e) => {
                setWarehouseId(e.target.value);
                setPage(1);
              }}
              className="input-base w-44 text-xs"
            >
              <option value="">Tất cả nhà kho</option>
              {whQ.data?.map((w) => (
                <option key={w.id} value={w.id}>{w.code} — {w.name}</option>
              ))}
            </select>
            <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-1 shadow-subtle">
              {(
                [
                  ["abc", "ABC–XYZ"],
                  ["aging", "Tuổi tồn"],
                  ["risk", "Rủi ro & Vòng quay"],
                  ["bi", "BI Điều hành"],
                  ...(canReadAdminJobs ? [["dq", "ELT & DQ"]] : []),
                ] as Array<[IntelTab, string]>
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setTab(id);
                    setPage(1);
                  }}
                  className={`cursor-pointer rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                    tab === id
                      ? "bg-indigo-700 text-white dark:bg-indigo-600"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        }
      />

      {/* TAB 1: ABC-XYZ 3x3 MATRIX */}
      {tab === "abc" && (
        <div className="space-y-5">
          <ChartCard
            title="Ma trận Phân loại 3×3 ABC–XYZ (Pareto Giá trị × Biến động Nhu cầu tuần)"
            subtitle={`Nhấn vào từng ô để lọc danh sách SKU · Ngày chụp: ${abcQ.data?.data.snapshot_date ?? "—"}`}
            action={
              <div className="flex items-center gap-2">
                {selectedCell && (
                  <button type="button" onClick={() => setSelectedCell("")} className="btn-ghost text-xs">
                    Bỏ lọc ô {selectedCell}
                  </button>
                )}
                {canRunOpt && (
                  <button
                    type="button"
                    disabled={recalcAbcMut.isPending}
                    onClick={() => recalcAbcMut.mutate()}
                    className="btn-secondary text-xs"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${recalcAbcMut.isPending ? "animate-spin" : ""}`} /> Tính lại ABC–XYZ
                  </button>
                )}
              </div>
            }
          >
            <div className="grid grid-cols-3 gap-3">
              {(["A", "B", "C"] as const).flatMap((a) =>
                (["X", "Y", "Z"] as const).map((x) => {
                  const cell = `${a}${x}`;
                  const info = abcQ.data?.data.matrix?.[cell] ?? { sku_count: 0, usage_value_90d: "0" };
                  const isActive = selectedCell === cell;
                  return (
                    <button
                      key={cell}
                      type="button"
                      onClick={() => {
                        setSelectedCell(isActive ? "" : cell);
                        setPage(1);
                      }}
                      className={`cursor-pointer rounded-xl border p-3.5 text-left transition-all ${CELL_COLORS[cell]} ${
                        isActive ? "ring-2 ring-indigo-600 ring-offset-2 dark:ring-offset-slate-950" : "hover:opacity-90"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-base font-bold">{cell}</span>
                        <span className="rounded-full bg-white/70 px-2 py-0.5 font-mono text-xs font-semibold dark:bg-black/30">
                          {info.sku_count} SKU
                        </span>
                      </div>
                      <p className="mt-2 truncate text-xs font-medium opacity-85">{formatVND(info.usage_value_90d)}</p>
                    </button>
                  );
                })
              )}
            </div>
          </ChartCard>

          <FilterToolbar>
            <SearchInput
              value={search}
              onChange={(v) => {
                setSearch(v);
                setPage(1);
              }}
              placeholder="Tìm SKU hoặc tên sản phẩm..."
              className="w-full sm:w-72"
            />
          </FilterToolbar>

          <DataTable
            columns={abcCols}
            data={abcQ.data?.data.items ?? []}
            rowKey={(r) => `${r.warehouse_id}-${r.product_id}`}
            loading={abcQ.isLoading}
            error={abcQ.error instanceof Error ? abcQ.error.message : null}
            onRetry={() => void abcQ.refetch()}
            pagination={abcQ.data?.meta.pagination}
            onPageChange={setPage}
          />
        </div>
      )}

      {/* TAB 2: INVENTORY AGING & DEAD STOCK */}
      {tab === "aging" && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KPIStatCard
              label="Tổng giá trị tồn kho"
              value={formatVND(agingQ.data?.data.total_value_vnd ?? 0)}
              icon={<Layers className="h-4 w-4" />}
              accent="indigo"
            />
            <KPIStatCard
              label="Tồn 0–30 ngày"
              value={formatQty(agingQ.data?.data.buckets?.["0-30"] ?? 0)}
              icon={<CheckCircle2 className="h-4 w-4" />}
              accent="emerald"
            />
            <KPIStatCard
              label="Tồn > 90 ngày"
              value={formatQty(
                Number(agingQ.data?.data.buckets?.["91-180"] ?? 0) + Number(agingQ.data?.data.buckets?.["180+"] ?? 0)
              )}
              icon={<Clock className="h-4 w-4" />}
              accent="amber"
            />
            <KPIStatCard
              label="Nguy cơ lãng phí hết hạn"
              value={formatVND(agingQ.data?.data.projected_expiry_waste_vnd ?? 0)}
              hint={`${formatQty(agingQ.data?.data.projected_expiry_waste_qty ?? 0)} đv có nguy cơ hết hạn trước khi bán`}
              icon={<AlertTriangle className="h-4 w-4" />}
              accent="red"
            />
          </div>

          <div className="flex justify-end">
            {hasPermission("report:export") && (
              <button type="button" onClick={() => void handleExportDeadStock()} className="btn-secondary text-xs">
                <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" /> Xuất Dead Stock / Chậm luân chuyển (Excel)
              </button>
            )}
          </div>

          <DataTable
            columns={agingCols}
            data={agingQ.data?.data.items ?? []}
            rowKey={(r) => `${r.warehouse_id}-${r.product_id}`}
            loading={agingQ.isLoading}
            error={agingQ.error instanceof Error ? agingQ.error.message : null}
            onRetry={() => void agingQ.refetch()}
            pagination={agingQ.data?.meta.pagination}
            onPageChange={setPage}
          />
        </div>
      )}

      {/* TAB 3: STOCKOUT, OVERSTOCK, TURNOVER & FORECASTS */}
      {tab === "risk" && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-1">
              {(
                [
                  ["stockout", "Rủi ro Hết hàng (SS/ROP)"],
                  ["overstock", "Rủi ro Dư thừa"],
                  ["turnover", "Vòng quay & DIO"],
                  ["forecasts", "Dự báo Holt/Croston/EWMA"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => {
                    setRiskView(k);
                    setPage(1);
                  }}
                  className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium ${
                    riskView === k ? "bg-indigo-700 text-white" : "text-slate-600 dark:text-slate-300"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
            {riskView === "turnover" && (
              <select
                value={turnoverDays}
                onChange={(e) => setTurnoverDays(Number(e.target.value))}
                className="input-base w-40 text-xs"
              >
                <option value={30}>Cửa sổ 30 ngày</option>
                <option value={90}>Cửa sổ 90 ngày</option>
                <option value={365}>Cửa sổ 365 ngày</option>
              </select>
            )}
            {riskView === "forecasts" && canRunOpt && (
              <button
                type="button"
                disabled={runForecastMut.isPending}
                onClick={() => runForecastMut.mutate()}
                className="btn-primary text-xs"
              >
                <Play className="h-3.5 w-3.5" /> {runForecastMut.isPending ? "Đang chạy..." : "Chạy Dự báo Nhu cầu"}
              </button>
            )}
          </div>

          {riskView === "stockout" && (
            <DataTable
              columns={stockoutCols}
              data={stockoutQ.data?.data ?? []}
              rowKey={(r) => `${r.warehouse_id}-${r.product_id}`}
              loading={stockoutQ.isLoading}
              pagination={stockoutQ.data?.meta.pagination}
              onPageChange={setPage}
            />
          )}

          {riskView === "overstock" && (
            <DataTable
              columns={overstockCols}
              data={overstockQ.data?.data ?? []}
              rowKey={(r) => `${r.warehouse_id}-${r.product_id}`}
              loading={overstockQ.isLoading}
              pagination={overstockQ.data?.meta.pagination}
              onPageChange={setPage}
              emptyTitle="Không có SKU dư thừa tồn kho"
              emptyDescription="Tất cả SKU đều nằm trong giới hạn tồn tối đa và ngưỡng DoS."
            />
          )}

          {riskView === "turnover" && turnoverQ.data && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <KPIStatCard
                  label="Vòng quay Tồn kho (năm)"
                  value={turnoverQ.data.overall.turnover_annualized !== null ? `${turnoverQ.data.overall.turnover_annualized}x` : "—"}
                  icon={<TrendingUp className="h-4 w-4" />}
                  accent="indigo"
                />
                <KPIStatCard
                  label="Số ngày Tồn kho (DIO)"
                  value={turnoverQ.data.overall.dio_days !== null ? `${turnoverQ.data.overall.dio_days} ngày` : "—"}
                  icon={<Clock className="h-4 w-4" />}
                  accent="teal"
                />
                <KPIStatCard
                  label={`Giá vốn Xuất (${turnoverDays}d)`}
                  value={formatVND(turnoverQ.data.overall.cogs_window_vnd)}
                  icon={<BarChart3 className="h-4 w-4" />}
                  accent="emerald"
                />
                <KPIStatCard
                  label="Giá trị Tồn bình quân"
                  value={formatVND(turnoverQ.data.overall.avg_inventory_value_vnd)}
                  icon={<Layers className="h-4 w-4" />}
                  accent="amber"
                />
              </div>
              <ChartCard title="Bảng xếp hạng Vòng quay Tồn kho theo SKU" subtitle="Tính từ analytics.fact_inventory_daily_snapshot">
                <div className="-mx-5 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-y border-slate-200 bg-slate-50 text-[11px] uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-800/40">
                      <tr>
                        <th className="py-2.5 pl-5">Kho</th>
                        <th className="px-3">SKU</th>
                        <th className="px-3 text-right">SL Xuất</th>
                        <th className="px-3 text-right">Giá vốn xuất</th>
                        <th className="px-3 text-right">Tồn bình quân</th>
                        <th className="px-3 text-right">Vòng quay</th>
                        <th className="pr-5 text-right">DIO (ngày)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                      {turnoverQ.data.skus.slice(0, 20).map((s) => (
                        <tr key={`${s.warehouse_code}-${s.sku}`}>
                          <td className="py-2.5 pl-5 font-mono">{s.warehouse_code}</td>
                          <td className="px-3">
                            <p className="font-mono font-semibold">{s.sku}</p>
                            <p className="text-[11px] text-slate-500">{s.product_name}</p>
                          </td>
                          <td className="px-3 text-right tabular-nums">{formatQty(s.dispatched_qty)}</td>
                          <td className="px-3 text-right tabular-nums">{formatVND(s.cogs_window_vnd)}</td>
                          <td className="px-3 text-right tabular-nums">{formatVND(s.avg_inventory_value_vnd)}</td>
                          <td className="px-3 text-right font-mono font-semibold text-indigo-600">{s.turnover_annualized ?? "—"}x</td>
                          <td className="pr-5 text-right tabular-nums">{s.dio_days ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </ChartCard>
            </div>
          )}

          {riskView === "forecasts" && (
            <DataTable
              columns={forecastCols}
              data={forecastsQ.data?.data ?? []}
              rowKey={(r) => r.id}
              loading={forecastsQ.isLoading}
              pagination={forecastsQ.data?.meta.pagination}
              onPageChange={setPage}
            />
          )}
        </div>
      )}

      {/* TAB 4: EXECUTIVE BI KPIs */}
      {tab === "bi" && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KPIStatCard
              label="OTIF (Đúng hạn & Đủ hàng)"
              value={`${biFulQ.data?.summary.otif_pct ?? 0}%`}
              hint={`Line Fill Rate: ${biFulQ.data?.summary.line_fill_rate_pct ?? 0}%`}
              icon={<CheckCircle2 className="h-4 w-4" />}
              accent="emerald"
            />
            <KPIStatCard
              label="Dock-to-Stock trung bình"
              value={biRecvQ.data?.summary.avg_dock_to_stock_hours != null ? `${biRecvQ.data.summary.avg_dock_to_stock_hours}h` : "—"}
              hint={`Nhận đúng hạn: ${biRecvQ.data?.summary.on_time_receiving_pct ?? 0}%`}
              icon={<Clock className="h-4 w-4" />}
              accent="indigo"
            />
            <KPIStatCard
              label="Năng suất Soạn hàng"
              value={biProdQ.data?.summary.picks_per_hour != null ? `${biProdQ.data.summary.picks_per_hour} picks/h` : "—"}
              hint={`Xác thực QR: ${biProdQ.data?.summary.scan_verified_pick_pct ?? 0}%`}
              icon={<Gauge className="h-4 w-4" />}
              accent="teal"
            />
            <KPIStatCard
              label="Tuân thủ FEFO & Lãng phí"
              value={`${biWasteQ.data?.waste_and_fefo.fefo_compliance_pct ?? 100}%`}
              hint={`Hao hụt: ${formatVND(biWasteQ.data?.waste_and_fefo.total_waste_value_vnd ?? 0)}`}
              icon={<ShieldCheck className="h-4 w-4" />}
              accent="amber"
            />
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <ChartCard title="Năng suất Nhân sự Soạn hàng" subtitle="Tổng hợp từ PickTask (started_at → completed_at)">
              <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                {(biProdQ.data?.operators ?? []).length === 0 ? (
                  <p className="py-6 text-center text-slate-400">Chưa có dữ liệu soạn hàng hoàn tất.</p>
                ) : (
                  biProdQ.data?.operators.map((op) => (
                    <div key={op.username} className="flex items-center justify-between py-2.5">
                      <div>
                        <p className="font-semibold text-slate-900 dark:text-white">{op.full_name}</p>
                        <p className="font-mono text-[11px] text-slate-400">@{op.username}</p>
                      </div>
                      <div className="text-right tabular-nums">
                        <p className="font-semibold">{op.picks_completed} lượt · {formatQty(op.units_picked)} đv</p>
                        <p className="text-[11px] text-slate-500">
                          {op.picks_per_hour ?? "—"} picks/h · QR {op.scan_verified_pct}%
                        </p>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </ChartCard>

            <ChartCard title="Độ chính xác Tồn kho (IRA) & Phơi nhiễm Hạn sử dụng" subtitle="Tổng hợp từ Kiểm kê định kỳ & Lô tồn kho">
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg border border-[var(--border-hairline)] p-3">
                  <p className="text-slate-500">IRA Chính xác tuyệt đối</p>
                  <p className="mt-1 text-lg font-bold text-emerald-600">{biIraQ.data?.summary.ira_exact_pct ?? "—"}%</p>
                </div>
                <div className="rounded-lg border border-[var(--border-hairline)] p-3">
                  <p className="text-slate-500">IRA Trong dung sai (≤1%)</p>
                  <p className="mt-1 text-lg font-bold text-indigo-600">{biIraQ.data?.summary.ira_tolerance_pct ?? "—"}%</p>
                </div>
                <div className="rounded-lg border border-[var(--border-hairline)] p-3">
                  <p className="text-slate-500">Cận hạn ≤ 30 ngày</p>
                  <p className="mt-1 text-sm font-bold text-amber-600">{formatVND(biWasteQ.data?.exposure.expiring_30d_value_vnd ?? 0)}</p>
                </div>
                <div className="rounded-lg border border-[var(--border-hairline)] p-3">
                  <p className="text-slate-500">Đã hết hạn (tồn)</p>
                  <p className="mt-1 text-sm font-bold text-rose-600">{formatVND(biWasteQ.data?.exposure.expired_value_vnd ?? 0)}</p>
                </div>
              </div>
            </ChartCard>
          </div>
        </div>
      )}

      {/* TAB 5: ELT WATERMARKS, WORKER JOBS & 8 AUTOMATED DQ CHECKS */}
      {tab === "dq" && canReadAdminJobs && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-end gap-2">
            {canWriteSettings && (
              <>
                <button type="button" disabled={runEltMut.isPending} onClick={() => runEltMut.mutate()} className="btn-secondary text-xs">
                  <Database className="h-3.5 w-3.5" /> {runEltMut.isPending ? "Đang chạy ELT..." : "Chạy ELT & Marts ngay"}
                </button>
                <button type="button" disabled={runDqMut.isPending} onClick={() => runDqMut.mutate()} className="btn-primary text-xs">
                  <Activity className="h-3.5 w-3.5" /> {runDqMut.isPending ? "Đang kiểm tra..." : "Chạy 8 Kiểm tra DQ"}
                </button>
              </>
            )}
          </div>

          <ChartCard title="8 Bài kiểm tra Chất lượng Dữ liệu Tự động (analytics.data_quality_results)" subtitle="Đối soát bảo toàn tồn kho BR-22, bất biến âm, độ tươi snapshot và trễ watermark">
            {(adminJobsQ.data?.latest_data_quality ?? []).length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-400">Chưa chạy kiểm tra DQ nào. Nhấn "Chạy 8 Kiểm tra DQ" để kiểm chứng ngay.</p>
            ) : (
              <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                {adminJobsQ.data?.latest_data_quality.map((dq) => (
                  <div key={dq.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <p className="font-mono font-semibold text-slate-900 dark:text-white">{dq.check_name}</p>
                      <p className="text-[11px] text-slate-500">
                        Kỳ vọng: {dq.expected_metric} · Thực tế: {dq.actual_metric}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge value={dq.severity} showDot={false} />
                      <StatusBadge value={dq.status} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </ChartCard>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <ChartCard title="ELT Watermarks (analytics.etl_watermarks)" subtitle="Con trỏ đồng bộ tăng dần không bỏ sót bản ghi">
              <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                {adminJobsQ.data?.watermarks.map((w) => (
                  <div key={w.pipeline_name} className="flex items-center justify-between py-2.5">
                    <div>
                      <p className="font-mono font-semibold">{w.pipeline_name}</p>
                      <p className="text-[11px] text-slate-500">
                        Seq #{w.last_sequence_no} · Snapshot: {w.last_snapshot_date ?? "—"}
                      </p>
                    </div>
                    <StatusBadge value={w.status} />
                  </div>
                ))}
              </div>
            </ChartCard>

            <ChartCard title="Lịch sử Tiến trình nền (public.job_runs)" subtitle="Chống chạy chồng bằng PostgreSQL Advisory Lock">
              <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                {(adminJobsQ.data?.job_runs ?? []).slice(0, 10).map((j) => (
                  <div key={j.id} className="flex items-center justify-between py-2.5">
                    <div>
                      <p className="font-mono font-semibold">{j.job_name}</p>
                      <p className="text-[11px] text-slate-500">
                        {formatDateTimeVN(j.started_at)} · {j.duration_ms ?? 0}ms · {j.records_processed} bản ghi
                      </p>
                    </div>
                    <StatusBadge value={j.status} />
                  </div>
                ))}
              </div>
            </ChartCard>
          </div>
        </div>
      )}

      {/* Per-Warehouse Policy Override Modal */}
      <Modal
        open={Boolean(policyTarget)}
        title={`Chính sách Tồn kho — ${policyTarget?.sku ?? ""}`}
        subtitle={policyTarget ? `Nhà kho ${policyTarget.whCode}` : undefined}
        onClose={() => setPolicyTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            savePolicyMut.mutate();
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-2 gap-3">
            <FormField label="Mức phục vụ mục tiêu (α)" required>
              <input type="number" step="0.005" min="0.55" max="0.999" value={polServiceLevel} onChange={(e) => setPolServiceLevel(e.target.value)} className="input-base font-mono" required />
            </FormField>
            <FormField label="Lead Time (ngày)" required>
              <input type="number" min="0" max="365" value={polLeadTime} onChange={(e) => setPolLeadTime(e.target.value)} className="input-base font-mono" required />
            </FormField>
            <FormField label="Tồn tối đa (Max Stock)">
              <input type="number" min="0" step="0.001" value={polMaxStock} onChange={(e) => setPolMaxStock(e.target.value)} className="input-base font-mono" placeholder="Tự động" />
            </FormField>
            <FormField label="Ghi đè Safety Stock">
              <input type="number" min="0" step="0.001" value={polSsOverride} onChange={(e) => setPolSsOverride(e.target.value)} className="input-base font-mono" placeholder="Dùng công thức thống kê" />
            </FormField>
            <FormField label="Ghi đè Dynamic ROP">
              <input type="number" min="0" step="0.001" value={polRopOverride} onChange={(e) => setPolRopOverride(e.target.value)} className="input-base font-mono" placeholder="Dùng công thức động" />
            </FormField>
            <div className="flex items-end pb-2">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
                <input type="checkbox" checked={polLocked} onChange={(e) => setPolLocked(e.target.checked)} className="rounded" />
                <Grid3X3 className="h-3.5 w-3.5 text-indigo-500" /> Khóa ghi đè ABC–XYZ
              </label>
            </div>
          </div>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setPolicyTarget(null)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={savePolicyMut.isPending} className="btn-primary">Lưu Chính sách</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

