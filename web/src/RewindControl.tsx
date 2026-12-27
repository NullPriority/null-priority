import { type Dispatch, type RefObject, type SetStateAction, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, errorMessage, type GameLifecycle, type RewindOptions, type RewindProposalState, type RewindTarget } from "./api";
import { readableLabel } from "./formatLabel.ts";
import { tableSeat } from "./SeatLabel";
import { asRecord } from "./CardSurface";
import { isEliminatedSeat } from "./combatPresentation";
import type { ProjectedView } from "./protocol";
import "./game-rewind.css";

const phases: Record<string, string> = {
  precombat_main: "First main", postcombat_main: "Second main",
  end_step: "End step", cleanup: "Cleanup", main: "Main phase",
};

function readable(value?: string) {
  if (!value) return "";
  return phases[value] ?? readableLabel(value, { separators: /[_\.]+/g });
}
function boundary(target: RewindTarget) {
  const location = target.turn ? (target.active_seat ? "Seat " + target.active_seat + " · " : "") + "Turn " + target.turn : "Game setup";
  const phase = phases[target.phase] ?? readable(target.step);
  return phase ? location + " · " + phase : location;
}
function targetDetail(target: RewindTarget) {
  if (target.resolved.length) return "Before " + target.resolved.join(", ") + " resolved";
  const seat = target.seat ? "Seat " + target.seat + " · " : "";
  if (target.public_cast) return seat + "Before casting " + target.public_cast;
  if (target.turn_start && target.turn > 0) return "Start of turn";
  return seat + "Before " + readable(target.decision || target.action || "recorded decision").toLowerCase();
}
function distance(from: number, to: number) {
  const count = Math.max(0, from - to);
  return count === 0 ? "Earlier this turn" : count + (count === 1 ? " turn back" : " turns back");
}

export function useRestoredBattlefields(gameId: string, view: ProjectedView | null) {
  const previous = useRef<{ gameId: string; view: ProjectedView } | null>(null);
  const [revealedTimeline, setRevealedTimeline] = useState<string>();
  useEffect(() => {
    if (!view) return;
    const prior = previous.current;
    previous.current = { gameId, view };
    if (!prior || prior.gameId !== gameId || !view.timeline || view.timeline === prior.view.timeline) return;
    const oldPlayers = asRecord(prior.view.state.players);
    const restored = Object.entries(asRecord(view.state.players))
      .some(([seat, player]) => isEliminatedSeat(oldPlayers[seat]) && !isEliminatedSeat(player));
    if (restored) setRevealedTimeline(view.timeline);
  }, [gameId, view]);
  return {
    showRestoredBattlefields: revealedTimeline !== undefined && revealedTimeline === view?.timeline,
    dismissRestoredBattlefields: () => setRevealedTimeline(undefined),
  };
}

export function useRewindRecovery(gameId: string, lifecycle: GameLifecycle | null, principal: string | undefined,
    setLifecycle: Dispatch<SetStateAction<GameLifecycle | null>>) {
  const voting = ["pending", "freezing", "applying"].includes(lifecycle?.rewind?.status ?? "");
  const rewindPaused = lifecycle?.status === "paused" && (lifecycle.pause_reason?.label === "A rewind vote is open"
    || voting);
  const missingBallot = rewindPaused && !lifecycle?.rewind;
  const rewindSeat = principal?.startsWith("pilot:") && (lifecycle?.can_rewind !== false || voting || missingBallot)
    ? tableSeat(lifecycle?.seat ?? principal.slice(6)) : undefined;
  const recoveringRewind = Boolean(rewindSeat && rewindPaused && (!lifecycle?.rewind || lifecycle.rewind.status === "freezing"));
  useEffect(() => {
    if (!recoveringRewind) return;
    const abort = new AbortController();
    let timer: number | undefined;
    async function refresh() {
      try {
        const { game } = await api.game(gameId, abort.signal);
        if (abort.signal.aborted) return;
        const rewind = game.rewind;
        if (game.seat === rewindSeat && rewind && rewind.status !== "freezing") {
          setLifecycle((current) => current?.game_id === gameId && current.status === "paused"
            && (!current.rewind || current.rewind.status === "freezing") ? { ...current, rewind } : current);
          return;
        }
      } catch {
        if (abort.signal.aborted) return;
      }
      timer = window.setTimeout(() => void refresh(), 2000);
    }
    void refresh();
    return () => { abort.abort(); window.clearTimeout(timer); };
  }, [gameId, recoveringRewind, rewindSeat, setLifecycle]);
  return { rewindSeat, rewindPaused, recoveringRewind };
}

