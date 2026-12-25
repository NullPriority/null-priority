import { interfaceSound } from "./audio/interfaceSound";
import { prefersReducedMotion, reducedMotionQuery } from "../reducedMotion";
import {
  useEffect, useEffectEvent, useLayoutEffect, useRef, useState,
  type CSSProperties, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode,
} from "react";
import { moveInHand, orderedHand, shuffleHand, shuffleKey } from "./handOrder";
import { overPlayArea } from "./handDrop";
import { fanOpening, layoutFan, pickFanSlot, spreadFan, sweepFan, sweepIndex } from "./fanLayout";
import { ManaText, spokenMana } from "../ManaText";
import styles from "./fan.module.css";

export interface FanEntry {
  id: string;
  name: string;
  origin: string;
  availability?: string;
  dropHint?: string;
  offered?: boolean;
  offeredCost?: string;
  playable?: boolean;
  castable?: boolean;
  manaCost?: string;
}

interface FanProps<Entry extends FanEntry> {
  entries: readonly Entry[];
  physicalCount: number;
  selectedId?: string;
  selectedCards?: readonly string[];
  epoch?: string;
  bottomInset?: number;
  reducedMotion?: boolean;
  highlightPlayable?: boolean;
  showSummary?: boolean;
  reorderable?: boolean;
  shortcutsEnabled?: boolean;
  immediateSelection?: boolean;
  leadingSpace?: (width: number) => void;
  railLayout?: string;
  renderFace: (entry: Entry) => ReactNode;
  onInspect?: (entry: Entry | null, source?: HTMLButtonElement) => void;
  onActivate: (entry: Entry) => void;
  onPin?: (entry: Entry) => void;
  onDrop?: (entry: Entry, point: Readonly<{ x: number; y: number }>) => void;
}

type Drag = {
  id: string;
  epoch?: string;
  pointer: number;
  source: HTMLButtonElement;
  x: number;
  y: number;
  started: number;
  moved: boolean;
  intent?: "reorder" | "play";
  destination?: number;
};

