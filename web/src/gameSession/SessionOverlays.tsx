import type { Dispatch, ReactNode, RefObject, SetStateAction } from "react";
import type { JsonValue, LegalAction } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { FloatingCardPreview } from "../CardSurface.tsx";
import { PinnedPermanent } from "../table/inspection/PinnedPermanent.tsx";
import { PinnedTableViewer } from "../TableCardViewer.tsx";
import { type OpenTableZone, ZoneBrowser } from "../TableZones.tsx";
import { TargetArrowLayer } from "../TargetArrowLayer.tsx";
import { CompanionMarkers } from "../CompanionLinks.tsx";
import { ClassicActionDialog, SessionInspectionDialog } from "../table/session/SessionDialogs.tsx";
import { sanitizeFaceDownCard } from "../table/session/nativeQuoteDomains.ts";
import type { TableObjectSelection } from "../PublicActionDraft.tsx";
import type { CombatAim, CombatLink } from "../combatPresentation.ts";
import type {
  SessionArrowSeats,
  SessionFieldChoice,
  SessionChooseAction,
  SessionCompanionLinks,
  SessionControlsFor,
  SessionDecisionSeat,
  SessionEnteringAttackers,
  SessionInspectionOwner,
  SessionLoopPlayback,
  SessionMeridianCombat,
  SessionPermanentViewer,
  SessionPublicStep,
  SessionQueuedResponse,
  SessionSpellTravel,
  SessionTargetZones,
} from "./types.ts";

