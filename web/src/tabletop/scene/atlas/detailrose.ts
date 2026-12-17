import {Vector3} from "three";
import {Sculpt, brass, enamel, gold, joint, metal, shine, sides, tau, type V} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const {sin,cos,PI}=Math;
const lead=metal("#342547");
const dew=shine("#fff3ca",.8);
const stem=(z:number)=>13*sin(z*.035)+5*sin(.066*z);

// Each rib is soldered along a shared boundary between two bowed panes.
function butterfly(stage:Sculpt, violet:boolean) {
  const body=stage.branch("Glasswing");
  body.oval(lead,[0,0,3],[1.6,1.65,11]);
  body.oval(gold,[0,0,-3],[2.2,2,5]);
  body.oval(lead,[0,0,-7],[2.3,2,2.4]);
  const wings=sides.map(s=>{
    body.line(brass,[[0,1,-7],[3*s,3,-13],[7*s,4,-15]],.38);
    body.oval(dew,[7*s,4,-15],[.76,.7,.76]);
    for(let i=0;i<3;i++) body.line(lead,[[0,0,-4+i*3],[3*s,-2,-4+i*4],[5*s,-5,-6+i*6]],.33);
    const wing=body.branch("Cloisonné",[s,0,-2]);
    const palette=violet?["#7363da","#e7bcff","#aa82ea"]:["#168db8","#94f9ff","#46ceeb"];
    const rims=[
      [[1,-4],[12,-14],[24,-21],[31,-22],[30,-14],[27,-7],[22,-2],[15,2],[3,3]],
      [[3,3],[16,2],[22,0],[23,7],[19,13],[13,16],[9,17],[3,11],[1,5]]
    ];
    rims.forEach((rim,hind)=>{
      const from=hind?3:-2;
      for(let i=1;i<rim.length;i++){
        const [x,z]=rim[i-1], [endX,endZ]=rim[i];
        function pane(u:number,v:number):V {
          const arch=sin(PI*u);
          const a=x+(endX-x)*u+arch*(hind?1.2:.65);
          const b=z+(endZ-z)*u+arch*(hind?1:-.5);
          return [s*a*v,(hind?-1:0)+2.7*sin(PI*v)+.08*a*v+arch*sin(PI*v),from+(b-from)*v];
        }
        for(const [inner,outer,color] of [
          [0,.73,shine(palette[(i+hind)%3],.44)],
          [.73,1,lead]
        ] as const){
          wing.grid(color,4,4,(u,v)=>new Vector3(...pane(u,inner+v*(outer-inner))),
            (u,v)=>.5+.6*v+.33*sin(PI*u),false);
        }
        wing.line(lead,[pane(0,0),pane(0,.5),pane(0,1)],.48,1,5);
        wing.line(gold,[pane(0,1),pane(.5,1),pane(1,1)],.36,1,5);
        if(i>1 && i<7)wing.oval(i===4?dew:shine("#92dffb"),pane(.5,.865),[1.06,.57,1.13],undefined,7,5);
      }
      if(hind)wing.sweep(lead,[[13,0,14,2],[12,0,21,.85],[13,1,25,1.2],[14,2,27,.12]],s,8,[0,1,0]);
    });
    return wing.close();
  });
  body.close();
  return (beat:number)=>{
    wings.forEach((wing,i)=>wing.rotation.z=sides[i]*beat);
  };
}

function bloom(m:Sculpt,x:number,y:number,z:number,r:number,phase:number){
  m.line(metal("#426858"),[[stem(z),4,z],[x*.6,y*.5,z+4],[x,y,z]],2);
  m.oval(brass,[x,y-3,z],[r*.32,5,r*.32]);
  m.bezel(gold,[x,y-1,z],r*.31,r*.31,.77,[PI/2,0,0],20);
  for(let j=0;j<11;j++){
    const inner=j>=6;
    const a=phase+tau*j/(inner?5:6)+(inner?.3:0);
    const length=r*(inner?.62:1)*(.96+.07*sin(3*j));
    function petal(u:number,v:number):V {
      const side=2*u-1;
      const w=side*length*.43*sin(PI*v)**.62;
      const d=length*v;
      const h=r*((inner?.52:.27)*v+.14*sin(v*PI)+.13*side*side*sin(v*PI)+.06*sin(3*a)*v);
      return [x+d*sin(a)+w*cos(a),y+h,z+d*cos(a)-w*sin(a)];
    }
    m.grid(shine(inner?"#ffac93":j%2?"#e95182":"#c73672",.29),6,9,
      (u,v)=>new Vector3(...petal(u,v)),(u,v)=>.32+.73*v+.39*Math.abs(u*2-1),false);
    for(const u of [0,.5,1]){
      m.line(u===.5?shine("#ffbd89",.44):gold,[0,.25,.5,.75,1].map(v=>petal(u,v)),u===.5?.29:.44,1,5,2);
    }
    const point:V=[x+r*.17*sin(a),y+r*(.49+.06*cos(4*a)),z+r*.17*cos(a)];
    m.line(brass,[[x,y,z],point],.45);
    m.oval(dew,point,[.91,1,.91],undefined,6,4);
  }
  m.oval(shine("#ffad37"),[x,y+r*.41,z],[r*.14,r*.19,r*.14]);
}

