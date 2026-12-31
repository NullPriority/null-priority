import type { CampaignTown } from "../presentation";
import {
  gold,
  ink,
  iron,
  ivory,
  Model,
  orbit,
  random,
  shade,
  slate,
  tau,
  tile,
  wood,
  type Paint,
  type Point,
  type Site,
} from "./miniatures";

export type Signals = Partial<Omit<CampaignTown, "name" | "role" | "id">> & { selected?: boolean; safe?: boolean };
const cream = "#ecd4ac",
  coral = "#d9533d",
  red = "#bc2637",
  ochre = "#d29855";
const pine = "#237760",
  copper = "#ab5531",
  blue = "#287297";

class Village {
  readonly stone = new Model();
  readonly lamps = new Model();
  readonly veil = new Model(true);
  readonly drift = new Model(true);
  readonly rng = random(385);
  readonly wall: string;
  readonly trim: string;
  readonly window: string;
  constructor(readonly signals: Signals) {
    this.wall = signals.occupied ? "#8b6870" : cream;
    this.trim = signals.occupied ? "#de623c" : gold;
    this.window = signals.occupied ? "#ff562a" : "#ffdf84";
  }

  shadow(x: number, z: number, w: number, d: number, y = 0.028) {
    this.veil.haze("#171225", x + w * 0.17, y, z + d * 0.11, w * 1.38, d * 1.35, 0.74);
  }

  light(x: number, y: number, z: number, color: string, r: number) {
    this.lamps.gem(color, x, y, z, r * 0.35, r * 0.66, r * 0.35);
    this.veil.haze(color, x, y, z + 0.028, r * 1.8, r * 1.8, 0.49, true);
  }

  flag(x: number, y: number, z: number, color: string, scale = 1, side = 1) {
    const m = this.stone;
    m.beam("#72412a", [x, y, z], [x, y + 0.6 * scale, z], 0.014 * scale);
    m.gem(this.trim, x, y + 0.62 * scale, z, 0.033 * scale, 0.065 * scale);
    const p = (k: number, v: number): Point => [
      x + side * k * 0.075 * scale,
      y + scale * (0.568 + Math.sin(k * 1.26) * 0.028 - v),
      z + scale * (Math.cos(k * 1.3) * 0.044 + v * 0.45),
    ];
    for (let i = 0; i < 6; i++) {
      const h = (k: number) => 0.239 - 0.019 * k - (k === 5 ? 0.06 : 0);
      m.quad(p(i, h(i)), p(i + 1, h(i + 1)), p(i + 1, 0), p(i, 0), shade(color, 0.65), color);
      m.beam(this.trim, p(i, 0), p(i + 1, 0), 0.007 * scale);
    }
    const crest = p(2, 0.104);
    this.lamps.gem(ivory, crest[0], crest[1] + 0.009, crest[2] + 0.023, 0.034 * scale, 0.078 * scale);
  }

  tower(x: number, z: number, h: number, r: number, roof: string, base = 0, wall = this.wall) {
    const m = this.stone;
    const y = base + h;
    this.shadow(x, z, r * 1.34, r * 1.43);
    m.drum("#6b5347", x, base + 0.055, z, r * 1.12, 0.12, r * 1.07, 8);
    m.drum(wall, x, base + h * 0.5, z, r, h, r * 0.87, 8);
    m.drum(wood, x, y - 0.06, z, r * 0.96, 0.06, r * 1.06, 8);
    m.drum(this.trim, x, y, z, r * 1.05, 0.056, r * 1.19, 8);
    const top = this.signals.occupied ? "#762138" : roof;
    const height = r * 2.14;
    m.drum(ink, x, y + 0.045, z, 1.33 * r, 0.059, 1.22 * r, 8);
    m.drum(top, x, y + height * 0.5 + 0.066, z, r * 1.31, height, 0, 8);
    for (const t of [0.21, 0.49]) {
      if (r < 0.132) continue;
      m.drum(shade(top, 0.623), x, y + height * t + 0.066, z, r * 1.39 * (1 - t), 0.029, r * 1.31 * (1 - t), 8);
    }
    m.drum(shade(wall, 0.732), x, base + h * 0.315, z, r * 0.994, 0.034, r * 0.986, 8);
    for (let j = 0; j < 4; j++) {
      const a = (j * tau) / 4 + 0.37;
      const [u, , v] = orbit(x, 0, z, r * 0.951, a);
      m.block(shade(wall, 0.8), u, base + h * 0.34, v, 0.038, h * 0.644, 0.034, -a);
    }
    for (let i = 0; i < 8; i++) {
      const a = (i * tau) / 8;
      const [u, , v] = orbit(x, 0, z, r * 0.855, a + tau / 16);
      m.block(ink, u, y - h * 0.345, v, r * 0.31, h * 0.23, r * 0.064, Math.PI * 0.5 - a - tau / 16);
      const [u1, , v1] = orbit(x, 0, z, r * 0.896, a + tau / 16);
      this.lamps.block(
        this.window,
        u1,
        y - h * 0.345,
        v1,
        r * 0.115,
        h * 0.158,
        r * 0.03,
        Math.PI * 0.5 - a - tau / 16,
      );
      if (r > 0.14)
        m.beam(shade(top, 1.48), orbit(x, y + 0.066, z, r * 1.31, a), [x, y + height + 0.07, z], 0.009, 0.004);
    }
    m.drum(this.trim, x, y + height + 0.079, z, r * 0.153, 0.132, 0, 6);
  }

