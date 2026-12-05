import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, type CatalogDeckCard, type DeckBoard, type DeckCardSummary, type DeckPrinting, type DeckPrintingPage, type DeckTokenResult, type EditableDeckEntry } from "./api";
import { cardImageUrl, printingLabel } from "./CardSurface";
import { DECK_ARTWORK_PANEL, type DeckArtworkRow } from "./DeckArtwork";
import { DeckPrintingGallery } from "./DeckPrintingGallery";
import { DeckCardArtwork, useDeckArtworkCache, type DeckArtworkCache, type SharedArtworkFace } from "./DeckCardArtwork";
import { DeckCardSearch } from "./DeckCardSearch";
import { ManaText } from "./ManaText";
import { queueArtwork, useArtworkPreload } from "./cardArtworkPreload";
import { catalogCache } from "./catalogCache";
import "./deck-tag-presets.css";
import "./deck-editor-browse.css";

export const deckBoardLabels: Record<DeckBoard, string> = {
  commander: "Commander", mainboard: "Mainboard", sideboard: "Sideboard",
  companion: "Companion", maybeboard: "Maybeboard", tokens: "Tokens",
};
const boards = deckBoardLabels;
const boardOrder = Object.keys(boards) as DeckBoard[];
const defaultVisibleBoards: readonly DeckBoard[] = ["commander", "mainboard"];
const tagPresets = ["Ramp", "Interaction", "Draw"] as const;
type SortOrder = "list" | "name" | "name-desc" | "board" | "mana" | "mana-desc" | "type" | "quantity" | "tag";
type PrintingResult = { key: string; data?: DeckPrintingPage; error?: string };
const printingPages = catalogCache<DeckPrintingPage>(96);

