import { useLayoutEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import {
  BufferGeometry, Color, DynamicDrawUsage, Float32BufferAttribute, Group,
  IcosahedronGeometry, InstancedMesh, MeshStandardMaterial, Object3D, Vector3,
} from "three";
import { screenToWorld, unprojectPoint, type BoardLayout, type Rect, type Size } from "../boardLayout";
import type { World } from "../worlds";
import { obstructions } from "./visitPath";

type Props = { world: World; size: Size; layout: BoardLayout; perspective: boolean; enabled: boolean };
const tau = Math.PI * 2;
const { sin, cos, max, min, sqrt } = Math;
const smooth = (v: number) => {
  const t = max(0, min(1, v));
  return t * t * (3 - 2 * t);
};

function randomSource(seed: number) {
  let state = seed;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

// Sculpt a closed geodesic surface. Each cut plane clips the volume, then a
// recessed bowl and raised lip are cut into the remaining mantle. Weld the
// source icosahedron's duplicate vertices before recomputing its normals.
export function meteorite(seed: number, detail: number) {
  const random = randomSource(seed);
  const axis = () => {
    const az = random() * tau;
    const h = random() * 2 - 1, r = sqrt(1 - h*h);
    return new Vector3(r*cos(az), h, r*sin(az));
  };
  const faces = Array.from({length: 13}, () => ({n:axis(), d:.67 + random() * .25}));
  const impacts = Array.from({length: 7}, (_, i) => ({
    n: i === 0 ? new Vector3(.22, .88, .42).normalize() : axis(),
    r: i === 0 ? .41 : .13 + random() * .17,
  }));
  const width = .84 + random() * .21, height = .70 + random() * .17;
  const length = .78 + random() * .3;
  const light = new Color("#c6aba3"), shadow = new Color("#40384e");
  const stone = new Color("#877a91"), fleck = new Color("#ad6554");
  const grain = new Color();
  const points: number[] = [], tints: number[] = [], indices: number[] = [];
  const weld = new Map<number, number>();
  const source = new IcosahedronGeometry(1, detail);
  const position = source.getAttribute("position");
  const p = new Vector3();
  const quant = (x:number) => Math.round((x+1)*10000);
  for(let i=0; i<position.count; i++){
    p.fromBufferAttribute(position,i).normalize();
    const {x,y,z}=p;
    const key=(quant(x)*20001+quant(y))*20001+quant(z);
    const previous=weld.get(key);
    if(previous!==undefined){indices.push(previous);continue;}
    const ix=points.length/3;
    weld.set(key,ix);
    indices.push(ix);

    let radius=1;
    for(const face of faces) {
      const d=face.n.dot(p);
      if(d>face.d)radius=min(radius,face.d/d);
    }
    const fold=sin(6*x+3.2*z+seed*.01)*cos(4*y+z*3.78);
    const grainLine=sin(32*x+64*y-35*z)*cos(32*z-17*x);
    const seam=sin(x*8+y*3-z*5+3*fold+seed*.037);
    const fissure=max(0,1-Math.abs(seam)*6);
    const mineral=random();
    let bowl=0,rim=0;
    for(const impact of impacts) {
      const distance=sqrt(max(0,2-2*impact.n.dot(p)))/impact.r;
      bowl=max(bowl,1-smooth((distance-.35)/.65));
      rim=max(rim,1-smooth(Math.abs(distance-.94)/.31));
    }
    const r=radius*(1+.103*fold+.047*(mineral-.5)+.025*grainLine-.065*fissure-.154*bowl+.061*rim);
    points.push(x*r*width,y*r*height,z*r*length);
    grain.copy(stone).lerp(shadow,.11+.25*(1-fold)+.24*bowl)
      .lerp(light,.05+.29*rim+.11*mineral)
      .lerp(fleck,.46*fissure).multiplyScalar(.65+.32*mineral+.09*grainLine-.31*bowl);
    tints.push(grain.r,grain.g,grain.b);
  }
  source.dispose();
  const geometry=new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(points,3));
  geometry.setAttribute("color",new Float32BufferAttribute(tints,3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  // Centre on the actual volume before deriving the clearance envelope.
  const bound=geometry.boundingSphere!;
  geometry.translate(-bound.center.x,-bound.center.y,-bound.center.z);
  const unit=1/bound.radius;
  geometry.scale(unit,unit,unit);
  geometry.computeBoundingSphere();
  return geometry;
}

function solarStone() {
  const material=new MeshStandardMaterial({vertexColors:true,roughness:.84,metalness:.19});
  const corona={value:0};
  // Retain the scene's key, fill and physical shadows. Add reflected colour
  // only on surfaces facing the board's eclipsed sun, in view space.
  material.onBeforeCompile=shader=>{
    shader.uniforms.uCorona=corona;
    shader.vertexShader="varying vec3 vMantle;\n"+shader.vertexShader.replace(
      "#include <begin_vertex>","#include <begin_vertex>\nvMantle=position;");
    // Tumble the mineral finish with the rock. Attenuate each octave
    // before its projected wavelength drops below two pixels.
    shader.fragmentShader=`
      uniform float uCorona;
      varying vec3 vMantle;
      float mineralHash(vec3 p) {
        p=fract(p*.1031);
        p+=dot(p,p.yzx+33.33);
        return fract((p.x+p.y)*p.z);
      }
      float ash(vec3 p) {
        vec3 i=floor(p),u=fract(p);
        u=u*u*(3.-2.*u);
        vec3 x=vec3(1.,0.,0.),y=x.zxy,z=x.yzx;
        return mix(
          mix(mix(mineralHash(i),mineralHash(i+x),u.x),
              mix(mineralHash(i+y),mineralHash(i+x+y),u.x),u.y),
          mix(mix(mineralHash(i+z),mineralHash(i+x+z),u.x),
              mix(mineralHash(i+y+z),mineralHash(i+x+y+z),u.x),u.y),u.z)-.5;
      }
    `+shader.fragmentShader.replace(
      "#include <opaque_fragment>",`
        vec3 sunVector = normalize(vec3(vViewPosition.xy, -0.03 * vViewPosition.z));
        float scatter = max(dot(normal, sunVector), 0.);
        float fresnel = pow(1. - abs(normal.z), 1.5);
        float sunlit = scatter * scatter * (.36 + .94 * fresnel);
        float skyLight = max(0., dot(normal, normalize(vec3(-.34,.72,.4))));
        outgoingLight *= .93 + .12 * scatter;
        outgoingLight += diffuseColor.rgb * vec3(.19, .21, .42) * (.3 + skyLight);
        outgoingLight += (diffuseColor.rgb * vec3(3.62, .93, .24) +
          vec3(.18, .043, .009) * pow(scatter, 4.)) * sunlit * (1. + uCorona * .77);
        float footprint = max(length(dFdx(vMantle)), length(dFdy(vMantle)));
        float basalt = ash(vMantle*8.) * (1.-smoothstep(.026,.065,footprint)) +
          .66*ash(vMantle*23.)*(1.-smoothstep(.011,.024,footprint)) +
          .52*ash(vMantle*55.)*(1.-smoothstep(.005,.012,footprint));
        outgoingLight *= clamp(1.+basalt*.92, .48, 1.63);
        #include <opaque_fragment>
      `);
  };
  return { material, corona };
}

type Orbit = {
  seed:number; phase:number; major:number; minor:number; speed:number;
  size:number; tumble:number; inclination:number; eccentricity:number;
};

// Independent orbits with slightly different inclinations and eccentricities.
// The smaller fragments are distributed in wakes, not an evenly spaced wheel.
function fragments() {
  const out:Orbit[][]=[[],[],[],[]];
  const random=randomSource(65204);
  [0.27,1.4,2.27,3.04,4.09,5.04,5.72].forEach((phase,i)=>{
    const major=373+random()*161;
    const minor=147+random()*81;
    const speed=.11*(472/major)**1.5;
    const inclination=-.124-random()*.176;
    const eccentricity=.067+.06*random();
    const small=i%3===1;
    const orbit={phase,major,minor,speed,inclination,eccentricity};
    out[small?2:i%2].push({...orbit,seed:i,size:small?12+random()*4:19+random()*11,tumble:.22+random()*.44});
    for(let n=0;n<(small?1:2);n++){
      out[3].push({...orbit,seed:i*3+n,size:2.5+random()*4.7,tumble:random()+.41,
        phase:phase-.15-.097*n,minor:minor+random()*26-13,major:major+random()*28-14});
    }
  });
  return out;
}

const nothing=()=>undefined;
export function makeBelt() {
  const {material,corona}=solarStone();
  const root=new Group();
  root.name="eclipse-belt";
  const dummy=new Object3D();
  const color=new Color();
  const batches=fragments().map((items,i)=>{
    const mesh=new InstancedMesh(meteorite(917+i*404,[10,9,6,3][i]),material,items.length);
    mesh.name="meteorite-"+i;
    mesh.frustumCulled=false;
    mesh.raycast=nothing;
    mesh.castShadow=true;
    mesh.receiveShadow=true;
    mesh.instanceMatrix.setUsage(DynamicDrawUsage);
    // Allocate colours even in a completely occluded first layout. This
    // avoids a replacement shader variant when a zone later opens up.
    mesh.setColorAt(0,color);
    mesh.instanceColor!.setUsage(DynamicDrawUsage);
    root.add(mesh);
    return {mesh,items};
  });
  // Give the nearest large bodies first claim to a projected corridor.
  // Eccentric orbits pass each other over a long game. The small body
  // recedes into shade before it could cut through the closer rock.
  const seen = Array.from({length:batches.reduce((n,b)=>n+b.items.length,0)},()=>({x:0,y:0,r:0}));
  function pose(seconds:number,pulse:number,size:Size,perspective:boolean,boxes:readonly Rect[],relic?:number[]) {
    const w=size.width,h=size.height,unit=min(w/1600,h/1000);
    const cx=w*.5,cy=h*.475;
    corona.value=pulse;
    let visible=0;
    for(const {mesh,items} of batches){
      let n=0;
      for(const item of items){
        // Solve Kepler's equation for a shallow ellipse (two fixed iterations).
        const mean=item.phase+seconds*item.speed;
        const q=item.eccentricity;
        const a=mean+q*sin(mean+q*sin(mean));
        const angle=item.inclination;
        const major=(cos(a)-q)*item.major;
        const minor=sin(a)*item.minor;
        const x=cx+unit*(major*cos(angle)-minor*sin(angle));
        const y=cy+unit*(major*sin(angle)+minor*cos(angle));
        const radius=unit*item.size;
        let d=min(x,w-x,y,h-y);
        for(const b of boxes){
          d=min(d,max(b.x-x,x-b.x-b.width,b.y-y,y-b.y-b.height));
          if(d<=0)break;
        }
        if(relic?.length===3)d=min(d,Math.hypot(x-relic[0],y-relic[1])-relic[2]);
        for(let i=0;i<visible;i++){
          const front=seen[i];
          d=min(d,Math.hypot(x-front.x,y-front.y)-front.r);
        }
        // Enter the shadow cast by an occupied area. Fade before reaching
        // the boundary, with a 25% margin for perspective and the lamp.
        const clearance=min(1,max(0,(d-4)/max(.5,radius*1.25)));
        if(clearance<.09)continue;
        const scale=radius*clearance;
        const record=seen[visible++];
        record.x=x;record.y=y;record.r=scale*1.18;
        const elevation=scale+unit*(3.5+3.4*sin(a*2+item.seed));
        const pixel={x,y};
        const ground=perspective?unprojectPoint(pixel,size,elevation):pixel;
        dummy.position.set(...screenToWorld(ground,size,elevation));
        const spin=item.tumble*seconds;
        dummy.rotation.set(item.seed*.83+spin*.71,a-spin*.47,spin+item.seed*.71,"YXZ");
        dummy.scale.setScalar(scale);
        dummy.updateMatrix();
        mesh.setMatrixAt(n,dummy.matrix);
        color.setScalar((.65+.36*sin(a)**2)*smooth(clearance));
        mesh.setColorAt(n,color);
        n++;
      }
      mesh.count=n;
      mesh.visible=n>0;
      if(n){
        mesh.instanceMatrix.needsUpdate=true;
        mesh.instanceColor!.needsUpdate=true;
      }
    }
    return visible;
  }
  function dispose(){
    for(const {mesh} of batches){
      mesh.geometry.dispose();
      mesh.dispose();
    }
    material.dispose();
  }
  return {root,pose,dispose};
}

function Belt({size,layout,perspective,enabled}:Omit<Props,"world">) {
  const canvas=useThree(state=>state.gl.domElement);
  const invalidate=useThree(state=>state.invalidate);
  const owner=canvas.ownerDocument.defaultView!;
  const belt=useMemo(makeBelt,[]);
  const boxes=useMemo(()=>obstructions(layout,size,perspective),[layout,size,perspective]);
  const time=useRef(0);
  const dirty=useRef(true);
  const burst=useRef<{start:number;last:number;duration:number;impulse:number} | undefined>(undefined);
  const relicText=useRef<string|undefined>(undefined);
  const reserved=useRef<number[]|undefined>(undefined);
  const media=useMemo(()=>owner.matchMedia("(prefers-reduced-motion: reduce)"),[owner]);

  useLayoutEffect(()=>()=>belt.dispose(),[belt]);
  useLayoutEffect(()=>{
    const field=canvas.closest("#meridian-battlefield");
    const stop=()=>{
      burst.current=undefined;
      dirty.current=true;
      delete canvas.dataset.orbitActive;
      if(media.matches)time.current=0;
      if(!owner.document.hidden)invalidate();
    };
    const begin=(event:Event)=>{
      if(!enabled||media.matches||owner.document.hidden)return;
      const kind=String((event as CustomEvent).detail).split("/")[0];
      if(kind!=="land"&&kind!=="cast"&&kind!=="resolve"&&kind!=="edge")return;
      const now=owner.performance.now();
      const strong=kind==="edge"||kind==="resolve";
      const old=burst.current;
      if(old && now-old.start<1250 && (!strong||old.impulse>=1))return;
      burst.current={start:now,last:now,duration:strong?4240:2870,impulse:strong?1:.44};
      canvas.dataset.orbitActive=kind;
      invalidate();
    };
    field?.addEventListener("meridian-rim",begin);
    owner.document.addEventListener("visibilitychange",stop);
    media.addEventListener("change",stop);
    return ()=>{
      field?.removeEventListener("meridian-rim",begin);
      owner.document.removeEventListener("visibilitychange",stop);
      media.removeEventListener("change",stop);
      burst.current=undefined;
      delete canvas.dataset.orbitActive;
    };
  },[owner,media,canvas,enabled,invalidate]);
  useLayoutEffect(()=>{dirty.current=true;invalidate();},[size,boxes,perspective,enabled,invalidate]);

  useFrame(()=>{
    const cue=burst.current;
    if(!cue&&!dirty.current&&relicText.current===canvas.dataset.relicBox)return;
    dirty.current=false;
    let pulse=0;
    if(cue && enabled && !media.matches && !owner.document.hidden){
      const now=owner.performance.now();
      const t=min(1,(now-cue.start)/cue.duration);
      const gait=sin(Math.PI*t)**2;
      pulse=gait*cue.impulse;
      // Elapsed angle is retained through uploads and priority pauses. Ease
      // into rest instead of queuing a timer to redraw an otherwise idle map.
      time.current+=min(.065,max(0,(now-cue.last)/1000))*gait*(1+.88*cue.impulse);
      cue.last=now;
      if(t<1)invalidate();
      else { burst.current=undefined;delete canvas.dataset.orbitActive; }
    }
    if(relicText.current!==canvas.dataset.relicBox){
      relicText.current=canvas.dataset.relicBox;
      const bounds=relicText.current?.replace(/^\[|\]$/g,"").split(",").map(Number);
      reserved.current=bounds?.length===3&&bounds.every(Number.isFinite)?bounds:undefined;
    }
    belt.pose(time.current,pulse,size,perspective,boxes,reserved.current);
  });
  return <primitive object={belt.root} dispose={null}/>;
}

export function OrbitRocks({world,...props}:Props) {
  return world==="eclipse" && props.size.width>=680 && props.size.height>=430 ? <Belt {...props}/> : null;
}
