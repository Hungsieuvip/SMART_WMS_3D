import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Eye, FileSpreadsheet, Lock } from "lucide-react";
import { apiDownloadBlob, apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Drawer, FilterToolbar, PageHeader } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateTimeVN } from "@/utils/formatters";

interface AuditRow {
  id: string;
  sequence_no: number;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string;
  old_values?: Record<string, unknown> | null;
  new_values: Record<string, unknown> | null;
  created_at: string;
}

export const AuditLogsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const [page, setPage] = useState(1);
  const [entityType, setEntityType] = useState("");
  const [selected, setSelected] = useState<AuditRow | null>(null);
  const [exporting, setExporting] = useState<"" | "xlsx" | "pdf">("");

  const handleExport = async (fmt: "xlsx" | "pdf") => {
    setExporting(fmt);
    try {
      const p = new URLSearchParams({ format: fmt });
      if (entityType) p.set("entity_type", entityType);
      await apiDownloadBlob(`/audit-logs/export?${p.toString()}`, `Audit_Logs_Export.${fmt}`);
      toast("success", `Đã xuất nhật ký kiểm toán (${fmt.toUpperCase()})`);
    } catch (err) {
      toast("error", "Xuất nhật ký thất bại", err instanceof ApiClientError ? err.message : "Lỗi tải tệp");
    } finally {
      setExporting("");
    }
  };

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["audit-logs", page, entityType],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: "20" });
      if (entityType) p.set("entity_type", entityType);
      return apiRequest<AuditRow[]>(`/audit-logs?${p.toString()}`);
    },
  });

  const columns: Column<AuditRow>[] = [
    {
      key: "seq",
      header: "Seq",
      render: (r) => <span className="font-mono text-xs text-slate-400 tabular-nums">#{r.sequence_no}</span>,
    },
    { key: "role", header: "Vai trò", render: (r) => <StatusBadge value={r.actor_role} /> },
    {
      key: "act",
      header: "Hành động",
      render: (r) => <span className="font-mono text-xs font-semibold text-slate-900 dark:text-white">{r.action}</span>,
    },
    {
      key: "ent",
      header: "Đối tượng",
      render: (r) => <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700 dark:bg-slate-800 dark:text-slate-300">{r.entity_type}</span>,
    },
    {
      key: "val",
      header: "Dữ liệu ghi nhận",
      render: (r) => (
        <code className="block max-w-xs truncate font-mono text-[11px] text-slate-500 dark:text-slate-400">
          {r.new_values ? JSON.stringify(r.new_values) : "—"}
        </code>
      ),
    },
    {
      key: "time",
      header: "Thời gian",
      render: (r) => <span className="text-xs text-slate-500 tabular-nums">{formatDateTimeVN(r.created_at)}</span>,
    },
    {
      key: "inspect",
      header: "",
      align: "right",
      render: (r) => (
        <button type="button" onClick={() => setSelected(r)} className="btn-ghost px-2 py-1 text-xs">
          <Eye className="h-3.5 w-3.5" /> JSON
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Nhật ký Kiểm toán Bất biến (Audit Logs)"
        subtitle="Sổ cái kiểm toán Append-Only bảo vệ bằng PostgreSQL Trigger — chống sửa xóa (BR-04)"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {hasPermission("audit:export") && (
              <>
                <button
                  type="button"
                  disabled={exporting !== ""}
                  onClick={() => void handleExport("xlsx")}
                  className="btn-secondary text-xs"
                >
                  <FileSpreadsheet className="h-3.5 w-3.5" /> {exporting === "xlsx" ? "Đang xuất..." : "Xuất Excel"}
                </button>
                <button
                  type="button"
                  disabled={exporting !== ""}
                  onClick={() => void handleExport("pdf")}
                  className="btn-secondary text-xs"
                >
                  <Download className="h-3.5 w-3.5" /> {exporting === "pdf" ? "Đang xuất..." : "Xuất PDF"}
                </button>
              </>
            )}
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/60 dark:text-emerald-300">
              <Lock className="h-3.5 w-3.5" /> Append-Only Verified
            </span>
          </div>
        }
      />

      <FilterToolbar>
        <select
          value={entityType}
          onChange={(e) => {
            setEntityType(e.target.value);
            setPage(1);
          }}
          className="input-base w-full sm:w-60"
        >
          <option value="">Tất cả bảng nghiệp vụ</option>
          <option value="users">users</option>
          <option value="products">products</option>
          <option value="inbound_orders">inbound_orders</option>
          <option value="outbound_orders">outbound_orders</option>
          <option value="quality_inspections">quality_inspections</option>
          <option value="batch_recalls">batch_recalls</option>
          <option value="cycle_count_sessions">cycle_count_sessions</option>
          <option value="scan_verifications">scan_verifications</option>
          <option value="system_settings">system_settings</option>
        </select>
        {entityType && (
          <button
            type="button"
            onClick={() => {
              setEntityType("");
              setPage(1);
            }}
            className="btn-ghost text-xs"
          >
            Xóa bộ lọc
          </button>
        )}
      </FilterToolbar>

      <DataTable
        columns={columns}
        data={data?.data ?? []}
        rowKey={(r) => r.id}
        loading={isLoading}
        error={error instanceof Error ? error.message : null}
        onRetry={() => void refetch()}
        pagination={data?.meta.pagination}
        onPageChange={setPage}
      />

      <Drawer
        open={Boolean(selected)}
        title={selected ? `Bản ghi kiểm toán #${selected.sequence_no}` : ""}
        subtitle={selected ? `${selected.action} trên ${selected.entity_type}` : undefined}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-xs dark:border-slate-800 dark:bg-slate-800/40">
              <div>
                <p className="section-label">Vai trò thực hiện</p>
                <div className="mt-1"><StatusBadge value={selected.actor_role} /></div>
              </div>
              <div>
                <p className="section-label">Thời điểm</p>
                <p className="mt-1 font-medium tabular-nums text-slate-900 dark:text-white">{formatDateTimeVN(selected.created_at)}</p>
              </div>
              <div className="col-span-2">
                <p className="section-label">Entity ID</p>
                <p className="mt-1 font-mono text-[11px] text-slate-700 dark:text-slate-300">{selected.entity_id}</p>
              </div>
            </div>

            {selected.old_values && (
              <div>
                <p className="section-label mb-1.5">Giá trị trước (old_values)</p>
                <pre className="overflow-x-auto rounded-lg border border-slate-200 bg-slate-950 p-3.5 font-mono text-[11px] leading-relaxed text-amber-200 dark:border-slate-800">
                  {JSON.stringify(selected.old_values, null, 2)}
                </pre>
              </div>
            )}

            <div>
              <p className="section-label mb-1.5">Giá trị ghi nhận (new_values)</p>
              <pre className="overflow-x-auto rounded-lg border border-slate-200 bg-slate-950 p-3.5 font-mono text-[11px] leading-relaxed text-emerald-300 dark:border-slate-800">
                {selected.new_values ? JSON.stringify(selected.new_values, null, 2) : "null"}
              </pre>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
};
