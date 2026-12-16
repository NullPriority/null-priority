import {Group} from "three";
import {Sculpt, brass, enamel, gold, ink, shine, tau, type V} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

function ease(t:number){
  const u=Math.max(0,Math.min(1,t));
  return u*u*(3-2*u);
}

/** A torn wax lip feeds a little apiarist's collecting dish. */
export function enrich(set:LivingSet):void{
  const mount=new Group();
  // Seat the dish opposite the west-facing comb at z154. The narrower
  // stem clears the east-facing cluster at z130.
  mount.position.set(28,0,147);
  set.root.add(mount);
  const material=enamel();
  const frame=new Sculpt(mount,material,"small");
  const flat:V=[Math.PI/2,0,0], syrup=shine("#ff931a",.53), glint=shine("#ffeb95",.77);
  // One low plinth grounds both feet, including over a recessed rail.
  frame.loft("#41241b",[[-2,.01,.01,-2,1],[-2,9,22,-2,1],[.45,9,22,-2,1],
    [1,8,21,-2,1],[1,.01,.01,-2,1]],undefined,undefined,20,1);
  frame.loft(ink,[[-1,.01,.01,10],[-1,10,10,10],[.1,11,11,10],[2,11,11,10],
    [3,8,8,10],[3,.01,.01,10]],undefined,undefined,18,1);
  frame.loft(brass,[[2,7,7,10],[4,8,8,10],[8,12,12,10],[9,11,11,10],[5,6,6,10],[5,.01,.01,10]],
    undefined,(u,v)=>.68+.24*v+.1*Math.cos(12*tau*u),36,1);
  frame.bezel(gold,[0,8.4,10],11.6,11.6,.65,flat,24);
  frame.bezel("#ae702c",[0,3.9,10],7.9,7.9,.53,flat,28);
  frame.bezel("#75461b",[0,7.4,10],11.5,11.5,.32,flat,28);
  frame.oval("#ae4c0e",[0,6.9,10],[9.7,1,9.7],undefined,24,6);
  // Fork above the rim, then carry the comb on a solid wax keel.
  // The stem stays behind the foot and the full flare of the bowl.
  frame.sweep("#623319",[[3,-.7,-18,5],[2,11,-17,4],[-3,17,-10,3.2],
    [-7,20,-1,2.6],[-10,22,6,2.1]],1,10,[1,0,0]);
  frame.sweep("#b86924",[[5,-.3,-21,1.3],[4,10,-20,1.1],[-3,16,-12,.9],
    [-6,19,-3,.5],[-9,21,4,.1]],1,7,[1,0,0]);
  frame.oval("#ac561d",[-12.35,22,7.35],[8.4,2.6,9.4],undefined,16,8);
  // Flat-to-flat pitch exceeds sqrt(3)*6. The pouring cell faces +X,
  // keeping the other cups behind the pendant bead in the close view.
  for(const [x,z,h] of [[-7.8,-.6,33],[-16.98,4.7,32],[-16.98,15.3,30],[-7.8,10,29]]){
    frame.loft("#db8736",[[21,.01,.01,z,x],[21,3.8,3.8,z,x],[24,6,6,z,x],
      [h,6,6,z,x],[h+.8,5.4,5.4,z,x],[h,4.8,4.8,z,x],[h-4,4.8,4.8,z,x],
      [h-4,.01,.01,z,x]],undefined,(_,v)=>.46+.63*Math.sin(v*2.5),6,1);
    const empty=h===32;
    frame.oval(empty?"#703011":syrup,[x,h-1,z],[4.87,empty?1:2,4.87],undefined,6,8);
    if(!empty)frame.oval(glint,[x-2,h+.7,z-1],[.68,.43,1.3],undefined,7,4);
  }
  // The overflow rolls over the front rim and clings beneath it.
  frame.sweep(syrup,[[-5.8,29,10,1.8],[-3.4,29.6,10,2],[-.15,28.5,10,2.1],[0,26.7,10,1.4]],1,12);
  frame.oval(syrup,[0,26.9,10],[1.55,1.3,1.6]);
  frame.line(glint,[[-4,30.9,9.1],[-2,31.1,9],[.5,30.2,9.1]],.24,1,6);
  for(const [x,z,r] of [[5,6,.6],[6,7.4,.33],[-4,16,.5]]){
    frame.oval(syrup,[x,7.55,z],[r,r*.64,r]);
  }
  frame.close("apiary");
  const bead=new Sculpt(new Group(),material,"small");
  mount.add(bead.bone);
  bead.loft(syrup,[[-3.4,.01,.01],[-3,1.6,1.6],[-2,2.6,2.6],[-.65,3,3],
    [.7,2.75,2.75],[2,1.85,1.85],[3,1,1],[3.6,.01,.01]],undefined,(_,v)=>.73+.52*v,18,2);
  bead.oval(glint,[2.28,.64,1.17],[.51,1.03,.55],[0,0,-.31]);
  bead.close("nectar");
  // Two mirrored shoulders share a narrow waist up to the pinch point.
  function shoulder(direction:number){
    const strand=new Sculpt(new Group(),material,"small");
    mount.add(strand.bone);
    strand.loft(syrup,[[0,1.42,1.42],[.29,.82,.82],[.71,.44,.44],[.96,.32,.32],[1,.01,.01]],undefined,undefined,10,2);
    strand.close("honey filament");
    return (origin:number,length:number,width:number)=>{
      strand.bone.position.set(0,origin,10);
      strand.bone.scale.set(width,direction*length,width);
      strand.bone.visible=length>.001&&width>.001;
    };
  }
  const upper=shoulder(-1),lower=shoulder(1);
  const ring=new Sculpt(new Group(),material,"small");
  mount.add(ring.bone);
  ring.bezel(glint,[0,0,0],1,1,.105,flat,24);
  ring.close("meniscus");
  const base=set.pose;
  set.ambient=true;
  set.pose=(t,kind,p,story=0,turn)=>{
    base(t,kind,p,story,turn);
    const phase=(story+.95)%4.6;
    const grow=ease(phase/1.96);
    const fall=Math.min(1,Math.max(0,(phase-1.96)/.61));
    const stretch=ease((phase-1.22)/.97)*(1-ease((phase-2.24)/.33));
    const squash=ease((phase-2.57)/.24);
    const absorb=ease((phase-2.64)/.62);
    // First contact at y=7.9. Keep the lower pole on the liquid as the
    // crown collapses and displaced honey spreads radially.
    const y=26.8-7.2*grow-8.3*fall*fall-3.4*squash-.85*absorb;
    const radius=grow*(1-absorb)*(1+.5*squash)/Math.sqrt(1+.4*stretch);
    const height=grow*(1+.4*stretch)*(1-.88*squash)*(1-absorb);
    bead.bone.position.set(0,y,10);
    bead.bone.scale.set(radius,height,radius);
    bead.bone.visible=radius>.001;
    const retract=ease((phase-2.23)/.27);
    const width=grow*(1-.77*ease((phase-1.76)/.5))*(1-retract);
    const top=y+2.65*height;
    const gap=Math.max(0,26.8-top);
    upper(26.8,gap*.56*(1-retract),width);
    lower(top,gap*.46*(1-retract),width);
    const spread=1-(1-Math.max(0,Math.min(1,(phase-2.57)/1.41)))**2;
    const r=8.55*spread;
    ring.bone.position.set(0,6.9+Math.sqrt(1-(r/9.7)**2)-.32*ease((spread-.78)/.22),10);
    ring.bone.scale.set(r,Math.sin(Math.PI*spread)*1.65,r);
    ring.bone.visible=spread>0&&spread<1;
  };
  set.pose(0,"rest",0);
}
