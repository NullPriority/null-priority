import type { CSSProperties, Dispatch, MutableRefObject, ReactNode, RefObject, SetStateAction } from "react";
import type { GameLifecycle } from "../api.ts";
import type { JsonValue, LegalAction } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { PlayerBoard } from "../PlayerBoard.tsx";
import { TableResizeHandle } from "../TableResizeHandle.tsx";
import { tableSeat } from "../SeatLabel.tsx";
import { effectiveCardScale, type OpponentView, type RightRailPanel, type TablePreferences } from "../tablePreferences.ts";
import type { TableObjectSelection } from "../PublicActionDraft.tsx";
import type { OpenTableZone } from "../TableZones.tsx";
import type { SessionBattlefieldAttacks, SessionBoardAttachments, SessionSettingsControls } from "./types.ts";

export function ClassicTableWorkspace({
  hasStack,
  showRail,
  watchBoardView,
  showOpponentControls,
  compactBoards,
  ownSeat,
  showOwnOnly,
  dismissRestoredBattlefields,
  setCompactOwnBoard,
  opponents,
  opponentView,
  selectOpponent,
  opponentTargets,
  detached,
  openBoardsWindow,
  detachBoards,
  tableSizeControl,
  stackToggleRef,
  stackLength,
  toggleStackRail,
  isSpectator,
  singleOpponent,
  showOpponentsOnly,
  opponentStyle,
  spectatorSeat,
  mainOpponents,
  ownEliminated,
  activeBoards,
  boardPlayer,
  activeSeat,
  prioritySeat,
  lifecycle,
  isBoardHidden,
  view,
  labelFor,
  cardActions,
  boardAttachments,
  tablePreferences,
  selectPermanentActions,
  chooseCardAction,
  setInspectedCard,
  pinInspector,
  choiceRef,
  stackTargets,
  combatPriorityRefs,
  publicSelection,
  battlefieldAttacks,
  selectedCardRef,
  setZoneBrowser,
  dropEnabled,
  handleCardDrop,
  draggedCardRef,
  dragRelease,
  railPanel,
  setTablePreference,
}: {
  hasStack: boolean;
  showRail: boolean;
  watchBoardView: ReactNode;
  showOpponentControls: boolean;
  compactBoards: boolean;
  ownSeat: string;
  showOwnOnly: boolean;
  dismissRestoredBattlefields: () => void;
  setCompactOwnBoard: Dispatch<SetStateAction<boolean>>;
  opponents: readonly (readonly [string, JsonValue])[];
  opponentView: OpponentView;
  selectOpponent: (next: OpponentView) => void;
  opponentTargets: (seat: string, player: JsonValue) => number;
  detached: ReadonlySet<string>;
  openBoardsWindow: () => boolean;
  detachBoards: ReactNode;
  tableSizeControl: ReactNode;
  stackToggleRef: RefObject<HTMLButtonElement | null>;
  stackLength: number;
  toggleStackRail: () => void;
  isSpectator: boolean;
  singleOpponent: boolean;
  showOpponentsOnly: boolean;
  opponentStyle: CSSProperties | undefined;
  spectatorSeat: string;
  mainOpponents: readonly (readonly [string, JsonValue])[];
  ownEliminated: boolean;
  activeBoards: readonly (readonly [string, JsonValue])[];
  boardPlayer: (seat: string, player: JsonValue) => Record<string, JsonValue>;
  activeSeat: string;
  prioritySeat: string;
  lifecycle: GameLifecycle | null;
  isBoardHidden: (seat: string) => boolean;
  view: ProjectedView;
  labelFor: (ref: string) => string;
  cardActions: LegalAction[];
  boardAttachments: SessionBoardAttachments;
  tablePreferences: TablePreferences;
  selectPermanentActions: (actions: LegalAction[], card: JsonValue, opener?: HTMLElement) => void;
  chooseCardAction: (actions: LegalAction[], card: JsonValue, opener?: HTMLElement) => void;
  setInspectedCard: Dispatch<SetStateAction<JsonValue | null>>;
  pinInspector: (value: JsonValue | null) => void;
  choiceRef: string | undefined;
  stackTargets: string[];
  combatPriorityRefs: ReadonlySet<string>;
  publicSelection: TableObjectSelection | null;
  battlefieldAttacks: SessionBattlefieldAttacks;
  selectedCardRef: string;
  setZoneBrowser: Dispatch<SetStateAction<OpenTableZone | null>>;
  dropEnabled: boolean;
  handleCardDrop: (cardRef: string) => void;
  draggedCardRef: MutableRefObject<string>;
  dragRelease: number;
  railPanel: (panel: RightRailPanel) => ReactNode;
  setTablePreference: SessionSettingsControls["setTablePreference"];
}) {
  return (
    <div className={`table-workspace main-table-workspace has-stack-rail${hasStack && showRail ? " has-active-stack" : ""}`}>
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
                  if (detached.has(seat)) { openBoardsWindow(); return; }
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
          aria-label={hasStack ? `${showRail ? "Minimize" : "Expand"} stack (${stackLength} ${stackLength === 1 ? "item" : "items"})` : undefined}
          onClick={toggleStackRail}>{showRail ? "Hide stack" : hasStack ? `Show stack (${stackLength})` : "Show stack"}</button>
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
            onOpenZone={(zoneSeat, zone) => setZoneBrowser({ seat: zoneSeat, zone })}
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
  );
}