export function Fan<Entry extends FanEntry>({
  entries: hand, physicalCount, selectedId, selectedCards, epoch, bottomInset, reducedMotion, highlightPlayable, showSummary = true, renderFace,
  reorderable = false, shortcutsEnabled = true, immediateSelection = false,
  onInspect, onActivate, onPin, onDrop, leadingSpace, railLayout,
}: FanProps<Entry>) {
  const [order, setOrder] = useState<readonly string[]>([]);
  const entries = orderedHand(hand, order);
  const [latched, latch] = useState<{ id: string; epoch?: string; pointerType: string }>();
  const chosen = !immediateSelection && latched?.epoch === epoch ? latched?.id : undefined;
  const [announcement, announce] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const previousPositions = useRef(new Map<string, { x: number; top: number }>());
  const pointer = useRef<{ x: number; y: number } | undefined>(undefined);
  const drag = useRef<Drag | undefined>(undefined);
  const requestedFocus = useRef<string | undefined>(undefined);
  const [size, setSize] = useState<Parameters<typeof layoutFan>[0]>({ width: 0, height: 0, referenceHeight: 0 });
  const [cursor, setCursor] = useState({ id: "", index: 0 });
  const [start, setStart] = useState(0);
  const [focused, setFocused] = useState<string>();
  const [hovered, setHovered] = useState<string>();
  const [offset, setOffset] = useState<{ x: number; y: number; ready: boolean; destination?: number }>();

  const retained = entries.findIndex(entry => entry.id === cursor.id);
  const activeIndex = retained < 0 ? Math.min(cursor.index, entries.length - 1) : retained;
  const bounds = { ...size, leftInset: 0, bottomInset, desktop: !showSummary && size.maximumSlots === undefined };
  const full = layoutFan(bounds, entries.length, activeIndex, start);
  // Only a paged landscape hand shares its row with the arrow buttons.
  const gutter = entries.length > full.capacity ? size.pageWidth ?? 0 : 0;
  const initial = gutter ? layoutFan({ ...bounds, leftInset: gutter }, entries.length, activeIndex, start) : full;
  const sweeping = !showSummary && size.maximumSlots === undefined
    && initial.capacity > 0 && entries.length > initial.capacity;
  // A draft remains in front while its controller selects targets or pays.
  // A selected permanent elsewhere must not suppress ordinary hand hovers.
  const casting = selectedId && entries.some(entry => entry.id === selectedId) ? selectedId : undefined;
  const inspectedId = offset ? drag.current?.id : casting ?? hovered ?? focused ?? chosen;
  const hotIndex = inspectedId ? entries.findIndex(entry => entry.id === inspectedId) : -1;
  // A departing print no longer holds its neighbours above the resting arc.
  const hot = hotIndex >= 0 ? inspectedId : undefined;
  const spread=!showSummary && hotIndex>=0 && !offset;
  const left = size.leftInset ?? 0;
  const right = size.width - 3;
  const position = hotIndex < 0 ? activeIndex : hotIndex;
  const layout = sweeping ? sweepFan(initial, left, right, entries.length, position, hotIndex>=0) : initial;
  // Anchor the command strip to the resting fan. Moving a pointer through
  // the hand should never move a second cast target under that pointer.
  const space = leadingSpace && bounds.desktop && !sweeping ? Math.max(0, (initial.slots[0]?.hitLeft ?? 0) - 6) : 0;
  useLayoutEffect(() => {
    // A newly mounted rail has already changed the containing block. Its
    // old width would put the commander in the middle of the new hand.
    if (leadingSpace && root.current?.clientWidth === size.width) leadingSpace(space);
  }, [leadingSpace, space, size.width]);
  const presented=sweeping ? layout : spread ? spreadFan(layout,size.width,hotIndex,Math.max(space,gutter)) : layout;
  const stripTop = layout.bottom-layout.height*.31;
  const touchSweep = useRef<number | undefined>(undefined);
  function scrub(x: number) {
    const index = sweepIndex(x, left, right, entries.length);
    if (hovered !== entries[index].id) {
      setCursor({ id:entries[index].id, index });
      setHovered(entries[index].id);
    }
  }
  const offerIndex = entries.findIndex(entry => entry.offered);
  const crowdedNarrow = size.width < 760 && layout.capacity < entries.length;
  const navigationBottom = (bottomInset ?? 0) + 8 + (!showSummary || crowdedNarrow ? Math.ceil(layout.height * 0.35) : 0);
  const visibleEnd = layout.first + layout.slots.length;
  const windowKey = layout.slots.map(slot => entries[slot.index].id).join("\n");

  function arrange(id: string, destination: number, keyboard: boolean) {
    const from = entries.findIndex(card => card.id === id);
    if (from === -1 || destination < 0 || destination >= entries.length) return;
    const next = moveInHand(entries.map(card => card.id), from, destination);
    setOrder(next);
    setCursor({ id, index: destination });
    latch(undefined);
    setHovered(undefined);
    setFocused(keyboard ? id : undefined);
    if (keyboard) requestedFocus.current = id;
    if (from !== destination) interfaceSound("reorder");
    if (from !== destination) announce(`${entries[from].name} moved to ${destination + 1} of ${entries.length}.`);
  }

  function moveTo(index: number, requestedStart = layout.first, focusCard = true) {
    latch(undefined);
    const next = Math.max(0, Math.min(index, entries.length - 1));
    const entry = entries[next];
    if (!entry) return;
    requestedFocus.current = focusCard ? entry.id : undefined;
    if (!focusCard) setFocused(undefined);
    else if (sweeping) setFocused(entry.id);
    setCursor({ id: entry.id, index: next });
    setStart(requestedStart);
    setHovered(undefined);
  }

  function stopDrag(restoreFocus: boolean) {
    const gesture = drag.current;
    if (!gesture) return;
    drag.current = undefined;
    setOffset(undefined);
    setHovered(undefined);
    if (gesture.source.hasPointerCapture(gesture.pointer)) {
      gesture.source.releasePointerCapture(gesture.pointer);
    }
    if (restoreFocus && gesture.source.isConnected) {
      const index = entries.findIndex(entry => entry.id === gesture.id);
      if (index >= 0) moveTo(index);
    }
  }

  const measure = useEffectEvent(() => {
    const field = root.current;
    if (!field) return;
    const referenceHeight = field.ownerDocument.defaultView?.innerHeight ?? field.clientHeight;
    const width = field.clientWidth;
    const height = field.clientHeight;
    const viewportWidth = field.ownerDocument.defaultView?.innerWidth;
    const compact = !showSummary && field.closest<HTMLElement>("[data-compact-table]");
    const pair = compact && compact.hasAttribute("data-player-pair");
    const pageWidth = pair ? Math.min(width * .36, 104) : undefined;
    const liftInset = compact && !pair ? Math.min(height * .35,
      (parseFloat(compact.style.getPropertyValue("--compact-reserve")) || 0) + 10) : undefined;
    const preferredCenter = showSummary || viewportWidth === undefined ? undefined : viewportWidth / 2 - field.getBoundingClientRect().left;
    const maximumSlots = compact ? 7 : undefined;
    const local = field.closest("#meridian-battlefield")?.querySelector("[data-local-seat] [data-zone-well='gy']");
    const extent = (local?.getBoundingClientRect().right ?? 0) - field.getBoundingClientRect().left;
    const screen = field.closest("#meridian-battlefield")?.getBoundingClientRect();
    const inset = field.getBoundingClientRect().left - (screen?.left ?? 0);
    const reserved = (screen?.width ?? width) * .166 - inset;
    const leftInset = !showSummary && (screen?.width ?? width) > 700
      ? Math.max(4, Math.min(width * .29, Math.max(reserved, extent + 8))) : 3;
    if (size.leftInset === leftInset && width === size.width && height === size.height && referenceHeight === size.referenceHeight
      && preferredCenter === size.preferredCenter && maximumSlots === size.maximumSlots
      && pageWidth === size.pageWidth && liftInset === size.liftInset) return;
    if (drag.current?.moved) stopDrag(true);
    if (!drag.current) setHovered(undefined);
    setSize({ width, height, referenceHeight, preferredCenter, maximumSlots, pageWidth, liftInset, leftInset });
  });

  // Offers and the next hand can arrive in the same projection. Measure
  // the changed insets before paint rather than waiting a frame for resize.
  useLayoutEffect(() => { measure(); }, [railLayout]);

  const handlePointerMove = useEffectEvent((event: PointerEvent) => {
    if (!event.isPrimary) return;
    const gesture = drag.current;
    if (gesture) {
      if (gesture.pointer !== event.pointerId) return;
      if (!event.buttons) {
        stopDrag(true);
        return;
      }
      const x = event.clientX - gesture.x;
      const y = event.clientY - gesture.y;
      const touch = event.pointerType === "touch";
      const beyondThreshold = Math.hypot(x, y) > (touch ? 12 : 7);
      if (touch && beyondThreshold && event.timeStamp - gesture.started < 140) {
        stopDrag(true);
        return;
      }
      if (gesture.moved || beyondThreshold) {
        gesture.moved = true;
        latch(undefined);
        // Lock the first deliberate axis. Crossing a valid target halfway
        // through a reorder must never change a move into a cast.
        gesture.intent ??= reorderable && entries.length > 1 && Math.abs(x) > Math.abs(y) ? "reorder" : "play";
        if (gesture.intent === "reorder") {
          const localX = event.clientX - (root.current?.getBoundingClientRect().left ?? 0);
          const destination = sweeping ? sweepIndex(localX, left, right, entries.length) :
            layout.slots.find(slot => localX < slot.hitRight)?.index ?? layout.slots.at(-1)!.index;
          gesture.destination = destination;
          const slot = layout.slots.find(slot => slot.index === hotIndex);
          // At either end of a long hand the lifted centre is inset from
          // the pointer. Keep the preview and insertion label visible while
          // the full width is still available for choosing the destination.
          const radius = slot ? layout.width * slot.liftScale / 2 + 9 : 0;
          const centre = slot ? Math.max((sweeping ? left : 0) + radius,
            Math.min(right - radius, sweeping ? localX : slot.liftX + x)) : localX;
          const vertical = slot ? Math.min(layout.bottom - slot.liftTop - layout.height * slot.liftScale - 8,
            Math.max(58 - slot.liftTop, y)) : y;
          setOffset({ x: slot ? centre - slot.liftX : x, y: vertical, ready: false, destination });
          return;
        }
        const ready = Boolean(onDrop && highlightPlayable && entries.find(card => card.id === gesture.id)?.dropHint
          && overPlayArea(gesture.source.ownerDocument, event.clientX, event.clientY));
        setOffset({ x, y, ready });
      }
      return;
    }
    if (event.pointerType === "touch") return;
    const now = { x: event.clientX, y: event.clientY };
    if (pointer.current?.x === now.x && pointer.current.y === now.y) return;
    pointer.current = now;
    const field = root.current;
    if (!field) return;
    setFocused(undefined);
    if (event.target instanceof Element && event.target.closest("[data-fan-occluder], dialog[open]")) {
      setHovered(undefined);
      return;
    }
    const rect = field.getBoundingClientRect();
    if (sweeping) {
      const x = now.x - rect.left, y = now.y - rect.top;
      if (x>=left && x<right && y>=stripTop && y<=layout.bottom) scrub(x);
      else {
        const slot = presented.slots.find(item=>item.index===hotIndex);
        if (!slot || y<slot.liftTop-12 || y>layout.bottom || Math.abs(x-slot.liftX)>layout.width*slot.liftScale/2+6) setHovered(undefined);
      }
      return;
    }
    // A rotating card can cover a neighbouring slot's invisible hit strip.
    // The painted face under the pointer owns that overlap, including while
    // cards are spreading. Only the overflow hand uses proportional scrubbing.
    const face = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-fan-face]") : null;
    if ((spread || now.y - rect.top < stripTop) && face && field.contains(face) && face.dataset.fanFace) {
      setHovered(face.dataset.fanFace);
      return;
    }
    const previous = entries.findIndex(entry => entry.id === (hovered ?? focused));
    const index = pickFanSlot(presented, { x: now.x - rect.left, y: now.y - rect.top }, previous);
    setHovered(index == null ? undefined : entries[index]?.id);
  });

  const handleWheel = useEffectEvent((event: WheelEvent) => {
    if (showSummary || drag.current || layout.capacity === 0 || layout.capacity >= entries.length
        || !(event.target instanceof Element) || !event.target.closest("[data-fan-entry]")) return;
    const delta = Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY;
    if (!delta) return;
    const step = Math.max(1, Math.min(5, Math.round(Math.abs(delta) / 40)));
    if (sweeping) {
      event.preventDefault();
      const index=Math.max(0,Math.min(entries.length-1, position+Math.sign(delta)*(Math.abs(delta)>=100 ? Math.max(1,layout.capacity-1) : step)));
      setHovered(entries[index].id);
      setCursor({id:entries[index].id,index});
      return;
    }
    const nextStart = Math.max(0, Math.min(entries.length - layout.capacity, layout.first + Math.sign(delta) * step));
    if (nextStart === layout.first) return;
    event.preventDefault();
    const offset = Math.max(0, activeIndex - layout.first);
    const index = Math.min(entries.length - 1, nextStart + offset);
    if (root.current?.contains(root.current.ownerDocument.activeElement)) requestedFocus.current = entries[index].id;
    setCursor({ id: entries[index].id, index });
    setStart(nextStart);
    const rect = root.current?.getBoundingClientRect();
    const point = rect && { x: event.clientX - rect.left, y: event.clientY - rect.top };
    const nextLayout = layoutFan({ ...bounds, leftInset: gutter }, entries.length, index, nextStart);
    const picked = point && pickFanSlot(nextLayout, point, undefined);
    setHovered(picked === undefined ? undefined : entries[picked]?.id);
  });

  const handleDocumentKey = useEffectEvent((event: globalThis.KeyboardEvent) => {
    if (reorderable && shortcutsEnabled && !drag.current && entries.length > 1 &&
        root.current && shuffleKey(event, root.current.ownerDocument)) {
      event.preventDefault();
      event.stopPropagation();
      const next = shuffleHand(entries.map(entry => entry.id));
      const active = entries[activeIndex];
      const index = active ? next.indexOf(active.id) : 0;
      setOrder(next);
      if (active) setCursor({ id: active.id, index });
      setHovered(undefined);
      latch(undefined);
      interfaceSound("shuffle");
      announce("Your hand was shuffled locally.");
      return;
    }
    if (event.key === "Escape" && (sweeping || chosen) && !drag.current) {
      if (chosen) { event.preventDefault(); event.stopPropagation(); latch(undefined); }
      setHovered(undefined);
      setFocused(undefined);
    }
    if (event.key !== "Escape" || !drag.current) return;
    event.preventDefault();
    event.stopPropagation();
    stopDrag(true);
  });

  const clearPointer = useEffectEvent((exiting?: string) => {
    // A stationary mouse can leave the viewport when a touch device
    // rotates. Its hover is separate from the touch selection.
    if (exiting && latched && latched.pointerType !== exiting && !drag.current) {
      pointer.current = undefined;
      setHovered(undefined);
      return;
    }
    stopDrag(false);
    pointer.current = undefined;
    latch(undefined);
    setHovered(undefined);
    setFocused(undefined);
  });

  useEffect(() => {
    const field = root.current;
    const doc = field?.ownerDocument;
    const view = doc?.defaultView;
    if (!field || !doc || !view) return;
    const observer = new ResizeObserver(() => measure());
    const move = (event: PointerEvent) => handlePointerMove(event);
    const sweep = (event: WheelEvent) => handleWheel(event);
    const leave = (event: PointerEvent) => {
      // Touch sends pointerout with no relatedTarget after every tap.
      // Preserve the first selection until a second tap or an actual exit.
      if (!event.relatedTarget && event.pointerType !== "touch") clearPointer(event.pointerType);
    };
    const key = (event: globalThis.KeyboardEvent) => handleDocumentKey(event);
    const blur = () => clearPointer();
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !field.contains(event.target)) {
        latch(undefined);
        if (event.pointerType === "touch") { setHovered(undefined); setFocused(undefined); }
      }
    };
    const resize = () => measure();
    observer.observe(field);
    measure();
    doc.addEventListener("pointermove", move);
    doc.addEventListener("pointerdown", outside, true);
    field.addEventListener("wheel", sweep, { passive: false });
    doc.addEventListener("pointerout", leave);
    doc.addEventListener("keydown", key, true);
    view.addEventListener("blur", blur);
    view.addEventListener("resize", resize);
    return () => {
      observer.disconnect();
      doc.removeEventListener("pointermove", move);
      doc.removeEventListener("pointerdown", outside, true);
      field.removeEventListener("wheel", sweep);
      doc.removeEventListener("pointerout", leave);
      doc.removeEventListener("keydown", key, true);
      view.removeEventListener("blur", blur);
      view.removeEventListener("resize", resize);
    };
  }, []);

  useLayoutEffect(() => {
    // Forget departed references before the next paint. A card returning to
    // the hand belongs at the end, and a stale selection cannot confirm it.
    if (order.length && (entries.length !== order.length || entries.some((card, i) => card.id !== order[i]))) {
      setOrder(entries.length ? entries.map(card => card.id) : []);
    }
    if (latched && (!chosen || !entries.some(entry => entry.id === chosen))) latch(undefined);
    if (hovered && !entries.some(entry => entry.id === hovered)) setHovered(undefined);
    if (focused && !entries.some(entry => entry.id === focused)) setFocused(undefined);
    const gesture = drag.current;
    if (gesture && (gesture.epoch !== epoch || !buttons.current.has(gesture.id))) stopDrag(true);

    const pending = requestedFocus.current;
    if (pending) {
      requestedFocus.current = undefined;
      const button = buttons.current.get(pending);
      button?.focus({ preventScroll: true });
      if (button) setFocused(pending);
    }
  });

  // The slots stay at their final hit positions. Only the artwork wrapper
  // opens, so focus, hover, and quick clicks can interrupt the deal safely.
  const opened = useRef(false);
  useLayoutEffect(() => {
    const view = root.current?.ownerDocument.defaultView;
    if (!view) return;
    const media = reducedMotionQuery(view);
    const cancel = () => {
      if (media.matches) for (const button of buttons.current.values()) {
        button.firstElementChild?.getAnimations().forEach(animation => animation.cancel());
      }
    };
    media.addEventListener("change", cancel);
    return () => media.removeEventListener("change", cancel);
  }, []);

  useLayoutEffect(() => {
    const motionView = root.current?.ownerDocument.defaultView;
    const mediaMotion = motionView ? prefersReducedMotion(motionView) : undefined;
    const field = root.current;
    if (!field || field.clientWidth !== size.width || field.clientHeight !== size.height) return;
    // The command strip can move the hand's containing block even when
    // these slots have identical local coordinates. Reflow in screen space.
    const bounds = field.getBoundingClientRect();
    const resting = layout.slots;
    const opening = !showSummary && !opened.current && resting.length > 0;
    if (opening && !mediaMotion && !reducedMotion) interfaceSound("deal");
    if (resting.length) opened.current = true;
    // An oversized hand mounts only the window around the pointer. Newly
    // exposed entries must never replay the opening as the window scrolls.
    if (sweeping && !opening && !reducedMotion) { previousPositions.current.clear(); return; }
    const nextPositions = new Map<string, { x: number; top: number }>();
    for (const slot of resting) {
      const { id } = entries[slot.index];
      const x = bounds.left + slot.x, top = bounds.top + slot.top;
      if (!sweeping) nextPositions.set(id, { x, top });
      const before = previousPositions.current.get(id);
      const surface = buttons.current.get(id)?.firstElementChild;
      if (!surface?.animate) continue;
      const old = surface.getAnimations()[0];
      if (reducedMotion || mediaMotion || offset) { old?.cancel(); continue; }
      if (before && before.x === x && before.top === top) continue;
      const current = old ? getComputedStyle(surface).translate : "none";
      old?.cancel();
      if (opening) {
        const { fanOut, rise, delay } = fanOpening(layout, slot);
        surface.animate([
          { translate: `${fanOut}px ${rise}px`, opacity: 0 },
          { translate: `${fanOut*.42}px ${rise*.34}px`, opacity: 1, offset: .52 },
          { translate: "0px 0px", opacity: 1 },
        ], { duration: 330, delay, fill: "backwards", easing: "cubic-bezier(.27,.18,.29,1)" });
        continue;
      }
      const prior = current === "none" ? [] : current.split(" ").map(value => Number.parseFloat(value));
      const dx = before ? before.x - x + (prior[0] || 0) : 0;
      const dy = before ? before.top - top + (prior[1] || 0) : 10;
      surface.animate([
        { translate: `${dx}px ${dy}px`, opacity: before ? 1 : 0.25 },
        { translate: "0px 0px", opacity: 1 },
      ], { duration: showSummary ? 140 : 215, easing: "cubic-bezier(.22,.55,.29,1)" });
    }
    previousPositions.current = nextPositions;
    // Read visual coordinates only when slots moved, or when reduced motion changes.
  }, [size, windowKey, bottomInset, reducedMotion, sweeping, showSummary, railLayout]);

  const inspected = entries.find(entry => entry.id === hot);
  const reportInspection = useEffectEvent(() => {
    onInspect?.(inspected ?? null, inspected && buttons.current.get(inspected.id));
  });
  useLayoutEffect(() => {
    reportInspection();
  }, [inspected?.id, onInspect]);

  function keyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.nativeEvent.isComposing || event.metaKey || event.ctrlKey) return;
    if (reorderable && event.shiftKey && !event.altKey && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
      event.preventDefault();
      event.stopPropagation();
      if (!drag.current) arrange(entries[index].id, index + (event.key === "ArrowLeft" ? -1 : 1), true);
      return;
    }
    if (event.key === "Alt" && !event.repeat && onPin) {
      event.preventDefault();
      onPin(entries[index]);
      return;
    }
    if ((event.key === "Enter" || event.key === " ") && event.repeat) {
      event.preventDefault();
      return;
    }
    const next = {
      ArrowLeft: index - 1, ArrowRight: index + 1,
      Home: 0, End: entries.length - 1,
      PageUp: index - layout.capacity, PageDown: index + layout.capacity,
    }[event.key];
    if (next == null) return;
    event.preventDefault();
    moveTo(next);
  }

  function down(event: ReactPointerEvent<HTMLButtonElement>, entry: Entry, index: number) {
    if (event.button !== 0 || !event.isPrimary || drag.current) return;
    event.preventDefault();
    setFocused(undefined);
    setHovered(entry.id);
    setCursor({ id: entry.id, index });
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = {
      id: entry.id, epoch, pointer: event.pointerId, source: event.currentTarget,
      x: event.clientX, y: event.clientY, started: event.timeStamp, moved: false,
    };
  }

  function up(event: ReactPointerEvent<HTMLButtonElement>) {
    const gesture = drag.current;
    if (!gesture || gesture.pointer !== event.pointerId) return;
    const entry = entries.find(card => card.id === gesture.id);
    const { clientX: x, clientY: y } = event;
    const hit = event.currentTarget.ownerDocument.elementFromPoint(x, y);
    stopDrag(gesture.moved && gesture.intent !== "reorder");
    if (!entry || gesture.epoch !== epoch) return;
    if (gesture.intent === "reorder") {
      if (gesture.destination !== undefined) arrange(entry.id, gesture.destination, false);
    } else if (gesture.moved) {
      if (!reorderable || (highlightPlayable && entry.dropHint && overPlayArea(event.currentTarget.ownerDocument, x, y))) {
        onDrop?.(entry, { x, y });
      }
    } else if (hit && (hit.closest("[data-fan-entry]") === gesture.source ||
        Math.hypot(x - gesture.x, y - gesture.y) <= 3 && root.current?.contains(hit)) &&
        !hit.closest("[data-fan-occluder], dialog[open]")) {
      setHovered(entry.id);
      if (reorderable && !immediateSelection && chosen !== entry.id) {
        latch({id: entry.id, epoch, pointerType: event.pointerType});
        gesture.source.focus({preventScroll: true});
      } else {
        latch(undefined);
        onActivate(entry);
      }
    }
  }

  return <div ref={root} className={styles.fan} data-sweeping={sweeping || undefined}
    onPointerDownCapture={event=>{
      if (!sweeping || !event.isPrimary || event.pointerType!=="touch") return;
      const area=event.currentTarget.getBoundingClientRect();
      if(event.clientY-area.top<stripTop) return;
      event.preventDefault();
      event.stopPropagation();
      event.currentTarget.setPointerCapture(event.pointerId);
      touchSweep.current=event.pointerId;
      setFocused(undefined);
      scrub(event.clientX-area.left);
    }}
    onPointerMove={event=>{
      if(sweeping && touchSweep.current===event.pointerId) scrub(event.clientX-event.currentTarget.getBoundingClientRect().left);
    }}
    onLostPointerCapture={event=>{if(touchSweep.current===event.pointerId) touchSweep.current=undefined;}}
    data-live-hand={!showSummary || undefined} data-lift-inset={Math.max(24, bounds.liftInset ?? 0)} data-reduced-motion={reducedMotion || undefined}>
    <div role="group" style={sweeping && !offset ? {clipPath:"inset(0 0 0 "+left+"px)"} : undefined}
      aria-label={showSummary ? "Hand and playable offers" : "Hand cards"} className={styles.slots} data-engaged={hot ? "true" : undefined}>
      {sweeping && <span className={styles.sweepTrack} data-sweep-track aria-hidden="true"
        style={{left, width:right-left, top:stripTop, height:layout.bottom-stripTop}}/>}
      {presented.slots.map((slot, index) => {
        const rest=sweeping ? {...slot, x:0, top:stripTop} : layout.slots[index];
        const entry = entries[slot.index];
        const raised = hot === entry.id;
        const dragging = raised && !!offset;
        const to = offset?.destination;
        const ready = dragging && (to !== undefined ? `Move to ${to + 1} / ${entries.length}` :
          highlightPlayable && offset.ready && entry.dropHint);
        const order = selectedCards?.indexOf(entry.id) ?? -1;
        const selected = order >= 0 || entry.id === selectedId || chosen === entry.id;
        // Keep the captured source mounted at its original index. On a
        // small hand its neighbours make room at the insertion point.
        const displaced = to !== undefined && !sweeping && !raised && slot.index >= Math.min(to, hotIndex)
          && slot.index <= Math.max(to, hotIndex) ? layout.slots[index + Math.sign(hotIndex - to)] : undefined;
        // Place the button centre on the exposed part of the print, not
        // under the neighbour painted above it. The transformed face owns
        // all its visible pixels. The proportional long-hand rail is separate.
        const side = spread && slot.index > hotIndex ? 1 : -1;
        const neighbour = presented.slots[index - side];
        const edge = (s: typeof slot) => {
          const radians = s.angle * Math.PI / 180;
          return s.x + side * layout.width / (2 * Math.cos(radians))
            - Math.tan(radians) * ((layout.bottom + slot.hitTop) / 2 - s.top);
        };
        const exposed = !showSummary && !sweeping && !raised && neighbour;
        const boundary = exposed && neighbour.index === hotIndex
          ? neighbour.liftX + side * layout.width * neighbour.liftScale / 2
          : exposed ? edge(neighbour) : 0;
        const hitWidth = exposed ? Math.min(slot.hitRight-slot.hitLeft, Math.max(1, Math.abs(boundary-edge(slot))))
          : slot.hitRight-slot.hitLeft;
        const hitLeft = exposed && (!bounds.desktop || spread || index > 0) ? Math.max(left, gutter, Math.min(right - hitWidth,
          (edge(slot) + boundary - hitWidth) / 2)) : slot.hitLeft;
        const style = {
          left: hitLeft, width: hitWidth,
          top: Math.max(0, slot.hitTop), height: layout.bottom - Math.max(0, slot.hitTop),
          zIndex: raised ? layout.slots.length + 2 : sweeping ? layout.slots.length-Math.abs(slot.index-position) : spread ? layout.slots.length-Math.abs(slot.index-hotIndex) : index+1,
          "--face-x": `${rest.x - hitLeft}px`,
          "--face-y": `${rest.top - Math.max(0, slot.hitTop)}px`,
          "--face-width": `${layout.width}px`,
          "--face-height": `${layout.height}px`,
          "--shift-x": `${raised ? slot.liftX - rest.x + (offset?.x ?? 0) : (displaced ?? slot).x-rest.x}px`,
          "--shift-y": `${raised ? slot.liftTop - rest.top + (offset?.y ?? 0) : spread || sweeping ? slot.top-rest.top : hot ? -layout.engagedRise : 0}px`,
          "--angle": `${raised ? 0 : slot.angle}deg`,
          "--scale": raised ? slot.liftScale : 1,
        } as CSSProperties;
        return <button
          key={entry.id}
          ref={node => {
            if (node) buttons.current.set(entry.id, node);
            else buttons.current.delete(entry.id);
          }}
          type="button"
          tabIndex={slot.index === activeIndex ? 0 : -1}
          className={styles.slot}
          style={style}
          data-fan-entry={entry.id}
          data-playable={highlightPlayable && entry.playable || undefined}
          data-castable={highlightPlayable && entry.castable || undefined}
          aria-description={highlightPlayable && entry.castable ? "Castable now" : undefined}
          data-shoulder={spread && Math.abs(slot.index-hotIndex)===1 || undefined}
          data-raised={raised || undefined}
          data-dragging={dragging || undefined}
          data-latched={chosen === entry.id || undefined}
          data-hand-choice={order >= 0 ? order + 1 : undefined}
          data-reordering={dragging && to !== undefined || undefined}
          aria-keyshortcuts={reorderable ? "Shift+ArrowLeft Shift+ArrowRight" : undefined}
          data-drop-ready={ready && to === undefined ? "true" : undefined}
          aria-pressed={selected}
          aria-label={[
            entry.name, entry.origin, spokenMana(entry.offeredCost ?? entry.manaCost ?? ""),
            entry.availability, `${slot.index + 1} of ${entries.length}`,
          ].filter(Boolean).join(", ")}
          onKeyDown={event => keyDown(event, slot.index)}
          onFocus={() => {
            setCursor({ id: entry.id, index: slot.index });
            setHovered(undefined);
            setFocused(entry.id);
          }}
          onBlur={() => setFocused(current => current === entry.id ? undefined : current)}
          onClick={event => {
            if (event.detail === 0 && !drag.current) { latch(undefined); onActivate(entry); }
          }}
          onPointerDown={event => down(event, entry, slot.index)}
          onPointerUp={up}
          onPointerCancel={() => stopDrag(true)}
          onLostPointerCapture={() => {
            if (drag.current?.id === entry.id) stopDrag(true);
          }}
        >
          <span className={styles.reflow} aria-hidden="true">
            <span className={styles.face} data-fan-face={entry.id}>
              {order >= 0 && <b className={styles.pickNumber}>{order + 1}</b>}
              {(entry.offered || entry.manaCost) && <span className={styles.faceTags}>
                {showSummary && entry.offered && <span className={styles.origin}>{entry.origin}</span>}
                {entry.offeredCost
                  ? <span data-testid="card-offer-cost"><ManaText text={entry.offeredCost} className={styles.manaCost} /></span>
                  : entry.manaCost && <ManaText text={entry.manaCost} className={styles.manaCost} />}
              </span>}
              {renderFace(entry)}
              {ready && <span className={styles.release} aria-hidden="true"
                data-above={layout.bottom - slot.liftTop - offset.y - layout.height * slot.liftScale < 30 * slot.liftScale || undefined}>
                {ready}
              </span>}
            </span>
          </span>
        </button>;
      })}
    </div>
    {reorderable && <span role="status" className={styles.screenReaderOnly}>{announcement}</span>}
    {sweeping && hotIndex>=0 && !offset && <span aria-hidden="true" className={styles.tally} style={{
      left:layout.slots[hotIndex-layout.first].liftX, top:layout.bottom-22,
    }}>{hotIndex+1} / {entries.length}</span>}
    <div className={styles.navigation} style={{bottom:size.maximumSlots === undefined ? navigationBottom : "var(--fan-page-bottom, " + navigationBottom + "px)"}} data-fan-occluder data-fan-compact={!showSummary || undefined}
      data-fan-navigation={sweeping ? "summary" : layout.capacity > 0 && entries.length > layout.capacity ? "pages" : offerIndex >= 0 ? "offers" : "summary"}>
      <div aria-hidden="true" className={showSummary ? undefined : styles.screenReaderOnly}>
        {physicalCount} in hand{offerIndex >= 0 && ` + ${entries.length - offerIndex} offers`}
      </div>
      <span role="status" aria-atomic="true" className={styles.screenReaderOnly}>
        {physicalCount} {physicalCount === 1 ? "card" : "cards"} in hand{offerIndex >= 0 && `, ${entries.length - offerIndex} offers`}.
        {layout.capacity > 0 && entries.length > layout.capacity
          && ` Showing ${layout.first + 1} through ${visibleEnd} of ${entries.length}.`}
      </span>
      {!sweeping && layout.capacity > 0 && entries.length > layout.capacity && <div className={styles.sectors}>
        <button type="button" aria-label="Earlier fan" disabled={layout.first === 0}
          onClick={event => moveTo(layout.first - layout.capacity, layout.first - layout.capacity, event.detail === 0)}>←</button>
        <span aria-hidden="true">{layout.first + 1}–{visibleEnd} / {entries.length}</span>
        <button type="button" aria-label="Later fan" disabled={visibleEnd === entries.length}
          onClick={event => moveTo(visibleEnd, visibleEnd, event.detail === 0)}>→</button>
        {offerIndex >= 0 && <button type="button" onClick={() => moveTo(offerIndex, offerIndex)}>Jump to offers</button>}
      </div>}
    </div>
  </div>;
}
