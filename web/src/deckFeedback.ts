import type { DeckPreflight } from "./api";

// The server caps detailed reasons at 40 cards but sends every problem name.
export function rulesCards(check?: DeckPreflight | null, displayed: string[] = []) {
  const skip = new Set([...displayed, ...(check?.data_integrity_blockers ?? []).map(issue => issue.card)]);
  const reasons = new Map(check?.affected_cards?.map(card => [card.name, card.reasons]));
  const names = new Set([...reasons.keys(), ...(check?.problem_card_names ?? [])]);
  return [...names].filter(name => !skip.has(name)).map(name => ({ name, reasons: reasons.get(name) ?? [] }));
}

export const rulesAction = "The game can’t handle all of these cards’ abilities yet. Replace the listed cards, then check the deck again.";
