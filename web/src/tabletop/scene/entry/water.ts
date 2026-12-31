import type { EntryMesh, Motif, Point } from "./mesh.ts";

type Section = readonly [foot: Point, lip: Point];
type Sample = { p: Point; origin: Point; color: string; start: number; span: number; lift: number };

const foam = "#f3fffe", ice = "#a2f8f3", glass = "#3adacc";

function mix(a: Point, b: Point, t: number): Point {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
}

// Keep the inside hollow of the breaker round, even where the lip
// doubles back. Interpolate the two banks of the sheet independently.
function bank(rows: Section[], i: number, t: number, side: 0 | 1): Point {
  const a = rows[Math.max(0, i - 1)][side], b = rows[i][side];
  const c = rows[i + 1][side], d = rows[Math.min(i + 2, rows.length - 1)][side];
  const at = (j: number) => b[j] + .5 * t * ((c[j] - a[j]) + t * ((2*a[j] - 5*b[j] + 4*c[j] - d[j])
    + t * (3*(b[j] - c[j]) + d[j] - a[j])));
  return [at(0), at(1), at(2)];
}

function breaker(b: EntryMesh, rows: Section[], origin: Point, delay: number, height: number) {
  const steps = height === 1 ? 3 : 2;
  const n = (rows.length - 1) * steps;
  const emit = (v: Sample) => b.vertex(v.p, v.color, v.start, v.span, v.origin, v.lift);
  const sheet: Sample[][] = [];
  for (let k = 0; k <= n; k++) {
    const i = Math.min(rows.length - 2, Math.floor(k / steps)), t = k / steps - i;
    const foot = bank(rows, i, t, 0), crest = bank(rows, i, t, 1);
    const u = k / n, phase = 17*u + b.seed*5;
    const chop = Math.sin(phase) * .6 + Math.sin(phase * 2.7) * .4;
    const curl = Math.sin(Math.PI*u) * height;
    const froth = Math.max(0, u - .34) * (1 + b.random());
    const lip: Point = [crest[0] + .025*chop*curl, crest[1] + .018*chop*curl, crest[2] + .029*chop*curl];
    const colors = ["#092c68", "#075aa9", chop > .15 ? "#128cd1" : "#095ba9",
      chop > -.15 ? "#10bfc5" : "#0b9aba", froth > .66 ? foam : froth > .36 ? ice : glass,
      froth > .29 ? foam : chop > .1 ? ice : "#68e7df"];
    const start = delay + u * .145;
    const column = [0, .16, .42 + chop*.07, .69, .955 - froth*.16, 1].map((v, j) => {
      const p = mix(foot, lip, v);
      const bow = Math.sin(Math.PI*v) * curl;
      return {
        p: [p[0], p[1] + .026*bow, p[2] + .046*bow] as Point,
        origin: mix(origin, foot, .26), color: colors[j], start: start + .034*v,
        span: .25 + .072*v, lift: .028 + (.046 + .044*u)*v,
      };
    });
    if (k) for (let j = 1; j < column.length; j++) {
      const prev = sheet[k - 1];
      emit(prev[j - 1]); emit(column[j - 1]); emit(prev[j]);
      emit(prev[j]); emit(column[j - 1]); emit(column[j]);
    }
    sheet.push(column);
  }

  // The rolling lip tears into clumps of froth as the sheet folds over.
  for (let k = Math.floor(n * .49); k < n; k += 2) {
    const rim = sheet[k][5], neighbor = sheet[k+1][5];
    const r = (.029 + .037*b.random()) * height;
    const [x,z,h] = mix(rim.p, neighbor.p, .22);
    const tip: Point = [x - r*.64, z - r*.68, h + r*.72];
    const lip = sheet[k][4].p;
    if (k % 4 === 1) b.jewel(tip, r*.61, foam, rim.start, rim.span, rim.origin, rim.lift);
    b.tri(lip, tip, neighbor.p, [glass, foam, ice], rim.start, rim.span, rim.origin, rim.lift);
    b.tri(lip, rim.p, tip, [ice, foam, foam], rim.start, rim.span, rim.origin, rim.lift);
  }

  // Broken reflections follow the curved water, stopping short of the lip.
  for (const [begin, end, depth] of [[.04, .36, 3], [.27, .65, 2], [.56, .87, 3], [.53, .74, 1]]) {
    const stripe = sheet.slice(Math.floor(n * begin), Math.ceil(n * end));
    const path = stripe.map((col): Point => {
      const [x,z,h] = col[depth].p;
      return [x, z, h + .012];
    });
    b.ribbon(path, path.map((_, i) => height * .018 * Math.sin(Math.PI*i/(path.length-1))),
      depth > 2 ? ice : "#4cc7e5", delay + .125 + .14*begin, .19, .045);
  }
}

