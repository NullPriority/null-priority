import {
  Color,
  DataTexture,
  Float32BufferAttribute,
  LinearFilter,
  LinearMipmapLinearFilter,
  RepeatWrapping,
  type BufferGeometry,
} from "three";
import { townSites } from "../presentation";
import { gold, ink, ivory, Model, orbit, random, shade, slate, tau, wood, type Point, type Site } from "./miniatures";

export const span = 1200,
  depth = 800;
const sea = -54;
type Coast = {
  site: Site | "crossing";
  x: number;
  z: number;
  rx: number;
  rz: number;
  top: string;
  moss: string;
  rock: string;
};

function district(
  site: keyof typeof townSites,
  rx: number,
  rz: number,
  top: string,
  moss: string,
  rock: string,
): Coast {
  return { site, x: span * townSites[site].x, z: depth * townSites[site].y, rx, rz, top, moss, rock };
}

const coasts: Coast[] = [
  district("crossroads", 219, 141, "#9eac60", "#57794d", "#876450"),
  district("archive", 212, 139, "#6fa49d", "#416e76", "#4b5d74"),
  district("sanctuary", 220, 150, "#68a65c", "#236151", "#5d6856"),
  district("foundry", 216, 153, "#9a6044", "#58363a", "#573440"),
  { site: "boss", x: 600, z: 119, rx: 135, rz: 89, top: "#73404f", moss: "#3c2338", rock: "#56324a" },
  { site: "refuge", x: 600, z: 610, rx: 158, rz: 124, top: "#b6ae63", moss: "#6a8b59", rock: "#765d51" },
  { site: "crossing", x: 600, z: 380, rx: 99, rz: 73, top: "#ac925e", moss: "#807451", rock: "#725951" },
];

type Garden = { land: Model; water: Model; mist: Model; rng: () => number };

function ocean({ water, rng }: Garden) {
  // The edge of a shallow shelf follows the coast. Shared vertices keep gentle deep-water gradients.
  const deep = new Color("#061d36"),
    shelf = new Color("#207786");
  type Wave = [Point, Color];
  const rows: Wave[][] = [];
  for (let j = 0; j <= 32; j++) {
    const row: Wave[] = [];
    for (let i = 0; i <= 44; i++) {
      const x = i * 30 - 60 + (rng() - 0.5) * 19,
        z = j * 30 - 100 + (rng() - 0.5) * 20;
      const d = Math.min(...coasts.map((c) => Math.hypot((x - c.x) / c.rx, (z - c.z) / c.rz)));
      const c = deep.clone().lerp(shelf, Math.min(1, Math.max(0.04, 1.98 - d * 1.02)) ** 2);
      row.push([[x, sea, z], c.multiplyScalar(0.77 + rng() * 0.36)]);
    }
    rows.push(row);
    if (j)
      for (let i = 1; i < row.length; i++) {
        const a = rows[j - 1][i - 1],
          b = rows[j - 1][i],
          c = row[i],
          d = row[i - 1];
        water.triangle(a[0], b[0], c[0], a[1], b[1], c[1]);
        water.triangle(c[0], d[0], a[0], c[1], d[1], a[1]);
      }
  }
  for (let i = 0; i < 470; i++) {
    const x = rng() * span,
      z = rng() * depth - 28,
      w = 2 + 14 * rng();
    const c = rng() < 0.11 ? "#9fdbd4" : rng() < 0.45 ? "#368d98" : "#195a72";
    water.triangle(
      [x - w, sea + 0.17, z],
      [x + w, sea + 0.17, z - 0.48],
      [x - w * 0.33, sea + 0.17, z + 0.4 + rng() * 1.12],
      c,
    );
  }
}