function bee(stage:Sculpt){
  const honey=shine("#ffc458");
  stage.oval(honey,[0,0,3],[3.6,3.4,5.6]);
  for(const z of [1,4.5,7]){
    const r=3.8*Math.sqrt(1-((z-3)/5.7)**2);
    stage.oval(lead,[0,0,z],[r,r-.2,1.1]);
  }
  stage.oval(brass,[0,0,-2],[4,3.9,4]);
  stage.oval(lead,[0,0,-6],[3.2,3,2.6]);
  const wings=sides.map(s=>{
    stage.oval(dew,[s*2,1,-7],[1,1.4,1]);
    stage.line(lead,[[s,1,-7],[s*2,4,-10],[s*4,4,-11]],.36);
    for(let i=0;i<3;i++){
      const z=3*i-5;
      stage.line(lead,[[s,0,z],[s*5,-2,z],[s*4,-5,z+i]],.56);
      if(i===2)stage.oval(honey,[s*5,-3,2],[1.5,1.5,2]);
    }
    const wing=stage.branch("Honeybee wings",[s*2,3,-2]);
    wing.oval(shine("#adeaf0",.34),[s*6,0,2],[7,.48,3.1],[0,-s*.34,0]);
    wing.line(gold,[[0,0,0],[s*7,.3,-.7],[s*12,0,2]],.27);
    return wing.close();
  });
  stage.close();
  return (beat:number)=>wings.forEach((wing,i)=>wing.rotation.z=sides[i]*beat);
}

function smooth(x:number){
  const u=Math.max(0,Math.min(1,x));
  return u*u*(3-2*u);
}