export function RewindControl({ gameId, seat, revision, proposal, opener, recovering, onOpenChange }: {
  gameId: string; seat: string; revision: number; proposal?: RewindProposalState;
  opener: RefObject<HTMLButtonElement | null>; recovering: boolean;
  onOpenChange?: (open: boolean) => void;
}) {
  const title = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const prompted = useRef<string | undefined>(undefined);
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [mode, setMode] = useState<"turn" | "decision" | "resolution">("turn");
  const [options, setOptions] = useState<RewindOptions>();
  const [selection, setSelection] = useState<number>();
  const [localId, setLocalId] = useState("");
  const [problem, setProblem] = useState("");
  const [sending, setSending] = useState(false);
  const pending = proposal?.status === "pending";
  const applying = proposal?.status === "applying" || proposal?.status === "freezing";
  const active = pending || applying;
  const voted = proposal?.votes[seat] === true;
  const awaitingVote = pending && proposal?.voters.some((voter) => voter.seat === seat)
    && proposal.votes[seat] === undefined;
  const proposalId = proposal?.id;
  const approveCount = proposal?.voters.filter(({ seat: who }) => proposal.votes[who] === true).length ?? 0;
  const readyToApply = pending && voted && proposal.voters.some((voter) => voter.seat === seat)
    && approveCount === proposal.voters.length;

  useEffect(() => {
    const element = dialog.current;
    if (!awaitingVote || !proposalId || prompted.current === proposalId || !element) return;
    prompted.current = proposalId;
    setProblem("");
    setOpen(true);
    onOpenChange?.(true);
    if (!element.open) element.showModal();
  }, [awaitingVote, proposalId, onOpenChange]);

  useEffect(() => {
    if (!open || active || recovering) return;
    const abort = new AbortController();
    setOptions(undefined);
    setSelection(undefined);
    void api.rewindOptions(gameId, offset, abort.signal).then((data) => {
      if (!abort.signal.aborted) setOptions(data);
    }).catch(() => {
      if (!abort.signal.aborted) setProblem("Couldn’t load the saved decision timeline.");
    });
    return () => abort.abort();
  }, [active, gameId, offset, open, recovering, retry]);

  function refresh() {
    setProblem("");
    setOffset(0);
    setRetry((value) => value + 1);
  }
  function show() {
    refresh();
    setOpen(true);
    onOpenChange?.(true);
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
  }
  async function submit(target: RewindTarget) {
    if (sending || options?.revision === undefined) return;
    setSending(true);
    setProblem("");
    try {
      const { proposal: next } = await api.proposeRewind(gameId, options.revision, target.command);
      setLocalId(next.id);
    } catch (error) {
      setProblem(errorMessage(error, "Couldn’t start the rewind vote."));
    } finally {
      setSending(false);
    }
  }
  async function vote(approve: boolean) {
    if (!proposal || sending) return;
    setSending(true);
    setProblem("");
    try {
      await api.voteRewind(gameId, proposal.id, approve);
    } catch (error) {
      setProblem(errorMessage(error, "Couldn’t save your vote."));
    } finally {
      setSending(false);
    }
  }

  const visible = options?.targets.filter((target) => mode === "decision"
    || (mode === "turn" ? target.turn_start : target.resolved.length > 0)) ?? [];
  const selected = visible.find(({ command }) => command === selection);
  const stale = options?.revision !== undefined && options.revision !== revision;
  const waitingForStream = localId && proposal?.id !== localId;
  return <>
    <button ref={opener} type="button" className="table-control-toggle rewind-toggle"
      aria-haspopup="dialog" data-active={active || undefined} onClick={show}>
      {awaitingVote ? "Vote to rewind" : active ? "Rewind vote" : "Rewind"}
    </button>
    {createPortal(<dialog className="rewind-dialog" ref={dialog} aria-labelledby={title}
      onClose={() => { setOpen(false); onOpenChange?.(false); opener.current?.focus({ preventScroll: true }); }}>
      {open && <>
        <header className="rewind-header">
          <h2 id={title}>Rewind match</h2>
          <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>Close</button>
        </header>
        {problem && <p role="alert" className="error-banner">{problem}</p>}
        {proposal && (active || ["complete", "declined", "failed"].includes(proposal.status)) && <section className="rewind-vote">
          <div className="rewind-proposal-heading">
            <strong>{boundary(proposal.target)}</strong>
            <span>{distance(proposal.from_turn, proposal.target.turn)}</span>
          </div>
          <p>{targetDetail(proposal.target)} · Proposed by {proposal.voters.find(({ seat: who }) => who === proposal.proposer)?.name ?? "Seat " + proposal.proposer}</p>
          <ul aria-label="Human votes">
            {proposal.voters.map(({ seat: who, name }) => <li key={who}>
              <span>Seat {who} · {name}</span>
              <strong>{proposal.votes[who] === true ? "Approved" : proposal.votes[who] === false ? "Declined" : "Waiting"}</strong>
            </li>)}
          </ul>
          {pending && <p role="status">{approveCount} of {proposal.voters.length} human players approved.</p>}
          {applying && <p role="status">{proposal.status === "freezing" ? "Pausing the table…" : "Restoring the verified checkpoint…"}</p>}
          {proposal.status === "complete" && <p role="status">Match rewound to the chosen decision.</p>}
          {proposal.status === "declined" && <p role="status">Rewind declined. Resume to continue the current game.</p>}
          {proposal.status === "failed" && <p role="status">The rewind could not be applied. The table keeps its previous checkpoint.</p>}
          {pending && <div className="rewind-actions">
            <button type="button" disabled={sending || voted && !readyToApply} onClick={() => void vote(true)}>
              {readyToApply ? "Apply rewind" : "Approve rewind"}
            </button>
            <button type="button" className="secondary-button" disabled={sending}
              onClick={() => void vote(false)}>{proposal.proposer === seat ? "Cancel proposal" : "Decline"}</button>
          </div>}
        </section>}
        {!active && !waitingForStream && !recovering && <section className="rewind-picker">
          {!options && !problem && <p role="status">Loading saved decisions…</p>}
          {options && !options.enabled && <p>Rewind is available to players in matches with multiple human seats.</p>}
          {options?.enabled && <>
            <p>A proposal pauses play. Every human player still in the match must approve.</p>
            <div className="rewind-filters" role="group" aria-label="Rewind timeline">
              {([["turn", "Turn starts"], ["decision", "All decisions"], ["resolution", "Resolutions"]] as const).map(([value, label]) =>
                <button type="button" key={value} className="secondary-button" aria-pressed={mode === value}
                  onClick={() => setMode(value)}>{label}</button>)}
              {stale && <button type="button" className="link-button" onClick={refresh}>Refresh timeline</button>}
            </div>
            {visible.length > 0 ? <ul className="rewind-targets">
              {visible.map((target) => <li key={target.command}>
                <button type="button" className="secondary-button" aria-pressed={selected?.command === target.command}
                  onClick={() => setSelection(target.command)}>
                  <strong>{boundary(target)}</strong><span>{targetDetail(target)}</span>
                </button>
              </li>)}
            </ul> : <p>No matching checkpoints on this page.</p>}
            {(offset > 0 || options.targets.length === 60) && <div className="rewind-actions">
              <button type="button" className="secondary-button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 60))}>More recent</button>
              <button type="button" className="secondary-button" disabled={options.targets.length < 60} onClick={() => setOffset(offset + 60)}>Earlier</button>
            </div>}
            {selected && <div className="rewind-confirmation">
              <div><strong>{distance(options.turn ?? 0, selected.turn)}</strong><span>{boundary(selected)} · {targetDetail(selected)}</span></div>
              <button type="button" disabled={stale || sending} onClick={() => void submit(selected)}>Propose rewind</button>
            </div>}
          </>}
        </section>}
        {(waitingForStream || recovering && !active) && <p role="status">Opening the rewind vote…</p>}
      </>}
    </dialog>, document.body)}
  </>;
}
