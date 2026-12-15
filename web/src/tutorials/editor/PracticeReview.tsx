import { useEffect, useRef, useState } from "react";
import { api, type CodexDeckReview, type EditableDeckEntry, type WorkspaceDeckCheck } from "../../api";
import { CodexDeckReviewView } from "../../CodexDeckReview";
import { deckEditorText } from "../../DeckEditor";
import { deckName } from "./krenko";

function CheckResult({ check }: { check: WorkspaceDeckCheck }) {
  const { issues, legality_issues, preflight } = check;
  const errors = [...issues, ...legality_issues.map(issue => issue.message)];
  return <div role="status">
    {errors.length ? <ul>{errors.map((message, i) => <li key={i}>{message}</li>)}</ul> : <p>Commander legality passed.</p>}
    <p>{!preflight ? "No coverage result." : preflight.data_integrity_issue ? "Card data review needed."
      : preflight.card_rules_ready ? "Card rules passed. The table still checks the whole match."
      : "Card rules need review. Inspect the affected cards in Decks before playing."}</p>
    {preflight?.affected_cards?.map(({ name, reasons }) => <p key={name}>{name} · {reasons.join(", ")}</p>)}
  </div>;
}

export function PracticeReview({ entries }: { entries: EditableDeckEntry[] }) {
  const draft = { name: deckName, entries };
  const [permission, setPermission] = useState<boolean>();
  const [review, setReview] = useState<CodexDeckReview>();
  const [check, setCheck] = useState<WorkspaceDeckCheck>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"check" | "review">();
  const [consent, setConsent] = useState(false);
  const [copied, setCopied] = useState("");
  const [brief, setBrief] = useState("Keep the Goblin swarm plan. Can I rebuild after a board wipe? Suggest one cut and one addition.");
  const request = useRef<AbortController | null>(null);
  const list = deckEditorText(entries);

  useEffect(() => {
    const access = new AbortController();
    void api.deckCodexAccess(access.signal).then(result => {
      if (!access.signal.aborted) setPermission(result.review);
    }).catch(() => { if (!access.signal.aborted) setPermission(false); });
    return () => { access.abort(); request.current?.abort(); };
  }, []);

  async function run(action: "check" | "review") {
    if (request.current || (action === "review" && (!permission || !consent))) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(action);
    setError("");
    try {
      if (action === "check") {
        setCheck(undefined);
        const result = await api.checkWorkspaceDeck(draft, controller.signal, true);
        if (!controller.signal.aborted) setCheck(result);
      } else {
        setConsent(false);
        const result = await api.requestDeckReview({ ...draft, brief: brief.trim() }, controller.signal);
        if (!controller.signal.aborted) setReview(result);
      }
    } catch (problem) {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : "Request unavailable.");
    } finally {
      if (!controller.signal.aborted) { setBusy(undefined); request.current = null; }
    }
  }

  return <div className="rally-review">
    <section>
      <h3>Check the list</h3>
      <p>100 cards · 1 commander · 36 lands · 63 other spells</p>
      <p>Test this list against your server’s Commander rules and card catalog. This check uses no model.</p>
      <button type="button" disabled={!!busy} onClick={() => void run("check")}>
        {busy === "check" ? "Checking…" : "Check legality and card coverage"}
      </button>
      {check && <CheckResult check={check} />}
    </section>
    <section>
      <h3>Ask for a second opinion</h3>
      <p>Optional · A useful brief gives Codex a goal, a risk and a constraint. Test any proposed swap in a new hand.</p>
      <label>Deck brief<textarea rows={3} maxLength={2000} value={brief} disabled={!!busy || !!review}
        onChange={event => setBrief(event.target.value)} /></label>
      {permission === undefined ? <p role="status">Checking review access…</p>
        : !permission ? <p>Codex review is unavailable for this account. You can finish without it.</p>
        : !review && <>
          <label className="rally-consent"><input type="checkbox" checked={consent} disabled={!!busy}
            onChange={event => setConsent(event.target.checked)} />Send the practice list and brief to Codex using the default model. This may use paid credits.</label>
          <button type="button" disabled={!consent || !!busy} onClick={() => void run("review")}>
            {busy === "review" ? "Reviewing…" : "Review deck with Codex"}
          </button>
          {busy === "review" && <p role="status">Stay here to read the result. Leaving may let the job continue without showing the review.</p>}
        </>}
    </section>
    {error && <p role="alert">{error}</p>}
    {review && <CodexDeckReviewView result={review} focus />}
    <section>
      <h3>Keep your deck</h3>
      <p>Copy the list. In Decks, start a new draft and choose Text and import → Deck text or JSON. Paste, review the import, then save the draft.</p>
      <button type="button" className="secondary-button" onClick={async () => {
        try { await navigator.clipboard.writeText(list); setCopied("Copied all 100 cards."); }
        catch { setCopied("Open the list and copy the text manually."); }
      }}>Copy deck list</button>
      <span role="status">{copied}</span>
      <details><summary>View tagged list</summary>
        <textarea rows={10} aria-label="Completed deck list" value={list} readOnly onFocus={event => event.target.select()} />
      </details>
    </section>
  </div>;
}
