import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";

export type Observation = { id: string; count: number; known: number; open: boolean; seen: boolean; flip?: number };

// Only a contiguous projected prefix has positions. Do not close a gap by
// moving a later card forward, or derive the order from a submitted deck.
export function knownTopCards(projected: JsonValue | undefined) {
  const cards = list(projected).slice(0, 5);
  const gap = cards.findIndex(value => {
    const card = record(value);
    return typeof card.id !== "string" || !card.id || typeof card.n !== "string" || !card.n || card.n === "?" || card.fd;
  });
  return gap < 0 ? cards : cards.slice(0, gap);
}

export function observeTop(value: JsonValue, previous?: Observation, flip?: number): Observation | undefined {
  const player = record(value), count = player.lib_n;
  const cards = knownTopCards(player.known_top);
  const id = record(cards[0]).id;
  if (typeof id !== "string" || typeof count !== "number" || !Number.isSafeInteger(count) || count < cards.length) return;
  const open = player.public_top === true;
  const seen = open || (previous?.id === id && previous.count === count && previous.seen);
  const turning = previous?.id !== id || (open && !previous.open);
  return { id, count, known: cards.length, open, seen, flip: turning ? flip : undefined };
}
