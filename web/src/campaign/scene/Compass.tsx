import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import type { Group } from "three";
import { screenToWorld } from "../../tabletop/scene/boardLayout/projection";
import { townSites, type TownRole } from "../presentation";
import { Lightwork, Masonry } from "./TownPieces";
import { gold, ink, iron, ivory, Model, orbit, tau, wood, type Point } from "./miniatures";
import { glint } from "./landmarks";

function windrose(m: Model, hand: Model) {
  m.drum("#774537", 0, 0.041, 0, 0.859, 0.11, 0.812, 24, 1, gold);
  m.drum("#146366", 0, 0.103, 0, 0.773, 0.047, 0.755, 24, 1, "#152e40");
  m.arc(gold, 0, 0.131, 0, 0.741, 0.016, 0, 0, tau, 0, 32);
  for (let i = 0; i < 32; i++) {
    const a = (i * tau) / 32;
    m.beam(ivory, orbit(0, 0.135, 0, 0.69, a), orbit(0, 0.135, 0, i % 4 ? 0.648 : 0.591, a), 0.009);
    if (i % 4) continue;
    const p = orbit(0, 0.154, 0, i % 8 ? 0.423 : 0.603, a);
    const l = orbit(0, 0.153, 0, 0.155, a - 0.782),
      r = orbit(0, 0.153, 0, 0.155, a + 0.782);
    m.triangle(l, [0, 0.228, 0], p, ivory);
    m.triangle(r, [0, 0.228, 0], p, "#b57a43");
  }
  for (const d of [-1, 1]) {
    const tip: Point = [0, 0.246, 0.719 * d];
    hand.triangle([-0.089, 0.237, 0], [0, 0.33, 0], tip, d < 0 ? "#ff4625" : ivory);
    hand.triangle([0.089, 0.237, 0], [0, 0.33, 0], tip, d < 0 ? "#ab3221" : "#bcb59b");
  }
  hand.drum(gold, 0, 0.301, 0, 0.126, 0.13, 0.102, 10);
  hand.gem("#3ad1bf", 0, 0.372, 0, 0.077, 0.112);
}

function wagon(m: Model, lamps: Model) {
  m.block("#612e23", -0.304, 0.302, 0, 0.954, 0.206, 0.517, 0, wood);
  for (const d of [-1, 1]) {
    m.block(wood, -0.287, 0.48, d * 0.26, 0.945, 0.217, 0.061, 0, gold);
    for (const x of [-0.613, 0.022]) {
      const z = d * 0.348;
      m.arc("#562924", x, 0.227, z, 0.208, 0.041, Math.PI / 2, 0, tau, 0, 13);
      for (let i = 0; i < 4; i++) {
        const a = (tau * i) / 8;
        const u = 0.19 * Math.cos(a),
          v = 0.19 * Math.sin(a);
        m.beam(wood, [x - u, 0.227 - v, z], [x + u, 0.227 + v, z], 0.016);
      }
      m.gem(gold, x, 0.227, z, 0.071);
    }
    m.beam(wood, [0.066, 0.36, 0.193 * d], [0.873, 0.313, 0.193 * d], 0.026);
  }
  // Bent canvas hoops over slatted sideboards.
  for (let i = 0; i < 11; i++) {
    const segment = (x: number, k: number): Point => [
      x,
      0.542 + 0.328 * Math.sin((k * Math.PI) / 11),
      0.287 * Math.cos((k * Math.PI) / 11),
    ];
    m.quad(
      segment(-0.788, i),
      segment(0.103, i),
      segment(0.103, i + 1),
      segment(-0.788, i + 1),
      i % 3 ? ivory : "#f5cc89",
    );
    for (const x of [-0.79, -0.45, -0.12, 0.11]) m.beam("#9c512a", segment(x, i), segment(x, i + 1), 0.02);
  }
  m.block("#a0472e", -0.864, 0.206, 0.194, 0.31, 0.324, 0.265, 0.099, gold);
  m.block(wood, -0.864, 0.211, 0.194, 0.063, 0.351, 0.283, 0.099);
  m.drum("#bc6b35", -0.844, 0.171, -0.181, 0.135, 0.329, 0.129, 9, 1, ivory);
  m.drum(iron, -0.844, 0.248, -0.181, 0.141, 0.046, 0.141, 9);
  // A pale packhorse with a dark mane, a red blanket and gold tack.
  m.gem("#eed7b6", 0.654, 0.401, 0.013, 0.31, 0.152, 0.151, 8);
  m.beam("#e1bc87", [0.791, 0.396, 0], [0.888, 0.68, 0], 0.091, 0.068);
  m.gem("#f2ce9b", 0.972, 0.657, 0, 0.169, 0.105, 0.095);
  m.gem(ink, 1.089, 0.627, 0.019, 0.073, 0.058);
  m.block("#b33c36", 0.609, 0.509, 0, 0.232, 0.101, 0.288, 0, "#e45436");
  m.block(gold, 0.584, 0.568, 0, 0.043, 0.018, 0.31);
  m.beam(gold, [1.032, 0.728, 0.073], [1.064, 0.637, 0.088], 0.013);
  m.beam(ink, [0.776, 0.462, 0], [0.851, 0.752, 0], 0.047);
  for (const d of [-1, 1]) {
    m.beam(ivory, [0.912, 0.694, 0.049 * d], [0.935, 0.797, 0.064 * d], 0.026, 0.002);
    for (const x of [0.492, 0.795])
      m.beam("#d2ac7f", [x, 0.374, 0.081 * d], [x + 0.047 * d, 0.032, 0.079 * d], 0.032);
    m.beam(gold, [0.568, 0.524, 0.111 * d], [0.706, 0.296, 0.138 * d], 0.016);
  }
  m.beam("#6e3925", [0.453, 0.436, 0], [0.305, 0.159, 0.02], 0.033, 0.052);
  for (const x of [-0.44, -0.267]) m.block("#cc3832", x, 0.875, 0, 0.136, 0.017, 0.199);
  lamps.gem("#ffdb73", -0.357, 0.917, 0, 0.063, 0.069);
}

