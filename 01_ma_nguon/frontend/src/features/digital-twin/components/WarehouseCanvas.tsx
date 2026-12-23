import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type {
  ActiveFlowOverlay,
  SelectedEntity,
  TwinBin,
  TwinPickingPathData,
  TwinRack,
  TwinSceneData,
  TwinSimulationVector,
  TwinZone,
  VisualizationMode,
} from "../types";
import { getBinColorHex } from "../colorUtils";
import { WarehouseStructure3D } from "./WarehouseStructure3D";
import { InstancedBinsMesh } from "./InstancedBinsMesh";
import { SimulationOverlay3D } from "./SimulationOverlay3D";

export interface CameraTarget {
  position: [number, number, number];
  lookAt: [number, number, number];
  nonce: number;
}

const CameraRig: React.FC<{ cameraTarget: CameraTarget | null }> = ({ cameraTarget }) => {
  const controlsRef = useRef<OrbitControlsImpl>(null);
  const { camera, invalidate } = useThree();
  const animatingRef = useRef(false);
  const goalPos = useRef(new THREE.Vector3());
  const goalLook = useRef(new THREE.Vector3());

  useEffect(() => {
    if (!cameraTarget) return;
    goalPos.current.set(...cameraTarget.position);
    goalLook.current.set(...cameraTarget.lookAt);
    animatingRef.current = true;
    invalidate();
  }, [cameraTarget, invalidate]);

  useFrame(() => {
    if (!animatingRef.current || !controlsRef.current) return;
    camera.position.lerp(goalPos.current, 0.12);
    controlsRef.current.target.lerp(goalLook.current, 0.12);
    controlsRef.current.update();
    invalidate();
    if (
      camera.position.distanceTo(goalPos.current) < 0.2 &&
      controlsRef.current.target.distanceTo(goalLook.current) < 0.2
    ) {
      animatingRef.current = false;
    }
  });

  return (
    <OrbitControls
      ref={controlsRef}
      makeDefault
      enableDamping
      dampingFactor={0.08}
      maxPolarAngle={Math.PI / 2 - 0.04}
      minDistance={4}
      maxDistance={130}
      onChange={() => invalidate()}
    />
  );
};

