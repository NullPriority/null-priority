import { FieldLabel, fieldTitle, optionLabel, RefOptions, text, useOrderDrag } from "./ChoiceRows";
import { ScalarOptions } from "./ScalarOptions";
import "./sort-order.css";
import "./choice-rows.css";
import { useContext, useId, useMemo, useState } from "react";
import { CardNameInput } from "./CardNameInput";
import { ChoiceDockContext } from "./AdaptiveDecisionSurface";
import { CardChoiceGrid, projectedChoiceCards } from "./CardChoiceGrid";
import { CardArtworkThumbnail, cardName } from "./CardSurface";
import { CombatAssignment } from "./CombatAssignment";
import { ManaText, spokenMana } from "./ManaText";
import "./tabletop/targetChoices.css";
import { QuantityField } from "./QuantityField";
import "./tabletop/manaChoices.css";
import type { ChoiceForm, JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { visibleCardRules } from "./table/inspection/visibleCardRules";
import { activationText, visibleObjectLabel } from "./tablePresentation";
import { projectedCardSeat, SeatLabel, tableSeat } from "./SeatLabel";
import { usesCardChoiceGrid } from "./table/inspection/choicePresentation";
import {
  activeFields,
  activeVariants,
  choicesWithDefaults,
  DAMAGE_ALLOCATION_FIELD,
  list,
  MANA_POOL_PAYMENT_FIELD,
  quotedModes,
  record,
  selectedTargetCostLabel,
  type ChoiceField,
  type ChoiceValues,
} from "./choices";
import { AssignmentMap, DamageAssignments, ObjectMap, QuantityMap } from "./choiceControls/AssignmentControls.tsx";
import { CopyTargets } from "./choiceControls/CopyTargets.tsx";
import { manaCode, ManaColorChoice, ManaModes, ManaPoolPayment, offeredManaColors } from "./choiceControls/ManaControls.tsx";
import { OrderedPartition } from "./choiceControls/OrderedPartition.tsx";
import { TargetControl } from "./choiceControls/TargetControl.tsx";

export { ObjectMap, OrderedPartition, TargetControl };

export function choiceRules(card: JsonValue | undefined, view: ProjectedView, action?: LegalAction) {
  const source = record(card);
  if (source.fd || source.n === "?") return "";
  const effect = action?.action === "activate" ? activationText(action).effect : "";
  if (effect.includes("•")) return effect;
  const definition = view.definitions[String(source.cid ?? "")];
  const face = action?.face ? list(definition?.faces).findIndex(row => record(row).n === action.face) : -1;
  const { oracle, display } = visibleCardRules(source, definition, face >= 0 ? face : undefined);
  return display.text_mode === "override" ? String(display.text ?? "") : oracle;
}

interface Props {
  form: ChoiceForm;
  values: ChoiceValues;
  onChange: (values: ChoiceValues) => void;
  labelFor: (value: string) => string;
  view?: ProjectedView;
  tableTargets?: { field: string; groupIds: ReadonlySet<string> };
  onInspect?: (card: JsonValue, anchor?: HTMLElement) => void;
  onEndInspection?: () => void;
  modeText?: string;
  costLabels?: Readonly<Record<string, string>>;
}

function TriggerOrderCards({ field, value, onValue, labelFor, view }: {
  field: ChoiceField; value: JsonValue | undefined;
  onValue: (value: JsonValue) => void; labelFor: (ref: string) => string;
  view: ProjectedView;
}) {
  const order = list(value).map(String).reverse();
  const drag = useOrderDrag(order, next => onValue(next.reverse()));
  const artByRef = new Map(list(view.decision?.ctx.preview_cards).map((card) => [text(record(card).id), card]));
  const names = new Map(list(field.options).map(record).map((row) => [
    text(row.value), optionLabel(row.label, row.value, labelFor),
  ]));
  function rearrange(from: number, to: number) {
    if (from < 0 || to < 0 || to >= order.length || from === to) return;
    const next = [...order];
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    onValue(next.reverse());
  }
  return <fieldset className="choice-field trigger-order-field">
    <legend className="sr-only">Trigger resolution order</legend>
    <ol className="trigger-order-cards" aria-live="polite">
      {order.map((ref, index) => {
        const art = artByRef.get(ref);
        const label = names.get(ref) ?? labelFor(ref);
        const divider = label.indexOf(" — ");
        return (
          <li key={ref} {...drag(index)}>
            <i className="np-grip" aria-hidden="true" />
            <span className="trigger-order-position" aria-hidden="true">
              {index + 1}
              {art && <CardArtworkThumbnail value={art} view={view} />}
            </span>
            <div className="trigger-order-info">
              <small>{index === 0 ? "Resolves first" : index === order.length - 1 ? "Resolves last" : `Resolves #${index + 1}`}</small>
              <strong>{divider > 0 ? label.slice(0, divider) : label}</strong>
              {divider > 0 && <span><ManaText text={label.slice(divider + 3)} /></span>}
            </div>
            <div className="trigger-order-moves">
              <button type="button" className="link-button" disabled={index === 0}
                aria-label={`Move trigger ${index + 1} earlier in resolution`} onClick={() => rearrange(index, index - 1)}>↑</button>
              <button type="button" className="link-button" disabled={index === order.length - 1}
                aria-label={`Move trigger ${index + 1} later in resolution`} onClick={() => rearrange(index, index + 1)}>↓</button>
            </div>
          </li>
        );
      })}
    </ol>
  </fieldset>;
}

function EntryCreatureTypePicker({ field, value, onValue, types }: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: string) => void;
  types: Record<string, JsonValue>;
}) {
  const [query, setQuery] = useState("");
  const [showAll, setShowAll] = useState(false);
  const options = list(field.options).map(record);
  const filter = query.trim().toLowerCase();
  const preferred = options.some((option) => record(types[text(option.value)]).preferred === true);
  const showCatalog = showAll || Boolean(filter) || !preferred;
  const matches = options.flatMap((option) => {
    const ref = text(option.value);
    const type = record(types[ref]);
    const label = text(type.label ?? option.label ?? option.value);
    const visible = !type.label || showCatalog || type.preferred === true || ref === value;
    return visible && label.toLowerCase().includes(filter) ? [{ ref, label }] : [];
  });
  const radioName = useId();

  return <fieldset className="choice-field creature-type-choice">
    <legend>Creature type</legend>
    <div className="creature-type-tools">
      <label className="choice-filter">
        <span>Search all creature types</span>
        <input type="search" value={query} onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }} />
      </label>
      {preferred && !filter && <button type="button" className="secondary-button" aria-pressed={showAll}
        onClick={() => setShowAll((current) => !current)}>
        {showAll ? "Show types in your deck" : "Show all types"}
      </button>}
    </div>
    {!showCatalog && <small>Types in your deck</small>}
    {matches.length === 0 && <p role="status">No matching creature types.</p>}
    <div className="creature-type-options">
      {matches.map(({ ref, label }) => <label key={ref} className="choice-option">
        <input type="radio" name={radioName} value={ref} checked={ref === value} onChange={() => onValue(ref)} />
        {label}
      </label>)}
    </div>
  </fieldset>;
}

