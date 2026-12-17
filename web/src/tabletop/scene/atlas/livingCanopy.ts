import {discharge} from "./discharge";
import {flightFeathers, membrane, owlFace} from "./canopyAnatomy";
import {canopySeasons} from "./canopySeasons";
import {bankEmbers} from "./bankEmbers";
import {Group, InstancedMesh, Mesh, Object3D, Vector3} from "three";
import {Sculpt, enamel, gold, ink, shine, sides, tau, type Paint, type V} from "../characters/sculpt";
import type {World} from "../worlds";
import type {LivingSet} from "./livingTypes";

const {PI,sin,cos,abs,max,min} = Math;
const wave = (p:number) => sin(PI*min(1,max(0,p)))**2;
const ivory = "#fff2c4";
const styles = {
  grove: ["#403124","#6a9738","#bed75c","#f7ff8c"],
  maple: ["#4f2920","#bc341c","#ff942d","#ffe08f"],
  sakura:["#382633","#df6784","#ffced7","#fff1dc"],
  fen:   ["#233942","#568470","#9062b4","#81ffdf"],
  hive:  ["#493018","#b68122","#ffba36","#ffec87"],
  rose:  ["#423340","#376849","#c9376c","#ffafd3"],
  dune:  ["#984b31","#4a9892","#9bd1ac","#fff389"],
} as const;
type Climate = keyof typeof styles;

// A folded blade grows away from its stem, lifting at the tip. Its two
// faces catch different sides of the key light, even in a top-down view.
function blade(m:Sculpt, pigment:Paint, [x,y,z]:V, a:number, length:number, width:number, rise:number) {
  m.grid(pigment,2,5,(u,v)=>{
    const w = (2*u-1)*width*sin(PI*v)**.68;
    const r = length*v;
    return new Vector3(x+r*cos(a)-w*sin(a),y+rise*v+2.7*sin(v*PI)-abs(w)*.42,z+r*sin(a)+w*cos(a));
  },(u,v)=>(.34+.89*v)*(.76+.43*u),false);
}

