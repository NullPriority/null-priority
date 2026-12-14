import type { RefObject } from "react";
import { cardName, CardInspector } from "../../CardSurface";
import { SeatLabel } from "../../SeatLabel";
import type { JsonValue, LegalAction } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import { ActionChoiceButtons } from "./ActionChoiceButtons";

export function SessionInspectionDialog({ activations, card, view, seat, dialogRef, close }: {
  activations?: import("../inspection/InlineActivation").ActivationControls;
  card: JsonValue | null | undefined;
  view: ProjectedView;
  seat?: string;
  dialogRef: RefObject<HTMLElement | null>;
  close: () => void;
}) {
  const title = card ? cardName(card) : "Card no longer visible";
  return <div className="choice-overlay" role="presentation" onMouseDown={event => {
    if (event.target === event.currentTarget) close();
  }}>
    <section ref={dialogRef} className="choice-dialog card-preview-dialog" data-seat={seat}
      role="dialog" aria-modal="true" aria-label={"Card viewer: " + title}>
      <header>
        <div><SeatLabel seat={seat} /><h2>{title}</h2></div>
        <button type="button" className="secondary-button" onClick={close}>Close</button>
      </header>
      {card && <CardInspector activations={activations} value={card} view={view} expanded boardPrint={!!activations} showCurrentKeywords />}
    </section>
  </div>;
}

export function ClassicActionDialog({ choices, seat, loyalty, manualMana, dialogRef, choose, cancel }: {
  choices: readonly LegalAction[];
  seat?: string;
  loyalty: boolean;
  manualMana: boolean;
  dialogRef: RefObject<HTMLElement | null>;
  choose: (action: LegalAction, opener: HTMLButtonElement) => void;
  cancel: () => void;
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
      <ActionChoiceButtons options={choices} choose={choose} manualMana={manualMana} />
    </section>
  </div>;
}
