import type {World} from "./worlds";
import {beds} from "./atlas/substrate.ts";
import { createSeededRng } from "../../seededRng.ts";

// Generate material only. There is no perspective, light, scenic artwork,
// shadow or object silhouette in this texture. Its first row is the near
// edge, matching Three's unflipped DataTexture and the resize bridge.
const rgb=(hex:string)=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16));
export function pigment(world:World,width:number){
  const height=Math.round(width/1.6), config=beds[world];
  const {grain}=config, low=rgb(config.low), high=rgb(config.high);
  const random=createSeededRng([...world].reduce((n,c)=>Math.imul(n,31)+c.charCodeAt(0),97));
  const next=()=>random()-.5;
  const data=new Uint8ClampedArray(width*height*4);
  // This also runs synchronously for the first, low-resolution frame.
  // Fill in place to avoid Array.from's per-entry callback overhead.
  const table=new Float32Array(65536);
  for(let i=0;i<table.length;i++)table[i]=next();
  const wood=grain==="oak"||grain==="lacquer";
  const vertical=world==="voyage"||world==="paper";
  const {sin,abs}=Math;
  function noise(x:number,y:number){
    const ix=Math.floor(x),iy=Math.floor(y),a=x-ix,b=y-iy;
    const u=a*a*(3-2*a),v=b*b*(3-2*b);
    const k=(ix+iy*251)&65535;
    return (table[k]*(1-u)+table[(k+1)&65535]*u)*(1-v)+
      (table[(k+251)&65535]*(1-u)+table[(k+252)&65535]*u)*v;
  }
  const step=1600/width;
  for(let row=0;row<height;row++)for(let col=0;col<width;col++){
    const x=step*col,z=step*(height-1-row);
    const broad=noise(x*.0057,z*.0057);
    const vein=noise(.017*x+broad,.017*z+broad*.52);
    const mid=noise(.054*x,.054*z),tooth=noise(x*.18,z*.18);
    let f=.38+.34*broad+.21*vein+.091*mid+.063*tooth;
    if(world==="grove"){
      // Avoid the square lattice of the shale grain. Follow two warped,
      // oblique grain directions, with fine fibres across the moss beds.
      const warp=noise(.019*x-.014*z+.83*broad,.014*x+.019*z-.92*vein);
      const a=.81*x+.58*z+23*warp+9*mid;
      const b=.81*z-.58*x-17*vein+16*warp;
      const bed=noise(.008*a+.52*warp,.017*b);
      const fleck=noise(.087*a+.74*warp,.126*b+mid);
      const nap=noise(.21*b-.19*a+fleck,.12*a+.13*b+vein);
      const seam=abs(bed+.4*vein+.1*fleck+.045*nap);
      const lichen=Math.max(0,.23-abs(fleck+nap*.28+bed*.62));
      f=.46+.26*broad+.21*bed+.17*warp+.14*fleck+.13*nap+.29*lichen
        -.115*Math.max(0,1-26*seam)+.049*Math.max(0,1-52*abs(seam-.062));
    }else if(wood){
      const u=vertical?x:z,v=vertical?z:x;
      const drift=noise(v*.008,u*.024);
      const saw=noise(v*.015,u*.37+drift*2);
      f+=saw*(grain==="oak"?.31:.19)+.064*sin(u*.45+drift*8+saw*.77);
    }else if(grain==="ice"||grain==="marble"||grain==="shale"){
      const stratum=abs(vein+broad*.68+mid*.094+tooth*.034);
      f+=.2*Math.max(0,1-22*stratum)+(grain==="shale"?.24:.093)*tooth;
    }else if(grain==="water"){
      f+=.035*sin(z*.12+vein*3.4)+.12*vein+.14*mid+.1*tooth;
      const seams=abs(noise(x*.043+broad*.95,z*.067+vein*.64)+mid*.16);
      f+=.10*Math.max(0,1-seams*28);
    }else if(grain==="sand")f+=.13*tooth+.04*sin(z*.19+x*.04+broad*11+mid*.39);
    else if(grain==="leather")f+=.29*abs(tooth)-.043;
    else if(grain==="obsidian")f+=.14*vein+.093*abs(mid);
    else if(grain==="alloy")f+=.14*noise(x*.037,z*.5);
    else f+=.11*mid+.11*tooth;
    const rough=next()*(grain==="water"?5.6:grain==="sand"?16:9.5);
    const k=(row*width+col)*4;
    for(let i=0;i<3;i++)data[k+i]=low[i]+(high[i]-low[i])*f+rough;
    data[k+3]=255;
  }
  return data.buffer;
}