  house(x: number, z: number, w: number, h: number, roof: string, yaw = 0) {
    const m = this.stone,
      d = w * 0.83;
    const point = (u: number, y: number, v: number): Point => [
      x + u * Math.cos(yaw) + v * Math.sin(yaw),
      y,
      z - u * Math.sin(yaw) + v * Math.cos(yaw),
    ];
    this.shadow(x, z, w * 0.74, d * 0.79);
    m.block(this.wall, x, h * 0.5, z, w, h, d, yaw);
    m.block(wood, x, 0.055, z, w * 1.08, 0.077, d * 1.09, yaw);
    for (const s of [-1, 1]) {
      const top = point(0, h + w * 0.59, s * d * 0.51);
      m.triangle(point(w * 0.51, h, s * d * 0.51), point(-w * 0.51, h, s * d * 0.51), top, this.wall);
      m.quad(
        point(w * 0.64 * s, h - 0.02, -d * 0.67),
        point(w * 0.64 * s, h - 0.02, d * 0.67),
        point(0, h + w * 0.63, d * 0.67),
        point(0, h + w * 0.63, -d * 0.67),
        shade(roof, 0.67),
        roof,
      );
      m.beam(wood, point(w * 0.65 * s, h - 0.02, d * 0.67), point(0, h + w * 0.63, d * 0.67), 0.011);
      m.beam(wood, point(w * 0.41 * s, 0, d * 0.5), point(w * 0.41 * s, h, d * 0.5), 0.012);
      const [tx, ty, tz] = point(s * w * 0.248, h * 0.62, d * 0.52);
      this.lamps.block(this.window, tx, ty, tz, w * 0.146, h * 0.248, 0.024, yaw);
    }
    m.beam(this.trim, point(0, h + w * 0.632, d * 0.71), point(0, h + w * 0.632, -d * 0.71), 0.015);
    m.beam(wood, point(-w * 0.5, h, d * 0.53), point(w * 0.5, h, d * 0.53), 0.016);
    const [dx, dy, dz] = point(0, h * 0.26, d * 0.55);
    m.block("#573329", dx, dy, dz, w * 0.24, h * 0.52, 0.026, yaw);
  }

  crown(x: number, y: number, z: number, r: number, color: Paint) {
    const m = this.stone;
    m.gem(color, x, y, z, r, r * 0.85, r * 0.86, 7);
    for (let i = 0; i < 6; i++) {
      const a = (i * tau) / 6,
        tint = shade(color, 0.69 + this.rng() * 0.69);
      m.gem(
        tint,
        x + Math.cos(a) * r * 0.57,
        y + r * (this.rng() * 0.4 - 0.22),
        z + Math.sin(a) * r * 0.51,
        r * 0.68,
        r * 0.65,
        r * 0.59,
      );
    }
    m.gem(shade(color, 1.27), x - 0.11 * r, y + 0.44 * r, z - 0.12 * r, r * 0.77, r * 0.56, r * 0.72);
  }

  blossom(x: number, z: number, h: number, color: string) {
    this.shadow(x, z, h * 0.48, h * 0.42);
    this.stone.beam(wood, [x, 0, z], [x - 0.037, h * 0.77, z], 0.04, 0.024);
    this.crown(x - 0.044, h * 0.76, z, h * 0.37, this.signals.occupied ? "#b45145" : color);
  }

  steps(x: number, z: number, width: number, step: number, n: number) {
    for (let i = 0; i < n; i++) {
      this.stone.block(
        i % 2 ? "#b48a60" : cream,
        x,
        (i + 1) * step * 0.5,
        z - i * 0.067,
        width - i * 0.005,
        (i + 1) * step,
        0.093,
        0,
        ivory,
      );
    }
  }
}

