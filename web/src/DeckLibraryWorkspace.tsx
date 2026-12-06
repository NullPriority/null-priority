import { lazy, Suspense, type FormEvent, type RefObject, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, api, type DeckBracket, type DeckDirectoryFilters, type DeckTileData, type FollowedDeck, type Guest,
  type PublicDeckSummary, type Room, type SavedDeck, type SavedDeckWorkspace,
} from "./api";
import { cardImageUrl } from "./CardSurface";
import { queueArtwork } from "./cardArtworkPreload";
import type { DeckArtworkRows } from "./deckArtworkWorkspace";
import { PublicDeckDetail } from "./DeckDiscovery";
import { bracketLabel, deckFormatLabel, DeckWorkspace } from "./DeckWorkspace";
import { artworkPath, savedDeckPath, type DeckRoute, type LobbyNavigationGuard } from "./lobbyRoutes";
import type { SavedDeckSelection } from "./PlayLibrary";
import "./deck-library-workspace.css";

const emptyFilters: DeckDirectoryFilters = { brackets: [], creators: [] };
type Filters = { query: string; bracket: string; creator: string };
const blankFilters: Filters = { query: "", bracket: "", creator: "" };
type Pane = "discover" | "workspace" | "library";
const DeckArtwork = lazy(() => import("./DeckArtwork").then(({ DeckArtwork }) => ({ default: DeckArtwork })));

function narrowPane(route: DeckRoute): Pane {
  if (route.kind === "discover-decks") return "discover";
  if (route.kind === "owned-decks") return "library";
  return "workspace";
}

function DeckTile({ deck, path, selected, prepare, showWorkspace }: {
  deck: DeckTileData & { publication_kind?: PublicDeckSummary["publication_kind"] };
  path: string;
  selected: boolean;
  prepare?: () => void;
  showWorkspace: () => void;
}) {
  function warm() {
    queueArtwork((deck.commander_art ?? []).map(({ cid, name }) => cardImageUrl({ n: name, cid }, "art_crop")), "intent");
    prepare?.();
  }
  return <a className="deck-rail-tile" href={path} aria-current={selected ? "page" : undefined}
    onFocus={warm} onPointerEnter={warm} onClick={showWorkspace}>
    <div className="deck-rail-art" aria-hidden="true">
      {deck.commander_art?.map(({ cid, name }) => <img key={cid} alt="" loading="lazy"
        src={cardImageUrl({ n: name, cid }, "art_crop")} onError={(event) => { event.currentTarget.hidden = true; }} />)}
    </div>
    <div className="deck-rail-tile-copy">
      <span className="deck-rail-bracket">{deckFormatLabel(deck.format)}{deck.bracket && (!deck.format || deck.format === "commander")
        ? " · " + bracketLabel(deck.bracket) : ""}</span>
      <strong>{deck.name}</strong>
      {deck.commanders.length > 0 && <span className="deck-rail-commander">{deck.commanders.join(" · ")}</span>}
      {deck.creator && <span className="deck-rail-creator">{deck.creator}</span>}
      {deck.publication_kind && <span className="deck-rail-publication">
        {deck.publication_kind === "curated" ? "Curated list" : "Challenge list"}
      </span>}
    </div>
  </a>;
}

function DeckFilters({ label, options, value, onChange, onSearch }: {
  label: string;
  options: DeckDirectoryFilters;
  value: Filters;
  onChange: (value: Filters) => void;
  onSearch?: () => void;
}) {
  function search(event: FormEvent) {
    event.preventDefault();
    onSearch?.();
  }

  return <form className="deck-rail-filters" onSubmit={search} role="search" aria-label={label}>
    <label className="deck-rail-search">Name or commander
      <input type="search" maxLength={200} value={value.query} placeholder="Search decks"
        onChange={(event) => onChange({ ...value, query: event.target.value })} />
    </label>
    <label>Bracket
      <select value={value.bracket} onChange={(event) => onChange({ ...value, bracket: event.target.value })}>
        <option value="">All brackets</option>
        {options.brackets.map((bracket) => <option key={bracket} value={bracket}>Bracket {bracket}</option>)}
      </select>
    </label>
    {options.creators.length > 0 && <label>Creator
      <select value={value.creator} onChange={(event) => onChange({ ...value, creator: event.target.value })}>
        <option value="">All creators</option>
        {options.creators.map((creator) => <option key={creator}>{creator}</option>)}
      </select>
    </label>}
  </form>;
}

