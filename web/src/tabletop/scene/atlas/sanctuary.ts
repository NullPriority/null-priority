import {amberHeart,crucible,honeyCradle,sunLens,sunPillar} from "./kilnCraft";
import { Color, Group, Mesh, Vector3, MeshStandardMaterial, DoubleSide } from "three";
import { Sculpt, metal, sides, tau, type V, type Paint } from "../characters/sculpt";
import type { World } from "../worlds";
import {gear} from "./SkyRelics";
import {glazedWake, bamboo, amberCells, basin, bindings, clockBed, shelfFungus, spillingWater} from "./bankCraft";
import { hash } from "./motionMath";

type Form = "pendant" | "pearl" | "prism" | "armillary" | "brazier" | "honey" | "sun" | "beacon" | "wheel" | "cascade" | "bamboo";
type Setting = { form: Form; glass: string; stone: string; foliage?: string; pace: number };

// A fitting is identified by its silhouette before its colour. The swinging
// vessel, floating pearl and rings all have different mechanical pivots.
export const sanctuaries: Record<World, Setting> = {
  grove:   {form:"pendant",glass:"#ffad3a",stone:"#424932",foliage:"#65924d",pace:.85},
  sakura:  {form:"pendant",glass:"#ffb394",stone:"#64343d",foliage:"#d98890",pace:1.11},
  maple:   {form:"pendant",glass:"#ff8b2e",stone:"#60342c",foliage:"#b34b29",pace:1.24},
  tide:    {form:"pearl",glass:"#65f3ff",stone:"#386578",foliage:"#337e76",pace:.78},
  jade:    {form:"bamboo",glass:"#88ffd1",stone:"#246562",foliage:"#4f9544",pace:1.18},
  reef:    {form:"pearl",glass:"#ff9a67",stone:"#295665",foliage:"#a04a3b",pace:.91},
  fen:     {form:"pearl",glass:"#77ffde",stone:"#483857",foliage:"#945fa4",pace:.64},
  lido:    {form:"cascade",glass:"#fbd795",stone:"#3b5a62",pace:.97},
  storm:   {form:"prism",glass:"#8bc7ff",stone:"#344567",pace:1.65},
  glacier: {form:"prism",glass:"#7eecff",stone:"#6a94ad",pace:.57},
  rose:    {form:"prism",glass:"#ff8db7",stone:"#603c59",pace:.83},
  crypt:   {form:"prism",glass:"#54ffc9",stone:"#304341",pace:.63},
  voyage:  {form:"beacon",glass:"#ffca7c",stone:"#49535a",pace:.71},
  transit: {form:"armillary",glass:"#bcaaff",stone:"#42385d",pace:.67},
  orrery:  {form:"armillary",glass:"#76bbff",stone:"#35445c",pace:.94},
  eclipse: {form:"armillary",glass:"#ff9976",stone:"#523857",pace:.43},
  clock:   {form:"wheel",glass:"#ffba56",stone:"#4a3f3b",pace:1.27},
  forge:   {form:"brazier",glass:"#ff630f",stone:"#552f29",pace:1.51},
  dune:    {form:"sun",glass:"#ffb254",stone:"#994f32",pace:.67},
  hive:    {form:"honey",glass:"#ffb328",stone:"#6c462f",pace:1.09},
  paper:   {form:"pendant",glass:"#ff855c",stone:"#603339",pace:.71},
  library: {form:"pendant",glass:"#ffb450",stone:"#54332b",pace:.96},
};

const { sin, cos, PI } = Math;
const bronze=metal("#8d5434"), gilt=metal("#efbb6a"), dark=metal("#27212a"), patina=metal("#387573");
const horizontal:V=[PI/2,0,0];
function turn(m:Sculpt,p:Paint,rows:[number,number][],facets=10){
  m.loft(p,rows.map(([y,r])=>[y,r,r]),undefined,undefined,facets,1);
}
function ring(m:Sculpt,y:number,r:number,width:number,p:Paint=gilt){
  m.bezel(p,[0,y,0],r,r,width,horizontal,16);
}

