import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, gameOpenBlockLabel, request, type RecentGame, type SavedDeck } from "./api";
import { dressGame, rememberSource, sourceDeck } from "./tabletop/deckAppearance";
import { DeckAppearance } from "./tabletop/DeckStyleStudio";
import "./solo-practice.css";

type StartingSeat = "A" | "B";
type Setup = { setup_id: string; name: string; deck_name: string; first_player: StartingSeat };
type Run = Pick<RecentGame, "game_id" | "room_id" | "status" | "open_block"> & { setup_id: string; name: string };
type Library = { setups: Setup[]; runs: Run[] };

const route = "/api/v1/me/practice";
const runStatuses: Record<Run["status"], string> = {
  waiting: "Preparing", active: "In progress", paused: "Paused", complete: "Complete", aborted: "Ended",
};

export function SoloPractice({ guest, onGame }: { guest: string; onGame: (gameId: string, roomId?: string) => void }) {
  const [library, setLibrary] = useState<Library>({ setups: [], runs: [] });
  const [decks, setDecks] = useState<SavedDeck[]>([]);
  const [deckId, setDeckId] = useState("");
  const [setupName, setSetupName] = useState("");
  const [firstPlayer, setFirstPlayer] = useState<StartingSeat>("A");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState("");
  const launch = useRef<AbortController | null>(null);

  useEffect(() => {
    const read = new AbortController();
    void Promise.all([api.savedDecks(), request<Library>(route, { signal: read.signal })])
      .then(([saved, entries]) => {
        if (read.signal.aborted) return;
        setDecks(saved.decks);
        setLibrary(entries);
      })
      .catch(() => { if (!read.signal.aborted) setProblem("Solo practice couldn't be loaded."); })
      .finally(() => { if (!read.signal.aborted) setLoading(false); });
    return () => {
      read.abort();
      launch.current?.abort();
    };
  }, []);

  async function openPractice(getSetup: (signal: AbortSignal) => Promise<string>) {
    if (launch.current) return;
    const active = new AbortController();
    launch.current = active;
    setBusy(true);
    setProblem("");
    try {
      const id = await getSetup(active.signal);
      const result = await request<{ game_id: string; room_id: string }>(route + "/setups/" + id + "/start", {
        method: "POST", signal: active.signal,
      });
      if (!active.signal.aborted) {
        dressGame(guest, result.game_id, sourceDeck(guest, "practice", id));
        onGame(result.game_id, result.room_id);
      }
    } catch (error) {
      if (!active.signal.aborted) setProblem(error instanceof Error ? error.message : "Practice couldn't start.");
    } finally {
      if (launch.current === active) launch.current = null;
      if (!active.signal.aborted) setBusy(false);
    }
  }

  function saveAndStart(event: FormEvent) {
    event.preventDefault();
    const selected = decks.find((deck) => deck.id === deckId);
    if (!selected) return;
    void openPractice(async (signal) => {
      const { setup } = await request<{ setup: Setup }>(route + "/setups", {
        method: "POST", signal,
        body: JSON.stringify({ name: setupName.trim() || selected.name.slice(0, 80), deck_id: selected.id, first_player: firstPlayer }),
      });
      if (!signal.aborted) setLibrary((current) => ({ ...current, setups: [setup, ...current.setups] }));
      rememberSource(guest, "practice", setup.setup_id, selected.id);
      return setup.setup_id;
    });
  }

  return <section className="solo-practice" aria-labelledby="solo-practice-title" aria-busy={busy || loading}>
    <h2 id="solo-practice-title">Solo practice</h2>
    <p>Play a private Commander duel against a passing opponent.</p>
    {loading ? <p>Loading practice setups…</p> : decks.length === 0
      ? <div className="np-empty"><p>Save a deck to begin.</p>
        <a href="#/decks/new">Create or import a deck →</a></div>
      : <form className="solo-practice-fields" onSubmit={saveAndStart}>
        <label>Saved deck
          <select required disabled={busy} value={deckId} onChange={(event) => setDeckId(event.target.value)}>
            <option value="">Choose a deck</option>
            {decks.map((deck) => <option key={deck.id} value={deck.id}>{deck.name}</option>)}
          </select>
        </label>
        <label>Setup name
          <input maxLength={80} disabled={busy} value={setupName} onChange={(event) => setSetupName(event.target.value)} />
        </label>
        <label>First to play
          <select disabled={busy} value={firstPlayer} onChange={(event) => setFirstPlayer(event.target.value === "B" ? "B" : "A")}>
            <option value="A">You</option>
            <option value="B">Passing opponent</option>
          </select>
        </label>
        <button type="submit" className="secondary-button" disabled={busy || !deckId}>Save setup and start</button>
        {!busy && deckId && <DeckAppearance key={deckId} guest={guest} deck={deckId} name={decks.find(deck => deck.id === deckId)?.name ?? "Practice deck"} />}
      </form>}
    {problem && <p role="alert">{problem}</p>}
    {library.setups.length > 0 && <>
      <h3>Saved practice setups</h3>
      <ul className="solo-practice-list">
        {library.setups.map((setup) => <li key={setup.setup_id}>
          <div><strong>{setup.name}</strong><span>{setup.deck_name}</span></div>
          <button type="button" className="link-button" disabled={busy}
            onClick={() => void openPractice(async () => setup.setup_id)}>Start again</button>
        </li>)}
      </ul>
    </>}
    {library.runs.length > 0 && <>
      <h3>Recent practice games</h3>
      <ul className="solo-practice-list">
        {library.runs.map((run) => <li key={run.game_id}>
          <div><strong>{run.name}</strong><span>{runStatuses[run.status]}</span>
            {run.open_block && <span>{gameOpenBlockLabel(run.open_block)}</span>}
          </div>
          <button type="button" className="link-button" disabled={busy || Boolean(run.open_block)}
            onClick={() => onGame(run.game_id, run.room_id)}>
            {run.status === "active" || run.status === "paused" ? "Resume practice" : "Open practice game"}
          </button>
        </li>)}
      </ul>
    </>}
  </section>;
}
