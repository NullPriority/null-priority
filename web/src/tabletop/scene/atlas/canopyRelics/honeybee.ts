import type { Group } from "three";
import { Sculpt, metal, satin, gold, brass, shine, sides, type V } from "../../characters/sculpt.ts";
import {
  type Pose, sin, cos, PI,
  oldGold, honey, sun, frost,
  zAxis, wire, brush, stone, mountedGem,
} from "./craft.ts";

export function honeybee(m: Sculpt): Pose {
  const wax = metal("#b56a28"), jet = metal("#292139"), coal = metal("#524038");
  for (let k = 0; k < 7; k++) {
    const a = k * PI / 3, x = k ? 17 * cos(a) : 0, z = k ? 17 * sin(a) : 0, r = k ? 9.2 : 10.4;
    m.loft(wax, [[.6, r, r, z, x], [3, r, r, z, x], [5, r - .5, r - .5, z, x], [5.4, r - 1.8, r - 1.8, z, x], [4.1, r - 2.6, r - 2.6, z, x]], undefined, undefined, 6, 1);
    stone(m, k % 3 ? honey : brass, x, 3.8, z, r * .68, 1.6, r * .68);
  }
  const bee = m.branch("carapace", [0, 30, 0]);
  bee.bone.scale.setScalar(.851);
  const tail = bee.branch("abdomen", [0, -5, 0]);
  tail.loft(jet, [[-26, .14, .14], [-21, 5, 5], [-16, 9, 7.5], [-8, 11, 9], [-4, 10, 8], [-1, 7, 6], [.5, 1.5, 2]], undefined, undefined, 18, 2);
  for (let i = 0; i < 3; i++) {
    const r = [7.48, 10.54, 11.12][i], y = -18 + 6 * i;
    tail.loft(i === 1 ? brass : wax, [[y - 1, r - .8, r * .77], [y, r, r * .86], [y + 3.8, r + .38, r * .79]], undefined, undefined, 18, 1);
    tail.bezel(gold, [0, y + 1, 0], r, r * .83, .59, [PI / 2, 0, 0], 19);
    mountedGem(tail, 0, y + 1.2, r * .88, 2.45, 2.98, i === 1 ? frost : honey);
  }
  tail.close();
  stone(bee, jet, 0, 2, 0, 11.8, 10, 9);
  bee.leaf(gold, [[-8, 1, 4], [-9, 7, 4], [0, 12, 5], [9, 7, 4], [8, 1, 4], [0, -7, 7]], 4.92, 1, 19);
  mountedGem(bee, 0, 2, 10, 5.83, 8.1, shine("#5ad4c5", .44));
  bee.gem(frost, [-1, 3, 12.4], [1.8, 3.36, .38], -.15, 5);
  const head = bee.branch("coronet", [0, 15, 0]);
  stone(head, coal, 0, -.6, 0, 8.3, 7, 6);
  const wings: Group[] = [], legs: Group[] = [];
  for (const side of sides) {
    stone(head, jet, 6.35 * side, .4, 3.8, 3.76, 4.88, 2.43);
    stone(head, sun, 6.31 * side, 2.59, 5.8, 1.06, .81, .68);
    wire(head, oldGold, [[side * 2, 5, 0], [side * 9, 13, 1], [side * 14, 10, 2]], .71);
    stone(head, gold, 14 * side, 10, 2, 1.2, 1.2, 1.2);
    head.leaf(brass, [[0, 2, 3], [4, 4, 4], [9, 8, 1], [7, 1, 6], [0, .3, 4]], 1.57, side, 14);
    for (let i = 0; i < 3; i++) {
      const leg = bee.branch("tarsus" + side + "-" + i, [side * 7, 7 - i * 5, -2]);
      const k = 11 - i * 10;
      brush(leg, jet, [[1, 0, 0, 1], [7, k * .46, -1, 1.46], [11, k, -2, 1.25], [12, k * 1.68, -4, .77], [15, k * 1.76, -5, .27]], side, zAxis, 7);
      stone(leg, gold, side * 11, k, -2, 1.54, 1.25, 1.32);
      legs.push(leg.close());
    }
    for (let j = 0; j < 2; j++) {
      const wing = bee.branch("forewing" + side + "-" + j, [side * 8, 5 - 6 * j, 3]);
      const contour: V[] = j === 0
        ? [[.5, 0, 0], [13, 13, 1], [29, 24, 0], [40, 22, -2], [40, 16, -2], [36, 10, -1], [21, 4, 0], [3, 0, 0]]
        : [[0, 0, 0], [18, 4, .9], [33, 6, .8], [36, 0, 1], [26, -9, 1], [12, -7, .8]];
      wing.leaf(j ? satin("#97bdbe") : metal("#dce6db"), contour, 1.03, side, 23);
      wire(wing, gold, contour.concat([contour[0]]), .65, side);
      if (!j) {
        wing.leaf(satin("#609693"), [[6, 6, 1], [12, 13, 1.5], [23, 18, 1.23], [35, 19, .9], [14, 8, 1.4]], .78, side, 14);
        wire(wing, oldGold, [[8, 5, 2.1], [17, 14, 2.15], [36, 20, 1.6]], .63, side);
        for (let n = 0; n < 4; n++) stone(wing, n % 2 ? gold : honey, side * (24 + n * 4), 21 - 1.03 * n, 1, 1.24, 1.21, .71);
      }
      const lattice: V[][] = j ? [
        [[1, 1, 1], [18, .3, 2], [28, -4, 2], [32, -4, 1]], [[18, 0, 2], [15, -6, 2]], [[26, -2, 2], [29, 4, 1]],
      ] : [
        [[3, 1, 2], [15, 9, 2.1], [27, 14, 1.5], [38, 22, -.6]], [[13, 11, 2], [23, 12, 1], [26, 8, 1]], [[27, 15, 1], [26, 21, .3]], [[30, 16, 1], [35, 12, .4]],
      ];
      for (const curve of lattice) wire(wing, brass, curve, .44, side);
      wings.push(wing.close());
    }
  }
  head.gem(gold, [0, 6, 4], [4.1, 7.2, 2], 0, 5); mountedGem(head, 0, 5.6, 6, 2.75, 4.16, honey);
  head.close(); bee.close();
  return (t, p) => {
    const oscillation = sin(t * 19);
    bee.bone.position.set(sin(2 * t) * (2 + p * 1.8), 28 + 4.48 * p + 1.39 * oscillation, 1 + sin(2.71 * t) * 4);
    bee.bone.rotation.set(-1.14 + .08 * oscillation, .084 * cos(t * 1.4), .34 + .22 * sin(t * 1.28) + .11 * p);
    tail.bone.rotation.x = .13 + .14 * cos(t * 2.5);
    head.bone.rotation.y = .18 * sin(t * 2.48);
    for (const [i, wing] of wings.entries()) {
      const side = i < 2 ? -1 : 1, back = i % 2;
      const angle = t * 17.84 - .47 * back;
      wing.rotation.set(.056 * cos(angle), -side * (.49 + (.28 + p * .31) * sin(angle)), side * (.08 - .23 * back + .073 * sin(angle - .6)));
    }
    for (const [i, leg] of legs.entries()) leg.rotation.z = (.09 + .06 * p) * cos(t * 4 + i * 1.36);
  };
}
