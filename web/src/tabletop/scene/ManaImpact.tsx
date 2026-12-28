import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { Color, DoubleSide, Object3D, type Group, type InstancedMesh, type ShaderMaterial } from "three";
import { flameProgram } from "./ImpactFire";
import { mistProgram } from "./ImpactMist";
import { arrivalLifetime, arrivalContact, splashProgress } from "../motion/planPermanentArrivals";
import type { ActiveArrival } from "../motion/usePermanentArrivals";
import { surfaceWave } from "./entry/pressure";
import { pressureShader } from "./entry/pressureShader";
import { blendUniforms } from "./entry/recipes";
import { impactField } from "./entry/impactField";
import { buildEntry, manaSignature } from "./entry/aspects";
import { cedarChip, growthProgram } from "./ImpactGrowth";
import { clamp, ease, hash } from "./atlas/motionMath";

// The print masks the middle. On impact the bright contact breaks into
// uneven pools whose positions and colors come from the actual geometry.
export const impactProgram = {
 vertexShader:`
 varying vec2 v;
 void main(){v=(uv-.5)*vec2(3.8,2.9);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
 fragmentShader:`
 varying vec2 v;
 uniform float time,seed,royal,pressure,element;
 uniform vec2 room;
 uniform vec4 lobes[8];
 uniform vec3 tones[8];
 float hash(vec2 p){
   vec3 z=fract(p.xyx*.1031);z+=dot(z,z.yzx+33.33);return fract((z.x+z.y)*z.z);
 }
 float noise(vec2 p){
   vec2 f=fract(p);f=f*f*(3.-2.*f);vec2 a=floor(p);
   return mix(mix(hash(a),hash(a+vec2(1.,0.)),f.x),mix(hash(a+vec2(0.,1.)),hash(a+1.),f.x),f.y);
 }
 float sq(float x){return x*x;}
 void main(){
   vec2 p=v*vec2(1.,1.38);
   vec2 q=abs(p)-vec2(.5,.69);
   float edge=max(q.x,q.y);
   if(edge<-.035||edge>1.14)discard;
   float t=time;
   float reach=1.-pow(1.-t,5.);
   vec2 flow=p+seed*5.;
   float a=noise(flow*2.46+vec2(-.92,.69)*t);
   float b=noise(flow*6.5+vec2(.71*a,1.38*t));
   float c=noise(flow*19.+.82*b);
   float foam=noise(flow*41.+.71*c);
   float warp=.23*(a-.5)+.116*(b-.5)+.065*(c-.5);
   float drift=.58*a+.63*b+.42*c;
   float pocket=smoothstep(.57,.94,drift);
   float fade=1.-smoothstep(.27,1.,t);
   float shock=exp(-6.7*t);
   // A neighbor may be a card or a zone pile. Stop at the near edge
   // of its print without hard clipping any of the free-side contours.
   float clearance=mix(room.x,room.y,step(0.,p.x));
   float margin=1.-smoothstep(.48+.03*clearance,.525+.62*clearance,abs(p.x));
   float mask=smoothstep(-.033,.02,edge)*margin*fade*(1.-smoothstep(.77,1.11,edge));
   float pressureFront=(.08+reach*(.29+.21*pressure))*(.70+.33*b);
   float d=edge+warp;
   float wake=exp(-sq((d-pressureFront)*9.6))*(1.-smoothstep(.09,.44,t));
   vec3 col=vec3(.0);
   float alpha=0.;
   if(element==3.){
     // Flame roots follow a moving updraft. The actual tongues above
     // them are separate, camera-facing surfaces.
     float draft=noise(vec2(flow.x*5.3+a,flow.y*3.4+t*2.8));
     float flare=smoothstep(.48,.88,draft*.60+c*.26+b*.4);
     float fire=1.-smoothstep(.01,pressureFront*(.25+.83*flare),edge+warp*.74);
     float coals=clamp(fire*1.14+.49*draft-.39,0.,1.);
     col=mix(vec3(.27,.007,.0003),vec3(1.51,.19,.004),coals);
     col+=vec3(1.,.72,.18)*pow(coals,5.)+vec3(1.,.16,.018)*wake*.51;
     alpha=(.27+.67*flare)*fire+.26*wake*pocket;
   } else if(element==2.){
     // Asymmetric inlets in blue-black water. Preserve open stretches
     // of the tabletop instead of drawing an outline around the card.
     float theta=atan(p.y,p.x);
     float current=sin(theta*3.+seed*7.+t*1.1)+.51*sin(theta*7.-3.9*t);
     float inlet=sin(theta*2.0+seed*4.+t*2.6);
     float pool=smoothstep(-.4,.51,current+.7*a+.37*inlet);
     float tide=.16+.57*reach*(.66+.48*b+.18*pool);
     float shore=mix(d,length(p*vec2(.92,.74))-.55,.72)+.09*inlet+.066*sin(p.x*9.-p.y*4.+t*4.);
     float water=(1.-smoothstep(tide-.23,tide+.097,shore))*(.09+.88*pool);
     float reflection=smoothstep(.55,.92,b+.14*c+.07*sin(flow.y*31.-5.*t));
     float ripple=pow(.5+.5*cos(d*34.-t*15.+a*4.7),5.);
     col=mix(vec3(.001,.001,.003),vec3(.008,.038,.036),reflection);
     col+=vec3(.14,.021,.24)*ripple*reflection*pool;
     float oil=exp(-sq((shore-tide+.15)*9.))*smoothstep(.55,.91,c*.53+a*.54-.11*b);
     col+=vec3(.015,.044,.036)*oil;
     col+=vec3(.47,.07,.96)*exp(-abs(edge)*16.)*pocket*(.6+shock*2.);
     col+=vec3(.053,.39,.28)*smoothstep(.81,.98,foam)*reflection*.63;
     alpha=water*(1.18-.36*t)+.19*wake*pool*reflection;
   } else {
     float area=0.;
     vec3 chroma=vec3(0.);
     for(int i=0;i<8;i++) {
       vec4 l=lobes[i];
       vec2 pos=l.xy*(1.+reach*l.z*.90);
       vec2 dist=(v-pos)+vec2(a-.5,b-.5)*.106;
       float spread=max(.025,l.z*(.38+.68*reach)*(.67+.35*pressure));
       float intensity=l.w*exp(-dot(dist,dist)/(spread*spread));
       area+=intensity;
       chroma+=intensity*tones[i];
     }
     vec3 pigment=chroma/max(.001,area);
     float body=1.-smoothstep(.024,.65*pressureFront,d);
     float liquid=.5+.5*cos(d*26.+a*8.-14.*t);
     float shine=element==1.?liquid*liquid*(.19+.8*c):.06;
     float gleam=(.31+shine)*smoothstep(.17,.74,area)*pocket;
     col=pigment*(.19+.41*area+shine)+vec3(.09,.12,.19)*gleam;
     col+=mix(pigment,vec3(1.),.4)*exp(-abs(d)*17.)*shock;
     alpha=(.44+.46*b)*min(1.,area)*(.6*body+.37*gleam+.31*pocket);
     alpha+=wake*(.08+.32*pocket)*smoothstep(.03,.8,area);
     if(element==1.)alpha*=.87;
     if(element==4.)alpha*=.54;
   }
   // One short impulse at first contact. It scales with impact weight
   // and dissipates before the colored material finishes its motion.
   float flash=exp(-abs(edge-.068*reach)*13.)*shock*(.34+.74*pocket)*pressure;
   col+=mix(vec3(1.08,.85,.57),vec3(1.,.53,.06),royal)*flash;
   alpha=clamp(alpha+flash,0.,1.)*mask;
   gl_FragColor=vec4(col,alpha);
   #include <colorspace_fragment>
 }`,
};

const hues={R:["#ff5023","#ffb11a","#ffef87"],U:["#5cbfff","#c2ffff","#398bf4"],
 G:["#b4d641","#f3f790","#89dd3e"],B:["#bd89ff","#f1ccff","#953efa"],
 W:["#fffbd9","#efb443","#fffef7"],C:["#99d2ff","#e2fcff","#819bad"]};

export function ManaImpact({cue,width,depth,ageRef,room}:{room:readonly [number,number];cue:ActiveArrival;width:number;depth:number;ageRef:{current:number}}){
 const root=useRef<Group>(null),mesh=useRef<InstancedMesh>(null),floor=useRef<ShaderMaterial>(null);
 const {gl,invalidate,scene,camera}=useThree();
 // Discover the exact driver programs and attributes with the *actual*
 // geometry while the print is still airborne. A proxy plane can have
 // different colour attributes, lighting defines and sidedness.
 useLayoutEffect(()=>{
   const group=root.current, batch=mesh.current;
   if(!group || !batch || gl.getContext().isContextLost())return;
   if(!batch.instanceColor)batch.setColorAt(0,new Color());
   if(gl.domElement.dataset.motionPrograms==="ready" || !gl.extensions.has("KHR_parallel_shader_compile"))return;
   let disposed=false;
   void gl.compileAsync(group,camera,scene).then(()=>{
     if(disposed || gl.getContext().isContextLost())return;
     group.traverse(node=>{
       if(!("material" in node) || !node.material || typeof node.material!=="object")return;
       const entry=gl.properties.get(node.material) as {currentProgram?:{getUniforms?:()=>unknown;getAttributes?:()=>unknown}};
       entry.currentProgram?.getUniforms?.();
       entry.currentProgram?.getAttributes?.();
     });
   }).catch(()=>{ /* Let the renderer initialize the material on demand. */ });
   return ()=>{disposed=true;};
 },[gl,camera,scene]);
 const {mana,commander,power}=cue.landing!;
 const seed=cue.seed%347;
 const lit=useRef(false);
 const signature = manaSignature(mana);
 const natural = !["shatter","frost","dawn","dusk"].includes(cue.style);
 const motif = natural ? signature : cue.style;
 const mass=commander?1:Math.min(1,Math.max(0,cue.landing!.value/10));
 const green = natural && signature === "G";
 const [left,right] = room;
 const crowded = Math.min(left,right) < .99;
 const multiple = signature.length > 1;
 const flames=useRef<ShaderMaterial>(null),mist=useRef<ShaderMaterial>(null);
 const fire=natural && signature==="R";
 const swamp=natural && signature==="B";
 const plumes=useMemo(()=>({
   width:{value:width},depth:{value:depth},seed:{value:hash(seed)},time:{value:0},
   amount:{value:crowded?.76:.92}, mirror:{value:left>right?-1:1},room:{value:[left,right]}
 }),[width,depth,seed,crowded,left,right]);
 const growth=useMemo(()=>{
   const gesture=buildEntry(motif,hash(seed),depth/width);
   const field=impactField(gesture,depth/width,left,right);
   const fluid=!!gesture;
   const surface=fluid ? surfaceWave(gesture,motif,depth/width,hash(seed)) : gesture;
   if (surface !== gesture) gesture?.dispose();
   return { surface, field, fluid, chips:green?cedarChip():undefined, uniforms:{
     ...(fluid ? blendUniforms(motif) : {}),
     time:{value:0}, seed:{value:hash(seed)}, aspect:{value:depth/width},
     pressure:{value:power}, space:{value:[left,right]}, mirror:{value:field.mirror},
     mass:{value:mass}, steel:{value:Number(motif==="C")}
   }};
 },[motif,seed,width,depth,green,power,left,right,mass,natural,multiple]);
 useEffect(()=>()=>{growth.surface?.dispose();growth.chips?.dispose();},[growth]);
 const stems=useRef<ShaderMaterial>(null);
 const timber=useRef<InstancedMesh>(null);
 const logs=crowded?4:7;
 const count=Math.round((multiple?9:green?8:14)*(1+mass*1.43)*(left+right<1?.60:1));
 const cache=useMemo(()=>({temp:new Object3D(),color:new Color(),uniforms:{
   element:{value:motif.length===1?"WUBRGC".indexOf(motif):-1},
   lobes:{value:growth.field.lobes}, tones:{value:growth.field.tones},room:{value:[left,right]},
   pressure:{value:power},royal:{value:Number(commander)},time:{value:0},seed:{value:hash(seed)}
 }}),[motif,seed,commander,power,growth,left,right]);
 useLayoutEffect(()=>{
   const c=gl.domElement;
   return ()=>{if(c.dataset.impactRef===cue.ref){delete c.dataset.impactRef;delete c.dataset.impactMana;delete c.dataset.impactForm;}lit.current=false;};
 },[gl,cue.ref]);
 useFrame(()=>{
   const group=root.current,batch=mesh.current;
   if(!group||!batch||!floor.current)return;
   const age=ageRef.current-arrivalContact;
   const t=splashProgress(age,arrivalLifetime(cue));
   group.visible=t>=0&&t<1;
   if(!group.visible)return;
   const c=gl.domElement;
   if(!lit.current){
     lit.current=true;
     c.dataset.impactRef=cue.ref;c.dataset.impactMana=mana.join("");
     c.dataset.impactForm=motif;
   }
   floor.current.uniforms.time.value=t;
   if(flames.current)flames.current.uniforms.time.value=t;
   if(mist.current)mist.current.uniforms.time.value=t;
   const {temp,color}=cache;
   const wood=timber.current;
   if(stems.current)stems.current.uniforms.time.value=t;
   if(wood){
     let used=0;
     for(let i=0;i<logs;i++){
       const j=hash(i+seed+12),k=hash(i*41+seed);
       const x=i&1?1:-1,z=i&2?1:-1;
       const u=clamp((t-k*.047)/(.25+.16*k));
       const bounce=clamp((t-k*.047-(.25+.16*k))/.155);
       const split=ease((u-.13)/.35);
       const distance=width*(.48+(.26+j*.47)*(u+.14*bounce));
       const lift=width*((.12+.41*k)*4*u*(1-u)+.17*bounce*(1-bounce));
       const size=width*(.039+.041*j)*ease(u/.12)*(1-ease((t-.47-.08*k)/.22));
       if(size<.01)continue;
       for(const side of [-1,1]){
         const drift=width*side*split*(.04+.059*k)*u;
         temp.position.set(x*distance-z*drift,2.4+lift*(1+.13*split*side),z*(depth*(.3+.18*k)+width*.16*u)+x*drift);
         temp.rotation.set(j+(u+bounce*.18)*5.6*side,-x*z*.31+side*split*.9,u*5.8+side*split*k);
         temp.scale.setScalar(size*(side<0?.71:1));
         temp.updateMatrix();
         wood.setMatrixAt(used++,temp.matrix);
       }
     }
     wood.count=used;wood.visible=!!used;wood.instanceMatrix.needsUpdate=true;
   }
   for(let i=0;i<count;i++){
     const tone=mana[i%mana.length],j=hash(i+seed),k=hash(i*17+seed);
     // Chips leave in four oblique sprays. Faster fragments skim the
     // tabletop and slower ones tumble over the bright front.
     const phi=6.2831853*hash(i*73+seed*3);
     const sx=Math.cos(phi)<0?-1:1,sz=Math.sin(phi)<0?-1:1;
     const slope=hash(seed+i*41);
     const delayed=mass>=.7 && signature==="C" && i%3===1;
     const u=clamp((t-k*.036-(delayed?.22:0))/(.34+.28*j+.12*mass));
     const arc=4*u*(1-u),d=1-(1-u)**2;
     const soot=tone==="B"&&i%3===2;
     const scale=width*(.0058+.009*k)*(1-ease((u-.57)/.43))*ease(u/.085);
     const cast=(.31+j*.72)*d*(commander?1.32:.57+.68*mass);
     const lift=width*arc*(.09+.54*(1-j)*k);
     const angle=phi+.19*Math.sin(u*4.+j*5.);
     const vx=Math.cos(angle),vz=Math.sin(angle);
     const reach=.48/Math.max(Math.abs(vx),Math.abs(vz)) + cast*(.43+.47*slope)*(multiple?.66:1);
     const bend=(vx<0?left:right);
     const px=vx*reach;
     temp.position.set((px-Math.sign(px)*Math.max(0,Math.abs(px)-.49)*(1-bend))*width,1.5+lift,vz*reach*depth);
     if(tone==="R"&&!multiple)temp.position.y+=width*u*.44;
     if(tone==="G")temp.position.y*=.39;
     if(tone==="B"&&!multiple){
       // Round black droplets make a short splash and fall back into the pool.
       temp.position.x=sx*width*(.49+cast*.46);
       temp.position.y=width*(.11+.24*j)*arc;
       temp.position.z=sz*depth*(.22+.22*slope+.13*u);
     }
     const spark=tone==="R"||tone==="W";
     temp.rotation.set(j+u*2,-angle,spark?Math.atan2((1-2*u)*k,1):k+.37*arc,"YXZ");
     temp.scale.set(scale*(spark?2.6+j*3.3:1.5+j),scale*(tone==="U"||soot?1.81:.97),scale*.84);
     if(tone==="B"||tone==="U")temp.scale.setScalar(scale*(1.01+.48*j));
     temp.updateMatrix();
     batch.setMatrixAt(i,temp.matrix);
     const hue=soot?"#1e1027":commander&&i%4===0?"#ffdf78":hues[tone][Math.floor(i/mana.length)%3];
     batch.setColorAt(i,color.set(hue).multiplyScalar(spark?1.45:1));
   }
   batch.instanceMatrix.needsUpdate=true;
   if(batch.instanceColor)batch.instanceColor.needsUpdate=true;
   if(cue.sampleAt===undefined)invalidate();
 });
 return <group ref={root} visible={false}>
   <mesh rotation={[-Math.PI/2,0,0]} raycast={()=>undefined} renderOrder={2}>
     <planeGeometry args={[width*3.8,depth*2.9]}/>
     <shaderMaterial ref={floor} {...impactProgram} uniforms={cache.uniforms} transparent depthWrite={false} toneMapped={false}/>
   </mesh>
   {swamp&&<instancedMesh args={[undefined,undefined,12]} frustumCulled={false} renderOrder={4} raycast={()=>undefined}>
     <planeGeometry args={[1,1]}/>
     <shaderMaterial ref={mist} {...mistProgram} uniforms={plumes} transparent depthWrite={false} toneMapped={false}/>
   </instancedMesh>}
   {fire&&<instancedMesh args={[undefined,undefined,15]} frustumCulled={false} renderOrder={4} raycast={()=>undefined}>
     <planeGeometry args={[1,1]}/>
     <shaderMaterial ref={flames} {...flameProgram} uniforms={plumes} transparent depthWrite={false} toneMapped={false}/>
   </instancedMesh>}
   {growth.surface&&<>
     <mesh geometry={growth.surface} raycast={()=>undefined} frustumCulled={false} scale={[width,width,width]} position={[0,.28,0]} renderOrder={3}>
       <shaderMaterial key={growth.fluid?"flow":"rise"} ref={stems} {...(growth.fluid?pressureShader:growthProgram)} uniforms={growth.uniforms} side={DoubleSide} transparent depthWrite={false} toneMapped={false} forceSinglePass/>
     </mesh>
     {growth.chips&&<instancedMesh ref={timber} args={[growth.chips,undefined,logs*2]} raycast={()=>undefined} frustumCulled={false}>
       <meshStandardMaterial vertexColors roughness={.66} side={DoubleSide} flatShading/>
     </instancedMesh>}
   </>}
   <instancedMesh ref={mesh} args={[undefined,undefined,count]} frustumCulled={false} raycast={()=>undefined}>
      <octahedronGeometry args={[1,0]}/>
      <meshBasicMaterial toneMapped={false}/>
   </instancedMesh>
 </group>;
}
