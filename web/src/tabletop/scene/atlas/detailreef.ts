import { Group, Mesh, Vector3 } from "three";
import { Sculpt, enamel, satin, shine, sides, tau } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const { sin, cos, PI } = Math;

export function enrich(set: LivingSet): void {
  const reef = new Sculpt(new Group(), enamel(), "small");
  set.root.add(reef.bone);
  outcrops(reef);
  const glide = eagleRay(reef);
  const school = [0,1,2].map(i => butterfly(reef,i));
  const bed = reef.branch("pearl shelf");

  bed.bone.position.set(-2, 21, 105);
  bed.bone.rotation.y = 0.08;

  // The shell beds into the submerged shelf. Both valves taper to the
  // same ligament at the origin, with flutes radiating from that pivot.
  bed.loft("#424360", [
    [-23, 19, 21, 22], [-14, 22, 20, 22], [-10, 16, 15, 22], [-9, 0, 0, 22],
  ]);
  bed.oval("#773f56", [0, -1, 1], [8, 3, 4]);
  const lid = bed.branch("scallop upper valve");
  for (const side of [-1, 1]) {
    const valve = side > 0 ? lid : bed;
    const surface = (u: number, v: number, inner: boolean) => {
      const angle = (u - 0.5) * 2.12;
      const rib = cos(12 * tau * u);
      const length = v * (43 - 13 * angle ** 2 + 1.15 * rib);
      const dome = sin(PI * v) * cos(1.48 * angle);
      return [
        length * sin(angle),
        side * (0.5 + (inner ? 0 : 1.5) + dome * (10 + 1.35 * rib)),
        length * cos(angle),
      ] as [number, number, number];
    };
    for (const inner of [false, true]) {
      const pigment = inner ? satin("#f1bfa9") : satin("#b75156");
      valve.grid(pigment, 72, 12,
        (u, v) => new Vector3(...surface(u, v, inner)),
        (u, v) => inner ? 0.75 + v * 0.3 : 0.78 + 0.25 * cos(12 * tau * u) + v * 0.22,
        false, false);
    }
    const lip = Array.from({ length: 73 }, (_, i) => surface(i / 72, 1, true));
    for (const u of [0, 1]) {
      for (let i = 1; i <= 12; i++) {
        const point = surface(u, 1 - i / 12, true);
        if (u) lip.push(point);
        else lip.unshift(point);
      }
    }
    for (const p of lip) p[1] += side * 0.75;
    valve.line("#ffd39d", lip, 1.08, 1, 6, 1);
  }
  bed.oval("#95607a", [0, -8, 23], [11, 4, 10]);
  bed.oval(shine("#8bdcd9", 0.32), [0, 1, 23], [7.6, 7.6, 7.6]);
  bed.oval(shine("#fff6dc"), [-2.3, 7.9, 21], [1.8, 0.85, 1.6]);
  const hinge = lid.close();
  const bubbles = [1.8, 1.15, 1.45].map((r, i) => {
    const bubble = bed.branch("exhaled air");
    bubble.oval(satin("#579dac"), [0, 0, 0], [r, r, r], undefined, 8, 6);
    bubble.oval(shine("#c5fffb"), [-0.33*r, 0.8*r, 0], [0.44*r, 0.27*r, 0.38*r]);
    bubble.bone.scale.setScalar(0);
    return { bone: bubble.close(), delay: i * 0.37 };
  });
  bed.close("pearl bed");
  reef.close("coralline limestone").traverse(node => { node.castShadow = false; });
  const pose = set.pose;
  set.ambient = true;
  set.pose = (time, kind, p, story = 0, turn) => {
    pose(time, kind, p, story, turn);
    const age = (story + 1.5) % 9;
    const touch = kind === "touch" ? sin(PI * p) ** 2 : 0;
    glide(story);
    for (const swim of school) swim(story, touch);
    const open = sin(PI * age / 9) ** 2;
    hinge.rotation.x = -0.08 - 1.13 * (1 - (1 - open) ** 3) * (1 - 0.23 * touch);
    for (const { bone, delay } of bubbles) {
      const t = Math.max(0, Math.min(1, (age - 2.8 - delay) / 3.2));
      bone.position.set(9 + 5 * sin(t * tau + delay * 5), 1 + 38 * t, 32 + 12 * t);
      bone.scale.setScalar(sin(PI * t) ** 0.7);
    }
  };
  hinge.rotation.x = -0.733;
}


