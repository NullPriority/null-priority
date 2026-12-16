import {Group, Mesh} from "three";
import {Sculpt, brass, enamel, gold, ink, metal, shine, sides, tau} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

const flat:[number,number,number]=[Math.PI/2,0,0];
const jade=metal("#396866"), basalt=metal("#45435a"), bone="#c0ad97";
const ease=(t:number)=>{
  const x=Math.min(1,Math.max(0,t));
  return x*x*(3-2*x);
};

export function enrich(set:LivingSet):void {
  const root=new Group();
  root.name="The sleeper's reliquary";
  root.position.z=249;
  set.root.add(root);
  const m=new Sculpt(root,enamel(),"small");
  m.loft(basalt,[[.3,36,40],[4,36,40],[7,32,37],[9,30,34]],undefined,undefined,12,1);
  m.bezel(brass,[0,6,0],32,36,1.3,flat,24);
  m.oval(ink,[0,9,0],[20,1,25]);
  m.bezel(jade,[0,10,0],19,24,2,flat);
  for(const s of sides){
    m.gem(brass,[0,10,s*30],[5,2,6]);
    m.gem(shine("#69bfb1",.4),[0,12,s*30],[2,1,3]);
  }
  const hands=sides.map(s=>{
    m.oval(jade,[s*27,11,0],[8,7,16]);
    m.sweep(brass,[[s*27,16,-14,2.7],[s*27,16,14,2.7]],1,9,[0,1,0]);
    const hand=m.branch("ossuary hinge",[27*s,16,0]);
    hand.oval(basalt,[0,0,0],[4,4,12]);
    for(const k of sides)hand.bezel(gold,[0,0,k*10],4,4,.9);
    for(let i=-2;i<=2;i++){
      const z=i*7.2, reach=24-i*i*1.8+(s===1&&i===2?-4:0);
      hand.sweep(bone,[[0,0,z*.65,2.6],[4,5,z*.82,2],[9,9,z,2.8]],-s,8);
      hand.oval("#e1cfac",[-s*9,9,z],[3,3,3]);
      hand.sweep(bone,[[10,9,z,2.5],[13,10,z,1.9],[reach-3,11,z,2.2]],-s,8);
      hand.sweep(i===0?gold:brass,[[reach-3,11,z,2.3],[reach,10,z,1.6],[reach+1,8,z,.25]],-s,7);
    }
    return {s,pivot:hand.close()};
  });
  const shaft=m.branch("telescoping bronze",[0,9,0]);
  shaft.sweep(brass,[[0,0,0,5],[0,1,0,5],[0,2,0,5]]);
  shaft.close();
  const lift=m.branch("votive piston");
  lift.oval(jade,[0,-3,0],[15,4,18]);
  lift.bezel(gold,[0,-2,0],14,17,1,flat);
  lift.oval("#c7d9c3",[0,0,0],[13,6,15]);
  const iris=lift.branch("watchful opal",[0,5.5,0]);
  iris.oval(shine("#46cdbd",.55),[0,0,0],[8,2.2,9]);
  iris.oval(ink,[0,2,0],[2.4,1,7]);
  iris.oval(shine("#efffea"),[-2,2.7,2],[1.3,.8,1.3]);
  iris.close();
  for(let i=0;i<18;i++){
    const a=i*tau/18;
    lift.oval(i%3?brass:gold,[14*Math.sin(a),-1,16*Math.cos(a)],[.85,1.3,.85]);
  }
  const film=lift.branch("Balm meniscus",[0,8.5,0]);
  film.bezel(shine("#acefdb",.62),[0,0,0],1,1,.14,flat,24);
  film.close();
  lift.close();
  m.close();
  root.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});

  const previous=set.pose;
  const choir=ossuary(set);
  set.ambient=true;
  set.pose=(time,kind,p,story=0,turn)=>{
    previous(time,kind,p,story,turn);
    const t=story%32;
    const wet=choir(t);
    const open=ease((t-6)/2)*(1-ease((t-16)/2));
    const rise=ease((t-8)/1.6)*(1-ease((t-14.4)/1.6));
    for(const {s,pivot} of hands)pivot.rotation.z=-s*(.14+1.13*open);
    shaft.bone.scale.y=1+9*rise;
    lift.bone.position.y=14+18*rise;
    const look=rise*(1-ease((t-9)/1.3)+ease((t-13)/1.6));
    iris.bone.position.x=look*(2*Math.sin(t*2)+(kind==="touch"?Math.sin(Math.PI*p):0));
    iris.bone.position.z=-2*look;
    iris.bone.scale.x=1-.52*Math.sin(Math.PI*ease((t-11.6)/1.65));
    film.bone.visible=wet>0&&wet<1;
    film.bone.scale.set(10*wet,1,11*wet);
    film.bone.position.y=8.5-4*wet*wet;
  };
  set.pose(0,"rest",0);
}



