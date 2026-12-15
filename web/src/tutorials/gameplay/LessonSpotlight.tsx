import {followSlab,slabOutline} from "../../tabletop/scene/slabProjection";
import {useId, useLayoutEffect, useRef} from "react";
import {createPortal} from "react-dom";
import {timedBeat, type TimedFocus, type CueTiming} from "../guideClock";
import guideTimings from "../guideTimings.json";

const hand = (name:string) => '[data-fan-entry][aria-label^="'+name+',"]';
const onField = (name:string) => '[data-scene-key]:not([data-zone-well])[aria-label*="'+name+'"]';
const pass = '[data-testid="action-pass"]';
const phase = '[data-testid="phase-rail"] [aria-current="step"]';
const stack = '[data-testid="stack-panel"] [data-stack-ref], [data-tableau-ref]';
const choice = '[data-scene-key][data-combat-choice="available"]';
const blocker = '[data-seat="A"] '+choice;
const forest = hand("Forest");
const fieldForests = '[data-seat="A"] '+onField("Forest");
const elves = hand("Llanowar Elves");
const faces = '[data-meridian-viewer]';
const leader = '[data-testid="zone-A-command"]';
const double = '[data-local-seat] [data-playable][data-scene-key]:not([data-zone-well])';
const next = ".lesson-complete [data-next-tutorial], .lesson-complete button:nth-child(2)";
const other = '[data-seat-target="B"]';
const gore = onField("Goreclaw");
const newBear = hand("Gigantic Big Bear");
const oldBear = onField("Runeclaw Bear");
const target: Record<string,string> = {
  inspect:forest,inspectPod:forest,elf:elves,keep:'[data-testid="action-keep"]',
  upkeep:pass,draw:pass,drawPod:pass,land:forest,land2:forest,land3:forest,
  auto:'[data-testid="auto-mana-top-toggle"]',tap:double,elves,bear:hand("Runeclaw Bear"),
  commander:leader,resolve:stack,bearStack:stack,commanderStack:stack,
  combat2:pass,combat3:pass,attack2:blocker,attack3:blocker,attackPod:blocker,
  confirmAttack:'[data-meridian-attack-actions] [data-testid="submit-choice"]',
  end2:pass,end3:pass,firstEnd:pass,block:blocker,pickGoblin:'[data-seat="B"] '+choice,
  confirmBlock:'[data-meridian-block-controls] [data-testid="submit-choice"]',
  complete:next,
  A1:forest,A1pod:forest,A2:elves,A3:'[data-testid="action-keep"]',A4:phase,A5:phase,
  B1:forest,B2:'[data-testid="auto-mana-top-toggle"]',B3:double,B4:elves,B5:stack,B6:pass,
  C1:phase,C1draw:phase,C1b:onField("Llanowar Elves"),C2:forest,C2b:hand("Runeclaw Bear"),C3:pass,C4:other,
  C5:pass,C5b:forest,C6:leader,C7:oldBear,C8:pass,C8b:gore,C9:gore,C10:onField("Hulking Bugbear"),C11:phase,
  D1:forest,D1b:gore,D2:faces,D3:newBear,D4:pass,D5a:gore,D5b:gore,D6:stack,D7:gore,
  D8:onField("Hulking Bugbear"),D9:next,
};
const beats:Record<string,TimedFocus[]> = {
  A1:[{word:"Seat A",selector:'[data-seat-target="A"]'},{word:"Forest",selector:forest}],
  A2:[{word:"green tree",selector:elves+" .ms-g"},{word:"Forest",selector:forest},
      {word:"click",selector:elves}],
  A3:[{word:"One Forest",selector:forest},{word:"Llanowar Elves",selector:elves},
      {word:"two Forests",selector:forest,count:2},
      {word:"extra mana",selector:elves},{word:"Three Forests",selector:forest,count:3},
      {word:"Choose Keep",selector:target.A3}],
  A5:[{word:"draw",selector:'[data-testid="zone-A-library"]'}],
  B1:[{word:"main phase",selector:phase},{word:"Forest",selector:forest}],
  B2:[{word:"land",selector:double},{word:"auto",selector:target.B2}],
  B5:[{word:"stack",selector:'[data-testid="stack-panel"] [data-stack-ref]'}],
  B6:[{word:"swirl",selector:onField("Llanowar Elves")},{word:"end turn",selector:pass}],
  C1b:[{word:"tap",selector:onField("Llanowar Elves")}],
  C1draw:[{word:"library",selector:'[data-testid="zone-A-library"]'},{word:"There it is",selector:'[data-testid="tabletop-hand"]'}],
  C2b:[{word:"tree",selector:oldBear+" .ms-g"},{word:"The one",selector:oldBear+" .ms-1"},{word:"Now cast",selector:oldBear}],
  C5b:[{word:"three lands",selector:fieldForests+", "+forest,count:3},{word:"Llanowar Elves",selector:onField("Llanowar Elves")}],
  D1b:[{word:"Forests",selector:fieldForests,count:4},{word:"Llanowar Elves",selector:onField("Llanowar Elves")},
    {word:"Gigantic Big Bear",selector:newBear},{word:"what could help",selector:gore}],
  D2:[{word:"power",selector:faces},{word:"ten",selector:newBear}],
  D3:[{word:"two green",selector:newBear+" .ms-g",count:2},{word:"Goreclaw cuts",selector:newBear+" .ms-3"},
      {word:"Pay two green",selector:newBear+" .ms-g",count:2},{word:"three more",selector:newBear+" .ms-3"},{word:"cast",selector:newBear}],
  D4:[{word:"haste",selector:onField("Gigantic Big Bear")},{word:"combat",selector:pass}],
  D6:[{word:"whenever",selector:gore},{word:"stack",selector:stack}],
  D5b:[{word:"trample",selector:gore},{word:"both attackers",selector:gore+", "+onField("Gigantic Big Bear"),count:2}],
  D7:[{word:"Gigantic Big Bear",selector:onField("Gigantic Big Bear")},{word:"Both have trample",selector:gore+", "+onField("Gigantic Big Bear"),count:2},{word:"Runeclaw Bear",selector:onField("Runeclaw Bear")}],
  D5a:[{word:"Bugbear",selector:onField("Hulking Bugbear")},{word:"commander",selector:gore}],
  D8:[{word:"blocks",selector:gore},{word:"three",selector:onField("Hulking Bugbear")},{word:"opponent",selector:other}],
};

