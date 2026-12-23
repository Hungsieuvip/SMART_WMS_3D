import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertOctagon,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Clock,
  Download,
  FileSpreadsheet,
  Play,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Truck,
  Warehouse,
} from "lucide-react";
import { apiDownloadBlob, apiRequest, ApiClientError } from "@/services/api/httpClient";
import { FEATURE_FLAGS } from "@/config/featureFlags";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { ChartCard, KPIStatCard, PageHeader } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { SkeletonCards } from "@/components/ui/StateViews";
import { formatDateVN, formatQty, formatVND } from "@/utils/formatters";

interface InventorySummaryReport {
  total_qty_on_hand: string;
  warehouses: Array<{
    warehouse_code: string;
    qty_on_hand: string;
    qty_reserved: string;
    qty_quarantined: string;
    qty_available: string;
  }>;
}

interface BatchExpiryItem {
  batch_code: string;
  sku: string;
  status: string;
  expiry_date: string | null;
}

interface ConservationReport {
  total_inbound_accepted: string;
  total_outbound_dispatched: string;
  net_approved_adjustments: string;
  current_total_on_hand: string;
  conservation_balanced: boolean;
}

interface SupplierPerfItem {
  code: string;
  name: string;
  rating: string;
  is_active: boolean;
  deliveries_count?: number;
  otd_pct?: number | null;
  fill_rate_pct?: number | null;
  qc_pass_rate_pct?: number | null;
  composite_score?: number;
  tier?: string;
}

interface QcReport {
  total_inspections: number;
  passed_count: number;
  qc_pass_rate_pct: number;
  breakdown?: Record<string, number>;
}

interface RecallAuditItem {
  recall_code: string;
  batch_id: string;
  severity: string;
  status: string;
  reason: string;
}

interface OptRun {
  id: string;
  run_code: string;
  algorithm_type: string;
  status: string;
  summary_metrics: Record<string, unknown>;
}

interface ForecastResp {
  window_days: number;
  horizon_days: number;
  total_skus_analyzed: number;
  critical_risk_count: number;
  skus_needing_reorder: number;
  items: Array<{
    sku: string;
    product_name: string;
    available_qty: string;
    in_flight_inbound_qty: string;
    forecasted_daily_demand: number;
    days_of_supply: number;
    dynamic_rop: string;
    needs_reorder: boolean;
    recommended_order_qty: string;
    urgency: string;
  }>;
}

interface RecallAnalysisResp {
  batch_code: string;
  sku: string;
  risk_level: string;
  warehouse_containment_rate_pct: number;
  financial_exposure_vnd: string;
  in_warehouse_on_hand: string;
  in_warehouse_quarantined: string;
  dispatched_to_customers_qty: string;
  recommended_actions: string[];
}

