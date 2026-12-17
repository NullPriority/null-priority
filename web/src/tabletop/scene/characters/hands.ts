import { Vector3 } from "three";
import type { Figure } from "../../motion/figureCatalog";
import { gold, Sculpt, shine, tau, type Paint } from "./sculpt";

// The palm ends in a scalloped row. Each finger begins on exactly one of
// those scallops, so the webbing, knuckles and fingers meet even in a fist.
// Build the open hand, relaxed hand and fist once. The GPU blends adjacent
// shapes on one draw, including the thumb, instead of hinging a row of pegs.
export function shapeHand(palm:Sculpt, id:Figure, side:number, skin:Paint, trim:Paint) {
  const elf=id==="elf", goblin=id==="goblin", plate=id==="orrery"||id==="rook"||id==="keeper";
  const paw=id==="lynx"||id==="fox"||id==="sprout";
  const fingers=paw||goblin?3:4;
  const width=elf?.055:goblin?.062:paw?.076:.073;
  const height=elf?.084:goblin?.078:paw?.064:.081;
  const half=width/fingers;
  const steps=palm.detail==="small"?4:6;
  const point=(x:number,y:number,z:number)=>new Vector3(side*x,y,z);
  const draw=(hand:Sculpt,grip:number)=>{
    const knuckles=(x:number)=>height-.021*(x/width)**2-.008*x/width;
    const joint=(index:number,u:number)=>{
      const k=index-(fingers-1)/2;
      const x=(2*k+Math.sin(tau*u))*half;
      return point(x,knuckles(x),
        .006+Math.cos(tau*u)*half*1.05+.008*(x/width)**2);
    };
    // Heel of the hand, ball of the thumb and transverse arch of the palm.
    hand.grid(skin,steps*fingers*2,10,(u,v)=>{
      const across=(1-Math.abs(2*u-1))*fingers;
      const i=Math.min(fingers-1,Math.floor(across));
      const f=across-i;
      const q=2*across/fingers-1;
      const arch=Math.sqrt(Math.max(0,1-q*q));
      const mount=Math.exp(-7*(q+.51)**2-29*(v-.53)**2);
      const thickness=(elf?.03:goblin?.033:.042)*(.84+.16*Math.sin(Math.PI*v));
      const x=q*width*(.665+.335*Math.sin(Math.min(1,v*1.23)*Math.PI/2))-.008*mount;
      const z=arch*thickness*(u<.5?1:-.88)+.005*q*q+(u<.5?.017*mount:0);
      const hand=point(x,-.046+v*(height+.046),z);
      if(v===0)hand.set(0,-.064,0);
      const seam=joint(i,u<.5?f*.5-.25:.75-f*.5);
      const t=Math.max(0,(v-.49)/.51);
      return hand.lerp(seam,t*t*(3-2*t));
    },(_,v)=>.86+.14*v,true,false,false);

    for(let i=0;i<fingers;i++){
      const k=i-(fingers-1)/2;
      const length=(elf?.105:goblin?.137:paw?.067:id==="moth"?.108:.094)-
        (i===0?.009:i===fingers-1?(goblin?.028:.014):0);
      const flex=grip*(1+.053*k);
      // The middle joint closes first. The tip follows it toward the palm.
      const angles=[.024+flex*.74,.138+flex*1.91,.32+flex*2.82+(goblin?.132*k:0)];
      const spread=(1-grip)*k*(elf?.016:paw?.004:.012);
      const finger=(u:number,t:number,offset=0)=>{
        if(t===0)return joint(i,u);
        const a=Math.min(.43,t), b=Math.min(.316,Math.max(0,t-.43)), c=Math.max(0,t-.746);
        const along=(fn:(x:number)=>number)=>length*(a*fn(angles[0])+b*fn(angles[1])+c*fn(angles[2]));
        const bend=angles[0]+(angles[1]-angles[0])*Math.min(1,Math.max(0,(t-.28)/.28))+
          (angles[2]-angles[1])*Math.min(1,Math.max(0,(t-.64)/.22));
        const tip=Math.max(0,(t-.78)/.22);
        const r=half*(1-.298*t+.073*Math.sin(t*Math.PI*2)**2)*Math.sqrt(Math.max(.0001,1-tip*tip));
        const x=2*k*half+spread*t+r*Math.sin(u*tau);
        const depth=(r*1.05+offset)*Math.cos(u*tau);
        return point(x,height-.009*k*k-.005*k+along(Math.cos)-Math.sin(bend)*depth,
          .006+.008*(x/width)**2+along(Math.sin)+Math.cos(bend)*depth);
      };
      hand.grid(skin,steps*2,steps*2,(u,t)=>finger(u,t),(_,v)=>1+.049*v,true,false,false);
      if(paw){
        const pad=id==="sprout"?"#e8f380":"#eb987c";
        hand.grid(pad,5,5,(u,v)=>finger((u-.5)*.237*Math.sin(v*Math.PI),.32+.474*v,.002),undefined,false);
      }else {
        const enamel=elf?"#e79c87":goblin?"#614332":plate?trim:"#c996e9";
        hand.grid(enamel,5,5,(u,v)=>finger(.5+(u-.5)*.26*Math.sin(v*Math.PI)**.42,
          (plate?.52:.659)+(plate?.382:.261)*v,.0019),undefined,false);
      }
    }
    // Every pose reuses the open hand index, including its joined edges.
    if(grip===0)hand.joinSeams();
    const thumb=elf?.016:goblin?.019:paw?.024:.022;
    hand.sweep(skin,[
      [-width*.29,-.009,.004,thumb*.67],[-width*.53,.017,.019,thumb*1.46],
      [-width*(.883-.095*grip),.039,.028+grip*.018,thumb*1.37],
      [-width*(1.29-.64*grip),.064,.039+grip*.043,thumb*.976],
      [-width*(1.456-1.03*grip),.083,.044+grip*.045,thumb*.79],
      [-width*(1.474-1.174*grip),.089,.042+grip*.046,.001],
    ],side,steps*2,[0,0,1],2);
    if(plate){
      hand.gem(trim,[0,.031,-.041],[.04,.034,.009],0,6);
      hand.gem(id==="rook"?"#76243c":"#223248",[0,.031,-.047],[.029,.026,.006],0,6);
    }
    if(id==="moth"){
      hand.gem(gold,[0,.028,.047],[.035,.036,.007],0,4);
      hand.gem(shine("#ffe1ac",.67),[0,.028,.054],[.021,.024,.004],0,4);
    }
    if(paw)hand.oval(id==="sprout"?"#e8f380":"#eb987c",[0,.026,.044],[.034,.023,.008]);
  };
  draw(palm,0);
  return palm.flex(draw);
}
