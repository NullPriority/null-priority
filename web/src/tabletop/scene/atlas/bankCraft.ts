import {Vector3} from "three";
import {metal, sides, tau, type Paint, type Sculpt, type V} from "../characters/sculpt";

const {sin,cos,PI}=Math;
const brass=metal("#af7339"),lip=metal("#efbe78"),oxide=metal("#31726b"),iron=metal("#352c2b");
const flat:V=[PI/2,0,0];

// Fan-shaped brackets growing from one side of a broken shelf. The pale
// gills turn under the lip. A lamp below picks them out from underneath.
export function shelfFungus(m:Sculpt){
  for(const [x,y,z,r,angle] of [[-12,16,35,25,.32],[-26,24,7,17,-.07],[-26,19,-34,22,-.57],
      [-9,12,-52,13,-1.06],[-4,9,63,12,.91]]){
    const sample=(u:number,v:number,underside:boolean)=>{
      const a=(u-.5)*3.64+angle;
      const reach=r*(1+.085*sin(7*a+z)+.028*sin(15*a+x))*v;
      const lift=(underside?-1.2:0)+r*(v*(1.2-v)+.089*v*sin(a*5+y)+.27*v*v*sin(a*1.83));
      return new Vector3(x-reach*cos(a),y+lift,z+reach*sin(a));
    };
    m.grid(["#85548f",.49,.08],19,5,(u,v)=>sample(u,v,false),
      (u,v)=>.58+.32*cos(15*v)+.21*sin(45*u),false);
    m.grid(["#56c5c2",.54,.02,.31],19,4,(u,v)=>sample(u,v,true),
      (u,v)=>.8+.16*sin(19*u)+.2*v,false);
    for(const t of [.71,.98]){
      m.grid(t===.98?["#6fdcd7",.38,.03,.25]:"#c385a4",19,1,
        (u,v)=>sample(u,t-.055*v,false).addScalar(.14),undefined,false);
    }
    m.grid(["#94f7de",.42,.11,.3],19,1,(u,v)=>sample(u,1,v===0),undefined,false);
  }
}

// The covers, visible text blocks, and curved leather spines are different
// surfaces. Each book rests on the previous one at a slightly different turn.
export function bindings(m:Sculpt){
  let h=6;
  for(const [i,cover] of ["#54312b","#245751","#7e3931"].entries()){
    const a=[.11,-.04,.22][i],w=28-i*2,d=36-i*2.2,x=-28-i*5,z=33+i;
    const page=(u:number,y:number,v:number):V=>[x+u*cos(a)-v*sin(a),y,z+v*cos(a)+u*sin(a)];
    for(const [tone,y,b,r] of [[cover,h,1.5,1],["#d1a77a",h+1.5,6,.93],[cover,h+7.5,1.5,1]] as const){
      // A superellipse keeps the page block square with polished corners.
      m.loft(tone,[[0,.1,.1],[0,r*.97,r*.97],[b*.2,r,r],[b*.82,r,r],[b,r*.98,r*.98],[b,.01,.01]],
        (p,t)=>{
          const eased=(v:number)=>Math.sign(v)*Math.pow(Math.abs(v),.31);
          p.set(...page(w*eased(sin(t))*Math.hypot(p.x,p.z),y+p.y,d*eased(cos(t))*Math.hypot(p.x,p.z)));
        },undefined,20,1);
    }
    m.sweep(cover,[[...page(-w,h+4,-d),4.9,3.6],[...page(-w,h+4,d),4.9,3.6]],1,8,[0,1,0],1);
    for(const offset of [-.83,-.7,.68,.83]){
      m.sweep(brass,[[...page(-w,h+4,d*offset),5.44,4],[...page(-w,h+4,d*offset+1.7),5.44,4]],1,8,[0,1,0],1);
    }
    h+=9;
    if(i===2){
      const frame=[page(-w+4,h+.35,-d+4),page(w-4,h+.35,-d+4),page(w-4,h+.35,d-4),page(-w+4,h+.35,d-4)];
      m.line(brass,[...frame,frame[0]],.77,1,5,1);
      m.bezel(lip,page(0,h+.65,0),9,11,.95,flat,14);
      m.oval(oxide,page(0,h+.93,0),[5.5,1,7.5],[0,0,0],8,5);
    }
  }
}

export function clockBed(m:Sculpt){
  m.loft(iron,[[3,43,51],[9,42,49],[14,36,41],[17,35,37],[18,.5,.5]],undefined,undefined,12,1);
  for(const r of [32,36])m.bezel(brass,[0,16,0],r,r,1.4,flat,24);
  m.loft(oxide,[[16,10,10],[20,9,9],[30,7,7],[35,5,5]],undefined,undefined,12,1);
  for(const s of sides){
    m.line(iron,[[s*34,9,32],[s*32,31,21],[s*14,35,7],[0,35,0]],3.2,1,7,2);
    m.line(lip,[[s*35,11,32],[s*32,34,21],[s*14,38,7],[0,38,0]],.82,1,5,2);
    m.oval(brass,[s*31,32,20],[4,5,4],[0,0,0],9,4);
  }
  m.oval(["#ffbf5b",.22,.3,.62],[0,37,0],[6,5,6]);
}

