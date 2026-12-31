import type { DeckBoard, DeckPrintingPage, DeckTokenResult, EditableDeckEntry } from "../api";
import { cardImageUrl } from "../cardSurface/cardSurfaceArtwork.ts";
import { catalogCache } from "../catalogCache.ts";
import type { DeckArtworkRow } from "../deckArtworkWorkspace";

export const deckBoardLabels: Record<DeckBoard, string> = {
  commander: "Commander", mainboard: "Mainboard", sideboard: "Sideboard",
  companion: "Companion", maybeboard: "Maybeboard", tokens: "Tokens",
};
export const boards = deckBoardLabels;
export const boardOrder = Object.keys(boards) as DeckBoard[];
export const defaultVisibleBoards: readonly DeckBoard[] = ["commander", "mainboard", "tokens"];
export const tagPresets = ["Ramp", "Interaction", "Draw"] as const;
export type PrintingResult = { key: string; data?: DeckPrintingPage; error?: string };
export const printingPages = catalogCache<DeckPrintingPage>(96);

export function deckEditorText(entries: EditableDeckEntry[], { moxfield = false } = {}): string {
  return Object.entries(boards).flatMap(([board, title]) => {
    const matching = entries.filter((entry) => entry.board === board);
    if (moxfield) matching.sort((left, right) => left.name.localeCompare(right.name));
    const lines = matching.map(({ quantity, name, printing, tags }) => {
      const edition = printing?.set_code && printing.collector_number ? ` (${printing.set_code}) ${printing.collector_number}` : "";
      const treatment = printing?.finish?.toLowerCase();
      const finish = treatment === "foil" ? " *F*" : treatment === "etched" ? " *E*" : "";
      const commander = moxfield && board === "commander";
      const suffix = (commander ? [] : tags).map((tag) => tag.trim().replace(/\s+/g, "-")).filter(Boolean)
        .map((tag) => ` #${tag.replace(/^#/, "")}`).join("");
      return `${quantity} ${name}${edition}${finish}${commander ? " *CMDR*" : ""}${suffix}`;
    });
    return lines.length ? [`${title}:\n${lines.join("\n")}`] : [];
  }).join("\n\n");
}

export function tagsFor(entry: EditableDeckEntry, assigned?: readonly string[]) {
  return [...new Set([...entry.tags, ...(assigned ?? [])].map((tag) => tag.trim()).filter(Boolean))];
}

export function tagGroupLabel(tag: string) {
  return tag.trim().replace(/^#/, "").trim().replace(/^role:(.+)$/, (_, role: string) =>
    role.replaceAll("-", " ").replace(/^./, (first) => first.toUpperCase()));
}

export function tagGroupKey(tag: string) {
  return tagGroupLabel(tag).toLocaleLowerCase();
}

export function deckTileArt(entry: EditableDeckEntry, cid: string | undefined, size = "art_crop", allowDefault = true) {
  return cid ? cardImageUrl({ n: entry.name, cid, printing: entry.printing ?? {} }, size, 0, { allowDefault }) : undefined;
}

export const emptyTokens: DeckTokenResult = { tokens: [], unresolved: [] };
export const relatedTokens = catalogCache<DeckTokenResult>(32);

export function savedRowIdentity({ name, board, printing, token_oracle_id }: EditableDeckEntry): string {
  const exactPrinting = printing?.scryfall_id
    ? [printing.scryfall_id, printing.finish]
    : [printing?.set_code, printing?.collector_number, printing?.language, printing?.finish, printing?.provider_id];
  return JSON.stringify([token_oracle_id ?? name.trim().toLowerCase(), board, exactPrinting]);
}

export function restoreSelectedRow(key: string | undefined, rows: EditableDeckEntry[]): number | undefined {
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

export function tokenOracle(entry: EditableDeckEntry, artwork?: DeckArtworkRow): string | undefined {
  return entry.board === "tokens" ? artwork?.oracle ?? entry.token_oracle_id : undefined;
}
