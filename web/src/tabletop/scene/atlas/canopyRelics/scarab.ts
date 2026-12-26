import type { Group } from "three";
import { Sculpt, metal, gold, brass, shine, sides, tau, type V } from "../../characters/sculpt.ts";
import {
  type Pose, sin, cos, PI,
  oldGold, jade, honey, sun, frost,
  zAxis, wire, brush, stone, mountedGem, plinth,
} from "./craft.ts";

export function scarab(m: Sculpt): Pose {
  // Inset sunstone and two enamel wing cases on a low basalt shrine.
  plinth(m, 26, metal("#193546"), 8);
  for (const side of sides) {
    for (let i = 0; i < 3; i++) {
      const h = 10 + 5 * i;
      m.gem(oldGold, [side * (16 + i * 6), h, -11 + i * 7], [5, h - 1, 4], -.28 * side, 5);
      m.gem(jade, [side * (16 + i * 6), h + 2, -7 + i * 7], [3.5, h * .62, 2], -.28 * side, 5);
    }
  }
  const body = m.branch("lapis guardian", [0, 31, 3]);
  body.bone.scale.setScalar(.949);
  const lapis = metal("#184471"), edge = metal("#75cbc2");
  body.loft(metal("#14273b"), [[-32, 2, 3], [-29, 10, 5], [-16, 16, 7], [-1, 15, 8], [9, 11, 7], [15, 5, 4], [16, .1, .1]], undefined, undefined, 22, 2);
  body.leaf(gold, [[-11, 4, 5], [-9, 13, 4], [0, 17, 4], [10, 13, 4], [11, 5, 6], [0, -3, 8]], 2.5, 1, 22);
  mountedGem(body, 0, 7, 9, 7, 8, frost);
  const face = body.branch("mandibles", [0, 13, 0]);
  face.loft(lapis, [[-1, 8, 5], [3, 9, 5], [9, 6, 3], [10, .2, .2]], undefined, undefined, 14, 2);
  const fans: Group[] = [], shells: Group[] = [], pins: Group[] = [];
  for (const side of sides) {
    for (let i = 0; i < 3; i++) {
      const leg = body.branch("leg-" + side + "-" + i, [side * 10, 3 - i * 11, -3]);
      const knee = 12 - i * 9;
      brush(leg, brass, [[0, 0, 0, 1.3], [9, knee, -2, 1.58], [11, knee + 1, -3, 1.22], [15, knee * 1.32, -5, .9], [18, knee * 1.72, -7, .24]], side, zAxis, 7);
      stone(leg, edge, side * 10, knee, -2, 1.93, 1.91, 1.88);
      pins.push(leg.close());
    }
    stone(face, shine("#93eee6", .77), side * 5.7, 4.5, 4, 1.93, 2.17, 1.57);
    brush(face, gold, [[2, 1, 1, 1.71], [10, 7, 2, 1.86], [12, 15, 2, 1.44], [8, 18, 2, .32]], side);
    wire(face, edge, [[4, 1, 1], [9, 5, 4], [12, 8, 4]], .63, side);
    const fin = body.branch("sun-fan-" + side, [side * 10, 1, -1]);
    // Etched shafts follow the convex primary feathers, which share a spar.
    for (let i = 0; i < 7; i++) {
      const length = 40 - i * 2.46, dy = 23 - i * 7.65;
      const outline: V[] = [[.8, -1, 0], [11, dy * .22 + 2, 1], [length * .76, dy * .72 + 3, .34], [length, dy, 0], [length * .78, dy * .73 - 3.1, -.2], [14, dy * .31 - 3, 0]];
      fin.leaf(i % 2 ? edge : lapis, outline, 1.29, side, 17);
      wire(fin, oldGold, [[2, 0, 1], [length * .54, dy * .39 + 1, 2], [length * .83, dy * .74, 1.5], [length, dy, .4]], .72, side);
      wire(fin, gold, [[length * .7, dy * .51, 1.95], [length * .84, dy * .75, 2], [length * .97, dy * .94, .9]], .42, side);
      fin.gem(i % 2 ? frost : honey, [side * length * .77, dy * .68, 2.15], [1.48, 2.8, .71], -side * (PI * .5 - Math.atan2(dy, length)), 4);
    }
    fin.leaf(gold, [[1, 4, 1], [10, 9, 4], [19, 6, 2], [15, -6, 4], [4, -11, 1]], 2, side, 18);
    mountedGem(fin, side * 11, 1, 6, 4.1, 6.3, jade, side * .44);
    fans.push(fin.close());
    const caseWing = body.branch("wing-case-" + side, [3 * side, 0, 5]);
    caseWing.leaf(gold, [[0, -3, 3], [10, 1, 1], [15, -13, -1], [11, -25, -1], [1, -33, -3]], 6, side, 26);
    caseWing.leaf(metal("#128981"), [[1, -5, 5], [9, -2, 4], [13, -13, 2], [10, -24, 2], [2, -29, 1]], 5.2, side, 24);
    for (let i = 0; i < 3; i++) wire(caseWing, i === 1 ? gold : lapis, [[4 + i * 2, -5, 8.5], [5 + i * 2, -14, 8.73], [3 + i, -26, 4]], .52, side);
    shells.push(caseWing.close());
  }
  for (let i = 0; i < 4; i++) {
    const top = -6 - i * 5;
    body.leaf(i % 2 ? jade : lapis, [[-7, top, 6], [0, top - 1, 8], [7, top, 6], [3, top - 4, 6], [0, top - 5, 7], [-3, top - 4, 6]], 1.15, 1, 12);
    wire(body, gold, [[-6, top, 7], [0, top - 2, 8.62], [6, top, 7]], .56);
    body.gem(i % 2 ? frost : honey, [0, top - 1, 8.7], [1.45, 2.06, .57], 0, 4);
  }
  const disk = body.branch("sun", [0, 37, 2]);
  disk.bezel(oldGold, [0, 0, 0], 12, 12, 1.21, [0, 0, 0], 24);
  disk.bezel(gold, [0, 0, .83], 10.7, 10.7, .5, [0, 0, 0], 24);
  stone(disk, metal("#de6822"), 0, 0, 0, 10, 10, 6);
  stone(disk, honey, 0, 0, 3, 8, 8, 5);
  disk.gem(sun, [-2, 2, 8.1], [2, 4, .7], -.34, 5);
  for (let i = 0; i < 10; i++) {
    const a = i * tau / 10;
    disk.gem(i % 2 ? gold : honey, [13.1 * sin(a), 13.1 * cos(a), .38], [.77, 2.47, .64], -a, 4);
  }
  disk.close(); face.close(); body.close();
  return (t, p) => {
    body.bone.position.y = 31 + sin(t * 1.89) * 1.7 + p * 8.2;
    body.bone.rotation.set(-1.11 + .051 * sin(t * 2), .067 * sin(1.65 * t), .045 * sin(1.13 * t) + p * .11);
    face.bone.rotation.x = .08 * sin(t * 2.63) - p * .17;
    disk.bone.position.y = 35 + p * 2;
    disk.bone.rotation.z = t * .27 + p * .43;
    disk.bone.scale.setScalar(.82 + p * .19);
    for (const [i, wing] of fans.entries()) {
      const side = sides[i];
      wing.rotation.set(.04 * sin(3 * t), -side * (.31 + .11 * sin(2 * t) + .27 * p * sin(t * 6)), side * (-.57 + p * .77 + .037 * sin(t * 2.7)), "ZXY");
      shells[i].rotation.set(-.09 * p, -.28 * p * side, .26 * p * side);
    }
    for (const [i, pin] of pins.entries()) pin.rotation.z = .064 * sin(2 * t + i * 3.12) + p * .22 * cos(4 * t + i * .88);
  };
}
