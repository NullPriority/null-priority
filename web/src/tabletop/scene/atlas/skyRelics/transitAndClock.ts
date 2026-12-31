import { Vector3 } from "three";
import { brass, gold, ink, metal, satin, shine, sides, silver, tau, type V } from "../../characters/sculpt.ts";
import { PI, at, blade, cos, gear, head, hoop, indices, iron, oldGold, pillar, pin, point, relic, sin, stations, strut, turn } from "./craft.ts";

export function transit() {
  const b = head("transit");
  const blue = metal("#353767"), violet = satin("#8773d6"), moonlight = shine("#8cddf6", 0.75);
  // Pearl inlay along the keel. All swept sections continue through the
  // foremost edge into a prow, the stern fins lag behind the hull bank.
  const hull = b.branch("sky-keel", [0, 28, 5]);
  hull.grid(blue, 16, 22, (u, v) => {
    const w = Math.pow(Math.max(0.00001, sin(v * PI)), 0.69);
    return new Vector3(w * 15 * sin(u * tau), w * 11 * cos(u * tau) + 9 * (v - 0.5) ** 2, -46 + 86 * v);
  });
  for (const side of sides) {
    const rail: V[] = Array.from({ length: 13 }, (_, i) => {
      const v = i / 12;
      return [side * Math.pow(Math.max(0.00001, sin(PI * v)), 0.69) * 15, 3 + 8 * (v - 0.5) ** 2, -46 + 86 * v];
    });
    hull.sweep(gold, rail.map(q => [...q, 0.9]), 1, 7, [0, 1, 0], 2);
    hull.sweep(gold, [[side * 4, 1, -27, 2.2], [side * 12, 4, -34, 2.5], [side * 13, 7, -40, 1.5], [side * 9, 8, -43, 0.09]], 1, 10, [0, 1, 0], 2);
    pin(hull, moonlight, side * 10, 7, -26, 1.9);
  }
  hull.oval(metal("#277899"), [0, 7, -6], [8.2, 7.6, 21.5], [0, 0, 0], 18, 15);
  hull.oval(shine("#8cebfd", 0.56), [-1, 10, -9], [5.6, 5.1, 13]);
  for (const z of [-14, 1, 10]) hull.bezel(gold, [0, 6, z], z === 10 ? 7 : 8.7, z === 10 ? 6.5 : 8.4, 0.94, [0, 0, 0], 16);
  strut(hull, oldGold, [0, 7, 5], [0, 26, 22], 1.3, 0.88);
  pin(hull, moonlight, 0, 26, 22, 2.6);
  hull.close();
  const sails = sides.map(side => {
    const wing = hull.branch("rising-sail-" + side, [side * 12, 2, -9]);
    const sail = (u: number, v: number) => {
      const l = sin(v * PI);
      const x = side * (v * 40 + 2.5 * l * sin(PI * u));
      const z = -12 - 9 * v + 12 * l + u * (22 + 16 * l) * (1 - v ** 3);
      const y = 12 * v + 6.3 * l + 3.6 * sin(PI * u) * l;
      return new Vector3(x, y, z);
    };
    wing.grid(violet, 12, 17, sail, (u, v) => 0.71 + 0.22 * sin(v * PI) + 0.29 * cos(u * PI), false);
    for (const v of [0, 0.24, 0.52, 0.75]) {
      const struts = indices(7).map(i => sail(i / 6, v).toArray() as V);
      wing.sweep(brass, struts.map(p => [...p, 0.72]), 1, 6, [1, 0, 0], 1);
      if (v > 0.1) pin(wing, moonlight, ...struts.at(-1)!, 1.8 - 0.6 * v);
    }
    for (const u of [0, 0.29, 0.60, 0.86, 1]) {
      const spar = indices(11).map(i => sail(u, i / 10).toArray() as V);
      wing.line(u === 1 ? silver : u === 0 ? gold : u === 0.86 ? moonlight : brass, spar, u === 0.29 || u === 0.60 ? 0.41 : u === 0.86 ? 0.57 : 0.93, 1, 7, 1);
    }
    for (let i = 0; i < 6; i++) pin(wing, moonlight, ...(sail(0.12, 0.1 + i * 0.13).toArray() as V), 1.3 - i * 0.082);
    return wing.close();
  });
  const rudders = sides.map(side => {
    const tail = hull.branch("rudder-" + side, [side * 5.8, 3, 16]);
    blade(tail, gold, [[0, 0, -4], [side * 14, 4, -1], [side * 24, 7, 24], [side * 9, 0, 12]], 2);
    blade(tail, blue, [[side * 4, 1, 0], [side * 14, 5, 3], [side * 21, 8, 20], [side * 8, 2, 10]], 3);
    strut(tail, moonlight, [side * 10, 5, 3], [side * 21, 8, 21], 0.97, 0.41);
    return tail.close();
  });
  b.bone.scale.setScalar(0.897);
  return relic(b, [1403, 650], 73, (t, p) => {
    hull.bone.position.y = 28 + sin(t * 1.2) * 2 + 4 * p;
    hull.bone.rotation.set(0.091 * sin(t * 0.72) - 0.19 * p, 0.26 + 0.103 * sin(t * 0.54), 0.114 * sin(t * 0.9));
    sails.forEach((arm, i) => arm.rotation.z = sides[i] * (0.16 + 0.194 * sin(t * 1.35) + p * (0.16 + 0.14 * sin(t * 4))));
    rudders.forEach((arm, i) => arm.rotation.z = sides[i] * (-0.03 + 0.18 * sin(t * 1.35 - 0.56) + p * 0.13));
  });
}

