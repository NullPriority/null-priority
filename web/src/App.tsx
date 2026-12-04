import { type CSSProperties, FormEvent, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  ApiError,
  beginGuestSession,
  type GameLifecycle,
  type Guest,
  type PublicGameEvent,
  type Room,
  type SystemStatus,
  streamUrl,
  streamProtocols,
} from "./api";
import { ChoiceFormView } from "./ChoiceForm";
import { AdaptiveDecisionSurface, type DecisionPresentation } from "./AdaptiveDecisionSurface";
import { ExileCastChoice } from "./ExileCastChoice";
import { createPortal } from "react-dom";
import { useCompanionWindow } from "./useCompanionWindow";
import { useLoopPlayback } from "./useLoopPlayback";
import { inviteStorageKey, RoomView } from "./RoomView";
import { clearTriggerResponses, ContextualDecision, contextualDecisionAction } from "./ContextualDecision";
import { libraryLookOperation } from "./LibraryLookDecision";
import { BattlefieldAttackControls, useBattlefieldAttacks } from "./BattlefieldAttacks";
import { projectedChoiceCards, projectedLabels } from "./CardChoiceGrid";
import {
  castsWithNoTargets,
  choiceCompatibilityErrors,
  executableChoices,
  initialChoices,
} from "./choices";
import type { DecisionPacket, JsonValue, LegalAction } from "./generated/protocol";
import { asList, asRecord, cardName, CardInspector, CardTile, FloatingTablePreview } from "./CardSurface";
import { canFollowProjection, ingestPacket, type ProjectedView } from "./protocol";
import { PRIORITY_STOPS, type PriorityStop } from "./tableAutomation";
import { actionTitle, activationCostLabel, canMinimizeChoice, cardActionCost, choiceSubmitLabel, decisionDetail, decisionHeading, isCardDropAction, isRoutineCast, needsActivationConfirmation, orderedTableSeats, manaCostOptionLabels, publicEventSummary, visibleActionLabel } from "./tablePresentation";
import { AutomationControls, ManaHelp, ManaPoolStatus } from "./TableStatus";
import { CardSizeSlider, TableSettings } from "./TableSettings";
import { RewindControl } from "./RewindControl";
import { type OpenTableZone, ZoneBrowser, ZonePiles } from "./TableZones";
import { TurnStatus } from "./TurnStatus";
import { TurnClockControls, TurnClockReadout } from "./TurnClock";
import { PriorityControls } from "./PriorityControls";
import { PriorityActionMenu } from "./PriorityActionMenu";
import { TableResizeHandle } from "./TableResizeHandle";
import { useTablePriorityLoop } from "./useTablePriority";
import { attachedBattlefieldCards, PlayerBoard } from "./PlayerBoard";
import { StackPanel } from "./StackPanel";
import { projectedCardSeat, SeatLabel, tableSeat } from "./SeatLabel";
import { GameMenu, GameMenuQuickActions } from "./GameMenu";
import { DecisionBookmarkAction } from "./DecisionBookmarks";
import { MatchArtworkMenu, MatchArtworkProvider } from "./MatchArtwork";
import { SetupScreen } from "./SetupScreen";
import { RecentActivity } from "./RecentActivity";
import { projectedActivityEvents } from "./activityPresentation";
import { usePublicEventHistory } from "./usePublicEventHistory";
import { PinnedTableViewer, TableCardViewer, usePinnedTableViewer } from "./TableCardViewer";
import { projectedPublicEvents, TableMotion } from "./TableMotion";
import { Lobby, Welcome } from "./Lobby";
import type { SavedDeckSelection } from "./PlayLibrary";
import { handZoneOffers, type HandZoneOffer } from "./handZoneOffers";
import { HandRail, HandWidthDivider } from "./HandRail";
import { ManaText } from "./ManaText";
import { useDecisionInteraction } from "./useDecisionInteraction";
import { dismissInlineChoiceOnEscape, useStagedChoiceFocus } from "./useStagedChoiceFocus";
import type { ObservedTableAction } from "./useTableLoop";
import { LoopControls } from "./LoopControls";
import { DetectedLoopPrompt } from "./DetectedLoopPrompt";
import { useDetectedLoop } from "./useDetectedLoop";
import { PublicActionDraft, publicObjectSteps, stageTableObject, usesModeTargetDraft, type TableObjectSelection } from "./PublicActionDraft";
import { TargetArrowLayer, targetZones } from "./TargetArrowLayer";
import { arrowEndpoints, combatLinks, isEliminatedSeat } from "./combatPresentation";
import {
  DEFAULT_TABLE_PREFERENCES,
  MAX_HAND_PANEL_HEIGHT,
  MIN_HAND_PANEL_HEIGHT,
  effectiveCardScale,
  tableColorStyle,
  tablePreferenceStyle,
  type OpponentView,
  type RightRailPanel,
  type TablePreferences,
} from "./tablePreferences";
import { useTableDockClearance } from "./useTableDockClearance";
import { ReplayClipPanel } from "./ReplayClipPanel";
import { PostgameRecapControls } from "./PostgameRecap";
import { TableEmotes } from "./TableEmotes";
import { useAccountTableSettings } from "./useAccountTableSettings";
import { CodexSpeedControls } from "./CodexSpeedControls";
import { RoomSocialScope } from "./RoomSocial";
import { RoomPlayerInvites } from "./RoomSocialViews";
import { SpectatorBoardView, SpectatorDecisionStatus } from "./SpectatorView";
import { SpectatorAdmissionPanel } from "./SpectatorAdmission";
import { PlayerShareRequests, SpectatorSharedZones } from "./SpectatorShares";
import { collectTableCommands, TableCommandPalette } from "./TableCommandPalette";
import { SubmittedDeckViewer } from "./SubmittedDeckViewer";

import { clearLobbyRoute, parseLobbyRoute, restoreLobbyRouteAfterDiscord } from "./lobbyRoutes";

type Screen = "loading" | "setup" | "welcome" | "lobby" | "room" | "game";
type AccountTableSettings = ReturnType<typeof useAccountTableSettings>;
const noStackTargets: string[] = [];
const noCombatPriorityRefs: ReadonlySet<string> = new Set();

function AccountTableScope({ guestId, roomScope, roomEntryGeneration, children }: {
  guestId: string;
  roomScope: string;
  roomEntryGeneration: number;
  children: (settings: AccountTableSettings) => ReactNode;
}) {
  return children(useAccountTableSettings(guestId, roomScope, roomEntryGeneration));
}

function actionTone(action: LegalAction): string {
  const value = `${action.id} ${action.action} ${action.kind ?? ""}`.toLowerCase();
  if (value.includes("pass") || value.includes("decline") || value.includes("cancel")) return "quiet";
  if (value.includes("concede")) return "danger";
  return "primary";
}

