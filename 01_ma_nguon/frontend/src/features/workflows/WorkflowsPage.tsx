import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock,
  Download,
  FileSpreadsheet,
  GitPullRequest,
  Play,
  Plus,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { apiDownloadBlob, apiRequest } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { Modal, PageHeader } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { EmptyState, LoadingState } from "@/components/ui/StateViews";
import { formatDateTimeVN, formatQty, formatVND } from "@/utils/formatters";

interface ApprovalStepRow {
  id: string;
  step_level: number;
  required_role_code: string;
  status: string;
  decider_name: string | null;
  decision_note: string | null;
}
interface ApprovalRequestRow {
  id: string;
  entity_type: string;
  entity_code: string;
  current_level: number;
  total_levels: number;
  status: string;
  amount_vnd: string;
  requester_name: string | null;
  summary: string | null;
  created_at: string;
  steps: ApprovalStepRow[];
}
interface ApprovalRuleRow {
  id: string;
  name: string;
  entity_type: string;
  min_amount_vnd: string;
  max_amount_vnd: string | null;
  required_levels: Array<{ level: number; role: string }>;
  priority: number;
  is_active: boolean;
}
interface ExceptionRow {
  id: string;
  exception_code: string;
  exception_type: string;
  severity: string;
  warehouse_code: string | null;
  batch_code: string | null;
  bin_code: string | null;
  affected_qty: string;
  title: string;
  status: string;
  disposition: string | null;
  created_at: string;
}
interface SlaDashboardResp {
  summary: {
    total_tracked: number;
    on_track: number;
    at_risk: number;
    breached: number;
    met: number;
    compliance_pct: number;
  };
  active_items: Array<{
    id: string;
    policy_name: string;
    entity_type: string;
    entity_code: string;
    status: string;
    escalation_level: number;
    remaining_minutes: number;
    due_at: string;
  }>;
}
interface ScheduledReportRow {
  id: string;
  name: string;
  report_type: string;
  format: string;
  cron_expression: string;
  is_active: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
}
interface ScheduledReportRunRow {
  id: string;
  status: string;
  file_name: string | null;
  row_count: number;
  file_size_bytes: number;
  started_at: string;
}

type TabKey = "APPROVALS" | "RULES" | "EXCEPTIONS" | "SLA" | "REPORTS";

