import { memo, useDeferredValue, useMemo, useState } from "react";
import { asList, asRecord, cardName, CardInspector, CardTile, printingLabel, useCardArtworkWarmup } from "./CardSurface";
import { CardPages } from "./CardPages";
import { useArtworkPreload } from "./cardArtworkPreload";
import { list, record, type ChoiceField } from "./choices";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { visibleObjectLabel } from "./tablePresentation";

const ChoiceCardTile = memo(CardTile);

export function projectedLabels(view: ProjectedView): Map<string, string> {
  const labels = new Map<string, string>();
  function walk(value: JsonValue | undefined) {
    if (Array.isArray(value)) {
      value.forEach(walk);
      return;
    }
    if (!value || typeof value !== "object") return;
    const { id, label, n, name } = value;
    const display = label ?? (n === "?" ? "Face-down card" : n) ?? name;
    if (typeof id === "string" && typeof display === "string") labels.set(id, display);
    Object.values(value).forEach(walk);
  }
  walk(view.state);
  walk(view.decision?.ctx);
  for (const seat of ["A", "B", "C", "D"]) labels.set(seat, `Seat ${seat}`);
  return labels;
}

export function projectedChoiceCards(view: ProjectedView): Map<string, JsonValue> {
  const cards = new Map<string, JsonValue>();
  const rows = Object.values(asRecord(view.state.players)).flatMap((player) =>
    ["bf", "hand", "gy", "ex", "cmd", "known_top", "known_hand"].flatMap((zone) =>
      asList(asRecord(player)[zone])),
  );
  for (const card of [...rows, ...asList(view.decision?.ctx.preview_cards)]) {
    const ref = asRecord(card).id;
    if (typeof ref === "string") cards.set(ref, card);
  }
  return cards;
}

const cardColors = [
  ["W", "White"], ["U", "Blue"], ["B", "Black"], ["R", "Red"], ["G", "Green"],
  ["colorless", "Colorless"], ["multicolor", "Multicolor"],
] as const;
const searchTypes = ["Artifact", "Battle", "Creature", "Enchantment", "Instant", "Kindred", "Land", "Planeswalker", "Sorcery"];

type SearchRow = { name: string; colors: readonly JsonValue[] | undefined; types: string[]; mana: number | undefined };

function searchCardMetadata(card: JsonValue | undefined, name: string, definitions: ProjectedView["definitions"]): SearchRow {
  const object = asRecord(card);
  const definition = typeof object.cid === "string" ? definitions[object.cid] : undefined;
  const type = object.t ?? definition?.t;
  const colors = object.colors ?? definition?.colors;
  const mana = object.mv ?? definition?.mv;
  return {
    name, colors: Array.isArray(colors) ? colors : undefined,
    types: typeof type === "string" ? type.split("//").flatMap((face) => face.split(/[—–]/, 1)[0].trim().split(/\s+/)) : [],
    mana: typeof mana === "number" ? mana : undefined,
  };
}

function matchesColor(colors: SearchRow["colors"], selected: string) {
  if (!selected) return true;
  if (!colors) return false;
  if (selected === "colorless") return colors.length === 0;
  if (selected === "multicolor") return colors.length > 1;
  return colors.includes(selected);
}

