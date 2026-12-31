import type {Landing} from "./landingWeight";
import styles from "./touchdown.module.css";
import { prefersReducedMotion } from "../../reducedMotion";

const shakes=new WeakMap<HTMLElement,Animation>();
const noise=(n:number)=>{const x=Math.sin(n*137.201)*34578.7;return x-Math.floor(x)};
export function touchdown(root:HTMLElement,layer:HTMLElement,slot:DOMRect,ref:string,power:Landing,matrix?:string,
  finished?: (cancel: () => void) => void){
  const doc=layer.ownerDocument,owner=doc.defaultView!;
  if(doc.hidden||prefersReducedMotion(owner))return;
  const field=root.getBoundingClientRect(),x=slot.left-field.left,y=slot.top-field.top;
  const stage=doc.createElement("div");
  const width=slot.width,height=slot.height,land=power.kind==="land";
  stage.className=styles.touch;
  stage.dataset.landing=ref;
  stage.dataset.entryMana=power.mana.join("");
  if(power.commander)stage.dataset.commanderSlam="true";
  stage.dataset.manaValue=String(power.value);
  stage.style.setProperty("--tone",power.tint);
  Object.assign(stage.style,{left:x+"px",top:y+"px",width:width+"px",height:height+"px"});
  if(matrix){
    stage.style.transformOrigin="0 0";
    stage.style.transform=matrix;
    stage.style.left=stage.style.top="0";
    stage.dataset.projected="true";
  }
  layer.insertBefore(stage,layer.firstChild);
  const particles:Animation[]=[];
  function shape(className:string,frames:Keyframe[],duration:number,delay=0){
    const el=doc.createElement("i");el.className=className;stage.append(el);
    const animation=el.animate(frames,{duration,delay,easing:"linear",fill:"both"});
    particles.push(animation);
    return el;
  }
  const strength=power.power;
  if(power.commander){
    // Heraldic print above the slab. Reads on every seat, even in silence.
    const crest=shape(styles.crest,[
      {transform:"translateY(48%) scale(.48)",opacity:0},
      {transform:"translateY(-9%) scale(1.19)",opacity:1,offset:.16},
      {transform:"translateY(0) scale(1)",opacity:1,offset:.34},
      {transform:"translateY(-2%) scale(1)",opacity:1,offset:.77},
      {transform:"translateY(-31%) scale(.92)",opacity:0}
    ],1190);
    crest.innerHTML='<svg viewBox="0 0 160 68" aria-hidden="true"><g stroke="#26111b" stroke-width="5" stroke-linejoin="round" paint-order="stroke"><path fill="#ffe081" d="M3 30L48 38 43 20 66 33 80 5 94 33 117 20 112 38 157 30 113 47 103 60H57L47 47Z"/><path fill="#b26d15" d="M48 39L68 46 80 24 92 46 112 39 104 52H56Z" stroke="none"/><path fill="#fffde5" d="M80 17L89 39 80 53 71 39Z" stroke="#9f5012" stroke-width="2"/><path stroke="#fffce8" stroke-width="3" d="M57 56H103"/></g></svg>';
  }
  // Pressure escapes along the seams beneath each corner. These short
  // skids are projected with the face and clipped away from the print.
  // Let the mesh render light and debris when it owns an arrival. Keep
  // the overlay for flat flights and entries without a matching cue.
  const overlay = !matrix || !root.querySelector('[data-arrival-ref="' + CSS.escape(ref) + '"]');
  for(let i=0;overlay && i<4;i++){
    const sx=i&1?1:-1,sy=i&2?1:-1;
    const reach=width*(.28+.48*noise(i+7))*strength;
    const arc=(i===1||i===2 ? .19 : .09)*sy;
    const skid=(t:number,scale:number)=>"translate("+(sx*(width*.458+reach*t))+"px,"+
      (sy*height*.412+arc*reach*t)+"px) rotate("+(arc*sx)+"rad) scale("+sx*scale+","+(1-t*.81)+")";
    shape(styles.skid,[
      {transform:skid(0,.13),opacity:.92},
      {transform:skid(.24,1),opacity:1,offset:.15},
      {transform:skid(.83,.84),opacity:.42,offset:.57},
      {transform:skid(1,.28),opacity:0}
    ],(land?245:312)+noise(i+4)*95);
  }
  // The mesh already emits commander sparks. A second particle burst
  // would allocate twelve composited layers on the contact frame.
  const count=overlay?(power.commander?12:land?9:11):0;
  for(let i=0;i<count;i++){
    const sx=i&1?1:-1,sy=i&2?1:-1;
    const dx=sx*(.46+noise(i+5)*.54),dy=sy*(.06+.41*noise(i+3));
    const a=Math.atan2(dy,dx);
    const reach=width*(.34+.58*noise(i+7))*strength;
    const rise=width*(.07+.28*noise(i+16))*strength;
    const px=sx*width*.496,py=sy*height*(.29+.2*noise(i+9));
    const transform=(t:number,scale:number)=>"translate("+(px+dx*reach*t)+"px,"+(py+dy*reach*t*.86-rise*4*t*(1-t))+"px) rotate("+(a+t*1.2)+"rad) scale("+scale+")";
    const el=shape(i%4===0?styles.ash:styles.spark,[
      {transform:transform(0,.52),opacity:.8},
      {transform:transform(.44,1.3),opacity:1,offset:.26},
      {transform:transform(.86,.71),opacity:.74,offset:.69},
      {transform:transform(1,.08),opacity:0}
    ],(land?290:366)+noise(i)*224,noise(i+4)*38);
    el.style.fontSize=Math.max(2.4,Math.min(9,width*(.018+.018*noise(i))))+"px";
  }
  const magnitude=Math.min(field.height*.0074,power.shake*Math.max(.65,field.height/1018));
  stage.dataset.shake=magnitude.toFixed(2);
  const target=root.querySelector<HTMLElement>("[data-field-paint]");
  if(target){
    shakes.get(target)?.cancel();
    const animation=target.animate([[0,0,0],[.09,-.28,1],[.26,.48,-.57],[.43,-.27,.31],[.63,.12,-.17],[.81,-.07,.065],[1,0,0]].map(([offset,m,n])=>({
      offset,transform:"translate("+m*magnitude+"px,"+n*magnitude+"px) scale("+(1+Math.abs(n)*magnitude*2/field.height)+")",
    })),{duration:land?148:210+Math.min(10,power.value)*12,easing:"linear"});
    shakes.set(target,animation);
  }
  // The WebGL contact can happen inside an expensive first frame. Do
  // not time out the particles while that frame is still being compiled.
  let timer: number | undefined;
  const frame=owner.requestAnimationFrame(()=>{
    if (doc.hidden || !stage.isConnected) { done(); return; }
    for (const particle of particles) {
      if (Number(particle.currentTime) > 120) particle.currentTime=0;
    }
    timer=owner.setTimeout(done,power.commander?1210:736);
  });
  function done(){
    owner.cancelAnimationFrame(frame);
    owner.clearTimeout(timer);
    for (const a of particles) a.cancel();
    stage.remove();
    finished?.(done);
  }
  return done;
}
