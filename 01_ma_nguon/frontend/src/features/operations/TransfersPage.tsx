import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Check, CheckCircle2, PackageCheck, Plus, Truck, XCircle } from "lucide-react";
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
import { formatQty } from "@/utils/formatters";

interface TransferItemRow {
  id: string;
  product_id: string;
  sku?: string | null;
  product_name?: string | null;
  batch_id: string;
  batch_code?: string | null;
  from_bin_id: string;
  from_bin_code?: string | null;
  to_bin_id: string;
  to_bin_code?: string | null;
  quantity: string;
  received_qty: string;
  verified_by_scan?: boolean;
}

interface TransferRow {
  id: string;
  transfer_code: string;
  transfer_type: string;
  status: string;
  source_warehouse_id: string;
  dest_warehouse_id: string;
  items: TransferItemRow[];
}

interface StockOption {
  id: string;
  warehouse_id: string;
  bin_id: string;
  bin_code: string;
  product_id: string;
  sku: string;
  batch_id: string;
  batch_code: string;
  qty_available: string;
}

export const TransfersPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");

  const [createOpen, setCreateOpen] = useState(false);
  const [selectedStockId, setSelectedStockId] = useState("");
  const [destWhId, setDestWhId] = useState("");
  const [toBinId, setToBinId] = useState("");
  const [transferQty, setTransferQty] = useState("10");

  const [completeTarget, setCompleteTarget] = useState<TransferRow | null>(null);
  const [receivedMap, setReceivedMap] = useState<Record<string, string>>({});
  const [scanBinMap, setScanBinMap] = useState<Record<string, string>>({});
  const [scanBatchMap, setScanBatchMap] = useState<Record<string, string>>({});

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["stock-transfers", statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : "";
      return apiRequest<TransferRow[]>(`/stock-transfers${q}`);
    },
  });

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; name: string }>>("/warehouses")).data,
  });
  const stocksQ = useQuery({
    queryKey: ["transfer-source-stocks"],
    queryFn: async () => (await apiRequest<StockOption[]>("/inventory/stocks?page=1&page_size=50")).data,
    enabled: createOpen,
  });
  const destBinsQ = useQuery({
    queryKey: ["transfer-dest-bins", destWhId],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; status: string }>>(`/bins?warehouse_id=${destWhId}`)).data,
    enabled: createOpen && Boolean(destWhId),
  });

  const createMut = useMutation({
    mutationFn: async () => {
      const src = stocksQ.data?.find((s) => s.id === selectedStockId);
      if (!src) throw new Error("Vui lòng chọn lô tồn kho nguồn");
      const transferType = src.warehouse_id === destWhId ? "INTRA_WAREHOUSE" : "INTER_WAREHOUSE";
      return apiRequest("/stock-transfers", {
        method: "POST",
        body: JSON.stringify({
          source_warehouse_id: src.warehouse_id,
          dest_warehouse_id: destWhId,
          transfer_type: transferType,
          items: [
            {
              product_id: src.product_id,
              batch_id: src.batch_id,
              from_bin_id: src.bin_id,
              to_bin_id: toBinId,
              quantity: transferQty,
            },
          ],
        }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã tạo lệnh điều chuyển (DRAFT)");
      setCreateOpen(false);
      void qc.invalidateQueries({ queryKey: ["stock-transfers"] });
    },
    onError: (err) => toast("error", "Lỗi tạo lệnh điều chuyển", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const actionMut = useMutation({
    mutationFn: async ({ id, action }: { id: string; action: "approve" | "dispatch" | "cancel" }) =>
      apiRequest(`/stock-transfers/${id}/${action}`, { method: "POST" }),
    onSuccess: (_d, vars) => {
      toast("success", `Đã thực hiện ${vars.action.toUpperCase()} lệnh điều chuyển`);
      void qc.invalidateQueries({ queryKey: ["stock-transfers"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
    },
    onError: (err) => toast("error", "Thao tác thất bại", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const completeMut = useMutation({
    mutationFn: async () => {
      if (!completeTarget) return;
      return apiRequest(`/stock-transfers/${completeTarget.id}/complete`, {
        method: "POST",
        body: JSON.stringify({
          items: completeTarget.items.map((it) => {
            const sb = scanBinMap[it.id]?.trim();
            const sl = scanBatchMap[it.id]?.trim();
            return {
              transfer_item_id: it.id,
              received_qty: receivedMap[it.id] ?? it.quantity,
              scan_proof:
                sb || sl
                  ? {
                      scanned_bin_code: sb || null,
                      scanned_batch_or_barcode: sl || null,
                      device_type: "WEB_WEDGE",
                    }
                  : null,
            };
          }),
        }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã xác nhận nhận hàng điều chuyển & đồng bộ 3D");
      setCompleteTarget(null);
      void qc.invalidateQueries({ queryKey: ["stock-transfers"] });
      void qc.invalidateQueries({ queryKey: ["inventory-stocks"] });
    },
    onError: (err) => toast("error", "Không thể hoàn tất điều chuyển", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const openComplete = (trf: TransferRow) => {
    const init: Record<string, string> = {};
    for (const it of trf.items) init[it.id] = it.quantity;
    setReceivedMap(init);
    setScanBinMap({});
    setScanBatchMap({});
    setCompleteTarget(trf);
  };

  const rows = data?.data ?? [];

  const columns: Column<TransferRow>[] = [
    { key: "code", header: "Mã điều chuyển", render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.transfer_code}</span> },
    { key: "type", header: "Loại hình", render: (r) => <StatusBadge value={r.transfer_type} showDot={false} /> },
    { key: "items", header: "Số dòng", align: "right", render: (r) => <span className="font-mono text-xs">{r.items.length}</span> },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "act",
      header: "Thao tác",
      align: "right",
      render: (r) => (
        <div className="flex justify-end flex-wrap gap-1.5">
          {r.status === "DRAFT" && hasPermission("transfer:approve") && (
            <button onClick={() => actionMut.mutate({ id: r.id, action: "approve" })} className="btn-primary px-2.5 py-1 text-xs">
              <Check className="h-3.5 w-3.5" /> Duyệt
            </button>
          )}
          {r.status === "APPROVED" && hasPermission("transfer:dispatch") && (
            <button onClick={() => actionMut.mutate({ id: r.id, action: "dispatch" })} className="btn-primary px-2.5 py-1 text-xs">
              <Truck className="h-3.5 w-3.5" /> Xuất chuyển
            </button>
          )}
          {r.status === "IN_TRANSIT" && hasPermission("transfer:receive") && r.items.length > 0 && (
            <button onClick={() => openComplete(r)} className="btn-primary px-2.5 py-1 text-xs">
              <PackageCheck className="h-3.5 w-3.5" /> Nhận hàng đích
            </button>
          )}
          {["DRAFT", "APPROVED"].includes(r.status) && hasPermission("transfer:approve") && (
            <button
              onClick={() => actionMut.mutate({ id: r.id, action: "cancel" })}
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
        title="Điều chuyển Kho (Stock Transfers)"
        subtitle="Điều chuyển nội kho, liên kho và tái cân bằng 2 pha kèm phát hiện hao hụt (BR-14)"
        actions={
          hasPermission("transfer:create") && (
            <button onClick={() => setCreateOpen(true)} className="btn-primary">
              <Plus className="h-4 w-4" /> Tạo lệnh điều chuyển
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng lệnh điều chuyển" value={rows.length} icon={<ArrowLeftRight className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang vận chuyển (IN_TRANSIT)" value={rows.filter((r) => r.status === "IN_TRANSIT").length} icon={<Truck className="h-4 w-4" />} accent="amber" />
        <KPIStatCard label="Đã hoàn tất" value={rows.filter((r) => r.status === "COMPLETED").length} icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
      </div>

      <FilterToolbar>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-base w-48">
          <option value="">Tất cả trạng thái</option>
          <option value="DRAFT">DRAFT</option>
          <option value="APPROVED">APPROVED</option>
          <option value="IN_TRANSIT">IN_TRANSIT</option>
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
      />

      <Modal open={createOpen} title="Tạo lệnh Điều chuyển Kho" onClose={() => setCreateOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-4">
          <FormField label="Lô tồn kho & Bin nguồn" required>
            <select value={selectedStockId} onChange={(e) => setSelectedStockId(e.target.value)} className="input-base" required>
              <option value="">Chọn tồn khả dụng...</option>
              {stocksQ.data?.filter((s) => Number(s.qty_available) > 0).map((s) => (
                <option key={s.id} value={s.id}>{s.bin_code} | {s.sku} | {s.batch_code} (KD: {s.qty_available})</option>
              ))}
            </select>
          </FormField>
          <FormField label="Kho đích" required>
            <select value={destWhId} onChange={(e) => { setDestWhId(e.target.value); setToBinId(""); }} className="input-base" required>
              <option value="">Chọn kho đích...</option>
              {whQ.data?.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
            </select>
          </FormField>
          <FormField label="Bin đích" required>
            <select value={toBinId} onChange={(e) => setToBinId(e.target.value)} className="input-base" required>
              <option value="">Chọn Bin đích...</option>
              {destBinsQ.data?.map((b) => <option key={b.id} value={b.id}>{b.code} ({b.status})</option>)}
            </select>
          </FormField>
          <FormField label="Số lượng chuyển" required>
            <input type="number" min="0.001" step="0.001" value={transferQty} onChange={(e) => setTransferQty(e.target.value)} className="input-base font-mono" required />
          </FormField>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setCreateOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">Tạo lệnh</button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(completeTarget)} title={`Xác nhận Nhận hàng Đích — ${completeTarget?.transfer_code ?? ""}`} onClose={() => setCompleteTarget(null)}>
        <form onSubmit={(e) => { e.preventDefault(); completeMut.mutate(); }} className="space-y-4">
          <div className="space-y-3">
            {completeTarget?.items.map((it) => (
              <div key={it.id} className="space-y-2.5 rounded-lg border border-[var(--border-hairline)] p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-mono font-semibold text-slate-900 dark:text-white">
                      {it.sku ?? it.product_id.slice(0, 8)} • Lô {it.batch_code ?? it.batch_id.slice(0, 8)}
                    </p>
                    <p className="text-[11px] text-slate-500">
                      {it.from_bin_code ?? it.from_bin_id.slice(0, 8)} → <strong>{it.to_bin_code ?? it.to_bin_id.slice(0, 8)}</strong> · SL xuất:{" "}
                      <strong className="tabular-nums">{formatQty(it.quantity)}</strong>
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="text-slate-500">SL thực nhận:</label>
                    <input
                      type="number"
                      min="0"
                      max={it.quantity}
                      step="0.001"
                      value={receivedMap[it.id] ?? it.quantity}
                      onChange={(e) => setReceivedMap((prev) => ({ ...prev, [it.id]: e.target.value }))}
                      className="input-base w-24 font-mono"
                      required
                    />
                  </div>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <ScanInput
                    value={scanBinMap[it.id] ?? ""}
                    onChange={(v) => setScanBinMap((prev) => ({ ...prev, [it.id]: v }))}
                    warehouseId={completeTarget.dest_warehouse_id}
                    expectedType="BIN"
                    placeholder={`Quét QR Bin đích (${it.to_bin_code ?? "Bin"})...`}
                  />
                  <ScanInput
                    value={scanBatchMap[it.id] ?? ""}
                    onChange={(v) => setScanBatchMap((prev) => ({ ...prev, [it.id]: v }))}
                    warehouseId={completeTarget.dest_warehouse_id}
                    expectedType="BATCH"
                    placeholder={`Quét Batch QR (${it.batch_code ?? "Lô"})...`}
                  />
                </div>
              </div>
            ))}
          </div>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setCompleteTarget(null)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={completeMut.isPending} className="btn-primary">Hoàn tất Điều chuyển</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
