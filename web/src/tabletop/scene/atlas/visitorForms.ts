import type { Stage } from "./WorldMoment";
import {worlds,type World} from "../worlds";

const sides=[-1,1];
const {sin,cos}=Math;
export function companion(world:World) {
  if(world==="grove")return "moonmoth";
  if(world==="sakura")return "crane";
  if(world==="maple")return "phoenix";
  if(world==="reef"||world==="transit")return "ray";
  if(world==="jade")return "damselfly";
  if(world==="hive")return "bee";
  if(world==="crypt"||world==="fen")return "wisp";
  if(world==="lido"||world==="tide")return "koi";
  if(world==="forge"||world==="storm")return "phoenix";
  if(world==="glacier")return "drake";
  if(world==="orrery"||world==="clock")return "astrolabe";
  if(world==="voyage"||world==="dune")return "swift";
  if(world==="library"||world==="paper")return "crane";
  return "moth";
}

// The local +X axis follows the curve. Parts move around physical pivots
// so the tail trails the fish and each flight feather folds on the downbeat.
export function sculptVisitor(stage:Stage,world:World,seconds:number,rest:number) {
  const {part,compose,bar,halo}=stage;
  const w=worlds[world],kind=companion(world);
  const tint=w.fire,edge=w.glint,gold="#ffe59b",ink="#23193a",pearl="#fff4da";
  const t=seconds;
  if(kind==="ray"){
    // The shoulder leads a travelling wave out to the tips. Plates overlap
    // along the span, so the spotted mantle stays whole at full extension.
    const dusk=world==="transit",paint=dusk?"#51478a":"#104268";
    const rim=dusk?"#b9a1ff":"#4ecfcb",beat=t*(dusk?3.7:5.1);
    part("pearl",2,0,0,13,3.9,8.6,paint);
    part("prism",0,3.6,0,12,1.4,3,rim);
    for(const side of sides){
      part("prism",13,0,side*5,6.9,1.7,2.2,rim,side*.23);
      part("pearl",10,2.6,side*5.6,2.4,1.9,1.9,ink);
      part("light",11,4,side*5.6,.82,.69,.99,edge);
      let y=0;
      for(let i=0;i<7;i++){
        const z=4.5+i*2.97,x=1-i*.61-i*i*.104;
        const tilt=.71*sin(beat-.31*i)*(1-.49*rest);
        y+=2.89*sin(tilt);
        const span=13-i*1.6;
        part("pearl",x,y,side*z,span,2.16-.20*i,4.4,paint,-.16*side,-side*tilt);
        part("prism",x+span*.71,y+1,side*z,span*.31,1.23,3.7,rim,-side*.57,-side*tilt);
        part("light",x-.73,y+2.4-i*.19,side*z,.96,.71,.81,i%2?rim:pearl);
      }
    }
    let z=0;
    for(let i=0;i<9;i++){
      const v=(i+1)*.55*sin(beat-.38*i);
      bar(-8-i*2,0,z,-10-i*2,0,v,1.51-i*.135,i>5?rim:paint,i>5);
      z=v;
    }
    return;
  }
  if(kind==="damselfly"||kind==="bee"){
    const bee=kind==="bee",body=bee?"#ffad24":"#20b7a0";
    part("pearl",3,0,0,6.6,4.5,4.7,bee?"#794325":"#215744");
    part("pearl",9,0,0,3.7,3.5,4.2,body);
    if(bee){
      part("pearl",-7,.3,0,8.2,5.2,5.3,body);
      for(const x of [-11,-6])part("pearl",x,.3,0,1.54,x===-6?5.5:4.89,x===-6?5.5:4.89,ink);
    }else{
      for(let i=0;i<8;i++)part("pearl",-3-2.7*i,.3,i*.183*sin(t*4-.44*i),2.1,1.8-.1*i,1.8-.1*i,i%2?body:"#285877");
    }
    for(const s of sides){
      part("pearl",10,1,s*3.2,2.58,2.63,2.3,ink);
      part("light",11,3.3,s*3.2,1.2,.88,.77,pearl);
      if(bee)bar(11,1,s*2,16,2.1,s*6,.57,gold);
      for(const fore of [1,-1]){
        const angle=t*(bee?27:19)+fore*.91;
        const length=(bee?8.3:11.7)+(fore===1?.9:0);
        compose(fore*2.84,1,s*2,s*(fore*.35-.22),1,()=>{
          part("prism",0,0,s*length,bee?4.96:3.1,.8,length,bee?"#f9cc7b":"#70d2d2");
          bar(0,.62,0,0,.63,s*length*1.93,.43,pearl,true);
          part("light",0,.92,s*length*1.54,1.44,.44,2.3,edge);
        },-s*(.47+.55*sin(angle)));
      }
    }
    return;
  }
  if(kind==="wisp"){
    const fungus=world==="fen",filaments=fungus?7:4;
    const inhale=.92+.17*sin(t*5);
    part("pearl",6,0,0,6.8,9*inhale,10.8*inhale,ink);
    part("pearl",8,1,0,6.75,8.4*inhale,10*inhale,tint);
    part("light",10,8*inhale,0,4.1,1.7,4.3,edge);
    for(let i=0;i<filaments;i++){
      const a=i*6.283/filaments+t*1.55,r=inhale*7;
      let y=cos(a)*r,z=sin(a)*r;
      for(let k=0;k<6;k++){
        const b=a+k*.39;
        const u=cos(b)*(r+k*.51)+k*sin(t*5.9-k*.72);
        const v=sin(b)*(r+k*.51)+k*cos(t*4.8-k*.72);
        bar(3-k*4,y,z,-1-k*4,u,v,1.7-k*.21,i%3===0?edge:tint,true);
        y=u;z=v;
      }
      if(fungus)part("light",-22,y,z,1.42,1.17,1.17,pearl);
    }
    return;
  }
  if(kind==="koi"){
    const wave=sin(t*9);
    const crown=world==="tide"?"#4da0e1":"#ff6c35";
    const fin=world==="tide"?"#8bdaef":"#ffac52";
    part("pearl",3,1,0,15,7,7.7,pearl);
    part("pearl",10,3,0,7.3,5.8,6.7,crown);
    part("pearl",1,6,-2,6,2.4,4.6,ink,.14);
    part("pearl",-6,5,2,5,1.9,4.3,crown);
    part("prism",-3,8,0,8,3.5,1.4,pearl,0,0,.17);
    for(const side of sides){
      part("pearl",13,5,side*5,1.9,1.4,1.65,ink);
      part("light",14,5.7,side*5,.7,.8,.8,gold);
      compose(2,0,side*6,side*(-.45-.18*wave),1,()=>{
        part("pearl",-3,1,side*4,6.6,1.3,4,fin);
        bar(-1,1.8,0,-6,2,side*6,.6,gold);
      },side*.25*wave);
    }
    compose(-7,0,0,wave*.31,1,()=>{
      part("pearl",-4,.5,0,9,4.7,4.7,pearl);
      part("pearl",-6,3,0,4,2,3,crown);
      compose(-11,0,0,sin(t*9-.85)*.59,1,()=>{
        for(const s of sides)part("prism",-5,1,s*3,8,2.3,3.8,fin,s*.54);
      });
    });
    return;
  }
  if(kind==="astrolabe"){
    part("light",0,0,0,5,6,5,edge);
    for(let i=0;i<3;i++){
      const a=t*(1.1+i*.28)+i*1.38;
      halo(0,0,0,11+i*4,i===0?pearl:tint,a,.56+i*.58);
      const r=13+i*4;
      part("pearl",cos(a)*r,4*sin(a*2),sin(a)*r,3.8,3.8,3.8,i===1?gold:edge);
    }
    return;
  }
  const lunar=kind==="moonmoth";
  const bird=kind!=="moth"&&!lunar,drake=kind==="drake";
  const core=world==="forge"?"#ffbc44":bird?pearl:tint;
  const beat=sin(t*(drake?5.8:bird?9:lunar?11:17)+.44*sin(t*4))*(1-.7*rest);
  if(lunar){
    // A pair of silk streamers, articulated behind the hindwing.
    for(const s of sides){
      let y=0,z=s*7;
      for(let i=0;i<8;i++){
        const h=2.5*sin(t*8-i*.54),r=s*(8+2.6*sin(t*5-i*.57));
        bar(-7-2.35*i,y,z,-9.35-2.35*i,h,r,1.15-i*.06,i%2?"#85ead0":"#fffac5",true);
        y=h;z=r;
      }
      part("light",-26,y,z,2,1,1.55,"#ffce58");
    }
  }
  part("pearl",-1,0,0,bird?12:11,4.3,4.2,core);
  part("pearl",8,2,0,5.8,5.3,5.1,bird?pearl:edge);
  if(bird){
    part("prism",14,2,0,kind==="crane"?8.5:5,1.8,2,gold);
    if(drake){
      for(const s of sides)part("prism",5,6,s*4.6,7,1.52,1.89,tint,s*.48);
      for(let i=0;i<10;i++)part("pearl",-8-1.89*i,1,sin(t*4-.33*i)*i*.65,2.19,3.2-i*.29,3.1-i*.28,tint);
    }else for(let i=-1;i<=1;i++){
      if(kind==="swift"&&!i)continue;
      part("prism",-15+2*Math.abs(i),1.5,i*3,10,1.5,2.4,i?edge:tint,.29*i,0,.11);
    }
  }
  for(const s of sides){
    part("pearl",10,4,s*3.7,1.5,1.5,1.4,ink);
    if(!bird)bar(9,4,s*2,16,8,s*6,.61,gold,true);
    compose(1,1,s*3,0,1,()=>{
      if(bird){
        part("prism",-1,0,s*6,10,2.8,9,core);
        for(let i=0;i<6;i++){
          const a=s*(.01+i*.123);
          part("prism",4-i*3.5,1,s*(15-i*.97),2.95,1.71,11.6-i*.88,i%2?tint:edge,-a);
          part("light",4-i*3.5,2,s*(14-i*.97),.8,.71,8-i*.54,gold,-a);
        }
      }else{
        for(const k of [-1,1]){
          const scale=k<0?.76:1;
          part("pearl",k*6,0,s*11,8*scale,1.9,13*scale,ink,s*k*.35);
          part("pearl",k*6,.6,s*10,7*scale,1.96,11*scale,lunar?(k>0?"#38c9aa":"#afffaa"):k>0?tint:edge,s*k*.35);
          part("light",k*7,2.64,s*13,3,1,3,gold);
          part("pearl",k*7,3,s*13,1.65,1,1.65,ink);
        }
      }
    },-s*(.4+(kind==="swift"?.52:.82)*beat+.48*rest));
  }
}
