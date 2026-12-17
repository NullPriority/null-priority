import { Group, Vector3 } from "three";
import { Sculpt, brass, enamel, gold, ink, shine, sides, type Paint, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const { sin, cos, sqrt, PI } = Math;
const vermilion = "#b53a26";
const flat: V = [PI / 2, 0, 0];

// Each fold has its own normals. The lacquer sun is printed across the folds,
// sharing the paper vertices along its edge so it cannot lift off the leaf.
function fan(m: Sculpt, opening: number) {
  const spread = .155 + .675 * opening;
  const slope = sqrt(.088 ** 2 - sin(spread / 10) ** 2);
  function edge(i: number, r: number): V {
    const a = (i - 5) * spread / 5;
    return [r * sin(a), (i % 2 ? slope : -slope) * r, -r * cos(a)];
  }
  function sun(i: number) {
    const offset = Math.abs(i - 5);
    return offset === 0 ? 9 : offset === 1 ? 6.6 : 0;
  }
  for (let i = 0; i <= 10; i++) {
    const guard = i === 0 || i === 10;
    m.line(guard ? vermilion : brass, [edge(i, 2), edge(i, guard ? 51 : 24)], guard ? 1.1 : .52);
    if (guard) m.line(gold, [edge(i, 47), edge(i, 51)], 1.17);
    if (i === 10) break;

    const band = (paint: Paint, near: number, far: number, nearRight = near, farRight = far) => {
      m.grid(paint, 1, 1, (u, v) => {
        const r = u ? (v ? farRight : nearRight) : (v ? far : near);
        return new Vector3(...edge(i + u, r));
      }, () => i % 2 ? .79 : 1, false, false, false);
    };
    band("#253f49", 19, 23);
    band(gold, 23, 24);
    const left = sun(i), right = sun(i + 1);
    band("#eac688", 24, 35 - left, 24, 35 - right);
    if (left || right) band(vermilion, 35 - left, 35 + left, 35 - right, 35 + right);
    band("#f2d89c", 35 + left, 46, 35 + right, 46);
    band(vermilion, 46, 49);
    band(gold, 49, 50);
  }
}

function ease(t: number) {
  const x = Math.min(1, Math.max(0, t));
  return x * x * (3 - 2 * x);
}

// The folio is bound through the outer margin. Bow the leaves away from
// the stitches and expose the gilt page edges beneath the printed sheet.
function folio(m: Sculpt) {
  const layers: [Paint, number, number, number][] = [
    ["#86362a", 41, 298, 3], [brass, 40, 296, 4], ["#af7543", 39, 294, 6],
    ["#f2cb8e", 38.8, 293, 7], ["#bd8c58", 39, 292, 8], ["#ecd198", 38, 291, 9],
    ["#23435a", 37, 290, 10],
  ];
  let base = -1;
  for (const [paint, w, d, y] of layers) {
    const at = (u: number, v: number, h: number) =>
      new Vector3((2*u-1)*w, h + 1.6*sin(PI*u), (1-2*v)*d);
    m.grid(paint, 12, 1, (u,v) => at(u,v,y), undefined, false);
    for (const s of [0,1]) {
      m.grid(paint, 12, 1, (u,v) => at(u,s,base+(y-base)*v), undefined, false);
      m.grid(paint, 1, 1, (u,v) => at(s,u,base+(y-base)*v), undefined, false);
    }
    base = y;
  }
  m.line("#742d2b", [[-34,10,-290],[-34,10,290]], 4);
  for (const x of [-30,34]) m.line(gold, [[x,11,-286],[x,11,286]], .55);
  for (let i=0; i<15; i++) {
    const z = i*40-280;
    m.oval(ink, [-31,13,z], [2.4,1,2.4]);
    m.bezel(brass, [-31,14,z], 2,2,.55,flat,12);
    m.line("#edb668", [[-31,13,z],[-35,15,z],[-40,11,z],[-41,4,z]], .9);
    if (i<14) m.line("#edb668", [[-31,13,z],[-34,14.4,z+20],[-31,13,z+40]], .78);
  }
  // Seigaiha arcs under the cut paper.
  for (let j=0; j<34; j++) for (let i=0; i<3; i++) {
    const x = -20+19*i+(j%2)*6;
    for (const r of [6,9]) {
      m.grid("#507886", 12, 1, (u,v) => new Vector3(
        x+(r+v*.7)*cos(u*PI), 10.14+1.6*cos(PI*(x+(r+v*.7)*cos(u*PI))/74), j*17-273-(r+v*.7)*sin(PI*u)
      ), undefined, false);
    }
  }
}

// Each crest is folded from a single strip. Its pale selvage rolls back
// toward the next trough, exposing the gold reverse along a sharp crease.
function breaker(m: Sculpt, x:number, z:number, width:number, height:number, flip:number) {
  const folds: [number,number,Paint][] = [
    [-18,0,"#366e82"],[-8,.43,"#549297"],[0,1,"#b8dad0"],
    [6,.96,"#f3daa7"],[9,.76,gold],[6,.67,"#295572"],[15,0,brass]
  ];
  for (let k=0;k<folds.length-1;k++) {
    const [a,b,paint]=folds[k], [c,d]=folds[k+1];
    m.grid(paint, 12, 1, (u,v) => {
      const f = sin(PI*u);
      return new Vector3(x+width*(u-.5),
        10.06+1.6*cos(PI*(x+width*(u-.5))/74)+height*(b+(d-b)*v)*f*(.77+.23*cos(7*u)),
        z+flip*(a+(c-a)*v+8*sin(4*u)+5*u));
    }, undefined, false, false, false);
  }
}

function junk(m:Sculpt) {
  // Chine, gunwale, and two battened sails, each creased at the battens.
  for (const s of sides) {
    for (const k of [0,1]) {
      m.grid(k ? gold : "#a3452b", 12,1,(u,v) => {
        const f=sin(PI*u), h=k ? .8+.2*v : .8*v;
        return new Vector3(s*f*(4+7*h), 5+h*8-7*f, (u-.5)*(50+12*h));
      }, undefined,false);
    }
    m.grid("#e1ad6f",12,1,(u,v)=>new Vector3(s*11*sin(PI*u)*v,
      13-7*sin(PI*u),(u-.5)*62),undefined,false);
  }
  for (const [z,h,w] of [[-12,43,24],[12,30,17]]) {
    m.line(brass, [[0,6,z],[0,h+2,z]],1);
    m.oval(gold,[0,h+2,z],[1.6,1.6,1.6]);
    const corner = (u:number,v:number): V => [
      (u-.5)*w*(1-.58*v*v), 9+(h-9)*v+3*(u-.5), z+(u-.5)*12+6*sin(PI*v)
    ];
    for (let i=0;i<6;i++) {
      const v=i/5;
      m.line(gold,[corner(0,v),corner(1,v)],.46);
      if(i<5) m.grid(i%2 ? "#b93520" : "#de592d",1,2,(a,b)=>{
        const p=corner(a,v+b/5);
        if(b===.5) p[2]+=1.3;
        return new Vector3(...p);
      },undefined,false);
    }
    for (const i of [1,2,3,4]) {
      const tie=corner(.5,i/5);
      m.line("#f6ca80",[[0,tie[1],z],tie],.4);
    }
  }
  m.close();
}

// Die-cut pieces share a local page plane. Keep the crease sharp even on
// very small pieces by giving the two facets separate normals.
function facet(m:Sculpt, paint:Paint, a:V,b:V,c:V,d:V=c) {
  m.grid(paint,1,1,(u,v)=>new Vector3(...(v ? u ? c:d : u ? b:a)),undefined,false,false,false);
}

// Two equal swinging links carry the horizontal bridge. The bridge stays
// level all the way down to the pasted foot of the fold.
function hinge(m:Sculpt,name:string,z:number,r:number) {
  const panel=m.branch(name,[2,12,z]);
  const brace=m.branch(name+" • return fold",[2,12,z+9]);
  const bridge=m.branch(name+" • tab");
  for(const s of sides) {
    const x=7*s;
    facet(brace,"#bc7940",[x-2,0,0],[x+2,0,0],[x+2,0,-r],[x-2,0,-r]);
    facet(bridge,"#f3c680",[x-2,0,0],[x+2,0,0],[x+2,0,9],[x-2,0,9]);
    m.line(brass,[[x,11.8,z+9],[x+4,11.8,z+9]],1);
  }
  brace.close();
  bridge.close();
  m.line("#142936",[[-26,11.7,z],[30,11.7,z]],1.3);
  m.line(gold,[[-26,12,z],[30,12,z]],.66);
  return {panel, lift(angle:number) {
    panel.bone.rotation.x=brace.bone.rotation.x=angle;
    bridge.bone.position.set(2,12+r*sin(angle),z-r*cos(angle));
  }};
}

function headland(m:Sculpt) {
  const mountain=hinge(m,"Snow pass",-216,11);
  const p=mountain.panel;
  const ridge=[0,8,17,13,22,27,39,55,54,42,33,28,18,22,12,7,0];
  for(let i=0;i<16;i++) {
    const x=4*i-32;
    const point=(j:number,cap:boolean):V=>{
      const h=ridge[i+j];
      return [x+j*4,0,-(cap ? Math.min(h,36+4*sin((i+j)*5)):h)];
    };
    facet(p,["#478387","#629b98","#376778"][i%3],
      [x*.72-4,0,0],[(x+4)*.72-4,0,0],point(1,true),point(0,true));
    if(i>=5&&i<=9) facet(p,i%2 ? "#ffe1a3":"#c5dcd1",point(0,true),point(1,true),point(1,false),point(0,false));
    p.line(gold,[point(0,false),point(1,false)],.43);
  }
  for(const [x,z,w] of [[-15,-10,11],[10,-16,9],[5,-7,14]]) {
    p.oval("#efd59e",[x,.45,z],[w,.48,1.2]);
    p.oval("#efd59e",[x-2,.45,z-1],[w*.43,.5,2]);
  }
  p.close();
  return mountain.lift;
}

function beacon(m:Sculpt) {
  const tower=hinge(m,"Three lanterns at the harbour",272,10);
  const p=tower.panel;
  for(let i=0;i<3;i++) {
    const z=-14-14*i,w=26-i*5;
    facet(p,vermilion,[-w*.55,0,z+14],[w*.55,0,z+14],[w*.49,0,z],[-w*.49,0,z]);
    for(let j=-2;j<=2;j++){
      const x=j*w*.19;
      facet(p,shine("#ffa644",.34),[x-1,.25,z+11],[x+1,.25,z+11],[x+1,.25,z+5],[x-1,.25,z+5]);
    }
    for(const s of sides){
      const rim=(u:number):V=>[s*w*u,1+i*.42,z+3-6*u**4];
      p.grid("#307173",10,1,(u,v)=>new Vector3(...rim(u)).lerp(new Vector3(s*w*u*.27,1+i*.42,z-8),v),undefined,false);
      p.line(gold,Array.from({length:9},(_,j)=>rim(j/8)),.77);
      for(let k=1;k<=4;k++)p.line(brass,[rim(k/5),[s*w*.27*k/5,1+i*.42,z-8]],.36);
      p.line(brass,[rim(1),[s*w,1+i*.42,z+1]],.36);
      p.oval("#e78543",[s*w,1+i*.42,z+2],[1.4,1.2,2.1]);
    }
  }
  p.line(brass,[[0,0,-49],[0,0,-58]],.9);
  for(const z of [-51,-54,-57])p.oval(gold,[0,0,z],[(60+z)/3,1,1]);
  p.close();
  return tower.lift;
}

function crane(m:Sculpt) {
  // The brass carriage runs inside a stitched track between the two swells.
  m.oval(ink,[2,11.7,5],[5,.65,27]);
  for(const s of sides)m.line(brass,[[2+4*s,12,-21],[2+4*s,12,31]],.64);
  const sled=m.branch("Pull tab • returning crane");
  sled.oval(vermilion,[0,0,0],[6,1,8]);
  sled.line(brass,[[0,0,0],[0,14,0]],1.3);
  sled.bezel(gold,[0,1,0],4,4,.6,flat);
  const bird=sled.branch("Folded ivory",[0,14,0]);
  const wings=sides.map(s=>{
    const a:V=[0,0,-12],b:V=[0,-3,8],c:V=[4*s,2,6],d:V=[0,5,0];
    facet(bird,"#db9b60",a,b,c);
    facet(bird,"#ffe3a6",a,c,d);
    facet(bird,"#f1c079",b,c,[0,12,24]);
    facet(bird,"#fff0c1",c,d,[0,12,24]);
    const crown:V=[0,17,-17], throat:V=[s*1.6,13,-19];
    facet(bird,"#fff0c1",a,[s*2,1,-7],crown,throat);
    facet(bird,ink,crown,throat,[0,11,-28]);
    bird.oval(vermilion,[s*.7,16,-17.7],[1.3,1.3,2]);
    bird.oval(ink,[s*1.42,14.6,-18.1],[.46,.48,.46]);
    const wing=bird.branch("Scored flight feathers",[s*2,2,0]);
    const tip:V=[s*29,0,16];
    const fold:V=[s*14,3,0];
    facet(wing,"#ffedbc",[0,0,-9],fold,tip);
    facet(wing,"#dcaf74",[0,0,-9],[0,0,7],fold);
    facet(wing,"#ffe0a4",[0,0,7],tip,fold);
    for(const v of [.64,.74,.84]){
      const mark=(p:V):V=>[p[0]*(1-v)+tip[0]*v,p[1]*(1-v)+.1,p[2]*(1-v)+tip[2]*v];
      wing.line(v===.74 ? vermilion:gold,[mark([0,0,-9]),mark(fold),mark([0,0,7])],.48);
    }
    wing.close();
    return (lift:number)=>{wing.bone.rotation.z=s*lift;};
  });
  bird.close();
  sled.close();
  return (phase:number,gust:number)=>{
    sled.bone.position.set(2,13,5+16*cos(phase));
    bird.bone.rotation.x=.12*sin(phase);
    wings.forEach(move=>move(.42+.55*sin(3*phase)+.18*gust));
  };
}
export function enrich(set: LivingSet): void {
  const frame = new Sculpt(new Group(), enamel(), "small");
  frame.bone.name = "Bound atlas of the Painted Sea";
  set.root.add(frame.bone);
  folio(frame);
  const pass=headland(frame), harbour=beacon(frame), fly=crane(frame);
  const boat=frame.branch("Battened paper sails",[3,15,-110]);
  boat.line(brass,[[0,-6,0],[0,1,0]],2);
  junk(boat);
  frame.oval("#193449",[3,11.7,-110],[14,.65,29],[0,.22,0]);
  for (const [i,z] of [-177,-57,69,176].entries()) {
    const side=i%2 ? -1 : 1;
    breaker(frame, 2+side*7,z,39+6*sin(i*3.7),13+8*cos(i*2.4),side);
  }
  // Lacquer bridge with a turned pivot spanning the page.
  const pivot=143;
  for (const side of sides) {
    const x = 27 * side+2;
    frame.oval(ink, [x,12,pivot], [7,3,9]);
    frame.line(vermilion, [[x,13,pivot],[x,29,pivot]], 4);
    for (const y of [15,24,29]) frame.bezel(brass, [x,y,pivot],4,4,1,flat,14);
    frame.oval(gold, [x,30,pivot], [4,2,4]);
  }
  frame.line("#76312a", [[-30,30,pivot], [2,27,pivot],[34,30,pivot]],3);
  frame.line(gold, [[-30,31,pivot+2.8],[2,28,pivot+2.8],[34,31,pivot+2.8]],.65);
  frame.oval(brass, [2,30,pivot], [8,4,8]);
  frame.oval(ink, [2,35,pivot], [6,3,6]);
  frame.bezel(gold, [2,37,pivot],4,4,1,flat);
  frame.gem(shine("#f67239",.44), [2,38,pivot], [3,2,3]);
  frame.close();
  const leaf = frame.branch("Pleated sun fan",[2,33,pivot]);
  fan(leaf,0);
  const fold=leaf.flex(fan);
  set.ambient=true;
  const pose: LivingSet["pose"] = (_time,kind,progress,story=0) => {
    const t=story%9, phase=2*PI*t/9;
    const gust=kind==="rest" ? 0 : sin(PI*progress)**2;
    const opening=.46+.54*ease(t/2)-.93*ease((t-4)/2.6)+.39*ease((t-7)/2);
    const tide=2*PI*story/18;
    pass(.74+.54*cos(tide)+.06*gust);
    fly(tide,gust);
    harbour(.74-.54*cos(tide)+.06*gust);
    fold((opening+.21*gust*(1-opening))*2/1.52);
    leaf.bone.rotation.x=.19+.07*sin(phase)+.12*gust;
    boat.bone.position.set(3+4*sin(phase),17+.82*sin(phase*3),-110+4*cos(phase));
    boat.bone.rotation.set(.065*sin(phase*2),.22+.11*cos(phase),.12*sin(phase*3)+.09*gust);
  };
  set.pose=pose;
  pose(0,"rest",0);
}