// The hand uses a native outline layered with the actual card. The cutout
// follows the current interpolated transform, never the input strip.
function handOutline(print:HTMLElement) {
  const r=print.getBoundingClientRect();
  const m=new DOMMatrixReadOnly(getComputedStyle(print).transform);
  const w=print.offsetWidth/2,h=print.offsetHeight/2;
  const corners=[[-w,-h],[w,-h],[w,h],[-w,h]].map(([x,y])=>({
    x:r.left+r.width/2+m.a*x+m.c*y, y:r.top+r.height/2+m.b*x+m.d*y,
  }));
  return slabOutline(corners,{left:0,top:0,width:1,height:1},2);
}
type Box = {left:number; top:number; width:number; height:number};
function windowFor(node:Element, pad=6): Box|undefined {
  // The seat button includes the header and its oversized hit region.
  // Outline only the visible avatar and life numeral.
  const avatar=node.matches("[data-seat-target]") ? node.querySelector("[data-meridian-avatar]") : null;
  const life=avatar && node.parentElement?.querySelector("[data-meridian-plinth] strong");
  const r=avatar && life ? (() => {
    const a=avatar.getBoundingClientRect(), b=life.getBoundingClientRect();
    const x=Math.min(a.left,b.left),y=Math.min(a.top,b.top);
    return new DOMRect(x,y,Math.max(a.right,b.right)-x,Math.max(a.bottom,b.bottom)-y);
  })() : (node.querySelector("[data-fan-face]") ?? node).getBoundingClientRect();
  if(!r.width||!r.height||r.top>=innerHeight||r.bottom<0||r.right<=0||r.left>=innerWidth)return;
  const x=Math.max(1,r.left-pad),y=Math.max(1,r.top-pad);
  return {left:x,top:y,width:Math.min(innerWidth-1,r.right+pad)-x,height:Math.min(innerHeight-1,r.bottom+pad)-y};
}

