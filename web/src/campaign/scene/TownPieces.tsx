import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import type { Group, Texture } from "three";
import { screenToWorld } from "../../tabletop/scene/boardLayout/projection";
import { sculptSite, type Site } from "./miniatures";
import { ease } from "./packMotion";

export function TownPiece({ site, x, y, occupied = false, front = false, selected = false, safe, reduced, shadow }: {
  site: Site; x: number; y: number; occupied?: boolean; front?: boolean;
  selected?: boolean; safe?: boolean; reduced: boolean; shadow: Texture;
}) {
  const { size, invalidate } = useThree();
  const root = useRef<Group>(null);
  const started = useRef(0);
  const model = useMemo(() => sculptSite(site, occupied, front, selected), [site, occupied, front, selected]);
  useEffect(() => () => model.dispose(), [model]);
  const center = site === "refuge" || site === "boss";
  const scale = Math.min(size.width * (center ? .078 : .107), size.height * (center ? .093 : .14));
  const tint = occupied ? "#f45327" : safe ? "#80dfd0" : "#f9c272";
  useLayoutEffect(() => {
    started.current = performance.now();
    invalidate();
  }, [selected, reduced, invalidate]);
  useFrame(() => {
    if (!root.current) return;
    const t = (performance.now() - started.current) / 620;
    const step = reduced || !selected ? 1 : ease(t,0,.64);
    const rise = (selected ? step : 0) * .072;
    root.current.position.y = rise;
    root.current.rotation.y = (center ? .12 : x < .5 ? .23 : -.3) + rise * 2.7;
    if (!reduced && selected && t < .65) invalidate();
  });

  return <group position={screenToWorld({ x: size.width * x, y: size.height * y }, size, 0)} scale={scale}>
    <mesh rotation-x={-Math.PI / 2} position={[.058,.002,.13]}>
      <planeGeometry args={[3.02,3.16]} />
      <meshBasicMaterial map={shadow} transparent depthWrite={false} />
    </mesh>
    {(front || selected || safe) && <mesh rotation-x={-Math.PI / 2} position-y={.004}>
      <ringGeometry args={[1.045,selected ? 1.117 : 1.073,64]} />
      <meshBasicMaterial color={tint} />
    </mesh>}
    <group ref={root}>
      <mesh geometry={model} castShadow receiveShadow>
        <meshStandardMaterial color={occupied ? "#ffd0b9" : "#ffffff"} vertexColors
          roughness={.57} metalness={.14} />
      </mesh>
    </group>
  </group>;
}
