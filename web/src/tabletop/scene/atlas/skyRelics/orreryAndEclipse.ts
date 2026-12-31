import { Vector3 } from "three";
import { brass, gold, metal, satin, shine, sides, silver, tau, type Paint, type V } from "../../characters/sculpt.ts";
import { PI, at, cos, head, hoop, hot, indices, iron, oldGold, pin, point, relic, sin, stations, strut, turn } from "./craft.ts";

export function orrery() {
  const b = head("orrery");
  turn(b, metal("#674329"), [[0.3, 0.1], [0.4, 23], [1.6, 27], [4, 25], [6, 18], [8, 18], [9, 11], [17, 7], [20, 0.1]], 24);
  hoop(b, gold, 24, 4, 1);
  hoop(b, oldGold, 18, 7, 1.5);
  stations(4, (_, a) => {
    const u = at(16, 6, a), v = at(46, 3.4, a);
    strut(b, brass, u, v, 4.5, 2);
    strut(b, gold, at(19, 10, a), at(45, 5, a), 1.16, 0.85);
    pin(b, gold, v[0], 3.8, v[2], 3.51);
    point(b, shine("#ce7f37"), v[0], 5, v[2], 1.6);
  });
  for (const x of sides) {
    const end = x * 43;
    b.sweep(oldGold, [[x * 16, 6.4, 0, 5], [x * 33, 6.2, 0, 4], [x * 44, 10, 0, 3.4], [x * 46, 22, 0, 2], [end, 42, 0, 2.4]], 1, 10);
    pin(b, gold, end, 42, 0, 5.4);
    strut(b, brass, [end, 42, 0], [x * 37, 42, 0], 2.4);
    point(b, shine("#7dcbd8"), end, 46, 0, 3.6);
    b.sweep(iron, [[x * 34, 6, 0, 4], [x * 39, 12, 0, 4], [x * 41, 24, 0, 3], [x * 42, 39, 0, 1.7]], 1, 8);
    for (let i = 0; i < 3; i++) hoop(b, gold, 3.86, 19 + i * 4, 0.71, 10, [x * 44, 0, 0]);
  }
  // Coaxial gimbal bearings separate the three nested diameters.
  const rails = b.branch("meridian", [0, 42, 0]);
  hoop(rails, brass, 38, 0, 2.15, 40);
  hoop(rails, gold, 38, 1.8, 0.71, 38);
  stations(32, (i, a) => strut(rails, i % 4 ? silver : gold, at(36.4, 1.95, a), at(i % 4 ? 39 : 40.5, 2, a), 0.43, 0.65, 4));
  for (const z of sides) strut(rails, silver, [0, 0, z * 37], [0, 0, z * 32], 1.3);
  rails.close();
  const ecliptic = rails.branch("ecliptic");
  hoop(ecliptic, metal("#336d87"), 31.66, 0, 1.6, 36);
  hoop(ecliptic, gold, 32, 0.91, 0.66, 34);
  stations(4, (i, a) => {
    const [x, y, z] = at(31.66, 0, a);
    pin(ecliptic, gold, x, y, z, 2.12);
    if (i % 2 === 1) strut(ecliptic, brass, [x, y, z], [24 * sin(a), 0, 0], 1.22);
  });
  ecliptic.close();
  const lunar = ecliptic.branch("lunar");
  hoop(lunar, gold, 24, 0, 1.48, 32);
  for (const z of sides) strut(lunar, brass, [0, 0, z * 24], [0, 0, z * 8], 0.81);
  lunar.close();
  const sun = lunar.branch("sun");
  sun.oval(shine("#ffb358", 0.61), [0, 0, 0], [11, 11, 11], [0, 0, 0], 20, 13);
  sun.oval(shine("#fff7c6"), [-3, 6, 2], [6.5, 4.84, 6.7]);
  stations(12, (i, a) => strut(sun, i % 2 ? gold : shine("#ffd167"), at(9, 0, a), at(14.8, 0, a), 2, 0.25, 5));
  sun.close();
  const rider = lunar.branch("planet-carrier");
  strut(rider, brass, [24, 0, 0], [20, 4, 0], 0.71);
  pin(rider, satin("#5dbfe1"), 20, 4, 0, 4.6);
  rider.bezel(silver, [20, 4, 0], 5.9, 5.9, 0.48, [1.03, 0, 0.28], 16);
  rider.close();
  // Orbit is inside the two outer gimbals, clear of their hardware.
  const comet = ecliptic.branch("outer-planet");
  pin(comet, satin("#ce5253"), -28, 0, 0, 2.55);
  strut(comet, brass, [-28, 0, 0], [-32, 0, 0], 0.51);
  comet.close();
  b.bone.rotation.y = -0.39;
  return relic(b, [1420, 721], 75, (t, p) => {
    rails.bone.rotation.x = -0.255 - 0.13 * cos(t * 0.58) - p * 0.36;
    ecliptic.bone.rotation.z = 0.92 + 0.25 * sin(t * 0.72) + p * 0.36;
    lunar.bone.rotation.x = 0.53 + 0.43 * sin(t * 0.44) - p;
    sun.bone.rotation.y = t * 0.55 + 1.64 * p;
    rider.bone.rotation.y = t * 0.67 + 1.05 * p;
    comet.bone.rotation.y = -t * 0.48 - 0.89 * p;
  });
}

