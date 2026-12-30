import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { TargetDraft } from "./tabletop/usePendingTargets";
import type { DecisionPresentation } from "./AdaptiveDecisionSurface";
import { asList, asRecord, cardName, CardTile } from "./CardSurface";
import { projectedChoiceCards } from "./CardChoiceGrid";
import { choiceRules, ChoiceFormView } from "./ChoiceForm";
import { LibraryLookDecision, libraryLookOperation } from "./LibraryLookDecision";
import { choiceCompatibilityErrors, executableChoices, fixedDamageSource, forcedModalChoices, initialModalChoices, validateChoices, type ChoiceValues } from "./choices";
import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { decisionDetail, decisionHeading, visibleObjectLabel } from "./tablePresentation";
import { SeatLabel, tableSeat } from "./SeatLabel";
import { ManaText } from "./ManaText";
import { retainAvailableCardChoices } from "./table/inspection/choicePresentation";

// The server's filter is authoritative. A result set with only artifacts
// does not establish that the spell can search only for artifacts.
function searchNoun(selector: Record<string, JsonValue>) {
  const keys = Object.keys(selector);
  if (keys.length !== 1 || !["types", "types_any"].includes(keys[0])) return "card";
  const types = asList(selector[keys[0]]);
  if (types.length === 0 || types.length > 2 || (keys[0] === "types" && types.length > 1)) return "card";
  const names = types.map(type => typeof type === "string" ? type.toLowerCase() : "");
  return names.every(name => /^(artifact|battle|creature|enchantment|instant|land|planeswalker|sorcery)$/.test(name))
    ? names.join(" or ") + " card" : "card";
}

const TRIGGER_RESPONSE_PREFIX = "quorune:trigger-response:";
export const ManualChoices = createContext(false);
const forcedModalAttempts = new Set<string>();
const REQUIRED_MODAL_KINDS = new Set([
  "semantic.choice", "semantic.target", "state.legend", "battle.enter_protector", "state.battle_protector",
]);

function recordAutomaticAttempt(key: string) {
  if (forcedModalAttempts.has(key)) return false;
  forcedModalAttempts.add(key);
  if (forcedModalAttempts.size > 128) {
    const oldest = forcedModalAttempts.values().next().value;
    if (oldest !== undefined) forcedModalAttempts.delete(oldest);
  }
  return true;
}

function forcedModalKey(view: ProjectedView, action: LegalAction): string | undefined {
  const decision = view.decision;
  const gameId = asRecord(view.state.game).id;
  if (!decision?.actor || view.principal !== `pilot:${decision.actor}` || typeof gameId !== "string"
    || !gameId || !decision.id || !decision.cap || decision.legal_actions.length !== 1
    || decision.legal_actions[0] !== action || action.action !== "choose" || !decision.allow.includes("choose")
    || action.cost_options !== undefined || action.cost_summary !== undefined
    || !REQUIRED_MODAL_KINDS.has(decision.kind)) return undefined;
  const operation = decision.ctx.operation ?? "";
  if (typeof operation !== "string" || operation === "inspect_target_library" || /^(?:offer_|remora_tax$)/.test(operation)
    || /(?:^|_)(?:optional|cost|pay|payment|concede)(?:_|$)/.test(operation)
    || decision.ctx.optional === true || decision.ctx.may_decline === true || decision.ctx.entry_creature_types) return undefined;
  return JSON.stringify([gameId, view.principal, decision.id]);
}

export function clearTriggerResponses(gameId: string) {
  const prefix = `${TRIGGER_RESPONSE_PREFIX}${gameId}:`;
  for (const key of Object.keys(sessionStorage)) if (key.startsWith(prefix)) sessionStorage.removeItem(key);
}

