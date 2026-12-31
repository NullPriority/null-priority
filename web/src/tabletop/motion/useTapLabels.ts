import { useLayoutEffect, useRef } from "react";
import { perspectiveBounds, placementFace, type BoardLayout, type CardPlacement, type Size } from "../scene/boardLayout";
import { changedBattlefieldTaps, tapDuration } from "./planTapMotion";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { prefersReducedMotion } from "../../reducedMotion";

export type Anchor = { element: HTMLElement; dx: number; dy: number; stat: HTMLElement | null; sx: number; sy: number };

export function positionLabels(hint: Anchor | undefined, progress: number) {
  if (!hint) return;
  const remaining = 1 - progress;
  hint.element.style.translate = remaining ? `${hint.dx * remaining}px ${hint.dy * remaining}px` : "";
  if (hint.stat) hint.stat.style.translate = remaining ? `${hint.sx * remaining}px ${hint.sy * remaining}px` : "";
}

export function projectedShift(element: HTMLElement, source: CardPlacement, row: CardPlacement, size: Size, perspective?: boolean): Anchor {
  const old = perspective ? perspectiveBounds(source, size, placementFace(source)) : source;
  const next = perspective ? perspectiveBounds(row, size, placementFace(row)) : row;
  return {
    element, stat: element.querySelector<HTMLElement>("[data-power-toughness]"),
    dx: old.x - next.x + (old.width - next.width) / 2,
    dy: old.y - next.y + (old.height - next.height) / 2,
    // Readouts sit seven percent in from the right edge.
    sx: .43 * (old.width - next.width),
    sy: .5 * (old.height - next.height),
  };
}

// React commits the accessible layer before the separate canvas root.
// Keep overlays at the old coordinates until useTapMotion takes ownership.
const queued = new WeakMap<HTMLElement, Anchor>();
export function claimShift(element: HTMLElement) {
  queued.delete(element);
}

export function useTapLabels(anchors: Map<string, HTMLButtonElement>, motion: BoardMotion | undefined,
    layout: BoardLayout, size: Size, perspective: boolean) {
  const previous = useRef<{ motion: BoardMotion; layout: BoardLayout; size: Size; perspective: boolean }>(undefined);
  useLayoutEffect(() => {
    const old = previous.current;
    previous.current = motion && { motion, layout, size, perspective };
    if (!old || !motion || old.motion.view === motion.view || !consecutiveMotion(old.motion, motion) ||
        old.size.width !== size.width || old.size.height !== size.height || old.perspective !== perspective ||
        document.hidden || prefersReducedMotion(window)) return;
    const changed = changedBattlefieldTaps(old.motion, motion);
    if (!changed.size) return;
    const seats = new Set(old.layout.cards.filter(r => r.card && changed.has(r.card.id)).map(r => r.seat));
    const before = new Map(old.layout.cards.map(row => [row.key, row]));
    const held: Anchor[] = [];
    for (const row of layout.cards) {
      if (!row.card || row.zone || row.relation || !seats.has(row.seat)) continue;
      const source = before.get(row.key), element = anchors.get(row.key);
      if (!element || !source || source.card?.id !== row.card.id || source.seat !== row.seat ||
          source.card.faceDown !== row.card.faceDown || source.card.related?.length || row.card.related?.length ||
          source.card.tapped === row.card.tapped && source.laneKey !== row.laneKey || element.style.translate) continue;
      if (source.x === row.x && source.y === row.y && source.width === row.width && source.height === row.height) continue;
      const anchor = projectedShift(element, source, row, size, perspective);
      queued.set(element, anchor);
      positionLabels(anchor, 0);
      held.push(anchor);
    }
    if (!held.length) return;
    const release = () => {
      for (const hint of held) if (queued.get(hint.element) === hint) {
        positionLabels(hint, 1);
        queued.delete(hint.element);
      }
    };
    const timer = window.setTimeout(release, tapDuration);
    return () => { window.clearTimeout(timer); release(); };
  }, [anchors, motion?.view, motion?.scope, layout, size, perspective]);
}
