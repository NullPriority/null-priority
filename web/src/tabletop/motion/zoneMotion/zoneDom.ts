import { list, record } from "../../../choices";
import { handDeparture, measureHandFace } from "../handDeparture";
import type { DrawIdentity } from "./../drawFlight.ts";
import type { BoardMotion } from "./../planCues.ts";
import type { Fan } from "./../fanTravel.ts";
import type { LiftedFace } from "./../landFlights.ts";
import type { HandLift, PendingCast } from "./../tableau.ts";

export type ZonePrint = { src: string; slot: string; tapped: boolean; landscape: boolean; mask: boolean; attachment?: boolean };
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
  concealed?: { seat: string; total: number; sleeve: string };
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
    if (node.dataset.cardRef) {
      const box = node.getBoundingClientRect();
      if (!box.width || !box.height) continue;
      // Partners share a well. Keep its old table position even when the
      // command-zone representative or the layout changes on commitment.
      if (node.dataset.zoneWell === "cmd") {
        const seat = node.closest<HTMLElement>("[data-seat]")?.dataset.seat;
        if (seat) result.set("cmd:" + seat, box);
      } else result.set(node.dataset.cardRef, box);
    }
  }
  const bottom = root.getBoundingClientRect().bottom;
  for (const [ref, node] of fanFaces(root)) {
    const pose = measureHandFace(node);
    const box = pose ? Object.assign(pose.rect, {angle:pose.angle}) : node.getBoundingClientRect();
    // The hand hides most of the print below the table edge.
    if (box.width && box.height && box.top < bottom) result.set(ref, box);
  }
  return result;
}

export function seatPart(root: HTMLElement, seat: string, selector: string) {
  return root.querySelector<HTMLElement>("[data-seat='" + CSS.escape(seat) + "'] " + selector);
}

export function commandSource(root: HTMLElement, sources: Map<string, DOMRect>, seat: string) {
  return sources.get("cmd:" + seat) ?? seatPart(root, seat, "[data-zone-well='cmd']")?.getBoundingClientRect();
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

export function captureDeparture(root: HTMLElement, previous: Frame, edition: string, ownSeat: string) {
  if (previous.edition !== edition || previous.motion.view.principal !== "pilot:" + ownSeat) return;
  const hand = list(record(record(previous.motion.view.state.players)[ownSeat]).hand);
  for (const { id: ref, fd } of hand.map(record)) {
    if (typeof ref !== "string" || fd) continue;
    const pose = handDeparture(root, ref);
    if (pose) previous.sources.set(ref, Object.assign(pose.rect, { angle: pose.angle }));
  }
  // Capture the painted pose before the parent retires its local preview.
  const preview = root.querySelector<HTMLElement>("[data-hand-departure]");
  if (preview?.dataset.handDeparture) {
    const ref = preview.dataset.handDeparture;
    const pose = !preview.dataset.flightRef && measureHandFace(preview);
    previous.sources.set(ref, pose ? Object.assign(pose.rect, { angle: pose.angle }) : preview.getBoundingClientRect());
    if (preview.dataset.flightRef) {
      const lift = preview.getAnimations()[0];
      const { left, top, width } = preview.style;
      previous.hovering = { ref, left, top, width, elapsed: Number(lift?.currentTime ?? 0),
        frames: lift?.effect instanceof KeyframeEffect ? lift.effect.getKeyframes() : undefined };
    }
    const image = preview.querySelector("img");
    if (image?.naturalWidth && image.currentSrc) previous.lifted = { ref, src: image.currentSrc };
  }
}
