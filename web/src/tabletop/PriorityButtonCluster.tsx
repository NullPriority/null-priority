import { useId, useState, type ReactNode } from "react";
import type { useTablePriority } from "../useTablePriority";
import type { Decision, LegalAction } from "../generated/protocol";
import { openingActionLabel, type ActionWindow } from "../tablePresentation";
import type { ProjectedView } from "../protocol";
import { list, record, executableChoices, validateChoices, type ChoiceValues } from "../choices";
import { nextPriorityPhase, type PriorityDestination } from "./priorityAdvance";
import { useOpeningReadiness } from "./useOpeningReadiness";
import { PriorityPrompt } from "./PriorityPrompt";
import styles from "./priorityCluster.module.css";

export function PriorityButtonCluster({ primary, secondary, prompt, layout = "turn" }: {
  prompt?: ReactNode;
  primary: ReactNode; secondary?: ReactNode; layout?: "turn" | "opening-hand" | "attack" | "block" | "hand";
}) {
  const openingHand = layout === "opening-hand";
  const primaryRow = <div className={styles.primary}>{primary}</div>;
  return <div className={styles.cluster} role="group"
    aria-label={layout === "hand" ? "Hand actions" : openingHand ? "Opening hand actions" : layout === "attack" ? "Attack actions" : layout === "block" ? "Block actions" : "Turn actions"}
    data-meridian-action-cluster={layout === "turn" || undefined}
    data-meridian-attack-actions={layout === "attack" || undefined}
    data-meridian-opening-actions={openingHand || undefined}>
    {prompt}
    {openingHand && primaryRow}
    {secondary && <div className={styles.secondary} data-meridian-secondary-actions={layout === "turn" || undefined}>{secondary}</div>}
    {!openingHand && primaryRow}
  </div>;
}

export function MeridianOpeningHandActions({ actions, disabled, choose, handSize = 0, revealHand, decision }: {
  decision?: Decision;
  handSize?: number;
  revealHand?: () => void;
  actions: readonly LegalAction[];
  disabled: boolean;
  choose: (action: LegalAction, opener: HTMLButtonElement) => void;
}) {
  const {control, ready} = useOpeningReadiness(handSize, !!revealHand);
  if (revealHand) return <PriorityButtonCluster layout="opening-hand" primary={
    <button type="button" onClick={revealHand}>Review hand</button>
  }/>;
  const keep = actions.find(action => action.action === "keep");
  const mulligan = actions.find(action => action.action === "mulligan");
  const button = (action: LegalAction) => <button type="button" data-testid={`action-${action.id}`}
    ref={action === (keep ?? mulligan) ? control : undefined} aria-busy={!ready || undefined}
    disabled={disabled || !ready} onClick={event => choose(action, event.currentTarget)}>
    {!ready && action === keep ? "Dealing…" : openingActionLabel(action, decision)}
  </button>;
  return <PriorityButtonCluster layout="opening-hand" primary={keep && button(keep)} secondary={mulligan && button(mulligan)} />;
}

export function useHandChoice(view: ProjectedView | null, submit: (action: LegalAction, choices: ChoiceValues) => boolean) {
  const [draft, setDraft] = useState<{ key: string; cards: string[] }>();
  const decision = view?.decision;
  if (!view || !decision?.cap || !decision.actor || view.principal !== "pilot:" + decision.actor || decision.legal_actions.length !== 1) return;
  const bottom = decision.kind === "mulligan.bottom";
  if (!bottom && decision.kind !== "cleanup.discard") return;
  const action = decision.legal_actions[0];
  const form = action.form;
  const field = form?.fields[0];
  if (action.action !== (bottom ? "bottom" : "discard") || form?.v !== 1 || form.fields.length !== 1
      || field?.name !== "cards" || field.control !== "refs" || field.minimum !== field.maximum
      || typeof field.minimum !== "number" || field.minimum < 1) return;
  const count = field.minimum;
  const hand = list(record(record(view.state.players)[decision.actor]).hand).map(card => record(card).id);
  const options = list(field.options).map(record).filter(option => option.available !== false)
    .map(option => option.value).filter(ref => !Array.isArray(field.legal_refs) || field.legal_refs.includes(ref));
  if (options.length < count || !options.every(ref => typeof ref === "string" && hand.includes(ref))) return;
  const key = JSON.stringify([record(view.state.game).id, view.principal, view.timeline, decision.id, action.id, count, options]);
  const cards = draft?.key === key ? draft.cards : [];
  const valid = cards.length === count && !validateChoices(form, { cards }).length;
  return {
    cards, count, bottom, valid,
    select(ref: string) {
      if (!options.includes(ref)) return;
      const next = cards.includes(ref) ? cards.filter(id => id !== ref)
        : count === 1 ? [ref] : cards.length < count ? [...cards, ref] : cards;
      setDraft({ key, cards: next });
    },
    confirm() {
      if (valid) submit(action, executableChoices(form, { cards }));
    },
  };
}

