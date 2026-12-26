import { useLayoutEffect, useRef, type RefObject } from "react";
import { record } from "../../choices";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { resolutionPlan } from "./resolutionPlan";
import { reducedMotionQuery } from "../../reducedMotion";

// The server's new total and all commands are available immediately. Only the
// painted number waits for a proven hit, and only for an exact net loss.
export function useHitReadout(root: RefObject<HTMLElement | null>, motion: BoardMotion | undefined) {
  const previous=useRef<BoardMotion | undefined>(undefined);
  const view=motion?.view, scope=motion?.scope;
  useLayoutEffect(()=>{
    const field=root.current;
    const owner=field?.ownerDocument.defaultView;
    const old=previous.current;
    previous.current=motion;
    if(!old || !motion || !field || !owner || owner.document.hidden ||
       !consecutiveMotion(old,motion) || (motion.view.receivedAt!=null && owner.performance.now()-motion.view.receivedAt>400))return;
    const media=reducedMotionQuery(owner);
    if(media.matches)return;
    const targets=resolutionPlan(old,motion).flatMap(plan=>plan.source || plan.family==="pulse"?
      plan.targets.filter(t=>t.kind==="seat" && t.amount):[]);
    if(!targets.length)return;
    const pending=new Map<string,HTMLElement>();
    const animations:Animation[]=[];
    const badges=new Map<string,HTMLElement>();
    function showBadge(seat:string) {
      const badge=badges.get(seat);
      if(!badge)return;
      badge.style.removeProperty("visibility");
      for(const animation of badge.getAnimations())animation.play();
      badges.delete(seat);
    }
    for(const hit of targets){
      const was=record(record(old.view.state.players)[hit.seat]).life;
      const now=record(record(motion.view.state.players)[hit.seat]).life;
      if(typeof was!=="number" || typeof now!=="number" || was-now!==hit.amount)continue;
      const node=field.querySelector<HTMLElement>('[data-player-ref="'+CSS.escape(hit.seat)+'"][data-meridian-plinth] strong');
      if(!node)continue;
      node.dataset.beforeHit=String(was);
      pending.set(hit.seat,node);
      const badge=field.querySelector<HTMLElement>('[data-outcome="values"][data-outcome-damage][data-outcome-seat="'+CSS.escape(hit.seat)+'"]:not([data-outcome-ref])');
      if(badge) {
        for(const animation of badge.getAnimations())animation.pause();
        badge.style.visibility="hidden";
        badges.set(hit.seat,badge);
      }
    }
    if(!pending.size)return;
    function release(){
      for(const node of pending.values())delete node.dataset.beforeHit;
      pending.clear();
      for (const seat of badges.keys())showBadge(seat);
      for(const animation of animations)animation.cancel();
    }
    function strike(event:Event){
      const detail=(event as CustomEvent).detail;
      const node=pending.get(detail.seat);
      if(!node || detail.revision!==view?.viewRevision)return;
      delete node.dataset.beforeHit;
      pending.delete(detail.seat);
      showBadge(detail.seat);
      animations.push(node.animate([
        { color:"#ffcf90",transform:"scale(1.18)", boxShadow:"0 0 18px #ff782e" },
        { color:"#ff986b",transform:"scale(.95)",offset:.49 },
        { transform:"scale(1)" },
      ],{duration:320,easing:"ease-out"}));
    }
    const timer=owner.setTimeout(release,1900);
    field.addEventListener("meridian-effect-contact",strike);
    field.addEventListener("pointerdown",release,true);
    field.addEventListener("keydown",release,true);
    owner.addEventListener("resize",release);
    owner.document.addEventListener("visibilitychange",release);
    media.addEventListener("change",release);
    return ()=>{
      owner.clearTimeout(timer); release();
      field.removeEventListener("meridian-effect-contact",strike);
      field.removeEventListener("pointerdown",release,true);
      field.removeEventListener("keydown",release,true);
      owner.removeEventListener("resize",release);
      owner.document.removeEventListener("visibilitychange",release);
      media.removeEventListener("change",release);
    };
  },[root,view,scope]);
}
