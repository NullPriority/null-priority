import { useLayoutEffect, useMemo, type RefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { Group, Mesh, MeshStandardMaterial, PlaneGeometry, ShaderMaterial, Vector2, Vector3 } from "three";
import { pitch, unprojectPoint, type BoardLayout, type Size } from "../boardLayout";
import { useAmbientDraw } from "../useIdleVisit";
import { brass, enamel, gold, metal, Sculpt, shine, sides, type V } from "../characters/sculpt";
import { disposeRelic } from "./RelicStage";
import { swimmer } from "./shallowsCurrent";
import type { Splash } from "./WorldMoment";
import { useReducedMotionQuery } from "../../../reducedMotion";

const {sin,cos,PI}=Math;
const bend=(x:number)=>3.52*sin(x*.017)+1.95*sin(x*.036+.45);
const channelWidth=(x:number)=>17.2+1.3*sin(.041*x+.5)+.7*cos(.113*x);

function footbridge(m:Sculpt, x:number) {
  const wood=metal("#883e29");
  const arch=(z:number)=>9+5*cos(z*PI/52);
  for(const s of sides) {
    const path:V[]=[];
    for (let i=0;i<=16;i++) {
      const z=(i-8)*2.6+3;
      path.push([x+s*9.25,arch(z)+5,z]);
    }
    m.sweep(wood,path.map(([a,b,c])=>[a,b,c,.88]),1,8,[1,0,0],2);
    m.sweep(gold,path.map(([a,b,c])=>[a,b+.81,c,.24]),1,6,[1,0,0],2);
    for(const z of [-16,-6,10,21]){
      const a=x+s*9.25;
      m.line(wood,[[a,arch(z)-1,z],[a,arch(z)+6,z]],.86);
      m.gem(brass,[a,arch(z)+6,z],[1.1,1.2,1.1]);
      if(z===-16||z===21){
        m.line("#544039",[[a,0,z],[a,arch(z),z]],1.7);
        m.oval(shine("#ffcf72",.44),[a,arch(z)+8,z],[2.16,2.95,2.16]);
        m.gem(wood,[a,arch(z)+10,z],[3.1,1.54,3.1]);
      }
    }
  }
  for(let i=-8;i<=8;i++){
    const z=i*2.5+3;
    m.sweep(i%2?"#ad673a":"#864229",[[x-11,arch(z),z,1.44,.94],[x+11,arch(z),z,1.44,.94]],1,6,[0,1,0],1);
  }
}

function build(span:number, edge:number) {
  // Carve estuaries into the side gardens. The channel stays narrow beside
  // the last card well and opens only within the reserved terrain strip.
  const mouth=(x:number)=>{
    const t=Math.max(0,Math.min(1,(Math.abs(x)-edge*.862)/(edge*.111)));
    return t*t*(3-2*t);
  };
  const widthAt=(x:number)=>channelWidth(x)+mouth(x)*((x>0?18:36)+4*sin(.12*x));

  const root=new Group();
  const bank=new Sculpt(root,enamel(),"small");
  const wet=new PlaneGeometry(span,2,Math.ceil(span/5),6);
  const points=wet.getAttribute("position");
  for(let i=0;i<points.count;i++) {
    const x=points.getX(i);
    const junction=Math.max(0,Math.min(1,(x/edge-.87)/.061));
    points.setXYZ(i,x,7.5+6.5* junction*junction*(3-2*junction),bend(x)-points.getY(i)*widthAt(x));
  }
  // A solid gravel bed covers the old inlay and closes the cut above
  // the lower side gutters. Rooted moss flanks both mouths of the river.
  const bottom=wet.clone();
  const floor=bottom.getAttribute("position");
  for(let i=0;i<floor.count;i++)floor.setY(i,.24);
  bottom.computeVertexNormals();
  root.add(new Mesh(bottom,new MeshStandardMaterial({color:"#184941",roughness:.93})));
  for(const sign of sides){
    for(const side of sides)for(let i=0;i<13;i++){
      const x=side*edge*(.876+.011*i);
      const m=mouth(x);
      const z=bend(x)+sign*(widthAt(x)+4+5*sin(i*2.3));
      const r=4+m*(7+3*cos(i));
      bank.oval(i%3?"#364d45":"#596959",[x,-4,z],[r,14+3*cos(i)+(x>0?7*m:0),r],[.2,i,.17],9,6);
      bank.oval("#4d763e",[x,8+(x>0?7*m:0),z],[r*.84,3.8,r*.65],[.1,i,.22],8,5);
      if(i%3===1)for(let j=-2;j<=2;j++){
        bank.sweep(j%2?"#628d4b":"#8dab50",[[x,8,z,.7],[x+j*3,15+(x>0?7*m:0),z+sign*4,2.4],[x+j*6,16+(x>0?7*m:0)+4*cos(j),z+sign*11,.12]],1,6,[0,0,1],2);
      }
    }
    const rim: V[]=[];
    for(let i=0;i<=Math.ceil(span/5);i++){
      const x=-span/2+5*i;
      rim.push([x,4,bend(x)+sign*(widthAt(x)+.7)]);
    }
    bank.sweep("#31473c",rim.map(point=>[...point,3.1,5.3]),1,8,[0,1,0],1);
    for(let i=0;i<span/11;i++) {
      const x=11*i-span/2+1.8*sin(i*7),z=bend(x)+sign*(widthAt(x)+1.6);
      const colour=i%3?"#405f54":"#557569";
      bank.oval(colour,[x,4,z],[6+sin(i),4.9+1.37*cos(i),3.2],[0,.24*cos(i*2),.11],8,4);
      if(i%13===4||i%17===1){
        // Flattened basalt steps at the waterline, with little fans of moss.
        bank.oval("#697a72",[x,6.8,z-sign*1.1],[8.1,3.3,3.92],[.16,.14,.18],9,4);
        bank.oval("#5b8234",[x-1.3,9.4,z-sign*1.2],[4.6,1.6,2.2],[0,.27,.13],8,4);
      }
      if(i%7===1||i%11===0) {
        for(let j=-2;j<=2;j++){
          bank.sweep(j%2?"#659548":"#91b765",[[x,7,z,.48],[x+j,10,z-.6*sign,1.2],[x+j*2.5,12+cos(j)*2,z-2*sign,.06]],1,5,[0,0,1],2);
        }
      }
    }
  }
  // Two crossings on wide tables. Leave the combat and stack axis open.
  for(const sign of sides)footbridge(bank,edge*(sign>0?.61:-.55));
  bank.close();
  const wakes=Array.from({length:5},()=>new Vector2());
  const water=new ShaderMaterial({
    uniforms:{clock:{value:0},fish:{value:wakes},tap:{value:new Vector3(0,0,1)}},
    transparent:true,depthWrite:false,
    vertexShader:`
      varying vec2 pos;
      varying float bank;
      void main(){
        pos=position.xz;bank=2.*uv.y-1.;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      uniform float clock;
      uniform vec2 fish[5];
      uniform vec3 tap;
      varying vec2 pos;
      varying float bank;
      void main(){
        float t=clock;
        vec2 q=pos*vec2(.081,.27)-vec2(t*1.7,0.);
        float wave=sin(q.x+sin(q.y+.77*t))+cos(1.67*q.y+.54*sin(q.x+t*.31));
        float streak=sin(q.x*1.76+wave+sin(1.6*q.y-t*.64));
        float glint=pow(max(0.,streak),12.)*.1;
        float depth=smoothstep(0.,.85,1.-abs(bank));
        float foam=pow(abs(bank),10.)*(.15+.11*streak);
        for(int j=0;j<5;j++){
          vec2 delta=(pos-fish[j])*vec2(.5,1.);
          float d=length(delta);
          foam+=max(0.,sin(d*1.22-3.*t))*exp(-d*.14)*.14;
        }
        float ring=length((pos-tap.xy)*vec2(.53,1.))-tap.z*76.;
        foam+=exp(-ring*ring*.14)*(1.-tap.z)*.72;
        vec3 tone=mix(vec3(.024,.34,.25),vec3(.006,.092,.115),depth);
        tone+=vec3(.04,.26,.25)*(.22+.1*wave)+vec3(.54,.95,.83)*(glint+foam);
        gl_FragColor=vec4(tone,.39+.17*depth+.2*foam);
        #include <colorspace_fragment>
      }`,
  });
  const bed=new Mesh(wet,water);
  root.add(bed);
  const school=wakes.map((_,i)=>swimmer(root,"jade",i));
  root.traverse(node=>{node.raycast=()=>undefined;node.castShadow=false;});
  let time=0;
  const pose=(delta:number,x:number,z:number,t:number)=>{
    time+=delta;
    water.uniforms.clock.value=time;
    water.uniforms.tap.value.set(x,z,t);
    school.forEach((move,i)=>{
      const sign=i%2?1:-1;
      const speed=24+3.4*i;
      const along=sign*((i*span*.217+time*speed) % span - span/2);
      const distance=Math.abs(along-x);
      const startle=sin(PI*t)*Math.exp(-distance*.009);
      const side=sign*(5.6+1.3*sin(.92*time+i)+2.6*startle);
      const depth=bend(along)+side;
      const body=move(time*.72+startle*.4,1);
      body.position.set(along,3.94,depth);
      body.rotation.y=sign*PI/2*-1-Math.atan((bend(along+2)-bend(along-2))*.25);
      body.scale.set(i===0?.80:.61,.35,i===0?1.03:.83);
      wakes[i].set(along,depth);
    });
  };
  pose(0,0,0,1);
  return {root,pose};
}

export function JadeRiver({layout,size,enabled,signal,perspective}:{perspective:boolean;layout:BoardLayout;size:Size;enabled:boolean;signal:RefObject<Splash>}) {
  const guide=layout.guides.find(g=>g.river);
  const unit=(guide?.river??0)/47;
  const z=((guide?.from.y??0)-size.height/2)/cos(pitch);
  const span=unit?size.width*1.17/unit+76:0;
  const bankPoint={x:size.width,y:guide?.from.y??0};
  const edge=unit?((perspective?unprojectPoint(bankPoint,size,0):bankPoint).x-size.width/2)/unit:0;
  const river=useMemo(()=>span?build(span,edge):undefined,[span,edge]);
  const canvas=useThree(s=>s.gl.domElement);
  const owner=canvas.ownerDocument.defaultView!;
  const media=useReducedMotionQuery(owner);
  useAmbientDraw(!!river && enabled);
  useLayoutEffect(()=>{
    if(!river)return;
    canvas.dataset.jadeRiver="true";
    return ()=>{delete canvas.dataset.jadeRiver;disposeRelic(river.root);};
  },[canvas,river]);
  useFrame((_,delta)=>{
    if(!river||!enabled||owner.document.hidden||media.matches)return;
    const hit=signal.current;
    const tapped=hit&&!hit.ambient&&Math.abs(hit.z-z)<35*unit;
    river.pose(Math.min(.09,delta),tapped?hit.x/unit:0,tapped?(hit.z-z)/unit:0,tapped?hit.t:1);
  });
  return river?<group position={[0,0,z]} scale={unit}><primitive object={river.root} dispose={null}/></group>:null;
}
