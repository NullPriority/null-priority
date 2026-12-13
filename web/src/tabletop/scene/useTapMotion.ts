import { useLayoutEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import type { Group } from "three";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "../motion/planCues";
import { changedBattlefieldTaps, sampleTapPose, tapDuration, type TapPose } from "../motion/planTapMotion";
import { pitch, placementFace, rectCenter, screenToWorld, type BoardLayout, type CardPlacement, type Size } from "./boardLayout";

type Track = { from: TapPose; to: TapPose; last: number; elapsed: number; destination: string; lift: number; sx: number; sz: number };
type Presented = { motion?: BoardMotion; layout: BoardLayout; size: Size; perspective?: boolean };
const maxTurningSlabs = 12;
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
  if (!node) return;
  const arc = track && progress < 1 ? Math.sin(progress * Math.PI) : 0;
  const lift = arc * (track?.lift ?? 0);
  node.position.set(at.x - rest.x, lift, at.z - rest.z - lift * .4);
  node.rotation.set(-arc * .073, at.yaw - rest.yaw, arc * .09, "YXZ");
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
    const media = owner.matchMedia("(prefers-reduced-motion: reduce)");
    function clear() {
      previous.current = undefined;
      for (const [key, track] of tracks.current) place(nodes.current.get(key), track.to, track.to);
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
      && owner.document.visibilityState === "visible" && !owner.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!continuous) {
      for (const [key, track] of tracks.current) place(nodes.current.get(key), track.to, track.to);
      tracks.current.clear();
      delete canvas.dataset.turning;
      if (measureTap) delete canvas.dataset.tapMotion;
      return;
    }
    if (!advance && !tracks.current.size) return;

    const now = owner.performance.now();
    const destinations = new Map(parentRows(layout).map(row => [row.key, row]));
    const changed = advance && old.motion && motion && (motion.view.receivedAt === undefined || now - motion.view.receivedAt < 400)
      ? changedBattlefieldTaps(old.motion, motion) : undefined;
    const starts = new Map<string, Track>();
    if (changed?.size) {
      const sources = new Map<string, CardPlacement>();
      for (const row of parentRows(old.layout)) for (const member of members(row)) sources.set(member, row);
      for (const row of destinations.values()) {
        const refs = members(row);
        const source = sources.get(refs[0]);
        // A compacted slab follows a single proven source. Leave merges from
        // different positions, or merges with untouched cards, at their new slot.
        if (!source || !refs.every(ref => changed.get(ref) === Boolean(row.card?.tapped) && sources.get(ref) === source)) continue;
        const inFlight = tracks.current.get(source.key);
        const from = inFlight ? sampleTapPose(inFlight.from, inFlight.to, inFlight.elapsed) : pose(source, old.size);
        const to = pose(row, size);
        if (!samePose(from, to)) starts.set(row.key, {
          from, to, last: now, elapsed: 0, destination: destinationKey(row), lift: Math.min(source.width, row.width) * .36,
          sx: source.height / (Math.cos(pitch) * row.width), sz: source.width * Math.cos(pitch) / row.height,
        });
      }
    }

    if (starts.size > maxTurningSlabs) starts.clear();
    const departures = new Set(advance && old.motion && motion ? recentPublicEvents(old.motion, motion).map(departedRef) : []);
    for (const [key, track] of tracks.current) {
      const current = destinations.get(key);
      if (current && samePose(pose(current, size), track.to)
        && destinationKey(current) === track.destination && !starts.has(key)
        && !members(current).some(ref => departures.has(ref))) continue;
      place(nodes.current.get(key), track.to, track.to);
      tracks.current.delete(key);
    }
    if (tracks.current.size + starts.size > maxTurningSlabs) starts.clear();
    for (const [key, track] of starts) {
      place(nodes.current.get(key), track.from, track.to, track, 0);
      tracks.current.set(key, track);
    }
    if (measureTap) {
      if (starts.size) canvas.dataset.tapMotion = JSON.stringify([...starts].map(([ref, track]) => ({ ref, from: track.from, to: track.to })));
      else if (!tracks.current.size) delete canvas.dataset.tapMotion;
    }
    if (tracks.current.size) {
      canvas.dataset.turning = String(tracks.current.size);
      invalidate();
    } else delete canvas.dataset.turning;
  }, [canvas, owner, invalidate, motion, layout, size, perspective]);

  useFrame(() => {
    if (!owner || !tracks.current.size) return;
    const now = owner.performance.now();
    for (const [key, track] of tracks.current) {
      // A cold GPU frame should not consume the quarter-turn.
      track.elapsed += Math.min(54, now - track.last);
      track.last = now;
      place(nodes.current.get(key), sampleTapPose(track.from, track.to, track.elapsed), track.to,
        track, Math.min(1, track.elapsed / tapDuration));
      if (track.elapsed >= tapDuration) tracks.current.delete(key);
    }
    if (tracks.current.size) invalidate();
    else {
      delete canvas.dataset.turning;
      if (measureTap) delete canvas.dataset.tapMotion;
    }
  });

  return nodes.current;
}
