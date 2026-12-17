import { creatureArm, secondary } from "./species.ts";
import { Euler, Quaternion, Vector3, type Group } from "three";
import type { Figure, Preset } from "../../motion/figureCatalog";
import type { Arm } from "./body";

export const figureDurations: Record<Preset|"hit",number> = {
  hello:1370,nice_play:1190,thanks:1260,good_game:1450,taunt:1370,laugh:1460,
  surprise:1000,think:1630,celebrate:1550,challenge:1220,hit:620,
};
export type Rig = {
  id:Figure; torso:Group; head:Group; arms:Arm[];
  cameo?:Group; glyph?:Group; eyes:Group[]; ears:Group[]; fringe:Group[]; wings:Group[];
  jaw?:Group; stones:Group[]; spell?:Group; brows:Group[];
};
const temper:Record<Figure,[weight:number, tilt:number, ease:number, lead:number]>={
  orrery:[.79,.56,.97,-1],golem:[.73,.43,.91,1],goblin:[1.13,1.21,1.24,-1],elf:[.97,.83,1.03,1],
  keeper:[.78,.59,.98,1],rook:[.77,.38,1.14,-1],hart:[.88,.72,1.01,1],
  moth:[1,.98,.93,-1],drake:[.93,.64,1.24,1],ram:[.86,.62,1.09,-1],
  owl:[1.04,1.22,1.17,1],lynx:[1.03,.96,1.08,-1],fox:[1.1,1.14,1.17,1],sprout:[1.18,1.28,1.26,1],
};
const tau=2*Math.PI;
const ease=(t:number)=>{
  const f=Math.max(0,Math.min(t,1));
  return f*f*(3-2*f);
};
const rise=(t:number,a:number,b:number,c:number,d:number)=>ease((t-a)/(b-a))*ease((d-t)/(d-c));
const beat=(t:number,a:number,b:number)=>Math.sin(Math.PI*Math.max(0,Math.min(1,(t-a)/(b-a))))**2;
// Both elbows hang by the ribs. Small differences in shoulder sweep and
// elbow flexion give each figure a distinct line without suggesting a cue.
type Sleeve = Exclude<Figure, "hart" | "ram" | "owl" | "drake">;
type Rest = [upperPitch:number, spread:number, elbowPitch:number, forearmSpread:number];
const stances: Record<Sleeve, [Rest, Rest]> = {
  keeper: [[.021,.104,-.329,-.135],[-.081,.072,-.384,-.143]],
  rook: [[-.132,.13,-.414,-.184],[.048,.086,-.286,-.141]],
  orrery: [[-.06,.16,-.38,-.19],[-.15,.12,-.46,-.22]],
  golem: [[-.054,.049,-.317,-.169],[-.101,.118,-.412,-.183]],
  goblin: [[-.027,.184,-.496,-.239],[-.172,.087,-.468,-.17]],
  elf: [[.063,.152,-.276,-.166],[-.117,.113,-.431,-.172]],
  moth: [[-.082,.074,-.443,-.21],[.018,.052,-.343,-.208]],
  lynx: [[-.076,.091,-.351,-.178],[-.154,.132,-.471,-.22]],
  fox: [[-.114,.066,-.408,-.129],[.043,.098,-.278,-.179]],
  sprout: [[-.137,.085,-.474,-.196],[-.055,.077,-.336,-.166]],
};
const inverse=new Quaternion();

// Absolute angles describe the desired elbow and wrist directions. Convert them
// back into local parent space, preserving both link lengths at every sample.
function reach(arm:Arm,lift:number,swing:number,bend:number,spread:number,
               roll:number,twist:number,curl:number,open:number){
  const {s,upper,lower,palm}=arm;
  const [ux,uz,fx,fz]=stances[arm.id as Sleeve][s>0?1:0];
  // Palm toward the thigh, fingers loose. The wrist turns as the elbow rises.
  const px=-fx*.85,py=1.41,pz=Math.PI+fz,c=.39;
  const rest=1-Math.min(1,Math.max(0,lift/.87));
  const wrist=1-Math.min(1,Math.max(0,lift/.91));
  arm.socket.position.y=arm.anchor+.027*Math.min(1,lift);
  arm.mantle.rotation.set(-.105*lift,0,s*.128*lift);
  const long=arm.id==="keeper"||arm.id==="orrery"||arm.id==="rook"||arm.id==="golem"||arm.id==="goblin"||arm.id==="elf";
  const longArc=long?.228*lift:0;
  upper.rotation.set(-.38-1.12*lift+(ux+.38)*rest+longArc,0,s*(.041+.721*swing+(uz-.041)*rest),"ZXY");
  lower.rotation.set(-1.442+(fx+1.442)*rest-bend,0,s*(-.97+spread+(fz+.97)*rest),"ZXY");
  inverse.copy(lower.quaternion).invert();
  lower.quaternion.premultiply(inverseCopy(upper));
  palm.rotation.set(.32-.38*open+(px-.32)*wrist,s*(-.32+twist+(py+.32)*wrist),s*(1.18+roll+(pz-1.18)*wrist),"ZXY");
  palm.quaternion.premultiply(inverse);
  arm.curl.rotation.x=Math.max(.02,1.37+curl+(c-1.37)*wrist);
}
const local=new Quaternion();
function inverseCopy(node:Group){return local.copy(node.quaternion).invert();}

