import type { DeckTileData, PreconReadiness } from "../api";
import { savedDeckOptionLabel } from "../deckOptionLabel";
import { preconReadinessDetail, preconReadinessLabel } from "../preconFilters";
import { DeckArt } from "./DeckArt";

export function compactReadinessBadge(readiness: PreconReadiness): string {
  if (readiness.status === "ready") return "Fully covered";
  if (readiness.status === "unresolved") return "Unresolved";
  if (readiness.status === "unsupported") return "Needs rules";
  if (readiness.affected_card_count === 1) return "1 needs review";
  if (readiness.affected_card_count > 0) return readiness.affected_card_count + " need review";
  return "Partial";
}

/** A selectable deck in the room picker, direct duel or multiplayer demo. */
export function DeckChoice({ deck, selected, busy = false, choose, strategy, heading }: {
  deck: DeckTileData; selected: boolean; busy?: boolean;
  choose: (id: string) => void; strategy?: string; heading?: string;
}) {
  const { readiness, bracket, creator } = deck;
  const subtitle = strategy ?? deck.commanders?.join(" · ");
  const tooltip = readiness?.status === "unsupported" ? "Full card coverage could not be verified." : readiness
    ? deck.name + " — " + preconReadinessLabel(readiness.status) + " · " + preconReadinessDetail(readiness)
    : savedDeckOptionLabel(deck);
  return <button type="button" className="room-deck-choice" aria-pressed={selected} title={tooltip}
    disabled={busy} onClick={() => choose(deck.id)} data-deck-choice="">
    <DeckArt faces={deck.commander_art} />
    {readiness ? <span className={`precon-readiness-badge precon-readiness-${readiness.status}`}
      title={tooltip}>{compactReadinessBadge(readiness)}</span>
      : bracket && <span className="deck-choice-bracket" title={"Bracket " + bracket} aria-label={"Bracket " + bracket}>B{bracket}</span>}
    {selected && <span className="deck-choice-check" aria-hidden="true">✓</span>}
    <span className="deck-choice-copy">
      <strong>{heading || deck.name}</strong>
      {subtitle && <small>{subtitle}</small>}
      {creator && !deck.id.startsWith("precon:") && <span>{creator}</span>}
    </span>
  </button>;
}
