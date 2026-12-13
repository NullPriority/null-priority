import { Group, Vector3 } from "three";
import { Sculpt, enamel, metal, satin, gold, brass, silver, shine, sides, tau, type V, type Paint, type Section } from "../characters/sculpt";
import type { World } from "../worlds";
import type { TableRelic } from "./relicTypes";

type Pose = TableRelic["pose"];
const { sin, cos, PI } = Math;
const oldGold=metal("#a56c3c"), bronze=metal("#623e34"), dark=metal("#252034"), jade=metal("#288881");
const honey=shine("#fba642",.53), sun=shine("#fff2b2",.9), frost=shine("#9cf6ff",.65);
const silk=satin("#f5e6cb"), pearl=satin("#ffe9d5");
const yAxis:V=[0,1,0],zAxis:V=[0,0,1],xAxis:V=[1,0,0];

function wire(m:Sculpt,paint:Paint,pts:V[],r=.5,side=1,axis:V=zAxis){
  m.sweep(paint,pts.map(([x,y,z])=>[x,y,z,r]),side,6,axis,2);
}
function brush(m:Sculpt,paint:Paint,pts:Section[],side=1,axis:V=zAxis,n=10){
  m.sweep(paint,pts,side,n,axis,2);
}
function stone(m:Sculpt,paint:Paint,x:number,y:number,z:number,rx:number,ry:number,rz:number){
  m.oval(paint,[x,y,z],[rx,ry,rz],[0,0,0],12,7);
}
function footRing(m:Sculpt,r:number,y:number,color:Paint,rim:number){
  m.bezel(color,[0,y,0],r,r,rim,[PI/2,0,0],28);
}
function mountedGem(m:Sculpt,x:number,y:number,z:number,rx:number,ry:number,color:Paint,slope=0){
  m.gem(gold,[x,y,z],[rx,ry,1.04],slope,8);
  m.gem(color,[x,y,z+.87],[rx*.73,ry*.76,1.13],slope,6);
}
function plinth(m:Sculpt,r:number,paint:Paint,facets=12){
  m.loft(paint,[[.85,.82*r,.82*r],[1.1,r,r],[3,r,r],[4,.93*r,.93*r],[5.5,.90*r,.90*r],[6.5,.79*r,.79*r],[6.56,.01,.01]],undefined,undefined,facets,1);
  footRing(m,r*.95,3.7,oldGold,1);
  footRing(m,r*.75,6.8,gold,.59);
}

