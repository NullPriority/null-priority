import { Group, Mesh, Vector3, type BufferAttribute } from "three";
import { Sculpt, brass, enamel, gold, ink, metal, satin, shine, sides, silver, tau, type Paint, type V } from "../characters/sculpt";
import type { World } from "../worlds";
import type { TableRelic } from "./relicTypes";

const {cos,sin,PI}=Math;
const indices=(n:number)=>Array.from({length:n},(_,i)=>i);
const iron=metal("#2b3446"), oldGold=metal("#c68043"), pewter=metal("#64758a");
const hot=shine("#ff5515",.94), frost=shine("#a1faff",.85), coal=metal("#271f26");
const at=(r:number,y:number,a:number):V=>[r*sin(a),y,r*cos(a)];
const stations=(n:number,fn:(i:number,a:number)=>void)=>{for(let i=0;i<n;i++)fn(i,tau*i/n);};
const energy=(p:number)=>p*p*(3-2*p);
function head(name:string) {
  const group=new Group();
  group.name="relic-"+name;
  return new Sculpt(group,enamel());
}
function relic(body:Sculpt,anchor:[number,number],radius:number,pose:TableRelic["pose"]):TableRelic{
  const root=body.close();
  root.traverse(o=>{ if(o instanceof Mesh){o.castShadow=true;o.receiveShadow=true;} });
  pose(0,0);
  return {root,anchor,radius,pose};
}

// Every y/r pair is a turned profile edge. Radii on the final rows travel
// back toward the bore to leave the open centre of a real sleeve.
function turn(m:Sculpt,paint:Paint,profile:number[][],n=28,offset:V=[0,0,0],flute=0) {
  m.grid(paint,n,profile.length-1,(u,v)=>{
    const row=profile[Math.round(v*(profile.length-1))],a=u*tau;
    const r=row[1]*(1+flute*cos(a*8));
    return new Vector3(offset[0]+r*sin(a),offset[1]+row[0],offset[2]+r*cos(a));
  },u=>.89+.084*cos(u*tau*4)+.054*sin(u*tau*12),true,false);
}

function hoop(m:Sculpt,paint:Paint,r:number,y:number,tube:number,n=28,offset:V=[0,0,0]){
  m.bezel(paint,[offset[0],offset[1]+y,offset[2]],r,r,tube,[PI*.5,0,0],n);
}

function strut(m:Sculpt,paint:Paint,a:V,b:V,r:number,k=r,n=8){
  // Pick a guide transverse to the shaft. Each eight-sided link is drawn
  // inside the owning rigid part, including its bevels.
  const A=new Vector3(...a),B=new Vector3(...b);
  const dir=B.clone().sub(A).normalize();
  const tangent=new Vector3(0,Math.abs(dir.y)<.91?1:0,Math.abs(dir.y)<.91?0:1).cross(dir).normalize();
  const normal=dir.clone().cross(tangent);
  const end=[[0,.001],[.02,r*.85],[.055,r],[.945,k],[.98,k*.85],[1,.001]];
  m.grid(paint,n,end.length-1,(u,v)=>{
    const [t,w]=end[Math.round(v*(end.length-1))];
    return A.clone().lerp(B,t).addScaledVector(tangent,w*cos(u*tau)).addScaledVector(normal,w*sin(u*tau));
  });
}
function point(m:Sculpt,paint:Paint,x:number,y:number,z:number,r:number,n=8){
  turn(m,paint,[[0,.04],[.13*r,r*.79],[.42*r,r],[.92*r,.57],[r,.02]],n,[x,y,z]);
}
function pillar(m:Sculpt,paint:Paint,x:number,z:number,h:number,r:number){
  const v:V=[x,0,z];
  turn(m,paint,[[.25,.05],[.35,r*1.24],[1.8,r*1.31],[4,r*1.08],[h*.24,r],[h*.8,.66*r],[h-3,r*.91],[h-1,r*.82],[h,.04]],12,v,.028);
  for(const y of [3,h-3])hoop(m,oldGold,r*(y===3?1.19:.88),y,.85,14,v);
}
function pin(m:Sculpt,paint:Paint,x:number,y:number,z:number,r:number){
  m.oval(paint,[x,y,z],[r,r,r],[0,0,0],8,5);
}
// Solid plate with a countersunk lip, a raised ridge across the middle
// and an explicit underside. Coordinates are in the moving part's space.
function blade(m:Sculpt,paint:Paint,shape:V[],depth:number){
  const mid=shape.reduce((a,b)=>a.add(new Vector3(...b)),new Vector3()).multiplyScalar(1/shape.length);
  const levels=[[.001,-.44],[.90,-.23],[1,0],[.91,.44],[.55,.87],[.003,1]];
  m.grid(paint,shape.length,levels.length-1,(u,v)=>{
    const [radius,lift]=levels[Math.round(v*(levels.length-1))],p=shape[Math.round(u*shape.length)];
    const q=mid.clone().lerp(new Vector3(...p),radius);
    q.y+=lift*depth;return q;
  },(_,v)=>.56+.64*v);
}

