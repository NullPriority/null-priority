import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import { consecutiveMotion, type BoardMotion } from "./planCues.ts";

export type ZoneCue =
  | { kind: "draw"; seat: string; count: number; refs: readonly string[] }
  | { kind: "land"; seat: string; ref: string; origin: string };

const landOrigins = ["hand", "ex", "gy", "cmd", "known_top"] as const;

function rows(value: JsonValue | undefined) {
  return list(value).map(record);
}

function includesRef(value: JsonValue | undefined, ref: string) {
  return rows(value).some(row => row.id === ref && !row.fd && row.n !== "?");
}

function cardRefs(value: JsonValue | undefined) {
  return rows(value).flatMap(row => typeof row.id === "string" && !row.fd && row.n !== "?" ? [row.id] : []);
}

function gain(field: "hand_n" | "lib_n", before: Record<string, JsonValue>, after: Record<string, JsonValue>) {
  const a = before[field], b = after[field];
  return typeof a === "number" && typeof b === "number" ? b - a : undefined;
}

export function planZoneCues(previous: BoardMotion, next: BoardMotion, ownSeat: string): ZoneCue[] {
  if (!consecutiveMotion(previous, next)) return [];
  const before = record(previous.view.state.players), after = record(next.view.state.players);
  const seen = previous.view.events.reduce((max, event) =>
    typeof event.id === "number" && Number.isSafeInteger(event.id) ? Math.max(max, event.id) : max, 0);
  const unique = new Set<number>();
  const draws = new Map<string, { count: number; refs: string[] }>();
  const lands: Array<{ seat: string; ref: string }> = [];
  const ambiguousLands = new Set<string>();
  for (const event of next.view.events) {
    const id = event.id, seat = event.a;
    if (typeof id !== "number" || !Number.isSafeInteger(id) || id <= seen || unique.has(id)
      || event.pub !== true || typeof seat !== "string" || !(seat in after)
      || record(after[seat]).in === 0 || record(after[seat]).in === false) continue;
    unique.add(id);
    const evidence = record(event.motion);
    if (evidence.v !== 1) continue;
    if (evidence.kind === "draw" && event.c === "card.draw" && typeof evidence.count === "number"
      && Number.isSafeInteger(evidence.count) && evidence.count > 0 && evidence.count <= 64) {
      const entry = draws.get(seat) ?? { count: 0, refs: [] };
      entry.count += evidence.count;
      if (seat === ownSeat && next.view.principal === "pilot:" + seat && evidence.count === 1 && typeof evidence.ref === "string") entry.refs.push(evidence.ref);
      draws.set(seat, entry);
    }
    if (evidence.kind === "land" && event.c === "land.play" && typeof evidence.ref === "string") {
      if (lands.some(item => item.ref === evidence.ref)) ambiguousLands.add(evidence.ref);
      lands.push({ seat, ref: evidence.ref });
    }
  }

  const cues: ZoneCue[] = [];
  for (const [seat, { count, refs }] of draws) {
    const old = record(before[seat]), live = record(after[seat]);
    if (gain("hand_n", old, live) !== count || gain("lib_n", old, live) !== -count) continue;
    const oldHand = new Set(cardRefs(old.hand));
    const current = new Set(cardRefs(live.hand));
    const exact = refs.length === count && new Set(refs).size === count
      && [...oldHand].every(ref => current.has(ref)) && refs.every(ref => current.has(ref) && !oldHand.has(ref));
    cues.push({ kind: "draw", seat, count, refs: exact ? refs : [] });
  }
  for (const { seat, ref } of lands) {
    if (ambiguousLands.has(ref) || !includesRef(record(after[seat]).bf, ref)
      || Object.values(before).some(player => includesRef(record(player).bf, ref))) continue;
    const origins = Object.values(before).flatMap(player => landOrigins.filter(zone => includesRef(record(player)[zone], ref)));
    const stillAtSource = Object.values(after).some(player => landOrigins.some(zone => includesRef(record(player)[zone], ref)));
    if (stillAtSource) continue;
    if (origins.length === 1) cues.push({ kind: "land", seat, ref, origin: origins[0] });
    else if (!origins.length && seat !== ownSeat) {
      // Only the public destination is known. No private slot or zone is inferred.
      cues.push({ kind: "land", seat, ref, origin: "arrival" });
    }
  }
  return cues.length > 8 ? [] : cues;
}