// Articulated ribs flank the existing skull niches.
function ossuary(set:LivingSet){
  const gallery=new Group();
  gallery.name="Choir of the unquiet";
  set.root.add(gallery);
  const m=new Sculpt(gallery,enamel(),"small");
  const cold=shine("#7dedcf",.54);
  const ribs:{pivot:Group,z:number,s:number}[]=[];
  for(const s of sides){
    for(const end of sides){
      m.sweep(jade,[[32,1,68*end,4],[32,3,118*end,5],[32,2,189*end,4],[31,1,207*end,.4]],s,9,[0,1,0]);
      m.sweep(brass,[[32,4,70*end,1],[32,7,118*end,1],[32,5,190*end,1]],s,7,[0,1,0]);
      for(let i=0;i<5;i++){
        const z=end*(89+i*24);
        m.oval(basalt,[32*s,5,z],[7,6,9]);
        m.sweep(brass,[[32,9,z-6,3],[32,9,z+6,3]],s,8,[0,1,0]);
        const rib=m.branch("Hinged ivory",[32*s,9,z]);
        const reach=22-1.7*Math.abs(i-2)+(s===1&&i===3?-7:0);
        rib.oval(gold,[0,0,0],[4,4,4]);
        rib.sweep(bone,[[0,0,0,3.4],[3,9,0,3],[10,15,1,2.4],[reach,17,3,.35]],-s,8);
        rib.sweep(jade,[[0,1,0,4],[1,5,0,3.8],[2,7,0,3.3]],-s,8);
        rib.sweep(brass,[[1,5,0,3.9],[2,7,0,3.5]],-s,8);
        rib.gem(cold,[-s*8,15,2],[2,2,2.6]);
        ribs.push({pivot:rib.close(),z,s});
      }
    }
    m.oval(basalt,[s*30,2,-274],[10,7,14]);
    m.sweep(jade,[[30,4,-274,7],[28,24,-276,4],[22,37,-277,3],[0,48,-278,2]],s,10);
    m.sweep(brass,[[32,6,-270,2],[30,24,-272,1.6],[23,38,-274,1],[0,49,-275,.7]],s,7);
    m.sweep(bone,[[29,15,-275,3],[22,29,-275,2],[12,32,-275,1],[8,31,-275,.2]],s,7);
    m.gem(gold,[s*29,13,-274],[6,4,6]);
  }
  const bell=m.branch("Mourning lamp",[0,48,-278]);
  bell.sweep(brass,[[0,0,0,1],[0,-14,0,1]]);
  bell.loft(jade,[[-31,1,1],[-28,7,7],[-25,8,8],[-24,5,5]],undefined,undefined,10,1);
  bell.oval(cold,[0,-20,0],[5,8,5]);
  bell.bezel(gold,[0,-25,0],8,8,1,flat);
  for(const s of sides)bell.sweep(brass,[[7,-25,0,1],[6,-17,0,1],[0,-12,0,1]],s,7);
  bell.close();
  m.close();
  gallery.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});
  const tend=apothecary(set);
  return (t:number)=>{
    const wet=tend(t);
    for(const {pivot,z,s} of ribs){
      const delay=Math.abs(z)*.014;
      const wake=ease((t-3-delay)/2)*(1-ease((t-20+delay)/2));
      pivot.rotation.z=s*(-.67+.93*wake);
    }
    const peal=ease((t-1)/1.1)*(1-ease((t-4)/2.7));
    bell.bone.rotation.z=.82*peal*Math.sin((t-1)*4);
    return wet;
  };
}

