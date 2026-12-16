import {Group, InstancedMesh, Mesh, Object3D} from "three";
import {Sculpt, brass, enamel, gold, shine, tau} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const {sin,cos,sqrt,PI}=Math;
function ease(t:number){
  const u=Math.min(1,Math.max(0,t));
  return u*u*(3-2*u);
}

export function enrich(set:LivingSet):void {
  // The sandstone spine bows east here, leaving a pocket in its lee.
  const hollow=new Group();
  hollow.position.set(-26,0,194);
  set.root.add(hollow);
  const material=enamel();
  const seal=new Sculpt(hollow,material,"small");
  seal.loft("#91472d",[[.1,14,20],[2,13,18],[3,11,14],[3,.1,.1]],undefined,undefined,17,1);
  seal.loft(brass,[[2.8,11,11],[4,10,10],[4,.1,.1]],undefined,undefined,18,1);
  seal.oval("#225450",[0,4,0],[9.6,.58,9.6],undefined,18,6);
  seal.bezel(gold,[0,4.3,0],9.8,9.8,.52,[PI/2,0,0],18);
  for(let i=0;i<12;i++){
    const a=i*tau/12,r=i===7?6:i%2?7:9;
    seal.sweep(gold,[[3*cos(a),4.7,3*sin(a),1.1],[r*cos(a),4.65,r*sin(a),.16]],1,5,[0,1,0],1);
  }
  seal.bezel(brass,[0,5,0],4,4,.8,[PI/2,0,0],14);
  seal.oval(shine("#68d7bd",.46),[0,5,0],[3.6,2.3,3.6],undefined,8,4);
  for(const side of [-1,1]){
    seal.oval("#cb8141",[0,2,side*14],[9,2.5,6],[0,side*.32,0],9,4);
    seal.oval("#e9ad5f",[-2,3,side*13],[7,1.9,4],[0,side*.32,0],9,4);
  }
  seal.close("Buried heliograph");

  const grain=new Sculpt(new Group(),material,"small");
  grain.gem("#f1b460",[0,0,0],[1.2,.86,1.45],.2,4);
  const count=736;
  const sand=new InstancedMesh((grain.close().children[0] as Mesh).geometry,material,count);
  sand.frustumCulled=false;
  hollow.add(sand);
  const joint=new Object3D();
  const pose=set.pose;
  set.ambient=true;
  set.pose=(time,kind,p,story=0,turn=0)=>{
    pose(time,kind,p,story,turn);
    const t=story%9;
    const gust=kind==="touch"?sin(PI*p)**2:0;
    for(let i=0;i<count;i++){
      // Two loose streamers feed a bent column. Pin both ends of each
      // trajectory to the same grain of the spiral bed.
      const f=(i+.5)/count,r=10.7*sqrt(f),a=i*2.399963;
      const height=(i*.61841)%1;
      const scatter=sin(i*73.7);
      const u=(t-.08-f*1.26-height*.38)/7.1;
      const lift=ease(u*3.6)*(1-ease((u-.61)/.39));
      const h=lift*(.045+.955*height);
      const eddy=1.63*t-4*h;
      const phase=3.28*t+6.7*h+.52*sin(eddy)+.32*gust;
      const ribbon=phase+(i%2)*PI+scatter*(.46+.51*h);
      // Wind onto the nearest strand, then coast through to the bed.
      const origin=3.28*(.08+f*1.26+height*.38)+(i%2)*PI;
      const entry=a+tau*Math.round((origin-a)/tau);
      const end=a+tau*Math.ceil((origin+3.28*7.1-a)/tau);
      const angle=entry+(ribbon-entry)*lift+(end-entry)*(1-lift)*ease((u-.28)/.32);
      const skirt=4*(1-ease(h*6));
      const radius=r*(1-lift)+lift*(2.9+skirt+7.4*h*h+2.3*cos(i*7.1)+.85*sin(eddy+angle));
      const x=radius*cos(angle)+h*(3.2*sin(eddy)+2.6*sin(.94*t));
      const z=radius*sin(angle)+h*(19+5*sin(eddy*.68));
      const bed=4.85+2.7*(1-f)**3;
      joint.position.set(x,bed+h*(41+4*gust+2*sin(eddy+scatter)),z);
      joint.rotation.set(.35*lift*sin(angle),-angle,.5*lift*cos(angle));
      const size=(.51+.14*cos(i*9))*(1-.31*lift);
      joint.scale.set(size,size,size*(1+.65*lift));
      joint.updateMatrix();
      sand.setMatrixAt(i,joint.matrix);
    }
    sand.instanceMatrix.needsUpdate=true;
  };
}
