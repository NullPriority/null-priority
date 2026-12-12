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

export function SpectatorDecisionStatus({ pendingPrincipals }: { pendingPrincipals: readonly string[] }) {
  const seats = pendingPrincipals.flatMap((principal) => {
    const seat = principal.startsWith("pilot:") ? tableSeat(principal.slice("pilot:".length)) : undefined;
    return seat ? [`Seat ${seat}`] : [];
  });
  return <div className="waiting-decision">
    <span className="status-dot muted" aria-hidden="true" />
    <div>
      <strong>Watching the table</strong>
      <p>{seats.length ? `Waiting for ${seatList.format(seats)} to act.` : "Waiting for the next move."}</p>
    </div>
  </div>;
}
