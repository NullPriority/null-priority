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

import { sin, cos, PI, teal, lapis, amber, aqua, jade, nacre, frost, rounded, seq, frame, finish, bead, band, rail, scute, droplet, plinth } from "./waterRelicCraft";
import { pagoda, galleon } from "./waterStructures";

export function buildWaterRelic(world: World): TableRelic {
  const m = frame(world);
  switch (world) {
    case "reef":
      return turtle(m);
    case "jade":
      return kingfisher(m);
    case "lido":
      return wheel(m);
    case "glacier":
      return wyrm(m);
    case "paper":
      return pagoda(m);
    case "voyage":
      return galleon(m);
    default:
      return moon(m);
  }
}

// The outer stamen hinges are tangent to the chalice, so the petals open
// away from the pearl instead of collapsing through it when it rises.
function moon(m: Sculpt) {
  plinth(m, 31);
  m.loft(
    teal,
    [
      [8, 8, 8],
      [9, 12, 12],
      [12, 8, 8],
      [18, 6, 6],
      [19, 1, 1],
    ],
    undefined,
    undefined,
    24,
    1,
  );
  band(m, gold, 13, 8.31, 0.68);
  band(m, teal, 10.3, 15.2, 1.12);
  for (const i of seq(18)) {
    const a = (i * tau) / 18;
    rail(m, i % 2 ? aqua : gold, 0.56, [
      [sin(a) * 4, 18, cos(a) * 4],
      [sin(a) * 8, 13, cos(a) * 8],
      [sin(a) * 15, 10, cos(a) * 15],
    ]);
    if (i % 2 === 0) bead(m, brass, [sin(a) * 15, 10, cos(a) * 15], 2.57);
  }
  const petals = seq(9).map((i) => {
    const a = (i * tau) / 9;
    const cradle = m.branch("chalice-rib-" + i, [sin(a) * 15, 10, cos(a) * 15]);
    cradle.bone.rotation.y = a;
    const petal = cradle.branch("moon-petal-" + i);
    const contour: V[] = [
      [0, 0, -2],
      [-6, 0.2, 7],
      [-8.6, 2.4, 18],
      [-5, 6, 25],
      [0, 11, 33],
      [5, 6, 25],
      [8.6, 2.4, 18],
      [6, 0.2, 7],
    ];
    scute(petal, i % 3 ? teal : lapis, contour, 2.27, 22);
    scute(
      petal,
      metal(i % 3 ? "#8bb9bf" : "#da9eb2"),
      [
        [0, 2, 2],
        [-6, 3.2, 13],
        [-3, 7.9, 23],
        [0, 10, 29],
        [4, 6, 21],
        [6, 3.2, 13],
      ],
      1.58,
    );
    rail(petal, gold, 0.71, contour.concat([contour[0]]));
    rail(petal, silver, 0.59, [
      [0, 2.5, 2],
      [0, 5.8, 13],
      [0, 7.7, 22],
      [0, 11, 31],
    ]);
    for (const k of sides) {
      rail(petal, brass, 0.41, [
        [k * 0.36, 3.5, 5],
        [k * 5.95, 4.65, 13],
        [k * 6.4, 4.85, 18],
        [k * 1.1, 9.9, 27],
      ]);
    }
    droplet(petal, [0, 7.8, 21], 2.26, i % 2 ? aqua : amber);
    return petal.close();
  });
  const globe = m.branch("levitating-moon", [0, 34, 0]);
  globe.oval(shine("#b3f5fa", 0.26), [0, 0, 0], [14.4, 14.4, 14.4], [0, 0, 0], 26, 16);
  globe.bezel(gold, [0, 0, 0], 14.66, 14.66, 0.9, [0.96, 0, 0.46], 36);
  globe.bezel(brass, [0, 0, 0], 15.3, 15.3, 0.46, [0.96, 0, 0.46], 36);
  globe.bezel(aqua, [0, 0, 0], 15.7, 15.7, 0.46, [1.55, 0, -0.47], 36);
  globe.oval(shine("#fff9eb", 0.62), [-4.7, 12.8, 3], [4.7, 1.1, 3.2], [0.32, 0, 0.22], 14, 7);
  globe.close();
  const orbit = m.branch("moon-companions", [0, 28, 0]);
  for (const i of seq(3)) {
    const a = (i * tau) / 3;
    const p: V = [sin(a) * 27, 0, cos(a) * 27];
    bead(orbit, amber, p, 2.8);
    rail(
      orbit,
      metal("#eeb878"),
      0.54,
      seq(6).map((k) => [sin(a - k * 0.085) * 27, 0, cos(a - k * 0.085) * 27]),
    );
    for (const k of [1, 2, 3]) bead(orbit, nacre, [sin(a - k * 0.175) * 27, 0, cos(a - k * 0.175) * 27], 1.6 - 0.31 * k);
  }
  orbit.close();
  return finish(m, [1460, 697], 72, (t, p) => {
    for (let i = 0; i < petals.length; i++) petals[i].rotation.x = -0.65 - 0.077 * sin(t * 1.61 + i * 0.71) + 0.71 * p;
    globe.bone.position.y = 36 + 2.2 * sin(t * 1.62) + 19 * p;
    globe.bone.rotation.set(0.17 * cos(t * 0.71), t * 0.59, 0.27 * sin(t * 0.81));
    orbit.bone.position.y = globe.bone.position.y + 4;
    orbit.bone.rotation.set(0.18 * sin(t * 0.74), t * 0.97 + 0.41 * p, 0.18 * cos(t * 0.88));
  });
}

