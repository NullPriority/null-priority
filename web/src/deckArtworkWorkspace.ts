import type { StudioFocus } from "./ArtworkDraftAdjustments";
import type { ArtworkGenerationStatus } from "./artworkGeneration";
import { request, type ArtworkCarrySelection, type DeckBoard, type DeckPrinting } from "./api";

export type Face = { oracle: string; face: number };
export type ArtworkKind = "illustration" | "full_card";
export type ArtworkCard = {
  oracle: string; name: string; faces: string[]; entry_indices?: number[];
  commander?: boolean; printing?: DeckPrinting; type_lines?: string[]; layout_names?: string[];
  boards?: DeckBoard[]; mana_value?: number; shared_print?: boolean;
  copy_count?: number;
};
export type Candidate = Face & ArtworkGenerationStatus & {
  image_sha256?: string;
  typography_outdated?: boolean;
  copy_number?: number;
  id: string; origin: "import" | "generation" | "batch" | "feedback" | "adjustment";
  attempt: number; approved: boolean | number; kind?: ArtworkKind; display_name?: string | null;
  layered?: boolean;
  editable_layers?: boolean;
  studio_focus?: StudioFocus;
  overart_blank?: boolean;
  overart_source?: "printing" | "cropped";
  overart_bleed?: boolean;
  is_selected?: boolean;
};
type RevisionFace = Face & { display_name?: string; image_key?: string };
export type ArtworkRevision = { id: string; name: string; faces: RevisionFace[];
  copy_faces?: (RevisionFace & { copy_number: number })[] };
type ArtworkPublication = { deck_public: boolean; shared_revision: string | null };
export type ArtworkWorkspace = {
  printing_recipes?: { briefs: string[]; keys: Record<string, number> };
  deck_revision: string; theme: string; reference: string; cards: ArtworkCard[]; generation_available: boolean;
  unresolved_tokens?: string[];
  previous_selection?: string;
  editing_available?: boolean; style_analysis_available?: boolean;
  full_card_editing_available?: boolean;
  overart_editing_available?: boolean;
  generation_provider?: "codex" | "openai";
  full_card_verification_available: boolean;
  full_card_generation_available?: boolean;
  manual_card_generation_available?: boolean;
  parallel_artwork_limit?: number | null;
  full_card_printing_reference_available?: boolean;
  candidates: Candidate[]; revisions: ArtworkRevision[]; selected_revision: string | null;
  publication: ArtworkPublication;
};
export type DeckArtworkRow = {
  oracle: string; name: string; entryIndices?: number[]; selectedDisplayName?: string; selectedImagePath?: string; approved: boolean;
  selectedFace?: number;
  choices?: { id: string; face: number; name: string; imagePath: string }[];
};
export type DeckArtworkRows = {
  deckId: string; cards: DeckArtworkRow[];
  selection?: ArtworkCarrySelection & { name: string };
  deckRevision?: string;
};
export const DECK_ARTWORK_PANEL = "deck-workspace-artwork";
export function artworkPath(deckId: string): string {
  return "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/artwork";
}

export function rowArtwork(deckId: string, data: ArtworkWorkspace): DeckArtworkRows {
  const selected = data.revisions.find((row) => row.id === data.selected_revision);
  const selectedFaces = new Map<string, ArtworkRevision["faces"][number]>();
  for (const face of selected?.faces ?? []) {
    const earlier = selectedFaces.get(face.oracle);
    if (!earlier || face.face < earlier.face) selectedFaces.set(face.oracle, face);
  }
  const approved = new Map<string, NonNullable<DeckArtworkRow["choices"]>>();
  const path = artworkPath(deckId);
  for (const row of data.candidates) {
    if (!row.approved || row.status !== "ready" || row.overart_blank || row.is_selected) continue;
    const choices = approved.get(row.oracle) ?? [];
    choices.push({ id: row.id, face: row.face, name: row.display_name ?? "Custom artwork",
      imagePath: path + "/candidates/" + row.id + "/image" });
    approved.set(row.oracle, choices);
  }
  return {
    deckId, deckRevision: data.deck_revision,
    cards: data.cards.map(({ oracle, name, entry_indices }) => ({
      oracle, name, entryIndices: entry_indices, approved: approved.has(oracle),
      choices: approved.get(oracle)?.filter((choice) => choice.face === (selectedFaces.get(oracle)?.face ?? 0)),
      selectedDisplayName: selectedFaces.get(oracle)?.display_name,
      selectedFace: selectedFaces.get(oracle)?.face,
      selectedImagePath: selected && selectedFaces.has(oracle)
        ? artworkPath(deckId) + selectedImage(selected.id, oracle, selectedFaces.get(oracle)!.face) : undefined,
    })),
    selection: selected ? { deck_revision: data.deck_revision, artwork_revision: selected.id, name: selected.name } : undefined,
  };
}

export async function selectDeckArtworkFace(rows: DeckArtworkRows, oracle: string, face: number, candidate: string | null) {
  await request(artworkPath(rows.deckId) + "/selection/face", { method: "PUT", body: JSON.stringify({
    deck_revision: rows.deckRevision, source: rows.selection?.artwork_revision ?? null, candidate, oracle, face,
  }) });
  const data = await request<ArtworkWorkspace>(artworkPath(rows.deckId), { cache: "no-store" });
  return rowArtwork(rows.deckId, data);
}

export async function readDeckArtworkRows(deckId: string, signal: AbortSignal): Promise<DeckArtworkRows> {
  const data = await request<ArtworkWorkspace>(artworkPath(deckId), { signal });
  return rowArtwork(deckId, data);
}

export function selectedImage(revision: string, oracle: string, face: number, copyNumber?: number): string {
  const image = "/revisions/" + revision + "/faces/" + oracle + "/" + face + "/image";
  return copyNumber === undefined ? image : image + "?copy_number=" + copyNumber;
}
