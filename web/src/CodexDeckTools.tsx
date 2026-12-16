import { useEffect, useEffectEvent, useId, useRef, useState } from "react";
import { bracketNames } from "./commanderBracket";
import type { DeckAdviceAccess } from "./useDeckAdviceAccess";
import { CodexDeckReviewView } from "./CodexDeckReview";
import { api, type CodexDeckReview, type DeckAdviceModels, type DeckAdvicePurpose, type DeckAdviceSettings,
  type DeckBracket, type GeneratedDeckPrimer, type ReviewDecision, type ReviewRowTags,
  type SavedDeckReview, type StagedDeckReview, type WorkspaceDeckInput } from "./api";

const emptyRoles: ReviewRowTags[] = [];
type AdviceChoices = Partial<Record<DeckAdvicePurpose, DeckAdviceSettings>>;

async function primerDraftKey(snapshot: string) {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(snapshot));
  return Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function readAdviceChoices(key: string): AdviceChoices {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? "{}");
    const choices: AdviceChoices = {};
    for (const purpose of ["review", "primer"] as const) {
      const choice = saved?.[purpose];
      if (typeof choice?.model === "string" && typeof choice.reasoning_effort === "string") choices[purpose] = choice;
    }
    return choices;
  } catch {
    return {};
  }
}

function defaultEffort(efforts: string[]) {
  return efforts.includes("medium") ? "medium" : efforts[0];
}

function selectedSettings(catalog: DeckAdviceModels | undefined, preferred?: DeckAdviceSettings) {
  const model = catalog?.models.find(({ id }) => id === preferred?.model);
  if (!model || !preferred) return catalog?.defaults ?? undefined;
  const reasoning_effort = model.reasoning_efforts.includes(preferred.reasoning_effort)
    ? preferred.reasoning_effort : defaultEffort(model.reasoning_efforts);
  return { model: model.id, reasoning_effort };
}

function effortLabel(value: string) {
  return value === "xhigh" ? "Extra high" : value.charAt(0).toUpperCase() + value.slice(1);
}
const research = [
  ["Wizards · Commander Brackets", "https://magic.wizards.com/en/news/announcements/commander-brackets-beta-update-february-9-2026"],
  ["Wizards · Building a mana base", "https://magic.wizards.com/en/news/feature/building-mana-base-2014-11-24"],
  ["EDHREC · Interpreting lift scores", "https://edhrec.com/articles/from-synergy-to-lift-the-math-behind-edhrecs-new-era"],
  ["Commander Spellbook · Combo research", "https://commanderspellbook.com/"],
];

