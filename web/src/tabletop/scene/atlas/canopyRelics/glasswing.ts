import type { Group } from "three";
import { Sculpt, metal, gold, brass, shine, sides, tau, type V, type Section } from "../../characters/sculpt.ts";
import {
  type Pose, sin, cos,
  oldGold, dark, jade, honey, frost,
  yAxis, zAxis, wire, brush, stone, mountedGem,
} from "./craft.ts";

export function glasswing(m: Sculpt): Pose {
  const wine = metal("#70305a"), sapphire = metal("#354584"), rose = shine("#ff6395", .38);
  // The flower sits horizontally in table space. Each glass wing has its
  // own leading edge and soldered tracery, folded around a separate hinge.
  for (let i = 0; i < 8; i++) {
    const a = i * tau / 8, edges: Section[] = [[1, 4, 0, 1.2], [12, 5, 0, 4.91, 2.4], [23, 10, 0, 5.4, 2.65], [31, 12, 0, .1]];
    brush(m, i % 2 ? wine : sapphire, edges.map(([x, y, z, r, d]) => [x * cos(a), y, x * sin(a), r, d]), 1, yAxis);
    wire(m, gold, [[4 * cos(a), 6, 4 * sin(a)], [16 * cos(a), 9, 16 * sin(a)], [30 * cos(a), 13, 30 * sin(a)]], .62, 1, yAxis);
  }
  stone(m, brass, 0, 6, 0, 10, 6, 10);
  stone(m, honey, 0, 9, 0, 7, 5, 7);
  const butterfly = m.branch("opal vessel", [0, 28, 1]);
  butterfly.bone.scale.setScalar(.864);
  brush(butterfly, dark, [[0, -31, 0, .08], [0, -16, 0, 3.33], [0, 1, 0, 4.7], [0, 11, 0, 5.4], [0, 16, 0, 2.9], [0, 17, 0, .1]], 1, zAxis, 14);
  for (let i = 0; i < 7; i++) mountedGem(butterfly, 0, 12 - 5 * i, 4 - .18 * i, 2.72 - .18 * i, 3.15, i % 2 ? rose : frost);
  const wings: Group[] = [];
  for (const side of sides) {
    wire(butterfly, gold, [[side * 1.5, 12, 0], [side * 3, 23, 2], [side * 9, 32, 3], [side * 14, 34, 4]], .58);
    stone(butterfly, rose, side * 14, 34, 4, 1.67, 1.7, 1.58);
    for (const upper of [true, false]) {
      const wing = butterfly.branch((upper ? "upper" : "lower") + side, [side * 2, upper ? 6 : -3, 0]);
      const panel: V[] = upper
        ? [[0, 0, 0], [8, 15, 1], [20, 26, .4], [37, 31, 0], [47, 32, -1], [44, 21, 1], [40, 9, .2], [34, 3, 0], [22, -5, .6], [10, -5, 1]]
        : [[1, 3, 0], [15, 3, 0], [32, 2, 1], [39, -6, 1], [33, -22, 0], [26, -28, 0], [14, -27, 0], [12, -35, 0], [8, -27, 0], [6, -13, 0]];
      wing.leaf(dark, panel, 2.25, side, 28);
      wire(wing, gold, panel.concat([panel[0]]).map(([x, y, z]) => [x, y, z + .8]), .67, side);
      const facets: V[][] = upper ? [
        [[3, 2, 2], [14, 17, 2], [30, 26, 2], [18, 13, 3]],
        [[5, 1, 2], [24, 15, 3], [43, 28, 1], [28, 6, 3]],
        [[7, -2, 2], [22, 1, 2], [29, 5, 3], [24, -2, 2]],
        [[31, 4, 2], [42, 22, 2], [40, 11, 2], [37, 5, 2]],
      ] : [
        [[4, 0, 2], [16, -2, 3], [29, 0, 2], [23, -7, 2]],
        [[4, -2, 2], [19, -8, 3], [23, -22, 1], [12, -18, 2]],
        [[24, -7, 3], [35, -3, 2], [33, -17, 1], [27, -23, 2]],
        [[8, -14, 2], [14, -22, 2], [12, -28, 1], [9, -23, 1]],
      ];
      for (const [i, pane] of facets.entries()) {
        wing.leaf([wine, rose, sapphire, jade][upper ? i : 3 - i], pane, 1.5, side, 13);
        wire(wing, oldGold, pane.concat([pane[0]]).map(([x, y, z]) => [x, y, z + .37]), .45, side);
      }
      if (upper) {
        wing.leaf(shine("#cb8754", .27), [[14, 8, 3], [30, 18, 4], [38, 25, 2], [31, 19, 4], [14, 10, 4]], .86, side, 14);
        wire(wing, gold, [[14, 8, 3.7], [24, 16, 4.3], [39, 27, 2]], .54, side);
        wing.gem(metal("#70b7b8"), [side * 17, 15, 4], [2.15, 4.9, .94], -side * .92, 5);
      } else {
        wire(wing, gold, [[14, -18, 4], [22, -15, 4.6], [27, -9, 4.6]], .53, side);
        wing.gem(shine("#99c7e8", .48), [side * 17, -13, 4.4], [2.75, 4.8, 1.14], side * .25, 6);
      }
      mountedGem(wing, side * (upper ? 33 : 25), upper ? 17 : -13, 3.4, 3.9, 5.2, upper ? frost : honey, -side * .68);
      for (let n = 0; n < 5; n++) stone(wing, n % 2 ? gold : shine("#8fc6ff"), side * (upper ? 13 + 6 * n : 11 + 5 * n), upper ? 18 + 2.64 * n : -20 - .95 * n, 1.8, 1, 1, .85);
      wings.push(wing.close());
    }
  }
  butterfly.close();
  return (t, p) => {
    butterfly.bone.position.set(sin(t * 1.46) * (2 + 1.8 * p), 26 + 1.27 * cos(2 * t) + 5.23 * p, 3 * sin(.91 * t));
    butterfly.bone.rotation.set(-1.04 + .09 * sin(1.71 * t), .12 * cos(t * 1.36), -.08 + .14 * sin(1.74 * t));
    for (const [i, wing] of wings.entries()) {
      const side = i < 2 ? -1 : 1;
      const hind = i % 2;
      const flap = .29 + .138 * cos(t * 2.61 - .34 * hind) + p * (.147 + .304 * sin(9 * t - .53 * hind));
      wing.rotation.set(.04 * cos(t * 2.6), -side * flap, side * (.11 * hind + .043 * cos(t * 3)));
    }
  };
}
