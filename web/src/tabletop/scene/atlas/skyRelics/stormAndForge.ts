import { brass, gold, ink, metal, shine, sides, silver, type V } from "../../characters/sculpt.ts";
import {
  PI, at, blade, coal, cos, energy, frost, head, hoop, hot, indices, iron, oldGold, pewter, pin, point, relic, sin,
  stations, strut, turn,
} from "./craft.ts";

export function storm() {
  const b = head("storm");
  turn(b, iron, [[0.2, 0.1], [0.2, 30], [1.7, 38], [4, 39], [6, 33], [8, 30], [11, 18], [12, 0.02]], 12);
  hoop(b, pewter, 36, 4, 1.35, 24);
  hoop(b, frost, 32, 6, 0.7);
  stations(15, (_, a) => {
    const [x, , z] = at(35, 4.7, a);
    strut(b, gold, [x, 4.7, z], at(31, 8.9, a), 1.8, 0.52, 6);
    pin(b, ink, x, 6, z, 1.22);
    point(b, shine("#81bdec"), x, 7, z, 0.68, 4);
  });
  hoop(b, brass, 29.6, 8, 1.45);
  turn(b, oldGold, [[10, 4], [12, 16], [15, 16], [15, 12], [24, 8], [34, 9], [36, 12], [39, 3]], 12);
  for (let n = 0; n < 6; n++) hoop(b, n % 2 ? pewter : brass, 12 - n * 0.41, 16 + n * 3.1, 1.4, 18);
  // Splayed carved vanes have independent brass terminals at the zenith.
  stations(5, (i, a) => {
    const post = b.branch("terminal-" + i);
    post.bone.rotation.y = a + PI;
    blade(post, iron, [[-2, 5, 18], [-7, 4, 31], [-5, 7, 40], [0, 4, 52], [5, 7, 40], [7, 4, 31], [2, 5, 18]], 3.4);
    post.sweep(pewter, [[0, 8, 32, 5], [0, 21, 43, 4], [0, 34, 44, 4.2], [0, 42, 39, 3], [0, 51, 36, 0.4]], 1, 12, [1, 0, 0], 2);
    post.sweep(shine("#58abff", 0.74), [[0, 8, 37, 1.1], [0, 23, 47, 0.9], [0, 34, 48, 0.7], [0, 39, 43, 0.4]], 1, 6, [1, 0, 0], 2);
    strut(post, gold, [0, 39, 41], [0, 46, 37], 4.2, 2.5);
    pin(post, frost, 0, 49, 36, 2.3);
    for (const d of sides) {
      post.sweep(brass, [[d * 3, 8, 32, 0.54], [d * 4, 21, 43, 0.83], [d * 5, 34, 44, 0.75], [d * 3, 42, 39, 0.72]], 1, 6, [1, 0, 0], 1);
      strut(post, oldGold, [d * 3, 11, 40], [d * 1.65, 16, 47], 1.2, 0.1, 6);
    }
    post.sweep(iron, [[0, 6, 45, 2], [0, 16, 49, 1.5], [0, 29, 53, 0.12]], 1, 8);
    point(post, gold, 0, 8, 47, 3.3);
    point(post, frost, 0, 10, 47, 2);
    post.close();
  });
  const crystal = b.branch("gale-prism", [0, 48, 0]);
  turn(crystal, metal("#54abc8"), [[-18, 0.2], [-8, 11], [-4, 12], [13, 10], [23, 0.1]], 6);
  turn(crystal, shine("#59cbff"), [[-16, 0.2], [-9, 9], [0, 12.6], [10, 11], [19, 0.5]], 5);
  for (const y of [-7, 9]) hoop(crystal, gold, 10.8, y, 1.24, 12);
  stations(6, (_, a) => strut(crystal, frost, at(12.25, -4, a), at(10.3, 12, a), 0.62, 0.26, 5));
  crystal.close();
  // Toroidal field cages tilt in opposite directions. They never intersect
  // the crystal or the pointed finials, even at full charge.
  const cage = b.branch("field-cage", [0, 48, 0]);
  hoop(cage, silver, 24, 0, 1.48, 40);
  hoop(cage, shine("#34bfff"), 24, 1.2, 0.56, 36);
  stations(5, (_, a) => {
    const [x, , z] = at(24, 0, a);
    pin(cage, brass, x, 0, z, 3.35);
    point(cage, frost, x, 2.1, z, 2.4);
  });
  cage.close();
  const arcs = b.branch("voltaic-filaments", [0, 48, 0]);
  stations(5, (_i, a) => {
    const ray = [at(11, 0, a), at(16, 1, a + 0.11), at(17, 0, a - 0.12), at(23, 0, a), at(27, 2, a - 0.08), at(29, 0.5, a + 0.11), at(36, 1, a)] as V[];
    for (let k = 0; k < ray.length - 1; k++) strut(arcs, frost, ray[k], ray[k + 1], 0.79, 0.51, 5);
  });
  arcs.bone.rotation.y = PI;
  arcs.close();
  return relic(b, [1468, 615], 73, (t, p) => {
    crystal.bone.rotation.y = t * 0.71 + 1.17 * p;
    crystal.bone.position.y = 48 + 1.3 * sin(t * 1.7) + p * 2.4;
    cage.bone.rotation.set(0.27 * sin(t * 1.5) + 0.28 * p, -t * 0.57, 0.23 * cos(t * 0.75));
    arcs.bone.visible = p > 0.36;
    arcs.bone.rotation.z = 0.08 * p * sin(t * 24);
  });
}

