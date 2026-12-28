import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, errorMessage, type RecentGame, type Room } from "./api";
import "./play-library.css";

export type SavedDeckSelection = { id: string; name: string; edit?: boolean; submit?: boolean; followed?: boolean; liked?: boolean; precon?: boolean };

function unfinished(game: RecentGame) {
  return game.status === "active" || game.status === "paused";
}

export function ResumeGame({ onRoom, onGame, tableEntry }: {
  tableEntry?: ReactNode;
  onRoom: (room: Room) => void;
  onGame: (gameId: string) => void;
}) {
  const [resume, setResume] = useState<RecentGame>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function checkResume() {
      try {
        const { games } = await api.recentGames(signal, "summary");
        if (signal.aborted || !games.some(unfinished)) return;
        const { games: verified } = await api.recentGames(signal);
        if (!signal.aborted) setResume(verified.find(game => unfinished(game) && !game.open_block));
      } catch {
        if (!signal.aborted) setError("Couldn’t check for a game to resume.");
      }
    }
    void checkResume();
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
      setError(errorMessage(caught, "Couldn't open the game."));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  if (!resume && !tableEntry && !error) return null;
  return <div className={tableEntry ? "play-library meridian-lobby-flow" : "play-library"}>
    {resume && <section className="panel meridian-resume" aria-label="Resume a game">
      <h2>Resume a game</h2>
      <ul><li>
        <div><strong>{resume.format_profile === "commander_duel" ? "Commander duel" : "Commander pod"}</strong>
          <small>{resume.status === "paused" ? "Paused" : "In progress"} · {new Date(resume.created_at).toLocaleString()}</small></div>
        <button type="button" disabled={busy} onClick={() => void openGame(resume)}>Resume game</button>
      </li></ul>
    </section>}
    {tableEntry}
    {error && <p role="alert">{error}</p>}
  </div>;
}
