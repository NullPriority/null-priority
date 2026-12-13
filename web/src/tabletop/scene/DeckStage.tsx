import { Canvas, useThree } from "@react-three/fiber";
import { useLayoutEffect, useMemo } from "react";
import type { Group } from "three";
import type { ActiveArrival } from "../motion/usePermanentArrivals";
import { styleLanding, type ArrivalStyle } from "../arrivalAppearance";
import { ArrivalEffects } from "./ArrivalEffects";
import { pitch } from "./boardLayout";

function Moment({ entry, start }: { entry: ArrivalStyle; start?: number }) {
  const { camera, size, invalidate } = useThree();
  const slabs = useMemo(() => new Map<string, Group>(), []);
  const width = size.width * .316;
  const height = width * 360 / 256;
  useLayoutEffect(() => {
    camera.up.set(0, Math.sin(pitch), -Math.cos(pitch));
    camera.position.set(0, 625 * Math.cos(pitch), 625 * Math.sin(pitch));
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    invalidate();
  }, [camera, invalidate]);
  const sample: ActiveArrival = {
    key: entry, ref: "preview", count: 1, started: start ?? 0, sampleAt: start === undefined ? 308 : undefined,
    delay: 0, seed: 167, style: entry, still: false,
    row: { key: "preview", seat: "A", x: (size.width - width) / 2, y: (size.height - height) / 2, width, height },
    landing: styleLanding({ commander: false, mana: ["R","U"], kind: "permanent", value: 4, power: 1, tint: "#ffda77", shake: 0 }, entry),
  };
  return <>
    <ambientLight intensity={1.15} />
    <directionalLight position={[100,340,190]} intensity={2.1} />
    <ArrivalEffects active={[sample]} style={entry} size={size} slabs={slabs} />
  </>;
}

export default function DeckStage({ entry, start }: { entry: ArrivalStyle; start?: number }) {
  return <Canvas orthographic frameloop="demand" dpr={[1.5, 2]} gl={{ alpha: true, antialias: true }}
    camera={{ near: 1, far: 1600, zoom: 1 }}>
    <Moment entry={entry} start={start} />
  </Canvas>;
}
