import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, FolderTree, Plus, ShieldCheck, Trash2 } from "lucide-react";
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

interface CategoryRow {
  id: string;
  code: string;
  name: string;
  parent_id: string | null;
  requires_qc: boolean;
  requires_expiry: boolean;
  storage_requirement: string;
}

interface TreeCategoryRow extends CategoryRow {
  depth: number;
  parentCode: string | null;
}

function flattenCategoryTree(rows: CategoryRow[]): TreeCategoryRow[] {
  const byId = new Map(rows.map((r) => [r.id, r]));
  const childrenMap = new Map<string | null, CategoryRow[]>();
  for (const r of rows) {
    const parentKey = r.parent_id && byId.has(r.parent_id) ? r.parent_id : null;
    const list = childrenMap.get(parentKey) ?? [];
    list.push(r);
    childrenMap.set(parentKey, list);
  }
  const out: TreeCategoryRow[] = [];
  const visit = (parentId: string | null, depth: number) => {
    const kids = (childrenMap.get(parentId) ?? []).slice().sort((a, b) => a.code.localeCompare(b.code));
    for (const k of kids) {
      out.push({
        ...k,
        depth,
        parentCode: k.parent_id ? (byId.get(k.parent_id)?.code ?? null) : null,
      });
      visit(k.id, depth + 1);
    }
  };
  visit(null, 0);
  return out;
}

