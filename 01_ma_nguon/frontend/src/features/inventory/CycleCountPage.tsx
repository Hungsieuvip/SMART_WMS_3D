import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  CheckCircle2,
  ClipboardCheck,
  Eye,
  EyeOff,
  Play,
  Plus,
  QrCode,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  Drawer,
  FilterToolbar,
  FormField,
  KPIStatCard,
  Modal,
  PageHeader,
} from "@/components/ui/Primitives";
import { ScanInput } from "@/components/ui/ScanInput";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateTimeVN, formatQty, formatVND } from "@/utils/formatters";

interface PlanRow {
  id: string;
  plan_code: string;
  warehouse_id: string;
  warehouse_code: string | null;
  name: string;
  strategy: string;
  blind_count: boolean;
  variance_tolerance_pct: string;
  variance_tolerance_vnd: string;
  is_active: boolean;
}

interface SessionSummaryRow {
  id: string;
  session_code: string;
  plan_name: string | null;
  warehouse_id: string;
  warehouse_code: string | null;
  status: string;
  blind_count: boolean;
  freeze_bins: boolean;
  total_lines: number;
  counted_lines: number;
  recount_required_lines: number;
  ira_exact_pct: number | null;
  ira_tolerance_pct: number | null;
  created_at: string;
}

interface SessionLineRow {
  id: string;
  bin_id: string;
  bin_code: string | null;
  batch_id: string;
  batch_code: string | null;
  sku: string | null;
  product_name: string | null;
  system_qty_snapshot: string | null;
  counted_qty: string | null;
  recount_qty: string | null;
  final_counted_qty: string | null;
  variance_qty: string | null;
  variance_value_vnd: string | null;
  status: string;
  verified_by_scan: boolean;
}

interface SessionDetail extends SessionSummaryRow {
  blind_redacted: boolean;
  ira: {
    total_lines: number;
    counted_lines: number;
    recount_required_lines: number;
    exact_match_lines: number | null;
    tolerance_match_lines: number | null;
    ira_exact_pct: number | null;
    ira_tolerance_pct: number | null;
  };
  lines: SessionLineRow[];
}

interface ScanLogRow {
  id: string;
  warehouse_code: string | null;
  operation_type: string;
  scanned_code: string;
  resolved_entity_type: string | null;
  match_result: string;
  override_reason: string | null;
  actor_username: string | null;
  device_type: string;
  scanned_at: string;
}

