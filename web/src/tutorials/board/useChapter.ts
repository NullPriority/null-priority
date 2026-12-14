import { useEffect, useRef, useState } from "react";
import { list,record,type ChoiceValues } from "../../choices";
import type { LegalAction } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import type { Topic } from "./positions";
import {plans, type Step} from "./steps";

export function targetRefs(choices:ChoiceValues){
  const data=choices.targets??choices.target_groups;
  return Array.isArray(data)?data:Object.values(record(data)).flatMap(list);
}
export function scene(view:ProjectedView|null) {
  const turn=record(view?.state.turn);
  const players=record(view?.state.players);
  const stack=list(view?.state.stack).map(record);
  const cards=["A","B"].flatMap(seat=>{
    const player=record(players[seat]);
    return ["hand","bf","cmd"].flatMap(zone=>list(player[zone]).map(value=>({...record(value),seat,zone})));
  });
  function ref(name:string,seat="A",zone="bf"){
    if(name==="A"||name==="B")return name;
    const row=cards.find(c=>c.seat===seat && c.zone===zone && String(record(c).n).startsWith(name));
    return row ? String(record(row).id) : undefined;
  }
  const onStack=(name:string)=>stack.find(c=>String(c.n??c.label).includes(name));
  return {turn,stack,ref,onStack};
}

export function waitingFor(step:Step,view:ProjectedView|null) {
  const {turn,stack,onStack,ref}=scene(view);
  const kind=view?.decision?.kind;
  if(step.wait==="win")return true;
  if(step.wait==="reply")return !onStack(step.cue==="G3"?"Unsummon":"Hatred") || !kind;
  if(step.wait==="dragon")return !onStack("Lightning Bolt") || !kind;
  if(step.wait==="main")return turn.active!=="A"||!kind||
    (turn.phase!=="precombat_main" && !(step.move==="attack" && turn.phase==="combat"));
  if(step.wait==="combat")return turn.step!=="end_combat" && turn.phase!=="postcombat_main" && turn.phase!=="ending" && turn.active==="A";
  if(step.wait==="resolved"||step.wait==="draw")
    return !!stack.length || !kind || kind!=="priority" || (step.wait==="draw"&&!ref("Gigantic Big Bear","A","hand"));
  return false;
}

