import { useEffect, useState, type FormEvent, type RefObject } from "react";
import type { DecisionPresentation } from "../../AdaptiveDecisionSurface";
import { AbilitySummary } from "../../tabletop/AbilitySummary";
import { isFacePayment } from "../../tabletop/compactPayment";
import { cardName } from "../../CardSurface";
import { choiceRules, ChoiceFormView } from "../../ChoiceForm";
import { castsWithNoTargets, executableChoices, type ChoiceValues } from "../../choices";
import { api } from "../../api";
import type { ChoiceForm, JsonValue, LegalAction, ManaPreviewResponse } from "../../generated/protocol";
import { ManaText } from "../../ManaText";
import type { ProjectedView } from "../../protocol";
import { SeatLabel } from "../../SeatLabel";
import { activationCostLabel, cardActionCost, choiceSubmitLabel, manaCostOptionLabels } from "../../tablePresentation";
import { dismissInlineChoiceOnEscape } from "../../useStagedChoiceFocus";
import { clearChangedDependencies, mergeNativeQuoteDomains, nativeQuoteKey } from "./nativeQuoteDomains.ts";

function useNativePayment(action: LegalAction, view: ProjectedView, values: ChoiceValues) {
  const [checked, setChecked] = useState<{ key: string; result?: ManaPreviewResponse }>();
  const currentGame = view.state.game;
  const game = currentGame && typeof currentGame === "object" && !Array.isArray(currentGame) ? currentGame.id : undefined;
  const decision = view.decision?.id;
  const capability = view.decision?.cap;
  const revision = view.viewRevision;
  const prefix = JSON.stringify(action.form ? executableChoices(action.form, values) : values);
  const key = action.native_payment_quote === true && typeof game === "string" && decision && capability
    ? nativeQuoteKey({ game, principal: view.principal, timeline: view.timeline, revision, decision, capability, offer: action.id }, prefix)
    : undefined;
  useEffect(() => {
    if (!key || typeof game !== "string" || !decision || !capability) return;
    let current = true;
    api.manaPreview(game, {
      protocol_version: "3.0", game_id: game, decision_id: decision, action_id: action.id,
      capability, expected_view_revision: revision, choices: JSON.parse(prefix) as ChoiceValues,
    }).then(result => {
      if (current) setChecked({ key, result });
    }).catch(() => {
      if (current) setChecked({ key });
    });
    return () => { current = false; };
  }, [key, game, decision, capability, revision, action.id, prefix]);
  if (!key) return undefined;
  const matching = checked?.key === key ? checked : undefined;
  return {
    fields: matching?.result?.native_quote?.fields,
    updates: matching?.result?.native_quote?.updates,
    price: matching?.result?.native_quote?.price,
    canFinish: matching?.result?.native_quote?.can_finish === true,
    problem: matching && !matching.result?.ok
      ? matching.result?.reason ?? "The current payment could not be checked." : "",
    pending: !matching,
  };
}

