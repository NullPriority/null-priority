import { useEffect, useState } from "react";
import { api, type EditableDeckEntry, type SavedDeck, type WorkspaceDeck } from "./api";
import { DeckRevisionLegality } from "./DeckRevisionLegality";
import { DeckEntryChanges } from "./DeckWorkspaceImport";

const previousChoice = "previous-revision";
type ComparisonDecks = { deck: WorkspaceDeck; currentEntries?: EditableDeckEntry[] };

export function DeckWorkspaceComparison({ current, entries, savedDecks }: {
  current: SavedDeck;
  entries: EditableDeckEntry[];
  savedDecks: SavedDeck[];
}) {
  const candidates = savedDecks.filter((deck) => deck.draft && deck.id !== current.id);
  const previousRevision = current.draft?.previous_id && current.draft.revision > 1
    ? current.draft.revision - 1 : null;
  const [selected, setSelected] = useState("");
  const [result, setResult] = useState<{ id: string; decks?: ComparisonDecks; error?: string }>();
  const comparingPrevious = selected === previousChoice && previousRevision !== null;
  const selection = comparingPrevious ? previousChoice : candidates.find((candidate) => candidate.id === selected)?.id;
  const comparison = selection && result?.id === selection ? result : undefined;

  useEffect(() => {
    if (!selection) return;
    const controller = new AbortController();
    const reading = selection === previousChoice
      ? api.previousDeckRevision(current.id, controller.signal).then((snapshots) => snapshots.previous === null
        ? null : { deck: snapshots.previous.deck, currentEntries: snapshots.current.deck.entries })
      : api.savedDeck(selection, controller.signal).then(({ deck }) => ({ deck }));
    void reading.then((decks) => {
      if (controller.signal.aborted) return;
      if (decks) setResult({ id: selection, decks });
      else setResult({ id: selection, error: "The previous revision is unavailable." });
    }).catch((caught) => {
      if (!controller.signal.aborted) setResult({
        id: selection,
        error: caught instanceof Error ? caught.message : "Could not open the saved draft.",
      });
    });
    return () => controller.abort();
  }, [selection, current.id]);

  const matched = comparison?.decks;
  return <details className="deck-workspace-comparison">
    <summary>Compare saved drafts</summary>
    <section aria-label="Saved draft comparison">
      {previousRevision === null && <p>This draft has no previous saved revision.</p>}
      {(previousRevision !== null || candidates.length > 0) && <label>Compare with
        <select value={selection ?? ""} onChange={(event) => {
          setResult(undefined);
          setSelected(event.target.value);
        }}>
          <option value="">Choose a saved draft</option>
          {previousRevision !== null && <option value={previousChoice}>Previous revision ({previousRevision})</option>}
          {candidates.map((deck) => <option key={deck.id} value={deck.id}>
            {deck.name} · revision {deck.draft?.revision}
          </option>)}
        </select>
      </label>}
      {selection && !comparison && <p role="status">Opening saved draft…</p>}
      {comparison?.error && <p role="alert">{comparison.error}</p>}
      {matched && <>
        <h3>{comparingPrevious ? "Changes since the previous revision" : "Changes from the current draft"}</h3>
        <DeckEntryChanges current={comparingPrevious ? matched.deck.entries : entries}
          incoming={matched.currentEntries ?? matched.deck.entries} label="Saved draft differences"
          emptyMessage="These drafts have the same entries." />
        {comparingPrevious && <DeckRevisionLegality deckId={current.id} />}
      </>}
    </section>
  </details>;
}
