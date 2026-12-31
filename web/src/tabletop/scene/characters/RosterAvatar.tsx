import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type {Visit} from "../atlas/visitPath";
import { noHit } from "../atlas/motionMath";
import { useFrame, useThree } from "@react-three/fiber";
import { AdditiveBlending, Group, Mesh, MeshBasicMaterial, MeshDepthMaterial, RGBADepthPacking, type Material } from "three";
import { defaultFigure, isFigure, roster, type Figure } from "../../motion/figureCatalog";
import { avatarCueProgress, glintLength, planSeatAvatar, type SeatAvatarObservation, type SeatAvatarVisit } from "../../motion/seatAvatarMotion";
import { avatarFaceSocket, type AvatarPose } from "../SeatAvatar";
import { pitch, rectCenter, screenToWorld, type SeatPlacement, type Size } from "../boardLayout";
import { arms, torsoFigure } from "./body";
import { enamel, figureDetail, Sculpt, sides, type FigureDetail } from "./sculpt";
import { previewListener } from "../animationPreview";
import {useIdleVisit} from "../useIdleVisit";
import { figureDurations, perform, watchTable, type Rig } from "./motion";
import { followVisitor } from "./motion/watch";
import { advanceCue, beginCue, holdPose, type FigureCue } from "./poseTransition";
import { buildCameo, playCameo } from "./cameos";
import { heads } from "./heads";
import { useReducedMotionQuery } from "../../../reducedMotion";

declare const __NP_ANIMATION_REVIEW__: boolean;
const reviewEnabled = import.meta.env.DEV ||
  (typeof __NP_ANIMATION_REVIEW__ !== "undefined" && __NP_ANIMATION_REVIEW__);
type Review = {name:string; figure:Figure; seat:string; durationMs:number; signal:AbortSignal; start?:number};
const routines=["breathe","settle","listen","stretch"];

function sampleFigure(rig:Rig,name:string,t:number){
  const routine=routines.indexOf(name);
  if(name==="cameo")playCameo(rig,t);
  else if(name==="visitor")followVisitor(rig,Math.cos(t*Math.PI)*1.6,.72,Math.sin(t*Math.PI)**2);
  else if(name==="watch"||routine>=0)watchTable(rig,t,1,routine>=0,routine);
  else if(name==="hit_left"||name==="hit_right")perform(rig,"hit",t,name==="hit_left"?-1:1);
  else perform(rig,name,t);
}

type Props = {
  gaze?:{readonly current:Visit|undefined}; displayWidth?:number; model:string; anchor:SeatPlacement; size:Size; motion:boolean; illuminated?:boolean;
  register:(pose:AvatarPose|null)=>void; observation?:SeatAvatarObservation;
  sample?:{name:string;progress:number};
};

// The bust ends at the lower curve of the coat. Clip moving sleeves to
// that same curve in figure space, including in the studio shadow pass.
// Keep the wrist and fingers articulated below it so they rise continuously.
function cropSleeves(material:Material,root:Group,hem:number) {
  const prepare=material.onBeforeCompile;
  material.customProgramCacheKey=()=>"meridian-sleeve-"+material.type;
  material.onBeforeCompile=(shader,renderer)=>{
    prepare.call(material,shader,renderer);
    shader.uniforms.figureFrame={value:root.matrixWorld};
    shader.uniforms.hem={value:hem};
    shader.vertexShader="uniform mat4 figureFrame; varying vec2 bustPoint;\n"+shader.vertexShader
      .replace("#include <project_vertex>",`
        vec3 offset=(modelMatrix*vec4(transformed,1.)).xyz-figureFrame[3].xyz;
        vec3 up=figureFrame[1].xyz;
        bustPoint=vec2(dot(offset,figureFrame[0].xyz),dot(offset,up))/dot(up,up);
        #include <project_vertex>
      `);
    shader.fragmentShader="uniform float hem; varying vec2 bustPoint;\n"+shader.fragmentShader
      .replace("#include <clipping_planes_fragment>",`
        #include <clipping_planes_fragment>
        if(bustPoint.y < hem + .42*min(.2,bustPoint.x*bustPoint.x)) discard;
      `);
  };
}

