import { BufferGeometry, Color, Float32BufferAttribute } from "three";

// Color combinations share one cached program, but have distinct topology,
// palette, launch positions, wind and reveal times. No per-vertex CPU updates.
export const growthProgram = {
 vertexShader: `
  attribute vec3 sprout, pigment, clock;
  uniform float time, seed, aspect, pressure, mirror, mass, steel;
  uniform vec2 space;
  varying vec3 rgb, local;
  varying float opacity;
  void main(){
    float t=clamp((time-clock.x)/clock.y,0.,1.);
    float growth=1.-pow(1.-t,2.3);
    float fall=smoothstep(.59+clock.x*.26,1.,time);
    float surge=sin(3.14159*t)*.115;
    vec3 p=mix(sprout,position,growth*(1.-fall*.22)+surge);
    p.x*=mirror;
    // Heavy prints throw the material farther. The metal teeth kick
    // a second time as the rack engages.
    float kick=steel*smoothstep(.58,.71,mass)*sin(3.14159*clamp((time-.29)/.24,0.,1.));
    float throwScale=.52+.55*mass+.13*kick;
    vec2 rim=vec2(.5,aspect*.5);
    p.xz=clamp(p.xz,-rim,rim)+(p.xz-clamp(p.xz,-rim,rim))*throwScale;
    p.y*=.70+.46*mass+.37*kick;
    float wind=sin(seed*9.43+p.x*3.52+time*6.71)+.38*sin(p.z*7.-time*11.);
    float loose=clamp(length(p.xz-sprout.xz*vec2(mirror,1.))+p.y*.82,0.,1.);
    float lift=clock.z*4.*t*(1.-t) + .047*loose*sin(4.9*t+time*7.)*(1.-fall);
    p.y+=lift+loose*(.042*wind+fall*.14);
    p.x+=loose*(.032*wind+fall*.09);
    p.z+=loose*.022*cos(time*6.+p.x*4.2);
    float room=mix(space.x,space.y,step(0.,p.x));
    float beyond=max(abs(p.x)-.49,0.);
    float side=1.-smoothstep(.42*aspect,.61*aspect,abs(p.z));
    float displaced=beyond*(1.-room)*side;
    p.x-=sign(p.x)*displaced;
    p.y+=displaced*.67;
    p.z+=displaced*.53*sign(p.z+.01);
    float guard=1.-(1.-smoothstep(.35,.95,room))*side*smoothstep(.48,.64,abs(p.x));
    p.xz+=normalize(p.xz+vec2(.0001))*(pressure-1.)*.11*loose;
    float clearance=max(abs(p.x)-.5,abs(p.z)-aspect*.5);
    float contact=smoothstep(0.,.18,t);
    float spark=exp(-20.25*(t-.64)*(t-.64));
    rgb=pigment*(1.+.39*spark)+vec3(.13,.115,.08)*spark;
    opacity=contact*(1.-fall)*smoothstep(-.13,.021,clearance)*guard;
    local=p;
    gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
  }`,
 fragmentShader: `
  uniform float aspect;
  uniform vec2 space;
  varying vec3 rgb, local;
  varying float opacity;
  void main(){
    vec3 n=cross(dFdx(local),dFdy(local));
    n/=max(length(n),.0000001);
    float side=abs(dot(n,normalize(vec3(-.32,.82,.41))));
    float fresnel=pow(1.-abs(n.y),3.);
    float tip=pow(max(0.,side),5.);
    vec3 c=rgb*(.66+.51*side+.27*tip)+vec3(.061,.077,.093)*fresnel;
    float lip=max(abs(local.x)-.51,abs(local.z)-aspect*.51);
    float room=local.x>0.?space.y:space.x;
    float sideCover=(1.-smoothstep(.29,.91,room))*(1.-smoothstep(.44,.63,abs(local.z)/aspect));
    float mask=(1.-sideCover*smoothstep(.495,.585,abs(local.x)))*smoothstep(-.027,.036,lip);
    gl_FragColor=vec4(c,opacity*mask);
    #include <colorspace_fragment>
  }`,
};

// Tapered bark fragments under the growing green branches.
export function cedarChip(){
 const geo=new BufferGeometry(),xyz:number[]=[],colors:number[]=[];
 const cuts=[[-.92,-.25,-.4],[-1.17,-.13,-.13],[-1,.21,.06],[-.81,.24,.39],[-.91,-.25,.31]];
 const ends=[[.84,-.26,-.28],[1.,-.16,-.17],[.78,.15,.04],[1.28,.19,.31],[.76,-.26,.27]];
 const palette=["#643413","#bb6c2f","#f3b875","#9f5329","#72331b"];
 const face=(a:number[],b:number[],c:number[],tone:string)=>{
   xyz.push(...a,...b,...c);
   const pigment=new Color(tone);
   for(let k=0;k<3;k++)colors.push(pigment.r,pigment.g,pigment.b);
 };
 for(let i=0;i<5;i++){
   const n=(i+1)%5;
   face(cuts[i],ends[i],ends[n],palette[i]);
   face(cuts[i],ends[n],cuts[n],palette[i]);
   face(cuts[i],cuts[n],[-1.06,0,0],"#ffc772");
   face(ends[i],ends[n],[.97,0,0],"#e9a452");
 }
 geo.setAttribute("position",new Float32BufferAttribute(xyz,3));
 geo.setAttribute("color",new Float32BufferAttribute(colors,3));
 geo.computeVertexNormals();
 return geo;
}