// Exposed reef heads taper back into the table between colonies.
function outcrops(m: Sculpt) {
  const sites = [[-16,-264,1],[22,-194,.75],[-23,-85,.87],[13,16,1.15],
    [-19,77,.77],[21,154,.8],[-21,245,.76],[14,277,.95]];
  sites.forEach(([x,z,k],i)=>{
    const sign = Math.sign(x);
    for(let j=0;j<8;j++){
      const a=j*2.4+i, r=j===0?0:Math.sqrt(j)*8;
      const w=k*19/(1+j*.43);
      const cx=x*.77+r*cos(a)*.77, cz=z+1.42*r*sin(a);
      m.oval(j%2?"#28545f":"#346b72",[cx,-.8,cz],[w,w*.6,w*1.33],[0,a,.1],12,7);
    }
    // Ruffled foliose corals grow outward in overlapping tiers.
    for(let j=0;j<4;j++){
      const a=j*2.61+i;
      const r=(14-j*1.35)*k, cx=x*.36+7*cos(a), cz=z+10*sin(a);
      m.loft(i%3?"#bc605a":"#ac6490",[
        [-1,2,2],[.6,r*.85,r],[1.4,r*.9,r*1.05],[2,r*.85,r],[.8,.1,.1],
      ],(p,b,v)=>{
        const edge=1+.137*cos(5*b+a)+.07*sin(9*b);
        const extent=Math.hypot(p.x,p.z)/r;
        p.set(cx+p.x*edge,5+j*3*k+p.y+extent*(1.6*sin(5*b+a)+2+v),cz+p.z*edge);
      },(u,v)=>.51+.21*sin(13*tau*u)+1.02*sin(PI*v)**6,32,1);
      m.line("#605069",[[cx,0,cz],[cx,6+j*3*k,cz]],2.4);
    }
    if(i%2){
      // Vase sponges have rolled rims and recessed throats.
      for(let j=0;j<5;j++){
        const a=j*2.4, h=(15+6*sin(i+j*5))*k;
        m.loft("#eda04e",[[0,2,2],[h*.55,2.9,3],[h,4,4],[h+.6,3,3],[h*.54,1,1]],
          (p,b,v)=>{p.x+=x+cos(a)*(5+4*v);p.z+=z+14+sin(a)*(6+5*v);p.y+=v*sin(3*b);},
          (_,v)=>v>.8?.12:.46+v,12,1);
      }
    } else {
      for(let j=-3;j<=3;j++){
        const dx=sign*(j*2.3-3), dz=j*5.8;
        const h=k*(22+6*sin(i+j*4));
        const paint=i%4?"#f67964":"#d54e62";
        m.sweep(paint,[[x,1,z,3],[x+dx*.6,h*.56,z+dz*.62,2],
          [x+dx,h*.72,z+dz,1.65],[x+dx,h,z+dz+2,.6]],1,7,[1,0,0],2);
        for(const s of sides){
          const tx=x+dx+s*4;
          m.sweep(paint,[[x+dx,h*.72,z+dz,1.55],[tx,h*.8,z+dz+s*2,1.2],
            [tx,h+2,z+dz+s*3,.7]],1,7,[0,0,1],2);
          m.gem("#ffba97",[tx,h+2,z+dz+s*3],[.85,1.36,.85]);
        }
      }
    }
  });
}

