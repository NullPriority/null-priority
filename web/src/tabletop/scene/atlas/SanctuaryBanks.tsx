import {bothBanks,livingPlacement} from "./livingPlacement";
import {instrumentCrown} from "./instrumentCrown";
import { OrbitRocks } from "./OrbitRocks";
import {kilnFire} from "./kilnFire";
import {beaconGlass,beaconShafts} from "./harborBeams";
import { useFrame, useThree } from "@react-three/fiber";
import { useLayoutEffect, useMemo } from "react";
import { AdditiveBlending, Color, InstancedMesh, Matrix4, Object3D, PlaneGeometry, ShaderMaterial, Vector3 } from "three";
import { screenToWorld, unprojectPoint, type BoardLayout, type Size } from "../boardLayout";
import { useIdleVisit } from "../useIdleVisit";
import type { World } from "../worlds";
import { hash } from "./motionMath";
import { agedBronze, fittingGeometry, sanctuaries } from "./sanctuary";
import { clearOf, obstructions } from "./visitPath";
import { useReducedMotionQuery } from "../../../reducedMotion";

type Bank = { base: Matrix4; pivot: number; phase: number; scale: number; bounds:number[] };
type Props = {
  world: World; size: Size; layout: BoardLayout; perspective: boolean;
  enabled: boolean; relic?: { x: number; y: number; radius: number };
};
const {sin,cos} = Math;
const ignore = () => undefined;

function locations({size,layout,world,perspective,relic}: Props){
  const obstacles=obstructions(layout,size,perspective);
  if(relic)obstacles.push({x:relic.x-relic.radius,y:relic.y-1.2*relic.radius,
    width:2*relic.radius,height:2.3*relic.radius});
  const {width,height}=size;
  const unit=Math.min(width/1600,height/1000);
  const rows:Bank[]=[];
  const hanging=sanctuaries[world].form==="pendant";
  const basis=new Object3D();
  // Work backwards from the projected centre of the vessel. The supports
  // grow outwards, away from the table. Never squeeze in a half-hidden lamp.
  const sets:Record<World,number[]>={
    voyage:[.205,.852],storm:[.16,.377,.836],transit:[.332],grove:[.133,.345,.848],
    maple:[.29],forge:[.233,.844],sakura:[.18,.796],clock:[.222,.447],library:[.33],
    hive:[.376],glacier:[.269,.824],jade:[.197,.414,.892],tide:[.312],lido:[.316,.797],
    eclipse:[.184],orrery:[.373,.876],rose:[.225,.847],dune:[.245],crypt:[.24,.816],
    paper:[.282,.848],fen:[.305],reef:[.421,.79],
  };
  const anchors=sets[world];
  const bank=livingPlacement(layout,size,perspective,bothBanks(world));
  for(const side of [1,-1])for(const [i,f] of anchors.entries()){
    const seed=i*7+side*4;
    const nominal=unit*(i===1?1.26:i===2?.95:1.04);
    for(const [scale,offset] of [[1,0],[.9,.069],[.82,-.056],[.8,.127]]){
      const k=nominal*scale;
      const y=height*(f+offset+(side<0?.037:0));
      const inset=k*(world==="voyage"?84:world==="library"||world==="jade"||world==="paper"?86:i===1?90:i===0?52:63);
      const x=side>0?width-inset:inset;
      if(bank && (bank.side===side||bothBanks(world)) && Math.abs(y-bank.y)<bank.extent+68*k)continue;
      const p={x,y};
      if(y<k*80||y>height-k*88||![-41,0,41].every(d=>clearOf({x:p.x,y:p.y+d*k},obstacles,59*k)))continue;
      const pivot=side>0?-21:21;
      const centre=hanging?new Vector3(0,35,pivot+31):new Vector3(0,39,-6);
      const h=centre.y*k;
      const q=perspective?unprojectPoint(p,size,h):p;
      basis.position.set(...screenToWorld(q,size,h)).addScaledVector(centre,-k);
      basis.scale.setScalar(k);
      basis.updateMatrix();
      rows.push({base:basis.matrix.clone(),pivot,phase:hash(seed)*5.9,scale:k,bounds:[x,y,55*k].map(Math.round)});
      obstacles.push({x:x-54*k,y:y-98*k,width:108*k,height:196*k});
      break;
    }
  }
  return rows;
}

