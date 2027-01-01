import { ManualChoices } from "./ContextualDecision";
import { useResultSound } from "./tabletop/audio/useResultSound";
import { FinalCombat, useFinalCombat } from "./tabletop/useFinalCombat";
import { useCallback, useLayoutEffect, type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, type GameLifecycle, type PublicGameEvent } from "./api";
import type { DecisionPresentation } from "./AdaptiveDecisionSurface";
import { useCompanionWindow } from "./useCompanionWindow";
import { sessionBoards } from "./table/session/sessionBoards";
import { useLoopPlayback } from "./useLoopPlayback";
import { contextualDecisionAction, useFixedDamage } from "./ContextualDecision";
import { libraryLookOperation } from "./LibraryLookDecision";
import { useBattlefieldAttacks } from "./BattlefieldAttacks";
import { isStarterRoom, tutorialView } from "./tutorials/tutorialView";
import { projectedChoiceCards, projectedLabels } from "./CardChoiceGrid";
import {
  choiceCompatibilityErrors,
  executableChoices,
  initialChoices,
} from "./choices";
import { quickActionChoices } from "./choices/quickAction";
import type { JsonValue, LegalAction } from "./generated/protocol";
import { asList, asRecord, cardName, GameCardImageWarmup } from "./CardSurface";
import type { ProjectedView } from "./protocol";
import { useSessionSettings } from "./table/session/useSessionSettings";
import { actionTitle, canMinimizeChoice, decisionDetail, decisionHeading, groupTableActions, isRoutineCast, needsActivationConfirmation, personalTurnNumber, publicEventSummary } from "./tablePresentation";
import { exactStepLabel } from "./tablePresentation/turns";
import { useRestoredBattlefields, useRewindRecovery } from "./RewindControl";
import { TableLoading } from "./TableLoading";
import { OpeningTable, TableOpening } from "./gameSession/TableOpening";
import { requiresManaPaymentChoice } from "./tableAutomation";
import { QueuedResponse, useQueuedResponse } from "./table/QueuedResponse";
import { responseWindow } from "./table/responseIntent";
import { useTablePriorityLoop } from "./useTablePriority";
import { attachedBattlefieldCards } from "./PlayerBoard";
import { projectedCardSeat, tableSeat } from "./SeatLabel";
import { MatchArtworkProvider } from "./MatchArtwork";
import { useLobbyPrintHandoff } from "./matchArtwork/decode";
import { SessionOutcomes, useResultPanel } from "./SessionOutcomes";
import { useViewerSizing } from "./TableCardViewer";
import { relatedCardIndex } from "./table/inspection/relatedCards";
import { projectedPublicEvents } from "./TableMotion";
import { handZoneOffers, tabletopHandZones, type HandZoneOffer } from "./handZoneOffers";
import { expiredActionNotice, useDecisionInteraction } from "./useDecisionInteraction";
import { CampaignDuelScope, campaignLossEvent } from "./gameSession/CampaignDuel";
import { useStagedChoiceFocus } from "./useStagedChoiceFocus";
import type { ObservedTableAction } from "./useTableLoop";
import { useDetectedLoop } from "./useDetectedLoop";
import { publicObjectSteps, stageAbilityStep, usesModeTargetDraft, type TableObjectSelection } from "./PublicActionDraft";
import { isEliminatedSeat } from "./combatPresentation";
import {
  tableColorStyle,
  tablePreferenceStyle,
  type RightRailPanel,
  withoutPriorityStops,
} from "./tablePreferences";
import { BoardGuide } from "./tutorials/board/BoardGuide";
import { boardTopic } from "./tutorials/board/positions";
import { useChapter, useChapterPass, targetRefs } from "./tutorials/board/useChapter";
import { LiveLesson, useGuidedPass, useLiveLesson } from "./tutorials/gameplay/LiveLesson";
// Choice surfaces can be ready before the lazy battlefield mounts.
import "./tabletop/meridianFrame.module.css";
import "./tabletop/seatFeedback.module.css";
import { useTableArrival } from "./tabletop/useTableArrival";
import { TerrainBridge } from "./tabletop/scene/TerrainBridge";
import { useGameStops } from "./table/session/useGameStops";
import { useTableDockClearance } from "./useTableDockClearance";
import { SpectatorBoardView } from "./SpectatorView";
import { collectTableCommands } from "./TableCommandPalette";

import { sameTableEpoch, tableEpoch, type TableEpoch } from "./table/session/tablePort";
import { startTableStream } from "./table/session/tableStream";
import { createCardDropHandler } from "./table/session/boardDrag";
import { SessionBanners } from "./table/session/SessionBanners";
import { castFaceChoices } from "./tabletop/CastFaceChoice";
import { isCompactPayment, isFacePayment } from "./tabletop/compactPayment";
import { useMatchLifecycleActions } from "./table/session/useMatchLifecycleActions";
import { useSpellTravel } from "./tabletop/useSpellTravel";
import { useArrivalAppearance } from "./tabletop/arrivalAppearance";
import { useLobbyMap, useBoardSeed, useCosmeticRoster, useDeckLook, useMatchSleeve } from "./tabletop/deckAppearance";
import { codexCosmetics } from "./tabletop/codexCosmetics";
import { worldFor, worldSetting } from "./tabletop/scene/worlds";
import { useMeridianDeviceOptions } from "./tabletop/renderingOptions";
import { MeridianTurnBar } from "./tabletop/MeridianTurnBar";
import { useHandChoice } from "./tabletop/PriorityButtonCluster";
import { usePendingTargets } from "./tabletop/usePendingTargets";
import { useBoardChoice } from "./tabletop/BoardChoice";
import { useEnteringAttackers } from "./tabletop/EnteringAttackers";
import { useMeridianCombat } from "./tabletop/MeridianCombat";
import { overPlayArea } from "./tabletop/handDrop";
import { selectHandFan } from "./tabletop/selectHandFan";
import { createSceneSeatSelector } from "./tabletop/scene/selectSceneSeats";
import { meridianGroupMana } from "./tabletop/groupMana";
import { permanentInteractions, usePermanentViewer } from "./table/inspection/usePermanentViewer";
import type { SeatEmote, Figure } from "./tabletop/motion/seatAvatarMotion";

import { TableInspectionScope, useInspectionHoldShortcut, useBoardInspection, useInspectionOwner } from "./table/inspection/InspectionProvider";
import { inspectableCards, readerCards } from "./table/inspection/inspectableCards";
import type { InspectionScope } from "./table/inspection/inspectionState";
import { contextualCardChoiceShape } from "./table/inspection/choicePresentation";
import { useSessionInput, useChoiceTrap, useCompactBoards, useLoopHeader } from "./table/session/useSessionInput";

import type { GameSessionHostProps } from "./gameSession/types.ts";
import { useGameSessionUiState } from "./gameSession/useGameSessionUiState.ts";
import { deriveCombatAndDetachedState } from "./gameSession/sessionCombatView.ts";
import { renderSessionRailPanel, renderSessionStackPanel } from "./gameSession/SessionRightRail.tsx";
import { SessionDetachBoardsControl, SessionPriorityTools, SessionToolbar } from "./gameSession/SessionToolbar.tsx";
import { renderSessionContextualChoice, renderSessionStagedChoice } from "./gameSession/SessionDecisionChoices.tsx";
import {
  faceDownPlaceholder,
  isBattleProtectorDecision,
  isNativeCostSlot,
  isUnauthorizedFaceDownCard,
  nativeDecisionDetail,
  nativeDecisionHeading,
  safeProjectedLabel,
  sanitizeFaceDownCard,
} from "./table/session/nativeQuoteDomains.ts";
import type { ChoiceValues } from "./choices.ts";
import { SessionDecisionTray } from "./gameSession/SessionDecisionTray.tsx";
import { TabletopStageView } from "./gameSession/TabletopStageView.tsx";
import { SessionOverlays } from "./gameSession/SessionOverlays.tsx";
import { DetachedBoardsPortal } from "./gameSession/DetachedBoardsPortal.tsx";

