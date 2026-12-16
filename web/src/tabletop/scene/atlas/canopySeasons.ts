import {Group, InstancedMesh, Mesh, Object3D, Vector3, type MeshStandardMaterial} from "three";
import {Sculpt, gold, ink, shine, sides, tau, type V} from "../characters/sculpt";
import type {LivingCue} from "./livingTypes";

const {abs,sin,cos,min,max,PI}=Math;
const ease=(u:number)=>{
  const t=min(1,max(0,u));
  return t*t*(3-2*t);
};
type Garden = "grove"|"maple"|"sakura"|"hive"|"rose"|"fen"|"dune";

// A single repeated piece for each habitat. Local +Z is forward on flying
// bodies. Folded planes share a crease so they read from either shore.
function ornament(garden:Garden, m:Sculpt){
  switch(garden){
    case "grove":
      for(const s of sides){
        m.sweep("#80ba49",[[0,0,0,.4],[3,1,-2,2.6,.84],[6,3,-4,2,.7],[8,4,-6,.04]],s,5,[0,1,0],1);
        m.line("#d4ee7b",[[0,.7,0],[4,2,-3],[8,4,-6]],.32,s,4,1);
      }
      m.oval(shine("#edff8e"),[0,1.5,0],[1.9,2.3,1.9],undefined,6,4);
      break;
    case "maple":
      // Twinned samaras. Offset the lamina so each pair autorotates
      // about the heavy seeds rather than the centre of its silhouette.
      for(const s of sides){
        m.oval("#f09b29",[s,0,0],[1.8,1.7,2.1],undefined,6,4);
        m.sweep(s>0?"#ffbc41":"#c94520",[[1,0,0,1],[4,0,-3,2,.6],[8,2,-7,2.8,.5],[11,4,-9,.1]],s,5,[0,1,0],1);
        m.line(gold,[[1,.4,0],[6,1,-3],[11,4,-9]],.39,s,4,1);
      }
      break;
    case "sakura":
      m.sweep("#f5ccbf",[[0,3,-10,.1],[0,0,0,2.8],[0,1,4,1],[0,5,6,1],[0,4,9,.05]],1,4,[0,1,0],1);
      for(const s of sides){
        m.sweep("#ffebde",[[0,0,0,4,.6],[4,1,-1,4,.4],[11,6,-5,.02]],s,4,[0,1,0],1);
        m.line("#cb5373",[[1,1,2],[5,2,1],[11,6,-5]],.48,s,4,1);
      }
      break;
    case "fen":
      m.oval(shine("#8cf8cf"),[0,0,0],[2.1,2.9,2.1],undefined,7,4);
      for(let j=0;j<3;j++){
        const a=j*tau/3;
        m.sweep("#b49ae7",[[0,0,0,.86],[3*sin(a),-3,3*cos(a),.63],[sin(a),-7,2*cos(a),.1]],1,4,[0,0,1],1);
      }
      break;
    case "hive":
      m.oval(ink,[0,0,0],[2.5,2.6,4],undefined,7,5);
      for(const s of sides){
        m.oval("#ffac19",[0,0,s*1.3],[2.6,2.7,.9],undefined,6,4);
        m.oval("#fff1bd",[s*3.8,1,0],[4,.56,2],[0,-s*.53,s*.26],6,4);
        m.oval(shine("#ffd048"),[s*2,0,-2],[1.5,1.6,1.6],undefined,5,3);
      }
      break;
    case "rose":
      m.sweep(shine("#e95b95",.34),[[0,0,0,.1],[0,1,4,2,.9],[0,3,9,3,.8],[0,6,14,.04]],1,5,[0,1,0],1);
      for(const s of sides)m.line(gold,[[0,0,0],[3,3,9],[0,6,14]],.48,s,4,1);
      m.oval(shine("#fff2ac"),[0,4,9],[1.3,1,1.3],undefined,5,3);
      break;
    case "dune":
      m.gem(shine("#74fbe1"),[0,0,0],[3,3,3],0,5);
      for(let j=0;j<4;j++){
        const a=j*PI/2;
        m.sweep(gold,[[0,0,0,1.45],[6*sin(a),0,6*cos(a),.08]],1,4,[0,1,0],1);
      }
      break;
  }
}

