import {useEffect, useId, useLayoutEffect, useRef, useState} from "react";
import type {LegalAction} from "../../generated/protocol";
import type {ProjectedView} from "../../protocol";
import {record} from "../../choices";
import {ManaText} from "../../ManaText";
import {complete} from "../TutorialHub";
import {startPosition,preparePosition} from "../board/positions";
import {instructions, type LessonCue} from "./guideText";
import {Narration} from "../Narration";
import {LessonSpotlight} from "./LessonSpotlight";
import "./liveLesson.css";

type Kind = "duel" | "table";
type Stage = "keep" | "land" | "tap" | "elves" | "bear" | "commander" | "resolve"
  | "combat" | "attack" | "end" | "block" | "complete" | "upkeep" | "draw"
  | "opponent" | "secondDraw" | "ready" | "survived" | "defender" | "cleanup" | "haste"
  | "trigger" | "bonus" | "trample" | "damage";
type Milestone = {stage:Stage; round:number};

// A narrated automatic beat has a genuine decision behind it. Wait for its
// recording (or the accessible text fallback) before sending that one pass.
const beats:Partial<Record<Stage,LessonCue>> = {
  upkeep:"A4",draw:"A5",secondDraw:"C1draw",opponent:"C1",ready:"C1b",survived:"C9",defender:"C10",
  cleanup:"C11",trigger:"D6",bonus:"D7",trample:"D8",
};

function milestone(view: ProjectedView | null, round:number, kind?:Kind): Milestone | undefined {
  const decision = view?.decision;
  if (!decision || decision.actor !== "A") return;
  const step = decision.ctx.lesson_step;
  const turn=record(view?.state.turn);
  const result = (stage: Stage) => ({stage,round});
  if (step === "complete") return result("complete");
  if (decision.kind === "mulligan.declare") return result("keep");
  if (decision.kind === "combat.attackers" && step === "attack") return result("attack");
  if (decision.kind === "combat.blockers" && step === "block") return result("block");
  if (decision.kind === "combat.damage" && step === "damage") return result("damage");
  if (decision.kind !== "priority") return;
  if (step === "pass") {
    if (turn.active==="B" && round===1) return result("opponent");
    if (turn.active!=="A" || turn.phase!=="beginning") return;
    if (round===1 && (turn.step==="upkeep" || turn.step==="draw")) return result(turn.step);
    if (round===2 && turn.step==="draw") return result("secondDraw");
    if (round===2 && turn.step==="upkeep") return result("ready");
    if (kind==="duel" && round===4 && turn.step==="upkeep") return result("cleanup");
  }
  if (step === "resolve" || step === "land" || step === "tap" || step === "elves" || step === "bear" ||
      step === "commander" || step === "combat" || step === "end" || step === "survived" ||
      step === "defender" || step === "haste" || step === "trigger" || step === "bonus" || step === "trample")
    return result(step);
}

export function useLiveLesson(kind: Kind|undefined, view: ProjectedView|null, gameId: string) {
  const [read, setRead] = useState(0);
  const [readingGoreclaw, readGoreclaw] = useState(false);
  const [payByHand, setManual] = useState(false);
  const [feedback, explain] = useState("");
  const [continued, setContinued] = useState(() => {
    try {return sessionStorage.getItem("np:lesson:free:" + gameId) === "1";} catch {return false;}
  });
  const [last, setLast] = useState<Milestone>();
  const [heard, setHeard] = useState<ReadonlySet<string>>(new Set());
  const turn = record(view?.state.turn);
  const first = turn.active==="A" && turn.seq===1;
  const round = Math.ceil(Number(turn.seq ?? 0) / (kind==="table"?4:2));
  const student = (kind==="table" || kind==="duel") && view?.principal==="pilot:A";
  const enabled = student && !continued;
  const now = enabled ? milestone(view,round,kind) : undefined;
  const stage = now?.stage;
  useLayoutEffect(()=>{
    if (!student) {setLast(undefined);return;}
    if (now && (!last || now.stage!==last.stage || now.round!==last.round)) setLast(now);
  },[student,now,last]);
  const opening = enabled && stage==="keep";
  const inspect = opening && read < 2;
  const manual = enabled && first && payByHand;
  const beat = stage==="resolve" && round===1 ? "B5" : stage && beats[stage];
  const automaticPass = enabled && view?.decision?.kind === "priority" &&
    ((!stage && view.decision.ctx.lesson_step==="pass") || stage==="resolve" || !!beat) &&
    (!beat || heard.has(beat));
  const instructionGate = (stage === "haste" && !heard.has("D2")) ||
    (stage === "attack" && round===4 && !heard.has("D5a"));
  const passLabel = stage === "end" ? "End turn" : stage === "combat" ? "Combat" : undefined;
  function examine(name: string) {
    if (!inspect) return;
    const expected = read===0 ? "Forest" : "Llanowar Elves";
    if(name===expected) {setRead(read+1);explain("");return;}
    explain(name==="Runeclaw Bear" ? "Runeclaw Bear costs two mana, one of them green. Find "+expected+"." :
      "That’s "+name+". Find "+expected+" to continue.");
  }
  function finish() {
    try {sessionStorage.setItem("np:lesson:free:" + gameId,"1");} catch { /* In-memory state still works. */ }
    setContinued(true);
  }
  const heardCue=(id:string)=>setHeard(done=>done.has(id)?done:new Set([...done,id]));
  return {kind,enabled,opening,first,inspect,read,examine,feedback,manual,toggle:()=>setManual(old=>!old),
    readingGoreclaw,readGoreclaw,automaticPass,passLabel,stage,now,last,finish,heard,heardCue,instructionGate};
}

