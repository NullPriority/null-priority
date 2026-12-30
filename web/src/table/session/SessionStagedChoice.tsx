import { useEffect, useState, type FormEvent, type RefObject } from "react";
import type { DecisionPresentation } from "../../AdaptiveDecisionSurface";
import { AbilitySummary } from "../../tabletop/AbilitySummary";
import { isFacePayment } from "../../tabletop/compactPayment";
import { cardName } from "../../CardSurface";
import { choiceRules, ChoiceFormView } from "../../ChoiceForm";
import { castsWithNoTargets, executableChoices, record, type ChoiceValues } from "../../choices";
import { api } from "../../api";
import type { JsonValue, LegalAction, ManaPreviewResponse } from "../../generated/protocol";
import { ManaText } from "../../ManaText";
import type { ProjectedView } from "../../protocol";
import { SeatLabel } from "../../SeatLabel";
import { activationCostLabel, cardActionCost, choiceSubmitLabel, manaCostOptionLabels } from "../../tablePresentation";
import { dismissInlineChoiceOnEscape } from "../../useStagedChoiceFocus";
import {
  chooseCardsApnapKind,
  classifyNativePromptFamily,
  clearChangedDependencies,
  clearFallbackPaymentExtensions,
  dedupeErrors,
  detectNativeCastRoute,
  extractNativeCardSurfaceMetadata,
  findNativeLibraryPartitionPairs,
  formatNativeManaPrice,
  isAttackTaxDecision,
  isAttachmentSetDecision,
  isBattleProtectorDecision,
  isChooseSiegeModeDecision,
  isCreateTokenCopyDecision,
  isEachTargetDecision,
  isMadnessCastChoiceDecision,
  isOfferOptionalManaPaymentDecision,
  isReanimateTargetsDecision,
  isReplacementOrderDecision,
  isReturnLinkedExiledDecision,
  isSoulbondDecision,
  isSplitAmountDecision,
  isTransformDecision,
  isUnauthorizedFaceDownCard,
  isWardDecision,
  mergeNativePaymentFields,
  mergeNativeQuoteDomains,
  nativeApnapRedactedCount,
  nativeAttackTaxSummary,
  nativeChoiceValidationIssues,
  nativeDecisionDetail,
  nativeDecisionManaCostLabel,
  nativePromptFamilyBadge,
  nativeQuoteKey,
  normalizeNativeChoiceForm,
  sanitizeFaceDownCard,
  syncLibraryPartitionDraft,
} from "./nativeQuoteDomains.ts";