// Two articulated claps. Solve both links in chest space, then convert the
// elbow and palm orientations to their actual parent joints. Shorter arms
// bring the claps closer to the chest instead of stretching toward a target.
const down=new Vector3(0,-1,0);
const reachVector=new Vector3(), pole=new Vector3(), forearm=new Vector3();
const shoulderTurn=new Quaternion(), elbowTurn=new Quaternion(), palmTurn=new Quaternion();
const palmAngles=new Euler();
function applaud(arm:Arm,t:number,contact:number) {
  const ready=rise(t,.005,.193,.79,1);
  reach(arm,0,0,0,0,0,0,0,0);
  if(!ready)return;
  const {socket,upper,lower,palm,s,id}=arm;
  const stone=id==="golem";
  // Half-thickness at the facing edge of the glove, palm or stone.
  const contactWidth=stone ? .096 : id==="moth" ? .065 : id==="goblin" ? .059 :
    id==="elf" ? .0545 : .0565;
  const gap=contactWidth*upper.scale.x*palm.scale.x;
  const open=1-contact;
  socket.position.y=arm.anchor+ready*(.014+.015*contact);
  arm.mantle.rotation.z=s*.082*ready;
  const a=lower.position.length()*upper.scale.y;
  const b=palm.position.length()*upper.scale.y*lower.scale.y;
  const dx=s*(gap+open*(stone?.235:.197))-socket.position.x;
  const level=id==="goblin" ? -.511 : stone ? -.483 : -.435;
  const dy=level+.033*contact+s*.009-socket.position.y;
  const zLimit=Math.sqrt(Math.max(.001,(a+b-.004)**2-dx*dx-dy*dy));
  reachVector.set(dx,dy,Math.min(zLimit,.349+.026*contact-socket.position.z));
  const d=reachVector.length();
  const along=(a*a-b*b+d*d)/(2*d);
  reachVector.normalize();
  pole.set(.32*s,-1,.08);
  pole.addScaledVector(reachVector,-pole.dot(reachVector)).normalize()
    .multiplyScalar(Math.sqrt(Math.max(0,a*a-along*along))).addScaledVector(reachVector,along);
  forearm.copy(reachVector).multiplyScalar(d).sub(pole).normalize();
  shoulderTurn.setFromUnitVectors(down,pole.normalize());
  elbowTurn.setFromUnitVectors(down,forearm);
  palmTurn.setFromEuler(palmAngles.set(.15,-s*Math.PI*.5,s*.29*open,"ZXY"));
  upper.quaternion.slerp(shoulderTurn,ready);
  lower.quaternion.slerp(inverse.copy(shoulderTurn).invert().multiply(elbowTurn),ready);
  palm.quaternion.slerp(inverse.copy(elbowTurn).invert().multiply(palmTurn),ready);
  arm.curl.rotation.x+=(.025-arm.curl.rotation.x)*ready;
}

// Relaxed contrapposto leaves the shoulders on the torso. Forearm rests
// use the chest frame from reach(), so all existing emotes return exactly
// to the same pose. Heavy and alert subjects carry less head tilt.
const repose:Record<Figure,[number,number,number,number]>={
  keeper:[-.147,.104,-.028,.046], rook:[.19,-.132,.039,.067],
  orrery:[-.052,-.082,.028,-.019],golem:[-.107,.159,-.051,.037],goblin:[.153,-.065,.103,-.035],
  elf:[-.166,.25,-.059,.056],moth:[.137,-.16,.089,-.026],
  drake:[.157,-.189,.039,.068],ram:[-.172,.123,-.063,.017],
  hart:[.166,-.079,-.063,.021],owl:[-.096,.116,.146,-.022],
  fox:[.186,-.106,-.121,.059],lynx:[-.181,.139,-.058,.052],
  sprout:[-.161,.1,.119,-.023],
};
const glanceSpan:Record<Figure,number>={
  keeper:.214,rook:.283,orrery:.232,golem:.207,goblin:.39,elf:.31,hart:.267,
  moth:.287,drake:.24,ram:.223,owl:.545,lynx:.367,fox:.41,sprout:.365,
};

