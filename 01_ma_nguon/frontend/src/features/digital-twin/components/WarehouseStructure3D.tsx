import React, { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useThree, type ThreeEvent } from "@react-three/fiber";
import { Grid, Text } from "@react-three/drei";
import type { SelectedEntity, TwinRack, TwinWarehouse, TwinZone } from "../types";

interface Props {
  warehouse: TwinWarehouse;
  zones: TwinZone[];
  activeZoneCode: string;
  selected: SelectedEntity;
  isDark: boolean;
  onSelectZone: (z: TwinZone) => void;
  onSelectRack: (r: TwinRack, zoneCode: string) => void;
}

const dummy = new THREE.Object3D();
const tmpColor = new THREE.Color();
const LEVEL_ELEVATIONS = [0.05, 1.5, 3.0, 4.5, 6.0];

/** Instanced rack frame geometry reducing 19 meshes/rack (380+ draw calls) down to 3 GPU draw calls. */
const InstancedRacksMesh: React.FC<{
  racks: Array<{ rack: TwinRack; zoneCode: string }>;
  selectedRackId: string | null;
  onSelectRack: (r: TwinRack, zoneCode: string) => void;
}> = ({ racks, selectedRackId, onSelectRack }) => {
  const postsRef = useRef<THREE.InstancedMesh>(null);
  const beamsRef = useRef<THREE.InstancedMesh>(null);
  const decksRef = useRef<THREE.InstancedMesh>(null);
  const { invalidate } = useThree();

  const postCount = racks.length * 4;
  const beamCount = racks.length * LEVEL_ELEVATIONS.length * 2;
  const deckCount = racks.length * LEVEL_ELEVATIONS.length;

  useEffect(() => {
    if (racks.length === 0) return;
    const posts = postsRef.current;
    const beams = beamsRef.current;
    const decks = decksRef.current;
    if (!posts || !beams || !decks) return;

    let pi = 0;
    let bi = 0;
    let di = 0;

    for (const { rack } of racks) {
      const w = rack.width_m;
      const d = rack.depth_m;
      const h = rack.height_m;
      const cx = rack.pos_x + w / 2 - 0.5;
      const cz = rack.pos_z;
      const rotY = (rack.rotation_y_deg * Math.PI) / 180;
      const cosR = Math.cos(rotY);
      const sinR = Math.sin(rotY);
      const isSelected = rack.id === selectedRackId;
      const overloaded = (rack.load_pct ?? 0) >= 100;

      const toWorld = (lx: number, ly: number, lz: number): [number, number, number] => [
        cx + lx * cosR + lz * sinR,
        rack.pos_y + ly,
        cz - lx * sinR + lz * cosR,
      ];

      // 4 steel uprights
      tmpColor.set(isSelected ? "#38bdf8" : overloaded ? "#dc2626" : "#475569");
      const postOffsets: Array<[number, number]> = [
        [-w / 2, -d / 2],
        [w / 2, -d / 2],
        [-w / 2, d / 2],
        [w / 2, d / 2],
      ];
      for (const [ox, oz] of postOffsets) {
        const [wx, wy, wz] = toWorld(ox, h / 2, oz);
        dummy.position.set(wx, wy, wz);
        dummy.rotation.set(0, rotY, 0);
        dummy.scale.set(0.1, h, 0.1);
        dummy.updateMatrix();
        posts.setMatrixAt(pi, dummy.matrix);
        posts.setColorAt(pi, tmpColor);
        pi += 1;
      }

      // 5 horizontal beams (front + back) & shelf decks
      tmpColor.set(isSelected ? "#7dd3fc" : overloaded ? "#ef4444" : "#f97316");
      for (const ey of LEVEL_ELEVATIONS) {
        for (const zOff of [-d / 2, d / 2]) {
          const [bx, by, bz] = toWorld(0, ey, zOff);
          dummy.position.set(bx, by, bz);
          dummy.rotation.set(0, rotY, 0);
          dummy.scale.set(w, 0.07, 0.05);
          dummy.updateMatrix();
          beams.setMatrixAt(bi, dummy.matrix);
          beams.setColorAt(bi, tmpColor);
          bi += 1;
        }
        const [dx, dy, dz] = toWorld(0, ey - 0.02, 0);
        dummy.position.set(dx, dy, dz);
        dummy.rotation.set(0, rotY, 0);
        dummy.scale.set(Math.max(0.2, w - 0.08), 0.025, Math.max(0.2, d - 0.08));
        dummy.updateMatrix();
        decks.setMatrixAt(di, dummy.matrix);
        di += 1;
      }
    }

    posts.instanceMatrix.needsUpdate = true;
    if (posts.instanceColor) posts.instanceColor.needsUpdate = true;
    beams.instanceMatrix.needsUpdate = true;
    if (beams.instanceColor) beams.instanceColor.needsUpdate = true;
    decks.instanceMatrix.needsUpdate = true;
    invalidate();
  }, [racks, selectedRackId, invalidate]);

  if (racks.length === 0) return null;

  const handlePostClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    if (typeof e.instanceId === "number") {
      const rackIdx = Math.floor(e.instanceId / 4);
      const entry = racks[rackIdx];
      if (entry) onSelectRack(entry.rack, entry.zoneCode);
    }
  };

  return (
    <group>
      <instancedMesh
        key={`posts-${postCount}`}
        ref={postsRef}
        args={[undefined, undefined, postCount]}
        castShadow
        onClick={handlePostClick}
      >
        <boxGeometry args={[1, 1, 1]} />
        <meshStandardMaterial metalness={0.6} roughness={0.35} />
      </instancedMesh>
      <instancedMesh
        key={`beams-${beamCount}`}
        ref={beamsRef}
        args={[undefined, undefined, beamCount]}
      >
        <boxGeometry args={[1, 1, 1]} />
        <meshStandardMaterial metalness={0.4} roughness={0.4} />
      </instancedMesh>
      <instancedMesh
        key={`decks-${deckCount}`}
        ref={decksRef}
        args={[undefined, undefined, deckCount]}
        receiveShadow
      >
        <boxGeometry args={[1, 1, 1]} />
        <meshStandardMaterial color="#94a3b8" transparent opacity={0.32} />
      </instancedMesh>
    </group>
  );
};

