import { lazy, Suspense, type FormEvent, type ReactNode, type RefObject, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, api, type DeckBracket, type DeckDirectoryFilters, type DeckTileData, type FollowedDeck, type Guest,
  type PublicDeckSummary, type Room, type SavedDeck, type SavedDeckWorkspace,
} from "./api";
import { cardImageUrl } from "./CardSurface";
import { queueArtwork } from "./cardArtworkPreload";
import { ArtworkSession, useArtworkSession } from "./ArtworkSession";
import type { DeckArtworkRows } from "./deckArtworkWorkspace";
import { PublicDeckDetail } from "./DeckDiscovery";
import { PreconBrowser, PreconDetail } from "./PreconLibrary";
import { bracketLabel, deckFormatLabel, DeckWorkspace } from "./DeckWorkspace";
import { ARTWORK_GALLERY_PATH, artworkPath, preconsPath, savedDeckPath, shareDeckPath, type DeckRoute, type LobbyNavigationGuard } from "./lobbyRoutes";
import type { SavedDeckSelection } from "./PlayLibrary";
import "./deck-library-workspace.css";
import "./deck-flow.css";
import { CommanderBracketGuide } from "./CommanderBracketGuide";
import { assessBracket } from "./commanderBracket";

const emptyFilters: DeckDirectoryFilters = { brackets: [], creators: [] };
type Filters = { commander?: string; alphabetical?: boolean; mostLiked?: boolean; query: string; bracket: string; creator: string };
const blankFilters: Filters = { query: "", bracket: "", creator: "" };
type LibrarySection = "Saved" | "Followed" | "Liked" | "Discover" | "Precons";
type Pane = "discover" | "workspace" | "library";
const DeckArtwork = lazy(() => import("./DeckArtwork").then(({ DeckArtwork }) => ({ default: DeckArtwork })));

function narrowPane(route: DeckRoute): Pane {
  if (route.kind === "discover-decks") return "discover";
  if (route.kind === "owned-decks") return "library";
  return "workspace";
}