function ChoiceControl({
  field,
  values,
  onChange,
  labelFor,
  modeText,
  tableTargetGroups,
  fixedModes,
  view,
  cards,
  onInspect,
  onEndInspection,
}: {
  field: ChoiceField;
  values: ChoiceValues;
  onChange: (values: ChoiceValues) => void;
  labelFor: (value: string) => string;
  modeText?: string;
  tableTargetGroups?: ReadonlySet<string>;
  fixedModes?: boolean;
  view?: ProjectedView;
  cards?: Map<string, JsonValue>;
  onInspect?: Props["onInspect"];
  onEndInspection?: Props["onEndInspection"];
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const name = text(field.name);
  const control = text(field.control);
  const value = values[name];
  const set = (next: JsonValue) => {
    const updated = { ...values, [name]: next };
    if (name === "x" && value !== next) delete updated[DAMAGE_ALLOCATION_FIELD];
    if ((name === "replacement" || name === "replacement_event") && value !== next) {
      if (name === "replacement_event") {
        const issued = record(view?.decision?.ctx.event_effect_options);
        const allowed = list(issued[text(next)]);
        if (allowed.length && !allowed.includes(updated.replacement)) updated.replacement = allowed[0];
      }
      delete updated.prevention_allocation;
      delete updated.card_name;
      delete updated.replacement_objects;
    }
    onChange(updated);
  };
  if (control === MANA_POOL_PAYMENT_FIELD) return <ManaPoolPayment field={field} value={value} onValue={set} />;
  if (control === "mana_modes") return <ManaModes field={field} value={value} onValue={set} />;
  if (control === "refs") return <RefOptions field={field} value={value} onValue={set} labelFor={labelFor}
    cards={cards} onInspect={onInspect} onEndInspection={onEndInspection}
    landOwnership={name === "objects" && view?.decision?.ctx.operation === "choose_untap_lands"
      ? record(view.decision.ctx.land_ownership) : undefined} />;
  if (control === "ordered_partition") return <OrderedPartition field={field} value={value} onValue={set} labelFor={labelFor} view={view} onInspect={onInspect} />;
  if (control === "targets") return <>
    <TargetControl fixedModes={fixedModes} modeText={modeText} field={field} values={values} onChange={onChange} labelFor={labelFor} tableTargetGroups={tableTargetGroups}
      view={view} onInspect={onInspect} onEndInspection={onEndInspection} />
    {!tableTargetGroups && selectedTargetCostLabel(field, values) && <p role="status">{selectedTargetCostLabel(field, values)}</p>}
  </>;
  if (control === "assignment_map") return <AssignmentMap values={values} field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "damage_assignments") return <DamageAssignments cards={cards} onInspect={onInspect} onEndInspection={onEndInspection}
    field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "object_map") return <ObjectMap view={view} field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "quantity_map") return <QuantityMap field={field} value={value} onValue={set} labelFor={labelFor} />;
  if (control === "boolean") {
    const legalValues = list(field.legal_values).filter(
      (candidate): candidate is boolean => typeof candidate === "boolean",
    );
    const options = legalValues.length ? legalValues : [false, true];
    const selected = typeof value === "boolean" ? value : options[0];
    return (
      <label className="choice-field">
        <FieldLabel field={field} />
        <select data-testid={`choice-${name}`} value={String(selected)} onChange={(event) => set(event.target.value === "true")}>
          {options.map((option) => <option key={String(option)} value={String(option)}>{option ? "Yes" : "No"}</option>)}
        </select>
      </label>
    );
  }
  if (control === "integer") {
    const x = meridian && name === "x";
    return <QuantityField className={x ? "choice-field mana-x" : "choice-field"} meridian={meridian}
      label={x && fieldTitle(field) === "X" ? <ManaText text="{X}" /> : <FieldLabel field={field} />}
      accessibleName={fieldTitle(field)} min={Number(field.minimum ?? 0)}
      max={field.maximum === undefined ? undefined : Number(field.maximum)}
      value={meridian ? text(value ?? 0) : Number(value ?? 0)}
      inputProps={{ "data-testid": `choice-${name}`, name, required: meridian && Boolean(field.required) }}
      onValue={raw => set(meridian && (raw === "" || raw === "-") ? "" : Number(raw))} />;
  }
  if (control === "text" && (name === "card_name" ||
      (name === "name" && (view?.decision?.ctx.operation === "choose_name" || /card name|name a card/i.test(text(field.label)))))) {
    const prompt = text(field.label) + " " + text(view?.decision?.ctx.prompt);
    const scope = /\bnonland\b/i.test(prompt) ? "nonland" : /\bland card name\b/i.test(prompt) ? "land" : "any";
    return <label className="choice-field"><FieldLabel field={field} />
      <CardNameInput name={name} value={text(value)} onChange={set} scope={scope}
        maxLength={field.max_length === undefined ? undefined : Number(field.max_length)} />
    </label>;
  }
  if (control === "text" && name === "number" && view?.decision?.ctx.operation === "secret_number_extremes") {
    return <label className="choice-field">
      <FieldLabel field={field} />
      <input data-testid="choice-number" type="text" inputMode="numeric" autoComplete="off" spellCheck={false}
        required={Boolean(field.required)} pattern="[0-9]+" title="Enter a whole number using digits 0–9"
        maxLength={field.max_length === undefined ? undefined : Number(field.max_length)}
        value={text(value)} onChange={(event) => set(event.target.value)} />
      <small>Private until everyone chooses. All numbers will be revealed together.</small>
    </label>;
  }
  if (control === "text") {
    return (
      <label className="choice-field"><FieldLabel field={field} />
        <input data-testid={`choice-${name}`} maxLength={field.max_length === undefined ? undefined : Number(field.max_length)} value={text(value)} onChange={(event) => set(event.target.value)} />
      </label>
    );
  }
  if (control === "select" && name === "choice" && field.required === true) {
    const colors = offeredManaColors(field, view);
    if (colors.length) return <ManaColorChoice colors={colors} value={value} onValue={set} />;
    if (meridian && view?.decision?.ctx.operation === "choose_color") {
      const options = list(field.options).map(record);
      const offered = options.map(option => text(option.value));
      if (offered.length && offered.every((color, i) => manaCode(color) &&
        manaCode(color) === manaCode(text(options[i].label)) && options[i].available !== false)) {
        return <ManaColorChoice named colors={offered} value={value} onValue={set} />;
      }
    }
  }
  if (control === "select" || control === "ref") {
    const sources = name === "replacement" && view?.decision?.kind === "replacement.order"
      ? new Map(list(view.decision.ctx.options).map((row) => {
        const { id, source } = record(row);
        return [text(id), text(source)];
      })) : undefined;
    const options = list(field.options).map(rawOption => {
      const option = record(rawOption);
      const rawValue = option.value;
      const source = sources?.get(text(rawValue));
      const subject = name === "aura_target" && view ? cards?.get(text(rawValue)) : undefined;
      const controller = subject && view ? projectedCardSeat(view, subject) : undefined;
      const owner = tableSeat(record(subject).owner) ?? controller;
      const resolve = (ref: string) => {
        const visible = labelFor(ref);
        if (ref === source && (!visible || visible === ref || visible === "?" || visible === "Unavailable object"))
          return "Unrevealed source";
        return visible;
      };
      const supplied = text(option.label);
      const label = source && supplied.startsWith(source + ":")
        ? resolve(source) + visibleObjectLabel(supplied.slice(source.length), resolve)
        : optionLabel(option.label, rawValue, resolve);
      const seat = name === "aura_target" ? tableSeat(rawValue) : undefined;
      const subjectLabel = subject && controller ? `${cardName(subject)} · ${owner === controller
        ? `Seat ${controller}` : `Seat ${controller} controls, Seat ${owner} owns`}` : seat ? `Seat ${seat}` : label;
      return { label: subjectLabel, value: rawValue, disabled: option.available === false };
    });
    if (control === "select") return <ScalarOptions name={name} label={fieldTitle(field) + (field.required ? " *" : "")}
      required={Boolean(field.required)} options={options} value={value} onChange={set} />;
    return (
      <label className="choice-field"><FieldLabel field={field} />
        <select data-testid={`choice-${name}`} value={text(value)} onChange={(event) => set(event.target.value)}>
          {!field.required && <option value="">None</option>}
          {options.map(option =>
            <option key={text(option.value)} value={text(option.value)}>{option.label}</option>)}
        </select>
      </label>
    );
  }
  if (control === "copy_targets") return <CopyTargets field={field} value={value} onValue={set} labelFor={labelFor} />;
  return field.required ? null
    : <p className="choice-warning">A newer browser build can show this optional control.</p>;
}