export function useGuidedPass(view: ProjectedView | null,
  act: (action: LegalAction, choices: Record<string, never>, automatic: boolean) => void, enabled: boolean) {
  const action=useRef(act);
  useLayoutEffect(()=>{action.current=act;},[act]);
  const decision=view?.decision;
  const offers=decision?.legal_actions.filter(row=>row.action!=="concede");
  const pass=offers?.length===1 && offers[0].action==="pass" ? offers[0] : undefined;
  const latest=useRef(pass);
  useLayoutEffect(()=>{latest.current=pass;},[pass]);
  const stage=decision?.ctx.lesson_step;
  const id=decision?.id;
  const eligible=enabled && !!pass;
  useEffect(()=>{
    if (!eligible) return;
    const timer=window.setTimeout(()=>{
      if(latest.current) action.current(latest.current,{},true);
    },stage==="resolve"?820:stage==="pass"?260:350);
    return ()=>window.clearTimeout(timer);
  }, [eligible,stage,id]);
}

type Lesson=ReturnType<typeof useLiveLesson>;
type Prompt={cue?:LessonCue; stage:string; task:string; primary?:string; title?:string; subtitle?:string};
const attackConfirm='[data-meridian-attack-actions] [data-testid="submit-choice"]';
const blockConfirm='[data-meridian-block-controls] [data-testid="submit-choice"]';
const seatB='[data-seat-target="B"]';
const attacker='[data-seat="A"] [data-combat-choice="available"]';