function seedLantern(m:Sculpt):Pose{
  // A split copper root supports the eye of the lantern. The lampshade,
  // stamens and pendant each pivot about their own suspension point.
  plinth(m,27,metal("#274840"));
  // Gold struts and pierced leaf guards on the lacquer stand.
  for(let i=0;i<11;i++){
    const a=i*tau/11;
    m.oval(i%2?gold:jade,[21*cos(a),6.3,21*sin(a)],[2.7,1.5,2.7],[0,a,0],8,5);
  }
  for(const side of sides){
    brush(m,bronze,[[4,4,9,4],[23,7,4,5.5],[32,15,-7,3.9],[32,39,-22,2.4],[16,57,-27,2.6],[0,60,-25,2]],side);
    wire(m,gold,[[6,9,11],[21,11,5],[29,17,-5],[30,38,-20],[16,58,-24],[0,62,-24]],.93,side);
    brush(m,jade,[[26,29,-15,1.4],[37,33,-22,4.3,2.2],[43,43,-23,.12]],side);
    wire(m,gold,[[26,29,-13],[37,35,-19],[42,42,-21]],.64,side);
    wire(m,oldGold,[[5,6,8],[10,6,17],[18,7,14],[27,14,5],[29,31,-12]],1.08,side);
    for(let i=0;i<3;i++){
      const z=-17+i*4;
      m.bezel(i%2?gold:jade,[32*side,33-i*4.8,z],3.75,3.22,.69,[.82,0,.51*side],12);
    }
    for(let k=0;k<3;k++){
      const a=-1+k*.92;
      brush(m,metal(k===1?"#509a6e":"#397657"),[[12,6,12,1],[23+9*sin(a),9,16+9*cos(a),5.6,1.9],
        [34+15*sin(a),12+5*k,18+15*cos(a),.1]],side,yAxis);
      wire(m,oldGold,[[12,7,12],[23+9*sin(a),11,16+9*cos(a)],[34+15*sin(a),13+5*k,18+15*cos(a)]],.58,side,yAxis);
    }
  }
  m.bezel(gold,[0,59,-25],5.4,5.4,1.28,[0,.16,0],16);
  const lantern=m.branch("pendulum",[0,59,-23]);
  // The forward draw of the supporting roots keeps the entire amber cell visible.
  wire(lantern,gold,[[0,0,0],[0,-4,6],[0,-7,9]],1.08,1,xAxis);
  const glass=lantern.branch("enamel",[0,-9,11]);
  glass.loft(metal("#205359"),[[-4,18,18],[-3,20,20],[1,14,14],[3,9,9],[6,3,3],[8,1,1]],
    (v,a,u)=>{v.y+=sin(8*a)*1.45*(1-u)},undefined,32,2);
  glass.loft(shine("#ff9e2b",.41),[[-31,7,7],[-28,13,13],[-18,17,17],[-10,16,16],[-4,13,13]],
    undefined,(_,v)=>.59+.82*sin(PI*v),24,2);
  for(const [y,r] of [[-4,18],[-6,14],[-27,14],[-31,8],[2,11]])footRing(glass,r,y,gold,.77);
  const petals:Group[]=[];
  for(let i=0;i<8;i++){
    const a=i*tau/8;
    const at=(r:number,y:number):V=>[r*sin(a),y,r*cos(a)];
    wire(glass,dark,[at(15,-4),at(17.5,-13),at(16.6,-20),at(12,-28),at(6,-32)],1.17,1,xAxis);
    wire(glass,gold,[at(16,-4),at(18.5,-13),at(17.6,-20),at(13,-28)],.48,1,xAxis);
    wire(glass,gold,[at(3,5.7),at(9,4),at(14,1.35),at(20,-2.4)],.85,1,yAxis);
    wire(glass,brass,[at(8,3.7),at(10,5),at(14,4.4),at(17,-.8)],.6,1,yAxis);
    stone(glass,sun,...at(14,2.2),1.36,1.36,1.36);
    stone(glass,jade,...at(20,-2.8),1.56,1.44,1.56);
    const petal=glass.branch("calyx-"+i,at(8,-29));
    petal.leaf(metal(i%2?"#318064":"#458864"),[[-1,0,1],[-4,7,7],[-3,14,11],[0,19,13],[3,14,11],[4,7,7],[1,0,1]],1.3,1,14);
    wire(petal,gold,[[0,0,3],[0,8,10],[0,18,14]],.61);
    mountedGem(petal,0,9,11,2.1,3.5,honey);
    petals.push(petal.close());
  }
  const pendant=glass.branch("bell",[0,-32,0]);
  stone(pendant,gold,0,-1,0,4,2.4,4);
  pendant.loft(shine("#aaff82",.78),[[-10,.18,.18],[-4,2.7,2.7],[-2,.55,.55]],undefined,undefined,9,2);
  pendant.close();glass.close();lantern.close();
  const lights=Array.from({length:3},(_,i)=>{
    const dot=m.branch("mote-"+i);
    stone(dot,shine("#dafa72",.92),0,0,0,1.24,1.22,1.25);
    return dot.close();
  });
  return (t,p)=>{
    lantern.bone.rotation.set(-.35+.063*sin(1.9*t)-.134*p,.11*sin(t),.127*sin(2.2*t)+p*.19*sin(4.15*t));
    pendant.bone.rotation.z=-.16*sin(2.2*t-.9)-.29*p*sin(4*t-1.1);
    glass.bone.rotation.y=.25*sin(.79*t)+.48*p;
    for(const [i,petal] of petals.entries())petal.rotation.set(.068+p*(.69+.07*sin(4*t+i)),i*tau/8,0,"YXZ");
    for(const [i,dot] of lights.entries()){
      const a=t*1.1+i*1.51;
      dot.position.set((28+13*p)*cos(a),22+10*sin(a*3)+16*p,(28+13*p)*sin(a));
      dot.scale.setScalar(.6+.23*sin(a*5)+.56*p);
    }
  };
}

