import { list, record } from "../../choices.ts";
import type { BoardMotion } from "./planCues.ts";
import { transferEndpoint, zoneShowsTransferCard } from "./planOutcomeMotion.ts";
import type { Destination, PublicCard } from "./resolutionPlan.ts";

export type OutcomeSource = {
  stack: string; seat: string; face: PublicCard; location: Destination;
  kind: "ability" | "spell";
  damage: PublicCard[]; departures: PublicCard[];
};

// A server receipt links exact public events to one resolution. Several
// objects can share a name and several triggers can hit the same recipient.
export function resolutionCredits(previous: BoardMotion, current: BoardMotion, rows: PublicCard[]) {
  const stack = new Map(list(previous.view.state.stack).map(record).map(item => [item.id, item]));
  const live = new Set(list(current.view.state.stack).map(item => record(item).id));
  const events = new Map(rows.map(row => [row.id, row]));
  const endings = rows.filter(row => row.c === "stack.resolve" && record(row.motion).kind === "stack");
  const seen = new Set<unknown>(), ambiguous = new Set<unknown>();
  const claims = new Map<unknown, number>();
  for (const row of endings) {
    const cue = record(row.motion);
    if (seen.has(cue.ref)) ambiguous.add(cue.ref);
    seen.add(cue.ref);
    for (const id of [...list(cue.damage_events), ...list(cue.departure_events)]) {
      claims.set(id, (claims.get(id) ?? 0) + 1);
    }
  }

  const groups: OutcomeSource[] = [];
  for (const row of endings) {
    const cue = record(row.motion), source = record(cue.source);
    const ref = source.ref, kind = source.kind, seat = row.a;
    if (cue.v !== 1 || cue.did_not_resolve || (kind !== "ability" && kind !== "spell") ||
        typeof seat !== "string" || !Object.hasOwn(record(current.view.state.players), seat) ||
        typeof cue.ref !== "string" || !/^S[0-9]{1,23}$/.test(cue.ref) || live.has(cue.ref) || ambiguous.has(cue.ref) ||
        typeof ref !== "string" || !ref) continue;
    const location = transferEndpoint(source);
    if (!location || !zoneShowsTransferCard(current.view.state.players, location, ref)) continue;
    const player = record(record(current.view.state.players)[location.seat]);
    const face = list(player[location.zone]).map(record).find(card => card.id === ref);
    if (!face || face.fd || face.phased_out || !face.n || face.n === "?") continue;
    const prior = stack.get(cue.ref);
    if (prior && (prior.ctl !== seat || prior.fd || prior.phased_out)) continue;
    if (kind === "spell") {
      // A permanent enters through the existing stack-to-board animation.
      if (location.zone === "bf" || zoneShowsTransferCard(previous.view.state.players, location, ref)) continue;
      if (prior && (prior.kind !== "spell" || prior.n !== face.n || prior.cid && prior.cid !== face.cid ||
          Number(prior.face ?? 0) !== Number(face.face ?? 0))) continue;
    } else if (prior) {
      const origin = record(record(prior.trace).source).ref;
      if (!["activated_ability", "triggered_ability"].includes(String(prior.kind)) ||
          (origin !== undefined && origin !== ref)) continue;
    }
    const linked = (ids: ReturnType<typeof list>) => ids.flatMap(id => {
      const event = events.get(id);
      if (claims.get(id) !== 1 || !event || typeof id !== "number" || typeof row.id !== "number" || id >= row.id) return [];
      return [event];
    });
    const damage = list(cue.damage_events), departures = list(cue.departure_events);
    if (damage.length + departures.length > 128 || !(damage.length + departures.length)) continue;
    const hits = linked(damage), moves = linked(departures);
    if (hits.length !== damage.length || moves.length !== departures.length ||
        hits.some(event => (event.c !== "effect.damage" && event.c !== "effect.damage.fixed_set") ||
          record(event.motion).kind !== "effect_damage" || record(event.motion).v !== 1) ||
        moves.some(event => !event.departure_cues && record(event.motion).kind !== "depart")) continue;
    groups.push({ stack: cue.ref, seat, face, location: { ...location, ref }, kind, damage: hits, departures: moves });
  }
  return groups;
}