export const AnalyticsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const canReadReports = hasPermission("report:read");
  const canReadOpt = hasPermission("optimization:read");
  const requestedTab = searchParams.get("tab");
  const activeTab: "reports" | "optimization" =
    requestedTab === "optimization"
      ? canReadOpt
        ? "optimization"
        : "reports"
      : canReadReports
        ? "reports"
        : "optimization";

  const switchTab = (next: "reports" | "optimization") => {
    if (next === "optimization") {
      setSearchParams({ tab: "optimization" }, { replace: true });
    } else {
      setSearchParams({}, { replace: true });
    }
  };

  const [whId, setWhId] = useState("");
  const optAdvEnabled = FEATURE_FLAGS.FEATURE_OPT_ADVANCED;
  const [algo, setAlgo] = useState(FEATURE_FLAGS.FEATURE_OPT_ADVANCED ? "FEFO_ROUTING" : "SLOTTING");
  const [pickOrderId, setPickOrderId] = useState("");
  const [recallCode, setRecallCode] = useState("LOT-202610-032");
  const [activeRecallCode, setActiveRecallCode] = useState("LOT-202610-032");
  const [expiryDays, setExpiryDays] = useState(30);

  // FIFO/FEFO Recommender state
  const [recProdId, setRecProdId] = useState("");
  const [recQty, setRecQty] = useState("100");
  const [recStrategy, setRecStrategy] = useState<"FEFO" | "FIFO">("FEFO");

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; name: string }>>("/warehouses")).data,
  });
  const prodQ = useQuery({
    queryKey: ["products-opt"],
    queryFn: async () => (await apiRequest<Array<{ id: string; sku: string; name: string }>>("/products?page_size=50")).data,
    enabled: optAdvEnabled && activeTab === "optimization" && canReadOpt,
  });
  const outboundOptQ = useQuery({
    queryKey: ["outbound-opt-list", whId],
    queryFn: async () => {
      const q = whId ? `?warehouse_id=${whId}&page_size=25` : "?page_size=25";
      return (
        await apiRequest<Array<{ id: string; order_code: string; warehouse_id: string; status: string }>>(
          `/outbound-orders${q}`,
        )
      ).data;
    },
    enabled: activeTab === "optimization" && hasPermission("outbound:read"),
  });

  // 6 Report Queries (MOD-15 / F1.6 — warehouse-scoped in M2)
  const repWhQuery = whId ? `&warehouse_id=${whId}` : "";
  const repWhQueryFirst = whId ? `?warehouse_id=${whId}` : "";
  const invSumQ = useQuery({
    queryKey: ["rep-inv-summary", whId],
    queryFn: async () => (await apiRequest<InventorySummaryReport>(`/reports/inventory-summary${repWhQueryFirst}`)).data,
    enabled: canReadReports && activeTab === "reports",
  });
  const expQ = useQuery({
    queryKey: ["rep-batch-expiry", expiryDays, whId],
    queryFn: async () =>
      (await apiRequest<BatchExpiryItem[]>(`/reports/batch-expiry?days=${expiryDays}${repWhQuery}`)).data,
    enabled: canReadReports && activeTab === "reports",
  });
  const ioQ = useQuery({
    queryKey: ["rep-io", whId],
    queryFn: async () => (await apiRequest<ConservationReport>(`/reports/inbound-outbound${repWhQueryFirst}`)).data,
    enabled: canReadReports,
  });
  const supPerfQ = useQuery({
    queryKey: ["rep-supplier-perf", whId],
    queryFn: async () =>
      (await apiRequest<SupplierPerfItem[]>(`/reports/supplier-performance${repWhQueryFirst}`)).data,
    enabled: canReadReports && activeTab === "reports",
  });
  const qcQ = useQuery({
    queryKey: ["rep-qc", whId],
    queryFn: async () => (await apiRequest<QcReport>(`/reports/qc-summary${repWhQueryFirst}`)).data,
    enabled: canReadReports,
  });
  const recallRepQ = useQuery({
    queryKey: ["rep-recall-audit"],
    queryFn: async () => (await apiRequest<RecallAuditItem[]>("/reports/recall-audit")).data,
    enabled: canReadReports && activeTab === "reports",
  });

  // 6 Optimization Queries (MOD-14 / F1.5)
  const optQ = useQuery({
    queryKey: ["opt-runs"],
    queryFn: async () => (await apiRequest<OptRun[]>("/optimization/runs")).data,
    enabled: canReadOpt && activeTab === "optimization",
  });
  const forecastQ = useQuery({
    queryKey: ["opt-forecast", whId],
    queryFn: async () => {
      const q = whId ? `?warehouse_id=${whId}` : "";
      return (await apiRequest<ForecastResp>(`/optimization/forecast-replenishment${q}`)).data;
    },
    enabled: optAdvEnabled && canReadOpt && activeTab === "optimization",
  });
  const recallQ = useQuery({
    queryKey: ["opt-recall-analysis", activeRecallCode],
    queryFn: async () =>
      (await apiRequest<RecallAnalysisResp>(`/optimization/recall-analysis/${encodeURIComponent(activeRecallCode)}`)).data,
    enabled:
      optAdvEnabled &&
      activeTab === "optimization" &&
      hasPermission("traceability:read") &&
      Boolean(activeRecallCode),
  });

  const pickPathMut = useMutation({
    mutationFn: async () => {
      const chosen =
        outboundOptQ.data?.find((o) => o.id === pickOrderId) ?? outboundOptQ.data?.[0];
      if (!chosen) {
        throw new Error("Chưa có phiếu xuất kho nào để tính lộ trình 2-Opt.");
      }
      return (
        await apiRequest<{
          outbound_order_code: string;
          total_stops: number;
          naive_distance_m: number;
          optimized_distance_m: number;
          distance_saved_pct: number;
          ordered_stops: Array<{ seq: number; bin_code: string; sku: string; qty: string }>;
        }>(`/digital-twin/warehouses/${chosen.warehouse_id}/picking-path/${chosen.id}`)
      ).data;
    },
    onError: (err) =>
      toast("error", "Không thể tính lộ trình 2-Opt", err instanceof Error ? err.message : "Lỗi API"),
  });

  const runOptMut = useMutation({
    mutationFn: async () => {
      const targetWh = whId || whQ.data?.[0]?.id;
      return apiRequest("/optimization/run", {
        method: "POST",
        body: JSON.stringify({ warehouse_id: targetWh, algorithm_type: algo, input_params: {} }),
      });
    },
    onSuccess: () => {
      toast("success", `Đã chạy xong mô phỏng ${algo}`, "Đề xuất ở chế độ tư vấn, chưa thay đổi tồn kho.");
      void qc.invalidateQueries({ queryKey: ["opt-runs"] });
    },
    onError: (err) => toast("error", "Lỗi chạy tối ưu", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const applyOptMut = useMutation({
    mutationFn: async (runId: string) =>
      apiRequest<{ transfer_code: string }>(`/optimization/runs/${runId}/apply`, { method: "POST" }),
    onSuccess: (res) => {
      toast("success", "Đã tạo lệnh điều chuyển REBALANCE", `Mã phiếu: ${res.data.transfer_code} (chờ phê duyệt).`);
      void qc.invalidateQueries({ queryKey: ["opt-runs"] });
    },
    onError: (err) => toast("error", "Không thể áp dụng", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const allocRecMut = useMutation({
    mutationFn: async () => {
      const targetWh = whId || whQ.data?.[0]?.id;
      const targetProd = recProdId || prodQ.data?.[0]?.id;
      return (
        await apiRequest<{
          strategy: string;
          can_fulfill: boolean;
          fulfillment_pct: number;
          allocations: Array<{ bin_code: string; batch_code: string; expiry_date: string | null; recommended_qty: string }>;
        }>("/optimization/recommend-allocation", {
          method: "POST",
          body: JSON.stringify({
            warehouse_id: targetWh,
            product_id: targetProd,
            requested_qty: recQty,
            strategy: recStrategy,
          }),
        })
      ).data;
    },
    onError: (err) => toast("error", "Lỗi gợi ý FEFO/FIFO", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const handleExport = async (endpoint: string, filename: string) => {
    try {
      await apiDownloadBlob(endpoint, filename);
      toast("success", "Xuất báo cáo thành công", filename);
    } catch (err) {
      toast("error", "Không thể xuất tệp", err instanceof ApiClientError ? err.message : "Lỗi API");
    }
  };

  const canExport = hasPermission("report:export");

  const reportCards = [
    {
      code: "BC01",
      title: "Tổng hợp Tồn kho theo Kho",
      desc: "Phân rã tồn thực tế, giữ chỗ, cách ly và khả dụng tại từng nhà kho.",
      icon: <Warehouse className="h-4 w-4 text-indigo-500" />,
      xlsxUrl: `/reports/inventory-summary?format=xlsx${repWhQuery}`,
      pdfUrl: `/reports/inventory-summary?format=pdf${repWhQuery}`,
      fileBase: "BC01_Inventory_Summary",
      metricLabel: "Tổng tồn toàn hệ thống",
      metricValue: invSumQ.data ? formatQty(invSumQ.data.total_qty_on_hand) : "—",
      subInfo: invSumQ.data ? `${invSumQ.data.warehouses.length} nhà kho có tồn` : "Đang tải...",
    },
    {
      code: "BC02",
      title: "Lô hàng Cận hạn & Hết hạn",
      desc: `Danh sách các lô sắp hết hạn trong ${expiryDays} ngày tới theo thứ tự FEFO.`,
      icon: <Clock className="h-4 w-4 text-amber-500" />,
      xlsxUrl: `/reports/batch-expiry?days=${expiryDays}&format=xlsx${repWhQuery}`,
      pdfUrl: `/reports/batch-expiry?days=${expiryDays}&format=pdf${repWhQuery}`,
      fileBase: `BC02_Batch_Expiry_${expiryDays}d`,
      metricLabel: `Lô cần ưu tiên (≤ ${expiryDays} ngày)`,
      metricValue: expQ.data ? `${expQ.data.length} lô` : "—",
      subInfo: expQ.data?.[0]?.expiry_date
        ? `Gần nhất: ${expQ.data[0].batch_code} (${formatDateVN(expQ.data[0].expiry_date)})`
        : "Không có lô sắp hết hạn",
    },
    {
      code: "BC03",
      title: "Đối soát Nhập – Xuất – Điều chỉnh",
      desc: "Kiểm tra cân bằng sổ cái tồn kho theo quy tắc bảo toàn BR-22.",
      icon: <CheckCircle2 className="h-4 w-4 text-emerald-500" />,
      xlsxUrl: `/reports/inbound-outbound?format=xlsx${repWhQuery}`,
      pdfUrl: `/reports/inbound-outbound?format=pdf${repWhQuery}`,
      fileBase: "BC03_Inbound_Outbound",
      metricLabel: "Trạng thái đối soát BR-22",
      metricValue: ioQ.data ? (ioQ.data.conservation_balanced ? "KHỚP 100%" : "LỆCH") : "—",
      subInfo: ioQ.data
        ? `Nhập ${formatQty(ioQ.data.total_inbound_accepted)} − Xuất ${formatQty(ioQ.data.total_outbound_dispatched)}`
        : "Đang tải...",
    },
    {
      code: "BC04",
      title: "Hiệu suất Nhà cung cấp",
      desc: "Đánh giá điểm tín nhiệm và trạng thái hoạt động của các nhà cung cấp.",
      icon: <Truck className="h-4 w-4 text-sky-500" />,
      xlsxUrl: `/reports/supplier-performance?format=xlsx${repWhQuery}`,
      pdfUrl: `/reports/supplier-performance?format=pdf${repWhQuery}`,
      fileBase: "BC04_Supplier_Performance",
      metricLabel: "Tổng nhà cung cấp",
      metricValue: supPerfQ.data ? `${supPerfQ.data.length} NCC` : "—",
      subInfo: supPerfQ.data
        ? `Điểm TB: ${(
            supPerfQ.data.reduce((a, b) => a + (b.composite_score ?? 0), 0) / Math.max(1, supPerfQ.data.length)
          ).toFixed(1)} · ${supPerfQ.data.filter((s) => s.tier === "GOLD").length} hạng GOLD`
        : "Đang tải...",
    },
    {
      code: "BC05",
      title: "Tổng hợp Kiểm soát Chất lượng (QC)",
      desc: "Thống kê tỷ lệ đạt chuẩn, không đạt và phân bố kết quả kiểm định lô.",
      icon: <ShieldCheck className="h-4 w-4 text-teal-500" />,
      xlsxUrl: `/reports/qc-summary?format=xlsx${repWhQuery}`,
      pdfUrl: `/reports/qc-summary?format=pdf${repWhQuery}`,
      fileBase: "BC05_QC_Summary",
      metricLabel: "Tỷ lệ đạt chuẩn QC",
      metricValue: qcQ.data ? `${qcQ.data.qc_pass_rate_pct}%` : "—",
      subInfo: qcQ.data ? `${qcQ.data.passed_count} / ${qcQ.data.total_inspections} phiếu đạt` : "Đang tải...",
    },
    {
      code: "BC06",
      title: "Kiểm toán Thu hồi Lô hàng (Recall)",
      desc: "Hồ sơ thu hồi lô, mức độ nghiêm trọng, trạng thái cô lập và lý do.",
      icon: <AlertOctagon className="h-4 w-4 text-rose-500" />,
      xlsxUrl: "/reports/recall-audit?format=xlsx",
      pdfUrl: "/reports/recall-audit?format=pdf",
      fileBase: "BC06_Recall_Audit",
      metricLabel: "Hồ sơ thu hồi ghi nhận",
      metricValue: recallRepQ.data ? `${recallRepQ.data.length} hồ sơ` : "—",
      subInfo: recallRepQ.data?.[0]
        ? `Gần nhất: ${recallRepQ.data[0].recall_code} (${recallRepQ.data[0].status})`
        : "Chưa có hồ sơ thu hồi",
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={
          activeTab === "optimization"
            ? optAdvEnabled
              ? "6 Thuật toán Tối ưu Thông minh"
              : "Tối ưu Sắp xếp Kệ ABC & Lộ trình Pick 2-Opt"
            : "6 Báo cáo Thống kê (Excel / PDF)"
        }
        subtitle={
          activeTab === "optimization"
            ? optAdvEnabled
              ? "F1.5 · 3D Twin & Tối ưu (MOD-14) — FEFO/FIFO, ABC Slotting, Picking Path (2-Opt), Dự báo EWMA, ROP Động & Phân tích Thu hồi"
              : "F1.5 · 3D Twin & Tối ưu — Tập trung 2 thuật toán cốt lõi phục vụ vận hành kho: ABC Slotting & Đường đi Lấy hàng 2-Opt"
            : "F1.6 · Báo cáo & Cảnh báo (MOD-15) — Trung tâm tổng hợp và xuất 6 mẫu báo cáo chuẩn kiểm toán BC01 – BC06"
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canReadReports && canReadOpt && (
              <div
                role="tablist"
                aria-label="Chuyển đổi giữa Báo cáo và Tối ưu"
                className="inline-flex rounded-lg border border-slate-200 bg-slate-100/80 p-0.5 text-xs dark:border-slate-800 dark:bg-slate-900"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "reports"}
                  onClick={() => switchTab("reports")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                    activeTab === "reports"
                      ? "bg-white text-indigo-700 shadow-subtle dark:bg-slate-800 dark:text-indigo-300"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                  }`}
                >
                  <BarChart3 className="h-3.5 w-3.5" /> F1.6 · 6 Báo cáo
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "optimization"}
                  onClick={() => switchTab("optimization")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                    activeTab === "optimization"
                      ? "bg-white text-indigo-700 shadow-subtle dark:bg-slate-800 dark:text-indigo-300"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                  }`}
                >
                  <Sparkles className="h-3.5 w-3.5" />{" "}
                  {optAdvEnabled ? "F1.5 · 6 Thuật toán Tối ưu" : "F1.5 · Slotting & Pick 2-Opt"}
                </button>
              </div>
            )}

            <select
              value={whId}
              onChange={(e) => setWhId(e.target.value)}
              className="input-base w-44 text-xs"
              aria-label="Chọn kho phân tích"
            >
              <option value="">Tất cả kho</option>
              {whQ.data?.map((w) => (
                <option key={w.id} value={w.id}>{w.code} — {w.name}</option>
              ))}
            </select>

            {activeTab === "reports" && (
              <select
                value={expiryDays}
                onChange={(e) => setExpiryDays(Number(e.target.value))}
                className="input-base w-44 text-xs"
                aria-label="Ngưỡng ngày cận hạn BC02"
              >
                <option value={30}>Cận hạn ≤ 30 ngày (BC02)</option>
                <option value={60}>Cận hạn ≤ 60 ngày (BC02)</option>
                <option value={90}>Cận hạn ≤ 90 ngày (BC02)</option>
              </select>
            )}
          </div>
        }
      />

      {activeTab === "reports" ? (
        <>
          {ioQ.isLoading || qcQ.isLoading ? (
            <SkeletonCards count={4} />
          ) : (
            ioQ.data &&
            qcQ.data && (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <KPIStatCard
                  label="Tổng Nhập hoàn tất"
                  value={formatQty(ioQ.data.total_inbound_accepted)}
                  hint="Đã chấp nhận vào sổ cái"
                  icon={<BarChart3 className="h-4 w-4" />}
                  accent="indigo"
                />
                <KPIStatCard
                  label="Tổng Xuất hoàn tất"
                  value={formatQty(ioQ.data.total_outbound_dispatched)}
                  hint="Đã giao khỏi kho"
                  icon={<BarChart3 className="h-4 w-4" />}
                  accent="amber"
                />
                <KPIStatCard
                  label="Cân bằng Sổ cái (BR-22)"
                  value={ioQ.data.conservation_balanced ? "KHỚP 100%" : "LỆCH"}
                  hint={`Tồn: ${formatQty(ioQ.data.current_total_on_hand)} · Đ/c: ${formatQty(ioQ.data.net_approved_adjustments)}`}
                  icon={<CheckCircle2 className="h-4 w-4" />}
                  accent={ioQ.data.conservation_balanced ? "emerald" : "red"}
                />
                <KPIStatCard
                  label="Tỷ lệ Đạt QC"
                  value={`${qcQ.data.qc_pass_rate_pct}%`}
                  hint={`${qcQ.data.passed_count} / ${qcQ.data.total_inspections} phiếu đạt chuẩn`}
                  progressPct={qcQ.data.qc_pass_rate_pct}
                  icon={<ShieldCheck className="h-4 w-4" />}
                  accent="emerald"
                />
              </div>
            )
          )}

          {/* 6 Exportable Reports Grid (BC01 – BC06) */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {reportCards.map((rep) => (
              <div
                key={rep.code}
                className="card-base flex flex-col justify-between p-5 transition-colors hover:border-indigo-300/70 dark:hover:border-indigo-800/70"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="rounded-md bg-indigo-50 px-2 py-0.5 font-mono text-[11px] font-bold text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300">
                        {rep.code}
                      </span>
                      {rep.icon}
                    </div>
                    {canExport && (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => void handleExport(rep.xlsxUrl, `${rep.fileBase}.xlsx`)}
                          className="btn-secondary px-2 py-1 text-[11px]"
                          title={`Xuất ${rep.code} định dạng Excel`}
                        >
                          <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" /> Excel
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleExport(rep.pdfUrl, `${rep.fileBase}.pdf`)}
                          className="btn-secondary px-2 py-1 text-[11px]"
                          title={`Xuất ${rep.code} định dạng PDF`}
                        >
                          <Download className="h-3.5 w-3.5 text-rose-600" /> PDF
                        </button>
                      </div>
                    )}
                  </div>
                  <h3 className="mt-3 text-sm font-semibold text-slate-900 dark:text-slate-50">{rep.title}</h3>
                  <p className="mt-1 text-xs leading-relaxed text-slate-500 dark:text-slate-400">{rep.desc}</p>
                </div>

                <div className="mt-4 rounded-lg border border-slate-200/70 bg-slate-50/70 px-3 py-2.5 dark:border-slate-800 dark:bg-slate-800/40">
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">{rep.metricLabel}</p>
                  <p className="mt-0.5 text-base font-semibold tabular-nums text-slate-900 dark:text-white">
                    {rep.metricValue}
                  </p>
                  <p className="mt-0.5 truncate text-[11px] text-slate-500 dark:text-slate-400">{rep.subInfo}</p>
                </div>
              </div>
            ))}
          </div>

          {/* Live Warehouse Inventory Breakdown Table (BC01 Preview) */}
          {invSumQ.data && invSumQ.data.warehouses.length > 0 && (
            <ChartCard
              title="Chi tiết Tồn kho theo Nhà kho (Xem trước BC01)"
              subtitle="Số liệu trực tiếp từ sổ cái Inventory Stocks — đồng bộ 100% với tệp Excel/PDF"
            >
              <div className="-mx-5 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-y border-slate-200/80 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-400">
                    <tr>
                      <th className="py-2.5 pl-5 pr-3">Mã Kho</th>
                      <th className="px-3 py-2.5 text-right">Tổng tồn (On Hand)</th>
                      <th className="px-3 py-2.5 text-right">Khả dụng (Available)</th>
                      <th className="px-3 py-2.5 text-right">Đang giữ chỗ (Reserved)</th>
                      <th className="py-2.5 pl-3 pr-5 text-right">Cách ly / QC</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {invSumQ.data.warehouses.map((w) => (
                      <tr key={w.warehouse_code} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 pl-5 pr-3 font-mono font-semibold text-slate-900 dark:text-white">
                          {w.warehouse_code}
                        </td>
                        <td className="px-3 py-2.5 text-right font-semibold tabular-nums text-slate-800 dark:text-slate-200">
                          {formatQty(w.qty_on_hand)}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-emerald-700 dark:text-emerald-400">
                          {formatQty(w.qty_available)}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-indigo-700 dark:text-indigo-400">
                          {formatQty(w.qty_reserved)}
                        </td>
                        <td className="py-2.5 pl-3 pr-5 text-right tabular-nums text-amber-700 dark:text-amber-400">
                          {formatQty(w.qty_quarantined)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}

          {/* BC04 Real Supplier Scorecard Preview (public.* inbound & QC data) */}
          {supPerfQ.data && supPerfQ.data.length > 0 && (
            <ChartCard
              title="Bảng điểm Hiệu suất Nhà cung cấp (Xem trước BC04)"
              subtitle="Tổng hợp trực tiếp từ phiếu nhập kho & kết quả kiểm định QC (OTD 40% · QC 35% · Fill Rate 25%)"
            >
              <div className="-mx-5 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-y border-slate-200/80 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-400">
                    <tr>
                      <th className="py-2.5 pl-5 pr-3">Nhà cung cấp</th>
                      <th className="px-3 py-2.5 text-right">Lượt giao</th>
                      <th className="px-3 py-2.5 text-right">Đúng hạn (OTD)</th>
                      <th className="px-3 py-2.5 text-right">Đủ hàng (Fill)</th>
                      <th className="px-3 py-2.5 text-right">Đạt QC</th>
                      <th className="px-3 py-2.5 text-right">Điểm tổng</th>
                      <th className="py-2.5 pl-3 pr-5 text-right">Xếp hạng</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {supPerfQ.data.map((s) => (
                      <tr key={s.code} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 pl-5 pr-3">
                          <span className="font-mono font-semibold text-slate-900 dark:text-white">{s.code}</span>
                          <span className="ml-2 text-slate-500">{s.name}</span>
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.deliveries_count ?? 0}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.otd_pct != null ? `${s.otd_pct}%` : "—"}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.fill_rate_pct != null ? `${s.fill_rate_pct}%` : "—"}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.qc_pass_rate_pct != null ? `${s.qc_pass_rate_pct}%` : "—"}</td>
                        <td className="px-3 py-2.5 text-right font-mono font-semibold text-indigo-700 dark:text-indigo-400">
                          {s.composite_score?.toFixed(1) ?? "—"}
                        </td>
                        <td className="py-2.5 pl-3 pr-5 text-right">
                          <StatusBadge value={s.tier ?? "SILVER"} showDot={false} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
        </>
      ) : (
        <>
          {/* Algo 1: FIFO/FEFO Advisory Recommender + Algo 6: Batch Recall Analysis (only when FEATURE_OPT_ADVANCED=true) */}
          {optAdvEnabled && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {canReadOpt && (
              <ChartCard
                title="1. Gợi ý Phân bổ Xuất kho FIFO / FEFO"
                subtitle="Chế độ tư vấn Read-Only — không khóa tồn trước khi phê duyệt"
              >
                <div className="space-y-3.5">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <select value={recProdId} onChange={(e) => setRecProdId(e.target.value)} className="input-base text-xs">
                      {prodQ.data?.map((p) => (
                        <option key={p.id} value={p.id}>{p.sku} — {p.name}</option>
                      ))}
                    </select>
                    <div className="flex gap-2">
                      <input
                        type="number"
                        min="1"
                        value={recQty}
                        onChange={(e) => setRecQty(e.target.value)}
                        className="input-base text-xs tabular-nums"
                        placeholder="Số lượng"
                      />
                      <select
                        value={recStrategy}
                        onChange={(e) => setRecStrategy(e.target.value as "FEFO" | "FIFO")}
                        className="input-base w-24 text-xs font-medium"
                      >
                        <option value="FEFO">FEFO</option>
                        <option value="FIFO">FIFO</option>
                      </select>
                    </div>
                  </div>
                  <button onClick={() => allocRecMut.mutate()} disabled={allocRecMut.isPending} className="btn-primary text-xs">
                    <Play className="h-3.5 w-3.5" /> Tính toán gợi ý phân bổ
                  </button>
                  {allocRecMut.data && (
                    <div className="space-y-2 rounded-lg border border-slate-200/80 bg-slate-50/70 p-3.5 text-xs dark:border-slate-800 dark:bg-slate-800/40">
                      <div className="flex items-center justify-between">
                        <span className="text-slate-600 dark:text-slate-300">
                          Tỷ lệ đáp ứng: <strong className="tabular-nums text-slate-900 dark:text-white">{allocRecMut.data.fulfillment_pct}%</strong>
                        </span>
                        <StatusBadge value={allocRecMut.data.can_fulfill ? "PASSED" : "WARNING"} />
                      </div>
                      <div className="divide-y divide-slate-200/70 dark:divide-slate-700/60">
                        {allocRecMut.data.allocations.map((a, idx) => (
                          <div key={idx} className="flex items-center justify-between py-1.5 font-mono text-[11px]">
                            <span className="text-slate-700 dark:text-slate-300">{a.bin_code} · {a.batch_code}</span>
                            <span className="font-semibold tabular-nums text-indigo-700 dark:text-indigo-400">
                              {formatQty(a.recommended_qty)}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </ChartCard>
            )}

            {hasPermission("traceability:read") && (
              <ChartCard
                title="6. Phân tích Tác động Thu hồi Lô (Recall Analysis)"
                subtitle="Đánh giá mức độ cô lập trong kho và rủi ro tài chính theo mã lô"
                action={
                  activeRecallCode && (
                    <Link
                      to={`/traceability?code=${encodeURIComponent(activeRecallCode)}`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700 dark:text-indigo-400"
                    >
                      Truy xuất phả hệ <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  )
                }
              >
                <div className="space-y-3.5">
                  <div className="flex gap-2">
                    <input
                      value={recallCode}
                      onChange={(e) => setRecallCode(e.target.value)}
                      className="input-base font-mono text-xs"
                      placeholder="Nhập mã lô, VD: LOT-202610-032"
                    />
                    <button onClick={() => setActiveRecallCode(recallCode.trim())} className="btn-secondary shrink-0 text-xs">
                      <AlertOctagon className="h-3.5 w-3.5 text-rose-600" /> Phân tích
                    </button>
                  </div>
                  {recallQ.data && (
                    <div className="space-y-2.5 rounded-lg border border-slate-200/80 bg-slate-50/70 p-3.5 text-xs dark:border-slate-800 dark:bg-slate-800/40">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-slate-900 dark:text-white">
                          {recallQ.data.batch_code} <span className="font-normal text-slate-500">({recallQ.data.sku})</span>
                        </span>
                        <StatusBadge value={recallQ.data.risk_level} />
                      </div>
                      <div className="grid grid-cols-2 gap-2 pt-1">
                        <div className="rounded-md bg-white px-2.5 py-2 border border-slate-200/70 dark:bg-slate-900 dark:border-slate-800">
                          <p className="text-[11px] text-slate-500">Tỷ lệ cô lập trong kho</p>
                          <p className="mt-0.5 text-sm font-semibold tabular-nums text-emerald-700 dark:text-emerald-400">
                            {recallQ.data.warehouse_containment_rate_pct}%
                          </p>
                        </div>
                        <div className="rounded-md bg-white px-2.5 py-2 border border-slate-200/70 dark:bg-slate-900 dark:border-slate-800">
                          <p className="text-[11px] text-slate-500">Rủi ro tài chính</p>
                          <p className="mt-0.5 text-sm font-semibold tabular-nums text-rose-600 dark:text-rose-400">
                            {formatVND(recallQ.data.financial_exposure_vnd)}
                          </p>
                        </div>
                      </div>
                      <ul className="list-disc space-y-1 pl-4 text-slate-600 dark:text-slate-300">
                        {recallQ.data.recommended_actions.map((act, i) => <li key={i}>{act}</li>)}
                      </ul>
                    </div>
                  )}
                </div>
              </ChartCard>
            )}
          </div>
          )}

          {/* Core Algo A: Aisle-Aware Pick Path 2-Opt */}
          {hasPermission("digital_twin:read") && (
            <ChartCard
              title={optAdvEnabled ? "Lộ trình Soạn hàng Tối ưu 2-Opt (Aisle-Aware)" : "1. Tối ưu Lộ trình Lấy hàng 2-Opt (Picking Path)"}
              subtitle="Tính toán lộ trình đi qua lối đi thực tế bằng Dijkstra + Nearest-Neighbor + 2-Opt"
              action={
                <Link
                  to="/digital-twin"
                  className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700 dark:text-indigo-400"
                >
                  Xem trực quan trên 3D Twin <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              }
            >
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Chọn phiếu xuất kho tính lộ trình"
                    value={pickOrderId}
                    onChange={(e) => setPickOrderId(e.target.value)}
                    className="input-base w-72 text-xs"
                  >
                    {(outboundOptQ.data ?? []).map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.order_code} ({o.status})
                      </option>
                    ))}
                    {(outboundOptQ.data?.length ?? 0) === 0 && (
                      <option value="">Chưa có phiếu xuất kho</option>
                    )}
                  </select>
                  <button
                    type="button"
                    onClick={() => pickPathMut.mutate()}
                    disabled={pickPathMut.isPending || (outboundOptQ.data?.length ?? 0) === 0}
                    className="btn-primary text-xs"
                  >
                    <Play className="h-3.5 w-3.5" /> Tính lộ trình 2-Opt
                  </button>
                </div>
                {pickPathMut.data && (
                  <div className="space-y-2 rounded-lg border border-slate-200/80 bg-slate-50/70 p-3.5 text-xs dark:border-slate-800 dark:bg-slate-800/40">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span>
                        Phiếu xuất: <strong className="font-mono">{pickPathMut.data.outbound_order_code}</strong> ·{" "}
                        {pickPathMut.data.total_stops} điểm lấy hàng
                      </span>
                      <span className="font-semibold text-emerald-700 dark:text-emerald-400">
                        Quãng đường: {pickPathMut.data.optimized_distance_m}m (tiết kiệm {pickPathMut.data.distance_saved_pct}% so với {pickPathMut.data.naive_distance_m}m)
                      </span>
                    </div>
                    {pickPathMut.data.ordered_stops.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {pickPathMut.data.ordered_stops.map((s) => (
                          <span
                            key={`${s.seq}-${s.bin_code}`}
                            className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] dark:border-slate-700 dark:bg-slate-900"
                          >
                            #{s.seq} {s.bin_code} ({s.sku}: {formatQty(s.qty)})
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </ChartCard>
          )}

          {/* Core Algo B: ABC Slotting (+ optional advanced algorithms when FEATURE_OPT_ADVANCED=true) */}
          {canReadOpt && (
            <ChartCard
              title={
                optAdvEnabled
                  ? "2 & 3. Tối ưu Slotting, Đường đi Soạn hàng & Cân bằng Kệ"
                  : "2. Tối ưu Sắp xếp Vị trí Kệ theo Hạng ABC (ABC Slotting)"
              }
              subtitle="Đề xuất bố trí SKU hạng A gần khu vực xuất và tầng thuận tiện — chỉ tạo phiếu điều chuyển khi Quản lý phê duyệt áp dụng"
              action={
                hasPermission("optimization:run") && (
                  <div className="flex flex-wrap items-center gap-2">
                    {optAdvEnabled ? (
                      <select value={algo} onChange={(e) => setAlgo(e.target.value)} className="input-base w-44 text-xs">
                        <option value="SLOTTING">SLOTTING</option>
                        <option value="FEFO_ROUTING">FEFO_ROUTING</option>
                        <option value="SPACE_REBALANCE">SPACE_REBALANCE</option>
                        <option value="ANOMALY_RISK">ANOMALY_RISK</option>
                      </select>
                    ) : (
                      <span className="rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-mono text-xs font-semibold text-indigo-700 dark:border-indigo-800 dark:bg-indigo-950/60 dark:text-indigo-300">
                        ABC SLOTTING
                      </span>
                    )}
                    <button
                      onClick={() => {
                        if (!optAdvEnabled && algo !== "SLOTTING") setAlgo("SLOTTING");
                        runOptMut.mutate();
                      }}
                      disabled={runOptMut.isPending}
                      className="btn-primary text-xs"
                    >
                      <Sparkles className="h-3.5 w-3.5" /> Chạy mô phỏng Slotting
                    </button>
                  </div>
                )
              }
            >
              <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
                {optQ.data?.slice(0, 6).map((r) => (
                  <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-xs first:pt-0 last:pb-0">
                    <div className="flex items-center gap-2.5">
                      <span className="font-mono font-semibold text-slate-900 dark:text-white">{r.run_code}</span>
                      <StatusBadge value={r.algorithm_type} />
                      <StatusBadge value={r.status} />
                    </div>
                    <div className="flex flex-wrap items-center gap-3">
                      <code className="rounded bg-slate-100 px-2 py-1 font-mono text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                        {JSON.stringify(r.summary_metrics)}
                      </code>
                      {r.status === "COMPLETED" && r.algorithm_type === "SLOTTING" && hasPermission("optimization:apply") && (
                        <button
                          onClick={() => applyOptMut.mutate(r.id)}
                          disabled={applyOptMut.isPending}
                          className="btn-secondary px-2.5 py-1 text-[11px]"
                        >
                          Áp dụng → Transfer
                        </button>
                      )}
                    </div>
                  </div>
                ))}
                {!optQ.data?.length && (
                  <p className="py-4 text-center text-xs text-slate-500">Chưa có phiên chạy mô phỏng tối ưu nào.</p>
                )}
              </div>
            </ChartCard>
          )}

          {/* Algo 4 & 5: Demand Forecasting & Replenishment Table (only when FEATURE_OPT_ADVANCED=true) */}
          {optAdvEnabled && forecastQ.data && (
            <ChartCard
              title="4 & 5. Dự báo Nhu cầu (EWMA) & Đề xuất Bổ sung Tồn kho"
              subtitle={`Cửa sổ lịch sử ${forecastQ.data.window_days} ngày · Chân trời dự báo ${forecastQ.data.horizon_days} ngày · ${forecastQ.data.skus_needing_reorder} SKU cần bổ sung`}
              action={
                <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                  <TrendingUp className="h-3.5 w-3.5" /> {forecastQ.data.total_skus_analyzed} SKU phân tích
                </span>
              }
            >
              <div className="-mx-5 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-y border-slate-200/80 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-400">
                    <tr>
                      <th className="py-2.5 pl-5 pr-3">SKU / Sản phẩm</th>
                      <th className="px-3 py-2.5 text-right">Khả dụng</th>
                      <th className="px-3 py-2.5 text-right">Nhu cầu/ngày</th>
                      <th className="px-3 py-2.5 text-right">Ngày đủ hàng</th>
                      <th className="px-3 py-2.5 text-right">ROP Động</th>
                      <th className="px-3 py-2.5 text-right">Đề xuất nhập</th>
                      <th className="py-2.5 pl-3 pr-5">Mức độ</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {forecastQ.data.items.slice(0, 12).map((item) => (
                      <tr key={item.sku} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 pl-5 pr-3">
                          <p className="font-mono font-semibold text-slate-900 dark:text-white">{item.sku}</p>
                          <p className="truncate max-w-[220px] text-[11px] text-slate-500">{item.product_name}</p>
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700 dark:text-slate-300">
                          {formatQty(item.available_qty)}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700 dark:text-slate-300">
                          {item.forecasted_daily_demand}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700 dark:text-slate-300">
                          {item.days_of_supply >= 999 ? "∞" : `${item.days_of_supply} ngày`}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700 dark:text-slate-300">
                          {formatQty(item.dynamic_rop)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-semibold tabular-nums text-indigo-700 dark:text-indigo-400">
                          {formatQty(item.recommended_order_qty)}
                        </td>
                        <td className="py-2.5 pl-3 pr-5">
                          <StatusBadge value={item.urgency} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}

          {/* BC04 Real Supplier Scorecard Preview (public.* inbound & QC data) */}
          {supPerfQ.data && supPerfQ.data.length > 0 && (
            <ChartCard
              title="Bảng điểm Hiệu suất Nhà cung cấp (Xem trước BC04)"
              subtitle="Tổng hợp trực tiếp từ phiếu nhập kho & kết quả kiểm định QC (OTD 40% · QC 35% · Fill Rate 25%)"
            >
              <div className="-mx-5 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-y border-slate-200/80 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-400">
                    <tr>
                      <th className="py-2.5 pl-5 pr-3">Nhà cung cấp</th>
                      <th className="px-3 py-2.5 text-right">Lượt giao</th>
                      <th className="px-3 py-2.5 text-right">Đúng hạn (OTD)</th>
                      <th className="px-3 py-2.5 text-right">Đủ hàng (Fill)</th>
                      <th className="px-3 py-2.5 text-right">Đạt QC</th>
                      <th className="px-3 py-2.5 text-right">Điểm tổng</th>
                      <th className="py-2.5 pl-3 pr-5 text-right">Xếp hạng</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {supPerfQ.data.map((s) => (
                      <tr key={s.code} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 pl-5 pr-3">
                          <span className="font-mono font-semibold text-slate-900 dark:text-white">{s.code}</span>
                          <span className="ml-2 text-slate-500">{s.name}</span>
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.deliveries_count ?? 0}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.otd_pct != null ? `${s.otd_pct}%` : "—"}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.fill_rate_pct != null ? `${s.fill_rate_pct}%` : "—"}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{s.qc_pass_rate_pct != null ? `${s.qc_pass_rate_pct}%` : "—"}</td>
                        <td className="px-3 py-2.5 text-right font-mono font-semibold text-indigo-700 dark:text-indigo-400">
                          {s.composite_score?.toFixed(1) ?? "—"}
                        </td>
                        <td className="py-2.5 pl-3 pr-5 text-right">
                          <StatusBadge value={s.tier ?? "SILVER"} showDot={false} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
};
