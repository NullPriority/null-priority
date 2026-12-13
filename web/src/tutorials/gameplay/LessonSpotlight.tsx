import {followSlab,slabOutline} from "../../tabletop/scene/slabProjection";
import {useId, useLayoutEffect, useRef} from "react";
import {createPortal} from "react-dom";
import type { LessonCue } from "./guideText";

const hand = (name:string) => '[data-fan-entry][aria-label^="'+name+',"]';
const pass = '[data-testid="action-pass"]';
const phase = '[data-testid="phase-rail"] [aria-current="step"]';
const stack = '[data-testid="stack-panel"] [data-stack-ref], [data-tableau-ref]';
const choice = '[data-scene-key][data-combat-choice="available"]';
const blocker = '[data-seat="A"] '+choice;
const forest = hand("Forest");
const elves = hand("Llanowar Elves");
const faces = '[data-meridian-viewer]';
const leader = '[data-testid="zone-A-command"]';
const double = '[data-local-seat] [data-playable][data-scene-key]:not([data-zone-well])';
const target: Partial<Record<LessonCue,string>> = {
  inspect:forest,inspectPod:forest,elf:elves,keep:'[data-testid="action-keep"]',
  upkeep:pass,draw:pass,drawPod:pass,land:forest,land2:forest,land3:forest,
  auto:'[data-testid="auto-mana-top-toggle"]',tap:double,elves,bear:hand("Runeclaw Bear"),
  commander:leader,resolve:pass,bearStack:pass,commanderStack:pass,
  combat2:pass,combat3:pass,attack2:blocker,attack3:blocker,attackPod:blocker,
  confirmAttack:'[data-meridian-attack-actions] [data-testid="submit-choice"]',
  end2:pass,end3:pass,firstEnd:pass,block:blocker,pickGoblin:'[data-seat="B"] '+choice,
  confirmBlock:'[data-meridian-block-controls] [data-testid="submit-choice"]',
  complete:".lesson-complete"
};

// Reading is never a prerequisite for acting. Keep the target live from
// the first word. A second pool of light follows the narrated explanation.
function companion(cue:LessonCue,seconds:number) {
  if(cue==="inspect" || cue==="inspectPod")return seconds < 3.5 ? '[data-seat-target="A"]' : undefined;
  if(cue==="elf")return faces;
  if(cue==="draw" || cue==="drawPod")return '[data-testid="zone-A-library"]';
  if(cue==="upkeep" || cue==="land" || cue==="combat2" || cue==="combat3")return phase;
  if(cue==="resolve" || cue==="bearStack" || cue==="commanderStack")return stack;
  if(cue==="commander")return '[data-zone-offer="cmd"]';
  if(cue==="firstEnd")return '[data-summoning-sick]';
  if(cue==="confirmAttack" || cue==="attackPod" || cue==="attack2")return '[data-seat-target="B"]';
  if(cue==="block" || cue==="confirmBlock")return '[data-seat="B"] [data-scene-key][data-tapped]:not([data-zone-well])';
  if(cue==="pickGoblin")return '[data-seat="A"] [data-combat-choice="selected"]';
}

type Box = {left:number; top:number; width:number; height:number};
function windowFor(node:Element, pad=6): Box|undefined {
  const slot=node.hasAttribute("data-fan-entry");
  const print=slot ? node.querySelector<HTMLElement>("[data-fan-face]") : null;
  let r=node.getBoundingClientRect();
  if(print) {
    const face=print.getBoundingClientRect();
    if(node.hasAttribute("data-raised")) r=face;
    else {
      // The hit strip is narrower than an overlapping card. Project the
      // two top corners of its rotating face, then cover the visible title
      // and the hit strip together, without capturing pointer events.
      const m=new DOMMatrixReadOnly(getComputedStyle(print).transform);
      const x=face.x+face.width/2-m.c*print.offsetHeight/2;
      const y=face.y+face.height/2-m.d*print.offsetHeight/2;
      const x1=x-m.a*print.offsetWidth/2;
      const x2=x+m.a*print.offsetWidth/2;
      const top=y-Math.abs(m.b)*print.offsetWidth/2;
      const start=Math.min(r.left,x1), end=Math.max(r.right,x2);
      r=new DOMRect(start,Math.min(r.top,top),end-start,r.height+Math.abs(r.top-top));
    }
  }
  if(!r.width||!r.height||r.top>=innerHeight||r.bottom<0||r.right<=0||r.left>=innerWidth)return;
  const x=Math.max(1,r.left-pad),y=Math.max(1,r.top-pad-(slot?Math.min(46,innerHeight*.034):0));
  return {left:x,top:y,width:Math.min(innerWidth-1,r.right+pad)-x,height:Math.min(innerHeight-1,r.bottom+pad)-y};
}

function find(selector?:string) {
  if (!selector) return;
  const nodes=Array.from(document.querySelectorAll(selector));
  const active=nodes.find(n=>n.matches('[data-raised],[data-latched],:focus-visible'));
  if(active && windowFor(active))return active;
  return nodes.find(n=>windowFor(n));
}

