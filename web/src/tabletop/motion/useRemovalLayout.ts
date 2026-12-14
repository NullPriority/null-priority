import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { BoardLayout, Rect } from "../scene/boardLayout";
import type { BoardMotion } from "./planCues";
import { consecutiveMotion } from "./planCues";
import { clashClearance, publicClashes } from "./combatClash";
import { pacing } from "./effectLibrary";
import { resolutionPlan } from "./resolutionPlan";

type Hold = { target: BoardLayout; starts: Map<string, Rect>; progress: number; until: number };
function sameSlots(before: BoardLayout, after: BoardLayout) {
  return before === after || before.cards.length === after.cards.length && before.cards.every((a, index) => {
    const b = after.cards[index];
    return a.key === b.key && a.card?.id === b.card?.id && a.card?.faceDown === b.card?.faceDown &&
      a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;
  });
}
// All picking, arrows and geometry use the same intermediate placements.
// Only the rectangles of surviving visible objects are carried over.
export function useRemovalLayout(layout: BoardLayout, motion: BoardMotion | undefined, enabled: boolean) {
  const previous = useRef<{ motion: BoardMotion; layout: BoardLayout } | undefined>(undefined);
  const [hold, setHold] = useState<Hold>();
  const current = useRef<Hold | undefined>(undefined);
  useLayoutEffect(() => {
    const old = previous.current;
    previous.current = enabled && motion ? { motion, layout } : undefined;
    const active = current.current;
    current.current = undefined;
    if (!old || !motion || !enabled || old.motion.scope !== motion.scope ||
        (old.motion.view !== motion.view && !consecutiveMotion(old.motion, motion))) {
      setHold(undefined);
      return;
    }
    const start = performance.now();
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    if (document.hidden || media.matches || (old.motion.view !== motion.view &&
        motion.view.receivedAt != null && start - motion.view.receivedAt > 400)) {
      setHold(undefined);
      return;
    }
    // An intervening priority packet can arrive before the death flash.
    // Keep the same deadline while the actual card geometry is unchanged.
    const carry = active && sameSlots(active.target, layout) ? active : undefined;
    const timed = carry ? [] : resolutionPlan(old.motion, motion).filter((c) => c.targets.some((t) => t.kind === "card" && t.to));
    if (!carry && !timed.length) { setHold(undefined); return; }
    const before = new Map(old.layout.cards.filter((c) => c.card && !c.zone).map((c) => [c.card!.id, c]));
    const starts = carry?.starts ?? new Map<string, Rect>();
    if (!carry) for (const row of layout.cards) {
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
    const delay = publicClashes(old.motion, motion).length ? clashClearance
      : timed.some(c => !!c.source) ? pacing.impact + 448 : 675;
    const until = carry?.until ?? start + delay;
    const cue = { target:layout, starts, progress:carry?.progress ?? 0, until };
    current.current = cue;
    setHold(cue);
    let frame = 0;
    function step() {
      const t = Math.max(0, Math.min(1, (performance.now() - until) / 257));
      if (t >= 1) {
        current.current = undefined;
        setHold(undefined);
        return;
      }
      current.current = { ...cue, progress: t * t * (3 - 2 * t) };
      setHold(current.current);
      frame = requestAnimationFrame(step);
    }
    const timer = window.setTimeout(step, Math.max(0, until - start));
    function clear() {
      current.current = undefined;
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
    if (!hold || !enabled || hold.target !== layout) return layout;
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
  }, [layout, hold, enabled]);
}
