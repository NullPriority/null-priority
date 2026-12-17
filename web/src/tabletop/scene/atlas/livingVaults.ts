import {chimeClock} from "./chimeClock";
import {discharge} from "./discharge";
import {foundry} from "./foundry";
import {bankEmbers} from "./bankEmbers";
import { Group, Mesh, Vector3 } from "three";
import { Sculpt, brass, enamel, gold, ink, metal, shine, sides, tau, type Paint, type V } from "../characters/sculpt";
import { worlds, type World } from "../worlds";
import type { LivingSet } from "./livingTypes";

const {sin,cos,PI}=Math;
const iron=metal("#43445a"), patina=metal("#397472"), flat:V=[PI/2,0,0];
const circle=(r:number,y:number,a:number):V=>[sin(a)*r,y,cos(a)*r];
type Motion=(story:number,power:number,phase:number,ash:number,turn:number)=>void;
function plate(m:Sculpt,p:Paint,x:number,y:number,z:number,w:number,d:number,h:number,a=0){
  m.loft(p,[[0,.94,.94],[.2,1,1],[.8,1,1],[1,.94,.94],[1,0,0]],(v,b,u)=>{
    const edge=(k:number)=>Math.sign(k)*Math.abs(k)**.31;
    const r=Math.hypot(v.x,v.z),i=edge(sin(b))*w*r,j=edge(cos(b))*d*r;
    v.set(x+i*cos(a)-j*sin(a),y+h*v.y,z+j*cos(a)+i*sin(a));
  },undefined,12,1);
}
function plinth(m:Sculpt,z:number,r:number){
  m.loft(ink,[[.2,r,r,z],[2,r*.97,r*.97,z],[5,r*.8,r*.8,z],[6,0,0,z]],undefined,undefined,16,1);
  m.bezel(brass,[0,4,z],r*.86,r*.86,1.5,flat,18);
}

// Leaf through a hinged illuminated manuscript, with independent leaves catching up.
function archive(m:Sculpt):Motion{
  for(const [i,z] of [-215,-173,122,165,203].entries()){
    const a=.29*sin(i*7+2),x=8*cos(i*3);
    for(let j=0;j<2+i%2;j++){
      const y=j*7,cover=["#893730",patina,"#503156"][(i+j)%3];
      plate(m,cover,x,y,z,18,21,7,a+j*.09);
      plate(m,"#ceac72",x,y+1,z,18.4,21.4,5,a+j*.09);
    }
    m.bezel(gold,[x,(2+i%2)*7,z],7,11,.85,flat,16);
  }
  plate(m,brass,0,0,0,32,42,5);
  plate(m,"#692624",0,4,0,30,39,3);
  m.branch("scribe").close();
  return ()=>{};
}

function ramp(x:number){
  const u=Math.max(0,Math.min(1,x));
  return u*u*(3-2*u);
}

function conductors(m:Sculpt,light:Paint):Motion{
  const arc=discharge(m.bone,[[-14,36,-150],[14,36,-40],[-14,36,40],[14,36,150]],"#568dff");
  for(const s of sides){
    for(const z of [s*54,s*164]){
      plinth(m,z,21);
      m.loft(patina,[[5,15,15,z],[13,9,9,z],[28,6,6,z],[31,1,1,z]],undefined,undefined,12,1);
      for(let i=0;i<4;i++)m.bezel(brass,[0,10+i*5,z],12-i,12-i,1.6,flat,14);
      for(const k of sides){
        m.sweep(gold,[[5,21,z,4],[17,28,z,2],[14,36,z-s*14,.6]],k,7);
        m.gem(light,[k*14,36,z-s*14],[3,4,3]);
      }
    }
  }
  const charge=m.branch("induction rings");
  for(const d of [-164,-54,54,164]){
    charge.bezel(light,[0,0,d],18,18,.9,flat,20);
    for(const k of sides)charge.gem(shine("#c7efff"),[k*18,0,d],[2,2,2]);
  }
  charge.close();
  return (t,e,p,ash,turn)=>{
    const story=t;
    const front=(story%14)/14;
    const lift=sin(PI*front)**4;
    charge.bone.position.y=10+21*lift;
    charge.bone.scale.x=.96+.1*lift*sin(front*tau*(1+turn%3));
    charge.bone.scale.z=.88+.12*lift;
    charge.bone.visible=ash<.15;
    arc(ash>.02 ? -1 : p>0 ? p*3.5-.32 : (story%14)-6.7);
  };
}

