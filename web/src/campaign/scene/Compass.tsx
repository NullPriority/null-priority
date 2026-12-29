import { useFrame, useThree } from "@react-three/fiber";
import { useLayoutEffect, useRef } from "react";
import type { Group } from "three";
import { screenToWorld } from "../../tabletop/scene/boardLayout/projection";
import { townSites, type TownRole } from "../presentation";

/** A physical brass needle pivots along the shortest arc and settles after one small overshoot. */
export function Compass({ role, reduced, finale }: { role?: TownRole; reduced: boolean; finale?: boolean }) {
  const { size, invalidate } = useThree();
  const hand = useRef<Group>(null);
  const sweep = useRef({ from: 0, delta: 0, start: 0 });
  const site = !finale && role ? townSites[role] : { x: .5, y: .15 };
  const bearing = Math.atan2((site.x - .5) * size.width, (.475 - site.y) * size.height);

  useLayoutEffect(() => {
    if (!hand.current) return;
    const from = -hand.current.rotation.y;
    const delta = Math.atan2(Math.sin(bearing-from),Math.cos(bearing-from));
    sweep.current = { from, delta, start: performance.now() };
    invalidate();
  }, [bearing,reduced,invalidate]);

  useFrame(() => {
    if (!hand.current) return;
    const { from, delta, start } = sweep.current;
    const t = (performance.now()-start)/810;
    const rest = reduced || t >= 1 || Math.abs(delta)<.001;
    const f = rest ? 1 : 1 - Math.exp(-6*t)*(Math.cos(7*t) + .85*Math.sin(7*t));
    hand.current.rotation.y = -(from + f*delta);
    if (!rest) invalidate();
  });
  const scale = Math.min(size.width * .081,size.height * .119);
  return <group position={screenToWorld({x:size.width*.5,y:size.height*.475},size,0)} scale={scale}>
    <mesh rotation-x={-Math.PI/2} position-y={.036}>
      <torusGeometry args={[.935,.028,8,60]} />
      <meshStandardMaterial color="#deb578" metalness={.51} roughness={.34} />
    </mesh>
    <group ref={hand} position-y={.084}>
      <mesh position-z={-.522} rotation-x={-Math.PI / 2} scale={[.133,1.033,.072]} castShadow>
        <coneGeometry args={[1,1,4]} />
        <meshStandardMaterial color="#ff7247" metalness={.22} roughness={.35} />
      </mesh>
      <mesh position-z={.341} rotation-x={Math.PI / 2} scale={[.133,.73,.072]}>
        <coneGeometry args={[1,1,4]} />
        <meshStandardMaterial color="#eee4cb" metalness={.25} roughness={.35} />
      </mesh>
      <mesh position-y={.031}>
        <cylinderGeometry args={[.105,.133,.143,16]} />
        <meshStandardMaterial color="#edb85a" metalness={.49} roughness={.39} />
      </mesh>
      <mesh position-y={.113}>
        <octahedronGeometry args={[.082]} />
        <meshStandardMaterial color="#268a91" />
      </mesh>
    </group>
  </group>;
}
