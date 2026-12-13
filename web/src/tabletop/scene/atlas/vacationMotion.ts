import type {Motion} from "./WorldMoment";
import {ease,rad} from "./motionMath";

export function vacation({stage,world,t,rare,light,gold}:Motion){
  const {shadow,compose,part,halo}=stage;
  const {sin,cos,PI}=Math;
  const w=t*rad;
  if(world==="transit"){
    const r=rare?36:30;
    compose(0,29,0,w*.11,1,()=>{
      part("pearl",0,0,0,r,r,r,rare?"#579be5":"#9065cf");
      for(let i=0;i<5;i++)halo(0,0,0,42+i*3,i%2?light:gold,.3,.31);
      for(let i=0;i<23;i++){
        const a=w*(1.08+i*.012)+i*.295;
        part("prism",48*cos(a),-14*sin(a),45*sin(a),2,1.35,1.56,"#c2b9d3",a);
      }
      const a=2*w;
      part("pearl",72*cos(a),16*sin(a),60*sin(a),8,8,8,"#fff0d6");
      for(let i=1;i<18;i++){
        const u=a-i*.045,d=3.7*(1-i/18);
        part("light",72*cos(u),16*sin(u),60*sin(u),d,d,d,gold);
      }
    },.28,cos(w)*.07);
    return;
  }
  // Bronze lilies lift from a submerged alabaster well. Each outlet has
  // its own gravity-driven arc, with a traveling highlight on the stream.
  const pressure=ease(t/.28)*(1-ease((t-.73)/.27));
  shadow(1,1,46,34);
  for(const radius of [21,32,38,41]){
    halo(0,2,0,radius,radius===38?"#734330":"#e0bf79");
  }
  for(let i=0;i<8;i++){
    const a=i*PI/4,tilt=.58+.14*sin(2*w+i);
    compose(0,4,0,a,1,()=>{
      part("prism",21,3,0,18,6,8.7,"#d0cdc2",0,0,tilt*.54);
      part("prism",21,6,0,17,4,7.4,"#926043",0,0,tilt*.62);
      part("prism",22,9,0,16.5,2.8,6.2,"#f9dfa8",0,0,tilt*.85);
      part("pearl",31,16,0,3.1,4,3.1,"#185b59");
      part("light",32,18,1,1.4,1.7,1.4,light);
      for(let k=0;k<10;k++){
        const u=(k/10+t*(rare?4:3)+i*.17)%1;
        const x=31+28*u+3*pressure,y=16*(1-u)+pressure*4*u*(1-u)*(24+3*cos(a*3));
        const s=(1-u*.52)*1.7;
        part("light",x,y,0,s,s*1.37,s,k%3?"#91f7f3":"#f7fffd");
      }
    });
  }
  const top=39+34*pressure+3.5*sin(w*2);
  part("prism",0,top*.42,0,8,top*.58,8,"#44c2c0",w);
  compose(0,top,0,w*.65,1,()=>{
    part("prism",0,0,0,11,20,11,rare?"#daa862":"#228e94");
    part("prism",1,2,1,8,16,8,"#86fcda");
    halo(0,0,0,16,gold,w,.67);
    halo(0,0,0,18,gold,w+.73,-.82);
    part("light",0,15,0,2,5,2,"#ffffff");
  });
}
