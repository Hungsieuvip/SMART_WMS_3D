import React from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { PaginationMeta } from "@/types/api";
import { EmptyState, ErrorState, SkeletonTable } from "./StateViews";

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => React.ReactNode;
  className?: string;
  align?: "left" | "right" | "center";
}

interface DataTableProps<T> {
  columns: Column<T>[];
  data: T[];
  rowKey: (row: T) => string;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  pagination?: PaginationMeta;
  onPageChange?: (page: number) => void;
  onRowClick?: (row: T) => void;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyAction?: React.ReactNode;
}

const ALIGN_CLASS = {
  left: "text-left",
  right: "text-right tabular-nums",
  center: "text-center",
};

export function DataTable<T>({
  columns,
  data,
  rowKey,
  loading,
  error,
  onRetry,
  pagination,
  onPageChange,
  onRowClick,
  emptyTitle,
  emptyDescription,
  emptyAction,
}: DataTableProps<T>) {
  if (loading) return <SkeletonTable rows={6} cols={Math.min(columns.length, 6)} />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;
  if (data.length === 0) {
    return (
      <EmptyState
        title={emptyTitle}
        description={emptyDescription}
        action={emptyAction}
      />
    );
  }

  return (
    <div className="card-base overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead className="border-b border-[var(--border-hairline)] bg-slate-50/85 dark:bg-slate-900/70">
            <tr>
              {columns.map((c) => (
                <th
                  key={c.key}
                  className={`px-4 py-3 text-[11px] font-semibold uppercase tracking-[0.05em] text-slate-500 whitespace-nowrap dark:text-slate-400 ${
                    ALIGN_CLASS[c.align ?? "left"]
                  } ${c.className ?? ""}`}
                >
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100/90 dark:divide-slate-800/75">
            {data.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={`transition-colors duration-150 ${
                  onRowClick
                    ? "cursor-pointer hover:bg-indigo-50/40 dark:hover:bg-indigo-950/25"
                    : "hover:bg-slate-50/70 dark:hover:bg-slate-800/35"
                }`}
              >
                {columns.map((c) => (
                  <td
                    key={c.key}
                    className={`px-4 py-3 align-middle text-[13px] text-slate-700 dark:text-slate-200 ${
                      ALIGN_CLASS[c.align ?? "left"]
                    } ${c.className ?? ""}`}
                  >
                    {c.render(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {pagination && pagination.total_pages > 1 && onPageChange && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-hairline)] bg-slate-50/50 px-4 py-2.5 text-xs text-slate-500 dark:bg-slate-900/40 dark:text-slate-400">
          <span className="tabular-nums">
            Trang <strong className="font-semibold text-slate-700 dark:text-slate-200">{pagination.page}</strong> /{" "}
            {pagination.total_pages} · Tổng{" "}
            <strong className="font-semibold text-slate-700 dark:text-slate-200">{pagination.total_items}</strong> bản ghi
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              className="btn-secondary px-2.5 py-1 text-xs"
              disabled={pagination.page <= 1}
              onClick={() => onPageChange(pagination.page - 1)}
            >
              <ChevronLeft className="h-3.5 w-3.5" /> Trước
            </button>
            <button
              type="button"
              className="btn-secondary px-2.5 py-1 text-xs"
              disabled={pagination.page >= pagination.total_pages}
              onClick={() => onPageChange(pagination.page + 1)}
            >
              Sau <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
