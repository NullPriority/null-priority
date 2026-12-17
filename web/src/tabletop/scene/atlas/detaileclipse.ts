import {Group,Vector3} from "three";
import {Sculpt,brass,enamel,gold,ink,metal,shine,tau,type V} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const flat:V=[Math.PI/2,0,0];
const {cos,sin}=Math;

// A split lunar dial rides two ways. The two half shells join over
// the opal at full sunlight and withdraw as the opposite sun goes dark.
function lunarDial(left:Group){
  const frame=new Sculpt(left,enamel(),"small");
  const jade=metal("#397674"),opal=shine("#a9e3da",.63);
  frame.loft(brass,[[0,34,40],[4,34,40],[6,29,34],[8,29,34],[9,26,30]],undefined,undefined,48,1);
  frame.oval(ink,[0,9,0],[26,2,29]);
  frame.bezel(gold,[0,9,0],27,31,.8,flat,64);
  frame.oval(opal,[0,11,0],[14,6,14],undefined,36);
  frame.bezel(gold,[0,12,0],15,15,1,flat);
  for(const x of [-23,23]){
    frame.sweep(brass,[[x,14,-60,2],[x,14,60,2]],1,10,[0,1,0],1);
    for(const side of [-1,1]){
      frame.oval(jade,[x,7,side*59],[5,9,6]);
      frame.bezel(gold,[x,14,side*59],4,4,.7,flat);
      frame.gem(gold,[x,16,side*59],[2,3,2]);
    }
  }
  const lids=[-1,1].map(side=>{
    const lid=frame.branch("Lunar shutter",[0,20,0]);
    // Radial ribs form a domed half-disc with a burnished straight lip.
    lid.grid(jade,40,12,(u,v)=>{
      const a=Math.PI*u,r=21*v;
      return new Vector3(r*cos(a),1+5*(1-v*v),side*r*sin(a));
    },undefined,false);
    lid.line(gold,Array.from({length:13},(_,i):V=>{
      const t=i/6-1;
      return [21*t,6-5*t*t,0];
    }),1,1,8,2);
    for(const radius of [16,21]){
      const arc:V[]=Array.from({length:21},(_,i)=>{
        const a=Math.PI*i/20;
        return [radius*cos(a),1+5*(1-(radius/21)**2),side*radius*sin(a)];
      });
      lid.sweep(radius===21?brass:gold,arc.map(p=>[...p,radius===21?1.4:.6]),1,8,[0,1,0],2);
    }
    for(let i=1;i<12;i++){
      const a=Math.PI*i/12;
      lid.gem(i===6?opal:gold,[18.5*cos(a),2.3,side*18.5*sin(a)],[.9,1.3,.9]);
    }
    for(const x of [-23,23]){
      lid.oval(brass,[x,-4,side*4],[4,5,5]);
      lid.bezel(gold,[x,-6,side*4],3,3,.8);
    }
    lid.close();
    return (opening:number)=>{lid.bone.position.z=side*(1.1+opening*30);};
  });
  frame.close("Twin ways");
  return (opening:number)=>lids.forEach(move=>move(opening));
}

export function enrich(set:LivingSet):void {
  const moon=set.root.getObjectByName("epicycle");
  const corona=set.root.getObjectByName("outer orbit");
  if(!moon || !corona || !moon.parent)return;

  // A forked bronze sector sweeps the vault's existing black glass across
  // the sun. The journal sits just outside the longest fixed solar ray.
  const journal=new Group();
  journal.position.x=-37;
  moon.parent.add(journal);
  const pillar=new Sculpt(journal,enamel(),"small");
  pillar.loft(brass,[[.2,4,8],[3,4,7],[5,3,5],[8,2,2],[20,2,2],[21,3,3],[22,.1,.1]],undefined,undefined,14,1);
  pillar.bezel(gold,[0,4,0],3.3,6,.5,flat);
  pillar.bezel(metal("#427975"),[0,9,0],2,2,.6,flat);
  const arm=pillar.branch("Occulting fork",[0,23,0]);
  pillar.close("Western journal");
  for(const side of [-1,1]){
    arm.sweep(brass,[[0,0,0,1.6],[10,0,3*side,1.2],[24,0,4*side,1],[37,0,0,1.7]],1,7);
  }
  arm.oval(ink,[0,0,0],[3.5,1.9,3.5]);
  arm.bezel(gold,[0,1,0],3,3,.55,flat);
  arm.gem(shine("#ffc87c",.55),[0,2,0],[1.6,1.4,1.6]);
  arm.oval(brass,[37,1,0],[4,2,4]);
  arm.close("Lunar carriage");
  arm.bone.add(moon);
  moon.position.set(37,4,0);
  moon.scale.set(1.04,.46,1.04);
  corona.position.y=17.2;

  const dial=set.route && lunarDial(set.route.left);
  const base=set.pose;
  set.ambient=true;
  set.pose=(time,kind,p,story=0,turn=0)=>{
    base(time,kind,p,story,turn);
    // Dwell near conjunction, then uncover the opposite limb. The fork
    // carries the disc so its distance from the bearing stays invariant.
    const phase=tau*story/9.6+.53;
    const c=cos(phase);
    const swing=c*(.12+.88*c*c);
    arm.bone.rotation.y=1.13*swing;
    moon.position.x=37;
    const contact=Math.exp(-32*swing*swing);
    dial?.(Math.exp(-7*swing*swing));
    const touch=kind==="touch"?sin(Math.PI*p)**2:0;
    corona.rotation.y=-phase-.29*sin(2*phase)-.25*touch;
    const radius=.73+.30*contact+.04*touch;
    corona.scale.set(radius,1,radius);
  };
  set.pose(0,"rest",0);
}
