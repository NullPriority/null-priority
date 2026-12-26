import { useContext } from "react";
import { ChoiceDockContext } from "../AdaptiveDecisionSurface.tsx";
import { ChoiceRows, choicePageSize, FieldLabel, optionLabel, testValue, text } from "../ChoiceRows.tsx";
import { DestinationPiles } from "../DestinationPiles.tsx";
import { QuantityField } from "../QuantityField.tsx";
import { tableSeat } from "../SeatLabel.tsx";
import { fixedDamageSource, list, record, type ChoiceField, type ChoiceValues } from "../choices.ts";
import type { JsonValue } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import type { ChoiceInspectHandler } from "./OrderedPartition.tsx";

// Page the controls only. Original indices, validation and submission always
// refer to the entire issued field, including rows outside the visible page.
export function AssignmentMap({
  values,
  field,
  value,
  onValue,
  labelFor,
}: {
  values: ChoiceValues;
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const selected = record(value);
  const source = record(values[text(field.source_assignment)]);
  const assigned = new Set(Object.values(selected).flatMap(entry =>
    Array.isArray(entry) ? entry.map(text) : [text(entry)]));
  const minimumGroups = record(field.minimum_group_sizes);
  return (
    <fieldset className="choice-field assignment-map">
      <legend><FieldLabel field={field} /></legend>
      {Object.entries(minimumGroups).map(([target, rawMinimum]) => (
        <p className="choice-help" key={target}>
          {labelFor(target)} requires either no assignments or at least{" "}
          {text(rawMinimum)}.
        </p>
      ))}
      <ChoiceRows rows={list(field.rows)}>{rawRow => {
        const row = record(rawRow);
        const key = text(row.value);
        const maximum = Number(row.maximum ?? 1);
        const unassignedSource = Boolean(field.source_assignment && !Object.hasOwn(source, key));
        const blocked = (option: ChoiceField) => unassignedSource || option.available === false ||
          Boolean(field.exclude_assigned && Object.hasOwn(source, text(option.value))) ||
          Boolean(field.distinct_options && assigned.has(text(option.value)));
        if (maximum > 1) {
          const chosen = Array.isArray(selected[key]) ? list(selected[key]).map(text) : text(selected[key]) ? [text(selected[key])] : [];
          return (
            <fieldset key={key} className="choice-field">
              <legend>{optionLabel(row.label, row.value, labelFor)}</legend>
              <p className="choice-help">Choose up to {maximum} {text(field.choice_label) || "attackers"}.</p>
              {list(row.options).map((rawOption) => {
                const option = record(rawOption);
                const ref = text(option.value);
                return <label key={ref} className="choice-option">
                  <input type="checkbox" data-testid={`choice-${text(field.name)}-${testValue(key)}-${testValue(ref)}`}
                    checked={chosen.includes(ref)} disabled={!chosen.includes(ref) && (chosen.length >= maximum || blocked(option))}
                    onChange={(event) => {
                      const refs = event.target.checked ? [...chosen, ref] : chosen.filter((item) => item !== ref);
                      const next = { ...selected };
                      if (refs.length) next[key] = refs;
                      else delete next[key];
                      onValue(next);
                    }} />
                  <span>{optionLabel(option.label, option.value, labelFor)}</span>
                </label>;
              })}
            </fieldset>
          );
        }
        return (
          <label key={key}>
            {optionLabel(row.label, row.value, labelFor)}
            <select
              data-testid={`choice-${text(field.name)}-${testValue(key)}`}
              value={text(selected[key])}
              disabled={unassignedSource && !selected[key]}
              onChange={(event) => {
                const next = { ...selected };
                if (event.target.value) next[key] = event.target.value;
                else delete next[key];
                onValue(next);
              }}
            >
              <option value="">Do not assign</option>
              {list(row.options).map((rawOption) => {
                const option = record(rawOption);
                return <option key={text(option.value)} value={text(option.value)}
                  disabled={selected[key] !== option.value && blocked(option)}>{optionLabel(option.label, option.value, labelFor)}</option>;
              })}
            </select>
          </label>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}

export function DamageAssignments({
  cards,
  onInspect,
  onEndInspection,
  field,
  value,
  onValue,
  labelFor,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
  cards?: Map<string, JsonValue>;
  onInspect?: ChoiceInspectHandler;
  onEndInspection?: () => void;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  function damageName(ref: string) {
    const card = cards?.get(ref);
    if (!card || !onInspect) return labelFor(ref);
    const inspect = () => onInspect(card);
    return <span data-damage-ref={ref} tabIndex={0} onFocus={inspect} onBlur={onEndInspection}
      onMouseEnter={inspect} onMouseLeave={onEndInspection}>{labelFor(ref)}</span>;
  }
  const sources = record(record(field.combat).damage_sources);
  const assignments = list(value).map(record);
  const editable = Object.entries(sources).filter(([source]) => !fixedDamageSource(field, source));
  const totals = new Map<string, number>();
  const shares = new Map<string, Map<string, number>>();
  for (const row of assignments) {
    const source = text(row.source);
    const amount = Number(row.amount ?? 0);
    totals.set(source, (totals.get(source) ?? 0) + amount);
    if (!shares.has(source)) shares.set(source, new Map());
    shares.get(source)!.set(text(row.target), amount);
  }
  function update(source: string, target: string, nextAmount: number) {
    const next = assignments.filter((row) => !(row.source === source && row.target === target));
    if (nextAmount > 0) next.push({ source, target, amount: nextAmount });
    onValue(next);
  }
  return (
    <fieldset className="choice-field damage-assignments">
      <legend><FieldLabel field={field} /></legend>
      <ChoiceRows rows={editable}>{([source, rawSource]) => {
        const sourceData = record(rawSource);
        const power = Number(sourceData.power ?? 0);
        const assigned = totals.get(source) ?? 0;
        const remaining = power - assigned;
        return (
          <div key={source} className="damage-source">
            <strong>{damageName(source)} assigns {power} damage</strong>
            <p className="choice-help" role="status">
              {assigned} assigned · {remaining < 0 ? `${-remaining} over the limit` : `${remaining} remaining`}
            </p>
            {sourceData.as_unblocked_recipient && (
              <p>Assign all damage to {damageName(text(sourceData.as_unblocked_recipient))}, or use the ordinary assignment to blockers.</p>
            )}
            {list(sourceData.targets).map((rawTarget) => {
              const target = text(rawTarget);
              const current = shares.get(source)?.get(target) ?? 0;
              const label = labelFor(target);
              return <QuantityField key={target} label={damageName(target)}
                accessibleName={meridian ? `${labelFor(source)} damage to ${label}` : label} meridian={meridian}
                min={0} max={power} stepLimit={remaining + current} value={current}
                onValue={raw => update(source, target, Number(raw))} />;
            })}
          </div>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}

export function QuantityMap({ field, value, onValue, labelFor }: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const amounts = record(value);
  const budget = Number(field.exact_total ?? field.maximum_total);
  const total = Object.values(amounts).reduce<number>((sum, amount) => sum + Number(amount), 0);
  return (
    <fieldset className="choice-field target-allocation">
      <legend><FieldLabel field={field} /></legend>
      <p role={meridian ? "status" : undefined}>{total} of {budget} assigned{meridian ? ` · ${budget - total} remaining` : ""}</p>
      {Number(field.minimum_each) > 1 &&
        <small>Assign zero or at least {text(field.minimum_each)} to each.</small>}
      <ChoiceRows rows={list(field.options)}>{rawOption => {
        const option = record(rawOption);
        const ref = text(option.value);
        const current = Number(amounts[ref] ?? 0);
        const available = typeof option.maximum === "number" ? option.maximum : undefined;
        const label = available === undefined ? labelFor(ref) : text(option.label);
        return <QuantityField key={ref} className="choice-option" meridian={meridian}
            inputProps={{ "data-testid": `choice-${text(field.name)}-${testValue(ref)}` }}
            label={<span>{label}{available !== undefined && ` · ${available} available`}</span>} accessibleName={label} labelAfter
            min={0} max={Math.min(available ?? budget, Number(field.maximum_each ?? budget))} stepLimit={budget - total + current}
            value={current} onValue={raw => {
              const next = { ...amounts };
              const amount = Number(raw);
              if (amount === 0) delete next[ref];
              else next[ref] = amount;
              onValue(next);
            }} />;
      }}</ChoiceRows>
    </fieldset>
  );
}

export function ObjectMap({
  view,
  field,
  value,
  onValue,
  labelFor,
}: {
  view?: ProjectedView;
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const selected = record(value);
  const options = list(field.options).map(record);
  const taken = new Set(Object.values(selected));
  const rawKeys = options.map(option => String(option.value));
  const optionKeys = new Set(rawKeys).size === options.length && !rawKeys.includes("")
    ? rawKeys : options.map((_, index) => String(index));
  const destinations = options;
  if (useContext(ChoiceDockContext).meridian && view && field.name === "destinations" && destinations.length === 2
    && destinations.every(o => o.available !== false && text(o.value))) {
    const keys = list(field.keys).map(text);
    return <fieldset className="choice-field choice-partition">
      <legend><FieldLabel field={field} /></legend>
      <DestinationPiles view={view} label={labelFor}
        groups={[{ key: "", title: "Unassigned" }, ...destinations.map(o => ({ key: text(o.value), title: text(o.label) || text(o.value) }))]
          .map(g => ({ ...g, cards: keys.filter(id => text(selected[id]) === g.key) }))}
        move={(id, key) => {
          const next = { ...selected };
          if (key) next[id] = key; else delete next[id];
          onValue(next);
        }} />
    </fieldset>;
  }
  return (
    <fieldset className="choice-field object-map">
      <legend><FieldLabel field={field} /></legend>
      {list(field.keys).length > choicePageSize && <small role="status">
        {Object.keys(selected).length} of {list(field.keys).length} assigned
        {field.minimum !== undefined && ` · ${text(field.minimum)} required`}
      </small>}
      <ChoiceRows rows={list(field.keys)}>{(rawKey, index) => {
        const key = text(rawKey);
        const attacker = field.name === "attacking" && /^attacking:\d+$/.test(key);
        return (
          <label key={key}>
            {attacker ? "Attacker " + (index + 1) : labelFor(key)}
            {field.name === "fight_pairs" && " · " + (index + 1)}
            <select
              data-testid={`choice-${text(field.name)}-${testValue(key)}`}
              value={Object.hasOwn(selected, key) ? optionKeys[options.findIndex(o => o.value === selected[key])] ?? "" : ""}
              onChange={(event) => {
                const next = { ...selected };
                const option = options[event.target.selectedIndex - 1];
                if (option) next[key] = option.value;
                else delete next[key];
                onValue(next);
              }}
            >
              <option value="">Choose…</option>
              {options.map((option, i) => {
                const used = field.distinct_options === true && selected[key] !== option.value && taken.has(option.value);
                return <option key={i} value={optionKeys[i]} disabled={option.available === false || used}>
                  {field.name === "fight_pairs" ? labelFor(text(option.value))
                    : attacker && tableSeat(option.value) ? "Seat " + tableSeat(option.value) : text(option.label)}
                </option>;
              })}
            </select>
          </label>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}
