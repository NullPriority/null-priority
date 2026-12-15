import type { JsonValue } from "../generated/protocol";
import type { ActivityEvent } from "../activityPresentation";
import { departureSet } from "./motion/publicDepartures.ts";
import { list, record } from "../choices.ts";

type Departure = ActivityEvent & { destinationSeat: string };

export type ImpactSummary = {
  damage: number;
  affected: number;
  destroyed: Departure[];
};
type MassMove = {
  destination: "gy" | "ex";
  moved: Departure[];
  bySeat: Array<[string, number]>;
};
export type FeedRow = ActivityEvent & { impact?: ImpactSummary; move?: MassMove };

// A run of same-name log messages isn't proof of a wipe. Require the
// consecutive per-card public departures and their spell resolution.
// Keep any ambiguous run verbatim, including older or filtered history.
function moveEndingAt(events: readonly ActivityEvent[], last: number,
  rows: ReadonlyMap<JsonValue, Record<string,JsonValue>>) {
  const end = events[last];
  const name = end.source?.label;
  const resolved = rows.get(end.id);
  const stack = record(resolved?.motion);
  if (end.code !== "stack.resolve" || end.private || !name || end.source?.kind !== "spell" ||
      resolved?.pub !== true || stack.kind !== "stack" || stack.v !== 1 || typeof stack.ref !== "string") return;
  const code = events[last - 1]?.code;
  if (code !== "permanent.exile" && code !== "permanent.destroyed") return;
  const destination = code === "permanent.exile" ? "ex" : "gy";
  const moved: Departure[] = [];
  const seen = new Set<string>();
  const tally = new Map<string, number>();
  for (let i = last - 1; i >= 0; i--) {
    const event = events[i];
    if (event.code !== code) break;
    const fact = rows.get(event.id);
    const departure = record(fact?.motion);
    const card = record(event.cards?.[0]);
    const seat = departure.seat;
    if (event.private || event.source?.kind !== "spell" || event.source.label !== name ||
        event.id + 1 !== events[i+1].id || fact?.pub !== true || fact.c !== code ||
        departure.v !== 1 || departure.kind !== "depart" || departure.to !== destination ||
        typeof seat !== "string" || !/^[ABCD]$/.test(seat) || event.cards?.length !== 1 ||
        typeof card.id !== "string" || card.id !== departure.ref || seen.has(card.id) ||
        card.fd || typeof card.n !== "string" || !card.n || card.n === "?") return;
    seen.add(card.id);
    tally.set(seat, (tally.get(seat) ?? 0) + 1);
    moved.push({...event, destinationSeat:seat});
  }
  if (moved.length < 2) return;
  return {destination, moved:moved.reverse(), bySeat:[...tally].sort(([a],[b])=>a.localeCompare(b))} satisfies MassMove;
}

