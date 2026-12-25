import {bothBanks,livingPlacement} from "./livingPlacement";
import {ShoulderLife} from "./ShoulderLife";
import { SanctuaryBanks } from "./SanctuaryBanks";
import {buildSkyRelic} from "./SkyRelics";
import {buildWaterRelic} from "./WaterRelics";
import {buildCanopyRelic} from "./CanopyRelics";
import type {PointLight} from "three";
import {useCallback,useLayoutEffect,useMemo,useRef} from "react";
import {useFrame,useThree} from "@react-three/fiber";
import {Group,Mesh,Material,Texture} from "three";
import type {World} from "../worlds";
import {screenToWorld,unprojectPoint,type BoardLayout,type Size} from "../boardLayout";
import {clearOf,obstructions} from "./visitPath";
import type {TableRelic} from "./relicTypes";
import {useIdleVisit} from "../useIdleVisit";
import {foxShrine} from "./FoxShrine";
import { useReducedMotionQuery } from "../../../reducedMotion";

function makeObject(world:World):TableRelic|undefined{
  if(world==="maple")return foxShrine();
  if(["tide","reef","jade","paper","lido","glacier","voyage"].includes(world))return buildWaterRelic(world);
  if(["grove","sakura","hive","fen","dune","rose"].includes(world))return buildCanopyRelic(world);
  return buildSkyRelic(world);
}
export function disposeRelic(object:Group) {
  const materials=new Set<Material>();
  const textures=new Set<Texture>();
  object.traverse(node=>{
    if(!(node instanceof Mesh))return;
    node.geometry.dispose();
    for(const material of Array.isArray(node.material)?node.material:[node.material]){
      materials.add(material);
    }
  });
  for(const material of materials){
    for(const value of Object.values(material))if(value instanceof Texture)textures.add(value);
    material.dispose();
  }
  textures.forEach(texture=>texture.dispose());
}

