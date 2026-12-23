import React, { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, CheckCircle2, FolderTree, Package, Plus, RefreshCw, Snowflake, Trash2 } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { CategoriesPage } from "./CategoriesPage";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  Drawer,
  FilterToolbar,
  FormField,
  FormSection,
  KPIStatCard,
  Modal,
  PageHeader,
  SearchInput,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatQty } from "@/utils/formatters";

interface ProductRow {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  category_id: string;
  uom: string;
  unit_weight_kg: string;
  unit_volume_m3: string;
  storage_type: string;
  abc_class: string;
  tracking_strategy: string;
  min_stock_level: string;
  reorder_point: string;
  is_active: boolean;
  total_on_hand: string;
}

interface CategoryItem {
  id: string;
  code: string;
  name: string;
}

export const ProductsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab: "products" | "categories" =
    searchParams.get("tab") === "categories" ? "categories" : "products";

  const switchTab = (next: "products" | "categories") => {
    if (next === "categories") {
      setSearchParams({ tab: "categories" }, { replace: true });
    } else {
      setSearchParams({}, { replace: true });
    }
  };

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [storageType, setStorageType] = useState("");
  const [selected, setSelected] = useState<ProductRow | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [uom, setUom] = useState("BOX");
  const [weight, setWeight] = useState("1.0");
  const [volume, setVolume] = useState("0.01");
  const [stType, setStType] = useState("AMBIENT");
  const [strategy, setStrategy] = useState("FEFO");

  const { data: categories } = useQuery({
    queryKey: ["categories-flat"],
    queryFn: async () => (await apiRequest<CategoryItem[]>("/categories")).data,
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["products", page, search, storageType],
    queryFn: async () => {
      const params = new URLSearchParams({ page: String(page), page_size: "15" });
      if (search) params.set("search", search);
      if (storageType) params.set("storage_type", storageType);
      return apiRequest<ProductRow[]>(`/products?${params.toString()}`);
    },
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/products", {
        method: "POST",
        body: JSON.stringify({
          sku: sku.trim(),
          name: name.trim(),
          category_id: categoryId,
          uom,
          unit_weight_kg: weight,
          unit_volume_m3: volume,
          storage_type: stType,
          tracking_strategy: strategy,
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo sản phẩm", `SKU ${sku} đã được thêm vào danh mục.`);
      setCreateOpen(false);
      setSku("");
      setName("");
      void qc.invalidateQueries({ queryKey: ["products"] });
    },
    onError: (err) =>
      toast("error", "Không thể tạo sản phẩm", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const deactivateMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/products/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast("success", "Đã vô hiệu hóa sản phẩm");
      setSelected(null);
      void qc.invalidateQueries({ queryKey: ["products"] });
    },
    onError: (err) =>
      toast("error", "Không thể vô hiệu hóa", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const recalcAbcMut = useMutation({
    mutationFn: async () =>
      (
        await apiRequest<{
          window_days: number;
          updated_count: number;
          counts: { A: number; B: number; C: number };
        }>("/products/recalculate-abc?window_days=90", { method: "POST" })
      ).data,
    onSuccess: (res) => {
      toast(
        "success",
        "Đã tính lại phân loại ABC (90 ngày)",
        `Hạng A: ${res.counts.A} · B: ${res.counts.B} · C: ${res.counts.C} (cập nhật ${res.updated_count} SKU)`,
      );
      void qc.invalidateQueries({ queryKey: ["products"] });
    },
    onError: (err) =>
      toast("error", "Lỗi tính lại ABC", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rows = data?.data ?? [];
  const totalCount = data?.meta.pagination?.total_items ?? rows.length;
  const activeCount = rows.filter((r) => r.is_active).length;
  const coldCount = rows.filter((r) => r.storage_type === "COLD" || r.storage_type === "FROZEN").length;
  const pageStockSum = rows.reduce((sum, r) => sum + Number(r.total_on_hand), 0);

  const columns: Column<ProductRow>[] = [
    {
      key: "sku",
      header: "Mã SKU",
      render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.sku}</span>,
    },
    {
      key: "name",
      header: "Tên sản phẩm",
      render: (r) => (
        <div>
          <p className="font-medium text-slate-900 dark:text-slate-100">{r.name}</p>
          {r.barcode && <p className="font-mono text-[11px] text-slate-400">{r.barcode}</p>}
        </div>
      ),
    },
    { key: "storage", header: "Môi trường", render: (r) => <StatusBadge value={r.storage_type} /> },
    {
      key: "strategy",
      header: "Chiến lược / ABC",
      render: (r) => (
        <div className="flex items-center gap-1.5">
          <StatusBadge value={r.tracking_strategy} showDot={false} />
          <span className="font-mono text-xs text-slate-500">Hạng {r.abc_class}</span>
        </div>
      ),
    },
    {
      key: "stock",
      header: "Tổng tồn",
      align: "right",
      render: (r) => (
        <span className="font-semibold text-slate-900 dark:text-slate-100">
          {formatQty(r.total_on_hand)} <span className="text-xs font-normal text-slate-400">{r.uom}</span>
        </span>
      ),
    },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.is_active} /> },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title={activeTab === "categories" ? "Cây Danh mục Sản phẩm" : "Quản lý Sản phẩm & Danh mục (SKU)"}
        subtitle={
          activeTab === "categories"
            ? "Phân loại nhóm hàng đa cấp, chính sách kiểm định QC và yêu cầu nhiệt độ bảo quản"
            : "Danh mục SKU, phân hạng ABC từ xuất kho thực tế, điều kiện bảo quản và tồn kho"
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div
              role="tablist"
              aria-label="Chuyển đổi giữa Sản phẩm và Cây danh mục"
              className="inline-flex rounded-lg border border-slate-200 bg-slate-100/80 p-0.5 text-xs dark:border-slate-800 dark:bg-slate-900"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "products"}
                onClick={() => switchTab("products")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                  activeTab === "products"
                    ? "bg-white text-indigo-700 shadow-subtle dark:bg-slate-800 dark:text-indigo-300"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                }`}
              >
                <Package className="h-3.5 w-3.5" /> Sản phẩm (SKU)
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "categories"}
                onClick={() => switchTab("categories")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                  activeTab === "categories"
                    ? "bg-white text-indigo-700 shadow-subtle dark:bg-slate-800 dark:text-indigo-300"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                }`}
              >
                <FolderTree className="h-3.5 w-3.5" /> Cây Danh mục
              </button>
            </div>

            {activeTab === "products" && hasPermission("product:update") && (
              <button
                type="button"
                onClick={() => recalcAbcMut.mutate()}
                disabled={recalcAbcMut.isPending}
                className="btn-secondary text-xs"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${recalcAbcMut.isPending ? "animate-spin" : ""}`} />
                <span>Tính lại ABC (90d)</span>
              </button>
            )}

            {activeTab === "products" && hasPermission("product:create") && (
              <button onClick={() => setCreateOpen(true)} className="btn-primary">
                <Plus className="h-4 w-4" /> Thêm sản phẩm
              </button>
            )}
          </div>
        }
      />

      {activeTab === "categories" ? (
        <CategoriesPage embedded />
      ) : (
        <>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KPIStatCard label="Tổng danh mục SKU" value={totalCount} subtext="Trong hệ thống" icon={<Package className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang kinh doanh" value={activeCount} subtext="Trang hiện tại" icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Yêu cầu chuỗi lạnh" value={coldCount} subtext="COLD / FROZEN" icon={<Snowflake className="h-4 w-4" />} accent="teal" />
        <KPIStatCard label="Tổng tồn trên trang" value={formatQty(pageStockSum)} subtext="Đơn vị vật lý" icon={<Boxes className="h-4 w-4" />} accent="blue" />
      </div>

      <FilterToolbar
        rightSlot={
          (search || storageType) && (
            <button
              type="button"
              onClick={() => {
                setSearch("");
                setStorageType("");
                setPage(1);
              }}
              className="btn-ghost text-xs"
            >
              Đặt lại bộ lọc
            </button>
          )
        }
      >
        <SearchInput
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
          placeholder="Tìm theo SKU, tên sản phẩm hoặc mã vạch..."
        />
        <select
          value={storageType}
          onChange={(e) => {
            setStorageType(e.target.value);
            setPage(1);
          }}
          className="input-base w-44"
        >
          <option value="">Tất cả môi trường</option>
          <option value="AMBIENT">AMBIENT</option>
          <option value="COLD">COLD</option>
          <option value="FROZEN">FROZEN</option>
          <option value="HAZMAT">HAZMAT</option>
        </select>
      </FilterToolbar>

      <DataTable
        columns={columns}
        data={rows}
        rowKey={(r) => r.id}
        loading={isLoading}
        error={error instanceof Error ? error.message : null}
        onRetry={() => void refetch()}
        pagination={data?.meta.pagination}
        onPageChange={setPage}
        onRowClick={setSelected}
        emptyTitle="Chưa có sản phẩm phù hợp"
      />

      <Drawer
        open={Boolean(selected)}
        title={selected?.name ?? ""}
        subtitle={selected ? `SKU: ${selected.sku} · Đơn vị: ${selected.uom}` : undefined}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-5 text-sm">
            <div className="flex items-center gap-2">
              <StatusBadge value={selected.is_active} />
              <StatusBadge value={selected.storage_type} />
              <StatusBadge value={selected.tracking_strategy} showDot={false} />
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-xl border border-[var(--border-hairline)] bg-slate-50/70 p-4 dark:bg-slate-900/60">
              <div>
                <p className="text-xs text-slate-500">Tổng tồn kho hiện tại</p>
                <p className="metric-value mt-0.5 text-lg text-indigo-700 dark:text-indigo-400">
                  {formatQty(selected.total_on_hand)} {selected.uom}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Phân hạng ABC</p>
                <p className="mt-0.5 font-semibold text-slate-900 dark:text-slate-100">Hạng {selected.abc_class}</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Trọng lượng đơn vị</p>
                <p className="mt-0.5 font-mono text-xs font-semibold">{selected.unit_weight_kg} kg</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Thể tích đơn vị</p>
                <p className="mt-0.5 font-mono text-xs font-semibold">{selected.unit_volume_m3} m³</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Tồn tối thiểu (Min)</p>
                <p className="mt-0.5 font-mono text-xs font-semibold">{formatQty(selected.min_stock_level)}</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Điểm đặt lại (ROP)</p>
                <p className="mt-0.5 font-mono text-xs font-semibold">{formatQty(selected.reorder_point)}</p>
              </div>
            </div>

            {hasPermission("product:delete") && selected.is_active && (
              <div className="border-t border-[var(--border-hairline)] pt-4">
                <button
                  onClick={() => deactivateMut.mutate(selected.id)}
                  disabled={deactivateMut.isPending}
                  className="btn-danger w-full"
                >
                  <Trash2 className="h-4 w-4" /> Vô hiệu hóa sản phẩm (BR-24)
                </button>
              </div>
            )}
          </div>
        )}
      </Drawer>

      <Modal open={createOpen} title="Thêm sản phẩm mới" subtitle="Khai báo thông tin SKU và thuộc tính vật lý lưu kho" onClose={() => setCreateOpen(false)}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-4"
        >
          <FormSection title="Thông tin cơ bản">
            <div className="grid grid-cols-2 gap-3">
              <FormField label="Mã SKU" required>
                <input value={sku} onChange={(e) => setSku(e.target.value)} className="input-base font-mono" placeholder="VD: SKU-PHM-026" required />
              </FormField>
              <FormField label="Đơn vị tính" required>
                <input value={uom} onChange={(e) => setUom(e.target.value)} className="input-base" required />
              </FormField>
            </div>
            <FormField label="Tên sản phẩm" required>
              <input value={name} onChange={(e) => setName(e.target.value)} className="input-base" required />
            </FormField>
            <FormField label="Danh mục sản phẩm" required>
              <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} className="input-base" required>
                <option value="">Chọn danh mục...</option>
                {categories?.map((c) => (
                  <option key={c.id} value={c.id}>{c.code} — {c.name}</option>
                ))}
              </select>
            </FormField>
          </FormSection>

          <FormSection title="Thuộc tính vật lý & Bảo quản">
            <div className="grid grid-cols-2 gap-3">
              <FormField label="Trọng lượng (kg)" required>
                <input type="number" step="0.001" min="0.001" value={weight} onChange={(e) => setWeight(e.target.value)} className="input-base" required />
              </FormField>
              <FormField label="Thể tích (m³)" required>
                <input type="number" step="0.0001" min="0.0001" value={volume} onChange={(e) => setVolume(e.target.value)} className="input-base" required />
              </FormField>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <FormField label="Môi trường bảo quản">
                <select value={stType} onChange={(e) => setStType(e.target.value)} className="input-base">
                  <option value="AMBIENT">AMBIENT</option>
                  <option value="COLD">COLD</option>
                  <option value="FROZEN">FROZEN</option>
                  <option value="HAZMAT">HAZMAT</option>
                </select>
              </FormField>
              <FormField label="Chiến lược xuất">
                <select value={strategy} onChange={(e) => setStrategy(e.target.value)} className="input-base">
                  <option value="FEFO">FEFO</option>
                  <option value="FIFO">FIFO</option>
                </select>
              </FormField>
            </div>
          </FormSection>

          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setCreateOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">
              {createMut.isPending ? "Đang lưu..." : "Lưu sản phẩm"}
            </button>
          </div>
        </form>
      </Modal>
        </>
      )}
    </div>
  );
};
