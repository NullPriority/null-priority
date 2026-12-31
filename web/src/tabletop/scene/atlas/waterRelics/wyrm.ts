import { CatmullRomCurve3, Vector3 } from "three";
import {
  gold,
  silver,
  ink,
  metal,
  shine,
  sides,
  type Sculpt,
  type V,
  type Section,
} from "../../characters/sculpt.ts";
import { sin, teal, lapis, amber, aqua, nacre, frost, finish, bead, scute, droplet } from "../waterRelicCraft.ts";

// The wyrm encircles a glacial fissure. Its wing ribs, membrane and edge
// inlays share the same physical shoulder, separate from the nodding head.
export function wyrm(m: Sculpt) {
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
