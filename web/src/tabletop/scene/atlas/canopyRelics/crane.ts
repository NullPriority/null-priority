import type { Group } from "three";
import { Sculpt, metal, satin, gold, brass, sides, tau, type V } from "../../characters/sculpt.ts";
import {
  type Pose, sin, cos,
  oldGold, honey, silk, pearl, inkstone,
  yAxis, wire, brush, stone, mountedGem, fold,
} from "./craft.ts";

export function crane(m: Sculpt): Pose {
  const red = metal("#742645"), pink = satin("#df919d"), lilac = satin("#886887");
  // Five swept petals and inset pearl stamens sit directly on the bridge.
  for (let i = 0; i < 5; i++) {
    const a = i * tau / 5 + .26;
    brush(m, i % 2 ? red : metal("#633550"), [[0, 2.9, 0, 1], [13 * cos(a), 4, 13 * sin(a), 7, 2.65], [23 * cos(a), 6, 23 * sin(a), 9, 2.45],
      [28 * cos(a), 8, 28 * sin(a), .23, 1.1]], 1, yAxis, 13);
    wire(m, gold, [[0, 5, 0], [14 * cos(a), 6.72, 14 * sin(a)], [25 * cos(a), 9, 25 * sin(a)]], .54, 1, yAxis);
    stone(m, honey, 8 * cos(a), 8.8, 8 * sin(a), 1.6, 1.3, 1.7);
  }
  stone(m, gold, 0, 6.3, 0, 8, 3.35, 8);
  const bird = m.branch("paper crane", [0, 24, 0]);
  bird.bone.scale.setScalar(.94);
  for (const s of sides) {
    fold(bird, silk, [0, -6, -21], [0, -4, 16], [s * 11, 4, 5], [s * 8, 3, -10]);
    fold(bird, pink, [s * 8, 3, -10], [s * 11, 4, 5], [0, 10, 11], [0, 13, -8]);
    fold(bird, silk, [0, 13, -8], [s * 8, 3, -10], [0, -6, -21], [0, -3, -18]);
    wire(bird, oldGold, [[s * 8, 3, -10], [s * 11, 4, 5], [0, 10, 11]], .65);
    const tail = bird.branch("split tail" + s, [0, 1, -15]);
    fold(tail, silk, [0, -6, 2], [s * 7, 1, 3], [s * .56, 12, -29], [s * .12, 13, -31]);
    fold(tail, lilac, [s * 7, 1, 3], [0, 7, 4], [0, 13, -31], [s * .56, 12, -29]);
    wire(tail, gold, [[0, 7, 4], [s * .55, 13, -30]], .41);
    tail.close();
  }
  const wings: Group[] = [], tips: Group[] = [];
  for (const s of sides) {
    const wing = bird.branch("shoulder" + s, [s * 5, 5, 1]);
    const a: V = [0, 0, 10], b: V = [s * 6, 2, -17], c: V = [s * 22, 4, -13], d: V = [s * 22, 4, 7];
    fold(wing, silk, a, b, c, d);
    fold(wing, pearl, a, b, [s * 17, 7, -12], [s * 14, 7, 1]);
    fold(wing, lilac, b, c, [s * 18, 5, -7], [s * 16, 7, -11]);
    wire(wing, gold, [[0, .4, 10], [s * 12, 8, 1], [s * 21, 5, -1]], .68);
    wire(wing, red, [a, d], .56);
    fold(wing, gold, [s * 7, 4.5, -13], [s * 9, 4.7, -12], [s * 11, 8, -4], [s * 8, 8, -3]);
    for (let m = 0; m < 4; m++) wire(wing, m === 0 ? red : oldGold, [[s * (2 + m), 1 + m * .68, 8 - m], [s * (12 + m * 2), 6.6 - m * .42, -3 - m], [s * (19 + m), 5.1, -12]], .37);
    const tip = wing.branch("outer flight feather" + s, [s * 22, 4, -3]);
    fold(tip, silk, [0, 0, -10], [s * 23, .9, -20], [s * 20, .3, -13], [0, 0, 10]);
    fold(tip, pink, [0, .1, -10], [0, .1, 8], [s * 8, 2, 2], [s * 3, 2, -12]);
    fold(tip, pearl, [s * 3, 2, -12], [s * 8, 2, 2], [s * 17, 2, -11], [s * 21, 1, -19]);
    wire(tip, gold, [[0, 1, 9], [s * 11, 2, -3], [s * 22, 1, -18]], .6);
    for (let j = 0; j < 3; j++) stone(tip, j === 1 ? red : honey, s * (3 + 4 * j), 2.5 - j * .08, -2 - j * 2, 1.01, 1, 1.01);
    tips.push(tip.close()); wings.push(wing.close());
  }
  const neck = bird.branch("neck", [0, 1, 12]);
  fold(bird, gold, [0, 11, -8], [-3, 10, -4], [0, 12, 9], [3, 10, -4]);
  mountedGem(bird, 0, 13, -1, 2.67, 3.21, honey);
  for (const s of sides) {
    fold(neck, silk, [0, -3, 1], [s * 6, 1, -5], [s * 2.4, 25, 15], [0, 26, 18]);
    fold(neck, s === 1 ? silk : pearl, [s * 6, 1, -5], [0, 6, -6], [0, 25, 13], [s * 2.4, 25, 15]);
    wire(neck, oldGold, [[s * 4, 1, 1], [s * 2, 24, 15]], .48);
  }
  const bill = neck.branch("bill", [0, 25, 14]);
  for (const s of sides) {
    fold(bill, pearl, [0, 0, -3], [s * 4, .1, 3], [s * 2, -5, 12], [0, -6, 13]);
    fold(bill, red, [s * 4, 0, 3], [0, 4, -3], [0, 4, 4], [s * 3, -4, 9]);
    fold(bill, brass, [0, -6, 10], [s * 2, -4, 9], [s * .17, -13, 20], [0, -14, 21]);
    stone(bill, inkstone, s * 3.35, -.17, 5.7, 1.03, 1.2, 1.15);
  }
  stone(bill, red, 0, 4.8, 2, 2.4, 1.26, 3.58);
  wire(neck, gold, [[0, 1, 6], [0, 18, 13], [0, 22, 15]], .58);
  bill.close(); neck.close(); bird.close();
  return (t, p) => {
    const beat = sin(t * 3.65);
    bird.bone.position.set(1.8 * sin(t * 1.2), 23 + 7.2 * p + sin(t * 1.83) * 1.86, 5.4 + 2.4 * cos(1.46 * t));
    bird.bone.rotation.set(.059 + .021 * beat, -.97 + .11 * sin(t * 1.5) + .15 * p, -.076 * sin(1.32 * t));
    neck.bone.rotation.set(.16 + .11 * sin(t * 1.97) + p * .056, .104 * sin(t * 1.57) - .18 * p, 0);
    bill.bone.rotation.set(.187 * sin(t * 2.8 + .73), .126 * cos(2 * t), 0);
    for (const [i, wing] of wings.entries()) {
      const side = sides[i];
      const stroke = .281 + .105 * beat + .444 * p * sin(t * 5.4);
      wing.rotation.set(.077 * beat, side * (.07 + .088 * beat), side * stroke);
      tips[i].rotation.z = side * (.11 + .18 * sin(t * 3.65 - .9) + .225 * p * sin(t * 5.4 - 1));
    }
  };
}
