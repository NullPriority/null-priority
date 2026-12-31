import { DoubleSide, Group, Mesh, MeshBasicMaterial, MeshStandardMaterial } from "three";
import { screenToWorld, unprojectPoint, type BoardLayout, type Rect, type Size } from "../../boardLayout.ts";
import { obstructions } from "../visitPath.ts";
import { ease as smooth, noHit } from "../motionMath.ts";
import { garden, stratify } from "./formations.ts";
import { Relief, cos, fract, hash, sin, tau } from "./relief.ts";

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

export type Space = { size: Size; unit: number; perspective: boolean; blocked: Rect[] };

export function bankSpace(size: Size, layout: BoardLayout, perspective: boolean, reserved: readonly Rect[]): Space {
  // Use the actual instrument and lamp placements. The lotus can move to
  // another opening as lands are tapped or a lane fills.
  const blocked = obstructions(layout, size, perspective).concat(reserved);
  const unit = Math.min(size.width / 1600, size.height / 1000);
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