function tomb(m:Sculpt,light:Paint):Motion{
  const souls=m.branch("wisp procession");
  for(const s of sides){
    for(let i=0;i<5;i++){
      const x=14*sin(4*i),z=s*(89+i*24);
      plate(m,iron,x,0,z,14,10,5,-.2);
      plate(m,"#948b83",x,4,z,11,6,9,-.2);
      m.oval("#c5b5a1",[x,14,z],[8,6,7],undefined,9,6);
      for(const k of sides)m.oval(ink,[x+k*3,18,z+3],[2.3,1.8,2.5],undefined,7,4);
      souls.sweep(light,[[x,20,z,3],[x+2,25,z,2],[x-2,29,z-6,.1]],1,6);
    }
  }
  m.loft(iron,[[0,31,60],[11,28,57],[13,24,53],[13,20,49],[4,18,47]],undefined,undefined,8,1);
  m.oval(light,[0,6,0],[18,3,45]);
  const lid=m.branch("seal",[0,14,0]);
  plate(lid,"#656475",0,0,0,22,47,6);
  lid.bezel(brass,[0,6,0],18,40,1.6,flat,16);
  lid.gem(patina,[0,7,0],[11,5,25]);
  lid.bezel(gold,[0,12,0],6,10,1,flat,12);
  lid.close();souls.close();
  return ()=>{};
}

function heavens(m:Sculpt,w:World,light:Paint):Motion{
  const sun=w==="eclipse",saturn=w==="transit";
  plinth(m,0,31);
  const meteors=saturn?m.branch("meteor shower"):null;
  if(meteors){
    for(let i=0;i<8;i++){
      const x=sin(i*5)*20,z=53*i-195;
      meteors.sweep(i%2?light:shine("#96e1f5"),[[x-8,30,z-33,.05],[x,28,z,1.5]],1,6,[0,1,0],1);
      meteors.gem(light,[x,28,z],[2,2,4]);
    }
    meteors.close();
  }
  const mover=m.branch("epicycle",[0,20,0]);
  for(let i=0;i<28;i++){
    const z=(i%2?1:-1)*(60+i*5.5),x=sin(i*5.9+cos(i*1.2)*1.3)*19,r=3+i%5;
    if(sun){
      m.gem(i%3?brass:gold,[x,6,z],[r*.8,4,10],.1);
    }else if(saturn){
      m.gem(i%4?iron:"#836393",[x,8,z],[r,r*.72,r*1.6],i,5);
    }else{
      m.gem(i%4?gold:light,[x,6,z],[2,3,3]);
      if(i>=2&&i%7!==0)m.sweep(patina,[[sin((i-2)*5.9+cos((i-2)*1.2)*1.3)*19,5,z-Math.sign(z)*11,.75],[x,5,z,.75]],1,5,[0,1,0],1);
    }
  }
  if(sun){
    m.oval(shine("#f16d38"),[0,9,0],[20,6,20]);
    for(let i=0;i<22;i++){
      const a=tau*i/22;
      m.sweep(i%2?gold:brass,[[...circle(18,12,a),2.7],[...circle(i%2?25:34,12,a+.13),.1]],1,6,[0,1,0],1);
    }
    mover.oval(ink,[0,1,0],[18,7,18]);
    mover.bezel(light,[0,1,0],18,18,.8,flat);
  }else if(saturn){
    m.oval("#9673ba",[0,21,0],[17,16,17]);
    for(let i=-2;i<=2;i++)m.bezel(i%2?"#e09bd2":"#675587",[0,21+5*i,0],Math.sqrt(290-25*i*i),Math.sqrt(290-25*i*i),1,flat);
    for(let i=0;i<4;i++)mover.bezel(i===2?light:gold,[0,0,0],21+i*3,21+i*3,i===0?1.8:.8,flat);
    mover.oval(light,[25,0,12],[3,3,3]);
  }else{
    m.oval(shine("#ffc356"),[0,19,0],[9,10,9]);
    for(let i=0;i<3;i++){
      const r=15+i*6.8;
      mover.bezel(i===1?patina:gold,[0,0,0],r,r,1,[PI/2+i*.26,0,0]);
      mover.oval([light,brass,patina][i],[i===1?-r:r,0,0],[4+i,4+i,4+i]);
    }
  }
  mover.close();
  // Prominences at totality, the outer moon of the Reach and an
  // independently geared brass armature under the Astronomer's Eye.
  const orbit=m.branch("outer orbit",[0,sun?15:22,0]);
  if(sun){
    for(let i=0;i<12;i++){
      const a=tau*i/12;
      orbit.sweep(shine("#ff9042",.5),[[...circle(19,0,a),2],[...circle(28,2,a+.14),1.5],[...circle(31,1,a+.37),.1]],1,6,[0,1,0]);
    }
  }else{
    orbit.bezel(saturn?patina:brass,[0,0,0],29,29,1,flat,30);
    orbit.oval(saturn?"#b8dce5":light,[29,0,0],[5,5,5]);
    orbit.bezel(gold,[29,0,0],4,5,.7,flat,14);
  }
  orbit.close();
  return (t,event,p,ash,turn)=>{
    const story=t;
    const cycle=(story%24)/24;
    const phase=ramp((cycle-.62)/.38);
    const e=Math.max(event,sin(PI*phase));
    orbit.bone.rotation.order="YXZ";
    orbit.bone.rotation.y=-story*.32+turn*PI/6;
    orbit.bone.rotation.x=sun?0:.3+.38*sin(t*.25);
    orbit.bone.scale.setScalar(sun?.68+.32*e:1);
    if(meteors){
      meteors.bone.visible=e>.04;
      meteors.bone.position.z=176*((event>.04?p:phase)-.5);
      meteors.bone.scale.x=e;
    }
    if(sun)mover.bone.position.x=11*cos(story*.24)*(1-e)-9*event;
    else{
      mover.bone.rotation.order="YXZ";
      mover.bone.rotation.x=saturn?.49+.09*sin(t):.09+.095*e;
      mover.bone.rotation.y=t*(saturn?.18:.39)+tau*(p-sin(tau*p)/tau);
    }
  };
}

