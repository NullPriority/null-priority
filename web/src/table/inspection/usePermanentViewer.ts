import { useLayoutEffect, useMemo, useState } from "react";
import type { JsonValue, LegalAction } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import { list, record } from "../../choices";
import { requiresManaPaymentChoice } from "../../tableAutomation";
import { boardActivation } from "../../tabletop/scene/boardInteraction";
import { activationRows, type ActivationControls } from "./InlineActivation";

type Choose = (action: LegalAction, opener?: HTMLElement, review?: boolean) => void;
type ViewerOptions = {
  view: ProjectedView | null;
  tabletop: boolean;
  manualMana: boolean;
  selectedAction: LegalAction | null;
  clearInspectionPin: () => void;
  inspect: (card: JsonValue) => void;
  context: (card: JsonValue) => void;
  choose: Choose;
  alternatives: (actions: LegalAction[]) => void;
};

export function usePermanentViewer({
  view, tabletop, manualMana, selectedAction, clearInspectionPin, inspect, context, choose, alternatives,
}: ViewerOptions) {
  const [pin, setPin] = useState<{ ref: string; incarnation: JsonValue; scope: string }>();
  const scope = JSON.stringify([view?.principal, view?.timeline]);
  const battlefield = useMemo(() => {
    const cards = new Map<string, JsonValue>();
    if (tabletop && view) for (const player of Object.values(record(view.state.players))) {
      for (const card of list(record(player).bf)) {
        const ref = record(card).id;
        if (typeof ref === "string") cards.set(ref, card);
      }
    }
    return cards;
  }, [tabletop, view]);
  const source = selectedAction?.action === "activate" ? String(selectedAction.source ?? selectedAction.card ?? "") : "";
  const pinned = pin && scope === pin.scope && battlefield.has(pin.ref)
    && (record(battlefield.get(pin.ref)).incarnation ?? null) === pin.incarnation ? pin.ref : undefined;
  const abilityRef = source && battlefield.has(source) ? source : pinned;
  const holdForAbility = !!abilityRef && view?.decision?.legal_actions.some(action =>
    action.action === "activate" && (action.source ?? action.card) === abilityRef
      && (!action.mana_ability || manualMana || requiresManaPaymentChoice(action)));
  function clear() { setPin(undefined); }
  useLayoutEffect(() => {
    if (!pinned) { if (pin) setPin(undefined); return; }
    if (selectedAction) return;
    function unpin(event: KeyboardEvent) {
      if (event.key === "Escape" && !event.defaultPrevented && !document.querySelector('[aria-modal="true"]')) clear();
    }
    window.addEventListener("keydown", unpin);
    return () => window.removeEventListener("keydown", unpin);
  }, [pin, pinned, selectedAction]);

  function pinCard(card: JsonValue) {
    const row = record(card);
    if (typeof row.id !== "string" || !battlefield.has(row.id)) return;
    clearInspectionPin();
    inspect(card);
    setPin({ ref: row.id, incarnation: row.incarnation ?? null, scope });
  }

  function chooseCardAction(actions: LegalAction[], card?: JsonValue, opener?: HTMLElement) {
    if (card) inspect(card);
    const [action] = actions;
    if (tabletop && card && action && actions.every(item => item.action === "activate")
      && (actions.length > 1 || !action.mana_ability || requiresManaPaymentChoice(action))) {
      if (battlefield.has(String(record(card).id))) pinCard(card);
      else alternatives(actions);
    } else if (actions.length === 1) choose(action, opener);
    else if (actions.length > 1) alternatives(actions);
  }

  function selectCardActions(actions: LegalAction[], card: JsonValue) {
    const [action] = actions;
    if (actions.length === 1 && action.action === "play_land" && !action.form) return choose(action);
    inspect(card);
    context(card);
    alternatives([]);
  }

  function selectPermanentActions(actions: LegalAction[], card: JsonValue) {
    if (!actions.length || !actions.every(action => action.action === "activate")) return selectCardActions(actions, card);
    const current = document.activeElement;
    const ref = record(card).id;
    const opener = typeof ref === "string" && current instanceof HTMLElement && current.dataset.cardRef === ref
      ? current : undefined;
    chooseCardAction(actions, card, opener);
  }

  function controls({ offers, current, enabled, owns, queue, close }: {
    offers: LegalAction[]; current: () => boolean; enabled: boolean; owns: boolean;
    queue: (card: JsonValue, ref: string, label: string) => void; close: () => void;
  }) {
    return (value: JsonValue | undefined): ActivationControls | undefined => {
      const ref = record(value).id;
      const card = typeof ref === "string" && battlefield.get(ref);
      if (!card || record(card).fd || record(card).n === "?") return;
      const rows = activationRows(card, owns ? offers : []);
      if (!rows.length) return;
      return {
        rows, disabled: !enabled, selected: source ? selectedAction?.id : undefined,
        choose(offer, button) {
          if (!enabled || !current() || !owns || !view?.decision?.legal_actions.some(item => item.id === offer.id)) return;
          const price = record(offer.cost_summary as JsonValue);
          const simple = offer.mana_ability && !offer.form && price.tap === 1 && Object.keys(price).length === 1;
          close();
          pinCard(card);
          choose(offer, button, !simple);
        },
        queue: !owns && enabled ? (ability, label) => {
          if (!current()) return;
          close();
          pinCard(card);
          queue(card, ability, label);
        } : undefined,
      };
    };
  }
  function toggleCard(value: JsonValue) {
    if (pinned && pinned === record(value).id) clear();
    else pinCard(value);
  }
  return { toggleCard, abilityRef, abilityCard: abilityRef ? battlefield.get(abilityRef) : undefined, pinCard, clear,
    holdForAbility, controls, chooseCardAction, selectCardActions, selectPermanentActions };
}

export function permanentInteractions(options: Parameters<typeof boardActivation>[0] & {
  pin: (card: JsonValue) => void; manualMana: boolean; playback: boolean;
  reviewing: boolean; showCardActions: boolean; spectator: boolean;
}) {
  const { selection, current, cards, actionsForCard, pin, manualMana, playback, reviewing, showCardActions, spectator } = options;
  const activateBoard = boardActivation(options);
  function directMana(ref: string) {
    const offers = actionsForCard(ref);
    return offers.length === 1 && !requiresManaPaymentChoice(offers[0])
      && (offers[0].mana_ability === true || offers[0].action === "undo_mana");
  }
  return {
    directMana: manualMana && !selection && !spectator && !playback ? directMana : undefined,
    activate(placement: Parameters<typeof activateBoard>[0], individual?: Parameters<typeof activateBoard>[1], singleClick?: boolean) {
      if (playback || !current()) return;
      const id = (individual ?? placement.card)?.id;
      const card = id && cards.get(id);
      if (id && card && !placement.zone && !selection && !reviewing) {
        const immediate = !singleClick && manualMana && directMana(id) && showCardActions;
        if (!immediate && actionsForCard(id).every(action => action.action === "activate" || action.action === "undo_mana")) {
          pin(card);
          return;
        }
      }
      activateBoard(placement, individual);
    },
  };
}
