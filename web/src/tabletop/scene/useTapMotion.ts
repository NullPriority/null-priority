import { useLayoutEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import type { Group } from "three";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "../motion/planCues";
import { changedBattlefieldTaps, sampleTapPose, tapDuration, tapProgress, type TapPose } from "../motion/planTapMotion";
import { pitch, placementFace, rectCenter, screenToWorld, type BoardLayout, type CardPlacement, type Size } from "./boardLayout";

import { placeSlabLabels } from "./slabLabelPose";
import { claimShift, positionLabels, projectedShift, type Anchor } from "../motion/useTapLabels";
import { prefersReducedMotion, reducedMotionQuery } from "../../reducedMotion";

type Track = { anchor?: Anchor; turning: boolean; from: TapPose; to: TapPose; last: number; elapsed: number; destination: string; lift: number; sx: number; sz: number };
type Presented = { motion?: BoardMotion; layout: BoardLayout; size: Size; perspective?: boolean };
const maxTurningSlabs = 48;
const measureTap = import.meta.env.DEV || import.meta.env.VITE_TABLETOP_METRICS === "1";

function pose(row: CardPlacement, size: Size): TapPose {
  const [x, , z] = screenToWorld(rectCenter(row), size, placementFace(row));
  return { x, z, yaw: row.card?.tapped ? Math.PI / 2 : 0 };
}

function parentRows(layout: BoardLayout) {
  return layout.cards.filter(row => !row.zone && !row.relation && row.card && !row.card.related?.length);
}

function members(row: CardPlacement) {
  return row.stack?.length ? row.stack.map(card => card.id) : [row.card!.id];
}

function destinationKey(row: CardPlacement) {
  return JSON.stringify([row.seat, row.card?.faceDown, row.card?.artKey ?? row.card?.art, row.width, row.height, members(row)]);
}

function samePose(a: TapPose, b: TapPose) {
  return a.x === b.x && a.z === b.z && a.yaw === b.yaw;
}

function place(node: Group | undefined, at: TapPose, rest: TapPose, track?: Track, progress = 1) {
  if (track) positionLabels(track.anchor, progress);
  if (!node) return;
  const arc = track?.turning && progress < 1 ? Math.sin(progress * Math.PI) : 0;
  const lift = arc * (track?.lift ?? 0);
  node.position.set(at.x - rest.x, lift, at.z - rest.z - lift * .4);
  node.rotation.set(-arc * .073, at.yaw - rest.yaw, arc * .09, "YXZ");
  if (track && track.from.yaw !== track.to.yaw) placeSlabLabels(node, at.yaw - rest.yaw);
  node.scale.set(1 + ((track?.sx ?? 1) - 1) * (1 - progress), 1, 1 + ((track?.sz ?? 1) - 1) * (1 - progress));
}

export function useTapMotion({ motion, layout, size, perspective }: Presented) {
  const invalidate = useThree(state => state.invalidate);
  const canvas = useThree(state => state.gl.domElement);
  const owner = canvas.ownerDocument.defaultView;
  const previous = useRef<Presented>(undefined);
  const nodes = useRef(new Map<string, Group>());
  const tracks = useRef(new Map<string, Track>());

  useLayoutEffect(() => {
    if (!owner) return;
    const media = reducedMotionQuery(owner);
    function clear() {
      previous.current = undefined;
      for (const [key, track] of tracks.current) place(nodes.current.get(key), track.to, track.to, track);
      tracks.current.clear();
      delete canvas.dataset.turning;
      if (measureTap) delete canvas.dataset.tapMotion;
      invalidate();
    }
    owner.document.addEventListener("visibilitychange", clear);
    media.addEventListener("change", clear);
    return () => {
      owner.document.removeEventListener("visibilitychange", clear);
      media.removeEventListener("change", clear);
      clear();
    };
  }, [canvas, owner, invalidate]);

  useLayoutEffect(() => {
    const old = previous.current;
    previous.current = { motion, layout, size, perspective };
    if (!owner) return;
    const advance = old?.motion?.view !== motion?.view;
    const continuous = old?.motion && motion && old.motion.scope === motion.scope
      && (!advance || consecutiveMotion(old.motion, motion))
      && old.size.width === size.width && old.size.height === size.height && old.perspective === perspective
      && owner.document.visibilityState === "visible" && !prefersReducedMotion(owner);
    if (!continuous) {
      for (const [key, track] of tracks.current) place(nodes.current.get(key), track.to, track.to, track);
      tracks.current.clear();
      delete canvas.dataset.turning;
      if (measureTap) delete canvas.dataset.tapMotion;
      return;
    }
    const preview = !advance && old.layout !== layout &&
      (old.layout.cards.some(row => row.card?.attackPreview) || layout.cards.some(row => row.card?.attackPreview));
    if (!advance && !preview && !tracks.current.size) return;

    const now = owner.performance.now();
    const destinations = new Map(parentRows(layout).map(row => [row.key, row]));
    const changed = advance && old.motion && motion && (motion.view.receivedAt === undefined || now - motion.view.receivedAt < 400)
      ? changedBattlefieldTaps(old.motion, motion) : new Map<string, boolean>();
    if (preview) {
      for (const prior of old.layout.cards) {
        const after = destinations.get(prior.key);
        if (prior.card && after?.card && (prior.card.attackPreview || after.card.attackPreview)
          && Boolean(prior.card.tapped) !== Boolean(after.card.tapped)) {
          changed.set(prior.card.id, Boolean(after.card.tapped));
        }
      }
    }
    let movingLands = 0;
    const starts = new Map<string, Track>();
    const departures = new Set(advance && old.motion && motion ? recentPublicEvents(old.motion, motion).map(departedRef) : []);
    if (changed?.size) {
      const sources = new Map<string, CardPlacement>();
      for (const row of parentRows(old.layout)) for (const member of members(row)) sources.set(member, row);
      const affected = new Set([...changed.keys()].map(id => sources.get(id)?.seat));
      const field = canvas.closest("[data-testid=meridian-field]");
      for (const row of destinations.values()) {
        if (!affected.has(row.seat)) continue;
        const refs = members(row);
        const source = sources.get(refs[0]);
        if (!source || source.seat !== row.seat || source.card?.faceDown !== row.card?.faceDown ||
            refs.some(id => departures.has(id) || sources.get(id) !== source)) continue;
        const turning = refs.every(id => changed.get(id) === Boolean(row.card?.tapped));
        // A stable neighbour can slide to make space, even though its tap
        // state did not change. Never bridge a regroup, page or replacement.
        if (!turning && (refs.some(id => changed.has(id)) || source.laneKey !== row.laneKey ||
            source.key !== row.key || source.card?.tapped !== row.card?.tapped ||
            source.card?.art !== row.card?.art || source.card?.name !== row.card?.name ||
            members(source).length !== refs.length)) continue;
        const running = tracks.current.get(source.key);
        const to = pose(row, size);
        if (running && samePose(running.to, to) && running.destination === destinationKey(row)) continue;
        const from = running ? sampleTapPose(running.from, running.to, running.elapsed) : pose(source, old.size);
        if (samePose(from, to) && source.width === row.width && source.height === row.height) continue;
        const remaining = running ? 1 - tapProgress(running.elapsed) : 0;
        const element = field?.querySelector<HTMLElement>('[data-scene-key="' + CSS.escape(row.key) + '"]');
        const anchor = element ? projectedShift(element, source, row, size, perspective) : undefined;
        if (anchor && running?.anchor) {
          anchor.dx += remaining * running.anchor.dx;
          anchor.dy += remaining * running.anchor.dy;
          anchor.sx += remaining * running.anchor.sx;
          anchor.sy += remaining * running.anchor.sy;
        }
        // The previous layout has already swapped axes, even on a reversal
        // before the visual midpoint. Carry its unfinished scale with it.
        const swap = Boolean(source.card?.tapped) !== Boolean(row.card?.tapped);
        const width = source.width * (1 + ((running?.sx ?? 1) - 1) * remaining);
        const height = source.height * (1 + ((running?.sz ?? 1) - 1) * remaining);
        const depth = Math.cos(pitch);
        const land = row.lane === "lands";
        const delay = land && turning && !running ? Math.min(movingLands++, 4) * 55 : 0;
        starts.set(row.key, {
          from, to, turning, anchor, last: now, elapsed: -delay, destination: destinationKey(row),
          lift: Math.min(source.width, row.width) * .30,
          sx: swap ? height / (depth * row.width) : width / row.width,
          sz: swap ? width * depth / row.height : height / row.height,
        });
      }
    }

    if (starts.size > maxTurningSlabs) starts.clear();
    for (const [key, track] of tracks.current) {
      const current = destinations.get(key);
      if (current && samePose(pose(current, size), track.to)
        && destinationKey(current) === track.destination && !starts.has(key)
        && !members(current).some(ref => departures.has(ref))) continue;
      place(nodes.current.get(key), track.to, track.to, track);
      tracks.current.delete(key);
    }
    if (tracks.current.size + starts.size > maxTurningSlabs) starts.clear();
    for (const [key, track] of starts) {
      if (track.anchor) claimShift(track.anchor.element);
      place(nodes.current.get(key), track.from, track.to, track, 0);
      tracks.current.set(key, track);
    }
    if (measureTap) {
      const turning = [...starts].filter(([,track]) => track.turning);
      if (turning.length) canvas.dataset.tapMotion = JSON.stringify(turning.map(([ref, track]) => ({ ref, from: track.from, to: track.to, delay: -track.elapsed, duration: tapDuration })));
      else if (!tracks.current.size) delete canvas.dataset.tapMotion;
    }
    if (tracks.current.size) {
      canvas.dataset.turning = String(tracks.current.size);
      invalidate();
    } else delete canvas.dataset.turning;
  }, [canvas, owner, invalidate, motion, layout, size, perspective]);

  useFrame(state => {
    if (!owner || !tracks.current.size) return;
    const now = owner.performance.now();
    for (const [key, track] of tracks.current) {
      // A cold GPU frame should not consume the quarter-turn.
      track.elapsed += Math.min(32, Math.max(0, now - track.last));
      track.last = now;
      place(nodes.current.get(key), sampleTapPose(track.from, track.to, track.elapsed), track.to,
        track, tapProgress(track.elapsed));
      if (track.elapsed >= tapDuration) tracks.current.delete(key);
    }
    if (tracks.current.size) invalidate();
    else {
      delete canvas.dataset.turning;
      if (measureTap) delete canvas.dataset.tapMotion;
      // A stationary pointer can end up over a different card when the
      // battlefield reflows. Re-hit-test once using the final transforms.
      const pointer = state.internal.lastEvent.current;
      if (pointer?.type === "pointermove" && pointer.buttons === 0 &&
          canvas.ownerDocument.elementFromPoint(pointer.clientX, pointer.clientY) === canvas) {
        state.scene.updateMatrixWorld();
        state.events.update?.();
      }
    }
  });

  return nodes.current;
}
