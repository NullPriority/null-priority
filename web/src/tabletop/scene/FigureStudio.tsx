import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { Figure, Preset, SeatEmote } from "../motion/seatAvatarMotion";
import { availableFigures, gestures, presets, roster } from "../motion/figureCatalog";
import { FigureStage } from "./FigureStage";
import { Ensemble } from "./Ensemble";
import { reducedMotionQuery } from "../../reducedMotion";
import { Glyph } from "./FigureIcons";
import { figureDurations } from "./characters/motion";
import "../figure-studio.css";

type Props={current:Figure;figures:readonly Figure[];choose:(model:Figure)=>Promise<boolean>;close:()=>void};
const media=()=>reducedMotionQuery(window);
const number=(n:number)=>String(n).padStart(2,"0");

// Follow the rendered rows, including a centered short row and wraparound.
function shelfTarget(buttons: HTMLButtonElement[], current: HTMLButtonElement, key: string) {
  const index = buttons.indexOf(current);
  if (key === "ArrowLeft") return (index + buttons.length - 1) % buttons.length;
  if (key === "ArrowRight") return (index + 1) % buttons.length;
  const rows = Array.from(new Set(buttons.map(button => button.offsetTop)));
  const direction = key === "ArrowDown" ? 1 : -1;
  const next = rows[(rows.indexOf(current.offsetTop) + direction + rows.length) % rows.length];
  const center = (button: HTMLButtonElement) => button.offsetLeft + button.offsetWidth / 2;
  const x = center(current);
  const row = buttons.filter(button => button.offsetTop === next);
  return buttons.indexOf(row.reduce((a, b) => Math.abs(center(a) - x) <= Math.abs(center(b) - x) ? a : b));
}

