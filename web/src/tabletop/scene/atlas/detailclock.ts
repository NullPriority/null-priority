import {Group,Mesh} from "three";
import {Sculpt,brass,enamel,gold,metal,shine,sides,tau,type V} from "../characters/sculpt";
import {teeth} from "./chimeClock";
import type {LivingSet} from "./livingTypes";

const {sin,cos,PI,sqrt}=Math;
const flat:V=[PI/2,0,0], up:V=[0,1,0];
const dark=metal("#102a39"), copper=metal("#854526"), enamelGreen=metal("#328883");
const light=shine("#98ffed",.42);

export function enrich(set:LivingSet){
  const route=set.route;
  const shaft=set.root.getObjectByName("chain drive");
  if(!route||!shaft)return;
  const frame=new Group();
  frame.name="Thirteenth hour • winding works";
  route.left.add(frame);
  const m=new Sculpt(frame,enamel(),"small");
  const drive:((angle:number)=>void)[]=[];
  function wheel(z:number,n:number,index:number){
    const w=m.branch("winding wheel",[0,10,z]);
    m.loft(dark,[[0,n-1,n-1,z],[3,n-2,n-2,z],[4,7,7,z],[9,5,5,z]],undefined,undefined,20,1);
    teeth(w,n);
    w.bezel(index%2?copper:enamelGreen,[0,0,0],n-3.8,n-3.8,2,flat,32);
    w.bezel(gold,[0,1.55,0],n-4,n-4,.63,flat,32);
    const spokes=n>=22?6:4;
    for(let j=0;j<spokes;j++){
      const a=tau*j/spokes;
      w.sweep(brass,[[0,0,0,2],[(n-4)*sin(a),0,(n-4)*cos(a),1.45]],1,6,up,1);
      w.oval(j===0?light:gold,[(n-4)*sin(a),2,(n-4)*cos(a)],[1.4,1,1.4],undefined,7,4);
    }
    w.loft(copper,[[-2,5,5],[2,5,5],[4,3,3]],undefined,undefined,12,1);
    w.gem(index?gold:light,[0,4,0],[3,1.5,3]);
    if(index===5)w.loft(copper,[[0,3,3,10],[6,3,3,10]],undefined,undefined,8,1);
    const gear=w.close();
    // Even tooth counts let both sides meet the same central tooth.
    drive.push(a=>{gear.rotation.y=(index%2?PI-a*26:a*26)/n;});
    return gear;
  }
  wheel(0,26,0);
  for(const s of sides){
    for(const x of [-9,9]){
      m.sweep(copper,[[x,2,0,2.8],[x,2,s*284,2.8]],1,8,up,1);
      m.sweep(gold,[[x,4,0,.75],[x,4,s*284,.75]],1,6,up,1);
    }
    let z=0,prev=26;
    const end=[16,26,14,22,18].map((n,i)=>{
      z+=s*(prev+n);
      prev=n;
      return wheel(z,n,i+1);
    })[4];
    // A constant-length connecting rod drives a crosshead between guides.
    const rod=m.branch("pitman");
    rod.sweep(brass,[[0,0,0,3],[0,0,9,1.8],[0,0,44,1.8],[0,0,53,3]],1,8,up,1);
    for(const d of [0,53]){
      rod.bezel(copper,[0,0,d],3,3,1.3,flat,12);
      rod.loft(gold,[[-8,1.8,1.8,d],[2,1.8,1.8,d],[3,1,1,d]],undefined,undefined,8,1);
    }
    rod.close();
    const slide=m.branch("crosshead");
    slide.sweep(enamelGreen,[[-14,0,0,4],[14,0,0,4]],1,8,up,1);
    slide.sweep(gold,[[0,0,0,2],[0,0,s*33,2]],1,8,[1,0,0],1);
    slide.close();
    for(const x of [-12,12]){
      m.sweep(brass,[[x,10,s*224,1.6],[x,10,s*278,1.6]],1,8,up,1);
      for(const d of [224,278])m.loft(copper,[[0,6,6,s*d,x],[12,4,4,s*d,x],[14,2,2,s*d,x]],undefined,undefined,8,1);
    }
    m.sweep(dark,[[0,10,s*269,7],[0,10,s*288,10],[0,10,s*297,1]],1,12,up,1);
    for(const d of [270,275,280,285])m.bezel(brass,[0,10,s*d],7+(d-269)*.16,7+(d-269)*.16,1);
    drive.push(()=>{
      const a=end.rotation.y,x=10*sin(a),pin=z+10*cos(a);
      const travel=s*sqrt(53**2-x*x);
      rod.bone.position.set(x,18,pin);
      rod.bone.rotation.y=Math.atan2(-x,travel);
      slide.bone.position.set(0,10,pin+travel);
    });
  }
  m.close();
  frame.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});
  // A continuous rotating shaft with helical brass inlay carries the
  // escapement across the table, seated in pairs of low bearing blocks.
  const bridge=new Sculpt(new Group(),enamel(),"small");
  set.root.add(bridge.bone);
  bridge.bone.position.set(...route.point(0,0));
  bridge.bone.rotation.y=-route.heading;
  const axle=bridge.branch("Transmission",[0,6,0]);
  axle.sweep(copper,[[14,0,0,2.6],[route.span-15,0,0,2.6]],1,10,up,1);
  const runs=Math.ceil(route.span/133);
  for(let i=0;i<=runs;i++){
    const x=33+(route.span-66)*i/runs;
    bridge.loft(dark,[[0,7,9,0,x],[6,5,6,0,x],[10,3,4,0,x],[10,0,0,0,x]]);
    for(const side of sides)axle.bezel(gold,[x+side*6,0,0],3.2,3.2,.85,[0,PI/2,0],12);
    if(i===runs)continue;
    const points=Array.from({length:19},(_,j)=>[x+(route.span-66)*j/(runs*18),2.61*cos(tau*j/9),2.61*sin(tau*j/9),.47] as [number,number,number,number]);
    axle.sweep(gold,points,1,5,up,1);
  }
  axle.close();bridge.close();
  drive.push(a=>{axle.bone.rotation.x=-a*3;});
  // The escapement sends one winding pulse through the central channel.
  const pulse=new Group();
  set.root.add(pulse);
  const jewel=new Sculpt(pulse,enamel(),"small");
  jewel.oval(light,[0,0,0],[3.6,2.5,2.5],undefined,10,6);
  jewel.bezel(gold,[0,0,0],3.2,3.2,.72,[0,PI/2,0],12);
  jewel.close();
  function phase(){
    const cycles=(-shaft!.rotation.y*26-177.5)/((676+52*PI)/3);
    const t=(cycles-Math.floor(cycles))*2.8;
    const u=Math.min(1,t);
    const margin=38/route!.span;
    pulse.visible=t<1;
    pulse.position.set(...route!.point(1-margin-(1-2*margin)*u,11+1.5*sin(PI*u)));
    pulse.scale.setScalar(Math.min(1,9*sin(PI*u)**2));
    for(const apply of drive)apply(shaft!.rotation.y);
  }
  const pose=set.pose;
  set.pose=(...args)=>{
    pose(...args);
    phase();
  };
  phase();
}
