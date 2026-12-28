import { useLayoutEffect, useRef, type RefObject } from "react";
import { reflowHand } from "./motion/handDeparture";
import { interfaceSound } from "./audio/interfaceSound";
import { prefersReducedMotion, reducedMotionQuery } from "../reducedMotion";
import { fanOpening, type layoutFan } from "./fanLayout";

type FanLayout = ReturnType<typeof layoutFan>;
type FanSize = Parameters<typeof layoutFan>[0];

export function useFanMotion<Entry extends { id: string }>({
  root,
  buttons,
  entries,
  layout,
  size,
  windowKey,
  bottomInset,
  reducedMotion,
  sweeping,
  showSummary,
  railLayout,
  hasOffset,
}: {
  root: RefObject<HTMLDivElement | null>;
  buttons: RefObject<Map<string, HTMLButtonElement>>;
  entries: readonly Entry[];
  layout: FanLayout;
  size: FanSize;
  windowKey: string;
  bottomInset?: number;
  reducedMotion?: boolean;
  sweeping: boolean;
  showSummary: boolean;
  railLayout?: string;
  hasOffset: boolean;
}) {
  const previousPositions = useRef(new Map<string, { x: number; top: number }>());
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
    if (hasOffset) {
      const dragged = field.querySelector("[data-fan-entry][data-dragging]")?.firstElementChild;
      dragged?.getAnimations().forEach(animation => animation.cancel());
    }
    const moved = !opening && !mediaMotion && !reducedMotion && !hasOffset ? reflowHand(field) : undefined;
    // An oversized hand mounts only the window around the pointer. Newly
    // exposed entries must never replay the opening as the window scrolls.
    if (sweeping && !opening && !reducedMotion && !mediaMotion) { previousPositions.current.clear(); return; }
    const nextPositions = new Map<string, { x: number; top: number }>();
    for (const slot of resting) {
      const { id } = entries[slot.index];
      const x = bounds.left + slot.x, top = bounds.top + slot.top;
      if (!sweeping) nextPositions.set(id, { x, top });
      if (moved?.has(id)) continue;
      const before = previousPositions.current.get(id);
      const surface = buttons.current.get(id)?.firstElementChild;
      if (!surface?.animate) continue;
      const old = surface.getAnimations()[0];
      if (reducedMotion || mediaMotion) { old?.cancel(); continue; }
      if (hasOffset) continue;
      if (before && before.x === x && before.top === top) continue;
      const current = old ? getComputedStyle(surface).translate : "none";
      old?.cancel();
      if (opening) {
        const { fanOut, rise, delay } = fanOpening(layout, slot);
        surface.animate([
          { translate: `${fanOut}px ${rise}px`, opacity: 0 },
          { translate: `${fanOut * 0.42}px ${rise * 0.34}px`, opacity: 1, offset: 0.52 },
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
  }, [size, entries.length, windowKey, bottomInset, reducedMotion, sweeping, showSummary, railLayout, hasOffset]);
}
