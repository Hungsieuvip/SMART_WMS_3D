import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Award,
  CalendarClock,
  CheckCircle2,
  FilePlus2,
  RefreshCw,
  Send,
  ShoppingBag,
  Sparkles,
  Truck,
} from "lucide-react";
import { apiRequest } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { Modal, PageHeader } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { EmptyState, LoadingState } from "@/components/ui/StateViews";
import { formatDateVN, formatQty, formatVND } from "@/utils/formatters";

interface WarehouseRow {
  id: string;
  code: string;
  name: string;
}
interface SupplierRow {
  id: string;
  code: string;
  name: string;
}
interface ProductRow {
  id: string;
  sku: string;
  name: string;
  standard_cost?: string;
}
interface SuggestionRow {
  id: string;
  warehouse_id: string;
  warehouse_code: string | null;
  product_id: string;
  sku: string | null;
  product_name: string | null;
  supplier_name: string | null;
  available_qty: string;
  in_flight_po_qty: string;
  dynamic_rop: string;
  recommended_qty: string;
  urgency: string;
  status: string;
  rationale: string | null;
}
interface PrRow {
  id: string;
  pr_code: string;
  warehouse_code: string | null;
  source_type: string;
  status: string;
  needed_by: string;
  total_est_vnd: string;
  requester_name: string | null;
  items: Array<{ id: string; sku: string | null; requested_qty: string; est_unit_price: string }>;
}
interface PoItemRow {
  id: string;
  product_id: string;
  sku: string | null;
  product_name: string | null;
  ordered_qty: string;
  received_qty: string;
  remaining_qty: string;
  unit_price: string;
}
interface PoRow {
  id: string;
  po_code: string;
  warehouse_code: string | null;
  supplier_name: string | null;
  status: string;
  expected_delivery_date: string;
  total_amount: string;
  received_progress_pct: number;
  items: PoItemRow[];
}
interface ExpectedScheduleResp {
  as_of: string;
  overdue_count: number;
  total_expected_arrivals: number;
  arrivals: Array<{
    kind: string;
    id: string;
    code: string;
    asn_number?: string | null;
    warehouse_code: string | null;
    supplier_name: string | null;
    status: string;
    expected_date: string;
    is_overdue: boolean;
    remaining_qty: string;
    lines_count: number;
  }>;
}
interface SupplierEvalResp {
  period_start: string;
  period_end: string;
  evaluations: Array<{
    supplier_id: string;
    supplier_code: string | null;
    supplier_name: string | null;
    total_orders: number;
    on_time_delivery_pct: number;
    fill_rate_pct: number;
    qc_pass_rate_pct: number;
    avg_lead_time_days: number | null;
    recall_incidents: number;
    composite_score: number;
    tier: string;
  }>;
}

type TabKey = "REPLENISHMENT" | "PR" | "PO" | "SCHEDULE" | "SCORECARDS";

