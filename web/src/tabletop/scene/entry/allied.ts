import type { EntryMesh, Motif, Point } from "./mesh.ts";

// Azorius. A run of vaulted bays builds outward from the boundary.
// The blue reveals reach the keystones just before the ivory tracery.
function arcade(b: EntryMesh) {
  const far = -b.aspect / 2;
  const piers = [-.88, -.62, -.27, -.01, .17];
  const heights = [.31, .48, .33, .22];
  const base = (x: number): Point => [x, far - .025 + Math.max(0, -.55 - x) * .93, .025];
  const blue = "#256bda", white = "#fff9e2", gold = "#ffd780";
  b.ribbon([[.34, far, .02], base(-.53), base(-.88), [-.92, far + .47, .04]],
    [.004, .1, .092, .003], ["#91dcff", blue, "#ceeaff", white], 0, .2);
  for (let i = 0; i < heights.length; i++) {
    const left = piers[i], right = piers[i + 1], centre = (left + right) / 2;
    const reach = heights[i] + b.random() * .025;
    const peak: Point = [centre, far - reach, reach * .79];
    const start = .018 + Math.abs(i - 1) * .039;
    for (const foot of [left, right]) {
      const dx = centre - foot;
      const shoulder: Point = [foot, far - reach * .43, reach * .39];
      const elbow: Point = [foot + .27 * dx, far - reach * .77, reach * .68];
      b.ribbon([base(foot), shoulder, elbow, peak],
        [.063, .087, .067, .045], [blue, "#1e4893", blue, "#9af2ff"], start, .26);
      b.ribbon([base(foot), [foot, shoulder[1], shoulder[2] + .014],
        [elbow[0], elbow[1], elbow[2] + .014], peak],
        [.014, .036, .027, .013], [gold, white, "#b6eaff", white], start + .04, .28);
      const shaft: Point = [centre, far - reach * .48, reach * .43];
      b.tri(shaft, [centre - dx * .42, far - .07, .055], base(centre),
        ["#dbfcff", "#478af3", "#203e98"], start + .06, .23, base(centre));
    }
    b.jewel(peak, .019 + reach * .043, gold, start + .21, .16, base(centre), .04);
    b.leaf(peak, [centre, far - reach * 1.24, reach * 1.02], reach * .077,
      gold, white, start + .24, .183);
  }
  // A shorter stair landing on the opposite bank catches the reflected light.
  for (let i = 0; i < 4; i++) {
    const x = .54 + i * .068, z = -far - .03 - i * .07;
    b.ribbon([[x, z - .19, .03], [x, z, .05], [x - .086, z + .087, .04]],
      [.012, .051, .019], [blue, white, "#72c4ff"], .025 + i * .049, .24);
  }
}

// Dimir. A translucent wake peels away from a deep ink current.
// Use the same curved spine for the dark body and the broken blue crest.
function undertow(b: EntryMesh) {
  const d = b.aspect / 2;
  function curl(a: Point, c: Point, e: Point, f: Point, size: number, start: number) {
    const path: Point[] = [], shine: Point[] = [], widths: number[] = [];
    for (let i = 0; i <= 16; i++) {
      const t = i / 16, u = 1 - t;
      const at = (j: number) => a[j]*u*u*u + 3*c[j]*u*u*t + 3*e[j]*u*t*t + f[j]*t*t*t;
      const width = size * (.58 + 1.32 * Math.sin(t * Math.PI)) * u;
      path.push([at(0), at(1), at(2)]);
      widths.push(width);
      shine.push([at(0) - width * .205, at(1), at(2) + .015]);
    }
    b.ribbon(path, widths, "#101039", start, .374, .082);
    b.ribbon(shine, widths.map(w => w * .54), "#5141c3", start + .018, .358, .082);
    b.ribbon(shine.slice(4), widths.slice(4).map(w => w * .161),
      "#79edff", start + .077, .266, .081);
    for (const i of [6, 9, 12]) {
      const p = path[i], q = path[i + 1];
      const tip: Point = [p[0] + (q[0] - p[0]) * 2.6 + (i === 9 ? -.053 : .086),
        p[1] + (q[1] - p[1]) * 2.6, p[2] + .065 + b.random() * .06];
      b.leaf(p, tip, size * .28, "#221560", "#92eaff", start + .013 * i, .18, .1);
    }
  }
  const source: Point = [.48, d * .76, .03];
  curl(source, [1.11, d + .18, .14], [.36, -d - .37, .28], [1.07, -d - .29, .49], .214, 0);
  curl([.68, .12, .1], [1.095, .31, .09], [1.141, -.63, .32], [.882, -.256, .41], .173, .079);
  curl([.71, -.39 * d, .17], [.57, -d - .44, .21], [.18, -d - .31, .19],
    [.267, -d - .043, .35], .103, .104);
  curl([-.46, d * .44, .02], [-.94, d * .52, .12], [-.58, d + .34, .14],
    [-.99, d + .26, .23], .135, .038);
  const drops: Point[] = [[.87, -.18, .28], [.78, -d - .174, .34],
    [.92, -d - .37, .39], [-.975, d + .049, .22]];
  for (const [i, tip] of drops.entries()) {
    const root: Point = i === 3 ? [-.703, d, .104] : [.677, -.16, .1];
    b.jewel(tip, .036 - i * .003, i & 1 ? "#9972fe" : "#76ecff", .192 + i * .035, .223, root, .138);
  }
}