function turtle(m: Sculpt) {
  const body = m.branch("caretaker-shell", [0, 17, 0]);
  body.oval(satin("#40998a"), [0, -2, 0], [22, 8.8, 27], [0, 0, 0], 20, 10);
  body.loft(
    lapis,
    [
      [-5, 14, 20],
      [-2, 24, 28],
      [1, 26, 31],
      [3, 24, 30],
      [8, 21, 25],
      [13, 14, 17],
      [16, 4, 7],
      [16, 0.1, 0.1],
    ],
    undefined,
    undefined,
    28,
    2,
  );
  band(body, gold, 1, 25.1, 1.3, 30.4);
  band(body, teal, 4, 23.6, 0.85, 28);
  const shellY = (x: number, z: number) => 2.7 + 13.5 * Math.sqrt(Math.max(0.003, 1 - (x / 24.5) ** 2 - (z / 29.7) ** 2));
  const crown: Paint[] = [metal("#12957c"), metal("#15598a"), metal("#199692"), metal("#267093")];
  for (const i of seq(6)) {
    const a = (i * tau) / 6;
    const outline = (r: number, u: number): V => {
      const x = r * sin(a + u),
        z = r * 1.19 * cos(a + u);
      return [x, shellY(x, z), z];
    };
    const path = [
      outline(8, 0),
      outline(13, -0.49),
      outline(19, -0.43),
      outline(23, 0),
      outline(19, 0.43),
      outline(13, 0.49),
    ];
    scute(body, crown[i % 4], path, 1.54, 19);
    rail(body, gold, 0.54, path.concat([path[0]]));
    const [x, y, z] = outline(16, 0);
    droplet(body, [x, y + 1.62, z], 1.37, i % 2 ? aqua : amber);
  }
  for (const i of seq(18)) {
    const a = (i * tau) / 18;
    const pt = (r: number, u: number): V => {
      const x = r * cos(a + u),
        z = 1.18 * r * sin(a + u);
      return [x, shellY(x, z), z];
    };
    scute(body, i % 3 ? teal : jade, [pt(20, -0.08), pt(20, 0.08), pt(24, 0.15), pt(25, 0), pt(24, -0.15)], 1.03, 11);
    const [x, y, z] = pt(22, 0);
    bead(body, i % 2 ? gold : amber, [x, y + 1, z], 0.65);
  }
  scute(
    body,
    brass,
    seq(6).map((i) => [sin((i * tau) / 6) * 9, 15, cos((i * tau) / 6) * 11]),
    3.1,
    18,
  );
  droplet(body, [0, 18, 0], 5.4, aqua);
  const neck = body.branch("caretaker-neck", [0, 0, 22]);
  neck.sweep(
    satin("#448f7a"),
    [
      [0, -2, -4, 6],
      [0, -2, 4, 6],
      [0, 0, 12, 7],
      [0, 1, 17, 5],
      [0, 0.4, 22, 0.3],
    ],
    1,
    16,
    [0, 1, 0],
  );
  scute(
    neck,
    teal,
    [
      [0, 6, 6],
      [-6, 5, 13],
      [0, 6, 19],
      [6, 5, 13],
    ],
    1.8,
  );
  for (const k of sides) {
    neck.sweep(
      aqua,
      [
        [1.7, 6.53, 16.8, 0.47],
        [2.3, 6.56, 15.1, 0.53],
        [4.1, 6.29, 12.3, 0.63],
        [4.7, 4.57, 7, 0.26],
      ],
      k,
      7,
      [0, 1, 0],
      2,
    );
    bead(neck, gold, [k * 4.85, 4.15, 16], 2.01);
    bead(neck, ink, [k * 4.95, 4.65, 16.53], 1.73);
    bead(neck, shine("#e5ffff"), [k * 5.23, 5.88, 17.4], 0.58);
    rail(neck, brass, 0.46, [
      [k * 1.1, 6.8, 7],
      [k * 5, 5.7, 11],
      [k * 5.6, 5.4, 14],
    ]);
  }
  neck.sweep(
    nacre,
    [
      [0, -1, 17, 4.6, 2],
      [0, -2, 21, 3.8, 1.6],
      [0, -1.6, 23, 0.39, 0.19],
    ],
    1,
    10,
    [0, 1, 0],
  );
  neck.close();
  const flippers = sides.map((sign) => {
    const shoulder = body.branch("reef-flipper-" + sign, [sign * 15, -3, 16]);
    shoulder.sweep(
      jade,
      [
        [0, 0, 0, 4.5, 4.5],
        [8, 1, 4, 7, 4],
        [16, 2, 5, 6.4, 3.1],
        [24, 0.2, 1, 5.1, 1.8],
        [32, -1, -9, 0.22, 0.35],
      ],
      sign,
      14,
      [0, 1, 0],
    );
    rail(shoulder, gold, 0.61, [
      [sign * 4, 4, 3],
      [sign * 13, 5.42, 9],
      [sign * 23, 2.5, 5],
      [sign * 31, 0.27, -6],
    ]);
    const plating: V[] = [
      [8, 5.1, 4],
      [13, 5.42, 5],
      [18, 4.65, 4.2],
      [23, 2.71, 1.75],
      [27, 0.96, -2],
    ];
    for (const [i, [x, y, z]] of plating.entries()) {
      scute(
        shoulder,
        i % 2 ? lapis : teal,
        [
          [sign * (x - 2.9), y - 0.14, z - 1],
          [sign * (x - 1), y - 0.32, z + 3.65],
          [sign * (x + 2.7), y - 0.52, z + 1],
          [sign * x, y - 0.21, z - 3],
        ],
        1.06,
        12,
      );
      bead(shoulder, i % 2 ? amber : nacre, [sign * x, y + 1.02, z - 0.3], 0.72);
    }
    const back = body.branch("reef-kick-" + sign, [sign * 10, -3, -20]);
    back.sweep(
      jade,
      [
        [0, 0, 0, 4],
        [6, 1, -5, 6, 4],
        [10, 1, -10, 5.1, 2.2],
        [9, 0.3, -16, 0.5],
      ],
      sign,
      10,
      [0, 1, 0],
    );
    rail(back, brass, 0.51, [
      [sign * 6, 4, -3],
      [sign * 12, 3, -9],
      [sign * 10, 1, -14],
    ]);
    return { sign, shoulder: shoulder.close(), back: back.close() };
  });
  body.close();
  return finish(m, [1360, 714], 76, (t, p) => {
    body.bone.position.set(3.6 * sin(t * 0.87), 17 + 2.1 * sin(t * 1.35) + 5 * p, 4 * cos(t * 0.87));
    body.bone.rotation.set(
      0.061 * sin(t * 1.15) - 0.125 * p,
      -0.43 + 0.25 * sin(t * 0.83) - 0.71 * p,
      0.074 * cos(t * 0.99),
    );
    neck.bone.rotation.set(-0.18 - 0.17 * p, 0.22 * sin(t * 1.17) + 0.39 * p, 0);
    for (const { sign, shoulder, back } of flippers) {
      const stroke = sin(2.8 * t);
      shoulder.rotation.set(0.15 * stroke, sign * (0.22 * stroke - 0.15 * p), sign * (0.24 * stroke + 0.39 * p));
      back.rotation.y = sign * 0.26 * cos(2.8 * t - 0.52);
    }
  });
}

