import { useLayoutEffect, useRef } from "react";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { planStackCues, type StackCue } from "./planStackMotion";
import { zoneShowsTransferCard } from "./planOutcomeMotion";
import styles from "./stackMotion.module.css";
import { prefersReducedMotion, reducedMotionQuery } from "../../reducedMotion";

type Box = { x: number; y: number; width: number; height: number };
type StackSlot = { box: Box; artwork?: Box };
type Presented = { motion: BoardMotion; slots: Map<string, StackSlot> };
type Landing = { anchor: HTMLElement; box: Box };
type Mounted = {
  cue: StackCue; slot?: StackSlot; landing?: Landing; node: HTMLElement; timer: number; flight?: Animation;
};
const stackList = "[data-meridian-activity-slot] .stack-items";

function localBox(rect: DOMRect, origin: DOMRect, clip: DOMRect): Box | undefined {
  const left = Math.max(rect.left, clip.left);
  const top = Math.max(rect.top, clip.top);
  const right = Math.min(rect.right, clip.right);
  const bottom = Math.min(rect.bottom, clip.bottom);
  return right > left && bottom > top
    ? { x: left - origin.left, y: top - origin.top, width: right - left, height: bottom - top } : undefined;
}

function stackSlots(root: HTMLElement, origin: DOMRect) {
  const result = new Map<string, StackSlot>();
  const list = root.querySelector<HTMLOListElement>(stackList);
  if (!list) return result;
  const clip = list.getBoundingClientRect();
  const rows = list.children;
  // Compact stack rows are ordered from top to bottom. Skip entries above
  // the scrollport before reading the visible rows' geometry.
  let start = 0, end = rows.length;
  while (start < end) {
    const middle = Math.floor((start + end) / 2);
    if (rows[middle].getBoundingClientRect().bottom <= clip.top) start = middle + 1;
    else end = middle;
  }
  for (let index = start; index < rows.length; index++) {
    const row = rows[index] as HTMLElement;
    const rect = row.getBoundingClientRect();
    if (rect.top >= clip.bottom) break;
    if (!row.dataset.stackRef || row.getAttribute("aria-hidden") === "true") continue;
    const box = localBox(rect, origin, clip);
    if (!box) continue;
    const art = row.querySelector("[data-stack-spell-anchor]");
    const artwork = art ? localBox(art.getBoundingClientRect(), origin, clip) : undefined;
    result.set(row.dataset.stackRef, { box, artwork });
  }
  return result;
}