// A travelling flex runs from the leading edge out to each wingtip.
// Two spatial sine components let the entire patterned skin share one wave.
function eagleRay(m:Sculpt) {
  const ray=m.branch("spotted eagle ray");
  const blue=satin("#32678b");
  ray.sweep(blue,[[0,0,-40,.12],[0,0,-18,.76],[0,0,-8,3,2],
    [0,0,3,7,4],[0,0,10,5,3],[0,-.5,15,4,1.5],[0,-1,16,0]],1,16,[0,1,0],4);
  for(const s of sides){
    const skin=(u:number,v:number)=>{
      const a=u*tau;
      return new Vector3(s*(3+25*v),sin(a)*(3.4-3*v),
        cos(a)*(12-11.7*v)-8*v+2*sin(PI*v));
    };
    ray.grid(blue,24,18,skin,(u,v)=>.73+.48*sin(u*tau)+.53*v);
    for(let i=0;i<17;i++){
      const p=skin(.105+.297*((i*.618)%1),.04+i*.049);
      ray.oval("#a4e8dc",[p.x,p.y,p.z],[.72,.28,.74],undefined,6,4);
    }
    ray.oval("#183149",[s*4,2,10],[1.35,1.58,1.6]);
    ray.oval("#f4c470",[s*4.7,3,10.4],[.65,.62,.7]);
    ray.sweep("#a6e7dc",[[3,-1,12,.7],[4,-1,15,.6],[0,-1,16,.4]],s,7,[0,1,0]);
  }
  const body=ray.close();
  const mesh=body.children[0] as Mesh;
  const geo=mesh.geometry;
  const base=geo.getAttribute("position");
  const shapes=[0,PI/2].map(offset=>{
    const target=base.clone();
    for(let i=0;i<base.count;i++){
      const x=base.getX(i), z=base.getZ(i);
      const span=Math.abs(x)/28;
      const tail=Math.max(0,(-z-9)/31);
      target.setXYZ(i,x+6*tail*tail*sin(offset-tail*3),
        base.getY(i)+10*span*span*sin(offset-1.75*span+z*.07),z);
    }
    const shape=geo.clone();
    shape.setAttribute("position",target);
    shape.computeVertexNormals();
    return shape;
  });
  for(const key of ["position","normal"] as const)
    geo.morphAttributes[key]=shapes.map(shape=>shape.getAttribute(key));
  mesh.updateMorphTargets();
  mesh.frustumCulled=false;
  const weights=mesh.morphTargetInfluences!;
  return (t:number)=>{
    // Flatten the long sides of the circuit and round the turns.
    const a=t*tau/36+.24;
    const phase=2.37*t+.27*sin(t*1.1);
    const c=cos(a), d=sin(a);
    body.position.set(12*c,43+3*sin(.67*t)-1.2*sin(phase),-105+133*d-28*d**3);
    body.rotation.set(.05*cos(phase),Math.atan2(-12*d,c*(133-84*d*d)),.54*d**8,"YXZ");
    weights[0]=cos(phase);
    weights[1]=sin(phase);
  };
}

function butterfly(m:Sculpt,i:number) {
  const fish=m.branch("pennant butterflyfish");
  const yellow=satin(i===1?"#f88941":"#ffc34a");
  const black="#1b2b44";
  fish.sweep(yellow,[[0,0,-10,1,2],[0,0,-4,3,6],[0,0,2,4,7],[0,0,7,2,3],
    [0,-1,10,.35,.55]],1,14,[0,1,0],4);
  for(const z of [-3,4]){
    fish.oval(black,[0,0,z],[z<0?3.55:3.76,7,1.8],[-.31,0,0]);
    fish.oval("#fff0c7",[0,0,z-1.6],[3.44,6.83,1.15],[-.31,0,0]);
  }
  fish.sweep("#ffe8b7",[[0,5,1,1],[0,9,-5,.72],[0,10,-15,.1]],1,7,[1,0,0]);
  for(const s of sides){
    fish.oval(black,[s*2.35,1,6.5],[.85,1,1]);
    fish.oval(yellow,[s*4,0,-1],[1,.74,4],[0,-s*.62,0]);
  }
  const tail=fish.branch("caudal fan",[0,0,-9]);
  tail.sweep(yellow,[[0,0,1,.7,2],[0,0,-4,.55,4],[0,0,-5,.1,4.4]],1,9,[0,1,0]);
  tail.close();
  const body=fish.close();
  body.scale.setScalar(1-i*.09);
  return (t:number,touch:number)=>{
    const a=t*.48+i*tau/3+.13*sin(t*.96+i);
    const beat=t*6+i+.7*sin(t*1.6);
    body.position.set((19+touch*4)*cos(a),34+3*sin(t+i),227+51*sin(a));
    body.rotation.set(.11*sin(t+i),Math.atan2(-19*sin(a),51*cos(a))+.08*sin(beat),
      .43+.17*cos(a*2),"YXZ");
    tail.bone.rotation.y=.53*sin(beat-.75);
  };
}
