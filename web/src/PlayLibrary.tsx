import { useEffect, useRef, useState } from "react";
import { api, gameOpenBlockLabel, type FollowedDeck, type RecentGame, type Room, type SavedDeck } from "./api";
import { DeckWorkspace } from "./DeckWorkspace";
import "./play-library.css";

export type SavedDeckSelection = { id: string; name: string; edit?: boolean; submit?: boolean; followed?: boolean };

export function SavedDeckLibrary({
  tableSize, onRoom, create = false,
}: {
  tableSize: 2 | 4;
  onRoom: (room: Room, inviteCode?: string, selection?: SavedDeckSelection) => void;
  create?: boolean;
}) {
  const [decks, setDecks] = useState<SavedDeck[]>([]);
  const [loadingDecks, setLoadingDecks] = useState(true);
  const [deckProblem, setDeckProblem] = useState("");
  const [followedDecks, setFollowedDecks] = useState<FollowedDeck[]>([]);
  const [followedProblem, setFollowedProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [removalMessage, setRemovalMessage] = useState("");
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<SavedDeck>();
  const activeWorkspace = create ? null : workspace;
  const pending = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const focusLibrary = useRef(false);
  useEffect(() => {
    if (activeWorkspace === undefined && focusLibrary.current) {
      focusLibrary.current = false;
      heading.current?.focus();
    }
  }, [activeWorkspace]);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void api.savedDecks(signal).then(({ decks: saved }) => {
      if (signal.aborted) return;
      setDecks((current) => [...current, ...saved.filter((deck) => !current.some((row) =>
        row.id === deck.id || row.draft?.previous_id === deck.id))]);
    }).catch(() => {
      if (!signal.aborted) setDeckProblem("Saved decks couldn’t be loaded.");
    }).finally(() => {
      if (!signal.aborted) setLoadingDecks(false);
    });
    void api.followedDecks(signal).then(({ decks: following }) => {
      if (!signal.aborted) setFollowedDecks(following);
    }).catch(() => {
      if (!signal.aborted) setFollowedProblem("Followed decks couldn’t be loaded.");
    });

    return () => controller.abort();
  }, []);

  async function openDeck(deck: Pick<SavedDeck, "id" | "name">, followed = false) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await api.createRoom(tableSize);
      onRoom(result.room, result.invite_code, { id: deck.id, name: deck.name, ...(followed ? { followed } : {}) });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't create the table.");
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function removeSavedDeck(deck: SavedDeck) {
    setError("");
    await api.deleteSavedDeck(deck.id);
    setDecks((stored) => stored.filter((row) => row.id !== deck.id));
    setRemovalMessage("Removed " + deck.name + " from Saved decks.");
    try {
      const { decks } = await api.savedDecks();
      setDecks(decks);
    } catch {
      setError("The deck was removed, but Saved decks could not be refreshed.");
    }
    setDeleteId(null);
  }

  async function deleteDeck(deck: SavedDeck) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await removeSavedDeck(deck);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't remove the saved deck.");
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function unfollowDeck(follow: FollowedDeck) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await api.setPublicDeckFollow(follow.id, false);
      setFollowedDecks((current) => current.filter((row) => row.id !== follow.id));
      setRemovalMessage(follow.deck ? `Unfollowed ${follow.deck.name}.` : "Deck unfollowed.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t unfollow the deck.");
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  if (activeWorkspace !== undefined) return <DeckWorkspace key={activeWorkspace?.id ?? "new"} initial={activeWorkspace} savedDecks={decks}
    onBack={() => {
      setWorkspace(undefined);
      if (create) window.location.hash = "/decks/owned";
    }}
    onRemove={async (deck) => {
      await removeSavedDeck(deck);
      focusLibrary.current = true;
      setWorkspace(undefined);
      if (create) window.location.hash = "/decks/owned";
    }}
    onSaved={(deck, previous) => setDecks((current) => [deck, ...current.filter((row) =>
      row.id !== deck.id && (!previous?.draft || row.id !== previous.id))])}
    onSubmit={async (deck) => {
      const result = await api.createRoom(tableSize);
      onRoom(result.room, result.invite_code, { id: deck.id, name: deck.name, submit: true });
    }} />;
  return <div className="play-library">
    <section className="panel" aria-label="Saved decks">
      <a className="deck-discovery-back" href="#/decks">Back to Decks</a>
      <div className="deck-library-heading">
        <h2 ref={heading} tabIndex={-1}>Saved decks</h2>
        <button type="button" className="secondary-button" disabled={busy} onClick={() => { window.location.hash = "/decks/new"; }}>New deck</button>
      </div>
      {removalMessage && <p role="status">{removalMessage}</p>}
      {loadingDecks && <p role="status">Loading saved decks…</p>}
      {deckProblem && <p role="alert">{deckProblem}</p>}
      {!loadingDecks && !deckProblem && decks.length === 0 && <p>Create a deck, import a list, or save a deck from a table.</p>}
      <ul className="saved-deck-list">
        {decks.map((deck) => <li key={deck.id} className="saved-deck-row">
          <div className="saved-deck-details">
            <strong>{deck.name}</strong>
            <small>{deck.commanders.join(" and ") || "Commander not selected"}</small>
          </div>
          {deleteId === deck.id ? <div className="saved-deck-actions saved-deck-confirmation"
            role="group" aria-label={`Remove ${deck.name}?`}>
            <span>Remove this list from Saved decks?</span>
            <div className="saved-deck-confirmation-buttons">
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => void deleteDeck(deck)}>Remove</button>
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => setDeleteId(null)}>Cancel</button>
            </div>
          </div> : <div className="saved-deck-actions">
            <button type="button" className="secondary-button" disabled={busy}
              onClick={() => setWorkspace(deck)} aria-label={`Edit ${deck.name}`}>Edit deck</button>
            <button type="button" className="secondary-button" disabled={busy}
              onClick={() => void openDeck(deck)} aria-label={`Use ${deck.name} in a new table`}>Use deck</button>
            <button type="button" className="link-button" disabled={busy}
              aria-label={`Remove ${deck.name} from Saved decks`} onClick={() => { setError(""); setDeleteId(deck.id); }}>Remove</button>
          </div>}
        </li>)}
      </ul>
      {!!followedDecks.length && <section className="followed-deck-library" aria-labelledby="followed-deck-heading">
        <h3 id="followed-deck-heading">Followed decks</h3>
        <ul className="saved-deck-list">
          {followedDecks.map((follow) => {
            const deck = follow.deck;
            return <li className="saved-deck-row" key={follow.id}>
              <div className="saved-deck-details">
                <strong>{deck?.name ?? "Unavailable deck"}</strong>
                <small>{deck ? deck.commanders.join(" and ") || "Commander not selected" : "This deck is no longer public."}</small>
              </div>
              <div className="saved-deck-actions">
                {deck && <>
                  <a href={"#/decks/" + follow.id} aria-label={`View ${deck.name}`}>View deck</a>
                  <button type="button" className="secondary-button" disabled={busy}
                    aria-label={`Use ${deck.name} in a new table`}
                    onClick={() => void openDeck({ id: follow.id, name: deck.name }, true)}>Use deck</button>
                </>}
                <button type="button" className="link-button" disabled={busy}
                  aria-label={deck ? `Unfollow ${deck.name}` : "Unfollow unavailable deck"}
                  onClick={() => void unfollowDeck(follow)}>Unfollow</button>
              </div>
            </li>;
          })}
        </ul>
      </section>}
      {followedProblem && <p role="alert">{followedProblem}</p>}
    </section>
    {error && <p role="alert">{error}</p>}
  </div>;
}

