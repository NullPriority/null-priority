import { revealFromFan, type Fan } from "../fanTravel";
import type { HandLift } from "../tableau";
import { landContact, spellContact, releaseDuration, riseDuration } from "../cardTravel";
import { flightFrames, type Launch } from "../flightFrames";
import type { ZoneCue } from "../planZoneMotion";
import { tapDuration } from "../planTapMotion";
import type { Flight } from "./zoneDom";
import styles from "../zoneMotion.module.css";

export function animateCard(root: HTMLElement, layer: HTMLElement, from: Launch, to: DOMRect, src: string,
  cue: Extract<ZoneCue, {kind:"land"}> | { kind: "resolve" | "turn"; ref: string }, tapped: boolean, landscape = false): Flight {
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
  const width = tapped || landscape ? to.height : to.width, height = tapped || landscape ? to.width : to.height;
  Object.assign(image.style, { left: to.x - bounds.x + (to.width - width) / 2 + "px",
    top: to.y - bounds.y + (to.height - height) / 2 + "px", width: width + "px", height: height + "px" });
  const contact = cue.kind === "land" ? landContact : spellContact;
  const animation = image.animate(flightFrames(from, to, tapped, cue.kind, landscape),
    { duration: cue.kind === "turn" ? tapDuration : contact + releaseDuration, fill: "both" });
  return { image, animation, bounds, hand: [] };
}

export type Approach =
  | { kind: "fan"; fan: Fan }
  | { kind: "library"; source: DOMRect; sleeve: string; plane?: string }
  | { kind: "express"; source: Launch; lift?: HandLift };

// Turn both prints in the same coordinate system while the outer card
// travels. Its bounds stay measurable even at the edge-on instant.
export function turnPrint(node: HTMLElement, back: string, duration: number, plane?: string) {
  const front = node.querySelector("img")!;
  const other = node.ownerDocument.createElement("img");
  other.alt = "";
  other.src = back;
  other.className = styles.reverse;
  node.dataset.turnPrint = "";
  node.append(other);
  const turn = (offset: number) => [0, .16, .47, .78, 1].map((at, i) => ({
    offset: at, transform: "perspective(840px) rotateY(" + (offset + [0, 8, 90, 174, 180][i]) + "deg)",
  }));
  const timing = { duration, fill:"both" as const };
  const animations = [front.animate(turn(-180), timing), other.animate(turn(0), timing)];
  if (plane) {
    // Project the sleeve into the deck's four corners before peeling away.
    // The wrapper is scaled to the launch size, so conjugate the matrix.
    const rect = node.getBoundingClientRect();
    const x = rect.width / node.offsetWidth, y = rect.height / node.offsetHeight;
    if (x && y) {
      const matrix = new DOMMatrix().scale(1/x, 1/y).multiply(new DOMMatrix(plane)).scale(x, y);
      const first = turn(0);
      first[0].transform = "translate(-50%,-50%) " + matrix + " translate(50%,50%)";
      (animations[1].effect as KeyframeEffect).setKeyframes(first);
    }
  }
  return () => {
    for (const animation of animations) animation.cancel();
    other.remove();
    delete node.dataset.turnPrint;
  };
}

export function approachFlight(flight: Flight, approach: Approach, dest: DOMRect, depart: () => void) {
  const { image, bounds, land: ref } = flight;
  const card = image.ownerDocument.createElement("div");
  card.className = styles.held;
  Object.assign(card.style, {left: dest.x - bounds.x + "px", top: dest.y - bounds.y + "px",
    width: dest.width + "px", height: dest.height + "px"});
  const face = image.ownerDocument.createElement("img");
  face.alt = "";
  face.src = image.src;
  card.append(face);
  image.parentElement!.append(card);
  flight.animation.pause();
  flight.animation.currentTime = 0;
  image.style.display = "none";
  let travel: Animation, settle: (() => void) | undefined;
  if (approach.kind === "fan") {
    if (image.dataset.zoneCue === "land") card.dataset.fanLand = ref;
    else card.dataset.fanPermanent = ref;
    travel = revealFromFan(card, approach.fan, dest, 370);
  } else {
    const library = approach.kind === "library";
    const duration = library ? 350 : 400;
    const frames = flightFrames(approach.source, dest, false, "approach");
    // Only the two rotating prints can cast a shadow during a flip.
    if (library) for (const frame of frames) delete frame.boxShadow;
    travel = card.animate(frames, { duration, fill: "both" });
    if (library) {
      card.dataset.librarySleeve = ref;
      settle = turnPrint(card, approach.sleeve, duration, approach.plane);
    } else {
      card.dataset.expressCast = ref;
      // The pilot may already be halfway through the exact same lift.
      const lift = approach.lift;
      if (lift?.frames && lift.left === card.style.left && lift.top === card.style.top && lift.width === card.style.width) {
        (travel.effect as KeyframeEffect).setKeyframes(lift.frames);
        travel.currentTime = duration * Math.min(1, lift.elapsed / riseDuration);
      }
    }
  }
  const clear = () => { travel.cancel(); settle?.(); card.remove(); };
  flight.dispose = clear;
  travel.onfinish = () => {
    clear();
    image.style.removeProperty("display");
    depart();
  };
}

// The mesh starts in exactly this upright pose. Keep the whole revealed
// print inside the viewport even for a library on the far edge.
export function libraryLift(root: HTMLElement, from: DOMRect, to: DOMRect, width: number, height: number) {
  const bounds = root.getBoundingClientRect();
  const x = (from.x + from.width/2)*.54 + (to.x + to.width/2)*.46 - width/2;
  const y = (from.y + from.height/2)*.54 + (to.y + to.height/2)*.46 - height*.78;
  return new DOMRect(Math.max(bounds.left+5, Math.min(bounds.right-width-5, x)),
    Math.max(bounds.top+7, Math.min(bounds.bottom-height-7, y)), width, height);
}
