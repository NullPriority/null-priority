import {Group, InstancedMesh, Mesh, Object3D} from "three";
import {Sculpt, enamel, gold, shine, tau} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const {sin,cos,PI}=Math;

// Three night lilies on the same root, with enough space above the ferns
// for the petals to fold back without sweeping through the fronds.
const lilies=[
  {x:-8,z:117,h:34,size:.78},
  {x:8,z:183,h:38,size:1},
  {x:-7,z:247,h:32,size:.66},
];

export function enrich(set:LivingSet):void {
  const paint=enamel();
  const stems=new Sculpt(new Group(),paint,"small");
  for(const {x,z,h,size:r} of lilies){
    const foot=12*sin(z*.041)+4*cos(z*.087);
    stems.sweep("#44724a",[[foot,4,z,3],[foot-5,16,z+6,2.5],[x,h-7,z,2],[x,h,z,4*r]]);
    stems.oval("#819c41",[x,h-1,z],[9*r,4*r,9*r]);
    stems.bezel(gold,[x,h-3,z],7*r,7*r,.8*r,[PI/2,0,0],16);
    stems.oval(shine("#ffab30",.48),[x,h+2*r,z],[6*r,5*r,6*r]);
    for(let i=0;i<9;i++){
      const a=i*tau/9, dx=4*r*sin(a), dz=4*r*cos(a);
      const y=h+r*(8+sin(i*4));
      stems.line(gold,[[x+dx*.7,h+2*r,z+dz*.7],[x+dx,y,z+dz]],.54*r);
      stems.oval(shine("#ffed80"),[x+dx,y,z+dz],[r,1.5*r,r],undefined,6,4);
    }
  }
  set.root.add(stems.close());

  // Petal hinges sit around the calyx. The vertical guide keeps the width
  // across the blade so the thin sections stay normal to the curvature.
  const blade=new Sculpt(new Group(),paint,"small");
  blade.sweep("#ffdfaa",[[0,0,0,1,.8],[0,2,6,4,1.6],[0,2,14,6,1.8],
    [0,3,19,4,1.3],[0,6,23,.1,.1]],1,10,[0,1,0]);
  blade.sweep(shine("#fff8cf",.42),[[0,.9,0,.5],[0,3.4,6,1],[0,3.7,14,.9],
    [0,4.2,19,.6],[0,6,23,.05]],1,5,[0,1,0]);
  const petals=new InstancedMesh((blade.close().children[0] as Mesh).geometry,paint,8*lilies.length);
  petals.frustumCulled=false;
  set.root.add(petals);
  const bone=new Object3D();

  const beetle=new Sculpt(new Group(),paint,"small");
  beetle.oval("#403823",[0,0,1],[2.4,2.2,4]);
  beetle.oval(shine("#efff86",1),[0,0,-3],[3.2,3,3.8]);

  const fly=beetle.close();
  set.root.add(fly);
  const wing=new Sculpt(new Group(),paint,"small");
  wing.oval("#9edec0",[4,0,0],[4.2,.66,1.8],undefined,8,5);
  const wings=new InstancedMesh((wing.close().children[0] as Mesh).geometry,paint,2);
  wings.frustumCulled=false;
  fly.add(wings);
  const old=set.pose;
  set.ambient=true;
  set.pose=(time,kind,p,story=0,turn)=>{
    old(time,kind,p,story,turn);
    const phase=story*tau/9;
    const touch=kind==="touch"?sin(PI*p)**2:0;
    // One circuit from the middle to the far tip and back via the near
    // flower. Hover just over the stamens as each cup reaches full span.
    const u=sin(phase);
    fly.position.set(8-15*u*u+14*sin(2*phase),62-10*cos(4*phase)+2*sin(9*phase),183+65*u);
    fly.rotation.set(.16*sin(18*phase),Math.atan2(28*cos(2*phase)-15*sin(2*phase),65*cos(phase)),.38*sin(4*phase),"YXZ");
    bone.position.set(0,1,1);
    bone.scale.setScalar(1);
    for(let i=0;i<2;i++){
      bone.rotation.set(0,i?PI-.45:.45,.32+.67*sin(63*phase),"YXZ");
      bone.updateMatrix();
      wings.setMatrixAt(i,bone.matrix);
    }
    wings.instanceMatrix.needsUpdate=true;
    let index=0;
    for(const {x,z,h,size} of lilies){
      const distance=(fly.position.z-z)/37;
      const open=Math.exp(-distance*distance);
      for(let i=0;i<8;i++){
        const a=i*tau/8+z;
        const angle=.95-.92*open-.13*touch+.05*sin(a+2*phase);
        bone.position.set(x+7*size*sin(a),h,z+7*size*cos(a));
        bone.rotation.set(-angle,a,0,"YXZ");
        bone.scale.setScalar(size*(i===5?.85:1));
        bone.updateMatrix();
        petals.setMatrixAt(index++,bone.matrix);
      }
    }
    petals.instanceMatrix.needsUpdate=true;
  };
  set.pose(0,"rest",0);
}
