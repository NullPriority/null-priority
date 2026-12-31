import {Vector3} from "three";
import {metal,shine,tau,type Paint,type Sculpt,type V} from "../characters/sculpt";
import {hash} from "./motionMath.ts";
import type {Edge} from "./rimMetal";
import type {Pivot} from "./windTrain";

const {sin,cos,PI}=Math;
const bronze=metal("#a86c45"),sun=metal("#e5b879"),iron=metal("#202332"),jade=metal("#277670");
const flat:V=[PI/2,0,0];
function filament(m:Sculpt,tone:Paint,r:number,path:V[]){
  m.sweep(tone,path.map(p=>[...p,r]),1,6,[0,1,0],2);
}

// Two planetary shutters, each driven at its own angular velocity. A
// calibrated arc follows the pitch of the long rim rather than the screen.
export function starChart({m,at,side,small}:Edge,gears:Pivot[]){
  const scale=Array.from({length:29},(_,i)=>at(45+18*sin(.36*i+side),-19,i*39-546));
  filament(m,iron,6,scale);
  filament(m,bronze,1.5,scale.map(([x,y,z])=>[x-5*side,y+5,z]));
  for(let i=0;i<scale.length-1;i++){
    const [x,y,z]=scale[i];
    if(i%4===1)m.oval(shine("#96d1ff",.67),[x,y+8,z],[2.2,2,2.2],undefined,7,4);
    const [xx,,zz]=scale[i+1];
    const n=small?2:4;
    for(let k=0;k<n;k++){
      const s=k/n,px=x+(xx-x)*s,pz=z+(zz-z)*s;
      filament(m,k?bronze:sun,k?.7:1.2,[[px,-14,pz],[px+side*(k?7:14),-12,pz+1]]);
    }
  }
  for(const [i,z] of [-369+side*46, -76-side*60,256+side*83].entries()){
    const [x]=at(i===1?30:39,-23,z);
    const r=i===1?24:17;
    m.oval(i===1?"#455588":"#265767",[x,-24,z],[r,18,r],undefined,20,10);
    m.bezel(bronze,[x,-19,z],r+13,r+13,2.7,flat,32);
    const first=m.vertexCount;
    const orbit=(angle:number,radius:number):V=>[x+radius*cos(angle),-9,z+radius*sin(angle)];
    m.bezel(sun,[x,-11,z],r+7,r+7,1.35,[PI/2+.16,.17,.28],30);
    m.bezel(jade,[x,-13,z],r+3,r+3,2.2,[PI/2-.23,.04,0],26);
    for(const sign of [1,-1]){
      const pos=orbit(i*2.45+sign*PI/2,r+9);
      m.oval(iron,pos,[5.9,5.4,5.9],undefined,9,6);
      m.oval(shine("#afebef",.43),[pos[0],-5,pos[2]],[3.8,2.5,3.8],undefined,9,6);
    }
    gears.push({first,end:m.vertexCount,x,z,ratio:side*(i===1?-.46:.31),continuous:true});
  }
}