function look(eye:Group,blink:number,yaw=0) {
  const amount=Math.max(0,Math.min(1,blink));
  if(eye.userData.closeLid){
    eye.userData.closeLid(amount);
    eye.rotation.y=yaw*(1-amount);
    eye.scale.y=1+Math.max(0,-blink);
  }else{
    // The Rook has a lit visor instead of a pupil.
    eye.scale.y=1-.87*amount;
  }
}

// The eyes lead. The neck catches up, then the heavier torso. Keeping both
// arms in chest space avoids swinging the forearms on every inhale.
export function watchTable(rig:Rig,t:number,side:number,brief=false,routine=0) {
  perform(rig,"idle",0);
  if(t<=0||t>=1)return;
  const {id,head,torso}=rig;
  const direction=side*(id==="lynx"||id==="elf"?-1:1);
  const slow=id==="orrery"||id==="golem"||id==="keeper"||id==="rook";
  // Each short visit has its own line of action. The long visit still
  // surveys the entire table. Secondary motion below follows either.
  const settleIn=brief&&routine===1,listen=brief&&routine===2,stretch=brief&&routine===3;
  const shift=(u:number)=>{
    if(!brief)return rise(u,0,slow?.23:.152,.349,.516)-.73*rise(u,.389,.527,.683,.87);
    if(settleIn)return -.16*beat(u,.12,.76);
    if(listen)return .68*rise(u,.06,.24,.43,.77)-.11*beat(u,.53,.82);
    if(stretch)return -.29*beat(u,.06,.6)+.23*beat(u,.49,.87);
    return .37*rise(u,0,.186,.416,.796);
  };
  const eyes=shift(t),lead=shift(t-.036),follow=shift(t-.102);
  const breath=rise(t,.022,.383,.401,.96);
  const blink=settleIn?rise(t,.182,.31,.415,.542):listen?beat(t,.125,.208)+beat(t,.742,.829):
    stretch?beat(t,.342,.496):brief?beat(t,.526,.608):beat(t,.382,.456)+.88*beat(t,.726,.791);
  const ears=beat(t,.114,.342)-.68*beat(t,.484,.636);
  const lift=(slow?.008:id==="sprout"?.019:.014)*breath;
  const weight=slow?.69:id==="sprout"||id==="fox"||id==="owl"?1.17:1;
  if(settleIn){
    // Look down at the board, breathe out, and straighten in two stages.
    const exhale=rise(t,.051,.32,.51,.86);
    torso.rotation.x+=.086*exhale*weight;
    torso.position.y-=.039*exhale*weight;
    head.rotation.x+=weight*(.142*exhale-.07*beat(t,.63,.99));
    head.rotation.z+=direction*.07*exhale;
  }else if(listen){
    const tip=rise(t,.087,.286,.447,.819);
    head.rotation.z+=direction*weight*(.187*tip-.061*beat(t,.518,.943));
    head.rotation.x-=.136*tip;
    torso.rotation.z-=direction*.069*tip;
    for(const ear of rig.ears)ear.rotation.x-=.292*beat(t,.168,.617);
  }else if(stretch){
    const arch=beat(t,.041,.782),recovery=beat(t,.59,.953);
    torso.position.y+=weight*(.022*arch-.011*recovery);
    torso.rotation.x-=.075*arch;
    head.rotation.x+=weight*(-.204*arch+.101*recovery);
    for(const arm of rig.arms){
      const roll=beat(t,arm.s===side?.053:.137,.81);
      arm.mantle.rotation.z+=arm.s*.129*roll;
      arm.socket.position.y+=.027*roll;
      arm.upper.rotation.z+=arm.s*.092*roll;
    }
    for(const wing of rig.wings)wing.rotation.z+=Math.sign(wing.position.x)*.184*arch;
  }
  torso.position.y+=lift;
  torso.rotation.z+=direction*(slow?.008:.021)*breath;
  torso.rotation.y+=direction*(slow?.049:.079)*follow;
  torso.rotation.x-=.024*breath;
  head.rotation.y+=glanceSpan[id]*lead*direction;
  head.rotation.x+=.092*beat(t,.128,.512)-.028*beat(t,.479,.841);
  head.rotation.z-=direction*follow*(id==="owl"?.164:slow?.024:.068);
  for(const eye of rig.eyes)look(eye,blink,direction*(.27*eyes-.168*lead));
  for(const arm of rig.arms){
    arm.socket.position.y-=lift*.624;
    arm.mantle.rotation.z+=arm.s*.025*breath;
    if(id==="owl")arm.upper.rotation.z+=arm.s*(.064*breath+.041*ears);
    if(id==="drake")arm.curl.rotation.x+=.155*beat(t,.427,.785);
  }
  for(const ear of rig.ears) {
    const near=Math.sign(ear.position.x)===side;
    ear.rotation.z+=ears*(near?.132:.046);
    ear.rotation.y+=direction*(near?.11:.052)*beat(t,.092,.483);
  }
  for(const wing of rig.wings){
    const s=Math.sign(wing.position.x);
    wing.rotation.y+=s*(id==="moth"?.292:.146)*breath;
    if(id==="fox")wing.rotation.z+=.163*shift(t-.117);
  }
  for(const hair of rig.fringe)hair.rotation.z-=.094*direction*shift(t-.107);
  for(const rock of rig.stones){
    if(rock.name==="astrolabe")rock.rotation.z+=.38*breath;
    if(rock.name==="satellite")rock.position.y+=rock.userData.side*.045*lead;
  }
  if(rig.glyph)rig.glyph.rotation.z-=.079*lead*direction;
  if(rig.spell)rig.spell.position.z+=.016*breath;
  // Delayed follow-through changes with the scale of the character.
  const settle=beat(t,.36,.94), flick=beat(t,.52,.71)-.36*beat(t,.67,.89);
  switch(id){
    case "keeper": if(rig.glyph)rig.glyph.scale.multiplyScalar(1+.06*settle); break;
    case "rook": head.rotation.x+=.076*settle;torso.rotation.y-=direction*.06*settle; break;
    case "golem": for(const part of rig.stones)if(part.name==="moonstone")part.position.y+=.022*part.userData.side*settle;break;
    case "goblin": for(const ear of rig.ears)ear.rotation.z+=Math.sign(ear.position.x)*.21*flick;break;
    case "elf": for(const lock of rig.fringe)lock.rotation.x-=.105*settle;head.rotation.z+=direction*.053*settle;break;
    case "hart": head.rotation.x-=.116*settle;break;
    case "moth": for(const wing of rig.wings)wing.rotation.y+=Math.sign(wing.position.x)*.138*flick;break;
    case "drake": if(rig.jaw)rig.jaw.rotation.x+=.137*settle;break;
    case "ram": head.rotation.z+=direction*.095*settle;break;
    case "owl": head.rotation.z+=direction*.148*settle;break;
    case "lynx": for(const ear of rig.ears)ear.rotation.y+=direction*.235*flick;break;
    case "fox": for(const wing of rig.wings)wing.rotation.z-=.182*settle;break;
    case "sprout": head.rotation.z-=direction*.138*flick;torso.position.y+=.011*settle;break;
    case "orrery": for(const part of rig.stones)if(part.name==="sun-ring")part.rotation.z-=.196*settle;break;
  }
}