function scarab(m:Sculpt):Pose{
  // Inset sunstone and two enamel wing cases on a low basalt shrine.
  plinth(m,26,metal("#193546"),8);
  for(const side of sides){
    for(let i=0;i<3;i++){
      const h=10+5*i;
      m.gem(oldGold,[side*(16+i*6),h,-11+i*7],[5,h-1,4],-.28*side,5);
      m.gem(jade,[side*(16+i*6),h+2,-7+i*7],[3.5,h*.62,2],-.28*side,5);
    }
  }
  const body=m.branch("lapis guardian",[0,31,3]);
  body.bone.scale.setScalar(.949);
  const lapis=metal("#184471"),edge=metal("#75cbc2");
  body.loft(metal("#14273b"),[[-32,2,3],[-29,10,5],[-16,16,7],[-1,15,8],[9,11,7],[15,5,4],[16,.1,.1]],undefined,undefined,22,2);
  body.leaf(gold,[[-11,4,5],[-9,13,4],[0,17,4],[10,13,4],[11,5,6],[0,-3,8]],2.5,1,22);
  mountedGem(body,0,7,9,7,8,frost);
  const face=body.branch("mandibles",[0,13,0]);
  face.loft(lapis,[[-1,8,5],[3,9,5],[9,6,3],[10,.2,.2]],undefined,undefined,14,2);
  const fans:Group[]=[],shells:Group[]=[],pins:Group[]=[];
  for(const side of sides){
    for(let i=0;i<3;i++){
      const leg=body.branch("leg-"+side+"-"+i,[side*10,3-i*11,-3]);
      const knee=12-i*9;
      brush(leg,brass,[[0,0,0,1.3],[9,knee,-2,1.58],[11,knee+1,-3,1.22],[15,knee*1.32,-5,.9],[18,knee*1.72,-7,.24]],side,zAxis,7);
      stone(leg,edge,side*10,knee,-2,1.93,1.91,1.88);
      pins.push(leg.close());
    }
    stone(face,shine("#93eee6",.77),side*5.7,4.5,4,1.93,2.17,1.57);
    brush(face,gold,[[2,1,1,1.71],[10,7,2,1.86],[12,15,2,1.44],[8,18,2,.32]],side);
    wire(face,edge,[[4,1,1],[9,5,4],[12,8,4]],.63,side);
    const fin=body.branch("sun-fan-"+side,[side*10,1,-1]);
    // Etched shafts follow the convex primary feathers, which share a spar.
    for(let i=0;i<7;i++){
      const length=40-i*2.46,dy=23-i*7.65;
      const outline:V[]=[[.8,-1,0],[11,dy*.22+2,1],[length*.76,dy*.72+3,.34],[length,dy,0],[length*.78,dy*.73-3.1,-.2],[14,dy*.31-3,0]];
      fin.leaf(i%2?edge:lapis,outline,1.29,side,17);
      wire(fin,oldGold,[[2,0,1],[length*.54,dy*.39+1,2],[length*.83,dy*.74,1.5],[length,dy,.4]],.72,side);
      wire(fin,gold,[[length*.7,dy*.51,1.95],[length*.84,dy*.75,2],[length*.97,dy*.94,.9]],.42,side);
      fin.gem(i%2?frost:honey,[side*length*.77,dy*.68,2.15],[1.48,2.8,.71],-side*(PI*.5-Math.atan2(dy,length)),4);
    }
    fin.leaf(gold,[[1,4,1],[10,9,4],[19,6,2],[15,-6,4],[4,-11,1]],2,side,18);
    mountedGem(fin,side*11,1,6,4.1,6.3,jade,side*.44);
    fans.push(fin.close());
    const caseWing=body.branch("wing-case-"+side,[3*side,0,5]);
    caseWing.leaf(gold,[[0,-3,3],[10,1,1],[15,-13,-1],[11,-25,-1],[1,-33,-3]],6,side,26);
    caseWing.leaf(metal("#128981"),[[1,-5,5],[9,-2,4],[13,-13,2],[10,-24,2],[2,-29,1]],5.2,side,24);
    for(let i=0;i<3;i++)wire(caseWing,i===1?gold:lapis,[[4+i*2,-5,8.5],[5+i*2,-14,8.73],[3+i,-26,4]],.52,side);
    shells.push(caseWing.close());
  }
  for(let i=0;i<4;i++){
    const top=-6-i*5;
    body.leaf(i%2?jade:lapis,[[-7,top,6],[0,top-1,8],[7,top,6],[3,top-4,6],[0,top-5,7],[-3,top-4,6]],1.15,1,12);
    wire(body,gold,[[-6,top,7],[0,top-2,8.62],[6,top,7]],.56);
    body.gem(i%2?frost:honey,[0,top-1,8.7],[1.45,2.06,.57],0,4);
  }
  const disk=body.branch("sun",[0,37,2]);
  disk.bezel(oldGold,[0,0,0],12,12,1.21,[0,0,0],24);
  disk.bezel(gold,[0,0,.83],10.7,10.7,.5,[0,0,0],24);
  stone(disk,metal("#de6822"),0,0,0,10,10,6);
  stone(disk,honey,0,0,3,8,8,5);
  disk.gem(sun,[-2,2,8.1],[2,4,.7],-.34,5);
  for(let i=0;i<10;i++){
    const a=i*tau/10;
    disk.gem(i%2?gold:honey,[13.1*sin(a),13.1*cos(a),.38],[.77,2.47,.64],-a,4);
  }
  disk.close();face.close();body.close();
  return (t,p)=>{
    body.bone.position.y=31+sin(t*1.89)*1.7+p*8.2;
    body.bone.rotation.set(-1.11+.051*sin(t*2),.067*sin(1.65*t),.045*sin(1.13*t)+p*.11);
    face.bone.rotation.x=.08*sin(t*2.63)-p*.17;
    disk.bone.position.y=35+p*2;
    disk.bone.rotation.z=t*.27+p*.43;
    disk.bone.scale.setScalar(.82+p*.19);
    for(const [i,wing] of fans.entries()){
      const side=sides[i];
      wing.rotation.set(.04*sin(3*t),-side*(.31+.11*sin(2*t)+.27*p*sin(t*6)),side*(-.57+p*.77+.037*sin(t*2.7)),"ZXY");
      shells[i].rotation.set(-.09*p,-.28*p*side,.26*p*side);
    }
    for(const [i,pin] of pins.entries())pin.rotation.z=.064*sin(2*t+i*3.12)+p*.22*cos(4*t+i*.88);
  };
}

