import { useMemo } from "react";
import type { EditableDeckEntry } from "./api";

import { reference, normalize } from "./deckComboReference";

export function DeckComboPanel({ entries }: { entries: EditableDeckEntry[] }) {
  const matches = useMemo(() => {
    const names = new Set(entries.filter(({ board, quantity }) =>
      (board === "commander" || board === "mainboard") && quantity > 0).map(({ name }) => normalize(name)));
    return reference.filter(({ cards }) => cards.every((name) => names.has(normalize(name))));
  }, [entries]);
  return <section className="deck-primer-panel deck-combo-panel" aria-label="Known combo matches">
    <h3>Known combo matches</h3>
    {matches.length ? <div className="deck-combo-matches">
      {matches.map(({ id, cards, setup, result, followThrough }) => <details key={id}>
        <summary>{cards.join(" + ")}</summary>
        <dl><div><dt>Setup</dt><dd>{setup}</dd></div><div><dt>Result</dt><dd>{result}</dd></div>
          <div><dt>How to finish</dt><dd>{followThrough}</dd></div></dl>
        <a href={"https://commanderspellbook.com/combo/" + id + "/"} target="_blank" rel="noreferrer">Commander Spellbook line</a>
      </details>)}
    </div> : <p>No match in the built-in reference set.</p>}
    <small>Matches check the commander and mainboard against a curated reference set. Use the setup requirements to test a match for your list.</small>
  </section>;
}