export const CategoriesPage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [parentId, setParentId] = useState("");
  const [storageReq, setStorageReq] = useState("AMBIENT");
  const [requiresQc, setRequiresQc] = useState(false);
  const [requiresExpiry, setRequiresExpiry] = useState(true);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await apiRequest<CategoryRow[]>("/categories")).data,
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/categories", {
        method: "POST",
        body: JSON.stringify({
          code: code.trim(),
          name: name.trim(),
          parent_id: parentId || null,
          storage_requirement: storageReq,
          requires_qc: requiresQc,
          requires_expiry: requiresExpiry,
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo danh mục mới");
      setOpen(false);
      setCode("");
      setName("");
      setParentId("");
      void qc.invalidateQueries({ queryKey: ["categories"] });
      void qc.invalidateQueries({ queryKey: ["categories-flat"] });
    },
    onError: (err) => toast("error", "Lỗi tạo danh mục", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const delMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/categories/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast("success", "Đã xóa danh mục");
      void qc.invalidateQueries({ queryKey: ["categories"] });
      void qc.invalidateQueries({ queryKey: ["categories-flat"] });
    },
    onError: (err) => toast("error", "Không thể xóa", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rows = data ?? [];
  const treeRows = useMemo(() => flattenCategoryTree(rows), [rows]);
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return treeRows;
    return treeRows.filter(
      (r) => r.code.toLowerCase().includes(q) || r.name.toLowerCase().includes(q),
    );
  }, [treeRows, search]);

  const columns: Column<TreeCategoryRow>[] = [
    {
      key: "code",
      header: "Cây danh mục / Mã",
      render: (r) => (
        <div className="flex items-center gap-1.5" style={{ paddingLeft: `${r.depth * 18}px` }}>
          {r.depth > 0 && <span className="font-mono text-slate-400">└─</span>}
          <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.code}</span>
        </div>
      ),
    },
    {
      key: "name",
      header: "Tên danh mục",
      render: (r) => (
        <div>
          <span className="font-medium text-slate-900 dark:text-slate-100">{r.name}</span>
          {r.parentCode && <span className="ml-2 font-mono text-[11px] text-slate-400">(Cha: {r.parentCode})</span>}
        </div>
      ),
    },
    { key: "storage", header: "Môi trường", render: (r) => <StatusBadge value={r.storage_requirement} /> },
    { key: "qc", header: "Chính sách QC", render: (r) => (r.requires_qc ? <StatusBadge value="PENDING_QC" /> : <span className="text-xs text-slate-400">Không bắt buộc</span>) },
    { key: "exp", header: "Quản lý HSD", render: (r) => (r.requires_expiry ? <StatusBadge value="FEFO" showDot={false} /> : <span className="text-xs text-slate-400">Không</span>) },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (r) =>
        hasPermission("product:delete") ? (
          <button
            onClick={() => delMut.mutate(r.id)}
            className="btn-ghost p-1.5 text-red-500 hover:bg-red-50 hover:text-red-700 dark:hover:bg-red-950/40"
            title="Xóa danh mục"
            aria-label={`Xóa danh mục ${r.code}`}
          >
            <Trash2 className="h-4 w-4" />
          </button>
        ) : null,
    },
  ];

  return (
    <div className="space-y-5">
      {!embedded && (
        <PageHeader
          title="Danh mục Sản phẩm"
          subtitle="Phân loại nhóm hàng phân cấp, chính sách kiểm định QC và yêu cầu nhiệt độ bảo quản"
          actions={
            hasPermission("product:create") && (
              <button onClick={() => setOpen(true)} className="btn-primary">
                <Plus className="h-4 w-4" /> Thêm danh mục
              </button>
            )
          }
        />
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng danh mục" value={rows.length} icon={<FolderTree className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Bắt buộc kiểm định QC" value={rows.filter((r) => r.requires_qc).length} icon={<ShieldCheck className="h-4 w-4" />} accent="amber" />
        <KPIStatCard label="Quản lý hạn sử dụng" value={rows.filter((r) => r.requires_expiry).length} icon={<CalendarClock className="h-4 w-4" />} accent="teal" />
      </div>

      <FilterToolbar
        rightSlot={
          embedded &&
          hasPermission("product:create") && (
            <button type="button" onClick={() => setOpen(true)} className="btn-primary text-xs">
              <Plus className="h-3.5 w-3.5" /> Thêm danh mục
            </button>
          )
        }
      >
        <SearchInput value={search} onChange={setSearch} placeholder="Tìm theo mã hoặc tên danh mục..." />
      </FilterToolbar>

      <DataTable
        columns={columns}
        data={filtered}
        rowKey={(r) => r.id}
        loading={isLoading}
        error={error instanceof Error ? error.message : null}
        onRetry={() => void refetch()}
      />

      <Modal open={open} title="Tạo danh mục mới" onClose={() => setOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-4">
          <FormField label="Mã danh mục" required>
            <input value={code} onChange={(e) => setCode(e.target.value)} className="input-base font-mono" placeholder="VD: CAT-MED-01" required />
          </FormField>
          <FormField label="Tên danh mục" required>
            <input value={name} onChange={(e) => setName(e.target.value)} className="input-base" required />
          </FormField>
          <FormField label="Danh mục cha (tùy chọn)">
            <select value={parentId} onChange={(e) => setParentId(e.target.value)} className="input-base">
              <option value="">-- Danh mục gốc (Cấp 1) --</option>
              {treeRows.map((c) => (
                <option key={c.id} value={c.id}>
                  {"— ".repeat(c.depth)}{c.code} · {c.name}
                </option>
              ))}
            </select>
          </FormField>
          <FormField label="Yêu cầu bảo quản">
            <select value={storageReq} onChange={(e) => setStorageReq(e.target.value)} className="input-base">
              <option value="AMBIENT">AMBIENT</option>
              <option value="COLD">COLD</option>
              <option value="FROZEN">FROZEN</option>
              <option value="HAZMAT">HAZMAT</option>
            </select>
          </FormField>
          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-[var(--border-hairline)] p-3 text-xs text-slate-700 dark:text-slate-300">
            <input type="checkbox" checked={requiresQc} onChange={(e) => setRequiresQc(e.target.checked)} className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
            Bắt buộc kiểm định QC khi nhập kho (BR-08)
          </label>
          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-[var(--border-hairline)] p-3 text-xs text-slate-700 dark:text-slate-300">
            <input type="checkbox" checked={requiresExpiry} onChange={(e) => setRequiresExpiry(e.target.checked)} className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
            Quản lý hạn sử dụng & ưu tiên FEFO
          </label>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">Lưu danh mục</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
