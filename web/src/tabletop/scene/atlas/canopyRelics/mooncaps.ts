import { type Group, Vector3 } from "three";
import { Sculpt, metal, satin, silver, shine, sides, tau, type V } from "../../characters/sculpt.ts";
import {
  type Pose, sin, cos, PI,
  jade, frost,
  yAxis, zAxis, wire, brush, stone,
} from "./craft.ts";

export function mooncaps(m: Sculpt): Pose {
  const stoneColor = satin("#303453"), storm = metal("#314455");
  const fungi: Group[] = [], caps: Group[] = [], lights: Group[] = [];
  const seeds: V[] = [[-6, -8, 1], [24, 10, .73], [-31, 14, .54], [-7, 27, .36], [23, -19, .41]];
  const nimbus = [shine("#9f60ce", .22), shine("#4995b4", .3), shine("#d862ae", .18), shine("#717eda", .3), jade];
  // Each cap is a hollow, rolled loft. The skirt curls back to the stalk
  // so a raised or tilting mushroom reveals real ribs below the margin.
  for (const [i, [x, z, scale]] of seeds.entries()) {
    const rockRadius = 9 + 12 * scale;
    m.loft(i % 2 ? storm : stoneColor, [[1.12, rockRadius * .93, rockRadius * .91, z, x], [2, rockRadius, rockRadius, z, x], [6, rockRadius * .71, rockRadius * .79, z, x], [7, .21, .21, z, x]],
      (v, a) => { v.x += .81 * sin(3 * a + i); v.z += 1.3 * sin(a * 4 - i); }, undefined, 9, 1);
    const mushroom = m.branch("stalk-" + i, [x, 6.1, z]);
    const stalk = satin(i % 2 ? "#428798" : "#9573b5");
    brush(mushroom, stalk, [[0, 0, 0, 6.3, 5], [1, 4, 0, 5.1, 5], [3, 12, 1, 3.6, 3.4], [1, 24, 0, 3.7, 4], [-3, 34, -1, 4.5, 4.5], [0, 43, 0, 6.9, 5]], 1, zAxis, 13);
    wire(mushroom, shine("#68e1ce", .41), [[2, 1, 4], [4, 9, 4], [3, 23, 3], [-.11, 33, 3], [4, 42, 3]], .82);
    const cap = mushroom.branch("bell-" + i, [0, 42, 0]);
    const roll = (v: Vector3, a: number, u: number) => {
      const waviness = .93 + .088 * cos(3 * a + i * .5) + .04 * cos(7 * a);
      v.x *= waviness; v.z *= waviness;
      v.y += 1.31 * sin(4 * a + i * .71) * (1 - u) + .66 * sin(9 * a) * (1 - u);
    };
    cap.loft(nimbus[i], [[0, 24, 24], [3, 23, 23], [7, 17, 17], [13, 12, 12], [16, 5, 5], [17, .1, .1]],
      roll, (u, v) => .69 + .5 * v + .14 * sin(u * tau * 19), 24, 2);
    cap.loft(shine("#92faef", .48), [[-2, 6, 6], [-4, 14, 14], [-2.4, 21, 21], [.1, 24, 24]],
      roll, undefined, 24, 1);
    for (let j = 0; j < 12; j++) {
      const a = j * tau / 12;
      wire(cap, j % 2 ? frost : shine("#8452c8", .31), [[4 * cos(a), -1, 4 * sin(a)], [13 * cos(a), -4.4, 13 * sin(a)], [20 * cos(a), -2.7, 20 * sin(a)]], .65, 1, yAxis);
    }
    for (let j = 0; j < 16; j++) {
      const a = j * 2.41, r = 5 + 12 * ((j * 7) % 13) / 13;
      const position = new Vector3(r * cos(a), r < 12 ? 16 - (r - 5) * .437 : 13 - (r - 12) * 1.17, r * sin(a));
      roll(position, PI * .5 - a, .42);
      const k = 1.1 + .66 * sin(a);
      cap.oval(j % 4 ? shine("#ffe7eb", .62) : frost, position.toArray() as V, [k, 1.29, k], [0, 0, .41], 7, 4);
    }
    for (let i = 0; i < 8; i++) {
      const a = i * tau / 8;
      const pts: V[] = [];
      for (const [r, y, u] of [[5, 16, .77], [12, 13, .58], [17, 7, .36], [22, 4, .14]]) {
        const v = new Vector3(r * cos(a), y + .25, r * sin(a));
        roll(v, PI * .5 - a, u); pts.push(v.toArray() as V);
      }
      wire(cap, shine("#904187", .23), pts, .41, 1, yAxis);
    }
    fungi.push(mushroom.close()); caps.push(cap.close());
    if (i < 3) for (const side of sides) {
      brush(m, satin("#155d56"), [[x, 2.4, z, 1.5], [x + side * 12, 9, z + 5, 5.3, 1.42], [x + side * 18, 19, z - 2, .1]], 1, zAxis, 9);
      wire(m, metal("#84a06e"), [[x, 3, z + 1], [x + side * 12, 9, z + 6], [x + side * 18, 19, z - 2]], .53);
    }
  }
  for (let i = 0; i < 5; i++) {
    const spore = m.branch("spore-" + i);
    stone(spore, i % 2 ? frost : shine("#ffc2fe", .79), 0, 0, 0, 1.02, 1.36, 1.15);
    stone(spore, i % 2 ? silver : frost, 2 + i, -4, 3.2, .81, .91, .89);
    lights.push(spore.close());
  }
  return (t, p) => {
    for (const [i, stalk] of fungi.entries()) {
      const v = seeds[i][2];
      const phase = t * 1.92 + i * 1.49;
      stalk.scale.set(v, v * (.88 + .024 * sin(phase) + p * .14), v);
      stalk.rotation.x = -.40 - .068 * cos(phase);
      stalk.rotation.z = .031 * sin(phase) + .025 * i * (i % 2 ? -1 : 1);
      caps[i].rotation.set(-.246 - .17 * p + .064 * sin(phase + .91), .11 * cos(phase), .09 * sin(phase));
      const brim = .88 + .036 * sin(phase - .42) + p * .16;
      caps[i].scale.set(brim, 1 - .12 * p, brim);
    }
    for (const [i, dot] of lights.entries()) {
      const u = (t * .24 + i * .341) % 1;
      const a = t * 1.1 + i * 2.343, r = 17 + 20 * sin(i * .66);
      dot.position.set(r * cos(a) + 5 * sin(i * 3), 12 + u * (41 + 18 * p), r * sin(a) + 1);
      dot.scale.setScalar(.001 + sin(PI * u) * (.62 + p * .7));
    }
  };
}
