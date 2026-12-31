import { Vector3 } from "three";
import { halo } from "./light";
import type { Figure } from "../../motion/figureCatalog";
import { gold, metal, type Sculpt, shine, sides, silver } from "./sculpt";
import { basalt } from "./wanderers";

export function pieces(guard:Sculpt,upper:Sculpt,lower:Sculpt,palm:Sculpt,digits:Sculpt,s:number){
  // Adjacent stones always show daylight. Only a thread of heated ore bridges the gaps.
  basalt(guard,[0,.037,-.016],[.121,.104,.146],s*.069,"#635b68");
  guard.gem(gold,[0,.046,.137],[.044,.067,.019],0,4);
  guard.gem(shine("#ff7925"),[0,.046,.154],[.028,.047,.013],0,4);
  basalt(upper,[0,-.157,0],[.064,.072,.071],0,"#926850");
  basalt(lower,[0,-.152,0],[.097,.128,.097],0,"#756578");
  lower.bezel(metal("#e0a357"),[0,-.209,0],.099,.097,.013,[Math.PI*.5,0,0],10);
  basalt(palm,[0,.039,.003],[.106,.067,.081],0,"#494456");
  // A split basalt knuckle, a band of hot ore, then a smaller beveled
  // fingertip. Show the ore through the opening on either side of the hand.
  function block(mesh:Sculpt,x:number,y:number,z:number,bend:number,w:number,h:number) {
    const edge=[[-1,-.63],[-.63,-1],[.63,-1],[1,-.63],[1,.63],[.63,1],[-.63,1],[-1,.63]];
    const profile=[[-1,.01],[-.96,.76],[-.68,1],[.55,.95],[.87,.75],[1,.01]];
    mesh.grid(metal("#624d55"),8,5,(u,v)=>{
      const [a,b]=edge[Math.round(8*u)], [height,size]=profile[Math.round(5*v)];
      const dz=b*size*w*1.21,dy=height*h;
      return new Vector3(s*(x+a*size*w),y+dy*Math.cos(bend)-dz*Math.sin(bend),z+dz*Math.cos(bend)+dy*Math.sin(bend));
    },(u,v)=>.77+.32*v+.17*Math.cos(Math.PI*8*u));
    for(const side of sides)mesh.gem(metal("#bc8356"),[x*s,y,z+side*w*1.088],[w*.579,h*.55,w*.146],0,4);
  }
  for(let i=-1;i<=1;i++){
    const x=i*.07,y=.055-.012*Math.abs(i);
    block(digits,x,y,.014,.12,.034,.042);
    digits.oval(shine("#ff9126"),[s*x,y+.038,.02],[.024,.012,.029]);
    block(digits,x*.978,y+.065,.036,.583,.029,.036);
  }
  block(palm,-.092,.068,.045,.417,.034,.049);
  palm.gem(shine("#ff902b"),[-s*.106,.097,.073],[.026,.032,.02]);
  block(palm,-.099,.122,.086,.886,.029,.033);
}
export function artisan(id:Figure,guard:Sculpt,upper:Sculpt,lower:Sculpt,palm:Sculpt,s:number){
  const elf=id==="elf";
  const tone=elf?"#bf785f":"#87af43",fabric=elf?"#134e67":"#914723",edge=elf?silver:gold;
  upper.loft(elf?"#315584":tone,[[-.339,.01,.01],[-.302,.049,.043],[-.186,.061,.065],[-.072,.081,.082],[.026,.078,.071],[.057,.012,.01]]);
  if(elf){
    for(let i=0;i<3;i++){
      const y=-i*.038;
      guard.sweep(i%2===0?metal("#33928e"):metal("#315e87"),[[-.083,y+.02,-.041,.035],[0,y+.011,.017,.053,.108],
        [.069,y-.006,.01,.033,.054],[.142,y+.052,-.079,.001]],s);
      guard.line(gold,[[-.017,y+.004,.127],[.054,y-.008,.088],[.103,y+.012,.018],[.133,y+.039,-.047]],.005,s);
    }
  }else{
    guard.oval(fabric,[0,-.01,0],[.118,.094,.111]);
    guard.sweep("#f59436",[[-.086,.032,.057,.024],[-.023,.046,.083,.037],[.069,-.031,.092,.027],[.103,-.067,.025,.01]],s);
    guard.gem(gold,[s*.038,-.021,.103],[.028,.032,.019]);
  }
  lower.loft(tone,[[-.343,.018,.016],[-.3,.036,.039],[-.192,.043,.04],[-.099,.058,.058],[0,.05,.045],[.025,.016,.017]]);
  lower.loft(fabric,[[-.268,.042,.044],[-.243,.044,.046],[-.097,.067,.064],[-.064,.067,.064],[-.039,.059,.057]]);
  for(const [y,r] of [[-.242,.045],[-.218,.048],[-.086,.067]]){
    lower.bezel(edge,[0,y,0],r,r,.006,[1.57,0,0],16);
  }
  lower.gem(edge,[s*.054,-.152,.006],[.014,.062,.022]);
  if(elf && s===1){
    const spell=palm.branch("spell-light",[0,.188,.079]);
    spell.gem(shine("#68fef4"),[0,0,0],[.046,.07,.044],0,5);
    spell.bezel(gold,[0,0,0],.073,.073,.004,[.05,.36,0]);
    spell.bezel(shine("#39dcc6"),[0,0,0],.087,.087,.003,[-.13,1.04,.26]);
    for(const s of sides)spell.gem(shine("#ddfff9"),[s*.094,0,0],[.01,.02,.01],0,4);
    halo(spell.bone,.153,"#61f8dc",.85);
    spell.close();
  }
}
export function pinions(guard:Sculpt,upper:Sculpt,lower:Sculpt,palm:Sculpt,digits:Sculpt,s:number) {
  guard.oval("#34739e",[0,-.016,-.057],[.087,.08,.078]);
  for(let i=0;i<6;i++){
    const k=i/5, x=.106-.193*k, y=.031-.035*k;
    upper.sweep(i%2?"#468fc4":"#285c9e",[[0,y,-.051,.04],[x*.82,-.043,.007,.061,.082],
      [x,-.099,.038,.047,.069],[x+.091,-.199+.061*k,.011,.002]],s);
    lower.sweep(i%2?"#3677bb":"#234b92",[[x*.4,.028,.013,.024],[x*.79,-.054,.015,.061,.059],
      [x,-.144,.029,.036,.049],[x+.032,-.207-.045*k,.006,.002]],s);
    upper.sweep("#a6d5ea",[[x*.74,-.069,.091,.012],[x,-.113,.09,.024,.012],[x+.039,-.155+.041*k,.054,.001]],s);
    const f=.245-.106*Math.abs(k-.33);
    palm.sweep(i%2?"#1d4278":"#2268a2",[[x*.031,.018,.006,.026],[x*.77,-.06,.012,.057,.038],
      [x*1.24,-f*.654,.014,.044,.029],[x*1.72-.029,-f,.018,.001]],s);
    digits.sweep("#97cce2",[[x*.84,.031,.049,.003],[x*1.061,-f*.259,.049,.02,.008],
      [x*1.362,-f*.46,.038,.001]],s);
  }
}
export function hooves(id:Figure,guard:Sculpt,upper:Sculpt,lower:Sculpt,palm:Sculpt,digits:Sculpt,s:number){
  const stag=id==="hart";
  const pelt=stag?"#d2e0e7":"#ab7fb7",dark=stag?"#718da8":"#543f69",toes=metal(stag?"#213750":"#493851");
  for(let i=0;i<3;i++) {
    const y=-.042*i;
    guard.sweep(i%2?pelt:stag?"#b7ceec":"#935f9e",[[-.129,y,-.032,.03],[-.052,y,.021,.062,.096],
      [0,y-.049,.044,.069,.087],[.087,y-.173,-.033,.003]],s);
  }
  upper.loft(pelt,[[-.281,.043,.046],[-.213,.068,.067],[-.134,.087,.101],[-.044,.093,.111],[.034,.087,.089],[.049,.016,.019]]);
  lower.loft(stag?"#c6d7e3":"#6c5277",[[-.297,.037,.034],[-.247,.043,.046],[-.158,.041,.037],
    [-.096,.047,.049],[-.022,.063,.067],[.035,.041,.045],[.054,.01,.01]]);
  lower.loft(dark,[[-.296,.043,.041],[-.256,.046,.047],[-.217,.057,.05],[-.173,.051,.044]]);
  if(!stag){
    for(let i=0;i<3;i++)upper.oval(i%2?"#9674af":"#bda5cb",[s*(.042-.004*i),-.071*i,.013],[.081,.074,.082]);
    upper.bezel(gold,[0,-.17,0],.091,.092,.009,[1.57,0,0],18);
  }
  lower.bezel(stag?silver:gold,[0,-.192,0],.053,.049,.007,[Math.PI*.5,0,0],12);
  // Continue the ram's longer cannon bone through the fetlock.
  if(!stag)lower.loft(dark,[[-.365,.021,.019],[-.334,.045,.044],[-.282,.044,.043],[-.257,.04,.04]]);
  palm.loft(pelt,[[-.093,.048,.06],[-.046,.056,.068],[0,.046,.044],[.032,.009,.011]]);
  for(const i of sides)digits.sweep(toes,[[i*.022,.012,.007,.023,.039],[i*.027,-.033,.021,.031,.046],
    [i*.033,-.088,.041,.034,.059],[i*.034,-.104,.05,.031,.056],[i*.034,-.108,.05,.001,.002]],1,10);
}

