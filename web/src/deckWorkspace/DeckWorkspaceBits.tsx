import { useState } from "react";
import type { SavedDeck } from "../api";
import { DeckAppearance } from "../tabletop/DeckStyleStudio";

export function InlineDeckStyle({ deck, guest, name }: { deck: string; guest: string; name: string }) {
  const [opened, setOpened] = useState(false);
  return <details className="deck-inline-style" onToggle={event => setOpened(event.currentTarget.open)}>
    <summary>Deck style</summary>
    {opened && <DeckAppearance embedded deck={deck} name={name} guest={guest} />}
  </details>;
}

export function DeckActivity({ deck }: { deck: SavedDeck }) {
  const counters = [
    [deck.like_count ?? 0, "like"],
    [deck.follower_count ?? 0, "follower"],
    [deck.viewer_count ?? 0, "unique viewer"],
  ] as const;
  return <ul className="deck-activity" aria-label="Deck activity">
    {counters.map(([count, label]) => <li key={label}><strong>{count.toLocaleString()}</strong> {label}{count === 1 ? "" : "s"}</li>)}
  </ul>;
}