function PublicRail({ selected, refresh, showWorkspace }: { selected?: string; refresh: number; showWorkspace: () => void }) {
  const [filters, setFilters] = useState<Filters>(blankFilters);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [options, setOptions] = useState(emptyFilters);
  const [facetsFetched, setFacetsFetched] = useState(-1);
  const [decks, setDecks] = useState<PublicDeckSummary[]>();
  const [hasMore, setHasMore] = useState(false);
  const [problem, setProblem] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const { bracket, creator } = filters;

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
  }, [query, bracket, creator, page, refresh]);

  return <aside className="deck-rail deck-discover-rail" aria-labelledby="deck-discover-heading">
    <header><h2 id="deck-discover-heading">Discover</h2><p>Public decks</p></header>
    <DeckFilters label="Discover decks" options={options} value={filters} onSearch={applySearch}
      onChange={(value) => {
        if (value.bracket !== bracket || value.creator !== creator) setPage(1);
        setFilters(value);
      }} />
    <div ref={list} className="deck-rail-scroll">
      {problem && <p role="alert">{problem}</p>}
      {!problem && !decks && <p role="status">Loading public decks…</p>}
      {!problem && decks?.length === 0 && <p role="status">{(query || bracket || creator) ? "No decks match your filters." : "No public decks yet."}</p>}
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

function matchesDeck(deck: DeckTileData, filters: Filters) {
  return (!filters.bracket || String(deck.bracket) === filters.bracket)
    && (!filters.creator || deck.creator === filters.creator)
    && [deck.name, ...deck.commanders].some((name) => name.toLocaleLowerCase().includes(filters.query.trim().toLocaleLowerCase()));
}

function LibraryRail({ decks, followed, deckProblem, followedProblem, selected, heading, preload, showWorkspace, showFollowedDecks, unfollow }: {
  decks?: SavedDeck[]; followed?: FollowedDeck[]; deckProblem: string; followedProblem: string;
  selected?: string; heading: RefObject<HTMLHeadingElement | null>; preload: (id: string) => void; showWorkspace: () => void;
  showFollowedDecks: () => void;
  unfollow: (id: string) => Promise<void>;
}) {
  const [showFollowed, setShowFollowed] = useState(false);
  const [filters, setFilters] = useState(blankFilters);
  const [removing, setRemoving] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const candidates = showFollowed
    ? (followed ?? []).flatMap((row) => row.deck ? [row.deck] : [])
    : (decks ?? []);
  const options = {
    brackets: [...new Set(candidates.flatMap((deck) => deck.bracket ? [deck.bracket] : []))].sort(),
    creators: showFollowed ? [...new Set(candidates.flatMap((deck) => deck.creator ? [deck.creator] : []))].sort() : [],
  };
  const currentFilters = {
    ...filters,
    creator: options.creators.includes(filters.creator) ? filters.creator : "",
    bracket: options.brackets.some((bracket) => String(bracket) === filters.bracket) ? filters.bracket : "",
  };
  const rows = candidates.filter((deck) => matchesDeck(deck, currentFilters));
  const unavailable = showFollowed && !Object.values(currentFilters).some(Boolean)
    ? followed?.filter((entry) => !entry.deck) : undefined;
  const loadProblem = showFollowed ? followedProblem : deckProblem;
  const loaded = showFollowed ? Boolean(followed) : Boolean(decks);

  async function removeFollow(id: string) {
    setRemoving(id);
    setProblem("");
    setNotice("");
    try {
      await unfollow(id);
      setNotice("Deck unfollowed.");
    } catch {
      setProblem("Couldn’t unfollow the deck.");
    } finally {
      setRemoving("");
    }
  }

  return <aside className="deck-rail deck-library-rail" aria-labelledby="deck-library-heading">
    <header><h2 ref={heading} id="deck-library-heading" tabIndex={-1}>Your decks</h2><a href="#/decks/new" onClick={showWorkspace}>New deck</a></header>
    <div className="deck-rail-library-tabs" role="group" aria-label="Your deck lists">
      {[false, true].map((value) => <button key={String(value)} className="secondary-button" type="button"
        aria-pressed={showFollowed === value} onClick={() => {
          if (showFollowed !== value) {
            setFilters(blankFilters);
            setNotice("");
            setShowFollowed(value);
            if (value) showFollowedDecks();
          }
        }}>{value ? "Followed" : "Saved"}</button>)}
    </div>
    <DeckFilters label={showFollowed ? "Followed decks" : "Saved decks"} options={options} value={currentFilters} onChange={setFilters} />
    <div className="deck-rail-scroll">
      {loadProblem && <p role="alert">{loadProblem}</p>}
      {problem && <p role="alert">{problem}</p>}
      {notice && <p role="status">{notice}</p>}
      {!loaded && !loadProblem && <p role="status">Loading your decks…</p>}
      {loaded && !rows.length && !unavailable?.length && <p role="status">
        {candidates.length ? "No decks match your filters." : showFollowed ? "You aren’t following any decks yet." : "No saved decks yet."}
      </p>}
      <ul className="deck-rail-list" aria-label={showFollowed ? "Followed decks" : "Saved decks"}>
        {rows.map((deck) => <li key={deck.id}>
          <DeckTile deck={showFollowed ? deck : { ...deck, creator: undefined }} path={savedDeckPath(deck.id)}
            selected={selected === deck.id} showWorkspace={showWorkspace} prepare={showFollowed ? undefined : () => preload(deck.id)} />
        </li>)}
        {unavailable?.map((entry) => <li key={entry.id} className="deck-rail-unavailable">
          <span>This followed deck is no longer public.</span>
          <button type="button" className="secondary-button" disabled={Boolean(removing)} onClick={() => void removeFollow(entry.id)}>Unfollow</button>
        </li>)}
      </ul>
    </div>
  </aside>;
}

