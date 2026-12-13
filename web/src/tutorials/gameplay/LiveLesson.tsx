import {useEffect, useLayoutEffect, useState} from "react";
import type {LegalAction} from "../../generated/protocol";
import type {ProjectedView} from "../../protocol";
import {list,record} from "../../choices";
import {ManaText} from "../../ManaText";
import {complete} from "../TutorialHub";
import "./liveLesson.css";

type Kind = "duel" | "table";
type Stage = "keep" | "land" | "tap" | "elves" | "bear" | "commander" | "resolve"
  | "combat" | "attack" | "end" | "block" | "complete" | "upkeep" | "draw";
type Cue = [title: string, body: string, task: string, guide?: string];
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
  const automaticPass = enabled && view?.decision?.kind === "priority" && !stage &&
    view.decision.ctx.lesson_step==="pass";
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
    if (offers.length === 1 && offers[0].action === "pass") act(offers[0], {}, true);
  }, [enabled, view, act]);
}

type Lesson = ReturnType<typeof useLiveLesson>;
function guidance(lesson: Lesson, assigned:boolean, choosingBlock:boolean): Cue {
  const {stage, now, last} = lesson;
  if(!now){
    if(last?.stage==="end") return ["Between turns",
      "Watch the phase bar as your turn finishes and the other players take theirs. Look for lands entering play and creatures appearing on the stack.",
      "No action needed. The game will stop for your next choice.", "between"];
    if(last?.stage==="attack" || last?.stage==="block") return ["After declarations",
      "A blocker and the attacker it blocks deal damage to each other. Unblocked attackers deal damage to the player they attacked.",
      "Watch the battlefield. The game will stop for your next choice.", "between"];
    if(last?.stage==="combat") return ["Beginning of combat",
      "Players get a chance to respond before attackers are declared. Your practice opponents pass automatically.",
      "Wait for your attacker to light up.", "between"];
    if(last) return guidance({...lesson,now:last,stage:last.stage},assigned,choosingBlock);
    return ["At the table",
      "Players take turns acting. The highlighted phase at the top shows where you are in the turn.",
      "No action needed. Watch for the next highlighted choice.", "between"];
  }
  if(stage==="keep"){
    if (!lesson.read) return ["Meet your hand",
      lesson.kind==="table" ? "You’re Seat A. The cards below are your hand. Three opponents sit across the top. Be the last player remaining to win." :
        "You’re Seat A at the bottom. Each player starts at 40 life. Bring your opponent to zero to win. The cards below are your hand.",
      "Click a Forest once to inspect it. You won’t play it yet.", "forest"];
    if (lesson.read===1) return ["Match the cost",
      "You normally play one land each turn. A Forest can make one green mana {G}. The same symbol above Llanowar Elves is its casting cost.",
      "Click Llanowar Elves once to inspect it. It stays in your hand.", "elf"];
    return ["Keep your seven",
      "One Forest can pay for your Elves. Two more give you land plays on later turns. A mulligan redraws your hand, so we’ve turned it off for this lesson.",
      "Choose Keep this hand. Then watch the phase bar above.", "keep"];
  }
  if(stage==="upkeep") return ["Upkeep","First you untap your cards, then comes upkeep. Priority is your chance to act. Passing gives the next player that chance.",
    "Choose Pass priority to go to the draw step.","pass"];
  if(stage==="draw") return ["Draw step", lesson.kind==="duel"?
    "In a duel, the starting player skips the first draw. There’s still a draw step.":"In multiplayer, the starting player draws a card too. Your library is your face-down deck.",
    "Choose Pass priority to reach your first main phase.","pass"];
  if(stage==="land") return now.first ? ["Play a land",
    "You’re in your first main phase. Playable cards in your hand are highlighted. You can play one land this turn. It goes straight onto the battlefield.",
    "Drag a Forest onto the table, or click to select it and click again to play it.","land"]
    : now.round===2 ? ["Your second land",
      "Your Forest untapped and you drew a card. Llanowar Elves can now tap for {G} or attack. Auto-mana is back on.",
      "Play another Forest. Two Forests can pay for Runeclaw Bear and keep the Elves ready.","land"]
    : ["Your third land","Lands stay on the battlefield, so every land play adds to what you can spend on later turns.",
      "Play a Forest. Three Forests plus the Elves can make four mana.","land"];
  if(stage==="tap") return !lesson.manual ? ["Make mana yourself",
    "Auto-mana normally taps lands for you when you cast. We’ll pay by hand once so you can see how a Forest works.",
    "Choose Auto-mana on the top bar to switch to Manual mana.","auto"]
    : ["Tap your Forest","A permanent stays on the battlefield. Your Forest is upright, so it’s ready. Tapping turns it sideways and adds {G}.",
      "Double-click your Forest in the Lands row. A single click only inspects it.","tap"];
  if(stage==="elves") return ["Spend your mana","Your Forest turned sideways. You have {G} in your mana pool. Casting spends that mana and puts a spell on the stack.",
    "Drag Llanowar Elves onto the table, or click it twice to cast it.","cast"];
  if(stage==="bear") return ["Build a defense","Runeclaw Bear costs {1}{G}. The number means one mana of any kind, and the tree means one green. Auto-mana pays both.",
    "Cast Runeclaw Bear from your hand. Save Giant Growth for later.","bear"];
  if(stage==="commander") return ["Your commander","Goreclaw begins in the command zone, marked Cmd. The first cast costs {3}{G}. Each previous cast from there adds {2} to the next one.",
    "Open Cmd, then choose Goreclaw. Auto-mana can use your Elves to help pay.","commander"];
  if(stage==="resolve") return ["The stack",
    "A spell waits on the stack while players respond. If everyone passes in a row, the top spell resolves and takes effect.",
    "Choose Resolve to pass priority. Watch "+now.spell+" enter the battlefield.", "pass"];
  if(stage==="combat") return ["Move to combat",now.round===2?
    "Your Bear can block, but summoning sickness keeps it from attacking this turn. The Elves have been yours since the turn began, so they can attack."
    : "Auto-mana tapped your Elves to cast Goreclaw. A tapped creature can’t attack. Your Bear is ready now.",
    "Choose Combat in the lower right to declare an attacker.", "combat"];
  if(stage==="attack") return ["Declare attackers",now.round===2 ?
    "Power is a creature’s first number. The Elves have 1 power. Seat B has no blockers, so the Elves can deal 1 damage. Attacking usually taps them." :
    "Toughness is the second number. If B’s 2/1 Goblin blocks your 2/2 Bear, each deals 2 damage. That’s enough to kill both. Keep Goreclaw ready.",
    assigned ? "The line points to Seat B. Choose Confirm 1 attacker." :
      "Select "+(now.round===2?"Llanowar Elves":"Runeclaw Bear")+" on your battlefield. It will be assigned to Seat B.", "attack"];
  if(stage==="end") return now.first ? ["Your first creature",
    "The swirl marks summoning sickness. Your Elves can block now, but can’t attack or tap for mana until your next turn unless they gain haste.",
    "Choose End turn. The game will pause at your next choice.","end"]
    : ["End your turn",now.round===2 ? "The Elves got through. Seat B lost 1 life. The Bear is still untapped and can block an attack on another player’s turn." :
      "Your Bear attacked and is tapped. Goreclaw can already block, even though it entered the battlefield this turn.",
      "Choose End turn. The game will stop when you have a choice.","end"];
  if(stage==="block") return ["Choose blockers",
    "Goblin Piker attacks for 2. Toughness is the second number. Goreclaw’s 3 toughness can absorb that hit, and its 4 power will defeat the Goblin.",
    assigned?"The line shows your block. Choose Confirm blockers.":choosingBlock?
      "Select the attacking Goblin Piker on Seat B’s battlefield." : "Select Goreclaw on your battlefield to start a block.", "block"];
  return ["Guided turns complete","A creature that dies goes to the graveyard. Damage on survivors clears at turn’s end. Continue with all legal moves or resume later from Practice.",
    "Your next move is yours.","complete"];
}

