import { useLayoutEffect, useRef } from "react";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "./planCues";
import { departureNotice, planOutcomeCues, zoneShowsTransferCard, type OutcomeCue } from "./planOutcomeMotion";
import { combatReadouts } from "./combatClash";
import { captureFans } from "./fanTravel";
import { planZoneCues } from "./planZoneMotion";
import { pacing } from "./effectLibrary";
import { carriesDeparture, resolutionPlan } from "./resolutionPlan";
import { record } from "../../choices";
import { awaitSlab } from "./outcomeMotion/slabHandoff";
import { publicFace } from "./outcomeMotion/pileFaces";
import { playPile } from "./outcomeMotion/pileFlight";
import { exileSeries, playReturn, playTransfer } from "./outcomeMotion/publicTransfer";
import styles from "./outcomeMotion.module.css";
import { prefersReducedMotion, reducedMotionQuery } from "../../reducedMotion";
import {
  anchored, box, cardAnchor, cardsInView, discard, type Matched, releaseArrival,
  resetGeometry, seatAnchor, shell, transferNames, unoccupiedSource, valueLabels,
  wellsInView, planesInView, type Effect, type Previous, type PublicPrints, type Transfer,
} from "./outcomeMotion/outcomeDom.ts";

function play(layer: DocumentFragment, root: HTMLElement, previous: Previous, current: BoardMotion, cue: OutcomeCue, reduced: boolean,
  occupied: readonly DOMRect[], prints: PublicPrints, sleeves: ReadonlyMap<string, { image: string }>, matched?: Matched, contact = 0): Array<[string, Effect]> {
  const origin = root.getBoundingClientRect();
  if (cue.kind === "values") {
    const commander = cue.commander && seatAnchor(root, cue.seat, "[data-commander-id='" + CSS.escape(cue.commander) + "']");
    const anchor = cue.ref ? root.querySelector<HTMLElement>(cardAnchor + "[data-card-ref='" + CSS.escape(cue.ref) + "']")
      : commander || seatAnchor(root, cue.seat, "[data-meridian-plinth] strong");
    const rect = anchor?.getBoundingClientRect();
    if (!anchor || !rect?.width || !rect.height) return [];
    const node = shell(layer, styles.values, cue);
    node.style.left = Math.max(4, Math.min(origin.width - 4, rect.left - origin.left + rect.width / 2)) + "px";
    node.style.top = Math.max(2, rect.top - origin.top) + "px";
    if (cue.commander) node.dataset.outcomeCommander = cue.commander;
    if (cue.damage) node.dataset.outcomeDamage = String(cue.damage);
    for (const part of valueLabels(cue)) {
      const line = layer.ownerDocument.createElement("span");
      line.textContent = part.text;
      if (part.kind) line.dataset.lifeChange = part.kind;
      node.append(line);
    }
    const animation = node.animate(reduced || cue.damage ? [{ opacity: 1 }, { opacity: 1 }]
      : [{ opacity: .88 }, { opacity: 1, offset: .7 }, { opacity: 0, transform: "translateY(-7px)" }],
    { duration: contact ? 650 : 450, delay: Math.max(0, contact - 75), fill: "both" });
    if (contact) {
      // The actual total updates immediately. Time its signed readout to
      // the arrival, instead of fading out before a long flight reaches it.
      (animation.effect as KeyframeEffect).setKeyframes([
        { opacity: 0, transform: "translateY(3px)" }, { opacity: 1, offset: .15 },
        { opacity: 1, offset: .72 }, { opacity: 0, transform: "translateY(-9px)" },
      ]);
    }
    return [["values:" + (cue.ref ?? cue.seat + ":" + (cue.commander ?? "player")), { node, animation, anchor, rect }]];
  }
  if (cue.kind === "transfer") return playTransfer(layer, root, previous, current, cue, reduced, prints, matched);
  if (cue.kind === "mill" || cue.kind === "pile" || cue.kind === "tuck" || cue.kind === "bottom") {
    return playPile(layer, root, previous, current, cue, reduced, sleeves.get(cue.seat)?.image, prints, matched);
  }
  if (cue.kind === "return") {
    return reduced ? [] : playReturn(layer, root, previous, current, cue, sleeves.get(cue.seat)?.image, matched);
  }
  const priorRect = previous.cards.get(cue.ref);
  if (!priorRect) return [];
  if (cue.pile && cue.seat && !reduced) {
    const move: Transfer = { kind: "transfer", ref: cue.ref, from: { zone: "bf", seat: cue.seat },
      to: { zone: cue.pile, seat: cue.seat } };
    const cause = cue.sacrifice ? "sacrifice" : cue.stateDeath ? "death" : cue.kind;
    return playTransfer(layer, root, previous, current, move, reduced, prints, matched, cause);
  }
  if (cue.stateDeath && !reduced) {
    const node = shell(layer, styles.death, cue);
    node.dataset.stateDeath = cue.ref;
    Object.assign(node.style, box(priorRect, origin));
    const animation = node.animate([{ opacity: 1 }, { opacity: 0, transform: "scale(.08)" }],
      { duration: 420, easing: "ease-in", fill: "both" });
    return [["death:" + cue.ref, { node, animation }]];
  }
  const from = unoccupiedSource(priorRect, origin, occupied);
  const result: Array<[string, Effect]> = [];
  if (cue.kind === "destroy" && from) {
    const node = shell(layer, styles.fracture, cue);
    Object.assign(node.style, box(from, origin));
    const animation = node.animate(reduced ? [{ opacity: 1 }, { opacity: 1 }]
      : [{ opacity: 1, scale: 1 }, { opacity: .82, scale: 1.07, offset: .44 }, { opacity: 0, scale: 1.18 }],
    { duration: reduced ? 330 : 120, fill: "both" });
    result.push(["destroy:" + cue.ref, { node, animation }]);
  }
  if (cue.pile && cue.seat) {
    const anchor = seatAnchor(root, cue.seat, "[data-zone-well='" + cue.pile + "']");
    const rect = anchor?.getBoundingClientRect();
    if (anchor && rect?.width && rect.height) {
      const node = shell(layer, styles.pile, cue);
      node.dataset.outcomePile = cue.pile;
      Object.assign(node.style, box(rect, origin));
      const animation = node.animate([{ opacity: .9 }, { opacity: .9 }], { duration: 270, fill: "both" });
      result.push(["transfer:" + cue.ref, { node, animation, anchor, rect }]);
    }
  }
  return result;
}