function storm(){
  const b=head("storm");
  turn(b,iron,[[.2,.1],[.2,30],[1.7,38],[4,39],[6,33],[8,30],[11,18],[12,.02]],12);
  hoop(b,pewter,36,4,1.35,24);
  hoop(b,frost,32,6,.7);
  stations(15,(_,a)=>{
    const [x,,z]=at(35,4.7,a);
    strut(b,gold,[x,4.7,z],at(31,8.9,a),1.8,.52,6);
    pin(b,ink,x,6,z,1.22);
    point(b,shine("#81bdec"),x,7,z,.68,4);
  });
  hoop(b,brass,29.6,8,1.45);
  turn(b,oldGold,[[10,4],[12,16],[15,16],[15,12],[24,8],[34,9],[36,12],[39,3]],12);
  for(let n=0;n<6;n++)hoop(b,n%2?pewter:brass,12-n*.41,16+n*3.1,1.4,18);
  // Splayed carved vanes have independent brass terminals at the zenith.
  stations(5,(i,a)=>{
    const post=b.branch("terminal-"+i);
    post.bone.rotation.y=a+PI;
    blade(post,iron,[[-2,5,18],[-7,4,31],[-5,7,40],[0,4,52],[5,7,40],[7,4,31],[2,5,18]],3.4);
    post.sweep(pewter,[[0,8,32,5],[0,21,43,4],[0,34,44,4.2],[0,42,39,3],[0,51,36,.4]],1,12,[1,0,0],2);
    post.sweep(shine("#58abff",.74),[[0,8,37,1.1],[0,23,47,.9],[0,34,48,.7],[0,39,43,.4]],1,6,[1,0,0],2);
    strut(post,gold,[0,39,41],[0,46,37],4.2,2.5);
    pin(post,frost,0,49,36,2.3);
    for(const d of sides){
      post.sweep(brass,[[d*3,8,32,.54],[d*4,21,43,.83],[d*5,34,44,.75],[d*3,42,39,.72]],1,6,[1,0,0],1);
      strut(post,oldGold,[d*3,11,40],[d*1.65,16,47],1.2,.1,6);
    }
    post.sweep(iron,[[0,6,45,2],[0,16,49,1.5],[0,29,53,.12]],1,8);
    point(post,gold,0,8,47,3.3);
    point(post,frost,0,10,47,2);
    post.close();
  });
  const crystal=b.branch("gale-prism",[0,48,0]);
  turn(crystal,metal("#54abc8"),[[-18,.2],[-8,11],[-4,12],[13,10],[23,.1]],6);
  turn(crystal,shine("#59cbff"),[[-16,.2],[-9,9],[0,12.6],[10,11],[19,.5]],5);
  for(const y of [-7,9])hoop(crystal,gold,10.8,y,1.24,12);
  stations(6,(_,a)=>strut(crystal,frost,at(12.25,-4,a),at(10.3,12,a),.62,.26,5));
  crystal.close();
  // Toroidal field cages tilt in opposite directions. They never intersect
  // the crystal or the pointed finials, even at full charge.
  const cage=b.branch("field-cage",[0,48,0]);
  hoop(cage,silver,24,0,1.48,40);
  hoop(cage,shine("#34bfff"),24,1.2,.56,36);
  stations(5,(_,a)=>{
    const [x,,z]=at(24,0,a);
    pin(cage,brass,x,0,z,3.35);
    point(cage,frost,x,2.1,z,2.4);
  });
  cage.close();
  const arcs=b.branch("voltaic-filaments",[0,48,0]);
  stations(5,(i,a)=>{
    const ray=[at(11,0,a),at(16,1,a+.11),at(17,0,a-.12),at(23,0,a),at(27,2,a-.08),at(29,.5,a+.11),at(36,1,a)] as V[];
    for(let k=0;k<ray.length-1;k++)strut(arcs,frost,ray[k],ray[k+1],.79,.51,5);
  });
  arcs.bone.rotation.y=PI;
  arcs.close();
  return relic(b,[1468,615],73,(t,p)=>{
    crystal.bone.rotation.y=t*.71+1.17*p;
    crystal.bone.position.y=48+1.3*sin(t*1.7)+p*2.4;
    cage.bone.rotation.set(.27*sin(t*1.5)+.28*p,-t*.57,.23*cos(t*.75));
    arcs.bone.visible=p>.36;
    arcs.bone.rotation.z=.08*p*sin(t*24);
  });
}

