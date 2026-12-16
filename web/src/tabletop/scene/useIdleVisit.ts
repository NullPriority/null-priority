import {useLayoutEffect,useRef} from "react";
import {useThree} from "@react-three/fiber";

import { appointment, cameoLength, nextIdle } from "./characters/cameoClock";

type Glance={routine?:number;cameo?:boolean;start:number;direction:1|-1;duration:number;brief:boolean};
const hash=(key:string)=>[...key].reduce((n,c)=>Math.imul(n^c.charCodeAt(0),16777619)>>>0,2166136261);
export function intervalFor(key:string,serial:number) {
  const slot="ABCD*+".indexOf(key[0]);
  const jitter=hash(key+":"+serial)%1589;
  if(serial===0)return 21_000+Math.max(0,slot)*3070+jitter;
  return 29_000+hash("round:"+serial)%4300+jitter-(hash(key+":"+(serial-1))%1589);
}

// One deadline per canvas, including when many creatures are awake. Every
// actor can sample its pose at full speed during a real game animation.
// Keep changing poses in phase, independently of combat and input draws.
// Carry the fractional interval across refreshes, skipping missed beats.
const ambientInterval=1000/36;
type Member=(now:number)=>{draw:boolean;next:number};
type Clock={freeAt:number;members:Set<Member>;wake:()=>void;stop:()=>void};
const clocks=new WeakMap<HTMLCanvasElement,Clock>();
function shared(canvas:HTMLCanvasElement,draw:()=>void):Clock {
  const current=clocks.get(canvas);
  if(current)return current;
  const owner=canvas.ownerDocument.defaultView!;
  const media=owner.matchMedia("(prefers-reduced-motion: reduce)");
  const members=new Set<Member>();
  let timer=0,frame=0,deadline=0;
  const stop=()=>{
    owner.clearTimeout(timer);
    owner.cancelAnimationFrame(frame);
    frame=timer=0;
  };
  const advance=(time:number)=>{
    if(time+.5<deadline){frame=owner.requestAnimationFrame(advance);return;}
    // Allow CPU rasterizers to service input between decorative frames.
    const interval=canvas.dataset.softwareRasterizer ? 100 : ambientInterval;
    deadline=time+interval-((time-deadline)%interval);
    wake();
  };
  const wake=()=>{
    stop();
    if(!members.size||owner.document.hidden||media.matches)return;
    const now=owner.performance.now();
    let due=Infinity,paint=false;
    for(const tick of members){
      const {next,draw}=tick(now);
      due=Math.min(due,next);
      paint=paint||draw;
    }
    if(paint&&canvas.isConnected)draw();
    if(due<=now+ambientInterval){
      if(!deadline||deadline<now-ambientInterval)deadline=now+ambientInterval;
      frame=owner.requestAnimationFrame(advance);
    }else{
      deadline=0;
      if(Number.isFinite(due))timer=owner.setTimeout(wake,Math.ceil(due-now));
    }
  };
  const clock={freeAt:0,members,wake,stop};
  clocks.set(canvas,clock);
  return clock;
}

// Register only while an ambient animation needs draws. All registrations
// share one schedule, including cards with flying or protective barriers.
export function useAmbientDraw(enabled:boolean){
  const canvas=useThree(s=>s.gl.domElement);
  const invalidate=useThree(s=>s.invalidate);
  useLayoutEffect(()=>{
    if(!enabled)return;
    const doc=canvas.ownerDocument;
    const media=doc.defaultView!.matchMedia("(prefers-reduced-motion: reduce)");
    const clock=shared(canvas,invalidate);
    const tick:Member=now=>({draw:true,next:now+ambientInterval});
    clock.members.add(tick);
    const refresh=()=>clock.wake();
    doc.addEventListener("visibilitychange",refresh);
    media.addEventListener("change",refresh);
    clock.wake();
    return ()=>{
      doc.removeEventListener("visibilitychange",refresh);
      media.removeEventListener("change",refresh);
      clock.members.delete(tick);
      if(clock.members.size)clock.wake();
      else{clock.stop();clocks.delete(canvas);}
    };
  },[enabled,canvas,invalidate]);
}

