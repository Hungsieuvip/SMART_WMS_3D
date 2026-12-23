import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, Check, CheckCheck, CheckCircle2, Eye } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Drawer, FilterToolbar, KPIStatCard, PageHeader, SearchInput } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateTimeVN } from "@/utils/formatters";

interface AlertRow {
  id: string;
  alert_code: string;
  alert_type: string;
  severity: string;
  title: string;
  message: string;
  status: string;
  is_read?: boolean;
  created_at: string;
}

export const NotificationsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<AlertRow | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["alerts", statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : "";
      return apiRequest<AlertRow[]>(`/alerts${q}`);
    },
  });

  const actionMut = useMutation({
    mutationFn: async ({ id, action }: { id: string; action: "acknowledge" | "resolve" }) =>
      apiRequest(`/alerts/${id}/${action}`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã cập nhật trạng thái cảnh báo");
      void qc.invalidateQueries({ queryKey: ["alerts"] });
      void qc.invalidateQueries({ queryKey: ["header-open-alerts"] });
      void qc.invalidateQueries({ queryKey: ["alerts-unread-count"] });
    },
    onError: (err) => toast("error", "Lỗi", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rows = data?.data ?? [];
  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (severityFilter && r.severity !== severityFilter) return false;
      if (!q) return true;
      return (
        r.alert_code.toLowerCase().includes(q) ||
        r.title.toLowerCase().includes(q) ||
        r.message.toLowerCase().includes(q)
      );
    });
  }, [rows, severityFilter, search]);

  const metrics = useMemo(() => {
    const openCount = rows.filter((r) => r.status === "OPEN").length;
    const criticalCount = rows.filter((r) => ["CRITICAL", "HIGH"].includes(r.severity) && r.status !== "RESOLVED").length;
    const resolvedCount = rows.filter((r) => r.status === "RESOLVED").length;
    return { openCount, criticalCount, resolvedCount };
  }, [rows]);

  const columns: Column<AlertRow>[] = [
    {
      key: "code",
      header: "Mã cảnh báo",
      render: (r) => <span className="font-mono text-xs font-semibold text-slate-900 dark:text-white">{r.alert_code}</span>,
    },
    { key: "sev", header: "Mức độ", render: (r) => <StatusBadge value={r.severity} /> },
    {
      key: "title",
      header: "Nội dung cảnh báo",
      render: (r) => (
        <div className="max-w-md">
          <p className="text-xs font-semibold text-slate-900 dark:text-white">{r.title}</p>
          <p className="mt-0.5 line-clamp-1 text-xs text-slate-500 dark:text-slate-400">{r.message}</p>
        </div>
      ),
    },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "time",
      header: "Thời điểm",
      render: (r) => <span className="text-xs text-slate-500 tabular-nums">{formatDateTimeVN(r.created_at)}</span>,
    },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) => (
        <div className="flex items-center justify-end gap-1.5">
          <button type="button" onClick={() => setSelected(r)} className="btn-ghost px-2 py-1 text-xs" title="Xem chi tiết">
            <Eye className="h-3.5 w-3.5" />
          </button>
          {r.status === "OPEN" && hasPermission("alert:acknowledge") && (
            <button onClick={() => actionMut.mutate({ id: r.id, action: "acknowledge" })} className="btn-secondary px-2 py-1 text-xs">
              <Check className="h-3.5 w-3.5" /> Đã xem
            </button>
          )}
          {r.status !== "RESOLVED" && hasPermission("alert:resolve") && (
            <button onClick={() => actionMut.mutate({ id: r.id, action: "resolve" })} className="btn-primary px-2 py-1 text-xs">
              <CheckCheck className="h-3.5 w-3.5" /> Đóng
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Trung tâm Thông báo & Cảnh báo"
        subtitle="Cảnh báo tồn thấp, cận hạn, hết hạn, QC lỗi, thu hồi lô và hao hụt điều chuyển"
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Đang mở (OPEN)" value={metrics.openCount} hint="Cần nhân sự xác nhận" icon={<Bell className="h-4 w-4" />} accent="amber" />
        <KPIStatCard label="Nghiêm trọng chưa đóng" value={metrics.criticalCount} hint="CRITICAL & HIGH" icon={<AlertTriangle className="h-4 w-4" />} accent="red" />
        <KPIStatCard label="Đã xử lý (RESOLVED)" value={metrics.resolvedCount} hint="Hoàn tất khắc phục" icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
      </div>

      <FilterToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="Tìm theo mã, tiêu đề hoặc nội dung..." className="w-full sm:w-72" />
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-base w-full sm:w-44">
          <option value="">Tất cả trạng thái</option>
          <option value="OPEN">OPEN</option>
          <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
          <option value="RESOLVED">RESOLVED</option>
        </select>
        <select value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)} className="input-base w-full sm:w-40">
          <option value="">Tất cả mức độ</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="WARNING">WARNING</option>
          <option value="INFO">INFO</option>
        </select>
        {(search || statusFilter || severityFilter) && (
          <button
            type="button"
            onClick={() => {
              setSearch("");
              setStatusFilter("");
              setSeverityFilter("");
            }}
            className="btn-ghost text-xs"
          >
            Xóa bộ lọc
          </button>
        )}
      </FilterToolbar>

      <DataTable
        columns={columns}
        data={filteredRows}
        rowKey={(r) => r.id}
        loading={isLoading}
        error={error instanceof Error ? error.message : null}
        onRetry={() => void refetch()}
        emptyTitle="Không có cảnh báo nào"
        emptyDescription="Hệ thống đang hoạt động ổn định trong bộ lọc đã chọn."
      />

      <Drawer
        open={Boolean(selected)}
        title={selected ? selected.alert_code : ""}
        subtitle={selected?.alert_type}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <StatusBadge value={selected.severity} />
              <StatusBadge value={selected.status} />
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-800/40">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">{selected.title}</h3>
              <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-300">{selected.message}</p>
              <p className="mt-3 text-[11px] text-slate-400">Ghi nhận lúc: {formatDateTimeVN(selected.created_at)}</p>
            </div>
            <div className="flex gap-2">
              {selected.status === "OPEN" && hasPermission("alert:acknowledge") && (
                <button
                  onClick={() => {
                    actionMut.mutate({ id: selected.id, action: "acknowledge" });
                    setSelected(null);
                  }}
                  className="btn-secondary flex-1"
                >
                  <Check className="h-4 w-4" /> Đánh dấu Đã xem
                </button>
              )}
              {selected.status !== "RESOLVED" && hasPermission("alert:resolve") && (
                <button
                  onClick={() => {
                    actionMut.mutate({ id: selected.id, action: "resolve" });
                    setSelected(null);
                  }}
                  className="btn-primary flex-1"
                >
                  <CheckCheck className="h-4 w-4" /> Đóng cảnh báo
                </button>
              )}
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
};
