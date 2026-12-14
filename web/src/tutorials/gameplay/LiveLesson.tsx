import {useEffect, useId, useLayoutEffect, useState} from "react";
import type {LegalAction} from "../../generated/protocol";
import type {ProjectedView} from "../../protocol";
import {list,record} from "../../choices";
import {ManaText} from "../../ManaText";
import {complete} from "../TutorialHub";
import { instructions, type LessonCue } from "./guideText";
import { Narration } from "../Narration";
import { LessonSpotlight } from "./LessonSpotlight";
import "./liveLesson.css";

type Kind = "duel" | "table";
type Stage = "keep" | "land" | "tap" | "elves" | "bear" | "commander" | "resolve"
  | "combat" | "attack" | "end" | "block" | "complete" | "upkeep" | "draw";
type Milestone = {stage:Stage; first:boolean; round:number; spell:string};

function milestone(view: ProjectedView | null, first:boolean, round:number): Milestone | undefined {
  const decision = view?.decision;
  if (!decision || decision.actor !== "A") return;
  const step = decision.ctx.lesson_step;
  const turn=record(view?.state.turn);
  const result = (stage: Stage, spell="") => ({stage, first, round, spell});
  if (step === "complete") return result("complete");
  if (decision.kind === "mulligan.declare") return result("keep");
  if (decision.kind === "combat.attackers" && step === "attack") return result("attack");
  if (decision.kind === "combat.blockers" && step === "block") return result("block");
  if (decision.kind !== "priority") return;
  if (step === "pass" && first && turn.phase==="beginning" && (turn.step==="upkeep" || turn.step==="draw")) {
    return result(turn.step);
  }
  if (step === "resolve") return result(step, String(record(list(view?.state.stack)[0]).n ?? "your spell"));
  if (step === "land" || step === "tap" || step === "elves" || step === "bear" ||
      step === "commander" || step === "combat" || step === "end") return result(step);
}

export function useLiveLesson(kind: Kind|undefined, view: ProjectedView|null, gameId: string) {
  const [read, setRead] = useState(0);
  const [payByHand, setManual] = useState(false);
  const [feedback, explain] = useState("");
  const [continued, setContinued] = useState(() => {
    try {return sessionStorage.getItem("np:lesson:free:" + gameId) === "1";} catch {return false;}
  });
  const [last, setLast] = useState<Milestone>();
  const turn = record(view?.state.turn);
  const first = turn.active==="A" && turn.seq===1;
  const round = Math.ceil(Number(turn.seq ?? 0) / (kind==="table"?4:2));
  const student = !!kind && view?.principal==="pilot:A";
  const enabled = student && !continued;
  const now = enabled ? milestone(view,first,round) : undefined;
  const stage = now?.stage;
  // Received priority packets often last just a frame. Remember the last
  // user decision, not each automated response, phase change or stack item.
  useLayoutEffect(()=>{
    if (!student) { setLast(undefined); return; }
    if (now && (!last || now.stage!==last.stage || now.round!==last.round || now.spell!==last.spell)) setLast(now);
  },[student,now,last]);
  const opening = enabled && stage==="keep";
  const inspect = opening && read < 2;
  const manual = enabled && first && payByHand;
  const automaticPass = enabled && view?.decision?.kind === "priority" &&
    ((!stage && view.decision.ctx.lesson_step==="pass") || stage==="resolve");
  const passLabel = stage === "end" ? "End turn" : stage === "combat" ? "Combat"
    : stage === "resolve" ? "Resolve" : stage === "draw" || stage === "upkeep" ? "Pass priority" : undefined;
  function examine(name: string) {
    if (!inspect) return;
    const expected = read===0 ? "Forest" : "Llanowar Elves";
    if(name===expected) {setRead(read+1);explain("");return;}
    explain(name==="Runeclaw Bear" ? "Runeclaw Bear costs two mana, one of them green. Find "+expected+"." :
      "That’s "+name+". Find "+expected+" to continue.");
  }
  function finish() {
    try { sessionStorage.setItem("np:lesson:free:" + gameId,"1"); } catch { /* In-memory state still works. */ }
    setContinued(true);
  }
  return {kind,enabled,opening,first,inspect,read,examine,feedback,manual,toggle:()=>setManual(old=>!old),
    automaticPass,passLabel,stage,now,last,finish};
}

// Empty main phases may request a manual response. Honor that boundary
// with a single real pass only when the lesson has no other legal play.
export function useGuidedPass(view: ProjectedView | null,
  act: (action: LegalAction, choices: Record<string, never>, automatic: boolean) => void, enabled: boolean) {
  useEffect(() => {
    if (!enabled || !view?.decision) return;
    const offers = view.decision.legal_actions.filter(action => action.action !== "concede");
    if (offers.length !== 1 || offers[0].action !== "pass") return;
    if (view.decision.ctx.lesson_step !== "resolve") {
      act(offers[0], {}, true);
      return;
    }
    const timer = window.setTimeout(() => act(offers[0], {}, true), 1100);
    return () => window.clearTimeout(timer);
  }, [enabled, view, act]);
}

