import type { CatalogDeckCard, DeckBoard, DeckCardSummary, EditableDeckEntry } from "./api";

export type SortOrder = "list" | "name" | "name-desc" | "board" | "mana" | "mana-desc" | "type" | "quantity" | "tag";
export type DeckRow = { value: EditableDeckEntry; index: number };

const types = [
  ["Creature", "Creatures"], ["Planeswalker", "Planeswalkers"], ["Battle", "Battles"],
  ["Instant", "Instants"], ["Sorcery", "Sorceries"], ["Artifact", "Artifacts"],
  ["Enchantment", "Enchantments"], ["Land", "Lands"],
] as const;
type Section = { title: string; icon: string; order: number };
const other: Section = { title: "Other cards", icon: "multiple", order: types.length };
const sections = new Map<string, Section>(types.map(([kind, title], order) =>
  [kind, { title, icon: kind.toLowerCase(), order }]));
const leader: Section = { title: "Commander", icon: "commander", order: -1 };
const companion: Section = { title: "Companion", icon: "creature", order: -.5 };

// Count each row once. Use the front face of modal cards, keep artifact
// creatures with creatures and group lands like Urza's Saga with lands.
export function deckSection(row: EditableDeckEntry, card?: DeckCardSummary): Section {
  return sectionFor(row.board, card?.type_line);
}

function sectionFor(board: DeckBoard, typeLine?: string): Section {
  if (board === "commander") return leader;
  if (board === "companion") return companion;
  const words = typeLine?.split(/—|\/\//, 1)[0].trim().split(/\s+/) ?? [];
  if (words.includes("Land")) return sections.get("Land")!;
  for (const [kind] of types) if (words.includes(kind)) return sections.get(kind)!;
  return other;
}

const naturalName = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
type OrderedCard = { board: DeckBoard; name: string };

export function compareDeckCards(a: OrderedCard, b: OrderedCard, aType?: string, bType?: string) {
  const rank = (card: OrderedCard, type?: string) =>
    card.board === "tokens" ? types.length + 1 : sectionFor(card.board, type).order;
  return rank(a, aType) - rank(b, bType) || naturalName.compare(a.name, b.name);
}

export function orderedDeckRows(entries: EditableDeckEntry[], details: Record<string, DeckCardSummary>) {
  return entries.map((value, index) => ({ value, index })).sort((a, b) =>
    compareDeckCards(a.value, b.value, details[a.value.name]?.type_line, details[b.value.name]?.type_line));
}

export function sortDeckRows(rows: DeckRow[], order: SortOrder, details: Record<string, DeckCardSummary>,
  boards: readonly DeckBoard[], firstTag: (row: DeckRow) => string | undefined) {
  const mana = ({ value }: DeckRow, sign = 1) => {
    const n = details[value.name]?.mana_value;
    return Number.isFinite(n) ? sign * n : Infinity;
  };
  const name = (a: DeckRow, b: DeckRow) => a.value.name.localeCompare(b.value.name);
  // Only reorder this presentation array. Artwork, advice and edit events
  // keep the original index from the draft, including duplicate printings.
  return rows.sort((a, b) => {
    const tokens = Number(a.value.board === "tokens") - Number(b.value.board === "tokens");
    if (tokens) return tokens;
    switch (order) {
      case "list": return a.index - b.index;
      case "type": return compareDeckCards(a.value, b.value, details[a.value.name]?.type_line, details[b.value.name]?.type_line);
      case "name": return name(a, b);
      case "name-desc": return name(b, a);
      case "board": return boards.indexOf(a.value.board) - boards.indexOf(b.value.board) || name(a, b);
      case "quantity": return b.value.quantity - a.value.quantity || name(a, b);
      case "mana": return mana(a) - mana(b) || name(a, b);
      case "mana-desc": return mana(a, -1) - mana(b, -1) || name(a, b);
      case "tag": return (firstTag(a) ?? "\uffff").localeCompare(firstTag(b) ?? "\uffff") || name(a, b);
    }
  });
}

export function sectionStarts(rows: DeckRow[], details: Record<string, DeckCardSummary>) {
  const starts = new Map<number, Section & { copies: number }>();
  let current: (Section & { copies: number }) | undefined;
  for (const { index, value } of rows) {
    const section = deckSection(value, details[value.name]);
    if (section.title !== current?.title) {
      current = { ...section, copies: 0 };
      starts.set(index, current);
    }
    current.copies += value.quantity;
  }
  return starts;
}

export function quickCopies(format: string | undefined, board: DeckBoard, type?: string) {
  if (format !== "commander") return true;
  return board !== "commander" && board !== "companion" && /\bBasic\b.*\bLand\b/.test(type?.split(/—|\/\//, 1)[0] ?? "");
}

export function duplicateIndex(entries: EditableDeckEntry[], card: CatalogDeckCard, board: DeckBoard) {
  const name = card.name.trim().toLowerCase();
  const inDeck = (b: DeckBoard) => b === "mainboard" || b === "commander";
  return entries.findIndex(item => (item.board === board || (inDeck(board) && inDeck(item.board)))
    && item.name.trim().toLowerCase() === name);
}
