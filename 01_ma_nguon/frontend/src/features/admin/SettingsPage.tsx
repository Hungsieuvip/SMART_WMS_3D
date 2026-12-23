import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Save, ShieldCheck } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { FilterToolbar, PageHeader, SearchInput } from "@/components/ui/Primitives";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ErrorState, LoadingState } from "@/components/ui/StateViews";

interface SettingRow {
  key: string;
  value: unknown;
  category: string;
  description: string | null;
  is_sensitive: boolean;
}

const ROLE_OPTIONS: Array<{ code: string; label: string; floorOperational?: boolean }> = [
  { code: "SUPER_ADMIN", label: "Quản trị hệ thống (SUPER_ADMIN)" },
  { code: "WAREHOUSE_MANAGER", label: "Quản lý kho (WAREHOUSE_MANAGER)" },
  { code: "VIEWER_AUDITOR", label: "Kiểm toán / Xem báo cáo (VIEWER_AUDITOR)" },
  { code: "INVENTORY_CONTROLLER", label: "Kiểm soát tồn & Kiểm kê (INVENTORY_CONTROLLER)", floorOperational: true },
  { code: "RECEIVING_STAFF", label: "Nhân viên nhập kho (RECEIVING_STAFF)", floorOperational: true },
  { code: "PICKING_DISPATCH_STAFF", label: "Nhân viên soạn & xuất kho (PICKING_DISPATCH_STAFF)", floorOperational: true },
  { code: "QC_INSPECTOR", label: "Nhân viên QC (QC_INSPECTOR)", floorOperational: true },
];

