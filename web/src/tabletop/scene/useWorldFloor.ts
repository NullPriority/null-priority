import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { Color, DataTexture, LinearFilter, LinearMipmapLinearFilter, Plane, Raycaster, SRGBColorSpace, Texture, Vector2, Vector3, type Material } from "three";
import { screenToWorld, type BoardLayout, type Size } from "./boardLayout";
import { quietEdge } from "./atlas/quietEdge";
import { rimLights, rimLightShader } from "./atlas/rimLight";
import type { Splash } from "./atlas/WorldMoment";
import { worlds, type World } from "./worlds";
import { retainTerrain } from "./TerrainBridge";
import { rgbaTextureBytes } from "./cardTextures";

type FloorImage = { world: World; width: number; aspect: number; map: Texture; illustrated: boolean };
// Only worker-generated terrain can cross a renderer remount. The canvas
// may include private hands and must never be captured as a placeholder.
let lastSurface: FloorImage | undefined;
type GiveLife = (event: MouseEvent) => void;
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
  const media=useMemo(()=>owner.matchMedia("(prefers-reduced-motion: reduce)"),[owner]);
  const [floor,setFloor]=useState<FloorImage | undefined>(()=>lastSurface?.world===world ? lastSurface : undefined);
  const compact=size.width < 650;
  const width=compact ? 960 : size.width>2020 ? 2304 : 1536;
  const aspect=Math.round(10*Math.min(1.15,Math.max(.35,surfaceWidth/depth/1.6)))/10;
  const image=floor && floor.world===world ? floor.map : undefined;
  const resize = Boolean(image);
  const needsPaint = !image || floor?.width !== width || floor.aspect !== aspect;
  // Worker lifetimes follow resize requests. Textures belong to the
  // committed floor and stay bound while a replacement is being painted.
  useEffect(() => () => floor?.map.dispose(), [floor]);
  useLayoutEffect(()=>{
    if (floor && floor.world===world && floor.illustrated) canvas.dataset.surfaceArt=floor.world;
    else delete canvas.dataset.surfaceArt;
    return () => {delete canvas.dataset.surfaceArt;};
  },[floor,world,canvas]);
  const clock=useRef<Phase | undefined>(undefined);
  const splash=useRef<Splash>({ t:1, x:0,z:0, count:0 });
  const uniforms=useMemo(()=>({
    uWorldTime: {value:0},uWorldEnergy:{value:0},uWake:{value:new Vector3(.5,.5,1)},
    uKind:{value:0}, uHue:{value:new Color()},
    uRimPhase:{value:0},uRimTint:{value:new Color()},uFinish:{value:0},
  }),[]);
  useEffect(()=>{
    if(!needsPaint || !world || typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined") return;

    let worker:Worker;
    try { worker=new Worker(new URL("./environment.worker.ts",import.meta.url),{type:"module"}); }
    catch {return;}
    worker.onmessage=({data}:{data:{bytes:ArrayBuffer;illustrated:boolean}})=>{
      const texture=new DataTexture(new Uint8Array(data.bytes),width,Math.round(width/1.6));
      texture.generateMipmaps=true;
      texture.magFilter=LinearFilter;
      texture.minFilter=LinearMipmapLinearFilter;
      texture.colorSpace=SRGBColorSpace;
      texture.flipY=false; texture.needsUpdate=true;
      retainTerrain({world,width,bytes:data.bytes});
      lastSurface={world,width,aspect,map:texture,illustrated:data.illustrated};
      setFloor(lastSurface);
      worker.terminate();
      invalidate();
    };
    worker.onerror=()=>worker.terminate();
    const queued=owner.setTimeout(()=>worker.postMessage({world,width,aspect}),resize ? 140 : 0);
    return ()=>{
      owner.clearTimeout(queued);
      worker.onmessage=null; worker.terminate();
    };
  },[world,width,owner,invalidate,aspect,needsPaint,resize]);
  useLayoutEffect(()=>{
    if(!image || !world)return;
    canvas.dataset.environment=world;
    splash.current={x:0,z:0,t:1,count:0};
    uniforms.uKind.value=world==="forge"?0:(world==="tide"||world==="lido")?1:world==="grove"?2:
      world==="glacier"?3:world==="storm"?4:world==="fen"||world==="crypt"?5:
      world==="reef"||world==="jade"||world==="paper"?6:world==="orrery"||world==="transit"||world==="eclipse"?7:8;
    uniforms.uHue.value.set(worlds[world].fire);
    const [finish,tint]=rimLights[world];
    uniforms.uRimTint.value.set(tint);
    uniforms.uFinish.value=finish;
    uniforms.uRimPhase.value=0;
    invalidate();
    return ()=>{delete canvas.dataset.environment;};
  },[image,world,canvas,invalidate,uniforms]);
  useLayoutEffect(()=>{
    const canMove=()=>image && motion && !media.matches && !owner.document.hidden;
    const stop=()=>{
      clock.current=undefined;
      uniforms.uWorldEnergy.value=0;
      if(media.matches||!motion)uniforms.uRimPhase.value=0;
      uniforms.uWake.value.z=1; splash.current.t=1;
      delete canvas.dataset.environmentActive;
      delete canvas.dataset.edgeLife;
      invalidate();
    };
    const launch=(x:number,z:number)=>{
      if(!canMove() || !interactive.current || canvas.hasAttribute("data-resolution"))return;
      uniforms.uWake.value.set(.5+x/surfaceWidth,.5-(z-centerZ)/depth,0);
      splash.current={x,z,t:0,count:splash.current.count+1};
      clock.current={start:owner.performance.now(),duration:2700,hit:true};
      canvas.dataset.environmentActive="touch";
      invalidate();
    };
    const plane=new Plane(new Vector3(0,1,0),.48);
    wake.current=event=>{
      if(!canMove() || !interactive.current || event.button!==0 || event.target!==canvas) return;
      const box=canvas.getBoundingClientRect();
      const pixel=new Vector2((event.clientX-box.left)*2/box.width-1,1-(event.clientY-box.top)*2/box.height);
      if(canvas.dataset.residentBox){
        const [x,y,r]=JSON.parse(canvas.dataset.residentBox) as [number,number,number];
        if(Math.hypot(event.clientX-box.x-x,event.clientY-box.y-y)<r){
          canvas.dispatchEvent(new Event("meridian-resident"));
          return;
        }
      }
      if(canvas.dataset.stagBox){
        const [u,v,r]=JSON.parse(canvas.dataset.stagBox) as [number,number,number];
        if(Math.hypot(event.clientX-box.x-u,event.clientY-box.y-v)<r){
          canvas.dispatchEvent(new Event("meridian-stag"));
          return;
        }
      }
      const region=canvas.dataset.relicBox;
      const [x,y,r]=region?JSON.parse(region) as [number,number,number]:[-1000,-1000,0];
      if((Math.abs(pixel.x)>.84 || Math.hypot(event.clientX-box.x-x,event.clientY-box.y-y)<r) && size.width>=640){
        canvas.dispatchEvent(new CustomEvent("meridian-rim",{detail:"edge",bubbles:true}));
        return;
      }
      const ray=new Raycaster();
      ray.setFromCamera(pixel,camera);
      const point=ray.ray.intersectPlane(plane,new Vector3());
      if(!point)return;
      launch(point.x,point.z);
    };
    const centre=()=>launch(0,0);
    const playing=(event:Event)=>{if(clock.current?.hit || (event instanceof KeyboardEvent && event.key==="Escape"))stop();};
    const field=canvas.closest("#meridian-battlefield");
    field?.addEventListener("pointerdown",playing,true);
    field?.addEventListener("keydown",playing,true);
    canvas.addEventListener("meridian-explore",centre);
    media.addEventListener("change",stop);
    owner.document.addEventListener("visibilitychange",stop);
    return ()=>{
      field?.removeEventListener("pointerdown",playing,true);
      field?.removeEventListener("keydown",playing,true);
      canvas.removeEventListener("meridian-explore",centre);
      media.removeEventListener("change",stop);
      owner.document.removeEventListener("visibilitychange",stop);
      wake.current=undefined; stop();
    };
  },[image,motion,media,owner,invalidate,canvas,uniforms,wake,camera,surfaceWidth,depth,centerZ]);
  // A short environmental response for a turn handoff. No perpetual frame loop.
  const lastTurn=useRef(turn);
  useLayoutEffect(()=>{
    const changed=lastTurn.current!=null && turn!=null && turn>lastTurn.current;
    lastTurn.current=turn;
    if(!changed||!image||!motion||owner.document.hidden||owner.matchMedia("(prefers-reduced-motion: reduce)").matches)return;
    if(clock.current && !clock.current.hit && splash.current.ambient && splash.current.t<1)return;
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
  },[turn,image,motion,owner,canvas,camera,uniforms,invalidate,world,layout,size]);
  useFrame((_,delta)=>{
    // Follow the frames already requested by the scene. Never schedule a
    // draw just for glints, or jump forward after a long wait between turns.
    const phase=uniforms.uRimPhase;
    if(world&&image&&size.width>=680&&motion&&!media.matches&&!owner.document.hidden)
      phase.value+=Math.min(.091,delta)*rimLights[world][2];
    else phase.value=0;
    const cue=clock.current;
    if(!cue) return;
    const t=cue.hit && canvas.hasAttribute("data-resolution") ? 1 : Math.min(1,(owner.performance.now()-cue.start)/cue.duration);
    uniforms.uWorldTime.value=t*6.28318;
    uniforms.uWorldEnergy.value=Math.sin(t*Math.PI);
    if(cue.hit) uniforms.uWake.value.z=t;
    if(cue.hit || (splash.current.ambient && canvas.dataset.edgeLife))splash.current.t=t;
    if(t<1)invalidate();
    else {clock.current=undefined; delete canvas.dataset.environmentActive;delete canvas.dataset.edgeLife;}
  });
  const compile=useMemo<Material["onBeforeCompile"]>(()=>shader=>{
    Object.assign(shader.uniforms,uniforms);
    shader.fragmentShader=`
      uniform float uWorldTime;
      uniform float uWorldEnergy;
      uniform vec3 uWake;
      uniform float uKind;
      uniform vec3 uHue;
      uniform float uFinish;
      uniform float uRimPhase;
      uniform vec3 uRimTint;
    `+shader.fragmentShader.replace("#include <emissivemap_fragment>", `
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
      float wave = .16*(1.-pow(1.-age,3.));
      float a = smoothstep(0.,.05,age)*pow(1.-age,1.6);
      float line = abs(r-wave*(1.+.014*sin(atan(q.y,q.x)*11.+time)));
      float ice = exp(-line*265.) + .65*exp(-abs(r-wave*.78)*330.);
      float fire = exp(-r*18.)*(.94+.42*turbulent) + .38*exp(-line*74.);
      float dust = exp(-r*15.)*(.52+.23*turbulent);
      vec3 shine = uKind<.5 ? vec3(1.,.18,.012)*fire : uKind<1.5 ? vec3(.065,.66,.8)*ice : vec3(.42,.65,.15)*dust;
      if(uKind>2.5 && uWorldEnergy>.001){
        // Local illumination belongs to the object. Broad rings remain
        // exclusive to actual water, with the ripples close to the wake.
        float near=exp(-r*27.);
        shine=uHue*.62*near;
        if(uKind<3.5){
          float cloud=p.y-.83+.058*sin(16.*p.x+time*.9)+.019*cos(29.*p.x-time);
          float aurora=exp(-abs(cloud)*17.) * (.3+.44*sin(99.*p.x+sin(16.*p.x+time)*3.+p.y*4.));
          totalEmissiveRadiance+=vec3(.026,.34,.27)*max(.0,aurora)*uWorldEnergy;
        } else if(uKind<4.5){
          shine+=max(0.,.24+.22*turbulent)*near*uHue;
        } else if(uKind<5.5){
          shine+=max(0.,.36+.26*turbulent)*exp(-r*17.)*uHue;
        } else if(uKind<6.5){
          float ripple=wave*.5;
          float rings=exp(-abs(r-ripple)*447.)+.53*exp(-abs(r-ripple*.67)*425.);
          shine+=.48*uHue*rings;
          vec3 current=texture2D(map,p+drift*.23).rgb;
          diffuseColor.rgb=mix(diffuseColor.rgb,current,uWorldEnergy*side*.64);
        } else if(uKind<7.5){
          float orbit=length(q*vec2(1.,1.36));
          shine+=.23*exp(-abs(orbit-.059)*347.)*uHue;
        }
        totalEmissiveRadiance+=uHue*side*glow*max(.0,turbulent)*uWorldEnergy*.24;
      }
      totalEmissiveRadiance+=a*shine;
      }
    `);
  },[uniforms]);
  const pixels=image ? Math.max(width,floor?.width ?? 0) : width;
  const budget=world ? rgbaTextureBytes(pixels,Math.round(pixels/1.6)) : 0;
  return { image, compile, budget, splash, time: uniforms.uWorldTime };
}