export function sculptFigure(id:Figure,detail: FigureDetail = "studio",table=false){
  const root=new Group();
  root.name="figure-"+id;
  const torso=new Sculpt(root,enamel(),detail).branch("anatomy-torso",[0,-.62,0]);
  const chest=torso.branch("anatomy-chest",[0,.62,0]);
  const head=chest.branch("anatomy-head",[0,-.18,-.031]);
  const face=head.branch("anatomy-face",[0,.18,.031]);
  torsoFigure(chest,id);
  const sleeves=id!=="hart"&&id!=="ram"&&id!=="owl"&&id!=="drake";
  const cloth=sleeves?enamel():undefined;
  const armParent=cloth?new Sculpt(chest.bone,cloth,detail):chest;
  const limbs=sides.map(s=>arms(armParent,id,s));
  if(cloth){
    const depth=new MeshDepthMaterial({depthPacking:RGBADepthPacking});
    // End above the separate basalt forearms or the sleeve cuff at rest.
    const hem=id==="golem"?-.604:id==="rook"?-.629:id==="elf"||id==="goblin"?-.646:-.704;
    cropSleeves(cloth,root,hem);
    cropSleeves(depth,root,hem);
    for(const arm of limbs)arm.socket.traverse(node=>{
      if(node instanceof Mesh && node.material===cloth)node.customDepthMaterial=depth;
    });
  }
  heads[id](face,chest);
  face.close();
  const rig:Rig={id,head:head.bone,torso:torso.bone,arms:limbs,eyes:[],ears:[],fringe:[],wings:[],stones:[],brows:[]};
  root.traverse(node=>{
    if(!(node instanceof Group))return;
    switch(node.name){
      case "living-null-face":rig.glyph=node;break;
      case "iris":rig.eyes.push(node);break;
      case "ear":rig.ears.push(node);break;
      case "fringe":rig.fringe.push(node);break;
      case "wing":rig.wings.push(node);break;
      case "sun-ray":case "sun-ring":case "sun-eye":
      case "heartstone":case "astrolabe":case "moonstone":case "satellite":
        node.userData.side=Math.sign(node.position.x);rig.stones.push(node);break;
      case "brow":rig.brows.push(node);break;
      case "spell-light":rig.spell=node;break;
      case "jaw":rig.jaw=node;break;
    }
  });
  if(table)rig.cameo=buildCameo(root,id,detail);
  perform(rig,"idle",0);
  return {rig,root};
}

