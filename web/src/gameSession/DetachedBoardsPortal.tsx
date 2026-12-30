import type { CSSProperties, Dispatch, SetStateAction } from "react";
import { createPortal } from "react-dom";
import type { GameLifecycle } from "../api.ts";
import type { JsonValue } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { CardInspector } from "../CardSurface.tsx";
import { PlayerBoard } from "../PlayerBoard.tsx";
import { StackPanel } from "../StackPanel.tsx";
import { TargetArrowLayer } from "../TargetArrowLayer.tsx";
import { CompanionHeader, CompanionMarkers } from "../CompanionLinks.tsx";
import { sanitizeFaceDownCard } from "../table/session/nativeQuoteDomains.ts";
import { effectiveCardScale, type TablePreferences } from "../tablePreferences.ts";
import type { TableObjectSelection } from "../PublicActionDraft.tsx";
import type { CombatAim, CombatLink } from "../combatPresentation.ts";
import type {
  SessionArrowSeats,
  SessionBoardAttachments,
  SessionCompanionLinks,
  SessionEnteringAttackers,
  SessionLoopPlayback,
  SessionTargetZones,
} from "./types.ts";

export function DetachedBoardsPortal({
  host,
  tabletop,
  colorStyle,
  tableStyle,
  orderedPlayers,
  detached,
  links,
  opponents,
  boardPlayer,
  activeSeat,
  prioritySeat,
  lifecycle,
  view,
  labelFor,
  boardAttachments,
  tablePreferences,
  inspectDetached,
  choiceRef,
  detachedTargets,
  combatPriorityRefs,
  entering,
  publicSelection,
  selectedCardRef,
  hasStack,
  stack,
  stackPositions,
  detachedTraceStackId,
  setDetachedTraceStackId,
  setDetachedStackFocus,
  loopPlayback,
  detachedInspection,
  draftSource,
  detachedStack,
  detachedTraceOrigin,
  zones,
  combatArrows,
  attackAim,
  arrowSeats,
}: {
  host: HTMLElement;
  tabletop: boolean;
  colorStyle: CSSProperties | undefined;
  tableStyle: CSSProperties;
  orderedPlayers: readonly (readonly [string, JsonValue])[];
  detached: ReadonlySet<string>;
  links: SessionCompanionLinks;
  opponents: readonly (readonly [string, JsonValue])[];
  boardPlayer: (seat: string, player: JsonValue) => Record<string, JsonValue>;
  activeSeat: string;
  prioritySeat: string;
  lifecycle: GameLifecycle | null;
  view: ProjectedView;
  labelFor: (ref: string) => string;
  boardAttachments: SessionBoardAttachments;
  tablePreferences: TablePreferences;
  inspectDetached: (card: JsonValue) => void;
  choiceRef: string | undefined;
  detachedTargets: string[];
  combatPriorityRefs: ReadonlySet<string>;
  entering: SessionEnteringAttackers;
  publicSelection: TableObjectSelection | null;
  selectedCardRef: string;
  hasStack: boolean;
  stack: JsonValue[];
  stackPositions: Map<string, number>;
  detachedTraceStackId: string;
  setDetachedTraceStackId: Dispatch<SetStateAction<string>>;
  setDetachedStackFocus: Dispatch<SetStateAction<string>>;
  loopPlayback: SessionLoopPlayback;
  detachedInspection: JsonValue | null;
  draftSource: string;
  detachedStack: Record<string, JsonValue>;
  detachedTraceOrigin: unknown;
  zones: SessionTargetZones;
  combatArrows: CombatLink[];
  attackAim: CombatAim | undefined;
  arrowSeats: SessionArrowSeats;
}) {
  return createPortal(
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
              selection={entering?.selection ?? publicSelection} selectedCardRef={selectedCardRef} dropEnabled={false} getDraggedCard={() => ""} dragRelease={0} />)}
        </section>
        <aside className="table-sidebar" aria-label="Stack and card viewer">
          {(!tabletop || hasStack) && <StackPanel stack={stack} view={view} labelFor={labelFor} positions={stackPositions} targets={detachedTargets}
            traceRef={detachedTraceStackId} onTraceItem={setDetachedTraceStackId}
            onFocusItem={setDetachedStackFocus} onInspect={inspectDetached} selection={publicSelection} />}
          {!loopPlayback && <CardInspector value={detachedInspection ? sanitizeFaceDownCard(detachedInspection, view.principal) ?? detachedInspection : null} view={view} showCurrentKeywords={tabletop} />}
        </aside>
      </div>
      <TargetArrowLayer links={links} sourceRef={tabletop && draftSource ? "" : String(detachedStack.id ?? "")} targets={detachedTargets} candidates={[]}
        traceOrigin={!draftSource && typeof detachedTraceOrigin === "string" ? detachedTraceOrigin : undefined}
        zones={zones} stackPositions={stackPositions} combatLinks={combatArrows} combatAim={attackAim} seats={arrowSeats} host={host} />
    </main>, host
  );
}