/** Two fortified quays and an open stone arch over the waterfall gorge. */
function stonebridge(v: Village) {
  const m = v.stone;
  const bank: Point[] = [
    [-0.11, 0.022, -0.88],
    [-0.05, 0.029, -0.4],
    [0.027, 0.026, 0.09],
    [0.16, 0.025, 0.44],
    [0.32, 0.016, 0.88],
  ];
  for (let i = 0; i < bank.length - 1; i++) {
    const a = bank[i],
      b = bank[i + 1];
    const side = (p: Point, d: number): Point => [p[0] + d, p[1], p[2]];
    v.lamps.quad(side(a, -0.182), side(b, -0.182), side(b, 0.17), side(a, 0.17), "#187484", "#59c0bf");
    for (const s of [-1, 1]) {
      m.beam("#e6cc91", side(a, s * 0.19), side(b, s * 0.19), 0.021);
    }
  }
  for (let i = 0; i < 14; i++) {
    const z = v.rng() * 1.4 - 0.65;
    v.lamps.block(
      "#a0f3db",
      0.28 * z + (v.rng() - 0.5) * 0.233,
      0.042,
      z,
      0.014,
      0.012,
      0.06 + v.rng() * 0.093,
      -0.21,
    );
  }
  for (const d of [-1, 1]) {
    m.block("#9c714e", 0.556 * d, 0.109, 0, 0.602, 0.21, 0.71, 0, "#dcb581");
    v.tower(0.555 * d, -0.122, 0.64, 0.213, "#bf3938", 0.13);
    v.tower(0.666 * d, 0.27, 0.34, 0.142, "#e15e38", 0.12);
    m.arc(cream, 0, 0.074, 0.157 * d, 0.36, 0.059, Math.PI / 2, 0, Math.PI, 0, 14);
    for (let j = -3; j <= 3; j++) {
      const a = Math.PI * 0.5 + (Math.PI * j) / 8;
      m.beam(
        j === 0 ? gold : ochre,
        [0.306 * Math.cos(a), 0.074 + 0.306 * Math.sin(a), d * 0.17],
        [0.427 * Math.cos(a), 0.074 + 0.427 * Math.sin(a), d * 0.17],
        0.021,
      );
    }
    m.block(gold, 0, 0.504, d * 0.146, 1.13, 0.048, 0.054);
    if (d === 1)
      for (let i = -2; i <= 2; i++) {
        m.block("#76513b", i * 0.182, 0.477, 0, 0.016, 0.024, 0.253);
      }
    for (let i = -4; i <= 4; i++) m.block(cream, i * 0.114, 0.536, d * 0.139, 0.054, 0.092, 0.076);
  }
  m.block(wood, 0, 0.43, 0, 1.172, 0.077, 0.336, 0, "#e2b471");
  for (const d of [-1, 1]) {
    v.house(d * 0.87, -0.04, 0.23, 0.214, "#be4337", d * 0.48);
    v.blossom(d * 0.836, -0.395, 0.51, d === 1 ? "#eea798" : "#e68189");
    v.blossom(d * 0.322, -0.449, 0.447, "#ffb3ad");
  }
  v.flag(-0.52, 1.19, -0.155, coral, 0.63);
  if (v.signals.selected) {
    // The bridge watch assembles on the parapet.
    for (const d of [-1, 1]) {
      const u = d * 0.171;
      m.drum(tile, u, 0.533, 0, 0.055, 0.119, 0.037, 6);
      m.gem(gold, u, 0.618, 0.006, 0.048, 0.061);
      m.beam(ink, [u - 0.056, 0.486, 0.027], [u - 0.056, 0.854, 0.027], 0.009);
      m.gem(ivory, u - 0.056, 0.872, 0.027, 0.023, 0.058);
    }
    v.flag(0.535, 1.18, -0.125, "#d04739", 0.591);
    v.veil.haze("#ffbd5e", 0, 0.472, 0, 0.536, 0.327, 0.52);
  }
  for (const d of [-1, 1]) {
    m.beam(ink, [d * 0.342, 0.467, 0.177], [d * 0.342, 0.784, 0.177], 0.013);
    v.light(d * 0.342, 0.802, 0.177, "#ffea9f", 0.075);
  }
}

/** The library's glass roof and tilted celestial instruments read from above. */
function archive(v: Village) {
  const m = v.stone;
  v.shadow(0, 0, 0.89, 0.64);
  m.block("#718a8e", 0, 0.066, 0, 1.36, 0.131, 0.86, 0, "#decb9f");
  m.drum("#896749", 0, 0.137, 0, 0.647, 0.087, 0.622, 12, 1, ivory);
  m.drum(tile, 0, 0.376, 0, 0.437, 0.474, 0.437, 12);
  for (let i = 0; i < 12; i++) {
    const a = (i * tau) / 12;
    const [x, , z] = orbit(0, 0, 0, 0.515, a);
    m.drum(v.wall, x, 0.414, z, 0.048, 0.54, 0.042, 7);
    m.drum(gold, x, 0.628, z, 0.068, 0.066, 0.086, 7);
    const [sx, , sz] = orbit(0, 0, 0, 0.435, a + 0.26);
    v.lamps.block("#84f1f3", sx, 0.406, sz, 0.064, 0.242, 0.035, Math.PI / 2 - a - 0.26);
  }
  m.drum("#5b6661", 0, 0.671, 0, 0.648, 0.082, 0.635, 16, 1, gold);
  m.drum(cream, 0, 0.738, 0, 0.621, 0.082, 0.541, 16);
  for (let j = 0; j < 5; j++) {
    const a = j * Math.PI * 0.1,
      b = (j + 1) * Math.PI * 0.1;
    const r = 0.537 * Math.cos(a),
      r2 = 0.537 * Math.cos(b);
    const y = 0.764 + 0.667 * Math.sin(a),
      y2 = 0.764 + 0.667 * Math.sin(b);
    m.drum(["#135973", "#17798f", "#289aa9", "#44bfce", "#76eddf"][j], 0, (y + y2) / 2, 0, r, y2 - y, r2, 16);
    for (let i = 0; i < 16; i++) {
      const u = (i * tau) / 16,
        next = u + tau / 16;
      const glint = i === 8 || i === 10 || i === 13;
      const surface = ["#177b91", "#1b8fa5", "#2cb6c7", "#5adae9", "#9afcfb"][j];
      const tint = shade(surface, glint ? 1.42 : i % 2 ? 0.75 : 0.91);
      v.lamps.quad(
        orbit(0, y + 0.002, 0, r + 0.009, u),
        orbit(0, y + 0.002, 0, r + 0.009, next),
        orbit(0, y2 + 0.002, 0, r2 + 0.009, next),
        orbit(0, y2 + 0.002, 0, r2 + 0.009, u),
        shade(tint, 0.754),
        tint,
      );
      if (i % 2 === 0)
        m.beam(gold, orbit(0, y + 0.012, 0, r + 0.02, u), orbit(0, y2 + 0.012, 0, r2 + 0.02, u), 0.014);
    }
  }
  m.arc(gold, 0, 1.01, 0, 0.702, 0.019, 0.92, 0, tau, 0.62, 32);
  m.arc(gold, 0, 1.01, 0, 0.696, 0.012, -0.93, 0, tau, 0.61, 32);
  m.drum(gold, 0, 1.441, 0, 0.106, 0.11, 0.038, 8);
  v.light(0, 1.63, 0, "#9dffff", 0.159);
  if (v.signals.selected) {
    for (const direction of [-1, 1]) {
      const h = 1.493;
      v.lamps.beam("#e8fff9", [0, h, 0], [0.524 * direction, h + 0.054, -0.019], 0.016, 0.003);
      m.gem(gold, 0.516 * direction, h + 0.054, -0.019, 0.048, 0.079);
      v.light(0.516 * direction, h + 0.104, -0.019, "#aefff9", 0.063);
    }
    for (let i = 0; i < 8; i++) {
      const p = orbit(0, 1.237, 0, 0.685, (tau * i) / 8);
      v.drift.gem("#ddffff", p[0], p[1], p[2], 0.022, 0.068, 0.024);
    }
  }
  v.veil.haze("#b8fffb", -0.16, 1.37, -0.193, 0.203, 0.173, 0.8, true);
  for (const s of [-1, 1]) {
    v.tower(s * 0.699, -0.182, 0.56, 0.138, "#286f8d");
    v.tower(s * 0.65, 0.285, 0.334, 0.11, "#2b90a5");
    for (let i = 0; i < 3; i++)
      m.gem("#5bd6d4", s * (0.79 + i * 0.07), 0.16, -0.24 + i * 0.14, 0.08, 0.18 + i * 0.05);
  }
  v.steps(0, 0.733, 0.457, 0.039, 5);
}