// Build the entire bank in a single indexed mesh. The twisting stem or
// sandstone seam determines both the plant sockets and the path of fire.
function garden(m:Sculpt, world:Climate) {
  const [bark,leaf,bright,light] = styles[world];
  const sites:V[] = [];
  const comb:{x:number,z:number,cluster:number}[] = [];
  const spine=(z:number):V=>[12*sin(z*.041)+4*cos(z*.087),4+2*cos(z*.053),z];
  for (const s of sides) {
    // Keep upright growth beyond the full span of a landing visitor.
    const pts=Array.from({length:31},(_,i)=>{
      const z=10+i*9.85+2.9*sin(i*1.63+s)+(i?30*(1-i/30)**3:0);
      return spine(s*z);
    });
    // Both root ends taper into the perch and soil so the camera never
    // sees an open tube or an exposed end cutting through the landing.
    const roots:V[]=[[0,1,0],[s*4,2,s*13],spine(s*30),...pts.slice(1),[pts[30][0],0,s*316]];
    m.sweep(bark,roots.map(([x,y,z],i)=>[x,y,z,i&&i<32?7.8-.19*i:.14,i&&i<32?5.8-.14*i:.14]),1,8,[0,1,0],2);
    if(world!=="dune") {
      for (const shift of [0,PI]) {
        m.sweep(world==="rose"?leaf:"#765339",roots.map(([x,y,z],i)=>{
          const r=i&&i<32?7.4-.17*i:.2;
          return [x+r*cos(i*.97+shift),y+r*.8*sin(i*.97+shift),z,r*.36];
        }),1,5,[0,1,0],2);
      }
    }
    for(let i=0;i<10;i++){
      const k=i*3+(s>0?1:0), [x,y,z]=pts[k+1];
      const sign=(i%2?1:-1)*s, v=.5+.5*sin(i*7.97+s*3);
      const tip:V=[x*.58+sign*(6+v*4),y+5+v*5,z+s*4];
      // Separate the first two sockets on the short bend of the north root.
      if(world==="hive" && s<0 && i===0)tip[0]+=5;
      const [a,b,c]=tip;
      if(world==="hive"){
        // End each twig inside the solid wax below the hollow chamber.
        sites.push([a,20+v*3,c]);
        m.sweep(bark,[[x,y,z,4],[x+sign*7,y+2,z-s*5,2.8],[a,13,c,1.5]],1,6,[0,1,0],2);
        // Pointy hexagons meet across flats. Neighboring clusters follow
        // different axes, so reserve their full circumcircles at the seams.
        for(let j=6;j>=0;j--){
          if(j!==6 && sin(i*51+j*32)<-.57)continue;
          const t=j*PI/3,r=j===6?0:9.6,h=20+v*3+1.3*sin(j*3.9);
          const q=a+r*cos(t),f=c+r*sin(t);
          if(comb.some(cell=>cell.cluster!==c && Math.hypot(cell.x-q,cell.z-f)<11.2))continue;
          // Leave room for the collecting dish, its stem and the overhang.
          if(f>124 && f<177 && q>2 && r)continue;
          comb.push({x:q,z:f,cluster:c});
          if(r)m.sweep("#a85a1f",[[a,13,c,2],[q,13,f,2]],1,6,[0,1,0],1);
          m.loft("#cb7826",[[11,.01,.01,f,q],[11,4,4,f,q],[13,5.5,5.5,f,q],
            [h,5.5,5.5,f,q],[h+.8,4.9,4.9,f,q],[h,4,4,f,q],[h-3,4,4,f,q],
            [h-3,.01,.01,f,q]],undefined,undefined,6,1);
          m.oval(j%3?shine(bright,.43):"#713011",[q,h-1.55,f],[4.08,j%3?2.25:.72,4.08],undefined,6,6);
        }
        continue;
      }
      sites.push(tip);
      m.sweep(bark,[[x,y,z,4],[x+sign*7,y+2,z-s*5,2.8],[a,b,c,1.5]],1,6,[0,1,0],2);
      if(world==="grove"){
        // Paired pinnae along curling hart's tongue ferns.
        for(const side of (v<.32?[sign]:sides)){
          const start:V=[x,y+3,z];
          const at=(u:number):V=>[x+(side*(17+v*9)-x)*u,y+3+12*sin(u*2.7),z+s*u*(16+v*7)];
          m.line(leaf,[start,at(.32),at(.7),at(1)],.96,1,5);
          for(let j=1;j<=7;j++) for(const direction of sides){
            blade(m,j%3?leaf:bright,at(j/8),side*direction*.97+s*.9,12-j*.89,2.4-j*.13,4);
          }
        }
        m.oval(shine(light),tip,[2,3,2],undefined,6,4);
      }else if(world==="fen"){
        // Convex caps, darker ribs under the lip and luminous spores.
        for(let j=0;j<(v<.35?1:3);j++){
          const r=j===0?8+v*5:4+2*v, q=j===0?a:x-j*sign*6;
          const h=b+r*.6-(j?4:0), f=c+j*5*s;
          m.sweep("#a393af",[[x,y,z,2.8],[q-2,h-6,f,1.6],[q,h,f,2.8]],1,6);
          m.loft(j===1?leaf:bright,[[h-3,.2,.2,f,q],[h,r,r,f,q],[h+3,r*.8,r*.8,f,q],[h+r*.71,.15,.15,f,q]],
            undefined,(u,t)=>(.56+.42*t)*(.8+.2*sin(u*tau*9)),12,2);
          m.bezel(shine(light,.55),[q,h,f],r,r,.66,[PI/2,0,0],12);
          for(let n=0;n<3;n++)m.oval(shine(light),[q+r*.43*cos(n*2),h+r*.55,f+r*.43*sin(n*2)],[1,1,1],undefined,5,3);
        }
      }else if(world==="dune"){
        // Wind-cut red sandstone shelves with agave growing in the cracks.
        for(let j=0;j<3;j++)m.oval(j===1?"#d08749":bark,[x,2+j*3,z],[19-j*3,4,17-j*2],[.13,v,-.11],7,4);
        for(let j=0;j<14;j++)blade(m,j<8?leaf:bright,[x,10,z],j*2.4,18-j*.86,3.4,3+j*1.42);
        m.oval(shine(light),[x,26,z],[2.4,3.8,2.4],undefined,6,5);
      }else if(world==="maple"){
        for(let j=0;j<2+v*2;j++){
          const angle=j*1.58+v*3, origin:V=[a*.86+7*cos(angle),b+j,c+8*sin(angle)];
          m.line(bark,[tip,origin],1,1,4);
          for(let n=-2;n<=2;n++)blade(m,j%2?leaf:bright,origin,angle+n*.56,12-abs(n)*2,3.6,5-abs(n)*2);
        }
      }else {
        const rose=world==="rose";
        for(let j=0;j<6;j++)blade(m,rose?leaf:"#78935c",tip,j*1.91,14,4,4);
        for(let j=0;j<(rose?1:2+v*2);j++){
          const q=a+9*cos(j*2+v), f=c+9*sin(j*2+v);
          const start:V=[q,b+2,f];
          m.line(bark,[tip,start],1.5,1,4);
          for(let n=0;n<(rose?15:5);n++){
            const t=n*2.399+v*4;
            blade(m,rose?n>8?shine(light,.3):bright:n%3?bright:leaf,start,t,rose?10+v*2-.58*n:6+v*2,rose?6:3.1,rose?5+n*.6:5);
          }
          m.oval(shine(light),[q,b+(rose?14:6),f],[2.6,2.8,2.6],undefined,6,4);
        }
      }
    }
  }
  return sites;
}

