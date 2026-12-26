import { useEffect, useRef, useState } from "react";
import { request } from "../api";
import { Confirmation, Feedback, SelectionHint, useAdminAction } from "./AdminUI";
import { type Match, type MatchDetail, admin, errorText, send } from "./types.ts";

export function MatchStatus({ status }: { status: string }) {
  const label = status === "aborted" ? "Abandoned" : status.charAt(0).toUpperCase() + status.slice(1);
  return <span className={"admin-badge admin-match-" + status}>{label}</span>;
}

export function MatchesPanel() {
  const [matchId, setMatchId] = useState("");
  const [detail, setDetail] = useState<MatchDetail>();
  const [matches, setMatches] = useState<Match[]>();
  const [listError, setListError] = useState("");
  const [confirmAbandon, setConfirmAbandon] = useState(false);
  const [pendingMessage, setPendingMessage] = useState("");
  const matchHeading = useRef<HTMLHeadingElement>(null);
  const abandonTrigger = useRef<HTMLButtonElement>(null);
  const { busy, notice, setNotice, run } = useAdminAction();
  const match = detail?.game;
  const selectedId = match?.game_id;
  const can = (key: string) => detail?.permissions.includes(key);
  const canPause = match?.status === "active" && can("match.pause");
  const canResume = match?.status === "paused" && can("match.resume");
  const canAbandon = (match?.status === "active" || match?.status === "paused") && can("match.abandon");

  useEffect(() => {
    const controller = new AbortController();
    void request<{ games: Match[] }>(admin + "/matches", { signal: controller.signal, cache: "no-store" })
      .then(result => setMatches(result.games), error => {
        if (!controller.signal.aborted) setListError(errorText(error));
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (selectedId) matchHeading.current?.focus();
  }, [selectedId]);

  function findMatch(id: string) {
    if (!id || busy) return;
    setDetail(undefined);
    setConfirmAbandon(false);
    setPendingMessage("Looking up match…");
    void run(async () => {
      setDetail(await request<MatchDetail>(admin + "/matches/" + encodeURIComponent(id), { cache: "no-store" }));
    });
  }

  function controlMatch(action: "stop" | "resume" | "abandon") {
    if (!detail) return;
    setConfirmAbandon(false);
    setPendingMessage(action === "stop" ? "Pausing match…" : action === "resume" ? "Resuming match…" : "Abandoning match…");
    void run(async () => {
      const result = await send<{ game: Match }>("/api/v1/games/" + encodeURIComponent(detail.game.game_id) + "/" + action,
        "POST", action === "stop" ? { reason: "Match paused by a moderator" } : action === "resume" ? {} : undefined);
      setDetail({ ...detail, game: result.game });
      setMatches(prior => action === "abandon"
        ? prior?.filter(game => game.game_id !== result.game.game_id)
        : prior?.map(game => game.game_id === result.game.game_id ? result.game : game));
      setNotice({ kind: "success", text: action === "stop" ? "Match paused." : action === "resume" ? "Match resumed." : "Match abandoned." });
    });
  }

  return <div className="admin-workspace">
    <section className="admin-panel" aria-labelledby="match-directory-title">
      <div className="admin-panel-heading"><h2 id="match-directory-title">Active and paused matches</h2></div>
      <form className="admin-search" onSubmit={event => { event.preventDefault(); findMatch(matchId.trim()); }}>
        <label>Match ID<input required value={matchId} maxLength={80} autoComplete="off"
          onChange={event => setMatchId(event.target.value)} /></label>
        <button type="submit" className="secondary-button" disabled={busy}>Find match</button>
      </form>
      {listError ? <p className="admin-list-state" role="alert">{listError}</p>
        : !matches ? <p className="admin-list-state" role="status">Loading matches…</p>
        : matches.length === 0 ? <p className="admin-list-state">No active or paused matches available.</p>
        : <ul className="admin-list">
          {matches.map(game => <li key={game.game_id}>
            <button type="button" className="admin-row" disabled={busy} aria-pressed={game.game_id === selectedId}
              onClick={() => findMatch(game.game_id)}>
              <code>{game.game_id}</code><MatchStatus status={game.status} />
            </button>
          </li>)}
        </ul>}
    </section>
    <section className="admin-panel admin-detail" aria-label="Match details">
      {!match ? <>{busy ? <p className="admin-list-state" role="status">{pendingMessage}</p> : <>
        <Feedback notice={notice} />
        <SelectionHint title="Select a match">Choose a recent match or look it up by ID.</SelectionHint>
      </>}</> : <>
        <header className="admin-selection-heading">
          <div><h2 tabIndex={-1} ref={matchHeading}>Match details</h2><p><span>Match ID</span> <code>{match.game_id}</code></p></div>
          <MatchStatus status={match.status} />
        </header>
        <section className="admin-detail-section" aria-labelledby="match-controls-title">
          <h3 id="match-controls-title">Match controls</h3>
          {confirmAbandon && canAbandon ? <Confirmation label="Confirm abandonment" danger busy={busy}
            onCancel={() => {
              setConfirmAbandon(false);
              requestAnimationFrame(() => abandonTrigger.current?.focus());
            }} onConfirm={() => controlMatch("abandon")}>
            <p><strong>Abandon this match?</strong></p>
            <p>The match ends and stays in history without a win, loss, or draw.</p>
          </Confirmation> : canPause || canResume || canAbandon ? <div className="admin-actions">
            {canPause && <button type="button" disabled={busy} onClick={() => controlMatch("stop")}>Pause match</button>}
            {canResume && <button type="button" disabled={busy} onClick={() => controlMatch("resume")}>Resume match</button>}
            {canAbandon && <button type="button" ref={abandonTrigger} className="admin-danger" disabled={busy}
              onClick={() => { setNotice(undefined); setConfirmAbandon(true); }}>Abandon match</button>}
          </div> : <p className="admin-muted">No controls available for this match.</p>}
          {busy && <p className="admin-operation admin-muted" role="status">{pendingMessage}</p>}
          <Feedback notice={notice} />
        </section>
      </>}
    </section>
  </div>;
}
