import {coralGardens,shellBed,spillway} from "./livingShore";
import {starChart,fracturedSky,lancets} from "./starMargin";
import { Group, Mesh, Vector3 } from "three";
import { Sculpt,metal,type Paint,type V } from "../characters/sculpt";
import {hash} from "./motionMath";
import {windTrain,type Pivot} from "./windTrain";
import {escapement,folios,wildComb} from "./rimMetal";
import {agedBronze,sanctuaries} from "./sanctuary";
import {beds} from "./substrate";
import {lightCourse,type BankLight} from "./bankLight";
import {limit} from "./gutter";
import type {World} from "../worlds";

const {sin,cos,PI}=Math;
type Kind="woodland"|"cliffs"|"sea"|"instrument"|"stone"|"garden";
const kind:Partial<Record<World,Kind>>={
  maple:"woodland",sakura:"woodland",grove:"woodland",fen:"woodland",
  reef:"sea",tide:"sea",lido:"sea",jade:"garden",paper:"garden",
  clock:"instrument",storm:"instrument",transit:"instrument",orrery:"instrument",eclipse:"instrument",
  rose:"stone",crypt:"stone",library:"stone",hive:"stone",
  dune:"cliffs",glacier:"cliffs",forge:"cliffs",
};

// Two carved troughs are one batched scene mesh. All crests stay below
// card height. Illumination comes from the same sky and rake as the cards.
export function groundcraft(world:World,small:boolean,pitched:boolean,light:BankLight){
  const material=agedBronze(world);
  lightCourse(material,world,light);
  const m=new Sculpt(new Group(),material,"small");
  const {metal:alloy,high}=beds[world];
  const {glass,stone}=sanctuaries[world];
  const family=kind[world];
  const pivots:Pivot[]=[];
  const salt=world.charCodeAt(0)+world.length*37;
  const metalwork=metal(alloy), edge=metal("#c29c67"),shadow=metal("#352e34");
  const heat:Paint=[glass,.42,.05,.65];
  const ice=world==="glacier", lava=world==="forge";
  for(const side of [-1,1]){
    let seed=salt+side*7;
    const random=()=>hash(seed++);
    function at(u:number,h:number,z:number):V{return [side*(limit(z,pitched)-u),h,z];}

    // Long courses have a wide heel below the coping. The outer course
    // disappears under the bank in a few places rather than framing the UI.
    function vein(u:number,r:number,wobble:number,tone:Paint,h=-16,offset=0){
      const path:V[]=[];
      for(let i=0;i<=29;i++){
        const t=i/29,z=t*1080-540;
        const x=u+wobble*(.6*sin(t*14+seed)+.37*cos(t*24+seed*.71));
        path.push(at(x+offset,h+3*cos(t*17),z));
      }
      m.sweep(tone,path.map(p=>[...p,r]),1,7,[0,1,0],2);
    }
    if(beds[world].course!=="continuous"){
      // An extruded return closes the cut side of the dais. Without this
      // small coping the light cannot reach under the slabs at a shallow angle.
      const section=[[81,-3],[78,-1.4],[74,-1.8],[71,-4],[69,-12],[61,-24],[53,-30],[36,-39]];
      m.grid([stone,.67,.19],section.length-1,14,(u,v)=>{
        const [x,h]=section[Math.round(u*(section.length-1))];
        return new Vector3(...at(x,h,1150*(v-.5)));
      },(u,v)=>.77+.17*cos(11*v)+.21*(1-u),false);
      m.sweep(metalwork,[...[-575,0,575].map(z=>[...at(76,-2,z),1.1] as [number,number,number,number])],1,6,[0,1,0],1);
    }
    const edgeModel={m,side,small,at};
    if(world==="lido"){spillway(edgeModel);continue;}
    if(world==="tide")shellBed(edgeModel,pivots);
    if(world==="reef")coralGardens(edgeModel,pivots);
    if(world==="orrery"){starChart(edgeModel,pivots);continue;}
    if(world==="eclipse"||world==="transit"){fracturedSky(edgeModel,world==="eclipse");continue;}
    if(world==="crypt"||world==="rose"){lancets(edgeModel,world==="rose");continue;}
    if(world==="library"){folios(edgeModel);continue;}
    if(world==="clock"){escapement(edgeModel,pivots);continue;}
    if(world==="hive"){wildComb(edgeModel);continue;}
    if(family==="woodland"||family==="garden"){
      const moss=world==="grove", maple=world==="maple", blossom=world==="sakura",fen=world==="fen";
      const bark=fen?"#342a51":blossom?"#463036":moss?"#414331":"#4b372d";
      const leaf=maple?["#94341a","#c66626","#662b23","#d59031"]:
        blossom?["#b46070","#733a5b","#df8390","#f4b2ab"]:
        fen?["#1d6569","#715281","#389797","#57577b"]:["#246058","#5b7f46","#33573b","#84a957"];
      if(world==="paper"){
        for(let i=0;i<4;i++)vein(23+i*12,i%2?5:1.7,39,i%2===0?metalwork:"#2b696e",-23+i*3);
      }else{
        vein(33,13,42,bark,-27);vein(21,7,39,metalwork,-19);
        vein(51,4,33,bark,-17);
      }
      const clusters=small?5:9;
      for(let i=0;i<clusters;i++){
        const z=(i+.23+random()*.56)*1030/clusters-525;
        const u=random()*14,d=48+random()*42;
        const length=49+random()*79;
        const turn=random()>.42?1:-1;
        m.sweep(bark,[[...at(u-14,-37,z),13],[...at(u+16,-19,z+18*turn),7],
          [...at(d*.63,-13,z+length*.38*turn),4],[...at(d,-11,z+length*turn),.32]],1,7,[0,1,0],2);
        const leafCount=blossom?4:small?5:11;
        for(let j=0;j<leafCount;j++){
          const t=(j+.5)/leafCount;
          const base=u+(d-u)*t,z0=z+t*length*turn,h=-15+random()*6;
          const a=PI*random()*2,l=8+random()*(world==="jade"?36:22);
          const petals=blossom?5:1;
          for(let petal=0;petal<petals;petal++){
            const angle=a+petal*PI*.4;
            const size=blossom?l*.44:l*1.22;
            const wide=blossom?size*.95:world==="jade"?7:10;
            const tone=leaf[Math.floor(4*random())];
            m.grid(tone,3,4,(s,v)=>{
              const across=(s-.5)*wide*sin(v*PI)**.7;
              return new Vector3(...at(base+v*size*cos(angle)-across*sin(angle),
                h+v*4+Math.abs(across)*.6,z0+v*size*sin(angle)+across*cos(angle)));
            },(s,v)=>.53+.38*v+.21*sin(PI*s),false);
          }
          if(blossom||fen&&j%3===0)m.oval(heat,at(base,-7,z0),[2.2,1.6,2.2],[0,0,0],7,4);
        }
      }
    }else if(family==="cliffs"||family==="sea"){
      const marine=family==="sea";
      if(lava){
        vein(77,9,18,["#c34315",.58,.09,.69],-18);
        vein(77,2,18,["#ffc767",.4,.16,.79],-9);
      }else if(marine){
        vein(43,2.2,23,metalwork,-14);vein(62,1.5,23,metalwork,-17);
      }else if(!ice){
        vein(62,3,21,metalwork,-12);
      }
      const count=marine?(small?6:14):(small?13:30);
      for(let i=0;i<count;i++){
        const z=(i+random())*1040/count-520, u=-9+random()*73;
        const r=(marine?11:15)+random()*22;
        const x=side*(limit(z,pitched)-u);
        const crest=marine?-21+random()*9:-17+random()*13;
        const tip=ice?15+random()*20:random()*6;
        const color=ice?(i%2?"#63a5bc":"#346f8e"):lava?(i%4?"#4c3631":"#723a22"):
          marine?stone:i%5?"#69422a":high;
        m.loft(color,[[-54,r,r*1.53,z,x],[-30,r*1.31,r*1.42,z,x],
          [crest-5,r*.82,r*1.15,z+4,x-side*.18*r],[crest,r*.39,ice?.19:r*.56,z-6,x-side*tip],
          [crest+1.8,.01,.01,z-4,x-side*tip]],
          (p,a,v)=>{p.y+=2.6*sin(v*PI)*sin(3*a+x);p.x+=2.5*sin(v*PI)*sin(2*a+z);},
          (a,v)=>.41+.19*sin(13*a+x)+.64*v,ice?5:7,1);
        if(ice&&i%2===1)m.line(["#aff5fc",.18,.14,.28],[[x,-25,z-4],[x-side*tip,-6,z-6]],1,1,5,1);
      }
    }else{
      // Stormwatch. The copper rings wrap real ceramic insulators and
      // the bright conductor returns down their centre.
      for(const [u,w,y] of [[18,7,-27],[41,2.6,-15],[61,1.6,-10]]){
        vein(u,w,18,u===18?shadow:u===41?metal("#795243"):metalwork,y);
      }
      vein(35,1.82,18,heat,-10);
      for(let i=0;i<(small?3:4);i++){
        const z=(i+.3+.4*random())*1040/(small?3:4)-520;
        for(const k of [-2,-1,0,1,2]){
          const base=z+k*9.4;
          const r=k%2===0?14:19;
          m.sweep(k%2===0?metalwork:edge,[[...at(35,-19,base-2.5),r],[...at(35,-19,base+2.5),r]],1,10,[1,0,0],1);
        }
        for(const k of [-1,1])m.oval(heat,at(35,-7,z+23*k),[4,4,6],undefined,8,4);
      }
    }
  }
  const geom=(m.close().children[0] as Mesh).geometry;
  // Keep every high point below the cards even if a stem is tilted.
  const pos=geom.getAttribute("position");
  for(let i=0;i<pos.count;i++)pos.setY(i,Math.min(-.9,pos.getY(i)));
  geom.computeVertexNormals();
  // The jewellery and local lamps carry the highlights. Use darker,
  // patinated metal on the footing so their supports recede.
  const tint=geom.getAttribute("color");
  const finish=geom.getAttribute("finish");
  for(let i=0;i<tint.count;i++){
    const scale=finish.getY(i)>.3?.36:finish.getZ(i)>.1?.62:1;
    tint.setXYZ(i,tint.getX(i)*scale,tint.getY(i)*scale,tint.getZ(i)*scale);
  }
  return {geom,material,step:pivots.length?windTrain(geom,pivots,light):undefined};
}
