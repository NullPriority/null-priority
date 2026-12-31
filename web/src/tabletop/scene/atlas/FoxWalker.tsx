import {useLayoutEffect,useMemo,useRef} from "react";
import {useFrame,useThree} from "@react-three/fiber";
import {perspectivePoint,worldToScreen,type BoardLayout,type Size} from "../boardLayout";
import {obstructions} from "./visitPath";
import {copperFox} from "./CopperFox";
import {foxGround,foxTrail,patrol,type FoxTrail} from "./FoxTrail";
import {disposeRelic} from "./RelicStage";
import { useReducedMotionQuery } from "../../../reducedMotion";

type Props={size:Size;layout:BoardLayout;perspective:boolean;enabled:boolean};

export function FoxWalker({size,layout,perspective,enabled}:Props){
  const rig=useMemo(copperFox,[]);
  const scene=useThree(s=>s.scene),canvas=useThree(s=>s.gl.domElement);
  const invalidate=useThree(s=>s.invalidate);
  const doc=canvas.ownerDocument,owner=doc.defaultView!;
  const media=useReducedMotionQuery(owner);
  const {width,height}=size;
  const now=useRef({start:0,time:0,paused:true,attention:-100,alarm:0});
  const route=useRef<FoxTrail|undefined>(undefined);
  const latestLayout=useRef(layout);
  useLayoutEffect(()=>{
    latestLayout.current=layout;
    rig.protectCards(layout,size,perspective);
  },[layout,size,perspective,rig]);
  useLayoutEffect(()=>()=>disposeRelic(rig.root),[rig]);
  useLayoutEffect(()=>{
    const viewport={width,height};
    const boxes=obstructions(latestLayout.current,viewport,perspective);
    if(canvas.dataset.relicBox){
      const [x,y,r]=JSON.parse(canvas.dataset.relicBox) as number[];
      boxes.push({x:x-r,y:y-r*1.3,width:r*2,height:r*2.3});
    }
    route.current=foxTrail(viewport,perspective,boxes,foxGround(scene));
    rig.root.visible=Boolean(route.current);
    if(route.current)rig.root.scale.setScalar(route.current.unit);
    invalidate();
  },[canvas,width,height,perspective,scene,rig,invalidate]);

  useLayoutEffect(()=>{
    const clock=now.current;
    const sync=()=>{
      owner.clearTimeout(clock.alarm);
      const stamp=owner.performance.now();
      if(!clock.paused)clock.time+=(stamp-clock.start)/1000;
      clock.paused=!enabled||media.matches||doc.hidden;
      clock.start=stamp;
      if(!doc.hidden)invalidate();
    };
    const look=()=>{
      if(!clock.paused)clock.attention=clock.time+(owner.performance.now()-clock.start)/1000;
    };
    const listen=(event:MouseEvent)=>{
      if(!canvas.dataset.foxBox||event.button!==0)return;
      const [x,y,r]=JSON.parse(canvas.dataset.foxBox) as number[];
      const box=canvas.getBoundingClientRect();
      if(Math.hypot(event.clientX-box.left-x,event.clientY-box.top-y)<r)look();
    };
    sync();
    media.addEventListener("change",sync);
    doc.addEventListener("visibilitychange",sync);
    canvas.addEventListener("meridian-explore",look);
    canvas.addEventListener("click",listen);
    return ()=>{
      owner.clearTimeout(clock.alarm);
      media.removeEventListener("change",sync);
      doc.removeEventListener("visibilitychange",sync);
      canvas.removeEventListener("meridian-explore",look);
      canvas.removeEventListener("click",listen);
      delete canvas.dataset.foxState;
      delete canvas.dataset.foxBox;
    };
  },[canvas,doc,owner,media,invalidate,enabled]);

  useFrame(()=>{
    const trail=route.current,clock=now.current;
    if(!trail||doc.hidden)return;
    const time=clock.time+(clock.paused?0:(owner.performance.now()-clock.start)/1000);
    const {d,state,sleep}=patrol(trail,time);
    const mode=clock.paused?"still":state;
    owner.clearTimeout(clock.alarm);
    if(canvas.dataset.foxState!==mode)canvas.dataset.foxState=mode;
    rig.root.visible=mode!=="away";
    if(rig.root.visible){
      const reaction=Math.max(0,Math.sin(Math.PI*Math.min(1,(time-clock.attention)/1.74)));
      rig.pose(trail,clock.paused?0:d,clock.paused?0:time,clock.paused?0:reaction);
      const {x,y,z}=rig.body.position,u=trail.unit;
      const flat=worldToScreen([x*u,y*u,z*u],size);
      const p=perspective?perspectivePoint(flat,size,y*u):flat;
      const bounds=JSON.stringify([Math.round(p.x),Math.round(p.y),Math.round(u*44)]);
      if(canvas.dataset.foxBox!==bounds)canvas.dataset.foxBox=bounds;
    }else delete canvas.dataset.foxBox;
    // Reuse every frame of surrounding motion. On a quiet board only
    // wake at a walking cadence, a slower idle, or the next entrance.
    if(!clock.paused)clock.alarm=owner.setTimeout(()=>invalidate(),
      mode==="away"?Math.ceil(sleep*1000):mode==="look"?56:25);
  });
  return <primitive object={rig.root}/>;
}