export function LessonSpotlight({cue,seconds}:{cue:LessonCue;seconds:number}) {
  const label=useId().replace(/[^A-Za-z0-9_-]/g,"");
  const primary=target[cue];
  const secondary=companion(cue,seconds);
  const root=useRef<SVGSVGElement>(null);
  useLayoutEffect(()=>{
    const svg=root.current;
    const shell=document.querySelector(".game-shell");
    if(!svg||!shell||!primary)return;
    const pool=svg.querySelectorAll<SVGPathElement>("[data-hole]");
    const rim=svg.querySelector<SVGPathElement>(".rim")!;
    const mark=(node:SVGPathElement,d:string)=>{
      if(node.getAttribute("d")!==d)node.setAttribute("d",d);
    };
    const rectangle=(box?:Box,r=8)=>{
      if(!box)return "";
      const {left:x,top:y,width:w,height:h}=box;
      const a=Math.min(r,w/2,h/2);
      return `M${x+a},${y}H${x+w-a}q${a},0 ${a},${a}V${y+h-a}q0,${a} -${a},${a}H${x+a}q-${a},0 -${a},-${a}V${y+a}q0,-${a} ${a},-${a}Z`;
    };
    function channel(index:number) {
      let current:Element|undefined, surface:HTMLCanvasElement|null=null;
      let detach:(()=>void)|undefined, observed:string|undefined;
      const draw=(d:string)=>{
        mark(pool[index],d);
        if(index===1){
          mark(rim,d);
          svg!.style.visibility=d?"visible":"hidden";
        }
      };
      const clear=()=>{
        detach?.();
        detach=undefined;
        if(index===1)current?.removeAttribute("data-guided-slab");
        current=undefined;
        surface=null;
        observed=undefined;
      };
      const update=(node?:Element)=>{
        const key=node?.getAttribute("data-scene-key")??undefined;
        const canvas=key ? node?.closest('[data-field-renderer="webgl"]')
          ?.querySelector<HTMLCanvasElement>("[data-field-paint] canvas:not([data-terrain-bridge])")??null : null;
        if(node===current && canvas===surface && key===observed && detach)return;
        clear();
        current=node;
        surface=canvas;
        observed=key;
        if(!node||!key||!canvas){draw(rectangle(node?windowFor(node):undefined));return;}
        draw("");
        const pad=Math.max(2.5,Math.min(7,innerHeight*.0037));
        let box=canvas.getBoundingClientRect();
        const measure=new ResizeObserver(()=>{box=canvas.getBoundingClientRect();});
        measure.observe(canvas);
        const stop=followSlab(canvas,key,quad=>{
          if(!node.isConnected)return;
          if(index===1 && !node.hasAttribute("data-guided-slab"))node.setAttribute("data-guided-slab","");
          draw(slabOutline(quad,box,pad));
        });
        detach=()=>{stop();measure.disconnect();};
      };
      return {update,clear};
    }
    const focus=channel(1),context=channel(2);
    function paint() {
      const activeMenu = cue==="commander" && find('[data-command-gallery] button[data-playable]');
      const anchor=activeMenu || find(primary);
      const lesson=shell!.querySelector(".live-lesson");
      const open=document.querySelector('dialog:modal, .lesson-help:popover-open, .game-menu[open], [data-dragging="true"], [data-compact-table] [data-meridian-sheet]:not([hidden])');
      if(!anchor||!lesson||open) {focus.update();context.update();return;}
      svg!.dataset.guideAnchor=anchor.getAttribute("data-fan-entry") || anchor.getAttribute("data-testid") ||
        anchor.getAttribute("data-card-ref") || cue;
      mark(pool[0],rectangle(windowFor(lesson,0),0));
      focus.update(anchor);
      context.update(find(secondary));
    }
    let until=0,frame=0;
    function tick() {
      frame=0;
      paint();
      if(performance.now()<until)frame=requestAnimationFrame(tick);
    }
    function schedule(){
      until=performance.now()+345;
      if(!frame)frame=requestAnimationFrame(tick);
    }
    // Follow fan lifts, rotations and focus, then stop. Ignore WebGL
    // animation attributes and the SVG itself to keep idle cost bounded.
    const resize=new ResizeObserver(schedule);
    resize.observe(shell);
    const changes=new MutationObserver(schedule);
    changes.observe(shell,{childList:true,subtree:true,attributes:true,
      attributeFilter:["data-fan-entry","data-raised","data-latched","data-dragging","data-combat-choice","data-field-renderer","data-scene-key","open","hidden"]});
    const events=["resize","focusin","scroll","transitionrun","pointerover","toggle","pointerup"];
    for(const event of events) window.addEventListener(event,schedule,true);
    paint();
    schedule();
    return ()=>{
      cancelAnimationFrame(frame);
      focus.clear();context.clear();
      resize.disconnect();
      changes.disconnect();
      for(const event of events)window.removeEventListener(event,schedule,true);
    };
  },[primary,secondary,cue]);
  if(!primary)return null;
  return createPortal(<svg className="guide-light" ref={root} aria-hidden="true" focusable="false">
    <defs><mask id={"cut-"+label} maskUnits="userSpaceOnUse" width="100%" height="100%" x="0" y="0">
      <rect width="100%" height="100%" fill="white"/>
      <path fill="black" data-hole="coach"/>
      <path fill="black" data-hole="target"/>
      <path fill="black" data-hole="context"/>
    </mask></defs>
    <rect className="shade" width="100%" height="100%" mask={"url(#cut-"+label+")"}/>
    <path className="rim"/>
  </svg>, document.body);
}
