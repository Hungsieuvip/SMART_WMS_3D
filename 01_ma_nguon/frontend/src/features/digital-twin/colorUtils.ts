import type { TwinBin, TwinSceneData, VisualizationMode } from "./types";

export interface LegendItem {
  color: string;
  label: string;
}

export function getBinColorHex(
  bin: TwinBin,
  mode: VisualizationMode,
  isHighlighted: boolean,
  isSelected: boolean
): string {
  if (isSelected) return "#38bdf8"; // Bright cyan selection
  if (isHighlighted) return "#facc15"; // Bright yellow search highlight

  // Safety invariant: any bin holding RECALLED stock ALWAYS renders crimson red (#be123c) across all heatmap modes
  if (bin.visual_state === "RECALLED" || bin.batches?.some((b) => b.status === "RECALLED")) {
    return "#be123c";
  }

  if (mode === "OCCUPANCY_HEATMAP") {
    if (bin.status === "BLOCKED" || bin.status === "MAINTENANCE") return "#475569";
    if (Number(bin.total_qty) <= 0) return "#cbd5e1";
    if (bin.occupancy_pct >= 90) return "#dc2626";
    if (bin.occupancy_pct >= 65) return "#f59e0b";
    if (bin.occupancy_pct >= 30) return "#22c55e";
    return "#60a5fa";
  }

  if (mode === "EXPIRY_RISK") {
    switch (bin.visual_state) {
      case "RECALLED":
        return "#be123c";
      case "EXPIRED":
        return "#ef4444";
      case "QUARANTINED":
        return "#a855f7";
      case "EXPIRING_SOON":
        return "#f59e0b";
      case "EMPTY":
        return "#e2e8f0";
      default:
        return "#10b981";
    }
  }

  if (mode === "PICK_VELOCITY") {
    const picks = bin.pick_count_30d ?? 0;
    if (Number(bin.total_qty) <= 0 && picks === 0) return "#e2e8f0";
    if (picks >= 10) return "#dc2626"; // Hot fast-mover
    if (picks >= 4) return "#f97316"; // Warm
    if (picks >= 1) return "#22c55e"; // Active
    return "#64748b"; // Zero picks in 30d
  }

  if (mode === "AGING_DEAD_STOCK") {
    if (Number(bin.total_qty) <= 0) return "#e2e8f0";
    const age = bin.max_age_days ?? 0;
    if (age >= 180) return "#991b1b"; // Dead stock (>= 180d)
    if (age >= 90) return "#f97316"; // Slow moving (90-179d)
    if (age >= 31) return "#eab308"; // Aging (31-89d)
    return "#10b981"; // Fresh (0-30d)
  }

  if (mode === "RACK_STRUCTURAL_LOAD") {
    const loadPct = bin.rack_load_pct ?? 0;
    if (loadPct >= 100) return "#b91c1c"; // Overload (>= 100%)
    if (loadPct >= 80) return "#f97316"; // Heavy (80-99%)
    if (loadPct >= 40) return "#22c55e"; // Balanced (40-79%)
    if (loadPct > 0) return "#60a5fa"; // Light (1-39%)
    return "#cbd5e1"; // Empty rack
  }

  // Default STATUS mode
  switch (bin.visual_state) {
    case "RECALLED":
      return "#be123c";
    case "EXPIRED":
      return "#ef4444";
    case "QUARANTINED":
      return "#a855f7";
    case "EXPIRING_SOON":
      return "#f59e0b";
    case "FULL":
      return "#ea580c";
    case "OCCUPIED":
      return "#2563eb";
    case "BLOCKED":
    case "MAINTENANCE":
      return "#475569";
    default:
      return "#cbd5e1";
  }
}

