import { Group, Mesh, Vector3 } from "three";
import { Sculpt, brass, enamel, gold, metal, shine, tau, type Paint, type V } from "../../characters/sculpt.ts";
import type { TableRelic } from "../relicTypes.ts";

export const { cos, sin, PI } = Math;
export const indices = (n: number) => Array.from({ length: n }, (_, i) => i);
export const iron = metal("#2b3446"), oldGold = metal("#c68043"), pewter = metal("#64758a");
export const hot = shine("#ff5515", 0.94), frost = shine("#a1faff", 0.85), coal = metal("#271f26");
export const at = (r: number, y: number, a: number): V => [r * sin(a), y, r * cos(a)];
export const stations = (n: number, fn: (i: number, a: number) => void) => { for (let i = 0; i < n; i++) fn(i, tau * i / n); };
export const energy = (p: number) => p * p * (3 - 2 * p);

export function head(name: string) {
  const group = new Group();
  group.name = "relic-" + name;
  return new Sculpt(group, enamel());
}

export function relic(body: Sculpt, anchor: [number, number], radius: number, pose: TableRelic["pose"]): TableRelic {
  const root = body.close();
  root.traverse(o => { if (o instanceof Mesh) { o.castShadow = true; o.receiveShadow = true; } });
  pose(0, 0);
  return { root, anchor, radius, pose };
}

// Every y/r pair is a turned profile edge. Radii on the final rows travel
// back toward the bore to leave the open centre of a real sleeve.
export function turn(m: Sculpt, paint: Paint, profile: number[][], n = 28, offset: V = [0, 0, 0], flute = 0) {
  m.grid(paint, n, profile.length - 1, (u, v) => {
    const row = profile[Math.round(v * (profile.length - 1))], a = u * tau;
    const r = row[1] * (1 + flute * cos(a * 8));
    return new Vector3(offset[0] + r * sin(a), offset[1] + row[0], offset[2] + r * cos(a));
  }, u => 0.89 + 0.084 * cos(u * tau * 4) + 0.054 * sin(u * tau * 12), true, false);
}

export function hoop(m: Sculpt, paint: Paint, r: number, y: number, tube: number, n = 28, offset: V = [0, 0, 0]) {
  m.bezel(paint, [offset[0], offset[1] + y, offset[2]], r, r, tube, [PI * 0.5, 0, 0], n);
}

export function strut(m: Sculpt, paint: Paint, a: V, b: V, r: number, k = r, n = 8) {
  // Pick a guide transverse to the shaft. Each eight-sided link is drawn
  // inside the owning rigid part, including its bevels.
  const A = new Vector3(...a), B = new Vector3(...b);
  const dir = B.clone().sub(A).normalize();
  const tangent = new Vector3(0, Math.abs(dir.y) < 0.91 ? 1 : 0, Math.abs(dir.y) < 0.91 ? 0 : 1).cross(dir).normalize();
  const normal = dir.clone().cross(tangent);
  const end = [[0, 0.001], [0.02, r * 0.85], [0.055, r], [0.945, k], [0.98, k * 0.85], [1, 0.001]];
  m.grid(paint, n, end.length - 1, (u, v) => {
    const [t, w] = end[Math.round(v * (end.length - 1))];
    return A.clone().lerp(B, t).addScaledVector(tangent, w * cos(u * tau)).addScaledVector(normal, w * sin(u * tau));
  });
}

export function point(m: Sculpt, paint: Paint, x: number, y: number, z: number, r: number, n = 8) {
  turn(m, paint, [[0, 0.04], [0.13 * r, r * 0.79], [0.42 * r, r], [0.92 * r, 0.57], [r, 0.02]], n, [x, y, z]);
}

export function pillar(m: Sculpt, paint: Paint, x: number, z: number, h: number, r: number) {
  const v: V = [x, 0, z];
  turn(m, paint, [[0.25, 0.05], [0.35, r * 1.24], [1.8, r * 1.31], [4, r * 1.08], [h * 0.24, r], [h * 0.8, 0.66 * r], [h - 3, r * 0.91], [h - 1, r * 0.82], [h, 0.04]], 12, v, 0.028);
  for (const y of [3, h - 3]) hoop(m, oldGold, r * (y === 3 ? 1.19 : 0.88), y, 0.85, 14, v);
}

export function pin(m: Sculpt, paint: Paint, x: number, y: number, z: number, r: number) {
  m.oval(paint, [x, y, z], [r, r, r], [0, 0, 0], 8, 5);
}

// Solid plate with a countersunk lip, a raised ridge across the middle
// and an explicit underside. Coordinates are in the moving part's space.
export function blade(m: Sculpt, paint: Paint, shape: V[], depth: number) {
  const mid = shape.reduce((a, b) => a.add(new Vector3(...b)), new Vector3()).multiplyScalar(1 / shape.length);
  const levels = [[0.001, -0.44], [0.90, -0.23], [1, 0], [0.91, 0.44], [0.55, 0.87], [0.003, 1]];
  m.grid(paint, shape.length, levels.length - 1, (u, v) => {
    const [radius, lift] = levels[Math.round(v * (levels.length - 1))], p = shape[Math.round(u * shape.length)];
    const q = mid.clone().lerp(new Vector3(...p), radius);
    q.y += lift * depth;
    return q;
  }, (_, v) => 0.56 + 0.64 * v);
}

export function gear(m: Sculpt, teeth: number, r: number) {
  // Eight vertices per pitch give an involute-like pair of sloping flanks
  // and a chamfer across both faces. The pitch is the same for both wheels.
  const profile = [[-2.4, -1], [-2.4, 0], [-1.73, 0.66], [1.3, 0.66], [2.4, 0], [2.4, -1], [-2.4, -1]];
  m.grid(oldGold, teeth * 8, profile.length - 1, (u, v) => {
    const j = Math.round(u * teeth * 8) % 8, [y, k] = profile[Math.round(v * 6)];
    const radius = k === -1 ? r - 5 : r + [0.6, 0.47, -0.98, -2.09, -2.1, -2.09, -0.98, 0.47][j] + k;
    return new Vector3(...at(radius, y, u * tau));
  }, (_, v) => 0.82 + 0.22 * v, true, false);
  hoop(m, gold, r - 4.22, 2.4, 0.58, teeth * 2);
  stations(6, (_, a) => strut(m, brass, at(1, 0, a), at(r - 4.32, 0, a), 2.2, 1.34));
  turn(m, iron, [[-2.3, 0.01], [-2.2, 6], [1.8, 5.7], [3, 4], [3.1, 0]], 12);
  point(m, gold, 0, 3, 0, 3.44);
}