function foundry(v: Village) {
  const m = v.stone;
  v.shadow(0, 0.103, 0.94, 0.69);
  for (let i = 0; i < 16; i++) {
    const a = (i * tau) / 16;
    const [x, , z] = orbit(0, 0, 0, 0.813, a, 0.508);
    m.gem(i % 2 ? "#604042" : iron, x, 0.078, z, 0.162, 0.17 * v.rng() + 0.083, 0.172, 5);
  }
  for (const [x, z, h, r] of [
    [-0.514, -0.16, 0.87, 0.152],
    [-0.202, -0.367, 1.165, 0.173],
    [0.159, -0.395, 0.876, 0.131],
    [0.545, -0.222, 0.751, 0.129],
  ]) {
    m.drum("#a94831", x, h * 0.5, z, r * 1.19, h, r * 0.744, 9);
    for (const t of [0.34, 0.713, 0.94]) {
      m.drum(iron, x, h * t, z, r * (1.23 - t * 0.33), 0.084, r * (1.26 - t * 0.33), 9);
      m.drum(ochre, x, h * t + 0.039, z, r * (1.23 - t * 0.33), 0.016, r * (1.23 - t * 0.33), 9);
    }
    m.drum(ink, x, h + 0.042, z, r * 0.95, 0.068, r, 9);
    v.lamps.drum("#ff6827", x, h + 0.083, z, r * 0.757, 0.02, r * 0.742, 9);
    v.light(x, h + 0.17, z, "#ffb739", r);
    for (let i = 0; i < 4; i++) {
      v.drift.haze(
        "#6e4554",
        x + 0.049 * i,
        h + 0.26 + i * 0.131,
        z - 0.054 * i,
        0.11 + i * 0.047,
        0.155 + i * 0.021,
        0.63 - i * 0.11,
        true,
      );
    }
  }
  m.block("#7f4435", -0.071, 0.31, 0.131, 1.023, 0.62, 0.62);
  m.block(iron, -0.071, 0.623, 0.131, 1.074, 0.152, 0.674, 0, "#783d2f");
  for (let i = -2; i <= 2; i++) {
    const x = -0.071 + i * 0.17;
    m.block(ink, x, 0.703, 0.119, 0.094, 0.047, 0.51);
    v.lamps.block("#ff802e", x, 0.729, 0.119, 0.066, 0.024, 0.401);
    v.lamps.block("#ffdf73", x, 0.742, 0.119, 0.029, 0.014, 0.313);
  }
  m.arc("#e2a14d", -0.08, 0.267, 0.457, 0.213, 0.053, Math.PI / 2, 0, Math.PI, 0, 12);
  v.lamps.block("#ff5f1b", -0.08, 0.202, 0.468, 0.35, 0.392, 0.066);
  v.lamps.block("#ffe687", -0.08, 0.149, 0.51, 0.207, 0.281, 0.021);
  for (let i = -2; i <= 2; i++) m.block(ink, -0.08 + i * 0.067, 0.193, 0.522, 0.019, 0.344, 0.035);
  v.veil.haze("#ff6117", -0.08, 0.1, 0.527, 0.555, 0.479, 0.75);
  m.arc(copper, 0.61, 0.365, 0.241, 0.276, 0.052, Math.PI / 2, 0, tau, -0.47);
  for (let i = 0; i < 10; i++) {
    const a = (i * tau) / 10;
    const p: Point = [0.61 + 0.26 * Math.cos(a), 0.365 + 0.299 * Math.sin(a), 0.241 + 0.137 * Math.cos(a)];
    if (!(i % 2)) m.beam(ochre, [0.61, 0.365, 0.241], p, 0.029);
    m.gem(iron, p[0], p[1], p[2], 0.073, 0.073, 0.076);
  }
  m.gem(gold, 0.61, 0.365, 0.242, 0.084);
  if (v.signals.selected) {
    for (let i = 0; i < 18; i++) {
      const x = v.rng() * 0.761 - 0.455,
        h = v.rng() * 0.624 + 0.898,
        z = v.rng() * 0.334 - 0.256;
      v.drift.gem(i % 2 ? "#ffc054" : "#ff5d22", x, h, z, 0.015, 0.052, 0.016, 4);
    }
    for (const x of [-0.514, -0.202, 0.159, 0.545]) {
      const h = x === -0.202 ? 1.46 : x === 0.545 ? 1.013 : 1.149;
      const z = x === -0.514 ? -0.16 : x === 0.545 ? -0.222 : -0.382;
      v.lamps.gem("#ff581f", x, h, z, 0.093, 0.264, 0.093, 6);
      v.light(x, h - 0.054, z + 0.032, "#ffdf69", 0.153);
    }
  }
  for (let i = 0; i < 2; i++)
    m.arc(copper, -0.654, 0.093, 0.061 + i * 0.182, 0.202, 0.029, Math.PI / 2, 0, Math.PI, 0, 11);
}