function coast({ land, water, rng }: Garden, region: Coast, index: number, occupied: boolean) {
  const { x, z, rx, rz } = region;
  const rock = occupied ? "#6e3c43" : region.rock;
  const moss = occupied ? "#562e32" : region.moss;
  const turf = occupied ? "#945340" : region.top;
  const n = index < 4 ? 48 : 36;
  const radius = Array.from({ length: n }, (_, i) => {
    const a = (tau * i) / n;
    return (
      1 +
      0.085 * Math.sin(3 * a + index * 1.75) +
      0.052 * Math.sin(5 * a + index * 0.47) +
      0.039 * Math.sin(8 * a + index * 3.1) +
      (rng() - 0.5) * 0.091
    );
  });
  const ring = (r: number, y: number, spread = 0): Point[] =>
    radius.map((coefficient, i) =>
      orbit(x, y - spread * rng(), z, rx * r * coefficient, (tau * i) / n, rz * r * coefficient),
    );
  const layers = [
    ring(0.37, 0),
    ring(0.77, 0),
    ring(0.944, -2, 3),
    ring(1, -5, 6),
    ring(1.008, -11, 6),
    ring(1.014, -23, 9),
    ring(0.997, -36, 8),
    ring(1.019, sea - 1),
    ring(1.036, sea + 0.48),
    ring(1.07, sea + 0.3),
    ring(1.13, sea + 0.15),
  ];
  const top = shade(turf, 1.07);
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    land.triangle([x, 0, z], layers[0][i], layers[0][j], top);
    const edge = shade(moss, 0.87 + rng() * 0.26);
    const stone = shade(rock, 0.78 + rng() * 0.44);
    const face = [
      top,
      shade(turf, 0.86 + rng() * 0.29),
      edge,
      shade(moss, 1.14),
      shade(rock, 1.91),
      stone,
      shade(stone, 0.47),
      shade(stone, 0.36),
    ];
    for (let k = 0; k < 7; k++) {
      const a = layers[k][i],
        b = layers[k][j],
        c = layers[k + 1][j],
        d = layers[k + 1][i];
      land.triangle(a, b, c, face[k], face[k], face[k + 1]);
      land.triangle(c, d, a, face[k + 1], face[k + 1], face[k]);
      if (k === 4 && rng() < 0.39) {
        const mid: Point = [(a[0] + b[0]) * 0.5, a[1] - 4, (a[2] + b[2]) * 0.5];
        land.gem(shade(stone, 0.96), mid[0], mid[1] - 9, mid[2], 7 + rng() * 6, 15, 9, 5);
      }
    }
    for (let k = 7; k < 10; k++) {
      const a = layers[k][i],
        b = layers[k][j],
        c = layers[k + 1][j],
        d = layers[k + 1][i];
      water.quad(
        a,
        b,
        c,
        d,
        k === 7 ? "#b4ebd9" : k === 8 ? "#53b7b2" : "#258f9d",
        k === 7 ? "#6ed2bf" : k === 8 ? "#238e9c" : "#177187",
      );
    }
    const near = layers[8][i],
      far = layers[8][j];
    const start: Point = [near[0], sea + 1.08, near[2]];
    water.triangle(
      start,
      [far[0], sea + 1.04, far[2]],
      [near[0] + (near[0] - x) * 0.017, sea + 1.01, near[2] + (near[2] - z) * 0.017],
      i % 3 ? "#8bded5" : "#f3ffea",
    );
    if (rng() < 0.38) {
      const p = layers[9][i];
      land.gem(shade(stone, 0.59), p[0], sea + 2, p[2], 4 + 6 * rng(), 4 + 8 * rng(), 6);
    }
  }
  return layers[3];
}

function falls({ land, water, mist, rng }: Garden, edge: Point[], angle: number, lava = false) {
  const [x, , z] = edge[Math.round((edge.length * angle) / tau)];
  const width = lava ? 13 : 28;
  const x2 = x + Math.cos(angle) * 15,
    z2 = z + Math.sin(angle) * 16;
  const origin: Point = [x - Math.cos(angle) * 24, 0.89, z - 30];
  const run: Point = [x, -4, z - 6];
  const stream = lava ? "#f76622" : "#56c5c3";
  water.quad(
    [origin[0] - width * 0.44, origin[1], origin[2]],
    [origin[0] + width * 0.42, origin[1], origin[2]],
    [run[0] + width * 0.5, run[1], run[2]],
    [run[0] - width * 0.5, run[1], run[2]],
    stream,
  );
  for (let i = 0; i < 5; i++) {
    const start = (i / 5 - 0.5) * width,
      end = start + width * 0.213;
    const top = lava ? "#ffb330" : "#75dddc",
      base = lava ? "#ef4524" : "#efffe8";
    const a: Point = [x + start, -2, z - 11],
      b: Point = [x + end, -2, z - 11];
    const c: Point = [x2 + end * 0.94, sea + 1, z2],
      d: Point = [x2 + start * 0.94, sea + 1, z2];
    water.quad(a, b, c, d, i % 2 ? top : base, lava ? "#f26829" : "#8acddb");
    land.gem(base, x2 + start, sea + 2, z2 + rng() * 6, 7 + rng() * 4, 2 + rng() * 5, 6);
    water.block(base, x2 + start * 1.69, sea + 0.921, z2 + 9 + (i % 3), 5.4, 0.42, 1.8, Math.cos(i) * 0.55);
  }
  mist.haze(lava ? "#ff5c1c" : "#c2ffff", x2, sea + 5, z2 + 3, width * 1.2, 20, 0.8);
}