// The centre socket is occupied even at rest. Every limb turns about its
// attachment point. A visitor winds up, travels, then settles back on it.
function resident(bank:Sculpt,world:Climate){
  const [,leaf,bright,light]=styles[world];
  const body=bank.branch("resident",[0,14,0]);
  const head=body.branch("head",[0,3,7]);
  const limbs=sides.map(s=>body.branch("hinge",[s*(world==="rose"?1.9:3),.46,0]));
  const feathers:Mesh[]=[];
  const tail=body.branch("tail",[0,0,-7]);
  const owl=world==="grove", crane=world==="sakura", insect=world==="hive"||world==="rose";
  const frog=world==="fen", squirrel=world==="maple", scorpion=world==="dune";
  const coat=scorpion?"#5b413c":frog?"#70b942":owl?"#945f3f":crane?"#efeee4":squirrel?"#bd511d":"#3d2631";
  const spot=shine(light,.52);
  bank.oval(styles[world][0],[0,3,0],[19,6,26],[0,.18,0],12,6);
  for(let i=0;i<10;i++)blade(bank,leaf,[0,5,0],i*tau/10,18+6*sin(i*2.4),4+sin(i),3);
  for(const side of sides){
    for(let j=0;j<3;j++)blade(bank,leaf,[side*10,5,side*(21+j*5)],side*1.6+j*.77,11,4,5+j);
  }
  // Broad wet stone gives the frog and the scorpion a solid landing
  // surface. The other species perch on the curled stem.
  if(frog||scorpion){
    bank.oval(frog?"#31554c":"#b46940",[0,5,2],[22,4,25],undefined,13,5);
    for(const s of sides)bank.oval(frog?"#53735a":"#d68757",[s*12,7,10],[7,2.6,10],[0,.25*s,0],9,5);
  }
  if(crane){
    body.sweep(coat,[[0,2,-17,.1],[0,1,-8,5,3.8],[0,0,1,6,6],[0,1,7,4.5,4],[0,2,10,.3]],1,12,[0,1,0]);
    head.bone.position.set(0,0,7);
    head.sweep(coat,[[0,0,-1,4],[0,5,4,3],[0,12,1,2],[0,17,4,3]],1,8);
    head.oval(coat,[0,17,6],[3.9,4,5]);
    head.oval("#af2c2e",[0,20,6],[3,2,3]);
    head.sweep("#d38f4c",[[0,17,9,2],[0,16,22,.1]],1,6,[0,1,0]);
    for(const s of sides){
      head.sweep(ink,[[1.5,9,2,.22],[1.7,14,3,1],[3,16,5,1.3],[3.4,17,8,.5]],s,5,[0,1,0]);
      head.oval(ink,[s*3.3,17,7],[1,1,1]);
      body.line("#472931",[[2,0,0],[3,-5,-2],[3,-8,1],[3,-8,6]],.86,s);
    }
  }else if(scorpion){
    head.bone.position.set(0,1,8);
    for(let j=0;j<6;j++)body.oval(j%2?coat:"#754a37",[0,0,7-3*j],[7-j*.35,4,3],undefined,9,5);
    for(let j=0;j<7;j++){
      const a=j*.48;
      tail.oval(j%2?coat:"#995a36",[0,9-9*cos(a),-10*sin(a)],[3.2-j*.17,3.4,3.4],undefined,8,5);
    }
    tail.sweep(gold,[[0,18,-2,3],[0,18,4,2],[0,14,9,.15]],1,7);
    for(const s of sides){
      head.oval(spot,[s*2,2,1],[1.1,1.1,1.1]);
      for(let i=0;i<4;i++)body.sweep(coat,[[4,0,i*3-6,1.5],[10,3,i*5-10,1.13],[16,-4,i*6-15,.69],[18,-6,i*7-16,.16]],s,5,[0,1,0],1);
    }
  }else if(insect){
    const bee=world==="hive";
    body.sweep(ink,[[0,0,-17,.12],[0,0,-11,bee?5:1.6,3],[0,0,-4,bee?6:2.4,4],[0,0,1,3.6,3.5],[0,1,5,3,3]],1,10,[0,1,0]);
    body.oval("#332236",[0,1,.62],[3.89,3.9,4.4]);
    if(world==="hive")for(let i=0;i<3;i++)body.oval(bright,[0,0,-2-i*4.8],[6.19-i*.45,4.3-i*.43,1.6]);
    head.oval(coat,[0,-2,0],[bee?4:3,3.6,3.8]);
    for(const s of sides){
      head.oval(ink,[s*(bee?3.3:2.5),-1,2],[1.6,1.87,1.55]);
      head.sweep(gold,[[1,0,1,.5],[3,3,6,.39],[8,6,11,.22]],s,5,[0,1,0]);
      head.oval(gold,[8*s,6,11],[.65,.62,.91],undefined,6,4);
      for(let j=0;j<3;j++)body.sweep(ink,[[2,0,3-j*4,.83],[7,-2,6-j*6,.68],[9,-6,8-j*7,.46],[10,-7,10-j*7,.14]],s,5,[0,1,0],1);
    }
  }else{
    body.sweep(coat,[[0,0,-16,.12],[0,1,-9,7,5],[0,1,-3,8,6],[0,1,4,6.7,5.8],[0,2,8,3,3]],1,13,[0,1,0]);
    body.oval(frog?"#d6e674":ivory,[0,-2,4],[5.6,4,5.3]);
    if(owl)for(const side of sides){
      for(let j=0;j<5;j++){
        body.sweep(j%2?"#e4c097":"#b68253",[[1+j,3,6-j*.7,1.8],[2+j,0,9-j*.58,1.55],[2+j,-2.5,9-j*.68,.06]],side,5);
      }
    }
    if(frog)for(const side of sides){
      body.sweep("#23563b",[[5,3,-10,1],[6,4,-4,1.3],[6,4,3,.69]],side,5,[0,1,0]);
      for(let j=0;j<6;j++)body.oval("#427a34",[side*(2+sin(j*5)),6,-7+j*1.77],[1,.62,.81],undefined,5,3);
    }
    head.bone.position.set(0,frog?1:6,6);
    if(owl)owlFace(head);
    else if(frog)head.sweep(coat,[[0,0,-5,5,3],[0,1,0,9,4.5],[0,1,5,8,3.8],[0,0,9,4,1.6],[0,0,10,.1]],1,13,[0,1,0]);
    else head.sweep(coat,[[0,0,-5,3,4],[0,1,-1,7,6],[0,1,5,6,5],[0,0,8,3,2.5],[0,1,10,.1]],1,12,[0,1,0]);
    if(squirrel){
      tail.sweep(coat,[[0,0,0,3],[4,3,-9,6],[7,12,-14,8],[5,18,-9,7],[0,17,-5,2]],1,10);
      tail.sweep("#ffaf51",[[1,1,-2,1],[6,4,-13,3],[7,12,-19,4],[4,19,-13,3],[0,19,-5,.2]],1,8);
      for(let j=0;j<7;j++)tail.sweep(j%2?"#d87627":"#a33e18",[[3+j,3,-8,1.5],[j+4,10,-15,1.55],[j+3,16,-11,2],[j-1,19,-5,.1]],1,6);
      head.oval(ivory,[0,-.6,7],[3.28,1.96,3]);
      head.oval(ink,[0,1,10],[1.34,1,1]);
      limbs[0].oval("#cca257",[3,-.46,17],[4,4,5]);
      limbs[0].oval("#54351b",[3,.54,20],[4.4,4,2]);
    }
    for(const s of sides){
      if(owl){
        for(let j=0;j<3;j++)body.sweep("#b88148",[[4+j,0,3,1],[4+j,-5,5,.87],[4+j,-6,9,.64],[4+j,-7,10,.13]],s,5);
        continue;
      }
      if(!frog)head.sweep(coat,[[4,3,0,2.5],[5,7,-1,1.9],[6,11,-3,.18]],s,7);
      const x=s*(frog?6.2:4.42), y=frog?4:3;
      head.oval(frog?"#e4b535":"#ebcd97",[x,y,5.4],[2.32,1.84,1.8]);
      head.oval(ink,[x,y+.39,6.04],[1.74,frog?.92:1.52,1.32]);
      head.oval(ivory,[x-.45,y+1.02,7.1],[.37,.37,.34],undefined,6,4);
      if(frog){
        body.sweep(coat,[[5,0,5,2.4],[11,0,7,1.64],[10,-5,12,.93]],s,6,[0,1,0]);
        for(let j=0;j<3;j++){
          const toe=8.5+1.8*j;
          body.sweep("#c49c37",[[10,-5,12,.7],[toe,-5.7,15,.54]],s,5,[0,1,0],1);
          body.oval("#fdb352",[s*toe,-5.7,15],[.81,.62,.93],undefined,6,4);
        }
      }else body.oval("#be7539",[s*5,-6,4],[3,1.8,5]);
    }
  }
  for(const [i,m] of limbs.entries()){
    const s=sides[i];
    if(owl||crane){
      flightFeathers(m,s,owl);
    }else if(scorpion){
      m.sweep(coat,[[0,0,0,1.8],[10,3,3,2.4],[13,1,10,1.6],[15,1,14,4.1,2.6],[16,1,20,2.3,1.5],[12,1,26,.08]],s,8,[0,1,0]);
      m.sweep("#ce8543",[[14,1,14,2.6],[9,1,18,1.7],[10,1,24,.1]],s,7,[0,1,0]);
    }else if(insect){
      membrane(m,s,world==="hive");
    }else if(frog){
      m.sweep(coat,[[2,0,-7,1.9],[6,1,-5,4.6],[9,1,0,3.6],[10,1,2,2]],s,8,[0,1,0]);
      m.sweep("#a3c657",[[10,1,2,2],[5,-4,-12,1.45],[9,-6,-15,.45]],s,7,[0,1,0]);
    }else {
      m.sweep(coat,[[0,0,3,2.75],[4,-1,9,2.16],[.5,0,16,1.48]],s,7,[0,1,0]);
      for(let k=0;k<3;k++)m.line("#eb9b4c",[[1,k-.81,15],[.3,k-.54,18]],.48,s,4,1);
    }
    const surface=m.close().children[0] as Mesh;
    if(owl||crane||insect){
      // Wind bends the primaries behind the wrist. The leading edge
      // responds earlier than the tips and the trailing membrane.
      const g=surface.geometry;
      const rest=g.getAttribute("position"),flex=rest.clone();
      for(let j=0;j<rest.count;j++){
        const bend=(abs(rest.getX(j))/25)**2;
        flex.setY(j,rest.getY(j)+bend*(3.3-rest.getZ(j)*.15));
        flex.setZ(j,rest.getZ(j)-bend*1.8);
      }
      g.morphAttributes.position=[flex];
      surface.updateMorphTargets();
      feathers.push(surface);
    }
  }
  body.close(); head.close(); tail.close();
  return (t:number,p:number,alarm:boolean,visitor:boolean,turn:number)=>{
    const glance=turn%2?1:-1;
    const gather=wave(p/.23), reach=wave((p-.1)/.76), settle=wave((p-.76)/.24);
    // A frog takes a short ballistic hop, then absorbs the landing.
    const flight=min(1,max(0,(p-.16)/(visitor?.19:.31)));
    const air=frog?4*flight*(1-flight):(insect||crane)?reach:0;
    const ease=min(1,(1-p)*6);
    const brake=ease*ease*(3-2*ease);
    const bob=sin(3*t)*(insect?.54:.16)*brake;
    body.bone.position.set(2*air*sin(t*2),(insect?16:15)+bob+air*(frog?14:crane?3:5)-1.12*gather-.65*settle,air*(frog?6:18)*sin(p*tau)-gather*1.3);
    body.bone.rotation.set(.12*gather-.16*reach,.14*sin(t)*brake+reach*(insect?1.3:frog?.12:.36)*glance*sin(3*t),.08*sin(1.8*t)*reach);
    head.bone.rotation.set((owl?-.31:0)+.05*(1+brake*(cos(3*t)-1))+.33*gather-.36*reach,.24*sin(t*1.2)*brake+glance*.47*reach*sin(2*t),.12*sin(t)*reach);
    tail.bone.rotation.set(scorpion?reach*.86:.16*sin(2*t)*brake,.28*sin(2*t)*brake+.38*reach*sin(5*t),.3*reach);
    limbs.forEach((m,i)=>{
      const s=sides[i];
      if(owl||crane||insect){
        const beatPhase=t*(insect?world==="hive"?25:10:7)+.11*s;
        const beat=sin(beatPhase);
        feathers[i].morphTargetInfluences![0]=reach*(.46-.46*cos(beatPhase));
        m.bone.rotation.set(.11*reach,s*(owl||crane?.83*(1-reach):.08),s*(.18+.12*sin(t*2)*brake+reach*(.31+.41*beat)));
      }else if(frog)m.bone.rotation.set(-.42*air,s*(air*.59-.14*gather),0);
      else if(squirrel){
        // Both paws follow the same lift as the nut.
        const lift=.12*reach*(.7+.3*sin(6*t));
        m.bone.rotation.set(-lift,0,0);
      }
      else m.bone.rotation.set(-.28*reach,s*(.27*sin(4*t)*reach+.13*gather),s*.1*settle);
    });
    if(alarm)head.bone.rotation.x+=.27*reach;
    else if(turn%3===1)head.bone.rotation.z+=.27*glance*reach;
    else if(turn%3===2)head.bone.rotation.x+=.18*reach*sin(t*6);
  };
}

