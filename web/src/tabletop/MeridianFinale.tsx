import {ShoulderLife} from "./scene/atlas/ShoulderLife";
import {Canvas,useFrame,useThree} from "@react-three/fiber";
import {Component,useLayoutEffect,useMemo,useRef,type ReactNode} from "react";
import {isFirefox} from "./renderingOptions";
import {BasicShadowMap,PCFShadowMap,PerspectiveCamera,Texture} from "three";
import {fieldOfView,perspectiveDistance,pitch,rectCenter,screenToWorld,tableSurface,type BoardLayout} from "./scene/boardLayout";
import {useWorldFloor,type LifeRef} from "./scene/useWorldFloor";
import {Daylight,Terrain} from "./scene/atlas/Terrain";
import {LivingStage} from "./scene/atlas/LivingStage";
import {RelicStage} from "./scene/atlas/RelicStage";
import type {World} from "./scene/worlds";
import styles from "./finale.module.css";

const empty:BoardLayout={seats:[],lanes:[],guides:[],cards:[]};
type Props={world?:World;motion:boolean};

class SafeScenery extends Component<{children:ReactNode},{failed:boolean}>{
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  render(){return this.state.failed?null:this.props.children;}
}

// Terminal seats and hands are never mounted. This is the same physical
// surface, lens, lighting, obstructions and live instruments as the table.
function LastLight({world,motion}:Props){
  const {size,camera,invalidate,gl}=useThree();
  const canvas=gl.domElement;
  const blank=useMemo(()=>new Texture(),[]);
  const wake:LifeRef=useRef(undefined);
  const rect=tableSurface(size,true),depth=rect.height/Math.cos(pitch);
  const center=screenToWorld(rectCenter(rect),size,0);
  const floor=useWorldFloor(world,size,rect.width,depth,center[2],wake,motion,empty,undefined,false);
  const started=useRef(false);
  useLayoutEffect(()=>{
    const distance=perspectiveDistance(size.height);
    if(camera instanceof PerspectiveCamera){
      camera.fov=fieldOfView;camera.aspect=size.width/size.height;
      camera.near=80;camera.far=distance+2*size.height;
      camera.position.set(0,distance*Math.cos(pitch),distance*Math.sin(pitch));
      camera.lookAt(0,0,0);camera.updateProjectionMatrix();
    }
    invalidate();
  },[size.width,size.height,camera,invalidate]);
  useLayoutEffect(()=>()=>blank.dispose(),[blank]);
  useFrame(()=>{
    if(started.current||!floor.image||!motion||!canvas.dataset.painted)return;
    started.current=true;
    canvas.dispatchEvent(new CustomEvent("meridian-rim",{detail:"victory",bubbles:true}));
  });
  const painted=()=>{
    if(world&&!floor.image)return;
    floor.painted();
    if(!canvas.dataset.painted){canvas.dataset.painted="true";invalidate();}
  };
  return <>
    <color attach="background" args={["#10232e"]}/>
    <Daylight width={rect.width} depth={depth} world={world}/>
    {world&&floor.image&&<>
      <Terrain width={rect.width} depth={depth} center={center} world={world} texture={floor.image}
        cloth={blank} compile={floor.compile} ready={painted} light={floor.light}/>
      {motion&&<ShoulderLife world={world} size={size} perspective enabled victory/>}
      <LivingStage key={world} world={world} layout={empty} size={size} enabled={motion} perspective/>
      <RelicStage world={world} layout={empty} size={size} perspective enabled={motion}/>
    </>}
  </>;
}

// Terminal actions live independently in SessionBanners. Context failure
// leaves the plain stage in place with those actions still available.
export default function MeridianFinale({world,motion}:Props){
  return <div data-meridian-final={world??"felt"} className={styles.stage} id="meridian-battlefield" tabIndex={-1} aria-label="Match result">
    {world&&<SafeScenery><Canvas frameloop="demand" dpr={[1,1.4]} shadows={{type:isFirefox() ? BasicShadowMap : PCFShadowMap}}
      gl={{antialias:true,powerPreference:"low-power"}} camera={{position:[0,1000,0]}} fallback={<span/>}>
      <LastLight world={world} motion={motion}/>
    </Canvas></SafeScenery>}
  </div>;
}
