import {useCallback, useLayoutEffect, useMemo, useRef, useState} from "react";
import {useThree, useFrame} from "@react-three/fiber";
import {record} from "../../../choices";
import {Group,InstancedMesh} from "three";
import type {World} from "../worlds";
import type {BoardLayout, Size} from "../boardLayout";
import {useAmbientDraw} from "../useIdleVisit";
import {consecutiveMotion, type BoardMotion} from "../../motion/planCues";
import {canVisit, resolvedScenery} from "../../motion/livingCues";
import {mapDetails} from "./mapDetails";
import {bothBanks,livingPlacement,bankPoint} from "./livingPlacement";
import {livingCanopy} from "./livingCanopy";
import {livingVaults} from "./livingVaults";
import {disposeRelic} from "./RelicStage";
import {crossedBambooStop,crossedStop} from "./bambooClock";
import {oreRail} from "./oreRail";
import type {LivingCue,LivingSet} from "./livingTypes";
import { useReducedMotionQuery } from "../../../reducedMotion";

type Props = {world:World; layout:BoardLayout; size:Size; perspective:boolean; enabled:boolean; motion?:BoardMotion};
function assemble(world:World, span:number, heading:number) {
  const set:LivingSet = ["grove","maple","sakura","fen","hive","dune"].includes(world) ? livingCanopy(world)
    : ["forge","clock","library","crypt","orrery","transit","eclipse"].includes(world) ? livingVaults(world)
    : {root:new Group(),pose:()=>{}};
  if(span && world==="forge")oreRail(set,span,heading);
  else if(span){
    const left=new Group();
    const point=(f:number,y:number,z=0)=>bankPoint(span,heading,f,y,z);
    left.position.set(...point(0,0));
    left.rotation.y=-2*heading;
    set.root.add(left);
    set.route={left,span,heading,point};
  }
  mapDetails[world]?.(set);
  set.root.traverse(part => { part.raycast = () => undefined; });
  set.pose(0,"rest",0);
  return set;
}