// Rakdos. A whip cracks along the stage lip. The outer barbs carry
// a hot bevel, then shed small coals into the rising flare.
function lash(b: EntryMesh) {
  const d = b.aspect / 2;
  const coil: Point[] = [[.34, d, .02], [.04, d + .09, .05], [-.22, d + .12, .08],
    [-.54, d + .135, .13], [-.8, d + .04, .21], [-.93, d - .19, .25],
    [-.86, d - .44, .30], [-.68, d - .53, .38]];
  b.ribbon(coil, [.04, .117, .14, .119, .103, .072, .042, .003], "#280a25", 0, .32, .11);
  b.ribbon(coil, [.011, .04, .046, .035, .039, .029, .012, .001],
    ["#ffca60", "#fa4622", "#d91432", "#fc331b", "#ff9543", "#ff3337", "#bf1241", "#ff9075"], .02, .32, .13);
  for (let i = 1; i < coil.length - 1; i++) {
    const foot = coil[i], next = coil[i + 1];
    const dx = next[0] - foot[0], dz = next[1] - foot[1];
    const length = [.23, .42, .34, .23, .16, .11][i - 1] + .033 * b.random();
    const k = length / Math.hypot(dx, dz);
    const spine: Point = [foot[0] - .26 * dx + dz * k * .43,
      foot[1] - .26 * dz - dx * k * .43, foot[2] + .077];
    const hook: Point = [foot[0] - .56 * dx + dz * k, foot[1] - .56 * dz - dx * k, foot[2] + .13];
    const when = i * .029;
    b.tri(foot, next, spine, ["#380622", "#100a1d", "#b01537"], when, .21, foot, .109);
    b.tri(next, spine, hook, ["#170924", "#720f2d", "#ff402d"], when, .21, foot, .109);
    b.ribbon([foot, spine, hook], [.048, .027, .002],
      ["#c0102a", "#ff4f1f", "#ffda77"], when + .038, .2, .13);
    b.jewel([hook[0] + .037, hook[1] + .03, hook[2] + .061], .019,
      "#ffb151", when + .1, .19, spine, .13);
  }
  const hearth: Point = [.5, -d * .46, .035];
  for (let i = 0; i < 3; i++) {
    const x = .61 + .16 * i;
    const burn: Point[] = [hearth, [x - .039, -d * [.87, .61, .3][i], .11],
      [x + [.016, -.047, .071][i], -d * [1.13, .941, .6][i], .171],
      [x + [-.12, .113, .177][i], -d - [.156, .337, -.063][i], .316]];
    b.ribbon(burn, [.074, .197, .084, .001], ["#240821", "#650d36", "#f32619", "#ffc770"],
      .044 * i, .372, .128);
    b.ribbon(burn, [.021, .041, .023, .001], ["#a20e37", "#ff5629", "#ffb74a", "#ffde8d"],
      .025 + .034 * i, .41, .148);
  }
}