function DeckTile({ deck, path, selected, prepare, showWorkspace, saved }: {
  saved?: SavedDeck;
  deck: DeckTileData & { like_count?: number; publication_kind?: PublicDeckSummary["publication_kind"] };
  path: string;
  selected: boolean;
  prepare?: () => void;
  showWorkspace: () => void;
}) {
  const check = saved?.game_changers?.length && (!deck.format || deck.format === "commander")
    ? assessBracket(saved.game_changers.map(card => ({ ...card, board: "mainboard" }))) : undefined;
  const warn = check && (!deck.bracket || deck.bracket < check.minimum);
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
    {saved && <div className="deck-tile-meta">
      <span>{saved.public ? "Public" : "Private"}</span>
      {saved.draft && <span>Rev. {saved.draft.revision}</span>}
    </div>}
    <div className="deck-rail-tile-copy">
      <span className="deck-rail-bracket">{deckFormatLabel(deck.format)}{deck.bracket && (!deck.format || deck.format === "commander")
        ? " · " + bracketLabel(deck.bracket) : ""}</span>
      {warn && <span className="saved-bracket-flag">
        {deck.bracket ? "Review" : "Consider"} {check.minimum}{check.minimum < 5 ? "+" : ""} · {check.fastCount && (check.total <= 3 || check.fastCount > 3)
          ? check.fastCount + " fast mana" : check.total + " Game Changer" + (check.total === 1 ? "" : "s")}
      </span>}
      <strong>{deck.name}</strong>
      {!saved && deck.like_count !== undefined && <span className="deck-like-count">
        ♥ {deck.like_count} {deck.like_count === 1 ? "like" : "likes"}
      </span>}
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
    {onSearch && Boolean(options.commanders?.length || value.commander) && <label>Commander
      <select value={value.commander ?? ""} onChange={event => onChange({...value, commander:event.target.value})}>
        <option value="">All commanders</option>
        {options.commanders?.map(name => <option key={name}>{name}</option>)}
      </select>
    </label>}
    <div className="bracket-field"><label>Bracket
      <select value={value.bracket} onChange={(event) => onChange({ ...value, bracket: event.target.value })}>
        <option value="">All brackets</option>
        {options.brackets.map((bracket) => <option key={bracket} value={bracket}>Bracket {bracket}</option>)}
      </select>
    </label><CommanderBracketGuide selected={Number(value.bracket)} /></div>
    {options.creators.length > 0 && <label>Creator
      <select value={value.creator} onChange={(event) => onChange({ ...value, creator: event.target.value })}>
        <option value="">All creators</option>
        {options.creators.map((creator) => <option key={creator}>{creator}</option>)}
      </select>
    </label>}
    {onSearch && <label>Sort by
      <select value={value.mostLiked ? "likes" : value.alphabetical ? "az" : "recent"} onChange={event =>
        onChange({...value, alphabetical:event.target.value === "az", mostLiked:event.target.value === "likes"})}>
        <option value="recent">Newest first</option><option value="likes">Most liked</option><option value="az">Deck name A–Z</option>
      </select>
    </label>}
    {(value.query || value.commander || value.creator || value.bracket || value.alphabetical || value.mostLiked) &&
      <button type="button" className="link-button" onClick={()=>onChange(blankFilters)}>Clear filters</button>}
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

function matchesDeck(deck: DeckTileData, filters: Filters) {
  return (!filters.bracket || String(deck.bracket) === filters.bracket)
    && (!filters.creator || deck.creator === filters.creator)
    && [deck.name, ...deck.commanders].some((name) => name.toLocaleLowerCase().includes(filters.query.trim().toLocaleLowerCase()));
}

function LibraryRail({ discover, browsing, section, onSection, decks, followed, liked, likedProblem, deckProblem, followedProblem, selected, heading, preload, showWorkspace, showFollowedDecks, unfollow }: {
  browsing?: boolean; discover?: ReactNode;
  section: LibrarySection;
  onSection: (value: LibrarySection) => void;
  decks?: SavedDeck[]; followed?: FollowedDeck[]; liked?: FollowedDeck[]; likedProblem: string; deckProblem: string; followedProblem: string;
  selected?: string; heading: RefObject<HTMLHeadingElement | null>; preload: (id: string) => void; showWorkspace: () => void;
  showFollowedDecks: () => void;
  unfollow: (id: string) => Promise<void>;
}) {
  const showLiked = section === "Liked";
  const shared = showLiked ? liked : followed;
  const lists = { Saved: decks, Followed: followed, Liked: liked };
  const showShared = showLiked || section === "Followed";
  const [limit, setLimit] = useState(36);
  const [filters, setFilters] = useState(blankFilters);
  const [removing, setRemoving] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const candidates = showShared
    ? (shared ?? []).flatMap((row) => row.deck ? [row.deck] : [])
    : (decks ?? []);
  const options = {
    brackets: [...new Set(candidates.flatMap((deck) => deck.bracket ? [deck.bracket] : []))].sort(),
    creators: showShared ? [...new Set(candidates.flatMap((deck) => deck.creator ? [deck.creator] : []))].sort() : [],
  };
  const currentFilters = {
    ...filters,
    creator: options.creators.includes(filters.creator) ? filters.creator : "",
    bracket: options.brackets.some((bracket) => String(bracket) === filters.bracket) ? filters.bracket : "",
  };
  const rows = candidates.filter((deck) => matchesDeck(deck, currentFilters));
  const unavailable = showShared && !Object.values(currentFilters).some(Boolean)
    ? shared?.filter((entry) => !entry.deck) : undefined;
  const loadProblem = showLiked ? likedProblem : showShared ? followedProblem : deckProblem;
  const loaded = showShared ? Boolean(shared) : Boolean(decks);

  async function removeFollow(id: string) {
    setRemoving(id);
    setProblem("");
    setNotice("");
    try {
      await unfollow(id);
      setNotice(showLiked ? "Like removed." : "Deck unfollowed.");
    } catch {
      setProblem("Couldn’t remove the deck from this list.");
    } finally {
      setRemoving("");
    }
  }

  const gallery = <a className="deck-gallery-shortcut" href={ARTWORK_GALLERY_PATH}>
    Artwork gallery
  </a>;
  return <aside className="deck-rail deck-library-rail" id="deck-library-panel" aria-labelledby="deck-library-heading">
    <header>
      <h2 className={browsing ? "studio-sr" : undefined} ref={heading} id="deck-library-heading" tabIndex={-1}>Your decks</h2>
      {browsing && gallery}
      <a className="deck-create" href="#/decks/new" onClick={showWorkspace}>New deck</a>
    </header>
    <div className="deck-rail-library-tabs" role="group" aria-label="Your deck lists">
      {(["Saved", "Followed", "Liked", "Discover", "Precons"] as const).map((value) => (discover || value !== "Discover") &&
        <button key={value} className="secondary-button" type="button"
        aria-pressed={section === value} onClick={() => {
          if (section !== value) {
            setFilters(blankFilters);
            setLimit(36);
            setNotice("");
            onSection(value);
            if (value === "Followed" || value === "Liked") showFollowedDecks();
          }
        }}>{value}{browsing && value !== "Discover" && value !== "Precons" && lists[value] &&
          <span aria-hidden="true">{lists[value]?.length}</span>}</button>)}
    </div>
    {section === "Discover" ? discover : section === "Precons" ? (
      <div className="deck-rail-scroll">
        <p className="precon-subtitle" style={{ padding: "0.5rem 0.25rem" }}>
          Browse canonical MTGJSON Commander preconstructed decklists.
        </p>
        <a className="deck-create" href={preconsPath()} onClick={showWorkspace}>Open Precon Browser</a>
      </div>
    ) : <>
    <DeckFilters label={section + " decks"} options={options} value={currentFilters} onChange={next => { setLimit(36); setFilters(next); }} />
    <div className="deck-rail-scroll">
      {loadProblem && <p role="alert">{loadProblem}</p>}
      {problem && <p role="alert">{problem}</p>}
      {notice && <p role="status">{notice}</p>}
      {!loaded && !loadProblem && <p role="status">Loading your decks…</p>}
      {loaded && !rows.length && !unavailable?.length && <p role="status">
        {candidates.length ? "No decks match your filters." : showLiked ? "No liked decks yet." : showShared ? "You aren’t following any decks yet." : "No saved decks yet."}
      </p>}
      {browsing && loaded && !candidates.length && !unavailable?.length && !loadProblem &&
        <div className="deck-empty-actions">
          {!showShared && <a className="deck-create" href="#/decks/new">Import or build a deck</a>}
          <button type="button" className="secondary-button" onClick={() => onSection("Discover")}>Browse public decks</button>
        </div>}
      <ul className="deck-rail-list" aria-label={section + " decks"}>
        {rows.slice(0, limit).map((deck) => <li key={deck.id}>
          <DeckTile saved={browsing && !showShared ? deck : undefined} deck={showShared ? deck : { ...deck, creator: undefined }} path={savedDeckPath(deck.id)}
            selected={selected === deck.id} showWorkspace={showWorkspace} prepare={showShared ? undefined : () => preload(deck.id)} />
        </li>)}
        {unavailable?.map((entry) => <li key={entry.id} className="deck-rail-unavailable">
          <span>This {section.toLowerCase()} deck is no longer public.</span>
          <button type="button" className="secondary-button" disabled={Boolean(removing)} onClick={() => void removeFollow(entry.id)}>{showLiked ? "Unlike" : "Unfollow"}</button>
        </li>)}
      </ul>
      {rows.length > limit && <button type="button" className="secondary-button" onClick={() => setLimit(n => n + 36)}>
        Show more decks ({limit} of {rows.length})
      </button>}
    </div>
    </>}
    {discover && !browsing && gallery}
  </aside>;
}

type WorkspaceCache = Map<string, SavedDeckWorkspace | Promise<SavedDeckWorkspace>>;

export function DeckLibraryWorkspace(props: Parameters<typeof DeckLibraryContent>[0]) {
  return <ArtworkSession key={props.guest.guest_id}><DeckLibraryContent {...props} /></ArtworkSession>;
}

function DeckLibraryContent({ meridian = false, guest, route, tableSize, navigate, navigationGuard, onRoom }: {
  meridian?: boolean; guest: Guest; route: DeckRoute; tableSize: 2 | 4;
  navigate: (fragment: string, replace?: boolean) => void;
  navigationGuard: RefObject<LobbyNavigationGuard | null>;
  onRoom: (room: Room, inviteCode?: string, selection?: SavedDeckSelection) => void;
}) {
  const [decks, setDecks] = useState<SavedDeck[]>();
  const [liked, setLiked] = useState<FollowedDeck[]>();
  const [likedProblem, setLikedProblem] = useState("");
  const [followed, setFollowed] = useState<FollowedDeck[]>();
  const [deckProblem, setDeckProblem] = useState("");
  const [followedProblem, setFollowedProblem] = useState("");
  const [status, setStatus] = useState("");
  const [savedStatus, setSavedStatus] = useState<{ id: string; message: string }>();
  const [refresh, setRefresh] = useState(0);
  const [followRefresh, setFollowRefresh] = useState(0);
  const [section, setSection] = useState<LibrarySection>(
    route.kind === "precons" || route.kind === "precon" ? "Precons"
      : meridian && route.kind === "discover-decks" ? "Discover" : "Saved",
  );
  const [focused, setFocused] = useState(false);
  const [paneChoice, setPaneChoice] = useState<{ route: DeckRoute; pane: Pane }>();
  const [loaded, setLoaded] = useState<{ id: string; error?: string; deck?: SavedDeckWorkspace; publicOnly?: boolean }>();
  const [artworkRows, setArtworkRows] = useState<DeckArtworkRows>();
  const libraryTitle = useRef<HTMLHeadingElement>(null);
  const focusLibrary = useRef(false);
  const lastArtworkRow = useRef<{ deckId: string; oracle: string } | undefined>(undefined);
  const cache = useRef<WorkspaceCache>(new Map());
  const activeOwned = route.kind === "deck" || route.kind === "deck-artwork" ? route.deckId : undefined;
  const artSession = useArtworkSession();
  useEffect(() => {
    if (route.kind !== "deck" || !activeOwned || !decks?.some(deck => deck.id === activeOwned && !deck.archived)) return;
    void import("./DeckArtwork").catch(() => {});
    void artSession.preload(activeOwned).catch(() => {});
  }, [activeOwned, decks, artSession, route.kind]);
  const activePublic = loaded?.id === activeOwned && loaded?.publicOnly ? activeOwned : undefined;
  const openingLibrary = route.kind === "owned-decks";
  const defaultPane = narrowPane(route);
  const pane = focused ? "workspace" : paneChoice?.route === route ? paneChoice.pane : defaultPane;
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
    void api.likedDecks(controller.signal).then(({ decks: entries }) => {
      if (!controller.signal.aborted) {
        setLiked(entries);
        setLikedProblem("");
      }
    }).catch(() => {
      if (!controller.signal.aborted) setLikedProblem("Couldn’t load liked decks.");
    });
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
    if (route.kind === "precons" || route.kind === "precon") {
      setSection("Precons");
      setFocused(false);
      return;
    }
    if (!meridian) return;
    if (route.kind === "discover-decks" || route.kind === "owned-decks" || route.kind === "new-deck") {
      setSection(route.kind === "discover-decks" ? "Discover" : "Saved");
      setFocused(false);
    }
  }, [meridian, route.kind]);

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
    navigate(route.kind === "deck-artwork" ? artworkPath(activeOwned, route.oracle)
      : route.kind === "deck" && route.share ? shareDeckPath(activeOwned) : savedDeckPath(activeOwned), true);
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
    const { hits } = assessBracket(result.deck.entries);
    addSaved({ ...deck, game_changers: hits }, previous);
    if (meridian) setSection("Saved");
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
    const result = await api.createRoom(tableSize, meridian ? "invite" : "public");
    onRoom(result.room, result.invite_code, deck);
  }

  const isArtwork = route.kind === "deck-artwork";
  const isPrecons = route.kind === "precons";
  const isPreconDetail = route.kind === "precon";
  const sharing = route.kind === "deck" && route.share === true;
  const browsing = meridian && (openingLibrary || route.kind === "decks" || route.kind === "discover-decks");
  const discovery = <PublicRail selected={activeOwned} refresh={refresh} showWorkspace={showWorkspace} />;
  const library = <LibraryRail browsing={browsing} section={section} onSection={(next) => {
        setSection(next);
        if (next === "Precons") navigate(preconsPath());
      }} discover={meridian ? discovery : undefined} decks={decks} followed={followed} liked={liked} likedProblem={likedProblem} deckProblem={deckProblem} followedProblem={followedProblem}
      selected={activeOwned ?? activePublic} heading={libraryTitle} showWorkspace={showWorkspace}
      showFollowedDecks={() => setFollowRefresh((value) => value + 1)}
      preload={(id) => { void loadWorkspace(id).catch(() => {}); }}
      unfollow={async (id) => {
        if (section === "Liked") {
          await api.setPublicDeckLike(id, false);
          setLiked(rows => rows?.filter(entry => entry.id !== id));
          return;
        }
        await api.setPublicDeckFollow(id, false);
        setFollowed((rows) => rows?.filter((entry) => entry.id !== id));
      }} />;
  if (browsing) return <div className="deck-library-workspace deck-directory" data-pane="library">
    {status && <p role="status" className="deck-workspace-status">{status}</p>}
    {library}
  </div>;
  return <div className="deck-library-workspace" data-pane={meridian || isArtwork ? "workspace" : pane} data-focus={focused || isArtwork}>
    {!meridian && <nav className="deck-workspace-mobile-navigation" aria-label="Deck workspace panels">
      {(["discover", "workspace", "library"] as const).map((value) =>
        <button key={value} type="button" className="secondary-button" aria-pressed={pane === value}
          onClick={() => setPaneChoice({ route, pane: value })}>{value === "discover" ? "Discover" : value === "library" ? "Your decks" : "Workspace"}</button>
      )}
    </nav>}
    {meridian ? !isArtwork && library : discovery}
    <div className="deck-workspace-main">
      {meridian ? <div className="deck-breadcrumb">
        {!isArtwork && <button type="button" className="secondary-button" aria-expanded={!focused} aria-controls="deck-library-panel"
          onClick={() => setFocused(value => !value)}>
          <svg aria-hidden="true" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5">
            <rect x="2" y="3" width="16" height="14" rx="2" /><path d="M8 3v14" />
          </svg>
          {focused ? "Show library" : "Hide library"}
        </button>}
        <a href="#/decks">All decks</a>
        <span aria-hidden="true">/</span>
        <span>{isPrecons ? "Precons" : isPreconDetail ? "Precon" : isArtwork ? "Artwork" : activePublic ? "Public deck" : sharing ? "Share & export" : selected ? "Editor" : activeOwned ? "Deck" : "New deck"}</span>
      </div> : !isArtwork && <div className="deck-focus-control">
        <button type="button" className="secondary-button" aria-pressed={focused}
          onClick={() => setFocused(!focused)}>{focused ? "Exit focus" : "Focus mode"}</button>
      </div>}
      {status && route.kind === "owned-decks" && <p role="status" className="deck-workspace-status">{status}</p>}
      {isPrecons ? <PreconBrowser onSelect={() => showWorkspace()} />
        : isPreconDetail ? <PreconDetail key={route.preconId} preconId={route.preconId}
          onCopy={(deck) => {
            addSaved(deck);
            setSection("Saved");
            navigate(savedDeckPath(deck.id));
          }}
          onPlay={async (precon) => {
            await openTable({ id: precon.id, name: precon.name, precon: true, submit: true });
          }} />
        : activePublic ? <PublicDeckDetail key={activePublic} deckId={activePublic} followedId={activeFollow?.id}
        onCopy={(deck) => {
          addSaved(deck);
          if (meridian) setSection("Saved");
          navigate(savedDeckPath(deck.id));
        }} onFollow={() => setFollowRefresh((value) => value + 1)}
        onPlay={async (entry, fromLikes) => {
          if (entry.deck) await openTable({ id: entry.id, name: entry.deck.name, ...(fromLikes ? {liked:true} : {followed:true}) });
        }} />
        : activeOwned && !selected ? <section className="panel deck-workspace-pending" aria-label="Deck workspace">
          <h2>{decks?.find((deck) => deck.id === activeOwned)?.name ?? "Deck workspace"}</h2>
          {selectedProblem ? <p role="alert">{selectedProblem}</p> : <p role="status">Opening saved deck…</p>}
          {selectedProblem && <a href="#/decks/owned">Your decks</a>}
        </section>
        : isArtwork && selected && !selected.summary.archived
          ? <section className="panel deck-artwork-page" aria-label="Saved deck artwork">
            <Suspense fallback={<p role="status">Opening alternate artwork…</p>}>
              <DeckArtwork key={route.deckId + (route.oracle ?? "")} deckId={route.deckId} deckName={selected.summary.name}
                savedPublic={Boolean(selected.summary.public)} focusedOracle={route.oracle}
                onRows={setArtworkRows} navigationGuard={navigationGuard} />
            </Suspense>
          </section>
          : <DeckWorkspace meridian={meridian} key={activeOwned ?? "new"} initial={selected}
            sharing={sharing} activity={activeOwned ? decks?.find(deck => deck.id === activeOwned) : undefined} guestId={guest.guest_id} navigate={navigate} focused={focused}
            initialStatus={savedStatus?.id === activeOwned ? savedStatus?.message : undefined}
            restoreArtworkOracle={lastArtworkRow.current?.deckId === activeOwned ? lastArtworkRow.current?.oracle : undefined}
            navigationGuard={navigationGuard} initialArtwork={artworkRows?.deckId === activeOwned ? artworkRows : undefined}
            onRemove={remove} onSaved={onSaved} onPrimerSaved={onPrimerSaved}
            onSubmit={(deck) => openTable({ id: deck.id, name: deck.name, submit: true })}
            onPlay={(deck) => openTable({ id: deck.id, name: deck.name })} />}
    </div>
    {!meridian && library}
  </div>;
}
