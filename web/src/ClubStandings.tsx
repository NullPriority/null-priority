import { type FormEvent, useEffect, useRef, useState } from "react";

import { ApiError, request } from "./api";

type MatchResult = {
  id: string;
  ended_at: string;
  draw: boolean;
  winner_name: string | null;
  players: string[];
};

type Standing = {
  id: string;
  display_name: string;
  matches: number;
  wins: number;
  losses: number;
  draws: number;
};

type ClubResults = {
  standings: Standing[];
  results: MatchResult[];
  pending: (MatchResult & { can_confirm: boolean })[];
  reportable: { id: string; ended_at: string; other_players: string[] }[];
};

const localTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function resultLabel(result: MatchResult) {
  if (result.draw) return "Draw";
  return result.winner_name ? result.winner_name + " won" : "Winner outside the club";
}

function MatchSummary({ result }: { result: MatchResult }) {
  return <div>
    <strong>{resultLabel(result)}</strong>
    <p><time dateTime={result.ended_at}>{localTime.format(new Date(result.ended_at))}</time></p>
    {!!result.players.length && <p>{result.players.join(", ")}</p>}
  </div>;
}

export function ClubStandings({ clubId }: { clubId: string }) {
  const path = "/api/v1/clubs/" + encodeURIComponent(clubId);
  const [view, setView] = useState<ClubResults>();
  const [selected, setSelected] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const updating = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    void request<ClubResults>(path + "/standings", { signal: controller.signal, cache: "no-store" })
      .then((reply) => { if (!controller.signal.aborted) setView(reply); })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setProblem(error instanceof ApiError ? error.message : "Couldn’t load club standings.");
        }
      });
    return () => controller.abort();
  }, [path]);

  async function update(endpoint: string, confirmation: string, body?: { game_id: string }) {
    if (updating.current) return;
    updating.current = true;
    setBusy(true);
    setProblem("");
    setNotice("");
    try {
      await request(path + endpoint, { method: "POST", body: body ? JSON.stringify(body) : undefined });
      const reply = await request<ClubResults>(path + "/standings", { cache: "no-store" });
      setView(reply);
      setSelected("");
      setNotice(confirmation);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        await request<ClubResults>(path + "/standings", { cache: "no-store" })
          .then(setView).catch(() => {});
      }
      setProblem(error instanceof ApiError ? error.message : "Couldn’t update match results.");
    } finally {
      setBusy(false);
      updating.current = false;
    }
  }

  function report(event: FormEvent) {
    event.preventDefault();
    if (selected) void update("/matches", "Match reported. Another player from this match can confirm it.", {
      game_id: selected,
    });
  }

  return <section className="club-section" aria-labelledby="club-standings-heading" aria-busy={busy}>
    <h3 id="club-standings-heading">Standings</h3>
    {problem && <p role="alert">{problem}</p>}
    {notice && <p role="status">{notice}</p>}
    {!view && !problem && <p role="status">Loading club standings…</p>}
    {view && <>
      {!view.standings.length && <p>No confirmed matches yet.</p>}
      {!!view.standings.length && <ol className="club-list" aria-label="Club standings">
        {view.standings.map((entry) => <li key={entry.id}>
          <strong>{entry.display_name}</strong>
          <span>{entry.wins} {entry.wins === 1 ? "win" : "wins"} ·
            {" "}{entry.losses} {entry.losses === 1 ? "loss" : "losses"} ·
            {" "}{entry.draws} {entry.draws === 1 ? "draw" : "draws"}</span>
        </li>)}
      </ol>}
      {!!view.reportable.length && <form className="club-inline-form" onSubmit={report}>
        <label>Your completed match<select value={selected} onChange={(event) => setSelected(event.target.value)}
          disabled={busy} required>
          <option value="">Choose a match</option>
          {view.reportable.map((match) => <option key={match.id} value={match.id}>
            {localTime.format(new Date(match.ended_at))} · {match.other_players.join(", ")}
          </option>)}
        </select></label>
        <button type="submit" disabled={busy || !selected}>Report match</button>
      </form>}
      {!!view.pending.length && <>
        <strong>Awaiting confirmation</strong>
        {view.pending.some((result) => result.can_confirm) && <p>Confirming shares the result with this club.</p>}
        <ul className="club-list" aria-label="Matches awaiting confirmation">
          {view.pending.map((result) => <li key={result.id}>
            <MatchSummary result={result} />
            {result.can_confirm && <button type="button" disabled={busy}
              onClick={() => void update("/matches/" + result.id + "/confirm", "Match confirmed.")}>
              Confirm match
            </button>}
          </li>)}
        </ul>
      </>}
      {!!view.results.length && <>
        <strong>Recent results</strong>
        <ul className="club-list" aria-label="Recent confirmed results">
          {view.results.map((result) => <li key={result.id}><MatchSummary result={result} /></li>)}
        </ul>
      </>}
    </>}
  </section>;
}
