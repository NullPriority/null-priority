import { Group } from "three";
import { Sculpt, brass, enamel, gold, metal, point, shine, sides, tau, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const flat: V = [Math.PI/2,0,0];
const teal = metal("#22646a"), iron = metal("#354754"), light = shine("#ffe293");
const copper = metal("#c45b39");
const {sin,cos,PI} = Math;

function rotor(parent:Sculpt, origin:V, size:number) {
  const wheel = parent.branch("Feathered screw",origin);
  wheel.bone.scale.setScalar(size);
  for(let i=0;i<4;i++){
    const a=i*PI/2;
    wheel.oval(teal,[5*cos(a),5*sin(a),0],[4.8,1.55,.7],[0,0,a]);
    wheel.oval(gold,[8*cos(a),8*sin(a),0],[1.7,1.15,.78],[0,0,a]);
  }
  wheel.oval(brass,[0,0,0],[2.6,2.6,2]);
  wheel.gem(light,[0,0,1.5],[1.4,1.4,1.2]);
  wheel.close();
  return wheel.bone;
}

function clipper(port:Sculpt){
  const hull=port.branch("Sun courier");
  const ship=hull.branch("Silk envelope",[0,10,0]);
  // Stitched silk gores meet at two turned copper end caps.
  function skin(a:number,t:number,extra=0):V{
    const r=sin(t)*(1+.09*cos(t))*(1+.028*sin(8*a)**2);
    return [(21*r+extra)*cos(a),(17*r+extra)*sin(a),48*cos(t)];
  }
  for(let i=0;i<16;i++){
    const a=i*PI/8;
    ship.grid(i%4===0||i%4===3?"#c35332":"#edbd79",6,32,
      (u,v)=>point(skin(a+u*PI/8,PI*v)),(u,v)=>.82+.18*sin(u*PI)+.04*sin(54*v),false);
    ship.line(brass,Array.from({length:21},(_,j)=>skin(a,PI*j/20,.21)),.39);
  }
  for(const t of [.48,1.05,2.09,2.66]){
    const ring=(offset:number)=>Array.from({length:41},(_,j)=>skin(tau*j/40,t+offset,.44));
    ship.line(teal,ring(0),1.48);
    for(const s of sides) ship.line(gold,ring(.028*s),.42);
  }
  ship.oval(teal,[0,0,46],[7,6,6]);
  ship.bezel(gold,[0,0,47],7,6,.82);
  ship.oval(light,[0,0,52],[2.5,2.5,3]);
  ship.oval(iron,[0,-17,4],[10,6,32]);
  ship.bezel(brass,[0,-16,4],10,31,1,flat);
  // Dorsal navigation dome and swept stabilisers.
  ship.oval(teal,[0,17,0],[6,2,12]);
  ship.bezel(gold,[0,18,0],5,10,.8,flat);
  ship.oval(shine("#76dadb",.32),[0,18,0],[3.7,3,7]);
  for(const z of [-4,0,4]) ship.bezel(brass,[0,18,z],3.8,3,.42);
  for(const s of sides){
    ship.oval(teal,[16*s,0,-43],[18,1.7,7],[0,.55*s,0]);
    ship.line(gold,[[5*s,1,-31],[22*s,1,-39],[31*s,0,-51]],.87);
    ship.oval(copper,[24*s,1.44,-48],[5,.55,2.6],[0,.55*s,0]);
    for(let i=-3;i<=3;i++) ship.oval(light,[9.55*s,-17,4+i*5],[.83,1.5,1.55]);
    for(const z of [-16,16]){
      ship.line(brass,[[8*s,-17,z],[35*s,-4,-4]],1.3);
      ship.line(gold,[[9*s,-19,z],[19*s,-2,z]],.48);
    }
  }
  ship.oval(teal,[0,7,-45],[1.5,8,14],[-.54,0,0]);
  const screws=sides.map(s=>{
    const pod=ship.branch("Tilting nacelle",[35*s,-4,-4]);
    pod.oval(copper,[0,0,0],[4,4,10]);
    pod.bezel(gold,[0,0,0],4,4,.78);
    pod.bezel(brass,[0,0,13],10.6,10.6,.62);
    for(const d of sides) pod.line(iron,[[3*d,0,1],[10.6*d,0,13]],.85);
    const screw=rotor(pod,[0,0,15],.94);
    pod.close();
    return {pod:pod.bone,screw,s};
  });
  ship.close();
  return {body:hull.bone,screws};
}

function island(port:Sculpt,x:number,z:number,w:number,d:number){
  port.loft("#566574",[[0,w*.29,d*.39,z,x],[6,w*.84,d*.86,z,x],
    [10,w,d,z,x],[13,w*.92,d*.94,z,x],[14,0,0,z,x]],
    (p,a)=>{p.y+=.9*sin(5*a);p.x+=.9*sin(7*a);});
  port.oval(iron,[x,13,z],[w,2,d]);
  port.bezel(brass,[x,14,z],w*.95,d*.95,1.25,flat);
  port.oval("#976344",[x,14,z],[w*.93,1.6,d*.92]);
}

function mast(port:Sculpt,x:number,z:number,h:number){
  port.loft(teal,[[14,10,10,z,x],[19,9,9,z,x],[22,6,6,z,x],[h-7,4,4,z,x],[h,8,8,z,x],[h,0,0,z,x]]);
  for(const y of [18,h,h+10]) port.bezel(gold,[x,y,z],8,8,.92,flat);
  port.oval(light,[x,h+5,z],[5,6,5]);
  for(let i=0;i<8;i++) port.line(brass,[[x+7*cos(i*PI/4),h,z+7*sin(i*PI/4)],
    [x+7*cos(i*PI/4),h+10,z+7*sin(i*PI/4)]],.61);
  port.loft(copper,[[h+10,10,10,z,x],[h+14,5,5,z,x],[h+22,0,0,z,x]]);
  port.gem(gold,[x,h+21,z],[1.8,3,1.8]);
}


function ease(t:number){
  const x=Math.min(1,Math.max(0,t));
  return x*x*(3-2*x);
}

// The platform and telescoping bridge share the same plank spacing.
function landing(deck:Sculpt, from:number,to:number){
  for(let i=0;i<6;i++){
    const z=19+i*3.6;
    deck.sweep(i%2?"#a66440":"#89513a",[[from,-23,z,1.85,1],[to,-23,z,1.85,1]],1,8,[0,1,0]);
  }
  for(const z of [17,39]){
    deck.line(brass,[[from,-23,z],[to,-23,z]],1);
    for(const x of [from+1,to-1]) deck.line(teal,[[x,-23,z],[x,-18,z]],.8);
    deck.line(gold,[[from+1,-18,z],[to-1,-18,z]],.48);
  }
}

function cabin(deck:Sculpt){
  // A hollow vestibule under the bow. The central aisle stays clear of
  // the keel and the two doors slide past the end walls.
  const doorway=deck.branch("Cabin doorway",[19,-16,28]);
  const doors=sides.map(s=>{
    const leaf=doorway.branch("Sliding cabin door",[0,0,4.5*s]);
    leaf.grid(teal,4,4,(u,v)=>point([0,-6+13*u,9*(v-.5)]),undefined,false);
    for(const z of [-4.5,4.5])leaf.line(brass,[[0,-6,z],[0,7,z]],.46);
    leaf.oval(light,[.1,2,0],[.34,2.3,2.3]);
    leaf.bezel(gold,[.3,2,0],2.4,2.4,.4,[0,PI/2,0]);
    const panel=leaf.close();
    const z=28+10.8*s;
    deck.grid(iron,4,4,(u,v)=>point([11+s*(u-.5)*16,-22+13*v,z]),undefined,false);
    deck.line(brass,[[19,-22,z],[19,-9,z]],1.1);
    deck.line(gold,[[3,-9,z],[19,-9,z]],.7);
    deck.oval(light,[19,-9,z],[1.3,1.3,1.3]);
    deck.line(teal,[[6,-9,z],[6,-4,z-4*s]],1.25);
    deck.line(brass,[[18,-9,z],[12,2,z-6*s]],.64);
    return (open:number)=>{panel.position.z=s*(4.5+9*open);};
  });
  deck.grid("#503632",4,4,(u,v)=>point([3,-22+13*u,17+22*v]),undefined,false);
  deck.grid(copper,4,4,(u,v)=>point([2+18*v,-9,16+24*u]),undefined,false);
  deck.line(gold,[[19,-9,16],[19,-9,40]],.85);
  landing(deck,3,19);
  const ramp=deck.branch("Boarding ramp",[19,-23,28]);
  const boards=ramp.branch("Gangway planks",[0,23,-28]);
  landing(boards,0,14);
  boards.close();
  return (time:number)=>{
    const open=ease((time-.35)/.65)-ease((time-11)/.65);
    doors.forEach(move=>move(open));
    ramp.bone.scale.x=.025+.975*(ease(time/.85)-ease((time-11.15)/.85));
  };
}

function passenger(parent:Sculpt,i:number){
  const figure=parent.branch("Sky post traveller");
  const coat=i?teal:copper;
  figure.loft(coat,[[3,2.7,2],[6,2,1.6],[7.5,2.3,1.7],[8,0,0]]);
  figure.bezel(gold,[0,5,0],2.25,1.75,.3,flat);
  figure.oval("#dca376",[0,9,0],[1.65,1.9,1.6]);
  figure.oval("#442b29",[0,9.3,-.7],[1.78,1.65,1.24]);
  figure.oval(iron,[0,10.3,.3],[2.45,.42,2.35]);
  figure.oval(coat,[0,10.7,0],[1.85,1.25,1.85]);
  figure.bezel(gold,[0,10.6,0],1.85,1.85,.23,flat);
  figure.oval("#633829",[0,6,-1.6],[1.7,1.8,.85]);
  const limbs=sides.map(s=>{
    const leg=figure.branch("Boot",[s,4,0]);
    leg.line(iron,[[0,0,0],[0,-3.3,0]],.75);
    leg.oval("#39282b",[0,-3.4,.4],[.82,.6,1.26]);
    leg.close();
    const arm=figure.branch("Sleeve",[s*2,7,0]);
    arm.line(coat,[[0,0,0],[s*.55,-2.6,.25]],.84);
    arm.oval("#dca376",[s*.55,-3,.25],[.68,.8,.68]);
    arm.close();
    return {leg:leg.bone,arm:arm.bone,s};
  });
  const body=figure.close();
  return (time:number)=>{
    const out=ease((time-1-i*.4)/3),back=ease((time-8+i*.4)/3);
    const step=sin((out+back)*tau*5);
    body.position.set(12+31*(out-back),-22,23.5+i*9);
    body.rotation.y=PI*(.5-.48*ease((time-4.5)/.75)-.52*ease((time-6.75)/.75)+ease(time-11));
    for(const {leg,arm,s} of limbs){
      leg.rotation.x=s*.54*step;
      leg.position.y=4*cos(leg.rotation.x)+.52*Math.max(0,s*sin(tau*10*(out+back)-PI/2))*sin(PI*(out+back))**2;
      arm.rotation.x=-s*.51*step;
    }
  };
}

function terminal(port:Sculpt){
  island(port,0,232,37,62);
  mast(port,-16,244,46);
  mast(port,19,273,29);
  const pier=port.branch("Mail quay",[0,34,150]);
  pier.bone.scale.setScalar(.8);
  landing(pier,33,51);
  for(const x of [35,46]){
    pier.line(iron,[[x,-39,20],[x,-24,20],[x,-24,65]],2);
    pier.line(brass,[[x,-36,20],[x,-25,39]],1);
  }
  pier.line(iron,[[46,-24,65],[35,-24,65],[21,-26,72]],2);
  pier.close();
  port.oval(iron,[12,14,227],[19,6,19]);
  port.bezel(brass,[12,18,227],18,18,2,flat);
  const bearing=port.branch("Lift engine",[12,19,227]);
  bearing.bone.rotation.x=-PI/2;
  const fan=rotor(bearing,[0,0,0],1.72);
  const clouds=Array.from({length:8},(_,i)=>{
    const cloud=port.branch("Cloud shelf");
    for(let j=0;j<10;j++){
      const a=j*2.4+i;
      cloud.oval(j<6?"#738ba6":"#aac2cd",[11*cos(a),j*.24,29*sin(a)],
        [9+4*sin(j+i),3+2*cos(j),17+6*sin(a)]);
    }
    return cloud.close();
  });
  return (story:number,gust:number)=>{
    fan.rotation.z=story*2.1+gust;
    clouds.forEach((cloud,i)=>cloud.position.set((i%2?1:-1)*12+3*cos(story*.53+i),0,-242+i*66+9*sin(story*.41+i)));
  };
}

export function enrich(set:LivingSet):void{
  const port=new Sculpt(new Group(),enamel(),"small");
  set.root.add(port.bone);
  const route=set.route;
  const right=terminal(port);
  const west=port.branch("Western mail quay");
  west.bone.rotation.y=PI;
  if(route)route.left.add(west.bone);
  const left=route?terminal(west):undefined;
  if(route)west.close();
  const ship=clipper(port);
  const deck=port.branch("Promenade");
  ship.body.add(deck.bone);
  const openCabin=cabin(deck);
  const travellers=[0,1].map(i=>passenger(deck,i));
  deck.close();
  port.close();
  set.ambient=true;
  const origin=route?.point(0,0);
  const westYaw=-2*(route?.heading??0);
  const across=origin?Math.atan2(-origin[0],-origin[2]):PI/2;
  set.pose=(_time,kind,p,story=0)=>{
    // Twelve seconds alongside, then eighteen seconds of flight.
    const westbound=!!route && story%60<30;
    const berth=story%30;
    openCabin(berth);
    travellers.forEach(walk=>walk(berth));
    const t=berth-5;
    const gust=kind==="rest"?0:sin(PI*p)**2*(kind==="wrath"?2:1);
    right(story,gust);
    left?.(story+3,gust);
    const lift=ease((t-7)/1.1)-ease((t-23.9)/1.1);
    const cruise=ease((t-9.45)/1.55)-ease((t-21)/1.55);
    const depart=ease((t-8)/2.8),land=ease((t-21.2)/2.8);
    const transit=ease((t-11)/10);
    const f=route?(westbound?1-transit:transit):1;
    const z=9+((westbound?150:-150)-9)*(1-depart)+((westbound?-150:150)-9)*land;
    const y=34+lift*(14+1.5*sin(story)+gust)*(1-cruise)-13*cruise;
    const turn=ease((t-9.7)/1.3),align=ease((t-21)/1.3);
    const yaw=westbound?(across-PI)*turn+(westYaw-across)*align:
      westYaw+PI+(across-westYaw-PI)*turn-across*align;
    if(route)ship.body.position.set(...route.point(f,y,z));
    else ship.body.position.set(0,y,150-300*ease((t-8)/7.9)+300*ease((t-16)/7.9));
    ship.body.scale.setScalar(.8-(route ? .25*cruise : 0));
    ship.body.rotation.set(0,route?yaw:0,lift*(1-cruise)*.042*sin(story*2));
    ship.screws.forEach(({pod,screw,s})=>{
      pod.rotation.x=-.42-.98*(1-cruise);
      screw.rotation.z=s*(story*6+gust);
    });
  };
}
