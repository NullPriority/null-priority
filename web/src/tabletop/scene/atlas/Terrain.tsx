import type {RefObject} from "react";
import type {Splash} from "./WorldMoment";
import {useFrame,useThree} from "@react-three/fiber";
import {GroveWind} from "./GroveWind";
import {groundcraft} from "./groundcraft";
import type {BankLight} from "./bankLight";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { compassTravel, compassPose, compassNeedle } from "./harborCompass";
import { floorDepth } from "./threads";
import { DoubleSide, MeshStandardMaterial, PlaneGeometry, type Texture, type Material, type BufferGeometry, type Mesh } from "three";
import {worlds,type World} from "../worlds";

import {beds} from "./substrate";
import {dais} from "./dais";
import {filigree} from "./filigree";

export function sculptFloor(width:number,depth:number,world:World|undefined,pitched=true){
  return world?dais(width,depth,world,pitched):new PlaneGeometry(width,depth);
}

function HarborDial({signal, unit, centerZ, inlay}:{
  signal?:RefObject<Splash>; unit:number; centerZ:number; inlay:BufferGeometry;
}) {
  const small=unit<.52;
  const needle=useMemo(()=>compassNeedle(small),[small]);
  useEffect(()=>()=>needle.dispose(),[needle]);
  const rotor=useRef<Mesh>(null);
  const initial=.58;
  const motion=useRef({from:initial, travel:0, serial:0});
  const uniforms=useMemo(()=>({bearing:{value:initial},pulse:{value:0},scale:{value:1}}),[]);
  uniforms.scale.value=unit;
  useFrame(()=>{
    const cue=signal?.current, arm=rotor.current, state=motion.current;
    // Keep the last reading at rest. A new press can redirect a moving
    // needle without snapping it back to north or needing another clock.
    if(!arm || !cue || cue.t>=1 || cue.ambient) {
      uniforms.pulse.value=0;
      return;
    }
    if(state.serial!==cue.count){
      state.serial=cue.count;
      state.from=uniforms.bearing.value;
      const centered=!cue.x&&!cue.z;
      state.travel=compassTravel(state.from, cue.x, centered?0:cue.z-centerZ, unit);
    }
    uniforms.pulse.value=cue.t;
    const bearing=compassPose(state.from,state.travel,cue.t);
    uniforms.bearing.value=bearing;
    arm.rotation.y=-bearing;
  });
  const prepare=useMemo<Material["onBeforeCompile"]>(()=>shader=>{
    shader.uniforms.uReading=uniforms.bearing;
    shader.uniforms.uSend=uniforms.pulse;
    shader.uniforms.uUnit=uniforms.scale;
    shader.vertexShader="varying vec2 compass;\n"+shader.vertexShader.replace("#include <begin_vertex>",
      "#include <begin_vertex>\n compass=position.xz;");
    shader.fragmentShader="varying vec2 compass; uniform float uReading,uSend,uUnit;\n"+shader.fragmentShader
      .replace("#include <emissivemap_fragment>",`
        #include <emissivemap_fragment>
        if(uSend>0.){
          float strength=smoothstep(.0,.16,uSend)*(1.-smoothstep(.33,.69,uSend));
          float aim=dot(normalize(compass),vec2(sin(uReading),-cos(uReading)));
          float rim=smoothstep(171.,227.,length(compass)/uUnit);
          float shaft=smoothstep(.923,.9994,aim);
          float glow=shaft*(.064+.46*rim)+.035*rim*max(aim,0.);
          totalEmissiveRadiance+=strength*glow*mix(vec3(.8,.52,.17),vec3(.23,.94,.86),shaft);
        }
      `);
  },[uniforms]);
  return <>
    <mesh geometry={inlay} receiveShadow raycast={()=>undefined}>
      <meshStandardMaterial vertexColors roughness={.42} metalness={.32} onBeforeCompile={prepare}/>
    </mesh>
    <mesh ref={rotor} geometry={needle} scale={unit} rotation={[0,-initial,0]} raycast={()=>undefined}
      castShadow receiveShadow>
      <meshStandardMaterial vertexColors color="#aa9c8d" roughness={.49} metalness={.33} side={DoubleSide} onBeforeCompile={inset}/>
    </mesh>
  </>;
}

// Keep the physical bevels, lighting and shadow. Compress only the
// depth-test range so even the tallest pin stays below a card or avatar.
const inset:Material["onBeforeCompile"]=shader=>{
  shader.vertexShader=shader.vertexShader.replace("#include <project_vertex>",
    "#include <project_vertex>\n{vec3 p=(modelMatrix*vec4(transformed,1.)).xyz;"+floorDepth+"}");
};

