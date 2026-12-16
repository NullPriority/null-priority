import {Vector3} from "three";
import {gold, ink, shine, sides, type Sculpt, type V} from "../characters/sculpt";

const {sin,cos,PI,abs}=Math;

// The leading edge and tips are points on the same curved membrane. A
// dark rim, branching veins and scales are attached in membrane coordinates.
export function membrane(m:Sculpt,s:number,bee:boolean){
  for(const j of sides){
    const front=j>0;
    const span=bee?front?20:14:front?24:19;
    function wing(u:number,v:number,lift=0):V{
      const a=PI*(.03+.94*u);
      const width=(bee?5:8)*sin(a)**.69;
      const notch=bee?0:sin(u*PI*7)**2*.9*u;
      const w=width*v;
      return [s*(span*u-notch),1+3*sin(a)+u*u*2-.16*abs(w)+lift,
        j*((front?12:10)*u+w)-1.2];
    }
    m.grid(bee?"#d9c287":"#471932",10,6,(u,v)=>new Vector3(...wing(u,v*2-1)),(u,v)=>.54+.54*u+.32*sin(PI*v),false);
    for(let i=0;i<6;i++){
      const from=i*.12;
      const end=from+.34;
      if(!bee)m.grid(i===4?"#fbd898":i%2?"#b43a6a":"#f6858b",4,4,(u,v)=>
        new Vector3(...wing(from+.13+u*.18+.039*(2*v-1)*sin(PI*u),-.07+.96*u,.19)),
        (u,v)=>.56+.5*sin(PI*v)+.36*u,false);
      m.line(bee?"#a37943":"#d29a66",[wing(from,0,.18),wing(from+.17,.19,.18),wing(end,.97,.17)],.18,1,4,1);
    }
    m.line(gold,Array.from({length:10},(_,i)=>wing(i/9,-.96,.06)),.27,1,4,1);
    if(!bee){
      const eye=wing(.69,-.48,.23);
      m.oval("#efbf72",eye,[2.7,.27,2.4],undefined,9,4);
      m.oval(ink,[eye[0],eye[1]+.2,eye[2]],[2,.28,1.7],undefined,8,4);
      m.oval(shine("#ff9cb7"),[eye[0],eye[1]+.5,eye[2]],[1,.28,.84],undefined,7,4);
    }
  }
}

export function flightFeathers(m:Sculpt,s:number,owl:boolean){
  const mantle=owl?"#80533a":"#e1ddd4";
  m.sweep(mantle,[[0,0,0,3.7,2.3],[5,1,0,6,2.2],[12,2,-2,4,1.54],[19,2,-4,.2]],s,8,[0,1,0]);
  // Primaries fan from the wrist. Short overlapping coverts hide their roots.
  for(let j=0;j<11;j++){
    const x=4.5+j*1.85,z=-15+.11*j*j;
    const a=3+j*1.21,b=-2+.45*j;
    m.sweep(owl?j%2?"#623e2c":"#49302b":j>4?"#272637":"#d5c7b6",
      [[a,1,b,1,.67],[(a+x)*.5,1.7,z*.39,2.2,.74],[x,1,z,1.6,.51],[x+1.6,0,z-2,.05]],s,6,[0,1,0]);
    m.line(owl?"#c2965c":j>4?"#938d92":"#fdf1d0",[[a,2,b],[(a+x)*.5,2.7,z*.39],[x,1.5,z]],.23,s,4,1);
    if(j<9)m.sweep(owl?j%2?"#bc8859":"#92603b":"#f6eedc",
      [[a,2,b,.1],[a+1,3,b-4,1.7,.7],[a+2,2,b-8,.08]],s,5,[0,1,0]);
  }
}

export function owlFace(head:Sculpt){
  head.loft("#815639",[[-5,2,2],[-2,8,6],[2,10,7],[6,9,6],[8,5,4],[8.6,.15,.15]],undefined,
    (u,v)=>.64+.28*v+.15*sin(55*u+v*2),16,2);
  for(const s of sides){
    for(let j=0;j<3;j++){
      head.sweep(j===1?"#94633f":"#513329",[[4+j,5,0,2],[6+j,8,-1,1.5],[7+j,10+j*.82,-3,.08]],s,5);
    }
    // Hollow ochre facial disk with a raised feather ruff and inset iris.
    head.grid("#d4a66b",18,5,(u,v)=>{
      const a=u*2*PI,r=.06+.94*v;
      return new Vector3(s*(4.2+r*4.8*cos(a)),3+r*5.2*sin(a),6.7+.93*sin(v*PI)-.9*v*v-.99*r*cos(a));
    },(u,v)=>.35+v*.78+.2*cos(16*PI*u),true);
    head.oval(ink,[s*3.9,3.4,7.15],[2.67,2.6,1.49],undefined,12,6);
    head.oval("#df9326",[s*3.9,3.58,8.09],[2,2,.92],undefined,11,6);
    head.oval(ink,[s*3.84,3.76,8.57],[1.29,1.5,.7],undefined,10,5);
    head.oval("#fff8d5",[s*3.53,4.49,9.2],[.4,.46,.29],undefined,6,4);
    head.sweep("#f8db9f",[[.52,4.6,7,1],[3,6.3,7.6,1.16],[7,7.3,5.6,.74],[10,8,1,.04]],s,6);
    for(let j=0;j<4;j++)head.sweep(j%2?"#a27048":"#d2a16c",
      [[6+j*.62,3,6-j*.5,1.5],[7+j*.46,0,6-j*.55,1],[4+j*.72,-3,5,.1]],s,5);
  }
  head.sweep("#ce913c",[[0,3.8,7,1.56],[0,2,9.6,1.44],[0,.2,10,.88],[0,-1,9,.04]],1,6);
}