function peak({ land, mist, rng }: Garden, x: number, z: number, size: number, hue: string, snow: boolean) {
  const n = 6;
  const tip: Point = [x + (rng() - 0.5) * size * 0.37, size, z - size * 0.12];
  const base: Point[] = [],
    ridge: Point[] = [];
  for (let i = 0; i < n; i++) {
    const a = (i * tau) / n;
    const r = (rng() * 0.32 + 0.47) * size;
    base.push(orbit(x, -3, z, r, a, r * 0.78));
    const t = 0.47 + 0.28 * rng();
    ridge.push([tip[0] * t + base[i][0] * (1 - t), size * t, tip[2] * t + base[i][2] * (1 - t)]);
  }
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    const stone = shade(hue, 0.7 + 0.65 * rng());
    land.quad(base[i], base[j], ridge[j], ridge[i], shade(stone, 0.49), stone);
    land.triangle(
      ridge[i],
      ridge[j],
      tip,
      snow ? "#e6eee6" : stone,
      snow ? "#a4c0d0" : stone,
      snow ? "#fcf7dc" : shade(stone, 1.18),
    );
  }
  mist.haze(ink, x + size * 0.3, 1, z + size * 0.23, size * 0.97, size * 0.68, 0.6);
}

function fir({ land, mist, rng }: Garden, x: number, z: number, h: number, tree: string) {
  land.drum(wood, x, h * 0.16, z, h * 0.061, h * 0.37, h * 0.05, 5);
  for (let i = 0; i < 3; i++) {
    const r = h * (0.284 - 0.048 * i);
    land.drum(shade(tree, 0.67 + 0.36 * i + 0.24 * rng()), x, h * (0.38 + 0.19 * i), z, r, h * 0.54, 0, 6);
  }
  mist.haze("#101d2d", x + h * 0.12, 0.79, z + h * 0.17, h * 0.52, h * 0.44, 0.67);
}

function grove(g: Garden, x: number, z: number, count: number, h: number, leaf: string) {
  for (let i = 0; i < count; i++) {
    const a = i * 2.4,
      r = Math.sqrt(i) * h * 0.37;
    fir(g, x + Math.cos(a) * r, z + Math.sin(a) * r * 0.81, h * (0.65 + 0.5 * g.rng()), leaf);
  }
}

const roads = [
  [6, 0, 0.18, 0.63, 23],
  [6, 1, 0.18, 0.61, -18],
  [6, 2, 0.18, 0.61, -20],
  [6, 3, 0.18, 0.62, 20],
  [6, 4, 0.17, 0.76, -7],
  [6, 5, 0.16, 0.66, 8],
  [0, 2, 0.27, 0.75, -59],
  [1, 3, 0.26, 0.74, 60],
] as const;

function trail(from: number, to: number, bend: number) {
  const a = coasts[from],
    b = coasts[to];
  const x = b.x - a.x,
    z = b.z - a.z,
    length = Math.hypot(x, z);
  const n = Math.ceil(length / 13);
  const position = (t: number, dir: number, h: number): Point => {
    const curve = Math.sin(t * Math.PI) * bend + dir;
    return [a.x + t * x + (z / length) * curve, h, a.z + t * z - (x / length) * curve];
  };
  return { n, position };
}

