import { useContext } from "react";
import { ChoiceDockContext } from "../AdaptiveDecisionSurface.tsx";
import { projectedChoiceCards } from "../CardChoiceGrid.tsx";
import { ChoiceRows, FieldLabel, testValue, text } from "../ChoiceRows.tsx";
import { ManaText } from "../ManaText.tsx";
import { QuantityField } from "../QuantityField.tsx";
import { projectedCardSeat, SeatLabel, tableSeat } from "../SeatLabel.tsx";
import {
  list,
  record,
  selectedTargetAllocation,
  targetGroupModes,
  targetGroups,
  targetSelectionPrompt,
  updateModalTargetSelection,
  visibleTargetMaximum,
  type ChoiceField,
  type ChoiceValues,
} from "../choices.ts";
import type { JsonValue } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { modeEffects, modeLabel } from "../tablePresentation.ts";
import type { ChoiceInspectHandler } from "./OrderedPartition.tsx";

export function TargetControl({
  field,
  values,
  onChange,
  labelFor,
  modeText,
  tableTargetGroups,
  fixedModes,
  view,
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
  onInspect?: ChoiceInspectHandler;
  onEndInspection?: () => void;
}) {
  const cards = view && projectedChoiceCards(view);
  const schema = record(field.schema);
  const name = text(field.name || "targets");
  const modes = list(values.modes).map(String);
  const targets = record(values[name]);
  const legalModes = list(schema.legal_modes).map(String);
  const modeLabels = { ...modeEffects(modeText), ...record(schema.mode_labels) };
  const committedModes = new Map<string, number>();
  if (fixedModes) for (const mode of legalModes) {
    const printed = mode.replace(/^(mode_\d+)_repeat_\d+$/, "$1");
    const key = modeLabels[mode] && modeLabels[mode] !== modeLabels[printed] ? mode : printed;
    committedModes.set(key, (committedModes.get(key) ?? 0) + 1);
  }
  const targetModes = targetGroupModes(field);
  const minimumModes = Number(schema.min_modes ?? schema.mode_count ?? 1);
  const maximumModes = Number(schema.max_modes ?? schema.mode_count ?? 1);
  const allowedCounts = list(schema.legal_mode_counts);
  const unavailablePair = (mode: string) => schema.legal_mode_pairs !== undefined && modes.length === 1 &&
    !list(schema.legal_mode_pairs).some(pair => list(pair).includes(modes[0]) && list(pair).includes(mode));
  const allocation = selectedTargetAllocation(field, values);
  const reservedTotal = allocation?.refs.reduce((sum, ref) =>
    sum + Math.max(1, Number(allocation.shares[ref] ?? 0)), 0) ?? 0;
  const { meridian } = useContext(ChoiceDockContext);
  function toggleMode(mode: string, checked: boolean) {
    const next = updateModalTargetSelection(
      schema,
      modes,
      targets,
      mode,
      checked,
    );
    onChange({ ...values, modes: next.modes, [name]: next.targets });
  }
  function toggleTarget(group: ChoiceField, ref: string, checked: boolean) {
    const id = text(group.id || "target");
    const selected = list(targets[id]).map(String);
    const maximum = visibleTargetMaximum(group);
    if (checked && maximum === 0) return;
    let next = checked ? [...selected, ref] : selected.filter((item) => item !== ref);
    if (checked && next.length > maximum) {
      if (maximum !== 1) return;
      next = [ref];
    }
    const updated = { ...values, [name]: { ...targets, [id]: next } };
    if (allocation) delete updated[allocation.name];
    onChange(updated);
  }
  return (
    <fieldset className="choice-field target-control" data-mode-options={legalModes.length > 0 || undefined}>
      <legend>{legalModes.length > 0 ? "Modes" : <FieldLabel field={field} />}</legend>
      {fixedModes && legalModes.length > 0 ? (
        <div className="quoted-modes" role="group" aria-label="Modes included in this cost">
          {Array.from(committedModes, ([mode, count]) => <div key={mode}>
            {count > 1 && <strong>{count}× </strong>}
            <ManaText text={text(modeLabels[mode]) || modeLabel(mode, legalModes.indexOf(mode))} />
          </div>)}
        </div>
      ) : legalModes.length > 0 && (
        <>
          <p className="choice-help" aria-live="polite">
            {modes.length} selected · Choose {allowedCounts.length ? allowedCounts.join(" or ") :
              minimumModes === maximumModes ? minimumModes : `${minimumModes}–${maximumModes}`}
          </p>
          <div className="choice-options">
            {legalModes.map((mode, index) => (
              <label key={mode} className="choice-option">
                <input
                  type="checkbox"
                  data-testid={`choice-mode-${testValue(mode)}`}
                  checked={modes.includes(mode)}
                  disabled={!modes.includes(mode) && (unavailablePair(mode) ||
                    (maximumModes !== 1 && modes.length >= maximumModes))}
                  onChange={(event) => toggleMode(mode, event.target.checked)}
                />
                <span><ManaText text={text(modeLabels[mode]) || modeLabel(mode, index)} /></span>
              </label>
            ))}
          </div>
        </>
      )}
      {targetGroups(field, values).map((group) => {
        const id = text(group.id || "target");
        if (tableTargetGroups?.has(id)) return null;
        const selected = list(targets[id]).map(String);
        const maximum = visibleTargetMaximum(group);
        const full = maximum === 0 || (maximum > 1 && selected.length >= maximum
          && (group.maximum_from === "x" || group.min === 0));
        const mode = targetModes.get(id);
        const targetLabel = text(group.label || "Targets");
        const label = mode ? `${text(modeLabels[mode]) || modeLabel(mode, legalModes.indexOf(mode))} · ${targetLabel}` : targetLabel;
        const bySeat = new Map<string, string[]>();
        for (const ref of list(group.legal_refs).map(text)) {
          const seat = tableSeat(ref) ?? (view ? projectedCardSeat(view, cards?.get(ref) ?? null) : undefined) ?? "";
          bySeat.set(seat, [...(bySeat.get(seat) ?? []), ref]);
        }
        return (
          <div key={id} className="target-group" role="group" aria-label={label}>
            <strong><ManaText text={label} /> · {targetSelectionPrompt(group)}</strong>
            {group.maximum_from === "x" && group.max === 0 && selected.length === 0
              && <p className="choice-help">Set X above 0 to select targets.</p>}
            <div className="seat-target-options">
              {[...bySeat].sort(([a], [b]) => a.localeCompare(b)).map(([seat, refs]) =>
                <div key={seat} className="seat-target-group" role={seat ? "group" : undefined} data-seat={seat || undefined}
                  data-player-only={refs.length === 1 && refs[0] === seat ? "" : undefined}
                  aria-label={seat ? `Seat ${seat} targets` : undefined}>
                  <SeatLabel seat={seat} />
                  {refs.map((ref) => {
                    const card = cards?.get(ref);
                    const inspect = card !== undefined && onInspect
                      ? (event: { currentTarget: HTMLLabelElement }) => onInspect(card, event.currentTarget) : undefined;
                    return <label key={ref} className="choice-option" onMouseEnter={inspect} onFocus={inspect}
                      onMouseLeave={inspect ? onEndInspection : undefined} onBlur={inspect ? onEndInspection : undefined}>
                      <input
                        type="checkbox"
                        data-testid={`choice-target-${testValue(ref)}`}
                        checked={selected.includes(ref)}
                        disabled={!selected.includes(ref) && (full || (schema.globally_distinct === true &&
                          Object.entries(targets).some(([other, refs]) => other !== id && list(refs).includes(ref))))}
                        onChange={(event) => toggleTarget(group, ref, event.target.checked)}
                      />
                      <span>{labelFor(ref)}</span>
                    </label>;
                  })}
                </div>)}
            </div>
          </div>
        );
      })}
      {allocation && allocation.refs.length > 0 && (
        <fieldset className="choice-field target-allocation">
          <legend>Divide {allocation.upTo ? "up to " : ""}{allocation.total} {allocation.counters ? "+1/+1 counters" : "damage"}</legend>
          {meridian && <p className="choice-help" role="status">
            {allocation.total - allocation.refs.reduce((sum, ref) => sum + Number(allocation.shares[ref] ?? 0), 0)} {allocation.upTo ? "available" : "remaining"}
          </p>}
          <ChoiceRows rows={allocation.refs}>{ref => {
            const reserved = reservedTotal - Math.max(1, Number(allocation.shares[ref] ?? 0));
            return <QuantityField key={ref} className="choice-option" meridian={meridian}
                label={<span>{labelFor(ref)}</span>} accessibleName={labelFor(ref)}
                min={1} max={allocation.total} stepLimit={allocation.total - reserved} value={text(allocation.shares[ref])}
                onValue={raw => onChange({
                  ...values,
                  [allocation.name]: {
                    ...allocation.shares,
                    [ref]: raw === "" ? "" : Number(raw),
                  },
                })} />;
          }}</ChoiceRows>
        </fieldset>
      )}
    </fieldset>
  );
}
