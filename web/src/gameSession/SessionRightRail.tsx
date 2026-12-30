import type { Dispatch, RefObject, SetStateAction } from "react";
import type { JsonValue } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import type { PublicGameEvent } from "../api.ts";
import { asRecord } from "../CardSurface.tsx";
import { StackPanel } from "../StackPanel.tsx";
import { RecentActivity } from "../RecentActivity.tsx";
import { projectedActivityEvents, recordedPublicEventSummary } from "../activityPresentation.ts";
import { TableCardViewer } from "../TableCardViewer.tsx";
import { sanitizeFaceDownCard } from "../table/session/nativeQuoteDomains.ts";
import type { TableObjectSelection } from "../PublicActionDraft.tsx";
import type { RightRailPanel, TablePreferences } from "../tablePreferences.ts";
import type {
  SessionControlsFor,
  SessionInspectionOwner,
  SessionPermanentViewer,
  SessionRelatedCards,
  SessionResultPanel,
  SessionSettingsControls,
  SessionViewerSizing,
} from "./types.ts";

export function renderSessionStackPanel({
  fullScreen,
  stack,
  currentView,
  labelFor,
  tabletop,
  stackPositions,
  draftSource,
  stackTargets,
  traceStackId,
  setTraceStackId,
  setFocusedStackId,
  toggleStackRail,
  stackToggleRef,
  setInspectedCard,
  publicSelection,
  setActivityFullscreen,
  pinInspector,
}: {
  fullScreen: boolean;
  stack: JsonValue[];
  currentView: ProjectedView;
  labels?: ReadonlyMap<string, string>;
  labelFor: (ref: string) => string;
  tabletop: boolean;
  stackPositions: Map<string, number>;
  draftSource: string;
  stackTargets: string[];
  traceStackId: string;
  setTraceStackId: (id: string) => void;
  setFocusedStackId: (id: string) => void;
  toggleStackRail: () => void;
  stackToggleRef: RefObject<HTMLButtonElement | null>;
  setInspectedCard: (card: JsonValue | null) => void;
  publicSelection: TableObjectSelection | null;
  setActivityFullscreen: (open: boolean) => void;
  pinInspector: (value: JsonValue | null) => void;
}) {
  return <StackPanel key="stack" stack={stack} view={currentView} labelFor={labelFor}
    rowLabel={id => labelFor(id)} compact={tabletop && !fullScreen}
    positions={stackPositions} targets={draftSource ? [] : stackTargets}
    traceRef={traceStackId} onTraceItem={setTraceStackId}
    onFocusItem={setFocusedStackId} onMinimize={fullScreen ? undefined : () => {
      toggleStackRail();
      stackToggleRef.current?.focus();
    }}
    onInspect={card => setInspectedCard(card ? sanitizeFaceDownCard(card, currentView.principal) ?? card : null)} selection={publicSelection}
    onOpenInspector={(card) => {
      if (fullScreen) setActivityFullscreen(false);
      pinInspector(card ? sanitizeFaceDownCard(card, currentView.principal) ?? card : null);
    }} />;
}

