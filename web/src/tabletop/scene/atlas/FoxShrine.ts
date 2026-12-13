import {
  AdditiveBlending, ShaderMaterial, PlaneGeometry, BoxGeometry, BufferGeometry, CatmullRomCurve3, Color, CylinderGeometry, DoubleSide, Euler, Float32BufferAttribute,
  Group, Mesh, MeshStandardMaterial, SphereGeometry, TorusGeometry, TubeGeometry, Vector3,
} from "three";
import type {TableRelic} from "./relicTypes";

type XYZ=[number,number,number];
const {sin,cos,abs,PI}=Math;
const dark="#241d23", foot="#434048",stone="#776c62", lacquer="#ab3b1d",red="#d35628",carmine="#69251e",
  brass="#a36a32", gilt="#ffc376",slate="#253039",verdigris="#377475",charcoal="#132029";
const still:XYZ=[0,0,0];

// The timbers share one vertex-painted mesh. Apply the upward camber to
// the actual beam and every inlaid tile before computing normals.
class Carving {
  private positions:number[]=[];
  private normals:number[]=[];
  private colors:number[]=[];
  private part(geo:BufferGeometry,color:string,offset:XYZ,angles:XYZ=still,bow=0){
    if(bow){
      const v=geo.attributes.position;
      for(let i=0;i<v.count;i++){
        const s=Math.abs(v.getX(i))/74;
        v.setY(i,v.getY(i)+bow*(.5*s*s+.5*s**4));
      }
      geo.computeVertexNormals();
    }
    const rot=new Euler(...angles,"YXZ");
    const pos=new Vector3(),normal=new Vector3(),tin=new Color(color);
    const p=geo.attributes.position;
    for(let i=0;i<(geo.index?.count??p.count);i++){
      const j=geo.index?.getX(i)??i;
      pos.fromBufferAttribute(p,j);normal.fromBufferAttribute(geo.attributes.normal,j);
      const striation=.036*sin(pos.y*16+pos.x*.2)+.034*cos(pos.z*.63+pos.y*1.21);
      pos.applyEuler(rot);normal.applyEuler(rot);
      this.positions.push(pos.x+offset[0],pos.y+offset[1],pos.z+offset[2]);
      this.normals.push(normal.x,normal.y,normal.z);
      const light=.9+.15*normal.y+striation;
      this.colors.push(tin.r*light,tin.g*light,tin.b*light);
    }
    geo.dispose();
  }
  block(color:string,at:XYZ,dim:XYZ,angles:XYZ=still,bow=0){
    this.part(new BoxGeometry(...dim,bow?20:1),color,at,angles,bow);
  }
  round(color:string,at:XYZ,top:number,bottom:number,height:number,rot:XYZ=still,n=12){
    this.part(new CylinderGeometry(top,bottom,height,n),color,at,rot);
  }
  oval(color:string,at:XYZ,size:XYZ,rot:XYZ=still) {
    this.part(new SphereGeometry(1,10,7).scale(...size),color,at,rot);
  }
  band(color:string,at:XYZ,r:number,tube:number,rot:XYZ=[PI/2,0,0]){
    this.part(new TorusGeometry(r,tube,5,20),color,at,rot);
  }
  cord(color:string,points:XYZ[],r:number) {
    this.part(new TubeGeometry(new CatmullRomCurve3(points.map(p=>new Vector3(...p))),16,r,5),color,still);
  }
  finish(group:Group,material:MeshStandardMaterial,name:string){
    const geo=new BufferGeometry();
    for(const [label,values] of [["position",this.positions],["normal",this.normals],["color",this.colors]] as const)
      geo.setAttribute(label,new Float32BufferAttribute(values,3));
    const mesh=new Mesh(geo,material);
    mesh.name=name;mesh.castShadow=true;mesh.receiveShadow=true;mesh.raycast=()=>{};
    group.add(mesh);
    return mesh;
  }
}