export function perform(rig:Rig,name:string,t:number,side=1) {
  if(rig.cameo)rig.cameo.visible=false;
  const {id,head,torso,glyph}=rig;
  const [weight,tilt,speed,lead]=temper[id];
  // A nod uses only its neck curve. Keep the arm and wing clocks at rest.
  const time=name==="nod"||name==="idle"?0:Math.max(0,Math.min(1,t));
  if(id==="orrery") {
    // Unlock radially before rotating. Reverse the inner gimbal and
    // index every segment back into its original slot before latching.
    const spin=name==="celebrate"||name==="hello"||name==="think";
    const phase=spin?ease((time-.16)/.65):0;
    const travel=phase===1?0:phase*tau;
    const lift=spin?rise(time,.025,.27,.737,.975):beat(time,0,1)*.18;
    head.position.y=-.18+.082*lift;
    for(const part of rig.stones) {
      if(part.name==="sun-ray"){
        const angle=part.userData.angle+travel;
        const radius=.151*lift;
        part.position.set(-radius*Math.sin(angle),.02+radius*Math.cos(angle),.025*lift);
        part.rotation.set(.38*lift,0,angle,"ZXY");
      } else if(part.name==="sun-ring"){
        part.rotation.set(0,.63*lift,-travel);
      } else if(part.name==="sun-eye"){
        part.scale.setScalar(1+.31*lift);
        part.rotation.z=-travel;
      }
    }
  }
  const a=rise(time,.031,Math.max(.337,.34/speed),.665,.988);
  const late=rise(time,.16,.46/speed,.72,1);
  const prep=beat(time,0,.223);
  const follow=beat(time,.709,1);
  const nod=beat(time,.18,.66);
  const swing=Math.sin((time-.22)*tau*2.27);
  // A breath in, two uneven expulsions and a smaller catch on the way
  // out. The jaw leads, and the skull follows the weight of the chest.
  const chuckle=(t:number)=>beat(t,.155,.436)+.71*beat(t,.403,.631)+.36*beat(t,.614,.819);
  const giggle=name==="laugh"?chuckle(time):Math.sin((time-.2)*tau*3.62);
  const claps=name==="nice_play"?rise(time,.18,.306,.344,.472)+rise(time,.505,.627,.665,.815):0;
  let lean=0,turn=0,bank=0,pitch=0,yaw=0,roll=0,bob=0,blink=0,ear=0,open=0;
  let lift=0,wide=0,bend=0,spread=0,twist=0,wrist=0,curl=0,both=false;
  switch(name) {
    case "hello":
      bank=-.056*a;pitch=.103*nod;roll=.19*late+.038*a*swing;
      yaw=.159*a;ear=.32*late+.12*swing*a;blink=beat(time,.34,.465);
      lift=.896*a;wide=.875*a;bend=1.359*a;spread=.51*a+.253*late*Math.cos((time-.32)*tau*3.42);
      wrist=-1.31*a+.395*Math.cos((time-.36)*tau*3.42)*late;twist=.52*late;curl=-1.31*late;
      break;
    case "nice_play":
      pitch=.121*claps-.051*late;yaw=-.087*a;roll=.101*late;ear=.19*a+.119*claps;
      lean=.048*a+.031*claps;turn=.062*a;blink=beat(time,.276,.4);open=.29*claps;
      bob=.018*claps;
      break;
    case "thanks":
      lean=.175*a;pitch=.18*late;roll=-.056*late;blink=rise(time,.21,.34,.56,.725);ear=-.27*late;
      lift=.757*a;wide=-.046*a;bend=.81*a;spread=1.88*a;twist=-.47*a;wrist=.213*a;curl=-1.08*late;
      break;
    case "good_game": {
      // A two-handed open salute with a measured bow, palms out to the table.
      const bow=beat(time,.21,.73);
      const offer=rise(time,.057,.34,.67,.973);
      lean=.151*bow;pitch=.204*bow-.036*follow;blink=beat(time,.337,.542);ear=-.083*late;
      both=true;lift=.815*offer;wide=1.01*offer;
      bend=.492*offer-.139*bow;spread=.576*offer;
      twist=.603*offer;wrist=-1.78*offer;curl=-1.32*offer;
      break;
    }
    case "taunt":
      lean=-.061*a+.054*prep;pitch=-.154*late;roll=-.196*a;yaw=-.24*late;bank=.054*late;
      ear=-.34*a;open=.46*late;blink=.46*a;
      lift=.885*a;wide=.437*a;bend=.86*a;spread=1.05*a;
      wrist=-.74*late;twist=-.05*late;curl=-(.82+.52*swing)*late;
      break;
    case "laugh": {
      const inhale=beat(time,.015,.275);
      const chest=chuckle(time-.031), chinBeat=chuckle(time-.066);
      const brace=rise(time,.054,.297,.69,.971);
      const bow=id==="elf"||id==="keeper"||id==="rook";
      // Avoid rocking the entire bust from its base. Shoulder and jaw
      // separation keeps the open mouth readable even at seat size.
      lean=.061*chest-.029*inhale+(bow?.043:.009)*brace;
      pitch=(bow?.034:-.083)*brace+.086*chinBeat-.049*inhale;
      turn=.034*brace; yaw=-.042*late; roll=.054*brace-.028*chinBeat;
      bank=.017*chest; bob=.015*inhale+.011*brace-.022*chest;
      open=.19*brace+.73*giggle;
      blink=.19*brace+.79*rise(time,.163,.26,.325,.457)+.71*beat(time,.413,.66)+.24*beat(time,.65,.802);
      ear=.16*chuckle(time-.078)-.057*inhale;
      lift=.69*brace+.026*chest;wide=.078*brace;
      bend=.42*brace;spread=1.88*brace;twist=-.36*brace;
      wrist=.14*brace;curl=-.89*brace;
      break;
    }
    case "surprise": {
      const pop=rise(time,.016,.36,.448,.963);
      pitch=-.186*pop+.093*follow;lean=-.126*pop;ear=.454*pop;open=pop;
      bob=.038*pop;blink=beat(time,.052,.15)-.17*pop;
      both=true;lift=.783*pop;wide=.91*pop;bend=1.11*pop;spread=.48*pop;
      wrist=-1.13*pop;twist=.21*pop;curl=-1.23*rise(time,.09,.36,.473,.92);
      break;
    }
    case "think":
      pitch=.12*a;yaw=.29*late;roll=-.198*late;bank=.048*a;ear=-.18*late;blink=.37*late;
      lift=(id==="keeper"?.668:.82)*a;wide=-.017*a;bend=(id==="keeper"?.716:.82)*a;spread=1.711*a;
      wrist=(id==="keeper"?.05:-.355)*late;twist=-.566*late;curl=-.42*late;
      break;
    case "celebrate": {
      const jump=rise(time,.068,.391,.66,.977);
      const second=beat(time,.478,.8);
      const apex=beat(time,.176,.482);
      lean=.123*prep-.082*jump;pitch=.146*prep-.172*late+.091*second;
      bank=.097*jump-.048*second;roll=-.13*late;bob=.037*apex+.019*second-.012*prep;
      ear=.36*jump+.177*second;open=.84*jump;blink=.8*beat(time,.123,.316);
      lift=jump*(1.174+.096*apex-.083*second);wide=jump*.457;bend=jump*(1.425-.348*second);spread=jump*.353;
      wrist=-1.54*jump;twist=.46*jump;curl=-(id==="moth"||id==="owl"?1.26:.13)*jump;
      break;
    }
    case "challenge": {
      // Reach with one arm, then pull the fingertips inward twice.
      const pull=beat(time,.2,.56)+.87*beat(time,.48,.851);
      const grip=beat(time,.241,.603)+.93*beat(time,.543,.89);
      turn=.271*a-.139*pull;pitch=.104*late+.063*pull;roll=-.093*late;yaw=-.183*a;lean=.146*late;
      ear=-.44*late;blink=.39*late;open=.47*beat(time,.337,.55);
      lift=.826*a+.154*pull;wide=.862*a-.26*pull;
      bend=.621*a+.686*pull;spread=.533*a+.418*pull;
      twist=.491*a-.25*pull;wrist=-1.53*a+.624*pull;curl=-1.32*a+1.49*grip;
      break;
    }
    case "hit": {
      const hit=beat(time,.002,.338);
      const rebound=beat(time,.23,.728), ripple=beat(time,.53,.959);
      const kick=hit-.47*rebound+.15*ripple;
      lean=-.217*kick;turn=.145*kick*side;bank=-.105*kick*side;
      pitch=-.269*kick;roll=-.123*kick*side;yaw=.194*side*kick;
      blink=rise(time,.021,.074,.28,.55);open=.73*hit;ear=-.479*beat(time,.08,.52);
      both=true;const brace=beat(time,.181,.84);
      lift=.412*brace;wide=.25*brace;bend=.361*brace;spread=.29*brace;curl=-.42*brace;
      break;
    }
    case "nod":
      pitch=.116*beat(t,0,1);
      break;
  }
  // Keep the thought readable after the first pose. Secondary accents
  // crest between arm beats and settle before returning to the table.
  switch(name){
    case "nice_play":
      pitch+=.091*(beat(time,.291,.466)+beat(time,.619,.856));
      bank+=.045*(beat(time,.18,.5)-beat(time,.5,.88));break;
    case "thanks":
      pitch+=.084*nod-.046*follow;lean+=.039*nod;
      bank-=.059*late;break;
    case "good_game":
      bob-=.028*nod;roll+=.053*follow;
      turn+=.063*(beat(time,.1,.44)-beat(time,.56,.93));break;
    case "taunt":
      pitch-=.085*beat(time,.23,.51);yaw+=.14*beat(time,.38,.74);
      roll+=.084*follow;break;
    case "surprise":
      roll+=.106*beat(time,.201,.681);
      bob-=.026*beat(time,.522,.889);break;
    case "think":
      yaw-=.214*beat(time,.56,.936);pitch-=.159*beat(time,.613,.952);
      blink+=.52*beat(time,.557,.658);break;
    case "celebrate":
      turn+=.076*(beat(time,.15,.5)-beat(time,.49,.821));break;
    case "challenge":
      bank+=.083*(beat(time,.192,.501)-beat(time,.491,.868));break;
  }
  // Signature accents retain the shared beat while changing the line of action.
  const release=beat(time,.34,.8);
  const respect=name==="thanks"||name==="good_game";
  const lifted=name==="hello"||name==="celebrate";
  const expression=name!=="hit" && name!=="idle" && name!=="nod";
  if(expression)switch(id) {
    case "orrery":
    case "golem":
      turn+=.107*late;pitch*=.47;roll*=.56;both=name!=="think" && name!=="hello" && name!=="challenge";
      twist+=.315*late;wrist+=.061*late;curl*=.391;spread+=.232*late;wide*=.719;
      if(name==="hello"){wrist+=.21*late;spread+=.158*a+.304*late*swing;curl=-1.24*a;wide+=.413*a;}
      if(name==="good_game"){curl=-1.24*late;spread-=.24*late;}
      break;
    case "goblin":
      if(name==="laugh"){
        // Keep the hand against the sash, and let the ears follow the breath.
        ear+=.106*chuckle(time-.089);
        roll-=.083*late;open*=1.16;bend+=.16*a;
      }else{
        yaw+=.083*swing*late;bank+=.072*late;roll-=.088*late;
        open+=.28*late;ear+=.104*giggle*a;
      }
      if(name==="taunt"){wrist+=.233*swing*a;curl-=.133*a;}
      break;
    case "elf":
      bank-=.086*late;turn+=.214*a;wrist-=.36*late;twist+=.311*late;
      if(name!=="challenge")curl=-1.219*late;
      if(name==="good_game"){turn*=.19;bank*=.23;wrist+=.285*late;}
      if(name==="challenge"){wrist+=.31*late;turn-=.213*a;}
      if(name==="hello" || name==="surprise"){wrist+=.557*late;spread+=.273*a;wide*=.875;}
      if(name==="celebrate"){wrist+=.415*late;spread+=.146*a;}
      if(name==="think"){
        // Gather the fingers at the chin, glance down, then look up to reply.
        const ponder=rise(time,.15,.36,.66,.91);
        const answer=beat(time,.67,.98);
        bank-=.025*ponder;
        yaw=.097*ponder-.18*answer;
        roll=-.094*ponder;
        pitch=.151*ponder-.059*answer;
        lift+=.088*ponder;
        wrist+=.035*ponder;
        twist-=.46*ponder;
        curl=-.74*ponder;
        spread+=.012*ponder;
        bend+=.216*ponder;
        blink=.48*ponder+.47*beat(time,.60,.71);
      }
      break;
    case "keeper":
      // Measured, restrained fingers. One arm stays down during triumph.
      wrist+=.073*late;curl*=.87;
      if(name==="celebrate"){bank*=.25;lean*=.42;bob*=.19;lift*=.81;curl=-1.19*late;wrist+=.315*late;}
      if(name==="taunt"){roll*=.41;pitch-=.079*release;}
      break;
    case "rook":
      if(name==="challenge"){
        // Offer one open gauntlet, then draw it back in two distinct pulls.
        // Let the upper arm lead and the fingers close just behind it.
        const advance=rise(time,.035,.24,.70,.985);
        const pull=beat(time,.24,.535)+.85*beat(time,.477,.84);
        const fist=beat(time,.275,.565)+.91*beat(time,.523,.855);
        turn=.252*advance-.156*pull;
        lean=.123*advance-.116*pull;
        yaw=-.29*advance+.116*pull; pitch=.187*pull-.043*advance;
        bank=-.09*advance+.11*pull;
        lift=.684*advance+.287*pull;wide=1.07*advance-.43*pull;
        bend=.608*advance+.769*pull;spread=.385*advance+.511*pull;
        twist=.697*advance-.34*pull;
        wrist=-1.55*advance+.871*pull;curl=-1.32*advance+1.67*fist;
      }
      if(lifted){wrist+=.14*late;curl*=.57;bank*=.34;}
      if(name==="hello"){
        const wave=Math.cos((time-.321)*tau*3.4);
        const trail=Math.cos((time-.359)*tau*3.4);
        lift=1.031*a;wide=.683*a;bend=1.55*a;
        spread=(.531+.39*wave)*a;wrist=(-1.459+.44*trail)*a;
        curl=-1.31*a;roll=.185*a;turn=-.134*a;
      }
      if(name==="thanks"){turn-=.122*late;curl*=.31;spread+=.2*late;}
      break;
    case "hart":
      if(respect || name==="nice_play"){both=name!=="good_game";lean+=.049*late;pitch+=.052*nod;}
      if(name==="hello")roll-=.114*a;
      if(name==="thanks"){lean+=.075*nod;pitch+=.08*late;}
      if(name==="challenge"){lean+=.111*late;pitch+=.136*release;}
      break;
    case "moth":
      if(name==="hello"){
        // Clear the outer edge of the wing. The forearm makes two arcs,
        // the open palm trails, and the support hand stays by the brooch.
        const salute=rise(time,.025,.275,.748,.99);
        const wave=Math.cos((time-.30)*tau*3.55);
        const trail=Math.cos((time-.34)*tau*3.55);
        bank=.084*salute;roll=.109*late+.035*salute*wave;
        yaw=.112*salute;pitch=.14*nod;
        lift=.81*salute;wide=1.216*salute;bend=1.508*salute;
        spread=(.377+.342*wave)*salute;
        wrist=(-1.53+.57*trail)*salute;twist=.353*salute;curl=-1.34*salute;
      } else {
        if(lifted || name==="nice_play"){both=name!=="celebrate";wrist-=.19*release;twist-=.22*a;}
        yaw+=.099*release;bank-=.053*late;
      }
      break;
    case "drake":
      if(name==="challenge" || name==="taunt"){both=true;open=a;lean+=.109*late;}
      if(name==="challenge"){pitch-=.225*release;bob+=.036*release;}
      if(lifted){wide+=.158*a;pitch-=.123*late;}
      break;
    case "ram":
      if(name==="challenge" || name==="taunt"){lean+=.123*release;pitch+=.152*nod;curl*=.4;}
      if(name==="celebrate"){
        const rear=beat(time,.1,.565);
        const kick=beat(time,.441,.876);
        const settle=beat(time,.826,.99);
        bob=.082*rear+.057*kick-.027*prep-.015*settle;
        pitch=.153*prep-.185*rear-.138*kick+.084*settle;
        lean=.067*prep-.084*rear-.086*kick;
        bank=.11*(rear-kick); roll=.082*(kick-rear);
        ear=.18*rear+.092*kick;
        open=.4*rear+.34*kick;
      }
      break;
    case "owl":
      if(name==="hello" || name==="laugh"){both=true;wide+=.338*late;wrist-=.19*a;}
      if(name==="think"){yaw+=.368*release;roll-=.071*late;}
      if(name==="good_game"){pitch+=.145*nod;blink=rise(time,.281,.403,.515,.675);}
      if(name==="challenge"){roll-=.178*release;blink*=.72;}
      break;
    case "lynx":
      if(name==="challenge" || name==="taunt"){turn+=.116*a;pitch+=.046*release;ear-=.142*release;}
      if(name==="hello"){wrist+=.257*a;curl*=.719;}
      break;
    case "fox":
      if(name==="taunt"){roll+=.118*a;bank-=.069*release;ear+=.218*swing*late;}
      if(name==="hello" || name==="think")yaw+=.173*late;
      break;
    case "sprout":
      if(lifted || name==="nice_play"){both=name!=="celebrate";bob+=.012*(1+swing)*a;pitch+=.044*swing*a;}
      if(name==="taunt"){ear+=.3*late;roll-=.116*release;}
      break;
  }
  const [bodyAngle,lookAngle,slant,chin]=repose[id];
  // Recoil from the resting orientation. Snapping the face toward centre
  // before the impact used to double the turn on a hit from the far side.
  const quiet=name==="hit"?1-.18*beat(time,0,.44):1-Math.max(a,late);
  const hit=name==="hit"?beat(time,.001,.434):0;
  const timing={name,time,a,late,prep,nod,swing,giggle,lead,side,hit,claps};
  const facing=name==="hit"?1:lead;
  torso.position.y=-.62+weight*bob;
  torso.rotation.set(lean*weight,turn*weight*facing+bodyAngle*quiet,bank*weight*facing+.24*slant*quiet);
  head.rotation.set(pitch*weight+chin*quiet,yaw*facing+lookAngle*quiet,roll*tilt*facing+slant*quiet);
  for(const arm of rig.arms){
    if(creatureArm(arm,timing))continue;
    if(name==="nice_play"){applaud(arm,time,claps);continue;}
    const off=arm.s!==lead && both && expression;
    const offset=off?.075*late*(id==="moth"?2.06:1):0;
    if(both || arm.s===lead) reach(arm,lift-offset,wide-offset,bend-offset*1.42,spread+offset,wrist+offset,twist,curl,-curl*.7);
    else if(name==="celebrate")reach(arm,.236*a,.521*a,.259*a,.095*a,.392*a,-.26*a,.081*a,.021*a);
    else reach(arm,.107*a,.091*a,.157*a,.128*a,.073*a,-.08*a,-.125*a,.1*a);
  }
  for(const arm of rig.arms)arm.flex?.(arm.curl.rotation.x);
  secondary(rig,timing);
  if(glyph){
    glyph.rotation.z=.079*ear-.09*roll;
    glyph.position.set(-.022*yaw,-.012*blink,.231+.012*open);
    glyph.scale.set(1+.044*open,1-.14*blink+.079*open,1);
  }
  for(const eye of rig.eyes) {
    const wink=name==="taunt" && eye.position.x*lead<0 ? .83*nod : 0;
    const focus=name==="think"?.245*beat(time,.143,.581)-.206*beat(time,.511,.892):
      name==="taunt"?-.147*late:name==="challenge"?.122*late:0;
    look(eye,blink+wink,focus*lead);
    if(name==="laugh")eye.userData.smile?.(blink);
  }
  for(const earNode of rig.ears) earNode.rotation.set(0,0,ear*Math.sign(earNode.position.x));
  for(const wing of rig.wings) {
    const foldAngle=-Math.sign(wing.position.x)*((id==="drake"?.68:.33)*late+.23*ear);
    const fan=id==="drake"?.374*late+.178*swing*a:id==="fox"?.207*swing*a+.117*late:.074*late;
    wing.rotation.set(0,foldAngle,Math.sign(wing.position.x)*(fan+.19*ear));
    if(id==="moth" && name==="hello" && Math.sign(wing.position.x)===lead){
      // The near wing folds back before the palm rises into its silhouette.
      const fold=rise(time,0,.245,.752,1);
      wing.rotation.y=lead*.845*fold;
      wing.rotation.z=lead*.113*fold;
    }
  }
  for(const item of rig.fringe) {
    item.rotation.set(-.48*pitch-.154*ear,0,-.27*roll+.27*ear);
  }
  if(rig.jaw)rig.jaw.rotation.x=(id==="drake"?.35:id==="goblin"?.219:.28)*open;
  return Math.max(open,Math.abs(lean)*3,a*.52);
}
