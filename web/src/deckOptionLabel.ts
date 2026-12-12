import type { DeckTileData } from "./api";

export function savedDeckOptionLabel(deck: Pick<DeckTileData, "name" | "commanders">) {
  return deck.commanders?.length ? deck.name + " — " + deck.commanders.join(" / ") : deck.name;
}
