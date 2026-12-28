// Violet swamp lights climb out of a dark pool. Each plume starts on the
// exposed rim of the card and meanders upward as the light gutters out.
export const mistProgram = {
  vertexShader: `
    uniform float time,seed,width,depth,mirror;
    uniform vec2 room;
    varying vec2 xy;
    varying float haze,phase,dance;
    float rnd(float i){return fract(sin(72.1*i+seed*91.)*1731.817);}
    void main(){
      float i=float(gl_InstanceID);
      float side=mod(i,2.)<1.?-1.:1.;
      float r=rnd(i), q=rnd(i+41.);
      float life=clamp((time-.16*q)/(.68+.23*r),0.,1.);
      haze=smoothstep(0.,.11,life)*(1.-smoothstep(.42,.98,life));
      dance=life;
      phase=r*6.28318;
      vec2 rim=i<8.?vec2(side*(.556+.081*r),-.43+.244*floor(i*.5)+.04*q)
                      :vec2((i-9.5)*.29,-.56);
      float lead=1.-step(.5,i);
      rim=mix(rim,vec2(.73,.26),lead);
      rim.x*=mirror;
      float space=rim.x>0.?room.y:room.x;
      if(i<8.){
        // The foreground lip sits below printed stats. A shared edge
        // vents upward from the far lip, clear of all neighboring prints.
        float roominess=smoothstep(.28,.91,space);
        rim=mix(vec2(.39*sin(2.42*i+seed),-.54-.085*r),rim,roominess);
        haze*=mix(.47,1.,roominess);
      }
      vec4 anchor=modelViewMatrix*vec4(rim.x*width,2.,rim.y*depth,1.);
      haze*=mix(.66,1.51,lead)*mix(.68,1.,space);
      // Moving the quad's centre in view space keeps the mist upright
      // across the near and far banks of the perspective table.
      float w=width*(.27+.18*q+.26*lead);
      float h=width*(.38+.43*r+.52*lead)*(.48+.52*smoothstep(0.,.36,life));
      anchor.xy+=vec2((uv.x-.5)*w+sin(phase+life*5.)*.13*h*uv.y,uv.y*h);
      xy=uv;
      gl_Position=projectionMatrix*anchor;
    }`,
  fragmentShader: `
    varying vec2 xy;
    varying float haze,phase,dance;
    uniform float amount;
    void main(){
      vec2 p=vec2(2.*xy.x-1.,xy.y);
      float y=p.y;
      float drift=.31*sin(9.*y-5.*dance+phase)+.12*sin(14.*y-6.*dance+phase);
      float hazeEdge=sin(15.*y+4.*p.x+phase-6.*dance);
      float wick=p.x-drift;
      float plume=exp(-4.8*wick*wick)*(1.-smoothstep(.37,.99,y))*(.93+.15*hazeEdge);
      float vein=exp(-44.*wick*wick)*(.4+.6*sin(y*9.-dance*13.+phase));
      float rise=.15+.53*dance+.06*sin(phase+dance*7.);
      vec2 orb=vec2(wick*.91,(y-rise)*2.86);
      float r=length(orb);
      float core=1.-smoothstep(.012,.105+fwidth(r),r);
      float aura=exp(-5.2*r);
      float flash=.7+.3*cos(10.*dance+phase);
      vec3 color=mix(vec3(.002,.001,.009),vec3(.093,.016,.146),plume*.81+vein*.19);
      color+=vec3(.23,.085,.60)*aura*flash+vec3(.45,1.04,.87)*core;
      float body=.84*plume+.28*vein+.74*aura+.41*core;
      float alpha=haze*amount*smoothstep(.0,.13,y)*(1.-smoothstep(.58,.98,abs(p.x)))*(1.-smoothstep(.73,.99,y));
      gl_FragColor=vec4(color,clamp(body,0.,1.)*alpha);
      #include <colorspace_fragment>
    }`,
};
