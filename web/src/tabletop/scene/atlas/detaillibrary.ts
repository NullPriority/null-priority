import {Group, Mesh, Vector3} from "three";
import {Sculpt, brass, enamel, gold, ink, metal, shine, tau, type V} from "../characters/sculpt";
import type {LivingSet} from "./livingTypes";

function ease(t:number){
  const q=Math.max(0,Math.min(1,t));
  return q*q*(3-2*q);
}

/** The archive's scribe replenishes the nib while the next folio opens. */
export function enrich(set:LivingSet):void{
  const pen=set.root.getObjectByName("scribe");
  const stage=pen?.parent;
  if(!(stage instanceof Group)||!(pen instanceof Group))return;
  const write=manuscript(stage,pen as Group);
  const stand=new Group();
  stage.add(stand);
  stand.position.set(9,0,68);
  const m=new Sculpt(stand,enamel(),"small");
  const glass=metal("#215959"),flat:V=[Math.PI/2,0,0];
  // Raised bronze tray, blown glass shoulders and an open rolled neck.
  m.loft(ink,[[.1,22,20],[2,23,21],[4,21,19],[4,0,0]],undefined,undefined,24,1);
  m.bezel(brass,[0,4,0],21,19,1.25,flat,24);
  m.loft(glass,[[4,11,11],[6,14,14],[13,15,15],[17,13,13],
    [20,8,8],[24,8,8],[24,6,6],[20,6,6]],undefined,undefined,16,1);
  for(const [y,r] of [[6,14],[18,11.5],[21,8],[24,8]])
    m.bezel(y===24?gold:brass,[0,y,0],r,r,1.1,flat,20);
  m.oval("#100e24",[0,21,0],[6.8,.6,6.8]);
  for(let i=0;i<10;i++){
    const a=i*tau/10,x=Math.cos(a),z=Math.sin(a);
    m.sweep(brass,[[14*x,6,14*z,.8],[15*x,13,15*z,.6],[11*x,18,11*z,.35]],1,6);
    if(i%2===0)m.gem(shine("#efab53",.35),[17*x,5,17*z],[1.4,1.15,1.4]);
  }
  const wake=m.branch("ink meniscus",[0,21.64,0]);
  wake.bezel(shine("#72bfc2",.35),[0,0,0],5,5,.35,flat,20);
  wake.close();
  m.close();
  stand.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});

  const previous=set.pose;
  set.ambient=true;
  set.pose=(time,kind,p,story=0,turn)=>{
    previous(time,kind,p,story,turn);
    const t=story%9;
    const travel=ease((t-.43)/.92)-ease((t-5.32)/1.04);
    const lift=ease(t/.43)-ease((t-1.35)/.31)+ease((t-5)/.32)-ease((t-6.36)/.47);
    const u=ease((t-1.66)/3.33);
    const [x,y,z]=write(u,ease((t-6.42)/2.4));
    pen.position.set(9+(x-9)*travel,20.7+15*lift+(y-20.7)*travel,68+(z-68)*travel);
    pen.rotation.set(.14*Math.sin(u*tau*2),-.25*travel,.22*(1-travel)-.13*travel);
    const ripple=ease((t-6.62)/.95)-ease((t-7.57)/.36);
    wake.bone.scale.setScalar(.04+.98*ripple);
    wake.bone.position.y=21.15+.8*Math.sin(Math.PI*ripple);
  };
  set.pose(0,"rest",0);
}

