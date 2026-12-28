import type { DeckTileData, PublicDeckSummary, SavedDeck } from "../api";
import { cardImageUrl } from "../CardSurface";
import { queueArtwork } from "../cardArtworkPreload";
import { assessBracket } from "../commanderBracket";
import { bracketLabel, deckFormatLabel } from "../DeckWorkspace";

export function DeckTile({ deck, path, selected, prepare, showWorkspace, saved }: {
  saved?: SavedDeck;
  deck: DeckTileData & { like_count?: number; publication_kind?: PublicDeckSummary["publication_kind"] };
  path: string;
  selected: boolean;
  prepare?: () => void;
  showWorkspace: () => void;
}) {
  const check = saved?.game_changers?.length && (!deck.format || deck.format === "commander")
    ? assessBracket(saved.game_changers.map(card => ({ ...card, board: "mainboard" }))) : undefined;
  const warn = check && (!deck.bracket || deck.bracket < check.minimum);
  function warm() {
    queueArtwork((deck.commander_art ?? []).map(({ cid, name }) => cardImageUrl({ n: name, cid }, "art_crop")), "intent");
    prepare?.();
  }
  return <a className="deck-rail-tile" href={path} aria-current={selected ? "page" : undefined}
    title={[deck.name, ...deck.commanders].join(" · ")}
    onFocus={warm} onPointerEnter={warm} onClick={showWorkspace}>
    <div className="deck-rail-art" aria-hidden="true">
      {deck.commander_art?.map(({ cid, name }) => <img key={cid} alt="" loading="lazy"
        src={cardImageUrl({ n: name, cid }, "art_crop")} onError={(event) => { event.currentTarget.hidden = true; }} />)}
    </div>
    {saved && <div className="deck-tile-meta">
      <span>{saved.public ? "Public" : "Private"}</span>
      {saved.draft && <span>Rev. {saved.draft.revision}</span>}
    </div>}
    <div className="deck-rail-tile-copy">
      <span className="deck-rail-bracket">{deckFormatLabel(deck.format)}{deck.bracket && (!deck.format || deck.format === "commander")
        ? " · " + bracketLabel(deck.bracket) : ""}</span>
      {warn && <span className="saved-bracket-flag">
        {deck.bracket ? "Review" : "Consider"} {check.minimum}{check.minimum < 5 ? "+" : ""} · {check.fastCount && (check.total <= 3 || check.fastCount > 3)
          ? check.fastCount + " fast mana" : check.total + " Game Changer" + (check.total === 1 ? "" : "s")}
      </span>}
      <strong>{deck.name}</strong>
      {!saved && deck.like_count !== undefined && <span className="deck-like-count">
        ♥ {deck.like_count} {deck.like_count === 1 ? "like" : "likes"}
      </span>}
      {deck.commanders.length > 0 && <span className="deck-rail-commander">{deck.commanders.join(" · ")}</span>}
      {deck.creator && <span className="deck-rail-creator">{deck.creator}</span>}
      {deck.publication_kind && <span className="deck-rail-publication">
        {deck.publication_kind === "curated" ? "Curated list" : "Challenge list"}
      </span>}
    </div>
  </a>;
}