// Folded wings have a second hinge at the carpus. The primaries follow the
// shoulder on the downstroke and fold back during recovery.
function familiar(m:Sculpt,w:World,light:Paint):Motion{
  const bat=w==="crypt",owl=w==="library",moth=w==="eclipse"||w==="orrery",ray=w==="transit";
  const skin=bat?"#735481":owl?"#b17a54":ray?"#787fb9":w==="forge"?"#dd4521":w==="clock"?patina:"#395872";
  const body=m.branch("familiar");
  body.oval(skin,[0,0,0],moth?[3,4,15]:[8,6,14]);
  const head=body.branch("watch",[0,2,10]);
  head.oval(skin,[0,0,0],owl?[10,8,8]:[6,5,6]);
  if(!bat&&!moth&&!ray)head.sweep(gold,[[0,2,3,3],[0,2,8,2],[0,-1,10,.1]],1,7,[0,1,0]);
  for(const s of sides){
    if(owl)head.oval("#f3d9a3",[s*4,4,3],[4.7,4,4]);
    head.oval(ink,[s*4,owl?7:3,3],[2.3,2,2.5]);
    head.gem(light,[s*4,owl?9:5,4],[1.4,1.2,1.6]);
    if(bat||owl||moth)head.sweep(skin,[[4,1,1,moth?1:3],[8,5,3,moth?.7:2],[11,7,moth?14:4,.1]],s,7);
  }
  head.close();
  if(w==="clock"){
    body.bezel(gold,[0,5,0],6,9,1,flat,14);
    for(let i=-1;i<=1;i++)body.gem(gold,[0,6,i*5],[3,2,2]);
  }
  const tail=body.branch("rudder",[0,0,-9]);
  for(const s of sides)tail.sweep(skin,[[0,0,0,4],[2,0,-10,3],[ray?1:7,1,ray?-35:-21,.1]],s,7,[0,1,0]);
  tail.close();
  const wings=sides.map(s=>{
    const wing=body.branch("shoulder",[4*s,1,5]);
    wing.sweep(skin,[[0,0,0,3,6],[6,2,1,3,9],[13,0,3,2,6]],s,9);
    const hand=wing.branch("fan",[s*11,0,2]);
    if(bat||ray||moth){
      hand.grid(moth?"#a6517b":skin,16,8,(u,v)=>{
        const taper=Math.pow(1-u,.65);
        const span=(moth?25:20)*taper*(1-.13*Math.abs(sin(u*4*PI)));
        return new Vector3(s*(14*u-3*v),3*sin(u*PI)-2*sin(v*PI),4*u+3*sin(u*PI)-v*span);
      },(u,v)=>.85+.22*cos(u*8*PI)+v*.28,false);
      hand.sweep(moth?gold:skin,[[0,0,0,2],[7,3,5,1.6],[14,0,4,.1]],s,6);
      if(moth){
        hand.oval(ink,[s*5,2,-4],[4,1,6]);
        hand.bezel(gold,[s*5,3,-4],3,4,.7,flat,12);
        hand.gem(light,[s*5,3,-4],[2,1,2]);
      }
    }else for(let i=0;i<7;i++){
      hand.sweep(i%2?skin:iron,[[0,0,0,1,3],[7-i,2,-i*1.9,1.4,3],[15-i*2.8,0,-3-i*3,.1]],s,6);
      hand.sweep(i%3?gold:light,[[6-i,3,-i*1.9,.8],[12-i*2.5,1,-3-i*3,.1]],s,5);
    }
    return {s,wing:wing.close(),hand:hand.close()};
  });
  body.close();
  return (t,e,p)=>{
    const lift=e*e,beat=t*(ray?2:6)+p*12;
    body.bone.position.set(3*e*sin(t),(ray?22:19)+(owl?33:18)*Math.min(1,5*lift)+1.3*sin(beat-.8)-4*sin(PI*Math.min(1,p*7)), -246+(w==='storm'?143:169)*lift);
    body.bone.rotation.x=.08*sin(beat)-.24*sin(tau*p);
    head.bone.rotation.y=.49*sin(t*1.4)+.34*cos(t*2);
    tail.bone.rotation.x=(ray?.13:.27)*sin(beat-1.2);
    for(const {s,wing,hand} of wings){
      wing.rotation.z=s*(.16+.48*e*sin(beat));
      wing.rotation.y=s*((ray||moth||bat?.45:.9)*(1-e));
      hand.rotation.z=s*(.24*sin(beat-.8)-.12);
      hand.rotation.y=s*(.41-.33*e+.19*cos(beat));
    }
  };
}

