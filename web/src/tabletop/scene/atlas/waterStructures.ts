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

import { sin, cos, PI, teal, amber, aqua, rose, nacre, rounded, seq, finish, bead, band, rail, scute, droplet, plinth } from "./waterRelicCraft";

export function pagoda(m: Sculpt) {
  const lacquer = satin("#ac3031"),
    jadeTile = metal("#277575"),
    dusk = metal("#122c44"),
    timber = satin("#4b1e2a");
  plinth(m, 32);
  m.bone.rotation.y = -0.28;
  // Curved square roofs are ruled surfaces. Each corner kicks upward along
  // a tiled hip rib. The soffit is returned all the way back to the wall.
  const roof = (height: number, w: number) => {
    const profile = (u: number, v: number, drop = 0): V => {
      const angle = tau * u + PI / 4;
      const x = sin(angle),
        z = cos(angle),
        r = Math.max(Math.abs(x), Math.abs(z));
      const flare = Math.abs(x * z * 2) ** 6;
      const rad = ((1 - 0.69 * v) * w) / r;
      return [x * rad, height + 12 * v * v + 5.42 * flare * (1 - v) ** 1.8 - drop, z * rad * 0.87];
    };
    const level = (u: number, v: number) => profile(u, v);
    m.grid(
      jadeTile,
      56,
      9,
      (u, v) => point(level(u, v)),
      (u, v) => 0.88 + 0.16 * cos(14 * u * tau) + 0.18 * v,
    );
    m.grid(timber, 56, 2, (u, v) => point(profile(u, 1 - v, 1.65)));
    m.grid(brass, 56, 1, (u, v) => point(profile(u, 0, 1.65 * (1 - v))));
    for (const v of [0.13, 0.44, 0.71])
      rail(
        m,
        v === 0.13 ? brass : teal,
        0.32,
        seq(41).map((i) => profile(i / 40, v, -0.23)),
        [0, 1, 0],
        1,
      );
    const line = seq(49).map((i) => profile(i / 48, 0, 0.27));
    rail(m, gold, 0.81, line, [0, 1, 0], 1);
    for (const i of seq(28)) {
      const u = i / 28;
      const rib = seq(5).map((k) => profile(u, k * 0.25, -0.34));
      rail(m, i % 7 === 0 ? gold : dusk, i % 7 === 0 ? 0.82 : 0.45, rib, [0, 1, 0], 1);
    }
    for (const i of seq(4)) bead(m, amber, level(i * 0.25, 0), 1.46);
  };
  const floor = (h: number, w: number) => {
    const mirror = (p: Vector3) => {
      const ratio = Math.max(0.001, Math.abs(p.x), Math.abs(p.z));
      const d = Math.hypot(p.x, p.z) / ratio;
      p.x *= d;
      p.z *= d;
    };
    m.loft(
      timber,
      [
        [h, 0.01, 0.01],
        [h + 0.5, w + 1, w + 1],
        [h + 2, w + 1, w + 1],
        [h + 2.5, w, w],
        [h + 12, w, w],
        [h + 13, w + 1, w + 1],
      ],
      mirror,
      undefined,
      16,
      1,
    );
    for (const k of sides) {
      for (const swap of [false, true]) {
        const local = (x: number, y: number, d = 0): V => (swap ? [k * (w + d), y, x] : [x, y, k * (w + d)]);
        for (let i = -2; i <= 2; i++) {
          const x = i * w * 0.358;
          m.sweep(
            amber,
            [
              [...local(x, h + 3.1), w * 0.139, 0.53],
              [...local(x, h + 10.8), w * 0.139, 0.53],
            ],
            1,
            8,
            swap ? [1, 0, 0] : [0, 0, 1],
            1,
          );
        }
        rail(m, brass, 0.61, [local(-w, h + 6, 1.1), local(w, h + 8, 1.1)]);
        rail(m, brass, 0.74, [local(-w - 2, h + 1.9, 1.69), local(w + 2, h + 1.9, 1.69)]);
      }
      for (const d of sides)
        m.sweep(
          lacquer,
          [
            [w, h, w * d, 1.71],
            [w, h + 12, w * d, 1.53],
          ],
          k,
          8,
          [0, 0, 1],
          1,
        );
    }
  };
  floor(9, 20.8);
  roof(21, 27);
  floor(33, 15.1);
  roof(45, 20);
  m.loft(
    brass,
    [
      [55, 11, 11],
      [59, 6.5, 6.5],
      [60.5, 8.8, 8.8],
      [62, 4.1, 4.1],
      [67, 2, 2],
    ],
    undefined,
    undefined,
    12,
    1,
  );
  for (const i of seq(3)) band(m, gold, 60 + i * 3, 7 - 1.36 * i, 0.81);
  const beacon = m.branch("dawn-beacon", [0, 69, 0]);
  beacon.loft(
    amber,
    [
      [-3, 1, 1],
      [-1, 4.4, 4.4],
      [3, 2, 2],
      [6, 0.1, 0.1],
    ],
    undefined,
    undefined,
    8,
    1,
  );
  for (const k of sides)
    beacon.sweep(
      gold,
      [
        [1, -4, 0, 1.2],
        [7, -1, 0, 1.01],
        [9, 5, 0, 0.04],
      ],
      k,
      7,
    );
  for (const i of seq(8)) {
    const a = (i * tau) / 8;
    beacon.sweep(
      i % 2 ? gold : amber,
      [
        [cos(a) * 3, -3, sin(a) * 3, 1.4],
        [cos(a) * 6, 0, sin(a) * 6, 1.63],
        [cos(a) * 10, 3, sin(a) * 10, 0.13],
      ],
      1,
      7,
      [0, 1, 0],
      2,
    );
  }
  beacon.close();
  const chimes: Group[] = [];
  for (const [h, w] of [
    [25, 27],
    [49, 20],
  ])
    for (const a of sides)
      for (const b of sides) {
        const chime = m.branch("chime-" + chimes.length, [w * a, h, w * b * 0.87]);
        rail(
          chime,
          gold,
          0.5,
          [
            [0, 0, 0],
            [0, -4, 0],
          ],
          [0, 0, 1],
        );
        chime.loft(
          lacquer,
          [
            [-10, 1, 1],
            [-9, 3.6, 3.6],
            [-6, 3.1, 3.1],
            [-3, 1, 1],
          ],
          undefined,
          undefined,
          9,
          1,
        );
        chime.bezel(brass, [0, -9, 0], 3.03, 3.03, 0.61, rounded, 9);
        bead(chime, amber, [0, -10, 0], 1.32);
        chimes.push(chime.close());
      }
  // Pennants pivot on the rear roof hips. They gather in the updraft on
  // the public pulse and lower gently when the lanterns settle.
  const pennants = sides.map((k) => {
    const x = k * 27,
      z = -23.46;
    rail(
      m,
      brass,
      1.04,
      [
        [x, 25, z],
        [x, 56, z],
      ],
      [0, 0, 1],
    );
    bead(m, amber, [x, 58, z], 2.06);
    const flag = m.branch("silk-carp-" + k, [x, 54, z]);
    flag.sweep(
      lacquer,
      [
        [0, 0, 0, 2, 2],
        [4, 0, 0, 3.5, 3.45],
        [12, -1, 1, 3.9, 3.5],
        [18, 0, 1, 2.4, 1.8],
        [21, 1, 1, 0.81, 0.92],
      ],
      k,
      10,
      [0, 1, 0],
    );
    flag.bezel(gold, [k * 4, 0, 0], 3.61, 3.63, 0.5, [0, PI / 2, 0], 12);
    flag.bezel(gold, [k * 13, -0.72, 1], 3.91, 3.55, 0.46, [0, PI / 2, 0], 12);
    droplet(flag, [k * 7, 3.35, 0.3], 1.49, ink);
    for (const j of sides)
      flag.sweep(
        gold,
        [
          [20, 1, 1, 0.66],
          [23, 2, j * 2.5, 1.67, 0.8],
          [26, 2, j * 5, 0.1],
        ],
        k,
        8,
        [0, 1, 0],
        2,
      );
    flag.bone.scale.set(0.8, 0.94, 0.92);
    return { k, bone: flag.close() };
  });
  return finish(m, [1373, 666], 77, (t, p) => {
    for (const { k, bone } of pennants) {
      bone.rotation.order = "YZX";
      bone.rotation.y = k * (0.49 + 0.32 * cos(3 * t + k) - 0.21 * p);
      bone.rotation.z = k * (-0.46 + 0.17 * sin(t * 2 + k) + 0.82 * p);
    }
    chimes.forEach((item, i) => {
      const wind = sin(t * 1.61 + i * 0.47);
      item.rotation.set(0.1 * wind + sin(t * 6.8 + i * 0.47) * 0.41 * p, 0, 0.12 * wind + sin(t * 7 + i * 0.23) * 0.58 * p);
    });
    beacon.bone.rotation.y = t * 0.59 + p * 1.1;
    beacon.bone.position.y = 69 + 1.26 * sin(t * 1.68) + 2 * p;
  });
}