export function Terrain({width,depth,world,texture,cloth,center,ready,compile,signal,light,breeze}:{
  breeze?:boolean;
  width:number; depth:number; world?:World;texture?:Texture;cloth:Texture;
  light:BankLight;signal?:RefObject<Splash>;center:[number,number,number];ready:()=>void;compile:Material["onBeforeCompile"];
}){
  const pitched=useThree(s=>s.camera.type==="PerspectiveCamera");
  const geo=useMemo(()=>sculptFloor(width,depth,world,pitched),[depth,width,world,pitched]);
  const small=width<800;
  const shore=useMemo(()=>world&&world!=="voyage"?groundcraft(world,small,pitched,light):undefined,[world,small,pitched,light]);
  useFrame(()=>shore?.step?.());
  useEffect(()=>()=>{shore?.geom.dispose();shore?.material.dispose();},[shore]);
  // The worker replaces a low-resolution pigment with the finished map.
  // Both use the same shader. Keep that program alive even if the worker
  // finishes while the GPU is still linking the opening scene.
  const textured = Boolean(texture);
  const bump = textured && width > 940;
  const invalidate = useThree(state => state.invalidate);
  const material = useMemo(() => {
    const mat = new MeshStandardMaterial({ vertexColors: textured, color: textured ? "#fdfeff" : "#e1e4dc" });
    if (textured) mat.onBeforeCompile = compile;
    return mat;
  }, [compile, textured]);
  useLayoutEffect(() => {
    const bed = world && beds[world];
    if (Boolean(material.bumpMap) !== bump) material.needsUpdate = true;
    material.map = texture ?? cloth;
    material.bumpMap = bump && texture ? texture : null;
    material.bumpScale = bed?.grain === "water" ? .31 : .51;
    material.roughness = Math.max(.59, bed?.rough ?? .82);
    material.metalness = bed?.reflect ?? 0;
    invalidate();
  }, [bump, cloth, invalidate, material, texture, world]);
  useEffect(()=>()=>geo.dispose(),[geo]);
  useEffect(()=>()=>material.dispose(),[material]);
  const gold=useMemo(()=>world?filigree(world,width,depth):undefined,[world,width,depth]);
  useEffect(()=>()=>gold?.dispose(),[gold]);
  return <group position={[center[0],-.48,center[2]]}>
    <mesh rotation={[-Math.PI/2,0,0]} geometry={geo} material={material} receiveShadow
      onAfterRender={ready} raycast={()=>undefined}/>
    {gold&&texture&&(world==="voyage"
      ? <HarborDial signal={signal} unit={Math.min(width/1600,depth/1000)} centerZ={center[2]} inlay={gold}/>
      : <mesh geometry={gold} receiveShadow raycast={()=>undefined}>
          <meshStandardMaterial vertexColors roughness={.5} metalness={.25}/>
        </mesh>)}
    {world==="grove" && texture && <group scale={[width/1600,depth/1000,depth/1000]}>
      <GroveWind ground={geo} width={width} depth={depth} small={small} pitched={pitched} enabled={Boolean(breeze)} />
    </group>}
    {shore&&texture&&<mesh geometry={shore.geom} material={shore.material} receiveShadow castShadow
      scale={[width/1600,depth/1000,depth/1000]} raycast={()=>undefined} dispose={null}/>}
  </group>;
}

export function Daylight({world,width,depth}:{world?:World;width:number;depth:number}){
  const c=world?worlds[world]:undefined;
  const warm=world&&["maple","hive","forge","clock","dune","library"].includes(world);
  const cool=world&&["glacier","storm","tide","transit","crypt"].includes(world);
  const x=warm?-.47:cool?.4:-.32;
  const shadow=width>=2200?2048:width<850?768:1536;
  return <>
    <hemisphereLight color={cool?"#d2e6ff":warm?"#fff1da":"#e0edf5"} groundColor={c?.tile??"#19313d"} intensity={.76}/>
    <directionalLight position={[depth*x,depth*.91,-depth*.40]} intensity={1.69}
      color={warm?"#ffcf95":cool?"#c8e6ff":"#ffe0be"} castShadow
      shadow-mapSize={[shadow,shadow]} shadow-camera-left={-width*.635} shadow-camera-right={width*.635}
      shadow-camera-top={depth*.72} shadow-camera-bottom={-depth*.72} shadow-camera-far={Math.max(2000,depth*2.8)}
      shadow-intensity={.67} shadow-normalBias={.28} shadow-bias={-.000064} />
    <directionalLight position={[-x*depth,.44*depth,.79*depth]} color={c?.glint??"#b7dfef"} intensity={.45}/>
  </>;
}
