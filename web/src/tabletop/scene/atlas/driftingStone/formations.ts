import { clamp, ease as smooth } from "../motionMath.ts";
import {
  PI,
  Relief,
  type Vertex,
  abs,
  cos,
  deep,
  dusk,
  foam,
  granite,
  jade,
  lichen,
  moon,
  path,
  pow,
  quartz,
  reed,
  silt,
  sin,
  slate,
  tau,
} from "./relief.ts";

// Radial distances to a tilted set of cleavage planes, softened where two
// planes meet. The layers all share the same long axis and mineral bands.
export function stratify(
  body: Relief,
  water: Relief,
  rnd: () => number,
  ox: number,
  oz: number,
  rx: number,
  rz: number,
  h: number,
  spin: number,
  large: boolean,
) {
  const a0 = cos(spin),
    b0 = sin(spin),
    j = (n: number) => (rnd() * 2 - 1) * n;
  const planes = path(7 + Math.floor(rnd() * 3)).map((_, i, a) => {
    const theta = ((i + j(0.21)) * tau) / a.length;
    return { c: cos(theta), s: sin(theta), d: 0.86 + j(0.21) };
  });
  const cols = large ? 32 : 12;
  const tension = 7 + rnd() * 19,
    phase = tau * rnd(),
    tilt = j(0.18),
    roll = j(0.15);
  const stone = slate.clone().lerp(granite, 0.12 + rnd() * 0.29);
  const ridge = 0.18 * cos(phase),
    slope = 0.13 * sin(phase * 3);
  const margins = path(cols).map((i) => {
    const angle = (tau * i) / cols,
      x = sin(angle),
      z = cos(angle);
    let d = 0;
    for (const p of planes) d += pow(Math.max(0, (p.c * x + p.s * z) / p.d), tension);
    return pow(d, -1 / tension) * (1 + 0.023 * sin(7 * angle + phase) + j(0.012));
  });
  const local = (px: number, y: number, pz: number): Vertex => [ox + a0 * px - b0 * pz, y, oz + b0 * px + a0 * pz];
  const rings = large
    ? [
        [0.45, -0.4],
        [0.88, -0.28],
        [1, 0.01],
        [0.992, 0.13],
        [0.955, 0.19],
        [0.993, 0.24],
        [0.975, 0.43],
        [0.93, 0.47],
        [0.956, 0.52],
        [0.932, 0.64],
        [0.837, 0.82],
        [0.76, 0.86],
        [0.645, 0.935],
        [0.44, 0.971],
        [0.25, 0.985],
        [0.004, 1],
      ]
    : [
        [0.41, -0.31],
        [1, 0.02],
        [0.97, 0.46],
        [0.79, 0.767],
        [0.35, 0.98],
        [0.01, 1],
      ];
  const bands = [0.58, 0.77, 0.95, 1.12, 1.31, 0.82, 0.94, 0.83, 1.17, 0.88, 0.98, 1.09, 0.96, 1.044, 0.985, 0.971];
  body.patch(cols, rings.length - 1, (u, v) => {
    const i = Math.round(u * cols) % cols,
      k = Math.round(v * (rings.length - 1));
    const [r, y] = rings[k],
      a = u * tau;
    const radius = r * margins[i] * (1 + j(0.022));
    const px = sin(a) * radius + ridge * (1 - r) * y,
      pz = cos(a) * radius + slope * (1 - r) * y;
    const layer = sin(3 * a + phase) * 0.052 + j(0.038) + 0.047 * cos(7 * a + phase * 0.8);
    const above = y + radius * (px * tilt + pz * roll + layer);
    const wet = smooth((above + 0.035) * 2.48);
    const color = dusk
      .clone()
      .lerp(stone, 0.135 + 0.812 * wet)
      .multiplyScalar((1.02 + j(0.164)) * (large ? bands[k] : 1));
    const veins = px + sin(0.87 * pz + 1.5 * phase) * 0.28 + 0.16 * sin(6 * pz + phase) + j(0.05);
    if (above > 0.22) color.lerp(moon, 0.32 * Math.exp(-Math.abs(veins - 0.27) * 26));
    if (above < 0.22) color.lerp(silt, 0.41);
    if (k >= rings.length - 5 && sin(px * 8 + pz * 4 + phase) > 0.71) color.lerp(lichen, 0.36);
    return [local(px * rx, above * h, pz * rz), color];
  });
  // The shadow, broken meniscus and trailing folds track the same natural
  // contour at water level. No painted edge is attached to the visible rock.
  water.patch(large ? cols : 6, 6, (u, v) => {
    const a = u * tau;
    const [extra, y, alpha] = [
      [-0.16, 0.17, 0],
      [0.04, 0.22, 0.67],
      [0.18, 0.32, 0.45],
      [0.32, 0.34, 0.23],
      [0.43, 0.35, 0.11],
      [0.61, 0.36, 0.034],
      [0.72, 0.36, 0],
    ][Math.round(v * 6)];
    const scale = margins[Math.round(u * cols) % cols] + extra;
    return [local(sin(a) * rx * scale - 2, 0.33 + y, cos(a) * rz * scale + 4 * extra + 2.45), deep, alpha];
  });
  if (!large) return;
  for (const k of [0, 1]) {
    water.patch(cols, 2, (u, v) => {
      const a = tau * u;
      const drift = 0.11 * k + 0.16 * Math.max(0, cos(a)) + 0.032 * sin(a * 5 + phase);
      const scale = margins[Math.round(u * cols) % cols] + 0.056 + drift + v * 0.089;
      const broken = clamp((0.32 + sin(4 * a + phase) + 0.48 * cos(7 * a)) * 1.62);
      const opacity = broken * (0.48 + 0.41 * cos(a)) * (k ? 0.31 : 0.65) * (v === 0.5 ? 1 : 0);
      return [local(sin(a) * rx * scale, 0.99 + 0.14 * k, cos(a) * rz * scale + 1.1), foam, opacity];
    });
  }
  // A broken mineral seam across just some of the exposed shelves.
  if (sin(phase * 6) > 0.07)
    body.patch(
      11,
      2,
      (u, v) => {
        const z = (u - 0.5) * 0.87;
        const x = 0.14 + 0.198 * sin(3.9 * z + phase) + 0.09 * cos(16 * z + phase) + 0.044 * (v - 0.5);
        const y = h * (0.99 + (x * tilt + z * roll) * Math.hypot(x, z) - z * z * 0.23) + j(0.235);
        return [local(rx * x, y, rz * z), granite.clone().multiplyScalar(v === 0.5 ? 0.74 : 0.42)];
      },
      false,
    );
}