export const ProcurementPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();

  const [tab, setTab] = useState<TabKey>("REPLENISHMENT");
  const [selectedSuggIds, setSelectedSuggIds] = useState<string[]>([]);
  const [neededBy, setNeededBy] = useState<string>(() => {
    const d = new Date();
    d.setDate(d.getDate() + 7);
    return d.toISOString().slice(0, 10);
  });

  // Create Manual PR modal state
  const [prModalOpen, setPrModalOpen] = useState(false);
  const [prWhId, setPrWhId] = useState("");
  const [prProdId, setPrProdId] = useState("");
  const [prSupId, setPrSupId] = useState("");
  const [prQty, setPrQty] = useState("100");
  const [prPrice, setPrPrice] = useState("150000");

  // Create Partial Inbound/ASN modal state
  const [asnPo, setAsnPo] = useState<PoRow | null>(null);
  const [asnQtyMap, setAsnQtyMap] = useState<Record<string, string>>({});
  const [asnCarrier, setAsnCarrier] = useState("");
  const [asnPlate, setAsnPlate] = useState("");

  const warehousesQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<WarehouseRow[]>("/warehouses")).data,
  });
  const suppliersQ = useQuery({
    queryKey: ["suppliers-all"],
    queryFn: async () => (await apiRequest<SupplierRow[]>("/suppliers?page=1&page_size=100")).data,
  });
  const productsQ = useQuery({
    queryKey: ["products-all"],
    queryFn: async () => (await apiRequest<ProductRow[]>("/products?page=1&page_size=100")).data,
  });

  const suggQ = useQuery({
    queryKey: ["replenishment-suggestions"],
    queryFn: async () => (await apiRequest<SuggestionRow[]>("/replenishment/suggestions?status=OPEN")).data,
  });
  const prsQ = useQuery({
    queryKey: ["purchase-requisitions"],
    queryFn: async () => (await apiRequest<PrRow[]>("/purchase-requisitions")).data,
  });
  const posQ = useQuery({
    queryKey: ["purchase-orders"],
    queryFn: async () => (await apiRequest<PoRow[]>("/purchase-orders")).data,
  });
  const schedQ = useQuery({
    queryKey: ["expected-receiving-schedule"],
    queryFn: async () => (await apiRequest<ExpectedScheduleResp>("/inbound-orders/expected-schedule")).data,
  });
  const evalQ = useQuery({
    queryKey: ["supplier-evaluations"],
    queryFn: async () => (await apiRequest<SupplierEvalResp>("/suppliers/evaluations")).data,
  });

  const invalidateAll = () => {
    void qc.invalidateQueries({ queryKey: ["replenishment-suggestions"] });
    void qc.invalidateQueries({ queryKey: ["purchase-requisitions"] });
    void qc.invalidateQueries({ queryKey: ["purchase-orders"] });
    void qc.invalidateQueries({ queryKey: ["expected-receiving-schedule"] });
    void qc.invalidateQueries({ queryKey: ["supplier-evaluations"] });
  };

  const refreshSuggMut = useMutation({
    mutationFn: () => apiRequest("/replenishment/suggestions/refresh", { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã tính toán lại đề xuất bổ sung tồn kho từ ROP động.");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi làm mới đề xuất"),
  });

  const convertSuggMut = useMutation({
    mutationFn: () =>
      apiRequest("/replenishment/suggestions/convert-to-pr", {
        method: "POST",
        body: JSON.stringify({ suggestion_ids: selectedSuggIds, needed_by: neededBy }),
      }),
    onSuccess: () => {
      toast("success", `Đã chuyển ${selectedSuggIds.length} đề xuất thành Yêu cầu mua hàng (PR) nháp.`);
      setSelectedSuggIds([]);
      setTab("PR");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Không thể chuyển thành PR"),
  });

  const createPrMut = useMutation({
    mutationFn: () =>
      apiRequest("/purchase-requisitions", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: prWhId || warehousesQ.data?.[0]?.id,
          needed_by: neededBy,
          items: [
            {
              product_id: prProdId || productsQ.data?.[0]?.id,
              preferred_supplier_id: prSupId || null,
              requested_qty: Number(prQty),
              est_unit_price: Number(prPrice),
            },
          ],
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo Yêu cầu mua hàng (PR) mới.");
      setPrModalOpen(false);
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi tạo PR"),
  });

  const submitPrMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/purchase-requisitions/${id}/submit`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã gửi PR vào luồng phê duyệt đa cấp.");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi gửi duyệt PR"),
  });

  const convertPrMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/purchase-requisitions/${id}/convert-to-po`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã tách PR thành Đơn đặt hàng (PO) theo nhà cung cấp.");
      setTab("PO");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi chuyển PR sang PO"),
  });

  const approvePoMut = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/purchase-orders/${id}/approve`, { method: "POST", body: JSON.stringify({ use_workflow: false }) }),
    onSuccess: () => {
      toast("success", "Đã phê duyệt Đơn đặt hàng (PO).");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi phê duyệt PO"),
  });

  const sendPoMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/purchase-orders/${id}/send`, { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã gửi PO cho nhà cung cấp & xếp hàng chờ Outbox.");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi gửi PO"),
  });

  const createAsnMut = useMutation({
    mutationFn: () => {
      if (!asnPo) throw new Error("Thiếu thông tin PO");
      const items = asnPo.items
        .map((it) => ({
          purchase_order_item_id: it.id,
          expected_qty: Number(asnQtyMap[it.id] ?? it.remaining_qty),
        }))
        .filter((x) => x.expected_qty > 0);
      return apiRequest(`/purchase-orders/${asnPo.id}/create-inbound`, {
        method: "POST",
        body: JSON.stringify({
          carrier_name: asnCarrier || null,
          vehicle_plate: asnPlate || null,
          items,
        }),
      });
    },
    onSuccess: () => {
      toast("success", "Đã tạo Phiếu nhập (ASN/GRN) gắn kết với PO thành công.");
      setAsnPo(null);
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi tạo phiếu nhập từ PO"),
  });

  const closePoMut = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/purchase-orders/${id}/close`, { method: "POST", body: JSON.stringify({ reason: "Đóng thủ công" }) }),
    onSuccess: () => {
      toast("success", "Đã đóng Đơn đặt hàng (PO).");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi đóng PO"),
  });

  const recalcScoreMut = useMutation({
    mutationFn: () => apiRequest("/suppliers/evaluations/recalculate", { method: "POST" }),
    onSuccess: () => {
      toast("success", "Đã tính toán lại bảng điểm Nhà cung cấp.");
      invalidateAll();
    },
    onError: (e) => toast("error", e instanceof Error ? e.message : "Lỗi tính lại bảng điểm"),
  });

  const kpis = useMemo(
    () => ({
      openSuggs: (suggQ.data ?? []).length,
      openPrs: (prsQ.data ?? []).filter((p) => ["DRAFT", "SUBMITTED", "APPROVED"].includes(p.status)).length,
      openPos: (posQ.data ?? []).filter((p) => ["APPROVED", "SENT", "PARTIALLY_RECEIVED"].includes(p.status)).length,
      overdueArrivals: schedQ.data?.overdue_count ?? 0,
    }),
    [suggQ.data, prsQ.data, posQ.data, schedQ.data]
  );

  const openAsnModal = (po: PoRow) => {
    const map: Record<string, string> = {};
    po.items.forEach((it) => {
      map[it.id] = it.remaining_qty;
    });
    setAsnQtyMap(map);
    setAsnCarrier("");
    setAsnPlate("");
    setAsnPo(po);
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Mua hàng & Cung ứng (PR / PO / ASN)"
        subtitle="Chu trình khép kín: Đề xuất bổ sung tự động → PR phê duyệt đa cấp → PO → Nhận hàng nhiều chuyến → Bảng điểm NCC."
        actions={
          hasPermission("procurement:create") ? (
            <button
              type="button"
              onClick={() => setPrModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3.5 py-2 text-sm font-semibold text-white shadow-sm hover:bg-brand-700"
            >
              <FilePlus2 className="h-4 w-4" /> Tạo PR thủ công
            </button>
          ) : null
        }
      />

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="text-xs text-slate-500">Đề xuất bổ sung (OPEN)</div>
          <div className="mt-1 text-2xl font-bold text-amber-600">{kpis.openSuggs}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="text-xs text-slate-500">PR đang xử lý</div>
          <div className="mt-1 text-2xl font-bold text-brand-600">{kpis.openPrs}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="text-xs text-slate-500">PO đang chờ giao hàng</div>
          <div className="mt-1 text-2xl font-bold text-indigo-600">{kpis.openPos}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="text-xs text-slate-500">Lịch hàng về trễ hạn</div>
          <div className="mt-1 text-2xl font-bold text-rose-600">{kpis.overdueArrivals}</div>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2 dark:border-slate-800">
        {(
          [
            { key: "REPLENISHMENT", label: "1. Đề xuất Bổ sung", icon: Sparkles },
            { key: "PR", label: "2. Yêu cầu Mua (PR)", icon: FilePlus2 },
            { key: "PO", label: "3. Đơn Đặt hàng (PO)", icon: ShoppingBag },
            { key: "SCHEDULE", label: "4. Lịch Nhập Dự kiến", icon: CalendarClock },
            { key: "SCORECARDS", label: "5. Bảng điểm NCC", icon: Award },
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

      {/* TAB 1: REPLENISHMENT SUGGESTIONS */}
      {tab === "REPLENISHMENT" && (
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="font-medium text-slate-600 dark:text-slate-300">Ngày cần hàng:</span>
              <input
                type="date"
                value={neededBy}
                onChange={(e) => setNeededBy(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => refreshSuggMut.mutate()}
                disabled={refreshSuggMut.isPending}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700"
              >
                <RefreshCw className="h-3.5 w-3.5" /> Tính lại ROP
              </button>
              {hasPermission("procurement:create") && (
                <button
                  type="button"
                  disabled={selectedSuggIds.length === 0 || convertSuggMut.isPending}
                  onClick={() => convertSuggMut.mutate()}
                  className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
                >
                  Chuyển {selectedSuggIds.length} dòng → PR <ArrowRight className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          {suggQ.isLoading ? (
            <LoadingState />
          ) : (suggQ.data ?? []).length === 0 ? (
            <EmptyState title="Không có đề xuất bổ sung nào đang mở" description="Tồn kho hiện đạt ngưỡng an toàn." />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                  <tr>
                    <th className="py-2 pr-2">Chọn</th>
                    <th className="py-2 pr-3">Kho / SKU</th>
                    <th className="py-2 pr-3">Mức độ</th>
                    <th className="py-2 pr-3 text-right">Khả dụng</th>
                    <th className="py-2 pr-3 text-right">Đang về (PO)</th>
                    <th className="py-2 pr-3 text-right">ROP động</th>
                    <th className="py-2 pr-3 text-right">SL Đề xuất</th>
                    <th className="py-2">NCC ưu tiên</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {(suggQ.data ?? []).map((s) => {
                    const checked = selectedSuggIds.includes(s.id);
                    return (
                      <tr key={s.id}>
                        <td className="py-2 pr-2">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setSelectedSuggIds((prev) =>
                                prev.includes(s.id) ? prev.filter((x) => x !== s.id) : [...prev, s.id]
                              )
                            }
                          />
                        </td>
                        <td className="py-2 pr-3">
                          <div className="font-semibold">{s.sku}</div>
                          <div className="text-[11px] text-slate-500">
                            {s.warehouse_code} · {s.product_name}
                          </div>
                        </td>
                        <td className="py-2 pr-3">
                          <StatusBadge value={s.urgency} />
                        </td>
                        <td className="py-2 pr-3 text-right">{formatQty(s.available_qty)}</td>
                        <td className="py-2 pr-3 text-right">{formatQty(s.in_flight_po_qty)}</td>
                        <td className="py-2 pr-3 text-right">{formatQty(s.dynamic_rop)}</td>
                        <td className="py-2 pr-3 text-right font-bold text-brand-600">
                          {formatQty(s.recommended_qty)}
                        </td>
                        <td className="py-2 text-slate-600 dark:text-slate-300">{s.supplier_name ?? "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: PURCHASE REQUISITIONS */}
      {tab === "PR" && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          {prsQ.isLoading ? (
            <LoadingState />
          ) : (prsQ.data ?? []).length === 0 ? (
            <EmptyState title="Chưa có Yêu cầu mua hàng (PR)" description="Tạo PR thủ công hoặc chuyển từ Đề xuất bổ sung." />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                  <tr>
                    <th className="py-2 pr-3">Mã PR</th>
                    <th className="py-2 pr-3">Kho / Nguồn</th>
                    <th className="py-2 pr-3">Trạng thái</th>
                    <th className="py-2 pr-3">Cần trước</th>
                    <th className="py-2 pr-3 text-right">Ước tính (VND)</th>
                    <th className="py-2 pr-3">Số dòng</th>
                    <th className="py-2 text-right">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {(prsQ.data ?? []).map((pr) => (
                    <tr key={pr.id}>
                      <td className="py-2.5 pr-3 font-semibold">{pr.pr_code}</td>
                      <td className="py-2.5 pr-3">
                        {pr.warehouse_code} · <span className="text-slate-500">{pr.source_type}</span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge value={pr.status} />
                      </td>
                      <td className="py-2.5 pr-3">{formatDateVN(pr.needed_by)}</td>
                      <td className="py-2.5 pr-3 text-right font-semibold">{formatVND(pr.total_est_vnd)}</td>
                      <td className="py-2.5 pr-3">{pr.items.length} SKU</td>
                      <td className="py-2.5 text-right">
                        <div className="inline-flex gap-1.5">
                          {pr.status === "DRAFT" && hasPermission("procurement:create") && (
                            <button
                              type="button"
                              onClick={() => submitPrMut.mutate(pr.id)}
                              className="rounded-md bg-brand-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-brand-700"
                            >
                              Gửi duyệt
                            </button>
                          )}
                          {pr.status === "APPROVED" && hasPermission("procurement:approve") && (
                            <button
                              type="button"
                              onClick={() => convertPrMut.mutate(pr.id)}
                              className="rounded-md bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                            >
                              Tạo PO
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
      )}

      {/* TAB 3: PURCHASE ORDERS */}
      {tab === "PO" && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          {posQ.isLoading ? (
            <LoadingState />
          ) : (posQ.data ?? []).length === 0 ? (
            <EmptyState title="Chưa có Đơn đặt hàng (PO)" description="Chuyển đổi PR đã duyệt sang PO." />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                  <tr>
                    <th className="py-2 pr-3">Mã PO</th>
                    <th className="py-2 pr-3">Kho / NCC</th>
                    <th className="py-2 pr-3">Trạng thái</th>
                    <th className="py-2 pr-3">ETA</th>
                    <th className="py-2 pr-3">Tiến độ nhận</th>
                    <th className="py-2 pr-3 text-right">Tổng tiền</th>
                    <th className="py-2 text-right">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {(posQ.data ?? []).map((po) => (
                    <tr key={po.id}>
                      <td className="py-2.5 pr-3 font-semibold">{po.po_code}</td>
                      <td className="py-2.5 pr-3">
                        <div>{po.supplier_name}</div>
                        <div className="text-[11px] text-slate-500">{po.warehouse_code}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge value={po.status} />
                      </td>
                      <td className="py-2.5 pr-3">{formatDateVN(po.expected_delivery_date)}</td>
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-2">
                          <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700">
                            <div
                              className="h-full bg-emerald-500"
                              style={{ width: `${Math.min(100, po.received_progress_pct)}%` }}
                            />
                          </div>
                          <span>{po.received_progress_pct}%</span>
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-semibold">{formatVND(po.total_amount)}</td>
                      <td className="py-2.5 text-right">
                        <div className="inline-flex flex-wrap justify-end gap-1">
                          {po.status === "DRAFT" && hasPermission("procurement:approve") && (
                            <button
                              type="button"
                              onClick={() => approvePoMut.mutate(po.id)}
                              className="inline-flex items-center gap-1 rounded-md bg-brand-600 px-2 py-1 text-[11px] font-semibold text-white"
                            >
                              <CheckCircle2 className="h-3 w-3" /> Duyệt
                            </button>
                          )}
                          {po.status === "APPROVED" && hasPermission("procurement:approve") && (
                            <button
                              type="button"
                              onClick={() => sendPoMut.mutate(po.id)}
                              className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2 py-1 text-[11px] font-semibold text-white"
                            >
                              <Send className="h-3 w-3" /> Gửi NCC
                            </button>
                          )}
                          {["APPROVED", "SENT", "PARTIALLY_RECEIVED"].includes(po.status) &&
                            hasPermission("inbound:create") && (
                              <button
                                type="button"
                                onClick={() => openAsnModal(po)}
                                className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2 py-1 text-[11px] font-semibold text-white"
                              >
                                <Truck className="h-3 w-3" /> Tạo ASN/Nhập
                              </button>
                            )}
                          {!["CLOSED", "CANCELLED"].includes(po.status) && hasPermission("procurement:approve") && (
                            <button
                              type="button"
                              onClick={() => closePoMut.mutate(po.id)}
                              className="rounded-md border border-slate-300 px-2 py-1 text-[11px] font-medium text-slate-600 dark:border-slate-700 dark:text-slate-300"
                            >
                              Đóng PO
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
      )}

      {/* TAB 4: EXPECTED RECEIVING SCHEDULE */}
      {tab === "SCHEDULE" && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          {schedQ.isLoading ? (
            <LoadingState />
          ) : (schedQ.data?.arrivals ?? []).length === 0 ? (
            <EmptyState title="Không có chuyến hàng dự kiến trong 30 ngày tới" />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                  <tr>
                    <th className="py-2 pr-3">Loại / Mã</th>
                    <th className="py-2 pr-3">Kho / NCC</th>
                    <th className="py-2 pr-3">Ngày dự kiến (ETA)</th>
                    <th className="py-2 pr-3">Trạng thái</th>
                    <th className="py-2 text-right">SL còn chờ nhập</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {(schedQ.data?.arrivals ?? []).map((a) => (
                    <tr key={`${a.kind}-${a.id}`}>
                      <td className="py-2.5 pr-3">
                        <span className="font-semibold">{a.code}</span>{" "}
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] dark:bg-slate-800">{a.kind}</span>
                      </td>
                      <td className="py-2.5 pr-3">
                        {a.warehouse_code} · {a.supplier_name}
                      </td>
                      <td className={`py-2.5 pr-3 font-medium ${a.is_overdue ? "text-rose-600" : ""}`}>
                        {formatDateVN(a.expected_date)} {a.is_overdue ? "(Trễ hạn)" : ""}
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge value={a.status} />
                      </td>
                      <td className="py-2.5 text-right font-semibold">{formatQty(a.remaining_qty)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB 5: SUPPLIER SCORECARDS */}
      {tab === "SCORECARDS" && (
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between">
            <div className="text-xs text-slate-500">
              Kỳ đánh giá: {evalQ.data?.period_start} → {evalQ.data?.period_end} (35% QC + 30% OTD + 25% Fill + 10% Recall)
            </div>
            {hasPermission("supplier:update") && (
              <button
                type="button"
                onClick={() => recalcScoreMut.mutate()}
                disabled={recalcScoreMut.isPending}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700"
              >
                <RefreshCw className="h-3.5 w-3.5" /> Tính lại Scorecard
              </button>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                <tr>
                  <th className="py-2 pr-3">Nhà cung cấp</th>
                  <th className="py-2 pr-3 text-right">Số đơn</th>
                  <th className="py-2 pr-3 text-right">OTD %</th>
                  <th className="py-2 pr-3 text-right">Fill Rate %</th>
                  <th className="py-2 pr-3 text-right">QC Pass %</th>
                  <th className="py-2 pr-3 text-right">Điểm tổng</th>
                  <th className="py-2">Hạng</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {(evalQ.data?.evaluations ?? []).map((ev) => (
                  <tr key={ev.supplier_id}>
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold">{ev.supplier_name}</div>
                      <div className="text-[11px] text-slate-500">{ev.supplier_code}</div>
                    </td>
                    <td className="py-2.5 pr-3 text-right">{ev.total_orders}</td>
                    <td className="py-2.5 pr-3 text-right">{ev.on_time_delivery_pct}%</td>
                    <td className="py-2.5 pr-3 text-right">{ev.fill_rate_pct}%</td>
                    <td className="py-2.5 pr-3 text-right">{ev.qc_pass_rate_pct}%</td>
                    <td className="py-2.5 pr-3 text-right font-bold text-brand-600">{ev.composite_score}</td>
                    <td className="py-2.5">
                      <StatusBadge value={ev.tier} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* MODAL: CREATE MANUAL PR */}
      <Modal open={prModalOpen} onClose={() => setPrModalOpen(false)} title="Tạo Yêu cầu mua hàng (PR)">
        <div className="space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-medium">Nhà kho nhận</label>
            <select
              value={prWhId || warehousesQ.data?.[0]?.id || ""}
              onChange={(e) => setPrWhId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              {(warehousesQ.data ?? []).map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block font-medium">Sản phẩm (SKU)</label>
            <select
              value={prProdId || productsQ.data?.[0]?.id || ""}
              onChange={(e) => setPrProdId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              {(productsQ.data ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block font-medium">Nhà cung cấp đề xuất</label>
            <select
              value={prSupId}
              onChange={(e) => setPrSupId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="">Tự động theo danh mục NCC ưu tiên</option>
              {(suppliersQ.data ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block font-medium">Số lượng</label>
              <input
                type="number"
                min={1}
                value={prQty}
                onChange={(e) => setPrQty(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <div>
              <label className="mb-1 block font-medium">Đơn giá dự kiến (VND)</label>
              <input
                type="number"
                min={0}
                value={prPrice}
                onChange={(e) => setPrPrice(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-2.5 py-2 dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setPrModalOpen(false)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 font-medium"
            >
              Hủy
            </button>
            <button
              type="button"
              onClick={() => createPrMut.mutate()}
              disabled={createPrMut.isPending}
              className="rounded-lg bg-brand-600 px-4 py-1.5 font-semibold text-white hover:bg-brand-700"
            >
              Tạo PR nháp
            </button>
          </div>
        </div>
      </Modal>

      {/* MODAL: CREATE PARTIAL INBOUND (ASN/GRN) FROM PO */}
      <Modal
        open={Boolean(asnPo)}
        onClose={() => setAsnPo(null)}
        title={`Tạo Phiếu nhập (ASN/GRN) từ ${asnPo?.po_code ?? ""}`}
      >
        {asnPo && (
          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block font-medium">Đơn vị vận tải</label>
                <input
                  type="text"
                  value={asnCarrier}
                  onChange={(e) => setAsnCarrier(e.target.value)}
                  placeholder="VD: Viettel Post / Xe tải nội bộ"
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium">Biển số xe</label>
                <input
                  type="text"
                  value={asnPlate}
                  onChange={(e) => setAsnPlate(e.target.value)}
                  placeholder="51C-888.99"
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                />
              </div>
            </div>
            <div className="space-y-2">
              <div className="font-semibold">Số lượng nhập đợt này (hỗ trợ giao nhiều chuyến):</div>
              {asnPo.items.map((it) => (
                <div key={it.id} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 p-2 dark:bg-slate-800">
                  <div>
                    <div className="font-semibold">{it.sku}</div>
                    <div className="text-[11px] text-slate-500">
                      Đặt {formatQty(it.ordered_qty)} · Đã nhận {formatQty(it.received_qty)} · Còn{" "}
                      {formatQty(it.remaining_qty)}
                    </div>
                  </div>
                  <input
                    type="number"
                    min={0}
                    step="0.001"
                    value={asnQtyMap[it.id] ?? it.remaining_qty}
                    onChange={(e) => setAsnQtyMap((prev) => ({ ...prev, [it.id]: e.target.value }))}
                    className="w-28 rounded-lg border border-slate-300 px-2 py-1 text-right dark:border-slate-700 dark:bg-slate-900"
                  />
                </div>
              ))}
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setAsnPo(null)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 font-medium"
              >
                Hủy
              </button>
              <button
                type="button"
                onClick={() => createAsnMut.mutate()}
                disabled={createAsnMut.isPending}
                className="rounded-lg bg-emerald-600 px-4 py-1.5 font-semibold text-white hover:bg-emerald-700"
              >
                Tạo Phiếu nhập (CONFIRMED)
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};
