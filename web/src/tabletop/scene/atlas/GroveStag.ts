import { Group, Mesh, MeshStandardMaterial, PointLight, SphereGeometry, AdditiveBlending, ShaderMaterial } from "three";
import { Sculpt, enamel, satin, metal, shine, sides } from "../characters/sculpt";
import { ease } from "./motionMath.ts";

const tawny=satin("#8f4b2f"), russet="#61311e",cream="#eac294",soot="#1b161f",dark="#331f23";
const horn=satin("#d6b68a"),brown="#73442c",bronze=metal("#d7a149");
const {sin,cos,PI}=Math;
const arc=(n:number)=>Math.sin(PI*Math.min(1,Math.max(0,n)))**2;
const pose=(t:number,a:number,b:number,c:number,d:number)=>ease((t-a)/(b-a))*ease((d-t)/(d-c));
export function buildGroveStag(){
  const root=new Group();
  root.name="Keeper of the Grove";
  const fur=enamel();
  const compile=fur.onBeforeCompile;
  fur.onBeforeCompile=(shader,renderer)=>{
    compile.call(fur,shader,renderer);
    shader.vertexShader="varying vec3 pCoat;\n"+shader.vertexShader.replace("#include <begin_vertex>","#include <begin_vertex>\npCoat=position;");
    shader.fragmentShader="varying vec3 pCoat;\n"+shader.fragmentShader.replace("#include <color_fragment>",`
      #include <color_fragment>
      float streak=sin(pCoat.x*4.6+.3*pCoat.z+.27*sin(pCoat.y*3.61))*cos(pCoat.y*3.1-pCoat.z*.21);
      float tones=smoothstep(.0,1.,abs(sin(pCoat.z*.12)+.2*cos(pCoat.y*.37)));
      diffuseColor.rgb*=.85+.08*streak+.15*tones;
    `);
  };
  const m=new Sculpt(root,fur);
  const body=m.branch("Rib cage",[0,52,0]);
  // The long axis is the animal's spine. Both pairs of legs stand in
  // different fore/aft planes, with hocks behind the haunches.
  body.sweep(tawny,[[0,0,-38,1],[0,1,-30,11,14],[0,2,-21,15,18],[0,1,-8,14,16],
    [0,0,7,14,17],[0,-1,18,16,19],[0,1,27,13,15],[0,0,32,4]],1,20,[0,1,0]);
  body.oval(cream,[0,-8,-30],[9,9,7]);
  body.sweep(cream,[[0,-11,-25,2],[0,-15,-10,8,3],[0,-18,11,10,4],[0,-15,23,4]],1,12,[0,1,0]);
  // Pinprick and almond markings follow the changing curvature of the pelt.
  for(const side of sides)for(let j=0;j<16;j++){
    const z=-28+j*3.35,x=side*(6.4+1.85*sin(j*2.16));
    const y=16.35+2.62*cos((z+20)*.168)-.035*x*x;
    body.oval(j%3?cream:"#d39660",[x,y,z],[1.14,.82,1.53],[0,.29*side,0],7,5);
  }
  const tail=body.branch("Brush tail",[0,8,-31]);
  tail.sweep(tawny,[[0,1,0,3],[0,-2,-5,4],[0,-8,-7,4],[0,-14,-8,.2]],1,10);
  tail.sweep(cream,[[0,-3,-9,1],[0,-7,-10,2.8],[0,-14,-8,.1]],1,8);
  tail.close();
  const fore:Group[]=[];
  for(const s of sides){
    body.oval(tawny,[s*9,-3,-22],[8,15,11]);
    body.oval(tawny,[s*10,-5,18],[6.8,15,10.5]);
    for(let k=0;k<6;k++){
      const z=k*5.9-21;
      body.oval(cream,[s*(12.7+.8*cos(k)),8+1.3*sin(k*3),z],[1.25,1.4,1.5]);
    }
    for(const front of [true,false]){
      const z=front?20+s*3:-23+s*4;
      const limb=m.branch(front?"Shoulder":"Hip",[10.4*s,48,z]);
      const knee=front?-3.5:5,hock=front?0:-7;
      limb.sweep(front?tawny:russet,[[0,5,0,5,7],[0,-7,0,5,6],[0,-15,knee,3.6,4.8],
        [0,-21,knee,2.6,3.4],[0,-28,hock,2.4,3],[0,-31,hock,2,2.3]],1,11);
      limb.sweep(brown,[[0,-27,hock,2.3],[0,-36,hock+.75,1.77],[0,-42,hock+1.2,1.8],[0,-44,hock+2.7,2.7]],1,10);
      limb.oval(soot,[0,-45.7,hock+3.6],[2.68,2.18,4.05],[-.07,0,0]);
      limb.close();
      if(front)fore.push(limb.bone);
    }
  }
  const neck=body.branch("Cervical",[0,7,18]);
  neck.sweep(russet,[[0,-6,-4,13,14],[0,4,4,14,13],[0,15,11,12,10],[0,22,15,9,9],[0,30,19,8.3,7.6],[0,36,20,6]],1,18,[1,0,0]);
  neck.sweep(cream,[[0,-11,10,1],[0,-6,14,4,2],[0,6,19,5,2],[0,17,23,4,2],[0,25,26,2]],1,10,[0,0,1]);
  for(const s of sides)for(let k=0;k<4;k++){
    neck.sweep(k%2?brown:russet,[[7,16-k*4,14-k*2,3],[10,12-k*4,10-k*2,4],[14,5-k*4,5-k*2,.1]],s,8);
  }
  const face=neck.branch("Stag head",[0,30,18]);
  face.loft(tawny,[[-13,1,2,7],[-11,6,8,7],[-6,10,12,4],[1,11,12,1],[6,11,10,-1],[12,8,8,-1],[14,3,3,-1]]);
  face.sweep(tawny,[[0,0,5,9,9],[0,-2,10,7.7,7.1],[0,-5,14,6.4,6],[0,-7,18,5.2,5],[0,-8,21.5,4,4]],1,14,[0,1,0]);
  face.oval(cream,[0,-10,17],[5.7,4.2,6.8]);
  face.oval(soot,[0,-7.6,22.8],[5.4,3.2,2.8]);
  face.oval(shine("#ffd479",.44),[0,7.3,9.5],[1.5,3.4,.85]);
  const iris=face.branch("Iris pair");
  const ears:Group[]=[],brows:Group[]=[];
  for(const s of sides){
    face.oval(cream,[s*8,2.8,8.7],[4,3.1,2.6]);
    face.oval(soot,[s*8,2.8,10],[3.55,2.73,2.37]);
    iris.oval(shine("#94ffe0",.46),[s*8,2.85,11.2],[2.18,1.86,1.45]);
    face.oval("#fff9cc",[s*7.2,3.5,12.67],[.68,.71,.48]);
    const brow=face.branch("Brow ridge",[s*8,5.9,10.2]);
    brow.sweep(dark,[[-5,-.3,.7,.4],[0,.6,.1,1.23],[4.75,1.25,-3.4,.08]],s,8);
    brows.push(brow.close());
    const ear=face.branch("Listening ear",[s*8.3,7,-3]);
    ear.sweep(tawny,[[0,0,1,3],[5,4,-1,4.7],[12,8,-4,4.6],[21,11,-8,.35]],s,10);
    ear.sweep(cream,[[1,0,3,1],[9,6,1,3.2],[17,9,-4,.1]],s,8);
    ears.push(ear.close());
    const antler=face.branch("Crown",[s*6.8,10,-3]);
    antler.sweep(horn,[[0,-1,0,2.8],[2,6,0,2.75],[7,12,-3,2.65],[15,17,-10,2.1],
      [24,24,-12,1.83],[27,31,-8,1.1],[28,37,0,.06]],s,11);
    antler.sweep(horn,[[3,7,0,1.8],[7,13,5,1.26],[8,16,12,.08]],s,8);
    antler.sweep(horn,[[12,15,-8,1.9],[14,24,-5,1.42],[13,30,1,.08]],s,9);
    antler.sweep(horn,[[20,21,-12,1.55],[21,29,-13,1.1],[19,34,-8,.06]],s,9);
    antler.bezel(bronze,[s*2,5,0],3.24,3.32,.93,[PI/2,0,-.48*s],12);
    antler.close();
  }
  const eyes=iris.close();
  const light=new MeshStandardMaterial({vertexColors:true,roughness:.35});
  light.emissive.set("#68ffcc");light.emissiveIntensity=0;
  (eyes.children[0] as Mesh).material=light;
  const aura=new PointLight("#79ffc6",0,148,2);
  aura.position.set(0,7,21);face.bone.add(aura);
  const halo=new Mesh(new SphereGeometry(37,22,15),new ShaderMaterial({
    transparent:true,depthWrite:false,blending:AdditiveBlending,uniforms:{power:{value:0}},
    vertexShader:"varying vec3 n;void main(){n=normalize(normalMatrix*normal);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
    fragmentShader:"uniform float power; varying vec3 n;void main(){float f=abs(n.z);gl_FragColor=vec4(.11,.98,.64,power*(.12+.68*pow(f,5.))*smoothstep(.01,.74,f));}"
  }));
  halo.position.set(0,0,-1);face.bone.add(halo);
  face.close();neck.close();body.close();
  root.rotation.y=-1.13;
  root.traverse(n=>{if(n instanceof Mesh){n.raycast=()=>{};n.castShadow=n!==halo;n.receiveShadow=n!==halo;}});
  function sample(step:number,t:number,scale:number){
    const threat=step===3?pose(t,.02,.27,.67,.98):0;
    const shy=step===1||step===2?arc(t/.39):0;
    const startle=step===3?arc(t/.13):shy;
    const caution=step===2?pose(t,.04,.41,.64,1):0;
    const focus=step===3?pose(t,.04,.29,.78,1):caution*.51;
    const recoil=startle*(step===2?.89:.61);
    body.bone.position.y=52;
    body.bone.rotation.x=.085*recoil;
    neck.bone.rotation.x=.18-.54*recoil-.15*focus;
    neck.bone.rotation.y=.18+.26*focus;
    face.bone.rotation.y=.18+(.38*focus)+.12*startle;
    face.bone.rotation.x=-.34-.17*shy-.62*focus+.061*sin(t*PI*5)*threat;
    face.bone.rotation.z=.05+sin(t*PI*4)*.11*shy;
    for(const [i,s] of sides.entries()){
      brows[i].rotation.z=s*(.34*threat-.22*shy);
      ears[i].rotation.x=.37*startle-.67*threat;
      ears[i].rotation.z=s*(.25*sin(t*PI*5)*startle-.57*threat);
    }
    tail.bone.rotation.x=-.16-.91*shy+.14*focus;
    fore[0].rotation.x=-.46*recoil;
    fore[0].position.y=48+6.5*recoil;
    eyes.scale.y=Math.max(.06,1-.95*arc((t-.055)/.088)*(step===3?0:1)-.16*threat);
    light.emissiveIntensity=.035+threat*3.1;
    aura.intensity=(threat*158*(1+.041*sin(t*21)))*scale*scale;
    aura.distance=134*scale;
    halo.material.uniforms.power.value=threat*.31;
    halo.visible=threat>.002;
  }
  function watch(t:number,side:number,scale:number,brief=false){
    sample(0,0,scale);
    const listen=pose(t,.015,.287,.479,.83);
    const second=pose(t,.48,.67,.78,.996);
    const attention=side*(listen-.38*second)*(brief?.63:1);
    const breath=arc(t/.93);
    const prick=arc((t-.12)/.17)-.67*arc((t-.526)/.21);
    body.bone.rotation.x-=(brief?.051:.026)*breath;
    body.bone.position.y+=1.28*breath;
    face.bone.rotation.x+=side*.112*second;
    neck.bone.rotation.x-=.13*listen;
    neck.bone.rotation.y+=.22*attention;
    face.bone.rotation.y+=.335*attention;
    face.bone.rotation.x-=.151*listen-.07*second;
    face.bone.rotation.z+=.088*attention;
    for(const [i,s] of sides.entries()) {
      ears[i].rotation.x+=.39*(side===s?1:.47)*prick;
      ears[i].rotation.z+=s*.22*listen;
    }
    eyes.scale.y=1-.917*arc((t-.415)/.056);
    tail.bone.rotation.x-=.75*arc((t-.493)/.283);
  }
  sample(0,0,1);
  return {root,sample,watch};
}
