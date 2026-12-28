import { useLayoutEffect, useRef, type RefObject } from "react";
import { record } from "../../choices";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { combatReadouts } from "./combatClash";
import { resolutionPlan } from "./resolutionPlan";
import { reducedMotionQuery } from "../../reducedMotion";

// Launch receipts come from CueLayer after the scene driver has accepted
// the moving source. Reconcile with the actual, still-mounted flights on
// every packet so another pass or damage step does not cut off the first.
function useCombatReadout(root: RefObject<HTMLElement | null>, motion?: BoardMotion) {
  const previous = useRef<BoardMotion | undefined>(undefined);
  const carry = useRef(new Map<string, Map<string, number>>());
  const view = motion?.view, scope = motion?.scope;
  useLayoutEffect(() => {
    const field = root.current, owner = field?.ownerDocument.defaultView;
    const old = previous.current;
    previous.current = motion;
    const pending = carry.current;
    if (!field || !owner || !old || !motion || !consecutiveMotion(old, motion)
      || owner.document.hidden || reducedMotionQuery(owner).matches) {
      pending.clear();
      return;
    }
    const media = reducedMotionQuery(owner);
    const launched = new Set([...field.querySelectorAll<HTMLElement>(
      '[data-combat-cue][data-contact-mode="flight"]:not([data-damage-shown-at])',
    )].map(node => node.dataset.combatCue!));
    const fresh = combatReadouts(old, motion, launched);
    const life = (board: BoardMotion, seat: string) => record(record(board.view.state.players)[seat]).life;
    for (const [seat, amounts] of pending) {
      for (const key of amounts.keys()) if (!launched.has(key)) amounts.delete(key);
      if (!amounts.size || (!fresh.has(seat) && life(old, seat) !== life(motion, seat))) pending.delete(seat);
    }
    for (const [seat, hits] of fresh) pending.set(seat, new Map([...(pending.get(seat) ?? []), ...hits]));
    if (!pending.size) return;
    const nodes = new Map<string, HTMLElement>();
    function paint(seat: string, key?: string) {
      const node = nodes.get(seat), hits = pending.get(seat);
      if (!node || !hits) return;
      if (key) node.dataset.lifeContact = key;
      if (hits.size) {
        // The near-card highlight normally brightens this text. Keep only
        // its ::before subtotal visible until the impact frame.
        node.style.setProperty("color", "transparent", "important");
        node.dataset.beforeHit = String(Number(life(motion!, seat)) + [...hits.values()].reduce((a, b) => a + b, 0));
      } else {
        node.style.removeProperty("color");
        delete node.dataset.beforeHit;
        pending.delete(seat);
      }
    }
    for (const seat of pending.keys()) {
      const node = field.querySelector<HTMLElement>('[data-meridian-plinth][data-player-ref="' + CSS.escape(seat) + '"] strong');
      if (!node) { pending.delete(seat); continue; }
      nodes.set(seat, node);
      paint(seat);
    }
    function contact(event: Event) {
      const key = (event as CustomEvent<string>).detail;
      for (const [seat, hits] of pending) if (hits.delete(key)) paint(seat, key);
    }
    function clear() {
      for (const node of nodes.values()) {
        node.style.removeProperty("color");
        delete node.dataset.beforeHit;
        delete node.dataset.lifeContact;
      }
    }
    function release() { pending.clear(); clear(); }
    const timer = owner.setTimeout(release, 3400);
    field.addEventListener("meridian-combat-readout", contact);
    field.addEventListener("meridian-strike-reset", release, true);
    owner.addEventListener("resize", release);
    owner.document.addEventListener("visibilitychange", release);
    media.addEventListener("change", release);
    return () => {
      clear();
      owner.clearTimeout(timer);
      field.removeEventListener("meridian-combat-readout", contact);
      field.removeEventListener("meridian-strike-reset", release, true);
      owner.removeEventListener("resize", release);
      owner.document.removeEventListener("visibilitychange", release);
      media.removeEventListener("change", release);
    };
  }, [root, view, scope]);
}

// The server's new total and all commands are available immediately. Only the
// painted number waits for a proven hit, and only for an exact net loss.
export function useHitReadout(root: RefObject<HTMLElement | null>, motion: BoardMotion | undefined) {
  useCombatReadout(root, motion);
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
