import { Fragment, useDeferredValue, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { api, type CatalogDeckCard, type DeckBoard, type DeckCardSummary, type DeckPrinting, type DeckPrintingPage, type DeckTokenResult, type EditableDeckEntry } from "./api";
import { cardImageUrl, printingLabel } from "./CardSurface";
import { DECK_ARTWORK_PANEL, type DeckArtworkRow } from "./deckArtworkWorkspace";
import { DeckPrintingGallery } from "./DeckPrintingGallery";
import { DeckCardArtwork, useDeckArtworkCache, type DeckArtworkCache, type SharedArtworkFace } from "./DeckCardArtwork";
import { DeckCardSearch } from "./DeckCardSearch";
import { useArtworkHover } from "./ArtworkHover";
import { ManaText } from "./ManaText";
import { queueArtwork, useArtworkPreload } from "./cardArtworkPreload";
import { catalogCache } from "./catalogCache";
import "./deck-tag-presets.css";
import { duplicateIndex, quickCopies, sectionStarts, sortDeckRows, type SortOrder } from "./deckReviewLayout";
import "./deck-editor-browse.css";
import "./deck-review-layout.css";

export const deckBoardLabels: Record<DeckBoard, string> = {
  commander: "Commander", mainboard: "Mainboard", sideboard: "Sideboard",
  companion: "Companion", maybeboard: "Maybeboard", tokens: "Tokens",
};
const boards = deckBoardLabels;
const boardOrder = Object.keys(boards) as DeckBoard[];
const defaultVisibleBoards: readonly DeckBoard[] = ["commander", "mainboard", "tokens"];
const tagPresets = ["Ramp", "Interaction", "Draw"] as const;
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

function tagsFor(entry: EditableDeckEntry, assigned?: readonly string[]) {
  return [...new Set([...entry.tags, ...(assigned ?? [])].map((tag) => tag.trim()).filter(Boolean))];
}

function tagGroupLabel(tag: string) {
  return tag.trim().replace(/^#/, "").trim().replace(/^role:(.+)$/, (_, role: string) =>
    role.replaceAll("-", " ").replace(/^./, (first) => first.toUpperCase()));
}

function tagGroupKey(tag: string) {
  return tagGroupLabel(tag).toLocaleLowerCase();
}

function deckTileArt(entry: EditableDeckEntry, cid: string | undefined, size = "art_crop", allowDefault = true) {
  return cid ? cardImageUrl({ n: entry.name, cid, printing: entry.printing ?? {} }, size, 0, { allowDefault }) : undefined;
}

const emptyTokens: DeckTokenResult = { tokens: [], unresolved: [] };
const relatedTokens = catalogCache<DeckTokenResult>(32);

export function useRelatedDeckTokens(entries: EditableDeckEntry[], enabled: boolean) {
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

const tokenColors: Record<string, string> = { W: "White", U: "Blue", B: "Black", R: "Red", G: "Green" };
export function tokenFaceLabel(face: { colors: string[]; power: string | null; toughness: string | null; oracle_text?: string },
  showRules = false) {
  const color = face.colors.map((symbol) => tokenColors[symbol] ?? symbol).join(", ") || "Colorless";
  const stats = face.power !== null && face.toughness !== null ? color + " " + face.power + "/" + face.toughness : color;
  return showRules && face.oracle_text?.trim() ? stats + " · " + face.oracle_text.trim().replaceAll("\n", " ") : stats;
}

function tokenOracle(entry: EditableDeckEntry, artwork?: DeckArtworkRow): string | undefined {
  return entry.board === "tokens" ? artwork?.oracle ?? entry.token_oracle_id : undefined;
}

export function DeckEditor({
  overview, entries: savedEntries, cardRefs, cardDetails, onChange, onDiscover, rowArtwork, onArtwork, onSelectArtwork, artworkPending = false, rulesReviewRows, rulesFocus, onRulesFocused,
  browseControls = false, deckFormat, selectionStorageKey, sharedArtwork, sharedArtworkCache, reviewTags, onSuggestReplacement, practiceCatalog,
}: {
  overview?: ReactNode;
  entries: EditableDeckEntry[];
  cardRefs: Record<string, string>;
  cardDetails?: Record<string, DeckCardSummary>;
  browseControls?: boolean;
  deckFormat?: string;
  practiceCatalog?: readonly CatalogDeckCard[];
  selectionStorageKey?: string;
  sharedArtwork?: readonly SharedArtworkFace[];
  sharedArtworkCache?: DeckArtworkCache;
  reviewTags?: ReadonlyMap<number, readonly string[]>;
  onSuggestReplacement?: (row: number, name: string) => void;
  onChange?: (next: EditableDeckEntry[]) => void;
  onDiscover?: (card: CatalogDeckCard) => void;
  rowArtwork?: ReadonlyMap<number, DeckArtworkRow>;
  onArtwork?: (oracle: string) => void;
  onSelectArtwork?: (oracle: string, face: number, candidate: string | null) => Promise<void>;
  artworkPending?: boolean;
  rulesReviewRows?: ReadonlySet<number>;
  rulesFocus?: { index: number };
  onRulesFocused?: () => void;
}) {
  const [showOverview, setShowOverview] = useState(false);
  const inspector = useRef<HTMLElement>(null);
  const [restoredIndex] = useState(() => restoreSelectedRow(selectionStorageKey, savedEntries));
  const [selectedIndex, setSelectedIndex] = useState(restoredIndex ?? 0);
  const [rememberSelection, setRememberSelection] = useState(restoredIndex !== undefined);
  const [selectedToken, setSelectedToken] = useState<string>();
  const related = useRelatedDeckTokens(savedEntries, browseControls && !practiceCatalog);
  const tokenDetails = useMemo(() => new Map(related.data.tokens.map((token) => [token.oracle_id, token])), [related.data]);
  const automaticTokens = useMemo(() => {
    const represented = new Set(savedEntries.map((entry, index) => tokenOracle(entry, rowArtwork?.get(index))));
    return related.data.tokens.filter(({ oracle_id }) => !represented.has(oracle_id))
      .map(({ oracle_id, name }): EditableDeckEntry => ({ name, quantity: 1, board: "tokens", tags: [], token_oracle_id: oracle_id }));
  }, [savedEntries, related.data, rowArtwork]);
  const entries = useMemo(() => [...savedEntries, ...automaticTokens], [savedEntries, automaticTokens]);
  const selected = selectedToken
    ? entries.findIndex((row, index) => tokenOracle(row, rowArtwork?.get(index)) === selectedToken) : selectedIndex;
  const workspace = deckFormat !== undefined && browseControls;
  const [sort, setSort] = useState<SortOrder>(workspace ? "type" : "list");
  const [removal, setRemoval] = useState<{ index: number; card: EditableDeckEntry; after: EditableDeckEntry[] }>();
  const revealIndex = useRef<number | undefined>(undefined);
  const [query, setQuery] = useState("");
  const [visibleBoards, setVisibleBoards] = useState<readonly DeckBoard[]>(() => {
    if (!browseControls) return boardOrder;
    const section = restoredIndex === undefined ? undefined : savedEntries[restoredIndex]?.board;
    return section && !defaultVisibleBoards.includes(section) ? [...defaultVisibleBoards, section] : defaultVisibleBoards;
  });
  const board = visibleBoards.length === boardOrder.length ? "all" : visibleBoards[0];
  const [tagFilter, setTagFilter] = useState("");
  const [checkedTags, setCheckedTags] = useState<string[]>([]);
  const [display, setDisplay] = useState<"list" | "compact" | "art">("list");
  const [groupTags, setGroupTags] = useState(false);
  const [page, setPage] = useState(1);
  const [printingSet, setPrintingSet] = useState("");
  const [originalPreview, setOriginalPreview] = useState(false);
  const [alternateLanguageCard, setAlternateLanguageCard] = useState<string>();
  const [lookup, setLookup] = useState<PrintingResult>();
  const [knownDetails, setKnownDetails] = useState<Record<string, DeckCardSummary>>({});
  const [failedImages, setFailedImages] = useState<string[]>([]);
  const [retry, setRetry] = useState(0);
  const [printingIntent, setPrintingIntent] = useState("");
  const entryList = useRef<HTMLDivElement>(null);
  const rowHover = useArtworkHover();
  const filterInput = useRef<HTMLInputElement>(null);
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
  const search = useDeferredValue(query.trim().toLocaleLowerCase());
  const tagGroups = useMemo(() => {
    const groups = new Map<string, string>();
    for (const [index, entry] of entries.entries()) {
      for (const tag of tagsFor(entry, reviewTags?.get(index))) {
        const group = tagGroupKey(tag);
        if (group && !groups.has(group)) groups.set(group, tagGroupLabel(tag));
      }
    }
    return new Map([...groups].sort(([, left], [, right]) => left.localeCompare(right)));
  }, [entries, reviewTags]);
  const activeTag = tagGroups.has(tagFilter) ? tagFilter : "";
  const activeTags = browseControls ? checkedTags.filter((tag) => tagGroups.has(tag)) : activeTag ? [activeTag] : [];
  const artworkGrid = browseControls && display === "art";
  const matchesFilters = (value: EditableDeckEntry, index: number) =>
    visibleBoards.includes(value.board) &&
    activeTags.every((active) => tagsFor(value, reviewTags?.get(index)).some((tag) => tagGroupKey(tag) === active)) &&
    [value.name, tokenDetails.get(tokenOracle(value, rowArtwork?.get(index)) ?? "")?.card.type_line
      ?? details[value.name]?.type_line ?? "", ...tagsFor(value, reviewTags?.get(index)).map(tagGroupLabel)]
      .some((text) => text.toLocaleLowerCase().includes(search));
  const preferred = entries[selected];
  const entry = preferred && matchesFilters(preferred, selected) ? preferred : undefined;
  const sourceName = entry?.name.trim() ?? "";
  const tokenOracleId = entry ? tokenOracle(entry, rowArtwork?.get(selected)) : undefined;
  const printingIdentity = tokenOracleId ?? sourceName;
  const relatedToken = tokenOracleId ? tokenDetails.get(tokenOracleId) : undefined;
  const printingSearchName = onChange && !practiceCatalog ? sourceName : "";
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
    const timer = window.setTimeout(() => {
      void printingPages.load(pageKey, () => api.deckPrintings(
        printingSearchName, page, includeOtherLanguages, undefined, printingSet, tokenOracleId,
      )).then((data) => {
        if (!current) return;
        setLookup({ key: requestKey, data });
        if (!tokenOracleId && !cardDetails?.[sourceName]) setKnownDetails((known) => (
          known[sourceName] ? known : { ...known, [sourceName]: data }
        ));
      }).catch((caught) => {
        if (current) setLookup({ key: requestKey,
          error: caught instanceof Error ? caught.message : "Could not load printings." });
      });
    }, printingIntent === printingIdentity ? 0 : 140);
    return () => { current = false; window.clearTimeout(timer); };
  }, [printingSearchName, sourceName, page, includeOtherLanguages, printingSet, pageKey, requestKey, tokenOracleId,
    printingIntent, printingIdentity, cardDetails]);

  const listing = entries.map((value, index) => ({ value, index })).filter(({ value, index }) => matchesFilters(value, index));
  sortDeckRows(listing, sort, details, boardOrder, ({ value, index }) => tagsFor(value, reviewTags?.get(index))[0]);
  type Row = (typeof listing)[number];
  const flagged = listing.filter(({ index }) => rulesReviewRows?.has(index));
  const cardRows = listing.filter(({ value, index }) => value.board !== "tokens" && !rulesReviewRows?.has(index));
  const starts = workspace && sort === "type" && !groupTags ? sectionStarts(cardRows, details) : undefined;
  const tokenRows = listing.filter(({ value }) => value.board === "tokens");
  const tagRows = new Map<string, Row[]>();
  if (browseControls && groupTags) {
    for (const row of cardRows) {
      const keys = [...new Set(tagsFor(row.value, reviewTags?.get(row.index)).map(tagGroupKey).filter(Boolean))];
      for (const key of keys.length ? keys : [""]) {
        const group = tagRows.get(key);
        if (group) group.push(row);
        else tagRows.set(key, [row]);
      }
    }
  }
  const cardGroups: { key: string; tag?: string; rows: Row[] }[] = browseControls && groupTags
    ? [...tagGroups.keys(), ""].flatMap((key) => {
      const rows = tagRows.get(key);
      return rows?.length ? [{ key: "tag:" + key, tag: tagGroups.get(key) ?? "Untagged", rows }] : [];
    })
    : cardRows.length || (!flagged.length && !tokenRows.length) ? [{ key: "deck", tag: undefined, rows: cardRows }] : [];
  if (flagged.length) cardGroups.unshift({ key: "problems", tag: "Review these cards first", rows: flagged });
  const displayedGroups = tokenRows.length ? [...cardGroups, { key: "tokens", tag: "Tokens", rows: tokenRows }] : cardGroups;
  const keyboardGroup = displayedGroups.find(({ rows }) => rows.some(({ index }) => index === (entry ? selected : listing[0]?.index)));
  const counts = entries.reduce((byBoard, card) => {
    byBoard[card.board] += card.quantity;
    return byBoard;
  }, { commander: 0, mainboard: 0, sideboard: 0, companion: 0, maybeboard: 0, tokens: 0 });
  const printing = entry?.printing;
  const cid = entry ? (entry.board === "tokens" ? tokenOracleId
    : details[sourceName]?.cid ?? cardRefs[entry.name]) : undefined;
  const exactImage = entry && deckTileArt(entry, cid, "normal", false);
  const image = exactImage && !failedImages.includes(exactImage) ? exactImage : entry && deckTileArt(entry, cid, "normal");
  const selectedPosition = listing.findIndex(({ index }) => index === selected);
  const nearby = listing.slice(Math.max(0, selectedPosition - 2), Math.max(0, selectedPosition) + 4);
  useArtworkPreload(nearby.map(({ value, index }) =>
    customArts[index] ? undefined : deckTileArt(value, entryCardId(value, index), "normal", false)), "nearby");

  function entryCardId(value: EditableDeckEntry, index: number) {
    return value.board === "tokens" ? tokenOracle(value, rowArtwork?.get(index))
      : details[value.name]?.cid ?? cardRefs[value.name];
  }

  useEffect(() => {
    for (const { index } of nearby) {
      const source = index !== selected ? customArts[index] : undefined;
      if (source) artworkCache.warm(source);
    }
  }, [artworkCache, customArts, search, selected, sort, visibleBoards, checkedTags, tagFilter]);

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
    onChange?.(rows.filter((row) => !automaticTokens.includes(row)));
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
    setShowOverview(false);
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

  useLayoutEffect(() => {
    if (revealIndex.current === undefined || !entry || selected !== revealIndex.current) return;
    const row = entryList.current?.querySelector<HTMLButtonElement>(`[data-deck-entry="${selected}"]`);
    if (row) {
      row.scrollIntoView({ block: "nearest", inline: "nearest" });
      revealIndex.current = undefined;
    }
  }, [entry, selected, search, visibleBoards, sort]);

  function jumpTo(index: number) {
    const row = entryList.current?.querySelector<HTMLButtonElement>(`[data-deck-entry="${index}"]`);
    if (!row) return;
    select(index);
    row.focus({ preventScroll: true });
    row.scrollIntoView({ block: "start", inline: "nearest" });
  }

  function removeAt(index: number) {
    if (!savedEntries[index]) return;
    const after = savedEntries.filter((_, position) => position !== index);
    if (workspace) setRemoval({ index, card: savedEntries[index], after });
    onChange?.(after);
    if (selectedToken && selected !== index) return;
    const next = selected === index
      ? listing[selectedPosition + 1]?.index ?? listing[selectedPosition - 1]?.index ?? 0
      : selected;
    select(next);
    setSelectedIndex(next > index ? next - 1 : next);
    if (next === index) setSelectedToken(undefined);
    if (selected === index) {
      setOriginalPreview(false);
      setPrintingSet("");
    }
  }

  function locate(card: CatalogDeckCard, board: DeckBoard) {
    if (!workspace || quickCopies(deckFormat, board, card.type_line)) return -1;
    return duplicateIndex(savedEntries, card, board);
  }

  function addCatalogCard(card: CatalogDeckCard, section: DeckBoard) {
    onDiscover?.(card);
    const duplicate = locate(card, section);
    if (duplicate >= 0) {
      setQuery("");
      revealBoard(savedEntries[duplicate].board);
      setTagFilter("");
      setCheckedTags([]);
      revealIndex.current = duplicate;
      select(duplicate);
      entryList.current?.querySelector(`[data-deck-entry="${duplicate}"]`)?.scrollIntoView({ block: "nearest" });
      return;
    }
    const existing = savedEntries.findIndex((row) =>
      row.name === card.name && row.board === section && !row.printing && !row.tags.length);
    if (workspace) revealIndex.current = existing < 0 ? savedEntries.length : existing;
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

  function navigateCards(event: KeyboardEvent<HTMLElement>) {
    if (event.defaultPrevented || event.nativeEvent.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
    const target = event.target instanceof HTMLElement ? event.target : null;
    if (!target || target.closest("input, textarea, select, [contenteditable], dialog")) return;
    const key = event.key.toLowerCase();
    if (key === "/") {
      event.preventDefault();
      filterInput.current?.focus();
      return;
    }
    if (key === "a" && onChange) {
      event.currentTarget.querySelector<HTMLInputElement>("[data-deck-catalog-search]")?.focus();
      return;
    }
    if (onChange && (key === "p" || key === "q")) {
      const scope = event.currentTarget;
      const openControl = () => {
        if (key === "p") scope.querySelector<HTMLButtonElement>(".deck-gallery-open:not(:disabled)")?.click();
        else scope.querySelector<HTMLInputElement>("[data-deck-quantity]")?.focus();
      };
      if (overview && showOverview) {
        setShowOverview(false);
        window.requestAnimationFrame(openControl);
      } else openControl();
      return;
    }
    const row = target.closest<HTMLButtonElement>("[data-deck-entry]");
    if (!row) return;
    const rowIndex = Number(row.dataset.deckEntry);
    const named = savedEntries[rowIndex];
    if (onChange && named && !named.token_oracle_id && (key === "+" || key === "=" || key === "-")) {
      event.preventDefault();
      const quantity = Math.max(1, named.quantity + (key === "-" ? -1 : 1));
      if (quantity !== named.quantity) commitEntries(entries.map((value, index) => index === rowIndex ? { ...value, quantity } : value));
      return;
    }
    const buttons = Array.from(entryList.current?.querySelectorAll<HTMLButtonElement>("[data-deck-entry]") ?? []);
    const index = buttons.indexOf(row);
    const grid = row.closest("ol");
    const columns = artworkGrid && grid ? getComputedStyle(grid).gridTemplateColumns.trim().split(/\s+/).length : 1;
    const next = { ArrowDown: index + columns, ArrowUp: index - columns, ArrowRight: index + 1,
      ArrowLeft: index - 1, Home: 0, End: buttons.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const button = buttons[Math.max(0, Math.min(buttons.length - 1, next))];
    if (button?.dataset.deckEntry === undefined) return;
    select(Number(button.dataset.deckEntry));
    button.focus({ preventScroll: true });
    button.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  return <section className="visual-deck-editor wide" data-deck-view={workspace ? display : undefined} aria-label="Visual deck editor" onKeyDown={navigateCards}>
    {onChange && (onDiscover || practiceCatalog) &&
      <DeckCardSearch boards={boards} onAdd={addCatalogCard} inDeck={(card, board) => locate(card, board) >= 0} practiceCatalog={practiceCatalog} />}
    <header className="deck-editor-header">
      <div className="deck-editor-title">
        <h3>Deck editor</h3>
        <div className="deck-editor-heading-tools">
          <span className="deck-editor-total">{counts.commander + counts.mainboard} cards in deck</span>
          <details className="deck-keyboard-help">
            <summary>Keyboard controls</summary>
            <dl>
              <div><dt><kbd>↑</kbd> <kbd>↓</kbd> <kbd>←</kbd> <kbd>→</kbd></dt><dd>Choose a nearby card</dd></div>
              <div><dt><kbd>Home</kbd> <kbd>End</kbd></dt><dd>Jump to the first or last card</dd></div>
              <div><dt><kbd>/</kbd></dt><dd>Filter this deck</dd></div>
              {onChange && (practiceCatalog
                ? <div><dt><kbd>A</kbd></dt><dd>Find a card to add</dd></div>
                : <div><dt><kbd>A</kbd> / <kbd>P</kbd></dt><dd>Find a card to add / Browse printings</dd></div>)}
              {onChange && <div><dt><kbd>+</kbd> <kbd>−</kbd> <kbd>Q</kbd></dt><dd>Adjust copies or edit the quantity directly</dd></div>}
              {onChange && <div><dt><kbd>Enter</kbd> / <kbd>Esc</kbd></dt><dd>Choose the focused result / Close the dialog</dd></div>}
            </dl>
          </details>
        </div>
      </div>
      <ul className={"deck-board-counts" + (browseControls ? " deck-board-filters" : "")}
        aria-label={browseControls ? "Visible deck sections" : "Card counts by board"}>
        {boardOrder.map((section) => <li key={section}>{browseControls
          ? <button type="button" className="secondary-button" aria-pressed={visibleBoards.includes(section)}
            onClick={() => toggleBoard(section)}>{boards[section]} <strong>{counts[section]}</strong></button>
          : <>{boards[section]} <strong>{counts[section]}</strong></>}</li>)}
      </ul>
      <div className="deck-editor-controls">
        <label>{onChange || tagGroups.size ? "Filter cards, types, and tags" : "Filter cards and types"}<input ref={filterInput}
          type="search" value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => {
            if (event.key === "Escape" && query) { event.preventDefault(); setQuery(""); }
            if (event.key === "ArrowDown" && listing.length) {
              event.preventDefault();
              const first = entryList.current?.querySelector<HTMLButtonElement>("[data-deck-entry]");
              if (first?.dataset.deckEntry !== undefined) { select(Number(first.dataset.deckEntry)); first.focus(); }
            }
          }} /></label>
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
            <option value="type">{workspace ? "Card type, then mana value" : "Card type"}</option><option value="quantity">Most copies first</option>
          </>}
        </select></label>
        {onChange && !onDiscover && !practiceCatalog && <button type="button" onClick={() => {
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
          {workspace && <button type="button" className="secondary-button" aria-pressed={display === "compact"}
            onClick={() => setDisplay("compact")}>Compact</button>}
          <button type="button" className="secondary-button" aria-pressed={artworkGrid} onClick={() => setDisplay("art")}>Card grid</button>
        </div>
        {overview && <div className="deck-inspector-tabs" role="group" aria-label="Details panel">
          <button type="button" className="secondary-button" aria-pressed={!showOverview}
            onClick={() => setShowOverview(false)}>Selected card</button>
          <button type="button" className="secondary-button" aria-pressed={showOverview}
            onClick={() => setShowOverview(true)}>Deck overview</button>
        </div>}
        {tagGroups.size > 0 && <label className="deck-editor-group-tags"><input type="checkbox" checked={groupTags}
          onChange={(event) => setGroupTags(event.target.checked)} />Group by tags</label>}
        {starts && starts.size > 1 && <select className="deck-type-jump" aria-label="Jump to card type" value=""
          onChange={(event) => jumpTo(Number(event.currentTarget.value))}>
          <option value="" disabled>Jump to type</option>
          {[...starts].map(([index, section]) => <option key={index} value={index}>{section.title} ({section.copies})</option>)}
        </select>}
        {workspace && removal && removal.after === savedEntries && <span className="deck-removed" role="status">
          <span>Removed {removal.card.name}</span>
          <button type="button" className="link-button" onClick={() => {
            const restored = [...savedEntries];
            restored.splice(removal.index, 0, removal.card);
            onChange?.(restored);
            setRemoval(undefined);
            setSelectedIndex(removal.index);
            setSelectedToken(undefined);
            revealIndex.current = removal.index;
            setOriginalPreview(false);
            setPrintingSet("");
            setPage(1);
          }}>Undo</button>
        </span>}
      </div>}
    </header>
    <div className={"deck-editor-body" + (artworkGrid ? " deck-editor-art-browse" : "")}>
      <div ref={entryList} className="deck-editor-browse-list">
        {displayedGroups.map(({ key, tag, rows }) => <div className="deck-editor-card-group" key={key}>
          {tag && <h4>{tag}</h4>}
          <ol className={"deck-editor-list" + (artworkGrid ? " deck-editor-card-grid" : "")} aria-label={tag ?? "Deck entries"}>
        {rows.map(({ value, index }) => {
          const artwork = rowArtwork?.get(index);
          const oracle = tokenOracle(value, artwork);
          const token = oracle ? tokenDetails.get(oracle) : undefined;
          const cardId = value.board === "tokens" ? oracle
            : details[value.name]?.cid ?? cardRefs[value.name];
          const custom = customArts[index];
          const tags = tagsFor(value, reviewTags?.get(index));
          const section = starts?.get(index);
          const repeatable = quickCopies(deckFormat, value.board, details[value.name]?.type_line);
          const tileArt = artworkGrid || (workspace && display === "list") ? (custom ? deckTileArt(value, cardId, "normal") : gridArts[index]) : undefined;
          return <Fragment key={index}>
            {section && <li role="presentation" className="deck-type-divider">
              <h4><i aria-hidden="true" className={"ms ms-" + section.icon} />
                {section.title} <span>{section.copies}</span>
              </h4>
            </li>}
            <li data-rules-review={rulesReviewRows?.has(index) || undefined} data-leader={starts && (value.board === "commander" || value.board === "companion") || undefined} className={onDiscover && !value.token_oracle_id ? "workspace-deck-row" : undefined}>
            <button type="button" className="deck-editor-row" data-deck-entry={index}
              tabIndex={index === (entry ? selected : listing[0]?.index) && keyboardGroup?.key === key ? 0 : -1}
              aria-pressed={index === selected} onPointerEnter={event => {
                warmPreview(value, index);
                if (!browseControls || event.pointerType !== "mouse" || (artworkGrid && custom)) return;
                const { currentTarget, clientX, clientY } = event;
                const original = deckTileArt(value, cardId, "normal");
                if (!custom) rowHover.show(clientX, clientY, original);
                else void artworkCache.load(custom).then(art => {
                  if (currentTarget.matches(":hover")) rowHover.show(clientX, clientY, art.src);
                }).catch(() => {
                  if (currentTarget.matches(":hover")) rowHover.show(clientX, clientY, original);
                });
              }} onPointerMove={event => rowHover.move(event.clientX, event.clientY)} onPointerLeave={rowHover.hide}
              onFocus={() => warmPreview(value, index)} onClick={() => {
                select(index);
                if (overview && window.matchMedia("(max-width: 48rem)").matches) {
                  window.requestAnimationFrame(() => inspector.current?.focus());
                }
              }}>
              {(artworkGrid || (workspace && display === "list")) && <div className="deck-editor-tile-art" aria-hidden="true" data-custom-art={Boolean(custom) || undefined}>
                <DeckCardArtwork source={custom} label={value.name} cache={artworkCache} pending={artworkPending} lazy fallback={tileArt &&
                  <img key={tileArt} src={tileArt} alt="" loading="lazy" decoding="async"
                    onLoad={({ currentTarget }) => {
                      if (workspace && currentTarget.naturalHeight > currentTarget.naturalWidth) currentTarget.dataset.portrait = "true";
                    }} onError={(event) => {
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
                <small className="deck-row-description">{[boards[value.board], token?.card.type_line ?? details[value.name]?.type_line].filter(Boolean).join(" · ")}</small>
                {token && <small>{[token.faces?.map((face) => tokenFaceLabel(face, true)).join(" // "), "From " + token.sources.join(", ")].filter(Boolean).join(" · ")}</small>}
                {rulesReviewRows?.has(index) && <small className="deck-rules-status">Rules review needed</small>}
                {artwork?.selectedImagePath
                  ? artwork.selectedDisplayName && artwork.selectedDisplayName !== value.name && <small className="workspace-row-artwork-status">{artwork.selectedDisplayName}</small>
                  : artwork?.approved && <small className="workspace-row-artwork-status">Approved artwork available</small>}
                {tags.length > 0 && <span className="deck-row-tags">
                  {tags.map((tag) => <span key={tag} data-review-role={tag.startsWith("role:") || undefined}>{tagGroupLabel(tag)}</span>)}
                </span>}
              </span>
              {value.board !== "tokens" && details[value.name]?.mana_cost
                && <ManaText text={details[value.name].mana_cost} className="mana-cost" />}
            </button>
            {onChange && onDiscover && !value.token_oracle_id && <div className="workspace-row-actions">
              {!overview && artwork && onArtwork && <button type="button" className="secondary-button workspace-row-artwork"
                data-deck-artwork-oracle={artwork.oracle} aria-label={"Artwork for " + value.name} aria-controls={DECK_ARTWORK_PANEL} onClick={() => {
                  select(index);
                  onArtwork(artwork.oracle);
                }}>Artwork</button>}
              {rulesReviewRows?.has(index) && <button type="button" className="secondary-button deck-replace"
                aria-label={"Remove " + value.name + " and find a replacement"} onClick={(event) => {
                  const search = event.currentTarget.closest(".visual-deck-editor")?.querySelector<HTMLInputElement>("[data-deck-catalog-search]");
                  removeAt(index);
                  search?.focus();
                  search?.select();
                }}>Remove &amp; search</button>}
              <div className="workspace-row-quantity">
                <button type="button" className="secondary-button" aria-label={`Remove one ${value.name}`}
                  title={value.quantity === 1 ? "Remove " + value.name : "Remove one " + value.name}
                  onClick={() => value.quantity === 1 ? removeAt(index) : commitEntries(entries.map((row, position) =>
                    position === index ? { ...row, quantity: row.quantity - 1 } : row))}>{workspace && value.quantity === 1 ? "×" : "−"}</button>
                {repeatable && <button type="button" className="secondary-button" aria-label={`Add one ${value.name}`}
                  onClick={() => commitEntries(entries.map((row, position) =>
                    position === index ? { ...row, quantity: row.quantity + 1 } : row))}>+</button>}
              </div>
            </div>}
          </li></Fragment>;
        })}
        {rows.length === 0 && <li>{visibleBoards.includes("tokens") && related.pending
          ? "Finding tokens…" : "No cards match."}</li>}
          </ol>
        </div>)}
        {rowHover.preview}
        {displayedGroups.length === 0 && <p>No cards match.</p>}
        {visibleBoards.includes("tokens") && related.unavailable && <p>Couldn’t load related tokens.</p>}
        {visibleBoards.includes("tokens") && related.data.unresolved.length > 0
          && <p>Unresolved token variants: {related.data.unresolved.join(", ")}.</p>}
      </div>
      {overview && showOverview ? overview : <>
      {entry && <section ref={inspector} tabIndex={overview ? -1 : undefined} className="deck-entry-editor" aria-label="Selected card">
        {overview && <button className="deck-back-to-list quiet-button" type="button" onClick={() => {
          entryList.current?.querySelector<HTMLButtonElement>(`[data-deck-entry="${selected}"]`)?.focus();
        }}>Back to cards</button>}
        {!practiceCatalog && <div className="deck-editor-printing">
          <div className="deck-editor-art">
            <DeckCardArtwork source={originalPreview ? undefined : activeCustomArt} label={entry.name}
              pending={!originalPreview && artworkPending} cache={artworkCache} fallback={image && !failedImages.includes(image)
              ? <img key={image} src={image} alt={entry.name} onError={() => setFailedImages((failed) => [...failed.slice(-31), image])} />
              : <span>No card image available</span>} />
          </div>
          <div className="deck-printing-controls">
            {(!onChange || tokenOracleId) && <h4 className="deck-public-card-name">{entry.name}</h4>}
            {relatedToken && <div className="deck-token-details">
              <small>From {relatedToken.sources.join(", ")}</small>
              {relatedToken.faces?.map((face, index) => <div key={index}>
                {relatedToken.faces!.length > 1 && <strong>{face.name}</strong>}
                <span>{[face.type_line, tokenFaceLabel(face)].filter(Boolean).join(" · ")}</span>
                {face.oracle_text && <ManaText text={face.oracle_text} />}
              </div>)}
            </div>}
            {onChange && tokenOracleId && automaticTokens.includes(entry) &&
              <button type="button" className="secondary-button" onClick={() => change({})}>Add token to deck</button>}
            {onChange && tokenOracleId && !automaticTokens.includes(entry) && !activeArtworkRow &&
              <small>Save this token with the deck to manage custom artwork.</small>}
            {onArtwork && (tokenOracleId || overview) && activeArtworkRow && <button type="button" className="secondary-button"
              data-deck-artwork-oracle={activeArtworkRow.oracle}
              aria-label={tokenOracleId ? "Manage token artwork" : "Artwork for " + entry.name}
              onClick={() => onArtwork(activeArtworkRow.oracle)}>{tokenOracleId ? "Manage token artwork" : "Edit artwork"}</button>}
            {onChange && entry.board === "tokens" && !automaticTokens.includes(entry) && tokenOracleId &&
              <button type="button" className="link-button" onClick={() => removeAt(selected)}>Remove saved token</button>}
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
              onIntent={() => setPrintingIntent(printingIdentity)}
              custom={activeCustomArt ? <DeckCardArtwork source={activeCustomArt} label={entry.name} cache={artworkCache} /> : undefined}
              customName={activeArtworkRow?.selectedDisplayName}
              customActive={Boolean(activeCustomArt && !originalPreview)}
              alternates={onSelectArtwork && activeArtworkRow?.choices?.map(({ id, name, face, imagePath }) => ({
                id, name, artwork: <DeckCardArtwork source={{ privatePath: imagePath }} label={name} cache={artworkCache} lazy />,
                onChoose: async () => { await onSelectArtwork(activeArtworkRow.oracle, face, id); setOriginalPreview(false); },
              }))}
              onManageArtwork={activeArtworkRow && onArtwork ? () => onArtwork(activeArtworkRow.oracle) : undefined}
              onUseOriginal={activeArtworkRow?.selectedFace !== undefined && onSelectArtwork ? async () => {
                await onSelectArtwork(activeArtworkRow.oracle, activeArtworkRow.selectedFace!, null);
                setOriginalPreview(false);
              } : undefined}
              onPreviewArtwork={activeCustomArt ? () => setOriginalPreview(false) : undefined}
              onSelect={(printing) => { setOriginalPreview(true); change({ printing }); }} />
            </>}
          </div>
        </div>}
        {onChange && !tokenOracleId && <>
        <div className="deck-entry-fields">
          <label>Card name<input value={entry.name} required onChange={(event) => {
            setPage(1);
            change({ name: event.target.value, printing: undefined });
          }} /></label>
          <label>Quantity<input data-deck-quantity type="number" min={1} step={1} required value={entry.quantity}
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
        {onSuggestReplacement && entry.board === "mainboard" && <button type="button" className="secondary-button"
          onClick={() => onSuggestReplacement(selected, entry.name)}>Suggest replacement</button>}
        <button type="button" className="secondary-button" onClick={() => removeAt(selected)}>Remove card</button>
        </>}
      </section>}
      {!entry && listing.length > 0 && <div className="deck-entry-editor" role="status">
        {onChange ? "Select a visible card to edit." : "Select a card to view its printing."}
      </div>}
      </>}
    </div>
  </section>;
}
