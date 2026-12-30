import type { RefObject } from "react";
import { CardInspector } from "../../CardSurface";
import { record } from "../../choices";
import { SeatLabel } from "../../SeatLabel";
import type { JsonValue, LegalAction } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import { ActionChoiceButtons } from "./ActionChoiceButtons";
import {
  extractNativeCardSurfaceMetadata,
  isUnauthorizedFaceDownCard,
  safeCardTitle,
  sanitizeFaceDownCard,
} from "./nativeQuoteDomains.ts";

export function SessionInspectionDialog({ activations, card, view, seat, dialogRef, close }: {
  activations?: import("../inspection/InlineActivation").ActivationControls;
  card: JsonValue | null | undefined;
  view: ProjectedView;
  seat?: string;
  dialogRef: RefObject<HTMLElement | null>;
  close: () => void;
}) {
  const safeCard = card ? sanitizeFaceDownCard(card, view.principal) : card;
  const hiddenCard = isUnauthorizedFaceDownCard(card ?? undefined, view.principal);
  const cardCid = !hiddenCard && safeCard ? record(safeCard).cid : undefined;
  const cardDef = typeof cardCid === "string" && cardCid ? view.definitions[cardCid] : undefined;
  const meta = extractNativeCardSurfaceMetadata(safeCard ?? undefined, view.principal, cardDef);
  const title = safeCard ? safeCardTitle(safeCard, view.principal, "Card no longer visible") : "Card no longer visible";
  const showMeta = Boolean(
    meta && (
      meta.isKindred
      || meta.copyLabel
      || meta.saga
      || meta.battle?.seat
      || meta.highlightedKeywords.length > 0
    ),
  );
  return <div className="choice-overlay" role="presentation" onMouseDown={event => {
    if (event.target === event.currentTarget) close();
  }}>
    <section ref={dialogRef} className="choice-dialog card-preview-dialog" data-seat={seat}
      role="dialog" aria-modal="true" aria-label={"Card viewer: " + title}>
      <header>
        <div>
          <SeatLabel seat={seat} />
          <h2>{title}</h2>
          {showMeta && meta && <div className="inspection-surface-meta">
            {meta.isKindred && <span data-meta-kind="kindred">Kindred</span>}
            {meta.copyLabel && <span data-meta-kind="copy">{meta.copyLabel}</span>}
            {meta.saga && (
              <span data-meta-kind="saga" data-final-ready={meta.saga.finalReady || undefined}>
                Saga {meta.saga.finalChapter ? `${meta.saga.numeral}/${meta.saga.finalChapter}` : meta.saga.numeral}
              </span>
            )}
            {meta.battle?.seat && (
              <span data-meta-kind="battle-protector">
                Protector · Seat {meta.battle.seat}{meta.battle.defense !== undefined ? ` (${meta.battle.defense})` : ""}
              </span>
            )}
            {meta.highlightedKeywords.slice(0, 6).map(keyword => (
              <span key={keyword} data-meta-kind="keyword">{keyword}</span>
            ))}
          </div>}
        </div>
        <button type="button" className="secondary-button" onClick={close}>Close</button>
      </header>
      {safeCard && <CardInspector activations={activations} value={safeCard} view={view} expanded boardPrint={!!activations} showCurrentKeywords />}
    </section>
  </div>;
}

export function ClassicActionDialog({ choices, seat, loyalty, manualMana, dialogRef, choose, cancel, cards, definitions, principal }: {
  choices: readonly LegalAction[];
  seat?: string;
  loyalty: boolean;
  manualMana: boolean;
  dialogRef: RefObject<HTMLElement | null>;
  choose: (action: LegalAction, opener: HTMLButtonElement) => void;
  cancel: () => void;
  cards?: ReadonlyMap<string, JsonValue>;
  definitions?: Readonly<Record<string, Record<string, JsonValue>>>;
  principal?: string;
}) {
  return <div className="choice-overlay" role="presentation" onMouseDown={event => {
    if (event.target === event.currentTarget) cancel();
  }}>
    <section ref={dialogRef} className="choice-dialog action-picker" data-seat={seat}
      role="dialog" aria-modal="true" aria-labelledby="action-picker-title">
      <header>
        <div><SeatLabel seat={seat} />
          <h2 id="action-picker-title">{loyalty ? "Choose a loyalty ability" : "How should this card be used?"}</h2>
        </div>
        <button type="button" className="secondary-button" onClick={cancel}>Cancel</button>
      </header>
      <ActionChoiceButtons options={choices} choose={choose} manualMana={manualMana} cards={cards} definitions={definitions} principal={principal} />
    </section>
  </div>;
}