function sanctuary(v: Village) {
  const m = v.stone;
  v.shadow(0, -0.16, 0.93, 0.568);
  const leaf = v.signals.occupied ? "#bb5646" : "#5fb65b";
  const bark = "#724537";
  if (v.signals.selected) {
    for (let i = 0; i < 22; i++) {
      const a = i * 2.4,
        radius = 0.279 + v.rng() * 0.482;
      const x = radius * Math.cos(a),
        z = -0.204 + radius * Math.sin(a) * 0.447;
      const y = 1.37 - radius * 0.47 + v.rng() * 0.117;
      v.drift.gem(i % 3 ? "#ffcd8c" : "#fffaca", x, y, z, 0.038, 0.06, 0.046);
      v.veil.haze("#ffac41", x, y, z, 0.129, 0.189, 0.53, true);
    }
  }
  m.beam(bark, [0, 0, -0.151], [-0.12, 0.551, -0.278], 0.189, 0.118);
  m.beam(bark, [-0.12, 0.51, -0.28], [0.086, 1.083, -0.239], 0.134, 0.079);
  for (let i = 0; i < 7; i++) {
    const a = (tau * i) / 7;
    const p = orbit(0, 0.047, -0.18, 0.65, a, 0.412);
    m.beam(bark, [0, 0.258, -0.18], p, 0.069, 0.02);
    const [x, , z] = orbit(0, 0, -0.28, 0.557, a, 0.268);
    const crown: Point = [x, 0.788 + 0.166 * Math.sin(a * 3), z];
    m.beam(bark, [-0.1, 0.49, -0.26], [x * 0.78, crown[1] - 0.094, z], 0.063, 0.04);
    m.beam(bark, [x * 0.78, crown[1] - 0.11, z], crown, 0.039);
    v.crown(x, crown[1], z, 0.296, shade(leaf, 0.64 + v.rng() * 0.29));
  }
  v.crown(-0.07, 1.14, -0.271, 0.429, v.signals.occupied ? "#984332" : "#aed762");
  v.crown(0.274, 1.045, -0.135, 0.255, v.signals.occupied ? "#b36135" : "#82c458");
  m.drum("#c2995c", 0, 0.081, 0.268, 0.407, 0.109, 0.452, 12, 0.758, cream);
  v.lamps.drum("#1abfb0", 0, 0.146, 0.268, 0.369, 0.035, 0.373, 12, 0.759, "#5ae4bc");
  m.arc(gold, 0, 0.439, 0.328, 0.296, 0.028, Math.PI * 0.5);
  m.gem(ivory, 0, 0.436, 0.33, 0.107, 0.237, 0.11);
  v.light(0, 0.493, 0.368, "#baffee", 0.185);
  for (let i = 0; i < 15; i++) {
    const a = (i * tau) / 15;
    const x = 0.494 * Math.cos(a),
      z = -0.123 + 0.242 * Math.sin(a);
    if (Math.abs(x) < 0.246) continue;
    const drop = 0.154 + v.rng() * 0.36;
    m.beam("#55953d", [x, 0.872, z], [x + 0.038, 0.872 - drop, z], 0.016, 0.009);
    v.lamps.gem("#dcff92", x + 0.038, 0.872 - drop, z, 0.024, 0.061, 0.024, 5);
  }
  for (let i = 0; i < 10; i++) {
    const a = (i * tau) / 10,
      x = 0.73 * Math.cos(a),
      z = 0.226 + 0.355 * Math.sin(a);
    if (Math.abs(x) > 0.26) m.gem(i % 2 ? "#83d179" : "#47a761", x, 0.184, z, 0.137, 0.108, 0.126);
  }
  for (const s of [-1, 1]) {
    m.drum(v.wall, s * 0.407, 0.231, 0.325, 0.101, 0.427, 0.079, 7);
    m.drum(gold, s * 0.407, 0.448, 0.325, 0.121, 0.055, 0.122, 7);
    v.light(s * 0.407, 0.566, 0.33, "#93fdc8", 0.115);
    v.blossom(s * 0.713, 0.281, 0.38, "#b3ce6c");
    for (let i = 0; i < 11; i++) {
      const x = s * (0.485 + v.rng() * 0.399),
        z = 0.2 + v.rng() * 0.324;
      m.gem(i % 2 ? "#ffbfc5" : "#ffe5b3", x, 0.117, z, 0.036, 0.051, 0.04, 5);
    }
  }
}

