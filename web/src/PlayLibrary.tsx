import { useEffect, useRef, useState } from "react";
import { api, type RecentGame, type Room, type SavedDeck } from "./api";
import { DeckWorkspace } from "./DeckWorkspace";

export type SavedDeckSelection = { id: string; name: string; edit?: boolean; submit?: boolean };

const statuses: Record<RecentGame["status"], string> = {
  active: "In progress",
  paused: "Paused",
  complete: "Complete",
  aborted: "Ended",
};

export function PlayLibrary({
  tableSize, onRoom, onGame,
}: {
  tableSize: 2 | 4;
  onRoom: (room: Room, inviteCode?: string, selection?: SavedDeckSelection) => void;
  onGame: (gameId: string) => void;
}) {
  const [decks, setDecks] = useState<SavedDeck[]>([]);
  const [games, setGames] = useState<RecentGame[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [removalMessage, setRemovalMessage] = useState("");
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<SavedDeck | null>();
  const pending = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const focusLibrary = useRef(false);
  useEffect(() => {
    if (workspace === undefined && focusLibrary.current) {
      focusLibrary.current = false;
      heading.current?.focus();
    }
  }, [workspace]);
  useEffect(() => {
    let stopped = false;
    void Promise.allSettled([api.savedDecks(), api.recentGames()]).then(([lists, records]) => {
      if (stopped) return;
      if (lists.status === "fulfilled") setDecks(lists.value.decks);
      if (records.status === "fulfilled") setGames(records.value.games);
      if (lists.status === "rejected" || records.status === "rejected") {
        setError(lists.status === "fulfilled" ? "Recent games couldn’t be loaded."
          : records.status === "fulfilled" ? "Saved decks couldn’t be loaded."
            : "Saved decks and recent games couldn’t be loaded.");
      }
      setLoading(false);
    });
    return () => { stopped = true; };
  }, []);

  async function openDeck(deck: SavedDeck) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await api.createRoom(tableSize);
      onRoom(result.room, result.invite_code, { id: deck.id, name: deck.name });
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

  if (workspace !== undefined) return <DeckWorkspace key={workspace?.id ?? "new"} initial={workspace} savedDecks={decks}
    onBack={() => setWorkspace(undefined)}
    onRemove={async (deck) => {
      await removeSavedDeck(deck);
      focusLibrary.current = true;
      setWorkspace(undefined);
    }}
    onSaved={(deck, previous) => setDecks((current) => [deck, ...current.filter((row) =>
      row.id !== deck.id && (!previous?.draft || row.id !== previous.id))])}
    onSubmit={async (deck) => {
      const result = await api.createRoom(tableSize);
      onRoom(result.room, result.invite_code, { id: deck.id, name: deck.name, submit: true });
    }} />;
  return <div className="play-library" aria-busy={loading}>
    <section className="panel" aria-label="Saved decks">
      <div className="deck-library-heading">
        <h2 ref={heading} tabIndex={-1}>Saved decks</h2>
        <button type="button" className="secondary-button" disabled={busy} onClick={() => setWorkspace(null)}>New deck</button>
      </div>
      {removalMessage && <p role="status">{removalMessage}</p>}
      {!loading && decks.length === 0 && <p>Create a deck, import a list, or save a deck from a table.</p>}
      <ul>{decks.map((deck) => <li key={deck.id}>
        <div><strong>{deck.name}</strong><small>{deck.commanders.join(" and ") || "Commander not selected"}</small>
          {deck.draft && <small>Draft · revision {deck.draft.revision}</small>}</div>
        {deleteId === deck.id ? <div className="saved-deck-actions" role="group" aria-label={`Remove ${deck.name}?`}>
          <span>Remove this list from Saved decks?</span>
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => setDeleteId(null)}>Cancel</button>
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void deleteDeck(deck)}>Remove saved deck</button>
        </div> : <div className="saved-deck-actions">
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => setWorkspace(deck)} aria-label={`Edit ${deck.name}`}>Edit deck</button>
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void openDeck(deck)} aria-label={`Use ${deck.name} in a new table`}>Use deck</button>
          <button type="button" className="link-button" disabled={busy}
            aria-label={`Remove ${deck.name} from Saved decks`} onClick={() => { setError(""); setDeleteId(deck.id); }}>Remove</button>
        </div>}
      </li>)}</ul>
    </section>
    <section className="panel" aria-label="Recent games">
      <h2>Recent games</h2>
      {!loading && games.length === 0 && <p>Games you join will appear here.</p>}
      <ul>{games.map((game) => <li key={game.game_id}>
        <div><strong>{game.format_profile === "commander_duel" ? "Commander duel" : "Commander pod"}</strong>
          <small>{statuses[game.status]} · {new Date(game.created_at).toLocaleString()}</small></div>
        <button type="button" className="secondary-button" disabled={busy}
          onClick={() => void openGame(game)}>{game.status === "complete" || game.status === "aborted" ? "View game" : "Open game"}</button>
      </li>)}</ul>
    </section>
    {error && <p role="alert">{error}</p>}
  </div>;
}