// The keeper holds the bucket axle between its feet in bank coordinates.
function apothecary(set:LivingSet){
  const seal=set.root.getObjectByName("seal");
  const veil=new Group();
  veil.name="Ivory sexton";
  const souls=set.root.getObjectByName("wisp procession");
  if(!seal)return ()=>0;
  // The crypt plinth compresses height. Fly in the eye's unscaled bank frame.
  set.root.add(veil);
  const balm=shine("#ffdf93",.69);
  const m=new Sculpt(set.root,enamel(),"small");
  m.bezel(brass,[0,8,36],8,8,1.3,flat);
  m.oval(balm,[0,8,36],[7.4,2,7.4]);
  const body=new Sculpt(veil,enamel(),"small");
  const ivory="#d8d3b6", spectral=shine("#75eadb",.52);
  // The skull looks down the beak at the vessel. A ribbed keel links the
  // talons to the shoulder girdle, leaving the crown clear of the wings.
  body.sweep(bone,[[0,2,-6,2.5],[0,0,0,2.6],[0,0,7,1.8],[0,2,13,.8]]);
  body.oval("#233239",[0,1,2],[4,3.4,7]);
  body.oval(ivory,[0,5,-6],[6.8,5.8,6.2],undefined,22,14);
  body.sweep(bone,[[0,4,-9,3.4],[0,3,-13,2.5],[0,1,-16,.4]]);
  body.gem(ink,[0,6.5,-11],[1,1.2,1.5]);
  for(let j=0;j<4;j++){
    const z=j*2.8;
    for(const side of sides)body.sweep(ivory,[[0,4.8,z,.8],[4.2,3,z,.72],[5,-.6,z+.5,.59],[2,-2,z+1,.22]],side,7);
  }
  for(const side of sides){
    body.oval(ink,[side*3.6,8,-8.6],[2.65,2.15,2.65]);
    body.oval(spectral,[side*3.8,9.4,-9.6],[.8,.9,1.15]);
    body.sweep(ivory,[[side*4,6,-3,1.3],[side*6,8,1,1],[side*6.2,10,5,.12]]);
  }
  const wings=sides.map(s=>{
    const wing=body.branch("Ossuary wing",[5*s,2,3]);
    wing.sweep(ivory,[[0,0,0,1.25],[7,3,-3,1.1],[15,4,-2,.82],[21,2,4,.12]],s,9);
    for(let i=0;i<6;i++){
      const x=2.8+2.6*i,z=-2.8+Math.abs(i-2)*.74;
      wing.sweep(i%2?jade:"#35595e",[[x,2,z,.7],[x+1,2,3,1.72],[x+2,0,13-i*.92,.08]],s,7);
      wing.sweep(i%2?ivory:spectral,[[x,3,z,.57],[x+1,3,4,.45],[x+2,.2,13-i*.92,.08]],s,6);
    }
    return {s,pivot:wing.close()};
  });
  // Talons straddle the rim axle. The pail can turn without moving either foot.
  for(const s of sides){
    body.sweep(jade,[[4,-2,-2,2],[6,-6,-5,1.6],[6,-10,-10,1]],s,8);
    body.oval(brass,[6*s,-10,-10],[1.8,1.6,1.6]);
    for(const x of [5.3,6.7])
      body.sweep(gold,[[x,-10,-9, .6],[x,-11.5,-10,.55],[x,-10.6,-11.4,.12]],s,7);
  }
  body.close();
  // Separate landing ledges leave the sliding seal clear.
  for(const [x,z,h] of [[0,65,13],[23,63,15]]){
    m.loft(basalt,[[0,10,9],[h-3,7,6],[h,9,8],[h,0,0]],v=>{v.x+=x;v.z+=z;},undefined,10,1);
    m.bezel(brass,[x,h,z],8,7,.9,flat);
  }
  // A fixed roost for the feet beside the bucket stand.
  m.line(brass,[[15,15,63],[31,15,63]],1.6);
  m.bezel(gold,[23,13,63],8,7,.7,flat);
  m.oval(ink,[0,13,65],[7,.25,6]);
  m.bezel(gold,[0,13.3,65],5,5,.39,flat);
  const bucket=m.branch("Votive pail");
  bucket.loft(jade,[[-7,.1,.1],[-7,3.6,3.6],[0,5,5],[0,4.2,4.2],[-6,3,3],[-6,.1,.1]],undefined,undefined,16,1);
  bucket.bezel(gold,[0,0,0],4.9,4.9,.65,flat);
  bucket.bezel(brass,[0,-6,0],3.8,3.8,.6,flat);
  for(const s of sides)bucket.sweep(gold,[[4.7,0,0,.8],[6.6,0,0,.8]],s,8);
  bucket.close();
  const drop=m.branch("Amber unguent");
  drop.oval(balm,[0,0,0],[3.8,2.2,3.8]);
  drop.oval(shine("#fff5cc"),[-1,2,0],[1,.55,1]);
  drop.close();
  m.close();
  for(const node of [veil,drop.bone,bucket.bone])node.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});
  return (t:number)=>{
    const step=(a:number,b:number)=>ease((t-a)/(b-a));
    seal.position.z=-25*(step(.3,2.3)-step(21,23.4));
    seal.rotation.y=0;
    if(souls){
      souls.position.set(0,1+2*Math.sin(t*tau/8),0);
      souls.visible=true;
    }
    const perch=1-step(.7,2.2)+step(20.25,21.6);
    const hop=step(.4,1.3)-step(1.6,2.45)+step(19.95,20.65)-step(21,21.8);
    const carry=step(2.6,3.25)-step(19.15,19.85);
    const scoop=step(3.1,4.25)-step(4.65,5.55);
    const well=step(2.95,4)-step(5.1,6.5);
    const fly=step(5,6.6)-step(17.65,19.15);
    const cross=step(5.9,10.4)-step(13.7,18.65);
    const hover=step(9.5,10.5)-step(12.8,14);
    const yaw=Math.PI*(step(5.2,6.55)-step(13,14.35));
    const beat=t*tau*1.5;
    const active=step(.1,.85)-step(21.5,22.5);
    const flick=step(10.55,10.95)-step(10.95,11.35);
    const x=10*Math.sin(tau*cross)*fly;
    const y=20+11*carry-16*scoop+28*fly+fly*(1-hover)*1.4*Math.sin(beat)-2*flick;
    const z=65-29*well+184*cross;
    veil.visible=true;
    veil.scale.setScalar(1);
    veil.rotation.set(0,yaw,0);
    veil.position.set(x+10*Math.sin(yaw)+23*perch,
      y+10-3*perch+18*hop,
      z+10*Math.cos(yaw)-2*perch);
    for(const {s,pivot} of wings){
      pivot.rotation.z=s*(.71*(1-active)+active*(.18+.56*Math.sin(beat-.35)));
    }
    const roll=.35*flick-.52*scoop-2.95*(step(10.95,11.55)-step(12.18,12.95));
    bucket.bone.position.set(x,y,z);
    bucket.bone.rotation.set(roll,yaw,0,"YXZ");
    const fall=Math.max(0,Math.min(1,(t-11.55)/.55));
    const size=step(4.25,4.85)-step(12.1,12.42);
    drop.bone.visible=size>0;
    drop.bone.scale.set(size,size*(1+2*fall*(1-fall)),size);
    drop.bone.position.set(0,-.5+3*step(11.17,11.55),0)
      .applyEuler(bucket.bone.rotation).add(bucket.bone.position);
    drop.bone.position.y-=16*fall*fall;
    return step(12.1,13.55);
  };
}
