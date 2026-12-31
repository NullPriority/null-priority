import {Vector3} from "three";
import {metal,shine,tau,type Paint,type V} from "../characters/sculpt";
import {hash} from "./motionMath.ts";
import type {Edge} from "./rimMetal";
import type {Pivot} from "./windTrain";

const {sin,cos,PI}=Math;
const verdigris=metal("#398080"),gold=metal("#d69e64");
const pearl:Paint=["#d1ebdc",.21,.34,.085];

// Kelp unfurls from a holdfast. Only the free sections move in the current.
// Ribbed valves are double-walled and hinged at the same point on the bed.
export function shellBed({at,m,small,side}:Edge,pivots:Pivot[]){
  const count=small?6:10;
  for(let i=0;i<count;i++){
    const seed=i*13+side;
    const z=-520+(i+.2+.65*hash(seed))*1040/count;
    const [x]=at(32+17*sin(z),-10,z);
    for(let j=0;j<(small?3:6);j++){
      const first=m.vertexCount;
      const a=hash(j*11+seed)*tau, length=38+hash(seed+j)*51;
      const tone=j%3?"#196667":"#498473";
      m.grid(tone,5,9,(u,v)=>{
        const rib=sin(v*PI)**.73;
        const d=11*(2*u-1)*rib+7*sin(v*9+a)*v;
        return new Vector3(x+d*cos(a)+side*19*sin(4*v+a)*v,
          -23+v*13+rib*(6*sin(PI*u)+2.7*cos(13*v+a)),z+length*v+d*sin(a));
      },(u,v)=>.28+.41*v+.18*sin(PI*u)+.12*cos(u*7),false);
      pivots.push({first,end:m.vertexCount,x,z,ratio:.11+.052*hash(seed-j),surge:a});
    }
    if(i%3===1)continue;
    const yaw=.85*side+sin(z)*.72;
    const scale=.57+.47*hash(91+seed);
    for(const lid of [-1,1]){
      m.grid(lid===1?pearl:verdigris,20,6,(u,v)=>{
        const a=(u-.5)*2.35+yaw,d=v*(25+1.6*cos(tau*9*u))*scale;
        const groove=sin(PI*v);
        return new Vector3(x+cos(a)*d,-16+3.7*v+lid*(groove*6.3+1.3*groove*cos(tau*9*u)),z+sin(a)*d);
      },(u,v)=>.38+.27*v+.25*cos(tau*u*9),false);
    }
    m.oval(shine("#9de8e4",.24),[x-6*cos(yaw),-11,z-6*sin(yaw)],[4,4,4],undefined,10,6);
  }
}

export function coralGardens({at,m,small,side}:Edge,pivots:Pivot[]){
  const beds=small?5:9;
  const skeleton:Paint=["#a34637",.71,.03];
  for(let i=0;i<beds;i++){
    const z=-532+(i+.14+.56*hash(77*i+side))*1060/beds;
    const [x]=at(27+17*sin(z),-10,z);
    const colony=hash(i+23*side);
    // A fan spreads across the reef, following the underlying ledge.
    // Alternate the flow on separate outcrops so it never looks tiled.
    const angle=(hash(i*39+side*12)-.5)*1.7+(i%3===0?PI:0);
    const v=(u:number,y:number,t:number):V=>[x-side*(u*cos(angle)+t*sin(angle)),y,z+t*cos(angle)-u*sin(angle)];
    const tips=small?4:6;
    for(let j=0;j<tips;j++){
      const spread=2*j/(tips-1)-1;
      const length=(41+35*hash(j*3+i))*(1-.39*spread*spread);
      const w=spread*31+12*cos(z);
      const color=colony>.62?skeleton:colony<.25?"#3c8286":j%2?"#d37b63":"#a3515b";
      const first=m.vertexCount;
      const curve=(t:number,offset:number):V=>v(w*t+sin(t*5+colony)*t*7+offset,-24+22*t-6*t*t,t*length);
      m.sweep(color,[[...curve(0,0),4],[...curve(.29,1),2.7],[...curve(.56,0),2.4],
        [...curve(.88,0),1.55],[...curve(1,-1),.8]],1,6,[0,1,0],2);
      for(const k of [1,-1]){
        const f=k===1?.57:.71;
        const tip=curve(f+.18,k*(6+4*hash(11*j)));
        m.sweep(color,[[...curve(f,0),1.9],[...curve(f+.07,4*k),1.3],[...tip,.86]],1,5,[0,1,0],2);
        m.oval(shine("#f6b479",.32),tip,[1.73,1.73,1.73],undefined,5,3);
      }
      pivots.push({first,end:m.vertexCount,x,z,ratio:.06,surge:z*.012+j*.17});
    }
    for(let j=0;j<4;j++){
      const k=hash(i+j*25),size=3.8+5*k,[u,,a]=v(-7+27*hash(j+i),-8,-13*k);
      m.loft(["#b6503d",.69,.05],[[-34,size,size,a,u],[-17,size*.72,size*.72,a,u],
        [-6,size,size,a,u],[-5,size*.69,size*.69,a,u],[-14,size*.47,size*.47,a,u]],
        undefined,(_,f)=>.35+.65*sin(f*PI*.82),9,1);
    }
  }
}

