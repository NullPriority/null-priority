import {Vector3} from "three";
import {metal,shine,tau,type Paint,type Sculpt,type V} from "../characters/sculpt";
import type {Pivot} from "./windTrain";
import {hash} from "./motionMath.ts";

const {sin,cos,PI,abs}=Math;
const brass=metal("#d28e51"), highlight=metal("#f9d192"), iron=metal("#302636"), oxide=metal("#367370");
export type Edge = { m:Sculpt; side:number; small:boolean; at:(inset:number,height:number,z:number)=>V };

// Cast hoops in the same local vertical frame as the rail. Using a
// horizontal guide vector for a long vertical span can pinch the tubing.
function rod(m:Sculpt,metal:Paint,path:V[],r:number){
  m.sweep(metal,path.map(p=>[...p,r]),1,6,[0,1,0],2);
}

// Arched leather spines, brass bindings and folded bookmarks.
export function folios({m,at,side,small}:Edge) {
  const leather=["#663d2b","#243e42","#733a30","#594030","#2f444e"];
  let z=-523;
  for(let j=0;z<525;j++){
    const h=hash(j*7+side*3),w=small?51+h*13:28+25*h;
    if(j%9===6){
      for(const distance of [17,41])rod(m,oxide,[at(distance,-21,z-8),at(distance,-23,z+w+23)],4);
      z+=w+9;
      continue;
    }
    const d=24+9*hash(j*5+side),tilt=(h-.5)*.19;
    const point=(s:number,t:number,top:number):V=>at(27+d*s+tilt*t*w,top-4*s*s,z+w*(.5+.44*t)+tilt*s*d);
    m.grid(leather[Math.floor(h*leather.length)],8,6,(u,v)=>{
      const a=u*tau;
      const eased=(x:number)=>Math.sign(x)*abs(x)**.34;
      return new Vector3(...point(eased(cos(a)),eased(sin(a)), -38+32*Math.min(1,v*1.8)-(v===1?1:0)));
    },(_,v)=>.61+v*.44);
    // The crown is deliberately arched as it passes over the binding.
    m.grid(leather[Math.floor(h*leather.length)],7,4,(u,v)=>new Vector3(...point(2*u-1,2*v-1,-6-1.8*(2*v-1)**2)),undefined,false);
    if(h>.15)for(const a of [-.79,.79])rod(m,brass,[-1,-.5,0,.5,1].map(u=>point(u,a,-5.4)),.96);
    if(h>.62){
      rod(m,highlight,[point(-.3,-.39,-5.4),point(-.23,0,-5),point(-.3,.39,-5.4)],.8);
      rod(m,brass,[point(.3,-.39,-5.4),point(.23,0,-5),point(.3,.39,-5.4)],.8);
      m.oval(j%3?oxide:shine("#e09c49",.32),point(0,0,-5),[3.9,1.6,5],undefined,8,4);
    }else if(j===4||j===15||j===22){
      const tail=(u:number,v:number)=>new Vector3(...at(32+9*(u-.5)+14*v,-4+2*sin(PI*v),z+w+46*v));
      m.grid("#883523",3,6,tail,undefined,false);
      m.oval(brass,tail(.5,1).toArray() as V,[5,1.7,4],undefined,7,4);
    }
    z+=w;
  }
}

// Expose only sections of the escapement through breaks in the coping.
// The turning pinion above the plate shares the pitch of these teeth.
export function escapement({m,at,side,small}:Edge,pivots:Pivot[]){
  for(const rail of [15,52]){
    const path=(offset:number)=>[-550,0,550].map(z=>at(rail+offset,-26,z));
    rod(m,iron,path(0),8.8);
    rod(m,brass,path(-6),2);
    rod(m,oxide,path(6),2);
  }
  for(let i=0;i<(small?3:5);i++){
    const z=(i+.43+.12*side)*(small?350:209)-521;
    const r=i%2===0?33:24, teeth=i%2===0?18:14;
    const [x,,q]=at(i%2?42:22,-20,z);
    const polar=(a:number,d:number,h:number):V=>[x+d*cos(a),h,q+d*sin(a)];
    m.loft(iron,[[-46,r+3,r+3,q,x],[-26,r+3,r+3,q,x],[-22,r,r,q,x],[-22,.1,.1,q,x]],undefined,undefined,20,1);
    const first=m.vertexCount;
    const section=[[.68,-20],[1,-20],[1,-10],[.92,-8],[.67,-9],[.67,-20]];
    m.grid(i%2?oxide:brass,teeth*4,section.length-1,(u,v)=>{
      const [d,y]=section[Math.round(v*(section.length-1))];
      const tooth=d>.9 && Math.round(u*teeth*4)%4<2?3:0;
      return new Vector3(...polar(u*tau,d*r+tooth,y));
    },(u,v)=>.74+.17*cos(u*tau*teeth)+.25*v,true,false);
    for(let k=0;k<5;k++){
      const a=k*tau/5+z;
      rod(m,brass,[polar(a,2,-13),polar(a+.18,r*.45,-11),polar(a,r*.74,-12)],2.45);
    }
    pivots.push({first,end:m.vertexCount,x,z:q,ratio:side*(i%2?1:-1)*tau/teeth});
    m.oval(iron,[x,-12,q],[10,8,10],undefined,9,4);
    m.oval(shine("#efa448",.33),[x,-5,q],[5,2,5],undefined,8,4);
    // The crosspiece pins the axle, crossing above the turning spokes.
    const ends=[at(3,-13,z-23),at(71,-14,z+23)];
    rod(m,oxide,[ends[0],[x,-5,q],ends[1]],3.7);
    for(const [u,,v] of ends){
      m.oval(iron,[u,-18,v],[8,9,8],undefined,8,5);
      m.oval(highlight,[u,-10,v],[3,2,3],undefined,7,4);
    }
  }
}

export function wildComb({m,at,small,side}:Edge){
  const spacing=small?36:29,r=spacing/Math.sqrt(3);
  for(let i=-1;i<=1020/spacing;i++){
    const band=sin(i*.97+side);
    for(let j=0;j<3;j++){
      const seed=hash(i*5+j+side*117);
      if((j===2&&band<.28)||(j===0&&band>.71)||seed<.16)continue;
      const z=(i+(j%2)*.5)*spacing-506;
      const [x]=at(5+r*1.5*j,-11,z);
      const height=-17+11*seed;
      const align=(p:Vector3)=>{
        const dx=p.x-x,dz=p.z-z;
        p.x=x+dx*cos(PI/6)-dz*.5;
        p.z=z+dz*cos(PI/6)+dx*.5;
      };
      const ring=(u:number,h:number)=>[h,r*u,r*u,z,x] as [number,number,number,number,number];
      m.loft(seed>.48?brass:"#855126",[ring(.992,-43),ring(.992,height-2),ring(.92,height),ring(.79,height),
        ring(.78,height-7),ring(.001,height-8)],align,undefined,6,1);
      if(seed<.62)continue;
      const honey=shine(seed>.85?"#d5781a":"#a54612",.22);
      m.loft(honey,[ring(.78,height-6),ring(.74,height-1),ring(.55,height+1),ring(.05,height+2.1)],
        align,(u,v)=>.72+.36*v+.23*sin(u*tau+z),6,1);
      if(seed>.75)m.oval(shine("#ffe99c",.65),[x-2,height+2.1,z+4],[1.8,1.1,2.1],undefined,6,3);
    }
  }
}
