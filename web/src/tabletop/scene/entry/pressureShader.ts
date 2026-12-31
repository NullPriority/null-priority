import { guildAllies } from "./guildAllies.ts";
import { guildRivals } from "./guildRivals.ts";
import { shardFlow } from "./shardFlow.ts";
import { clanFlow } from "./clanFlow.ts";
import { confluenceFlow } from "./confluenceFlow.ts";
import { elementalFlow } from "./elementalFlow.ts";

export const pressureShader = {
  vertexShader:`
    attribute vec4 pulse;
    uniform float time, seed, aspect, mass, mirror;
    uniform vec2 space;
    uniform vec4 flow, substance;
    varying vec3 local, uvw;
    varying vec2 shape;
    void main(){
      float a=pulse.x, s=pulse.y, u=position.y;
      float t=clamp((time-pulse.w*.19)/.96,0.,1.);
      float burst=1.-pow(1.-t,5.);
      float ebb=smoothstep(.46,1.,t);
      // Radius only ever increases along a ray. Bending each successive
      // ring by a different angle can fold translucent faces across one
      // another, producing sharp triangles at the crest. Circulation now
      // lives in the moving material and in a single rigid lean per ray.
      vec2 ray=vec2(cos(a),sin(a));
      float initial=.456/max(abs(ray.x),abs(ray.y));
      float rounded=.54/pow(dot(ray*ray,ray*ray),.25);
      float gust=.069*sin(flow.w*a+seed*13.-t*6.3)+.032*sin(13.*a+seed-t*4.1);
      float reach=(.14+.74*s+gust)*flow.z*(.66+.56*mass)*burst*(1.-.18*ebb);
      float extent=max(.096,rounded+reach-initial);
      float room=ray.x*mirror<0.?space.x:space.y;
      float shared=(1.-room)*(1.-smoothstep(.32,.74,abs(ray.y)));
      float span=extent*(1.-.78*shared);
      float r=initial+span*u;
      vec2 localXZ=ray*r*vec2(mirror,aspect);
      float pressure=sin(3.14159*pow(t,.62));
      float crest=.62+.058*sin(4.*a+seed);
      float height=flow.y*pressure*min(span,.74)*(.24+.54*s+.28*pulse.z);
      height*=smoothstep(.06,crest,u)*(1.-smoothstep(crest,1.,u));
      height*=.78+.19*sin(a*flow.w-t*4.8);
      height+=.009;
      local=vec3(localXZ.x,height,localXZ.y);
      uvw=vec3(a,u,t);
      shape=vec2(s,pressure);
      // Keep the surface's actual depth, but ease the apparent rise on
      // foreshortened jets so the far slope cannot hide the near slope.
      vec4 raised=projectionMatrix*modelViewMatrix*vec4(local,1.);
      vec4 floorPos=projectionMatrix*modelViewMatrix*vec4(local.x,.009,local.z,1.);
      raised.xy=mix(floorPos.xy*(raised.w/floorPos.w),raised.xy,.30);
      gl_Position=raised;
    }`,
  fragmentShader:`
    varying vec3 local, uvw;
    varying vec2 shape;
    uniform float time,seed,aspect,mass,mirror,prismatic,variant;
    uniform vec2 space;
    uniform vec4 flow,substance;
    uniform vec3 shadowInk,bodyInk,edgeInk,hotInk;
    float hash(vec2 p) {
      vec3 q=fract(p.xyx*vec3(.1031,.11369,.13787));
      q+=dot(q,q.yzx+19.19);
      return fract((q.x+q.y)*q.z);
    }
    float noise(vec2 p) {
      vec2 i=floor(p),v=fract(p);v=v*v*(3.-2.*v);
      return mix(mix(hash(i),hash(i+vec2(1.,0.)),v.x),mix(hash(i+vec2(0.,1.)),hash(i+1.),v.x),v.y);
    }
    float ridge(float x,float w) {return exp(-abs(x)/max(.004,w));}
    float filament(vec2 x) {
      // Cellular fronts meet like veins in the soil. Curl the domain so
      // their boundaries bend beneath the expanding stain.
      vec2 i=floor(x),f=fract(x);
      float a=4.,b=4.;
      for(int j=0;j<9;j++){
        vec2 d=vec2(float(j-3*(j/3)),float(j/3))-1.;
        vec2 q=d+.19+.62*vec2(hash(i+d),hash(37.2+i+d))-f;
        float s=dot(q,q);
        b=min(b,max(a,s));a=min(s,a);
      }
      return b-a;
    }
    void main(){
      float t=uvw.z, a=uvw.x, u=uvw.y, s=shape.x;
      vec2 dir=vec2(cos(a),sin(a));
      vec2 p=local.xz*vec2(mirror,1.);
      vec2 tang=vec2(-dir.y,dir.x);
      vec2 q=p*3.1-t*dir*(1.9+flow.z)+t*tang*flow.x*1.65+seed*8.;
      float slow=noise(q*.68);
      float eddy=noise(q*1.72+vec2(slow,-slow)*2.);
      float grain=noise(q*4.63+vec2(eddy,slow)*2.16);
      float fine=noise(q*10.3+grain);
      // Extra high-frequency detail only when the footprint resolves it.
      // This keeps highlights fine on desktop and stable on distant seats.
      vec2 detailUV=q*18.6+vec2(fine,grain);
      float detailGate=1.-smoothstep(.46,1.14,max(fwidth(detailUV.x),fwidth(detailUV.y)));
      float fleck=(noise(detailUV)-.5)*detailGate;
      float cloud=.49*slow+.27*eddy+.18*grain+.06*fine;
      float wrinkle=(eddy-.5)*.28+(grain-.5)*.135+(fine-.5)*.066;
      float wave=u+wrinkle+.017*fleck;
      float head=.69+.08*sin(a*flow.w+t*7.)+.065*(s-.5);
      float light=ridge(wave-head,.036+.03*substance.z);
      float vein=0.;
      if(substance.y>.1) {
        vec2 earth=p*(3.9+1.9*substance.y)+vec2(eddy,slow)*.87+seed;
        float gap=filament(earth);
        float aa=min(.13,max(.012,fwidth(gap)));
        vein=1.-smoothstep(.015,.039+aa,gap);
      }
      float arch=smoothstep(.02,.23,u)*(1.-smoothstep(.61,.995,u));
      float erosion=cloud*.64+.38*s+.19*grain+.08*sin(6.*a+seed*41.);
      float coverage=smoothstep(.42,.82,erosion);
      float age=smoothstep(.42,1.,t);
      float surface=1.-smoothstep(.12,.67,age-.48*(cloud-.5));
      float heat=substance.w*smoothstep(.39,.79,grain*.6+eddy*.66);
      float current=.5+.5*sin(wave*19.+eddy*6.-t*8.);
      float luster=pow(current,4.)*(.21+.78*substance.z);
      float sparkle=smoothstep(.8,.98,fine)*smoothstep(.4,.66,grain);
      vec3 crest=edgeInk;
      if(prismatic>.5){
        vec3 spectral=.52+.48*cos(vec3(0.,2.75,4.57)+a*1.86+u*2.-4.*t);
        crest=mix(crest,spectral*spectral*1.4,.91);
      }
      float smoke=substance.x*ridge(wave-.39,.23);
      vec3 color=mix(shadowInk,bodyInk,smoothstep(.18,.73,cloud+.18*sin(a*3.)));
      color+=crest*(.14+.49*light+.53*heat+.53*luster+vein*.72*substance.y);
      color+=hotInk*(light*.52+sparkle*.51+pow(max(0.,.45*light+.54*luster),4.));
      float density=1.;
      if(variant<5.5){
        ${guildAllies}
      } else if(variant<10.5) {
        ${guildRivals}
      } else if(variant<15.5) {
        ${shardFlow}
      } else if(variant<20.5) {
        ${clanFlow}
      } else if(variant<26.5) {
        ${confluenceFlow}
      } else {
        ${elementalFlow}
      }
      float edgeDetail=abs(fleck)*(.11+.18*light);
      color*=.92+edgeDetail+fleck*.21;
      color+=hotInk*smoothstep(.24,.45,fleck)*(.12+.15*light);
      float clear=max(abs(local.x)-.5,abs(local.z)-aspect*.5);
      float guard=smoothstep(-.045,.025,clear);
      float room=local.x<0.?space.x:space.y;
      float occupied=(1.-smoothstep(.34,.87,room))*(1.-smoothstep(.45,.59,abs(local.z)/aspect));
      guard*=1.-occupied*smoothstep(.5,.60,abs(local.x));
      float dissolve=1.-smoothstep(.39,.84,age+.3*(u-.5)-.53*(grain-.5));
      float present=smoothstep(.05,.47,s+.15*cloud-.074);
      float gaps=mix(.06,1.,coverage)*(.29+.71*present);
      // Fade grazing fragments where a pixel spans a meaningful part
      // of the wave. Keep the boundary soft even on a distant seat.
      float footprint=max(.0001,fwidth(u));
      float alpha=arch*gaps*(.88+.38*coverage+.18*smoke)*density;
      alpha*=1.-smoothstep(.12,.52,footprint);
      alpha*=guard*surface*dissolve*smoothstep(.005,.098,t)*(1.-smoothstep(.79,.98,t));
      gl_FragColor=vec4(color,clamp(alpha,0.,.96));
      #include <colorspace_fragment>
    }`,
};