/** The selected road uses exactly the same curve and piers as the wooden bridge. */
export function lightCrossing(target?: Site) {
  const lamps = new Model(true);
  const road = roads.find(([from, to]) => from === 6 && coasts[to].site === target);
  if (!road) return lamps.finish();
  const [from, to, start, stop, bend] = road;
  const { n, position } = trail(from, to, bend);
  for (let i = 0; i < n; i++) {
    const t = i / n;
    if (t < start || t > stop) continue;
    const k = t + 0.54 / n;
    if (i % 2 === 0) {
      for (const side of [-1, 1]) {
        const [x, y, z] = position(t, side * 9, 15);
        lamps.haze("#ffbc35", x, y, z, 11, 15, 0.81, true);
        lamps.gem("#fff1a2", x, y, z, 2.3, 4.1, 2.3, 5);
      }
    }
    if (t < 0.27) continue;
    // Brass lozenges are inlaid along the active crossing.
    lamps.quad(
      position(k - 0.38 / n, 0, 3.87),
      position(k, -2.61, 3.87),
      position(k + 0.37 / n, 0, 3.87),
      position(k, 2.61, 3.87),
      "#ffb458",
      "#fff5a3",
    );
  }
  return lamps.finish();
}

function road(g: Garden, from: number, to: number, start: number, stop: number, bend: number) {
  const { land, mist } = g;
  const { n, position } = trail(from, to, bend);
  for (let i = 0; i < n; i++) {
    const t = i / n,
      u = (i + 1) / n,
      crossing = t >= start && t <= stop;
    const w = crossing ? 10 : 9;
    if (crossing) {
      land.quad(position(t, -w, -7), position(t, w, -7), position(t, w, 2), position(t, -w, 2), "#6b4731");
      for (const s of [-1, 1]) {
        land.quad(
          position(t, s * w, -7),
          position(u, s * w, -7),
          position(u, s * w, 2),
          position(t, s * w, 2),
          "#4a382d",
        );
        land.beam("#d09957", position(t, s * w, 9), position(u, s * w, 9), 1.1);
        if (i % 2 === 0) {
          const [px, , pz] = position(t, s * 9, 0);
          land.drum("#74604c", px, -24, pz, 4, 69, 3, 6);
          land.drum("#ffcf71", px, 12, pz, 3, 3, 2, 6);
        }
      }
      land.quad(
        position(t, -w, 2),
        position(t, w, 2),
        position(u, w, 2),
        position(u, -w, 2),
        i % 2 ? "#c99455" : "#ac7447",
      );
      land.beam("#754a2f", position(t, -10, 2.5), position(t, 10, 2.5), 0.8);
    } else {
      land.quad(position(t, -w, 0.24), position(t, w, 0.24), position(u, w, 0.24), position(u, -w, 0.24), "#936c43");
      land.quad(
        position(t, -w * 0.72, 0.43),
        position(t, w * 0.72, 0.43),
        position(u, w * 0.72, 0.43),
        position(u, -w * 0.72, 0.43),
        "#e6bd7f",
      );
      if (i % 2 === 0) land.beam("#fff0b1", position(t + 0.15 / n, 0, 0.76), position(t + 0.6 / n, 0, 0.76), 1.24);
    }
    if (i % 3 === 0) {
      const [px, , pz] = position(t, 0, 0);
      mist.haze("#020f1d", px + 8, sea + 2, pz + 14, 44, 26, 0.5);
    }
  }
}

function cutter({ water, land, mist }: Garden, x: number, z: number, w: number) {
  const h = sea + 2;
  land.drum(wood, x, h, z, w * 0.76, w * 0.32, w, 7, 0.36, slate);
  land.beam(gold, [x, h, z], [x, h + w * 1.88, z], w * 0.046);
  for (const d of [-1, 1]) {
    const a: Point = [x + d * w * 0.086, h + w * 1.79, z];
    const b: Point = [x + d * w * 0.86, h + w * 0.24, z + 1];
    const c: Point = [x + d * w * 0.086, h + w * 0.3, z + w * 0.32];
    water.triangle(a, b, c, d === 1 ? ivory : "#c67f4c");
  }
  water.triangle(
    [x - w, sea + 0.3, z],
    [x - w * 2.79, sea + 0.3, z - w * 0.3],
    [x - w, sea + 0.3, z - w * 0.24],
    "#81c0b7",
  );
  mist.haze(ink, x + w * 0.25, sea + 0.45, z + w * 0.08, w * 1.3, w * 0.66, 0.69);
}

/** A small repeating grain for the hand-painted stone, timber and grass, in map units. */
export function surfaceGrain() {
  const size = 128,
    pixels = new Uint8Array(size * size * 4),
    rng = random(4903);
  for (let i = 0; i < pixels.length; i += 4) {
    const base = rng() < 0.045 ? 151 : 209 + rng() * 46;
    pixels[i] = base;
    pixels[i + 1] = base;
    pixels[i + 2] = base - rng() * 6;
    pixels[i + 3] = 255;
  }
  const grain = new DataTexture(pixels, size, size);
  grain.wrapS = grain.wrapT = RepeatWrapping;
  grain.magFilter = LinearFilter;
  grain.minFilter = LinearMipmapLinearFilter;
  grain.generateMipmaps = true;
  grain.needsUpdate = true;
  return grain;
}