export function CardChoiceGrid({
  field,
  value,
  onValue,
  labelFor,
  view,
  cards,
  onInspect,
  onEndInspection,
}: {
  field: ChoiceField;
  value: JsonValue | undefined;
  onValue: (value: JsonValue) => void;
  labelFor: (ref: string) => string;
  view: ProjectedView;
  cards: Map<string, JsonValue>;
  onInspect?: (card: JsonValue) => void;
  onEndInspection?: () => void;
}) {
  const options = useMemo(() => list(field.options).map(record), [field.options]);
  const singleChoice = field.control === "ref" || field.control === "select";
  const selected = singleChoice && typeof value === "string" && value ? [value] : list(value).map(String);
  const max = singleChoice ? 1 : Number(field.maximum ?? options.length);
  const min = singleChoice ? Number(Boolean(field.required)) : Number(field.minimum ?? 0);
  const [previewed, setPreviewed] = useState("");
  const [query, setQuery] = useState("");
  const [color, setColor] = useState("");
  const [type, setType] = useState("");
  const [manaValue, setManaValue] = useState("");
  const [sort, setSort] = useState("available");
  const filter = useDeferredValue(query.trim().toLowerCase());
  const countLabel = min === max ? `${selected.length} / ${max} selected` : `${selected.length} selected · choose ${min}–${max}`;
  const search = field.name === "search_cards" || field.name === "search_card";
  const source = search ? "library" : field.name === "cards" ? "hand" : "battlefield";
  const decision = view.decision;
  const mayInspectSearch = search && (decision?.kind === "search.fetch" || decision?.kind === "semantic.search")
    && Boolean(decision.actor) && view.principal === "pilot:" + decision.actor;
  const inspect = (ref: string, card: JsonValue | undefined, available: boolean, tile: HTMLElement) => {
    setPreviewed(ref);
    if (mayInspectSearch && available && card !== undefined && !tile.closest(":modal")) onInspect?.(card);
  };
  const endInspection = (tile: HTMLElement) => {
    if (mayInspectSearch && !tile.closest(":modal")) onEndInspection?.();
  };
  const { rows, counts } = useMemo(() => {
    const counts = new Map<string, number>();
    const rows = options.map((option) => {
      const ref = String(option.value);
      const card = cards.get(ref);
      const name = card ? cardName(card) : option.label && option.label !== ref ? String(option.label) : ref;
      const copy = (counts.get(name) ?? 0) + 1;
      counts.set(name, copy);
      return { option, card, ref, copy, metadata: searchCardMetadata(card, name, view.definitions) };
    });
    return { rows, counts };
  }, [options, cards, view.definitions]);
  const results = useMemo(() => {
    if (!search) return rows;
    const result = rows.filter(({ metadata }) =>
      metadata.name.toLowerCase().includes(filter)
      && matchesColor(metadata.colors, color)
      && (!type || metadata.types.includes(type))
      && (!manaValue || (metadata.mana !== undefined
        && (manaValue === "7+" ? metadata.mana >= 7 : metadata.mana === Number(manaValue)))));
    if (sort !== "available") {
      result.sort(({ metadata: a }, { metadata: b }) => {
        const names = a.name.localeCompare(b.name);
        if (sort === "name") return names;
        if (sort === "reverse-name") return -names;
        if (a.mana === undefined || b.mana === undefined) {
          return Number(a.mana === undefined) - Number(b.mana === undefined) || names;
        }
        return (sort === "mana-low" ? a.mana - b.mana : b.mana - a.mana) || names;
      });
    }
    return result;
  }, [rows, search, filter, color, type, manaValue, sort]);
  const filtering = Boolean(filter || color || type || manaValue);
  const warmArtwork = useCardArtworkWarmup(view);
  const previewOriginal = (card?: JsonValue) => warmArtwork(card, search ? "normal" : "small");
  useArtworkPreload(results.slice(0, 6).map(({ card }) => previewOriginal(card)), "nearby");
  const displayedPreview = results.find((row) => row.ref === previewed)?.card
    ?? cards.get(selected[0]) ?? results[0]?.card;

  return (
    <fieldset className={`choice-field card-choice${search ? " card-choice-search" : ""}`}>
      <legend>{search ? "Available cards" : String(field.label)}</legend>
      <p className="card-choice-count" aria-live="polite">{countLabel}</p>
      {search && options.length > 0 && <div className="library-choice-filters">
        <label className="choice-filter">
          <span>Filter cards by name</span>
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }} />
        </label>
        <label>Color<select value={color} onChange={(event) => setColor(event.target.value)}>
          <option value="">Any color</option>
          {cardColors.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label>Card type<select value={type} onChange={(event) => setType(event.target.value)}>
          <option value="">Any type</option>
          {searchTypes.map((cardType) => <option key={cardType}>{cardType}</option>)}
        </select></label>
        <label>Mana value<select value={manaValue} onChange={(event) => setManaValue(event.target.value)}>
          <option value="">Any value</option>
          {["0", "1", "2", "3", "4", "5", "6", "7+"].map((value) => <option key={value}>{value}</option>)}
        </select></label>
        <label>Sort order<select value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="available">Default</option>
          <option value="name">Name A–Z</option><option value="reverse-name">Name Z–A</option>
          <option value="mana-low">Mana value, low first</option><option value="mana-high">Mana value, high first</option>
        </select></label>
        {filtering && <span className="library-choice-result-count" role="status">{results.length} of {options.length} cards</span>}
      </div>}
      <div className="card-choice-layout">
        {results.length > 0 ? <CardPages focusKey={JSON.stringify([filter, color, type, manaValue, sort])}
          items={results} label={search ? "Search results" : "Card choices"}
          className={`card-choice-pages from-${source}`} trackClassName="card-choice-options" layout="grid"
          artwork={({ card }) => previewOriginal(card)}
          render={({ option, ref, card, metadata, copy: number }) => {
            const active = selected.includes(ref);
            const name = visibleObjectLabel(metadata.name === ref ? labelFor(ref) : metadata.name, labelFor);
            const copies = counts.get(metadata.name) ?? 1;
            const copy = copies > 1 ? `Copy ${number} of ${copies}` : "";
            const printing = card ? printingLabel(card) : "";
            const cardState = asRecord(card);
            const designation = cardState.cmd ? "Commander" : cardState.tok ? "Token" : "";
            return (
              <button key={ref} type="button" className="card-choice-button"
                data-testid={`choice-${field.name}-${ref}`}
                aria-label={[name, copy, designation, printing].filter(Boolean).join(", ")}
                aria-pressed={active}
                disabled={!active && (option.available === false || max === 0 || (max !== 1 && selected.length >= max))}
                onMouseEnter={(event) => inspect(ref, card, option.available !== false, event.currentTarget)}
                onFocus={(event) => inspect(ref, card, option.available !== false, event.currentTarget)}
                onMouseLeave={(event) => endInspection(event.currentTarget)}
                onBlur={(event) => endInspection(event.currentTarget)}
                onClick={(event) => {
                  inspect(ref, card, option.available !== false, event.currentTarget);
                  if (singleChoice) onValue(active && min === 0 ? "" : ref);
                  else onValue(active ? selected.filter((entry) => entry !== ref) : max === 1 ? [ref] : [...selected, ref]);
                }}>
                {designation && <small>{designation}</small>}
                {card
                  ? <ChoiceCardTile value={card} view={view} table={!search} showPrintedCost={!search} />
                  : <strong>{name}</strong>}
                {copy && <small>{copy}</small>}
                {printing && <small>{printing}</small>}
              </button>
            );
          }} /> : <p>{filtering ? "No eligible cards match this search." : "No eligible cards."}</p>}
        {displayedPreview && <section className="card-choice-preview" aria-label="Card preview">
          <CardInspector value={displayedPreview} view={view} imageSize="normal" />
        </section>}
      </div>
    </fieldset>
  );
}
