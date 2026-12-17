import { animateDraw, type DrawIdentity } from "./drawFlight";
import { useLayoutEffect, useRef } from "react";
import type { Sleeves } from "../sleeveArt";
import { styleLanding, type ArrivalStyle } from "../arrivalAppearance";
import { meridianCardBackImage } from "../cardBack";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { planZoneCues, type ZoneCue } from "./planZoneMotion";
import { continuesHandCast, landContact, releaseDuration, localCastOrigin, spellContact, spellLanding, tableauSpells } from "./cardTravel";
import { sceneryGesture } from "../scene/atlas/sceneryHit";
import { touchdown } from "./touchdown";
import { LandingFlights, holdDeparture, type LiftedFace } from "./landFlights";
import { captureFans, revealFromFan, type Fan } from "./fanTravel";
import {sendInbound} from "./inbound";
import { landingFor, type Landing } from "./landingWeight";
import {visibleCardImageUrl} from "../../CardSurface";
import type { BoardPrint } from "../../MatchArtwork";
import { list, record } from "../../choices";
import { flightFrames } from "./flightFrames";
import { clearPickups, dismiss, presentSpells, type HandLift, type Held, type PendingCast } from "./tableau";
import { directPermanentDrops, libraryArrivals } from "./planPermanentArrivals";
import { planStackCues } from "./planStackMotion";
import { changedBattlefieldTaps, tapDuration } from "./planTapMotion";
import styles from "./zoneMotion.module.css";

type ZonePrint = { src: string; slot: string; tapped: boolean; mask: boolean };
type Frame = { casts?: Map<string, PendingCast>; hovering?: HandLift; edition: string; lifted?: LiftedFace; motion: BoardMotion; fans: Map<string,Fan>; sources: Map<string, DOMRect>; prints: ReadonlyMap<string, ZonePrint>; slots: Map<string, DOMRect> };
type Flight = { bounds: DOMRect; draw?: DrawIdentity & { front: HTMLImageElement; original?: string }; released?: boolean; dispose?:()=>void; land?: string; target?: ZonePrint; hand: HTMLElement[]; animation: Animation; image: HTMLImageElement };

function fanFaces(root: HTMLElement) {
  const faces = new Map<string, HTMLElement>();
  for (const node of root.querySelectorAll<HTMLElement>("[data-fan-face]")) {
    if (node.dataset.fanFace) faces.set(node.dataset.fanFace, node);
  }
  return faces;
}

function positionSources(root: HTMLElement) {
  const result = new Map<string, DOMRect>();
  for (const node of root.querySelectorAll<HTMLElement>("[data-zone-well][data-card-ref]")) {
    if (node.dataset.cardRef && node.dataset.zoneWell !== "cmd") {
      const box = node.getBoundingClientRect();
      if (box.width && box.height) result.set(node.dataset.cardRef, box);
    }
  }
  const bottom = root.getBoundingClientRect().bottom;
  for (const [ref, node] of fanFaces(root)) {
    const box = node.getBoundingClientRect();
    // The hand hides most of the print below the table edge.
    if (box.width && box.height && box.top < bottom) result.set(ref, box);
  }
  return result;
}

function seatPart(root: HTMLElement, seat: string, selector: string) {
  return root.querySelector<HTMLElement>("[data-seat='" + CSS.escape(seat) + "'] " + selector);
}

function battlefieldSlots(root: HTMLElement) {
  const slots = new Map<string, DOMRect>();
  for (const node of root.querySelectorAll<HTMLElement>("[data-scene-key][data-card-ref]:not([data-zone-well]):not([data-attachment-host])")) {
    const box = node.getBoundingClientRect();
    if (box.width && box.height) slots.set(node.dataset.sceneKey!, box);
  }
  return slots;
}

function pulse(node?: HTMLElement | null, reduced = false) {
  node?.animate([{ outline: "2px solid #f4d495", outlineOffset: "2px" },
    { outline: "2px solid transparent", outlineOffset: "2px" }], reduced ? 330 : 240);
}

