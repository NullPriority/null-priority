import { useLayoutEffect, useRef } from "react";
import { asRecord, cardName } from "../CardSurface";
import { LoyaltyIcon, loyaltyRule, ManaText, type LoyaltyCost } from "../ManaText";
import type { JsonValue, LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { AbilityResources } from "./AbilitySummary";
import { activationText, activationCosts } from "../tablePresentation";
import { visibleCardRules } from "../table/inspection/visibleCardRules";

type Row = { price: string; effect: string; loyalty?: LoyaltyCost; action?: LegalAction };

function printedRows(card: JsonValue, view: ProjectedView): Row[] {
  const value = asRecord(card);
  if (value.fd || value.n === "?") return [];
  const definition = view.definitions[String(value.cid ?? "")];
  const { oracle, display } = visibleCardRules(value, definition);
  const live = display.text_mode === "override" ? display.text : display.text_mode ? undefined : oracle;
  if (typeof live !== "string" || !live.trim()) return [];
  const lines = live.split(/\r?\n| \/ /).map(line => line.trim());
  const rows: Row[] = [];
  for (const [index, line] of lines.entries()) {
    const loyalty = loyaltyRule(line);
    if (loyalty) {
      rows.push({ loyalty: loyalty.cost, price: "", effect: loyalty.text });
      continue;
    }
    const match = /^(?:[^{}:]+ — )?([^:]+):\s+(.+)$/.exec(line);
    if (!match || !/^(?:\{|Pay |Sacrifice |Remove |Discard |Exile |Tap |Return |Put |Mill |[Ll]evel up )/.test(match[1])) continue;
    const level = /^Level \d+$/i.test(match[2]) && lines[index + 1];
    rows.push({ price: match[1], effect: level ? match[2] + " · " + level : match[2] });
  }
  return rows;
}

export function hasAbilityMenu(card: JsonValue, view: ProjectedView) {
  return printedRows(card, view).length > 1;
}

export function canPreviewAbilities(card: JsonValue, view: ProjectedView) {
  return printedRows(card, view).some(row => row.loyalty !== undefined || !/^Add (?:\{|one mana)/.test(row.effect));
}

// Printed text is only a preview. Never fabricate a command or substitute a
// same-cost ability. Use the current scoped offer for both price and effect.
function rowsFor(card: JsonValue, view: ProjectedView, actions: readonly LegalAction[]) {
  const name = cardName(card);
  const offers: Row[] = actions.map(action => {
    const price = asRecord(action.cost_summary as JsonValue | undefined);
    const loyalty = price.loyalty_x ? "-X" : typeof price.loyalty === "number" ? price.loyalty : undefined;
    const { effect } = activationText(action, name);
    const cost = activationCosts(action).filter(item => loyalty === undefined || !item.endsWith(" loyalty"))
      .map(item => item === "Tap this card" ? "{T}" : item).join(" · ").replace(/\} · \{/g, "}{");
    return { price: cost, effect, loyalty, action };
  });
  const printed = printedRows(card, view);
  const rows: Row[] = [];
  for (const hint of printed) {
    const found = offers.findIndex(row => row.loyalty === hint.loyalty && (row.effect === hint.effect
      || (/^Level \d+$/i.test(row.effect) && hint.effect.startsWith(row.effect + " · "))));
    if (found >= 0) {
      const row = offers.splice(found, 1)[0];
      rows.push({ ...row, effect: hint.effect });
    } else {
      rows.push(hint);
    }
  }
  return [...rows, ...offers];
}

export function PermanentAbilities({ card, view, actions, choose, close, waiting }: {
  card: JsonValue;
  view: ProjectedView;
  actions: readonly LegalAction[];
  choose: (action: LegalAction, button: HTMLButtonElement) => void;
  close: () => void;
  waiting: boolean;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const name = cardName(card);
  const loyalty = asRecord(asRecord(card).ctr).loyalty;
  const rows = rowsFor(card, view, actions);
  const walker = typeof loyalty === "number" || rows.some(row => row.loyalty !== undefined);
  useLayoutEffect(() => {
    const prior = document.activeElement;
    const node = panel.current;
    node?.focus({ preventScroll: true });
    return () => {
      if (prior instanceof HTMLElement && prior.isConnected && node?.contains(document.activeElement)) {
        prior.focus({ preventScroll: true });
      }
    };
  }, [name]);
  return <div ref={panel} role="dialog" tabIndex={-1} data-ability="picker"
    aria-label={name + (walker ? " loyalty abilities" : " abilities")}
    onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); } }}>
    <header>
      <h2>{name}</h2>
      <AbilityResources source={card} actions={actions} view={view} />
      <div className="ability-window">
        <span role="status" data-ready={actions.length > 0 || undefined}>
          {waiting ? "Will hold when available" : actions.length ? "Priority held" : "No ability available"}
        </span>
        {rows.length > 1 && <span>{rows.length} abilities</span>}
      </div>
    </header>
    <div className="ability-options">
      {rows.map(({ price, effect, loyalty, action }, index) => {
        const long = price.replace(/\{[^{}]+\}|[, ]/g, "").length > 0 || price.length > 12;
        return <button type="button" key={action?.id ?? "preview-" + index} data-long-cost={long || undefined}
          disabled={!action} onClick={event => { if (action) choose(action, event.currentTarget); }}>
          {loyalty !== undefined && <LoyaltyIcon value={loyalty} />}
          {price && <ManaText text={price} className="ability-row-cost" />}
          <ManaText text={effect} className="ability-row-effect" />
        </button>;
      })}
    </div>
    <button type="button" className="secondary-button" onClick={close}>Cancel</button>
  </div>;
}
