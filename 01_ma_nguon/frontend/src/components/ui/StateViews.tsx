import React from "react";
import { AlertCircle, Inbox, RefreshCw } from "lucide-react";

export const SkeletonCards: React.FC<{ count?: number }> = ({ count = 4 }) => (
  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
    {Array.from({ length: count }).map((_, idx) => (
      <div key={idx} className="card-base p-5 animate-pulse">
        <div className="flex items-center justify-between">
          <div className="h-3.5 w-28 rounded bg-slate-200 dark:bg-slate-800" />
          <div className="h-8 w-8 rounded-lg bg-slate-100 dark:bg-slate-800/80" />
        </div>
        <div className="mt-4 h-7 w-24 rounded bg-slate-200 dark:bg-slate-800" />
        <div className="mt-2.5 h-3 w-36 rounded bg-slate-100 dark:bg-slate-800/70" />
      </div>
    ))}
  </div>
);

export const SkeletonTable: React.FC<{ rows?: number; cols?: number }> = ({ rows = 6, cols = 5 }) => (
  <div className="card-base overflow-hidden animate-pulse">
    <div className="border-b border-[var(--border-hairline)] bg-slate-50/80 px-4 py-3 dark:bg-slate-900/60">
      <div className="flex gap-6">
        {Array.from({ length: cols }).map((_, idx) => (
          <div key={idx} className="h-3 w-20 rounded bg-slate-200 dark:bg-slate-800" />
        ))}
      </div>
    </div>
    <div className="divide-y divide-slate-100 dark:divide-slate-800/70">
      {Array.from({ length: rows }).map((_, rIdx) => (
        <div key={rIdx} className="flex items-center gap-6 px-4 py-3.5">
          {Array.from({ length: cols }).map((_, cIdx) => (
            <div
              key={cIdx}
              className={`h-3.5 rounded bg-slate-100 dark:bg-slate-800/80 ${
                cIdx === 0 ? "w-24" : cIdx === 1 ? "w-40" : "w-20"
              }`}
            />
          ))}
        </div>
      ))}
    </div>
  </div>
);

export const LoadingState: React.FC<{ message?: string; compact?: boolean }> = ({
  message = "Đang tải dữ liệu...",
  compact = false,
}) => (
  <div className={`space-y-4 ${compact ? "py-6" : "py-4"}`} role="status" aria-live="polite">
    <div className="flex items-center gap-2.5 text-xs font-medium text-slate-500 dark:text-slate-400">
      <span className="h-2 w-2 rounded-full bg-indigo-500 animate-ping" />
      <span>{message}</span>
    </div>
    {!compact && <SkeletonTable rows={5} cols={5} />}
  </div>
);

export const EmptyState: React.FC<{
  title?: string;
  description?: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}> = ({
  title = "Chưa có dữ liệu",
  description = "Không tìm thấy bản ghi nào khớp với bộ lọc hiện tại. Thử điều chỉnh điều kiện tìm kiếm hoặc tạo bản ghi mới.",
  action,
  icon,
}) => (
  <div className="card-base flex flex-col items-center justify-center px-6 py-14 text-center">
    <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-400 dark:border-slate-800 dark:bg-slate-900">
      {icon ?? <Inbox className="h-5 w-5" />}
    </div>
    <h3 className="mt-3.5 text-sm font-semibold text-slate-900 dark:text-slate-100">{title}</h3>
    <p className="mt-1 max-w-sm text-xs leading-relaxed text-slate-500 dark:text-slate-400">{description}</p>
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const ErrorState: React.FC<{
  message?: string;
  onRetry?: () => void;
}> = ({ message = "Không thể tải dữ liệu từ máy chủ.", onRetry }) => (
  <div
    className="card-base flex flex-col items-center justify-center border-red-200/70 px-6 py-14 text-center dark:border-red-900/40"
    role="alert"
  >
    <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-red-50 text-red-600 dark:bg-red-950/50 dark:text-red-400">
      <AlertCircle className="h-5 w-5" />
    </div>
    <h3 className="mt-3.5 text-sm font-semibold text-slate-900 dark:text-slate-100">
      Không thể tải dữ liệu
    </h3>
    <p className="mt-1 max-w-md text-xs leading-relaxed text-red-600 dark:text-red-400">{message}</p>
    {onRetry && (
      <button onClick={onRetry} className="btn-secondary mt-4 text-xs">
        <RefreshCw className="h-3.5 w-3.5" /> Thử lại
      </button>
    )}
  </div>
);
