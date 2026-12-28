// Root each plume just outside the print in table space. Its flame rises
// toward the camera with an independently curling tip and a shared draft.
// Only public mana colors select this effect. There are no sprite textures.
export const flameProgram = {
  vertexShader: `
    uniform float time,seed,width,depth;
    uniform vec2 room;
    varying vec2 uvFlame;
    varying float phase,strength;
    float hash(float x){return fract(sin(x*73.53+17.07)*411.847);}
    void main(){
      float i=float(gl_InstanceID);
      float side=mod(i,2.)<1.?-1.:1.;
      float r=hash(i+seed*43.);
      float q=hash(i+seed*106.+2.);
      float t=clamp((time-.056*q)/(.62+.3*r),0.,1.);
      float heat=smoothstep(0.,.145,t)*(1.-smoothstep(.29,1.,t));
      strength=heat;
      phase=6.28318*r+seed;
      // Side jets bend away from the text. Rear jets clear the far edge.
      bool rear=i>=10.;
      vec2 foot=rear?vec2((i-12.)*.19,-.524):
        vec2(side*(.506+.032*q),-.43+.194*floor(i*.5)+.04*q);
      if(!rear)strength*=smoothstep(.12,.65,side<0.?room.x:room.y);
      vec3 origin=vec3(foot.x*width,1.6,foot.y*depth);
      vec4 anchor=modelViewMatrix*vec4(origin,1.);
      float h=width*(.22+.36*r)*(.28+.78*heat)*(1.+.097*sin(time*19.+phase));
      float w=width*(.18+.14*q)*(.28+.72*heat);
      anchor.xy+=vec2((uv.x-.5)*w+(rear?.03:side*.18)*uv.y*h,uv.y*h);
      uvFlame=uv;
      gl_Position=projectionMatrix*anchor;
    }`,
  fragmentShader: `
    varying vec2 uvFlame;
    varying float phase,strength;
    uniform float time,amount;
    float rnd(vec2 p){
      vec3 v=fract(p.xyx*vec3(.1031,.11369,.13787));
      v+=dot(v,v.yzx+19.19);
      return fract((v.x+v.y)*v.z);
    }
    float noise(vec2 p){
      vec2 i=floor(p),a=fract(p);a=a*a*(3.-2.*a);
      return mix(mix(rnd(i),rnd(i+vec2(1.,0.)),a.x),
        mix(rnd(i+vec2(0.,1.)),rnd(i+1.),a.x),a.y);
    }
    void main(){
      float y=uvFlame.y;
      float wind=sin(10.*time-y*4.3);
      vec2 flow=vec2((uvFlame.x-.5)*2.4+phase,y*3.3-time*8.5+phase);
      float eddy=noise(flow+vec2(wind*.24,0.))-.5;
      float flicker=noise(2.61*flow+vec2(eddy-.3,time*1.84))-.5;
      float curl=y*(.19*wind+.24*sin(phase+8.*y-13.*time)+.40*eddy);
      float x=abs((uvFlame.x-.5)*2.+curl);
      float fuel=(.74-.81*y)-x*(.72+.44*y)+.49*eddy+.22*flicker;
      float aa=max(fwidth(fuel),.025);
      float body=smoothstep(-.14-aa,.17+aa,fuel);
      float core=smoothstep(.025,.59,fuel-.14*y);
      float rim=smoothstep(-.34,.05,fuel);
      vec3 color=mix(vec3(.62,.027,.003),vec3(1.56,.28,.013),body);
      color=mix(color,vec3(1.58,1.05,.30),core);
      float alpha=(body*.77+rim*.17)*strength*amount;
      alpha*=smoothstep(.0,.16,y)*(1.-smoothstep(.57,.985,y));
      alpha*=1.-smoothstep(.52,.99,abs(uvFlame.x-.5)*2.);
      gl_FragColor=vec4(color,alpha);
      #include <colorspace_fragment>
    }`,
};
