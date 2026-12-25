import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { BoardLayout } from "../scene/boardLayout";
import type { BoardMotion } from "./planCues";
import { consecutiveMotion, departedRef, recentPublicEvents } from "./planCues";
import { changedBattlefieldTaps } from "./planTapMotion";
import { reducedMotionQuery } from "../../reducedMotion";
import { equipmentPath, attachmentLifts, type Origin } from "./equipmentPath";
import { reflowStarts } from "./reflowStarts";
import { clashClearance, publicClashes } from "./combatClash";
import { pacing } from "./effectLibrary";
import { resolutionPlan } from "./resolutionPlan";

type Hold = { target: BoardLayout; starts: Map<string, Origin>; progress: number; until: number };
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
    const media = reducedMotionQuery(window);
    if (document.hidden || media.matches || (old.motion.view !== motion.view &&
        motion.view.receivedAt != null && start - motion.view.receivedAt > 400)) {
      setHold(undefined);
      return;
    }
    // An intervening priority packet can arrive before the death flash.
    // Keep the same deadline while the actual card geometry is unchanged.
    const carry = active && sameSlots(active.target, layout) ? active : undefined;
    const timed = carry ? [] : resolutionPlan(old.motion, motion).filter((c) => c.targets.some((t) => t.kind === "card" && t.to));
    // Same-view geometry belongs to resizing, seat exits or attack previews.
    if (!carry && old.motion.view === motion.view) { setHold(undefined); return; }
    const starts = carry?.starts ?? reflowStarts(old.layout.cards, layout.cards,
      new Set(recentPublicEvents(old.motion, motion).map(departedRef)),
      changedBattlefieldTaps(old.motion, motion), active);
    if (!starts.size) { setHold(undefined); return; }
    const delay = !timed.length ? 0 : publicClashes(old.motion, motion).length ? clashClearance
      : timed.some(c => !!c.source) ? pacing.impact + 448 : 675;
    const until = carry?.until ?? start + delay;
    const duration = layout.cards.some(row => {
      const origin = starts.get(row.key);
      return origin && (row.relation?.placement === "side" || ("sideHost" in origin && origin.sideHost));
    }) ? 840 : 315;
    const cue = { target:layout, starts, progress:carry?.progress ?? 0, until };
    current.current = cue;
    setHold(cue);
    let frame = 0;
    function step() {
      const t = Math.max(0, Math.min(1, (performance.now() - until) / duration));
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
  }, [layout, motion?.view, motion?.scope, enabled]);
  return useMemo(() => {
    if (!hold || !enabled || hold.target !== layout) return layout;
    const lifts = attachmentLifts(layout.cards, hold.starts, hold.progress);
    return {
      ...layout,
      cards: layout.cards.map((row) => {
        const start = hold.starts.get(row.key);
        const transferLift = row.card && !row.zone ? lifts.get(row.card.id) : undefined;
        if (!start && !transferLift) return row;
        return { ...row, ...(start && equipmentPath(start, row, hold.progress)), transferLift };
      }),
    };
  }, [layout, hold, enabled]);
}