export function HandChoiceControls({ choice, disabled }: {
  choice: NonNullable<ReturnType<typeof useHandChoice>>; disabled: boolean;
}) {
  const { cards, count, bottom } = choice;
  return <div data-meridian-hand-choice className={styles.handChoice}>
    <span role="status">Select {count} {count === 1 ? "card" : "cards"} to {bottom ? "put on the bottom" : "discard"} · {cards.length}/{count}</span>
    <PriorityButtonCluster layout="hand" primary={<button type="button" data-testid="submit-choice"
      disabled={disabled || !choice.valid} onClick={choice.confirm}>{bottom ? "Put on bottom" : "Confirm discard"}</button>} />
  </div>;
}

export function MeridianPriorityActions({ actions, window, disabled, canAdvance, advance, turnPass, stopMenu, choose, guidedAction, prompt, labelFor }: {
  prompt?: ReturnType<typeof useTablePriority>["priorityPrompt"];
  labelFor?: (ref: string) => string;
  guidedAction?: string;
  actions: readonly LegalAction[];
  window: ActionWindow;
  disabled: boolean;
  canAdvance: boolean;
  turnPass: ReturnType<typeof useTablePriority>["turnPassControl"];
  stopMenu?: Pick<ReturnType<typeof useTablePriority>, "stopSummary" | "phaseStopCount">;
  advance: (target: PriorityDestination) => void;
  choose: (action: LegalAction, opener: HTMLButtonElement) => void;
}) {
  const promptId = useId();
  const pass = actions.find(action => action.action === "pass");
  // A guided Combat or End turn advances by passing this window only.
  // The lesson stops again at the next required decision, including attacks.
  if (guidedAction !== undefined) return <PriorityButtonCluster primary={
    <button type="button" data-testid={pass && guidedAction ? `action-${pass.id}` : "meridian-waiting-action"}
      aria-label={guidedAction || "Waiting for priority"} disabled={disabled || !pass || !guidedAction}
      onClick={event => { if (pass && guidedAction) choose(pass, event.currentTarget); }}>{guidedAction}</button>
  } />;
  const ownTurn = window.activeSeat !== "" && window.activeSeat === window.ownSeat;
  const next = ownTurn ? nextPriorityPhase(window.phase) : undefined;
  const label = pass ? window.stackDepth > 0 ? "Resolve" : "Pass priority" : "";
  const untilTurn = turnPass && <>
    {!turnPass.selected && stopMenu && <button type="button" data-testid="turn-action-stops"
      title="Choose a stop and pass until it occurs" onClick={() => {
        const summary = stopMenu.stopSummary.current;
        summary?.focus();
        if (summary && !summary.closest("details")?.open) summary.click();
      }}>Stops{stopMenu.phaseStopCount > 0 && " " + stopMenu.phaseStopCount}</button>}
    <button type="button" data-turn-pass={turnPass.paused ? "paused" : turnPass.selected ? "passing" : "ready"}
      disabled={turnPass.disabled} onClick={turnPass.onClick}
      title={turnPass.selected ? "Cancel passing and hold your next priority."
        : "Pass until your turn. Pause for selected stops, possible ways to save a permanent, and required choices. Click again to cancel."}>
      {turnPass.destination ? "Until " + turnPass.destination + " · Cancel" : turnPass.selected ? turnPass.paused ? "Pass paused · Cancel" : "Passing until my turn · Cancel" : "Pass until my turn"}
      {turnPass.paused && <small>{turnPass.paused}</small>}
    </button>
  </>;
  if (!pass && untilTurn) return <PriorityButtonCluster primary={untilTurn} />;
  const companion = actions.find(action => action.action === "companion_to_hand");
  const price = companion?.requirements;
  const amount = price && typeof price === "object" && "GENERIC" in price ? price.GENERIC : undefined;
  const notice = pass && !disabled && prompt && labelFor
    ? <PriorityPrompt key={prompt.key} id={promptId} prompt={prompt} labelFor={labelFor}
        resolving={window.stackDepth > 0} compact={!stopMenu} untilTurn={!!turnPass && !turnPass.selected} />
    : undefined;
  return <PriorityButtonCluster prompt={notice} primary={<>
    {companion && <button type="button" data-testid={"action-" + companion.id} disabled={disabled}
      onClick={event => choose(companion, event.currentTarget)}>
      Companion to hand{typeof amount === "number" && " · Pay " + amount}
    </button>}
    <button type="button" data-testid={pass ? `action-${pass.id}` : "meridian-waiting-action"}
      aria-describedby={notice ? promptId : undefined} data-priority-needed={notice ? "" : undefined}
      data-resolve-pass={pass && window.stackDepth > 0 ? "true" : undefined}
      aria-label={label || "Waiting for priority"} disabled={disabled || !pass}
      onClick={event => { if (pass) choose(pass, event.currentTarget); }}>{label}</button>
  </>} secondary={untilTurn ?? (ownTurn && <>
    <button type="button" disabled={disabled || !canAdvance || !next}
      onClick={() => { if (next) advance(next.target); }}>{next?.label ?? "Next phase"}</button>
    <button type="button" disabled={disabled || !canAdvance} title="Pass through this turn only, skipping optional attacks."
      onClick={() => advance("next_turn")}>End turn</button>
  </>)} />;
}
