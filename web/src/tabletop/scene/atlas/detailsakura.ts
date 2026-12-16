import {CatmullRomCurve3, Vector3, Group, InstancedMesh, Mesh, Object3D} from "three";
import {Sculpt, enamel, gold, shine, tau} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const {sin, cos, PI} = Math;
function ease(x:number) {
  const t=Math.max(0,Math.min(1,x));
  return t*t*(3-2*t);
}

export function enrich(set:LivingSet):void {
  const lamp=new Group();
  lamp.name="Fivefold cherry lantern";
  lamp.position.set(17,0,272);
  set.root.add(lamp);
  const metal=enamel();
  const foot=new Sculpt(lamp,metal,"small");
  foot.loft("#453037",[[.1,9,9],[2,10,10],[4,7,7],[6,4,4],[24,3,3],
    [27,5,5],[29,8,8],[31,8,8],[31.2,.1,.1]]);
  for(const [h,r] of [[3,9],[8,4],[24,3.6],[30,8]]) {
    foot.bezel(gold,[0,h,0],r,r,.58,[PI/2,0,0],16);
  }
  for(let i=0;i<5;i++){
    const a=i*tau/5;
    foot.oval("#986142",[7*sin(a),31,7*cos(a)],[3,1.6,1.6],[0,a,0]);
  }
  foot.close("Bronze sockets");

  const heart=foot.branch("Rising pearl",[0,31,0]);
  heart.loft("#b47542",[[-17,2,2],[-1,2,2],[0,5,5],[2,5,5],[2.2,.1,.1]]);
  heart.oval(shine("#ffd999",.76),[0,5,0],[5,5,5]);
  heart.bezel(gold,[0,4,0],5,5,.38,[PI/2,0,0],16);
  heart.close();

  // The narrow heels sit on the five bronze pins. Each leaf has two
  // rounded lobes and a raised midrib on its inner face.
  const petal=new Sculpt(new Group(),metal,"small");
  petal.sweep("#ce5271",[[0,0,0,1.8,.8],[0,0,4,3.1,1],
    [0,.2,8,4.1,1],[0,.4,11,.3,.2]],1,12,[0,1,0],3);
  for(const side of [-1,1]){
    petal.sweep("#ffc3cc",[[0,.45,3,.5,.3],[side*1.4,.85,7,2.3,.65],
      [side*2,.8,11,2.3,.84],[side*2.2,.5,13.8,.12,.1]],1,12,[0,1,0],3);
  }
  petal.sweep(gold,[[0,.9,0,.44],[0,1.32,5,.32],[0,1.55,9,.04]],1,6,[0,1,0]);
  const blades=new InstancedMesh((petal.close().children[0] as Mesh).geometry,metal,5);
  blades.frustumCulled=false;
  lamp.add(blades);
  const hinge=new Object3D();
  const trap=dewTrap(set);
  const prior=set.pose;
  set.ambient=true;
  set.pose=(time,kind,p,story=0,turn)=>{
    prior(time,kind,p,story,turn);
    trap(story);
    const t=(story+.95)%9;
    const touch=kind==="touch"?sin(PI*p)**2:0;
    const lift=ease((t-2)/1.65)*(1-ease((t-4.9)/1.55));
    heart.bone.position.y=31+13*lift+touch*2;
    for(let i=0;i<5;i++){
      const a=i*tau/5;
      const open=ease((t-.14*i)/2.15)*(1-ease((t-6.12-.14*(4-i))/2.1));
      hinge.position.set(7*sin(a),31,7*cos(a));
      hinge.rotation.set(-1.49+1.34*open+.09*touch,a,0,"YXZ");
      hinge.updateMatrix();
      blades.setMatrixAt(i,hinge.matrix);
    }
    blades.instanceMatrix.needsUpdate=true;
  };
  set.pose(0,"rest",0);
}

