import { interfaceSound } from "./tabletop/audio/interfaceSound";
import { lazy, Suspense, useCallback, useLayoutEffect, type CSSProperties, FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type GameLifecycle, type Guest, type PublicGameEvent, type Room, type SystemStatus, streamUrl, streamProtocols } from "./api";
import { AdaptiveDecisionSurface, type DecisionPresentation } from "./AdaptiveDecisionSurface";
import { ExileCastChoice } from "./ExileCastChoice";
import { createPortal } from "react-dom";
import { useCompanionWindow } from "./useCompanionWindow";
import { sessionBoards } from "./table/session/sessionBoards";
import { useLoopPlayback } from "./useLoopPlayback";
import { clearTriggerResponses, ContextualDecision, contextualDecisionAction, useFixedDamage } from "./ContextualDecision";
import { libraryLookOperation } from "./LibraryLookDecision";
import { BattlefieldAttackControls, useBattlefieldAttacks } from "./BattlefieldAttacks";
import { isStarterRoom, tutorialView } from "./tutorials/tutorialView";
import { projectedChoiceCards, projectedLabels } from "./CardChoiceGrid";
import {
  choiceCompatibilityErrors,
  executableChoices,
  initialChoices,
} from "./choices";
import type { JsonValue, LegalAction } from "./generated/protocol";
import { asList, asRecord, cardName, CardInspector, FloatingCardPreview, GameCardImageWarmup } from "./CardSurface";
import type { ProjectedView } from "./protocol";
import { useSessionSettings } from "./table/session/useSessionSettings";
import { actionTitle, actionTone, groupTableActions, canMinimizeChoice, decisionDetail, decisionHeading, isCardDropAction, isRoutineCast, needsActivationConfirmation, orderedTableSeats, personalTurnNumber, publicEventSummary, visibleActionLabel } from "./tablePresentation";
import { AutomationControls, ManaHelp, ManaPoolStatus } from "./TableStatus";
import { CardSizeSlider, TableSettings } from "./TableSettings";
import { RewindControl, useRestoredBattlefields, useRewindRecovery } from "./RewindControl";
import { TableLoading } from "./TableLoading";
import { type OpenTableZone, ZoneBrowser, ZonePiles } from "./TableZones";
import { TurnStatus } from "./TurnStatus";
import { TurnClockControls } from "./TurnClock";
import { PriorityControls } from "./PriorityControls";
import { PriorityActionMenu } from "./PriorityActionMenu";
import { TableResizeHandle } from "./TableResizeHandle";
import { requiresManaPaymentChoice } from "./tableAutomation";
import { QueuedResponse, useQueuedResponse } from "./table/QueuedResponse";
import { responseWindow } from "./table/responseIntent";
import { useTablePriorityLoop } from "./useTablePriority";
import { attachedBattlefieldCards, PlayerBoard } from "./PlayerBoard";
import { StackPanel } from "./StackPanel";
import { projectedCardSeat, tableSeat } from "./SeatLabel";
import { GameMenu, GameMenuQuickActions, OpponentBoardsControl } from "./GameMenu";
import { DecisionBookmarkAction } from "./DecisionBookmarks";
import { MatchArtworkMenu, MatchArtworkProvider } from "./MatchArtwork";
import { RecentActivity } from "./RecentActivity";
import { projectedActivityEvents, recordedPublicEventSummary } from "./activityPresentation";
import { usePublicEventHistory } from "./usePublicEventHistory";
import { PinnedTableViewer, TableCardViewer, useViewerSizing, usePinnedTableViewer } from "./TableCardViewer";
import { relatedCardIndex } from "./table/inspection/relatedCards";
import { projectedPublicEvents, TableMotion } from "./TableMotion";
import { handZoneOffers, type HandZoneOffer } from "./handZoneOffers";
import { HandRail, HandWidthDivider } from "./HandRail";
import { ManaText } from "./ManaText";
import { useDecisionInteraction } from "./useDecisionInteraction";
import { useStagedChoiceFocus } from "./useStagedChoiceFocus";
import type { ObservedTableAction } from "./useTableLoop";
import { LoopControls } from "./LoopControls";
import { DetectedLoopPrompt } from "./DetectedLoopPrompt";
import { useDetectedLoop } from "./useDetectedLoop";
import { PublicActionDraft, publicObjectSteps, stageAbilityStep, usesModeTargetDraft, type TableObjectSelection } from "./PublicActionDraft";
import { TargetArrowLayer, targetZones } from "./TargetArrowLayer";
import { arrowEndpoints, combatLinks, isEliminatedSeat } from "./combatPresentation";
import { companionLinks, CompanionHeader, CompanionMarkers } from "./CompanionLinks";
import {
  MAX_HAND_PANEL_HEIGHT,
  MIN_HAND_PANEL_HEIGHT,
  effectiveCardScale,
  tableColorStyle,
  tablePreferenceStyle,
  type OpponentView,
  type RightRailPanel,
  withoutPriorityActivityStops, withoutPriorityStops,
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
import { useGameStops, stopPreset } from "./table/session/useGameStops";
import { useTableDockClearance } from "./useTableDockClearance";
import { ReplayClipPanel } from "./ReplayClipPanel";
import { PostgameRecapControls } from "./PostgameRecap";
import { TableEmotes } from "./TableEmotes";
import { useAccountTableSettings } from "./useAccountTableSettings";
import { CodexSpeedControls } from "./CodexSpeedControls";
import { RoomPlayerInvites } from "./RoomSocialViews";
import { SpectatorBoardView, SpectatorDecisionStatus, WatchStatus } from "./SpectatorView";
import { SpectatorAdmissionPanel } from "./SpectatorAdmission";
import { PlayerShareRequests, SpectatorSharedZones } from "./SpectatorShares";
import { collectTableCommands, TableCommandPalette } from "./TableCommandPalette";
import { SubmittedDeckViewer } from "./SubmittedDeckViewer";

import { sameTableEpoch, tableEpoch, type TableEpoch, type TableRenderer } from "./table/session/tablePort";
import { selectTableSnapshot } from "./table/session/selectTableSnapshot";
import { startTableStream } from "./table/session/tableStream";
import { createCardDropHandler, watchBoardDrag } from "./table/session/boardDrag";
import { SessionBanners, SessionConnection, SessionStatus } from "./table/session/SessionBanners";
import { ActionChoiceButtons } from "./table/session/ActionChoiceButtons";
import { ClassicActionDialog, SessionInspectionDialog } from "./table/session/SessionDialogs";
import { CastFaceChoice,castFaceChoices } from "./tabletop/CastFaceChoice";
import { isCompactPayment,isFacePayment } from "./tabletop/compactPayment";
import { SessionStagedChoice } from "./table/session/SessionStagedChoice";
import { useMatchLifecycleActions } from "./table/session/useMatchLifecycleActions";
import { useSpellTravel } from "./tabletop/useSpellTravel";
import { useArrivalAppearance } from "./tabletop/arrivalAppearance";
import { useBoardSeed, useCosmeticRoster, useDeckLook, useMatchSleeve } from "./tabletop/deckAppearance";
import { codexCosmetics } from "./tabletop/codexCosmetics";
import { worldFor, worlds, worldIds, worldSetting } from "./tabletop/scene/worlds";
import { useMeridianDeviceOptions } from "./tabletop/renderingOptions";
import { MeridianAutomation, MeridianTurnBar, useEnterMeridian } from "./tabletop/MeridianTurnBar";
import { MeridianOpeningHandActions, MeridianPriorityActions } from "./tabletop/PriorityButtonCluster";
import { ConfirmMeridianBlockers, useMeridianCombat } from "./tabletop/MeridianCombat";
import { MeridianRail, LoopRail } from "./tabletop/MeridianRail";
import { overPlayArea } from "./tabletop/handDrop";
import { selectHandFan } from "./tabletop/selectHandFan";
import { createSceneSeatSelector } from "./tabletop/scene/selectSceneSeats";
import { outSeats } from "./tabletop/seatDeparture";
import { boardActivation } from "./tabletop/scene/boardInteraction";
import { meridianGroupMana } from "./tabletop/groupMana";
import { activationRows, type ActivationControls } from "./table/inspection/InlineActivation";
import type { SeatEmote, Figure } from "./tabletop/motion/seatAvatarMotion";

import { TableInspectionScope, useInspectionHoldShortcut, useInspectionOwner } from "./table/inspection/InspectionProvider";
import { inspectableCards, readerCards } from "./table/inspection/inspectableCards";
import type { InspectionScope } from "./table/inspection/inspectionState";
import { contextualCardChoiceShape } from "./table/inspection/choicePresentation";
import { useSessionInput, useChoiceTrap, useCompactBoards, useLoopHeader } from "./table/session/useSessionInput";

const TableComparison = lazy(() => import("./table/session/TableComparison"));
const TabletopHand = lazy(() => import("./tabletop/TabletopView"));
const MeridianFinale = lazy(() => import("./tabletop/MeridianFinale"));
const MeridianFrame = lazy(() => import("./tabletop/MeridianFrame"));

type AccountTableSettings = ReturnType<typeof useAccountTableSettings>;
const noStackTargets: string[] = [];
const noCombatPriorityRefs: ReadonlySet<string> = new Set();

export function GameSessionHost({ gameId, guest, accountTable, system, onGame, onExit, onRoom, renderer, onRendererChange }: {
  gameId: string; guest: Guest; system: SystemStatus | null; onExit: () => void;
  onGame?:(id:string,roomId?:string)=>void;
  accountTable: AccountTableSettings;
  renderer: TableRenderer;
  onRendererChange?: (renderer: TableRenderer) => void;
  onRoom: (room: Room, invite?: string) => void;
}) {
  const tabletop = renderer === "tabletop";
  const sessionInput = useSessionInput(tabletop);
  const [lifecycle, setLifecycle] = useState<GameLifecycle | null>(null);
  const [rawView, setView] = useState<ProjectedView | null>(null);
  const tutorialArt = Boolean(lifecycle?.practice?.lesson) || isStarterRoom(lifecycle?.room_id);
  const view = useMemo(() => tutorialArt && rawView ? tutorialView(rawView) : rawView, [rawView, tutorialArt]);
  const visibleCards = useMemo(() => view ? projectedChoiceCards(view) : new Map<string, JsonValue>(), [view]);
  const labels = useMemo(() => view ? projectedLabels(view) : new Map<string, string>(), [view]);
  const stylePreset = useDeckLook(guest.guest_id, gameId);
  const deckLook = view?.principal.startsWith("pilot:") ? stylePreset : undefined;
  const sizing = useViewerSizing(tabletop);
  const deviceOptions = useMeridianDeviceOptions(guest.guest_id, tabletop, deckLook);
  const tableWorld = worldFor(useBoardSeed(guest.guest_id, gameId), deviceOptions.environment);
  useTableArrival(tabletop, deviceOptions.scene, tableWorld);
  const arrivalAppearance = useArrivalAppearance(deckLook?.entry);
  const boardAttachments = useMemo(() => attachedBattlefieldCards(asRecord(view?.state.players)), [view?.state.players]);
  const relatedCards = useMemo(() => tabletop && view ? relatedCardIndex(view, boardAttachments) : undefined, [tabletop, view, boardAttachments]);
  const viewRef = useRef<ProjectedView | null>(null);
  const streamGeneration = useRef(0);
  const [acceptedStream, setAcceptedStream] = useState(0);
  const [figures, setFigures] = useState<Record<string, Figure>>({});
  const roomRoster = useCosmeticRoster(guest.guest_id, gameId);
  const showEmotes = useRef<((anchor: HTMLElement) => void) | null>(null);
  const [seatEmotes, setSeatEmotes] = useState<readonly SeatEmote[]>([]);
  const compareRequested = import.meta.env.DEV && new URLSearchParams(window.location.search).get("compare") === "1";
  const comparison = useMemo(() => compareRequested && view ? selectTableSnapshot(gameId, view, acceptedStream) : null,
    [compareRequested, view, gameId, acceptedStream]);
  const epoch = useMemo(() => view ? tableEpoch(gameId, view, acceptedStream) : null, [gameId, view, acceptedStream]);
  const ingestChain = useRef(Promise.resolve());
  const [connection, setConnection] = useState("CONNECTING");
  const [reconnectNonce, setReconnectNonce] = useState(0);
  const [reconnectAttempts, setReconnectAttempts] = useState(0);
  const [notice, setNotice] = useState("");
  const [actionChoices, setActionChoices] = useState<LegalAction[]>([]);
  const [abilityRef, setAbilityRef] = useState<string>();
  const pinnedIncarnation = useRef<JsonValue>(null);
  const choosingLoyaltyAbility = actionChoices.every((action) =>
    action.action === "activate" && typeof asRecord(action.cost_summary as JsonValue | undefined).loyalty === "number",
  );
  const [minimizedChoice, setMinimizedChoice] = useState<string | null>(null);
  const { updatePreferences: setTablePreferences, colors: tableColors, updateColors: setTableColors } = accountTable;
  const { preferences: normalPreferences, change: changeStops } = useGameStops(gameId, guest.guest_id, tabletop, accountTable.preferences);
  const compactBoards = useCompactBoards();
  // Keep the preview's React owner mounted when resizing across the menu breakpoint.
  const [previewCompact, setPreviewCompact] = useState<boolean | null>(null);
  const [compactOwnBoard, setCompactOwnBoard] = useState(true);
  const [followedSeat, setFollowedSeat] = useState("");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [handManuallyCollapsed, setHandManuallyCollapsed] = useState(false);
  const [blockDraft, setBlockDraft] = useState<{ decision: string; blocks: JsonValue | undefined }>();
  const [activityCollapsed, setActivityCollapsed] = useState(false);
  const [activityFullscreen, setActivityFullscreen] = useState(false);
  const { host: activityHost, open: openActivityWindow, close: closeActivityWindow } =
    useCompanionWindow("Null Priority game log", "width=860,height=720");
  const [detachedSeats, setDetachedSeats] = useState<string[]>([]);
  const [detachedStackFocus, setDetachedStackFocus] = useState("");
  const [detachedTraceStackId, setDetachedTraceStackId] = useState("");
  const [detachedInspectionRef, setDetachedInspectionRef] = useState("");
  const boardsWindow = useCompanionWindow("Null Priority opponent boards", "width=1200,height=850");
  const [inspectedCard, setInspectedCard] = useState<JsonValue | null>(null);
  const [choicePreview, setChoicePreview] = useState<{ decision: string; contextualOffer?: string; ref: string; anchor?: HTMLElement }>();
  const { pinned: keyboardPinnedCard, close: closeKeyboardPinnedCard } = usePinnedTableViewer(view, visibleCards, inspectedCard, !tabletop);
  const inspectables = useMemo(() => tabletop && view ? inspectableCards(view) : undefined, [tabletop, view]);
  const resolveInspection = useCallback((ref: string, scope: InspectionScope) => {
    if (scope === "public-companion") return inspectables?.companion.get(ref);
    if (scope === "private-choice") return inspectables?.choices.get(ref);
    return inspectables?.main.get(ref);
  }, [inspectables]);
  const inspection = useInspectionOwner(JSON.stringify([gameId, view?.principal, view?.timeline, acceptedStream, tabletop]), resolveInspection);
  const boardTokens = useRef(new Map<HTMLElement, symbol>());
  const [focusedStackId, setFocusedStackId] = useState("");
  const [traceStackId, setTraceStackId] = useState("");
  const [stackMinimized, setStackMinimized] = useState(false);
  const [railOpen, setRailOpen] = useState(false);
  const [cardContext, setCardContext] = useState<JsonValue | null>(null);
  const [publicStage, setPublicStage] = useState("");
  const [targetListDecision, setTargetListDecision] = useState("");
  const [zoneBrowser, setZoneBrowser] = useState<OpenTableZone | null>(null);
  useEffect(() => {
    if (zoneBrowser?.zone !== "known_hand") return;
    const current = asRecord(asRecord(view?.state.players)[zoneBrowser.seat]);
    if (!asList(current.known_hand).length) setZoneBrowser(null);
  }, [view, zoneBrowser]);
  const [pinnedCardRef, setPinnedCardRef] = useState<string | null>(null);
  const course=tabletop ? lifecycle?.practice?.lesson : undefined;
  const chapter=useChapter(boardTopic(course),gameId,view);
  const lesson = useLiveLesson(course==="duel"||course==="table"?course:undefined, view, gameId);
  // The lesson's priority and payment choices only apply to guided turns.
  const guidedTurn = lesson.enabled || chapter.active;
  const lessonFinished = guidedTurn && lesson.stage === "complete";
  const tablePreferences = guidedTurn ? {
    ...withoutPriorityStops(normalPreferences), autoMana: !lesson.manual && chapter.step?.cue!=="E1", autoPass: false,
  } : normalPreferences;
  const [dismissedLoopResult, setDismissedLoopResult] = useState<string | null>(null);
  const [showInspection, setShowInspection] = useState(false);
  const rewindTimeline = view?.timeline ?? lifecycle?.timeline_id ?? lifecycle?.rewind?.timeline_id ?? undefined;
  const { showRestoredBattlefields, dismissRestoredBattlefields } = useRestoredBattlefields(gameId, view);
  const logHistory = usePublicEventHistory(gameId, activityFullscreen || Boolean(tabletop && activityHost), rewindTimeline);
  const { refresh: refreshLogHistory } = logHistory;
  const {
    stopReason, setStopReason, controlling, codexPause, preparingRematch, leavingRoom,
    stopMatch, resumeMatch, playAgain, leaveGameRoom, returnToPractice,
  } = useMatchLifecycleActions({ gameId, lifecycle, setLifecycle, setNotice, onExit, onRoom });
  const [dragRelease, setDragRelease] = useState(0);
  const [bottomDockRef, shellStyle, turnHasHand] = useTableDockClearance(gameId, view);
  const choiceDialogRef = useRef<HTMLFormElement | null>(null);
  const actionPickerRef = useRef<HTMLElement | null>(null);
  const zoneDialogRef = useRef<HTMLElement | null>(null);
  const previewDialogRef = useRef<HTMLElement | null>(null);
  const activityDialogHost = useRef<HTMLElement | null>(null);
  const enterMeridian = useEnterMeridian(tabletop, onRendererChange);
  const stackToggleRef = useRef<HTMLButtonElement | null>(null);
  const rewindToggleRef = useRef<HTMLButtonElement | null>(null);
  const [rewindOpen, setRewindOpen] = useState(false);
  const draggedCardRef = useRef("");
  const dragOverOwnBattlefieldRef = useRef(false);
  const lastDroppedCardRef = useRef("");
  const cardDropHandlerRef = useRef<(cardRef: string) => void>(() => undefined);
  const loopObserver = useRef<((result: ObservedTableAction) => void) | null>(null);
  const manualMana = !tablePreferences.autoMana;
  const isSpectator = view?.principal === "spectator" || lifecycle?.spectator === true;
  const departedPilot = tabletop && view?.principal.startsWith("pilot:")
    && isEliminatedSeat(asRecord(view.state.players)[view.principal.slice(6)]);
  const { rewindSeat, rewindPaused, recoveringRewind } = useRewindRecovery(gameId, lifecycle, view?.principal, setLifecycle);
  useEffect(() => { if (!rewindSeat) setRewindOpen(false); }, [rewindSeat]);
  const liveTable = !isSpectator && !departedPilot && connection === "LIVE" && lifecycle?.status === "active";
  const sleeveSeat = tabletop && !isSpectator && view?.principal.startsWith("pilot:") ? view.principal.slice(6) : "";
  const { sleeve, notice: sleeveNotice } = useMatchSleeve(guest.guest_id, gameId, sleeveSeat, deckLook?.sleeve, lifecycle,
    Number(asRecord(asRecord(view?.state.players)[sleeveSeat]).turns_begun), connection === "LIVE");
  const cosmeticSeats = Object.keys(asRecord(view?.state.players)).sort().join("");
  const codexSeats = (lifecycle?.codex_seats?.length ? lifecycle.codex_seats.map(row => row.seat) : roomRoster).join("");
  const personalFigure = sleeveSeat && !figures[sleeveSeat] ? deckLook?.figure : undefined;
  const { figures: tableFigures, sleeves: botSleeves } = useMemo(() => codexCosmetics(gameId,
    [...cosmeticSeats], [...codexSeats], figures, sleeve?.style, personalFigure),
    [gameId, cosmeticSeats, codexSeats, figures, sleeve, personalFigure]);
  const selectSceneSeats = useMemo(createSceneSeatSelector, [view, tabletop, isSpectator, departedPilot]);
  const previousOffers = useRef<string[]>([]);
  const zoneOffers = useMemo(() => view && liveTable ? handZoneOffers(view) : new Map<string, HandZoneOffer>(),
    [view, liveTable]);
  useLayoutEffect(() => {
    const newcomers = new Set(zoneOffers.keys());
    previousOffers.current = [...previousOffers.current.filter(ref => newcomers.delete(ref)), ...newcomers];
  }, [zoneOffers]);
  useInspectionHoldShortcut(inspection.channel, tabletop && deviceOptions.globalShortcuts, deviceOptions.hoverPreview.toggleAlt);
  const detectedLoopSeat = view?.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : lifecycle?.seat ?? "";
  const detectedLoop = useDetectedLoop(gameId, liveTable, lifecycle?.loop_version, tabletop ? view : null);
  const detectedLoopHold = liveTable && Boolean(lifecycle?.loop_holds?.includes(detectedLoopSeat));
  const loopPending = liveTable && (lifecycle?.loop_pending === true || detectedLoop.blocking);
  const loopPlayback = useLoopPlayback(lifecycle?.loop_result, tabletop, deviceOptions.motion,
    detectedLoop.loop, JSON.stringify([gameId, view?.principal, view?.timeline, acceptedStream]), lifecycle?.status === "complete");
  // The result sound follows the visible verdict, including the last hit
  // in a replayed shortcut. Never replay it by re-opening a completed table.
  const resultAudio = useRef<string | null>(null);
  useEffect(() => {
    if (!sleeveSeat || connection !== "LIVE") { resultAudio.current = null; return; }
    if (lifecycle?.status === "active") resultAudio.current = gameId;
    if (lifecycle?.status !== "complete" || resultAudio.current !== gameId || loopPlayback) return;
    resultAudio.current = null;
    if (!lifecycle.draw && lifecycle.winner) interfaceSound(lifecycle.winner === sleeveSeat ? "victory" : "defeat");
  }, [gameId, sleeveSeat, connection, lifecycle?.status, lifecycle?.winner, lifecycle?.draw, loopPlayback]);
  const topbar = useLoopHeader(tabletop && Boolean(view), Boolean(loopPlayback));
  const liveDecision = liveTable && !loopPending && !loopPlayback && !lessonFinished && !lesson.instructionGate;
  const loopResult = liveTable && !loopPending && lifecycle?.loop_result?.id !== dismissedLoopResult
    ? lifecycle?.loop_result : null;
  const {
    draft, openDraft, closeDraft, stageChoices, submitDraft, act, retry, lastMove,
    pendingRetry, submitting, awaitingProjection, decisionAnswered, parkedAction, parkDraft, resumeDraft,
    canResumeDraft, parkedOfferUnavailable, dismissParkedDraft,
  } = useDecisionInteraction({ view, gameId, timeline: rewindTimeline, enabled: liveDecision,
    chapter: chapter.active ? chapter : undefined, onNotice: setNotice, actionObserver: loopObserver, preserveEquivalentDraft: tabletop, chooseAbilityPayer: tabletop, castSources: inspectables?.main });
  useChapterPass(chapter,view,liveDecision && !submitting && !awaitingProjection && !pendingRetry && !draft && !parkedAction,act);
  const fixedDamage = useFixedDamage(view, liveDecision && !submitting && !decisionAnswered &&
    !pendingRetry && !draft && !parkedAction && lifecycle?.rewind?.status !== "applying", act);
  useGuidedPass(view, act, lesson.automaticPass && liveDecision &&
    !submitting && !awaitingProjection && !pendingRetry && !draft && !parkedAction);
  const { stagedChoiceRef, focusCurrentChoice, focusOpenedChoice, restoreChoiceLauncher } =
    useStagedChoiceFocus(viewRef, activityDialogHost, Boolean(parkedAction), tabletop);
  const selectedAction = draft?.action ?? null;
  const spellTravel = useSpellTravel(gameId, view, tabletop && deviceOptions.motion && liveDecision && !pendingRetry,
    selectedAction?.id, submitting, lastMove);
  const abilityOnField = Boolean(abilityRef && view && Object.values(asRecord(view.state.players))
    .some(player => asList(asRecord(player).bf).some(card => asRecord(card).id === abilityRef
      && (asRecord(card).incarnation ?? null) === pinnedIncarnation.current)));
  const holdForAbility = abilityOnField && view?.decision?.legal_actions.some(action =>
    action.action === "activate" && (action.source ?? action.card) === abilityRef && (!action.mana_ability || manualMana || requiresManaPaymentChoice(action)));
  useLayoutEffect(() => {
    if (abilityRef && (!abilityOnField || !tabletop)) setAbilityRef(undefined);
    if (!abilityRef) return;
    function unpin(event: KeyboardEvent) {
      if (event.key === "Escape" && !event.defaultPrevented) setAbilityRef(undefined);
    }
    window.addEventListener("keydown", unpin);
    return () => window.removeEventListener("keydown", unpin);
  }, [abilityRef, abilityOnField, liveDecision, tabletop, rewindTimeline]);
  const responseScope = JSON.stringify([gameId, view?.principal, rewindTimeline, acceptedStream]);
  const responseQueue = useQueuedResponse(view, responseScope, tabletop && liveDecision && !guidedTurn &&
    lifecycle?.rewind?.status !== "applying" && !detectedLoopHold);
  function queueActivation(card: JsonValue, abilityRef: string, label: string) {
    if (!responseQueue.propose(card, abilityRef, label)) setNotice("That ability cannot be queued right now.");
  }
  const busyDeciding = submitting || Boolean(pendingRetry || selectedAction || parkedAction || actionChoices.length || holdForAbility);
  const { loop, priorityAutomation } = useTablePriorityLoop({
    gameId, view, active: !isSpectator && !departedPilot && lifecycle?.status === "active", online: connection === "LIVE",
    prioritySession: tabletop ? { stream: acceptedStream, ready: accountTable.ready } : undefined,
    preferences: accountTable.ready ? tablePreferences : { ...tablePreferences, autoPass: false },
    responseQueued: responseQueue.queued,
    busy: chapter.active || busyDeciding || responseQueue.hold || lessonFinished || !accountTable.ready || loopPending || Boolean(loopPlayback),
    shortcutHold: detectedLoopHold, observer: loopObserver, act, lastMove,
  });
  useEffect(() => {
    if (!rewindTimeline) return;
    priorityAutomation.resetYield();
    loop.stop();
    setActionChoices([]);
    setChoicePreview(undefined);
    setInspectedCard(null);
    setBlockDraft(undefined);
  }, [rewindTimeline]);
  const canStageCombat = liveDecision && !busyDeciding && !priorityAutomation.openingHoldsPending && loop.loop.kind !== "running";
  const battlefieldAttacks = useBattlefieldAttacks(isSpectator ? null : view, canStageCombat, act);
  const meridianCombat = useMeridianCombat(tabletop && !isSpectator ? view : null, battlefieldAttacks, canStageCombat, act);
  const choiceMinimized = Boolean(selectedAction && minimizedChoice === view?.decision?.id);
  const minimizeInsteadOfCancel = canMinimizeChoice(view?.decision);
  const currentChoiceDetail = lesson.opening ? "The opening hand is fixed for this lesson. Mulligans are available in normal matches."
    : view?.decision ? decisionDetail(view.decision) : "";
  const choiceValues = draft?.values ?? {};
  const stack = asList(view?.state.stack);
  const hasStack = stack.length > 0;
  const stackPositions = new Map(stack.map((item, index) => [String(asRecord(item).id), index + 1]));
  const publicSteps = view ? publicObjectSteps(selectedAction, view, choiceValues) : [];
  const currentStep = publicSteps.find((step) => step.id === publicStage) ?? publicSteps[0];
  const showPublicDraft = Boolean(currentStep) || usesModeTargetDraft(selectedAction, choiceValues);
  const showStagedForm = Boolean(selectedAction && !choiceMinimized && !showPublicDraft
    && (selectedAction.form || selectedAction.action === "cast" || (tabletop && selectedAction.action === "activate") || needsActivationConfirmation(selectedAction)));
  const concessionDraft = showStagedForm && selectedAction?.action === "concede";
  const confirmConcession = concessionDraft && (!tabletop || liveDecision);
  useEffect(() => {
    if (tabletop && concessionDraft && !liveDecision) closeDraft();
  }, [tabletop, concessionDraft, liveDecision, closeDraft]);
  const stackTargetStep = currentStep?.refs.some((ref) => stackPositions.has(ref)) ? currentStep.id : null;
  const compatibilityErrors = choiceCompatibilityErrors(selectedAction?.form, choiceValues);
  const commitBlocked = compatibilityErrors.length > 0;
  const choiceErrors = commitBlocked ? compatibilityErrors : draft?.errors ?? [];
  useEffect(() => tabletop ? undefined : watchBoardDrag({
    draggedCardRef, dragOverOwnBattlefieldRef, cardDropHandlerRef, setDragRelease,
  }), [tabletop]);

  useEffect(() => startTableStream({
    gameId, viewRef, ingestChain, streamGeneration, setConnection, setAcceptedStream, setNotice,
    setView, setLifecycle, setReconnectAttempts, refreshLogHistory,
    onAccessLost: () => { setActivityFullscreen(false); closeActivityWindow(); },
    onPrincipalChange: () => {
      setInspectedCard(null);
      setPinnedCardRef(null);
      setZoneBrowser(null);
      setCardContext(null);
      setChoicePreview(undefined);
      setActionChoices([]);
      setAbilityRef(undefined);
      setActivityFullscreen(false);
      closeActivityWindow();
    },
  }), [gameId, reconnectNonce, refreshLogHistory, closeActivityWindow]);
  useEffect(() => { if (!tabletop) closeActivityWindow(); }, [tabletop, closeActivityWindow]);

  useEffect(() => {
    setActionChoices([]);
    setCardContext(null);
  }, [view?.decision?.id]);
  useEffect(() => setFocusedStackId(""), [view?.viewRevision]);
  useEffect(() => {
    if (!hasStack || stackTargetStep) setStackMinimized(false);
  }, [hasStack, selectedAction?.id, stackTargetStep]);

  useChoiceTrap({ activityFullscreen, confirmConcession, actionChoices, zoneBrowser, pinnedCardRef,
    choiceDialogRef, actionPickerRef, zoneDialogRef, previewDialogRef, setPinnedCardRef, setZoneBrowser,
    dismissChoice, setActionChoices, decisionId: view?.decision?.id });

  function chooseAction(action: LegalAction, opener?: HTMLElement, reviewAbility = false) {
    if (lesson.inspect && action.action === "keep") return;
    if (responseQueue.status?.offers.some(offer => offer.id === action.id) ||
        (action.action === "pass" && responseQueue.hold)) responseQueue.clear();
    setAbilityRef(undefined);
    setActionChoices([]);
    setMinimizedChoice(null);
    setCardContext(null);
    setPublicStage("");
    setTargetListDecision("");
    if (action.action === "pass" || isRoutineCast(action) || (!action.form && !reviewAbility && !needsActivationConfirmation(action))) {
      const choices = action.action === "cast" && action.form
        ? executableChoices(action.form, initialChoices(action.form)) : {};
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

  function dismissChoice() {
    if (selectedAction && minimizeInsteadOfCancel && view?.decision) {
      setMinimizedChoice(view.decision.id);
      return;
    }
    closeDraft();
    restoreChoiceLauncher(selectedAction?.id, view);
  }

  function pinAbilityCard(card: JsonValue) {
    const row = asRecord(card);
    if (typeof row.id !== "string") return;
    inspection.channel.clearPin();
    pinnedIncarnation.current = row.incarnation ?? null;
    setInspectedCard(card);
    setAbilityRef(row.id);
  }

  function chooseCardAction(actions: LegalAction[], card?: JsonValue, opener?: HTMLElement) {
    if (card) setInspectedCard(card);
    if (tabletop && card && actions.length && actions.every(action => action.action === "activate")) {
      if (actions.length > 1 || !actions[0].mana_ability || requiresManaPaymentChoice(actions[0])) {
        if (view && Object.values(asRecord(view.state.players)).some(player =>
          asList(asRecord(player).bf).some(item => asRecord(item).id === asRecord(card).id))) pinAbilityCard(card);
        else setActionChoices(actions);
        return;
      }
      chooseAction(actions[0], opener, (!actions[0].mana_ability || requiresManaPaymentChoice(actions[0])) && actions[0].from !== "hand");
      return;
    }
    if (actions.length === 1) {
      chooseAction(actions[0], opener);
    } else if (actions.length > 1) {
      setActionChoices(actions);
    }
  }

  function selectCardActions(actions: LegalAction[], card: JsonValue) {
    const [action] = actions;
    if (actions.length === 1 && action?.action === "play_land" && !action.form) {
      chooseAction(action);
      return;
    }
    setInspectedCard(card);
    setCardContext(card);
    setActionChoices([]);
  }

  function selectPermanentActions(actions: LegalAction[], card: JsonValue) {
    if (actions.length > 0 && actions.every((action) => action.action === "activate")) {
      const current = document.activeElement;
      const ref = asRecord(card).id;
      const opener = typeof ref === "string" && current instanceof HTMLElement && current.dataset.cardRef === ref
        ? current : undefined;
      chooseCardAction(actions, card, opener);
    } else {
      selectCardActions(actions, card);
    }
  }

  const handleCardDrop = createCardDropHandler({
    blocked: Boolean(battlefieldAttacks), lastDroppedCardRef, draggedCardRef,
    state: () => viewRef.current?.state, actions: ref => actionsForCard(ref),
    choose: chooseCardAction, notify: setNotice,
  });
  cardDropHandlerRef.current = handleCardDrop;
  const { priorityPreferences, updatePriorityStops, setTablePreference, togglePriorityStop, manualHandWidth,
    resizeHandWidth, toggleHandWidthFit, resetTablePreferences } = useSessionSettings(guest.guest_id,
      tablePreferences, setTablePreferences, priorityAutomation, setHandManuallyCollapsed, tabletop ? changeStops : undefined);

  function submitChoice(event: FormEvent) {
    event.preventDefault();
    submitDraft();
  }

  function startManualPayment() {
    if (!parkDraft()) return;
    setTablePreference("autoMana", false);
    setNotice("Add mana from your sources, then resume your cast.");
  }

  // Wait for the public projection if the lifecycle update changes the role first.
  if (tabletop && view && (departedPilot || (isSpectator && view.principal !== "spectator")) && connection !== "STOPPED") {
    return <main className="loading-screen" style={{position:"relative",isolation:"isolate",overflow:"hidden"}}>
      {deviceOptions.scene && <TerrainBridge world={tableWorld} />}
      <p role="status">Synchronizing the public table…</p>
      <button type="button" onClick={onExit}>Return to lobby</button>
    </main>;
  }
  if (!view || departedPilot || (isSpectator && view.principal !== "spectator")) return <TableLoading connection={connection}
    notice={departedPilot ? "Synchronizing the public table…" : notice} onExit={onExit} />;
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
  const isTerminal = lifecycle?.status === "complete" || lifecycle?.status === "aborted";
  const statusLabel = loopPlayback ? "Loop playback" : lifecycle?.status === "complete" ? "Complete" : lifecycle?.status === "paused" ? "Paused"
    : lifecycle?.status === "aborted" ? "Abandoned" : lifecycle?.status === "active" ? "In progress" : "Loading";
  const turn = asRecord(state.turn);
  const combat = asRecord(state.combat);
  const players = asRecord(state.players);
  const ownSeat = isSpectator ? "" : view.principal.split(":").at(-1) ?? "?";
  const ownPlayer = asRecord(players[ownSeat]);
  const hand = asList(ownPlayer.hand);
  const ownsMeridianChoice = !isSpectator && view.decision?.cap && view.principal === "pilot:" + view.decision.actor
    && lifecycle?.rewind?.status !== "applying";
  const contextualAction = fixedDamage ? undefined : contextualDecisionAction(view);
  const meridianContextual = tabletop && ownsMeridianChoice ? contextualAction : undefined;
  const contextualScope = [gameId, view.principal, view.timeline, view.decision?.id, view.decision?.kind, view.decision?.ctx.operation];
  const contextualOffer = meridianContextual ? JSON.stringify([...contextualScope, meridianContextual]) : undefined;
  const contextualSurface = meridianContextual
    ? JSON.stringify([...contextualScope, contextualCardChoiceShape(meridianContextual, view.decision)]) : undefined;
  const choiceRef = (!tabletop || ownsMeridianChoice && choicePreview?.contextualOffer === contextualOffer)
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
  const abilityOrigin = tabletop && tracedStackItem.kind === "activated_ability"
    ? asRecord(asRecord(tracedStackItem.trace).source).ref : undefined;
  const stackTargets = tracedStackItem.targets
    ? asList(tracedStackItem.targets).map(String) : noStackTargets;
  const labelFor = (ref: string) => {
    const name = labels.get(ref) ?? "Unavailable object";
    const position = stackPositions.get(ref);
    return position && stack.length > 1 ? `${name} · Stack #${position}` : name;
  };
  const describeEvent = (event: PublicGameEvent) => publicEventSummary(event, (ref) => labels.get(ref));
  const latestPublicEvent = logHistory.events[0] ?? projectedPublicEvents(currentView).at(-1);
  const logStartLabel = lifecycle?.spectator_delay_seconds ? "Oldest released event" : "Beginning of game";
  const { legalActions, cardActions, manaActions, manaUndoActions, displayActions, concedeAction, optionalActivations } =
    groupTableActions(isSpectator ? [] : view.decision?.legal_actions ?? [], labels, zoneOffers,
      handManuallyCollapsed, manualMana);
  const showContextual = liveDecision && actionChoices.length === 0
    && !((selectedAction && showPublicDraft) || meridianCombat?.confirm || battlefieldAttacks || (showStagedForm && !confirmConcession));
  const separateLibraryLook = contextualAction?.form && libraryLookOperation(view.decision?.ctx.operation, contextualAction.form);
  const exileCastChoice = view.decision?.kind === "selection.exile_cast" && displayActions.length === 2
    && displayActions.some(({ id }) => id === "cast") && displayActions.some(({ id }) => id === "decline");
  const reviewCurrentChoice = Boolean(selectedAction || parkedAction || battlefieldAttacks || contextualAction || exileCastChoice);
  const abilityCard = abilityRef && abilityOnField && !reviewCurrentChoice && !actionChoices.length
    ? visibleCards.get(abilityRef) : undefined;
  const selectedAbilityRef = selectedAction?.action === "activate" ? String(selectedAction.source ?? "") : abilityRef;
  const { inspectionTarget: liveInspection, pinnedCard } = readerCards({
    inspection, tabletop, visibleCards, stack, pinnedRef: pinnedCardRef, inspected: inspectedCard, choice: choiceCard,
    abilityRef: abilityCard || selectedAction?.action === "activate" ? selectedAbilityRef : undefined,
    fallback: hand[0] ?? inspectables?.resolved,
  });
  // A temporary teaching focus leaves the user's real pin and hover state intact.
  const guidedReader = lesson.stage==="haste" && lesson.readingGoreclaw && !lesson.heard.has("D2")
    ? asList(ownPlayer.bf).find(card=>cardName(card).startsWith("Goreclaw")) : undefined;
  const inspectionTarget = guidedReader ?? abilityCard ?? liveInspection;
  const inspectionSeat = pinnedCard ? projectedCardSeat(view, pinnedCard) : undefined;
  const compactInspector = inspectionTarget && <button type="button" className="mobile-inspector-trigger link-button"
    aria-label={`View ${cardName(inspectionTarget)}`} onClick={() => pinInspector(inspectionTarget)}>Inspect</button>;
  const actionDisabled = submitting || Boolean(pendingRetry) || priorityAutomation.openingHoldsPending || loop.loop.kind === "running"
    || !liveDecision;
  const faceChoices=tabletop && ownsMeridianChoice && actionChoices.length===2 ?
    castFaceChoices(actionChoices,visibleCards.get(String(actionChoices[0]?.card??"")),view) : undefined;
  const confirmAbility = tabletop && showStagedForm && selectedAction?.action === "activate" && !selectedAction.form;
  const compactPayment = Boolean(tabletop && showStagedForm && selectedAction
    && !minimizeInsteadOfCancel && (isCompactPayment(selectedAction, choiceValues) || (!manualMana && isFacePayment(selectedAction))));
  const showCardActions = tabletop && !actionDisabled && !reviewCurrentChoice && !actionChoices.length;
  const draftSource = showPublicDraft && selectedAction ? String(selectedAction.card ?? selectedAction.source ?? "") : "";
  const draftTargets = publicSteps.flatMap((step) => step.group ? step.selected : []);
  const payers = publicSteps.flatMap(step => step.field === "cost_cards" ? step.selected : []);
  const showTargetList = Boolean(tabletop && showPublicDraft && view.decision?.id === targetListDecision);
  const setTargetList = (open: boolean) => setTargetListDecision(open ? view.decision?.id ?? "" : "");
  const targetLimitReached = currentStep?.maximum === 0 || (currentStep?.group
    && (currentStep.maximumFromX || currentStep.minimum === 0) && currentStep.maximum > 1
    && currentStep.selected.length >= currentStep.maximum);
  const publicSelection: TableObjectSelection | null = !isSpectator && currentStep ? {
    refs: targetLimitReached ? currentStep.selected : currentStep.refs,
    selected: currentStep.selected,
    select(ref) {
      if (actionDisabled) return;
      const next = stageAbilityStep(currentStep, ref, publicSteps, choiceValues, Boolean(tabletop && selectedAction?.action === "activate"));
      stageChoices(next.values);
      if (next.stage) setPublicStage(next.stage);
    },
  } : null;
  const actionsForCard = (ref: string) => zoneOffers.get(ref)?.actions ?? cardActions.filter((action) =>
    String(action.card ?? action.source ?? "") === ref
    && (action.mana_ability !== true || manualMana || requiresManaPaymentChoice(action)),
  );
  const abilityControls: ActivationControls | undefined = abilityCard && abilityRef && !guidedReader && !isSpectator
    && !asRecord(abilityCard).fd && (asList(asRecord(abilityCard).activation_rows).length
      || legalActions.some(action => action.action === "activate" && action.source === abilityRef))
    ? {
      rows: activationRows(abilityCard, showCardActions && ownsMeridianChoice ? legalActions : []),
      choose(offer, button) {
        if (!showCardActions || viewRef.current !== rawView || !ownsMeridianChoice
          || !viewRef.current?.decision?.legal_actions.some(action => action.id === offer.id)) return;
        const price = asRecord(offer.cost_summary as JsonValue);
        const simple = offer.mana_ability && !offer.form && price.tap === 1 && Object.keys(price).length === 1;
        chooseAction(offer, button, !simple);
      },
      queue: !ownsMeridianChoice && showCardActions ? (ref, label) => {
        if (viewRef.current === rawView) queueActivation(abilityCard, ref, label);
      } : undefined,
    } : undefined;
  const fan = tabletop ? selectHandFan(hand, zoneOffers, previousOffers.current, ownSeat, actionsForCard, view.definitions) : null;
  function freshFanEntry(ref: string, at: TableEpoch) {
    const latest = viewRef.current;
    return latest && tabletop && sameTableEpoch(at, tableEpoch(gameId, latest, streamGeneration.current))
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
    if (!entry.offered && !showPublicDraft && !publicSelection && !selectedAction && !parkedAction &&
        !actionsForCard(ref).some(a => a.action === "cast") &&
        (!ownsMeridianChoice || view?.decision?.kind === "priority") &&
        responseQueue.propose(entry.card)) return;
    if (publicSelection?.refs.includes(ref)) publicSelection.select(ref);
    else if (!showPublicDraft) chooseCardAction(actionsForCard(ref), entry.card,
      document.querySelector<HTMLElement>(`[data-fan-entry="${CSS.escape(ref)}"], [data-zone-offer][data-card-ref="${CSS.escape(ref)}"]`) ?? undefined);
  }
  function dropFan(ref: string, at: TableEpoch, x: number, y: number) {
    if (!showCardActions || battlefieldAttacks || showPublicDraft || !freshFanEntry(ref, at)?.dropHint
      || !overPlayArea(document, x, y)) return false;
    handleCardDrop(ref);
    return true;
  }
  const dropEnabled = !battlefieldAttacks && !showPublicDraft && !isSpectator && [...hand, ...asList(ownPlayer.cmd), ...Array.from(zoneOffers.values(), (offer) => offer.card)].some((card) =>
    actionsForCard(String(asRecord(card).id ?? "")).some(isCardDropAction),
  );
  const activeSeat = String(turn.active ?? "");
  const prioritySeat = String(turn.priority ?? "");
  const actionWindow = { activeSeat, ownSeat, phase: String(turn.phase ?? ""), stackDepth: stack.length };
  const selectedCardRef = draftSource || selectedAbilityRef || String(asRecord(cardContext ?? undefined).id ?? "");
  const contextualActions = selectedCardRef ? actionsForCard(selectedCardRef) : [];
  const actionExplanations = asRecord(state.action_explanations);
  const selectedExplanation = asRecord(actionExplanations[selectedCardRef]);
  const handCollapsed = handManuallyCollapsed || (
    tablePreferences.handAutoCollapse && hand.length === 0 && zoneOffers.size === 0
  );
  const { orderedPlayers, boardPlayer, activeBoards, spectatorSeat, opponents, ownEliminated,
    opponentView, showOwnOnly, showOpponentsOnly, detached, mainOpponents, showOpponentControls,
    opponentStyle, singleOpponent, isBoardHidden } = sessionBoards({
      players, ownSeat, activeSeat, isSpectator, loopPlayback, showRestoredBattlefields, followedSeat,
      tablePreferences, compactBoards, compactOwnBoard, hasCompanion: !!boardsWindow.host, detachedSeats,
    });
  const tableSizeControl = <CardSizeSlider label="Table card size" value={tablePreferences.cardScale}
    onChange={(next) => setTablePreference("cardScale", next)} />;
  function selectOpponent(next: OpponentView) {
    dismissRestoredBattlefields();
    setTablePreference("opponentView", next);
    setCompactOwnBoard(false);
  }
  function opponentTargets(seat: string, player: JsonValue) {
    if (!publicSelection) return 0;
    const board = asRecord(player);
    const refs = [seat, ...["bf", "cmd", "gy", "ex", "known_top"].flatMap((zone) =>
      asList(board[zone]).map((card) => String(asRecord(card).id ?? "")))];
    return refs.filter((ref) => publicSelection.refs.includes(ref)).length;
  }
  const { seats: arrowSeats, battlefield: combatObjects } = arrowEndpoints(orderedPlayers, stack);
  const stagedBlocks = !isSpectator && view.decision?.kind === "combat.blockers" && blockDraft?.decision === view.decision.id
    ? blockDraft.blocks : undefined;
  const showingAssignment = !tabletop || view.decision?.kind === "combat.damage" ||
    (turn.step !== "combat_damage" && turn.step !== "end_combat");
  const combatArrows = !showingAssignment ? [] : combatLinks(combat, battlefieldAttacks?.staged, meridianCombat?.blocks ?? stagedBlocks, tabletop)
    .filter(({ from, to }) => combatObjects.has(from) && (combatObjects.has(to) || tableSeat(to)));
  const links = tabletop && detached.size && !isSpectator
    ? companionLinks(detached, arrowSeats, combatArrows, draftSource ? ownSeat || "" : "", draftTargets) : [];
  const attackAim: import("./combatPresentation").CombatAim | undefined = meridianCombat?.aim ?? (battlefieldAttacks?.enabled && battlefieldAttacks.source ? {
    source: battlefieldAttacks.source, sources: battlefieldAttacks.pending,
    destinations: battlefieldAttacks.targets.filter(battlefieldAttacks.canChooseTarget),
  } : undefined);
  const combatPriorityRefs = combatArrows.length || attackAim
    ? new Set([...combatArrows.flatMap(({ from, to }) => [from, to]), ...(attackAim ? attackAim.sources ?? [attackAim.source] : [])])
    : noCombatPriorityRefs;
  const zones = targetZones(view);
  const detachedTraceItem = stack.find((item) => asRecord(item).id === detachedTraceStackId);
  const detachedStack = asRecord(detachedTraceItem
    ?? stack.find((item) => asRecord(item).id === detachedStackFocus) ?? stack[0]);
  const detachedTraceOrigin = asRecord(asRecord(asRecord(detachedTraceItem).trace).source).ref;
  const detachedTargets = asList(detachedStack.targets).map(String);
  const detachedCards = opponents.filter(([seat]) => detached.has(seat)).flatMap(([, player]) => {
    const projected = asRecord(player);
    return [...asList(projected.bf), ...asList(projected.cmd)];
  });
  const detachedInspection = tabletop
    ? inspection.companionCard ?? inspectables?.companion.get(detachedInspectionRef)?.card ?? null
    : [...detachedCards, ...stack].find((card) => asRecord(card).id === detachedInspectionRef) ?? null;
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

  function renderStack(fullScreen: boolean) {
    return <StackPanel key="stack" stack={stack} view={currentView} labelFor={labelFor}
        rowLabel={id => labels.get(id) ?? "Unavailable object"} compact={tabletop && !fullScreen}
        positions={stackPositions} targets={draftSource ? [] : stackTargets}
        traceRef={traceStackId} onTraceItem={setTraceStackId}
        onFocusItem={setFocusedStackId} onMinimize={fullScreen ? undefined : () => {
          toggleStackRail();
          stackToggleRef.current?.focus();
        }}
        onInspect={setInspectedCard} selection={publicSelection}
        onOpenInspector={(card) => {
          if (fullScreen) setActivityFullscreen(false);
          pinInspector(card);
        }} />;
  }

  function railPanel(panel: RightRailPanel) {
    if (panel === "stack") return activityFullscreen ? null : renderStack(false);
    if (panel === "activity") {
      const recent = projectedActivityEvents(currentView);
      const events = activityFullscreen ? logHistory.events : recent;
      const recentActivity = <RecentActivity key={panel} events={events} impactFacts={tabletop ? currentView.events : undefined} history={activityFullscreen ? { ...logHistory, startLabel: logStartLabel } : undefined}
        cards={visibleCards} describeEvent={describeEvent} seatTurns={players} latestTurn={Number(turn.seq)}
        onInspect={(card, wasPublic) => setInspectedCard(wasPublic ? { ...asRecord(card), activity: true } : card)}
        collapsed={activityCollapsed} onToggle={() => setActivityCollapsed((value) => !value)}
        showPanel={tablePreferences.activityVisible} fullScreen={activityFullscreen}
        onFullScreenChange={setActivityFullscreen} dialogHost={activityDialogHost.current}
        choiceInterrupt={showContextual && contextualSurface ? { key: contextualSurface, focus: focusCurrentChoice } : undefined}
        onDetach={tabletop ? () => {
          const opened = openActivityWindow();
          if (opened) setActivityFullscreen(false);
          return opened;
        } : undefined}
        stack={activityFullscreen && hasStack ? renderStack(true) : undefined} />;
      if (!tabletop || !activityHost) return recentActivity;
      const seatTurns = Object.fromEntries(Object.entries(players).map(([seat, player]) => [
        seat, { turns_begun: asRecord(player).turns_begun ?? 0 },
      ]));
      return <>{recentActivity}<RecentActivity key="detached-activity" events={logHistory.events}
        history={{ ...logHistory, startLabel: logStartLabel }} describeEvent={recordedPublicEventSummary}
        seatTurns={seatTurns} latestTurn={Number(turn.seq)} detachedHost={activityHost}
        showPanel={false} fullScreen onFullScreenChange={closeActivityWindow} /></>;
    }
    return <TableCardViewer activations={abilityControls} sizing={sizing} key={panel} value={inspectionTarget} view={currentView} collapsed={!guidedReader && tablePreferences.inspectorCollapsed && !choiceCard}
      meridian={tabletop} locked={!!guidedReader || inspection.locked}
      relations={relatedCards} relatedFocus={inspection.card ?? choiceCard ?? (inspectionTarget === inspection.readingCard ? inspection.readingCard : undefined)}
      onToggle={() => setTablePreference("inspectorCollapsed", !tablePreferences.inspectorCollapsed)}
      onExpand={() => pinInspector(inspectionTarget)} onExpandRelated={pinInspector}
      onPin={tabletop && inspectionTarget ? anchor => {
        if (abilityCard) { setAbilityRef(undefined); return; }
        const ref = asRecord(inspectionTarget).id;
        if (typeof ref === "string") inspection.channel.togglePin(ref, anchor);
      } : undefined} pinned={Boolean(abilityCard || inspection.pinned)} />;
  }
  function selectPaletteOffer(actionId: string) {
    const latest = viewRef.current;
    const currentAction = latest?.decision?.legal_actions.find(({ id }) => id === actionId);
    if (actionDisabled || isSpectator || reviewCurrentChoice || latest !== currentView || !currentAction) {
      setNotice("That action expired. Review the current table and try again.");
      return;
    }
    if (chooseAction(currentAction) && currentAction.action !== "concede") focusCurrentChoice();
  }

  const tableCommands = () => collectTableCommands({
    choiceDetail: !isSpectator && reviewCurrentChoice && view?.decision
      ? selectedAction ? actionTitle(selectedAction) : decisionHeading(view.decision) : undefined,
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
  const dockSuspended = tabletop ? Boolean(paletteOpen || activityFullscreen || zoneBrowser || pinnedCardRef || confirmConcession || (rewindSeat && rewindOpen))
    : paletteOpen || paletteBlocked;
  const priorityTools = !guidedTurn && !isSpectator && lifecycle?.status === "active" && <PriorityControls priority={priorityAutomation} personalTurn={turnPresentation.personalTurn}
        preferences={priorityPreferences} activations={optionalActivations} onToggleStop={togglePriorityStop}
        onClearStops={() => {
          priorityAutomation.seekStop();
          if (priorityAutomation.sync.negotiated) {
            priorityAutomation.updateMatchStops(() => ({ priorityStops: [], seatPriorityStops: {} }));
            changeStops(withoutPriorityActivityStops);
          } else (tabletop ? changeStops : setTablePreferences)(current => withoutPriorityStops(current, tabletop));
        }}
        accountDefaults={priorityAutomation.sync.negotiated ? {
          save: () => setTablePreferences(current => ({ ...current, ...stopPreset(priorityPreferences) })),
          load: () => {
            changeStops(() => accountTable.preferences);
            updatePriorityStops(() => accountTable.preferences);
          },
          retry: accountTable.retry, saving: accountTable.saving, problem: accountTable.problem,
        } : undefined}
        onChange={setTablePreference} loopControls={tabletop ? undefined : <LoopControls controller={loop} />}
        opponentSeats={opponents.map(([seat]) => seat)} compact={tabletop} />;
  const floatingMana = !loopPlayback && !isSpectator && Object.values(asRecord(ownPlayer.mana)).some(amount => Number(amount) > 0);
  const detachBoards = <OpponentBoardsControl seats={opponents.map(([seat]) => seat)} selected={detachedSeats}
    onChange={(seat, checked) => setDetachedSeats(seats => checked ? [...seats, seat] : seats.filter(id => id !== seat))}
    onOpen={() => {
      const blockedNotice = "Allow pop-ups to open the opponent boards.";
      if (!boardsWindow.open()) {
        setNotice(blockedNotice);
        return false;
      }
      dismissRestoredBattlefields();
      setNotice(current => current === blockedNotice ? "" : current);
      return true;
    }} />;
  const foldTools = tabletop && (previewCompact ?? compactBoards) && !isTerminal;
  // The guide points to the mana switch. Keep this one control beside
  // the phase bar while it is needed, even when the other tools collapse.
  const teachingMana = foldTools && guidedTurn && lesson.stage === "tap";
  const automationSwitches = !isSpectator && (tabletop ? <MeridianAutomation autoMana={tablePreferences.autoMana} holdPriority={!priorityAutomation.autoPass}
            onManaToggle={guidedTurn ? lesson.toggle : () => setTablePreference("autoMana", manualMana)}
            guided={guidedTurn} manaLocked={guidedTurn && lesson.stage !== "tap"} onPriorityToggle={() => setTablePreference("autoPass", !priorityAutomation.autoPass)} />
            : <AutomationControls autoPass={tablePreferences.autoPass} autoMana={tablePreferences.autoMana}
              onAutoPass={() => setTablePreference("autoPass", !tablePreferences.autoPass)}
              onAutoMana={() => setTablePreference("autoMana", !tablePreferences.autoMana)} />);
  const playTools = <>
        {!isTerminal && (!isSpectator || lifecycle?.seat) && <div className="routine-table-actions" aria-label="Match controls">
          {!teachingMana && automationSwitches}
          {rewindSeat && <RewindControl gameId={gameId} seat={rewindSeat}
            revision={view.viewRevision} proposal={lifecycle?.rewind} opener={rewindToggleRef} recovering={recoveringRewind}
            onOpenChange={tabletop ? setRewindOpen : undefined} />}
        </div>}
  </>;
  const talkTools = <>
        {tabletop && priorityTools}
        <TableEmotes key={gameId} gameId={gameId} viewerId={guest.guest_id} meridian={tabletop}
          avatarMenu={showEmotes} compact={foldTools} onPreviewLayout={setPreviewCompact}
          deckFigure={tabletop ? deckLook?.figure : undefined}
          active={connection === "LIVE" && (lifecycle?.status === "active" || lifecycle?.status === "paused")}
          seat={isSpectator ? undefined : lifecycle?.seat ?? undefined} seats={orderedPlayers.map(([seat]) => seat)}
          onFigures={tabletop ? setFigures : undefined} onSeatEmotes={tabletop ? setSeatEmotes : undefined} />
  </>;
  const toolbar = (
    <div className="table-header-tools">
      <SessionConnection connection={connection} onRetry={() => setReconnectNonce(value => value + 1)} onExit={onExit} />
      <div className="game-status-line">
        {enterMeridian && <button type="button" className="link-button" data-testid="switch-table-renderer"
          onClick={enterMeridian}>Switch to tabletop</button>}
        {teachingMana && automationSwitches}
        {!foldTools && playTools}
        <SessionStatus lifecycle={lifecycle} statusLabel={statusLabel} isSpectator={isSpectator}
          connection={connection} waitingCodexSeats={waitingCodexSeats} meridian={tabletop} />
        <TableCommandPalette getCommands={tableCommands} open={paletteOpen} onOpenChange={setPaletteOpen}
          blocked={paletteBlocked} hideTrigger={tabletop} shortcutsEnabled={!tabletop || deviceOptions.globalShortcuts} />
        {!foldTools && talkTools}
        <GameMenu system={system} lifecycle={lifecycle} decision={view.decision?.kind} move={lastMove} priority={priorityAutomation} gameId={gameId}
          summaryId={tabletop ? "meridian-game-menu" : undefined}
          disabled={actionDisabled} onConcede={concedeAction ? () => chooseAction(concedeAction) : undefined}
          quick={<>
            {foldTools && <div data-mobile-match-tools>{playTools}{talkTools}</div>}
            <GameMenuQuickActions showInspection={showInspection} onInspect={() => setShowInspection((value) => !value)}
            onLog={() => setActivityFullscreen(true)} /></>}
          settings={<>
          {tabletop && !isSpectator && opponents.length > 0 && detachBoards}
          {accountTable.problem && <button type="button" className="link-button" onClick={accountTable.retry}>
            Retry syncing table settings
          </button>}
          <TableSettings sizing={sizing} meridianOptions={tabletop ? { ...deviceOptions, sleeve: { ...deviceOptions.sleeve, locked: sleeve, notice: sleeveNotice } } : undefined} sleeveSeat={isSpectator ? undefined : ownSeat}
            arrivalAppearance={tabletop && deviceOptions.motion && import.meta.env.VITE_TABLETOP_ARRIVALS_ENABLED !== "0" ? arrivalAppearance : undefined} ownerName={guest.display_name} value={tablePreferences} colors={tableColors} onChange={setTablePreference}
            onColors={setTableColors} onReset={resetTablePreferences}
            onApplyLayout={(layout) => {
              setHandManuallyCollapsed(false);
              setTablePreferences((current) => ({ ...current, ...layout }));
            }}
            opponentSeats={opponents.flatMap(([seat]) => tableSeat(seat) ?? [])} />
          </>}>
          <button type="button" className="secondary-button" disabled={leavingRoom || preparingRematch}
            onClick={() => void leaveGameRoom()}>{leavingRoom ? "Leaving room…" : "Leave room"}</button>
          {lifecycle?.owner && (lifecycle.status === "active" || lifecycle.status === "paused") && <TurnClockControls
            gameId={gameId} turnSequence={lifecycle.turn_sequence} clock={lifecycle.turn_clock} meridian={tabletop} />}
          {liveDecision && lifecycle?.seat && view.decision?.cap && <DecisionBookmarkAction
            key={`${view.decision.id}:${view.viewRevision}`} gameId={gameId}
            decisionId={view.decision.id} revision={view.viewRevision} />}
          {lifecycle?.practice && <button type="button" className="secondary-button" onClick={returnToPractice}>Return to practice</button>}
          {lifecycle?.owner && !lifecycle.practice && lifecycle.visibility === "invite" && ["active", "paused", "complete"].includes(lifecycle.status)
            && <SpectatorAdmissionPanel gameId={gameId} />}
          {(lifecycle?.status === "active" || lifecycle?.status === "paused") && (lifecycle.seat
            ? <PlayerShareRequests gameId={gameId} />
            : lifecycle.spectator && !lifecycle.spectator_delay_seconds && <SpectatorSharedZones gameId={gameId} />)}
          {!isSpectator && <MatchArtworkMenu />}
          {lifecycle?.visibility === "public" && !isSpectator && lifecycle.seat &&
            (lifecycle.status === "active" || lifecycle.status === "paused") &&
            <RoomPlayerInvites roomId={lifecycle.room_id} watchOnly />}
          {codexSpeeds.length > 0 && (lifecycle?.status === "active" || lifecycle?.status === "paused") &&
            <CodexSpeedControls seats={codexSpeeds} disabled={connection !== "LIVE"} onChange={changeCodexSpeed} />}
          {lifecycle?.status === "complete" && <ReplayClipPanel gameId={gameId} spectator={isSpectator}
            publicTable={lifecycle.visibility === "public"} />}
          {lifecycle?.status === "complete" && lifecycle.visibility === "public" && (lifecycle.owner || lifecycle.seat) &&
            <PostgameRecapControls key={gameId} gameId={gameId} onOpen={onExit} />}
          <button type="button" className="secondary-button" onClick={() => {
            clearTriggerResponses(gameId);
            setNotice("Remembered trigger responses cleared.");
          }}>Clear trigger responses</button>
          {lifecycle?.owner && lifecycle.can_stop && (
            <label className="stop-control">
              Stop reason
              <input
                data-testid="stop-reason"
                value={stopReason}
                maxLength={500}
                onChange={(event) => setStopReason(event.target.value)}
              />
              <button
                type="button"
                data-testid="stop-game"
                disabled={controlling || !stopReason.trim()}
                onClick={stopMatch}
              >Stop match</button>
            </label>
          )}
          {lifecycle?.can_resume && (
            <button
              type="button"
              data-testid="resume-game"
              disabled={controlling}
              onClick={resumeMatch}
            >{codexPause ? "Resume with fresh Codex chats" : "Resume match"}</button>
          )}
        </GameMenu>
      </div>
    </div>
  );

  function inspectChoice(card: JsonValue, anchor?: HTMLElement) {
    const ref = asRecord(card).id;
    if (typeof ref === "string" && currentView.decision) {
      setChoicePreview({ decision: currentView.decision.id, contextualOffer, ref, anchor });
    }
    setInspectedCard(card);
  }

  function clearChoicePreview() {
    setChoicePreview(undefined);
  }

  function renderContextualChoice(action: LegalAction, presentation: DecisionPresentation, hidden = false) {
    return <ContextualDecision key={contextualSurface ?? currentView.decision?.id}
      tutorialSearch={chapter.active && chapter.topic==="types" && currentView.decision?.kind==="semantic.search"
        ? chapter.step?.source==="Invasion of Zendikar" ? 1 : 2 : undefined}
      action={action} view={currentView} hidden={hidden}
      autoPass={tablePreferences.autoPass} disabled={actionDisabled || hidden || tabletop && dockSuspended}
      submitting={submitting} labelFor={labelFor} presentation={presentation}
      onInspect={inspectChoice} onEndInspection={clearChoicePreview}
      onBlockDraft={(decision, blocks) => setBlockDraft({ decision, blocks })}
      onSubmit={(action, choices, automatic) => { void act(action, choices, automatic); }} />;
  }

  function renderStagedChoice(presentation?: DecisionPresentation) {
    if (!selectedAction || !showStagedForm) return null;
    const sourceCard = visibleCards.get(String(selectedAction.card ?? selectedAction.source ?? ""));
    const heading = minimizeInsteadOfCancel && currentView.decision
      ? decisionHeading(currentView.decision) : actionTitle(selectedAction);
    return <SessionStagedChoice compactPayment={compactPayment} presentation={presentation} formRef={presentation ? stagedChoiceRef : choiceDialogRef}
      seat={decisionSeat} sourceCard={sourceCard} heading={heading} labelFor={labelFor}
      detail={currentChoiceDetail || String(currentView.decision?.ctx.prompt ?? "")}
      action={selectedAction} view={currentView} values={choiceValues} errors={choiceErrors}
      minimizedOnDismiss={minimizeInsteadOfCancel} manualMana={manualMana} submitting={submitting}
      submitDisabled={Boolean(submitting || connection !== "LIVE" || commitBlocked)}
      onInspect={inspectChoice} clearInspection={clearChoicePreview} onPin={pinInspector} onDismiss={dismissChoice}
      onChange={stageChoices} onManualPayment={startManualPayment} onSubmit={submitChoice} />;
  }

  const groupMana = meridianGroupMana(view.decision?.legal_actions ?? [], !tabletop || actionDisabled || Boolean(publicSelection || meridianCombat), act);
  const offeredLands = view.decision?.ctx.operation === "choose_untap_lands"
    ? Object.keys(asRecord(view.decision.ctx.land_ownership)) : [];
  const inlineWatch = tabletop && isSpectator && !isTerminal && lifecycle?.status === "active";
  const waitingSeats = (lifecycle?.pending_principals ?? []).filter(principal => !tabletop || !isEliminatedSeat(players[principal.slice(6)]));
  const follow = (seat: string) => { dismissRestoredBattlefields(); setFollowedSeat(seat); };
  const watchBoardView = isSpectator && <SpectatorBoardView seats={activeBoards.map(([seat]) => seat)} followedSeat={spectatorSeat} onFollowSeat={follow} />;
  const sceneSeats = tabletop ? selectSceneSeats(view,
    orderedPlayers.filter(([seat, player]) => !isEliminatedSeat(boardPlayer(seat, player))
      && (isSpectator || !detached.has(seat)))
      .map(([seat, player]) => [seat, boardPlayer(seat, player)] as const),
    [...(publicSelection?.refs ?? []), ...(meridianCombat?.selection.refs ?? []), ...payers, ...draftTargets, ...combatPriorityRefs, ...stackTargets, ...offeredLands, selectedCardRef], boardAttachments, relatedCards,
    { showCardActions, manualMana, zoneOffers }, groupMana) : [];

  function inspectBoard(ref: string, anchor: HTMLButtonElement, entered: boolean) {
    const previous = boardTokens.current.get(anchor);
    if (previous) {
      inspection.channel.end(previous);
      boardTokens.current.delete(anchor);
    }
    if (!entered || loopPlayback) return;
    const token = inspection.channel.begin(ref, "field", anchor);
    if (token) boardTokens.current.set(anchor, token);
  }

  const fieldSelection = publicSelection ?? meridianCombat?.selection ?? null;
  const activateBoard = boardActivation({
    current: () => Boolean(epoch && viewRef.current
      && sameTableEpoch(epoch, tableEpoch(gameId, viewRef.current, streamGeneration.current))),
    disabled: actionDisabled || isSpectator, selection: fieldSelection, cards: visibleCards,
    openZone: setZoneBrowser, actionsForCard, choose: chooseCardAction,
  });
  const decisionSurfaceKey = loopPending && detectedLoop.loop
    ? detectedLoop.loop.id : (view.decision?.id ?? "") + ":" + (selectedAction?.id ?? "");

  return (
    <TableInspectionScope enabled={tabletop && !loopPlayback} channel={inspection.channel} options={deviceOptions.hoverPreview}>
    <MatchArtworkProvider key={gameId + ":" + view.principal} gameId={gameId} view={view} tabletop={tabletop}>
      <GameCardImageWarmup view={view} includeBoard={!tabletop} />
      <main
      className={`game-shell${isSpectator ? " spectator-table" : ""} density-${tablePreferences.boardDensity}`}
      ref={activityDialogHost}
      {...sessionInput}
      data-game-id={String(asRecord(state.game).id ?? gameId)}
      data-custom-colors={colorStyle ? "true" : undefined}
      data-tabletop={tabletop ? "true" : undefined}
      data-view-revision={view.viewRevision}
      data-state-revision={lifecycle?.state_revision ?? -1}
      data-command-count={lifecycle?.commands ?? 0}
      data-event-count={lifecycle?.events ?? 0}
      data-lifecycle-status={lifecycle?.status ?? "loading"}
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
            chooseAction(fresh, undefined, fresh.action === "activate" && !!fresh.form);
          }} />}
      {isSpectator && !inlineWatch && <div className="watch-mode-banner" data-testid="watch-mode"><strong>WATCH MODE</strong><span>Public table and game log · no player controls</span></div>}
      {tabletop ? [
        ...(!isSpectator && !isTerminal ? [["decision-tray", "Skip to current actions"]] : []),
        ...(!isSpectator && !handCollapsed ? [["meridian-hand", "Skip to hand"]] : []),
        ["meridian-battlefield", "Skip to battlefield"],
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
      }}>{label}</a>) : !isSpectator && !isTerminal && <a className="skip-link" href="#decision-tray">Skip to current actions</a>}
      <header className="game-topbar" ref={topbar}>
        {isTerminal ? toolbar : tabletop ? <MeridianTurnBar value={turnPresentation} toolbar={toolbar}
          preferences={priorityPreferences} seats={orderedPlayers.map(([seat]) => seat)}
          onAdvance={!guidedTurn && priorityAutomation.canAdvancePhase && !actionDisabled && !hasStack && !holdForAbility ? priorityAutomation.advanceToPhase : undefined}
          onUpdate={guidedTurn || isSpectator || priorityAutomation.sync.discovering ? undefined : updatePriorityStops} holding={priorityAutomation.held} />
          : <TurnStatus value={turnPresentation} compact={tablePreferences.compactPhaseRail}
          priorityStops={tablePreferences.priorityStops} onPriorityStop={isSpectator ? undefined : togglePriorityStop} holding={priorityAutomation.held}
          onAdvanceToFirstMain={!isSpectator && lifecycle?.status === "active" && priorityAutomation.canAdvanceToFirstMain
            ? priorityAutomation.advanceToFirstMain : undefined} toolbar={toolbar} />}
      </header>
      {chapter.active && <BoardGuide chapter={chapter} view={view} guestId={guest.guest_id}
        inspecting={inspection.card ? cardName(inspection.card) : inspectionTarget ? cardName(inspectionTarget) : undefined}
        finished={isTerminal} winner={lifecycle?.winner} blocked={lifecycle?.practice?.blocked}
        menu={abilityRef} draft={typeof selectedAction?.source==="string" ? selectedAction.source : selectedAction?.card as string|undefined}
        review={!!selectedAction && targetRefs(choiceValues).length>0} onExit={onExit} onGame={onGame}/>}
      {lesson.enabled && !isTerminal && !isSpectator && <LiveLesson lesson={lesson} onGame={onGame}
        assigned={Boolean(battlefieldAttacks?.count || Object.keys(meridianCombat?.blocks ?? {}).length)}
        assignedCount={battlefieldAttacks?.count || Object.keys(meridianCombat?.blocks ?? {}).length}
        choosingDefender={!!battlefieldAttacks?.source} inspecting={inspectionTarget ? cardName(inspectionTarget) : undefined}
        choosingBlock={Boolean(meridianCombat?.aim)} blocked={lifecycle?.practice?.blocked}
        guestId={guest.guest_id} onExit={onExit} />}
      {comparison && <Suspense fallback={null}><TableComparison snapshot={comparison} /></Suspense>}
      <SessionBanners connection={connection} notice={notice} sleeveNotice={sleeveNotice} reconnectAttempts={reconnectAttempts}
        lifecycle={lifecycle} showInspection={showInspection} statusLabel={statusLabel}
        codexPause={codexPause} rewindPaused={rewindPaused} rewindSeat={rewindSeat}
        onReviewRewind={() => rewindToggleRef.current?.click()} loopPlayback={loopPlayback}
        returnToPractice={chapter.active ? ()=>{onExit();window.location.hash="/tutorials/board";} : returnToPractice} preparingRematch={preparingRematch} leavingRoom={leavingRoom}
        playAgain={playAgain} leaveGameRoom={leaveGameRoom} />
      {!tabletop && <TableMotion key={gameId} view={view} ownSeat={ownSeat} />}
      {tabletop ? <Suspense fallback={<div role="status">Preparing the battlefield…</div>}>
        {!loopPlayback && lifecycle?.status==="complete" && lifecycle.winner && !lifecycle.draw
          ? <MeridianFinale key={gameId} world={tableWorld} motion={deviceOptions.motion} />
          : <MeridianFrame inspectSpell={id => {
            if (publicSelection) {
              if (publicSelection.refs.includes(id)) publicSelection.select(id);
              return;
            }
            const item = stack.find(value => asRecord(value).id === id);
            if (!item) return;
            setStackMinimized(false);
            setInspectedCard(item);
            setTraceStackId(id);
          }} playback={loopPlayback} combatMotion={deviceOptions.combatMotion} effects={deviceOptions.effects} world={tableWorld} seats={sceneSeats} ownSeat={ownSeat} sleeve={sleeve} botSleeves={botSleeves} out={outSeats(view).filter(seat => (loopPlayback?.lives.get(seat.id) ?? 0) <= 0 && loopPlayback?.leaving !== seat.id)} watching={isSpectator} arrivalStyle={arrivalAppearance.style}
          openingSeats={turnPresentation.turnSequence === 0 ? waitingSeats : undefined}
          reconnectingSeats={lifecycle?.reconnecting_seats}
          sceneEnabled={deviceOptions.scene} motionEnabled={deviceOptions.motion} inspect={inspectBoard} groupMana={groupMana.forPlacement}
          seatObservation={{ scope: JSON.stringify([gameId, view.principal, view.timeline, acceptedStream]), revision: view.viewRevision,
            full: Boolean(view.fullSnapshot), turn: turnPresentation.turnSequence, online: connection === "LIVE" && !rewindPaused && !recoveringRewind,
            receivedAt: view.receivedAt, emotes: seatEmotes, figures: personalFigure ? { ...tableFigures, [ownSeat]: personalFigure } : tableFigures }}
          boardMotion={connection === "LIVE" && !rewindPaused && !recoveringRewind
            ? { view, scope: JSON.stringify([gameId, view.principal, view.timeline, acceptedStream]) } : undefined}
          choiceFocus={choiceRef || selectedAbilityRef} selectingOnBoard={Boolean(fieldSelection)} spellTargets={publicSelection?.refs}
          fieldAbility={Boolean(selectedAction?.action === "activate" && currentStep?.battlefield && !showTargetList)}
          choiceSource={draftSource}
          combatGuide={meridianCombat?.guide}
          choiceStep={publicSelection && currentStep && selectedAction
            ? JSON.stringify([gameId, view.principal, view.timeline, acceptedStream, view.decision?.id, selectedAction.id, currentStep.id])
            : meridianCombat && JSON.stringify([gameId, view.principal, view.timeline, acceptedStream, view.decision?.id,
                meridianCombat.guide.kind, meridianCombat.guide.source])}
          cardTargets={draftSource ? draftTargets : stackTargets}
          payment={publicSelection && (currentStep?.field === "cost_cards" || payers.length)
            ? { eligible: currentStep?.field === "cost_cards" ? publicSelection?.refs ?? [] : [], selected: payers }
            : undefined}
          directMana={manualMana && !fieldSelection && !isSpectator && !loopPlayback ? ref => {
            const offers = actionsForCard(ref);
            return offers.length === 1 && !requiresManaPaymentChoice(offers[0]) && (offers[0].mana_ability === true || offers[0].action === "undo_mana");
          } : undefined}
          activate={(placement, individual, singleClick) => {
            if (loopPlayback) return;
            const id = (individual ?? placement.card)?.id;
            const card = id && visibleCards.get(id);
            if (!placement.zone && card && !fieldSelection && !reviewCurrentChoice
              && epoch && viewRef.current && sameTableEpoch(epoch, tableEpoch(gameId, viewRef.current, streamGeneration.current))) {
              const offers = actionsForCard(String(id));
              if (!singleClick && manualMana && offers.length === 1 && (offers[0].action === "undo_mana"
                || (offers[0].mana_ability && !requiresManaPaymentChoice(offers[0]))) && showCardActions) {
                activateBoard(placement, individual);
              } else if (offers.some(action => action.action !== "activate" && action.action !== "undo_mana")) {
                activateBoard(placement, individual);
              } else pinAbilityCard(card);
              return;
            }
            activateBoard(placement, individual);
          }}
          watchFocus={isSpectator ? { seat: spectatorSeat, follow } : undefined}
          compactStack={!loopPlayback && hasStack ? {items:stack,shown:showRail,reveal:()=>setStackMinimized(false)} : undefined}
          stackFocus={focusedStackItem ?? selectedTraceItem} combatSelection={meridianCombat?.selection}
          onKnownHand={seat => {
            if (loopPlayback) return;
            if (asList(asRecord(players[seat]).known_hand).length) setZoneBrowser({ seat, zone: "known_hand" });
          }}
          openEmotes={liveDecision && !guidedTurn && !isSpectator && !meridianCombat && !fieldSelection
            ? anchor => showEmotes.current?.(anchor) : undefined}
          targetSeat={seat => { if (fieldSelection?.refs.includes(seat)) fieldSelection.select(seat); }}
          handControls={floatingMana && <ManaPoolStatus pool={ownPlayer.mana} showEmpty={false} />}
          rail={loopPlayback
            ? <LoopRail playback={loopPlayback} view={currentView} source={loopPlayback.volley && visibleCards.get(loopPlayback.volley.source)}
                feeder={loopPlayback.volley && visibleCards.get(loopPlayback.volley.feeder)} />
            : <MeridianRail viewer={railPanel("card")} activity={railPanel("activity")} stack={showRail && railPanel("stack")}
            stackDepth={stack.length} />}
          controls={<div className="meridian-board-controls">
            {inlineWatch && <WatchStatus pendingPrincipals={waitingSeats} replaying={Boolean(loopPlayback)} />}
            {watchBoardView}
            <button type="button" className="link-button" data-board-tool="stack" aria-pressed={showRail}
              aria-label={showRail ? "Hide stack" : "Show stack"} onClick={toggleStackRail}>
              <span>{showRail ? "Hide stack" : "Show stack"}</span>
              <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.8" fill="none">
                <path d="M2 7 12 2 22 7 12 12Z M2 12 12 17 22 12 M2 17 12 22 22 17"/>
              </svg>
            </button>
            {!isSpectator && <button type="button" className="link-button" data-board-tool="hand"
              aria-label={handManuallyCollapsed ? "Show hand" : "Collapse hand"} aria-pressed={handManuallyCollapsed}
              onClick={() => setHandManuallyCollapsed(!handManuallyCollapsed)}>
              <span>{handManuallyCollapsed ? "Show hand" : "Collapse hand"}</span>
              <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.8" fill="none">
                <path d="M6 3H18V21H6Z M4 6 1 7 3 20 M20 6 23 7 21 20" />
                <path d={handManuallyCollapsed ? "M9 14 12 10 15 14" : "M9 10 12 14 15 10"} />
              </svg>
            </button>}
          </div>}
          hasHandEntries={!isSpectator && !handManuallyCollapsed && Boolean(fan?.cards.length)}
          hand={!isSpectator && fan && epoch && !handManuallyCollapsed && <Suspense fallback={null}>
            <TabletopHand shortcutsEnabled={deviceOptions.globalShortcuts} immediateSelection={lesson.inspect || Boolean(fieldSelection)} reducedMotion={!deviceOptions.motion} entries={fan.cards} seat={ownSeat} count={typeof ownPlayer.hand_n === "number" ? ownPlayer.hand_n : hand.length}
              selectedRef={selectedCardRef} view={{ tokenArt: view.tokenArt }} epoch={epoch} highlightPlayable={Boolean(ownsMeridianChoice && showCardActions && !holdForAbility && !battlefieldAttacks && !showPublicDraft)}
              onActivate={activateFan} onDrop={dropFan} />
          </Suspense>}
        />}
      </Suspense> : <div className={`table-workspace main-table-workspace has-stack-rail${hasStack && showRail ? " has-active-stack" : ""}`}>
        <div className="board-view-bar">
          {watchBoardView}
          {showOpponentControls && <>
            <div className="opponent-views" role="group" aria-label="Battlefield views">
              {compactBoards && <button type="button" className="link-button" data-seat={ownSeat} data-seat-anchor={ownSeat}
                aria-pressed={showOwnOnly} onClick={() => { dismissRestoredBattlefields(); setCompactOwnBoard(true); }}>Your board</button>}
              {opponents.length > 1 && <button type="button" className="link-button"
                aria-pressed={!showOwnOnly && opponentView === "all"} onClick={() => selectOpponent("all")}>All opponents</button>}
              {opponents.map(([seat, player]) => {
                const targetCount = opponentTargets(seat, player);
                return <button key={seat} type="button" className="link-button" data-seat={seat} data-seat-anchor={seat}
                  aria-pressed={!detached.has(seat) && !showOwnOnly && (opponentView === seat || opponents.length === 1)}
                  onClick={() => {
                    if (detached.has(seat)) { boardsWindow.open(); return; }
                    const next = tableSeat(seat);
                    if (next) selectOpponent(next);
                  }}>
                  Seat {seat}{detached.has(seat) && " ↗"}{targetCount > 0 && <span className="opponent-target-count"> · {targetCount} {targetCount === 1 ? "target" : "targets"}</span>}
                </button>;
              })}
            </div>
            {detachBoards}
          </>}
          {tableSizeControl}
          <button ref={stackToggleRef} type="button" className="table-control-toggle stack-toggle" aria-expanded={showRail} data-testid="stack-toggle"
            aria-controls={showRail ? "match-stack" : undefined}
            aria-label={hasStack ? `${showRail ? "Minimize" : "Expand"} stack (${stack.length} ${stack.length === 1 ? "item" : "items"})` : undefined}
            onClick={toggleStackRail}>{showRail ? "Hide stack" : hasStack ? `Show stack (${stack.length})` : "Show stack"}</button>
        </div>
        <section className={`boards-grid${isSpectator ? " watching" : ""}${singleOpponent || showOwnOnly ? " one-opponent" : ""}${showOwnOnly || showOpponentsOnly ? " compact-board-row" : ""}`}
          aria-label="Commander battlefield" data-opponent-view={opponentView} style={opponentStyle}
          data-follow-seat={spectatorSeat || undefined}
          data-no-opponents={!mainOpponents.length || undefined} data-own-eliminated={ownEliminated || undefined}>
          {activeBoards.map(([seat, player]) => (
            <PlayerBoard
              key={seat}
              seat={seat}
              player={boardPlayer(seat, player)}
              active={activeSeat === seat}
              priority={prioritySeat === seat}
              mine={ownSeat === seat}
              hidden={isBoardHidden(seat)}
              reconnecting={lifecycle?.reconnecting_seats?.includes(seat)}
              view={view}
              labelFor={labelFor}
              cardActions={cardActions}
              attachments={boardAttachments}
              battlefieldScale={effectiveCardScale(tablePreferences, "battlefield")}
              battlefieldLaneScale={tablePreferences.battlefieldLaneScale}
              onCardIntent={selectPermanentActions}
              onManaIntent={chooseCardAction}
              onInspectCard={setInspectedCard}
              onOpenInspector={pinInspector}
              highlightedTargets={choiceRef ? [...stackTargets, choiceRef] : stackTargets}
              combatPriorityRefs={combatPriorityRefs}
              selection={publicSelection}
              attack={battlefieldAttacks}
              selectedCardRef={selectedCardRef}
              onOpenZone={(seat, zone) => setZoneBrowser({ seat, zone })}
              dropEnabled={dropEnabled}
              onCardDrop={handleCardDrop}
              onCardDrag={(ref) => { draggedCardRef.current = ref ?? ""; }}
              getDraggedCard={() => draggedCardRef.current}
              dragRelease={dragRelease}
            />
          ))}
        </section>
        <aside className="table-sidebar" aria-label="Stack, card viewer and game activity">
          {tablePreferences.rightRailOrder.filter((panel) => panel !== "stack" || showRail).map(railPanel)}
        </aside>
        <TableResizeHandle label="Resize the right column" axis="x" value={tablePreferences.rightRailWidth}
          minimum={260} maximum={520} reset={270} property="--right-rail-preview-width"
          onResize={(width) => setTablePreference("rightRailWidth", width)} />
      </div>}
      <div ref={bottomDockRef} style={inlineWatch || (tabletop && isTerminal) ? {display:"none"} : undefined} data-terminal={tabletop && isTerminal || undefined} className={`table-bottom-dock${isSpectator ? " spectator" : ""}`} data-testid="table-bottom-dock"
        data-compact-turn-dock={!tabletop && (handManuallyCollapsed || (tablePreferences.handAutoCollapse && !turnHasHand)) || undefined}
        data-manual-hand-width={manualHandWidth && !handCollapsed ? "true" : undefined}>
      {!tabletop && !isSpectator && <div className="hand-and-zones">
      {!isSpectator && handCollapsed && (
        <section className="hand-panel-collapsed" data-testid="hand-panel-collapsed">
          <span>Your hand · {hand.length} cards</span>
          {handManuallyCollapsed && <button type="button" className="link-button" onClick={() => setHandManuallyCollapsed(false)}>Show hand</button>}
          {compactInspector}
        </section>
      )}
      {!isSpectator && !handCollapsed && <section className="hand-panel" data-testid="hand-panel" data-resizable={tabletop ? undefined : "true"} data-tabletop-fan={tabletop || undefined}>
        <header><h2>Your hand</h2><div className="hand-panel-controls">
          <span className="zone-count">{hand.length} cards</span>{!cardContext && compactInspector}
          <button type="button" className="link-button" onClick={() => setHandManuallyCollapsed(true)}>Collapse</button>
        </div></header>
        {cardContext && (
          <div className="selected-card-actions" data-testid="selected-card-actions">
            <div>
              <strong>{cardName(cardContext)}</strong>
              {contextualActions.length === 0 && <small>{typeof selectedExplanation.message === "string" ? selectedExplanation.message : "No action is available for this card right now."}</small>}
            </div>
            <div className="selected-card-action-buttons">
              {contextualActions.map((action) => (
                <button type="button" key={action.id} disabled={submitting || Boolean(pendingRetry) || connection !== "LIVE" || lifecycle?.status !== "active"} onClick={() => chooseAction(action)}>
                  <ManaText text={actionTitle(action)} />
                </button>
              ))}
              <button type="button" className="secondary-button" onClick={() => pinInspector(cardContext)}>Inspect</button>
              <button type="button" className="secondary-button" onClick={() => setCardContext(null)}>Close</button>
            </div>
          </div>
        )}
        <HandRail cards={hand} artFocused={tablePreferences.handArtFocused} zoneOffers={zoneOffers} view={view} selection={publicSelection}
          selectedRef={selectedCardRef} highlightedRef={choiceRef} actionsForCard={actionsForCard} onIntent={selectCardActions}
          onResize={(height) => setTablePreference("handPanelHeight", Math.max(MIN_HAND_PANEL_HEIGHT, Math.min(MAX_HAND_PANEL_HEIGHT, height)))}
          onInspect={setInspectedCard} onDrag={(ref) => { draggedCardRef.current = ref ?? ""; }} onDrop={handleCardDrop} />
      </section>}
      {!tabletop && !handCollapsed && !isTerminal &&
        <HandWidthDivider width={tablePreferences.handWidth} onResize={resizeHandWidth} onToggleFit={toggleHandWidthFit} />}
      </div>}
      {!isSpectator && <div className="table-dock-toolbar">
      {!tabletop && priorityTools}
      {!tabletop && <ZonePiles localDock seat={ownSeat} player={boardPlayer(ownSeat, ownPlayer)} view={view} hidden={false} selection={publicSelection}
        highlightedTargets={choiceRef ? [...stackTargets, choiceRef] : stackTargets} onOpen={(seat, zone) => setZoneBrowser({ seat, zone })}
        renderLibrary={view.principal.startsWith("pilot:") && connection !== "STOPPED" && (!lifecycle || lifecycle.seat === ownSeat)
          ? (trigger) => <SubmittedDeckViewer key={`${gameId}:${guest.guest_id}:${view.principal}`} gameId={gameId} trigger={trigger}
            library={{ opened: { seat: ownSeat, zone: "known_top" }, player: boardPlayer(ownSeat, ownPlayer), view,
              selection: publicSelection, selectedCardRef, actionDisabled, actionsForCard, onIntent: selectCardActions }} /> : undefined} />}
      </div>}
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
        {tabletop && parkedOfferUnavailable && <small role="status">This spell is unavailable in this priority window.</small>}
      </aside>}
      {!tabletop && !isSpectator && <ManaPoolStatus pool={ownPlayer.mana} showEmpty={manualMana} />}
      {!tabletop && !isSpectator && manualMana && (manaActions.length > 0 || manaUndoActions.length > 0) && (
        <ManaHelp
          actions={manaUndoActions}
          disabled={submitting || Boolean(pendingRetry) || connection !== "LIVE" || lifecycle?.status !== "active"}
          onSelect={chooseAction}
        />
      )}
      {!isTerminal && <AdaptiveDecisionSurface
        decisionKey={tabletop ? JSON.stringify([gameId, view.principal, view.timeline, decisionSurfaceKey, contextualSurface]) : decisionSurfaceKey}
        meridian={tabletop} onReturnToField={showTargetList ? () => setTargetList(false) : undefined}
        mode={faceChoices ? "table" : tabletop && (showTargetList || actionChoices.length > 0) ? "choice"
          : loopPending && ((tabletop && detectedLoop.loop?.stage === "offer" && detectedLoop.loop.proposer === detectedLoopSeat)
            || (detectedLoop.loop?.stage === "consent" && detectedLoop.loop.proposer !== detectedLoopSeat
              && detectedLoop.loop.responses[detectedLoopSeat] === undefined))
          ? "choice" : liveDecision
          ? confirmAbility || compactPayment || showPublicDraft || battlefieldAttacks || meridianCombat?.confirm ? "table" : (contextualAction && (tabletop || !separateLibraryLook)) || showStagedForm && !confirmConcession ? "choice" : "inactive"
          : "inactive"}
        label={tabletop && (view.decision?.kind==="semantic.search"||view.decision?.kind==="search.fetch")?"Search library"
          : tabletop && (view.decision?.ctx.operation==="scry" || view.decision?.ctx.operation==="surveil")
            ? asList(contextualAction?.form?.fields[0]?.options).length === 1 ? "Choose a destination" : "Place and order cards"
          : tabletop && actionChoices.length ? (choosingLoyaltyAbility ? "Choose an ability" : "Choose an action")
          : loopPending ? "Loop proposal" : tabletop && selectedAction?.action === "activate" ? "Activate ability" : selectedAction ? actionTitle(selectedAction) : view.decision ? decisionHeading(view.decision) : "Game decision"}
        suspended={dockSuspended}>
        {(presentation) => <section
          id="decision-tray"
          className="decision-panel"
          tabIndex={-1}
          data-seat={view.decision ? decisionSeat : undefined}
          data-testid="decision-panel"
          data-decision-id={view.decision?.id ?? ""}
          data-decision-kind={view.decision?.kind ?? ""}
          aria-live="polite"
        >
          {!loopPlayback && loopResult && <div className="decision-copy" role="status">
            <p>{loopResult.reason ?? `Completed ${loopResult.completed} of ${loopResult.selected} selected repeats.`}</p>
            <button type="button" className="link-button"
              onClick={() => setDismissedLoopResult(loopResult.id)}>Dismiss loop result</button>
          </div>}
          {!loopPlayback && !loopPending && detectedLoopHold && <div className="detected-loop" data-testid="detected-loop">
            <div className="decision-copy"><h2>Priority held after the loop</h2></div>
            {detectedLoop.error && <p role="alert">{detectedLoop.error}</p>}
            <button type="button" className="secondary-button" disabled={detectedLoop.sending}
              onClick={() => { void detectedLoop.respond({ release_hold: true }); }}>Release loop hold</button>
          </div>}
          {meridianContextual && renderContextualChoice(meridianContextual, presentation, !showContextual)}
          {loopPlayback ? (
            <p>Showing the completed loop on the battlefield.</p>
          ) : lifecycle?.status === "paused" ? (
            <div className="waiting-decision" data-testid="paused-decision"><span className="status-dot muted" /><div><strong>Match paused</strong><p>No player action or priority pass is pending while this boundary is reviewed.</p></div></div>
          ) : isSpectator ? (
            <SpectatorDecisionStatus pendingPrincipals={waitingSeats} />
          ) : loopPending ? (
            detectedLoop.blocking && detectedLoop.loop ? <DetectedLoopPrompt key={detectedLoop.loop.id}
              meridian={tabletop}
              loop={detectedLoop.loop} seat={detectedLoopSeat} disabled={detectedLoop.sending || !liveTable}
              view={view} cards={visibleCards} onInspect={(card) => {
                if (presentation.expanded) presentation.toggle();
                pinInspector(card);
              }}
              error={detectedLoop.error} onResponse={(response) => { void detectedLoop.respond(response); }} />
              : <p role="status">{detectedLoop.loop?.stage === "executing"
                ? "Executing the agreed repeats…" : "Checking the loop proposal…"}</p>
          ) : fixedDamage ? null : faceChoices ? (
            <CastFaceChoice offers={faceChoices} view={view} manual={manualMana} choose={chooseAction}
              cancel={()=>setActionChoices([])}/>
          ) : tabletop && actionChoices.length > 0 ? (
            <ActionChoiceButtons cards={visibleCards} options={actionChoices} choose={chooseAction} cancel={() => setActionChoices([])}
              manualMana={manualMana} />
          ) : selectedAction && showPublicDraft ? (
            <PublicActionDraft action={selectedAction} values={choiceValues} steps={publicSteps} activeStep={currentStep?.id ?? ""} view={view}
              formRef={tabletop ? stagedChoiceRef : undefined}
              onStage={setPublicStage} onValues={stageChoices} onCancel={tabletop ? dismissChoice : closeDraft} onSubmit={() => {
                if (submitDraft() && selectedAction.action === "cast") spellTravel.remember(draftSource, draftTargets);
              }}
              onPayManually={selectedAction.action === "cast" && !manualMana ? startManualPayment : undefined}
              labelFor={labelFor} errors={choiceErrors} disabled={actionDisabled} commitBlocked={commitBlocked}
              dockTargetList={tabletop ? { open: showTargetList, change: setTargetList } : undefined} />
          ) : meridianCombat?.confirm ? (
            <ConfirmMeridianBlockers confirm={meridianCombat.confirm} disabled={!canStageCombat || guidedTurn && !Object.keys(meridianCombat.blocks ?? {}).length} error={meridianCombat.error}
              blocks={meridianCombat.blocks} labelFor={labelFor} />
          ) : battlefieldAttacks ? (
            <BattlefieldAttackControls guided={guidedTurn} attack={battlefieldAttacks} view={view} labelFor={labelFor}
              detached={detached} onInspect={setInspectedCard} direct={tabletop} />
          ) : showStagedForm && !confirmConcession ? renderStagedChoice(presentation) : !tabletop && contextualAction ? (
            renderContextualChoice(contextualAction, presentation)
          ) : meridianContextual && showContextual ? null
          : tabletop && !choiceMinimized && (!view.decision || view.decision.kind === "priority") ? (
            <MeridianPriorityActions actions={legalActions} window={actionWindow} disabled={actionDisabled}
              turnPass={priorityAutomation.turnPassControl} stopMenu={foldTools ? undefined : priorityAutomation}
              guidedAction={guidedTurn ? lesson.passLabel ?? "" : undefined}
              canAdvance={!guidedTurn && priorityAutomation.canAdvancePhase} advance={priorityAutomation.advanceToPhase} choose={chooseAction} />
          ) : view.decision ? (
            <>
              <div className="decision-copy">
                <h2>{awaitingProjection ? "Updating the table…" : submitting ? "Sending move…" : decisionHeading(view.decision)}</h2>
                {currentChoiceDetail && <p>{currentChoiceDetail}</p>}
              </div>
              {choiceMinimized ? <button type="button" onClick={() => setMinimizedChoice(null)}>Show choice</button>
                : tabletop && ["mulligan", "mulligan.declare"].includes(view.decision.kind) ?
                  <>
                    {deviceOptions.scene && <label data-opening-world>
                      <span>My board</span>
                      <select value={deviceOptions.environment} onChange={event=>deviceOptions.update("environment",worldSetting(event.currentTarget.value))}>
                        <option value="random">Match the table</option>
                        {worldIds.map(id=><option key={id} value={id}>{worlds[id].name}</option>)}
                        <option value="quiet">Quiet felt</option>
                      </select>
                    </label>}
                    <MeridianOpeningHandActions key={view.decision.id} handSize={hand.length} actions={displayActions}
                      revealHand={hand.length && handManuallyCollapsed ? () => setHandManuallyCollapsed(false) : undefined}
                      disabled={actionDisabled || lesson.inspect} choose={chooseAction} />
                  </>
                : view.decision.kind === "priority" ? <PriorityActionMenu actions={displayActions} window={actionWindow}
                  disabled={actionDisabled} manualMana={manualMana} showMana={manaActions.length > 0}
                  onToggleMana={() => setTablePreference("autoMana", manualMana)} onChoose={chooseAction}
                  onFirstMain={priorityAutomation.canAdvanceAtPriority ? priorityAutomation.advanceToFirstMain : undefined} />
                : <div className="action-tools">
                {!tabletop && manaActions.length > 0 && (
                  <button
                    type="button"
                    className={`mana-toggle${manualMana ? " active" : ""}`}
                    aria-pressed={manualMana}
                    data-testid="manual-mana-toggle"
                    onClick={() => setTablePreference("autoMana", manualMana)}
                  >
                    {manualMana ? "Manual mana on" : "Manual mana"}
                  </button>
                )}
                {exileCastChoice
                  ? <ExileCastChoice view={view} disabled={actionDisabled} onInspect={setInspectedCard}
                    onAnswer={(action, choices) => { if (choices) act(action, choices); else chooseAction(action); }} />
                  : <div className="action-row">
                  {displayActions.map((action) => (
                    <button className={`action-button ${action.action === "pass" ? "primary" : actionTone(action)}`} key={action.id}
                      data-testid={`action-${action.id}`} disabled={actionDisabled}
                      data-resolve-pass={action.action === "pass" && actionWindow.stackDepth > 0 ? "true" : undefined}
                      title={visibleActionLabel(action, actionWindow)}
                      onClick={(event) => chooseAction(action, event.currentTarget)}>{visibleActionLabel(action, actionWindow)}</button>
                  ))}
                </div>}
              </div>}
            </>
          ) : <div className="waiting-decision"><span className="status-dot muted" /><div><strong>Waiting for the table</strong><p>Waiting for another player’s decision.</p></div></div>}
          {!loopPlayback && choiceCard && choicePreview?.anchor?.isConnected &&
            <FloatingCardPreview anchor={choicePreview.anchor} value={choiceCard} view={view} />}
        </section>}
      </AdaptiveDecisionSurface>}
      </div>
      {!loopPlayback && zoneBrowser && <ZoneBrowser key={`${zoneBrowser.seat}-${zoneBrowser.zone}`} opened={zoneBrowser}
        player={boardPlayer(zoneBrowser.seat, players[zoneBrowser.seat])} dialogRef={zoneDialogRef} view={view}
        selection={publicSelection} selectedCardRef={selectedCardRef} actionsForCard={actionsForCard}
        actionDisabled={actionDisabled} allowVisibleOffers={tabletop} onClose={() => setZoneBrowser(null)}
        onIntent={(actions, card) => { setZoneBrowser(null); (tabletop ? chooseCardAction : selectCardActions)(actions, card); }} />}
      {!loopPlayback && (inspection.contextual?.role === "mention" || tabletop && !showPublicDraft && !meridianCombat
        && inspection.contextual?.role === "field" && !(abilityCard && abilityRef === inspection.contextual.ref))
        && inspection.contextual.anchor.isConnected && inspection.card &&
        <FloatingCardPreview interactive={inspection.locked} anchor={inspection.contextual.anchor} value={inspection.card} view={view}
          fullPrint={tabletop && inspection.contextual.role === "field"} showCurrentKeywords={tabletop} />}
      {!tabletop && keyboardPinnedCard && <PinnedTableViewer value={keyboardPinnedCard} view={view} onClose={closeKeyboardPinnedCard} />}
      {!loopPlayback && pinnedCardRef && <SessionInspectionDialog card={pinnedCard} view={view} seat={inspectionSeat}
        dialogRef={previewDialogRef} close={() => setPinnedCardRef(null)} />}
      {!tabletop && !isSpectator && actionChoices.length > 0 && <ClassicActionDialog choices={actionChoices}
        seat={decisionSeat} loyalty={choosingLoyaltyAbility} manualMana={manualMana} dialogRef={actionPickerRef}
        choose={chooseAction} cancel={() => setActionChoices([])} />}
      {!isSpectator && confirmConcession && <div className="choice-overlay" role="presentation" onMouseDown={(event) => {
        if (event.target === event.currentTarget) dismissChoice();
      }}>{renderStagedChoice()}</div>}
      {spellTravel.overlay}
      {links.length > 0 && <CompanionMarkers links={links} other={boardsWindow.host?.ownerDocument.defaultView ?? null} />}
      <TargetArrowLayer links={links} sourceRef={draftSource || stackSource} movingSource={spellTravel.movingRef}
        abilityOrigin={!draftSource && typeof abilityOrigin === "string" ? abilityOrigin : undefined}
        draftAim={Boolean(tabletop && currentStep?.group && !showTargetList && currentStep.selected.length < currentStep.maximum)}
        targets={draftSource ? draftTargets : stackTargets} candidates={currentStep?.group ? publicSelection?.refs ?? [] : []}
        traceOrigin={!draftSource && typeof traceOrigin === "string" ? traceOrigin : undefined}
        zones={zones} stackPositions={stackPositions} combatLinks={combatArrows} combatAim={attackAim} seats={arrowSeats} />
      {!isSpectator && boardsWindow.host && createPortal(
        <main className="game-shell detached-table" data-tabletop={tabletop || undefined} data-custom-colors={colorStyle ? "true" : undefined} style={tableStyle}>
          <CompanionHeader seats={orderedPlayers.filter(([seat]) => !detached.has(seat)).map(([seat]) => seat)} links={links} />
          <div className="table-workspace has-stack-rail has-active-stack">
            <section className="detached-boards" aria-label="Detached opponent battlefields">
              {opponents.filter(([seat]) => detached.has(seat)).map(([seat, player]) =>
                <PlayerBoard key={seat} seat={seat} player={boardPlayer(seat, player)} active={activeSeat === seat} priority={prioritySeat === seat}
                  reconnecting={lifecycle?.reconnecting_seats?.includes(seat)}
                  windowLinks={links.length ? <CompanionMarkers remote other={window}
                    links={links.filter(row => (row.fromDetached ? row.from : row.to) === seat)} /> : undefined}
                  mine={false} hidden={false} view={view} labelFor={labelFor} cardActions={[]} attachments={boardAttachments}
                  battlefieldScale={effectiveCardScale(tablePreferences, "battlefield")}
                  battlefieldLaneScale={tablePreferences.battlefieldLaneScale}
                  onInspectCard={inspectDetached} highlightedTargets={choiceRef ? [...detachedTargets, choiceRef] : detachedTargets} combatPriorityRefs={combatPriorityRefs}
                  selection={publicSelection} selectedCardRef={selectedCardRef} dropEnabled={false} getDraggedCard={() => ""} dragRelease={0} />)}
            </section>
            <aside className="table-sidebar" aria-label="Stack and card viewer">
              {(!tabletop || hasStack) && <StackPanel stack={stack} view={view} labelFor={labelFor} positions={stackPositions} targets={detachedTargets}
                traceRef={detachedTraceStackId} onTraceItem={setDetachedTraceStackId}
                onFocusItem={setDetachedStackFocus} onInspect={inspectDetached} selection={publicSelection} />}
              {!loopPlayback && <CardInspector value={detachedInspection} view={view} showCurrentKeywords={tabletop} />}
            </aside>
          </div>
          <TargetArrowLayer links={links} sourceRef={tabletop && draftSource ? "" : String(detachedStack.id ?? "")} targets={detachedTargets} candidates={[]}
            traceOrigin={!draftSource && typeof detachedTraceOrigin === "string" ? detachedTraceOrigin : undefined}
            zones={zones} stackPositions={stackPositions} combatLinks={combatArrows} combatAim={attackAim} seats={arrowSeats} host={boardsWindow.host} />
        </main>, boardsWindow.host
      )}
      {notice && <div className="toast" role="status" aria-live="polite">{notice}</div>}
      </main>
    </MatchArtworkProvider>
    </TableInspectionScope>
  );
}
