import { perspectiveBounds, placementFace, rectCenter, type BoardLayout, type Point, type Rect, type Size } from "../boardLayout.ts";

export type Visit = { seat:string; x:number; y:number; face:Point; amount:number; accent:string };
export type Path = { points:Point[]; radius:number; face:Point; near:number; length:number; clearance:Rect[] };
export const distance=(a:Point,b:Point)=>Math.hypot(b.x-a.x,b.y-a.y);
export function clearOf(p:Point,boxes:Rect[],pad:number) {
  return boxes.every(b=>p.x<b.x-pad || p.x>b.x+b.width+pad || p.y<b.y-pad || p.y>b.y+b.height+pad);
}
export function captions(layout:BoardLayout,size:Size,perspective:boolean) {
  const box=(r:Rect)=>perspective?perspectiveBounds(r,size,0):r;
  return [
    ...layout.seats.map(({header,seat})=>box({...header,
      width:Math.min(header.width,Math.max(112,(seat.name.length+17)*size.height*.009))})),
    ...layout.lanes.map(l=>box({...l,
      width:Math.min(l.width,Math.max(54,(l.label.length+(l.pages>1?10:2))*size.height*.0084)),
      height:Math.max(14,size.height*.028)})),
  ];
}
export function obstructions(layout:BoardLayout,size:Size,perspective:boolean) {
  const box=(r:Rect,y=0)=>perspective?perspectiveBounds(r,size,y):r;
  return [...layout.cards.map(row=>box(row,placementFace(row))),
    ...layout.seats.flatMap(s=>s.zoneDock?[box(s.zoneDock)]:[]),
    ...layout.lanes.map(lane=>box(lane)),
    ...layout.seats.map(s=>box({...s.avatar,height:s.avatar.height*1.86})),
    ...captions(layout,size,perspective)];
}

// These screen-space footprints are already published for the pointer hit
// test. A roaming animal also needs room above the feet of each sculpture.
export function scenery(canvas:HTMLCanvasElement):Rect[] {
  const {relicBox,stagBox,residentBox,fittings}=canvas.dataset;
  const bounds:Rect[]=[];
  for(const bank of [canvas.dataset.livingBox,canvas.dataset.westBank]) {
    if(!bank)continue;
    const [x,y,r,h]=JSON.parse(bank) as number[];
    bounds.push({x:x-r,y:y-h,width:r*2,height:h*2});
  }
  if(fittings)for(const [x,y,r] of JSON.parse(fittings) as number[][]){
    bounds.push({x:x-r,y:y-r,width:r*2,height:r*2});
  }
  for(const data of [relicBox,stagBox,residentBox]){
    if(!data)continue;
    const [x,y,r]=JSON.parse(data) as number[];
    bounds.push({x:x-r,y:y-r*1.24,width:r*2,height:r*2.14});
  }
  return bounds;
}

// An edge visitor crosses the bezel twice. Test the entire curve once with
// the wings fully spread, including the approach and departure. No opening
// means no visitor. A short repeating turn animation is never scheduled.
export function edgeVisit(layout:BoardLayout,size:Size,seat:string,perspective:boolean,variant:number,props:Rect[]=[]):Path|undefined{
  const owner=layout.seats.find(s=>s.seat.id===seat&&!s.seat.retiring);
  if(!owner||size.width<910||size.height<540)return;
  const {width:w,height:h}=size;
  const face=rectCenter(perspective?perspectiveBounds(owner.avatar,size,0):owner.avatar);
  const clearance=obstructions(layout,size,perspective).concat(props);
  const radius=Math.min(h*.047,w*.037);
  for(let i=0;i<28;i++){
    const code=(variant*13+i*11)%28;
    const left=code%7===0,reverse=code%2===1;
    const y=h*(.11+.085*(code%6));
    const run=h*(.21+.045*(code%4));
    const sweep=w*(.094+.025*(Math.floor(code/3)%5));
    const points=Array.from({length:81},(_,j)=>{
      const t=reverse?1-j/80:j/80;
      const inside=Math.sin(t*Math.PI)*sweep-1.35*radius;
      const drift=Math.sin(t*Math.PI*2)*radius*(.28+.11*(code%4));
      return {x:left?inside:w-inside,y:y+t*run+drift};
    });
    if(points.some(p=>!clearOf(p,clearance,radius*1.14)))continue;
    const length=points.slice(1).reduce((sum,p,j)=>sum+distance(points[j],p),0);
    return {points,face,radius,length,near:radius*1.7,clearance};
  }
}