type Lesson = ReturnType<typeof useLiveLesson>;
function instruction(lesson: Lesson, assigned:boolean, choosingBlock:boolean): LessonCue {
  const {stage,now,last,kind}=lesson;
  if (!now) {
    if (last?.stage === "end") return "between";
    if (last?.stage === "attack" || last?.stage==="block") return "after";
    if (last?.stage === "combat") return "begin";
    // Do not flash the previous command as a new instruction while the
    // other seats have priority. Only the stable end-turn cue is spoken.
    return last ? instruction({...lesson,now:last,stage:last.stage},assigned,choosingBlock) : "wait";
  }
  switch (stage) {
    case "keep": return lesson.read===0 ? kind==="table" ? "inspectPod":"inspect" : lesson.read===1 ? "elf":"keep";
    case "upkeep": return "upkeep";
    case "draw": return kind==="table" ? "drawPod":"draw";
    case "land": return now.first ? "land" : now.round===2 ? "land2":"land3";
    case "tap": return lesson.manual ? "tap":"auto";
    case "elves": return "elves";
    case "bear": return "bear";
    case "commander": return "commander";
    case "resolve": return now.round===1 ? "resolve":now.round===2 ? "bearStack":"commanderStack";
    case "combat": return now.round===2 ? "combat2":"combat3";
    case "attack": return assigned ? "confirmAttack":now.round===3 ? "attack3":kind==="table" ? "attackPod":"attack2";
    case "end": return now.first ? "firstEnd":now.round===2 ? "end2":"end3";
    case "block": return assigned ? "confirmBlock":choosingBlock ? "pickGoblin":"block";
    case "complete": return "complete";
    default: return "wait";
  }
}

export function LiveLesson({lesson,blocked,assigned,choosingBlock,guestId,onExit}:{
  lesson:Lesson;blocked?:boolean;assigned:boolean;choosingBlock:boolean;guestId:string;onExit:()=>void;
}) {
  const [folded,fold]=useState(false);
  const help=useId();
  const prompt=instruction(lesson,assigned,choosingBlock);
  const [watchingCombat, watch] = useState(false);
  useLayoutEffect(() => {
    if (!["complete", "end2", "end3"].includes(prompt) || document.hidden ||
        matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const field = document.querySelector('[data-field-renderer="webgl"]');
    if (!field) return;
    // Only the lesson text and spotlight wait. All game controls and
    // priority decisions remain on the real server clock.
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
    return () => { cancelAnimationFrame(frame); watch(false); };
  }, [prompt]);
  const id = watchingCombat ? "after" : prompt;
  const [title,body,task,step]=instructions[id];
  const [elapsed, mark]=useState(0);
  const speech = blocked || folded || watchingCombat || lesson.stage==="resolve" || (!lesson.now && id!=="between") ? undefined : id;
  const waiting = !lesson.now && step!=="between";
  const finished = step==="complete";
  function finish(exit:boolean) {
    complete(guestId,"gameplay");
    lesson.finish();
    if (exit) {window.location.hash="/tutorials";onExit();}
  }
  return <aside aria-label="Lesson" data-lesson-cue={id} className="live-lesson" data-guide={step} data-folded={folded||undefined}>
    <div><small>{lesson.kind==="duel"?"Guided duel":"Four-player lesson"}</small><h2>{title}</h2></div>
    {!folded && <p className="lesson-body"><ManaText text={body}/></p>}
    <div key={id} id={help} className="lesson-help" popover="auto">
      <h2>{title}</h2>
      <p><ManaText text={body}/></p>
      <button type="button" popoverTarget={help} popoverTargetAction="hide">Back to the table</button>
    </div>
    {finished ? <div className="lesson-complete">
      <button type="button" onClick={()=>finish(false)}>Continue playing</button>
      <button type="button" onClick={()=>finish(true)}>Return to tutorials</button>
    </div> : <strong role="status"><ManaText text={blocked ? "An opponent needs help. Return to practice from the game menu." : waiting ? "Waiting for the other players. No action needed." : lesson.inspect && lesson.feedback || task}/></strong>}
    <div className="lesson-buttons">
      <Narration cue={speech} onTime={mark}/>
      <button type="button" className="lesson-explain" popoverTarget={help}>Explain</button>
      <button type="button" className="lesson-fold" aria-expanded={!folded} onClick={()=>fold(!folded)}>{folded?"Explain":"Less"}</button>
    </div>
    {!blocked && !folded && !waiting && !watchingCombat && <LessonSpotlight cue={id} seconds={elapsed}/>}
  </aside>;
}
