import type { Dispatch, ReactNode, RefObject, SetStateAction } from "react";
import type { GameLifecycle, Guest, SystemStatus } from "../api.ts";
import type { ProjectedView } from "../protocol.ts";
import type { LegalAction } from "../generated/protocol.ts";
import { GameMenu, GameMenuQuickActions, OpponentBoardsControl } from "../GameMenu.tsx";
import { DecisionBookmarkAction } from "../DecisionBookmarks.tsx";
import { MatchArtworkMenu } from "../MatchArtwork.tsx";
import { TableFacts } from "../TableFacts.tsx";
import { TableSettings } from "../TableSettings.tsx";
import { RewindControl } from "../RewindControl.tsx";
import { TurnClockControls } from "../TurnClock.tsx";
import { PriorityControls } from "../PriorityControls.tsx";
import { AutomationControls } from "../TableStatus.tsx";
import { LoopControls } from "../LoopControls.tsx";
import { TableEmotes } from "../TableEmotes.tsx";
import { CodexSpeedControls } from "../CodexSpeedControls.tsx";
import { PostgameRecapControls } from "../PostgameRecap.tsx";
import { ReplayClipPanel } from "../ReplayClipPanel.tsx";
import { RoomPlayerInvites } from "../RoomSocialViews.tsx";
import { SpectatorAdmissionPanel } from "../SpectatorAdmission.tsx";
import { PlayerShareRequests, SpectatorSharedZones } from "../SpectatorShares.tsx";
import { TableCommandPalette, type collectTableCommands } from "../TableCommandPalette.tsx";
import { SessionConnection, SessionStatus } from "../table/session/SessionBanners.tsx";
import { stopPreset } from "../table/session/useGameStops.ts";
import { MeridianAutomation } from "../tabletop/MeridianTurnBar.tsx";
import { clearTriggerResponses } from "../ContextualDecision.tsx";
import { tableSeat } from "../SeatLabel.tsx";
import {
  withoutPriorityActivityStops,
  withoutPriorityStops,
  type TableColors,
  type TablePreferences,
} from "../tablePreferences.ts";
import type { Figure, SeatEmote } from "../tabletop/motion/seatAvatarMotion.ts";
import type { DeckLook } from "../tabletop/deckAppearance.ts";
import type {
  AccountTableSettings,
  SessionArrivalAppearance,
  SessionChooseAction,
  SessionCodexSpeed,
  SessionDeviceOptions,
  SessionLastMove,
  SessionLifecycleActions,
  SessionLiveLesson,
  SessionLoopController,
  SessionLoopPlayback,
  SessionMatchSleeve,
  SessionMatchSleeveNotice,
  SessionPriorityAutomation,
  SessionResultPanel,
  SessionSettingsControls,
  SessionViewerSizing,
} from "./types.ts";

export function SessionPriorityTools({
  priorityAutomation,
  personalTurn,
  priorityPreferences,
  optionalActivations,
  togglePriorityStop,
  changeStops,
  setTablePreferences,
  updatePriorityStops,
  accountTable,
  setTablePreference,
  loop,
  opponents,
  tabletop,
}: {
  priorityAutomation: SessionPriorityAutomation;
  personalTurn: number | undefined;
  priorityPreferences: TablePreferences;
  optionalActivations: LegalAction[];
  togglePriorityStop: SessionSettingsControls["togglePriorityStop"];
  changeStops: (updater: (current: TablePreferences) => TablePreferences) => void;
  setTablePreferences: AccountTableSettings["updatePreferences"];
  updatePriorityStops: SessionSettingsControls["updatePriorityStops"];
  accountTable: AccountTableSettings;
  setTablePreference: SessionSettingsControls["setTablePreference"];
  loop: SessionLoopController;
  opponents: readonly (readonly [string, unknown])[];
  tabletop: boolean;
}) {
  return <PriorityControls priority={priorityAutomation} personalTurn={personalTurn}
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
}

