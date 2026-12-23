import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, CheckCircle2, Clock, Layers, Printer, QrCode, ShieldAlert } from "lucide-react";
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
import { formatDateVN, formatQty, formatVND } from "@/utils/formatters";

interface BatchRow {
  id: string;
  batch_code: string;
  qr_token: string;
  manufactured_date: string | null;
  expiry_date: string | null;
  unit_cost: string;
  initial_qty: string;
  qc_status: string;
  status: string;
}

export const BatchesPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [qrModal, setQrModal] = useState<{ id: string; code: string; token: string; url: string } | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["batches", page, search, statusFilter],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: "15" });
      if (search) p.set("search", search);
      if (statusFilter) p.set("status", statusFilter);
      return apiRequest<BatchRow[]>(`/batches?${p.toString()}`);
    },
  });

  const scanMut = useMutation({
    mutationFn: async () => apiRequest<{ expired_count: number }>("/batches/scan-expired", { method: "POST" }),
    onSuccess: (res) => {
      toast("info", "Quét lô hết hạn hoàn tất", `Đã khóa tự động ${res.data.expired_count} lô (BR-10).`);
      void qc.invalidateQueries({ queryKey: ["batches"] });
    },
    onError: (err) => toast("error", "Lỗi quét hết hạn", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const handleOpenQr = async (b: BatchRow) => {
    try {
      const url = await apiFetchBlobUrl(`/batches/${b.id}/qr`);
      setQrModal({ id: b.id, code: b.batch_code, token: b.qr_token, url });
    } catch (err) {
      toast("error", "Không thể tạo mã QR", err instanceof ApiClientError ? err.message : "Lỗi API");
    }
  };

  const handleDownloadBatchPdf = async (batchId: string, batchCode: string) => {
    try {
      await apiDownloadBlob(`/batches/${batchId}/label.pdf`, `BatchLabel_${batchCode}.pdf`);
      toast("success", `Đã tải nhãn PDF cho lô ${batchCode}`);
    } catch (err) {
      toast("error", "Không thể tải nhãn PDF", err instanceof ApiClientError ? err.message : "Lỗi API");
    }
  };

  const rows = data?.data ?? [];
  const totalBatches = data?.meta.pagination?.total_items ?? rows.length;

  const columns: Column<BatchRow>[] = [
    {
      key: "code",
      header: "Mã Lô (Batch ID)",
      render: (r) => (
        <Link
          to={`/traceability?code=${encodeURIComponent(r.batch_code)}`}
          className="inline-flex items-center gap-1 font-mono text-xs font-semibold text-indigo-700 hover:underline dark:text-indigo-400"
        >
          {r.batch_code}
          <ArrowUpRight className="h-3 w-3" />
        </Link>
      ),
    },
    { key: "mfg", header: "Ngày SX", render: (r) => <span className="tabular-nums text-xs text-slate-500">{formatDateVN(r.manufactured_date)}</span> },
    { key: "exp", header: "Hạn sử dụng", render: (r) => <span className="tabular-nums text-xs font-medium">{formatDateVN(r.expiry_date)}</span> },
    { key: "qty", header: "SL ban đầu", align: "right", render: (r) => <span className="font-medium">{formatQty(r.initial_qty)}</span> },
    { key: "cost", header: "Giá vốn", align: "right", render: (r) => <span className="text-xs text-slate-600 dark:text-slate-300">{formatVND(r.unit_cost)}</span> },
    { key: "qc", header: "QC", render: (r) => <StatusBadge value={r.qc_status} /> },
    { key: "status", header: "Trạng thái", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "qr",
      header: "",
      align: "right",
      render: (r) =>
        hasPermission("traceability:qr_generate") ? (
          <button onClick={() => void handleOpenQr(r)} className="btn-secondary px-2.5 py-1 text-xs">
            <QrCode className="h-3.5 w-3.5" /> Nhãn QR
          </button>
        ) : null,
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Quản lý Lô hàng (Batches)"
        subtitle="Vòng đời lô hàng, hạn sử dụng FEFO, kiểm định QC và in nhãn QR HMAC-SHA256"
        actions={
          hasPermission("batch:update") && (
            <button onClick={() => scanMut.mutate()} disabled={scanMut.isPending} className="btn-secondary">
              <ShieldAlert className="h-4 w-4 text-amber-600" /> Quét & Khóa lô hết hạn (BR-10)
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KPIStatCard label="Tổng số lô hàng" value={totalBatches} icon={<Layers className="h-4 w-4" />} accent="indigo" />
        <KPIStatCard label="Đang lưu hành (RELEASED)" value={rows.filter((r) => r.status === "RELEASED").length} subtext="Trang hiện tại" icon={<CheckCircle2 className="h-4 w-4" />} accent="emerald" />
        <KPIStatCard label="Đang chờ kiểm định" value={rows.filter((r) => r.status === "PENDING_QC").length} subtext="Trang hiện tại" icon={<Clock className="h-4 w-4" />} accent="amber" />
        <KPIStatCard label="Cách ly / Hết hạn / Thu hồi" value={rows.filter((r) => ["QUARANTINED", "EXPIRED", "RECALLED"].includes(r.status)).length} subtext="Trang hiện tại" icon={<ShieldAlert className="h-4 w-4" />} accent="red" />
      </div>

      <FilterToolbar>
        <SearchInput
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
          placeholder="Tìm theo Batch ID hoặc mã lô NCC..."
        />
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="input-base w-44"
        >
          <option value="">Tất cả trạng thái</option>
          <option value="RELEASED">RELEASED</option>
          <option value="PENDING_QC">PENDING_QC</option>
          <option value="QUARANTINED">QUARANTINED</option>
          <option value="EXPIRED">EXPIRED</option>
          <option value="RECALLED">RECALLED</option>
          <option value="DEPLETED">DEPLETED</option>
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
      />

      <Modal
        open={Boolean(qrModal)}
        title={`Nhãn QR Truy xuất — ${qrModal?.code ?? ""}`}
        subtitle="Chữ ký chống giả mạo HMAC-SHA256 (BR-17)"
        onClose={() => {
          if (qrModal?.url) URL.revokeObjectURL(qrModal.url);
          setQrModal(null);
        }}
      >
        {qrModal && (
          <div className="flex flex-col items-center space-y-3 py-2">
            <img src={qrModal.url} alt={qrModal.code} className="h-56 w-56 rounded-xl border border-slate-200 bg-white p-3 shadow-subtle" />
            <p className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100">{qrModal.code}</p>
            <code className="rounded-md bg-slate-100 px-2.5 py-1 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
              {qrModal.token}
            </code>
            <button
              type="button"
              onClick={() => void handleDownloadBatchPdf(qrModal.id, qrModal.code)}
              className="btn-primary mt-2 text-xs"
            >
              <Printer className="h-3.5 w-3.5" /> In tem lô PDF (A6)
            </button>
          </div>
        )}
      </Modal>
    </div>
  );
};
