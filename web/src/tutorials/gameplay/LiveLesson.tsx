import {useState} from "react";
import type {ProjectedView} from "../../protocol";
import {list,record} from "../../choices";
import {ManaText} from "../../ManaText";
import "./liveLesson.css";

type Kind = "duel" | "table";
export function useLiveLesson(kind: Kind|undefined, view: ProjectedView|null) {
  const [read, setRead] = useState(0);
  const [manual,setManual] = useState(false);
  const [feedback, explain] = useState("");
  const decision = view?.decision;
  const turn = record(view?.state.turn);
  const enabled = !!kind && view?.principal==="pilot:A";
  const opening = enabled && decision?.kind==="mulligan.declare";
  const first = enabled && turn.active==="A" && turn.seq===1;
  const inspect = opening && read < 2;
  function examine(name: string) {
    if (!inspect) return;
    const expected = read===0 ? "Forest" : "Llanowar Elves";
    if(name===expected) {setRead(read+1);explain("");return;}
    explain(name==="Runeclaw Bear" ? "Runeclaw Bear needs two mana, one of them green. Look for "+expected+"." :
      "That’s "+name+". Find "+expected+" to continue.");
  }
  return {kind,enabled,opening,first,inspect,read,examine,feedback,manual,toggle:()=>setManual(old=>!old)};
}

