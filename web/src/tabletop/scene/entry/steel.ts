import type { EntryMesh, Motif, Point } from "./mesh.ts";

const gunmetal = "#283848", nickel = "#a8bbc5", edge = "#f0f7ff";
const bronze = "#824216", brass = "#df983c", gilt = "#ffdf91", patina = "#49746e";

// The root of a link is the previous axle. Build in the local tangent
// plane so that even around the bend the teeth point away from the rack.
function link(b: EntryMesh, a: Point, c: Point, side: number, gauge: number,
  reach: number, time: number, yellow: boolean) {
  const dx = c[0] - a[0], dz = c[1] - a[1];
  const k = side / Math.hypot(dx, dz);
  const p = (u: number, v: number, h = 0): Point => [
    a[0] + dx * u - dz * k * v, a[1] + dz * u + dx * k * v, a[2] + (c[2] - a[2]) * u + h,
  ];
  const high = yellow ? gilt : edge, mid = yellow ? brass : nickel, low = yellow ? bronze : gunmetal;
  const inside = -gauge * .52, outside = gauge * .48;
  const heel = p(0, inside), nose = p(1, inside), rim = p(1, outside), seat = p(0, outside);
  const ridge = p(.1, -.2 * gauge, .024), top = p(.93, -.2 * gauge, .021);
  const duration = .125;
  b.tri(heel, nose, ridge, [low, patina, high], time, duration, a);
  b.tri(ridge, nose, top, [high, low, high], time, duration, a);
  b.tri(ridge, top, seat, [mid, high, low], time, duration, a);
  b.tri(top, rim, seat, [high, mid, low], time, duration, a);
  b.tri(seat, heel, ridge, [low, mid, high], time, duration, a);
  b.tri(top, nose, rim, [high, low, mid], time, duration, a);

  // A hardened, squared chisel runs out of the socket after it locks.
  // The dark return face is thicker beneath the leading edge.
  const socket = p(.48, .15 * gauge, .012);
  const t = time + .075;
  const cut = (u: number, v: number, h: number) => p(u, outside + reach * v, gauge * h);
  const base = cut(.12, -.08, 0), back = cut(.87, -.08, 0);
  const lip = cut(.24, .84, .47), point = cut(.73, .84, .47);
  const blade = cut(.24, 1, .3), tip = cut(.73, 1, .3), sole = cut(.73, .98, -.26);
  b.tri(base, back, lip, [low, patina, mid], t, .14, socket, .063);
  b.tri(back, point, lip, [low, high, mid], t, .14, socket, .063);
  b.tri(lip, point, blade, [mid, high, high], t, .14, socket, .063);
  b.tri(blade, point, tip, [high, high, mid], t, .14, socket, .063);
  b.tri(point, back, sole, [mid, gunmetal, low], t, .14, socket, .063);
  b.tri(point, sole, tip, [mid, low, mid], t, .14, socket, .063);
  b.tri(blade, tip, sole, [high, low, gunmetal], t, .14, socket, .063);
  b.jewel(p(1, 0, .031), gauge * .32, yellow ? nickel : brass, time + .052, .127, a, .04);

  // A pair of unequal machining chips skips away from selected cuts.
  if (reach < .145) return;
  for (let i = 0; i < 2; i++) {
    const u = .14 + b.random() * .7;
    const v = 1.14 + i * .14;
    const h = .3 + b.random() * .85;
    b.tri(cut(u, v, h), cut(u + .17, v, h), cut(u + .23, v + .25, h + .24),
      [low, high, mid], time + .09, .21, point, .13 + .06 * i);
  }
}

export const steel = {
  C(b) {
    const d = b.aspect / 2;
    const strike: Point = [.485, .12, .024];
    const pivot: Point = [.665, .12, .104];
    const bow = (b.seed - .5) * .045;
    // Impact drives a short piston out from under the card. The heavy
    // pawl at the split carries two shafts with different tooth pitches.
    for (const offset of [-.056, .056]) {
      b.ribbon([strike, [.58, .12 + offset, .059], [.68, .12 + offset, .091], pivot],
        [.068, .085, .072, .05], [gunmetal, nickel, edge, bronze], 0, .13, .02);
    }
    b.jewel(pivot, .099, bronze, .014, .125, strike, .02);
    b.jewel([pivot[0], pivot[1], .166], .072, gilt, .042, .13, strike, .027);

    const long: Point[] = [pivot, [.792, -.05, .082], [.87 + bow, -.51 * d, .116],
      [.854, -.86 * d - .05, .165], [.756, -d - .176, .235],
      [.568, -d - .274, .216], [.393, -d - .26, .131]];
    const short: Point[] = [pivot, [.827, .312, .076], [.78, .56 * d + .32, .094],
      [.619, .63 * d + .44, .061]];
    for (let i = 0; i < long.length - 1; i++) {
      link(b, long[i], long[i + 1], 1, [.134, .11, .124, .106, .09, .065][i],
        [.094, .151, .116, .173, .102, .061][i], .027 + .049 * i, i === 1 || i === 4);
    }
    for (let i = 0; i < short.length - 1; i++) {
      link(b, short[i], short[i + 1], -1, [.15, .117, .079][i],
        [.189, .131, .076][i], .05 + .053 * i, i !== 1);
    }
  },
} satisfies Record<string, Motif>;
