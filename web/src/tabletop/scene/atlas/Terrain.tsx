import { useEffect, useMemo } from "react";
import { MeshStandardMaterial, PlaneGeometry, type Texture, type Material } from "three";
import {worlds,type World} from "../worlds";

const aquatic=new Set(["tide","lido","reef","jade"]);
const celestial=new Set(["transit","orrery","eclipse"]);
const masonry=new Set(["maple","storm","rose","forge","crypt","dune","clock","library","voyage"]);
const mix=(x:number)=>{const t=Math.min(1,Math.max(0,x));return t*t*(3-2*t);};
const random=(x:number,y:number)=>{const h=Math.sin(x*25.817+y*81.65)*13271.38;return h-Math.floor(h);};
function folded(x:number,y:number){
  const a=Math.floor(x),b=Math.floor(y),u=mix(x-a),v=mix(y-b);
  return (random(a,b)*(1-u)+random(a+1,b)*u)*(1-v)+(random(a,b+1)*(1-u)+random(a+1,b+1)*u)*v;
}
// Profile each 46-unit timber on the same pitch as the floor worker. The
// recess, bevels and crowns are real geometry under the cards. Keeping
// the crests below the hinge plane prevents depth fighting with tap motion.
function quarterdeck(width:number, depth:number) {
  const runs=35, courses=width>2020 ? 60 : 39;
  const profile=[0,1.21,3.2,21,42.8,44.79];
  const bevel=[-3.8,-1.37,-.51,-.24,-.54,-1.45];
  const span=runs*profile.length;
  const deck=new PlaneGeometry(width,depth,span,courses);
  const {position,uv}=deck.attributes;
  for(let column=0;column<=span;column++){
    const num=Math.min(runs-1,Math.floor(column/profile.length));
    const rib=column%profile.length;
    const pitch=Math.min(46,1600-46*num);
    const x=column===span?1:(num*46+profile[rib]*pitch/46)/1600;
    for(let row=0;row<=courses;row++){
      const index=row*(span+1)+column;
      const v=row/courses;
      const warp=.26*Math.sin(num*4+v*11)+.15*folded(v*7,num);
      const z=(bevel[rib]+warp-.41)*depth/1000;
      uv.setX(index,x);
      position.setX(index,(x-.5)*width);
      position.setZ(index,z);
    }
  }
  deck.computeVertexNormals();
  deck.computeBoundingSphere();
  return deck;
}

// Use the very same material field for the macro relief and the fine grain.
// Heights in the playable area stay below the raycast plane and guide lines.
export function sculptFloor(width:number,depth:number,world:World|undefined,texture:Texture|undefined){
  const level=width>2240?2:width>1000?1:0;
  if(!world||!texture)return new PlaneGeometry(width,depth);
  if(world==="voyage")return quarterdeck(width,depth);
  const uCount=[116,178,232][level],vCount=[72,108,144][level];
  const floor=new PlaneGeometry(width,depth,uCount,vCount);
  const data=texture.image as unknown as {width:number;height:number;data?:Uint8Array};
  const count=floor.attributes.position.count,xy=floor.attributes.uv;
  const size=depth/1000;
  const under=aquatic.has(world),sky=celestial.has(world),hard=masonry.has(world);
  for(let i=0;i<count;i++){
    const u=xy.getX(i),v=xy.getY(i);
    const x=u*1600,y=(1-v)*1000;
    const px=(Math.floor(v*(data.height-1))*data.width+Math.floor(u*(data.width-1)))*4;
    const light=data.data?(data.data[px]*.25+data.data[px+1]*.63+data.data[px+2]*.12)/255:.24;
    const strata=folded(x*.012,y*.009);
    const grain=folded(x*.047,y*.041);
    const fromRim=Math.min(x,1600-x)-y*.165;
    const bank=mix((161-fromRim+28*(strata-.5))/124);
    const boundary=mix((49-fromRim+9*grain)/46);
    const seam=hard?Math.pow(Math.abs(Math.sin(x*.012+y*.005+strata*3)),.48):0;
    const swell=under?Math.sin(y*.052+4*strata+x*.016)+.42*Math.cos(x*.071+strata):0;
    const panel=sky?.28:under?1.3:hard?2.3:1.75;
    const inner=-.12-panel*(.88-.29*light-.25*grain-.29*seam)+swell*.31;
    const side=sky?-6*strata:under?(-4.5+2*grain+1.3*swell):
      (-13+7.6*strata+2.8*grain+2*light+1.6*seam);
    const ridge=(sky?0:under?8:hard?25:19)*boundary*(.07+.64*strata+.47*light+.28*grain);
    floor.attributes.position.setZ(i,size*(inner*(1-bank)+side*bank+ridge));
  }
  floor.computeVertexNormals();
  floor.computeBoundingSphere();
  return floor;
}

export function Terrain({width,depth,world,texture,cloth,center,ready,compile}:{
  width:number; depth:number; world?:World;texture?:Texture;cloth:Texture;
  center:[number,number,number];ready:()=>void;compile:Material["onBeforeCompile"];
}){
  const geo=useMemo(()=>sculptFloor(width,depth,world,texture),[depth,width,texture,world]);
  const material=useMemo(()=>{
    const water=world&&aquatic.has(world),sky=world&&celestial.has(world);
    const mat=new MeshStandardMaterial({map:texture??cloth,color:texture?"#e4e6ec":"#e1e4dc",
      roughness:water?.69:sky?.92:.82,metalness:water?.07:0});
    if(texture){
      mat.onBeforeCompile=compile;
      if(width>940&&!sky){mat.bumpMap=texture;mat.bumpScale=water?.17:.29;}
    }
    return mat;
  },[texture,cloth,world,compile,width]);
  useEffect(()=>()=>geo.dispose(),[geo]);
  useEffect(()=>()=>material.dispose(),[material]);
  return <mesh rotation={[-Math.PI/2,0,0]} position={[center[0],-.48,center[2]]}
    geometry={geo} material={material} receiveShadow onAfterRender={ready} raycast={()=>undefined}/>;
}

export function Daylight({world,width,depth}:{world?:World;width:number;depth:number}){
  const c=world?worlds[world]:undefined;
  const warm=world&&["maple","hive","forge","clock","dune","library"].includes(world);
  const cool=world&&["glacier","storm","tide","transit","crypt"].includes(world);
  const x=warm?-.47:cool?.4:-.32;
  const shadow=width>=2200?2048:width<850?768:1536;
  return <>
    <hemisphereLight color={cool?"#d2e6ff":warm?"#fff1da":"#e0edf5"} groundColor={c?.tile??"#19313d"} intensity={.76}/>
    <directionalLight position={[depth*x,depth*.91,-depth*.40]} intensity={1.69}
      color={warm?"#ffcf95":cool?"#c8e6ff":"#ffe0be"} castShadow
      shadow-mapSize={[shadow,shadow]} shadow-camera-left={-width*.635} shadow-camera-right={width*.635}
      shadow-camera-top={depth*.72} shadow-camera-bottom={-depth*.72} shadow-camera-far={Math.max(2000,depth*2.8)}
      shadow-intensity={.67} shadow-normalBias={.28} shadow-bias={-.000064} />
    <directionalLight position={[-x*depth,.44*depth,.79*depth]} color={c?.glint??"#b7dfef"} intensity={.45}/>
  </>;
}