export function useIdleVisit(key:string,enabled:boolean,ms:number,area:"seat"|"edge"="seat") {
  const canvas=useThree(s=>s.gl.domElement);
  const invalidate=useThree(s=>s.invalidate);
  const live=useRef<Glance|undefined>(undefined);
  const owner=canvas.ownerDocument.defaultView!;
  const blocked=useRef(0);
  useLayoutEffect(()=>{
    if(!enabled)return;
    const media=owner.matchMedia("(prefers-reduced-motion: reduce)");
    const clock=shared(canvas,invalidate);
    const ticket=area==="seat"?appointment(key[0],clock):undefined;
    let routine=-1,long=0,short=0,due=0,look=0;
    const tick:Member=now=>{
      const busy=canvas.dataset;
      // A seat may need its rig for a reaction. Creatures living along the
      // perimeter have no such conflict and finish their own gestures.
      const pause=blocked.current>now || (area==="seat" && (busy.resolution||busy.physicalDrop||busy.turning||busy.figureEmote));
      if(pause){
        const drawing=Boolean(live.current);
        live.current=undefined;
        // Retry a missed movement promptly rather than throwing it away.
        due=now+185+hash(key)%317;
        return {draw:drawing,next:now+290};
      }
      const current=live.current;
      if(current){
        if(now-current.start<current.duration)return {draw:true,next:now+ambientInterval};
        live.current=undefined;
        return {draw:true,next:Math.min(due,look)};
      }
      if(now<due&&now<look)return {draw:false,next:Math.min(due,look)};
      if(ticket?.claim(now)){
        live.current={start:now,duration:cameoLength,brief:false,direction:1,cameo:true};
        due=now+cameoLength+2300;
        look=Math.max(look,due);
        return {draw:true,next:now+ambientInterval};
      }
      const brief=now<look;
      if(!brief)look=now+intervalFor(key,++long);
      const random=hash(key+":"+short++);
      const duration=brief?2140+random%830:ms+random%440;
      if(ticket&&brief)routine=nextIdle(routine,random);
      live.current={start:now,duration,brief,routine:brief?routine:0,direction:(hash(key)+(brief?short:long))%2?1:-1};
      due=now+Math.max(duration+500,4140+hash("breath:"+key+short)%1480);
      return {draw:true,next:now+ambientInterval};
    };
    const restart=()=>{
      if(live.current){live.current=undefined;invalidate();}
      blocked.current=0;
      const now=owner.performance.now();
      ticket?.visibility(now,!owner.document.hidden&&!media.matches);
      due=now+(key==="*stag"?140:160+hash(key)%880);
      look=now+intervalFor(key,0);
      clock.wake();
    };
    clock.members.add(tick);
    owner.document.addEventListener("visibilitychange",restart);
    media.addEventListener("change",restart);
    restart();
    return ()=>{
      owner.document.removeEventListener("visibilitychange",restart);
      media.removeEventListener("change",restart);
      live.current=undefined;
      clock.members.delete(tick);
      if(clock.members.size)clock.wake();
      else{clock.stop();clocks.delete(canvas);}
    };
  },[key,enabled,ms,area,canvas,owner,invalidate]);

  return (occupied:boolean)=>{
    if(occupied){
      blocked.current=owner.performance.now()+240;
      live.current=undefined;
      return;
    }
    const cue=live.current;
    if(!cue||!enabled||owner.document.hidden)return;
    const elapsed=owner.performance.now()-cue.start;
    if(elapsed>=cue.duration || (area==="seat" && (canvas.dataset.resolution||canvas.dataset.physicalDrop)))return;
    return {routine:cue.routine,cameo:cue.cameo,t:elapsed/cue.duration,direction:cue.direction,brief:cue.brief};
  };
}

// Ambient effects share the same one-shot deadlines as the figure poses.
// A dormant table never runs an independent render loop for foliage.
export function useGroveBreeze(enabled: boolean) {
  const canvas = useThree(s => s.gl.domElement);
  const invalidate = useThree(s => s.invalidate);
  const phase = useRef({value: -1});
  const owner = canvas.ownerDocument.defaultView!;
  useLayoutEffect(() => {
    if (!enabled) return;
    const clock = shared(canvas, invalidate);
    const media = owner.matchMedia("(prefers-reduced-motion: reduce)");
    let start = 0, serial = 0;
    const tick: Member = now => {
      if (now < start) return {draw:false, next:start};
      const t = (now - start) / 6000;
      if (t < 1) {
        phase.current.value = t;
        return {draw:true, next:now + ambientInterval};
      }
      phase.current.value = -1;
      start = now + 7200 + hash("grove-wind:" + serial++) % 4400;
      return {draw:true, next:start};
    };
    const reset = () => {
      start = owner.performance.now() + 920;
      phase.current.value = -1;
      clock.wake();
      invalidate();
    };
    clock.members.add(tick);
    owner.document.addEventListener("visibilitychange", reset);
    media.addEventListener("change", reset);
    reset();
    return () => {
      media.removeEventListener("change", reset);
      owner.document.removeEventListener("visibilitychange", reset);
      phase.current.value = -1;
      clock.members.delete(tick);
      if (clock.members.size) clock.wake();
      else { clock.stop(); clocks.delete(canvas); }
    };
  }, [canvas, enabled, invalidate, owner]);
  return phase.current;
}