export const CycleCountPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();

  const [tab, setTab] = useState<"sessions" | "plans" | "scans">("sessions");
  const [statusFilter, setStatusFilter] = useState("");
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);

  // Create Plan Modal
  const [planOpen, setPlanOpen] = useState(false);
  const [planWhId, setPlanWhId] = useState("");
  const [planName, setPlanName] = useState("");
  const [planStrategy, setPlanStrategy] = useState("ABC_ROTATION");
  const [planBlind, setPlanBlind] = useState(true);
  const [planTolPct, setPlanTolPct] = useState("1.00");
  const [planTolVnd, setPlanTolVnd] = useState("500000");

  // Create Session Modal
  const [sessionOpen, setSessionOpen] = useState(false);
  const [sessWhId, setSessWhId] = useState("");
  const [sessPlanId, setSessPlanId] = useState("");
  const [sessBlind, setSessBlind] = useState(true);
  const [sessFreeze, setSessFreeze] = useState(false);
  const [sessMaxLines, setSessMaxLines] = useState("15");

  // Per-line count state in drawer
  const [lineQty, setLineQty] = useState<Record<string, string>>({});
  const [lineScanBin, setLineScanBin] = useState<Record<string, string>>({});
  const [lineScanBatch, setLineScanBatch] = useState<Record<string, string>>({});

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; name: string }>>("/warehouses")).data,
  });

  const plansQ = useQuery({
    queryKey: ["cycle-plans"],
    queryFn: async () => apiRequest<PlanRow[]>("/cycle-counts/plans?page_size=50"),
  });

  const sessionsQ = useQuery({
    queryKey: ["cycle-sessions", statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}&page_size=50` : "?page_size=50";
      return apiRequest<SessionSummaryRow[]>(`/cycle-counts/sessions${q}`);
    },
    enabled: tab === "sessions",
  });

  const detailQ = useQuery({
    queryKey: ["cycle-session-detail", activeSessionId],
    queryFn: async () => (await apiRequest<SessionDetail>(`/cycle-counts/sessions/${activeSessionId}`)).data,
    enabled: Boolean(activeSessionId),
  });

  const scansQ = useQuery({
    queryKey: ["scan-verifications"],
    queryFn: async () => apiRequest<ScanLogRow[]>("/scan/verifications?page_size=50"),
    enabled: tab === "scans",
  });

  const createPlanMut = useMutation({
    mutationFn: async () =>
      apiRequest("/cycle-counts/plans", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: planWhId,
          name: planName.trim(),
          strategy: planStrategy,
          blind_count: planBlind,
          variance_tolerance_pct: planTolPct,
          variance_tolerance_vnd: planTolVnd,
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo kế hoạch kiểm kê định kỳ");
      setPlanOpen(false);
      setPlanName("");
      void qc.invalidateQueries({ queryKey: ["cycle-plans"] });
    },
    onError: (err) => toast("error", "Lỗi tạo kế hoạch", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const createSessionMut = useMutation({
    mutationFn: async () =>
      apiRequest<SessionDetail>("/cycle-counts/sessions", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: sessWhId,
          plan_id: sessPlanId || null,
          blind_count: sessBlind,
          freeze_bins: sessFreeze,
          max_lines: Number(sessMaxLines) || 15,
        }),
      }),
    onSuccess: (res) => {
      toast("success", `Đã khởi tạo phiên kiểm kê ${res.data.session_code}`);
      setSessionOpen(false);
      setActiveSessionId(res.data.id);
      void qc.invalidateQueries({ queryKey: ["cycle-sessions"] });
    },
    onError: (err) => toast("error", "Không thể tạo phiên kiểm kê", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const sessionActionMut = useMutation({
    mutationFn: async ({ id, action }: { id: string; action: "start" | "approve" | "cancel" }) =>
      apiRequest(`/cycle-counts/sessions/${id}/${action}`, { method: "POST" }),
    onSuccess: (_d, vars) => {
      toast("success", `Đã ${vars.action.toUpperCase()} phiên kiểm kê thành công`);
      void qc.invalidateQueries({ queryKey: ["cycle-sessions"] });
      void qc.invalidateQueries({ queryKey: ["cycle-session-detail", vars.id] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
    },
    onError: (err) => toast("error", "Thao tác thất bại", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const submitLineMut = useMutation({
    mutationFn: async ({
      sessionId,
      lineId,
      mode,
      qty,
      binCode,
      batchCode,
    }: {
      sessionId: string;
      lineId: string;
      mode: "count" | "recount";
      qty: string;
      binCode?: string;
      batchCode?: string;
    }) => {
      const hasScan = Boolean(binCode?.trim() || batchCode?.trim());
      const body =
        mode === "count"
          ? {
              counted_qty: qty,
              scan_proof: hasScan
                ? {
                    scanned_bin_code: binCode?.trim() || null,
                    scanned_batch_or_barcode: batchCode?.trim() || null,
                    device_type: "WEB_WEDGE",
                  }
                : null,
            }
          : {
              recount_qty: qty,
              scan_proof: hasScan
                ? {
                    scanned_bin_code: binCode?.trim() || null,
                    scanned_batch_or_barcode: batchCode?.trim() || null,
                    device_type: "WEB_WEDGE",
                  }
                : null,
            };
      return apiRequest(`/cycle-counts/sessions/${sessionId}/lines/${lineId}/${mode}`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: (_d, vars) => {
      toast("success", vars.mode === "count" ? "Đã ghi nhận kết quả đếm lần 1" : "Đã ghi nhận kiểm đếm lại (Recount)");
      void qc.invalidateQueries({ queryKey: ["cycle-session-detail", vars.sessionId] });
      void qc.invalidateQueries({ queryKey: ["cycle-sessions"] });
    },
    onError: (err) => toast("error", "Không thể ghi nhận kiểm đếm", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const sessions = sessionsQ.data?.data ?? [];
  const avgIra = useMemo(() => {
    const valid = sessions.map((s) => s.ira_tolerance_pct).filter((v): v is number => v !== null);
    if (valid.length === 0) return "—";
    return `${(valid.reduce((a, b) => a + b, 0) / valid.length).toFixed(1)}%`;
  }, [sessions]);

  const sessionCols: Column<SessionSummaryRow>[] = [
    {
      key: "code",
      header: "Mã phiên",
      render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.session_code}</span>,
    },
    { key: "wh", header: "Kho / Kế hoạch", render: (r) => <span className="text-xs">{r.warehouse_code} {r.plan_name ? `· ${r.plan_name}` : ""}</span> },
    {
      key: "mode",
      header: "Chế độ",
      render: (r) => (
        <div className="flex flex-wrap gap-1">
          {r.blind_count && (
            <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
              <EyeOff className="h-3 w-3" /> Blind
            </span>
          )}
          {r.freeze_bins && (
            <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-700 dark:bg-amber-950/50 dark:text-amber-300">
              Freeze Bin
            </span>
          )}
        </div>
      ),
    },
    {
      key: "prog",
      header: "Tiến độ",
      align: "right",
      render: (r) => (
        <span className="font-mono text-xs tabular-nums">
          {r.counted_lines}/{r.total_lines}
          {r.recount_required_lines > 0 && <span className="ml-1 text-red-600">({r.recount_required_lines} đếm lại)</span>}
        </span>
      ),
    },
    {
      key: "ira",
      header: "IRA (%)",
      align: "right",
      render: (r) => (
        <span className="font-mono text-xs font-semibold">
          {r.ira_tolerance_pct !== null ? `${r.ira_tolerance_pct}%` : "—"}
        </span>
      ),
    },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "act",
      header: "Thao tác",
      align: "right",
      render: (r) => (
        <div className="flex justify-end gap-1.5">
          <button type="button" onClick={() => setActiveSessionId(r.id)} className="btn-secondary px-2 py-1 text-xs">
            <Eye className="h-3.5 w-3.5" /> Mở
          </button>
          {r.status === "DRAFT" && hasPermission("inventory:adjust_request") && (
            <button onClick={() => sessionActionMut.mutate({ id: r.id, action: "start" })} className="btn-primary px-2 py-1 text-xs">
              <Play className="h-3.5 w-3.5" /> Bắt đầu
            </button>
          )}
          {r.status === "PENDING_APPROVAL" && hasPermission("inventory:adjust_approve") && (
            <button onClick={() => sessionActionMut.mutate({ id: r.id, action: "approve" })} className="btn-primary px-2 py-1 text-xs">
              <Check className="h-3.5 w-3.5" /> Duyệt
            </button>
          )}
          {["DRAFT", "IN_PROGRESS", "RECOUNT_REQUIRED"].includes(r.status) && hasPermission("inventory:adjust_approve") && (
            <button
              onClick={() => sessionActionMut.mutate({ id: r.id, action: "cancel" })}
              className="btn-secondary px-2 py-1 text-xs text-red-600 dark:text-red-400"
            >
              <XCircle className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      ),
    },
  ];

  const planCols: Column<PlanRow>[] = [
    { key: "code", header: "Mã kế hoạch", render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.plan_code}</span> },
    { key: "name", header: "Tên kế hoạch", render: (r) => <span className="text-xs font-medium">{r.name}</span> },
    { key: "wh", header: "Kho", render: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
    { key: "strat", header: "Chiến lược", render: (r) => <StatusBadge value={r.strategy} showDot={false} /> },
    {
      key: "tol",
      header: "Ngưỡng dung sai",
      align: "right",
      render: (r) => <span className="font-mono text-xs">±{r.variance_tolerance_pct}% · {formatVND(r.variance_tolerance_vnd)}</span>,
    },
    { key: "blind", header: "Đếm mù", render: (r) => <span className="text-xs">{r.blind_count ? "Có" : "Không"}</span> },
  ];

  const scanCols: Column<ScanLogRow>[] = [
    { key: "time", header: "Thời điểm", render: (r) => <span className="text-xs tabular-nums text-slate-500">{formatDateTimeVN(r.scanned_at)}</span> },
    { key: "op", header: "Nghiệp vụ", render: (r) => <StatusBadge value={r.operation_type} showDot={false} /> },
    { key: "code", header: "Mã đã quét", render: (r) => <span className="font-mono text-xs">{r.scanned_code}</span> },
    { key: "ent", header: "Loại nhận diện", render: (r) => <span className="font-mono text-xs text-slate-500">{r.resolved_entity_type ?? "—"}</span> },
    { key: "res", header: "Kết quả", render: (r) => <StatusBadge value={r.match_result} /> },
    { key: "actor", header: "Nhân sự", render: (r) => <span className="font-mono text-xs">{r.actor_username ?? "—"}</span> },
  ];

  const activeDetail = detailQ.data;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Kiểm kê Định kỳ (Cycle Counting) & Nhật ký Quét QR"
        subtitle="Kiểm đếm mù theo ABC/Zone, đếm lại độc lập khi vượt dung sai, Maker–Checker đối soát tồn kho & chỉ số IRA"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {hasPermission("inventory:adjust_approve") && (
              <button onClick={() => setPlanOpen(true)} className="btn-secondary text-xs">
                <Plus className="h-4 w-4" /> Tạo kế hoạch
              </button>
            )}
            {hasPermission("inventory:adjust_request") && (
              <button onClick={() => setSessionOpen(true)} className="btn-primary text-xs">
                <Plus className="h-4 w-4" /> Tạo phiên kiểm kê
              </button>
            )}
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KPIStatCard label="Tổng phiên kiểm kê" value={sessions.length} icon={<ClipboardCheck className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard
          label="Đang đếm / Cần đếm lại"
          value={sessions.filter((s) => ["IN_PROGRESS", "RECOUNT_REQUIRED", "PENDING_APPROVAL"].includes(s.status)).length}
          icon={<ShieldAlert className="h-4 w-4" />}
          accent="amber"
        />
        <KPIStatCard label="Đã hoàn tất" value={sessions.filter((s) => s.status === "COMPLETED").length} icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Độ chính xác tồn kho (IRA)" value={avgIra} icon={<QrCode className="h-4 w-4" />} accent="teal" />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-1 shadow-subtle">
          {[
            { id: "sessions", label: "Phiên kiểm kê" },
            { id: "plans", label: "Kế hoạch định kỳ" },
            { id: "scans", label: "Nhật ký quét Barcode/QR" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as "sessions" | "plans" | "scans")}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                tab === t.id
                  ? "bg-indigo-700 text-white dark:bg-indigo-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab === "sessions" && (
          <FilterToolbar>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-base w-48">
              <option value="">Tất cả trạng thái</option>
              <option value="DRAFT">DRAFT</option>
              <option value="IN_PROGRESS">IN_PROGRESS</option>
              <option value="RECOUNT_REQUIRED">RECOUNT_REQUIRED</option>
              <option value="PENDING_APPROVAL">PENDING_APPROVAL</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="CANCELLED">CANCELLED</option>
            </select>
          </FilterToolbar>
        )}
      </div>

      {tab === "sessions" && (
        <DataTable
          columns={sessionCols}
          data={sessions}
          rowKey={(r) => r.id}
          loading={sessionsQ.isLoading}
          error={sessionsQ.error instanceof Error ? sessionsQ.error.message : null}
          onRetry={() => void sessionsQ.refetch()}
        />
      )}

      {tab === "plans" && (
        <DataTable
          columns={planCols}
          data={plansQ.data?.data ?? []}
          rowKey={(r) => r.id}
          loading={plansQ.isLoading}
          error={plansQ.error instanceof Error ? plansQ.error.message : null}
          onRetry={() => void plansQ.refetch()}
        />
      )}

      {tab === "scans" && (
        <DataTable
          columns={scanCols}
          data={scansQ.data?.data ?? []}
          rowKey={(r) => r.id}
          loading={scansQ.isLoading}
          error={scansQ.error instanceof Error ? scansQ.error.message : null}
          onRetry={() => void scansQ.refetch()}
        />
      )}

      <Drawer
        open={Boolean(activeSessionId)}
        title={`Phiên kiểm kê ${activeDetail?.session_code ?? ""}`}
        subtitle={activeDetail ? `${activeDetail.warehouse_code ?? ""} • ${activeDetail.status}` : undefined}
        onClose={() => setActiveSessionId(null)}
      >
        {activeDetail && (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <StatusBadge value={activeDetail.status} />
                {activeDetail.blind_redacted && (
                  <span className="inline-flex items-center gap-1 rounded bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                    <EyeOff className="h-3 w-3" /> Đếm mù (Ẩn tồn sổ sách)
                  </span>
                )}
              </div>
              <div className="flex gap-1.5">
                {activeDetail.status === "DRAFT" && hasPermission("inventory:adjust_request") && (
                  <button
                    onClick={() => sessionActionMut.mutate({ id: activeDetail.id, action: "start" })}
                    className="btn-primary px-2.5 py-1 text-xs"
                  >
                    <Play className="h-3.5 w-3.5" /> Bắt đầu phiên
                  </button>
                )}
                {activeDetail.status === "PENDING_APPROVAL" && hasPermission("inventory:adjust_approve") && (
                  <button
                    onClick={() => sessionActionMut.mutate({ id: activeDetail.id, action: "approve" })}
                    className="btn-primary px-2.5 py-1 text-xs"
                  >
                    <Check className="h-3.5 w-3.5" /> Phê duyệt &amp; Chốt sổ
                  </button>
                )}
              </div>
            </div>

            {activeDetail.ira.ira_tolerance_pct !== null && (
              <div className="grid grid-cols-2 gap-2 rounded-lg bg-slate-50 p-3 dark:bg-slate-800/50">
                <div>
                  <p className="text-[11px] text-slate-500">IRA Khớp tuyệt đối</p>
                  <p className="font-mono text-sm font-bold text-emerald-600">{activeDetail.ira.ira_exact_pct}%</p>
                </div>
                <div>
                  <p className="text-[11px] text-slate-500">IRA Trong dung sai</p>
                  <p className="font-mono text-sm font-bold text-indigo-600">{activeDetail.ira.ira_tolerance_pct}%</p>
                </div>
              </div>
            )}

            <div className="space-y-3">
              {activeDetail.lines.map((ln) => {
                const canCount =
                  ["IN_PROGRESS", "RECOUNT_REQUIRED"].includes(activeDetail.status) &&
                  ln.status === "PENDING" &&
                  hasPermission("inventory:adjust_request");
                const canRecount =
                  ["IN_PROGRESS", "RECOUNT_REQUIRED"].includes(activeDetail.status) &&
                  ln.status === "RECOUNT_REQUIRED" &&
                  hasPermission("inventory:adjust_request");

                return (
                  <div key={ln.id} className="space-y-2 rounded-lg border border-[var(--border-hairline)] p-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-mono font-semibold text-slate-900 dark:text-white">
                          Bin: {ln.bin_code} • Lô: {ln.batch_code}
                        </p>
                        <p className="text-[11px] text-slate-500">
                          {ln.sku} — {ln.product_name}
                        </p>
                      </div>
                      <div className="flex items-center gap-1.5">
                        {ln.verified_by_scan && (
                          <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700">
                            QR OK
                          </span>
                        )}
                        <StatusBadge value={ln.status} />
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-3 text-[11px] tabular-nums text-slate-600 dark:text-slate-300">
                      <span>
                        Sổ sách:{" "}
                        <strong>{ln.system_qty_snapshot !== null ? formatQty(ln.system_qty_snapshot) : "Ẩn (Blind)"}</strong>
                      </span>
                      {ln.counted_qty !== null && (
                        <span>
                          Đếm lần 1: <strong>{formatQty(ln.counted_qty)}</strong>
                        </span>
                      )}
                      {ln.recount_qty !== null && (
                        <span>
                          Đếm lại: <strong>{formatQty(ln.recount_qty)}</strong>
                        </span>
                      )}
                      {ln.variance_qty !== null && (
                        <span className={Number(ln.variance_qty) !== 0 ? "font-semibold text-amber-600" : "text-emerald-600"}>
                          Lệch: {Number(ln.variance_qty) > 0 ? `+${formatQty(ln.variance_qty)}` : formatQty(ln.variance_qty)}
                        </span>
                      )}
                    </div>

                    {(canCount || canRecount) && (
                      <div className="space-y-2 border-t border-[var(--border-hairline)] pt-2">
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          <ScanInput
                            value={lineScanBin[ln.id] ?? ""}
                            onChange={(v) => setLineScanBin((prev) => ({ ...prev, [ln.id]: v }))}
                            warehouseId={activeDetail.warehouse_id}
                            expectedType="BIN"
                            placeholder={`Quét QR Bin (${ln.bin_code})...`}
                          />
                          <ScanInput
                            value={lineScanBatch[ln.id] ?? ""}
                            onChange={(v) => setLineScanBatch((prev) => ({ ...prev, [ln.id]: v }))}
                            warehouseId={activeDetail.warehouse_id}
                            expectedType="BATCH"
                            placeholder={`Quét Batch QR (${ln.batch_code})...`}
                          />
                        </div>
                        <div className="flex items-center gap-2">
                          <input
                            type="number"
                            min="0"
                            step="0.001"
                            placeholder={canRecount ? "Nhập SL đếm lại..." : "Nhập SL thực đếm..."}
                            value={lineQty[ln.id] ?? ""}
                            onChange={(e) => setLineQty((prev) => ({ ...prev, [ln.id]: e.target.value }))}
                            className="input-base flex-1 font-mono"
                          />
                          <button
                            type="button"
                            disabled={submitLineMut.isPending || !(lineQty[ln.id] ?? "").trim()}
                            onClick={() =>
                              submitLineMut.mutate({
                                sessionId: activeDetail.id,
                                lineId: ln.id,
                                mode: canRecount ? "recount" : "count",
                                qty: lineQty[ln.id] ?? "0",
                                binCode: lineScanBin[ln.id],
                                batchCode: lineScanBatch[ln.id],
                              })
                            }
                            className="btn-primary px-3 py-1.5 text-xs"
                          >
                            {canRecount ? (
                              <>
                                <RefreshCw className="h-3.5 w-3.5" /> Gửi đếm lại
                              </>
                            ) : (
                              "Gửi SL đếm"
                            )}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </Drawer>

      <Modal open={planOpen} title="Tạo Kế hoạch Kiểm kê Định kỳ" onClose={() => setPlanOpen(false)}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createPlanMut.mutate();
          }}
          className="space-y-4"
        >
          <FormField label="Nhà kho" required>
            <select value={planWhId} onChange={(e) => setPlanWhId(e.target.value)} className="input-base" required>
              <option value="">Chọn kho...</option>
              {whQ.data?.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </select>
          </FormField>
          <FormField label="Tên kế hoạch" required>
            <input value={planName} onChange={(e) => setPlanName(e.target.value)} className="input-base" placeholder="VD: Kiểm kê xoay vòng nhóm A hàng tháng" required />
          </FormField>
          <FormField label="Chiến lược">
            <select value={planStrategy} onChange={(e) => setPlanStrategy(e.target.value)} className="input-base">
              <option value="ABC_ROTATION">ABC_ROTATION (Ưu tiên hàng giá trị cao)</option>
              <option value="ZONE">ZONE (Theo khu vực)</option>
              <option value="RANDOM">RANDOM (Lấy mẫu ngẫu nhiên)</option>
              <option value="ZERO_BALANCE">ZERO_BALANCE (Xác nhận tồn bằng 0)</option>
              <option value="EXCEPTION">EXCEPTION (Ngoại lệ)</option>
            </select>
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField label="Dung sai %">
              <input type="number" min="0" step="0.1" value={planTolPct} onChange={(e) => setPlanTolPct(e.target.value)} className="input-base font-mono" />
            </FormField>
            <FormField label="Dung sai VND">
              <input type="number" min="0" step="10000" value={planTolVnd} onChange={(e) => setPlanTolVnd(e.target.value)} className="input-base font-mono" />
            </FormField>
          </div>
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={planBlind} onChange={(e) => setPlanBlind(e.target.checked)} />
            <span>Bật chế độ đếm mù (Ẩn số liệu sổ sách với nhân viên kiểm kê)</span>
          </label>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setPlanOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createPlanMut.isPending} className="btn-primary">Tạo kế hoạch</button>
          </div>
        </form>
      </Modal>

      <Modal open={sessionOpen} title="Khởi tạo Phiên Kiểm kê (Cycle Count Session)" onClose={() => setSessionOpen(false)}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createSessionMut.mutate();
          }}
          className="space-y-4"
        >
          <FormField label="Nhà kho" required>
            <select value={sessWhId} onChange={(e) => setSessWhId(e.target.value)} className="input-base" required>
              <option value="">Chọn kho...</option>
              {whQ.data?.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </select>
          </FormField>
          <FormField label="Theo kế hoạch (tùy chọn)">
            <select value={sessPlanId} onChange={(e) => setSessPlanId(e.target.value)} className="input-base">
              <option value="">Kiểm kê đột xuất (không gắn kế hoạch)</option>
              {plansQ.data?.data
                ?.filter((p) => !sessWhId || p.warehouse_id === sessWhId)
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.plan_code} — {p.name}
                  </option>
                ))}
            </select>
          </FormField>
          <FormField label="Số dòng tồn tối đa">
            <input type="number" min="1" max="200" value={sessMaxLines} onChange={(e) => setSessMaxLines(e.target.value)} className="input-base font-mono" />
          </FormField>
          <div className="space-y-2 text-xs">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={sessBlind} onChange={(e) => setSessBlind(e.target.checked)} />
              <span>Đếm mù (Blind Count)</span>
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={sessFreeze} onChange={(e) => setSessFreeze(e.target.checked)} />
              <span>Tạm khóa Bin (Freeze Bins) trong lúc đếm</span>
            </label>
          </div>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setSessionOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createSessionMut.isPending} className="btn-primary">Tạo phiên</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

