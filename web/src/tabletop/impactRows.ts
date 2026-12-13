import type { JsonValue } from "../generated/protocol";
import type { ActivityEvent } from "../activityPresentation";
import { list, record } from "../choices.ts";

type Departure = ActivityEvent & { destinationSeat: string };

export type ImpactSummary = {
  damage: number;
  affected: number;
  destroyed: Departure[];
};
export type FeedRow = ActivityEvent & { impact?: ImpactSummary };

// Group only a complete, attributed public sequence. Keep the underlying
// events intact for filters, history, and readers without motion data.
export function impactRows(events: readonly ActivityEvent[], facts: readonly Record<string, JsonValue>[]): FeedRow[] {
  const rows = new Map(facts.map((row) => [row.id, row]));
  const result: FeedRow[] = [];
  for (let i = 0; i < events.length; i++) {
    const event = events[i];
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
