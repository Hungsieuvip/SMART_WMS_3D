import React, { useEffect, useRef, useState } from "react";
import { ChevronDown, Info, MoreHorizontal, Search, X } from "lucide-react";

/* ============================================================================
 * PageHeader
 * ============================================================================ */
export const PageHeader: React.FC<{
  title: string;
  subtitle?: string;
  badge?: React.ReactNode;
  actions?: React.ReactNode;
}> = ({ title, subtitle, badge, actions }) => (
  <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2.5">
        <h1 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-slate-50 sm:text-[22px]">
          {title}
        </h1>
        {badge}
      </div>
      {subtitle && (
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>
      )}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
  </div>
);

/* ============================================================================
 * KPIStatCard (and backwards-compatible KpiCard alias)
 * ============================================================================ */
export interface KPIStatCardProps {
  label: string;
  value: string | number;
  subtext?: string;
  icon: React.ReactNode;
  accent?: "indigo" | "blue" | "teal" | "emerald" | "amber" | "red";
  trend?: { label: string; tone: "positive" | "negative" | "neutral" };
  progressPct?: number;
  hint?: string;
  onClick?: () => void;
}

const ACCENT_STYLES = {
  indigo: "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300",
  blue: "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300",
  teal: "bg-teal-50 text-teal-700 dark:bg-teal-950/60 dark:text-teal-300",
  emerald: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300",
  amber: "bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300",
  red: "bg-red-50 text-red-700 dark:bg-red-950/60 dark:text-red-300",
};

const PROGRESS_BAR_STYLES = {
  indigo: "bg-indigo-600",
  blue: "bg-blue-600",
  teal: "bg-teal-600",
  emerald: "bg-emerald-600",
  amber: "bg-amber-500",
  red: "bg-red-600",
};

