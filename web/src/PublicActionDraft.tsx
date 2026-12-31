import { type RefObject, useId, useRef, useState } from "react";
import { asList, asRecord, CardArtworkThumbnail } from "./CardSurface";
import { projectedChoiceCards } from "./CardChoiceGrid";
import { choiceRules, ChoiceFormView, TargetControl } from "./ChoiceForm";
import {
  activeFields, activeVariants, castsWithNoTargets, list, record, selectedTargetCostLabel, targetGroupModes, targetGroups,
  validateChoices, visibleTargetMaximum, type ChoiceValues,
} from "./choices";
import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { actionTitle, activationTargetQuote, cardActionCost, paymentPrompt, modeLabel, manaCostOptionLabels } from "./tablePresentation";
import { ManaText } from "./ManaText";
import { AbilityReview, AbilitySummary } from "./tabletop/AbilitySummary";
import "./tabletop/modeChoices.css";
import { SeatLabel } from "./SeatLabel";

type Step = {
  id: string;
  label: string;
  field: string;
  group?: string;
  refs: string[];
  selected: string[];
  minimum: number;
  maximum: number;
  maximumFromX?: boolean;
  battlefield?: boolean;
};

export type TableObjectSelection = {
  refs: string[];
  selected: string[];
  select: (ref: string) => void;
};

export function usesModeTargetDraft(action: LegalAction | null, values: ChoiceValues): boolean {
  if (!action?.form || !["activate", "cast"].includes(action.action)) return false;
  const target = activeFields(action.form, values).find((field) => field.control === "targets");
  const schema = record(target?.schema);
  return list(schema.legal_modes).length > 0 && !schema.damage_allocation;
}

export function publicObjectSteps(action: LegalAction | null, view: ProjectedView, values: ChoiceValues): Step[] {
  if (!action?.form || !["activate", "cast"].includes(action.action)) return [];
  const players = asRecord(view.state.players);
  const battlefield = new Set(Object.values(players).flatMap(player =>
    asList(asRecord(player).bf).map(card => String(asRecord(card).id))));
  const cardRows = [...asList(view.state.stack), ...Object.values(players).flatMap((player) =>
    ["bf", "hand", "gy", "ex", "cmd", "known_top"].flatMap((zone) => asList(asRecord(player)[zone])))];
  const visible = new Set([...Object.keys(players), ...cardRows.map((card) => String(asRecord(card).id))]);
  const fields = activeFields(action.form, values);
  const result: Step[] = [];
  const target = fields.find((field) => field.control === "targets");
  if (target) {
    const schema = record(target.schema);
    if (schema.damage_allocation) return [];
    const modes = targetGroupModes(target);
    const modeLabels = record(schema.mode_labels);
    const offeredModes = list(schema.legal_modes).map(String);
    for (const group of targetGroups(target, values)) {
      const id = String(group.id ?? "target");
      const mode = modes.get(id);
      const repeat = mode?.match(/^(mode_\d+)_repeat_(\d+)$/);
      const base = repeat?.[1] ?? mode;
      const repeated = base && offeredModes.some(candidate => candidate.startsWith(base + "_repeat_"));
      const modeTitle = repeated ? "Use " + (repeat?.[2] ?? "1") + " of " + modeLabel(base, 0) :
        mode ? modeLabels[mode] || modeLabel(mode, offeredModes.indexOf(mode)) : "";
      const label = String(group.label ?? "Choose target");
      result.push({
        id: `target-${id}`, label: modeTitle ? `${modeTitle} · ${label}` : label, field: String(target.name),
        group: id, refs: list(group.legal_refs).map(String), selected: list(record(values[String(target.name)])[id]).map(String),
        minimum: Number(group.min ?? 1), maximum: visibleTargetMaximum(group), maximumFromX: group.maximum_from === "x",
      });
    }
  }
  const cost = fields.find((field) => field.name === "cost_cards" && field.control === "refs" && !field.ordered);
  if (cost) {
    result.push({
      id: "cost", label: String(cost.label), field: "cost_cards",
      refs: list(cost.options).map((option) => String(record(option).value)), selected: list(values.cost_cards).map(String),
      minimum: Number(cost.minimum ?? 0), maximum: Number(cost.maximum ?? 1),
    });
  }
  const dependentCost = action.action === "activate" && target && cost?.legal_refs_by_target;
  return result.length && result.every((step) => (step.refs.length > 0 || dependentCost && step.field === "cost_cards")
    && step.refs.every((ref) => visible.has(ref)))
    ? result.map(step => ({ ...step, battlefield: step.refs.length > 0 && step.refs.every(ref => battlefield.has(ref)) })) : [];
}