function refuge(v: Village) {
  const m = v.stone;
  v.shadow(0, 0, 0.96, 0.66);
  m.block(v.wall, 0, 0.315, -0.082, 0.927, 0.62, 0.667);
  m.block(v.trim, 0, 0.66, -0.087, 0.943, 0.061, 0.681);
  for (let i = 0; i < 7; i++)
    m.block(i % 2 ? "#225c7a" : "#306f8b", 0, 0.69 + i * 0.026, 0.183 - i * 0.079, 0.787, 0.046, 0.09);
  for (let i = -3; i <= 3; i++) m.block(v.wall, i * 0.101, 0.54, 0.376, 0.064, 0.114, 0.091);
  v.tower(0, -0.234, 0.764, 0.211, blue, 0.12);
  for (const d of [-1, 1]) {
    v.tower(0.434 * d, -0.072, 0.661, 0.179, "#167e88");
    v.tower(0.29 * d, 0.307, 0.403, 0.141, blue);
    v.house(0.713 * d, 0.136, 0.261, 0.251, "#c14b37", 0.4 * d);
    v.house(0.696 * d, -0.236, 0.208, 0.198, "#ce7840", -0.28 * d);
  }
  m.block(cream, 0, 0.246, 0.318, 0.607, 0.477, 0.197);
  m.block(tile, 0, 0.479, 0.318, 0.608, 0.059, 0.201);
  m.block(wood, 0, 0.178, 0.43, 0.196, 0.342, 0.036);
  m.arc(gold, 0, 0.256, 0.455, 0.128, 0.028, Math.PI * 0.5, 0, Math.PI, 0, 10);
  v.flag(0, 1.379, -0.223, "#3ba9ac", 0.589);
  if (v.signals.selected) {
    for (const sign of [-1, 1]) {
      v.flag(sign * 0.433, 1.046, -0.072, "#269ab4", 0.675, sign);
      v.light(0.247 * sign, 0.171, 0.543, "#ffe985", 0.104);
    }
  }
  v.steps(0, 0.64, 0.33, 0.027, 4);
  v.light(0.111, 0.294, 0.456, "#ffd170", 0.066);
}

function stronghold(v: Village) {
  const m = v.stone;
  v.shadow(0, 0, 1.08, 0.751);
  const restored = v.signals.safe;
  const wall = restored ? "#efcfa1" : "#412339";
  const spire = restored ? "#237576" : "#5d1e3a";
  const roof = restored ? "#265987" : "#941e3b";
  const ember = restored ? "#fff0aa" : "#ff6134";
  for (let i = 0; i < 13; i++) {
    const a = (tau * i) / 13;
    m.gem(
      restored ? "#438554" : i % 2 ? "#552c4e" : "#31273f",
      0.818 * Math.cos(a),
      0.12,
      0.46 * Math.sin(a),
      0.201,
      0.21 + v.rng() * 0.34,
      0.17,
      5,
    );
  }
  m.block(wall, 0, 0.355, 0.02, 1.17, 0.712, 0.638, 0, restored ? "#e1b367" : "#a64943");
  for (const d of [-1, 1]) {
    v.tower(0.46 * d, -0.119, 0.78, 0.183, spire, 0.062, wall);
    v.tower(0.344 * d, 0.271, 0.604, 0.131, roof, 0.062, wall);
    if (restored) {
      v.blossom(0.716 * d, -0.167, 0.623, "#8aba65");
      v.flag(d * 0.649, 0.615, 0.06, "#41b6a3", 0.862, d);
    } else {
      m.beam(iron, [d * 0.688, 0.21, 0.034], [d * 0.899, 1.02, -0.226], 0.121, 0.009);
      v.flag(d * 0.64, 0.414, 0.06, "#b72336", 0.69, d);
    }
  }
  v.tower(0, -0.065, 0.819, 0.216, roof, 0.15, wall);
  for (let i = -4; i <= 4; i++) {
    const x = i * 0.127;
    m.gem(restored ? gold : "#873952", x, 0.73, 0.288, 0.041, i % 2 ? 0.064 : 0.118, 0.062, 5);
    if (Math.abs(i) < 2) continue;
    v.lamps.block(ember, x, 0.471, 0.346, 0.042, 0.238, 0.054);
    m.gem(roof, x, 0.632, 0.356, 0.052, 0.108, 0.052);
  }
  for (let i = 0; i < 5; i++) {
    m.block(
      restored ? wood : "#58394a",
      0,
      0.046 + i * 0.038,
      0.711 - i * 0.074,
      0.536 - i * 0.028,
      0.088,
      0.115,
      0,
      restored ? cream : "#815060",
    );
    m.block(restored ? blue : "#d93d31", 0, 0.095 + i * 0.038, 0.711 - i * 0.074, 0.174, 0.011, 0.099);
  }
  for (const d of [-1, 1]) {
    m.drum(restored ? gold : "#261a32", d * 0.473, 0.48, 0.055, 0.197, 0.316, 0.158, 8);
    v.lamps.gem(ember, d * 0.829, 0.832, -0.164, 0.037, 0.071);
  }
  m.block(ink, 0, 0.238, 0.359, 0.316, 0.519, 0.084);
  v.lamps.block(restored ? "#ffd269" : "#f13938", 0, 0.248, 0.414, 0.194, 0.399, 0.036);
  v.light(0, 0.314, 0.459, ember, 0.154);
  if (!restored) for (let i = -2; i <= 2; i++) m.block(slate, i * 0.052, 0.204, 0.46, 0.021, 0.453, 0.052);
  if (v.signals.selected) {
    for (const side of [-1, 1]) {
      v.light(0.26 * side, 0.284, 0.664, ember, 0.234);
      m.beam(ink, [0.26 * side, 0.058, 0.664], [0.26 * side, 0.261, 0.664], 0.046);
    }
    v.veil.haze(ember, 0, 0.42, 0.478, 0.528, 0.447, 0.659, true);
  }
  // The eclipse is suspended behind the spires, with a bright inner limb.
  for (let i = 0; i < 28; i++) {
    const a = (i * tau) / 28,
      b = ((i + 1) * tau) / 28;
    const p = (angle: number, r: number): Point => [
      Math.cos(angle) * r,
      0.94 + Math.sin(angle) * r,
      -0.386 - Math.sin(angle) * r * 0.122,
    ];
    v.lamps.triangle(
      [0, 0.94, -0.386],
      p(a, 0.57),
      p(b, 0.57),
      restored ? ivory : "#4c152c",
      restored ? gold : "#9c2631",
      restored ? gold : "#a73536",
    );
    if (i % 2 === 0)
      v.lamps.triangle(p(a - 0.08, 0.621), p(a, 0.679 + (i % 4 === 0 ? 0.065 : 0)), p(a + 0.08, 0.621), "#fe9949");
  }
  m.arc("#e09f48", 0, 0.94, -0.37, 0.626, 0.029, Math.PI * 0.5, 0, tau, 0, 32);
  v.lamps.arc(ember, 0, 0.94, -0.383, 0.552, 0.019, Math.PI * 0.5, 0, tau, 0, 32);
  v.veil.haze(restored ? gold : "#ff352d", 0, 0.97, -0.471, 1.22, 0.784, 0.63, true);
}

