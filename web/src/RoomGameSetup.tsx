import { useState } from "react";
import type { Room, Seat, StartingPlayer } from "./api";
import { tableSeat } from "./SeatLabel";
import { worldIds, worlds } from "./tabletop/scene/worlds";

export function RoomCoverage({ room }: { room: Room }) {
  const submitted = room.seats.filter(seat => seat.deck);
  const incomplete = submitted.filter(seat => seat.deck?.coverage_complete === false);
  const pending = submitted.filter(seat => seat.deck?.coverage_complete === undefined);
  if (room.status !== "open" || !submitted.length) return null;
  return <div className="room-coverage" role="status">
    <strong>{submitted.length - incomplete.length - pending.length} of {submitted.length} submitted decks have full card coverage</strong>
    {incomplete.length > 0 && <span>Missing coverage · {incomplete.map(s => "Seat " + s.seat).join(", ")}</span>}
    {pending.length > 0 && <span>Coverage unverified · {pending.map(s => "Seat " + s.seat).join(", ")}</span>}
  </div>;
}

export function RoomGameSetup({ room, meridian, busy, occupiedSeats, readyCount, startBusy, startHold, onStart, selectTableMap }: {
  room: Room;
  meridian: boolean;
  busy: boolean;
  occupiedSeats: Seat[];
  readyCount: number;
  startBusy: boolean;
  startHold: string;
  onStart: (seat: StartingPlayer, life?: number, useReviewedCardData?: boolean) => Promise<void>;
  selectTableMap: (value: string) => Promise<void>;
}) {
  const [firstPlayer, setFirstPlayer] = useState<StartingPlayer>("random");
  const [startingLifeInput, setStartingLifeInput] = useState("");
  const minimumPlayers = room.seat_count === 2 ? 2 : 3;
  const enoughPlayers = occupiedSeats.length >= minimumPlayers;
  const requiredDeckCount = Math.max(minimumPlayers, occupiedSeats.length);
  const allReady = readyCount === requiredDeckCount;
  const allDecksSubmitted = enoughPlayers && occupiedSeats.every((seat) => seat.deck !== null);
  const startingSeat = occupiedSeats.some((seat) => seat.seat === firstPlayer) ? firstPlayer : "random";
  const startingLife = startingLifeInput === "" ? undefined : Number(startingLifeInput);
  const invalidStartingLife = startingLife !== undefined && (!Number.isSafeInteger(startingLife) || startingLife < 1);
  const tableMap = meridian && room.status === "open" && <label>Table map
    <select aria-label="Table map" disabled={busy} value={room.table_map ?? ""}
      onChange={event => void selectTableMap(event.currentTarget.value)}>
      <option value="">Player preferences</option>
      {worldIds.map(id => <option key={id} value={id}>{worlds[id].name}</option>)}
      <option value="quiet">Quiet felt</option>
    </select>
  </label>;
  return (
    <div className="start-bar">
      {meridian && <h2>Game setup</h2>}
      <div className="readiness-copy">
        <strong>{readyCount} of {requiredDeckCount} decks ready</strong>
        <span role={startHold ? "status" : undefined}>{startHold || (allReady ? "You can start the game."
          : !enoughPlayers ? `At least ${minimumPlayers} players must join.`
          : allDecksSubmitted ? room.needs_deck_repair ? "A player needs to replace unsupported cards." : "A submitted deck needs review before play."
          : "Each seated player needs to submit a deck.")}</span>
      </div>
      <div className="readiness-meter" aria-hidden="true"><span style={{ width: `${readyCount / requiredDeckCount * 100}%` }} /></div>
      {meridian && <RoomCoverage room={room} />}
      <div className="room-start-actions">
        {tableMap}
        <label>Starting player
          <select value={startingSeat} disabled={busy} onChange={(event) => setFirstPlayer(tableSeat(event.target.value) ?? "random")}>
            <option value="random">Random</option>
            {occupiedSeats.map((seat) => <option key={seat.seat} value={seat.seat}>Seat {seat.seat} · {seat.display_name}</option>)}
          </select>
        </label>
        <span title={startHold || undefined} tabIndex={startHold ? 0 : undefined} aria-label={startHold || undefined}>
          <button data-testid="start-game" title={startHold || undefined} disabled={startBusy || invalidStartingLife || !allReady} onClick={() => void onStart(startingSeat, startingLife)}>{room.seat_count === 2 ? "Start duel" : "Start game"}</button>
        </span>
      </div>
      <details className="advanced-start-settings">
        <summary>Advanced settings</summary>
        <label>Starting life per player
          <input type="number" min={1} max={Number.MAX_SAFE_INTEGER} step={1} placeholder="40"
            value={startingLifeInput} disabled={busy} aria-invalid={invalidStartingLife || undefined}
            aria-describedby={invalidStartingLife ? "starting-life-error" : undefined}
            onChange={(event) => setStartingLifeInput(event.target.value)} />
        </label>
        {invalidStartingLife && <small id="starting-life-error" role="alert">Enter a valid whole number greater than zero.</small>}
      </details>
      {allDecksSubmitted && !allReady && !room.needs_deck_repair && <details className="reviewed-rules-action">
        <summary>Use earlier card data</summary>
        <div>
          <p>Start this match using one retained version of the card data for the whole table. Every submitted deck must pass its checks with that version.</p>
          <button type="button" className="quiet-button" title={startHold || undefined} disabled={startBusy || invalidStartingLife} onClick={() => void onStart(startingSeat, startingLife, true)}>
            {busy ? "Checking decks…" : "Start with earlier card data"}
          </button>
        </div>
      </details>}
    </div>
  );
}
