import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownToLine,
  Check,
  CheckCircle2,
  Clock,
  PackageCheck,
  PackagePlus,
  Plus,
  Trash2,
  XCircle,
} from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ScanInput } from "@/components/ui/ScanInput";
import {
  Drawer,
  FilterToolbar,
  FormField,
  KPIStatCard,
  Modal,
  PageHeader,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateVN, formatQty, formatVND } from "@/utils/formatters";

interface InboundItemRow {
  id: string;
  product_id: string;
  sku?: string | null;
  product_name?: string | null;
  batch_id: string | null;
  batch_code?: string | null;
  target_bin_code?: string | null;
  expected_qty: string;
  received_qty: string;
  accepted_qty: string;
}

interface InboundRow {
  id: string;
  order_code: string;
  warehouse_id: string;
  supplier_id: string;
  status: string;
  expected_date: string;
  total_amount: string;
  items: InboundItemRow[];
}

interface BinOption {
  id: string;
  code: string;
  bin_type: string;
  status: string;
}

interface InboundLineDraft {
  product_id: string;
  expected_qty: string;
  unit_price: string;
}

interface ReceiveLineDraft {
  inbound_item_id: string;
  label: string;
  expected_qty: string;
  received_qty: string;
  batch_code: string;
  expiry_date: string;
  staging_bin_id: string;
  include: boolean;
}