export const KPIStatCard: React.FC<KPIStatCardProps> = ({
  label,
  value,
  subtext,
  icon,
  accent = "indigo",
  trend,
  progressPct,
  hint,
  onClick,
}) => {
  const trendTone =
    trend?.tone === "positive"
      ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300"
      : trend?.tone === "negative"
        ? "bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-300"
        : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300";

  return (
    <div
      onClick={onClick}
      className={`card-base p-4 sm:p-5 transition-colors duration-150 ${
        onClick ? "cursor-pointer hover:border-indigo-300 dark:hover:border-indigo-700" : "hover:border-slate-300/90 dark:hover:border-slate-700"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-1.5 min-w-0">
          <p className="truncate text-xs font-medium text-slate-500 dark:text-slate-400">{label}</p>
          {hint && (
            <span title={hint} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-300">
              <Info className="h-3.5 w-3.5" />
            </span>
          )}
        </div>
        <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${ACCENT_STYLES[accent]}`}>
          {icon}
        </div>
      </div>

      <div className="mt-3 flex items-baseline justify-between gap-2">
        <p className="metric-value text-2xl leading-none sm:text-[26px]">{value}</p>
        {trend && (
          <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-medium tabular-nums ${trendTone}`}>
            {trend.label}
          </span>
        )}
      </div>

      {typeof progressPct === "number" && (
        <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
          <div
            className={`h-full rounded-full transition-all duration-300 ${PROGRESS_BAR_STYLES[accent]}`}
            style={{ width: `${Math.min(100, Math.max(0, progressPct))}%` }}
          />
        </div>
      )}

      {subtext && (
        <p className="mt-2 truncate text-xs text-slate-500 dark:text-slate-400">{subtext}</p>
      )}
    </div>
  );
};

export const KpiCard = KPIStatCard;

/* ============================================================================
 * ChartCard
 * ============================================================================ */
export const ChartCard: React.FC<{
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}> = ({ title, subtitle, action, children, className = "" }) => (
  <section className={`card-base flex flex-col p-5 ${className}`}>
    <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-50">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{subtitle}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
    <div className="flex-1 min-h-0">{children}</div>
  </section>
);

/* ============================================================================
 * SearchInput & FilterToolbar
 * ============================================================================ */
export const SearchInput: React.FC<{
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  className?: string;
}> = ({ value, onChange, placeholder = "Tìm kiếm...", className = "" }) => (
  <div className={`relative flex-1 min-w-[200px] ${className}`}>
    <Search
      className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
      aria-hidden="true"
    />
    <input
      type="text"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      className="input-base pl-9 pr-8"
    />
    {value && (
      <button
        type="button"
        onClick={() => onChange("")}
        aria-label="Xóa tìm kiếm"
        className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-slate-800"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    )}
  </div>
);

export const FilterToolbar: React.FC<{
  children: React.ReactNode;
  rightSlot?: React.ReactNode;
  className?: string;
}> = ({ children, rightSlot, className = "" }) => (
  <div
    className={`card-base flex flex-col gap-3 p-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between ${className}`}
  >
    <div className="flex flex-1 flex-wrap items-center gap-2.5">{children}</div>
    {rightSlot && <div className="flex items-center gap-2 shrink-0">{rightSlot}</div>}
  </div>
);

/* ============================================================================
 * FormField & FormSection
 * ============================================================================ */
export const FormField: React.FC<{
  label: string;
  required?: boolean;
  helper?: string;
  error?: string;
  children: React.ReactNode;
  className?: string;
}> = ({ label, required, helper, error, children, className = "" }) => (
  <div className={`space-y-1.5 ${className}`}>
    <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">
      {label}
      {required && <span className="ml-0.5 text-red-500">*</span>}
    </label>
    {children}
    {error ? (
      <p className="text-xs text-red-600 dark:text-red-400">{error}</p>
    ) : helper ? (
      <p className="text-[11px] text-slate-500 dark:text-slate-400">{helper}</p>
    ) : null}
  </div>
);

export const FormSection: React.FC<{
  title: string;
  description?: string;
  children: React.ReactNode;
}> = ({ title, description, children }) => (
  <div className="space-y-3 border-t border-slate-100 pt-4 first:border-t-0 first:pt-0 dark:border-slate-800/80">
    <div>
      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
        {title}
      </h3>
      {description && <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{description}</p>}
    </div>
    {children}
  </div>
);

/* ============================================================================
 * ActionMenu (Dropdown)
 * ============================================================================ */
export interface ActionMenuItem {
  label: string;
  icon?: React.ReactNode;
  onClick: () => void;
  danger?: boolean;
  disabled?: boolean;
}

export const ActionMenu: React.FC<{
  items: ActionMenuItem[];
  label?: string;
}> = ({ items, label }) => {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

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

  if (items.length === 0) return null;

  return (
    <div ref={ref} className="relative inline-block text-left">
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        aria-haspopup="menu"
        aria-expanded={open}
        className="btn-secondary px-2 py-1 text-xs"
      >
        {label ? (
          <>
            <span>{label}</span>
            <ChevronDown className="h-3.5 w-3.5" />
          </>
        ) : (
          <MoreHorizontal className="h-4 w-4" />
        )}
      </button>
      {open && (
        <div
          role="menu"
          className="animate-scale-in absolute right-0 z-30 mt-1.5 w-48 origin-top-right rounded-lg border border-slate-200 bg-white p-1 shadow-popover dark:border-slate-700 dark:bg-slate-900"
        >
          {items.map((item, idx) => (
            <button
              key={idx}
              role="menuitem"
              type="button"
              disabled={item.disabled}
              onClick={(e) => {
                e.stopPropagation();
                setOpen(false);
                item.onClick();
              }}
              className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs font-medium transition-colors disabled:opacity-40 ${
                item.danger
                  ? "text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/40"
                  : "text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * Modal & Drawer (Accessible, Escape + Backdrop Close, Subtle Transitions)
 * ============================================================================ */
export const Modal: React.FC<{
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: React.ReactNode;
  maxWidth?: string;
}> = ({ open, title, subtitle, onClose, children, maxWidth = "max-w-lg" }) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="animate-fade-in fixed inset-0 z-50 flex items-center justify-center bg-slate-950/55 p-4 backdrop-blur-[2px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className={`animate-scale-in card-base w-full ${maxWidth} max-h-[90vh] flex flex-col overflow-hidden shadow-popover`}>
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border-hairline)] px-5 py-4">
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-50">{title}</h2>
            {subtitle && <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hộp thoại"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  );
};

export const Drawer: React.FC<{
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: React.ReactNode;
}> = ({ open, title, subtitle, onClose, children }) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="animate-fade-in fixed inset-0 z-50 flex justify-end bg-slate-950/45 backdrop-blur-[2px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="animate-slide-in-right flex h-full w-full max-w-xl flex-col border-l border-[var(--border-hairline)] bg-[var(--bg-surface)] shadow-2xl">
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border-hairline)] px-6 py-4">
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-50">{title}</h2>
            {subtitle && <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng bảng chi tiết"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-6">{children}</div>
      </div>
    </div>
  );
};