function animateCard(root: HTMLElement, layer: HTMLElement, from: DOMRect, to: DOMRect, src: string,
  cue: Extract<ZoneCue, {kind:"land"}> | { kind: "resolve" | "turn"; ref: string }, tapped: boolean): Flight {
  const image = root.ownerDocument.createElement("img");
  image.alt = "";
  image.decoding = "sync";
  image.src = src;
  image.className = styles.card;
  if (cue.kind === "land") {
    image.dataset.zoneCue = cue.kind;
    image.dataset.zoneCueRef = cue.ref;
    image.dataset.zoneCueOrigin = cue.origin;
  } else if (cue.kind === "resolve") image.dataset.slamRef = cue.ref;
  else if (cue.kind === "turn") image.dataset.turnRef = cue.ref;
  const bounds = root.getBoundingClientRect();
  layer.append(image);
  const width = tapped ? to.height : to.width, height = tapped ? to.width : to.height;
  Object.assign(image.style, { left: to.x - bounds.x + (to.width - width) / 2 + "px",
    top: to.y - bounds.y + (to.height - height) / 2 + "px", width: width + "px", height: height + "px" });
  const contact = cue.kind === "land" ? landContact : spellContact;
  const animation = image.animate(flightFrames(from, to, tapped, cue.kind),
    { duration: cue.kind === "turn" ? tapDuration : contact + releaseDuration, fill: "both" });
  return { image, animation, bounds, hand: [] };
}

