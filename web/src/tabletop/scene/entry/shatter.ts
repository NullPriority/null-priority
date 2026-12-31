import type { EntryMesh, Motif, Point } from "./mesh.ts";

const basalt = "#291d23", rind = "#754136", lava = "#fc4514", core = "#ffdf84";

// Split the surface first. A hot center runs inside the chipped dark lip.
function fissure(b: EntryMesh, path: Point[], start: number, span: number, width: number) {
  const taper = path.map((_, i) => width * (1 - i / (path.length - .83)));
  b.ribbon(path, taper, basalt, start, span, 0);
  b.ribbon(path.map(([x,z,h]) => [x,z,h+.009]), taper.map(w => w*.51),
    [core, "#ff9a26", lava, "#d53a10"], start+.006, span, 0);
}

// Each piece retains a hinge in the table. The broken lip tips up, exposing
// incandescent rock under an irregular, cooler crust. No detached pillars.
function wedge(b: EntryMesh, hinge: Point, lip: Point, end: Point, start: number) {
  const span = .185 + b.random()*.09;
  const [x,z,h] = lip;
  const shoulder: Point = [x*.65 + end[0]*.35 + .05, z*.65 + end[1]*.35, h*(.56+.23*b.random())];
  const cap: Point[] = [hinge, lip, shoulder, end];
  const feet: Point[] = cap.map(([px,pz],i) =>
    [px-(i===1 ? .053 : .012), pz+.018, .008]);
  const crust = b.random() < .5 ? "#b57651" : "#995144";
  // Hinge stays low even as the far edge briefly overshoots.
  function corner(i: number, top: boolean, color: string) {
    b.vertex(top ? cap[i] : feet[i], color, start, span, hinge,
      top && (i===1 || i===2) ? h*.25 : .003);
  }
  corner(0,true,basalt); corner(1,true,crust); corner(2,true,rind);
  corner(2,true,rind); corner(3,true,"#453038"); corner(0,true,basalt);
  for (let i=0;i<4;i++) {
    const j=(i+1)%4;
    const lit=i===0 || i===1;
    const seam=lit ? lava : "#962e14";
    corner(i,false,seam); corner(j,false,seam); corner(i,true,lit ? "#ff9f39" : rind);
    corner(i,true,lit ? "#ff9f39" : rind); corner(j,false,seam); corner(j,true,lit ? core : basalt);
  }
  // A few thin splinters come off the exposed edge. They travel farther
  // than the heavier block and land flat beyond the split.
  const count = h > .2 ? 3 : 1;
  for (let i=0;i<count;i++) {
    const scale=.022+.037*b.random();
    const px=Math.min(1.105,x+.05+.245*b.random());
    const pz=z+(b.random()-.5)*.42;
    const origin: Point = [x-.025,z,h*.74];
    b.tri([px-scale,pz+.015,.012],[px+scale*.7,pz-scale,.019],[px+.01,pz+scale,.038],
      [basalt,crust,i ? lava : core],start+.084+.044*b.random(),.29+.14*b.random(),
      origin,.128+.164*b.random());
  }
}

export const shatter = {
  shatter(b) {
    const e=b.aspect*.5;
    const heel: Point=[.49,e*.34,.013];
    const split: Point=[.687+.033*b.random(),e*.34-.096,.018];
    const bend: Point=[.766,-e*.24,.014];
    const fork: Point=[.955,-e*.39,.015];
    // One shear runs obliquely away from the leading edge. Shorter cracks
    // follow the local breaks, leaving open ground between the two banks.
    fissure(b,[heel,split,[.668,.023,.022],bend,fork,[.896,-e*.82,.013],[1.09,-e-.29,.01]],0,.172,.138);
    fissure(b,[split,[.89,e*.37,.014],[.988,e*.27,.016],[1.146,e*.51,.01]],.027,.136,.092);
    fissure(b,[bend,[.618,-e*.36,.022],[.627,-e*.67,.013],[.515,-e-.165,.011]],.066,.136,.073);
    fissure(b,[fork,[1.046,-e*.28,.016],[1.162,-e*.49,.01]],.105,.102,.056);
    // Opposite banks lift by different amounts. The first large slab
    // heaves straight off the contact while the last smaller one tumbles.
    wedge(b,heel,[.635,e*.26,.245],[.534,-e*.145,.048],0);
    wedge(b,split,[.933,e*.21,.346+.07*b.random()],[.794,-e*.17,.074],.03);
    wedge(b,[.525,e*.39,.021],[.77,e*.565,.132],[.887,e*.392,.043],.049);
    wedge(b,bend,[.69,-e*.61,.188],[.546,-e*.45,.032],.071);
    wedge(b,[.854,-e*.248,.017],[1.036,-e*.51,.211],[.96,-e*.106,.025],.098);
    wedge(b,[.834,-e*.514,.022],[.876,-e*.85,.115],[.725,-e*.71,.028],.128);
  },
} satisfies Record<string, Motif>;
