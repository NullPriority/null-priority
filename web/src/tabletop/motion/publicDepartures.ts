import type { JsonValue } from "../../generated/protocol";
import { list, record } from "../../choices.ts";

export type DepartureItem = {ref:string; seat:string; to:"gy"|"ex"; card:Record<string,JsonValue>};

// The receipt carries only public references and their actual destinations.
// Recheck the current exposed pile on every presentation, never cache a face.
export function departureSet(event: Record<string, JsonValue>, players: JsonValue | undefined): DepartureItem[] {
  const group = record(event.departure_cues);
  if (event.pub !== true || group.v !== 1) return [];
  const zone = event.c === "effect.permanent.destroy_set" ? "gy"
    : event.c === "effect.public_zone_move_set" ? "ex" : undefined;
  const items = list(group.cards);
  if (!zone || !items.length || items.length > 128) return [];
  const exposed = new Map<string, DepartureItem>();
  const stillPresent = new Set<string>();
  for (const [seat, value] of Object.entries(record(players))) {
    const player = record(value);
    if (player.in === false || player.in === 0) continue;
    for (const card of list(player.bf).map(record)) {
      if (typeof card.id === "string") stillPresent.add(card.id);
    }
    for (const card of list(player[zone]).map(record)) {
      const ref = card.id;
      if (typeof ref !== "string" || card.fd || card.phased_out || typeof card.n !== "string" || !card.n || card.n === "?") continue;
      if (exposed.has(ref)) return [];
      exposed.set(ref, {ref, seat, card, to:zone});
    }
  }
  const seen = new Set<string>();
  const moves: DepartureItem[] = [];
  for (const item of items.map(record)) {
    const {ref, seat, to} = item;
    if (typeof ref !== "string" || !ref || seen.has(ref) || stillPresent.has(ref) ||
        typeof seat !== "string" || !/^[ABCD]$/.test(seat) || to !== zone) return [];
    const match = exposed.get(ref);
    if (!match || match.seat !== seat) return [];
    seen.add(ref);
    moves.push(match);
  }
  return moves;
}