export function eclipse() {
  const b = head("eclipse");
  const star = shine("#ff9955"), voidstone = metal("#281d42");
  // A broken obsidian altar carries the crescent, mounted on two fixed
  // brackets. The dark moon glides above its molten reflection.
  stations(8, (i, a) => {
    const radius = 29 + sin(i * 12) * 6;
    const [x, , z] = at(radius, 0, a);
    const depth = 10 + 6 * cos(i * 4);
    turn(b, voidstone, [[0.1, 0.1], [0.3, 10], [2, 14], [depth, 9.7], [depth + 2, 6], [depth + 3, 0.1]], 6, [x, 0, z]);
    strut(b, i % 2 ? star : gold, [x - 6, depth + 2, z], [x + 3, depth + 1, z + 6], 0.97, 0.51, 5);
  });
  stations(28, (_i, a) => {
    const pos = at(28, 11, a);
    if (Math.abs(a - PI) < 0.76) return;
    strut(b, oldGold, pos, at(28, 17 + 6 * cos(a), a), 1.78, 0.85, 6);
  });
  const arc = b.branch("moon-cradle", [0, 21, 4]);
  const crescent = (u: number, r: number, y: number) => {
    const a = (u - 0.5) * 4.82;
    return new Vector3(sin(a) * r, y, cos(a) * r);
  };
  const bed = (paint: Paint, y: number, r: number, size: number) => {
    arc.grid(paint, 8, 38, (u, v) => {
      const s = Math.pow(Math.max(0.00001, sin(v * PI)), 0.82) * size;
      return crescent(v, r + s * cos(u * tau), y + s * 0.49 * sin(u * tau));
    });
  };
  bed(voidstone, 0, 37, 13.7);
  bed(metal("#cb8152"), 4, 38, 6.5);
  for (const side of sides) bed(side > 0 ? star : gold, 4 + side * 0.85, 40 + side * 4, 0.93);
  for (let i = 1; i < 12; i++) {
    const v = i / 12, r = 4 * sin(v * PI), p = crescent(v, 37, 6.5);
    point(arc, i % 2 ? silver : star, p.x, p.y, p.z, r, 5);
    const shadow = crescent(v + 0.008, 34, 6);
    strut(arc, brass, shadow.toArray() as V, crescent(v - 0.022, 44, 4).toArray() as V, 0.9, 0.64, 6);
  }
  arc.bone.rotation.x = 0.36;
  arc.close();
  const disc = b.branch("corona", [0, 35, 0]);
  disc.oval(star, [0, 0, 0], [22, 4, 22], [0, 0, 0], 27, 9);
  hoop(disc, shine("#ffdf9c"), 22, 0, 1.28);
  stations(14, (i, a) => strut(disc, i % 2 ? hot : star, at(18, 0.43, a), at(26 + 2 * sin(i * 4), 0.1, a - 0.17), 1.9, 0.07, 6));
  disc.close();
  const moon = b.branch("umbra", [0, 52, 3]);
  moon.oval(metal("#17142c"), [0, 0, 0], [18.9, 12.6, 18.9], [0, 0, 0], 29, 15);
  hoop(moon, metal("#c68b76"), 18.8, 0.1, 0.69);
  hoop(moon, shine("#c46961", 0.51), 18, -4, 0.46);
  hoop(moon, metal("#845568"), 17, 5.6, 0.54);
  moon.close();
  const stones = indices(4).map(i => {
    const stone = b.branch("satellite-" + i);
    const r = 2.94 + i * 0.66;
    stone.gem(metal("#846577"), [0, 0, 0], [r * 1.2, r, r * 0.81], 0.15, 6);
    stone.gem(shine("#fd8274", 0.48), [r * 0.23, r * 0.28, r * 0.58], [r * 0.59, r * 0.31, r * 0.26], -0.6);
    return stone.close();
  });
  return relic(b, [1468, 634], 76, (t, p) => {
    disc.bone.rotation.set(-0.24, -t * 0.34 - p * 0.34, 0, "ZXY");
    moon.bone.position.set(3.1 * sin(t * 0.71) + p * 14, 55 + cos(t) * 1.55, 5.8 + 4 * p);
    moon.bone.rotation.x = -0.24;
    stones.forEach((q, i) => {
      const a = t * (0.46 + 0.036 * i) + i * tau / 4 + p * 0.89;
      q.position.set(42 * sin(a), 43 + 3.1 * cos(a * 2 + i), 38 * cos(a));
      q.rotation.set(a, i - a, a * 0.84);
    });
  });
}
