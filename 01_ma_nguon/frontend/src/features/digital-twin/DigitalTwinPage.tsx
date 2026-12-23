import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  BarChart2,
  Camera,
  Grid,
  History,
  Layers,
  PanelLeft,
  PanelRight,
  Pause,
  Play,
  RefreshCw,
  Route,
  Search,
  SkipForward,
  SlidersHorizontal,
  Sparkles,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { apiRequest } from "@/services/api/httpClient";
import { FEATURE_FLAGS } from "@/config/featureFlags";
import { useTheme } from "@/context/ThemeContext";
import { useToast } from "@/context/ToastContext";
import { useWarehouseWebSocket } from "@/hooks/useWarehouseWebSocket";
import { ErrorBoundary } from "@/components/ui/ErrorBoundary";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ErrorState, LoadingState } from "@/components/ui/StateViews";
import { formatDateTimeVN, formatDateVN, formatQty } from "@/utils/formatters";
import { getLegendForMode } from "./colorUtils";
import { WarehouseCanvas, type CameraTarget } from "./components/WarehouseCanvas";
import type {
  ActiveFlowOverlay,
  SelectedEntity,
  SelectedEntityRef,
  TwinBin,
  TwinPickingPathData,
  TwinPlaybackResponse,
  TwinSceneData,
  TwinSimulationResult,
  TwinUtilizationData,
  VisualizationMode,
} from "./types";

interface WhSummary {
  id: string;
  code: string;
  name: string;
}

interface OutboundSummary {
  id: string;
  order_code: string;
  warehouse_id: string;
  status: string;
}

const ALL_HEATMAP_MODES: Array<{ id: VisualizationMode; label: string; core?: boolean }> = [
  { id: "STATUS", label: "Trạng thái Lô" },
  { id: "OCCUPANCY_HEATMAP", label: "Mức lấp đầy (%)", core: true },
  { id: "EXPIRY_RISK", label: "HSD sắp hết", core: true },
  { id: "PICK_VELOCITY", label: "Tần suất Pick 30d", core: true },
  { id: "AGING_DEAD_STOCK", label: "Tuổi tồn & Dead" },
  { id: "RACK_STRUCTURAL_LOAD", label: "Tải trọng Kệ (%)" },
];

