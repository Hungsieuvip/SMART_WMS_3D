import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Box, CheckCircle2, Maximize2, Plus, Warehouse } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  Drawer,
  FormField,
  KPIStatCard,
  Modal,
  PageHeader,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatQty } from "@/utils/formatters";

interface WarehouseRow {
  id: string;
  code: string;
  name: string;
  address: string | null;
  total_area_m2: string;
  floor_width_m: string;
  floor_depth_m: string;
  ceiling_height_m: string;
  is_active: boolean;
}

export const WarehousesPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [selected, setSelected] = useState<WarehouseRow | null>(null);
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<WarehouseRow[]>("/warehouses")).data,
  });

  const createMut = useMutation({
    mutationFn: async () =>
      apiRequest("/warehouses", {
        method: "POST",
        body: JSON.stringify({
          code: code.trim(),
          name: name.trim(),
          address: address || null,
          total_area_m2: "1000.00",
          floor_width_m: "40.00",
          floor_depth_m: "25.00",
          ceiling_height_m: "9.00",
        }),
      }),
    onSuccess: () => {
      toast("success", "Đã tạo kho mới");
      setOpen(false);
      setCode("");
      setName("");
      setAddress("");
      void qc.invalidateQueries({ queryKey: ["warehouses"] });
    },
    onError: (err) => toast("error", "Lỗi", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const rows = data ?? [];
  const totalArea = rows.reduce((sum, w) => sum + Number(w.total_area_m2), 0);

  const columns: Column<WarehouseRow>[] = [
    { key: "code", header: "Mã kho", render: (r) => <span className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.code}</span> },
    { key: "name", header: "Tên nhà kho", render: (r) => <span className="font-medium text-slate-900 dark:text-slate-100">{r.name}</span> },
    { key: "addr", header: "Địa chỉ", render: (r) => <span className="text-xs text-slate-500">{r.address ?? "—"}</span> },
    { key: "dim", header: "Không gian 3D (W×D×H)", align: "right", render: (r) => <span className="font-mono text-xs">{r.floor_width_m} × {r.floor_depth_m} × {r.ceiling_height_m} m</span> },
    { key: "area", header: "Diện tích", align: "right", render: (r) => <span className="font-semibold">{formatQty(r.total_area_m2)} m²</span> },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.is_active} /> },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Quản lý Nhà kho"
        subtitle="Thông tin hạ tầng kho hàng và kích thước không gian 3D cơ sở"
        actions={
          hasPermission("warehouse:create") && (
            <button onClick={() => setOpen(true)} className="btn-primary">
              <Plus className="h-4 w-4" /> Thêm nhà kho
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KPIStatCard label="Tổng số nhà kho" value={rows.length} icon={<Warehouse className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang vận hành" value={rows.filter((r) => r.is_active).length} icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Tổng diện tích sàn" value={`${formatQty(totalArea)} m²`} icon={<Maximize2 className="h-4 w-4" />} accent="teal" />
      </div>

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
        subtitle={selected ? `Mã kho: ${selected.code}` : undefined}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <StatusBadge value={selected.is_active} />
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-[var(--border-hairline)] bg-slate-50/70 p-4 text-xs dark:bg-slate-900/60">
              <div className="col-span-2">
                <p className="text-slate-500">Địa chỉ</p>
                <p className="mt-0.5 font-medium text-slate-900 dark:text-slate-100">{selected.address ?? "Chưa cập nhật"}</p>
              </div>
              <div>
                <p className="text-slate-500">Diện tích sàn</p>
                <p className="mt-0.5 font-mono font-semibold">{formatQty(selected.total_area_m2)} m²</p>
              </div>
              <div>
                <p className="text-slate-500">Chiều cao trần</p>
                <p className="mt-0.5 font-mono font-semibold">{selected.ceiling_height_m} m</p>
              </div>
              <div>
                <p className="text-slate-500">Rộng × Sâu</p>
                <p className="mt-0.5 font-mono font-semibold">{selected.floor_width_m} × {selected.floor_depth_m} m</p>
              </div>
            </div>
            <Link to="/digital-twin" className="btn-primary w-full">
              <Box className="h-4 w-4" /> Mở mô hình 3D Digital Twin
            </Link>
          </div>
        )}
      </Drawer>

      <Modal open={open} title="Tạo nhà kho mới" onClose={() => setOpen(false)}>
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-4">
          <FormField label="Mã kho" required>
            <input value={code} onChange={(e) => setCode(e.target.value)} className="input-base font-mono" placeholder="VD: WH-DN-03" required />
          </FormField>
          <FormField label="Tên nhà kho" required>
            <input value={name} onChange={(e) => setName(e.target.value)} className="input-base" required />
          </FormField>
          <FormField label="Địa chỉ">
            <input value={address} onChange={(e) => setAddress(e.target.value)} className="input-base" />
          </FormField>
          <div className="flex justify-end gap-2 border-t border-[var(--border-hairline)] pt-4">
            <button type="button" onClick={() => setOpen(false)} className="btn-secondary">Hủy</button>
            <button type="submit" disabled={createMut.isPending} className="btn-primary">Tạo nhà kho</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