// A few clefts hold wet moss or a spray of marsh grass. The ridged blades
// curve from one physical root and taper to separate tips.
export function garden(m: Relief, rnd: () => number, origin: Vertex, factor: number, crystals: boolean) {
  const [ox, oy, oz] = origin;
  const j = (n: number) => (2 * rnd() - 1) * n;
  for (const k of path(9)) {
    const r = 2.25 + rnd() * 4.4,
      x = ox + j(12) * factor,
      z = oz + j(9) * factor;
    const tone = jade.clone().lerp(lichen, 0.14 + rnd() * 0.69);
    m.patch(7, 4, (u, v) => {
      const a = u * tau,
        b = (v - 0.5) * (PI - 0.012);
      const w = r * factor * cos(b);
      return [
        [x + w * cos(a), oy + sin(b) * r * factor * 0.76, z + w * sin(a)],
        tone.clone().multiplyScalar(v * 0.75 + 0.41 + j(0.106)),
      ];
    });
  }
  const start = tau * rnd();
  for (const k of path(crystals ? 3 : 13)) {
    const theta = start + k * 2.4;
    const c = cos(theta),
      s = sin(theta),
      span = (10 + rnd() * 11) * factor;
    const height = (10 + rnd() * 15) * factor,
      reach = 2.83 + rnd() * 2.54;
    const tint = reed.clone().lerp(jade, 0.15 + rnd() * 0.78);
    m.patch(
      3,
      6,
      (u, v) => {
        const r = span * (v + 0.2 * v * v);
        const width = reach * (u - 0.5) * factor * (sin(PI * v) ** 0.73 + 0.012);
        return [
          [ox + c * r - s * width, oy + height * sin(v * 2.22) - abs(width) * 0.53 - 2.1, oz + s * r + c * width],
          tint
            .clone()
            .lerp(moon, 0.33 * v)
            .multiplyScalar((u < 0.5 ? 0.72 : 1.21) * (0.72 + 0.76 * v)),
        ];
      },
      false,
    );
  }
  if (!crystals) return;
  for (const k of path(4)) {
    const angle = start + k * 2.4,
      c = cos(angle),
      s = sin(angle);
    const x = ox + c * 4 + 6,
      z = oz + s * 5 + 4,
      r = (3.25 + rnd() * 2.64) * factor;
    const q = 10.2 + k * 4.5,
      lean = 0.45 + rnd() * 0.29;
    m.patch(6, 3, (u, v) => {
      const h = q * [0, 0.22, 0.758, 1][Math.round(3 * v)] - 2;
      const a = u * tau,
        w = [0.7, 1, 0.92, 0.02][Math.round(3 * v)] * r;
      return [
        [x + c * h * lean + w * cos(a), oy + factor * h, z + s * h * lean + w * sin(a)],
        quartz
          .clone()
          .lerp(moon, v)
          .multiplyScalar(0.96 + 0.36 * cos(2 * a) + 0.58 * v),
      ];
    });
  }
}
