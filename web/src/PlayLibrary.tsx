import { useEffect, useRef, useState } from "react";
import { api, gameOpenBlockLabel, type RecentGame, type Room } from "./api";
import "./play-library.css";

export type SavedDeckSelection = { id: string; name: string; edit?: boolean; submit?: boolean; followed?: boolean };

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