export function getLegendForMode(mode: VisualizationMode): LegendItem[] {
  if (mode === "OCCUPANCY_HEATMAP") {
    return [
      { color: "#cbd5e1", label: "Trống (0%)" },
      { color: "#60a5fa", label: "Thấp (< 30%)" },
      { color: "#22c55e", label: "Ổn định (30–64%)" },
      { color: "#f59e0b", label: "Gần đầy (65–89%)" },
      { color: "#dc2626", label: "Đầy / Quá tải (≥ 90%)" },
      { color: "#475569", label: "Khóa / Bảo trì" },
    ];
  }
  if (mode === "EXPIRY_RISK") {
    return [
      { color: "#10b981", label: "An toàn (> 30 ngày)" },
      { color: "#f59e0b", label: "Sắp hết hạn (≤ 30 ngày)" },
      { color: "#ef4444", label: "Đã hết hạn (BR-10)" },
      { color: "#a855f7", label: "Cách ly / Chờ QC" },
      { color: "#be123c", label: "Đang Thu hồi (Recalled)" },
      { color: "#e2e8f0", label: "Vị trí trống" },
    ];
  }
  if (mode === "PICK_VELOCITY") {
    return [
      { color: "#dc2626", label: "Rất nóng (≥ 10 lượt pick/30d)" },
      { color: "#f97316", label: "Cao (4–9 lượt/30d)" },
      { color: "#22c55e", label: "Hoạt động (1–3 lượt/30d)" },
      { color: "#64748b", label: "Chưa có lượt pick 30d" },
      { color: "#e2e8f0", label: "Bin trống" },
    ];
  }
  if (mode === "AGING_DEAD_STOCK") {
    return [
      { color: "#10b981", label: "Mới nhập (0–30 ngày)" },
      { color: "#eab308", label: "Lưu kho (31–89 ngày)" },
      { color: "#f97316", label: "Chậm luân chuyển (90–179 ngày)" },
      { color: "#991b1b", label: "Hàng tồn chết (≥ 180 ngày)" },
      { color: "#e2e8f0", label: "Bin trống" },
    ];
  }
  if (mode === "RACK_STRUCTURAL_LOAD") {
    return [
      { color: "#b91c1c", label: "Quá tải kệ (≥ 100%)" },
      { color: "#f97316", label: "Tải nặng (80–99%)" },
      { color: "#22c55e", label: "Cân bằng (40–79%)" },
      { color: "#60a5fa", label: "Tải nhẹ (1–39%)" },
      { color: "#cbd5e1", label: "Kệ trống (0%)" },
    ];
  }
  return [
    { color: "#cbd5e1", label: "Trống (Empty)" },
    { color: "#2563eb", label: "Đang chứa hàng" },
    { color: "#ea580c", label: "Gần đầy / Đầy (Full)" },
    { color: "#f59e0b", label: "Cận hạn (≤ 30 ngày)" },
    { color: "#ef4444", label: "Hết hạn (Expired)" },
    { color: "#a855f7", label: "Cách ly / QC" },
    { color: "#be123c", label: "Thu hồi (Recalled)" },
    { color: "#475569", label: "Khóa / Bảo trì" },
  ];
}

export interface BinDeltaPatch {
  bin_id: string;
  total_qty?: string;
  occupancy_pct?: number;
  visual_state?: string;
  status?: string;
}

/** Pure immutable delta reducer for live WS bin updates without full scene flicker. */
export function applyBinDeltaToScene(
  scene: TwinSceneData,
  patches: BinDeltaPatch[],
  nextSequence: number
): TwinSceneData {
  if (!patches.length) return scene;
  const map = new Map(patches.map((p) => [p.bin_id, p]));
  return {
    ...scene,
    sequence: Math.max(scene.sequence, nextSequence),
    bins: scene.bins.map((b) => {
      const p = map.get(b.id);
      if (!p) return b;
      return {
        ...b,
        total_qty: p.total_qty ?? b.total_qty,
        occupancy_pct: p.occupancy_pct ?? b.occupancy_pct,
        visual_state: p.visual_state ?? b.visual_state,
        status: p.status ?? b.status,
      };
    }),
  };
}
