import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { ReviewTable } from "./AuditGame";
import { auditExamples } from "./auditExamples";
import { allCases, animationFrames, reviewBase, shortList, type MotionCase } from "./animationCases";
import { canonicalEntryId, entryCaption } from "./entryCases";
import { playerMotionCue } from "./playerMotionCases";
import { type Preset, presets } from "../motion/figureCatalog";
import type { SeatEmote } from "../motion/seatAvatarMotion";
import { worldIds, worlds, type World } from "../scene/worlds";
import { getMix, setMix, subscribeMix, type Mix } from "../audio/mix";
import { warmScore, mapRecording } from "../audio/scorePreload";
import { validRecording } from "../audio/recordedScore";
import { reviewCardsReady } from "./fixtureRoster";
import logo from "../../../../docs/design/tabletop-ui-v2/null-mark.svg";
import styles from "./animationReview.module.css";

const index = new Map(allCases.map(row => [row.id, row]));
const categories = ["Highlights", "Cards", "Entries", "Effects", "Players", "All"] as const;
type Category = typeof categories[number];
type Mode = "loading" | "ready" | "playing" | "ended" | "unavailable";

function readRoute() {
  const search = new URLSearchParams(window.location.hash.slice(1));
  const entry = index.get(canonicalEntryId(search.get("id") ?? "")) ?? index.get("card/battle")!;
  const map = worldIds.find(w => w === search.get("world")) ?? "forge";
  return { entry, map };
}

function Mixer() {
  const mix = useSyncExternalStore(subscribeMix, getMix);
  const levels: [keyof Omit<Mix,"muted">,string][] = [
    ["master", "Master"], ["music", "Music"], ["ambience","Ambience"], ["cards","Cards"],
    ["combat","Combat"], ["spells","Spells"], ["voices","Characters"],
  ];
  return <details className={styles.mix} data-animation-audio="">
    <summary>{mix.muted ? "Muted" : "Audio · " + mix.master + "%"}</summary>
    <div>{levels.map(([channel,label]) => <label key={channel}>{label}
      <input type="range" min="0" max="100" value={mix[channel]}
        onChange={e=>setMix({[channel]:Number(e.target.value)})}/><output>{mix[channel]}</output>
    </label>)}<button type="button" onClick={()=>setMix({muted:!mix.muted})}>{mix.muted ? "Unmute" : "Mute"}</button></div>
  </details>;
}

function framesFor(item: MotionCase) {
  const capture = auditExamples["scene/dungeon"].project("Normal",false,7);
  return animationFrames(item, reviewBase(capture.view));
}

export default function AnimationReview() {
  if (!reviewCardsReady) return <main className={styles.problem}>
    <h1>Prepare the local card collection</h1>
    <p>Run the interaction table exporter described in docs/testing/interaction-coverage.md,
      then restart Vite. The prepared animations.html file can also open directly.</p>
  </main>;
  return <Studio />;
}

