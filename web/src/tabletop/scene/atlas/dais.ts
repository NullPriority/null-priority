import {gutter,limit} from "./gutter.ts";
import {BufferGeometry, Float32BufferAttribute} from "three";
import type {World} from "../worlds";
import {beds} from "./substrate.ts";

// The manufactured surfaces have an actual lip, bevel, cut side and bed.
// Design coordinates are millimetres on a 1600 x 1000 worktop. Negative
// elevations leave the entire field below the lowest card contact plane.
export type XY=[x:number,y:number];
const {cos,sin,PI,abs,min,max,sqrt}=Math;
const tau=PI*2;
const clamp=(x:number)=>min(1,max(0,x));
const smooth=(x:number)=>{const k=clamp(x);return k*k*(3-2*k);};
const chip=(x:number,y:number)=>{const v=sin(31.41*x+41.54*y)*1394.12;return v-Math.floor(v);};
function field(x:number,y:number){
  const a=Math.floor(x),b=Math.floor(y),s=smooth(x-a),t=smooth(y-b);
  return (chip(a,b)*(1-s)+chip(a+1,b)*s)*(1-t)+(chip(a,b+1)*(1-s)+chip(a+1,b+1)*s)*t;
}

// Solve the two parallel offsets at each joint. A bevel measured toward a
// plank's centre becomes almost zero on its long sides. This keeps the
// kerf the same physical width at the end grain and along either rail.
function boardOffsets(loop:XY[]):XY[] {
  const edges=loop.map(([x,y],i):XY=>{
    const [u,v]=loop[(i+1)%loop.length];
    const length=max(1e-6,Math.hypot(u-x,v-y));
    return [(v-y)/length,(x-u)/length];
  });
  return edges.map(([a,b],i)=>{
    const [c,d]=edges[(i+edges.length-1)%edges.length];
    const k=max(.65,1+a*c+b*d);
    return [(a+c)/k,(b+d)/k];
  });
}