export function useChapter(topic:Topic|undefined,gameId:string,view:ProjectedView|null) {
  const key="np:chapter:v6:"+gameId;
  const [index,setIndex]=useState(()=>{try{return Number(sessionStorage.getItem(key))||0;}catch{return 0;}});
  const [held,hold]=useState(false);
  const [hint,setHint]=useState("");
  const [retryCue,setRetry]=useState(false);
  const steps=topic?plans[topic]:[];
  const step=steps[index];
  const waiting=!!step && waitingFor(step,view);
  const active=!!topic&&view?.principal==="pilot:A";
  function next(){
    const to=index+1;
    try { sessionStorage.setItem(key,String(to)); } catch { /* optional */ }
    setIndex(to);setHint("");setRetry(false);
  }
  const attackWindow=step?.move==="attack"&&view?.decision?.kind==="priority";
  const progress=active&&!!step&&(waiting||attackWindow);
  const passAllowed=progress && !(step?.wait==="dragon" && scene(view).stack.length);
  function check(action:LegalAction,choices:ChoiceValues,automatic:boolean) {
    if(!active || action.action==="concede")return true;
    const reject=(message:string)=>{setHint(message);return false;};
    if(!step)return reject("This chapter is complete. Choose the next chapter or retry.");
    if(view?.decision?.kind!=="priority" && !["attack","block"].includes(action.action)){
      if(topic==="copy" && view?.decision?.ctx.operation==="copy_stack_item"){
        const chosen=targetRefs(choices)[0];
        const ref=scene(view).ref("Hellkite Punisher","B");
        if(record(chosen).retain!==0 && (record(chosen).ref??chosen)!==ref)
          return reject("Keep Hellkite Punisher as the target. Both Bolts need to hit the same creature.");
      }
      if(topic==="types"&&view?.decision?.kind==="semantic.search"){
        const count=step.source==="Invasion of Zendikar"?1:2;
        if(list(choices.search_cards).length!==count)
          return reject(count===1?"Choose a basic Plains to put into your hand.":"Choose two basic lands for the Siege.");
      }
      if(topic==="keywords" && view?.decision?.kind==="combat.damage"){
        const bear=scene(view).ref("Runeclaw Bear");
        const split=list(choices.assignments).map(record).find(row=>row.source===bear && row.target==="B");
        if(split?.amount!==3)return reject("Assign two damage to the blocker and the other three to Seat B.");
      }
      if(view?.decision?.kind==="combat.attackers" && step.move!=="attack")
        return !Object.keys(record(choices.attackers)).length || reject("Choose No attacks to continue.");
      return true;
    }
    if(action.action==="pass"){
      if(passAllowed)return true;
      return reject(step.cue==="H3"?"Keep priority. Copy Lightning Bolt before it resolves.":"Finish the highlighted step before passing.");
    }
    if(waiting || !step.move)return reject(step.task);
    if(action.action!==step.move)return reject(step.task);
    const {ref,onStack}=scene(view);
    const names=(step.source??"").split("|");
    if(step.move==="attack"){
      const attackers=record(choices.attackers);
      const all=Object.keys(attackers).length===names.length&&names.every(n=>attackers[ref(n)??""]==="B");
      return all||reject(step.task);
    }
    if(step.move==="block"){
      const blocks=record(choices.blocks);
      const correct=Object.keys(blocks).length===1&&names.some(n=> {
        const victim=blocks[ref(n)??""];
        return !!victim && [victim].flat().includes(ref(step.target!,"B")??"");
      });
      return correct||reject(step.cue==="J1"?"Leave the Lions unblocked. Block the Piker with your Dreadmaw.":step.task);
    }
    if(!step.source)return reject(step.task);
    const expected=ref(step.source,"A",step.move==="cast"?"hand":"bf");
    if(!expected || (action.card??action.source)!==expected)
      return reject(step.cue==="H3"?"Cast Lightning Bolt first. Reverberate needs a spell on the stack.":step.task);
    if(step.source==="Lightning Bolt"&&!held)return reject("Choose Hold priority in the guide before casting.");
    if(step.source==="Hangarback Walker"&&Number(choices.x??choices.x_value)!==3){
      setRetry(true);return reject("Use all six mana. Set X to 3 because the cost has two X symbols.");
    }
    if(step.target){
      const wanted=ref(step.target)??ref(step.target,"B")??onStack(step.target)?.id;
      if(!wanted||!targetRefs(choices).includes(wanted)){
        return reject(step.source==="Jace Beleren"?"Choose −1 and target your own portrait. The +2 ability draws for everyone.":
          step.source==="Path to Exile"?"The Piker is already blocked. Remove the unblocked Lions.":step.task);
      }
    }
    if(!automatic)setHint("");
    return true;
  }
  function accepted(action:LegalAction){
    if(active && step?.move===action.action && !waiting)next();
  }
  return {active,topic,index,step,waiting,attackWindow,passAllowed,held,hold,hint,setHint,retryCue,next,check,accepted};
}
export type Chapter=ReturnType<typeof useChapter>;

export function useChapterPass(chapter:Chapter,view:ProjectedView|null,ready:boolean,
  act:(action:LegalAction,choices:ChoiceValues,automatic:boolean)=>boolean) {
  const available=chapter.active && ready && chapter.passAllowed;
  const decision=view?.decision;
  const offer=available&&decision?.kind==="priority"?decision.legal_actions.find(a=>a.action==="pass"):undefined;
  const last=useRef(act);last.current=act;
  const id=offer?.id;
  useEffect(()=>{
    if(!offer)return;
    const timer=setTimeout(()=>last.current(offer,{},true), scene(view).stack.length?1150:380);
    return ()=>clearTimeout(timer);
  },[id,decision?.id,view?.viewRevision]);
}
