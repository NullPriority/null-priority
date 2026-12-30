import { useRef, useState } from "react";
import type { Room, Seat, StartingPlayer } from "./api";
import { tableSeat } from "./SeatLabel";
import { worldFor, worldIds, worlds } from "./tabletop/scene/worlds";

const maps = [
  { id: "", name: "Shared random map" },
  ...worldIds.map(id => ({ id, name: worlds[id].name })),
  { id: "quiet", name: "Quiet felt" },
];

function MapPreview({ id }: { id: string }) {
  return <span className="table-map-art" aria-hidden="true">
    {(id ? [id] : ["forge", "tide", "grove", "rose"]).map(key =>
      <img key={key} alt="" src={"/assets/table-previews/" + key + ".webp"} decoding="async" />)}
  </span>;
}

export function TableMapPicker({ value, busy, choose, roomId }: {
  value: string; busy: boolean; choose: (id: string) => Promise<void> | void; roomId?: string;
}) {
  const selected = roomId && !value ? worldFor(roomId, "random") : undefined;
  const dialog = useRef<HTMLDialogElement>(null);
  const [opened, setOpened] = useState(false);
  return <div className="table-map-picker">
    <label>Table map
      <select aria-label="Table map" disabled={busy} value={value}
        onChange={event => void choose(event.currentTarget.value)}>
        {maps.map(({ id, name }) => <option key={id} value={id}>{!id && selected ? worlds[selected].name + " · Random" : name}</option>)}
      </select>
    </label>
    <button type="button" className="table-map-browse" aria-haspopup="dialog" disabled={busy}
      aria-label="Browse table maps" onClick={() => {
        setOpened(true);
        dialog.current?.showModal();
        requestAnimationFrame(() => dialog.current?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus());
      }}>
      <MapPreview id={selected ?? value} />
      <span>Browse</span>
    </button>
    <dialog ref={dialog} aria-label="Choose a table map" className="table-map-gallery"
      onClose={() => setOpened(false)}>
      <header><h2>Choose a table map</h2>
        <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>Close</button>
      </header>
      <div className="table-map-grid">
        {opened && maps.map(({ id, name }) => <button type="button" key={id} disabled={busy}
          aria-pressed={value === id} onClick={() => {
            dialog.current?.close();
            if (id !== value) void choose(id);
          }}>
          <MapPreview id={id} />
          <span>{name}</span>
        </button>)}
      </div>
    </dialog>
  </div>;
}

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

export function RoomGameSetup({ room, meridian, busy, occupiedSeats, readyCount, startBusy, startHold, onStart, selectTableMap, nativeMatches }: {
  room: Room;
  meridian: boolean;
  busy: boolean;
  occupiedSeats: Seat[];
  readyCount: number;
  startBusy: boolean;
  startHold: string;
  onStart: (seat: StartingPlayer, life?: number, useReviewedCardData?: boolean, useNative?: boolean) => Promise<void>;
  selectTableMap: (value: string) => Promise<void>;
  nativeMatches?: boolean;
}) {
  const [firstPlayer, setFirstPlayer] = useState<StartingPlayer>("random");
  const [startingLifeInput, setStartingLifeInput] = useState("");
  const [nativeSelected, setNativeSelected] = useState(false);
  const minimumPlayers = room.seat_count === 2 ? 2 : 3;
  const enoughPlayers = occupiedSeats.length >= minimumPlayers;
  const requiredDeckCount = Math.max(minimumPlayers, occupiedSeats.length);
  const allReady = readyCount === requiredDeckCount;
  const allDecksSubmitted = enoughPlayers && occupiedSeats.every((seat) => seat.deck !== null);
  const startingSeat = occupiedSeats.some((seat) => seat.seat === firstPlayer) ? firstPlayer : "random";
  const startingLife = startingLifeInput === "" ? undefined : Number(startingLifeInput);
  const invalidStartingLife = startingLife !== undefined && (!Number.isSafeInteger(startingLife) || startingLife < 1);
  const canSelectNative = nativeMatches && (occupiedSeats.length === 2 || occupiedSeats.length === 4);
  const useNative = Boolean(canSelectNative && nativeSelected);
  const tableMap = meridian && room.status === "open" &&
    <TableMapPicker roomId={room.room_id} value={room.table_map ?? ""} busy={busy} choose={selectTableMap} />;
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
          <button data-testid="start-game" title={startHold || undefined} disabled={startBusy || invalidStartingLife || !allReady} onClick={() => void onStart(startingSeat, startingLife, false, useNative)}>{room.seat_count === 2 ? "Start duel" : "Start game"}</button>
        </span>
      </div>
      {nativeMatches && <div className="advanced-start-settings">
        <label>
          <input type="checkbox" checked={useNative} disabled={startBusy || !canSelectNative}
            aria-describedby="native-match-profile" onChange={event => setNativeSelected(event.target.checked)} />
          Experimental native rules
        </label>
        <small id="native-match-profile">
          Two or four players, manual priority, and decks covered by the native card pack. Local AI uses the native strategy.
        </small>
      </div>}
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
