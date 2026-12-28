import { Quaternion, Vector3 } from "three";
import { ease } from "../atlas/ease.ts";
import type { Arm } from "./body";
import type { Rig } from "./motion";

const inverse = new Quaternion(), local = new Quaternion();

export type Timing={
  name:string; time:number; a:number; late:number; prep:number; nod:number;
  swing:number; giggle:number; lead:number; side:number; hit:number; claps:number;
};
const pulse=(u:number)=>Math.sin(Math.max(0,Math.min(1,u))*Math.PI)**2;

function pointLimbs(arm:Arm, shoulder:number, out:number, elbow:number, span:number, tip:number, curl:number) {
  const {upper,lower,palm,s}=arm;
  upper.rotation.set(shoulder,0,out*s,"ZXY");
  lower.rotation.set(elbow,0,span*s,"ZXY");
  inverse.copy(lower.quaternion).invert();
  lower.quaternion.premultiply(local.copy(upper.quaternion).invert());
  palm.rotation.set(tip,.135*s,curl*s,"ZXY");
  palm.quaternion.premultiply(inverse);
}

// The bird's wing opens from the carpal joint, then the primaries follow.
// Its feathers stay on the same three linked sections throughout the fold.
function wingbeat(arm:Arm,p:Timing) {
  const {a,late,time,name,giggle,hit,prep,nod,swing}=p;
  const s=arm.s;
  const stroke=(.5+.5*Math.cos((time-.31)*Math.PI*5.1));
  let lift=0,bank=0,open=0;
  switch(name){
    case "hello": lift=s===1?.91*a:.24*a;bank=.17*swing*a;open=.74*lift;break;
    case "nice_play":lift=.34*a+.56*p.claps;open=.42*a+.46*p.claps;break;
    case "thanks":lift=.224*a;bank=-.08*nod;open=-.21*a;break;
    case "good_game":{
      // Dip the primaries to flank the breast, then unfurl on the way up.
      const bow=pulse((time-.133)/.703);
      lift=.386*a-.544*bow;open=.567*late-.95*bow;
      break;
    }
    case "taunt":lift=s===-1?.715*a:.31*a;open=.32*a;bank=.25*late*swing;break;
    case "laugh":lift=(.42+.175*giggle)*a;open=.31*late;break;
    case "surprise":lift=pulse(time/.83)*.83;open=.79*a;bank=.11*a;break;
    case "think":lift=(s===1?.22:.139)*a;bank=.069*a;open=.115*a;break;
    case "celebrate":lift=(.48+.59*stroke)*a;open=(.41+.53*stroke)*late;bank=.16*a;break;
    case "challenge": {
      const sweep=pulse((time-.188)/.39)+pulse((time-.492)/.386);
      lift=(s===1?.68:.21)*a+(s===1?.22:-.21)*sweep;
      open=.38*late+.37*sweep;bank=-.075*nod;
      break;
    }
    case "hit":lift=hit*(s===p.side?.24:.56);open=.41*hit;bank=-.13*hit;break;
  }
  // Fold the wing root closer to the sides between gestures.
  const drag=(late-a)*.24;
  const fold=1-(name==="hit"?.36*hit:Math.max(a,late));
  arm.upper.rotation.set(-.683+.379*lift,0,s*(1.192+1.081*lift+bank-.032*prep-(s>0?.492:.369)*fold),"ZXY");
  arm.lower.rotation.set(-.32+.191*lift,s*.065,s*(-.482+.174*open+drag+.103*fold));
  arm.palm.rotation.set(.138-.165*lift,s*.071,s*(-.683+.414*open+drag-.063*bank-.35*fold));
  arm.curl.rotation.x=.118*lift;
  arm.mantle.rotation.z=.182*s*lift;
  arm.socket.position.y=arm.anchor+.051*lift;
}

