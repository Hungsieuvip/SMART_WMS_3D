import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FolderTree, Grid3X3, Lock, Printer, QrCode, ShieldAlert } from "lucide-react";
import { apiDownloadBlob, apiFetchBlobUrl, apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  FilterToolbar,
  KPIStatCard,
  Modal,
  PageHeader,
  SearchInput,
} from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface BinRow {
  id: string;
  warehouse_id: string;
  code: string;
  location_qr_token?: string;
  barcode?: string | null;
  bin_type: string;
  status: string;
  pos_x: number;
  pos_y: number;
  pos_z: number;
  max_weight_kg: string;
  max_volume_m3: string;
  allow_mixed_batches: boolean;
}

interface WhItem {
  id: string;
  code: string;
  name: string;
}

interface TopologyData {
  id: string;
  code: string;
  name: string;
  zones: Array<{
    id: string;
    code: string;
    name: string;
    zone_type: string;
    color_hex: string;
    racks: Array<{
      id: string;
      code: string;
      aisle_code: string;
      max_load_kg: string;
      levels: Array<{
        id: string;
        code: string;
        level_number: number;
        max_load_kg: string;
        bins: Array<{ id: string; code: string; status: string; bin_type: string }>;
      }>;
    }>;
  }>;
}

const PAGE_SIZE = 20;