// Cut a dark, open return channel below the tile floor. Worn blocks ride
// above the water at different intervals on the two sides. Glints travel
// down the exposed sections of the trough, never through their bridges.
export function spillway({m,at,small,side}:Edge){
  const stone: Paint=["#213a42",.61,.09], cap: Paint=["#54716e",.57,.15];
  const inner: Paint=["#102328",.72,.06], edge=metal("#8a613c");
  for(const [u,dir] of [[5,1],[64,-1]]){
    const course=[[0,-32],[8,-29],[8,-12],[6,-7],[3,-5],[-2,-5],[-5,-8],[-5,-26]];
    m.grid(stone,course.length-1,6,(s,v)=>{
      const [d,y]=course[Math.round(s*(course.length-1))];
      return new Vector3(...at(u+d*dir,y,1120*(v-.5)));
    },s=>.36+.61*sin(PI*s),false);
    m.sweep(edge,[-556,0,556].map(z=>[...at(u+3*dir,-5,z),1.2]),1,6,[0,1,0],1);
  }
  m.grid(shine("#0c4251",.18),10,small?68:135,(u,v)=>{
    const z=1110*(v-.5);
    const wave=sin(12*u+z*.116)+cos(z*.152-5*u+sin(z*.039));
    return new Vector3(...at(10+49*u,-20+wave*1.12,z));
  },(u,v)=>(.35+.49*sin(u*PI))*(.7+.22*sin(u*19+v*177)),false);
  const count=small ? 6 : 9;
  for(let i=0;i<count;i++){
    const seed=33*i+81*side;
    const z=(i+.5+hash(seed)*.38)*1090/count-558;
    const lip=(x:number,y:number,t:number)=>at(x,y,z+t);
    const span=13+hash(seed+7)*24;
    const split=i%3===1;
    // Recessed lintels carry the aqueduct over an exposed arch.
    for(const [x,w] of [[8,12],[61,11]]) {
      m.sweep(inner,[[...lip(x,-16,-span),w-2,12],[...lip(x,-16,span),w,11]],1,8,[0,1,0],1);
    }
    const rail=(d:number,r:number,paint:Paint)=>{
      m.sweep(paint,[[...lip(5,-14,d),r],[...lip(16,-8,d),r*.92],[...lip(32,-5,d),r*.8],
        [...lip(50,-8,d),r*.94],[...lip(65,-14,d),r]],1,8,[0,1,0],2);
    };
    if(split){
      rail(0,3.5,verdigris);
      rail(6,1.2,edge);
    }else{
      for(const sign of [-1,1]){
        rail(sign*span*.54,5.6,cap);
        rail(sign*span*.54+2,1.45,gold);
      }
      m.oval(stone,lip(32,-8,0),[14,6,span*.65],undefined,9,6);
      m.bezel(gold,lip(32,-4,0),8.6,span*.41,1.4,[PI/2,0,0],16);
      m.oval(shine("#58c5ab",.22),lip(32,-3,0),[6,2,span*.3],undefined,9,5);
    }
  }
}
