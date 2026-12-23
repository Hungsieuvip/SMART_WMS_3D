import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  ArrowRight,
  Boxes,
  CheckCircle2,
  Clock,
  DollarSign,
  Gauge,
  Lock,
  PackageMinus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { apiRequest } from "@/services/api/httpClient";
import { FEATURE_FLAGS } from "@/config/featureFlags";
import { useAuth } from "@/context/AuthContext";
import { useTheme } from "@/context/ThemeContext";
import { ChartCard, KPIStatCard, PageHeader } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ErrorState, SkeletonCards } from "@/components/ui/StateViews";
import { formatQty, formatVND } from "@/utils/formatters";

interface WarehouseStockRow {
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  qty_on_hand: string;
  qty_reserved: string;
  qty_quarantined: string;
  qty_available: string;
}

interface CoreOverviewPayload {
  scope: string;
  kpis: {
    total_qty_on_hand: string;
    total_qty_available: string;
    total_qty_reserved: string;
    total_qty_quarantined: string;
    total_inventory_value_vnd?: string;
    space_occupancy_pct: number;
    pending_qc_batches: number;
    expiring_soon_batches: number;
    expiry_warning_days?: number;
    open_high_critical_alerts: number;
  };
  zone_occupancy: Array<{ zone_code: string; zone_type: string; occupancy_pct: number }>;
  warehouses?: WarehouseStockRow[];
  daily_movements?: Array<{
    date: string;
    inbound_units: number;
    outbound_units: number;
  }>;
  low_stock_products?: Array<{
    product_id: string;
    sku: string;
    product_name: string;
    qty_available: string;
    min_stock_level: string;
    shortage_qty: string;
  }>;
}

interface BiOverviewPayload {
  scope: string;
  from_date: string;
  to_date: string;
  kpis: {
    total_qty_on_hand: string;
    total_qty_available: string;
    total_qty_reserved: string;
    total_qty_quarantined: string;
    total_inventory_value_vnd: string;
    space_occupancy_pct: number;
    pending_qc_batches: number;
    expiring_soon_batches: number;
    open_high_critical_alerts: number;
    otif_pct: number | null;
    qc_pass_rate_pct: number | null;
    ira_exact_pct: number | null;
    turnover_annualized: number | null;
    dio_days: number | null;
    picks_per_hour: number | null;
    avg_dock_to_stock_hours: number | null;
    expiry_exposure_30d_vnd: string;
    expiry_waste_vnd: string;
  };
  zone_occupancy: Array<{ zone_code: string; zone_type: string; occupancy_pct: number }>;
  warehouses: WarehouseStockRow[];
  daily_series: Array<{
    date: string;
    total_on_hand: number;
    total_available: number;
    total_value_vnd: number;
    inbound_units: number;
    outbound_units: number;
  }>;
}

interface WarehouseItem {
  id: string;
  code: string;
  name: string;
}

interface AlertRow {
  id: string;
  alert_code: string;
  alert_type: string;
  severity: string;
  title: string;
  message: string;
  status: string;
}

interface StockoutRiskRow {
  warehouse_code: string;
  sku: string;
  product_name: string;
  qty_available: string;
  days_of_supply: number;
  recommended_order_qty: string;
  stockout_risk_score: number;
  urgency: string;
}

const COMPOSITION_COLORS = ["#059669", "#2563eb", "#d97706"];