export function contextualDecisionAction(view: ProjectedView): LegalAction | undefined {
  const decision = view.decision;
  if (!decision || decision.kind === "priority") return undefined;
  // Concession stays in the game menu. A second ballot opener would hide
  // previous public votes from everyone after the first seat.
  const actions = decision.kind === "semantic.choice"
    ? decision.legal_actions.filter(action => action.action !== "concede")
    : decision.legal_actions;
  if (actions.length !== 1) return undefined;
  const action = actions[0];
  return action.form ? action : undefined;
}

// Keep the original command (and its replay) intact even when every
// assignment is fixed. A rejected request falls back to manual confirmation.
export function useFixedDamage(view: ProjectedView | null, enabled: boolean,
  submit: (action: LegalAction, choices: ChoiceValues, automatic: boolean) => boolean) {
  const decision = view?.decision;
  const action = view && decision?.kind === "combat.damage" && decision.cap
    && view.principal === "pilot:" + decision.actor && decision.allow.includes("assign_damage")
    ? contextualDecisionAction(view) : undefined;
  const form = action?.action === "assign_damage" ? action.form : undefined;
  const field = form?.v === 1 && form.fields.length === 1 ? form.fields[0] : undefined;
  const sources = Object.keys(asRecord(asRecord(field?.combat).damage_sources));
  const fixed = field?.control === "damage_assignments" && field.name === "assignments"
    && sources.length > 0 && sources.every(ref => fixedDamageSource(field, ref));
  const values = fixed && form ? initialModalChoices(form) : undefined;
  const key = values && form && !validateChoices(form, values).length && !choiceCompatibilityErrors(form, values).length
    ? JSON.stringify([asRecord(view?.state.game).id, view?.principal, view?.timeline, decision?.id, view?.viewRevision])
    : undefined;
  const [attempt, setAttempt] = useState<string>();
  useEffect(() => {
    if (!enabled || !key || key === attempt || !action || !form || !values) return;
    setAttempt(key);
    submit(action, executableChoices(form, values), true);
  }, [enabled, key, attempt, action, form, values, submit]);
  return !!key && (!enabled || key !== attempt);
}

function triggerOrderPreference(view: ProjectedView, action: LegalAction, gameId: JsonValue | undefined) {
  const decision = view.decision;
  const field = action.form?.fields[0];
  if (typeof gameId !== "string" || decision?.kind !== "trigger.order" || !decision.cap || !decision.actor
    || view.principal !== `pilot:${decision.actor}` || !decision.allow.includes("order")
    || action.action !== "order" || action.form?.fields.length !== 1 || field?.name !== "triggers"
    || field.control !== "refs" || !field.ordered) return;

  const previews = new Map(asList(decision.ctx.preview_cards).map((card) => {
    const { id, cid } = asRecord(card);
    return [id, cid];
  }));
  const triggers = new Map(asList(decision.ctx.triggers).map((trigger) => {
    const { id, label } = asRecord(trigger);
    return [id, label];
  }));
  const options = asList(field.options);
  if (options.length < 2 || field.minimum !== options.length || field.maximum !== options.length) return;
  const byRef = new Map<string, string>();
  for (const option of options) {
    const { value, available } = asRecord(option);
    const card = previews.get(value);
    const label = triggers.get(value);
    if (typeof value !== "string" || available === false || typeof card !== "string" || !card
      || typeof label !== "string" || !label || byRef.has(value)) return;
    byRef.set(value, JSON.stringify([card, label]));
  }
  // Only the engine knows which occurrence facts the resolver consumes.
  // Equal titles alone are insufficient, e.g. attacks against two defenders.
  const hint = asList(decision.ctx.equivalent_order);
  if (hint.length === options.length && triggers.size === options.length
    && hint.every((ref): ref is string => typeof ref === "string" && byRef.has(ref))
    && new Set(hint).size === hint.length && new Set(byRef.values()).size === 1) {
    return { equivalent: hint, byRef };
  }
  const byIdentity = new Map([...byRef].map(([ref, identity]) => [identity, ref]));
  if (byIdentity.size !== byRef.size) return;
  const key = `${TRIGGER_RESPONSE_PREFIX}${gameId}:${JSON.stringify([view.principal, "order", [...byIdentity.keys()].sort()])}`;
  return { key, byRef, byIdentity };
}

