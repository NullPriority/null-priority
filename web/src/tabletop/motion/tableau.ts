import { visibleCardImageUrl } from "../../CardSurface";
import type { BoardPrint } from "../../MatchArtwork";
import { list, record } from "../../choices";
import { publicSpellTitle } from "./publicSpellTitle";
import { continuesCast, localCastOrigin, pileCastOrigin, riseDuration, spellContact, spellPrintDestination, tableauSpace, tableauSpells, type Spell } from "./cardTravel";
import { commandSource } from "./zoneMotion/zoneDom";
import { revealFromFan, type Fan } from "./fanTravel";
import { turnPrint } from "./zoneMotion/faceFlight";
import { flightFrames } from "./flightFrames";
import type { BoardMotion } from "./planCues";
import type { StackCue } from "./planStackMotion";
import styles from "./zoneMotion.module.css";

// React DOM and the 3D renderer commit independently. Hold only the
// coordinates of a publicly displayed spell for its exact departure frame.
const handoffs=new WeakMap<HTMLElement, {view:BoardMotion["view"]; slots:Map<string,DOMRect>}>();
export function leavingRect(root:HTMLElement, motion:BoardMotion, ref:string) {
  const record=handoffs.get(root);
  return record?.view===motion.view ? record.slots.get(ref) : undefined;
}

export function clearPickups(root: HTMLElement) {
  for (const node of root.querySelectorAll("[data-spell-pickup]")) node.remove();
}

// A simultaneous draw may await private artwork. The already-visible
// resolving spell has its own public clock and must leave independently.
export function retireResolved(held: Map<string, Held>, root: HTMLElement, motion: BoardMotion,
  cues: StackCue[], matched?: ReadonlyMap<string, BoardPrint>) {
  const prior = handoffs.get(root);
  if (prior?.view !== motion.view) clearPickups(root);
  const slots = prior?.view === motion.view ? prior.slots : new Map<string, DOMRect>();
  for (const [ref, card] of held) {
    const cue = cues.find(c => c.ref === ref && c.kind !== "enter");
    const to = cue && spellPrintDestination(card.spell, motion, cue);
    if (!to || (to.zone !== "gy" && to.zone !== "ex")) continue;
    const print = matched?.get(to.ref);
    if (root.dataset.fieldRenderer !== "webgl" || (print?.pending && print.withheld)) continue;
    const rect = card.node.getBoundingClientRect();
    if (!rect.width || !rect.height) continue;
    slots.set(ref, rect);
    card.flight?.pause();
    const node = card.node;
    node.inert = true;
    node.style.pointerEvents = "none";
    node.setAttribute("aria-hidden", "true");
    delete node.dataset.tableauRef;
    delete node.dataset.tableauDepth;
    node.style.filter = "none";
    node.dataset.spellPickup = motion.view.viewRevision + "/" + ref;
    root.ownerDocument.defaultView?.setTimeout(() => dismiss(card), 750);
    held.delete(ref);
  }
  handoffs.set(root, { view: motion.view, slots });
}

// Preserve the lift progress when confirmation beats the first animation.
export type HandLift = { ref: string; elapsed: number; frames?: Keyframe[]; left: string; top: string; width: string };

export type PendingCast = { spell: Spell; source?: DOMRect; fan?: Fan; siege?: Fan };

// A transforming Battle has two public prints. Only pair the unique
// face-up departure with the matching, newly projected reverse.
export function siegeDeparture(root: HTMLElement, previous: { motion: BoardMotion; sources: Map<string, DOMRect>;
  prints: ReadonlyMap<string, {src: string}> }, current: BoardMotion, spell: Spell): Fan | undefined {
  if (spell.card.face !== 1 || record(spell.card.trace).origin !== "exile") return;
  const pile = pileCastOrigin(previous.motion, current, spell);
  if (pile?.zone !== "ex") return;
  const rows = (m: BoardMotion) => list(record(record(m.view.state.players)[pile.seat]).ex).map(record);
  const kept = new Set(rows(current).map(card => card.id));
  const card = rows(previous.motion).find(c => c.cid === spell.card.cid && !c.fd && !c.phased_out &&
    !c.face && c.n && c.n !== "?" && typeof c.id === "string" && !kept.has(c.id));
  if (!card || typeof card.id !== "string") return;
  const rect = previous.sources.get(card.id) ?? root.querySelector("[data-seat='" + CSS.escape(pile.seat) +
    "'] [data-zone-well='ex']")?.getBoundingClientRect();
  const sleeve = previous.prints.get(card.id)?.src ?? visibleCardImageUrl(card, "png", previous.motion.view, 976);
  if (rect?.width && sleeve) return { rect, sleeve };
}
export type Held = { spell: Spell; node: HTMLElement; src: string; flight?: Animation };