// Group only a complete, attributed public sequence. Keep the underlying
// events intact for filters, history, and readers without motion data.
export function impactRows(events: readonly ActivityEvent[], facts: readonly Record<string, JsonValue>[], players?: JsonValue): FeedRow[] {
  const rows = new Map(facts.map((row) => [row.id, row]));
  const result: FeedRow[] = [];
  for (let i = 0; i < events.length; i++) {
    const event = events[i];
    const fact = rows.get(event.id);
    const previous = result.at(-1);
    if (event.code === "replacement.apply" && !event.private && fact?.pub === true &&
        previous?.code === "counter.add" && !previous.private && previous.id === fact.counter_event &&
        previous.id + 1 === event.id && rows.get(previous.id)?.pub === true) continue;
    if (!event.private && fact?.departure_cues && fact.c === event.code) {
      const destinations = departureSet(fact, players);
      if (destinations.length >= 2) {
        const destination = destinations[0].to;
        const code = destination === "ex" ? "permanent.exile" : "permanent.destroyed";
        const tally = new Map<string, number>();
        const moved = destinations.map(({seat, card}) => {
          tally.set(seat, (tally.get(seat) ?? 0) + 1);
          return {...event, cards:[card], destinationSeat:seat};
        });
        // Only drop consecutive duplicates already accounted for by this
        // receipt. Keep intervening triggers, private rows and the full log.
        const included = new Set(destinations.map(item => item.ref));
        let last = event.id;
        while (result.length) {
          const prior = result.at(-1)!;
          const priorFact = rows.get(prior.id);
          const departure = record(priorFact?.motion);
          if (prior.private || prior.code !== code || prior.id + 1 !== last || priorFact?.pub !== true ||
              departure.v !== 1 || departure.kind !== "depart" || departure.to !== destination ||
              typeof departure.ref !== "string" || !included.delete(departure.ref)) break;
          result.pop();
          last = prior.id;
        }
        result.push({...event, move:{destination, moved, bySeat:[...tally].sort(([a],[b])=>a.localeCompare(b))}});
        const next = events[i+1];
        if (next?.code === "stack.resolve" && !next.private && next.id === event.id + 1 &&
            event.source?.kind === "spell" && event.source.label && next.actor === event.actor &&
            next.source?.label === event.source.label && next.source.kind === "spell" &&
            record(rows.get(next.id)?.motion).kind === "stack") i++;
        continue;
      }
    }
    const move = event.code === "stack.resolve" ? moveEndingAt(events, i, rows) : undefined;
    if (move) {
      result.splice(-move.moved.length);
      result.push({...event, move});
      continue;
    }
    const resolution = events[i + 1];
    const motion = record(rows.get(event.id)?.motion);
    const hits = list(motion.hits).map(record);
    if (
      event.private ||
      event.code !== "effect.damage.fixed_set" ||
      !event.source?.label ||
      event.source.kind !== "spell" ||
      resolution?.code !== "stack.resolve" ||
      resolution.private ||
      resolution.source?.label !== event.source.label ||
      resolution.actor !== event.actor ||
      resolution.id !== event.id + 1 ||
      motion.v !== 1 ||
      motion.kind !== "effect_damage" ||
      hits.length < 2 ||
      hits.length > 32
    ) {
      result.push(event);
      continue;
    }
    const damage = hits[0].amount;
    const refs = new Set(hits.map((hit) => record(hit.recipient).ref));
    if (
      typeof damage !== "number" ||
      !Number.isSafeInteger(damage) ||
      damage <= 0 ||
      refs.size !== hits.length ||
      hits.some(
        (hit) =>
          hit.amount !== damage ||
          record(hit.recipient).kind !== "card" ||
          typeof record(hit.recipient).ref !== "string",
      )
    ) {
      result.push(event);
      continue;
    }
    const destroyed: Departure[] = [];
    let last = resolution.id;
    for (let j = i + 2; j < events.length; j++) {
      const exit = events[j];
      const departure = record(rows.get(exit.id)?.motion);
      if (
        exit.code !== "permanent.destroyed" ||
        exit.private ||
        exit.id !== last + 1 ||
        departure.v !== 1 ||
        departure.kind !== "depart" ||
        !refs.has(departure.ref) ||
        departure.to !== "gy" ||
        typeof departure.seat !== "string" ||
        typeof record(exit.cards?.[0]).n !== "string" ||
        record(exit.cards?.[0]).n === "?" ||
        record(exit.cards?.[0]).id !== departure.ref
      )
        break;
      destroyed.push({ ...exit, destinationSeat: departure.seat });
      refs.delete(departure.ref);
      last = exit.id;
    }
    if (destroyed.length < 2) {
      result.push(event);
      continue;
    }
    // A separate state-based summary repeats the removed creatures. Only
    // fold it in when all named entries are already present in our group.
    const state = events[i + 2 + destroyed.length];
    const known = new Set(destroyed.map((row) => record(row.cards?.[0]).id));
    const duplicate =
      state?.code === "state.creatures_died" &&
      state.id === last + 1 &&
      !state.private &&
      state.cards?.length &&
      state.cards.every((card) => known.has(record(card).id));
    result.push({ ...event, impact: { damage, affected: hits.length, destroyed } });
    i += 1 + destroyed.length + (duplicate ? 1 : 0);
  }
  return result;
}