type ContextualDecisionProps = {
  targetDraft?: TargetDraft;
  tutorialSearch?: 1 | 2;
  action: LegalAction;
  view: ProjectedView;
  disabled: boolean;
  submitting: boolean;
  autoPass: boolean;
  labelFor: (ref: string) => string;
  onInspect?: (card: JsonValue, anchor?: HTMLElement) => void;
  onEndInspection?: () => void;
  presentation?: DecisionPresentation;
  hidden?: boolean;
  onSubmit: (action: LegalAction, choices: ChoiceValues, automatic?: boolean) => void;
  onBlockDraft?: (decision: string, blocks: JsonValue | undefined) => void;
};

export function ContextualDecision(props: ContextualDecisionProps) {
  const { action, view, disabled, submitting, labelFor, onInspect, onSubmit } = props;
  const form = action.form!;
  const operation = libraryLookOperation(view.decision?.ctx.operation, form);
  if (operation) return <LibraryLookDecision operation={operation} form={form} view={view} disabled={disabled}
    submitting={submitting} labelFor={labelFor} onInspect={onInspect} onSubmit={(values) => onSubmit(action, values)}
    docked={props.presentation?.docked} hidden={props.hidden} />;
  return <StandardDecision {...props} />;
}

function StandardDecision({
  targetDraft, tutorialSearch, action, view, disabled, submitting, autoPass, labelFor, onSubmit, onInspect, onEndInspection, onBlockDraft, presentation, hidden,
}: ContextualDecisionProps) {
  const decision = view.decision!;
  const form = action.form!;
  const [localDraft, setLocalDraft] = useState(() => {
    const defaults = initialModalChoices(form);
    if (decision.ctx.entry_creature_types) delete defaults.replacement;
    return defaults;
  });
  const draft = targetDraft?.values ?? localDraft;
  const setValues = targetDraft?.update ?? setLocalDraft;
  const [selectionChanged, setSelectionChanged] = useState(false);
  const values = presentation?.docked ? retainAvailableCardChoices(form, decision, draft) : draft;
  const lostSelection = values !== draft;
  useLayoutEffect(() => {
    if (!lostSelection) return;
    setValues(values);
    setSelectionChanged(true);
  }, [lostSelection, values]);
  const [errors, setErrors] = useState<string[]>([]);
  useLayoutEffect(() => {
    if (targetDraft) setErrors(current => current.length ? [] : current);
  }, [targetDraft?.values]);
  const [minimized, setMinimized] = useState(false);
  const [remember, setRemember] = useState(false);
  const [reviewLandEntry, setReviewLandEntry] = useState(false);
  const manualOnly = useContext(ManualChoices);
  const automated = useRef(false);
  const compatibilityErrors = choiceCompatibilityErrors(form, values);
  const displayedErrors = compatibilityErrors.length ? compatibilityErrors : errors;
  const commitDisabled = disabled || compatibilityErrors.length > 0 || targetDraft?.needsTarget
    || (form.fields[0]?.name === "fight_pairs" && validateChoices(form, values).length > 0);
  const context = asRecord(decision.ctx.presentation);
  const isFetch = decision.kind === "search.fetch";
  const isSearch = isFetch || decision.kind === "semantic.search";
  const land = isFetch ? asList(decision.ctx.preview_cards).find((card) => asRecord(card).id === values.search_card) : undefined;
  const landEntryLife = Number(asRecord(land).entry_life ?? 0);
  const payer = asRecord(asRecord(view.state.players)[decision.actor ?? ""]);
  const checkingLandEntry = reviewLandEntry && Boolean(land) && landEntryLife > 0;
  const displayedForm = isFetch ? { ...form, fields: form.fields.filter((candidate) => candidate.name !== "entry_pay_life") } : form;
  const isAttack = decision.kind === "combat.attackers";
  const isCombat = isAttack || decision.kind === "combat.blockers";
  const field = form.fields[0];
  const operation = decision.ctx.operation;
  const exileOptions = asList(field?.options);
  const offeredExile = asRecord(exileOptions[0]);
  const repeatedExile = operation === "offer_repeated_library_exile_card" && form.fields.length === 1
    && field.name === "objects" && field.control === "refs" && field.minimum === 0 && field.maximum === 1
    && exileOptions.length === 1 && typeof offeredExile.value === "string" && offeredExile.available !== false
    ? offeredExile.value : undefined;
  const exileCard = repeatedExile ? projectedChoiceCards(view).get(repeatedExile) : undefined;
  const exileName = repeatedExile ? (exileCard ? cardName(exileCard) : String(offeredExile.label ?? "exiled card")) : "";
  const inspectedCards = operation === "inspect_target_library" ? asList(decision.ctx.objects) : [];
  const visibleInspectedCards = inspectedCards.length ? projectedChoiceCards(view) : undefined;
  const inspectionAcknowledgment = inspectedCards.length > 0 && form.fields.length === 1 && field.name === "choice"
    && asList(field.options).length === 1 && asRecord(asList(field.options)[0]).value === "continue";
  const choices = asList(field?.options).map(asRecord);
  const optionalPair = (accept: string) => form.fields.length === 1 && field?.name === "choice"
    && choices.length === 2 && choices.every(o => o.available !== false && o.disabled !== true)
    && choices.some(o => o.value === accept) && choices.some(o => o.value === "decline");
  const optionalCounter = operation === "offer_optional_counter_placement" && optionalPair("put");
  const optionalEffect = operation === "offer_optional_effect" && optionalPair("apply");
  const isOptional = (operation === "offer_optional_effect" || operation === "offer_draw" || optionalCounter)
    && field?.name === "choice" && Array.isArray(field.options) && field.options.length > 0;
  const priorOffers = isOptional && operation === "offer_draw"
    ? asList(decision.ctx.previous_choices).flatMap(row => {
      const { player, choice } = asRecord(row);
      const seat = tableSeat(player);
      const answer = choice === "accept" ? "Accepted" : choice === "decline" ? "Declined" : choice === "draw" ? "Draw" : "";
      return seat && answer ? [{ seat, answer }] : [];
    }) : [];
  const exactBoolean = asList(field?.legal_values).filter((value): value is boolean => typeof value === "boolean");
  const binary = form.fields.length === 1 && field?.control === "boolean";
  const radioOptions = exactBoolean.length ? exactBoolean : [true, false];
  const chooseOptions = isOptional && Array.isArray(field.options) ? field.options.map(asRecord) : [];
  const optionalValues = isOptional ? chooseOptions.map((option) => option.value) : exactBoolean;
  const optionalPayment = binary && field.name === "pay" && ["offer_optional_mana_payment", "remora_tax"].includes(String(operation));
  const optionalDraw = isOptional && operation === "offer_draw" && optionalValues.every((value) => value === "draw" || value === "decline");
  const trigger = asRecord(asList(view.state.stack).find((item) => asRecord(item).id === decision.ctx.stack));
  const unableToPay = optionalPayment && trigger.kind === "triggered_ability"
    && view.principal === `pilot:${decision.actor}` && decision.ctx.payable === false
    && (decision.ctx.allow_automatic_decline === true || (trigger.ctl === decision.actor
      && operation === "offer_optional_mana_payment" && decision.ctx.allow_automatic_decline !== false
      && decision.legal_actions.length === 1 && decision.legal_actions[0] === action
      && Array.isArray(field.legal_values) && field.legal_values.length === 1))
    && exactBoolean.length === 1 && exactBoolean[0] === false;
  const gameId = asRecord(view.state.game).id;
  const triggerOrder = triggerOrderPreference(view, action, gameId);
  const rememberAbility = (optionalCounter || optionalEffect) && view.principal === "pilot:" + decision.actor
    && trigger.ctl === decision.actor && typeof trigger.label === "string" && !!trigger.label;
  const preferenceKey = (optionalPayment || optionalDraw || rememberAbility) && gameId && trigger.cid && trigger.kind === "triggered_ability"
    ? `${TRIGGER_RESPONSE_PREFIX}${gameId}:${JSON.stringify([view.principal, decision.actor, trigger.cid, trigger.ctl, trigger.label, operation, decision.ctx.cost])}`
    : "";
  const namedDecision = ["state.legend", "battle.enter_protector", "state.battle_protector"].includes(decision.kind);
  const source = visibleObjectLabel(typeof context.source === "string" ? context.source
    : namedDecision && typeof decision.ctx.name === "string" ? decision.ctx.name : "", labelFor);
  const searchSpec=asRecord(decision.ctx.search_spec);
  const topSearch=presentation?.docked && isSearch &&
    (searchSpec.destination==="library_top"||searchSpec.destination==="top_of_library");
  const topAccept=searchSpec.reveal===true?"Reveal and put on top":"Put on top";
  const simpleSearch=presentation?.docked && isSearch && field?.name==="search_cards"
    && context.title==="Choose cards from the search" && field.maximum===1;
  const thoctar = optionalCounter && String(trigger.label ?? "").split(" — ")[0] === "Deathbringer Thoctar";
  const title = targetDraft?.canAim && presentation?.docked && !context.title
    ? "Choose a highlighted target or use the list."
    : thoctar ? "Put a +1/+1 counter on Deathbringer Thoctar?" : checkingLandEntry && land ? `How should ${cardName(land)} enter?`
    : simpleSearch ? (field.minimum===0?"Choose up to one ":"Choose one ") + searchNoun(asRecord(searchSpec.selector))
    : isCombat ? isAttack ? "Declare attackers" : "Select blockers"
      : visibleObjectLabel(String(context.title ?? decisionHeading(decision)), labelFor);
  const traceSource = asRecord(asRecord(trigger.trace).source);
  const sourceCard = typeof traceSource.ref === "string"
    ? projectedChoiceCards(view).get(traceSource.ref) ?? trigger : trigger;
  const modeSource = typeof context.source === "string" && displayedForm.fields.some(field => field.control === "targets")
    ? projectedChoiceCards(view).get(context.source) ?? sourceCard : sourceCard;
  const sourceName = typeof asRecord(sourceCard).cid === "string" ? cardName(sourceCard) : "";
  const sourceOffset = sourceName ? title.indexOf(sourceName) : -1;
  const detail = thoctar ? "" : isCombat
    ? isAttack ? "Choose a creature, then its defender." : `Defending seat ${decision.actor}. Assign each blocker to an incoming attacker.`
    : checkingLandEntry ? "" : simpleSearch && topSearch && !context.detail
      ? searchSpec.reveal === true ? "Reveal it and put it on top of your library." : "Put it on top of your library."
      : decision.kind === "trigger.order"
      ? "Your top trigger resolves first within your group. Drag or use the arrows to reorder."
      : visibleObjectLabel(String(context.detail ?? decisionDetail(decision)), labelFor);
  function commit(next: ChoiceValues) {
    if (minimized) return;
    if (tutorialSearch && asList(next.search_cards).length !== tutorialSearch) {
      setErrors([tutorialSearch === 1
        ? "Select a basic Plains. It goes to your hand so you can play it on a future turn."
        : "Select two basic lands. Both enter tapped and give you more mana next turn."]);
      return;
    }
    const problems = validateChoices(form, next);
    setErrors(problems);
    if (!disabled && problems.length === 0) {
      if (triggerOrder) {
        automated.current = true;
        recordAutomaticAttempt(JSON.stringify([gameId, view.principal, decision.id]));
      }
      if (remember && preferenceKey) sessionStorage.setItem(preferenceKey, JSON.stringify(next[String(field.name)]));
      if (remember && triggerOrder?.key) {
        const identities = asList(next.triggers).map((ref) => triggerOrder.byRef.get(String(ref)));
        sessionStorage.setItem(triggerOrder.key, JSON.stringify(identities));
      }
      onSubmit(action, executableChoices(form, next));
    }
  }
  useEffect(() => {
    if (manualOnly || disabled || submitting || minimized || selectionChanged || lostSelection) return;
    const modal = forcedModalKey(view, action);
    if (!modal) return;
    const next = forcedModalChoices(form);
    if (!next || !recordAutomaticAttempt(modal)) return;
    onSubmit(action, next, true);
  }, [action, disabled, form, lostSelection, manualOnly, minimized, onSubmit, selectionChanged, submitting, view]);
  useEffect(() => {
    if (manualOnly || !autoPass || disabled || submitting || minimized || automated.current || selectionChanged || lostSelection) return;
    let next: ChoiceValues;
    if (triggerOrder?.equivalent) {
      next = { triggers: triggerOrder.equivalent };
    } else if (triggerOrder) {
      const saved = sessionStorage.getItem(triggerOrder.key);
      if (saved === null) return;
      let order: unknown;
      try { order = JSON.parse(saved); } catch { return; }
      if (!Array.isArray(order) || order.length !== triggerOrder.byIdentity.size) return;
      const refs = order.map((identity) => triggerOrder.byIdentity.get(String(identity)));
      if (refs.some((ref) => ref === undefined) || new Set(refs).size !== refs.length) return;
      next = { triggers: refs as string[] };
    } else {
      if (!optionalPayment && !optionalDraw && !rememberAbility) return;
      const saved = preferenceKey ? sessionStorage.getItem(preferenceKey) : null;
      const answer = unableToPay ? false : optionalValues.find((value) => JSON.stringify(value) === saved);
      if (answer === undefined) return;
      next = { [String(field.name)]: answer };
    }
    if (validateChoices(form, next).length) return;
    if (triggerOrder && !recordAutomaticAttempt(JSON.stringify([gameId, view.principal, decision.id]))) return;
    automated.current = true;
    onSubmit(action, executableChoices(form, next), true);
  }, [action, autoPass, manualOnly, decision.id, disabled, field, form, gameId, minimized, onSubmit, optionalDraw, optionalPayment, rememberAbility,
    optionalValues, preferenceKey, submitting, triggerOrder, unableToPay, view.principal, selectionChanged, lostSelection]);
  const save = (next: ChoiceValues) => {
    setValues(next);
    setSelectionChanged(false);
    setErrors([]);
    if (decision.kind === "combat.blockers") onBlockDraft?.(decision.id, next.blocks);
  };
  const missingRequiredSearch=Boolean(presentation?.docked&&isSearch&&field&&(
    field.name==="search_cards"&&Number(field.minimum)>asList(values.search_cards).length
    || field.name==="search_card"&&field.required&&!values.search_card));
  const isSearchWithoutSelection = decision.kind === "semantic.search"
    && Number(field?.minimum) === 0 && Array.isArray(values.search_cards) && values.search_cards.length === 0;
  function submitCurrentChoice() {
    if (inspectionAcknowledgment) {
      commit({ choice: "continue" });
      return;
    }
    if (isFetch && landEntryLife > 0) {
      setReviewLandEntry(true);
      return;
    }
    commit(values);
  }

  return <form className={`contextual-decision${isCombat ? " combat-decision" : ""}${binary || isOptional ? " compact-decision" : ""}${checkingLandEntry && !minimized ? " land-entry-decision" : ""}${decision.kind === "trigger.order" ? " trigger-order-decision" : ""}${isSearch ? " search-decision" : ""}`}
    data-rail-choice={!isSearch && !isFetch && !isCombat && !inspectedCards.length && !exileCard
      && (binary || isOptional || (form.fields.length === 1 && ["integer", "select"].includes(String(field.control))
        && asList(field.options).length <= 6)) || undefined}
    data-testid="contextual-decision" data-optional-counter={optionalCounter || undefined} aria-label={title}
    hidden={hidden || undefined} inert={hidden || undefined} style={hidden ? { display: "none" } : undefined}
    onSubmit={(event) => { event.preventDefault(); if (!checkingLandEntry) submitCurrentChoice(); }}>
    <header>
      <div className="decision-context">
        <SeatLabel seat={decision.actor} />
        {decision.actor && view.principal.startsWith("pilot:") && view.principal !== "pilot:" + decision.actor &&
          <span>Choosing for Seat {decision.actor}</span>}
        {source && source !== title && <span>{source}</span>}
      </div>
      <h2>{onInspect && sourceOffset >= 0 ? <>
        <ManaText text={title.slice(0, sourceOffset)} />
        <button type="button" className="choice-title-card" aria-label={`Inspect ${sourceName}`}
          onMouseEnter={(event) => onInspect(sourceCard, event.currentTarget)}
          onFocus={(event) => onInspect(sourceCard, event.currentTarget)}
          onClick={(event) => onInspect(sourceCard, event.currentTarget)}
          onMouseLeave={onEndInspection} onBlur={onEndInspection}>
          {sourceName}
        </button>
        <ManaText text={title.slice(sourceOffset + sourceName.length)} />
      </> : <ManaText text={title} />}</h2>
      {detail && detail !== title && <p><ManaText text={detail} /></p>}
      {priorOffers.length > 0 && <div className="decision-context" role="group" aria-label="Earlier choices">
        {priorOffers.map(({ seat, answer }) => <span key={seat}><SeatLabel seat={seat} /> · {answer}</span>)}
      </div>}
    </header>
    {!minimized && checkingLandEntry && land && <div className="land-entry-card">
      <CardTile value={land} view={view} compact showPrintedCost={false} />
    </div>}
    {!minimized && !checkingLandEntry && !isOptional && !binary && <div className="contextual-fields">
      {inspectedCards.length > 0 && <div className="inspected-library-cards" role="group" aria-label="Privately viewed library cards">
        {inspectedCards.map((object) => {
          const ref = String(asRecord(object).id ?? "");
          const card = visibleInspectedCards?.get(ref);
          return card ? <CardTile key={ref} value={card} view={view} highResolution showPrintedCost={false} />
            : <strong key={ref}>{String(asRecord(object).name ?? "")}</strong>;
        })}
      </div>}
      {exileCard && <div className="inspected-library-cards" aria-label="Exiled card">
        <CardTile value={exileCard} view={view} highResolution showPrintedCost={false} />
      </div>}
      {!inspectionAcknowledgment && !repeatedExile && <ChoiceFormView form={displayedForm} modeText={choiceRules(modeSource, view)} values={values} onChange={save} labelFor={labelFor} view={view}
        onInspect={onInspect} onEndInspection={onEndInspection} />}
    </div>}
    {tutorialSearch && !displayedErrors.length && <p className="tutorial-search-count" role="status">
      {asList(values.search_cards).length} of {tutorialSearch} selected · {tutorialSearch===1
        ? "Choose a basic Plains for your hand." : "Choose two basic lands to enter tapped."}
    </p>}
    {displayedErrors.length > 0 && <p className="choice-warning" role="alert">{displayedErrors.join(" ")}</p>}
    {(selectionChanged || lostSelection) && <p className="choice-warning" role="status">Some selected cards are unavailable. Review your choices.</p>}
    <footer>
      {!minimized && binary && <>
        <div className="binary-choice" role="radiogroup" aria-label={String(field.label ?? field.name)}>
          {radioOptions.map((value) => <label key={String(value)}>
            <input type="radio" name={String(field.name)} checked={values[String(field.name)] === value} disabled={disabled}
              onChange={() => save({ ...values, [String(field.name)]: value })} />
            {field.name === "pay" ? value ? "Pay" : "Decline" : value ? "Yes" : "No"}
          </label>)}
        </div>
        <button type="submit" data-testid="submit-choice" disabled={commitDisabled || typeof values[String(field.name)] !== "boolean"}>
          {submitting ? "Submitting…" : "Confirm"}
        </button>
      </>}
      {!minimized && chooseOptions.map((option) =>
        <button key={String(option.value)} data-testid={`decision-${option.value}`} type="button"
          className={option.value === "decline" ? "secondary-button" : ""}
          disabled={commitDisabled} onClick={() => commit({ choice: option.value as JsonValue })}>
          {option.value === "decline" ? String(context.decline ?? "Decline") : option.value === "accept" ? "Accept" : optionalCounter ? (thoctar ? "Add +1/+1" : "Add counters") : String(context.accept ?? (operation === "offer_draw" ? "Draw" : "Apply"))}
        </button>)}
      {!minimized && checkingLandEntry && <>
        <button type="button" disabled={commitDisabled || Number(payer.life) < landEntryLife}
          onClick={() => commit({ ...values, entry_pay_life: true })}>Pay {landEntryLife} life · Enter untapped</button>
        <button type="button" className="secondary-button" disabled={commitDisabled}
          onClick={() => commit({ ...values, entry_pay_life: false })}>Enter tapped</button>
        <button type="button" className="link-button" disabled={submitting} onClick={() => setReviewLandEntry(false)}>Choose another land</button>
      </>}
      {!minimized && repeatedExile && <>
        <button type="button" disabled={commitDisabled || submitting} onClick={() => commit({ objects: [] })}>Continue exiling</button>
        <button type="button" className="secondary-button" disabled={commitDisabled || submitting}
          onClick={() => commit({ objects: [repeatedExile] })}>Take {exileName} and stop</button>
      </>}
      {!minimized && !checkingLandEntry && !isOptional && !binary && !repeatedExile && <button type="submit" data-testid="submit-choice"
        data-empty-search={presentation?.docked && (isSearchWithoutSelection || isFetch && !values.search_card) || undefined}
        disabled={commitDisabled||missingRequiredSearch}>
        {submitting ? "Submitting…" : isCombat ? (isAttack ? "Confirm attackers" : Object.keys(asRecord(values.blocks)).length ? "Confirm blockers" : "Confirm no blockers")
          : inspectionAcknowledgment ? "Continue"
            : isFetch && !values.search_card ? "Find no land"
            : tutorialSearch ? "Confirm selection"
            : isSearchWithoutSelection ? "Find no card"
              : topSearch?topAccept
              : decision.kind === "trigger.order" ? "Confirm order" : String(context.accept ?? form.submit_label ?? "Confirm selection")}
      </button>}
      {presentation && !minimized
        && !presentation.docked && (presentation.expanded || (!checkingLandEntry && !isOptional && !binary))
        && <button type="button" className="secondary-button expand-decision" onClick={presentation.toggle}>
          {presentation.expanded ? "Return to table" : "Expand choice"}
        </button>}
      {!isCombat && !presentation?.docked && <button type="button" className="secondary-button minimize-decision" aria-expanded={!minimized}
        disabled={submitting} onClick={() => {
          if (presentation?.expanded) presentation.toggle();
          setMinimized(!minimized);
        }}>
        {minimized ? "Show choice" : "Minimize choice"}
      </button>}
      {submitting && isOptional && <small role="status">Submitting…</small>}
      {!manualOnly && !minimized && preferenceKey && optionalValues.length > 1 && <label className="remember-choice">
        <input type="checkbox" checked={remember} disabled={submitting} onChange={(event) => setRemember(event.target.checked)} />
        <span>{rememberAbility ? "Remember for this ability" : "Remember for this trigger this game"}{!autoPass && <small>Applies with Auto-pass</small>}</span>
      </label>}
      {!manualOnly && !minimized && triggerOrder?.key && <label className="remember-choice">
        <input type="checkbox" checked={remember} disabled={commitDisabled || submitting} onChange={(event) => setRemember(event.target.checked)} />
        <span>Remember this order for these triggers{!autoPass && <small>Applies with Auto-pass</small>}</span>
      </label>}
    </footer>
  </form>;
}