export function CodexDeckTools({
  access, guestId, draft, snapshot, savedRevision, revisionNumber, archived, eligible, disabled, primerDirty, primerMarkdown, replacement,
  onClearReplacement, onReviewRoles, onPrimer, onRefreshPrimer, onStage, bracket,
}: {
  access?: DeckAdviceAccess;
  guestId: string;
  draft: WorkspaceDeckInput;
  snapshot: string;
  savedRevision?: string;
  revisionNumber?: number;
  archived: boolean;
  eligible: boolean;
  disabled: boolean;
  primerDirty: boolean;
  primerMarkdown: string;
  replacement?: { row: number; name: string };
  onClearReplacement: () => void;
  onReviewRoles: (roles: ReviewRowTags[]) => void;
  onPrimer: (markdown: string) => void;
  onRefreshPrimer: (signal: AbortSignal) => Promise<void>;
  onStage: (proposal: StagedDeckReview, snapshot: string) => boolean;
  bracket: DeckBracket | null;
}) {

  const [catalog, setCatalog] = useState<DeckAdviceModels>();
  const [catalogState, setCatalogState] = useState<"loading" | "ready" | "failed">("loading");
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const canGenerate = access?.review || access?.primer;
  const modelsReady = catalogState === "ready";
  const settingsKey = "quorune:codex-deck-advice:" + guestId;
  const [choices, setChoices] = useState(() => readAdviceChoices(settingsKey));
  const [brief, setBrief] = useState("");
  const [reviewBracket, setReviewBracket] = useState<DeckBracket>();
  const [playstyle, setPlaystyle] = useState("");
  const [busy, setBusy] = useState<Partial<Record<DeckAdvicePurpose, boolean>>>({});
  const [review, setReview] = useState<{ snapshot: string; result: CodexDeckReview }>();
  const [generated, setGenerated] = useState<{ snapshot: string; markdown: string }>();
  const [confirmReplacement, setConfirmReplacement] = useState(false);
  const [problems, setProblems] = useState<Partial<Record<DeckAdvicePurpose, string>>>({});
  const [history, setHistory] = useState<SavedDeckReview[]>([]);
  const [viewing, setViewing] = useState<string>();
  const [next, setNext] = useState<number | null>(null);
  const [historyProblem, setHistoryProblem] = useState("");
  const [historyLoading, setHistoryLoading] = useState(Boolean(draft.previous_id));
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [decisionStatus, setDecisionStatus] = useState("");
  const [decisionProblem, setDecisionProblem] = useState("");
  const running = useRef<Partial<Record<DeckAdvicePurpose, AbortController>>>({});
  const toolsHeading = useRef<HTMLHeadingElement>(null);
  const toolsTitle = useId();
  const historyTitle = useId();
  const commanderHint = useId();
  const hasCommander = draft.entries.some(({ board, name }) => board === "commander" && Boolean(name.trim()));
  const commanderOnly = hasCommander && !replacement && draft.entries.every(({ board }) => board !== "mainboard");
  const requested = /^\s*bracket\s*([1-5])\b/i.exec(brief);
  const target = reviewBracket ?? (requested ? Number(requested[1]) as DeckBracket : bracket);
  const requestSnapshot = JSON.stringify([snapshot, brief.trim(), replacement?.row, target, playstyle.trim()]);
  const primerCanAutoSave = Boolean(savedRevision && !primerDirty && !primerMarkdown.trim());
  const restorePrimer = useEffectEvent(async (result: GeneratedDeckPrimer, key: string | undefined, signal: AbortSignal) => {
    if (result.saved_primer) {
      await onRefreshPrimer(signal);
    } else if (key && key === await primerDraftKey(snapshot) && !signal.aborted) {
      setGenerated({ snapshot, markdown: result.markdown });
    }
  });

  useEffect(() => {
    if (archived || !access || !canGenerate) return;
    const controller = new AbortController();
    void (async () => {
      const active = await api.activeDeckAdvice(draft.previous_id, controller.signal);
      if (controller.signal.aborted) return;

      for (const job of active.jobs) {
        if (running.current[job.purpose] || !access[job.purpose]) continue;
        running.current[job.purpose] = controller;
        setBusy((previous) => ({ ...previous, [job.purpose]: true }));
        void (async () => {
          try {
            const result = await api.waitForDeckAdvice<CodexDeckReview | GeneratedDeckPrimer>(job.job_id, controller.signal);
            if (controller.signal.aborted) return;
            if ("markdown" in result) await restorePrimer(result, job.primer_draft_key, controller.signal);
            else if (result.saved_review
              && result.saved_review.revision === draft.previous_id) {
              const saved = { ...result.saved_review, report: result };
              setHistory((items) => [saved, ...items.filter(({ id }) => id !== saved.id)]);
              setViewing(saved.id);
            }
          } catch (caught) {
            if (!controller.signal.aborted) setProblems((previous) => ({ ...previous, [job.purpose]:
              caught instanceof Error ? caught.message : "Codex could not complete the request." }));
          } finally {
            if (running.current[job.purpose] === controller) delete running.current[job.purpose];
            if (!controller.signal.aborted) setBusy((previous) => ({ ...previous, [job.purpose]: false }));
          }
        })();
      }
    })().catch(() => {});
    return () => {
      controller.abort();
      for (const request of Object.values(running.current)) request.abort();
    };
  }, [access, canGenerate, archived, draft.previous_id]);

  useEffect(() => {
    const deckId = draft.previous_id;
    if (!deckId) return;
    const controller = new AbortController();
    void api.savedDeckReviews(deckId, 0, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      setHistory((items) => [...items, ...result.reviews.filter((item) => !items.some(({ id }) => id === item.id))]);
      setNext(result.next_offset);
    }).catch(() => {
      if (!controller.signal.aborted) setHistoryProblem("Could not load saved reviews.");
    }).finally(() => {
      if (!controller.signal.aborted) setHistoryLoading(false);
    });
    return () => controller.abort();
  }, [draft.previous_id]);

  const reviewRoles = savedRevision ? history[0]?.report.row_tags ?? emptyRoles : emptyRoles;
  useEffect(() => { onReviewRoles(reviewRoles); }, [reviewRoles, onReviewRoles]);

  useEffect(() => {
    if (!replacement) return;
    toolsHeading.current?.scrollIntoView({ block: "start" });
    toolsHeading.current?.focus({ preventScroll: true });
  }, [replacement]);

  // Refreshing the catalog must leave running review and primer jobs alone.
  useEffect(() => {
    if (archived || !canGenerate) return;
    const controller = new AbortController();
    setCatalogState("loading");
    void api.deckAdviceModels(controller.signal).then((models) => {
      if (controller.signal.aborted) return;
      if (!models.defaults || !models.models.some(({ id }) => id === models.defaults?.model)) {
        setCatalogState("failed");
        return;
      }
      setCatalog(models);
      setCatalogState("ready");
    }).catch(() => {
      if (!controller.signal.aborted) setCatalogState("failed");
    });
    return () => controller.abort();
  }, [archived, canGenerate, catalogAttempt, guestId]);

  async function loadMore() {
    if (!draft.previous_id || next === null || historyLoading) return;
    setHistoryLoading(true);
    try {
      const result = await api.savedDeckReviews(draft.previous_id, next);
      setHistory((items) => [...items, ...result.reviews.filter((item) => !items.some(({ id }) => id === item.id))]);
      setNext(result.next_offset);
      setHistoryProblem("");
    } catch {
      setHistoryProblem("Could not load older reviews.");
    } finally {
      setHistoryLoading(false);
    }
  }

  async function run(purpose: DeckAdvicePurpose) {
    if (!access?.[purpose] || archived || !modelsReady || disabled || !eligible || busy[purpose] || running.current[purpose] || (purpose === "review" && !hasCommander)) return;
    const controller = new AbortController();
    running.current[purpose] = controller;
    setBusy((previous) => ({ ...previous, [purpose]: true }));
    setProblems((previous) => ({ ...previous, [purpose]: undefined }));
    if (purpose === "primer") setConfirmReplacement(false);
    if (purpose === "review") setReview(undefined);
    else setGenerated(undefined);
    const input = { ...draft, brief: brief.trim(), ...selectedSettings(catalog, choices[purpose]) };
    try {
      if (purpose === "review") {
        const result = await api.requestDeckReview({
          ...input, review_bracket: target ?? undefined, playstyle: playstyle.trim() || undefined,
          ...(replacement ? { replacement_row: replacement.row } : { review_revision: savedRevision }),
        }, controller.signal);
        if (controller.signal.aborted) return;
        if (result.saved_review) {
          const saved = { ...result.saved_review, report: result };
          setHistory((items) => [saved, ...items.filter(({ id }) => id !== saved.id)]);
          setViewing(saved.id);
        } else {
          setReview({ snapshot: requestSnapshot, result });
        }
      } else {
        const key = await primerDraftKey(snapshot);
        const result = await api.generateDeckPrimer({
          ...input, primer_draft_key: key, keep_primer_as_draft: !primerCanAutoSave,
        }, controller.signal);
        if (controller.signal.aborted) return;
        if (result.saved_primer) await onRefreshPrimer(controller.signal);
        else setGenerated({ snapshot, markdown: result.markdown });
      }
    } catch (caught) {
      if (!controller.signal.aborted) setProblems((previous) => ({ ...previous, [purpose]:
        caught instanceof Error ? caught.message : "Codex could not complete the request." }));
    } finally {
      delete running.current[purpose];
      if (!controller.signal.aborted) setBusy((previous) => ({ ...previous, [purpose]: false }));
    }
  }

  function useDraft(markdown: string) {
    onPrimer(markdown);
    setGenerated(undefined);
    setConfirmReplacement(false);
  }

  const result = review?.snapshot === requestSnapshot ? review.result : undefined;
  const primer = generated?.snapshot === snapshot && generated.markdown !== primerMarkdown ? generated.markdown : undefined;
  const outdated = (review && review.snapshot !== requestSnapshot) || (generated && generated.snapshot !== snapshot);
  const selected = history.find(({ id }) => id === viewing) ?? history[0];
  const approvals = Object.values(selected?.decisions ?? {}).filter((choice) => choice === "approved").length;

  async function decide(report: SavedDeckReview, index: number, choice: ReviewDecision | null) {
    if (decisionBusy) return;
    setDecisionBusy(true);
    setDecisionProblem("");
    setDecisionStatus("");
    try {
      const { decisions } = await api.decideDeckReview(report.revision, report.id, index, choice);
      setHistory((items) => items.map((item) => item.id === report.id ? { ...item, decisions } : item));
    } catch (error) {
      setDecisionProblem(error instanceof Error ? error.message : "Could not save the decision.");
    } finally {
      setDecisionBusy(false);
    }
  }

  function useChanges(proposal: StagedDeckReview, expected: string, applyAll: boolean) {
    if (onStage(proposal, expected)) {
      setDecisionStatus(applyAll ? "Review changes applied to the draft. Save to keep them."
        : "Approved changes are in the draft. Save to create the next revision.");
    } else {
      setDecisionProblem("The draft changed while applying the review. Run it again on the current draft.");
    }
  }

  async function stage(report: SavedDeckReview, applyAll = false) {
    if (disabled || decisionBusy || savedRevision !== report.revision) return;
    setDecisionBusy(true);
    setDecisionProblem("");
    setDecisionStatus("");
    try {
      useChanges(await api.stageDeckReview(report.revision, report.id, applyAll), snapshot, applyAll);
    } catch (error) {
      setDecisionProblem(error instanceof Error ? error.message : "Could not apply the review changes.");
    } finally {
      setDecisionBusy(false);
    }
  }

  function setChoice(purpose: DeckAdvicePurpose, value: DeckAdviceSettings) {
    const next = { ...choices, [purpose]: value };
    setChoices(next);
    try { localStorage.setItem(settingsKey, JSON.stringify({ ...readAdviceChoices(settingsKey), [purpose]: value })); } catch {}
  }

  function renderSettings(purpose: DeckAdvicePurpose) {
    const selection = selectedSettings(catalog, choices[purpose]);
    const model = catalog?.models.find(({ id }) => id === selection?.model);
    if (!catalog || !selection || !model) return null;
    const label = purpose === "review" ? "Review" : "Primer";
    return <div className="deck-advice-settings">
      <label>Model<select aria-label={label + " model"} value={model.id} onChange={(event) => {
        const next = catalog.models.find(({ id }) => id === event.target.value);
        if (!next) return;
        setChoice(purpose, { model: next.id, reasoning_effort: defaultEffort(next.reasoning_efforts) });
      }}>
        {catalog.models.map(({ id, label: name }) =>
          <option key={id} value={id}>{name}{id === catalog.defaults?.model ? " (default)" : ""}</option>)}
      </select></label>
      <label>Thought level<select aria-label={label + " thought level"} value={selection.reasoning_effort}
        onChange={(event) => setChoice(purpose, { ...selection, reasoning_effort: event.target.value })}>
        {model.reasoning_efforts.map((effort) => <option key={effort} value={effort}>
          {effortLabel(effort)}{effort === defaultEffort(model.reasoning_efforts) ? " (default)" : ""}
        </option>)}
      </select></label>
    </div>;
  }

  return <>
    {!archived && canGenerate && <section className="deck-primer-panel deck-codex-tools" aria-labelledby={toolsTitle}>
      <header>
        <h3 id={toolsTitle} ref={toolsHeading} tabIndex={-1}>Codex deck tools</h3>
        {eligible && canGenerate && <button type="button" className="link-button" disabled={catalogState === "loading"}
          onClick={() => setCatalogAttempt(previous => previous + 1)}>
          {catalogState === "loading" ? "Loading models…" : "Refresh models"}
        </button>}
        {eligible && canGenerate && <span>{savedRevision && !replacement ? "Saved revision " + (revisionNumber ?? "") : "Draft analysis"}</span>}
      </header>
      {!eligible ? <p>These tools currently support Commander.</p>
        : <>
          {catalogState === "failed" && <p role="alert" className="deck-workspace-error">
            Couldn’t load Codex models. Refresh models to continue.
          </p>}
          {access?.review && replacement && <p>Replacement target <strong>{replacement.name}</strong> <button type="button" className="link-button"
            disabled={busy.review} onClick={onClearReplacement}>Review the whole deck</button></p>}
          <label>Deck brief (optional)
            <textarea rows={2} maxLength={2000} value={brief}
              placeholder="Strategy, playgroup, budget, or cards to keep" onChange={(event) => setBrief(event.target.value)} />
          </label>
          <div className="deck-advice-actions">
            {access?.review && <fieldset disabled={disabled || busy.review} aria-busy={Boolean(busy.review)}>
              <legend>Review</legend>
              <div className="deck-advice-settings">
                <label>Target bracket<select value={reviewBracket ?? ""} onChange={(event) => {
                  setReviewBracket(event.currentTarget.value ? Number(event.currentTarget.value) as DeckBracket : undefined);
                }}>
                  <option value="">{requested ? "Brief · Bracket " + requested[1] : bracket ? "Deck bracket " + bracket : "No target bracket"}</option>
                  {[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>Bracket {value} · {bracketNames[value]}</option>)}
                </select></label>
                <label>Playstyle (optional)<input value={playstyle} maxLength={300}
                  placeholder="e.g. creature combat with few tutors" onChange={(event) => setPlaystyle(event.currentTarget.value)} /></label>
              </div>
              {renderSettings("review")}
              <button type="button" disabled={!hasCommander || !modelsReady}
                aria-describedby={!hasCommander ? commanderHint : undefined} onClick={() => void run("review")}>
                {busy.review ? (commanderOnly ? "Building deck…" : "Reviewing deck…")
                  : replacement ? "Ask Codex for a replacement"
                  : commanderOnly ? "Build deck with Codex" : "Review deck with Codex"}
              </button>
              {!hasCommander && <p id={commanderHint}>Select a commander in the deck editor to continue.</p>}
              {busy.review && <p role="status">{commanderOnly ? "Codex is building a complete deck." : "Codex is reviewing a deck."}</p>}
              {problems.review && <p role="alert" className="deck-workspace-error">{problems.review}</p>}
            </fieldset>}
            {access?.primer && <fieldset disabled={disabled || busy.primer} aria-busy={Boolean(busy.primer)}>
              <legend>Primer</legend>
              {renderSettings("primer")}
              <button type="button" className="secondary-button" disabled={!modelsReady} onClick={() => void run("primer")}>
                {busy.primer ? "Generating primer…" : primerCanAutoSave ? "Generate primer" : "Generate primer draft"}
              </button>
              {busy.primer && <p role="status">Codex is writing a primer.</p>}
              {problems.primer && <p role="alert" className="deck-workspace-error">{problems.primer}</p>}
            </fieldset>}
          </div>
        </>}
      {outdated && <p role="status">The deck or brief changed. Run the request again for this draft.</p>}
      {access?.primer && primer && <div className="deck-workspace-tools">
        {confirmReplacement ? <>
          <span>Replace the unsaved text in the primer editor?</span>
          <button type="button" onClick={() => useDraft(primer)}>Replace unsaved primer</button>
          <button type="button" className="secondary-button" onClick={() => setConfirmReplacement(false)}>Cancel</button>
        </> : <button type="button" className="secondary-button" onClick={() => {
          if (primerDirty) setConfirmReplacement(true);
          else useDraft(primer);
        }}>Open generated primer in editor</button>}
      </div>}
      {access?.review && <details className="deck-review-resources">
        <summary>Review methodology and references</summary>
        <p>Reviews check mana access, interaction and sweepers, recovery, finishers, and openings where the commander is unavailable.
          They use pinned card text and distinguish observed evidence from lines that need testing.</p>
        <ul>{research.map(([name, url]) => <li key={url}><a href={url} target="_blank" rel="noreferrer">{name}</a></li>)}</ul>
      </details>}
    </section>}
    {((access?.review && draft.previous_id) || selected || result) && <section className="deck-primer-panel deck-review-history" aria-labelledby={historyTitle}>
      <h3 id={historyTitle}>Deck reviews{revisionNumber !== undefined ? " · Revision " + revisionNumber : ""}</h3>
      {result && <><h4>{replacement ? "Replacement analysis"
        : result.validation.built_from_commander ? "Proposed Commander deck" : "Unsaved draft review"}</h4>
        <CodexDeckReviewView result={result} focus />
        {result.proposed_entries && <div className="deck-workspace-tools">
          <button type="button" disabled={disabled || archived} onClick={() => {
            if (result.proposed_entries) useChanges({
              entries: result.proposed_entries, card_details: result.proposed_card_details ?? {},
              target_bracket: result.validation.target_bracket ?? undefined,
            }, snapshot, true);
          }}>Apply all changes</button>
        </div>}
      </>}
      {historyProblem && <p role="alert">{historyProblem}</p>}
      {historyLoading && <p role="status">Loading saved reviews…</p>}
      {access?.review && !selected && !historyLoading && draft.previous_id && <p>No saved reviews for this revision.</p>}
      {selected && <>
        <label>Saved review
          <select value={selected.id} onChange={(event) => setViewing(event.target.value)}>
            {history.map((item) => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString()}</option>)}
          </select>
        </label>
        <CodexDeckReviewView key={selected.id} result={selected.report} decisions={selected.decisions}
          decisionBusy={decisionBusy} onDecision={(index, choice) => void decide(selected, index, choice)} />
        {selected.report.packages.length > 0 && <div className="deck-workspace-tools">
          <button type="button" disabled={disabled || decisionBusy || archived || savedRevision !== selected.revision}
            onClick={() => void stage(selected, true)}>Apply all changes</button>
          <button type="button" className="secondary-button"
            disabled={disabled || decisionBusy || !approvals || archived || savedRevision !== selected.revision}
            onClick={() => void stage(selected)}>Stage approved changes{approvals ? " (" + approvals + ")" : ""}</button>
          {approvals > 0 && !archived && !savedRevision && <small>Return to the saved revision to stage these changes.</small>}
        </div>}
      </>}
      {decisionProblem && <p role="alert">{decisionProblem}</p>}
      {decisionStatus && <p role="status">{decisionStatus}</p>}
      {next !== null && <button type="button" className="secondary-button" disabled={historyLoading}
        onClick={() => void loadMore()}>Load older reviews</button>}
    </section>}
  </>;
}
