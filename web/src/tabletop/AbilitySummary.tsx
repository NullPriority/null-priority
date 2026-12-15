import { useLayoutEffect, useRef, type ReactNode } from "react";
import { asList, asRecord, cardName } from "../CardSurface";
import type { JsonValue, LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { LoyaltyIcon, ManaText } from "../ManaText";
import { activationText, activationCosts } from "../tablePresentation";
import "./abilitySummary.css";

// These are live inventories, never predictions about resolution.
export function AbilityResources({ source, actions, view }: {
  source?: JsonValue; actions: readonly LegalAction[]; view?: ProjectedView;
}) {
  const card = asRecord(source);
  if (!source || card.fd || card.n === "?") return null;
  const counters = asRecord(card.ctr);
  const definition = view?.definitions[String(card.cid ?? "")];
  const face = asRecord(asList(definition?.faces)[Number(card.face ?? 0)]);
  const type = String(card.t ?? face.t ?? definition?.t ?? "");
  const names = new Set<string>();
  let usesEnergy = false;
  for (const action of actions) {
    const price = asRecord(action.cost_summary as JsonValue | undefined);
    if (price.energy || price.announced_energy_reanimation) usesEnergy = true;
    for (const key of ["remove_source_counter", "place_source_counter"]) {
      const cost = asRecord(price[key]);
      if (typeof cost.counter_name === "string") names.add(cost.counter_name);
      else if (key === "remove_source_counter" && cost.schema_version === 2 && cost.counter_name === null)
        Object.keys(counters).forEach(name => names.add(name));
    }
  }
  const actor = view?.decision?.actor;
  const energy = usesEnergy && actor ? asRecord(asRecord(view?.state.players)[actor]).energy : undefined;
  const level = /\bClass\b/.test(type) ? card.class_level ?? 1 : counters.level;
  if (/\bSaga\b/.test(type)) names.add("lore");
  const loyalty = counters.loyalty;
  return <>
    {typeof loyalty === "number" && <LoyaltyIcon value={loyalty} current />}
    {typeof level === "number" && <span className="ability-resource">Level {level}</span>}
    {typeof energy === "number" && <span className="ability-resource">Energy {energy}</span>}
    {[...names].map(name => {
      if (name === "loyalty" || name === "level") return null;
      const count = counters[name] ?? 0;
      return typeof count === "number" && <span className="ability-resource" key={name}
        aria-label={`${count} ${name} counters`}>{name} ×{String(count)}</span>;
    })}
  </>;
}

function Cost({ text }: { text: string }) {
  const loyalty = /^([+−]?\d+) loyalty$/.exec(text);
  if (text === "−X loyalty") return <LoyaltyIcon value="-X" />;
  if (loyalty) return <LoyaltyIcon value={Number(loyalty[1].replace("−", "-"))} />;
  if (text === "Tap this card") return <ManaText text="{T}" />;
  if (/^(?:\{[^}]+\})+$/.test(text)) return <ManaText text={text} />;
  const compact = text.replace(/^(Sacrifice|Discard|Exile) this card$/, "$1");
  return <span className="ability-price" data-life={/^Pay \d+ life$/.test(text) || undefined}>
    <ManaText text={compact} />
  </span>;
}

export function AbilitySummary({ action, source, view, headingId, detailId, inspect, quote }: {
  action: LegalAction;
  source?: JsonValue;
  view?: ProjectedView;
  headingId?: string;
  detailId?: string;
  inspect?: (content: ReactNode) => ReactNode;
  quote?: string;
}) {
  const name = source ? cardName(source) : undefined;
  const { effect } = activationText(action, name);
  const costs = activationCosts(action, true, quote);
  const title = <span>{name || "Activated ability"}</span>;
  return <span className="ability-summary">
    <span className="ability-source" role="heading" aria-level={2} id={headingId}>
      {inspect ? inspect(title) : title}
      <AbilityResources source={source} actions={[action]} view={view} />
    </span>
    <span className="ability-description" id={detailId}>
      {effect !== name && <ManaText text={effect} className="ability-effect" />}
      {costs.length > 0 && <span className="ability-costs" role="group" aria-label="Activation cost">
        {costs.map((text, index) => <Cost key={index} text={text} />)}
      </span>}
    </span>
  </span>;
}

export function AbilityReview({ action, source, view, quote, selections, onBack, onConfirm, disabled }: {
  action: LegalAction; source?: JsonValue; view: ProjectedView; quote?: string;
  selections: { label: string; cards: string[]; payment: boolean }[];
  onBack: () => void; onConfirm: () => void; disabled: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} data-ability="review" aria-label="Confirm ability" className="ability-review"
    onCancel={event => { event.preventDefault(); onBack(); }}>
    <AbilitySummary action={action} source={source} view={view} quote={quote} />
    {selections.map(({ label, cards, payment }, i) => {
      const verb = payment ? /^(Sacrifice|Discard|Exile|Tap|Return|Reveal)\b/i.exec(label)?.[1] ?? label
        : selections.filter(row => !row.payment).length === 1 ? "Target" : label;
      return <div className="ability-receipt" key={i}>
        <span>{verb}</span> <strong>{cards.join(", ") || "None"}</strong>
      </div>;
    })}
    <div className="ability-review-actions">
      <button type="button" className="secondary-button" onClick={onBack}>Back</button>
      <button type="button" data-testid="submit-choice" disabled={disabled} onClick={onConfirm}>Confirm</button>
    </div>
  </dialog>;
}