function nativePaymentForm(form: ChoiceForm, quoted: ChoiceForm["fields"], values: ChoiceValues): ChoiceForm {
  return { ...form, fields: form.fields.map(field => {
    if (field.native_payment_role !== "extension") return field;
    const next = quoted.find(candidate => candidate.name === field.name);
    if (field.control !== "refs" || !Array.isArray(field.options)) return next ?? field;
    const chosen = typeof field.name === "string" ? values[field.name] : undefined;
    const allowed = new Set(
      Array.isArray(next?.options) ? next.options.flatMap(option =>
        option && typeof option === "object" && !Array.isArray(option) ? [option.value] : [],
      ) : [],
    );
    const valuesInUse = Array.isArray(chosen) ? chosen : [];
    const options = field.options.filter(option => option && typeof option === "object" && !Array.isArray(option)
      && (allowed.has(option.value) || valuesInUse.includes(option.value)));
    return { ...field, ...next, options };
  }) };
}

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
  onSubmit: (event: FormEvent<HTMLFormElement>, quotedChoices?: ChoiceValues) => void;
}) {
  const nativePayment = useNativePayment(action, view, values);
  const price = nativePayment?.price;
  const manaPrice = price && [
    ...(price.generic === "0" ? [] : [`{${price.generic}}`]),
    ...price.colored.flatMap((amount, index) => {
      const symbol = "WUBRGC"[index];
      return amount && symbol ? [`${amount > 1 ? `${amount} × ` : ""}{${symbol}}`] : [];
    }),
  ].join(" + ");
  const paymentForm = action.form && nativePayment?.fields
    ? nativePaymentForm(action.form, nativePayment.fields, values) : action.form;
  const quoted = paymentForm && nativePayment?.updates
    ? mergeNativeQuoteDomains(paymentForm, values, nativePayment.updates) : undefined;
  const invalidQuote = Boolean(nativePayment?.updates && !quoted);
  const renderedForm = quoted?.form ?? paymentForm;
  const renderedValues = quoted?.choices ?? values;
  const blockedPayment = Boolean(nativePayment && (!nativePayment.canFinish || invalidQuote));
  const changeValues = (next: ChoiceValues) => {
    if (action.native_quote_dependencies) {
      onChange(clearChangedDependencies(values, next, action.native_quote_dependencies));
      return;
    }
    const mode = action.form?.fields.find(field => field.native_payment_role === "mode")?.name;
    if (typeof mode === "string" && JSON.stringify(next[mode]) !== JSON.stringify(values[mode])) {
      const reset = { ...next };
      for (const field of action.form?.fields ?? []) {
        if (field.native_payment_role === "extension" && typeof field.name === "string") delete reset[field.name];
      }
      onChange(reset);
    } else {
      onChange(next);
    }
  };
  const ability = presentation?.docked && action.action === "activate" && !minimizedOnDismiss;
  const cancel = <button type="button" className="secondary-button" data-keyboard-choice={ability && !action.form || undefined} data-testid="cancel-choice" onClick={onDismiss}>
    {minimizedOnDismiss ? "Minimize choice" : "Cancel"}
  </button>;
  return <form ref={formRef} data-ability={ability ? action.form ? "form" : "confirm" : undefined} data-compact-payment={compactPayment || undefined} data-face-payment={compactPayment && isFacePayment(action)||undefined}
    className={presentation ? "choice-dialog adaptive-staged-choice" : "choice-dialog"}
    data-seat={seat} role={presentation ? undefined : "dialog"} aria-modal={presentation ? undefined : true}
    aria-labelledby="choice-dialog-title" aria-describedby="choice-dialog-description"
    data-testid="choice-dialog" onSubmit={event => {
      if (blockedPayment) event.preventDefault();
      else onSubmit(event, quoted?.choices);
    }}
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
      {renderedForm && action.action !== "concede" && <ChoiceFormView form={renderedForm} modeText={choiceRules(sourceCard, view, action)}
        values={renderedValues} onChange={changeValues} labelFor={labelFor} view={view} onInspect={onInspect}
        onEndInspection={clearInspection} costLabels={manaCostOptionLabels(action)} />}
      {nativePayment?.problem && <p role="alert">{nativePayment.problem}</p>}
      {invalidQuote && <p role="alert">The current choices could not be checked.</p>}
      {nativePayment?.pending && <p role="status">Checking payment…</p>}
      {price && <p role="status">Mana required <ManaText text={manaPrice || "{0}"} /></p>}
      {errors.length > 0 && <ul className="choice-errors" data-testid="choice-errors" role="alert">
        {errors.map(error => <li key={error}>{error}</li>)}
      </ul>}
    </div>
    <div className="choice-submit-row">
      {presentation && !presentation.docked && <button type="button" className="secondary-button expand-decision" onClick={presentation.toggle}>
        {presentation.expanded ? "Return to table" : "Expand choice"}
      </button>}
      {action.action === "cast" && !manualMana && action.native_action !== true && <button type="button" className="secondary-button" onClick={onManualPayment}>Use manual mana</button>}
      {(compactPayment || ability) && cancel}
      <button type="submit" data-testid="submit-choice" disabled={submitDisabled || blockedPayment}>
        {!submitting && action.native_action === true ? action.form?.submit_label ?? "Submit"
          : ability && !submitting ? "Activate" : compactPayment && !submitting ? "Cast spell"
            : !submitting && action.action === "cast" && action.form && castsWithNoTargets(action.form, values)
              ? "Cast with no targets" : choiceSubmitLabel(action, manualMana, submitting, values.mana_pool_payment)}
      </button>
    </div>
  </form>;
}