type WorkspaceCache = Map<string, SavedDeckWorkspace | Promise<SavedDeckWorkspace>>;

export function DeckLibraryWorkspace({ guest, route, tableSize, navigate, navigationGuard, onRoom }: {
  guest: Guest; route: DeckRoute; tableSize: 2 | 4;
  navigate: (fragment: string, replace?: boolean) => void;
  navigationGuard: RefObject<LobbyNavigationGuard | null>;
  onRoom: (room: Room, inviteCode?: string, selection?: SavedDeckSelection) => void;
}) {
  const [decks, setDecks] = useState<SavedDeck[]>();
  const [followed, setFollowed] = useState<FollowedDeck[]>();
  const [deckProblem, setDeckProblem] = useState("");
  const [followedProblem, setFollowedProblem] = useState("");
  const [status, setStatus] = useState("");
  const [savedStatus, setSavedStatus] = useState<{ id: string; message: string }>();
  const [refresh, setRefresh] = useState(0);
  const [followRefresh, setFollowRefresh] = useState(0);
  const [focused, setFocused] = useState(false);
  const [paneChoice, setPaneChoice] = useState<{ route: DeckRoute; pane: Pane }>();
  const [loaded, setLoaded] = useState<{ id: string; error?: string; deck?: SavedDeckWorkspace; publicOnly?: boolean }>();
  const [artworkRows, setArtworkRows] = useState<DeckArtworkRows>();
  const libraryTitle = useRef<HTMLHeadingElement>(null);
  const focusLibrary = useRef(false);
  const lastArtworkRow = useRef<{ deckId: string; oracle: string } | undefined>(undefined);
  const cache = useRef<WorkspaceCache>(new Map());
  const activeOwned = route.kind === "deck" || route.kind === "deck-artwork" ? route.deckId : undefined;
  const activePublic = loaded?.id === activeOwned && loaded?.publicOnly ? activeOwned : undefined;
  const openingLibrary = route.kind === "owned-decks";
  const pane = focused ? "workspace" : paneChoice?.route === route ? paneChoice.pane : narrowPane(route);
  const showWorkspace = () => setPaneChoice({ route, pane: "workspace" });

  const loadWorkspace = useCallback((id: string): Promise<SavedDeckWorkspace> => {
    const hit = cache.current.get(id);
    if (hit) return Promise.resolve(hit);
    const request = api.savedDeckWorkspace(id).then((result) => {
      if (cache.current.get(id) === request) cache.current.set(id, result);
      return result;
    }).catch((error) => {
      if (cache.current.get(id) === request) cache.current.delete(id);
      throw error;
    });
    cache.current.set(id, request);
    return request;
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void api.savedDecks(controller.signal).then(({ decks: stored }) => {
      if (controller.signal.aborted) return;
      setDecks(stored);
      for (const deck of stored.slice(0, 4)) void loadWorkspace(deck.id).catch(() => {});
    }).catch(() => {
      if (!controller.signal.aborted) setDeckProblem("Couldn’t load saved decks.");
    });
    return () => controller.abort();
  }, [loadWorkspace]);

  useEffect(() => {
    const controller = new AbortController();
    void api.followedDecks(controller.signal).then(({ decks: entries }) => {
      if (!controller.signal.aborted) {
        setFollowed(entries);
        setFollowedProblem("");
      }
    }).catch(() => {
      if (!controller.signal.aborted) setFollowedProblem("Couldn’t load followed decks.");
    });
    return () => controller.abort();
  }, [followRefresh, openingLibrary]);

  useEffect(() => {
    if (route.kind === "deck-artwork") {
      lastArtworkRow.current = route.oracle ? { deckId: route.deckId, oracle: route.oracle } : undefined;
    }
    if (route.kind === "owned-decks" && focusLibrary.current) {
      focusLibrary.current = false;
      libraryTitle.current?.focus();
    }
  }, [route]);

  useEffect(() => {
    if (!activeOwned || !window.location.hash.startsWith("#/decks/owned/")) return;
    navigate(route.kind === "deck-artwork" ? artworkPath(activeOwned, route.oracle) : savedDeckPath(activeOwned), true);
  }, [activeOwned, navigate, route]);

  useEffect(() => {
    if (!activeOwned) return;
    let current = true;
    void loadWorkspace(activeOwned).then((deck) => {
      if (current) setLoaded({ id: activeOwned, deck });
    }).catch((error) => {
      if (!current) return;
      // Only the owner endpoint grants editing. A missing owner workspace may still have a public view.
      if (error instanceof ApiError && error.status === 404) {
        setLoaded({ id: activeOwned, publicOnly: true });
      } else {
        setLoaded({ id: activeOwned, error: error instanceof Error ? error.message : "Couldn’t open this deck." });
      }
    });
    return () => { current = false; };
  }, [activeOwned, loadWorkspace]);

  const hit = activeOwned ? cache.current.get(activeOwned) : undefined;
  const selected = hit && !(hit instanceof Promise) ? hit : loaded?.id === activeOwned ? loaded?.deck : undefined;
  const selectedProblem = loaded?.id === activeOwned ? loaded?.error : undefined;
  const activeFollow = followed?.find((entry) => entry.deck?.id === activePublic || entry.id === activePublic);

  function addSaved(deck: SavedDeck, previous?: SavedDeck | null) {
    setDecks((current) => [deck, ...(current ?? []).filter((row) => row.id !== deck.id && row.id !== previous?.id)]);
  }

  function onSaved(result: SavedDeckWorkspace, previous: SavedDeck | null, message: string) {
    const deck = result.summary;
    if (previous) {
      cache.current.delete(previous.id);
      setLoaded((current) => current?.id === previous.id ? undefined : current);
    }
    cache.current.set(deck.id, result);
    addSaved(deck, previous);
    setSavedStatus({ id: deck.id, message });
    setRefresh((value) => value + 1);
  }

  function onPrimerSaved(id: string, primer: NonNullable<SavedDeckWorkspace["primer"]>) {
    const existing = cache.current.get(id);
    if (existing && !(existing instanceof Promise)) cache.current.set(id, { ...existing, primer });
  }

  async function remove(deck: SavedDeck) {
    await api.deleteSavedDeck(deck.id);
    cache.current.clear();
    setDecks((rows) => rows?.filter((row) => row.id !== deck.id));
    setStatus("Removed " + deck.name + " from Saved decks.");
    setRefresh((value) => value + 1);
    focusLibrary.current = true;
    navigate("#/decks/owned", true);
    try {
      const { decks: next } = await api.savedDecks();
      setDecks(next);
    } catch {
      setDeckProblem("The deck was removed. Saved decks couldn’t be refreshed.");
    }
  }

  async function openTable(deck: SavedDeckSelection) {
    const result = await api.createRoom(tableSize);
    onRoom(result.room, result.invite_code, deck);
  }

  const isArtwork = route.kind === "deck-artwork";
  return <div className="deck-library-workspace" data-pane={pane} data-focus={focused}>
    <nav className="deck-workspace-mobile-navigation" aria-label="Deck workspace panels">
      {(["discover", "workspace", "library"] as const).map((value) =>
        <button key={value} type="button" className="secondary-button" aria-pressed={pane === value}
          onClick={() => setPaneChoice({ route, pane: value })}>{value === "discover" ? "Discover" : value === "library" ? "Your decks" : "Workspace"}</button>
      )}
    </nav>
    <PublicRail selected={activeOwned} refresh={refresh} showWorkspace={showWorkspace} />
    <div className="deck-workspace-main">
      {(focused || !isArtwork) && <div className="deck-focus-control">
        <button type="button" className="secondary-button" aria-pressed={focused}
          onClick={() => setFocused(!focused)}>{focused ? "Exit focus" : "Focus mode"}</button>
      </div>}
      {status && route.kind === "owned-decks" && <p role="status" className="deck-workspace-status">{status}</p>}
      {activePublic ? <PublicDeckDetail key={activePublic} deckId={activePublic} followedId={activeFollow?.id}
        onCopy={(deck) => {
          addSaved(deck);
          navigate(savedDeckPath(deck.id));
        }} onFollow={() => setFollowRefresh((value) => value + 1)}
        onPlay={async (entry) => {
          if (entry.deck) await openTable({ id: entry.id, name: entry.deck.name, followed: true });
        }} />
        : activeOwned && !selected ? <section className="panel deck-workspace-pending" aria-label="Deck workspace">
          <h2>{decks?.find((deck) => deck.id === activeOwned)?.name ?? "Deck workspace"}</h2>
          {selectedProblem ? <p role="alert">{selectedProblem}</p> : <p role="status">Opening saved deck…</p>}
          {selectedProblem && <a href="#/decks/owned">Your decks</a>}
        </section>
        : isArtwork && selected && !selected.summary.archived
          ? <section className="panel deck-artwork-page" aria-label="Saved deck artwork">
            <a className="deck-discovery-back" href={savedDeckPath(selected.summary.id)}>
              Back to {selected.summary.name}
            </a>
            <Suspense fallback={<p role="status">Opening alternate artwork…</p>}>
              <DeckArtwork key={route.deckId + (route.oracle ?? "")} deckId={route.deckId}
                savedPublic={Boolean(selected.summary.public)} focusedOracle={route.oracle}
                onRows={setArtworkRows} onBackToRow={() => navigate(savedDeckPath(route.deckId))} />
            </Suspense>
          </section>
          : <DeckWorkspace key={activeOwned ?? "new"} initial={selected} guestId={guest.guest_id} navigate={navigate} focused={focused}
            initialStatus={savedStatus?.id === activeOwned ? savedStatus?.message : undefined}
            restoreArtworkOracle={lastArtworkRow.current?.deckId === activeOwned ? lastArtworkRow.current?.oracle : undefined}
            navigationGuard={navigationGuard} initialArtwork={artworkRows?.deckId === activeOwned ? artworkRows : undefined}
            onRemove={remove} onSaved={onSaved} onPrimerSaved={onPrimerSaved}
            onSubmit={(deck) => openTable({ id: deck.id, name: deck.name, submit: true })}
            onPlay={(deck) => openTable({ id: deck.id, name: deck.name })} />}
    </div>
    <LibraryRail decks={decks} followed={followed} deckProblem={deckProblem} followedProblem={followedProblem}
      selected={activeOwned ?? activePublic} heading={libraryTitle} showWorkspace={showWorkspace}
      showFollowedDecks={() => setFollowRefresh((value) => value + 1)}
      preload={(id) => { void loadWorkspace(id).catch(() => {}); }}
      unfollow={async (id) => {
        await api.setPublicDeckFollow(id, false);
        setFollowed((rows) => rows?.filter((entry) => entry.id !== id));
      }} />
  </div>;
}
