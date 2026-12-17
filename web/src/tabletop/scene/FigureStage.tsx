import { Canvas, useThree } from "@react-three/fiber";
import { useCallback, useLayoutEffect, useMemo } from "react";
import { isFirefox } from "../renderingOptions";
import { Object3D, Mesh, BasicShadowMap, PCFShadowMap, type OrthographicCamera } from "three";
import type { Figure, SeatEmote } from "../motion/seatAvatarMotion";
import { roster } from "../motion/figureCatalog";
import { FaceClearance } from "./FaceClearance";
import { RosterAvatar } from "./characters/RosterAvatar";
import { pitch, type SeatPlacement } from "./boardLayout";

type StageProps = {
  model: Figure;
  emote?: SeatEmote;
  sample?: { name:string; progress:number };
  yaw?:number;
  tilt?:number;
  motion?:boolean;
  zoom?:number;
  soft?:boolean;
};
const board={width:400,height:380};

export function FigurePortrait({model,emote,sample,yaw=0,tilt=0,motion=true,zoom=1,soft=true}:StageProps) {
  const camera=useThree(state=>state.camera) as OrthographicCamera;
  const area=useThree(state=>state.size);
  const invalidate=useThree(state=>state.invalidate);
  const seat=useMemo(() => ({
    local:true, seat:{id:"A",accent:roster[model].accent,life:40,hand:6},
    avatar:{x:46,y:model==="keeper"?16:32,width:308,height:308}
  }) as SeatPlacement,[model]);
  const scene=useThree(state=>state.scene);
  const center=useMemo(()=>{const p=new Object3D();p.position.set(0,116,60);return p;},[]);
  useLayoutEffect(()=>{
    scene.traverse(node=>{
      if (node instanceof Mesh && node.material?.isMeshStandardMaterial) {
        node.receiveShadow=soft;
        node.castShadow=soft;
      }
    });
    invalidate();
  },[soft,scene,model,invalidate]);
  const idle=useCallback(()=>{},[]);
  useLayoutEffect(()=>{
    // Orbit around the torso, allowing the moth's back-swept wings to turn inside the frame.
    const depth=model==="moth"?75:111;
    const cy=depth*Math.cos(pitch), cz=depth*Math.sin(pitch);
    const angle=pitch-tilt;
    const horizontal=Math.cos(yaw);
    const orbitMargin=1-.165*yaw*yaw-.72*tilt*tilt;
    const span=model==="elf"||model==="orrery"||model==="golem"||model==="owl"?463:432;
    camera.zoom=zoom*orbitMargin*Math.min(3.6,area.width/span,area.height/396);
    camera.position.set(599*Math.sin(yaw),cy+599*horizontal*Math.cos(angle),cz+599*horizontal*Math.sin(angle));
    camera.up.set(0,Math.sin(pitch),-Math.cos(pitch));
    camera.lookAt(0,cy,cz);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    invalidate();
  },[camera,area.width,area.height,model,zoom,yaw,tilt,invalidate]);
  return <>
    {soft ? <>
    <primitive object={center}/>
    <ambientLight intensity={.55} color="#cde5ff"/>
    <directionalLight position={[-268,572,-74]} target={center} intensity={2.02} color="#fff0d9"
      castShadow shadow-mapSize-width={1024} shadow-mapSize-height={1024} shadow-bias={-.00025}
      shadow-normalBias={.73} shadow-radius={3.4} shadow-camera-near={15} shadow-camera-far={950}
      shadow-camera-left={-214} shadow-camera-right={214} shadow-camera-top={214} shadow-camera-bottom={-214}/>
    <directionalLight position={[-320,-220,-158]} intensity={2.3} color="#63d7cd"/>
    <directionalLight position={[310,-120,-236]} intensity={2.66} color="#9dbbff"/>
    <directionalLight position={[162,220,332]} intensity={.51} color="#dce7ff"/>
    </> : <>
    <ambientLight intensity={.81} color="#c1e6ef"/>
    <directionalLight position={[-290,340,160]} intensity={2.2} color="#ffecd5"/>
    <directionalLight position={[-210,220,-260]} intensity={2.2} color="#61ebd2"/>
    <directionalLight position={[240,-95,-300]} intensity={2.9} color="#8cafff"/>
    </>}
    <RosterAvatar key={model} model={model} anchor={seat} size={board} motion={motion} register={idle} sample={sample}
      observation={{scope:"figure-preview",turn:1,revision:1,full:false,online:true,figures:{A:model},emotes:emote?[emote]:[]}} />
    {model==="keeper" && <FaceClearance/>}
  </>;
}

export function FigureStage({capture=false,...props}:StageProps & {capture?:boolean}) {
  return <Canvas shadows={{type:isFirefox() ? BasicShadowMap : PCFShadowMap}} orthographic frameloop="demand" dpr={capture ? 1 : [1.5,2]}
    camera={{near:1,far:2000,zoom:1,position:[0,735,320]}}
    gl={{alpha:true,antialias:true,preserveDrawingBuffer:capture}}>
    <FigurePortrait {...props}/>
  </Canvas>;
}
