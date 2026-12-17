import { shapeHand } from "./hands";
import { pieces, artisan, pinions, hooves, talons } from "./limbs";
import { monolith,raiment } from "./wanderers";
import { collar, adorn, cascade } from "./finery";
import { Vector3 } from "three";
import type { Figure } from "../../motion/figureCatalog";
import { roster } from "../../motion/figureCatalog";
import { brass, gold, ink, metal, satin, Sculpt, shine, sides, silver, tau, type Paint, type V } from "./sculpt";

type Costume = {
  breadth:number; coat:Paint; facing:Paint; cap:Paint; cuff:Paint; hand:Paint; nail:Paint;
  jewel:string; trim:Paint;
};
export const wardrobe:Record<Figure,Costume> = {
  orrery:{breadth:.372,coat:metal("#183059"),facing:"#35d9ec",cap:metal("#ede4ce"),cuff:metal("#27788f"),hand:metal("#344569"),nail:gold,jewel:"#52fcff",trim:gold},
  golem:{breadth:.432,coat:"#433b47",facing:"#9e643d",cap:"#43343e",cuff:"#5c455a",hand:"#403748",nail:"#7e5c65",jewel:"#ff8852",trim:gold},
  goblin:{breadth:.259,coat:"#675933",facing:"#eda143",cap:"#6a402d",cuff:"#5d3519",hand:"#7dab3c",nail:"#543a28",jewel:"#56ded6",trim:gold},
  elf:{breadth:.244,coat:"#162544",facing:"#75ffd7",cap:"#19567a",cuff:"#1e5f64",hand:"#c07c57",nail:"#fcaa88",jewel:"#8afefa",trim:silver},
  keeper:{breadth:.372,coat:"#141824",facing:"#343e52",cap:metal("#39485e"),cuff:metal("#536174"),hand:"#262938",nail:metal("#d3b077"),jewel:"#18d692",trim:metal("#d4aa72")},
  rook:{breadth:.39,coat:metal("#404663"),facing:"#982532",cap:metal("#8798ad"),cuff:metal("#667187"),hand:metal("#3c485f"),nail:metal("#bbc8ce"),jewel:"#fc5534",trim:gold},
  hart:{breadth:.333,coat:"#436086",facing:"#98e1ef",cap:"#cee7fa",cuff:metal("#7da1c0"),hand:"#dee2e4",nail:metal("#6794b8"),jewel:"#96ffff",trim:silver},
  moth:{breadth:.3,coat:"#402253",facing:satin("#a479cf"),cap:satin("#57377e"),cuff:metal("#c78e76"),hand:"#402858",nail:"#dfafec",jewel:"#ffafd9",trim:gold},
  drake:{breadth:.389,coat:"#47152a",facing:"#b94821",cap:"#9d2f20",cuff:metal("#98352b"),hand:"#7c2022",nail:metal("#181321"),jewel:"#ff931d",trim:metal("#ff9a48")},
  ram:{breadth:.368,coat:"#362747",facing:"#643488",cap:"#7c5398",cuff:metal("#86669f"),hand:"#684668",nail:"#c1a1c6",jewel:"#f096fe",trim:gold},
  owl:{breadth:.301,coat:"#153972",facing:"#4b8ac4",cap:"#286484",cuff:"#578eb9",hand:"#61aecc",nail:"#b7e3ff",jewel:"#ffd34b",trim:gold},
  lynx:{breadth:.32,coat:"#143541",facing:"#137a72",cap:"#17736d",cuff:metal("#8c5635"),hand:"#3e9584",nail:"#eddab2",jewel:"#7cffe1",trim:gold},
  fox:{breadth:.312,coat:"#682526",facing:"#c64734",cap:"#a1302c",cuff:"#6b2520",hand:"#532836",nail:"#fbaf63",jewel:"#ffcd4e",trim:gold},
  sprout:{breadth:.271,coat:"#327648",facing:"#b1d94a",cap:"#63ad4c",cuff:"#58793b",hand:"#a3d94b",nail:"#deeb78",jewel:"#ff8539",trim:gold},
};

