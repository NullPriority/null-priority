import {useLayoutEffect,useMemo,useRef} from "react";
import {useThree,useFrame} from "@react-three/fiber";
import {useIdleVisit} from "../useIdleVisit";
import {buildGroveStag} from "./GroveStag";
import {clearOf,obstructions} from "./visitPath";
import {type BoardLayout,type Size,unprojectPoint,screenToWorld} from "../boardLayout";
import {disposeRelic} from "./RelicStage";
import { useReducedMotionQuery } from "../../../reducedMotion";

export function GroveWatcher({layout,size,perspective,enabled}:{layout:BoardLayout;size:Size;perspective:boolean;enabled:boolean}){
  const stag=useMemo(buildGroveStag,[]);
  const canvas=useThree(s=>s.gl.domElement),invalidate=useThree(s=>s.invalidate);
  const owner=canvas.ownerDocument.defaultView!;
  const media=useReducedMotionQuery(owner);
  const unit=Math.min(size.width/1600,size.height/1000)*1.28;
  const point=useMemo(()=>{
    const blocked=obstructions(layout,size,perspective);
    for(const [x,y] of [[.858,.793],[.783,.74],[.73,.79],[.83,.60]]){
      const pos={x:x*size.width,y:y*size.height};
      if(clearOf({x:pos.x-unit*14,y:pos.y-unit*24},blocked,unit*83))return pos;
    }
  },[size,layout,perspective,unit]);
  const pose=useRef<{step:number;start:number;duration:number}|null>(null);
  const memory=useRef({finished:false,level:0,last:-10000});
  const available=Boolean(point);
  const idle=useIdleVisit("*stag",enabled&&available,3430,"edge");
  const watching=useRef(false);
  useLayoutEffect(()=>()=>disposeRelic(stag.root),[stag]);
  useLayoutEffect(()=>{
    if(!point)return;
    canvas.dataset.stagBox=JSON.stringify([Math.round(point.x-unit*20),Math.round(point.y-unit*25),Math.round(unit*75)]);
    return ()=>{delete canvas.dataset.stagBox};
  },[canvas,point,unit]);
  useLayoutEffect(()=>{
    const activity=memory.current;
    const id=canvas.closest<HTMLElement>("[data-game-id]")?.dataset.gameId;
    const key=id?"np:grove-watcher:"+id:"";
    try{if(key&&owner.sessionStorage.getItem(key)==="quiet")activity.finished=true;}catch{/* tab storage optional */}
    const stop=()=>{
      pose.current=null;
      stag.sample(0,0,unit);
      canvas.dataset.stagState=activity.finished?"quiet":"rest";
      invalidate();
    };
    stop();
    function respond(){
      if(activity.finished||!enabled||!available||media.matches||owner.document.hidden)return;
      const now=owner.performance.now();
      if(now-activity.last<375)return;
      if(now-activity.last>9000)activity.level=0;
      activity.last=now;
      const step=++activity.level;
      if(step===3){
        activity.finished=true;
        try{if(key)owner.sessionStorage.setItem(key,"quiet");}catch{/* local to mounted table */}
      }
      canvas.dataset.stagState=["rest","startled","wary","warning"][step];
      pose.current={step,start:now,duration:[0,1020,1410,3740][step]};
      invalidate();
    }
    canvas.addEventListener("meridian-stag",respond);
    media.addEventListener("change",stop);
    owner.document.addEventListener("visibilitychange",stop);
    return ()=>{
      pose.current=null;
      canvas.removeEventListener("meridian-stag",respond);
      media.removeEventListener("change",stop);
      owner.document.removeEventListener("visibilitychange",stop);
      delete canvas.dataset.stagState;
    };
  },[available,enabled,media,unit,canvas,owner,stag,invalidate]);
  useFrame(()=>{
    const action=pose.current;
    const scan=idle(Boolean(action));
    if(!action) {
      if(scan)stag.watch(scan.t,scan.direction,unit,scan.brief);
      else if(watching.current)stag.sample(0,0,unit);
      watching.current=Boolean(scan);
      return;
    }
    watching.current=false;
    const t=Math.min(1,(owner.performance.now()-action.start)/action.duration);
    stag.sample(action.step,t,unit);
    if(t<1)invalidate();
    else{
      pose.current=null;
      canvas.dataset.stagState=memory.current.finished?"quiet":"rest";
    }
  });
  if(!point)return null;
  return <group position={screenToWorld(perspective?unprojectPoint(point,size,0):point,size,.01)} scale={unit}>
     <primitive object={stag.root}/>
  </group>;
}