export function dismiss(card: Held) {
  card.flight?.cancel();
  card.node.remove();
}

export function stage(root: HTMLElement, field: DOMRect, depth: number, caster: string) {
  const compact = root.closest("[data-compact-table]");
  const region = compact && root.querySelector<HTMLElement>("section[data-seat='" + CSS.escape(caster) + "']")?.getBoundingClientRect();
  if (compact && !region?.width) return;
  const obstacles = Array.from(root.querySelectorAll(
    "[data-scene-key], [data-meridian-avatar], [data-meridian-plinth], [data-seat-target], [data-compact-stack], [data-fan-occluder]:is(button), [data-lane-caption], [data-lane-caption] + *",
  )).flatMap(node => {
    const r = node.getBoundingClientRect();
    return r.width && r.height ? [{ x: r.left - field.left, y: r.top - field.top, width: r.width, height: r.height }] : [];
  });
  return tableauSpace(field.width, field.height, obstacles, depth, region ? {
    x: region.x - field.x, y: region.y - field.y, width: region.width, height: region.height,
  } : undefined);
}

export function presentSpells(
  held: Map<string, Held>, layer: HTMLElement, previous: { casts?: Map<string, PendingCast>; hovering?: HandLift; motion: BoardMotion; sources: Map<string, DOMRect>; fans: Map<string, Fan>; prints: ReadonlyMap<string, {src: string}> },
  motion: BoardMotion, cues: StackCue[], matched?: ReadonlyMap<string, BoardPrint>, followed?: string,
) {
  const root = layer.parentElement!;
  const slots=new Map<string,DOMRect>();
  for (const [ref,card] of held) {
    const r=card.node.getBoundingClientRect();
    if(r.width && r.height) slots.set(ref,r);
  }
  retireResolved(held, root, motion, cues, matched);
  const handoff = handoffs.get(root)!;
  for (const [ref, rect] of slots) if (!handoff.slots.has(ref)) handoff.slots.set(ref, rect);
  const stack=list(motion.view.state.stack).map(record);
  const spells = tableauSpells(motion);
  if (!spells.length && !held.size) return;
  const field = root.getBoundingClientRect();
  const space = spells.length && (!followed || followed === spells[0].seat)
    ? stage(root, field, spells.at(-1)!.depth, spells[0].seat) : undefined;
  for (const [ref, card] of held) {
    const live = spells.find(s => s.ref === ref);
    if (space && live && !matched?.get(ref)?.pending && card.spell.seat === live.seat && card.spell.card.n === live.card.n
      && live.card.cid===card.spell.card.cid && live.card.face===card.spell.card.face)continue;
    dismiss(card);
    held.delete(ref);
  }
  if (!space) return;
  for (const spell of spells) {
    const { ref, depth, seat, card } = spell;
    if (matched?.get(ref)?.pending) continue;
    const src = matched?.get(ref)?.src ?? visibleCardImageUrl(card, "png", motion.view, 976);
    if (!src) continue;
    let item = held.get(ref);
    const existing = slots.get(ref);
    if (!item) {
      const node = root.ownerDocument.createElement("button");
      node.type = "button";
      // The keyboard equivalent is the inspect button in the stack rail.
      node.tabIndex = -1;
      node.setAttribute("aria-label","Show casting details for " + String(card.n));
      node.className = styles.held;
      node.dataset.tableauRef = ref;
      const image = root.ownerDocument.createElement("img");
      image.alt = "";
      image.decoding = "sync";
      image.onerror = () => {
        if (held.get(ref)?.node === node && !node.dataset.fallbackTitle) {
          node.dataset.fallbackTitle = "true";
          image.src = publicSpellTitle(String(card.n)).toDataURL();
        }
      };
      image.src = src;
      node.append(image);
      layer.append(node);
      item = { node, src, spell };
      held.set(ref, item);
    }
    const { node } = item;
    if(item.src!==src){
      item.src=src;
      const image=node.querySelector("img");
      delete node.dataset.fallbackTitle;
      if(image)image.src=src;
    }
    if(matched?.has(ref) && !matched.get(ref)?.pending)node.dataset.customPrint="true";else delete node.dataset.customPrint;


    node.dataset.tableauDepth = String(depth);
    const copies=card.kind==="spell_copy"?stack.filter(s=>s.kind==="spell_copy"&&s.n===card.n&&s.cid===card.cid&&s.ctl===seat&&!s.fd).length:0;
    node.dataset.tableauCaption = copies ? (copies===1?"1 copy":copies+" copies")+" · "+seat : seat + " · Stack " + (depth + 1);
    if (typeof card.x === "number") node.dataset.tableauCaption += " · X = " + card.x;
    const width = space.width * (1 - .065 * depth);
    const left = space.x - depth * space.width * .205, top = space.y + depth * space.height * .03;
    const shifted = existing && (depth !== item.spell.depth || Math.abs(parseFloat(node.style.left) - left) > .1
      || Math.abs(parseFloat(node.style.top) - top) > .1 || Math.abs(parseFloat(node.style.width) - width) > .1);
    item.spell = spell;
    Object.assign(node.style, {
      left: left + "px", top: top + "px",
      width: width + "px", height: width * 1.396 + "px", zIndex: String(7 - depth),
    });
    const pending = previous.casts?.get(ref);
    const carried = pending && (continuesCast(pending.spell, spell) ||
      pending.siege && pending.spell.seat === seat && pending.spell.card.cid === card.cid &&
      pending.spell.card.face === card.face && pending.spell.card.n === card.n && record(card.trace).origin === "exile")
      ? pending : undefined;
    const entering = !existing && (carried || cues.some(cue => cue.ref === ref && cue.kind === "enter"));
    if (!entering && !shifted) continue;
    const local = entering && localCastOrigin(previous.motion, motion, spell);
    const hand = record(card.trace).origin === "hand" && card.kind === "spell";
    const fan = hand && entering && motion.view.principal !== "pilot:" + seat ? carried?.fan ?? previous.fans.get(seat) : undefined;
    const siege = entering && (carried?.siege ?? siegeDeparture(root, previous, motion, spell));
    const pile = entering && pileCastOrigin(previous.motion, motion, spell);
    const well = pile && (pile.zone === "cmd" ? commandSource(root, previous.sources, pile.seat)
      : root.querySelector("[data-seat='" + CSS.escape(pile.seat) + "'] [data-zone-well='" + pile.zone + "']")?.getBoundingClientRect());
    const copied = record(record(card.trace).source).ref;
    const copyOrigin = card.kind === "spell_copy" && typeof copied === "string" && slots.get(copied);
    const origin = shifted ? existing : (siege && siege.rect) || fan?.rect || carried?.source || (local && previous.sources.get(local)) ||
      well || copyOrigin ||
      (hand ? root.querySelector("[data-seat='" + CSS.escape(seat) + "'] [data-meridian-plinth] small")?.getBoundingClientRect() : undefined);
    if (!origin?.width || !origin.height) continue;
    item.flight?.cancel();
    // The layer shares the field's origin. Re-reading the new button
    // here would flush style and layout once for every spell copy.
    const dest = new DOMRect(field.x + left, field.y + top, width, width * 1.396);
    const from = siege ? origin : origin.width / origin.height > 1.1
      ? new DOMRect(origin.x + origin.width / 2 - origin.height * .36, origin.y, origin.height * .72, origin.height)
      : origin;
    node.dataset.flightRef = ref;
    const frames = flightFrames(from, dest, false, "cast");
    if (siege) {
      node.dataset.siegeFlip = ref;
      for (const frame of frames) delete frame.boxShadow;
      const clear = turnPrint(node, siege.sleeve, spellContact);
      item.flight = node.animate(frames, { duration: spellContact });
      const finish = () => {
        clear();
        delete node.dataset.siegeFlip;
        delete node.dataset.flightRef;
      };
      void item.flight.finished.then(finish, finish);
      continue;
    }
    const lift = local && previous.hovering?.ref === local ? previous.hovering : undefined;
    if (lift?.frames && lift.left === node.style.left && lift.top === node.style.top && lift.width === node.style.width) {
      item.flight = node.animate(lift.frames, { duration: riseDuration });
      item.flight.currentTime = lift.elapsed;
      item.flight.onfinish = () => { delete node.dataset.flightRef; };
      continue;
    }
    // A settled draft or a newly occupied slot needs only a short adjustment.
    const settling = shifted || Boolean(lift);
    item.flight = fan ? revealFromFan(node, fan, dest, riseDuration) : node.animate(settling ? [frames[0], frames.at(-1)!] : frames,
      { duration: settling ? 205 : riseDuration, easing: settling ? "ease-out" : "linear" });
    item.flight.onfinish = () => { delete node.dataset.flightRef; };
  }
}