function glasswing(m:Sculpt):Pose{
  const wine=metal("#70305a"),sapphire=metal("#354584"),rose=shine("#ff6395",.38);
  // The flower sits horizontally in table space. Each glass wing has its
  // own leading edge and soldered tracery, folded around a separate hinge.
  for(let i=0;i<8;i++){
    const a=i*tau/8,edges:Section[]=[[1,4,0,1.2],[12,5,0,4.91,2.4],[23,10,0,5.4,2.65],[31,12,0,.1]];
    brush(m,i%2?wine:sapphire,edges.map(([x,y,z,r,d])=>[x*cos(a),y,x*sin(a),r,d]),1,yAxis);
    wire(m,gold,[[4*cos(a),6,4*sin(a)],[16*cos(a),9,16*sin(a)],[30*cos(a),13,30*sin(a)]],.62,1,yAxis);
  }
  stone(m,brass,0,6,0,10,6,10);
  stone(m,honey,0,9,0,7,5,7);
  const butterfly=m.branch("opal vessel",[0,28,1]);
  butterfly.bone.scale.setScalar(.864);
  brush(butterfly,dark,[[0,-31,0,.08],[0,-16,0,3.33],[0,1,0,4.7],[0,11,0,5.4],[0,16,0,2.9],[0,17,0,.1]],1,zAxis,14);
  for(let i=0;i<7;i++)mountedGem(butterfly,0,12-5*i,4-.18*i,2.72-.18*i,3.15,i%2?rose:frost);
  const wings:Group[]=[];
  for(const side of sides){
    wire(butterfly,gold,[[side*1.5,12,0],[side*3,23,2],[side*9,32,3],[side*14,34,4]],.58);
    stone(butterfly,rose,side*14,34,4,1.67,1.7,1.58);
    for(const upper of [true,false]){
      const wing=butterfly.branch((upper?"upper":"lower")+side,[side*2,upper?6:-3,0]);
      const panel:V[]=upper
       ? [[0,0,0],[8,15,1],[20,26,.4],[37,31,0],[47,32,-1],[44,21,1],[40,9,.2],[34,3,0],[22,-5,.6],[10,-5,1]]
       : [[1,3,0],[15,3,0],[32,2,1],[39,-6,1],[33,-22,0],[26,-28,0],[14,-27,0],[12,-35,0],[8,-27,0],[6,-13,0]];
      wing.leaf(dark,panel,2.25,side,28);
      wire(wing,gold,panel.concat([panel[0]]).map(([x,y,z])=>[x,y,z+.8]),.67,side);
      const facets:V[][]=upper?[
        [[3,2,2],[14,17,2],[30,26,2],[18,13,3]],
        [[5,1,2],[24,15,3],[43,28,1],[28,6,3]],
        [[7,-2,2],[22,1,2],[29,5,3],[24,-2,2]],
        [[31,4,2],[42,22,2],[40,11,2],[37,5,2]],
      ]:[
        [[4,0,2],[16,-2,3],[29,0,2],[23,-7,2]],
        [[4,-2,2],[19,-8,3],[23,-22,1],[12,-18,2]],
        [[24,-7,3],[35,-3,2],[33,-17,1],[27,-23,2]],
        [[8,-14,2],[14,-22,2],[12,-28,1],[9,-23,1]],
      ];
      for(const [i,pane] of facets.entries()){
        wing.leaf([wine,rose,sapphire,jade][upper?i:3-i],pane,1.5,side,13);
        wire(wing,oldGold,pane.concat([pane[0]]).map(([x,y,z])=>[x,y,z+.37]),.45,side);
      }
      if(upper){
        wing.leaf(shine("#cb8754",.27),[[14,8,3],[30,18,4],[38,25,2],[31,19,4],[14,10,4]],.86,side,14);
        wire(wing,gold,[[14,8,3.7],[24,16,4.3],[39,27,2]],.54,side);
        wing.gem(metal("#70b7b8"),[side*17,15,4],[2.15,4.9,.94],-side*.92,5);
      }else{
        wire(wing,gold,[[14,-18,4],[22,-15,4.6],[27,-9,4.6]],.53,side);
        wing.gem(shine("#99c7e8",.48),[side*17,-13,4.4],[2.75,4.8,1.14],side*.25,6);
      }
      mountedGem(wing,side*(upper?33:25),upper?17:-13,3.4,3.9,5.2,upper?frost:honey,-side*.68);
      for(let n=0;n<5;n++)stone(wing,n%2?gold:shine("#8fc6ff"),side*(upper?13+6*n:11+5*n),upper?18+2.64*n:-20-.95*n,1.8,1,1,.85);
      wings.push(wing.close());
    }
  }
  butterfly.close();
  return(t,p)=>{
    butterfly.bone.position.set(sin(t*1.46)*(2+1.8*p),26+1.27*cos(2*t)+5.23*p,3*sin(.91*t));
    butterfly.bone.rotation.set(-1.04+.09*sin(1.71*t),.12*cos(t*1.36),-.08+.14*sin(1.74*t));
    for(const [i,wing]of wings.entries()){
      const side=i<2?-1:1;
      const hind=i%2;
      const flap=.29+.138*cos(t*2.61-.34*hind)+p*(.147+.304*sin(9*t-.53*hind));
      wing.rotation.set(.04*cos(t*2.6),-side*flap,side*(.11*hind+.043*cos(t*3)));
    }
  };
}

