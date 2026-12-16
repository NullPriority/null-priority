import {Sculpt, brass, gold, metal, shine, sides, tau, type Paint, type V} from "../characters/sculpt";

const {sin,cos,PI,abs,max,min}=Math;
const teal=metal("#328883"), navy=metal("#102a39"), bronze=metal("#854526");
const ice=shine("#98ffed");
const flat:V=[PI/2,0,0],up:V=[0,1,0];
const half=169, radius=26, straight=half*2, arc=radius*PI, loop=2*(straight+arc);
const pitch=loop/3;
const clamp=(n:number)=>max(0,min(1,n));
const smooth=(n:number)=>clamp(n)**2*(3-2*clamp(n));
const wrap=(x:number,n:number)=>x-n*Math.floor(x/n);

// Along the right rail beads fall past two sprung chimes and the
// escapement. The other rail carries them uphill on brass dogs.
function track(d:number){
  const nominal=wrap(d,loop);
  // Speed up on the fall, brake on the approach to the lower pulley.
  // Preserve arc length and matching derivatives at both joints.
  const q=nominal<straight?nominal-8.5*sin(PI*nominal/straight)**2:nominal;
  const rise=q>straight+arc;
  const a=clamp((q-(rise?2*straight+arc:straight))/arc)*PI;
  const z=(rise?-1:1)*(min(straight,q-(rise?straight+arc:0))-half+radius*sin(a));
  const bow=abs(z)<half?sin(z*PI/half)**2:0;
  const x=(rise?-1:1)*(radius*cos(a)-(rise?0:6*bow));
  const y=22-12*z/(half+radius);
  return [x,y,z] as V;
}
function drum(m:Sculpt,p:Paint,x:number,y:number,z:number,r:number,h:number){
  m.loft(p,[[y,r*.93,r*.93,z,x],[y+h*.2,r,r,z,x],[y+h*.8,r,r,z,x],
    [y+h,r*.95,r*.95,z,x],[y+h,.1,.1,z,x]],undefined,undefined,20,1);
}

// Module two throughout. A tooth points along +Z at zero phase.
export function teeth(w:Sculpt,count:number){
  for(let i=0;i<count;i++){
    const a=tau*i/count;
    w.sweep(i===0?gold:brass,[
      [(count-2.6)*sin(a),0,(count-2.6)*cos(a),1.85,1.4],
      [count*sin(a),0,count*cos(a),1.52,1.4],
      [(count+1.5)*sin(a),0,(count+1.5)*cos(a),.95,1.1],
      [(count+1.7)*sin(a),0,(count+1.7)*cos(a),.82,.86]
    ],1,6,up,1);
  }
}

