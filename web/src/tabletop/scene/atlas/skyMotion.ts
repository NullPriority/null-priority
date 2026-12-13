import type { Motion } from "./WorldMoment";
import { rad, clamp, ease, hash } from "./motionMath";

export function skyMotion({ stage, world, t, rare, light, gold, seed }: Motion) {
  const { compose, part, shadow, halo, bar } = stage;
  const { cos, sin, PI: pi } = Math;
  const w = rad * t;
  if (world === "orrery") {
    shadow(0, 1, 32);
    part("pearl", 0, 21, 0, 15, 15, 15, "#ffae38");
    part("pearl", -4, 30, 1, 9, 7, 9, "#ffed9b");
    const n = rare ? 5 : 3;
    for (let i = 0; i < n; i++) {
      const r = 29 + i * 15,
        a = i * 2.4 + t * rad * (1.6 - i * 0.213);
      compose(
        0,
        31,
        0,
        i * 0.61 + seed * 0.64,
        1,
        () => {
          halo(0, 0, 0, r, i % 2 ? gold : "#a9c6de");
          const x = r * cos(a),
            z = r * sin(a),
            s = 4 + i * 1.28;
          part("pearl", x, 0, z, s, s, s, ["#b2e5fe", "#df7147", "#6c9ced", "#bba4fd", "#91efbf"][i]);
          if (i === 2) halo(x, 0, z, s * 1.65, gold, 0.03, 0.36);
          for (let k = 1; k <= 6; k++) {
            const h = a - k * 0.103,
              f = 2 - k * 0.24;
            part("light", r * cos(h), 0, r * sin(h), f, f, f, light);
          }
        },
        0.18 + i * 0.059,
      );
    }
    return;
  }
  if (world === "glacier") {
    const n = rare ? 12 : 7;
    for (let i = 0; i < n; i++) {
      const a = (rad * i) / n,
        r = 19 + hash(i) * 27;
      const s = ease((t - i * 0.019) / 0.15);
      const v = (28 + hash(i + 32) * 47) * s;
      const k = 8 + hash(i + 71) * 5;
      const x = r * cos(a),
        z = r * sin(a);
      shadow(x, z, k * 1.2);
      compose(x, 0, z, -a, 1, () => {
        part("prism", 0, v * 0.45, 0, k, v * 0.66, k, i % 2 ? "#4dbad6" : "#648cea", 0, 0, -0.29);
        part("prism", 3, v * 0.67, 0, k * 0.65, v * 0.44, k * 0.78, "#b6ffff", 0, 0, -0.29);
        part("light", v * 0.2, v * 0.99, 0, 2.3, 3, 2.3, gold);
      });
    }
    for (let i = 0; i < 32; i++) {
      const x = 80 * cos(i * 0.51) * hash(i + seed),
        z = 74 * sin(i * 0.51) * hash(i + 4);
      const fall = 1 - ((t * 1.6 + hash(i)) % 1);
      part("light", x + sin(i + w) * 9, 84 * fall, z, 2, 1.9, 2, i % 2 ? gold : light);
    }
    return;
  }
  if (world === "storm") {
    const energy = 1 - Math.abs(t * 0.98 - 0.49);
    for (const s of [-1, 1]) {
      const x = 51 * s;
      shadow(x, 0, 16);
      part("prism", x, 13, 0, 11, 18, 11, "#ad8e53");
      for (let k = 0; k < 3; k++) halo(x, 13 + k * 5, 0, 8, "#d6b784");
      part("pearl", x, 32, 0, 7, 7, 7, "#4774ab");
      part("light", x, 38, 0, 4, 6, 4, "#dbffff");
    }
    for (let strand = 0; strand < (rare ? 3 : 2); strand++) {
      let ox = -51,
        oy = 36,
        oz = 0;
      const count = 17;
      for (let i = 1; i <= count; i++) {
        const u = i / count,
          l = sin(u * pi);
        const offset = sin(w * 3 + strand * 2 + i) * 6 + sin(i * 71 + strand * 7.1 - w * 4) * 12;
        const x = u * 102 - 51,
          y = 36 + l * (offset + 15),
          z = (strand ? 1 : -1) * l * (offset + strand * 14);
        bar(ox, oy, oz, x, y, z, (strand ? 1.44 : 2.1) * energy, strand ? light : gold, true);
        ox = x;
        oy = y;
        oz = z;
      }
    }
    for (let k = 0; k < 26; k++) {
      const d = (hash(34 + k) + t * 1.35) % 1;
      bar(
        150 * hash(k) - 75,
        84 * (1 - d),
        98 * hash(k + 7) - 49,
        150 * hash(k) - 77,
        94 * (1 - d),
        98 * hash(k + 7) - 49,
        0.77,
        "#87cdeb",
        true,
      );
    }
    return;
  }
  if (world === "voyage") {
    const x = 107 * (t - 0.5),
      z = sin(w) * 26;
    shadow(x, z, 25, 16);
    compose(
      x,
      31 + sin(w * 1.3) * 5,
      z,
      -0.2 + cos(w) * 0.28,
      1,
      () => {
        part("pearl", 0, 28, 0, 41, 20, 20, rare ? "#a84d62" : "#c87d4e");
        for (let k = -3; k <= 3; k++) {
          const r = 20 * Math.sqrt(1 - (k * 0.267) ** 2);
          part("hoop", k * 11, 28, 0, r + 0.45, r + 0.45, r + 0.45, "#ffe8a2", 1.571);
        }
        part("prism", -32, 42, 0, 14, 10, 2, "#c6523d", 0, 0, -0.5);
        part("prism", -33, 30, 0, 13, 2, 18, "#ffb67b");
        part("slab", 0, 1, 0, 19, 4, 7, "#71362e");
        part("slab", 0, 6, 0, 18, 1, 7, gold);
        for (let k = -1; k <= 1; k++) {
          part("light", k * 10, 3, 7, 2, 2, 1, "#fff0aa");
          for (const s of [-1, 1]) bar(k * 14, 4, 7 * s, k * 18, 32, 19 * s, 0.68, "#dfac6b");
        }
        part("prism", -23, 1, 0, 2, 3, 13, "#eab475", 0, 6 * w);
      },
      -0.71 + 0.073 * sin(w),
      0.07,
    );
    return;
  }
  // A collapsing gravity well pulls stone onto curved trajectories.
  const radius = rare ? 23 : 17;
  shadow(0, 0, 34);
  part("pearl", 0, 32, 0, radius, radius, radius, "#170f2b");
  halo(0, 32, 0, radius * 1.08, light);
  for (let i = 0; i < 32; i++) {
    const u = clamp((t - i * 0.007) * 1.32);
    const r = radius * 0.85 + (1 - ease(u)) * (42 + 42 * hash(i));
    const a = seed + i * 2.39 + u * rad * 1.4,
      k = (1 - u * u) * (0.55 + hash(i) * 1.22);
    const x = cos(a) * r,
      z = sin(a) * r;
    part("prism", x, 30 + sin(a) * 13, z, 4 * k, 3 * k, 5 * k, i % 3 ? gold : "#9e88cf", w + i, w);
    bar(x, 30 + sin(a) * 13, z, x + sin(a) * 9, 30 + sin(a) * 13, z - cos(a) * 9, k, light, true);
  }
}