function projectGrain(mesh: BufferGeometry) {
  const pos = mesh.getAttribute("position");
  const uv = new Float32Array(pos.count * 2);
  for (let i = 0; i < pos.count; i++) {
    uv[i * 2] = (pos.getX(i) + 0.32 * pos.getY(i)) / 239;
    uv[i * 2 + 1] = (pos.getZ(i) - 0.76 * pos.getY(i)) / 239;
  }
  mesh.setAttribute("uv", new Float32BufferAttribute(uv, 2));
  return mesh;
}

function cottage(g: Garden, x: number, z: number, height: number, roof: string, yaw: number) {
  const { land: m, mist } = g;
  const w = height * 1.287;
  const point = (a: number, b: number, c: number): Point => [
    x + w * (a * Math.cos(yaw) + c * Math.sin(yaw)),
    b * height,
    z + w * (c * Math.cos(yaw) - a * Math.sin(yaw)),
  ];
  m.block("#dcc094", x, height * 0.5, z, w, height, w * 0.744, yaw);
  for (const dir of [-1, 1]) {
    m.triangle(point(-0.5, 1, dir * 0.372), point(0.5, 1, dir * 0.372), point(0, 1.79, dir * 0.372), "#ecbc81");
    m.quad(
      point(0.618 * dir, 0.95, -0.51),
      point(0.618 * dir, 0.95, 0.51),
      point(0, 1.79, 0.51),
      point(0, 1.79, -0.51),
      shade(roof, 0.77),
      roof,
    );
    m.beam(wood, point(0.45 * dir, 0, 0.36), point(0.45 * dir, 1, 0.36), 1.31);
  }
  m.beam("#eca857", point(0, 1.79, 0.534), point(0, 1.79, -0.534), 1);
  m.block("#5c4032", ...point(-0.294, 1.29, -0.131), w * 0.175, height * 0.922, w * 0.181, yaw);
  m.block("#372532", ...point(0, 0.333, 0.393), w * 0.27, height * 0.62, w * 0.09, yaw);
  mist.haze(ink, x + w * 0.18, 0.938, z + w * 0.2, w * 1.17, w * 0.84, 0.83);
}

function stream(g: Garden, path: number[][], lava = false) {
  const { water, land } = g;
  const side = ([x, z, w]: number[], d: number, y: number): Point => [x + w * d, y, z];
  for (let i = 0; i < path.length - 1; i++) {
    const a = path[i],
      b = path[i + 1];
    const channel = (width: number, y: number, c: string, d: string) => {
      water.quad(side(a, -width, y), side(a, width, y), side(b, width, y), side(b, -width, y), c, d);
    };
    channel(1.36, 0.47, lava ? "#492233" : "#23585d", lava ? "#431f2d" : "#477462");
    channel(1, 0.72, lava ? "#f8461a" : "#28a0ad", lava ? "#f77020" : "#2bb6bb");
    channel(0.483, 0.93, lava ? "#ffac31" : "#61d3c9", lava ? "#ffdc47" : "#41b9b8");
    if (i % 2 === 0)
      for (const d of [-1, 1]) {
        land.gem(lava ? "#573140" : "#8a8967", a[0] + a[2] * 1.25 * d, 1, a[1], 6, 4, 5);
      }
  }
}