// A folded sheet is built from individual crease planes. The paired panels
// share a ridge in object space but keep the discontinuous normals of paper.
function fold(m:Sculpt,paint:Paint,a:V,b:V,c:V,d:V){
  const lower=new Vector3(...a),u=new Vector3(...b),v=new Vector3(...d),end=new Vector3(...c);
  m.grid(paint,1,1,(x,y)=>y?(x?end:v):(x?u:lower),(_,q)=>.86+.31*q,false);
}

function crane(m:Sculpt):Pose{
  const red=metal("#742645"),pink=satin("#df919d"),lilac=satin("#886887");
  // Five swept petals and inset pearl stamens sit directly on the bridge.
  for(let i=0;i<5;i++){
    const a=i*tau/5+.26;
    brush(m,i%2?red:metal("#633550"),[[0,2.9,0,1],[13*cos(a),4,13*sin(a),7,2.65],[23*cos(a),6,23*sin(a),9,2.45],
      [28*cos(a),8,28*sin(a),.23,1.1]],1,yAxis,13);
    wire(m,gold,[[0,5,0],[14*cos(a),6.72,14*sin(a)],[25*cos(a),9,25*sin(a)]],.54,1,yAxis);
    stone(m,honey,8*cos(a),8.8,8*sin(a),1.6,1.3,1.7);
  }
  stone(m,gold,0,6.3,0,8,3.35,8);
  const bird=m.branch("paper crane",[0,24,0]);
  bird.bone.scale.setScalar(.94);
  for(const s of sides){
    fold(bird,silk,[0,-6,-21],[0,-4,16],[s*11,4,5],[s*8,3,-10]);
    fold(bird,pink,[s*8,3,-10],[s*11,4,5],[0,10,11],[0,13,-8]);
    fold(bird,silk,[0,13,-8],[s*8,3,-10],[0,-6,-21],[0,-3,-18]);
    wire(bird,oldGold,[[s*8,3,-10],[s*11,4,5],[0,10,11]],.65);
    const tail=bird.branch("split tail"+s,[0,1,-15]);
    fold(tail,silk,[0,-6,2],[s*7,1,3],[s*.56,12,-29],[s*.12,13,-31]);
    fold(tail,lilac,[s*7,1,3],[0,7,4],[0,13,-31],[s*.56,12,-29]);
    wire(tail,gold,[[0,7,4],[s*.55,13,-30]],.41);
    tail.close();
  }
  const wings:Group[]=[],tips:Group[]=[];
  for(const s of sides){
    const wing=bird.branch("shoulder"+s,[s*5,5,1]);
    const a:V=[0,0,10],b:V=[s*6,2,-17],c:V=[s*22,4,-13],d:V=[s*22,4,7];
    fold(wing,silk,a,b,c,d);
    fold(wing,pearl,a,b,[s*17,7,-12],[s*14,7,1]);
    fold(wing,lilac,b,c,[s*18,5,-7],[s*16,7,-11]);
    wire(wing,gold,[[0,.4,10],[s*12,8,1],[s*21,5,-1]],.68);
    wire(wing,red,[a,d],.56);
    fold(wing,gold,[s*7,4.5,-13],[s*9,4.7,-12],[s*11,8,-4],[s*8,8,-3]);
    for(let m=0;m<4;m++)wire(wing,m===0?red:oldGold,[[s*(2+m),1+m*.68,8-m],[s*(12+m*2),6.6-m*.42,-3-m],[s*(19+m),5.1,-12]],.37);
    const tip=wing.branch("outer flight feather"+s,[s*22,4,-3]);
    fold(tip,silk,[0,0,-10],[s*23,.9,-20],[s*20,.3,-13],[0,0,10]);
    fold(tip,pink,[0,.1,-10],[0,.1,8],[s*8,2,2],[s*3,2,-12]);
    fold(tip,pearl,[s*3,2,-12],[s*8,2,2],[s*17,2,-11],[s*21,1,-19]);
    wire(tip,gold,[[0,1,9],[s*11,2,-3],[s*22,1,-18]],.6);
    for(let j=0;j<3;j++)stone(tip,j===1?red:honey,s*(3+4*j),2.5-j*.08,-2-j*2,1.01,1,1.01);
    tips.push(tip.close());wings.push(wing.close());
  }
  const neck=bird.branch("neck",[0,1,12]);
  fold(bird,gold,[0,11,-8],[-3,10,-4],[0,12,9],[3,10,-4]);
  mountedGem(bird,0,13,-1,2.67,3.21,honey);
  for(const s of sides){
    fold(neck,silk,[0,-3,1],[s*6,1,-5],[s*2.4,25,15],[0,26,18]);
    fold(neck,s===1?silk:pearl,[s*6,1,-5],[0,6,-6],[0,25,13],[s*2.4,25,15]);
    wire(neck,oldGold,[[s*4,1,1],[s*2,24,15]],.48);
  }
  const bill=neck.branch("bill",[0,25,14]);
  for(const s of sides){
    fold(bill,pearl,[0,0,-3],[s*4,.1,3],[s*2,-5,12],[0,-6,13]);
    fold(bill,red,[s*4,0,3],[0,4,-3],[0,4,4],[s*3,-4,9]);
    fold(bill,brass,[0,-6,10],[s*2,-4,9],[s*.17,-13,20],[0,-14,21]);
    stone(bill,inkstone,s*3.35,-.17,5.7,1.03,1.2,1.15);
  }
  stone(bill,red,0,4.8,2,2.4,1.26,3.58);
  wire(neck,gold,[[0,1,6],[0,18,13],[0,22,15]],.58);
  bill.close();neck.close();bird.close();
  return (t,p)=>{
    const beat=sin(t*3.65);
    bird.bone.position.set(1.8*sin(t*1.2),23+7.2*p+sin(t*1.83)*1.86,5.4+2.4*cos(1.46*t));
    bird.bone.rotation.set(.059+.021*beat,-.97+.11*sin(t*1.5)+.15*p,-.076*sin(1.32*t));
    neck.bone.rotation.set(.16+.11*sin(t*1.97)+p*.056,.104*sin(t*1.57)-.18*p,0);
    bill.bone.rotation.set(.187*sin(t*2.8+.73),.126*cos(2*t),0);
    for(const [i,wing] of wings.entries()){
      const side=sides[i];
      const stroke=.281+.105*beat+.444*p*sin(t*5.4);
      wing.rotation.set(.077*beat,side*(.07+.088*beat),side*stroke);
      tips[i].rotation.z=side*(.11+.18*sin(t*3.65-.9)+.225*p*sin(t*5.4-1));
    }
  };
}
const inkstone=metal("#191421");

