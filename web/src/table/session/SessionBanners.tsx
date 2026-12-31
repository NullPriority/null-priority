import type { GameLifecycle } from "../../api";
import { ManaText } from "../../ManaText";
import { TurnClockReadout } from "../../TurnClock";
import { MatchResult, type MatchResultDetails } from "../../tabletop/MatchResult";
import type { useLoopPlayback } from "../../useLoopPlayback";

export function SessionBanners({
  connection, notice, reconnectAttempts, lifecycle, passes = [], showInspection, statusLabel, codexPause,
  rewindPaused, rewindSeat, onReviewRewind, loopPlayback, returnToPractice, preparingRematch,
  leavingRoom, playAgain, leaveGameRoom, sleeveNotice, resultDetails,
}: {
  connection: string;
  notice: string;
  sleeveNotice?: string;
  resultDetails?: MatchResultDetails;
  reconnectAttempts: number;
  lifecycle: GameLifecycle | null;
  passes?: string[];
  showInspection: boolean;
  statusLabel: string;
  codexPause: boolean;
  rewindPaused: boolean;
  rewindSeat: string | null | undefined;
  onReviewRewind: () => void;
  loopPlayback: ReturnType<typeof useLoopPlayback>;
  returnToPractice: () => void;
  preparingRematch: boolean;
  leavingRoom: boolean;
  playAgain: () => Promise<void>;
  leaveGameRoom: () => Promise<void>;
}) {
  return <>
  {connection !== "LIVE" && (
    <div className="connection-banner" role="status">
      {connection === "RESTARTING" ? <div><strong>Restart in progress</strong><span>Your match will resume momentarily.</span></div> :
      <div><strong>{connection === "STOPPED" ? "Connection closed" : "Restoring your table"}</strong><span>{connection === "STOPPED" ? "Open the game again from Home." : "Wait for the table to sync before sending a move."}</span></div>}
      {connection !== "RESTARTING" && <span>Attempt {Math.max(1, reconnectAttempts)}</span>}
    </div>
  )}

  {showInspection && lifecycle && (
    <section className="inspection-panel" data-testid="game-inspection">
      <h2>Match record</h2>
      <dl>
        <div><dt>Status</dt><dd>{statusLabel}</dd></div>
        <div><dt>Revision</dt><dd>{lifecycle.state_revision}</dd></div>
        <div><dt>Commands</dt><dd>{lifecycle.commands}</dd></div>
        <div><dt>Decisions</dt><dd>{lifecycle.decisions}</dd></div>
        <div><dt>Events</dt><dd>{lifecycle.events}</dd></div>
        {passes.length > 0 && <div><dt>Passed priority</dt><dd>{passes.join(" → ")}</dd></div>}
        <div><dt>Pending seats</dt><dd>{lifecycle.pending_principals.map((value) => value.split(":").at(-1)).join(", ") || "None"}</dd></div>
      </dl>
    </section>
  )}
  {lifecycle?.status === "paused" && (
    <div className="paused-banner" role="status" data-testid="paused-banner">
      <strong>{codexPause ? "Codex seat paused"
        : lifecycle.pause_reason?.kind === "administrative_stop" ? "Match stopped" : "Rules boundary reached"}</strong>
      <span>{lifecycle.pause_reason?.label ?? "Waiting for the room owner to resume."}</span>
      {rewindPaused && rewindSeat && <button type="button" className="secondary-button"
        onClick={onReviewRewind}>Review rewind vote</button>}
    </div>
  )}
  {lifecycle?.status === "active" && lifecycle.practice?.blocked && (
    <div className="paused-banner" role="status" data-testid="practice-hold">
      <strong>The passing opponent needs a choice</strong>
      <span>Return to Practice to start the saved setup again.</span>
    </div>
  )}
  {loopPlayback && (
    <div className={loopPlayback.meridian ? "meridian-volley-banner" : "game-over-banner"} data-testid="loop-playback">
      <strong>{loopPlayback.volley ? "Damage loop" : "Loop playback"}</strong>
      {loopPlayback.volley && <span>Seat {loopPlayback.volley.hits[Math.max(0,loopPlayback.played - 1)]?.seat}</span>}
      <progress aria-label="Loop repeats shown" value={loopPlayback.played} max={loopPlayback.total} />
      <span>{loopPlayback.played} / {loopPlayback.total} repeats</span>
      {!loopPlayback.meridian && <>
      {loopPlayback.manaGain && (
        <span>Seat {loopPlayback.manaGain.seat} gained <ManaText text={loopPlayback.manaGain.text} /></span>
      )}
      {loopPlayback.counterGain && loopPlayback.played > 0 && (
        <span>{loopPlayback.counterGain.target} gained {loopPlayback.played} {loopPlayback.counterGain.counter} {loopPlayback.played === 1 ? "counter" : "counters"}</span>
      )}
      {loopPlayback.turnGain && <span>
        Seat {loopPlayback.turnGain.seat} {loopPlayback.turnGain.advances ? "completed" : "queued"} {loopPlayback.turnGain.count} extra {loopPlayback.turnGain.count === 1 ? "turn" : "turns"}
      </span>}
      {loopPlayback.millProgress && <span data-testid="loop-mill-counts">
        Seat {loopPlayback.millProgress.seat} · Library {loopPlayback.millProgress.library} · Graveyard {loopPlayback.millProgress.graveyard}
      </span>}
      </>}
      <button type="button" className="secondary-button" onClick={loopPlayback.skip}>Skip to result</button>
    </div>
  )}
  {!loopPlayback && lifecycle?.status === "aborted" && (
    <div className="game-over-banner" role="status" data-testid="game-over-banner">
      <strong>Match abandoned</strong>
      {lifecycle.campaign ? <button type="button" disabled={leavingRoom}
        onClick={() => void leaveGameRoom()}>Return to campaign</button> : <span>Match history is available.</span>}
    </div>
  )}
  {!loopPlayback && lifecycle?.status === "complete" && (
    <MatchResult lifecycle={lifecycle} details={resultDetails}>
      {sleeveNotice && <small>{sleeveNotice}</small>}
      <div className="game-over-actions">
        {lifecycle.campaign
          ? <button type="button" disabled={leavingRoom} onClick={() => void leaveGameRoom()}>Return to campaign</button>
          : lifecycle.practice
          ? <button type="button" onClick={returnToPractice}>{lifecycle.practice.lesson ? "Return to lessons" : "Return to practice"}</button>
          : <>
            {lifecycle.seat !== null && <button type="button" disabled={preparingRematch || leavingRoom} onClick={() => void playAgain()}>
              {preparingRematch ? "Opening the next room…" : "Start a new game"}
            </button>}
            <button type="button" className="secondary-button" disabled={leavingRoom || preparingRematch}
              onClick={() => void leaveGameRoom()}>{leavingRoom ? "Leaving room…" : "Leave room"}</button>
          </>}
      </div>
    </MatchResult>
  )}
  </>;
}


