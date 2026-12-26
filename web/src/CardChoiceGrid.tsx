import { ChoiceDockContext } from "./AdaptiveDecisionSurface";
import { type CSSProperties, memo, useContext, useDeferredValue, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { asRecord, cardName, CardInspector, CardTile, printingLabel, useCardArtworkWarmup } from "./CardSurface";
import "./tabletop/libraryChoices.css";
import { CardPages } from "./CardPages";
import { useArtworkPreload } from "./cardArtworkPreload";
import { list, type ChoiceField } from "./choices";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { visibleObjectLabel } from "./tablePresentation";
import { moveCardChoiceFocus } from "./cardChoiceGrid/focus.ts";
import { LibrarySearchPanel } from "./cardChoiceGrid/LibrarySearchPanel";
import {
  type ReviewTab,
  cardChoiceLabels,
  cardColors,
  choiceLocations,
  matchesColor,
  projectedChoiceCards,
  projectedLabels,
  reviewTabs,
  searchCardMetadata,
  searchTypes,
} from "./cardChoiceGrid/metadata.ts";

export { projectedLabels, projectedChoiceCards };

const ChoiceCardTile = memo(CardTile);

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
  const { meridian, docked, reviewingCards, reviewCards } = useContext(ChoiceDockContext);
  const options = useMemo(() => list(field.options).map(asRecord), [field.options]);
  const singleChoice = field.control === "ref" || field.control === "select";
  const selected = singleChoice && typeof value === "string" && value ? [value] : list(value).map(String);
  const max = singleChoice ? 1 : Number(field.maximum ?? options.length);
  const min = singleChoice ? Number(Boolean(field.required)) : Number(field.minimum ?? 0);
  const search = field.name === "search_cards" || field.name === "search_card";
  const [layoutChoice, setPanelMode] = useState<"list" | "cards">();
  const [shortScreen, setShortScreen] = useState(false);
  useLayoutEffect(() => {
    if (!meridian || !search) return;
    const query = window.matchMedia("(min-width: 540px) and (max-height: 520px)");
    const check = () => setShortScreen(query.matches);
    check();
    query.addEventListener("change", check);
    return () => query.removeEventListener("change", check);
  }, [meridian, search]);
  const panelMode = layoutChoice ?? (options.length > 24 || shortScreen ? "list" : "cards");
  const [wideResults, setWideResults] = useState(options.length <= 6);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [peek, setPeek] = useState(false);
  const [jump, setJump] = useState<{ ref: string; nonce: number } | null>(null);
  const libraryRoot = useRef<HTMLDivElement>(null);
  const narrowFilters = useId();
  const [previewed, setPreviewed] = useState("");
  const [query, setQuery] = useState("");
  const [color, setColor] = useState("");
  const [type, setType] = useState("");
  const [manaValue, setManaValue] = useState("");
  const [sort, setSort] = useState("available");
  const [ownerFilter, setOwnerFilter] = useState("");
  const [reviewScale, setReviewScale] = useState(100);
  const reviewFocus = useRef<HTMLButtonElement | null>(null);
  const reviewLayout = useRef<HTMLDivElement>(null);
  const previewPanel = useRef<HTMLElement>(null);
  const tabs = useRef<HTMLDivElement>(null);
  const tabId = useId();
  const [narrow, setNarrow] = useState(false);
  const [reviewTab, setReviewTab] = useState<ReviewTab>("cards");
  const focusAfterWiden = useRef<ReviewTab | null>(null);
  const scrollByTab = useRef({ cards: 0, preview: 0 });
  const restoreScroll = useRef(false);
  const compact = reviewingCards && narrow;
  const showPreviewOnly = compact && reviewTab === "preview";
  const filter = useDeferredValue(query.trim().toLowerCase());
  const countLabel = min === max ? `${selected.length} / ${max} selected` : `${selected.length} selected · choose ${min}–${max}`;
  const source = search ? "library" : field.name === "cards" ? "hand" : "battlefield";
  const decision = view.decision;
  const choiceKey = JSON.stringify([decision?.id, field.name, meridian]);
  const copyHistory = useRef<{ key: string; copies: Map<string, Map<string, number>> } | undefined>(undefined);
  const locations = useMemo(() => meridian ? choiceLocations(view) : undefined, [meridian, view]);
  const mayInspectSearch = search && (decision?.kind === "search.fetch" || decision?.kind === "semantic.search")
    && Boolean(decision.actor) && view.principal === "pilot:" + decision.actor;
  const inspect = (ref: string, card: JsonValue | undefined, available: boolean, tile: HTMLElement) => {
    if (meridian && !available) return;
    setPreviewed(ref);
    if ((mayInspectSearch || locations?.get(ref)?.zone === "Battlefield")
        && available && card !== undefined && !tile.closest(":modal")) onInspect?.(card);
  };
  const endInspection = (tile: HTMLElement) => {
    if ((mayInspectSearch || meridian) && !tile.closest(":modal")) onEndInspection?.();
  };
  useLayoutEffect(() => {
    const previous = reviewFocus.current;
    if (!reviewingCards || !previous || previous.isConnected && !previous.disabled) return;
    const document = previous.ownerDocument;
    const dialog = document.querySelector("dialog:modal");
    const active = document.activeElement;
    if (!dialog || active !== previous && active !== document.body && active !== dialog) return;
    const replacement = showPreviewOnly ? tabs.current?.querySelector<HTMLButtonElement>('[aria-selected="true"]')
      : dialog.querySelector<HTMLButtonElement>('.card-choice-button[aria-pressed="true"]:not(:disabled)')
        ?? dialog.querySelector<HTMLButtonElement>(".card-choice-button:not(:disabled)")
        ?? dialog.querySelector<HTMLButtonElement>(".meridian-choice-header button");
    replacement?.focus({ preventScroll: true });
  });
  useLayoutEffect(() => {
    const layout = reviewLayout.current;
    const window = layout?.ownerDocument.defaultView;
    if (!reviewingCards || !layout || !window) {
      setNarrow(false);
      setReviewTab("cards");
      focusAfterWiden.current = null;
      scrollByTab.current = { cards: 0, preview: 0 };
      restoreScroll.current = false;
      return;
    }
    let wasNarrow: boolean | undefined;
    const measure = () => {
      const next = window.getComputedStyle(layout).getPropertyValue("--compact-card-review").trim() === "1";
      if (next === wasNarrow) return;
      const active = layout.ownerDocument.activeElement;
      if (next && wasNarrow === false) {
        if (previewPanel.current?.contains(active)) setReviewTab("preview");
        else if (layout.contains(active)) setReviewTab("cards");
      }
      if (!next && tabs.current?.contains(active)) {
        focusAfterWiden.current = active?.getAttribute("data-review-tab") === "preview" ? "preview" : "cards";
      }
      wasNarrow = next;
      setNarrow(next);
    };
    const observer = new window.ResizeObserver(measure);
    observer.observe(layout);
    measure();
    return () => observer.disconnect();
  }, [reviewingCards]);

  useLayoutEffect(() => {
    const tab = focusAfterWiden.current;
    if (!reviewingCards || compact || !tab) return;
    focusAfterWiden.current = null;
    const layout = reviewLayout.current;
    const card = layout?.querySelector<HTMLButtonElement>('.card-choice-button[aria-pressed="true"]:not(:disabled)')
      ?? layout?.querySelector<HTMLButtonElement>(".card-choice-button:not(:disabled)");
    (tab === "preview" ? previewPanel.current : card ?? previewPanel.current)?.focus({ preventScroll: true });
  }, [compact, reviewingCards]);

  function reviewScroller() {
    return reviewLayout.current?.closest<HTMLElement>(".contextual-fields, .adaptive-choice-body");
  }

  function switchReviewTab(next: ReviewTab) {
    if (next === reviewTab) return;
    const scroller = reviewScroller();
    if (scroller) scrollByTab.current[reviewTab] = scroller.scrollTop;
    restoreScroll.current = true;
    setReviewTab(next);
  }

  useLayoutEffect(() => {
    if (!compact || !restoreScroll.current) return;
    restoreScroll.current = false;
    const scroller = reviewScroller();
    if (scroller) scroller.scrollTop = scrollByTab.current[reviewTab];
  }, [compact, reviewTab]);

  const { rows, copies } = useMemo(() => {
    const prior = meridian && copyHistory.current?.key === choiceKey ? copyHistory.current.copies : undefined;
    const copies = new Map(prior ? [...prior].map(([name, refs]) => [name, new Map(refs)] as const) : []);
    const allowed = meridian && Array.isArray(field.legal_refs) ? new Set(field.legal_refs) : null;
    const rows = options.map((candidate) => {
      const ref = String(candidate.value);
      const available = candidate.available !== false && (!allowed || allowed.has(ref));
      const option = available ? candidate : { ...candidate, available: false };
      const card = !meridian || available ? cards.get(ref) : undefined;
      const name = meridian && !available ? "Unavailable card" : card ? cardName(card)
        : option.label && option.label !== ref ? String(option.label) : ref;
      const previous = copies.get(name) ?? new Map<string, number>();
      const copy = previous.get(ref) ?? previous.size + 1;
      previous.set(ref, copy);
      copies.set(name, previous);
      return { option, card, ref, copy, metadata: searchCardMetadata(card, name, view.definitions) };
    });
    return { rows, copies };
  }, [options, cards, view.definitions, choiceKey, meridian, field.legal_refs]);
  useLayoutEffect(() => { copyHistory.current = { key: choiceKey, copies }; }, [choiceKey, copies]);
  const owners = [...new Set(rows.flatMap(row => {
    const owner = row.card && locations?.get(row.ref)?.owner;
    return owner ? [owner] : [];
  }))].sort();
  const chosenOwner = owners.includes(ownerFilter) ? ownerFilter : "";
  const results = useMemo(() => {
    const eligible = chosenOwner ? rows.filter(row => locations?.get(row.ref)?.owner === chosenOwner) : rows;
    if (!search) return eligible;
    const result = eligible.filter(({ metadata }) =>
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
  }, [rows, search, filter, color, type, manaValue, sort, chosenOwner, locations]);
  const filtering = Boolean(filter || color || type || manaValue || chosenOwner);
  const warmArtwork = useCardArtworkWarmup(view);
  const previewOriginal = (card?: JsonValue) => warmArtwork(card, search ? "normal" : "small");
  useArtworkPreload(results.slice(0, 6).map(({ card }) => previewOriginal(card)), "nearby");
  const displayedPreview = results.find((row) => row.ref === previewed && row.card)?.card
    ?? (meridian ? rows.find(row => row.ref === selected[0])?.card : cards.get(selected[0]))
    ?? results.find(row => row.card)?.card;
  const canReview = Boolean(reviewCards && rows.some(row => row.card));
  const count = <p className="card-choice-count" aria-live="polite">{countLabel}</p>;
  if (docked && !reviewingCards && meridian && search && mayInspectSearch) {
    return <LibrarySearchPanel
      field={field}
      view={view}
      libraryRoot={libraryRoot}
      narrowFilters={narrowFilters}
      optionsLength={options.length}
      query={query}
      setQuery={setQuery}
      filter={filter}
      color={color}
      setColor={setColor}
      type={type}
      setType={setType}
      manaValue={manaValue}
      setManaValue={setManaValue}
      sort={sort}
      setSort={setSort}
      setOwnerFilter={setOwnerFilter}
      filtering={filtering}
      filtersOpen={filtersOpen}
      setFiltersOpen={setFiltersOpen}
      panelMode={panelMode}
      setPanelMode={setPanelMode}
      wideResults={wideResults}
      setWideResults={setWideResults}
      peek={peek}
      setPeek={setPeek}
      jump={jump}
      setJump={setJump}
      setPreviewed={setPreviewed}
      rows={rows}
      results={results}
      copies={copies}
      selected={selected}
      singleChoice={singleChoice}
      min={min}
      max={max}
      countLabel={countLabel}
      labelFor={labelFor}
      onValue={onValue}
      inspect={inspect}
      endInspection={endInspection}
      displayedPreview={displayedPreview}
      canReview={canReview}
      reviewCards={reviewCards}
    />;
  }
  const selectedLabels = reviewingCards ? selected.map(ref => {
    const row = rows.find(candidate => candidate.ref === ref);
    if (!row?.card) return "Unavailable card";
    return (copies.get(row.metadata.name)?.size ?? 1) > 1
      ? `${row.metadata.name} · Copy ${row.copy}` : row.metadata.name;
  }) : [];

  return (
    <fieldset className={`choice-field card-choice${search ? " card-choice-search" : ""}`}
      data-small-selection={options.length <= 4 || undefined} data-meridian-card-choices={meridian || undefined}>
      <legend>{search ? "Available cards" : String(field.label)}</legend>
      {meridian ? <div className="card-choice-view-tools">
        {count}
        {owners.length > 1 && <label className="card-choice-owner-filter" hidden={showPreviewOnly}>
          Owner
          <select value={chosenOwner} onChange={event => setOwnerFilter(event.currentTarget.value)}>
            <option value="">All owners</option>
            {owners.map(owner => <option key={owner} value={owner}>Seat {owner}</option>)}
          </select>
        </label>}
        <button type="button" className="link-button" hidden={!canReview}
          onClick={event => reviewCards?.(event.currentTarget)}>Review cards</button>
        {reviewingCards && <label className="card-choice-size">
          Card size
          <input type="range" min="60" max="100" step="5" value={reviewScale}
            onChange={event => setReviewScale(event.currentTarget.valueAsNumber)} />
        </label>}
        {compact && <div ref={tabs} className="card-choice-review-tabs" role="tablist" aria-label="Card review">
          {reviewTabs.map(tab => <button type="button" className="link-button" key={tab} role="tab"
            id={tabId + "-" + tab} data-review-tab={tab} aria-controls={tabId + "-" + tab + "-panel"}
            aria-selected={reviewTab === tab} tabIndex={reviewTab === tab ? 0 : -1}
            onClick={() => switchReviewTab(tab)}
            onKeyDown={event => {
              const next = event.key === "Home" ? "cards" : event.key === "End" ? "preview"
                : event.key === "ArrowLeft" || event.key === "ArrowRight" ? (tab === "cards" ? "preview" : "cards") : undefined;
              if (!next) return;
              event.preventDefault();
              switchReviewTab(next);
              tabs.current?.querySelector<HTMLButtonElement>('[data-review-tab="' + next + '"]')?.focus({ preventScroll: true });
            }}>{tab === "cards" ? "Cards" : "Preview"}</button>)}
        </div>}
        {selectedLabels.length > 0 && <small className="card-choice-selection" aria-label="Selected cards">
          Selected {selectedLabels.join(", ")}
        </small>}
      </div> : count}
      {search && options.length > 0 && <div className="library-choice-filters" hidden={showPreviewOnly}>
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
      <div ref={reviewLayout} className="card-choice-layout" style={reviewingCards ? {
        "--choice-review-scale": reviewScale / 100,
      } as CSSProperties : undefined}>
        <div role={compact ? "tabpanel" : undefined}
          id={compact ? tabId + "-cards-panel" : undefined}
          aria-labelledby={compact ? tabId + "-cards" : undefined} hidden={showPreviewOnly}>
          {results.length > 0 ? <CardPages focusKey={JSON.stringify([filter, color, type, manaValue, sort, chosenOwner])}
            items={results} label={search ? "Search results" : "Card choices"}
            scrollAll={docked}
            className={`card-choice-pages from-${source}`} trackClassName="card-choice-options" layout="grid"
            artwork={({ card }) => previewOriginal(card)}
            render={({ option, ref, card, metadata, copy: number }) => {
              const active = selected.includes(ref);
              const name = visibleObjectLabel(metadata.name === ref ? labelFor(ref) : metadata.name, labelFor);
              const count = copies.get(metadata.name)?.size ?? 1;
              const copy = count > 1 ? `Copy ${number} of ${count}` : "";
              const printing = card ? printingLabel(card) : "";
              const cardState = asRecord(card);
              const designation = cardState.cmd ? "Commander" : cardState.tok ? "Token" : "";
              const context = meridian && card && (!search || copy)
                ? cardChoiceLabels(card, locations?.get(ref) ?? (search ? { zone: "Library" } : undefined)) : [];
              return (
                <button key={ref} type="button" className="card-choice-button"
                  data-testid={`choice-${field.name}-${ref}`}
                  aria-label={[name, copy, designation, printing, ...context].filter(Boolean).join(", ")}
                  aria-pressed={active}
                  disabled={!active && (option.available === false || max === 0 || (max !== 1 && selected.length >= max))}
                  onMouseEnter={(event) => inspect(ref, card, option.available !== false, event.currentTarget)}
                  onFocus={(event) => {
                    if (reviewingCards) reviewFocus.current = event.currentTarget;
                    inspect(ref, card, option.available !== false, event.currentTarget);
                  }}
                  onMouseLeave={(event) => endInspection(event.currentTarget)}
                  onBlur={(event) => endInspection(event.currentTarget)}
                  onKeyDown={reviewingCards ? moveCardChoiceFocus : undefined}
                  onClick={(event) => {
                    inspect(ref, card, option.available !== false, event.currentTarget);
                    if (singleChoice) onValue(active && min === 0 ? "" : ref);
                    else onValue(active ? selected.filter((entry) => entry !== ref) : max === 1 ? [ref] : [...selected, ref]);
                  }}>
                  {designation && <small>{designation}</small>}
                  {card
                    ? <ChoiceCardTile value={card} view={view} table={!meridian && !search} showPrintedCost={!search} />
                    : <strong>{name}</strong>}
                  {copy && <small>{copy}</small>}
                  {printing && <small>{printing}</small>}
                  {context.length > 0 && <small className="card-choice-location">{context.join(" · ")}</small>}
                </button>
              );
            }} /> : <p>{filtering ? "No eligible cards match this search." : "No eligible cards."}</p>}
        </div>
        {(displayedPreview || compact) && <section ref={previewPanel} className="card-choice-preview"
          role={compact ? "tabpanel" : undefined} id={compact ? tabId + "-preview-panel" : undefined}
          aria-labelledby={compact ? tabId + "-preview" : undefined} aria-label={compact ? undefined : "Card preview"}
          tabIndex={compact ? 0 : reviewingCards ? -1 : undefined} hidden={compact && !showPreviewOnly}>
          <CardInspector value={displayedPreview ?? null} view={view} imageSize={reviewingCards ? "large" : "normal"}
            showCurrentKeywords={meridian} />
        </section>}
      </div>
    </fieldset>
  );
}
