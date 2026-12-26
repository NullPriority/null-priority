import {useLayoutEffect,useMemo,useRef,useState} from "react";
import type {BoardLayout,Rect,Size} from "./scene/boardLayout";
import type {BoardMotion} from "./motion/planCues";
import { prefersReducedMotion } from "../reducedMotion";

// Animate only the exposed rectangles of remaining players. Never keep an
// old card or old event handler alive as part of a departing opponent.
type Before = { seats: Map<string,Rect>; cards: Map<string,Rect>; headers: Map<string,Rect>;
  avatars: Map<string,Rect>; lanes: Map<string,Rect>; view:BoardMotion["view"]; size:Size };
const box=({x,y,width,height}:Rect):Rect=>({x,y,width,height});
export function useSeatReflow(layout:BoardLayout,motion:BoardMotion|undefined,size:Size,enabled:boolean){
  const prior=useRef<Before|undefined>(undefined);
  const [slide,setSlide]=useState<{from:Before;amount:number}>();
  useLayoutEffect(()=>{
    const previous=prior.current;
    prior.current=undefined;
    if(!enabled||!motion||document.hidden||prefersReducedMotion(window))return;
    if(layout.seats.some(s=>s.seat.retiring)){
      prior.current={
        seats:new Map(layout.seats.map(s=>[s.seat.id,box(s)])),
        avatars:new Map(layout.seats.map(s=>[s.seat.id,box(s.avatar)])),
        headers:new Map(layout.seats.map(s=>[s.seat.id,box(s.header)])),
        cards:new Map(layout.cards.map(s=>[s.key,box(s)])),
        lanes:new Map(layout.lanes.map(s=>[s.key,box(s)])),view:motion.view,size
      };
      return;
    }
    if(!previous||previous.view!==motion.view||previous.size!==size||layout.seats.length>=previous.seats.size)return;
    const start=performance.now();
    let frame=0;
    function step(){
      const f=Math.min(1,(performance.now()-start)/590);
      if(f<1&&!document.hidden){
        setSlide({from:previous!,amount:f*f*(3-2*f)});
        frame=requestAnimationFrame(step);
      }else setSlide(undefined);
    }
    step();
    return ()=>{cancelAnimationFrame(frame);setSlide(undefined);};
  },[enabled,layout,motion?.view,size]);
  return useMemo(()=>{
    if(!slide||slide.from.view!==motion?.view||!enabled||slide.from.size!==size)return layout;
    const {from,amount}=slide;
    const n=(a:number,b:number)=>a+(b-a)*amount;
    function move<T extends Rect>(r:T,a?:Rect):T {
      if(!a)return r;
      return {...r,x:n(a.x,r.x),y:n(a.y,r.y),width:n(a.width,r.width),height:n(a.height,r.height)};
    }
    const seats=layout.seats.map(row=>({...move(row,from.seats.get(row.seat.id)),avatar:move(row.avatar,from.avatars.get(row.seat.id)),header:move(row.header,from.headers.get(row.seat.id))}));
    return {...layout,seats,lanes:layout.lanes.map(row=>move(row,from.lanes.get(row.key))),
      cards:layout.cards.map(row=>move(row,from.cards.get(row.key))),
      guides:layout.guides.map(line=>{
        if(line.from.x!==line.to.x)return line;
        const seat=seats.find((s,i)=>Math.abs(layout.seats[i].x-line.from.x)<4);
        return seat?{...line,from:{...line.from,x:seat.x},to:{...line.to,x:seat.x}}:line;
      })};
  },[layout,slide,motion?.view,size,enabled]);
}