// Long forelegs have a carpus and fetlock. Weight shifts on the planted side,
// while the free hoof draws an arc or stamps down after a short suspension.
function foreleg(arm:Arm,p:Timing,rig:Rig) {
  const {name,a,late,prep,time,hit,nod,swing,giggle}=p;
  const stag=arm.id==="hart", free=arm.s===p.lead;
  const weight=stag?.91:1.11;
  const spring=pulse((time-.142)/.618);
  let paw=0,stride=0;
  switch(name) {
    case "hello":paw=free?a*(.85+.136*swing):.063*a;stride=.29*late;break;
    case "nice_play":paw=(free?.16:.07)*a+(free?.64:.43)*p.claps;stride=.103*late;break;
    case "thanks":paw=free?.24*late:.13*a;stride=-.205*a;break;
    case "good_game":paw=free?.326*a:.578*late;stride=.325*a;break;
    case "taunt":paw=free?a*(.67+.246*swing):.059*a;stride=.106*a;break;
    case "laugh":paw=a*(.34+.12*giggle)*(free?1:.63);stride=.16*late;break;
    case "surprise":paw=(free?.98:.69)*spring;stride=.341*a;break;
    case "think":paw=(free?.09:.47)*late;stride=-.134*late;break;
    case "celebrate":{
      if(stag){paw=(free?1:.63)*a;stride=.46*a;break;}
      const first=pulse((time-.122-(free?0:.028))/.475);
      const second=pulse((time-.446-(free?.021:0))/.436);
      paw=(free?1.11:.862)*first+(free?.9:1.116)*second+.15*late;
      stride=.45*(first+second)+.142*late;
      break;
    }
    case "challenge":{
      // Stamp with the lead hoof twice before settling the weight.
      const stamp=pulse((time-.082)/.402)+.82*pulse((time-.412)/.395);
      paw=free?.96*stamp:.128*spring;stride=(free?.323:.1)*late;
      break;
    }
    case "hit":paw=(arm.s===p.side?.28:.55)*hit;stride=.13*hit;break;
  }
  arm.socket.position.y=arm.anchor+.031*paw+.013*nod;
  arm.mantle.rotation.z=arm.s*.146*paw;
  // Compress into the existing stance on impact. Unfolding fully on the
  // short recoil swept both hooves out and back before the head settled.
  const rest=1-(name==="hit"?.28*hit:Math.max(a,late));
  // One foreleg bends under the chest. Its partner carries the weight,
  // slightly wider and closer to the viewer, with the hoof under the knee.
  // The elbow comes up first. Keep the hoof beyond the cheek silhouette,
  // tracing two smaller arcs from the carpus once the shoulder is raised.
  const wave=name==="hello"&&free?a:0;
  const sweep=Math.cos((time-.325)*Math.PI*7.12);
  const elbow=-1.021-1.556*paw+(free?.211:-.173)*rest;
  // At peak extension the hoof passes outside the curl of the horn.
  const clearHorn=!stag && name==="celebrate" ? Math.max(0,paw-.68)*.69 : 0;
  if(name==="hello"&&free){
    const gather=wave*(.97-.087*sweep);
    arm.socket.position.y+=.042*gather;
    pointLimbs(arm,(stag?-.716:-.808)-.92*gather+.055*prep-(free?.124:.036)*rest,
      (stag?-.047:.21)+.06*gather+(free?.083:-.114)*rest,-1.021-1.89*wave+.211*rest,
      (stag?-1.579:-1.675)+(.97+.32*sweep)*wave-.212*rest,
      .108-1.09*wave+.394*rest,.119-(.65-.42*sweep)*wave-.264*rest);
    arm.curl.rotation.x=.132+.317*gather;
    return;
  }
  pointLimbs(arm,(stag?-.716:-.808)-.25*paw+.055*prep-(free?.124:.036)*rest,
    (stag?-.047:.21)+stride*.866+clearHorn*.59+(free?.083:-.114)*rest,elbow,
    (stag?-1.579:-1.675)+(stag?1.077:1.276)*paw-clearHorn+(free?-.212:.154)*rest,
    .108-.931*paw+(free?.394:-.343)*rest,.119-.522*paw*weight-(free?.264:.049)*rest);
  arm.curl.rotation.x=.132+.294*paw;
  if(name==="challenge")plantHoof(rig,arm,time,free);
}

