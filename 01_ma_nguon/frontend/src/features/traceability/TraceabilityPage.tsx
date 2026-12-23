import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertOctagon, ArrowDownLeft, ArrowUpRight, CheckCircle2, Eye, MapPin, QrCode, Search } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { FormField, Modal, PageHeader } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ErrorState, LoadingState } from "@/components/ui/StateViews";
import { formatDateTimeVN, formatDateVN, formatQty } from "@/utils/formatters";

interface RecallListRow {
  id: string;
  recall_code: string;
  batch_id: string;
  batch_code: string | null;
  sku: string | null;
  severity: string;
  status: string;
  reason: string;
  impacts_count: number;
  initiated_at: string;
  closed_at: string | null;
}

interface TraceData {
  batch: { id: string; batch_code: string; status: string; qc_status: string; expiry_date: string | null; qr_token: string };
  product: { sku: string; name: string; storage_type: string };
  supplier: { code: string; name: string };
  backward: {
    inbound_orders: Array<{ order_code: string; status: string; received_qty: string; accepted_qty: string }>;
    quality_inspections: Array<{ inspection_code: string; result: string; passed_qty: string; failed_qty: string; inspected_at: string }>;
  };
  current_locations: Array<{ bin_code: string; qty_on_hand: string; qty_reserved: string; qty_quarantined: string; qty_available: string }>;
  forward: {
    outbound_orders: Array<{ outbound_code: string; status: string; picked_qty: string; sales_order_code: string | null; customer_name: string | null }>;
  };
  recalls: Array<{ id: string; recall_code: string; severity: string; status: string; reason: string; impacts_count: number }>;
  timeline: Array<{ sequence_no: number; event_type: string; quantity_delta: string; reference_type: string; occurred_at: string }>;
}

