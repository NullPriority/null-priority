import { Color, Group, Mesh, Vector3, Vector4 } from "three";
import { Sculpt, enamel, gold, shine, sides, tau, type V } from "../characters/sculpt";
import { perspectiveDistance, perspectiveBounds, pitch, placementFace, type BoardLayout, type Size } from "../boardLayout";
import type { FoxTrail } from "./FoxTrail";

const fur="#d65824", copper="#e9752d", rust="#97361f", sable="#281922", pearl="#fff0d1";
const ember=shine("#ffbd46",.94);
const up:V=[0,1,0], down=new Vector3(0,-1,0);
const {sin,cos,PI}=Math;
const clamp=(x:number)=>Math.max(0,Math.min(1,x));
const smooth=(x:number)=>clamp(x)**2*(3-2*clamp(x));
const bump=(x:number,w:number)=>Math.exp(-((x/w)**2));

// Long back, narrow waist, dark stockings. Keep the ivory bib, brush and
// black ear tips as separate silhouettes even in the smallest seat layout.
export function copperFox(){
  const root=new Group();
  root.name="Foxfire • Copper sentinel";
  const enamelCoat=enamel();
  const rig=new Sculpt(root,enamelCoat,"table");
  const protectCards=cardOcclusion(enamelCoat);
  const spine=rig.branch("Spine");
  spine.sweep(fur,[[0,-2,-25,.3],[0,0,-20,8,10],[0,1,-12,9,10],[0,2,-4,8,9],
    [0,0,8,10,13],[0,0,17,10,13],[0,1,23,7,9],[0,2,25,.3]],1,24,up);
  spine.sweep(copper,[[0,7,-22,.01],[0,9,-16,5,1.8],[0,9.7,-5,6,2.1],
    [0,11,7,7,2.5],[0,11.6,14,7,2.2],[0,10,20,.01]],1,14,up);
  spine.sweep(pearl,[[0,-9,-6,.1],[0,-10,5,5,2],[0,-11,15,7,3],[0,-7,22,5,3],[0,-3,24,.1]],1,14,up);
  const neck=spine.branch("Ruff",[0,2,15]);
  neck.sweep(copper,[[0,0,-2,7,8],[0,5,3,10,10],[0,11,8,9,8],[0,13,13,8,6]],1,20,up);
  neck.sweep(pearl,[[0,-14,5,.05],[0,-6,8,7,4.7],[0,4,10,8,5],[0,11,13,8,5],[0,14,13,.01]],1,20);
  for(const s of sides) {
    neck.sweep(pearl,[[3,8,12,4],[8,4,11,4],[10,1,7,3],[11,-4,4,.03]],s);
    neck.sweep(rust,[[4,10,3,4],[7,9,0,3],[9,8,-7,.01]],s);
    neck.sweep(pearl,[[2,6,11,3],[5,-1,11,3.6],[6,-6,8,2.9],[5,-11,4,.02]],s);
    spine.sweep(copper,[[3,8,16,3],[7,5,17,4.7],[9,2,14,3.6],[11,0,8,.01]],s);
    spine.sweep(rust,[[0,7,-20,.05],[5,8,-12,1.5],[6.5,8,-2,1.74],[6,10,5,.05]],s,12,up);
    spine.sweep(gold,[[0,11,-10,.04],[3.7,11.3,-3,.68],[5,11.8,5,.75],[3,13,11,.05]],s,9,up);
    spine.sweep(gold,[[0,11,-17,.01],[3,11,-11,.6],[6.4,10.2,-6,.05]],s,9,up);
  }
  const head=neck.branch("Mask",[0,13,11]);
  head.oval(copper,[0,.7,0],[11.2,10.7,10.4]);
  head.sweep(pearl,[[0,-3,2,8,6],[0,-4,8,7,5],[0,-4,14,4,3],[0,-3.4,18,2,2]],1,18,up);
  head.sweep(fur,[[0,3,5,6,5],[0,1.6,10,4.2,3],[0,-.8,15,2.6,2],[0,-1.5,17,2,1]],1,16,up);
  head.oval(sable,[0,-2,17.7],[2.55,1.8,1.9]);
  head.oval("#a59d94",[-.52,-.68,18.3],[.95,.32,.6]);
  head.gem(gold,[0,7.7,7.9],[1.8,2.7,1.4]);
  head.gem(shine("#6bffe8"),[0,7.7,8.85],[.86,1.6,.74]);
  const ears=sides.map(s=>{
    head.sweep(pearl,[[3,-2,10,2.5,2],[7,-3,8,4,4],[11,-3,3,3.4,4],[15,-2,-4,.02]],s,14,up);
    head.sweep(pearl,[[6,-5,6,2],[10,-6,3,2.2],[13,-7,-2,.02]],s,12,up);
    head.sweep(sable,[[3,.5,10.4,.03],[5.6,1.6,9.45,2.5,2.2],[8,2.6,7.3,2.8,2.7],[10.4,4.6,4,.02]],s,12,up);
    head.oval(ember,[s*6.8,2.08,10.5],[1.97,1.24,1.13],[0,s*.51,s*.35]);
    head.oval(sable,[s*7.37,2.16,11.39],[.4,.99,.55]);
    head.sweep(pearl,[[3.9,4.3,9.4,.01],[6,5.5,7.6,.88],[8.7,6.4,4.45,.01]],s);
    const ear=head.branch("Pinna "+s,[s*6.7,6.2,-3.4]);
    ear.sweep(sable,[[0,-3,0,5,3.6],[.6,4,0,5.5,3.9],[2.3,10,-.4,3,2],[4,15,-1,.04]],s,16);
    ear.sweep(fur,[[0,-2,.4,4.6,3.8],[.6,4,1.1,4.5,3.3],[2,10,.9,2,1.3],[3.5,13,.36,.02]],s,16);
    ear.sweep("#6b2729",[[0,.4,4,2,.6],[.8,4,4,3,1],[2.7,11,1.7,.02]],s);
    ear.sweep(pearl,[[.6,1,4,2,.9],[2,4,4.7,1.1,.4],[2.2,6,4.2,.03]],s);
    return ear.close();
  });
  for(const s of sides)neck.line(gold,[[0,-3,14],[6.3,0,13.6],[10,5,9],[10.2,9,2],[6,10.6,-2],[0,11.6,-4]],.69,s);
  neck.gem(gold,[0,-3,14.2],[3.5,4.8,1.8]);
  neck.gem(shine("#32d3c5"),[0,-3,15.6],[2,2.9,.8]);
  // A single tapering brush. Each cross-section bends with a phase
  // delay from the base. Its copper-to-ivory break is painted directly
  // into the coat, so the tip never separates when the brush curls.
  const brush=spine.branch("Winter brush",[0,2,-19]);
  brush.sweep(copper,[[0,0,5,.1],[0,0,1,4.9],[0,0,-6,5.6],[0,-1,-13,7.4],
    [0,-1.5,-21,9],[0,-2,-28,11],[0,-1,-35,11.7],[0,0,-40,10.7],
    [0,2,-46,9],[0,5,-51,7],[0,9,-56,4.8],[0,14,-61,2],[0,18,-64,.04]],1,24,up,3);
  const tail=brush.close();
  const geo=(tail.children[0] as Mesh).geometry;
  const xyz=geo.attributes.position, tint=geo.attributes.color;
  const origin=xyz.array.slice();
  const dark=new Color("#8d3821"),warm=new Color("#e86521"),snow=new Color(pearl);
  const coat=new Color();
  const curve=Array.from({length:xyz.count},(_,i)=>{
    const x=xyz.getX(i),y=xyz.getY(i),z=xyz.getZ(i);
    coat.copy(dark).lerp(warm,clamp(-z/32+.037*y));
    const edge=42+4.2*sin(5*Math.atan2(x,y))+2.5*sin(9*Math.atan2(x,y));
    coat.lerp(snow,smooth((-z-edge)/4)).multiplyScalar(.93+.018*y);
    tint.setXYZ(i,coat.r,coat.g,coat.b);
    return clamp(-z/64);
  });
  const body=spine.close(),ruff=neck.close(),mask=head.close();

  const legs=sides.flatMap(s=>sides.map(f=>{
    const front=f>0;
    const upper=rig.branch(front?"Scapula":"Haunch");
    upper.sweep(front?fur:rust,[[0,6,0,.2],[0,1,0,5,front?6:8],[0,-7,0,front?4.4:5.5,front?5:7],
      [0,-15,0,3,3.8],[0,-20,0,.5]]);
    const shin=rig.branch(front?"Forearm":"Shin");
    shin.sweep(front?rust:fur,[[0,3,0,.1],[0,0,0,3.15,4],[0,-6,0,2.7,3.5],[0,-14,0,2,2.7],[0,-18,0,.1]]);
    shin.sweep(sable,[[0,-7,0,.01],[0,-10,0,2.7,3.2],[0,-14,0,2.3,2.9],[0,-17,0,2.1]]);
    const pastern=rig.branch("Stocking");
    pastern.sweep(sable,[[0,2,0,.1],[0,0,0,2.6,2.8],[0,-5,0,2.1,2.2],[0,-8,0,2.4,2.6]]);
    pastern.oval(gold,[0,-5,0],[2.5,.72,2.54]);
    const paw=rig.branch("Paw");
    paw.oval(sable,[0,1.85,1],[2.91,2.2,4]);
    paw.oval(ember,[0,.87,3],[2.38,.51,1.39]);
    return {s,f,offset:(s===-1?0:.5)+(front?.25:0)-.02,upper:upper.close(),shin:shin.close(),pastern:pastern.close(),paw:paw.close()};
  }));
  root.traverse(obj=>{if(obj instanceof Mesh)obj.castShadow=true;});
  const direction=new Vector3(), joint=new Vector3(), target=new Vector3(), ankle=new Vector3(), shoulder=new Vector3();
  function segment(group:Group,a:Vector3,b:Vector3,length:number){
    group.position.copy(a);
    direction.subVectors(b,a);
    group.scale.y=direction.length()/length;
    group.quaternion.setFromUnitVectors(down,direction.normalize());
  }

  // d is signed arc length about the lookout. Plant the paw in trail
  // space once per stride. A turn, deceleration or pause never drags it.
  function pose(trail:FoxTrail,d:number,seconds:number,attention=0){
    const stride=41;
    const cycle=d/stride, phase=cycle*tau;
    const walk=smooth(Math.abs(d)/11);
    const at=trail.at(d);
    const lift=sin(seconds*2.5)*.7+(1-cos(2*phase))*.84*walk;
    const roll=sin(phase-.68)*walk;
    const listen=bump((seconds+1.2)%5.7-3.4,.16);
    const inspect=(1-walk)*(.5+.5*sin(seconds*1.62-.6));
    const alert=Math.max(attention,inspect);
    const rise=trail.at(d+17).y,fall=trail.at(d-17).y;
    body.position.set(at.x+1.3*roll*cos(at.yaw),(rise+fall)*.5+35+lift,at.z-1.3*roll*sin(at.yaw));
    body.rotation.set(Math.atan2(fall-rise,34)+.039*walk*sin(phase*2-.28),at.yaw+.044*roll,-.06*roll,"YXZ");
    const gaze=-.08-.4*alert-.09*(1-walk)+.078*sin(seconds*2.9);
    ruff.rotation.set(.17*walk-.09*alert+.055*sin(2*phase-.66)*walk,gaze*.53,.046*sin(seconds*2.3),"YXZ");
    mask.rotation.set(-.42-.17*alert+.06*walk*sin(2*phase-1),gaze,-.13*alert+.04*sin(seconds*2),"YXZ");
    ears.forEach((ear,i)=>{
      const s=i*2-1;
      const twitch=i?listen:bump((seconds+.8)%4.2-2,.13);
      ear.rotation.set(-.03+.31*twitch+.09*sin(seconds*3+i),s*(.23+.27*walk-.12*alert+.43*twitch),s*(-.02-.23*twitch+.046*cos(seconds*4+i)));
    });
    for(let i=0;i<curve.length;i++){
      const f=curve[i],weight=f*(.36+.64*f);
      const lag=seconds*2.1-f*1.95;
      const side=15*sin(lag)+8*walk*sin(phase-f*1.6)+9*(1-walk);
      const high=6*sin(lag-.76)+3*walk*sin(2*phase-f*2.5)+9*alert;
      xyz.setXYZ(i,origin[3*i]+side*weight,origin[3*i+1]+high*weight,
        origin[3*i+2]+(side*side+high*high)*weight*weight/133);
    }
    xyz.needsUpdate=true;
    geo.computeVertexNormals();
    for(const leg of legs){
      const {s,f,offset}=leg;
      const start=Math.floor(cycle-offset)+offset;
      const duty=(contact:number)=>contact<0&&contact>-.8?.8:.645;
      const swing=clamp((cycle-start-duty(start))/(1-duty(start)));
      const lift=sin(PI*swing)**2;
      function plant(contact:number){
        let arc=(contact+duty(contact)*.5)*stride;
        if(contact<0&&contact>-.8)arc=Math.max(-5.5,Math.min(5.5,arc));
        return trail.at(arc+f*17,s*6.1);
      }
      const from=plant(start),to=swing>0?plant(start+1):from,u=smooth(swing);
      target.set(from.x+u*(to.x-from.x),from.y+u*(to.y-from.y)+lift*(f===1?6.3:5.2),from.z+u*(to.z-from.z));
      leg.paw.position.copy(target);
      leg.paw.rotation.set(.43*sin(tau*swing)*lift,from.yaw+u*(to.yaw-from.yaw),0,"YXZ");

      shoulder.set(s*6.2,(f===1?-1:0)+1.2*s*sin(phase+f)*walk,f*16);
      shoulder.applyQuaternion(body.quaternion).add(body.position);
      ankle.copy(target);
      ankle.y+=f===1?7:10;
      const back=f===1?-1.85:-6.5;
      ankle.x+=sin(at.yaw)*back;
      ankle.z+=cos(at.yaw)*back;
      // Fore elbows fold back. A hind stifle folds forward to a raised
      // hock, followed by a much longer sloping metatarsal and black toe.
      direction.subVectors(ankle,shoulder);
      const span=direction.length();
      const bend=Math.sqrt(Math.max(3,(f===1?15.4:16.8)**2-span*span*.25));
      const dz=direction.x*sin(at.yaw)+direction.z*cos(at.yaw);
      const norm=Math.hypot(dz,direction.y)||1;
      joint.lerpVectors(shoulder,ankle,.53);
      joint.y-=f*dz*bend/norm;
      joint.x+=f*direction.y*sin(at.yaw)*bend/norm;
      joint.z+=f*direction.y*cos(at.yaw)*bend/norm;
      segment(leg.upper,shoulder,joint,17.5);
      segment(leg.shin,joint,ankle,16.6);
      target.y+=1.8;
      segment(leg.pastern,ankle,target,8);
    }
  }
  return {root,pose,legs,body,mask,protectCards};
}

