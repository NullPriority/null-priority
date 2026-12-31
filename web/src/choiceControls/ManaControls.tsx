import { useContext, useId } from "react";
import { ChoiceDockContext } from "../AdaptiveDecisionSurface.tsx";
import { ChoiceRows, FieldLabel, text } from "../ChoiceRows.tsx";
import { ManaText, spokenMana } from "../ManaText.tsx";
import { QuantityField } from "../QuantityField.tsx";
import { list, record, type ChoiceField } from "../choices.ts";
import type { JsonValue } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";

export function manaCode(value: string) {
  return ["W", "U", "B", "R", "G", "C"].find(code =>
    code === value || spokenMana(`{${code}}`) === value.toLowerCase() + " mana");
}

export function ManaPoolPayment({ field, value, onValue }: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const allocation = record(value);
  return (
    <details className="choice-field mana-pool">
      <summary><FieldLabel field={field} /></summary>
      <p>Leave all amounts at zero for automatic payment.</p>
      <ChoiceRows rows={list(field.rows).map(record)}>{row => {
        const id = text(row.id);
        const code = manaCode(text(row.color || row.label));
        return (
          <QuantityField key={id} className="choice-option" meridian={meridian} min={0} max={Number(row.maximum)}
            label={meridian && code ? <><ManaText text={`{${code}}`} />
              <span>{text(row.label).replace(/^[WUBRGC] · /, "")} ×{text(row.maximum)}</span></> : text(row.label)}
            accessibleName={text(row.label)} labelAfter
            value={Number(allocation[id] ?? 0)} onValue={raw => {
              const next = { ...allocation };
              const amount = Number(raw);
              if (amount === 0) delete next[id];
              else next[id] = amount;
              onValue(next);
            }} />
        );
      }}</ChoiceRows>
    </details>
  );
}

export function offeredManaColors(field: ChoiceField, view?: ProjectedView): string[] {
  const decision = view?.decision;
  if (decision?.kind !== "semantic.choice" || decision.ctx.operation !== "choose_mana"
    || decision.ctx.selection !== "one_color") return [];
  const colors = list(decision.ctx.colors);
  const options = list(field.options).map((option) => record(option).value);
  const matches = options.length === colors.length && options.every((option, index): option is string =>
    typeof option === "string" && /^[WUBRG]$/.test(option) && option === colors[index],
  );
  return matches ? options : [];
}

export function ManaColorChoice({ colors, value, onValue, named = false }: {
  named?: boolean;
  colors: string[];
  value: JsonValue | undefined;
  onValue: (value: string) => void;
}) {
  const group = useId();
  return <fieldset className="choice-field">
    <legend>{named ? "Color" : "Mana color"}</legend>
    <div className="mana-color-options">
      {colors.map((color) => {
        const symbol = `{${manaCode(color)}}`;
        const name = named ? spokenMana(symbol).replace(" mana", "") : spokenMana(symbol);
        return <label key={color} className="choice-option" title={name}>
          <input type="radio" name={group} value={color} aria-label={name}
            checked={value === color} onChange={() => onValue(color)} />
          <span className="mana-color-label" aria-hidden="true">
            <ManaText text={symbol} />
            <span className="mana-color-name">{name}</span>
          </span>
        </label>;
      })}
    </div>
  </fieldset>;
}

export function ManaModes({
  field,
  value,
  onValue,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const selected = JSON.stringify(value ?? {});
  const allowed = list(field.allowed_colors).map(String);
  if (allowed.length) {
    const total = Number(field.total ?? 0);
    const allocation = record(value);
    const assigned = Object.values(allocation).reduce<number>((sum, amount) => sum + Number(amount), 0);
    return (
      <fieldset className="choice-field mana-modes">
        <legend><FieldLabel field={field} /></legend>
        {field.count_parameter === "x" && <small>Announced X · {total}</small>}
        {meridian && !field.single_color
          ? <p className="choice-help" role="status">Any combination · {assigned} of {total} assigned</p>
          : <p>Add {total} mana{field.single_color ? " of one color" : " in any combination"}.</p>}
        {assigned > total && <button type="button" onClick={() => onValue({})}>Clear allocation</button>}
        <div className="mana-amounts">{allowed.map((color) => field.single_color ? (
          <label key={color} className="choice-option">
            <input type="radio" name={text(field.name)}
              checked={Number(allocation[color] ?? 0) === total && Object.keys(allocation).includes(color)}
              onChange={() => onValue({ [color]: total })} />
            {meridian ? <ManaText text={`{${color}}`} /> : <span>{color}</span>}
          </label>
        ) : <QuantityField key={color} className="choice-option" meridian={meridian}
          label={meridian ? <ManaText text={`{${color}}`} /> : <span>{color}</span>} accessibleName={`${color} mana to add`} labelAfter
          min={0} max={total} stepLimit={total - assigned + Number(allocation[color] ?? 0)}
          value={Number(allocation[color] ?? 0)} onValue={raw => onValue({ ...allocation, [color]: Number(raw) })} />)}
        </div>
      </fieldset>
    );
  }
  return (
    <fieldset className="choice-field mana-modes">
      <legend><FieldLabel field={field} /></legend>
      <div className="choice-options">
        {list(field.options).map((rawOption, index) => {
          const option = record(rawOption);
          const optionValue = option.value ?? {};
          return (
            <label key={JSON.stringify(optionValue)} className="choice-option">
              <input
                type="radio"
                name={text(field.name)}
                data-testid={`choice-${text(field.name)}-${index}`}
                checked={selected === JSON.stringify(optionValue)}
                onChange={() => onValue(structuredClone(optionValue))}
              />
              <span>{text(option.label)}</span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
