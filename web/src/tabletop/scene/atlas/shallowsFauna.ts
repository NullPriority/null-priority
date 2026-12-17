import {
  type Sculpt,
  type V,
  type Paint,
  sides,
  gold,
  shine,
  ink,
  satin,
} from "../characters/sculpt";
import type { World } from "../worlds";

const { sin, cos } = Math;
const pearl = satin("#f2dfb9"),
  red = satin("#e65532"),
  blue = satin("#3971a4");
export function shallowsFauna(base: Sculpt, w: World) {
  const ray = w === "tide",
    crab = w === "reef",
    bird = w === "paper" || w === "lido",
    crane = w === "paper",
    seal = w === "glacier",
    whale = w === "voyage";
  const body = base.branch("guardian", [0, 17, 0]);
  const tone = crab
    ? red
    : bird
      ? pearl
      : seal
        ? satin("#92acc0")
        : blue;
  const joints: ((beat: number, wave: number, kick: number) => void)[] = [];
  const eye = (s: number, x: number, y: number, z: number) => {
    body.oval(gold, [s * x, y, z], [1.9, 1.7, 2], undefined, 9, 5);
    body.oval(
      ink,
      [s * (x + 0.36), y + 0.68, z - 0.44],
      [1.42, 1.36, 1.51],
      undefined,
      8,
      5,
    );
    body.oval(
      shine("#fffada"),
      [s * (x + 0.65), y + 1.78, z - 0.84],
      [0.51, 0.47, 0.52],
      undefined,
      6,
      4,
    );
  };
  const stripe = (m: Sculpt, p: Paint, points: V[], r: number) =>
    m.sweep(
      p,
      points.map((v) => [...v, r]),
      1,
      6,
      [0, 1, 0],
      2,
    );
  if (crab) {
    body.oval("#7a2f36", [0, 0, 0], [15, 6, 12]);
    body.loft(red,[[-2,14,9],[3,16,10],[6,12,8],[7,5,5],[7,0,0]],undefined,undefined,14,2);
    for(const s of sides)for(let j=0;j<3;j++)body.gem(gold,[s*(12-j),5,j*3-4],[2,.85,1.2]);
    body.bezel(gold, [0, 8, 0], 5, 4, 0.69, [1.57, 0, 0], 14);
    body.gem(shine("#5cebc9"), [0, 8, 0], [3, 2, 3]);
  } else if (bird) {
    body.oval(pearl, [0, 0, 2], [8, 7, 16]);
    body.sweep(
      crane ? ink : pearl,
      [
        [0, 1, -7, 5],
        [3, 6, -11, 3.6],
        [5, 11, -16, 2.6],
        [1, 14, -22, 3.3],
      ],
      1,
      10,
      [0, 0, 1],
    );
    body.oval(pearl, [0, 15, -23], [4.1, 3.9, 5.5]);
    body.oval(crane ? red : ink, [0, 18, -24], [3.2, 1.6, 3.4]);
    body.sweep(
      crane ? gold : red,
      [
        [0, 15, -26, 2.6, 1.9],
        [0, 14, -31, 2, 1.4],
        [0, 11, crane ? -43 : -35, 0.12],
      ],
      1,
      8,
      [0, 1, 0],
    );
  } else {
    body.sweep(
      tone,
      [
        [0, 0, -23, 0.3],
        [0, 0, -20, 7, 5],
        [0, 0, -11, ray ? 11 : 10, 8],
        [0, 0, 2, 9, 7],
        [0, 0, 12, 6, 5],
        [0, 0, 19, 2.9, 2.2],
      ],
      1,
      18,
      [0, 1, 0],
    );
    if (seal) {
      body.sweep(tone,[[0,6,-26,1],[0,6,-23,6,5],[0,5,-16,8.6,8.3],[0,3,-10,8,7],[0,1,-6,5,4]],1,16,[0,1,0],3);
      for(let j=0;j<18;j++) {
        const a=j*2.4;
        body.oval("#6d879c",[6*sin(a),6.8-2*sin(a)**2,1+j*.66],[.7+j%3*.34,.55,1.32],undefined,6,4);
      }
      body.oval(ink, [0, 8, -26], [2.6, 2, 1.7]);
    }
    if (whale)
      for (let i = -2; i <= 2; i++)
        stripe(
          body,
          pearl,
          [
            [i * 2, 3, -21],
            [i * 3, 7.8, -12],
            [i * 3, 6, -6],
          ],
          0.4,
        );
    const tail = body.branch("rudder", [0, 0, 16]);
    if (ray)
      tail.sweep(
        blue,
        [
          [0, 0, 0, 3],
          [3, 0, 11, 1.7],
          [1, 3, 22, 1],
          [-7, 6, 32, 0.18],
        ],
        1,
        8,
        [0, 1, 0],
      );
    else
      for (const s of sides) {
        tail.sweep(
          tone,
          [
            [0, 0, 0, 3, 2],
            [2, 1, 7, 3, 2],
            [7, 2, 12, 5, 1.6],
            [whale ? 17 : 11, 3, 17, 0.12],
          ],
          s,
          10,
          [0, 1, 0],
        );
        stripe(
          tail,
          gold,
          [
            [0, 2, 4],
            [s * 5, 3.7, 11],
            [s * (whale ? 16 : 10), 3, 16],
          ],
          0.47,
        );
      }
    const rudder = tail.close();
    joints.push((beat, wave, kick) => {
      rudder.rotation.y = wave * (0.32 + kick * 0.4);
      rudder.rotation.x = beat * (whale ? 0.56 : 0.19);
    });
  }
  for (const s of sides) {
    if (crab) {
      eye(s, 7, 5, -10);
      for (let j = 0; j < 4; j++) {
        const z = j * 5 - 5;
        const leg=body.branch("walking leg",[s*10,0,z]);
        const reach=13-j*.94;
        const sweep=(j-1)*4;
        leg.sweep(j%2 ? red : "#ba543b",[[0,0,0,2.5],[5,1,sweep*.31,2.1],
          [reach-2,4,sweep,1.55],[reach,2,sweep+1,1.18],[reach+3,-9,sweep+3,.23]],s,7,[0,1,0],2);
        leg.oval("#dd6332",[s*(reach-2),4,sweep],[1.85,1.78,1.9],undefined,7,5);
        const foot=leg.close();
        joints.push((beat,wave,kick)=>{
          const step=(j%2?1:-1)*s*(j<2?beat:wave);
          foot.rotation.z=s*(.045+Math.max(0,step)*(.09+.28*kick));
          foot.rotation.y=step*(.075+.24*kick);
        });
      }
    } else if (bird) {
      eye(s, 3, 16, -25);
      body.sweep(
        ink,
        [
          [2, 0, 6, 3],
          [4, 0, 17, 3],
          [7, 0, 25, 0.1],
        ],
        s,
        7,
        [0, 1, 0],
      );
    } else {
      eye(s, seal ? 6 : 7, seal ? 8 : 4, seal ? -21 : -16);
      if (seal) {
        body.oval(pearl, [s * 2.5, 5, -23], [3.6, 3.3, 3.1]);
        for (let j = 0; j < 3; j++)
          stripe(
            body,
            gold,
            [
              [s * 3, 6, -24],
              [s * 10, 4, -27 + j * 2],
              [s * 15, 2, -24 + j * 3],
            ],
            0.17,
          );
      }
      if (ray)
        stripe(
          body,
          pearl,
          [
            [s * 6, 0, -15],
            [s * 7, 0, -23],
            [s * 4, 2, -28],
          ],
          1.7,
        );
    }
    const limb = body.branch("paired", [
      s * (crab ? 10 : 5),
      1,
      crab ? -6 : -4,
    ]);
    if (crab) {
      stripe(
        limb,
        red,
        [
          [0, 0, 0],
          [s * 10, 1, -4],
          [s * 9, 2, -10],
        ],
        2.9,
      );
      limb.oval(red, [s * 9, 3, -13], [6, 5, 8]);
      for (const d of sides)
        limb.sweep(
          d < 0 ? gold : red,
          [
            [9, 3, -14, 4],
            [9 + d * 4, 4, -20, 2.7],
            [8 + d * 2, 4, -26, 0.18],
          ],
          s,
          8,
          [0, 1, 0],
        );
    } else if (bird) {
      for (let i = 0; i < 9; i++) {
        const x = 20 - i * 1.66,
          z = -10 + 3.35 * i;
        limb.sweep(
          crane && i < 4 ? ink : pearl,
          [
            [0, 0, 0, 2],
            [x * 0.6, 4, z * 0.35, 4, 2],
            [x, 4, z, 3.5, 1.2],
            [x + 3, 1, z + 10, 0.05],
          ],
          s,
          7,
          [0, 1, 0],
          2,
        );
        stripe(
          limb,
          gold,
          [
            [s * x * 0.6, 6, z * 0.35],
            [s * x, 5.25, z],
            [s * (x + 2), 2, z + 8],
          ],
          0.3,
        );
      }
    } else if (ray) {
      limb.sweep(
        blue,
        [
          [0, 0, 1, 14, 4],
          [8, 1, 2, 11, 2.9],
          [17, 3, -1, 5, 1.8],
          [25, 4, -7, 0.14],
        ],
        s,
        12,
        [0, 1, 0],
      );
      for (let j = 0; j < 4; j++)
        stripe(
          limb,
          shine("#66dbf9", 0.53),
          [
            [s * 3, 4, -9 + j * 5],
            [s * 10, 4, -8 + j * 4],
            [s * 20, 5, -5 + j],
          ],
          0.65,
        );
    } else {
      limb.sweep(
        whale ? pearl : tone,
        [
          [0, 0, 0, 3],
          [6, 0, 3, 4, 2],
          [13, -2, 11, 3, 1.4],
          [16, -2, whale ? 22 : 15, 0.25],
        ],
        s,
        9,
        [0, 1, 0],
      );
    }
    const fin = limb.close();
    joints.push((beat, wave, kick) => {
      fin.rotation.z =
        s * (crab ? 0.12 : bird ? 0.32 : 0) + s * beat * (0.17 + kick * 0.54);
      fin.rotation.y =
        s * (bird ? -0.43 : 0) + s * wave * (0.14 + kick * 0.25);
    });
  }
  const guardian = body.close();
  return (t: number, kick: number, travel: number, phase: number) => {
    const a = 2 * t + phase * 13,
      beat = sin(a),
      wave = cos(a);
    guardian.position.set(
      (whale?-10:0)+(crab ? 6 : 3) * sin(0.8 * t + phase * 6),
      (crab ? 27 : bird ? 23 : 15) + .72 * sin(t * 1.7) + kick * (1.3 + 1.3 * beat),
      (crab ? 62 : ray ? 83 : seal ? 36 : 0) + travel * (crab ? 8 : ray ? 39 : seal ? 22 : whale ? 48 : 76) + 3 * sin(0.83 * t),
    );
    guardian.rotation.set(
      0.08 * beat + 0.16 * wave * kick,
      0.11 * sin(t + phase * 9),
      0.09 * wave,
    );
    for (const move of joints) move(beat, wave, kick);
  };
}