export function talons(guard:Sculpt,upper:Sculpt,lower:Sculpt,palm:Sculpt,digits:Sculpt,s:number){
  for(let i=0;i<3;i++){
    const y=-i*.056;
    guard.sweep(i%2?"#75191c":"#ae361d",[[-.104,y,0,.031],[.001,y-.03,.029,.074,.117],[.068,y+.007,.021,.05,.07],[.134,y+.071,-.086,.001]],s);
  }
  upper.loft("#9a281c",[[-.231,.031,.024],[-.192,.062,.063],[-.101,.091,.093],[-.023,.088,.079],[.04,.066,.076],[.081,.003,.003]]);
  lower.loft("#88211b",[[-.237,.041,.041],[-.17,.052,.055],[-.069,.072,.065],[-.012,.08,.077],[.046,.039,.044],[.068,.001,.001]]);
  for(let i=0;i<3;i++){
    const y=-.068*i;
    lower.sweep(metal("#d66027"),[[-.058,y,.014,.017],[0,y-.032,.069,.038,.021],[.061,y-.005,.021,.024],[.09,y+.026,.001,.001]],s);
  }
  palm.oval("#8b2a22",[0,-.012,.018],[.08,.067,.078]);
  for(const i of [-1,0,1]){
    const x=i*.047;
    digits.sweep("#b84026",[[x*.614,.042,.016,.031],[x,-.005,.061,.039],[x*1.15,-.051,.082,.027],[x*1.214,-.079,.081,.005]],s);
    digits.sweep("#fde1a3",[[x,-.021,.09,.016],[x*1.1,-.049,.114,.021],[x*1.23,-.095,.093,.014],[x*1.24,-.109,.053,.001]],s);
  }
}
