import { lazy, Suspense, type RefObject, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  api,
  errorMessage,
  type FollowedDeck,
  type Guest,
  type Room,
  type SavedDeck,
  type SavedDeckWorkspace,
} from "./api";
import { ArtworkSession, useArtworkSession } from "./ArtworkSession";
import { usePersonalModel } from "./PersonalModels";
import type { DeckArtworkRows } from "./deckArtworkWorkspace";
import { PublicDeckDetail } from "./DeckDiscovery";
import { PreconBrowser, PreconDetail } from "./PreconLibrary";
import { EMPTY_PRECON_FILTERS } from "./preconFilters";
import { DeckWorkspace } from "./DeckWorkspace";
import { artworkPath, preconsPath, savedDeckPath, shareDeckPath, type DeckRoute, type LobbyNavigationGuard } from "./lobbyRoutes";
import type { SavedDeckSelection } from "./PlayLibrary";
import "./deck-library-workspace.css";
import "./deck-flow.css";
import { assessBracket } from "./commanderBracket";
import { LibraryRail } from "./deckLibrary/LibraryRail";
import { PublicRail } from "./deckLibrary/PublicRail";
import { type LibrarySection } from "./deckLibrary/types.ts";

const DeckArtwork = lazy(() => import("./DeckArtwork").then(({ DeckArtwork }) => ({ default: DeckArtwork })));

type WorkspaceCache = Map<string, SavedDeckWorkspace | Promise<SavedDeckWorkspace>>;

export function DeckLibraryWorkspace(props: Parameters<typeof DeckLibraryContent>[0]) {
  return <ArtworkSession key={props.guest.guest_id}><DeckLibraryContent {...props} /></ArtworkSession>;
}

