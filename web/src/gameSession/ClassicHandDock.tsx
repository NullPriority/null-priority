import type { Dispatch, MutableRefObject, ReactNode, SetStateAction } from "react";
import type { GameLifecycle } from "../api.ts";
import type { JsonValue, LegalAction } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { actionTitle } from "../tablePresentation.ts";
import { safeCardTitle, sanitizeFaceDownCard } from "../table/session/nativeQuoteDomains.ts";
import { HandRail, HandWidthDivider } from "../HandRail.tsx";
import { ManaText } from "../ManaText.tsx";
import type { HandZoneOffer } from "../handZoneOffers.ts";
import type { TableObjectSelection } from "../PublicActionDraft.tsx";
import { MAX_HAND_PANEL_HEIGHT, MIN_HAND_PANEL_HEIGHT, type TablePreferences } from "../tablePreferences.ts";
import type { SessionChooseAction, SessionPendingRetry, SessionSettingsControls } from "./types.ts";

export function ClassicHandDock({
  handCollapsed,
  hand,
  handManuallyCollapsed,
  setHandManuallyCollapsed,
  compactInspector,
  cardContext,
  setCardContext,
  contextualActions,
  selectedExplanation,
  submitting,
  pendingRetry,
  connection,
  lifecycle,
  chooseAction,
  pinInspector,
  tablePreferences,
  zoneOffers,
  view,
  publicSelection,
  selectedCardRef,
  choiceRef,
  actionsForCard,
  selectCardActions,
  setTablePreference,
  setInspectedCard,
  draggedCardRef,
  handleCardDrop,
  isTerminal,
  resizeHandWidth,
  toggleHandWidthFit,
}: {
  handCollapsed: boolean;
  hand: JsonValue[];
  handManuallyCollapsed: boolean;
  setHandManuallyCollapsed: Dispatch<SetStateAction<boolean>>;
  compactInspector: ReactNode;
  cardContext: JsonValue | null;
  setCardContext: Dispatch<SetStateAction<JsonValue | null>>;
  contextualActions: LegalAction[];
  selectedExplanation: Record<string, JsonValue>;
  submitting: boolean;
  pendingRetry: SessionPendingRetry;
  connection: string;
  lifecycle: GameLifecycle | null;
  chooseAction: SessionChooseAction;
  pinInspector: (value: JsonValue | null) => void;
  tablePreferences: TablePreferences;
  zoneOffers: Map<string, HandZoneOffer>;
  view: ProjectedView;
  publicSelection: TableObjectSelection | null;
  selectedCardRef: string;
  choiceRef: string | undefined;
  actionsForCard: (ref: string) => LegalAction[];
  selectCardActions: (actions: LegalAction[], card: JsonValue, opener?: HTMLElement) => void;
  setTablePreference: SessionSettingsControls["setTablePreference"];
  setInspectedCard: Dispatch<SetStateAction<JsonValue | null>>;
  draggedCardRef: MutableRefObject<string>;
  handleCardDrop: (cardRef: string) => void;
  isTerminal: boolean;
  resizeHandWidth: (width: number) => void;
  toggleHandWidthFit: () => void;
}) {
  return (
    <div className="hand-and-zones">
      {handCollapsed && (
        <section className="hand-panel-collapsed" data-testid="hand-panel-collapsed">
          <span>Your hand · {hand.length} cards</span>
          {handManuallyCollapsed && <button type="button" className="link-button" onClick={() => setHandManuallyCollapsed(false)}>Show hand</button>}
          {compactInspector}
        </section>
      )}
      {!handCollapsed && <section className="hand-panel" data-testid="hand-panel" data-resizable="true">
        <header><h2>Your hand</h2><div className="hand-panel-controls">
          <span className="zone-count">{hand.length} cards</span>{!cardContext && compactInspector}
          <button type="button" className="link-button" onClick={() => setHandManuallyCollapsed(true)}>Collapse</button>
        </div></header>
        {cardContext && (() => {
          const safeContext = sanitizeFaceDownCard(cardContext, view.principal) ?? cardContext;
          return (
          <div className="selected-card-actions" data-testid="selected-card-actions">
            <div>
              <strong>{safeCardTitle(safeContext, view.principal)}</strong>
              {contextualActions.length === 0 && <small>{typeof selectedExplanation.message === "string" ? selectedExplanation.message : "No action is available for this card right now."}</small>}
            </div>
            <div className="selected-card-action-buttons">
              {contextualActions.map((action) => (
                <button type="button" key={action.id} disabled={submitting || Boolean(pendingRetry) || connection !== "LIVE" || lifecycle?.status !== "active"} onClick={() => chooseAction(action)}>
                  <ManaText text={actionTitle(action)} />
                </button>
              ))}
              <button type="button" className="secondary-button" onClick={() => pinInspector(safeContext)}>Inspect</button>
              <button type="button" className="secondary-button" onClick={() => setCardContext(null)}>Close</button>
            </div>
          </div>
          );
        })()}
        <HandRail cards={hand} artFocused={tablePreferences.handArtFocused} zoneOffers={zoneOffers} view={view} selection={publicSelection}
          selectedRef={selectedCardRef} highlightedRef={choiceRef} actionsForCard={actionsForCard} onIntent={selectCardActions}
          onResize={(height) => setTablePreference("handPanelHeight", Math.max(MIN_HAND_PANEL_HEIGHT, Math.min(MAX_HAND_PANEL_HEIGHT, height)))}
          onInspect={setInspectedCard} onDrag={(ref) => { draggedCardRef.current = ref ?? ""; }} onDrop={handleCardDrop} />
      </section>}
      {!handCollapsed && !isTerminal &&
        <HandWidthDivider width={tablePreferences.handWidth} onResize={resizeHandWidth} onToggleFit={toggleHandWidthFit} />}
    </div>
  );
}
