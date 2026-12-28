import type { Fan } from "../fanTravel.ts";
import type { BoardMotion } from "./../planCues.ts";
import type { OutcomeCue } from "./../planOutcomeMotion.ts";

export type Transfer = Extract<OutcomeCue, { kind: "transfer" }>;
export type PublicPrints = ReadonlyMap<string, { src: string; tapped?: boolean; landscape?: boolean }>;
export type Matched = ReadonlyMap<string, { src?: string; pending?: boolean }>;
export type Previous = {
  matched?: Matched;
  prints: PublicPrints;
  edition: string;
  motion: BoardMotion;
  layout?: object;
  renderer: "scene" | "flat";
  fans: Map<string, Fan>;
  planes: Map<string, string>;
  cards: Map<string, DOMRect>;
  wells: Map<string, DOMRect>;
};
export type Effect = {
  masks?: string[];
  refresh?: (prints: PublicPrints, matched?: Matched) => void;
  valid?: (motion: BoardMotion) => boolean;
  release?: () => void;
  node: HTMLElement;
  animation: Animation;
  anchor?: HTMLElement;
  rect?: DOMRect;
  transfer?: Transfer;
};

export const transferNames = {
  lib: "the library",
  hand: "hand",
  bf: "the battlefield",
  gy: "the graveyard",
  ex: "exile",
  cmd: "the command zone",
};

export const cardAnchor = "[data-scene-key][data-card-ref]:not([data-zone-well]):not([data-attachment-host]):not([data-outcome-grouped])";

export function cardsInView(root: HTMLElement) {
  const clip = root.getBoundingClientRect();
  return new Map([...root.querySelectorAll<HTMLElement>(cardAnchor)].flatMap(node => {
    const rect = node.getBoundingClientRect();
    return node.dataset.cardRef && rect.width && rect.height && rect.bottom > clip.top && rect.top < clip.bottom
      ? [[node.dataset.cardRef, rect]] as const : [];
  }));
}

export function planesInView(root: HTMLElement) {
  const planes = new Map<string, string>();
  for (const element of root.querySelectorAll<HTMLElement>("[data-zone-plane]")) {
    const { zonePlane, zoneWell, cardRef } = element.dataset;
    const key = zoneWell ? element.closest<HTMLElement>("[data-seat]")?.dataset.seat + ":" + zoneWell : cardRef;
    if (key && zonePlane) planes.set(key, zonePlane);
  }
  return planes;
}

export function wellsInView(root: HTMLElement) {
  const wells = new Map<string, DOMRect>();
  for (const node of root.querySelectorAll<HTMLElement>("[data-zone-well]")) {
    const seat = node.closest<HTMLElement>("[data-seat]")?.dataset.seat;
    const rect = node.getBoundingClientRect();
    if (seat && rect.width && rect.height) wells.set(seat + ":" + node.dataset.zoneWell, rect);
  }
  for (const seat of root.querySelectorAll<HTMLElement>("[data-seat]")) {
    const hand = seat.querySelector<HTMLElement>("[data-opponent-hand], [data-meridian-plinth] small");
    if (hand?.offsetWidth) wells.set(seat.dataset.seat + ":hand", hand.getBoundingClientRect());
  }
  return wells;
}

export function overlaps(a: DOMRect, b: DOMRect) {
  return a.right > b.left + 2 && b.right > a.left + 2 && a.bottom > b.top + 2 && b.bottom > a.top + 2;
}

export function unoccupiedSource(from: DOMRect, table: DOMRect, occupied: readonly DOMRect[]) {
  if (!occupied.some(rect => overlaps(rect, from))) return from;
  // A packed lane can immediately move another permanent into the vacated slot.
  // Keep the fracture outside the new card rather than outlining that card.
  const width = Math.min(from.width, 26), height = Math.min(from.height, 34);
  const middleX = from.left + (from.width - width) / 2;
  const middleY = from.top + (from.height - height) / 2;
  return [
    new DOMRect(middleX, from.bottom + 6, width, height),
    new DOMRect(from.right + 6, middleY, width, height),
    new DOMRect(from.left - width - 6, middleY, width, height),
    new DOMRect(middleX, from.top - height - 6, width, height),
  ].find(rect => rect.left >= table.left && rect.right <= table.right && rect.top >= table.top && rect.bottom <= table.bottom
    && !occupied.some(card => overlaps(rect, card)));
}

export function seatAnchor(root: HTMLElement, seat: string, child: string) {
  return root.querySelector<HTMLElement>("[data-seat='" + CSS.escape(seat) + "'] " + child);
}

export function signed(value: number) {
  return value < 0 ? "−" + Math.abs(value) : "+" + value;
}

export function valueLabels(cue: Extract<OutcomeCue, { kind: "values" }>) {
  const matching = new Set(cue.ref ? ["marked damage", "loyalty", "defense"] : ["life"]);
  const changes = cue.changes.filter(({ name, delta }) => {
    const pointChange = name === "marked damage" ? delta : -delta;
    return !cue.damage || !matching.has(name) || pointChange !== cue.damage;
  });
  return [
    ...(cue.damage ? [{ text: cue.damage + " damage", kind: "loss" }] : []),
    ...changes.map(part => ({
      text: signed(part.delta) + " " + part.name,
      kind: part.name === "life" ? (part.delta > 0 ? "gain" : "loss") : undefined,
    })),
  ].slice(0, 4);
}

export function shell(layer: DocumentFragment, css: string, cue: OutcomeCue) {
  const node = layer.ownerDocument.createElement("div");
  node.className = css;
  node.dataset.outcome = cue.kind;
  if ("seat" in cue) node.dataset.outcomeSeat = cue.seat;
  if ("ref" in cue) node.dataset.outcomeRef = cue.ref;
  layer.append(node);
  return node;
}

export function box(rect: DOMRect, root: DOMRect): Keyframe {
  return {
    left: rect.left - root.left + "px",
    top: rect.top - root.top + "px",
    width: rect.width + "px",
    height: rect.height + "px",
  };
}

export function releaseArrival(effect: Effect) {
  effect.release?.();
  if (effect.anchor?.dataset.bottomArrival && effect.anchor.dataset.bottomArrival === effect.node.dataset.outcomeRef) {
    delete effect.anchor.dataset.bottomArrival;
  }
}

export function discard(effect: Effect) {
  releaseArrival(effect);
  effect.animation.cancel();
  effect.node.remove();
}

export function anchored(effect: Effect) {
  const { anchor, rect } = effect;
  if (!anchor || !rect) return true;
  if (!anchor.isConnected) return false;
  const position = anchor.getBoundingClientRect();
  return position.x === rect.x && position.y === rect.y && position.width === rect.width && position.height === rect.height;
}

// Geometry can be discarded when the WebGL scene takes over from the flat
// table. It is still the same public event for the live region.
export function resetGeometry(previous: Previous | undefined, effects: Map<string, Effect>) {
  for (const item of effects.values()) discard(item);
  effects.clear();
  if (previous) {
    previous.layout = undefined;
    previous.cards.clear();
    previous.fans.clear();
    previous.planes.clear();
    previous.wells.clear();
  }
}