export const TraceabilityPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialCode = searchParams.get("code") || "LOT-202609-001";
  const [tab, setTab] = useState<"trace" | "recalls">("trace");
  const [query, setQuery] = useState(initialCode);
  const [activeCode, setActiveCode] = useState(initialCode);
  const [recallOpen, setRecallOpen] = useState(false);
  const [reason, setReason] = useState("");

  useEffect(() => {
    const paramCode = searchParams.get("code");
    if (paramCode && paramCode !== activeCode) {
      setQuery(paramCode);
      setActiveCode(paramCode);
    }
  }, [searchParams, activeCode]);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["traceability", activeCode],
    queryFn: async () => {
      const path = activeCode.startsWith("QR-")
        ? `/traceability/qr/${encodeURIComponent(activeCode)}`
        : `/traceability/batches/${encodeURIComponent(activeCode)}`;
      return (await apiRequest<TraceData>(path)).data;
    },
    enabled: Boolean(activeCode),
  });

  const recallsListQ = useQuery({
    queryKey: ["traceability-recalls"],
    queryFn: async () => apiRequest<RecallListRow[]>("/traceability/recalls?page=1&page_size=50"),
    enabled: tab === "recalls",
  });

  const initiateRecallMut = useMutation({
    mutationFn: async () =>
      apiRequest("/traceability/recalls", {
        method: "POST",
        body: JSON.stringify({ batch_id: data?.batch.id, severity: "CRITICAL", reason }),
      }),
    onSuccess: () => {
      toast("warning", "Đã khởi tạo thu hồi lô (RECALL_HOLD)", "100% tồn khả dụng đã được phong tỏa.");
      setRecallOpen(false);
      setReason("");
      void refetch();
      void qc.invalidateQueries({ queryKey: ["traceability-recalls"] });
    },
    onError: (err) => toast("error", "Không thể thu hồi", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const approveRecallMut = useMutation({
    mutationFn: async (recallId: string) =>
      apiRequest(`/traceability/recalls/${recallId}/approve`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã phê duyệt thu hồi lô chính thức (BR-11)");
      void refetch();
      void qc.invalidateQueries({ queryKey: ["traceability-recalls"] });
    },
    onError: (err) => toast("error", "Không thể phê duyệt", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const closeRecallMut = useMutation({
    mutationFn: async (recallId: string) =>
      apiRequest(`/traceability/recalls/${recallId}/close`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã đóng hồ sơ thu hồi lô");
      void refetch();
      void qc.invalidateQueries({ queryKey: ["traceability-recalls"] });
    },
    onError: (err) => toast("error", "Không thể đóng hồ sơ", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const recallColumns: Column<RecallListRow>[] = [
    {
      key: "code",
      header: "Mã hồ sơ",
      render: (r) => <span className="font-mono text-xs font-semibold text-red-700 dark:text-red-400">{r.recall_code}</span>,
    },
    {
      key: "batch",
      header: "Lô / SKU",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold">{r.batch_code ?? "—"}</p>
          <p className="text-[11px] text-slate-400">{r.sku ?? ""}</p>
        </div>
      ),
    },
    { key: "sev", header: "Mức độ", render: (r) => <StatusBadge value={r.severity} showDot={false} /> },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "imp",
      header: "Ảnh hưởng",
      align: "right",
      render: (r) => <span className="font-mono text-xs tabular-nums">{r.impacts_count}</span>,
    },
    { key: "reason", header: "Lý do", render: (r) => <span className="text-xs text-slate-500 line-clamp-1">{r.reason}</span> },
    {
      key: "init",
      header: "Khởi tạo",
      render: (r) => <span className="text-xs text-slate-500 tabular-nums">{formatDateTimeVN(r.initiated_at)}</span>,
    },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) => (
        <div className="flex justify-end gap-1.5">
          {r.batch_code && (
            <button
              type="button"
              onClick={() => {
                setQuery(r.batch_code!);
                setActiveCode(r.batch_code!);
                setSearchParams({ code: r.batch_code! });
                setTab("trace");
              }}
              className="btn-ghost px-2 py-1 text-xs"
            >
              <Eye className="h-3.5 w-3.5" /> Phả hệ
            </button>
          )}
          {r.status === "OPEN" && hasPermission("recall:approve") && (
            <button
              type="button"
              disabled={approveRecallMut.isPending}
              onClick={() => approveRecallMut.mutate(r.id)}
              className="btn-danger px-2.5 py-1 text-xs"
            >
              Phê duyệt
            </button>
          )}
          {(r.status === "CONTAINED" || r.status === "IN_PROGRESS") && hasPermission("recall:close") && (
            <button
              type="button"
              disabled={closeRecallMut.isPending}
              onClick={() => closeRecallMut.mutate(r.id)}
              className="btn-secondary px-2.5 py-1 text-xs"
            >
              <CheckCircle2 className="h-3.5 w-3.5" /> Đóng hồ sơ
            </button>
          )}
        </div>
      ),
    },
  ];

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = query.trim();
    if (!cleaned) return;
    setActiveCode(cleaned);
    setSearchParams({ code: cleaned });
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Truy xuất Nguồn gốc & Thu hồi Lô"
        subtitle="Tra cứu theo Mã Lô (Batch ID) hoặc Quét QR Token — Phả hệ xuôi & ngược bất biến"
        actions={
          <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-1 shadow-subtle">
            <button
              type="button"
              onClick={() => setTab("trace")}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                tab === "trace"
                  ? "bg-indigo-700 text-white dark:bg-indigo-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
              }`}
            >
              Truy xuất Phả hệ
            </button>
            <button
              type="button"
              onClick={() => setTab("recalls")}
              className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                tab === "recalls"
                  ? "bg-indigo-700 text-white dark:bg-indigo-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
              }`}
            >
              Hồ sơ Thu hồi Lô
            </button>
          </div>
        }
      />

      {tab === "recalls" ? (
        <DataTable
          columns={recallColumns}
          data={recallsListQ.data?.data ?? []}
          rowKey={(r) => r.id}
          loading={recallsListQ.isLoading}
          error={recallsListQ.error instanceof Error ? recallsListQ.error.message : null}
          onRetry={() => void recallsListQ.refetch()}
          emptyTitle="Chưa có hồ sơ thu hồi lô nào"
          emptyDescription="Khi có sự cố chất lượng, hồ sơ thu hồi (BR-11) sẽ xuất hiện tại đây."
        />
      ) : (
        <>
          <form onSubmit={handleSearch} className="card-base flex flex-wrap items-center gap-3 p-3.5">
        <div className="relative flex-1 min-w-[260px]">
          <QrCode className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Nhập Batch ID (VD: LOT-202609-001) hoặc QR Token (QR-...)..."
            className="input-base pl-9 font-mono"
          />
        </div>
        <button type="submit" className="btn-primary">
          <Search className="h-4 w-4" /> Truy xuất nguồn gốc
        </button>
      </form>

      {isLoading && <LoadingState message="Đang dựng đồ thị phả hệ lô hàng..." />}
      {error && <ErrorState message={error instanceof Error ? error.message : "Không tìm thấy lô"} onRetry={() => void refetch()} />}

      {data && (
        <div className="space-y-5">
          {/* Batch Summary Banner */}
          <div className="card-base p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-mono text-lg font-semibold text-slate-900 dark:text-slate-50">
                    {data.batch.batch_code}
                  </h2>
                  <StatusBadge value={data.batch.status} />
                  <StatusBadge value={data.batch.qc_status} />
                  <StatusBadge value={data.product.storage_type} showDot={false} />
                </div>
                <p className="text-sm text-slate-700 dark:text-slate-200">
                  <span className="font-mono font-semibold text-indigo-700 dark:text-indigo-400">{data.product.sku}</span>{" "}
                  — {data.product.name}
                </p>
                <p className="text-xs text-slate-500">
                  Nhà cung cấp: <strong className="text-slate-700 dark:text-slate-300">{data.supplier.code} — {data.supplier.name}</strong> · HSD:{" "}
                  <strong className="tabular-nums text-slate-700 dark:text-slate-300">{formatDateVN(data.batch.expiry_date)}</strong> · QR:{" "}
                  <code className="font-mono text-[11px]">{data.batch.qr_token}</code>
                </p>
              </div>
              {hasPermission("recall:initiate") && data.batch.status !== "RECALLED" && (
                <button onClick={() => setRecallOpen(true)} className="btn-danger">
                  <AlertOctagon className="h-4 w-4" /> Khởi tạo Thu hồi Lô
                </button>
              )}
            </div>
          </div>

          {/* 3-Column Genealogy Grid */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
            <div className="card-base p-5">
              <div className="mb-3 flex items-center gap-2">
                <ArrowDownLeft className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                <h3 className="section-label">Truy xuất Ngược (Nhập & QC)</h3>
              </div>
              <div className="space-y-2.5 text-xs">
                {data.backward.inbound_orders.map((io) => (
                  <div key={io.order_code} className="rounded-lg border border-[var(--border-hairline)] bg-slate-50/70 p-3 dark:bg-slate-900/60">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">{io.order_code}</span>
                      <StatusBadge value={io.status} />
                    </div>
                    <p className="mt-1.5 tabular-nums text-slate-500">
                      Thực nhận: <strong>{formatQty(io.received_qty)}</strong> · Đạt: <strong className="text-emerald-600">{formatQty(io.accepted_qty)}</strong>
                    </p>
                  </div>
                ))}
                {data.backward.quality_inspections.map((q) => (
                  <div key={q.inspection_code} className="flex items-center justify-between rounded-lg border border-[var(--border-hairline)] p-3">
                    <div>
                      <span className="font-mono font-semibold">{q.inspection_code}</span>
                      <p className="text-[11px] text-slate-400">{formatDateTimeVN(q.inspected_at)}</p>
                    </div>
                    <StatusBadge value={q.result} />
                  </div>
                ))}
              </div>
            </div>

            <div className="card-base p-5">
              <div className="mb-3 flex items-center gap-2">
                <MapPin className="h-4 w-4 text-teal-600 dark:text-teal-400" />
                <h3 className="section-label">Vị trí Lưu trữ Hiện tại ({data.current_locations.length})</h3>
              </div>
              <div className="space-y-2.5 text-xs">
                {data.current_locations.length === 0 ? (
                  <p className="py-6 text-center text-slate-400">Không còn tồn kho tại Bin nào.</p>
                ) : (
                  data.current_locations.map((loc) => (
                    <div key={loc.bin_code} className="rounded-lg border border-[var(--border-hairline)] bg-slate-50/70 p-3 dark:bg-slate-900/60">
                      <p className="font-mono text-sm font-semibold text-indigo-700 dark:text-indigo-400">{loc.bin_code}</p>
                      <div className="mt-2 grid grid-cols-3 gap-2 tabular-nums">
                        <div><span className="text-[10px] text-slate-400 block">Thực tế</span><strong>{formatQty(loc.qty_on_hand)}</strong></div>
                        <div><span className="text-[10px] text-slate-400 block">Khả dụng</span><strong className="text-emerald-600">{formatQty(loc.qty_available)}</strong></div>
                        <div><span className="text-[10px] text-slate-400 block">Cách ly</span><strong className="text-amber-600">{formatQty(loc.qty_quarantined)}</strong></div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="card-base p-5">
              <div className="mb-3 flex items-center gap-2">
                <ArrowUpRight className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                <h3 className="section-label">Truy xuất Xuôi (Xuất & Thu hồi)</h3>
              </div>
              <div className="space-y-2.5 text-xs">
                {data.forward.outbound_orders.map((oo) => (
                  <div key={oo.outbound_code} className="rounded-lg border border-[var(--border-hairline)] bg-slate-50/70 p-3 dark:bg-slate-900/60">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold">{oo.outbound_code}</span>
                      <StatusBadge value={oo.status} />
                    </div>
                    <p className="mt-1 text-slate-500">Khách hàng: {oo.customer_name ?? "Nội bộ"}</p>
                    <p className="mt-0.5 tabular-nums">Đã xuất: <strong>{formatQty(oo.picked_qty)}</strong></p>
                  </div>
                ))}
                {data.recalls.map((r) => (
                  <div key={r.id} className="rounded-lg border border-red-200 bg-red-50/80 p-3 dark:border-red-900/70 dark:bg-red-950/35">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-red-700 dark:text-red-300">{r.recall_code}</span>
                      <StatusBadge value={r.status} />
                    </div>
                    <p className="mt-1.5 text-red-900 dark:text-red-200">{r.reason}</p>
                    {r.status === "OPEN" && hasPermission("recall:approve") && (
                      <button onClick={() => approveRecallMut.mutate(r.id)} className="btn-danger mt-2.5 w-full py-1.5 text-xs">
                        Phê duyệt Thu hồi (Maker–Checker)
                      </button>
                    )}
                    {(r.status === "CONTAINED" || r.status === "IN_PROGRESS") && hasPermission("recall:close") && (
                      <button onClick={() => closeRecallMut.mutate(r.id)} className="btn-secondary mt-2.5 w-full py-1.5 text-xs">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Đóng hồ sơ Thu hồi
                      </button>
                    )}
                  </div>
                ))}
                {data.forward.outbound_orders.length === 0 && data.recalls.length === 0 && (
                  <p className="py-6 text-center text-slate-400">Chưa có giao dịch xuất kho hoặc thu hồi.</p>
                )}
              </div>
            </div>
          </div>

          {/* Append-only Ledger Timeline */}
          <div className="card-base p-5">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-50">
                Timeline Vòng đời Lô hàng (Append-Only Ledger)
              </h3>
              <span className="text-xs text-slate-400">{data.timeline.length} sự kiện bất biến</span>
            </div>
            <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
              {data.timeline.map((ev) => {
                const deltaNum = Number(ev.quantity_delta);
                return (
                  <div key={ev.sequence_no} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs">
                    <div className="flex items-center gap-3">
                      <span className="w-10 font-mono text-slate-400">#{ev.sequence_no}</span>
                      <StatusBadge value={ev.event_type} />
                      <span className="font-mono text-[11px] text-slate-500">{ev.reference_type}</span>
                    </div>
                    <div className="flex items-center gap-4 tabular-nums">
                      <span
                        className={`font-mono font-semibold ${
                          deltaNum > 0 ? "text-emerald-600" : deltaNum < 0 ? "text-red-600" : "text-slate-600 dark:text-slate-300"
                        }`}
                      >
                        {deltaNum > 0 ? `+${formatQty(ev.quantity_delta)}` : formatQty(ev.quantity_delta)}
                      </span>
                      <span className="text-slate-400">{formatDateTimeVN(ev.occurred_at)}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
        </>
      )}

      <Modal open={recallOpen} title="Khởi tạo Thu hồi Lô Khẩn cấp (BR-11)" onClose={() => setRecallOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); initiateRecallMut.mutate(); }} className="space-y-4">
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300">
            Thao tác này sẽ lập tức phong tỏa 100% tồn khả dụng của lô <strong>{data?.batch.batch_code}</strong> sang trạng thái cách ly (<code>RECALL_HOLD</code>) và chờ Checker phê duyệt chính thức.
          </div>
          <FormField label="Lý do thu hồi (tối thiểu 10 ký tự)" required>
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} minLength={10} rows={3} className="input-base" required />
          </FormField>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setRecallOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={initiateRecallMut.isPending} className="btn-danger">Xác nhận Phong tỏa</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