function forge(){
  const b=head("forge");
  turn(b,coal,[[.3,.1],[.3,32],[3,41],[8,40],[13,31],[20,35],[26,39],[29,38],[30,28],[15,21],[14,.1]],16,[0,0,0],.035);
  hoop(b,brass,37,6,2.05,16);
  hoop(b,hot,35,19,1.65,16);
  hoop(b,iron,34.6,22,2.2,16);
  stations(24,(_,a)=>{
    strut(b,oldGold,at(38,9,a),at(39.5,5,a),1,.58);
    strut(b,gold,at(39.4,26,a),at(37,24,a),1.1,.64);
  });hoop(b,oldGold,38,27,2,16);
  turn(b,metal("#973d24"),[[14,.1],[20,29],[24,26],[24,.1]],24);
  const hearth=b.branch("molten-whorl",[0,24,0]);
  turn(hearth,hot,[[-2,.2],[-2,24],[0,26],[.2,17],[.6,.1]],28);
  // Uneven cooled crust over hot circulating material in the open die.
  for(let i=0;i<4;i++){
    const a=i*tau/4;
    const flow:V[]=Array.from({length:14},(_,k)=>at(7+k*1.1+2*sin(i*4+k*.72),1+.62*sin(k*.52),a+k*.139));
    hearth.line(shine("#ffcb5c"),flow,1,1,6,1);
    for(let k=0;k<3;k++){
      const [x,,z]=at(5+k*7,0,a+.48*k);
      const w=1.7+2.3*(.5+.5*sin(i*9+k));
      hearth.oval(metal(k%2?"#63302b":"#9c331e"),[x,2.1,z],[w*1.37,.95,w],[.06,-a,.06],8,5);
      pin(hearth,shine("#fff597"),x+w,2.2,z+.5,1.2);
    }
  }
  hearth.close();
  stations(8,(_,a)=>{
    const skirt=[at(31,23,a-.16),at(42,22,a-.10),at(48,5,a),at(42,22,a+.1),at(31,23,a+.16)];
    blade(b,iron,skirt,4);
    const [x,y,z]=at(42,23,a);
    point(b,shine("#ff8a33"),x,y,z,2.55,5);
  });
  const gates=sides.map(side=>{
    const gate=b.branch("heat-shutter-"+side,[side*32,31,0]);
    const surface:V[]=[[-side*6,0,-22],[-side*20,0,-27],[-side*30,0,-22],[-side*30,0,22],[-side*20,0,27],[-side*6,0,22],[side*3,0,0]];
    blade(gate,metal("#a1462c"),surface,4.4);
    blade(gate,coal,surface.map(([x,y,z]):V=>[x,y+2.4,z*.88]),4.5);
    for(const n of [-1,1]){
      strut(gate,brass,[0,0,n*3],[0,0,n*19],4.2);
      pin(gate,gold,0,0,n*20,3);
      strut(gate,oldGold,[0,3,n*14],[-side*26,5,n*18],1.5,1);
      strut(gate,shine("#ff8f21"),[-side*29,4,n*19],[-side*29,5,n*2],.94);
    }
    blade(gate,gold,[[-side*8,7,0],[-side*19,8,-11],[-side*27,7,0],[-side*19,8,11]],2.2);
    point(gate,hot,-side*19,10,0,4.4);
    for(const d of sides){
      for(let k=0;k<4;k++) {
        const x=side*(-7-5.6*k);
        strut(gate,brass,[x,4.2,d*10],[x,5.5,d*18],.72,1.1);
        pin(gate,gold,x,6.3,d*15,1.01);
      }
    }
    return gate.close();
  });
  const motes=indices(5).map(i=>{
    const m=b.branch("spark-"+i);
    m.gem(shine(i%2?"#fff6a4":"#fe6311"),[0,0,0],[1.1,3.4,1.4]);return m.close();
  });
  b.bone.rotation.y=-.31;
  return relic(b,[1473,607],74,(t,p)=>{
    hearth.bone.rotation.y=t*.29+p*.9;
    gates.forEach((arm,i)=>arm.rotation.z=-sides[i]*(.44+.095*sin(t*1.14)+.94*energy(p)));
    motes.forEach((m,i)=>{
      const phase=(t*.47+i*.26)%1;
      m.position.set(8*sin(phase*6+i),29+phase*45*p,13*cos(phase*4+i));
      m.rotation.set(phase*4,t*.87,phase*6+i);
      m.visible=p>.45&&phase<.94;
    });
  });
}


