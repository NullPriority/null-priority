import type {Group} from "three";
import type {Figure} from "../../motion/figureCatalog";
import {enamel,gold,joint,Sculpt,shine,sides,silver,tau,type FigureDetail,type V} from "./sculpt";
import {perform,type Rig} from "./motion";
import {guideWrist} from "./motion/rig";
import {ease} from "../atlas/ease.ts";

// Most scenes use only the original skeleton. The four extensions below
// inherit the moving bone's transform even as the neck or jaw turns.
// Each starts at the surface of an existing tine, horn, mouth or stem.
export function buildCameo(root:Group,id:Figure,detail:FigureDetail){
  const anchor=id==="sprout"?"fringe":id==="drake"?"jaw":"anatomy-face";
  const set=joint(root.getObjectByName(anchor) as Group,"hidden-hour");
  set.visible=false;
  if(id!=="hart"&&id!=="drake"&&id!=="sprout"&&id!=="ram")return set;
  const material=enamel();
  const branch=(origin:V)=>new Sculpt(joint(set,"keepsake",origin),material,detail);
  if(id==="hart"){
    for(const s of sides){
      for(const [x,y,z,angle] of [[.203,.414,-.023,.43],[.316,.475,-.052,-.13],[.419,.442,-.081,-.63],[.46,.317,-.08,-1.26]]){
        const bud=branch([s*x,y,z]);
        bud.bone.rotation.z=s*angle;
        bud.sweep(silver,[[0,-.008,0,.009],[0,.041,0,.016],[0,.149,0,.001]]);
        for(const sign of sides){
          bud.sweep(shine("#6be8ff"),[[0,.035,0,.009],[.039,.073,0,.014],[.054,.103,0,.001]],sign);
        }
        bud.close();
      }
    }
  }else if(id==="ram"){
    for(const s of sides){
      const coil=branch([s*.336,.016,.168]);
      // Grow a second spiral from the end of each curled horn.
      const path=Array.from({length:25},(_,i)=>{
        const a=i*.374,r=.066-i*.0023;
        return [s*r*Math.sin(a),r*Math.cos(a)-.066,.004*i] as V;
      });
      coil.line(gold,path,.014);
      coil.line(shine("#f8a5ff"),path.map(([x,y,z])=>[x,y,z+.012]),.007);
      coil.gem(shine("#ffe3ff"),path[24],[.024,.036,.026]);
      coil.close();
    }
  }else if(id==="drake"){
    const flame=branch([0,-.018,.206]);
    for(const s of sides){
      flame.sweep(shine("#ff4f24"),[[0,0,0,.025],[.027,.029,.115,.056],[.059,.058,.237,.038],[.049,.147,.36,.001]],s,10,[0,1,0]);
    }
    flame.sweep(shine("#ffce45"),[[0,0,0,.043],[0,.009,.177,.066],[0,.051,.331,.048],[0,.144,.482,.001]],1,10,[0,1,0]);
    flame.close();
  }else{
    const bloom=branch([-.022,.187,-.017]);
    bloom.sweep("#89c93a",[[0,-.014,0,.014],[0,.054,.017,.016],[0,.111,.046,.011]]);
    for(let i=0;i<7;i++){
      const a=i*tau/7;
      bloom.oval("#fff6cb",[.061*Math.sin(a),.11+.061*Math.cos(a),.051],[.038,.062,.022],[0,0,-a],12,7);
    }
    bloom.oval(shine("#ff9c30"),[0,.11,.073],[.051,.051,.028]);
    bloom.close();
  }
  return set;
}

function eyes(rig:Rig,blink:number,focus=0){
  for(const eye of rig.eyes){
    if(eye.userData.closeLid){
      eye.userData.closeLid(Math.max(0,Math.min(1,blink)));
      eye.rotation.y=focus*(1-blink);
    }else eye.scale.y=1-.94*blink;
  }
}

