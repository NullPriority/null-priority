import { record } from "../../choices.ts";
import { landContact, spellContact } from "./cardTravel.ts";
import { consecutiveMotion, recentPublicEvents, type BoardMotion } from "./planCues.ts";
import { bottomArrivalMs, planOutcomeCues, type OutcomeCue } from "./planOutcomeMotion.ts";
import { libraryArrivals } from "./planPermanentArrivals.ts";

export function pileTravelMs(count: number) {
  return 560 + 85 * Math.min(count - 1, 4);
}

export const shuffleDuration = 780;
export const riffleStart = 212;

// The shuffling actor can be different from the library owner. Neither a
// search nor a change to known_top establishes that a shuffle happened.
export function libraryShuffles(previous: BoardMotion, current: BoardMotion, outcomes?: readonly OutcomeCue[]) {
  const seats = new Set<string>();
  if (consecutiveMotion(previous, current)) {
    const before = record(previous.view.state.players), after = record(current.view.state.players);
    for (const event of recentPublicEvents(previous, current)) {
      const { v, kind, seat } = record(event.motion);
      if (event.c !== "library.shuffle" || v !== 1 || kind !== "shuffle" || typeof seat !== "string"
        || typeof event.a !== "string" || !Object.hasOwn(after, event.a)
        || !seat || !Object.hasOwn(before, seat) || !Object.hasOwn(after, seat)) continue;
      const player = record(after[seat]);
      if (player.in !== 0 && player.in !== false && typeof player.lib_n === "number"
        && Number.isSafeInteger(player.lib_n) && player.lib_n > 0) seats.add(seat);
    }
  }
  if (!seats.size) return [];
  const arrivals = libraryArrivals(previous, current);
  const moves = outcomes ?? planOutcomeCues(previous, current);
  // Repeated occurrences can represent a single physical permutation.
  return [...seats].map(seat => {
    let delay = 0;
    for (const move of moves) {
      if (move.kind === "transfer" || move.seat !== seat) continue;
      if (move.kind === "bottom") delay = Math.max(delay, bottomArrivalMs);
      if (move.kind === "tuck" || move.kind === "pile" && (move.to === "lib" || move.from === "lib")) {
        delay = Math.max(delay, pileTravelMs(move.count));
      }
    }
    for (const card of arrivals) {
      if (card.seat === seat) delay = Math.max(delay, card.land ? landContact : spellContact);
    }
    return { seat, delay };
  });
}