// The inside of each valve bows away from the hinge. The marginal hairs
// alternate along z so they can pass each other when the trap closes.
function dewTrap(set:LivingSet) {
  const plant=new Group();
  plant.name="Pearlwort and silk moth orchid";
  plant.position.set(-10,29,-214);
  set.root.add(plant);
  const stock=new Sculpt(plant,enamel(),"small");
  stock.sweep("#43775b",[[5,-29,-9,5],[1,-16,-5,4],[-3,-6,-3,3],[0,0,0,3]]);
  stock.oval("#90b761",[0,0,0],[2,1.5,15]);
  const jaws=[-1,1].map(s=>{
    const valve=stock.branch("Nectar valve");
    valve.sweep("#609855",[[0,0,0,14,.55],[5,-3,0,20,1.3],[13,-4,0,18,1.45],
      [20,-2,0,12,1],[23,0,0,.2,.14]],s,32,[0,1,0],5);
    valve.sweep("#c64362",[[1,.22,0,11,.14],[5,-2,0,18,.82],[13,-3,0,16,1],
      [19,-1.4,0,10,.7],[22,-.06,0,.3,.1]],s,32,[0,1,0],5);
    // Keep the roots inside the shell. At full closure the narrowest
    // gap at the tooth line is 2*19.7*cos(1.47), just under four units.
    for(let i=-4;i<=4;i++){
      const z=i*3+s*.75,x=21-.008*z*z,y=-1.36-.006*z*z;
      valve.sweep("#cee582",[[x,y,z,.22],[x+.65,y+1,z,.66],
        [x+1.2,y+3,z,.4],[x+1.25,y+4.65,z,.05]],s,8);
      if(i%2===0)valve.oval(shine("#ffc66d",.55),[s*13,-1.95,z*.8],[.81,.81,.81]);
    }
    return valve.close();
  });

  // Both ends descend beneath the tabletop. The hinge bridges the
  // two shoots, with enough room above for the fly to land.
  const route=new CatmullRomCurve3([
    [-16,-52,-126],[-12,-29,-110],[-8,-10,-80],[0,2,-46],
    [0,0,-16],[0,0,0],[0,0,16],[-3,7,32],[-12,19,53],
    [-9,7,76],[-7,-10,93],[-6,-30,108],[-6,-52,124]
  ].map(v=>new Vector3(...v)));
  route.arcLengthDivisions=240;
  const length=route.getLength();
  const middle=route.getLengths(240)[100];
  const shoot=(lo:number,hi:number)=>stock.sweep("#46765b",
    Array.from({length:25},(_,i):[number,number,number,number]=>{
      const v=route.getPointAt((lo+(hi-lo)*i/24)/length);
      return [v.x,v.y,v.z,1.65];
    }),1,12,[1,0,0],2);
  shoot(0,middle-12);
  shoot(middle+12,length);
  stock.sweep("#46765b",[[12,-29,50,4],[7,-3,53,3],[3,17,53,2.5],
    [0,30,50,2.2]],1,12,[1,0,0],5);
  for(let i=0;i<7;i++){
    const s=i%2?1:-1,h=-18+i*6,z=52+i%2,base=10-i;
    stock.sweep(i%3?"#548b70":"#96b567",[[base,h,z,.5,.3],[6+s*9,h+5,z,5,1],
      [6+s*16,h+6,z-4,6,1.2],[6+s*22,h+3,z-11,.1,.1]],1,12,[0,1,0]);
    stock.line("#becd78",[[base,h,z],[6+s*9,h+6,z],[6+s*16,h+7,z-4],[6+s*22,h+3,z-11]],.31);
  }
  for(let i=0;i<9;i++){
    const a=i*tau/9,r=11+2*cos(a*3);
    stock.oval(i%2?"#f597a6":"#ffe3c2",[r*sin(a),32,51+r*cos(a)],[4.7,1.4,9],[-.27,a,0]);
    stock.oval(shine("#ffb756",.65),[5*sin(a),35,51+5*cos(a)],[1.32,2,1.32]);
  }
  stock.oval("#bf673e",[0,32,51],[7,3,7]);
  stock.close();
  const pearl=stock.branch("Transmutation dew",[0,10,0]);
  pearl.oval(shine("#ffcb8e",.86),[0,0,0],[2,2,2]);
  pearl.close();
  const fly=stock.branch("Jewel fly");
  fly.oval("#1f393d",[0,0,-2],[2.1,2,3.4]);
  fly.oval("#327c79",[0,0,1],[2.25,2,2.3]);
  const wings=[-1,1].map(s=>{
    fly.oval("#ac394f",[s*1.15,.42,3],[1.25,1.46,1.36]);
    for(let i=-1;i<=1;i++)fly.line("#402842",[[s,0,i],[s*2,-1,i*2],[s*2.4,-3,i*3]],.21);
    const wing=fly.branch("Veined wing",[s,1,1]);
    wing.oval("#a5dce2",[s*3.4,0,-2],[4.6,.26,1.7],[0,s*.54,0]);
    wing.line("#56898e",[[0,0,0],[s*4,.28,-2],[s*7,0,-4]],.14);
    return wing.close();
  });
  fly.close();
  const body=Array.from({length:8},(_,i)=>{
    const segment=stock.branch(i?"Prolegs":"Silkworm");
    const r=i===0?2.85:2.64-.12*Math.max(0,i-4);
    segment.oval(i===0?"#643852":i%2?"#9bdd67":"#d6ec78",[0,0,0],[r,r,2.55]);
    for(const s of [-1,1]){
      segment.oval(i?"#426b59":"#201d32",[s*r*.79,.72,i?0:1.2],[.64,.7,.71]);
      if(i)segment.oval("#a46449",[s*1.36,-2,0],[.66,1,.88]);
      else segment.line("#76394e",[[s,1,1],[s*1.5,2,3],[s*1.8,2,4]],.25);
    }
    return segment.close();
  });
  return (story:number)=>{
    const t=story%180;
    const close=ease((t-6)/.53)*(1-ease((t-152)/5));
    const part=ease((t-131)/3);
    jaws.forEach((jaw,i)=>jaw.rotation.z=(2*i-1)*(.26+close*(1.47-.26-.33*part)));
    const approach=1-ease(t/5.7),fold=ease((t-5.5)/.65);
    const size=ease(t/.8)*(1-ease((t-6.25)/.36));
    const glow=ease((t-6.18)/.4)*(1-ease((t-134)/.88));
    pearl.bone.scale.setScalar(glow*(1+.17*sin(t*3)));
    pearl.bone.visible=glow>0;
    fly.bone.visible=size>0;
    fly.bone.scale.setScalar(size);
    fly.bone.position.set(approach*18*sin(t*2),10+approach*(31+6*sin(t*4)),-69*approach);
    wings.forEach((wing,i)=>{
      wing.rotation.set(0,(2*i-1)*fold*.88,(2*i-1)*(.35+.76*sin(t*31))*(1-fold),"ZYX");
    });
    // Cross the loop seam mid-stride. The tail clears the hinge
    // before the snap and stays tucked inside until the valves part.
    const clock=t>=160?t-180:t;
    const enter=ease((clock+17)/22.6),leave=ease((clock-134)/23);
    const travel=enter*(1-enter)+leave*(1-leave);
    const head=(middle+9)*enter+(length-middle-9)*leave;
    body.forEach((bone,i)=>{
      const phase=clock*tau-i*1.2;
      const d=head-i*2.62+travel*1.6*sin(phase);
      const u=Math.max(0,Math.min(1,d/length));
      const tangent=route.getTangentAt(u);
      const pitch=-Math.asin(tangent.y);
      const yaw=Math.atan2(tangent.x,tangent.z);
      bone.rotation.set(pitch,yaw,0,"YXZ");
      bone.position.set(0,4.25+travel*(1+cos(phase)),0)
        .applyQuaternion(bone.quaternion).add(route.getPointAt(u));
    });
  };
}
