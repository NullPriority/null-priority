import { list, record } from "../../choices";
import type { BoardPrint } from "../../MatchArtwork";
import type { BoardMotion } from "./planCues";
import type { ZoneCue } from "./planZoneMotion";
import type { Fan } from "./fanTravel";
import type { Launch } from "./flightFrames";
import type { HandLift, Held, PendingCast } from "./tableau";
import { continuesCast, riseDuration, spellLanding, tableauSpells } from "./cardTravel";
import type { StackCue } from "./planStackMotion";
import styles from "./zoneMotion.module.css";

// A public arrival and its first trigger can be separate packets. Keep the
// destination and source position while the new print is being authorized.
export const landArtWait = 5000;

type Land = Extract<ZoneCue, {kind:"land"}>;
type Arrival = Land | { kind: "library"; seat: string; ref: string; land: boolean; hidden: boolean; plane?: string }
  | { kind: "direct"; seat: string; ref: string; stackRef: string; cast: boolean; lift?: HandLift } | { kind: "resolve"; seat: string; ref: string; stackRef: string };
type Waiting = {
  cue: Arrival; identity: string; source?: DOMRect; fan?: Fan; marker: HTMLElement; deadline: number;
};
type Origin = {motion: BoardMotion; sources: Map<string, DOMRect>; fans: Map<string, Fan>; casts?: Map<string, PendingCast>};
export type LiftedFace = { ref: string; src: string };

function publicIdentity(motion: BoardMotion, cue: Arrival, edition: string) {
  const player = record(record(motion.view.state.players)[cue.seat]);
  const face = list(player.bf).map(record).find(card => card.id === cue.ref);
  if (!face || face.fd || face.phased_out || !face.n || face.n === "?" || player.in === 0 || player.in === false) return;
  return JSON.stringify([edition, cue.seat, cue.ref, face.cid, face.n, face.face ?? 0]);
}

// Only preserve pixels already visible at the departure point. Never carry
// a live button, a private hand reference or an old URL to the destination.
export function holdDeparture(layer: HTMLElement, source: Launch, src: string) {
  const image = layer.ownerDocument.createElement("img");
  const bounds = layer.getBoundingClientRect();
  image.className = styles.card;
  image.dataset.departingFace = "";
  image.alt = "";
  image.decoding = "sync";
  image.src = src;
  Object.assign(image.style, { left: source.x - bounds.x + "px", top: source.y - bounds.y + "px",
    width: source.width + "px", height: source.height + "px", transform: "rotate(" + (source.angle ?? 0) + "deg)", pointerEvents: "none" });
  layer.append(image);
  // A slow lookup must never leave a stray picture over a live table.
  const timer = layer.ownerDocument.defaultView!.setTimeout(() => image.remove(), 450);
  return () => { layer.ownerDocument.defaultView?.clearTimeout(timer); image.remove(); };
}

export class LandingFlights {
  private waiting = new Map<string, Waiting & { release?: () => void }>();

  clear() {
    for (const entry of this.waiting.values()) { entry.release?.(); entry.marker.remove(); }
    this.waiting.clear();
  }

  private add(layer: HTMLElement, cue: Arrival, motion: BoardMotion, edition: string, now: number,
    source?: DOMRect, fan?: Fan, departing?: string) {
    const identity = publicIdentity(motion, cue, edition);
    if (!identity || this.waiting.has(cue.ref) || this.waiting.size >= 4) return;
    const marker = layer.ownerDocument.createElement("span");
    marker.hidden = true;
    marker.dataset.landingDestination = cue.ref;
    if (cue.kind === "land") marker.dataset.waitingLand = "";
    layer.append(marker);
    const release = source && departing ? holdDeparture(layer, source, departing) : undefined;
    this.waiting.set(cue.ref, {cue, identity, marker, deadline: now + landArtWait, source, fan, release});
  }

  queue(layer: HTMLElement, cue: Extract<Arrival, { kind: "library" | "direct" }>, motion: BoardMotion,
    edition: string, now: number, source?: DOMRect) {
    this.add(layer, cue, motion, edition, now, source);
  }