export function playCameo(rig:Rig,t:number){
  const {id,head,torso,cameo}=rig;
  perform(rig,"idle",0);
  if(!cameo||t<=0||t>=1)return;
  const ramp=(start:number,end:number)=>ease((t-start)/(end-start));
  const pulse=(start:number,end:number)=>Math.sin(Math.PI*Math.max(0,Math.min(1,(t-start)/(end-start))))**2;
  const hold=(a:number,b:number,c:number,d:number)=>ramp(a,b)*(1-ramp(c,d));
  const awake=hold(.02,.25,.74,.985),cycle=tau*t;
  switch(id){
    case "keeper":{
      // The hood bows over the mark. The slash winds backwards, turns
      // edge-on twice, then locks back into the opening.
      const wind=ramp(.13,.82);
      head.rotation.x+=.285*awake-.141*pulse(.68,.98);
      torso.rotation.z-=.099*Math.sin(cycle);
      if(rig.glyph){
        rig.glyph.rotation.z=tau*wind-.54*pulse(.012,.32);
        rig.glyph.scale.x=1-.98*Math.sin(tau*wind)**2;
        rig.glyph.scale.y=1+.31*Math.sin(tau*wind)**2;
      }
      break;
    }
    case "rook":{
      // The plume droops with the helmet and whips past the head when
      // the knight catches himself nodding off on watch.
      const doze=hold(.05,.49,.604,.73),snap=pulse(.599,.806);
      torso.rotation.x+=.213*doze-.095*snap;
      head.rotation.x+=.391*doze-.302*snap+.091*pulse(.779,.91);
      head.rotation.z-=.217*doze;
      for(const plume of rig.fringe){
        plume.rotation.x-=.83*doze-.691*pulse(.657,.845);
        plume.rotation.z+=.621*doze+.311*Math.sin(7*cycle)*pulse(.665,.97);
      }
      for(const arm of rig.arms)arm.mantle.rotation.z+=arm.s*.27*snap;
      eyes(rig,hold(.23,.35,.607,.657)+pulse(.771,.832));
      break;
    }
    case "golem":{
      // The two existing satellites turn in the vault's bearings. The
      // cheek blocks open like doors to expose the rocking heartstone.
      const turn=tau*ramp(.14,.85);
      for(const part of rig.stones){
        const side=part.userData.side;
        if(part.name==="satellite"){
          const crossing=Math.sin(.33+turn);
          part.position.set(side*.457*Math.cos(.33+turn),.417*crossing,
            -.168+awake*(.353+side*.096*crossing));
          part.rotation.z+=side*turn;
        }else if(part.name==="moonstone"){
          part.position.x+=side*.115*awake;
          part.rotation.z-=side*.547*awake;
        }else if(part.name==="astrolabe")part.rotation.z-=turn;
        else if(part.name==="heartstone"){
          part.rotation.y+=.46*Math.sin(2*turn);part.scale.setScalar(1+.25*awake);
        }
      }
      torso.position.y+=.042*awake;
      break;
    }
    case "goblin":{
      // A sound passes from ear to ear. The oversized ears fold in,
      // then recoil independently and shake the forelock loose.
      const first=hold(.03,.143,.268,.425),second=hold(.28,.416,.514,.671);
      const sneeze=pulse(.618,.785),recover=pulse(.749,.937);
      head.rotation.y+=.585*(first-second);
      head.rotation.z+=.312*(second-first);
      head.rotation.x+=.446*sneeze-.237*recover;
      torso.position.y-=.051*sneeze;
      for(const ear of rig.ears){
        const s=Math.sign(ear.position.x);
        ear.rotation.z+=s*(.817*(s>0?first:second)-.631*sneeze+.396*recover);
        ear.rotation.y-=s*.491*(s>0?first:second);
      }
      for(const lock of rig.fringe)lock.rotation.x+=.663*pulse(.685,.885);
      if(rig.jaw)rig.jaw.rotation.x+=.392*sneeze;
      eyes(rig,sneeze,.33*(first-second));
      break;
    }
    case "elf":{
      // Use Ilyra's real hand socket and finger rig. The spell rolls
      // from palm to fingertips, then closes back into her fist.
      const lift=hold(.012,.282,.708,.987),charge=hold(.207,.407,.59,.782);
      perform(rig,"hello",.312*lift);
      const hand=rig.arms.find(arm=>arm.s===1)!;
      hand.palm.rotation.z+=.386*charge*Math.sin(2*cycle);
      if(charge>0)guideWrist(hand);
      hand.curl.rotation.x=.39*(1-lift)+lift*(1.13-1.1*charge);
      hand.flex?.(hand.curl.rotation.x);
      if(rig.spell){
        rig.spell.visible=charge>0;
        rig.spell.position.set(.036*charge*Math.sin(3*cycle),.051+.124*charge,.031+.075*charge);
        rig.spell.scale.setScalar(.001+1.33*charge);
        rig.spell.rotation.set(.53*charge,2*tau*charge,cycle*2);
      }
      head.rotation.y+=.415*lift;head.rotation.x+=.123*lift;
      eyes(rig,pulse(.794,.869),.312*lift);
      break;
    }
    case "hart":{
      const bow=hold(.011,.247,.653,.962);
      head.rotation.x+=.277*bow;torso.rotation.x+=.082*bow;
      head.rotation.z+=.161*Math.sin(cycle)*bow;
      cameo.children.forEach((bud,i)=>{
        const offset=.042*(i%4);
        bud.scale.setScalar(hold(.12+offset,.37+offset,.71-offset,.927-offset));
      });
      eyes(rig,hold(.105,.188,.403,.504));
      break;
    }
    case "moth":{
      // Pivot both real wings around the thorax, enclosing the face
      // like a chrysalis, then unfold with three smaller wingbeats.
      const fold=hold(.06,.365,.522,.716),flutter=pulse(.571,.979);
      torso.position.y-=.079*fold;
      head.rotation.x+=.369*fold-.192*flutter;
      for(const wing of rig.wings){
        const s=Math.sign(wing.position.x);
        wing.rotation.y-=s*(1.91*fold+.491*flutter*Math.sin(7*cycle));
        wing.rotation.z+=s*.336*fold;
      }
      for(const ear of rig.ears)ear.rotation.z-=Math.sign(ear.position.x)*.674*fold;
      eyes(rig,hold(.193,.297,.538,.657));
      break;
    }
    case "drake":{
      const inhale=pulse(.022,.398),cough=pulse(.316,.571)+.73*pulse(.578,.815);
      torso.position.y+=.076*inhale-.039*cough;
      head.rotation.y+=.875*awake;
      head.rotation.x+=.257*cough-.315*inhale;
      if(rig.jaw)rig.jaw.rotation.x+=.38*cough;
      const flame=cameo.children[0];
      flame.scale.setScalar(cough);
      flame.rotation.x=-.816*cough;
      flame.rotation.z=.28*Math.sin(9*cycle);
      for(const wing of rig.wings)wing.rotation.z+=Math.sign(wing.position.x)*.39*cough;
      eyes(rig,cough);
      break;
    }
    case "ram":{
      const brace=hold(.013,.248,.722,.938);
      head.rotation.x+=.216*brace;
      head.rotation.z+=.273*brace*Math.sin(cycle*1.5);
      torso.rotation.z-=.09*brace*Math.sin(cycle*1.5);
      cameo.children.forEach((coil,i)=>{
        const curl=hold(.109+.079*i,.406+.088*i,.604+.049*i,.849+.058*i);
        coil.scale.setScalar(curl);
        coil.rotation.z=(1-curl)*(i?1:-1)*tau;
      });
      for(const arm of rig.arms)arm.upper.rotation.x-=.522*pulse(.56+.081*arm.s,.84+.081*arm.s);
      eyes(rig,.51*brace,.17*brace*Math.sin(2*cycle));
      break;
    }
    case "owl":{
      // Head checks behind one wing before the body catches up.
      const turn=hold(.079,.31,.38,.546)-.81*hold(.454,.619,.674,.872);
      head.rotation.y+=1.84*turn;
      head.rotation.z+=.343*pulse(.024,.234)-.432*pulse(.709,.969);
      torso.rotation.y+=.38*(pulse(.14,.564)-pulse(.51,.87));
      for(const arm of rig.arms)arm.upper.rotation.z+=arm.s*.537*pulse(.533,.896);
      eyes(rig,pulse(.072,.14)+pulse(.786,.85),.41*(pulse(.01,.232)-pulse(.57,.812)));
      break;
    }
    case "lynx":{
      // Knead with alternating forepaws, letting each shoulder take
      // the weight before gripping with the toes.
      perform(rig,"nice_play",.194*awake);
      head.rotation.x+=.28*awake;head.rotation.z+=.135*awake*Math.sin(3*cycle);
      for(const arm of rig.arms){
        const push=.5+.5*arm.s*Math.sin(3*cycle);
        arm.upper.rotation.x-=.321*push*awake;
        arm.palm.rotation.x+=.57*awake;
        guideWrist(arm);
        arm.curl.rotation.x+=1.12*push*awake;
        arm.flex?.(arm.curl.rotation.x);
      }
      torso.rotation.z+=.131*awake*Math.sin(3*cycle);
      eyes(rig,.73*awake);
      break;
    }
    case "fox":{
      // The brush sneaks up on the right. The fox tries to catch it,
      // misses, then follows the retreating tip with a suspicious eye.
      const chase=pulse(.21,.508)+.78*pulse(.516,.783);
      const wag=awake*Math.sin(2*cycle);
      for(const tail of rig.wings){
        tail.rotation.z-=.265*awake+.269*wag;
        tail.rotation.y-=1.093*chase;
      }
      torso.rotation.y+=.366*chase;
      head.rotation.y+=.656*awake+.331*chase;
      head.rotation.x+=.231*chase;head.rotation.z-=.215*wag;
      if(rig.jaw)rig.jaw.rotation.x+=.357*chase;
      for(const ear of rig.ears)ear.rotation.z-=Math.sign(ear.position.x)*.43*chase;
      eyes(rig,pulse(.404,.512)+pulse(.711,.807),.267*awake);
      break;
    }
    case "sprout":{
      const bend=pulse(.017,.271),spring=pulse(.178,.437);
      torso.position.y+=.061*spring-.044*bend;
      head.rotation.x+=.23*bend-.244*spring;
      head.rotation.z+=.153*awake*Math.sin(2*cycle);
      for(const stem of rig.fringe)stem.rotation.z+=.399*awake*Math.sin(2*cycle-.52);
      for(const ear of rig.ears)ear.rotation.z+=Math.sign(ear.position.x)*(.482*spring-.392*bend);
      cameo.children[0].scale.setScalar(hold(.196,.428,.656,.894));
      eyes(rig,bend+.68*pulse(.372,.541));
      break;
    }
    case "orrery":{
      // The ceramic plates become an iris. The core shuts like a
      // camera shutter and the two sets of teeth index in opposition.
      const close=hold(.157,.339,.553,.79),turn=tau*ramp(.309,.744);
      for(const part of rig.stones){
        if(part.name==="sun-ray"){
          const angle=part.userData.angle,sign=Math.cos(4*angle)>0?1:-1;
          const theta=angle+sign*turn;
          const radius=.077*awake-.153*close;
          part.position.set(-radius*Math.sin(theta),.02+radius*Math.cos(theta),.159*close+.048*sign*close);
          part.rotation.set(-.36*close,.273*sign*close,theta,"ZXY");
        }else if(part.name==="sun-eye")part.scale.setScalar(1-.924*close+.178*pulse(.719,.914));
        else if(part.name==="sun-ring")part.rotation.z-=turn;
      }
      head.position.y+=.071*awake;
      torso.rotation.z+=.094*awake*Math.sin(cycle);
      break;
    }
  }
  cameo.visible=true;
}
