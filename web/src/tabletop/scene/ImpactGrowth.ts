import { BufferGeometry, Color, Float32BufferAttribute } from "three";
import { hash, rad } from "./atlas/motionMath.ts";

type Point = [number, number];
const offset = ([x,y]: Point, a:number, distance:number):Point =>
 [x+distance*Math.cos(a),y+distance*Math.sin(a)];

// One low relief mesh underneath the cards. A leaf unfolds along the midrib,
// revealing the seam and lighter upper blade before its buds appear.
export const growthProgram = {
 vertexShader:`
 attribute vec3 sprout;
 attribute vec3 pigment;
 varying vec3 rgb;
 uniform float time;
 void main(){
   float born=sprout.z;
   float open=smoothstep(born,born+.102,time);
   float release=smoothstep(.64+born*.28,1.+born*.035,time);
   vec2 p=mix(sprout.xy,position.xz,open*(1.-.92*release*release));
   p.y+=.006*sin(p.x*16.+time*10.+born*5.)*open;
   rgb=pigment*(.76+.32*open+.38*exp(-abs(time-born-.09)*12.));
   gl_Position=projectionMatrix*modelViewMatrix*vec4(p.x,position.y,p.y,1.);
 }`,
 fragmentShader:`
 uniform float time;varying vec3 rgb;
 void main(){
   gl_FragColor=vec4(rgb,1.-smoothstep(.73,1.,time));
   #include <colorspace_fragment>
 }`
};

export function growIvy(seed:number,aspect:number,mixed:boolean){
 const xyz:number[]=[],origins:number[]=[],colors:number[]=[];
 const paint=new Color();
 let origin:Point=[0,0],start=0,level=.001;
 const vertex=(p:Point,col:string)=>{
   xyz.push(p[0],level,p[1]);
   origins.push(...origin,start);
   paint.set(col);colors.push(paint.r,paint.g,paint.b);
 };
 const tri=(a:Point,b:Point,c:Point,ca:string,cb=ca,cc=ca)=>{
   vertex(a,ca);vertex(b,cb);vertex(c,cc);
 };
 function stem(a:Point,b:Point,w:number,base:string,shine:string){
   const theta=Math.atan2(b[1]-a[1],b[0]-a[0])+Math.PI*.5;
   const l=offset(a,theta,w),r=offset(a,theta,-w),v=offset(b,theta,w*.87),u=offset(b,theta,-w*.87);
   tri(l,r,u,shine,base,base);tri(l,u,v,shine,base,shine);
 }
 function blade(node:Point,angle:number,len:number,t:number,k:number){
   level=.002;origin=node;start=t;
   const tip=offset(node,angle,len),mid=offset(node,angle,len*.44);
   const a=offset(mid,angle+1.47,len*.25),b=offset(mid,angle-1.36,len*.24);
   const top=k>.65?"#badd50":k>.3?"#87c847":"#4dbe69";
   const dark=k>.65?"#47721f":"#12462a";
   tri(node,mid,a,"#103f18",top,"#578e27");
   tri(a,mid,tip,"#578e27",top,"#ddf787");
   tri(node,mid,b,"#13371b","#538b20",dark);
   tri(b,mid,tip,dark,"#639731",top);
   stem(node,tip,.0028,"#a7ce48","#eff595");
 }
 // Staggered fans around four sides, with roots tucked below the print.
 for(let i=0;i<18;i++){
   const p=hash(seed+i*97),q=hash(seed+i*121);
   const theta=rad*(i+q*.47)/18;
   const r=.467/Math.max(Math.abs(Math.cos(theta)),Math.abs(Math.sin(theta))/aspect);
   const base=offset([0,0],theta,r);
   const span=(mixed?.62:1)*(.31+.22*p);
   const turn=i%2?1:-1;
   let at=base;
   for(let s=1;s<=16;s++){
     const f=s/16;
     const a=theta+turn*(.12+1.16*f+1.65*f**4+.28*Math.sin(f*7.+p*4));
     const next=offset(at,a,span/16);
     origin=base;start=.012+.04*q+f*.25;level=.001;
     stem(at,next,.013*(1-.71*f),"#313a13","#c0b848");
     if(s===5||s===9||s===13){
       const side=s===9?turn:-turn;
       const fork=a+side*1.11;
       const joint=offset(next,fork,span*.126);
       const born=start+.02;
       stem(next,joint,.006,"#526818","#c7d660");
       blade(next,a-side*.88,span*(.35-.14*f),born,q);
       blade(joint,fork+.45,span*.21,born+.033,p);
       blade(joint,fork-.54,span*.18,born+.044,q);
     }
     if(s===16){
       blade(next,a,span*.163,.31+.07*p,p);
       if(q>.31){
         origin=next;start=.37+.064*p;
         for(let k=0;k<6;k++){
           const phi=k*rad/6;
           tri(next,offset(next,phi,span*.068),offset(next,phi+rad/6,span*.068),"#fffacb","#f9ce44","#ffe696");
         }
       }
     }
     at=next;
   }
 }
 const geo=new BufferGeometry();
 for(const [name,values] of [["position",xyz],["sprout",origins],["pigment",colors]] as const)
   geo.setAttribute(name,new Float32BufferAttribute(values,3));
 return geo;
}

// Broken cedar profile. Outer bark and exposed pale fibres are separate
// longitudinal facets. A pair of these initially travels as a single piece.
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