function orrery(){
  const b=head("orrery");
  turn(b,metal("#674329"),[[.3,.1],[.4,23],[1.6,27],[4,25],[6,18],[8,18],[9,11],[17,7],[20,.1]],24);
  hoop(b,gold,24,4,1);hoop(b,oldGold,18,7,1.5);
  stations(4,(_,a)=>{
    const u=at(16,6,a),v=at(46,3.4,a);
    strut(b,brass,u,v,4.5,2);
    strut(b,gold,at(19,10,a),at(45,5,a),1.16,.85);
    pin(b,gold,v[0],3.8,v[2],3.51);
    point(b,shine("#ce7f37"),v[0],5,v[2],1.6);
  });
  for(const x of sides){
    const end=x*43;
    b.sweep(oldGold,[[x*16,6.4,0,5],[x*33,6.2,0,4],[x*44,10,0,3.4],[x*46,22,0,2],[end,42,0,2.4]],1,10);
    pin(b,gold,end,42,0,5.4);
    strut(b,brass,[end,42,0],[x*37,42,0],2.4);
    point(b,shine("#7dcbd8"),end,46,0,3.6);
    b.sweep(iron,[[x*34,6,0,4],[x*39,12,0,4],[x*41,24,0,3],[x*42,39,0,1.7]],1,8);
    for(let i=0;i<3;i++)hoop(b,gold,3.86,19+i*4,.71,10,[x*44,0,0]);
  }
  // Coaxial gimbal bearings separate the three nested diameters.
  const rails=b.branch("meridian",[0,42,0]);
  hoop(rails,brass,38,0,2.15,40);hoop(rails,gold,38,1.8,.71,38);
  stations(32,(i,a)=>strut(rails,i%4?silver:gold,at(36.4,1.95,a),at(i%4?39:40.5,2,a),.43,.65,4));
  for(const z of sides)strut(rails,silver,[0,0,z*37],[0,0,z*32],1.3);
  rails.close();
  const ecliptic=rails.branch("ecliptic");
  hoop(ecliptic,metal("#336d87"),31.66,0,1.6,36);hoop(ecliptic,gold,32,.91,.66,34);
  stations(4,(i,a)=>{
    const [x,y,z]=at(31.66,0,a);
    pin(ecliptic,gold,x,y,z,2.12);
    if(i%2===1)strut(ecliptic,brass,[x,y,z],[24*sin(a),0,0],1.22);
  });
  ecliptic.close();
  const lunar=ecliptic.branch("lunar");
  hoop(lunar,gold,24,0,1.48,32);
  for(const z of sides)strut(lunar,brass,[0,0,z*24],[0,0,z*8],.81);
  lunar.close();
  const sun=lunar.branch("sun");
  sun.oval(shine("#ffb358",.61),[0,0,0],[11,11,11],[0,0,0],20,13);
  sun.oval(shine("#fff7c6"),[-3,6,2],[6.5,4.84,6.7]);
  stations(12,(i,a)=>strut(sun,i%2?gold:shine("#ffd167"),at(9,0,a),at(14.8,0,a),2,.25,5));
  sun.close();
  const rider=lunar.branch("planet-carrier");
  strut(rider,brass,[24,0,0],[20,4,0],.71);
  pin(rider,satin("#5dbfe1"),20,4,0,4.6);
  rider.bezel(silver,[20,4,0],5.9,5.9,.48,[1.03,0,.28],16);
  rider.close();
  // Orbit is inside the two outer gimbals, clear of their hardware.
  const comet=ecliptic.branch("outer-planet");
  pin(comet,satin("#ce5253"),-28,0,0,2.55);
  strut(comet,brass,[-28,0,0],[-32,0,0],.51);
  comet.close();
  b.bone.rotation.y=-.39;
  return relic(b,[1420,721],75,(t,p)=>{
    rails.bone.rotation.x=-.255-.13*cos(t*.58)-p*.36;
    ecliptic.bone.rotation.z=.92+.25*sin(t*.72)+p*.36;
    lunar.bone.rotation.x=.53+.43*sin(t*.44)-p;
    sun.bone.rotation.y=t*.55+1.64*p;
    rider.bone.rotation.y=t*.67+1.05*p;
    comet.bone.rotation.y=-t*.48-.89*p;
  });
}

function eclipse(){
  const b=head("eclipse");
  const star=shine("#ff9955"), voidstone=metal("#281d42");
  // A broken obsidian altar carries the crescent, mounted on two fixed
  // brackets. The dark moon glides above its molten reflection.
  stations(8,(i,a)=>{
    const radius=29+sin(i*12)*6;
    const [x,,z]=at(radius,0,a);
    const depth=10+6*cos(i*4);
    turn(b,voidstone,[[.1,.1],[.3,10],[2,14],[depth,9.7],[depth+2,6],[depth+3,.1]],6,[x,0,z]);
    strut(b,i%2?star:gold,[x-6,depth+2,z],[x+3,depth+1,z+6],.97,.51,5);
  });
  stations(28,(i,a)=>{
    const pos=at(28,11,a);
    if(Math.abs(a-PI)<.76)return;
    strut(b,oldGold,pos,at(28,17+6*cos(a),a),1.78,.85,6);
  });
  const arc=b.branch("moon-cradle",[0,21,4]);
  const crescent=(u:number,r:number,y:number)=>{
    const a=(u-.5)*4.82;
    return new Vector3(sin(a)*r,y,cos(a)*r);
  };
  const bed=(paint:Paint,y:number,r:number,size:number)=>{
    arc.grid(paint,8,38,(u,v)=>{
      const s=Math.pow(Math.max(.00001,sin(v*PI)),.82)*size;
      return crescent(v,r+s*cos(u*tau),y+s*.49*sin(u*tau));
    });
  };
  bed(voidstone,0,37,13.7);bed(metal("#cb8152"),4,38,6.5);
  for(const side of sides)bed(side>0?star:gold,4+side*.85,40+side*4,.93);
  for(let i=1;i<12;i++){
    const v=i/12,r=4*sin(v*PI),p=crescent(v,37,6.5);
    point(arc,i%2?silver:star,p.x,p.y,p.z,r,5);
    const shadow=crescent(v+.008,34,6);
    strut(arc,brass,shadow.toArray() as V,crescent(v-.022,44,4).toArray() as V,.9,.64,6);
  }
  arc.bone.rotation.x=.36;arc.close();
  const disc=b.branch("corona",[0,35,0]);
  disc.oval(star,[0,0,0],[22,4,22],[0,0,0],27,9);
  hoop(disc,shine("#ffdf9c"),22,0,1.28);
  stations(14,(i,a)=>strut(disc,i%2?hot:star,at(18,.43,a),at(26+2*sin(i*4),.1,a-.17),1.9,.07,6));
  disc.close();
  const moon=b.branch("umbra",[0,52,3]);
  moon.oval(metal("#17142c"),[0,0,0],[18.9,12.6,18.9],[0,0,0],29,15);
  hoop(moon,metal("#c68b76"),18.8,.1,.69);
  hoop(moon,shine("#c46961",.51),18,-4,.46);
  hoop(moon,metal("#845568"),17,5.6,.54);
  moon.close();
  const stones=indices(4).map(i=>{
    const stone=b.branch("satellite-"+i);
    const r=2.94+i*.66;
    stone.gem(metal("#846577"),[0,0,0],[r*1.2,r,r*.81],.15,6);
    stone.gem(shine("#fd8274",.48),[r*.23,r*.28,r*.58],[r*.59,r*.31,r*.26],-.6);
    return stone.close();
  });
  return relic(b,[1468,634],76,(t,p)=>{
    disc.bone.rotation.set(-.24,-t*.34-p*.34,0,"ZXY");
    moon.bone.position.set(3.1*sin(t*.71)+p*14,55+cos(t)*1.55,5.8+4*p);
    moon.bone.rotation.x=-.24;
    stones.forEach((q,i)=>{
      const a=t*(.46+.036*i)+i*tau/4+p*.89;
      q.position.set(42*sin(a),43+3.1*cos(a*2+i),38*cos(a));
      q.rotation.set(a,i-a,a*.84);
    });
  });
}