// Gruul. Red light opens a fault under the paving. The heaviest
// pieces heave once while the splinters fly higher than the caps.
function rubble(b: EntryMesh) {
  const d = b.aspect / 2;
  function heave(base: Point, centre: Point, r: number, tilt: number, start: number) {
    const rim: Point[] = [];
    for (let i = 0; i < 5; i++) {
      const a = i * 1.257 + tilt + .28 * b.random();
      const w = r * (.73 + .34 * b.random());
      rim.push([centre[0] + w * Math.cos(a), centre[1] + w * Math.sin(a),
        centre[2] + w * (.38 * Math.cos(a) + .12 * b.random())]);
    }
    for (let i = 0; i < 5; i++) {
      const a = rim[i], c = rim[(i + 1) % 5];
      const heel = (p: Point): Point => [p[0] - .03 * Math.sign(p[0]), p[1] - .03, .014];
      const side = i & 1 ? "#9f3626" : "#542127";
      b.tri(heel(a), a, c, ["#fd501f", side, "#3b2125"], start, .26, base, .15);
      b.tri(heel(a), heel(c), c, ["#fd501f", "#ffbb44", "#3b2125"], start, .26, base, .15);
      b.tri(a, centre, c, [i < 2 ? "#c1db59" : "#698b34", "#456628", "#26492d"], start, .26, base, .15);
    }
    const p = rim[2];
    b.leaf(p, [p[0] - .052, p[1] - .14, p[2] + .07], r * .41,
      "#46642b", "#bcf360", start + .098, .21, .15);
  }
  const root: Point = [.45, -.25 * d, .019];
  const split: Point = [.79, .14, .043];
  b.ribbon([root, [.71, -.21, .02], [.66, .057, .042], split, [.9, .46, .04],
    [1.12, .53, .02]], [.046, .094, .063, .126, .048, .001],
    ["#ef3018", "#ffb320", "#ff4825", "#ffea71", "#eb4c19", "#ff7918"], 0, .177, .005);
  b.ribbon([split, [.98, .06, .023], [.95, -.14, .03], [1.12, -.31, .06]],
    [.062, .041, .03, .003], "#ff7123", .085, .16, .02);
  b.ribbon([[-.364, -d + .021, .01], [-.57, -d - .047, .033], [-.77, -d - .291, .028],
    [-1.045, -d - .347, .012]], [.103, .149, .053, .002], ["#ad2f13", "#ffa330", "#ff4a19", "#d13b21"], .022, .245, .013);
  heave(root, [.849, -.177, .21], .221, .27, .031);
  heave(root, [.654, .29, .138], .177, .5, .055);
  heave(split, [1.01, .24, .119], .126, .83, .104);
  heave([-.41, -d, .015], [-.536, -d - .154, .129], .165, .1, .055);
  heave([-.52, -d, .025], [-.794, -d - .06, .176], .135, .6, .109);
  for (let i = 0; i < 7; i++) {
    const edge: Point = i < 4 ? split : [-.61, -d - .05, .083];
    const a = i < 4 ? i * .57 - 1.31 : i * .66;
    const tip: Point = [edge[0] + .305 * Math.cos(a), edge[1] + .43 * Math.sin(a),
      .164 + .217 * b.random()];
    b.jewel(tip, .026 + b.random() * .034, i % 3 ? "#d64b21" : "#ace846",
      i * .023 + .083, .308, edge, .165);
  }
}

// Selesnya. Forking stems gather into little choirs of trumpets.
// Each bloom opens one folded petal at a time around a gold filament.
function choir(b: EntryMesh) {
  const d = b.aspect / 2;
  function bloom(base: Point, angle: number, size: number, start: number) {
    const reach = (a: number, r: number, h: number): Point =>
      [base[0] + size * r * Math.cos(a), base[1] + size * r * Math.sin(a), base[2] + size * h];
    for (const [i, spread] of [-.78, .64, -.29, .23].entries()) {
      const a = angle + spread + .14 * (b.random() - .5);
      const tip = reach(a, [.88, .83, 1.12, 1][i], .3 + .14 * i);
      b.leaf(base, tip, size * (.44 + i * .042),
        i < 2 ? "#77b655" : "#d1ee91", i === 2 ? "#fff3be" : "#fffef3", start + i * .023, .181, .077);
    }
    const heart = reach(angle, .66, .82);
    b.ribbon([base, heart], [size * .113, size * .043], ["#eee685", "#ffac34"], start + .001, .17);
    b.jewel(heart, size * .101, "#ffde69", start + .086, .205, base, .056);
  }
  const foot: Point = [-.419, .24 * d, .01], joint: Point = [-.764, -.18 * d, .127];
  const crown: Point = [-.708, -d - .018, .208], bud: Point = [-.931, -.647 * d, .132];
  const sprout: Point = [.662, d + .11, .098];
  b.ribbon([foot, [-.64, .31 * d, .04], joint, [-.665, -.77 * d, .171], crown],
    [.034, .092, .071, .041, .027], ["#23592e", "#5e9e31", "#99d138", "#5eac48", "#ddf198"], 0, .249, .045);
  b.ribbon([joint, [-.899, -.316 * d, .103], bud], [.051, .033, .013],
    ["#4c8129", "#82c039", "#e5ef8e"], .082, .17);
  b.leaf(foot, [-.77, d + .028, .084], .176, "#196632", "#ade64c", .027, .223);
  b.leaf([-.603, .293 * d, .04], [-1.054, .44 * d, .169], .134, "#35762d", "#d5f271", .068, .214);
  b.leaf(joint, [-1.046, -.064 * d, .22], .105, "#369846", "#a3df47", .106, .214);
  b.leaf(crown, [-.409, -d - .186, .201], .14, "#559831", "#e8f7a3", .18, .215);
  const root: Point = [.361, d - .01, .014];
  b.ribbon([root, [.49, d + .126, .084], sprout], [.032, .05, .018], "#76b333", .022, .176);
  b.leaf(root, [.536, d + .321, .177], .125, "#38892d", "#dce96e", .047, .224);
  bloom(sprout, .331, .213, .152);
  bloom(bud, -2.59, .197, .182);
  bloom(crown, -1.728, .323, .237);
}

export const allied = { WU: arcade, UB: undertow, BR: lash, RG: rubble, WG: choir } satisfies Record<string, Motif>;