function Instrument() {
  return <svg viewBox="0 0 400 400" className="np-instrument" aria-hidden="true">
    <circle r="183" cx="200" cy="200" opacity=".32"/>
    <circle r="178" cx="200" cy="200" opacity=".6"/>
    <circle r="161" cx="200" cy="200" opacity=".35"/>
    {Array.from({length:120},(_,i)=><path key={i} transform={"rotate("+i*3+" 200 200)"}
      opacity={i%5===0?.84:.52} d={"M200 26v"+(i%15===0?12:i%5===0?7:3)} />)}
    {Array.from({length:8},(_,i)=><g key={i} transform={"rotate("+i*45+" 200 200)"}>
      <path d="M200 10 205 19 200 27 195 19Z" fill="#091e21"/>
      <path d="M200 15 202 19 200 23 198 19Z" fill="currentColor"/>
    </g>)}
  </svg>;
}
function Brand() {
  return <div className="np-roster-brand"><svg viewBox="0 0 100 100" aria-hidden="true" fill="currentColor">
    <path d="M62 12A40 40 0 0 0 18 74L25 64A29 29 0 0 1 55 21Z M38 88A40 40 0 0 0 82 26L75 36A29 29 0 0 1 45 79Z M74 5H88L26 95H12Z"/>
  </svg>Null Priority</div>;
}
export function FigureChooser({current,choose,close,standalone=false,figures=availableFigures()}:Partial<Props>&{current:Figure;standalone?:boolean}){
  const [model,change]=useState<Figure>(figures.includes(current) ? current : figures[0]);
  const [all,together]=useState(()=>standalone && location.hash==="#cast");
  const [columns,layout]=useState(()=>innerWidth<980?3:5);
  const groupStage=useRef<HTMLDivElement>(null);
  const applyButton=useRef<HTMLButtonElement>(null);
  const choseFromCast=useRef(false);
  useLayoutEffect(()=>{
    if(all || !choseFromCast.current)return;
    choseFromCast.current=false;
    applyButton.current?.focus({preventScroll:true});
  },[all]);
  useEffect(()=>{
    const fit=()=>layout(innerWidth<980?3:5);
    window.addEventListener("resize",fit);
    return ()=>window.removeEventListener("resize",fit);
  },[]);
  const [pose,schedule]=useState<Preset|"hit">();
  const [emote,setEmote]=useState<SeatEmote>();
  const [busy,setBusy]=useState(false);
  const [problem,setProblem]=useState(false);
  const [reduce,reduceMotion]=useState(()=>media().matches);
  const [orientation,turn]=useState({yaw:0,tilt:0});
  const cursor=useRef<{x:number;y:number;yaw:number;tilt:number}|undefined>(undefined);
  const stage=useRef<HTMLDivElement>(null);
  const timer=useRef(0);
  const serial=useRef(0);
  const hitSide=useRef(1);
  const index=figures.indexOf(model);
  const {accent,name,line}=roster[model];
  const home=()=>turn({yaw:0,tilt:0});
  useEffect(()=>{
    const mq=media();
    const update=()=>{reduceMotion(mq.matches);schedule(undefined);setEmote(undefined);};
    mq.addEventListener("change",update);
    return ()=>{window.clearTimeout(timer.current);mq.removeEventListener("change",update);};
  },[]);
  function select(next:Figure){
    if(busy)return;
    window.clearTimeout(timer.current);
    choseFromCast.current=all;
    together(false);setProblem(false);setEmote(undefined);schedule(undefined);change(next);home();
    if(standalone)history.replaceState(null,"","#"+next);
  }
  function move(delta:number){select(figures[(index+delta+figures.length)%figures.length]);}
  function play(preset:Preset|"hit"){
    if(reduce)return;
    serial.current++;
    schedule(preset);
    if(preset==="hit") {
      hitSide.current*=-1;
      (all?groupStage:stage).current?.querySelector("canvas")?.dispatchEvent(new CustomEvent("meridian-card-contact",{
        detail:{seat:"A",direction:hitSide.current},
      }));
    } else setEmote({id:"rehearsal-"+serial.current,seat:"A",preset});
    window.clearTimeout(timer.current);
    timer.current=window.setTimeout(()=>schedule(undefined),figureDurations[preset]);
  }
  async function apply(){
    if(busy||!choose)return;
    setBusy(true);setProblem(false);
    try{ if(await choose(model))close?.(); else setProblem(true);}
    catch{setProblem(true);}finally{setBusy(false);}
  }
  function rotate(yaw:number,tilt:number){
    turn({yaw:Math.min(.66,Math.max(-.66,yaw)),tilt:Math.min(.23,Math.max(-.23,tilt))});
  }
  return <section className="figure-studio np-atelier" data-model={model} data-gallery={standalone||undefined} data-cast={all||undefined}
    style={{"--tint":accent} as CSSProperties} aria-label="Choose your figure">
    <header className="np-studio-top"><Brand/>
      <span className="np-studio-title">Figures</span>
      <button className="np-toggle" type="button" aria-pressed={all} disabled={busy} onClick={()=>{
        setEmote(undefined);schedule(undefined);
        window.clearTimeout(timer.current);
        if(standalone)history.replaceState(null,"","#"+(all?model:"cast"));
        together(!all);
      }}>{all?"Single figure":"All figures"}</button>
      {close && <button className="np-round" type="button" onClick={close} aria-label="Close figure preview"><Glyph name="close"/></button>}
    </header>
    <div className="np-workbench">
      {all ? <div className="np-ensemble" ref={groupStage} style={{"--columns":columns} as CSSProperties}>
        {figures.map(id=><button type="button" key={id} aria-label={roster[id].name} aria-pressed={id===model}
          disabled={busy} onClick={()=>select(id)}
          style={{"--ink":roster[id].accent} as CSSProperties}>
          <span>{roster[id].name}</span>
        </button>)}
        <div className="np-shared-canvas"><Ensemble figures={figures} columns={columns} emote={emote} motion={!reduce}/></div>
      </div> : <>
      <section className="np-cast" aria-label="Available figures">
        <div className="np-section-top"><span>Roster</span><small>{number(index+1)} / {figures.length}</small></div>
        <div className="np-shelf" onKeyDown={event=>{
          if (!(event.target instanceof HTMLButtonElement) ||
              !["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(event.key)) return;
          event.preventDefault();
          const buttons = Array.from(event.currentTarget.querySelectorAll("button"));
          const n = shelfTarget(buttons, event.target, event.key);
          select(figures[n]);
          buttons[n].focus();
        }}>
          {figures.map(id=><button key={id} className="np-bust" type="button" data-figure={id} aria-label={roster[id].name}
            aria-pressed={model===id} onClick={()=>select(id)} disabled={busy}
            style={{"--ink":roster[id].accent} as CSSProperties}>
              <img alt="" draggable={false} src={"/assets/figures/"+id+".webp"} />
              <span>{roster[id].name}</span>
          </button>)}
        </div>
      </section>
      <div className="np-hero">
        <div ref={stage} tabIndex={0} className="np-turntable" role="group"
          aria-label={"Rotate "+name+" with the arrow keys or drag. Home resets the view."}
          onKeyDown={e=>{
            if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Home"].includes(e.key))return;
            e.preventDefault();
            if(e.key==="Home")home();
            else rotate(orientation.yaw+(e.key==="ArrowLeft"?.12:e.key==="ArrowRight"?-.12:0),
              orientation.tilt+(e.key==="ArrowUp"?.08:e.key==="ArrowDown"?-.08:0));
          }}
          onPointerDown={e=>{
            if(!e.isPrimary||e.button!==0)return;
            e.currentTarget.setPointerCapture(e.pointerId);cursor.current={x:e.clientX,y:e.clientY,...orientation};
          }}
          onPointerMove={e=>{
            const drag=cursor.current;
            if(!drag||!e.currentTarget.hasPointerCapture(e.pointerId))return;
            rotate(drag.yaw+(drag.x-e.clientX)*.005,drag.tilt+(e.clientY-drag.y)*.003);
          }}
          onLostPointerCapture={()=>{cursor.current=undefined;}} onDoubleClick={home}>
          <Instrument/>
          <FigureStage model={model} emote={emote} motion={!reduce} {...orientation}/>
        </div>
        <button type="button" className="np-orbit" aria-label="Reset rotation" onClick={home}>
          <Glyph name={orientation.yaw||orientation.tilt?"reset":"orbit"}/>{orientation.yaw||orientation.tilt?"Reset view":"Drag to rotate"}
        </button>
        <div className="np-identity">
          <button type="button" className="np-round" aria-label="Previous figure" onClick={()=>move(-1)}><Glyph name="left"/></button>
          <div aria-live="polite"><h2>{name}</h2><p>{line}</p></div>
          <button type="button" className="np-round" aria-label="Next figure" onClick={()=>move(1)}><Glyph name="right"/></button>
        </div>
        {choose && <button ref={applyButton} type="button" className="np-apply" onClick={()=>void apply()} disabled={busy}>{busy?"Saving…":"Use figure"}</button>}
        {problem&&<small role="alert">Could not change figure. Try again.</small>}
      </div>
      </>}
      <section aria-label="Preview emotes" className="np-gesture-panel">
        <div className="np-section-top"><span>Emotes</span><small>{reduce?"Motion off":"Preview"}</small></div>
        <div className="np-gesture-list">
          {presets.map(id=><button key={id} type="button" className="np-gesture" data-current={pose===id||undefined} disabled={reduce} onClick={()=>play(id)}>
            <Glyph name={id}/><span>{gestures[id]}</span><i aria-hidden="true"/>
          </button>)}
        </div>
        <button type="button" className="np-hurt" data-current={pose==="hit"||undefined} disabled={reduce} onClick={()=>play("hit")}><Glyph name="hit"/>Take a hit</button>
      </section>
    </div>
  </section>;
}

export default function FigureStudio(props:Props){
  const modal=useRef<HTMLDialogElement>(null);
  useLayoutEffect(()=>{
    const node=modal.current!;
    node.showModal();
    return ()=>node.close();
  },[]);
  return <dialog ref={modal} className="np-figure-dialog" aria-label="Figure preview"
    onCancel={e=>{e.preventDefault();props.close();}} onKeyDown={e=>e.stopPropagation()}
    onClick={e=>{if(e.target===e.currentTarget)props.close();}}>
    <FigureChooser {...props}/>
  </dialog>;
}
