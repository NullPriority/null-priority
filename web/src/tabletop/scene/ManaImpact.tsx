import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { Color, DoubleSide, Object3D, type Group, type InstancedMesh, type ShaderMaterial } from "three";
import { flameProgram } from "./ImpactFire";
import { mistProgram } from "./ImpactMist";
import { arrivalLifetime, arrivalContact, splashProgress } from "../motion/planPermanentArrivals";
import type { ActiveArrival } from "../motion/usePermanentArrivals";
import { cedarChip, growIvy, growthProgram } from "./ImpactGrowth";
import { clamp, ease, hash } from "./atlas/motionMath";

// Fold each quadrant into a local pair of edges. Two unequal jets can
// escape the same corner, with their own current, reach and falloff. The
// print occludes this entire plane, including on a tapped permanent.
export const impactProgram = {
 vertexShader:`
 varying vec2 v;
 void main(){v=(uv-.5)*vec2(3.8,2.9);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
 fragmentShader:`
 varying vec2 v;
 uniform float time,seed,n,royal,finish,pressure;
 uniform float mana[5];
 float hash(vec2 p){
   vec3 z=fract(p.xyx*.1031);z+=dot(z,z.yzx+33.33);return fract((z.x+z.y)*z.z);
 }
 float noise(vec2 p){
   vec2 f=fract(p);f=f*f*(3.-2.*f);vec2 a=floor(p);
   return mix(mix(hash(a),hash(a+vec2(1.,0.)),f.x),mix(hash(a+vec2(0.,1.)),hash(a+1.),f.x),f.y);
 }
 float stroke(float d,float w,float aa){
   // Flat fragments can have zero derivatives. Keep smoothstep edges distinct.
   float feather=max(aa,.0001);
   return 1.-smoothstep(max(w-feather,0.),w+feather,abs(d));
 }
 float soft(float d,float w){return exp(-abs(d)/w);}
 void main(){
   vec2 p=v*vec2(1.,1.38);
   vec2 q=abs(p)-vec2(.5,.69);
   float edge=max(q.x,q.y);
   float aa=max(max(fwidth(p.x),fwidth(p.y)),.0012);
   if(edge<-.04||edge>1.34)discard;
   float t=time;
   float f=1.-pow(1.-t,4.5);
   float key=hash(sign(p)+seed);
   vec2 flow=p+seed*5.;
   float eddy=noise(flow*3.3+vec2(.76,-.51)*t);
   float grain=noise(flow*12.+eddy*1.4);
   float fine=noise(flow*43.+grain);
   float grit=(grain-.5)*.075+(fine-.5)*.027;
   // Long horizontal streamers, shorter vertical spurs. Break the symmetry
   // with a prevailing crosswind and staggered, seeded pressure on each side.
   float turn=(.11+.32*key)*q.x+.075*(eddy-.5);
   float lane=q.y+.105-turn+.027*sin(11.*q.x-5.*t+key*7.);
   float spur=q.x+.088-.26*q.y+.12*(eddy-.5);
   float drive=.84+.26*pressure;
   float speed=(.22+.80*f)*drive*(1.-.52*t);
   float reach=(.68+.43*key)*speed;
   float sweep=1.-smoothstep(reach*.54,reach,q.x+grit);
   float crosswind=1.-smoothstep(.31*reach,.66*reach,q.y+grit);
   float jet=soft(lane+grit,.105+.044*eddy)*sweep*smoothstep(-.28,.04,q.x);
   float spout=soft(spur+grit,.106)*crosswind*smoothstep(-.22,.02,q.y);
   float wet=max(jet,spout);
   float light=soft(edge,.068)*(.45+.54*eddy);
   float front=1.-smoothstep(.04+.55*f,.18+.69*f,edge-.38*wet+grit);
   float lip=lane+.041*sin(16.*q.x-t*9.+key*5.)+.36*grit;
   float line=stroke(lip,.009,aa)*sweep*smoothstep(-.21,.03,q.x);
   float crack=stroke(spur+grit,.007,aa)*crosswind*smoothstep(-.15,.02,q.y);
   float core=max(line,crack);
   vec3 radiance=vec3(0.);
   float area=0.,sum=0.;
   for(int i=0;i<5;i++){
     if(float(i)>=n)break;
     float id=mana[i];
     // Blend mixed costs with a shallow diagonal wash across the print.
     float phase=(p.x-.47*p.y)*1.72+seed*6.28318+.78*(eddy-.5)+t*.68;
     float weight=n<1.5?1.:exp((cos(phase-float(i)*6.2831853/max(1.,n))-1.)*(1.4+.58*n));
     float a=0.;vec3 c=vec3(0.);
     if(finish==1.){
       // Facets erupt along the shear plane under the long edges.
       float cuts=(p.y-.14*p.x)*7.8+seed;
       float shard=floor(cuts);
       float jitter=hash(vec2(shard,seed));
       float height=edge/((.16+.55*jitter)*speed);
       float face=fract(cuts)-.5+edge*(jitter-.5)*.54;
       float cut=max(abs(face)*1.84+.18*height-.79,height-1.+.55*abs(face));
       float footprint=max(.008,.6*fwidth(cut));
       float glass=1.-smoothstep(-footprint,footprint,cut);
       float sparkle=pow(.5+.5*cos(shard*2.3-t*9.),4.);
       float ridge=stroke(cut,.023,footprint)+stroke(face,.018,.55*fwidth(face))*.64;
       vec3 deep=mix(vec3(.009,.067,.25),vec3(.056,.5,.72),smoothstep(.07,.74,height));
       vec3 pale=mix(vec3(.14,.65,.94),vec3(.76,.98,1.),sparkle);
       c=mix(deep,pale,.75*step(0.,face)+.23*smoothstep(.68,.93,height));
       c+=vec3(.69,.92,1.)*(ridge+.53*soft(height-.84,.059)*sparkle);
       a=(glass*.87+soft(cut,.19)*.23)*smoothstep(-.07,.38,wet+.28*light)+light*.37;
     }else if(finish==2.){
       vec2 rock=(p-sign(p)*vec2(.12,.055)*f)*5.7+vec2(eddy-.52,grain-.49)*.58;
       vec2 base=floor(rock);
       float nearest=4.,second=4.,tone=0.;
       for(int k=0;k<9;k++){
         vec2 cell=base+vec2(float(k-3*(k/3))-1.,float(k/3)-1.);
         float m=hash(cell);
         vec2 delta=cell+.13+.74*vec2(m,hash(cell+4.71))-rock;
         float d=dot(delta,delta);
         second=min(second,max(nearest,d));
         if(d<nearest){ nearest=d; tone=m; }
       }
       float gap=second-nearest;
       float crack=stroke(gap,.026,.32*fwidth(gap));
       float heat=soft(gap,.139)*(.82+.36*grain)*(1.-.61*t);
       float rim=.24+.38*tone+.15*eddy-edge-.2*t;
       float slab=1.-smoothstep(.24,.53,nearest);
       c=vec3(.17,.065,.025)*(.31+.88*tone+.26*fine)*slab;
       c+=vec3(1.4,.19,.009)*heat+vec3(1.,.88,.22)*crack;
       a=(.88*slab+.6*heat+.57*crack)*smoothstep(-.065,.08,rim)+.29*light;
     }else if(id==3.){
       // Cinder: forked tongues, hottest where the gas escapes the slab.
       float split=sin(24.*lane+3.1*sin(6.*q.x-10.*t)+1.8*grain+2.1*eddy);
       float heat=wet*(.85+.31*split)+light*(.7+.4*grain)+grit;
       float flame=smoothstep(.16,.83,heat);
       c=mix(vec3(.56,.012,.001),vec3(1.46,.25,.009),flame);
       c+=vec3(1.,.75,.18)*smoothstep(.56,1.04,heat)+vec3(1.,.26,.04)*core;
       a=.82*smoothstep(.055,.38,heat)+.53*core;
     }else if(id==1.){
       // A breaking wave. Fine foam traces the crest while it rolls back.
       float curl=lip+.095*sin(8.*q.x-5.*t+seed*9.);
       float crest=soft(curl,.11)*sweep*smoothstep(-.23,.12,q.x);
       float foam=stroke(curl,.009,aa)*sweep*smoothstep(-.25,.0,q.x);
       float caustic=stroke(curl+.076+.037*grain,.005,aa)*crest;
       float glass=.47+.32*sin(32.*curl+8.*t)+.14*cos(grain*8.+t*7.);
       c=mix(vec3(.002,.041,.29),vec3(.015,.47,.83),glass);
       c+=vec3(.08,.36,.59)*crest+vec3(.88,.96,1.)*(foam+caustic+core*.72);
       a=light*.86+crest*.57+wet+foam+caustic+core;
     }else if(id==4.){
       float pad=edge-.08-.28*(eddy-.38)-.21*(grain-.47)-.073*(fine-.5)-.39*wet;
       float crown=.55*grain+.45*fine;
       c=mix(vec3(.002,.034,.012),vec3(.055,.226,.027),smoothstep(.26,.71,crown));
       c+=vec3(.39,.54,.023)*smoothstep(.49,.8,crown)+vec3(.2,.39,.03)*soft(pad,.029)*.43;
       a=1.-smoothstep(.016,.105,pad)+.25*light;
     }else if(id==2.){
       // A viscous, irregular pool with soft reflections and receding
       // ripples. Black mana has a luminous crest rather than lightning.
       vec2 rim=max(q,vec2(0.));
       float radial=length(p*vec2(.93,.71))-.57;
       float theta=atan(p.y,p.x);
       float swirl=.047*sin(theta*5.+seed*9.-3.6*t)+.031*cos(theta*9.+t*2.4);
       float shore=mix(length(rim)+min(edge,0.),radial,.69)+.19*(eddy-.5)+.093*(grain-.5)+swirl;
       float ooze=(.14+.47*f)*drive*(.89+.36*eddy)*(1.-.45*t);
       float basin=1.-smoothstep(ooze-.084,ooze+.034,shore);
       float pulse=1.-smoothstep(.025,.235,t);
       float swell=stroke(shore-ooze*.88,.014,aa+.009);
       float ripple=pow(.5+.5*cos(shore*39.-t*17.+eddy*3.1),6.);
       float sheen=smoothstep(.37,.89,grain*.45+eddy*.55+.091*sin(flow.y*27.-t*4.8));
       float glint=smoothstep(.72,.97,fine)*sheen;
       c=mix(vec3(.0007,.0003,.0018),vec3(.021,.004,.028),grain);
       c+=vec3(.008,.049,.034)*sheen;
       c+=vec3(.34,.046,.68)*(ripple*.56*(.12+.88*sheen)+swell*(.30+.68*sheen));
       c+=vec3(.66,.16,1.07)*soft(edge,.061)*(.38+1.42*pulse);
       c+=vec3(.41,.99,.78)*glint*(.75+.66*pulse);
       a=basin*(.95+.16*sheen)+swell*.43;
     }else if(id==0.){
       float shaft=soft(lane,.056)*sweep*smoothstep(-.34,.0,q.x);
       float plume=stroke(lane+.096,.006,aa)*sweep*smoothstep(-.2,.04,q.x);
       c=mix(vec3(1.,.36,.052),vec3(1.,1.,.85),clamp(shaft+light+core+plume,0.,1.));
       a=wet*.97+shaft+light*.81+plume+core;
     }else{
       // Interlocking steel racks slide apart, catching a brass glint.
       float rack=(p.x+.61*p.y)*8.5-.84*f;
       float notch=abs(fract(rack)-.5);
       float tooth=max(notch-.34,edge-(.18+.51*hash(vec2(floor(rack),seed)))*speed);
       float metal=(1.-smoothstep(-.025,.025,tooth))*smoothstep(.12,.49,wet+light*.42);
       float gilt=stroke(tooth,.043,.66*fwidth(tooth))*metal;
       float shine=.5+.5*cos(p.y*11.+q.x*7.+t*9.);
       c=mix(vec3(.019,.057,.121),vec3(.21,.43,.54),shine*metal);
       c+=vec3(.28,.7,1.)*(core+light*.57)+vec3(1.2,.51,.078)*(gilt+.41*metal*shine);
       a=.87*metal+.69*light+.77*wet+core;
     }
     float density=clamp(a,0.,1.);
     radiance+=c*weight*density;
     area+=weight*density;
     sum+=weight;
   }
   vec3 col=radiance/max(.001,area);
   float alpha=front*min(1.,area/max(.001,sum)*(n>1.?1.22:1.));
   if(royal>.5){
     float gold=(core+.67*wet+light)*(1.-smoothstep(.12,.6,t));
     col=mix(col,vec3(1.,.64,.16),min(1.,gold));alpha=max(alpha,gold);
   }
   alpha*=smoothstep(-.036,.009,edge)*(1.-smoothstep(.36,1.,t));
   gl_FragColor=vec4(col,alpha);
   #include <colorspace_fragment>
 }`,
};
const hues={R:["#ff5023","#ffb11a","#ffef87"],U:["#5cbfff","#c2ffff","#398bf4"],
 G:["#b4d641","#f3f790","#89dd3e"],B:["#bd89ff","#f1ccff","#953efa"],
 W:["#fffbd9","#efb443","#fffef7"],C:["#99d2ff","#e2fcff","#819bad"]};

export function ManaImpact({cue,width,depth,ageRef}:{cue:ActiveArrival;width:number;depth:number;ageRef:{current:number}}){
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
 const green=mana.includes("G");
 const flames=useRef<ShaderMaterial>(null),mist=useRef<ShaderMaterial>(null);
 const fire=mana.includes("R")&&cue.style!=="shatter"&&cue.style!=="frost";
 const swamp=mana.includes("B")&&cue.style!=="shatter"&&cue.style!=="frost";
 const plumes=useMemo(()=>({
   width:{value:width},depth:{value:depth},seed:{value:hash(seed)},time:{value:0},
   amount:{value:mana.length===1?1:.56}
 }),[width,depth,seed,mana.length]);
 const growth=useMemo(()=>green?{
   chips:cedarChip(),ivy:growIvy(seed,depth/width,mana.length>1),uniforms:{time:{value:0}}
 }:undefined,[green,seed,width,depth,mana.length]);
 useEffect(()=>()=>{growth?.ivy.dispose();growth?.chips.dispose();},[growth]);
 const stems=useRef<ShaderMaterial>(null);
 const timber=useRef<InstancedMesh>(null);
 const logs=mana.length>1?7:15;
 const count=commander?68:green&&mana.length===1?20:42;
 const cache=useMemo(()=>({temp:new Object3D(),color:new Color(),uniforms:{
   mana:{value:Array.from({length:5},(_,i)=>"WUBRGC".indexOf(mana[i]??"C"))},
   n:{value:cue.style==="frost"||cue.style==="shatter"?1:mana.length},
   finish:{value:cue.style==="frost"?1:cue.style==="shatter"?2:0},
   pressure:{value:power},royal:{value:Number(commander)},time:{value:0},seed:{value:hash(seed)}
 }}),[mana,seed,commander,power,cue.style]);
 useLayoutEffect(()=>{
   const c=gl.domElement;
   return ()=>{if(c.dataset.impactRef===cue.ref){delete c.dataset.impactRef;delete c.dataset.impactMana;}};
 },[gl,cue.ref]);
 useFrame(()=>{
   const group=root.current,batch=mesh.current;
   if(!group||!batch||!floor.current)return;
   const age=ageRef.current-arrivalContact;
   const t=splashProgress(age,arrivalLifetime(cue));
   group.visible=t>=0&&t<1;
   if(!group.visible)return;
   const c=gl.domElement;
   if(c.dataset.impactRef!==cue.ref){
     c.dataset.impactRef=cue.ref;c.dataset.impactMana=mana.join("");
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
     const sx=i&1?1:-1,sz=i&2?1:-1;
     const slope=hash(seed+i*41);
     const vertical=i%5===1;
     const u=clamp((t-k*.036)/(.38+.41*j));
     const arc=4*u*(1-u),d=1-(1-u)**2;
     const soot=tone==="B"&&i%3===2;
     const scale=width*(.0058+.009*k)*(1-ease((u-.57)/.43))*ease(u/.085);
     const cast=(.31+j*.72)*d*(commander?1.32:.88+.19*power);
     const x=vertical?.33+slope*.15+cast*(.11+.41*k):.47+cast;
     const z=vertical?.49+cast*.57:.29+slope*.18+cast*(.26*k+.063);
     const lift=width*arc*(.09+.54*(1-j)*k);
     temp.position.set(sx*x*width,1.5+lift,sz*z*depth);
     if(tone==="R")temp.position.y+=width*u*.44;
     if(tone==="G")temp.position.y*=.39;
     if(tone==="B"){
       // Round black droplets make a short splash and fall back into the pool.
       temp.position.x=sx*width*(.49+cast*.46);
       temp.position.y=width*(.11+.24*j)*arc;
       temp.position.z=sz*depth*(.22+.22*slope+.13*u);
     }
     const spark=tone==="R"||tone==="W";
     temp.rotation.set(j+u*2,-Math.atan2(vertical?sz:sz*.39,sx),spark?Math.atan2((1-2*u)*k,1):k+.37*arc,"YXZ");
     temp.scale.set(scale*(spark?2.6+j*3.3:1.5+j),scale*(tone==="U"||soot?1.81:.97),scale*.84);
     if(tone==="B")temp.scale.setScalar(scale*(1.01+.48*j));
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
   {growth&&<>
     <mesh geometry={growth.ivy} raycast={()=>undefined} frustumCulled={false} scale={[width,1,width]} position={[0,.28,0]} renderOrder={3}>
       <shaderMaterial ref={stems} {...growthProgram} uniforms={growth.uniforms} side={DoubleSide} transparent depthWrite={false} toneMapped={false} forceSinglePass/>
     </mesh>
     <instancedMesh ref={timber} args={[growth.chips,undefined,logs*2]} raycast={()=>undefined} frustumCulled={false}>
       <meshStandardMaterial vertexColors roughness={.66} side={DoubleSide} flatShading/>
     </instancedMesh>
   </>}
   <instancedMesh ref={mesh} args={[undefined,undefined,count]} frustumCulled={false} raycast={()=>undefined}>
      <octahedronGeometry args={[1,0]}/>
      <meshBasicMaterial toneMapped={false}/>
   </instancedMesh>
 </group>;
}
