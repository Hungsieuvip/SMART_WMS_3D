import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Check, ArrowRight, ShieldAlert } from "lucide-react";
import { apiRequest, ApiClientError } from "@/services/api/httpClient";
import { useAuth } from "@/context/AuthContext";
import { useToast } from "@/context/ToastContext";
import { useAlertsWebSocket } from "@/hooks/useAlertsWebSocket";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatDateTimeVN } from "@/utils/formatters";

interface AlertItem {
  id: string;
  alert_code: string;
  severity: string;
  title: string;
  message: string;
  status: string;
  is_read?: boolean;
  created_at: string;
}

interface UnreadCountPayload {
  unread_count: number;
  open_count: number;
}

export const NotificationPanel: React.FC = () => {
  const { hasPermission } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  const canRead = hasPermission("alert:read");
  const alertsWs = useAlertsWebSocket(canRead);

  const { data } = useQuery({
    queryKey: ["header-open-alerts"],
    queryFn: async () => apiRequest<AlertItem[]>("/alerts?status=OPEN&page_size=6"),
    enabled: canRead,
    refetchInterval: 60_000,
  });

  const unreadQ = useQuery({
    queryKey: ["alerts-unread-count"],
    queryFn: async () => (await apiRequest<UnreadCountPayload>("/alerts/unread-count")).data,
    enabled: canRead,
    refetchInterval: 60_000,
  });

  const ackMut = useMutation({
    mutationFn: async (id: string) => apiRequest(`/alerts/${id}/acknowledge`, { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["header-open-alerts"] });
      void qc.invalidateQueries({ queryKey: ["alerts-unread-count"] });
      void qc.invalidateQueries({ queryKey: ["alerts"] });
    },
    onError: (err) =>
      toast("error", "Không thể xác nhận cảnh báo", err instanceof ApiClientError ? err.message : "Lỗi API"),
  });

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!canRead) return null;

  const openAlerts = data?.data ?? [];
  const count = unreadQ.data?.unread_count ?? data?.meta?.pagination?.total_items ?? openAlerts.length;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label={`Thông báo (${count} cảnh báo chưa đọc)`}
        aria-expanded={open}
        className="relative flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100"
      >
        <Bell className="h-4 w-4" />
        {count > 0 && (
          <span className="absolute right-1.5 top-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-red-600 px-1 text-[10px] font-semibold text-white ring-2 ring-white dark:ring-slate-900">
            {count > 9 ? "9+" : count}
          </span>
        )}
        {alertsWs.status === "connected" && (
          <span
            title="Cảnh báo WebSocket Realtime đang kết nối"
            className="absolute bottom-1.5 right-1.5 h-1.5 w-1.5 rounded-full bg-emerald-500 ring-1 ring-white dark:ring-slate-900"
          />
        )}
      </button>

      {open && (
        <div className="animate-scale-in absolute right-0 z-40 mt-2 w-80 sm:w-96 origin-top-right overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] shadow-popover">
          <div className="flex items-center justify-between border-b border-[var(--border-hairline)] px-4 py-3">
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
              <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Cảnh báo Vận hành ({count})
              </span>
              <span
                className={`rounded px-1.5 py-0.5 text-[9px] font-semibold ${
                  alertsWs.status === "connected"
                    ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                    : "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400"
                }`}
              >
                {alertsWs.status === "connected" ? "LIVE" : "POLL"}
              </span>
            </div>
            <Link
              to="/notifications"
              onClick={() => setOpen(false)}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 hover:text-indigo-700 dark:text-indigo-400"
            >
              Xem tất cả <ArrowRight className="h-3 w-3" />
            </Link>
          </div>

          <div className="max-h-80 divide-y divide-slate-100 overflow-y-auto dark:divide-slate-800/80">
            {openAlerts.length === 0 ? (
              <div className="px-4 py-8 text-center text-xs text-slate-500 dark:text-slate-400">
                Không có cảnh báo nào đang mở. Hệ thống vận hành ổn định.
              </div>
            ) : (
              openAlerts.map((al) => (
                <div
                  key={al.id}
                  className="flex items-start justify-between gap-2.5 px-4 py-3 hover:bg-slate-50/70 dark:hover:bg-slate-800/40"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <StatusBadge value={al.severity} />
                      <span className="font-mono text-[10px] text-slate-400">{al.alert_code}</span>
                      {al.is_read === false && (
                        <span className="h-1.5 w-1.5 rounded-full bg-indigo-500" title="Chưa đọc" />
                      )}
                    </div>
                    <p className="mt-1 text-xs font-medium text-slate-800 dark:text-slate-100 line-clamp-1">
                      {al.title}
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400 line-clamp-2">
                      {al.message}
                    </p>
                    <p className="mt-1 text-[10px] text-slate-400">{formatDateTimeVN(al.created_at)}</p>
                  </div>
                  {hasPermission("alert:acknowledge") && (
                    <button
                      type="button"
                      onClick={() => ackMut.mutate(al.id)}
                      title="Xác nhận đã xem"
                      className="mt-0.5 shrink-0 rounded-md border border-slate-200 p-1 text-slate-500 hover:border-indigo-300 hover:text-indigo-600 dark:border-slate-700 dark:hover:text-indigo-400"
                    >
                      <Check className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
