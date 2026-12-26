import { useContext } from "react";
import { ChoiceDockContext } from "../AdaptiveDecisionSurface.tsx";
import { ChoiceRows, FieldLabel, testValue, text } from "../ChoiceRows.tsx";
import { copyTargetGroups, copyTargetSlots, list, record, targetSelectionPrompt, type ChoiceField } from "../choices.ts";
import type { JsonValue } from "../generated/protocol.ts";

export function CopyTargets({
  field,
  value,
  onValue,
  labelFor,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
}) {
  const { meridian } = useContext(ChoiceDockContext);
  const copies = list(field.copies).map(record);
  const submitted = field.single_copy ? [value ?? []] : list(value);
  function updateCopies(next: JsonValue[]) {
    onValue(field.single_copy ? next[0] ?? [] : next);
  }
  function selectedFor(
    entry: JsonValue | undefined,
    group: ChoiceField,
    groupCount: number,
  ): string[] {
    if (Array.isArray(entry)) {
      if (groupCount === 1) return entry.map(String);
      const legal = new Set(list(group.legal_refs).map(String));
      return entry.map(String).filter((ref) => legal.has(ref));
    }
    return list(record(entry)[text(group.id || "target")]).map(String);
  }
  function toggle(index: number, group: ChoiceField, ref: string, checked: boolean) {
    const groups = copyTargetGroups(copies[index]);
    const current = submitted[index];
    const grouped: Record<string, JsonValue> = {};
    for (const candidate of groups) {
      const id = text(candidate.id || "target");
      grouped[id] = selectedFor(current, candidate, groups.length);
    }
    const id = text(group.id || "target");
    const selected = list(grouped[id]).map(String);
    const maximum = Number(group.max ?? 1);
    let next = checked ? [...selected, ref] : selected.filter((item) => item !== ref);
    if (next.length > maximum) {
      if (maximum !== 1) return;
      next = [ref];
    }
    grouped[id] = next;
    const nextCopies = [...submitted];
    nextCopies[index] = grouped;
    updateCopies(nextCopies);
  }
  return (
    <fieldset className="choice-field copy-targets">
      <legend><FieldLabel field={field} /></legend>
      <ChoiceRows rows={copies}>{(copy, index) => {
        if (field.may_retain_each_default) {
          const slots = copyTargetSlots(copy);
          const selected = list(submitted[index]);
          return <div key={index} className="target-group">
            {(!meridian || copies.length > 1) && <strong>Copy {index + 1}</strong>}
            {slots.map((slot) => {
              const current = record(selected[slot.index]);
              const keeping = Object.hasOwn(current, "retain")
                || selected[slot.index] === slot.original;
              return <label key={slot.index} className="choice-option">
                {meridian && slots.length === 1 ? "Target" : `Target ${slot.index + 1}`}
                <select
                  data-testid={`choice-copy-${index}-slot-${slot.index}`}
                  value={keeping ? "__retain_original" : text(current.ref || selected[slot.index])}
                  onChange={(event) => {
                    const nextSelection = [...selected];
                    nextSelection[slot.index] = event.target.value === "__retain_original"
                      ? { retain: slot.index }
                      : { group: text(slot.group.id || "target"), ref: event.target.value };
                    const nextCopies = [...submitted];
                    nextCopies[index] = nextSelection;
                    updateCopies(nextCopies);
                  }}
                >
                  <option value="__retain_original">{meridian ? `Keep ${labelFor(slot.original)}` : `Keep original target (${labelFor(slot.original)})`}</option>
                  {list(slot.group.legal_refs).map((rawRef) => {
                    const ref = text(rawRef);
                    return <option key={ref} value={ref}>{meridian ? `Choose ${labelFor(ref)}` : `Choose current object (${labelFor(ref)})`}</option>;
                  })}
                </select>
              </label>;
            })}
            {slots.length === 0 && <span className="choice-help">This copy retains zero targets.</span>}
          </div>;
        }
        const groups = copyTargetGroups(copy);
        return (
          <div key={index} className="target-group">
            <strong>Copy {index + 1}</strong>
            {groups.length === 0 && <span className="choice-warning">This copy has no changeable targets.</span>}
            {groups.map((group) => {
              const id = text(group.id || "target");
              const selected = selectedFor(submitted[index], group, groups.length);
              return (
                <div key={id} className="target-group">
                  <span>{text(group.label || "Targets")} · {targetSelectionPrompt(group)}</span>
                  <div className="choice-options">
                    {list(group.legal_refs).map((rawRef) => {
                      const ref = text(rawRef);
                      return (
                        <label key={ref} className="choice-option">
                          <input
                            type="checkbox"
                            data-testid={`choice-copy-${index}-${testValue(id)}-${testValue(ref)}`}
                            checked={selected.includes(ref)}
                            disabled={!selected.includes(ref) && Number(group.max ?? 1) !== 1
                              && selected.length >= Number(group.max)}
                            onChange={(event) => toggle(index, group, ref, event.target.checked)}
                          />
                          <span>{labelFor(ref)}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        );
      }}</ChoiceRows>
    </fieldset>
  );
}