export function enrich(set:LivingSet):void {
  const mount=joint(set.root,"Chapel espalier");
  const material=enamel();
  const m=new Sculpt(mount,material,"small");
  const vine=Array.from({length:61},(_,i)=>10*(i-30));
  m.line(metal("#704635"),vine.map(z=>[stem(z),3,z]),3.35);
  m.line(gold,vine.map(z=>[stem(z)+3*cos(z*.13),4+3*sin(z*.13),z]),.79);
  for(let i=0;i<26;i++){
    const z=-268+i*21+4*sin(i);
    const x=stem(z), s=i%2?1:-1;
    const reach=s*(21+6*sin(2*i))-x*.53;
    const tip:V=[x+reach,9+4*cos(i),z-21];
    m.sweep(metal(i%3?"#297871":"#478c76"),[[x,4,z,.45],[x+reach*.36,9,z-9,6,2],
      [x+reach*.72,11,z-13,7,2],[...tip,.1]],1,9,[0,1,0]);
    m.line(gold,[[x,5,z],[x+reach*.36,11,z-9],[x+reach*.72,13,z-13],tip],.45);
    if(i%3===0){
      m.line(brass,[[x,4,z],[s*26,8,z+13],[s*31,13,z+4],[s*23,14,z+1]],1);
      m.oval(shine("#fcba88"),[s*23,14,z+1],[2,2,2]);
    }
  }
  for(const z of [-289,-111,103,287]){
    const x=stem(z);
    m.oval(brass,[x,2,z],[10,5,11]);
    m.bezel(gold,[x,5,z],8,8,1,[PI/2,0,0],20);
    m.oval(shine("#5fae9a",.3),[x,6,z],[6,4,7]);
  }
  const flowers=[
    [-7,13,-249,21],[9,18,-171,27],[-5,20,-63,31],
    [4,18,53,32],[-11,14,154,21],[7,17,222,27],[1,11,270,13]
  ];
  flowers.forEach(([x,y,z,r],i)=>bloom(m,x,y,z,r,i*.89));
  m.close("Gilded briar");
  const route=set.route;
  if(route)route.left.add(mount.clone());
  const flights:Array<(t:number,cue:number)=>void>=[];
  // Each outer pair has its own visitor. Reserve the middle two roses
  // and the low channel between the vines for the blue glasswing.
  function resident(left:boolean,north:boolean,honey:boolean,phase:number){
    const pivot=joint(left && route?route.left:set.root,"Pollinator");
    const stage=new Sculpt(pivot,material,"small");
    const flap=honey?bee(stage):butterfly(stage,true);
    const scale=honey?.84:north?.55:.64;
    pivot.scale.setScalar(scale);
    const pair=north?[0,1]:honey?[4,5,6,5]:[4,5];
    const period=honey?3.85:5.67;
    flights.push((t,cue)=>{
      const clock=(t+phase)/period;
      const step=Math.floor(clock), u=clock-step;
      const [x,y,z,r]=flowers[pair[step%pair.length]];
      const [X,Y,Z,R]=flowers[pair[(step+1)%pair.length]];
      const v=smooth((u-.23)/.77);
      const air=sin(PI*v);
      const wave=t*4+phase;
      const side=Z>z?1:-1;
      const previous=flowers[pair[(step+pair.length-1)%pair.length]][2];
      const facing=previous<z?PI:0;
      const beat=sin(t*(honey?39:17)+sin(wave));
      pivot.position.set(x+(X-x)*v+side*air*(14+5*sin(wave*.65)),
        y+.6*r+(Y-y+.6*(R-r))*v+5*scale+air*(23+3*sin(wave)+cue*6),
        z+(Z-z)*v+air*4*cos(wave));
      pivot.rotation.set(.12*air*sin(wave),
        facing+((side>0?PI:0)-facing)*smooth((u-.09)/.37)+.25*sin(wave*.57),
        air*.19*cos(wave),"YXZ");
      flap(.45+.36*(1-air)+(.11+.53*air)*beat);
    });
  }
  resident(false,true,false,0);
  resident(false,false,true,4.4);
  if(route){
    resident(true,true,true,2.1);
    resident(true,false,false,6.2);
  }

  const pivot=joint(set.root,"Chapel crossing");
  pivot.scale.setScalar(.86);
  const flap=butterfly(new Sculpt(pivot,material,"small"),false);
  const crossing=route?route.span/128:0;
  // The two-second approach belongs to the receiving bank. End each leg
  // exactly at arrival so the crossing fraction never runs past one.
  const departure=10;
  const leg=departure+crossing;
  const west=route?.point(0,0), along=route?.point(0,0,1);
  const westYaw=west&&along?Math.atan2(along[0]-west[0],along[2]-west[2]):0;
  const tilt=west?Math.atan2(west[2],-west[0]):0;
  flights.push((t,cue)=>{
    const clock=t% (2*leg);
    const back=clock>=leg;
    const local=back?clock-leg:clock;
    const direction=back?-1:1;
    const wave=t*3.8;
    const beat=sin(15*t+.77*sin(wave)+.42*sin(t*2));
    // A full leg starts on the southern rose, visits the northern rose,
    // then enters the gap between the blossoms before crossing.
    let bank=back?0:1, x=0, y=18, z=0, air=1, yaw=direction*PI/2;
    if(local>=departure && crossing>0){
      const v=Math.min(1,(local-departure)/crossing);
      const arc=sin(PI*v)**2;
      air=smooth(v*10)*smooth((1-v)*10);
      bank-=direction*smooth(v);
      z=arc*10*sin(wave*.38);
      y-=arc*(2+1.8*cos(wave));
      yaw+=tilt*arc;
    }else{
      const a=local;
      const start=a<2;
      const u=start?a/2:a<7?(a-2)/5:(a-7)/3;
      const v=smooth(start?u:(u-.24)/.76);
      air=sin(PI*v);
      const low=18, south=18+.6*32+4.3, north=20+.6*31+4.3;
      x=start?4*v:a<7?4-9*v:-5*(1-v);
      y=start?low+(south-low)*v:a<7?south+(north-south)*v:north+(low-north)*v;
      z=start?53*v:a<7?53-116*v:-63*(1-v);
      x+=air*(12*sin(PI*v*1.5)+4*sin(wave));
      y+=air*(23+3*sin(wave)+6*cue);
      yaw=start?-direction*PI/2*(1+v):a<7?-direction*PI*(1-smooth((u-.06)/.36)):
        direction*PI*(smooth((u-.06)/.45)-.5*smooth((u-.56)/.44));
    }
    pivot.position.set(...(route?route.point(bank,y,z):[0,y,z] as V));
    const turn=(1-bank)*westYaw;
    pivot.position.x+=x*cos(turn);
    pivot.position.z-=x*sin(turn);
    yaw+=turn;
    pivot.rotation.set(air*.08*sin(wave),yaw+.13*air*sin(wave*.67),
      air*.12*cos(wave*.74),"YXZ");
    flap(.51+.41*(1-air)+(.1+.5*air)*beat);
  });
  set.ambient=true;
  set.pose=(_,kind,p,story=0)=>{
    const cue=kind==="rest"?0:sin(PI*p)**2;
    flights.forEach(fly=>fly(story,cue));
  };
  set.pose(0,"rest",0);
}