function transit(){
  const b=head("transit");
  const blue=metal("#353767"),violet=satin("#8773d6"), moonlight=shine("#8cddf6",.75);
  // Pearl inlay along the keel. All swept sections continue through the
  // foremost edge into a prow, the stern fins lag behind the hull bank.
  const hull=b.branch("sky-keel",[0,28,5]);
  hull.grid(blue,16,22,(u,v)=>{
    const w=Math.pow(Math.max(.00001,sin(v*PI)),.69);
    return new Vector3(w*15*sin(u*tau),w*11*cos(u*tau)+9*(v-.5)**2,-46+86*v);
  });
  for(const side of sides){
    const rail:V[]=Array.from({length:13},(_,i)=>{
      const v=i/12;
      return [side*Math.pow(Math.max(.00001,sin(PI*v)),.69)*15,3+8*(v-.5)**2,-46+86*v];
    });
    hull.sweep(gold,rail.map(q=>[...q,.9]),1,7,[0,1,0],2);
    hull.sweep(gold,[[side*4,1,-27,2.2],[side*12,4,-34,2.5],[side*13,7,-40,1.5],[side*9,8,-43,.09]],1,10,[0,1,0],2);
    pin(hull,moonlight,side*10,7,-26,1.9);
  }
  hull.oval(metal("#277899"),[0,7,-6],[8.2,7.6,21.5],[0,0,0],18,15);
  hull.oval(shine("#8cebfd",.56),[-1,10,-9],[5.6,5.1,13]);
  for(const z of [-14,1,10])hull.bezel(gold,[0,6,z],z===10?7:8.7,z===10?6.5:8.4,.94,[0,0,0],16);
  strut(hull,oldGold,[0,7,5],[0,26,22],1.3,.88);
  pin(hull,moonlight,0,26,22,2.6);
  hull.close();
  const sails=sides.map(side=>{
    const wing=hull.branch("rising-sail-"+side,[side*12,2,-9]);
    const sail=(u:number,v:number)=>{
      const l=sin(v*PI);
      const x=side*(v*40+2.5*l*sin(PI*u));
      const z=-12-9*v+12*l+u*(22+16*l)*(1-v**3);
      const y=12*v+6.3*l+3.6*sin(PI*u)*l;
      return new Vector3(x,y,z);
    };
    wing.grid(violet,12,17,sail,(u,v)=>.71+.22*sin(v*PI)+.29*cos(u*PI),false);
    for(const v of [0,.24,.52,.75]){
      const struts=indices(7).map(i=>sail(i/6,v).toArray() as V);
      wing.sweep(brass,struts.map(p=>[...p,.72]),1,6,[1,0,0],1);
      if(v>.1)pin(wing,moonlight,...struts.at(-1)!,1.8-.6*v);
    }
    for(const u of [0,.29,.60,.86,1]){
      const spar=indices(11).map(i=>sail(u,i/10).toArray() as V);
      wing.line(u===1?silver:u===0?gold:u===.86?moonlight:brass,spar,u===.29||u===.60?.41:u===.86?.57:.93,1,7,1);
    }
    for(let i=0;i<6;i++)pin(wing,moonlight,...(sail(.12,.1+i*.13).toArray() as V),1.3-i*.082);
    return wing.close();
  });
  const rudders=sides.map(side=>{
    const tail=hull.branch("rudder-"+side,[side*5.8,3,16]);
    blade(tail,gold,[[0,0,-4],[side*14,4,-1],[side*24,7,24],[side*9,0,12]],2);
    blade(tail,blue,[[side*4,1,0],[side*14,5,3],[side*21,8,20],[side*8,2,10]],3);
    strut(tail,moonlight,[side*10,5,3],[side*21,8,21],.97,.41);
    return tail.close();
  });
  b.bone.scale.setScalar(.897);
  return relic(b,[1403,650],73,(t,p)=>{
    hull.bone.position.y=28+sin(t*1.2)*2+4*p;
    hull.bone.rotation.set(.091*sin(t*.72)-.19*p,.26+.103*sin(t*.54),.114*sin(t*.9));
    sails.forEach((arm,i)=>arm.rotation.z=sides[i]*(.16+.194*sin(t*1.35)+p*(.16+.14*sin(t*4))));
    rudders.forEach((arm,i)=>arm.rotation.z=sides[i]*(-.03+.18*sin(t*1.35-.56)+p*.13));
  });
}

