import { useMemo, useRef, type RefObject } from "react";
import { useFrame } from "@react-three/fiber";
import { Color, InstancedMesh, Matrix4, Object3D, Vector3 } from "three";
import { ease } from "./motionMath";
import { worlds, type World } from "../worlds";
import {vacation} from "./vacationMotion";
import { skyMotion } from "./skyMotion";
import { animalMotion } from "./animalMotion";
import { relicMotion } from "./relicMotion";

export type Splash = { x: number; z: number; t: number; count: number; ambient?: boolean };
export type FeatureWorld = Exclude<World, "forge" | "tide" | "grove">;
const skip = () => undefined;
const budget = { pearl: 86, slab: 76, prism: 54, spire: 35, hoop: 16, light: 88, rod: 50, shade: 19 };
type Part = keyof typeof budget;
const parts = Object.keys(budget) as Part[];
// One reusable instance batch per geometry. Each assembly has its own
// pivot. No individual scene nodes or material allocation inside a cue.
export function makeStage() {
  const counts = { ...budget };
  const batches = {} as Record<Part, InstancedMesh>;
  const tmp = new Object3D(),
    tint = new Color(),
    up = new Vector3(0, 1, 0),
    delta = new Vector3();
  const matrices = Array.from({ length: 7 }, () => new Matrix4());
  let level = 0;
  const parent = () => matrices[level];
  function compose(x: number, y: number, z: number, ry: number, scale: number, fn: () => void, rx = 0, rz = 0) {
    tmp.position.set(x, y, z);
    tmp.rotation.set(rx, ry, rz, "YXZ");
    tmp.scale.setScalar(scale);
    tmp.updateMatrix();
    matrices[level + 1].multiplyMatrices(parent(), tmp.matrix);
    level++;
    fn();
    level--;
  }
  const store = (kind: Part, color: string) => {
    const batch = batches[kind],
      n = counts[kind];
    if (!batch || n >= budget[kind]) return;
    tmp.updateMatrix();
    tmp.matrix.premultiply(parent());
    batch.setMatrixAt(n, tmp.matrix);
    batch.setColorAt(n, tint.set(color));
    counts[kind]++;
  };
  function part(
    kind: Part,
    x: number,
    y: number,
    z: number,
    w: number,
    h: number,
    d: number,
    color: string,
    ry = 0,
    rx = 0,
    rz = 0,
  ) {
    tmp.position.set(x, y, z);
    tmp.scale.set(w, h, d);
    tmp.rotation.set(rx, ry, rz, "YXZ");
    store(kind, color);
  }
  function bar(
    x: number,
    y: number,
    z: number,
    u: number,
    v: number,
    w: number,
    r: number,
    color: string,
    bright = false,
  ) {
    delta.set(u - x, v - y, w - z);
    tmp.position.set((x + u) / 2, (y + v) / 2, (z + w) / 2);
    tmp.scale.set(r, delta.length() * 0.5, r);
    tmp.quaternion.setFromUnitVectors(up, delta.normalize());
    store(bright ? "light" : "rod", color);
  }
  function halo(x: number, y: number, z: number, r: number, col: string, angle = 0, tilt = 0) {
    part("hoop", x, y, z, r, r, r, col, angle, Math.PI / 2 + tilt);
  }
  function shadow(x: number, z: number, r: number, depth = r) {
    part("shade", x, 0.5, z, r, 1, depth, "#020b15", 0, -Math.PI / 2);
  }
  const start = () => {
    for (const k of parts) counts[k] = 0;
  };
  const finish = () => {
    for (const k of parts) {
      const mesh = batches[k];
      if (!mesh) continue;
      mesh.count = counts[k];
      mesh.visible = counts[k] > 0;
      if (!mesh.visible) continue;
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
  };
  return { batches, start, finish, compose, part, bar, halo, shadow };
}
export type Stage = ReturnType<typeof makeStage>;
export type Motion = {
  stage: Stage;
  world: FeatureWorld;
  t: number;
  seed: number;
  rare: boolean;
  light: string;
  gold: string;
};
export function WorldMoment({
  world,
  phase,
  unit,
}: {
  world: FeatureWorld;
  phase: RefObject<Splash>;
  unit: number;
}) {
  const stage = useMemo(makeStage, []);
  const root = useRef<import("three").Group>(null);
  useFrame(() => {
    const group = root.current;
    if (!group) return;
    const { t, count, x, z } = phase.current;
    group.visible = t < 1;
    if (!group.visible) return;
    group.position.set(x, 1, z);
    const rare = !phase.current.ambient && count % 3 === 0;
    const scale =
      Math.max(0.002, ease(t / 0.15) * (1 - ease((t - 0.79) / 0.21))) *
      unit *
      (phase.current.ambient ? 0.54 : rare ? 1.12 : 1);
    group.scale.setScalar(scale);
    const p = worlds[world];
    const motion = { stage, world, t, seed: count, rare, light: p.fire, gold: p.glint };
    stage.start();
    switch (world) {
      case "lido":case "transit": vacation(motion);break;
      case "orrery":
      case "storm":
      case "eclipse":
      case "voyage":
      case "glacier":
        skyMotion(motion);
        break;
      case "rose":
      case "dune":
      case "sakura":
      case "hive":
      case "reef":
      case "jade":
      case "maple":
        animalMotion(motion);
        break;
      case "fen":
      case "clock":
      case "crypt":
      case "paper":
      case "library":
        relicMotion(motion);
        break;
    }
    stage.finish();
  });
  return <group ref={root} visible={false}><StageMeshes stage={stage}/></group>;
}

export function StageMeshes({stage}:{stage: Stage}) {
  return (
    <>
      {parts.map((kind) => (
        <instancedMesh
          key={kind}
          args={[undefined, undefined, budget[kind]]}
          ref={(mesh) => {
            if (mesh) stage.batches[kind] = mesh;
          }}
          raycast={skip}
          frustumCulled={false}
          visible={false}
        >
          {kind === "pearl" ? (
            <sphereGeometry args={[1, 12, 9]} />
          ) : kind === "slab" ? (
            <boxGeometry args={[2, 2, 2]} />
          ) : kind === "rod" ? (
            <cylinderGeometry args={[1, 1, 2, 7]} />
          ) : kind === "hoop" ? (
            <torusGeometry args={[1, 0.025, 5, 48]} />
          ) : kind === "spire" ? (
            <coneGeometry args={[1, 2, 6]} />
          ) : kind === "shade" ? (
            <circleGeometry args={[1, 24]} />
          ) : (
            <octahedronGeometry args={[1]} />
          )}
          {kind === "shade" ? (
            <meshBasicMaterial transparent opacity={0.42} depthWrite={false} />
          ) : kind === "light" ? (
            <meshBasicMaterial toneMapped={false} />
          ) : (
            <meshStandardMaterial
              roughness={0.56}
              metalness={kind === "rod" || kind === "hoop" ? 0.42 : 0.07}
              flatShading={kind === "prism" || kind === "spire"}
            />
          )}
        </instancedMesh>
      ))}
    </>
  );
}
