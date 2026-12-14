import {useEffect,useRef,useState} from "react";
import type {ProjectedView} from "../../protocol";
import {Narration} from "../Narration";
import {LessonSpotlight} from "../gameplay/LessonSpotlight";
import {complete} from "../TutorialHub";
import {order,topics,startPosition,preparePosition,remember,kenrith,puzzles,type Topic} from "./positions";
import {scene,type Chapter} from "./useChapter";
import lines from "./script.json";
import "./board.css";

const colors=["white","blue","black","red","green"] as const;
const symbols=["w","u","b","r","g"];
type Color=typeof colors[number];

function selector(focus:string|undefined,view:ProjectedView) {
  if(!focus)return undefined;
  if(focus==="cmd")return '[data-testid="zone-A-command"]';
  if(focus==="A"||focus==="B")return '[data-seat-target="'+focus+'"]';
  if(focus==="stack")return '[data-tableau-ref], [data-testid="stack-panel"] [data-stack-ref]';
  if(focus.startsWith("hand:"))return '[data-fan-entry][aria-label^="'+focus.slice(5)+'"]';
  const {ref}=scene(view);
  const id=ref(focus)??ref(focus,"B");
  return id?'[data-scene-key][data-card-ref="'+CSS.escape(id)+'"]':undefined;
}
export function BoardGuide({chapter,view,guestId,onExit,onGame,winner,finished,blocked,menu,draft,review}:{
 chapter:Chapter;view:ProjectedView;guestId:string;onExit:()=>void;onGame?:(id:string,roomId?:string)=>void;
 winner?:string|null;finished:boolean;blocked?:boolean;menu?:string;draft?:string;review:boolean;
}) {
 const {topic,step,waiting,next,hint,setHint,held,hold,retryCue}=chapter;
 const [color,setColor]=useState<Color>();
 const [seen,setSeen]=useState<Set<Color>>(new Set());
 const [elapsed,setTime]=useState(0);
 const [preview,setPreview]=useState(false);
 const [busy,setBusy]=useState(false);
 const run=useRef<AbortController|null>(null);
 useEffect(()=>()=>run.current?.abort(),[]);
 const won=finished && winner==="A";
 const done=won||!step;
 useEffect(()=>{
    if(!topic||!done)return;
    remember(guestId,topic);
    if(topic==="response")complete(guestId,"board");
 },[done,guestId,topic]);
 const after=topic?order[order.indexOf(topic)+1]:undefined;
 useEffect(()=>{
    if(!after)return;
    const id=setTimeout(()=>preparePosition(after),450);
    return ()=>clearTimeout(id);
 },[after]);
 if(!topic)return null;
 const group=puzzles.includes(topic)?"Puzzle "+(puzzles.indexOf(topic)+1)+" / 3":"Kenrith · "+(kenrith.indexOf(topic)+1)+" / 4";
 function exit(hash:string){onExit();window.location.hash=hash;}
 async function launch(key:Topic){
   if(run.current)return;
   if(!onGame){exit("/tutorials/board");return;}
   const abort=new AbortController();
   run.current=abort;setBusy(true);setHint("");
   try{
     const game=await startPosition(key,abort.signal);
     if(!abort.signal.aborted)onGame(game.game_id,game.room_id);
   }catch(e){if(!abort.signal.aborted)setHint(e instanceof Error?e.message:"Couldn’t load this position.");}
   finally{run.current=null;setBusy(false);}
 }
 const end=finished||done||blocked;
 const decision=view.decision;
 const extra=waiting&&decision&&decision.kind!=="priority"&&decision.kind!=="combat.attackers";
 const jace=step?.cue==="K7";
 const jaceRef=scene(view).ref("Jace Beleren");
 const cue=end||waiting?undefined:step?.cue==="wheel"?color??"wheel"
   :jace&&review?"K9":jace&&(draft===jaceRef||menu===jaceRef)?"K8":retryCue?"F3":step?.cue;
 const words=cue?lines[cue]:undefined;
 const task=extra?decision.kind==="combat.damage"?"Assign two damage to the blocking Bear and three to Seat B. Confirm the split.":decision.ctx.operation==="copy_stack_item"?"Keep Hellkite Punisher as the target. Confirm the copy."
   :decision.kind==="battle.enter_protector"?"Choose Seat B as protector."
   :decision.kind==="semantic.search"?(step?.source==="Invasion of Zendikar"?"Choose a basic Plains for your hand.":"Choose two basic lands to put onto the battlefield tapped.")
   :"Complete the highlighted choice to continue."
   :waiting?"Watch the battlefield as the game advances.":chapter.attackWindow?"Moving to declare attackers…":step?.task;
 const subtitle=blocked?"Practice paused":finished&&!won?"Try another line":done?"Chapter complete":words?.[0]??step?.title??topics[topic][0];
 const message=blocked?"An opponent could not complete the next action. Retry from the saved position.":
    finished&&!won?"Return to the position and try the suggested response.":
    won?(topic==="response"?"You waited until the life was paid, saved your blocker and attacked for the win.":"You copied Lightning Bolt before it resolved and cleared the way for lethal damage."):
    done?"You’ve completed "+topics[topic][0]+". Replay this position or continue to the next chapter.":
    waiting?step?.wait==="win"?"Watch your attack connect.":extra?"The rules need your decision.":scene(view).stack.length?"Players can respond before the top item resolves.":"Follow the active player and phase bar.":
    words?.[1]??step?.body??step?.task;
 const wheel=step?.cue==="wheel";
 const focus=extra?'[data-testid="contextual-decision"]':waiting?(scene(view).stack.length?"stack":""):
    review?'[data-ability="review"] [data-testid="submit-choice"]':
    jace&&draft===jaceRef?'[data-seat-target="A"]':jace&&menu===jaceRef?'[data-ability="picker"] .ability-options button:nth-child(2)':
    draft&&step?.target==="Lightning Bolt"?"stack":draft&&step?.target?step.target:step?.focus;
 const primary=focus?.startsWith("[")?focus:selector(focus,view);
 return <aside aria-label="Board lesson" className="live-lesson academy-guide" data-lesson-cue={cue} data-chapter={topic}>
   <div><small>{group}</small><h2>{subtitle}</h2>
    <div className="academy-tools"><button onClick={()=>exit("/tutorials/board")}>Chapters</button>
    <button disabled={busy} onClick={()=>void launch(topic)}>Retry</button></div></div>
   <p className="lesson-body" tabIndex={0}>{message}</p>
   <div className="academy-action">
     {hint?<span role="alert">{hint}</span>:!end&&<strong role="status">{task}</strong>}
     {end?<div>
       {done&&after&&<button disabled={busy} onClick={()=>void launch(after)}>{busy?"Preparing…":puzzles.includes(after)?"Next puzzle":"Next chapter"}</button>}
       <button onClick={()=>exit("/tutorials/gameplay")}>Lessons</button><button onClick={()=>exit("")}>Home</button>
     </div>:!waiting&&<>
       {step?.quiz?.map(([label,answer,feedback])=><button key={label} onClick={()=>answer?next():setHint(feedback)}>{label}</button>)}
       {!step?.move&&!step?.quiz&&!wheel&&step?.cue!=="E3b"&&<button onClick={next}>Continue</button>}
       {step?.source==="Lightning Bolt"&&<button aria-pressed={held} onClick={()=>{hold(!held);setHint("");}}>{held?"Holding priority · Cancel":"Hold priority"}</button>}
       {step?.cue==="E3b"&&<><button aria-pressed={preview} onClick={()=>setPreview(!preview)}>Preview tap</button><button onClick={next}>Keep ready</button>
        {preview&&<span>One mana now leaves the Angel tapped and unable to block.</span>}</>}
     </>}
   </div>
   <Narration cue={cue} onTime={setTime} fallback="auto"/>
   {wheel&&!end&&<section className="academy-wheel" aria-label="Colors of mana">
     <div className="academy-orbit">{colors.map((name,i)=><button key={name} aria-label={name} aria-pressed={name===color} data-seen={seen.has(name)}
       onClick={()=>{setColor(name);setSeen(new Set([...seen,name]));}}><i className={"ms ms-"+symbols[i]} aria-hidden="true"/></button>)}
       <span>{seen.size} / 5</span></div>
     <div><small>COLORS OF MANA</small><h2>{color?lines[color][0]:"Explore the wheel"}</h2>
     <p>{color?lines[color][1]:"Select each symbol to hear what that color brings to a deck."}</p>
     <button disabled={seen.size!==5} onClick={next}>Continue</button></div>
   </section>}
   {!end&&!wheel&&primary&&<LessonSpotlight cue={cue??"board"} primary={primary} seconds={elapsed}
     timeline={cue==="K13"?[{word:"protect it",selector:'[data-seat-target="B"]'},{word:"control it",selector:selector("Invasion of Zendikar",view)!}]:
       cue==="K10"?[{word:"main phase",selector:'[data-testid="phase-rail"] [aria-current="step"]'},{word:"empty stack",selector:'[data-testid="stack-panel"], [data-testid="phase-rail"] [aria-current="step"]'}]:
       cue==="H2"?[{word:"opponent",selector:'[data-seat-target="B"]'}]:
       cue==="K2"?[{word:"creatures",selector:selector("Runeclaw Bear",view)!}]:
       cue==="K3"?[{word:"Sol Ring",selector:selector("Sol Ring",view)!},{word:"Equipment",selector:selector("Bonesplitter",view)!}]:
       cue==="K4"?[{word:"Saga",selector:selector("hand:The Birth of Meletis",view)!}]:
       cue==="E2"?[{word:"flying",selector:selector("Wind Drake",view)!},{word:"reach",selector:selector("Giant Spider",view)!}]:
       cue==="E3"?[{word:"Raging Goblin",selector:selector("Raging Goblin",view)!},{word:"Serra Angel",selector:selector("Serra Angel",view)!}]:
       cue==="H1"?[{word:"life total",selector:'[data-seat-target="A"]'},{word:"flyer",selector:selector("Hellkite Punisher",view)!}]:undefined}/>}
 </aside>;
}