function Studio() {
  const [{entry, map}, setRoute] = useState(readRoute);
  const [category,setCategory]=useState<Category>(()=>location.hash ? entry.kind : "Highlights");
  const [query,search]=useState("");
  const [group,filter]=useState("");
  const [loop,repeat]=useState(false);
  const [mode,setMode]=useState<Mode>("loading");
  const [pass,bump]=useState(0);
  const [changed,setChanged]=useState(false);
  const [emotes,setEmotes]=useState<readonly SeatEmote[]>([]);
  const [copied,showCopy]=useState(false);
  const [expanded,expand]=useState(false);
  const [error,setError]=useState("");
  const stage=useRef<HTMLDivElement>(null);
  const tasks=useRef<number[]>([]);
  const release=useRef<(() => void)|undefined>(undefined);
  const runner=useRef<(()=>void)|undefined>(undefined);
  const armed=useRef(false);
  const looping=useRef(false);
  looping.current=loop;
  const entries=useMemo(()=>category==="Highlights" ? shortList :
    allCases.filter(x=>category==="All"||category===x.kind),[category]);
  const groups=useMemo(()=>Array.from(new Set(entries.map(r=>r.group))),[entries]);
  const matches=useMemo(()=>entries.filter(x=>(!group||x.group===group) &&
    query.trim().toLowerCase().split(/\s+/).every(q=>(x.title+" "+x.id+" "+x.group).replaceAll("_"," ").toLowerCase().includes(q))),
    [entries,query,group]);
  const [before,after]=useMemo(()=>framesFor(entry),[entry]);
  const position=matches.findIndex(x=>x.id===entry.id);
  const resetKey=[map,entry.id,pass].join(":");
  const score=mapRecording(map);
  function clear() {
    for(const timer of tasks.current) clearTimeout(timer);
    tasks.current=[];
    release.current?.();release.current=undefined;
  }
  function later(task:()=>void,ms:number){tasks.current.push(window.setTimeout(task,ms));}
  const reset=useCallback(()=>{
    clear();setEmotes([]);setChanged(false);bump(n=>n+1);setMode("loading");setError("");showCopy(false);
  },[]);
  function select(item:MotionCase, world:World=map, auto=true) {
    armed.current=auto;
    const params=new URLSearchParams({id:item.id,world});
    window.history.replaceState(null,"","#"+params.toString());
    setRoute({entry:item,map:world});expand(false);
    reset();
  }
  function step(delta:number) {
    if(!matches.length)return;
    select(matches[(Math.max(0,position)+delta+matches.length)%matches.length]);
  }
  function play() {
    clear();setError("");armed.current=false;
    if(changed || mode==="ended" || mode==="playing") {
      armed.current=true;reset();return;
    }
    const canvas=stage.current?.querySelector<HTMLCanvasElement>("[data-field-paint] canvas");
    if(!canvas){setError("WebGL is unavailable. Enable hardware acceleration to play the 3D scene.");setMode("unavailable");return;}
    setMode("playing");
    if(entry.figure) {
      release.current=playerMotionCue(entry.id,"A",canvas);
      if (presets.includes(entry.gesture as Preset)) {
        setEmotes([{id:resetKey+"-"+Date.now(),seat:"A",preset:entry.gesture as Preset,
          captionUntil:performance.now()+entry.durationMs}]);
      }
    } else setChanged(true);
    later(()=>{
      setMode("ended");
      if(looping.current) later(()=>{if(looping.current)runner.current?.();},550);
    }, entry.durationMs);
  }
  runner.current=play;
  useEffect(()=>{
    document.documentElement.setAttribute("data-local-review","");
    document.title="Animation studio · Null Priority";
    function route() {
      const next=readRoute();setRoute(next);setCategory(next.entry.kind);filter("");search("");
      armed.current=false;reset();
    }
    window.addEventListener("hashchange",route);
    return ()=>{ window.removeEventListener("hashchange",route); clear();document.documentElement.removeAttribute("data-local-review"); };
  },[reset]);
  useEffect(()=>{
    warmScore(map);
    let cancel=false, count=0;
    const check=()=>{
      if(cancel)return;
      const main=stage.current?.querySelector<HTMLElement>("[data-audit-ready]");
      const programs = main?.querySelector<HTMLCanvasElement>("[data-field-paint] canvas")?.dataset.motionPrograms;
      // The canvas persists across case switches. Allow first-time GPU
      // preparation to finish before a queued demo can start.
      if(main?.dataset.auditReady==="webgl" && (programs==="ready" || programs==="fallback" || count>36)) {
        later(()=>{if(cancel)return;setMode("ready");if(armed.current)later(()=>runner.current?.(),180);},180);
        return;
      }
      if(++count>220 || (count>45 && main?.dataset.auditReady==="dom")) {
        setMode("unavailable");setError("The 3D renderer could not start. Check WebGL or retry in another browser.");return;
      }
      later(check,85);
    };
    later(check,100);
    return ()=>{cancel=true;clear();};
  },[resetKey,map]);
  useEffect(()=>{
    function keydown(e:KeyboardEvent) {
      if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||e.repeat||!(e.target instanceof HTMLElement)||
        e.target.closest("input,textarea,select,button,[contenteditable],dialog"))return;
      if(e.key==="ArrowRight"||e.key==="ArrowLeft"){e.preventDefault();step(e.key==="ArrowRight"?1:-1);}
      else if(e.code==="Space"&&mode!=="loading"){e.preventDefault();play();}
    }
    window.addEventListener("keydown",keydown);return ()=>window.removeEventListener("keydown",keydown);
  });
  const title = entry.kind==="Players"? entry.group+" · "+entry.title:entry.title;
  return <div className={styles.root} data-animation-state={mode} data-animation-id={entry.id} data-animation-audio="">
    <header className={styles.bar}>
      <button className={styles.open} onClick={()=>expand(!expanded)} aria-expanded={expanded}>Browse</button>
      <div className={styles.brand}><img src={logo} alt=""/><span>Null Priority</span></div>
      <div className={styles.title}><small>{entry.kind} · {entry.kind === "Entries" ? entryCaption(before,entry.key) : entry.group}</small><h1>{title}</h1></div>
      <div className={styles.controls}>
        <button type="button" title="Previous animation" aria-label="Previous animation" disabled={!matches.length} onClick={()=>step(-1)}>‹</button>
        <button type="button" className={styles.play} data-testid="play-animation" onClick={play}
          disabled={mode==="loading"||mode==="unavailable"}>{mode==="playing"?"Restart":mode==="ended"?"Replay":"Play"}</button>
        <button type="button" title="Next animation" aria-label="Next animation" disabled={!matches.length} onClick={()=>step(1)}>›</button>
        <button type="button" onClick={()=>{armed.current=false;reset();}}>Reset</button>
        <label className={styles.loop}><input type="checkbox" checked={loop} onChange={e=>repeat(e.target.checked)}/> Loop</label>
        <Mixer/>
      </div>
    </header>
    <aside className={styles.sidebar} data-open={expanded||undefined}>
      <p className={styles.kicker}>Animation studio</p>
      <input type="search" placeholder="Find a movement…" value={query} onChange={e=>search(e.target.value)}
        aria-label="Search animations"/>
      <div className={styles.tabs}>{categories.map(c=>
        <button key={c} onClick={()=>{setCategory(c);filter("");search("");}} aria-pressed={c===category}>{c}</button>)}</div>
      <select value={group} onChange={e=>filter(e.target.value)} aria-label="Animation group">
        <option value="">All groups</option>{groups.map(g=><option key={g}>{g}</option>)}
      </select>
      <span className={styles.count}>{matches.length} animations</span>
      <div className={styles.list}>
        {matches.map(x=><button key={x.id} type="button" data-animation-case={x.id}
          onClick={()=>select(x)} aria-current={entry===x?"true":undefined}>
          <span>{x.title}</span><small>{x.group}</small>
        </button>)}
        {!matches.length && <p>No matches. Try a different group or keyword.</p>}
      </div>
      <div className={styles.world}>
        <label>Table<select value={map} onChange={e=>select(entry,e.target.value as World,false)}>
          {worldIds.map(w=><option key={w} value={w}>{worlds[w].name}</option>)}
        </select></label>
        {validRecording(score,map)&&<small>♪ {score.title}</small>}
        <button type="button" onClick={async()=>{
          const address=new URL(location.href);address.hash=new URLSearchParams({id:entry.id,world:map}).toString();
          try{await navigator.clipboard.writeText(address.href);showCopy(true);}catch{window.prompt("Animation link",address.href);}
        }}>{copied?"Link copied":"Copy animation link"}</button>
      </div>
    </aside>
    <div ref={stage} className={styles.stage}>
      <ReviewTable scene motion resetKey={resetKey} view={changed?after:before}
        figure={entry.figure} effects={entry.effects} arrival={entry.arrival ?? "neutral"} world={map} emotes={emotes} id={entry.id}/>
      <div className={styles.playhead} key={resetKey} aria-hidden="true" style={{
        animationDuration: entry.durationMs+"ms",animationName:mode==="playing"?styles.progress:"none",
      }} />
      {error&&<div className={styles.problem} role="alert">{error}</div>}
    </div>
    <footer><span role="status">{mode==="loading"?"Loading table…":mode==="ready"?"Ready":mode==="playing"?"Playing":mode==="ended"?"Finished":"Unavailable"}</span>
      <span>Local replay · No game commands</span><span>← → Browse · Space to play</span></footer>
  </div>;
}
