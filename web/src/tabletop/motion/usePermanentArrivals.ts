import type { BoardPrint } from "../../MatchArtwork";
import { useLayoutEffect, useState, useRef, type RefObject } from "react";
import { sceneryGesture } from "../scene/atlas/sceneryHit";
import { landContact, spellContact } from "./cardTravel";
import { landArtWait } from "./landFlights";
import { styleLanding, type ArrivalStyle } from "../arrivalAppearance";
import type { BoardLayout } from "../scene/boardLayout";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import {
  arrivalContact, arrivalLifetime, placementContainsArrival, planPermanentArrivals, tokenContact, type PermanentArrival,
} from "./planPermanentArrivals";
import { prefersReducedMotion, reducedMotionQuery } from "../../reducedMotion";

const emptyArrivals: ActiveArrival[] = [];

export type ActiveArrival = PermanentArrival & Readonly<{
  style: ArrivalStyle; started: number; still: boolean;
  // The deck studio can sample a single, stationary frame.
  sampleAt?: number;
  awaitingContact?: boolean;
}>;

export function usePermanentArrivals(field: RefObject<HTMLDivElement | null>, motion: BoardMotion | undefined,
  layout: BoardLayout, style: ArrivalStyle, renderer: "scene" | "flat", paused: boolean,
  prints: ReadonlyMap<string, BoardPrint>, spawning: ReadonlyMap<string, number>, landed: ReadonlySet<string>) {
  const [active, setActive] = useState<ActiveArrival[]>(emptyArrivals);
  const presented = useRef<BoardMotion | undefined>(undefined);
  const enabled = import.meta.env.VITE_TABLETOP_ARRIVALS_ENABLED !== "0";

  useLayoutEffect(() => {
    const root = field.current, owner = root?.ownerDocument.defaultView;
    if (!root || !owner || !enabled) return;
    const reduced = reducedMotionQuery(owner);
    function contact(e: Event){
      const ref=(e as CustomEvent<string>).detail;
      const now=owner!.performance.now();
      setActive(current=>current.map(c=>c.ref===ref&&!c.still ? {...c,started:now-arrivalContact,delay:0,awaitingContact:false} : c));
    }
    root.addEventListener("meridian-touchdown",contact);
    function cancelVisual(event:Event) {
      if (!sceneryGesture(event)) setActive(emptyArrivals);
    }
    function clear() {
      presented.current = undefined;
      setActive(emptyArrivals);
    }
    const observer = new ResizeObserver(() => {
      if (root!.clientWidth === width && root!.clientHeight === height) return;
      width = root!.clientWidth;
      height = root!.clientHeight;
      clear();
    });
    let width = root.clientWidth, height = root.clientHeight;
    observer.observe(root);
    root.addEventListener("pointerdown", cancelVisual, true);
    root.addEventListener("keydown", cancelVisual, true);
    owner.document.addEventListener("visibilitychange", clear);
    reduced.addEventListener("change", clear);
    return () => {
      observer.disconnect();
      root.removeEventListener("meridian-touchdown",contact);
      root.removeEventListener("pointerdown", cancelVisual, true);
      root.removeEventListener("keydown", cancelVisual, true);
      owner.document.removeEventListener("visibilitychange", clear);
      reduced.removeEventListener("change", clear);
      clear();
    };
  }, [field, style, renderer, enabled]);

  useLayoutEffect(() => {
    const owner = field.current?.ownerDocument.defaultView;
    const previous = presented.current;
    presented.current = motion;
    const advanced = previous && motion && previous.view !== motion.view;
    if (!enabled || !owner || !motion || !previous || paused || owner.document.hidden
      || previous.scope !== motion.scope || (advanced && !consecutiveMotion(previous, motion))) {
      setActive(emptyArrivals);
      return;
    }
    const now = owner.performance.now();
    const still = renderer === "flat" || prefersReducedMotion(owner);
    const fresh = advanced && (motion.view.receivedAt === undefined || now - motion.view.receivedAt <= 400);
    const added: ActiveArrival[] = fresh ? planPermanentArrivals(previous, motion, layout).map(cue => {
      // The destination can be waiting for its authorized face before
      // a flight marker exists. Do not spend the effect's lifetime then.
      const flying = field.current?.querySelector('[data-landing-destination="' + CSS.escape(cue.ref) + '"]');
      const drop = cue.delay === landContact - arrivalContact || cue.delay === spellContact - arrivalContact;
      const awaitingContact = !still && Boolean(flying || (drop && prints.get(cue.ref)?.pending));
      const delay = cue.token ? tokenContact - arrivalContact : cue.delay;
      const started = now + (still ? 0 : awaitingContact ? landArtWait + 1400 : delay);
      return { ...cue, delay, landing: cue.landing && styleLanding(cue.landing, style), style, still, started, awaitingContact };
    }) : [];
    setActive(current => {
      const carry = current.filter(item => {
        const next = layout.cards.find(row => row.key === item.row.key);
        return next && placementContainsArrival(next, item.ref) && !next.card?.faceDown
          && next.x === item.row.x && next.y === item.row.y && next.width === item.row.width && next.height === item.row.height
          && !added.some(cue => cue.row.key === item.row.key);
      });
      return !added.length && carry.length === current.length ? current : [...added, ...carry].slice(0, 2);
    });
  }, [enabled, field, layout, motion, paused, renderer, style, prints]);

  // The scene and the accessible labels share reflow geometry. Use its
  // actual contact frame for sound and sparks, even after a slow upload.
  useLayoutEffect(() => {
    if (!spawning.size) return;
    let waiting = false;
    for (const cue of active) {
      if (cue.still || !cue.token || !spawning.has(cue.row.key)) continue;
      if (!cue.awaitingContact && cue.delay > 0) waiting = true;
      if (cue.awaitingContact && landed.has(cue.row.key)) {
        field.current?.dispatchEvent(new CustomEvent("meridian-touchdown", { detail: cue.ref }));
      }
    }
    if (waiting) setActive(current => current.map(cue =>
      cue.token && !cue.still && !cue.awaitingContact && cue.delay > 0 && spawning.has(cue.row.key)
        ? { ...cue, awaitingContact: true, started: performance.now() + 6400 } : cue));
  }, [active, field, spawning, landed]);

  useLayoutEffect(() => {
    if (!active.length) return;
    const owner = field.current?.ownerDocument.defaultView;
    if (!owner) return;
    // Expiry cancels a missing flight silently. Only a matching physical
    // contact starts its impact, including when artwork takes extra frames.
    const expiry = (cue: ActiveArrival) => cue.awaitingContact ? cue.started : cue.started + arrivalLifetime(cue);
    const end = Math.min(...active.map(expiry));
    const id = owner.setTimeout(() => setActive(current =>
      current.filter(cue => expiry(cue) > owner.performance.now())), Math.max(0, end - owner.performance.now()) + 1);
    return () => owner.clearTimeout(id);
  }, [active, field]);

  return active;
}