export function canopySeasons(root:Group,material:MeshStandardMaterial,garden:Garden,sites:V[]){
  const shape=new Sculpt(new Group(),material,"small");
  ornament(garden,shape);
  const joints=new InstancedMesh((shape.close().children[0] as Mesh).geometry,material,48);
  root.add(joints);
  const filaments=garden==="grove"||garden==="dune"||garden==="fen";
  const thread=new Sculpt(new Group(),material,"small");
  if(filaments)thread.sweep(garden==="grove"?"#9ec641":shine(garden==="dune"?"#ffdd78":"#79ceff",.65),
    [[0,0,0,1],[0,0,1,.82]],1,5,[0,1,0],1);
  const links=filaments?new InstancedMesh((thread.close().children[0] as Mesh).geometry,material,48):undefined;
  if(links)root.add(links);
  for(const mesh of [joints,links])if(mesh){
    mesh.raycast=()=>undefined;
    mesh.frustumCulled=false;
  }
  const bone=new Object3D(),last=new Vector3(),next=new Vector3(),axis=new Vector3(0,0,1);
  let count=0,segments=0;
  function place(x:number,y:number,z:number,yaw:number,pitch:number,roll:number,size:number){
    if(size<.015)return;
    bone.position.set(x,y,z);
    bone.rotation.set(pitch,yaw,roll,"YXZ");
    bone.scale.setScalar(size);
    bone.updateMatrix();
    joints.setMatrixAt(count++,bone.matrix);
  }
  function connect(x:number,y:number,z:number,r:number){
    if(!links)return;
    next.set(x,y,z).sub(last);
    const d=next.length();
    if(d>.05&&r>.02){
      bone.position.copy(last);
      bone.quaternion.setFromUnitVectors(axis,next.normalize());
      bone.scale.set(r,r,d);
      bone.updateMatrix();
      links.setMatrixAt(segments++,bone.matrix);
    }
    last.set(x,y,z);
  }

  // The bank grows from its central socket. Its mature colour ebbs more
  // slowly than a gesture, and the cycle closes at the same dormant pose.
  return (kind:LivingCue,p:number,story:number,turn:number)=>{
    const season=.5-.5*cos(tau*story/960);
    const mature=ease(season*1.45);
    const active=kind==="touch"||kind==="visitor";
    const sign=turn%2?1:-1;
    const phase=turn*.87;
    count=segments=0;
    for(const [i,[x,y,z]] of sites.entries()){
      const bud=ease(1.65*season-abs(z)/340);
      const pulse=active?sin(PI*ease((p-abs(z)*.0008)/.74)):0;
      // Only fixed socket data is used for resting features, so a change
      // of turn cannot cause the garden to swap sides between visits.
      place(x,y+(garden==="fen"?14:7),z,i*2.4,-.33-.64*pulse,0,(.55*bud+.31*pulse)*(i%3?.82:1));
    }
    if(active){
      const travel=ease((p-.05)/.84);
      const amount=sin(PI*p)**2;
      if(filaments){
        for(const s of sides){
          last.set(0,10,s*33);
          for(let j=0;j<14;j++){
            const progress=(j+1)/14;
            const u=ease((p-progress*.29)/.31)*(1-ease((p-.66-(1-progress)*.24)/.1));
            const t=phase+s*j*.93+sign*travel*tau;
            const z=s*(33+progress*(112+122*mature)*(.7+.3*u));
            const x=garden==="dune"?18*cos(phase+j*2.4):17*sin(t);
            const y=13+u*(14+6*cos(t));
            connect(x,y,z,u*(garden==="grove"?1.65:.61));
            place(x,y,z,t,-.21,.1*sin(t),u*(.74+.39*mature));
          }
        }
      }else if(garden==="rose"){
        // Eight vanes open from each thorn, iris out and fold back.
        for(const s of sides)for(let j=0;j<8;j++){
          const a=j*PI/4+phase+sign*travel*2;
          const r=1.5*amount;
          place(r*sin(a),21+amount*6,s*(48+31*mature)+r*cos(a),a,-1.15*(1-amount),.32*sin(a),amount*1.38);
        }
      }else{
        for(let j=0;j<16;j++){
          const u=ease((p-.014*j)/.79);
          const lift=sin(PI*u);
          const a=j*2.4+phase+sign*tau*u;
          const side=j%2?1:-1;
          if(garden==="hive"){
            const [x,y,z]=sites[(j*7+turn)%sites.length];
            // Scouts lift from the queen's wings, settle onto the comb,
            // then return by a banking route with full pollen baskets.
            const f=sin(PI*u)**2;
            place(x*f+9*sin(2*a),17+(y-12)*f+13*abs(sin(tau*u)),z*f,
              (z<0?PI:0)+PI*ease((u-.4)/.2)+.23*sin(a),.2*sin(a),.51*cos(a),lift*(.7+.28*mature));
          }else if(garden==="sakura"){
            const f=sin(PI*u);
            place(17*sin(a),22+9*f+3*cos(a),side*(28+f*(54+138*mature)*(.4+j/26)+j*2),
              (side<0?PI:0)+PI*ease((u-.38)/.24),.3*sin(tau*u),.49*cos(a),lift*(.72+.30*mature));
          }else{
            place(16*cos(a*2),15+18*lift,side*(34+u*(111+137*mature)),a*4,.43*cos(a),.55*sin(a),lift*.89);
          }
        }
      }
    }
    joints.count=count;
    joints.visible=count>0;
    if(count)joints.instanceMatrix.needsUpdate=true;
    if(links){
      links.count=segments;
      links.visible=segments>0;
      if(segments)links.instanceMatrix.needsUpdate=true;
    }
    return season;
  };
}