export function torsoFigure(chest:Sculpt,id:Figure) {
  const {coat,facing,breadth:w,trim,jewel}=wardrobe[id];
  const neck=chest.branch("anatomy-neck");
  if(id==="golem" || id==="goblin" || id==="elf"){
    if(id==="golem")monolith(chest);
    else raiment(chest,id==="goblin");
    chest.close();
    return;
  }
  if(id==="keeper"){
    cowl(neck);
    for(let i=0;i<4;i++){
      const y=-.309+.026*i;
      neck.sweep(i%2===0?"#2b3043":"#151828",[[-.2,y+.029,.012,.031],[-.094,y+.012,.121,.04,.043],[.015,y,.13,.034,.032],[.146,y+.032,.106,.043,.032],[.216,y+.071,.041,.011]]);
    }
  }
  if(id==="hart")mane(neck);
  collar(neck,id,coat,facing);
  neck.close();
  chest.loft(coat,[[-.704,.001,.001],[-.695,.165,.109,-.011],[-.67,w*.81,.153,-.01],[-.546,w,.201,-.01],[-.437,w*1.045,.19,-.018],
    [-.351,w,.16,-.026],[-.301,w*.73,.131,-.041],[-.272,w*.29,.119,-.05]],
    (p,a,v)=>{p.z+=.009*Math.cos(a*6)*Math.sin(Math.PI*v);});
  adorn(chest,id);
  if(id==="orrery"){
    chest.loft(metal("#142942"),[[-.48,.19,.135],[-.36,.278,.18],[-.297,.246,.162],[-.24,.167,.144]]);
    for(const s of sides)for(let j=0;j<3;j++){
      const y=-.503-.051*j;
      chest.sweep(j===1?metal("#398599"):metal("#fff0cb"),[[.024,y,.22,.004],[.123,y+.06,.206,.033,.014],
        [.236,y+.092,.164,.046,.025],[.319,y+.189,.077,.004]],s);
      chest.line(gold,[[.014,y-.019,.229],[.14,y+.036,.224],[.247,y+.065,.169],[.323,y+.18,.084]],.008,s);
    }
    chest.bezel(gold,[0,-.533,.232],.101,.101,.012);
    chest.bezel(shine(jewel),[0,-.533,.238],.083,.083,.005);
    chest.oval(ink,[0,-.533,.208],[.098,.098,.029]);
  }
  if(id==="keeper" || id==="rook" || id==="ram" || id==="hart"){
    const fabric=id==="rook"?"#781b2e":coat;
    chest.loft(fabric,[[-.644,.001,.001,-.12],[-.64,w*.88,.068,-.121],[-.651,w*1.26,.095,-.162],[-.577,w*1.32,.103,-.159],[-.44,w*1.14,.11,-.158],[-.308,w*.84,.104,-.137],[-.277,w*.36,.075,-.102]],
      (p,a,v)=>{
        p.z+=.016*Math.cos(19*a+v*1.6)*Math.min(1,v*4);
        p.y+=Math.sin(a)**2*(1-v)*.07;
      },(u,v)=>.69+.23*v+.16*Math.cos(u*tau*17),64);
  }
  for(const s of sides) {
    if(id==="keeper"){
      for(let i=0;i<3;i++) {
        const y=-.439-i*.063, d=.185+.006*i;
        chest.leaf(metal("#28344a"),[[.002,y,d],[.27,y+.069,.109],
          [.231,y-.01,.159],[.013,y-.116,d]],.024,s);
      }
      chest.sweep(facing,[[.102,-.238,-.01,.022],[.193,-.284,.064,.055],[.279,-.341,.101,.076],[.36,-.379,.081,.045],[.415,-.459,-.012,.006]],s);
      for(let j=0;j<3;j++) {
        const y=-.289-.036*j;
        chest.sweep("#283143",[[.293,y-.04,.08,.025],[.211,y-.049,.134,.052,.021],
          [.126,y-.08,.173,.05,.027],[.001,y-.117,.191,.04,.024],[-.1,y-.152,.173,.012]],s);
      }
      const link=(t:number): V => [t*.287,-.536+.159*t*t,.241-.07*t*t];
      chest.line(brass,Array.from({length:10},(_,i)=>link(i/9)),.005,s);
      for(let i=0;i<10;i++) {
        const [x,y,z]=link((i+.5)/10);
        chest.bezel(trim,[s*x,y,z],.017,.011,.0039,[.64*(i%2),0,s*Math.atan(1.11*x/.287)],12);
      }
      chest.gem(trim,[s*.287,-.377,.17],[.05,.057,.018],.15*s,8);
      chest.gem(shine(jewel,.38),[s*.287,-.377,.182],[.029,.034,.013],.15*s,8);
    }
    if(id==="hart") {
      const fur="#ebf7fa";
      for(let i=0;i<7;i++) {
        const t=i/6, x=.033+(.91*w-.033)*t, y=-.455+.141*t, z=.179-.106*t*t;
        chest.sweep(i%2===0?fur:"#c1dcf4",
          [[x+.029,y+.033,z-.065,.024],[x,y,z,.074,.058],[x-.033,y-.093,z+.03,.043,.029],[x-.055,y-.143-i%2*.031,z+.048,.001]],s);
      }
    }
    if(id==="drake") {
      for(let i=0;i<5;i++) {
        const x=i*.069,y=-.424+.021*i,z=.188-.012*i;
        chest.leaf(i%2===0?facing:"#8f2822",[[x+.019,y+.096,z-.048],[x+.108,y+.012,z-.035],
          [x+.038,y-.168,z-.009],[x-.045,y-.038,z]],.034,s);
      }
      for(let i=0;i<3;i++) {
        const y=-.466-.061*i;
        chest.sweep(metal("#d57333"),[[0,y-.037,.214,.016],[.063,y,.206,.035,.017],[.17,y+.039,.164,.012]],s);
      }
    }
    if(id==="moth" || id==="sprout") {
      const wide=id==="sprout";
      for(let i=0;i<3;i++) {
        const x=w*(1-.256*i), y=-.277-.054*i, d=.09+.033*i;
        chest.sweep(i%2===0?facing:wide?"#82c644":"#704296",
          [[x+.079,y+.032,d-.18,.003],[x,y,d,.068,.032],[x-.096,y-.081,d+.037,.083,.042],[0,y-.224,d+.071,.001]],s);
        chest.line(trim,[[x,y+.024,d+.014],[x-.106,y-.087,d+.078],[.03,y-.19,d+.078]],.004,s);
      }
    }
    if(id==="fox" || id==="lynx") {
      chest.line(trim,[[0,-.656,.167],[.079,-.594,.194],[.147,-.543,.167],[.238,-.495,.143]],.009,s);
      chest.line(brass,[[.036,-.664,.166],[.128,-.607,.178],[.223,-.523,.158]],.005,s);
    }
  }
  if(id==="lynx" || id==="fox"){
    for(let i=0;i<4;i++) {
      const y=-.344-.045*i;
      chest.loft(i%2===0?facing:id==="lynx"?"#20948a":"#ea6140",[
        [y-.056,.164,.126],[y-.016,.27,.201],[y+.034,.239,.181],[y+.058,.185,.144]],
        (p,a)=>{p.y+=.057*Math.sin(a+i*.42);p.z+=.013*i;});
    }
    const s=-1;
    if(id==="lynx")chest.sweep(facing,[[.132,-.439,.165,.022],[.297,-.48,.119,.084,.039],
      [.45,-.451,.05,.061,.032],[.549,-.401,-.124,.041,.019],[.611,-.452,-.143,.002]],s);
  }
  if(id==="rook")rookPlate(chest);
  const y=id==="sprout"?-.51:id==="lynx"||id==="fox"?-.47:-.537;
  const x=id==="lynx"?-.149:id==="fox"?.086:0;
  const d=id==="lynx"||id==="fox"?.238:.245;
  if(id!=="drake" && id!=="rook" && id!=="owl"){
    // The silhouette of each clasp stays readable at seat size.
    if(id==="sprout" || id==="moth" || id==="hart" || id==="ram"){
      const petals=id==="sprout"?5:id==="moth"?4:id==="ram"?8:6;
      for(let i=0;i<petals;i++){
        const a=tau*(i+(id==="moth"?.5:0))/petals;
        const center:V=[x+.083*Math.sin(a),y+.079*Math.cos(a),d+.008];
        if(id==="sprout")chest.oval("#fff0ce",center,[.038,.049,.017],[0,0,-a],10,6);
        else chest.gem(id==="hart"?silver:id==="ram"?metal("#b389fa"):gold,center,
          [id==="moth"?.032:.016,i%2?.042:.06,.012],-a,4);
      }
    }
    for(const s of sides){
      if(id==="fox" || id==="lynx" || id==="keeper"){
        const scale=id==="keeper"?.71:1;
        for(let i=0;i<3;i++){
          const dx=.067+.031*i;
          chest.gem(i===1?shine(jewel,.35):trim,[x+s*dx*scale,y+.024-.022*i,d+.01-.008*i],
            [.012,.039-.005*i,.01],-s*.44,4);
        }
      }
    }
    chest.gem(trim,[x,y,d],[.065,.086,.026],0,id==="sprout"?10:6);
    chest.gem(ink,[x,y,d+.017],[.056,.073,.027]);
    chest.gem(shine(jewel,.57),[x,y,d+.032],[.044,.061,.024]);
    chest.oval(shine("#ffedd4"),[x-.014,y+.019,d+.054],[.008,.011,.005]);
  }
  chest.close();
}

