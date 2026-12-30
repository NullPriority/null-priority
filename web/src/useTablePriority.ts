import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useTableLoop, type ObservedTableAction } from "./useTableLoop";
import { asList, asRecord } from "./CardSurface";
import type { ChoiceValues } from "./choices";
import type { LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import {
  activationStopSignature, findSafeAutoPass, hasPriorityResponse, interruptsPriorityAutomation, isIgnoredActivation, observePriorityStop, ownSpellResponseHold, immediateCastPass,
  priorityActivityHold, priorityHoldForScope, priorityResponseSignatures, readSourcePriorityYieldOffer, remainsOfCapturedStack,
  sourcePriorityYieldStatus,
  selectedPriorityStop, skipsOptionalActivation, stackItemSignature, turnYieldProgress,
  type EmptyPriorityHolds, type PriorityStopVisit,
} from "./tableAutomation";
import { priorityStopsForTurn, type TablePreferences } from "./tablePreferences";
import { tableSeat } from "./SeatLabel";
import { possiblePermanentProtection } from "./protectivePriority";
import { beforePriorityDestination, type PriorityDestination } from "./tabletop/priorityAdvance.ts";
import { meridianActivityHold, newStackStops, retainPriorityActivity } from "./tabletop/priorityActivity.ts";
import { usePriorityHoldSync } from "./table/session/usePriorityHoldSync";
import {
  buildTurnPassControl, collectIgnoredOffers, emptyAttackOffer, publicPriorityActivity, readSavedConcession,
  type MatchStopDraft, type PriorityObservation, type PriorityStopSelection, type TableTurnYield,
} from "./tablePriorityHelpers.ts";

type StopRun = { scope: string; label: string; source: "event" | "phase" };

export function useTablePriorityLoop({ observer, busy, shortcutHold = false, responseQueued = false, lastMove, nativePriority = false, ...table }: {
  gameId: string;
  view: ProjectedView | null;
  active: boolean;
  online: boolean;
  busy: boolean;
  shortcutHold?: boolean;
  responseQueued?: boolean;
  nativePriority?: boolean;
  lastMove?: { action: string; receipt: string; revision?: number } | null;
  preferences: TablePreferences;
  prioritySession?: { stream: number; ready: boolean };
  act: (action: LegalAction, choices?: ChoiceValues, automatic?: boolean) => boolean;
  observer: RefObject<((result: ObservedTableAction) => void) | null>;
}) {
  const priorityHeld = useRef(false);
  const holdsSynced = useRef(false);
  const loop = useTableLoop({ view: table.view, enabled: !nativePriority && table.active && table.online, busy,
    observer, priorityHeld, holdsSynced, act: table.act });
  const priorityAutomation = useTablePriority({
    ...table,
    blocked: busy || (loop.loop.kind !== "off" && loop.loop.kind !== "held"),
    externalHold: shortcutHold || loop.loop.kind === "held",
    preserveEmpty: responseQueued || shortcutHold || loop.loop.kind !== "off",
    nativePriority,
    lastMove,
  });
  priorityHeld.current = Boolean(priorityAutomation.held) && loop.loop.kind !== "held";
  holdsSynced.current = priorityAutomation.sync.synced;
  return { loop, priorityAutomation };
}

export function useTablePriority({ gameId, view, active, online, blocked, externalHold = false, preserveEmpty = false,
    preferences: accountPreferences, prioritySession, act, lastMove, nativePriority = false }: {
  gameId: string;
  view: ProjectedView | null;
  active: boolean;
  online: boolean;
  blocked: boolean;
  externalHold?: boolean;
  preserveEmpty?: boolean;
  nativePriority?: boolean;
  lastMove?: { action: string; receipt: string; revision?: number } | null;
  preferences: TablePreferences;
  prioritySession?: { stream: number; ready: boolean };
  act: (action: LegalAction, choices?: ChoiceValues, automatic?: boolean) => boolean;
}) {
  const meridian = Boolean(prioritySession);
  const [stopRun, setStopRun] = useState<StopRun>();
  const policyScope = JSON.stringify([gameId, view?.principal, view?.timeline, meridian]);
  const [matchDraft, setMatchDraft] = useState<MatchStopDraft>();
  const matchStops = matchDraft?.scope === policyScope ? matchDraft : undefined;
  const stops: PriorityStopSelection = matchStops?.stops ?? {
    priorityStops: accountPreferences.priorityStops, seatPriorityStops: accountPreferences.seatPriorityStops,
  };
  const preferences = { ...accountPreferences, ...stops,
    autoPass: accountPreferences.autoPass && !matchStops?.retainManualHold };
  const adoptMatchStops = useCallback((hold: EmptyPriorityHolds, preserve: boolean) => {
    const selection = { priorityStops: hold.steps, seatPriorityStops: hold.seat_steps ?? {} };
    const retainManualHold = preserve || Boolean(matchStops?.retainManualHold && hold.preserve_empty);
    const unchanged = JSON.stringify(selection.priorityStops) === JSON.stringify(stops.priorityStops)
      && JSON.stringify(selection.seatPriorityStops) === JSON.stringify(stops.seatPriorityStops)
      && retainManualHold === Boolean(matchStops?.retainManualHold);
    setMatchDraft({ scope: policyScope, stops: selection, retainManualHold });
    return !unchanged;
  }, [policyScope, stops, matchStops?.retainManualHold]);
  const stopSummary = useRef<HTMLElement>(null);
  const previousPriorityStream = useRef(prioritySession?.stream);
  useEffect(() => {
    const previous = previousPriorityStream.current;
    const next = prioritySession?.stream;
    previousPriorityStream.current = next;
    if (previous && next && previous !== next) resetYield();
  }, [prioritySession?.stream]);
  const concessionKey = `quorune:scheduled-concession:${gameId}`;
  const [turnYield, setTurnYield] = useState<TableTurnYield | null>(() => readSavedConcession(concessionKey, gameId));
  const [syncConcession, setSyncConcession] = useState(turnYield?.concedeAtReturn === true);
  const [returned, setReturned] = useState<{ turn: number; decisionId: string | null } | null>(null);
  const [firstMainTurn, setFirstMainTurn] = useState<number | null>(null);
  const [phaseAdvance, setPhaseAdvance] = useState<{
    game: string; principal: string; timeline: string; turn: number; target: PriorityDestination; released: string;
  } | null>(null);
  const [holdAfterCancel, setHoldAfterCancel] = useState(false);
  const [stackYield, setStackYield] = useState<{
    turn: number; stack: readonly string[]; responses: ReadonlySet<string>;
  } | null>(null);
  const [priorityPause, setPriorityPause] = useState<string | null>(null);
  const [sourceYield, setSourceYield] = useState<{ gameId: string; scope: string } | null>(null);
  const [ignored, setIgnored] = useState<{ turn: number; offers: ReadonlyMap<string, string> }>();
  const [skippedForGame, setSkippedForGame] = useState<ReadonlyMap<string, string>>(() => new Map());
  const acknowledged = useRef<{ scope: string; activity: PriorityObservation } | null>(null);
  const phaseVisit = useRef<PriorityStopVisit | null>(null);
  const lastAutomaticAction = useRef("");
  const nativePassIntent = useRef<{ scope: string; decision: string } | null>(null);
  const acknowledgedMove = useRef<typeof lastMove>(null);
  const yieldedSourceItems = useRef(new Set<string>());
  const passedCounters = useRef<{ scope: string; refs: Set<string> }>({ scope: policyScope, refs: new Set() });
  const passedCounterRefs = passedCounters.current.scope === policyScope ? passedCounters.current.refs : undefined;
  const turn = asRecord(view?.state.turn);
  const number = Number(turn.seq ?? 0);
  const phase = String(turn.phase ?? "");
  const decision = view?.decision;
  const priority = decision?.kind === "priority";
  const offers = decision?.legal_actions ?? [];
  const explicitPass = offers.find((action) => action.action === "pass");
  const activity = useMemo(() => publicPriorityActivity(view, meridian), [view, meridian]);
  const previousActivity = acknowledged.current?.scope === policyScope ? acknowledged.current.activity : undefined;
  const stack = useMemo(() => asList(view?.state.stack).map(asRecord), [view]);
  const stackFacts = useMemo(() => stack.map(stackItemSignature), [stack]);
  const emptyAttack = emptyAttackOffer(decision);
  const decisionKey = decision && (priority || emptyAttack) ? [decision.id, view?.viewRevision].join("/") : "";
  const ownSeat = tableSeat(view?.principal.split(":").at(-1)) ?? tableSeat(decision?.actor);
  const activeSeat = String(turn.active ?? "");
  // An event stop can wait across other players' turns. Restore ordinary priority
  // before choosing a pass on our first main, keeping the event filter armed.
  const ownFirstMain = phase === "precombat_main" && (ownSeat === activeSeat || decision?.ctx.manual_main_priority === true);
  const seeking = meridian && stopRun?.scope === policyScope && !(stopRun.source === "event" && ownFirstMain)
    ? stopRun.label : undefined;
  const acceptedAction = lastMove && lastMove !== acknowledgedMove.current
    && interruptsPriorityAutomation(lastMove.action, lastMove.receipt);
  const turnPass = turnYieldProgress(turnYield, gameId, number, activeSeat);
  const passingTurn = turnPass === "passing";
  const stopsOnly = passingTurn && turnYield?.stopsOnly === true;
  const scheduledConcession = Boolean(turnYield?.concedeAtReturn && turnPass !== "inactive");
  const returnedToPriority = turnPass === "returned" || (returned?.turn === number
    && (returned.decisionId === null || returned.decisionId === decision?.id));
  const stackInScope = stackYield !== null && stackYield.turn === number && stackFacts.length > 0
    && remainsOfCapturedStack(stackYield.stack, stackFacts);
  const pendingChoice = Boolean(decision && !priority);
  const stackInterruption = stackYield && !pendingChoice && (stackFacts.length > 0 && !stackInScope ? "Stack changed"
    : stackInScope && priority && [...priorityResponseSignatures(offers)].some((item) => !stackYield.responses.has(item))
      ? "Response available"
    : undefined);
  const resolvingStack = stackInScope && !pendingChoice && !stackInterruption;
  const pausedStackChoice = passingTurn && pendingChoice && stackYield !== null;
  const nativeResolve = nativePriority && asList(decision?.ctx.yield_modes).includes("until_public_change");
  const canResolveStack = priority && Boolean(explicitPass) && !blocked && !externalHold && stackFacts.length > 0
    && (!nativePriority || nativeResolve);
  const firstMainRequested = firstMainTurn === number;
  const beforeFirstMain = number > 0 && phase === "beginning";
  const advancingToFirstMain = firstMainRequested && beforeFirstMain;
  const holdingFirstMain = firstMainRequested && phase === "precombat_main";
  const advanceMatches = phaseAdvance?.game === gameId && phaseAdvance.principal === view?.principal
    && phaseAdvance.timeline === (view?.timeline ?? "") && phaseAdvance.turn === number && ownSeat === activeSeat;
  // Combat means reaching the actual attack decision. Finish only the
  // empty beginning step, never pass a stack or choose attackers here.
  const enteringCombat = phaseAdvance?.target === "combat" && phase === "combat"
    && turn.step === "beginning_combat" && priority && stackFacts.length === 0;
  const advancingPhase = Boolean(advanceMatches && phaseAdvance &&
    (beforePriorityDestination(phase, phaseAdvance.target) || enteringCombat));
  const reachedAdvance = Boolean(advanceMatches && phaseAdvance && !advancingPhase);
  const canAdvancePhase = Boolean(!nativePriority && online && active && ownSeat && ownSeat === activeSeat && priority
    && explicitPass && !blocked && !externalHold && !advancingPhase
    && !passingTurn && !scheduledConcession && !resolvingStack);
  const activelyPassing = passingTurn || advancingToFirstMain || advancingPhase || Boolean(seeking);
  const selectedSourceScope = sourceYield?.gameId === gameId ? sourceYield.scope : undefined;
  const sourceYieldOffer = readSourcePriorityYieldOffer(stack[0]?.source_priority_yield);
  const sourceStatus = sourcePriorityYieldStatus(selectedSourceScope, sourceYieldOffer, decision?.kind, offers,
    activity.stack.some((ref) => yieldedSourceItems.current.has(ref)));
  const sourcePassing = sourceStatus === "ready";
  const sourcePause = sourceStatus === "targeted" ? "Source became a target"
    : sourceStatus === "response" ? "Response available"
    : sourceStatus === "changed" ? "Stack changed" : undefined;
  const canYieldSource = !nativePriority && !blocked && !externalHold && !activelyPassing && !resolvingStack
    && sourcePriorityYieldStatus(sourceYieldOffer?.id, sourceYieldOffer, decision?.kind, offers) === "ready";
  const ignoredOffers = collectIgnoredOffers(number, ignored, offers, skippedForGame);
  const relevantStops = priorityStopsForTurn(preferences, tableSeat(turn.active));
  const stackStops = newStackStops(preferences);
  const preserveActivity = (meridian
    ? preferences.holdCreatureCast || preferences.holdOtherCast || stackStops.spells || stackStops.abilities || preferences.holdTargetedCreatures || preferences.holdOpponentAttacks
    : preferences.holdNewStack) || preferences.holdGraveyard;
  const serverStops = new Set(preferences.priorityStops);
  if (firstMainRequested) serverStops.add("precombat_main");
  const sync = usePriorityHoldSync({
    gameId, scope: policyScope, stream: prioritySession?.stream ?? 0,
    required: (turn.fast_empty_priority === true || syncConcession) && Boolean(view && view.principal !== "spectator"),
    online: active && online && (prioritySession?.ready ?? true),
    seat: tableSeat(view?.principal.startsWith("pilot:") ? view.principal.slice(6) : undefined),
    negotiate: Boolean(prioritySession), adopt: adoptMatchStops, holds: {
      steps: [...serverStops],
      seat_steps: preferences.seatPriorityStops,
      preserve_empty: preserveEmpty || externalHold || holdAfterCancel || Boolean(priorityPause)
        || (!preferences.autoPass && !passingTurn && !seeking) || advancingToFirstMain || phaseAdvance !== null || returnedToPriority
        || stackYield !== null || Boolean(selectedSourceScope) || preserveActivity,
      ...((passingTurn || scheduledConcession) && turnYield ? { resume_turn_after: turnYield.startedTurn } : {}),
      ...(scheduledConcession ? { concede_on_return: true } : {}),
    },
  });

  const canSubmitYield = !prioritySession || sync.synced;
  const combat = asRecord(view?.state.combat);
  const step = String(turn.step ?? "");
  const damageStep = Number(combat.damage_step ?? 0);
  const stopPoint = [number, phase, step, damageStep].join("/");
  const stopLabel = holdingFirstMain ? "First main phase"
    : selectedPriorityStop(phase, step, Boolean(combat.first_strike_step), damageStep, relevantStops,
      turn.next_player === ownSeat, Object.keys(asRecord(combat.atk)).length > 0);
  // A stack response in this phase must leave its first empty priority visit available.
  const emptyWindow = priority && Boolean(explicitPass) && activity.stack.length === 0;
  const visit = observePriorityStop(phaseVisit.current, stopLabel
    ? JSON.stringify([gameId, view?.principal, view?.timeline, activeSeat, number, phase, step, damageStep, stopLabel])
    : null, emptyWindow ? decision.id : null);
  const boundaryHold = emptyWindow && visit?.firstDecision === decision.id && !visit.released ? stopLabel : undefined;
  useEffect(() => { phaseVisit.current = visit; }, [visit]);

  const activityHold = (activity.meridian && meridianActivityHold(activity.meridian, previousActivity?.meridian, preferences, sourcePassing))
    ?? priorityActivityHold(previousActivity ?? activity, activity, {
      stack: !meridian && preferences.holdNewStack && !sourcePassing, graveyard: preferences.holdGraveyard,
    });
  // An unchanged activation can become urgent when a new stack item targets
  // one of its legal objects. Recheck before honoring an earlier waiver.
  const checkProtection = !resolvingStack && (activelyPassing || preferences.autoPass);
  const protection = useMemo(() => checkProtection && priority && view && ownSeat && stack[0]
    ? possiblePermanentProtection(view, ownSeat, stack[0], view.decision?.legal_actions ?? []) : undefined,
  [checkProtection, priority, view, ownSeat, stack]);
  const protectionHold = protection && turnYield?.releasedThreat !== protection.key ? protection : undefined;
  const counterable = [...asList(decision?.ctx.counterable_spells),
    ...(meridian ? asList(decision?.ctx.counterable_abilities) : [])].filter((ref): ref is string => typeof ref === "string");
  const counterableItem = stack.find((item) => (
    preferences.holdCounterableSpells && typeof item.id === "string" && counterable.includes(item.id) && !passedCounterRefs?.has(item.id)
  ));
  const counterName = counterableItem?.kind === "activated_ability" || counterableItem?.kind === "triggered_ability"
    ? counterableItem.label ?? "this ability" : counterableItem?.n ?? counterableItem?.label ?? "this spell";
  const counterHold = counterableItem ? `Can counter ${String(counterName)}` : undefined;
  const releasedPhase = passingTurn && turnYield?.releasedPoint === stopPoint || advancingPhase && phaseAdvance?.released === decisionKey;
  const configuredHold = (releasedPhase ? undefined : boundaryHold) ?? counterHold ?? activityHold
    ?? protectionHold?.reason
    ?? (passingTurn && !stopsOnly ? stackInterruption || priorityPause || undefined : undefined);
  const autoMana = meridian && preferences.autoMana;
  const window = {
    autoMana,
    ignoredActivations: ignoredOffers,
    passWithOptionalActivations: preferences.passWithOptionalActivations,
  };
  const responsesToCheck = offers.filter(offer => !skipsOptionalActivation(offer, window));
  // A reserved main phase is offered to the client even after the last play.
  // Only yield it with auto-pass enabled and no remaining response or manual payment.
  const emptyMain = preferences.autoPass && findSafeAutoPass(offers, window)
    && (autoMana || !offers.some(action => action.mana_ability));
  const manualMainHold = meridian && decision?.ctx.manual_main_priority === true && !emptyMain
    ? "Manual main priority" : undefined;
  // Yield the new cast immediately, including after manual mana payment.
  // Holding priority, configured stops and an open ability draft take precedence.
  const yieldOwnSpell = meridian && (immediateCastPass(preferences.autoPass, ownSeat, stack[0], view?.viewRevision, lastMove)
    || preferences.autoPass && autoMana && ownSeat !== undefined
    && stack[0]?.kind === "spell" && stack[0].ctl === ownSeat
    && offers.every(action => ["pass", "activate", "concede"].includes(action.action)));
  const ordinaryHold = (returnedToPriority && !resolvingStack ? "Your turn" : undefined)
    ?? (holdAfterCancel ? "Pass turn canceled" : stackInterruption || sourcePause || priorityPause
      || (!resolvingStack && !yieldOwnSpell && ownSpellResponseHold(stack[0], ownSeat, responsesToCheck, autoMana) ? "Response to your spell" : undefined))
    ?? manualMainHold;
  const held = priority ? priorityHoldForScope(passingTurn || advancingPhase || Boolean(seeking), externalHold, ordinaryHold, configuredHold)
    ?? (reachedAdvance ? "Requested phase reached" : undefined) : undefined;
  const armed = passingTurn && !held;
  const phaseStop = stopLabel && activeSeat && visit?.firstDecision && emptyWindow
    ? { label: stopLabel, seat: activeSeat, turn: number,
        released: visit.released || releasedPhase || visit.firstDecision !== decision.id }
    : undefined;
  // Yield the controller's ordinary priority over their own ability. Other
  // seats still respond through their own priority windows.
  const top = stack[0];
  const ownFetch = ownSeat !== undefined && top?.ctl === ownSeat && top.fetch_search === true;
  const ownAbility = ownSeat !== undefined && top?.ctl === ownSeat && !ownFetch
    && (top.kind === "activated_ability" || top.kind === "triggered_ability");
  const pass = activelyPassing || resolvingStack || sourcePassing || ownAbility || yieldOwnSpell
    ? explicitPass : findSafeAutoPass(ownFetch ? offers.filter((offer) => offer.mana_ability !== true) : offers, window);

  const offerTurnPass = meridian && number > 0 && ownSeat && tableSeat(activeSeat) && ownSeat !== activeSeat
    && priority && !activelyPassing && !scheduledConcession && !stackYield && !selectedSourceScope
    && !held && (nativePriority || !preferences.autoPass || !pass) && Boolean(explicitPass);
  const canStartTurnPass = Boolean(offerTurnPass && active && online && !blocked && sync.synced);

  // Describe the current pilot's actual decision, never a pending automatic pass.
  const waitsForPlayer = meridian && priority && explicitPass && decision.cap && view?.principal === "pilot:" + decision.actor
    && active && online && !blocked && !externalHold && (nativePriority || held || !pass
      || (!preferences.autoPass && !activelyPassing && !resolvingStack && !sourcePassing));
  const responses = waitsForPlayer ? offers.filter(action => !(ownFetch && action.mana_ability === true)
    && hasPriorityResponse([action], autoMana) && (nativePriority || !skipsOptionalActivation(action, window))) : [];
  // Ordinary main-phase plays are already marked on the player's cards.
  const showPrompt = waitsForPlayer && (configuredHold || ownSeat !== activeSeat || stack.length > 0 ||
    (responses.length > 0 && responses.every(action => action.action === "activate")));

  useEffect(() => {
    if (stopRun && (!seeking || held || pendingChoice || acceptedAction || !online || !active || externalHold || sync.error || sync.conflict)) {
      setStopRun(undefined);
      if (pendingChoice || !online || !active || externalHold || sync.error || sync.conflict) return;
    }
    if (acceptedAction) {
      acknowledgedMove.current = lastMove;
      acknowledgeCommittedCast();
      return;
    }
    if (view && !previousActivity) acknowledged.current = { scope: policyScope, activity: { ...activity, meridian: undefined } };
    else if (previousActivity?.meridian && activity.meridian) {
      previousActivity.meridian = retainPriorityActivity(previousActivity.meridian, activity.meridian);
    }
    if (view && passedCounterRefs) {
      for (const ref of passedCounterRefs) {
        if (!activity.stack.includes(ref)) passedCounterRefs.delete(ref);
      }
    }
    if (turnYield && view && (turnPass === "inactive" || view.principal === "spectator" || ownSeat !== turnYield.seat)) {
      if (turnYield.concedeAtReturn) sessionStorage.removeItem(concessionKey);
      setTurnYield(null);
      return;
    }
    if (turnPass === "returned") {
      if (scheduledConcession) return;
      setTurnYield(null);
      setReturned({ turn: number, decisionId: priority && decision ? decision.id : null });
      return;
    }
    if (passingTurn && turnYield?.releasedPoint && turnYield.releasedPoint !== stopPoint) {
      setTurnYield({ ...turnYield, releasedPoint: null });
    }
    if (returned && (returned.turn !== number || returned.decisionId && decision && returned.decisionId !== decision.id)) {
      setReturned(null);
    } else if (returned && returned.decisionId === null && priority && decision) {
      setReturned({ turn: number, decisionId: decision.id });
    }
    // Keep the turn scope while the player answers a required decision. Only
    // a new priority offer can resume passing.
    if (passingTurn && pendingChoice && !emptyAttack) return;
    if (phaseAdvance && (!advanceMatches || !online || !active)) {
      setPhaseAdvance(null);
      return;
    }
    if (firstMainTurn !== null && (!firstMainRequested || !beforeFirstMain && !holdingFirstMain)) setFirstMainTurn(null);
    if (sourceYield && sourceYield.gameId !== gameId) setSourceYield(null);
    if (sourceStatus === "choice" || sourcePause) {
      setSourceYield(null);
      if (sourcePause) setPriorityPause(sourcePause);
      return;
    }
    if (stackYield && !pausedStackChoice && (pendingChoice || !stackInScope || stackInterruption)) {
      setStackYield(null);
      if (stackInterruption) setPriorityPause(stackInterruption);
      return;
    }
    if (nativePriority) {
      // Only the one Pass explicitly requested through Pass Turn leaves this
      // controller. The native scheduler owns every later automatic window.
      const intent = nativePassIntent.current;
      if (!intent) return;
      if (intent.scope !== policyScope || intent.decision !== decisionKey || !active || !online || sync.error || sync.conflict) {
        nativePassIntent.current = null;
        return;
      }
      if (!sync.synced || blocked || !explicitPass || !passingTurn) return;
      const waiver = explicitPass.native_waivable_activations;
      const ignored = Array.isArray(waiver) ? waiver.filter((id: unknown): id is string => typeof id === "string") : [];
      const turn = explicitPass.native_pass_turn_sequence;
      nativePassIntent.current = null;
      if (ignored.length > 0 && (typeof turn !== "number" || !Number.isSafeInteger(turn) || turn !== number)) return;
      act(explicitPass, ignored.length ? { pass_turn_sequence: number, ignored_activation_ids: ignored } : {});
      return;
    }
    if (!active || !online || blocked || !sync.synced
      || (!preferences.autoPass && !activelyPassing && !resolvingStack && !sourcePassing)
      || held || lastAutomaticAction.current === decisionKey) return;
    if ((passingTurn || advancingPhase && phaseAdvance?.target === "next_turn") && emptyAttack) {
      if (!externalHold && act(emptyAttack.action, emptyAttack.choices, true)) {
        lastAutomaticAction.current = decisionKey;
        acknowledgeActivity();
      }
      return;
    }
    if (!priority || !pass) return;
    const ignoredIds = resolvingStack || sourcePassing ? [] : offers.filter((action) => skipsOptionalActivation(action, {
      ...window, passWithOptionalActivations: activelyPassing || window.passWithOptionalActivations,
    })).map((action) => action.id);
    if (act(pass, activelyPassing || resolvingStack || sourcePassing || ignoredIds.length ? {
      pass_turn_sequence: number,
      ...(ignoredIds.length ? { ignored_activation_ids: ignoredIds } : {}),
    } : {}, true)) {
      lastAutomaticAction.current = decisionKey;
      acknowledgeActivity();
      if (sourcePassing) yieldedSourceItems.current = new Set(activity.stack.filter(
        (ref, index) => index === 0 || yieldedSourceItems.current.has(ref),
      ));
    }
  });

  function toggleSourceYield() {
    if (selectedSourceScope) {
      setSourceYield(null);
      setPriorityPause("Source yield canceled");
    } else if (canSubmitYield && canYieldSource && sourceYieldOffer) {
      setPhaseAdvance(null);
      acknowledgeActivity();
      setPriorityPause(null);
      setHoldAfterCancel(false);
      setSourceYield({ gameId, scope: sourceYieldOffer.id });
      yieldedSourceItems.current = new Set(activity.stack.slice(0, 1));
    }
  }

  function toggleStackResolve() {
    if (nativePriority) {
      if (nativeResolve && canResolveStack && canSubmitYield && explicitPass) {
        act(explicitPass, { yield: "until_public_change" });
      }
      return;
    }
    if (resolvingStack) {
      setStackYield(null);
      setPriorityPause("Resolve stack canceled");
      return;
    }
    if (!canSubmitYield || !canResolveStack) return;
    setPhaseAdvance(null);
    rememberPassedCounters();
    // Explicit consent releases this phase visit, while later stack or graveyard activity can still hold.
    if (visit) phaseVisit.current = { ...visit, released: true };
    setSourceYield(null);
    acknowledgeActivity();
    setHoldAfterCancel(false);
    setPriorityPause(null);
    if (turnYield) setTurnYield({ ...turnYield, releasedPoint: stopPoint,
      releasedThreat: protection?.key ?? turnYield.releasedThreat });
    setStackYield({ turn: number, stack: stackFacts, responses: priorityResponseSignatures(offers) });
  }

  function toggleTurnYield() {
    const cancel = armed || stopsOnly || scheduledConcession || (advancingToFirstMain || advancingPhase) && !held;
    if (!cancel && (!ownSeat || decision && !priority && !emptyAttack)) return;
    setTurnPassing(cancel);
  }

  function setTurnPassing(cancel: boolean, concedeAtReturn = false) {
    if (!cancel && !canSubmitYield) return;
    if (nativePriority) {
      nativePassIntent.current = null;
      if (!cancel && !concedeAtReturn) {
        if (!priority || !explicitPass || !decisionKey) return;
        nativePassIntent.current = { scope: policyScope, decision: decisionKey };
      }
    }
    setStopRun(undefined);
    setPhaseAdvance(null);
    setSourceYield(null);
    setFirstMainTurn(null);
    setStackYield(null);
    setPriorityPause(null);
    setReturned(null);
    if (cancel) {
      sessionStorage.removeItem(concessionKey);
      setTurnYield(null);
      setHoldAfterCancel(true);
    } else if (ownSeat) {
      if (concedeAtReturn) {
        sessionStorage.setItem(concessionKey, JSON.stringify({ seat: ownSeat, startedTurn: number }));
        setSyncConcession(true);
      }
      rememberPassedCounters();
      acknowledgeActivity();
      setHoldAfterCancel(false);
      const explicit = meridian && !concedeAtReturn && ownSeat !== activeSeat;
      setTurnYield({ gameId, seat: ownSeat, startedTurn: number, releasedPoint: explicit ? null : stopPoint,
        releasedThreat: passingTurn ? protection?.key : undefined, concedeAtReturn, stopsOnly: explicit });
    }
  }

  function advanceToFirstMain() {
    if (!canSubmitYield || !beforeFirstMain) return;
    setPhaseAdvance(null);
    setSourceYield(null);
    acknowledgeActivity();
    setHoldAfterCancel(false);
    setTurnYield(null);
    setReturned(null);
    setStackYield(null);
    setPriorityPause(null);
    setFirstMainTurn(number);
  }

  function advanceToPhase(target: PriorityDestination) {
    if (!canSubmitYield || !canAdvancePhase || !view || !beforePriorityDestination(phase, target)) return;
    setSourceYield(null);
    setFirstMainTurn(null);
    setTurnYield(null);
    setReturned(null);
    setStackYield(null);
    setPriorityPause(null);
    setHoldAfterCancel(false);
    if (meridian) rememberPassedCounters();
    acknowledgeActivity();
    setPhaseAdvance({ game: gameId, principal: view.principal, timeline: view.timeline ?? "", turn: number, target, released: decisionKey });
  }

  function acknowledgeActivity() {
    acknowledged.current = { scope: policyScope, activity };
  }

  function rememberPassedCounters() {
    if (!priority || !explicitPass) return;
    const refs = passedCounterRefs ?? new Set<string>();
    for (const item of stack) {
      if (typeof item.id !== "string") continue;
      if (meridian ? counterable.includes(item.id) : item.kind === "spell" || item.kind === "spell_copy") refs.add(item.id);
    }
    passedCounters.current = { scope: policyScope, refs };
  }

  function acknowledgeManualPass() {
    lastAutomaticAction.current = decisionKey;
    rememberPassedCounters();
    if (meridian && boundaryHold && visit) phaseVisit.current = { ...visit, released: true };
    if (holdingFirstMain) setFirstMainTurn(null);
    if (phaseAdvance) setPhaseAdvance(null);
    if (turnYield) setTurnYield({ ...turnYield, releasedPoint: stopsOnly ? null : stopPoint,
      releasedThreat: protection?.key ?? turnYield.releasedThreat });
    setReturned(null);
    setPriorityPause(null);
    acknowledgeActivity();
    setHoldAfterCancel(false);
    // A main phase reserved by the server is not a player-configured stop.
    // Remember a declined, otherwise optional activation in that window too.
    if (!preferences.autoPass || held && held !== manualMainHold) return;
    const passive = findSafeAutoPass(offers, { ...window, passWithOptionalActivations: true });
    if (!passive) return;
    setIgnored((before) => {
      const remembered = new Map(before?.turn === number ? before.offers : undefined);
      for (const offer of offers) {
        if (offer.action === "activate" && offer.mana_ability !== true) {
          remembered.set(offer.id, activationStopSignature(offer));
        }
      }
      return { turn: number, offers: remembered };
    });
  }

  function acknowledgeCommittedCast() {
    const interruptedTurn = turnYield !== null || firstMainTurn !== null || phaseAdvance !== null;
    setHoldAfterCancel(interruptedTurn);
    if (!interruptedTurn) return;
    setPhaseAdvance(null);
    sessionStorage.removeItem(concessionKey);
    setTurnYield(null);
    setFirstMainTurn(null);
    setReturned(null);
    setStackYield(null);
    setSourceYield(null);
    setPriorityPause(null);
  }

  function resetYield() {
    nativePassIntent.current = null;
    setStopRun(undefined);
    setPhaseAdvance(null);
    sessionStorage.removeItem(concessionKey);
    setSourceYield(null);
    setFirstMainTurn(null);
    setTurnYield(null);
    setReturned(null);
    setHoldAfterCancel(false);
    setStackYield(null);
    setPriorityPause(null);
    lastAutomaticAction.current = "";
    yieldedSourceItems.current.clear();
    passedCounters.current = { scope: policyScope, refs: new Set() };
  }

  return {
    priorityPrompt: showPrompt && decision ? {
      key: policyScope + "/" + decision.id,
      responses,
      reason: configuredHold ?? (held !== manualMainHold ? held : undefined),
    } : undefined,
    seekStop(label?: string, source: StopRun["source"] = "phase") {
      if (nativePriority || !meridian || scheduledConcession) return;
      if (!label) {
        if (seeking) setTurnPassing(true);
        return;
      }
      if (!online || !active || !ownSeat || pendingChoice || externalHold || sync.error || sync.conflict) return;
      resetYield();
      acknowledgeActivity();
      setStopRun({ scope: policyScope, label, source });
    },
    seeking,
    turnPassControl: buildTurnPassControl({
      seeking,
      passingTurn,
      scheduledConcession,
      offerTurnPass: Boolean(offerTurnPass),
      canStartTurnPass,
      held,
      synced: sync.synced,
      onCancel: () => setTurnPassing(true),
      onStart: () => setTurnPassing(false),
    }),
    stopSummary,
    phaseStopCount: stops.priorityStops.length + Object.values(stops.seatPriorityStops).flat().length,
    routineYield: stopsOnly,
    armed, turnYieldSelected: passingTurn, advancingToFirstMain, canAdvanceToFirstMain: !nativePriority && canSubmitYield && beforeFirstMain && !advancingToFirstMain,
    canAdvanceAtPriority: !nativePriority && canSubmitYield && beforeFirstMain && ownSeat === activeSeat && priority && Boolean(explicitPass)
      && !blocked && !externalHold && !advancingToFirstMain,
    advanceToFirstMain, advanceToPhase, canAdvancePhase: canAdvancePhase && canSubmitYield, advancingPhase, held, phaseStop, protectionHeld: Boolean(protectionHold), turnNumber: number, toggleTurnYield, acknowledgeManualPass, resetYield,
    canResolveStack: canResolveStack && canSubmitYield, resolvingStack, toggleStackResolve, acknowledgeCommittedCast,
    canArmPassTurn: Boolean(canSubmitYield && ownSeat && (nativePriority ? priority && explicitPass : !decision || priority || emptyAttack)),
    canScheduleConcession: Boolean(canSubmitYield && ownSeat && active && online && number > 0),
    scheduledConcession,
    scheduleConcession: () => setTurnPassing(false, true),
    cancelConcession: () => setTurnPassing(true),
    canYieldSource: canYieldSource && canSubmitYield, sourceYieldEnabled: Boolean(selectedSourceScope), toggleSourceYield,
    openingHoldsPending: number === 0 && !sync.synced && !sync.error,
    waitingOnRequiredChoice: activelyPassing && Boolean(decision && !priority && !emptyAttack),
    isSkippingActivation: (action: LegalAction) => isIgnoredActivation(action, skippedForGame),
    skipActivation: (action: LegalAction, skip: boolean) => setSkippedForGame((before) => {
      const offers = new Map(before);
      if (skip) offers.set(action.id, activationStopSignature(action));
      else offers.delete(action.id);
      return offers;
    }),
    sync,
    stops,
    autoPass: preferences.autoPass,
    updateMatchStops: (update: (before: PriorityStopSelection) => PriorityStopSelection) =>
      setMatchDraft(previous => ({
        scope: policyScope,
        stops: update(previous?.scope === policyScope ? previous.stops : stops),
        retainManualHold: previous?.scope === policyScope && previous.retainManualHold,
      })),
    releaseRetainedHold: () => setMatchDraft(previous => previous?.scope === policyScope && previous.retainManualHold
      ? { ...previous, retainManualHold: false } : previous),
  };
}
