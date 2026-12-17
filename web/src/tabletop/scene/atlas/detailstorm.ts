import {discharge} from "./discharge";
import { Group, Mesh, Vector3 } from "three";
import { Sculpt, brass, enamel, gold, metal, shine, tau, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const flat: V = [Math.PI / 2,0,0];
const iron = metal("#2b3a50"), copper = metal("#c57753"), patina = metal("#407c81");
const porcelain = "#afc7d7", pearl = shine("#b4ecff");
const {sin, cos, PI} = Math;
const clamp = (v:number) => Math.max(0,Math.min(1,v));

export function enrich(set: LivingSet): void {
  const frame = new Group();
  frame.name = "Stormwatch • induction bridge";
  set.root.add(frame);
  const m = new Sculpt(frame,enamel(),"small");
  const animate: ((t:number,boost:number)=>void)[] = [];

  function foot(x:number,z:number,r:number) {
    m.loft(iron,[[-2,r,r,z,x],[1,r,r,z,x],[3,r*.89,r*.89,z,x],[4,0,0,z,x]]);
    m.bezel(brass,[x,2,z],r*.93,r*.93,1.15,flat,32);
    m.bezel(patina,[x,4,z],r*.72,r*.72,1.8,flat,32);
    for(let i=0;i<8;i++){
      const a=i*tau/8;
      m.gem(i===5?iron:gold,[x+cos(a)*r*.83,4,z+sin(a)*r*.83],[1.1,1,1.1]);
    }
  }


  // Equal-length rails share one distance clock. The quartz is sampled
  // more finely than its copper backing so the crest glides between clamps.
  const run=.55, jump=.10, lap=2*(run+jump);
  // Leave the returning coil to cool before it fires again. Wrap the
  // clock in the quiet part so the final arc can decay past the handoff.
  const lead=.16, first=lap+1.35, cycle=first+lap+2.1;
  function energy(age:number){
    if(age<0) return Math.exp(-Math.pow(age/.023,2));
    return .78*Math.exp(-age/.057)+.22*Math.exp(-age/.17);
  }
  function rail(points: V[], delay:number) {
    const path=[new Vector3(...points[0])], distance=[0];
    for(const point of points.slice(1)){
      const from=path[path.length-1], to=new Vector3(...point);
      const length=from.distanceTo(to), count=Math.ceil(length/3);
      for(let i=1;i<=count;i++){
        path.push(from.clone().lerp(to,i/count));
        distance.push(distance[distance.length-1]+length/count);
      }
    }
    const up=new Vector3(0,1,0);
    const side=path.map((_,i)=>path[Math.min(path.length-1,i+1)].clone()
      .sub(path[Math.max(0,i-1)]).cross(up).normalize());
    const surface=(radius:number,height:number)=>(u:number,v:number)=>{
      const j=Math.round(v*(path.length-1));
      return path[j].clone().addScaledVector(side[j],radius*cos(u*tau))
        .addScaledVector(up,height+radius*sin(u*tau));
    };
    m.grid(copper,8,path.length-1,surface(2.85,0));
    const core=m.branch("Chased quartz");
    core.grid(pearl,6,path.length-1,surface(1.85,2.55));
    const color=(core.close().children[0] as Mesh).geometry.getAttribute("color");
    const times=distance.map(d=>delay+run*d/distance[distance.length-1]);
    animate.push((t,boost)=>{
      times.forEach((when,j)=>{
        const q=energy(t-when)*(1+.28*boost);
        for(let k=0;k<6;k++)color.setXYZ(j*6+k,.017+3*q*q,.093+2.9*q,.19+5*q);
      });
      color.needsUpdate=true;
    });
  }

  for(const s of [-1,1]){
    const delay=s===1?0:run+jump;
    const v=(x:number,y:number,z:number):V=>[s*x,y,s*z];
    const points:V[]=[v(22,33,263),v(29,31,256),v(34,24,242)];
    for(let j=0;j<=8;j++){
      const z=220-55*j, x=j%2?35:32, h=j%2?16:20;
      points.push(v(x,h,z));
      const [a,,b]=v(x,h,z);
      m.loft(iron,[[-1,6,6,b,a],[4,5,5,b,a],[h,3,3,b,a],[h+1,0,0,b,a]]);
      m.bezel(gold,[a,h-2,b],4,4,.85,flat,16);
      for(let i=0;i<3;i++)m.oval(porcelain,[a,6+i*3,b],[4.4-i*.4,1.2,4.4-i*.4]);
    }
    points.push(v(34,24,-242),v(29,31,-256),v(22,33,-263));
    rail(points,delay);

    for(const end of [-1,1]){
      const [x,,z]=v(22,0,end*263);
      foot(x,z,17);
      m.loft(patina,[[3,12,12,z,x],[9,9,9,z,x],[30,5,5,z,x],[33,0,0,z,x]],
        (p,a)=>{const f=1+.08*cos(12*a);p.x=x+(p.x-x)*f;p.z=z+(p.z-z)*f;},undefined,48);
      for(let j=0;j<4;j++){
        const r=11-j*1.2,y=11+j*5;
        m.oval(porcelain,[x,y,z],[r,2.4,r]);
        m.bezel(copper,[x,y,z],r,r,.84,flat,28);
      }
      m.oval(gold,[x,33,z],[7,6,7]);
      m.bezel(brass,[x,33,z],7,7,1,flat,24);
      const crown=m.branch("Tesla crown");
      crown.oval(pearl,[x,37,z],[5,4,5]);
      crown.bezel(pearl,[x,34,z],8,8,.94,flat,24);
      const color=(crown.close().children[0] as Mesh).geometry.getAttribute("color");
      const when=delay+(end===1?0:run);
      animate.push(t=>{
        const q=when===0?Math.max(energy(t),energy(t-lap)):energy(t-when);
        for(let i=0;i<color.count;i++)color.setXYZ(i,.05+3*q,.26+3*q,.45+5*q);
        color.needsUpdate=true;
      });
    }

    // Keep only the primary leader and its forks. The shared helper
    // tags each vertex with its stroke index in mark.w.
    const arc=discharge(frame,[v(22,37,-263),v(-22,37,-263)],"#56baff");
    const bolt=(frame.children[frame.children.length-1] as Mesh).geometry;
    const marks=bolt.getAttribute("mark"), index=bolt.index;
    if(index){
      let n=0;
      while(n<index.count && marks.getW(index.getX(n))===0)n++;
      bolt.setDrawRange(0,n);
    }
    animate.push(t=>{
      const age=t-delay-run;
      arc(age<jump?age*.22/jump:.22+(age-jump)*1.35);
    });
  }
  m.close();
  frame.traverse(node=>{node.castShadow=false;});
  set.ambient=true;
  set.pose=(time,kind,p,story=time)=>{
    const boost=kind==="rest"?0:sin(PI*clamp(p));
    const phase=(story+lead+run+.095)%cycle;
    const t=phase-lead-(phase>=first?first:0);
    for(const update of animate) update(t,boost);
  };
  set.pose(0,"rest",0);
}
