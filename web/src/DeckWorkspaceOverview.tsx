import { rulesAction, rulesCards } from "./deckFeedback";
import type { DeckCardSummary, EditableDeckEntry, WorkspaceDeckCheck } from "./api";
import { printingLabel } from "./CardSurface";
import { deckBoardLabels } from "./DeckEditor";
import { DeckOpeningHand } from "./DeckOpeningHand";
import { ManaText, spokenMana } from "./ManaText";
import { cardRulesPassedMessage } from "./deckSubmissionNotice";

const colorNames = { W: "White", U: "Blue", B: "Black", R: "Red", G: "Green" };
const colors = Object.keys(colorNames) as (keyof typeof colorNames)[];
const outputColors: readonly string[] = [...colors, "C"];

function ManaHistogram({ label, rows, unit }: {
  label: string;
  rows: ReadonlyArray<readonly [string, number]>;
  unit: "pip" | "source";
}) {
  const largest = Math.max(...rows.map(([, amount]) => amount), 1);
  return <ul className="deck-mana-histogram" aria-label={label}>
    {rows.map(([symbol, amount]) => {
      const printed = `{${symbol}}`;
      return <li key={symbol} aria-label={`${spokenMana(printed)}, ${amount} ${unit}${amount === 1 ? "" : "s"}`}>
        <span aria-hidden="true"><ManaText text={printed} /></span>
        <span className="deck-mana-track" aria-hidden="true"><span style={{ inlineSize: (amount / largest) * 100 + "%" }} /></span>
        <span aria-hidden="true">{amount}</span>
      </li>;
    })}
  </ul>;
}

export function DeckWorkspaceOverview({ entries, details, onSample }: {
  entries: EditableDeckEntry[];
  details: Record<string, DeckCardSummary>;
  onSample?: (hand: EditableDeckEntry[]) => void;
}) {
  const starting = entries.filter(({ board }) => board === "commander" || board === "mainboard");
  const count = starting.reduce((total, entry) => total + entry.quantity, 0);
  const curve = Array<number>(7).fill(0);
  const identity = new Set<string>();
  const coloredPips = new Map<string, number>();
  const manaSources = new Map<string, number>();
  let unclassified = 0;
  let missingSources = 0;
  for (const entry of starting) {
    const card = details[entry.name];
    if (!card) {
      unclassified += entry.quantity;
      continue;
    }
    card.color_identity?.forEach((color) => identity.add(color));
    if (card.produced_mana === undefined) missingSources += entry.quantity;
    for (const symbol of new Set(card.produced_mana)) {
      if (!outputColors.includes(symbol)) continue;
      manaSources.set(symbol, (manaSources.get(symbol) ?? 0) + entry.quantity);
    }
    for (const [, token] of card.mana_cost.matchAll(/\{([^{}]+)\}/g)) {
      const symbol = token.toUpperCase();
      if (!symbol.split("/").some((component) => Object.hasOwn(colorNames, component))) continue;
      coloredPips.set(symbol, (coloredPips.get(symbol) ?? 0) + entry.quantity);
    }
    if (!card.type_line.split(" — ")[0].split(" ").includes("Land")) {
      curve[Math.max(0, Math.min(6, Math.floor(card.mana_value)))] += entry.quantity;
    }
  }
  const highest = Math.max(...curve, 1);
  const pipSymbols = [
    ...colors.filter((color) => coloredPips.has(color)),
    ...[...coloredPips.keys()].filter((symbol) => !Object.hasOwn(colorNames, symbol)).sort(),
  ];
  const pipRows = pipSymbols.map((symbol) => [symbol, coloredPips.get(symbol)!] as const);
  const sourceRows = outputColors.filter((symbol) => manaSources.has(symbol))
    .map((symbol) => [symbol, manaSources.get(symbol)!] as const);
  return <aside className="deck-workspace-overview" aria-labelledby="deck-workspace-overview-title">
    <h3 id="deck-workspace-overview-title">Deck overview</h3>
    <dl className="deck-workspace-metrics">
      <div><dt>Starting deck</dt><dd>{count} / 100</dd></div>
      <div><dt>Commander</dt><dd>{starting.filter(({ board }) => board === "commander").map(({ name }) => name).join(" and ") || "Choose a commander"}</dd></div>
      <div><dt>Colors in deck</dt><dd aria-label={colors.filter((color) => identity.has(color)).map((color) => colorNames[color]).join(", ") || undefined}>
        {identity.size ? <ManaText text={colors.filter((color) => identity.has(color)).map((color) => `{${color}}`).join("")} />
          : starting.length && !unclassified ? "Colorless" : "Awaiting card details"}
      </dd></div>
    </dl>
    <h4>Mana curve</h4>
    <ol className="deck-mana-curve" aria-label="Nonland cards by mana value">
      {curve.map((amount, value) => <li key={value} aria-label={`${value === 6 ? "6 or more" : value} mana, ${amount} cards`}>
        <span>{amount}</span><div style={{ blockSize: (amount / highest) * 48 + "px" }} />
        <small>{value === 6 ? "6+" : value}</small>
      </li>)}
    </ol>
    <h4>Colored mana pips</h4>
    {pipRows.length ? <ManaHistogram label="Colored mana pips by printed symbol" rows={pipRows} unit="pip" />
      : <p>No colored pips in known costs.</p>}
    {pipSymbols.some((symbol) => symbol.includes("/")) && <small>Hybrid and Phyrexian symbols have separate counts.</small>}
    <h4>Mana production</h4>
    {sourceRows.length ? <>
      <ManaHistogram label="Catalog mana sources by possible output" rows={sourceRows} unit="source" />
      <small>Counts use possible outputs listed in the catalog. A card can count under several colors, and its ability may have conditions.</small>
    </> : <p>No mana sources listed in known card details.</p>}
    {missingSources > 0 && <small>{missingSources} {missingSources === 1 ? "copy needs" : "copies need"} mana source details.</small>}
    {unclassified > 0 && <small>{unclassified} {unclassified === 1 ? "card needs" : "cards need"} catalog details.</small>}
    <DeckOpeningHand entries={entries} details={details} onSample={onSample} />
  </aside>;
}