function point(box: Box) {
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

function energy(node: HTMLElement, from: ReturnType<typeof point>, to: ReturnType<typeof point>) {
  const rise = Math.min(135, .24 * Math.hypot(to.x - from.x, to.y - from.y));
  const midY = Math.max(12, (from.y + to.y) / 2 - rise);
  const path = `path("M ${from.x} ${from.y} Q ${(from.x + to.x) / 2} ${midY} ${to.x} ${to.y}")`;
  const ring = node.ownerDocument.createElement("span");
  ring.className = styles.pulse;
  Object.assign(ring.style, { left: from.x + "px", top: from.y + "px" });
  node.append(ring);
  for (let i = 7; i >= 0; i--) {
    const light = node.ownerDocument.createElement("span");
    light.className = styles.spark;
    light.style.offsetPath = path;
    light.style.animationDelay = 55 + i * 12 + "ms";
    light.style.scale = String(1 - i * .095);
    node.append(light);
  }
}

function sourcePoint(root: HTMLElement, origin: DOMRect, ref: string) {
  const field = root.querySelector<HTMLElement>("#meridian-battlefield");
  const node = field?.querySelector<HTMLElement>(
    "[data-scene-key][data-card-ref='" + CSS.escape(ref) + "']:not([data-zone-well])",
  );
  const box = node && field && localBox(node.getBoundingClientRect(), origin, field.getBoundingClientRect());
  return box ? point(box) : undefined;
}

function position(box: Box) {
  return { left: box.x + "px", top: box.y + "px", width: box.width + "px", height: box.height + "px" };
}

function landingBox(root: HTMLElement, origin: DOMRect, arrival: NonNullable<StackCue["arrival"]>): Landing | undefined {
  const field = root.querySelector<HTMLElement>("#meridian-battlefield");
  const seat = field?.querySelector("[data-seat='" + CSS.escape(arrival.seat) + "']");
  const anchor = arrival.zone === "bf"
    ? field?.querySelector<HTMLElement>("[data-scene-key][data-card-ref='" + CSS.escape(arrival.ref) + "']:not([data-zone-well]):not([data-outcome-grouped])")
    : seat?.querySelector<HTMLElement>("[data-zone-well='" + arrival.zone + "']");
  const box = anchor && field && localBox(anchor.getBoundingClientRect(), origin, field.getBoundingClientRect());
  return box && anchor ? { anchor, box } : undefined;
}

const dispositions = {
  resolve: "Resolved",
  counter: "Countered",
  "did-not-resolve": "Did not resolve",
} as const;

function sameBox(a: Box, b: Box | undefined) {
  return b && a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;
}

function remove(owner: Window, item: Mounted) {
  owner.clearTimeout(item.timer);
  item.flight?.cancel();
  item.node.remove();
}

function mount(layer: HTMLElement, owner: Window, root: HTMLElement, origin: DOMRect, cue: StackCue, slot: StackSlot | undefined,
  landing: Landing | undefined, reduced: boolean, done: () => void): Mounted {
  const node = owner.document.createElement("div");
  node.className = styles.effect;
  node.dataset.stackCue = cue.kind;
  node.dataset.stackCueRef = cue.ref;
  if (slot && cue.source && !reduced) {
    const from = sourcePoint(root, origin, cue.source);
    if (from) {
      node.dataset.stackCueOrigin = cue.source;
      energy(node, from, point(slot.artwork ?? slot.box));
    }
  }
  if (slot) {
    const frame = owner.document.createElement("span");
    frame.className = styles.frame;
    if (reduced) frame.style.animation = "none";
    Object.assign(frame.style, position(slot.box));
    if (cue.kind !== "enter") frame.textContent = dispositions[cue.kind];
    node.append(frame);
  }
  layer.append(node);
  let flight: Animation | undefined;
  // A suspended tableau print already has a continuous scene flight.
  // Keep the rail outline only as a fallback when there is no pickup.
  const inFlight = !reduced && cue.arrival && root.querySelector(cue.arrival.zone === "bf"
    ? '[data-slam-ref="' + CSS.escape(cue.ref) + '"]'
    : '[data-spell-pickup$="/' + CSS.escape(cue.ref) + '"]');
  if (landing && cue.arrival && !inFlight) {
    const from = reduced ? undefined : slot?.artwork;
    const end = position(landing.box);
    const outline = owner.document.createElement("span");
    outline.className = styles.arrival;
    outline.dataset.stackArrival = cue.arrival.zone;
    outline.dataset.stackArrivalRef = cue.arrival.ref;
    outline.dataset.stackArriving = from ? "true" : "false";
    node.append(outline);
    if (reduced) Object.assign(outline.style, end, { opacity: ".9" });
    else flight = outline.animate([
      { ...(from ? position(from) : end), opacity: .9 },
      { ...end, opacity: .2 },
    ], { duration: 200, fill: "both", easing: "ease-out" });
  }
  const duration = reduced ? 320 : node.dataset.stackCueOrigin ? 785 : cue.kind === "enter" ? 245 : landing ? 200 : 140;
  const timer = owner.setTimeout(() => { flight?.cancel(); node.remove(); done(); }, duration);
  return { cue, slot, landing, node, timer, flight };
}

export function StackMotionLayer({ motion, renderer, motionEnabled }: {
  motion?: BoardMotion; renderer: "scene" | "flat"; motionEnabled: boolean;
}) {
  const surface = useRef<HTMLDivElement>(null);
  const announcement = useRef<HTMLSpanElement>(null);
  const presented = useRef<Presented>(undefined);
  const active = useRef(new Map<string, Mounted>());

  useLayoutEffect(() => {
    const layer = surface.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!root || !owner) return;
    const media = reducedMotionQuery(owner);
    function clear() {
      presented.current = undefined;
      for (const item of active.current.values()) remove(owner!, item);
      active.current.clear();
      if (announcement.current) announcement.current.textContent = "";
    }
    function remeasure(event?: Event) {
      const prior = presented.current;
      if (prior) presented.current = { ...prior, slots: stackSlots(root!, root!.getBoundingClientRect()) };
      for (const [ref, item] of active.current) {
        // Opening the rail can resize the panel on the first frame. Keep
        // a just-measured activation when its endpoint is already correct.
        if (!event && item.node.dataset.stackCueOrigin && item.slot
          && sameBox(item.slot.box, presented.current?.slots.get(ref)?.box)) continue;
        remove(owner!, item);
        active.current.delete(ref);
      }
    }
    const observer = new ResizeObserver(() => remeasure());
    observer.observe(root);
    const panel = root.querySelector("[data-meridian-activity-slot]");
    if (panel) observer.observe(panel);
    root.addEventListener("scroll", remeasure, true);
    owner.document.addEventListener("visibilitychange", clear);
    // Keep the previous public rows so a resolution on the preference
    // boundary can still be announced. Only the moving overlays expire.
    media.addEventListener("change", remeasure);
    return () => {
      observer.disconnect();
      root.removeEventListener("scroll", remeasure, true);
      owner.document.removeEventListener("visibilitychange", clear);
      media.removeEventListener("change", remeasure);
      // Switching from the fallback board to WebGL invalidates pixel anchors,
      // not the just-announced stack result. Keep its view watermark so the
      // next layout can remeasure without clearing or replaying the notice.
      for (const item of active.current.values()) remove(owner, item);
      active.current.clear();
      presented.current?.slots.clear();
    };
  }, [renderer]);

  useLayoutEffect(() => {
    if (motionEnabled) return;
    const owner = surface.current?.ownerDocument.defaultView;
    if (!owner) return;
    for (const item of active.current.values()) remove(owner, item);
    active.current.clear();
  }, [motionEnabled]);

  useLayoutEffect(() => {
    const layer = surface.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!layer || !root || !owner) return;
    const origin = root.getBoundingClientRect();
    const previous = presented.current;
    const slots = motion ? stackSlots(root, origin) : new Map<string, StackSlot>();
    presented.current = motion ? { motion, slots } : undefined;
    const advance = Boolean(previous && motion && previous.motion.view !== motion.view);
    if (!motion || !previous || (advance && !consecutiveMotion(previous.motion, motion))
      || owner.document.visibilityState !== "visible") {
      for (const item of active.current.values()) remove(owner, item);
      active.current.clear();
      if (announcement.current) announcement.current.textContent = "";
      return;
    }

    for (const [ref, item] of active.current) {
      const source = item.node.dataset.stackCueOrigin;
      const slot = slots.get(ref);
      const anchored = item.cue.kind === "enter" ? item.slot && sameBox(item.slot.box, slot?.box) : !slot;
      const arrival = item.cue.arrival;
      const landing = item.landing;
      const target = arrival && landing && landingBox(root, origin, arrival);
      const arrived = !landing || (arrival && target?.anchor === landing.anchor && sameBox(landing.box, target.box)
        && zoneShowsTransferCard(motion.view.state.players, arrival, arrival.ref));
      if (anchored && arrived && (!source || sourcePoint(root, origin, source))) continue;
      remove(owner, item);
      active.current.delete(ref);
    }
    if (!advance || (motion.view.receivedAt !== undefined && owner.performance.now() - motion.view.receivedAt > 400)) return;

    const reduced = !motionEnabled || prefersReducedMotion(owner);
    const announced: string[] = [];
    for (const cue of planStackCues(previous.motion, motion)) {
      const slot = (cue.kind === "enter" ? slots : previous.slots).get(cue.ref);
      const landing = cue.arrival && landingBox(root, origin, cue.arrival);
      if (!slot && !landing) continue;
      const current = active.current.get(cue.ref);
      if (current) remove(owner, current);
      if (!current && active.current.size >= 8) continue;
      active.current.set(cue.ref, mount(layer, owner, root, origin, cue, slot, landing, reduced, () => active.current.delete(cue.ref)));
      if (reduced) announced.push(cue.kind === "enter" ? "Stack item added." : "Stack item " + dispositions[cue.kind].toLowerCase() + ".");
    }
    if (announcement.current && announced.length) {
      announcement.current.textContent = announced.length === 1 ? announced[0] : "Stack updated.";
    }
  }, [motion, renderer, motionEnabled]);

  return <>
    <div ref={surface} className={styles.layer} aria-hidden="true" />
    <span ref={announcement} className={styles.announcement} role="status" />
  </>;
}
