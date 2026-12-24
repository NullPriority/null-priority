import { useLayoutEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { list, record, type ChoiceField } from "./choices";
import type { JsonValue } from "./generated/protocol";
import { visibleObjectLabel } from "./tablePresentation";
import { tableSeat } from "./SeatLabel";

export function text(value: JsonValue | undefined): string {
  return value === undefined || value === null ? "" : String(value);
}

export function testValue(value: JsonValue | undefined): string {
  return text(value).replace(/[^A-Za-z0-9_-]/g, "-");
}

export function optionLabel(label: JsonValue | undefined, value: JsonValue | undefined, labelFor: (value: string) => string): string {
  const ref = text(value);
  const supplied = text(label);
  if (supplied && supplied !== ref) return visibleObjectLabel(supplied, labelFor);
  if (/^(?:[ABCDST]|DT)\d+$/i.test(ref)) return visibleObjectLabel(ref.toUpperCase(), labelFor);
  if (/^[a-f0-9-]{24,}$/i.test(ref)) return labelFor(ref) === ref ? "Unavailable choice" : labelFor(ref);
  const words = ref.replaceAll("_", " ").replaceAll("-", " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : "Choose an option";
}

export function FieldLabel({ field }: { field: ChoiceField }) {
  return <span>{fieldTitle(field)}{field.required ? " *" : ""}</span>;
}

export function fieldTitle(field: ChoiceField): string {
  return optionLabel(field.label, field.name, () => "Choice");
}

export function RefOptions({
  field,
  value,
  onValue,
  labelFor,
  landOwnership,
  cards,
  onInspect,
  onEndInspection,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (value: string) => string;
  landOwnership?: Record<string, JsonValue>;
  cards?: Map<string, JsonValue>;
  onInspect?: (card: JsonValue, anchor: HTMLElement) => void;
  onEndInspection?: () => void;
}) {
  const name = text(field.name);
  const selected = list(value).map(String);
  const options = list(field.options).map(record);
  const everyOptionRequired = Boolean(field.ordered) && Number(field.minimum) === options.length
    && Number(field.maximum) === options.length && selected.length === options.length;
  const drag = useOrderDrag(selected, onValue);
  function toggle(ref: string, checked: boolean) {
    const next = checked
      ? [...selected, ref]
      : selected.filter((item) => item !== ref);
    const maximum = Number(field.maximum ?? options.length);
    if (next.length <= maximum) onValue(next);
    else if (checked && maximum === 1) onValue([ref]);
  }
  const [page, setPage] = useState(0);
  const [editing, setEditing] = useState<string>();
  const [position, setPosition] = useState("");
  const orderedList = useRef<HTMLOListElement>(null);
  const moved = useRef<number | null>(null);
  const current = Math.max(0, Math.min(page, Math.ceil(selected.length / choicePageSize) - 1));
  const start = current * choicePageSize;
  const large = selected.length > choicePageSize;
  const labels = new Map(options.map(option => [text(option.value), option.label]));
  const title = (ref: string) => labels.get(ref) && labels.get(ref) !== ref
    ? optionLabel(labels.get(ref), ref, labelFor) : labelFor(ref);
  useLayoutEffect(() => {
    if (moved.current === null) return;
    orderedList.current?.querySelector<HTMLElement>(`[data-position="${moved.current}"]`)?.focus();
    moved.current = null;
  });
  function move(index: number, offset: number) {
    const target = index + offset;
    if (!Number.isInteger(target) || target < 0 || target >= selected.length) return;
    const next = [...selected];
    next.splice(target, 0, ...next.splice(index, 1));
    if (large) {
      setPage(Math.floor(target / choicePageSize));
      if (editing || Math.floor(target / choicePageSize) !== current) moved.current = target;
    }
    setEditing(undefined);
    onValue(next);
  }
  const byOwner = new Map<string, typeof options>();
  if (landOwnership) {
    for (const option of options) {
      const owner = tableSeat(record(landOwnership[text(option.value)]).owner) ?? "";
      const group = byOwner.get(owner);
      if (group) group.push(option);
      else byOwner.set(owner, [option]);
    }
  }
  function renderOption(option: typeof options[number]) {
    const ref = text(option.value);
    const { owner, controller } = record(landOwnership?.[ref]);
    const differentController = controller !== owner ? tableSeat(controller) : undefined;
    const card = cards?.get(ref);
    const inspect = (anchor: HTMLElement) => { if (card !== undefined) onInspect?.(card, anchor); };
    return (
      <label key={ref} className="choice-option" onMouseEnter={(event) => inspect(event.currentTarget)}
        onMouseLeave={onEndInspection} onFocus={(event) => inspect(event.currentTarget)} onBlur={onEndInspection}>
        <input
          type="checkbox"
          data-testid={`choice-${name}-${testValue(option.value)}`}
          checked={selected.includes(ref)}
          disabled={option.available === false && !selected.includes(ref)}
          onChange={(event) => toggle(ref, event.target.checked)}
        />
        <span>{name === "replacement_objects" ? title(ref) : optionLabel(option.label, option.value, labelFor)}
          {differentController && <small> · Controlled by Seat {differentController}</small>}
        </span>
      </label>
    );
  }
  return (
    <fieldset className="choice-field choice-refs">
      <legend>{landOwnership ? "Lands to untap" : <FieldLabel field={field} />}</legend>
      {!everyOptionRequired && (byOwner.size > 0 ? <div className="seat-target-options">
        {[...byOwner].sort(([a], [b]) => a && b ? a.localeCompare(b) : Number(!a) - Number(!b)).map(([owner, lands]) => (
          <div key={owner} className="seat-target-group" role="group" data-seat={owner || undefined}
            aria-label={owner ? `Lands owned by Seat ${owner}` : "Lands with unknown owner"}>
            <span className="seat-label" data-seat={owner || undefined}>{owner ? `Owned by Seat ${owner}` : "Unknown owner"}</span>
            {lands.map(renderOption)}
          </div>
        ))}
      </div> : <div className="choice-options"><ChoiceRows rows={options}>{renderOption}</ChoiceRows></div>)}
      {Boolean(field.ordered) && selected.length > 0 && (
        <>
        {large && <RowPages count={selected.length} current={current}
          setPage={next => { setPage(next); setEditing(undefined); }} />}
        <ol ref={orderedList} start={start + 1} className="choice-order np-sort" aria-live="polite">
          {selected.slice(start, start + choicePageSize).map((ref, offset) => {
            const index = start + offset;
            const destination = Number(position) - 1;
            return (
            <li key={ref} {...drag(index)}>
              <i className="np-grip" aria-hidden="true" />
              {large ? <button type="button" data-position={index}
                aria-label={`Move item ${index + 1} to position`} aria-expanded={editing === ref}
                onClick={() => { setEditing(editing === ref ? undefined : ref); setPosition(String(index + 1)); }}>
                {index + 1}
              </button> : <b aria-hidden="true">{index + 1}</b>}
              <span onMouseEnter={(event) => {
                const card = cards?.get(ref);
                if (card !== undefined) onInspect?.(card, event.currentTarget);
              }} onMouseLeave={onEndInspection}>{title(ref)}</span>
              <button
                type="button"
                aria-label={`Move ${title(ref)}, item ${index + 1} of ${selected.length}, earlier in ${fieldTitle(field)}`}
                onClick={() => move(index, -1)}
                disabled={index === 0}
              >↑</button>
              <button
                type="button"
                aria-label={`Move ${title(ref)}, item ${index + 1} of ${selected.length}, later in ${fieldTitle(field)}`}
                onClick={() => move(index, 1)}
                disabled={index === selected.length - 1}
              >↓</button>
              {editing === ref && large && <div className="order-jump">
                <label>Position <input type="number" min={1} max={selected.length}
                  autoFocus value={position} onFocus={event => event.target.select()}
                  onChange={event => setPosition(event.target.value)}
                  onKeyDown={event => {
                    if (event.key === "Enter" || event.key === "Escape") {
                      event.preventDefault();
                      event.stopPropagation();
                      move(index, event.key === "Escape" ? 0 : destination - index);
                    }
                  }} /></label>
                <button type="button" disabled={!Number.isInteger(destination) || destination < 0 || destination >= selected.length}
                  onClick={() => move(index, destination - index)}>Move</button>
              </div>}
            </li>
            );
          })}
        </ol>
        </>
      )}
    </fieldset>
  );
}

export const orderedCardDragType = "application/x-quorune-ordered-card";

export function useOrderDrag(order: string[], commit: (next: string[]) => void) {
  const source = useRef<string | null>(null);
  const [target, setTarget] = useState<number>();
  function reset() {
    source.current = null;
    setTarget(undefined);
  }
  return (index: number) => ({
    draggable: order.length > 1,
    "data-drop": target === index || undefined,
    onDragStart(event: DragEvent<HTMLElement>) {
      source.current = order[index];
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData(orderedCardDragType, "card");
    },
    onDragEnd: reset,
    onDragOver(event: DragEvent<HTMLElement>) {
      if (source.current === null) return;
      event.preventDefault();
      setTarget(index);
    },
    onDrop(event: DragEvent<HTMLElement>) {
      if (source.current === null) return;
      event.preventDefault();
      const from = order.indexOf(source.current);
      reset();
      if (from < 0 || from === index) return;
      const next = [...order];
      next.splice(index, 0, ...next.splice(from, 1));
      commit(next);
    },
  });
}

export const choicePageSize = 8;
function RowPages({ count, current, setPage }: {
  count: number; current: number; setPage: (page: number) => void;
}) {
  const size = choicePageSize;
  const pages = Math.ceil(count / size);
  return (
    <div className="choice-row-pages" role="group" aria-label="Review rows">
      <button type="button" aria-label="Previous rows" aria-disabled={!current}
        onClick={() => setPage(Math.max(0, current - 1))}>‹</button>
      <select aria-label="Visible rows" value={current} onChange={event => setPage(Number(event.target.value))}>
        {Array.from({ length: pages }, (_, index) =>
          <option key={index} value={index}>
            {index * size + 1}–{Math.min(count, (index + 1) * size)} of {count}
          </option>)}
      </select>
      <button type="button" aria-label="Next rows" aria-disabled={current + 1 === pages}
        onClick={() => setPage(Math.min(pages - 1, current + 1))}>›</button>
    </div>
  );
}

export function ChoiceRows<T>({ rows, children }: { rows: T[]; children: (row: T, index: number) => ReactNode }) {
  const [page, setPage] = useState(0);
  const size = choicePageSize;
  if (rows.length <= size) return <>{rows.map(children)}</>;
  const pages = Math.ceil(rows.length / size);
  const current = Math.min(page, pages - 1);
  const start = current * size;
  return <>
    <RowPages count={rows.length} current={current} setPage={setPage} />
    <div className="choice-row-grid">
      {rows.slice(start, start + size).map((row, index) => children(row, start + index))}
    </div>
  </>;
}
