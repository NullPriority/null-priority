import type { DeckDirectoryFilters, DeckTileData } from "../api";

export const emptyFilters: DeckDirectoryFilters = { brackets: [], creators: [] };
export type Filters = { commander?: string; alphabetical?: boolean; mostLiked?: boolean; query: string; bracket: string; creator: string };
export const blankFilters: Filters = { query: "", bracket: "", creator: "" };
export type LibrarySection = "Saved" | "Followed" | "Liked" | "Discover" | "Precons";

export function matchesDeck(deck: DeckTileData, filters: Filters) {
  return (!filters.bracket || String(deck.bracket) === filters.bracket)
    && (!filters.creator || deck.creator === filters.creator)
    && [deck.name, ...deck.commanders].some((name) => name.toLocaleLowerCase().includes(filters.query.trim().toLocaleLowerCase()));
}
