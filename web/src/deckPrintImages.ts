import { api, request, type DeckCardSummary, type EditableDeckEntry } from "./api";
import { orderedDeckRows } from "./deckReviewLayout";
import { cardImageUrl } from "./CardSurface";
import type { SharedArtworkFace } from "./DeckCardArtwork";
import { artworkPath, selectedImage, type ArtworkWorkspace } from "./deckArtworkWorkspace";
import type { PrintCard, PrintImage } from "./deckPrintPdf";
import { fetchSameOriginBlob } from "./fetchSameOriginBlob";

export type PrintArtworkScope = { deckId: string; kind: "owned" | "public"; exactEntries?: boolean };
type Source = { url: string; owned: boolean };
type Front = { entry: EditableDeckEntry; cid?: string; custom?: Source };

async function imageBytes(blob: Blob): Promise<PrintImage> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  if (bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47) {
    return { bytes, type: "image/png" };
  }
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return { bytes, type: "image/jpeg" };
  throw new Error("Use a PNG or JPEG image.");
}

export async function validatePrintBack(file: File): Promise<PrintImage> {
  if (file.size > 5 * 1024 * 1024) throw new Error("Choose a PNG or JPEG up to 5 MiB.");
  const source = await imageBytes(file);
  const image = await createImageBitmap(file);
  try {
    if (image.width < 100 || image.height < 100 || image.width * image.height > 8_000_000) {
      throw new Error("Choose a card back between 100 × 100 pixels and 8 megapixels.");
    }
  } finally {
    image.close();
  }
  return source;
}

async function exactOriginal(front: Front, signal: AbortSignal): Promise<PrintImage> {
  const { entry } = front;
  const cid = entry.token_oracle_id ?? front.cid ?? (await api.deckPrintings(entry.name, 1, false, signal)).cid;
  const token = entry.board === "tokens" && !entry.token_oracle_id;
  const url = cardImageUrl({ n: entry.name, cid, tok: token ? 1 : 0, printing: entry.printing ?? null }, "png", 0,
    { allowDefault: entry.board !== "tokens" || !entry.printing });
  if (!url) throw new Error("No printable card image was found.");
  return readPrintRaster(url, signal);
}

async function readPrintRaster(url: string, signal: AbortSignal): Promise<PrintImage> {
  const target = new URL(url, window.location.origin);
  if (target.origin !== window.location.origin) throw new Error("The card image must come from this app.");
  return imageBytes(await fetchSameOriginBlob(target, {
    credentials: "same-origin",
    signal,
    errorMessage: "The full-size image could not be loaded.",
  }));
}

async function readOwned(source: Source, signal: AbortSignal): Promise<PrintImage | undefined> {
  const image = await request<{ png?: string; card?: { artwork_kind?: string } }>(source.url, { signal });
  if (image.card?.artwork_kind !== "full_card") return undefined;
  if (!image.png) throw new Error("The selected artwork has no full PNG.");
  return { bytes: Uint8Array.from(atob(image.png), (character) => character.charCodeAt(0)), type: "image/png" };
}

