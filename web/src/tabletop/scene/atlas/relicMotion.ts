import type { Motion } from "./WorldMoment";
import { rad, ease, hash } from "./motionMath";

export function relicMotion({ stage, world, t, rare, light, gold, seed }: Motion) {
  const { compose, part, shadow, halo, bar } = stage;
  const { PI: pi, sin, cos } = Math;
  const w = rad * t;
  if (world === "clock") {
    // Equal tooth spacing. Adjacent axles have inverse angular velocities.
    const brass = "#e79943";
    for (const [x, z, r, n, phase] of [
      [0, 0, 28, 18, w],
      [-41, 0, 14, 9, -2 * w],
      [42, 0, 15, 10, -1.8 * w + 0.31],
    ]) {
      shadow(x, z, r);
      compose(x, 7, z, phase, 1, () => {
        part("pearl", 0, 0, 0, r, 2.5, r, brass);
        part("pearl", 0, 2, 0, r * 0.78, 1.7, r * 0.78, "#243341");
        halo(0, 4, 0, r * 0.68, "#ffdf7c");
        part("pearl", 0, 5, 0, 4, 4, 4, gold);
        for (let i = 0; i < n; i++) {
          const a = (rad * i) / n;
          part("slab", r * cos(a), 0, r * sin(a), 2.6, 2.3, 2.15, gold, -a);
          if (i % 3 === 0) bar(0, 4, 0, r * 0.78 * cos(a), 4, r * 0.78 * sin(a), 1.8, gold);
        }
      });
    }
    halo(0, 13, 0, 30, light);
    const hour = ((Math.floor(t * 12) + ease((t * 12) % 1)) * pi) / 6;
    bar(0, 15, 0, 28 * sin(hour), 15, -28 * cos(hour), 2, "#98eeff", true);
    if (rare)
      for (let i = 0; i < 13; i++)
        part("light", 35 * cos((i * rad) / 13), 15, 35 * sin((i * rad) / 13), 2.3, 3, 2, gold);
    return;
  }
  if (world === "library") {
    const open = ease(t / 0.24) * (1 - ease((t - 0.74) * 4));
    shadow(0, 0, 33, 22);
    compose(
      0,
      13 + 5 * sin(w),
      0,
      0.31 * sin(w),
      1,
      () => {
        for (const s of [-1, 1]) {
          compose(
            0,
            0,
            0,
            0,
            1,
            () => {
              part("slab", 15 * s, 0, 0, 15, 2, 22, "#a54f32");
              part("slab", 14 * s, 2, 0, 14, 1.3, 20, "#ffe1b4");
              for (let k = 0; k < 6; k++)
                bar(6 * s, 3.5, k * 5 - 12, (18 + hash(k) * 6) * s, 3.5, k * 5 - 12, 0.55, "#834e34");
            },
            0,
            s * (0.15 + 1.34 * (1 - open)),
          );
        }
        for (let i = 0; i < 5; i++) {
          const angle = pi * ease((t - 0.17 - i * 0.088) / 0.26);
          if (angle > 0 && angle < pi)
            compose(
              0,
              4,
              0,
              0,
              1,
              () => {
                part("slab", 14, 0, 0, 14, 0.48, 19, rare ? "#ffd497" : "#fff6d2");
                for (let k = 0; k < 5; k++) bar(5, 0.58, k * 6 - 11, 21, 0.58, k * 6 - 11, 0.51, "#6d382d");
              },
              0,
              angle,
            );
        }
      },
      0.12,
    );
    for (let k = 0; k < 11; k++) {
      const a = w + k * 2.4,
        u = (t * 1.8 + hash(k)) % 1,
        r = 18 + u * 22;
      part("prism", cos(a) * r, 12 + 52 * u, sin(a) * r, 2, 4, 1, light, a, a);
    }
    return;
  }
  if (world === "crypt") {
    const n = rare ? 6 : 3;
    for (let i = 0; i < n; i++) {
      const a = (i * rad) / n + w * 1.2,
        r = 23 + 15 * sin(t * pi);
      const x = cos(a) * r,
        z = sin(a) * r;
      shadow(x, z, 9, 5);
      compose(
        x,
        21 + sin(w + i) * 9,
        z,
        0.37 * sin(a),
        1,
        () => {
          part("pearl", 0, 6, 0, 10, 13, 9, light);
          part("spire", 0, -5, 0, 10, 10, 9, "#158878", 0, pi);
          for (const s of [-1, 1]) part("pearl", s * 4, 12, 6, 2.3, 3, 2.6, "#13253b");
          for (let k = 0; k < 5; k++)
            part("light", sin(a + k * 0.65) * k, -5 - 2 * k, 1, 7 - k, 7 - k, 6 - k, gold);
        },
        -0.51,
      );
    }
    return;
  }
  if (world === "paper") {
    const a = w * 0.8;
    const x = 92 * (t - 0.5),
      z = sin(a) * 19;
    for (let k = 0; k < 4; k++) {
      const u = (t * 1.5 + k * 0.25) % 1;
      const r = 18 + u * 54;
      part("hoop", x - r * 0.5, 1, z, r, 11 * u + 3, 14, light, 0, pi / 2);
    }
    shadow(x, z, 24, 9);
    compose(
      x,
      11 + sin(w * 2) * 4,
      z,
      -0.38 * cos(a),
      1,
      () => {
        part("prism", 0, 0, 0, 36, 9, 14, "#dd935d");
        part("slab", 0, 2, 0, 22, 2, 8, "#39213b");
        for (const [i, h] of [
          [0, 36],
          [-15, 24],
        ]) {
          bar(i, 0, 0, i, h, 0, 1.45, "#7c461f");
          for (let k = 0; k < 5; k++) {
            part(
              "slab",
              i + 1,
              h * (0.28 + 0.14 * k),
              0,
              ((5 - k * 0.54) * h) / 15,
              h * 0.064,
              3.6,
              k % 2 === 0 ? "#fff5d5" : gold,
              1.28,
            );
          }
        }
        part("prism", 7, 37, 0, 9, 4, 1.6, rare ? "#7f73d3" : "#dc4926", sin(w * 5) * 0.4);
      },
      -0.59,
      0.06 * sin(w * 3),
    );
    return;
  }
  const n = rare ? 11 : 7;
  for (let k = 0; k < n; k++) {
    const a = (rad * k) / n + seed,
      r = 32 + hash(k) * 18;
    const x = cos(a) * r,
      z = sin(a) * r;
    const s = ease((t - k * 0.043) / 0.22) * (1 + 0.09 * sin(w * 2 + k)) * (0.73 + hash(k + 1) * 0.65);
    if (s <= 0) continue;
    shadow(x, z, 9 * s);
    compose(
      x,
      1,
      z,
      a,
      s,
      () => {
        part("pearl", 0, 8, 0, 3.8, 11, 3.8, "#dfbbd2");
        part("pearl", 0, 17, 0, 14, 4.6, 13, k % 2 ? "#e186ff" : "#3cb7c8");
        part("pearl", 0, 20, 0, 12.9, 6, 12, k % 2 ? "#a34bea" : "#347399");
        halo(0, 16, 0, 13, gold);
        for (let n = 0; n < 5; n++) part("light", 8 * cos(n * 1.26), 24, 8 * sin(n * 1.26), 1.6, 1.7, 1.6, gold);
      },
      0,
      0.18 * sin(w + a),
    );
  }
}