export function LivingStage({world,layout,size,perspective,enabled,motion}:Props) {
  const canvas = useThree(s=>s.gl.domElement);
  const invalidate = useThree(s=>s.invalidate);
  const owner = canvas.ownerDocument.defaultView!;
  const media = useReducedMotionQuery(owner);
  const place = useMemo(()=>livingPlacement(layout,size,perspective,bothBanks(world)),[layout,size,perspective,world]);
  const visible = !!place;
  const span=place && (bothBanks(world) || (world==="forge" && layout.guides.some(g=>g.river))) ? place.center[0]*2/place.unit : 0;
  const heading=span && place ? place.angle : 0;
  const set = useMemo(()=>visible ? assemble(world,span,heading) : undefined,[world,visible,span,heading]);
  const previous = useRef<BoardMotion | undefined>(undefined);
  const cue = useRef<{start:number; kind:LivingCue} | undefined>(undefined);
  const [drawing,setDrawing] = useState(false);
  // Advance the diorama during visible playing time only. A hidden tab,
  // disabled animation or reduced motion pauses the clock without catch-up.
  const story = useRef({seconds:0, last:0, turn:0});
  const seq = record(motion?.view.state.turn).seq;
  const turn = typeof seq === "number" ? seq : 0;
  useAmbientDraw(enabled && (drawing || Boolean(set?.ambient && motion)));
  useLayoutEffect(()=>{
    story.current.turn = turn;
    if (!cue.current && set) {
      set.pose(0,"rest",0,story.current.seconds,turn);
      invalidate();
    }
  },[turn,set,invalidate]);
  const reset = useCallback(()=>{
    cue.current = undefined;
    setDrawing(false);
    const clock = story.current;
    clock.last = enabled && !owner.document.hidden && !media.matches ? owner.performance.now() : 0;
    set?.pose(0,"rest",0,clock.seconds,clock.turn);
    delete canvas.dataset.bankAction;
    invalidate();
  },[canvas,invalidate,set,owner,media,enabled]);
  const begin = useCallback((kind:LivingCue)=>{
    if (!enabled || !set || owner.document.hidden || media.matches) return;
    const now = owner.performance.now();
    if (cue.current && (kind === "visitor" || (kind === "touch" && now - cue.current.start < 650))) return;
    cue.current = {kind,start:now};
    canvas.dataset.bankAction = kind;
    setDrawing(true);
    invalidate();
  },[set,canvas,enabled,media,owner,invalidate]);

  useLayoutEffect(()=>{
    if (!set) return;
    canvas.dataset.livingWorld = world;
    return ()=>{
      delete canvas.dataset.livingWorld;
      delete canvas.dataset.bankAction;
      set.root.traverse(node=>{ if(node instanceof InstancedMesh) node.dispose(); });
      disposeRelic(set.root);
    };
  },[set,canvas,world]);
  useLayoutEffect(()=>{
    if (!place) return;
    canvas.dataset.livingBox = JSON.stringify([place.x,place.y,place.unit*51,place.extent]);
    if(set?.route)canvas.dataset.westBank=JSON.stringify([size.width-place.x,place.y,place.unit*51,place.extent]);
    return ()=>{
      delete canvas.dataset.livingBox;
      delete canvas.dataset.westBank;
    };
  },[place,canvas,set,size.width]);

  useLayoutEffect(()=>{
    reset();
    const gesture = (event:Event) => {
      if ((event as CustomEvent).detail === "edge" || event.type === "meridian-explore") begin("touch");
    };
    canvas.addEventListener("meridian-rim",gesture);
    canvas.addEventListener("meridian-explore",gesture);
    media.addEventListener("change",reset);
    owner.document.addEventListener("visibilitychange",reset);
    return ()=>{
      canvas.removeEventListener("meridian-rim",gesture);
      canvas.removeEventListener("meridian-explore",gesture);
      media.removeEventListener("change",reset);
      owner.document.removeEventListener("visibilitychange",reset);
    };
  },[begin,reset,canvas,owner,media]);
  useLayoutEffect(()=>{
    const before = previous.current;
    previous.current = motion;
    if (!motion || !before || motion.view === before.view) return;
    if (!consecutiveMotion(before,motion)) {reset();return;}
    if (motion.view.receivedAt != null && owner.performance.now()-motion.view.receivedAt > 600) return;
    const response = resolvedScenery(before,motion);
    if (response) begin(response);
    else if (cue.current?.kind === "visitor" && !canVisit(motion)) reset();
  },[motion,begin,owner,reset]);

  const waiting = enabled && visible && !!motion && canVisit(motion);
  useLayoutEffect(()=>{
    if (!waiting) return;
    let timer = 0;
    const schedule = () => {
      owner.clearTimeout(timer);
      if (!owner.document.hidden && !media.matches) timer = owner.setTimeout(visit, 18500 + world.length*410);
    };
    function visit() {
      if (!canvas.dataset.resolution && !canvas.dataset.visitor) begin("visitor");
      schedule();
    }
    schedule();
    owner.document.addEventListener("visibilitychange", schedule);
    media.addEventListener("change",schedule);
    return ()=>{
      owner.clearTimeout(timer);
      owner.document.removeEventListener("visibilitychange", schedule);
      media.removeEventListener("change",schedule);
    };
  },[waiting,owner,media,begin,canvas,world]);
  const playHit=useCallback(()=>{
    canvas.dispatchEvent(new CustomEvent("meridian-map-foley",{bubbles:true}));
  },[canvas]);
  useLayoutEffect(()=>{
    if(!set || world!=="clock" || !motion || !enabled)return;
    set.root.userData.chime=playHit;
    return ()=>{delete set.root.userData.chime;};
  },[set,world,!!motion,enabled,playHit]);

  useFrame(()=>{
    const active=cue.current;
    if (!set || !enabled || media.matches || owner.document.hidden) return;
    const now = owner.performance.now();
    const clock = story.current;
    const before=clock.seconds;
    if (clock.last) clock.seconds += Math.max(0,now-clock.last)/1000;
    clock.last = now;
    // Accent one action per cycle. The clock uses actual marble travel
    // because winding it changes the rate independently of elapsed time.
    const hit=world==="jade"?crossedBambooStop(before,clock.seconds)
      :world==="glacier"?crossedStop(before,clock.seconds,2.6,17)
      :world==="hive"?crossedStop(before,clock.seconds,1.62,13.8)
      :world==="forge"?crossedStop(before,clock.seconds,14.96,48)
      :false;
    if(motion && hit)playHit();
    if (!active) {
      if (set.ambient && motion) set.pose(0,"rest",0,clock.seconds,clock.turn);
      return;
    }
    const age = (now-active.start)/1000;
    const progress = age/(active.kind==="visitor"?7:3.5);
    if (progress>=1) { reset(); return; }
    set.pose(age,active.kind,progress,clock.seconds,clock.turn);
  });
  return set && place ? <group position={place.center} rotation={[0,place.angle,0]} scale={place.unit}>
    <primitive object={set.root} dispose={null} />
  </group> : null;
}