export function deckEditorText(entries: EditableDeckEntry[], { moxfield = false } = {}): string {
  return Object.entries(boards).flatMap(([board, title]) => {
    const matching = entries.filter((entry) => entry.board === board);
    if (moxfield) matching.sort((left, right) => left.name.localeCompare(right.name));
    const lines = matching.map(({ quantity, name, printing, tags }) => {
      const edition = printing?.set_code && printing.collector_number ? ` (${printing.set_code}) ${printing.collector_number}` : "";
      const finish = printing?.finish?.toLowerCase() === "foil" ? " *F*" : "";
      const commander = moxfield && board === "commander";
      const suffix = (commander ? [] : tags).map((tag) => tag.trim().replace(/\s+/g, "-")).filter(Boolean)
        .map((tag) => ` #${tag.replace(/^#/, "")}`).join("");
      return `${quantity} ${name}${edition}${finish}${commander ? " *CMDR*" : ""}${suffix}`;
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

function deckTileArt(entry: EditableDeckEntry, cid: string | undefined, size = "art_crop", allowDefault = true) {
  return cid ? cardImageUrl({ n: entry.name, cid, printing: entry.printing ?? {} }, size, 0, { allowDefault }) : undefined;
}

const emptyTokens: DeckTokenResult = { tokens: [], unresolved: [] };
const relatedTokens = catalogCache<DeckTokenResult>(32);

function useRelatedDeckTokens(entries: EditableDeckEntry[], enabled: boolean) {
  const names = enabled
    ? [...new Set(entries.filter(({ board }) => board !== "tokens" && board !== "maybeboard")
      .map(({ name }) => name.trim()).filter(Boolean))].sort()
    : [];
  const key = JSON.stringify(names);
  const [result, setResult] = useState<{ key: string; data?: DeckTokenResult }>();
  const cached = enabled ? relatedTokens.get(key) : undefined;
  useEffect(() => {
    if (key === "[]" || relatedTokens.get(key)) return;
    let current = true;
    const timer = window.setTimeout(() => {
      void relatedTokens.load(key, () => api.deckTokens(JSON.parse(key) as string[])).then((data) => {
        if (current) setResult({ key, data });
      }).catch(() => { if (current) setResult({ key }); });
    }, 160);
    return () => { current = false; window.clearTimeout(timer); };
  }, [key]);
  const data = cached ?? (result?.key === key ? result.data : undefined);
  return {
    data: data ?? emptyTokens,
    pending: key !== "[]" && !data && result?.key !== key,
    unavailable: result?.key === key && !data,
  };
}

function savedRowIdentity({ name, board, printing, token_oracle_id }: EditableDeckEntry): string {
  const exactPrinting = printing?.scryfall_id
    ? [printing.scryfall_id, printing.finish]
    : [printing?.set_code, printing?.collector_number, printing?.language, printing?.finish, printing?.provider_id];
  return JSON.stringify([token_oracle_id ?? name.trim().toLowerCase(), board, exactPrinting]);
}

function restoreSelectedRow(key: string | undefined, rows: EditableDeckEntry[]): number | undefined {
  if (!key) return undefined;
  try {
    const identity = sessionStorage.getItem(key);
    if (identity === null) return undefined;
    const matches = (row: EditableDeckEntry) => savedRowIdentity(row) === identity;
    const index = rows.findIndex(matches);
    if (index >= 0 && !rows.slice(index + 1).some(matches)) return index;
  } catch {
    // Selection is optional when tab storage is unavailable.
  }
  return undefined;
}

function tokenOracle(entry: EditableDeckEntry, artwork?: DeckArtworkRow): string | undefined {
  return entry.board === "tokens" ? artwork?.oracle ?? entry.token_oracle_id : undefined;
}

export function DeckEditor({
  entries: savedEntries, cardRefs, cardDetails, onChange, onDiscover, rowArtwork, onArtwork, artworkPending = false, rulesReviewRows, rulesFocus, onRulesFocused,
  browseControls = false, selectionStorageKey, sharedArtwork, sharedArtworkCache,
}: {
  entries: EditableDeckEntry[];
  cardRefs: Record<string, string>;
  cardDetails?: Record<string, DeckCardSummary>;
  browseControls?: boolean;
  selectionStorageKey?: string;
  sharedArtwork?: readonly SharedArtworkFace[];
  sharedArtworkCache?: DeckArtworkCache;
  onChange?: (next: EditableDeckEntry[]) => void;
  onDiscover?: (card: CatalogDeckCard) => void;
  rowArtwork?: ReadonlyMap<number, DeckArtworkRow>;
  onArtwork?: (oracle: string) => void;
  artworkPending?: boolean;
  rulesReviewRows?: ReadonlySet<number>;
  rulesFocus?: { index: number };
  onRulesFocused?: () => void;
}) {
  const [restoredIndex] = useState(() => restoreSelectedRow(selectionStorageKey, savedEntries));
  const [selectedIndex, setSelectedIndex] = useState(restoredIndex ?? 0);
  const [rememberSelection, setRememberSelection] = useState(restoredIndex !== undefined);
  const [selectedToken, setSelectedToken] = useState<string>();
  const related = useRelatedDeckTokens(savedEntries, browseControls);
  const tokenDetails = useMemo(() => new Map(related.data.tokens.map((token) => [token.oracle_id, token])), [related.data]);
  const entries = useMemo(() => {
    const represented = new Set(savedEntries.map((entry, index) => tokenOracle(entry, rowArtwork?.get(index))));
    const automatic = related.data.tokens.filter(({ oracle_id }) => !represented.has(oracle_id))
      .map(({ oracle_id, name }): EditableDeckEntry => ({ name, quantity: 1, board: "tokens", tags: [], token_oracle_id: oracle_id }));
    return [...savedEntries, ...automatic];
  }, [savedEntries, related.data, rowArtwork]);
  const selected = selectedToken
    ? entries.findIndex((row, index) => tokenOracle(row, rowArtwork?.get(index)) === selectedToken) : selectedIndex;
  const [sort, setSort] = useState<SortOrder>("list");
  const [query, setQuery] = useState("");
  const [visibleBoards, setVisibleBoards] = useState<readonly DeckBoard[]>(() => {
    if (!browseControls) return boardOrder;
    const section = restoredIndex === undefined ? undefined : savedEntries[restoredIndex]?.board;
    return section && !defaultVisibleBoards.includes(section) ? [...defaultVisibleBoards, section] : defaultVisibleBoards;
  });
  const board = visibleBoards.length === boardOrder.length ? "all" : visibleBoards[0];
  const [tagFilter, setTagFilter] = useState("");
  const [checkedTags, setCheckedTags] = useState<string[]>([]);
  const [display, setDisplay] = useState<"list" | "art">("list");
  const [groupTags, setGroupTags] = useState(false);
  const [page, setPage] = useState(1);
  const [printingSet, setPrintingSet] = useState("");
  const [originalPreview, setOriginalPreview] = useState(false);
  const [alternateLanguageCard, setAlternateLanguageCard] = useState<string>();
  const [lookup, setLookup] = useState<PrintingResult>();
  const [knownDetails, setKnownDetails] = useState<Record<string, DeckCardSummary>>({});
  const [failedImages, setFailedImages] = useState<string[]>([]);
  const [retry, setRetry] = useState(0);
  const entryList = useRef<HTMLDivElement>(null);
  const ownArtworkCache = useDeckArtworkCache();
  const artworkCache = sharedArtworkCache ?? ownArtworkCache;
  const lastRulesFocus = useRef<typeof rulesFocus>(undefined);
  const tagsHelp = useId();
  const details = useMemo(() => ({ ...cardDetails, ...knownDetails }), [cardDetails, knownDetails]);
  const customArts = useMemo(() => {
    const names = new Map<string, SharedArtworkFace>();
    const oracles = new Map<string, SharedArtworkFace>();
    const prefixes = new Map<string, string | null>();
    for (const face of sharedArtwork ?? []) {
      const prior = names.get(face.name);
      if (!prior || (face.face ?? 0) < (prior.face ?? 0)) names.set(face.name, face);
      if (face.oracle) {
        const prefix = face.oracle.slice(0, 8);
        const match = prefixes.get(prefix);
        prefixes.set(prefix, match === undefined || match === face.oracle ? face.oracle : null);
        const previous = oracles.get(face.oracle);
        if (!previous || (face.face ?? 0) < (previous.face ?? 0)) oracles.set(face.oracle, face);
      }
    }
    return entries.map((entry, index) => {
      const privatePath = rowArtwork?.get(index)?.selectedImagePath;
      if (privatePath) return { privatePath };
      if (entry.board === "tokens") return oracles.get(entry.token_oracle_id ?? "");
      const oracle = prefixes.get(details[entry.name]?.cid ?? cardRefs[entry.name]);
      return (oracle ? oracles.get(oracle) : undefined) ?? names.get(entry.name);
    });
  }, [entries, rowArtwork, sharedArtwork, details, cardRefs]);
  const gridArts = useMemo(() => browseControls
    ? entries.map((row, index) => deckTileArt(row, row.board === "tokens"
      ? tokenOracle(row, rowArtwork?.get(index)) : details[row.name]?.cid ?? cardRefs[row.name]))
    : [], [browseControls, entries, details, cardRefs, rowArtwork]);
  useArtworkPreload(gridArts.filter((_, index) => !customArts[index]));
  useArtworkPreload(related.data.tokens.slice(0, 24).map(({ oracle_id, name }) =>
    cardImageUrl({ n: name, cid: oracle_id }, "normal")));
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
  const activeTags = browseControls ? checkedTags.filter((tag) => tagGroups.has(tag)) : activeTag ? [activeTag] : [];
  const artworkGrid = browseControls && display === "art";
  const matchesFilters = (value: EditableDeckEntry) =>
    visibleBoards.includes(value.board) &&
    activeTags.every((active) => value.tags.some((tag) => tagGroupKey(tag) === active)) &&
    [value.name, details[value.name]?.type_line ?? "", ...value.tags]
      .some((text) => text.toLocaleLowerCase().includes(search));
  const preferred = entries[selected];
  const entry = preferred && matchesFilters(preferred) ? preferred : undefined;
  const sourceName = entry?.name.trim() ?? "";
  const tokenOracleId = entry ? tokenOracle(entry, rowArtwork?.get(selected)) : undefined;
  const printingIdentity = tokenOracleId ?? sourceName;
  const relatedToken = tokenOracleId ? tokenDetails.get(tokenOracleId) : undefined;
  const printingSearchName = onChange ? sourceName : "";
  const includeOtherLanguages = alternateLanguageCard === printingIdentity;
  const pageKey = JSON.stringify([printingIdentity, page, includeOtherLanguages, printingSet]);
  const requestKey = JSON.stringify([pageKey, retry]);
  const options = printingPages.get(pageKey) ?? (lookup?.key === requestKey ? lookup.data : undefined);
  const printingError = lookup?.key === requestKey ? lookup.error : undefined;
  const pending = Boolean(sourceName) && !options && !printingError;

  useEffect(() => {
    const row = savedEntries[selected];
    if (!selectionStorageKey || !rememberSelection || !row) return;
    try {
      sessionStorage.setItem(selectionStorageKey, savedRowIdentity(row));
    } catch {
      // The editor still works when tab storage is unavailable.
    }
  }, [rememberSelection, savedEntries, selected, selectionStorageKey]);

  useEffect(() => {
    if (tagFilter && !activeTag) setTagFilter("");
  }, [tagFilter, activeTag]);
  useEffect(() => {
    setCheckedTags((current) => current.every((tag) => tagGroups.has(tag))
      ? current
      : current.filter((tag) => tagGroups.has(tag)));
  }, [tagGroups]);

  useLayoutEffect(() => {
    if (!rulesFocus) return;
    setQuery("");
    const section = entries[rulesFocus.index]?.board;
    if (section) revealBoard(section);
    setTagFilter("");
    setCheckedTags([]);
    select(rulesFocus.index);
  }, [rulesFocus]);

  useLayoutEffect(() => {
    if (!rulesFocus || lastRulesFocus.current === rulesFocus || selected !== rulesFocus.index || !entry || query || tagFilter || checkedTags.length) return;
    const target = entryList.current?.querySelector<HTMLButtonElement>(`[data-deck-entry="${selected}"]`);
    if (!target) return;
    lastRulesFocus.current = rulesFocus;
    target.scrollIntoView({ block: "nearest" });
    target.focus({ preventScroll: true });
    onRulesFocused?.();
  }, [rulesFocus, selected, entry, query, tagFilter, checkedTags, onRulesFocused]);

  useEffect(() => {
    if (!printingSearchName || printingPages.get(pageKey)) return;
    let current = true;
    void printingPages.load(pageKey, () => api.deckPrintings(
      printingSearchName, page, includeOtherLanguages, undefined, printingSet, tokenOracleId,
    )).then((data) => {
      if (!current) return;
      setLookup({ key: requestKey, data });
      if (!tokenOracleId) setKnownDetails((known) => ({ ...known, [sourceName]: data }));
    }).catch((caught) => {
      if (current) setLookup({ key: requestKey,
        error: caught instanceof Error ? caught.message : "Could not load printings." });
    });
    return () => { current = false; };
  }, [printingSearchName, sourceName, page, includeOtherLanguages, printingSet, pageKey, requestKey, tokenOracleId]);

  const listing = entries.map((value, index) => ({ value, index })).filter(({ value }) => matchesFilters(value));
  const byName = (left: typeof listing[number], right: typeof listing[number]) =>
    left.value.name.localeCompare(right.value.name);
  if (sort === "name" || sort === "name-desc") listing.sort(sort === "name" ? byName : (left, right) => byName(right, left));
  if (sort === "board") listing.sort((left, right) =>
    boardOrder.indexOf(left.value.board) - boardOrder.indexOf(right.value.board) || byName(left, right));
  if (sort === "mana" || sort === "mana-desc") {
    const direction = sort === "mana" ? 1 : -1;
    const missing = direction * Number.MAX_SAFE_INTEGER;
    listing.sort((left, right) => direction * (
      (details[left.value.name]?.mana_value ?? missing) - (details[right.value.name]?.mana_value ?? missing)
    ) || byName(left, right));
  }
  if (sort === "type") listing.sort((left, right) =>
    (details[left.value.name]?.type_line.split("—")[0] ?? "").localeCompare(
      details[right.value.name]?.type_line.split("—")[0] ?? "",
    ) || byName(left, right));
  if (sort === "quantity") listing.sort((left, right) => right.value.quantity - left.value.quantity || byName(left, right));
  if (sort === "tag") listing.sort((left, right) =>
    (tagsFor(left.value)[0] ?? "\uffff").localeCompare(tagsFor(right.value)[0] ?? "\uffff") || byName(left, right));
  type Row = (typeof listing)[number];
  const tagRows = new Map<string, Row[]>();
  if (browseControls && groupTags) {
    for (const row of listing) {
      const keys = [...new Set(tagsFor(row.value).map(tagGroupKey).filter(Boolean))];
      for (const key of keys.length ? keys : [""]) {
        const group = tagRows.get(key);
        if (group) group.push(row);
        else tagRows.set(key, [row]);
      }
    }
  }
  const displayedGroups = browseControls && groupTags
    ? [...tagGroups.keys(), ""].flatMap((key) => {
      const rows = tagRows.get(key);
      return rows?.length ? [{ tag: tagGroups.get(key) ?? "Untagged", rows }] : [];
    })
    : [{ tag: undefined, rows: listing }];
  const counts = entries.reduce((byBoard, card) => {
    byBoard[card.board] += card.quantity;
    return byBoard;
  }, { commander: 0, mainboard: 0, sideboard: 0, companion: 0, maybeboard: 0, tokens: 0 });
  const printing = entry?.printing;
  const cid = entry ? (entry.board === "tokens" ? tokenOracleId
    : details[sourceName]?.cid ?? cardRefs[entry.name]) : undefined;
  const exactImage = entry && deckTileArt(entry, cid, "normal", false);
  const image = exactImage && !failedImages.includes(exactImage) ? exactImage : entry && deckTileArt(entry, cid, "normal");
  useArtworkPreload(listing.slice(0, search ? 12 : 6).map(({ value, index }) =>
    customArts[index] ? undefined : deckTileArt(value, entryCardId(value, index), "normal", false)), "nearby");

  function entryCardId(value: EditableDeckEntry, index: number) {
    return value.board === "tokens" ? tokenOracle(value, rowArtwork?.get(index))
      : details[value.name]?.cid ?? cardRefs[value.name];
  }

  useEffect(() => {
    for (const { index } of listing.slice(0, 6)) {
      const source = index !== selected ? customArts[index] : undefined;
      if (source) artworkCache.warm(source);
    }
  }, [artworkCache, customArts, search, selected, visibleBoards]);

  function warmPreview(value: EditableDeckEntry, index: number) {
    const source = customArts[index];
    if (source) artworkCache.warm(source);
    else queueArtwork([deckTileArt(value, entryCardId(value, index), "normal", false)], "intent");
  }
  const currentPrinting = printingLabel({ printing: printing ?? {} });
  const activeCustomArt = selected === undefined ? undefined : customArts[selected];
  const activeArtworkRow = selected === undefined ? undefined : rowArtwork?.get(selected);

  function revealBoard(section: DeckBoard) {
    setVisibleBoards((current) => {
      if (!browseControls) return boardOrder;
      return current.includes(section) ? current : [...current, section];
    });
  }

  function toggleBoard(section: DeckBoard) {
    setVisibleBoards((current) => current.includes(section)
      ? current.filter((value) => value !== section)
      : [...current, section]);
  }

  function commitEntries(rows: EditableDeckEntry[]) {
    onChange?.(rows.filter((row) => !row.token_oracle_id || Boolean(row.printing)));
  }

  function change(part: Partial<EditableDeckEntry>) {
    if (browseControls && part.board) revealBoard(part.board);
    commitEntries(entries.map((value, index) => index === selected ? { ...value, ...part } : value));
  }

  function togglePresetTag(preset: string) {
    if (!entry) return;
    const key = tagGroupKey(preset);
    const tags = entry.tags.filter((tag) => tag.trim());
    const remaining = tags.filter((tag) => tagGroupKey(tag) !== key);
    change({ tags: remaining.length === tags.length ? [...tags, preset] : remaining });
  }

  function select(index: number) {
    if (index !== selected) setOriginalPreview(false);
    const value = entries[index];
    if (value) warmPreview(value, index);
    setRememberSelection(true);
    if (index !== selected) setPrintingSet("");
    setSelectedToken(entries[index] ? tokenOracle(entries[index], rowArtwork?.get(index)) : undefined);
    setSelectedIndex(index);
    setPage(1);
    setRetry(0);
  }

  function setManualPrinting(fields: Partial<DeckPrinting>) {
    change({ printing: { ...printing, scryfall_id: undefined, ...fields } });
  }

  function removeAt(index: number) {
    commitEntries(entries.filter((_, position) => position !== index));
    if (selected >= index) select(Math.max(0, Math.min(selected - (selected > index ? 1 : 0), entries.length - 2)));
  }

  function addCatalogCard(card: CatalogDeckCard, section: DeckBoard) {
    onDiscover?.(card);
    const existing = savedEntries.findIndex((row) =>
      row.name === card.name && row.board === section && !row.printing && !row.tags.length);
    if (existing < 0) {
      commitEntries([...savedEntries, { name: card.name, quantity: 1, board: section, tags: [] }]);
    } else if (section !== "commander") {
      commitEntries(entries.map((row, index) => index === existing ? { ...row, quantity: row.quantity + 1 } : row));
    }
    setQuery("");
    revealBoard(section);
    setTagFilter("");
    setCheckedTags([]);
    if (existing < 0) {
      setRememberSelection(true);
      setSelectedToken(undefined);
      setSelectedIndex(savedEntries.length);
      setPage(1);
      setRetry(0);
      setPrintingSet("");
    } else select(existing);
  }

  return <section className="visual-deck-editor wide" aria-label="Visual deck editor">
    {onChange && onDiscover && <DeckCardSearch boards={boards} onAdd={addCatalogCard} />}
    <header className="deck-editor-header">
      <div className="deck-editor-title">
        <h3>Deck editor</h3>
        <span className="deck-editor-total">{counts.commander + counts.mainboard} cards in deck</span>
      </div>
      <ul className={"deck-board-counts" + (browseControls ? " deck-board-filters" : "")}
        aria-label={browseControls ? "Visible deck sections" : "Card counts by board"}>
        {boardOrder.map((section) => <li key={section}>{browseControls
          ? <button type="button" className="secondary-button" aria-pressed={visibleBoards.includes(section)}
            onClick={() => toggleBoard(section)}>{boards[section]} <strong>{counts[section]}</strong></button>
          : <>{boards[section]} <strong>{counts[section]}</strong></>}</li>)}
      </ul>
      <div className="deck-editor-controls">
        <label>{onChange || tagGroups.size ? "Filter cards, types, and tags" : "Filter cards and types"}<input value={query}
          onChange={(event) => setQuery(event.target.value)} /></label>
        {!browseControls && <label>Show board<select value={board} onChange={(event) => {
          const value = event.target.value as DeckBoard | "all";
          setVisibleBoards(value === "all" ? boardOrder : [value]);
        }}>
          <option value="all">All boards</option>
          {boardOrder.map((value) => <option key={value} value={value}>{boards[value]}</option>)}
        </select></label>}
        {!browseControls && tagGroups.size > 0 && <label>Filter by tag<select value={activeTag} onChange={(event) => setTagFilter(event.target.value)}>
          <option value="">All tags</option>
          {[...tagGroups].map(([group, label]) => <option key={group} value={group}>{label}</option>)}
        </select></label>}
        {browseControls && (onChange || tagGroups.size > 0) && <details className="deck-editor-tag-filter">
          <summary>Filter by tags{activeTags.length ? " (" + activeTags.length + ")" : ""}</summary>
          {tagGroups.size === 0 ? <p className="deck-editor-tags-empty">
            Select a card and add a tag in its details.
          </p> : <fieldset>
            <legend>Require all selected tags</legend>
            {[...tagGroups].map(([key, label]) => <label key={key}>
              <input type="checkbox" checked={activeTags.includes(key)} onChange={(event) => {
                setCheckedTags((current) => event.target.checked ? [...current, key] : current.filter((tag) => tag !== key));
              }} />{label}
            </label>)}
            {activeTags.length > 0 && <button type="button" className="link-button" onClick={() => setCheckedTags([])}>Clear tags</button>}
          </fieldset>}
        </details>}
        <label>Order cards<select value={sort} onChange={(event) => setSort(event.target.value as SortOrder)}>
          <option value="list">List order</option><option value="name">{browseControls ? "Name A–Z" : "Card name"}</option>
          <option value="board">Board</option><option value="mana">{browseControls ? "Mana value low to high" : "Mana value"}</option>
          <option value="tag">First tag</option>
          {browseControls && <>
            <option value="name-desc">Name Z–A</option><option value="mana-desc">Mana value high to low</option>
            <option value="type">Card type</option><option value="quantity">Most copies first</option>
          </>}
        </select></label>
        {onChange && !onDiscover && <button type="button" onClick={() => {
          commitEntries([...savedEntries, { name: "", quantity: 1, board: "mainboard", tags: [] }]);
          setQuery("");
          revealBoard("mainboard");
          setTagFilter("");
          select(savedEntries.length);
        }}>Add card</button>}
      </div>
      {browseControls && <div className="deck-editor-browse-controls">
        <div className="deck-editor-display" role="group" aria-label="Card display">
          <button type="button" className="secondary-button" aria-pressed={display === "list"} onClick={() => setDisplay("list")}>List</button>
          <button type="button" className="secondary-button" aria-pressed={artworkGrid} onClick={() => setDisplay("art")}>Card grid</button>
        </div>
        {tagGroups.size > 0 && <label className="deck-editor-group-tags"><input type="checkbox" checked={groupTags}
          onChange={(event) => setGroupTags(event.target.checked)} />Group by tags</label>}
      </div>}
    </header>
    <div className={"deck-editor-body" + (artworkGrid ? " deck-editor-art-browse" : "")}>
      <div ref={entryList} className="deck-editor-browse-list">
        {displayedGroups.map(({ tag, rows }) => <div className="deck-editor-card-group" key={tag ?? "all"}>
          {tag && <h4>{tag}</h4>}
          <ol className={"deck-editor-list" + (artworkGrid ? " deck-editor-card-grid" : "")} aria-label={tag ?? "Deck entries"}>
        {rows.map(({ value, index }) => {
          const artwork = rowArtwork?.get(index);
          const oracle = tokenOracle(value, artwork);
          const token = oracle ? tokenDetails.get(oracle) : undefined;
          const cardId = value.board === "tokens" ? oracle
            : details[value.name]?.cid ?? cardRefs[value.name];
          const custom = customArts[index];
          const tileArt = artworkGrid ? (custom ? deckTileArt(value, cardId, "normal") : gridArts[index]) : undefined;
          return <li key={index} className={onDiscover && !value.token_oracle_id ? "workspace-deck-row" : undefined}>
            <button type="button" className="deck-editor-row" data-deck-entry={index}
              aria-pressed={index === selected} onPointerEnter={() => warmPreview(value, index)}
              onFocus={() => warmPreview(value, index)} onClick={() => select(index)}>
              {artworkGrid && <div className="deck-editor-tile-art" aria-hidden="true" data-custom-art={Boolean(custom) || undefined}>
                <DeckCardArtwork source={custom} label={value.name} cache={artworkCache} pending={artworkPending} lazy fallback={tileArt &&
                  <img key={tileArt} src={tileArt} alt="" loading="lazy" onError={(event) => {
                    const element = event.currentTarget;
                    if (element.dataset.triedFallback) element.hidden = true;
                    else {
                      element.dataset.triedFallback = "true";
                      element.src = deckTileArt(value, cardId, "normal") ?? tileArt;
                    }
                  }} />} />
              </div>}
              <span className="deck-editor-quantity" aria-label={String(value.quantity) + " copies"}>{value.quantity}</span>
              <span className="deck-editor-card-label">
                <strong>{value.name || "New card"}</strong>
                <small>{[boards[value.board], token?.card.type_line ?? details[value.name]?.type_line].filter(Boolean).join(" · ")}</small>
                {token && <small>From {token.sources.join(", ")}</small>}
                {rulesReviewRows?.has(index) && <small className="deck-rules-status">Rules review needed</small>}
                {artwork?.selectedImagePath
                  ? artwork.selectedDisplayName && <small className="workspace-row-artwork-status">{artwork.selectedDisplayName}</small>
                  : artwork?.approved && <small className="workspace-row-artwork-status">Approved artwork available</small>}
                {tagsFor(value).length > 0 && <span className="deck-row-tags">
                  {tagsFor(value).map((tag) => <span key={tag}>{tag}</span>)}
                </span>}
              </span>
              {value.board !== "tokens" && details[value.name]?.mana_cost
                && <ManaText text={details[value.name].mana_cost} className="mana-cost" />}
            </button>
            {onChange && onDiscover && !value.token_oracle_id && <div className="workspace-row-actions">
              {artwork && onArtwork && <button type="button" className="secondary-button workspace-row-artwork"
                data-deck-artwork-oracle={artwork.oracle} aria-label={"Artwork for " + value.name} aria-controls={DECK_ARTWORK_PANEL} onClick={() => {
                  select(index);
                  onArtwork(artwork.oracle);
                }}>Artwork</button>}
              <div className="workspace-row-quantity">
                <button type="button" className="secondary-button" aria-label={`Remove one ${value.name}`}
                  onClick={() => value.quantity === 1 ? removeAt(index) : commitEntries(entries.map((row, position) =>
                    position === index ? { ...row, quantity: row.quantity - 1 } : row))}>−</button>
                <button type="button" className="secondary-button" aria-label={`Add one ${value.name}`}
                  onClick={() => commitEntries(entries.map((row, position) =>
                    position === index ? { ...row, quantity: row.quantity + 1 } : row))}>+</button>
              </div>
            </div>}
          </li>;
        })}
        {rows.length === 0 && <li>{visibleBoards.includes("tokens") && related.pending
          ? "Finding tokens…" : "No cards match."}</li>}
          </ol>
        </div>)}
        {displayedGroups.length === 0 && <p>No cards match.</p>}
        {visibleBoards.includes("tokens") && related.unavailable && <p>Couldn’t load related tokens.</p>}
        {visibleBoards.includes("tokens") && related.data.unresolved.length > 0
          && <p>Unresolved token variants: {related.data.unresolved.join(", ")}.</p>}
      </div>
      {entry && <section className="deck-entry-editor" aria-label="Selected card">
        <div className="deck-editor-printing">
          <div className="deck-editor-art">
            <DeckCardArtwork source={originalPreview ? undefined : activeCustomArt} label={entry.name}
              pending={!originalPreview && artworkPending} cache={artworkCache} fallback={image && !failedImages.includes(image)
              ? <img key={image} src={image} alt={entry.name} onError={() => setFailedImages((failed) => [...failed.slice(-31), image])} />
              : <span>No card image available</span>} />
          </div>
          <div className="deck-printing-controls">
            {(!onChange || tokenOracleId) && <h4 className="deck-public-card-name">{entry.name}</h4>}
            {relatedToken && <small>From {relatedToken.sources.join(", ")}</small>}
            <strong>{activeCustomArt && !originalPreview
              ? activeArtworkRow?.selectedDisplayName ?? ("card" in activeCustomArt ? activeCustomArt.card?.display_name : undefined) ?? "Custom artwork"
              : currentPrinting || "Default printing"}</strong>
            {activeCustomArt && <button type="button" className="quiet-button" onClick={() => setOriginalPreview(!originalPreview)}>
              {originalPreview ? "Show custom artwork" : "Show original printing"}
            </button>}
            {onChange && <>
            <DeckPrintingGallery name={sourceName} cid={cid} current={printing} tokenOracleId={tokenOracleId} options={options}
              pending={pending} error={printingError} page={page} otherLanguages={includeOtherLanguages}
              setCode={printingSet} onSet={(code) => { setPage(1); setPrintingSet(code); }}
              onLanguages={(show) => {
                setPage(1);
                setAlternateLanguageCard(show ? printingIdentity : undefined);
              }}
              onPage={setPage} onRetry={() => setRetry((value) => value + 1)}
              custom={activeCustomArt ? <DeckCardArtwork source={activeCustomArt} label={entry.name} cache={artworkCache} /> : undefined}
              customName={activeArtworkRow?.selectedDisplayName}
              onManageArtwork={activeArtworkRow && onArtwork ? () => onArtwork(activeArtworkRow.oracle) : undefined}
              onPreviewArtwork={activeCustomArt ? () => setOriginalPreview(false) : undefined}
              onSelect={(printing) => { setOriginalPreview(true); change({ printing }); }} />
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
            </>}
          </div>
        </div>
        {onChange && !tokenOracleId && <>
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
          <div className="deck-tag-field">
            <label>Tags<input value={entry.tags.join(",")} placeholder="Ramp, Draw"
              aria-describedby={tagsHelp} onChange={(event) => change({ tags: event.target.value.split(",") })} /></label>
            <small id={tagsHelp} className="deck-tag-help">Separate tags with commas.</small>
          </div>
        </div>
        <div className="deck-tag-presets" role="group" aria-label="Quick tags">
          {tagPresets.map((preset) => <button key={preset} type="button" className="secondary-button"
            aria-pressed={entry.tags.some((tag) => tagGroupKey(tag) === tagGroupKey(preset))}
            onClick={() => togglePresetTag(preset)}>{preset}</button>)}
        </div>
        <button type="button" className="secondary-button" onClick={() => removeAt(selected)}>Remove card</button>
        </>}
      </section>}
      {!entry && listing.length > 0 && <div className="deck-entry-editor" role="status">
        {onChange ? "Select a visible card to edit." : "Select a card to view its printing."}
      </div>}
    </div>
  </section>;
}