export function gear(m:Sculpt,teeth:number,r:number){
  // Eight vertices per pitch give an involute-like pair of sloping flanks
  // and a chamfer across both faces. The pitch is the same for both wheels.
  const profile=[[-2.4,-1],[-2.4,0],[-1.73,.66],[1.3,.66],[2.4,0],[2.4,-1],[-2.4,-1]];
  m.grid(oldGold,teeth*8,profile.length-1,(u,v)=>{
    const j=Math.round(u*teeth*8)%8,[y,k]=profile[Math.round(v*6)];
    const radius=k===-1?r-5:r+[.6,.47,-.98,-2.09,-2.1,-2.09,-.98,.47][j]+k;
    return new Vector3(...at(radius,y,u*tau));
  },(_,v)=>.82+.22*v,true,false);
  hoop(m,gold,r-4.22,2.4,.58,teeth*2);
  stations(6,(_,a)=>strut(m,brass,at(1,0,a),at(r-4.32,0,a),2.2,1.34));
  turn(m,iron,[[-2.3,.01],[-2.2,6],[1.8,5.7],[3,4],[3.1,0]],12);
  point(m,gold,0,3,0,3.44);
}

function clock(){
  const b=head("clock");
  const bed:V[]=[[-40,3,-25],[-26,3,-40],[12,3,-40],[38,3,-26],[47,3,6],[29,3,29],[14,3,34],[0,3,43],[-35,3,27],[-49,3,7]];
  blade(b,iron,bed,6.1);
  blade(b,brass,bed.map(([x,y,z])=>[x*.97,y+1.5,z*.97]),5.4);
  blade(b,metal("#4c2d28"),bed.map(([x,y,z])=>[x*.92,y+2.5,z*.92]),4.7);
  for(const [x,r] of [[-20,25.2],[22,16.8]]){
    turn(b,ink,[[6,.04],[8,r+.5],[12,r+1.45],[12.4,.04]],29,[x,0,-6]);
    pillar(b,iron,x,-6,17,4.2);
  }
  const primary=b.branch("great-wheel",[-20,16,-6]);
  const pinion=b.branch("pinion",[22,16,-6]);
  gear(primary,24,25.2);
  hoop(primary,metal("#987643"),14.6,1.7,.95,24);
  stations(6,(_,a)=>{const p=at(14.6,2,a);point(primary,metal("#4b8b9a"),p[0],2,p[2],1.72);});
  gear(pinion,16,16.8);
  primary.close();pinion.close();
  // A raised bridge supports the freely ticking balance and tourbillon.
  for(const side of sides){
    const x=side*29;
    pillar(b,oldGold,x,21,31,4.8);
    strut(b,gold,[x,30,21],[0,32,22],2.9,2.3);
    point(b,metal("#55afdb"),x,31,21,3.5);
    strut(b,brass,[side*24,10,-34],[side*11,31,-36],3.8,3);
    strut(b,gold,[side*11,31,-36],[0,39,-35],2,3.7);
  }
  const pendulum=b.branch("escapement",[0,39,-35]);
  strut(pendulum,oldGold,[0,0,0],[0,0,69],1.4);
  strut(pendulum,gold,[0,1.24,3],[0,1.24,61],.5);
  turn(pendulum,brass,[[-3,.01],[-2,8],[.5,9.5],[2,9],[4,.01]],16,[0,0,69]);
  hoop(pendulum,gold,8.5,3,.87,20,[0,0,69]);
  point(pendulum,shine("#edab53"),0,3.2,69,5);
  pendulum.close();
  const balance=b.branch("hairspring",[0,27,23]);
  hoop(balance,oldGold,13,0,1.25);
  const coil:V[]=Array.from({length:79},(_,i)=>at(2+i*.133,0,i*.32));
  balance.sweep(gold,coil.map(([x,y,z])=>[x,y,z,.38]),1,5,[0,1,0],1);
  balance.close();
  point(b,shine("#9be6ea",.7),0,38,-35,5.2);
  // Jewelled bearings on the bridge keep the pendulum visibly separate.
  for(const side of sides){
    strut(b,gold,[0,38,-35],[side*25,12,-33],1.02,.9);
    for(let i=0;i<4;i++)strut(b,brass,[side*(5+3*i),31,21],[side*(6+3*i),33,24],.86,.78);
    pin(b,metal("#a64f2b"),side*23,32,21,2.6);
    point(b,gold,side*23,34,21,1.5);
  }
  return relic(b,[1414,566],73,(t,p)=>{
    const travel=t*.67;
    primary.bone.rotation.y=travel;
    pinion.bone.rotation.y=PI/16-travel*1.5;
    pendulum.bone.rotation.y=(.24+.11*p)*sin(t*4.6+.15);
    balance.bone.rotation.y=.78*sin(t*4.6+1.72);
  });
}