export function clock() {
  const b = head("clock");
  const bed: V[] = [[-40, 3, -25], [-26, 3, -40], [12, 3, -40], [38, 3, -26], [47, 3, 6], [29, 3, 29], [14, 3, 34], [0, 3, 43], [-35, 3, 27], [-49, 3, 7]];
  blade(b, iron, bed, 6.1);
  blade(b, brass, bed.map(([x, y, z]) => [x * 0.97, y + 1.5, z * 0.97]), 5.4);
  blade(b, metal("#4c2d28"), bed.map(([x, y, z]) => [x * 0.92, y + 2.5, z * 0.92]), 4.7);
  for (const [x, r] of [[-20, 25.2], [22, 16.8]]) {
    turn(b, ink, [[6, 0.04], [8, r + 0.5], [12, r + 1.45], [12.4, 0.04]], 29, [x, 0, -6]);
    pillar(b, iron, x, -6, 17, 4.2);
  }
  const primary = b.branch("great-wheel", [-20, 16, -6]);
  const pinion = b.branch("pinion", [22, 16, -6]);
  gear(primary, 24, 25.2);
  hoop(primary, metal("#987643"), 14.6, 1.7, 0.95, 24);
  stations(6, (_, a) => { const p = at(14.6, 2, a); point(primary, metal("#4b8b9a"), p[0], 2, p[2], 1.72); });
  gear(pinion, 16, 16.8);
  primary.close();
  pinion.close();
  // A raised bridge supports the freely ticking balance and tourbillon.
  for (const side of sides) {
    const x = side * 29;
    pillar(b, oldGold, x, 21, 31, 4.8);
    strut(b, gold, [x, 30, 21], [0, 32, 22], 2.9, 2.3);
    point(b, metal("#55afdb"), x, 31, 21, 3.5);
    strut(b, brass, [side * 24, 10, -34], [side * 11, 31, -36], 3.8, 3);
    strut(b, gold, [side * 11, 31, -36], [0, 39, -35], 2, 3.7);
  }
  const pendulum = b.branch("escapement", [0, 39, -35]);
  strut(pendulum, oldGold, [0, 0, 0], [0, 0, 69], 1.4);
  strut(pendulum, gold, [0, 1.24, 3], [0, 1.24, 61], 0.5);
  turn(pendulum, brass, [[-3, 0.01], [-2, 8], [0.5, 9.5], [2, 9], [4, 0.01]], 16, [0, 0, 69]);
  hoop(pendulum, gold, 8.5, 3, 0.87, 20, [0, 0, 69]);
  point(pendulum, shine("#edab53"), 0, 3.2, 69, 5);
  pendulum.close();
  const balance = b.branch("hairspring", [0, 27, 23]);
  hoop(balance, oldGold, 13, 0, 1.25);
  const coil: V[] = Array.from({ length: 79 }, (_, i) => at(2 + i * 0.133, 0, i * 0.32));
  balance.sweep(gold, coil.map(([x, y, z]) => [x, y, z, 0.38]), 1, 5, [0, 1, 0], 1);
  balance.close();
  point(b, shine("#9be6ea", 0.7), 0, 38, -35, 5.2);
  // Jewelled bearings on the bridge keep the pendulum visibly separate.
  for (const side of sides) {
    strut(b, gold, [0, 38, -35], [side * 25, 12, -33], 1.02, 0.9);
    for (let i = 0; i < 4; i++) strut(b, brass, [side * (5 + 3 * i), 31, 21], [side * (6 + 3 * i), 33, 24], 0.86, 0.78);
    pin(b, metal("#a64f2b"), side * 23, 32, 21, 2.6);
    point(b, gold, side * 23, 34, 21, 1.5);
  }
  return relic(b, [1414, 566], 73, (t, p) => {
    const travel = t * 0.67;
    primary.bone.rotation.y = travel;
    pinion.bone.rotation.y = PI / 16 - travel * 1.5;
    pendulum.bone.rotation.y = (0.24 + 0.11 * p) * sin(t * 4.6 + 0.15);
    balance.bone.rotation.y = 0.78 * sin(t * 4.6 + 1.72);
  });
}
