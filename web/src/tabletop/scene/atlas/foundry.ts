import {castingAge,crucibleCharge,deliverySeconds} from "./foundryCycle";
import {quench} from "./quench";
import {CircleGeometry, Color, DodecahedronGeometry, Group, InstancedMesh, Mesh, MeshStandardMaterial, Object3D, ShaderMaterial} from "three";
import {brass, gold, ink, metal, shine, sides, silver, tau, type Sculpt, type V, type Paint} from "../characters/sculpt";

const {cos,sin,PI}=Math;
const flat:V=[PI/2,0,0],iron=metal("#414756"),verdigris=metal("#327474");
function ramp(x:number){const p=Math.min(1,Math.max(0,x));return p*p*(3-2*p);}
const mix=(a:number,b:number,t:number)=>a+(b-a)*t;
function plate(m:Sculpt,p:Paint,x:number,y:number,z:number,w:number,d:number,h:number){
  m.loft(p,[[0,.93,.93],[.12,1,1],[.86,1,1],[1,.91,.91],[1,0,0]],(v,a)=>{
    const edge=(u:number)=>Math.sign(u)*Math.abs(u)**.28;
    const scale=Math.hypot(v.x,v.z);
    v.set(x+edge(sin(a))*w*scale,y+h*v.y,z+edge(cos(a))*d*scale);
  },undefined,16,1);
}