type Lesson = ReturnType<typeof useLiveLesson>;
type Cue = [string,string,string,string?];
function guidance(lesson: Lesson,view:ProjectedView, manual:boolean): Cue {
  const turn = record(view.state.turn);
  const me = record(record(view.state.players).A);
  const stack = list(view.state.stack);
  const field = list(me.bf).map(record);
  const decision = view.decision;
  const options = decision?.legal_actions ?? [];
  const target = decision?.kind;
  if (lesson.opening) {
    if (!lesson.read) return ["Meet your hand",
      lesson.kind==="table" ? "You’re Seat A. Your three opponents sit across the top. Everyone starts at 40 life. Be the last player remaining to win." :
        "You’re Seat A at the bottom. Each player starts at 40 life. Reduce your opponent’s life to zero to win. The cards along the bottom are your hand.",
      "Click a Forest once to inspect it. You won’t play it yet.", "forest"];
    if (lesson.read===1) return ["Match the cost",
      "You normally play one land each turn. A Forest can tap to make one green mana {G}. The same symbol above Llanowar Elves is its casting cost.",
      "Click Llanowar Elves once to inspect it. It stays in your hand.", "elf"];
    return ["Keep your seven",
      "A Forest can pay for your Elves on turn one. The next two Forests give you land plays on later turns. A mulligan would redraw the hand, so it’s off in this lesson.",
      "Choose Keep this hand. The first turn starts with upkeep.", "keep"];
  }
  if (!decision) return [lesson.kind==="table"?"Around the table":"Priority",
    "Priority is the chance to act. Each player can respond before a spell resolves. Your practice opponents pass automatically.",
    "Watch the highlighted phase above. You’ll get the next available decision."];
  if (target==="combat.attackers") return ["Declare attackers",
    "Power is the first number on a creature. Its toughness is the second. Attacking usually taps it, so keep a blocker if an opponent might attack you.",
    lesson.kind==="table"?"Select a ready attacker, choose an opponent’s portrait, then confirm.":"Select your attackers and confirm, or choose No Attacks."];
  if (target==="combat.blockers") return ["Choose blockers",
    "An unblocked attacker damages you. A blocker fights it instead. Both normally deal damage equal to their power at the same time.",
    "Select an untapped creature, then the attacker it should block. Confirm your blocks."];
  if (target==="cleanup.discard") return ["Cleanup","You normally keep up to seven cards as your turn ends. Discards go to your graveyard.",
    "Choose the requested number of cards and confirm."];
  if (target!=="priority") return ["Make a choice","The current effect needs a decision before play can continue.",
    "Read the highlighted choices and confirm your selection."];
  if (stack.length && record(stack[0]).ctl !== "A" && options.some(a=>a.action==="cast")) return [
    "Respond or wait?", "An instant can go on top of this spell and resolve first. Giant Growth protects a creature for one turn. If no one is in danger, save it.",
    "Click the spell to check its details, then choose Resolve to let it take effect.","pass"];
  if (stack.length) return ["The stack",
    "The stack holds spells and abilities waiting to take effect. Each player can respond. When everyone passes in a row, the top item resolves first.",
    "Choose Resolve to pass priority on the top item. Watch where the card goes.", "pass"];
  if (lesson.first && turn.phase==="beginning") {
    if(turn.step==="draw") return ["Draw step",lesson.kind==="duel"?
      "In a duel the starting player skips the first draw. There’s still a draw step.":"In multiplayer the starting player draws a card too. Your library is your face-down deck.",
      "Choose Pass priority to reach your first main phase.","pass"];
    return ["Upkeep","A turn begins with untap, upkeep and draw. Untap makes tapped cards ready. Priority means you can act now. Passing gives the next player a chance.",
      "Choose Pass priority to go to the draw step.","pass"];
  }
  if (lesson.first && turn.phase==="precombat_main") {
    if (!field.length) return ["Play a land",
      "Playable cards in your hand are highlighted. A land enters the battlefield directly, without using the stack. You may play one land this turn.",
      "Drag a Forest onto the table, or click it once to select it and again to play it.","land"];
    if (!field.some(card=>card.n==="Llanowar Elves")) {
      if (options.some(action=>action.action==="cast")) return ["Spend your mana",
        "The Forest turned sideways. You have {G} in your mana pool. Casting spends that mana and puts a spell on the stack.",
        "Drag Llanowar Elves onto the table, or click it twice to cast it.","cast"];
      if (!manual) return ["Make mana yourself",
        "Auto-mana normally taps lands for you when you cast. We’ll pay by hand once so you can see how a Forest works.",
        "Choose Auto-mana on the top bar to switch to Manual mana.","auto"];
      return ["Tap your Forest",
        "A permanent stays on the battlefield. Your Forest is upright, so it’s ready. Tapping turns it sideways and adds one green mana {G}.",
        "Double-click the Forest in your Lands row. One click only inspects it.","tap"];
    }
    return ["Your first creature",
      "The Elves are a 1/1 creature. They can block now. Summoning sickness means they can’t attack or tap for mana until your next turn unless they gain haste.",
      "Choose End turn. When you untap, the Forest and the Elves can each make {G}.","end"];
  }
  if (turn.active!=="A") {
    if (options.some(a=>a.action==="cast")) return [lesson.kind==="table"?"Watch the other players":"Your opponent’s turn",
      "An instant can be cast on someone else’s turn. You have a response available. Consider saving it until an opponent threatens a creature or attacks.",
      "Pass priority once, or choose Pass until my turn. You can cancel that shortcut."];
    return ["Your opponent’s turn", "You can block with untapped creatures, even ones you just cast. Drag cards sideways to arrange your hand. R shuffles only your hand display.",
      "Watch the phase bar. You’ll pass automatically when there’s nothing to do."];
  }
  if (turn.phase==="combat") return ["Combat damage",
    "Damage equal to a creature’s toughness normally kills it. A dying creature goes to its owner’s graveyard. Damage clears during cleanup.",
    "You may respond with an instant or pass priority."];
  if (turn.phase==="precombat_main" || turn.phase==="postcombat_main") {
    if (options.some(a=>a.action==="play_land")) return ["Build your battlefield",
      "Untapped lands can pay for spells. Your Elves can now tap for mana too. The {1} on Runeclaw Bear can be paid with any mana. The {G} must be green.",
      "Play a land, then look at your highlighted cards. Auto-mana can pay the cost for you."];
    if (list(me.hand).some(card=>record(card).n==="Runeclaw Bear" && options.some(a=>a.action==="cast" && a.card===record(card).id))) return [
      "Build a defense","Your opponent can play a 2/1 Goblin. Runeclaw Bear has 2 power and 2 toughness. It can block immediately, even though it can’t attack yet.",
      "Try casting Runeclaw Bear. You may choose another legal play instead."];
    return ["Plan your turn",
      "Your commander is in Cmd. Each previous cast from there adds {2} to its next cost. Deal 21 combat damage with one commander to defeat that opponent, or reduce their life to zero.",
      turn.phase==="precombat_main"?"Cast a spell or choose Combat. You can end the turn without attacking.":"Cast another spell if you like, then choose End turn."];
  }
  return ["Priority","Passing lets the next player act. With an empty stack, the game advances after everyone passes.",
    "Choose Pass priority or respond with a highlighted card."];
}

export function LiveLesson({lesson,view,manual,blocked}:{
  lesson:Lesson;view:ProjectedView;manual:boolean;blocked?:boolean;
}) {
  const [folded,fold]=useState(false);
  const [title,body,task,step]=guidance(lesson,view,manual);
  return <aside aria-label="Lesson" className="live-lesson" data-guide={step ?? "practice"} data-folded={folded||undefined}>
    <div><small>{lesson.kind==="duel"?"Guided duel":"Four-player lesson"}</small><h2>{title}</h2></div>
    {!folded && <p><ManaText text={body}/></p>}
    <strong role="status"><ManaText text={blocked ? "An opponent needs help. Return to practice from the game menu." : lesson.inspect && lesson.feedback || task}/></strong>
    <button type="button" aria-expanded={!folded} onClick={()=>fold(!folded)}>{folded?"Explain":"Less"}</button>
  </aside>;
}
