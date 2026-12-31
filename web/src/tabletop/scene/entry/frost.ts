import type { EntryMesh, Motif, Point } from "./mesh.ts";

const frostWhite = "#f7ffff", glint = "#c9f8ff", sky = "#77ddff", lake = "#298cdd";
const glass = "#4070c1", cobalt = "#163f8e", shadow = "#152764";

// The angular fracture caps, internal reflections and chipped edges
// share the same pivot and clock as the solid they belong to.
function shard(b: EntryMesh, base: Point, peak: Point, width: number, start: number, span: number) {
  const reach = .914 + b.random()*.15;
  const dx = (peak[0] - base[0])*reach, dz = (peak[1] - base[1])*reach, dh = (peak[2] - base[2])*reach;
  const depth = dz - .51*dh;
  const scale = width / Math.hypot(dx, depth);
  const offset = (along: number, across: number, rise: number): Point => [
    base[0] + dx*along - depth*scale*across,
    base[1] + dz*along + dx*scale*across,
    base[2] + dh*along + width*rise,
  ];
  const tilt = b.random()*.34 - .214;
  const cut = .60 + .23*b.random();
  const root = offset(.02, .35, .01), foot = offset(.08, -.32, .025);
  const outer = offset(.37, -.53, .06), edge = offset(.21, .53, .04);
  const corner = offset(.81 + tilt*.38, -.37, .02), rim = offset(cut, .39, .08);
  const tip = offset(1, tilt, 0), nick = offset(.927, tilt+.16, .035);
  const crown = offset(cut-.055, tilt-.06, .36);
  const spine = offset(.32, tilt+.08, .29);
  const light = offset(.53, -.26, .15);
  const lift = .028 + .038*b.random();
  const facet = (a: Point, c: Point, d: Point, colors: readonly [string,string,string]) =>
    b.tri(a,c,d,colors,start,span,base,lift);

  // Uneven chisel cut. The face towards the sky catches a pale reflection;
  // a darker, split triangular inclusion gives the clear side some depth.
  facet(foot, root, spine, [shadow, cobalt, lake]);
  facet(foot, spine, outer, [glass, sky, cobalt]);
  facet(root, edge, spine, [shadow, glass, lake]);
  facet(edge, rim, spine, [cobalt, glint, glass]);
  facet(spine, rim, crown, [sky, lake, frostWhite]);
  facet(outer, spine, light, [lake, cobalt, glass]);
  facet(outer, light, corner, [glint, sky, frostWhite]);
  facet(spine, crown, light, [shadow, sky, cobalt]);
  facet(light, crown, corner, [glass, frostWhite, lake]);
  facet(corner, crown, tip, [sky, glint, frostWhite]);
  facet(crown, rim, nick, [lake, glint, sky]);
  facet(crown, nick, tip, [glint, frostWhite, frostWhite]);
  facet(offset(.21, .49, .05), rim, offset(cut-.06, .309, .135), [lake, frostWhite, glint]);
  facet(outer, offset(.58, -.47, .058), offset(.44, -.432, .1), [sky, frostWhite, frostWhite]);
}

// Each pocket of crushed ice has a separate impulse, with the small
// flakes thrown farther and higher than the opaque fragments at its foot.
function spall(b: EntryMesh, from: Point, extent: Point, count: number, start: number) {
  const [dx,dz,h] = extent;
  for (let i = 0; i < count; i++) {
    const reach = .1 + b.random()*.88;
    const s = b.random() - .5;
    const x = from[0]+dx*reach-dz*s*.64, z = from[1]+dz*reach+dx*s*.64;
    const floor = b.aspect*.5;
    const clear = Math.abs(x) > .54 || Math.abs(from[1]) < floor ? z : from[1] >= floor
      ? Math.max(z, floor + .05 + h*reach*.51) : Math.min(z, -floor-.034);
    const lump: Point = [x, clear, h*reach+.03];
    const size = (.046 + b.random()*.038) * (1-.74*reach);
    const chip = (x: number, z: number, y: number): Point =>
      [lump[0]+x*size, lump[1]+z*size, lump[2]+y*size];
    const a = chip(-1,.06,.14), c = chip(.34,-.69,.25), d = chip(.83,.56,.12);
    const top = chip(-.12,.04,1.05), tip = chip(-.55,-.83,.42);
    const time = start + reach*.1, span = .15 + reach*.12, lift = reach*.16;
    b.tri(a,c,d,[glass,sky,lake],time,span,from,lift);
    b.tri(a,tip,top,[sky,glint,frostWhite],time,span,from,lift);
    b.tri(tip,c,top,[glint,frostWhite,sky],time,span,from,lift);
    b.tri(c,d,top,[lake,glass,glint],time,span,from,lift);
    b.tri(d,a,top,[sky,glint,frostWhite],time,span,from,lift);
    if (i % 2) continue;
    const flight = .84 + b.random()*.28;
    const spray: Point = [from[0]+dx*flight-dz*s*.82, from[1]+dz*flight+dx*s*.82, h+.039+b.random()*.131];
    const r = .009 + b.random()*.012;
    b.tri([spray[0]-r,spray[1],spray[2]], [spray[0]+r,spray[1],spray[2]-.012],
      [spray[0]+dx*.051,spray[1]+dz*.04,spray[2]+.027], [sky,glint,frostWhite],time,.269,from,.179);
  }
}

export const frost = {
  frost(b) {
    const d = b.aspect / 2;
    const impact: Point = [.109, -d+.019, .024];
    // A deep fan with gaps between its peaks. The tallest shard comes
    // through the first bench, then short wedges heave up in front.
    shard(b, impact, [-.659, -d-.245, .206], .164, .029, .258);
    shard(b, [.173,-d,.012], [.856,-d-.165,.192], .201, .06, .245);
    shard(b, [.02,-d,.018], [-.349,-d-.371,.369], .211, .082, .278);
    shard(b, [.237,-d,.024], [.615,-d-.361,.432], .228, .047, .293);
    shard(b, impact, [.043,-d-.419,.536], .272, 0, .352);
    shard(b, [.15,-d-.025,.022], [.32,-d-.238,.281], .181, .101, .247);
    shard(b, [-.071,-d,.028], [-.473,-d-.134,.083], .127, .14, .18);
    spall(b, [.059,-d-.038,.027], [-.105,-.477,.288], 11, .061);
    spall(b, [.238,-d-.01,.017], [.646,-.237,.109], 9, .083);
    spall(b, [-.138,-d-.03,.025], [-.528,-.167,.198], 8, .13);

    // Secondary fracture bursts out of the near-left corner. Shallow
    // wedges skim the surface, keeping the front of the card readable.
    const near: Point = [-.382,d+.012,.018];
    shard(b, near, [-.924,d+.095,.247], .183, .031, .269);
    shard(b, near, [-.798,d+.429,.18], .193, .052, .298);
    shard(b, [-.263,d,.025], [-.354,d+.461,.128], .188, .086, .217);
    shard(b, near, [-.036,d+.29,.125], .177, .111, .184);
    shard(b, near, [-.586,d+.24,.076], .156, .126, .243);
    spall(b, near, [-.505,.39,.162], 12, .144);
    spall(b, [-.242,d+.035,.014], [.507,.26,.135], 9, .135);

    const fault: Point = [.482,d*.254,.027];
    shard(b, fault, [.908,-d*.145,.24], .156, .094, .221);
    shard(b, fault, [.817,d*.439,.168], .115, .162, .227);
    spall(b, fault, [.476,.195,.233], 7, .111);
  },
} satisfies Record<string, Motif>;
