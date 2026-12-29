import { useFrame, useThree } from "@react-three/fiber";
import { useMemo, useRef, type MutableRefObject } from "react";
import { InstancedMesh, Object3D } from "three";
import { range } from "./packMotion";

/** A fixed pool of small foil fragments. The pattern is independent of the reward identities. */
export function Sparks({ progress, boss }: { progress: MutableRefObject<number>; boss?: boolean }) {
  const pieces = useRef<InstancedMesh>(null);
  const stamp = useMemo(() => new Object3D(), []);
  const software = useThree(state => state.gl.domElement.dataset.softwareRasterizer);
  const count = software ? 16 : boss ? 42 : 26;

  useFrame(() => {
    if (!pieces.current) return;
    const t = progress.current;
    pieces.current.visible = t > .131 && t < (boss ? .955 : .838);
    if (!pieces.current.visible) return;
    for (let i = 0; i < count; i++) {
      const a = i * 2.39996;
      const ember = boss && i%2 === 1 && t>.633;
      const u = ember ? range(t,.636+(i%5)*.009,.949) : range(t,.13 + (i%7)*.017,.598 + (i%5)*.06);
      const radius = (.83 + ((i*13)%37)*.038) * Math.sin(Math.PI*.55*u);
      const h = Math.sin(u*Math.PI);
      const s = h * (.016 + .004*(i%5));
      stamp.position.set(Math.cos(a)*radius,
        .26 + Math.sin(a)*radius*.51 + .64*u - 1.47*u*u,
        .16 + h*(.19 + .09*(i%6)));
      stamp.rotation.set(4*a+11*u,2*a+9*u,a);
      stamp.scale.set(s*.48,s,s*.23);
      stamp.updateMatrix();
      pieces.current.setMatrixAt(i, stamp.matrix);
    }
    pieces.current.instanceMatrix.needsUpdate = true;
  });
  return <instancedMesh ref={pieces} args={[undefined,undefined,count]} frustumCulled={false}>
    <octahedronGeometry args={[1]} />
    <meshStandardMaterial metalness={.46} roughness={.28} color={boss ? "#ff8969" : "#ffe2a1"}
      emissive="#934217" emissiveIntensity={.64} />
  </instancedMesh>;
}
