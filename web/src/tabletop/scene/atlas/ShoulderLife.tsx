import {useFrame,useThree} from "@react-three/fiber";
import {useMemo,useRef} from "react";
import {Color,InstancedMesh,Object3D} from "three";
import {tableSurface,type Size,rectCenter,screenToWorld,pitch} from "../boardLayout";
import {worlds,type World} from "../worlds";
import {limit} from "./gutter";
import {hash} from "./motionMath";
import {floorDepth} from "./threads";
import { useReducedMotionQuery } from "../../../reducedMotion";

type Props={world:World;size:Size;perspective:boolean;enabled:boolean;victory?:boolean};
const {cos,sin,PI}=Math;

// Actual small solids moving through the trough. These borrow the instrument
// clock; no browser animation, timer, sprite sheet, shadow pass or loop.
export function ShoulderLife({world,size,perspective,enabled,victory=false}:Props){
  const ref=useRef<InstancedMesh>(null);
  const canvas=useThree(s=>s.gl.domElement);
  const owner=canvas.ownerDocument.defaultView!;
  const media=useReducedMotionQuery(owner);
  const material=worlds[world],drift=material.drift;
  const flowers=world==="sakura"||world==="maple"||world==="grove";
  const hot=drift==="heat",rain=drift==="rain";
  const count=victory?98:flowers?23:hot?39:24;
  const tmp=useMemo(()=>new Object3D(),[]);
  const tint=useMemo(()=>new Color(),[]);
  const rect=tableSurface(size,perspective);
  const depth=rect.height/cos(pitch),unit=Math.min(depth/1000,rect.width/1600);
  const age=useRef(0);
  const start=useRef<number|undefined>(undefined);
  const seeds=useMemo(()=>Array.from({length:count},(_,i)=>({
    p:hash(i*211+world.length),q:hash(i*37+31),r:hash(i+3)
  })),[world,count]);
  useFrame(({invalidate},delta)=>{
    const mesh=ref.current;
    if(!mesh)return;
    const active=enabled&&!media.matches&&!owner.document.hidden;
    mesh.visible=active;
    if(!active)return;
    const now=owner.performance.now();
    if(start.current==null)start.current=now;
    age.current+=Math.min(.084,delta);
    const time=age.current;
    const rise=Math.min(1,(now-start.current)/3800);
    if(victory&&rise<1)invalidate();
    const sweep=sin(PI*rise)**.7;
    const response=canvas.dataset.relicActive?1:0;
    for(let i=0;i<count;i++){
      const {p,q,r}=seeds[i];
      const side=i%2===0?-1:1;
      const t=(p+time*(.035+q*.042)*(hot?1.8:1))%1;
      const life=sin(t*PI);
      const turn=6.28*t+2*PI*r;
      const z=(t-.5)*1100*(hot||drift==="water"?-1:1);
      let h=3+life*(12+14*q);
      let x=side*(limit(z,perspective)-19-63*q+(flowers?22:13)*sin(turn*1.7));
      let y=z+12*sin(turn);
      let scale=(flowers?5.2:hot?2.15:1.67)*(.4+r)*life;
      if(victory){
        // Gold fragments spill upwards in staggered opposing currents.
        // The banner and its real buttons remain ordinary DOM.
        const u=Math.min(1,Math.max(0,rise*1.28-.24*p));
        const spread=sin(PI*u);
        x=side*(170+q*330+spread*(104+68*r)+21*sin(10*u+r*8));
        y=(.5-u)*(482+316*r)+132*(q-.5);
        h=44*spread;
        scale=(2+5*q)*sweep*spread;
      }
      tmp.position.set(x*rect.width/1600,h*unit,y*depth/1000);
      tmp.rotation.set(1.8*turn,r*6.28+turn,turn*.32);
      tmp.scale.set(scale*unit,scale*unit*.34,scale*unit*(rain?2.7:flowers?1.5:1.12));
      tmp.updateMatrix();mesh.setMatrixAt(i,tmp.matrix);
      tint.set(victory&&i%3?"#ecc386":i%3?material.glint:material.fire);
      tint.multiplyScalar(victory?.88:flowers?.31:.40+.17*response);
      mesh.setColorAt(i,tint);
    }
    mesh.instanceMatrix.needsUpdate=true;
    if(mesh.instanceColor)mesh.instanceColor.needsUpdate=true;
    if(victory&&rise>=1)mesh.visible=false;
  });
  return <instancedMesh ref={ref} args={[undefined,undefined,count]} visible={false}
    position={screenToWorld(rectCenter(rect),size,0)} raycast={()=>undefined} frustumCulled={false}>
    <sphereGeometry args={[1,7,5]}/>
    <meshStandardMaterial roughness={.47} metalness={.12} onBeforeCompile={shader=>{
      shader.vertexShader=shader.vertexShader.replace("#include <project_vertex>",
        "#include <project_vertex>\n{vec3 p=(modelMatrix*instanceMatrix*vec4(transformed,1.)).xyz;"+floorDepth+"}");
    }}/>
  </instancedMesh>;
}