  play(layer: HTMLElement, cue: Land, previous: Origin, motion: BoardMotion, edition: string, now: number,
    lifted?: LiftedFace, well?: DOMRect) {
    const count = (m: BoardMotion) => record(record(m.view.state.players)[cue.seat]).hand_n;
    const before = count(previous.motion);
    const remote = motion.view.principal !== "pilot:" + cue.seat && (cue.origin === "hand"
      || cue.origin === "arrival" && typeof before === "number" && count(motion) === before - 1);
    const local = motion.view.principal === "pilot:" + cue.seat && cue.origin === "hand" && lifted?.ref === cue.ref;
    let departed: string | undefined;
    if (local) {
      const cards = (m: BoardMotion, zone: "hand" | "bf") =>
        list(record(record(m.view.state.players)[cue.seat])[zone]).map(record).find(card => card.id === cue.ref);
      const old = cards(previous.motion, "hand"), next = cards(motion, "bf");
      if (old && next && old.cid && old.cid === next.cid && old.n === next.n &&
        Number(old.face ?? 0) === Number(next.face ?? 0)) departed = lifted.src;
    }
    const bounds = layer.getBoundingClientRect();
    const width = Math.min(126, bounds.height * .125);
    const hand = cue.origin === "hand" && motion.view.principal === "pilot:" + cue.seat && bounds.width
      ? new DOMRect(bounds.left + (bounds.width - width) / 2, bounds.bottom - width, width, width * 1.396) : undefined;
    this.add(layer, cue, motion, edition, now, previous.sources.get(cue.ref) ?? well ?? hand,
      remote ? previous.fans.get(cue.seat) : undefined, departed);
  }

  resolve(layer: HTMLElement, cue: StackCue, previous: Origin, motion: BoardMotion, edition: string,
    now: number, held: Held | undefined, pending: boolean) {
    const spell = held?.spell ?? tableauSpells(previous.motion).find(s => s.ref === cue.ref);
    const arrival = spell && spellLanding(spell, motion, cue);
    if (!arrival || !spell) return;
    const fan = !held && record(spell.card.trace).origin === "hand" ? previous.fans.get(spell.seat) : undefined;
    // A spell already on the stack at first paint has no held tableau
    // node. Lift above its confirmed destination instead of skipping it.
    const image = held?.node.querySelector("img");
    const source = held?.node.getBoundingClientRect();
    const departing = pending && image?.naturalWidth && !held?.node.dataset.fallbackTitle ? image.currentSrc : undefined;
    if (record(spell.card.trace).origin === "command") {
      const cast = previous.casts?.get(cue.ref);
      const delayed = !held && cast && continuesCast(cast.spell, spell) && cast.source;
      // A fast pass may resolve before the rise ends. Finish the exact
      // keyframes at their current time instead of dropping from mid-air.
      const flight = held?.flight, effect = flight?.effect;
      const elapsed = Number(flight?.currentTime ?? 0);
      const rising = held && held.node.dataset.flightRef === cue.ref && effect instanceof KeyframeEffect
        && effect.getTiming().duration === riseDuration && elapsed < riseDuration;
      if (delayed || rising) {
        const style = held?.node.style;
        const lift = rising && style ? { ref: arrival.ref, elapsed, frames: effect.getKeyframes(),
          left: style.left, top: style.top, width: style.width } : undefined;
        this.add(layer, {kind:"direct", ref:arrival.ref, seat:arrival.seat, stackRef:cue.ref, cast:true, lift},
          motion, edition, now, delayed || source, undefined, departing);
        return;
      }
    }
    this.add(layer, {kind:"resolve", ref:arrival.ref, seat:arrival.seat, stackRef:cue.ref}, motion, edition, now,
      source, fan, departing);
  }

  ready(motion: BoardMotion, edition: string, matched: ReadonlyMap<string, BoardPrint> | undefined, now: number) {
    const ready: Waiting[] = [];
    for (const [ref, entry] of this.waiting) {
      const current = matched?.get(ref);
      if (now <= entry.deadline && entry.identity === publicIdentity(motion, entry.cue, edition) && !(current?.pending && current.withheld)) {
        if (current?.pending) continue;
        ready.push(entry);
      }
      entry.release?.();
      entry.marker.remove();
      this.waiting.delete(ref);
    }
    return ready;
  }
}