// Grow each leaf from a folded midrib. The two halves catch the sky and
// lamplight at different angles, including when viewed almost edge-on.
function foliage(m:Sculpt,color:string,world:World) {
  const flower=world==="sakura",autumn=world==="maple";
  for(let i=0;i<28;i++){
    const a=i*2.39996,q=hash(i+41),h=(i%4)*3;
    const x=-28+(17+12*q)*cos(a),z=44*sin(a),y=h+5;
    const length=11+q*27,wide=2+4*hash(i);
    const b=a+.93*sin(3*i);
    const tint=flower&&i%3?"#f9beb2":autumn&&i%3?"#e7913a":color;
    m.grid(tint,2,4,(u,v)=>{
      const s=(2*u-1)*wide*sin(PI*v)**.68;
      const f=s*.18+length*v;
      return new Vector3(x+f*cos(b)-s*sin(b),y+v*q*10+4*sin(PI*v)-.54*Math.abs(s),z+f*sin(b)+s*cos(b));
    },(u,v)=>(.12+.44*v+q*.29)*(u===0?.43:1.08),false);
  }
}
// The signal beacons have a fixed stepped quay, cap and gallery. Only the
// two opposing lenses and their brass reflectors turn on the central shaft.
function harborTower(m:Sculpt){
  const slate=metal("#364151"), iron=metal("#232631"), copper=metal("#ac7245");
  turn(m,iron,[[-7,35],[2,39],[5,39],[6,36],[9,34],[12,28],[12,.3]],12);
  ring(m,5,37,1.55,copper);
  for(let i=0;i<8;i++){
    const a=i*PI/4;
    m.oval(gilt,[35*cos(a),6,35*sin(a)],[2.2,1.34,2.2],undefined,7,4);
  }
  turn(m,slate,[[11,26],[15,26],[20,22],[29,19],[32,18]],12);
  for(const [y,r] of [[6,34],[14,26],[27,21],[32,25]])ring(m,y,r,1.12,copper);
  turn(m,bronze,[[28,18],[30,26],[33,26],[34,.4]],12);
  for(let i=0;i<12;i++){
    const a=i*tau/12,x=cos(a),z=sin(a);
    m.line(i%2?bronze:copper,[[27*x,12,27*z],[22*x,20,22*z],[18*x,30,18*z]],1.55,1,5,1);
    m.line(bronze,[[24*x,33,24*z],[24*x,41,24*z]],.88,1,5,1);
    if(!(i%2))m.line(iron,[[6*x,33,6*z],[6*x,57,6*z]],1.25,1,6,1);
  }
  ring(m,41,24,.9);
  turn(m,iron,[[55,1],[56,20],[58,21],[59,20]],12);
  turn(m,patina,[[58,21],[62,15],[69,6],[76,2],[78,.2]],12);
  ring(m,58,21,1.25,gilt);
  for(let i=0;i<6;i++){
    const a=i*tau/6,x=cos(a),z=sin(a);
    m.line(copper,[[21*x,59,21*z],[15*x,62,15*z],[6*x,69,6*z],[0,77,0]],.92,1,5,1);
  }
  m.oval(gilt,[0,76,0],[2.3,3.1,2.3],[0,0,0],7,5);
}
function fresnel(m:Sculpt,light:Paint,hot:Paint){
  turn(m,light,[[-12,.1],[-11,9],[-8,11],[8,11],[11,9],[12,.1]],16);
  for(let y=-9;y<=9;y+=3)ring(m,y,11,.57,y===0?hot:gilt);
  for(const s of sides){
    m.sweep(bronze,[[-5*s,-11,7,2.3],[-7*s,0,8,2],[-5*s,11,7,2]],1,7,[0,0,1],1);
    m.sweep(bronze,[[s*8,0,0,5],[s*14,0,0,6],[s*18,0,0,7.1]],1,10,[0,1,0],1);
    m.oval(hot,[s*19,0,0],[4.8,6.56,6.56],[0,0,0],12,8);
    m.bezel(gilt,[s*19,0,0],7,7,.93,[0,PI/2,0],12);
  }
}

