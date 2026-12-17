import type { FormEventHandler, RefObject } from "react";
import type { DecisionPresentation } from "../../AdaptiveDecisionSurface";
import { AbilitySummary } from "../../tabletop/AbilitySummary";
import { isFacePayment } from "../../tabletop/compactPayment";
import { cardName } from "../../CardSurface";
import { choiceRules, ChoiceFormView } from "../../ChoiceForm";
import { castsWithNoTargets, type ChoiceValues } from "../../choices";
import type { JsonValue, LegalAction } from "../../generated/protocol";
import { ManaText } from "../../ManaText";
import type { ProjectedView } from "../../protocol";
import { SeatLabel } from "../../SeatLabel";
import { activationCostLabel, cardActionCost, choiceSubmitLabel, manaCostOptionLabels } from "../../tablePresentation";
import { dismissInlineChoiceOnEscape } from "../../useStagedChoiceFocus";

export function SessionStagedChoice({
  compactPayment, presentation, formRef, seat, sourceCard, heading, detail, action, view, values, errors, labelFor,
  minimizedOnDismiss, manualMana, submitting, submitDisabled, onInspect, clearInspection,
  onPin, onDismiss, onChange, onManualPayment, onSubmit,
}: {
  compactPayment?: boolean;
  presentation?: DecisionPresentation;
  formRef: RefObject<HTMLFormElement | null>;
  seat?: string;
  sourceCard?: JsonValue;
  heading: string;
  detail: string;
  action: LegalAction;
  view: ProjectedView;
  values: ChoiceValues;
  errors: readonly string[];
  labelFor: (ref: string) => string;
  minimizedOnDismiss: boolean;
  manualMana: boolean;
  submitting: boolean;
  submitDisabled: boolean;
  onInspect: (card: JsonValue, anchor?: HTMLElement) => void;
  clearInspection: () => void;
  onPin: (card: JsonValue) => void;
  onDismiss: () => void;
  onChange: (values: ChoiceValues) => void;
  onManualPayment: () => void;
  onSubmit: FormEventHandler<HTMLFormElement>;
}) {
  const ability = presentation?.docked && action.action === "activate" && !minimizedOnDismiss;
  const cancel = <button type="button" className="secondary-button" data-keyboard-choice={ability && !action.form || undefined} data-testid="cancel-choice" onClick={onDismiss}>
    {minimizedOnDismiss ? "Minimize choice" : "Cancel"}
  </button>;
  return <form ref={formRef} data-ability={ability ? action.form ? "form" : "confirm" : undefined} data-compact-payment={compactPayment || undefined} data-face-payment={compactPayment && isFacePayment(action)||undefined}
    className={presentation ? "choice-dialog adaptive-staged-choice" : "choice-dialog"}
    data-seat={seat} role={presentation ? undefined : "dialog"} aria-modal={presentation ? undefined : true}
    aria-labelledby="choice-dialog-title" aria-describedby="choice-dialog-description"
    data-testid="choice-dialog" onSubmit={onSubmit}
    onKeyDown={presentation?.expanded === false ? event => dismissInlineChoiceOnEscape(event, onDismiss) : undefined}>
    {ability ? <div className="ability-overview">
      <AbilitySummary action={action} source={sourceCard} view={view} headingId="choice-dialog-title"
        detailId="choice-dialog-description" inspect={sourceCard ? content =>
          <button type="button" className="ability-inspect" aria-label={`Inspect ${cardName(sourceCard)}`}
            onMouseEnter={event => onInspect(sourceCard, event.currentTarget)} onMouseLeave={clearInspection}
            onClick={() => { if (presentation.expanded) presentation.toggle(); onPin(sourceCard); }}>
            {content}
          </button> : undefined} />
    </div> : <header>
      <div>
        {!compactPayment && <SeatLabel seat={seat} />}
        <h2 id="choice-dialog-title">{sourceCard ? <button type="button" className="choice-title-card"
          onMouseEnter={event => onInspect(sourceCard, event.currentTarget)}
          onFocus={event => onInspect(sourceCard, event.currentTarget)}
          onMouseLeave={clearInspection} onBlur={clearInspection}
          onClick={() => { if (presentation?.expanded) presentation.toggle(); onPin(sourceCard); }}>{heading}</button> : heading}</h2>
        <p id="choice-dialog-description">{action.action === "activate" ? <ManaText text={activationCostLabel(action)} />
          : action.action === "concede" ? "Leave as a player and stay to watch the table."
            : action.action === "cast" ? <ManaText text={cardActionCost([action]) || "Review the spell’s choices."} />
              : detail}</p>
      </div>
      {!compactPayment && cancel}
    </header>}
    <div className="adaptive-choice-body">
      {action.form && action.action !== "concede" && <ChoiceFormView form={action.form} modeText={choiceRules(sourceCard, view, action)}
        values={values} onChange={onChange} labelFor={labelFor} view={view} onInspect={onInspect}
        onEndInspection={clearInspection} costLabels={manaCostOptionLabels(action)} />}
      {errors.length > 0 && <ul className="choice-errors" data-testid="choice-errors" role="alert">
        {errors.map(error => <li key={error}>{error}</li>)}
      </ul>}
    </div>
    <div className="choice-submit-row">
      {presentation && !presentation.docked && <button type="button" className="secondary-button expand-decision" onClick={presentation.toggle}>
        {presentation.expanded ? "Return to table" : "Expand choice"}
      </button>}
      {action.action === "cast" && !manualMana && <button type="button" className="secondary-button" onClick={onManualPayment}>Use manual mana</button>}
      {(compactPayment || ability) && cancel}
      <button type="submit" data-testid="submit-choice" disabled={submitDisabled}>
        {ability && !submitting ? "Activate" : compactPayment && !submitting ? "Cast spell" : !submitting && action.action === "cast" && action.form && castsWithNoTargets(action.form, values)
          ? "Cast with no targets" : choiceSubmitLabel(action, manualMana, submitting, values.mana_pool_payment)}
      </button>
    </div>
  </form>;
}
