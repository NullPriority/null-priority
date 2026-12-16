import {InstancedMesh, MeshBasicMaterial, Object3D, SphereGeometry} from "three";
import {Sculpt, enamel, gold, ink, joint, metal, shine, sides, tau} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const {sin, cos, PI} = Math;
function ease(t:number, a:number, b:number) {
  const u=Math.max(0,Math.min(1,(t-a)/(b-a)));
  return u*u*(3-2*u);
}

function puffballs(set:LivingSet){
  const sockets=[[26,-280,7],[31,-236,8],[27,-201,10],[30,-169,6]];
  const bed=new Sculpt(joint(set.root,"Spore bed"),enamel(),"small");
  const glow=shine("#9affda",.7);
  const colony=sockets.map(([x,z,r],i)=>{
    bed.oval("#29423f",[x,.6,z],[r,2,r*.91],undefined,10,5);
    const stalk=bed.branch("Fluted stipe",[x,1,z]);
    const h=r*1.65;
    stalk.loft("#b69dbe",[[0,4,4],[3,3,3],[h*.6,1.7,1.7],[h,3,3]],
      undefined,u=>.78+.18*cos(u*tau*6),18,2);
    const fruit=bed.branch("Pear puffball",[x,1+h,z]);
    fruit.loft(i%2?"#895e96":"#714f91",[
      [-2,2,2],[0,r*.82,r*.82],[r*.46,r,r],[r,r*.7,r*.7],[r*1.28,2,2],
      [r*1.18,1.5,1.5],[r*.9,.1,.1]],undefined,
      (u,v)=>.66+.34*v+.12*sin(u*tau*8),32,2);
    fruit.bezel(glow,[0,r*1.27,0],1.95,1.95,.55,[PI/2,0,0],16);
    for(let n=0;n<12;n++){
      const a=n*tau/12;
      fruit.oval(n%3?glow:"#e6afa0",[r*.934*cos(a),r*.7,r*.934*sin(a)],
        [.74,.98,.74],undefined,6,4);
    }
    return {stem:stalk.close(),cap:fruit.close(),x,z,r,h};
  });
  bed.close();
  const count=10;
  const spores=new InstancedMesh(new SphereGeometry(1,7,5),
    new MeshBasicMaterial({color:"#afffd9"}),count*colony.length);
  spores.raycast=()=>{};
  spores.frustumCulled=false;
  set.root.add(spores);
  const point=new Object3D();
  return (story:number)=>{
    let used=0;
    colony.forEach(({stem,cap,x,z,r,h},i)=>{
      // Leading seed lands 1.6 seconds after release on the next dormant crown.
      const t=(story+16-i*3)%16;
      const rise=ease(t,0,1.35)-ease(t,3.4,5.8);
      const squeeze=ease(t,1,1.4)-ease(t,1.4,1.96);
      stem.scale.y=.24+.76*rise;
      cap.position.y=1+h*stem.scale.y;
      const width=.48+.52*rise+.07*squeeze;
      cap.scale.set(width,.56+.44*rise-.19*squeeze,width);
      const next=colony[i+1];
      for(let n=0;n<count;n++){
        const u=(t-1.4-n*.045)/(1.6+n*.076);
        if(u<=0||u>=1)continue;
        const arc=4*u*(1-u), a=n*2.4;
        const start=cap.position.y+r*1.27*cap.scale.y;
        const end=next?1+next.h*.24+next.r*1.27*.56:26;
        point.position.set(x+((next?.x??23)-x)*u+arc*6*sin(a),
          start+(end-start)*u+arc*(19+n*1.7),
          z+((next?.z??-149)-z)*u+arc*5*sin(a*.7));
        point.scale.setScalar((n ? .94 : 1.65)*ease(u,0,.11)*(1-ease(u,n ? .48 : .9,n ? .86 : 1)));
        point.updateMatrix();
        spores.setMatrixAt(used++,point.matrix);
      }
    });
    spores.count=used;
    spores.instanceMatrix.needsUpdate=true;
  };
}

export function enrich(set:LivingSet):void {
  const bloom=puffballs(set);
  const fly=joint(set.root,"Fen darner");
  const body=new Sculpt(fly,enamel(),"small");
  const shell=metal("#175264"), stripe=shine("#64f7cd",.57);
  body.oval(shell,[0,0,0],[3.1,2.7,4.6]);
  body.oval(ink,[0,.35,4.8],[3.6,2.1,2.1]);
  for(const side of sides){
    body.oval(stripe,[side*2,.75,5],[1.85,1.95,1.65]);
    body.oval(gold,[side*1.6,2,0],[.52,.52,3]);
    for(const z of [-2,0,2]){
      body.line(ink,[[1,-1,z],[3.6,-2,z],[2.4,-5,z*1.35]],.34,side,5,1);
    }
  }
  for(let i=0;i<8;i++){
    const r=1.55-i*.09;
    body.oval(i===7?stripe:shell,[0,.2*i,-4-i*2.3],[r,r,1.7],[.086,0,0],8,5);
    body.oval(i%3?stripe:gold,[0,.2*i,-4.6-i*2.3],[r,r,.48],undefined,8,4);
  }
  const wings=sides.map(side=>{
    const wing=body.branch("Veined wings",[side*2,1,0]);
    for(const row of sides){
      const len=row===1?22:19;
      const width=row===1?2.7:3.1;
      wing.oval(shine(row===1?"#86ded8":"#5897af",.24),
        [side*len*.5,0,row*3.8],[len*.525,.43,width],[0,-side*row*.22,0],14,6);
      wing.line(shell,[[0,.1,row],[len*.48,.42,row*3.8],[len,.1,row*6]],.32,side,5);
      wing.oval(gold,[side*len*.87,.35,row*5.6],[1.45,.25,.65],undefined,7,4);
    }
    wing.close();
    return wing.bone;
  });
  body.close();
  const base=set.pose;
  set.ambient=true;
  set.pose=(time,kind,p,story=0,turn)=>{
    base(time,kind,p,story,turn);
    bloom(story);
    const t=story%9;
    const beat=ease(t,.15,.85)-ease(t,7.65,8.45);
    const lift=ease(t,.45,1.45)-ease(t,6.95,7.95);
    const run=ease(t,1.05,3.45)-ease(t,4.1,6.55);
    const yaw=ease(t,3,4.55)+ease(t,6,7.45);
    const phase=t*tau/9;
    // Fourth positive-z cap in livingCanopy. Rise clear before banking,
    // then brake above the same crown before dropping onto the feet.
    fly.position.set(3.69+lift*(8*sin(phase*2)-3),
      37+lift*(19+3*sin(phase*3)),130.2+103*run);
    fly.rotation.set(.14*lift*sin(phase*4),PI*yaw+.25*lift*sin(phase*2),
      -.24*lift*sin(PI*yaw),"YXZ");
    const twitch=kind==="touch"?.19*sin(PI*p)**2:0;
    wings.forEach((wing,i)=>{
      wing.rotation.z=sides[i]*(.17+twitch+beat*(.23+.58*sin(t*31)));
    });
  };
  set.pose(0,"rest",0);
}