// Four charges share a single barrow. Stock is refilled from a covered bin
// while the last charge is still on the belt, across the 32-second seam.
function oreTender(m:Sculpt) {
  const wagon=m.branch("pit cart",[0,0,-274]);
  const bucket=wagon.branch("barrow pivot",[0,14,12]);
  plate(bucket,brass,0,0,-13,14,14,2);
  for(const s of sides){
    plate(bucket,verdigris,s*13,0,-13,1.5,14,10);
    plate(bucket,gold,s*13,9,-13,1.7,14,1.5);
    for(const d of [-23,-5]){
      plate(bucket,brass,s*14.4,.4,d,.68,1.35,9);
      for(const h of [2,8])bucket.gem(gold,[s*15,h,d],[.68,.82,.82]);
    }
    bucket.sweep(brass,[[11,2,-24,1.6],[11,3,-31,1.7],[9,6,-42,1.4]],s);
    wagon.line(iron,[[s*11,6,-8],[s*11,14,12],[s*11,6,16]],1.8);

  }
  plate(bucket,brass,0,0,-26,13,1.5,10);
  wagon.sweep(iron,[[-18,8,10,1.7],[18,8,10,1.7]],1,9,[0,1,0],1);
  const wheels=wagon.branch("bronze axle",[0,8,10]);
  for(const s of sides){
    wheels.bezel(ink,[s*16,0,0],6,6,1.6,[0,PI/2,0],16);
    wheels.bezel(gold,[s*16,0,0],5.5,5.5,.64,[0,PI/2,0],16);
    for(let i=0;i<6;i++)wheels.line(brass,[[s*16,0,0],[s*16,6*cos(i*tau/6),6*sin(i*tau/6)]],.75);
    wheels.gem(gold,[s*16,0,0],[2.1,2.1,2.1]);
  }
  wheels.close();

  // A small mine keeper in a leather apron with a hinged brass lamp.
  const miner=wagon.branch("kiln keeper",[0,10,-28]);
  const hide="#934c36", coat="#225556";
  miner.loft(coat,[[-5,7,6],[1,9,7],[7,9,6],[12,6,5],[14,2,2]]);
  miner.loft(hide,[[-4,8,7],[0,9,7.6],[1,9,7.6],[1.6,8,6]]);
  miner.gem(gold,[0,.4,7],[2,2,1],0,4);
  // Crossed apron straps, stitched waist and the keeper's tool pouch.
  miner.loft(ink,[[-.6,9.1,7.8],[.9,9.1,7.8]]);
  for(const s of sides){
    miner.line(hide,[[6,1,5],[6,10,4],[5,13,0],[5,11,-4],[-5,1,-6.5]],1.14,s);
    miner.gem(brass,[s*6,8,5],[1.4,1.5,.65]);
  }
  plate(miner,hide,4,-3,-7,3.4,2,5);
  plate(miner,brass,4,.5,-7,3.5,2.1,1);
  miner.gem(gold,[4,-.5,-9],[.9,.9,.45]);
  const skull=miner.branch("ore keeper hood",[0,16,1]);
  skull.loft("#965338",[[-6,3,5,2],[-4,7,8,2],[0,9,9],[5,8,8],[7,5,6],[7,0,0]]);
  skull.loft(verdigris,[[2,10,10],[3,11,11],[4,9,9],[8,6,6],[9,0,0]]);
  skull.bezel(brass,[0,3,0],10,10,1,flat,20);
  skull.bezel(gold,[0,5,9],2.9,2.9,.77);
  skull.gem(shine("#fff2b9"),[0,5,10],[2.3,2.3,1.5]);
  skull.oval(ink,[0,-2,10.4],[2,1.3,1.4]);
  skull.line(brass,[[0,4,-9],[0,8,-6],[0,9.3,0],[0,8,6],[0,5,8]],.86);
  skull.bezel(iron,[0,4.4,0],8.9,8.9,.82,flat,24);
  for(let j=1;j<8;j++){
    const a=j*PI/4;
    skull.gem(gold,[9*sin(a),4.5,9*cos(a)],[.65,.74,.65]);
  }
  const feet: Group[]=[];
  for(const s of sides){
    skull.sweep(hide,[[6,0,-1,3],[11,2,-1,2.7],[16,5,-3,.13]],s,9);
    skull.bezel(brass,[s*4,0,9],2.42,2.68,.5,[0,s*.32,0],14);
    skull.line(iron,[[6,.2,8],[9,.4,3],[9,.5,-1]],.7,s);
    skull.line(brass,[[3,4,-8],[5,7,-5],[5,8,0],[4,6,7]],.44,s);
    skull.oval(ink,[s*4,-.2,8.5],[2,2.7,1.2]);
    skull.oval(shine("#ffd176"),[s*4,.3,9.7],[.94,1.25,.6]);
    skull.sweep("#ead4ae",[[1,-3.6,10,2.1],[4,-3,9.2,2],[8,-1.2,6,.2]],s,9);
    const boot=wagon.branch("clog",[s*4,7,-29]);
    boot.oval(ink,[0,-4,1],[3.7,3.3,5.8]);
    boot.line(hide,[[0,6,0],[0,-4,1]],2.55);
    boot.oval(hide,[0,-5.9,1],[3.78,1.2,5.9]);
    boot.bezel(brass,[0,-1,0],2.7,2.7,.54,flat,12);
    boot.close();feet.push(boot.bone);
  }
  skull.close();miner.close();wagon.close();
  // The hands follow the actual handle ends. Telescoping leather gauntlets
  // bridge shoulder to grip throughout the tilt.
  const gloves=sides.map(s=>{
    const arm=wagon.branch("keeper gauntlet");
    arm.loft(coat,[[0,2,2],[.28,2.8,2.8],[.62,2.25,2.25],[.7,3,3],[.81,3,3],[1,2,2]]);
    arm.loft(hide,[[.58,2.45,2.45],[.69,3.23,3.23],[.83,3.1,3.1],[1,2.14,2.14]]);
    arm.loft(brass,[[.67,3.26,3.26],[.72,3.33,3.33]]);
    bucket.oval(hide,[s*7,6.6,-41],[1.52,1.5,1.8]);
    arm.close();
    bucket.oval(hide,[s*9,6,-42],[2.8,2.6,2.7]);
    return arm.bone;
  });
  bucket.close();
  const handle=new Object3D(), up=new Object3D().position.set(0,1,0);
  // A raised approach takes the axle over the crucible rim. Wheels,
  // handles and the keeper all follow the same carriage transform.
  for(const s of sides){
    const x=s*16;
    m.sweep(iron,[[x,1,-303,2],[x,1,-264,2],[x,10,-240,2],[x,21,-210,2],[x,25,-200,2]],1,9,[0,1,0],3);
    for(const [z,h] of [[-242,8],[-220,19],[-206,24]]){
      m.line(brass,[[x,0,z],[x,h,z]],1.7);
      m.gem(gold,[x,h,z],[2.4,2,2.4]);
    }
    m.line(iron,[[-28,0,-274+s*9],[-28,49,-274+s*9]],1.65);
    m.line(iron,[[-28,17,-274+s*9],[-16,38,-274+s*9]],1.45);
  }
  // An open trough, sloped continuously from the hinged cart to the barrow.
  const lip:V[]=[[-35,64,-274],[-26,53,-274],[-17,42,-274],[-8,31,-274]];
  m.sweep(iron,lip.map(([x,y,z])=>[x,y,z,11,1.2]),1,8,[0,1,0],3);
  for(const s of sides){
    m.sweep(brass,lip.map(([x,y,z])=>[x,y+2,z+s*10,.95,4]),1,8,[0,1,0],3);
    m.line(gold,lip.map(([x,y,z])=>[x,y+6,z+s*10]),.64,1,6,3);
  }
  const geom=new DodecahedronGeometry(1,0);
  const ore=new InstancedMesh(geom,new MeshStandardMaterial({roughness:.72,metalness:.42,flatShading:true}),16);
  ore.frustumCulled=false;m.bone.add(ore);
  const temp=new Object3D(), tint=new Color();
  const oreColors=["#9e725c","#b48759","#6d5d6b","#946f53"];
  // Four offset lanes keep each rock on its own path. The front row
  // leaves first, so a later rock can never roll through a settled one.
  const pile=[
    [8,-5,0],[7,1,0],[6,7,0],[1,8,0],[-4,7,0],[-8,2,0],
    [-8,-5,0],[-3,-8,0],[3,-8,0],[1,-2,0],[-3,2,0],
    [4,-4,4.9],[3,3,5.7],[-4,-3,5.2],[-2,6,4.8],[0,0,9.4],
  ];
  const parcel=Array.from({length:16},(_,i)=>{
    const lane=i%4,row=i>>2;
    const radius=1.8+.6*sin(i*11.67+.75)**2;
    const side=row%2===0?1:-1;
    const x=(lane-1.5)*4.72+.22*sin(i*5.7);
    const order=[2,3,0,1][row];
    const [bx,bz,level]=pile[4*order+lane];
    const lead=(8-bz)/16;
    const release=4.83+.84*lead+.035*sin(i*3)-level*.018;
    return {radius,side,order,bx,bz,level,release,
      cartX:x+.23*cos(i*3),cartZ:side*(2.65+.23*sin(4*i)),
      cartY:1.15+radius+(row>=2?4.6:0)+.31*cos(i*5)};
  });
  let cradle:ReturnType<Group["getObjectByName"]>, mine:typeof cradle;
  const target=new Object3D().position;
  return (time:number)=>{
    const cycle=time%deliverySeconds;
    const march=ramp((cycle-2.12)/2.55)-ramp((cycle-7.2)/3.54);
    const tip=ramp((cycle-4.62)/1.14)-ramp((cycle-6.28)/.87);
    wagon.bone.position.set(0,24*march, -274+64*march);
    bucket.bone.rotation.x=1.16*tip;
    wheels.bone.rotation.x=68*march/6;
    const stride=sin(PI*march*5)*sin(PI*march);
    miner.bone.position.set(.7*stride,10+1.4*Math.abs(stride)+6*tip,-28+15*tip);
    miner.bone.rotation.x=.21*march-.45*tip;
    skull.bone.rotation.x=.15*march+.39*tip+.07*sin(time*2);
    skull.bone.rotation.y=.21+.27*sin(time*1.16)+.27*march;
    feet.forEach((leg,j)=>{
      leg.position.z=-29+15*tip+(j?1:-1)*stride*4;
      leg.position.y=7+2.5*tip+2*Math.max(0,(j?1:-1)*stride);
      leg.scale.y=1+tip*.36;
    });
    for(let j=0;j<2;j++){
      const s=sides[j],arm=gloves[j];
      arm.position.set(s*7,9,1).applyQuaternion(miner.bone.quaternion).add(miner.bone.position);
      handle.position.set(s*9,6,-42).applyQuaternion(bucket.bone.quaternion).add(bucket.bone.position).sub(arm.position);
      arm.scale.y=handle.position.length();
      arm.quaternion.setFromUnitVectors(up,handle.position.normalize());
    }
    if(!mine && m.bone.parent && m.bone.parent.children.length>1){
      cradle=m.bone.parent.getObjectByName("tipping cradle");
      mine=m.bone.parent.getObjectByName("basalt adit");
    }
    const height=m.bone.scale.y;
    let count=0;
    for(const [i,stone] of parcel.entries()){
      const {radius,side,order,cartX,cartY,cartZ,bx,bz,level,release}=stone;
      // A single delivery starts at the mine and continues across the
      // loop boundary until all sixteen pieces are below the melt.
      const t=cycle<11?cycle+48:cycle;
      const lane=i%4;
      const start=12.8+Math.floor(i/8)+(side>0?.15:0)+.09*lane;
      const unload=46.36+.255*order+.035*sin(7*i);
      const v=temp.position;
      const r=radius/height;
      let roll=0;
      if(t<start || t>55)continue;
      if(t<unload+.35){
        if(!cradle?.parent||!mine)continue;
        const slide=Math.min(1,(t-start)/.57);
        const fall=Math.max(0,Math.min(1,(t-start-.57)/.49));
        const release=ramp((t-unload)/.35);
        v.set(cartX,cartY,cartZ+(8-cartZ)*release)
          .applyMatrix4(cradle.matrix).applyMatrix4(cradle.parent.matrix);
        if(fall<1){
          const u=slide*slide;
          target.set(10+16*u,36-8*u,side*(2.5+8.5*(1-slide)**2)).applyMatrix4(mine.matrix);
          v.set(mix(target.x,v.x,fall),mix(target.y,v.y,fall*fall),mix(target.z,v.z,fall));
        }
        v.y/=height;
        // Clear the opened tailgate before taking the slope.
        v.lerp(target.set(-31,61+1.55*r,-274-cartX),release**3);
        roll=slide*4+fall*2+release*2;
      }else{
        const u=Math.min(1,(t-unload-.35)/.82);
        const land=Math.max(0,Math.min(1,(t-unload-1.17)/.53));
        const spill=Math.max(0,Math.min(1,(t-48-release)/.43));
        const pour=Math.max(0,Math.min(1,(t-48-release-.43)/.79));
        if(land<1){
          const d=u*(.56+.44*u);
          v.set(-31+23*d,61-28.9*d+1.55*r+.42*Math.abs(sin(PI*3*d)),
            -274-cartX);
          // Deposit the far stones first, distributing the load across
          // the barrow without intersecting the raised side rail.
          v.z=mix(-274-cartX,-275+bz,land);
          v.x=mix(v.x,bx,land);
          v.y=mix(v.y,16+r+level,land*land);
        }else{
          v.set(bx,2+r+level*(1-spill),mix(-13+bz,1,spill*spill))
            .applyQuaternion(bucket.bone.quaternion).add(bucket.bone.position).add(wagon.bone.position);
          if(pour>0){
            v.z=mix(v.z,-175+.67*bz,pour);
            v.y=mix(v.y,8,pour*pour);
          }
          if(pour>=1)continue;
        }
        roll=8+u*9+land*2+4*spill+6*pour;
      }
      temp.rotation.set(i+roll*.62,i*2.4,1.77*i-roll);
      temp.scale.set(radius,radius*.96/height,radius*1.04);
      temp.updateMatrix();
      ore.setMatrixAt(count,temp.matrix);
      ore.setColorAt(count++,tint.set(oreColors[i%4]));
    }
    ore.count=count;
    ore.instanceMatrix.needsUpdate=true;
    if(ore.instanceColor)ore.instanceColor.needsUpdate=true;
  };
}

