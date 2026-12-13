import { useMemo } from "react";
import { Vector2 } from "three";

// A water film meets the footprint of the lowest slab. Project the plane
// onto the table even while the tap rig pitches and lifts away from it.
const vertex = `
  varying vec2 vUv;
  varying float contact;
  void main(){
    vUv=uv;
    vec4 point=modelMatrix*vec4(position,1.);
    contact=1.-smoothstep(.1,4.5,modelMatrix[3].y);
    point.y=.035;
    gl_Position=projectionMatrix*viewMatrix*point;
  }`;
const fragment = `
  uniform vec2 span;
  uniform float tideTime;
  varying vec2 vUv;
  varying float contact;
  void main(){
    vec2 p=(vUv-.5)*span*1.32;
    float unit=min(span.x,span.y);
    float radius=unit*.064;
    vec2 corner=abs(p)-span*.5+radius;
    float d=(length(max(corner,0.))+min(max(corner.x,corner.y),0.)-radius)/unit;
    vec2 uv=p/unit;
    float wave=.70*sin(dot(uv,vec2(7.2,-4.5))+tideTime)
      +.25*cos(dot(uv,vec2(15.,8.3))-tideTime*2.)
      +.15*sin(uv.x*uv.y*53.+tideTime);
    float glint=smoothstep(-.8,1.,wave+.20*sin(dot(uv,vec2(6.,12.))-tideTime));
    float bevel=.013+.005*wave;
    float aa=clamp(fwidth(d),.002,.02);
    float rim=1.-smoothstep(.002,.009+aa,abs(d-bevel));
    float sheen=exp(-max(0.,d)*26.)*(.24+glint*.27);
    float reflection=rim*glint*.115;
    gl_FragColor=vec4(mix(vec3(.008,.047,.07),vec3(.17,.56,.66),glint*.07+rim*glint*.42),
      min(1.,sheen+reflection)*contact);
    #include <colorspace_fragment>
  }`;

export function WaterContact({width,length,layers,time}:{
  width:number; length:number; layers:number; time:{value:number};
}) {
  const uniforms=useMemo(()=>({span:{value:new Vector2(width,length)},tideTime:time}),[width,length,time]);
  return <mesh position={[-2*(layers-1),0,1.8*(layers-1)]} rotation={[-Math.PI/2,0,0]} raycast={()=>undefined}>
    <planeGeometry args={[width*1.32,length*1.32]}/>
    <shaderMaterial transparent depthWrite={false} uniforms={uniforms} vertexShader={vertex} fragmentShader={fragment}/>
  </mesh>;
}