function dispose(root:Group){
  const materials=new Set<Material>();
  root.traverse(node=>{
    if(node instanceof Mesh) {
      node.geometry.dispose();
      materials.add(node.material);
      if(node.customDepthMaterial)materials.add(node.customDepthMaterial);
    }
  });
  for(const material of materials) {
    if(material instanceof MeshBasicMaterial) material.map?.dispose();
    material.dispose();
  }
}
export function RosterAvatar({model,anchor,size,motion,illuminated,register,observation,sample,displayWidth,gaze}:Props){
  const id=isFigure(model)?model:defaultFigure(anchor.seat.id);
  const width=anchor.avatar.width;
  const desired=displayWidth == null ? "studio" : figureDetail(displayWidth);
  const [detail,setDetail]=useState(desired);
  // Commit a new mesh once a resize settles. Keep moving the existing rig
  // at the current seat scale during the drag.
  useEffect(()=>{
    if(detail===desired)return;
    const timer=setTimeout(()=>setDetail(desired),225);
    return ()=>clearTimeout(timer);
  },[desired,detail]);
  const table=!!observation && observation.scope!=="figure-preview" && !sample;
  const withCameo=table || sample?.name==="cameo";
  const {rig,root}=useMemo(()=>sculptFigure(id,detail,withCameo),[id,detail,withCameo]);
  const seat=anchor.seat.id;
  const socket=avatarFaceSocket(anchor,size);
  const canvas=useThree(state=>state.gl.domElement);
  const invalidate=useThree(state=>state.invalidate);
  const owner=canvas.ownerDocument.defaultView!;
  const reduced=useReducedMotionQuery(owner);
  const clock=useRef<FigureCue|undefined>(undefined);
  const review=useRef<Review|undefined>(undefined);
  const release=useRef<{start:number;blend:ReturnType<typeof holdPose>}|undefined>(undefined);
  const scanning=useRef(false);
  const looking=useRef(false);
  const flash=useRef<number|null|undefined>(undefined);
  const previous=useRef<SeatAvatarVisit|undefined>(undefined);
  const glow=useRef<MeshBasicMaterial>(null);
  const preview=observation?.scope==="figure-preview";
  const online=observation?.online!==false && !anchor.seat.retiring;
  const allowed=motion && online && !sample;
  const probe="data-avatar-cue-"+seat.toLowerCase();

  const clearLabel=useCallback(()=>{
    const name=clock.current?.name;
    if(name && canvas.dataset.figureEmote===name) delete canvas.dataset.figureEmote;
    if(name && id==="keeper" && canvas.dataset.keeperEmote===name) delete canvas.dataset.keeperEmote;
  },[id,canvas]);
  const showLabel=useCallback((name:string)=>{
    canvas.dataset.figureEmote=name;
    if(id==="keeper")canvas.dataset.keeperEmote=name;
  },[canvas,id]);
  const reset=useCallback(()=>{
    clearLabel();
    clock.current=undefined;
    review.current=undefined;
    release.current=undefined;
    scanning.current=looking.current=false;
    flash.current=undefined;
    if(glow.current)glow.current.opacity=0;
    perform(rig,"idle",0);
    canvas.removeAttribute(probe);
  },[clearLabel,canvas,probe,rig]);
  useLayoutEffect(()=>()=>dispose(root),[root]);
  useLayoutEffect(()=>{
    register({torso:rig.torso,head:rig.head,interruptCue:reset,handlesRecoil:true});
    return ()=>register(null);
  },[register,rig,reset]);
  useLayoutEffect(()=>{
    if(!observation)return;
    const emote=observation.emotes?.find(item=>item.seat===seat);
    const next={...observation,id:seat,active:!!anchor.seat.active,priority:!!anchor.seat.priority,emote};
    const now=owner.performance.now();
    const prior=previous.current;
    const cue=planSeatAvatar(prior,next,now);
    previous.current=next;
    if(!allowed || reduced.matches || owner.document.hidden || (cue.reset && !(preview && emote && !prior))){
      reset();
      return;
    }
    const defeated=next.pose?.defeated.includes(seat) && !prior?.pose?.defeated.includes(seat);
    const celebrating=next.pose?.winner===seat && prior?.pose?.winner!==seat;
    if(defeated || celebrating){
      const name=defeated?"defeat":"celebrate";
      clock.current=beginCue(rig,clock.current,name,now,looking.current||scanning.current||!!release.current);
      showLabel(name);
    }else if(cue.emote || (preview && emote && !prior)) {
      const name=emote?.preset??"hello";
      if(!Object.hasOwn(figureDurations,name))return;
      clock.current=beginCue(rig,clock.current,name,now,looking.current||scanning.current||!!release.current);
      if(clock.current.name===name)showLabel(name);
    } else if(cue.nod && !clock.current)clock.current=beginCue(rig,undefined,"nod",now,looking.current||scanning.current||!!release.current);
    if(cue.glint)flash.current=null;
    if(clock.current || cue.glint)invalidate();
  },[allowed,observation,owner,preview,rig,reset,reduced,invalidate,showLabel,seat,anchor.seat.active,anchor.seat.priority]);
  useLayoutEffect(()=>{
    const stop=()=>{reset();invalidate();};
    const hit=(event:Event)=>{
      const detail=(event as CustomEvent).detail;
      if(!allowed||owner.document.hidden||reduced.matches||detail?.seat!==seat)return;
      clearLabel();
      clock.current=beginCue(rig,clock.current,"hit",owner.performance.now(),looking.current||scanning.current||!!release.current,
        detail.direction<0?-1:1);
      canvas.dataset.figureHurt=String(Number(canvas.dataset.figureHurt??0)+1);
      if(id==="keeper")canvas.dataset.keeperHurt=String(Number(canvas.dataset.keeperHurt??0)+1);
      invalidate();
    };
    const play=(event:Event)=>{
      const item=(event as CustomEvent<Review>).detail;
      if(!allowed||owner.document.hidden||reduced.matches||item.seat!==seat||item.figure!==id)return;
      const {name}=item;
      if(name==="hit_left"||name==="hit_right"){
        hit(new CustomEvent("meridian-card-contact",{detail:{seat,direction:name==="hit_left"?-1:1}}));
      }else if(name==="nod"||Object.hasOwn(figureDurations,name)){
        clock.current=beginCue(rig,clock.current,name as FigureCue["name"],owner.performance.now(),
          looking.current||scanning.current||!!release.current);
        if(name!=="nod")showLabel(name);
      }else{
        reset();
        if(name==="priority")flash.current=null;
      }
      review.current=item;
      item.signal.addEventListener("abort",()=>{if(review.current===item)stop();},{once:true});
      invalidate();
    };
    const previewStage = !!previewListener(canvas);
    if(reviewEnabled || previewStage)canvas.addEventListener("meridian-figure-review",play);
    canvas.addEventListener("meridian-card-contact",hit);
    canvas.addEventListener("meridian-effect-contact",hit);
    reduced.addEventListener("change",stop);
    owner.document.addEventListener("visibilitychange",stop);
    return ()=>{
      reset();
      if(reviewEnabled || previewStage)canvas.removeEventListener("meridian-figure-review",play);
      canvas.removeEventListener("meridian-card-contact",hit);
      canvas.removeEventListener("meridian-effect-contact",hit);
      reduced.removeEventListener("change",stop);
      owner.document.removeEventListener("visibilitychange",stop);
    };
  },[allowed,reset,clearLabel,showLabel,rig,canvas,owner,reduced,id,invalidate,seat]);
  useLayoutEffect(()=>{
    if(sample) {
      sampleFigure(rig,sample.name,sample.progress);
      invalidate();
    }
  },[sample,rig,invalidate,observation]);
  const idle=useIdleVisit(seat+"-"+id,allowed&&table,
    id==="orrery"||id==="golem"||id==="rook"||id==="keeper"?3200:id==="fox"?2400:2770);
  useFrame(()=>{
    const cue=clock.current;
    const item=review.current;
    if(item&&!cue&&item.name!=="priority"){
      const now=owner.performance.now();
      item.start??=now;
      const progress=(now-item.start)/item.durationMs;
      idle(true);
      if(progress>=1)reset();
      else{
        sampleFigure(rig,item.name,progress);
        invalidate();
      }
      return;
    }
    const focus=gaze?.current;
    const glance=allowed&&!cue&&!reduced.matches && focus?.seat===seat && focus.amount>.001;
    const survey=idle(Boolean(cue||glance||flash.current!==undefined||sample));
    // A resolution, priority flash or another player's emote can cancel an
    // ambient visit mid-stride. Ease out from the actual displayed pose.
    if(cue||survey||sample||!allowed||reduced.matches||owner.document.hidden)release.current=undefined;
    else if(scanning.current || looking.current!==glance){
      release.current={start:owner.performance.now(),blend:holdPose(rig,false)};
    }
    looking.current=Boolean(glance);
    scanning.current=Boolean(survey);
    if(survey){
      if(survey.cameo)playCameo(rig,survey.t);
      else watchTable(rig,survey.t,survey.direction,survey.brief,survey.routine);
      return;
    }
    if(!cue && !glance && flash.current===undefined&&!release.current)return;
    const now=owner.performance.now();
    // Validate cue freshness at receipt, but start on the first presentable
    // frame. A cold material compile can outlast an entire nod or glint.
    if(flash.current===null)flash.current=now;
    const highlight=avatarCueProgress(now,flash.current,glintLength);
    let amount=0;
    if(cue){
      const prior=cue.name;
      const value=advanceCue(rig,cue,now);
      if(value===undefined)reset();
      else{
        if(cue.name!==prior)showLabel(cue.name);
        amount=value;
      }
    }
    if(glance && focus){
      const dx=focus.x-focus.face.x,dy=focus.y-focus.face.y;
      followVisitor(rig,dx/width,dy/width,focus.amount);
      if(glow.current)glow.current.color.set(focus.accent);
      amount=.91*focus.amount;
    }
    if(release.current){
      if(!glance){
        perform(rig,"idle",0);
        if(glow.current)glow.current.color.set(roster[id].accent);
      }
      if(release.current.blend(now-release.current.start))invalidate();
      else release.current=undefined;
    }
    if(import.meta.env.DEV || import.meta.env.VITE_TABLETOP_METRICS==="1"){
      const state=[clock.current?.name==="nod"?"nod":clock.current?"emote":"",highlight?"priority":""].filter(Boolean).join(" ");
      if(state)canvas.setAttribute(probe,state);
      else canvas.removeAttribute(probe);
    }
    if(glow.current)glow.current.opacity=Math.max(.76*highlight,amount);
    if(flash.current!==undefined && now-flash.current>=glintLength){
      flash.current=undefined;
      if(item?.name==="priority")review.current=undefined;
    }
    if(clock.current||flash.current!==undefined)invalidate();
  });

  const center=rectCenter(anchor.avatar);
  const base=screenToWorld({x:center.x,y:center.y+width*.409},size,3);
  // Place the eye plane, not the center of the cranium, on the shared hit socket.
  const depth=.231*width*.8;
  return <group>
    {!preview && <group position={base} scale={[.72,1,.16]}>
      <mesh raycast={noHit}><cylinderGeometry args={[width*.41,width*.46,5,28]}/><meshStandardMaterial color="#14232b" roughness={.45} metalness={.3}/></mesh>
      <mesh position={[0,2,0]} rotation={[-Math.PI/2,0,0]} raycast={noHit}>
        <torusGeometry args={[width*.409,width*.021,6,36]}/>
        <meshStandardMaterial color={illuminated||anchor.seat.priority?"#ffe0a4":"#ac8650"} roughness={.43} metalness={.44}/>
      </mesh>
      <mesh position={[0,3,0]} rotation={[-Math.PI/2,0,0]} raycast={noHit}>
        <ringGeometry args={[width*.42,width*.52,48]}/>
        <meshBasicMaterial ref={glow} color={roster[id].accent} transparent opacity={0} depthWrite={false} blending={AdditiveBlending}/>
      </mesh>
    </group>}
    <group position={[socket[0],socket[1]-Math.cos(pitch)*depth,socket[2]-Math.sin(pitch)*depth]}
           rotation={[pitch-Math.PI/2,0,0]} scale={width*.8}>
      <primitive object={root}/>
    </group>
  </group>;
}