// The head and chest continue to turn over the planted hoof. Solve in
// chest space for a fixed toe in bust space, using the actual link lengths
// and a lateral pole to keep the carpus outside the breastplate.
const toe = new Vector3(), knee = new Vector3(), cannon = new Vector3();
const down = new Vector3(0,-1,0), across = new Vector3(1,0,0);
const upperTurn = new Quaternion(), lowerTurn = new Quaternion(), hoofTurn = new Quaternion();
function plantHoof({torso}:Rig,arm:Arm,time:number,free:boolean) {
  const hold=(a:number,b:number,c:number,d:number)=>ease((time-a)/(b-a))*ease((d-time)/(d-c));
  const weight=free ? hold(.31,.44,.477,.575)+hold(.621,.734,.797,.995) : hold(0,.17,.805,1);
  if(!weight)return;
  const {upper,lower,palm,curl,id,s,socket}=arm;
  const stag=id==="hart";
  const width=free?(stag?.355:.423):(stag?.174:.201);
  const depth=free?(stag?.427:.505):(stag?.49:.566);
  const toeCurl=.14;
  hoofTurn.setFromAxisAngle(across,-.42);
  toe.set(0,-.104,.05).applyAxisAngle(across,toeCurl).add(curl.position).applyQuaternion(hoofTurn);
  const frame=inverse.copy(torso.quaternion).invert();
  toe.negate().add(cannon.set(s*width,-.803,depth)).sub(torso.position)
    .applyQuaternion(frame).sub(socket.parent!.position).sub(socket.position);
  hoofTurn.premultiply(frame);
  const a=lower.position.length(), b=palm.position.length();
  const d=Math.min(toe.length(),a+b-.002);
  const along=(a*a-b*b+d*d)/(2*d);
  toe.normalize();
  knee.set(.78*s,-.49,0);
  knee.addScaledVector(toe,-knee.dot(toe)).normalize()
    .multiplyScalar(Math.sqrt(Math.max(0,a*a-along*along))).addScaledVector(toe,along);
  cannon.copy(toe).multiplyScalar(d).sub(knee).normalize();
  upperTurn.setFromUnitVectors(down,knee.normalize());
  lowerTurn.setFromUnitVectors(down,cannon);
  upper.quaternion.slerp(upperTurn,weight);
  lower.quaternion.slerp(local.copy(upperTurn).invert().multiply(lowerTurn),weight);
  palm.quaternion.slerp(lowerTurn.invert().multiply(hoofTurn),weight);
  curl.rotation.x+=(toeCurl-curl.rotation.x)*weight;
}

function claws(arm:Arm,p:Timing){
  const {a,late,name,hit,nod,lead,giggle,prep,swing}=p;
  const main=arm.s===lead;
  let snatch=0,fan=0;
  switch(name){
    case "hello":snatch=main?.823*a:.145*late;fan=.391*a;break;
    case "nice_play":snatch=.18*a+.5*p.claps;fan=.29*a-.34*p.claps;break;
    case "thanks":snatch=.171*late;fan=-.106*nod;break;
    case "good_game":snatch=.286*late;fan=.529*a;break;
    case "taunt":snatch=(main?.81:.21)*late;fan=.193*late;break;
    case "laugh":snatch=(.46+.101*giggle)*a;fan=.171*late;break;
    case "surprise":snatch=.731*a;fan=.397*late;break;
    case "think":snatch=main?.655*late:.072*a;fan=-.019*late;break;
    case "celebrate":snatch=(main?1:.721)*late;fan=.478*a;break;
    case "challenge":snatch=.941*nod+.376*late;fan=.36*late;break;
    case "hit":snatch=.34*hit;fan=.124*hit;break;
  }
  const fold=1-(name==="hit"?.32*hit:Math.max(a,late));
  if(name==="hello" && main){
    const wave=Math.cos((p.time-.35)*Math.PI*7.22);
    pointLimbs(arm,-.721-.998*a+.158*fold,.121+.093*a-.17*fold,
      -1.4-1.58*a+.272*fold,-.652+(.106+.358*wave)*a-.736*fold,
      .153-.83*a-.118*fold,(.29+.42*wave)*a-.041*fold);
    arm.curl.rotation.x=.165+.16*a;
    arm.mantle.rotation.z=arm.s*(.23*a-.061*prep);
    arm.socket.position.y=arm.anchor+.082*a;
    return;
  }
  pointLimbs(arm,-.721-.569*snatch+(main?.158:-.081)*fold,.121+fan-.17*fold,
    -1.4-.883*snatch+(main?.272:.656)*fold,-.652+.785*snatch-(main?.736:1.322)*fold,
    .153-.572*snatch+(main?-.118:.286)*fold,fan*.833-(main?.041:.352)*fold);
  arm.curl.rotation.x=.165+.471*snatch+.067*swing*late;
  arm.mantle.rotation.z=arm.s*(.171*snatch-.061*prep);
  arm.socket.position.y=arm.anchor+.037*snatch;
}