export function arms(chest:Sculpt,id:Figure,s:number) {
  const {breadth,coat,cap,cuff,hand,nail,trim}=wardrobe[id];
  const suffix=s===1?"-r":"-l";
  const anchor=id==="golem"?-.301:id==="owl"?-.36:-.379;
  const origin:V=[s*(id==="owl"?.281:breadth),anchor,-.021];
  const socket=chest.branch("anatomy-shoulder"+suffix,origin);
  const mantle=socket.branch("anatomy-guard"+suffix);
  const upper=socket.branch("anatomy-humerus"+suffix);
  const hoof=id==="hart"||id==="ram",winged=id==="owl",wyrm=id==="drake";
  const long=id==="goblin"||id==="elf", statue=id==="golem";
  const high=statue?.262:long?.298:winged?.148:hoof?(id==="ram"?.284:.248):wyrm?.197:id==="keeper"?.281:id==="rook"||id==="orrery"?.254:.237;
  const low=statue?.324:long?.323:winged?.157:hoof?(id==="ram"?.338:.273):wyrm?.203:id==="keeper"?.336:id==="rook"||id==="orrery"?.302:.278;
  const lower=upper.branch("anatomy-elbow"+suffix,[0,-high,0]);
  const palm=lower.branch("anatomy-wrist"+suffix,[0,-low,0]);
  const curl=palm.branch("anatomy-fingers"+suffix,[0,hoof?-.06:winged?-.087:wyrm?-.049:.05,.009]);
  if(long||statue||winged||hoof||wyrm) {
    if(long)artisan(id,mantle,upper,lower,palm,s);
    else if(statue)pieces(mantle,upper,lower,palm,curl,s);
    else if(winged)pinions(mantle,upper,lower,palm,curl,s);
    else if(hoof)hooves(id,mantle,upper,lower,palm,curl,s);
    else talons(mantle,upper,lower,palm,curl,s);
    const flex=long ? shapeHand(palm,id,s,hand,trim) : undefined;
    return {id,s,anchor,socket:socket.bone,mantle:mantle.close(),upper:upper.close(),lower:lower.close(),
      palm:long?palm.bone:palm.close(),curl:curl.close(),flex};
  }
  const scale=id==="sprout"?.79:id==="moth"?.84:1;
  const steelBand=metal("#f9c56c");
  const plate=id==="orrery" || id==="rook" || id==="keeper";

  upper.loft(coat,[[-.257,.052,.052],[-.221,.08,.087],[-.158,.096,.1],[-.066,.079,.078],[.014,.063,.061],[.046,.062,.061],[.067,.001,.001]],undefined,undefined,18);
  if(plate) {
    // Fixed medial edge and overlapping distal lames. The upper arm turns
    // inside a separate shoulder socket, never carrying the guard up to the ear.
    mantle.loft(coat,[[-.209,.066,.067],[-.161,.126,.121],[-.076,.132,.119],[-.021,.113,.106],
      [.032,.083,.081],[.061,.047,.041],[.083,.001,.001]],p=>{p.x+=s*.023;},undefined,18);
    for(let i=0;i<3;i++){
      const y=-(id==="rook"?.051:.058)*i;
      const w=.16-.012*i;
      const shape=(a:number,v:number)=>{
        const axis=Math.sin(a);
        const r=Math.sin(1.615*v);
        const edge=(id==="rook"?.172:.154)*(1-v)**1.14+(id==="rook"?.014:.063)*v*axis;
        return [s*(.022+.014*i+w*r*axis),y-.05+edge+.023*r*Math.max(0,axis)**6,
          .004+(.164-.007*i)*r*Math.cos(a)] as V;
      };
      mantle.grid(i===1?metal(id==="keeper"?"#29334b":"#596b86"):cap,40,9,
        (u,v)=>new Vector3(...shape(u*tau,v)),(u,v)=>.81+.124*Math.cos(u*6*tau)+.17*v);
      for(const [v,depth] of [[.98,.008],[.84,.0025]]) {
        mantle.grid(v>.9?trim:silver,40,6,(u,t)=>{
          const a=u*tau;
          const [x,y,z]=shape(a,v);
          return new Vector3(x+s*depth*Math.sin(a)*Math.cos(t*tau),y+depth*Math.sin(t*tau),z+depth*Math.cos(a)*Math.cos(t*tau));
        });
      }
      if(id==="rook" && !i) {
        for(let j=0;j<4;j++) mantle.oval(gold,[s*(.023+.035*j),-.014,.155-.012*j*j*.4],[.012,.012,.014]);
        mantle.sweep(steelBand,[[.015,.117,0,.02],[.118,.054,.017,.032],[.152,-.047,.016,.023],[.163,-.119,.012,.003]],s);
      }
      const [x,level,z]=shape(.131,.756);
      mantle.gem(trim,[x,level,z+.004],[.018,.024,.011],0,4);
      if(id==="keeper" && !i)mantle.gem(shine("#3ce7a9",.52),[x,level,z+.012],[.01,.016,.005],0,4);
    }
  } else {
    mantle.loft(cap,[[-.14,.078,.089],[-.104,.111,.117],[-.024,.133,.136],[.056,.112,.118],[.106,.005,.005]],
      (p,a)=>{p.x+=.008*Math.sin(a*8)*Math.sin(a);p.z+=.008*Math.sin(a*8)*Math.cos(a);});
    mantle.bezel(trim,[0,-.107,0],.108,.111,.006,[1.57,0,0]);
  }
  lower.loft(cuff,[[-.275,.014,.015],[-.257,.059,.066],[-.222,.064,.067],[-.13,.072,.082],[-.053,.096,.094],[-.019,.087,.083],[.024,.064,.061],[.056,.004,.004]],undefined,undefined,16);
  for(const [y,r] of [[-.214,.063],[-.061,.089]]) {
    lower.bezel(trim,[0,y,0],r,r+.002,.007,[Math.PI*.5,0,0],16);
  }
  lower.gem(trim,[s*.074,-.127,0],[.014,.058,.033],0,6);
  lower.gem(shine(roster[id].accent,.36),[s*.08,-.127,0],[.013,.035,.019]);
  const flex=shapeHand(palm,id,s,hand,plate?nail:trim);
  mantle.bone.scale.setScalar(scale);
  upper.bone.scale.setScalar(scale);
  palm.bone.scale.setScalar(id==="moth"?.91:id==="sprout"?1.11:1);
  const u=upper.close(), l=lower.close();
  u.children.find(n=>n.type==="Mesh")!.scale.y=high/.215;
  l.children.find(n=>n.type==="Mesh")!.scale.y=low/.248;
  return {id,s,anchor,socket:socket.bone,mantle:mantle.close(),upper:u,lower:l,palm:palm.bone,curl:curl.close(),flex};
}
export type Arm = ReturnType<typeof arms>;



