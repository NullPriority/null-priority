import type { EntryMesh, Motif, Point } from "./mesh.ts";

const move = ([x, z, h]: Point, dx: number, dz: number, dh: number): Point => [x + dx, z + dz, h + dh];

// Interpolate through each knuckle so forks and shoots can attach to
// exact points on the bark, even on the short edge of a landscape card.
function curve(nodes: Point[]): Point[] {
  const path: Point[] = [];
  for (let i = 0; i < nodes.length - 1; i++) {
    const a = nodes[i - 1] ?? nodes[i], b = nodes[i], c = nodes[i + 1], d = nodes[i + 2] ?? c;
    for (let j = 0; j < 3; j++) {
      const t = j / 3;
      const axis = (k: number) => b[k] + t * .5 * (c[k] - a[k] + t *
        (2*a[k] - 5*b[k] + 4*c[k] - d[k] + t * (3*(b[k] - c[k]) + d[k] - a[k])));
      path.push([axis(0), axis(1), axis(2)]);
    }
  }
  return [...path, nodes[nodes.length - 1]];
}

// Four sloping facets share a crooked ridge. Each cross-section grows
// out of the collar, so the bark stays joined while the branch extends.
function bough(b: EntryMesh, nodes: Point[], girth: number, start: number, span: number) {
  const path = curve(nodes);
  const n = path.length - 1;
  const rings = path.map((p, i) => {
    const a = path[Math.max(0, i-1)], c = path[Math.min(n, i+1)];
    const angle = Math.atan2(c[1]-a[1], c[0]-a[0]) + Math.PI/2;
    const t = i / n;
    const w = girth * (1 - .956*t) * (.94 + .09*Math.cos(1.6*i) + .08*b.random());
    const twist = .11*Math.sin(9*t);
    const at = (offset: number, height: number): Point => {
      const [x, z, h] = move(p, Math.cos(angle)*offset*w, Math.sin(angle)*offset*w, height*w);
      // Sink the collar under the print before the first ridge emerges.
      const rise = Math.min(1, Math.max(0, (Math.abs(x)-.477)/.083));
      return i < 4 && start === 0 ? [x, z, .009 + (h-.009)*rise] : [x, z, h];
    };
    return { t, bark: [at(-.5, 0), at(twist-.23, .16), at(twist, .26), at(twist+.17, .21), at(.5, 0)],
      ivy: at(.32*Math.sin(14*t), .31) };
  });
  const tones = ["#42232b", "#955331", "#f6c36d", "#ae6934", "#50291e"];
  function vertex(i: number, side: number) {
    const { t, bark } = rings[i];
    const color = side === 2 && i % 5 === 3 ? "#bc722f" : tones[side];
    b.vertex(bark[side], color, start + span*.64*t, span*.36, nodes[0], .024*t);
  }
  for (let i = 1; i <= n; i++) for (let j = 0; j < 4; j++) {
    vertex(i-1, j); vertex(i-1, j+1); vertex(i, j+1);
    vertex(i-1, j); vertex(i, j+1); vertex(i, j);
  }
  b.ribbon(rings.map(r => r.ivy), rings.map(r => .009 + girth*.18*(1-r.t)),
    rings.map((_, i) => i%4 === 0 ? "#b6dd4b" : "#4d9424"), start+.008, span, .022);
}

function blossom(b: EntryMesh, node: Point, angle: number, start: number) {
  for (let i = 0; i < 5; i++) {
    const a = angle + 1.257 * i;
    const size = .078 + .031 * b.random();
    b.leaf(node, move(node, Math.cos(a) * size, Math.sin(a) * size, .016 + b.random() * .042),
      .068, "#ffab53", "#fff9cc", start + i * .007, .145, .018);
  }
  b.jewel(move(node, 0, 0, .039), .028, "#ffe55d", start + .026, .15, node, .021);
}

