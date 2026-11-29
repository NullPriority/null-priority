import { useEffect, useState } from "react";
import { api, type EditableDeckEntry, type SavedDeck, type WorkspaceDeck } from "./api";
import { DeckEntryChanges } from "./DeckWorkspaceImport";

export function DeckWorkspaceComparison({ currentId, entries, savedDecks }: {
  currentId: string;
  entries: EditableDeckEntry[];
  savedDecks: SavedDeck[];
}) {
  const candidates = savedDecks.filter((deck) => deck.draft && deck.id !== currentId);
  const [selected, setSelected] = useState("");
  const [result, setResult] = useState<{ id: string; deck?: WorkspaceDeck; error?: string }>();
  const selection = candidates.find((candidate) => candidate.id === selected)?.id;
  const comparison = selection && result?.id === selection ? result : undefined;

  useEffect(() => {
    if (!selection) return;
    let current = true;
    void api.savedDeck(selection).then(({ deck }) => {
      if (current) setResult({ id: selection, deck });
    }).catch((caught) => {
      if (current) setResult({
        id: selection,
        error: caught instanceof Error ? caught.message : "Could not open the saved draft.",
      });
    });
    return () => { current = false; };
  }, [selection]);

  if (!candidates.length) return null;
  return <details className="deck-workspace-comparison">
    <summary>Compare saved drafts</summary>
    <section aria-label="Saved draft comparison">
      <label>Compare with<select value={selection ?? ""} onChange={(event) => {
        setResult(undefined);
        setSelected(event.target.value);
      }}>
        <option value="">Choose a saved draft</option>
        {candidates.map((deck) => <option key={deck.id} value={deck.id}>
          {deck.name} · revision {deck.draft?.revision}
        </option>)}
      </select></label>
      {selection && !comparison && <p role="status">Opening saved draft…</p>}
      {comparison?.error && <p role="alert">{comparison.error}</p>}
      {comparison?.deck && <>
        <h3>Changes from the current draft</h3>
        <DeckEntryChanges current={entries} incoming={comparison.deck.entries} label="Saved draft differences"
          emptyMessage="These drafts have the same entries." />
      </>}
    </section>
  </details>;
}