// A depth-tested falloff only around the light source. Its world-space centre
// follows the glass in the same transform as the cage and casts no new lights.
function radiance(color:string) {
  return new ShaderMaterial({
    transparent:true,depthWrite:false,blending:AdditiveBlending,
    uniforms:{lightTint:{value:new Color(color)}},
    vertexShader:`
      varying vec2 local;
      void main(){
        local=uv*2.-1.;
        gl_Position=projectionMatrix * modelViewMatrix * instanceMatrix * vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec2 local;
      uniform vec3 lightTint;
      void main(){
        float d=dot(local,local);
        float haze=.165*exp(-d*4.4)+.19*exp(-d*40.);
        gl_FragColor=vec4(lightTint,haze*(1.-smoothstep(.61,1.,d)));
      }`,
  });
}

function assemble(world:World) {
  const material=agedBronze(world);
  const {form,glass,pace}=sanctuaries[world];
  const footing=new InstancedMesh(fittingGeometry(world,material,false),material,8);
  const flame=form==="brazier"?kilnFire():undefined;
  const vessel=flame??new InstancedMesh(fittingGeometry(world,material,true),material,8);
  const beacon=form==="beacon";
  const light=new InstancedMesh(beacon?beaconShafts():new PlaneGeometry(2,2),beacon?beaconGlass(glass):radiance(glass),8);
  const crown=instrumentCrown(world,material);
  const parts=[footing,vessel,light,...(crown?[crown.mesh]:[])];
  for(const mesh of parts){
    mesh.raycast=ignore;
    mesh.frustumCulled=false;
    mesh.castShadow=mesh.receiveShadow=mesh!==light;
    mesh.count=0;
  }
  if(flame)vessel.castShadow=vessel.receiveShadow=false;
  const local=new Object3D(),matrix=new Matrix4(),centre=new Vector3();
  const bank={rows:[] as Bank[],time:0,energy:0};
  function pose(seconds:number,energy:number){
    bank.time=seconds;bank.energy=energy;
    const t=seconds*pace;
    if(flame){
      flame.material.uniforms.time.value=t;
      flame.material.uniforms.draught.value=energy;
    }
    for(const [i,row] of bank.rows.entries()){
      crown?.pose(i,row.base,t,row.phase,energy);
      const p=t+row.phase;
      const wind=(.21+energy*.12)*sin(1.87*t+row.phase)+.069*sin(p*2.81);
      local.scale.setScalar(1);
      switch(form){
        case "bamboo":
          local.position.set(0,28,22);
          local.rotation.set(.13*sin(t)+.28*energy,wind*.43,wind*.31);
          break;
        case "wheel":{
          // One tooth per tick. A plucked wheel banks the extra revolutions
          // so releasing the button never rewinds the train.
          const tick=t*1.43+row.phase, fraction=tick-Math.floor(tick);
          const eased=.5-.5*cos(Math.PI*Math.min(1,fraction*2.6));
          local.position.set(0,26,0);
          local.rotation.set(0,(i%2?1:-1)*(Math.floor(tick)+eased)*Math.PI/12,0);
          break;
        }
        case "cascade":
          local.position.set(0,42,0);
          local.scale.y=1.05+.03*sin(4*p)+.16*energy;
          local.rotation.set(0,.26*p+.11*sin(2*t),0);
          break;
        case "pendant":
          local.position.set(0,57,row.pivot);
          local.rotation.set(-.99+.08*sin(p*1.26),.21*sin(p)-.27,wind);
          break;
        case "beacon":
          local.position.set(0,47,0);
          local.rotation.set(0,t+row.phase+.64*energy,0);
          break;
        case "armillary":
          local.position.set(0,42+sin(p)*3,-8);
          local.rotation.set(.32*sin(p),1.28*t+row.phase,p*.47);
          break;
        case "prism":
          local.position.set(0,43+sin(p)*4+7*energy,-5);
          local.rotation.set(-.51+wind*.32,p*.68,.13*cos(p));
          break;
        case "pearl":
          local.position.set(0,33+sin(p*1.8)*4,-1);
          local.rotation.set(-.36+.14*cos(p),p*.58,wind);
          break;
        case "sun":
          local.position.set(0,38,0);
          local.rotation.set(-.42+.29*sin(p)+.71*energy,0,0);
          break;
        case "honey":
          local.position.set(0,28+1.37*sin(p)+6*energy,0);
          local.rotation.set(.07*sin(p),.12*sin(p)+energy*Math.PI/3,.07*cos(p));
          break;
        case "brazier":
          local.position.set(0,24,0);
          local.rotation.set(0,row.phase,0);
          break;
      }
      local.updateMatrix();
      matrix.multiplyMatrices(row.base,local.matrix);
      vessel.setMatrixAt(i,matrix);
      if(beacon){
        light.material.uniforms.signal.value=energy;
        light.setMatrixAt(i,matrix);
        continue;
      }
      centre.set(0,form==="pendant"?-38:0,0).applyMatrix4(matrix);
      local.position.copy(centre);
      // The luminous haze sits ahead of the glass, along the viewing axis.
      local.position.y+=24*row.scale;
      local.position.z+=12*row.scale;
      const spread=form==="honey"?63:form==="sun"?78:93;
      local.scale.setScalar(row.scale*(spread+15*sin(2.1*p)+23*energy));
      local.rotation.set(-1.1,0,0);
      local.updateMatrix();
      light.setMatrixAt(i,local.matrix);
    }
    light.instanceMatrix.needsUpdate=vessel.instanceMatrix.needsUpdate=true;
  }
  function arrange(rows:Bank[]){
    bank.rows=rows;
    for(const part of parts)part.count=rows.length;
    if(crown)crown.mesh.count=rows.length*crown.count;
    rows.forEach((row,i)=>{
      matrix.makeRotationY(row.pivot>0?Math.PI:0);
      footing.setMatrixAt(i,matrix.premultiply(row.base));
    });
    footing.instanceMatrix.needsUpdate=true;
    pose(bank.time,bank.energy);
  }
  function dispose(){
    for(const part of parts){part.geometry.dispose();part.dispose();}
    flame?.material.dispose();light.material.dispose();material.dispose();
  }
  return {parts,arrange,pose,dispose,bank};
}

