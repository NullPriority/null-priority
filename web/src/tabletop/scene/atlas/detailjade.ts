import {bambooPhase,bambooStrike} from "./bambooClock";
import { Group, Vector3 } from "three";
import { Sculpt, brass, enamel, gold, ink, satin, shine, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const { sin, cos, PI } = Math;
const cane = satin("#80984a"), husk = satin("#435e36"), cut = "#dfc77e";
const water = shine("#83e6d5", .46);
const flat: V = [PI / 2, 0, 0];

function ease(x: number) {
  const u = Math.max(0, Math.min(1, x));
  return u * u * (3 - 2 * u);
}

// Two dry gardens end at the river. Only the scoop projects over the water.
function garden(frame: Sculpt) {
  const bed = frame.branch("Moss and river stone", [-6, 0, 44]);
  const branches: Group[] = [];
  for (const side of [-1, 1]) {
    for (let i = 0; i < 6; i++) {
      const z = side * (65 + 39 * i);
      const x = 4 * sin(2 * i + side);
      bed.oval("#364a3a", [x, -5, z], [37, 14, 30], [0, 0, .05], 14, 7);
      bed.oval("#587443", [x, 4, z], [32, 6, 25], [0, .09, .05], 12, 6);
      for (let j = 0; j < 4; j++) {
        const a = i * 5 + j * 1.8 + side;
        const bx = x + 19 * cos(a), bz = z + 15 * sin(a);
        const h = 8 + 4 * cos(a * 3);
        bed.oval(j % 2 ? "#475554" : "#697365", [bx, 5, bz], [12,h,12], [.2,a,.16], 8,5);
        bed.oval("#718d45", [bx, 4 + h, bz], [9,2.8,8], [.14,a,.11], 8,4);
        for (let k = -1; k <= 1; k++) {
          const dx = 8 * cos(a+k), dz = 8 * sin(a+k);
          bed.sweep(k ? husk : cane, [[bx,7,bz,.55],[bx+dx,17+k*3,bz+dz,2.2,.62],
            [bx+1.6*dx,14+k*4,bz+1.6*dz,.1]], 1, 6, [0,1,0], 2);
        }
      }
    }
  }
  // Slender wind-bent culms growing from the edges of the rock clusters.
  for (const [x,z,h] of [[-19,-107,59],[13,-211,42],[-12,-237,69],
    [19,63,48],[8,81,63],[-19,162,45],[17,252,58]]) {
    const stem = bed.branch("Bamboo", [x,6,z]);
    const lean = -x * .35;
    stem.line(husk, [[0,0,0],[lean,h,4]], 2.8);
    for (let j = 1; j <= 4; j++) {
      const u = j / 4, y = h * u, dx = lean * u;
      stem.oval(j === 4 ? cut : cane, [dx,y,j], [3.2,1,3.2]);
      if (j < 3) continue;
      const dir = j === 3 ? -1 : 1;
      stem.line(husk, [[dx,y,j],[dx+4,y+7,j+dir*14]], .82);
      for (let k = -2; k <= 2; k++) {
        const dz = j+dir*(13-Math.abs(k)*3);
        stem.sweep(k % 2 ? "#789b47" : "#94ac56", [[dx+3,y+5,dz,.45],
          [dx+3+k*5,y+8+k,dz+dir*6,2.3,.55],[dx+3+k*9,y+1+k,dz+dir*11,.09]],
          1, 6, [0,1,0], 2);
      }
    }
    branches.push(stem.close());
  }
  bed.close();
  return branches;
}
export function enrich(set: LivingSet): void {
  const frame = new Sculpt(new Group(), enamel(), "small");
  frame.bone.position.set(6, 0, -44);
  const branches = garden(frame);
  frame.oval("#485854", [15, 8, -8], [17, 17, 20], [0, .1, .08], 10, 6);
  frame.oval("#638344", [14, 21, -8], [13, 4, 15]);
  // The rear binding comes to rest against the worn crown of the stone.
  const rest = -.24;
  const crown = 55 + 25 * sin(rest) - 7 * cos(rest) - 1.1;
  const strikeZ = -25 * cos(rest) - 7 * sin(rest);
  frame.oval("#394844", [-4, 14, -31], [16, 19, 15], [.08, .2, -.12], 11, 7);
  frame.oval("#687672", [-2, 29, -29], [14, 10, 12], [.04, -.1, .08], 11, 7);
  frame.oval("#969888", [0, crown - 5, strikeZ], [10, 5, 8], [0, 0, 0], 12, 8);
  frame.oval("#698342", [-10, 34, -32], [6, 2, 7], [.14, .2, .31]);
  set.root.add(frame.bone);
  for (const [z, h] of [[0, 58], [-17, 81]]) {
    frame.oval("#283f38", [18, 23, z], [6.8, 5, 9]);
    frame.line(husk, [[18, 23, z], [18, h, z]], 4);
    frame.oval(cut, [18, h, z], [4, .8, 4]);
    for (const y of [28, 42, h - 3]) {
      frame.bezel(brass, [18, y, z], 4, 4, 1.2, flat, 16);
      frame.bezel(gold, [18, y + 1, z], 4, 4, .44, flat, 16);
    }
  }
  frame.line(brass, [[18, 55, 0], [-10, 55, 0]], 2.2);
  frame.sweep(cane, [[18, 77, -17, 3], [18, 76, 21, 3]], 1, 12, [0,1,0]);
  frame.line(cane, [[18, 76, 21], [0, 75, 21], [0, 71, 21]], 3);
  frame.oval(brass, [18, 76, 21], [3.6,3.6,3.6]);
  frame.bezel(cut, [0, 71, 21], 2.7, 2.7, .75, flat);
  frame.oval(ink, [0, 71, 21], [2.5, .25, 2.5]);
  frame.close();

  const rocker = frame.branch("Split bamboo", [0, 55, 0]);
  rocker.sweep(cane, [[0, 0, -29, 7], [0, 0, 4, 7]], 1, 24, [0, 1, 0]);
  rocker.oval(cut, [0, 0, -29], [7, 7, .9]);
  rocker.oval(husk, [0, 0, 4], [7, 7, .7]);
  for (const z of [-25, -9, 2]) {
    rocker.bezel(z === -9 ? husk : brass, [0, 0, z], 7, 7, 1.1);
    rocker.bezel(gold, [0, 0, z + 1.1], 7, 7, .5);
  }
  rocker.oval(brass, [-8, 0, 0], [2.6, 5, 5]);
  rocker.oval(gold, [-10, 0, 0], [1.6, 3, 3]);

  // Expose the hollow with a pale cut edge and a sloping mouth.
  for (const r of [7, 5.6]) {
    rocker.grid(r === 7 ? cane : cut, 14, 2, (u, v) => {
      const a = PI * (r === 7 ? u : 1 - u);
      return new Vector3(r * cos(a), -r * sin(a), 4 + v * (31 + 4 * sin(a)));
    }, undefined, false);
  }
  for (const x of [-6.3, 6.3])
    rocker.sweep(cut, [[x, 0, 4, .85], [x, 0, 35, .85]], 1, 8, [0, 1, 0]);
  rocker.grid(cut, 14, 1, (u, v) => {
    const a = PI * u, r = 7 - 1.4 * v;
    return new Vector3(r * cos(a), -r * sin(a), 35 + 4 * sin(a));
  }, undefined, false);
  rocker.close();
  const pool = rocker.branch("Collected water", [0, -4.9, 5]);
  pool.oval(water, [0, 1.6, 15], [4.7, 2, 15]);
  pool.close();

  function bead(name: string) {
    const b = frame.branch(name);
    b.oval(water, [0, 0, 0], [1.8, 2.8, 1.8]);
    return b.close();
  }
  const feed = bead("Spring");
  const spray = Array.from({ length: 5 }, () => bead("Pour"));
  const wake = frame.branch("Impact");
  wake.bezel(water, [0, 0, 0], 10, 10, .92, flat, 24);
  wake.close();
  frame.bone.traverse(o => { o.castShadow = false; });

  set.ambient = true;
  set.pose = (_time, kind, progress, story = 0) => {
    const gust = kind === "rest" ? 0 : sin(PI * progress) ** 2;
    branches.forEach((stem, i) => {
      stem.rotation.x = .046 * sin(story * 1.9 + i) + gust * .08;
      stem.rotation.z = .026 * cos(story * 1.3 - i);
    });
    const t = bambooPhase(story);
    const load = ease(t / 4.3);
    const down = ease((t - 4.25) / .78);
    // Accelerate into contact, then rebound only on the free side of the stop.
    const impact = bambooStrike;
    const returnPhase = Math.max(0, Math.min(1, 1 + (t - impact) / .24));
    const back = returnPhase ** 2;
    const bounce = Math.max(0, Math.min(1, (t - impact) / .23));
    const recoil = .095 * 4 * bounce * (1 - bounce) ** 2;
    const angle = rest + (.17 * load + .62 * down) * (1 - back) + recoil;
    rocker.bone.rotation.x = angle;
    const fill = load * (1 - ease((t - 4.55) / .62));
    pool.bone.scale.set(Math.sqrt(fill), fill, .4 + .6 * fill);
    pool.bone.position.z = 5 + down * (1 - back) * 4;

    const f = (t % .6) / .6;
    feed.position.set(0, 71 - (18 + 21 * Math.tan(angle)) * f * f, 21);
    feed.scale.setScalar(ease(f * 5) * ease((1 - f) * 8) * ease((4.2 - t) * 3));
    spray.forEach((drop, i) => {
      const start = 4.74 + i * .098;
      const a = -.07 + .62 * ease((start - 4.25) / .78);
      const y = 55 - 39 * sin(a) - 5 * cos(a);
      const z = 39 * cos(a) - 5 * sin(a);
      const u = Math.max(0, Math.min(1, (t - start) / Math.sqrt((y - 14) / 180)));
      drop.position.set(1.6 * sin(i * 4) * u, y - (y - 14) * u * u, z + 7 * u);
      drop.scale.setScalar((1.55 - .16 * i) * sin(PI * u));
    });
    const w = Math.max(0, Math.min(1, (t - 5.08) / .9));
    wake.bone.position.set(0, 14.6, 39);
    const spread = (.1 + w) * ease((1 - w) * 4) * ease(w * 10);
    wake.bone.scale.set(spread, sin(PI * w), spread);
    wake.bone.visible = w > 0 && w < 1;
  };
}
