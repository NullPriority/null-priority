import { useEffect, useState } from "react";
import { api, errorMessage, gameOpenBlockLabel, request, type GameOpenBlock } from "./api";
import { mediumDateTimeFormat as calendar } from "./formatLabel";
import "./ai-match-history.css";

const formatLabels = {
  commander_duel: "Commander duel",
  commander_multiplayer: "Commander pod",
};
type GameFormat = keyof typeof formatLabels;

type HistoryOverview = {
  matches: number; settled_matches: number; codex_wins: number; draws: number;
  unfinished: number; pending: number; unavailable: number; aborted: number;
};
type ModelResult = { model: string; format_profile: GameFormat; seats: number; wins: number; draws: number };
type WinningDeck = { name: string; commanders: string[]; public_id?: string };
type AiGame = {
  game_id: string; created_at: string; format_profile: GameFormat; codex_seats: number;
  status: "active" | "paused" | "complete" | "aborted";
  outcome: "codex_win" | "player_win" | "draw" | null;
  winning_model: string | null; winning_deck: WinningDeck | null;
  can_rejoin: boolean; can_watch: boolean; open_block?: GameOpenBlock;
};
type MatchHistory = { matches: AiGame[]; has_more: boolean; overview: HistoryOverview; models: ModelResult[] };
type HistoryView = { query: string; data: MatchHistory; verified: boolean };

const states = { active: "Playing", paused: "Paused", complete: "Completed", aborted: "Abandoned" };
const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });

function count(value: number, one: string, many = one + "s") {
  return String(value) + " " + (value === 1 ? one : many);
}

function result(game: AiGame, verified: boolean) {
  if (game.outcome === "codex_win" && game.winning_model === "personal:mcp") return "Personal pilot won";
  if (game.outcome === "codex_win") return "Codex won · " + game.winning_model;
  if (game.outcome === "player_win") return "Player won";
  if (game.outcome === "draw") return "Draw";
  return game.status === "complete" && verified ? "Result unavailable" : states[game.status];
}

