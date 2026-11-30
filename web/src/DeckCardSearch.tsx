import { useEffect, useRef, useState } from "react";
import { api, type CatalogDeckCard, type DeckBoard } from "./api";
import { ManaText } from "./ManaText";

type Search = { query: string; cards?: CatalogDeckCard[]; error?: string };

export function DeckCardSearch({ boards, onAdd }: {
  boards: Record<DeckBoard, string>;
  onAdd: (card: CatalogDeckCard, board: DeckBoard) => void;
}) {
  const [text, setText] = useState("");
  const [board, setBoard] = useState<DeckBoard>("mainboard");
  const [search, setSearch] = useState<Search>();
  const input = useRef<HTMLInputElement>(null);
  const query = text.trim();
  const result = search?.query === query ? search : undefined;
  useEffect(() => {
    if (query.length < 2) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void api.searchDeckCards(query, controller.signal).then(({ cards }) => {
        if (!controller.signal.aborted) setSearch({ query, cards });
      }).catch((caught) => {
        if (!controller.signal.aborted) setSearch({ query,
          error: caught instanceof Error ? caught.message : "Card search is unavailable." });
      });
    }, 150);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query]);

  function add(card: CatalogDeckCard) {
    onAdd(card, board);
    setText("");
    input.current?.focus();
  }

  return <section className="deck-catalog-search" aria-label="Find and add cards">
    <div className="deck-catalog-fields">
      <label>Find a card<input ref={input} type="search" value={text} onChange={(event) => setText(event.target.value)}
        maxLength={200} autoComplete="off" placeholder="Card name or alternate face"
        onKeyDown={(event) => {
          if (event.key === "Enter" && result?.cards?.[0]) {
            event.preventDefault();
            add(result.cards[0]);
          }
        }} /></label>
      <label>Add to section<select value={board} onChange={(event) => setBoard(event.target.value as DeckBoard)}>
        {Object.entries(boards).map(([id, title]) => <option key={id} value={id}>{title}</option>)}
      </select></label>
    </div>
    {query.length >= 2 && !result && <small role="status">Searching catalog…</small>}
    {result?.error && <small role="alert">{result.error}</small>}
    {result?.cards && (result.cards.length ? <ul className="deck-catalog-results" aria-label="Matching cards">
      {result.cards.map((card) => <li key={card.cid}>
        <button type="button" className="secondary-button" aria-label={`Add ${card.name} to ${boards[board]}`}
          onClick={() => add(card)}>
          <span><strong>{card.name}</strong><small>{card.type_line}</small></span>
          {card.mana_cost && <ManaText text={card.mana_cost} className="mana-cost" />}
          <span aria-hidden="true" className="deck-result-plus">+</span>
        </button>
      </li>)}
    </ul> : <small role="status">No cards match.</small>)}
  </section>;
}
