import { useEffect, useRef, useState } from "react";
import { api, type SavedDeckLegalityComparison, type SavedRevisionLegality } from "./api";

function revisionStatus(revision: SavedRevisionLegality): string {
  if (!revision.available) return revision.problem ?? "Unavailable in the current catalog.";
  const count = revision.issues.length;
  return count === 0 ? "No issues found" : count === 1 ? "1 issue" : count + " issues";
}

function LegalityResults({ result }: { result: SavedDeckLegalityComparison }) {
  const { checked_on, previous, current } = result;
  const previousIssues = new Set(previous.issues);
  const currentIssues = new Set(current.issues);
  const added = [...currentIssues].filter((issue) => !previousIssues.has(issue));
  const resolved = [...previousIssues].filter((issue) => !currentIssues.has(issue));
  return <div aria-live="polite">
    <p>Checked on <time dateTime={checked_on}>{checked_on}</time>.</p>
    <dl>
      <div><dt>Previous revision ({previous.revision})</dt><dd>{revisionStatus(previous)}</dd></div>
      <div><dt>Current saved revision ({current.revision})</dt><dd>{revisionStatus(current)}</dd></div>
    </dl>
    {previous.available && current.available ? <>
      {added.length === 0 && resolved.length === 0 && <p>No legality issues changed.</p>}
      {added.length > 0 && <><h4>Added issues</h4><ul aria-label="Added legality issues">
        {added.map((issue) => <li key={issue}>{issue}</li>)}
      </ul></>}
      {resolved.length > 0 && <><h4>Resolved issues</h4><ul aria-label="Resolved legality issues">
        {resolved.map((issue) => <li key={issue}>{issue}</li>)}
      </ul></>}
    </> : <p>Both revisions must resolve in the current catalog to compare changes.</p>}
  </div>;
}

export function DeckRevisionLegality({ deckId }: { deckId: string }) {
  const request = useRef<AbortController | null>(null);
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<SavedDeckLegalityComparison>();
  const [problem, setProblem] = useState("");
  useEffect(() => () => request.current?.abort(), []);

  async function compareLegality() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setChecking(true);
    setProblem("");
    setResult(undefined);
    try {
      const { comparison } = await api.previousDeckLegality(deckId, controller.signal);
      if (controller.signal.aborted) return;
      if (comparison) setResult(comparison);
      else setProblem("The previous revision is unavailable.");
    } catch (caught) {
      if (!controller.signal.aborted) setProblem(caught instanceof Error ? caught.message : "Could not compare legality.");
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setChecking(false);
      }
    }
  }

  return <section aria-label="Current Commander legality comparison">
    <h3>Commander legality</h3>
    <p>Check both saved revisions against the same current Commander catalog.</p>
    <button type="button" className="secondary-button" disabled={checking} onClick={() => void compareLegality()}>
      {checking ? "Checking legality…" : "Check Commander legality"}
    </button>
    {problem && <p role="alert">{problem}</p>}
    {result && <LegalityResults result={result} />}
  </section>;
}
