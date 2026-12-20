import { useId, useLayoutEffect, useRef, useState } from "react";
import type { JsonValue } from "./generated/protocol";
import "./scalar-options.css";

type Option = { value: JsonValue; label: string; disabled: boolean };
type Props = {
  name: string;
  label: string;
  required: boolean;
  value: JsonValue | undefined;
  options: Option[];
  onChange: (value: JsonValue) => void;
};

const pageSize = 8;

export function ScalarOptions({ name, label, required, value, options, onChange }: Props) {
  if (!required) options = [{ value: null, label: "None", disabled: false }, ...options];
  const selected = options.findIndex(option => option.value === (value ?? null));
  if (options.length >= 16 || options.some(option => option.label.length > 64)) {
    return <OptionSearch options={options} selected={selected} label={label} name={name} onChange={onChange} />;
  }
  // Native option values are strings. Keep established selectors for ordinary
  // lists, falling back to positions for mixed identifiers such as 2 and "2".
  const keys = options.map(option => String(option.value ?? ""));
  const unique = new Set(keys).size === keys.length;
  const key = (index: number) => unique ? keys[index] : String(index);
  return <label className="choice-field">
    <span>{label}</span>
    <select data-testid={"choice-" + name} value={selected < 0 ? "" : key(selected)}
      onChange={event => {
        const index = event.currentTarget.selectedIndex;
        const option = options[index - (selected < 0 ? 1 : 0)];
        if (option && !option.disabled) onChange(option.value);
      }}>
      {selected < 0 && <option disabled value="">Choose an option</option>}
      {options.map((option, index) => <option key={index} value={key(index)} disabled={option.disabled}>
        {option.label}
      </option>)}
    </select>
  </label>;
}

function OptionSearch({ options, name, label, selected, onChange }: Pick<Props, "name" | "label" | "options" | "onChange">
  & { selected: number }) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(Math.max(selected, 0));
  const term = query.trim().toLowerCase();
  const matches = term ? options.filter(option => option.label.toLowerCase().includes(term)) : options;
  const active = Math.min(cursor, matches.length - 1);
  const start = Math.max(0, Math.floor(active / pageSize) * pageSize);
  const end = Math.min(start + pageSize, matches.length);
  const current = options[selected];

  function close() {
    setOpen(false);
    setQuery("");
  }

  function move(index: number) {
    setCursor(Math.max(0, Math.min(index, matches.length - 1)));
    setOpen(true);
  }

  function pick(option?: Option) {
    if (!option || option.disabled) return;
    input.current?.focus({ preventScroll: true });
    close();
    onChange(option.value);
  }

  useLayoutEffect(() => {
    if (open && active >= 0) {
      document.getElementById(id + "-" + active)?.scrollIntoView({ block: "nearest" });
    }
  }, [id, open, active, query]);

  return <div className="choice-field scalar-options" onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) close();
  }}>
    <label htmlFor={id + "-input"}>{label}</label>
    <input id={id + "-input"} ref={input} type="text" role="combobox" autoComplete="off"
      data-testid={"choice-" + name} value={query} placeholder="Filter options…"
      aria-autocomplete="list" aria-expanded={open} aria-controls={open ? id : undefined}
      aria-describedby={id + "-selected"} aria-activedescendant={open && active >= 0 ? id + "-" + active : undefined}
      onFocus={() => { if (!open) move(selected); }} onClick={() => setOpen(true)}
      onChange={event => { setQuery(event.target.value); setCursor(0); setOpen(true); }}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return;
        switch (event.key) {
          case "ArrowDown": move(open ? active + 1 : selected); break;
          case "ArrowUp": move(open ? active - 1 : selected); break;
          case "PageDown": move(active + pageSize); break;
          case "PageUp": move(active - pageSize); break;
          case "Escape": if (!open) return; close(); break;
          case "Enter": if (open) pick(matches[active]); else move(selected); break;
          default: return;
        }
        event.stopPropagation();
        event.preventDefault();
      }} />
    <small id={id + "-selected"}>Selected · {current?.label ?? "Choose an option"}</small>
    {open && <>
      <div className="scalar-pages">
        {matches.length > pageSize && <button type="button" aria-disabled={!start}
          onClick={() => { if (start) move(start - pageSize); }}>Previous</button>}
        <span role="status">{matches.length ? (start + 1) + "–" + end + " of " + matches.length : "No matching options"}</span>
        {matches.length > pageSize && <button type="button" aria-disabled={end >= matches.length}
          onClick={() => { if (end < matches.length) move(end); }}>Next</button>}
      </div>
      <div id={id} role="listbox" aria-label={label}>
        {matches.slice(start, end).map((option, i) => <div role="option" id={id + "-" + (start + i)}
          key={start + i} data-active={start + i === active || undefined}
          aria-selected={option === current} aria-disabled={option.disabled}
          aria-setsize={matches.length} aria-posinset={start + i + 1}
          onMouseDown={event => event.preventDefault()} onClick={() => pick(option)}>
          {option.label}
        </div>)}
      </div>
    </>}
  </div>;
}
