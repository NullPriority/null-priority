import type { ReactNode } from "react";
import type { useTablePriority } from "../useTablePriority";
import type { LegalAction } from "../generated/protocol";
import { actionTitle, type ActionWindow } from "../tablePresentation";
import { nextPriorityPhase, type PriorityDestination } from "./priorityAdvance";
import { useOpeningReadiness } from "./useOpeningReadiness";
import styles from "./priorityCluster.module.css";

export function PriorityButtonCluster({ primary, secondary, layout = "turn" }: {
  primary: ReactNode; secondary?: ReactNode; layout?: "turn" | "opening-hand" | "attack" | "block";
}) {
  const openingHand = layout === "opening-hand";
  const primaryRow = <div className={styles.primary}>{primary}</div>;
  return <div className={styles.cluster} role="group"
    aria-label={openingHand ? "Opening hand actions" : layout === "attack" ? "Attack actions" : layout === "block" ? "Block actions" : "Turn actions"}
    data-meridian-action-cluster={layout === "turn" || undefined}
    data-meridian-attack-actions={layout === "attack" || undefined}
    data-meridian-opening-actions={openingHand || undefined}>
    {openingHand && primaryRow}
    {secondary && <div className={styles.secondary} data-meridian-secondary-actions={layout === "turn" || undefined}>{secondary}</div>}
    {!openingHand && primaryRow}
  </div>;
}

export function MeridianOpeningHandActions({ actions, disabled, choose, handSize = 0, revealHand }: {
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
    {!ready && action === keep ? "Dealing…" : actionTitle(action)}
  </button>;
  return <PriorityButtonCluster layout="opening-hand" primary={keep && button(keep)} secondary={mulligan && button(mulligan)} />;
}

export function MeridianPriorityActions({ actions, window, disabled, canAdvance, advance, turnPass, stopMenu, choose, guidedAction }: {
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
        : "Pass unchanged optional abilities until your next turn. Stop for new responses, selected stops and required choices."}>
      {turnPass.destination ? "Until " + turnPass.destination + " · Cancel" : turnPass.selected ? turnPass.paused ? "Pass paused · Cancel" : "Passing until my turn · Cancel" : "Pass until my turn"}
      {turnPass.paused && <small>{turnPass.paused}</small>}
    </button>
  </>;
  if (!pass && untilTurn) return <PriorityButtonCluster primary={untilTurn} />;
  return <PriorityButtonCluster primary={
    <button type="button" data-testid={pass ? `action-${pass.id}` : "meridian-waiting-action"}
      data-resolve-pass={pass && window.stackDepth > 0 ? "true" : undefined}
      aria-label={label || "Waiting for priority"} disabled={disabled || !pass}
      onClick={event => { if (pass) choose(pass, event.currentTarget); }}>{label}</button>
  } secondary={untilTurn ?? (ownTurn && <>
    <button type="button" disabled={disabled || !canAdvance || !next}
      onClick={() => { if (next) advance(next.target); }}>{next?.label ?? "Next phase"}</button>
    <button type="button" disabled={disabled || !canAdvance} title="Pass through this turn only, skipping optional attacks."
      onClick={() => advance("next_turn")}>End turn</button>
  </>)} />;
}
