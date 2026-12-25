import { useEffect, useId, useRef, useState } from "react";
import type { CodexDeckReview, EditableDeckEntry, ReviewConfidence, ReviewDecision, ReviewEngine, ReviewFinding, ReviewPackage } from "./api";
import { deckEditorText } from "./DeckEditor";
import { CardReference, CardReferenceList, CardReferenceText } from "./DeckCardReference";
import { copyTextToClipboard } from "./clipboard";
import "./codex-deck-review.css";

const confidenceLabels: Record<ReviewConfidence, string> = {
  demonstrated: "Demonstrated", strongly_supported: "Strongly supported",
  conditional: "Conditional", unknown: "Unknown",
};

const engineLabels: Record<keyof ReviewEngine, string> = {
  commander: "Commander", supply: "Supply", conversion: "Conversion",
  replenishment: "Replenishment", support: "Support", finish: "Finish",
};

const findingGroups: { topic: ReviewFinding["topic"]; label: string }[] = [
  { topic: "stress_state", label: "Stress states" },
  { topic: "mana_and_access", label: "Mana and access" },
  { topic: "rules", label: "Rules and dependencies" },
];

function Confidence({ value }: { value: ReviewConfidence }) {
  return <span className="deck-review-confidence" data-confidence={value}>{confidenceLabels[value]}</span>;
}

function Finding({ finding }: { finding: ReviewFinding }) {
  return <li className="deck-review-finding">
    <div><strong><CardReferenceText text={finding.title} /></strong> <Confidence value={finding.confidence} /></div>
    <p><CardReferenceText text={finding.analysis} /></p>
    {finding.cards.length > 0 && <small><CardReferenceList names={finding.cards} /></small>}
  </li>;
}

