import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpFromLine,
  Check,
  CheckCircle2,
  ClipboardList,
  Clock,
  Layers,
  Play,
  Plus,
  QrCode,
  Trash2,
  Truck,
  XCircle,
} from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ScanInput } from "@/components/ui/ScanInput";
import {
  FilterToolbar,
  FormField,
  KPIStatCard,
  Modal,
  PageHeader,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateVN, formatQty } from "@/utils/formatters";

interface PickTaskRow {
  id: string;
  task_code?: string;
  sequence_order?: number;
  bin_id: string;
  bin_code?: string | null;
  batch_id: string;
  batch_code?: string | null;
  expiry_date?: string | null;
  sku?: string | null;
  product_name?: string | null;
  qty_to_pick: string;
  qty_picked: string;
  status: string;
  started_at?: string | null;
  verified_by_scan?: boolean;
}

interface OutboundRow {
  id: string;
  order_code: string;
  warehouse_id: string;
  picking_strategy: string;
  status: string;
  pick_tasks: PickTaskRow[];
}

interface OutboundLineDraft {
  product_id: string;
  requested_qty: string;
  unit_price: string;
}

const isTaskOpen = (status: string) => status === "PENDING" || status === "IN_PROGRESS";
const isTaskDone = (status: string) => status === "COMPLETED" || status === "SHORT_PICKED";