async function customSources(
  scope: PrintArtworkScope | undefined, entries: EditableDeckEntry[], details: Record<string, DeckCardSummary>,
  signal: AbortSignal, storedLength: number,
): Promise<(index: number, copy: number) => Source | undefined> {
  if (!scope) return () => undefined;
  if (scope.kind === "public") {
    const { faces } = await request<{ faces: SharedArtworkFace[] }>(
      "/api/v1/public/decks/" + encodeURIComponent(scope.deckId) + "/artwork", { signal, cache: "no-store" },
    );
    const full = faces.filter(({ face, card }) => face === 0 && card?.artwork_kind === "full_card");
    const byName = new Map(full.map((face) => [face.name, face.image_url]));
    const byOracle = new Map(full.map((face) => [face.oracle, face.image_url]));
    return (index) => {
      const entry = entries[index];
      const url = entry.token_oracle_id ? byOracle.get(entry.token_oracle_id) : byName.get(entry.name);
      return url ? { url, owned: false } : undefined;
    };
  }

  const path = artworkPath(scope.deckId);
  const data = await request<ArtworkWorkspace>(path, { signal, cache: "no-store" });
  const revision = data.revisions.find(({ id }) => id === data.selected_revision);
  if (!revision) return () => undefined;
  const byIndex = new Map(data.cards.flatMap((card) => (card.entry_indices ?? []).map((i) => [i, card] as const)));
  const byName = new Map(data.cards.map((card) => [card.name, card]));
  const byOracle = new Map(data.cards.map((card) => [card.oracle, card]));
  const fronts = new Set(revision.faces.filter(({ face }) => face === 0).map(({ oracle }) => oracle));
  const copies = new Set((revision.copy_faces ?? []).filter(({ face }) => face === 0)
    .map(({ oracle, copy_number }) => oracle + "/" + copy_number));
  const previous = new Map<string, number>();
  const rows = entries.map((entry, index) => {
    if (entry.board === "tokens" && index < storedLength) return undefined;
    const cid = details[entry.name]?.cid;
    const original = scope.exactEntries ? byIndex.get(index) : undefined;
    const matches = cid ? data.cards.filter(({ oracle }) => oracle.startsWith(cid)) : [];
    const card = entry.token_oracle_id ? byOracle.get(entry.token_oracle_id)
      : original ?? byName.get(entry.name) ?? (matches.length === 1 ? matches[0] : undefined);
    if (!card) return undefined;
    const start = previous.get(card.oracle) ?? 0;
    previous.set(card.oracle, start + entry.quantity);
    return { oracle: card.oracle, start };
  });
  return (index, copy) => {
    const row = rows[index];
    if (!row) return undefined;
    const copyNumber = row.start + copy + 1;
    const personalized = copies.has(row.oracle + "/" + copyNumber);
    return personalized || fronts.has(row.oracle)
      ? { url: path + selectedImage(revision.id, row.oracle, 0, personalized ? copyNumber : undefined), owned: true }
      : undefined;
  };
}

export async function preparePrintImages({
  entries, details, artwork, extras, maybeboard, tokens = [], maxCards, signal,
}: {
  entries: EditableDeckEntry[]; details: Record<string, DeckCardSummary>; artwork?: PrintArtworkScope;
  extras: boolean; maybeboard: boolean; tokens?: EditableDeckEntry[]; maxCards?: number; signal: AbortSignal;
}) {
  const all = [...entries, ...tokens];
  const custom = await customSources(artwork, all, details, signal, entries.length);
  const fronts = new Map<string, Front>();
  const cards: PrintCard[] = [];
  const partialArtwork = new Set<string>();
  // Compute copy offsets in saved order. Only reorder the print sequence,
  // before limiting a first-sheet preview or paginating a manual print job.
  for (const { index, value: entry } of orderedDeckRows(all, details)) {
    if ((!maybeboard && entry.board === "maybeboard") || (!extras && entry.board === "sideboard")
        || entry.board === "companion" || (index < entries.length && entry.board === "tokens")) continue;
    if (!Number.isSafeInteger(entry.quantity) || entry.quantity < 1) throw new Error("Each card needs a valid quantity.");
    for (let copy = 0; copy < entry.quantity && (maxCards === undefined || cards.length < maxCards); copy++) {
      if (cards.length >= 500) throw new Error("Export up to 500 cards at once.");
      const source = custom(index, copy);
      const cid = details[entry.name]?.cid;
      const key = JSON.stringify([source?.url, cid, entry.name, entry.token_oracle_id, entry.printing]);
      fronts.set(key, { entry, cid, custom: source });
      cards.push({ name: entry.name, imageKey: key });
    }
  }

  async function read(key: string): Promise<PrintImage> {
    const front = fronts.get(key);
    if (!front) throw new Error("The card is no longer in the print list.");
    if (front.custom?.owned) {
      const full = await readOwned(front.custom, signal);
      if (full) return full;
      partialArtwork.add(front.entry.name);
    } else if (front.custom) {
      return readPrintRaster(front.custom.url, signal);
    }
    return exactOriginal(front, signal);
  }

  return { cards, read, partialArtwork };
}