// Keep the patrol continuous as the rightmost lane fills. Project each
// fragment onto the tabletop, where a tilted slab is a rounded rectangle.
// Never clip an entire strip of the screen or alter the shared depth pass.
function cardOcclusion(material:ReturnType<typeof enamel>){
  const panes=Array.from({length:32},()=>new Vector4());
  const count={value:0},lens=new Vector4();
  const shade=material.onBeforeCompile;
  material.onBeforeCompile=(shader,renderer)=>{
    shade.call(material,shader,renderer);
    shader.uniforms.foxCards={value:panes};
    shader.uniforms.foxCount=count;
    shader.uniforms.foxLens={value:lens};
    shader.vertexShader="varying vec4 foxClip;\n"+shader.vertexShader.replace(
      "#include <project_vertex>","#include <project_vertex>\n foxClip=gl_Position;");
    shader.fragmentShader=`
      varying vec4 foxClip;
      uniform vec4 foxCards[32];
      uniform int foxCount;
      uniform vec4 foxLens;
    `+shader.fragmentShader.replace("#include <clipping_planes_fragment>",`
      #include <clipping_planes_fragment>
      if(foxCount>0){
        vec2 uv=foxClip.xy/foxClip.w*foxLens.xy;
        uv/=1.0+uv.y*foxLens.z;
        for(int i=0;i<32;i++){
          if(i>=foxCount)break;
          vec4 card=foxCards[i];
          vec2 delta=abs(uv-card.xy)-card.zw;
          float radius=min(foxLens.w,.2*min(card.z,card.w));
          if(length(max(delta+radius,vec2(0.)))<radius)discard;
        }
      }
    `);
  };
  return (layout:BoardLayout,size:Size,perspective:boolean)=>{
    const {width:w,height:h}=size;
    const distance=perspectiveDistance(h);
    lens.set(w/2,-h/2,perspective?Math.tan(pitch)/distance:0,Math.max(3,h*.005));
    count.value=0;
    for(const row of layout.cards){
      const elevation=placementFace(row);
      const p=perspective?perspectiveBounds(row,size,elevation):row;
      if(p.x+p.width<w*.87||p.y>h*.46)continue;
      const k=perspective?1/(1-elevation/Math.cos(pitch)/distance):1;
      const {x,y,width,height}=row;
      panes[count.value++].set((x+width/2-w/2)*k,(y+height/2-h/2)*k,(width/2+.6)*k,(height/2+.6)*k);
      if(count.value===panes.length)break;
    }
  };
}
