import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useTableLoop, type ObservedTableAction } from "./useTableLoop";
import { api } from "./api";
import { asList, asRecord } from "./CardSurface";
import { validateChoices, type ChoiceValues } from "./choices";
import type { LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import {
  activationStopSignature, findSafeAutoPass, interruptsPriorityAutomation, isIgnoredActivation, observePriorityStop, ownSpellResponseHold,
  priorityActivityHold, priorityHoldForScope, priorityResponseSignatures, readSourcePriorityYieldOffer, remainsOfCapturedStack,
  sourcePriorityYieldStatus,
  selectedPriorityStop, skipsOptionalActivation, stackItemSignature, turnYieldProgress,
  type EmptyPriorityHolds, type PriorityActivity, type PriorityStopVisit, type TurnYieldScope,
} from "./tableAutomation";
import { priorityStopsForTurn, type TablePreferences } from "./tablePreferences";
import { tableSeat } from "./SeatLabel";
import { possiblePermanentProtection } from "./protectivePriority";

export function useTablePriorityLoop({ observer, busy, shortcutHold = false, lastMove, ...table }: {
  gameId: string;
  view: ProjectedView | null;
  active: boolean;
  online: boolean;
  busy: boolean;
  shortcutHold?: boolean;
  lastMove?: { action: string; receipt: string } | null;
  preferences: TablePreferences;
  act: (action: LegalAction, choices?: ChoiceValues) => boolean;
  observer: RefObject<((result: ObservedTableAction) => void) | null>;
}) {
  const priorityHeld = useRef(false);
  const holdsSynced = useRef(false);
  const loop = useTableLoop({ view: table.view, enabled: table.active && table.online, busy,
    observer, priorityHeld, holdsSynced, act: table.act });
  const priorityAutomation = useTablePriority({
    ...table,
    blocked: busy || (loop.loop.kind !== "off" && loop.loop.kind !== "held"),
    externalHold: shortcutHold || loop.loop.kind === "held",
    preserveEmpty: shortcutHold || loop.loop.kind !== "off",
    lastMove,
  });
  priorityHeld.current = Boolean(priorityAutomation.held) && loop.loop.kind !== "held";
  holdsSynced.current = priorityAutomation.sync.synced;
  return { loop, priorityAutomation };
}

function publicPriorityActivity(view: ProjectedView | null): PriorityActivity {
  const stack = asList(view?.state.stack).map(asRecord);
  const zones = Object.entries(asRecord(view?.state.players)).sort(([a], [b]) => a.localeCompare(b)).map(([seat, player]) => [
    seat, asList(asRecord(player).gy).map((card) => String(asRecord(card).id)).sort(),
  ] as const);
  const graveyardRefs = new Set(zones.flatMap(([, refs]) => refs));
  return {
    stack: stack.map((item) => String(item.id)),
    graveyard: JSON.stringify([asRecord(view?.state.turn).graveyard_activity ?? 0, zones]),
    graveyardStack: stack.filter((item) => item.from === "graveyard" || item.graveyard_interaction === true
      || asList(item.targets).some((target) => graveyardRefs.has(String(target)))).map((item) => String(item.id)),
  };
}

function useEmptyPriorityHolds(gameId: string, required: boolean, online: boolean, holds: EmptyPriorityHolds) {
  const request = JSON.stringify(holds);
  const pending = useRef(Promise.resolve());
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const desired = useMemo(() => ({ gameId, online, required, request, attempt }), [gameId, online, required, request, attempt]);
  const [synced, setSynced] = useState<typeof desired | null>(null);
  useEffect(() => {
    if (!desired.online || !desired.required) return;
    let current = true;
    setError(false);
    pending.current = pending.current.then(async () => {
      if (!current) return;
      try {
        await api.priorityHolds(desired.gameId, JSON.parse(desired.request) as EmptyPriorityHolds);
        if (current) setSynced(desired);
      } catch {
        if (current) setError(true);
      }
    });
    return () => { current = false; };
  }, [desired]);
  return { synced: !required || synced === desired, error, retry: () => setAttempt((value) => value + 1) };
}

function emptyAttackOffer(decision?: ProjectedView["decision"]) {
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

export function useTablePriority({ gameId, view, active, online, blocked, externalHold = false, preserveEmpty = false,
    preferences, act, lastMove }: {
  gameId: string;
  view: ProjectedView | null;
  active: boolean;
  online: boolean;
  blocked: boolean;
  externalHold?: boolean;
  preserveEmpty?: boolean;
  lastMove?: { action: string; receipt: string } | null;
  preferences: TablePreferences;
  act: (action: LegalAction, choices?: ChoiceValues) => boolean;
}) {
  const [turnYield, setTurnYield] = useState<TurnYieldScope | null>(null);
  const [returned, setReturned] = useState<{ turn: number; decisionId: string | null } | null>(null);
  const [firstMainTurn, setFirstMainTurn] = useState<number | null>(null);
  const [holdAfterCancel, setHoldAfterCancel] = useState(false);
  const [stackYield, setStackYield] = useState<{
    turn: number; stack: readonly string[]; responses: ReadonlySet<string>;
  } | null>(null);
  const [priorityPause, setPriorityPause] = useState<string | null>(null);
  const [sourceYield, setSourceYield] = useState<{ gameId: string; scope: string } | null>(null);
  const [ignored, setIgnored] = useState<{ turn: number; offers: ReadonlyMap<string, string> }>();
  const [skippedForGame, setSkippedForGame] = useState<ReadonlyMap<string, string>>(() => new Map());
  const acknowledged = useRef<PriorityActivity | null>(null);
  const phaseVisit = useRef<PriorityStopVisit | null>(null);
  const lastAutomaticAction = useRef("");
  const acknowledgedMove = useRef<typeof lastMove>(null);
  const yieldedSourceItems = useRef(new Set<string>());
  const waivedCounters = useRef(new Set<string>());
  const turn = asRecord(view?.state.turn);
  const number = Number(turn.seq ?? 0);
  const phase = String(turn.phase ?? "");
  const decision = view?.decision;
  const priority = decision?.kind === "priority";
  const offers = decision?.legal_actions ?? [];
  const explicitPass = offers.find((action) => action.action === "pass");
  const activity = useMemo(() => publicPriorityActivity(view), [view]);
  const stack = useMemo(() => asList(view?.state.stack).map(asRecord), [view]);
  const stackFacts = useMemo(() => stack.map(stackItemSignature), [stack]);
  const emptyAttack = emptyAttackOffer(decision);
  const decisionKey = decision && (priority || emptyAttack) ? [decision.id, view?.viewRevision].join("/") : "";
  const ownSeat = tableSeat(view?.principal.split(":").at(-1)) ?? tableSeat(decision?.actor);
  const activeSeat = String(turn.active ?? "");
  const acceptedAction = lastMove && lastMove !== acknowledgedMove.current
    && interruptsPriorityAutomation(lastMove.action, lastMove.receipt);
  const turnPass = turnYieldProgress(turnYield, gameId, number, activeSeat);
  const passingTurn = turnPass === "passing";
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
  const canResolveStack = priority && Boolean(explicitPass) && !blocked && !externalHold && stackFacts.length > 0;
  const firstMainRequested = firstMainTurn === number;
  const beforeFirstMain = number > 0 && phase === "beginning";
  const advancingToFirstMain = firstMainRequested && beforeFirstMain;
  const holdingFirstMain = firstMainRequested && phase === "precombat_main";
  const activelyPassing = passingTurn || advancingToFirstMain;
  const selectedSourceScope = sourceYield?.gameId === gameId ? sourceYield.scope : undefined;
  const sourceYieldOffer = readSourcePriorityYieldOffer(stack[0]?.source_priority_yield);
  const sourceStatus = sourcePriorityYieldStatus(selectedSourceScope, sourceYieldOffer, decision?.kind, offers,
    activity.stack.some((ref) => yieldedSourceItems.current.has(ref)));
  const sourcePassing = sourceStatus === "ready";
  const sourcePause = sourceStatus === "targeted" ? "Source became a target"
    : sourceStatus === "response" ? "Response available"
    : sourceStatus === "changed" ? "Stack changed" : undefined;
  const canYieldSource = !blocked && !externalHold && !activelyPassing && !resolvingStack
    && sourcePriorityYieldStatus(sourceYieldOffer?.id, sourceYieldOffer, decision?.kind, offers) === "ready";
  const ignoredOffers = new Map(ignored?.turn === number ? ignored.offers : undefined);
  for (const offer of offers) {
    if (isIgnoredActivation(offer, skippedForGame)) ignoredOffers.set(offer.id, activationStopSignature(offer));
  }
  const relevantStops = priorityStopsForTurn(preferences, tableSeat(turn.active));
  // The current server can preserve steps globally for this principal. Preserve
  // the union and apply the saved active-seat filter before passing locally.
  const serverStops = new Set([...preferences.priorityStops, ...Object.values(preferences.seatPriorityStops).flat()]);
  if (firstMainRequested) serverStops.add("precombat_main");
  const sync = useEmptyPriorityHolds(gameId, turn.fast_empty_priority === true && view?.principal !== "spectator", active && online, {
    steps: [...serverStops],
    preserve_empty: preserveEmpty || externalHold || holdAfterCancel || Boolean(priorityPause)
      || !preferences.autoPass || activelyPassing || returnedToPriority || stackYield !== null || Boolean(selectedSourceScope)
      || preferences.holdNewStack || preferences.holdGraveyard,
  });

  const combat = asRecord(view?.state.combat);
  const step = String(turn.step ?? "");
  const damageStep = Number(combat.damage_step ?? 0);
  const stopPoint = [number, phase, step, damageStep].join("/");
  const stopLabel = holdingFirstMain ? "First main phase"
    : selectedPriorityStop(phase, step, Boolean(combat.first_strike_step), damageStep, relevantStops,
      turn.next_player === ownSeat, Object.keys(asRecord(combat.atk)).length > 0);
  const firstStrike = Boolean(combat.first_strike_step) && damageStep === 1;
  const visit = observePriorityStop(phaseVisit.current, stopLabel
    ? JSON.stringify([gameId, ownSeat, number, phase, step, firstStrike, stopLabel]) : null,
  priority ? decision.id : null);
  // A phase stop holds the first empty-stack decision. Stack and graveyard holds are evaluated separately.
  const boundaryHold = priority && !activity.stack.length && visit?.firstDecision === decision.id && !visit.released
    ? stopLabel : undefined;
  useEffect(() => { phaseVisit.current = visit; }, [visit]);

  const activityHold = priorityActivityHold(acknowledged.current ?? activity, activity, {
    stack: preferences.holdNewStack && !sourcePassing, graveyard: preferences.holdGraveyard,
  });
  const protection = useMemo(() => passingTurn && priority && view && ownSeat && stack[0]
    ? possiblePermanentProtection(view, ownSeat, stack[0], view.decision?.legal_actions ?? []) : undefined,
  [passingTurn, priority, view, ownSeat, stack]);
  const protectionHold = protection && turnYield?.releasedThreat !== protection.key ? protection : undefined;
  const counterable = preferences.holdCounterableSpells
    ? asList(decision?.ctx.counterable_spells).filter((ref): ref is string => typeof ref === "string") : [];
  const counterableItem = stack.find((item) => (
    typeof item.id === "string" && counterable.includes(item.id) && !waivedCounters.current.has(item.id)
  ));
  const counterHold = counterableItem ? `Can counter ${String(counterableItem.n ?? counterableItem.label ?? "this spell")}` : undefined;
  const configuredHold = (passingTurn && turnYield?.releasedPoint === stopPoint ? undefined : boundaryHold) ?? counterHold ?? activityHold
    ?? (protectionHold ? `Possible response to protect ${protectionHold.name}` : undefined)
    ?? (passingTurn ? stackInterruption || priorityPause || undefined : undefined);
  const ordinaryHold = (returnedToPriority && !resolvingStack ? "Your turn" : undefined)
    ?? (holdAfterCancel ? "Pass turn canceled" : stackInterruption || sourcePause || priorityPause
      || (!resolvingStack && ownSpellResponseHold(stack[0], ownSeat, offers) ? "Response to your spell" : undefined));
  const held = priority ? priorityHoldForScope(passingTurn, externalHold, ordinaryHold, configuredHold) : undefined;
  const armed = passingTurn && !held;
  const window = {
    ignoredActivations: ignoredOffers,
    passWithOptionalActivations: preferences.passWithOptionalActivations,
  };
  // Yield the controller's ordinary priority over their own ability. Other
  // seats still respond through their own priority windows.
  const top = stack[0];
  const ownFetch = ownSeat !== undefined && top?.ctl === ownSeat && top.fetch_search === true;
  const ownAbility = ownSeat !== undefined && top?.ctl === ownSeat && !ownFetch
    && (top.kind === "activated_ability" || top.kind === "triggered_ability");
  const pass = activelyPassing || resolvingStack || sourcePassing || ownAbility
    ? explicitPass : findSafeAutoPass(ownFetch ? offers.filter((offer) => offer.mana_ability !== true) : offers, window);

  useEffect(() => {
    if (acceptedAction) {
      acknowledgedMove.current = lastMove;
      acknowledgeCommittedCast();
      return;
    }
    if (view && !acknowledged.current) acknowledged.current = activity;
    for (const ref of waivedCounters.current) {
      if (!activity.stack.includes(ref)) waivedCounters.current.delete(ref);
    }
    if (turnPass === "returned") {
      setTurnYield(null);
      setReturned({ turn: number, decisionId: priority && decision ? decision.id : null });
      return;
    }
    if (turnYield && turnPass === "inactive") setTurnYield(null);
    if (passingTurn && turnYield?.releasedPoint && turnYield.releasedPoint !== stopPoint) {
      setTurnYield({ ...turnYield, releasedPoint: null });
    }
    if (returned && (returned.turn !== number || returned.decisionId && decision && returned.decisionId !== decision.id)) {
      setReturned(null);
    } else if (returned && returned.decisionId === null && priority && decision) {
      setReturned({ turn: number, decisionId: decision.id });
    }
    // A required decision interrupts the explicit yield. The decision itself keeps
    // priority automation stopped until the server offers priority again.
    if (passingTurn && pendingChoice && !pausedStackChoice && !emptyAttack) {
      setTurnYield(null);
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
    if (!active || !online || blocked || !sync.synced
      || (!preferences.autoPass && !activelyPassing && !resolvingStack && !sourcePassing)
      || held || lastAutomaticAction.current === decisionKey) return;
    if (passingTurn && emptyAttack) {
      if (!externalHold && act(emptyAttack.action, emptyAttack.choices)) {
        lastAutomaticAction.current = decisionKey;
        acknowledged.current = activity;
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
    } : {})) {
      lastAutomaticAction.current = decisionKey;
      acknowledged.current = activity;
      if (sourcePassing) yieldedSourceItems.current = new Set(activity.stack.filter(
        (ref, index) => index === 0 || yieldedSourceItems.current.has(ref),
      ));
    }
  });

  function toggleSourceYield() {
    if (selectedSourceScope) {
      setSourceYield(null);
      setPriorityPause("Source yield canceled");
    } else if (canYieldSource && sourceYieldOffer) {
      acknowledged.current = activity;
      setPriorityPause(null);
      setHoldAfterCancel(false);
      setSourceYield({ gameId, scope: sourceYieldOffer.id });
      yieldedSourceItems.current = new Set(activity.stack.slice(0, 1));
    }
  }

  function toggleStackResolve() {
    if (resolvingStack) {
      setStackYield(null);
      setPriorityPause("Resolve stack canceled");
      return;
    }
    if (!canResolveStack) return;
    waiveCounterStops();
    // Explicit consent releases this phase visit, while later stack or graveyard activity can still hold.
    if (visit) phaseVisit.current = { ...visit, released: true };
    setSourceYield(null);
    acknowledged.current = activity;
    setHoldAfterCancel(false);
    setPriorityPause(null);
    if (turnYield) setTurnYield({ ...turnYield, releasedPoint: stopPoint,
      releasedThreat: protection?.key ?? turnYield.releasedThreat });
    setStackYield({ turn: number, stack: stackFacts, responses: priorityResponseSignatures(offers) });
  }

  function toggleTurnYield() {
    const cancel = armed || advancingToFirstMain && !held;
    if (!cancel && (!ownSeat || decision && !priority && !emptyAttack)) return;
    setSourceYield(null);
    setFirstMainTurn(null);
    setStackYield(null);
    setPriorityPause(null);
    setReturned(null);
    if (cancel) {
      setTurnYield(null);
      setHoldAfterCancel(true);
    } else if (ownSeat) {
      waiveCounterStops();
      acknowledged.current = activity;
      setHoldAfterCancel(false);
      setTurnYield({ gameId, seat: ownSeat, startedTurn: number, releasedPoint: stopPoint,
        releasedThreat: passingTurn ? protection?.key : undefined });
    }
  }

  function advanceToFirstMain() {
    if (!beforeFirstMain) return;
    setSourceYield(null);
    acknowledged.current = activity;
    setHoldAfterCancel(false);
    setTurnYield(null);
    setReturned(null);
    setStackYield(null);
    setPriorityPause(null);
    setFirstMainTurn(number);
  }

  function waiveCounterStops() {
    for (const ref of counterable) waivedCounters.current.add(ref);
  }

  function acknowledgeManualPass() {
    lastAutomaticAction.current = decisionKey;
    waiveCounterStops();
    if (holdingFirstMain) setFirstMainTurn(null);
    if (turnYield) setTurnYield({ ...turnYield, releasedPoint: stopPoint,
      releasedThreat: protection?.key ?? turnYield.releasedThreat });
    setReturned(null);
    setPriorityPause(null);
    acknowledged.current = activity;
    setHoldAfterCancel(false);
    if (!preferences.autoPass || held) return;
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
    const interruptedTurn = turnYield !== null || firstMainTurn !== null;
    setHoldAfterCancel(interruptedTurn);
    if (!interruptedTurn) return;
    setTurnYield(null);
    setFirstMainTurn(null);
    setReturned(null);
    setStackYield(null);
    setSourceYield(null);
    setPriorityPause(null);
  }

  function resetYield() {
    setSourceYield(null);
    setFirstMainTurn(null);
    setTurnYield(null);
    setReturned(null);
    setHoldAfterCancel(false);
    setStackYield(null);
    setPriorityPause(null);
    lastAutomaticAction.current = "";
    yieldedSourceItems.current.clear();
    waivedCounters.current.clear();
  }

  return {
    armed, turnYieldSelected: passingTurn, advancingToFirstMain, canAdvanceToFirstMain: beforeFirstMain && !advancingToFirstMain,
    canAdvanceAtPriority: beforeFirstMain && ownSeat === activeSeat && priority && Boolean(explicitPass)
      && !blocked && !externalHold && !advancingToFirstMain,
    advanceToFirstMain, held, protectionHeld: Boolean(protectionHold), turnNumber: number, toggleTurnYield, acknowledgeManualPass, resetYield,
    canResolveStack, resolvingStack, toggleStackResolve, acknowledgeCommittedCast,
    canArmPassTurn: Boolean(ownSeat && (!decision || priority || emptyAttack)),
    canYieldSource, sourceYieldEnabled: Boolean(selectedSourceScope), toggleSourceYield,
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
  };
}