export function stageTableObject(step: Step, ref: string, values: ChoiceValues): ChoiceValues {
  const hasRef = step.selected.includes(ref);
  if (!hasRef && (!step.refs.includes(ref) || step.maximum <= 0)) return values;
  const selected = hasRef ? step.selected.filter((value) => value !== ref)
    : step.maximum === 1 ? [ref] : [...step.selected, ref].slice(0, step.maximum);
  const value: JsonValue = step.group ? { ...record(values[step.field]), [step.group]: selected } : selected;
  return { ...values, [step.field]: value };
}

export function stageAbilityStep(step: Step, ref: string, steps: Step[], values: ChoiceValues, ability: boolean) {
  const updated = stageTableObject(step, ref, values);
  const next = steps[steps.indexOf(step) + 1];
  const count = step.group ? list(record(updated[step.field])[step.group]).length : list(updated[step.field]).length;
  const advance = updated !== values && !step.selected.includes(ref) && next && (ability
    ? count === step.maximum : step.maximum === 1 && next.selected.length < next.minimum);
  return { values: updated, stage: advance ? next.id : undefined };
}

export function PublicActionDraft({
  action, values, steps, activeStep, view, onStage, onValues, onCancel, onSubmit, onPayManually, labelFor, errors, disabled, commitBlocked, dockTargetList, formRef,
}: {
  action: LegalAction; values: ChoiceValues; steps: Step[]; activeStep: string; view: ProjectedView;
  onStage: (step: string) => void; onValues: (values: ChoiceValues) => void;
  onCancel: () => void; onSubmit: () => void; labelFor: (ref: string) => string;
  formRef?: RefObject<HTMLFormElement | null>;
  onPayManually?: () => void;
  errors: string[]; disabled: boolean; commitBlocked: boolean;
  dockTargetList?: Readonly<{ open: boolean; change: (open: boolean) => void }>;
}) {
  const form = action.form!;
  const targetDialog = useRef<HTMLDialogElement>(null);
  const targetListButton = useRef<HTMLButtonElement>(null);
  const [review, setReview] = useState<{ values: ChoiceValues; open: boolean }>();
  const [targetPickerOpen, setTargetPickerOpen] = useState(false);
  const targetDialogTitle = useId();
  const onBoard = new Set(steps.map((step) => step.field));
  const ability = Boolean(dockTargetList && action.action === "activate");
  const stepIndex = steps.findIndex(step => step.id === activeStep);
  const current = steps[stepIndex];
  const next = ability && current ? steps[stepIndex + 1] : undefined;
  const previous = ability && stepIndex > 0 ? steps[stepIndex - 1] : undefined;
  const target = activeFields(form, values).find((field) => field.control === "targets");
  const schema = record(target?.schema);
  const groups = target ? targetGroups(target, values) : [];
  const modes = list(schema.legal_modes).map(String);
  const hasModes = modes.length > 0;
  const xTargetStep = steps.find((step) => step.maximumFromX && step.id === activeStep)
    ?? steps.find((step) => step.maximumFromX);
  const optionalTargetStep = action.action === "cast" && groups.length === 1 && !hasModes
    ? steps.find((step) => step.group && !step.maximumFromX && step.minimum === 0 && step.maximum > 0)
    : undefined;
  const pickerStep = ability ? (current?.group && !current.battlefield ? current : undefined)
    : xTargetStep ?? optionalTargetStep ?? (dockTargetList && current?.group ? current : undefined);
  const pickerGroup = groups.find((group) => String(group.id ?? "target") === pickerStep?.group);
  const modeLabels = record(schema.mode_labels);
  const sourceRef = String(action.card ?? action.source ?? "");
  const sourceCard = dockTargetList || modes.some(mode => !modeLabels[mode]) ? projectedChoiceCards(view).get(sourceRef) : undefined;
  const spellText = choiceRules(sourceCard, view, action);
  const selectedModeCount = list(values.modes).length;
  const modesReady = !hasModes || (schema.legal_mode_counts !== undefined
    ? list(schema.legal_mode_counts).includes(selectedModeCount)
    : selectedModeCount >= Number(schema.min_modes ?? schema.mode_count ?? 1));
  const selectedTargets = record(values[String(target?.name ?? "targets")]);
  const targetsReady = groups.every((group) => {
    const count = list(selectedTargets[String(group.id ?? "target")]).length;
    return count >= Number(group.min ?? 1) && count <= Number(group.max ?? 1);
  });
  const quotedPrice = target && modesReady && targetsReady
    ? (action.action === "activate" ? activationTargetQuote(action, selectedTargets, list(values.modes), values.cost_option) : undefined)
      ?? selectedTargetCostLabel(target, values) : "";
  const tableTargets = target && hasModes ? {
    field: String(target.name),
    groupIds: new Set(steps.flatMap((step) => step.field === target.name && step.group ? [step.group] : [])),
  } : undefined;
  if (tableTargets) onBoard.delete(tableTargets.field);
  const remaining = {
    ...form,
    fields: form.fields.filter((field) => !onBoard.has(String(field.name))),
    variants: form.variants ? {
      ...form.variants,
      options: list(form.variants.options).map((raw) => {
        const option = record(raw);
        return { ...option, fields: list(option.fields).filter((field) => !onBoard.has(String(record(field).name))) };
      }),
    } : undefined,
  };
  const hasRemainingChoices = activeFields(remaining, values).length > 0
    || list(activeVariants(remaining, values).options).length > 1;
  const cost = cardActionCost([action]);
  const cardPayment = ability ? steps.find(step => step.field === "cost_cards") : undefined;
  const mandatoryCostsReady = activeFields(remaining, values).every(field =>
    field.control !== "refs" || !field.required || list(values[String(field.name)]).length >= Number(field.minimum ?? 1));
  const enough = modesReady && targetsReady && mandatoryCostsReady
    && steps.every(step => step.selected.length >= step.minimum);
  const reviewReady = ability && !next && !commitBlocked && enough && steps.length > 0 && !validateChoices(form, values).length;
  // Back dismisses this particular draft. Removing a pick and reselecting
  // the same card is a new draft even when its serialized choices match.
  // Earlier steps have already advanced, including a deliberate "No
  // target". Wait for the final choice to fill before opening its receipt.
  const finishedPicking = current && current.selected.length > 0 && current.selected.length === current.maximum;
  const reviewing = reviewReady && !errors.length && (review?.values === values ? review.open
    : !hasRemainingChoices && finishedPicking);
  // A step is edited where its objects are shown. Back releases the last
  // pick, preserving earlier targets, X, modes and other form choices.
  function editStep(step: Step | undefined) {
    setReview({ values, open: false });
    dockTargetList?.change(false);
    if (!step) return;
    let edited = values;
    for (const later of steps.slice(steps.indexOf(step) + 1)) {
      edited = { ...edited, [later.field]: later.group
        ? { ...record(edited[later.field]), [later.group]: [] } : [] };
    }
    const last = step.selected.at(-1);
    onStage(step.id);
    if (last || edited !== values) onValues(last ? stageTableObject(step, last, edited) : edited);
  }
  const canAdvance = next && current.selected.length >= current.minimum && modesReady;
  const advanceLabel = current?.group && current.minimum === 0 && !current.selected.length
    ? current.maximum === 1 ? "No target" : "No targets" : "Next";
  function changeListedTargets(updated: ChoiceValues) {
    onValues(updated);
    if (next && current.group && list(record(updated[current.field])[current.group]).length === current.maximum) {
      dockTargetList?.change(false);
      onStage(next.id);
    }
  }
  const content = <>
    {ability ? <div data-action-source={sourceRef}>
      <AbilitySummary action={action} source={sourceCard} quote={quotedPrice} view={view} />
    </div> : <header data-action-source={sourceRef} className={dockTargetList ? "meridian-draft-source" : undefined}>
      {dockTargetList && sourceCard && <CardArtworkThumbnail value={sourceCard} view={view} size="small" />}
      <SeatLabel seat={view.decision?.actor} />
      <h2><ManaText text={actionTitle(action)} /></h2>{(quotedPrice || cost) && <p aria-live="polite"><ManaText text={quotedPrice || cost} /></p>}
    </header>}
    {ability && current && !pickerStep && <p className="ability-selection" role="status">
      {steps.length > 1 && <span>{stepIndex + 1} of {steps.length} ·</span>}
      {current.group ? current.label : current.battlefield ? "Choose on the battlefield" : "Choose a card"}
      {current.maximum > 1 && <span>{current.selected.length} / {current.maximum}</span>}
    </p>}
    {!ability && (!pickerStep || steps.length > 1) && <div className="draft-steps">
      {steps.map((step) =>
        <button key={step.id} type="button" className="secondary-button"
          aria-pressed={activeStep === step.id} onClick={() => onStage(step.id)}>
          <strong>{step.label}</strong>
          <span>{step.maximumFromX && step.maximum === 0 && step.selected.length === 0
            ? "Set X above 0 to select targets"
            : <>{step.selected.length} / {step.maximum}{step.selected.length ? ` · ${step.selected.map(labelFor).join(", ")}` : ""}</>}</span>
        </button>)}
    </div>}
    {hasRemainingChoices && <div className="contextual-fields">
      {typeof spellText === "string" && spellText && <details className="draft-spell-text">
        <summary>Spell text</summary>
        <p><ManaText text={spellText} /></p>
      </details>}
      <ChoiceFormView form={remaining} values={values} onChange={onValues} labelFor={labelFor} view={view}
        tableTargets={tableTargets} modeText={spellText} costLabels={manaCostOptionLabels(action)} />
    </div>}
    {errors.length > 0 && <p className="choice-warning" role="alert">{errors.join(" ")}</p>}
  </>;
  const pendingTarget = dockTargetList && steps.find(step => step.group && step.selected.length < step.minimum);
  const pendingPayment = cardPayment && cardPayment.selected.length < cardPayment.minimum
    && (!pendingTarget || activeStep === cardPayment.id) ? cardPayment : undefined;
  const boardPrompt = pendingTarget && (pendingTarget.minimum === 1 && /^target creature$/i.test(pendingTarget.label)
    ? "Target 1 creature" : ability && pendingTarget.maximum === 1 ? "Pick target" : "Choose targets");
  const actions = <>
    {onPayManually && <button type="button" className="secondary-button" onClick={onPayManually} disabled={disabled}>Use manual mana</button>}
    <button type="button" className="secondary-button" onClick={previous ? () => editStep(previous) : onCancel}
      disabled={disabled}>{previous ? "Back" : "Cancel"}</button>
    <button type="submit" data-testid={reviewing ? undefined : "submit-choice"}
      disabled={disabled || (!canAdvance && (commitBlocked || !enough))}>
      {canAdvance ? advanceLabel : pendingPayment ? paymentPrompt(action, pendingPayment.label, pendingPayment.minimum).prompt :
        boardPrompt || (action.action === "activate" ? (ability ? reviewReady ? "Review" : "Activate" : "Pay and activate")
        : castsWithNoTargets(form, values) ? "Cast with no targets" : "Cast spell")}
    </button>
  </>;
  return <>
    <form ref={formRef} data-modes={hasModes || undefined} data-ability={ability ? "draft" : undefined} className={`public-action-draft${pickerStep ? " x-target-draft" : ""}`} data-testid="public-action-draft"
      aria-label="Prepare action" onSubmit={(event) => {
        event.preventDefault();
        if (canAdvance && next) { dockTargetList?.change(false); onStage(next.id); }
        else if (reviewReady) setReview({ values, open: true });
        else onSubmit();
      }}
      onKeyDown={(event) => {
        if (formRef && event.key === "Escape" && !event.defaultPrevented && !event.nativeEvent.isComposing) {
          event.preventDefault();
          event.stopPropagation();
          onCancel();
          return;
        }
        if (event.repeat || event.nativeEvent.isComposing) return;
        if (xTargetStep && event.key === "Enter" && event.target instanceof HTMLInputElement && event.target.name === "x") {
          event.preventDefault();
          targetListButton.current?.focus();
        }
      }}>
      <div className={pickerStep ? "x-target-draft-fields" : "public-draft-fields"}>{content}</div>
      {pickerStep ? <footer>
        <div className="x-target-summary">
          <p role="status" data-testid={xTargetStep ? "x-target-status" : "optional-target-status"}>{pickerStep.maximum > 0
            ? <><strong>{pickerStep.minimum === pickerStep.maximum ? "Choose " : "Choose up to "}{pickerStep.maximum} {pickerStep.maximum === 1 ? "target" : "targets"}</strong>
              {(!ability || pickerStep.maximum > 1) && <span>{pickerStep.selected.length} selected</span>}</>
            : pickerStep.selected.length > 0 ? "Clear selected targets for X = 0" : "Set X above 0 to select targets"}</p>
          {pickerGroup && (pickerStep.maximum > 0 || pickerStep.selected.length > 0) &&
            <button ref={targetListButton} type="button" className="secondary-button" data-keyboard-choice
              aria-haspopup={dockTargetList ? undefined : "dialog"} aria-expanded={dockTargetList?.open} disabled={disabled}
              onClick={() => {
                onStage(pickerStep.id);
                if (dockTargetList) dockTargetList.change(!dockTargetList.open);
                else {
                  targetDialog.current?.showModal();
                  setTargetPickerOpen(true);
                }
              }}>{dockTargetList?.open ? "Choose on battlefield" : "Choose from list"}</button>}
        </div>
        <div className="x-target-actions">{actions}</div>
      </footer> : <footer>{actions}</footer>}
    </form>
    {reviewing && <AbilityReview action={action} source={sourceCard} view={view} quote={quotedPrice} disabled={disabled || commitBlocked}
      selections={[
        ...steps.map(step => ({ label: step.label, cards: step.selected.map(labelFor), payment: step.field === "cost_cards" })),
        ...activeFields(remaining, values).flatMap(field => {
          const value = values[String(field.name)];
          const option = list(field.options).map(record).find(row => row.value === value);
          const text = option?.label ?? (field.name === "x" ? value : undefined);
          return text === undefined ? [] : [{ label: String(field.label ?? field.name), cards: [String(text)], payment: true }];
        }),
      ]}
      onBack={() => editStep(current)} onConfirm={onSubmit} />}
    {dockTargetList?.open && target && pickerGroup && <section className="meridian-target-list" aria-label="Eligible targets">
      <TargetControl field={{ ...target, label: "Eligible targets", required: false, schema: { groups: [pickerGroup] } }}
        values={values} onChange={changeListedTargets} labelFor={labelFor} view={view} />
    </section>}
    {!dockTargetList && target && pickerGroup && <dialog ref={targetDialog} className="choice-dialog x-target-dialog"
      aria-labelledby={targetDialogTitle} onClose={() => setTargetPickerOpen(false)}
      onKeyDown={(event) => { if (event.key === "Escape") event.stopPropagation(); }}>
      <header>
        <div>
          <h2 id={targetDialogTitle}>Choose targets</h2>
          <p role="status">{pickerStep?.selected.length} of {pickerStep?.maximum} selected</p>
        </div>
        <button type="button" className="secondary-button" onClick={() => targetDialog.current?.close()}>Back to table</button>
      </header>
      {targetPickerOpen && <TargetControl field={{ ...target, label: "Eligible targets", required: false, schema: { groups: [pickerGroup] } }}
        values={values} onChange={onValues} labelFor={labelFor} view={view} />}
    </dialog>}
  </>;
}