function ChangeList({ heading, rows }: { heading: string; rows: EditableDeckEntry[] }) {
  return <section className="deck-review-rows" aria-label={heading}>
    <h6>{heading}</h6>
    {rows.length ? <ul>
      {rows.map((row, index) => <li key={index}>{row.quantity} × <CardReference name={row.name} printing={row.printing} />
        {row.printing?.set_code && row.printing.collector_number &&
          <small> {row.printing.set_code.toUpperCase()} #{row.printing.collector_number}</small>}
      </li>)}
    </ul> : <p>None</p>}
  </section>;
}

function Package({ swap, decision, decide, locked }: {
  swap: ReviewPackage; decision?: ReviewDecision; locked: boolean; decide?: (choice: ReviewDecision | null) => void;
}) {
  return <li className="deck-review-package">
    <div className="deck-review-package-header"><h5><CardReferenceText text={swap.title} /></h5><Confidence value={swap.confidence} /></div>
    <div className="deck-review-changes">
      <ChangeList heading="Cut" rows={swap.cuts} />
      <ChangeList heading="Add" rows={swap.adds} />
    </div>
    <dl className="deck-review-package-analysis">
      <div><dt>Job</dt><dd><CardReferenceText text={swap.job} /></dd></div>
      <div><dt>Required state</dt><dd><CardReferenceText text={swap.required_state} /></dd></div>
      <div><dt>First return</dt><dd><CardReferenceText text={swap.first_return} /></dd></div>
      <div><dt>Alternative</dt><dd><CardReferenceText text={swap.alternative} /></dd></div>
      <div><dt>Tradeoff</dt><dd><CardReferenceText text={swap.tradeoff} /></dd></div>
    </dl>
    {decide && <div className="deck-review-package-actions" role="group" aria-label={"Decision for " + swap.title}>
      <button type="button" className="secondary-button" aria-pressed={decision === "approved"} disabled={locked}
        onClick={() => decide(decision === "approved" ? null : "approved")}>Approve suggestion</button>
      <button type="button" className="secondary-button" aria-pressed={decision === "rejected"} disabled={locked}
        onClick={() => decide(decision === "rejected" ? null : "rejected")}>Reject suggestion</button>
      <span>{decision === "approved" ? "Approved" : decision === "rejected" ? "Rejected" : "Undecided"}</span>
    </div>}
    {Object.keys(swap.oracle).length > 0 && <details className="deck-review-oracle">
      <summary>Pinned card text for additions</summary>
      {Object.values(swap.oracle).flatMap((card) => card.faces.map((face) => <div key={card.name + "/" + face.name}>
        <strong><CardReference name={face.name} /></strong><small>{[face.mana_cost, face.type_line].filter(Boolean).join(" · ")}</small>
        <p>{face.oracle_text}</p>
      </div>))}
    </details>}
  </li>;
}

function changeText(rows: EditableDeckEntry[]) {
  const counts = new Map<string, number>();
  for (const { name, quantity } of rows) counts.set(name, (counts.get(name) ?? 0) + quantity);
  return [...counts].sort(([left], [right]) => left.localeCompare(right))
    .map(([name, quantity]) => quantity + " " + name).join("\n");
}

export function CodexDeckReviewView({ result, focus = false, decisions, decisionBusy = false, onDecision }: {
  result: CodexDeckReview; focus?: boolean; decisions?: Record<string, ReviewDecision>; decisionBusy?: boolean;
  onDecision?: (index: number, choice: ReviewDecision | null) => void;
}) {
  const title = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const panel = useRef<HTMLElement>(null);
  const [status, setStatus] = useState("");
  const [fallback, setFallback] = useState("");
  const bottlenecks = result.findings.filter(({ topic }) => topic === "bottleneck");
  const { oracle_updated_at: catalogDate, starting_count: count, issues } = result.validation;
  const catalogDay = catalogDate?.slice(0, 10);
  const decklist = result.proposed_entries ? deckEditorText(result.proposed_entries, { moxfield: true }) : "";
  const additions = changeText(result.packages.flatMap((swap) => swap.adds));
  const cuts = changeText(result.packages.flatMap((swap) => swap.cuts));

  useEffect(() => {
    if (!focus) return;
    panel.current?.scrollIntoView({ block: "start", behavior: "instant" });
    heading.current?.focus({ preventScroll: true });
  }, [focus, result]);

  async function copy(text: string, success: string) {
    setStatus("");
    setFallback("");
    if (await copyTextToClipboard(text)) {
      setStatus(success);
    } else {
      setFallback(text);
    }
  }

  return <section ref={panel} className="deck-codex-review" aria-labelledby={title}>
    <header>
      <h3 ref={heading} id={title} tabIndex={-1}>Codex deck review</h3>
      <p className="deck-review-thesis"><CardReferenceText text={result.thesis} /></p>
      {Boolean(result.deck_tags?.length) && <ul className="deck-review-tags" aria-label="Deck archetypes">
        {result.deck_tags!.map((tag) => <li key={tag}>{tag.replace(/^archetype:/, "").replaceAll("-", " ")}</li>)}
      </ul>}
      <p className="deck-review-brief"><strong>Working brief</strong> <CardReferenceText text={result.brief} /></p>
    </header>
    {bottlenecks.length > 0 && <section aria-label="Main bottlenecks">
      <h4>Main bottlenecks</h4>
      <ul className="deck-review-findings">{bottlenecks.map((finding, index) => <Finding key={index} finding={finding} />)}</ul>
    </section>}
    <section aria-label="Proposed changes">
      <h4>Proposed changes</h4>
      {result.packages.length ? <ul className="deck-review-packages">
        {result.packages.map((swap, index) => <Package key={index} swap={swap} decision={decisions?.[index]} locked={decisionBusy}
          decide={onDecision && swap.cut_rows ? (choice) => onDecision(index, choice) : undefined} />)}
      </ul> : <p>{result.skipped_packages.length
        ? "No card changes passed the proposal checks." : "No card changes suggested."}</p>}
      {result.skipped_packages.length > 0 && <details className="deck-review-oracle">
        <summary>Omitted proposals ({result.skipped_packages.length})</summary>
        <ul>{result.skipped_packages.map(({ title, reason }, index) => <li key={index}><strong><CardReferenceText text={title} /></strong> <CardReferenceText text={reason} /></li>)}</ul>
      </details>}
      {decklist && <div className="deck-review-export" aria-label="Copy proposal">
        <div className="deck-workspace-tools">
          {additions && <button type="button" className="secondary-button"
            onClick={() => void copy(additions, "Additions copied.")}>Copy additions</button>}
          {cuts && <button type="button" className="secondary-button"
            onClick={() => void copy(cuts, "Cuts copied.")}>Copy cuts</button>}
          <button type="button" className="secondary-button"
            onClick={() => void copy(decklist, "Proposed decklist copied.")}>Copy proposed decklist</button>
        </div>
        {fallback && <label>Copy this text manually<textarea rows={7} value={fallback} readOnly
          onFocus={(event) => event.currentTarget.select()} /></label>}
        {status && <p role="status">{status}</p>}
      </div>}
    </section>
    {Boolean(result.win_lines?.length) && <section aria-label="Proposed win lines">
      <h4>Win lines to test</h4>
      <ul className="deck-review-findings">{result.win_lines!.map((line, index) => <li className="deck-review-finding" key={index}>
        <strong><CardReferenceText text={line.title} /></strong><small><CardReferenceList names={line.cards} /></small>
        <p>Setup — <CardReferenceText text={line.prerequisite} /></p><p>Outcome — <CardReferenceText text={line.outcome} /></p><p>Where it can fail — <CardReferenceText text={line.interruption} /></p>
      </li>)}</ul>
    </section>}
    <details className="deck-review-depth">
      <summary>Engine and stress analysis</summary>
      <dl className="deck-review-engine">
        {(Object.keys(engineLabels) as (keyof ReviewEngine)[]).map((key) =>
          <div key={key}><dt>{engineLabels[key]}</dt><dd><CardReferenceText text={result.engine[key]} /></dd></div>)}
      </dl>
      {findingGroups.map(({ topic, label }) => {
        const findings = result.findings.filter((finding) => finding.topic === topic);
        return findings.length ? <section key={topic} aria-label={label}>
          <h4>{label}</h4>
          <ul className="deck-review-findings">{findings.map((finding, index) => <Finding key={index} finding={finding} />)}</ul>
        </section> : null;
      })}
    </details>
    <section className="deck-review-validation" aria-label="Pinned catalog checks">
      <h4>Pinned catalog checks</h4>
      <p>{count} cards across the commander and mainboard. {catalogDay
        ? <>Oracle data as of <time dateTime={catalogDate ?? undefined}>{catalogDay}</time>.</>
        : "The catalog snapshot has no recorded update date."} The review uses static deck analysis.</p>
      {issues.length ? <ul>{issues.map((issue, index) => <li key={index}><CardReferenceText text={issue} /></li>)}</ul>
        : <p>The reported construction checks found no issues in this snapshot.</p>}
    </section>
  </section>;
}