export function dais(width:number,depth:number,world:World,pitched:boolean){
  const {grain,course,scale}=beds[world];
  const dense=width>2300;
  const points:number[]=[],uv:number[]=[],colors:number[]=[],indices:number[]=[];
  function vertex(x:number,y:number,h:number,tone:number,under=false){
    points.push(x*width/1600,-y*depth/1000,(h+(under?gutter(x,y,pitched,world):0))*depth/1000);
    uv.push(.5+x/1600,.5-y/1000);
    colors.push(tone,tone,tone);
  }
  const continuous=course==="continuous";
  const cols=continuous?(dense?212:width>850?161:88):75;
  const rows=continuous?(dense?136:width>850?103:58):42;
  for(let j=0;j<=rows;j++)for(let i=0;i<=cols;i++){
    const x=(i/cols-.5)*1600,y=(j/rows-.5)*1000;
    const broad=field(x*.008,y*.008),fine=field(x*.059,y*.057);
    const bank=smooth((abs(x)+y*.132-563+67*broad)/188);
    let h=-8,tone=.22;
    if(continuous){
      const stratum=field(.023*x+broad,.022*y);
      const cliff=abs(2*stratum-1);
      h=-.79-2.17*(1-broad)-bank*(6+8*cliff);
      tone=.84+.23*broad;
      if(grain==="water"){
        const wave=sin(.056*y+3.6*broad+1.91*sin(x*.013))+cos(.031*x-.028*y);
        h+=wave*(.31+1.2*bank);
        tone+=.052*wave+.017*fine;
      }else if(grain==="sand"){
        const bend=sin(.023*x+.018*y+3*broad);
        h-=powSlope(bend)*(.91+11*bank);
        tone+=.081*bend;
      }else if(grain==="shale"){
        h-=cliff*(.94+bank*6)+bank*5*fine;
        tone-=.16*cliff+.08*fine;
      }else if(grain==="ice"){
        h-=abs(.78*cliff-.08)*(.45+19*bank);
        tone+=.29*(fine-.5)*bank;
      }else {
        h=-.53-broad*.47-bank*(7+fine*6);
      }
      h-=bank*(6+5*fine);
    }else{
      h-=bank*6;
      tone+=.08*fine+.43*bank;
    }
    // The cut shelf is lower than the lens target. Give the skirt enough
    // overhang to cover the extreme corners even on a broad camera.
    const vx=i===0?-900:i===cols?900:x;
    const vy=j===0?-595:j===rows?595:y;
    vertex(vx,vy,h,tone,true);
    if(i<cols&&j<rows){
      const k=j*(cols+1)+i;
      indices.push(k,k+cols+1,k+1,k+1,k+cols+1,k+cols+2);
    }
  }

  // Loops are clockwise in design space. Deep cuts are confined to the
  // outer bank. Separate tiles share a continuous grain across their tops.
  function block(x:number,y:number,loop:XY[],jitter:number,cut=2){
    // Clip coarse slabs against the two retaining walls instead of lowering
    // only their outside corners. The surface beneath is a separate mesh
    // grid and cannot poke through a long sloping triangle.
    if(world!=="voyage")for(const sign of [-1,1]){
      const dist=([u,v]:XY)=>limit(v,pitched)-sign*u-77;
      if(loop.every(p=>dist(p)>=0))continue;
      const clipped:XY[]=[];
      let previous=loop[loop.length-1],a=dist(previous);
      for(const p of loop){
        const b=dist(p);
        if((a>=0)!==(b>=0)){
          const k=a/(a-b);
          clipped.push([previous[0]+k*(p[0]-previous[0]),previous[1]+k*(p[1]-previous[1])]);
        }
        if(b>=0)clipped.push(p);
        a=b;previous=p;
      }
      if(clipped.length<3)return;
      loop=clipped;
      x=loop.reduce((t,p)=>t+p[0],0)/loop.length;
      y=loop.reduce((t,p)=>t+p[1],0)/loop.length;
    }
    const n=loop.length;
    const bank=smooth((abs(x)+y*.119-566)/181);
    const h=-.34-jitter*.52-bank*chip(x,y)*1.3;
    const offsets=course==="boards"?boardOffsets(loop):undefined;
    const tint=offsets ? .74+.43*jitter:.79+.32*jitter;
    let first=points.length/3;
    for(const [inset,dz,k] of [[.14,bank>.09?-34:-4,.55],[.21,-cut*.41,offsets ? .49:.79],
      [cut*.76,-.07,offsets?1.29:1.1],[cut*1.04,0,1]]){
      for(let i=0;i<n;i++){
        const [px,py]=loop[i];
        const dx=px-x,dy=py-y;
        const l=max(1,sqrt(dx*dx+dy*dy));
        const [u,v]=offsets?.[i]??[dx/l,dy/l];
        vertex(px-inset*u,py-inset*v,h+dz,tint*k);
      }
      if(dz>-4){
        for(let i=0;i<n;i++){
          const a=first+i,b=first+(i+1)%n;
          indices.push(a-n,a,b-n,b-n,a,b);
        }
      }
      first+=n;
    }
    vertex(x,y,h,tint);
    for(let i=0;i<n;i++)indices.push(first,first-n+(i+1)%n,first-n+i);
  }
  // Recessed oak plugs and a worn stud on each end of a Harbor board.
  // The top stays below the card plane even at the smallest table size.
  function stud(x:number,y:number,h:number) {
    if(abs(y)>504)return;
    const sides=8;
    const start=points.length/3;
    for(const [radius,elevation,tint] of [[2.55,h+.015,.28],[1.88,h+.07,.39],[1.43,-.16,1.86],[.9,-.11,1.15]]){
      const ring=points.length/3;
      for(let i=0;i<sides;i++){
        const angle=tau*i/sides;
        vertex(x+radius*cos(angle),y+radius*sin(angle),elevation,tint);
        if(ring===start)continue;
        const a=ring+i,b=ring+(i+1)%sides;
        indices.push(a-sides,a,b-sides,b-sides,a,b);
      }
    }
    const cap=points.length/3;
    vertex(x,y,-.105,1.45);
    for(let i=0;i<sides;i++)indices.push(cap,cap-sides+(i+1)%sides,cap-sides+i);
  }
  function rectangle(x:number,y:number,w:number,d:number,cut:number,jitter:number){
    const a=x+w,b=y+d;
    if(world==="voyage")for(const end of [y+7,b-7]){
      stud(x+w*.23,end,-.34-jitter*.52);
      stud(x+w*.77,end,-.34-jitter*.52);
    }
    block(x+w/2,y+d/2,[[x+cut,y],[a-cut,y],[a,y+cut],[a,b-cut],[a-cut,b],[x+cut,b],[x,b-cut],[x,y+cut]],jitter,course==="boards"?1.7:2.6);
  }
  if(course==="boards"){
    const vertical=world==="voyage"||world==="paper";
    const across=vertical?800:500,length=vertical?500:800;
    for(let u=-across,i=1;u<across;i++){
      const span=scale*(.91+.18*chip(i,7));
      let v=-length-511*chip(8,i);
      for(let j=0;v<length;j++){
        const d=451+chip(j+9,i)*340;
        if(vertical)rectangle(u,v,span,d,2,chip(i,j));
        else rectangle(v,u,d,span,2,chip(i,j));
        v+=d;
      }
      u+=span;
    }
  }else if(course==="pavers"||course==="coffers"){
    const width=scale*(course==="coffers"?1.28:1.54);
    for(let j=-1;j<1000/scale;j++)for(let i=-1;i<1600/width+1;i++){
      const offset=course==="pavers"&&j%2?.5:0;
      const cut=world==="storm"?11:world==="rose"?18:world==="library"?8:3.2;
      rectangle(-800+(i-offset)*width,-500+j*scale,width,scale,cut,chip(i,j));
    }
  }else if(course==="hex"){
    const r=scale;
    for(let j=-10;j<=10;j++)for(let i=-11;i<=11;i++){
      const x=i*r*1.5,y=(j+.5*abs(i%2))*r*1.73205;
      if(abs(x)>800+r||abs(y)>500+r)continue;
      const loop:XY[]=[];
      for(let m=0;m<6;m++)loop.push([x+r*cos(m*PI/3),y+r*sin(m*PI/3)]);
      block(x,y,loop,chip(x,y),2.3);
    }
  }else if(course==="sectors"){
    const inner=scale*.68;
    block(0,0,Array.from({length:48},(_,j):XY=>[inner*cos(j*tau/48),inner*sin(j*tau/48)]),.49);
    for(let i=0;i*scale+inner<977;i++){
      const radius=inner+i*scale;
      const n=(i+2)*6, step=tau/n;
      for(let j=0;j<n;j++){
        const a=(j+.5+(i%2)*.5)*step, mid=radius+scale/2;
        const x=mid*cos(a),y=mid*sin(a);
        if(abs(x)>800+scale||abs(y)>500+scale)continue;
        const at=(r:number,u:number):XY=>[r*cos(a+step*u),r*sin(a+step*u)];
        const loop:XY[]=[];
        const divisions=i<1?8:4;
        for(let k=0;k<=divisions;k++)loop.push(at(radius+scale,k/divisions-.5));
        for(let k=0;k<=divisions;k++)loop.push(at(radius,.5-k/divisions));
        block(x,y,loop,chip(i+35,j),2.1);
      }
    }
  }

  const geometry=new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(points,3));
  geometry.setAttribute("uv",new Float32BufferAttribute(uv,2));
  geometry.setAttribute("color",new Float32BufferAttribute(colors,3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  return geometry;
}
function powSlope(a:number){return (.5+.5*a)**2.4;}
