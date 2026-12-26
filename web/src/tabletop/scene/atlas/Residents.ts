import {Group, Matrix4, Quaternion, Vector3, Mesh, MeshStandardMaterial, MeshBasicMaterial, AdditiveBlending, SphereGeometry} from "three";
import {Sculpt, enamel, shine, satin, metal, gold, brass, sides, tau, type V, type Paint} from "../characters/sculpt";
import {ease} from "./motionMath.ts";

const {cos,sin,PI}=Math;
const ink=metal("#11192c"), lapis=metal("#244957"), copper=metal("#91552f"), ivory=satin("#f9e8c5"),
  dark=satin("#291f2c"), jade=shine("#57ebc7",.58), moon=shine("#9bdcf3",.61);
function pulse(t:number,a:number,b:number){return sin(PI*Math.max(0,Math.min(1,(t-a)/(b-a))))**2;}
function linger(t:number,a:number,b:number,c:number,d:number){return ease((t-a)/(b-a))*ease((d-t)/(d-c));}
const pin=(m:Sculpt,p:Paint,v:V,r:number)=>m.oval(p,v,[r,r,r],[0,0,0],9,6);
const bead=(m:Sculpt,p:Paint,points:V[],r=.37,s=1)=>m.sweep(p,points.map(v=>[...v,r]),s,6,[0,1,0],2);
export type Resident = {root:Group;pose:(step:number,t:number,side:number)=>void; names:string[]};
function ready(root:Group,pose:Resident["pose"],names:string[]):Resident{
  pose(0,0,1);
  root.traverse(child=>{
    if(child instanceof Mesh){
      child.raycast=()=>{};
      child.castShadow=!child.material.transparent;
      child.receiveShadow=!child.material.transparent;
    }
  });
  return {root,pose,names};
}