function honeybee(m:Sculpt):Pose{
  const wax=metal("#b56a28"), jet=metal("#292139"), coal=metal("#524038");
  for(let k=0;k<7;k++){
    const a=k*PI/3,x=k?17*cos(a):0,z=k?17*sin(a):0,r=k?9.2:10.4;
    m.loft(wax,[[.6,r,r,z,x],[3,r,r,z,x],[5,r-.5,r-.5,z,x],[5.4,r-1.8,r-1.8,z,x],[4.1,r-2.6,r-2.6,z,x]],undefined,undefined,6,1);
    stone(m,k%3?honey:brass,x,3.8,z,r*.68,1.6,r*.68);
  }
  const bee=m.branch("carapace",[0,30,0]);
  bee.bone.scale.setScalar(.851);
  const tail=bee.branch("abdomen",[0,-5,0]);
  tail.loft(jet,[[-26,.14,.14],[-21,5,5],[-16,9,7.5],[-8,11,9],[-4,10,8],[-1,7,6],[.5,1.5,2]],undefined,undefined,18,2);
  for(let i=0;i<3;i++){
    const r=[7.48,10.54,11.12][i],y=-18+6*i;
    tail.loft(i===1?brass:wax,[[y-1,r-.8,r*.77],[y,r,r*.86],[y+3.8,r+.38,r*.79]],undefined,undefined,18,1);
    tail.bezel(gold,[0,y+1,0],r,r*.83,.59,[PI/2,0,0],19);
    mountedGem(tail,0,y+1.2,r*.88,2.45,2.98,i===1?frost:honey);
  }
  tail.close();
  stone(bee,jet,0,2,0,11.8,10,9);
  bee.leaf(gold,[[-8,1,4],[-9,7,4],[0,12,5],[9,7,4],[8,1,4],[0,-7,7]],4.92,1,19);
  mountedGem(bee,0,2,10,5.83,8.1,shine("#5ad4c5",.44));
  bee.gem(frost,[-1,3,12.4],[1.8,3.36,.38],-.15,5);
  const head=bee.branch("coronet",[0,15,0]);
  stone(head,coal,0,-.6,0,8.3,7,6);
  const wings:Group[]=[],legs:Group[]=[];
  for(const side of sides){
    stone(head,jet,6.35*side,.4,3.8,3.76,4.88,2.43);
    stone(head,sun,6.31*side,2.59,5.8,1.06,.81,.68);
    wire(head,oldGold,[[side*2,5,0],[side*9,13,1],[side*14,10,2]],.71);
    stone(head,gold,14*side,10,2,1.2,1.2,1.2);
    head.leaf(brass,[[0,2,3],[4,4,4],[9,8,1],[7,1,6],[0,.3,4]],1.57,side,14);
    for(let i=0;i<3;i++){
      const leg=bee.branch("tarsus"+side+"-"+i,[side*7,7-i*5,-2]);
      const k=11-i*10;
      brush(leg,jet,[[1,0,0,1],[7,k*.46,-1,1.46],[11,k,-2,1.25],[12,k*1.68,-4,.77],[15,k*1.76,-5,.27]],side,zAxis,7);
      stone(leg,gold,side*11,k,-2,1.54,1.25,1.32);
      legs.push(leg.close());
    }
    for(let j=0;j<2;j++){
      const wing=bee.branch("forewing"+side+"-"+j,[side*8,5-6*j,3]);
      const contour:V[]=j===0
       ? [[.5,0,0],[13,13,1],[29,24,0],[40,22,-2],[40,16,-2],[36,10,-1],[21,4,0],[3,0,0]]
       : [[0,0,0],[18,4,.9],[33,6,.8],[36,0,1],[26,-9,1],[12,-7,.8]];
      wing.leaf(j?satin("#97bdbe"):metal("#dce6db"),contour,1.03,side,23);
      wire(wing,gold,contour.concat([contour[0]]),.65,side);
      if(!j){
        wing.leaf(satin("#609693"),[[6,6,1],[12,13,1.5],[23,18,1.23],[35,19,.9],[14,8,1.4]],.78,side,14);
        wire(wing,oldGold,[[8,5,2.1],[17,14,2.15],[36,20,1.6]],.63,side);
        for(let n=0;n<4;n++)stone(wing,n%2?gold:honey,side*(24+n*4),21-1.03*n,1,1.24,1.21,.71);
      }
      const lattice:V[][]=j?[
        [[1,1,1],[18,.3,2],[28,-4,2],[32,-4,1]],[[18,0,2],[15,-6,2]],[[26,-2,2],[29,4,1]]
      ]:[
        [[3,1,2],[15,9,2.1],[27,14,1.5],[38,22,-.6]],[[13,11,2],[23,12,1],[26,8,1]],[[27,15,1],[26,21,.3]],[[30,16,1],[35,12,.4]]
      ];
      for(const curve of lattice)wire(wing,brass,curve,.44,side);
      wings.push(wing.close());
    }
  }
  head.gem(gold,[0,6,4],[4.1,7.2,2],0,5);mountedGem(head,0,5.6,6,2.75,4.16,honey);
  head.close();bee.close();
  return(t,p)=>{
    const oscillation=sin(t*19);
    bee.bone.position.set(sin(2*t)*(2+p*1.8),28+4.48*p+1.39*oscillation,1+sin(2.71*t)*4);
    bee.bone.rotation.set(-1.14+.08*oscillation,.084*cos(t*1.4),.34+.22*sin(t*1.28)+.11*p);
    tail.bone.rotation.x=.13+.14*cos(t*2.5);
    head.bone.rotation.y=.18*sin(t*2.48);
    for(const [i,wing] of wings.entries()){
      const side=i<2?-1:1, back=i%2;
      const angle=t*17.84-.47*back;
      wing.rotation.set(.056*cos(angle),-side*(.49+(.28+p*.31)*sin(angle)),side*(.08-.23*back+.073*sin(angle-.6)));
    }
    for(const [i,leg]of legs.entries())leg.rotation.z=(.09+.06*p)*cos(t*4+i*1.36);
  };
}

