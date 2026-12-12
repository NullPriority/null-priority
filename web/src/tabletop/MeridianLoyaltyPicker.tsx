import { useLayoutEffect, useRef } from "react";
import { asList, asRecord, cardName } from "../CardSurface";
import { LoyaltyIcon, loyaltyRule, ManaText, type LoyaltyCost } from "../ManaText";
import type { JsonValue, LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { actionTitle } from "../tablePresentation";
import styles from "./meridianFrame.module.css";

function offeredLoyalty(action: LegalAction): LoyaltyCost | undefined {
  if (action.action !== "activate") return;
  const price = asRecord(action.cost_summary as JsonValue | undefined);
  if (price.loyalty_x === true) return "-X";
  return typeof price.loyalty === "number" ? price.loyalty : undefined;
}

function abilitiesFor(card: JsonValue, view: ProjectedView, actions: readonly LegalAction[]) {
  const value = asRecord(card);
  const name = cardName(card);
  const definition = typeof value.cid === "string" ? view.definitions[value.cid] : undefined;
  const face = asRecord(asList(definition?.faces)[Number(value.face ?? 0)]);
  const oracle = String(value.o ?? face.o ?? definition?.o ?? "");
  const printed = oracle.split(/\r?\n| \/ /).map(line => loyaltyRule(line.trim())).filter(rule => rule !== undefined);
  const available = actions.flatMap(action => {
    const cost = offeredLoyalty(action);
    return cost === undefined ? [] : [{ cost, text: actionTitle(action).replace(name + " — ", ""), action }];
  });
  const rows = printed.map(rule => {
    const sameCost = available.filter(offer => offer.cost === rule.cost);
    const matching = sameCost.find(offer => offer.text === rule.text)
      ?? (sameCost.length === 1 && printed.filter(ability => ability.cost === rule.cost).length === 1 ? sameCost[0] : undefined);
    if (matching) available.splice(available.indexOf(matching), 1);
    return { ...rule, action: matching?.action };
  });
  return [...rows, ...available];
}

export function MeridianLoyaltyPicker({ card, view, actions, choose, close }: {
  card: JsonValue;
  view: ProjectedView;
  actions: readonly LegalAction[];
  choose: (action: LegalAction) => void;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => { dialog.current?.showModal(); }, []);
  const name = cardName(card);
  const loyalty = asRecord(asRecord(card).ctr).loyalty;
  const abilities = abilitiesFor(card, view, actions);
  const otherActions = actions.filter(action => offeredLoyalty(action) === undefined);
  return <dialog ref={dialog} className={styles.loyaltyPicker} aria-label={name + " loyalty abilities"}
    onCancel={event => { event.preventDefault(); close(); }}>
    <header>
      <h2>{name}</h2>
      {typeof loyalty === "number" && <LoyaltyIcon value={loyalty} current />}
      <button type="button" className="secondary-button" onClick={close}>Close</button>
    </header>
    {abilities.length === 0 && <p>No loyalty abilities are available.</p>}
    {abilities.map(({ cost, text, action }, index) => <button type="button" key={action?.id ?? index}
      disabled={!action} onClick={() => { if (action) choose(action); }}>
      <LoyaltyIcon value={cost} /><ManaText text={text} />
    </button>)}
    {otherActions.map(action => <button type="button" key={action.id} onClick={() => choose(action)}>
      <ManaText text={actionTitle(action)} />
    </button>)}
  </dialog>;
}
