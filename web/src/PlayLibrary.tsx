import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, gameOpenBlockLabel, type RecentGame, type Room } from "./api";
import "./play-library.css";

export type SavedDeckSelection = { id: string; name: string; edit?: boolean; submit?: boolean; followed?: boolean; liked?: boolean; precon?: boolean };

const statuses: Record<RecentGame["status"], string> = {
  active: "In progress",
  paused: "Paused",
  complete: "Complete",
  aborted: "Abandoned",
  waiting: "Delayed view warming",
};

export function RecentGames({ onRoom, onGame, tableEntry }: {
  tableEntry?: ReactNode;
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

  const resume = tableEntry && gameAccessReady ? games.find(game =>
    !game.open_block && (game.status === "active" || game.status === "paused")) : undefined;
  const history = resume ? games.filter(game => game.game_id !== resume.game_id) : games;

  return <div className={tableEntry ? "play-library meridian-lobby-flow" : "play-library"}>
    {resume && <section className="panel meridian-resume" aria-label="Resume a game">
      <h2>Resume a game</h2>
      <ul><li>
        <div><strong>{resume.format_profile === "commander_duel" ? "Commander duel" : "Commander pod"}</strong>
          <small>{statuses[resume.status]} · {new Date(resume.created_at).toLocaleString()}</small></div>
        <button type="button" disabled={busy} onClick={() => void openGame(resume)}>Resume game</button>
      </li></ul>
    </section>}
    {tableEntry}
    {(!tableEntry || loadingGames || gameProblem || history.length > 0) && <section className="panel" aria-label="Recent games">
      <h2>Recent games</h2>
      {loadingGames && <p role="status">Loading recent games…</p>}
      {gameProblem && <p role="alert">{gameProblem}</p>}
      {!loadingGames && !gameProblem && games.length === 0 && <p>Games you join will appear here.</p>}
      {games.length > 0 && !gameAccessReady && !gameProblem && <p role="status">Checking replay availability…</p>}
      <ul>{history.map((game) => <li key={game.game_id}>
        <div><strong>{game.format_profile === "commander_duel" ? "Commander duel" : "Commander pod"}</strong>
          <small>{statuses[game.status]} · {new Date(game.created_at).toLocaleString()}</small></div>
        {gameAccessReady && (game.open_block ? <small>{gameOpenBlockLabel(game.open_block)}</small> :
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void openGame(game)}>
            {game.status === "complete" || game.status === "aborted" ? "View game" : "Open game"}
          </button>)}
      </li>)}</ul>
    </section>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