const statuses: Record<RecentGame["status"], string> = {
  active: "In progress",
  paused: "Paused",
  complete: "Complete",
  aborted: "Abandoned",
  waiting: "Delayed view warming",
};

export function RecentGames({ onRoom, onGame }: {
  onRoom: (room: Room) => void;
  onGame: (gameId: string) => void;
}) {
  const [games, setGames] = useState<RecentGame[]>([]);
  const [loadingGames, setLoadingGames] = useState(true);
  const [gameAccessReady, setGameAccessReady] = useState(false);
  const [gameProblem, setGameProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function loadRecentGames() {
      let haveSummary = false;
      try {
        const { games: summary } = await api.recentGames(signal, "summary");
        if (signal.aborted) return;
        haveSummary = true;
        setGames(summary);
        setLoadingGames(false);
        if (summary.length > 0) {
          const { games: verified } = await api.recentGames(signal);
          if (signal.aborted) return;
          setGames(verified);
        }
        setGameAccessReady(true);
      } catch {
        if (!signal.aborted) setGameProblem(haveSummary
          ? "Couldn’t check which games can be opened." : "Recent games couldn’t be loaded.");
      } finally {
        if (!signal.aborted) setLoadingGames(false);
      }
    }
    void loadRecentGames();
    return () => controller.abort();
  }, []);

  async function openGame(game: RecentGame) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await api.room(game.room_id);
      onRoom(result.room);
      onGame(game.game_id);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't open the game.");
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return <div className="play-library">
    <section className="panel" aria-label="Recent games">
      <h2>Recent games</h2>
      {loadingGames && <p role="status">Loading recent games…</p>}
      {gameProblem && <p role="alert">{gameProblem}</p>}
      {!loadingGames && !gameProblem && games.length === 0 && <p>Games you join will appear here.</p>}
      {games.length > 0 && !gameAccessReady && !gameProblem && <p role="status">Checking replay availability…</p>}
      <ul>{games.map((game) => <li key={game.game_id}>
        <div><strong>{game.format_profile === "commander_duel" ? "Commander duel" : "Commander pod"}</strong>
          <small>{statuses[game.status]} · {new Date(game.created_at).toLocaleString()}</small></div>
        {gameAccessReady && (game.open_block ? <small>{gameOpenBlockLabel(game.open_block)}</small> :
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void openGame(game)}>
            {game.status === "complete" || game.status === "aborted" ? "View game" : "Open game"}
          </button>)}
      </li>)}</ul>
    </section>
    {error && <p role="alert">{error}</p>}
  </div>;
}
