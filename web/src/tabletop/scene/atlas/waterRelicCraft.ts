import { CatmullRomCurve3, Group, Vector3 } from "three";
import {
  Sculpt,
  enamel,
  gold,
  brass,
  silver,
  ink,
  metal,
  shine,
  satin,
  point,
  sides,
  tau,
  type Paint,
  type V,
  type Section,
} from "../characters/sculpt";
import type { World } from "../worlds";
import type { TableRelic } from "./relicTypes";

export const { sin, cos, PI } = Math;
export const teal = metal("#1e8287"),
  lapis = metal("#183655");
export const amber = shine("#ffcb6a", 0.68),
  aqua = shine("#60fff0", 0.53),
  rose = satin("#dc8aa9"),
  jade = satin("#247b68");
export const nacre = satin("#fff0ce"),
  frost = satin("#9ce7ee");
export const rounded = [Math.PI / 2, 0, 0] as V;
export const seq = (n: number) => Array.from({ length: n }, (_, i) => i);
export function frame(world: World) {
  const root = new Group();
  root.name = "water-relic-" + world;
  return new Sculpt(root, enamel());
}
export function finish(s: Sculpt, anchor: [number, number], radius: number, pose: TableRelic["pose"]): TableRelic {
  const root = s.close();
  pose(0, 0);
  return { root, anchor, radius, pose };
}
// Compact beads, tubes and chased details are merged into the nearest rigid
// joint. Isolated hinges keep the animated pieces independently pick-free.
export function bead(m: Sculpt, p: Paint, c: V, r: number) {
  m.oval(p, c, [r, r, r], [0, 0, 0], 8, 5);
}
export function band(m: Sculpt, p: Paint, y: number, r: number, t: number, rz = r) {
  m.bezel(p, [0, y, 0], r, rz, t, rounded, 28);
}
export function rail(m: Sculpt, p: Paint, r: number, points: V[], axis: V = [0, 1, 0], steps = 2) {
  m.sweep(
    p,
    points.map((q) => [...q, r]),
    1,
    6,
    axis,
    steps,
  );
}
// Rounded polygonal scutes with a rolled highlight and a raised central boss.
// The outline is in the horizontal plane. The bevel also closes the underside.
export function scute(m: Sculpt, p: Paint, points: V[], height: number, steps = 16) {
  const curve = new CatmullRomCurve3(points.map(point), true, "catmullrom", 0.21);
  const center = points.reduce((sum, v) => sum.add(point(v)), new Vector3()).multiplyScalar(1 / points.length);
  const rows = [
    [0.001, -0.35],
    [0.95, -0.17],
    [1, 0.08],
    [0.87, 0.57],
    [0.37, 0.94],
    [0.002, 1],
  ];
  m.grid(
    p,
    steps,
    5,
    (u, v) => {
      const [r, h] = rows[Math.round(5 * v)];
      const q = center.clone().lerp(curve.getPoint(u), r);
      q.y += height * h;
      return q;
    },
    (_, v) => 0.62 + 0.57 * v,
  );
}
export function droplet(m: Sculpt, c: V, r: number, p: Paint) {
  const [x, y, z] = c;
  m.oval(gold, c, [r * 1.24, r * 0.36, r * 1.24], [0, 0, 0], 9, 5);
  m.oval(p, [x, y + 0.3 * r, z], [r, r * 0.61, r], [0, 0, 0], 10, 6);
  bead(m, shine("#fffbe0", 0.8), [x - r * 0.41, y + r * 0.86, z - 0.28 * r], r * 0.195);
}
export function plinth(m: Sculpt, w: number) {
  m.loft(
    lapis,
    [
      [0.5, 0.1, 0.1],
      [1, w - 2, w - 2],
      [3, w, w],
      [5, w * 0.89, w * 0.89],
      [7, w * 0.91, w * 0.91],
      [9, w * 0.77, w * 0.77],
      [10, 0.1, 0.1],
    ],
    undefined,
    undefined,
    24,
    1,
  );
  band(m, brass, 2.1, w - 0.74, 1.05);
  band(m, gold, 6.84, w * 0.912, 0.74);
  for (const i of seq(12)) {
    const a = (i * tau) / 12;
    droplet(m, [cos(a) * w * 0.806, 8.26, sin(a) * w * 0.806], 1.26, i % 3 ? teal : aqua);
  }
}
