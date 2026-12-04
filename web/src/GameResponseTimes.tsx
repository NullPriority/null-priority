import { useEffect, useState } from "react";

import { request } from "./api";
import "./profile.css";

type TimingGame = {
  id: string;
  status: string;
  updated_at: string;
  sampled_actions: number;
};

type TimingAction = {
  action: string;
  count: number;
  total_ms: number;
  longest_ms: number;
  resumed: number;
  recovered: number;
};

type TimingTurn = { turn: number; total_ms: number; actions: TimingAction[] };
type Breakdown = { turns: TimingTurn[]; next_before_turn: number | null };

const endpoint = "/api/v1/me/response-times";
const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });
const seconds = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
const labels: Record<string, string> = {
  activate: "Activate ability", assign_damage: "Assign damage", attack: "Declare attackers",
  block: "Declare blockers", bottom: "Bottom opening cards", cast: "Cast spell", choose: "Make choice",
  concede: "Concede", keep: "Keep opening hand", mulligan: "Mulligan", order: "Order objects",
  pass: "Pass priority", play_land: "Play land", resolve: "Resolve", other: "Other action",
};
const statuses: Record<string, string> = {
  active: "In progress", paused: "Paused", complete: "Complete", aborted: "Ended",
};

function duration(ms: number) {
  if (ms < 1000) return ms + " ms";
  if (ms < 60_000) return seconds.format(ms / 1000) + " s";
  return Math.floor(ms / 60_000) + " min " + Math.floor(ms % 60_000 / 1000) + " s";
}

function actionCount(count: number) {
  return count + (count === 1 ? " action" : " actions");
}

export function GameResponseTimes() {
  const [games, setGames] = useState<TimingGame[]>();
  const [gameId, setGameId] = useState("");
  const [page, setPage] = useState<number | null>(null);
  const [breakdown, setBreakdown] = useState<Breakdown>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void request<{ games: TimingGame[] }>(endpoint, { signal: controller.signal, cache: "no-store" })
      .then((reply) => {
        if (controller.signal.aborted) return;
        setGames(reply.games);
        setGameId((reply.games.find((game) => game.sampled_actions > 0) ?? reply.games[0])?.id ?? "");
      })
      .catch(() => { if (!controller.signal.aborted) setProblem("Couldn’t load your response times."); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!gameId) return;
    const controller = new AbortController();
    const query = page === null ? "" : "?before_turn=" + page;
    void request<Breakdown>(endpoint + "/" + encodeURIComponent(gameId) + query,
      { signal: controller.signal, cache: "no-store" })
      .then((reply) => { if (!controller.signal.aborted) setBreakdown(reply); })
      .catch(() => { if (!controller.signal.aborted) setProblem("Couldn’t load the selected match."); });
    return () => controller.abort();
  }, [gameId, page]);

  function selectPage(next: number | null) {
    setBreakdown(undefined);
    setProblem("");
    setPage(next);
  }

  return <section aria-labelledby="response-times-heading">
    <h3 id="response-times-heading">Your response times</h3>
    <p>Time from when an action is ready on the server to when it receives your accepted response.</p>
    {problem && <p role="alert">{problem}</p>}
    {!games && !problem && <p role="status">Loading matches…</p>}
    {games?.length === 0 && <p>Recorded matches you play appear here.</p>}
    {!!games?.length && <label>Match
      <select value={gameId} onChange={(event) => {
        selectPage(null);
        setGameId(event.target.value);
      }}>
        {games.map((game) => <option key={game.id} value={game.id}>
          {date.format(new Date(game.updated_at))} · {statuses[game.status] ?? "Saved"}
        </option>)}
      </select>
    </label>}
    {gameId && !breakdown && !problem && <p role="status">Loading response times…</p>}
    {breakdown?.turns.length === 0 && <p>No response times were recorded for this match.</p>}
    {!!breakdown?.turns.length && <>
      <div className="profile-stat-groups" aria-label="Response times by turn">
        {breakdown.turns.map((turn) => <section className="profile-stat-group" key={turn.turn}>
          <h4>{turn.turn === 0 ? "Opening hands" : "Turn " + turn.turn} · {duration(turn.total_ms)}</h4>
          <dl>
            {turn.actions.map((row) => <div key={row.action}>
              <dt>{labels[row.action] ?? labels.other}</dt>
              <dd>{duration(row.total_ms)} · {actionCount(row.count)}
                {row.count > 1 && <><br />Longest {duration(row.longest_ms)}</>}
                {row.resumed > 0 && <><br />{row.resumed} after pause</>}
                {row.recovered > 0 && <><br />{row.recovered} after reopening</>}</dd>
            </div>)}
          </dl>
        </section>)}
      </div>
    </>}
    {breakdown && (breakdown.next_before_turn !== null || page !== null) && <div>
      {page !== null && <button type="button" className="secondary-button" onClick={() => selectPage(null)}>
        Most recent turns
      </button>}
      {breakdown.next_before_turn !== null && <button type="button" className="secondary-button"
        onClick={() => selectPage(breakdown.next_before_turn)}>Earlier turns</button>}
    </div>}
  </section>;
}