function sprout(b: EntryMesh, base: Point, direction: number, size: number, start: number, leafScale = 1, flower = false) {
  const turn = b.random() > .5 ? 1 : -1;
  const angle = direction + .26 * (b.random() - .5);
  const reach = (root: Point, a: number, distance: number, lift: number) =>
    move(root, Math.cos(a) * distance * size, Math.sin(a) * distance * size, lift * size);
  const joint = reach(base, angle, .46, .31);
  const bud = reach(joint, angle + turn * .56, .42, .21);
  b.ribbon([base, joint, bud], [.027, .017, .008], ["#284522", "#739328", "#d0e360"], start, .108, .026);
  const tips = [reach(joint, angle - turn * .91, .89 * leafScale, .15),
    reach(bud, angle + turn * 1.57, .73 * leafScale, .37), reach(bud, angle + turn * .14, 1.02 * leafScale, .18)];
  tips.forEach(([x,z,h], i) => {
    // Fold the widest outside blades upward at the edge of the spray.
    const curl = Math.max(0, Math.abs(x) - 1.146);
    const tip: Point = [x - Math.sign(x)*curl, z, h + curl];
    const node = i ? bud : joint;
    const born = start + (i === 0 ? .034 : .065);
    const young = i === 2;
    const width = size * leafScale * (young ? .58 : .69);
    b.leaf(node, tip, width, young ? "#17954b" : "#087d4c",
      young ? "#c9ef58" : i ? "#36eb88" : "#78e957", born, .156, .023);
    // Share the blade's origin and timing so its vein unfolds with it.
    const dx = tip[0] - node[0], dz = tip[1] - node[1];
    const ridge = move(node, dx * .49, dz * .49, width * .21 + (tip[2] - node[2]) * .49 + .005);
    const edge = move(ridge, -.04 * dz, .04 * dx, 0);
    const color = young ? "#fcff9d" : "#baeb78";
    b.tri(node, ridge, edge, color, born, .156, node, .023);
    b.tri(edge, ridge, tip, color, born, .156, node, .023);
  });
  if (flower) blossom(b, bud, angle, start + .098);
  else b.jewel(bud, size * .092, "#bdde59", start + .076, .14, joint, .023);
}

export const wood = {
  G(b) {
    const d = b.aspect / 2, side = b.seed < .5 ? -1 : 1;
    const branch = (x: number, z: number, h: number): Point => [side * x, z, h];
    const bend = (b.random() - .5) * .085;
    // One rising gesture. The thick buttress bursts from a narrow patch
    // of exposed soil, bites into the table, then kinks up into the light.
    const collar = branch(.49, .56*d, .014);
    const elbow = branch(.818 + bend, .39*d, .094);
    const shoulder = branch(.714, -.23*d, .278);
    const crown = branch(.801, -d-.011, .249);
    bough(b, [collar, branch(.66, .63*d, .052), elbow,
      branch(.825, .09*d, .213), shoulder, branch(.683, -.64*d, .207),
      crown, branch(.956, -d-.183, .336)], .324, 0, .225);

    // A low split at impact braces the trunk. The upper split runs into
    // a single broad spray of new leaves, leaving the other bank open.
    const heel = branch(.847, .84*d, .072);
    bough(b, [collar, branch(.679, .72*d, .095), heel, branch(1.043, .79*d, .033)], .173, 0, .097);
    const tip = branch(.985, -.077, .314);
    bough(b, [elbow, branch(.98, .29*d, .198), branch(1.064, .072, .258), tip], .159, .092, .124);
    sprout(b, heel, side > 0 ? 1.28 : 1.86, .215, .028, 1.41);
    sprout(b, tip, -1.57 - side*.27, .174, .128, 1.48, b.random() > .49);

    // The crown divides and folds back across the far lip. A small curled
    // shoot follows the grain here rather than starting another root.
    const twig = branch(.444, -d-.235, .246);
    bough(b, [crown, branch(.672, -d-.181, .258), twig, branch(.316, -d-.193, .186),
      branch(.283, -d-.109, .167), branch(.345, -d-.099, .18)], .119, .186, .146);
    sprout(b, twig, -1.57 - side*.93, .235, .206, 1.36);
    sprout(b, crown, -1.57 + side*.33, .217, .219);
  },
} satisfies Record<string, Motif>;