// The two machines use separate flywheels but the same travel clock as the
// billet. The ram only descends while the carriage is locked at its stop.
function press(m:Sculpt,z:number,side:number,second:boolean) {
  const steel=metal("#90a3b2");
  plate(m,iron,0,1,z,29,19,6);
  plate(m,brass,0,7,z,17,14,5);
  plate(m,steel,0,12,z,19,17,2);
  for(const s of sides){
    plate(m,iron,side*26,0,z+s*14,5,6,32);
    plate(m,brass,side*26,26,z+s*14,5.5,6.5,6);
    m.gem(gold,[side*26,33,z+s*14],[4,3,4]);
  }
  m.sweep(steel,[[side*26,30,z-20,3.4],[side*26,30,z+20,3.4]],1,12,[0,1,0],1);
  const head=m.branch("drop hammer",[side*26,30,z]);
  head.line(brass,[[0,0,0],[-side*26,0,0]],4,1,12);
  const x=-side*26;
  plate(head,iron,x,-10,0,11,second?17:14,15);
  plate(head,steel,x,-10.5,0,11.2,second?17:14,3);
  plate(head,brass,x,4,0,12,13,4);
  plate(head,iron,x,8,0,8,9,2);
  head.bezel(gold,[x,10,0],5,6,1.3,flat,12);
  head.gem(shine(second?"#59e6ee":"#ffb832"),[x,11,0],[3,2,4]);
  // A keyed trunnion and two ribbed cheeks turn with the ram.
  for(const s of sides){
    head.bezel(brass,[0,0,s*21],5,5,1.35,undefined,16);
    head.gem(iron,[0,0,s*21],[4.6,4.6,1.9]);
    head.line(gold,[[-3,0,s*22.8],[3,0,s*22.8]],.72);
    plate(head,brass,x+s*9.5,-7,0,1.9,second?17.3:14.3,12);
    for(const d of [-9,9])head.gem(silver,[x+s*9.5,8,d],[1.33,1.15,1.33]);
  }
  head.close();
  const shard=new DodecahedronGeometry(1,0);
  const burst=new InstancedMesh(shard,new MeshStandardMaterial({color:"#ffb95d",emissive:"#ff6415"}),32);
  const drop=new Object3D();
  burst.frustumCulled=false;
  m.bone.add(burst);
  return (since:number,ash:number)=>{
    // Meet the uncompressed face first, then follow its change in thickness.
    const hit=ramp((since+.38)/.38)*(1-ramp((since-.09)/.64));
    const compression=ramp(since/(second ? .075 : .09));
    const contact=7.8*(second ? .775-.12*compression : 1-.225*compression);
    head.bone.rotation.z=-side*mix(1.16,Math.asin((contact-5.5)/26),hit);
    const u=since/.62;
    burst.visible=u>0&&u<1&&ash<.4;
    if(burst.visible){
      for(let i=0;i<burst.count;i++){
        const angle=i*2.4,v=Math.max(0,Math.min(1,(u-.065*(i%4))/(.8-.13*(1+cos(i*3.2)))));
        const r=10+v*(11+10*Math.abs(cos(i*7))), radius=.85*sin(v*PI)*(1-ramp(ash/.4));
        drop.position.set(r*cos(angle),19+v*(44+20*sin(i*6.8)-(48+20*sin(i*6.8))*v),z+r*sin(angle));
        drop.rotation.set(v*9,angle+v*4,v*14);
        drop.scale.set(.46*radius,radius*1.65,radius*.57);
        drop.updateMatrix();burst.setMatrixAt(i,drop.matrix);
      }
      burst.instanceMatrix.needsUpdate=true;
    }
  };
}

