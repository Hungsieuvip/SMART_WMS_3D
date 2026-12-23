import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, Check, CheckCircle2, ClipboardCheck, Clock, Lock, X } from "lucide-react";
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
  SearchInput,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateTimeVN, formatDateVN, formatQty } from "@/utils/formatters";

interface StockRow {
  id: string;
  bin_id: string;
  bin_code: string;
  sku: string;
  product_name: string;
  batch_id: string;
  batch_code: string;
  batch_status: string;
  expiry_date: string | null;
  qty_on_hand: string;
  qty_reserved: string;
  qty_quarantined: string;
  qty_available: string;
}

interface AdjustmentRow {
  id: string;
  adjustment_code: string;
  adjustment_type: string;
  system_qty: string;
  counted_qty: string;
  delta_qty: string;
  status: string;
  reason: string;
}

interface LedgerRow {
  id: string;
  sequence_no: number;
  batch_id: string;
  event_type: string;
  quantity_delta: string;
  reference_type: string;
  occurred_at: string;
}

export const InventoryPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"stocks" | "adjustments" | "ledger">("stocks");
  const [page, setPage] = useState(1);
  const [ledgerPage, setLedgerPage] = useState(1);
  const [search, setSearch] = useState("");
  const [adjTarget, setAdjTarget] = useState<StockRow | null>(null);
  const [countedQty, setCountedQty] = useState("");
  const [reason, setReason] = useState("");
  const [rejectTarget, setRejectTarget] = useState<AdjustmentRow | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  const stocksQ = useQuery({
    queryKey: ["inventory-stocks", page],
    queryFn: async () => apiRequest<StockRow[]>(`/inventory/stocks?page=${page}&page_size=15`),
    enabled: tab === "stocks",
  });

  const adjQ = useQuery({
    queryKey: ["inventory-adjustments"],
    queryFn: async () => apiRequest<AdjustmentRow[]>("/inventory/adjustments?page=1&page_size=20"),
    enabled: tab === "adjustments",
  });

  const ledgerQ = useQuery({
    queryKey: ["inventory-ledger", ledgerPage],
    queryFn: async () => apiRequest<LedgerRow[]>(`/inventory/ledger?page=${ledgerPage}&page_size=20`),
    enabled: tab === "ledger",
  });

  const createAdjMut = useMutation({
    mutationFn: async () =>
      apiRequest("/inventory/adjustments", {
        method: "POST",
        body: JSON.stringify({
          bin_id: adjTarget?.bin_id,
          batch_id: adjTarget?.batch_id,
          adjustment_type: "CYCLE_COUNT",
          counted_qty: countedQty,
          reason,
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã gửi phiếu điều chỉnh tồn kho (chờ phê duyệt)");
      setAdjTarget(null);
      setReason("");
      void qc.invalidateQueries({ queryKey: ["inventory-adjustments"] });
    },
    onError: (err) => toast("error", "Lỗi tạo điều chỉnh", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const approveAdjMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/inventory/adjustments/${id}/approve`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã phê duyệt & cập nhật sổ cái tồn kho");
      void qc.invalidateQueries({ queryKey: ["inventory-adjustments"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
      void qc.invalidateQueries({ queryKey: ["inventory-ledger"] });
    },
    onError: (err) => toast("error", "Không thể duyệt", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rejectAdjMut = useMutation({
    mutationFn: async ({ id, rejectNote }: { id: string; rejectNote: string }) =>
      apiRequest(`/inventory/adjustments/${id}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason: rejectNote }),
      }),
    onSuccess: () => {
      toast("info", "Đã từ chối phiếu điều chỉnh tồn kho");
      setRejectTarget(null);
      setRejectReason("");
      void qc.invalidateQueries({ queryKey: ["inventory-adjustments"] });
    },
    onError: (err) => toast("error", "Không thể từ chối", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const stockRows = stocksQ.data?.data ?? [];
  const filteredStocks = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return stockRows;
    return stockRows.filter(
      (s) =>
        s.bin_code.toLowerCase().includes(q) ||
        s.sku.toLowerCase().includes(q) ||
        s.batch_code.toLowerCase().includes(q) ||
        s.product_name.toLowerCase().includes(q)
    );
  }, [stockRows, search]);

  const pageOnHand = stockRows.reduce((a, b) => a + Number(b.qty_on_hand), 0);
  const pageAvail = stockRows.reduce((a, b) => a + Number(b.qty_available), 0);
  const pageRes = stockRows.reduce((a, b) => a + Number(b.qty_reserved), 0);
  const pageQuar = stockRows.reduce((a, b) => a + Number(b.qty_quarantined), 0);

  const stockCols: Column<StockRow>[] = [
    { key: "bin", header: "Mã Bin", render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.bin_code}</span> },
    {
      key: "sku",
      header: "Sản phẩm",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold text-slate-900 dark:text-slate-100">{r.sku}</p>
          <p className="text-xs text-slate-500">{r.product_name}</p>
        </div>
      ),
    },
    {
      key: "batch",
      header: "Lô / HSD",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-medium">{r.batch_code}</p>
          <p className="tabular-nums text-[11px] text-slate-400">{formatDateVN(r.expiry_date)}</p>
        </div>
      ),
    },
    { key: "oh", header: "Thực tế", align: "right", render: (r) => <span className="font-semibold">{formatQty(r.qty_on_hand)}</span> },
    { key: "av", header: "Khả dụng", align: "right", render: (r) => <span className="font-semibold text-emerald-600 dark:text-emerald-400">{formatQty(r.qty_available)}</span> },
    { key: "rs", header: "Giữ chỗ", align: "right", render: (r) => <span className="text-blue-600 dark:text-blue-400">{formatQty(r.qty_reserved)}</span> },
    { key: "qr", header: "Cách ly", align: "right", render: (r) => <span className="text-amber-600 dark:text-amber-400">{formatQty(r.qty_quarantined)}</span> },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) =>
        hasPermission("inventory:adjust_request") ? (
          <button
            onClick={() => {
              setAdjTarget(r);
              setCountedQty(r.qty_on_hand);
            }}
            className="btn-secondary px-2.5 py-1 text-xs"
          >
            <ClipboardCheck className="h-3.5 w-3.5" /> Kiểm kê
          </button>
        ) : null,
    },
  ];

  const adjCols: Column<AdjustmentRow>[] = [
    { key: "code", header: "Mã phiếu", render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.adjustment_code}</span> },
    { key: "type", header: "Loại điều chỉnh", render: (r) => <StatusBadge value={r.adjustment_type} showDot={false} /> },
    { key: "sys", header: "Sổ sách", align: "right", render: (r) => formatQty(r.system_qty) },
    { key: "cnt", header: "Thực đếm", align: "right", render: (r) => formatQty(r.counted_qty) },
    {
      key: "delta",
      header: "Chênh lệch",
      align: "right",
      render: (r) => (
        <span className={`font-mono font-semibold ${Number(r.delta_qty) < 0 ? "text-red-600" : "text-emerald-600"}`}>
          {Number(r.delta_qty) > 0 ? `+${formatQty(r.delta_qty)}` : formatQty(r.delta_qty)}
        </span>
      ),
    },
    { key: "reason", header: "Lý do", render: (r) => <span className="text-xs text-slate-500 line-clamp-1">{r.reason}</span> },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) =>
        r.status === "PENDING" && hasPermission("inventory:adjust_approve") ? (
          <div className="flex justify-end gap-1.5">
            <button onClick={() => approveAdjMut.mutate(r.id)} className="btn-primary px-2.5 py-1 text-xs">
              <Check className="h-3.5 w-3.5" /> Phê duyệt
            </button>
            <button
              type="button"
              onClick={() => {
                setRejectTarget(r);
                setRejectReason("");
              }}
              className="btn-danger px-2.5 py-1 text-xs"
            >
              <X className="h-3.5 w-3.5" /> Từ chối
            </button>
          </div>
        ) : null,
    },
  ];

  const ledgerCols: Column<LedgerRow>[] = [
    { key: "seq", header: "Seq", render: (r) => <span className="font-mono text-xs text-slate-400 tabular-nums">#{r.sequence_no}</span> },
    { key: "ev", header: "Sự kiện", render: (r) => <StatusBadge value={r.event_type} /> },
    {
      key: "delta",
      header: "Biến động SL",
      align: "right",
      render: (r) => {
        const n = Number(r.quantity_delta);
        return (
          <span className={`font-mono font-semibold tabular-nums ${n > 0 ? "text-emerald-600" : n < 0 ? "text-red-600" : "text-slate-500"}`}>
            {n > 0 ? `+${formatQty(r.quantity_delta)}` : formatQty(r.quantity_delta)}
          </span>
        );
      },
    },
    { key: "ref", header: "Chứng từ nguồn", render: (r) => <span className="font-mono text-xs text-slate-600 dark:text-slate-300">{r.reference_type}</span> },
    { key: "time", header: "Thời gian", render: (r) => <span className="text-xs text-slate-500 tabular-nums">{formatDateTimeVN(r.occurred_at)}</span> },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Tồn kho & Kiểm kê (Inventory)"
        subtitle="Sổ cái tồn kho 4 thành phần theo (Bin, Batch) và quy trình điều chỉnh Maker–Checker"
        actions={
          <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-1 shadow-subtle">
            <button
              onClick={() => setTab("stocks")}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                tab === "stocks"
                  ? "bg-indigo-700 text-white dark:bg-indigo-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
              }`}
            >
              Tồn kho hiện tại
            </button>
            <button
              onClick={() => setTab("adjustments")}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                tab === "adjustments"
                  ? "bg-indigo-700 text-white dark:bg-indigo-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
              }`}
            >
              Phiếu kiểm kê / Điều chỉnh
            </button>
            <button
              onClick={() => setTab("ledger")}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                tab === "ledger"
                  ? "bg-indigo-700 text-white dark:bg-indigo-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
              }`}
            >
              Sổ cái biến động
            </button>
          </div>
        }
      />

      {tab === "stocks" && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KPIStatCard label="Tổng tồn trang này" value={formatQty(pageOnHand)} icon={<Boxes className="h-4 w-4" />} accent="indigo" />
            <KPIStatCard label="Khả dụng" value={formatQty(pageAvail)} icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
            <KPIStatCard label="Đang giữ chỗ" value={formatQty(pageRes)} icon={<Lock className="h-4 w-4" />} accent="blue" />
            <KPIStatCard label="Cách ly / QC" value={formatQty(pageQuar)} icon={<Clock className="h-4 w-4" />} accent="amber" />
          </div>
          <FilterToolbar>
            <SearchInput value={search} onChange={setSearch} placeholder="Lọc nhanh theo Bin, SKU, tên sản phẩm hoặc Mã Lô..." />
          </FilterToolbar>
          <DataTable
            columns={stockCols}
            data={filteredStocks}
            rowKey={(r) => r.id}
            loading={stocksQ.isLoading}
            error={stocksQ.error instanceof Error ? stocksQ.error.message : null}
            onRetry={() => void stocksQ.refetch()}
            pagination={stocksQ.data?.meta.pagination}
            onPageChange={setPage}
          />
        </>
      )}

      {tab === "adjustments" && (
        <DataTable
          columns={adjCols}
          data={adjQ.data?.data ?? []}
          rowKey={(r) => r.id}
          loading={adjQ.isLoading}
          error={adjQ.error instanceof Error ? adjQ.error.message : null}
          onRetry={() => void adjQ.refetch()}
        />
      )}

      {tab === "ledger" && (
        <DataTable
          columns={ledgerCols}
          data={ledgerQ.data?.data ?? []}
          rowKey={(r) => r.id}
          loading={ledgerQ.isLoading}
          error={ledgerQ.error instanceof Error ? ledgerQ.error.message : null}
          onRetry={() => void ledgerQ.refetch()}
          pagination={ledgerQ.data?.meta.pagination}
          onPageChange={setLedgerPage}
        />
      )}

      <Modal
        open={Boolean(rejectTarget)}
        title={`Từ chối phiếu điều chỉnh — ${rejectTarget?.adjustment_code ?? ""}`}
        subtitle="Ghi nhận lý do từ chối vào nhật ký kiểm toán"
        onClose={() => setRejectTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (rejectTarget) rejectAdjMut.mutate({ id: rejectTarget.id, rejectNote: rejectReason });
          }}
          className="space-y-4"
        >
          <FormField label="Lý do từ chối" required helper="Tối thiểu 5 ký tự">
            <textarea value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} minLength={5} rows={3} className="input-base" required />
          </FormField>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setRejectTarget(null)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={rejectAdjMut.isPending} className="btn-danger">Xác nhận Từ chối</button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(adjTarget)}
        title={`Lập phiếu kiểm kê — ${adjTarget?.bin_code ?? ""}`}
        subtitle={adjTarget ? `Lô ${adjTarget.batch_code} · Tồn sổ sách: ${formatQty(adjTarget.qty_on_hand)}` : undefined}
        onClose={() => setAdjTarget(null)}
      >
        <form onSubmit={(e) => { e.preventDefault(); createAdjMut.mutate(); }} className="space-y-4">
          <FormField label="Số lượng đếm thực tế" required>
            <input type="number" step="0.001" min="0" value={countedQty} onChange={(e) => setCountedQty(e.target.value)} className="input-base font-mono" required />
          </FormField>
          <FormField label="Lý do điều chỉnh" required helper="Tối thiểu 5 ký tự để lưu vết kiểm toán">
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} minLength={5} rows={3} className="input-base" required />
          </FormField>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setAdjTarget(null)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createAdjMut.isPending} className="btn-primary">Gửi duyệt (Maker–Checker)</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