// Eventide exposes glowing strata between plates of basalt. The Reach has
// an open gap instead, with intermittent suspended islands of amethyst.
export function fracturedSky({m,at,side,small}:Edge,eclipse:boolean){
  const hot=shine(eclipse?"#e96932":"#9788f5",.59);
  const obsidian:Paint=eclipse?["#403246",.51,.29]:["#252745",.56,.22];
  const count=small?11:18;
  for(let i=0;i<count;i++){
    const h=hash(i*61+side),k=hash(i*17+side);
    const z=(i+.15+.6*h)*1050/count-525, [x]=at(12+28*k,-22,z);
    const r=13+h*17;
    if(eclipse) {
      // Two split basalt faces and a recessed glowing bed. A jagged cut
      // runs between them at the local bedding angle. Leave some seams cold.
      const angle=(k-.5)*2.8+side*.23, gap=1.1+1.5*h;
      const p=(a:number,b:number,y:number)=>new Vector3(
        x+a*cos(angle)-b*sin(angle),y,z+a*sin(angle)+b*cos(angle));
      const split=(t:number)=>r*(.164*sin(t*6+i)+.147*cos(t*11+z));
      const arc=(t:number)=>r*Math.sqrt(Math.max(.003,1-t*t));
      const lift=-8-10*k;
      m.grid(h>.3?hot:iron,3,8,(u,v)=>{
        const t=v*1.98-.99;
        return p(t*r,split(t)+(u-.5)*(gap*2+5),lift-5-3*t);
      },(u,v)=>.4+.67*sin(v*PI),false);
      for(const sign of [-1,1]){
        m.grid(obsidian,6,8,(u,v)=>{
          const t=v*2-1;
          const inner=split(t)+sign*gap;
          const w=arc(t)*(.85+.34*sin(i+4*t));
          const contour=[[0,-23],[0,-1.7],[.07,0],[.53,1.8],[.92,-.2],[1,-5],[1.16,-29]];
          const [fraction,height]=contour[Math.round(6*u)];
          return p(t*r,inner+sign*w*fraction,lift+height-3*t+1.32*sin(5*t+i));
        },(u,v)=>.39+.18*cos(v*tau*2+i)+.36*(1-u),false);
      }
    } else if(h>.18) {
      const point=(a:number,v:number,dy:number):V=>[x+r*v*cos(a),dy,z+r*v*sin(a)*1.3];
      const sections=[[-45,.7],[-32,1.21],[-29,1.19],[-26,1.13],[-20,1.19],[-10,.87],[-8,.53],[-6,.03]];
      m.grid(obsidian,9,7,(u,v)=>{
        const [y,w]=sections[Math.round(v*7)];
        return new Vector3(...point(u*tau+.21*v,w*(.78+.32*sin(u*tau*3+z)),y-5.3*v*cos(tau*2*u+z)));
      },(u,v)=>.45+.44*v+.25*sin(13*u+i));
      // Faceted mineral fans grow from a common socket.
      for(let j=0;j<4;j++){
        const d=5+j*4.6,dx=side*(3.8-j*6.7),dz=(j-1.1)*12;
        const crystal=j===1?hot:j===2?"#795a99":"#435988";
        m.loft(crystal,[[-27,5,6,z,x],[-15,6.5,7,z+dz*.55,x+dx*.55],[-6,5,5,z+dz,x+dx],
          [-3,.08,.12,z+dz*1.29,x+dx-side*d*.4]],undefined,(u,v)=>.38+.56*v+.22*sin(17*u+j),5,1);
      }
    }
    for(let j=0;j<(small?2:6);j++){
      const s=hash(j*19+i*13+side);
      const p=at(8+61*hash(j*7+i*9+side),-8,z+54*s-26);
      m.oval(j===0?sun:hot,p,[.66+1.25*s,.9,.68+s],undefined,6,3);
    }
  }
}

// A pierced pointed arch. Lit bays carry enamel tracery, vaulted niches
// use heavy jambs and a sliver of light in the depth of the stone.
export function lancets({m,at,side,small}:Edge,rose:boolean){
  const n=small?5:8;
  for(let i=0;i<n;i++){
    const z=(i+.46+side*.11)*1040/n-520;
    const chipped=hash(i*115+side)<.27;
    const dark=hash(i*59-side*7)<.38;
    const arc=(s:number,y:number,t:number)=>at(35+s*(chipped?22:27),y,z+t*(chipped?41:55));
    const head=(s:number)=>[arc(s,-18,.98),arc(s,-8,.56),arc(s,-6,-.25),
      arc(.74*s,-5,-.71),arc(0,-7,-1.04)];
    for(const s of [-1,1]){
      const broken=chipped && s===side;
      filament(m,rose?bronze:"#39414c",rose?4.6:8.1,head(s).slice(0,broken?3:5));
      filament(m,rose?sun:jade,1.65,head(.77*s).slice(0,broken?3:5));
    }
    const jadeLight=dark?jade:shine("#66e2be",.48);
    const colors=["#427985","#984d75","#75488e","#a77367"];
    if(rose){
      for(const s of [-1,1]){
        if(chipped&&s===side)continue;
        m.grid(shine(colors[(i+s+1)%4],dark?.05:.26),5,9,(u,v)=>{
          const d=v*1.75-.93,w=1-Math.max(0,-d-.24)**2*1.85;
          return new Vector3(...arc((.08+u*.73)*s*w,-11-4*(u-.4)**2,d));
        },(u,v)=>.37+.44*sin(v*PI)+.32*sin(u*12),false);
      }
      filament(m,bronze,2.4,[arc(0,-7,.94),arc(0,-8,-.89)]);
      m.bezel(chipped?jade:sun,arc(0,-6,-.41),13,13,1.4,flat,19);
      for(let j=0;j<(chipped?0:4);j++){
        const a=j*PI*.5;
        m.oval(shine("#da8e94",.42),arc(cos(a)*.25,-6,sin(a)*.126-.41),[4.5,2,4.5],undefined,7,4);
      }
    }else{
      m.loft("#181d2a",[[-42,21,51,z,at(35,0,z)[0]],[-21,21,51,z,at(35,0,z)[0]],[-19,.1,.1,z,at(35,0,z)[0]]],undefined,undefined,7,1);
      for(const s of [-1,1])filament(m,jadeLight,1.35,[arc(0,-14,.56),arc(.3*s,-11,-.03),arc(0,-13,-.47)]);
      m.oval(jade,arc(0,-11,-.03),[6,5,10],undefined,7,5);
      m.oval(jadeLight,arc(0,-6,-.03),[3,2,6],undefined,7,5);
    }
    filament(m,iron,5,[arc(-1.07,-11,.86),arc(0,-7,.86),arc(1.07,-11,.86)]);
  }
}
