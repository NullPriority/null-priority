import { useFrame } from "@react-three/fiber";
import { useLayoutEffect, useMemo, useRef, type RefObject } from "react";
import { AdditiveBlending, DoubleSide, Group, Mesh, ShaderMaterial } from "three";
import { fragmentShader, threads, vertexShader } from "./atlas/threads";
import {windborne} from "./atlas/windborne";
import { inscribe } from "./atlas/inscribe";
import type { Splash } from "./atlas/WorldMoment";
import type { World } from "./worlds";

export function WorldLife({world,phase,unit}:{world:World;phase:RefObject<Splash>;unit:number}){
  const root=useRef<Group>(null);
  const batch=useMemo(threads,[]);
  const pieces=useRef<Mesh>(null);
  const material=useRef<ShaderMaterial>(null);
  const uniforms=useMemo(()=>({time:{value:1}}),[]);
  const lifted=useMemo(()=>world==="paper"||world==="lido"?undefined:windborne(world),[world]);
  useLayoutEffect(()=>()=>lifted?.dispose(),[lifted]);
  const wake=useRef<Splash | null>(null);
  useLayoutEffect(()=>()=>batch.geometry.dispose(),[batch]);
  useFrame(()=>{
    const group=root.current;
    if(!group)return;
    const cue=phase.current;
    group.visible=cue.t<1;
    if(!group.visible)return;
    if(wake.current!==cue){
      wake.current=cue;
      inscribe(world,cue.count,Boolean(cue.ambient),batch.trace);
      batch.flush();
      group.position.set(cue.x,0,cue.z);
      group.rotation.y=-(cue.heading??0);
      group.scale.setScalar(unit*(cue.ambient ? .43 : cue.edge ? .78 : 1));
    }
    if(lifted && pieces.current){
      const natural=world==="maple"||world==="sakura"||world==="jade"||world==="reef";
      pieces.current.visible=natural||(!cue.edge&&!cue.ambient);
      if(pieces.current.visible)lifted.pose(cue.t,cue.count);
    }
    if(material.current)material.current.uniforms.time.value=cue.t;
  });
  return <group ref={root} visible={false}>
    {lifted&&<mesh ref={pieces} geometry={lifted.geometry} material={lifted.material} frustumCulled={false} raycast={()=>undefined} dispose={null} />}
    <mesh geometry={batch.geometry} frustumCulled={false} raycast={()=>undefined}>
      <shaderMaterial ref={material} uniforms={uniforms} vertexShader={vertexShader} fragmentShader={fragmentShader}
        transparent depthWrite={false} side={DoubleSide} forceSinglePass toneMapped={false}
        blending={AdditiveBlending}/>
    </mesh>
  </group>;
}