export function forge() {
  const b = head("forge");
  turn(b, coal, [[0.3, 0.1], [0.3, 32], [3, 41], [8, 40], [13, 31], [20, 35], [26, 39], [29, 38], [30, 28], [15, 21], [14, 0.1]], 16, [0, 0, 0], 0.035);
  hoop(b, brass, 37, 6, 2.05, 16);
  hoop(b, hot, 35, 19, 1.65, 16);
  hoop(b, iron, 34.6, 22, 2.2, 16);
  stations(24, (_, a) => {
    strut(b, oldGold, at(38, 9, a), at(39.5, 5, a), 1, 0.58);
    strut(b, gold, at(39.4, 26, a), at(37, 24, a), 1.1, 0.64);
  });
  hoop(b, oldGold, 38, 27, 2, 16);
  turn(b, metal("#973d24"), [[14, 0.1], [20, 29], [24, 26], [24, 0.1]], 24);
  const hearth = b.branch("molten-whorl", [0, 24, 0]);
  turn(hearth, hot, [[-2, 0.2], [-2, 24], [0, 26], [0.2, 17], [0.6, 0.1]], 28);
  // Uneven cooled crust over hot circulating material in the open die.
  for (let i = 0; i < 4; i++) {
    const a = i * (2 * PI) / 4;
    const flow: V[] = Array.from({ length: 14 }, (_, k) => at(7 + k * 1.1 + 2 * sin(i * 4 + k * 0.72), 1 + 0.62 * sin(k * 0.52), a + k * 0.139));
    hearth.line(shine("#ffcb5c"), flow, 1, 1, 6, 1);
    for (let k = 0; k < 3; k++) {
      const [x, , z] = at(5 + k * 7, 0, a + 0.48 * k);
      const w = 1.7 + 2.3 * (0.5 + 0.5 * sin(i * 9 + k));
      hearth.oval(metal(k % 2 ? "#63302b" : "#9c331e"), [x, 2.1, z], [w * 1.37, 0.95, w], [0.06, -a, 0.06], 8, 5);
      pin(hearth, shine("#fff597"), x + w, 2.2, z + 0.5, 1.2);
    }
  }
  hearth.close();
  stations(8, (_, a) => {
    const skirt = [at(31, 23, a - 0.16), at(42, 22, a - 0.10), at(48, 5, a), at(42, 22, a + 0.1), at(31, 23, a + 0.16)];
    blade(b, iron, skirt, 4);
    const [x, y, z] = at(42, 23, a);
    point(b, shine("#ff8a33"), x, y, z, 2.55, 5);
  });
  const gates = sides.map(side => {
    const gate = b.branch("heat-shutter-" + side, [side * 32, 31, 0]);
    const surface: V[] = [[-side * 6, 0, -22], [-side * 20, 0, -27], [-side * 30, 0, -22], [-side * 30, 0, 22], [-side * 20, 0, 27], [-side * 6, 0, 22], [side * 3, 0, 0]];
    blade(gate, metal("#a1462c"), surface, 4.4);
    blade(gate, coal, surface.map(([x, y, z]): V => [x, y + 2.4, z * 0.88]), 4.5);
    for (const n of [-1, 1]) {
      strut(gate, brass, [0, 0, n * 3], [0, 0, n * 19], 4.2);
      pin(gate, gold, 0, 0, n * 20, 3);
      strut(gate, oldGold, [0, 3, n * 14], [-side * 26, 5, n * 18], 1.5, 1);
      strut(gate, shine("#ff8f21"), [-side * 29, 4, n * 19], [-side * 29, 5, n * 2], 0.94);
    }
    blade(gate, gold, [[-side * 8, 7, 0], [-side * 19, 8, -11], [-side * 27, 7, 0], [-side * 19, 8, 11]], 2.2);
    point(gate, hot, -side * 19, 10, 0, 4.4);
    for (const d of sides) {
      for (let k = 0; k < 4; k++) {
        const x = side * (-7 - 5.6 * k);
        strut(gate, brass, [x, 4.2, d * 10], [x, 5.5, d * 18], 0.72, 1.1);
        pin(gate, gold, x, 6.3, d * 15, 1.01);
      }
    }
    return gate.close();
  });
  const motes = indices(5).map(i => {
    const m = b.branch("spark-" + i);
    m.gem(shine(i % 2 ? "#fff6a4" : "#fe6311"), [0, 0, 0], [1.1, 3.4, 1.4]);
    return m.close();
  });
  b.bone.rotation.y = -0.31;
  return relic(b, [1473, 607], 74, (t, p) => {
    hearth.bone.rotation.y = t * 0.29 + p * 0.9;
    gates.forEach((arm, i) => arm.rotation.z = -sides[i] * (0.44 + 0.095 * sin(t * 1.14) + 0.94 * energy(p)));
    motes.forEach((m, i) => {
      const phase = (t * 0.47 + i * 0.26) % 1;
      m.position.set(8 * sin(phase * 6 + i), 29 + phase * 45 * p, 13 * cos(phase * 4 + i));
      m.rotation.set(phase * 4, t * 0.87, phase * 6 + i);
      m.visible = p > 0.45 && phase < 0.94;
    });
  });
}
