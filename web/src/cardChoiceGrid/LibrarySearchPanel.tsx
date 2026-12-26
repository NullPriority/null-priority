import type { RefObject } from "react";
import { printingLabel } from "../CardSurface";
import type { ChoiceField } from "../choices";
import type { JsonValue } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { visibleObjectLabel } from "../tablePresentation";
import { LibraryResults } from "../tabletop/LibraryResults";
import { moveCardChoiceFocus } from "./focus.ts";
import { type SearchRow, cardColors, searchTypes } from "./metadata.ts";

export type ChoiceRow = {
  option: Record<string, JsonValue>;
  card: JsonValue | undefined;
  ref: string;
  copy: number;
  metadata: SearchRow;
};

export function LibrarySearchPanel({
  field,
  view,
  libraryRoot,
  narrowFilters,
  optionsLength,
  query,
  setQuery,
  filter,
  color,
  setColor,
  type,
  setType,
  manaValue,
  setManaValue,
  sort,
  setSort,
  setOwnerFilter,
  filtering,
  filtersOpen,
  setFiltersOpen,
  panelMode,
  setPanelMode,
  wideResults,
  setWideResults,
  peek,
  setPeek,
  jump,
  setJump,
  setPreviewed,
  rows,
  results,
  copies,
  selected,
  singleChoice,
  min,
  max,
  countLabel,
  labelFor,
  onValue,
  inspect,
  endInspection,
  displayedPreview,
  canReview,
  reviewCards,
}: {
  field: ChoiceField;
  view: ProjectedView;
  libraryRoot: RefObject<HTMLDivElement | null>;
  narrowFilters: string;
  optionsLength: number;
  query: string;
  setQuery: (value: string) => void;
  filter: string;
  color: string;
  setColor: (value: string) => void;
  type: string;
  setType: (value: string) => void;
  manaValue: string;
  setManaValue: (value: string) => void;
  sort: string;
  setSort: (value: string) => void;
  setOwnerFilter: (value: string) => void;
  filtering: boolean;
  filtersOpen: boolean;
  setFiltersOpen: (value: boolean) => void;
  panelMode: "list" | "cards";
  setPanelMode: (value: "list" | "cards") => void;
  wideResults: boolean;
  setWideResults: (value: boolean) => void;
  peek: boolean;
  setPeek: (value: boolean) => void;
  jump: { ref: string; nonce: number } | null;
  setJump: (updater: (previous: { ref: string; nonce: number } | null) => { ref: string; nonce: number } | null) => void;
  setPreviewed: (ref: string) => void;
  rows: ChoiceRow[];
  results: ChoiceRow[];
  copies: Map<string, Map<string, number>>;
  selected: string[];
  singleChoice: boolean;
  min: number;
  max: number;
  countLabel: string;
  labelFor: (ref: string) => string;
  onValue: (value: JsonValue) => void;
  inspect: (ref: string, card: JsonValue | undefined, available: boolean, tile: HTMLElement) => void;
  endInspection: (tile: HTMLElement) => void;
  displayedPreview: JsonValue | undefined;
  canReview: boolean;
  reviewCards?: (opener: HTMLButtonElement) => void;
}) {
  const narrowTools = Boolean(color || type || manaValue || sort !== "available");
  const clearFilters = () => { setQuery(""); setColor(""); setType(""); setManaValue(""); setOwnerFilter(""); };
  const headingFor = (ref: string) => {
    const row = rows.find(entry => entry.ref === ref);
    if (!row || row.option.available === false) return "Unavailable card";
    const base = row.metadata.name === ref ? labelFor(ref) : row.metadata.name;
    return (copies.get(row.metadata.name)?.size ?? 1) > 1 ? base + " · Copy " + row.copy : base;
  };
  const jumpTo = (ref: string) => {
    if (!results.some(item => item.ref === ref)) clearFilters();
    setPeek(false);
    setPreviewed(ref);
    setJump(previous => ({ ref, nonce: (previous?.nonce ?? 0) + 1 }));
  };
  const inspection = peek && !!displayedPreview;
  const queryText = query.trim();
  const hasFilter = Boolean(queryText || filtering);
  function pick(ref: string) {
    const active = selected.includes(ref);
    if (singleChoice) onValue(active && min === 0 ? "" : ref);
    else onValue(active ? selected.filter(item => item !== ref) : max === 1 ? [ref] : [...selected, ref]);
  }
  return <div role="group" aria-label="Available cards" ref={libraryRoot}
    className="card-choice card-choice-search np-library" data-library-picker="" data-small-library={optionsLength <= 6 || undefined} data-meridian-card-choices="">
    <div className="np-library-tools">
      <div className="np-library-query">
        <input type="search" aria-label="Filter cards by name" placeholder="Find a card" value={query}
          onChange={event => { setPeek(false); setQuery(event.target.value); }}
          onKeyDown={event => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "Enter") event.preventDefault();
            if (event.key === "ArrowDown") {
              event.preventDefault();
              libraryRoot.current?.querySelector<HTMLButtonElement>('[data-result]:not(:disabled)')?.focus();
            }
          }} />
        {hasFilter && <button type="button" className="np-reset" onClick={clearFilters}>Reset</button>}
      </div>
      <button type="button" className="np-filter-toggle" aria-expanded={filtersOpen} aria-controls={narrowFilters}
        onClick={() => setFiltersOpen(!filtersOpen)}>Filters{narrowTools && !filtersOpen ? " •" : ""}</button>
      <div className="np-layout-switch" role="group" aria-label="Results layout">
        {(["list", "cards"] as const).map(mode => <button key={mode} type="button" aria-pressed={mode === panelMode && !inspection}
          onClick={() => { setPanelMode(mode); setPeek(false); setFiltersOpen(false); }}>{mode === "list" ? "List" : "Cards"}</button>)}
      </div>
    </div>
    <div className="np-library-filters" id={narrowFilters} data-open={filtersOpen || undefined}>
      <label>Color<select value={color} onChange={e => setColor(e.currentTarget.value)}>
        <option value="">Any color</option>
        {cardColors.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select></label>
      <label>Card type<select value={type} onChange={e => setType(e.currentTarget.value)}>
        <option value="">Any type</option>
        {searchTypes.map(name => <option key={name}>{name}</option>)}
      </select></label>
      <label>Mana value<select value={manaValue} onChange={e => setManaValue(e.currentTarget.value)}>
        <option value="">Any value</option>
        {["0", "1", "2", "3", "4", "5", "6", "7+"].map(n => <option key={n}>{n}</option>)}
      </select></label>
      <label>Sort order<select value={sort} onChange={e => setSort(e.currentTarget.value)}>
        <option value="available">Default order</option>
        <option value="name">Name A–Z</option><option value="reverse-name">Name Z–A</option>
        <option value="mana-low">Mana value, low first</option><option value="mana-high">Mana value, high first</option>
      </select></label>
    </div>
    <div className="np-result-status">
      <span role="status">{hasFilter ? results.length + " of " : ""}{optionsLength} cards</span>
      <button type="button" className="link-button np-preview-switch" disabled={!displayedPreview} aria-pressed={inspection}
        onClick={() => { setFiltersOpen(false); setPeek(!peek); }}>{inspection ? "Back to cards" : "Preview"}</button>
      <button type="button" className="link-button np-fit-toggle" aria-pressed={wideResults}
        onClick={() => setWideResults(!wideResults)}>{wideResults ? "Show preview" : "Hide preview"}</button>
      {canReview && <button type="button" data-library-review="" className="link-button" onClick={e => reviewCards?.(e.currentTarget)}>Review cards</button>}
    </div>
    <LibraryResults wide={wideResults} field={String(field.name)} choices={optionsLength} mode={panelMode} view={view} selected={selected} max={max}
      items={results.map(({ option, card, ref, metadata, copy: number }) => {
        const name = visibleObjectLabel(metadata.name === ref ? labelFor(ref) : metadata.name, labelFor);
        const count = copies.get(metadata.name)?.size ?? 1;
        const copy = count > 1 ? "Copy " + number + " of " + count : "";
        const printing = card ? printingLabel(card) : "";
        const description = [name, copy, printing, "Library"].filter(Boolean).join(", ");
        return { card, ref, label: name, copy, description, available: option.available !== false };
      })}
      onPick={pick} onInspect={inspect} onEnd={endInspection} preview={displayedPreview} showPreview={inspection}
      onNavigate={moveCardChoiceFocus} focusKey={JSON.stringify([filter, color, type, manaValue, sort, panelMode])} jump={jump}
      empty={<div className="np-no-cards"><strong>{hasFilter ? "No matching cards" : "No eligible cards"}</strong>
        {hasFilter && <button type="button" onClick={clearFilters}>Clear filters</button>}</div>}
      tools={<div className="np-selection" aria-label="Selected cards">
        <span className="np-selection-count" aria-live="polite">{max === 1 ? selected.length + " / 1 selected" : countLabel}</span>
        {selected.length > 0 && <div className="np-picked-list">
          {selected.map(ref => <button key={ref} type="button" className="np-picked"
            onClick={() => jumpTo(ref)} title={"Show " + headingFor(ref)}>{headingFor(ref)}</button>)}
        </div>}
        {selected.length > 0 && <button type="button" className="link-button np-clear-selection" onClick={() => { setPeek(false); onValue(singleChoice ? "" : []); }}>Clear selection</button>}
      </div>} />
  </div>;
}
