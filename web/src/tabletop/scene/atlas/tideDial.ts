import {Vector3} from "three";
import {metal,shine,tau,type Paint,type Sculpt} from "../characters/sculpt";

const {cos,sin,PI}=Math;
const iron=metal("#302d34"), bronze=metal("#906044"), gold=metal("#daa35d");
const oxide=metal("#255251"), sea:Paint=["#155663",.24,.19,.09];
const pearl=shine("#97e3d8",.37);
const horizontal:[number,number,number]=[PI/2,0,0];

// The vessel rides a working tide dial. The octagonal mounting and cardinal
// sights stay fixed while the inner scale turns with the heading of the hull.
export function tideDial(base:Sculpt) {
  base.loft(iron,[[-7,64,64],[1,70,70],[4,70,70],[6,65,65],[7,.1,.1]],undefined,undefined,16,1);
  base.loft(bronze,[[3,67,67],[5,69,69],[8,68,68],[9,59,59],[8,56,56]],undefined,
    (u,v)=>.58+.31*v+.14*cos(u*tau*8),48,1);
  base.bezel(gold,[0,7,0],68,68,1.25,horizontal,56);
  base.bezel(oxide,[0,9,0],62,62,2.2,horizontal,52);
  base.bezel(gold,[0,11,0],54,54,1,horizontal,52);
  for(let i=0;i<8;i++){
    const a=i*PI/4,x=cos(a),z=sin(a);
    const pin=i%2===0;
    base.oval(iron,[65*x,8,65*z],pin?[6,4,6]:[3,2.1,3],undefined,8,4);
    base.oval(pin?gold:bronze,[65*x,10,65*z],pin?[4.9,3.3,4.9]:[2,1.4,2],undefined,8,4);
    if(pin)base.oval(i===6?pearl:oxide,[65*x,12.8,65*z],[2,1.06,2],undefined,8,4);
  }
  const rotor=base.branch("azimuth");
  rotor.loft(oxide,[[7,53,53],[10,53,53],[10,59,59],[8,60,60]],undefined,undefined,48,1);
  for(let i=0;i<48;i++){
    const a=i*tau/48,x=cos(a),z=sin(a);
    const major=i%3===0;
    const length=major?59.5:57,thickness=major?.96:.56;
    rotor.sweep(major?gold:bronze,[[55*x,10.3,55*z,thickness],[length*x,10.3,length*z,thickness]],
      1,5,[0,1,0],1);
  }
  for(const s of [-1,1]){
    rotor.sweep(s>0?gold:bronze,[[45,11,0,.12],[56,11,0,2.3,4.3],[60,10,0,1,2]],s,6,[0,1,0],1);
    rotor.oval(s>0?pearl:iron,[55*s,13,0],[2,1.3,2],undefined,8,4);
  }
  rotor.close();

  // The enamel has physical crests, with lighter edges facing the sky.
  // Move it independently of the scale, below the brass retaining lip.
  const swell=base.branch("tide");
  // Seat the troughs above the metal bed at y=7, including the lowest
  // point of the rocking motion. Both the crests and the body share it.
  function waterline(x:number,z:number,r:number){
    const wave=sin(z*.282+.73*sin(x*.147)+x*.113)+.45*cos(x*.176-z*.34);
    return 9.12+.97*wave*(1-(r/54)**3);
  }
  swell.grid(sea,80,19,(u,v)=>{
    const x=54*v*cos(tau*u),z=54*v*sin(tau*u);
    return new Vector3(x,waterline(x,z,54*v),z);
  },(u,v)=>.63+.42*v+.24*sin(8*tau*u+17*v));
  for(let i=0;i<9;i++){
    const arc=(i%2?0:PI)+.31+(i%5)*.34;
    const radius=28+((i*17)%21);
    const span=.38+.23*sin(i*4.3);
    swell.grid(i%3?["#438f90",.28,.29,.09]:["#7cc4bd",.25,.12,.15],16,4,(u,v)=>{
      const a=arc+span*u,r=radius+2.1*sin(4*u+i)+2.8*(v-.5)*sin(PI*u);
      const x=r*cos(a),z=r*sin(a);
      return new Vector3(x,waterline(x,z,r)-.23+1.17*sin(PI*v)*sin(PI*u),z);
    },undefined,false);
  }
  swell.close();
  return (time:number,signal:number)=>{
    const heading=-.34+.085*sin(time*.87)-.8*signal;
    rotor.bone.rotation.y=heading;
    swell.bone.rotation.y=.31*time+.92*signal;
    swell.bone.scale.y=1+.043*cos(time*1.6)+.092*signal;
    return heading;
  };
}
