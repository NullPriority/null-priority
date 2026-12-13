import { useEffect, useRef, useState } from "react";
import { api, type CatalogDeckCard, type DeckBoard } from "./api";
import { useArtworkPreload } from "./cardArtworkPreload";
import { cardImageUrl } from "./CardSurface";
import { CardSearchField, CardSearchFields } from "./CardSearchFields";
import { catalogCache } from "./catalogCache";
import { ManaText } from "./ManaText";
import "./deck-card-search.css";

type Search = { query: string; cards?: CatalogDeckCard[]; error?: string };
const queries = catalogCache<CatalogDeckCard[]>(48);

function thumbnail(card: CatalogDeckCard) {
  return cardImageUrl({ n: card.name, cid: card.cid }, "small");
}

type PickerProps = { boards: Record<DeckBoard, string>; onAdd: (card: CatalogDeckCard, board: DeckBoard) => void;
  inDeck?: (card: CatalogDeckCard, board: DeckBoard) => boolean;
  practiceCatalog?: readonly CatalogDeckCard[] }
  | { onChoose: (card: CatalogDeckCard) => void; disabled?: boolean };

export function DeckCardSearch(props: PickerProps) {
  const boardPicker = "boards" in props;
  const catalog = boardPicker && props.practiceCatalog;
  const disabled = !boardPicker && props.disabled;
  const [text, setText] = useState("");
  const [board, setBoard] = useState<DeckBoard>("mainboard");
  const [search, setSearch] = useState<Search>();
  const [cursor, setCursor] = useState({ query: "", index: -1 });
  const input = useRef<HTMLInputElement>(null);
  const choices = useRef<HTMLUListElement>(null);
  const query = text.trim().toLowerCase();
  const hit = query.length < 2 ? undefined : catalog
    ? catalog.filter((card) => card.name.toLowerCase().includes(query)) : queries.get(query);
  const result = hit ? { query, cards: hit } : search?.query === query ? search : undefined;
  const active = cursor.query === query ? cursor.index : -1;
  useArtworkPreload(result?.cards?.slice(0, 8).map(thumbnail) ?? [], "nearby");

  useEffect(() => {
    if (catalog || query.length < 2 || queries.get(query)) return;
    let current = true;
    const timer = window.setTimeout(() => {
      void queries.load(query, () => api.searchDeckCards(query).then(({ cards }) => cards)).then((cards) => {
        if (current) setSearch({ query, cards });
      }).catch((caught) => {
        if (current) setSearch({ query, error: caught instanceof Error ? caught.message : "Card search is unavailable." });
      });
    }, 55);
    return () => { current = false; window.clearTimeout(timer); };
  }, [query, catalog]);

  function add(card: CatalogDeckCard) {
    if (boardPicker) props.onAdd(card, board);
    else props.onChoose(card);
    setText("");
    input.current?.focus();
  }

  return <section className="deck-catalog-search" aria-label={boardPicker ? "Find and add cards" : "Choose a source card"}>
    <CardSearchFields className="deck-catalog-fields">
      <CardSearchField label={boardPicker ? "Find a card" : "Find a source card"}
        ref={input} data-deck-catalog-search value={text} disabled={disabled} onQueryChange={setText}
        maxLength={200} placeholder="Card name or alternate face"
        onKeyDown={(event) => {
          const cards = result?.cards;
          if (event.key === "Escape" && text) {
            event.preventDefault();
            setText("");
          }
          if (!cards?.length || event.nativeEvent.isComposing) return;
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            const index = Math.max(0, Math.min(cards.length - 1, active + (event.key === "ArrowDown" ? 1 : -1)));
            setCursor({ query, index });
            choices.current?.children[index]?.scrollIntoView({ block: "nearest" });
          }
          if (event.key === "Enter" && cards[Math.max(0, active)]) {
            event.preventDefault();
            add(cards[Math.max(0, active)]);
          }
        }} />
      {boardPicker && <label>Add to section<select value={board} onChange={(event) => setBoard(event.target.value as DeckBoard)}>
        {Object.entries(props.boards).map(([id, title]) => <option key={id} value={id}>{title}</option>)}
      </select></label>}
    </CardSearchFields>
    {query.length >= 2 && !result && <small role="status">Searching catalog…</small>}
    {result?.error && <small role="alert">{result.error}</small>}
    {result?.cards && (result.cards.length ? <ul ref={choices} className="deck-catalog-results" aria-label="Matching cards">
      {result.cards.map((card, index) => {
        const src = thumbnail(card);
        const existing = boardPicker && props.inDeck?.(card, board);
        return <li key={card.cid || card.name}>
        <button type="button" className="secondary-button" data-keyboard-current={active === index || undefined}
          disabled={disabled} aria-label={existing ? `View ${card.name} in deck` : boardPicker ? `Add ${card.name} to ${props.boards[board]}` : "Use " + card.name + " as source"}
          onClick={() => add(card)}>
          <span className="deck-result-thumbnail" aria-hidden="true">{src && <img src={src}
            alt="" loading="lazy" decoding="async" onError={({ currentTarget }) => { currentTarget.hidden = true; }} />}</span>
          <span className="deck-result-name"><strong>{card.name}</strong><small>{card.type_line}</small></span>
          {card.mana_cost && <ManaText text={card.mana_cost} className="mana-cost" />}
          <span aria-hidden="true" className="deck-result-action">{existing ? "In deck · View" : boardPicker ? "+" : "Use card"}</span>
        </button>
      </li>; })}
    </ul> : <small role="status">No cards match.</small>)}
  </section>;
}