/** Resilient 2D Zone/Rack/Bin Interactive Map Fallback (for low-end GPUs or webglcontextlost). */
export const FallbackGrid2D: React.FC<{
  scene: TwinSceneData;
  activeZoneCode: string;
  mode: VisualizationMode;
  highlightedBinIds: Set<string>;
  selectedBinId: string | null;
  onSelectBin: (bin: TwinBin) => void;
}> = ({ scene, activeZoneCode, mode, highlightedBinIds, selectedBinId, onSelectBin }) => {
  const zones = activeZoneCode ? scene.zones.filter((z) => z.code === activeZoneCode) : scene.zones;
  return (
    <div className="h-full w-full overflow-auto bg-slate-100 p-6 pt-20 dark:bg-slate-950">
      <div className="mx-auto max-w-6xl space-y-4">
        <div className="rounded-lg border border-amber-300/70 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/40 dark:text-amber-200">
          Chế độ bản đồ lưới 2D (tiết kiệm GPU / dự phòng khi không khả dụng WebGL). Nhấp vào từng ô Bin để xem chi tiết.
        </div>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {zones.map((zone) => {
            const zBins = scene.bins.filter((b) => b.zone_code === zone.code);
            return (
              <div
                key={zone.id}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900"
              >
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="h-3 w-3 rounded-full" style={{ backgroundColor: zone.color_hex }} />
                    <h4 className="text-sm font-semibold text-slate-800 dark:text-slate-100">
                      {zone.code} — {zone.name}
                    </h4>
                  </div>
                  <span className="text-xs text-slate-500">{zone.zone_type}</span>
                </div>
                <div className="grid grid-cols-6 gap-1.5 sm:grid-cols-8">
                  {zBins.map((bin) => {
                    const hex = getBinColorHex(bin, mode, highlightedBinIds.has(bin.id), bin.id === selectedBinId);
                    return (
                      <button
                        key={bin.id}
                        type="button"
                        onClick={() => onSelectBin(bin)}
                        title={`${bin.code} | ${bin.visual_state} | ${bin.occupancy_pct}%`}
                        className="flex h-8 flex-col items-center justify-center rounded border border-black/10 text-[9px] font-medium text-white shadow-xs transition hover:scale-105"
                        style={{ backgroundColor: hex }}
                      >
                        <span className="truncate px-0.5 drop-shadow-xs">{bin.code.split("-").slice(-2).join("-")}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

interface WarehouseCanvasProps {
  scene: TwinSceneData;
  activeZoneCode: string;
  mode: VisualizationMode;
  highlightedBinIds: Set<string>;
  selected: SelectedEntity;
  cameraTarget: CameraTarget | null;
  simulationFlow: ActiveFlowOverlay | null;
  pickingPath: TwinPickingPathData | null;
  whatIfVectors: TwinSimulationVector[];
  simulationPlaying: boolean;
  isDark: boolean;
  force2D?: boolean;
  onSelectBin: (bin: TwinBin) => void;
  onSelectZone: (zone: TwinZone) => void;
  onSelectRack: (rack: TwinRack, zoneCode: string) => void;
  onClearSelection: () => void;
}

export const WarehouseCanvas: React.FC<WarehouseCanvasProps> = ({
  scene,
  activeZoneCode,
  mode,
  highlightedBinIds,
  selected,
  cameraTarget,
  simulationFlow,
  pickingPath,
  whatIfVectors,
  simulationPlaying,
  isDark,
  force2D = false,
  onSelectBin,
  onSelectZone,
  onSelectRack,
  onClearSelection,
}) => {
  const [contextLost, setContextLost] = useState(false);

  const floorW = Number(scene.warehouse.floor_width_m);
  const floorD = Number(scene.warehouse.floor_depth_m);
  const shadowHalf = Math.max(floorW, floorD) * 0.65;
  const visibleBins = activeZoneCode
    ? scene.bins.filter((b) => b.zone_code === activeZoneCode)
    : scene.bins;

  if (force2D || contextLost) {
    return (
      <FallbackGrid2D
        scene={scene}
        activeZoneCode={activeZoneCode}
        mode={mode}
        highlightedBinIds={highlightedBinIds}
        selectedBinId={selected?.kind === "BIN" ? selected.data.id : null}
        onSelectBin={onSelectBin}
      />
    );
  }

  return (
    <Canvas
      shadows
      frameloop="demand"
      dpr={[1, 2]}
      camera={{ position: [floorW * 0.9, 32, floorD * 1.2], fov: 45 }}
      onPointerMissed={onClearSelection}
      onCreated={({ gl }) => {
        gl.domElement.addEventListener(
          "webglcontextlost",
          (ev) => {
            ev.preventDefault();
            setContextLost(true);
          },
          false
        );
      }}
      className="h-full w-full"
    >
      <color attach="background" args={[isDark ? "#020617" : "#f1f5f9"]} />
      <ambientLight intensity={isDark ? 0.55 : 0.75} />
      <hemisphereLight args={["#e0f2fe", isDark ? "#0f172a" : "#cbd5e1", 0.5]} />
      <directionalLight
        position={[floorW * 0.6, 45, floorD * 0.4]}
        intensity={1.1}
        castShadow
        shadow-mapSize-width={2048}
        shadow-mapSize-height={2048}
        shadow-camera-left={-shadowHalf}
        shadow-camera-right={shadowHalf}
        shadow-camera-top={shadowHalf}
        shadow-camera-bottom={-shadowHalf}
        shadow-camera-near={5}
        shadow-camera-far={120}
      />

      <CameraRig cameraTarget={cameraTarget} />

      <WarehouseStructure3D
        warehouse={scene.warehouse}
        zones={scene.zones}
        activeZoneCode={activeZoneCode}
        selected={selected}
        isDark={isDark}
        onSelectZone={onSelectZone}
        onSelectRack={onSelectRack}
      />

      <InstancedBinsMesh
        bins={visibleBins}
        mode={mode}
        highlightedBinIds={highlightedBinIds}
        selectedBinId={selected?.kind === "BIN" ? selected.data.id : null}
        onSelectBin={onSelectBin}
      />

      <SimulationOverlay3D
        flow={simulationFlow}
        pickingPath={pickingPath}
        whatIfVectors={whatIfVectors}
        playing={simulationPlaying}
      />
    </Canvas>
  );
};