// A kneeling brass archivist. Its pivoted monocle follows the script, while
// the orrery in the other hand opens a pair of independent cardan rings.
export function buildArchivist():Resident{
  const root=new Group();root.name="The index keeper";
  const base=new Sculpt(root,enamel());
  root.position.y=.45;
  for(const s of sides){
    base.oval(ink,[s*11,7,0],[8,7,15],[.16,0,s*.15]);
    base.oval(copper,[s*10,9,8],[7.7,5,8]);
    for(let i=0;i<3;i++)base.oval(i===0?brass:lapis,[s*(6+4*i),6,14],[2.6,3.5,6]);
    // A folio case clad in faded oxblood leather.
    for(let j=0;j<3;j++){
      const x=s*(7+j*4.6),h=22+(j*7)%10;
      base.oval(j===2?"#572828":dark,[x,16,-15],[3.8,h*.52,4],[.21,0,-.27*s]);
    }
  }
  const body=base.branch("Scribe's waist",[0,12,0]);
  body.loft(lapis,[[-4,6,8],[0,16,13],[9,19,16],[14,16,14],[19,17,16],[24,13,13],[27,9,9]],undefined,undefined,22,2);
  for(const [y,r] of [[2,17],[5,18],[18,17],[22,16]]){
    body.bezel(y===18?gold:brass,[0,y,0],r,r*.88,.9,[PI/2,0,0],20);
  }
  body.gem(brass,[0,12,15],[7.3,8,2.2],0,6);
  body.gem(ink,[0,12,16.7],[5.5,6,2.1],0,6);
  body.gem(jade,[0,12,18],[3,4,1.5],0,4);
  for(const s of sides){
    body.sweep(copper,[[9,3,9,1.1],[13,11,12,1.2],[15,22,9,1.4]],s,8);
    body.oval(brass,[s*20,19,0],[8.5,9,10]);
    body.oval(lapis,[s*21,21,0],[8,9,10]);
    for(let j=0;j<4;j++)pin(body,gold,[s*24,21+5*cos(j),6*sin(j)],1.1);
  }
  const neck=body.branch("Telescoping neck",[0,23,1]);
  neck.loft(brass,[[0,10,10],[5,12,11],[9,10,10],[11,8,8]],undefined,undefined,16,1);
  const head=neck.branch("Reading dome",[0,12,0]);
  head.oval(ink,[0,2,0],[17.5,15,15.8],[0,0,0],24,16);
  head.loft(copper,[[-12,9,8,-2],[-7,15,12,-3],[3,18.8,14,-3],[11,16.5,12,-3],[17,9,9,-2],[18,2,2]],undefined,undefined,24,2);
  head.oval(lapis,[0,11,-2],[16.3,7.5,12]);
  head.bezel(gold,[0,13,-2],15.5,11.3,.81,[PI/2,0,0],24);
  head.bezel(gold,[0,3,-2],18.6,14,.8,[PI/2,0,0],24);
  head.gem(brass,[0,11,9],[5,6,2.1],0,6);
  head.gem(jade,[0,11,10],[2.7,3.9,2],0,4);
  const eyes=head.branch("Twin irises");
  for(const s of sides){
    head.oval(ink,[s*8,2,11.6],[8.8,9,6]);
    head.bezel(brass,[s*8,2,16],7.55,7.5,1.45,[0,.12*s,0],20);
    head.bezel(gold,[s*8,2,17.3],6.6,6.5,.44,[0,.12*s,0],18);
    eyes.oval(jade,[s*8,2,16.9],[3.7,4,2]);
    eyes.oval(ink,[s*8+.33,2,18.4],[1.65,3,.8]);
    pin(eyes,shine("#fffcee"),[s*8-1.53,3.3,19],1);
    head.oval(brass,[s*17.8,2,1],[3.8,7.4,6.6]);
    head.oval(ink,[s*19.3,2,1],[3.5,5.1,4.9]);
    head.bezel(brass,[s*20.7,2,1],4.6,4.5,.9,[0,PI/2,0],12);
    head.sweep(copper,[[18,3,-2,1.2],[21,14,-4,.8],[23,22,-7,.62]],s,7);
    pin(head,gold,[s*23,22,-7],1.5);
  }
  head.gem(brass,[0,-6,14],[3,5.8,3],0,5);
  for(let i=-2;i<=2;i++)head.oval(gold,[i*2.2,-8,12],[.48,2.7,1.4]);
  eyes.close();head.close();neck.close();

  const elbow=body.branch("Lens hinge",[-21,10,7]);
  elbow.sweep(lapis,[[0,2,1,6],[-6,0,6,6],[-7,0,15,5.3],[-6,1,18,5]],1,10,[0,1,0]);
  elbow.bezel(brass,[-6,1,17],6.1,6.1,1.1);
  elbow.oval(copper,[-6,1,22],[5,5,6]);
  const lens=elbow.branch("Loupe",[-6,0,21]);
  const axis=new Vector3(),lateral=new Vector3(),normal=new Vector3(),target=new Vector3(),
    basis=new Matrix4(),rotation=new Quaternion();
  lens.sweep(brass,[[0,-4,0,1],[0,1,0,1.4],[0,12,0,1.1]],1,8);
  for(let i=0;i<3;i++)elbow.oval(gold,[-3-i*1.4,4,20+i*1.8],[2.9,1.2,1.23]);
  lens.bezel(gold,[0,22,0],10,10,1.25,[0,0,0],26);
  lens.bezel(copper,[0,22,-1.5],9.6,9.6,1,[0,0,0],24);
  lens.sweep(shine("#d2fbf2",.82),[[-7,21,.6,1],[-5.4,26,.7,1.1],[0,29,.8,.28]],1,8);
  const glass=new Mesh(new SphereGeometry(8.8,17,12),new MeshStandardMaterial({
    color:"#78dfef",transparent:true,opacity:.25,depthWrite:false,roughness:.12
  }));
  glass.position.set(0,22,0);glass.scale.z=.18;lens.bone.add(glass);
  lens.close();elbow.close();

  const palm=body.branch("Specimen hinge",[21,12,6]);
  palm.sweep(lapis,[[0,0,-4,6],[6,-5,5,6],[8,-5,13,6],[7,-5,20,5.6]],1,10,[0,1,0]);
  palm.oval(brass,[7,-3,21],[9,4,8]);
  for(let i=0;i<4;i++)palm.oval(gold,[1+i*4,-1.1,25],[1.8,3.4,2.5]);
  const stone=palm.branch("Celestial atlas",[7,7,20]);
  stone.gem(shine("#67f7d6"),[0,0,0],[4.9,6.5,4.9],0,7);
  const rings=[0,1].map((i)=>{
    const ring=stone.branch("Meridian ring "+i);
    ring.bezel(i?brass:gold,[0,0,0],8+i*2,8+i*2,.73,[0,0,0],22);
    pin(ring,ivory,[0,8+i*2,0],1.3);
    return ring.close();
  });
  stone.close();palm.close();body.close();base.close();
  root.rotation.y=-.57;

  function pose(step:number,t:number,side:number){
    const read=step===1?linger(t,.015,.31,.63,.97):0;
    const open=step===2?linger(t,.075,.32,.69,.96):0;
    const startled=step===3?pulse(t,.016,.31):0;
    const boast=step===3?linger(t,.196,.39,.7,.97):0;
    const idle=step===0?linger(t,.03,.22,.45,.71)-.57*linger(t,.53,.7,.78,.995):0;
    const lift=open+boast;
    const look=idle*side-.63*read+.66*open;
    body.bone.rotation.set(-.073*lift+.056*idle,.117*look,-.115*read+.065*open);
    neck.bone.position.y=23+3*startled+2*lift;
    head.bone.rotation.set(-.785+.156*read+.29*open-.17*boast-.234*startled+.066*idle,
      .153+.45*look+.19*boast,.061+.122*look-.216*startled);
    const wink=pulse(t,.244,.325)+pulse(t,.751,.826);
    eyes.bone.scale.y=1-.78*wink;
    eyes.bone.position.y=2*wink;
    elbow.bone.rotation.set(-.36-.37*read-.244*boast,.31*read,-.03-.07*lift);
    lens.bone.rotation.set(-.55+.13*read,.09-.14*read,-.15-.39*read-.13*boast);
    if(read>0) {
      // Swing the loupe on its actual wrist pivot. Orient the lens facing
      // the viewer and align the rim with the near aperture.
      head.bone.updateWorldMatrix(true,false);
      elbow.bone.updateWorldMatrix(true,false);
      target.set(-8,2,19).applyMatrix4(head.bone.matrixWorld);
      const local=elbow.bone.worldToLocal(target);
      normal.set(0,.891,.454).applyQuaternion(elbow.bone.getWorldQuaternion(rotation).invert());
      axis.subVectors(local,lens.bone.position).addScaledVector(normal,7).normalize();
      lateral.crossVectors(axis,normal).normalize();
      normal.crossVectors(lateral,axis).normalize();
      basis.makeBasis(lateral,axis,normal);
      lens.bone.quaternion.slerp(rotation.setFromRotationMatrix(basis),read);
    }
    palm.bone.rotation.x=-.22-.52*lift;
    stone.bone.position.y=7+9*open+16*boast+1.3*idle;
    stone.bone.rotation.set(.36*read,tau*lift+.22*idle,.16*look);
    rings[0].rotation.set(.86+lift*3.24,.56*lift,.01);
    rings[1].rotation.set(.37,.91+lift*5.76,.27*idle);
  }
  return ready(root,pose,["rest","inspect","decipher","discover"]);
}

