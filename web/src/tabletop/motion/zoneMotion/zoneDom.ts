import type { DrawIdentity } from "./../drawFlight.ts";
import type { BoardMotion } from "./../planCues.ts";
import type { Fan } from "./../fanTravel.ts";
import type { LiftedFace } from "./../landFlights.ts";
import type { HandLift, PendingCast } from "./../tableau.ts";

export type ZonePrint = { src: string; slot: string; tapped: boolean; landscape: boolean; mask: boolean };
export type Frame = {
  casts?: Map<string, PendingCast>;
  hovering?: HandLift;
  edition: string;
  lifted?: LiftedFace;
  motion: BoardMotion;
  fans: Map<string, Fan>;
  sources: Map<string, DOMRect>;
  prints: ReadonlyMap<string, ZonePrint>;
  slots: Map<string, DOMRect>;
};
export type Flight = {
  bounds: DOMRect;
  draw?: DrawIdentity & { front: HTMLImageElement; original?: string };
  released?: boolean;
  dispose?: () => void;
  land?: string;
  target?: ZonePrint;
  hand: HTMLElement[];
  animation: Animation;
  image: HTMLImageElement;
};

export function fanFaces(root: HTMLElement) {
  const faces = new Map<string, HTMLElement>();
  for (const node of root.querySelectorAll<HTMLElement>("[data-fan-face]")) {
    if (node.dataset.fanFace) faces.set(node.dataset.fanFace, node);
  }
  return faces;
}

export function positionSources(root: HTMLElement) {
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

export function seatPart(root: HTMLElement, seat: string, selector: string) {
  return root.querySelector<HTMLElement>("[data-seat='" + CSS.escape(seat) + "'] " + selector);
}

export function battlefieldSlots(root: HTMLElement) {
  const slots = new Map<string, DOMRect>();
  for (const node of root.querySelectorAll<HTMLElement>("[data-scene-key][data-card-ref]:not([data-zone-well]):not([data-attachment-host])")) {
    const box = node.getBoundingClientRect();
    if (box.width && box.height) slots.set(node.dataset.sceneKey!, box);
  }
  return slots;
}

export function pulse(node?: HTMLElement | null, reduced = false) {
  node?.animate([
    { outline: "2px solid #f4d495", outlineOffset: "2px" },
    { outline: "2px solid transparent", outlineOffset: "2px" },
  ], reduced ? 330 : 240);
}
