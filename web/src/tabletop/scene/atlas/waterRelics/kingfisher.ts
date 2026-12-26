import {
  gold,
  brass,
  ink,
  metal,
  shine,
  satin,
  sides,
  type Sculpt,
  type V,
} from "../../characters/sculpt.ts";
import { sin, cos, teal, amber, aqua, jade, nacre, seq, finish, bead, band, rail, scute, droplet } from "../waterRelicCraft.ts";

export function kingfisher(m: Sculpt) {
  const root = satin("#664432"),
    blue = metal("#1866a5"),
    orange = satin("#df7434");
  // The old branch counterbalances the bird's long bill.
  m.sweep(
    root,
    [
      [-39, 4, 26, 3],
      [-26, 9, 19, 7],
      [-8, 11, 11, 7],
      [15, 9, 4, 5],
      [31, 8, -8, 3],
      [42, 16, -19, 0.4],
    ],
    1,
    12,
    [0, 1, 0],
  );
  m.sweep(
    root,
    [
      [19, 8, 1, 4],
      [37, 10, 4, 2],
      [44, 15, 7, 0.3],
    ],
    1,
    10,
    [0, 1, 0],
  );
  for (const [x, y, z] of [
    [-30, 10, 18],
    [29, 10, -6],
    [39, 12, 5],
  ]) {
    for (let i = 0; i < 3; i++) {
      const a = i * 1.45;
      const leaf = (u: number, v: number): V => [x + u * cos(a) - v * sin(a), y + u * 0.22, z + u * sin(a) + v * cos(a)];
      scute(m, i % 2 ? jade : satin("#a3b45e"), [leaf(0, 0), leaf(7, -3), leaf(14, 0), leaf(7, 3)], 1.4, 13);
    }
  }
  for (const d of [-1, 1, 4]) {
    rail(m, d === 4 ? brass : satin("#a97653"), 0.63, [
      [-39, 7, 25 + d],
      [-26, 15, 19 + d],
      [-8, 18, 11 + d],
      [15, 13, 4 + d],
      [27, 11, -7 + d],
    ]);
  }
  for (const k of [-1, 1]) {
    for (let i = 0; i < 6; i++)
      bead(
        m,
        i % 2 ? jade : satin("#7f9f4e"),
        [k * (18 + 1.4 * i), 15 - i * 0.47, 6 - k * 12 + cos(i) * 1.2],
        1.6 + (i % 3) * 0.39,
      );
  }
  const perch = m.branch("river-guard", [0, 17, 8]);
  perch.bone.rotation.y = 0.49;
  for (const k of sides) {
    perch.sweep(
      brass,
      [
        [6, 11, -3, 1.65],
        [6, 4, -2, 1.38],
        [7, 1, 0, 1.31],
      ],
      k,
      8,
    );
    for (const j of [-1, 0, 1])
      rail(perch, gold, 0.61, [
        [k * 7, 1, 0],
        [k * (7 + j), 0.4, 2],
        [k * (7 + 2 * j), -1, 5],
      ]);
  }
  const bird = perch.branch("breast", [0, 6, -1]);
  bird.sweep(
    blue,
    [
      [0, 2, -25, 3, 2],
      [0, 9, -14, 11, 10],
      [0, 15, 0, 14, 14],
      [0, 19, 9, 10, 9],
      [0, 23, 13, 5, 6],
    ],
    1,
    19,
    [0, 1, 0],
  );
  bird.oval(orange, [0, 11, 8], [10.9, 11, 10], [-0.22, 0, 0]);
  bird.oval(nacre, [0, 19, 12], [10, 6, 9], [0.24, 0, 0]);
  band(bird, brass, 16, 12.9, 0.79, 16);
  const head = bird.branch("crowned-kingfisher", [0, 25, 11]);
  head.oval(blue, [0, 2, 1], [14.2, 12.3, 14.7], [0, 0, 0], 20, 13);
  head.oval(teal, [0, 8, -2], [12, 8, 13.2], [0, 0, 0], 18, 12);
  head.sweep(
    ink,
    [
      [0, 0, 10, 5.2, 3.7],
      [0, 0.35, 17, 3.9, 3],
      [0, -1, 28, 2, 1.8],
      [0, -2, 37, 0.17, 0.12],
    ],
    1,
    12,
    [0, 1, 0],
  );
  head.sweep(
    brass,
    [
      [0, -2.3, 9, 4.6, 2],
      [0, -2.4, 17, 3.7, 1.66],
      [0, -2.4, 29, 1.35, 0.56],
      [0, -2.1, 36, 0.13, 0.1],
    ],
    1,
    10,
    [0, 1, 0],
  );
  rail(head, metal("#9fb9cb"), 0.48, [
    [0, 5.5, 9],
    [0, 3.3, 17],
    [0, 1.1, 25],
    [0, -1.1, 34],
  ]);
  for (const k of sides) {
    head.sweep(
      orange,
      [
        [12, -2, -7, 2],
        [13, 1, -1, 4],
        [10, 5, 5, 3],
        [5, 4, 14, 1],
      ],
      k,
      12,
      [0, 1, 0],
    );
    head.sweep(
      nacre,
      [
        [9, 0, -13, 1],
        [13, 3, -7, 3],
        [12, 5, -1, 1],
      ],
      k,
      10,
      [0, 1, 0],
    );
    const eye: V = [k * 9.5, 7, 9];
    bead(head, gold, eye, 3.24);
    bead(head, ink, [k * 9.7, 7.56, 9.97], 2.74);
    bead(head, shine("#fffde5"), [k * 9.54, 9.46, 10.94], 0.83);
    for (const j of seq(3)) {
      const x = 3 + j * 2.8;
      head.sweep(
        j === 1 ? aqua : jade,
        [
          [x, 13, 5 - j * 3, 1.4],
          [x, 14, -2 - j * 3, 1.66],
          [x + 1.4, 10, -12 - j * 2, 0.3],
        ],
        k,
        7,
        [0, 1, 0],
        2,
      );
    }
  }
  for (const i of [-2, -1, 0, 1, 2]) {
    head.sweep(
      i % 2 ? teal : metal("#27a8b1"),
      [
        [i * 3, 14.8, -2, 1.65, 0.89],
        [i * 3.8, 16.3, -9, 2.4, 1.3],
        [i * 4.15, 16, -16, 1.71, 0.9],
        [i * 5, 16.3 - 1.1 * Math.abs(i), -21 + 1.7 * Math.abs(i), 0.11, 0.08],
      ],
      1,
      8,
      [0, 1, 0],
      2,
    );
    bead(head, i % 2 ? aqua : amber, [i * 3.8, 17.3, -9], 0.89);
  }
  droplet(head, [0, 15.7, 0], 2.4, amber);
  head.close();
  const wings = sides.map((k) => {
    const w = bird.branch("kingfisher-wing-" + k, [k * 9, 21, 3]);
    w.sweep(
      teal,
      [
        [0, -3, 5, 5],
        [5, -3, 0, 7, 5],
        [7, -4, -8, 6, 5],
        [4, -8, -21, 1],
      ],
      k,
      11,
      [0, 1, 0],
    );
    for (let i = 0; i < 6; i++) {
      const x = 1 + 2.04 * i,
        y = 2 - 0.72 * i,
        z = -36 + i * 2.38;
      w.sweep(
        i % 2 ? blue : metal("#194270"),
        [
          [x, y, -2, 1.9, 1.25],
          [x + 2, y - 3, -10, 3.1, 1.45],
          [x + 2, y - 6, -19, 2.7, 1.5],
          [x + 2.3 + i * 0.43, y - 9, z, 0.2],
        ],
        k,
        9,
        [0, 1, 0],
        2,
      );
      rail(w, i % 2 ? aqua : gold, 0.46, [
        [k * x, y + 1, 0],
        [k * (x + 2), y - 1, -10],
        [k * (x + 1), y - 5, -18],
      ]);
      w.sweep(
        i % 2 ? metal("#194a78") : metal("#247c91"),
        [
          [x, y + 1, -5, 1.6],
          [x + 1.8, y - 1, -11, 2.18, 1.6],
          [x + 2, y - 3.1, -15, 0.31, 0.41],
        ],
        k,
        7,
        [0, 1, 0],
        2,
      );
      droplet(w, [k * (x + 2), y - 0.61, -8], 0.86, i % 2 ? nacre : teal);
    }
    return { sign: k, joint: w.close() };
  });
  const tail = bird.branch("kingfisher-tail", [0, 6, -15]);
  for (const k of [-2, -1, 0, 1, 2]) {
    tail.sweep(
      k % 2 ? blue : jade,
      [
        [k * 2, 0, 0, 2.2],
        [k * 3, 0.2, -14, 3.1, 1.2],
        [k * 4, -2, -25 + 2 * Math.abs(k), 0.6],
      ],
      1,
      8,
      [0, 1, 0],
    );
  }
  tail.close();
  bird.close();
  perch.close();
  return finish(m, [1301, 768], 75, (t, p) => {
    bird.bone.rotation.x = 0.043 * sin(t * 2.6) + 0.069 * p;
    head.bone.rotation.set(0.19 * sin(t * 1.72) - 0.27 * p, 0.11 + 0.23 * sin(t * 0.94) + 0.31 * p, 0.16 * cos(t * 1.35));
    for (const { sign, joint } of wings)
      joint.rotation.set(-0.065 * p, -sign * (0.05 + 0.59 * p), sign * (0.079 * sin(t * 2.28) + 0.52 * p));
    tail.bone.rotation.set(0.09 * sin(t * 2.27) - 0.12 * p, 0.13 * cos(t * 1.47), 0);
  });
}