// A hood with no body, carried by seven independently articulated strips of
// night sky. The censer and the veil use opposed counter-rotations.
export function buildVeil():Resident{
  const root=new Group();root.name="Vesper, the wayfinder";
  const base=new Sculpt(root,enamel());
  const violet=satin("#7348a0"), sky=metal("#344568"),blue=satin("#5f96b4");
  const opal=shine("#d6ebf2",.21), edge=metal("#e7c69a"), abyss=satin("#17152d");
  const anchor=base.branch("Weightless reliquary",[0,18,0]);
  for(let i=0;i<5;i++){
    const a=i*tau/5;
    anchor.gem(i%2?brass:moon,[17*cos(a),sin(a)*3,17*sin(a)],[1.7,3.5,1.7],a*.5,5);
  }
  const corset=base.branch("Orbiting mantle",[0,35,0]);
  corset.loft(abyss,[[-13,2,1],[-8,12,8],[0,10,8],[7,17,10],[13,18,10],[18,7,8]],undefined,undefined,18,2);
  corset.gem(gold,[0,7,10],[8,12,4],0,5);
  corset.gem(sky,[0,7,12],[6.9,10,3.3],0,5);
  corset.gem(moon,[0,7,15],[3.2,6,3],0,5);
  for(const s of sides){
    corset.sweep(violet,[[4,2,10,3],[14,8,6,6],[22,13,0,7],[28,19,-8,4],[31,21,-19,.15]],s,13);
    corset.sweep(sky,[[2,1,13,1.4],[9,7,12,2.4],[23,11,8,5],[35,13,0,.15]],s,11);
    bead(corset,edge,[[4,2,14],[9,6,14],[19,9,11],[25,11,10],[34,13,1]],1,s);
    for(let k=0;k<3;k++)pin(corset,opal,[s*(9+4*k),6+2*k,14-k*1.2],.8);
  }
  const head=corset.branch("Mask with a setting moon",[0,22,5]);
  head.loft(violet,[[-14,5,8,-5],[-7,16,14,-4],[2,17,16,-4],[10,14,13,-6],[19,8,9,-10],[26,2,4,-16],[27,.1,.16,-19]],undefined,undefined,22,2);
  head.loft(ink,[[-15,2,4,10],[-5,11,9,6],[5,12,9,7],[11,8,6,7],[14,1,6,6]],undefined,undefined,18,2);
  const eyes=head.branch("Eclipse apertures");
  for(const s of sides){
    head.sweep(ivory,[[.3,-14,15,.26],[5,-8,14,3],[10,-4,13,4.4],[12,4,10,4.3],[11,10,7,3]],s,9);
    head.sweep(ink,[[1.5,-2,17,.7],[6,1,16,3],[11,4,14,.42]],s,9);
    eyes.sweep(shine("#96fff2",.84),[[2.8,-1.7,17.7,.12],[7,1,18.6,1.72],[11,3.8,15,.04]],s,9);
    head.sweep(edge,[[.5,7,18,1.35],[6,8,16,2.4],[12,12,8,2.7],[18,17,4,1.4],[24,29,-7,.07]],s,9);
    head.sweep(blue,[[11,2,9,2.7],[18,7,6,5.1],[25,14,-3,3.6],[24,21,-12,1],[19,25,-14,.11]],s,11);
    head.sweep(shine("#8fc4f4",.35),[[13,2,14,.06],[18,6,11,.8],[24,13,2,.9],[24,19,-8,.09]],s,7);
    head.gem(gold,[s*13,-5,12],[2.6,4,2.4],0,6);
    head.gem(moon,[s*13,-11,12],[1.34,4,1.2],0,6);
  }
  head.gem(gold,[0,7,18],[3.5,6.2,2.4],0,4);
  head.gem(moon,[0,7,19.9],[1.8,3.7,2],0,4);
  eyes.close();head.close();
  const ribbons:Group[]=[];
  for(let i=0;i<7;i++){
    const ang=(i-3)*.38;
    const ribbon=corset.branch("Veil "+i,[14*sin(ang),6,-8*cos(ang)]);
    const r=i%2===0?1:-1;
    const len=51+7*sin(i*2.33);
    const outline=(u:number,f:number):V=>[
      (u-.5)*(13*sin(f*2.55+.56)+2.6)*(1-f**5)+r*3.2*sin(PI*2.2*f),
      -13*sin(f*PI*.78)+2.4*cos(u*PI*2)-4*f,
      -len*f
    ];
    ribbon.grid(i%3===0?blue:i%3===1?violet:sky,6,14,(u,v)=>new Vector3(...outline(u,v)),
      (_,v)=>.56+.76*v,false);
    for(const u of [0,1])bead(ribbon,u===0?edge:moon,Array.from({length:9},(_,k)=>outline(u,k/8)),.48);
    for(let k=1;k<5;k++) {
      const p=outline(.49,k*.176);p[1]+=1;
      ribbon.gem(k===3?gold:moon,p,[1.1,1.4,1.7],0,4);
    }
    ribbons.push(ribbon.close());
  }
  const astrolabe=corset.branch("Sunless orbit",[0,22,-8]);
  astrolabe.bezel(edge,[0,0,0],32,35,.81,[0,0,0],34);
  astrolabe.bezel(sky,[0,0,-1],34,37,.95,[0,0,0],38);
  for(let i=0;i<12;i++){
    const a=tau*i/12;
    astrolabe.gem(i%3===0?opal:gold,[33*cos(a),36*sin(a),0],[i%3===0?4:2,1,1],a,4);
  }
  astrolabe.close();
  const satellites=sides.map(s=>{
    const shard=corset.branch("Twin stars");
    shard.gem(gold,[0,0,0],[4,8,4],s*.23,6);
    shard.gem(moon,[0,1,1.6],[3.3,6,3.1],s*.23,5);
    shard.bezel(edge,[0,0,0],7,7,.66,[.74,0,.18*s],18);
    return shard.close();
  });
  const halo=new Mesh(new SphereGeometry(24,16,9),new MeshBasicMaterial({transparent:true,color:"#8a5dfc",opacity:.11,blending:AdditiveBlending,depthWrite:false}));
  halo.position.set(0,6,-7);corset.bone.add(halo);
  corset.close();anchor.close();base.close();
  root.rotation.y=-.57;

  function pose(step:number,t:number,side:number){
    const move=linger(t,0,.32,.56,1);
    const listen=step===0?side*(linger(t,.02,.26,.35,.61)-.5*linger(t,.45,.63,.74,.98)):0;
    const wind=step===1?move:0,bloom=step===2?move:0;
    const eclipse=step===3?linger(t,.031,.29,.65,.98):0;
    const whirl=step===3?ease(t):0;
    const spread=bloom+eclipse;
    const arc=pulse(t,0,1);
    const a=tau*t;
    const yaw=.39*listen+.57*wind-.25*bloom+.42*eclipse;
    corset.bone.position.y=35+4*arc+8*bloom+4*wind+6*eclipse;
    corset.bone.rotation.set(-.21-.055*listen+.083*wind,.19*yaw+.18*arc,-.105*wind+.083*listen);
    head.bone.rotation.set(-.935+.115*wind-.072*bloom-.124*eclipse,.21+yaw,.04+.137*listen+.237*wind);
    eyes.bone.scale.y=1-.92*pulse(t,.493,.563);
    for(const [i,r] of ribbons.entries()){
      const sway=sin(a*1.63+i*.58)*arc;
      r.rotation.set(.33+.21*sway+.16*wind,-(i-3)*(.547+.142*spread)+.247*sway,.17*cos(i)+.42*sway);
    }
    for(let i=0;i<satellites.length;i++){
      const s=sides[i],orbit=step===3?whirl*tau:step===2?ease(t)*tau:.23*arc;
      // Keep the two orbiters outside the mask and shoulder envelope.
      satellites[i].position.set(s*(33+6*spread)*cos(orbit),6+7*sin(orbit)+4*bloom,10+s*45*sin(orbit));
      satellites[i].rotation.set(-.33,s*orbit,s*.23+.56*move);
    }
    astrolabe.bone.rotation.set(-.57-.24*bloom-.38*eclipse,.08*wind,.21*listen+.62*bloom+tau*whirl);
    anchor.bone.rotation.y=-.28*listen-.36*move-tau*whirl;
    halo.material.opacity=.072+.085*breath(t)+.063*spread;
  }
  return ready(root,pose,["rest","listen","unfurl","eclipse"]);
}
const breath=(t:number)=>pulse(t,.02,.91);
