import type { EntryMesh, Motif, Point } from "./mesh.ts";

const amber = "#ce792c", straw = "#ffca5c", pearl = "#fffdf2", opal = "#d9f7ff";

// Curved rachis with alternating grains. Follow its local tangent so
// the awns continue the bend of the stalk as the ear bows under load.
function wheat(b: EntryMesh, root: Point, knee: Point, neck: Point, tip: Point,
  bend: number, pairs: number, start: number) {
  const dx = tip[0] - neck[0], dz = tip[1] - neck[1];
  const length = Math.hypot(dx, dz);
  const point = (t: number, offset = 0, rise = 0): Point => {
    const across = (4 * bend * t * (1 - t) + offset) / length;
    return [neck[0] + dx * t - across * dz, neck[1] + dz * t + across * dx,
      neck[2] + (tip[2] - neck[2]) * t + .052 * t * (1 - t) + rise];
  };
  // All parts of the head expand from the impact together. Sharing a
  // source and clocks keeps kernels attached even as the shader adds wind.
  const duration = .364;
  const offset = (p: Point, w: number): Point => [p[0] - dz*w/length, p[1] + dx*w/length, p[2]];
  let last = root, radius = .036;
  function stalk(to: Point, width: number, base: string, cap: string) {
    const l = offset(last, radius), r = offset(last, -radius), a = offset(to, width), z = offset(to, -width);
    const lift = last === root ? 0 : .076;
    b.vertex(l, base, start, duration, root, lift);
    b.vertex(r, base, start, duration, root, lift);
    b.vertex(a, cap, start, duration, root, .076);
    b.vertex(r, base, start, duration, root, lift);
    b.vertex(a, cap, start, duration, root, .076);
    b.vertex(z, cap, start, duration, root, .076);
    last = to;
    radius = width;
  }
  stalk(knee, .022, amber, straw);
  stalk(neck, .014, straw, pearl);
  stalk(point(.36), .011, pearl, straw);
  stalk(point(.72), .008, straw, pearl);
  stalk(tip, .002, pearl, opal);
  for (let i = 0; i < pairs * 2; i++) {
    const t = .82 * i / (pairs * 2);
    const side = i % 2 ? -1 : 1;
    const size = (.107 - .044 * t) * (.86 + b.random() * .2) * pairs / 6;
    const seat = point(t);
    const end = point(t + .95 / pairs, side * size, .021);
    const ridge = point(t + .43 / pairs, side * size * .56, .041);
    const glow = side > 0 ? pearl : "#fff4c9";
    for (const half of [-1, 1]) {
      const cheek = point(t + (.44 - half * .143) / pairs, side * size * (.56 + .357 * half), .012);
      const shade = half > 0 ? amber : "#ffda81";
      b.tri(seat, cheek, ridge, [shade, shade, glow], start, duration, root, .076);
      b.tri(cheek, ridge, end, [shade, glow, pearl], start, duration, root, .076);
    }
    const awn = point(t + (1.74 + .39 * b.random()) / pairs, side * size * 1.24, .044);
    b.tri(end, offset(end, .012), awn, [pearl, straw, i % 3 ? straw : opal], start, duration, root, .076);
  }
}

// The first contact throws chaff almost horizontally. The narrow trails
// break up with distance. A few larger flecks hang above the shorter ones.
function sunbreak(b: EntryMesh, d: number) {
  for (let i = 0; i < 13; i++) {
    const u = (i + .45 * b.random()) / 13;
    const source: Point = [.301 + .203 * u, d - .019, .013];
    const drift = -.767 + 1.246 * u, reach = .236 + .301 * b.random();
    const grain = .014 + .019 * b.random();
    const ray = (k: number): Point => [source[0] + k * drift, source[1] + k * reach,
      .019 + k * .093 + .154 * k * (1 - k)];
    const start = .089 * b.random();
    b.ribbon([source, ray(.16), ray(.43), ray(.68 + .22 * b.random())],
      [grain * 1.9, grain, .012, .001], ["#d68a30", "#fff4b8", pearl, opal],
      start, .233 + .07 * u, .057);
    const dust = ray(.92 + .22 * b.random());
    b.jewel(dust, grain * .72, i % 3 ? pearl : straw, start + .075, .304 + .084 * u, source, .182);
  }
}

export const light = {
  W(b) {
    const d = b.aspect / 2;
    const root: Point = [.467, .84 * d, .014];
    sunbreak(b, d);
    // The near lip of the print presses down the low blades while the
    // taller stems spring back in sequence beyond its right edge.
    b.ribbon([root, [.577, d + .022, .052], [.715, d + .083, .091], [.883, d + .098, .11],
      [1.069, d + .049, .074]], [.12, .106, .075, .039, .001], [amber, straw, pearl, opal, "#ffd996"], 0, .269, .044);
    b.ribbon([root, [.521, d + .053, .037], [.419, d + .116, .033], [.217, d + .123, .034]],
      [.071, .088, .032, .001], [amber, "#ffea99", pearl, straw], .01, .216, .026);
    b.ribbon([root, [.622, .69 * d, .074], [.812, .624 * d, .149], [.964, .651 * d, .157], [1.12, .796 * d, .126]],
      [.059, .108, .078, .034, .001], ["#ad6324", "#fac452", pearl, opal, pearl], .027, .31, .067);
    wheat(b, root, [.608, .55 * d, .109], [.665, -.04 * d, .219],
      [.724 + .07 * b.random(), -.71 * d - .174, .414], -.057, 6, 0);
    wheat(b, root, [.659, .601 * d, .086], [.816, .338 * d, .149],
      [1.021, -.172 * d - .118, .309], .033, 4, .058);
    b.ribbon([root, [.589, .376 * d, .131], [.571, -.047 * d, .24], [.54, -.39 * d, .361]],
      [.017, .043, .018, .002], [amber, "#fff399", pearl, opal], .032, .36, .054);
    // Thin shafts show through the gap between the two heads.
    for (const [i, x] of [.908, .863, 1.118].entries()) {
      const tip: Point = [x, d * [-.766, -.331, .392][i], .292 + .132 * b.random()];
      b.ribbon([root, [.69 + i * .037, .539 * d, .124], tip], [.008, .021 - i * .004, .0008],
        [amber, "#fff5cf", opal], .018 + .044 * i, .349, .042);
    }
    for (let i = 0; i < 7; i++) {
      const tip: Point = [.677 + .421 * b.random(), -.058 - d * b.random(), .214 + .246 * b.random()];
      b.jewel(tip, .011 + .009 * b.random(), i % 2 ? straw : pearl, .081 + i * .022, .327, root, .112);
    }
  },
} satisfies Record<string, Motif>;
