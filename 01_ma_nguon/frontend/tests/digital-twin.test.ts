import { describe, expect, it } from "vitest";
import { getBinColorHex, getLegendForMode } from "@/features/digital-twin/colorUtils";
import type { TwinBin } from "@/features/digital-twin/types";

const baseBin: TwinBin = {
  id: "bin-1",
  code: "HCM-AMB01-L1-B01",
  zone_code: "Z-HCM-AMB",
  zone_type: "AMBIENT",
  rack_code: "R-AMB01",
  level_number: 1,
  bin_type: "STANDARD",
  status: "ACTIVE",
  visual_state: "OCCUPIED",
  pos_x: 4,
  pos_y: 0.7,
  pos_z: 9.5,
  width_m: 0.95,
  height_m: 1.3,
  depth_m: 1.15,
  occupancy_pct: 75,
  total_qty: "500",
  batches: [],
};

describe("3D Digital Twin Color & Heatmap Modes", () => {
  it("highlights selected and search-matched bins with priority colors", () => {
    expect(getBinColorHex(baseBin, "STATUS", false, true)).toBe("#38bdf8");
    expect(getBinColorHex(baseBin, "STATUS", true, false)).toBe("#facc15");
  });

  it("maps occupancy heatmap thresholds accurately", () => {
    expect(getBinColorHex({ ...baseBin, occupancy_pct: 95 }, "OCCUPANCY_HEATMAP", false, false)).toBe("#dc2626");
    expect(getBinColorHex({ ...baseBin, occupancy_pct: 70 }, "OCCUPANCY_HEATMAP", false, false)).toBe("#f59e0b");
    expect(getBinColorHex({ ...baseBin, occupancy_pct: 40 }, "OCCUPANCY_HEATMAP", false, false)).toBe("#22c55e");
    expect(getBinColorHex({ ...baseBin, total_qty: "0", occupancy_pct: 0 }, "OCCUPANCY_HEATMAP", false, false)).toBe("#cbd5e1");
  });

  it("maps expiry & risk states and provides legends for all 3 modes", () => {
    expect(getBinColorHex({ ...baseBin, visual_state: "RECALLED" }, "EXPIRY_RISK", false, false)).toBe("#be123c");
    expect(getBinColorHex({ ...baseBin, visual_state: "EXPIRED" }, "EXPIRY_RISK", false, false)).toBe("#ef4444");
    expect(getBinColorHex({ ...baseBin, visual_state: "QUARANTINED" }, "EXPIRY_RISK", false, false)).toBe("#a855f7");
    expect(getLegendForMode("STATUS").length).toBeGreaterThanOrEqual(6);
    expect(getLegendForMode("OCCUPANCY_HEATMAP").length).toBe(6);
    expect(getLegendForMode("EXPIRY_RISK").length).toBe(6);
  });
});