function mooncaps(m:Sculpt):Pose{
  const stoneColor=satin("#303453"),storm=metal("#314455");
  const fungi:Group[]=[],caps:Group[]=[],lights:Group[]=[];
  const seeds:V[]=[[-6,-8,1],[24,10,.73],[-31,14,.54],[-7,27,.36],[23,-19,.41]];
  const nimbus=[shine("#9f60ce",.22),shine("#4995b4",.3),shine("#d862ae",.18),shine("#717eda",.3),jade];
  // Each cap is a hollow, rolled loft. The skirt curls back to the stalk
  // so a raised or tilting mushroom reveals real ribs below the margin.
  for(const [i,[x,z,scale]] of seeds.entries()){
    const rockRadius=9+12*scale;
    m.loft(i%2?storm:stoneColor,[[1.12,rockRadius*.93,rockRadius*.91,z,x],[2,rockRadius,rockRadius,z,x],[6,rockRadius*.71,rockRadius*.79,z,x],[7,.21,.21,z,x]],
      (v,a)=>{v.x+=.81*sin(3*a+i);v.z+=1.3*sin(a*4-i)},undefined,9,1);
    const mushroom=m.branch("stalk-"+i,[x,6.1,z]);
    const stalk=satin(i%2?"#428798":"#9573b5");
    brush(mushroom,stalk,[[0,0,0,6.3,5],[1,4,0,5.1,5],[3,12,1,3.6,3.4],[1,24,0,3.7,4],[-3,34,-1,4.5,4.5],[0,43,0,6.9,5]],1,zAxis,13);
    wire(mushroom,shine("#68e1ce",.41),[[2,1,4],[4,9,4],[3,23,3],[-.11,33,3],[4,42,3]],.82);
    const cap=mushroom.branch("bell-"+i,[0,42,0]);
    const roll=(v:Vector3,a:number,u:number)=>{
      const waviness=.93+.088*cos(3*a+i*.5)+.04*cos(7*a);
      v.x*=waviness;v.z*=waviness;
      v.y+=1.31*sin(4*a+i*.71)*(1-u)+.66*sin(9*a)*(1-u);
    };
    cap.loft(nimbus[i],[[0,24,24],[3,23,23],[7,17,17],[13,12,12],[16,5,5],[17,.1,.1]],
      roll,(u,v)=>.69+.5*v+.14*sin(u*tau*19),24,2);
    cap.loft(shine("#92faef",.48),[[-2,6,6],[-4,14,14],[-2.4,21,21],[.1,24,24]],
      roll,undefined,24,1);
    for(let j=0;j<12;j++){
      const a=j*tau/12;
      wire(cap,j%2?frost:shine("#8452c8",.31),[[4*cos(a),-1,4*sin(a)],[13*cos(a),-4.4,13*sin(a)],[20*cos(a),-2.7,20*sin(a)]],.65,1,yAxis);
    }
    for(let j=0;j<16;j++){
      const a=j*2.41,r=5+12*((j*7)%13)/13;
      const position=new Vector3(r*cos(a),r<12?16-(r-5)*.437:13-(r-12)*1.17,r*sin(a));
      roll(position,PI*.5-a,.42);
      const k=1.1+.66*sin(a);
      cap.oval(j%4?shine("#ffe7eb",.62):frost,position.toArray() as V,[k,1.29,k],[0,0,.41],7,4);
    }
    for(let i=0;i<8;i++){
      const a=i*tau/8;
      const pts:V[]=[];
      for(const [r,y,u] of [[5,16,.77],[12,13,.58],[17,7,.36],[22,4,.14]]) {
        const v=new Vector3(r*cos(a),y+.25,r*sin(a));
        roll(v,PI*.5-a,u);pts.push(v.toArray() as V);
      }
      wire(cap,shine("#904187",.23),pts,.41,1,yAxis);
    }
    fungi.push(mushroom.close());caps.push(cap.close());
    if(i<3)for(const side of sides){
      brush(m,satin("#155d56"),[[x,2.4,z,1.5],[x+side*12,9,z+5,5.3,1.42],[x+side*18,19,z-2,.1]],1,zAxis,9);
      wire(m,metal("#84a06e"),[[x,3,z+1],[x+side*12,9,z+6],[x+side*18,19,z-2]],.53);
    }
  }
  for(let i=0;i<5;i++){
    const spore=m.branch("spore-"+i);
    stone(spore,i%2?frost:shine("#ffc2fe",.79),0,0,0,1.02,1.36,1.15);
    stone(spore,i%2?silver:frost,2+i,-4,3.2,.81,.91,.89);
    lights.push(spore.close());
  }
  return(t,p)=>{
    for(const [i,stalk]of fungi.entries()){
      const v=seeds[i][2];
      const phase=t*1.92+i*1.49;
      stalk.scale.set(v,v*(.88+.024*sin(phase)+p*.14),v);
      stalk.rotation.x=-.40-.068*cos(phase);
      stalk.rotation.z=.031*sin(phase)+.025*i*(i%2?-1:1);
      caps[i].rotation.set(-.246-.17*p+.064*sin(phase+.91),.11*cos(phase),.09*sin(phase));
      const brim=.88+.036*sin(phase-.42)+p*.16;
      caps[i].scale.set(brim,1-.12*p,brim);
    }
    for(const [i,dot]of lights.entries()){
      const u=(t*.24+i*.341)%1;
      const a=t*1.1+i*2.343,r=17+20*sin(i*.66);
      dot.position.set(r*cos(a)+5*sin(i*3),12+u*(41+18*p),r*sin(a)+1);
      dot.scale.setScalar(.001+sin(PI*u)*(.62+p*.7));
    }
  };
}

export function buildCanopyRelic(world:World):TableRelic {
  const root=new Group();
  root.name="canopy-"+world;
  const m=new Sculpt(root,enamel());
  const settings:Partial<Record<World,[model:(surface:Sculpt)=>Pose,anchor:[number,number],radius:number]>>={
    grove:[seedLantern,[1423,646],69],
    hive:[honeybee,[1403,648],66],
    sakura:[crane,[1415,625],68],
    dune:[scarab,[1384,637],70],
    rose:[glasswing,[1441,635],70],
    fen:[mooncaps,[1434,637],67],
  };
  const spec=settings[world];
  if(!spec)throw Error("A woodland relic is not registered for "+world);
  const [make,anchor,radius]=spec;
  const pose=make(m);
  m.close("pediment");
  pose(0,0);
  return {root,pose,anchor,radius};
}