function kingfisher(m: Sculpt) {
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

function wheel(m: Sculpt) {
  const base = m.branch("aqueduct");
  base.bone.rotation.y = -0.31;
  base.loft(
    teal,
    [
      [0.6, 31, 30, 5],
      [2, 39, 37, 5],
      [6, 39, 37, 5],
      [8, 26, 25, 4],
      [10, 4, 7],
    ],
    undefined,
    undefined,
    16,
    1,
  );
  base.bezel(gold, [0, 4, 5], 39, 37, 1.1, rounded, 36);
  base.bezel(brass, [0, 1.5, 5], 38, 36, 0.81, rounded, 36);
  // Shaft rides in two fixed bearings. It slopes towards the viewer so the
  // recessed paddles and both wheels remain readable from the table camera.
  const gantry = base.branch("race-bearings", [0, 37, 0]);
  gantry.bone.rotation.x = -0.48;
  for (const k of sides) {
    const z = k * 15;
    for (const j of sides) {
      // Build the supports in the shaft frame. The feet are then solved
      // back onto the stone base at y=6, behind the reach of the paddles.
      const mount = k * 15;
      const bottom = (6 - 37 - 0.462 * mount) / 0.887;
      gantry.sweep(
        nacre,
        [
          [16, bottom, mount, 4],
          [13, bottom + 9, mount, 3.5],
          [8, -9, mount, 3.7],
          [2, -2, mount, 4],
        ],
        j,
        10,
        [0, 0, 1],
        2,
      );
      rail(
        gantry,
        brass,
        0.73,
        [
          [j * 16, bottom, mount + 3 * k],
          [j * 13, bottom + 9, mount + 3 * k],
          [j * 8, -9, mount + 3 * k],
          [j * 2, -2, mount + 3 * k],
        ],
        [0, 0, 1],
      );
      gantry.oval(lapis, [j * 16, bottom, mount], [5.8, 3.85, 6.5], [0.48, 0, 0], 14, 6);
      gantry.bezel(gold, [j * 16, bottom + 1, mount], 6, 6, 0.72, [PI / 2 + 0.48, 0, 0], 14);
    }
    gantry.oval(brass, [0, 0, z], [8.6, 8.6, 4], [0, 0, 0], 12, 8);
    gantry.bezel(gold, [0, 0, z + k * 3], 7, 7, 1.05);
    gantry.gem(aqua, [0, 0, z + k * 4], [5.6, 5.6, 2.4], 0.25, 8);
  }
  gantry.sweep(
    brass,
    [
      [0, 0, -15, 3.6],
      [0, 0, 15, 3.6],
    ],
    1,
    12,
    [0, 1, 0],
    1,
  );
  const w = gantry.branch("sluice-wheel");
  for (const side of sides) {
    const z = side * 6.55;
    w.bezel(lapis, [0, 0, z], 26, 26, 2.4, [0, 0, 0], 40);
    w.bezel(gold, [0, 0, z + side * 1.64], 27.8, 27.8, 0.82, [0, 0, 0], 36);
    w.bezel(brass, [0, 0, z + side * 1.64], 23.76, 23.76, 0.97, [0, 0, 0], 36);
    w.bezel(nacre, [0, 0, z], 10, 10, 0.9, [0, 0, 0], 24);
  }
  for (const i of seq(12)) {
    const a = (i * tau) / 12;
    const spot = (r: number, q: number, z: number): V => [r * cos(a + q), r * sin(a + q), z];
    for (const k of sides) {
      const z = k * 6.5;
      rail(
        w,
        i % 2 ? teal : gold,
        1.34,
        [spot(5, -0.13, z), spot(13, 0.092, z), spot(21, 0.14, z), spot(25, 0, z)],
        [0, 0, 1],
        2,
      );
      bead(w, i % 3 ? gold : aqua, spot(25.6, 0, 8.25 * k), 1.16);
    }
    w.grid(i % 2 ? brass : teal, 12, 3, (u, v) => {
      const r = 30 - 1.79 * cos(u * tau) + 1.2 * sin(v * PI);
      return point(spot(r, 0.123 * sin(u * tau), 16 * (v - 0.5)));
    });
    rail(w, gold, 0.68, [spot(31, 0.046, -8.26), spot(31, 0.05, 8.26)]);
  }
  w.close();
  gantry.close();
  {
    const x = 39;
    base.loft(
      nacre,
      [
        [3, 9, 8, 0, x],
        [7, 8, 7, 0, x],
        [9, 6, 5, 0, x],
        [17, 4, 4, 0, x],
        [19, 6, 6, 0, x],
        [21, 0.1, 0.1, 0, x],
      ],
      undefined,
      undefined,
      12,
      1,
    );
    base.bezel(gold, [x, 18.8, 0], 5, 5, 0.89, rounded, 14);
    droplet(base, [x, 21, 0], 3.5, aqua);
  }
  // The feeder pours from a punched gilt arch on the left. The narrow
  // turbulence stream touches the outside face of the descending buckets.
  base.loft(
    lapis,
    [
      [4, 11, 13, 0, -39],
      [8, 9, 11, 0, -39],
      [17, 6, 9, 0, -39],
      [38, 6, 9, 0, -39],
      [43, 8, 11, 0, -39],
      [45, 1, 3, 0, -39],
    ],
    undefined,
    undefined,
    15,
    1,
  );
  for (const h of [11, 39, 43]) base.bezel(gold, [-39, h, 0], 7, 10, 0.84, rounded, 17);
  for (const s of sides) {
    rail(
      base,
      nacre,
      1.8,
      [
        [-42, 12, s * 8],
        [-42, 29, s * 7],
        [-41, 40, s * 8],
      ],
      [0, 0, 1],
    );
  }
  droplet(base, [-39, 45, 0], 4, aqua);
  base.sweep(
    shine("#42d7ea", 0.28),
    [
      [-38, 41, 4, 4, 1],
      [-34, 39, 7, 4, 1.3],
      [-30, 32, 11, 4.4, 1.2],
      [-27, 18, 17, 6, 1],
      [-20, 7, 24, 7, 0.8],
    ],
    1,
    12,
    [0, 0, 1],
    3,
  );
  for (const i of [-1, 1])
    rail(
      base,
      nacre,
      0.61,
      [
        [-38 + i * 2, 42, 5],
        [-34 + i * 2, 40, 8],
        [-30 + i * 2, 32, 12],
        [-27 + i * 2, 18, 18],
        [-20 + i * 5, 8, 24],
      ],
      [0, 0, 1],
    );
  base.close();
  const crest = gantry.branch("flow-marker", [-0, 0, 0]);
  for (const i of seq(6)) {
    const a = (i * PI) / 6;
    bead(crest, i % 2 ? aqua : nacre, [33 * cos(a), 33 * sin(a), 2], i % 2 ? 1.19 : 0.77);
  }
  crest.close();
  const water = base.branch("splash-fan");
  for (const k of seq(17)) {
    const a = k * 2.4;
    bead(water, k % 2 ? aqua : silver, [cos(a) * (5 + k * 0.4), 2 + k * 0.78, sin(a) * 9], 0.52 + (k % 4) * 0.22);
  }
  water.close();
  return finish(m, [1412, 659], 72, (t, p) => {
    w.bone.rotation.z = t * 0.72 + p * 0.32;
    crest.bone.rotation.z = t * 0.94 + p * 0.45;
    water.bone.position.set(-17, 6 + 4 * p, 21);
    water.bone.rotation.y = t * 1.71;
  });
}

// The wyrm encircles a glacial fissure. Its wing ribs, membrane and edge
// inlays share the same physical shoulder, separate from the nodding head.
function wyrm(m: Sculpt) {
  const ice = metal("#5586b4"),
    deep = metal("#223257"),
    crest = shine("#afffff", 0.26);
  const crystal = (x: number, z: number, r: number, h: number) => {
    const jitter = sin(x * 0.35);
    m.loft(
      ice,
      [
        [1, r, r, z, x],
        [h * 0.55, r * 0.94, r * 0.92, z, x + jitter * 2],
        [h * 0.75, r * 0.85, r * 0.9, z, x + jitter * 4],
        [h, 0.01, 0.01, z - 2, x + jitter * 6],
      ],
      undefined,
      (u, v) => 0.7 + 0.5 * v,
      7,
      1,
    );
    m.sweep(
      aqua,
      [
        [x, 1, z + r, 0.4],
        [x + jitter * 4, h * 0.75, z + r * 0.87, 0.58],
        [x + jitter * 6, h, z - 2, 0.17],
      ],
      1,
      6,
      [0, 0, 1],
      1,
    );
  };
  crystal(-12, -8, 8, 34);
  crystal(-23, -16, 8, 41);
  crystal(-32, -22, 6, 30);
  crystal(-44, -13, 5, 14);
  const curve: Section[] = [
    [24, 5, 32, 0.3],
    [7, 6, 37, 4],
    [-16, 8, 32, 6.8],
    [-32, 11, 22, 9],
    [-34, 13, -1, 10],
    [-21, 15, -24, 10],
    [-3, 16, -29, 12],
    [17, 19, -22, 14],
    [25, 24, -4, 11],
    [18, 31, 6, 9.3],
    [13, 34, 12, 8],
  ];
  m.sweep(deep, curve, 1, 20, [0, 1, 0], 4);
  const ridge = new CatmullRomCurve3(curve.map(([x, y, z]) => new Vector3(x, y, z)));
  for (let i = 0; i < 24; i++) {
    const u = 0.092 + i * 0.037,
      a = ridge.getPoint(u),
      dir = ridge.getTangent(u);
    const width = curve[Math.round(u * (curve.length - 1))][3] * 0.88;
    const pos = (x: number, z: number, y: number): V => [
      a.x + dir.x * z + dir.z * x,
      a.y + width + y,
      a.z + dir.z * z - dir.x * x,
    ];
    for (const s of sides)
      scute(
        m,
        i % 2 ? teal : lapis,
        [
          pos(width * s * 0.44, 3, 0.36),
          pos(width * s * 1.09, 1, -3.4),
          pos(width * s * 1.02, -6, -4),
          pos(width * s * 0.49, -3, -0.75),
        ],
        1.52,
        11,
      );
    scute(
      m,
      i % 3 ? ice : teal,
      [
        pos(0, 6, 0.8),
        pos(width * 0.77, 2, -2),
        pos(width * 0.71, -2, -1.2),
        pos(0, -6, 0.8),
        pos(-width * 0.71, -2, -1.2),
        pos(-width * 0.77, 2, -2),
      ],
      1.21,
      10,
    );
    m.sweep(
      i % 3 === 0 ? gold : crest,
      [
        [...pos(0, 3, 0), 2],
        [...pos(0, 0, 4), 1.25],
        [...pos(0, -5, 7), 0.15],
      ],
      1,
      7,
      [1, 0.1, 0],
      1,
    );
  }
  const skull = m.branch("frost-crown", [13, 34, 12]);
  skull.sweep(
    ice,
    [
      [0, -2, -9, 7],
      [0, 1, -1, 13.3, 10.5],
      [0, 3, 7, 12, 8.7],
      [0, 2, 13, 8, 6],
      [0, 2, 21, 5.8, 4],
      [0, 0.2, 23, 2, 1],
    ],
    1,
    20,
    [0, 1, 0],
  );
  skull.sweep(
    silver,
    [
      [0, 7, 0, 5.4],
      [0, 10, 7, 4.3],
      [0, 6, 14, 2.9],
      [0, 4, 22, 0.4],
    ],
    1,
    9,
    [0, 1, 0],
  );
  const jaw = skull.branch("frost-jaw", [0, -1, 7]);
  jaw.sweep(
    teal,
    [
      [0, -2, -5, 9.3, 4],
      [0, -4, 5, 7, 2.75],
      [0, -3.4, 14, 5, 1.5],
      [0, -3, 16, 1],
    ],
    1,
    12,
    [0, 1, 0],
  );
  jaw.sweep(
    ink,
    [
      [0, 0.1, -1, 7, 1],
      [0, -1.75, 10, 5.8, 0.7],
      [0, -1.74, 14, 3, 0.4],
    ],
    1,
    12,
    [0, 1, 0],
  );
  jaw.close();
  for (const k of sides) {
    skull.sweep(
      crest,
      [
        [8, 5, 2, 4.4],
        [12, 9, -2, 4],
        [16, 12, -10, 2.3],
        [17, 14, -19, 0.01],
      ],
      k,
      8,
      [0, 1, 0],
    );
    skull.sweep(
      deep,
      [
        [3, 8, 14, 1.5],
        [8, 9, 9, 3.8],
        [14, 6, 2, 1],
      ],
      k,
      9,
      [0, 1, 0],
    );
    skull.oval(shine("#ff8f35"), [k * 8.7, 11.3, 10.3], [2.17, 1.75, 4.61], [0, k * -0.74, 0], 10, 7);
    skull.oval(ink, [k * 8.8, 12.81, 10.3], [0.64, 0.56, 2.31], [0, k * -0.74, 0], 8, 4);
    skull.sweep(
      gold,
      [
        [3, 10, 9, 1],
        [9, 12.5, 4, 1.77],
        [16, 9, -2, 0.2],
      ],
      k,
      8,
      [0, 1, 0],
    );
    for (let i = 0; i < 3; i++)
      skull.sweep(
        i % 2 ? frost : silver,
        [
          [9, 3 + i * 1.1, 10 - i * 4, 2.8],
          [14, 4 + i * 1.4, 5 - 5 * i, 2],
          [19, 3 + i * 2, -2 - 6 * i, 0.2],
        ],
        k,
        8,
        [0, 1, 0],
      );
    skull.sweep(
      nacre,
      [
        [6, 0.2, 13, 1.26],
        [6, -4.7, 14, 0.15],
      ],
      k,
      7,
    );
    bead(skull, ink, [k * 3.1, 5.28, 19.1], 0.92);
  }
  for (let i = 0; i < 5; i++) {
    const q = 4 - i * 3;
    scute(
      skull,
      i % 2 ? frost : silver,
      [
        [-4, 10.7, q],
        [0, 12.3, q - 5],
        [4, 10.7, q],
        [0, 11.3, q + 5],
      ],
      1.6,
    );
  }
  droplet(skull, [0, 13.6, 3], 2.6, aqua);
  skull.close();
  const wings = sides.map((k) => {
    const wing = m.branch("ice-sail-" + k, [13 + k * 5, 32, -11]);
    const width = k < 0 ? 1.21 : 0.9;
    const joint = (x: number, y: number, z: number): V => [x * k * width, y, z];
    const ribs = [joint(32, 4, -5), joint(37, 9, -18), joint(30, 11, -29), joint(17, 13, -35), joint(7, 12, -33)];
    const elbow = joint(13, 9, 1),
      base = joint(0, 0, 0);
    for (let i = 0; i < ribs.length - 1; i++) {
      const u = ribs[i],
        v = ribs[i + 1];
      scute(
        wing,
        i % 2 ? teal : ice,
        [elbow, u, [0.38 * (u[0] + v[0]), 0.37 * (u[1] + v[1]), 0.33 * (u[2] + v[2])], v],
        1.36,
        14,
      );
      wing.sweep(
        crest,
        [
          [...elbow, 1.54],
          [(elbow[0] + u[0]) * 0.5, 11.1, u[2] * 0.45, 1.23],
          [...u, 0.24],
        ],
        1,
        7,
        [0, 1, 0],
        2,
      );
      wing.sweep(
        gold,
        [
          [...u, 1.2],
          [(u[0] + v[0]) * 0.42, (u[1] + v[1]) * 0.42, (u[2] + v[2]) * 0.42, 0.57],
          [...v, 0.32],
        ],
        1,
        7,
        [0, 1, 0],
        2,
      );
    }
    wing.sweep(
      silver,
      [
        [...base, 4],
        [...elbow, 3.6],
        [...ribs[0], 0.24],
      ],
      1,
      10,
      [0, 1, 0],
    );
    droplet(wing, [elbow[0], 13, elbow[2]], 2, amber);
    return { sign: k, bone: wing.close() };
  });
  return finish(m, [1315, 691], 78, (t, p) => {
    skull.bone.rotation.set(
      0.06 - 0.23 * p - 0.062 * sin(t * 1.68),
      -0.5 + 0.14 * sin(t * 1.16) - 0.31 * p,
      0.043 * sin(t * 1.89),
    );
    jaw.bone.rotation.x = 0.65 * p + 0.07 * (1 + sin(t * 1.68));
    for (const w of wings) {
      w.bone.rotation.set(
        0.19 + 0.13 * sin(t * 2) + 0.26 * p,
        w.sign * (0.07 - 0.28 * p),
        w.sign * (0.19 + 0.46 * p + 0.062 * sin(t * 1.46)),
      );
    }
  });
}
