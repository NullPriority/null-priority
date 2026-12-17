import {miningCrew,inclineWinch} from "./miningCrew";
import {CatmullRomCurve3,Group,InstancedMesh,Mesh,Object3D,Vector3} from "three";
import {Sculpt,brass,gold,enamel,metal,shine,sides,type V} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const {sin,cos,PI}=Math;
const steel=metal("#455062"), copper=metal("#b75b2e"), basalt="#322938";
const ease=(t:number)=>{const u=Math.max(0,Math.min(t,1));return u*u*(3-2*u);};

// Turn out of the centre lane and climb behind the furnace. The rail
// compensates for the bank's yaw so the crossing stays screen-horizontal.
export function oreRail(set:LivingSet, span:number, angle:number) {
  const rig=new Group();
  set.root.add(rig);
  const m=new Sculpt(rig,enamel(),"small");
  const at=(distance:number,y:number)=>new Vector3(-distance*cos(angle),y,-distance*sin(angle));
  const mine=at(span,0);
  const portal=m.branch("basalt adit",mine.toArray());
  portal.bone.rotation.y=-angle;
  for(const s of sides){
    for(let i=0;i<11;i++){
      const r=10+6*cos(i*5);
      const z=s*(17+i*6);
      portal.oval(i%2?"#60454a":"#40343c",[-9+10*sin(i*7),-5,z],[r,13+8*cos(i),14],[.1,i,.2],8,5);
      if(i%2)portal.gem(shine("#c25523",.45),[-5,8,z],[4,7,3]);
    }
    portal.line(copper,[[13,0,s*13],[13,19,s*13],[13,26,s*6],[13,26,0]],2.2,1,9,1);
    portal.oval(shine("#ffaf40"),[16,17,s*13],[1.9,2.6,1.9]);
  }
  // A raised stone lip and chute hide the ore until it clears the gate.
  for(const side of sides){
    portal.line(steel,[[10,31,side*7],[27,27,side*7],[27,24,side*7]],2);
    portal.line(brass,[[22,0,side*12],[22,27,side*8]],1.1);
  }
  portal.sweep(steel,[[9,30,0,8,1],[15,29,0,7,1],[27,25,0,6,1]],1,8,[0,1,0]);
  portal.oval(basalt,[-12,-4,0],[29,38,25],[0,0,0],11,6);
  portal.oval("#130d18",[9,9,0],[5,17,14]);
  const crew=miningCrew(portal);

  const drill=portal.branch("cutting drum",[-12,20,-20]);
  drill.bezel(steel,[0,0,0],12,12,3,[0,0,0],18);
  for(let i=0;i<10;i++){
    const a=i*PI/5;
    drill.line(brass,[[0,0,0],[13*sin(a),13*cos(a),0]],1.15);
    drill.gem(gold,[14*sin(a),14*cos(a),0],[2,2.7,2]);
  }
  drill.close();portal.close();

  // Ease into the turn early enough for both rigid axles to stay on the rails.
  const route=new CatmullRomCurve3([at(span-26,4),at(span-56,4),at(span*.55,4),at(130,4),at(76,4),
    new Vector3(-54,6,-9-34*sin(angle)),new Vector3(-44,8,-26),new Vector3(-44,22,-103),
    new Vector3(-44,39,-210),new Vector3(-44,47,-256),new Vector3(-42,48,-274)]);
  route.arcLengthDivisions=1200;
  const length=route.getLength();
  const count=Math.ceil(length/4);
  const samples=route.getSpacedPoints(count);
  const radius=2.2;
  const terminals=sides.map(end=>{
    const u=end<0?0:1;
    const q=route.getPointAt(u),dir=route.getTangentAt(u);
    const station=m.branch("Sprung rail stop",q.toArray());
    station.bone.rotation.y=-Math.atan2(dir.z,dir.x);
    station.bone.rotation.z=Math.asin(dir.y);
    for(const distance of [4,8,12,16,19]){
      const extension=q.clone().addScaledVector(dir,end*distance);
      if(end<0)samples.unshift(extension);else samples.push(extension);
    }
    return inclineWinch(station,end,radius);
  });
  // One loop over both drums. The lower strand returns below the sleepers.
  const rope=samples.map(q=>q.clone().add(new Vector3(0,1.5,0)));
  const wrap=(end:number)=>{
    const dir=route.getTangentAt(end>0?1:0);
    const hub=samples[end>0?samples.length-1:0];
    for(let i=1;i<12;i++){
      const a=i*PI/12;
      const q=hub.clone().addScaledVector(dir,end*radius*sin(a));
      q.y+=1.5-radius+end*radius*cos(a);
      rope.push(q);
    }
  };
  wrap(1);
  for(let i=samples.length-1;i>=0;i--)rope.push(samples[i].clone().add(new Vector3(0,1.5-2*radius,0)));
  wrap(-1);
  rope.push(rope[0]);
  m.sweep(metal("#e7a34a"),rope.map(q=>[q.x,q.y,q.z,.53]),1,7,[.2,1,.3],1);
  const distances=[0];
  for(let i=1;i<rope.length;i++)distances.push(distances[i-1]+rope[i].distanceTo(rope[i-1]));
  const circuit=distances[distances.length-1];
  const ferrule=new Sculpt(new Group(),enamel(),"small");
  ferrule.oval(shine("#fff09d",.68),[0,0,0],[.79,.79,1.35],[0,0,0],7,4);
  const shape=ferrule.close().children[0] as Mesh;
  const links=new InstancedMesh(shape.geometry,shape.material,Math.ceil(circuit/16));
  links.frustumCulled=false;
  links.name="Travelling cable ferrules";
  rig.add(links);
  const marker=new Object3D();
  const haul=(travel:number)=>{
    for(const turn of terminals)turn(travel);
    let j=1;
    for(let i=0;i<links.count;i++){
      const d=(travel+i*circuit/links.count)%circuit;
      if(d<distances[j-1])j=1;
      while(distances[j]<=d)j++;
      marker.position.lerpVectors(rope[j-1],rope[j],(d-distances[j-1])/(distances[j]-distances[j-1]));
      marker.lookAt(rope[j]);
      marker.updateMatrix();
      links.setMatrixAt(i,marker.matrix);
    }
    links.instanceMatrix.needsUpdate=true;
  };
  const forward=new Vector3(),offset=new Vector3();
  const rails:V[][]=[[],[]];
  samples.forEach((q,i)=>{
    forward.subVectors(samples[Math.min(samples.length-1,i+1)],samples[Math.max(i-1,0)]).normalize();
    offset.set(-forward.z,0,forward.x).normalize();
    const p=(n:number,h=0):V=>[q.x+n*offset.x,q.y+h,q.z+n*offset.z];
    if(i%8===4){
      m.sweep(steel,[[...p(-3,-.5),1.48],[...p(3,-.5),1.48]],1,12,[0,1,0],1);
      for(const s of sides)m.oval(brass,p(2*s,-.5),[1.7,1.7,1.7]);
    }
    for(const [j,s] of sides.entries()){
      rails[j].push(p(s*6));
      if(i%2===0)m.sweep(steel,[[...p(s*1.4,-1.8),1.8],[...p(s*10,-1.8),1.8]],1,6,[0,1,0],1);
      if(i%10===0)m.gem(shine("#ff9236",.65),p(s*9),[1.15,1,1.15]);
      if(q.y>6&&i%2===0){
        const [x,,z]=p(s*6);
        m.line(brass,[[x,0,z],p(s*6)],1.2);
      }
    }
  });
  // A dark bed seats the ties in the stone. Brace the return climb.
  const bedPath=samples.filter(q=>q.y<5).map(q=>[q.x,.3,q.z,11.5,1] as [number,number,number,number,number]);
  m.sweep(basalt,bedPath,1,8,[0,1,0],1);
  for(const [i,q] of samples.entries()){
    if(q.y<=9||i%2)continue;
    for(const side of sides){
      const next=samples[i-2];
      m.line(steel,[[next.x+side*6,1,next.z],[q.x+side*6,q.y-2,q.z]],.9);
    }
  }
  for(const rail of rails)m.sweep(brass,rail.map(v=>[...v,1.25]),1,8,[0,1,0],1);
  const carriage=m.branch("incline skip");
  const bed=carriage.branch("tipping cradle",[0,5,0]);
  // The bucket rotates about the discharge lip. A hinged end panel
  // opens above the chute before any material reaches the threshold.
  const tire=metal("#282637"), edge=metal("#b0b9bc"), iron=metal("#667685");
  bed.sweep(iron,[[-10,0,0,7,1],[10,0,0,7,1]],1,8,[0,1,0],1);
  const gate=bed.branch("End gate",[0,11,8]);
  for(const s of sides){
    const wall=s===1?gate:bed;
    const y=s===1?-11:0,z=s===1?0:-8;
    wall.grid(iron,5,4,(u,v)=>new Vector3((u-.5)*(19+5*v),y+11*v,z+s*1.3*(v-1)),undefined,false);
    wall.line(edge,[[-12,y+11,z],[12,y+11,z]],.79);
    for(const x of [-8,0,8])wall.line(steel,[[x,y,z-1.3*s],[x,y+11,z]],.64);
    bed.grid(iron,5,4,(u,v)=>new Vector3(s*(9.5+v*2.5),11*v,(u-.5)*(13.4+2.6*v)),undefined,false);
    bed.sweep(edge,[[s*12,11,-8,.77],[s*12,11,8,.77]],1,8,[0,1,0],1);
    for(const d of [-1,0,1]){
      bed.sweep(steel,[[9.6*s,0,6.7*d,1],[12*s,11,8*d,1]],1,7,[0,1,0],1);
      for(const h of [1,5,10])bed.oval(brass,[s*(10.45+h*.22),h,d*(6.7+.12*h)],[.47,.51,.53]);
    }
    carriage.line(steel,[[s*8,3,-5],[s*8,7,6]],1.2);
    carriage.oval(gold,[s*8,7,6],[1.25,1.25,1.25]);
    carriage.sweep(tire,[[-9,4,3*s,1.1],[9,4,3*s,1.1]],1,7,[0,1,0],1);

    carriage.sweep(steel,[[s*5.7,3.6,-7,.8],[s*5.7,3.6,7,.8]],1,8,[0,1,0],1);
    for(const t of sides){
      const panel=t===1?gate:bed;
      const brace=(h:number,lift=0):V=>[s*(4+h*.23),h-(t===1?11:0),t*(6.94+h*1.3/11+lift)-(t===1?8:0)];
      panel.line(copper,[brace(.5),brace(10.5)],.63);
      for(const h of [2,5,9])panel.oval(gold,brace(h,.5),[.39,.39,.35],[0,0,0],7,4);
      const x=s*5.7,y=3.6;
      // Turned wheels with an inboard flange, inset web and bronze hub.
      carriage.sweep(tire,[[x,y,t*4.65,.1],[x,y,t*4.7,2.85],[x,y,t*5,2.85],
        [x,y,t*5.15,2.45],[x,y,t*7.4,2.45],[x,y,t*7.45,.1]],1,16,[0,1,0],1);
      carriage.bezel(edge,[x,y,t*7.43],2.04,2.04,.31,[0,0,0],16);
      carriage.oval(brass,[x,y,t*7.58],[1.2,1.2,.56]);
      carriage.oval(gold,[x,y,t*8],[.59,.59,.33]);
    }
  }
  // The jaws enclose the moving rope and carry the drawbar into both sills.
  carriage.sweep(steel,[[0,4,-4,1],[0,4,4,1]],1,8,[0,1,0],1);
  for(const side of sides){
    carriage.line(copper,[[0,4,side*2.5],[0,1.5,side*.98]],.72);
    carriage.line(brass,[[-2,1.5,side*.98],[2,1.5,side*.98]],.58);
    for(const z of sides){
      carriage.line(steel,[[side*7,4,z*3],[side*9.6,4,z*5]],.95);
      carriage.oval(tire,[side*9.5,4,z*5],[.5,1.43,1.4]);
    }
  }
  gate.close();bed.close();carriage.close();m.close();
  const pose=set.pose;
  const point=new Vector3(), tangent=new Vector3();
  set.pose=(time,kind,p,story=0,turn)=>{

    const shift=story%48;
    const t=shift<16?shift:shift<46?16+(shift-16)*14/30:shift-16;
    // Trapezoidal haul speed with short acceleration and braking ramps.
    const f=Math.max(0,Math.min(1,(t-16)/14));
    const run=(f<.15?f*f/.3:f>.85?.85-(1-f)**2/.3:f-.075)/.85;
    const u=1-ease((t-1)/12)+run;
    route.getPointAt(u,point);route.getTangentAt(u,tangent);
    carriage.bone.position.copy(point);
    carriage.bone.rotation.y=-Math.atan2(tangent.z,tangent.x);
    carriage.bone.rotation.z=Math.asin(tangent.y);
    haul(u*length);
    crew(t);
    drill.bone.rotation.z=-PI*6*ease((t-11)/5);
    const tip=ease((t-30)/.9)+1-ease(t/.8);
    const angle=.72*tip;
    bed.bone.rotation.x=angle;
    bed.bone.position.set(0,7+6.7*sin(angle),6.7*(1-cos(angle)));
    gate.bone.rotation.x=-1.68*(ease((t-30)/.31)+1-ease((t-.56)/.32));
    carriage.bone.updateMatrix();
    bed.bone.updateMatrix();
    // Evaluate the ore after the moving cradle and its gate.
    pose(time,kind,p,story,turn);
  };
}