function GameView({ gameId, guest, accountTable, system, onExit, onRoom }: {
  gameId: string; guest: Guest; system: SystemStatus | null; onExit: () => void;
  accountTable: AccountTableSettings;
  onRoom: (room: Room, invite?: string) => void;
}) {
  const [view, setView] = useState<ProjectedView | null>(null);
  const visibleCards = useMemo(() => view ? projectedChoiceCards(view) : new Map<string, JsonValue>(), [view]);
  const labels = useMemo(() => view ? projectedLabels(view) : new Map<string, string>(), [view]);
  const boardAttachments = useMemo(() => attachedBattlefieldCards(asRecord(view?.state.players)), [view?.state.players]);
  const viewRef = useRef<ProjectedView | null>(null);
  const ingestChain = useRef(Promise.resolve());
  const [connection, setConnection] = useState("CONNECTING");
  const [reconnectNonce, setReconnectNonce] = useState(0);
  const [reconnectAttempts, setReconnectAttempts] = useState(0);
  const [notice, setNotice] = useState("");
  const [actionChoices, setActionChoices] = useState<LegalAction[]>([]);
  const choosingLoyaltyAbility = actionChoices.every((action) =>
    action.action === "activate" && typeof asRecord(action.cost_summary as JsonValue | undefined).loyalty === "number",
  );
  const [minimizedChoice, setMinimizedChoice] = useState<string | null>(null);
  const { preferences: tablePreferences, updatePreferences: setTablePreferences,
    colors: tableColors, updateColors: setTableColors } = accountTable;
  const [compactBoards, setCompactBoards] = useState(() =>
    window.matchMedia("(max-height: 520px), (max-width: 650px)").matches);
  const [compactOwnBoard, setCompactOwnBoard] = useState(true);
  const [followedSeat, setFollowedSeat] = useState("");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [handManuallyCollapsed, setHandManuallyCollapsed] = useState(false);
  const [blockDraft, setBlockDraft] = useState<{ decision: string; blocks: JsonValue | undefined }>();
  const [activityCollapsed, setActivityCollapsed] = useState(false);
  const [activityFullscreen, setActivityFullscreen] = useState(false);
  const [detachedSeats, setDetachedSeats] = useState<string[]>([]);
  const [detachedStackFocus, setDetachedStackFocus] = useState("");
  const [detachedTraceStackId, setDetachedTraceStackId] = useState("");
  const [detachedInspectionRef, setDetachedInspectionRef] = useState("");
  const boardsWindow = useCompanionWindow("Null Priority opponent boards", "width=1200,height=850");
  const [inspectedCard, setInspectedCard] = useState<JsonValue | null>(null);
  const [choicePreview, setChoicePreview] = useState<{ decision: string; ref: string; anchor?: HTMLElement }>();
  const { pinned: keyboardPinnedCard, close: closeKeyboardPinnedCard } = usePinnedTableViewer(view, visibleCards, inspectedCard);
  const [focusedStackId, setFocusedStackId] = useState("");
  const [traceStackId, setTraceStackId] = useState("");
  const [stackMinimized, setStackMinimized] = useState(false);
  const [railOpen, setRailOpen] = useState(false);
  const [cardContext, setCardContext] = useState<JsonValue | null>(null);
  const [publicStage, setPublicStage] = useState("");
  const [zoneBrowser, setZoneBrowser] = useState<OpenTableZone | null>(null);
  const [pinnedCardRef, setPinnedCardRef] = useState<string | null>(null);
  const [lifecycle, setLifecycle] = useState<GameLifecycle | null>(null);
  const [dismissedLoopResult, setDismissedLoopResult] = useState<string | null>(null);
  const [stopReason, setStopReason] = useState("Pause for a table break");
  const [showInspection, setShowInspection] = useState(false);
  const rewindTimeline = lifecycle?.rewind?.timeline_id ?? undefined;
  const logHistory = usePublicEventHistory(gameId, activityFullscreen, rewindTimeline);
  const { refresh: refreshLogHistory } = logHistory;
  const [controlling, setControlling] = useState(false);
  const [preparingRematch, setPreparingRematch] = useState(false);
  const [leavingRoom, setLeavingRoom] = useState(false);
  const roomTransition = useRef(false);
  const [dragRelease, setDragRelease] = useState(0);
  const [bottomDockRef, shellStyle] = useTableDockClearance();
  const dockTurn = asRecord(view?.state.turn);
  const dockTurnKey = view ? `${gameId}/${dockTurn.seq}/${dockTurn.active}` : "";
  const [turnDock, setTurnDock] = useState({ key: "", hasHand: false });
  if (dockTurnKey && turnDock.key !== dockTurnKey) {
    const seat = view?.principal.split(":").at(-1) ?? "";
    const player = asRecord(asRecord(view?.state.players)[seat]);
    setTurnDock({ key: dockTurnKey, hasHand: asList(player.hand).length > 0 });
  }
  const choiceDialogRef = useRef<HTMLFormElement | null>(null);
  const actionPickerRef = useRef<HTMLElement | null>(null);
  const zoneDialogRef = useRef<HTMLElement | null>(null);
  const previewDialogRef = useRef<HTMLElement | null>(null);
  const activityDialogHost = useRef<HTMLElement | null>(null);
  const stackToggleRef = useRef<HTMLButtonElement | null>(null);
  const rewindToggleRef = useRef<HTMLButtonElement | null>(null);
  const draggedCardRef = useRef("");
  const dragOverOwnBattlefieldRef = useRef(false);
  const lastDroppedCardRef = useRef("");
  const cardDropHandlerRef = useRef<(cardRef: string) => void>(() => undefined);
  const loopObserver = useRef<((result: ObservedTableAction) => void) | null>(null);
  const manualMana = !tablePreferences.autoMana;
  const isSpectator = view?.principal === "spectator" || lifecycle?.spectator === true;
  const rewindSeat = !isSpectator ? tableSeat(lifecycle?.seat ?? view?.principal.split(":").at(-1)) : undefined;
  const rewindPaused = lifecycle?.status === "paused" && lifecycle.pause_reason?.label === "A rewind vote is open";
  const recoveringRewind = Boolean(rewindSeat && rewindPaused && (!lifecycle?.rewind || lifecycle.rewind.status === "freezing"));
  useEffect(() => {
    if (!recoveringRewind) return;
    const abort = new AbortController();
    let timer: number | undefined;
    async function refresh() {
      try {
        const { game } = await api.game(gameId, abort.signal);
        if (abort.signal.aborted) return;
        const rewind = game.rewind;
        if (game.seat === rewindSeat && rewind && rewind.status !== "freezing") {
          setLifecycle((current) => current?.game_id === gameId && current.status === "paused"
            && (!current.rewind || current.rewind.status === "freezing") ? { ...current, rewind } : current);
          return;
        }
      } catch {
        if (abort.signal.aborted) return;
      }
      timer = window.setTimeout(() => void refresh(), 2000);
    }
    void refresh();
    return () => { abort.abort(); window.clearTimeout(timer); };
  }, [gameId, recoveringRewind, rewindSeat]);
  const liveTable = !isSpectator && connection === "LIVE" && lifecycle?.status === "active";
  const detectedLoopSeat = view?.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : lifecycle?.seat ?? "";
  const detectedLoop = useDetectedLoop(gameId, liveTable, lifecycle?.loop_version);
  const detectedLoopHold = liveTable && Boolean(lifecycle?.loop_holds?.includes(detectedLoopSeat));
  const loopPending = liveTable && (lifecycle?.loop_pending === true || detectedLoop.blocking);
  const loopPlayback = useLoopPlayback(lifecycle?.loop_result);
  const liveDecision = liveTable && !loopPending && !loopPlayback;
  const loopResult = liveTable && !loopPending && lifecycle?.loop_result?.id !== dismissedLoopResult
    ? lifecycle?.loop_result : null;
  const {
    draft, openDraft, closeDraft, stageChoices, submitDraft, act, retry, lastMove,
    pendingRetry, submitting, awaitingProjection, parkedAction, parkDraft, resumeDraft,
    canResumeDraft, dismissParkedDraft,
  } = useDecisionInteraction({ view, gameId, timeline: rewindTimeline, enabled: liveDecision, onNotice: setNotice, actionObserver: loopObserver });
  const { stagedChoiceRef, focusCurrentChoice, focusOpenedChoice, restoreChoiceLauncher } =
    useStagedChoiceFocus(viewRef, activityDialogHost, Boolean(parkedAction));
  const selectedAction = draft?.action ?? null;
  const busyDeciding = submitting || Boolean(pendingRetry || selectedAction || parkedAction || actionChoices.length);
  const { loop, priorityAutomation } = useTablePriorityLoop({
    gameId, view, active: !isSpectator && lifecycle?.status === "active", online: connection === "LIVE",
    preferences: accountTable.ready ? tablePreferences : { ...tablePreferences, autoPass: false },
    busy: busyDeciding || !accountTable.ready || loopPending || Boolean(loopPlayback),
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
  const battlefieldAttacks = useBattlefieldAttacks(isSpectator ? null : view,
    liveDecision && !busyDeciding && !priorityAutomation.openingHoldsPending && loop.loop.kind !== "running", act);
  const choiceMinimized = Boolean(selectedAction && minimizedChoice === view?.decision?.id);
  const minimizeInsteadOfCancel = canMinimizeChoice(view?.decision);
  const currentChoiceDetail = view?.decision ? decisionDetail(view.decision) : "";
  const choiceValues = draft?.values ?? {};
  const stack = asList(view?.state.stack);
  const hasStack = stack.length > 0;
  const stackPositions = new Map(stack.map((item, index) => [String(asRecord(item).id), index + 1]));
  const publicSteps = view ? publicObjectSteps(selectedAction, view, choiceValues) : [];
  const currentStep = publicSteps.find((step) => step.id === publicStage) ?? publicSteps[0];
  const showPublicDraft = Boolean(currentStep) || usesModeTargetDraft(selectedAction, choiceValues);
  const showStagedForm = Boolean(selectedAction && !choiceMinimized && !showPublicDraft
    && (selectedAction.form || selectedAction.action === "cast" || needsActivationConfirmation(selectedAction)));
  const confirmConcession = showStagedForm && selectedAction?.action === "concede";
  const stackTargetStep = currentStep?.refs.some((ref) => stackPositions.has(ref)) ? currentStep.id : null;
  const compatibilityErrors = choiceCompatibilityErrors(selectedAction?.form, choiceValues);
  const commitBlocked = compatibilityErrors.length > 0;
  const choiceErrors = commitBlocked ? compatibilityErrors : draft?.errors ?? [];
  useEffect(() => {
    const query = window.matchMedia("(max-height: 520px), (max-width: 650px)");
    const update = () => setCompactBoards(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    const overOwnBattlefield = (target: EventTarget | null) =>
      target instanceof Element && Boolean(target.closest("[data-own-battlefield='true']"));
    const beginCardDrag = (target: EventTarget | null) => {
      if (!(target instanceof Element)) return;
      const card = target.closest<HTMLElement>("[data-card-ref][draggable='true']");
      if (card?.dataset.cardRef) {
        draggedCardRef.current = card.dataset.cardRef;
      }
    };
    const finishCardDrag = (overBattlefield: boolean) => {
      const ref = draggedCardRef.current;
      if (!ref) {
        dragOverOwnBattlefieldRef.current = false;
        return;
      }
      if (ref && overBattlefield) cardDropHandlerRef.current(ref);
      dragOverOwnBattlefieldRef.current = false;
      setDragRelease((value) => value + 1);
      window.setTimeout(() => { draggedCardRef.current = ""; }, 0);
    };
    const trackNativeDrag = (event: globalThis.DragEvent) => {
      beginCardDrag(event.target);
      dragOverOwnBattlefieldRef.current = overOwnBattlefield(event.target);
    };
    const finishNativeDrop = (event: globalThis.DragEvent) => {
      finishCardDrag(overOwnBattlefield(event.target));
    };
    const finishNativeDrag = () => {
      finishCardDrag(dragOverOwnBattlefieldRef.current);
    };
    const finishPointerDrag = (event: PointerEvent) => {
      const target = document.elementFromPoint(event.clientX, event.clientY);
      finishCardDrag(overOwnBattlefield(target));
    };
    const beginPointerDrag = (event: PointerEvent) => {
      if (event.button === 0) beginCardDrag(event.target);
    };
    window.addEventListener("pointerdown", beginPointerDrag);
    window.addEventListener("dragover", trackNativeDrag);
    window.addEventListener("drop", finishNativeDrop);
    window.addEventListener("dragend", finishNativeDrag);
    window.addEventListener("pointerup", finishPointerDrag);
    return () => {
      window.removeEventListener("pointerdown", beginPointerDrag);
      window.removeEventListener("dragover", trackNativeDrag);
      window.removeEventListener("drop", finishNativeDrop);
      window.removeEventListener("dragend", finishNativeDrag);
      window.removeEventListener("pointerup", finishPointerDrag);
    };
  }, []);

  useEffect(() => {
    let stopped = false;
    let receivedLifecycle = false;
    let socket: WebSocket | null = null;
    let terminal = false;
    let retry = 250;
    let timer = 0;
    function connect() {
      if (stopped) return;
      setConnection("CONNECTING");
      const stream = new WebSocket(streamUrl(gameId), streamProtocols());
      let streamView: ProjectedView | null = null;
      socket = stream;
      stream.onopen = () => { if (!stopped && socket === stream) setConnection("SYNCING"); };
      stream.onmessage = (event) => {
        if (stopped || socket !== stream) return;
        let message: {
          type: string;
          packet?: DecisionPacket;
          token_art?: Record<string, string>;
          game?: GameLifecycle;
          message?: string;
          code?: string;
        };
        try {
          message = JSON.parse(String(event.data));
          if (!message || typeof message.type !== "string") throw new Error("Invalid stream message");
        } catch {
          setNotice("The table stream was interrupted. Reconnecting…");
          stream.close();
          return;
        }
        if (message.type === "terminal") {
          terminal = true;
          setConnection("STOPPED");
          setNotice(message.message ?? "This game connection is no longer available.");
          if (message.code === "game_access_lost") {
            viewRef.current = null;
            setView(null);
            setLifecycle(null);
                setActivityFullscreen(false);
          }
          stream.close();
          return;
        }
        if (message.type === "spectator_delay_waiting") {
          setConnection("DELAYED_WAITING");
          setNotice("");
          return;
        }
        if (message.game) {
          receivedLifecycle = true;
          setLifecycle(message.game);
        }
        if (message.type !== "projection" || !message.packet) return;
        ingestChain.current = ingestChain.current
          .then(async () => {
            if (stopped || socket !== stream || stream.readyState !== WebSocket.OPEN) return;
            const next = await ingestPacket(streamView, message.packet!, message.token_art);
            if (stopped || socket !== stream || stream.readyState !== WebSocket.OPEN) return;
            if (!canFollowProjection(viewRef.current, next)) {
              throw new Error("The reconnected projection belongs to another player.");
            }
            if (viewRef.current && viewRef.current.principal !== next.principal) {
              setInspectedCard(null);
              setPinnedCardRef(null);
              setZoneBrowser(null);
              setCardContext(null);
            }
            const refreshEvents = !streamView || next.state.event !== streamView.state.event;
            if (!streamView) {
              retry = 250;
              setReconnectAttempts(0);
            }
            streamView = next;
            viewRef.current = next;
            setView(next);
            setConnection("LIVE");
            if (refreshEvents) refreshLogHistory();
          })
          .catch((error) => {
            if (stopped || socket !== stream) return;
            setNotice(error instanceof Error ? error.message : String(error));
            stream.close();
          });
      };
      stream.onclose = () => {
        if (stopped || terminal || socket !== stream) return;
        setConnection("RECONNECTING");
        setReconnectAttempts((value) => value + 1);
        timer = window.setTimeout(connect, retry);
        retry = Math.min(retry * 2, 5000);
      };
    }
    api.game(gameId)
      .then((result) => {
        if (!stopped && !receivedLifecycle) setLifecycle(result.game);
      })
      .catch((caught) => {
        if (stopped) return;
        if (caught instanceof ApiError && caught.status === 425) {
          if (!viewRef.current) setConnection("DELAYED_WAITING");
          return;
        }
        setNotice(caught instanceof Error ? caught.message : String(caught));
      });
    connect();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      socket?.close();
      viewRef.current = null;
    };
  }, [gameId, reconnectNonce, refreshLogHistory]);

  useEffect(() => {
    setActionChoices([]);
    setCardContext(null);
  }, [view?.decision?.id]);
  useEffect(() => setFocusedStackId(""), [view?.viewRevision]);
  useEffect(() => {
    if (!hasStack || stackTargetStep) setStackMinimized(false);
  }, [hasStack, selectedAction?.id, stackTargetStep]);

  useEffect(() => {
    if (activityFullscreen || (!confirmConcession && actionChoices.length === 0 && !zoneBrowser && !pinnedCardRef)) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusFrame = window.requestAnimationFrame(() => {
      const dialog = choiceDialogRef.current ?? actionPickerRef.current ?? zoneDialogRef.current ?? previewDialogRef.current;
      dialog?.querySelector<HTMLElement>("input:not(:disabled), select:not(:disabled), button:not(:disabled)")?.focus({ preventScroll: true });
    });
    function keydown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        if (pinnedCardRef) {
          setPinnedCardRef(null);
          return;
        }
        if (zoneBrowser) {
          setZoneBrowser(null);
          return;
        }
        dismissChoice();
        setActionChoices([]);
        return;
      }
      const dialog = choiceDialogRef.current ?? actionPickerRef.current ?? zoneDialogRef.current ?? previewDialogRef.current;
      if (event.key !== "Tab" || !dialog) return;
      const controls = [...dialog.querySelectorAll<HTMLElement>("input:not(:disabled), select:not(:disabled), textarea:not(:disabled), button:not(:disabled), [tabindex]:not([tabindex='-1'])")];
      if (!controls.length) return;
      const first = controls[0];
      const last = controls.at(-1)!;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", keydown);
    return () => {
      window.cancelAnimationFrame(focusFrame);
      document.removeEventListener("keydown", keydown);
      document.body.style.overflow = oldOverflow;
      previous?.focus({ preventScroll: true });
    };
  }, [confirmConcession, actionChoices, view?.decision?.id, zoneBrowser, pinnedCardRef, activityFullscreen]);

  async function stopMatch() {
    setControlling(true);
    try {
      const result = await api.stop(gameId, stopReason.trim());
      setLifecycle(result.game);
      setNotice("Match stopped. The authoritative record is saved and resumable.");
    } catch (caught) {
      setNotice(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setControlling(false);
    }
  }

  const codexPause = lifecycle?.pause_reason?.kind === "codex_pilot" || lifecycle?.pause_reason?.kind === "codex_call_budget";
  async function resumeMatch() {
    setControlling(true);
    try {
      const result = await api.resume(gameId);
      setLifecycle(result.game);
      setNotice(codexPause
        ? "Match resumed from the saved decision. Codex seats will use fresh chats."
        : "Match resumed from the preserved decision boundary.");
    } catch (caught) {
      setNotice(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setControlling(false);
    }
  }

  async function playAgain() {
    if (roomTransition.current) return;
    roomTransition.current = true;
    setPreparingRematch(true);
    try {
      const result = await api.rematch(gameId);
      onRoom(result.room, result.invite_code);
    } catch (caught) {
      roomTransition.current = false;
      setNotice(caught instanceof Error ? caught.message : "Couldn't open the next table.");
    } finally {
      setPreparingRematch(false);
    }
  }

  async function leaveGameRoom() {
    if (roomTransition.current) return;
    roomTransition.current = true;
    setLeavingRoom(true);
    try {
      await api.leaveGameRoom(gameId);
      onExit();
    } catch (caught) {
      roomTransition.current = false;
      setNotice(caught instanceof Error ? caught.message : "Couldn't leave the room.");
    } finally {
      setLeavingRoom(false);
    }
  }

  function returnToPractice() {
    window.location.hash = "/practice";
    onExit();
  }

  useEffect(() => {
    if (lifecycle?.status !== "complete" || !lifecycle.seat || lifecycle.practice || leavingRoom || preparingRematch) return;
    const controller = new AbortController();
    let timer: number | undefined;
    async function checkNextRoom() {
      if (document.visibilityState !== "hidden" && !roomTransition.current) {
        try {
          const { room } = await api.rematchRoom(gameId, controller.signal);
          if (room && !controller.signal.aborted && !roomTransition.current) {
            roomTransition.current = true;
            onRoom(room);
            return;
          }
        } catch {
          // The current table stays available if a lobby lookup fails.
        }
      }
      if (!controller.signal.aborted) timer = window.setTimeout(() => void checkNextRoom(), 2500);
    }
    void checkNextRoom();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [gameId, lifecycle?.status, lifecycle?.seat, lifecycle?.practice, leavingRoom, preparingRematch, onRoom]);

  function chooseAction(action: LegalAction, opener?: HTMLElement) {
    setActionChoices([]);
    setMinimizedChoice(null);
    setCardContext(null);
    setPublicStage("");
    if (action.action === "pass" || isRoutineCast(action) || (!action.form && !needsActivationConfirmation(action))) {
      const choices = action.action === "cast" && action.form
        ? executableChoices(action.form, initialChoices(action.form)) : {};
      if (act(action, choices) && action.action === "pass") priorityAutomation.acknowledgeManualPass();
      return false;
    }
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

  function chooseCardAction(actions: LegalAction[], card?: JsonValue, opener?: HTMLElement) {
    if (card) setInspectedCard(card);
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

  function projectedUnavailableMessage(ref: string): string {
    const projectedState = asRecord(viewRef.current?.state);
    const explanations = asRecord(projectedState.action_explanations);
    const explanation = asRecord(explanations[ref]);
    return typeof explanation.message === "string"
      ? explanation.message
      : "No server-authorized action is available for this card in the current decision window.";
  }

  function handleCardDrop(ref: string) {
    if (lastDroppedCardRef.current === ref) return;
    lastDroppedCardRef.current = ref;
    window.setTimeout(() => {
      if (lastDroppedCardRef.current === ref) lastDroppedCardRef.current = "";
    }, 250);
    draggedCardRef.current = "";
    const actions = actionsForCard(ref).filter(isCardDropAction);
    if (!actions.length) {
      setNotice(projectedUnavailableMessage(ref));
      return;
    }
    chooseCardAction(actions);
  }
  cardDropHandlerRef.current = handleCardDrop;
  function setTablePreference<K extends keyof TablePreferences>(
    key: K,
    value: TablePreferences[K],
  ) {
    if (key === "autoPass") priorityAutomation.resetYield();
    setTablePreferences((current) => ({ ...current, [key]: value }));
  }

  function togglePriorityStop(stop: PriorityStop) {
    const selected = new Set(tablePreferences.priorityStops);
    if (selected.has(stop)) selected.delete(stop);
    else selected.add(stop);
    setTablePreference("priorityStops", PRIORITY_STOPS.filter(({ id }) => selected.has(id)).map(({ id }) => id));
  }

  const handWidthKey = "null-priority:hand-width-manual:" + guest.guest_id;
  const [manualHandWidth, setManualHandWidth] = useState(() => {
    try { return localStorage.getItem(handWidthKey) === "true"; } catch { return false; }
  });

  function resizeHandWidth(width: number) {
    setManualHandWidth(true);
    try { localStorage.setItem(handWidthKey, "true"); } catch { /* Browser storage can be unavailable. */ }
    setTablePreference("handWidth", width);
  }

  function toggleHandWidthFit() {
    if (!manualHandWidth) {
      resizeHandWidth(76);
      return;
    }
    setManualHandWidth(false);
    try { localStorage.removeItem(handWidthKey); } catch { /* Browser storage can be unavailable. */ }
    setTablePreference("handWidth", 76);
  }

  function resetTablePreferences() {
    setManualHandWidth(false);
    try { localStorage.removeItem(handWidthKey); } catch { /* Browser storage can be unavailable. */ }
    priorityAutomation.resetYield();
    setHandManuallyCollapsed(false);
    setTablePreferences((current) => ({
      ...DEFAULT_TABLE_PREFERENCES,
      rightRailOrder: [...DEFAULT_TABLE_PREFERENCES.rightRailOrder],
      laptopLayout: current.laptopLayout,
      phoneLayout: current.phoneLayout,
      spectatorLayout: current.spectatorLayout,
    }));
  }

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
  if (!view || (isSpectator && view.principal !== "spectator")) {
    if (connection === "STOPPED") return <main className="loading-screen">
      <div className="error-banner" role="alert">{notice || "This match is unavailable."}</div>
      <button type="button" onClick={onExit}>Return to lobby</button>
    </main>;
    if (connection === "DELAYED_WAITING") return <main className="loading-screen">
      <div className="spinner" /><p role="status">Waiting for the delayed spectator view.</p>
      <button type="button" onClick={onExit}>Return to lobby</button>
    </main>;
    return <main className="loading-screen"><div className="spinner" /><p>Opening your projected table…</p>{notice && <div className="error-banner">{notice}</div>}</main>;
  }
  const currentView = view;
  const state = view.state;
  const game = asRecord(state.game);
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
  const ownCommand = asList(ownPlayer.cmd);
  const zoneOffers = !isSpectator && connection === "LIVE" && lifecycle?.status === "active"
    ? handZoneOffers(view) : new Map<string, HandZoneOffer>();
  const choiceRef = choicePreview?.decision === view.decision?.id ? choicePreview?.ref : undefined;
  const choiceCard = choiceRef
    ? visibleCards.get(choiceRef) ?? stack.find((item) => asRecord(item).id === choiceRef)
    : undefined;
  const inspectionRef = asRecord(inspectedCard ?? undefined).id;
  const activityInspection = asRecord(inspectedCard ?? undefined).activity === true ? inspectedCard : null;
  const inspectionTarget = choiceCard ?? activityInspection ?? (typeof inspectionRef === "string"
    ? stack.find((item) => asRecord(item).id === inspectionRef) ?? visibleCards.get(inspectionRef)
    : undefined) ?? hand[0] ?? null;
  const pinnedCard = pinnedCardRef
    ? stack.find((item) => asRecord(item).id === pinnedCardRef) ?? visibleCards.get(pinnedCardRef)
      ?? (pinnedCardRef === inspectionRef ? activityInspection : null)
    : null;
  const inspectionSeat = pinnedCard ? projectedCardSeat(view, pinnedCard) : undefined;
  const pinInspector = (value: JsonValue | null) => {
    const ref = asRecord(value).id;
    if (typeof ref === "string" && ref) setPinnedCardRef(ref);
  };
  const decisionSeat = tableSeat(view.decision?.actor) ?? tableSeat(ownSeat);
  const compactInspector = inspectionTarget && <button type="button" className="mobile-inspector-trigger link-button"
    aria-label={`View ${cardName(inspectionTarget)}`} onClick={() => pinInspector(inspectionTarget)}>Inspect</button>;
  const showRail = Boolean(stackTargetStep) || (hasStack ? !stackMinimized : railOpen);
  const selectedTraceItem = showRail ? stack.find((item) => asRecord(item).id === traceStackId) : undefined;
  const focusedStackItem = showRail ? stack.find((item) => asRecord(item).id === focusedStackId) : undefined;
  const defaultStackSource = stack[0];
  const tracedStackItem = asRecord(showRail ? selectedTraceItem ?? focusedStackItem ?? defaultStackSource : undefined);
  const traceOrigin = asRecord(asRecord(asRecord(selectedTraceItem).trace).source).ref;
  const stackSource = String(tracedStackItem.id ?? "");
  const stackTargets = tracedStackItem.targets
    ? asList(tracedStackItem.targets).map(String) : noStackTargets;
  const stackCountLabel = `${stack.length} ${stack.length === 1 ? "item" : "items"}`;
  const labelFor = (ref: string) => {
    const name = labels.get(ref) ?? "Unavailable object";
    const position = stackPositions.get(ref);
    return position && stack.length > 1 ? `${name} · Stack #${position}` : name;
  };
  const describeEvent = (event: PublicGameEvent) => publicEventSummary(event, (ref) => labels.get(ref));
  const latestPublicEvent = logHistory.events[0] ?? projectedPublicEvents(currentView).at(-1);
  const logStartLabel = lifecycle?.spectator_delay_seconds ? "Oldest released event" : "Beginning of game";
  const legalActions = (isSpectator ? [] : view.decision?.legal_actions ?? []).map((action) => {
    if (action.action !== "undo_mana" || typeof action.source !== "string") return action;
    const source = labels.get(action.source);
    return { ...action, label: source ? `Undo mana from ${source}` : "Undo mana" };
  });
  const cardActions = legalActions.filter((action) =>
    typeof (action.card ?? action.source) === "string",
  );
  const manaActions = legalActions.filter((action) =>
    action.action === "activate" && action.mana_ability === true,
  );
  const manaUndoActions = legalActions.filter((action) =>
    action.action === "undo_mana",
  );
  const handActionIds = new Set(handManuallyCollapsed ? [] : Array.from(zoneOffers.values())
    .filter((offer) => offer.zone !== "cmd").flatMap((offer) => offer.actions.map((action) => action.id)));
  const displayActions = legalActions.filter((action) =>
    action.action !== "concede" && !handActionIds.has(action.id) && (action.mana_ability !== true || manualMana),
  );
  const concedeAction = legalActions.find((action) => action.action === "concede");
  const optionalActivations = legalActions.filter((action) => action.action === "activate" && action.mana_ability !== true);
  const contextualAction = contextualDecisionAction(view);
  const separateLibraryLook = contextualAction?.form && libraryLookOperation(view.decision?.ctx.operation, contextualAction.form);
  const exileCastChoice = view.decision?.kind === "selection.exile_cast" && displayActions.length === 2
    && displayActions.some(({ id }) => id === "cast") && displayActions.some(({ id }) => id === "decline");
  const reviewCurrentChoice = Boolean(selectedAction || parkedAction || battlefieldAttacks || contextualAction || exileCastChoice);
  const actionDisabled = submitting || Boolean(pendingRetry) || priorityAutomation.openingHoldsPending || loop.loop.kind === "running"
    || !liveDecision;
  const draftSource = showPublicDraft && selectedAction ? String(selectedAction.card ?? selectedAction.source ?? "") : "";
  const draftTargets = publicSteps.flatMap((step) => step.group ? step.selected : []);
  const targetLimitReached = currentStep?.maximum === 0 || (currentStep?.group
    && (currentStep.maximumFromX || currentStep.minimum === 0) && currentStep.maximum > 1
    && currentStep.selected.length >= currentStep.maximum);
  const publicSelection: TableObjectSelection | null = !isSpectator && currentStep ? {
    refs: targetLimitReached ? currentStep.selected : currentStep.refs,
    selected: currentStep.selected,
    select(ref) {
      if (actionDisabled) return;
      stageChoices(stageTableObject(currentStep, ref, choiceValues));
      if (currentStep.maximum === 1 && !currentStep.selected.includes(ref)) {
        const next = publicSteps[publicSteps.indexOf(currentStep) + 1];
        if (next && next.selected.length < next.minimum) setPublicStage(next.id);
      }
    },
  } : null;
  const actionsForCard = (ref: string) => zoneOffers.get(ref)?.actions ?? cardActions.filter((action) =>
    String(action.card ?? action.source ?? "") === ref
    && (action.mana_ability !== true || manualMana),
  );
  const dropEnabled = !showPublicDraft && !isSpectator && [...hand, ...ownCommand, ...Array.from(zoneOffers.values(), (offer) => offer.card)].some((card) =>
    actionsForCard(String(asRecord(card).id ?? "")).some(isCardDropAction),
  );
  const activeSeat = String(turn.active ?? "");
  const prioritySeat = String(turn.priority ?? "");
  const actionWindow = { activeSeat, ownSeat, phase: String(turn.phase ?? ""), stackDepth: stack.length };
  const selectedCardRef = draftSource || String(asRecord(cardContext ?? undefined).id ?? "");
  const contextualActions = selectedCardRef ? actionsForCard(selectedCardRef) : [];
  const actionExplanations = asRecord(state.action_explanations);
  const selectedExplanation = asRecord(actionExplanations[selectedCardRef]);
  const handCollapsed = handManuallyCollapsed || (
    tablePreferences.handAutoCollapse && hand.length === 0 && zoneOffers.size === 0
  );
  const orderedPlayers = orderedTableSeats(Object.keys(players), ownSeat)
    .map((seat) => [seat, players[seat]] as const);
  const boardPlayer = (seat: string, player: JsonValue) => {
    const life = loopPlayback?.lives.get(seat);
    const mill = loopPlayback?.millProgress;
    const board = asRecord(player);
    if (life === undefined && !loopPlayback?.hiddenTokens.size && mill?.seat !== seat) return board;
    return { ...board,
      ...(life === undefined ? {} : { life, in: life > 0 }),
      ...(loopPlayback?.hiddenTokens.size ? {
        bf: asList(board.bf).filter((card) => !loopPlayback.hiddenTokens.has(String(asRecord(card).id))),
      } : {}),
      ...(mill?.seat === seat ? {
        lib_n: mill.library,
        gy_n: mill.graveyard,
        gy: asList(board.gy).filter((card) => !mill.hidden.has(String(asRecord(card).id))),
        ...(mill.hidden.size ? { known_top: [] } : {}),
      } : {}),
    };
  };
  const activeBoards = orderedPlayers.filter(([seat, player]) => !isEliminatedSeat(boardPlayer(seat, player)));
  const spectatorSeat = isSpectator && activeBoards.some(([seat]) => seat === followedSeat) ? followedSeat : "";
  const opponents = activeBoards.filter(([seat]) => seat !== ownSeat);
  const ownEliminated = Boolean(ownSeat && isEliminatedSeat(players[ownSeat]));
  const opponentView = opponents.some(([seat]) => seat === tablePreferences.opponentView)
    ? tablePreferences.opponentView : "all";
  const showOwnOnly = !isSpectator && compactBoards && compactOwnBoard && !ownEliminated;
  const showOpponentsOnly = !isSpectator && compactBoards && (!compactOwnBoard || ownEliminated);
  const detached = new Set(boardsWindow.host ? detachedSeats : []);
  const mainOpponents = opponents.filter(([seat]) => !detached.has(seat));
  const showOpponentControls = !isSpectator && (opponents.length > 1 || compactBoards || mainOpponents.length > 0);
  const visibleOpponents = mainOpponents.filter(([seat]) => opponentView === "all" || opponentView === seat);
  const mainOpponentWidths = (visibleOpponents.length ? visibleOpponents : mainOpponents).map(([seat]) =>
    `minmax(0, ${(tablePreferences.opponentWidths[tableSeat(seat)!] ?? 100) * (seat === activeSeat ? 1.45 : 1)}fr)`);
  const opponentStyle = mainOpponentWidths.length ? { "--opponent-columns": mainOpponentWidths.join(" ") } as CSSProperties : undefined;
  const tableSizeControl = <CardSizeSlider label="Table card size" value={tablePreferences.cardScale}
    onChange={(next) => setTablePreference("cardScale", next)} />;
  const singleOpponent = !isSpectator && (mainOpponents.length <= 1 || visibleOpponents.length === 1);
  const isBoardHidden = (seat: string) => {
    if (isSpectator) return Boolean(spectatorSeat && seat !== spectatorSeat);
    if (seat === ownSeat) return showOpponentsOnly && mainOpponents.length > 0;
    return detached.has(seat) || showOwnOnly || (visibleOpponents.length > 0 && !visibleOpponents.some(([id]) => id === seat));
  };
  function selectOpponent(next: OpponentView) {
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
  const combatArrows = combatLinks(combat, battlefieldAttacks?.staged, stagedBlocks)
    .filter(({ from, to }) => combatObjects.has(from) && (combatObjects.has(to) || tableSeat(to)));
  const attackAim = battlefieldAttacks?.enabled && battlefieldAttacks.source ? {
    source: battlefieldAttacks.source,
    destinations: battlefieldAttacks.targets.filter(battlefieldAttacks.canChooseTarget),
  } : undefined;
  const combatPriorityRefs = combatArrows.length || attackAim
    ? new Set([...combatArrows.flatMap(({ from, to }) => [from, to]), ...(attackAim ? [attackAim.source] : [])])
    : noCombatPriorityRefs;
  const zones = targetZones(view);
  const detachedTraceItem = stack.find((item) => asRecord(item).id === detachedTraceStackId);
  const detachedStack = asRecord(detachedTraceItem
    ?? stack.find((item) => asRecord(item).id === detachedStackFocus) ?? defaultStackSource);
  const detachedTraceOrigin = asRecord(asRecord(asRecord(detachedTraceItem).trace).source).ref;
  const detachedTargets = asList(detachedStack.targets).map(String);
  const detachedCards = opponents.filter(([seat]) => detached.has(seat)).flatMap(([, player]) => {
    const projected = asRecord(player);
    return [...asList(projected.bf), ...asList(projected.cmd)];
  });
  const detachedInspection = [...detachedCards, ...stack].find((card) => asRecord(card).id === detachedInspectionRef) ?? null;
  const inspectDetached = (card: JsonValue) => setDetachedInspectionRef(String(asRecord(card).id ?? ""));
  const colorStyle = tableColorStyle(tableColors);
  const tableStyle = { ...shellStyle, ...tablePreferenceStyle(tablePreferences), ...colorStyle };
  const turnPresentation = {
    turnSequence: Number(turn.seq ?? 0),
    personalTurn: Number(turn.number ?? 0),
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
      return <RecentActivity key={panel} events={events} history={activityFullscreen ? { ...logHistory, startLabel: logStartLabel } : undefined}
        cards={visibleCards} describeEvent={describeEvent} seatTurns={players} latestTurn={Number(turn.seq)}
        onInspect={(card, wasPublic) => setInspectedCard(wasPublic ? { ...asRecord(card), activity: true } : card)}
        collapsed={activityCollapsed}
        onToggle={() => setActivityCollapsed((value) => !value)}
        showPanel={tablePreferences.activityVisible} fullScreen={activityFullscreen}
        onFullScreenChange={setActivityFullscreen} dialogHost={activityDialogHost.current}
        stack={activityFullscreen && hasStack ? renderStack(true) : undefined} />;
    }
    return <TableCardViewer key={panel} value={inspectionTarget} view={currentView} collapsed={tablePreferences.inspectorCollapsed && !choiceCard}
      onToggle={() => setTablePreference("inspectorCollapsed", !tablePreferences.inspectorCollapsed)}
      onExpand={() => pinInspector(inspectionTarget)} />;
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

  const paletteBlocked = Boolean(activityFullscreen || zoneBrowser || pinnedCardRef || actionChoices.length
    || confirmConcession || separateLibraryLook);
  const toolbar = (
    <div className="table-header-tools">
      <div className="connection-group">
        <span className={`connection ${connection.toLowerCase()}`} />
        <span className="connection-label" data-testid="connection-label">{connection === "LIVE" ? "Connected"
          : connection === "SYNCING" ? "Syncing table" : connection === "RECONNECTING" ? "Reconnecting"
            : connection === "STOPPED" ? "Connection ended" : "Connecting"}</span>
        {connection !== "LIVE" && connection !== "STOPPED" && <button type="button" className="link-button" onClick={() => setReconnectNonce((value) => value + 1)}>Retry now</button>}
        {connection === "STOPPED" && <button type="button" className="link-button" onClick={onExit}>Return to lobby</button>}
      </div>
      <div className="game-status-line">
        {!isTerminal && (!isSpectator || lifecycle?.seat) && <div className="routine-table-actions" aria-label="Match controls">
          {!isSpectator && <AutomationControls autoPass={tablePreferences.autoPass} autoMana={tablePreferences.autoMana}
            onAutoPass={() => setTablePreference("autoPass", !tablePreferences.autoPass)}
            onAutoMana={() => setTablePreference("autoMana", !tablePreferences.autoMana)} />}
          {rewindSeat && <RewindControl gameId={gameId} seat={rewindSeat}
            revision={view.viewRevision} proposal={lifecycle?.rewind} opener={rewindToggleRef} recovering={recoveringRewind} />}
        </div>}
        <span data-testid="game-status" className={`game-status ${lifecycle?.status ?? "loading"}`}>
          {statusLabel}
        </span>
        {lifecycle?.turn_clock && <TurnClockReadout clock={lifecycle.turn_clock} />}
        {isSpectator && lifecycle?.spectator_delay_seconds &&
          <span className="game-status" data-testid="spectator-delay-indicator">Delayed view · {lifecycle.spectator_delay_seconds}s</span>}
        {connection === "LIVE" && waitingCodexSeats.length > 0 && <span className="codex-seat-wait" role="status">
          Waiting for Codex {waitingCodexSeats.length === 1 ? "seat" : "seats"} {waitingCodexSeats.map(({ seat }) => seat).join(", ")}
        </span>}
        <TableCommandPalette getCommands={tableCommands} open={paletteOpen} onOpenChange={setPaletteOpen} blocked={paletteBlocked} />
        <TableEmotes key={gameId} gameId={gameId} viewerId={guest.guest_id}
          active={connection === "LIVE" && (lifecycle?.status === "active" || lifecycle?.status === "paused")}
          seat={isSpectator ? undefined : lifecycle?.seat ?? undefined} seats={orderedPlayers.map(([seat]) => seat)} />
        <GameMenu system={system} lifecycle={lifecycle} decision={view.decision?.kind} move={lastMove}
          disabled={actionDisabled} onConcede={concedeAction ? () => chooseAction(concedeAction) : undefined}
          quick={<GameMenuQuickActions showInspection={showInspection} onInspect={() => setShowInspection((value) => !value)}
            onLog={() => setActivityFullscreen(true)} />}
          settings={<>
          {accountTable.problem && <button type="button" className="link-button" onClick={accountTable.retry}>
            Retry syncing table settings
          </button>}
          <TableSettings ownerName={guest.display_name} value={tablePreferences} colors={tableColors} onChange={setTablePreference}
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
            gameId={gameId} turnSequence={lifecycle.turn_sequence} clock={lifecycle.turn_clock} />}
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
    if (typeof ref === "string" && currentView.decision) setChoicePreview({ decision: currentView.decision.id, ref, anchor });
    setInspectedCard(card);
  }

  function clearChoicePreview() {
    setChoicePreview(undefined);
  }

  function renderStagedChoice(presentation?: DecisionPresentation) {
    if (!selectedAction || !showStagedForm) return null;
    const sourceRef = String(selectedAction.card ?? selectedAction.source ?? "");
    const sourceCard = visibleCards.get(sourceRef);
    const heading = minimizeInsteadOfCancel && currentView.decision
      ? decisionHeading(currentView.decision) : actionTitle(selectedAction);
    return <form ref={presentation ? stagedChoiceRef : choiceDialogRef}
      className={presentation ? "choice-dialog adaptive-staged-choice" : "choice-dialog"}
      data-seat={decisionSeat} role={presentation ? undefined : "dialog"} aria-modal={presentation ? undefined : true}
      aria-labelledby="choice-dialog-title" aria-describedby="choice-dialog-description"
      data-testid="choice-dialog" onSubmit={submitChoice}
      onKeyDown={presentation?.expanded === false ? (event) => dismissInlineChoiceOnEscape(event, dismissChoice) : undefined}>
      <header>
        <div>
          <SeatLabel seat={decisionSeat} />
          <h2 id="choice-dialog-title">{sourceCard ? <button type="button" className="choice-title-card"
            onMouseEnter={(event) => inspectChoice(sourceCard, event.currentTarget)}
            onFocus={(event) => inspectChoice(sourceCard, event.currentTarget)}
            onMouseLeave={clearChoicePreview} onBlur={clearChoicePreview}
            onClick={() => { if (presentation?.expanded) presentation.toggle(); pinInspector(sourceCard); }}>{heading}</button> : heading}</h2>
          <p id="choice-dialog-description">{selectedAction.action === "activate" ? <ManaText text={activationCostLabel(selectedAction)} />
            : selectedAction.action === "concede" ? "Leave as a player and stay to watch the table."
              : selectedAction.action === "cast" ? <ManaText text={cardActionCost([selectedAction]) || "Review the spell’s choices."} />
                : currentChoiceDetail || String(currentView.decision?.ctx.prompt ?? "")}</p>
        </div>
        <button
          type="button"
          className="secondary-button"
          data-testid="cancel-choice"
          onClick={dismissChoice}
        >{minimizeInsteadOfCancel ? "Minimize choice" : "Cancel"}</button>
      </header>
      <div className="adaptive-choice-body">
        {selectedAction.form && selectedAction.action !== "concede" && (
          <ChoiceFormView
            form={selectedAction.form}
            values={choiceValues}
            onChange={stageChoices}
            labelFor={labelFor}
            view={currentView}
            onInspect={inspectChoice}
            onEndInspection={clearChoicePreview}
            costLabels={manaCostOptionLabels(selectedAction)}
          />
        )}
        {choiceErrors.length > 0 && (
          <ul className="choice-errors" data-testid="choice-errors" role="alert">
            {choiceErrors.map((error) => <li key={error}>{error}</li>)}
          </ul>
        )}
      </div>
      <div className="choice-submit-row">
        {presentation && <button type="button" className="secondary-button expand-decision" onClick={presentation.toggle}>
          {presentation.expanded ? "Return to table" : "Expand choice"}
        </button>}
        {selectedAction.action === "cast" && !manualMana && (
          <button type="button" className="secondary-button" onClick={startManualPayment}>Use manual mana</button>
        )}
        <button type="submit" data-testid="submit-choice" disabled={submitting || connection !== "LIVE" || commitBlocked}>
          {!submitting && selectedAction.action === "cast" && selectedAction.form
            && castsWithNoTargets(selectedAction.form, choiceValues)
            ? "Cast with no targets"
            : choiceSubmitLabel(selectedAction, manualMana, submitting, choiceValues.mana_pool_payment)}
        </button>
      </div>
    </form>;
  }

  return (
    <MatchArtworkProvider gameId={gameId} view={view}>
      <main
      className={`game-shell${isSpectator ? " spectator-table" : ""} density-${tablePreferences.boardDensity}`}
      ref={activityDialogHost}
      data-game-id={String(game.id ?? gameId)}
      data-custom-colors={colorStyle ? "true" : undefined}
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
      {isSpectator && <div className="watch-mode-banner" data-testid="watch-mode"><strong>WATCH MODE</strong><span>Public table and game log · no player controls</span></div>}
      {!isSpectator && !isTerminal && <a className="skip-link" href="#decision-tray">Skip to current actions</a>}
      <header className="game-topbar">
        {isTerminal ? toolbar : <TurnStatus value={turnPresentation} compact={tablePreferences.compactPhaseRail}
          priorityStops={tablePreferences.priorityStops} onPriorityStop={isSpectator ? undefined : togglePriorityStop} holding={priorityAutomation.held}
          onAdvanceToFirstMain={!isSpectator && lifecycle?.status === "active" && priorityAutomation.canAdvanceToFirstMain
            ? priorityAutomation.advanceToFirstMain : undefined} toolbar={toolbar} />}
      </header>
      {connection !== "LIVE" && (
        <div className="connection-banner" role="status">
          <div><strong>{connection === "STOPPED" ? "Connection closed" : "Restoring your table"}</strong><span>{connection === "STOPPED" ? "Open the game again from Home." : "Wait for the table to sync before sending a move."}</span></div>
          <span>Attempt {Math.max(1, reconnectAttempts)}</span>
        </div>
      )}

      {showInspection && lifecycle && (
        <section className="inspection-panel" data-testid="game-inspection">
          <h2>Match record</h2>
          <dl>
            <div><dt>Status</dt><dd>{statusLabel}</dd></div>
            <div><dt>Revision</dt><dd>{lifecycle.state_revision}</dd></div>
            <div><dt>Commands</dt><dd>{lifecycle.commands}</dd></div>
            <div><dt>Decisions</dt><dd>{lifecycle.decisions}</dd></div>
            <div><dt>Events</dt><dd>{lifecycle.events}</dd></div>
            <div><dt>Pending seats</dt><dd>{lifecycle.pending_principals.map((value) => value.split(":").at(-1)).join(", ") || "None"}</dd></div>
          </dl>
        </section>
      )}
      {lifecycle?.status === "paused" && (
        <div className="paused-banner" role="status" data-testid="paused-banner">
          <strong>{codexPause ? "Codex seat paused"
            : lifecycle.pause_reason?.kind === "administrative_stop" ? "Match stopped" : "Rules boundary reached"}</strong>
          <span>{lifecycle.pause_reason?.label ?? "Waiting for the room owner to resume."}</span>
          {rewindPaused && rewindSeat && <button type="button" className="secondary-button"
            onClick={() => rewindToggleRef.current?.click()}>Review rewind vote</button>}
        </div>
      )}
      {lifecycle?.status === "active" && lifecycle.practice?.blocked && (
        <div className="paused-banner" role="status" data-testid="practice-hold">
          <strong>The passing opponent needs a choice</strong>
          <span>Return to Practice to start the saved setup again.</span>
        </div>
      )}
      {loopPlayback && (
        <div className="game-over-banner" data-testid="loop-playback">
          <strong>Loop playback</strong>
          <progress aria-label="Loop repeats shown" value={loopPlayback.played} max={loopPlayback.total} />
          <span>{loopPlayback.played} / {loopPlayback.total} repeats</span>
          {loopPlayback.manaGain && (
            <span>Seat {loopPlayback.manaGain.seat} gained <ManaText text={loopPlayback.manaGain.text} /></span>
          )}
          {loopPlayback.counterGain && loopPlayback.played > 0 && (
            <span>{loopPlayback.counterGain.target} gained {loopPlayback.played} {loopPlayback.counterGain.counter} {loopPlayback.played === 1 ? "counter" : "counters"}</span>
          )}
          {loopPlayback.turnGain && <span>
            Seat {loopPlayback.turnGain.seat} {loopPlayback.turnGain.advances ? "completed" : "queued"} {loopPlayback.turnGain.count} extra {loopPlayback.turnGain.count === 1 ? "turn" : "turns"}
          </span>}
          {loopPlayback.millProgress && <span data-testid="loop-mill-counts">
            Seat {loopPlayback.millProgress.seat} · Library {loopPlayback.millProgress.library} · Graveyard {loopPlayback.millProgress.graveyard}
          </span>}
          <button type="button" className="secondary-button" onClick={loopPlayback.skip}>Skip to result</button>
        </div>
      )}
      {!loopPlayback && lifecycle?.status === "aborted" && (
        <div className="game-over-banner" role="status" data-testid="game-over-banner">
          <strong>Match abandoned</strong>
          <span>Match history is available.</span>
        </div>
      )}
      {!loopPlayback && lifecycle?.status === "complete" && (
        <div className="game-over-banner" role="status" data-testid="game-over-banner">
          <strong>Game complete</strong>
          <span>
            {lifecycle.draw
              ? "The game ended in a draw."
              : lifecycle.winner
                ? `Seat ${lifecycle.winner} wins.`
                : "This match has ended."}
          </span>
          <div className="game-over-actions">
            {lifecycle.practice
              ? <button type="button" onClick={returnToPractice}>Return to practice</button>
              : <>
                {lifecycle.seat !== null && <button type="button" disabled={preparingRematch || leavingRoom} onClick={() => void playAgain()}>
                  {preparingRematch ? "Opening the next room…" : "Start a new game"}
                </button>}
                <button type="button" className="secondary-button" disabled={leavingRoom || preparingRematch}
                  onClick={() => void leaveGameRoom()}>{leavingRoom ? "Leaving room…" : "Leave room"}</button>
              </>}
          </div>
        </div>
      )}
      <TableMotion key={gameId} view={view} ownSeat={ownSeat} />
      <div className={`table-workspace main-table-workspace has-stack-rail${hasStack && showRail ? " has-active-stack" : ""}`}>
        <div className="board-view-bar">
          {isSpectator && <SpectatorBoardView seats={activeBoards.map(([seat]) => seat)} followedSeat={spectatorSeat}
            onFollowSeat={setFollowedSeat} />}
          {showOpponentControls && <>
            <div className="opponent-views" role="group" aria-label="Battlefield views">
              {compactBoards && <button type="button" className="link-button" data-seat={ownSeat} data-seat-anchor={ownSeat}
                aria-pressed={showOwnOnly} onClick={() => setCompactOwnBoard(true)}>Your board</button>}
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
            <details className="board-detach">
              <summary>Detach boards</summary>
              <div className="board-detach-options">
                {opponents.map(([seat]) => <label key={seat} data-seat={seat}>
                  <input type="checkbox" checked={detachedSeats.includes(seat)} onChange={(event) =>
                    setDetachedSeats((seats) => event.target.checked ? [...seats, seat] : seats.filter((id) => id !== seat))} />
                  Seat {seat}
                </label>)}
                <button type="button" disabled={!detachedSeats.length} onClick={() => {
                  if (boardsWindow.open()) {
                    (document.activeElement as HTMLElement | null)?.closest("details")?.removeAttribute("open");
                  } else setNotice("Allow pop-ups to open the opponent boards.");
                }}>Open detached boards</button>
              </div>
            </details>
          </>}
          {tableSizeControl}
          <button ref={stackToggleRef} type="button" className="table-control-toggle stack-toggle" aria-expanded={showRail} data-testid="stack-toggle"
            aria-controls={showRail ? "match-stack" : undefined}
            aria-label={hasStack ? `${showRail ? "Minimize" : "Expand"} stack (${stackCountLabel})` : undefined}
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
      </div>
      <div ref={bottomDockRef} className={`table-bottom-dock${isSpectator ? " spectator" : ""}`} data-testid="table-bottom-dock"
        data-compact-turn-dock={handManuallyCollapsed || (tablePreferences.handAutoCollapse && !turnDock.hasHand) || undefined}
        data-manual-hand-width={manualHandWidth && !handCollapsed ? "true" : undefined}>
      {!isSpectator && <div className="hand-and-zones">
      {!isSpectator && handCollapsed && (
        <section className="hand-panel-collapsed" data-testid="hand-panel-collapsed">
          <span>Your hand · {hand.length} cards</span>
          {handManuallyCollapsed && <button type="button" className="link-button" onClick={() => setHandManuallyCollapsed(false)}>Show hand</button>}
          {compactInspector}
        </section>
      )}
      {!isSpectator && !handCollapsed && <section className="hand-panel" data-testid="hand-panel" data-resizable="true">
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
      {!handCollapsed && !isTerminal &&
        <HandWidthDivider width={tablePreferences.handWidth} onResize={resizeHandWidth} onToggleFit={toggleHandWidthFit} />}
      </div>}
      {!isSpectator && <div className="table-dock-toolbar">
      {!isSpectator && lifecycle?.status === "active" && <PriorityControls priority={priorityAutomation}
        preferences={tablePreferences} activations={optionalActivations} onToggleStop={togglePriorityStop}
        onChange={setTablePreference} loopControls={<LoopControls controller={loop} />} opponentSeats={opponents.map(([seat]) => seat)} />}
      <ZonePiles localDock seat={ownSeat} player={boardPlayer(ownSeat, ownPlayer)} view={view} hidden={false} selection={publicSelection}
        highlightedTargets={choiceRef ? [...stackTargets, choiceRef] : stackTargets} onOpen={(seat, zone) => setZoneBrowser({ seat, zone })}
        yourDeck={view.principal.startsWith("pilot:") && connection !== "STOPPED" && (!lifecycle || lifecycle.seat === ownSeat)
          ? <SubmittedDeckViewer key={`${gameId}:${guest.guest_id}:${view.principal}`} gameId={gameId} view={view} seat={ownSeat} /> : undefined} />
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
      </aside>}
      {manualMana && !isSpectator && <ManaPoolStatus pool={ownPlayer.mana} />}
      {!isSpectator && manualMana && (manaActions.length > 0 || manaUndoActions.length > 0) && (
        <ManaHelp
          actions={manaUndoActions}
          disabled={submitting || Boolean(pendingRetry) || connection !== "LIVE" || lifecycle?.status !== "active"}
          onSelect={chooseAction}
        />
      )}
      {!isTerminal && <AdaptiveDecisionSurface
        decisionKey={loopPending && detectedLoop.loop
          ? detectedLoop.loop.id : (view.decision?.id ?? "") + ":" + (selectedAction?.id ?? "")}
        mode={loopPending && detectedLoop.loop?.stage === "consent" && detectedLoop.loop.proposer !== detectedLoopSeat
          && detectedLoop.loop.responses[detectedLoopSeat] === undefined
          ? "choice" : liveDecision
          ? showPublicDraft || battlefieldAttacks ? "table" : (contextualAction && !separateLibraryLook) || showStagedForm && !confirmConcession ? "choice" : "inactive"
          : "inactive"}
        label={loopPending ? "Loop proposal" : selectedAction ? actionTitle(selectedAction) : view.decision ? decisionHeading(view.decision) : "Game decision"}
        suspended={paletteOpen || paletteBlocked}>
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
          {!loopPending && detectedLoopHold && <div className="detected-loop" data-testid="detected-loop">
            <div className="decision-copy"><h2>Priority held after the loop</h2></div>
            {detectedLoop.error && <p role="alert">{detectedLoop.error}</p>}
            <button type="button" className="secondary-button" disabled={detectedLoop.sending}
              onClick={() => { void detectedLoop.respond({ release_hold: true }); }}>Release loop hold</button>
          </div>}
          {loopPlayback ? (
            <p>Showing the completed loop on the battlefield.</p>
          ) : lifecycle?.status === "paused" ? (
            <div className="waiting-decision" data-testid="paused-decision"><span className="status-dot muted" /><div><strong>Match paused</strong><p>No player action or priority pass is pending while this boundary is reviewed.</p></div></div>
          ) : isSpectator ? (
            <SpectatorDecisionStatus pendingPrincipals={lifecycle?.pending_principals ?? []} />
          ) : loopPending ? (
            detectedLoop.blocking && detectedLoop.loop ? <DetectedLoopPrompt key={detectedLoop.loop.id}
              loop={detectedLoop.loop} seat={detectedLoopSeat} disabled={detectedLoop.sending || !liveTable}
              view={view} cards={visibleCards} onInspect={(card) => {
                if (presentation.expanded) presentation.toggle();
                pinInspector(card);
              }}
              error={detectedLoop.error} onResponse={(response) => { void detectedLoop.respond(response); }} />
              : <p role="status">{detectedLoop.loop?.stage === "executing"
                ? "Executing the agreed repeats…" : "Checking the loop proposal…"}</p>
          ) : selectedAction && showPublicDraft ? (
            <PublicActionDraft action={selectedAction} values={choiceValues} steps={publicSteps} activeStep={currentStep?.id ?? ""} view={view}
              onStage={setPublicStage} onValues={stageChoices} onCancel={closeDraft} onSubmit={submitDraft}
              onPayManually={selectedAction.action === "cast" && !manualMana ? startManualPayment : undefined}
              labelFor={labelFor} errors={choiceErrors} disabled={actionDisabled} commitBlocked={commitBlocked} />
          ) : battlefieldAttacks ? (
            <BattlefieldAttackControls attack={battlefieldAttacks} view={view} labelFor={labelFor}
              detached={detached} onInspect={setInspectedCard} />
          ) : showStagedForm && !confirmConcession ? renderStagedChoice(presentation) : contextualAction ? (
            <ContextualDecision key={view.decision?.id} action={contextualAction} view={view}
              autoPass={tablePreferences.autoPass} disabled={actionDisabled} submitting={submitting} labelFor={labelFor} presentation={presentation}
              onInspect={inspectChoice} onEndInspection={clearChoicePreview}
              onBlockDraft={(decision, blocks) => setBlockDraft({ decision, blocks })}
              onSubmit={(action, choices) => { void act(action, choices); }} />
          ) : view.decision ? (
            <>
              <div className="decision-copy">
                <h2>{awaitingProjection ? "Updating the table…" : submitting ? "Sending move…" : decisionHeading(view.decision)}</h2>
                {currentChoiceDetail && <p>{currentChoiceDetail}</p>}
              </div>
              {choiceMinimized ? <button type="button" onClick={() => setMinimizedChoice(null)}>Show choice</button>
                : view.decision.kind === "priority" ? <PriorityActionMenu actions={displayActions} window={actionWindow}
                  disabled={actionDisabled} manualMana={manualMana} showMana={manaActions.length > 0}
                  onToggleMana={() => setTablePreference("autoMana", manualMana)} onChoose={chooseAction}
                  onFirstMain={priorityAutomation.canAdvanceAtPriority ? priorityAutomation.advanceToFirstMain : undefined} />
                : <div className="action-tools">
                {manaActions.length > 0 && (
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
          {presentation.expanded && choiceCard && choicePreview?.anchor?.isConnected &&
            <FloatingTablePreview anchor={choicePreview.anchor}>
              <CardInspector value={choiceCard} view={view} previewOnly />
            </FloatingTablePreview>}
        </section>}
      </AdaptiveDecisionSurface>}
      </div>
      {zoneBrowser && <ZoneBrowser key={`${zoneBrowser.seat}-${zoneBrowser.zone}`} opened={zoneBrowser}
        player={boardPlayer(zoneBrowser.seat, players[zoneBrowser.seat])} dialogRef={zoneDialogRef} view={view}
        selection={publicSelection} selectedCardRef={selectedCardRef} actionsForCard={actionsForCard}
        actionDisabled={actionDisabled} onClose={() => setZoneBrowser(null)}
        onIntent={(actions, card) => { setZoneBrowser(null); selectCardActions(actions, card); }} />}
      {keyboardPinnedCard && <PinnedTableViewer value={keyboardPinnedCard} view={view} onClose={closeKeyboardPinnedCard} />}
      {pinnedCardRef && (
        <div className="choice-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setPinnedCardRef(null); }}>
          <section ref={previewDialogRef} className="choice-dialog card-preview-dialog" data-seat={inspectionSeat} role="dialog" aria-modal="true" aria-label={`Card viewer: ${pinnedCard ? cardName(pinnedCard) : "Card no longer visible"}`}>
            <header><div><SeatLabel seat={inspectionSeat} /><h2>{pinnedCard ? cardName(pinnedCard) : "Card no longer visible"}</h2></div><button type="button" className="secondary-button" onClick={() => setPinnedCardRef(null)}>Close</button></header>
            {pinnedCard && <CardInspector value={pinnedCard} view={view} expanded />}
          </section>
        </div>
      )}
      {!isSpectator && actionChoices.length > 0 && (
        <div className="choice-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setActionChoices([]); }}>
          <section ref={actionPickerRef} className="choice-dialog action-picker" data-seat={decisionSeat} role="dialog" aria-modal="true" aria-labelledby="action-picker-title">
            <header>
              <div>
                <SeatLabel seat={decisionSeat} />
                <h2 id="action-picker-title">{choosingLoyaltyAbility ? "Choose a loyalty ability" : "How should this card be used?"}</h2>
              </div>
              <button type="button" className="secondary-button" onClick={() => setActionChoices([])}>Cancel</button>
            </header>
            <div className="action-picker-options">
              {actionChoices.map((action) => (
                <button type="button" key={action.id} onClick={() => chooseAction(action)}>
                  {action.action === "cast" && !manualMana ? `Auto-mana · ${actionTitle(action)}` : actionTitle(action)}
                  {action.action === "activate" && <small>{activationCostLabel(action)}</small>}
                </button>
              ))}
            </div>
          </section>
        </div>
      )}
      {!isSpectator && confirmConcession && <div className="choice-overlay" role="presentation" onMouseDown={(event) => {
        if (event.target === event.currentTarget) dismissChoice();
      }}>{renderStagedChoice()}</div>}
      <TargetArrowLayer sourceRef={draftSource || stackSource}
        targets={draftSource ? draftTargets : stackTargets} candidates={currentStep?.group ? publicSelection?.refs ?? [] : []}
        traceOrigin={!draftSource && typeof traceOrigin === "string" ? traceOrigin : undefined}
        zones={zones} stackPositions={stackPositions} combatLinks={combatArrows} combatAim={attackAim} seats={arrowSeats} />
      {!isSpectator && boardsWindow.host && createPortal(
        <main className="game-shell detached-table" data-custom-colors={colorStyle ? "true" : undefined} style={tableStyle}>
          <header className="detached-header">
            <strong>Opponent boards</strong>
            <span>Inspect cards and select targets here. Confirm actions on the main table.</span>
            <div className="detached-seat-links" aria-label="Seats on the main table">
              {orderedPlayers.filter(([seat]) => !detached.has(seat)).map(([seat]) =>
                <span key={seat} data-seat-anchor={seat}><SeatLabel seat={seat} /></span>)}
            </div>
          </header>
          <div className="table-workspace has-stack-rail has-active-stack">
            <div className="detached-boards" aria-label="Detached opponent battlefields">
              {opponents.filter(([seat]) => detached.has(seat)).map(([seat, player]) =>
                <PlayerBoard key={seat} seat={seat} player={boardPlayer(seat, player)} active={activeSeat === seat} priority={prioritySeat === seat}
                  reconnecting={lifecycle?.reconnecting_seats?.includes(seat)}
                  mine={false} hidden={false} view={view} labelFor={labelFor} cardActions={[]} attachments={boardAttachments}
                  battlefieldScale={effectiveCardScale(tablePreferences, "battlefield")}
                  battlefieldLaneScale={tablePreferences.battlefieldLaneScale}
                  onInspectCard={inspectDetached} highlightedTargets={choiceRef ? [...detachedTargets, choiceRef] : detachedTargets} combatPriorityRefs={combatPriorityRefs}
                  selection={publicSelection} selectedCardRef={selectedCardRef} dropEnabled={false} getDraggedCard={() => ""} dragRelease={0} />)}
            </div>
            <aside className="table-sidebar" aria-label="Stack and card viewer">
              <StackPanel stack={stack} view={view} labelFor={labelFor} positions={stackPositions} targets={detachedTargets}
                traceRef={detachedTraceStackId} onTraceItem={setDetachedTraceStackId}
                onFocusItem={setDetachedStackFocus} onInspect={inspectDetached} selection={publicSelection} />
              <CardInspector value={detachedInspection} view={view} />
            </aside>
          </div>
          <TargetArrowLayer sourceRef={String(detachedStack.id ?? "")} targets={detachedTargets} candidates={[]}
            traceOrigin={!draftSource && typeof detachedTraceOrigin === "string" ? detachedTraceOrigin : undefined}
            zones={zones} stackPositions={stackPositions} combatLinks={combatArrows} combatAim={attackAim} seats={arrowSeats} host={boardsWindow.host} />
        </main>, boardsWindow.host
      )}
      {notice && <div className="toast" role="status" aria-live="polite">{notice}</div>}
      </main>
    </MatchArtworkProvider>
  );
}

export default function App() {
  const [screen, setScreen] = useState<Screen>("loading");
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [bootNonce, setBootNonce] = useState(0);
  const [guest, setGuest] = useState<Guest | null>(null);
  const [room, setRoom] = useState<Room | null>(null);
  const [roomEntryGeneration, setRoomEntryGeneration] = useState(0);
  const [invite, setInvite] = useState("");
  const [gameId, setGameId] = useState("");
  const [preferredDeck, setPreferredDeck] = useState<SavedDeckSelection>();
  const [bootProblem, setBootProblem] = useState("");

  useEffect(() => {
    let stopped = false;
    async function boot() {
      try {
        const nextSystem = await api.system();
        if (stopped) return;
        setSystem(nextSystem);
        if (!nextSystem.card_data.ready) {
          setScreen("setup");
          return;
        }
        restoreLobbyRouteAfterDiscord();
        try {
          const result = await api.me();
          if (stopped) return;
          setGuest(result.guest);
          // Room restoration is tab-scoped for the same reason authentication
          // is: localStorage is shared by incognito windows.
          localStorage.removeItem("commander-room");
          if (parseLobbyRoute(window.location.hash).kind !== "lobby") {
            setScreen("lobby");
            return;
          }
          const roomId = sessionStorage.getItem("commander-room");
          if (!roomId) {
            setScreen("lobby");
            return;
          }
          try {
            const saved = (await api.room(roomId)).room;
            if (stopped) return;
            setRoom(saved);
            setInvite(sessionStorage.getItem(inviteStorageKey(saved.room_id)) ?? "");
            if (saved.game_id) {
              setGameId(saved.game_id);
              setScreen("game");
            } else {
              setScreen("room");
            }
          } catch (caught) {
            if (!(caught instanceof ApiError) || ![403, 404].includes(caught.status)) throw caught;
            if (stopped) return;
            sessionStorage.removeItem("commander-room");
            sessionStorage.removeItem(inviteStorageKey(roomId));
            setScreen("lobby");
          }
        } catch (caught) {
          if (!(caught instanceof ApiError) || ![401, 403].includes(caught.status)) throw caught;
          if (stopped) return;
          setScreen("welcome");
        }
      } catch (caught) {
        if (stopped) return;
        setBootProblem(caught instanceof Error ? caught.message : "The server did not respond.");
        setScreen("loading");
      }
    }
    void boot();
    return () => { stopped = true; };
  }, [bootNonce]);

  function enterRoom(next: Room, code = "", selection?: SavedDeckSelection) {
    clearLobbyRoute();
    setRoomEntryGeneration((value) => value + 1);
    setRoom(next);
    setInvite(code);
    setPreferredDeck(selection);
    setGameId(next.game_id ?? "");
    sessionStorage.setItem("commander-room", next.room_id);
    if (code) sessionStorage.setItem(inviteStorageKey(next.room_id), code);
    setScreen(next.game_id ? "game" : "room");
  }

  function enterGame(id: string, roomId?: string) {
    clearLobbyRoute();
    if (!room) setRoomEntryGeneration((value) => value + 1);
    if (roomId) sessionStorage.setItem("commander-room", roomId);
    setGameId(id);
    setScreen("game");
  }

  function leaveRoomScreen() {
    if (room) sessionStorage.removeItem(inviteStorageKey(room.room_id));
    sessionStorage.removeItem("commander-room");
    setRoom(null);
    setInvite("");
    setPreferredDeck(undefined);
    setGameId("");
    setScreen("lobby");
  }

  function finishSignOut() {
    leaveRoomScreen();
    clearLobbyRoute();
    beginGuestSession();
    setGuest(null);
    setScreen("welcome");
  }

  if (screen === "loading") return <main className="loading-screen">
    {bootProblem ? <section className="setup-card">
      <h1>Couldn’t open Null Priority</h1>
      <p>Check that the server is running, then try again.</p>
      <button type="button" onClick={() => { setBootProblem(""); setBootNonce((value) => value + 1); }}>Retry connection</button>
      <details><summary>Connection details</summary><p>{bootProblem}</p></details>
    </section> : <div role="status"><div className="spinner" /><p>Opening Null Priority…</p></div>}
  </main>;
  if (screen === "setup" && system) return <SetupScreen initial={system} onReady={() => { setScreen("loading"); setBootNonce((value) => value + 1); }} />;
  if (screen === "welcome") return <Welcome onReady={(value) => { setGuest(value); setScreen("lobby"); }} />;
  if (!guest) return null;
  const tableSettingsScope = room?.room_id ?? (screen === "game" ? gameId : "");
  return <RoomSocialScope key={guest.guest_id} guestId={guest.guest_id} onRoom={enterRoom}>
    <AccountTableScope guestId={guest.guest_id} roomScope={tableSettingsScope}
      roomEntryGeneration={roomEntryGeneration}>{(accountTable) => {
      if (screen === "lobby") return <Lobby guest={guest} system={system} onRoom={enterRoom} onGame={enterGame} onSignOut={finishSignOut} />;
      if (screen === "room" && room) return <RoomView key={room.room_id} guest={guest} initial={room} invite={invite}
        onGame={enterGame} onRoom={enterRoom} onLeave={leaveRoomScreen} initialSavedDeck={preferredDeck} />;
      if (screen === "game" && gameId) return <GameView key={gameId} gameId={gameId} accountTable={accountTable}
        guest={guest} system={system} onExit={leaveRoomScreen} onRoom={enterRoom} />;
      return null;
    }}</AccountTableScope>
  </RoomSocialScope>;
}
