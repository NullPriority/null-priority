import type { JsonValue, LegalAction } from "../../generated/protocol";
import { list, record } from "../../choices";
import { LoyaltyIcon, loyaltyRule, ManaText } from "../../ManaText";
import { activationCostLabel, activationText } from "../../tablePresentation";
import { equipActivationCost } from "../../tablePresentation/actions";
import type { RuleLine } from "./ruleChanges";
import "./inline-activation.css";

type Activation = {
  ref: string;
  text: string;
  cost: string;
  effect: string;
  line?: number;
  queueable?: boolean;
  reason?: string;
  offers: LegalAction[];
};

export type ActivationControls = {
  rows: Activation[];
  selected?: string;
  disabled?: boolean;
  choose: (offer: LegalAction, button: HTMLButtonElement) => void;
  queue?: (ref: string, label: string) => void;
};

// A descriptor identifies the ability. Its full source line only controls
// placement. Never bind a command by parsing or comparing prices or effects.
export function activationRows(card: JsonValue, offers: LegalAction[]): Activation[] {
  const source = record(card);
  if (source.fd || source.n === "?") return [];
  const rows: Activation[] = [];
  const available = offers.filter(action => action.action === "activate" && action.source === source.id);
  const descriptors = list(source.activation_rows).map(record);
  for (const { ref, text, cost, effect, line, queueable, reason } of descriptors) {
    if (typeof ref !== "string" || !ref || typeof text !== "string" || typeof cost !== "string"
      || typeof effect !== "string" || descriptors.filter(row => row.ref === ref).length !== 1) continue;
    rows.push({ ref, text, cost, effect, reason: typeof reason === "string" ? reason : undefined,
      queueable: queueable !== false && !reason, line: typeof line === "number" ? line : undefined,
      offers: available.filter(offer => offer.ability === ref) });
  }
  // Older projections and special offers still have an authoritative form.
  for (const offer of available) {
    if (rows.some(row => row.offers.includes(offer))) continue;
    const { effect } = activationText(offer, String(source.n ?? ""));
    const cost = activationCostLabel(offer);
    rows.push({ ref: "", text: "", cost, effect, offers: [offer] });
  }
  return rows;
}

export function placeActivations(rows: Activation[], groups: RuleLine[][]) {
  const inline = new Map<number, Activation>();
  const extra: Activation[] = [];
  for (const row of rows) {
    const matches = groups.flatMap((group, index) => group.length === 1 && group[0].change !== "removed"
      && group[0].text === row.text.trim() ? [index] : []);
    const index = matches.length === 1 ? matches[0] : row.line;
    if (index === undefined || !matches.includes(index) || inline.has(index)) extra.push(row);
    else inline.set(index, row);
  }
  return { inline, extra };
}

export function InlineActivation({ row, controls, added }: {
  row: Activation; controls: ActivationControls; added?: boolean;
}) {
  const loyalty = loyaltyRule(row.text);
  const choices = row.offers.length ? row.offers : [undefined];
  return <>{choices.map(offer => {
    const queue = !offer && row.queueable && row.ref && controls.queue;
    const selected = !!offer && controls.selected === offer.id;
    const detail = offer ? activationCostLabel(offer) : row.cost;
    const liveEquip = offer && equipActivationCost(offer);
    const state = selected ? "selected" : controls.disabled ? "blocked" : offer ? "ready" : queue ? "queue" : "blocked";
    const reason = controls.disabled ? "Finish the current choice first." : row.reason ?? "Wait for a legal activation window.";
    const label = row.text || [row.cost, row.effect].filter(Boolean).join(": ");
    return <button type="button" key={offer?.id ?? row.ref} className="inline-activation"
      data-activation={row.ref || offer?.id} data-rule-change={added ? "added" : undefined}
      data-selected={selected || undefined} data-availability={state}
      aria-disabled={controls.disabled || (!offer && !queue)} aria-description={state==="blocked" ? reason : undefined}
      onClick={event => {
        if (controls.disabled) return;
        if (offer) controls.choose(offer, event.currentTarget);
        else if (queue) queue(row.ref, label);
      }}>
      {loyalty && <LoyaltyIcon value={loyalty.cost} />}
      <span>
        {liveEquip && <span className="activation-effective"><ManaText text={detail} /></span>}
        <ManaText text={liveEquip ? row.effect : loyalty ? loyalty.text : label} />
        <small>
          <svg aria-hidden="true" viewBox="0 0 16 16" width="13" height="13" fill="none"
            stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            {state==="blocked" ? <><rect x="3" y="7" width="10" height="7" rx="1.6"/><path d="M5 7V5a3 3 0 0 1 6 0v2"/></>
              : state==="queue" ? <><circle cx="8" cy="8" r="6"/><path d="M8 4v4l3 1.5"/></>
              : state==="selected" ? <path d="m3 8 3 3 7-7"/> : <path d="M5 3v10l8-5z" fill="currentColor"/>}
          </svg>
          {state==="selected" ? "Selected" : state==="ready" ? "Activate" : state==="queue" ? "Queue" : "Unavailable"}
          {state==="blocked" && <span className="ability-disabled-reason">{reason}</span>}
          {offer && row.offers.length>1 && <span> · {offer.label}</span>}
          {state==="ready" && detail && !liveEquip && <span className="activation-preview"> · <ManaText text={detail} /></span>}
        </small>
      </span>
    </button>;
  })}</>;
}