function AiResults({ overview, models }: { overview: HistoryOverview; models: ModelResult[] }) {
  const checked = overview.settled_matches;
  return <>
    <dl className="ai-result-numbers">
      <div><dt>Recorded matches</dt><dd>{overview.matches}</dd></div>
      <div><dt>Verified results</dt><dd>{checked}</dd></div>
      <div><dt>{models.some(m => m.model === "personal:mcp") ? "AI wins" : "Codex wins"}</dt><dd>{overview.codex_wins}{checked > 0 && <small> · {percent.format(overview.codex_wins / checked)}</small>}</dd></div>
    </dl>
    <p className="ai-history-coverage">
      {[overview.draws && count(overview.draws, "draw"), overview.unfinished && count(overview.unfinished, "unfinished game"),
        overview.aborted && count(overview.aborted, "aborted game"), overview.pending && count(overview.pending, "result pending", "results pending"),
        overview.unavailable && count(overview.unavailable, "result unavailable", "results unavailable")].filter(Boolean).join(" · ")}
    </p>
    {models.length > 0 && <section aria-labelledby="ai-model-results">
      <h3 id="ai-model-results">Results by model</h3>
      <div className="ai-model-table">
        <table aria-labelledby="ai-model-results">
          <thead><tr><th scope="col">Model</th><th scope="col">Format</th><th scope="col">Seats played</th>
            <th scope="col">Wins</th><th scope="col">Draws</th><th scope="col">Win rate per seat</th></tr></thead>
          <tbody>{models.map((model) => <tr key={model.model + model.format_profile}>
            <th scope="row">{model.model === "personal:mcp" ? "Personal pilot" : model.model}</th><td>{formatLabels[model.format_profile] ?? model.format_profile}</td>
            <td>{model.seats}</td><td>{model.wins}</td><td>{model.draws}</td>
            <td>{percent.format(model.wins / model.seats)}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </section>}
  </>;
}

export function AiMatchHistory({ onGame, compact = false }: { compact?: boolean; onGame: (gameId: string, roomId?: string) => void }) {
  const [view, setView] = useState<HistoryView>();
  const [format, setFormat] = useState("");
  const [page, setPage] = useState(1);
  const [opening, setOpening] = useState("");
  const [problem, setProblem] = useState("");
  const filters = new URLSearchParams({ page: String(page) });
  if (format) filters.set("profile", format);
  const query = filters.toString();
  const current = view?.query === query ? view : undefined;
  const history = current?.data;

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const endpoint = "/api/v1/ai-games?" + query;
    setView(undefined);
    setProblem("");
    async function load() {
      const summary = await request<MatchHistory>(endpoint + "&availability=summary", { signal }).catch(() => null);
      if (signal.aborted) return;
      if (summary) setView({ query, data: summary, verified: false });
      try {
        const verified = await request<MatchHistory>(endpoint, { signal });
        if (!signal.aborted) setView({ query, data: verified, verified: true });
      } catch (error) {
        if (!signal.aborted) setProblem(errorMessage(error, "Couldn’t load AI games."));
      }
    }
    void load();
    return () => controller.abort();
  }, [query]);

  async function openGame(game: AiGame) {
    setOpening(game.game_id);
    setProblem("");
    try {
      const opened = game.can_rejoin ? (await api.game(game.game_id)).game : await api.watchPublicGame(game.game_id);
      onGame(opened.game_id, opened.room_id);
    } catch (error) {
      setProblem(errorMessage(error, "Couldn’t open the game."));
    } finally {
      setOpening("");
    }
  }

  return <section className="panel ai-match-history" aria-labelledby="ai-games-title">
    <header className="ai-history-header">
      <h2 id="ai-games-title">AI games</h2>
      <label>Format
        <select value={format} onChange={(event) => { setFormat(event.target.value); setPage(1); }}>
          <option value="">All formats</option>
          <option value="commander_multiplayer">Commander pods</option>
          <option value="commander_duel">Commander duels</option>
        </select>
      </label>
    </header>
    {problem && <p role="alert">{problem}</p>}
    {!history && !problem && <p role="status">Loading AI games…</p>}
    {history && <>
      {compact ? <details className="np-models"><summary>Results by model</summary>
        <AiResults overview={history.overview} models={history.models} />
      </details> : <><AiResults overview={history.overview} models={history.models} /><h3>Match history</h3></>}
      {history.matches.length === 0 ? <p>No recorded AI matches to show.</p> :
        <ul className="community-table-list">
          {history.matches.map((game) => <li key={game.game_id}>
            <div>
              <strong>{result(game, Boolean(current?.verified))}</strong>
              <small>{formatLabels[game.format_profile] ?? game.format_profile} · {count(game.codex_seats, "AI seat")} · <time
                dateTime={game.created_at}>{calendar.format(new Date(game.created_at))}</time></small>
              {game.winning_deck && <small>
                {game.winning_deck.public_id
                  ? <a href={"#/decks/" + game.winning_deck.public_id}>{game.winning_deck.name}</a>
                  : game.winning_deck.name}
                {game.winning_deck.commanders.length > 0 && " · " + game.winning_deck.commanders.join(", ")}
              </small>}
            </div>
            {game.open_block && <small>{gameOpenBlockLabel(game.open_block)}</small>}
            {current?.verified && !game.open_block && (game.can_rejoin || game.can_watch) &&
              <button className="secondary-button" type="button" disabled={Boolean(opening)}
                onClick={() => void openGame(game)}>
                {opening === game.game_id ? "Opening…" : "View game"}
              </button>}
          </li>)}
        </ul>}
      {(page > 1 || history.has_more) && <div className="ai-history-pages">
        <button type="button" className="secondary-button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Page {page}</span>
        <button type="button" className="secondary-button" disabled={!history.has_more} onClick={() => setPage(page + 1)}>Next</button>
      </div>}
    </>}
  </section>;
}