export function sculptSite(site: Site, signals: Signals) {
  const v = new Village(signals);
  const builders = { crossroads: stonebridge, archive, foundry, sanctuary, refuge, boss: stronghold };
  builders[site](v);
  decorate(v, site);
  return v;
}

/** Pointed, broken bands frame a selected model without replacing its footprint with a token. */
export function glint(m: Model, tint: string, r: number, y: number, wide = false) {
  const count = 60;
  const ring = (a: number, k: number) => orbit(0, y, 0, r * k, a, r * k * 0.76);
  for (let i = 0; i < count; i++) {
    const a = (tau * i) / count,
      b = (tau * (i + 1)) / count;
    if (i % 15 === 0) {
      m.gem(tint, ...ring(a, 1.04), 0.048, 0.041, 0.056, 4);
      continue;
    }
    if (i % 15 === 14 || i % 15 === 1) continue;
    const thickness = wide ? 0.028 : 0.012;
    m.quad(ring(a, 1), ring(b, 1), ring(b, 1 - thickness), ring(a, 1 - thickness), tint);
    if (i % 3 === 0) m.beam(tint, ring(a, 1.02), ring(a, 1.066), 0.007);
  }
}

function warning(v: Village, side: number, occupied: boolean) {
  const m = v.stone;
  for (const sign of [-1, 1]) {
    const x = sign * 0.808,
      z = 0.059;
    if (occupied) {
      v.flag(x, 0.272, z, red, 0.97, sign);
      m.drum("#552c37", x, 0.177, z, 0.09, 0.35, 0.063, 6);
      for (let i = 0; i < 5; i++) {
        const p = orbit(x, 0.03, z, 0.182, (i * tau) / 5);
        m.beam("#391f29", p, [p[0] + sign * 0.061, 0.419 + v.rng() * 0.156, p[2]], 0.042, 0.003);
      }
    }
    for (let i = 0; i < (occupied ? 5 : 3); i++) {
      const u = x + (v.rng() - 0.5) * 0.256,
        d = z + v.rng() * 0.37;
      const h = 0.085 + v.rng() * 0.172;
      v.lamps.gem("#fc4721", u, h * 0.61, d, 0.066, h * 0.83, 0.054, 5);
      v.lamps.gem("#ffd159", u, h * 0.38, d + 0.035, 0.043, h * 0.55, 0.034, 5);
      v.veil.haze("#ff6426", u, h * 0.59, d, 0.168, 0.244, 0.47, true);
    }
  }
  const driftDir = v.signals.selected ? -side : side;
  for (let i = 0; i < 9; i++) {
    const d = i * 0.17;
    const x = driftDir * (0.81 + Math.sin(i * 1.71) * 0.056 + d * 0.228),
      y = 0.245 + d,
      z = 0.251 - 0.223 * d;
    v.drift.haze(i < 3 ? "#7b2721" : "#261e30", x, y, z, 0.178 + d * 0.121, 0.227 + d * 0.17, 0.91 - i * 0.077, true);
    v.drift.haze(
      "#d68469",
      x - 0.041,
      y + 0.033,
      z + 0.001,
      0.073 + d * 0.076,
      0.099 + d * 0.054,
      0.29 - i * 0.027,
      true,
    );
    if (i < 5) v.lamps.gem(i % 2 ? "#ff7137" : "#ffcf69", x + 0.074 * d, y, z + 0.017, 0.017, 0.052, 0.015, 4);
  }
  v.veil.haze("#ff3429", 0, 0.03, 0, 1.39, 0.831, occupied ? 0.64 : 0.37);
}