function outposts(g: Garden) {
  const { land, mist, water, rng } = g;
  // A headwater, the sanctuary spring and a molten spillway descend to the sea.
  stream(g, [
    [277, 123, 6],
    [255, 147, 9],
    [243, 166, 11],
    [250, 178, 13],
    [264, 218, 19],
  ]);
  stream(g, [
    [282, 572, 19],
    [260, 587, 16],
    [220, 599, 12],
    [205, 633, 10],
    [201, 670, 13],
  ]);
  stream(
    g,
    [
      [920, 586, 8],
      [967, 604, 6],
      [978, 639, 8],
      [1019, 645, 5],
      [1038, 665, 7],
    ],
    true,
  );
  stream(
    g,
    [
      [901, 492, 5],
      [842, 501, 3],
      [849, 522, 4],
      [808, 534, 3],
      [801, 563, 4],
    ],
    true,
  );
  for (const [x, z, h, angle] of [
    [118, 264, 18, -0.18],
    [144, 271, 22, 0.47],
    [136, 295, 16, -0.28],
    [378, 204, 18, 0.19],
    [403, 198, 15, 0.33],
    [369, 183, 14, -0.22],
    [791, 226, 18, 0.31],
    [768, 247, 16, 0.56],
    [1054, 222, 17, -0.38],
    [1038, 203, 16, 0.24],
    [132, 517, 18, 0.39],
    [151, 502, 15, -0.34],
    [182, 596, 17, -0.21],
    [147, 585, 18, 0.26],
    [1066, 514, 19, 0.33],
    [1079, 539, 14, -0.48],
    [788, 581, 21, -0.35],
    [809, 598, 14, 0.11],
    [511, 628, 15, -0.37],
    [493, 641, 13, 0.24],
    [697, 634, 17, -0.41],
    [669, 651, 15, -0.25],
  ]) {
    const paint = z < 375 ? (x < 600 ? "#c84b32" : "#3f8ba2") : x < 440 ? "#417449" : x < 750 ? "#366074" : "#823834";
    cottage(g, x, z, h, paint, angle);
  }
  for (const [x, z, a] of [
    [182, 285, 0.222],
    [379, 282, -0.337],
    [530, 641, 0.31],
    [691, 594, -0.25],
  ]) {
    for (let i = 0; i < 7; i++) {
      const o = (i - 3) * 5.65;
      land.block(
        i % 2 ? "#bd823c" : "#e8b94c",
        x + Math.sin(a) * o,
        1.02,
        z + Math.cos(a) * o,
        42 + (i % 3) * 2,
        2,
        5,
        a,
      );
    }
  }
  for (let i = 0; i < coasts.length; i++) {
    const region = coasts[i];
    const bright = ["#ebcf72", "#a1dbcd", "#c2ef6e", "#eb883b", "#da503b", "#e3c46b", "#bc8950"][i];
    for (let j = 0; j < (i < 4 ? 94 : 36); j++) {
      const a = rng() * tau,
        ratio = 0.46 + 0.39 * rng();
      const x = region.x + region.rx * ratio * Math.cos(a),
        z = region.z + region.rz * ratio * Math.sin(a);
      const r = 1.2 + rng() * 3.7;
      if (j % 5 === 0) {
        land.gem(rng() < 0.5 ? region.moss : region.rock, x, 1, z, r * 1.8, r, r * 1.45, 5);
      } else {
        const tip = shade(bright, 0.656 + rng() * 0.57);
        land.triangle([x - r, 1.39, z], [x + r, 1.39, z], [x + r * 0.35, 2.12 + r * 0.69, z - r * 0.57], tip);
      }
    }
  }
  // A broken wharf, bollards and the wakes cast by two moored boats.
  for (const [x, z, dir] of [
    [95, 252, -1],
    [1089, 238, 1],
    [465, 641, -1],
    [1091, 586, 1],
  ]) {
    for (let i = 0; i < 9; i++) {
      const tx = x + dir * i * 7,
        tz = z + i * 3;
      land.block(i % 2 ? "#95522d" : "#bf7741", tx, -i * 4.4, tz, 8, 5, 21, dir * -0.4);
      if (i % 3 === 0) {
        for (const side of [-1, 1]) land.drum(wood, tx, -25, tz + side * 9, 2.59, 68 - i * 8, 2.6, 6);
      }
    }
    mist.haze("#00111d", x + dir * 52, sea + 4, z + 33, 44, 16, 0.67);
    for (const side of [-1, 1])
      water.block("#74bdb4", x + dir * 69, sea + 2, z + 31 + side * 9, 12, 1, 1.2, side * 0.3);
  }
}

