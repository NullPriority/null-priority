import type { Group } from "three";
import { Sculpt, metal, gold, brass, shine, sides, tau, type V } from "../../characters/sculpt.ts";
import {
  type Pose, sin, cos, PI,
  oldGold, bronze, dark, jade, honey, sun,
  yAxis, xAxis, wire, brush, stone, footRing, mountedGem, plinth,
} from "./craft.ts";

export function seedLantern(m: Sculpt): Pose {
  // A split copper root supports the eye of the lantern. The lampshade,
  // stamens and pendant each pivot about their own suspension point.
  plinth(m, 27, metal("#274840"));
  // Gold struts and pierced leaf guards on the lacquer stand.
  for (let i = 0; i < 11; i++) {
    const a = i * tau / 11;
    m.oval(i % 2 ? gold : jade, [21 * cos(a), 6.3, 21 * sin(a)], [2.7, 1.5, 2.7], [0, a, 0], 8, 5);
  }
  for (const side of sides) {
    brush(m, bronze, [[4, 4, 9, 4], [23, 7, 4, 5.5], [32, 15, -7, 3.9], [32, 39, -22, 2.4], [16, 57, -27, 2.6], [0, 60, -25, 2]], side);
    wire(m, gold, [[6, 9, 11], [21, 11, 5], [29, 17, -5], [30, 38, -20], [16, 58, -24], [0, 62, -24]], .93, side);
    brush(m, jade, [[26, 29, -15, 1.4], [37, 33, -22, 4.3, 2.2], [43, 43, -23, .12]], side);
    wire(m, gold, [[26, 29, -13], [37, 35, -19], [42, 42, -21]], .64, side);
    wire(m, oldGold, [[5, 6, 8], [10, 6, 17], [18, 7, 14], [27, 14, 5], [29, 31, -12]], 1.08, side);
    for (let i = 0; i < 3; i++) {
      const z = -17 + i * 4;
      m.bezel(i % 2 ? gold : jade, [32 * side, 33 - i * 4.8, z], 3.75, 3.22, .69, [.82, 0, .51 * side], 12);
    }
    for (let k = 0; k < 3; k++) {
      const a = -1 + k * .92;
      brush(m, metal(k === 1 ? "#509a6e" : "#397657"), [[12, 6, 12, 1], [23 + 9 * sin(a), 9, 16 + 9 * cos(a), 5.6, 1.9],
        [34 + 15 * sin(a), 12 + 5 * k, 18 + 15 * cos(a), .1]], side, yAxis);
      wire(m, oldGold, [[12, 7, 12], [23 + 9 * sin(a), 11, 16 + 9 * cos(a)], [34 + 15 * sin(a), 13 + 5 * k, 18 + 15 * cos(a)]], .58, side, yAxis);
    }
  }
  m.bezel(gold, [0, 59, -25], 5.4, 5.4, 1.28, [0, .16, 0], 16);
  const lantern = m.branch("pendulum", [0, 59, -23]);
  // The forward draw of the supporting roots keeps the entire amber cell visible.
  wire(lantern, gold, [[0, 0, 0], [0, -4, 6], [0, -7, 9]], 1.08, 1, xAxis);
  const glass = lantern.branch("enamel", [0, -9, 11]);
  glass.loft(metal("#205359"), [[-4, 18, 18], [-3, 20, 20], [1, 14, 14], [3, 9, 9], [6, 3, 3], [8, 1, 1]],
    (v, a, u) => { v.y += sin(8 * a) * 1.45 * (1 - u); }, undefined, 32, 2);
  glass.loft(shine("#ff9e2b", .41), [[-31, 7, 7], [-28, 13, 13], [-18, 17, 17], [-10, 16, 16], [-4, 13, 13]],
    undefined, (_, v) => .59 + .82 * sin(PI * v), 24, 2);
  for (const [y, r] of [[-4, 18], [-6, 14], [-27, 14], [-31, 8], [2, 11]]) footRing(glass, r, y, gold, .77);
  const petals: Group[] = [];
  for (let i = 0; i < 8; i++) {
    const a = i * tau / 8;
    const at = (r: number, y: number): V => [r * sin(a), y, r * cos(a)];
    wire(glass, dark, [at(15, -4), at(17.5, -13), at(16.6, -20), at(12, -28), at(6, -32)], 1.17, 1, xAxis);
    wire(glass, gold, [at(16, -4), at(18.5, -13), at(17.6, -20), at(13, -28)], .48, 1, xAxis);
    wire(glass, gold, [at(3, 5.7), at(9, 4), at(14, 1.35), at(20, -2.4)], .85, 1, yAxis);
    wire(glass, brass, [at(8, 3.7), at(10, 5), at(14, 4.4), at(17, -.8)], .6, 1, yAxis);
    stone(glass, sun, ...at(14, 2.2), 1.36, 1.36, 1.36);
    stone(glass, jade, ...at(20, -2.8), 1.56, 1.44, 1.56);
    const petal = glass.branch("calyx-" + i, at(8, -29));
    petal.leaf(metal(i % 2 ? "#318064" : "#458864"), [[-1, 0, 1], [-4, 7, 7], [-3, 14, 11], [0, 19, 13], [3, 14, 11], [4, 7, 7], [1, 0, 1]], 1.3, 1, 14);
    wire(petal, gold, [[0, 0, 3], [0, 8, 10], [0, 18, 14]], .61);
    mountedGem(petal, 0, 9, 11, 2.1, 3.5, honey);
    petals.push(petal.close());
  }
  const pendant = glass.branch("bell", [0, -32, 0]);
  stone(pendant, gold, 0, -1, 0, 4, 2.4, 4);
  pendant.loft(shine("#aaff82", .78), [[-10, .18, .18], [-4, 2.7, 2.7], [-2, .55, .55]], undefined, undefined, 9, 2);
  pendant.close(); glass.close(); lantern.close();
  const lights = Array.from({ length: 3 }, (_, i) => {
    const dot = m.branch("mote-" + i);
    stone(dot, shine("#dafa72", .92), 0, 0, 0, 1.24, 1.22, 1.25);
    return dot.close();
  });
  return (t, p) => {
    lantern.bone.rotation.set(-.35 + .063 * sin(1.9 * t) - .134 * p, .11 * sin(t), .127 * sin(2.2 * t) + p * .19 * sin(4.15 * t));
    pendant.bone.rotation.z = -.16 * sin(2.2 * t - .9) - .29 * p * sin(4 * t - 1.1);
    glass.bone.rotation.y = .25 * sin(.79 * t) + .48 * p;
    for (const [i, petal] of petals.entries()) petal.rotation.set(.068 + p * (.69 + .07 * sin(4 * t + i)), i * tau / 8, 0, "YXZ");
    for (const [i, dot] of lights.entries()) {
      const a = t * 1.1 + i * 1.51;
      dot.position.set((28 + 13 * p) * cos(a), 22 + 10 * sin(a * 3) + 16 * p, (28 + 13 * p) * sin(a));
      dot.scale.setScalar(.6 + .23 * sin(a * 5) + .56 * p);
    }
  };
}
