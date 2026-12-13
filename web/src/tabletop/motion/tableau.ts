import { visibleCardImageUrl } from "../../CardSurface";
import type { BoardPrint } from "../../MatchArtwork";
import { list, record } from "../../choices";
import { localCastOrigin, riseDuration, tableauSpace, tableauSpells, type Spell } from "./cardTravel";
import { revealFromFan, type Fan } from "./fanTravel";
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

export type Held = { spell: Spell; node: HTMLElement; src: string; flight?: Animation };

export function dismiss(card: Held) {
  card.flight?.cancel();
  card.node.remove();
}

function stage(root: HTMLElement, depth: number) {
  const field = root.getBoundingClientRect();
  const obstacles = Array.from(root.querySelectorAll(
    "[data-scene-key], [data-meridian-avatar], [data-meridian-plinth], [data-seat-target], [data-compact-stack], [data-fan-occluder]:is(button)",
  )).flatMap(node => {
    const r = node.getBoundingClientRect();
    return r.width && r.height ? [{ x: r.left - field.left, y: r.top - field.top, width: r.width, height: r.height }] : [];
  });
  return tableauSpace(field.width, field.height, obstacles, depth);
}

export function presentSpells(
  held: Map<string, Held>, layer: HTMLElement, previous: { motion: BoardMotion; sources: Map<string, DOMRect>; fans: Map<string, Fan> },
  motion: BoardMotion, cues: StackCue[], matched?: ReadonlyMap<string, BoardPrint>,
) {
  const root = layer.parentElement!;
  const slots=new Map<string,DOMRect>();
  for (const [ref,card] of held) {
    const r=card.node.getBoundingClientRect();
    if(r.width && r.height) slots.set(ref,r);
  }
  handoffs.set(root,{view:motion.view,slots});
  const stack=list(motion.view.state.stack).map(record);
  const spells = tableauSpells(motion);
  const space = spells.length ? stage(root, spells.at(-1)!.depth) : undefined;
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
    const existing = item?.node.getBoundingClientRect();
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
        if (held.get(ref)?.node === node) {
          dismiss(held.get(ref)!);
          held.delete(ref);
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
      if(image)image.src=src;
    }
    if(matched?.has(ref) && !matched.get(ref)?.pending)node.dataset.customPrint="true";else delete node.dataset.customPrint;
    const shifted = existing && depth !== item.spell.depth;
    item.spell = spell;
    node.dataset.tableauDepth = String(depth);
    const copies=card.kind==="spell_copy"?stack.filter(s=>s.kind==="spell_copy"&&s.n===card.n&&s.cid===card.cid&&s.ctl===seat&&!s.fd).length:0;
    node.dataset.tableauCaption = copies ? (copies===1?"1 copy":copies+" copies")+" · "+seat : seat + " · Stack " + (depth + 1);
    if (typeof card.x === "number") node.dataset.tableauCaption += " · X = " + card.x;
    const width = space.width * (1 - .065 * depth);
    Object.assign(node.style, {
      left: space.x - depth * space.width * .205 + "px", top: space.y + depth * space.height * .03 + "px",
      width: width + "px", height: width * 1.396 + "px", zIndex: String(7 - depth),
    });
    const entering = !existing && cues.some(cue => cue.ref === ref && cue.kind === "enter");
    if (!entering && !shifted) continue;
    const local = entering && localCastOrigin(previous.motion, motion, spell);
    const hand = record(card.trace).origin === "hand" && card.kind === "spell";
    const fan = hand && entering && motion.view.principal !== "pilot:" + seat ? previous.fans.get(seat) : undefined;
    const origin = shifted ? existing : fan?.rect || (local && previous.sources.get(local)) ||
      (hand ? root.querySelector("[data-seat='" + CSS.escape(seat) + "'] [data-meridian-plinth] small")?.getBoundingClientRect() : undefined);
    if (!origin?.width || !origin.height) continue;
    item.flight?.cancel();
    const dest = node.getBoundingClientRect();
    const from = origin.width / origin.height > 1.1
      ? new DOMRect(origin.x + origin.width / 2 - origin.height * .36, origin.y, origin.height * .72, origin.height)
      : origin;
    node.dataset.flightRef = ref;
    const frames = flightFrames(from, dest, false, "cast");
    item.flight = fan ? revealFromFan(node, fan, dest, riseDuration) : node.animate(shifted ? [frames[0], frames.at(-1)!] : frames,
      { duration: shifted ? 205 : riseDuration, easing: shifted ? "ease-out" : "linear" });
    item.flight.onfinish = () => { delete node.dataset.flightRef; };
  }
}
