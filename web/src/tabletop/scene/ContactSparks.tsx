import { useFrame, useThree } from "@react-three/fiber";
import { useLayoutEffect, useMemo, useRef } from "react";
import { Color, InstancedMesh, Object3D } from "three";
import type { ContactPoint } from "../motion/contactPose";

type Burst = { point: ContactPoint; angle: number; width: number; id: number; seat?: string; start: number; final: boolean };
const skip = () => undefined;
const bits = 28;
const basalt = ["#cdc2a9", "#f0b76e", "#586975", "#bb7848", "#e1d4ac", "#e49842"];
const rand = (n: number) => Math.abs(Math.sin(n * 12.39) * 756.2) % 1;
export function ContactSparks() {
  const canvas = useThree((s) => s.gl.domElement);
  const invalidate = useThree((s) => s.invalidate);
  const bursts = useRef<Burst[]>([]);
  const shards = useRef<InstancedMesh>(null),
    streaks = useRef<InstancedMesh>(null);
  const tmp = useMemo(() => new Object3D(), []),
    color = useMemo(() => new Color(), []);
  useLayoutEffect(() => {
    const add = (e: Event) => {
      const detail = (e as CustomEvent<Omit<Burst, "final" | "start"> & { key: string }>).detail;
      const final = !!detail.seat && !!canvas.closest<HTMLElement>("[data-final-hits]")?.dataset.finalHits?.split(" ").includes(detail.key);
      bursts.current.push({ ...detail, final, start: performance.now() });
      if (bursts.current.length > 4) bursts.current.shift();
      invalidate();
    };
    const clear = () => {
      bursts.current = [];
      if (shards.current) shards.current.visible = false;
      if (streaks.current) streaks.current.visible = false;
      invalidate();
    };
    canvas.addEventListener("meridian-impact-sparks", add);
    canvas.addEventListener("meridian-strike-reset", clear);
    return () => {
      canvas.removeEventListener("meridian-impact-sparks", add);
      canvas.removeEventListener("meridian-strike-reset", clear);
      bursts.current = [];
    };
  }, [canvas, invalidate]);
  useFrame(() => {
    const stones = shards.current,
      lights = streaks.current;
    if (!stones || !lights || !bursts.current.length) return;
    let n = 0,
      k = 0;
    const now = performance.now();
    bursts.current = bursts.current.filter((hit) => {
      const age = now - hit.start;
      if (age >= 523) return false;
      const [x, h, z] = hit.point;
      const unit = Math.min(2.4, Math.max(0.6, hit.width / 76)) * (hit.final ? 1.4 : hit.seat ? 1 : 0.74);
      for (let j = 0; j < bits; j++) {
        const seed = hit.id * 79 + j;
        const a = hit.angle + (hit.final ? (j + rand(seed) * .6) * Math.PI * 2 / bits : (rand(seed) - 0.5) * 5.8);
        const t = age / (288 + rand(seed + 13) * 235);
        if (t >= 1) continue;
        const size = (1.65 + rand(seed + 17) * 2.85) * unit * Math.min(1, (1 - t) * 3);
        const reach = (36 + rand(seed + 3) * 54) * unit * (1 - (1 - t) ** 2.6);
        const height = Math.max(2, h * (1 - t) + unit * (107 + rand(seed + 21) * 106) * t * (1 - t));
        tmp.position.set(x + Math.cos(a) * reach, height, z + Math.sin(a) * reach);
        tmp.rotation.set(a + t * 8, j * 0.91 + t * 6, seed + t * 4);
        tmp.scale.set(size * 1.44, size * 0.86, size);
        tmp.updateMatrix();
        stones.setMatrixAt(n, tmp.matrix);
        stones.setColorAt(n++, color.set(hit.final && j % 3 ? "#ff8643" : basalt[seed % basalt.length]));
        if (j % 2 === 0 && age < 206) {
          const u = age / 206,
            span = unit * (1 - u);
          const r = unit * (8 + 51 * Math.sqrt(u));
          tmp.rotation.set(0, -a, 0);
          tmp.position.set(x + Math.cos(a) * r, h + unit * 12 * Math.sin(Math.PI * u), z + Math.sin(a) * r);
          tmp.scale.set(span * 12, span * 1.8, span * 1.9);
          tmp.updateMatrix();
          lights.setMatrixAt(k, tmp.matrix);
          lights.setColorAt(k++, color.set(j % 4 ? "#ff9840" : "#fff5bd"));
        }
      }
      return true;
    });
    for (const [mesh, count] of [
      [stones, n],
      [lights, k],
    ] as const) {
      mesh.visible = Boolean(count);
      mesh.count = count;
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
    if (bursts.current.length) invalidate();
  });
  return (
    <>
      <instancedMesh
        args={[undefined, undefined, bits * 4]}
        ref={shards}
        visible={false}
        frustumCulled={false}
        raycast={skip}
      >
        <octahedronGeometry args={[1]} />
        <meshStandardMaterial flatShading roughness={0.56} metalness={0.19} />
      </instancedMesh>
      <instancedMesh
        args={[undefined, undefined, bits * 2]}
        ref={streaks}
        visible={false}
        frustumCulled={false}
        raycast={skip}
      >
        <octahedronGeometry args={[1]} />
        <meshBasicMaterial toneMapped={false} depthWrite={false} />
      </instancedMesh>
    </>
  );
}
