import { useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { faceHeight, unprojectPoint, type BoardLayout, type Point } from "../scene/boardLayout";
import { leavingRect } from "./tableau";
import type { BoardMotion } from "./planCues";
import { consecutiveMotion, departedRef, recentPublicEvents } from "./planCues";
import { changedBattlefieldTaps } from "./planTapMotion";
import { reducedMotionQuery } from "../../reducedMotion";
import { equipmentPath, attachmentLifts, type Origin } from "./equipmentPath";
import { entryDuration, entryPose, reflowStarts, spaceDuration, tokenOrigins } from "./reflowStarts";
import { newEntrySlots } from "./planPermanentArrivals";
import { clashClearance, publicClashes } from "./combatClash";
import { pacing } from "./effectLibrary";
import { resolutionPlan } from "./resolutionPlan";

type Hold = { target: BoardLayout; starts: Map<string, Origin>; progress: number; until: number;
  elapsed: number; origins: Map<string, Point>; slots: Set<string> };
const none = new Map<string, number>();
const noContacts = new Set<string>();
function sameSlots(before: BoardLayout, after: BoardLayout) {
  return before === after || before.cards.length === after.cards.length && before.cards.every((a, index) => {
    const b = after.cards[index];
    return a.key === b.key && a.card?.id === b.card?.id && a.card?.faceDown === b.card?.faceDown &&
      a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;
  });
}
// All picking, arrows and geometry use the same intermediate placements.
// Only the rectangles of surviving visible objects are carried over.
export function useRemovalLayout(layout: BoardLayout, motion: BoardMotion | undefined, enabled: boolean,
  field?: RefObject<HTMLElement | null>, perspective = false) {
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
    const slots = carry?.slots ?? newEntrySlots(old.motion, motion, layout);
    if (!starts.size && !slots.size) { setHold(undefined); return; }
    const origins = carry?.origins ?? tokenOrigins(old.motion, motion, old.layout.cards, layout.cards, slots, ref => {
      const root = field?.current;
      if (!root) return;
      const card = leavingRect(root, motion, ref);
      if (!card) return;
      const bounds = root.getBoundingClientRect();
      if (!bounds.width || !bounds.height) return;
      const point = { x: card.x + card.width / 2 - bounds.x, y: card.y + card.height / 2 - bounds.y };
      return perspective ? unprojectPoint(point, bounds, faceHeight) : point;
    });
    const wave = timed.find(c => c.family === "sweep" || c.family === "banish");
    const delay = !timed.length ? 0 : publicClashes(old.motion, motion).length ? clashClearance
      : wave ? (wave.source ? pacing.sweepStart : 82) + pacing.propagation + 145
      : timed.some(c => !!c.source) ? pacing.impact + 448 : 675;
    const until = carry?.until ?? start + delay;
    const duration = layout.cards.some(row => {
      const origin = starts.get(row.key);
      return origin && (row.relation?.placement === "side" || ("sideHost" in origin && origin.sideHost));
    }) ? 840 : spaceDuration;
    const end = slots.size ? Math.max(duration, entryDuration(slots.size - 1)) : duration;
    const cue = { target:layout, starts, slots, origins, progress:carry?.progress ?? 0, until, elapsed:carry?.elapsed ?? 0 };
    current.current = cue;
    setHold(cue);
    let frame = 0, elapsed = cue.elapsed, last = Math.max(start, until);
    function step() {
      // Artwork uploads or a newly compiled shader can consume a complete
      // wall-clock tween. Advance on painted frames, even on a cold table.
      const now = performance.now();
      elapsed += Math.max(0, Math.min(36, now - last));
      last = now;
      const t = Math.min(1, elapsed / duration);
      if (elapsed >= end) {
        current.current = undefined;
        setHold(undefined);
        return;
      }
      current.current = { ...cue, elapsed, progress: t * t * (3 - 2 * t) };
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
  }, [layout, motion?.view, motion?.scope, enabled, field, perspective]);
  return useMemo(() => {
    if (!hold || !enabled || !sameSlots(hold.target, layout)) return { layout, spawning: none, landed: noContacts };
    const lifts = attachmentLifts(layout.cards, hold.starts, hold.progress);
    const spawning = new Map<string, number>();
    const landed = new Set<string>();
    return { spawning, landed, layout: {
      ...layout,
      cards: layout.cards.map((row) => {
        if (hold.slots.has(row.key) && row.card) {
          const pose = entryPose(row, hold.elapsed, spawning.size, hold.origins.get(row.key));
          spawning.set(row.key, pose.scale);
          if (pose.landed) landed.add(row.key);
          // Retain final geometry and hit targets while fully masked.
          return pose.scale * row.width < 6 ? row : { ...row, ...pose.rect, transferLift: pose.lift,
            entryFan: pose.fan };
        }
        const start = hold.starts.get(row.key);
        const transferLift = row.card && !row.zone ? lifts.get(row.card.id) : undefined;
        if (!start && !transferLift) return row;
        return { ...row, ...(start && equipmentPath(start, row, hold.progress)), transferLift };
      }),
    } };
  }, [layout, hold, enabled]);
}