export function SessionDetachBoardsControl({
  opponents,
  detachedSeats,
  setDetachedSeats,
  openBoardsWindow,
  dismissRestoredBattlefields,
  setNotice,
}: {
  opponents: readonly (readonly [string, unknown])[];
  detachedSeats: string[];
  setDetachedSeats: Dispatch<SetStateAction<string[]>>;
  openBoardsWindow: () => boolean;
  dismissRestoredBattlefields: () => void;
  setNotice: Dispatch<SetStateAction<string>>;
}) {
  return <OpponentBoardsControl seats={opponents.map(([seat]) => seat)} selected={detachedSeats}
    onChange={(seat, checked) => setDetachedSeats(seats => checked ? [...seats, seat] : seats.filter(id => id !== seat))}
    onOpen={() => {
      const blockedNotice = "Allow pop-ups to open the opponent boards.";
      if (!openBoardsWindow()) {
        setNotice(blockedNotice);
        return false;
      }
      dismissRestoredBattlefields();
      setNotice(current => current === blockedNotice ? "" : current);
      return true;
    }} />;
}

export function SessionToolbar({
  offline,
  connection,
  setReconnectNonce,
  onExit,
  enterMeridian,
  teachingMana,
  foldTools,
  isTerminal,
  isSpectator,
  lifecycle,
  tabletop,
  tablePreferences,
  priorityAutomation,
  guidedTurn,
  lesson,
  manualMana,
  setTablePreference,
  rewindSeat,
  gameId,
  view,
  rewindToggleRef,
  recoveringRewind,
  setRewindOpen,
  priorityTools,
  guest,
  showEmotes,
  setPreviewCompact,
  deckLook,
  orderedPlayers,
  setFigures,
  setSeatEmotes,
  statusLabel,
  waitingCodexSeats,
  tableCommands,
  paletteOpen,
  setPaletteOpen,
  paletteBlocked,
  deviceOptions,
  system,
  lastMove,
  actionDisabled,
  concedeAction,
  chooseAction,
  showInspection,
  setShowInspection,
  setActivityFullscreen,
  loopPlayback,
  results,
  opponents,
  detachBoards,
  accountTable,
  sizing,
  sleeve,
  sleeveNotice,
  ownSeat,
  arrivalAppearance,
  tableColors,
  setTableColors,
  resetTablePreferences,
  setHandManuallyCollapsed,
  setTablePreferences,
  lifecycleActions,
  liveDecision,
  codexSpeeds,
  changeCodexSpeed,
  setNotice,
}: {
  offline?: boolean;
  connection: string;
  setReconnectNonce: Dispatch<SetStateAction<number>>;
  onExit: () => void;
  enterMeridian: (() => void) | undefined;
  teachingMana: boolean;
  foldTools: boolean;
  isTerminal: boolean;
  isSpectator: boolean;
  lifecycle: GameLifecycle | null;
  tabletop: boolean;
  tablePreferences: TablePreferences;
  priorityAutomation: SessionPriorityAutomation;
  guidedTurn: boolean;
  lesson: SessionLiveLesson;
  manualMana: boolean;
  setTablePreference: SessionSettingsControls["setTablePreference"];
  rewindSeat: string | null;
  gameId: string;
  view: ProjectedView;
  rewindToggleRef: RefObject<HTMLButtonElement | null>;
  recoveringRewind: boolean;
  setRewindOpen: Dispatch<SetStateAction<boolean>>;
  priorityTools: ReactNode;
  guest: Guest;
  showEmotes: RefObject<((anchor: HTMLElement) => void) | null>;
  setPreviewCompact: Dispatch<SetStateAction<boolean | null>>;
  deckLook: DeckLook | undefined;
  orderedPlayers: readonly (readonly [string, unknown])[];
  setFigures: Dispatch<SetStateAction<Record<string, Figure>>>;
  setSeatEmotes: Dispatch<SetStateAction<readonly SeatEmote[]>>;
  statusLabel: string;
  waitingCodexSeats: SessionCodexSpeed[];
  tableCommands: () => ReturnType<typeof collectTableCommands>;
  paletteOpen: boolean;
  setPaletteOpen: Dispatch<SetStateAction<boolean>>;
  paletteBlocked: boolean;
  deviceOptions: SessionDeviceOptions;
  system: SystemStatus | null;
  lastMove: SessionLastMove;
  actionDisabled: boolean;
  concedeAction: LegalAction | undefined;
  chooseAction: SessionChooseAction;
  showInspection: boolean;
  setShowInspection: Dispatch<SetStateAction<boolean>>;
  setActivityFullscreen: Dispatch<SetStateAction<boolean>>;
  loopPlayback: SessionLoopPlayback;
  results: SessionResultPanel;
  opponents: readonly (readonly [string, unknown])[];
  detachBoards: ReactNode;
  accountTable: AccountTableSettings;
  sizing: SessionViewerSizing;
  sleeve: SessionMatchSleeve;
  sleeveNotice: SessionMatchSleeveNotice;
  ownSeat: string;
  arrivalAppearance: SessionArrivalAppearance;
  tableColors: TableColors;
  setTableColors: (next: TableColors) => void;
  resetTablePreferences: () => void;
  setHandManuallyCollapsed: Dispatch<SetStateAction<boolean>>;
  setTablePreferences: AccountTableSettings["updatePreferences"];
  lifecycleActions: SessionLifecycleActions;
  liveDecision: boolean;
  codexSpeeds: SessionCodexSpeed[];
  changeCodexSpeed: (seat: string, ultrafast: boolean) => Promise<void>;
  setNotice: Dispatch<SetStateAction<string>>;
}) {
  const {
    stopReason, setStopReason, controlling, codexPause, preparingRematch, leavingRoom,
    stopMatch, resumeMatch, leaveGameRoom, returnToPractice,
  } = lifecycleActions;

  const automationSwitches = !isSpectator && (lifecycle?.runtime === "native"
    ? lifecycle.native_priority_controls
      ? <button type="button" className="table-control-toggle" aria-pressed={priorityAutomation.autoPass}
        onClick={() => setTablePreference("autoPass", !priorityAutomation.autoPass)}>
        {priorityAutomation.autoPass ? "Auto-pass empty priority" : "Manual priority"}
      </button>
      : <span role="status">Manual priority</span>
    : tabletop ? <MeridianAutomation autoMana={tablePreferences.autoMana} holdPriority={!priorityAutomation.autoPass}
    onManaToggle={guidedTurn ? lesson.toggle : () => setTablePreference("autoMana", manualMana)}
    guided={guidedTurn} manaLocked={guidedTurn && lesson.stage !== "tap"} onPriorityToggle={() => setTablePreference("autoPass", !priorityAutomation.autoPass)} />
    : <AutomationControls autoPass={tablePreferences.autoPass} autoMana={tablePreferences.autoMana}
      onAutoPass={() => setTablePreference("autoPass", !tablePreferences.autoPass)}
      onAutoMana={() => setTablePreference("autoMana", !tablePreferences.autoMana)} />);

  const playTools = <>
    {!isTerminal && lifecycle?.native_pilot_recovery_required && <p role="status">
      {lifecycle.owner ? "Native Local AI needs recovery. You can stop this match from the game menu." : "The match needs Local AI recovery."}
    </p>}
    {!isTerminal && (!isSpectator || lifecycle?.seat) && <div className="routine-table-actions" aria-label="Match controls">
      {!teachingMana && automationSwitches}
      {rewindSeat && <RewindControl gameId={gameId} seat={rewindSeat}
        revision={view.viewRevision} proposal={lifecycle?.rewind} opener={rewindToggleRef} recovering={recoveringRewind}
        onOpenChange={tabletop ? setRewindOpen : undefined} />}
    </div>}
  </>;

  const talkTools = <>
    {(tabletop || lifecycle?.native_priority_controls) && priorityTools}
    {!offline && <TableEmotes key={gameId} gameId={gameId} viewerId={guest.guest_id} meridian={tabletop}
      avatarMenu={showEmotes} compact={foldTools} onPreviewLayout={setPreviewCompact}
      deckFigure={tabletop ? deckLook?.figure : undefined}
      active={connection === "LIVE" && (lifecycle?.status === "active" || lifecycle?.status === "paused")}
      seat={isSpectator ? undefined : lifecycle?.seat ?? undefined} seats={orderedPlayers.map(([seat]) => seat)}
      onFigures={tabletop ? setFigures : undefined} onSeatEmotes={tabletop ? setSeatEmotes : undefined} />}
  </>;

  return (
    <div className="table-header-tools">
      <SessionConnection campaign={lifecycle?.campaign} connection={connection} onRetry={() => setReconnectNonce(value => value + 1)} onExit={onExit} />
      <div className="game-status-line">
        {enterMeridian && <button type="button" className="link-button" data-testid="switch-table-renderer"
          onClick={enterMeridian}>Switch to tabletop</button>}
        {teachingMana && automationSwitches}
        {!foldTools && playTools}
        <TableFacts view={view} />
        <SessionStatus lifecycle={lifecycle} statusLabel={statusLabel} isSpectator={isSpectator}
          connection={connection} waitingCodexSeats={waitingCodexSeats} meridian={tabletop} />
        <TableCommandPalette getCommands={tableCommands} open={paletteOpen} onOpenChange={setPaletteOpen}
          blocked={paletteBlocked} hideTrigger={tabletop} shortcutsEnabled={!tabletop || deviceOptions.globalShortcuts} />
        {!foldTools && talkTools}
        {offline ? <>
          {foldTools && <div data-mobile-match-tools>{playTools}{talkTools}</div>}
          <button type="button" className="secondary-button" onClick={() => setActivityFullscreen(true)}>Activity</button>
        </> : <GameMenu system={system} lifecycle={lifecycle} decision={view.decision?.kind} move={lastMove} priority={priorityAutomation} gameId={gameId}
          summaryId={tabletop ? "meridian-game-menu" : undefined}
          disabled={actionDisabled} onConcede={concedeAction ? () => chooseAction(concedeAction) : undefined}
          quick={<>
            {foldTools && <div data-mobile-match-tools>{playTools}{talkTools}</div>}
            <GameMenuQuickActions showInspection={showInspection} onInspect={() => setShowInspection((value) => !value)}
              onLog={() => setActivityFullscreen(true)} onResults={loopPlayback ? undefined : () => results.setExpanded(true)} />
          </>}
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
            onClick={() => void leaveGameRoom()}>{lifecycle?.campaign ? "Return to campaign" : leavingRoom ? "Leaving room…" : "Leave room"}</button>
          {lifecycle?.campaign && !isTerminal && <small>Return to the map to pause your journey. Conceding ends this duel.</small>}
          {lifecycle?.owner && !lifecycle.campaign && (lifecycle.status === "active" || lifecycle.status === "paused") && <TurnClockControls
            gameId={gameId} turnSequence={lifecycle.turn_sequence} clock={lifecycle.turn_clock} meridian={tabletop} />}
          {liveDecision && lifecycle?.seat && !lifecycle.campaign && view.decision?.cap && <DecisionBookmarkAction
            key={`${view.decision.id}:${view.viewRevision}`} gameId={gameId}
            decisionId={view.decision.id} revision={view.viewRevision} />}
          {lifecycle?.practice && <button type="button" className="secondary-button" disabled={leavingRoom}
            onClick={returnToPractice}>{lifecycle.practice.lesson ? "Exit tutorial" : "Return to practice"}</button>}
          {lifecycle?.owner && !lifecycle.campaign && !lifecycle.practice && lifecycle.visibility === "invite" && ["active", "paused", "complete"].includes(lifecycle.status)
            && <SpectatorAdmissionPanel gameId={gameId} />}
          {!lifecycle?.campaign && (lifecycle?.status === "active" || lifecycle?.status === "paused") && (lifecycle.seat
            ? <PlayerShareRequests gameId={gameId} />
            : lifecycle.spectator && !lifecycle.spectator_delay_seconds && <SpectatorSharedZones gameId={gameId} />)}
          {!isSpectator && <MatchArtworkMenu />}
          {lifecycle?.visibility === "public" && !isSpectator && lifecycle.seat &&
            (lifecycle.status === "active" || lifecycle.status === "paused") &&
            <RoomPlayerInvites roomId={lifecycle.room_id} watchOnly />}
          {codexSpeeds.length > 0 && (lifecycle?.status === "active" || lifecycle?.status === "paused") &&
            <CodexSpeedControls seats={codexSpeeds} disabled={connection !== "LIVE"} onChange={changeCodexSpeed} />}
          {lifecycle?.status === "complete" && lifecycle.runtime !== "native" && !lifecycle.campaign && <ReplayClipPanel gameId={gameId} spectator={isSpectator}
            publicTable={lifecycle.visibility === "public"} />}
          {lifecycle?.status === "complete" && lifecycle.runtime !== "native" && lifecycle.visibility === "public" && (lifecycle.owner || lifecycle.seat) &&
            <PostgameRecapControls key={gameId} gameId={gameId} onOpen={onExit} />}
          <button type="button" className="secondary-button" onClick={() => {
            clearTriggerResponses(gameId);
            setNotice("Remembered trigger responses cleared.");
          }}>Clear trigger responses</button>
          {lifecycle?.can_stop && (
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
        </GameMenu>}
      </div>
    </div>
  );
}