export const DigitalTwinPage: React.FC = () => {
  const { theme } = useTheme();
  const { toast } = useToast();
  const playbackEnabled = FEATURE_FLAGS.FEATURE_TWIN_PLAYBACK;
  const whatIfEnabled = FEATURE_FLAGS.FEATURE_TWIN_WHATIF;
  const fullHeatmapsEnabled =
    FEATURE_FLAGS.FEATURE_TWIN_WHATIF &&
    FEATURE_FLAGS.FEATURE_OPT_ADVANCED &&
    FEATURE_FLAGS.FEATURE_INTELLIGENCE;
  const visibleHeatmapModes = useMemo(
    () => (fullHeatmapsEnabled ? ALL_HEATMAP_MODES : ALL_HEATMAP_MODES.filter((m) => m.core)),
    [fullHeatmapsEnabled],
  );

  const [warehouseId, setWarehouseId] = useState<string>("");
  const [activeZoneCode, setActiveZoneCode] = useState<string>("");
  const [mode, setMode] = useState<VisualizationMode>(fullHeatmapsEnabled ? "STATUS" : "OCCUPANCY_HEATMAP");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedRef, setSelectedRef] = useState<SelectedEntityRef>(null);
  const [cameraTarget, setCameraTarget] = useState<CameraTarget | null>(null);
  const [force2D, setForce2D] = useState<boolean>(false);

  // Real DB overlays (zero mock/synthetic data)
  const [selectedOutboundId, setSelectedOutboundId] = useState<string>("");
  const [activePickingPath, setActivePickingPath] = useState<TwinPickingPathData | null>(null);
  const [whatIfResult, setWhatIfResult] = useState<TwinSimulationResult | null>(null);
  const [playbackIdx, setPlaybackIdx] = useState<number>(-1);
  const [playbackAutoPlay, setPlaybackAutoPlay] = useState<boolean>(false);
  const [activeFlow, setActiveFlow] = useState<ActiveFlowOverlay | null>(null);
  const [overlayPlaying, setOverlayPlaying] = useState<boolean>(true);

  const [leftTab, setLeftTab] = useState<"LAYERS" | "ROUTING" | "PLAYBACK" | "SIMULATE" | "UTILIZATION">("LAYERS");
  const [leftPanelOpen, setLeftPanelOpen] = useState<boolean>(true);
  const [rightPanelOpen, setRightPanelOpen] = useState<boolean>(false);

  const whQ = useQuery({
    queryKey: ["warehouses"],
    queryFn: async () => (await apiRequest<WhSummary[]>("/warehouses")).data,
  });

  useEffect(() => {
    if (!warehouseId && whQ.data && whQ.data.length > 0) {
      setWarehouseId(whQ.data[0].id);
    }
  }, [whQ.data, warehouseId]);

  // Reset overlays when switching warehouses
  useEffect(() => {
    setActiveZoneCode("");
    setSelectedRef(null);
    setActivePickingPath(null);
    setWhatIfResult(null);
    setActiveFlow(null);
    setPlaybackIdx(-1);
    setPlaybackAutoPlay(false);
    setSelectedOutboundId("");
  }, [warehouseId]);

  const sceneQ = useQuery({
    queryKey: ["digital-twin-scene", warehouseId],
    queryFn: async () =>
      (await apiRequest<TwinSceneData>(`/digital-twin/warehouses/${warehouseId}/scene`)).data,
    enabled: Boolean(warehouseId),
  });

  const utilQ = useQuery({
    queryKey: ["digital-twin-utilization", warehouseId],
    queryFn: async () =>
      (await apiRequest<TwinUtilizationData>(`/digital-twin/warehouses/${warehouseId}/utilization`)).data,
    enabled: Boolean(warehouseId),
  });

  const playbackQ = useQuery({
    queryKey: ["digital-twin-playback", warehouseId],
    queryFn: async () =>
      (await apiRequest<TwinPlaybackResponse>(`/digital-twin/warehouses/${warehouseId}/playback?limit=120`)).data,
    enabled: playbackEnabled && Boolean(warehouseId),
  });

  const outboundsQ = useQuery({
    queryKey: ["twin-outbounds", warehouseId],
    queryFn: async () => (await apiRequest<OutboundSummary[]>("/outbound-orders?page=1&page_size=50")).data,
    enabled: Boolean(warehouseId),
  });

  const ws = useWarehouseWebSocket(warehouseId || undefined);
  const scene = sceneQ.data;

  // Reactive Inspector derivation from live scene (never stale after WS update!)
  const selected: SelectedEntity = useMemo(() => {
    if (!scene || !selectedRef) return null;
    if (selectedRef.kind === "BIN") {
      const bin = scene.bins.find((b) => b.id === selectedRef.id);
      return bin ? { kind: "BIN", data: bin } : null;
    }
    if (selectedRef.kind === "ZONE") {
      const zone = scene.zones.find((z) => z.id === selectedRef.id);
      return zone ? { kind: "ZONE", data: zone } : null;
    }
    for (const z of scene.zones) {
      const rk = z.racks.find((r) => r.id === selectedRef.id);
      if (rk) return { kind: "RACK", data: rk, zoneCode: z.code };
    }
    return null;
  }, [scene, selectedRef]);

  const warehouseOutbounds = useMemo(
    () => (outboundsQ.data ?? []).filter((o) => o.warehouse_id === warehouseId),
    [outboundsQ.data, warehouseId]
  );

  // Real Aisle-Aware Picking Path query/action
  const loadPickingPathMut = useMutation({
    mutationFn: async (outboundId: string) =>
      (await apiRequest<TwinPickingPathData>(`/digital-twin/warehouses/${warehouseId}/picking-path/${outboundId}`))
        .data,
    onSuccess: (data) => {
      setActivePickingPath(data);
      setWhatIfResult(null);
      setActiveFlow(null);
      setOverlayPlaying(true);
      if (data.stops_count === 0) {
        toast("warning", `Phiếu xuất ${data.outbound_order_code} chưa có PickTask để vẽ lộ trình.`);
      } else {
        toast(
          "success",
          `Lộ trình ${data.outbound_order_code}: ${data.stops_count} điểm lấy · Tiết kiệm ${data.distance_saved_m}m (${data.distance_saved_pct}%).`
        );
      }
    },
    onError: (err) => toast("error", err instanceof Error ? err.message : "Không tải được lộ trình pick"),
  });

  // Real Deterministic Read-Only What-If Simulation
  const simulateMut = useMutation({
    mutationFn: async (scenarioType: "SLOTTING_PREVIEW" | "REBALANCE_PREVIEW" | "INBOUND_WAVE_FIT") =>
      (
        await apiRequest<TwinSimulationResult>(`/digital-twin/warehouses/${warehouseId}/simulate`, {
          method: "POST",
          body: JSON.stringify({ scenario_type: scenarioType, params: { max_moves: 10 } }),
        })
      ).data,
    onSuccess: (res) => {
      setWhatIfResult(res);
      setActivePickingPath(null);
      setActiveFlow(null);
      toast("success", `Mô phỏng ${res.scenario_type} (chỉ đọc): ${res.vectors.length} luồng đề xuất.`);
    },
    onError: (err) => toast("error", err instanceof Error ? err.message : "Lỗi chạy mô phỏng What-If"),
  });

  // Real DB Chronological Playback Step
  const playbackEvents = playbackQ.data?.events ?? [];

  const applyPlaybackIndex = (idx: number) => {
    if (idx < 0 || idx >= playbackEvents.length) return;
    setPlaybackIdx(idx);
    const ev = playbackEvents[idx];
    const isOut = ["DISPATCHED", "PICKED", "RESERVED", "RETURNED"].includes(ev.event_type);
    const isTrf = ["TRANSFER_OUT", "TRANSFER_IN", "PUTAWAY"].includes(ev.event_type);
    setActivePickingPath(null);
    setWhatIfResult(null);
    setActiveFlow({
      kind: isOut ? "OUTBOUND" : isTrf ? "TRANSFER" : "INBOUND",
      label: `#${ev.sequence_no} ${ev.event_type} · ${ev.sku} (${ev.batch_code})`,
      from: ev.from_pos,
      to: ev.to_pos,
      beforeSummary: `${ev.from_bin_code} → ${ev.to_bin_code} · ${formatDateTimeVN(ev.occurred_at)}`,
      afterSummary: `SL biến động: ${formatQty(ev.quantity_delta)} (${ev.reference_type})`,
    });
    setOverlayPlaying(true);
    const focusBinId = ev.to_bin_id || ev.from_bin_id;
    const targetBin = focusBinId ? scene?.bins.find((b) => b.id === focusBinId) : undefined;
    if (targetBin) {
      setSelectedRef({ kind: "BIN", id: targetBin.id });
    }
  };

  useEffect(() => {
    if (!playbackAutoPlay || playbackEvents.length === 0) return;
    const timer = window.setInterval(() => {
      setPlaybackIdx((prev) => {
        const next = (prev + 1) % playbackEvents.length;
        const ev = playbackEvents[next];
        if (ev) {
          const isOut = ["DISPATCHED", "PICKED", "RESERVED", "RETURNED"].includes(ev.event_type);
          const isTrf = ["TRANSFER_OUT", "TRANSFER_IN", "PUTAWAY"].includes(ev.event_type);
          setActiveFlow({
            kind: isOut ? "OUTBOUND" : isTrf ? "TRANSFER" : "INBOUND",
            label: `#${ev.sequence_no} ${ev.event_type} · ${ev.sku} (${ev.batch_code})`,
            from: ev.from_pos,
            to: ev.to_pos,
            beforeSummary: `${ev.from_bin_code} → ${ev.to_bin_code} · ${formatDateTimeVN(ev.occurred_at)}`,
            afterSummary: `SL biến động: ${formatQty(ev.quantity_delta)} (${ev.reference_type})`,
          });
        }
        return next;
      });
    }, 2400);
    return () => window.clearInterval(timer);
  }, [playbackAutoPlay, playbackEvents]);

  const matchedBins = useMemo(() => {
    if (!scene || !searchQuery.trim()) return [];
    const q = searchQuery.trim().toLowerCase();
    return scene.bins.filter(
      (b) =>
        b.code.toLowerCase().includes(q) ||
        b.batches.some(
          (bat) =>
            bat.batch_code.toLowerCase().includes(q) ||
            bat.sku.toLowerCase().includes(q) ||
            bat.product_name.toLowerCase().includes(q)
        )
    );
  }, [scene, searchQuery]);

  const highlightedBinIds = useMemo(() => {
    const ids = new Set(matchedBins.map((b) => b.id));
    if (activePickingPath) {
      activePickingPath.ordered_stops.forEach((s) => ids.add(s.bin_id));
    }
    return ids;
  }, [matchedBins, activePickingPath]);

  const sceneStats = useMemo(() => {
    if (!scene) return { totalBins: 0, occupiedBins: 0, occupancyRatio: 0 };
    const totalBins = scene.bins.length;
    const occupiedBins = scene.bins.filter((b) => Number(b.total_qty) > 0).length;
    return {
      totalBins,
      occupiedBins,
      occupancyRatio: totalBins > 0 ? Math.round((occupiedBins / totalBins) * 100) : 0,
    };
  }, [scene]);

  const focusOnBin = (bin: TwinBin) => {
    setSelectedRef({ kind: "BIN", id: bin.id });
    setRightPanelOpen(true);
    setCameraTarget({
      position: [bin.pos_x + 7, bin.pos_y + 5.5, bin.pos_z + 7],
      lookAt: [bin.pos_x, bin.pos_y, bin.pos_z],
      nonce: Date.now(),
    });
  };

  const setCameraPreset = (preset: "OVERVIEW" | "TOP" | "INBOUND" | "OUTBOUND") => {
    if (!scene) return;
    const fw = Number(scene.warehouse.floor_width_m);
    const fd = Number(scene.warehouse.floor_depth_m);
    const inX = Number(scene.warehouse.inbound_dock_x);
    const inZ = Number(scene.warehouse.inbound_dock_z);
    const outX = Number(scene.warehouse.outbound_dock_x);
    const outZ = Number(scene.warehouse.outbound_dock_z);
    if (preset === "OVERVIEW") {
      setCameraTarget({ position: [fw * 0.9, 32, fd * 1.2], lookAt: [fw / 2, 2, fd / 2], nonce: Date.now() });
    } else if (preset === "TOP") {
      setCameraTarget({ position: [fw / 2, 62, fd / 2 + 0.1], lookAt: [fw / 2, 0, fd / 2], nonce: Date.now() });
    } else if (preset === "INBOUND") {
      setCameraTarget({ position: [inX + 12, 12, inZ + 14], lookAt: [inX, 1, inZ], nonce: Date.now() });
    } else {
      setCameraTarget({ position: [outX - 12, 12, outZ + 14], lookAt: [outX, 1, outZ], nonce: Date.now() });
    }
  };

  const legend = getLegendForMode(mode);

  return (
    <div className="relative h-full min-h-[600px] w-full overflow-hidden rounded-xl border border-slate-200/90 bg-slate-100 shadow-card dark:border-slate-800 dark:bg-slate-950">
      {/* FULL-BLEED 3D / 2D CANVAS VIEWPORT */}
      <div className="absolute inset-0">
        {sceneQ.isLoading && (
          <div className="flex h-full items-center justify-center">
            <LoadingState message="Đang dựng mô hình Bản sao số 3D từ PostgreSQL..." />
          </div>
        )}
        {sceneQ.error && (
          <div className="flex h-full items-center justify-center p-6">
            <ErrorState
              message={sceneQ.error instanceof Error ? sceneQ.error.message : "Lỗi tải cảnh 3D"}
              onRetry={() => void sceneQ.refetch()}
            />
          </div>
        )}
        {scene && (
          <ErrorBoundary title="Không thể khởi tạo WebGL 3D — Vui lòng chuyển sang chế độ lưới 2D">
            <WarehouseCanvas
              scene={scene}
              activeZoneCode={activeZoneCode}
              mode={mode}
              highlightedBinIds={highlightedBinIds}
              selected={selected}
              cameraTarget={cameraTarget}
              simulationFlow={activeFlow}
              pickingPath={activePickingPath}
              whatIfVectors={whatIfResult?.vectors ?? []}
              simulationPlaying={overlayPlaying}
              isDark={theme === "dark"}
              force2D={force2D}
              onSelectBin={(b) => {
                setSelectedRef({ kind: "BIN", id: b.id });
                setRightPanelOpen(true);
              }}
              onSelectZone={(z) => {
                setSelectedRef({ kind: "ZONE", id: z.id });
                setRightPanelOpen(true);
              }}
              onSelectRack={(r, zoneCode) => {
                setSelectedRef({ kind: "RACK", id: r.id, zoneCode });
                setRightPanelOpen(true);
              }}
              onClearSelection={() => setSelectedRef(null)}
            />
          </ErrorBoundary>
        )}
      </div>

      {/* FLOATING TOP COMMAND BAR */}
      <div className="pointer-events-none absolute inset-x-3 top-3 z-20 flex flex-wrap items-center justify-between gap-2">
        <div className="pointer-events-auto flex flex-wrap items-center gap-2 rounded-xl border border-slate-200/80 bg-white/92 px-2.5 py-1.5 shadow-lg backdrop-blur-md dark:border-slate-700/80 dark:bg-slate-900/90">
          <button
            type="button"
            onClick={() => setLeftPanelOpen((v) => !v)}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            title="Ẩn/hiện bảng điều khiển"
          >
            <PanelLeft className="h-4 w-4" />
          </button>

          <select
            aria-label="Chọn nhà kho"
            value={warehouseId}
            onChange={(e) => setWarehouseId(e.target.value)}
            className="h-8 rounded-lg border border-slate-300 bg-white px-2.5 text-xs font-semibold text-slate-800 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
          >
            {(whQ.data ?? []).map((w) => (
              <option key={w.id} value={w.id}>
                {w.code} — {w.name}
              </option>
            ))}
          </select>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (matchedBins.length > 0) focusOnBin(matchedBins[0]);
            }}
            className="relative"
          >
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Tìm SKU, Mã Lô, Bin..."
              className="h-8 w-44 rounded-lg border border-slate-300 bg-white pl-8 pr-2 text-xs text-slate-800 focus:border-brand-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
            />
          </form>

          <button
            type="button"
            onClick={() => setForce2D((v) => !v)}
            className={`inline-flex h-8 items-center gap-1 rounded-lg px-2.5 text-xs font-medium transition ${
              force2D
                ? "bg-amber-600 text-white"
                : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
            }`}
            title="Chuyển đổi 3D WebGL / Lưới 2D"
          >
            <Grid className="h-3.5 w-3.5" />
            {force2D ? "2D Grid" : "3D"}
          </button>
        </div>

        <div className="pointer-events-auto flex items-center gap-2 rounded-xl border border-slate-200/80 bg-white/92 px-3 py-1.5 text-xs shadow-lg backdrop-blur-md dark:border-slate-700/80 dark:bg-slate-900/90">
          <span className="font-medium text-slate-600 dark:text-slate-300">
            {sceneStats.occupiedBins}/{sceneStats.totalBins} Bins ({sceneStats.occupancyRatio}%)
          </span>
          <span className="h-3 w-px bg-slate-300 dark:bg-slate-700" />
          <span
            className={`inline-flex items-center gap-1 font-medium ${
              ws.status === "connected" ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600"
            }`}
          >
            {ws.status === "connected" ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
            WS #{scene?.sequence ?? 0}
          </span>
          <button
            type="button"
            onClick={() => {
              void sceneQ.refetch();
              void utilQ.refetch();
              void playbackQ.refetch();
            }}
            className="flex h-7 w-7 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            title="Làm mới cảnh"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setRightPanelOpen((v) => !v)}
            className="flex h-7 w-7 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            title="Mở bảng chi tiết Inspector"
          >
            <PanelRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* LEFT FLOATING COMMAND DRAWER */}
      {leftPanelOpen && (
        <div className="absolute bottom-3 left-3 top-16 z-20 flex w-80 flex-col overflow-hidden rounded-xl border border-slate-200/85 bg-white/94 shadow-xl backdrop-blur-md dark:border-slate-700/85 dark:bg-slate-900/92">
          {/* Sub-tabs */}
          {(() => {
            const subTabs = [
              { id: "LAYERS" as const, icon: Layers, label: "Heatmap", show: true },
              { id: "ROUTING" as const, icon: Route, label: "Lộ trình", show: true },
              { id: "PLAYBACK" as const, icon: History, label: "Playback", show: playbackEnabled },
              { id: "SIMULATE" as const, icon: Sparkles, label: "What-If", show: whatIfEnabled },
              { id: "UTILIZATION" as const, icon: BarChart2, label: "Tải/Space", show: true },
            ].filter((t) => t.show);
            const gridColsClass =
              subTabs.length === 3
                ? "grid-cols-3"
                : subTabs.length === 4
                  ? "grid-cols-4"
                  : "grid-cols-5";
            return (
              <div
                className={`grid ${gridColsClass} border-b border-slate-200 bg-slate-50/80 p-1 text-[10px] font-semibold dark:border-slate-800 dark:bg-slate-950/60`}
              >
                {subTabs.map((t) => {
                  const Icon = t.icon;
                  const active = leftTab === t.id;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setLeftTab(t.id)}
                      className={`flex flex-col items-center gap-0.5 rounded-lg py-1.5 transition ${
                        active
                          ? "bg-brand-600 text-white shadow-xs"
                          : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" />
                      <span>{t.label}</span>
                    </button>
                  );
                })}
              </div>
            );
          })()}

          <div className="flex-1 space-y-4 overflow-y-auto p-3 text-xs">
            {/* TAB 1: HEATMAPS, ZONES & CAMERA */}
            {leftTab === "LAYERS" && (
              <>
                <div>
                  <h4 className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-700 dark:text-slate-200">
                    <SlidersHorizontal className="h-3.5 w-3.5 text-brand-500" />
                    {visibleHeatmapModes.length} Chế độ Heatmap 3D
                  </h4>
                  <div className="grid grid-cols-2 gap-1.5">
                    {visibleHeatmapModes.map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setMode(m.id)}
                        className={`rounded-lg border px-2 py-1.5 text-left text-[11px] font-medium transition ${
                          mode === m.id
                            ? "border-brand-500 bg-brand-600 text-white"
                            : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                        }`}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <h4 className="mb-1.5 font-semibold text-slate-700 dark:text-slate-200">Lọc theo Khu vực (Zone)</h4>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => setActiveZoneCode("")}
                      className={`rounded-md px-2 py-1 text-[11px] font-medium ${
                        !activeZoneCode
                          ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900"
                          : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                      }`}
                    >
                      Tất cả
                    </button>
                    {(scene?.zones ?? []).map((z) => (
                      <button
                        key={z.id}
                        type="button"
                        onClick={() => setActiveZoneCode(z.code === activeZoneCode ? "" : z.code)}
                        className={`flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium ${
                          activeZoneCode === z.code
                            ? "bg-brand-600 text-white"
                            : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
                        }`}
                      >
                        <span className="h-2 w-2 rounded-full" style={{ backgroundColor: z.color_hex }} />
                        {z.code}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <h4 className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-700 dark:text-slate-200">
                    <Camera className="h-3.5 w-3.5 text-brand-500" />
                    Góc nhìn Camera
                  </h4>
                  <div className="grid grid-cols-2 gap-1.5">
                    {(["OVERVIEW", "TOP", "INBOUND", "OUTBOUND"] as const).map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        onClick={() => setCameraPreset(preset)}
                        className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                      >
                        {preset === "OVERVIEW"
                          ? "Toàn cảnh"
                          : preset === "TOP"
                          ? "Chiếu bằng"
                          : preset === "INBOUND"
                          ? "Cổng Nhập"
                          : "Cổng Xuất"}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="border-t border-slate-200 pt-2.5 dark:border-slate-800">
                  <h4 className="mb-1.5 font-semibold text-slate-700 dark:text-slate-200">Chú giải màu sắc</h4>
                  <div className="space-y-1">
                    {legend.map((it) => (
                      <div key={it.label} className="flex items-center gap-2 text-[11px] text-slate-600 dark:text-slate-300">
                        <span className="h-3 w-3 shrink-0 rounded-xs" style={{ backgroundColor: it.color }} />
                        <span>{it.label}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}

            {/* TAB 2: REAL AISLE-AWARE 3D PICKING PATH */}
            {leftTab === "ROUTING" && (
              <div className="space-y-3">
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Tính toán đường đi lấy hàng 3D né hoàn toàn các dãy kệ từ PickTasks thực tế của Phiếu Xuất.
                </p>
                <div className="space-y-2">
                  <select
                    aria-label="Chọn phiếu xuất kho"
                    value={selectedOutboundId}
                    onChange={(e) => setSelectedOutboundId(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
                  >
                    <option value="">-- Chọn Phiếu xuất kho --</option>
                    {warehouseOutbounds.map((oo) => (
                      <option key={oo.id} value={oo.id}>
                        {oo.order_code} ({oo.status})
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={!selectedOutboundId || loadPickingPathMut.isPending}
                    onClick={() => selectedOutboundId && loadPickingPathMut.mutate(selectedOutboundId)}
                    className="w-full rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white hover:bg-cyan-700 disabled:opacity-50"
                  >
                    {loadPickingPathMut.isPending ? "Đang tính đồ thị lối đi..." : "Hiển thị Lộ trình Pick 3D"}
                  </button>
                </div>

                {activePickingPath && (
                  <div className="space-y-2 rounded-lg border border-cyan-200 bg-cyan-50/70 p-2.5 dark:border-cyan-900 dark:bg-cyan-950/30">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-cyan-800 dark:text-cyan-200">
                        {activePickingPath.outbound_order_code}
                      </span>
                      <button
                        type="button"
                        onClick={() => setActivePickingPath(null)}
                        className="text-[10px] text-slate-500 hover:underline"
                      >
                        Xóa lớp
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                      <div className="rounded bg-white/80 p-1.5 dark:bg-slate-900/60">
                        <div className="text-slate-500">Chưa tối ưu</div>
                        <div className="font-bold">{activePickingPath.naive_distance_m} m</div>
                      </div>
                      <div className="rounded bg-white/80 p-1.5 dark:bg-slate-900/60">
                        <div className="text-slate-500">Tối ưu lối đi</div>
                        <div className="font-bold text-emerald-600">{activePickingPath.optimized_distance_m} m</div>
                      </div>
                    </div>
                    <div className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                      Tiết kiệm {activePickingPath.distance_saved_m} m ({activePickingPath.distance_saved_pct}%) ·{" "}
                      {activePickingPath.stops_count} điểm lấy
                    </div>
                    <div className="max-h-48 space-y-1 overflow-y-auto pt-1">
                      {activePickingPath.ordered_stops.map((st) => (
                        <div
                          key={st.pick_task_id}
                          className="flex items-center justify-between rounded bg-white/80 px-2 py-1 text-[11px] dark:bg-slate-900/60"
                        >
                          <span className="font-semibold text-cyan-700 dark:text-cyan-300">
                            #{st.sequence_order} {st.bin_code}
                          </span>
                          <span className="text-slate-600 dark:text-slate-300">
                            {st.sku} × {formatQty(st.qty_to_pick)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* TAB 3: REAL DB TRANSACTION PLAYBACK */}
            {leftTab === "PLAYBACK" && (
              <div className="space-y-3">
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Phát lại lịch sử biến động thực từ PostgreSQL (`batch_events`) theo tọa độ 3D nguồn → đích.
                </p>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={playbackEvents.length === 0}
                    onClick={() => setPlaybackAutoPlay((v) => !v)}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-brand-600 px-2.5 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
                  >
                    {playbackAutoPlay ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                    {playbackAutoPlay ? "Tạm dừng" : "Tự động phát"}
                  </button>
                  <button
                    type="button"
                    disabled={playbackEvents.length === 0}
                    onClick={() => applyPlaybackIndex((playbackIdx + 1) % Math.max(1, playbackEvents.length))}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium dark:border-slate-700 dark:bg-slate-800"
                  >
                    <SkipForward className="h-3.5 w-3.5" />
                    Bước
                  </button>
                </div>

                {playbackEvents.length > 0 && (
                  <div className="space-y-1">
                    <div className="flex justify-between text-[10px] text-slate-500">
                      <span>Sự kiện {Math.max(0, playbackIdx + 1)}/{playbackEvents.length}</span>
                      <span>Kho {playbackQ.data?.warehouse_code}</span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={Math.max(0, playbackEvents.length - 1)}
                      value={Math.max(0, playbackIdx)}
                      onChange={(e) => applyPlaybackIndex(Number(e.target.value))}
                      className="w-full accent-brand-600"
                    />
                  </div>
                )}

                <div className="max-h-64 space-y-1 overflow-y-auto">
                  {playbackEvents.slice(0, 40).map((ev, idx) => (
                    <button
                      key={ev.id}
                      type="button"
                      onClick={() => applyPlaybackIndex(idx)}
                      className={`w-full rounded-lg border px-2 py-1.5 text-left text-[11px] transition ${
                        idx === playbackIdx
                          ? "border-brand-500 bg-brand-50 dark:bg-brand-950/40"
                          : "border-slate-200 bg-white hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900"
                      }`}
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <span>#{ev.sequence_no} {ev.event_type}</span>
                        <span className="text-brand-600">{formatQty(ev.quantity_delta)}</span>
                      </div>
                      <div className="truncate text-[10px] text-slate-500">
                        {ev.sku} · {ev.from_bin_code} → {ev.to_bin_code}
                      </div>
                    </button>
                  ))}
                  {playbackEvents.length === 0 && (
                    <div className="rounded-lg border border-dashed border-slate-300 p-3 text-center text-[11px] text-slate-500">
                      Chưa có sự kiện lịch sử nào cho kho này.
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* TAB 4: DETERMINISTIC READ-ONLY WHAT-IF SIMULATION */}
            {leftTab === "SIMULATE" && (
              <div className="space-y-3">
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Mô phỏng What-If <strong>chỉ đọc (0 thay đổi tồn kho)</strong> trực tiếp trên cảnh 3D.
                </p>
                <div className="space-y-1.5">
                  <button
                    type="button"
                    disabled={simulateMut.isPending}
                    onClick={() => simulateMut.mutate("SLOTTING_PREVIEW")}
                    className="w-full rounded-lg border border-purple-300 bg-purple-50 px-3 py-2 text-left text-xs font-semibold text-purple-800 hover:bg-purple-100 dark:border-purple-900 dark:bg-purple-950/40 dark:text-purple-200"
                  >
                    1. Xem trước Tối ưu Slotting ABC
                  </button>
                  <button
                    type="button"
                    disabled={simulateMut.isPending}
                    onClick={() => simulateMut.mutate("REBALANCE_PREVIEW")}
                    className="w-full rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-2 text-left text-xs font-semibold text-indigo-800 hover:bg-indigo-100 dark:border-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-200"
                  >
                    2. Xem trước Cân bằng Tải trọng Kệ
                  </button>
                  <button
                    type="button"
                    disabled={simulateMut.isPending}
                    onClick={() => simulateMut.mutate("INBOUND_WAVE_FIT")}
                    className="w-full rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-left text-xs font-semibold text-emerald-800 hover:bg-emerald-100 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200"
                  >
                    3. Kiểm tra Sức chứa Đợt nhập sắp tới
                  </button>
                </div>

                {whatIfResult && (
                  <div className="space-y-2 rounded-lg border border-purple-200 bg-purple-50/70 p-2.5 dark:border-purple-900 dark:bg-purple-950/30">
                    <div className="flex items-center justify-between font-semibold text-purple-800 dark:text-purple-200">
                      <span>{whatIfResult.scenario_type}</span>
                      <button
                        type="button"
                        onClick={() => setWhatIfResult(null)}
                        className="text-[10px] text-slate-500 hover:underline"
                      >
                        Đóng
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 text-[10px]">
                      {Object.entries(whatIfResult.kpis).map(([k, v]) => (
                        <div key={k} className="rounded bg-white/80 p-1.5 dark:bg-slate-900/60">
                          <div className="truncate text-slate-500">{k}</div>
                          <div className="font-bold text-slate-800 dark:text-slate-100">{String(v)}</div>
                        </div>
                      ))}
                    </div>
                    <div className="max-h-44 space-y-1 overflow-y-auto">
                      {whatIfResult.vectors.map((v, i) => (
                        <div
                          key={`${v.sku}-${i}`}
                          className="rounded bg-white/80 p-1.5 text-[10px] dark:bg-slate-900/60"
                        >
                          <div className="font-semibold">
                            {v.sku} × {formatQty(v.quantity)}
                          </div>
                          <div className="text-slate-500">
                            {v.from_bin_code} → {v.to_bin_code}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* TAB 5: UTILIZATION ANALYTICS */}
            {leftTab === "UTILIZATION" && utilQ.data && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-2">
                  <div className="rounded-lg border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
                    <div className="text-[10px] text-slate-500">Thể tích (Volumetric)</div>
                    <div className="text-sm font-bold text-brand-600">
                      {utilQ.data.summary.volumetric_utilization_pct}%
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
                    <div className="text-[10px] text-slate-500">Trọng lượng (Weight)</div>
                    <div className="text-sm font-bold text-indigo-600">
                      {utilQ.data.summary.weight_utilization_pct}%
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
                    <div className="text-[10px] text-slate-500">Honeycombing</div>
                    <div className="text-sm font-bold text-amber-600">
                      {utilQ.data.summary.honeycombing_index_pct}%
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-900">
                    <div className="text-[10px] text-slate-500">Nhóm A Tầng chuẩn</div>
                    <div className="text-sm font-bold text-emerald-600">
                      {utilQ.data.summary.ergonomic_a_class_pct}%
                    </div>
                  </div>
                </div>

                <div>
                  <h5 className="mb-1 font-semibold text-rose-600">
                    Kệ tải cao ≥ 85% ({utilQ.data.overutilized_racks.length})
                  </h5>
                  <div className="space-y-1">
                    {utilQ.data.overutilized_racks.slice(0, 6).map((rk) => (
                      <div
                        key={rk.rack_id}
                        className="flex items-center justify-between rounded bg-rose-50 px-2 py-1 text-[11px] dark:bg-rose-950/30"
                      >
                        <span className="font-semibold">{rk.rack_code}</span>
                        <span className="font-bold text-rose-700 dark:text-rose-300">{rk.load_pct}%</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <h5 className="mb-1 font-semibold text-slate-700 dark:text-slate-200">
                    Kệ ít sử dụng ({utilQ.data.underutilized_racks.length})
                  </h5>
                  <div className="space-y-1">
                    {utilQ.data.underutilized_racks.slice(0, 6).map((rk) => (
                      <div
                        key={rk.rack_id}
                        className="flex items-center justify-between rounded bg-slate-100 px-2 py-1 text-[11px] dark:bg-slate-800"
                      >
                        <span>{rk.rack_code}</span>
                        <span>{rk.load_pct}% tải</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ACTIVE PLAYBACK HUD BANNER */}
      {activeFlow && (
        <div className="pointer-events-auto absolute bottom-3 left-1/2 z-20 flex -translate-x-1/2 items-center gap-3 rounded-xl border border-brand-500/40 bg-slate-900/92 px-4 py-2 text-xs text-white shadow-xl backdrop-blur-md">
          <Activity className="h-4 w-4 text-brand-400" />
          <div>
            <div className="font-semibold">{activeFlow.label}</div>
            <div className="text-[11px] text-slate-300">
              {activeFlow.beforeSummary} · {activeFlow.afterSummary}
            </div>
          </div>
          <button
            type="button"
            onClick={() => setOverlayPlaying((v) => !v)}
            className="rounded-md bg-white/15 p-1.5 hover:bg-white/25"
          >
            {overlayPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => {
              setActiveFlow(null);
              setPlaybackAutoPlay(false);
            }}
            className="rounded-md bg-white/15 p-1.5 hover:bg-white/25"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* RIGHT REACTIVE INSPECTOR DRAWER */}
      {rightPanelOpen && selected && (
        <div className="absolute bottom-3 right-3 top-16 z-20 flex w-80 flex-col overflow-hidden rounded-xl border border-slate-200/85 bg-white/95 shadow-xl backdrop-blur-md dark:border-slate-700/85 dark:bg-slate-900/94">
          <div className="flex items-center justify-between border-b border-slate-200 px-3.5 py-2.5 dark:border-slate-800">
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wider text-brand-600">
                {selected.kind === "BIN"
                  ? "Chi tiết Vị trí (Bin)"
                  : selected.kind === "RACK"
                  ? "Chi tiết Dãy kệ (Rack)"
                  : "Chi tiết Khu vực (Zone)"}
              </div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">{selected.data.code}</h3>
            </div>
            <button
              type="button"
              onClick={() => setRightPanelOpen(false)}
              className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-3.5 text-xs">
            {selected.kind === "BIN" && (
              <>
                <div className="flex items-center justify-between">
                  <StatusBadge value={selected.data.visual_state} />
                  <span className="font-semibold text-slate-700 dark:text-slate-200">
                    Lấp đầy {selected.data.occupancy_pct}%
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2 rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/70">
                  <div>
                    <div className="text-[10px] text-slate-500">Zone / Rack</div>
                    <div className="font-semibold">
                      {selected.data.zone_code} / {selected.data.rack_code}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Tầng / Pick 30d</div>
                    <div className="font-semibold">
                      L{selected.data.level_number} · {selected.data.pick_count_30d ?? 0} picks
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Thể tích / Tải trọng</div>
                    <div className="font-semibold">
                      {selected.data.volumetric_pct ?? 0}% / {selected.data.weight_pct ?? 0}%
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Tuổi tồn tối đa</div>
                    <div className="font-semibold">{selected.data.max_age_days ?? 0} ngày</div>
                  </div>
                </div>

                <div>
                  <h4 className="mb-1.5 font-semibold text-slate-700 dark:text-slate-200">
                    Lô hàng trong Bin ({selected.data.batches.length})
                  </h4>
                  <div className="space-y-2">
                    {selected.data.batches.map((b) => (
                      <div
                        key={b.batch_id}
                        className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-700"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-bold text-slate-800 dark:text-slate-100">{b.batch_code}</span>
                          <StatusBadge value={b.status} />
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {b.sku} — {b.product_name}
                        </div>
                        <div className="mt-1.5 flex justify-between text-[11px]">
                          <span>Tồn: {formatQty(b.qty_on_hand)}</span>
                          <span className="text-emerald-600">Khả dụng: {formatQty(b.qty_available)}</span>
                        </div>
                        {b.expiry_date && (
                          <div className="mt-0.5 text-[10px] text-slate-400">
                            HSD: {formatDateVN(b.expiry_date)}
                          </div>
                        )}
                        <Link
                          to={`/traceability?code=${encodeURIComponent(b.batch_code)}`}
                          className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-medium text-brand-600 hover:underline"
                        >
                          Truy xuất phả hệ <ArrowRight className="h-3 w-3" />
                        </Link>
                      </div>
                    ))}
                    {selected.data.batches.length === 0 && (
                      <div className="rounded-lg border border-dashed border-slate-300 p-3 text-center text-slate-500">
                        Vị trí đang trống.
                      </div>
                    )}
                  </div>
                </div>
              </>
            )}

            {selected.kind === "RACK" && (
              <div className="space-y-2">
                <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/70">
                  <div>Zone: <strong>{selected.zoneCode}</strong> · Lối đi: <strong>{selected.data.aisle_code}</strong></div>
                  <div className="mt-1">
                    Tải hiện tại:{" "}
                    <strong>
                      {selected.data.current_load_kg ?? 0} / {selected.data.max_load_kg} kg ({selected.data.load_pct ?? 0}%)
                    </strong>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    Tọa độ ({selected.data.pos_x}, {selected.data.pos_y}, {selected.data.pos_z}) · Xoay{" "}
                    {selected.data.rotation_y_deg}°
                  </div>
                </div>
              </div>
            )}

            {selected.kind === "ZONE" && (
              <div className="space-y-2">
                <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/70">
                  <div>Tên khu: <strong>{selected.data.name}</strong></div>
                  <div className="mt-1">Loại lưu trữ: <strong>{selected.data.zone_type}</strong></div>
                  <div className="mt-1">Số dãy kệ (Rack): <strong>{selected.data.racks.length}</strong></div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
