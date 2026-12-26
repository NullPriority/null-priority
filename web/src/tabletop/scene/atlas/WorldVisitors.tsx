import {useLayoutEffect,useMemo,useRef,type MutableRefObject} from "react";
import {useFrame,useThree} from "@react-three/fiber";
import {Group} from "three";
import {consecutiveMotion,recentPublicEvents,type BoardMotion} from "../../motion/planCues";
import {screenToWorld,unprojectPoint,type BoardLayout,type Point,type Size} from "../boardLayout";
import {worlds,type World} from "../worlds";
import {clearOf,distance,edgeVisit,follow,obstructions,scenery,visitPath,type Path,type Visit} from "./visitPath";
import {companion,sculptVisitor} from "./visitorForms";
import {makeStage,StageMeshes} from "./WorldMoment";
import {ease} from "./motionMath";
import { useReducedMotionQuery } from "../../../reducedMotion";

// Bank within the available channel once, before the flight starts.
// Individual frames never switch between a curved path and its chord.
function current(path:Path,size:Size) {
  const r=path.radius;
  const free=(p:Point) => p.y>r && p.x>r && p.x<size.width-r && p.y<size.height-r &&
    clearOf(p,path.clearance,r);
  const points=Array.from({length:81},(_,i)=>{
    const u=i/80,base=follow(path,u),left=follow(path,u-.04),right=follow(path,u+.04);
    const angle=Math.atan2(right.y-left.y,right.x-left.x);
    const wave=Math.sin(u*9.425)*r*Math.sin(u*Math.PI)*1.7;
    for(let j=8;j>0;j--){
      const d=wave*j/8;
      const point={x:base.x-Math.sin(angle)*d,y:base.y+Math.cos(angle)*d};
      if(free(point))return point;
    }
    return base;
  });
  for(let pass=0;pass<6;pass++) {
    const next=points.map((p,i)=>{
      if(i===0||i===80)return p;
      const a=points[i-1],b=points[i+1];
      const mid={x:(a.x+2*p.x+b.x)/4,y:(a.y+2*p.y+b.y)/4};
      return free(mid)?mid:p;
    });
    points.splice(0,points.length,...next);
  }
  return points;
}

function sample(points:Point[],u:number){
  const n=u*(points.length-1),a=Math.min(points.length-2,Math.floor(n)),f=n-a;
  return {x:points[a].x*(1-f)+points[a+1].x*f,y:points[a].y*(1-f)+points[a+1].y*f};
}

