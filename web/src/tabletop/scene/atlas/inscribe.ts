import {worlds,type World} from "../worlds";
import {jet} from "./spillJets.ts";
import type {Trace,Point} from "./threads";

const {sin,cos,PI}=Math;
const tau=PI*2;
const along=([x,y,z]:Point,[a,b,c]:Point)=>(u:number):Point=>[x+(a-x)*u,y+(b-y)*u,z+(c-z)*u];

// Paths are sampled once on a gesture. Coordinates are millimetre-like
// table units, with y pointing up and positive z toward the player.
export function inscribe(world:World,serial:number,ambient:boolean,trace:Trace){
  const rare=!ambient && serial%3===0;
  let seed=serial*15731+world.charCodeAt(0)*287+world.length;
  const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
  const side=rand()<.5 ? -1 : 1;
  const {glint,fire}=worlds[world];
  const a=rand()*PI*2;

  switch(world){
    case "fen":
    case "storm":
    case "glacier":
    case "forge":{
      // Fungal runners curl and branch along the grain. Frozen facets make
      // 60-degree changes in direction. Lightning takes a broken fast path
      // above the floor. Magma seeps through a single slow fault line.
      const frost=world==="glacier", root=world==="fen", arc=world==="storm";
      const branch=(x:number,z:number,angle:number,length:number,start:number,depth:number)=>{
        const steps=depth ? 10 : 6, distance=length/steps;
        const path:Point[]=[[x,.33,z]];
        for(let i=0;i<steps;i++){
          angle+=root ? .24*sin(2*x/55+z/13+a)+.23*(rand()-.5)
             : frost ? (i===4 ? PI/3*side : 0) : .58*(rand()-.5);
          const theta=angle+(arc ? (rand()-.5)*1.86 : 0);
          const px=x+cos(theta)*distance,pz=z+sin(theta)*distance;
          if(depth && (i===2||i===6))branch(x,z,angle+(i===2?1:-1)*(frost?PI/3:.6+rand()*.47),
            length*(.21+rand()*.29),start+(i/steps)*(arc?.14:.34),0);
          x=px;z=pz;
          path.push([x,arc?2+rand()*7:.31,z]);
        }
        // Share vertices across each bend. Taper once at the growing tip,
        // never at the root of each segment.
        trace(u=>path[Math.round(u*steps)],{
          ink:depth?fire:glint,width:depth?(arc?4.1:3.2):1.95,
          start,span:arc?.49:.74,tail:arc?1.59:1.1,gain:depth?1:.66,steps});
      };
      const arms=arc?3:frost?4:root?4:2;
      for(let i=0;i<arms+(rare?1:0);i++){
        const angle=a+i*(frost ? PI/3 : 2*PI/arms)+(frost?0:.64*rand());
        branch(0,0,angle,78+rand()*62,.015+.075*rand()+(arc?i*.059:0),1);
      }
      if(arc||world==="forge"){
        for(let i=0;i<(rare?18:10);i++){
          const v=rand(), dx=(rand()-.5)*135, dz=(rand()-.5)*94;
          trace(t=>[dx*t,1+sin(PI*t)*(35+v*62),dz*t],{
            ink:i%3?fire:glint,width:1.7+v*2,start:.04+rand()*.28,span:.28+v*.34,tail:.13});
        }
      }else if(root){
        for(let i=0;i<17;i++){
          const x=(rand()-.5)*109,z=(rand()-.5)*102;
          trace(t=>[x+24*t,1+40*t,z+8*sin(x+t*3)],{
            ink:i%3?glint:fire,width:2+rand()*2,start:.19+rand()*.23,span:.5,tail:.15});
        }
      }
      break;
    }
    case "library":{
      // Ink escapes the gilt edge as the binding opens.
      for(let i=0;i<14;i++){
        const x=(rand()-.5)*142,z=rand()*60-39;
        trace(t=>[x+side*13*t,4+t*51,z-14*t],{ink:glint,width:2.6,start:.16+rand()*.31,span:.48,tail:.06});
      }
      break;
    }
    case "clock":{
      // Successive banks of teeth catch the light as the escape wheel
      // advances. Each soundless 'tick' ignites the next bent track.
      for(let j=0;j<(rare?4:3);j++){
        const r=86-j*17, start=.12*j;
        trace(t=>[side*(r*sin((t-.4)*1.74)),.6,69-r*cos((t-.4)*1.74)],{
           ink:j%2?glint:fire,width:3.6,start,tail:.55,span:.57});
        for(let i=0;i<12;i++){
          const theta=(i/11-.4)*1.74;
          trace(t=>[side*(r-t*(i%3?5:10))*sin(theta),.6,69-(r-t*(i%3?5:10))*cos(theta)],{
            ink:glint,width:3.9,start:start+.28*i/11,span:.49,tail:3,steps:5,continuous:true});
        }
      }
      break;
    }
    // Moonpool bends the pool itself where the stone strikes.
    case "tide":break;
    case "paper":
    case "jade":{
      const ink=world==="paper";
      for(let i=0;i<4;i++){
        const k=i/10, offset=(rand()-.5)*18, length=117+rand()*62;
        trace(t=>{
          const pitch=sin(t*PI);
          const x=side*((t-.5)*length+offset);
          if(ink)return [x,.85,6*k+24*sin(t*PI*2.6+a+k*.92)*pitch+offset];
          return [side*(36*cos(5*t-k)+offset),1+pitch*(11+17*k),x*.83];
        },{ink:i%4?fire:glint,width:(ink?1.25:3.5)*(1-.6*k),start:k*.27,span:.64+rand()*.11,
          tail:ink?.83:.3,steps:29,gain:ink?.19:i%3?.55:.87});
      }
      break;
    }
    // The bearing is a physical part of the table in Terrain.
    case "voyage":break;
    case "lido":{
      // Spray returns to the pool where each stream actually touches down.
      for(let i=0;i<(rare?7:5);i++){
        const {sourceX,sourceZ,dx,dz,start,flight}=jet(i,serial);
        for(let j=0;j<4;j++){
          const a=rand()*tau, h=rand()*12+8, run=rand()*19+9;
          trace(t=>[sourceX+dx+run*t*cos(a),.5+4*h*t*(1-t),sourceZ+dz+run*t*sin(a)],{
            ink:j===1?glint:fire,width:1.65+rand(),tail:.13,
            start:start+flight+j*.051,span:.14,steps:12,gain:.68});
        }
      }
      break;
    }
    case "reef":
    case "grove":
    case "crypt":{
      const sparks=world==="grove",veil=world==="crypt";
      const twist=side*(.58+rand()*.38);
      for(let i=0;i<(rare?38:25);i++){
        const l=rand(),x=(rand()-.5)*(veil?47:129),z=(rand()-.5)*(veil?38:87),d=rand()*6.28;
        trace(t=>{
          if(veil)return [x+36*sin(6*t*twist+l),t*(98+36*l),z+17*sin(t*7+l)];
          if(sparks)return [x+48*sin(t*4+d),2+49*sin(PI*t),z+37*t+11*cos(7*t+d)];
          return [x+4*cos(t*8+d)+twist*34*t*t,2+t*(80+l*52),z+4*sin(t*8+d)];
        },{ink:i%3?fire:glint,width:veil?3+rand()*6:2+rand()*4.5,
          start:rand()*.29,span:.45+.27*l,tail:veil?.58:sparks?.067:.033,
          gain:veil?.13:1,steps:28});
      }
      break;
    }
    case "maple":
    case "sakura":
    case "dune":{
      // Local breeze catches the petals, dry leaves or grains above it.
      const sand=world==="dune";
      for(let i=0;i<(sand?37:7);i++){
        const x=(rand()-.5)*58,z=(rand()-.5)*69,y=rand()*(sand?7:47);
        trace(t=>[side*(x+192*(t-.47)),1+y*sin(t*PI),z+sin(t*5.5+a+y*.08)*(sand?12:25)],
          {ink:sand?i%5?"#e4b274":"#fff1b4":glint,width:2+rand()*1.4,start:rand()*.35,span:rand()*.22+.41,
           tail:sand?.052:.059,gain:sand?.62:.47});
      }
      break;
    }
    case "rose":{
      // A narrow caustic splits as it passes the bevel of a glass pane.
      trace(t=>[(t-1)*88*side,2,42*(1-t)],{ink:glint,width:4.8,span:.48,tail:.67});
      for(let i=0;i<12;i++){
        const theta=i*.137-.83;
        const r=55+rand()*47;
        trace(t=>[r*t*cos(theta)*side,.44,r*t*sin(theta)],{
          ink:["#ffa260","#f0699c","#bf87f7","#70bed2"][Math.floor(i/3)],
          width:i%3?2:6,start:.22+.011*i,span:.58,tail:.79});
      }
      break;
    }
    case "hive":{
      // Drifting pollen catches the local light as the cells fill.
      for(let i=0;i<(rare?18:11);i++){
        const x=(rand()-.5)*103, z=(rand()-.5)*47, speed=rand()*43+24;
        trace(t=>[x+side*23*t+5*sin(t*7+i),2+speed*t,z+9*sin(i+t*4)],{
          ink:i%3?glint:fire,width:1.3+rand()*1.5,tail:.072,steps:22,span:.53,start:.12+rand()*.31});
      }
      break;
    }
    case "orrery":{
      let x=-90*side,z=-12;
      for(let i=0;i<(rare?12:8);i++){
        const nx=x+side*(11+rand()*19),nz=rand()*68-34,start=.045*i;
        trace(along([x,.3,z],[nx,.3,nz]),{ink:fire,width:1.44,start,span:.42,tail:2,steps:6});
        for(let j=0;j<2;j++)trace(t=>[nx+(j?0:t-.5)*19,1,nz+(j?t-.5:0)*24],{
          ink:j?glint:fire,width:3.4,start:start+.04,span:.38,tail:4,steps:9});
        x=nx;z=nz;
      }
      break;
    }
    case "transit":{
      for(let i=0;i<(rare?24:14);i++){
        const x=(rand()-.5)*92,z=(rand()-.5)*138,f=rand();
        trace(t=>[x+side*(t*t-.45)*151,(1-t)*(96-f*74),z+t*47],
          {ink:i%3?glint:fire,width:2+rand()*4.5,start:.54*rand(),span:.25+.21*f,tail:.39});
      }
      break;
    }
    case "eclipse":{
      for(let i=0;i<(rare?24:16);i++){
        const theta=rand()*6.28,r=64+rand()*62,h=rand()*33;
        trace(t=>[r*(1-t)*cos(theta+side*t*4.8),1+h*t*t,r*(1-t)*sin(theta+side*t*4.8)*.56],
          {ink:i%4?fire:glint,width:1.6+rand()*2.5,start:.35*rand(),span:.61,tail:.34,steps:30});
      }
      break;
    }
    default:{
      const unhandled:never=world;
      return unhandled;
    }
  }
}