function instruction(lesson:Lesson, assignedCount:number, aiming:boolean, blockPick:boolean, inspector?:string): Prompt {
  const now=lesson.now ?? lesson.last;
  if (!now) return {stage:"between",task:"Getting the table ready…"};
  const {round,stage}=now;
  const item=(cue:LessonCue,guide:string,task:string,primary?:string):Prompt=>({cue,stage:guide,task,primary});
  const auto=(cue:LessonCue,task:string)=>item(cue,"between",task);
  switch(stage) {
    case "keep": return lesson.read===0 ? item(lesson.kind==="table"?"A1pod":"A1","forest","Select a highlighted Forest once to read it.")
      : lesson.read===1 ? item("A2","elf","Select Llanowar Elves once. It stays in your hand.")
      : item("A3","keep","Choose Keep this hand.");
    case "upkeep": return item("A4","pass","Follow the phase bar. We’ll pass automatically.");
    case "draw": return item("A5","pass",lesson.kind==="table"?"Watch your draw from the library.":"The starting player skips the first draw.");
    case "land": return round===1 ? item("B1","land","Drag a Forest onto the table, or select it twice.")
      : round===2 ? item("C2","land","Play your second Forest.")
      : round===3 ? item("C5b","land","Play your third Forest.")
      : item("D1","land","Play your fourth Forest.");
    case "tap": return lesson.manual ? item("B3","tap","Double-click your Forest on the battlefield.")
      : item("B2","auto","Switch off Auto-mana.");
    case "elves": return item("B4","cast","Cast Llanowar Elves from your hand.");
    case "resolve": return round===1 ? auto("B5","Watch the spell on the stack. We’ll pass for you.")
      : {stage:"between",title:"On the stack",task:"Watch the spell resolve automatically."};
    case "opponent":return auto("C1","Follow the phase bar.");
    case "secondDraw":return auto("C1draw","Watch the draw. Main 1 follows automatically.");
    case "ready":return auto("C1b","Find the untapped Llanowar Elves.");
    case "bear":return item("C2b","bear","Cast Runeclaw Bear. Auto-mana will use both Forests.");
    case "commander":return item("C6","commander","Open Cmd and cast Goreclaw.");
    case "combat":return item(round===2?"C3":round===3?"C7":"D4","combat","Choose Combat.",round===3?'[data-testid="action-pass"]':undefined);
    case "attack":{
      if(round===4 && !lesson.heard.has("D5a")) return item("D5a","preview","Compare 4/3 with 3/3 before committing.");
      const cue=round===4?"D5b":round===3?"C7":(aiming||assignedCount)?"C4":"C3";
      if(aiming)return item(cue,"attack",round===4&&assignedCount===1?"Select the other attacker, then choose Seat B.":"Choose Seat B’s portrait as the defender.",seatB);
      if(assignedCount>=(round===4?2:1))return item(cue,"attack",round===4?"Confirm both attackers.":"Confirm your attacker.",attackConfirm);
      if(round===4) return item(cue,"attack",assignedCount?"Select the other attacker, then Seat B.":"Select Goreclaw, then Seat B.",assignedCount?attacker+'[aria-label*="Gigantic Big Bear"]':undefined);
      return item(cue,"attack",round===2?"Select Llanowar Elves.":"Select Runeclaw Bear.",attacker);
    }
    case "end":return item(round===1?"B6":round===2?"C5":"C8","end","Choose End turn.");
    case "block":return assignedCount ? item("C8b","block","Confirm the block.",blockConfirm)
      :blockPick?item("C8b","block","Select the attacking Goblin Piker.",'[data-seat="B"] [data-combat-choice="available"]')
      :item("C8b","block","Select Goreclaw to block.");
    case "survived":return auto("C9","One more damage would be lethal. The red 1 returns to 3 at cleanup.");
    case "defender":return auto("C10","Find the new 3/3 blocker.");
    case "cleanup":return auto("C11","Goreclaw survived. Its damage is gone.");
    case "haste":
      if(lesson.heard.has("D2"))return item("D3","haste","Cast Gigantic Big Bear for {3}{G}{G}.");
      if(lesson.heard.has("D1b") && (lesson.readingGoreclaw || inspector?.startsWith("Goreclaw")))return item("D2","discount","Read Goreclaw’s first ability.");
      return item("D1b","inspect","Hover over or select Goreclaw on the battlefield.");
    case "trigger":return auto("D6","Find Goreclaw’s triggered ability on the stack.");
    case "bonus":return auto("D7","Find the two creatures with trample.");
    case "trample":return auto("D8","Goreclaw can deal 3 to the blocker and 2 to Seat B.");
    case "damage":return {stage:"damage",title:"Assign damage",subtitle:"Goreclaw deals 3 to the Bugbear and 2 to Seat B. Gigantic Big Bear deals 11 to Seat B.",
      task:"Confirm the suggested damage split.",primary:'.damage-assignments'};
    case "complete":return item(round===4?"D9":"C9","complete","Choose what to do next.",'.lesson-complete [data-next-tutorial]');
  }
}
export function LiveLesson({lesson,onGame,blocked,assigned,assignedCount,choosingDefender,choosingBlock,inspecting,guestId,onExit}:{
  lesson:Lesson;onGame?:(id:string,roomId?:string)=>void;blocked?:boolean;assigned:boolean;assignedCount?:number;choosingDefender?:boolean;
  choosingBlock:boolean;inspecting?:string;guestId:string;onExit:()=>void;
}) {
  const [folded,fold]=useState(false);
  const help=useId();
  useLayoutEffect(()=>{
    if(lesson.stage==="haste" && !lesson.heard.has("D2") && inspecting?.startsWith("Goreclaw"))
      lesson.readGoreclaw(true);
  },[lesson.stage,lesson.heard,lesson.readGoreclaw,inspecting]);
  const prompt=instruction(lesson,assignedCount??Number(assigned),!!choosingDefender,choosingBlock,inspecting);
  const {cue,stage:step,task,primary}=prompt;
  const [watchingCombat, watch] = useState(false);
  useLayoutEffect(() => {
    if (!cue || !["C5","C8","C9","D9"].includes(cue) || document.hidden ||
        matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const field = document.querySelector('[data-field-renderer="webgl"]');
    if (!field) return;
    let frame = 0;
    const start = performance.now();
    watch(true);
    function check() {
      const elapsed = performance.now() - start;
      const playing = field?.querySelector('canvas[data-card-strike]:not([data-card-strike="settled"]), canvas[data-resolution], canvas[data-turning]');
      if (elapsed < 240 || (playing && elapsed < 2600)) frame = requestAnimationFrame(check);
      else watch(false);
    }
    frame = requestAnimationFrame(check);
    return () => {cancelAnimationFrame(frame);watch(false);};
  }, [cue]);
  const [elapsed, mark]=useState(0);
  const title=cue ? instructions[cue][0] : prompt.title ?? "At the table";
  const body=cue ? instructions[cue][1] : prompt.subtitle ?? "The next step will appear here.";
  const speech=blocked || watchingCombat || (cue==="D1b" && lesson.heard.has(cue)) ? undefined : cue;
  const finished=step==="complete";
  useEffect(()=>{
    const id=setTimeout(()=>preparePosition("types"),1800);
    return ()=>clearTimeout(id);
  },[]);
  const [opening,open]=useState(false);
  const [error,report]=useState("");
  const request=useRef<AbortController|null>(null);
  useEffect(()=>()=>request.current?.abort(),[]);
  useEffect(()=>{
    if(finished)complete(guestId,lesson.kind==="duel"?"gameplay":"four-seat");
  },[finished,guestId,lesson.kind]);
  async function nextLesson(){
    if(!onGame){finish("tutorials/board");return;}
    if(request.current)return;
    const job=new AbortController();
    request.current=job;open(true);report("");
    try {
      const next=await startPosition("types",job.signal);
      if(!job.signal.aborted)onGame(next.game_id,next.room_id);
    } catch {if(!job.signal.aborted)report("Couldn’t open Kenrith. Try again.");}
    finally {request.current=null;open(false);}
  }
  function finish(destination?:"tutorials"|"tutorials/board") {
    lesson.finish();
    if(destination){onExit();window.location.hash="/"+destination;}
  }
  return <aside aria-label="Lesson" data-lesson-cue={cue} className="live-lesson" data-guide={step} data-folded={folded||undefined}>
    <div><small>{lesson.kind==="duel"?"Guided duel":"Four-player lesson"}</small><h2>{title}</h2></div>
    {!folded && <p className="lesson-body" tabIndex={0}><ManaText text={body}/></p>}
    <div id={help} className="lesson-help" popover="auto">
      <h2>{title}</h2>
      <p><ManaText text={body}/></p>
      <button type="button" popoverTarget={help} popoverTargetAction="hide">Back to the table</button>
    </div>
    {finished ? <div className="lesson-complete">
      <button type="button" disabled={opening} onClick={()=>finish()}>Continue playing</button>
      <button type="button" data-next-tutorial="" disabled={opening} onClick={()=>void nextLesson()}>{opening?"Preparing Kenrith…":"Next tutorial"}</button>
      {error&&<span role="alert">{error}</span>}
      <button type="button" onClick={()=>finish("tutorials")}>Return to tutorials</button>
    </div> : <strong role="status"><ManaText text={blocked ? "An opponent needs help. Return to practice from the game menu." : !lesson.now ? "Watch the table. No action needed." : lesson.inspect && lesson.feedback || task}/></strong>}
    <div className="lesson-buttons">
      <Narration cue={speech} onTime={mark} onComplete={lesson.instructionGate || (lesson.stage && beats[lesson.stage]) || cue==="B5"
        ? lesson.heardCue : undefined} fallback="auto"/>
      <button type="button" className="lesson-explain" popoverTarget={help}>Explain</button>
      <button type="button" className="lesson-fold" aria-expanded={!folded} onClick={()=>fold(!folded)}>{folded?"Explain":"Less"}</button>
    </div>
    {!blocked && !folded && lesson.now && !watchingCombat &&
      <LessonSpotlight cue={cue??step} seconds={elapsed} primary={primary}/>}
  </aside>;
}
