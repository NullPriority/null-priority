import { useLayoutEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import {
  BufferGeometry,
  Color,
  DoubleSide,
  Float32BufferAttribute,
  Group,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
} from "three";
import type { World } from "../worlds";
import { screenToWorld, unprojectPoint, type BoardLayout, type Rect, type Size } from "../boardLayout";
import { clearOf, obstructions } from "./visitPath";

type Props = { world: World; size: Size; layout: BoardLayout; perspective: boolean; enabled: boolean };
const { sin, cos, abs, pow, PI } = Math,
  tau = PI * 2;
const clamp = (v: number) => Math.max(0, Math.min(1, v));
const smooth = (v: number) => clamp(v) ** 2 * (3 - 2 * clamp(v));
const fract = (x: number) => x - Math.floor(x);
function hash(seed: number) {
  let state = (seed ^ 0x9e3779b9) >>> 0;
  return () => ((state = (Math.imul(state, 1664525) + 1013904223) | 0) >>> 0) / 4294967296;
}
const path = (count: number) => Array.from({ length: count }, (_, i) => i);
const paint = (tone: string) => new Color(tone);
type Vertex = [number, number, number];
type Surface = (u: number, v: number) => [Vertex, Color, number?];

// Stone, inset veins, damp vegetation and smaller scree are baked into one
// local mesh per rock garden. Each contact patch uses a second, shared shader.
class Relief {
  positions: number[] = [];
  colors: number[] = [];
  indices: number[] = [];
  constructor(public translucent = false) {}
  patch(cols: number, rows: number, point: Surface, loop = true) {
    const first = this.positions.length / 3;
    const n = loop ? cols : cols + 1;
    for (let j = 0; j <= rows; j++)
      for (let i = 0; i < n; i++) {
        const [p, c, alpha] = point(i / cols, j / rows);
        this.positions.push(...p);
        this.colors.push(c.r, c.g, c.b);
        if (this.translucent) this.colors.push(alpha ?? 1);
        if (j === rows || i === cols) continue;
        const a = first + j * n + i,
          b = first + j * n + ((i + 1) % n);
        this.indices.push(a, b, a + n, b, b + n, a + n);
      }
  }
  geometry() {
    const g = new BufferGeometry();
    g.setAttribute("position", new Float32BufferAttribute(this.positions, 3));
    g.setAttribute("color", new Float32BufferAttribute(this.colors, this.translucent ? 4 : 3));
    g.setIndex(this.indices);
    if (!this.translucent) g.computeVertexNormals();
    g.computeBoundingSphere();
    g.computeBoundingBox();
    return g;
  }
}
const slate = paint("#496177"),
  dusk = paint("#142a3a"),
  granite = paint("#9fb4be"),
  lichen = paint("#758853");
const stem = paint("#22594b"),
  reed = paint("#8aa568"),
  moon = paint("#b3dfd6"),
  quartz = paint("#7dabad");
const jade = paint("#276757"),
  silt = paint("#23525b"),
  foam = paint("#99dfd9"),
  deep = paint("#031425");

// Radial distances to a tilted set of cleavage planes, softened where two
// planes meet. The layers all share the same long axis and mineral bands.
function stratify(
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
function garden(m: Relief, rnd: () => number, origin: Vertex, factor: number, crystals: boolean) {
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

const noHit = () => undefined;
type Cluster = {
  group: Group;
  edge: number;
  shore: number;
  depth: number;
  radX: number;
  radY: number;
  phase: number;
  stratum: number;
  speed: number;
};
// Deliberately irregular anchor distances. Open water separates each of
// the larger shelves. Smaller formations ride the far current.
const banks = [
  // edge (-1 left, +1 right), distance from bank, position, size, seed
  [-1, 31, 194, 0.55, 189],
  [-1, 48, 424, 0.76, 571],
  [-1, 54, 664, 0.54, 61],
  [-1, 11, 854, 0.73, 313],
  [-1, 83, 1097, 0.45, 204],
  [1, 79, 158, 0.73, 816],
  [1, 76, 349, 0.97, 176],
  [1, 48, 523, 0.55, 34],
  [1, 96, 845, 0.85, 560],
  [1, 14, 990, 0.84, 499],
  [1, 48, 1171, 0.55, 1762],
] as const;

export function carveMoonBank() {
  const root = new Group();
  root.name = "Moonpool · current";
  const rock = new MeshStandardMaterial({ vertexColors: true, roughness: 0.64, metalness: 0.132, side: DoubleSide });
  const wet = new MeshBasicMaterial({
    vertexColors: true,
    transparent: true,
    opacity: 0.97,
    depthWrite: false,
    side: DoubleSide,
  });
  wet.forceSinglePass = true;
  const clusters: Cluster[] = [];
  for (const [edge, shore, depth, scale, seed] of banks) {
    const rnd = hash(seed),
      j = (n: number) => (rnd() * 2 - 1) * n;
    const stone = new Relief(),
      water = new Relief(true);
    const group = new Group();
    group.name = "Slate shelf " + seed;
    // A shallow cleavage slope runs through each group. The same stone
    // extends below the waterline, so pitching it cannot reveal a disc.
    const a = j(1.28),
      rx = 35 + rnd() * 13,
      rz = rx * (0.59 + rnd() * 0.31),
      h = 17 + rnd() * 14;
    stratify(stone, water, rnd, 0, 0, rx, rz, h, a, true);
    const sign = rnd() > 0.5 ? 1 : -1;
    const b = a + sign * (0.48 + rnd() * 0.42);
    const dx = rx * 0.93 * cos(b),
      dz = rx * 0.93 * sin(b),
      stand = rx * (0.48 + 0.26 * rnd());
    stratify(stone, water, rnd, dx, dz, stand, stand * 0.65, h * (0.51 + rnd() * 0.48), a + j(0.46), scale > 0.65);
    for (let k = 0; k < (scale > 0.8 ? 4 : 3); k++) {
      const angle = a + k * 0.34 - 1.41 + sign * j(0.58);
      const offset = (k % 2 === 0 ? rz : rx) * (1.24 + rnd() * 0.48);
      const w = 4 + rnd() * 8;
      stratify(
        stone,
        water,
        rnd,
        cos(angle) * offset,
        sin(angle) * offset,
        w,
        w * (0.46 + 0.5 * rnd()),
        3 + w * 0.47,
        a + j(0.36),
        false,
      );
    }
    if (seed % 3 !== 1 || seed === 499)
      garden(stone, rnd, [j(rx * 0.28), h * 0.97, j(rz * 0.21)], scale > 0.65 ? 1 : 0.88, seed === 176 || seed === 499);
    const slab = new Mesh(stone.geometry(), rock),
      wash = new Mesh(water.geometry(), wet);
    slab.name = "Tilted shale · vein and living root";
    wash.name = "Meniscus and shadow";
    slab.castShadow = true;
    slab.receiveShadow = true;
    slab.raycast = noHit;
    wash.raycast = noHit;
    const box = slab.geometry.boundingBox!;
    const x = Math.max(-box.min.x, box.max.x);
    const z = Math.max(-box.min.z, box.max.z);
    group.add(slab, wash);
    root.add(group);

    clusters.push({
      group,
      edge,
      shore,
      depth,
      radX: (x + 0.154 * z + box.max.y * 0.11) * scale + 2,
      radY: (z + 0.162 * x + box.max.y * 0.54) * scale + 2,
      stratum: scale,
      speed: edge === 1 ? 13.2 : 9.4,
      phase: fract(seed * 0.1438) * tau,
    });
  }
  function dispose() {
    for (const child of root.children)
      for (const mesh of child.children) {
        if (mesh instanceof Mesh) mesh.geometry.dispose();
      }
    rock.dispose();
    wet.dispose();
  }
  return { root, clusters, dispose };
}

type Space = { size: Size; unit: number; perspective: boolean; blocked: Rect[] };
export function bankSpace(size: Size, layout: BoardLayout, perspective: boolean): Space {
  const blocked = obstructions(layout, size, perspective);
  const unit = Math.min(size.width / 1600, size.height / 1000);
  // Match the Moon Lotus placement contract before choosing a path for
  // the nearest shelf, including the fallback for a full local battlefield.
  const radius = 72 * unit;
  for (const offset of [0, -96, 105, -181, 170, -296, -399]) {
    const x = Math.min(size.width - radius * 1.4, (size.width * 1460) / 1600);
    const y = (size.height * (697 + offset)) / 1000;
    if (y < radius * 1.1 || y + radius > size.height * 0.92) continue;
    const q = { x: x + radius * 0.18, y: y - radius * 0.15 };
    if (!clearOf(q, blocked, radius)) continue;
    blocked.push({ x: q.x - radius, y: q.y - radius, width: 2 * radius, height: 2 * radius });
    break;
  }
  // Give the collapsed hand and the top-right controls their own margins.
  blocked.push({ x: size.width - 174 * unit, y: 0, width: 174 * unit, height: 38 * unit });
  return { size, unit, perspective, blocked };
}

export function settleBank(bank: ReturnType<typeof carveMoonBank>, space: Space, seconds: number) {
  const { size, unit, perspective, blocked } = space;
  for (const rock of bank.clusters) {
    const { group, phase, speed, depth, radX, radY, edge } = rock;
    // Eddy speed varies continuously. The banks drift at different rates;
    // the loop seam is outside the frustum at both ends of the current.
    const t = seconds;
    const elevation = depth - speed * t + 19 * sin(t * 0.41 + phase) + 8 * sin(t * 0.73 - phase);
    const track = fract((elevation + 127) / 1300) * 1300 - 127;
    const y = (size.height * track) / 1000;
    const lens = perspective ? 1 + ((y - size.height * 0.5) * 0.2447) / size.height : 1;
    const scale = (unit * rock.stratum) / lens;
    const crest = sin(t * 0.57 + phase);
    const drift = rock.shore + 18 * crest + 8.2 * sin(t * 0.86 + phase * 3.1);
    let inset = drift * unit;
    // A shelf rounds occupied wells before its tallest edge reaches them.
    // Approach each obstacle continuously instead of jumping lanes.
    for (const b of blocked) {
      const reach = edge === 1 ? size.width - b.x - b.width : b.x;
      if (reach > inset + (radX + 6) * unit) continue;
      const dy = Math.max(b.y - y, y - b.y - b.height) - radY * unit;
      const room = reach - (radX + 5) * unit;
      const arc = smooth((dy - 4 * unit) / (85 * unit));
      inset = Math.min(inset, room + arc * Math.max(0, (rock.shore + 26.2) * unit - room));
    }
    const x = edge === 1 ? size.width - inset : inset;
    const q = perspective ? unprojectPoint({ x, y }, size, 0) : { x, y };
    const [u, v, w] = screenToWorld(q, size, 0);
    group.position.set(u, v, w);
    group.scale.setScalar(scale);
    group.rotation.y = 0.126 * sin(t * 0.3 + phase * 1.63) + 0.026 * cos(t * 0.7);
    const slateBody = group.children[0];
    slateBody.position.y = 0.54 * sin(1.57 * t + phase);
    slateBody.rotation.set(0.035 * crest, 0, 0.031 * sin(1.34 * t - phase));
    group.children[1].scale.set(1 + 0.039 * sin(2.24 * t + phase), 1, 1.016 + 0.023 * cos(2.24 * t - phase));
    group.visible = y > -radY * unit * 1.28 && y < size.height + radY * unit * 1.28 && inset > -radX * unit * 1.25;
  }
}
type Advance = { start: number; next: number; duration: number; distance: number };
function Shelves({ size, layout, perspective, enabled }: Props) {
  const bank = useMemo(carveMoonBank, []);
  const space = useMemo(() => bankSpace(size, layout, perspective), [size, layout, perspective]);
  const gl = useThree((state) => state.gl);
  const invalidate = useThree((state) => state.invalidate);
  const time = useRef(0),
    advance = useRef<Advance | null>(null);
  const canvas = gl.domElement,
    owner = canvas.ownerDocument.defaultView!;
  const reduced = useMemo(() => owner.matchMedia("(prefers-reduced-motion: reduce)"), [owner]);

  useLayoutEffect(() => () => bank.dispose(), [bank]);
  useLayoutEffect(() => {
    settleBank(bank, space, time.current);
    invalidate();
  }, [bank, space, invalidate]);

  useLayoutEffect(() => {
    if (!enabled) return;
    const field = canvas.closest("#meridian-battlefield");
    let lastVisit = -Infinity;
    const pause = () => {
      advance.current = null;
      delete canvas.dataset.stoneDrift;
    };
    // The same public actions and exploration pulses that stir the water
    // move the bank. No permanent timer, no shader clock and no idle RAF.
    const roll = (pass: boolean) => {
      if (owner.document.hidden || reduced.matches) return;
      const now = owner.performance.now();
      const old = advance.current;
      if (old && now - old.start < old.duration * 0.84) return;
      if (pass && now - lastVisit < 7200) return;
      lastVisit = now;
      const duration = pass ? 2730 : 4470;
      advance.current = { start: now, next: time.current, duration, distance: duration / 1000 };
      canvas.dataset.stoneDrift = pass ? "wake" : "current";
      invalidate();
    };
    const current = () => roll(false);
    const passing = (event: PointerEvent) => {
      if (event.target !== canvas || event.buttons || advance.current) return;
      if (event.offsetX > canvas.clientWidth * 0.887 || event.offsetX < canvas.clientWidth * 0.102) roll(true);
    };
    field?.addEventListener("meridian-rim", current);
    canvas.addEventListener("pointermove", passing, { passive: true });
    owner.document.addEventListener("visibilitychange", pause);
    reduced.addEventListener("change", pause);
    return () => {
      pause();
      field?.removeEventListener("meridian-rim", current);
      canvas.removeEventListener("pointermove", passing);
      owner.document.removeEventListener("visibilitychange", pause);
      reduced.removeEventListener("change", pause);
    };
  }, [enabled, canvas, owner, reduced, invalidate]);
  useFrame(() => {
    const cue = advance.current;
    if (!cue || !enabled || reduced.matches || owner.document.hidden) return;
    const u = clamp((owner.performance.now() - cue.start) / cue.duration);
    time.current = cue.next + cue.distance * smooth(u);
    settleBank(bank, space, time.current);
    if (u < 1) invalidate();
    else {
      advance.current = null;
      delete canvas.dataset.stoneDrift;
    }
  });
  return <primitive object={bank.root} />;
}

export function DriftingStone(props: Props) {
  if (props.world !== "tide" || props.size.width < 680 || props.size.height < 430) return null;
  return <Shelves {...props} />;
}
