import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "./planCues.ts";

export const tapDuration = 540;

export function tapProgress(elapsed: number) {
  const t = Math.min(1, Math.max(0, elapsed / tapDuration));
  return t * t * (3 - 2 * t);
}

type TapState = { seat: string; face: string; tapped: boolean; publicObject?: string };
export type TapPose = { x: number; z: number; yaw: number };

function battlefieldTaps(players: JsonValue | undefined) {
  const cards = new Map<string, TapState>();
  for (const [seat, entry] of Object.entries(record(players))) {
    const player = record(entry);
    if (player.in === 0 || player.in === false) continue;
    for (const permanent of list(player.bf)) {
      const card = record(permanent);
      if (typeof card.id !== "string" || card.phased_out) continue;
      // A public face-down object can tap without revealing its print.
      const face = card.fd || card.n === "?" ? "back" : JSON.stringify([card.cid, card.face ?? 0]);
      const publicObject = face !== "back" && typeof card.cid === "string" && card.cid &&
        typeof card.n === "string" && card.n && (card.face === undefined || card.face === 0 || card.face === 1)
        ? JSON.stringify([card.cid, card.incarnation]) : undefined;
      cards.set(card.id, { seat, face, publicObject, tapped: card.tap === 1 || card.tap === true });
    }
  }
  return cards;
}

export function battlefieldTurns(previous: BoardMotion, current: BoardMotion) {
  const taps = new Map<string, boolean>();
  const transforms = new Set<string>();
  if (!consecutiveMotion(previous, current)) return {taps, transforms};
  const before = battlefieldTaps(previous.view.state.players);
  const departed = new Set(recentPublicEvents(previous, current).map(departedRef));
  for (const [id, card] of battlefieldTaps(current.view.state.players)) {
    const old = before.get(id);
    if (!old || departed.has(id) || old.seat !== card.seat) continue;
    if (old.face === card.face && old.tapped !== card.tapped) taps.set(id, card.tapped);
    if (old.face !== card.face && card.publicObject && old.publicObject === card.publicObject) transforms.add(id);
  }
  return {taps, transforms};
}

export function changedBattlefieldTaps(previous: BoardMotion, current: BoardMotion) {
  return battlefieldTurns(previous, current).taps;
}

export function sampleTapPose(from: TapPose, to: TapPose, elapsed: number): TapPose {
  if (elapsed <= 0) return from;
  if (elapsed >= tapDuration) return to;
  const ease = tapProgress(elapsed);
  return {
    x: from.x + (to.x - from.x) * ease,
    z: from.z + (to.z - from.z) * ease,
    yaw: from.yaw + (to.yaw - from.yaw) * ease,
  };
}
