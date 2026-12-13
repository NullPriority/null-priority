// The rectangular button is for input. Visuals follow the actual top layer
// of the rounded card, after the camera, tap, hover and flight transforms.
import type { Camera, Mesh, WebGLRenderer } from "three";

type XY = {x:number;y:number};
export type Corners = readonly XY[];
type Sink = (vertices:Corners)=>void;
const subscriptions = new WeakMap<HTMLCanvasElement, Map<string,Set<Sink>>>();

export function followSlab(canvas:HTMLCanvasElement, key:string, receive:Sink) {
  let rows=subscriptions.get(canvas);
  if(!rows){rows=new Map();subscriptions.set(canvas,rows);}
  let set=rows.get(key);
  if(!set){set=new Set();rows.set(key,set);}
  set.add(receive);
  canvas.dispatchEvent(new Event("meridian-request-projection"));
  return ()=>{
    set.delete(receive);
    if(!set.size)rows.delete(key);
    if(!rows.size)subscriptions.delete(canvas);
  };
}

export function observeTop(key:string) {
  return function(this:Mesh, renderer:WebGLRenderer, _scene:unknown, camera:Camera) {
    const interested=subscriptions.get(renderer.domElement)?.get(key);
    if(!interested?.size)return;
    const p=this.position.clone();
    // Local X and Z cover the upper face of the normalized card body.
    // Use normalized device coordinates so resizing needs no layout reads
    // inside the renderer and device pixel ratio never enters the result.
    function corner(x:number,z:number) {
      p.set(x,.5,z).applyMatrix4(body).project(camera);
      return {x:(1+p.x)/2,y:(1-p.y)/2};
    }
    const body=this.matrixWorld;
    const quad=[corner(-.5,-.5),corner(.5,-.5),corner(.5,.5),corner(-.5,.5)];
    for(const emit of interested)emit(quad);
  };
}

export function slabOutline(points:Corners,box:Pick<DOMRect,"left"|"top"|"width"|"height">,padding=3) {
  const vertices=points.map(({x,y})=>({x:box.left+x*box.width,y:box.top+y*box.height}));
  const at=(i:number)=>vertices[(i+4)%4];
  // Offset the four edges by an equal distance, then intersect them.
  // Scaling from the centre instead would give unequal top and side gaps.
  const sides=vertices.map((p,i)=>{
    const q=at(i+1), x=q.x-p.x, y=q.y-p.y, d=Math.max(.01,Math.hypot(x,y));
    return {x:y/d,y:-x/d,d};
  });
  const dir=vertices.reduce((a,p,i)=>a+p.x*at(i+1).y-p.y*at(i+1).x,0)<0?-1:1;
  const short=Math.min(...sides.map(n=>n.d));
  if(!Number.isFinite(short)||short<2)return "";
  const r=Math.min(short*.22,short*.048+padding*.88);
  const expanded=vertices.map((p,i)=>{
    const a=sides[(i+3)%4],b=sides[i],k=dir*padding/Math.max(.5,1+a.x*b.x+a.y*b.y);
    return {x:p.x+(a.x+b.x)*k,y:p.y+(a.y+b.y)*k};
  });
  const mark=(x:number,y:number)=>x.toFixed(2)+" "+y.toFixed(2);
  return expanded.map((p,i)=>{
    function inset(j:number){
      const q=expanded[(i+j+4)%4],dx=q.x-p.x,dy=q.y-p.y;
      const t=r/Math.max(1,Math.hypot(dx,dy));
      return mark(p.x+dx*t,p.y+dy*t);
    }
    return (i?"L":"M")+inset(-1)+" Q"+mark(p.x,p.y)+" "+inset(1);
  }).join(" ")+" Z";
}