export const WarehouseStructure3D: React.FC<Props> = ({
  warehouse,
  zones,
  activeZoneCode,
  selected,
  isDark,
  onSelectZone,
  onSelectRack,
}) => {
  const floorW = Number(warehouse.floor_width_m);
  const floorD = Number(warehouse.floor_depth_m);
  const ceilH = Number(warehouse.ceiling_height_m);
  const inX = Number(warehouse.inbound_dock_x);
  const inZ = Number(warehouse.inbound_dock_z);
  const outX = Number(warehouse.outbound_dock_x);
  const outZ = Number(warehouse.outbound_dock_z);

  const visibleZones = useMemo(
    () => (activeZoneCode ? zones.filter((z) => z.code === activeZoneCode) : zones),
    [zones, activeZoneCode]
  );

  const visibleRacks = useMemo(
    () =>
      visibleZones.flatMap((z) => z.racks.map((r) => ({ rack: r, zoneCode: z.code }))),
    [visibleZones]
  );

  return (
    <group>
      {/* Main Concrete Warehouse Floor */}
      <mesh
        rotation={[-Math.PI / 2, 0, 0]}
        position={[floorW / 2, -0.02, floorD / 2]}
        receiveShadow
      >
        <planeGeometry args={[floorW + 4, floorD + 4]} />
        <meshStandardMaterial color={isDark ? "#0f172a" : "#e2e8f0"} roughness={0.9} />
      </mesh>

      <Grid
        position={[floorW / 2, 0.005, floorD / 2]}
        args={[floorW, floorD]}
        cellSize={2}
        cellThickness={0.5}
        cellColor={isDark ? "#1e293b" : "#cbd5e1"}
        sectionSize={10}
        sectionThickness={1}
        sectionColor={isDark ? "#334155" : "#94a3b8"}
        fadeDistance={120}
      />

      {/* Semi-transparent Architectural Perimeter Walls */}
      <mesh position={[floorW / 2, ceilH / 2, -0.2]}>
        <boxGeometry args={[floorW, ceilH, 0.25]} />
        <meshStandardMaterial color={isDark ? "#1e293b" : "#cbd5e1"} transparent opacity={0.22} />
      </mesh>
      <mesh position={[-0.2, ceilH / 2, floorD / 2]}>
        <boxGeometry args={[0.25, ceilH, floorD]} />
        <meshStandardMaterial color={isDark ? "#1e293b" : "#cbd5e1"} transparent opacity={0.18} />
      </mesh>
      <mesh position={[floorW + 0.2, ceilH / 2, floorD / 2]}>
        <boxGeometry args={[0.25, ceilH, floorD]} />
        <meshStandardMaterial color={isDark ? "#1e293b" : "#cbd5e1"} transparent opacity={0.18} />
      </mesh>

      {/* Main Safety Aisle Strip along Docks */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[floorW / 2, 0.01, 4.5]}>
        <planeGeometry args={[floorW - 4, 2.2]} />
        <meshStandardMaterial color="#f59e0b" transparent opacity={0.18} />
      </mesh>

      {/* Inbound Dock */}
      <group position={[inX, 0, inZ]}>
        <mesh position={[0, 0.04, 0]}>
          <boxGeometry args={[5.5, 0.08, 3.0]} />
          <meshStandardMaterial color="#10b981" transparent opacity={0.4} />
        </mesh>
        <mesh position={[0, 1.8, -1.6]}>
          <boxGeometry args={[4.2, 3.6, 0.2]} />
          <meshStandardMaterial color="#059669" metalness={0.3} roughness={0.6} />
        </mesh>
        <Text position={[0, 4.1, -1.3]} fontSize={0.75} color="#10b981" anchorX="center">
          INBOUND DOCK
        </Text>
      </group>

      {/* Outbound Dock */}
      <group position={[outX, 0, outZ]}>
        <mesh position={[0, 0.04, 0]}>
          <boxGeometry args={[5.5, 0.08, 3.0]} />
          <meshStandardMaterial color="#2563eb" transparent opacity={0.4} />
        </mesh>
        <mesh position={[0, 1.8, -1.6]}>
          <boxGeometry args={[4.2, 3.6, 0.2]} />
          <meshStandardMaterial color="#1d4ed8" metalness={0.3} roughness={0.6} />
        </mesh>
        <Text position={[0, 4.1, -1.3]} fontSize={0.75} color="#3b82f6" anchorX="center">
          OUTBOUND DOCK
        </Text>
      </group>

      {/* Zone Floor Pads */}
      {visibleZones.map((zone) => {
        const isZoneSelected = selected?.kind === "ZONE" && selected.data.id === zone.id;
        return (
          <group key={zone.id}>
            <mesh
              position={[zone.pos_x + zone.width_m / 2 - 1, 0.015, zone.pos_z + zone.depth_m / 2 - 1]}
              rotation={[-Math.PI / 2, 0, 0]}
              onClick={(e) => {
                e.stopPropagation();
                onSelectZone(zone);
              }}
            >
              <planeGeometry args={[zone.width_m, zone.depth_m]} />
              <meshStandardMaterial
                color={zone.color_hex}
                transparent
                opacity={isZoneSelected ? 0.35 : 0.14}
              />
            </mesh>
            <Text
              position={[zone.pos_x + zone.width_m / 2 - 1, 0.08, zone.pos_z - 0.3]}
              rotation={[-Math.PI / 2, 0, 0]}
              fontSize={0.65}
              color={zone.color_hex}
              anchorX="center"
            >
              {`${zone.code} (${zone.zone_type})`}
            </Text>
          </group>
        );
      })}

      {/* Instanced Rack Structures (3 draw calls total) */}
      <InstancedRacksMesh
        racks={visibleRacks}
        selectedRackId={selected?.kind === "RACK" ? selected.data.id : null}
        onSelectRack={onSelectRack}
      />
    </group>
  );
};