export function galleon(m: Sculpt) {
  const wing = metal("#3f899e"),
    oak = satin("#773e36"),
    shadow = satin("#3d2831");
  m.bone.scale.setScalar(0.943);
  const keel = m.branch("flight-keel", [0, 18, 0]);
  keel.sweep(
    oak,
    [
      [-44, 4, 0, 2, 4],
      [-36, 1, 0, 9, 8],
      [-20, -2, 0, 14, 9],
      [6, -4, 0, 15, 9],
      [28, -2, 0, 10, 9],
      [44, 7, 0, 2.4, 4],
      [52, 16, 0, 0.5],
    ],
    1,
    18,
    [0, 1, 0],
  );
  const contour: V[] = [
    [-42, 10, 0],
    [-34, 9, 10],
    [-12, 6, 15],
    [11, 5, 14],
    [34, 8, 7],
    [47, 12, 0],
    [34, 8, -7],
    [11, 5, -14],
    [-12, 6, -15],
    [-34, 9, -10],
  ];
  scute(keel, shadow, contour, 3.6, 34);
  rail(keel, gold, 1.26, contour.concat([contour[0]]));
  for (const k of sides) {
    const outer: V[] = [
      [-40, 5, k * 7],
      [-27, 1, k * 13],
      [-14, -2, k * 14.7],
      [3, -4, k * 15],
      [26, -1, k * 11],
      [43, 8, k * 4],
      [51, 15, 0.3 * k],
    ];
    rail(keel, brass, 1.25, outer);
    rail(
      keel,
      gold,
      0.74,
      outer.map(([x, y, z]) => [x, y + 4.1, z]),
    );
    for (let i = 0; i < 7; i++) {
      const x = i * 8 - 28,
        z = 15.5 - 5 * (x / 33) ** 2;
      bead(keel, amber, [x, 1 + 3.4 * (x / 36) ** 2, z * k], 1.47);
    }
    for (let i = 0; i < 4; i++) {
      const x = -30 - i * 3.3;
      keel.sweep(
        i % 2 ? nacre : wing,
        [
          [x, 5, 9, 2.2],
          [x - 3, 9, 15, 3.2],
          [x - 9, 15, 22, 0.09],
        ],
        k,
        8,
        [0, 1, 0],
        2,
      );
    }
    for (const x of [-27, 0, 21]) {
      keel.oval(teal, [x, -6, k * 11], [6, 4, 5], [0, 0, 0], 10, 7);
      droplet(keel, [x, -3.5, k * 14], 2.38, aqua);
    }
  }
  for (let k = 0; k < 7; k++) {
    rail(keel, k % 2 ? brass : metal("#b5875e"), 0.58, [
      [-35, 9, k * 2.6 - 8],
      [-18, 9.3, k * 2.6 - 8],
      [0, 9.89, k * 2.6 - 8],
      [23, 8.45, k * 2.6 - 8],
      [33, 8.65, k * 1.34 - 4],
    ]);
  }
  for (const k of sides) {
    rail(keel, gold, 0.58, [
      [-37, 13, k * 8],
      [-18, 12, k * 12],
      [5, 11, k * 14],
      [25, 11, k * 10],
      [41, 13, k * 6],
    ]);
    for (let i = 0; i < 7; i++) {
      const x = -32 + i * 11,
        z = k * (13.8 - 0.0042 * x * x);
      rail(
        keel,
        nacre,
        0.59,
        [
          [x, 5, z],
          [x, 12, z],
        ],
        [0, 0, 1],
        1,
      );
    }
  }
  keel.sweep(
    gold,
    [
      [36, 3, 0, 2.4],
      [47, 11, 0, 2.2],
      [52, 18, 0, 1.4],
      [46, 21, 0, 0.19],
    ],
    1,
    9,
  );
  const yards: Group[] = [],
    flags: Group[] = [];
  for (const [x, h, w] of [
    [-26, 34, 17],
    [-4, 49, 23],
    [21, 38, 16],
  ]) {
    const top = 8 + h;
    keel.sweep(
      brass,
      [
        [x, 3, 0, 1.5],
        [x, top + 2.4, 0, 0.83],
      ],
      1,
      8,
      [0, 0, 1],
      1,
    );
    bead(keel, gold, [x, top + 3, 0], 1.63);
    for (const k of sides)
      rail(
        keel,
        gold,
        0.38,
        [
          [x, top - 3, 0],
          [x + k * 8, 7, k * 12],
        ],
        [1, 0, 0],
        1,
      );
    const yard = keel.branch("sail-" + x, [x, top, 0]);
    const sail = (u: number, v: number): V => {
      const q = 2 * u - 1;
      return [3 + (6 + 6 * (1 - q * q)) * sin(v * PI), -v * (h - 7) + 1.65 * q * q, w * (0.73 + v * 0.27) * q];
    };
    yard.grid(
      x === -4 ? wing : nacre,
      18,
      13,
      (u, v) => point(sail(u, v)),
      (u, v) => 0.85 + 0.14 * sin(tau * u * 8) + 0.19 * cos(v * PI),
      false,
    );
    for (let j = 0; j < 5; j++) {
      const u = 0.25 * j;
      rail(
        yard,
        j === 2 ? amber : gold,
        0.42,
        seq(6).map((k) => sail(u, k / 5)),
        [0, 0, 1],
        2,
      );
    }
    for (const v of [0, 1])
      rail(
        yard,
        gold,
        1.12,
        seq(6).map((k) => sail(k / 5, v)),
        [1, 0, 0],
        1,
      );
    rail(yard, gold, 0.86, [
      [0, 0, 0],
      [3, 0, 0],
    ]);
    const color = x === -4 ? nacre : teal;
    yard.grid(
      color,
      11,
      3,
      (u, v) => {
        const p = point(sail(0.26 + 0.48 * u, 0.44 + (v - 0.5) * (0.48 * (1 - Math.abs(2 * u - 1)) + 0.012)));
        p.x += 0.32;
        return p;
      },
      undefined,
      false,
    );
    for (const v of [0.13, 0.9])
      rail(
        yard,
        brass,
        0.42,
        seq(7).map((k) => sail(k / 6, v)),
        [1, 0, 0],
        2,
      );
    const [u, v, z] = sail(0.5, 0.44);
    yard.oval(x === -4 ? aqua : gold, [u + 0.61, v, z], [0.71, 2.8, 2.16], [0, 0, 0], 10, 6);
    yards.push(yard.close());
    const flag = keel.branch("streamer-" + x, [x, top, 0]);
    flag.sweep(
      x === -4 ? rose : teal,
      [
        [0, 2, 0, 2.6, 0.4],
        [-9, 4, 2, 2.5, 0.6],
        [-16, 1, 0, 0.13, 0.16],
      ],
      1,
      9,
    );
    flags.push(flag.close());
  }
  keel.close();
  return finish(m, [1397, 674], 79, (t, p) => {
    keel.bone.position.set(2.1 * sin(t * 0.95) + 11 * p, 17.4 + 1.34 * cos(t * 1.56) + 4.6 * p, 2.62 * cos(t * 0.85) - 7 * p);
    keel.bone.rotation.set(
      0.069 * sin(t * 1.5),
      -0.43 + 0.12 * sin(t * 0.76) - 0.31 * p,
      0.048 * cos(t * 1.32) + 0.11 * p,
    );
    yards.forEach((y, i) => {
      y.rotation.y = -0.49 + 0.088 * sin(t * 1.27 + i * 0.65) - 0.26 * p;
    });
    flags.forEach((flag, i) => {
      flag.rotation.set(0.068 * sin(t * 3), 0.43 * sin(t * 3.36 + i * 0.87), 0.12 * sin(t * 3.1 + i * 0.96));
    });
  });
}
