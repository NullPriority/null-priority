import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, type CatalogDeckCard, type DeckBoard, type DeckCardSummary, type DeckPrinting, type DeckPrintingPage, type EditableDeckEntry } from "./api";
import { cardImageUrl, printingLabel } from "./CardSurface";
import { DECK_ARTWORK_PANEL, type DeckArtworkRow } from "./DeckArtwork";
import { DeckPrintingGallery } from "./DeckPrintingGallery";
import { DeckCardSearch } from "./DeckCardSearch";
import { ManaText } from "./ManaText";
import "./deck-tag-presets.css";

export const deckBoardLabels: Record<DeckBoard, string> = {
  commander: "Commander", mainboard: "Mainboard", sideboard: "Sideboard",
  companion: "Companion", maybeboard: "Maybeboard", tokens: "Tokens",
};
const boards = deckBoardLabels;
const boardOrder = Object.keys(boards) as DeckBoard[];
const tagPresets = ["Ramp", "Interaction", "Draw"] as const;
type SortOrder = "list" | "name" | "board" | "mana" | "tag";
type PrintingResult = { key: string; data?: DeckPrintingPage; error?: string };

export function deckEditorText(entries: EditableDeckEntry[]): string {
  return Object.entries(boards).flatMap(([board, title]) => {
    const lines = entries.filter((entry) => entry.board === board).map(({ quantity, name, printing, tags }) => {
      const edition = printing?.set_code && printing.collector_number ? ` (${printing.set_code}) ${printing.collector_number}` : "";
      const finish = printing?.finish?.toLowerCase() === "foil" ? " *F*" : "";
      const suffix = tags.map((tag) => tag.trim().replace(/\s+/g, "-")).filter(Boolean)
        .map((tag) => ` #${tag.replace(/^#/, "")}`).join("");
      return `${quantity} ${name}${edition}${finish}${suffix}`;
    });
    return lines.length ? [`${title}:\n${lines.join("\n")}`] : [];
  }).join("\n\n");
}

function tagsFor(entry: EditableDeckEntry) {
  return [...new Set(entry.tags.map((tag) => tag.trim()).filter(Boolean))];
}