function useNativePayment(action: LegalAction, view: ProjectedView, values: ChoiceValues) {
  const [checked, setChecked] = useState<{ key: string; result?: ManaPreviewResponse }>();
  const gameId = record(view.state.game).id;
  const game = typeof gameId === "string" ? gameId : undefined;
  const decision = view.decision?.id;
  const capability = view.decision?.cap;
  const revision = view.viewRevision;
  const prefix = JSON.stringify(action.form ? executableChoices(action.form, values) : values);
  const key = action.native_payment_quote === true && game && decision && capability
    ? nativeQuoteKey({ game, principal: view.principal, timeline: view.timeline, revision, decision, capability, offer: action.id }, prefix)
    : undefined;
  useEffect(() => {
    if (!key || !game || !decision || !capability) return;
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
  const quote = matching?.result?.native_quote;
  return {
    fields: quote?.fields,
    updates: quote?.updates,
    price: quote?.price,
    canFinish: quote?.can_finish === true,
    problem: matching && !matching.result?.ok
      ? matching.result?.reason ?? "The current payment could not be checked." : "",
    pending: !matching,
  };
}

export function SessionStagedChoice({
  compactPayment, presentation, formRef, seat, sourceCard, visibleCards, heading, detail, action, view, values, errors, labelFor,
  minimizedOnDismiss, manualMana, submitting, submitDisabled, onInspect, clearInspection,
  onPin, onDismiss, onChange, onManualPayment, onSubmit,
}: {
  compactPayment?: boolean;
  presentation?: DecisionPresentation;
  formRef: RefObject<HTMLFormElement | null>;
  seat?: string;
  sourceCard?: JsonValue;
  visibleCards?: ReadonlyMap<string, JsonValue>;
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
  const manaPrice = formatNativeManaPrice(price);
  const paymentForm = action.form && nativePayment?.fields
    ? mergeNativePaymentFields(action.form, nativePayment.fields, values) : action.form;
  const quoted = paymentForm && nativePayment?.updates
    ? mergeNativeQuoteDomains(paymentForm, values, nativePayment.updates) : undefined;
  const invalidQuote = Boolean(nativePayment?.updates && !quoted);
  const baseForm = quoted?.form ?? paymentForm;
  const castRoute = detectNativeCastRoute(action, values);
  const renderedForm = baseForm
    ? normalizeNativeChoiceForm(baseForm, {
        principal: view.principal,
        cards: visibleCards,
        castRoute,
      })
    : undefined;
  const renderedValues = quoted?.choices ?? values;
  const nativeIssues = renderedForm
    ? nativeChoiceValidationIssues(renderedForm, renderedValues, {
        cards: visibleCards,
        players: record(view.state.players),
        principal: view.principal,
      })
    : [];
  const displayedErrors = dedupeErrors(errors, nativeIssues);
  const blockedPayment = Boolean(nativePayment && (!nativePayment.canFinish || invalidQuote || Boolean(nativePayment.problem))) || nativeIssues.length > 0;
  const partitionPairs = findNativeLibraryPartitionPairs(renderedForm);
  const hasLibraryPartition = partitionPairs.length > 0;
  const partitionHint = partitionPairs.some(pair => pair.secondaryKind === "bottom")
    ? "Assign every looked-at card to either the top or the bottom of your library."
    : "Assign every looked-at card to either the top of your library or your graveyard.";
  const safeSourceCard = sanitizeFaceDownCard(sourceCard, view.principal);
  const hiddenSource = isUnauthorizedFaceDownCard(sourceCard, view.principal);
  const sourceCid = !hiddenSource && safeSourceCard ? record(safeSourceCard).cid : undefined;
  const sourceDefinition = typeof sourceCid === "string" && sourceCid ? view.definitions[sourceCid] : undefined;
  const sourceMeta = extractNativeCardSurfaceMetadata(safeSourceCard, view.principal, sourceDefinition);
  const safeInspect = (card: JsonValue, anchor?: HTMLElement) => {
    onInspect(sanitizeFaceDownCard(card, view.principal) ?? card, anchor);
  };
  const safePin = (card: JsonValue) => {
    onPin(sanitizeFaceDownCard(card, view.principal) ?? card);
  };
  const changeValues = (next: ChoiceValues) => {
    const updated = action.native_quote_dependencies
      ? clearChangedDependencies(values, next, action.native_quote_dependencies)
      : clearFallbackPaymentExtensions(action.form, values, next);
    onChange(syncLibraryPartitionDraft(renderedForm, values, updated));
  };
  const ability = presentation?.docked && action.action === "activate" && !minimizedOnDismiss;
  const promptFamily = classifyNativePromptFamily(view.decision);
  const promptBadge = nativePromptFamilyBadge(promptFamily);
  const battleProtector = isBattleProtectorDecision(view.decision);
  const siegeMode = isChooseSiegeModeDecision(view.decision);
  const optionalMana = isOfferOptionalManaPaymentDecision(view.decision);
  const reanimate = isReanimateTargetsDecision(view.decision);
  const madness = isMadnessCastChoiceDecision(view.decision);
  const splitAmount = isSplitAmountDecision(view.decision);
  const eachTarget = isEachTargetDecision(view.decision);
  const transform = isTransformDecision(view.decision);
  const returnLinkedExiled = isReturnLinkedExiledDecision(view.decision);
  const createTokenCopy = isCreateTokenCopyDecision(view.decision);
  const wardDecision = isWardDecision(view.decision);
  const attackTaxDecision = isAttackTaxDecision(view.decision);
  const soulbondDecision = isSoulbondDecision(view.decision);
  const replacementOrderDecision = isReplacementOrderDecision(view.decision);
  const attachmentSetDecision = isAttachmentSetDecision(view.decision);
  const apnapKind = chooseCardsApnapKind(view.decision);
  const apnapRedactedCount = apnapKind ? nativeApnapRedactedCount(view.decision) : 0;
  const attackTaxSummary = attackTaxDecision ? nativeAttackTaxSummary(view.decision) : undefined;
  const decisionManaCost = (optionalMana || madness) ? nativeDecisionManaCostLabel(view.decision) : "";
  const description = action.action === "activate" ? <ManaText text={activationCostLabel(action)} />
    : action.action === "concede" ? "Leave as a player and stay to watch the table."
      : action.action === "cast" ? <ManaText text={cardActionCost([action]) || "Review the spell’s choices."} />
        : detail || nativeDecisionDetail(view.decision);
  const hasSurfaceMeta = Boolean(
    promptBadge
    || decisionManaCost
    || (attackTaxSummary?.taxAmount ?? 0) > 0
    || apnapRedactedCount > 0
    || sourceMeta?.isKindred
    || sourceMeta?.copyLabel
    || sourceMeta?.saga
    || sourceMeta?.battle?.seat
    || (sourceMeta?.highlightedKeywords.length ?? 0) > 0,
  );
  const cancel = <button type="button" className="secondary-button" data-keyboard-choice={ability && !action.form || undefined} data-testid="cancel-choice" onClick={onDismiss}>
    {minimizedOnDismiss ? "Minimize choice" : "Cancel"}
  </button>;
  return <form ref={formRef} data-ability={ability ? action.form ? "form" : "confirm" : undefined} data-compact-payment={compactPayment || undefined} data-face-payment={compactPayment && isFacePayment(action)||undefined}
    data-prompt-family={promptFamily}
    data-siege-mode={siegeMode || undefined}
    data-optional-mana={optionalMana || undefined}
    data-reanimate={reanimate || undefined}
    data-madness={madness || undefined}
    data-split-amount={splitAmount || undefined}
    data-each-target={eachTarget || undefined}
    data-transform={transform || undefined}
    data-return-linked-exiled={returnLinkedExiled || undefined}
    data-create-token-copy={createTokenCopy || undefined}
    data-battle-protector={battleProtector || undefined}
    data-ward={wardDecision || undefined}
    data-attack-tax={attackTaxDecision || undefined}
    data-soulbond={soulbondDecision || undefined}
    data-replacement-order={replacementOrderDecision || undefined}
    data-attachment-set={attachmentSetDecision || undefined}
    data-apnap={apnapKind}
    data-cast-route={castRoute}
    className={presentation ? "choice-dialog adaptive-staged-choice" : "choice-dialog"}
    data-seat={seat} role={presentation ? undefined : "dialog"} aria-modal={presentation ? undefined : true}
    aria-labelledby="choice-dialog-title" aria-describedby="choice-dialog-description"
    data-testid="choice-dialog" onSubmit={event => {
      if (blockedPayment) event.preventDefault();
      else onSubmit(event, quoted?.choices);
    }}
    onKeyDown={presentation?.expanded === false ? event => dismissInlineChoiceOnEscape(event, onDismiss) : undefined}>
    {ability ? <div className="ability-overview">
      <AbilitySummary action={action} source={safeSourceCard} view={view} headingId="choice-dialog-title"
        detailId="choice-dialog-description" inspect={safeSourceCard ? content =>
          <button type="button" className="ability-inspect" aria-label={`Inspect ${cardName(safeSourceCard)}`}
            onMouseEnter={event => safeInspect(safeSourceCard, event.currentTarget)} onMouseLeave={clearInspection}
            onClick={() => { if (presentation.expanded) presentation.toggle(); safePin(safeSourceCard); }}>
            {content}
          </button> : undefined} />
    </div> : <header>
      <div>
        {!compactPayment && <SeatLabel seat={seat} />}
        <h2 id="choice-dialog-title">{safeSourceCard ? <button type="button" className="choice-title-card"
          onMouseEnter={event => safeInspect(safeSourceCard, event.currentTarget)}
          onFocus={event => safeInspect(safeSourceCard, event.currentTarget)}
          onMouseLeave={clearInspection} onBlur={clearInspection}
          onClick={() => { if (presentation?.expanded) presentation.toggle(); safePin(safeSourceCard); }}>{heading}</button> : heading}</h2>
        <p id="choice-dialog-description">{description}</p>
      </div>
      {!compactPayment && cancel}
    </header>}
    <div className="adaptive-choice-body">
      {hasSurfaceMeta && <div className="choice-surface-meta" data-testid="choice-surface-meta">
        {promptBadge && <span className="choice-meta-badge" data-meta-kind="prompt">{promptBadge}</span>}
        {decisionManaCost && <span className="choice-meta-badge" data-meta-kind="mana"><ManaText text={decisionManaCost} /></span>}
        {attackTaxSummary?.taxAmount !== undefined && attackTaxSummary.taxAmount > 0 && (
          <span className="choice-meta-badge" data-meta-kind="attack-tax">Tax <ManaText text={`{${attackTaxSummary.taxAmount}}`} /></span>
        )}
        {apnapRedactedCount > 0 && (
          <span className="choice-meta-badge" data-meta-kind="redacted">
            {apnapRedactedCount} hidden {apnapRedactedCount === 1 ? "card" : "cards"}
          </span>
        )}
        {sourceMeta?.isKindred && <span className="choice-meta-badge" data-meta-kind="kindred">Kindred</span>}
        {sourceMeta?.copyLabel && <span className="choice-meta-badge" data-meta-kind="copy">{sourceMeta.copyLabel}</span>}
        {sourceMeta?.saga && (
          <span className="choice-meta-badge" data-meta-kind="saga" data-final-ready={sourceMeta.saga.finalReady || undefined}>
            Saga {sourceMeta.saga.finalChapter ? `${sourceMeta.saga.numeral}/${sourceMeta.saga.finalChapter}` : sourceMeta.saga.numeral}
          </span>
        )}
        {sourceMeta?.battle?.seat && (
          <span className="choice-meta-badge" data-meta-kind="battle-protector">
            Protector · Seat {sourceMeta.battle.seat}{sourceMeta.battle.defense !== undefined ? ` (${sourceMeta.battle.defense})` : ""}
          </span>
        )}
        {sourceMeta?.highlightedKeywords.slice(0, 4).map(keyword => (
          <span key={keyword} className="choice-meta-badge" data-meta-kind="keyword">{keyword}</span>
        ))}
      </div>}
      {hasLibraryPartition && <p className="choice-help" role="status">{partitionHint}</p>}
      {renderedForm && action.action !== "concede" && <ChoiceFormView form={renderedForm} modeText={choiceRules(safeSourceCard, view, action)}
        values={renderedValues} onChange={changeValues} labelFor={labelFor} view={view} onInspect={safeInspect}
        onEndInspection={clearInspection} costLabels={manaCostOptionLabels(action)} />}
      {nativePayment?.problem && <p role="alert">{nativePayment.problem}</p>}
      {invalidQuote && <p role="alert">The current choices could not be checked.</p>}
      {nativePayment?.pending && <p role="status">Checking payment…</p>}
      {price && <p role="status">Mana required <ManaText text={manaPrice || "{0}"} /></p>}
      {displayedErrors.length > 0 && <ul className="choice-errors" data-testid="choice-errors" role="alert">
        {displayedErrors.map(error => <li key={error}>{error}</li>)}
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