export function SanctuaryBanks(props:Props) {
  const {size,layout,world,enabled,perspective,relic}=props;
  const canvas=useThree(s=>s.gl.domElement);
  const owner=canvas.ownerDocument.defaultView!;
  const media=useReducedMotionQuery(owner);
  const rig=useMemo(()=>assemble(world),[world]);
  const rows=useMemo(()=>locations({size,layout,world,perspective,relic,enabled}),[size,layout,world,perspective,relic,enabled]);
  const reserved=useMemo(()=>{
    const zones=rows.map(({bounds:[x,y,r]})=>({x:x-r,y:y-r,width:2*r,height:2*r}));
    if(relic)zones.push({x:relic.x-relic.radius,y:relic.y-1.2*relic.radius,width:2*relic.radius,height:2.3*relic.radius});
    const bank=livingPlacement(layout,size,perspective,bothBanks(world));
    if(bank)zones.push({x:bank.x-bank.unit*53,y:bank.y-bank.extent,width:106*bank.unit,height:bank.extent*2});
    if(bank && bothBanks(world))zones.push({x:size.width-bank.x-bank.unit*53,y:bank.y-bank.extent,width:106*bank.unit,height:bank.extent*2});
    return zones;
  },[rows,relic,layout,size,perspective,world]);
  useLayoutEffect(()=>()=>rig.dispose(),[rig]);
  useLayoutEffect(()=>{
    rig.arrange(rows);
    canvas.dataset.fittings=JSON.stringify(rows.map(row=>row.bounds));
    return ()=>{delete canvas.dataset.fittings;};
  },[rig,rows,canvas]);
  // Most maps already sample idle motion through their relic. Share those
  // draws. Only take its place on the shared clock when it cannot be placed.
  const visit=useIdleVisit("+"+world,enabled&&!relic&&rows.length>0,2900,"edge");
  useFrame((_,delta)=>{
    if(!rows.length)return;
    const moving=enabled&&!media.matches&&!owner.document.hidden;
    if(!moving){
      if(rig.bank.time)rig.pose(0,0);
      return;
    }
    const drift=visit(false);
    const active=canvas.dataset.relicActive;
    const dt=Math.min(delta,.096);
    const beat=active ? .7+.3*cos(rig.bank.time*3) : drift ? .2*sin(Math.PI*drift.t) : 0;
    const energy=rig.bank.energy+(beat-rig.bank.energy)*(1-Math.exp(-dt*6));
    rig.pose(rig.bank.time+dt*(world==="clock"?1+energy*3:world==="voyage"?1+1.45*energy:1),energy);
  });
  return <group name="Sanctuary lights" dispose={null}>
    {world==="eclipse" && <OrbitRocks {...props} reserved={reserved}/>}
    {rig.parts.map((mesh,i)=><primitive key={i} object={mesh}/>)}
  </group>;
}