export const linePeriod=deliverySeconds;
const stagger=(t:number,hit:number)=>((t-hit+32+4)%8)-4;

// Distances measured along the conveyor, in the same coordinates used
// for the anvils, induction cage, chain lift and covered discharge.
export function workPosition(t:number){
  return -135+57*ramp((t-1.38)/1.75)+75*ramp((t-4.04)/1.6)
    +69*ramp((t-7.55)/1.59)+75*ramp((t-10.62)/1.9)
    +145*ramp((t-14.78)/4.42);
}

// Keep the tray above the two-unit tank floor and the stamp underwater.
const basketHeight=(elapsed:number)=>14-9.8*ramp(elapsed/.61)*(1-ramp((elapsed-1.37)/.78));

function stock(m:Sculpt) {
  const blank=m.branch("tracked workpiece");
  plate(blank,metal("#ffffff"),0,0,0,9.6,11.8,7.4);
  plate(blank,silver,0,7.4,0,7.2,9.2,.4);
  const mark=blank.branch("coined mark");
  mark.bezel(brass,[0,7.8,0],5.4,5.4,.7,flat,16);
  mark.gem(verdigris,[0,7.9,0],[4,1.1,4]);
  for(const s of sides)plate(mark,brass,0,7.75,s*8,7.2,.76,.55);
  mark.close();
  const piece=blank.close();
  const mesh=piece.children.find(o=>o instanceof Mesh) as Mesh;
  const dye=mesh.geometry.getAttribute("color"),finish=mesh.geometry.getAttribute("finish");
  const tint=new Color(),cold=new Color("#87a9be"),red=new Color("#c42e10"),golden=new Color("#ffcd54");
  let lastHeat=-1;
  return (t:number,ash:number)=>{
    piece.visible=t<19.6 && t>=.2;
    if(!piece.visible)return;
    const fill=ramp((t-.2)/.98),strike=ramp((t-3.48)/.09),stamp=ramp((t-9.75)/.075);
    const z=workPosition(t);
    piece.position.set(0,basketHeight(t-12.55),z);
    piece.scale.set(.12+.88*fill+.11*strike+.08*stamp,fill*(1-.225*strike-.12*stamp),.14+.86*fill+.23*strike+.15*stamp);
    mark.bone.position.y=7.8*(1-stamp);
    mark.bone.scale.y=stamp;
    mark.bone.visible=stamp>0;
    // Cool continuously after the first strike. Only the quench takes
    // the material to blue steel, while it is completely immersed.
    const heat=Math.max(0,Math.min(1,1-.64*ramp((t-1.84)/3.9)+.6*ramp((t-5.63)/1.74)
      -.32*ramp((t-8.71)/3.48)-.64*ramp((t-12.95)/.66)))*(1-.58*ash);
    if(heat===lastHeat)return;
    lastHeat=heat;
    tint.copy(cold).lerp(red,Math.min(1,heat*2)).lerp(golden,Math.max(0,2*heat-1));
    for(let i=0;i<dye.count;i++){
      dye.setXYZ(i,tint.r,tint.g,tint.b);
      finish.setXYZ(i,.34,.72-.45*heat,heat*.88);
    }
    dye.needsUpdate=finish.needsUpdate=true;
  };
}