export function DeckCheckResults({ entries, check, checking, checkProblem, onReviewRow }: {
  entries: EditableDeckEntry[];
  check?: WorkspaceDeckCheck | null;
  checking?: boolean;
  checkProblem?: string;
  onReviewRow: (index: number) => void;
}) {
  const preflight = check?.preflight;
  const affected = preflight?.affected_rows ?? [];
  const extra = rulesCards(preflight, affected.map(({ index }) => entries[index]?.name ?? ""));
  const reviewCount = affected.length + extra.length;
  const behaviorReady = preflight?.card_behavior_ready ?? preflight?.card_rules_ready;
  return <section className="deck-check-results" aria-label="Current checks" aria-live="polite">
    {check ? <>
      {check.issues.length === 0 && check.legality_issues.length === 0 && <p>Commander legality passed.</p>}
      {check.issues.length > 0 && <ul>{check.issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>}
      {check.legality_issues.length > 0 && <ul>{check.legality_issues.map(({ message, confirmable }) =>
        <li key={message}>{message}{confirmable ? " Confirm the preview card at the table." : ""}</li>)}</ul>}
      {preflight && (
        !preflight.data_integrity_issue && reviewCount === 0 && preflight.programs_ready !== false && (preflight.card_rules_ready || preflight.trusted_only_ready)
          ? <p className="success-banner deck-rules-status" role="status">{cardRulesPassedMessage}</p>
          : <strong className="deck-rules-status">{preflight.data_integrity_issue ? "Card data review needed"
            : reviewCount > 0 || preflight.programs_ready === false || !behaviorReady ? "Rules review needed" : "Card behavior checks passed."}</strong>
      )}
      {preflight?.data_integrity_issue && <ul>{preflight.data_integrity_blockers?.map((issue, index) =>
        <li key={index}>{issue.card} · Card text or rulings changed. Replace this card and recheck, or wait for verification.</li>)}</ul>}
      {reviewCount > 0 && <details open>
        <summary>{reviewCount} {reviewCount === 1 ? "entry needs" : "entries need"} rules review</summary>
        {preflight?.programs_ready === false && <p>{rulesAction}</p>}
        <ul className="deck-rules-review-list" aria-label="Deck entries needing rules review">
          {affected.map(({ index, reasons }) => {
            const entry = entries[index];
            if (!entry) return null;
            const label = [
              entry.name, deckBoardLabels[entry.board], printingLabel({ printing: entry.printing ?? {} }),
            ].filter(Boolean).join(" · ");
            return <li key={index}>
              <button type="button" className="link-button" onClick={() => onReviewRow(index)}>{label}</button>
              <small>{reasons.join(" · ")}</small>
            </li>;
          })}
          {extra.map(({ name, reasons }) => <li key={name}>{name}<small>{reasons.join(" · ")}</small></li>)}
        </ul>
      </details>}
    </> : checking ? <p role="status">Checking Commander legality and rules coverage…</p>
      : checkProblem ? <p role="alert">{checkProblem} Run the deck checks again to retry.</p>
      : <p>Check legality and card coverage to see whether this deck is ready to play.</p>}
  </section>;
}