export function foxShrine():TableRelic {
  const root=new Group();
  root.name="Foxfire · moss stair and lantern gate";
  const platform=new Carving(),wood=new Carving(),trim=new Carving();
  const shades=(roughness:number,metalness:number)=>new MeshStandardMaterial({vertexColors:true,roughness,metalness,side:DoubleSide});
  const bronze=shades(.36,.47),timber=shades(.66,.08),basalt=shades(.86,.02);
  const glow={value:.33};
  // Local irradiance in the assembled gate's own space. Floor contacts and
  // polished step edges catch the same two pools of warm light.
  for(const mat of [bronze,timber,basalt]){
    mat.onBeforeCompile=shader=>{
      shader.uniforms.uLamp=glow;
      shader.vertexShader="varying vec3 vGate;\n"+shader.vertexShader.replace("#include <begin_vertex>","#include <begin_vertex>\nvGate=position;");
      shader.fragmentShader="varying vec3 vGate;uniform float uLamp;\n"+shader.fragmentShader.replace("#include <emissivemap_fragment>",`
        #include <emissivemap_fragment>
        vec3 p=vec3(abs(vGate.x),vGate.yz);
        vec3 pivot=(p-vec3(23.,62.,9.))/vec3(35.,54.,34.);
        vec3 stepLight=(p-vec3(45.,18.,35.))/vec3(24.,22.,24.);
        float warmth=.44*exp(-dot(pivot,pivot))+.85*exp(-dot(stepLight,stepLight));
        float age=sin(1.57*p.y+.12*p.z+cos(p.x))*cos(.79*p.x+sin(p.z*1.5));
        diffuseColor.rgb*=.91+.13*age;
        totalEmissiveRadiance+=vec3(1.,.33,.056)*warmth*uLamp;
      `);
    };
  }
  const floor=new Mesh(new PlaneGeometry(186,146),new ShaderMaterial({
    transparent:true,depthWrite:false,blending:AdditiveBlending,uniforms:{uLamp:glow},
    vertexShader:"varying vec2 v;void main(){v=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
    fragmentShader:`varying vec2 v;uniform float uLamp;void main(){
      vec2 p=vec2(abs(v.x-.5),v.y);
      vec2 d=(p-vec2(.239,.36))*vec2(5.1,4.9);
      float a=.26*exp(-1.31*dot(d,d));
      gl_FragColor=vec4(1.,.49,.16,a*uLamp);
    }`,
  }));
  floor.name="Lamplight on wet stone";
  floor.rotation.x=-PI/2;floor.position.set(0,.28,15);root.add(floor);
  for(let i=0;i<21;i++){
    const side=i%2?1:-1;
    const x=side*(47+sin(i*1.8)*6),z=cos(i*5.2)*43;
    const r=2+(i*7)%9;
    platform.oval(i%3?foot:"#435041",[x,r*.24,z],[r,r*.57,r*.76],[0,i*.26,0]);
    platform.oval("#74704b",[x+1,r*.62,z-2],[r*.72,r*.24,r*.46],[.2,i*.2,0]);
  }
  for(let i=0;i<9;i++){
    const r=5+(i*7)%9;
    platform.round(i%3?foot:"#54504a",[sin(i*1.79)*23,1,41+i*3.9],r,r+2,3.5,[0,i*.66,0],7);
  }
  // The stairs run below the lintel and on into the wood beyond it.
  for(let stair=0;stair<7;stair++){
    const y=Math.max(1,5-Math.abs(3-stair)),z=(stair-3)*11;
    for(let j=-1;j<=1;j++) {
      const x=j*31;
      platform.block(stair%2?foot:"#51494a",[x,y*.9,z],[30.6,y*1.9,10.53],[0,.009*sin(stair+j),0]);
      platform.block(stone,[x,y*1.86,z-4.8],[30,.44,.82]);
      if(j)platform.block("#464e37",[x+j*12,y*1.93,z],[4+sin(stair*2)*2,.7,9]);
    }
  }
  for(const s of [-1,1]){
    // Flared granite sockets on independent footings.
    const x=39*s;
    platform.block(dark,[x,6,0],[31,12,34]);
    platform.block(stone,[x,12,0],[29,2.5,32]);
    platform.round(foot,[x,16,0],12,15.5,7,[0,PI/8,0],8);
    const tilt=s*.052;
    const pillar=(h:number)=>s*(39-(h-19)*.052);
    wood.round(lacquer,[pillar(74),74,0],6.4,8,113,[0,0,tilt],16);
    for(const [y,r,d,color] of [[20,11,4,charcoal],[24,10,4,brass],[35,9,19,slate],
      [43,9.4,2,brass],[45,8.7,1.25,gilt],[102,7.99,3,brass],[115,7.62,2.2,brass],[124,9,5,carmine]] as const)
      trim.round(color,[pillar(y),y,0],r,r*1.03,d,[0,0,tilt]);
    for(const z of [-1,1]){
      wood.block(carmine,[s*37,31,z*12],[5.8,39,5.7],[-z*.61,0,tilt]);
      trim.block(brass,[s*38,15,z*22],[8,4,7]);
      wood.block(red,[34*s,122,z*8],[16,6,21]);
      trim.block(brass,[34*s,121,z*16],[13,4,4]);
    }
    for(let i=0;i<4;i++) {
      const y=26+4*i;
      trim.round(brass,[pillar(y),y,0],9.16,9.2,.48,[0,0,tilt]);
    }
    // Two lesser lamps on the approach, with real shadows on the steps.
    const bx=s*45;
    platform.block(foot,[bx,3,35],[14,6,14]);
    platform.round(stone,[bx,10,35],3,4.5,11);
    trim.round(brass,[bx,16,35],7,4,3);
    trim.round("#ffe287",[bx,20,35],5.2,4.3,7,still,6);
    trim.round(verdigris,[bx,25.4,35],1.7,8,5,still,6);
    trim.round(gilt,[bx,29,35],.7,1.5,3);
  }
  wood.block(red,[0,108,0],[104,7.2,8.4]);
  trim.block(brass,[0,110,4.2],[103,1,1]);
  wood.block(carmine,[0,128,0],[121,9,13],still,4.8);
  trim.block(gilt,[0,132,0],[134,1.5,17],still,6.2);
  wood.block(slate,[0,135,0],[141,5,20],still,7);
  // Copper roof plates follow two sloping roof planes. Each rib snaps to
  // its own cross section instead of being a line painted on the front.
  for(const side of [-1,1]){
    trim.block(verdigris,[0,141,side*6.6],[148,3.8,16.1],[side*.48,0,0],8);
    trim.block(brass,[0,137.2,side*14],[150,1.65,2.2],still,8);
    for(let i=-12;i<=12;i++){
      const x=i*5.92,q=abs(x)/74;
      const y=143+4*(q*q+q**4);
      trim.round(i%5===0?brass:"#45908b",[x,y,side*6.5],.85,1.14,16.7,[side*(PI/2+.48),0,0],7);
    }
  }
  trim.block(charcoal,[0,146,0],[149,4,4],still,8);
  trim.block(gilt,[0,148.1,0],[151,.86,4],still,8);
  wood.block(dark,[0,116.5,7],[16,24,3.6]);
  trim.band(brass,[0,117,9.4],5,.95,[0,0,0]);
  trim.block(gilt,[0,117,9.95],[1.4,12,.85],[0,0,-.6]);
  for(const s of [-1,1]){
    trim.cord(brass,[[0,84,5],[s*14,87,6],[s*28,92,7],[s*37,101,5]],1.46);
    trim.cord("#f1c581",[[0,84.8,5.7],[s*14,87.8,6.7],[s*28,92.8,7.7],[s*37,101.6,5.7]],.47);
  }
  platform.finish(root,basalt,"Slate foundation");
  wood.finish(root,timber,"Tapered vermilion pillars");
  trim.finish(root,bronze,"Patinated bronze eaves");
  const hangers:Group[]=[];
  const flame=shades(.39,.06);flame.emissive.set("#ff740c");flame.emissiveIntensity=.82;
  for(const side of [-1,1]){
    const hanger=new Group();hanger.position.set(23*side,91,7);
    hanger.name="Wind hinge "+side;root.add(hanger);hangers.push(hanger);
    const cage=new Carving(),paper=new Carving();
    cage.round(brass,[0,-6,0],.62,.65,12);
    cage.round(charcoal,[0,-14,0],2.7,8,4,still,8);
    paper.oval("#ffcb67",[0,-22,0],[6.5,9,6.5]);
    cage.round(brass,[0,-30,0],6.5,4,3);
    for(let i=0;i<6;i++){
      const a=i*PI/3;
      cage.cord("#75311e",[[4*cos(a),-15,4*sin(a)],[6.1*cos(a),-22,6.1*sin(a)],[4*cos(a),-30,4*sin(a)]],.37);
    }
    cage.round(carmine,[0,-35,0],1.1,2.4,9);
    cage.finish(hanger,bronze,"Lamp cage");paper.finish(hanger,flame,"Amber core");
  }
  root.rotation.y=-.42;
  return {root,anchor:[1445,708],radius:105,pose(t,strength){
    for(const [i,h] of hangers.entries()){
      h.rotation.x=.082*cos(2.12*t+.31*i)+strength*.21*sin(5*t+i);
      h.rotation.z=.087*sin(t*2.17+.3*i)+strength*.27*sin(5.5*t+i*.35);
    }
    glow.value=.33+.043*cos(t*6.3)+strength*.22;
    flame.emissiveIntensity=.82+.085*cos(t*6.3)+strength*1.62;
  }};
}
