import { lazy, Suspense, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from "react";
import type { GameLifecycle } from "../api.ts";
import type { JsonValue, LegalAction } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { asList, asRecord } from "../CardSurface.tsx";
import { ManaPoolStatus } from "../TableStatus.tsx";
import { WatchStatus } from "../SpectatorView.tsx";
import { LoopRail, MeridianRail } from "../tabletop/MeridianRail.tsx";
import { outSeats } from "../tabletop/seatDeparture.ts";
import type { TableEpoch } from "../table/session/tablePort.ts";
import type { TableObjectSelection } from "../PublicActionDraft.tsx";
import type { OpenTableZone } from "../TableZones.tsx";
import type { Figure, SeatEmote } from "../tabletop/motion/seatAvatarMotion.ts";
import type { World } from "../tabletop/scene/worlds.ts";
import { isNativePaymentSlot } from "../table/session/nativeQuoteDomains.ts";
import type {
  SessionArrivalAppearance,
  SessionBattlefieldAttacks,
  SessionFieldChoice,
  SessionBoardInspection,
  SessionBotSleeves,
  SessionDeviceOptions,
  SessionEnteringAttackers,
  SessionFanActivate,
  SessionFanDrop,
  SessionGroupMana,
  SessionHandChoice,
  SessionHandFan,
  SessionLiveLesson,
  SessionLoopPlayback,
  SessionMatchSleeve,
  SessionMeridianCombat,
  SessionPermanentInteractions,
  SessionPublicStep,
  SessionSceneSeats,
} from "./types.ts";

const TabletopHand = lazy(() => import("../tabletop/TabletopView.tsx"));
const MatchStage = lazy(() => import("../tabletop/MatchStage.tsx"));

export function TabletopStageView({
  gameId,
  lifecycle,
  publicSelection,
  stack,
  setStackMinimized,
  setInspectedCard,
  setTraceStackId,
  loopPlayback,
  deviceOptions,
  tableWorld,
  sceneSeats,
  ownSeat,
  sleeve,
  botSleeves,
  view,
  isSpectator,
  arrivalAppearance,
  turnSequence,
  waitingSeats,
  inspectBoard,
  groupMana,
  acceptedStream,
  connection,
  rewindPaused,
  recoveringRewind,
  seatEmotes,
  tableFigures,
  personalFigure,
  choiceRef,
  selectedAbilityRef,
  fieldSelection,
  selectedAction,
  currentStep,
  showTargetList,
  draftSource,
  entering,
  meridianCombat,
  labelFor,
  boardChoice,
  draftTargets,
  stackTargets,
  payers,
  interactions,
  spectatorSeat,
  follow,
  hasStack,
  showRail,
  focusedStackItem,
  selectedTraceItem,
  players,
  setZoneBrowser,
  liveDecision,
  guidedTurn,
  showEmotes,
  floatingMana,
  ownPlayer,
  visibleCards,
  railPanel,
  inlineWatch,
  watchBoardView,
  toggleStackRail,
  handChoice,
  handManuallyCollapsed,
  setHandManuallyCollapsed,
  fan,
  epoch,
  lesson,
  hand,
  selectedCardRef,
  ownsMeridianChoice,
  showCardActions,
  holdForAbility,
  battlefieldAttacks,
  showPublicDraft,
  activateFan,
  dropFan,
}: {
  gameId: string;
  lifecycle: GameLifecycle | null;
  publicSelection: TableObjectSelection | null;
  stack: JsonValue[];
  setStackMinimized: Dispatch<SetStateAction<boolean>>;
  setInspectedCard: Dispatch<SetStateAction<JsonValue | null>>;
  setTraceStackId: Dispatch<SetStateAction<string>>;
  loopPlayback: SessionLoopPlayback;
  deviceOptions: SessionDeviceOptions;
  tableWorld: World | undefined;
  sceneSeats: SessionSceneSeats;
  ownSeat: string;
  sleeve: SessionMatchSleeve;
  botSleeves: SessionBotSleeves;
  view: ProjectedView;
  isSpectator: boolean;
  arrivalAppearance: SessionArrivalAppearance;
  turnSequence: number;
  waitingSeats: string[];
  inspectBoard: SessionBoardInspection;
  groupMana: SessionGroupMana;
  acceptedStream: number;
  connection: string;
  rewindPaused: boolean;
  recoveringRewind: boolean;
  seatEmotes: readonly SeatEmote[];
  tableFigures: Record<string, Figure>;
  personalFigure: Figure | undefined;
  choiceRef: string | undefined;
  selectedAbilityRef: string;
  fieldSelection: TableObjectSelection | null;
  selectedAction: LegalAction | null;
  currentStep: SessionPublicStep | undefined;
  showTargetList: boolean;
  draftSource: string;
  entering: SessionEnteringAttackers;
  meridianCombat: SessionMeridianCombat | SessionEnteringAttackers;
  labelFor: (ref: string) => string;
  boardChoice: SessionFieldChoice;
  draftTargets: string[];
  stackTargets: string[];
  payers: string[];
  interactions: SessionPermanentInteractions;
  spectatorSeat: string;
  follow: (seat: string) => void;
  hasStack: boolean;
  showRail: boolean;
  focusedStackItem: JsonValue | undefined;
  selectedTraceItem: JsonValue | undefined;
  players: Record<string, JsonValue>;
  setZoneBrowser: Dispatch<SetStateAction<OpenTableZone | null>>;
  liveDecision: boolean;
  guidedTurn: boolean;
  showEmotes: RefObject<((anchor: HTMLElement) => void) | null>;
  floatingMana: boolean;
  ownPlayer: Record<string, JsonValue>;
  visibleCards: Map<string, JsonValue>;
  railPanel: (panel: "stack" | "activity" | "card") => ReactNode;
  inlineWatch: boolean;
  watchBoardView: ReactNode;
  toggleStackRail: () => void;
  handChoice: SessionHandChoice;
  handManuallyCollapsed: boolean;
  setHandManuallyCollapsed: Dispatch<SetStateAction<boolean>>;
  fan: SessionHandFan | null;
  epoch: TableEpoch | null;
  lesson: SessionLiveLesson;
  hand: JsonValue[];
  selectedCardRef: string;
  ownsMeridianChoice: boolean;
  showCardActions: boolean;
  holdForAbility: boolean;
  battlefieldAttacks: SessionBattlefieldAttacks;
  showPublicDraft: boolean;
  activateFan: SessionFanActivate;
  dropFan: SessionFanDrop;
}) {
  return (
    <Suspense fallback={<div role="status">Preparing the battlefield…</div>}>
      <MatchStage key={gameId} finished={lifecycle?.status === "complete"}
        inspectSpell={id => {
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
        openingSeats={turnSequence === 0 ? waitingSeats : undefined}
        reconnectingSeats={lifecycle?.reconnecting_seats}
        sceneEnabled={deviceOptions.scene} motionEnabled={deviceOptions.motion} inspect={inspectBoard} groupMana={groupMana.forPlacement}
        seatObservation={{ scope: JSON.stringify([gameId, view.principal, view.timeline, acceptedStream]), revision: view.viewRevision,
          full: Boolean(view.fullSnapshot), turn: turnSequence, online: connection === "LIVE" && !rewindPaused && !recoveringRewind,
          receivedAt: view.receivedAt, emotes: seatEmotes, figures: personalFigure ? { ...tableFigures, [ownSeat]: personalFigure } : tableFigures }}
        boardMotion={connection === "LIVE" && !rewindPaused && !recoveringRewind
          ? { view, scope: JSON.stringify([gameId, view.principal, view.timeline, acceptedStream]) } : undefined}
        choiceFocus={choiceRef || selectedAbilityRef} selectingOnBoard={Boolean(fieldSelection)} spellTargets={publicSelection?.refs}
        fieldAbility={Boolean(selectedAction?.action === "activate" && currentStep?.battlefield && !showTargetList)}
        choiceSource={draftSource}
        combatGuide={entering ? { ...entering.guide, entering: { ...entering.entering, label: labelFor } } : meridianCombat?.guide}
        choiceStep={boardChoice ? JSON.stringify([gameId, view.principal, view.timeline, acceptedStream, view.decision?.id, view.decision?.actor])
          : publicSelection && currentStep && selectedAction
          ? JSON.stringify([gameId, view.principal, view.timeline, acceptedStream, view.decision?.id, selectedAction.id, currentStep.id])
          : meridianCombat && JSON.stringify([gameId, view.principal, view.timeline, acceptedStream, view.decision?.id,
              meridianCombat.guide.kind, meridianCombat.guide.source])}
        cardTargets={boardChoice?.selection.selected ?? (draftSource ? draftTargets : stackTargets)}
        payment={publicSelection && ((currentStep ? isNativePaymentSlot(currentStep.field) : false) || payers.length)
          ? { eligible: currentStep && isNativePaymentSlot(currentStep.field) ? publicSelection?.refs ?? [] : [], selected: payers }
          : undefined}
        {...interactions}
        watchFocus={isSpectator ? { seat: spectatorSeat, follow } : undefined}
        compactStack={!loopPlayback && hasStack ? { items: stack, shown: showRail, reveal: () => setStackMinimized(false) } : undefined}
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
          ? <LoopRail playback={loopPlayback} view={view} source={loopPlayback.volley && visibleCards.get(loopPlayback.volley.source)}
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
          {!isSpectator && !handChoice && <button type="button" className="link-button" data-board-tool="hand"
            aria-label={handManuallyCollapsed ? "Show hand" : "Collapse hand"} aria-pressed={handManuallyCollapsed}
            onClick={() => setHandManuallyCollapsed(!handManuallyCollapsed)}>
            <span>{handManuallyCollapsed ? "Show hand" : "Collapse hand"}</span>
            <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.8" fill="none">
              <path d="M6 3H18V21H6Z M4 6 1 7 3 20 M20 6 23 7 21 20" />
              <path d={handManuallyCollapsed ? "M9 14 12 10 15 14" : "M9 10 12 14 15 10"} />
            </svg>
          </button>}
        </div>}
        hasHandEntries={!isSpectator && (!handManuallyCollapsed || !!handChoice) && Boolean(fan?.cards.length)}
        hand={!isSpectator && fan && epoch && (!handManuallyCollapsed || !!handChoice) && <Suspense fallback={null}>
          <TabletopHand openingHand={turnSequence === 0 && !lifecycle?.practice} shortcutsEnabled={deviceOptions.globalShortcuts} selectedCards={handChoice?.cards} immediateSelection={lesson.inspect || Boolean(fieldSelection || handChoice)} reducedMotion={!deviceOptions.motion} entries={fan.cards} seat={ownSeat} count={typeof ownPlayer.hand_n === "number" ? ownPlayer.hand_n : hand.length}
            selectedRef={selectedCardRef} view={view} epoch={epoch} highlightPlayable={Boolean(ownsMeridianChoice && showCardActions && !holdForAbility && !battlefieldAttacks && !showPublicDraft)}
            onActivate={activateFan} onDrop={dropFan} />
        </Suspense>}
      />
    </Suspense>
  );
}