export function GameSessionHost({ review, gameId, guest, accountTable, system, onGame, onExit, onRoom, roomSwitch }: GameSessionHostProps) {

  const sessionInput = useSessionInput();
  const [liveLifecycle, setLifecycle] = useState<GameLifecycle | null>(null);
  const [streamView, setView] = useState<ProjectedView | null>(null);
  const lifecycle = review?.lifecycle ?? liveLifecycle;
  const rawView = review?.view ?? streamView;
  const tutorialArt = Boolean(lifecycle?.practice?.lesson) || isStarterRoom(lifecycle?.room_id);
  const view = useMemo(() => tutorialArt && rawView ? tutorialView(rawView) : rawView, [rawView, tutorialArt]);
  const visibleCards = useMemo(() => view ? projectedChoiceCards(view) : new Map<string, JsonValue>(), [view]);
  const labels = useMemo(() => view ? projectedLabels(view) : new Map<string, string>(), [view]);
  const stylePreset = useDeckLook(guest.guest_id, gameId);
  const deckLook = view?.principal.startsWith("pilot:") ? stylePreset : undefined;
  const sizing = useViewerSizing(Boolean(review));
  const cachedMap = useLobbyMap(guest.guest_id, gameId);
  const hostMap = lifecycle ? worldSetting(lifecycle.table_map) : cachedMap;
  const boardSeed = useBoardSeed(guest.guest_id, gameId);
  useLobbyPrintHandoff(boardSeed, guest.guest_id, gameId, !review);
  const mapSeed = lifecycle?.room_id || boardSeed;
  const sharedMap = !review && !lifecycle?.practice && (lifecycle ? !!lifecycle.table_map : boardSeed !== gameId);
  const environment = sharedMap ? worldFor(mapSeed, hostMap) ?? "quiet" : undefined;
  const options = useMeridianDeviceOptions(guest.guest_id, !review, deckLook, environment);
  const deviceOptions = review ? { ...options, motion: review.motion, scene: review.scene,
    environment: review.world ?? options.environment, effects: review.effects ?? options.effects, update: () => {} } : options;
  const tableWorld = review?.world ?? worldFor(mapSeed,
    deviceOptions.environment === "random" ? hostMap : deviceOptions.environment);
  useTableArrival(!review, deviceOptions.scene, tableWorld);
  const appearance = useArrivalAppearance(deckLook?.entry);
  // A local review can compare presets without overwriting the player's deck or device selection.
  const arrivalAppearance = review?.arrival ? { style: review.arrival, select: () => {} } : appearance;
  const boardAttachments = useMemo(() => attachedBattlefieldCards(asRecord(view?.state.players)), [view?.state.players]);
  const relatedCards = useMemo(() => view ? relatedCardIndex(view, boardAttachments) : undefined, [view, boardAttachments]);
  const viewRef = useRef<ProjectedView | null>(null);
  const streamGeneration = useRef(0);
  const [acceptedStream, setAcceptedStream] = useState(0);
  const [figures, setFigures] = useState<Record<string, Figure>>({});
  const roomRoster = useCosmeticRoster(guest.guest_id, gameId);
  const localAiSeats = useCosmeticRoster(guest.guest_id, gameId, "local-ai");
  const showEmotes = useRef<((anchor: HTMLElement) => void) | null>(null);
  const [seatEmotes, setSeatEmotes] = useState<readonly SeatEmote[]>([]);
  const epoch = useMemo(() => view ? tableEpoch(gameId, view, acceptedStream) : null, [gameId, view, acceptedStream]);
  const ingestChain = useRef(Promise.resolve());
  const [liveConnection, setConnection] = useState("CONNECTING");
  const connection = review ? "LIVE" : liveConnection;
  useLayoutEffect(() => { if (review) viewRef.current = review.view; }, [review]);
  const [reconnectNonce, setReconnectNonce] = useState(0);
  const [reconnectAttempts, setReconnectAttempts] = useState(0);
  const [lastNotice, setNotice] = useState("");
  const isTerminal = lifecycle?.status === "complete" || lifecycle?.status === "aborted";
  // A late rejection can arrive after the terminal packet. Keep unrelated errors visible.
  const notice = isTerminal && lastNotice === expiredActionNotice ? "" : lastNotice;
  const ui = useGameSessionUiState(view);
  const {
    actionChoices, setActionChoices,
    minimizedChoice, setMinimizedChoice,
    previewCompact, setPreviewCompact,
    compactOwnBoard, setCompactOwnBoard,
    followedSeat, setFollowedSeat,
    paletteOpen, setPaletteOpen,
    handManuallyCollapsed, setHandManuallyCollapsed,
    blockDraft, setBlockDraft,
    activityCollapsed, setActivityCollapsed,
    activityFullscreen, setActivityFullscreen,
    detachedSeats, setDetachedSeats,
    detachedStackFocus, setDetachedStackFocus,
    detachedTraceStackId, setDetachedTraceStackId,
    detachedInspectionRef, setDetachedInspectionRef,
    inspectedCard, setInspectedCard,
    choicePreview, setChoicePreview,
    focusedStackId, setFocusedStackId,
    traceStackId, setTraceStackId,
    stackMinimized, setStackMinimized,
    railOpen, setRailOpen,
    cardContext, setCardContext,
    publicStage, setPublicStage,
    targetListDecision, setTargetListDecision,
    zoneBrowser, setZoneBrowser,
    pinnedCardRef, setPinnedCardRef,
    dismissedLoopResult, setDismissedLoopResult,
    showInspection, setShowInspection,
    rewindOpen, setRewindOpen,
    resetOnTimelineChange,
    resetOnPrincipalChange,
  } = ui;
  const choosingLoyaltyAbility = actionChoices.every((action) =>
    action.action === "activate" && typeof asRecord(action.cost_summary as JsonValue | undefined).loyalty === "number",
  );
  const { updatePreferences: setTablePreferences, colors: tableColors, updateColors: setTableColors } = accountTable;
  const { preferences: normalPreferences, change: changeStops } = useGameStops(gameId, guest.guest_id, !review, accountTable.preferences);
  const compactBoards = useCompactBoards();
  const { host: activityHost, open: openActivityWindow, close: closeActivityWindow } =
    useCompanionWindow("Null Priority game log", "width=860,height=720");
  const boardsWindow = useCompanionWindow("Null Priority opponent boards", "width=1200,height=850");
  const inspectables = useMemo(() => view ? inspectableCards(view) : undefined, [view]);
  const resolveInspection = useCallback((ref: string, scope: InspectionScope) => {
    if (scope === "public-companion") return inspectables?.companion.get(ref);
    if (scope === "private-choice") return inspectables?.choices.get(ref);
    return inspectables?.main.get(ref);
  }, [inspectables]);
  const inspection = useInspectionOwner(JSON.stringify([gameId, view?.principal, view?.timeline, acceptedStream, true]), resolveInspection);
  const course = lifecycle?.practice?.lesson;
  const chapter = useChapter(boardTopic(course), gameId, view);
  const lesson = useLiveLesson(course === "duel" || course === "table" ? course : undefined, view, gameId);
  // The lesson's priority and payment choices only apply to guided turns.
  const guidedTurn = lesson.enabled || chapter.active;
  const lessonFinished = guidedTurn && lesson.stage === "complete";
  const nativeRuntime = lifecycle?.runtime === "native";
  const nativePriority = nativeRuntime && lifecycle?.native_priority_controls === true;
  const nativeManual = nativeRuntime && !nativePriority;
  const tablePreferences = nativeManual ? {
    ...withoutPriorityStops(normalPreferences), autoPass: false, autoMana: true,
  } : nativePriority ? { ...normalPreferences, autoMana: true }
    : review ? { ...normalPreferences, autoPass: false } : guidedTurn ? {
    ...withoutPriorityStops(normalPreferences), autoMana: !lesson.manual && chapter.step?.cue !== "E1", autoPass: false,
  } : normalPreferences;
  const rewindTimeline = review?.resetKey ?? view?.timeline ?? lifecycle?.timeline_id ?? lifecycle?.rewind?.timeline_id ?? undefined;
  const { showRestoredBattlefields, dismissRestoredBattlefields } = useRestoredBattlefields(gameId, view);
  const responseScope = JSON.stringify([gameId, view?.principal, rewindTimeline, acceptedStream]);
  const results = useResultPanel(responseScope, gameId, activityFullscreen || Boolean(activityHost), rewindTimeline, view?.principal, Boolean(review));
  const logHistory = review ? { ...results.history, ready: true,
    events: projectedPublicEvents(review.view).reverse() } : results.history;
  const { refresh: refreshLogHistory } = logHistory;
  const lifecycleActions = useMatchLifecycleActions({ gameId, lifecycle, setLifecycle, setNotice, onExit, onRoom, onGame, roomSwitch });
  const { codexPause, preparingRematch, leavingRoom, playAgain, leaveGameRoom, returnToPractice,
    exitGame, exitLesson, changeLesson } = lifecycleActions;
  const [bottomDockRef, shellStyle] = useTableDockClearance(gameId, view);
  const choiceDialogRef = useRef<HTMLFormElement | null>(null);
  const actionPickerRef = useRef<HTMLElement | null>(null);
  const zoneDialogRef = useRef<HTMLElement | null>(null);
  const previewDialogRef = useRef<HTMLElement | null>(null);
  const activityDialogHost = useRef<HTMLElement | null>(null);
  const [openedFor, setOpenedFor] = useState("");
  const stackToggleRef = useRef<HTMLButtonElement | null>(null);
  const rewindToggleRef = useRef<HTMLButtonElement | null>(null);
  const lastDroppedCardRef = useRef("");
  const cardDropHandlerRef = useRef<(cardRef: string) => void>(() => undefined);
  const loopObserver = useRef<((result: ObservedTableAction) => void) | null>(null);
  const manualMana = !tablePreferences.autoMana;
  const isSpectator = view?.principal === "spectator" || lifecycle?.spectator === true;
  const departedPilot = view?.principal.startsWith("pilot:")
    && isEliminatedSeat(asRecord(view.state.players)[view.principal.slice(6)]);
  const { rewindSeat, rewindPaused, recoveringRewind } = useRewindRecovery(gameId, lifecycle, view?.principal, setLifecycle);
  useEffect(() => { if (!rewindSeat) setRewindOpen(false); }, [rewindSeat, setRewindOpen]);
  const liveTable = !isSpectator && !departedPilot && connection === "LIVE" && lifecycle?.status === "active";
  const sleeveSeat = !isSpectator && view?.principal.startsWith("pilot:") ? view.principal.slice(6) : "";
  const { sleeve, notice: sleeveNotice } = useMatchSleeve(guest.guest_id, gameId, review ? "" : sleeveSeat, deckLook?.sleeve, lifecycle,
    Number(asRecord(asRecord(view?.state.players)[sleeveSeat]).turns_begun), connection === "LIVE");
  const cosmeticSeats = Object.keys(asRecord(view?.state.players)).sort().join("");
  const codexSeats = (lifecycle?.codex_seats?.length ? lifecycle.codex_seats.map(row => row.seat) : roomRoster).join("");
  const personalFigure = review?.figure ?? (sleeveSeat && !figures[sleeveSeat] ? deckLook?.figure : undefined);
  const { figures: tableFigures, sleeves: botSleeves } = useMemo(() => codexCosmetics(gameId,
    [...cosmeticSeats], [...codexSeats], figures, sleeve?.style, personalFigure),
    [gameId, cosmeticSeats, codexSeats, figures, sleeve, personalFigure]);
  const selectSceneSeats = useMemo(() => createSceneSeatSelector(localAiSeats),
    [view, isSpectator, departedPilot, localAiSeats]);
  const previousOffers = useRef<{ scope: string; ids: string[] }>({scope: "", ids: []});
  const zoneOffers = useMemo(() => view && liveTable ? handZoneOffers(view) : new Map<string, HandZoneOffer>(),
    [view, liveTable]);
  const handZones = useMemo(() => view && !isSpectator
    ? tabletopHandZones(view, zoneOffers) : zoneOffers, [view, isSpectator, zoneOffers]);
  const previousZoneIds = previousOffers.current.scope === responseScope ? previousOffers.current.ids : [];
  useLayoutEffect(() => {
    const newcomers = new Set(handZones.keys());
    previousOffers.current = { scope: responseScope, ids: [...previousZoneIds.filter(ref => newcomers.delete(ref)), ...newcomers] };
  }, [handZones, responseScope]);
  useInspectionHoldShortcut(inspection.channel, deviceOptions.globalShortcuts, deviceOptions.hoverPreview.toggleAlt);
  const detectedLoopSeat = view?.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : lifecycle?.seat ?? "";
  const detectedLoop = useDetectedLoop(gameId, liveTable && !review, lifecycle?.loop_version, view);
  const detectedLoopHold = liveTable && Boolean(lifecycle?.loop_holds?.includes(detectedLoopSeat));
  const loopPending = liveTable && (lifecycle?.loop_pending === true || detectedLoop.blocking);
  const loopPlayback = useLoopPlayback(lifecycle?.loop_result, deviceOptions.motion,
    detectedLoop.loop, JSON.stringify([gameId, view?.principal, view?.timeline, acceptedStream]), lifecycle?.status === "complete");
  const inspectBoard = useBoardInspection(inspection.channel, Boolean(loopPlayback));
  const finale = useFinalCombat(activityDialogHost, responseScope, view, lifecycle, Boolean(!review
    && connection === "LIVE" && !rewindPaused && !recoveringRewind && !loopPlayback && deviceOptions.motion
    && deviceOptions.scene && deviceOptions.combatMotion === "impact"));
  useResultSound(gameId, sleeveSeat, connection, lifecycle, Boolean(loopPlayback || finale));
  const topbar = useLoopHeader(Boolean(view), Boolean(loopPlayback));
  // Hold the initial deal only. Reloading a game in progress, watching
  // another seat and reviewing a lesson must not interrupt an active turn.
  const opening = Boolean(!review && !isSpectator && !departedPilot && !isTerminal
    && connection !== "STOPPED" && !lifecycle?.practice && view?.principal.startsWith("pilot:")
    && (lifecycle?.campaign || lifecycle?.turn_sequence === 0 || view.decision?.kind.startsWith("mulligan."))
    && openedFor !== view.principal);
  const liveDecision = liveTable && !opening && !loopPending && !loopPlayback && !lessonFinished && !lesson.instructionGate;
  const loopResult = liveTable && !loopPending && lifecycle?.loop_result?.id !== dismissedLoopResult
    ? lifecycle?.loop_result : null;
  const {
    draft, openDraft, closeDraft, stageChoices, submitDraft, act: sendAction, retry, lastMove,
    pendingRetry, submitting, awaitingProjection, decisionAnswered, parkedAction, parkDraft, resumeDraft,
    canResumeDraft, parkedOfferUnavailable, dismissParkedDraft,
  } = useDecisionInteraction({ command: review?.command, view, gameId, timeline: rewindTimeline, enabled: liveDecision, onAccepted: releaseViewer,
    chapter: chapter.active ? chapter : undefined, onNotice: setNotice, actionObserver: loopObserver, preserveEquivalentDraft: true, chooseAbilityPayer: true, castSources: inspectables?.main });
  const act: typeof sendAction = review
    ? (action, choices, automatic) => !automatic && sendAction(action, choices)
    : sendAction;
  useChapterPass(chapter, view, liveDecision && !submitting && !awaitingProjection && !pendingRetry && !draft && !parkedAction, act);
  const handChoice = useHandChoice(!isSpectator && !loopPlayback ? view : null, act);
  const fixedDamage = useFixedDamage(view, !review && liveDecision && !submitting && !decisionAnswered &&
    !pendingRetry && !draft && !parkedAction && lifecycle?.rewind?.status !== "applying", act);
  useGuidedPass(view, act, lesson.automaticPass && liveDecision &&
    !submitting && !awaitingProjection && !pendingRetry && !draft && !parkedAction);
  const { stagedChoiceRef, focusCurrentChoice, focusOpenedChoice, restoreChoiceLauncher } =
    useStagedChoiceFocus(viewRef, activityDialogHost, Boolean(parkedAction));
  const selectedAction = draft?.action ?? null;
  const spellTravel = useSpellTravel(gameId, view, deviceOptions.motion && liveDecision && !pendingRetry,
    selectedAction?.id, submitting, lastMove);
  const permanent = usePermanentViewer({ view, manualMana, selectedAction, choose: chooseAction,
    clearInspectionPin: inspection.channel.clearPin, inspect: setInspectedCard, context: setCardContext, alternatives: setActionChoices });
  const { abilityRef, holdForAbility, chooseCardAction } = permanent;
  const responseQueue = useQueuedResponse(view, responseScope, !review && liveDecision && !guidedTurn &&
    lifecycle?.rewind?.status !== "applying" && !detectedLoopHold);
  function queueActivation(card: JsonValue, ref: string, label: string) {
    if (!responseQueue.propose(card, ref, label)) setNotice("That ability cannot be queued right now.");
  }
  const busyDeciding = submitting || Boolean(pendingRetry || selectedAction || parkedAction || actionChoices.length || holdForAbility);
  const { loop, priorityAutomation } = useTablePriorityLoop({
    gameId, view, active: !nativeManual && !review && !isSpectator && !departedPilot && lifecycle?.status === "active",
    online: connection === "LIVE",
    prioritySession: !nativeManual ? { stream: acceptedStream, ready: accountTable.ready } : undefined,
    nativePriority,
    preferences: accountTable.ready ? tablePreferences : { ...tablePreferences, autoPass: false },
    responseQueued: responseQueue.queued,
    busy: opening || chapter.active || busyDeciding || responseQueue.hold || lessonFinished || !accountTable.ready || loopPending || Boolean(loopPlayback),
    shortcutHold: detectedLoopHold, observer: loopObserver, act, lastMove,
  });
  useEffect(() => {
    if (!rewindTimeline) return;
    priorityAutomation.resetYield();
    loop.stop();
    resetOnTimelineChange();
  }, [rewindTimeline]);
  const canStageCombat = liveDecision && !busyDeciding && !priorityAutomation.openingHoldsPending && loop.loop.kind !== "running";
  const battlefieldAttacks = useBattlefieldAttacks(isSpectator ? null : view, canStageCombat, act);
  const combatView = !isSpectator ? view : null;
  const entering = useEnteringAttackers(combatView, canStageCombat, act);
  const boardChoice = useBoardChoice(combatView, canStageCombat, act);
  const pendingTargets = usePendingTargets(boardChoice ? null : combatView, canStageCombat);
  const fieldChoice = boardChoice ?? pendingTargets?.choice;
  const declarations = useMeridianCombat(combatView, battlefieldAttacks, canStageCombat, act);
  const meridianCombat = entering ?? declarations;
  const choiceMinimized = Boolean(selectedAction && minimizedChoice === view?.decision?.id);
  const minimizeInsteadOfCancel = canMinimizeChoice(view?.decision) || isBattleProtectorDecision(view?.decision);
  const currentChoiceDetail = lesson.opening ? "The opening hand is fixed for this lesson. Mulligans are available in normal matches."
    : view?.decision ? decisionDetail(view.decision) || nativeDecisionDetail(view.decision) : "";
  const choiceValues = draft?.values ?? {};
  const stack = asList(view?.state.stack);
  const hasStack = stack.length > 0;
  const stackPositions = new Map(stack.map((item, index) => [String(asRecord(item).id), index + 1]));
  const publicSteps = view ? publicObjectSteps(selectedAction, view, choiceValues) : [];
  const currentStep = publicSteps.find((step) => step.id === publicStage) ?? publicSteps[0];
  const showPublicDraft = Boolean(currentStep) || usesModeTargetDraft(selectedAction, choiceValues);
  const showStagedForm = Boolean(selectedAction && !choiceMinimized && !showPublicDraft
    && (selectedAction.form || selectedAction.action === "cast" || (selectedAction.action === "activate") || needsActivationConfirmation(selectedAction)));
  const concessionDraft = showStagedForm && selectedAction?.action === "concede";
  const confirmConcession = concessionDraft && (liveDecision);
  useEffect(() => {
    if (concessionDraft && !liveDecision) closeDraft();
  }, [concessionDraft, liveDecision, closeDraft]);
  const stackTargetStep = currentStep?.refs.some((ref) => stackPositions.has(ref)) ? currentStep.id : null;
  const compatibilityErrors = choiceCompatibilityErrors(selectedAction?.form, choiceValues);
  const commitBlocked = compatibilityErrors.length > 0;
  const choiceErrors = commitBlocked ? compatibilityErrors : draft?.errors ?? [];

  useEffect(() => review ? undefined : startTableStream({
    gameId, viewRef, ingestChain, streamGeneration, setConnection, setAcceptedStream, setNotice,
    setView, setLifecycle, setReconnectAttempts, refreshLogHistory,
    onAccessLost: () => { setActivityFullscreen(false); closeActivityWindow(); },
    onPrincipalChange: () => {
      resetOnPrincipalChange();
      permanent.clear();
      closeActivityWindow();
    },
  }), [gameId, reconnectNonce, refreshLogHistory, closeActivityWindow, Boolean(review)]);

  useEffect(() => {
    setActionChoices([]);
    setCardContext(null);
  }, [view?.decision?.id, setActionChoices, setCardContext]);
  useEffect(() => setFocusedStackId(""), [view?.viewRevision, setFocusedStackId]);
  useEffect(() => {
    if (!hasStack || stackTargetStep) setStackMinimized(false);
  }, [hasStack, selectedAction?.id, stackTargetStep, setStackMinimized]);

  useChoiceTrap({ activityFullscreen, confirmConcession, actionChoices, zoneBrowser, pinnedCardRef,
    choiceDialogRef, actionPickerRef, zoneDialogRef, previewDialogRef, setPinnedCardRef, setZoneBrowser,
    dismissChoice, setActionChoices, decisionId: view?.decision?.id });

  function releaseViewer(action: string) {
    if (action !== "cast" && action !== "activate") return;
    inspection.channel.clearPin();
    permanent.clear();
  }

  function chooseAction(action: LegalAction, opener?: HTMLElement, reviewAbility = false, intent?: "inline" | "review") {
    if (lesson.inspect && action.action === "keep") return false;
    const quick = intent !== "review" && view?.decision?.kind === "priority"
      ? quickActionChoices(action, manualMana, intent === "inline") : undefined;
    if (quick && (!liveDecision || decisionAnswered || viewRef.current !== rawView
      || !view?.decision?.cap || view.principal !== "pilot:" + view.decision.actor
      || !view.decision.legal_actions.includes(action))) return false;
    if (responseQueue.status?.offers.some(offer => offer.id === action.id) ||
        (action.action === "pass" && responseQueue.hold)) responseQueue.clear();
    setActionChoices([]);
    setMinimizedChoice(null);
    setCardContext(null);
    setPublicStage("");
    setTargetListDecision("");
    if (quick || action.action === "pass" || isRoutineCast(action) || (!action.form && !reviewAbility && !needsActivationConfirmation(action))) {
      const choices = quick ?? (action.action === "cast" && action.form
        ? executableChoices(action.form, initialChoices(action.form)) : {});
      if (act(action, choices)) {
        if (action.action === "pass") priorityAutomation.acknowledgeManualPass();
        else spellTravel.begin(action);
      }
      return false;
    }
    spellTravel.begin(action);
    focusOpenedChoice(action.id, view, opener);
    openDraft(action);
    return true;
  }

  useLayoutEffect(() => {
    if (!review) return;
    resetOnPrincipalChange();
    resetOnTimelineChange();
    permanent.clear();
    setNotice("");
    setMinimizedChoice(null);
    setPublicStage("");
    setTargetListDecision("");
    setHandManuallyCollapsed(false);
    setPaletteOpen(false);
    setTraceStackId("");
    setStackMinimized(false);
  }, [review?.resetKey]);
  useEffect(() => {
    if (!review?.actionId) return;
    const action = review.view.decision?.legal_actions.find(item => item.id === review.actionId);
    if (liveDecision && action?.form && action.action !== "pass" && action.action !== "concede") openDraft(action);
    // Advance packets in the same review without resetting the gesture.
  }, [review?.resetKey, review?.actionId]);

  function dismissChoice() {
    if (selectedAction && minimizeInsteadOfCancel && view?.decision) {
      setMinimizedChoice(view.decision.id);
      return;
    }
    closeDraft();
    restoreChoiceLauncher(selectedAction?.id, view);
  }

  const handleCardDrop = createCardDropHandler({
    blocked: Boolean(battlefieldAttacks), lastDroppedCardRef,
    state: () => viewRef.current?.state, actions: ref => actionsForCard(ref),
    choose: chooseCardAction, notify: setNotice,
  });
  cardDropHandlerRef.current = handleCardDrop;
  const { priorityPreferences, updatePriorityStops, setTablePreference, togglePriorityStop, manualHandWidth,
    resetTablePreferences } = useSessionSettings(guest.guest_id,
      tablePreferences, setTablePreferences, priorityAutomation, setHandManuallyCollapsed, changeStops);

  function submitChoice(event: FormEvent, quotedChoices?: ChoiceValues) {
    event.preventDefault();
    if (quotedChoices === undefined) submitDraft();
    else if (selectedAction?.native_action === true) act(selectedAction, quotedChoices);
  }

  function startManualPayment() {
    if (!parkDraft()) return;
    setTablePreference("autoMana", false);
    setNotice("Add mana from your sources, then resume your cast.");
  }

  // Wait for the public projection if the lifecycle update changes the role first.
  if (view && (departedPilot || (isSpectator && view.principal !== "spectator")) && connection !== "STOPPED") {
    return <main className="loading-screen" style={{ position: "relative", isolation: "isolate", overflow: "hidden" }}>
      {deviceOptions.scene && <TerrainBridge world={tableWorld} />}
      <p role="status">Synchronizing the public table…</p>
      <button type="button" onClick={exitGame}>Return to lobby</button>
    </main>;
  }
  if (!view || departedPilot || (isSpectator && view.principal !== "spectator")) return <TableLoading connection={connection}
    notice={departedPilot ? "Synchronizing the public table…" : notice} onExit={exitGame} />;
  const currentView = view;
  const state = view.state;
  const codexSpeeds = lifecycle?.owner ? lifecycle.codex_seats ?? [] : [];
  const waitingCodexSeats = lifecycle?.status === "active"
    ? codexSpeeds.filter(({ seat }) => lifecycle.pending_principals.includes("pilot:" + seat))
    : [];
  async function changeCodexSpeed(seat: string, ultrafast: boolean) {
    const changed = await api.changeCodexSeatSpeed("games", gameId, seat, ultrafast);
    setLifecycle((current) => current?.codex_seats ? {
      ...current,
      codex_seats: current.codex_seats.map((row) => row.seat === changed.seat ? { ...row, ultrafast: changed.ultrafast } : row),
    } : current);
  }
  const statusLabel = loopPlayback ? "Loop playback" : lifecycle?.status === "complete" ? "Complete" : lifecycle?.status === "paused" ? "Paused"
    : lifecycle?.status === "aborted" ? "Abandoned" : lifecycle?.native_pilot_recovery_required ? "Local AI needs recovery"
      : lifecycle?.status === "active" ? "In progress" : "Loading";
  const turn = asRecord(state.turn);
  const combat = asRecord(state.combat);
  const players = asRecord(state.players);
  const ownSeat = isSpectator ? "" : view.principal.split(":").at(-1) ?? "?";
  const ownPlayer = asRecord(players[ownSeat]);
  const hand = asList(ownPlayer.hand);
  const ownsMeridianChoice = !isSpectator && view.decision?.cap && view.principal === "pilot:" + view.decision.actor
    && lifecycle?.rewind?.status !== "applying";
  const contextualAction = fixedDamage || handChoice || entering || boardChoice ? undefined : contextualDecisionAction(view);
  // A pilot can receive sequential capabilities for different actors on
  // the same simultaneous decision. Never reuse the previous actor's draft.
  const hasPilotOffer = !isSpectator && view.principal.startsWith("pilot:") &&
    view.decision?.cap && view.decision.actor && lifecycle?.rewind?.status !== "applying";
  const meridianContextual = hasPilotOffer ? contextualAction : undefined;
  const contextualScope = [gameId, view.principal, view.timeline, view.decision?.actor, view.decision?.id, view.decision?.kind, view.decision?.ctx.operation];
  const contextualOffer = meridianContextual ? JSON.stringify([...contextualScope, meridianContextual]) : undefined;
  const contextualSurface = meridianContextual
    ? JSON.stringify([...contextualScope, contextualCardChoiceShape(meridianContextual, view.decision)]) : undefined;
  const choiceRef = (hasPilotOffer && choicePreview?.contextualOffer === contextualOffer)
    && choicePreview?.decision === view.decision?.id ? choicePreview?.ref : undefined;
  const choiceCard = choiceRef
    ? visibleCards.get(choiceRef) ?? stack.find((item) => asRecord(item).id === choiceRef)
    : undefined;
  const pinInspector = (value: JsonValue | null) => {
    const ref = asRecord(value).id;
    if (typeof ref === "string" && ref) setPinnedCardRef(ref);
  };
  const decisionSeat = tableSeat(view.decision?.actor) ?? tableSeat(ownSeat);
  const showRail = Boolean(stackTargetStep) || (hasStack ? !stackMinimized : railOpen);
  const selectedTraceItem = showRail ? stack.find((item) => asRecord(item).id === traceStackId) : undefined;
  const focusedStackItem = showRail ? stack.find((item) => asRecord(item).id === focusedStackId) : undefined;
  const tracedStackItem = asRecord(showRail ? selectedTraceItem ?? focusedStackItem ?? stack[0] : undefined);
  const traceOrigin = asRecord(asRecord(asRecord(selectedTraceItem).trace).source).ref;
  const stackSource = String(tracedStackItem.id ?? "");
  const abilityOrigin = tracedStackItem.kind === "activated_ability"
    ? asRecord(asRecord(tracedStackItem.trace).source).ref : undefined;
  const stackTargets = tracedStackItem.targets
    ? asList(tracedStackItem.targets).map(String) : [];
  const labelFor = (ref: string) => {
    const name = safeProjectedLabel(visibleCards.get(ref), labels.get(ref), currentView.principal, ref);
    const position = stackPositions.get(ref);
    return position && stack.length > 1 ? `${name} · Stack #${position}` : name;
  };
  const describeEvent = (event: PublicGameEvent) => publicEventSummary(event, (ref) => {
    const card = visibleCards.get(ref);
    if (isUnauthorizedFaceDownCard(card, currentView.principal)) return faceDownPlaceholder(card);
    const label = labels.get(ref);
    return label?.trim() === "?" ? "Face-down card" : label;
  });
  const latestPublicEvent = logHistory.events[0] ?? projectedPublicEvents(currentView).at(-1);
  // Use only public events in this projection. Never infer a win condition
  // from the board or present a private choice as a match highlight.
  const closingPlay = lifecycle?.status === "complete"
    ? projectedPublicEvents(currentView).reverse().find(event => lifecycle.campaign
      ? campaignLossEvent(event, lifecycle)
      : event.summary.trim() && ["combat.damage", "effect.damage", "player.concede", "stack.resolve"].includes(event.code))
    : undefined;
  const logStartLabel = lifecycle?.spectator_delay_seconds ? "Oldest released event" : "Beginning of game";
  const { legalActions, cardActions, manaActions, displayActions, concedeAction, optionalActivations } =
    groupTableActions(isSpectator ? [] : view.decision?.legal_actions ?? [], labels, zoneOffers,
      handManuallyCollapsed, manualMana);
  const showContextual = liveDecision && actionChoices.length === 0
    && !((selectedAction && showPublicDraft) || meridianCombat?.confirm || battlefieldAttacks || (showStagedForm && !confirmConcession));
  const separateLibraryLook = Boolean(contextualAction?.form && libraryLookOperation(view.decision?.ctx.operation, contextualAction.form));
  const exileCastChoice = view.decision?.kind === "selection.exile_cast" && displayActions.length === 2
    && displayActions.some(({ id }) => id === "cast") && displayActions.some(({ id }) => id === "decline");
  const reviewCurrentChoice = Boolean(boardChoice || entering || selectedAction || parkedAction || battlefieldAttacks || contextualAction || handChoice || exileCastChoice);
  const abilityCard = selectedAction?.action === "activate" || (!reviewCurrentChoice && !actionChoices.length)
    ? permanent.abilityCard : undefined;
  const selectedAbilityRef = selectedAction?.action === "activate" ? String(selectedAction.source ?? "") : abilityRef;
  const { inspectionTarget: liveInspection, pinnedCard } = readerCards({
    inspection, visibleCards, stack, pinnedRef: pinnedCardRef, inspected: inspectedCard, choice: choiceCard,
    abilityRef: abilityCard || selectedAction?.action === "activate" ? selectedAbilityRef : undefined,
    fallback: hand[0] ?? inspectables?.resolved,
  });
  // A temporary teaching focus leaves the user's real pin and hover state intact.
  const guidedReader = lesson.stage === "haste" && lesson.readingGoreclaw && !lesson.heard.has("D2")
    ? asList(ownPlayer.bf).find(card => cardName(card).startsWith("Goreclaw")) : undefined;
  const inspectionTarget = guidedReader ?? abilityCard ?? liveInspection;
  const inspectionSeat = pinnedCard ? projectedCardSeat(view, pinnedCard) : undefined;
  const actionDisabled = submitting || Boolean(pendingRetry) || priorityAutomation.openingHoldsPending || loop.loop.kind === "running"
    || !liveDecision;
  const faceChoices = ownsMeridianChoice && actionChoices.length === 2
    ? castFaceChoices(actionChoices, visibleCards.get(String(actionChoices[0]?.card ?? "")), view) : undefined;
  const confirmAbility = showStagedForm && selectedAction?.action === "activate" && !selectedAction.form;
  const compactPayment = Boolean(showStagedForm && selectedAction
    && !minimizeInsteadOfCancel && (isCompactPayment(selectedAction, choiceValues) || (!manualMana && isFacePayment(selectedAction))));
  const showCardActions = !actionDisabled && !reviewCurrentChoice && !actionChoices.length;
  const draftSource = showPublicDraft && selectedAction ? String(selectedAction.card ?? selectedAction.source ?? "") : fieldChoice?.source ?? "";
  const draftTargets = fieldChoice?.selection.selected ?? publicSteps.flatMap((step) => step.group ? step.selected : []);
  const payers = publicSteps.flatMap(step => step.field === "cost_cards" || isNativeCostSlot(step.field) ? step.selected : []);
  const showTargetList = Boolean(showPublicDraft && view.decision?.id === targetListDecision);
  const setTargetList = (open: boolean) => setTargetListDecision(open ? view.decision?.id ?? "" : "");
  const targetLimitReached = currentStep?.maximum === 0 || (currentStep?.group
    && (currentStep.maximumFromX || currentStep.minimum === 0) && currentStep.maximum > 1
    && currentStep.selected.length >= currentStep.maximum);
  const publicSelection: TableObjectSelection | null = !isSpectator && currentStep ? {
    refs: targetLimitReached ? currentStep.selected : currentStep.refs,
    selected: currentStep.selected,
    select(ref) {
      if (actionDisabled) return;
      const next = stageAbilityStep(currentStep, ref, publicSteps, choiceValues, Boolean(selectedAction?.action === "activate"));
      stageChoices(next.values);
      if (next.stage) setPublicStage(next.stage);
    },
  } : fieldChoice?.selection ?? null;
  const actionsForCard = (ref: string) => zoneOffers.get(ref)?.actions ?? cardActions.filter((action) =>
    String(action.card ?? action.source ?? "") === ref
    && (action.mana_ability !== true || manualMana || requiresManaPaymentChoice(action)),
  );
  const controlsFor = !isSpectator && !guidedReader ? permanent.controls({
    offers: legalActions, current: () => viewRef.current === rawView, enabled: showCardActions, owns: !!ownsMeridianChoice,
    queue: queueActivation, close: () => setPinnedCardRef(null),
  }) : undefined;
  const fan = selectHandFan(hand, handZones, previousZoneIds, ownSeat, actionsForCard, view.definitions, asList(ownPlayer.gy));
  function freshFanEntry(ref: string, at: TableEpoch) {
    const latest = viewRef.current;
    return latest && sameTableEpoch(at, tableEpoch(gameId, latest, streamGeneration.current))
      ? fan?.cards.find(entry => entry.id === ref) : undefined;
  }
  function activateFan(ref: string, at: TableEpoch) {
    const entry = freshFanEntry(ref, at);
    if (entry && lesson.inspect) {
      setInspectedCard(entry.card);
      lesson.examine(entry.name);
      return;
    }
    if (!entry || actionDisabled) return;
    if (handChoice) {
      if (!entry.offered) handChoice.select(ref);
      return;
    }
    if (!entry.offered && !showPublicDraft && !publicSelection && !selectedAction && !parkedAction &&
        !actionsForCard(ref).some(a => a.action === "cast") &&
        (!ownsMeridianChoice || view?.decision?.kind === "priority") &&
        responseQueue.propose(entry.card)) return;
    if (publicSelection?.refs.includes(ref)) publicSelection.select(ref);
    else if (entry.offered && (!entry.playable || !ownsMeridianChoice || !showCardActions)) setInspectedCard(entry.card);
    else if (!showPublicDraft) chooseCardAction(actionsForCard(ref), entry.card,
      document.querySelector<HTMLElement>(`[data-fan-entry="${CSS.escape(ref)}"], [data-zone-offer][data-card-ref="${CSS.escape(ref)}"]`) ?? undefined);
  }
  function dropFan(ref: string, at: TableEpoch, x: number, y: number) {
    if (!showCardActions || battlefieldAttacks || showPublicDraft || !freshFanEntry(ref, at)?.dropHint
      || !overPlayArea(document, x, y)) return false;
    handleCardDrop(ref);
    return true;
  }
  const activeSeat = String(turn.active ?? "");
  const prioritySeat = String(turn.priority ?? "");
  const actionWindow = { activeSeat, ownSeat, phase: String(turn.phase ?? ""), stackDepth: stack.length };
  const selectedCardRef = draftSource || selectedAbilityRef || String(asRecord(cardContext ?? undefined).id ?? "");
  const handCollapsed = handManuallyCollapsed || (
    tablePreferences.handAutoCollapse && hand.length === 0 && handZones.size === 0
  );
  const { orderedPlayers, boardPlayer, activeBoards, spectatorSeat, opponents, detached } = sessionBoards({
      players, ownSeat, activeSeat, isSpectator, loopPlayback, showRestoredBattlefields, followedSeat,
      tablePreferences, compactBoards, compactOwnBoard, hasCompanion: !!boardsWindow.host, detachedSeats,
    });
  const {
    arrowSeats, combatArrows, links, attackAim, combatPriorityRefs, zones,
    detachedStack, detachedTraceOrigin, detachedTargets, detachedInspection,
  } = deriveCombatAndDetachedState({
    view, orderedPlayers, stack, opponents, detached, isSpectator, turnStep: turn.step,
    combat, battlefieldAttacks, meridianCombat, entering, blockDraft, draftSource, ownSeat, draftTargets,
    detachedTraceStackId, detachedStackFocus, detachedInspectionRef, inspection, inspectables,
  });
  const inspectDetached = (card: JsonValue) => setDetachedInspectionRef(String(asRecord(card).id ?? ""));
  const colorStyle = tableColorStyle(tableColors);
  const tableStyle = { ...shellStyle, ...tablePreferenceStyle(tablePreferences), ...colorStyle };
  const turnPresentation = {
    turnSequence: Number(turn.seq ?? 0),
    personalTurn: personalTurnNumber(turn.number, asRecord(players[activeSeat]).turns_begun),
    activeSeat,
    prioritySeat,
    phase: String(turn.phase ?? ""),
    step: String(turn.step ?? ""),
    combatDamageStep: Number(combat.damage_step ?? 0),
    firstStrikeStep: Boolean(combat.first_strike_step),
    lifecycleStatus: lifecycle?.status ?? "loading",
  };

  function toggleStackRail() {
    if (hasStack) setStackMinimized((minimized) => !minimized);
    else setRailOpen((open) => !open);
    setFocusedStackId("");
    setTraceStackId("");
  }

  const renderStack = (fullScreen: boolean) => renderSessionStackPanel({
    fullScreen, stack, currentView, labels, labelFor, stackPositions, draftSource, stackTargets,
    traceStackId, setTraceStackId, setFocusedStackId, toggleStackRail, stackToggleRef,
    setInspectedCard, publicSelection, setActivityFullscreen, pinInspector,
  });

  const railPanel = (panel: RightRailPanel) => renderSessionRailPanel({
    panel, activityFullscreen, renderStack, currentView, logHistory, logStartLabel,
    visibleCards, describeEvent, players, latestTurn: Number(turn.seq), setInspectedCard,
    activityCollapsed, setActivityCollapsed, tablePreferences, setActivityFullscreen, activityDialogHost,
    showContextual, contextualSurface, focusCurrentChoice, openActivityWindow, hasStack, activityHost,
    closeActivityWindow, controlsFor, sizing, inspectionTarget, guidedReader, choiceCard, inspection,
    relatedCards, abilityCard, setTablePreference, pinInspector, selectedAction, permanent,
  });

  function selectPaletteOffer(actionId: string) {
    const latest = viewRef.current;
    const currentAction = latest?.decision?.legal_actions.find(({ id }) => id === actionId);
    if (actionDisabled || isSpectator || reviewCurrentChoice || latest !== currentView || !currentAction) {
      setNotice(expiredActionNotice);
      return;
    }
    if (chooseAction(currentAction) && currentAction.action !== "concede") focusCurrentChoice();
  }

  const tableCommands = () => collectTableCommands({
    choiceDetail: !isSpectator && reviewCurrentChoice && view?.decision
      ? selectedAction ? actionTitle(selectedAction) : (() => {
          const generic = decisionHeading(view.decision);
          return generic === "Make a choice" ? nativeDecisionHeading(view.decision) || generic : generic;
        })()
      : undefined,
    actions: !isSpectator && !actionDisabled && !reviewCurrentChoice ? legalActions : [],
    manualMana, actionWindow, visibleCards, stack,
    openStack: () => {
      if (hasStack) setStackMinimized(false);
      else setRailOpen(true);
      window.requestAnimationFrame(() => stackToggleRef.current?.focus({ preventScroll: true }));
    },
    openLog: () => setActivityFullscreen(true),
    focusCurrentChoice, selectPaletteOffer, pinInspector,
  });

  const paletteBlocked = Boolean(loopPlayback || activityFullscreen || zoneBrowser || pinnedCardRef || actionChoices.length
    || confirmConcession || separateLibraryLook);
  const dockSuspended = Boolean(paletteOpen || activityFullscreen || zoneBrowser || pinnedCardRef || confirmConcession || (rewindSeat && rewindOpen));
  const priorityTools = !nativeManual && !guidedTurn && !isSpectator && lifecycle?.status === "active" && (
    <SessionPriorityTools priorityAutomation={priorityAutomation} personalTurn={turnPresentation.personalTurn}
      priorityPreferences={priorityPreferences} optionalActivations={optionalActivations}
      togglePriorityStop={togglePriorityStop} changeStops={changeStops} setTablePreferences={setTablePreferences}
      updatePriorityStops={updatePriorityStops} accountTable={accountTable} setTablePreference={setTablePreference}
      opponents={opponents}  />
  );
  const floatingMana = !loopPlayback && Object.values(asRecord(ownPlayer.mana)).some(amount => Number(amount) > 0);
  const detachBoards = (
    <SessionDetachBoardsControl opponents={opponents} detachedSeats={detachedSeats} setDetachedSeats={setDetachedSeats}
      openBoardsWindow={boardsWindow.open} dismissRestoredBattlefields={dismissRestoredBattlefields} setNotice={setNotice} />
  );
  const foldTools = (previewCompact ?? compactBoards) && !isTerminal;
  // The guide points to the mana switch. Keep this one control beside
  // the phase bar while it is needed, even when the other tools collapse.
  const teachingMana = foldTools && guidedTurn && lesson.stage === "tap";
  const toolbar = (
    <SessionToolbar offline={Boolean(review)} connection={connection} setReconnectNonce={setReconnectNonce} onExit={exitGame}
      teachingMana={teachingMana} foldTools={foldTools} isTerminal={isTerminal}
      isSpectator={isSpectator} lifecycle={lifecycle}  tablePreferences={tablePreferences}
      priorityAutomation={priorityAutomation} guidedTurn={guidedTurn} lesson={lesson} manualMana={manualMana}
      setTablePreference={setTablePreference} rewindSeat={rewindSeat ?? null} gameId={gameId} view={view}
      rewindToggleRef={rewindToggleRef} recoveringRewind={recoveringRewind} setRewindOpen={setRewindOpen}
      priorityTools={priorityTools} guest={guest} showEmotes={showEmotes} setPreviewCompact={setPreviewCompact}
      deckLook={deckLook} orderedPlayers={orderedPlayers} setFigures={setFigures} setSeatEmotes={setSeatEmotes}
      statusLabel={statusLabel} waitingCodexSeats={waitingCodexSeats} tableCommands={tableCommands}
      paletteOpen={paletteOpen} setPaletteOpen={setPaletteOpen} paletteBlocked={paletteBlocked}
      deviceOptions={deviceOptions} system={system} lastMove={lastMove} actionDisabled={actionDisabled}
      concedeAction={concedeAction} chooseAction={chooseAction} showInspection={showInspection}
      setShowInspection={setShowInspection} setActivityFullscreen={setActivityFullscreen} loopPlayback={loopPlayback}
      results={results} opponents={opponents} detachBoards={detachBoards} accountTable={accountTable}
      sizing={sizing} sleeve={sleeve} sleeveNotice={sleeveNotice} ownSeat={ownSeat}
      arrivalAppearance={arrivalAppearance} tableColors={tableColors} setTableColors={setTableColors}
      resetTablePreferences={resetTablePreferences} setHandManuallyCollapsed={setHandManuallyCollapsed}
      setTablePreferences={setTablePreferences} lifecycleActions={lifecycleActions} liveDecision={liveDecision}
      codexSpeeds={codexSpeeds} changeCodexSpeed={changeCodexSpeed} setNotice={setNotice} />
  );

  function inspectChoice(card: JsonValue, anchor?: HTMLElement) {
    const safeCard = sanitizeFaceDownCard(card, currentView.principal) ?? card;
    const ref = asRecord(safeCard).id;
    if (typeof ref === "string" && currentView.decision) {
      setChoicePreview({ decision: currentView.decision.id, contextualOffer, ref, anchor });
    }
    setInspectedCard(safeCard);
  }
  const clearChoicePreview = () => setChoicePreview(undefined);
  const renderContextualChoice = (action: LegalAction, presentation: DecisionPresentation, hidden = false) =>
    renderSessionContextualChoice({
      action, presentation, hidden, contextualSurface, contextualScope, chapter, currentView, targetDraft: pendingTargets?.control,
      autoPass: tablePreferences.autoPass, actionDisabled, dockSuspended, submitting,
      labelFor, inspectChoice, clearChoicePreview, setBlockDraft, act,
    });
  const renderStagedChoice = (presentation?: DecisionPresentation) =>
    renderSessionStagedChoice({
      presentation, selectedAction, showStagedForm, visibleCards, minimizeInsteadOfCancel, currentView,
      compactPayment, stagedChoiceRef, choiceDialogRef, decisionSeat, labelFor, currentChoiceDetail,
      choiceValues, choiceErrors, manualMana, submitting, connection, commitBlocked, inspectChoice,
      clearChoicePreview, pinInspector, dismissChoice, stageChoices, startManualPayment, submitChoice,
    });

  const groupMana = meridianGroupMana(view.decision?.legal_actions ?? [], actionDisabled || Boolean(publicSelection || meridianCombat), act);
  const offeredLands = view.decision?.ctx.operation === "choose_untap_lands"
    ? Object.keys(asRecord(view.decision.ctx.land_ownership)) : [];
  const inlineWatch = isSpectator && !isTerminal && lifecycle?.status === "active";
  const waitingSeats = (lifecycle?.pending_principals ?? []).filter(principal => !isEliminatedSeat(players[principal.slice(6)]));
  const follow = (seat: string) => { dismissRestoredBattlefields(); setFollowedSeat(seat); };
  const watchBoardView = isSpectator && <SpectatorBoardView seats={activeBoards.map(([seat]) => seat)} followedSeat={spectatorSeat} onFollowSeat={follow} />;
  const sceneSeats = selectSceneSeats(view,
    orderedPlayers.filter(([seat, player]) => !isEliminatedSeat(boardPlayer(seat, player))
      && (isSpectator || !detached.has(seat)))
      .map(([seat, player]) => [seat, boardPlayer(seat, player)] as const),
    [...(publicSelection?.refs ?? []), ...(meridianCombat?.selection.refs ?? []), ...payers, ...draftTargets, ...combatPriorityRefs, ...stackTargets, ...offeredLands, selectedCardRef], boardAttachments, relatedCards,
    { showCardActions, manualMana, zoneOffers }, groupMana);

  const fieldSelection = publicSelection ?? meridianCombat?.selection ?? null;
  const interactions = permanentInteractions({
    pin: permanent.toggleCard, manualMana, playback: !!loopPlayback, reviewing: reviewCurrentChoice, showCardActions, spectator: isSpectator,
    current: () => Boolean(epoch && viewRef.current
      && sameTableEpoch(epoch, tableEpoch(gameId, viewRef.current, streamGeneration.current))),
    disabled: actionDisabled || isSpectator, selection: fieldSelection, cards: visibleCards,
    openZone: setZoneBrowser, actionsForCard, choose: chooseCardAction,
  });
  const fieldHover = inspection.contextual?.role === "field" ? inspection.contextual : undefined;
  const previewCard = !selectedAction && abilityCard || (!abilityCard && fieldHover ? inspection.card : undefined);
  const previewRef = abilityCard ? abilityRef : fieldHover?.ref;
  const decisionSurfaceKey = loopPending && detectedLoop.loop
    ? detectedLoop.loop.id : JSON.stringify([view.decision?.actor, view.decision?.id, selectedAction?.id]);

  return (
    <TableInspectionScope enabled={!loopPlayback} channel={inspection.channel} options={deviceOptions.hoverPreview}>
    <ManualChoices.Provider value={Boolean(review)}>
    <CampaignDuelScope guestId={guest.guest_id} gameId={gameId} lifecycle={review ? null : lifecycle}
      opening={!isTerminal && turnPresentation.turnSequence === 0}>
    <MatchArtworkProvider offline={Boolean(review)} key={review ? gameId : gameId + ":" + view.principal} gameId={gameId} view={view} >
      {!review && !opening && <GameCardImageWarmup view={view} includeBoard={false} />}
      <OpeningTable.Provider value={opening}>
      <FinalCombat.Provider value={finale}>
      <main
        className={`game-shell${isSpectator ? " spectator-table" : ""} density-${tablePreferences.boardDensity}`}
        ref={activityDialogHost}
        inert={opening} aria-busy={opening || undefined} data-table-preparing={opening || undefined}
        {...sessionInput}
        data-game-id={String(asRecord(state.game).id ?? gameId)}
        data-custom-colors={colorStyle ? "true" : undefined}
        data-tabletop="true"
        data-audit-action={review ? selectedAction?.id ?? contextualAction?.id : undefined}
        data-view-revision={view.viewRevision}
        data-state-revision={lifecycle?.state_revision ?? -1}
        data-command-count={lifecycle?.commands ?? 0}
        data-event-count={lifecycle?.events ?? 0}
        data-lifecycle-status={lifecycle?.status ?? "loading"}
        data-final-combat={finale?.phase} data-final-hits={finale?.keys.join(" ")}
        data-phase={String(turn.phase ?? lifecycle?.phase ?? "")}
        data-step={String(turn.step ?? lifecycle?.step ?? "")}
        data-active-player={activeSeat}
        data-priority-player={prioritySeat}
        data-latest-event-id={latestPublicEvent?.id ?? 0}
        data-latest-event-code={latestPublicEvent?.code ?? ""}
        data-last-persistence-ms={Math.round((lifecycle?.persistence.last_total_seconds ?? 0) * 1000)}
        data-last-derived-review-ms={Math.round((lifecycle?.persistence.last_derived_review_seconds ?? 0) * 1000)}
        style={tableStyle}
      >
        {!loopPlayback && <SessionOutcomes key={responseScope} view={view} {...results}
          motion={deviceOptions.motion && connection === "LIVE"}
          pending={Boolean(pendingRetry || selectedAction || (view.decision?.cap && view.decision.kind !== "priority"))} />}
        {responseQueue.intent && !selectedAction && !actionChoices.length && !parkedAction &&
          (!ownsMeridianChoice || view.decision?.kind === "priority") &&
          <QueuedResponse queue={responseQueue} synced={priorityAutomation.sync.synced}
            error={priorityAutomation.sync.error || priorityAutomation.sync.conflict}
            disabled={actionDisabled || awaitingProjection || priorityAutomation.scheduledConcession}
            onQueue={() => { priorityAutomation.resetYield(); responseQueue.confirm(); }}
            onReview={offer => {
              const latest = viewRef.current;
              if (!latest || !responseQueue.intent || latest.viewRevision !== view.viewRevision ||
                  latest.decision?.cap !== view.decision?.cap || latest.principal !== view.principal) return;
              const fresh = responseWindow(latest, responseScope, responseQueue.intent)?.offers.find(a => a.id === offer.id);
              if (!fresh) return;
              responseQueue.clear();
              priorityAutomation.resetYield();
              chooseAction(fresh, undefined, fresh.action === "activate" && !!fresh.form, "review");
            }} />}
        {isSpectator && !inlineWatch && !(isTerminal && lifecycle?.campaign) && <div className="watch-mode-banner" data-testid="watch-mode"><strong>WATCH MODE</strong><span>Public table and game log · no player controls</span></div>}
        {[
          ...(!isSpectator && !isTerminal ? [["decision-tray", "Skip to current actions"]] : []),
          ...(!isSpectator && !handCollapsed && !isTerminal ? [["meridian-hand", "Skip to hand"]] : []),
          ...(lifecycle?.status === "complete" && !loopPlayback ? [["match-result", "Skip to result"]] : [["meridian-battlefield", "Skip to battlefield"]]),
          ...(!loopPlayback && (showRail || tablePreferences.activityVisible)
            ? [["meridian-stack-activity", showRail && !activityFullscreen ? "Skip to stack" : "Skip to activity"]] : []),
          ["meridian-game-menu", "Skip to game menu"],
        ].map(([target, label]) => <a className="skip-link" href={"#" + target} key={target} onClick={event => {
          event.preventDefault();
          const doc = event.currentTarget.ownerDocument;
          const destination = doc.getElementById(target);
          if (target === "meridian-stack-activity" && (!destination || !destination.getClientRects().length
            || doc.defaultView?.getComputedStyle(destination).visibility === "hidden")) {
            setActivityFullscreen(true);
          } else {
            (destination ?? doc.getElementById("decision-tray"))?.focus({ preventScroll: true });
          }
        }}>{label}</a>)}
        <header className="game-topbar" ref={topbar}>
          <MeridianTurnBar value={turnPresentation} toolbar={toolbar}
            preferences={priorityPreferences} seats={orderedPlayers.map(([seat]) => seat)}
            onAdvance={!isTerminal && !guidedTurn && priorityAutomation.canAdvancePhase && !actionDisabled && !hasStack && !holdForAbility ? priorityAutomation.advanceToPhase : undefined}
            onUpdate={nativeManual || isTerminal || guidedTurn || isSpectator || priorityAutomation.sync.discovering ? undefined : updatePriorityStops}
            holding={isTerminal ? undefined : priorityAutomation.held} />
        </header>
        {chapter.active && <BoardGuide chapter={chapter} view={view} guestId={guest.guest_id}
          inspecting={inspection.card ? cardName(inspection.card) : inspectionTarget ? cardName(inspectionTarget) : undefined}
          finished={isTerminal} winner={lifecycle?.winner} blocked={lifecycle?.practice?.blocked}
          menu={abilityRef} draft={typeof selectedAction?.source === "string" ? selectedAction.source : selectedAction?.card as string | undefined}
          review={!!selectedAction && targetRefs(choiceValues).length > 0} onExit={exitLesson} onNext={changeLesson} busy={leavingRoom} />}
        {lesson.enabled && !isTerminal && !isSpectator && <LiveLesson lesson={lesson} onNext={changeLesson} opening={leavingRoom}
          assigned={Boolean(battlefieldAttacks?.count || Object.keys(meridianCombat?.blocks ?? {}).length)}
          assignedCount={battlefieldAttacks?.count || Object.keys(meridianCombat?.blocks ?? {}).length}
          choosingDefender={!!battlefieldAttacks?.source} inspecting={inspectionTarget ? cardName(inspectionTarget) : undefined}
          choosingBlock={Boolean(meridianCombat?.aim)} blocked={lifecycle?.practice?.blocked}
          guestId={guest.guest_id} onExit={exitLesson} />}
        <SessionBanners connection={connection} notice={notice} sleeveNotice={sleeveNotice} reconnectAttempts={reconnectAttempts}
          resultDetails={lifecycle?.status === "complete" ? {
            motion: deviceOptions.motion, turn: turnPresentation.personalTurn, step: exactStepLabel(turnPresentation),
            play: closingPlay && describeEvent(closingPlay), actor: closingPlay?.actor,
          } : undefined}
          passes={asList(turn.passes).filter((seat): seat is string => !!tableSeat(seat))}
          lifecycle={lifecycle} showInspection={showInspection} statusLabel={statusLabel}
          codexPause={codexPause} rewindPaused={rewindPaused} rewindSeat={rewindSeat}
          onReviewRewind={() => rewindToggleRef.current?.click()} loopPlayback={loopPlayback}
          returnToPractice={returnToPractice} preparingRematch={preparingRematch} leavingRoom={leavingRoom}
          playAgain={playAgain} leaveGameRoom={leaveGameRoom} />

        <TabletopStageView gameId={gameId} lifecycle={lifecycle} publicSelection={publicSelection} stack={stack}
            setStackMinimized={setStackMinimized} setInspectedCard={setInspectedCard} setTraceStackId={setTraceStackId}
            loopPlayback={loopPlayback} deviceOptions={deviceOptions} tableWorld={tableWorld} sceneSeats={sceneSeats}
            ownSeat={ownSeat} sleeve={sleeve} botSleeves={botSleeves} view={view} isSpectator={isSpectator}
            arrivalAppearance={arrivalAppearance} turnSequence={turnPresentation.turnSequence} waitingSeats={waitingSeats}
            inspectBoard={inspectBoard} groupMana={groupMana} acceptedStream={acceptedStream}
            connection={review && !review.motion ? "REVIEW" : connection}
            rewindPaused={rewindPaused} recoveringRewind={recoveringRewind} seatEmotes={review?.emotes ?? seatEmotes}
            tableFigures={tableFigures} personalFigure={personalFigure} choiceRef={choiceRef}
            selectedAbilityRef={selectedAbilityRef ?? ""} fieldSelection={fieldSelection} selectedAction={selectedAction}
            currentStep={currentStep} showTargetList={showTargetList} draftSource={draftSource} entering={entering}
            meridianCombat={meridianCombat} labelFor={labelFor} boardChoice={fieldChoice} draftTargets={draftTargets}
            stackTargets={stackTargets} payers={payers} interactions={interactions} spectatorSeat={spectatorSeat}
            follow={follow} hasStack={hasStack} showRail={showRail} focusedStackItem={focusedStackItem}
            selectedTraceItem={selectedTraceItem} players={players} setZoneBrowser={setZoneBrowser}
            liveDecision={liveDecision} guidedTurn={guidedTurn} showEmotes={showEmotes} floatingMana={floatingMana}
            ownPlayer={ownPlayer} visibleCards={visibleCards} railPanel={railPanel} inlineWatch={inlineWatch}
            watchBoardView={watchBoardView} toggleStackRail={toggleStackRail} handChoice={handChoice}
            handManuallyCollapsed={handManuallyCollapsed} setHandManuallyCollapsed={setHandManuallyCollapsed}
            fan={fan} epoch={epoch} lesson={lesson} hand={hand} selectedCardRef={selectedCardRef}
            ownsMeridianChoice={Boolean(ownsMeridianChoice)} showCardActions={showCardActions}
            holdForAbility={Boolean(holdForAbility)} battlefieldAttacks={battlefieldAttacks} showPublicDraft={showPublicDraft}
            activateFan={activateFan} dropFan={dropFan} />
        <div ref={bottomDockRef} style={inlineWatch || isTerminal ? { display: "none" } : undefined} data-terminal={isTerminal || undefined} className={`table-bottom-dock${isSpectator ? " spectator" : ""}`} data-testid="table-bottom-dock"
          data-manual-hand-width={manualHandWidth && !handCollapsed ? "true" : undefined}>

          {!isSpectator && pendingRetry && (
            <section className="retry-panel" role="alert" data-testid="command-retry">
              <div><strong>Command delivery is uncertain</strong><span>Retry “{pendingRetry.label}” to recover its result.</span></div>
              <button type="button" disabled={submitting || connection !== "LIVE"} onClick={retry}>{submitting ? "Checking…" : "Retry exact command"}</button>
            </section>
          )}
          {!isSpectator && parkedAction && <aside className="manual-cast-draft">
            <strong>{parkedAction.label ?? "Spell to cast"}</strong>
            <button type="button" disabled={!canResumeDraft} onClick={resumeDraft}>Resume cast</button>
            <button type="button" className="secondary-button" onClick={dismissParkedDraft}>Discard draft</button>
            {parkedOfferUnavailable && <small role="status">This spell is unavailable in this priority window.</small>}
          </aside>}

          {/* A new choice can arrive before the previous receipt. Give the
              exact retry sole use of the dock until delivery is known. */}
          {!isTerminal && !pendingRetry && (
            <SessionDecisionTray key={review?.resetKey}  gameId={gameId} view={view} lifecycle={lifecycle}
              decisionSurfaceKey={decisionSurfaceKey} contextualSurface={contextualSurface}
              showTargetList={showTargetList} setTargetList={setTargetList} faceChoices={faceChoices}
              actionChoices={actionChoices} setActionChoices={setActionChoices} loopPending={loopPending}
              detectedLoop={detectedLoop} detectedLoopSeat={detectedLoopSeat} liveDecision={liveDecision}
              confirmAbility={confirmAbility} compactPayment={compactPayment} showPublicDraft={showPublicDraft}
              battlefieldAttacks={battlefieldAttacks} meridianCombat={meridianCombat} boardChoice={boardChoice}
              handChoice={handChoice} contextualAction={contextualAction}
              showStagedForm={showStagedForm} confirmConcession={confirmConcession}
              choosingLoyaltyAbility={choosingLoyaltyAbility} selectedAction={selectedAction}
              dockSuspended={dockSuspended} decisionSeat={decisionSeat} loopPlayback={loopPlayback}
              loopResult={loopResult} setDismissedLoopResult={setDismissedLoopResult}
              detectedLoopHold={detectedLoopHold} meridianContextual={meridianContextual}
              showContextual={showContextual} renderContextualChoice={renderContextualChoice}
              renderStagedChoice={renderStagedChoice} isSpectator={isSpectator} waitingSeats={waitingSeats}
              liveTable={liveTable} visibleCards={visibleCards} pinInspector={pinInspector} fixedDamage={fixedDamage}
              manualMana={manualMana} chooseAction={chooseAction} choiceValues={choiceValues} publicSteps={publicSteps}
              currentStep={currentStep} stagedChoiceRef={stagedChoiceRef} setPublicStage={setPublicStage}
              stageChoices={stageChoices} dismissChoice={dismissChoice}
              submitDraft={submitDraft} spellTravel={spellTravel} draftSource={draftSource}
              draftTargets={draftTargets} startManualPayment={startManualPayment} labelFor={labelFor}
              choiceErrors={choiceErrors} actionDisabled={actionDisabled} decisionAnswered={decisionAnswered}
              commitBlocked={commitBlocked} entering={entering} canStageCombat={canStageCombat}
              guidedTurn={guidedTurn} detached={detached} setInspectedCard={setInspectedCard}
              choiceMinimized={choiceMinimized} setMinimizedChoice={setMinimizedChoice} legalActions={legalActions}
              actionWindow={actionWindow} priorityAutomation={priorityAutomation} foldTools={foldTools}
              lesson={lesson} awaitingProjection={awaitingProjection} submitting={submitting}
              currentChoiceDetail={currentChoiceDetail} deviceOptions={deviceOptions} hand={hand}
              displayActions={displayActions} handManuallyCollapsed={handManuallyCollapsed}
              setHandManuallyCollapsed={setHandManuallyCollapsed} manaActions={manaActions}
              setManualMana={(wasManual) => setTablePreference("autoMana", wasManual)}
              exileCastChoice={exileCastChoice} act={act} choiceCard={choiceCard} choicePreview={choicePreview} />
          )}
        </div>
        <SessionOverlays loopPlayback={loopPlayback} zoneBrowser={zoneBrowser} boardPlayer={boardPlayer}
          players={players} zoneDialogRef={zoneDialogRef} view={view} publicSelection={publicSelection}
          visibleCards={visibleCards} selectedCardRef={selectedCardRef} actionsForCard={actionsForCard} actionDisabled={actionDisabled}
           setZoneBrowser={setZoneBrowser} chooseCardAction={chooseCardAction}
          pinnedCardRef={pinnedCardRef} responseQueue={responseQueue}
          showPublicDraft={showPublicDraft} meridianCombat={meridianCombat} previewCard={previewCard}
          previewRef={previewRef} abilityCard={abilityCard} inspection={inspection} fieldHover={fieldHover}
          controlsFor={controlsFor} permanent={permanent}
          pinnedCard={pinnedCard} inspectionSeat={inspectionSeat}
          previewDialogRef={previewDialogRef} setPinnedCardRef={setPinnedCardRef} isSpectator={isSpectator}
          confirmConcession={confirmConcession} dismissChoice={dismissChoice}
          renderStagedChoice={renderStagedChoice} spellTravel={spellTravel} links={links}
          boardsWindowHost={boardsWindow.host} draftSource={draftSource} stackSource={stackSource}
          abilityOrigin={abilityOrigin} boardChoice={fieldChoice} currentStep={currentStep}
          draftTargets={draftTargets} stackTargets={stackTargets}
          traceOrigin={traceOrigin} zones={zones} stackPositions={stackPositions} combatArrows={combatArrows}
          attackAim={attackAim} arrowSeats={arrowSeats} />
        {!isSpectator && boardsWindow.host && (
          <DetachedBoardsPortal host={boardsWindow.host}  colorStyle={colorStyle}
            tableStyle={tableStyle} orderedPlayers={orderedPlayers} detached={detached} links={links}
            opponents={opponents} boardPlayer={boardPlayer} activeSeat={activeSeat} prioritySeat={prioritySeat}
            lifecycle={lifecycle} view={view} labelFor={labelFor} boardAttachments={boardAttachments}
            tablePreferences={tablePreferences} inspectDetached={inspectDetached} choiceRef={choiceRef}
            detachedTargets={detachedTargets} combatPriorityRefs={combatPriorityRefs} entering={entering}
            publicSelection={publicSelection} selectedCardRef={selectedCardRef} hasStack={hasStack} stack={stack}
            stackPositions={stackPositions} detachedTraceStackId={detachedTraceStackId}
            setDetachedTraceStackId={setDetachedTraceStackId} setDetachedStackFocus={setDetachedStackFocus}
            loopPlayback={loopPlayback} detachedInspection={detachedInspection} draftSource={draftSource}
            detachedStack={detachedStack} detachedTraceOrigin={detachedTraceOrigin} zones={zones}
            combatArrows={combatArrows} attackAim={attackAim} arrowSeats={arrowSeats} />
        )}
        {notice && <div className="toast" role="status" aria-live="polite">{notice}</div>}
      </main>
      {opening && <TableOpening key={view.principal} host={activityDialogHost} principal={view.principal} reveal={setOpenedFor}
        expectHand={(!handManuallyCollapsed || !!handChoice) && hand.length > 0} />}
      </FinalCombat.Provider>
      </OpeningTable.Provider>
    </MatchArtworkProvider>
    </CampaignDuelScope>
    </ManualChoices.Provider>
    </TableInspectionScope>
  );
}
