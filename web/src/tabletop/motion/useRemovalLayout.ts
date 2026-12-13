import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { BoardLayout, Rect } from "../scene/boardLayout";
import type { BoardMotion } from "./planCues";
import { consecutiveMotion } from "./planCues";
import { pacing } from "./effectLibrary";
import { resolutionPlan } from "./resolutionPlan";

type Hold = { view: BoardMotion["view"]; target: BoardLayout; starts: Map<string, Rect>; progress: number };
// All picking, arrows and geometry use the same intermediate placements.
// Only the rectangles of surviving visible objects are carried over.
export function useRemovalLayout(layout: BoardLayout, motion: BoardMotion | undefined, enabled: boolean) {
  const previous = useRef<{ motion: BoardMotion; layout: BoardLayout } | undefined>(undefined);
  const [hold, setHold] = useState<Hold>();
  useLayoutEffect(() => {
    const old = previous.current;
    previous.current = enabled && motion ? { motion, layout } : undefined;
    if (!old || !motion || !enabled || old.motion.view === motion.view || !consecutiveMotion(old.motion, motion)) {
      if (old?.layout !== layout || !enabled || old?.motion.view !== motion?.view) setHold(undefined);
      return;
    }
    const start = performance.now();
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    if (document.hidden || media.matches || (motion.view.receivedAt != null && start - motion.view.receivedAt > 400))
      return;
    const timed = resolutionPlan(old.motion, motion).filter((c) => c.targets.some((t) => t.kind === "card" && t.to));
    if (!timed.length) return;
    const before = new Map(old.layout.cards.filter((c) => c.card && !c.zone).map((c) => [c.card!.id, c]));
    const starts = new Map<string, Rect>();
    for (const row of layout.cards) {
      if (row.zone || !row.card) continue;
      const same = before.get(row.card.id);
      if (
        !same ||
        row.card.faceDown ||
        row.seat !== same.seat ||
        same.card?.faceDown ||
        !!row.relation !== !!same.relation
      )
        return;
      if (same.x !== row.x || same.y !== row.y || same.width !== row.width || same.height !== row.height) {
        starts.set(row.key, { x: same.x, y: same.y, width: same.width, height: same.height });
      }
    }
    if (!starts.size) return;
    const cue = { view: motion.view, target: layout, starts, progress: 0 };
    setHold(cue);
    let frame = 0;
    const wait = timed.some((c) => !!c.source) ? pacing.impact + 448 : 675;
    function step() {
      const t = Math.max(0, Math.min(1, (performance.now() - start - wait) / 257));
      if (t >= 1) {
        setHold(undefined);
        return;
      }
      setHold({ ...cue, progress: t * t * (3 - 2 * t) });
      frame = requestAnimationFrame(step);
    }
    const timer = window.setTimeout(step, wait);
    function clear() {
      window.clearTimeout(timer);
      cancelAnimationFrame(frame);
      setHold(undefined);
    }
    document.addEventListener("visibilitychange", clear);
    media.addEventListener("change", clear);
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", clear);
      media.removeEventListener("change", clear);
    };
  }, [layout, motion?.view, enabled]);
  return useMemo(() => {
    if (!hold || hold.target !== layout || hold.view !== motion?.view) return layout;
    const f = (first: number, last: number) => first + (last - first) * hold.progress;
    return {
      ...layout,
      cards: layout.cards.map((row) => {
        const start = hold.starts.get(row.key);
        return !start
          ? row
          : {
              ...row,
              x: f(start.x, row.x),
              y: f(start.y, row.y),
              width: f(start.width, row.width),
              height: f(start.height, row.height),
            };
      }),
    };
  }, [layout, hold, motion?.view]);
}