export function Compass({
  selected,
  role,
  reduced,
  caravan,
}: {
  selected?: string;
  role?: TownRole;
  reduced: boolean;
  caravan: boolean;
}) {
  const { size, invalidate } = useThree();
  const hand = useRef<Group>(null);
  const wagonGroup = useRef<Group>(null);
  const sweep = useRef({ from: 0, delta: 0, start: 0 });
  const site = role ? townSites[role] : { x: 0.5, y: selected === "refuge" ? 0.762 : 0.15 };
  const bearing = Math.atan2((site.x - 0.5) * size.width, (0.475 - site.y) * size.height);
  const focused = selected === "raid";
  const model = useMemo(() => {
    const base = new Model(),
      needle = new Model(),
      lamps = new Model(),
      veil = new Model(true);
    if (caravan) {
      wagon(base, lamps);
      if (focused) {
        base.beam("#744625", [-0.89, 0.083, -0.334], [-0.89, 1.04, -0.334], 0.022);
        lamps.gem("#ffe973", -0.89, 1.14, -0.334, 0.105, 0.224, 0.106, 4);
        veil.haze("#ffcb49", -0.89, 1.154, -0.334, 0.543, 0.553, 0.72, true);
        glint(lamps, "#ffda77", 1.32, 0.083, true);
        veil.haze("#ffb83d", 0, 0.127, 0, 1.35, 0.943, 0.57);
      }
    } else windrose(base, needle);
    veil.haze(ink, 0.082, 0.031, 0.067, 1.09, 0.92, 0.75);
    return { solid: base.finish(), hand: needle.finish(), lamps: lamps.finish(), mist: veil.finish() };
  }, [caravan, focused]);
  useEffect(
    () => () => {
      for (const shape of Object.values(model)) shape.dispose();
    },
    [model],
  );

  useLayoutEffect(() => {
    if (caravan) {
      sweep.current.start = performance.now();
      invalidate();
      return;
    }
    if (wagonGroup.current) {
      wagonGroup.current.position.x = 0;
      wagonGroup.current.rotation.z = 0;
    }
    if (!hand.current) return;
    const from = -hand.current.rotation.y;
    const delta = Math.atan2(Math.sin(bearing - from), Math.cos(bearing - from));
    sweep.current = { from, delta, start: performance.now() };
    invalidate();
  }, [bearing, reduced, invalidate, caravan, focused]);

  useFrame(() => {
    if (caravan && wagonGroup.current) {
      const t = reduced || !focused ? 1 : Math.min(1, (performance.now() - sweep.current.start) / 580);
      const progress = 1 - t;
      wagonGroup.current.position.x = -0.288 * progress ** 3;
      wagonGroup.current.rotation.z = 0.049 * Math.sin(t * tau) * progress;
      if (t < 1) invalidate();
      return;
    }
    if (!hand.current) return;
    const { from, delta, start } = sweep.current;
    const t = (performance.now() - start) / 810;
    const rest = reduced || t >= 1 || Math.abs(delta) < 0.001;
    const f = rest ? 1 : 1 - Math.exp(-6 * t) * (Math.cos(7 * t) + 0.85 * Math.sin(7 * t));
    hand.current.rotation.y = -(from + f * delta);
    if (!rest) invalidate();
  });
  const scale = Math.min(size.width * (caravan ? 0.079 : 0.059), size.height * (caravan ? 0.095 : 0.084));
  return (
    <group
      position={screenToWorld({ x: size.width * 0.5, y: size.height * 0.475 }, size, 3)}
      scale={[scale, scale * (caravan ? 1.39 : 1), scale * (caravan ? 0.844 : 1.1)]}
      rotation-y={caravan ? -0.241 : 0}
    >
      <group ref={wagonGroup}>
        <Masonry shape={model.solid} />
        <Lightwork shape={model.lamps} />
        <Lightwork shape={model.mist} soft />
      </group>
      <group ref={hand}>{!caravan && <Masonry shape={model.hand} />}</group>
    </group>
  );
}
