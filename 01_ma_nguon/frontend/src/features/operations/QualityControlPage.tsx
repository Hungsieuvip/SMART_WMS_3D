import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Plus, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  FilterToolbar,
  FormField,
  KPIStatCard,
  Modal,
  PageHeader,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatQty } from "@/utils/formatters";

interface QcRow {
  id: string;
  inspection_code: string;
  batch_id: string;
  result: string;
  inspected_qty: string;
  passed_qty: string;
  failed_qty: string;
  overridden_by: string | null;
}

interface BatchOption {
  id: string;
  batch_code: string;
  initial_qty: string;
  status: string;
}

export const QualityControlPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [resultFilter, setResultFilter] = useState("");
  const [overrideTarget, setOverrideTarget] = useState<QcRow | null>(null);
  const [newResult, setNewResult] = useState("PASS");
  const [reason, setReason] = useState("");

  const [createOpen, setCreateOpen] = useState(false);
  const [batchId, setBatchId] = useState("");
  const [whId, setWhId] = useState("");
  const [inspectedQty, setInspectedQty] = useState("100");
  const [passedQty, setPassedQty] = useState("100");
  const [failedQty, setFailedQty] = useState("0");
  const [createResult, setCreateResult] = useState<"PASS" | "FAIL" | "CONDITIONAL_PASS">("PASS");
  const [notes, setNotes] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["qc-inspections", resultFilter],
    queryFn: async () => {
      const q = resultFilter ? `?result=${resultFilter}` : "";
      return apiRequest<QcRow[]>(`/qc-inspections${q}`);
    },
  });

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; name: string }>>("/warehouses")).data,
  });
  const pendingBatchesQ = useQuery({
    queryKey: ["batches-qc-candidates"],
    queryFn: async () => (await apiRequest<BatchOption[]>("/batches?page_size=50")).data,
    enabled: createOpen,
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/qc-inspections", {
        method: "POST",
        body: JSON.stringify({
          batch_id: batchId,
          warehouse_id: whId,
          reference_type: "INBOUND",
          inspected_qty: inspectedQty,
          passed_qty: passedQty,
          failed_qty: failedQty,
          result: createResult,
          notes: notes || null,
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã lập phiếu kiểm định QC & cập nhật tồn kho (BR-08)");
      setCreateOpen(false);
      setNotes("");
      void qc.invalidateQueries({ queryKey: ["qc-inspections"] });
      void qc.invalidateQueries({ queryKey: ["batches"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
    },
    onError: (err) => toast("error", "Không thể lập phiếu QC", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const overrideMut = useMutation({
    mutationFn: async () => {
      if (!overrideTarget) return;
      const total = overrideTarget.inspected_qty;
      return apiRequest(`/qc-inspections/${overrideTarget.id}/override`, {
        method: "POST",
        body: JSON.stringify({
          new_result: newResult,
          passed_qty: newResult === "PASS" ? total : "0",
          failed_qty: newResult === "FAIL" ? total : "0",
          override_reason: reason,
        }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã ghi đè kết quả QC (Maker–Checker)");
      setOverrideTarget(null);
      setReason("");
      void qc.invalidateQueries({ queryKey: ["qc-inspections"] });
      void qc.invalidateQueries({ queryKey: ["batches"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
    },
    onError: (err) => toast("error", "Không thể ghi đè QC", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rows = data?.data ?? [];
  const passCount = rows.filter((r) => r.result === "PASS" || r.result === "CONDITIONAL_PASS").length;
  const failCount = rows.filter((r) => r.result === "FAIL").length;

  const columns: Column<QcRow>[] = [
    { key: "code", header: "Mã phiếu QC", render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.inspection_code}</span> },
    { key: "insp", header: "SL kiểm", align: "right", render: (r) => formatQty(r.inspected_qty) },
    { key: "pass", header: "SL đạt", align: "right", render: (r) => <span className="font-semibold text-emerald-600 dark:text-emerald-400">{formatQty(r.passed_qty)}</span> },
    { key: "fail", header: "SL lỗi", align: "right", render: (r) => <span className="font-semibold text-red-600 dark:text-red-400">{formatQty(r.failed_qty)}</span> },
    { key: "res", header: "Kết luận", render: (r) => <StatusBadge value={r.result} /> },
    { key: "ovr", header: "Override", render: (r) => (r.overridden_by ? <StatusBadge value="WARNING" /> : <span className="text-slate-400">—</span>) },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) =>
        hasPermission("qc:override") ? (
          <button onClick={() => setOverrideTarget(r)} className="btn-secondary px-2.5 py-1 text-xs">
            <ShieldAlert className="h-3.5 w-3.5 text-amber-600" /> Override
          </button>
        ) : null,
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Kiểm soát Chất lượng (Quality Control)"
        subtitle="Cổng kiểm định QC (PASS / FAIL / CONDITIONAL_PASS) và ghi đè Maker–Checker (BR-08)"
        actions={
          hasPermission("qc:inspect") && (
            <button onClick={() => setCreateOpen(true)} className="btn-primary">
              <Plus className="h-4 w-4" /> Lập phiếu QC
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng phiếu kiểm định" value={rows.length} icon={<ShieldCheck className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đạt chuẩn (PASS)" value={passCount} icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Không đạt (FAIL)" value={failCount} icon={<XCircle className="h-4 w-4" />} accent="red" />
      </div>

      <FilterToolbar>
        <select value={resultFilter} onChange={(e) => setResultFilter(e.target.value)} className="input-base w-48">
          <option value="">Tất cả kết quả</option>
          <option value="PASS">PASS</option>
          <option value="CONDITIONAL_PASS">CONDITIONAL_PASS</option>
          <option value="FAIL">FAIL</option>
          <option value="PENDING">PENDING</option>
        </select>
      </FilterToolbar>

      <DataTable
        columns={columns}
        data={rows}
        rowKey={(r) => r.id}
        loading={isLoading}
        error={error instanceof Error ? error.message : null}
        onRetry={() => void refetch()}
      />

      <Modal open={createOpen} title="Lập phiếu Kiểm tra Chất lượng (QC)" onClose={() => setCreateOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-4">
          <FormField label="Lô hàng cần kiểm định" required>
            <select
              value={batchId}
              onChange={(e) => {
                setBatchId(e.target.value);
                const found = pendingBatchesQ.data?.find((b) => b.id === e.target.value);
                if (found) {
                  setInspectedQty(found.initial_qty);
                  setPassedQty(found.initial_qty);
                  setFailedQty("0");
                }
              }}
              className="input-base"
              required
            >
              <option value="">Chọn lô hàng...</option>
              {pendingBatchesQ.data?.map((b) => (
                <option key={b.id} value={b.id}>{b.batch_code} ({b.status} — SL {b.initial_qty})</option>
              ))}
            </select>
          </FormField>
          <FormField label="Kho kiểm định" required>
            <select value={whId} onChange={(e) => setWhId(e.target.value)} className="input-base" required>
              <option value="">Chọn kho...</option>
              {whQ.data?.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
            </select>
          </FormField>
          <FormField label="Kết luận QC" required>
            <select
              value={createResult}
              onChange={(e) => {
                const val = e.target.value as "PASS" | "FAIL" | "CONDITIONAL_PASS";
                setCreateResult(val);
                if (val === "PASS") { setPassedQty(inspectedQty); setFailedQty("0"); }
                if (val === "FAIL") { setPassedQty("0"); setFailedQty(inspectedQty); }
              }}
              className="input-base"
            >
              <option value="PASS">PASS (Giải phóng tồn khả dụng)</option>
              <option value="CONDITIONAL_PASS">CONDITIONAL_PASS (Đạt một phần)</option>
              <option value="FAIL">FAIL (Cách ly toàn bộ)</option>
            </select>
          </FormField>
          <div className="grid grid-cols-3 gap-2.5">
            <FormField label="SL kiểm" required><input type="number" min="0.001" step="0.001" value={inspectedQty} onChange={(e) => setInspectedQty(e.target.value)} className="input-base font-mono" required /></FormField>
            <FormField label="SL đạt" required><input type="number" min="0" step="0.001" value={passedQty} onChange={(e) => setPassedQty(e.target.value)} className="input-base font-mono" required /></FormField>
            <FormField label="SL lỗi" required><input type="number" min="0" step="0.001" value={failedQty} onChange={(e) => setFailedQty(e.target.value)} className="input-base font-mono" required /></FormField>
          </div>
          <FormField label="Ghi chú kiểm tra">
            <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} className="input-base" />
          </FormField>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setCreateOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">Lưu kết quả QC</button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(overrideTarget)} title={`Ghi đè kết quả QC — ${overrideTarget?.inspection_code ?? ""}`} onClose={() => setOverrideTarget(null)}>
        <form onSubmit={(e) => { e.preventDefault(); overrideMut.mutate(); }} className="space-y-4">
          <FormField label="Kết luận mới">
            <select value={newResult} onChange={(e) => setNewResult(e.target.value)} className="input-base">
              <option value="PASS">PASS</option>
              <option value="FAIL">FAIL</option>
            </select>
          </FormField>
          <FormField label="Lý do ghi đè (tối thiểu 10 ký tự)" required>
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} minLength={10} rows={3} className="input-base" required />
          </FormField>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setOverrideTarget(null)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={overrideMut.isPending} className="btn-danger">Xác nhận Override</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
