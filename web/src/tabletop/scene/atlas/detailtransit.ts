import { Group, Mesh } from "three";
import { Sculpt, brass, enamel, gold, ink, shine, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const { PI, sin, cos } = Math;
const flat: V = [PI / 2, 0, 0];
const patina = "#427273";
const pearl = shine("#a6e6fa", .75);
const glass = shine("#a388ee", .48);

// A suspended star ferry above the asteroid belt. The two stone piers sit
// outside the shower and carry the line on curved bronze davits.
export function enrich(set: LivingSet): void {
  const rail = new Sculpt(new Group(), enamel(), "small");
  set.root.add(rail.bone);
  for (const z of [78, 258]) {
    rail.oval(ink, [33, 2, z], [8, 2, 13]);
    rail.gem("#51476b", [33, 8, z], [7, 9, 10], .2);
    rail.sweep(patina, [[33, 8, z, 5], [33, 51, z, 3], [28, 61, z, 3],
      [16, 65, z, 2.5], [-12, 65, z, 1.6]], 1, 12, [0, 0, 1]);
    rail.line(brass, [[33, 39, z], [24, 55, z], [5, 65, z]], 1.6);
    for (const y of [14, 17, 49]) {
      rail.bezel(brass, [33, y, z], y < 20 ? 5 : 3.5, y < 20 ? 5 : 3.5, 1.1, flat);
    }
    rail.oval(brass, [0, 65, z], [6, 5, 5]);
    rail.bezel(gold, [0, 68, z], 5, 5, .8, flat);
    rail.gem(pearl, [0, 71, z], [4, 6, 4]);
    rail.oval(patina, [0, 35, z], [19, 3, 8]);
    rail.line(brass, [[0, 35, z], [0, 64, z]], 2);
    rail.bezel(gold, [0, 36, z], 18, 7, .9, flat);
  }
  rail.line(gold, [[0, 65, 78], [0, 65, 258]], 1);
  const freight = mineralLine(rail);
  const relay = moonRelay(rail, set.route);
  rail.close();

  const truck = rail.branch("Cable trolley");
  truck.oval(ink, [0, 0, 0], [4, 3, 10]);
  for (const z of [-6, 6]) {
    truck.line(brass, [[-5, 0, z], [5, 0, z]], 2);
    truck.oval(gold, [0, 1, z], [3, 3, 3]);
  }
  truck.close();
  const cabin = truck.branch("Moonstone passenger gondola");
  for (const x of [-10, 10]) {
    cabin.line(brass, [[0, 0, 0], [x, -12, 0], [x, -22, 0]], 1.25);
    cabin.gem(pearl, [x, -15, 0], [2, 3, 2]);
  }
  cabin.oval("#503977", [0, -22, 0], [12, 6, 20]);
  cabin.bezel(gold, [0, -21, 0], 12, 20, 1.2, flat);
  cabin.oval(glass, [0, -20, 0], [10, 8, 17]);
  for (const z of [-10, 0, 10]) {
    const r = Math.sqrt(1 - (z / 17) ** 2);
    cabin.bezel(brass, [0, -20, z], 10 * r, 8 * r, .85, [0, 0, 0]);
  }
  for (const s of [-1, 1]) {
    cabin.sweep(patina, [[0, -22, s * 14, 4], [0, -20, s * 20, 2],
      [0, -14, s * 23, .7]], 1, 8, [1, 0, 0]);
    cabin.oval(pearl, [0, -14, s * 23], [2, 2, 2]);
  }
  cabin.close();
  rail.bone.traverse(node => {
    if (node instanceof Mesh) {
      node.castShadow = false;
      node.raycast = () => {};
    }
  });

  const base = set.pose;
  set.ambient = true;
  set.pose = (time, kind, progress, story = 0, turn) => {
    base(time, kind, progress, story, turn);
    freight(story);
    relay?.(story);
    // Flatten the ends of the stroke for boarding. The suspension lags
    // acceleration, then rings gently as the trolley comes to a halt.
    const a = story * 2 * PI / 9.6 + 1.1;
    const c = cos(a);
    truck.bone.position.set(0, 65, 168 - 56 * (1.5 * c - .5 * c ** 3));
    cabin.bone.rotation.x = -.32 * sin(a) ** 2 * c + .035 * sin(5 * a);
    cabin.bone.rotation.z = .045 * sin(2 * a) +
      (kind === "touch" ? .13 * sin(PI * progress) ** 2 * sin(4 * PI * progress) : 0);
  };
  set.pose(0, "rest", 0);
}


// A continuous haul rope runs over two horizontal sheaves. The light
// tender carries the empty cradle back while the loaded car travels to the inner pier.
function mineralLine(rail: Sculpt) {
  const ends = [-265, -69];
  const wheels = ends.map((z, index) => {
    const side = index ? 1 : -1;
    rail.gem("#615780", [0, 5, z], [18, 9, 14], .35);
    rail.sweep(patina, [[0, 8, z, 9], [0, 17, z, 5], [0, 47, z, 2.8],
      [0, 56, z, 6], [0, 62, z, 4]], 1, 12);
    for (const y of [15, 19, 54]) rail.bezel(brass, [0, y, z], 6, 6, 1, flat);
    rail.line(brass, [[0, 54, z], [0, 70, z]], 2);
    rail.gem(pearl, [0, 71, z], [3, 5, 3]);
    // Cantilever landing with two open bays on the approach side.
    rail.oval(patina, [0, 34, z], [29, 2.5, 10]);
    rail.bezel(gold, [0, 35, z], 28, 10, .85, flat);
    for (const x of [-16, 16]) {
      rail.line(brass, [[0, 18, z], [x, 33, z]], 1.5);
      rail.line(patina, [[x, 35, z], [x, 35, z - side * 23]], 2);
      rail.oval(brass, [x, 35, z - side * 23], [7, 1.5, 7]);
      rail.bezel(pearl, [x, 36, z - side * 23], 6, 6, .55, flat, 16);
    }
    const wheel = rail.branch("Haul rope sheave", [0, 64, z]);
    wheel.bezel(brass, [0, 0, 0], 15, 15, 1.8, flat);
    wheel.bezel(gold, [0, 1, 0], 12, 12, .8, flat);
    wheel.oval(ink, [0, 0, 0], [5, 3, 5]);
    for (let i = 0; i < 5; i++) {
      const a = i * 2 * PI / 5;
      wheel.line(patina, [[0, 0, 0], [8*cos(a+.25), 0, 8*sin(a+.25)],
        [15*cos(a), 0, 15*sin(a)]], 1.5);
    }
    wheel.gem(pearl, [13, 2, 0], [2, 1.6, 2]);
    return wheel.close();
  });
  const cars = [-1, 1].map(side => {
    const x = side * 16;
    rail.sweep(gold, [[x, 64, ends[0], .85], [x, 64, ends[1], .85]], 1, 7, [1,0,0], 1);
    const car = rail.branch("Suspended mineral cradle", [x, 64, 0]);
    car.oval(ink, [0, 0, 0], [3, 2, 7]);
    for (const sign of [-1, 1]) {
      car.oval(gold, [0, 1, sign*4], [2, 2, 2]);
      car.line(brass, [[0, 0, sign*4], [0, -12, sign*12], [0, -20, sign*12]], 1);
      car.sweep(patina, [[0, -22, sign*8, 4], [0, -19, sign*13, 2],
        [0, -15, sign*16, .5]], 1, 8, [1,0,0]);
      car.oval(pearl, [0, -15, sign*16], [1.5, 1.5, 1.5]);
    }
    car.oval("#443766", [0, -21, 0], [8, 4, 13]);
    car.bezel(gold, [0, -20, 0], 8, 13, 1, flat);
    if (side > 0) {
      car.gem(glass, [0, -14, 0], [6, 10, 7], .2);
      car.gem(pearl, [3, -16, -5], [3, 6, 4], -.4);
      car.gem("#6587ac", [-3, -15, 5], [3, 7, 4], .45);
    } else {
      car.oval(ink, [0, -18, 0], [6, 1.5, 10]);
      for (const z of [-5, 5]) car.bezel(brass, [0, -18, z], 7, 5, .85);
    }
    return car.close();
  });
  return (story: number) => {
    const a = (story - 2.4) * PI / 5;
    const s = sin(a);
    const travel = 75 * (1.35*s - .35*s**3);
    for (const wheel of wheels) wheel.rotation.y = -travel / 16;
    cars.forEach((car, i) => {
      const sign = i ? 1 : -1;
      car.position.z = -167 + sign * travel;
      car.rotation.x = sign * (-.13*s*cos(a)**2 + .024*sin(5*a));
      car.rotation.z = .04*sin(3*a + i);
    });
  };
}


// The gap is weightless. Each inclined lift doubles as a coil launcher,
// returning its specimen to the river after a pause at the upper stop.
function moonRelay(rail: Sculpt, route: LivingSet["route"]) {
  if (!route) return;
  const { point, span } = route;
  const west = point(0, 0), east = point(1, 0);
  const yaw = Math.atan2(west[2] - east[2], east[0] - west[0]);
  const docks = [0, 1].map(bank => {
    const sign = bank ? -1 : 1;
    const dock = rail.branch("Lodestone incline", point(bank + sign * 43 / span, 0));
    dock.bone.rotation.y = yaw;
    for (const x of [-4, 4]) {
      dock.line(brass, [[x, 3, 0], [x - sign * 14, 50, 48]], 1.1);
      dock.oval(patina, [x, 2, 0], [3, 2, 5]);
    }
    const top = -sign * 14;
    dock.gem("#574975", [top, 5, 48], [10, 7, 10], .3);
    dock.sweep(patina, [[top, 6, 48, 6], [top, 15, 48, 3],
      [top, 44, 48, 2], [top, 50, 48, 5]], 1, 10);
    for (const y of [12, 16, 45]) dock.bezel(gold, [top, y, 48], 4, 4, .8, flat);
    dock.line(brass, [[top, 14, 48], [top / 2, 26, 24]], 1.2);
    dock.close();

    const lift = dock.branch("Induction sled");
    lift.oval(patina, [0, -7, 0], [7, 2, 8]);
    lift.bezel(gold, [0, -6, 0], 6, 7, .9, flat);
    for (const side of [-1, 1]) {
      lift.line(brass, [[0, -8, 0], [0, -5, side * 8], [0, 0, side * 9]], 1);
      lift.gem(pearl, [0, 0, side * 9], [2, 3, 1.5]);
    }
    lift.close();
    const coil = lift.branch("Spring loaded pole");
    coil.bezel(brass, [0, 0, 0], 6, 6, 1.2, [0, PI / 2, 0]);
    coil.bezel(glass, [sign, 0, 0], 4, 4, 1, [0, PI / 2, 0]);
    coil.oval(patina, [0, 0, 0], [2, 4, 4]);
    coil.line(brass, [[0, 0, 0], [0, -7, 0], [sign * 7, -7, 0]], 1.5);
    return { dock: dock.bone, lift: lift.bone, pole: coil.close(), sign };
  });
  const rock = rail.branch("Returning moon fragment");
  rock.gem("#705986", [0, 0, 0], [6, 6, 7], .15, 7);
  rock.gem(glass, [2, 2, 2], [4, 4, 4], -.4);
  rock.gem(pearl, [-3, 3, -1], [2, 3, 3], .5);
  rock.close();

  const ease = (t: number) => .5 - .5 * cos(PI * Math.max(0, Math.min(1, t)));
  return (story: number) => {
    const t = story % 12;
    const from = story % 24 < 12 ? 1 : 0;
    // Launch at 3s, coast with eased magnetic capture, then rise at 9s.
    const flight = ease((t - 3) / 6);
    const up = 1 - ease((t - .4) / 2) + ease((t - 9.6) / 2);
    const stroke = 3 * (ease((t - 2.65) / .35) - ease((t - 3) / .5)
      + ease((t - 8.5) / .5) - ease((t - 9) / .35));
    for (const [bank, {lift, pole, sign}] of docks.entries()) {
      const loaded = bank === from ? t < 6 : t >= 6;
      const height = loaded ? up : 0;
      lift.position.set(-sign * 14 * height, 11 + 47 * height, 48 * height);
      pole.position.x = sign * (-8 + (loaded ? stroke : 0));
    }
    if (t >= 3 && t <= 9) {
      const fraction = (46 + (span - 92) * flight) / span;
      rock.bone.position.set(...point(from ? 1 - fraction : fraction, 11));
    } else {
      const { dock, lift, sign } = docks[t < 3 ? from : 1 - from];
      rock.bone.position.copy(lift.position);
      rock.bone.position.x += sign * stroke;
      rock.bone.position.applyQuaternion(dock.quaternion).add(dock.position);
    }
    rock.bone.rotation.set(2 * PI * flight, yaw + 4 * PI * flight, .2 * sin(PI * flight));
  };
}
