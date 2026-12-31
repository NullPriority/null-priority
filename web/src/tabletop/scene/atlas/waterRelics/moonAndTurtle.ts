import {
  gold,
  brass,
  silver,
  ink,
  metal,
  shine,
  satin,
  sides,
  tau,
  type Paint,
  type Sculpt,
  type V,
} from "../../characters/sculpt.ts";
import { sin, cos, teal, lapis, amber, aqua, jade, nacre, seq, finish, bead, band, rail, scute, droplet, plinth } from "../waterRelicCraft.ts";

// The outer stamen hinges are tangent to the chalice, so the petals open
// away from the pearl instead of collapsing through it when it rises.
export function moon(m: Sculpt) {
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

export function turtle(m: Sculpt) {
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