export function LiveLesson({lesson,blocked,assigned,choosingBlock,guestId,onExit}:{
  lesson:Lesson;blocked?:boolean;assigned:boolean;choosingBlock:boolean;guestId:string;onExit:()=>void;
}) {
  const [folded,fold]=useState(false);
  const [title,body,task,step]=guidance(lesson,assigned,choosingBlock);
  const finished = step==="complete";
  function finish(exit:boolean) {
    complete(guestId,"gameplay");
    lesson.finish();
    if (exit) {window.location.hash="/tutorials";onExit();}
  }
  return <aside aria-label="Lesson" className="live-lesson" data-guide={step} data-folded={folded||undefined}>
    <div><small>{lesson.kind==="duel"?"Guided duel":"Four-player lesson"}</small><h2>{title}</h2></div>
    {!folded && <p><ManaText text={body}/></p>}
    {finished ? <div className="lesson-complete">
      <button type="button" onClick={()=>finish(false)}>Continue playing</button>
      <button type="button" onClick={()=>finish(true)}>Return to tutorials</button>
    </div> : <strong role="status"><ManaText text={blocked ? "An opponent needs help. Return to practice from the game menu." : lesson.inspect && lesson.feedback || task}/></strong>}
    <button type="button" aria-expanded={!folded} onClick={()=>fold(!folded)}>{folded?"Explain":"Less"}</button>
  </aside>;
}