function ward(v: Village, side: number, rescued: boolean) {
  const x = side * 0.871,
    y = 0.665,
    z = 0.167;
  const rim: Point[] = [
    [x - 0.171, y + 0.138, z],
    [x, y + 0.204, z],
    [x + 0.171, y + 0.138, z],
    [x + 0.146, y - 0.083, z + 0.076],
    [x, y - 0.226, z + 0.125],
    [x - 0.146, y - 0.083, z + 0.076],
  ];
  for (let i = 0; i < rim.length; i++) {
    const a = rim[i],
      b = rim[(i + 1) % rim.length];
    v.stone.triangle(a, b, [x, y, z + 0.129], "#147c7d");
    v.lamps.beam("#a4fff2", a, b, 0.018);
  }
  v.light(x, y, z + 0.129, "#d1fff3", 0.108);
  v.stone.beam(gold, [x, 0, z], [x, y, z], 0.023);
  v.veil.haze("#51dac3", x, y, z, 0.536, 0.464, 0.59, true);
  for (let i = 0; i < 13; i++) {
    const a = 1.34 + i * 0.285;
    v.drift.gem("#b1ffe1", Math.cos(a) * 0.978, 0.17 + v.rng() * 0.53, Math.sin(a) * 0.56, 0.014, 0.046, 0.014, 4);
  }
  if (rescued) {
    v.flag(-x, 0.655, -0.19, "#e6fff1", 0.82, -side);
    v.flag(x, 0.751, -0.226, "#21bead", 0.77, side);
    for (let i = 0; i < 16; i++) {
      v.lamps.gem(
        i % 2 ? "#ffffab" : "#ee9782",
        (v.rng() - 0.5) * 1.74,
        0.139 + v.rng() * 0.157,
        0.408 + v.rng() * 0.22,
        0.038,
        0.049,
        0.028,
      );
    }
  }
}

function decorate(v: Village, site: Site) {
  const {
    selected,
    front,
    threatened,
    atRisk,
    expedition,
    occupied,
    safe,
    protected: guarded,
    liberated,
  } = v.signals;
  const side = site === "crossroads" || site === "sanctuary" ? -1 : 1;
  if (occupied || atRisk) warning(v, side, Boolean(occupied));
  if (occupied) {
    v.flag(-0.234, 0.75, -0.31, red, 1.12, -side);
    for (let i = 0; i < 6; i++) {
      const x = (i < 3 ? -1 : 1) * (0.39 + (i % 3) * 0.119);
      const z = 0.491 + Math.sin(i) * 0.022;
      v.stone.beam("#652631", [x, 0.011, z], [x + 0.109, 0.296, z - 0.089], 0.026, 0.018);
      v.stone.beam(ink, [x + 0.081, 0.014, z - 0.05], [x - 0.036, 0.276, z + 0.056], 0.031, 0.009);
    }
    glint(v.lamps, "#de4835", 1.037, 0.04);
  } else if (guarded || safe || liberated) {
    ward(v, side, Boolean(liberated));
    glint(v.lamps, "#83e5d5", 1.026, 0.043);
  }
  if ((threatened || front || expedition) && !occupied) {
    const x = -side * 0.796,
      z = -0.162;
    v.stone.drum(wood, x, 0.38, z, 0.036, 0.76, 0.028, 6);
    v.flag(x, 0.57, z, atRisk ? "#ed4625" : expedition ? "#528dc8" : "#ec8923", 0.89, -side);
    v.light(x, 1.159, z, atRisk ? "#ff9b63" : "#ffdd8c", 0.068);
    if (atRisk || threatened) {
      for (const d of [-1, 1]) {
        v.stone.beam(ivory, [x - 0.124 * d, 0.08, z + 0.062], [x + 0.201 * d, 0.674, z + 0.043], 0.023, 0.012);
        v.stone.beam(gold, [x - 0.181 * d, 0.261, z + 0.064], [x + 0.046 * d, 0.119, z + 0.064], 0.022);
      }
    }
  }
  if (!selected) return;
  glint(v.lamps, "#ffe490", 1.103, 0.069, true);
  glint(v.lamps, "#e9b357", 1.156, 0.052);
  const x = side * 0.942,
    z = -0.238;
  v.veil.haze("#ffbb40", x, 0.045, z, 0.657, 0.542, 0.73);
  v.veil.quad(
    [x - 0.127, 0.04, z],
    [x + 0.127, 0.04, z],
    [x + 0.048, 1.663, z],
    [x - 0.048, 1.663, z],
    "#ffbd32",
    "#ffea94",
    0.38,
    0.01,
  );
  v.lamps.beam("#ffda6b", [x, 0.03, z], [x, 1.19, z], 0.011);
  const tip: Point[] = [
    [x, 1.626, z - 0.115],
    [x + 0.149, 1.33, z],
    [x, 1.058, z + 0.094],
    [x - 0.149, 1.33, z],
  ];
  for (let i = 0; i < 4; i++) {
    const a = tip[i],
      b = tip[(i + 1) % 4];
    v.stone.triangle(a, b, [x, 1.336, z + 0.079], "#9c531f");
    v.lamps.beam("#ffdc71", a, b, 0.022);
  }
  v.light(x, 1.353, z + 0.048, "#fff3b0", 0.115);
  v.veil.haze("#ffbd34", x, 1.32, z, 0.47, 0.58, 0.39, true);
}