function rookPlate(c:Sculpt) {
  c.loft(metal("#66758b"),[[-.643,.207,.145],[-.549,.326,.229],[-.448,.369,.215],[-.339,.293,.178],[-.287,.21,.143],[-.223,.174,.137]],
    (p,a,v)=>{p.z+=.021*Math.cos(6*a)*(1-v);p.y-=.101*v*Math.cos(a);});
  c.loft("#9b1d2f",[[-.359,.203,.166],[-.319,.236,.197],[-.292,.242,.193],[-.217,.236,.171],[-.156,.215,.153]],
    (p,a,v)=>{p.y-=.129*v*Math.cos(a);p.z+=.014*Math.cos(12*v);});
  for(const s of sides) {
    for(let i=0;i<3;i++){
      const y=-.43-.058*i;
      c.sweep(i===0?gold:metal("#d8d6c7"),[[.029,y-.061,.246,.007],[.12,y-.039,.223,.023,.014],[.225,y,.183,.029,.019],[.31,y+.061,.124,.002]],s);
    }
    c.sweep(metal("#39425e"),[[.023,-.443,.199,.036],[.132,-.394,.19,.048,.032],[.247,-.334,.125,.064,.036],[.281,-.271,.039,.022]],s);
    c.line(gold,[[0,-.45,.236],[.133,-.393,.225],[.254,-.344,.168],[.287,-.271,.066]],.012,s);
    for(let i=0;i<4;i++) c.oval(gold,[s*(.106+.045*i),-.441+.02*i,.222-.017*i],[.011,.011,.009]);
  }
  c.leaf(gold,[[-.132,-.387,.238],[0,-.361,.242],[.132,-.387,.238],[.09,-.548,.247],[0,-.631,.239],[-.09,-.548,.247]],.03);
  c.leaf("#79152c",[[-.119,-.394,.248],[0,-.37,.256],[.119,-.394,.248],[.077,-.545,.262],[0,-.618,.253],[-.077,-.545,.262]],.033);
  c.gem(gold,[0,-.48,.291],[.063,.093,.017],0,4);
  c.gem(shine("#ff9f4b"),[0,-.48,.307],[.03,.049,.014],0,4);
  for(const s of sides)c.line(gold,[[.021,-.5,.296],[.066,-.441,.282],[.082,-.417,.27]],.008,s);
}