type Flight={edge:boolean;seat:string;path:Path;course:Point[];heading?:number;last?:number;origin:number;depart:boolean;length:number;phase:string;world:World};
export function WorldVisitors({size,world,layout,motion,gaze,perspective,exploring}:{
  exploring:boolean;
  size:Size;world:World;layout:BoardLayout;motion?:BoardMotion;
  gaze:MutableRefObject<Visit|undefined>;perspective:boolean;
}) {
  const stage=useMemo(makeStage,[]);
  const root=useRef<Group>(null);
  const canvas=useThree(s=>s.gl.domElement),invalidate=useThree(s=>s.invalidate);
  const owner=canvas.ownerDocument.defaultView!;
  const active=useRef<Flight|undefined>(undefined);
  const previous=useRef<BoardMotion|undefined>(undefined);
  const media=useReducedMotionQuery(owner);
  const delayed=useRef<number|undefined>(undefined);
  // Gameplay owns the central play surface. The perimeter keeps its own
  // clock, including while a new card receives a stack reference.
  const cancel=(reset=false)=>{
    owner.clearTimeout(delayed.current);
    delayed.current=undefined;
    if(reset || !active.current?.edge)end();
    if(reset)canvas.dispatchEvent(new CustomEvent("meridian-clear-stage",{bubbles:true}));
  };
  function end(){
    if(root.current)root.current.visible=false;
    gaze.current=undefined;active.current=undefined;
    delete canvas.dataset.visitor;delete canvas.dataset.visitSeat;
    delete canvas.dataset.visitReason;delete canvas.dataset.visitClose;
  }
  useLayoutEffect(()=>{
    const reset=()=>{previous.current=undefined;cancel(true);invalidate();};
    const start=(event:Event)=>{
      if(event.target instanceof Element && event.target.closest("[data-playable], [data-fan-entry], [data-castable]"))cancel();
    };
    owner.document.addEventListener("pointerdown",start,true);
    media.addEventListener("change",reset);owner.document.addEventListener("visibilitychange",reset);
    return ()=>{owner.clearTimeout(delayed.current);owner.document.removeEventListener("pointerdown",start,true);media.removeEventListener("change",reset);owner.document.removeEventListener("visibilitychange",reset);end();previous.current=undefined;};
  },[canvas,owner,media,world,size.width,size.height,perspective,invalidate]);
  useLayoutEffect(()=>{
    const before=previous.current;
    previous.current=motion;
    if(!motion||media.matches||owner.document.hidden){cancel(true);return;}
    const stacked=Array.isArray(motion.view.state.stack)&&motion.view.state.stack.length>0;
    // A remote play has no local pointerdown. Yield the centre on the
    // same public stack signal, before the DOM starts its card travel.
    if((stacked||!exploring)&&canvas.dataset.environmentActive==="touch")
      canvas.dispatchEvent(new Event("meridian-card-action"));
    if((stacked||!exploring)&&(active.current&&!active.current.edge || delayed.current!==undefined))cancel();
    if(!before||before.view===motion.view)return;
    if(!consecutiveMotion(before,motion)){cancel(true);return;}
    if(active.current)active.current.path.clearance=obstructions(layout,size,perspective).concat(scenery(canvas));
    if(motion.view.receivedAt!=null && owner.performance.now()-motion.view.receivedAt>500)return;
    const events=recentPublicEvents(before,motion);
    const loss=events.find(row=>row.c==="player.eliminated" && typeof row.a==="string");
    if(loss) {
      cancel(true);
      canvas.dispatchEvent(new CustomEvent("meridian-rim",{detail:"elimination/"+loss.a,bubbles:true}));
      return;
    }
    if(stacked || !exploring || events.some(row=>row.c==="stack.cast")){cancel();return;}
    const resolved=events.find(row=>row.c==="stack.resolve"||row.c==="stack.counter");
    if(resolved){
      cancel();
      const trigger=["orrery","clock","library","hive","rose","reef","lido"].includes(world)?"cast":"resolve";
      const after=()=>{
        if(media.matches||owner.document.hidden)return;
        if(canvas.dataset.resolution||canvas.dataset.slamRef||canvas.dataset.tableauRef){
          delayed.current=owner.setTimeout(after,120);
          return;
        }
        canvas.dispatchEvent(new CustomEvent("meridian-rim",{detail:trigger+"/"+resolved.a,bubbles:true}));
        delayed.current=undefined;
      };
      delayed.current=owner.setTimeout(after,1150);
      return;
    }
    const played=events.find(row=>row.c==="land.play");
    if(played){
      canvas.dispatchEvent(new Event("meridian-card-action"));
      cancel();
      canvas.dispatchEvent(new CustomEvent("meridian-rim",{detail:"land/"+played.a,bubbles:true}));
      return;
    }
    // The walking fox is the sole visitor on Foxfire Trail.
    if(world==="maple")return;
    const e=events.find(row=>row.c==="turn.begin");
    if(!e||typeof e.a!=="string"||typeof e.id!=="number"||active.current||delayed.current!==undefined||
        motion.view.principal==="pilot:"+e.a||e.id%3!==0||canvas.dataset.resolution||canvas.dataset.physicalDrop||canvas.dataset.impactRef)return;
    const seat=e.a,now=owner.performance.now(),phase=String(e.c),depart=world==="rose";
    const edge=!(world==="reef"||world==="rose")||e.id%2===0;
    const props=scenery(canvas);
    const path=edge?edgeVisit(layout,size,seat,perspective,e.id,props):visitPath(layout,size,seat,perspective,e.id%5,props);
    if(!path)return;
    const length=Math.min(4450,Math.max(2850,1850+path.length/path.radius*125));
    active.current={edge,seat,path,course:edge?path.points:current(path,size),origin:now,depart,length,phase,world};
    canvas.dataset.visitor=companion(world);canvas.dataset.visitSeat=seat;canvas.dataset.visitReason=phase;
    invalidate();
  },[exploring,motion,layout,size,canvas,media,world,owner,perspective,invalidate]);
  useFrame(()=>{
    const flight=active.current,group=root.current;
    if(!group||!flight)return;
    const {path,seat,origin,length,depart}=flight;
    const dt=owner.performance.now()-origin, t=dt/length;
    if(t>=1||media.matches||owner.document.hidden || (!flight.edge &&
      (canvas.dataset.resolution||canvas.dataset.physicalDrop||canvas.dataset.impactRef||canvas.dataset.tableauRef))){end();return;}
    const kind=companion(world),water=world==="reef",r=path.radius;
    const leg=(time:number)=>flight.edge?Math.min(1,Math.max(0,time+Math.sin(time*Math.PI*2)*.025)):depart?1-ease((time-.17)/.79):ease(time/.72);
    const position=(time:number)=>sample(flight.course,leg(time));
    const p=position(t);
    // If a new card fills an edge slot, hide only the obstructed portion
    // of the route. Continue advancing so the visitor can emerge beyond it.
    if(!clearOf(p,path.clearance,r*1.06)){
      if(!flight.edge){end();return;}
      group.visible=false;gaze.current=undefined;invalidate();return;
    }
    const ahead=position(t+.014),behind=position(t-.014);
    const near=Math.max(0,Math.min(1,1-(distance(p,path.face)-path.near)/(r*4)));
    const amount=flight.edge?1:ease(t/.095)*ease((1-t)/.155);
    const alt=water?r*.27:r*(.78+.175*Math.sin(dt*.007));
    const project=(q:Point,h:number)=>screenToWorld(perspective?unprojectPoint(q,size,h):q,size,h);
    const [x,y,z]=project(p,alt);
    const target=distance(ahead,behind)>.008?-Math.atan2(ahead.y-behind.y,ahead.x-behind.x):Math.atan2(p.y-path.face.y,path.face.x-p.x);
    const angular=target-(flight.heading??target);
    const elapsed=Math.min(54,Math.max(0,dt-(flight.last??dt)));
    const heading=(flight.heading??target)+Math.atan2(Math.sin(angular),Math.cos(angular))*(1-Math.exp(-elapsed/116));
    flight.heading=heading;flight.last=dt;
    const hue=worlds[world];
    const k=r*(kind==="ray"?.032:kind==="bee"?.028:.034)*amount;
    if(near>.55){if(canvas.dataset.visitClose!==seat)canvas.dataset.visitClose=seat;}
    else if(canvas.dataset.visitClose)delete canvas.dataset.visitClose;
    gaze.current={seat,face:path.face,x:p.x,y:p.y,amount:near*amount,accent:hue.glint};
    group.visible=true;
    const {compose,part,shadow,halo}=stage;
    stage.start();
    // Project down from the physical body rather than gluing a dark ellipse
    // to the same screen pixel. The far star fields cannot catch a shadow.
    if(!["transit","eclipse","orrery","crypt"].includes(world))
      shadow(x,z,k*(water?17:14),k*(water?10:8));
    const bank=Math.max(-.34,Math.min(.34,Math.sin(angular)*1.4));
    compose(x,y,z,heading,k,()=>sculptVisitor(stage,world,dt/1000,near),water?bank*.31:bank,.069*Math.sin(dt*.008));
    for(let i=1;i<=26;i++){
      const f=i/26,q=position(Math.max(0,t-f*.21));
      if(!clearOf(q,path.clearance,.65*r))continue;
      const h=water?.52:1+alt*(1-f*.89);
      const [a,b,c]=project(q,h);
      const s=(1-f)*amount*r;
      if(water && i%7===0) halo(a,b,c,(.36+f*.47)*r*amount,i===7?hue.glint:hue.fire);
      const spin=dt*.004+i*2.4;
      part("light",a+s*.46*Math.sin(spin),b+s*.18*Math.cos(spin),c+s*.4*Math.cos(spin),
        s*.064,s*.085,s*.055,i%3===0?hue.glint:hue.fire);
    }
    stage.finish();invalidate();
  });
  return <group ref={root} visible={false}><StageMeshes stage={stage}/></group>;
}
