import type { EntryMesh, Motif, Point } from "./mesh.ts";

// A bent spine keeps the inner and outer edges of a ribbon in phase.
function bend(root: Point, elbow: Point, tip: Point, steps = 7): Point[] {
  return Array.from({ length: steps + 1 }, (_, i): Point => {
    const t = i / steps, a = (1 - t) ** 2, m = 2 * t * (1 - t);
    const axis = (k: number) => a * root[k] + m * elbow[k] + t * t * tip[k];
    return [axis(0), axis(1), axis(2)];
  });
}

// Bant. A folded mantle opens into a single high, swept wing. The longest
// primaries follow the elbow, leaving blue slits between their gold shafts.
function bant(b: EntryMesh) {
  const d = b.aspect / 2, gust = .07 * b.seed;
  const root: Point = [.515, d * .65, .04];
  const shoulder: Point = [.68, -.08, .21];
  b.ribbon([root, [.61, d * .43, .11], shoulder, [.63, -.28, .28], [.74, -d, .37]],
    [.09, .17, .16, .09, .004], ["#1c865f", "#7df6ac", "#fff2a9", "#feffff", "#7ceaff"], 0, .27);
  for (let i = 0; i < 7; ++i) {
    const t = i / 6, start = .044 + .031 * i;
    const stem: Point = [.56 + .095 * t, d * .42 * (1 - t) - .19 * t, .11 + .11 * t];
    const tip: Point = [1.11 - .35 * t ** 2, d * .56 * (1 - t) - (d + .42 + gust) * t, .14 + .34 * t];
    const vane = bend(stem, [.94 - .2 * t, stem[1] - .23 * t + .15, .29 + .18 * t], tip);
    b.ribbon(vane, [.04, .096, .112, .09, .068, .051, .027, .002],
      ["#1264a0", "#4594ca", "#7ccaff", "#a5f1ff", "#f1ffff", "#ffffff", "#fffed3", "#ffe190"], start, .24, .065);
    b.ribbon(vane.slice(0, 6).map(([x, z, h]): Point => [x, z, h + .009]),
      [.019, .023, .019, .014, .009, .001], "#fff1be", start + .025, .18, .065);
  }
  b.jewel(shoulder, .085, "#ffe18b", .12, .24, root);
  // The wake folds back low over the grass on the opposite flank.
  for (let i = 0; i < 3; ++i) {
    const trail = bend([-.41, d, .03], [-1.1 + .08 * i, d + .22, .08], [-.78 - .11 * i, d - .33 - .2 * i, .14]);
    b.ribbon(trail, [.05, .067, .06, .047, .04, .029, .016, .002],
      ["#39be7d", "#90ffd0", "#ffffc4"][i], .063 * i, .29);
  }
}

// Esper. Four planes meet at the polished keel of each floating spindle.
// Finer strands of etherium wind from one suspended point to the next.
function spindle(b: EntryMesh, p: Point, length: number, start: number, from: Point) {
  const [x, z, h] = p, w = length * .34;
  const top: Point = [x + w * .34, z - length, h + .1];
  const low: Point = [x - w * .23, z + length * .76, h - .08];
  const seam: Point = [x + w * .16, z + .02, h + w];
  for (const s of [-1, 1]) {
    const side: Point = [x + w * s, z - length * .22, h];
    b.tri(top, seam, side, ["#ffffff", "#51e6ff", s > 0 ? "#2865ae" : "#e2f9ff"], start, .21, from);
    b.tri(low, seam, side, ["#927dfb", "#3c70de", s > 0 ? "#100b32" : "#252652"], start, .21, from);
  }
}

function esper(b: EntryMesh) {
  const d = b.aspect / 2;
  const root: Point = [-.49, d * .54, .03];
  const blue = "#50dfff", dark = "#2d2371", frost = "#edfaff";
  // A broad hooked flourish, its silver outside edge and a detached filament.
  for (let i = 0; i < 3; ++i) {
    const inset = i * .063;
    const wire = [
      ...bend(root, [-1.32 + inset, d + .11, .06], [-1.02 + inset, .04, .19], 6),
      ...bend([-1.02 + inset, .04, .19], [-.77 + inset, -.28, .31], [-.81 + inset, -d - .44, .32], 6).slice(1),
    ];
    b.ribbon(wire, wire.map((_, k) => (.012 + Math.sin(k / 12 * Math.PI) * [.068, .013, .023][i])),
      [dark, frost, blue][i], i * .027, .38);
  }
  spindle(b, [-.71, .045, .2], .31, .05, root);
  spindle(b, [-.92, -d + .095, .25], .18, .16, [-.9, -.17, .2]);
  spindle(b, [-.77, -d - .44, .34], .117, .3, [-.79, -d - .24, .31]);
  const east: Point = [.5, -d * .68, .03];
  const focus: Point = [.86, -.08 + .1 * b.seed, .19];
  for (const s of [-1, 1]) {
    const path = bend(east, [.9 + s * .24, -d - .16, .22], focus);
    b.ribbon(path, [.025, .043, .037, .032, .024, .017, .015, .008], s > 0 ? frost : blue, .03, .25);
  }
  spindle(b, focus, .24, .13, east);
  b.ribbon(bend(focus, [.67, d * .58, .25], [.97, d + .06, .14]),
    [.008, .026, .039, .04, .032, .025, .016, .002], blue, .22, .29);
  b.jewel([.91, d * .74, .21], .042, frost, .28, .24, focus);
}