export const SettingsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const canWrite = hasPermission("settings:write");
  const [drafts, setDrafts] = useState<Record<string, unknown>>({});
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["system-settings"],
    queryFn: async () => (await apiRequest<SettingRow[]>("/settings")).data,
  });

  const saveMut = useMutation({
    mutationFn: async ({ key, value }: { key: string; value: unknown }) =>
      apiRequest(`/settings/${encodeURIComponent(key)}`, {
        method: "PUT",
        body: JSON.stringify({ value }),
      }),
    onSuccess: (_d, vars) => {
      toast("success", `Đã cập nhật cấu hình ${vars.key}`);
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[vars.key];
        return next;
      });
      void qc.invalidateQueries({ queryKey: ["system-settings"] });
      void qc.invalidateQueries({ queryKey: ["system-settings-outbound"] });
    },
    onError: (err) => toast("error", "Không thể lưu cấu hình", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  const categories = useMemo(
    () => Array.from(new Set((data ?? []).map((s) => s.category))).sort(),
    [data],
  );

  const grouped = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = (data ?? []).filter((s) => {
      if (categoryFilter && s.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        s.key.toLowerCase().includes(q) ||
        (s.description ?? "").toLowerCase().includes(q) ||
        s.category.toLowerCase().includes(q)
      );
    });
    const map = new Map<string, SettingRow[]>();
    for (const s of list) {
      const bucket = map.get(s.category) ?? [];
      bucket.push(s);
      map.set(s.category, bucket);
    }
    return Array.from(map.entries());
  }, [data, search, categoryFilter]);

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={error instanceof Error ? error.message : "Lỗi tải cấu hình"} onRetry={() => void refetch()} />;

  const getCurrentVal = (s: SettingRow): unknown =>
    Object.prototype.hasOwnProperty.call(drafts, s.key) ? drafts[s.key] : s.value;

  const isRowDirty = (s: SettingRow): boolean =>
    Object.prototype.hasOwnProperty.call(drafts, s.key) &&
    JSON.stringify(drafts[s.key]) !== JSON.stringify(s.value);

  const renderControl = (s: SettingRow) => {
    const cur = getCurrentVal(s);

    // 1. Boolean toggle switches
    if (typeof s.value === "boolean") {
      const checked = Boolean(cur);
      return (
        <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium">
          <input
            type="checkbox"
            checked={checked}
            disabled={!canWrite}
            onChange={(e) => setDrafts((prev) => ({ ...prev, [s.key]: e.target.checked }))}
            className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
          />
          <span>{checked ? "Đang bật (true)" : "Đang tắt (false)"}</span>
        </label>
      );
    }

    // 2. Default picking strategy dropdown
    if (s.key === "default_picking_strategy") {
      return (
        <select
          value={String(cur ?? "FEFO")}
          disabled={!canWrite}
          onChange={(e) => setDrafts((prev) => ({ ...prev, [s.key]: e.target.value }))}
          className="input-base w-44 font-mono text-xs"
        >
          <option value="FEFO">FEFO (Ưu tiên HSD gần nhất)</option>
          <option value="FIFO">FIFO (Nhập trước xuất trước)</option>
        </select>
      );
    }

    // 3. Role multi-select checkboxes for Remember Me 30-day policy
    if (s.key === "remember_me_allowed_roles") {
      const selectedRoles = Array.isArray(cur) ? (cur as string[]) : [];
      const toggleRole = (code: string) => {
        const next = selectedRoles.includes(code)
          ? selectedRoles.filter((r) => r !== code)
          : [...selectedRoles, code];
        setDrafts((prev) => ({ ...prev, [s.key]: next }));
      };
      return (
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {ROLE_OPTIONS.map((role) => (
            <label
              key={role.code}
              className="flex items-center gap-2 rounded-lg border border-slate-200/80 bg-slate-50/60 px-2.5 py-1.5 text-[11px] dark:border-slate-700 dark:bg-slate-800/40"
            >
              <input
                type="checkbox"
                checked={selectedRoles.includes(role.code)}
                disabled={!canWrite}
                onChange={() => toggleRole(role.code)}
                className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              <span className="truncate font-medium text-slate-700 dark:text-slate-200">{role.label}</span>
              {role.floorOperational && (
                <span className="ml-auto shrink-0 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                  Sàn kho
                </span>
              )}
            </label>
          ))}
        </div>
      );
    }

    // 4. Numeric settings
    if (typeof s.value === "number") {
      return (
        <input
          type="number"
          step={s.key === "inbound_over_tolerance_pct" ? "0.01" : "1"}
          value={String(cur ?? "")}
          disabled={!canWrite}
          onChange={(e) => {
            const raw = e.target.value;
            const num = s.key === "inbound_over_tolerance_pct" ? Number.parseFloat(raw) : Number.parseInt(raw, 10);
            setDrafts((prev) => ({ ...prev, [s.key]: Number.isNaN(num) ? raw : num }));
          }}
          className="input-base w-36 font-mono text-xs tabular-nums"
        />
      );
    }

    // 5. Fallback string/JSON input
    const strVal = typeof cur === "string" ? cur : JSON.stringify(cur);
    return (
      <input
        value={strVal}
        disabled={!canWrite}
        onChange={(e) => setDrafts((prev) => ({ ...prev, [s.key]: e.target.value }))}
        className="input-base w-full font-mono text-xs sm:w-56"
      />
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Cấu hình Vận hành & Bảo mật Kho"
        subtitle="Chỉ hiển thị các tham số vận hành thiết yếu (cảnh báo HSD, FEFO/FIFO, dung sai nhập, quét QR, sức chứa Bin) và chính sách bảo mật phiên (Remember Me theo vai trò)"
      />

      <FilterToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="Tìm theo khóa cấu hình hoặc mô tả..." className="w-full sm:w-72" />
        <select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)} className="input-base w-full sm:w-48">
          <option value="">Tất cả nhóm cấu hình</option>
          {categories.map((cat) => (
            <option key={cat} value={cat}>{cat}</option>
          ))}
        </select>
        {(search || categoryFilter) && (
          <button type="button" onClick={() => { setSearch(""); setCategoryFilter(""); }} className="btn-ghost text-xs">
            Xóa bộ lọc
          </button>
        )}
      </FilterToolbar>

      <div className="space-y-5">
        {grouped.map(([category, items]) => (
          <div key={category} className="card-base overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50/70 px-5 py-3 dark:border-slate-800 dark:bg-slate-800/40">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-3.5 w-3.5 text-indigo-500" />
                <span className="section-label">{category}</span>
                <span className="rounded-full bg-slate-200/70 px-2 py-0.5 text-[11px] font-medium text-slate-600 dark:bg-slate-700 dark:text-slate-300">
                  {items.length}
                </span>
              </div>
            </div>
            <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
              {items.map((s) => {
                const dirty = isRowDirty(s);
                return (
                  <div
                    key={s.key}
                    className="flex flex-col gap-3 px-5 py-4 lg:flex-row lg:items-center lg:justify-between"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-slate-900 dark:text-white">{s.key}</span>
                        {s.is_sensitive && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-700 dark:bg-rose-950/60 dark:text-rose-300">
                            <Lock className="h-3 w-3" /> Chỉ SUPER_ADMIN
                          </span>
                        )}
                        {dirty && <StatusBadge value="PENDING" />}
                      </div>
                      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{s.description || "Tham số cấu hình vận hành"}</p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      {renderControl(s)}
                      {canWrite && (
                        <button
                          type="button"
                          onClick={() => saveMut.mutate({ key: s.key, value: getCurrentVal(s) })}
                          disabled={saveMut.isPending}
                          className={dirty ? "btn-primary px-3 py-2 text-xs" : "btn-secondary px-3 py-2 text-xs"}
                        >
                          <Save className="h-3.5 w-3.5" /> Lưu
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
        {grouped.length === 0 && (
          <div className="card-base p-8 text-center text-xs text-slate-500">
            Không tìm thấy tham số cấu hình nào phù hợp với bộ lọc.
          </div>
        )}
      </div>
    </div>
  );
};