function crypt(){
  const b=head("crypt");
  const jade=metal("#335358"), ash=metal("#867c71"), ghost=shine("#60ffd6",.88);
  // An arch with real pierced tracery. The chain hangs forward of the
  // masonry; it and the censer share the support's horizontal spindle.
  for(const side of sides){
    const x=side*37;
    pillar(b,jade,x,-14,50,8.7);
    turn(b,iron,[[1,1],[1,12],[3,12],[5,9],[9,8],[12,5]],8,[x,0,13]);
    point(b,ghost,x,10,13,4.1);
    strut(b,pewter,[x,4,17],[x,36,-14],4.8,2.91);
    strut(b,brass,[x,6,19],[x,34,-10],1.12,.63);
    b.sweep(ash,[[37,37,-14,6],[37,50,-14,6.7],[30,58,-14,7],[13,65,-14,4],[0,74,-14,4]],side,12);
    b.sweep(jade,[[34,32,-7,4],[29,53,-6,3.2],[15,59,-5,3],[0,68,-5,3]],side,8);
    b.sweep(brass,[[37,34,-4,.87],[30,52,-2,.75],[14,61,-1,.93],[0,69,-1,1]],side,6);
    point(b,oldGold,x,48,-14,7.4);
    point(b,ghost,x,54,-14,3.2);
    for(const y of [11,14,41])hoop(b,brass,8.1,y,.82,12,[x,0,-14]);
    for(let i=0;i<4;i++){
      const tx=side*(31-i*7),ty=54+4*i;
      strut(b,brass,[tx,ty,-12],[tx-3*side,ty+2,-3],.77);
      pin(b,ghost,tx,ty+2,-3,1.3);
    }
  }
  strut(b,iron,[0,70,-14],[0,70,12],4.7,3.2);
  strut(b,oldGold,[-9,69,9],[9,69,9],2.6);
  pin(b,ghost,0,72,8,2.71);
  const chain=b.branch("censer-hinge",[0,68,9]);
  for(let i=0;i<4;i++)chain.bezel(i%2?gold:oldGold,[0,-2-i*3.16,0],1.99,3.5,.8,[0,i%2?PI/2:0,0],11);
  const lamp=chain.branch("hanging-cage",[0,-33,0]);
  turn(lamp,jade,[[-17,.01],[-17,12],[-15,16],[-10,16.5],[-8,12],[-8,.01]],8);
  turn(lamp,oldGold,[[9,.01],[10,14],[11,15],[14,9],[19,4],[20,.01]],8);
  hoop(lamp,pewter,9,14,.86,16);
  stations(8,(_,a)=>{
    strut(lamp,silver,at(14,11,a),at(3,18,a),.84,.43,6);
    const [x,,z]=at(9,14,a+PI/8);
    pin(lamp,ghost,x,14,z,1.48);
  });
  hoop(lamp,gold,15.25,-11,1.33,16);
  hoop(lamp,jade,12.8,12,1.43,16);
  for(let i=0;i<6;i++){
    const a=(i+.5)*tau/6;
    lamp.sweep(jade,[[-13,14],[-5,17],[4,16],[11,13]].map(([y,r])=>[...at(r,y,a),1.3]),1,8,[1,0,0]);
    const [x,,z]=at(14.2,0,a);
    pin(lamp,ghost,x,11,z,1.6);
  }
  point(lamp,frost,0,17,0,4.1);
  lamp.close();chain.close();
  const soul=lamp.branch("soul");
  soul.sweep(ghost,[[0,-10,0,2],[-1,-6,0,7],[1,0,1,9],[0,6,0,6],[3,12,0,1.3]],1,12);
  soul.sweep(shine("#f0ffea"),[[2,-8,4,.4],[-1,-1,7,4],[0,5,6,1],[1,9,1,.4]],1,9);
  soul.close();
  const sparks=indices(3).map(i=>{
    const sp=lamp.branch("soul-fragment-"+i);
    pin(sp,ghost,0,0,0,1.25);return sp.close();
  });
  return relic(b,[1410,615],76,(t,p)=>{
    chain.bone.rotation.z=(.117+.16*p)*sin(t*2.72+.42);
    lamp.bone.rotation.y=t*.33+p*.67;
    soul.bone.rotation.y=-t*1.11+p;
    sparks.forEach((sp,i)=>{
      const a=t*1.1+i*tau/3;
      sp.position.set(20*sin(a),5.3*sin(a*2)+p*7,20*cos(a));
    });
  });
}

