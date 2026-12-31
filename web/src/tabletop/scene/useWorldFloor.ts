import {skipHeading, waterTrail} from "./atlas/moonSkip";
import {sceneryAt} from "./atlas/sceneryHit";
import {surfaces,deformation,slope,refract} from "./atlas/surfaceWake";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { Color, DataTexture, LinearFilter, LinearMipmapLinearFilter, Plane, Raycaster, SRGBColorSpace, Vector2, Vector3, Vector4, type Material } from "three";
import { screenToWorld, type BoardLayout, type Size } from "./boardLayout";
import { quietEdge } from "./atlas/quietEdge";
import { rimLights, rimLightShader } from "./atlas/rimLight";
import type { Splash } from "./atlas/WorldMoment";
import { worlds, type World } from "./worlds";
import { cachedPigment, materialWidth, requestPigment, type Pigment } from "./terrainPigment";
import { pigment } from "./baseGrain";
import { retainTerrain } from "./TerrainBridge";
import { rgbaTextureBytes } from "./cardTextures";
import { prefersReducedMotion, useReducedMotionQuery } from "../../reducedMotion";

// GPU resources belong to the renderer that created them, even if
// another window has the same world selected.
function createMaterial(surface: Pigment) {
  const texture = new DataTexture(new Uint8Array(surface.bytes),surface.width,Math.round(surface.width/1.6));
  texture.generateMipmaps = true;
  texture.magFilter = LinearFilter;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.colorSpace = SRGBColorSpace;
  texture.flipY = false;
  texture.needsUpdate = true;
  return texture;
}

// Start on the actual 3D worktop even on a cold page or if workers are
// unavailable. The fine-grain pass changes only the surface material.
function useTerrainMaterial(world: World | undefined, width: number, owner: Window) {
  const [paint, setPaint] = useState(() => cachedPigment(world));
  const current = paint?.world === world ? paint : cachedPigment(world);
  const size = current?.width;
  const [unavailable, setUnavailable] = useState<{ world: World; width: number }>();
  useEffect(() => {
    if (!world || size === width) return;
    const fallback = () => setUnavailable({ world, width });
    if (!size) return requestPigment(world, width, setPaint, fallback);
    let release: (() => void) | undefined;
    const timer = owner.setTimeout(() => {
      release = requestPigment(world, width, setPaint, fallback);
    }, 140);
    return () => {owner.clearTimeout(timer); release?.();};
  },[owner, world, width, size]);
  const map = useMemo(() => {
    if (!world) return;
    return createMaterial(current ?? {world, width: 96, bytes: pigment(world, 96)});
  }, [world, current]);
  useEffect(() => {
    if (current) retainTerrain(current);
    return () => map?.dispose();
  }, [map, current]);
  return {map, size, settled: !world || size === width || (unavailable?.world === world && unavailable.width === width)};
}
type GiveLife = (event: MouseEvent) => void;
function playingCard(canvas:HTMLCanvasElement) {
  const data=canvas.dataset;
  return data.resolution || data.tableauRef || data.slamRef || data.physicalDrop || data.impactRef;
}
export type LifeRef = RefObject<GiveLife | undefined>;
type Phase = { start: number; duration: number; hit: boolean };

