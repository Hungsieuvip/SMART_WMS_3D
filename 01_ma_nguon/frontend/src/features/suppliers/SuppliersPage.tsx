import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Mail, Phone, Plus, Star, Truck } from "lucide-react";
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

interface SupplierRow {
  id: string;
  code: string;
  name: string;
  contact_name: string | null;
  phone: string | null;
  email: string | null;
  rating: string;
  is_active: boolean;
}

export const SuppliersPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<SupplierRow | null>(null);
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["suppliers", search],
    queryFn: async () => {
      const q = search ? `?search=${encodeURIComponent(search)}` : "";
      return apiRequest<SupplierRow[]>(`/suppliers${q}`);
    },
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/suppliers", {
        method: "POST",
        body: JSON.stringify({ code: code.trim(), name: name.trim(), phone: phone || null, email: email || null }),
      }),
    onSuccess: () => {
      toast("success", "Đã thêm nhà cung cấp");
      setOpen(false);
      setCode("");
      setName("");
      setPhone("");
      setEmail("");
      void qc.invalidateQueries({ queryKey: ["suppliers"] });
    },
    onError: (err) => toast("error", "Lỗi", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rows = data?.data ?? [];
  const avgRating =
    rows.length > 0
      ? (rows.reduce((s, r) => s + Number(r.rating), 0) / rows.length).toFixed(2)
      : "—";

  const columns: Column<SupplierRow>[] = [
    { key: "code", header: "Mã NCC", render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.code}</span> },
    { key: "name", header: "Tên nhà cung cấp", render: (r) => <span className="font-medium text-slate-900 dark:text-slate-100">{r.name}</span> },
    {
      key: "contact",
      header: "Đầu mối liên hệ",
      render: (r) => (
        <div className="text-xs">
          <p className="text-slate-700 dark:text-slate-200">{r.contact_name ?? "—"}</p>
          <p className="text-slate-400">{r.phone ?? r.email ?? "Chưa cập nhật"}</p>
        </div>
      ),
    },
    {
      key: "rating",
      header: "Đánh giá",
      align: "right",
      render: (r) => (
        <span className="inline-flex items-center gap-1 font-semibold text-amber-600 dark:text-amber-400">
          <Star className="h-3.5 w-3.5 fill-current" /> {r.rating}
        </span>
      ),
    },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.is_active} /> },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Nhà cung cấp (Suppliers)"
        subtitle="Danh sách đối tác cung ứng, đánh giá chất lượng và thông tin liên hệ"
        actions={
          hasPermission("supplier:create") && (
            <button onClick={() => setOpen(true)} className="btn-primary">
              <Plus className="h-4 w-4" /> Thêm nhà cung cấp
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng đối tác" value={rows.length} icon={<Truck className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang hoạt động" value={rows.filter((r) => r.is_active).length} icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Điểm đánh giá TB" value={avgRating} subtext="Thang điểm 5.00" icon={<Star className="h-4 w-4" />} accent="amber" />
      </div>

      <FilterToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="Tìm theo mã hoặc tên nhà cung cấp..." />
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
        title={selected?.name ?? ""}
        subtitle={selected ? `Mã đối tác: ${selected.code}` : undefined}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <div className="flex items-center gap-2">
              <StatusBadge value={selected.is_active} />
              <span className="inline-flex items-center gap-1 rounded-md bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-700 dark:bg-amber-950/50 dark:text-amber-300">
                <Star className="h-3.5 w-3.5 fill-current" /> {selected.rating} / 5.0
              </span>
            </div>
            <div className="space-y-3 rounded-xl border border-[var(--border-hairline)] bg-slate-50/70 p-4 text-xs dark:bg-slate-900/60">
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Người liên hệ</span>
                <span className="font-medium text-slate-900 dark:text-slate-100">{selected.contact_name ?? "—"}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-slate-500"><Phone className="h-3.5 w-3.5" /> Điện thoại</span>
                <span className="font-mono font-medium">{selected.phone ?? "—"}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-slate-500"><Mail className="h-3.5 w-3.5" /> Email</span>
                <span className="font-medium">{selected.email ?? "—"}</span>
              </div>
            </div>
          </div>
        )}
      </Drawer>

      <Modal open={open} title="Thêm nhà cung cấp mới" onClose={() => setOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-4">
          <FormField label="Mã nhà cung cấp" required>
            <input value={code} onChange={(e) => setCode(e.target.value)} className="input-base font-mono" placeholder="VD: SUP-VN-07" required />
          </FormField>
          <FormField label="Tên nhà cung cấp" required>
            <input value={name} onChange={(e) => setName(e.target.value)} className="input-base" required />
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField label="Điện thoại">
              <input value={phone} onChange={(e) => setPhone(e.target.value)} className="input-base" />
            </FormField>
            <FormField label="Email">
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="input-base" />
            </FormField>
          </div>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">Lưu đối tác</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
