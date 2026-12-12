import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { BoardLayout, CardPlacement } from "../scene/boardLayout.ts";
import { consecutiveMotion, recentPublicEvents, type BoardMotion } from "./planCues.ts";

export const arrivalDuration = 420;
export const arrivalContact = 90;

export type PermanentArrival = Readonly<{
  key: string;
  ref: string;
  row: CardPlacement;
  count: number;
  delay: number;
  seed: number;
}>;

function unit(value: number) { return Math.max(0, Math.min(1, value)); }

export function sampleArrivalPose(age: number) {
  const fall = 1 - unit(age / arrivalContact);
  const burst = unit((age - arrivalContact) / 90);
  const settle = unit((age - 180) / (arrivalDuration - 180));
  const glow = age < arrivalContact ? unit(age / arrivalContact) * .65 : 1 - settle;
  return {
    lift: .12 * fall * fall,
    reveal: .17 + .83 * burst,
    glow,
    spread: burst * .7 + settle * .3,
    arc: Math.sin(Math.PI * unit((age - arrivalContact) / 210)),
    fragments: age < arrivalContact ? 0 : (1 - settle) * Math.min(1, burst * 5),
  };
}

function battlefield(view: BoardMotion["view"]) {
  return new Map(Object.entries(record(view.state.players)).flatMap(([seat, value]) => {
    const player = record(value);
    if (player.in === false || player.in === 0) return [];
    return list(player.bf).flatMap(value => {
      const card = record(value);
      return typeof card.id === "string" ? [[card.id, { seat, card }]] as const : [];
    });
  }));
}

function markTransferDelay(motion: Record<string, JsonValue>, delays: Map<string, number>) {
  const landing = record(motion.arrival);
  if (motion.v !== 1 || typeof motion.ref !== "string") return;
  if (motion.kind === "land") delays.set(motion.ref, 230);
  if (motion.kind === "transfer" && record(motion.to).zone === "bf") delays.set(motion.ref, 200);
  if (motion.kind === "stack" && landing.zone === "bf" && typeof landing.ref === "string") delays.set(landing.ref, 200);
}

export function placementContainsArrival(row: CardPlacement, ref: string) {
  return !row.zone && !row.relation && (row.card?.id === ref || Boolean(row.stack?.some(card => card.id === ref)));
}

export function planPermanentArrivals(previous: BoardMotion, current: BoardMotion, layout: BoardLayout): PermanentArrival[] {
  if (!consecutiveMotion(previous, current)) return [];
  const prior = battlefield(previous.view), live = battlefield(current.view);
  const placements = new Map<string, CardPlacement>();
  for (const row of layout.cards) if (!row.zone && !row.relation) {
    for (const card of row.stack ?? (row.card ? [row.card] : [])) {
      if (!card.faceDown) placements.set(card.id, row);
    }
  }
  const lanes = new Map<string, string>();
  for (const { seat } of layout.seats) for (const [lane, cards] of Object.entries(seat.lanes)) {
    for (const card of cards) lanes.set(card.id, seat.id + ":" + lane);
  }
  const delays = new Map<string, number>();
  const received = new Map<string, number>();
  for (const event of recentPublicEvents(previous, current)) {
    markTransferDelay(record(event.motion), delays);
    const facts = record(event.entry_cues), cards = list(facts.cards);
    if (facts.v !== 1 || cards.length > 64) continue;
    for (const value of cards) {
      const { ref, seat } = record(value);
      if (typeof ref !== "string" || typeof seat !== "string" || typeof event.id !== "number") continue;
      const old = prior.get(ref), entry = live.get(ref);
      if (!entry || entry.seat !== seat || entry.card.fd || entry.card.phased_out || typeof entry.card.n !== "string" || entry.card.n === "?"
        || (old && (old.seat !== seat || old.card.fd || old.card.phased_out))) continue;
      if (!received.has(ref)) received.set(ref, event.id);
    }
  }
  const groups = new Map<string, { count: number; representative?: PermanentArrival }>();
  for (const [ref, id] of received) {
    const entry = live.get(ref)!;
    const lane = lanes.get(ref);
    const groupKey = entry.card.tok && lane ? lane : ref;
    const group = groups.get(groupKey) ?? { count: 0 };
    group.count++;
    const row = placements.get(ref);
    if (row && !group.representative) {
      const seed = [...ref].reduce((value, char) => Math.imul(value, 31) + char.charCodeAt(0), id | 0) >>> 0;
      group.representative = { ref, row, key: id + ":" + ref, seed, delay: delays.get(ref) ?? 0, count: 1 };
    }
    groups.set(groupKey, group);
  }
  return [...groups.values()].flatMap(({ count, representative }) => representative ? [{ ...representative, count }] : []).slice(0, 2);
}