function cowl(n:Sculpt){
  n.loft("#131524",[[-.616,.193,.161],[-.491,.338,.19],[-.382,.415,.175,-.039],
    [-.291,.368,.166,-.061],[-.231,.279,.159,-.084],[-.164,.233,.136,-.121],[-.086,.184,.109,-.153],[-.052,.124,.086,-.126]],
    (p,a,v)=>{p.z+=.011*Math.cos(8*a+v*17);p.y-=.139*v*Math.cos(a);},(u,v)=>.78+.28*Math.cos(u*tau*9+v*4),54);
  for(const s of sides) {
    for(let i=0;i<4;i++) {
      const x=.156+.027*i;
      n.sweep(i%2===0?"#232639":"#181a2c",[[x-.064,-.123,-.084,.018],[x,-.223,.028,.071,.047],
        [x+.072,-.313-i*.018,.08,.058,.029],[.043,-.478-.025*i,.149,.019]],s);
    }
    cascade(n,s);
  }
}
function mane(n:Sculpt){
  n.loft("#819ebf",[[-.416,.221,.146],[-.334,.211,.152],[-.28,.175,.139],[-.155,.118,.123],[-.117,.077,.06],[-.093,.01,.01]],(p,a)=>{p.y-=.034*Math.cos(a);});
  for(const s of sides)for(let i=0;i<5;i++){
    const x=.008+i*.042,y=-.128-i*.015;
    n.sweep(i%2?"#c1d4dc":"#f4f3e1",[[x,y,.017,.009],[x+.011,y-.064,.108,.051,.043],
      [x+.024,y-.136,.165-.02*i,.064,.047],[x-.008,y-.236,.18-.024*i,.001]],s);
  }
}