export function foundry(m:Sculpt) {
  const tender=oreTender(m);
  const makePress=press(m,-78,-1,false),coinPress=press(m,66,-1,true);
  const red=shine("#f64a13",1.15), yellow=shine("#ffc556",1.3);
  const bed=metal("#344054");
  // Cast iron supports and open rollers. Leave the lift well clear.
  for(const s of sides){
    plate(m,bed,20*s,0,62,3,225,9);
    plate(m,brass,20*s,9,62,3,225,3);
    plate(m,gold,20*s,11.9,62,1,225,.68);
    for(let i=0;i<30;i++)m.gem(iron,[s*20,12.8,-154+15*i],[1.5,1,1.5],0,6);
  }
  for(let j=-10;j<20;j++){
    const z=14*j;
    if(Math.abs(z+135)<20||Math.abs(z+78)<20||Math.abs(z-66)<20||Math.abs(z-141)<32)continue;
    m.sweep(metal(j%2?"#828fa0":"#68788e"),[[-18,9,z,5],[18,9,z,5]],1,10,[0,1,0],1);
    m.line(ink,[[-17,13.3,z],[17,13.3,z]],.48);
  }
  // Lined crucible and casting lip. The molten stream fills the mould
  // before its first movement. The lamps follow the actual pool level.
  const z=-178;
  m.loft(iron,[[0,19,19,z],[10,25,25,z],[27,25,25,z],[28,20,20,z],[12,17,17,z]],undefined,undefined,18,1);
  for(const y of [7,16,27])m.bezel(y===27?gold:brass,[0,y,z],25,25,1.6,flat,20);
  const flow={value:0},cooling={value:0};
  const pool=new Mesh(new CircleGeometry(20.1,40),new ShaderMaterial({
    uniforms:{flow,cooling},
    vertexShader:`
      varying vec2 v;
      void main(){
        v=position.xy*.05;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      uniform float flow,cooling;
      varying vec2 v;
      void main(){
        float r=length(v);
        vec2 q=v+vec2(.08*sin(9.*v.y+flow),.06*sin(5.*v.x-flow));
        float swirl=sin(length(q)*19.-flow*2.2+sin(q.y*6.+flow));
        float slag=smoothstep(.38,.94,r+.072*swirl);
        float veins=smoothstep(.36,1.,swirl)*(.5+.5*sin(flow*2.+q.x*7.));
        vec3 molten=mix(vec3(1.,.39,.021),vec3(1.,.85,.23),veins);
        vec3 c=mix(molten,vec3(.83,.052,.004),slag);
        gl_FragColor=vec4(c*(1.-cooling*.7),1.);
        #include <colorspace_fragment>
      }`,
  }));
  pool.rotation.x=-PI/2;
  pool.position.set(0,24,z);
  m.bone.add(pool);
  plate(m,iron,0,22,-149,6,10,3);
  for(const x of [-5,5])m.sweep(brass,[[x,28,-159,1.4],[x,27,-149,1.4],[x,25,-138,1.4]],1,9,[1,0,0]);
  // A submerged uptake feeds the spout even on the last, shallow pour.
  m.sweep(brass,[[0,11,-164,3.4],[0,28,-164,3.4],[0,29,-157,3.4]],1,10,[1,0,0],3);
  const gauges=Array.from({length:3},(_,i)=>{
    const light=m.branch("Melt measure",[25,13+5*i,-178]);
    light.oval(yellow,[0,0,0],[1.7,1.7,2.8]);
    m.oval(iron,[24,13+5*i,-178],[2.3,2.35,3.7]);
    light.bone.position.x=26;
    return light.close();
  });
  const pour=m.branch("casting lip",[0,30,-164]);
  pour.sweep(red,[[0,-1,0,3],[0,-1.5,13,3.6],[0,-3,24,3.4],[0,-5,29,2.65],[0,-15,29,2.3]],1,10,[1,0,0],3);
  pour.sweep(yellow,[[0,1,-2,1.4],[0,.55,12,1.4],[0,-1,24,1.4],[0,-5,29,1.4],[0,-13,29,1.4]],1,7,[1,0,0],4);
  pour.close();
  const mould=m.branch("casting mould",[0,14,-135]);
  plate(m,iron,0,6,-135,13,14,7.93);
  plate(m,brass,0,5,-135,14,15,2);
  for(const s of sides){
    plate(mould,brass,11*s,0,0,1.2,14,7);
    plate(mould,brass,0,0,s*13,12,1,7);
  }
  mould.close();

  const coils=m.branch("induction glow",[0,19,-3]);
  for(let i=-2;i<=2;i++){
    const ring=i*8;
    m.bezel(brass,[0,19,ring-3],19,15,2.4,undefined,20);
    coils.bezel(red,[0,0,ring],16.8,12.6,1.7,undefined,18);
    for(const s of sides)plate(m,iron,19*s,0,ring-3,3,2.8,20);
  }
  coils.close();

  // A rail-guided basket descends into the tank. Both curved pipes carry
  // a continuous visible stream all the way down to the water.
  const bath=141;
  plate(m,verdigris,0,0,bath,27,29,2);
  for(const s of sides){
    plate(m,verdigris,25*s,1,bath,2.5,29,17);
    plate(m,gold,25*s,18,bath,3,29,1);
    plate(m,verdigris,0,1,bath+s*27,24,2,11);
    for(const h of [5,20,25])m.bezel(verdigris,[31*s,h,bath],3.65,3.65,1.1,flat,14);
    m.bezel(gold,[17*s,29,bath],3.4,3.4,.86,flat,14);
    for(const d of [-21,21]){
      plate(m,brass,25*s,1,bath+d,3.1,2,18.5);
      m.gem(gold,[25*s,19.5,bath+d],[1.4,.85,1.4]);
    }
    m.sweep(brass,[[31,0,bath,3.3],[31,30,bath,3.3],[19,33,bath,3.3],[17,29,bath,3.3]],s,10,[0,0,1],3);
    m.sweep(shine("#68dede",.31),[[17,29,bath,2.2],[16,20,bath,1.74],[16,12,bath,2.45]],s,8,[0,0,1]);
  }
  const cool=quench(m.bone,bath);
  const lift=m.branch("basket",[0,14,bath]);
  plate(lift,iron,0,-2,0,14,18,2);
  for(const s of sides)plate(lift,brass,s*15,-2,0,1,20,5);
  lift.close();
  // The pressings physically pass beneath the shipping hall roof.
  for(const s of sides){
    plate(m,iron,23*s,0,263,4,45,32);
    for(const d of [220,251,299])plate(m,brass,23*s,0,d,6,3,34);
  }
  plate(m,bed,0,31,263,29,46,5);
  plate(m,ink,0,0,305,25,3,32);
  for(let i=0;i<6;i++)plate(m,brass,0,36,222+i*15,28,1.3,1);
  m.bezel(gold,[0,37,263],14,14,1.2,flat,18);
  m.gem(verdigris,[0,37,263],[8,2,11]);
  const bars=Array.from({length:3},()=>stock(m));
  return (story:number,energy:number,_p:number,ash:number)=>{
    tender(story);
    const age=castingAge(story);
    const casting=ramp(age/.28)*(1-ramp((age-.96)/.26));
    const phase=story*5*tau/linePeriod;
    const charge=crucibleCharge(story);
    pool.position.y=13.4+13.5*charge+.16*sin(phase*6);
    pool.scale.setScalar((17.5+2.8*charge)/20.1);
    for(let i=0;i<gauges.length;i++)gauges[i].visible=charge*3>i+.08;
    flow.value=phase;cooling.value=ash;
    pour.bone.visible=casting>0;
    pour.bone.scale.set(casting*(1-.72*ash),1,ramp(age/.22));
    mould.bone.position.y=14-9*ramp((age-1.13)/.32)*(1-ramp((age-3.14)/.64));
    makePress(stagger(age,3.48),ash);
    coinPress(stagger(age,9.75),ash);
    const reheating=ramp((age-5.1)/.83)*(1-ramp((age-7.34)/.65));
    coils.bone.scale.setScalar(.95+.08*reheating+.035*energy);
    const dunk=stagger(age,12.55);
    lift.bone.position.y=basketHeight(dunk);
    cool(story,sin(PI*ramp((dunk-.08)/2.2)));
    for(let i=0;i<3;i++)bars[i](age+8*i,ash);
  };
}