export function creatureArm(arm:Arm,p:Timing,rig:Rig){
  if(arm.id==="owl")wingbeat(arm,p);
  else if(arm.id==="hart"||arm.id==="ram")foreleg(arm,p,rig);
  else if(arm.id==="drake")claws(arm,p);
  else return false;
  return true;
}

export function secondary(rig:Rig,t:Timing){
  const {name,a,late,time,hit,swing,giggle,nod}=t;
  const axis=rig.id==="goblin"?1:-1;
  const wind=pulse((time-.098)/.814);
  const contact=name==="hit"?hit:0;
  if(rig.id==="golem"){
    const reach=name==="challenge"?1.11:name==="celebrate"?1.27:name==="think"?.13:.66;
    const sweep=reach*late+.312*contact;
    for(const rock of rig.stones) {
      const s=rock.userData.side;
      switch(rock.name){
        case "heartstone":
          rock.scale.setScalar(1+.119*sweep+.042*swing*a-.177*contact);
          rock.rotation.y=.643*sweep;
          break;
        case "moonstone":
          rock.position.x=s*(.222+.047*sweep);
          rock.position.y=.041*s*wind+.064*contact;
          rock.rotation.z=-.201*s*sweep;
          break;
        case "astrolabe":
          rock.rotation.set(0,.364*late,1.39*sweep);
          break;
        case "satellite":{
          const orbit=.33+(name==="celebrate"?2.15:1.113)*sweep*(s===1?.659:.41);
          rock.position.set(s*.457*Math.cos(orbit),.417*Math.sin(orbit),-.168+.083*late);
          rock.rotation.z=s*orbit;
          break;
        }
      }
    }
  }
  if(rig.spell){
    const flourish=name==="celebrate"||name==="hello";
    const bright=name==="celebrate"?1.08:name==="hello"?.41:.214;
    rig.spell.position.set(.026*swing*late,.079+.109*a,.127+.063*a);
    const reveal=Math.max(0,(a-.545)/.455);
    rig.spell.visible=flourish && reveal>0;
    rig.spell.scale.setScalar(Math.max(.001,(.482+.584*bright)*reveal*reveal*(3-2*reveal)));
    rig.spell.rotation.set(.212*late,1.196*wind,.677*late);
  }
  for(const brow of rig.brows){
    const s=Math.sign(brow.position.x);
    const quirk=name==="taunt"||name==="think";
    const suspicion=name==="challenge"?-.015*a:0;
    const lift=quirk?.016*s*late:name==="surprise"?.031*a:name==="laugh"?.008*giggle*late:.011*nod;
    brow.position.y=(rig.id==="elf"?.059:.07)+axis*lift+suspicion-.011*contact;
    brow.rotation.z=(quirk?.223:0)*late+s*(.218*contact+(name==="challenge"?.195*late:0));
  }
}