function foundation(m:Sculpt,world:World) {
  const {stone,form,foliage:color}=sanctuaries[world];
  if(form==="beacon")return harborTower(m);
  if(form==="brazier")return crucible(m);
  if(form==="honey"){amberCells(m);return honeyCradle(m);}
  if(form==="sun")return sunPillar(m);
  // Broken slate dovetails into the bank. One flaked shelf extends inwards.
  for(let j=0;j<(form==="cascade"||form==="wheel"||form==="bamboo"||world==="library"?5:10);j++){
    const a=j*2.4,r=hash(j+2);
    const x=-9+cos(a)*(18+6*r),z=sin(a)*(18+28*r);
    const w=9+16*hash(j+8);
    m.loft(stone,[[-8,w,w*1.32,z,x],[3,w*1.13,w*1.54,z,x],[7+4*r,w*.84,w,z+3,x-3],[11+6*r,.1,.1,z+5,x-8]],
      (p,angle,v)=>{p.y+=v*4.8*cos(angle*2+j);},(u,v)=>(.24+.72*v)*(.48+.26*sin(u*14+j)+r*.44),6,1);
  }
  if(form==="bamboo"){foliage(m,"#448255",world);return;}
  if(form==="wheel")return clockBed(m);
  if(form==="cascade")return basin(m);
  if(world==="paper")glazedWake(m);
  if(world==="fen")shelfFungus(m);
  if(world==="library")bindings(m);
  if(color)foliage(m,color,world);
  if(form==="pendant"){
    // A bent bronze crook rises behind a dead branch, with an eye at the
    // tip. The pendant hangs independently from that eye in camera view.
    m.sweep(stone,[[-78,2,29,16],[-51,17,11,13],[-43,27,-12,11],[-58,23,-45,7],[-46,31,-91,.6]],1,8,[0,1,0],2);
    m.sweep(bronze,[[-50,11,1,8],[-39,29,-7,7],[-35,44,-18,5],[-19,59,-26,4],[0,58,-21,2.3]],1,8,[0,0,1],2);
    m.line(gilt,[[-42,19,1],[-32,39,-13],[-23,53,-21],[-8,57,-22],[0,58,-21]],1.1,1,5,2);
    m.line(patina,[[-38,37,-15],[-18,40,-16],[-14,48,-20],[-21,49,-20],[-22,44,-18]],2.1,1,6,2);
    m.bezel(gilt,[0,57,-21],4,4,1.4,[.82,0,0],12);
    return;
  }
  turn(m,dark,[[1,31],[9,33],[13,31],[15,23],[15,.2]],8);
  ring(m,13,26,1.65,bronze);
  ring(m,15,21,1.2);
  for(const s of sides){
    const high=form==="prism"?59:37;
    m.sweep(bronze,[[18,8,9,6],[26,21,4,5],[26,high-9,-8,3.6],[20,high,-14,.2]],s,6,[0,0,1],2);
    m.line(gilt,[[19,11,13],[26,21,8],[27,high-8,-4],[20,high,-13]],1.3,s,5,2);
  }
  if(world==="storm"){
    // Conductors angle inward toward the floating quartz.
    for(const side of sides){
      m.sweep(patina,[[15,14,14,4],[22,26,10,3],[21,53,-6,2],[14,67,-7,.6]],side,7,[0,0,1],2);
      m.line(gilt,[[20,21,12],[23,44,1],[17,60,-5],[14,67,-7]],.87,side,6,2);
      m.oval(["#9ed8ff",.18,.4,.5],[side*14,67,-7],[2,2,2]);
    }
  }
}

function cage(m:Sculpt,glass:string) {
  const enamel:Paint=[glass,.26,.14,.98];
  m.bezel(gilt,[0,-5,0],3.2,5.6,1,[0,1,0],10);
  turn(m,dark,[[-23,17],[-20,22],[-18,20],[-14,10],[-8,5],[-8,.1]],8);
  ring(m,-20,21,1.6);
  ring(m,-12,8,1,bronze);
  m.loft(enamel,[[-57,9,9],[-51,16,16],[-37,18,18],[-25,16,16],[-21,13,13]],undefined,
    (u,v)=>(.31+.94*sin(v*PI))*(.85+.15*cos(u*tau*8)),16,2);
  turn(m,bronze,[[-66,.2],[-60,6],[-56,11],[-51,17],[-51,.3]],8);
  ring(m,-52,15,1.3);
  for(let i=0;i<8;i++){
    const a=i*tau/8;
    const pt=(r:number,y:number):V=>[r*cos(a),y,r*sin(a)];
    m.line(dark,[pt(13,-56),pt(19,-40),pt(17,-21)],1.28,1,5,2);
    m.line(gilt,[pt(21,-20),pt(12,-15),pt(4,-9)],.9,1,5,1);
    m.line(bronze,[pt(18,-28),[18.7*cos(a+.39),-38,18.7*sin(a+.39)],pt(18,-49)],.84,1,4,1);
  }
  m.gem(["#fff8b8",.21,.08,1],[0,-38,18.5],[4.1,10,2],0,6);
  m.oval(gilt,[0,-66,0],[3.3,3.3,3.3],[0,0,0],7,4);
  m.sweep("#a34828",[[0,-67,0,1.5],[0,-73,0,2.1],[1,-83,0,3.8]],1,6,[0,0,1],1);
}
function vessel(m:Sculpt,{form,glass}:Setting){
  const lit:Paint=[glass,.23,.09,.69],hot:Paint=["#fff8d3",.23,.09,1];
  if(form==="bamboo")return bamboo(m);
  if(form==="sun")return sunLens(m);
  if(form==="honey")return amberHeart(m);
  if(form==="wheel")return gear(m,24,31);
  if(form==="cascade")return spillingWater(m);
  if(form==="pendant")return cage(m,glass);
  if(form==="beacon")return fresnel(m,lit,hot);
  if(form==="armillary"){
    for(let i=0;i<3;i++){
      const r=17+4*i;
      m.bezel(i===1?patina:gilt,[0,0,0],r,r,1.6,[.41+i*.96,.58,.76*i],24);
    }
    m.oval(lit,[0,0,0],[10,10,10],[0,0,0],12,8);
    m.oval(hot,[17,10,-5],[3.5,3.5,3.5],[0,0,0],8,5);
  }else if(form==="pearl"){
    m.oval(lit,[0,2,0],[13,13,13],[0,0,0],16,10);
    m.oval(hot,[-3,12,6],[4,2,2],[.5,0,0],9,5);
    for(let i=0;i<8;i++){
      const a=tau*i/8;
      m.sweep(i%2?gilt:patina,[[0,-14,0,4],[15*cos(a),-6,15*sin(a),5,2],[21*cos(a),9,21*sin(a),.18]],1,7,[cos(a),0,sin(a)],2);
    }
  }else if(form==="prism"){
    turn(m,lit,[[-23,.1],[-9,12],[5,14],[28,.2]],6);
    for(const h of [-10,5])ring(m,h,16,1.5);
    for(const s of sides)m.line(hot,[[s*10,-9,8],[s*12,5,7],[0,28,.1]],.85,1,4,1);
  }else throw new Error("The kiln uses a volume in place of a suspended lamp.");
}

