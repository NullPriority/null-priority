import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { api, type CodexDeckReview, type WorkspaceDeckInput } from "./api";

export function CodexDeckTools({ draft, snapshot, disabled, primerDirty, onPrimer }: {
  draft: WorkspaceDeckInput;
  snapshot: string;
  disabled: boolean;
  primerDirty: boolean;
  onPrimer: (markdown: string) => void;
}) {
  const [access, setAccess] = useState<{ review: boolean; primer: boolean }>();
  const [brief, setBrief] = useState("");
  const [busy, setBusy] = useState<"review" | "primer">();
  const [review, setReview] = useState<{ snapshot: string; result: CodexDeckReview }>();
  const [generated, setGenerated] = useState<{ snapshot: string; markdown: string }>();
  const [confirmReplacement, setConfirmReplacement] = useState(false);
  const [problem, setProblem] = useState("");
  const running = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void api.deckCodexAccess(controller.signal).then((result) => {
      if (!controller.signal.aborted) setAccess(result);
    }).catch(() => {});
    return () => {
      controller.abort();
      running.current?.abort();
    };
  }, []);

  async function run(purpose: "review" | "primer") {
    if (disabled || running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setBusy(purpose);
    setProblem("");
    setConfirmReplacement(false);
    if (purpose === "review") setReview(undefined);
    else setGenerated(undefined);
    const input = { ...draft, brief: brief.trim() };
    try {
      if (purpose === "review") {
        const result = await api.requestDeckReview(input, controller.signal);
        if (!controller.signal.aborted) setReview({ snapshot, result });
      } else {
        const { markdown } = await api.generateDeckPrimer(input, controller.signal);
        if (!controller.signal.aborted) setGenerated({ snapshot, markdown });
      }
    } catch (caught) {
      if (!controller.signal.aborted) {
        setProblem(caught instanceof Error ? caught.message : "Codex could not complete the request.");
      }
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setBusy(undefined);
    }
  }

  function useDraft(markdown: string) {
    onPrimer(markdown);
    setGenerated(undefined);
    setConfirmReplacement(false);
  }

  if (!access?.review && !access?.primer) return null;
  const result = review?.snapshot === snapshot ? review.result : undefined;
  const primer = generated?.snapshot === snapshot ? generated.markdown : undefined;
  const outdated = (review && review.snapshot !== snapshot) || (generated && generated.snapshot !== snapshot);

  return <details className="deck-primer-panel">
    <summary>Codex deck tools</summary>
    <label>Deck brief (optional)
      <textarea rows={3} maxLength={2000} value={brief} disabled={Boolean(busy)}
        placeholder="Describe your strategy, playgroup, or budget." onChange={(event) => setBrief(event.target.value)} />
    </label>
    <div className="deck-workspace-tools">
      {access.review && <button type="button" disabled={disabled || Boolean(busy)} onClick={() => void run("review")}>
        {busy === "review" ? "Reviewing deck…" : "Review deck with Codex"}</button>}
      {access.primer && <button type="button" className="secondary-button" disabled={disabled || Boolean(busy)}
        onClick={() => void run("primer")}>{busy === "primer" ? "Generating primer…" : "Generate primer draft"}</button>}
    </div>
    {busy && <p role="status">{busy === "review" ? "Codex is reviewing this deck." : "Codex is writing a primer."}</p>}
    {problem && <p role="alert" className="deck-workspace-error">{problem}</p>}
    {outdated && <p role="status">The deck changed since this request. Run it again for the current list.</p>}
    {result && <div className="deck-codex-review" role="region" aria-label="Codex deck review" tabIndex={0}>
      <h3>Deck review</h3>
      <Markdown skipHtml disallowedElements={["img"]}>{result.summary}</Markdown>
      <h4>Suggested additions</h4>
      <Markdown skipHtml disallowedElements={["img"]}>{result.additions}</Markdown>
      <h4>Suggested cuts</h4>
      <Markdown skipHtml disallowedElements={["img"]}>{result.cuts}</Markdown>
    </div>}
    {primer && <div className="deck-workspace-tools">
      {confirmReplacement ? <>
        <span>Replace the unsaved text in the primer editor?</span>
        <button type="button" onClick={() => useDraft(primer)}>Replace unsaved primer</button>
        <button type="button" className="secondary-button" onClick={() => setConfirmReplacement(false)}>Cancel</button>
      </> : <button type="button" className="secondary-button" onClick={() => {
        if (primerDirty) setConfirmReplacement(true);
        else useDraft(primer);
      }}>Open generated primer in editor</button>}
    </div>}
  </details>;
}