export const StorageLocationsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"bins" | "topology">("bins");
  const [whId, setWhId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [qrModal, setQrModal] = useState<{ code: string; token: string; barcode?: string | null; url: string } | null>(
    null
  );

  const { data: warehouses } = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<WhItem[]>("/warehouses")).data,
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["bins", whId, statusFilter],
    queryFn: async () => {
      const p = new URLSearchParams();
      if (whId) p.set("warehouse_id", whId);
      if (statusFilter) p.set("status", statusFilter);
      return (await apiRequest<BinRow[]>(`/bins?${p.toString()}`)).data;
    },
  });

  const activeTopoWhId = whId || warehouses?.[0]?.id || "";
  const topoQ = useQuery({
    queryKey: ["warehouse-topology", activeTopoWhId],
    queryFn: async () => (await apiRequest<TopologyData>(`/warehouses/${activeTopoWhId}/topology`)).data,
    enabled: tab === "topology" && Boolean(activeTopoWhId),
  });

  const rows = data ?? [];
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (b) =>
        b.code.toLowerCase().includes(q) ||
        b.bin_type.toLowerCase().includes(q) ||
        (b.barcode ?? "").toLowerCase().includes(q)
    );
  }, [rows, search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageData = useMemo(
    () => filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE),
    [filtered, safePage]
  );

  const toggleStatusMut = useMutation({
    mutationFn: async ({ id, status }: { id: string; status: string }) =>
      apiRequest(`/bins/${id}`, { method: "PATCH", body: JSON.stringify({ status }) }),
    onSuccess: () => {
      toast("success", "Đã cập nhật trạng thái Bin");
      void qc.invalidateQueries({ queryKey: ["bins"] });
    },
    onError: (err) => toast("error", "Không thể cập nhật", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const handleOpenBinQr = async (b: BinRow) => {
    try {
      const url = await apiFetchBlobUrl(`/bins/${b.id}/qr`);
      setQrModal({ code: b.code, token: b.location_qr_token ?? b.code, barcode: b.barcode, url });
    } catch (err) {
      toast("error", "Không thể tạo Location QR", err instanceof ApiClientError ? err.message : "Lỗi API");
    }
  };

  const handleDownloadLabels = async () => {
    const targetWh = warehouses?.find((w) => w.id === (whId || warehouses[0]?.id));
    if (!targetWh) return;
    try {
      await apiDownloadBlob(`/warehouses/${targetWh.id}/bin-labels.pdf`, `BinLabels_${targetWh.code}.pdf`);
      toast("success", `Đã tải bộ tem Location QR kho ${targetWh.code}`);
    } catch (err) {
      toast("error", "Lỗi xuất tem QR", err instanceof ApiClientError ? err.message : "Lỗi API");
    }
  };

  const columns: Column<BinRow>[] = [
    {
      key: "code",
      header: "Mã Bin / Barcode",
      render: (r) => (
        <div>
          <p className="font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-400">{r.code}</p>
          {r.barcode && <p className="font-mono text-[10px] text-slate-400">{r.barcode}</p>}
        </div>
      ),
    },
    { key: "type", header: "Loại Bin", render: (r) => <StatusBadge value={r.bin_type} showDot={false} /> },
    { key: "coords", header: "Tọa độ 3D (X, Y, Z)", align: "right", render: (r) => <span className="font-mono text-xs text-slate-500">({r.pos_x}, {r.pos_y}, {r.pos_z})</span> },
    { key: "cap", header: "Tải trọng / Thể tích", align: "right", render: (r) => <span className="font-mono text-xs">{r.max_weight_kg} kg · {r.max_volume_m3} m³</span> },
    { key: "mixed", header: "Chính sách lô", render: (r) => <span className="text-xs text-slate-500">{r.allow_mixed_batches ? "Cho phép trộn" : "Đơn lô (BR-07)"}</span> },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (r) => (
        <div className="flex items-center justify-end gap-1.5">
          <button type="button" onClick={() => void handleOpenBinQr(r)} className="btn-secondary px-2 py-1 text-xs" title="Xem Location QR">
            <QrCode className="h-3.5 w-3.5" /> QR
          </button>
          {hasPermission("warehouse:update") && (
            <button
              onClick={() => toggleStatusMut.mutate({ id: r.id, status: r.status === "BLOCKED" ? "ACTIVE" : "BLOCKED" })}
              className="btn-secondary px-2.5 py-1 text-xs"
            >
              {r.status === "BLOCKED" ? "Mở khóa" : "Khóa Bin"}
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Vị trí Lưu trữ (Bins & Topology 4 cấp)"
        subtitle={`Quản lý toàn bộ ${filtered.length} ô kệ lưu trữ kèm Location QR HMAC-SHA256, tọa độ 3D và trạng thái`}
        actions={
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => void handleDownloadLabels()} className="btn-secondary text-xs">
              <Printer className="h-4 w-4" /> In bộ tem QR (PDF)
            </button>
            <button
              type="button"
              onClick={() => setTab(tab === "bins" ? "topology" : "bins")}
              className="btn-primary text-xs"
            >
              {tab === "bins" ? (
                <>
                  <FolderTree className="h-4 w-4" /> Xem cây 4 cấp
                </>
              ) : (
                <>
                  <Grid3X3 className="h-4 w-4" /> Danh sách Bin
                </>
              )}
            </button>
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KPIStatCard label="Tổng vị trí Bin" value={rows.length} icon={<Grid3X3 className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang sẵn sàng (ACTIVE)" value={rows.filter((b) => b.status === "ACTIVE").length} icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Đã đầy / Giữ chỗ" value={rows.filter((b) => b.status === "FULL" || b.status === "RESERVED").length} icon={<ShieldAlert className="h-4 w-4" />} accent="amber" />
        <KPIStatCard label="Khóa / Bảo trì" value={rows.filter((b) => b.status === "BLOCKED" || b.status === "MAINTENANCE").length} icon={<Lock className="h-4 w-4" />} accent="red" />
      </div>

      <FilterToolbar>
        <SearchInput
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
          placeholder="Tìm theo mã Bin, Barcode hoặc loại Bin..."
        />
        <select
          value={whId}
          onChange={(e) => {
            setWhId(e.target.value);
            setPage(1);
          }}
          className="input-base w-52"
        >
          <option value="">Tất cả nhà kho</option>
          {warehouses?.map((w) => (
            <option key={w.id} value={w.id}>
              {w.code} — {w.name}
            </option>
          ))}
        </select>
        {tab === "bins" && (
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="input-base w-44"
          >
            <option value="">Tất cả trạng thái</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="FULL">FULL</option>
            <option value="RESERVED">RESERVED</option>
            <option value="BLOCKED">BLOCKED</option>
            <option value="MAINTENANCE">MAINTENANCE</option>
          </select>
        )}
      </FilterToolbar>

      {tab === "bins" ? (
        <DataTable
          columns={columns}
          data={pageData}
          rowKey={(r) => r.id}
          loading={isLoading}
          error={error instanceof Error ? error.message : null}
          onRetry={() => void refetch()}
          pagination={{
            page: safePage,
            page_size: PAGE_SIZE,
            total_items: filtered.length,
            total_pages: totalPages,
          }}
          onPageChange={setPage}
        />
      ) : (
        <div className="space-y-4">
          {topoQ.data?.zones.map((z) => (
            <div key={z.id} className="card-base p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="h-3 w-3 rounded-full" style={{ backgroundColor: z.color_hex }} />
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                    {z.code} — {z.name}
                  </h3>
                  <StatusBadge value={z.zone_type} showDot={false} />
                </div>
                <span className="text-xs text-slate-500">{z.racks.length} dãy kệ (Racks)</span>
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {z.racks.map((r) => (
                  <div key={r.id} className="rounded-lg border border-[var(--border-hairline)] p-3 text-xs space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-indigo-700 dark:text-indigo-400">
                        {r.code} (Lối {r.aisle_code})
                      </span>
                      <span className="text-[11px] text-slate-500">Tải: {r.max_load_kg} kg</span>
                    </div>
                    <div className="space-y-1">
                      {r.levels.map((lv) => (
                        <div key={lv.id} className="flex items-center justify-between rounded bg-slate-50 px-2 py-1 dark:bg-slate-800/60">
                          <span className="font-mono text-[11px]">Tầng {lv.level_number} ({lv.code})</span>
                          <span className="text-[11px] text-slate-500">{lv.bins.length} bins</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(qrModal)}
        title={`Location QR — ${qrModal?.code ?? ""}`}
        subtitle="Chữ ký vị trí HMAC-SHA256 dùng xác thực nhận/soạn/kiểm kê"
        onClose={() => {
          if (qrModal?.url) URL.revokeObjectURL(qrModal.url);
          setQrModal(null);
        }}
      >
        {qrModal && (
          <div className="flex flex-col items-center space-y-3 py-2">
            <img src={qrModal.url} alt={qrModal.code} className="h-52 w-52 rounded-xl border border-slate-200 bg-white p-3 shadow-subtle" />
            <p className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100">{qrModal.code}</p>
            {qrModal.barcode && (
              <span className="rounded bg-indigo-50 px-2 py-0.5 font-mono text-xs text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                Barcode: {qrModal.barcode}
              </span>
            )}
            <code className="rounded-md bg-slate-100 px-2.5 py-1 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
              {qrModal.token}
            </code>
          </div>
        )}
      </Modal>
    </div>
  );
};
