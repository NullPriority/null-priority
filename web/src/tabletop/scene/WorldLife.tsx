import { useFrame } from "@react-three/fiber";
import { useMemo, useRef, type RefObject } from "react";
import { AdditiveBlending, Color, Group, InstancedMesh, Object3D } from "three";
import { WorldMoment } from "./atlas/WorldMoment";
import { worlds, type World } from "./worlds";

type Splash = { t: number; x: number; z: number; count: number; ambient?: boolean };
const nothing=()=>undefined;
const tau=Math.PI*2;

function Koi({flip}:{flip:boolean}) {
  const color=flip?"#f7eadd":"#fc7841";
  return <group>
    <mesh raycast={nothing} scale={[.31,.23,.82]}><sphereGeometry args={[1,12,9]}/><meshStandardMaterial color={color}/></mesh>
    <mesh raycast={nothing} scale={[.22,.08,.31]} position={[0,.19,.17]}><sphereGeometry args={[1,10,6]}/><meshStandardMaterial color={flip?"#eb4b22":"#fdf0ba"}/></mesh>
    {[-1,1].map(sign=><group key={sign}>
      <mesh raycast={nothing} position={[sign*.225,.08,.42]}><sphereGeometry args={[.056,6,5]}/><meshBasicMaterial color="#081622"/></mesh>
      <mesh raycast={nothing} position={[sign*.33,0,-.08]} rotation={[0,-sign*.46,0]} scale={[.12,.04,.32]}>
        <sphereGeometry args={[1,7,5]}/><meshStandardMaterial color="#fcaa71"/>
      </mesh>
    </group>)}
    <group name="tail" position={[0,0,-.56]}>
      {[-1,1].map(sign=><mesh key={sign} raycast={nothing} position={[sign*.12,0,-.22]} rotation={[0,-sign*.62,0]} scale={[.11,.06,.33]}>
        <sphereGeometry args={[1,7,5]}/><meshStandardMaterial color="#ffb56e"/>
      </mesh>)}
    </group>
  </group>;
}

export function WorldLife({world,phase,unit}:{world:World;phase:RefObject<Splash>;unit:number}) {
  // Cloud Harbor uses its moored galleon and the signal beacons.
  if(world==="voyage")return null;
  return world==="forge"||world==="grove"||world==="tide"
    ? <Hearth world={world} phase={phase} unit={unit} />
    : <WorldMoment world={world} phase={phase} unit={unit}/>;
}

function Hearth({world,phase,unit}:{world:World;phase:RefObject<Splash>;unit:number}) {
  const root=useRef<Group>(null);
  const embers=useRef<InstancedMesh>(null);
  const koi=useRef<Group>(null);
  const tmp=useMemo(()=>new Object3D(),[]);
  const flare=useMemo(()=>new Color(),[]);
  const seeds=useMemo(()=>Array.from({length:32},(_,i)=>({
    angle:i*2.39996,rate:.48+((i*29)%37)/59,radius:17+(i*47)%73,size:.85+(i*17)%9*.19,
  })),[]);
  useFrame(()=>{
    const group=root.current, sparks=embers.current;
    if(!group || !sparks)return;
    const {x,z,t,count}=phase.current;
    group.visible=t<1;
    if(t>=1)return;
    group.position.set(x,.15,z);
    group.scale.setScalar(unit * (phase.current.ambient ? .47 : 1));
    const heat=world==="forge";
    for(const [i,seed] of seeds.entries()){
      const u=Math.min(1,Math.max(0,(t-i%4*.018)*(.82+seed.rate*.37)));
      const life=Math.sin(Math.PI*u);
      const a=seed.angle+count*.7;
      const orbit=heat?a:a+u*3.4;
      const r=seed.radius*(heat?u*1.48:Math.sqrt(u))*(count%3===0?1.25:1);
      const h=heat ? 1+Math.max(0,240*seed.rate*u*(1-u)) : 2+life*seed.rate*27;
      const wobble=heat?0:Math.sin(8*u+a)*14;
      tmp.position.set(Math.cos(orbit)*r+wobble,h,Math.sin(orbit)*r);
      tmp.rotation.set(0,orbit,heat?u*3:.1);
      const v=seed.size*(heat?1.5:1.2)*life*(.7+.25*Math.sin(a+tau*u*6));
      tmp.scale.set(v,heat?2.4*v:v,v);
      tmp.updateMatrix();sparks.setMatrixAt(i,tmp.matrix);
      flare.set(i%3===0 ? worlds[world].glint : worlds[world].fire);
      sparks.setColorAt(i,flare.multiplyScalar(heat ? 2.1 : 1.65));
    }
    sparks.instanceMatrix.needsUpdate=true;
    if(sparks.instanceColor)sparks.instanceColor.needsUpdate=true;
    if(koi.current)for(const [index,fish] of koi.current.children.entries()){
      const a=(t*1.05+index*.5)*tau;
      const r=(count%3===0?75:60)*Math.sin(Math.PI*t)**.44;
      fish.position.set(Math.cos(a)*r,1,Math.sin(a)*r);
      fish.rotation.y=-a;
      fish.scale.setScalar(20*Math.sin(Math.PI*t)**.52);
      const tail=fish.getObjectByName("tail");
      if(tail)tail.rotation.y=Math.sin(15*Math.PI*t)*.77;
    }
  });
  return <group ref={root} scale={unit} visible={false}>
    <instancedMesh args={[undefined,undefined,seeds.length]} ref={embers} raycast={nothing} frustumCulled={false}>
      <octahedronGeometry args={[1,0]}/><meshBasicMaterial transparent opacity={.95} blending={AdditiveBlending} depthWrite={false} toneMapped={false}/>
    </instancedMesh>
    {world==="tide" && <group ref={koi}><group><Koi flip={true}/></group><group><Koi flip={false}/></group></group>}
  </group>;
}