export function livingCanopy(world:World):LivingSet {
  const climate=world as Climate;
  const root=new Group();
  root.name=world+" conservatory";
  const material=enamel();
  const m=new Sculpt(root,material,"small");
  const sites=garden(m,climate);
  const animate=resident(m,climate);
  m.close("rootstock");
  // A wet highlight returns after the embers die, while the old lamps and
  // the creature's eyes dim together during a sweeper.
  const season={value:0},warmth={value:0}, eclipse={value:0}, wind={value:0};
  const finish=material.onBeforeCompile;
  material.onBeforeCompile=(shader,renderer)=>{
    finish.call(material,shader,renderer);
    Object.assign(shader.uniforms,{warmth,eclipse,wind,season});
    shader.vertexShader="uniform float wind; varying float bankZ;\n"+shader.vertexShader.replace(
      "#include <begin_vertex>",`#include <begin_vertex>
      bankZ=position.z;
      transformed.x+=smoothstep(25.,65.,abs(bankZ))*max(0.,position.y-7.)*.073*sin(wind*2.5+bankZ*.06);`);
    shader.fragmentShader="uniform float warmth,eclipse,season; varying float bankZ;\n"+shader.fragmentShader.replace(
      "#include <opaque_fragment>",`
      float bloom=season*smoothstep(22.,60.,abs(bankZ));
      outgoingLight*=mix(vec3(1.),vec3(1.25,1.10,.84),bloom);
      outgoingLight*=1.-eclipse*(.71+.25*surfaceFinish.z);
      outgoingLight+=vec3(1.,.2,.014)*warmth*(.16+.11*sin(bankZ*.15));
      #include <opaque_fragment>`);
  };
  const fire=new Sculpt(new Group(),material,"small");
  for(const s of [-1,0,1]){
    const h=s?15:24;
    fire.sweep(shine(s?"#ff5b10":"#ffba27",1),[[s*3,0,0,2],[s*4,5,0,4],[s*4+2,h*.66,0,2.3],[s*5-2,h,0,.12]],1,6);
    fire.oval(shine("#fff48b"),[s*4,h+2,1],[.64,1.2,.64],undefined,5,3);
  }
  const flames=new InstancedMesh((fire.close().children[0] as Mesh).geometry,material,sites.length);
  flames.frustumCulled=false;
  flames.raycast=()=>undefined;
  root.add(flames);
  const bolt=discharge(root,[[-8,18,-218],[10,32,-57],[-9,32,49],[8,18,204]],styles[climate][3]);
  const joint=new Object3D();
  const embers=bankEmbers(root);
  const grow=canopySeasons(root,material,climate,sites);
  // Lock the route until the creature lands, even across a turn boundary.
  let route=0,previous=-1;
  const pose:LivingSet["pose"]=(t,kind,p,story=0,turn=0)=>{
    if(kind==="rest" || p<previous || previous<0)route=turn;
    previous=kind==="rest"?-1:p;
    season.value=grow(kind,p,story,route);
    embers(t,kind,p);
    const energy=wave(p);
    const burning=kind==="burn";
    // Whole wind cycles return to the composed still on the last frame.
    wind.value=p*tau*(kind==="visitor"?3:1)/2.5;
    eclipse.value=kind==="wrath"?min(1,energy*3):0;
    warmth.value=burning?energy:0;
    animate(t,kind==="rest"?0:p,burning||kind==="wrath",kind==="visitor",route);
    flames.visible=burning&&energy>.001;
    if(flames.visible){
      let index=0;
      for(let i=0;i<sites.length;i++){
        const [x,y,z]=sites[i];
        const growth=wave((p-abs(z)*.0011)/.65);
        if(growth<.002)continue;
        joint.position.set(x,y+(world==="fen"?8:2),z);
        joint.rotation.set(-.29+.17*sin(t*8+i),i+t*1.2,.21*cos(t*11+i));
        joint.scale.set(growth*1.3,growth*(.79+.17*sin(t*15+i*3))*(world==="fen"?.76:1),growth*1.3);
        joint.updateMatrix();
        flames.setMatrixAt(index++,joint.matrix);
      }
      flames.count=index; flames.instanceMatrix.needsUpdate=true;
    }
    bolt(kind==="arrival"?t-.19:-1);
  };
  pose(0,"rest",0);
  return {root,pose};
}