export const OutboundPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [open, setOpen] = useState(false);
  const [whId, setWhId] = useState("");
  const [strategy, setStrategy] = useState("FEFO");
  const [lines, setLines] = useState<OutboundLineDraft[]>([
    { product_id: "", requested_qty: "20", unit_price: "0" },
  ]);

  const [pickOrderId, setPickOrderId] = useState<string | null>(null);
  const [pickQuantities, setPickQuantities] = useState<Record<string, string>>({});
  const [pickNotes, setPickNotes] = useState<Record<string, string>>({});
  const [scanMode, setScanMode] = useState(true);
  const [scanBins, setScanBins] = useState<Record<string, string>>({});
  const [scanBatches, setScanBatches] = useState<Record<string, string>>({});

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["outbound-orders", statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : "";
      return apiRequest<OutboundRow[]>(`/outbound-orders${q}`);
    },
  });

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; name: string }>>("/warehouses")).data,
  });
  const prodQ = useQuery({
    queryKey: ["products-all"],
    queryFn: async () =>
      (await apiRequest<Array<{ id: string; sku: string; name: string }>>("/products?page_size=50")).data,
  });
  const settingsQ = useQuery({
    queryKey: ["system-settings-outbound"],
    queryFn: async () =>
      (await apiRequest<Array<{ key: string; value: unknown }>>("/settings?category=OUTBOUND")).data,
    enabled: hasPermission("settings:read_non_sensitive"),
  });

  useEffect(() => {
    const defStrat = settingsQ.data?.find((s) => s.key === "default_picking_strategy")?.value;
    if (defStrat === "FEFO" || defStrat === "FIFO") {
      setStrategy(defStrat);
    }
  }, [settingsQ.data]);

  const rows = useMemo(() => data?.data ?? [], [data]);
  const pickOrder = useMemo(
    () => (pickOrderId ? rows.find((r) => r.id === pickOrderId) ?? null : null),
    [pickOrderId, rows]
  );

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/outbound-orders", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: whId,
          picking_strategy: strategy,
          items: lines
            .filter((l) => l.product_id)
            .map((l) => ({
              product_id: l.product_id,
              requested_qty: l.requested_qty,
              unit_price: l.unit_price || "0",
            })),
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo phiếu xuất kho (DRAFT)");
      setOpen(false);
      setLines([{ product_id: "", requested_qty: "20", unit_price: "0" }]);
      void qc.invalidateQueries({ queryKey: ["outbound-orders"] });
    },
    onError: (err) => toast("error", "Lỗi tạo phiếu xuất", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const actionMut = useMutation({
    mutationFn: async ({ id, action }: { id: string; action: "approve" | "allocate" | "dispatch" | "cancel" }) =>
      apiRequest(`/outbound-orders/${id}/${action}`, { method: "POST" }),
    onSuccess: (_d, vars) => {
      toast("success", `Đã thực hiện ${vars.action.toUpperCase()} thành công`);
      void qc.invalidateQueries({ queryKey: ["outbound-orders"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
    },
    onError: (err) => toast("error", "Thao tác thất bại", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const startPickMut = useMutation({
    mutationFn: async ({ orderId, taskId }: { orderId: string; taskId: string }) =>
      apiRequest(`/outbound-orders/${orderId}/pick-tasks/${taskId}/start`, { method: "POST" }),
    onSuccess: () => {
      toast("info", "Đã bắt đầu soạn hàng (ghi nhận giờ bắt đầu)");
      void qc.invalidateQueries({ queryKey: ["outbound-orders"] });
    },
    onError: (err) => toast("error", "Không thể bắt đầu", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const completePickMut = useMutation({
    mutationFn: async ({
      orderId,
      taskId,
      qtyPicked,
      notes,
      scannedBin,
      scannedBatch,
    }: {
      orderId: string;
      taskId: string;
      qtyPicked: string;
      notes?: string;
      scannedBin?: string;
      scannedBatch?: string;
    }) => {
      const hasScan = Boolean(scannedBin?.trim() || scannedBatch?.trim());
      return apiRequest(`/outbound-orders/${orderId}/pick-tasks/${taskId}/complete`, {
        method: "POST",
        body: JSON.stringify({
          qty_picked: qtyPicked,
          short_pick_reason: notes || null,
          scan_proof: hasScan
            ? {
                scanned_bin_code: scannedBin?.trim() || null,
                scanned_batch_or_barcode: scannedBatch?.trim() || null,
                device_type: "WEB_WEDGE",
              }
            : null,
        }),
      });
    },
    onSuccess: (_d, vars) => {
      toast("success", "Đã xác nhận hoàn tất Pick Task");
      void qc.invalidateQueries({ queryKey: ["outbound-orders"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
      if (pickOrder) {
        const remainingOpen = pickOrder.pick_tasks.filter(
          (t) => t.id !== vars.taskId && isTaskOpen(t.status)
        ).length;
        if (remainingOpen === 0) {
          setPickOrderId(null);
        }
      }
    },
    onError: (err) =>
      toast("error", "Không thể hoàn tất soạn hàng", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const openPickModal = (order: OutboundRow) => {
    const initQty: Record<string, string> = {};
    const initNotes: Record<string, string> = {};
    for (const t of order.pick_tasks) {
      initQty[t.id] = t.qty_to_pick;
      initNotes[t.id] = "";
    }
    setPickQuantities(initQty);
    setPickNotes(initNotes);
    setScanBins({});
    setScanBatches({});
    setPickOrderId(order.id);
  };

  const columns: Column<OutboundRow>[] = [
    {
      key: "code",
      header: "Mã phiếu xuất",
      render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.order_code}</span>,
    },
    { key: "strat", header: "Chiến lược", render: (r) => <StatusBadge value={r.picking_strategy} showDot={false} /> },
    {
      key: "tasks",
      header: "Tiến độ Pick",
      align: "right",
      render: (r) => {
        const done = r.pick_tasks.filter((t) => isTaskDone(t.status)).length;
        return r.pick_tasks.length > 0 ? (
          <span className="font-mono text-xs tabular-nums">
            {done}/{r.pick_tasks.length}
          </span>
        ) : (
          <span className="text-slate-400">—</span>
        );
      },
    },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "act",
      header: "Thao tác",
      align: "right",
      render: (r) => {
        const hasPendingPick = r.pick_tasks.some((t) => isTaskOpen(t.status));
        const canDispatch =
          ["PICKING", "PACKED"].includes(r.status) && !hasPendingPick && r.pick_tasks.length > 0;
        return (
          <div className="flex justify-end flex-wrap items-center gap-1.5">
            {r.status === "DRAFT" && hasPermission("outbound:approve") && (
              <button onClick={() => actionMut.mutate({ id: r.id, action: "approve" })} className="btn-primary px-2.5 py-1 text-xs">
                <Check className="h-3.5 w-3.5" /> Duyệt
              </button>
            )}
            {r.status === "APPROVED" && hasPermission("outbound:approve") && (
              <button onClick={() => actionMut.mutate({ id: r.id, action: "allocate" })} className="btn-primary px-2.5 py-1 text-xs">
                <Layers className="h-3.5 w-3.5" /> Phân bổ {r.picking_strategy}
              </button>
            )}
            {["ALLOCATED", "PICKING"].includes(r.status) && hasPendingPick && hasPermission("outbound:execute") && (
              <button onClick={() => openPickModal(r)} className="btn-primary px-2.5 py-1 text-xs">
                <ClipboardList className="h-3.5 w-3.5" /> Soạn hàng
              </button>
            )}
            {canDispatch && hasPermission("outbound:execute") && (
              <button onClick={() => actionMut.mutate({ id: r.id, action: "dispatch" })} className="btn-primary px-2.5 py-1 text-xs">
                <Truck className="h-3.5 w-3.5" /> Xuất kho
              </button>
            )}
            {["DRAFT", "APPROVED", "ALLOCATED", "PICKING", "PACKED"].includes(r.status) &&
              hasPermission("outbound:approve") && (
                <button
                  onClick={() => actionMut.mutate({ id: r.id, action: "cancel" })}
                  className="btn-secondary px-2 py-1 text-xs text-red-600 dark:text-red-400"
                >
                  <XCircle className="h-3.5 w-3.5" /> Hủy
                </button>
              )}
          </div>
        );
      },
    },
  ];

  const sortedPickTasks = useMemo(() => {
    if (!pickOrder) return [];
    return [...pickOrder.pick_tasks].sort((a, b) => (a.sequence_order ?? 0) - (b.sequence_order ?? 0));
  }, [pickOrder]);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Quản lý Xuất kho (Outbound FEFO/FIFO)"
        subtitle="Phê duyệt, phân bổ tự động theo FEFO/FIFO (BR-09), hoàn tất Pick Tasks và xuất kho"
        actions={
          hasPermission("outbound:create") && (
            <button onClick={() => setOpen(true)} className="btn-primary">
              <Plus className="h-4 w-4" /> Tạo phiếu xuất
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng phiếu xuất" value={rows.length} icon={<ArrowUpFromLine className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard
          label="Đang phân bổ / Soạn hàng"
          value={rows.filter((r) => ["APPROVED", "ALLOCATED", "PICKING", "PACKED"].includes(r.status)).length}
          icon={<Clock className="h-4 w-4" />}
          accent="amber"
        />
        <KPIStatCard
          label="Đã xuất kho (DISPATCHED)"
          value={rows.filter((r) => r.status === "DISPATCHED").length}
          icon={<CheckCircle2 className="h-4 w-4" />}
          accent="emerald"
        />
      </div>

      <FilterToolbar>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-base w-48">
          <option value="">Tất cả trạng thái</option>
          <option value="DRAFT">DRAFT</option>
          <option value="APPROVED">APPROVED</option>
          <option value="ALLOCATED">ALLOCATED</option>
          <option value="PICKING">PICKING</option>
          <option value="PACKED">PACKED</option>
          <option value="DISPATCHED">DISPATCHED</option>
          <option value="CANCELLED">CANCELLED</option>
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

      <Modal open={open} title="Tạo phiếu xuất kho" onClose={() => setOpen(false)}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField label="Kho xuất" required>
              <select value={whId} onChange={(e) => setWhId(e.target.value)} className="input-base" required>
                <option value="">Chọn kho...</option>
                {whQ.data?.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code} — {w.name}
                  </option>
                ))}
              </select>
            </FormField>
            <FormField label="Chiến lược phân bổ">
              <select value={strategy} onChange={(e) => setStrategy(e.target.value)} className="input-base">
                <option value="FEFO">FEFO (Hết hạn sớm nhất)</option>
                <option value="FIFO">FIFO (Nhập trước xuất trước)</option>
              </select>
            </FormField>
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                Danh sách dòng hàng ({lines.length})
              </span>
              <button
                type="button"
                onClick={() => setLines((prev) => [...prev, { product_id: "", requested_qty: "10", unit_price: "0" }])}
                className="btn-secondary px-2 py-1 text-xs"
              >
                <Plus className="h-3.5 w-3.5" /> Thêm dòng
              </button>
            </div>
            {lines.map((line, idx) => (
              <div key={idx} className="grid grid-cols-12 gap-2 rounded-lg border border-[var(--border-hairline)] p-2.5">
                <div className="col-span-6">
                  <select
                    value={line.product_id}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, product_id: e.target.value } : item))
                      )
                    }
                    className="input-base text-xs"
                    required
                  >
                    <option value="">Chọn SKU...</option>
                    {prodQ.data?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.sku} — {p.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="col-span-2">
                  <input
                    type="number"
                    min="0.001"
                    step="0.001"
                    placeholder="SL"
                    value={line.requested_qty}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, requested_qty: e.target.value } : item))
                      )
                    }
                    className="input-base font-mono text-xs"
                    required
                  />
                </div>
                <div className="col-span-3">
                  <input
                    type="number"
                    min="0"
                    step="1000"
                    placeholder="Đơn giá (VND)"
                    value={line.unit_price}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, unit_price: e.target.value } : item))
                      )
                    }
                    className="input-base font-mono text-xs"
                  />
                </div>
                <div className="col-span-1 flex items-center justify-end">
                  {lines.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}
                      className="rounded p-1 text-red-500 hover:bg-red-50 dark:hover:bg-red-950/40"
                      title="Xóa dòng"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setOpen(false)} className="btn-secondary">
              Hủy
            </button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">
              Tạo phiếu xuất
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(pickOrder)}
        title={`Hướng dẫn Soạn hàng (Pick Tasks) — ${pickOrder?.order_code ?? ""}`}
        onClose={() => setPickOrderId(null)}
      >
        <div className="space-y-3">
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-xs dark:bg-slate-800/60">
            <span className="flex items-center gap-1.5 font-medium text-slate-700 dark:text-slate-300">
              <QrCode className="h-3.5 w-3.5 text-indigo-600" /> Xác thực quét Bin QR &amp; Batch QR
            </span>
            <label className="flex cursor-pointer items-center gap-1.5">
              <input type="checkbox" checked={scanMode} onChange={(e) => setScanMode(e.target.checked)} />
              <span>Bật quét</span>
            </label>
          </div>
          {sortedPickTasks.map((t, index) => {
            const currentQty = pickQuantities[t.id] ?? t.qty_to_pick;
            const isShortPick = Number(currentQty) < Number(t.qty_to_pick);
            return (
              <div
                key={t.id}
                className="space-y-2.5 rounded-lg border border-[var(--border-hairline)] p-3.5 text-xs"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-[11px] font-bold text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                        #{t.sequence_order ?? index + 1}
                      </span>
                      <span className="font-mono font-semibold text-slate-900 dark:text-white">
                        Bin: {t.bin_code ?? t.bin_id.slice(0, 8)}
                      </span>
                      <span className="text-slate-400">•</span>
                      <span className="font-mono text-slate-700 dark:text-slate-300">
                        Lô: {t.batch_code ?? t.batch_id.slice(0, 8)}
                      </span>
                      {t.verified_by_scan && (
                        <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                          QR Verified
                        </span>
                      )}
                    </div>
                    {(t.sku || t.product_name || t.expiry_date) && (
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {t.sku ? `${t.sku} — ${t.product_name ?? ""}` : ""}
                        {t.expiry_date ? ` • HSD: ${formatDateVN(t.expiry_date)}` : ""}
                      </p>
                    )}
                    <div className="flex items-center gap-2 pt-0.5">
                      <span className="font-mono font-semibold tabular-nums">
                        Yêu cầu: {formatQty(t.qty_to_pick)}
                      </span>
                      <StatusBadge value={t.status} />
                    </div>
                  </div>
                  {isTaskOpen(t.status) ? (
                    <div className="flex items-center gap-1.5">
                      {t.status === "PENDING" && pickOrder && (
                        <button
                          type="button"
                          onClick={() => startPickMut.mutate({ orderId: pickOrder.id, taskId: t.id })}
                          disabled={startPickMut.isPending}
                          className="btn-secondary px-2 py-1.5 text-xs"
                          title="Bắt đầu bấm giờ soạn"
                        >
                          <Play className="h-3.5 w-3.5" />
                        </button>
                      )}
                      <input
                        type="number"
                        min="0"
                        max={t.qty_to_pick}
                        step="0.001"
                        value={currentQty}
                        onChange={(e) =>
                          setPickQuantities((prev) => ({ ...prev, [t.id]: e.target.value }))
                        }
                        className="input-base w-24 font-mono"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          pickOrder &&
                          completePickMut.mutate({
                            orderId: pickOrder.id,
                            taskId: t.id,
                            qtyPicked: currentQty,
                            notes: pickNotes[t.id],
                            scannedBin: scanMode ? scanBins[t.id] : undefined,
                            scannedBatch: scanMode ? scanBatches[t.id] : undefined,
                          })
                        }
                        disabled={completePickMut.isPending}
                        className="btn-primary px-3 py-1.5 text-xs"
                      >
                        Hoàn tất
                      </button>
                    </div>
                  ) : (
                    <span className="font-semibold text-emerald-600 tabular-nums">
                      Đã soạn {formatQty(t.qty_picked)}
                    </span>
                  )}
                </div>

                {isTaskOpen(t.status) && scanMode && pickOrder && (
                  <div className="grid grid-cols-1 gap-2 border-t border-[var(--border-hairline)] pt-2 sm:grid-cols-2">
                    <ScanInput
                      value={scanBins[t.id] ?? ""}
                      onChange={(v) => setScanBins((prev) => ({ ...prev, [t.id]: v }))}
                      warehouseId={pickOrder.warehouse_id}
                      expectedType="BIN"
                      placeholder={`Quét Location QR (${t.bin_code ?? "Bin"})...`}
                    />
                    <ScanInput
                      value={scanBatches[t.id] ?? ""}
                      onChange={(v) => setScanBatches((prev) => ({ ...prev, [t.id]: v }))}
                      warehouseId={pickOrder.warehouse_id}
                      expectedType="BATCH"
                      placeholder={`Quét Batch QR (${t.batch_code ?? "Lô"})...`}
                    />
                  </div>
                )}

                {isTaskOpen(t.status) && isShortPick && (
                  <input
                    type="text"
                    placeholder="Lý do soạn thiếu (short-pick)..."
                    value={pickNotes[t.id] ?? ""}
                    onChange={(e) => setPickNotes((prev) => ({ ...prev, [t.id]: e.target.value }))}
                    className="input-base text-xs"
                  />
                )}
              </div>
            );
          })}
        </div>
      </Modal>
    </div>
  );
};
