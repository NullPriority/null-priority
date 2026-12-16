import { Group, Vector3 } from "three";
import {
  Sculpt,
  brass,
  enamel,
  gold,
  shine,
  sides,
  tau,
  type V,
  type Section,
} from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const { sin, cos, PI } = Math;
const flat: V = [PI / 2, 0, 0];
const stone = "#436475",
  patina = "#24828a";
const pearl = shine("#fff2bc", 0.76),
  foam = shine("#a0f8ed", 0.46);

// A folded compass rose. Opposing faces catch different parts of the sky.
function star(model: Sculpt, r: number) {
  for (const side of sides) {
    model.grid(
      side > 0 ? shine("#ffbd52", 0.39) : brass,
      16,
      2,
      (u, v) => {
        const a = tau * u,
          tip = Math.round(16 * u);
        const reach = tip % 2 ? 0.31 : tip % 4 ? 0.61 : 1;
        return new Vector3(
          r * reach * v * sin(a),
          r * reach * v * cos(a),
          side * r * (1 - v) * 0.33,
        );
      },
      (u) => 0.87 + 0.24 * cos(tau * u * 5),
    );
  }
  model.gem(pearl, [0, 0, 0.32 * r], [0.23 * r, 0.23 * r, 0.17 * r]);
}

export function enrich(set: LivingSet): void {
  const stage = new Group();
  set.root.add(stage);
  const m = new Sculpt(stage, enamel(), "small");
  const animate: ((t: number, swell: number) => void)[] = [];

  const glass = enamel();
  glass.transparent = true;
  glass.opacity = 0.46;
  glass.depthWrite = false;
  glass.forceSinglePass = true;
  const water = new Sculpt(new Group(), glass, "small");
  stage.add(water.bone);
  const heights = [54, 37, 21, 8];
  const widths = [37, 30, 35, 27];
  const depths = [39, 40, 39, 36];
  const centers = [0, 82, 166, 250];

  // Each shell is carved into its terrace. Cut the downstream coping low
  // enough that the spring can pour straight across it under gravity.
  for (let i = -3; i <= 3; i++) {
    const k = Math.abs(i),
      s = Math.sign(i) || 1;
    const z = s * centers[k],
      y = heights[k],
      r = widths[k],
      d = depths[k];
    const notch = (a: number) =>
      k < 3 && (!i || s * cos(a) > 0)
        ? Math.min(1, Math.max(0, (14 - Math.abs(r * sin(a))) / 4))
        : 0;
    const lip = (p: Vector3, a: number) => {
      p.y -= 3.6 * notch(a);
    };
    m.loft(
      stone,
      [
        [-2, r + 3, d + 1, z],
        [2, r + 3, d + 1, z],
        [Math.min(4, y - 5.5), r + 1, d, z],
        [y - 5, r - 1, d - 1, z],
        [y - 4, r + 1, d, z],
        [y - 3, r + 1, d, z],
        [y - 3, r - 5, d - 5, z],
        [y - 3, 0, 0, z],
      ],
      (p, a, v) => {
        if (v < 0.39) p.x += 0.8 * sin(18 * a) * sin(a);
      },
      (u, v) => 0.73 + 0.22 * cos(18 * tau * u) + 0.2 * v,
      96,
      1,
    );
    m.loft(
      "#d7bf93",
      [
        [y - 3, r + 1, d, z],
        [y + 1.3, r + 1, d, z],
        [y + 2, r, d, z],
        [y + 2, r - 4, d - 4, z],
        [y + 1, r - 5, d - 5, z],
        [y - 3, r - 5, d - 5, z],
      ],
      lip,
      (u, v) => 0.74 + 0.24 * v + 0.07 * sin(11 * tau * u),
      128,
      1,
    );
    m.bezel(brass, [0, y - 3.2, z], r + 1, d, 0.77, flat, 96);
    m.loft(
      gold,
      [
        [y + 2.06, r - 3, d - 3, z],
        [y + 2.07, r - 2.3, d - 2.3, z],
      ],
      lip,
      undefined,
      128,
      1,
    );
    for (let j = 0; j < 24; j++) {
      const a = (j * tau) / 24;
      if (notch(a) > 0) continue;
      m.line(
        "#887260",
        [
          [r * sin(a), y + 2.04, z + d * cos(a)],
          [(r - 4) * sin(a), y + 2.04, z + (d - 4) * cos(a)],
        ],
        0.13,
      );
    }

    // Through the clear surface, a dark jade mosaic falls away from pale
    // turquoise shelves. The shallowest tread projects above the waterline.
    m.grid(
      shine("#147d89", 0.13),
      48,
      10,
      (u, v) => {
        const a = u * tau;
        return new Vector3(
          (r - 4) * v * sin(a),
          y - 2.87,
          z + (d - 4) * v * cos(a),
        );
      },
      (u, v) =>
        0.36 + 0.86 * v + 0.19 * cos(10 * u * tau + 9 * v) * sin(19 * v),
      true,
      false,
    );
    m.bezel("#61c5b6", [0, y - 2.79, z], r - 9, d - 9, 0.42, flat, 80);
    if (i) {
      const side = i % 2 ? 1 : -1;
      for (let j = 0; j < 4; j++) {
        const a = r - 7 - j * 3.25;
        m.loft(
          ["#e1d2b0", "#b0d6c2", "#72bcb2", "#43999e"][j],
          [
            [y - 2.95, 6, 13, z, side * (a - 1.5)],
            [y + 1.2 - j, 5.7, 12.6, z, side * (a - 1.5)],
            [y + 1.3 - j, 5, 12, z, side * (a - 1.5)],
            [y + 1.3 - j, 0, 0, z, side * (a - 1.5)],
          ],
          (p, _, v) => {
            if (v < 1) p.x -= side * 3 * ((p.z - z) / 13) ** 2;
          },
          undefined,
          40,
          1,
        );
      }
      for (const dz of [-8, 8]) {
        const px = side * (r - 2),
          bx = side * (r - 17);
        m.line(
          brass,
          [
            [px, y + 1, z + dz],
            [px, y + 9, z + dz],
            [px - side * 3, y + 11, z + dz],
            [bx + side * 2, y + 7, z + dz],
            [bx, y + 5, z + dz],
            [bx, y - 2.8, z + dz],
          ],
          0.88,
          1,
          8,
          6,
        );
        m.bezel(gold, [px, y + 2.24, z + dz], 1.35, 1.35, 0.51, flat);
      }
      // A votive floats in the quiet eddy opposite the steps.
      const lamp = m.branch("Floating lotus");
      lamp.oval("#236d67", [0, 0, 0], [5.1, 0.55, 4.9]);
      for (let n = 0; n < 8; n++) {
        const a = (n * tau) / 8;
        lamp.oval(
          n % 2 ? "#e69390" : "#ffe0b3",
          [2.5 * sin(a), 1.1, 2.5 * cos(a)],
          [1.35, 0.82, 2.52],
          [0, a, 0],
        );
      }
      lamp.oval(shine("#ffd17e", 0.94), [0, 2.25, 0], [1.42, 2, 1.42]);
      lamp.close();
      animate.push((t, swell) => {
        const phase = t * 0.73 + i * 2;
        lamp.bone.position.set(
          -side * (r * 0.48 + 1.5 * sin(phase)),
          y + 0.19 + 0.16 * sin(phase * 3),
          z + s * 6 + 4 * cos(phase),
        );
        lamp.bone.rotation.set(
          (0.07 + 0.06 * swell) * sin(phase * 3),
          phase * 0.32,
          0.08 * cos(phase * 2),
        );
      });
    }
    water.grid(
      shine("#4de4de", 0.19),
      48,
      12,
      (u, v) => {
        const a = tau * u;
        return new Vector3(
          (r - 4.5) * v * sin(a),
          y + 0.09 * sin(21 * v + 3 * sin(a) * v),
          z + (d - 4.5) * v * cos(a),
        );
      },
      (u, v) => 0.84 + 0.16 * cos(27 * v + 4 * sin(tau * u) * v),
      true,
      false,
    );
  }
  water.close();

  // The bronze moon is fixed to the head of the spring. Its pearl feeds
  // two fans of jets, leaving the front of the basin open to the camera.
  const cradle = m.branch("Moon brass", [0, 76, -6]);
  cradle.bone.rotation.x = -0.87;
  const arc = (offset: number): Section[] =>
    Array.from({ length: 25 }, (_, j) => {
      const a = (j - 12) * 0.181,
        fullness = cos(a * 0.72),
        r = 24 + offset * fullness;
      return [
        r * sin(a),
        -r * cos(a),
        0,
        0.28 + 5 * fullness,
        0.3 + 3.6 * fullness,
      ];
    });
  cradle.sweep(brass, arc(0), 1, 12);
  for (const s of sides) {
    cradle.line(
      gold,
      arc(s * 4.8).map(([x, y]) => [x, y, 0]),
      0.85,
    );
    cradle.oval(pearl, [s * 19.8, 13.6, 0], [1.6, 1.6, 1.6]);
  }
  const rose = cradle.branch("Spring star");
  star(rose, 14);
  rose.close();
  cradle.close();
  m.loft(patina, [
    [51, 10, 8, 12],
    [56, 9, 7, 12],
    [59, 6, 5, 12],
    [62, 8, 6, 12],
    [63, 0, 0, 12],
  ]);
  m.bezel(gold, [0, 56, 12], 9, 7, 0.66, flat);
  m.line(
    brass,
    [
      [0, 60, 12],
      [0, 67, 4],
      [0, 76, -6],
    ],
    2.5,
  );
  animate.push((t, swell) => {
    rose.bone.rotation.z = t * 0.21 + 0.11 * swell;
  });

  for (const s of sides) {
    for (let j = -1; j <= 1; j++) {
      const jet = (u: number): V => [
        s * (1 + 20 * u),
        76 - 22 * u * u + 8 * u * (1 - u),
        -6 + u * (5 + j * 7),
      ];
      m.sweep(
        shine("#6cdfda", 0.31),
        Array.from({ length: 17 }, (_, n) => [
          ...jet(n / 16),
          1.16 - n * 0.032,
        ]),
        1,
        7,
        [0, 0, 1],
        1,
      );
      m.oval(foam, jet(1), [1.9, 0.65, 2.2]);
    }
    for (let k = 0; k < 3; k++) {
      const y = heights[k],
        ey = heights[k + 1],
        edge = centers[k] + depths[k];
      const drop = y - ey;
      const path = (u: number, v: number): V => [
        v * (9 - 2 * u + 1.4 * u * u),
        y + 0.16 - drop * u * u + 0.13 * cos(13 * v + 4 * u),
        s * (edge + 0.5 + u * 18),
      ];
      // Broad overflow, curling over a recessed sill. Tracks of whitewater
      // and expanding rings share the same moment of impact.
      m.grid(
        shine("#39bdcb", 0.25),
        20,
        16,
        (u, v) => new Vector3(...path(v, u * 2 - 1)),
        (u, v) => 0.85 + 0.23 * sin(23 * u + 2 * v) + 0.12 * cos(67 * u),
        false,
      );
      m.grid(
        shine("#41cacc", 0.23),
        20,
        5,
        (u, v) => {
          const [x, py, pz] = path(0, u * 2 - 1);
          return new Vector3(x, py - 0.38 * (1 - v), pz - s * 8 * (1 - v));
        },
        undefined,
        false,
      );
      for (const v of [-1, -0.68, 0.31, 1]) {
        m.sweep(
          shine("#94ede6", 0.33),
          Array.from({ length: 15 }, (_, n) => [
            ...path(n / 14, v),
            Math.abs(v) === 1 ? 0.63 : 0.26,
          ]),
          1,
          6,
          [1, 0, 0],
          1,
        );
      }
      const [, , land] = path(1, 0);
      for (let j = -4; j <= 4; j++) {
        m.oval(
          j % 2 ? foam : "#60dad8",
          [j * 2, ey + 0.14, land + sin(j * 4)],
          [2.2, 1 + 0.51 * cos(j * 4), 2.8],
        );
      }
      const spray = m.branch("Spillway spray");
      for (let j = -3; j <= 3; j++) {
        spray.oval(
          foam,
          [2.1 * j, 0.52 * cos(j * 4), sin(j * 5)],
          [0.46, 0.69, 0.46],
        );
      }
      spray.close();
      for (let n = 0; n < 2; n++) {
        const glint = m.branch("Running water");
        for (const v of [-5.6, 0.8, 4])
          glint.oval(foam, [v, 0, 0], [0.44, 0.33, 1.53]);
        glint.close();
        const ring = m.branch("Spring ripples", [0, ey + 0.19, land]);
        ring.bezel(foam, [0, 0, 0], 10, 7, 0.29, flat, 64);
        ring.close();
        animate.push((t, swell) => {
          const u = (t / 1.68 + 0.5 * n + 4 - k * 0.35 + s * 0.1) % 1;
          glint.bone.position.set(...path(u, 0));
          glint.bone.rotation.x = s * Math.atan((2 * drop * u) / 18);
          glint.bone.scale.setScalar(sin(PI * u) ** 2 * (1 + 0.26 * swell));
          const f = (u + 0.05) % 1;
          ring.bone.position.z = land + s * f * 9;
          const fade = 1 - (1 - sin(PI * f) ** 2) ** 5;
          ring.bone.scale.set(
            (0.55 + 0.68 * f) * fade,
            fade,
            (0.32 + 0.88 * f) * fade,
          );
          ring.bone.position.y = ey + 0.21 + 0.08 * sin(PI * f);
          if (!n) {
            const a = (2 * u) % 1;
            spray.bone.position.set(
              0,
              ey + 4 * a * (1 - a) * (3 + swell),
              land + s * 5 * a,
            );
            spray.bone.scale.setScalar(sin(PI * a) ** 2);
          }
        });
      }
    }
  }
  m.close();
  stage.traverse((o) => {
    o.castShadow = false;
  });
  set.ambient = true;
  set.pose = (_time, kind, p, story = 0) => {
    const swell = kind === "rest" ? 0 : sin(PI * p) ** 2;
    for (const move of animate) move(story, swell);
  };
  set.pose(0, "rest", 0);
}
