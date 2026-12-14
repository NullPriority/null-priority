import {useLayoutEffect, useRef, useState, type RefObject} from "react";
import type {BoardLayout, CardPlacement} from "./boardLayout";

type Shift={key:string; distance:number};
type Frame={key:string; progress:number};
const closed:Frame={key:"",progress:0};

// Distribute the missing width across both ends of the row. An attachment
// always stays on its original side, even if the host is at a lane boundary.
export function attachmentOffsets(layout:BoardLayout,key:string):Shift[] {
  const child=layout.cards.find(c=>c.key===key && c.relation?.placement==="side");
  if (!child?.relation)return [];
  const host=layout.cards.find(c=>!c.relation && !c.zone && c.card?.id===child.relation!.host);
  if(!host)return [];
  const left=child.x<host.x?child:host,right=left===child?host:child;
  const gap=Math.max(6,host.width*.08);
  const need=left.x+left.width+gap-right.x;
  if(need<=0)return [];
  const lane=layout.lanes.find(l=>l.key===host.laneKey);
  const min=lane?.x??0, max=lane?lane.x+lane.width:Math.max(...layout.cards.map(c=>c.x+c.width));
  const spaceLeft=Math.max(0,left.x-min), spaceRight=Math.max(0,max-right.x-right.width);
  const shift=Math.min(spaceLeft,Math.max(need-spaceRight,need*(host===left ? .35:.5)));
  const delta=new Map<string,number>([[left.key,-shift],[right.key,need-shift]]);
  const others=layout.cards.filter(c=>c.laneKey===host.laneKey && c!==left && c!==right && !c.zone);
  let x=right.x+need-shift+right.width+gap;
  for (const row of others.filter(c=>c.x>=right.x).sort((a,b)=>a.x-b.x)){
    if (row.x>=x)break;
    const move=Math.max(0,Math.min(x-row.x,max-row.width-row.x));
    delta.set(row.key,move);x=row.x+move+row.width+gap;
  }
  x=left.x-shift-gap;
  for(const row of others.filter(c=>c.x<left.x).sort((a,b)=>b.x-a.x)){
    if(row.x+row.width<=x)break;
    const move=Math.min(0,Math.max(x-row.width-row.x,min-row.x));
    delta.set(row.key,move);x=row.x+move-gap;
  }
  return Array.from(delta,([key,distance])=>({key,distance}));
}

export function useAttachmentPeek(layout:BoardLayout, field:RefObject<HTMLDivElement|null>,
  hovered:string|undefined,highlight:string|undefined,targets:readonly string[]|undefined,animate:boolean) {
  const [guide,setGuide]=useState<string>();
  const [frame,place]=useState<Frame>(closed);
  const live=useRef(closed);
  const [within,keep]=useState<string>();
  const attached=layout.cards.filter(row=>row.relation?.placement==="side");
  const inspecting=attached.find(c=>c.key===hovered)?.key;
  const active=inspecting??guide??attached.find(c=>c.card?.id===highlight || (c.card && targets?.includes(c.card.id)))?.key??within;
  const key=attached.some(c=>c.key===active)?active:"";
  useLayoutEffect(()=>{
    const node=field.current;
    if(!node||!attached.length){setGuide(undefined);return;}
    const monitor=()=>setGuide(node.querySelector<HTMLElement>('[data-attachment-placement="side"]:is([data-guided-slab],[data-effect-source])')?.dataset.sceneKey);
    const observer=new MutationObserver(monitor);
    observer.observe(node,{attributes:true,attributeFilter:["data-guided-slab","data-effect-source"],subtree:true,childList:true});
    monitor();return ()=>observer.disconnect();
  },[field,attached.length]);

  // A moving mesh can raise pointerout while the cursor hasn't moved.
  // Preserve the hover bridge until the pointer actually leaves its path.
  useLayoutEffect(()=>{
    const root=field.current;
    if(!root || !inspecting)return;
    const face=root.querySelector<HTMLElement>('[data-scene-key="'+CSS.escape(inspecting)+'"]');
    if(!face || face.matches(':focus-visible'))return;
    const start=face.getBoundingClientRect();
    keep(inspecting);
    function reset(){keep(undefined);}
    function check(e:PointerEvent){
      if(!face?.isConnected || e.pointerType==="touch"){reset();return;}
      const b=face.getBoundingClientRect();
      if(e.clientX<Math.min(start.left,b.left)-2 || e.clientX>Math.max(start.right,b.right)+2 ||
          e.clientY<b.top-3 || e.clientY>b.bottom+3)reset();
    }
    const win=root.ownerDocument.defaultView!;
    win.addEventListener("pointermove",check,true);win.addEventListener("blur",reset);
    root.addEventListener("pointerleave",reset);
    return ()=>{
      win.removeEventListener("pointermove",check,true);win.removeEventListener("blur",reset);
      root.removeEventListener("pointerleave",reset);
    };
  },[field,inspecting ?? within]);

  useLayoutEffect(()=>{
    const from=key&&key!==live.current.key?{key,progress:0}:live.current;
    const to=key?1:0;
    if(!animate || from.progress===to){live.current=key?{key,progress:1}:closed;place(live.current);return;}
    const start=performance.now();
    let id=0;
    function tick(now:number){
      const t=Math.min(1,Math.max(0,(now-start)/(key?220:185)));
      const progress=from.progress+(to-from.progress)*(t*t*(3-2*t));
      live.current=t===1&&!key?closed:{key:from.key,progress};
      place(live.current);
      if(t<1)id=requestAnimationFrame(tick);
    }
    id=requestAnimationFrame(tick);
    return ()=>cancelAnimationFrame(id);
  },[key,animate]);

  if(!frame.progress)return layout;
  const moves=attachmentOffsets(layout,frame.key);
  if(!moves.length)return layout;
  return {...layout,cards:layout.cards.map((row:CardPlacement)=>{
    const offset=moves.find(m=>m.key===row.key)?.distance;
    return offset?{...row,x:row.x+offset*frame.progress}:row;
  })};
}