function manuscript(stage:Group,pen:Group){
  const material=enamel();
  const quill=new Sculpt(pen,material);
  quill.sweep(gold,[[0,0,0,.1],[.4,2,-.6,1],[1,4,-1.5,.65],[3,9,-5,.96],[9,28,-22,.16]]);
  quill.sweep(ink,[[1,4,-1.5,.84],[2,7,-3.4,1],[3,9,-5,.93]]);
  for(const side of [-1,1]){
    for(let i=0;i<18;i++){
      const t=i/18,w=side*(1.3+4*Math.sin(Math.PI*t)**.7)*(i===7?.6:1);
      const x=3+6*t,y=9+19*t,z=-5-17*t;
      quill.sweep(i%4===1?"#61bfaa":"#218783",[
        [x,y,z,.76],[x+w*.66+1,y+2,z-2+w*.23,.85],[x+w+1.5,y+4,z-4+w*.36,.08]
      ],1,6);
    }
  }
  quill.close();
  pen.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});

  const {sin,cos,PI}=Math;
  const arch=(x:number)=>2.1*sin(PI*x/28)+.8*x/28;
  const block=new Sculpt(stage,material);
  for(const s of [-1,1]){
    // The exposed fore-edge and head show alternating signatures.
    for(const end of [-1,0,1]){
      block.grid("#d7ad70",28,24,(u,v)=>{
        const x=end?28*u:28;
        const lip=.22*sin(v*39);
        return new Vector3(s*(x+(end?0:lip)),7+v*(6+arch(x)),end?end*(35+lip):70*u-35);
      },(_,v)=>.72+.27*cos(v*PI*24),false);
    }
  }
  block.close();
  const steps=180;
  const motif=(u:number)=>{
    const a=tau*u,r=6+4*cos(5*a);
    return [14+r*sin(a),-10-r*cos(a)];
  };
  function sheet(moving:boolean){
    const b=block.branch("vellum",[0,moving?13.16:13,0]);
    b.grid("#efd5a1",28,16,(u,v)=>new Vector3(28*u,0,35-70*v),
      (u,v)=>.66+.34*ease(u*5)+.035*sin(87*u+51*v),false);
    for(const s of [-1,1]){
      // The verso carries the same illuminated frame as the next recto.
      const line=(x:number,z:number,w:number,d:number,color:string)=>{
        b.grid(color,Math.ceil(w),1,(u,v)=>new Vector3(x+w*u,s*.055,z+d*v),undefined,false);
      };
      for(const margin of [2,3]){
        const c=margin===2?"#9d3926":"#b78139";
        for(const edge of [-1,1]){
          line(14+edge*(14-margin),-33,.38,66,c);
          line(2,edge*(35-margin),24,.42,c);
        }
      }
      for(let j=0;j<6;j++){
        for(let k=0;k<4;k++)line(5+k*4.65,5+j*4,2.1+1.85*sin(j*5+k*17)**2,.95,j===0?"#a44230":"#5c4030");
      }
      b.grid("#986323",64,1,(u,v)=>new Vector3(14+(10+.5*v)*sin(tau*u),s*.06,-10+(12+.5*v)*cos(tau*u)),undefined,true,false);
    }
    const mesh=b.close().children[0] as Mesh;
    mesh.castShadow=false;
    mesh.frustumCulled=false;
    return mesh.geometry;
  }
  const stroke=block.branch("verdigris ink",[0,13.16,0]);
  stroke.grid("#10565a",1,steps,(u,v)=>{
    const [x,z]=motif(v),[a,b]=motif(v+.0001);
    const w=(u-.5)*1.22/Math.hypot(a-x,b-z);
    return new Vector3(x+w*(b-z),.11,z-w*(a-x));
  },undefined,false);
  const mark=stroke.close().children[0] as Mesh;
  mark.frustumCulled=false;
  const leaf=sheet(true);
  // Bend both the ink and vellum in page coordinates around the sewn spine.
  function bend(g:typeof leaf){
    const position=g.getAttribute("position"),flat=position.clone();
    return (f:number)=>{
      const curl=sin(PI*f);
      for(let i=0;i<position.count;i++){
        const x=flat.getX(i),z=flat.getZ(i);
        const angle=PI*f+curl*(.74*(x/28-.53)+.16*z/35);
        const y=flat.getY(i)+arch(x)*cos(PI*f);
        position.setXYZ(i,x*cos(angle)-y*sin(angle),x*sin(angle)+y*cos(angle),z);
      }
      position.needsUpdate=true;
      g.computeVertexNormals();
    };
  }
  bend(sheet(false))(0);
  bend(sheet(false))(1);
  const paper=bend(leaf),trace=bend(mark.geometry);
  let last=-1;
  return (u:number,f:number):V=>{
    if(f!==last){
      paper(f);
      trace(f);
      last=f;
    }
    mark.geometry.setDrawRange(0,Math.floor(steps*u)*6);
    const [x,z]=motif(u);
    return [x,13.27+arch(x),z];
  };
}