const ignore=()=>undefined;
// Play the actual miniature's joints in short movements. A clock must never
// tick backwards and a ship should keep its heading when a spell is cast.
// Each row is [seconds advanced per idle second, emphasis, lamplight].
const character:Record<World,readonly [number,number,string]>={
  maple:[.85,.19,"#ff9e48"],grove:[.81,.23,"#ffe67b"],sakura:[.92,.28,"#ffc2a4"],
  hive:[.88,.32,"#ffc452"],fen:[.82,.34,"#7ceada"],dune:[.65,.39,"#5ef5d6"],rose:[.71,.33,"#ffa0b8"],
  tide:[.75,.23,"#7bfcff"],reef:[.84,.24,"#86ffed"],jade:[.94,.31,"#a2fab8"],
  paper:[.82,.22,"#ffe0a4"],voyage:[.89,.25,"#abe6ff"],glacier:[.66,.29,"#a6deff"],lido:[.72,.18,"#7bfaf4"],
  storm:[.64,.28,"#a9d8ff"],forge:[.74,.38,"#ff8738"],library:[.71,.16,"#ffd588"],
  crypt:[.82,.24,"#79fce9"],eclipse:[.56,.19,"#ff9c6d"],transit:[.73,.29,"#b8abff"],
  orrery:[.67,.2,"#b3e1ff"],clock:[.89,.08,"#fed797"],
};
type Props={world:World;layout:BoardLayout;size:Size;perspective:boolean;enabled:boolean};
export function RelicStage({world,layout,size,perspective,enabled}:Props){
  const canvas=useThree(state=>state.gl.domElement),invalidate=useThree(state=>state.invalidate);
  const owner=canvas.ownerDocument.defaultView!;
  const media=useReducedMotionQuery(owner);
  const item=useMemo(()=>{
    const next=makeObject(world);
    if(!next)return;
    next.root.traverse(node=>{
      node.raycast=ignore;
      if(node instanceof Mesh && node.material instanceof Material && !node.material.transparent){
        node.castShadow=true;node.receiveShadow=true;
      }
    });
    next.pose(0,0);
    return next;
  },[world]);
  const place=useMemo(()=>{
    if(!item || size.width<680 || size.height<430)return;
    const [u,v]=item.anchor??[1468,667];
    const obstacles=obstructions(layout,size,perspective);
    const bank=livingPlacement(layout,size,perspective,bothBanks(world));
    if(bank)obstacles.push({x:bank.x-62*bank.unit,y:bank.y-bank.extent,width:124*bank.unit,height:2*bank.extent});
    // Fit the instrument on the opposite bank when its usual perch is
    // occupied. Keep the projected crown, base and hit area together.
    if(bank && bothBanks(world))obstacles.push({x:size.width-bank.x-62*bank.unit,y:bank.y-bank.extent,width:124*bank.unit,height:2*bank.extent});
    const river=layout.guides.find(g=>g.river);
    if(river)obstacles.push({x:0,y:river.from.y-size.height*.085,width:size.width,height:size.height*.17});
    for(const scale of [1,.79,.61,.48,.39]){
      const unit=Math.min(size.width/1600,size.height/1000)*scale;
      const radius=(item.radius??75)*unit;
      const preferred=Math.min(size.width-1.4*radius,u/1600*size.width);
      const edge=1.42*radius;
      for(const x of [preferred,edge,size.width-edge]){
        for(const dy of [0,-96,105,-181,170,-296,-399,275]){
          const y=(v+dy)*size.height/1000;
          if(y<1.28*radius||y+radius>size.height*.92)continue;
          if(!clearOf({x,y:y-radius*.1},obstacles,1.15*radius))continue;
          const floor=perspective?unprojectPoint({x,y},size,0):{x,y};
          return {x,y,radius,unit,base:screenToWorld(floor,size,.02)};
        }
      }
    }
  },[size,layout,perspective,item,world]);
  useLayoutEffect(()=>{if(item)return()=>disposeRelic(item.root);},[item]);
  const time=useRef(0),started=useRef(-1),last=useRef(0),duration=useRef(0);
  const location=useRef(place);
  const [rate,emphasis,color]=character[world];
  const visit=useIdleVisit("+"+world,enabled&&Boolean(place),2940,"edge");
  const drifting=useRef(false);
  const lamp=useRef<PointLight>(null);
  const basePower=world==="maple"?390:world==="grove"?1370:560;
  const resetPose=useCallback(()=>{
    started.current=-1;drifting.current=false;time.current=0;
    delete canvas.dataset.relicIdle;delete canvas.dataset.relicActive;
    item?.pose(0,0);
    if(lamp.current)lamp.current.intensity=basePower*(location.current?.unit??1)**2;
  },[canvas,item,basePower]);
  useLayoutEffect(()=>{
    location.current=place;
    if(!place||!item)return;
    canvas.dataset.relic=world;
    const area=JSON.stringify([place.x,place.y,place.radius].map(Math.round));
    canvas.dataset.relicBox=area;
    return ()=>{delete canvas.dataset.relic; delete canvas.dataset.relicBox;};
  },[canvas,item,place,world]);

  useLayoutEffect(()=>{
    if(!item)return;
    const field=canvas.closest("#meridian-battlefield");
    let lastGesture=-10000;
    const stop=()=>{resetPose();invalidate();};
    if(!enabled)stop();
    const begin=(kind:string)=>{
      if(!enabled||!location.current||owner.document.hidden||media.matches)return;
      const now=owner.performance.now();
      if(started.current>=0 && now-started.current<duration.current){
        // Approaching the model can start its greeting just before a press.
        // Preserve its pose while stretching that greeting into the full response.
        if(kind==="edge"){
          const progress=(now-started.current)/duration.current;
          duration.current=3220;
          // Reverse a fading response on the same pose, without a snap.
          started.current=now-Math.min(progress,1-progress)*duration.current;
          canvas.dataset.relicActive=kind;
        }
        return;
      }
      if(kind==="pass"&&now-lastGesture<6000)return;
      lastGesture=now;
      started.current=now;last.current=now;
      duration.current=kind==="pass"?1870:3220;
      canvas.dataset.relicActive=kind;
      invalidate();
    };
    const event=(evt:Event)=>begin(String((evt as CustomEvent).detail).split("/")[0]);
    const answer=()=>begin("resonance");
    const pass=(e:PointerEvent)=>{
      const p=location.current;
      if(!p||e.buttons||e.target!==canvas||started.current>=0)return;
      const rect=canvas.getBoundingClientRect();
      if(Math.hypot(e.clientX-rect.left-p.x,e.clientY-rect.top-p.y)<p.radius)begin("pass");
    };
    field?.addEventListener("meridian-rim",event);
    canvas.addEventListener("meridian-resonate",answer);
    canvas.addEventListener("pointermove",pass,{passive:true});
    media.addEventListener("change",stop);
    owner.document.addEventListener("visibilitychange",stop);
    return ()=>{
      field?.removeEventListener("meridian-rim",event);
      canvas.removeEventListener("meridian-resonate",answer);
      canvas.removeEventListener("pointermove",pass);
      media.removeEventListener("change",stop);
      owner.document.removeEventListener("visibilitychange",stop);
      started.current=-1;delete canvas.dataset.relicActive;delete canvas.dataset.relicIdle;
      drifting.current=false;
    };
  },[canvas,item,enabled,media,owner,invalidate,resetPose]);

  useFrame(()=>{
    const drift=visit(false);
    if(!item||owner.document.hidden||!enabled)return;
    // A preference change can be observed before its change event arrives.
    // Retire the active pose on this last demand frame too.
    if(media.matches){
      if(started.current>=0||drifting.current)resetPose();
      return;
    }
    if(!location.current){
      if(drifting.current){delete canvas.dataset.relicIdle;drifting.current=false;}
      if(started.current>=0){delete canvas.dataset.relicActive;started.current=-1;}
      return;
    }
    const resting=!drift&&!drifting.current;
    const now=owner.performance.now();
    if(Boolean(drift)!==drifting.current){
      drifting.current=Boolean(drift);
      if(drift)canvas.dataset.relicIdle=world;
      else delete canvas.dataset.relicIdle;
    }
    const elapsed=Math.min(.108,Math.max(0,(now-last.current)/1000));
    last.current=now;
    const breath=drift?Math.sin(Math.PI*drift.t)**2:0;
    const lift=drift?breath*emphasis*(drift.brief?.76:1):0;
    if(started.current<0){
      if(resting)return;
      time.current+=elapsed*rate*Math.min(1,breath*6);
      item.pose(time.current,lift);
      if(lamp.current)lamp.current.intensity=(basePower+1420*lift)*location.current.unit**2;
      return;
    }
    const u=Math.min(1,(now-started.current)/duration.current);
    time.current+=elapsed;
    const strength=Math.sin(Math.PI*u)**2;
    // Preserve the idle phase beneath the full reaction so there is no snap
    // into a default pose at either end of the player's interaction.
    item.pose(time.current,lift+(1-lift)*strength);
    if(lamp.current)lamp.current.intensity=(basePower+1420*lift+(world==="maple"?810:2810)*strength)*location.current.unit**2;
    if(u<1)invalidate();
    else{started.current=-1;delete canvas.dataset.relicActive;}
  });
  return <>
    {size.width>=680 && size.height>=430 && enabled&&<ShoulderLife world={world} size={size} perspective={perspective} enabled/>}
    {size.width>=680 && size.height>=430 &&
      <SanctuaryBanks world={world} size={size} layout={layout} perspective={perspective} enabled={enabled} relic={place}/>}
    {item&&place&&<group position={place.base} scale={place.unit}>
      <pointLight ref={lamp} color={color} position={[-18,48,28]}
        intensity={basePower*place.unit**2} distance={172*place.unit} decay={2} />
      <primitive object={item.root}/>
    </group>}
  </>;
}