function DeckLibraryContent({  guest, route, tableSize, navigate, navigationGuard, onRoom }: {
   guest: Guest; route: DeckRoute; tableSize: 2 | 4;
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
      : route.kind === "discover-decks" ? "Discover" : "Saved",
  );
  const [collection, setCollection] = useState<"Saved" | "Followed" | "Liked">("Saved");
  const [preconFilters, setPreconFilters] = useState(EMPTY_PRECON_FILTERS);
  const [focused, setFocused] = useState(false);
  const [loaded, setLoaded] = useState<{ id: string; error?: string; deck?: SavedDeckWorkspace; publicOnly?: boolean }>();
  const [artworkRows, setArtworkRows] = useState<DeckArtworkRows>();
  const libraryTitle = useRef<HTMLHeadingElement>(null);
  const focusLibrary = useRef(false);
  const lastArtworkRow = useRef<{ deckId: string; oracle: string } | undefined>(undefined);
  const cache = useRef<WorkspaceCache>(new Map());
  const activeOwned = route.kind === "deck" || route.kind === "deck-artwork" ? route.deckId : undefined;
  const artSession = useArtworkSession();
  const model = usePersonalModel();
  useEffect(() => {
    if (route.kind !== "deck" || !activeOwned || !decks?.some(deck => deck.id === activeOwned && !deck.archived)) return;
    void import("./DeckArtwork").catch(() => {});
    void artSession.preload(activeOwned).catch(() => {});
  }, [activeOwned, decks, artSession, route.kind]);
  const activePublic = loaded?.id === activeOwned && loaded?.publicOnly ? activeOwned : undefined;
  const openingLibrary = route.kind === "owned-decks";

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

    if (route.kind === "decks") setSection(collection);
    if (route.kind === "owned-decks" || route.kind === "new-deck") setCollection("Saved");
    if (route.kind === "discover-decks" || route.kind === "owned-decks" || route.kind === "new-deck") {
      setSection(route.kind === "discover-decks" ? "Discover" : "Saved");
      setFocused(false);
    }
  }, [collection, route.kind]);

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
        setLoaded({ id: activeOwned, error: errorMessage(error, "Couldn’t open this deck.") });
      }
    });
    return () => { current = false; };
  }, [activeOwned, loadWorkspace]);

  const hit = activeOwned ? cache.current.get(activeOwned) : undefined;
  const selected = hit && !(hit instanceof Promise) ? hit : loaded?.id === activeOwned ? loaded?.deck : undefined;
  const selectedProblem = loaded?.id === activeOwned ? loaded?.error : undefined;
  const activeFollow = followed?.find((entry) => entry.deck?.id === activePublic || entry.id === activePublic);

  function addSaved(deck: SavedDeck, previous?: SavedDeck | null) {
    setCollection("Saved");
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
    setSection("Saved");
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
    const result = await api.createRoom(tableSize, "invite");
    onRoom(result.room, result.invite_code, deck);
  }

  const isArtwork = route.kind === "deck-artwork";
  const isPrecons = route.kind === "precons";
  const isPreconDetail = route.kind === "precon";
  const sharing = route.kind === "deck" && route.share === true;
  const browsing = (openingLibrary || route.kind === "decks" || route.kind === "discover-decks" || isPrecons);
  // Keep the personal list when Back returns from a directory or a selected deck.
  const activeSection = !browsing ? section : isPrecons ? "Precons"
    : route.kind === "discover-decks" ? "Discover" : collection;
  function chooseSection(next: LibrarySection) {
    if (!browsing) {
      setSection(next);

    } else if (next === "Precons") {
      navigate(preconsPath());
    } else if (next === "Discover") {
      navigate("#/decks/discover");
    } else {
      setCollection(next);
      if (route.kind !== "decks") navigate("#/decks");
    }
  }
  const precons = <PreconBrowser filters={preconFilters} setFilters={setPreconFilters} />;
  const discovery = <PublicRail selected={activeOwned} refresh={refresh} />;
  const library = <LibraryRail browsing={browsing} section={activeSection} onSection={chooseSection}
      precons={browsing ? precons : undefined} discover={discovery}
      decks={decks} followed={followed} liked={liked} likedProblem={likedProblem} deckProblem={deckProblem} followedProblem={followedProblem}
      selected={activeOwned ?? activePublic} heading={libraryTitle}
      showFollowedDecks={() => setFollowRefresh((value) => value + 1)}
      preload={(id) => { void loadWorkspace(id).catch(() => {}); }}
      unfollow={async (id) => {
        if (activeSection === "Liked") {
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
  return <div className="deck-library-workspace" data-pane="workspace" data-focus={focused || isArtwork}>

    {!isArtwork && library}
    <div className="deck-workspace-main">
      <div className="deck-breadcrumb">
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
      </div>
      {isPrecons ? precons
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
          setSection("Saved");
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
        : isArtwork && selected && !model.artwork
          ? <section className="panel deck-workspace-pending"><p>This tool requires a paired model or artwork access.</p>
            <a href={savedDeckPath(selected.summary.id)}>Return to deck</a></section>
        : isArtwork && selected && !selected.summary.archived
          ? <section className="panel deck-artwork-page" aria-label="Saved deck artwork">
            <Suspense fallback={<p role="status">Opening alternate artwork…</p>}>
              <DeckArtwork key={route.deckId + (route.oracle ?? "")} deckId={route.deckId} deckName={selected.summary.name}
                savedPublic={Boolean(selected.summary.public)} focusedOracle={route.oracle}
                onRows={setArtworkRows} navigationGuard={navigationGuard} />
            </Suspense>
          </section>
          : <DeckWorkspace key={activeOwned ?? "new"} initial={selected}
            sharing={sharing} activity={activeOwned ? decks?.find(deck => deck.id === activeOwned) : undefined} guestId={guest.guest_id} navigate={navigate}
            initialStatus={savedStatus?.id === activeOwned ? savedStatus?.message : undefined}
            restoreArtworkOracle={lastArtworkRow.current?.deckId === activeOwned ? lastArtworkRow.current?.oracle : undefined}
            navigationGuard={navigationGuard} initialArtwork={artworkRows?.deckId === activeOwned ? artworkRows : undefined}
            onRemove={remove} onSaved={onSaved} onPrimerSaved={onPrimerSaved}
            onSubmit={(deck) => openTable({ id: deck.id, name: deck.name, submit: true })}
            onPlay={(deck) => openTable({ id: deck.id, name: deck.name })} />}
    </div>

  </div>;
}
