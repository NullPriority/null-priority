import { asList, asRecord } from "./CardSurface.tsx";
import { validateChoices, type ChoiceValues } from "./choices.ts";
import type { LegalAction } from "./generated/protocol.ts";
import type { ProjectedView } from "./protocol.ts";
import {
  activationStopSignature,
  isIgnoredActivation,
  type PriorityActivity,
  type TurnYieldScope,
} from "./tableAutomation.ts";
import type { TablePreferences } from "./tablePreferences.ts";
import { tableSeat } from "./SeatLabel.tsx";
import { meridianPriorityActivity, type MeridianPriorityActivity } from "./tabletop/priorityActivity.ts";

export type PriorityObservation = PriorityActivity & { meridian?: MeridianPriorityActivity };
export type PriorityStopSelection = Pick<TablePreferences, "priorityStops" | "seatPriorityStops">;
// The explicit off-turn shortcut yields optional responses until the
// player's turn. Chosen stops, legal saves and required choices suspend it.
export type TableTurnYield = TurnYieldScope & { stopsOnly?: boolean };
export type MatchStopDraft = { scope: string; stops: PriorityStopSelection; retainManualHold: boolean };

export function publicPriorityActivity(view: ProjectedView | null, meridian: boolean): PriorityObservation {
  const stack = asList(view?.state.stack).map(asRecord);
  const zones = Object.entries(asRecord(view?.state.players)).sort(([a], [b]) => a.localeCompare(b)).map(([seat, player]) => [
    seat, asList(asRecord(player).gy).map((card) => String(asRecord(card).id)).sort(),
  ] as const);
  const graveyardRefs = new Set(zones.flatMap(([, refs]) => refs));
  return {
    stack: stack.map((item) => String(item.id)),
    meridian: meridian ? meridianPriorityActivity(view) : undefined,
    graveyard: JSON.stringify([asRecord(view?.state.turn).graveyard_activity ?? 0, zones]),
    graveyardStack: stack.filter((item) => item.from === "graveyard" || item.graveyard_interaction === true
      || asList(item.targets).some((target) => graveyardRefs.has(String(target)))).map((item) => String(item.id)),
  };
}

export function emptyAttackOffer(decision?: ProjectedView["decision"]) {
  if (decision?.kind !== "combat.attackers" || decision.ctx?.allows_empty_attack !== true) return null;
  const attacks = decision.legal_actions.filter((action) => action.action === "attack");
  if (attacks.length !== 1) return null;
  const [action] = attacks;
  const form = action.form;
  const choices: ChoiceValues = { attackers: {} };
  if (form?.v !== 1 || !form.fields.some((field) => field.name === "attackers" && field.control === "assignment_map")
    || validateChoices(form, choices).length) return null;
  return { action, choices };
}

export function readSavedConcession(concessionKey: string, gameId: string): TableTurnYield | null {
  try {
    const saved = asRecord(JSON.parse(sessionStorage.getItem(concessionKey) ?? "null"));
    const seat = tableSeat(saved.seat);
    const startedTurn = saved.startedTurn;
    if (seat && typeof startedTurn === "number" && Number.isSafeInteger(startedTurn) && startedTurn > 0) {
      return { gameId, seat, startedTurn, releasedPoint: null, concedeAtReturn: true };
    }
  } catch {
    sessionStorage.removeItem(concessionKey);
  }
  return null;
}

export function collectIgnoredOffers(
  turnNumber: number,
  ignored: { turn: number; offers: ReadonlyMap<string, string> } | undefined,
  offers: readonly LegalAction[],
  skippedForGame: ReadonlyMap<string, string>,
): Map<string, string> {
  const ignoredOffers = new Map(ignored?.turn === turnNumber ? ignored.offers : undefined);
  for (const offer of offers) {
    if (isIgnoredActivation(offer, skippedForGame)) ignoredOffers.set(offer.id, activationStopSignature(offer));
  }
  return ignoredOffers;
}

export function buildTurnPassControl({
  seeking,
  passingTurn,
  scheduledConcession,
  offerTurnPass,
  canStartTurnPass,
  held,
  synced,
  onCancel,
  onStart,
}: {
  seeking?: string;
  passingTurn: boolean;
  scheduledConcession: boolean;
  offerTurnPass: boolean;
  canStartTurnPass: boolean;
  held?: string;
  synced: boolean;
  onCancel: () => void;
  onStart: () => void;
}) {
  if (seeking) {
    return {
      selected: true,
      disabled: false,
      destination: seeking,
      paused: !synced ? "Syncing stops" : undefined,
      onClick: onCancel,
    };
  }
  if (passingTurn && !scheduledConcession) {
    return {
      selected: true,
      disabled: false,
      paused: held ?? (!synced ? "Waiting for priority stops" : undefined),
      onClick: onCancel,
    };
  }
  if (offerTurnPass) {
    return {
      selected: false,
      disabled: !canStartTurnPass,
      paused: undefined,
      onClick: () => { if (canStartTurnPass) onStart(); },
    };
  }
  return undefined;
}