// Grixis. Bone hooks emerge in sequence from a ruptured stratum. Their
// hollows point inward while thin blue plumes peel off against the current.
function grixis(b: EntryMesh) {
  const d = b.aspect / 2;
  const seam: Point[] = [[-.86, d + .1, .045], [-.63, d + .18, .09], [-.37, d + .12, .11],
    [-.085, d + .22, .07], [.14, d + .15, .1], [.46, d + .2, .09], [.68, d * .85, .06]];
  b.ribbon(seam, [.008, .16, .19, .21, .17, .12, .01],
    ["#f63256", "#2b123a", "#731338", "#130c29", "#421338", "#a61d37", "#ff3b31"], 0, .26);
  b.ribbon(seam.map(([x, z, h]) => [x, z + .03, h + .015] as Point),
    [.005, .026, .043, .023, .042, .026, .002], "#ff5157", .025, .24);
  for (let i = 1; i <= 5; ++i) {
    const root = seam[i], [x, z] = root, age = .047 * i;
    const length = [.45, .51, .43, .31, .23][i - 1] - .04 * b.random();
    const tusk: Point[] = [root, [x - .09, z + .1, .14], [x - .12, z + .64 * length, .125],
      [x - .09, z + .91 * length, .16], [x, z + length, .24], [x + .11, z + .88 * length, .32]];
    b.ribbon(tusk, [.15, .115, .094, .065, .038, .002],
      ["#250d32", "#4e203f", "#ae6473", "#f4a493", "#ffe0c7", "#ac8dda"], age, .25, .02);
    b.jewel(root, .063, "#ab2343", age, .13, root, .04);
  }
  for (const [i, s] of [-1, 1].entries()) {
    const source = seam[i ? 6 : 0];
    const fall = i ? d * .37 + .11 : 0;
    const fuel: Point = [s * .81, d * .22 + .35 * fall, .19];
    const plume: Point[] = [source, [s * .7, d * .6, .12], fuel, [s * .97, -.07 + .71 * fall, .23],
      [s * .89, -d * .54 + fall, .29], [s * .67, -d * .78 + fall, .35], [s * (.72 + i * .31), -d - .36 + fall, .45]];
    b.ribbon(plume, [.01, .17, .12, .13, .09, .055, .002],
      ["#e23556", "#441439", "#3c2670", "#3751c2", "#299bda", "#4becff", "#c1f9ff"], .04 + i * .08, .39);
    b.ribbon([fuel, [s * .64, -.05 + .62 * fall, .26], [s * .64, -.24 + .7 * fall, .22], [s * .77, -d * .57 + fall, .33]],
      [.02, .054, .023, .002], "#54d8ff", .21 + i * .08, .24);
  }
}