export function SessionOverlays({
  loopPlayback,
  zoneBrowser,
  boardPlayer,
  players,
  zoneDialogRef,
  view,
  publicSelection,
  visibleCards,
  selectedCardRef,
  actionsForCard,
  actionDisabled,
  tabletop,
  setZoneBrowser,
  chooseCardAction,
  selectCardActions,
  pinnedCardRef,
  responseQueue,
  showPublicDraft,
  meridianCombat,
  previewCard,
  previewRef,
  abilityCard,
  inspection,
  fieldHover,
  controlsFor,
  permanent,
  keyboardPinnedCard,
  closeKeyboardPinnedCard,
  pinnedCard,
  inspectionSeat,
  previewDialogRef,
  setPinnedCardRef,
  isSpectator,
  actionChoices,
  decisionSeat,
  choosingLoyaltyAbility,
  manualMana,
  actionPickerRef,
  chooseAction,
  setActionChoices,
  confirmConcession,
  dismissChoice,
  renderStagedChoice,
  spellTravel,
  links,
  boardsWindowHost,
  draftSource,
  stackSource,
  abilityOrigin,
  boardChoice,
  currentStep,
  draftTargets,
  stackTargets,
  traceOrigin,
  zones,
  stackPositions,
  combatArrows,
  attackAim,
  arrowSeats,
}: {
  loopPlayback: SessionLoopPlayback;
  zoneBrowser: OpenTableZone | null;
  boardPlayer: (seat: string, player: JsonValue) => Record<string, JsonValue>;
  players: Record<string, JsonValue>;
  zoneDialogRef: RefObject<HTMLElement | null>;
  view: ProjectedView;
  publicSelection: TableObjectSelection | null;
  visibleCards?: ReadonlyMap<string, JsonValue>;
  selectedCardRef: string;
  actionsForCard: (ref: string) => LegalAction[];
  actionDisabled: boolean;
  tabletop: boolean;
  setZoneBrowser: Dispatch<SetStateAction<OpenTableZone | null>>;
  chooseCardAction: (actions: LegalAction[], card: JsonValue, opener?: HTMLElement) => void;
  selectCardActions: (actions: LegalAction[], card: JsonValue, opener?: HTMLElement) => void;
  pinnedCardRef: string | null;
  responseQueue: SessionQueuedResponse;
  showPublicDraft: boolean;
  meridianCombat: SessionMeridianCombat | SessionEnteringAttackers;
  previewCard: JsonValue | undefined;
  previewRef: string | undefined;
  abilityCard: JsonValue | undefined;
  inspection: SessionInspectionOwner;
  fieldHover: { ref: string; anchor: HTMLElement } | undefined;
  controlsFor: SessionControlsFor | undefined;
  permanent: SessionPermanentViewer;
  keyboardPinnedCard: JsonValue | null;
  closeKeyboardPinnedCard: () => void;
  pinnedCard: JsonValue | null | undefined;
  inspectionSeat: SessionDecisionSeat;
  previewDialogRef: RefObject<HTMLElement | null>;
  setPinnedCardRef: Dispatch<SetStateAction<string | null>>;
  isSpectator: boolean;
  actionChoices: LegalAction[];
  decisionSeat: SessionDecisionSeat;
  choosingLoyaltyAbility: boolean;
  manualMana: boolean;
  actionPickerRef: RefObject<HTMLElement | null>;
  chooseAction: SessionChooseAction;
  setActionChoices: Dispatch<SetStateAction<LegalAction[]>>;
  confirmConcession: boolean;
  dismissChoice: () => void;
  renderStagedChoice: () => ReactNode;
  spellTravel: SessionSpellTravel;
  links: SessionCompanionLinks;
  boardsWindowHost: HTMLElement | null;
  draftSource: string;
  stackSource: string;
  abilityOrigin: unknown;
  boardChoice: SessionFieldChoice;
  currentStep: SessionPublicStep | undefined;
  draftTargets: string[];
  stackTargets: string[];
  traceOrigin: unknown;
  zones: SessionTargetZones;
  stackPositions: Map<string, number>;
  combatArrows: CombatLink[];
  attackAim: CombatAim | undefined;
  arrowSeats: SessionArrowSeats;
}) {
  return (
    <>
      {!loopPlayback && zoneBrowser && <ZoneBrowser key={`${zoneBrowser.seat}-${zoneBrowser.zone}`} opened={zoneBrowser}
        player={boardPlayer(zoneBrowser.seat, players[zoneBrowser.seat])} dialogRef={zoneDialogRef} view={view}
        selection={publicSelection} selectedCardRef={selectedCardRef} actionsForCard={actionsForCard}
        actionDisabled={actionDisabled} allowVisibleOffers={tabletop} onClose={() => setZoneBrowser(null)}
        onIntent={(actions, card) => { setZoneBrowser(null); (tabletop ? chooseCardAction : selectCardActions)(actions, card); }} />}
      {tabletop && !loopPlayback && !pinnedCardRef && !responseQueue.intent && !zoneBrowser &&
        !showPublicDraft && !boardChoice?.source && !meridianCombat && previewCard && previewRef &&
        <PinnedPermanent key={previewRef} source={previewRef} card={sanitizeFaceDownCard(previewCard, view.principal) ?? previewCard} view={view}
          pinned={Boolean(abilityCard)} locked={inspection.locked} hoverAnchor={abilityCard ? undefined : fieldHover?.anchor}
          controls={controlsFor?.(previewCard)} close={permanent.clear} />}
      {!loopPlayback && !abilityCard && inspection.contextual?.role === "mention" &&
        inspection.contextual.anchor.isConnected && inspection.card &&
        <FloatingCardPreview anchor={inspection.contextual.anchor} value={sanitizeFaceDownCard(inspection.card, view.principal) ?? inspection.card} view={view} />}
      {!tabletop && keyboardPinnedCard && <PinnedTableViewer value={sanitizeFaceDownCard(keyboardPinnedCard, view.principal) ?? keyboardPinnedCard} view={view} onClose={closeKeyboardPinnedCard} />}
      {!loopPlayback && pinnedCardRef && <SessionInspectionDialog activations={controlsFor?.(pinnedCard)} card={pinnedCard} view={view} seat={inspectionSeat}
        dialogRef={previewDialogRef} close={() => setPinnedCardRef(null)} />}
      {!tabletop && !isSpectator && actionChoices.length > 0 && <ClassicActionDialog choices={actionChoices}
        seat={decisionSeat} loyalty={choosingLoyaltyAbility} manualMana={manualMana} dialogRef={actionPickerRef}
        choose={chooseAction} cancel={() => setActionChoices([])} cards={visibleCards} definitions={view.definitions} principal={view.principal} />}
      {!isSpectator && confirmConcession && <div className="choice-overlay" role="presentation" onMouseDown={(event) => {
        if (event.target === event.currentTarget) dismissChoice();
      }}>{renderStagedChoice()}</div>}
      {spellTravel.overlay}
      {links.length > 0 && <CompanionMarkers links={links} other={boardsWindowHost?.ownerDocument.defaultView ?? null} />}
      <TargetArrowLayer links={links} sourceRef={draftSource || stackSource} movingSource={spellTravel.movingRef}
        abilityOrigin={!draftSource && typeof abilityOrigin === "string" ? abilityOrigin : undefined}
        draftAim={Boolean(boardChoice?.enabled && boardChoice.source && !boardChoice.ref ||
          tabletop && currentStep?.group && currentStep.selected.length < currentStep.maximum)}
        targets={draftSource ? draftTargets : stackTargets} candidates={currentStep?.group || boardChoice?.enabled && boardChoice.source ? publicSelection?.refs ?? [] : []}
        traceOrigin={!draftSource && typeof traceOrigin === "string" ? traceOrigin : undefined}
        zones={zones} stackPositions={stackPositions} combatLinks={combatArrows} combatAim={attackAim} seats={arrowSeats} />
    </>
  );
}