// Keep a diffuse sky in the recesses. The warm reflection is evaluated in
// object space, so the outcropping and the lamp share one PBR material and
// need no extra lights on cards or avatars.
export function agedBronze(world:World){
  const material=new MeshStandardMaterial({vertexColors:true,side:DoubleSide});
  const {glass}=sanctuaries[world];
  material.onBeforeCompile=shader=>{
    shader.uniforms.uGlass={value:new Color(glass)};
    shader.vertexShader="attribute vec3 finish; varying vec3 patina,local;\n"+
      shader.vertexShader.replace("#include <begin_vertex>", `
        #include <begin_vertex>
        patina=finish;
        local=position;
      `);
    shader.fragmentShader="varying vec3 patina,local; uniform vec3 uGlass;\n"+shader.fragmentShader
      .replace("#include <roughnessmap_fragment>","float roughnessFactor = patina.x;")
      .replace("#include <metalnessmap_fragment>","float metalnessFactor = patina.y;")
      .replace("#include <opaque_fragment>",`
        vec3 pigment=diffuseColor.rgb;
        float grain=fract(sin(dot(floor(local*1.32),vec3(61.12,5.78,43.17)))*2461.3);
        float bruise=sin(local.x*1.2+sin(local.y*.82)+local.z*.69);
        float wet=smoothstep(.1,.39,patina.y);
        float high=pow(max(0.,dot(normal,normalize(vec3(-.57,.66,.51)))),12.);
        float flicker=pow(1.-abs(normal.z),2.);
        float indirect=exp(-.00043*dot(local,local));
        outgoingLight+=pigment*(.13+indirect*.22)+vec3(.026,.062,.076)*flicker;
        outgoingLight+=uGlass*(.018+.49*pigment)*indirect;
        outgoingLight+=wet*(high*vec3(.37,.33,.23)+.23*flicker*uGlass);
        outgoingLight*=.85+.27*grain+.083*bruise;
        outgoingLight=mix(outgoingLight,pigment*(1.+.17*grain),patina.z);
        #include <opaque_fragment>
      `);
  };
  return material;
}

// One geometry per moving assembly, shared by all fittings of a map.
export function fittingGeometry(world:World,material:MeshStandardMaterial,suspended:boolean){
  const part=new Sculpt(new Group(),material,"small");
  if(suspended)vessel(part,sanctuaries[world]);
  else foundation(part,world);
  const geometry=(part.close().children[0] as Mesh).geometry;
  // Model the crook curving in from the right. Use a proper rotation on
  // the opposite shore. Instanced draw matrices always have positive scale.
  if(!suspended){
    geometry.scale(-1,1,1);
    const faces=geometry.index!.array;
    for(let i=0;i<faces.length;i+=3){
      const next=faces[i+1];
      faces[i+1]=faces[i+2];
      faces[i+2]=next;
    }
  }
  return geometry;
}