function tagGroupLabel(tag: string) {
  return tag.trim().replace(/^#/, "").trim();
}

function tagGroupKey(tag: string) {
  return tagGroupLabel(tag).toLocaleLowerCase();
}

export function DeckEditor({
  entries, cardRefs, cardDetails, onChange, onDiscover, rowArtwork, onArtwork, rulesReviewRows, rulesFocus, onRulesFocused,
}: {
  entries: EditableDeckEntry[];
  cardRefs: Record<string, string>;
  cardDetails?: Record<string, DeckCardSummary>;
  onChange: (next: EditableDeckEntry[]) => void;
  onDiscover?: (card: CatalogDeckCard) => void;
  rowArtwork?: ReadonlyMap<number, DeckArtworkRow>;
  onArtwork?: (oracle: string, trigger: HTMLButtonElement) => void;
  rulesReviewRows?: ReadonlySet<number>;
  rulesFocus?: { index: number };
  onRulesFocused?: () => void;
}) {
  const [selected, setSelected] = useState(0);
  const [sort, setSort] = useState<SortOrder>("list");
  const [query, setQuery] = useState("");
  const [board, setBoard] = useState<DeckBoard | "all">("all");
  const [tagFilter, setTagFilter] = useState("");
  const [page, setPage] = useState(1);
  const [alternateLanguageCard, setAlternateLanguageCard] = useState<string>();
  const [lookup, setLookup] = useState<PrintingResult>();
  const [knownDetails, setKnownDetails] = useState<Record<string, DeckCardSummary>>({});
  const [failedImage, setFailedImage] = useState("");
  const [retry, setRetry] = useState(0);
  const cachedPrintings = useRef(new Map<string, DeckPrintingPage>());
  const entryList = useRef<HTMLOListElement>(null);
  const lastRulesFocus = useRef<typeof rulesFocus>(undefined);
  const details = { ...cardDetails, ...knownDetails };
  const search = query.trim().toLocaleLowerCase();
  const tagGroups = useMemo(() => {
    const groups = new Map<string, string>();
    for (const entry of entries) {
      for (const tag of tagsFor(entry)) {
        const group = tagGroupKey(tag);
        if (group && !groups.has(group)) groups.set(group, tagGroupLabel(tag));
      }
    }
    return new Map([...groups].sort(([, left], [, right]) => left.localeCompare(right)));
  }, [entries]);
  const activeTag = tagGroups.has(tagFilter) ? tagFilter : "";
  const matchesFilters = (value: EditableDeckEntry) =>
    (board === "all" || value.board === board) &&
    (!activeTag || value.tags.some((tag) => tagGroupKey(tag) === activeTag)) &&
    [value.name, details[value.name]?.type_line ?? "", ...value.tags]
      .some((text) => text.toLocaleLowerCase().includes(search));
  const preferred = entries[selected];
  const entry = preferred && matchesFilters(preferred) ? preferred : undefined;
  const sourceName = entry?.name.trim() ?? "";
  const includeOtherLanguages = alternateLanguageCard === sourceName;
  const pageKey = JSON.stringify([sourceName, page, includeOtherLanguages]);
  const requestKey = JSON.stringify([pageKey, retry]);
  const options = lookup?.key === requestKey ? lookup.data : undefined;
  const printingError = lookup?.key === requestKey ? lookup.error : undefined;
  const pending = Boolean(sourceName) && !options && !printingError;

  useEffect(() => {
    if (tagFilter && !activeTag) setTagFilter("");
  }, [tagFilter, activeTag]);

  useLayoutEffect(() => {
    if (!rulesFocus) return;
    setQuery("");
    setBoard("all");
    setTagFilter("");
    select(rulesFocus.index);
  }, [rulesFocus]);

  useLayoutEffect(() => {
    if (!rulesFocus || lastRulesFocus.current === rulesFocus || selected !== rulesFocus.index || query || board !== "all" || tagFilter) return;
    const target = entryList.current?.querySelector<HTMLButtonElement>(`[data-deck-entry="${selected}"]`);
    if (!target) return;
    lastRulesFocus.current = rulesFocus;
    target.scrollIntoView({ block: "nearest" });
    target.focus({ preventScroll: true });
    onRulesFocused?.();
  }, [rulesFocus, selected, query, board, tagFilter, onRulesFocused]);

  useEffect(() => {
    if (!sourceName) return;
    const cached = cachedPrintings.current.get(pageKey);
    if (cached) {
      setLookup({ key: requestKey, data: cached });
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void api.deckPrintings(sourceName, page, includeOtherLanguages, controller.signal).then((data) => {
        if (controller.signal.aborted) return;
        if (cachedPrintings.current.size >= 32) {
          const oldest = cachedPrintings.current.keys().next().value;
          if (oldest !== undefined) cachedPrintings.current.delete(oldest);
        }
        cachedPrintings.current.set(pageKey, data);
        setLookup({ key: requestKey, data });
        setKnownDetails((known) => ({ ...known, [sourceName]: data }));
      }).catch((caught) => {
        if (!controller.signal.aborted) setLookup({
          key: requestKey, error: caught instanceof Error ? caught.message : "Could not load printings.",
        });
      });
    }, 200);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [sourceName, page, includeOtherLanguages, pageKey, requestKey]);

  const listing = entries.map((value, index) => ({ value, index })).filter(({ value }) => matchesFilters(value));
  const byName = (left: typeof listing[number], right: typeof listing[number]) =>
    left.value.name.localeCompare(right.value.name);
  if (sort === "name") listing.sort(byName);
  if (sort === "board") listing.sort((left, right) =>
    boardOrder.indexOf(left.value.board) - boardOrder.indexOf(right.value.board) || byName(left, right));
  if (sort === "mana") listing.sort((left, right) =>
    (details[left.value.name]?.mana_value ?? Number.MAX_SAFE_INTEGER) -
    (details[right.value.name]?.mana_value ?? Number.MAX_SAFE_INTEGER) || byName(left, right));
  if (sort === "tag") listing.sort((left, right) =>
    (tagsFor(left.value)[0] ?? "\uffff").localeCompare(tagsFor(right.value)[0] ?? "\uffff") || byName(left, right));
  const counts = entries.reduce((byBoard, card) => {
    byBoard[card.board] += card.quantity;
    return byBoard;
  }, { commander: 0, mainboard: 0, sideboard: 0, companion: 0, maybeboard: 0, tokens: 0 });
  const printing = entry?.printing;
  const cid = entry ? details[sourceName]?.cid ?? cardRefs[entry.name] : undefined;
  const image = entry && cid ? cardImageUrl({ n: entry.name, cid, printing: printing ?? {} }, "normal") : undefined;
  const currentPrinting = printingLabel({ printing: printing ?? {} });

  function change(part: Partial<EditableDeckEntry>) {
    onChange(entries.map((value, index) => index === selected ? { ...value, ...part } : value));
  }

  function togglePresetTag(preset: string) {
    if (!entry) return;
    const key = tagGroupKey(preset);
    const tags = entry.tags.filter((tag) => tag.trim());
    const remaining = tags.filter((tag) => tagGroupKey(tag) !== key);
    change({ tags: remaining.length === tags.length ? [...tags, preset] : remaining });
  }

  function select(index: number) {
    setSelected(index);
    setPage(1);
    setRetry(0);
  }

  function setManualPrinting(fields: Partial<DeckPrinting>) {
    change({ printing: { ...printing, scryfall_id: undefined, ...fields } });
  }

  function removeAt(index: number) {
    onChange(entries.filter((_, position) => position !== index));
    if (selected >= index) select(Math.max(0, Math.min(selected - (selected > index ? 1 : 0), entries.length - 2)));
  }

  function addCatalogCard(card: CatalogDeckCard, section: DeckBoard) {
    onDiscover?.(card);
    const existing = entries.findIndex((row) =>
      row.name === card.name && row.board === section && !row.printing && !row.tags.length);
    if (existing < 0) {
      onChange([...entries, { name: card.name, quantity: 1, board: section, tags: [] }]);
    } else if (section !== "commander") {
      onChange(entries.map((row, index) => index === existing ? { ...row, quantity: row.quantity + 1 } : row));
    }
    setQuery("");
    setBoard("all");
    setTagFilter("");
    select(existing < 0 ? entries.length : existing);
  }

  return <section className="visual-deck-editor wide" aria-label="Visual deck editor">
    {onDiscover && <DeckCardSearch boards={boards} onAdd={addCatalogCard} />}
    <header className="deck-editor-header">
      <div className="deck-editor-title">
        <h3>Deck editor</h3>
        <span className="deck-editor-total">{counts.commander + counts.mainboard} cards in deck</span>
      </div>
      <ul className="deck-board-counts" aria-label="Card counts by board">
        {boardOrder.map((value) => <li key={value}>{boards[value]} <strong>{counts[value]}</strong></li>)}
      </ul>
      <div className="deck-editor-controls">
        <label>Filter cards, types, and tags<input value={query}
          onChange={(event) => setQuery(event.target.value)} /></label>
        <label>Show board<select value={board} onChange={(event) => setBoard(event.target.value as typeof board)}>
          <option value="all">All boards</option>
          {boardOrder.map((value) => <option key={value} value={value}>{boards[value]}</option>)}
        </select></label>
        {tagGroups.size > 0 && <label>Filter by tag<select value={activeTag} onChange={(event) => setTagFilter(event.target.value)}>
          <option value="">All tags</option>
          {[...tagGroups].map(([group, label]) => <option key={group} value={group}>{label}</option>)}
        </select></label>}
        <label>Order cards<select value={sort} onChange={(event) => setSort(event.target.value as SortOrder)}>
          <option value="list">List order</option><option value="name">Card name</option>
          <option value="board">Board</option><option value="mana">Mana value</option>
          <option value="tag">First tag</option>
        </select></label>
        {!onDiscover && <button type="button" onClick={() => {
          onChange([...entries, { name: "", quantity: 1, board: "mainboard", tags: [] }]);
          setQuery("");
          setBoard("all");
          setTagFilter("");
          select(entries.length);
        }}>Add card</button>}
      </div>
    </header>
    <div className="deck-editor-body">
      <ol ref={entryList} className="deck-editor-list" aria-label="Deck entries">
        {listing.map(({ value, index }) => {
          const artwork = rowArtwork?.get(index);
          return <li key={index} className={onDiscover ? "workspace-deck-row" : undefined}>
            <button type="button" className="deck-editor-row" data-deck-entry={index}
              aria-pressed={index === selected} onClick={() => select(index)}>
              <span className="deck-editor-quantity" aria-label={String(value.quantity) + " copies"}>{value.quantity}</span>
              <span className="deck-editor-card-label">
                <strong>{value.name || "New card"}</strong>
                <small>{[boards[value.board], details[value.name]?.type_line].filter(Boolean).join(" · ")}</small>
                {rulesReviewRows?.has(index) && <small className="deck-rules-status">Rules review needed</small>}
                {artwork?.selectedRevisionName
                  ? <small className="workspace-row-artwork-status">Selected artwork · {artwork.selectedRevisionName}</small>
                  : artwork?.approved && <small className="workspace-row-artwork-status">Approved artwork available</small>}
                {tagsFor(value).length > 0 && <span className="deck-row-tags">
                  {tagsFor(value).map((tag) => <span key={tag}>{tag}</span>)}
                </span>}
              </span>
              {details[value.name]?.mana_cost && <ManaText text={details[value.name].mana_cost} className="mana-cost" />}
            </button>
            {onDiscover && <div className="workspace-row-actions">
              {artwork && onArtwork && <button type="button" className="secondary-button workspace-row-artwork"
                aria-label={"Artwork for " + value.name} aria-controls={DECK_ARTWORK_PANEL} onClick={(event) => {
                  select(index);
                  onArtwork(artwork.oracle, event.currentTarget);
                }}>Artwork</button>}
              <div className="workspace-row-quantity">
                <button type="button" className="secondary-button" aria-label={`Remove one ${value.name}`}
                  onClick={() => value.quantity === 1 ? removeAt(index) : onChange(entries.map((row, position) =>
                    position === index ? { ...row, quantity: row.quantity - 1 } : row))}>−</button>
                <button type="button" className="secondary-button" aria-label={`Add one ${value.name}`}
                  onClick={() => onChange(entries.map((row, position) =>
                    position === index ? { ...row, quantity: row.quantity + 1 } : row))}>+</button>
              </div>
            </div>}
          </li>;
        })}
        {listing.length === 0 && <li>No cards match.</li>}
      </ol>
      {entry && <section className="deck-entry-editor" aria-label="Selected card">
        <div className="deck-editor-printing">
          <div className="deck-editor-art">
            {image && image !== failedImage
              ? <img key={image} src={image} alt={entry.name} onError={() => setFailedImage(image)} />
              : <span>No card image available</span>}
          </div>
          <div className="deck-printing-controls">
            <strong>{currentPrinting || "Default printing"}</strong>
            <DeckPrintingGallery name={sourceName} cid={cid} current={printing} options={options}
              pending={pending} error={printingError} page={page} otherLanguages={includeOtherLanguages}
              onLanguages={(show) => {
                setPage(1);
                setAlternateLanguageCard(show ? sourceName : undefined);
              }}
              onPage={setPage} onRetry={() => setRetry((value) => value + 1)}
              onSelect={(printing) => change({ printing })} />
            <details>
              <summary>Advanced printing options</summary>
              <div className="deck-entry-fields">
                <label>Set code<input value={printing?.set_code ?? ""} maxLength={16}
                  onChange={(event) => setManualPrinting({ set_code: event.target.value })} /></label>
                <label>Collector number<input value={printing?.collector_number ?? ""} maxLength={25}
                  onChange={(event) => setManualPrinting({ collector_number: event.target.value })} /></label>
                <label>Finish<select value={printing?.finish ?? ""}
                  onChange={(event) => change({ printing: { ...printing, finish: event.target.value || undefined } })}>
                  <option value="">Default</option><option value="nonfoil">Nonfoil</option>
                  <option value="foil">Foil</option><option value="etched">Etched foil</option>
                </select></label>
              </div>
            </details>
          </div>
        </div>
        <div className="deck-entry-fields">
          <label>Card name<input value={entry.name} required onChange={(event) => {
            setPage(1);
            change({ name: event.target.value, printing: undefined });
          }} /></label>
          <label>Quantity<input type="number" min={1} step={1} required value={entry.quantity}
            onChange={(event) => change({ quantity: Number(event.target.value) })} /></label>
          <label>Board<select value={entry.board} onChange={(event) => change({ board: event.target.value as DeckBoard })}>
            {boardOrder.map((value) => <option key={value} value={value}>{boards[value]}</option>)}
          </select></label>
          <label>Tags<input value={entry.tags.join(",")} placeholder="Ramp, Draw"
            onChange={(event) => change({ tags: event.target.value.split(",") })} /></label>
        </div>
        <div className="deck-tag-presets" role="group" aria-label="Quick tags">
          {tagPresets.map((preset) => <button key={preset} type="button" className="secondary-button"
            aria-pressed={entry.tags.some((tag) => tagGroupKey(tag) === tagGroupKey(preset))}
            onClick={() => togglePresetTag(preset)}>{preset}</button>)}
        </div>
        <button type="button" className="secondary-button" onClick={() => removeAt(selected)}>Remove card</button>
      </section>}
      {!entry && listing.length > 0 && <div className="deck-entry-editor" role="status">
        Select a visible card to edit.
      </div>}
    </div>
  </section>;
}
