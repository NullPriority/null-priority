import type { DeckDirectoryFilters, DeckTileData } from "../api";
import type { DeckRoute } from "../lobbyRoutes";

export const emptyFilters: DeckDirectoryFilters = { brackets: [], creators: [] };
export type Filters = { commander?: string; alphabetical?: boolean; mostLiked?: boolean; query: string; bracket: string; creator: string };
export const blankFilters: Filters = { query: "", bracket: "", creator: "" };
export type LibrarySection = "Saved" | "Followed" | "Liked" | "Discover" | "Precons";
export type Pane = "discover" | "workspace" | "library";

export function narrowPane(route: DeckRoute): Pane {
  if (route.kind === "discover-decks") return "discover";
  if (route.kind === "owned-decks") return "library";
  return "workspace";
}

export function matchesDeck(deck: DeckTileData, filters: Filters) {
  return (!filters.bracket || String(deck.bracket) === filters.bracket)
    && (!filters.creator || deck.creator === filters.creator)
    && [deck.name, ...deck.commanders].some((name) => name.toLocaleLowerCase().includes(filters.query.trim().toLocaleLowerCase()));
}