export function OutcomeMotionLayer({ motion, renderer, layout, motionEnabled, prints, edition, sleeves, matched, onZoneFlights }: {
  matched?: Matched;
  onZoneFlights: (refs: ReadonlySet<string>) => void;
  sleeves: ReadonlyMap<string, { image: string }>; prints: PublicPrints; edition: string;
  motion?: BoardMotion; renderer: "scene" | "flat"; layout: object; motionEnabled: boolean;
}) {
  const layerRef = useRef<HTMLDivElement>(null);
  const announcement = useRef<HTMLSpanElement>(null);
  const prior = useRef<Previous>(undefined);
  const effects = useRef(new Map<string, Effect>());
  const flying = useRef(new Map<string, number>());

  useLayoutEffect(() => {
    const layer = layerRef.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!root || !owner) return;
    function clear() {
      resetGeometry(prior.current, effects.current);
      prior.current = undefined;
      if (announcement.current) announcement.current.textContent = "";
    }
    let width = root.clientWidth, height = root.clientHeight;
    const resize = new ResizeObserver(() => {
      if (root.clientWidth === width && root.clientHeight === height) return;
      width = root.clientWidth; height = root.clientHeight;
      resetGeometry(prior.current, effects.current);
    });
    const reduced = reducedMotionQuery(owner);
    resize.observe(root);
    owner.document.addEventListener("visibilitychange", clear);
    // A new projection can arrive after matchMedia starts reporting reduced
    // motion but before its change listener runs. Keep that announcement
    // and the previous public totals for calculating the next delta.
    function onPreferenceChange() {
      resetGeometry(prior.current, effects.current);
      if (motionEnabled && !reduced.matches && announcement.current) announcement.current.textContent = "";
    }
    reduced.addEventListener("change", onPreferenceChange);
    return () => {
      resize.disconnect();
      owner.document.removeEventListener("visibilitychange", clear);
      reduced.removeEventListener("change", onPreferenceChange);
      clear();
    };
  }, [motionEnabled]);

  useLayoutEffect(() => {
    const layer = layerRef.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!layer || !root || !owner) return;
    const previous = prior.current;
    if (previous && previous.renderer !== renderer) resetGeometry(previous, effects.current);
    const advanced = Boolean(motion && previous && previous.motion.view !== motion.view);
    if (!motion || !previous || advanced || previous.layout !== layout || previous.edition !== edition || previous.motion.scope !== motion.scope) {
      prior.current = motion ? { motion, layout, renderer, prints, edition, matched, fans: captureFans(root),
        planes: planesInView(root), cards: cardsInView(root), wells: wellsInView(root) } : undefined;
    } else {
      previous.prints = prints;
      previous.matched = matched;
    }
    if (!motion || !previous || previous.edition !== edition || previous.motion.scope !== motion.scope || owner.document.visibilityState !== "visible"
      || (advanced && !consecutiveMotion(previous.motion, motion))) {
      for (const effect of effects.current.values()) discard(effect);
      effects.current.clear();
      if (announcement.current) announcement.current.textContent = "";
      return;
    }
    const departures = new Set(advanced ? recentPublicEvents(previous.motion, motion).map(departedRef) : []);
    for (const [key, effect] of effects.current) {
      const departed = effect.node.dataset.outcome === "values" && effect.node.dataset.outcomeRef
        && departures.has(effect.node.dataset.outcomeRef);
      const transfer = effect.transfer;
      const print = transfer?.to.zone === "bf" ? matched?.get(transfer.ref) : undefined;
      const withheld = print?.pending && "withheld" in print && print.withheld;
      if (!advanced && previous.layout === layout && !withheld) continue;
      const revoked = withheld || (transfer && !zoneShowsTransferCard(motion.view.state.players, transfer.to, transfer.ref))
        || (effect.valid && !effect.valid(motion));
      if (!departed && !revoked && anchored(effect)) continue;
      discard(effect);
      effects.current.delete(key);
    }
    for (const effect of effects.current.values()) effect.refresh?.(prints, matched);
    if (!advanced || (motion.view.receivedAt !== undefined && owner.performance.now() - motion.view.receivedAt > 400)) return;

    const reduced = !motionEnabled || prefersReducedMotion(owner);
    const notices: string[] = [];
    let rendered = 0;
    const cues = planOutcomeCues(previous.motion, motion);
    // ZoneMotionLayer owns opposing draws and exact pilot receipts.
    // A pilot batch without individual receipts can only move sleeves.
    if (!reduced && motion.view.events.some(event => event.c === "card.draw")) {
      const own = motion.view.principal.startsWith("pilot:") ? motion.view.principal.slice(6) : "";
      for (const draw of planZoneCues(previous.motion, motion, own)) {
        if (draw.kind === "draw" && draw.seat === own && !draw.refs.length) {
          cues.push({ kind: "pile", seat: draw.seat, from: "lib", to: "hand", count: draw.count });
        }
      }
    }
    // CueLayer owns the signed hit at contact. Do not also paint an
    // immediate net life or marked-damage badge over the same target.
    const activeHits = reduced ? [] : [...root.querySelectorAll<HTMLElement>(
      '[data-combat-cue][data-damage-revision="' + motion.view.viewRevision + '"]:not([data-contact-mode="amount"])',
    )];
    const held = combatReadouts(previous.motion, motion, new Set(activeHits.map(node => node.dataset.combatCue!)));
    const recipients = new Set(activeHits.map(node => node.dataset.damageRecipient));
    const aggregate = departureNotice(cues);
    if (reduced) for (const cue of cues) if (cue.kind === "return") notices.push("Card returned to Seat " + cue.seat + "’s hand.");
    const occupied = cues.some(cue => cue.kind === "destroy" || cue.kind === "leave")
      ? [...root.querySelectorAll("[data-scene-key]")].map(node => node.getBoundingClientRect()) : [];
    // Measure every destination against the same layout. Attaching one
    // effect at a time forces another style and layout pass for the next
    // graveyard, which can stall the first frame of a board wipe.
    const batch = layer.ownerDocument.createDocumentFragment();
    // A physical wave already carries every public departing face. A second
    // HTML transfer would reach the destination well before the wave did.
    const plans = renderer === "scene" && !reduced
      ? resolutionPlan(previous.motion, motion, new Set(previous.cards.keys())) : [];
    const carried = new Set(plans.flatMap(plan => plan.targets.filter(t => carriesDeparture(plan, t)).map(t => t.ref)));
    const lifeContact = new Map<string, number>();
    for (const plan of plans) for (const mark of plan.targets) {
      if (mark.kind === "seat" && (mark.gain || mark.loss)) {
        lifeContact.set(mark.seat, plan.source ? pacing.impact : plan.lifeSource ? pacing.drain : 142);
      }
    }
    const exiles = new Map<string, Transfer[]>();
    for (const cue of cues) if (cue.kind === "transfer" && cue.from.zone === "gy" && cue.to.zone === "ex"
      && cue.from.seat === cue.to.seat) {
      const group = exiles.get(cue.to.seat) ?? [];
      group.push(cue);
      exiles.set(cue.to.seat, group);
    }
    for (let cue of cues) {
      if (rendered >= 12) break;
      if (cue.kind === "values" && !cue.damage) {
        const duplicate = cue.ref ? recipients.has(cue.ref) && "marked damage"
          : held.has(cue.seat) && (cue.commander ? "commander damage" : "life");
        if (duplicate) {
          const changes = cue.changes.filter(change => change.name !== duplicate);
          if (!changes.length) continue;
          cue = { ...cue, changes };
        }
      }
      if ((cue.kind === "destroy" || cue.kind === "leave") && carried.has(cue.ref)) continue;
      const group = cue.kind === "transfer" && exiles.get(cue.to.seat);
      let started: Array<[string, Effect]>;
      if (group && cue.kind === "transfer" && group.includes(cue)) {
        if (group[0] !== cue) continue;
        const series = !reduced && exileSeries(batch, root, previous, motion, group, prints, matched);
        started = series ? [["exile:" + group[0].to.seat, series]] : playTransfer(batch, root, previous, motion, group[0], reduced, prints, matched);
      } else started = play(batch, root, previous, motion, cue, reduced, occupied, prints, sleeves, matched,
        cue.kind === "values" && !cue.damage && !cue.ref && !cue.commander ? lifeContact.get(cue.seat) : undefined);
      for (const [key, effect] of started) {
        const old = effects.current.get(key);
        if (old) { discard(old); effects.current.delete(key); }
        if (effects.current.size >= 16 && !old) {
          discard(effect);
          continue;
        }
        const masks = new Set(effect.masks);
        let landingName: string | undefined;
        let unmask: (() => void) | undefined;
        let cancelHandoff: (() => void) | undefined;
        if (!reduced && effect.transfer && (effect.node.dataset.outcome === "bottom" || effect.node.dataset.printFlight)) {
          const { ref, to } = effect.transfer;
          if (to.zone === "bf" && effect.anchor) {
            const card = publicFace(motion, to.seat, "bf", ref);
            const print = matched?.get(ref);
            if (!card || (print?.pending && "withheld" in print && print.withheld)) {
              discard(effect);
              continue;
            }
            const { n, cid, face, incarnation } = card;
            landingName = n;
            const turn = record(motion.view.state.turn).seq;
            const valid = effect.valid;
            effect.valid = next => {
              const live = publicFace(next, to.seat, "bf", ref);
              return !!live && live.n === n && live.cid === cid && live.face === face && live.incarnation === incarnation
                && record(next.view.state.turn).seq === turn && (!valid || valid(next));
            };
            effect.anchor.dataset.bottomArrival = ref;
            effect.node.dataset.landingDestination = ref;
          }
          masks.add(ref);
        }
        if (!reduced && masks.size) {
          const counts = flying.current;
          for (const ref of masks) counts.set(ref, (counts.get(ref) ?? 0) + 1);
          onZoneFlights(new Set(counts.keys()));
          const release = effect.release;
          unmask = () => {
            unmask = undefined;
            for (const ref of masks) {
              const remaining = (counts.get(ref) ?? 1) - 1;
              if (remaining) counts.set(ref, remaining);
              else counts.delete(ref);
            }
            onZoneFlights(new Set(counts.keys()));
          };
          effect.release = () => { cancelHandoff?.(); release?.(); unmask?.(); };
        }
        effects.current.set(key, effect);
        const finish = (painted: boolean) => {
          if (effects.current.get(key) === effect) {
            const landed = effect.node.dataset.landingDestination;
            releaseArrival(effect);
            if (landed && painted) root.dispatchEvent(new CustomEvent("meridian-touchdown", { detail: landed }));
            effects.current.delete(key);
          }
          effect.node.remove();
        };
        effect.animation.onfinish = () => {
          if (effects.current.get(key) !== effect) return;
          const ref = effect.node.dataset.landingDestination;
          const canvas = ref && renderer === "scene" &&
            root.querySelector<HTMLCanvasElement>("[data-field-paint] canvas:not([data-terrain-bridge])");
          if (!canvas || !ref || !landingName) { finish(true); return; }
          if (!anchored(effect)) { finish(false); return; }
          effect.node.dataset.awaitingSlab = ref;
          cancelHandoff = awaitSlab(canvas, ref, landingName, finish);
          unmask?.();
        };
      }
      if (!started.length) continue;
      rendered++;
      if (reduced) {
        if (cue.kind === "values") notices.push(valueLabels(cue).slice(0, 2).map(part => part.text).join(", "));
        else if (cue.kind === "leave" && cue.sacrifice) notices.push("Permanent sacrificed.");
        else if (cue.kind === "leave" && cue.stateDeath) notices.push("Creature died.");
        else if (cue.kind === "destroy") notices.push("Permanent destroyed.");
        else if (cue.kind === "bottom") notices.push(cue.destination === "bf"
          ? "Bottom card moved to the graveyard, then the battlefield." : "Bottom card moved to the graveyard.");
        else if (cue.kind === "mill") notices.push("Cards milled.");
        else if (cue.kind === "pile" || cue.kind === "tuck") notices.push(cue.count + (cue.count === 1 ? " card" : " cards") + " moved to " + transferNames[cue.to] + ".");
        else if (cue.kind === "transfer") notices.push("Card moved to " + transferNames[cue.to.zone] + ".");
      }
    }
    if (batch.hasChildNodes()) layer.append(batch);
    if (aggregate && announcement.current) {
      announcement.current.textContent = aggregate;
    } else if (reduced && announcement.current && notices.length) {
      announcement.current.textContent = notices.length === 1 ? notices[0] : notices.slice(0, 2).join(". ");
    }
  }, [motion, renderer, layout, motionEnabled, prints, matched, edition, sleeves, onZoneFlights]);

  return <>
    <div ref={layerRef} className={styles.layer} aria-hidden="true" />
    <span ref={announcement} className={styles.announcement} role="status" />
  </>;
}