export function chimeClock(m:Sculpt){
  // An enamel trough behind the two raised runners keeps the marble
  // visible against the dark wood even when the board is seen from above.
  const path=Array.from({length:161},(_,i)=>track(loop*i/160));
  m.sweep(navy,path.map(([x,y,z])=>[x,y-2,z,7,2]),1,7,up,1);
  for(const s of sides){
    m.sweep(s===1?gold:brass,path.map(([x,y,z],i)=>{
      const [u,,v]=path[(i+1)%160], [a,,b]=path[(i+159)%160];
      const f=s*4.1/Math.hypot(u-a,v-b);
      return [x+f*(v-b),y,z-f*(u-a),1.23];
    }),1,6,up,1);
  }
  for(let j=0;j<18;j++){
    const [x,y,z]=track(loop*j/18);
    drum(m,bronze,x,.4,z,4.1,y-3);
    m.bezel(gold,[x,y-5,z],4,4,.72,flat,9);
  }

  // Blackened brass chassis seats the clock above the carved table rim.
  for(const s of sides){
    m.sweep(navy,[[0,2,s*190,1],[0,3,s*174,29,3],[0,3,s*91,26,3],[0,3,0,30,3]],1,10,up,1);
    m.sweep(brass,[[0,6,0,2],[s*13,6,s*35,1.3],[s*9,6,s*71,1],[0,6,s*94,1]],1,6,up);
  }
  // Slotted drive wheels carry the return chain over either end.
  const drums=sides.map(s=>{
    const y=track(s===1?straight:0)[1]-2;
    const hub=m.branch("chain drive",[0,y,s*half]);
    drum(m,bronze,0,0,s*half,6,y);
    hub.bezel(teal,[0,0,0],16,16,2,flat,24);
    hub.bezel(gold,[0,1,0],13,13,.68,flat,20);
    for(let j=0;j<8;j++){
      const a=j*tau/8;
      hub.sweep(brass,[[0,0,0,1.4],[12*sin(a),0,12*cos(a),1.12],[18*sin(a),0,18*cos(a),2]],1,5,up,1);
      hub.oval(j%2?gold:ice,[16*sin(a),2,16*cos(a)],[1.63,1.45,1.63],undefined,6,4);
    }
    teeth(hub,18);
    drum(hub,navy,0,-3,0,6.4,8);
    hub.gem(gold,[0,5,0],[4,2.4,4]);
    return hub.close();
  });

  // A thirteen-division midnight dial, two independent hands and a
  // gilt sun moving above the enamel on a separate shaft.
  drum(m,bronze,0,0,0,21,10);
  drum(m,teal,0,10,0,20,6);
  drum(m,navy,0,16,0,19,1.4);
  for(const r of [12,19.8])m.bezel(gold,[0,17.6,0],r,r,.77,flat,32);
  for(let j=0;j<13;j++){
    const a=j*tau/13;
    m.sweep(j===0?ice:gold,[[13*sin(a),18,-13*cos(a),.62],[18*sin(a),18,-18*cos(a),1.43]],1,5,up,1);
  }
  const hand=m.branch("index",[0,20,0]);
  hand.sweep(ice,[[0,0,6,2],[0,0,-5,1],[0,0,-13,2.5],[0,0,-18,.02]],1,6,up);
  hand.close();
  const sun=m.branch("solar wheel",[0,24,0]);
  sun.sweep(gold,[[0,0,11,2.2],[0,0,-13,.91]],1,6,up);
  sun.oval(shine("#ffd577"),[0,0,-10],[4,3,4]);
  for(let j=0;j<8;j++){
    const a=tau*j/8;
    sun.sweep(gold,[[3*cos(a),0,-10+3*sin(a),1.2],[6*cos(a),0,-10+6*sin(a),.04]],1,5,up,1);
  }
  sun.oval(brass,[0,0,0],[3,3,3]);
  sun.close();
  const chimes=sides.map(s=>{
    const z=s*91, height=track(z+half)[1]+4;
    drum(m,bronze,-5,.2,z,14,6);
    drum(m,teal,-5,6,z,7,height-7);
    const bell=m.branch("bell",[-5,height,z]);
    bell.loft(s>0?brass:teal,[[-7,12,12],[-6,13,13],[-4,10,10],[1,9,9],[6,7,7],[8,.3,.3]],undefined,undefined,16,2);
    for(const [h,r] of [[-6,13],[1,9],[5,7.8]])bell.bezel(gold,[0,h,0],r,r,.89,flat,18);
    // Each blow releases a clockwork flower. The leaves fold back
    // around the lamp on tangential hinges as the bell settles.
    drum(bell,bronze,0,7,0,4,4);
    bell.bezel(gold,[0,10,0],4,4,.74,flat,14);
    drum(bell,gold,0,10,0,1.3,4);
    bell.gem(ice,[0,15,0],[3.2,5,3.2]);
    const leaves=Array.from({length:6},(_,j)=>{
      const a=j*tau/6;
      const leaf=bell.branch("chime petal",[4*sin(a),11,4*cos(a)]);
      leaf.sweep(j%2?gold:teal,[[0,0,0,1,.85],[0,0,5,2.6,1],[0,.8,9,.08,.08]],1,7,up,1);
      leaf.sweep(brass,[[0,.8,0,.56],[0,1,5,.42],[0,1,8,.1]],1,5,up);
      leaf.oval(j%2?teal:ice,[0,1,5],[1.2,.82,1.5],undefined,7,4);
      leaf.bone.rotation.set(0,a,0,"YXZ");
      return leaf.close();
    });
    bell.close();
    const beater=m.branch("striker",[2,height,z-16]);
    beater.sweep(bronze,[[0,0,0,1.6],[11,0,14,1.2]],1,6,up,1);
    beater.oval(gold,[11,0,14],[3,3,3]);
    beater.close();
    drum(m,teal,2,0,z-16,2.5,height);
    return {leaves,bell:bell.bone,beater:beater.bone,station:z+half+8.5*sin(PI*(z+half)/straight)**2};
  });
  const beads=[0,1,2].map(i=>{
    const b=m.branch("marble");
    b.oval(shine(["#82ffec","#ff8849","#ffdb81"][i],.39),[0,0,0],[6,6,6],undefined,14,9);
    b.bezel(brass,[0,0,0],5.96,5.96,.54,flat,16);
    b.bezel(gold,[0,0,0],5.9,5.9,.47,[0,PI/2,0],16);
    b.close();
    const dog=m.branch("lift");
    dog.sweep(brass,[[-6,0,0,1.4],[6,0,0,1.4]],1,6,up,1);
    for(const s of sides)dog.oval(teal,[s*5,0,0],[2,3,2],undefined,6,4);
    return {b:b.bone,dog:dog.close()};
  });
  // Ball arrival at the gate steps the escapement. Retain the extra
  // distance after winding so the balls never rewind as a cue ends.
  // Cantilever the bearing beyond the turnaround so the ball
  // passes behind it even at the extremes of the swing.
  m.sweep(bronze,[[0,2.6,184,4,2],[0,2.6,211,4,2]],1,8,up);
  const pendulum=m.branch("balance",[0,12,211]);
  pendulum.sweep(brass,[[0,0,0,2],[0,0,63,1.6]],1,7,up,1);
  drum(pendulum,teal,0,-4,63,14,9);
  pendulum.bezel(gold,[0,5,63],12,12,1.4,flat,18);
  pendulum.gem(ice,[0,6,63],[6,2,7]);
  pendulum.close();
  drum(m,bronze,0,0,211,6,16);
  drum(m,gold,0,16,211,4,2);
  for(let i=-3;i<=3;i++){
    const a=i*.104;
    m.sweep(i===0?ice:brass,[[78*sin(a),2,211+78*cos(a),1],[85*sin(a),2,211+85*cos(a),i===0?2:1.1]],1,6,up);
  }
  const iris=m.branch("winding star",[0,27,0]);
  for(let j=0;j<13;j++){
    const ray=j*tau/13;
    iris.sweep(j%2?gold:ice,[[13*sin(ray),0,13*cos(ray),.25],[16*sin(ray+.08),0,16*cos(ray+.08),1.67],[20*sin(ray+.17),0,20*cos(ray+.17),.05]],1,5,up,1);
  }
  iris.bezel(gold,[0,0,0],12.9,12.9,.71,flat,26);
  iris.close();
  let lastCycle:number|undefined,lastTravel=0;
  let previous=0,extra=0;
  return (t:number,power:number,_p:number,ash:number)=>{
    if(t<previous)extra=0;
    extra+=min(.12,max(0,t-previous))*power*77;
    previous=t;
    const distance=t*47+extra;
    const position=Math.floor((distance-chimes[0].station)/loop);
    if(lastCycle!==undefined && position>lastCycle && distance-lastTravel<12){
      m.bone.parent?.userData.chime?.();
    }
    lastCycle=position;
    lastTravel=distance;
    iris.bone.visible=power>.005;
    iris.bone.scale.setScalar(power*(1-ash));
    iris.bone.position.y=30+8*power;
    iris.bone.rotation.y=-distance/69;
    for(const hub of drums)hub.rotation.y=-distance/radius;
    beads.forEach(({b,dog},i)=>{
      const q=wrap(distance+i*pitch,loop);
      const [x,y,z]=track(q);
      b.position.set(x,y+5.7,z);
      const [u,,w]=track(q+.05);
      b.rotation.set((distance+i*pitch)/6,Math.atan2(u-x,w-z),0,"YXZ");
      b.scale.setScalar(1-.13*ash);
      dog.visible=q>straight+arc&&q<2*straight+arc;
      if(dog.visible){
        const k=smooth((q-straight-arc)/17)*smooth((2*straight+arc-q)/17);
        dog.position.set(x,y+3,z+6.7);
        dog.scale.setScalar(k);
      }
    });
    for(const {bell,station,beater,leaves} of chimes){
      const d=wrap(distance-station+pitch/2,pitch)-pitch/2;
      leaves.forEach((leaf,j)=>{
        const age=d-(j%2)*3;
        const bloom=smooth(age/14)*(1-smooth((age-24)/44));
        leaf.rotation.x=-1.38+1.32*bloom;
      });
      const strike=smooth((d+13)/13)*(1-smooth(d/16));
      beater.rotation.y=-.14-.215*strike;
      bell.rotation.z=d>0?.15*sin(d*.41)*Math.exp(-d*.052)*(1-smooth((d-70)/28)):0;
    }
    const ticks=(distance-half-8.5)/pitch;
    hand.bone.rotation.y=-(Math.floor(ticks)+smooth(wrap(ticks,1)*9))*tau/13;
    sun.bone.rotation.y=-ticks*tau;
    pendulum.bone.rotation.y=.23*sin(ticks*tau*2);
  };
}