function library(){
  const b=head("library");
  const wood=metal("#582522"), garnet=metal("#8f3031"), page=satin("#ecc287"), writing="#754425";
  // The outboard covers rotate around the spine key, never around their
  // centres. A small reserve along the gutter leaves room for the hinge.
  blade(b,wood,[[-4,1,35],[-40,1,34],[-43,1,-31],[0,1,-38],[43,1,-31],[40,1,34],[4,1,35]],2);
  strut(b,brass,[0,3.9,-38],[0,3.9,39],3.4);
  for(const z of [-38,38])pin(b,gold,0,3.96,z,3.22);
  const leaves=sides.map(side=>{
    const book=b.branch("folio-"+side,[side*1,4,0]);
    const edge:V[]=[[0,.6,-31],[side*36,1.2,-33],[side*41,1,-28],[side*42,1,27],[side*36,1,33],[0,.6,31]];
    blade(book,garnet,edge,1.9);
    blade(book,oldGold,edge.map(([x,y,z])=>[x*.98,y+1.37,z*.98]),2.2);
    for(let k=0;k<4;k++){
      blade(book,k%2?page:brass,edge.map(([x,y,z])=>[x*(.915-k*.012),y+2.5+k*.77,z*.906]),1.41);
    }
    const surface=(u:number,v:number)=>new Vector3(side*(1+34*u),7+2.78*sin(PI*u)+.66*cos(v*tau)*u,-27+54*v);
    book.grid(page,16,12,surface,(_,v)=>.91+.12*sin(v*PI),false);
    for(let j=0;j<9;j++){
      const y=.14+j*.086;
      const start=j<3?.46:.12;
      const end=j===8?.52:.91-.07*sin(j*5);
      const marks=indices(6).map(k=>{
        const p=surface(start+(end-start)*k/5,y);return [p.x,p.y+.28,p.z] as V;
      });
      book.line(j===0?garnet:writing,marks,.34,1,5,1);
    }
    // Inked initial sits flat on the page, clear of the turning leaf.
    book.bezel(garnet,[side*10.3,10,-15],4,5.1,.62,[PI/2,0,0],12);
    strut(book,oldGold,[side*8,10,-19],[side*12,10,-11],.48);
    for(const end of [-1,1]){
      pin(book,brass,side*36.8,5.8,end*26,2.1);
      point(book,garnet,side*36.8,7.2,end*26,1.35);
    }
    for(const end of [-1,1])blade(book,gold,[[side*40,3,27*end],[side*29,3,32*end],[side*38,3,17*end]],1.3);
    return book.close();
  });
  // Curl the moving leaf along the binding. All strips have equal angular
  // arc length, so the paper flexes without stretching its printed surface.
  const curl=b.branch("curling-vellum",[0,15,0]);
  const cols=20,rows=8;
  curl.grid(satin("#ffe4b0"),cols,rows,(u,v)=>new Vector3(33*u,0,-26+v*52),
    (u,v)=>.91+.1*cos(v*4)+.11*sin(PI*u),false);
  const marks:{first:number;column:number;v:number}[]=[];
  let next=(cols+1)*(rows+1);
  for(let j=0;j<11;j++){
    const first=2+(j===0?3:0),last=j===10?13:17-(j%3);
    for(let k=first;k<last;k++)marks.push({first:next++,column:k,v:.105+j*.076});
    for(let k=first;k<last;k++)marks.push({first:next++,column:k,v:.122+j*.076});
    curl.grid(j===0?garnet:writing,last-first-1,1,(u,v)=>new Vector3(u,0,v),undefined,false);
  }
  const leaf=curl.close().children.find(n=>n instanceof Mesh) as Mesh;
  const vertices=leaf.geometry.attributes.position as BufferAttribute;
  leaf.frustumCulled=false;
  const quill=b.branch("star-quill",[-13,16,7]);
  strut(quill,brass,[0,0,0],[-14,21,0],.38,1.3);
  strut(quill,gold,[-8,12,0],[-31,42,5],1.46,.29);
  for(const side of sides){
    quill.sweep(side===1?metal("#728ab7"):satin("#4e7996"),
      [[-7,14,0,.3],[-12+side*2.4,21+side*2.4,1,4.2,1.56],[-21+side*3,31+side*3,3,5.2,1.5],[-31,42,5,.14]],1,12);
    for(let n=0;n<4;n++)strut(quill,gold,[-14-n*3,21+n*4,3],[-17+side*6-n*3,24+side*4+n*4,4],.32,.14,5);
  }
  point(quill,shine("#ffc158"),0,-.68,0,1.44);
  quill.close();
  return relic(b,[1400,664],74,(t,p)=>{
    const q=energy(p);
    leaves.forEach((leaf,i)=>leaf.rotation.z=sides[i]*(.078+.054*q));
    for(let v=0;v<=rows;v++){
      let x=0,y=0;
      for(let u=0;u<=cols;u++){
        vertices.setXYZ(v*(cols+1)+u,x,y,-26+52*v/rows);
        const theta=.51+1.88*q+.237*sin(PI*((u/cols)-.5))+.048*cos(t*1.71+v/rows);
        x+=33/cols*cos(theta); y+=33/cols*sin(theta);
      }
    }
    for(const mark of marks){
      const i=mark.column,j=Math.min(rows-1,Math.floor(mark.v*rows));
      const at=(cols+1)*j+i,amount=mark.v*rows-j;
      const x=vertices.getX(at)*(1-amount)+vertices.getX(at+cols+1)*amount;
      const y=vertices.getY(at)*(1-amount)+vertices.getY(at+cols+1)*amount;
      const dx=vertices.getX(at+1)-vertices.getX(at);
      const dy=vertices.getY(at+1)-vertices.getY(at);
      vertices.setXYZ(mark.first,x-dy*.077,y+dx*.077,-26+mark.v*52);
    }
    vertices.needsUpdate=true;
    leaf.geometry.computeVertexNormals();
    const lifted=Math.min(1,q*3.6);
    quill.bone.position.set(-15+3.8*sin(5*t)*(1-lifted)-4*lifted,15.3+13*lifted,7+25*lifted+2.6*sin(t*8));
    quill.bone.rotation.y=-.26*lifted-.42;
  });
}

export function buildSkyRelic(world:World):TableRelic{
  switch(world){
    case "storm": return storm();
    case "forge": return forge();
    case "orrery": return orrery();
    case "eclipse": return eclipse();
    case "transit": return transit();
    case "clock": return clock();
    case "crypt": return crypt();
    case "library": return library();
    default: throw new RangeError("No sky relic for "+world);
  }
}
