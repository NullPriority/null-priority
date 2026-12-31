import {useLayoutEffect,useMemo,useRef} from "react";
import {useFrame,useThree} from "@react-three/fiber";
import {screenToWorld,unprojectPoint,type BoardLayout,type Size} from "../boardLayout";
import {disposeRelic} from "./RelicStage";
import {buildArchivist,buildVeil} from "./Residents";
import {useIdleVisit} from "../useIdleVisit";
import {clearOf,obstructions} from "./visitPath";
import { useReducedMotionQuery } from "../../../reducedMotion";

type Props={
  world:"transit"|"library";layout:BoardLayout;size:Size;
  perspective:boolean;enabled:boolean;
};

export function ResidentWatcher({world,layout,size,perspective,enabled}:Props) {
  const dusk=world==="transit";
  const visitor=useMemo(()=>dusk?buildVeil():buildArchivist(),[dusk]);
  const canvas=useThree(s=>s.gl.domElement),invalidate=useThree(s=>s.invalidate);
  const owner=canvas.ownerDocument.defaultView!;
  const media=useReducedMotionQuery(owner);
  const zone=useMemo(()=>{
    const block=obstructions(layout,size,perspective);
    const unit=Math.min(size.width/1600,size.height/1000);
    // Separate the visitor from the atlas prop and leave the fan a gutter.
    for(const [x,y] of [[.752,.716],[.783,.581],[.846,.811],[.696,.674],[.714,.797]]){
      const center={x:x*size.width,y:y*size.height};
      if(center.y+85*unit>size.height*.869||!clearOf(center,block,86*unit))continue;
      const feet={x:center.x-9*unit,y:center.y+23*unit};
      return {center,unit,box:JSON.stringify([center.x,center.y,70*unit].map(Math.round)),
        pos:screenToWorld(perspective?unprojectPoint(feet,size,.35):feet,size,.35)};
    }
  },[layout,size,perspective]);
  const click=useRef<{step:number;start:number;duration:number}|undefined>(undefined);
  const next=useRef(1);
  const visible=Boolean(zone);
  const scan=useIdleVisit("*"+world,visible&&enabled,dusk?3640:2640,"edge");
  const idle=useRef(false);
  useLayoutEffect(()=>()=>disposeRelic(visitor.root),[visitor]);
  useLayoutEffect(()=>{
    if(!zone)return;
    canvas.dataset.residentBox=zone.box;
    canvas.dataset.resident=world;
    return ()=>{delete canvas.dataset.resident;delete canvas.dataset.residentBox;};
  },[zone,world,canvas]);
  useLayoutEffect(()=>{
    const reset=()=>{
      click.current=undefined;
      visitor.pose(0,0,1);
      canvas.dataset.residentState="rest";
      invalidate();
    };
    reset();
    const play=()=>{
      if(!visible||!enabled||owner.document.hidden||media.matches||click.current)return;
      const step=next.current;
      next.current=step%3+1;
      click.current={start:owner.performance.now(),step,duration:(dusk?[0,1950,2480,2930]:[0,1580,2190,2710])[step]};
      canvas.dataset.residentState=visitor.names[step];
      invalidate();
    };
    canvas.addEventListener("meridian-resident",play);
    media.addEventListener("change",reset);
    owner.document.addEventListener("visibilitychange",reset);
    return ()=>{
      canvas.removeEventListener("meridian-resident",play);
      media.removeEventListener("change",reset);
      owner.document.removeEventListener("visibilitychange",reset);
      delete canvas.dataset.residentState;
      click.current=undefined;
    }
  },[visible,enabled,canvas,owner,dusk,visitor,media,invalidate]);
  useFrame(()=>{
    const cue=click.current;
    const gaze=scan(Boolean(cue));
    if(cue){
      const t=Math.min(1,(owner.performance.now()-cue.start)/cue.duration);
      visitor.pose(cue.step,t,1);
      if(t<1)invalidate();
      else{
        click.current=undefined;
        canvas.dataset.residentState="rest";
        visitor.pose(0,0,1);
      }
    } else if(gaze)visitor.pose(0,gaze.t,gaze.direction*(gaze.brief?.47:1));
    else if(idle.current)visitor.pose(0,0,1);
    idle.current=Boolean(gaze);
  });
  if(!zone)return null;
  return <group position={zone.pos} scale={zone.unit*1.19}><primitive object={visitor.root}/></group>;
}
