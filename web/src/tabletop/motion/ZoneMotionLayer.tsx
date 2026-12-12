import { useLayoutEffect, useRef } from "react";
import { meridianCardBackImage } from "../cardBack";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { planZoneCues, type ZoneCue } from "./planZoneMotion";
import styles from "./zoneMotion.module.css";

type ZonePrint = { src: string; slot: string; tapped: boolean; mask: boolean };
type Frame = { motion: BoardMotion; sources: Map<string, DOMRect> };
type Flight = { land?: string; target?: ZonePrint; hand: HTMLElement[]; animation: Animation; image: HTMLImageElement };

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

function keyframe(rect: DOMRect, root: DOMRect, tapped = false): Keyframe {
  const width = tapped ? rect.height : rect.width;
  const height = tapped ? rect.width : rect.height;
  const x = rect.x + rect.width / 2 - root.x;
  const y = rect.y + rect.height / 2 - root.y;
  return { width: width + "px", height: height + "px", transform: "translate(" + (x - width / 2) + "px, "
    + (y - height / 2) + "px) rotate(" + (tapped ? "90deg" : "0deg") + ")" };
}

function pulse(node?: HTMLElement | null, reduced = false) {
  node?.animate([{ outline: "2px solid #f4d495", outlineOffset: "2px" },
    { outline: "2px solid transparent", outlineOffset: "2px" }], reduced ? 330 : 240);
}

function animateCard(root: HTMLElement, layer: HTMLElement, from: DOMRect, to: DOMRect, src: string, cue: ZoneCue, tapped: boolean): Flight {
  const image = root.ownerDocument.createElement("img");
  image.alt = "";
  image.src = src;
  image.className = styles.card;
  image.dataset.zoneCue = cue.kind;
  if (cue.kind === "land") {
    image.dataset.zoneCueRef = cue.ref;
    image.dataset.zoneCueOrigin = cue.origin;
  } else image.dataset.zoneCueCount = String(cue.count);
  layer.append(image);
  const bounds = root.getBoundingClientRect();
  const animation = image.animate([keyframe(from, bounds), keyframe(to, bounds, tapped)], {
    duration: cue.kind === "draw" ? 210 : 230, easing: "cubic-bezier(.2,.7,.32,1)", fill: "both",
  });
  return { image, animation, hand: [] };
}

export function ZoneMotionLayer({ motion, ownSeat, renderer, prints, onLands }: {
  motion?: BoardMotion; ownSeat: string; renderer: "scene" | "flat"; prints: ReadonlyMap<string, ZonePrint>;
  onLands: (refs: ReadonlySet<string>) => void;
}) {
  const surface = useRef<HTMLDivElement>(null);
  const speech = useRef<HTMLSpanElement>(null);
  const before = useRef<Frame>(undefined);
  const active = useRef(new Set<Flight>());

  function masks() {
    return new Set([...active.current].flatMap(flight => flight.land && flight.target?.mask ? [flight.land] : []));
  }

  function forget(flight: Flight) {
    if (!active.current.delete(flight)) return;
    flight.animation.cancel();
    flight.image.remove();
    for (const node of flight.hand) delete node.dataset.dealing;
    if (flight.target?.mask) onLands(masks());
  }

  useLayoutEffect(() => {
    const layer = surface.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!root || !owner) return;
    function clear() {
      before.current = undefined;
      for (const flight of active.current) forget(flight);
      if (speech.current) speech.current.textContent = "";
    }
    function refresh() {
      if (before.current) before.current.sources = positionSources(root!);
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
    const previous = before.current;
    if (!motion || !previous || previous.motion.view !== motion.view || previous.motion.scope !== motion.scope) {
      before.current = motion ? { motion, sources: positionSources(root) } : undefined;
    }
    const fresh = previous && motion && previous.motion.view !== motion.view;
    if (!motion || !previous || owner.document.visibilityState !== "visible"
      || previous.motion.scope !== motion.scope || fresh && !consecutiveMotion(previous.motion, motion)) {
      for (const flight of active.current) forget(flight);
      if (speech.current) speech.current.textContent = "";
      return;
    }
    for (const flight of active.current) {
      const target = flight.land ? prints.get(flight.land) : undefined;
      const reflowed = target?.src !== flight.target?.src || target?.slot !== flight.target?.slot
        || target?.tapped !== flight.target?.tapped || target?.mask !== flight.target?.mask;
      if (flight.land ? reflowed : flight.hand.some(node => !node.isConnected)) forget(flight);
    }
    if (!fresh || (motion.view.receivedAt !== undefined && owner.performance.now() - motion.view.receivedAt > 400)) return;
    const reduced = owner.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const faces = fanFaces(root);
    const notices: string[] = [];
    let addedMask = false;
    for (const cue of planZoneCues(previous.motion, motion, ownSeat)) {
      if (cue.kind === "draw") {
        const count = seatPart(root, cue.seat, "[data-meridian-plinth] small");
        const source = seatPart(root, cue.seat, "[data-zone-well='lib']")?.getBoundingClientRect();
        const targets = cue.refs.map(ref => faces.get(ref));
        const end = targets.at(-1)?.getBoundingClientRect();
        if (reduced || !source?.width || !end?.width || targets.some(node => !node) || active.current.size >= 4) {
          pulse(count, reduced);
          if (reduced) notices.push(`Seat ${cue.seat} drew ${cue.count} ${cue.count === 1 ? "card" : "cards"}.`);
          continue;
        }
        const flight = animateCard(root, layer, source, end, meridianCardBackImage(), cue, false);
        flight.hand = targets.filter((face): face is HTMLElement => Boolean(face));
        for (const node of flight.hand) node.dataset.dealing = "true";
        active.current.add(flight);
        flight.animation.onfinish = () => forget(flight);
      } else {
        const source = previous.sources.get(cue.ref);
        const print = prints.get(cue.ref);
        const destination = print && seatPart(root, cue.seat, "[data-scene-key='" + CSS.escape(print.slot) + "']:not([data-zone-well])");
        const target = destination?.getBoundingClientRect();
        if (reduced || !source?.width || !target?.width || !print || active.current.size >= 4) {
          if (reduced) {
            pulse(destination, true);
            notices.push(`Seat ${cue.seat} played a land.`);
          }
          continue;
        }
        const flight = { ...animateCard(root, layer, source, target, print.src, cue, print.tapped), land: cue.ref, target: print };
        // A failed artwork load immediately restores the actual board face.
        flight.image.onerror = () => forget(flight);
        flight.animation.onfinish = () => forget(flight);
        active.current.add(flight);
        addedMask ||= print.mask;
      }
    }
    if (addedMask) onLands(masks());
    if (speech.current && notices.length) speech.current.textContent = notices.length === 1 ? notices[0] : "Card zones updated.";
  }, [motion, ownSeat, prints, renderer, onLands]);

  return <>
    <div ref={surface} className={styles.layer} aria-hidden="true" />
    <span ref={speech} className={styles.screenReader} role="status" />
  </>;
}
