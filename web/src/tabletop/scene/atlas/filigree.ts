import {BufferGeometry,Color,Float32BufferAttribute} from "three";
import type {World} from "../worlds";
import type {XY} from "./dais";
import {beds} from "./substrate";

// One batch of actual cut metal. A narrow burnished crown and dark, steep
// shoulders create the return seen at the table's low viewing angle.
// Even the highest part of a rail sits below the playable surface.
export function filigree(world:World,width:number,depth:number){
  const {metal}=beds[world];
  const points:number[]=[],colors:number[]=[],indices:number[]=[];
  const {cos,sin,PI,max,abs}=Math;
  const tau=2*PI, finish=new Color(metal);
  const accent=finish.clone().lerp(new Color("#72c1b0"),.54);
  const size=Math.min(width/1600,depth/1000);
  function band(path:XY[],span:number,strength=.58,tint=finish,falloff=0){
    let first=points.length/3;
    for(let i=0;i<path.length;i++){
      const [x,z]=path[i];
      const [x0,z0]=path[i?i-1:i],[x1,z1]=path[i+1]??path[i];
      const a=x1-x0,b=z1-z0,l=max(.00001,Math.hypot(a,b));
      const taper=1-falloff*Math.pow(abs(i/(path.length-1)-.5)*2,2);
      for(const [k,y,s] of [[-1,-3.2,.17],[-.77,-.7,.42],[-.35,-.19,.97],[.47,-.24,.86],[1,-3,.24]]){
        const r=.5*span*taper*k/l;
        points.push((x-b*r)*size,y*size,(z+a*r)*size);
        const v=s*strength*1.48*(.89+.11*cos(i*7.7+x*.11));
        colors.push(tint.r*v,tint.g*v,tint.b*v);
      }
      if(i)for(let k=0;k<4;k++){
        const n=first+k;
        indices.push(n-5,n-4,n,n,n-4,n+1);
      }
      first+=5;
    }
  }
  const arc=(r:number,start=0,end=tau,span=3,strength=.32,tilt=1,angle=0,tint=finish)=>{
    const n=max(7,Math.ceil((end-start)*r/16));
    band(Array.from({length:n+1},(_,i):XY=>{
      const a=start+(end-start)*i/n,x=r*cos(a),z=r*sin(a)*tilt;
      return [x*cos(angle)-z*sin(angle),z*cos(angle)+x*sin(angle)];
    }),span,strength,tint);
  };
  function ticks(r:number,n:number,span:number,bulge:number,start=0){
    for(let i=0;i<n;i++){
      const a=start+tau*i/n;
      const end=r+(i%4?bulge*.45:bulge),theta=i%4?0:.012;
      band([[r*cos(a),r*sin(a)],[end*cos(a+theta),end*sin(a+theta)]],span,.55,finish,.47);
    }
  }
  function lobes(n:number,base:number,tip:number,swell:number,twist:number,s=.4){
    for(let i=0;i<n;i++){
      const theta=tau*i/n;
      band(Array.from({length:31},(_,j):XY=>{
        const t=j*tau/30;
        const r=base+(tip-base)*(.5-.5*cos(t));
        const a=theta+sin(t)*swell+twist*(r-base)/tip;
        return [r*cos(a),r*sin(a)];
      }),3.3,s,finish,.37);
    }
  }
  function seam(sign:number,u:number,w:number,tone:number,offset=0){
    const x=sign*(u+offset);
    band([[x+sign*58,-610],[x,-230],[x-sign*56,218],[x-sign*106,610]],w,tone);
  }

  switch(world){
    case "clock":
      arc(192,0,tau,10,.39);arc(218);arc(289,0,tau,5.3);
      ticks(226,64,4,37);lobes(12,98,184,.076,-.038);
      break;
    case "voyage":{
      // An inset mariner's rose. Split each point along its ridge to
      // catch the grazing key light on only one of the two brass facets.
      for(const r of [39,47,179,217,225,260])arc(r,0,tau,r===217?5:2.8,.42);
      ticks(232,96,2.9,22);
      const ridge=(a:number,tip:number,w:number,power:number)=>{
        const u=cos(a),v=sin(a);
        for(const side of [-1,1]){
          const first=points.length/3;
          for(const [r,t,h,k] of [[49,0,-.19,.92],[96,w*side,-.26,.54],[tip,0,-.28,1.1],[108,0,-.04,1.22]]){
            points.push((r*u-t*v)*size,h*size,(r*v+t*u)*size);
            const s=k*power*(side<0?.186:.38);
            const color=side<0?accent:finish;
            colors.push(color.r*s,color.g*s,color.b*s);
          }
          const f=first;
          if(side>0)indices.push(f,f+1,f+3,f+3,f+1,f+2);
          else indices.push(f,f+3,f+1,f+3,f+2,f+1);
        }
      };
      for(let i=0;i<16;i++){
        const a=i*PI/8;
        if(i%2)ridge(a,148,4,.32);
        else if(i%4)ridge(a,202,9,.45);
        else ridge(a,i===12?290:269,15,.48);
      }
      break;
    }
    case "orrery":
      for(let i=0;i<3;i++)arc(297+i*30,.42*i,.42*i+5.72,4,.43,.54,i*.59-.57);
      arc(191,0,tau,6);ticks(195,72,2.6,36);
      break;
    case "transit":
      for(let i=0;i<4;i++)arc(429+i*11,2.24,5.53,2.7,.37,.59,.41);
      arc(316,.17,1.64,5,.36,.8,.41,accent);
      break;
    case "eclipse":
      arc(149,.32,5.69,9,.61);arc(156,.45,5.88);
      arc(300,.12,3.75,6,.32,.61,-.28);
      ticks(161,44,3,20);
      break;
    case "tide":
      for(const r of [188,201,251,260])arc(r,-.69,PI+.69,r===201?8:3,.47,.86);
      for(let i=0;i<23;i++){
        const a=-.56+4.25*i/22;
        band([[213*cos(a),183*sin(a)],[237*cos(a),203*sin(a)]],i%2?4:8,.51,accent,.83);
      }
      break;
    case "lido":{
      // Counterflow around the sunken bath, two reeded bronze scrolls.
      // The open middle also leaves room for the fountain to play.
      for(const half of [0,PI]){
        for(let j=0;j<3;j++){
          const path=Array.from({length:52},(_,i):XY=>{
            const u=i/51;
            const r=48+218*u+(j-1)*(7+18*sin(PI*u));
            const a=half+.08+u*(3.11-j*.11)+.65*sin(u*PI);
            return [r*cos(a),r*sin(a)*.84];
          });
          band(path,j===1?4:2.5,j===1?.37:.26,j===1?finish:accent,.77);
        }
        for(const n of [0,1])arc(290+n*8,half+.13,half+2.68-n*.22,2.4,.32,.84,0,n?finish:accent);
      }
      break;
    }
    case "jade":
      lobes(7,50,222,.29,.44,.39);arc(144,.44,5.08,2.4,.51,1,0,accent);
      break;
    case "rose":
      lobes(12,71,257,.22,0,.52);arc(66,0,tau,5);arc(262);
      break;
    case "library":
      for(const [x,z,s] of [[401,272,5],[413,284,2],[388,259,2]]){
        band([[-x,-z],[x,-z],[x,z],[-x,z],[-x,-z]],s,.39);
      }
      lobes(6,31,151,.36,0,.27);
      break;
    case "paper":
      for(let i=0;i<12;i++)arc(110+i*13,PI+.08*i,tau-.08*i,2.8,.28,1,0);
      for(const sign of [-1,1])seam(sign,665,3,.61);
      break;
    case "dune":
      for(const s of [-1,1]){
        const d=s*190;
        band([[s*388,-49],[d,-182],[s*75,-55],[d,94],[s*388,-49]],6,.51,finish,.36);
        band([[s*322,-44],[d,-118],[s*137,-49],[d,43],[s*322,-44]],2.9,.37,accent);
      }
      break;
    case "storm":
    case "forge":
    case "crypt":
      for(const s of [-1,1])for(const i of [0,1,2]){
        const x=(682-i*16)*s;
        const bend=world==="forge"?44:world==="storm"?100:62;
        band([[x+s*68,-622],[x,-199],[x-bend*s,-119+i*9],[x-bend*s,79-i*9],
          [x-s*53,112+i*13],[x-s*102,540]],i===1?8:3,world==="storm"?.69:.41,i===1?finish:accent);
      }
      if(world==="crypt")lobes(4,91,244,.23,0,.35);
      break;
    case "glacier":
    case "reef":
    case "fen":
    case "grove":
      // These banks drop into a trough. A rail at the card plane would
      // cross above the ice, coral and ferns. Keep the sculpted edges.
      return;
    case "sakura":
    case "maple":
    case "hive":
      // Quiet living surfaces leave the central play area uninterrupted.
      for(const sign of [-1,1]){
        seam(sign,674,4,.37);
        seam(sign,684,2,.26);
      }
      break;
  }
  const geometry=new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(points,3));
  geometry.setAttribute("color",new Float32BufferAttribute(colors,3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}