export function renderSessionRailPanel({
  panel,
  activityFullscreen,
  renderStack,
  currentView,
  logHistory,
  logStartLabel,
  tabletop,
  visibleCards,
  describeEvent,
  players,
  latestTurn,
  setInspectedCard,
  activityCollapsed,
  setActivityCollapsed,
  tablePreferences,
  setActivityFullscreen,
  activityDialogHost,
  showContextual,
  contextualSurface,
  focusCurrentChoice,
  openActivityWindow,
  hasStack,
  activityHost,
  closeActivityWindow,
  controlsFor,
  sizing,
  inspectionTarget,
  guidedReader,
  choiceCard,
  inspection,
  relatedCards,
  abilityCard,
  setTablePreference,
  pinInspector,
  selectedAction,
  permanent,
}: {
  panel: RightRailPanel;
  activityFullscreen: boolean;
  renderStack: (fullScreen: boolean) => ReturnType<typeof renderSessionStackPanel>;
  currentView: ProjectedView;
  logHistory: SessionResultPanel["history"];
  logStartLabel: string;
  tabletop: boolean;
  visibleCards: Map<string, JsonValue>;
  describeEvent: (event: PublicGameEvent) => string;
  players: Record<string, JsonValue>;
  latestTurn: number;
  setInspectedCard: (card: JsonValue | null) => void;
  activityCollapsed: boolean;
  setActivityCollapsed: Dispatch<SetStateAction<boolean>>;
  tablePreferences: TablePreferences;
  setActivityFullscreen: (open: boolean) => void;
  activityDialogHost: RefObject<HTMLElement | null>;
  showContextual: boolean;
  contextualSurface: string | undefined;
  focusCurrentChoice: () => void;
  openActivityWindow: () => boolean;
  hasStack: boolean;
  activityHost: HTMLElement | null;
  closeActivityWindow: () => void;
  controlsFor: SessionControlsFor | undefined;
  sizing: SessionViewerSizing;
  inspectionTarget: JsonValue | null;
  guidedReader: JsonValue | undefined;
  choiceCard: JsonValue | undefined;
  inspection: SessionInspectionOwner;
  relatedCards: SessionRelatedCards | undefined;
  abilityCard: JsonValue | undefined;
  setTablePreference: SessionSettingsControls["setTablePreference"];
  pinInspector: (value: JsonValue | null) => void;
  selectedAction: unknown;
  permanent: SessionPermanentViewer;
}) {
  if (panel === "stack") return activityFullscreen ? null : renderStack(false);
  if (panel === "activity") {
    const recent = projectedActivityEvents(currentView);
    const events = activityFullscreen ? logHistory.events : recent;
    const recentActivity = <RecentActivity key={panel} events={events} impactFacts={tabletop ? currentView.events : undefined} history={activityFullscreen ? { ...logHistory, startLabel: logStartLabel } : undefined}
      cards={visibleCards} describeEvent={describeEvent} seatTurns={players} latestTurn={latestTurn}
      onInspect={(card, wasPublic) => {
        const safe = sanitizeFaceDownCard(card, currentView.principal) ?? card;
        setInspectedCard(wasPublic ? { ...asRecord(safe), activity: true } : safe);
      }}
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
      seatTurns={seatTurns} latestTurn={latestTurn} detachedHost={activityHost}
      showPanel={false} fullScreen onFullScreenChange={closeActivityWindow} /></>;
  }
  const safeInspectionTarget = inspectionTarget ? sanitizeFaceDownCard(inspectionTarget, currentView.principal) ?? inspectionTarget : null;
  const safeChoiceCard = choiceCard ? sanitizeFaceDownCard(choiceCard, currentView.principal) ?? choiceCard : undefined;
  const safeAbilityCard = abilityCard ? sanitizeFaceDownCard(abilityCard, currentView.principal) ?? abilityCard : undefined;
  const safeInspectionCard = inspection.card ? sanitizeFaceDownCard(inspection.card, currentView.principal) ?? inspection.card : undefined;
  const safeReadingCard = inspection.readingCard ? sanitizeFaceDownCard(inspection.readingCard, currentView.principal) ?? inspection.readingCard : undefined;
  return <TableCardViewer controlsFor={controlsFor} sizing={sizing} key={panel} value={safeInspectionTarget} view={currentView} collapsed={!guidedReader && tablePreferences.inspectorCollapsed && !safeChoiceCard}
    meridian={tabletop} locked={!!guidedReader || inspection.locked}
    relations={relatedCards} relatedFocus={safeAbilityCard ?? safeInspectionCard ?? safeChoiceCard ?? (inspectionTarget === inspection.readingCard ? safeReadingCard : undefined)}
    onToggle={() => setTablePreference("inspectorCollapsed", !tablePreferences.inspectorCollapsed)}
    onExpand={() => pinInspector(safeInspectionTarget)} onExpandRelated={pinInspector}
    onPin={tabletop && safeInspectionTarget ? anchor => {
      if (safeAbilityCard) { if (!selectedAction) permanent.clear(); return; }
      const ref = asRecord(safeInspectionTarget).id;
      if (typeof ref === "string") inspection.channel.togglePin(ref, anchor);
    } : undefined} pinned={Boolean(safeAbilityCard || inspection.pinned)} />;
}