// A visitor moves on the exposed table in screen space. Card faces and their
// labels, wells and players are solid obstacles. Find the open island closest
// to the actor, then the shortest clear route back toward the acting figure.
export function visitPath(layout:BoardLayout,size:Size,seat:string,perspective:boolean,variant:number,props:Rect[]=[]):Path|undefined{
  const owner=layout.seats.find(x=>x.seat.id===seat && !x.seat.retiring);
  if(!owner || size.width<680 || size.height<430)return;
  const box=(r:Rect,y=0)=>perspective?perspectiveBounds(r,size,y):r;
  const avatar=box(owner.avatar), face=rectCenter(avatar);
  const bounds=box(owner);
  const clearance=obstructions(layout,size,perspective).concat(props);
  const pile=layout.cards.find(c=>c.seat===seat&&c.zone==="gy");
  const side=pile?box(pile):avatar;
  const unit=Math.min(3,size.height/830);
  for(const factor of [1,.72]) {
    const radius=Math.max(16,unit*31*factor);
    const step=Math.ceil(radius*.5);
    const left=Math.max(radius+3,bounds.x+radius*.7);
    const top=Math.max(radius+8,bounds.y+radius*.7);
    const right=Math.min(size.width-radius-4,bounds.x+bounds.width-radius);
    const bottom=Math.min(size.height-size.height*.128-radius,bounds.y+bounds.height-radius*.6);
    const cols=Math.floor((right-left)/step)+1,rows=Math.floor((bottom-top)/step)+1;
    if(cols<3||rows<3)continue;
    const cells=Array.from({length:cols*rows},(_,i)=>({x:left+(i%cols)*step,y:top+Math.floor(i/cols)*step}));
    const open=cells.map(p=>clearOf(p,clearance,radius+step*.44));
    const closest=(to:Point,mask:(k:number)=>boolean)=>{
      let index=-1, best=Infinity;
      for(let k=0;k<cells.length;k++)if(mask(k)){
        const d=distance(to,cells[k]);
        if(d<best){best=d;index=k;}
      }
      return index;
    };
    const start=closest({x:avatar.x+avatar.width*1.26,y:face.y+avatar.height*.64},i=>open[i]);
    if(start<0||distance(cells[start],face)>size.height*.31)continue;
    const links=new Int32Array(cells.length).fill(-1);
    links[start]=start;
    const queue=[start];
    for(let k=0;k<queue.length;k++){
      const at=queue[k];
      for(const shift of [-1,1,cols,-cols,cols+1,cols-1,-cols+1,-cols-1]){
        const next=at+shift;
        if(!open[next]||links[next]!==-1||Math.abs(next%cols-at%cols)>1)continue;
        if(Math.abs(shift)>1&&Math.abs(shift)!==cols&&
          (!open[at+(shift>0?cols:-cols)]||!open[at+next%cols-at%cols]))continue;
        links[next]=at;queue.push(next);
      }
    }
    const nearPile={x:side.x+side.width+radius*1.8,y:side.y+side.height*.38};
    const along={x:Math.min(right,face.x+size.height*(variant%2?.55:.67)),y:bounds.y+bounds.height*(variant%2?.43:.64)};
    const end=closest(variant%3===0?nearPile:along,i=>links[i]>=0&&distance(cells[start],cells[i])>radius*4);
    if(end<0)continue;
    const path:Point[]=[];
    for(let at=end;at!==start;at=links[at])path.push(cells[at]);
    path.push(cells[start]);
    const points:Point[]=[path[0]];
    let length=0;
    // String-pull inside an inflated collision margin, sampling more densely
    // than the visible object so the tail cannot cut through card corners.
    for(let i=0;i<path.length-1;){
      let j=path.length-1;
      for(;j>i+1;j--){
        const a=path[i],b=path[j],steps=Math.ceil(distance(a,b)/(step*.45));
        let ok=true;
        for(let k=1;k<steps;k++){
          if(!clearOf({x:a.x+(b.x-a.x)*k/steps,y:a.y+(b.y-a.y)*k/steps},clearance,radius+step*.2)){ok=false;break;}
        }
        if(ok)break;
      }
      length+=distance(path[i],path[j]);points.push(path[j]);i=j;
    }
    if(length>radius*4)return {points,face,near:distance(face,cells[start]),radius,length,clearance};
  }
}

export function follow(path:Path,fraction:number):Point {
  let left=Math.max(0,Math.min(1,fraction))*path.length;
  for(let i=1;i<path.points.length;i++){
    const a=path.points[i-1],b=path.points[i],d=distance(a,b);
    if(left<=d)return {x:a.x+(b.x-a.x)*left/d,y:a.y+(b.y-a.y)*left/d};
    left-=d;
  }
  return path.points.at(-1)!;
}