export const DashboardPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { theme } = useTheme();
  const [warehouseId, setWarehouseId] = useState<string>("");
  const [dateRangeDays, setDateRangeDays] = useState<number>(90);
  const biEnabled = FEATURE_FLAGS.FEATURE_INTELLIGENCE;

  const isDark = theme === "dark";
  const gridColor = isDark ? "#1e293b" : "#f1f5f9";
  const axisColor = isDark ? "#94a3b8" : "#64748b";
  const tooltipStyle = {
    backgroundColor: isDark ? "#0f1624" : "#ffffff",
    borderColor: isDark ? "#334155" : "#e2e8f0",
    borderRadius: "10px",
    fontSize: "12px",
    color: isDark ? "#f8fafc" : "#0f172a",
    boxShadow: "0 10px 25px -5px rgba(15, 23, 42, 0.14)",
  };

  const { data: warehouses } = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<WarehouseItem[]>("/warehouses")).data,
    enabled: hasPermission("warehouse:read"),
  });

  // 1a. Core Operational Overview backed 100% by public.* (used when FEATURE_INTELLIGENCE=false)
  const coreOverviewQ = useQuery({
    queryKey: ["dashboard-overview", warehouseId],
    queryFn: async () => {
      const p = new URLSearchParams();
      if (warehouseId) p.set("warehouse_id", warehouseId);
      const q = p.toString();
      return (await apiRequest<CoreOverviewPayload>(`/dashboard/overview${q ? `?${q}` : ""}`)).data;
    },
    enabled: !biEnabled,
  });

  // 1b. Optional BI Overview backed by analytics.fact_daily_warehouse_kpis (used only when FEATURE_INTELLIGENCE=true)
  const biOverviewQ = useQuery({
    queryKey: ["bi-overview", warehouseId, dateRangeDays],
    queryFn: async () => {
      const toDate = new Date().toISOString().slice(0, 10);
      const fromDate = new Date(Date.now() - (dateRangeDays - 1) * 86_400_000).toISOString().slice(0, 10);
      const p = new URLSearchParams({ from_date: fromDate, to_date: toDate });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      return (await apiRequest<BiOverviewPayload>(`/bi/kpis/overview?${p.toString()}`)).data;
    },
    enabled: biEnabled,
  });

  // 2. Compact live operational alerts + optional stockout risks (gated on FEATURE_INTELLIGENCE)
  const alertsQ = useQuery({
    queryKey: ["dash-open-alerts"],
    queryFn: async () => (await apiRequest<AlertRow[]>("/alerts?status=OPEN&page_size=6")).data,
    enabled: hasPermission("alert:read"),
  });

  const stockoutQ = useQuery({
    queryKey: ["dash-stockout-risk", warehouseId],
    queryFn: async () => {
      const p = new URLSearchParams({ page: "1", page_size: "6" });
      if (warehouseId) p.set("warehouse_id", warehouseId);
      return (await apiRequest<StockoutRiskRow[]>(`/intelligence/stockout-risk?${p.toString()}`)).data;
    },
    enabled: biEnabled && hasPermission("report:read"),
  });

  const activeOverviewQ = biEnabled ? biOverviewQ : coreOverviewQ;

  const handleRefreshAll = () => {
    void activeOverviewQ.refetch();
    void alertsQ.refetch();
    if (biEnabled) {
      void stockoutQ.refetch();
    }
  };

  const movementSeries = useMemo(() => {
    if (biEnabled) {
      const raw = biOverviewQ.data?.daily_series ?? [];
      return raw.slice(-30).map((d) => ({
        date: d.date.slice(5),
        on_hand: Math.round(d.total_on_hand),
        inbound: Math.round(d.inbound_units),
        outbound: Math.round(d.outbound_units),
      }));
    }
    const raw = coreOverviewQ.data?.daily_movements ?? [];
    return raw.map((d) => ({
      date: d.date.slice(5),
      inbound: Math.round(d.inbound_units),
      outbound: Math.round(d.outbound_units),
    }));
  }, [biEnabled, biOverviewQ.data, coreOverviewQ.data]);

  const whChartData = useMemo(() => {
    const list = biEnabled ? (biOverviewQ.data?.warehouses ?? []) : (coreOverviewQ.data?.warehouses ?? []);
    return list.map((w) => ({
      warehouse: w.warehouse_code,
      available: Number(w.qty_available),
      reserved: Number(w.qty_reserved),
      quarantined: Number(w.qty_quarantined),
    }));
  }, [biEnabled, biOverviewQ.data, coreOverviewQ.data]);

  const isRefreshing =
    activeOverviewQ.isFetching || alertsQ.isFetching || (biEnabled && stockoutQ.isFetching);

  if (activeOverviewQ.isLoading) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Tổng quan Điều hành Kho"
          subtitle={
            biEnabled
              ? "Đang tổng hợp số liệu từ tầng phân tích analytics.*..."
              : "Đang tổng hợp số liệu tồn kho và vận hành thực tế..."
          }
        />
        <SkeletonCards count={6} />
      </div>
    );
  }

  if (activeOverviewQ.error || !activeOverviewQ.data) {
    return (
      <ErrorState
        message={activeOverviewQ.error instanceof Error ? activeOverviewQ.error.message : "Lỗi tải Dashboard"}
        onRetry={() => void activeOverviewQ.refetch()}
      />
    );
  }

  const biData = biEnabled ? biOverviewQ.data : undefined;
  const coreData = !biEnabled ? coreOverviewQ.data : undefined;
  const scopeLabel = biData?.scope ?? coreData?.scope ?? "FULL";
  const kpis = biData?.kpis ?? coreData!.kpis;
  const zoneOccupancy = biData?.zone_occupancy ?? coreData!.zone_occupancy;
  const expiryWarningDays = coreData?.kpis.expiry_warning_days ?? 30;

  const totalOnHand = Number(kpis.total_qty_on_hand);
  const totalAvail = Number(kpis.total_qty_available);
  const totalRes = Number(kpis.total_qty_reserved);
  const totalQuar = Number(kpis.total_qty_quarantined);
  const availPct = totalOnHand > 0 ? Math.round((totalAvail / totalOnHand) * 1000) / 10 : 0;
  const resPct = totalOnHand > 0 ? Math.round((totalRes / totalOnHand) * 1000) / 10 : 0;
  const quarPct = totalOnHand > 0 ? Math.round((totalQuar / totalOnHand) * 1000) / 10 : 0;

  const pieData = [
    { name: "Khả dụng", value: totalAvail, pct: availPct },
    { name: "Đang giữ chỗ", value: totalRes, pct: resPct },
    { name: "Cách ly & QC", value: totalQuar, pct: quarPct },
  ];

  const highUtilZones = zoneOccupancy.filter((z) => z.occupancy_pct >= 80);
  const criticalSkus = (stockoutQ.data ?? []).filter((r) => r.urgency === "CRITICAL" || r.urgency === "HIGH");
  const lowStockProducts = coreData?.low_stock_products ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Tổng quan Điều hành Kho"
        subtitle={
          biData
            ? `Phạm vi: ${scopeLabel} · Dữ liệu BI đồng bộ từ analytics.fact_daily_warehouse_kpis (${biData.from_date} → ${biData.to_date})`
            : `Phạm vi: ${scopeLabel} · Số liệu tồn kho & vận hành trực tiếp (real-time WMS)`
        }
        actions={
          <>
            <select
              aria-label="Chọn nhà kho"
              value={warehouseId}
              onChange={(e) => setWarehouseId(e.target.value)}
              className="input-base w-48 text-xs"
            >
              <option value="">Tất cả nhà kho</option>
              {warehouses?.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </select>
            {biEnabled && (
              <select
                aria-label="Khoảng thời gian"
                value={dateRangeDays}
                onChange={(e) => setDateRangeDays(Number(e.target.value))}
                className="input-base w-36 text-xs"
              >
                <option value={30}>30 ngày gần nhất</option>
                <option value={90}>90 ngày gần nhất</option>
                <option value={365}>365 ngày</option>
              </select>
            )}
            <button
              type="button"
              onClick={handleRefreshAll}
              disabled={isRefreshing}
              className="btn-secondary px-3 py-2 text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`} />
              <span>Làm mới</span>
            </button>
          </>
        }
      />

      {/* Row A: 6-Card Live Inventory Overview */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <KPIStatCard
          label="Tổng tồn vật lý"
          value={formatQty(kpis.total_qty_on_hand)}
          subtext={kpis.total_inventory_value_vnd ? formatVND(kpis.total_inventory_value_vnd) : "Đơn vị tồn hiện hành"}
          icon={<Boxes className="h-4 w-4" />}
          accent="indigo"
        />
        <KPIStatCard
          label="Tồn kho khả dụng"
          value={formatQty(kpis.total_qty_available)}
          subtext="Sẵn sàng phân bổ FEFO"
          trend={{ label: `${availPct}%`, tone: "positive" }}
          icon={<CheckCircle2 className="h-4 w-4" />}
          accent="emerald"
        />
        <KPIStatCard
          label="Đang giữ chỗ"
          value={formatQty(kpis.total_qty_reserved)}
          subtext="Cho đơn xuất & điều chuyển"
          trend={{ label: `${resPct}%`, tone: "neutral" }}
          icon={<Lock className="h-4 w-4" />}
          accent="blue"
        />
        <KPIStatCard
          label="Cách ly & Chờ QC"
          value={formatQty(kpis.total_qty_quarantined)}
          subtext={`${kpis.pending_qc_batches} lô chờ kiểm định`}
          trend={{ label: `${quarPct}%`, tone: totalQuar > 0 ? "negative" : "neutral" }}
          icon={<Clock className="h-4 w-4" />}
          accent="amber"
        />
        <KPIStatCard
          label="Lô sắp hết hạn"
          value={kpis.expiring_soon_batches}
          subtext={
            biData
              ? `Phơi nhiễm 30d: ${formatVND(biData.kpis.expiry_exposure_30d_vnd)}`
              : `Ngưỡng cảnh báo ≤ ${expiryWarningDays} ngày`
          }
          trend={
            kpis.expiring_soon_batches > 0
              ? { label: "FEFO", tone: "negative" }
              : { label: "An toàn", tone: "positive" }
          }
          icon={<ShieldAlert className="h-4 w-4" />}
          accent="red"
        />
        <KPIStatCard
          label="Tỷ lệ lấp đầy kho"
          value={`${kpis.space_occupancy_pct}%`}
          subtext={`${zoneOccupancy.length} phân khu đang hoạt động`}
          progressPct={kpis.space_occupancy_pct}
          icon={<Gauge className="h-4 w-4" />}
          accent="teal"
        />
      </div>

      {/* Row B: Optional Executive BI Strip (only when FEATURE_INTELLIGENCE=true) */}
      {biData && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <KPIStatCard
            label="OTIF Giao hàng (90d)"
            value={biData.kpis.otif_pct !== null ? `${biData.kpis.otif_pct}%` : "—"}
            hint={`QC đạt chuẩn: ${biData.kpis.qc_pass_rate_pct ?? "—"}%`}
            icon={<CheckCircle2 className="h-4 w-4" />}
            accent="emerald"
          />
          <KPIStatCard
            label="Vòng quay Tồn kho / DIO"
            value={biData.kpis.turnover_annualized !== null ? `${biData.kpis.turnover_annualized}x` : "—"}
            hint={biData.kpis.dio_days !== null ? `DIO: ${biData.kpis.dio_days} ngày` : "Đang tích lũy snapshot"}
            icon={<TrendingUp className="h-4 w-4" />}
            accent="indigo"
          />
          <KPIStatCard
            label="Năng suất Soạn & Dock-to-Stock"
            value={biData.kpis.picks_per_hour !== null ? `${biData.kpis.picks_per_hour} picks/h` : "—"}
            hint={`Dock-to-Stock: ${biData.kpis.avg_dock_to_stock_hours ?? "—"}h`}
            icon={<Gauge className="h-4 w-4" />}
            accent="teal"
          />
          <KPIStatCard
            label="Độ chính xác Tồn kho (IRA)"
            value={biData.kpis.ira_exact_pct !== null ? `${biData.kpis.ira_exact_pct}%` : "Chưa kiểm kê"}
            hint={`Cảnh báo ưu tiên: ${biData.kpis.open_high_critical_alerts}`}
            icon={<DollarSign className="h-4 w-4" />}
            accent="amber"
          />
        </div>
      )}

      {/* Row C: Movement Trend + Inventory Composition */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <ChartCard
          title={
            biEnabled
              ? "Xu hướng Tồn kho & Lưu lượng Nhập – Xuất hàng ngày"
              : "Lưu lượng Nhập – Xuất Kho (30 ngày gần nhất)"
          }
          subtitle={
            biEnabled
              ? `Ảnh chụp lịch sử từ analytics.fact_daily_warehouse_kpis (${dateRangeDays} ngày)`
              : "Tổng hợp thực tế từ phiếu nhập đã nhận và phiếu xuất đã giao vận"
          }
          className="lg:col-span-8"
          action={
            biEnabled ? (
              <Link
                to="/intelligence"
                className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700 dark:text-indigo-400"
              >
                Mở Phân tích ABC–XYZ & BI <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            ) : (
              <Link
                to="/analytics"
                className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700 dark:text-indigo-400"
              >
                Mở 6 Báo cáo Excel/PDF <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            )
          }
        >
          {movementSeries.length === 0 ? (
            <div className="flex h-64 items-center justify-center text-xs text-slate-400">
              Chưa có dữ liệu biến động trong khoảng thời gian đã chọn.
            </div>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={movementSeries} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="ohGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#4f46e5" stopOpacity={0.22} />
                      <stop offset="100%" stopColor="#4f46e5" stopOpacity={0.01} />
                    </linearGradient>
                    <linearGradient id="outGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#0d9488" stopOpacity={0.25} />
                      <stop offset="100%" stopColor="#0d9488" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: axisColor }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fontSize: 11, fill: axisColor }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={tooltipStyle} />
                  {biEnabled ? (
                    <>
                      <Area type="monotone" dataKey="on_hand" name="Tồn cuối ngày" stroke="#4f46e5" strokeWidth={2} fill="url(#ohGrad)" />
                      <Area type="monotone" dataKey="outbound" name="Xuất trong ngày" stroke="#0d9488" strokeWidth={2} fill="url(#outGrad)" />
                    </>
                  ) : (
                    <>
                      <Area type="monotone" dataKey="inbound" name="Nhập trong ngày" stroke="#4f46e5" strokeWidth={2} fill="url(#ohGrad)" />
                      <Area type="monotone" dataKey="outbound" name="Xuất trong ngày" stroke="#0d9488" strokeWidth={2} fill="url(#outGrad)" />
                    </>
                  )}
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>

        <ChartCard title="Cơ cấu Tồn kho" subtitle="Phân bổ theo trạng thái sử dụng" className="lg:col-span-4">
          <div className="relative h-48">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={pieData} dataKey="value" nameKey="name" innerRadius={56} outerRadius={78} paddingAngle={3} strokeWidth={0}>
                  {pieData.map((entry, idx) => (
                    <Cell key={entry.name} fill={COMPOSITION_COLORS[idx % COMPOSITION_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={tooltipStyle} />
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-[11px] font-medium text-slate-400">Tổng tồn</span>
              <span className="metric-value text-lg">{formatQty(totalOnHand)}</span>
            </div>
          </div>

          <div className="mt-3 space-y-2 border-t border-[var(--border-hairline)] pt-3 text-xs">
            {pieData.map((item, idx) => (
              <div key={item.name} className="flex items-center justify-between">
                <span className="flex items-center gap-2 text-slate-600 dark:text-slate-300">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: COMPOSITION_COLORS[idx] }} />
                  {item.name}
                </span>
                <span className="tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                  {formatQty(item.value)} <span className="font-normal text-slate-400">({item.pct}%)</span>
                </span>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* Row D: Zone Occupancy + Warehouse Distribution */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <ChartCard title="Tỷ lệ Lấp đầy theo Phân khu" subtitle="Mức độ sử dụng sức chứa từng Zone (%)" className="lg:col-span-7">
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={zoneOccupancy} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                <XAxis dataKey="zone_code" tick={{ fontSize: 11, fill: axisColor }} axisLine={false} tickLine={false} />
                <YAxis unit="%" tick={{ fontSize: 11, fill: axisColor }} axisLine={false} tickLine={false} domain={[0, 100]} />
                <Tooltip contentStyle={tooltipStyle} />
                <Bar dataKey="occupancy_pct" name="Lấp đầy (%)" radius={[6, 6, 0, 0]} maxBarSize={38}>
                  {zoneOccupancy.map((z) => (
                    <Cell key={z.zone_code} fill={z.occupancy_pct >= 80 ? "#d97706" : z.occupancy_pct >= 50 ? "#2563eb" : "#4f46e5"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard title="Phân bổ Tồn kho theo Nhà kho" subtitle="Khả dụng, Giữ chỗ và Cách ly tại từng kho" className="lg:col-span-5">
          {whChartData.length === 0 ? (
            <div className="flex h-60 items-center justify-center text-xs text-slate-400">Không có dữ liệu phân bổ kho.</div>
          ) : (
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={whChartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                  <XAxis dataKey="warehouse" tick={{ fontSize: 11, fill: axisColor }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fontSize: 11, fill: axisColor }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Bar dataKey="available" name="Khả dụng" stackId="a" fill="#059669" maxBarSize={44} />
                  <Bar dataKey="reserved" name="Giữ chỗ" stackId="a" fill="#2563eb" maxBarSize={44} />
                  <Bar dataKey="quarantined" name="Cách ly" stackId="a" fill="#d97706" radius={[6, 6, 0, 0]} maxBarSize={44} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>
      </div>

      {/* Row E: Priority Alerts + Low Stock (Core) or Stockout Risk (when FEATURE_INTELLIGENCE=true) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <section className="card-base flex flex-col p-5 lg:col-span-6">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-50 text-amber-600 dark:bg-amber-950/60 dark:text-amber-400">
                <AlertTriangle className="h-4 w-4" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-50">Cảnh báo Vận hành Ưu tiên</h2>
                <p className="text-xs text-slate-500">Lô cận hạn, kiểm định QC, phân khu đầy và cảnh báo mở</p>
              </div>
            </div>
            <Link to="/notifications" className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400">
              Trung tâm Alerts <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div className="mb-4 grid grid-cols-3 gap-2 text-xs">
            <Link to="/quality-control" className="rounded-lg border border-[var(--border-hairline)] bg-slate-50/70 p-2.5 dark:bg-slate-900/60">
              <p className="text-[11px] text-slate-500">Chờ kiểm định QC</p>
              <p className="metric-value mt-0.5 text-base">{kpis.pending_qc_batches} lô</p>
            </Link>
            <Link to="/batches" className="rounded-lg border border-[var(--border-hairline)] bg-slate-50/70 p-2.5 dark:bg-slate-900/60">
              <p className="text-[11px] text-slate-500">Cận hạn ≤ {expiryWarningDays} ngày</p>
              <p className="metric-value mt-0.5 text-base">{kpis.expiring_soon_batches} lô</p>
            </Link>
            <Link to="/digital-twin" className="rounded-lg border border-[var(--border-hairline)] bg-slate-50/70 p-2.5 dark:bg-slate-900/60">
              <p className="text-[11px] text-slate-500">Phân khu ≥ 80%</p>
              <p className="metric-value mt-0.5 text-base">{highUtilZones.length} zone</p>
            </Link>
          </div>

          <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
            {(alertsQ.data ?? []).slice(0, 5).map((al) => (
              <div key={al.id} className="flex items-start justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <StatusBadge value={al.severity} />
                    <span className="font-mono text-[11px] text-slate-400">{al.alert_code}</span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-slate-800 dark:text-slate-100">{al.title}</p>
                  <p className="text-[11px] text-slate-500 line-clamp-1">{al.message}</p>
                </div>
                <StatusBadge value={al.status} showDot={false} />
              </div>
            ))}
            {(alertsQ.data?.length ?? 0) === 0 && (
              <p className="py-8 text-center text-xs text-slate-400">Không có cảnh báo khẩn cấp nào đang chờ xử lý.</p>
            )}
          </div>
        </section>

        {biEnabled ? (
          <section className="card-base flex flex-col p-5 lg:col-span-6">
            <div className="mb-4 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400">
                  <Sparkles className="h-4 w-4" />
                </div>
                <div>
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-50">Rủi ro Hết hàng & Đề xuất Bổ sung (M2 ROP)</h2>
                  <p className="text-xs text-slate-500">Tính theo Safety Stock thống kê, vị thế ròng sạch và dự báo Holt/Croston</p>
                </div>
              </div>
              <Link to="/intelligence" className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400">
                Xem chi tiết <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {criticalSkus.length > 0 ? (
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {criticalSkus.slice(0, 4).map((item) => (
                  <div key={`${item.warehouse_code}-${item.sku}`} className="rounded-lg border border-[var(--border-hairline)] p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                        {item.sku} <span className="text-[10px] text-slate-400">({item.warehouse_code})</span>
                      </span>
                      <StatusBadge value={item.urgency} />
                    </div>
                    <p className="mt-1 truncate text-slate-500">{item.product_name}</p>
                    <div className="mt-2 flex items-center justify-between border-t border-slate-100 pt-2 tabular-nums dark:border-slate-800">
                      <span className="text-slate-500">
                        Risk: <strong className="text-rose-600">{item.stockout_risk_score}/100</strong> · DoS {item.days_of_supply}d
                      </span>
                      <span className="font-semibold text-indigo-700 dark:text-indigo-400">+ {formatQty(item.recommended_order_qty)}</span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-lg border border-dashed border-slate-200 p-8 text-center text-xs text-slate-400 dark:border-slate-800">
                Tồn kho khả dụng ổn định — không có SKU nào ở ngưỡng rủi ro hết hàng HIGH/CRITICAL.
              </div>
            )}
          </section>
        ) : (
          <section className="card-base flex flex-col p-5 lg:col-span-6">
            <div className="mb-4 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-rose-50 text-rose-600 dark:bg-rose-950/60 dark:text-rose-400">
                  <PackageMinus className="h-4 w-4" />
                </div>
                <div>
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-50">SKU Dưới Mức Tồn Tối Thiểu</h2>
                  <p className="text-xs text-slate-500">So sánh tồn khả dụng hiện tại với định mức tồn tối thiểu của từng SKU</p>
                </div>
              </div>
              <Link to="/inbound" className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400">
                Tạo phiếu nhập <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {lowStockProducts.length > 0 ? (
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {lowStockProducts.slice(0, 6).map((item) => (
                  <div key={item.product_id} className="rounded-lg border border-[var(--border-hairline)] p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">{item.sku}</span>
                      <span className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-rose-700 dark:bg-rose-950/60 dark:text-rose-300">
                        Thiếu {formatQty(item.shortage_qty)}
                      </span>
                    </div>
                    <p className="mt-1 truncate text-slate-500">{item.product_name}</p>
                    <div className="mt-2 flex items-center justify-between border-t border-slate-100 pt-2 tabular-nums dark:border-slate-800">
                      <span className="text-slate-500">Khả dụng: <strong className="text-slate-900 dark:text-slate-100">{formatQty(item.qty_available)}</strong></span>
                      <span className="text-slate-500">Tối thiểu: <strong>{formatQty(item.min_stock_level)}</strong></span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-lg border border-dashed border-slate-200 p-8 text-center text-xs text-slate-400 dark:border-slate-800">
                Tồn kho khả dụng ổn định — không có SKU nào thấp hơn định mức tồn tối thiểu.
              </div>
            )}
          </section>
        )}
      </div>
    </div>
  );
};