// Small tapered lobes break away from the sheet. The larger drops keep
// a deep blue underside and a silver highlight facing the sky.
function spray(b: EntryMesh, from: Point, tip: Point, size: number, start: number, count: number) {
  const shoulder = mix(from, tip, .4), curl = mix(from, tip, .67);
  const strand: Point[] = [from, [shoulder[0], shoulder[1]-.022, shoulder[2]+.042],
    [curl[0], curl[1]-.036, curl[2]+.05], mix(from, tip, .83)];
  b.ribbon(strand, [size, size*.86, size*.38, .006], ["#109fba", glass, ice, foam], start, .23, .105);
  for (let i = 0; i < count; i++) {
    const end = mix(from, tip, .96 + .47*b.random());
    const r = size * (.15 + b.random()*.28);
    const point: Point = [Math.max(-1.11, Math.min(1.11, end[0] + (b.random()-.5)*.125)), end[1] + (b.random()-.5)*.1,
      Math.min(.555, end[2] + .054*b.random())];
    const time = start + .025 + b.random()*.044, lift = .07 + b.random()*.095;
    b.jewel(point, r, i % 3 ? ice : "#4fcada", time, .205, from, lift);
    if (i === 0 && r > .022) b.jewel([point[0] - r*.24, point[1] - r*.23, point[2] + r*.58],
      r*.58, foam, time, .205, from, lift);
  }
}

export const water = {
  U(b) {
    const d = b.aspect / 2;
    // One broad back rising into an overhanging curl on the far right.
    // The slender tongue falls back into the pocket, outside the print.
    breaker(b, [
      [[.47, .7*d, .018], [.49, .7*d, .025]],
      [[.48, .37*d, .02], [.68, .48*d, .09]],
      [[.51, -.13*d, .034], [.78, .08*d, .14]],
      [[.58, -.55*d, .042], [.92, -.26*d, .23]],
      [[.55, -.91*d, .082], [.96, -.66*d, .33]],
      [[.48, -d-.064, .13], [.89, -d-.08, .405]],
      [[.36, -d-.103, .15], [.65, -d-.264, .445]],
      [[.28, -d-.095, .14], [.37, -d-.29, .405]],
      [[.22, -d-.06, .106], [.16, -d-.215, .326]],
      [[.21, -d-.025, .074], [.12, -d-.085, .18]],
      [[.26, -d-.012, .052], [.26, -d-.016, .065]],
    ], [.47, -.54*d, .02], 0, 1);
    spray(b, [.76, -d-.16, .37], [.576, -d-.355, .45], .085, .16, 4);
    spray(b, [.45, -d-.235, .4], [.156, -d-.353, .419], .103, .195, 5);
    spray(b, [.26, -d-.185, .29], [.02, -d-.109, .245], .082, .23, 3);
    spray(b, [.838, -d-.098, .385], [.961, -d-.17, .394], .046, .16, 3);
    spray(b, [.84, -.52*d, .24], [.998, -.675*d, .24], .057, .1, 3);

    // Lower, flatter counterwash kicked out by the near corner.
    breaker(b, [
      [[.29, d-.02, .01], [.29, d, .02]],
      [[.01, d+.04, .018], [.092, d+.148, .065]],
      [[-.27, d+.065, .022], [-.18, d+.27, .087]],
      [[-.49, d+.037, .05], [-.55, d+.31, .145]],
      [[-.57, d-.04, .058], [-.8, d+.225, .23]],
      [[-.624, d-.09, .08], [-.9, d+.095, .24]],
      [[-.68, d-.14, .081], [-.928, d-.025, .195]],
      [[-.878, d-.19, .091], [-.894, d-.19, .095]],
    ], [-.28, d-.028, .02], .036, .67);
    spray(b, [-.77, d+.086, .16], [-.964, d-.015, .266], .052, .204, 3);
    spray(b, [-.66, d+.175, .16], [-.913, d+.295, .21], .073, .183, 4);
    spray(b, [-.42, d+.218, .1], [-.55, d+.415, .175], .046, .146, 3);
  },
} satisfies Record<string, Motif>;
