import React, { useMemo, useRef } from "react";
import * as THREE from "three";
import { Line, Text } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import type { ActiveFlowOverlay, TwinPickingPathData, TwinSimulationVector } from "../types";

interface Props {
  flow: ActiveFlowOverlay | null;
  pickingPath: TwinPickingPathData | null;
  whatIfVectors: TwinSimulationVector[];
  playing: boolean;
}

export const SimulationOverlay3D: React.FC<Props> = ({
  flow,
  pickingPath,
  whatIfVectors,
  playing,
}) => {
  const cargoRef = useRef<THREE.Mesh>(null);
  const pickerRef = useRef<THREE.Mesh>(null);
  const progressRef = useRef(0);
  const pickerProgRef = useRef(0);
  const { invalidate } = useThree();

  const curve = useMemo(() => {
    if (!flow) return null;
    const p0 = new THREE.Vector3(...flow.from);
    const p2 = new THREE.Vector3(...flow.to);
    const mid = p0.clone().add(p2).multiplyScalar(0.5);
    mid.y = Math.max(p0.y, p2.y) + 2.2;
    return new THREE.QuadraticBezierCurve3(p0, mid, p2);
  }, [flow]);

  const points = useMemo(() => (curve ? curve.getPoints(32) : []), [curve]);

  const pickingVecs = useMemo(
    () => (pickingPath?.polyline_3d ?? []).map((p) => new THREE.Vector3(p[0], p[1], p[2])),
    [pickingPath]
  );

  const vectorCurves = useMemo(
    () =>
      whatIfVectors.slice(0, 15).map((v) => {
        const p0 = new THREE.Vector3(...v.from_pos);
        const p2 = new THREE.Vector3(...v.to_pos);
        const mid = p0.clone().add(p2).multiplyScalar(0.5);
        mid.y = Math.max(p0.y, p2.y) + 1.8;
        return {
          key: `${v.from_bin_code}-${v.to_bin_code}-${v.sku}`,
          pts: new THREE.QuadraticBezierCurve3(p0, mid, p2).getPoints(20),
          from: v.from_pos,
          to: v.to_pos,
        };
      }),
    [whatIfVectors]
  );

  useFrame((_state, delta) => {
    let animated = false;
    if (curve && cargoRef.current) {
      if (playing) {
        progressRef.current = (progressRef.current + delta * 0.45) % 1;
        animated = true;
      }
      const pos = curve.getPoint(progressRef.current);
      cargoRef.current.position.copy(pos);
      cargoRef.current.rotation.y += delta * 1.4;
    }

    if (pickingVecs.length >= 2 && pickerRef.current) {
      if (playing) {
        pickerProgRef.current = (pickerProgRef.current + delta * 0.14) % 1;
        animated = true;
      }
      const totalSegs = pickingVecs.length - 1;
      const scaled = pickerProgRef.current * totalSegs;
      const segIdx = Math.min(totalSegs - 1, Math.floor(scaled));
      const t = scaled - segIdx;
      pickerRef.current.position.lerpVectors(pickingVecs[segIdx], pickingVecs[segIdx + 1], t);
    }

    if (animated) invalidate();
  });

  const lineColor =
    flow?.kind === "INBOUND" ? "#10b981" : flow?.kind === "OUTBOUND" ? "#3b82f6" : "#f59e0b";

  return (
    <group>
      {/* 1. Single Movement Playback Arc */}
      {flow && points.length > 0 && (
        <group>
          <Line points={points} color={lineColor} lineWidth={3} dashed dashSize={0.5} gapSize={0.25} />
          <mesh ref={cargoRef} castShadow>
            <boxGeometry args={[0.7, 0.7, 0.7]} />
            <meshStandardMaterial color={lineColor} emissive={lineColor} emissiveIntensity={0.45} />
          </mesh>
          <mesh position={flow.from}>
            <sphereGeometry args={[0.32, 14, 14]} />
            <meshStandardMaterial color="#f59e0b" emissive="#f59e0b" emissiveIntensity={0.6} />
          </mesh>
          <mesh position={flow.to}>
            <sphereGeometry args={[0.32, 14, 14]} />
            <meshStandardMaterial color="#10b981" emissive="#10b981" emissiveIntensity={0.6} />
          </mesh>
        </group>
      )}

      {/* 2. Real Aisle-Aware 3D Picking Path Polyline & Numbered Stop Markers */}
      {pickingPath && pickingVecs.length >= 2 && (
        <group>
          <Line points={pickingVecs} color="#06b6d4" lineWidth={3.5} />
          <mesh ref={pickerRef} position={pickingVecs[0]}>
            <cylinderGeometry args={[0.35, 0.35, 0.9, 16]} />
            <meshStandardMaterial color="#0ea5e9" emissive="#0284c7" emissiveIntensity={0.65} />
          </mesh>
          {pickingPath.ordered_stops.map((st) => (
            <group key={st.pick_task_id} position={[st.pos_x, Math.max(0.8, st.pos_y + 0.7), st.pos_z]}>
              <mesh>
                <sphereGeometry args={[0.34, 14, 14]} />
                <meshStandardMaterial color="#22d3ee" emissive="#0891b2" emissiveIntensity={0.55} />
              </mesh>
              <Text position={[0, 0.55, 0]} fontSize={0.42} color="#0ea5e9" anchorX="center">
                {`#${st.sequence_order}`}
              </Text>
            </group>
          ))}
        </group>
      )}

      {/* 3. What-If Simulation Multi-Vector Relocation Preview */}
      {vectorCurves.map((vc) => (
        <group key={vc.key}>
          <Line points={vc.pts} color="#a855f7" lineWidth={2.5} dashed dashSize={0.4} gapSize={0.2} />
          <mesh position={vc.from}>
            <sphereGeometry args={[0.24, 12, 12]} />
            <meshStandardMaterial color="#f59e0b" emissive="#f59e0b" emissiveIntensity={0.5} />
          </mesh>
          <mesh position={vc.to}>
            <coneGeometry args={[0.26, 0.52, 12]} />
            <meshStandardMaterial color="#a855f7" emissive="#9333ea" emissiveIntensity={0.6} />
          </mesh>
        </group>
      ))}
    </group>
  );
};
