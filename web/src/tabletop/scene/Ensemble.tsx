import {Canvas,useThree} from "@react-three/fiber";
import {useLayoutEffect,useMemo} from "react";
import type {OrthographicCamera} from "three";
import {type Figure,roster} from "../motion/figureCatalog";
import type {SeatEmote} from "../motion/seatAvatarMotion";
import {pitch,type SeatPlacement} from "./boardLayout";
import {RosterAvatar} from "./characters/RosterAvatar";
const board={width:400,height:380};
const idle=()=>{};
type Props={figures:readonly Figure[];emote?:SeatEmote;motion:boolean;columns:number;sample?:{name:string;progress:number}};
function Cast({figures,emote,motion,columns,sample}:Props){
  const camera=useThree(state=>state.camera) as OrthographicCamera;
  const {width,height}=useThree(state=>state.size);
  const invalidate=useThree(state=>state.invalidate);
  const count=columns===5?3:5;
  const cellWidth=width/columns, cellHeight=height/count;
  const zoom=Math.min(cellWidth/436,(cellHeight-Math.min(32,cellHeight*.19))/393);
  const actors=useMemo(()=>figures.map(model=>({
    local:true,seat:{id:"A",accent:roster[model].accent,life:40,hand:6},
    avatar:{x:46,y:model==="keeper"?16:32,width:308,height:308}
  }) as SeatPlacement),[figures]);
  useLayoutEffect(()=>{
    camera.zoom=zoom;
    camera.position.set(0,740*Math.cos(pitch),740*Math.sin(pitch));
    camera.lookAt(0,0,0);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    invalidate();
  },[camera,width,height,zoom,invalidate]);
  return <>
    <ambientLight intensity={.64} color="#d7eaff"/>
    <directionalLight position={[-244,386,-47]} intensity={1.98} color="#ffebd7"/>
    <directionalLight position={[-310,-96,-185]} intensity={2.2} color="#7ee9d9"/>
    <directionalLight position={[260,-92,-285]} intensity={2.7} color="#94b5ff"/>
    <directionalLight position={[180,240,250]} intensity={.51} color="#dce7ff"/>
    {figures.map((id,i)=>{
      const wrap=columns===5?10:12;
      const row=i<wrap?Math.floor(i/columns):Math.floor(wrap/columns)+Math.floor((i-wrap)/(columns-1));
      const slot=i<wrap?i%columns:(i-wrap)%(columns-1)+.5;
      const x=(cellWidth*(slot+.5)-width*.5)/zoom;
      const up=(height*.5-cellHeight*(row+.5)+Math.min(24,cellHeight*.085))/zoom;
      return <group key={id} position={[x,Math.sin(pitch)*up,-Math.cos(pitch)*up]}>
        <RosterAvatar displayWidth={308 * zoom} model={id} anchor={actors[i]} size={board} motion={motion} register={idle} sample={sample}
          observation={{scope:"figure-preview",turn:1,revision:1,full:false,online:true,figures:{A:id},emotes:emote?[emote]:[]}} />
      </group>;
    })}
  </>;
}
export function Ensemble(props:Props){
  return <Canvas orthographic frameloop="demand" dpr={[1,1.5]} camera={{near:1,far:2000,zoom:1,position:[0,735,320]}}
   gl={{alpha:true,antialias:true}}><Cast {...props}/></Canvas>;
}