export function ZoneMotionLayer({ motion, ownSeat, followed, viewpoint, renderer, prints, matched, onLands, sleeves, edition, inspectSpell, arrivalStyle = "neutral" }: {
  arrivalStyle?: ArrivalStyle; edition: string; inspectSpell?: (id: string) => void;
  matched?: ReadonlyMap<string, BoardPrint>;
  sleeves: Sleeves;
  motion?: BoardMotion; ownSeat: string; followed?: string; viewpoint: string; renderer: "scene" | "flat"; prints: ReadonlyMap<string, ZonePrint>;
  onLands: (refs: ReadonlySet<string>) => void;
}) {
  const surface = useRef<HTMLDivElement>(null);
  const speech = useRef<HTMLSpanElement>(null);
  const before = useRef<Frame>(undefined);
  const camera = useRef({ followed, viewpoint, view: motion?.view });
  const awaiting = useRef<Frame>(undefined);
  const active = useRef(new Set<Flight>());
  const drawing = useRef(new Set<HTMLElement>());
  function releaseWaitingDraws() {
    for (const node of drawing.current) delete node.dataset.dealing;
    drawing.current.clear();
  }
  const held = useRef(new Map<string, Held>());
  const landingQueue=useRef(new LandingFlights());
  const activeBursts=useRef(new Set<()=>void>());

  function land(flight: Flight, root: HTMLElement, origin:DOMRect, target: DOMRect, power: Landing, fan?: Fan) {
    const owner=root.ownerDocument.defaultView!;
    const ref=flight.land!,layer=flight.image.parentElement!;
    flight.image.dataset.landingDestination=ref;
    const contact=power.kind==="land"?landContact:spellContact;
    let frame=0,disposed=false;
    const impact=(projected:DOMRect,matrix?:string)=>{
      if(disposed||flight.released||!active.current.has(flight))return;
      flight.released=true;
      flight.image.dataset.atContact="true";
      root.dispatchEvent(new CustomEvent("meridian-touchdown",{detail:ref}));
      if(flight.target?.mask)onLands(masks());
      if(activeBursts.current.size<3){
        const stop=touchdown(root,layer,projected,ref,styleLanding(power,arrivalStyle),matrix,
          cancel=>activeBursts.current.delete(cancel));
        if(stop)activeBursts.current.add(stop);
      }
    };
    function flatFlight(){
      if(disposed)return;
      flight.animation.play();
      const tick=()=>{
        if(!active.current.has(flight))return;
        if(Number(flight.animation.currentTime??0)>=contact)impact(target);
        else frame=owner.requestAnimationFrame(tick);
      };
      flight.animation.onfinish=()=>{impact(target);forget(flight);};
      frame=owner.requestAnimationFrame(tick);
    }
    const depart = () => {
      if (disposed || !active.current.has(flight)) return;
      const cancel=renderer==="scene"&&flight.target?.mask?sendInbound(root,{
        start:origin, finish:target,ref,commander:power.commander,land:power.kind==="land",contact,rebound:releaseDuration,
        fallback:flatFlight,
        present(time,box,_painted,matrix){
          if(disposed)return;
          if(!flight.image.hidden){
            flight.image.hidden=true;
            flight.image.style.display="none";
            flight.image.dataset.motionOwner="mesh";
          }
          if(time>=contact)impact(box,matrix);
          if(time>=contact+releaseDuration){
            flight.image.dataset.handoff="painted";
            forget(flight);
          }
        },
      }):undefined;
      flight.dispose=()=>{disposed=true;owner.cancelAnimationFrame(frame);cancel?.();};
      if(cancel){flight.animation.pause();flight.animation.currentTime=0;}
      else flatFlight();
    };
    if (!fan) { depart(); return; }
    // Use the same field bounds measured before attaching the flight.
    const { bounds } = flight;
    const card = root.ownerDocument.createElement("div");
    card.className = styles.held;
    if (power.kind === "land") card.dataset.fanLand = ref;
    else card.dataset.fanPermanent = ref;
    Object.assign(card.style, {left: origin.x - bounds.x + "px", top: origin.y - bounds.y + "px",
      width: origin.width + "px", height: origin.height + "px"});
    const face = root.ownerDocument.createElement("img");
    face.alt = "";
    face.src = flight.image.src;
    card.append(face);
    layer.append(card);
    flight.animation.pause();
    flight.animation.currentTime = 0;
    flight.image.style.display = "none";
    const flip = revealFromFan(card, fan, origin, 370);
    flight.dispose = () => { disposed = true; flip.cancel(); card.remove(); };
    flip.onfinish = () => {
      card.remove();
      flight.image.style.removeProperty("display");
      depart();
    };
  }

  function clearSpells() {
    if (surface.current) clearPickups(surface.current);
    for (const card of held.current.values()) dismiss(card);
    held.current.clear();
  }

  function masks() {
    return new Set([...active.current].flatMap(flight => !flight.released && flight.land && flight.target?.mask ? [flight.land] : []));
  }

  function forget(flight: Flight) {
    if (!active.current.delete(flight)) return;
    flight.dispose?.();
    flight.animation.cancel();
    flight.image.remove();
    for (const node of flight.hand) delete node.dataset.dealing;
    if (!flight.released && flight.target?.mask) onLands(masks());
  }

  useLayoutEffect(() => {
    const layer = surface.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!root || !owner) return;
    function clear() {
      before.current = undefined;
      releaseWaitingDraws();
      landingQueue.current.clear();
      awaiting.current = undefined;
      for(const end of activeBursts.current)end();
      clearSpells();
      for (const flight of active.current) forget(flight);
      if (speech.current) speech.current.textContent = "";
    }
    function refresh(event:Event) {
      if (!before.current || sceneryGesture(event)) return;
      before.current.sources = positionSources(root!);
      const face = root!.querySelector<HTMLElement>("[data-fan-entry][data-raised] [data-fan-face]");
      const image = face?.querySelector<HTMLImageElement>("img");
      if (face?.dataset.fanFace && image?.naturalWidth && image.currentSrc) {
        before.current.lifted = { ref: face.dataset.fanFace, src: image.currentSrc };
      }
    }
    const query = owner.matchMedia("(prefers-reduced-motion: reduce)");
    let width = root.clientWidth, height = root.clientHeight;
    const resize = new ResizeObserver(() => {
      if (root.clientWidth === width && root.clientHeight === height) return;
      width = root.clientWidth; height = root.clientHeight;
      clear();
    });
    resize.observe(root);
    root.addEventListener("pointerdown", refresh, true);
    root.addEventListener("pointerup", refresh, true);
    root.addEventListener("click", refresh, true);
    root.addEventListener("keydown", refresh, true);
    root.addEventListener("focusin", refresh, true);
    owner.document.addEventListener("visibilitychange", clear);
    query.addEventListener("change", clear);
    return () => {
      resize.disconnect();
      root.removeEventListener("pointerdown", refresh, true);
      root.removeEventListener("pointerup", refresh, true);
      root.removeEventListener("click", refresh, true);
      root.removeEventListener("keydown", refresh, true);
      root.removeEventListener("focusin", refresh, true);
      owner.document.removeEventListener("visibilitychange", clear);
      query.removeEventListener("change", clear);
      clear();
    };
  }, [renderer, onLands]);

  useLayoutEffect(() => {
    const layer = surface.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!layer || !root || !owner) return;
    releaseWaitingDraws();
    // If a response window closed during decode, the stack snapshot is
    // still the authority for the departure. It is never a source of art.
    const switched = followed !== camera.current.followed || viewpoint !== camera.current.viewpoint;
    const sameView = motion?.view === camera.current.view;
    camera.current = { followed, viewpoint, view: motion?.view };
    if (switched) {
      // A new viewpoint invalidates coordinates, never the public stack.
      landingQueue.current.clear();
      awaiting.current = undefined;
      clearSpells();
      for (const flight of active.current) forget(flight);
    }
    const waiting = awaiting.current;
    const previous = waiting && waiting.motion.view !== motion?.view ? waiting : before.current;
    if (switched || !motion || !previous || previous.motion.view !== motion.view || previous.motion.scope !== motion.scope) {
      before.current = motion ? { motion, edition, sources: positionSources(root), fans: captureFans(root), prints, slots: battlefieldSlots(root) } : undefined;
    }
    // A resize can clear the old pixel anchors just before React lays out
    // the new field. Restore only the same authorized view, without motion.
    if (switched && sameView && motion && before.current && !previous && owner.document.visibilityState === "visible"
      && !owner.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      presentSpells(held.current, layer, before.current, motion, [], matched, followed);
      return;
    }
    const fresh = previous && motion && previous.motion.view !== motion.view;
    if (fresh) clearPickups(layer);
    if (!motion || !previous || owner.document.visibilityState !== "visible"
      || previous.motion.scope !== motion.scope || fresh && !consecutiveMotion(previous.motion, motion)) {
      landingQueue.current.clear();
      awaiting.current = undefined;
      clearSpells();
      for (const flight of active.current) forget(flight);
      if (speech.current) speech.current.textContent = "";
      return;
    }
    // Capture the painted pose before the parent retires its local preview.
    const preview = fresh && root.querySelector<HTMLElement>("[data-hand-departure]");
    if (preview && preview.dataset.handDeparture && previous.edition === edition) {
      const ref = preview.dataset.handDeparture;
      previous.sources.set(ref, preview.getBoundingClientRect());
      if (preview.dataset.flightRef) {
        const lift = preview.getAnimations()[0];
        const { left, top, width } = preview.style;
        previous.hovering = { ref, left, top, width, elapsed: Number(lift?.currentTime ?? 0),
          frames: lift?.effect instanceof KeyframeEffect ? lift.effect.getKeyframes() : undefined };
      }
      const image = preview.querySelector("img");
      if (image?.naturalWidth && image.currentSrc) previous.lifted = { ref, src: image.currentSrc };
    }
    for (const flight of active.current) {
      if (flight.draw) {
        const { ref, front, original, name, cid, index } = flight.draw;
        // An unrelated priority packet must not interrupt a deal. A
        // removed, concealed, replaced or newly unauthorized face must.
        if (fresh) {
          const hand = list(record(record(motion.view.state.players)[ownSeat]).hand);
          const face = hand.map(record).find(card => card.id === ref);
          if (motion.view.principal !== "pilot:" + ownSeat || !face || face.fd || face.n !== name
              || face.cid !== cid || Number(face.face ?? 0) !== index) { forget(flight); continue; }
        }
        if (flight.draw.edition !== edition || !flight.hand[0]?.isConnected) { forget(flight); continue; }
        if (matched?.get(ref)?.pending) { forget(flight); continue; }
        const art = matched?.get(ref)?.src ?? original;
        if (art && front.src !== art) front.src = art;
        continue;
      }
      const target = flight.land ? prints.get(flight.land) : undefined;
      // A travelling object has one face. A new edition or a different
      // public identity cancels it instead of changing art in mid-flight.
      const activeDrop = renderer === "scene" && flight.image.dataset.motionOwner === "mesh";
      const reflowed = target?.src !== flight.target?.src || target?.slot !== flight.target?.slot
        || (!activeDrop && target?.tapped !== flight.target?.tapped) || target?.mask !== flight.target?.mask;
      if (flight.land ? reflowed : fresh || flight.hand.some(node => !node.isConnected)) forget(flight);
    }
    const now = owner.performance.now();
    const reduced = owner.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const cues = fresh ? planStackCues(previous.motion, motion) : [];
    const zoneCues = fresh ? planZoneCues(previous.motion, motion, ownSeat) : [];
    if (!reduced && fresh && waiting?.motion.view !== motion.view &&
        (motion.view.receivedAt === undefined || now - motion.view.receivedAt <= 400)) {
      for (const entry of libraryArrivals(previous.motion, motion)) {
        const source = seatPart(root, entry.seat, "[data-zone-well='lib']")?.getBoundingClientRect();
        landingQueue.current.library(layer, { kind: "library", ...entry }, motion, edition, now, source);
      }
      for (const cue of zoneCues) if (cue.kind === "land") {
        const check = matched?.get(cue.ref);
        const lifted = check?.pending && !check.withheld && previous.edition === edition ? previous.lifted : undefined;
        landingQueue.current.play(layer, cue, previous, motion, edition, now, lifted);
      }
      for (const cue of cues) if (cue.kind === "resolve" && cue.arrival?.zone === "bf") {
        // Retire the live stack row immediately, retaining the screen
        // location across artwork reads and intervening priority packets.
        landingQueue.current.resolve(layer, cue, previous, motion, edition, now, held.current.get(cue.ref),
          previous.edition === edition && Boolean(matched?.get(cue.arrival.ref)?.pending));
      }
    }
    if (reduced) landingQueue.current.clear();
    let maskedLanding = false;
    for (const {cue, source, fan} of landingQueue.current.ready(motion, edition, matched, now)) {
      const print = prints.get(cue.ref);
      const target = print && seatPart(root, cue.seat, "[data-scene-key='" + CSS.escape(print.slot) + "']:not([data-zone-well])")?.getBoundingClientRect();
      if (!target?.width || !print || active.current.size >= 4) continue;
      const h = (print.tapped ? target.width : target.height) * 1.65;
      const w = h / 1.396;
      const origin = cue.kind === "library" ? (source?.width ? source :
        new DOMRect(target.x + (target.width - w) / 2, target.y - h * .57, w, h)) : cue.kind === "resolve"
        ? source ?? new DOMRect(target.x - target.width*.16, target.y - target.height*.20, target.width*1.32, target.height*1.32)
        : (cue.origin === "arrival" && print.mask || fan)
          ? new DOMRect(target.x + (target.width - w) / 2, target.y - h * .57, w, h) : source;
      if (!origin?.width) continue;
      const isLand = cue.kind === "land" || (cue.kind === "library" && cue.land);
      const travel = cue.kind === "library" ? (cue.land ? { ...cue, kind: "land" as const, origin: "lib" } :
        { kind: "resolve" as const, ref: cue.ref }) :
        cue.kind === "resolve" ? { kind: "resolve" as const, ref: cue.stackRef } : cue;
      const flight: Flight = { ...animateCard(root, layer, origin, target, print.src, travel, print.tapped), land: cue.ref, target: print };
      if (cue.kind === "library") flight.image.dataset.libraryArrival = cue.ref;
      flight.image.onerror = () => forget(flight);
      active.current.add(flight);
      const face = list(record(record(motion.view.state.players)[cue.seat]).bf)
        .map(record).find(card => card.id === cue.ref);
      land(flight, root, origin, target, landingFor(motion.view, face || {}, isLand), fan);
      maskedLanding ||= print.mask;
    }
    if (maskedLanding) onLands(masks());
    if(!fresh){
      // No enter cues on a view change. A spell must not cast a second time.
      if (switched && !reduced) presentSpells(held.current, layer, previous, motion, [], matched, followed);
      for(const [ref,item] of held.current){
        if (matched?.get(ref)?.pending) {
          dismiss(item);
          held.current.delete(ref);
          continue;
        }
        const preferred=matched?.get(ref)?.src??visibleCardImageUrl(item.spell.card,"png",motion.view,976);
        if(preferred && preferred!==item.src){
          item.src=preferred;
          const image=item.node.querySelector("img");
          delete item.node.dataset.fallbackTitle;
          if(image)image.src=preferred;
        }
        if(matched?.has(ref) && !matched.get(ref)?.pending)item.node.dataset.customPrint="true";else delete item.node.dataset.customPrint;
      }
      return;
    }
    const retry = waiting?.motion.view === motion.view;
    awaiting.current = undefined;
    if (!retry && motion.view.receivedAt !== undefined && owner.performance.now() - motion.view.receivedAt > 400) {
      clearSpells();
      return;
    }

    const faces = fanFaces(root);
    const notices: string[] = [];
    let addedMask = false;
    const beforeSpells=tableauSpells(previous.motion);

    const drops = directPermanentDrops(previous.motion, motion);
    const pending = (ref: string) => matched?.get(ref)?.pending;
    if (!reduced && (tableauSpells(motion).some(spell => pending(spell.ref))
        || drops.some(drop => pending(drop.ref))
        || zoneCues.some(cue => cue.kind === "draw" && cue.refs.some(pending)))) {
      // Reserve a pending draw's actual slot before the next paint. The
      // hand remains selectable and only the owner has exact draw refs.
      if (motion.view.principal === "pilot:" + ownSeat) for (const cue of zoneCues) {
        if (cue.kind !== "draw" || cue.seat !== ownSeat) continue;
        for (const ref of cue.refs.slice(0, 4)) {
          const node = faces.get(ref);
          if (node) { node.dataset.dealing = "true"; drawing.current.add(node); }
        }
      }
      // The live projection, actions and hit targets have already advanced.
      // Retain only the motion baseline until this exact exposure decodes.
      // A newer packet, resync, resize or visibility change discards it.
      const spells = tableauSpells(motion);
      for (const [ref, item] of held.current) {
        if (!pending(ref) && spells.some(s => s.ref === ref && s.card.cid === item.spell.card.cid
          && s.card.face === item.spell.card.face && s.seat === item.spell.seat)) continue;
        dismiss(item);
        held.current.delete(ref);
      }
      awaiting.current = before.current;
      // Retain verified entry positions across intervening priority packets.
      // No private hand refs or image URLs are copied to the new frame.
      if (awaiting.current && previous.edition === edition) {
        const casts = new Map<string, PendingCast>();
        for (const spell of spells) {
          const print = matched?.get(spell.ref);
          if ((print?.pending && print.withheld) || held.current.has(spell.ref)) continue;
          const prior = previous.casts?.get(spell.ref);
          if (prior && continuesHandCast(prior.spell, spell)) casts.set(spell.ref, prior);
          else if (spell.card.kind === "spell" && record(spell.card.trace).origin === "hand" && cues.some(c => c.kind === "enter" && c.ref === spell.ref)) {
            const local = localCastOrigin(previous.motion, motion, spell);
            const source = local ? previous.sources.get(local) : undefined;
            const fan = previous.fans.get(spell.seat);
            if (source || fan) casts.set(spell.ref, { spell, source, fan });
          }
        }
        awaiting.current.casts = casts;
      }
      // Keep the aggregate fan geometry even when the last sleeve left.
      if (awaiting.current) for (const spell of spells) {
        const fan = previous.fans.get(spell.seat);
        if (fan && record(spell.card.trace).origin === "hand") awaiting.current.fans.set(spell.seat, fan);
      }
      before.current = previous;
      // Keep the owner's previous hand face at its origin while waiting.
      // It must never be used as the new public stack image.
      const lifted = previous.lifted;
      const origin = lifted && previous.sources.get(lifted.ref);
      if (lifted && origin && previous.edition === edition && spells.some(spell => {
        const print = matched?.get(spell.ref);
        return print?.pending && !print.withheld && localCastOrigin(previous.motion, motion, spell) === lifted.ref;
      })) return holdDeparture(layer, origin, lifted.src);
      return;
    }
    // An off-page commander still gets its public heraldry. Leave the
    // selected page alone and never fabricate a destination for the slab.
    for(const cue of cues){
      const spell=beforeSpells.find(s=>s.ref===cue.ref);
      const to=spell&&spellLanding(spell,motion,cue);
      if(!to)continue;
      const card=list(record(record(motion.view.state.players)[to.seat]).bf).map(record).find(c=>c.id===to.ref);
      if(!card||!landingFor(motion.view,card,false).commander)continue;
      notices.push("Seat "+to.seat+"’s commander entered the battlefield.");
      const print=prints.get(to.ref);
      if(reduced||print&&held.current.has(cue.ref)||activeBursts.current.size>=3)continue;
      const button=seatPart(root,to.seat,"[data-seat-target]");
      const header=button?.parentElement;
      if(!button||!header)continue;
      const label=button.querySelector(":scope > strong");
      if(!label)continue;
      const pos=label.getBoundingClientRect(),field=root.getBoundingClientRect();
      const right=Math.max(pos.right,...Array.from(header.querySelectorAll("button > small,[data-known-hand]"),node=>node.getBoundingClientRect().right));
      const badge=owner.document.createElement("span");
      badge.className=styles.herald;
      badge.dataset.commanderEntered=to.seat;
      badge.textContent="♛  Commander entered";
      badge.style.left=right-field.left+Math.max(9,field.width*.012)+"px";
      layer.append(badge);
      badge.style.top=pos.top-field.top+(pos.height-badge.offsetHeight)*.5+"px";
      if(badge.getBoundingClientRect().right>header.getBoundingClientRect().right){
        badge.remove();
        pulse(label as HTMLElement);
        continue;
      }
      const animation=badge.animate([
        {opacity:0,transform:"translateY(-6px) scale(1.04)"},
        {opacity:1,transform:"translateY(0) scale(1)",offset:.13},
        {opacity:1,offset:.79},{opacity:0}
      ],{duration:1350,fill:"both"});
      const finish=()=>{animation.cancel();badge.remove();activeBursts.current.delete(finish);};
      activeBursts.current.add(finish);
      animation.onfinish=finish;
    }
    if (!reduced) {
      for (const entry of drops) {
        const print = prints.get(entry.ref);
        if (!print?.mask || active.current.size >= 4 || [...active.current].some(f => f.land === entry.ref)) continue;
        const slot = seatPart(root, entry.seat, "[data-scene-key='" + CSS.escape(print.slot) + "']:not([data-zone-well])");
        const target = slot?.getBoundingClientRect();
        if (!target?.width) continue;
        const fromHand = entry.fromHand ? previous.sources.get(entry.ref) : undefined;
        // A public reveal alone only authorizes a lift over the destination.
        const from = fromHand ?? new DOMRect(target.x - target.width * .32, target.y - target.height * .95,
          target.width * 1.64, target.height * 1.64);
        const flight = { ...animateCard(root, layer, from, target, print.src, { kind: "resolve", ref: entry.stack }, print.tapped),
          land: entry.ref, target: print };
        flight.image.dataset.directArrival = entry.ref;
        flight.image.onerror = () => forget(flight);
        active.current.add(flight);
        land(flight, root, from, target, landingFor(motion.view, entry.card, false));
        addedMask = true;
      }
      presentSpells(held.current, layer, previous, motion, cues, matched, followed);
      // The WebGL slab can turn as a whole only when every member came
      // from the same slot. On a merge, move just the joining public print
      // and leave the stationary copies and their live control in place.
      const changed = changedBattlefieldTaps(previous.motion, motion);
      const turns = new Set<string>();
      for (const [ref, tapped] of changed) {
        const old = previous.prints.get(ref), print = prints.get(ref);
        if (!old || !print || old.tapped === tapped || print.tapped !== tapped || active.current.size >= 4) continue;
        if (renderer === "scene" && (print.mask || ![...prints].some(([member, p]) => p.slot === print.slot
          && (changed.get(member) !== tapped || previous.prints.get(member)?.slot !== old.slot)))) continue;
        const key = JSON.stringify([old.slot, print.slot]);
        const from = previous.slots.get(old.slot), to = before.current?.slots.get(print.slot);
        if (!from || !to || turns.has(key)) continue;
        turns.add(key);
        const flight = { ...animateCard(root, layer, from, to, print.src, { kind: "turn", ref }, tapped),
          land: ref, target: print };
        flight.image.onerror = () => forget(flight);
        flight.animation.onfinish = () => forget(flight);
        active.current.add(flight);
        addedMask ||= print.mask;
      }
    }
    for (const cue of zoneCues) {
      if (cue.kind === "draw") {
        const count = seatPart(root, cue.seat, "[data-meridian-plinth] small");
        const well = seatPart(root, cue.seat, "[data-zone-well='lib']");
        const source = well?.getBoundingClientRect();
        const targets = cue.refs.map(ref => faces.get(ref));
        const end = targets.at(-1)?.getBoundingClientRect();
        if (reduced || !source?.width || !end?.width || targets.some(node => !node) || active.current.size >= 4) {
          pulse(count, reduced);
          if (reduced) notices.push(`Seat ${cue.seat} drew ${cue.count} ${cue.count === 1 ? "card" : "cards"}.`);
          continue;
        }
        // Only an exact, authorized owner draw can show a travelling face.
        // The destination is never inferred from opponent hand order.
        if (cue.seat !== ownSeat || motion.view.principal !== "pilot:" + ownSeat) continue;
        const owner = record(record(motion.view.state.players)[ownSeat]);
        const old = record(record(previous.motion.view.state.players)[ownSeat]);
        const oldTop = record(list(old.known_top)[0]);
        const hand = list(owner.hand).map(record);
        // Stagger small batches. Leave excess cards in the hand immediately
        // when the animation budget is in use by other table activity.
        for (let index=0; index<cue.refs.length && active.current.size<4; index++) {
          const ref = cue.refs[index], node = targets[index];
          const card = hand.find(c => c.id === ref && !c.fd && typeof c.n === "string" && c.n !== "?");
          const destination = node?.getBoundingClientRect();
          if (!card || !node || !destination?.width) continue;
          const original = visibleCardImageUrl(card, "png", motion.view, 976);
          const face = { ref, original, node, name: String(card.n), edition,
            cid: typeof card.cid === "string" ? card.cid : undefined, index: Number(card.face ?? 0), art: matched?.get(ref)?.src ?? original,
            open: index === 0 && old.public_top === true && oldTop.id === ref && !oldTop.fd && oldTop.n === card.n,
            delay: index * 46, plane: well?.dataset.libraryPlane };
          const flight = animateDraw(root, layer, source, destination, sleeves.get(cue.seat)?.image ?? meridianCardBackImage(), cue.count, face);
          node.dataset.dealing = "true";
          active.current.add(flight);
          flight.animation.onfinish = () => forget(flight);
        }
      } else if (reduced) {
        const print = prints.get(cue.ref);
        const destination = print && seatPart(root, cue.seat, "[data-scene-key='" + CSS.escape(print.slot) + "']");
        pulse(destination, true);
        notices.push(`Seat ${cue.seat} played a land.`);
      }
    }
    if (addedMask) onLands(masks());
    if (speech.current && notices.length) speech.current.textContent = notices.length === 1 ? notices[0] : "Card zones updated.";
  }, [motion, ownSeat, followed, viewpoint, prints, renderer, onLands, sleeves, matched, arrivalStyle, edition]);

  return <>
    <div ref={surface} data-zone-motion="" className={styles.layer} aria-hidden={!inspectSpell || undefined}
      data-inspect-spells={inspectSpell ? "true" : undefined}
      onClick={event => {
        const id = (event.target as HTMLElement).closest<HTMLElement>("[data-tableau-ref]")?.dataset.tableauRef;
        if (id && inspectSpell) { event.stopPropagation(); inspectSpell(id); }
      }} />
    <span ref={speech} className={styles.screenReader} role="status" />
  </>;
}