export const WorkflowsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();

  const [tab, setTab] = useState<TabKey>("APPROVALS");
  const [rejectTarget, setRejectTarget] = useState<ApprovalRequestRow | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  // Exception create & resolve modals
  const [excModalOpen, setExcModalOpen] = useState(false);
  const [excType, setExcType] = useState("SHORT_PICK");
  const [excSeverity, setExcSeverity] = useState("HIGH");
  const [excTitle, setExcTitle] = useState("");
  const [excQty, setExcQty] = useState("0");

  const [resolveExc, setResolveExc] = useState<ExceptionRow | null>(null);
  const [disposition, setDisposition] = useState("RECOUNT");
  const [resolveNotes, setResolveNotes] = useState("");

  // Scheduled report create & runs drawer
  const [repModalOpen, setRepModalOpen] = useState(false);
  const [repName, setRepName] = useState("Báo cáo tồn kho đầu tuần");
  const [repType, setRepType] = useState("BC01_INVENTORY_SUMMARY");
  const [repFormat, setRepFormat] = useState<"xlsx" | "pdf">("xlsx");
  const [repCron, setRepCron] = useState("0 7 * * 1");
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);

  const approvalsQ = useQuery({
    queryKey: ["approvals-pending"],
    queryFn: async () => (await apiRequest<ApprovalRequestRow[]>("/approvals/pending?status=PENDING")).data,
  });
  const rulesQ = useQuery({
    queryKey: ["approval-rules"],
    queryFn: async () => (await apiRequest<ApprovalRuleRow[]>("/approval-rules")).data,
  });
  const exceptionsQ = useQuery({
    queryKey: ["operational-exceptions"],
    queryFn: async () => (await apiRequest<ExceptionRow[]>("/exceptions")).data,
  });
  const slaQ = useQuery({
    queryKey: ["sla-dashboard"],
    queryFn: async () => (await apiRequest<SlaDashboardResp>("/sla/dashboard")).data,
  });
  const reportsQ = useQuery({
    queryKey: ["scheduled-reports"],
    queryFn: async () => (await apiRequest<ScheduledReportRow[]>("/scheduled-reports")).data,
  });
  const runsQ = useQuery({
    queryKey: ["scheduled-report-runs", selectedReportId],
    queryFn: async () =>
      (await apiRequest<ScheduledReportRunRow[]>(`/scheduled-reports/${selectedReportId}/runs`)).data,
    enabled: Boolean(selectedReportId),
  });

  const invalidateAll = () => {
    void qc.invalidateQueries({ queryKey: ["approvals-pending"] });
    void qc.invalidateQueries({ queryKey: ["approval-rules"] });
    void qc.invalidateQueries({ queryKey: ["operational-exceptions"] });
    void qc.invalidateQueries({ queryKey: ["sla-dashboard"] });
    void qc.invalidateQueries({ queryKey: ["scheduled-reports"] });
    void qc.invalidateQueries({ queryKey: ["scheduled-report-runs"] });
  };

  const approveMut = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/approvals/${id}/approve`, { method: "POST", body: JSON.stringify({ note: "Đã duyệt" }) }),
    onSuccess: () => {
      toast("success", "Đã phê duyệt bước hiện tại.");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Không thể phê duyệt"),
  });

  const rejectMut = useMutation({
    mutationFn: () => {
      if (!rejectTarget) throw new Error("Thiếu hồ sơ");
      return apiRequest(`/approvals/${rejectTarget.id}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason: rejectReason }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã từ chối hồ sơ phê duyệt.");
      setRejectTarget(null);
      setRejectReason("");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi từ chối phê duyệt"),
  });

  const createExcMut = useMutation({
    mutationFn: () =>
      apiRequest("/exceptions", {
        method: "POST",
        body: JSON.stringify({
          exception_type: excType,
          severity: excSeverity,
          title: excTitle,
          affected_qty: Number(excQty),
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã ghi nhận ngoại lệ vận hành mới.");
      setExcModalOpen(false);
      setExcTitle("");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi tạo ngoại lệ"),
  });

  const resolveExcMut = useMutation({
    mutationFn: () => {
      if (!resolveExc) throw new Error("Thiếu ngoại lệ");
      return apiRequest(`/exceptions/${resolveExc.id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ disposition, resolution_notes: resolveNotes }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã xử lý và đóng ngoại lệ vận hành.");
      setResolveExc(null);
      setResolveNotes("");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi xử lý ngoại lệ"),
  });

  const createRepMut = useMutation({
    mutationFn: () =>
      apiRequest("/scheduled-reports", {
        method: "POST",
        body: JSON.stringify({
          name: repName,
          report_type: repType,
          format: repFormat,
          cron_expression: repCron,
          recipient_emails: [],
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo lịch xuất báo cáo tự động.");
      setRepModalOpen(false);
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi tạo lịch báo cáo"),
  });

  const runRepMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/scheduled-reports/${id}/run-now`, { method: "POST" }),
    onSuccess: (_data, id) => {
      toast("success", "Đã xuất báo cáo thành công. Bạn có thể tải xuống ngay.");
      setSelectedReportId(id);
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi chạy báo cáo"),
  });

  const handleDownloadRun = async (run: ScheduledReportRunRow) => {
    try {
      await apiDownloadBlob(`/scheduled-reports/runs/${run.id}/download`, run.file_name || "report.xlsx");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Không thể tải tệp báo cáo");
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Tự động hóa Quy trình — Phê duyệt, Ngoại lệ, SLA & Báo cáo định kỳ"
        subtitle="Quản trị phê duyệt đa cấp (Maker-Checker), hàng đợi xử lý ngoại lệ, giám sát SLA leo thang và báo cáo tự động."
      />

      {/* Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2 dark:border-slate-800">
        {(
          [
            { key: "APPROVALS", label: `Hộp thư Phê duyệt (${approvalsQ.data?.length ?? 0})`, icon: GitPullRequest },
            { key: "RULES", label: "Quy tắc Phê duyệt", icon: ShieldAlert },
            { key: "EXCEPTIONS", label: `Ngoại lệ Vận hành (${exceptionsQ.data?.length ?? 0})`, icon: AlertTriangle },
            { key: "SLA", label: "Giám sát SLA", icon: Clock },
            { key: "REPORTS", label: "Báo cáo Định kỳ", icon: CalendarClock },
          ] as const
        ).map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition ${
              tab === key
                ? "bg-brand-600 text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300"
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: APPROVAL INBOX */}
      {tab === "APPROVALS" && (
        <div className="space-y-3">
          {approvalsQ.isLoading ? (
            <LoadingState />
          ) : (approvalsQ.data ?? []).length === 0 ? (
            <EmptyState
              title="Không có yêu cầu nào đang chờ bạn phê duyệt"
              description="Các hồ sơ PR/PO/Điều chỉnh thuộc vai trò của bạn (khác người tạo) sẽ hiển thị tại đây."
            />
          ) : (
            (approvalsQ.data ?? []).map((req) => (
              <div
                key={req.id}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-slate-900 dark:text-slate-100">{req.entity_code}</span>
                      <StatusBadge value={req.entity_type} />
                      <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                        Cấp {req.current_level}/{req.total_levels}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-slate-600 dark:text-slate-300">{req.summary}</div>
                    <div className="mt-1 text-[11px] text-slate-500">
                      Giá trị: <strong>{formatVND(req.amount_vnd)}</strong> · Người đề xuất:{" "}
                      {req.requester_name ?? "—"} · {formatDateTimeVN(req.created_at)}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => approveMut.mutate(req.id)}
                      disabled={approveMut.isPending}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Phê duyệt
                    </button>
                    <button
                      type="button"
                      onClick={() => setRejectTarget(req)}
                      className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Từ chối
                    </button>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-2.5 text-[11px] dark:border-slate-800">
                  {req.steps.map((st) => (
                    <span
                      key={st.id}
                      className={`rounded-md border px-2 py-1 ${
                        st.status === "APPROVED"
                          ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300"
                          : st.step_level === req.current_level
                          ? "border-brand-400 bg-brand-50 text-brand-800 dark:border-brand-800 dark:bg-brand-950/40 dark:text-brand-200"
                          : "border-slate-200 text-slate-500 dark:border-slate-700"
                      }`}
                    >
                      Cấp {st.step_level}: {st.required_role_code} ({st.status})
                    </span>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {/* TAB 2: APPROVAL RULES */}
      {tab === "RULES" && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                <tr>
                  <th className="py-2 pr-3">Tên quy tắc</th>
                  <th className="py-2 pr-3">Loại chứng từ</th>
                  <th className="py-2 pr-3 text-right">Ngưỡng giá trị (VND)</th>
                  <th className="py-2 pr-3">Chuỗi cấp duyệt</th>
                  <th className="py-2">Trạng thái</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {(rulesQ.data ?? []).map((r) => (
                  <tr key={r.id}>
                    <td className="py-2.5 pr-3 font-semibold">{r.name}</td>
                    <td className="py-2.5 pr-3">{r.entity_type}</td>
                    <td className="py-2.5 pr-3 text-right">
                      {formatVND(r.min_amount_vnd)} –{" "}
                      {r.max_amount_vnd ? formatVND(r.max_amount_vnd) : "Không giới hạn"}
                    </td>
                    <td className="py-2.5 pr-3">
                      {r.required_levels.map((lv) => `C${lv.level}: ${lv.role}`).join(" → ")}
                    </td>
                    <td className="py-2.5">
                      <StatusBadge value={r.is_active ? "ACTIVE" : "INACTIVE"} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: OPERATIONAL EXCEPTIONS */}
      {tab === "EXCEPTIONS" && (
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => setExcModalOpen(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700"
            >
              <Plus className="h-3.5 w-3.5" /> Ghi nhận Ngoại lệ
            </button>
          </div>
          {(exceptionsQ.data ?? []).length === 0 ? (
            <EmptyState title="Chưa có ngoại lệ vận hành nào" />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                  <tr>
                    <th className="py-2 pr-3">Mã / Tiêu đề</th>
                    <th className="py-2 pr-3">Loại</th>
                    <th className="py-2 pr-3">Mức độ</th>
                    <th className="py-2 pr-3 text-right">SL ảnh hưởng</th>
                    <th className="py-2 pr-3">Trạng thái / Hướng xử lý</th>
                    <th className="py-2 text-right">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {(exceptionsQ.data ?? []).map((e) => (
                    <tr key={e.id}>
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold">{e.exception_code}</div>
                        <div className="text-[11px] text-slate-500">{e.title}</div>
                      </td>
                      <td className="py-2.5 pr-3">{e.exception_type}</td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge value={e.severity} />
                      </td>
                      <td className="py-2.5 pr-3 text-right">{formatQty(e.affected_qty)}</td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge value={e.status} />{" "}
                        {e.disposition && <span className="ml-1 text-[11px] font-medium">({e.disposition})</span>}
                      </td>
                      <td className="py-2.5 text-right">
                        {e.status !== "RESOLVED" && e.status !== "CLOSED" && hasPermission("workflow:manage") && (
                          <button
                            type="button"
                            onClick={() => setResolveExc(e)}
                            className="rounded-md bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                          >
                            Xử lý
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB 4: SLA DASHBOARD */}
      {tab === "SLA" && slaQ.data && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Tuân thủ SLA</div>
              <div className="mt-1 text-2xl font-bold text-emerald-600">{slaQ.data.summary.compliance_pct}%</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Đúng hạn (ON_TRACK)</div>
              <div className="mt-1 text-2xl font-bold text-brand-600">{slaQ.data.summary.on_track}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Cảnh báo (AT_RISK)</div>
              <div className="mt-1 text-2xl font-bold text-amber-600">{slaQ.data.summary.at_risk}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Vi phạm (BREACHED)</div>
              <div className="mt-1 text-2xl font-bold text-rose-600">{slaQ.data.summary.breached}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Hoàn thành đạt (MET)</div>
              <div className="mt-1 text-2xl font-bold text-slate-700 dark:text-slate-200">{slaQ.data.summary.met}</div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <h4 className="mb-3 text-sm font-semibold">Danh sách Hồ sơ đang theo dõi SLA</h4>
            {slaQ.data.active_items.length === 0 ? (
              <EmptyState title="Không có hồ sơ tồn đọng quá SLA" />
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                    <tr>
                      <th className="py-2 pr-3">Chính sách SLA</th>
                      <th className="py-2 pr-3">Chứng từ</th>
                      <th className="py-2 pr-3">Trạng thái</th>
                      <th className="py-2 pr-3">Cấp leo thang</th>
                      <th className="py-2 text-right">Còn lại (phút)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {slaQ.data.active_items.map((it) => (
                      <tr key={it.id}>
                        <td className="py-2 pr-3 font-medium">{it.policy_name}</td>
                        <td className="py-2 pr-3 font-semibold">{it.entity_code}</td>
                        <td className="py-2 pr-3">
                          <StatusBadge value={it.status} />
                        </td>
                        <td className="py-2 pr-3">Cấp {it.escalation_level}</td>
                        <td
                          className={`py-2 text-right font-semibold ${
                            it.remaining_minutes < 0 ? "text-rose-600" : "text-slate-700 dark:text-slate-200"
                          }`}
                        >
                          {it.remaining_minutes} phút
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 5: SCHEDULED REPORTS */}
      {tab === "REPORTS" && (
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-3 flex items-center justify-between">
              <h4 className="flex items-center gap-1.5 text-sm font-semibold">
                <FileSpreadsheet className="h-4 w-4 text-brand-600" />
                Lịch Báo cáo Tự động (Cron XLSX / PDF)
              </h4>
              {hasPermission("report:export") && (
                <button
                  type="button"
                  onClick={() => setRepModalOpen(true)}
                  className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700"
                >
                  <Plus className="h-3.5 w-3.5" /> Thêm Lịch Báo cáo
                </button>
              )}
            </div>
            {(reportsQ.data ?? []).length === 0 ? (
              <EmptyState title="Chưa có lịch xuất báo cáo định kỳ" />
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                    <tr>
                      <th className="py-2 pr-3">Tên cấu hình</th>
                      <th className="py-2 pr-3">Báo cáo / Định dạng</th>
                      <th className="py-2 pr-3">Cron</th>
                      <th className="py-2 pr-3">Lần chạy gần nhất</th>
                      <th className="py-2 text-right">Thao tác</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {(reportsQ.data ?? []).map((sr) => (
                      <tr key={sr.id}>
                        <td className="py-2.5 pr-3 font-semibold">{sr.name}</td>
                        <td className="py-2.5 pr-3">
                          {sr.report_type} ({sr.format.toUpperCase()})
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-[11px]">{sr.cron_expression}</td>
                        <td className="py-2.5 pr-3">
                          {sr.last_run_at ? formatDateTimeVN(sr.last_run_at) : "Chưa chạy"}
                        </td>
                        <td className="py-2.5 text-right">
                          <div className="inline-flex gap-1.5">
                            <button
                              type="button"
                              onClick={() => setSelectedReportId(sr.id)}
                              className="rounded-md border border-slate-300 px-2 py-1 text-[11px] font-medium dark:border-slate-700"
                            >
                              Lịch sử
                            </button>
                            {hasPermission("report:export") && (
                              <button
                                type="button"
                                onClick={() => runRepMut.mutate(sr.id)}
                                disabled={runRepMut.isPending}
                                className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                              >
                                <Play className="h-3 w-3" /> Chạy ngay
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {selectedReportId && (
            <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <h4 className="mb-2 text-sm font-semibold">Kho lưu trữ tệp đã xuất</h4>
              <div className="space-y-2">
                {(runsQ.data ?? []).map((run) => (
                  <div
                    key={run.id}
                    className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-800"
                  >
                    <div>
                      <div className="font-semibold">{run.file_name || "Đang xử lý"}</div>
                      <div className="text-[11px] text-slate-500">
                        {formatDateTimeVN(run.started_at)} · {run.row_count} dòng ·{" "}
                        {Math.round(run.file_size_bytes / 1024)} KB
                      </div>
                    </div>
                    {run.status === "SUCCESS" && (
                      <button
                        type="button"
                        onClick={() => void handleDownloadRun(run)}
                        className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-brand-700"
                      >
                        <Download className="h-3.5 w-3.5" /> Tải về
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* MODAL: REJECT APPROVAL */}
      <Modal open={Boolean(rejectTarget)} onClose={() => setRejectTarget(null)} title="Từ chối phê duyệt">
        <div className="space-y-3 text-xs">
          <div>
            Hồ sơ: <strong>{rejectTarget?.entity_code}</strong>
          </div>
          <textarea
            rows={3}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="Nhập lý do từ chối bắt buộc..."
            className="w-full rounded-lg border border-slate-300 p-2 dark:border-slate-700 dark:bg-slate-800"
          />
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setRejectTarget(null)} className="rounded-lg border px-3 py-1.5">
              Hủy
            </button>
            <button
              type="button"
              disabled={!rejectReason.trim() || rejectMut.isPending}
              onClick={() => rejectMut.mutate()}
              className="rounded-lg bg-rose-600 px-4 py-1.5 font-semibold text-white disabled:opacity-50"
            >
              Xác nhận Từ chối
            </button>
          </div>
        </div>
      </Modal>

      {/* MODAL: CREATE EXCEPTION */}
      <Modal open={excModalOpen} onClose={() => setExcModalOpen(false)} title="Ghi nhận Ngoại lệ vận hành">
        <div className="space-y-3 text-xs">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block font-medium">Loại ngoại lệ</label>
              <select
                value={excType}
                onChange={(e) => setExcType(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-2 py-2 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="SHORT_PICK">SHORT_PICK (Thiếu hàng khi lấy)</option>
                <option value="QC_FAIL">QC_FAIL (Không đạt QC)</option>
                <option value="TRANSFER_VARIANCE">TRANSFER_VARIANCE (Hao hụt vận chuyển)</option>
                <option value="OVER_RECEIPT">OVER_RECEIPT (Giao dư)</option>
                <option value="EXPIRED_STOCK">EXPIRED_STOCK (Hết hạn)</option>
                <option value="SCAN_MISMATCH">SCAN_MISMATCH (Sai mã quét)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-medium">Mức độ</label>
              <select
                value={excSeverity}
                onChange={(e) => setExcSeverity(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-2 py-2 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
          </div>
          <div>
            <label className="mb-1 block font-medium">Tiêu đề sự cố</label>
            <input
              type="text"
              value={excTitle}
              onChange={(e) => setExcTitle(e.target.value)}
              placeholder="VD: Phát hiện 5 thùng hư hỏng khi soạn đơn OUT-..."
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div>
            <label className="mb-1 block font-medium">Số lượng ảnh hưởng</label>
            <input
              type="number"
              min={0}
              value={excQty}
              onChange={(e) => setExcQty(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setExcModalOpen(false)} className="rounded-lg border px-3 py-1.5">
              Hủy
            </button>
            <button
              type="button"
              disabled={!excTitle.trim() || createExcMut.isPending}
              onClick={() => createExcMut.mutate()}
              className="rounded-lg bg-brand-600 px-4 py-1.5 font-semibold text-white"
            >
              Lưu Ngoại lệ
            </button>
          </div>
        </div>
      </Modal>

      {/* MODAL: RESOLVE EXCEPTION DISPOSITION */}
      <Modal
        open={Boolean(resolveExc)}
        onClose={() => setResolveExc(null)}
        title={`Xử lý Ngoại lệ ${resolveExc?.exception_code ?? ""}`}
      >
        <div className="space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-medium">Phương án xử lý (Disposition)</label>
            <select
              value={disposition}
              onChange={(e) => setDisposition(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="RECOUNT">RECOUNT — Kiểm đếm lại</option>
              <option value="REALLOCATE">REALLOCATE — Phân bổ lại vị trí/lô khác</option>
              <option value="REWORK">REWORK — Đóng gói/xử lý lại</option>
              <option value="RETURN_TO_VENDOR">RETURN_TO_VENDOR — Trả hàng nhà cung cấp</option>
              <option value="SCRAP">SCRAP — Hủy hàng hư hỏng</option>
              <option value="WRITE_OFF">WRITE_OFF — Xuất hủy hao hụt</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block font-medium">Ghi chú kết luận</label>
            <textarea
              rows={3}
              value={resolveNotes}
              onChange={(e) => setResolveNotes(e.target.value)}
              className="w-full rounded-lg border border-slate-300 p-2 dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setResolveExc(null)} className="rounded-lg border px-3 py-1.5">
              Hủy
            </button>
            <button
              type="button"
              onClick={() => resolveExcMut.mutate()}
              disabled={resolveExcMut.isPending}
              className="rounded-lg bg-emerald-600 px-4 py-1.5 font-semibold text-white"
            >
              Xác nhận Xử lý
            </button>
          </div>
        </div>
      </Modal>

      {/* MODAL: CREATE SCHEDULED REPORT */}
      <Modal open={repModalOpen} onClose={() => setRepModalOpen(false)} title="Tạo Lịch Báo cáo Định kỳ">
        <div className="space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-medium">Tên lịch báo cáo</label>
            <input
              type="text"
              value={repName}
              onChange={(e) => setRepName(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block font-medium">Mẫu báo cáo</label>
              <select
                value={repType}
                onChange={(e) => setRepType(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-2 py-2 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="BC01_INVENTORY_SUMMARY">BC01 — Tổng hợp Tồn kho</option>
                <option value="BC02_EXPIRY_RISK">BC02 — Rủi ro Hạn sử dụng</option>
                <option value="BC03_MOVEMENT_LEDGER">BC03 — Sổ cái Biến động</option>
                <option value="BC04_SUPPLIER_PERFORMANCE">BC04 — Hiệu suất NCC</option>
                <option value="BC05_SPACE_UTILIZATION">BC05 — Mức dùng Không gian</option>
                <option value="BC06_RECALL_TRACEABILITY">BC06 — Thu hồi & Truy xuất</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-medium">Định dạng</label>
              <select
                value={repFormat}
                onChange={(e) => setRepFormat(e.target.value as "xlsx" | "pdf")}
                className="w-full rounded-lg border border-slate-300 px-2 py-2 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="xlsx">Excel (.xlsx)</option>
                <option value="pdf">PDF UTF-8 (.pdf)</option>
              </select>
            </div>
          </div>
          <div>
            <label className="mb-1 block font-medium">Biểu thức Cron (UTC)</label>
            <input
              type="text"
              value={repCron}
              onChange={(e) => setRepCron(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 font-mono dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setRepModalOpen(false)} className="rounded-lg border px-3 py-1.5">
              Hủy
            </button>
            <button
              type="button"
              onClick={() => createRepMut.mutate()}
              disabled={createRepMut.isPending}
              className="rounded-lg bg-brand-600 px-4 py-1.5 font-semibold text-white"
            >
              Tạo Lịch
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