/** Static art direction in a 1200 × 800 map space. Sea level stays below every district. */
export function sculptTerrain(held: string[], secured: boolean) {
  const g: Garden = { land: new Model(), water: new Model(), mist: new Model(true), rng: random(61345) };
  ocean(g);
  const edges = coasts.map((site, i) => {
    const biome =
      secured && site.site === "boss" ? { ...site, top: "#9db070", moss: "#487a56", rock: "#7b6756" } : site;
    return coast(g, biome, i, held.includes(site.site));
  });
  falls(g, edges[0], 1.32);
  falls(g, edges[1], 0.95);
  falls(g, edges[2], 2.03);
  falls(g, edges[3], 1.01, true);
  falls(g, edges[5], 1.8);
  for (const [a, b, start, stop, bend] of roads) road(g, a, b, start, stop, bend);
  for (const [x, z, h] of [
    [135, 178, 74],
    [181, 148, 92],
    [230, 136, 55],
    [359, 148, 60],
    [391, 183, 80],
    [438, 206, 45],
    [775, 153, 62],
    [812, 127, 83],
    [853, 119, 56],
    [1038, 158, 95],
    [1075, 195, 62],
    [121, 525, 83],
    [168, 470, 69],
    [214, 457, 46],
    [402, 489, 77],
    [426, 516, 42],
    [797, 500, 61],
    [832, 459, 90],
    [897, 449, 58],
    [1030, 480, 80],
    [1086, 544, 49],
    [527, 88, 57],
    [666, 82, 74],
    [704, 117, 57],
    [499, 123, 51],
    [518, 551, 65],
    [666, 541, 48],
    [701, 573, 68],
  ]) {
    const dark = z < 135 && x > 450 && x < 730 && !secured;
    const volcanic = x > 740 && z > 426 && !secured;
    const stone = dark ? "#61435d" : volcanic ? "#7c4440" : "#627880";
    peak(g, x, z, h, stone, !dark && !volcanic);
    peak(g, x + 24, z + 12, h * 0.58, stone, !dark && !volcanic);
  }
  for (const [x, z, n, h] of [
    [114, 229, 7, 33],
    [185, 201, 7, 43],
    [341, 176, 5, 31],
    [425, 255, 9, 32],
    [171, 294, 7, 37],
    [786, 200, 7, 37],
    [1005, 155, 5, 31],
    [1066, 247, 7, 36],
    [815, 275, 5, 29],
    [161, 567, 11, 43],
    [238, 461, 8, 39],
    [363, 472, 9, 47],
    [423, 563, 7, 33],
    [361, 621, 9, 28],
    [780, 537, 5, 33],
    [946, 466, 5, 30],
    [1048, 565, 7, 41],
    [992, 625, 4, 26],
    [483, 607, 6, 38],
    [686, 616, 5, 32],
    [634, 546, 4, 28],
  ]) {
    const forest =
      x < 485 && z > 400
        ? "#28845d"
        : x > 735 && z > 420
          ? "#c2673d"
          : x > 710
            ? "#366476"
            : x < 450
              ? "#466c49"
              : "#355f50";
    grove(g, x, z, n, h, forest);
  }
  for (const [x, z, w] of [
    [69, 364, 16],
    [411, 685, 16],
    [686, 279, 13],
    [1148, 405, 20],
    [779, 699, 17],
    [350, 57, 14],
  ]) {
    cutter(g, x, z, w);
  }
  for (const [x, z] of [
    [60, 111],
    [51, 646],
    [80, 711],
    [382, 744],
    [1114, 51],
    [1130, 673],
    [772, 48],
    [113, 415],
  ]) {
    for (let i = 0; i < 7; i++) {
      const w = g.rng() * 13 + 4;
      const u = x + (g.rng() - 0.5) * 73,
        v = z + (g.rng() - 0.5) * 47;
      const foam = sea + 0.92;
      g.water.triangle(
        [u - w * 1.24, foam, v],
        [u - w * 0.53, foam, v + w * 0.919],
        [u - w * 0.436, foam, v + w * 0.699],
        "#8bc9b6",
      );
      if (i % 3)
        g.water.triangle(
          [u - w * 0.53, foam, v + w * 0.919],
          [u + w, foam, v + w * 0.61],
          [u + w * 0.31, foam, v + w * 0.634],
          "#559d9e",
        );
      g.land.gem(i % 2 ? "#3f5b65" : "#5d737a", u, sea + 3, v, w, w * 1.3, w * 0.74);
      if (i % 2 === 0) g.mist.haze("#03162a", u + 4, sea + 1.13, v + 5, w * 1.55, w * 0.992, 0.712);
    }
  }
  outposts(g);
  return { land: projectGrain(g.land.finish()), water: g.water.finish(), mist: g.mist.finish() };
}
