export interface TwinBatchStock {
  batch_id: string;
  batch_code: string;
  sku: string;
  product_name: string;
  status: string;
  expiry_date: string | null;
  qty_on_hand: string;
  qty_reserved: string;
  qty_quarantined: string;
  qty_available: string;
}

export interface TwinBin {
  id: string;
  code: string;
  zone_code: string;
  zone_type: string;
  rack_code: string;
  rack_rotation_y_deg?: number;
  level_number: number;
  bin_type: string;
  status: string;
  visual_state: string;
  pos_x: number;
  pos_y: number;
  pos_z: number;
  width_m: number;
  height_m: number;
  depth_m: number;
  occupancy_pct: number;
  volumetric_pct?: number;
  weight_pct?: number;
  pick_count_30d?: number;
  max_age_days?: number;
  batch_count?: number;
  mixed_status_flags?: string[];
  rack_load_pct?: number;
  total_qty: string;
  batches: TwinBatchStock[];
}

export interface TwinRack {
  id: string;
  code: string;
  aisle_code: string;
  pos_x: number;
  pos_y: number;
  pos_z: number;
  rotation_y_deg: number;
  width_m: number;
  depth_m: number;
  height_m: number;
  max_load_kg: number;
  current_load_kg?: number;
  load_pct?: number;
}

export interface TwinZone {
  id: string;
  code: string;
  name: string;
  zone_type: string;
  pos_x: number;
  pos_z: number;
  width_m: number;
  depth_m: number;
  color_hex: string;
  racks: TwinRack[];
}

export interface TwinWarehouse {
  id: string;
  code: string;
  name: string;
  floor_width_m: string;
  floor_depth_m: string;
  ceiling_height_m: string;
  inbound_dock_x: string;
  inbound_dock_z: string;
  outbound_dock_x: string;
  outbound_dock_z: string;
}

export interface TwinSceneData {
  warehouse: TwinWarehouse;
  sequence: number;
  etag?: string;
  zones: TwinZone[];
  bins: TwinBin[];
}

export type VisualizationMode =
  | "STATUS"
  | "OCCUPANCY_HEATMAP"
  | "EXPIRY_RISK"
  | "PICK_VELOCITY"
  | "AGING_DEAD_STOCK"
  | "RACK_STRUCTURAL_LOAD";

export type SelectedEntityRef =
  | { kind: "BIN"; id: string }
  | { kind: "RACK"; id: string; zoneCode: string }
  | { kind: "ZONE"; id: string }
  | null;

export type SelectedEntity =
  | { kind: "BIN"; data: TwinBin }
  | { kind: "RACK"; data: TwinRack; zoneCode: string }
  | { kind: "ZONE"; data: TwinZone }
  | null;

export interface TwinUtilizationData {
  warehouse_id: string;
  warehouse_code: string;
  summary: {
    total_bins: number;
    occupied_bins: number;
    slot_occupancy_pct: number;
    volumetric_utilization_pct: number;
    weight_utilization_pct: number;
    honeycombing_index_pct: number;
    ergonomic_a_class_pct: number;
  };
  zones: Array<{
    zone_code: string;
    zone_type: string;
    total_bins: number;
    occupied_bins: number;
    slot_occupancy_pct: number;
    volumetric_utilization_pct: number;
  }>;
  overutilized_racks: Array<{
    rack_id: string;
    rack_code: string;
    zone_code: string;
    current_load_kg: number;
    max_load_kg: number;
    load_pct: number;
    slot_occupancy_pct: number;
  }>;
  underutilized_racks: Array<{
    rack_id: string;
    rack_code: string;
    zone_code: string;
    current_load_kg: number;
    max_load_kg: number;
    load_pct: number;
    slot_occupancy_pct: number;
  }>;
}

export interface TwinPickingStop {
  pick_task_id: string;
  sequence_order: number;
  bin_id: string;
  bin_code: string;
  rack_code: string;
  aisle_code: string;
  batch_id: string;
  batch_code: string;
  sku: string;
  product_name: string;
  qty_to_pick: string;
  qty_picked: string;
  status: string;
  pos_x: number;
  pos_y: number;
  pos_z: number;
}

export interface TwinPickingPathData {
  warehouse_id: string;
  outbound_order_id: string;
  outbound_order_code: string;
  outbound_status: string;
  dock_pos: [number, number, number];
  stops_count: number;
  naive_distance_m: number;
  optimized_distance_m: number;
  distance_saved_m: number;
  distance_saved_pct: number;
  ordered_stops: TwinPickingStop[];
  polyline_3d: Array<[number, number, number]>;
}

export interface TwinPlaybackEvent {
  id: string;
  sequence_no: number;
  event_type: string;
  batch_id: string;
  batch_code: string;
  sku: string;
  product_name: string;
  quantity_delta: string;
  reference_type: string;
  from_bin_id: string | null;
  from_bin_code: string;
  from_pos: [number, number, number];
  to_bin_id: string | null;
  to_bin_code: string;
  to_pos: [number, number, number];
  occurred_at: string;
}

export interface TwinPlaybackResponse {
  warehouse_id: string;
  warehouse_code: string;
  count: number;
  has_more: boolean;
  next_cursor: number | null;
  events: TwinPlaybackEvent[];
}

export interface TwinSimulationVector {
  sku: string;
  from_bin_code: string;
  to_bin_code: string;
  from_pos: [number, number, number];
  to_pos: [number, number, number];
  quantity: string;
  rationale?: string;
}

export interface TwinSimulationResult {
  scenario_type: "SLOTTING_PREVIEW" | "REBALANCE_PREVIEW" | "INBOUND_WAVE_FIT";
  warehouse_id: string;
  read_only: boolean;
  kpis: Record<string, number | boolean>;
  vectors: TwinSimulationVector[];
  overflow_lines?: Array<{ sku: string; product_id: string; unfit_qty: string }>;
}

export interface ActiveFlowOverlay {
  kind: "INBOUND" | "OUTBOUND" | "TRANSFER";
  label: string;
  from: [number, number, number];
  to: [number, number, number];
  beforeSummary: string;
  afterSummary: string;
}