function find(selector?:string) {
  if (!selector) return;
  const nodes=Array.from(document.querySelectorAll(selector));
  const hovering = nodes.find(n=>n.matches('[data-tableau-depth="0"]') && windowFor(n));
  if (hovering) return hovering;
  const active=nodes.find(n=>n.matches('[data-raised],[data-latched],:focus-visible'));
  if(active && windowFor(active))return active;
  return nodes.find(n=>windowFor(n));
}

type Props={ cue:string;seconds:number;primary?:string;secondary?:string;timeline?:TimedFocus[] };
export function LessonSpotlight({cue,seconds,primary:action,secondary,timeline}:Props) {
  const label=useId().replace(/[^A-Za-z0-9_-]/g,"");
  const clock: Record<string,CueTiming>=guideTimings;
  const beat=timedBeat(clock[cue],seconds,timeline ?? (action ? [] : beats[cue] ?? []));
  const fallback=action ?? target[cue];
  const primary=beat?.selector ?? fallback;
  const count=beat?.count??1;
  const root=useRef<SVGSVGElement>(null);
  useLayoutEffect(()=>{
    const svg=root.current;
    const shell=document.querySelector(".game-shell");
    if(!svg||!shell||!primary)return;
    const pool=svg.querySelectorAll<SVGPathElement>("[data-hole]");
    const rims=svg.querySelectorAll<SVGPathElement>(".rim");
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
      const rim=rims[index-1];
      let current:Element|undefined, surface:HTMLCanvasElement|null=null;
      let detach:(()=>void)|undefined, observed:string|undefined;
      const draw=(d:string)=>{
        mark(pool[index],d);
        if(rim)mark(rim,current?.matches("[data-guided-hand],[data-guided-motion]")?"":d);
      };
      const clear=()=>{
        detach?.();
        detach=undefined;
        if(rim){current?.removeAttribute("data-guided-slab");current?.removeAttribute("data-guided-hand");current?.removeAttribute("data-guided-motion");}
        current=undefined;
        surface=null;
        observed=undefined;
      };
      const update=(node?:Element)=>{
        const key=node?.getAttribute("data-scene-key")??undefined;
        const canvas=key ? node?.closest('[data-field-renderer="webgl"]')
          ?.querySelector<HTMLCanvasElement>("[data-field-paint] canvas:not([data-terrain-bridge])")??null : null;
        if(node===current && canvas===surface && key===observed && detach)return;
        if (node !== current || canvas!==surface || key!==observed) clear();
        current=node;
        surface=canvas;
        observed=key;
        if(!node||!key||!canvas){
          if (rim && node instanceof HTMLElement && node.matches("[data-hand-departure],[data-tableau-ref],[data-slam-ref],[data-zone-cue-ref]")) {
            node.setAttribute("data-guided-motion","");
            draw(handOutline(node));
            return;
          }
          const print=node?.matches("[data-fan-entry]") ? node.querySelector<HTMLElement>("[data-fan-face]") : null;
          if(rim && print)node?.setAttribute("data-guided-hand","");
          if(print)draw(handOutline(print));
          else draw(rectangle(node?windowFor(node):undefined,node?.matches(".ms, [data-meridian-avatar]") ? 1000:8));
          return;
        }
        draw("");
        const pad=Math.max(2.5,Math.min(7,innerHeight*.0037));
        let box=canvas.getBoundingClientRect();
        const measure=new ResizeObserver(()=>{box=canvas.getBoundingClientRect();});
        measure.observe(canvas);
        const stop=followSlab(canvas,key,quad=>{
          if(!node.isConnected)return;
          if(rim && !node.hasAttribute("data-guided-slab"))node.setAttribute("data-guided-slab","");
          draw(slabOutline(quad,box,pad));
        });
        detach=()=>{stop();measure.disconnect();};
      };
      return {update,clear};
    }
    const focus=Array.from(rims,(_,i)=>channel(i+1)),context=channel(rims.length+1);
    let previous:Element|undefined;
    function paint() {
      const activeMenu = (cue==="commander" || cue==="C6") && find('[data-command-gallery] button[data-playable]');
      const motion = count===1 && (primary?.includes("data-fan-entry") || primary?.includes("tableau-ref"))
        ? find("[data-hand-departure], [data-slam-ref], [data-zone-cue-ref]") : undefined;
      const anchor=activeMenu || motion || find(primary) || find(fallback);
      const lesson=shell!.querySelector(".live-lesson");
      const open=document.querySelector('dialog:modal, .lesson-help:popover-open, .game-menu[open], [data-dragging="true"], [data-compact-table] [data-meridian-sheet]:not([hidden])');
      if(!anchor||!lesson||open) {
        svg!.style.visibility="hidden";
        focus.forEach(slot=>slot.update());context.update();return;
      }
      svg!.style.visibility="visible";
      svg!.dataset.guideAnchor=anchor.getAttribute("data-fan-entry") || anchor.getAttribute("data-testid") ||
        anchor.getAttribute("data-card-ref") || cue;
      const box=windowFor(anchor);
      if(box && previous!==anchor){
        previous=anchor;
        svg!.style.setProperty("--glow-x",(box.left+box.width/2)+"px");
        svg!.style.setProperty("--glow-y",(box.top+box.height/2)+"px");
        svg!.querySelectorAll(".shade,.rim,.release").forEach(el=>el.getAnimations().forEach(effect=>{
          effect.currentTime=0;
          effect.play();
        }));
      }
      mark(pool[0],rectangle(windowFor(lesson,0),0));
      const anchors=count===1?[anchor]:Array.from(document.querySelectorAll(primary))
        .filter(node=>windowFor(node)).slice(0,count);
      focus.forEach((slot,i)=>slot.update(anchors[i]));
      context.update(find(secondary));
    }
    let until=0,frame=0;
    function tick() {
      frame=0;
      paint();
      if(performance.now()<until)frame=requestAnimationFrame(tick);
    }
    function schedule(){
      until=performance.now()+750;
      if(!frame)frame=requestAnimationFrame(tick);
    }
    // Follow fan lifts, rotations and focus, then stop. Ignore WebGL
    // animation attributes and the SVG itself to keep idle cost bounded.
    const resize=new ResizeObserver(schedule);
    resize.observe(shell);
    const changes=new MutationObserver(schedule);
    changes.observe(shell,{childList:true,subtree:true,attributes:true,
      attributeFilter:["data-tableau-depth","data-slam-ref","data-hand-departure","data-flight-ref","data-fan-entry","data-raised","data-latched","data-dragging","data-combat-choice","data-field-renderer","data-scene-key","open","hidden"]});
    const events=["resize","focusin","scroll","transitionrun","pointerover","toggle","pointerup"];
    for(const event of events) window.addEventListener(event,schedule,true);
    paint();
    schedule();
    return ()=>{
      cancelAnimationFrame(frame);
      focus.forEach(slot=>slot.clear());context.clear();
      resize.disconnect();
      changes.disconnect();
      for(const event of events)window.removeEventListener(event,schedule,true);
    };
  },[primary,secondary,cue,fallback,count]);
  if(!primary)return null;
  return createPortal(<svg className="guide-light" ref={root} aria-hidden="true" focusable="false">
    <defs><mask id={"cut-"+label} maskUnits="userSpaceOnUse" width="100%" height="100%" x="0" y="0">
      <rect width="100%" height="100%" fill="white"/>
      <circle className="release" r="155vmax" fill="black"/>
      <path fill="black" data-hole="coach"/>
      {[1,2,3,4].map(i=><path key={i} fill="black" data-hole="target"/>)}
      <path fill="black" data-hole="context"/>
    </mask></defs>
    <rect className="shade" width="100%" height="100%" mask={"url(#cut-"+label+")"}/>
    <path className="rim"/>{[2,3,4].map(i=><path key={i} className="rim extra-rim"/>)}
  </svg>, document.body);
}