export function useWorldFloor(world: World | undefined, size: Size, surfaceWidth: number, depth: number,
  centerZ: number, wake: LifeRef, motion: boolean, layout: BoardLayout, turn?: number, exploring=true) {
  const interactive=useRef(exploring);
  useLayoutEffect(()=>{interactive.current=exploring;},[exploring]);
  const invalidate=useThree(s=>s.invalidate);
  const camera=useThree(s=>s.camera);
  const canvas=useThree(s=>s.gl.domElement);
  const owner=canvas.ownerDocument.defaultView!;
  const media=useReducedMotionQuery(owner);
  const width=materialWidth(size.width);
  const {map:image, size:paintWidth, settled}=useTerrainMaterial(world,width,owner);
  const active=Boolean(world&&image);
  const clock=useRef<Phase | undefined>(undefined);
  const splash=useRef<Splash>({ t:1, x:0,z:0, count:0 });
  const uniforms=useMemo(()=>({
    uWorldTime: {value:0},uWorldEnergy:{value:0},uWake:{value:new Vector3(.5,.5,1)},
    uPool:{value:new Vector4(0,0,0,0)},uSurface:{value:0},uDepth:{value:0},uWater:{value:0},
    uKind:{value:0}, uHue:{value:new Color()},
    uRimPhase:{value:0},uRimTint:{value:new Color()},uFinish:{value:0},
  }),[]);
  useLayoutEffect(()=>{
    if (!active) return;
    canvas.dataset.grain = paintWidth ? "full" : "base";
    invalidate();
    return () => {delete canvas.dataset.grain;};
  },[canvas,active,paintWidth,settled,invalidate]);
  useLayoutEffect(()=>{
    if(!active || !world)return;
    splash.current={x:0,z:0,t:1,count:0};
    uniforms.uPool.value.set(0,0,0,0);
    uniforms.uWorldTime.value=0;
    uniforms.uKind.value=world==="forge"?0:(world==="tide"||world==="lido")?1:world==="grove"?2:
      world==="glacier"?3:world==="storm"?4:world==="fen"||world==="crypt"?5:
      world==="reef"||world==="jade"||world==="paper"?6:world==="orrery"||world==="transit"||world==="eclipse"?7:8;
    uniforms.uHue.value.set(worlds[world].fire);
    const [finish,tint]=rimLights[world];
    uniforms.uRimTint.value.set(tint);
    uniforms.uFinish.value=finish;
    uniforms.uRimPhase.value=0;
    invalidate();
    return ()=>{delete canvas.dataset.environment;delete canvas.dataset.surfaceModel;};
  },[active,world,canvas,invalidate,uniforms]);
  useLayoutEffect(()=>{
    const canMove=()=>active && motion && !media.matches && !owner.document.hidden;
    const stop=()=>{
      clock.current=undefined;
      uniforms.uWorldEnergy.value=0;
      if(media.matches||!motion)uniforms.uRimPhase.value=0;
      uniforms.uWake.value.z=1; splash.current.t=1;
      delete canvas.dataset.environmentActive;
      delete canvas.dataset.edgeLife;
      invalidate();
    };
    const launch=(x:number,z:number,edge=false)=>{
      if(!canMove() || !interactive.current)return;
      if(!edge && (playingCard(canvas)||field?.querySelector("[data-tableau-ref],[data-stack-flight],[data-dragging]")))return;
      uniforms.uWake.value.set(.5+x/surfaceWidth,.5-(z-centerZ)/depth,0);
      const count=splash.current.count+1;
      const heading=world==="tide" && !edge ? skipHeading(x,z-centerZ,count) : undefined;
      if (heading !== undefined) {
        const unit=Math.min(3,size.height/830);
        uniforms.uPool.value.set(surfaceWidth/unit,-depth/unit,Math.cos(heading),Math.sin(heading));
      } else uniforms.uPool.value.set(0,0,0,0);
      splash.current={x,z,t:0,count,edge,heading};
      clock.current={start:owner.performance.now(),duration:2700,hit:true};
      canvas.dataset.environmentActive="touch";
      // The actual instrument on the bank answers the gesture in its own
      // pose cycle. A cast can quiet the floor without cutting that short.
      if(!edge)canvas.dispatchEvent(new Event("meridian-resonate"));
      invalidate();
    };
    const plane=new Plane(new Vector3(0,1,0),.48);
    wake.current=event=>{
      if(!canMove() || !interactive.current || event.button!==0 || event.target!==canvas) return;
      const box=canvas.getBoundingClientRect();
      const pixel=new Vector2((event.clientX-box.left)*2/box.width-1,1-(event.clientY-box.top)*2/box.height);
      const prop=sceneryAt(canvas,event.clientX-box.x,event.clientY-box.y);
      if(prop==="resident" || prop==="stag"){
        canvas.dispatchEvent(new Event("meridian-"+prop));
        return;
      }
      const edge=(Math.abs(pixel.x)>.84 || prop==="relic") && size.width>=640;
      if(edge)canvas.dispatchEvent(new CustomEvent("meridian-rim",{detail:"edge",bubbles:true}));
      const ray=new Raycaster();
      ray.setFromCamera(pixel,camera);
      const point=ray.ray.intersectPlane(plane,new Vector3());
      if(!point)return;
      launch(point.x,point.z,edge);
    };
    const centre=()=>launch(0,0);
    const playing=(event:Event)=>{
      if((clock.current?.hit&&!splash.current.edge) || (event instanceof KeyboardEvent&&event.key==="Escape"))stop();
    };
    const field=canvas.closest("#meridian-battlefield");
    field?.addEventListener("pointerdown",playing,true);
    field?.addEventListener("keydown",playing,true);
    canvas.addEventListener("meridian-explore",centre);
    canvas.addEventListener("meridian-card-action",playing);
    media.addEventListener("change",stop);
    owner.document.addEventListener("visibilitychange",stop);
    return ()=>{
      field?.removeEventListener("pointerdown",playing,true);
      field?.removeEventListener("keydown",playing,true);
      canvas.removeEventListener("meridian-explore",centre);
      canvas.removeEventListener("meridian-card-action",playing);
      media.removeEventListener("change",stop);
      owner.document.removeEventListener("visibilitychange",stop);
      wake.current=undefined; stop();
    };
  },[active,world,motion,media,owner,invalidate,canvas,uniforms,wake,camera,surfaceWidth,depth,centerZ]);
  // A short environmental response for a turn handoff. No perpetual frame loop.
  const lastTurn=useRef(turn);
  useLayoutEffect(()=>{
    const changed=lastTurn.current!=null && turn!=null && turn>lastTurn.current;
    lastTurn.current=turn;
    if(!changed||!active||!motion||owner.document.hidden||prefersReducedMotion(owner))return;
    if(clock.current && (splash.current.edge||splash.current.ambient) && splash.current.t<1)return;
    const edge = world && turn!=null && !["maple","eclipse","storm","glacier","orrery","forge","library","clock"].includes(world) ?
      quietEdge(layout,size,turn,camera.type==="PerspectiveCamera",canvas) : undefined;
    clock.current={start:owner.performance.now(),duration:edge?2650:1800,hit:false};
    uniforms.uWake.value.z=1;
    if(edge){
      const [x,,z]=screenToWorld(edge,size,0);
      splash.current={x,z,t:0,ambient:true,count:splash.current.count};
      canvas.dataset.edgeLife=world;
    } else splash.current.t=1;
    canvas.dataset.environmentActive="turn";invalidate();
  },[turn,active,motion,owner,canvas,camera,uniforms,invalidate,world,layout,size]);
  useFrame((_,delta)=>{
    // Follow the frames already requested by the scene. Never schedule a
    // draw just for glints, or jump forward after a long wait between turns.
    const phase=uniforms.uRimPhase;
    if(world&&active&&size.width>=680&&motion&&!media.matches&&!owner.document.hidden)
      phase.value+=Math.min(.091,delta)*rimLights[world][2];
    else phase.value=0;
    const cue=clock.current;
    if(!cue) return;
    const t=cue.hit && !splash.current.edge && playingCard(canvas) ? 1 : Math.min(1,(owner.performance.now()-cue.start)/cue.duration);
    uniforms.uWorldTime.value=t*6.28318;
    uniforms.uWorldEnergy.value=Math.sin(t*Math.PI);
    if(cue.hit) uniforms.uWake.value.z=t;
    if(cue.hit || (splash.current.ambient && canvas.dataset.edgeLife))splash.current.t=t;
    if(t<1)invalidate();
    else {clock.current=undefined; delete canvas.dataset.environmentActive;delete canvas.dataset.edgeLife;}
  });
  useLayoutEffect(()=>{
    uniforms.uDepth.value=depth;
    uniforms.uWater.value=world==="tide"||world==="reef"?1:0;
    uniforms.uSurface.value=world?surfaces[world]??0:0;
  },[world,depth,uniforms]);
  const compile=useMemo<Material["onBeforeCompile"]>(()=>shader=>{
    Object.assign(shader.uniforms,uniforms);
    shader.vertexShader=deformation+shader.vertexShader
      .replace("#include <beginnormal_vertex>",slope)
      .replace("#include <begin_vertex>","#include <begin_vertex>\n transformed.z-=vSlope.z*uDepth;");
    shader.fragmentShader=`
      varying vec3 vSlope;
      uniform float uSurface;
      uniform float uWorldTime;
      uniform float uWorldEnergy;
      uniform vec3 uWake;
      uniform float uKind;
      uniform vec3 uHue;
      uniform float uFinish;
      uniform float uRimPhase;
      uniform vec3 uRimTint;
      ${waterTrail}
    `+shader.fragmentShader.replace("#include <opaque_fragment>",`
      outgoingLight-=reflectedLight.directSpecular*.68;
      #include <opaque_fragment>
    `).replace("#include <emissivemap_fragment>", `
      #include <emissivemap_fragment>
      vec2 p = vMapUv;
      ${rimLightShader}
      float glow = smoothstep(0.12,0.62,max(diffuseColor.r, max(diffuseColor.g,diffuseColor.b)));
      float side = smoothstep(.28,.45,abs(p.x-.5));
      if(uWorldEnergy<.001){
        totalEmissiveRadiance += diffuseColor.rgb * glow * (.24 + side*.28);
      }else{
      float time = uWorldTime;
      float turbulent = sin(83.0*p.x+sin(p.y*25.0+time)*1.4+time)+sin(p.y*42.0+time*2.);
      float flow = .28+(.5+.32*turbulent)*uWorldEnergy;
      // Wave fronts travel along hot seams at the two edges. Restrict the
      // displacement to incandescent texels so the paving stays still.
      float lava = (1.-step(.5,uKind)) * side * smoothstep(.04,.27,diffuseColor.r-diffuseColor.b);
      vec2 drift = vec2(.003*sin(39.*p.y+time*2.),.021*sin(12.*p.y+time));
      vec3 molten = texture2D(map,p+drift).rgb;
      diffuseColor.rgb = mix(diffuseColor.rgb, molten, lava*uWorldEnergy*.78);
      totalEmissiveRadiance += diffuseColor.rgb * glow * (.24 + side*flow);
      vec2 q = (p-uWake.xy)*vec2(1.60,1.);
      float r = length(q);
      float age = uWake.z;
      float a = smoothstep(0.,.05,age)*pow(1.-age,1.6);
      float wake = .09*exp(-r*29.);
      float fire = exp(-r*18.)*(.94+.42*turbulent);
      float dust = exp(-r*15.)*(.52+.23*turbulent);
      vec3 shine = uKind<.5 ? vec3(1.,.18,.012)*fire : uKind<1.5 ? vec3(.065,.66,.8)*wake : vec3(.42,.65,.15)*dust;
      if(uKind>2.5 && uWorldEnergy>.001){
        // Keep reflected light close to the touch and pick up the underlying grain.
        float near=exp(-r*27.);
        shine=uHue*.36*near;
        if(uKind<3.5){
          shine+=uHue*near*max(0.,.15+.08*turbulent);
        } else if(uKind<4.5){
          shine+=max(0.,.24+.22*turbulent)*near*uHue;
        } else if(uKind<5.5){
          shine+=max(0.,.36+.26*turbulent)*exp(-r*17.)*uHue;
        } else if(uKind<6.5){
          shine+=uHue*wake;
          vec3 current=texture2D(map,p+drift*.23).rgb;
          diffuseColor.rgb=mix(diffuseColor.rgb,current,uWorldEnergy*side*.64);
        }
        totalEmissiveRadiance+=uHue*side*glow*max(.0,turbulent)*uWorldEnergy*.24;
      }
      ${refract}
      if(uPool.x>0. && age<1. && dot(q,q)<.14){
        float lip=skips(p-uWake.xy,age,true);
        vec3 under=texture2D(map,p+.008*vSlope.xy).rgb;
        diffuseColor.rgb=mix(diffuseColor.rgb,under,min(.67,length(vSlope.xy)));
        totalEmissiveRadiance+=vec3(.29,.83,.92)*lip;
      }
      totalEmissiveRadiance+=a*shine*(uSurface==1. ? .18 : .62);
      }
    `);
  },[uniforms]);
  const pixels=image ? Math.max(width,paintWidth ?? 0) : width;
  const budget=world ? rgbaTextureBytes(pixels,Math.round(pixels/1.6)) : 0;
  // Publish a surface only after Three has drawn the mesh. The material
  // and camera can be mounted several frames before programs are ready.
  function painted() {
    if (world && canvas.dataset.environment !== world) {
      canvas.dataset.environment = world;
      canvas.dataset.surfaceModel = "relief";
    }
  }
  return { image, settled, compile, budget, splash, time: uniforms.uWorldTime, light: uniforms, painted };
}
