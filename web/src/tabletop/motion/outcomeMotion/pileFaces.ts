import { list, record } from "../../../choices.ts";
import type { JsonValue } from "../../../generated/protocol.ts";
import type { BoardMotion } from "../planCues.ts";

export type Face = Record<string, JsonValue> & { id: string; n: string };
type Zone = "hand" | "gy" | "ex" | "cmd";

export function player(motion: BoardMotion, seat: string) {
  return record(record(motion.view.state.players)[seat]);
}

function visible(card: Record<string, JsonValue>): card is Face {
  return typeof card.id === "string" && !!card.id && typeof card.n === "string" && !!card.n
    && card.n !== "?" && !card.fd && !card.phased_out;
}

// Only compare complete projections. Even a matching net count can hide
// simultaneous movement in both directions. Never consult a deck or known_hand.
export function changedFaces(before: BoardMotion, after: BoardMotion, seat: string,
  zone: Zone, count: number, arriving: boolean): Face[] {
  if (before.view.principal !== after.view.principal || before.scope !== after.scope
    || (zone === "hand" && after.view.principal !== "pilot:" + seat)) return [];
  function snapshot(motion: BoardMotion) {
    const row = player(motion, seat);
    const cards = list(row[zone]).map(record);
    const size = row[zone + "_n"] ?? (zone === "hand" ? undefined : cards.length);
    if (size !== cards.length || !cards.every(visible) || new Set(cards.map(c => c.id)).size !== size) return;
    return cards;
  }
  const old = snapshot(before), live = snapshot(after);
  if (!old || !live) return [];
  const [less, more] = arriving ? [old, live] : [live, old];
  if (more.length - less.length !== count) return [];
  const stable = new Set(less.map(c => c.id));
  const delta = more.filter(c => !stable.has(c.id));
  return delta.length === count ? delta : [];
}

export function visiblePermanent(motion: BoardMotion, ref: string) {
  return Object.values(record(motion.view.state.players)).flatMap(row => list(record(row).bf))
    .map(record).filter(visible).find(card => card.id === ref);
}

export function publicFace(motion: BoardMotion, seat: string, zone: "gy" | "ex" | "bf", ref?: string) {
  const cards = list(player(motion, seat)[zone]).map(record);
  const card = ref ? cards.find(c => c.id === ref) : zone === "gy" ? cards.at(-1) : cards.find(c => !c.fd);
  return card && visible(card) ? card : undefined;
}

// An unregistered CSS variable interpolates discretely. Both surfaces share
// one animation clock, with a hard switch exactly at the edge-on pose.
// A late print update must never make the reverse side show a second face.
export function pileSides(path: Keyframe[], open: boolean, landed: boolean, edge = .46): Keyframe[] {
  const side = (offset: number, face: boolean) => ({
    offset,
    "--np-pile-face": face ? "visible" : "hidden",
    "--np-pile-sleeve": face ? "hidden" : "visible",
  });
  const sides = open === landed ? [] : [side(edge, open), side(edge, landed)];
  return [side(0, open), ...path, ...sides, side(1, landed)].sort((a, b) => (a.offset ?? 0) - (b.offset ?? 0));
}