export function SessionConnection({ connection, onRetry, onExit, campaign }: {
  campaign?: boolean;
  connection: string;
  onRetry: () => void;
  onExit: () => void;
}) {
  return <div className="connection-group">
    <span className={`connection ${connection.toLowerCase()}`} />
    <span className="connection-label" data-testid="connection-label">{connection === "LIVE" ? "Connected"
      : connection === "RESTARTING" ? "Restarting" : connection === "SYNCING" ? "Syncing table" : connection === "RECONNECTING" ? "Reconnecting"
        : connection === "STOPPED" ? "Connection ended" : "Connecting"}</span>
    {connection !== "LIVE" && connection !== "STOPPED" && <button type="button" className="link-button" onClick={onRetry}>Retry now</button>}
    {connection === "STOPPED" && <button type="button" className="link-button" onClick={onExit}>{campaign ? "Return to campaign" : "Return to lobby"}</button>}
  </div>;
}

export function SessionStatus({ lifecycle, statusLabel, isSpectator, connection, waitingCodexSeats, meridian }: {
  lifecycle: GameLifecycle | null;
  statusLabel: string;
  isSpectator: boolean;
  connection: string;
  waitingCodexSeats: ReadonlyArray<{ seat: string }>;
  meridian?: boolean;
}) {
  return <>
    {!(meridian && lifecycle?.status === "active") && <span data-testid="game-status" className={`game-status ${lifecycle?.status ?? "loading"}`}>
      {statusLabel}
    </span>}
    {lifecycle?.turn_clock && <TurnClockReadout clock={lifecycle.turn_clock} />}
    {isSpectator && lifecycle?.spectator_delay_seconds &&
      <span className="game-status" data-testid="spectator-delay-indicator">Delayed view · {lifecycle.spectator_delay_seconds}s</span>}
    {connection === "LIVE" && waitingCodexSeats.length > 0 && <span className="codex-seat-wait" role="status">
      Waiting for Codex {waitingCodexSeats.length === 1 ? "seat" : "seats"} {waitingCodexSeats.map(({ seat }) => seat).join(", ")}
    </span>}
  </>;
}
