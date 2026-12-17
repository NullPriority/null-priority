import { Vector3 } from "three";
import { Sculpt, brass, enamel, gold, joint, metal, shine, sides, tau, type Section, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const { sin, cos, PI } = Math;
const foam = shine("#96e5e2", .42);
const bronze = metal("#537877");
const nacre = shine("#b9c7eb", .14);

// The ribs converge on a bronze hinge. Both sides of the valve share the
// scalloped lip, with a darker, thicker backing underneath the nacre.
function valve(frame: Sculpt) {
  const lid = frame.branch("Fluted mother of pearl", [0, 16, -44]);
  const surface = (u: number, v: number, underside = false) => {
    const a = (u - .5) * 2.16;
    const rib = sin(PI * 11 * u) ** 2;
    const length = 2 + (55 + 4 * rib) * v;
    return new Vector3(
      .67 * length * sin(a),
      3 * v + (7 - 2 * rib) * sin(v * PI) * cos(a) + (underside ? 2.1 : 0),
      -length * cos(a)
    );
  };
  lid.grid(nacre, 88, 12, surface, (u,v) => .46 + .38*v + .25*sin(11*PI*u)**2, false, false);
  lid.grid(bronze, 88, 12, (u,v) => surface(u,v,true), undefined, false, false);
  for (let i = 0; i <= 11; i++) {
    const spine = Array.from({length: 8}, (_,j) => surface(i/11,j/7).toArray() as V);
    lid.line(i % 2 ? brass : gold, spine, i === 0 || i === 11 ? 1.55 : .62);
    if (i === 7) continue;
    const tip = surface((i+.5)/11, .86);
    if (i < 11) lid.oval(foam, tip.toArray() as V, [1.5,1.7,1.5]);
  }
  lid.line(gold, Array.from({length: 67}, (_,i) => {
    const tip = surface(i/66, 1);
    tip.y += 1;
    return tip.toArray() as V;
  }), 1.35);
  frame.line(brass, [[-12,16,-44],[12,16,-44]], 4);
  for (const s of sides) {
    frame.oval(gold, [11*s,16,-44],[2,4.7,4.7]);
    frame.line(bronze, [[11*s,16,-44],[19*s,8,-39],[21*s,2,-32]], 3.3);
  }
  return lid.close();
}

// Two hemispheres of one sphere. The curved terminator comes from the
// turning stone itself and remains correct in a pitched view.
function pearl(frame: Sculpt) {
  const globe = frame.branch("Moonstone");
  for (const s of sides) {
    globe.grid(s > 0 ? shine("#c2f6ff", .48) : metal("#344575"), 48, 16, (u,v) => {
      const r = 18*cos(v*PI/2);
      return new Vector3(r*cos(u*tau), s*18*sin(v*PI/2), r*sin(u*tau));
    }, (u,v) => .87 + .11*sin(19*v+2*cos(tau*u))*sin(PI*v), true, false, false);
  }
  return globe.close();
}

export function enrich(set: LivingSet): void {
  const frame = new Sculpt(joint(set.root, "Spring tide"), enamel(), "small");
  const lid = valve(frame);
  const moon = pearl(frame);
  const pools = [
    [0,0,34,49], [-9,-155,25,34], [12,106,23,37],
    [6,-245,20,27], [-7,222,28,44]
  ].map(([x,z,w,d], index) => {
    const rim = (a: number) => 1 + .047*sin(5*a+index) + .038*cos(8*a);
    const at = (a: number, r: number, y: number): V =>
      [x+w*r*rim(a)*cos(a), y, z+d*r*rim(a)*sin(a)];
    // Match the wetted perimeter to the straight inner slope. The narrow
    // submerged skirt hides the seam even at the trough of a ripple.
    const shore = (height: number) => .47 + .028*(height-3);
    frame.grid("#385470", 64, 8, (u,v) => {
      const r = [1.05,1,.97,.96,.91,.86,shore(14),shore(3),0][Math.round(v*8)];
      return new Vector3(...at(tau*u,r, [0,3,7,13,16,16,14,3,2][Math.round(v*8)]));
    }, (u,v) => .72+.35*sin(v*PI)+.09*sin(13*tau*u), true, false);
    const contour = (r: number,y: number) =>
      Array.from({length: 49}, (_,i) => at(i*tau/48,r,y));
    frame.line(bronze, contour(.93,15), 1.75);
    frame.line(gold, contour(.87,16), .64);
    for (let j=0;j<13;j++) {
      const a = j*2.4+index;
      frame.oval(j%3 ? "#436677" : "#547f87", at(a,.99,3), [3,3+2*cos(a*4),5]);
      if (j%3 === 0) frame.oval(foam,at(a,.92,17),[1.35,1.6,1.35]);
    }

    const water = frame.branch("Flood line", [x,0,z]);
    const local = (a: number, r: number, y: number): V =>
      [w*r*rim(a)*cos(a),y,d*r*rim(a)*sin(a)];
    water.grid(shine("#258eae",.24),64,24,(u,v) => {
      const a = u*tau;
      return new Vector3(...local(a,1.025*v,.23*sin(24*v)*cos(3*a)*sin(PI*v)));
    }, (u,v) => .44+.7*v+.14*sin(v*24+sin(4*tau*u))*v,true,false,false);
    // Broken lace of foam along the advancing edge.
    for (let i=0;i<7;i++) {
      const a = i*tau/7 + index;
      const arc = Array.from({length: 10}, (_,j) =>
        local(a+j*(.05+.022*sin(i*4)),.949+.014*cos(j),.13));
      water.sweep(foam,arc.map((point,j): Section =>[...point,.08+.54*sin(PI*j/9)]),1,6,[0,1,0],2);
    }
    water.close();

    // Capillary ripples expand independently of the tide. Each crest
    // flattens into the surface before the next one forms.
    const wakes = [0,.5].map(offset => {
      const wake = frame.branch("Reflected moon", [x,0,z]);
      for (let i=0;i<5;i++) {
        const a = i*tau/5+index+offset;
        wake.sweep(i%2 ? foam : nacre,Array.from({length: 10},(_,j): Section =>
          [...local(a+j*.093,1,0),.08+.58*sin(PI*j/9)]),1,6,[0,1,0],2);
      }
      return wake.close();
    });
    const bloom = frame.branch("Floating pearlwort",[x,0,z]);
    if (index) {
      for (let i=0;i<7;i++) {
        const a = i*tau/7;
        bloom.oval(i%2 ? nacre : "#8599bd",[4*cos(a),.65,4*sin(a)],[4.4,1.6,2],[0,-a,0]);
      }
      bloom.oval(gold,[0,2,0],[4,1.6,4]);
      bloom.oval(foam,[0,3,0],[2.7,3,2.7]);
    }
    bloom.close();
    return (phase: number, cue: number) => {
      const lag = phase-.49-Math.abs(z)*.008;
      const height = 9.4+4.1*cos(lag)+.45*cue;
      const extent = shore(height);
      water.bone.position.y = height;
      water.bone.scale.set(extent,1,extent);
      bloom.bone.position.y = height+.16*sin(4*lag);
      bloom.bone.rotation.set(.06*sin(3*lag),.34*sin(lag),.09*cos(4*lag));
      wakes.forEach((wake,i) => {
        const cycle = lag/PI + i*.5;
        const t = cycle-Math.floor(cycle);
        const radius = extent*(.35+.55*t);
        const lift = sin(PI*t)**2;
        wake.position.y = height-.42+.76*lift;
        wake.scale.set(radius,lift+.001,radius);
      });
    };
  });

  // A sliding pearl cage follows the flood. The prongs sit in fixed sockets.
  const cage = frame.branch("Pearl cradle");
  for (const s of sides) {
    frame.oval(bronze,[s*25,10,0],[4,10,5]);
    frame.oval(gold,[s*25,18,0],[4,1,5]);
    cage.line(brass,[[s*25,-20,0],[s*25,-8,0],[s*22,0,0],[s*19,6,0]],2.1);
    cage.oval(gold,[s*19,6,0],[2.7,3,3]);
    for (const t of sides) {
      cage.line(bronze,[[s*24,-7,0],[s*16,-11,t*9],[s*7,-13,t*13]],2.4);
      cage.oval(foam,[s*7,-13,t*13],[2,2,2]);
    }
  }
  cage.close();
  // Mussel beds bridge the gaps between the rock hollows.
  for (const [x,z] of [[23,-119],[-14,-202],[-20,58],[20,167],[-17,280],[18,-282]]) {
    for (let i=0;i<12;i++) {
      const dx = 11*cos(i*2.4), dz = 15*sin(i*2.4);
      frame.oval(i%2 ? "#355569" : "#417975",[x+dx,2,z+dz],[5,3+i%4,7],[0,i,0]);
      if (i%3 === 0) frame.oval(nacre,[x+dx,6,z+dz],[1.7,2,1.7]);
    }
    for (let i=0;i<5;i++) {
      const a = i*tau/5+z;
      frame.sweep("#df906d",[[x,5,z,4],[x+5*cos(a),6,z+5*sin(a),2.8],
        [x+13*cos(a),4,z+13*sin(a),.4]],1,8,[0,1,0]);
    }
  }
  frame.close();
  frame.bone.traverse(node => { node.castShadow = false; });
  set.ambient = true;
  set.pose = (_time,kind,p,story=0) => {
    const phase = tau*(story-3)/9;
    const cue = kind === "rest" ? 0 : sin(PI*p)**2;
    const flood = .5+.5*cos(phase);
    lid.rotation.x = .28+.7*flood+.11*cue;
    moon.rotation.z = phase;
    cage.bone.position.y = moon.position.y = 25.5+11*flood+cue;
    for (const advance of pools) advance(phase,cue);
  };
}
