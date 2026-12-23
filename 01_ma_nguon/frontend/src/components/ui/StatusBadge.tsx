import React from "react";

interface BadgeSpec {
  pill: string;
  dot: string;
}

const POSITIVE: BadgeSpec = {
  pill: "bg-emerald-50 text-emerald-700 border-emerald-200/80 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800/70",
  dot: "bg-emerald-500",
};
const INFO: BadgeSpec = {
  pill: "bg-blue-50 text-blue-700 border-blue-200/80 dark:bg-blue-950/40 dark:text-blue-300 dark:border-blue-800/70",
  dot: "bg-blue-500",
};
const INDIGO: BadgeSpec = {
  pill: "bg-indigo-50 text-indigo-700 border-indigo-200/80 dark:bg-indigo-950/40 dark:text-indigo-300 dark:border-indigo-800/70",
  dot: "bg-indigo-500",
};
const TEAL: BadgeSpec = {
  pill: "bg-teal-50 text-teal-700 border-teal-200/80 dark:bg-teal-950/40 dark:text-teal-300 dark:border-teal-800/70",
  dot: "bg-teal-500",
};
const WARNING: BadgeSpec = {
  pill: "bg-amber-50 text-amber-800 border-amber-200/80 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800/70",
  dot: "bg-amber-500",
};
const DANGER: BadgeSpec = {
  pill: "bg-red-50 text-red-700 border-red-200/80 dark:bg-red-950/40 dark:text-red-300 dark:border-red-800/70",
  dot: "bg-red-500",
};
const CRITICAL: BadgeSpec = {
  pill: "bg-rose-50 text-rose-800 border-rose-300/80 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-800/80",
  dot: "bg-rose-600",
};
const NEUTRAL: BadgeSpec = {
  pill: "bg-slate-100 text-slate-700 border-slate-200/90 dark:bg-slate-800/80 dark:text-slate-300 dark:border-slate-700",
  dot: "bg-slate-400",
};

const STATUS_MAP: Record<string, BadgeSpec> = {
  ACTIVE: POSITIVE,
  RELEASED: POSITIVE,
  PASS: POSITIVE,
  PASSED: POSITIVE,
  COMPLETED: POSITIVE,
  DISPATCHED: POSITIVE,
  DELIVERED: POSITIVE,
  RESOLVED: POSITIVE,
  APPLIED: POSITIVE,
  LOW: POSITIVE,
  OK: POSITIVE,
  // Info / Workflow
  APPROVED: INFO,
  CONFIRMED: INFO,
  ACKNOWLEDGED: INFO,
  NORMAL: INFO,
  INBOUND: INFO,
  ALLOCATED: INDIGO,
  SHIPPED: INDIGO,
  PICKED: INDIGO,
  FEFO: INDIGO,
  FIFO: TEAL,
  AMBIENT: NEUTRAL,
  DRY: NEUTRAL,
  COLD: TEAL,
  FROZEN: INFO,
  TRANSFER: INDIGO,
  SLOTTING: INDIGO,
  FEFO_ROUTING: TEAL,
  SPACE_REBALANCE: INFO,
  // Warning / Pending
  PENDING: WARNING,
  PENDING_QC: WARNING,
  QC_PENDING: WARNING,
  PUTAWAY: WARNING,
  PICKING: WARNING,
  IN_TRANSIT: WARNING,
  CONDITIONAL: WARNING,
  CONDITIONAL_PASS: WARNING,
  RESERVED: WARNING,
  WARNING: WARNING,
  NEAR_EXPIRY: WARNING,
  MEDIUM: WARNING,
  OUTBOUND: WARNING,
  ANOMALY_RISK: WARNING,
  // Danger / Critical
  FAIL: DANGER,
  FAILED: DANGER,
  QUARANTINED: DANGER,
  EXPIRED: DANGER,
  HIGH: DANGER,
  URGENT: DANGER,
  BLOCKED: DANGER,
  REJECTED: DANGER,
  OPEN: DANGER,
  HAZMAT: DANGER,
  RECALLED: CRITICAL,
  CRITICAL: CRITICAL,
};

export const StatusBadge: React.FC<{
  value: string | boolean;
  className?: string;
  showDot?: boolean;
}> = ({ value, className = "", showDot = true }) => {
  const label = typeof value === "boolean" ? (value ? "ACTIVE" : "INACTIVE") : value;
  const spec = STATUS_MAP[label] ?? NEUTRAL;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium tracking-wide whitespace-nowrap ${spec.pill} ${className}`}
    >
      {showDot && <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${spec.dot}`} aria-hidden="true" />}
      {label}
    </span>
  );
};