// Jund. The vent breaks through the back edge first. Thrust plates hinge
// away from the hot seam and throw glowing ejecta into the air.
function jund(b: EntryMesh) {
  const d = b.aspect / 2;
  const fault: Point[] = [[.49, -d + .01, .02], [.34, -d - .21, .08], [.06, -d - .11, .09],
    [-.14, -d - .25, .12], [-.39, -d - .15, .15], [-.61, -d - .23, .12], [-.84, -d + .11, .04]];
  const coal = "#241d27", moss = "#608136", lava = "#ff4b12", hot = "#ffd773";
  b.ribbon(fault, [.12, .09, .19, .25, .19, .13, .006],
    ["#f63b17", "#f45c17", lava, hot, "#fff0ab", lava, "#ca1406"], 0, .19);
  for (let i = 1; i < fault.length; ++i) {
    const from = fault[i - 1], end = fault[i], age = (i - 1) * .032;
    const rise = [.13, .3, .47, .33, .41, .19][i - 1];
    const toe: Point = [end[0], end[1] - .26, .06];
    const peak: Point = [end[0] - .13 * b.random(), end[1] - .16 - .18 * b.random(), rise];
    const spine: Point = [from[0] - .025, from[1] - .11, rise * .68];
    b.tri(from, spine, peak, [hot, "#aa3816", coal], age, .21, from, .012);
    b.tri(from, end, peak, [lava, "#f2250b", "#581c0a"], age, .21, from, .012);
    b.tri(end, toe, peak, ["#643925", coal, i % 3 ? moss : "#a4d942"], age, .21, from, .012);
    b.tri(spine, toe, peak, [coal, "#352b1f", "#858845"], age, .21, from, .012);
    b.ribbon([end, spine, peak], [.063, .018, .002], [hot, lava, "#f33a16"], age + .075, .19);
    const fragment: Point = [peak[0] - .09, peak[1] - .067, rise + .063];
    b.jewel(fragment, .026 + .03 * b.random(), i % 2 ? lava : hot, age + .16, .23, end, .19);
  }
  // Two low, hooked spurs split off toward the viewer.
  for (const s of [-1, 1]) {
    const foot: Point = [s * .48, s > 0 ? -.1 : d * .24, .02];
    const knee: Point = [s * .88, s > 0 ? .06 : d * .56, .1];
    const tooth: Point = s > 0 ? [1.08, d + .05, .31] : [-.83, d + .36, .24];
    b.tri(foot, knee, tooth, [lava, "#70412b", "#262528"], .12, .23, foot);
    b.tri(foot, [s * .75, s > 0 ? d * .78 : d + .12, .06], tooth, ["#ae2508", coal, moss], .12, .23, foot);
    b.ribbon([foot, knee, tooth], [.087, .057, .003], [hot, lava, "#ff843b"], .12, .23);
    b.leaf(knee, [s * 1.1, s > 0 ? -.08 : d * .28, .24], .13, "#364422", "#a5da54", .23, .22);
  }
}

// Naya. A heavy footfall parts the canopy. Each broad blade unpleats from
// its midrib. Deep natural splits break up the fan along the outer margin.
function canopy(b: EntryMesh, stem: Point, bendAt: Point, tip: Point, girth: number, start: number) {
  const midrib = bend(stem, bendAt, tip, 8);
  b.ribbon(midrib, [.087, .064, .032, .014, .002], ["#567233", "#d8f174", "#fffac7"], start, .27);
  for (let i = 1; i < midrib.length - 1; ++i) {
    const a = midrib[i - 1], p = midrib[i], c = midrib[i + 1];
    const dx = c[0] - a[0], dz = c[1] - a[1], length = Math.hypot(dx, dz);
    const half = girth * Math.sin(i * Math.PI / 8);
    for (const s of [-1, 1]) {
      const width = half * (1 - b.random() * .22);
      const shoulder: Point = [p[0] + width * s * dz / length, p[1] - width * s * dx / length, p[2] - .042];
      const tooth: Point = [shoulder[0] + dx * .67, shoulder[1] + dz * .67, shoulder[2] + .024];
      const age = start + i * .023;
      const margin = s > 0 ? "#9ae648" : "#4fd671";
      b.tri(a, shoulder, p, ["#086438", "#1db155", margin], age, .2, p, .08);
      b.tri(p, shoulder, tooth, [margin, "#31933a", "#efe85f"], age, .2, p, .08);
      b.tri(p, c, tooth, ["#15763f", margin, "#bbf655"], age, .2, p, .08);
    }
  }
}

function naya(b: EntryMesh) {
  const d = b.aspect / 2;
  const trunk: Point = [.52, d * .35, .06];
  canopy(b, trunk, [.96, .01, .34], [.79, -d - .39, .35], .22, 0);
  canopy(b, trunk, [.96, d * .46, .24], [1.055, d + .25, .16], .145, .074);
  canopy(b, [-.52, -.07, .05], [-.66, -d - .06, .24], [-1.1, -d - .07, .41], .16, .11);
  // Ivory roots curl over the near bank; hanging scarlet bracts open in
  // alternating pairs with a narrow pale lip caught in the sunlight.
  const root: Point = [-.535, d * .54, .04];
  const vine = bend(root, [-1.05, d + .05, .31], [-.5, d + .57, .18], 9);
  b.ribbon(vine, [.12, .086, .064, .049, .026, .003], ["#667333", "#ffdd96", "#fffde5"], 0, .36);
  for (let i = 1; i < 9; ++i) {
    const p = vine[i], sign = i % 2 ? -1 : 1;
    const tip: Point = [p[0] + sign * (i === 2 ? .15 : .26 - i * .012), p[1] + .14 - i * .013, p[2] + .11];
    const delay = .065 + i * .031;
    b.leaf(p, tip, .125 - i * .006, "#a01614", "#ff592a", delay, .2);
    b.leaf(tip, [tip[0] + sign * .04, tip[1] - .042, tip[2] + .04], .044, "#ffb735", "#fffadb", delay + .022, .17);
  }
}

export const shards = { WUG: bant, WUB: esper, UBR: grixis, BRG: jund, WRG: naya } satisfies Record<string, Motif>;
