/** Localization & formatting helpers matching BR-23 (dd/MM/yyyy, #,##0.###, #,##0 ₫). */

export function formatQty(val: string | number | null | undefined): string {
  if (val === null || val === undefined || val === "") return "0";
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return String(val);
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 3,
  }).format(num);
}

export function formatVND(val: string | number | null | undefined): string {
  if (val === null || val === undefined || val === "") return "0 ₫";
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return String(val);
  return `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(num)} ₫`;
}

export function formatDateVN(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  }).format(d);
}

export function formatDateTimeVN(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(d);
}

