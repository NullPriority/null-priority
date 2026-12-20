import { useState } from "react";
import { collectionOf, RoomDeckPicker, type RoomLibrary } from "./RoomDeckPicker";
import { savedDeckOptionLabel } from "./deckOptionLabel";

export function CodexDeckAssignments({ library, targets, deckIds, names, replaceable, meridian, expanded, busy, onChoose }: {
  library: RoomLibrary;
  targets: string[];
  deckIds: Record<string, string>;
  names: Record<string, string>;
  replaceable: boolean;
  meridian: boolean;
  expanded: boolean;
  busy: boolean;
  onChoose: (target: string, id: string, name?: string) => void;
}) {
  const { saved: savedDecks } = library;
  const [browseSeat, setBrowseSeat] = useState(savedDecks.length ? "" : targets[0]);
  const browsing = targets.includes(browseSeat);
  return <>
    {replaceable && <p>Players can take over Codex seats with saved decks. Other deck choices reserve the seat for Codex.</p>}
    <div className="codex-batch-decks">
      {targets.map(target => <div key={target}>
        <label>Seat {target} deck
          <select value={deckIds[target] ?? ""} onChange={event => {
            const id = event.target.value;
            onChoose(target, id);
          }}>
            <option value="" disabled>Choose a deck</option>
            {deckIds[target] && collectionOf(deckIds[target]) !== "saved" &&
              <option value={deckIds[target]}>{names[deckIds[target]]}</option>}
            {savedDecks.map(deck => <option value={deck.id} key={deck.id}>{meridian ? savedDeckOptionLabel(deck) : deck.name}</option>)}
          </select>
        </label>
        <button type="button" className="secondary-button" aria-expanded={browseSeat === target}
          aria-label={`Browse decks for seat ${target}`} onClick={() => setBrowseSeat(browseSeat === target ? "" : target)}>
          {browseSeat === target ? "Close" : "Browse"}
        </button>
      </div>)}
    </div>
    {browsing && expanded && <>
      <strong>Choose a deck for seat {browseSeat}</strong>
      <RoomDeckPicker key={browseSeat} library={library} selectedId="" busy={busy} meridian={meridian}
        onChoose={(id, name) => {
          if (!id) return;
          onChoose(browseSeat, id, name);
          setBrowseSeat("");
        }} />
    </>}
  </>;
}