export function basin(m:Sculpt){
  m.loft(["#9eaca0",.43,.11],[[3,35,35],[10,42,42],[14,45,45],[17,45,45],[17,39,39],[9,36,36],[9,0,0]],
    undefined,undefined,28,1);
  for(const r of [39,45])m.bezel(brass,[0,17,0],r,r,1.4,flat,29);
  m.loft(["#217681",.19,.25],[[13,14,14],[14,39,39]],undefined,undefined,24,1);
  m.loft(oxide,[[12,17,17],[19,13,13],[22,9,9],[36,7,7],[37,17,17],[42,19,19],[42,2,2]],undefined,undefined,18,1);
  for(const [y,r] of [[19,11],[35,10],[42,18]])m.bezel(lip,[0,y,0],r,r,1.7,flat,19);
}
export function spillingWater(m:Sculpt){
  const cascade:Paint=["#63d6d2",.13,.27,.17];
  for(let i=0;i<7;i++){
    const angle=i*tau/7;
    const arc=(r:number,h:number):V=>[cos(angle)*r,h,sin(angle)*r];
    m.sweep(cascade,[[...arc(11,0),2.2],[...arc(19,3),2.6],[...arc(24,1),2.2],
      [...arc(29,-10),1.96],[...arc(31,-31),2.6]],1,6,[0,1,0],3);
    m.oval(["#caf2e5",.2,.04,.26],arc(31,-28),[5,1.7,5],[0,0,0],7,4);
    m.line(["#9ffff4",.32,.15,.39],[arc(16,3),arc(22,3),arc(28,-7),arc(31,-25)],.62,1,5,3);
  }
  m.oval(cascade,[0,1,0],[16,3,16]);
  for(let i=0;i<4;i++){
    const a=i*2.4;
    m.sweep(cascade,[[cos(a)*5,2,sin(a)*5,5],[cos(a)*2,11,sin(a)*2,2.3],
      [cos(a)*6,17+i,sin(a)*6,1.4],[cos(a)*9,13,sin(a)*9,.32]],1,6,[1,0,0],3);
  }
}

export function amberCells(m:Sculpt){
  for(const [x,y,z,r] of [[-32,14,28,17],[-32,19,-29,16],[-18,10,-51,14],[3,12,40,18],[-50,8,-11,11]]){
    m.loft(brass,[[-5,r,r,z,x],[y-1,r,r,z,x],[y,r-.5,r-.5,z,x],[y,r-3,r-3,z,x],[5,r-4,r-4,z,x]],undefined,undefined,6,1);
    m.loft(["#ed922c",.33,.19,.14],[[y-2,r-3,r-3,z,x],[y-1.4,.1,.1,z,x]],undefined,undefined,6,1);
    m.oval(["#ffde81",.38,.14,.31],[x+5,y-1,z+4],[1,.4,1]);
  }
}


// Bamboo leans with the current. Each stalk has a reinforced node below
// the junction of alternating blade clusters.
export function bamboo(m:Sculpt){
  for(const [x,z,slant] of [[-18,-5,-.23],[5,6,.18],[21,4,.29]]){
    const cane=(u:number):V=>[x+slant*u,-27+.31*u,z-.88*u];
    m.line("#3f795d",[cane(0),cane(74)],3.5,1,8,2);
    for(const n of [14,37,65]){
      m.line("#afbc70",[cane(n-1),cane(n+1)],4.25,1,8,1);
      const [cx,cy,cz]=cane(n);
      for(const side of sides){
        m.grid(side===1?"#739740":"#2a7459",4,6,(u,v)=>{
          const span=sin(v*PI)*6*(u-.5);
          return new Vector3(cx+side*v*(17+n*.19),cy+10*sin(PI*v)-Math.abs(span),cz-15*v+2*span);
        },(u,v)=>.57+v*.52+.13*cos(tau*u),false);
      }
    }
  }
}

// The glazed breakers carry the lamp from a carved wave on the stone bank.
// Offset ridges, lacquered cut edges and a rolling tip catch the same side
// light as the metal collar. They stay grounded when the lamp swings.
export function glazedWake(m:Sculpt){
  for(let i=0;i<3;i++){
    const start=-48+i*22,size=.96-i*.14;
    const point=(u:number,v:number):V=>{
      const a=v*3.68-.8, curl=21+18*(1-v);
      const edge=sin(PI*u)**.61;
      const z=25+start+(-63+u*103)*size;
      const x=-9+size*(15*cos(a)-26*sin(u*4.7+i)+v*19);
      const h=4+edge*size*(16+curl*sin(a)+8*v);
      return [x,h,z];
    };
    m.grid(i===0?"#25647d":"#377d83",20,13,(u,v)=>new Vector3(...point(u,v)),
      (u,v)=>.63+.26*v+.12*cos(u*48+v*5),false);
    for(const v of [0,.58,.91,1]){
      const rim=Array.from({length:16},(_,k)=>point(k/15,v));
      m.line(v===.91?lip:v===1?["#c6e3ce",.31,.12,.085]:oxide,rim,v===1?1.9:.88,1,5,1);
    }
    for(const u of [0,1]){
      const end=Array.from({length:10},(_,k)=>point(u,k/9));
      m.line(brass,end,1,1,5,1);
    }
  }
}