export const InboundPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [selected, setSelected] = useState<InboundRow | null>(null);
  const [open, setOpen] = useState(false);
  const [whId, setWhId] = useState("");
  const [supId, setSupId] = useState("");
  const [createLines, setCreateLines] = useState<InboundLineDraft[]>([
    { product_id: "", expected_qty: "100", unit_price: "200000" },
  ]);

  const [receiveTarget, setReceiveTarget] = useState<InboundRow | null>(null);
  const [receiveDrafts, setReceiveDrafts] = useState<ReceiveLineDraft[]>([]);

  const [putawayTarget, setPutawayTarget] = useState<InboundRow | null>(null);
  const [putawayItemId, setPutawayItemId] = useState("");
  const [fromBinId, setFromBinId] = useState("");
  const [toBinId, setToBinId] = useState("");
  const [putQty, setPutQty] = useState("");
  const [putawayScanBin, setPutawayScanBin] = useState("");
  const [putawayScanBatch, setPutawayScanBatch] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["inbound-orders", statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : "";
      return apiRequest<InboundRow[]>(`/inbound-orders${q}`);
    },
  });

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; name: string }>>("/warehouses")).data,
  });
  const supQ = useQuery({
    queryKey: ["suppliers-all"],
    queryFn: async () =>
      (await apiRequest<Array<{ id: string; code: string; name: string }>>("/suppliers?page_size=50")).data,
  });
  const prodQ = useQuery({
    queryKey: ["products-all"],
    queryFn: async () =>
      (await apiRequest<Array<{ id: string; sku: string; name: string }>>("/products?page_size=50")).data,
  });

  const activeWhId = receiveTarget?.warehouse_id ?? putawayTarget?.warehouse_id ?? "";
  const binsQ = useQuery({
    queryKey: ["bins-for-inbound", activeWhId],
    queryFn: async () => (await apiRequest<BinOption[]>(`/bins?warehouse_id=${activeWhId}`)).data,
    enabled: Boolean(activeWhId),
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/inbound-orders", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: whId,
          supplier_id: supId,
          expected_date: new Date().toISOString().slice(0, 10),
          items: createLines
            .filter((l) => l.product_id)
            .map((l) => ({
              product_id: l.product_id,
              expected_qty: l.expected_qty,
              unit_price: l.unit_price,
            })),
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo phiếu nhập kho (DRAFT)");
      setOpen(false);
      setCreateLines([{ product_id: "", expected_qty: "100", unit_price: "200000" }]);
      void qc.invalidateQueries({ queryKey: ["inbound-orders"] });
    },
    onError: (err) => toast("error", "Lỗi tạo phiếu nhập", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const confirmMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/inbound-orders/${id}/confirm`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã xác nhận phiếu nhập (CONFIRMED)");
      void qc.invalidateQueries({ queryKey: ["inbound-orders"] });
    },
    onError: (err) => toast("error", "Không thể xác nhận", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const cancelMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/inbound-orders/${id}/cancel`, { method: "POST" }),
    onSuccess: () => {
      toast("info", "Đã hủy phiếu nhập kho");
      void qc.invalidateQueries({ queryKey: ["inbound-orders"] });
    },
    onError: (err) => toast("error", "Không thể hủy phiếu nhập", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const receiveMut = useMutation({
    mutationFn: async () => {
      if (!receiveTarget) return;
      const chosen = receiveDrafts.filter((d) => d.include);
      if (chosen.length === 0) {
        throw new ApiClientError(400, "NO_LINE_SELECTED", "Vui lòng chọn ít nhất một dòng hàng để tiếp nhận.");
      }
      return apiRequest(`/inbound-orders/${receiveTarget.id}/receive`, {
        method: "POST",
        body: JSON.stringify({
          items: chosen.map((d) => ({
            inbound_item_id: d.inbound_item_id,
            received_qty: d.received_qty,
            batch_code: d.batch_code.trim(),
            expiry_date: d.expiry_date || null,
            staging_bin_id: d.staging_bin_id,
          })),
        }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã tiếp nhận hàng & tạo Lô + QR");
      setReceiveTarget(null);
      void qc.invalidateQueries({ queryKey: ["inbound-orders"] });
      void qc.invalidateQueries({ queryKey: ["batches"] });
    },
    onError: (err) => toast("error", "Lỗi tiếp nhận hàng", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const putawayMut = useMutation({
    mutationFn: async () => {
      if (!putawayTarget || !putawayItemId) return;
      const hasScan = Boolean(putawayScanBin.trim() || putawayScanBatch.trim());
      return apiRequest(`/inbound-orders/${putawayTarget.id}/putaway`, {
        method: "POST",
        body: JSON.stringify({
          allocations: [
            {
              inbound_item_id: putawayItemId,
              from_bin_id: fromBinId,
              to_bin_id: toBinId,
              quantity: putQty,
              scan_proof: hasScan
                ? {
                    scanned_bin_code: putawayScanBin.trim() || null,
                    scanned_batch_or_barcode: putawayScanBatch.trim() || null,
                    device_type: "WEB_WEDGE",
                  }
                : null,
            },
          ],
        }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã xếp hàng vào Bin (Putaway) & đồng bộ 3D Digital Twin");
      setPutawayTarget(null);
      void qc.invalidateQueries({ queryKey: ["inbound-orders"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
    },
    onError: (err) => toast("error", "Lỗi Putaway", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const openReceive = (r: InboundRow) => {
    const todayTag = new Date().toISOString().slice(0, 10).replace(/-/g, "");
    const pendingItems = r.items.filter((it) => !it.batch_id);
    const sourceItems = pendingItems.length > 0 ? pendingItems : r.items;
    setReceiveTarget(r);
    setReceiveDrafts(
      sourceItems.map((it, idx) => ({
        inbound_item_id: it.id,
        label: it.sku ? `${it.sku} — ${it.product_name ?? ""}` : `Dòng #${idx + 1}`,
        expected_qty: it.expected_qty,
        received_qty: it.expected_qty,
        batch_code: `LOT-${todayTag}-${Math.floor(100 + Math.random() * 900)}-${idx + 1}`,
        expiry_date: "",
        staging_bin_id: "",
        include: true,
      }))
    );
  };

  const openPutaway = (r: InboundRow) => {
    const eligible = r.items.filter((it) => Boolean(it.batch_id));
    const first = eligible[0] ?? r.items[0];
    setPutawayTarget(r);
    setPutawayItemId(first?.id ?? "");
    setPutQty(first ? (Number(first.accepted_qty) > 0 ? first.accepted_qty : first.received_qty) : "1");
    setFromBinId("");
    setToBinId("");
    setPutawayScanBin("");
    setPutawayScanBatch("");
  };

  const putawayCandidates = useMemo(
    () => (putawayTarget ? putawayTarget.items.filter((it) => Boolean(it.batch_id)) : []),
    [putawayTarget]
  );

  const rows = data?.data ?? [];

  const columns: Column<InboundRow>[] = [
    {
      key: "code",
      header: "Mã phiếu nhập",
      render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.order_code}</span>,
    },
    { key: "date", header: "Ngày dự kiến", render: (r) => <span className="tabular-nums text-xs">{formatDateVN(r.expected_date)}</span> },
    { key: "items", header: "Dòng hàng", align: "right", render: (r) => <span className="font-mono text-xs">{r.items.length}</span> },
    { key: "total", header: "Tổng giá trị", align: "right", render: (r) => <span className="font-semibold">{formatVND(r.total_amount)}</span> },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "act",
      header: "Thao tác",
      align: "right",
      render: (r) => (
        <div className="flex justify-end flex-wrap gap-1.5" onClick={(e) => e.stopPropagation()}>
          {r.status === "DRAFT" && hasPermission("inbound:approve") && (
            <button onClick={() => confirmMut.mutate(r.id)} className="btn-primary px-2.5 py-1 text-xs">
              <Check className="h-3.5 w-3.5" /> Duyệt
            </button>
          )}
          {["CONFIRMED", "RECEIVING"].includes(r.status) &&
            hasPermission("inbound:receive") &&
            r.items.some((it) => !it.batch_id) && (
              <button onClick={() => openReceive(r)} className="btn-primary px-2.5 py-1 text-xs">
                <PackagePlus className="h-3.5 w-3.5" /> Nhận hàng
              </button>
            )}
          {["QC_PENDING", "PUTAWAY"].includes(r.status) && hasPermission("inbound:putaway") && r.items.length > 0 && (
            <button onClick={() => openPutaway(r)} className="btn-secondary px-2.5 py-1 text-xs">
              <PackageCheck className="h-3.5 w-3.5" /> Putaway
            </button>
          )}
          {["DRAFT", "CONFIRMED"].includes(r.status) && hasPermission("inbound:cancel") && (
            <button
              onClick={() => cancelMut.mutate(r.id)}
              className="btn-secondary px-2 py-1 text-xs text-red-600 dark:text-red-400"
            >
              <XCircle className="h-3.5 w-3.5" /> Hủy
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Quản lý Nhập kho (Inbound)"
        subtitle="Quy trình nhập hàng: Tạo phiếu → Duyệt → Tiếp nhận & tạo Lô QR → Kiểm định QC → Xếp kệ Putaway"
        actions={
          hasPermission("inbound:create") && (
            <button onClick={() => setOpen(true)} className="btn-primary">
              <Plus className="h-4 w-4" /> Tạo phiếu nhập
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng phiếu nhập" value={rows.length} icon={<ArrowDownToLine className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard
          label="Đang xử lý / Chờ QC"
          value={rows.filter((r) => ["DRAFT", "CONFIRMED", "RECEIVING", "QC_PENDING", "PUTAWAY"].includes(r.status)).length}
          icon={<Clock className="h-4 w-4" />}
          accent="amber"
        />
        <KPIStatCard
          label="Đã hoàn tất"
          value={rows.filter((r) => r.status === "COMPLETED").length}
          icon={<CheckCircle2 className="h-4 w-4" />}
          accent="emerald"
        />
      </div>

      <FilterToolbar>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-base w-48">
          <option value="">Tất cả trạng thái</option>
          <option value="DRAFT">DRAFT</option>
          <option value="CONFIRMED">CONFIRMED</option>
          <option value="RECEIVING">RECEIVING</option>
          <option value="QC_PENDING">QC_PENDING</option>
          <option value="PUTAWAY">PUTAWAY</option>
          <option value="COMPLETED">COMPLETED</option>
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
        onRowClick={setSelected}
      />

      <Drawer
        open={Boolean(selected)}
        title={`Chi tiết phiếu nhập ${selected?.order_code ?? ""}`}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-4 text-xs">
            <div className="flex items-center justify-between">
              <StatusBadge value={selected.status} />
              <span className="font-semibold text-sm">{formatVND(selected.total_amount)}</span>
            </div>
            <div className="space-y-2">
              <p className="section-label">Danh sách dòng hàng ({selected.items.length})</p>
              {selected.items.map((it) => (
                <div key={it.id} className="space-y-1.5 rounded-lg border border-[var(--border-hairline)] p-3 tabular-nums">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900 dark:text-white">
                      {it.sku ? `${it.sku} — ${it.product_name ?? ""}` : it.product_id.slice(0, 8)}
                    </span>
                    {it.batch_code && (
                      <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-[11px] text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                        {it.batch_code}
                      </span>
                    )}
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Dự kiến</span>
                    <strong>{formatQty(it.expected_qty)}</strong>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Thực nhận / Đạt QC</span>
                    <strong>
                      {formatQty(it.received_qty)} / {formatQty(it.accepted_qty)}
                    </strong>
                  </div>
                  {it.target_bin_code && (
                    <div className="flex justify-between">
                      <span className="text-slate-500">Bin đích</span>
                      <span className="font-mono font-medium">{it.target_bin_code}</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </Drawer>

      <Modal open={open} title="Tạo phiếu nhập kho" onClose={() => setOpen(false)}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField label="Kho tiếp nhận" required>
              <select value={whId} onChange={(e) => setWhId(e.target.value)} className="input-base" required>
                <option value="">Chọn kho...</option>
                {whQ.data?.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code} — {w.name}
                  </option>
                ))}
              </select>
            </FormField>
            <FormField label="Nhà cung cấp" required>
              <select value={supId} onChange={(e) => setSupId(e.target.value)} className="input-base" required>
                <option value="">Chọn NCC...</option>
                {supQ.data?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.code} — {s.name}
                  </option>
                ))}
              </select>
            </FormField>
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                Dòng hàng nhập ({createLines.length})
              </span>
              <button
                type="button"
                onClick={() =>
                  setCreateLines((prev) => [...prev, { product_id: "", expected_qty: "50", unit_price: "200000" }])
                }
                className="btn-secondary px-2 py-1 text-xs"
              >
                <Plus className="h-3.5 w-3.5" /> Thêm dòng
              </button>
            </div>
            {createLines.map((line, idx) => (
              <div key={idx} className="grid grid-cols-12 gap-2 rounded-lg border border-[var(--border-hairline)] p-2.5">
                <div className="col-span-6">
                  <select
                    value={line.product_id}
                    onChange={(e) =>
                      setCreateLines((prev) =>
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
                    value={line.expected_qty}
                    onChange={(e) =>
                      setCreateLines((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, expected_qty: e.target.value } : item))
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
                    placeholder="Đơn giá"
                    value={line.unit_price}
                    onChange={(e) =>
                      setCreateLines((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, unit_price: e.target.value } : item))
                      )
                    }
                    className="input-base font-mono text-xs"
                    required
                  />
                </div>
                <div className="col-span-1 flex items-center justify-end">
                  {createLines.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setCreateLines((prev) => prev.filter((_, i) => i !== idx))}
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
              Tạo phiếu nhập
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(receiveTarget)}
        title={`Tiếp nhận hàng — ${receiveTarget?.order_code ?? ""}`}
        onClose={() => setReceiveTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            receiveMut.mutate();
          }}
          className="space-y-4"
        >
          <div className="max-h-96 space-y-3 overflow-y-auto pr-1">
            {receiveDrafts.map((draft, idx) => (
              <div
                key={draft.inbound_item_id}
                className="space-y-2.5 rounded-lg border border-[var(--border-hairline)] p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 text-xs font-semibold text-slate-900 dark:text-white">
                    <input
                      type="checkbox"
                      checked={draft.include}
                      onChange={(e) =>
                        setReceiveDrafts((prev) =>
                          prev.map((d, i) => (i === idx ? { ...d, include: e.target.checked } : d))
                        )
                      }
                    />
                    <span>{draft.label}</span>
                  </label>
                  <span className="font-mono text-[11px] text-slate-500">
                    Dự kiến: {formatQty(draft.expected_qty)}
                  </span>
                </div>
                {draft.include && (
                  <>
                    <div className="grid grid-cols-2 gap-2.5">
                      <FormField label="Mã Lô (Batch Code)" required>
                        <input
                          value={draft.batch_code}
                          onChange={(e) =>
                            setReceiveDrafts((prev) =>
                              prev.map((d, i) => (i === idx ? { ...d, batch_code: e.target.value } : d))
                            )
                          }
                          minLength={3}
                          className="input-base font-mono text-xs"
                          required
                        />
                      </FormField>
                      <FormField label="SL thực nhận" required>
                        <input
                          type="number"
                          min="0.001"
                          step="0.001"
                          value={draft.received_qty}
                          onChange={(e) =>
                            setReceiveDrafts((prev) =>
                              prev.map((d, i) => (i === idx ? { ...d, received_qty: e.target.value } : d))
                            )
                          }
                          className="input-base font-mono text-xs"
                          required
                        />
                      </FormField>
                    </div>
                    <div className="grid grid-cols-2 gap-2.5">
                      <FormField label="Hạn sử dụng (FEFO)">
                        <input
                          type="date"
                          value={draft.expiry_date}
                          onChange={(e) =>
                            setReceiveDrafts((prev) =>
                              prev.map((d, i) => (i === idx ? { ...d, expiry_date: e.target.value } : d))
                            )
                          }
                          className="input-base text-xs"
                        />
                      </FormField>
                      <FormField label="Bin tập kết / Staging" required>
                        <select
                          value={draft.staging_bin_id}
                          onChange={(e) =>
                            setReceiveDrafts((prev) =>
                              prev.map((d, i) => (i === idx ? { ...d, staging_bin_id: e.target.value } : d))
                            )
                          }
                          className="input-base text-xs"
                          required
                        >
                          <option value="">Chọn Bin tiếp nhận...</option>
                          {binsQ.data?.map((b) => (
                            <option key={b.id} value={b.id}>
                              {b.code} ({b.bin_type} — {b.status})
                            </option>
                          ))}
                        </select>
                      </FormField>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setReceiveTarget(null)} className="btn-secondary">
              Hủy
            </button>
            <button type="submit" disabled={receiveMut.isPending} className="btn-primary">
              Xác nhận Nhận hàng
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(putawayTarget)}
        title={`Xếp hàng vào kệ (Putaway) — ${putawayTarget?.order_code ?? ""}`}
        onClose={() => setPutawayTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            putawayMut.mutate();
          }}
          className="space-y-4"
        >
          <FormField label="Dòng hàng / Lô cần xếp kệ" required>
            <select
              value={putawayItemId}
              onChange={(e) => {
                setPutawayItemId(e.target.value);
                const found = putawayCandidates.find((it) => it.id === e.target.value);
                if (found) {
                  setPutQty(Number(found.accepted_qty) > 0 ? found.accepted_qty : found.received_qty);
                }
              }}
              className="input-base"
              required
            >
              <option value="">Chọn dòng hàng...</option>
              {putawayCandidates.map((it) => (
                <option key={it.id} value={it.id}>
                  {it.sku ?? it.product_id.slice(0, 8)} — {it.batch_code ?? "Lô"} (Đạt:{" "}
                  {formatQty(Number(it.accepted_qty) > 0 ? it.accepted_qty : it.received_qty)})
                </option>
              ))}
            </select>
          </FormField>
          <FormField label="Từ Bin Staging" required>
            <select value={fromBinId} onChange={(e) => setFromBinId(e.target.value)} className="input-base" required>
              <option value="">Chọn Bin nguồn...</option>
              {binsQ.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} ({b.bin_type})
                </option>
              ))}
            </select>
          </FormField>
          <FormField label="Đến Bin Lưu trữ Đích" required>
            <select value={toBinId} onChange={(e) => setToBinId(e.target.value)} className="input-base" required>
              <option value="">Chọn Bin đích...</option>
              {binsQ.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} ({b.bin_type} — {b.status})
                </option>
              ))}
            </select>
          </FormField>
          <FormField label="Số lượng xếp kệ" required>
            <input
              type="number"
              min="0.001"
              step="0.001"
              value={putQty}
              onChange={(e) => setPutQty(e.target.value)}
              className="input-base font-mono"
              required
            />
          </FormField>
          {putawayTarget && (
            <div className="grid grid-cols-1 gap-2 rounded-lg bg-slate-50 p-3 dark:bg-slate-800/50 sm:grid-cols-2">
              <ScanInput
                label="Quét QR Bin Đích (tùy chọn)"
                value={putawayScanBin}
                onChange={(v) => setPutawayScanBin(v)}
                onResolved={(res) => {
                  if (res.entity_type === "BIN" && res.entity_id) setToBinId(res.entity_id);
                }}
                warehouseId={putawayTarget.warehouse_id}
                expectedType="BIN"
                placeholder="Quét Location QR Bin đích..."
              />
              <ScanInput
                label="Quét Batch QR (tùy chọn)"
                value={putawayScanBatch}
                onChange={(v) => setPutawayScanBatch(v)}
                warehouseId={putawayTarget.warehouse_id}
                expectedType="BATCH"
                placeholder="Quét Batch QR lô hàng..."
              />
            </div>
          )}
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setPutawayTarget(null)} className="btn-secondary">
              Hủy
            </button>
            <button type="submit" disabled={putawayMut.isPending} className="btn-primary">
              Xác nhận Putaway
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
