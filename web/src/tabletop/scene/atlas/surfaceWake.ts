import type {World} from "../worlds";
import {waterTrail} from "./moonSkip";

// Height offsets are cut into the original tessellated surface. The high
// side of a wave never rises above the playing plane. Cards stay seated,
// and the undisturbed side samples exactly the original material.
export const surfaces:Partial<Record<World,number>>={
  dune:1,tide:2,lido:2,jade:2,reef:2,paper:2,glacier:3,forge:4,
  eclipse:5,storm:7,crypt:8,
};
export const deformation=`
  uniform vec3 uWake;
  uniform float uSurface;
  uniform float uDepth;
  uniform float uRimPhase;
  uniform float uWater;
  // The shoreline receives the full swell. A narrow central band moves
  // only enough to change its normals. Motion stays below the contact plane.
  vec3 swell(vec2 uv){
    vec2 q=vec2(uv.x*1.6,uv.y);
    float first=dot(q,vec2(37.,52.))+uRimPhase*1.74;
    float second=dot(q,vec2(-59.,24.))-uRimPhase*1.16;
    float tide=.00029+.00148*smoothstep(.25,.46,abs(uv.x-.5)+.096*(1.-uv.y));
    float h=1.1+.71*sin(first)+.33*cos(second);
    vec2 gradient=.71*cos(first)*vec2(37.,52.)-.33*sin(second)*vec2(-59.,24.);
    return vec3(gradient,h)*tide;
  }
  varying vec3 vSlope;
  ${waterTrail}
  float surfaceDepth(vec2 q, float f, float age){
    float energy=sin(3.14159*age)*pow(1.-smoothstep(.035,.16,f),2.);
    float s=q.x+.24*q.y;
    float crossGrain=sin(52.*q.y+8.*q.x+age*4.);
    float front=132.*s-12.*age+crossGrain;
    float displacement=0.;
    if(uSurface<1.5){
      // Windward slopes lift slowly and spill into a steep lee.
      displacement=.54+.35*sin(front)+.15*sin(2.*front+1.57);
    }else if(uSurface<2.5){
      float wave=length(q+vec2(.02*age,-.01*age))*142.-17.*age;
      displacement=.58+.32*sin(wave+.4*crossGrain)+.1*cos(front);
    }else if(uSurface<3.5){
      float plane=abs(q.y+.69*q.x);
      displacement=max(0.,.83-8.*plane)*smoothstep(.005,.017,plane);
    }else if(uSurface<4.5){
      float fault=abs(q.y+.4*q.x+.006*sin(177.*s));
      displacement=.96*exp(-fault*76.);
    }else if(uSurface<5.5){
      displacement=1.3*exp(-f*19.);
    }else if(uSurface<7.5){
      displacement=.27*exp(-abs(crossGrain+sin(147.*q.x)));
    }else{
      displacement=.29+.28*sin(66.*f-13.*age);
    }
    return max(0.,displacement)*energy*.016;
  }
  // One initialized result keeps the translated HLSL return value defined
  // even when the surface is idle or the sample is outside the wake.
  float depression(vec2 uv){
    float depth=0.;
    float age=uWake.z;
    vec2 delta=uv-uWake.xy;
    if(uPool.x>0.){
      depth=skips(delta,age,false);
    }else{
      vec2 q=delta*vec2(1.6,1.);
      float f=length(q);
      if(age<1. && f<=.16 && uSurface>=.5) depth=surfaceDepth(q,f,age);
    }
    return depth;
  }
`;

// Evaluate slopes in the local basis before rotating this XY plane to XZ.
export const slope=`
  #include <beginnormal_vertex>
  vSlope=vec3(0.);
  if(uWake.z<1. && uSurface>.5 && (uPool.x>0. || distance(uv,uWake.xy)<.17)){
    vec2 stepUV=uPool.x>0. ? vec2(3.5)/abs(uPool.xy) : vec2(.003,.0048);
    float h=depression(uv);
    vSlope=vec3((depression(uv+vec2(stepUV.x,0.))-h)/.0048,
      (depression(uv+vec2(0.,stepUV.y))-h)/.0048,h);
  }
  if(uWater>.5)vSlope+=swell(uv);
  if(vSlope.z>0.)objectNormal=normalize(objectNormal+vec3(vSlope.xy*.69,0.));
`;
export const refract=`
  if(vSlope.z>0.){
    float crest=max(.0,dot(vSlope.xy,vec2(.54,.77)));
    vec3 caustic=uHue;
    if(uSurface<1.5)caustic=vec3(1.,.58,.21);
    else if(uSurface<2.5)caustic=vec3(.28,.74,.85);
    totalEmissiveRadiance+=caustic*.22*crest*crest;
    diffuseColor.rgb*=1.-vSlope.z*23.;
  }
`;
