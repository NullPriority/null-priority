import {harborCrane,driftIce} from "./shoreWorks";
import {discharge} from "./discharge";
import { shallowsCurrent } from "./shallowsCurrent";
import { Group, Vector3 } from "three";
import {
  Sculpt,
  enamel,
  sides,
  tau,
  shine,
  gold,
  brass,
  ink,
  type V,
  type Paint,
} from "../characters/sculpt";
import { worlds, type World } from "../worlds";
import type { LivingSet } from "./livingTypes";
import { shallowsFauna } from "./shallowsFauna";

const { sin, cos, PI } = Math;
const flat: V = [PI / 2, 0, 0];
export function livingShallows(world: World): LivingSet {
  const root = new Group(),
    m = new Sculpt(root, enamel(), "small");
  const { fire, glint, tile, dark, pale } = worlds[world];
  const halo = shine(fire, 0.64),
    ivory = "#efdaa5";
  const current = shallowsCurrent(root, world);
  const shore=world==="voyage"?harborCrane(m):world==="glacier"?driftIce(m):undefined;
  // The koi is one of the actual swimmers. Never perch a duplicate above the channel.
  const animal = world === "jade" ? undefined : shallowsFauna(m, world);
  m.loft(dark, [[-1,34,221],[5,35,226],[6,34,224],[6,0,0]],undefined,undefined,24,1);
  for(const side of sides) {
    const rim: V[] = [];
    for(let j=0;j<=44;j++){
      const z=j*9-198;
      const x=side*(33.7 + Math.sin(z*.061)*1.2 - Math.max(0,Math.abs(z)-154)*.21);
      rim.push([x,22,z]);
      if(j%3===0 && !(world==="jade" && side<0 && Math.abs(z)<35)) m.oval(pale,[x,11,z],[3.6,12,13],[0,.03*side,.04],7,5);
    }
    const sections=world==="jade"&&side<0 ? [rim.slice(0,19),rim.slice(26)] : [rim];
    for(const section of sections){
      m.sweep(dark,section.map(([x,,z])=>[x,12,z,3.1,12]),1,8,[0,1,0],1);
      m.line(brass,section,1.1,1,7,1);
    }
  }
  if(world === "reef") {
    m.loft("#584152",[[2,26,22,62],[12,31,21,62],[18,29,18,62],[20,13,9,62],[20,0,0,62]],undefined,undefined,17,2);
    for (let j=0;j<23;j++) {
      const a=j*2.4;
      m.oval(j%3 ? "#895949":"#e29164",[24*sin(a),17+sin(5*a),62+15*cos(a)],
        [2.6,2.3,3.9],[.25,a,.15],9,5);
    }
  }
  const lamps = m.branch("pilot fires"),
    blaze = m.branch("kindling"),
    bolt = discharge(root,[[-4,37,-244],[-7,24,-88],[8,23,76],[4,34,245]],"#63aaf5");
  const respond: ((t: number, act: number) => void)[] = [];
  for (const [i, z] of [-244, 245].entries()) {
    const x = i ? 4 : -4;
    const bank = m.branch("headland", [x, 0, z]);
    bank.bone.rotation.y = i ? PI + 0.12 : -0.13;
    if (i) bank.bone.scale.setScalar(0.83);
    for (let j = 0; j < 12; j++) {
      const a = j * 2.4 + world.length + i,
        r = 10 + (j % 6);
      bank.oval(
        j % 3 ? tile : dark,
        [11 * sin(a), 2 + 2 * cos(j), j * 10 - 60],
        [r * 0.79, 6 + 3 * sin(j), r * 1.22],
        [0.1, a, 0.2],
        8,
        5,
      );
    }
    const crown = bank.branch("mechanism", [0, 7, 0]);
    const ring = (p: Paint, h: number, r: number, b: number) =>
      crown.bezel(p, [0, h, 0], r, r, b, flat, 24);
    crown.loft(
      brass,
      [
        [0, 21, 21],
        [3, 22, 22],
        [5, 20, 20],
        [6, 16, 16],
      ],
      undefined,
      undefined,
      16,
      1,
    );
    ring(gold, 5, 20, 1);
    switch (world) {
      case "reef":
        for (let j = 0; j < 13; j++) {
          const X = 11 * sin(j * 1.8),
            Z = j * 6 - 35,
            d = j % 2 ? 1 : -1;
          const coral = j % 3 ? "#cf534e" : "#f59269";
          crown.sweep(
            coral,
            [
              [0, 0, 0, 5],
              [X, 7, Z * 0.68, 3.6],
              [X + 5 * d, 15, Z, 2.6],
              [X + 7 * d, 21, Z + 7, 1.8],
            ],
            1,
            7,
            [0, 0, 1],
            2,
          );
          for (const s of sides) {
            const tip: V = [X + 10 * d + s * 5, 24 + 4 * sin(j), Z + s * 8];
            crown.line(
              coral,
              [[X, 11, Z * 0.86], [X + 10 * d, 16, Z], tip],
              2,
              1,
              6,
              2,
            );
            crown.oval("#ffc6a0", tip, [2.2, 2.5, 2.2], undefined, 6, 4);
          }
        }
        break;
      case "glacier":
        for (let j = 0; j < 17; j++) {
          const a = j * 2.4,
            h = 16 + 13 * sin(a * 0.8),
            X = 15 * sin(a),
            Z = j * 5 - 40;
          crown.sweep(
            j % 3 ? pale : "#abdfee",
            [
              [X, 0, Z, 7],
              [X * 1.22, h * 0.72, Z * 1.22, 6],
              [X * 1.4, h, Z * 1.42, 0.01],
            ],
            1,
            5,
            [0, 0, 1],
            1,
          );
          crown.line(
            halo,
            [
              [X - 4, 2, Z + 4],
              [X * 1.22 - 4, h * 0.72, Z * 1.22 + 4],
              [X * 1.4, h, Z * 1.42],
            ],
            0.76,
            1,
            5,
            1,
          );
        }
        break;
      case "paper":
        for (const s of sides)
          for (const d of sides)
            crown.line(
              "#b73c27",
              [
                [12 * s, 3, 12 * d],
                [12 * s, 24, 12 * d],
              ],
              2.3,
            );
        for (let j = 0; j < 2; j++) {
          const r = 24 - j * 7,
            y = 12 + j * 11;
          for (let k = 0; k < 4; k++) {
            const pt = (u: number, v: number) =>
              new Vector3(
                (u - 0.5) * 2 * r * v,
                y + 9 * (1 - v) + 18 * (u - 0.5) ** 2 * v * v,
                r * v,
              ).applyAxisAngle(new Vector3(0, 1, 0), (k * PI) / 2);
            crown.grid(
              j ? "#ca4535" : "#244156",
              16,
              5,
              pt,
              (u) => 0.82 + 0.23 * cos(u * 8 * tau),
              false,
            );
            crown.line(
              gold,
              [pt(0, 1).toArray(), pt(0.5, 1).toArray(), pt(1, 1).toArray()],
              1.26,
            );
          }
        }
        break;
      case "voyage":
        crown.oval("#764027", [0, 6, 0], [15, 8, 48]);
        crown.bezel(gold, [0, 9, 0], 14, 45, 1.6, flat);
        for (const j of [-1, 0, 1]) {
          const Z = j * 24,
            r = 21 - 4 * Math.abs(j);
          crown.line(
            brass,
            [
              [0, 9, Z],
              [0, 35, Z],
            ],
            1.6,
          );
          crown.line(
            gold,
            [
              [-r, 28, Z],
              [r, 28, Z],
            ],
            1.15,
          );
          crown.grid(
            j ? ivory : "#b84935",
            16,
            8,
            (u, v) =>
              new Vector3(
                (u - 0.5) * 2 * r * (1 + 0.16 * v),
                28 - 15 * v,
                Z - 14 * sin(v * PI) - 4 * sin(u * PI),
              ),
            (u) => 0.9 + 0.12 * sin(u * tau * 4),
            false,
          );
        }
        break;
      case "lido":
        crown.loft("#a7b9b1", [
          [3, 19, 19],
          [9, 24, 24],
          [10, 22, 22],
          [8, 7, 7],
          [20, 6, 6],
          [22, 14, 14],
          [26, 16, 16],
          [26, 1, 1],
        ]);
        for (const [h, r] of [
          [10, 23],
          [26, 16],
        ]) {
          ring(gold, h, r, 1.3);
          crown.oval(halo, [0, h, 0], [r - 1, 1, r - 1]);
        }
        for (let j = 0; j < 9; j++) {
          const a = (j * tau) / 9;
          crown.line(
            halo,
            [
              [0, 26, 0],
              [10 * sin(a), 31, 10 * cos(a)],
              [19 * sin(a), 21, 19 * cos(a)],
              [20 * sin(a), 9, 20 * cos(a)],
            ],
            0.87,
          );
        }
        break;
      case "jade":
        for (let j = 0; j < 20; j++) {
          const a = j * 2.4,
            r = j < 10 ? 27 : 15,
            h = j < 10 ? 14 : 25;
          crown.sweep(
            j < 10 ? "#269c72" : "#eeb2ae",
            [
              [0, 4, 0, 2],
              [r * 0.6 * sin(a), h * 0.49, r * 0.6 * cos(a), 7, 3],
              [r * sin(a), h, r * cos(a), 0.08],
            ],
            1,
            9,
            [0, 1, 0],
            3,
          );
          crown.line(
            j < 10 ? gold : ivory,
            [
              [0, 5, 0],
              [r * 0.6 * sin(a), h * 0.49 + 3, r * 0.6 * cos(a)],
              [r * sin(a), h, r * cos(a)],
            ],
            0.56,
          );
        }
        break;
      default:
        for (const s of sides) {
          crown.grid(
            "#a8a4d3",
            36,
            12,
            (u, v) => {
              const a = (u - 0.5) * 2.65,
                r = v * (33 + 1.4 * cos(9 * u * tau));
              return new Vector3(
                0.83 * r * sin(a),
                5 + v * (19 - 8 * v) + v * 2 * cos(9 * u * tau),
                s * r * cos(a),
              );
            },
            (u) => 0.77 + 0.27 * cos(9 * u * tau),
            false,
          );
          for (let j = 0; j <= 9; j++) {
            const a = (j / 9 - 0.5) * 2.65;
            crown.line(
              gold,
              [
                [0, 5, 0],
                [14 * sin(a), 13, 17 * cos(a) * s],
                [28 * sin(a), 18, 34 * cos(a) * s],
              ],
              0.72,
            );
          }
        }
        crown.oval(shine("#aacfff", 0.45), [0, 18, 0], [10, 10, 10]);
    }
    const wheel = crown.close();
    respond.push((t, a) => {
      wheel.rotation.y =
        0.035 * sin(t + i) + a * (world === "jade" ? 1.7 : 0.24);
      wheel.position.y = 7 + a * (world === "glacier" ? 8 : 3);
    });
    for (const s of sides) {
      const pos: V = [s * 22, 8, s * 45];
      const leaves: Record<string, string[]> = {
        jade: ["#29855b", "#a6c163"],
        paper: ["#a53128", "#ff9455"],
        reef: ["#663575", "#d490dc"],
        voyage: ["#496344", "#cbaf67"],
        glacier: ["#4287ad", "#bcf5ff"],
        tide: ["#2e6886", "#97c3d0"],
        lido: ["#137267", "#73bf85"],
      };
      for (let j = 0; j < 10; j++) {
        const a = j * 2.4 + z + s * world.length,
          h = 10 + 15 * (1 + sin(j)) * 0.5;
        bank.sweep(
          leaves[world][j % 3 ? 0 : 1],
          [
            [...pos, 1],
            [pos[0] + 5 * sin(a), h * 0.75, pos[2] + 8 * cos(a), 3.2, 1.3],
            [pos[0] + 12 * sin(a), h, pos[2] + 19 * cos(a), 0.1],
          ],
          1,
          7,
          [0, 1, 0],
          2,
        );
      }
    }
    bank.close();
    const Y =
      world === "reef" || world === "jade" ? 29 : world === "tide" ? 34 : 36;
    lamps.oval(shine(glint), [x, (Y + 5) * (i ? 0.83 : 1), z], [4, 4, 4]);
    for (const s of sides) {
      const X = x + s * (i ? -13.5 : 3),
        Z = z + s * (i ? -43 : 54);
      for (let j = -2; j <= 2; j++)
        blaze.sweep(
          shine(j % 2 ? "#ff6931" : "#ffce5a"),
          [
            [X + j * 2, 6, Z + j * 4, 3],
            [X - j * 3, 24, Z + j * 4, 4.2],
            [X + j * 3, 39 + 6 * sin(j), Z + j * 4 - 7, 0.05],
          ],
          1,
          6,
          [0, 0, 1],
          2,
        );
    }
  }
  lamps.close();
  blaze.close();
  m.close();
  root.scale.set(0.91, 0.84, 1);
  root.traverse((o) => {
    o.castShadow = false;
  });
  return {
    root,
    ambient: true,
    pose(t, kind, p, story = t, turn = 0) {
      current(story, turn, kind === "touch" ? sin(PI*p) ** 2 : 0);
      t = story;
      const q = kind === "rest" ? 0 : p,
        act = sin(PI * q) ** 2,
        visit = kind === "visitor";
      shore?.(story,act);
      animal?.(t, act, visit ? act * sin(tau * q) : 0, act);
      for (const move of respond) move(t, act);
      lamps.bone.visible = kind !== "wrath" || q < 0.08 || q > 0.85;
      blaze.bone.visible = kind === "burn" && act > 0.01;
      blaze.bone.scale.y = 0.18 + act * (0.82 + 0.12 * sin(t * 19));
      bolt(kind === "arrival" ? q*3.5-.24 : -1);
    },
  };
}
