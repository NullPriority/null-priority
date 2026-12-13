import { tableSeat } from "./SeatLabel";
import "./spectator-view.css";

const seatList = new Intl.ListFormat("en", { style: "long", type: "conjunction" });

export function SpectatorBoardView({ seats, followedSeat, onFollowSeat }: {
  seats: readonly string[];
  followedSeat: string;
  onFollowSeat: (seat: string) => void;
}) {
  if (seats.length < 2) return null;
  return <label className="spectator-board-view">
    <span>Board view</span>
    <select aria-label="Board view" value={followedSeat} onChange={(event) => onFollowSeat(event.target.value)}>
      <option value="">Full table</option>
      {seats.map((seat) => <option value={seat} key={seat}>Follow Seat {seat}</option>)}
    </select>
  </label>;
}

function waitingFor(pendingPrincipals: readonly string[]) {
  return pendingPrincipals.flatMap((principal) => {
    const seat = principal.startsWith("pilot:") ? tableSeat(principal.slice("pilot:".length)) : undefined;
    return seat ? [`Seat ${seat}`] : [];
  });
}

export function WatchStatus({ pendingPrincipals, replaying }: { pendingPrincipals: readonly string[]; replaying: boolean }) {
  const waiting = waitingFor(pendingPrincipals);
  return <div className="meridian-watch-status" data-testid="watch-mode">
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M2 12 Q12 -3 22 12 Q12 27 2 12 Z" /><circle cx="12" cy="12" r="3.1" />
    </svg>
    <strong>Watching</strong>
    <span role="status">{replaying ? "Loop playback" : waiting.length ? "Waiting for " + seatList.format(waiting) : "Public view"}</span>
  </div>;
}

export function SpectatorDecisionStatus({ pendingPrincipals }: { pendingPrincipals: readonly string[] }) {
  const seats = waitingFor(pendingPrincipals);
  return <div className="waiting-decision">
    <span className="status-dot muted" aria-hidden="true" />
    <div>
      <strong>Watching the table</strong>
      <p>{seats.length ? `Waiting for ${seatList.format(seats)} to act.` : "Waiting for the next move."}</p>
    </div>
  </div>;
}