export function livingVaults(world:World):LivingSet{
  const root=new Group();
  const stage=new Group();
  stage.scale.y=.74;
  root.add(stage);
  root.name="vault-"+world;
  const m=new Sculpt(stage,enamel(),"small"),light=shine(worlds[world].fire);
  const mechanism=world==="library"?archive(m):world==="forge"?foundry(m):
    world==="storm"?conductors(m,light):world==="crypt"?tomb(m,light):
    world==="clock"?chimeClock(m):heavens(m,world,light);
  if(world!=="forge")plinth(m,-246,20);
  const fly=world==="forge"||world==="crypt"?undefined:familiar(m,world,light);
  m.close();
  root.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});
  const hearth=world==="forge"?new Group():undefined;
  if(hearth){
    stage.add(hearth);
    hearth.position.set(0,10,-178);
  }
  const embers=hearth?bankEmbers(hearth,true):undefined;
  const pose:LivingSet["pose"]=(t,kind,p,story=t,turn=0)=>{
    embers?.(story,kind,p);
    if(kind==="rest")p=0;
    const e=sin(PI*p),ash=kind==="wrath"?Math.min(1,8*e):0;
    mechanism(story,e,p,ash,turn);
    fly?.(story,kind==="visitor"?e:e*.17,p,ash,turn);
  };
  pose(0,"rest",0);
  return {root,pose,ambient:true};
}
