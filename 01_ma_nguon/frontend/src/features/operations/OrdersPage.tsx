import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRightCircle, Calendar, Check, CheckCircle2, ClipboardList, DollarSign, Eye, Plus, Truck, XCircle } from "lucide-react";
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
  SearchInput,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateVN, formatQty, formatVND } from "@/utils/formatters";

interface SalesOrderRow {
  id: string;
  order_code: string;
  customer_name: string;
  customer_code?: string;
  shipping_address?: string;
  status: string;
  priority: string;
  due_date: string;
  total_amount: string;
}

interface SalesOrderDetail extends SalesOrderRow {
  warehouse_id: string;
  customer_phone?: string | null;
  items: Array<{
    id: string;
    product_id: string;
    sku: string | null;
    product_name: string | null;
    ordered_qty: string;
    allocated_qty: string;
    shipped_qty: string;
    unit_price: string;
  }>;
  outbound_orders: Array<{ id: string; order_code: string; status: string }>;
}

export const OrdersPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<SalesOrderRow | null>(null);
  const [open, setOpen] = useState(false);
  const [whId, setWhId] = useState("");
  const [prodId, setProdId] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [shippingAddress, setShippingAddress] = useState("TP. Hồ Chí Minh");
  const [priority, setPriority] = useState("NORMAL");
  const [qty, setQty] = useState("25");
  const [unitPrice, setUnitPrice] = useState("350000");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["sales-orders", statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : "";
      return apiRequest<SalesOrderRow[]>(`/sales-orders${q}`);
    },
  });

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<Array<{ id: string; code: string; name: string }>>("/warehouses")).data,
  });
  const prodQ = useQuery({
    queryKey: ["products-all"],
    queryFn: async () => (await apiRequest<Array<{ id: string; sku: string; name: string }>>("/products?page_size=50")).data,
  });

  const detailQ = useQuery({
    queryKey: ["sales-order-detail", selected?.id],
    queryFn: async () => (await apiRequest<SalesOrderDetail>(`/sales-orders/${selected!.id}`)).data,
    enabled: Boolean(selected?.id),
  });

  const confirmMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/sales-orders/${id}/confirm`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã xác nhận đơn bán hàng");
      void qc.invalidateQueries({ queryKey: ["sales-orders"] });
      void qc.invalidateQueries({ queryKey: ["sales-order-detail"] });
    },
    onError: (err) => toast("error", "Không thể xác nhận đơn", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const cancelMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/sales-orders/${id}/cancel`, { method: "POST" }),
    onSuccess: () => {
      toast("info", "Đã hủy đơn bán hàng");
      void qc.invalidateQueries({ queryKey: ["sales-orders"] });
      void qc.invalidateQueries({ queryKey: ["sales-order-detail"] });
    },
    onError: (err) => toast("error", "Không thể hủy đơn", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const spawnOutboundMut = useMutation({
    mutationFn: async (id: string) =>
      apiRequest<{ id: string; order_code: string }>(`/sales-orders/${id}/create-outbound`, {
        method: "POST",
        body: JSON.stringify({ picking_strategy: "FEFO" }),
      }),
    onSuccess: (res) => {
      toast("success", `Đã tạo phiếu xuất kho ${res.data.order_code}`, "Chuyển sang trang Xuất kho để phân bổ FEFO.");
      void qc.invalidateQueries({ queryKey: ["sales-orders"] });
      void qc.invalidateQueries({ queryKey: ["sales-order-detail"] });
      void qc.invalidateQueries({ queryKey: ["outbound-orders"] });
    },
    onError: (err) => toast("error", "Không thể tạo phiếu xuất", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/sales-orders", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: whId,
          customer_name: customerName.trim(),
          customer_code: `CUS-${Date.now().toString().slice(-4)}`,
          shipping_address: shippingAddress.trim() || "TP. Hồ Chí Minh",
          priority,
          due_date: new Date(Date.now() + 5 * 86400000).toISOString().slice(0, 10),
          items: [{ product_id: prodId, ordered_qty: qty, unit_price: unitPrice }],
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo đơn bán hàng mới");
      setOpen(false);
      setCustomerName("");
      void qc.invalidateQueries({ queryKey: ["sales-orders"] });
    },
    onError: (err) => toast("error", "Lỗi tạo đơn hàng", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rows = data?.data ?? [];
  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (r) => r.order_code.toLowerCase().includes(q) || r.customer_name.toLowerCase().includes(q)
    );
  }, [rows, search]);

  const metrics = useMemo(() => {
    const active = rows.filter((r) => !["DELIVERED", "CANCELLED"].includes(r.status)).length;
    const shipped = rows.filter((r) => ["SHIPPED", "DELIVERED"].includes(r.status)).length;
    const totalValue = rows
      .filter((r) => r.status !== "CANCELLED")
      .reduce((acc, r) => acc + Number(r.total_amount || 0), 0);
    return { total: rows.length, active, shipped, totalValue };
  }, [rows]);

  const columns: Column<SalesOrderRow>[] = [
    {
      key: "code",
      header: "Mã đơn bán",
      render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.order_code}</span>,
    },
    {
      key: "cus",
      header: "Khách hàng",
      render: (r) => <span className="font-medium text-slate-900 dark:text-white">{r.customer_name}</span>,
    },
    { key: "prio", header: "Ưu tiên", render: (r) => <StatusBadge value={r.priority} /> },
    {
      key: "due",
      header: "Hạn giao",
      render: (r) => (
        <span className="inline-flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-400 tabular-nums">
          <Calendar className="h-3.5 w-3.5 text-slate-400" />
          {formatDateVN(r.due_date)}
        </span>
      ),
    },
    {
      key: "amt",
      header: "Tổng giá trị",
      align: "right",
      render: (r) => <span className="font-semibold text-slate-900 dark:text-white">{formatVND(r.total_amount)}</span>,
    },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "act",
      header: "",
      align: "right",
      render: (r) => (
        <div className="flex justify-end gap-1.5">
          {r.status === "DRAFT" && hasPermission("sales_order:approve") && (
            <button
              type="button"
              disabled={confirmMut.isPending}
              onClick={() => confirmMut.mutate(r.id)}
              className="btn-primary px-2 py-1 text-xs"
            >
              <Check className="h-3.5 w-3.5" /> Xác nhận
            </button>
          )}
          {(r.status === "CONFIRMED" || r.status === "ALLOCATED") && hasPermission("outbound:create") && (
            <button
              type="button"
              disabled={spawnOutboundMut.isPending}
              onClick={() => spawnOutboundMut.mutate(r.id)}
              className="btn-secondary px-2 py-1 text-xs"
              title="Tạo phiếu xuất kho liên kết 1-click"
            >
              <ArrowRightCircle className="h-3.5 w-3.5" /> Tạo xuất kho
            </button>
          )}
          <button
            type="button"
            onClick={() => setSelected(r)}
            className="btn-ghost px-2 py-1 text-xs"
            title="Xem chi tiết đơn hàng"
          >
            <Eye className="h-3.5 w-3.5" /> Chi tiết
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Đơn bán hàng (Sales Orders)"
        subtitle="Theo dõi đơn đặt hàng của khách hàng và đồng bộ trạng thái xuất kho theo quy tắc BR-13"
        actions={
          hasPermission("sales_order:create") && (
            <button onClick={() => setOpen(true)} className="btn-primary">
              <Plus className="h-4 w-4" /> Tạo đơn hàng
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KPIStatCard label="Tổng đơn bán" value={metrics.total} hint="Theo bộ lọc hiện tại" icon={<ClipboardList className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang xử lý" value={metrics.active} hint="Chờ soạn & xuất kho" icon={<Truck className="h-4 w-4" />} accent="amber" />
        <KPIStatCard label="Đã giao / Xuất" value={metrics.shipped} hint="SHIPPED & DELIVERED" icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Giá trị đơn hợp lệ" value={formatVND(metrics.totalValue)} hint="Không gồm đơn hủy" icon={<DollarSign className="h-4 w-4" />} accent="teal" />
      </div>

      <FilterToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="Tìm theo mã đơn hoặc tên khách hàng..." className="w-full sm:w-72" />
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-base w-full sm:w-48">
          <option value="">Tất cả trạng thái</option>
          <option value="DRAFT">DRAFT</option>
          <option value="CONFIRMED">CONFIRMED</option>
          <option value="ALLOCATED">ALLOCATED</option>
          <option value="PICKING">PICKING</option>
          <option value="SHIPPED">SHIPPED</option>
          <option value="DELIVERED">DELIVERED</option>
          <option value="CANCELLED">CANCELLED</option>
        </select>
        {(search || statusFilter) && (
          <button
            type="button"
            onClick={() => {
              setSearch("");
              setStatusFilter("");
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
        emptyTitle="Chưa có đơn bán hàng nào"
        emptyDescription="Tạo đơn bán hàng mới hoặc điều chỉnh bộ lọc trạng thái."
      />

      <Drawer
        open={Boolean(selected)}
        title={selected ? `Đơn hàng ${selected.order_code}` : ""}
        subtitle={selected?.customer_name}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <StatusBadge value={detailQ.data?.status ?? selected.status} />
                <StatusBadge value={detailQ.data?.priority ?? selected.priority} />
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {(detailQ.data?.status ?? selected.status) === "DRAFT" && hasPermission("sales_order:approve") && (
                  <button
                    type="button"
                    disabled={confirmMut.isPending}
                    onClick={() => confirmMut.mutate(selected.id)}
                    className="btn-primary px-2.5 py-1 text-xs"
                  >
                    <Check className="h-3.5 w-3.5" /> Xác nhận đơn
                  </button>
                )}
                {["CONFIRMED", "ALLOCATED"].includes(detailQ.data?.status ?? selected.status) &&
                  hasPermission("outbound:create") && (
                    <button
                      type="button"
                      disabled={spawnOutboundMut.isPending}
                      onClick={() => spawnOutboundMut.mutate(selected.id)}
                      className="btn-primary px-2.5 py-1 text-xs"
                    >
                      <ArrowRightCircle className="h-3.5 w-3.5" /> Tạo phiếu xuất (1-click)
                    </button>
                  )}
                {["DRAFT", "CONFIRMED"].includes(detailQ.data?.status ?? selected.status) &&
                  hasPermission("sales_order:cancel") && (
                    <button
                      type="button"
                      disabled={cancelMut.isPending}
                      onClick={() => cancelMut.mutate(selected.id)}
                      className="btn-danger px-2.5 py-1 text-xs"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Hủy đơn
                    </button>
                  )}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-4 text-xs dark:border-slate-800 dark:bg-slate-800/40">
              <div>
                <p className="section-label">Mã đơn</p>
                <p className="mt-1 font-mono font-semibold text-slate-900 dark:text-white">{selected.order_code}</p>
              </div>
              <div>
                <p className="section-label">Hạn giao hàng</p>
                <p className="mt-1 font-medium text-slate-900 dark:text-white">{formatDateVN(selected.due_date)}</p>
              </div>
              <div>
                <p className="section-label">Khách hàng</p>
                <p className="mt-1 font-medium text-slate-900 dark:text-white">{selected.customer_name}</p>
              </div>
              <div>
                <p className="section-label">Tổng giá trị</p>
                <p className="mt-1 font-semibold tabular-nums text-indigo-700 dark:text-indigo-400">{formatVND(selected.total_amount)}</p>
              </div>
              {(detailQ.data?.shipping_address ?? selected.shipping_address) && (
                <div className="col-span-2">
                  <p className="section-label">Địa chỉ giao hàng</p>
                  <p className="mt-1 text-slate-700 dark:text-slate-300">
                    {detailQ.data?.shipping_address ?? selected.shipping_address}
                  </p>
                </div>
              )}
            </div>

            {detailQ.isLoading && <p className="text-xs text-slate-400">Đang tải chi tiết sản phẩm & phiếu xuất...</p>}

            {detailQ.data && (
              <>
                <div>
                  <p className="section-label mb-2">Chi tiết mặt hàng ({detailQ.data.items.length})</p>
                  <div className="divide-y divide-slate-100 rounded-lg border border-[var(--border-hairline)] dark:divide-slate-800">
                    {detailQ.data.items.map((it) => (
                      <div key={it.id} className="flex items-center justify-between gap-2 px-3 py-2.5 text-xs">
                        <div>
                          <p className="font-mono font-semibold text-slate-900 dark:text-slate-100">{it.sku ?? it.product_id}</p>
                          <p className="text-[11px] text-slate-500">{it.product_name ?? ""}</p>
                        </div>
                        <div className="text-right tabular-nums">
                          <p className="font-medium">
                            Đặt: <strong>{formatQty(it.ordered_qty)}</strong> · Phân bổ:{" "}
                            <strong className="text-blue-600">{formatQty(it.allocated_qty)}</strong> · Xuất:{" "}
                            <strong className="text-emerald-600">{formatQty(it.shipped_qty)}</strong>
                          </p>
                          <p className="text-[11px] text-slate-400">{formatVND(it.unit_price)} / đv</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <p className="section-label mb-2">Phiếu xuất kho liên kết ({detailQ.data.outbound_orders.length})</p>
                  {detailQ.data.outbound_orders.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-slate-200 p-3 text-center text-xs text-slate-400 dark:border-slate-800">
                      Chưa tạo phiếu xuất kho cho đơn hàng này.
                    </p>
                  ) : (
                    <div className="space-y-1.5">
                      {detailQ.data.outbound_orders.map((oo) => (
                        <div
                          key={oo.id}
                          className="flex items-center justify-between rounded-lg border border-[var(--border-hairline)] bg-slate-50/70 px-3 py-2 text-xs dark:bg-slate-900/50"
                        >
                          <span className="font-mono font-semibold text-indigo-700 dark:text-indigo-400">{oo.order_code}</span>
                          <StatusBadge value={oo.status} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
        )}
      </Drawer>

      <Modal open={open} title="Tạo đơn bán hàng mới" subtitle="Khởi tạo Sales Order và liên kết kho xuất hàng" onClose={() => setOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-4">
          <FormField label="Tên khách hàng" required>
            <input value={customerName} onChange={(e) => setCustomerName(e.target.value)} className="input-base" placeholder="VD: Công ty TNHH Phân phối ABC" required />
          </FormField>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField label="Kho xuất hàng" required>
              <select value={whId} onChange={(e) => setWhId(e.target.value)} className="input-base" required>
                <option value="">Chọn kho...</option>
                {whQ.data?.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
              </select>
            </FormField>
            <FormField label="Mức độ ưu tiên">
              <select value={priority} onChange={(e) => setPriority(e.target.value)} className="input-base">
                <option value="LOW">LOW</option>
                <option value="NORMAL">NORMAL</option>
                <option value="HIGH">HIGH</option>
                <option value="URGENT">URGENT</option>
              </select>
            </FormField>
          </div>
          <FormField label="Địa chỉ giao hàng">
            <input value={shippingAddress} onChange={(e) => setShippingAddress(e.target.value)} className="input-base" />
          </FormField>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <FormField label="Sản phẩm" required>
              <select value={prodId} onChange={(e) => setProdId(e.target.value)} className="input-base" required>
                <option value="">Chọn SKU...</option>
                {prodQ.data?.map((p) => <option key={p.id} value={p.id}>{p.sku}</option>)}
              </select>
            </FormField>
            <FormField label="Số lượng đặt" required>
              <input type="number" min="1" value={qty} onChange={(e) => setQty(e.target.value)} className="input-base tabular-nums" required />
            </FormField>
            <FormField label="Đơn giá (VND)" required>
              <input type="number" min="0" value={unitPrice} onChange={(e) => setUnitPrice(e.target.value)} className="input-base tabular-nums" required />
            </FormField>
          </div>
          <div className="flex justify-end gap-2 border-t border-slate-100 pt-4 dark:border-slate-800">
            <button type="button" onClick={() => setOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">Tạo đơn hàng</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
