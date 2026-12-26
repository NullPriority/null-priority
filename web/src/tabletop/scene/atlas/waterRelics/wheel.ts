import {
  gold,
  brass,
  silver,
  shine,
  point,
  sides,
  tau,
  type Sculpt,
  type V,
} from "../../characters/sculpt.ts";
import { sin, cos, PI, teal, lapis, aqua, nacre, rounded, seq, finish, bead, rail, droplet } from "../waterRelicCraft.ts";

export function wheel(m: Sculpt) {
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
