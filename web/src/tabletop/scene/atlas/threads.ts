import { BufferAttribute, BufferGeometry, Color, DynamicDrawUsage, Vector3 } from "three";

// An indexed strip follows each path in world space. The luminous front, wake
// and evaporation all use the shared table clock. One batch per gesture,
// including the rare variants. No new paths or GPU buffers on a frame.
export type Point = [number,number,number];
export type Curve = (u:number)=>Point;
type Stroke = {
  ink:string; width:number; start?:number; span?:number;
  continuous?:boolean; tail?:number; gain?:number; steps?:number;
};

export const floorDepth=`
  vec3 ray=isOrthographic ? -vec3(viewMatrix[0][2],viewMatrix[1][2],viewMatrix[2][2]) : p-cameraPosition;
  p+=ray*((.12+clamp(p.y,0.,120.)*.003-p.y)/ray.y);
  gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
`;

export const vertexShader=`
attribute vec4 track;
attribute vec4 glow;
varying vec4 vTrack;
varying vec4 vGlow;
void main(){
  vTrack=track;
  vGlow=glow;
  // Use the real elevated path for projection, but take depth at the
  // intersection of that camera ray with the table. Even a high arc is
  // hidden by every opaque card and figure, including in orthographic view.
  vec3 p=(modelMatrix*vec4(position,1.)).xyz;
${floorDepth}
}`;
export const fragmentShader=`
uniform float time;
varying vec4 vTrack;
varying vec4 vGlow;
void main(){
  float u=clamp((time-vTrack.z)/vTrack.w,0.,1.);
  float front=u*(1.+vGlow.w);
  float gap=(front-vTrack.y)/vGlow.w;
  float ink=smoothstep(0.,.10,gap)*(1.-smoothstep(.12,1.,gap));
  float r=abs(vTrack.x);
  float edge=exp(-r*r*5.);
  float core=exp(-r*r*73.);
  vec3 light=mix(vGlow.rgb,vec3(1.),.44*core);
  float tip=1.-smoothstep(.01,.32,gap);
  float fade=smoothstep(.0,.08,u)*(1.-smoothstep(.78,1.,u));
  gl_FragColor=vec4(light,(.78*core+.25*edge)*ink*(.61+.56*tip)*fade);
  #include <colorspace_fragment>
}`;

export function threads(){
  const cap=2560, geometry=new BufferGeometry();
  const attr=(name:string,n:number)=>{
    const a=new BufferAttribute(new Float32Array(cap*n),n).setUsage(DynamicDrawUsage);
    geometry.setAttribute(name,a);
    return a;
  };
  const position=attr("position",3), track=attr("track",4), glow=attr("glow",4);
  const faces=new BufferAttribute(new Uint16Array(cap*3),1).setUsage(DynamicDrawUsage);
  geometry.setIndex(faces);
  const color=new Color(), prior=new Vector3();
  let vertices=0,indices=0;
  function trace(curve:Curve,{ink,width,start=0,span=1,tail=.43,gain=1,steps=20,continuous=false}:Stroke){
    if(vertices+2*(steps+1)>cap)throw new RangeError("Atmosphere path budget exceeded");
    color.set(ink).multiplyScalar(gain);
    const w=width*3;
    const at=curve(0);
    let next=at;
    prior.set(...at);
    for(let i=0;i<=steps;i++){
      const u=i/steps;
      const [x,y,z]=next;
      if(i<steps)next=curve((i+1)/steps);
      const dx=next[0]-prior.x,dz=next[2]-prior.z;
      const length=Math.hypot(dx,dz);
      const radius=continuous?w:w*(.36+.64*Math.sin(Math.PI*u)**.6);
      const nx=length>1e-4 ? -dz/length : 1;
      const nz=length>1e-4 ? dx/length : 0;
      if(i){
        const n=vertices;
        faces.array.set([n-2,n-1,n,n,n-1,n+1],indices);
        indices+=6;
      }
      for(let side=-1;side<=1;side+=2){
        position.setXYZ(vertices,x+side*radius*nx,y,z+side*radius*nz);
        track.setXYZW(vertices,side,u,start,span);
        glow.setXYZW(vertices++,color.r,color.g,color.b,tail);
      }
      prior.set(x,y,z);
    }
  }
  function flush(){
    geometry.setDrawRange(0,indices);
    for(const attribute of [position,track,glow,faces]){
      attribute.clearUpdateRanges();
      attribute.addUpdateRange(0,attribute===faces ? indices : vertices*attribute.itemSize);
      attribute.needsUpdate=true;
    }
    indices=vertices=0;
  }
  return {geometry,trace,flush};
}
export type Trace = ReturnType<typeof threads>["trace"];
