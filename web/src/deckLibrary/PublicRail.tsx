import { useEffect, useRef, useState } from "react";
import { api, type PublicDeckSummary } from "../api";
import { savedDeckPath } from "../lobbyRoutes";
import { DeckFilters } from "./DeckFilters";
import { DeckTile } from "./DeckTile";
import { type Filters, blankFilters, emptyFilters } from "./types.ts";

export function PublicRail({ selected, refresh, showWorkspace }: { selected?: string; refresh: number; showWorkspace: () => void }) {
  const [filters, setFilters] = useState<Filters>(blankFilters);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [options, setOptions] = useState(emptyFilters);
  const [facetsFetched, setFacetsFetched] = useState(-1);
  const [decks, setDecks] = useState<PublicDeckSummary[]>();
  const [hasMore, setHasMore] = useState(false);
  const [problem, setProblem] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const { bracket, creator, commander, alphabetical, mostLiked } = filters;

  function applySearch() {
    setQuery(filters.query.trim());
    setPage(1);
  }

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const next = filters.query.trim();
      if (next !== query) {
        setQuery(next);
        setPage(1);
      }
    }, 220);
    return () => window.clearTimeout(timer);
  }, [filters.query, query]);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ query, page: String(page) });
    if (facetsFetched !== refresh) params.set("facets", "true");
    if (bracket) params.set("bracket", bracket);
    if (creator) params.set("creator", creator);
    if (commander) params.set("commander", commander);
    if (mostLiked) params.set("most_liked", "true");
    if (alphabetical) params.set("alphabetical", "true");
    setProblem("");
    void api.publicDecks(params, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.filters) {
        setOptions(result.filters);
        setFacetsFetched(refresh);
      }
      setDecks(result.decks);
      setHasMore(result.has_more);
      list.current?.scrollTo(0, 0);
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t load public decks.");
    });
    return () => controller.abort();
    // Facets are refreshed with the directory after a mutation, not after their own response.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, bracket, creator, commander, alphabetical, mostLiked, page, refresh]);

  return <aside className="deck-rail deck-discover-rail" aria-labelledby="deck-discover-heading">
    <header><h2 id="deck-discover-heading">Discover</h2><p>Public decks</p></header>
    <DeckFilters label="Discover decks" options={options} value={filters} onSearch={applySearch}
      onChange={(value) => {
        if (value.bracket !== bracket || value.creator !== creator || value.commander !== commander || value.alphabetical !== alphabetical || value.mostLiked !== mostLiked) setPage(1);
        setFilters(value);
      }} />
    <div ref={list} className="deck-rail-scroll">
      {problem && <p role="alert">{problem}</p>}
      {!problem && !decks && <p role="status">Loading public decks…</p>}
      {!problem && decks?.length === 0 && <p role="status">{(query || bracket || creator || commander) ? "No decks match your filters." : "No public decks yet."}</p>}
      {Boolean(decks?.length) && <ul className="deck-rail-list">
        {decks!.map((deck) => <li key={deck.id}><DeckTile deck={deck} path={savedDeckPath(deck.id)}
          selected={selected === deck.id} showWorkspace={showWorkspace} /></li>)}
      </ul>}
    </div>
    {(page > 1 || hasMore) && <div className="deck-rail-pagination">
      <button type="button" className="secondary-button" disabled={page === 1}
        onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page}</span>
      <button type="button" className="secondary-button" disabled={!hasMore}
        onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </aside>;
}
