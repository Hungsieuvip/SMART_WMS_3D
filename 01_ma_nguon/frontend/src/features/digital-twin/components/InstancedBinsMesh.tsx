import React, { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import type { TwinBin, VisualizationMode } from "../types";
import { getBinColorHex } from "../colorUtils";

interface Props {
  bins: TwinBin[];
  mode: VisualizationMode;
  highlightedBinIds: Set<string>;
  selectedBinId: string | null;
  onSelectBin: (bin: TwinBin) => void;
}

const dummy = new THREE.Object3D();
const tmpColor = new THREE.Color();

export const InstancedBinsMesh: React.FC<Props> = ({
  bins,
  mode,
  highlightedBinIds,
  selectedBinId,
  onSelectBin,
}) => {
  const meshRef = useRef<THREE.InstancedMesh>(null);
  const beaconRef = useRef<THREE.Group>(null);
  const { invalidate } = useThree();

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh || bins.length === 0) return;

    bins.forEach((bin, i) => {
      const hasStock = Number(bin.total_qty) > 0;
      const fillRatio = hasStock ? Math.max(0.35, Math.min(1, bin.occupancy_pct / 100 || 0.55)) : 0.12;
      const boxH = bin.height_m * 0.78 * fillRatio;
      // Use authoritative DB bin.pos_y (falling back to level_number elevation only if pos_y is 0 on higher levels)
      const levelY = bin.pos_y > 0 || bin.level_number === 1 ? bin.pos_y : (bin.level_number - 1) * 1.5;
      const baseY = levelY + 0.08 + boxH / 2;
      const rotY = ((bin.rack_rotation_y_deg ?? 0) * Math.PI) / 180;

      dummy.position.set(bin.pos_x, baseY, bin.pos_z);
      dummy.scale.set(bin.width_m * 0.84, boxH, bin.depth_m * 0.84);
      dummy.rotation.set(0, rotY, 0);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);

      const hex = getBinColorHex(
        bin,
        mode,
        highlightedBinIds.has(bin.id),
        selectedBinId === bin.id
      );
      tmpColor.set(hex);
      mesh.setColorAt(i, tmpColor);
    });

    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    invalidate();
  }, [bins, mode, highlightedBinIds, selectedBinId, invalidate]);

  const highlightedBins = useMemo(
    () => bins.filter((b) => highlightedBinIds.has(b.id) || b.id === selectedBinId),
    [bins, highlightedBinIds, selectedBinId]
  );

  useFrame(({ clock }) => {
    if (!beaconRef.current || highlightedBins.length === 0) return;
    const pulse = 1 + Math.sin(clock.getElapsedTime() * 4.5) * 0.14;
    beaconRef.current.children.forEach((child) => {
      child.scale.set(pulse, 1, pulse);
    });
    invalidate();
  });

  if (bins.length === 0) return null;

  const handleClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    if (typeof e.instanceId === "number" && bins[e.instanceId]) {
      onSelectBin(bins[e.instanceId]);
    }
  };

  return (
    <group>
      <instancedMesh
        key={bins.length}
        ref={meshRef}
        args={[undefined, undefined, bins.length]}
        castShadow
        receiveShadow
        onClick={handleClick}
      >
        <boxGeometry args={[1, 1, 1]} />
        <meshStandardMaterial roughness={0.45} metalness={0.1} />
      </instancedMesh>

      {/* Pulsing Selection & Search Highlight Rings */}
      <group ref={beaconRef}>
        {highlightedBins.map((b) => {
          const levelY = b.pos_y > 0 || b.level_number === 1 ? b.pos_y : (b.level_number - 1) * 1.5;
          return (
            <mesh
              key={b.id}
              position={[b.pos_x, levelY + 0.1, b.pos_z]}
              rotation={[-Math.PI / 2, 0, 0]}
            >
              <ringGeometry args={[0.55, 0.72, 24]} />
              <meshBasicMaterial
                color={b.id === selectedBinId ? "#38bdf8" : "#facc15"}
                side={THREE.DoubleSide}
              />
            </mesh>
          );
        })}
      </group>
    </group>
  );
};