function PublicBallots({ decision }: { decision?: ProjectedView["decision"] }) {
  if (!decision) return null;
  const { ctx } = decision;
  const planar = ctx.operation === "public_planar_vote";
  if (!planar && ctx.operation !== "p2_b3_16_plea_for_power_vote" &&
      !(ctx.operation === "p2_b3_16_sail_into_the_west_vote" && ctx.stage === "vote")) return null;
  const ballots = planar ? list(ctx.choices).map(record).map(({ player, choice }) => [player, choice])
    : list(ctx.ballots).map(list);
  return <div className="choice-field" role="group" aria-label="Public vote">
    <strong><SeatLabel seat={decision.actor} /> · One public ballot</strong>
    {ballots.map(([seat, choice], index) =>
      <span key={index}><SeatLabel seat={text(seat)} /> voted for {text(choice)}</span>)}
  </div>;
}

export function ChoiceFormView({ form, values, onChange, labelFor, view, tableTargets, modeText, costLabels, onInspect, onEndInspection }: Props) {
  const costGroup = useId();
  if (form.v !== 1) return null;
  const variants = activeVariants(form, values);
  const selector = text(variants.field || "cost_option");
  const variantOptions = list(variants.options).map(record);
  const showPrices = variantOptions.some((option) => costLabels?.[text(option.value)]);
  const selectedCost = text(values[selector] ?? variants.default);
  const fixed = quotedModes(form, values);
  const changeCost = (value: string) => {
    const next = { ...values, [selector]: value };
    if (fixed) delete next.modes;
    onChange(choicesWithDefaults(form, next));
  };
  const fields = activeFields(form, values);
  const decisionKind = view?.decision?.kind;
  const { meridian } = useContext(ChoiceDockContext);
  const entryTypes = record(view?.decision?.ctx.entry_creature_types);
  const cardPicker = (field: ChoiceField) => usesCardChoiceGrid(field, view?.decision, meridian);
  const needsCards = fields.some((field) => cardPicker(field) || field.control === "damage_assignments" || field.control === "refs" || field.name === "aura_target");
  const cards = useMemo(() => view && needsCards ? projectedChoiceCards(view) : undefined, [view, needsCards]);
  return (
    <div className="choice-form-fields" onMouseLeave={onEndInspection}>
      {view?.decision?.ctx.secret_vote === true
        ? <div className="choice-field" role="group" aria-label="Secret vote">
            <strong>Secret vote</strong>
            <span>Only you can see your ballot until everyone votes.</span>
          </div>
        : <PublicBallots decision={view?.decision} />}
      {variantOptions.length > 1 && (showPrices ? (
        <fieldset className="choice-field" data-testid={`choice-${selector}`}>
          <legend>{text(variants.label || "Casting cost")}</legend>
          <div className="choice-options">
            {variantOptions.map((option) => {
              const value = text(option.value);
              const label = costLabels?.[value] ?? text(option.label);
              return <label key={value} className="choice-option">
                <input type="radio" name={costGroup} value={value} checked={selectedCost === value}
                  aria-label={spokenMana(label)} onChange={() => changeCost(value)} />
                <ManaText text={label} />
              </label>;
            })}
          </div>
        </fieldset>
      ) : (
        <label className="choice-field">
          {text(variants.label || "Casting cost")}
          <select
            data-testid={`choice-${selector}`}
            value={selectedCost}
            onChange={(event) => changeCost(event.target.value)}
          >
            {variantOptions.map((option) => <option key={text(option.value)} value={text(option.value)}>
              {optionLabel(option.label, option.value, labelFor)}</option>)}
          </select>
        </label>
      ))}
      {fields.map((field) => {
        const name = text(field.name);
        const onValue = (value: JsonValue) => onChange({ ...values, [name]: value });
        if (view && decisionKind === "trigger.order" && field.control === "refs" && field.ordered) {
          return <TriggerOrderCards key={name} field={field} value={values[name]} onValue={onValue} labelFor={labelFor}
            view={view} />;
        }
        if (name === "replacement" && list(field.options).some((raw) => entryTypes[text(record(raw).value)])) {
          return <EntryCreatureTypePicker key={name} field={field} value={values[name]} onValue={onValue} types={entryTypes} />;
        }
        if (view && cards && cardPicker(field)) {
          return <CardChoiceGrid key={name} field={field} value={values[name]}
            onValue={onValue} labelFor={labelFor} view={view} cards={cards} onInspect={onInspect} onEndInspection={onEndInspection} />;
        }
        if (view && field.control === "assignment_map" && (name === "attackers" || name === "blocks")) {
          return <CombatAssignment key={name} field={field} value={values[name]} onValue={onValue}
            view={view} labelFor={labelFor} onInspect={onInspect} />;
        }
        return <ChoiceControl modeText={modeText} key={name} field={field} values={values} onChange={onChange} labelFor={labelFor}
          fixedModes={field.control === "targets" && Boolean(fixed)}
          view={view} cards={cards} onInspect={onInspect} onEndInspection={onEndInspection} tableTargetGroups={tableTargets?.field === name ? tableTargets.groupIds : undefined} />;
      })}
    </div>
  );
}
