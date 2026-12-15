import { useEffect, useState } from "react";
import { api, type EditableDeckEntry, type SavedDeck } from "./api";
import { printingLabel } from "./CardSurface";
import { deckBoardLabels } from "./DeckEditor";
import { DeckRevisionLegality } from "./DeckRevisionLegality";
import { savedDeckPath } from "./lobbyRoutes";

function countPrintings(entries: EditableDeckEntry[]) {
  const groups = new Map<string, { entry: EditableDeckEntry; printings: Map<string, number> }>();
  for (const entry of entries) {
    const key = JSON.stringify([entry.name, entry.board]);
    const printing = Object.entries(entry.printing ?? {}).sort(([left], [right]) => left.localeCompare(right));
    const id = JSON.stringify(printing);
    let group = groups.get(key);
    if (!group) {
      group = { entry, printings: new Map() };
      groups.set(key, group);
    }
    group.printings.set(id, (group.printings.get(id) ?? 0) + entry.quantity);
  }
  return groups;
}

function changedEntries(previous: EditableDeckEntry[], current: EditableDeckEntry[]) {
  const before = countPrintings(previous);
  const after = countPrintings(current);
  const changes = { added: [] as string[], removed: [] as string[], printings: [] as string[] };
  for (const key of new Set([...before.keys(), ...after.keys()])) {
    const old = before.get(key);
    const next = after.get(key);
    const entry = (next ?? old)!.entry;
    const label = entry.name + " · " + deckBoardLabels[entry.board];
    const source = old?.printings ?? new Map<string, number>();
    const destination = next?.printings ?? new Map<string, number>();
    const cuts: { quantity: number; printing: string }[] = [];
    const adds: { quantity: number; printing: string }[] = [];
    let removed = 0;
    let added = 0;
    for (const id of new Set([...source.keys(), ...destination.keys()])) {
      const change = (destination.get(id) ?? 0) - (source.get(id) ?? 0);
      if (!change) continue;
      const printing = printingLabel({ printing: Object.fromEntries(JSON.parse(id)) }) || "Default printing";
      if (change < 0) {
        removed -= change;
        cuts.push({ quantity: -change, printing });
      } else {
        added += change;
        adds.push({ quantity: change, printing });
      }
    }
    if (added > removed) changes.added.push((added - removed) + " × " + label);
    if (removed > added) changes.removed.push((removed - added) + " × " + label);
    const changed = Math.min(added, removed);
    const format = (rows: typeof cuts) => rows.map(({ quantity, printing }) =>
      rows.length > 1 ? quantity + " × " + printing : printing).join(", ");
    if (changed) changes.printings.push(changed + " × " + label + " · " + format(cuts) + " → " + format(adds));
  }
  return changes;
}

type Summary = Awaited<ReturnType<typeof api.previousDeckRevision>>;

export function DeckRevisionSummary({ current, showPrimer }: { current: SavedDeck; showPrimer: boolean }) {
  const hasPrevious = Boolean(current.draft?.previous_id && current.draft.revision > 1);
  const [result, setResult] = useState<Summary>();
  const [problem, setProblem] = useState("");
  useEffect(() => {
    if (!hasPrevious) return;
    const controller = new AbortController();
    void api.previousDeckRevision(current.id, controller.signal).then((pair) => {
      if (!controller.signal.aborted) setResult(pair);
    }).catch((error) => {
      if (!controller.signal.aborted) setProblem(error instanceof Error ? error.message : "Could not load revision history.");
    });
    return () => controller.abort();
  }, [current.id, hasPrevious]);

  const changes = result?.previous ? changedEntries(result.previous.deck.entries, result.current.deck.entries) : undefined;
  return <section className="deck-revision-summary" aria-labelledby="deck-revision-summary-title">
    <header>
      <h3 id="deck-revision-summary-title">Revision summary</h3>
      {result?.previous && current.draft?.previous_id &&
        <a href={savedDeckPath(current.draft.previous_id)}>View revision {result.previous.revision}</a>}
    </header>
    {!hasPrevious && <p>First saved revision.</p>}
    {hasPrevious && !result && !problem && <p role="status">Loading revision changes…</p>}
    {result?.previous === null && <p>Previous revision unavailable.</p>}
    {problem && <p role="alert">{problem}</p>}
    {changes && result?.previous && <>
      <div className="deck-revision-metrics">
        {([{ key: "added", label: "Cards added" }, { key: "removed", label: "Cards removed" },
          { key: "printings", label: "Printings changed" }] as const).map(({ key, label }) =>
            <div key={key}><strong>{label}</strong>
              {changes[key].length
                ? <ul aria-label={label}>{changes[key].map((change) => <li key={change}>{change}</li>)}</ul>
                : <p>None</p>}
            </div>)}
        {showPrimer && <div><strong>Primer</strong><p>
          {result.primer_changed === true ? "Changed" : result.primer_changed === false ? "Unchanged" : "History unavailable"}
        </p></div>}
      </div>
      {!current.archived && <details className="deck-revision-legality">
        <summary>Commander legality</summary><DeckRevisionLegality deckId={current.id} />
      </details>}
    </>}
  </section>;
}
