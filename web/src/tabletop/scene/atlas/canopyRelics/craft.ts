import { Vector3 } from "three";
import { Sculpt, metal, satin, gold, shine, tau, type V, type Paint, type Section } from "../../characters/sculpt.ts";
import type { TableRelic } from "../relicTypes.ts";

export type Pose = TableRelic["pose"];
export const { sin, cos, PI } = Math;

export const oldGold = metal("#a56c3c");
export const bronze = metal("#623e34");
export const dark = metal("#252034");
export const jade = metal("#288881");
export const honey = shine("#fba642", .53);
export const sun = shine("#fff2b2", .9);
export const frost = shine("#9cf6ff", .65);
export const silk = satin("#f5e6cb");
export const pearl = satin("#ffe9d5");
export const inkstone = metal("#191421");

export const yAxis: V = [0, 1, 0];
export const zAxis: V = [0, 0, 1];
export const xAxis: V = [1, 0, 0];

export function wire(m: Sculpt, paint: Paint, pts: V[], r = .5, side = 1, axis: V = zAxis) {
  m.sweep(paint, pts.map(([x, y, z]) => [x, y, z, r]), side, 6, axis, 2);
}

export function brush(m: Sculpt, paint: Paint, pts: Section[], side = 1, axis: V = zAxis, n = 10) {
  m.sweep(paint, pts, side, n, axis, 2);
}

export function stone(m: Sculpt, paint: Paint, x: number, y: number, z: number, rx: number, ry: number, rz: number) {
  m.oval(paint, [x, y, z], [rx, ry, rz], [0, 0, 0], 12, 7);
}

export function footRing(m: Sculpt, r: number, y: number, color: Paint, rim: number) {
  m.bezel(color, [0, y, 0], r, r, rim, [PI / 2, 0, 0], 28);
}

export function mountedGem(m: Sculpt, x: number, y: number, z: number, rx: number, ry: number, color: Paint, slope = 0) {
  m.gem(gold, [x, y, z], [rx, ry, 1.04], slope, 8);
  m.gem(color, [x, y, z + .87], [rx * .73, ry * .76, 1.13], slope, 6);
}

export function plinth(m: Sculpt, r: number, paint: Paint, facets = 12) {
  m.loft(paint, [[.85, .82 * r, .82 * r], [1.1, r, r], [3, r, r], [4, .93 * r, .93 * r], [5.5, .90 * r, .90 * r], [6.5, .79 * r, .79 * r], [6.56, .01, .01]], undefined, undefined, facets, 1);
  footRing(m, r * .95, 3.7, oldGold, 1);
  footRing(m, r * .75, 6.8, gold, .59);
}

// A folded sheet is built from individual crease planes. The paired panels
// share a ridge in object space but keep the discontinuous normals of paper.
export function fold(m: Sculpt, paint: Paint, a: V, b: V, c: V, d: V) {
  const lower = new Vector3(...a), u = new Vector3(...b), v = new Vector3(...d), end = new Vector3(...c);
  m.grid(paint, 1, 1, (x, y) => y ? (x ? end : v) : (x ? u : lower), (_, q) => .86 + .31 * q, false);
}
