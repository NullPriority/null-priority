import type { Motif, Point } from "./mesh.ts";

export const enemy = {
  // Orzhov. Bevelled tithe coins spill down the folds of a velvet train.
  WB(b) {
    const far = -b.aspect / 2;
    const root: Point = [-.49, far + .38, .02];
    const gold = "#e9ac44", ivory = "#fff8dd", ink = "#21142e";
    const velvet: Point[] = [root, [-.72, far + .38, .08], [-.91, far + .2, .12],
      [-.84, far - .09, .07], [-.61, far - .22, .04], [-.28, far - .16, .07],
      [.03, far - .29, .025], [.38, far - .23, .13]];
    b.ribbon(velvet, [.08, .26, .3, .21, .23, .16, .065, 0],
      [ink, "#684880", ink, "#503264", ink, "#896699", ink, ivory], 0, .39);
    b.ribbon(velvet.map(([x, z, h]): Point => [x, z, h + .015]),
      [.03, .043, .013, .03, .015, .025, .01, 0], [gold, ivory, gold, ivory], 0, .39);
    b.ribbon([root, [-.63, far + .25, .17], [-.66, far + .11, .34], [-.78, far + .04, .42],
      [-.85, far - .06, .5], [-.79, far - .15, .53]],
    [.02, .054, .09, .035, .06, 0], [gold, "#ab8eda", ivory, ivory, "#dfd3f7", ink], .05, .4, .035);
    for (const [x, z, h, radius, tilt, start] of [
      [-.76, .44, .16, .083, .4, .03], [-1, .19, .19, .105, 1.1, .07],
      [-.96, -.12, .28, .077, -.68, .13], [-.55, -.28, .19, .098, .56, .185],
      [-.22, -.18, .24, .057, -.94, .245], [.07, -.39, .12, .048, .32, .295],
    ]) {
      const center: Point = [x, far + z, h];
      const angle = b.random() * 2;
      const rim = (i: number, scale: number): Point => {
        const u = Math.cos(i * Math.PI / 4 + angle) * radius * scale;
        const v = Math.sin(i * Math.PI / 4 + angle) * radius * scale;
        return [x + u, far + z + v * Math.cos(tilt), h + v * Math.sin(tilt) + (scale - 1) * .04];
      };
      for (let i = 0; i < 8; i++) {
        const a = rim(i, 1), c = rim(i + 1, 1), p = rim(i, .68), q = rim(i + 1, .68);
        const glint = i < 3 ? ivory : gold;
        b.tri(a, c, p, [glint, gold, ivory], start, .24, root, .19);
        b.tri(p, c, q, [ivory, glint, gold], start, .24, root, .19);
        b.tri(p, q, center, ["#813e22", gold, "#b5692a"], start, .24, root, .19);
      }
    }
  },

  // Izzet. A copper pressure valve vents, then discharges down a broken
  // channel. Branches bud only after the charge reaches their junction.
  UR(b) {
    const near = b.aspect / 2;
    const socket: Point = [.5, near - .14, .04];
    const spark: Point = [.74, near - .07, .23];
    const red = "#f03823", copper = "#ce541e", hot = "#ffe6a3", blue = "#247bff", ice = "#bbfcff";
    for (const [x, z, h, delay] of [[.61, -.26, .25, 0], [.9, .05, .24, .025], [.68, .18, .13, .06]]) {
      const rim: Point = [x, near + z, h];
      const inset: Point = [x - .065, near + z + .035, h + .01];
      b.tri(socket, rim, inset, ["#76122e", copper, hot], delay, .15, socket);
      b.tri(socket, inset, spark, [copper, red, hot], delay, .17, socket);
      b.ribbon([inset, rim, spark], [.014, .031, .006], [copper, hot, red], delay + .04, .12);
    }
    const gap = .1 * (b.seed - .5);
    const bolt: Point[] = [spark, [.89, near - .26, .3], [.77, near - .22, .32],
      [.96 + gap, -.08, .4], [.81, -.04, .29], [.9, -near - .14, .33],
      [.72, -near - .095, .27], [.77, -near - .47, .42]];
    b.ribbon(bolt, [.13, .056, .097, .044, .077, .04, .056, 0], blue, .08, .29, .025);
    b.ribbon(bolt.map(([x, z, h]): Point => [x, z, h + .013]),
      [.055, .027, .03, .019, .026, .014, .016, 0], ice, .08, .29, .025);
    b.ribbon([bolt[3], [1.11, -.11, .31], [1.04, -.17, .32], [1.13, -.31, .4]],
      [.047, .027, .018, 0], [hot, red, red, blue], .21, .14);
    b.ribbon([bolt[5], [.66, -near - .23, .29], [.65, -near - .32, .28], [.36, -near - .39, .22]],
      [.037, .03, .015, 0], [ice, blue, ice, blue], .29, .14);
    // A second, hotter discharge takes a new path back from the far end.
    const fork: Point = [.637, -near * .48, .355];
    b.ribbon([bolt[6], [.585, -near + .042, .38], [.71, -near + .014, .37], fork,
      [.568, .02, .31], [.645, -.017, .29], spark],
    [.016, .043, .022, .055, .028, .039, .01], [blue, ice, hot, ice, blue, ice, hot], .34, .209, .035);
    b.ribbon([bolt[6], [.938, -near - .28, .426], [.87, -near - .31, .44], [1.09, -near - .5, .515]],
      [.029, .037, .019, 0], [ice, hot, ice, blue], .34, .218, .042);
    for (let i = 0; i < 5; i++) {
      const s = i / 4, reach = .36 + .18 * b.random();
      b.ribbon([spark, [.82 - .36 * s, near + .23, .18], [.8 - .57 * s, near + reach, .05]],
        [.076, .027, 0], [hot, red, copper], .085 + i * .025, .26, .15);
    }
  },

  // Golgari. Shelves of fungus split a decaying root. Their outer lips
  // roll downward, showing a sliver of the darker gills underneath.
  BG(b) {
    const near = b.aspect / 2;
    const peat = "#271830", moss = "#619837", lime = "#d4ef75";
    const root: Point = [-.46, near - .015, .03];
    b.ribbon([root, [-.33, near + .15, .05], [-.08, near + .23, .04],
      [.23, near + .13, .06], [.51, near + .28, .04], [.69, near + .22, .02]],
    [.14, .23, .15, .11, .065, 0], [peat, "#644762", peat, moss, peat, lime], 0, .34);
    b.ribbon([root, [-.69, near - .05, .06], [-.75, near - .31, .09], [-.97, near - .49, .07]],
      [.13, .17, .054, 0], [peat, "#614064", moss, lime], 0, .29);
    for (const [x, z, r, h, start] of [[-.61, .02, .38, .21, .045], [-.73, -.23, .23, .32, .14],
      [-.24, .18, .25, .15, .18], [.17, .14, .16, .085, .265]]) {
      const stem: Point = [x, near + z, .04];
      const crown: Point = [x - .045, near + z + .035, h];
      b.ribbon([stem, crown], [.1, .055], [peat, moss], start, .13);
      let inner = crown, lip = crown, gill = crown;
      for (let i = 0; i <= 10; i++) {
        const theta = .51 + i * .286;
        const dx = r * Math.cos(theta), dz = r * Math.sin(theta);
        const length = .87 + b.random() * .15;
        const ridge: Point = [x + dx * .62, near + z + dz * .62, h + r * .16];
        const rim: Point = [x + dx * length, near + z + dz * length, h - r * .08];
        const under: Point = [rim[0], rim[1], rim[2] - r * .22];
        if (i) {
          const t = start + .07;
          b.tri(crown, inner, ridge, [peat, i % 3 ? "#375134" : moss, moss], t, .2, crown);
          b.tri(inner, lip, ridge, [moss, lime, moss], t, .2, crown);
          b.tri(ridge, lip, rim, [moss, lime, lime], t, .2, crown);
          b.tri(lip, gill, under, ["#965787", peat, peat], t, .2, crown);
          b.tri(lip, rim, under, ["#965787", peat, peat], t, .2, crown);
        }
        inner = ridge; lip = rim; gill = under;
      }
    }
  },

  // Boros. A single rising wing of fire. Each primary folds along
  // a raised gold ridge and splits into fine, flame-tipped barbs.
  WR(b) {
    const far = -b.aspect / 2;
    const start: Point = [.46, far + .1, .035];
    const scarlet = "#ea2818", white = "#fffbea", gold = "#ffb536";
    b.ribbon([start, [.58, far + .18, .09], [.73, far + .26, .11], [.76, far + .44, .17]],
      [.03, .13, .09, 0], [white, gold, scarlet, "#be2026"], 0, .3);
    for (const [i, [x, z, h]] of [[.61, -.57, .51], [.85, -.47, .44], [1.02, -.32, .36],
      [1.13, -.08, .31], [1.07, .13, .23], [.94, .29, .17]].entries()) {
      const t = i * .042;
      const foot: Point = [.49 + i * .018, far + .145 + .03 * i, .05];
      const tip: Point = [x, far + z, h + .04 * b.random()];
      const elbow: Point = [x * .54 + .245, far + z * .48 + .1, h * .61];
      const a: Point = [elbow[0] - .061, elbow[1] - .019, elbow[2] - .045];
      const c: Point = [elbow[0] + .054, elbow[1] + .051, elbow[2] - .037];
      b.tri(foot, a, elbow, [scarlet, gold, white], t, .29, foot);
      b.tri(foot, elbow, c, [scarlet, white, scarlet], t, .29, foot);
      b.tri(a, tip, elbow, [gold, white, white], t, .29, foot);
      b.tri(c, elbow, tip, [scarlet, gold, white], t, .29, foot);
      const barb: Point = [x - .08, far + z + .12, h * .82];
      b.leaf(a, barb, .048, white, scarlet, t + .11, .205);
      b.ribbon([foot, c, [x - .01, far + z + .07, h * .92], tip],
        [.06, .055, .033, 0], [scarlet, scarlet, gold, scarlet], t, .29);
    }
  },

  // Simic. A marine holdfast unfolds a pleated fin, then its growing
  // edge curls back into the current. The ribs share the web's hinges.
  UG(b) {
    const far = -b.aspect / 2;
    const root: Point = [-.51, far + .16, .03];
    const sea = "#1051b4", kelp = "#37d477", foam = "#abffe2";
    const spine: Point[] = [root, [-.63, far + .06, .14], [-.71, far - .13, .23],
      [-.63, far - .3, .32], [-.42, far - .39, .37], [-.21, far - .3, .31],
      [-.18, far - .17, .22], [-.28, far - .14, .19]];
    b.ribbon(spine, [.13, .093, .086, .064, .052, .036, .026, .008],
      [sea, kelp, sea, kelp, foam, kelp, sea, foam], 0, .45, .055);
    const tips: Point[] = [[-.72, far + .62, .09], [-.98, far + .43, .18],
      [-1.12, far + .15, .34], [-1.06, far - .21, .43], [-.89, far - .51, .47],
      [-.6, far - .65, .43], [-.29, far - .57, .31]];
    let old = root;
    for (const [i, tip] of tips.entries()) {
      const hinge = spine[Math.floor(i / 2)];
      const t = .024 + i * .042;
      const fold: Point = [hinge[0] * .3 + tip[0] * .7, hinge[1] * .3 + tip[1] * .7, tip[2] * .66];
      if (i) {
        const prior = spine[Math.floor((i - 1) / 2)];
        const valley: Point = [(old[0] + fold[0]) / 2, (old[1] + fold[1]) / 2, (old[2] + fold[2]) / 2 - .05];
        if (prior !== hinge) b.tri(prior, hinge, old, [sea, kelp, sea], t, .21, hinge);
        b.tri(hinge, old, valley, [kelp, "#24b6bd", sea], t, .21, hinge);
        b.tri(hinge, valley, fold, [kelp, sea, "#65eea2"], t, .21, hinge);
      }
      b.ribbon([hinge, fold, tip], [.046, .028, .003], [kelp, foam, sea], t, .24);
      old = fold;
    }
    b.jewel(spine[7], .038, foam, .335, .19, spine[5], .04);
  },
} satisfies Record<string, Motif>;
