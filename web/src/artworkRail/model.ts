import type { ArtworkFace } from "../ArtworkCardFace";
import type { RecipeSourcePrinting, Run, SaveArtworkIngredient } from "../ArtworkRecipeShelf";
import type { DeckBoard, DeckPrinting } from "../api";
import type { ArtworkCrop, ArtworkFrameSpec } from "../artwork-frame";
import type { ArtworkGenerationStatus } from "../artworkGeneration";
import type { ArtworkPixels } from "../artworkPreview";
import type { ArtworkRecipe, RecipeIngredient } from "../artworkTemplates";
import { deckBoardLabels } from "../DeckEditor";
import { selectedImage, type ArtworkCard, type Candidate, type ArtworkRevision, type ArtworkWorkspace } from "../deckArtworkWorkspace";
import { compareDeckCards } from "../deckReviewLayout";
import { readStorageJson } from "../storageUtils.ts";

export const boardOrder = Object.keys(deckBoardLabels) as DeckBoard[];
export const deckCardTypes = ["Artifact", "Battle", "Creature", "Enchantment", "Instant", "Land", "Planeswalker", "Sorcery", "Token"];

export type CardOrder = "default" | "board" | "type" | "list" | "mana" | "mana-desc" | "name" | "name-desc";
export type WorkFace = { key: string; base: string; number?: number; oracle: string; index: number; name: string; card: ArtworkCard; types: string[]; boards: DeckBoard[] };
export type JobState = ArtworkGenerationStatus["status"] | "submitting";
export type Job = {
  id: string; started: number; status: JobState; failure?: string; warning?: boolean; applied?: boolean;
  phase?: ArtworkGenerationStatus["queue_state"]; renderStarted?: number; editSource?: string;
};
export type CardWork = { preferredDraft?: { id: string; latest: string }; split?: boolean; selectedCopy?: number; recipe?: ArtworkRecipe; preset?: string; job?: Job; basePrinting?: DeckPrinting };
export type LocalWork = { selected: string; height: number; cards: Record<string, CardWork> };
export type Portrait = ArtworkPixels & {
  card: ArtworkFace; image_sha256: string; recipe_sha256?: string; recipe_brief?: string;
  frame?: ArtworkFrameSpec; crop?: ArtworkCrop;
};
export type AppliedPreview = { key: string; revision: string; url: string; portrait: Portrait; refreshing: boolean };
export type BulkPreview = { revision: string; candidates: Map<string, string>; refreshing: boolean };
export type Correction = { tile: string; oracle: string; face: number; url: string; candidate?: string; revision?: string; text: string };
export type AppliedDraft = { copy_number?: number; candidate: string; oracle: string; face: number };
export type BulkArtworkResult = { revision: string | null; applied: AppliedDraft[]; manual_review: number; overridden_review: number };
export type QueueFace = { copy_number?: number; oracle: string; face: number };
export type GenerationPlan = { missingOnly: boolean; brief: string; name: string; waiting: QueueFace[]; names: string[]; sources: RecipeSourcePrinting[]; skipped: number };
export type ReuseState = { key: string; brief: string; from: string; preset?: string };
export type ArtworkRailWorkbenchProps = {
  typographyVersion?: number; onTypographySaved: () => void;
  path: string; workspace: ArtworkWorkspace; focusedOracle?: string; ingredients: RecipeIngredient[];
  saveIngredient: SaveArtworkIngredient;
  refresh: () => Promise<void>; onUnsaved: (count: number) => void; onRecipe: (brief: string, name: string, oracle?: string) => void;
  onAdvanced: (oracle: string, face: number, candidate?: string, recipe?: ArtworkRecipe) => void;
  onGenerateAll: (brief: string, name: string, sourcePrintings: RecipeSourcePrinting[], faces: QueueFace[], missingOnly: boolean) => Promise<void>;
  queue: Run | null;
  onStop: () => void;
  deckRunUnavailable?: boolean;
  deckRunProblem?: string;
  deckRunDraft?: { copy_number?: number; oracle: string; face: number; candidate: string };
  onDeckRunDraftOpened: () => void;
};

export function slot(base: string, number?: number) {
  return number ? base + "/" + number : base;
}

export function destination(row: QueueFace) {
  return slot(row.oracle + "/" + row.face, row.copy_number);
}

export function faceTag(face: WorkFace) {
  return face.card.shared_print ? slot(face.oracle + "/0", face.number) : face.key;
}

export function tileTitle(face: WorkFace) {
  const name = face.card.shared_print ? face.card.name : face.name;
  return face.number ? name + " · Copy " + face.number : name;
}

export function orderFaces(left: WorkFace, right: WorkFace, order: CardOrder): number {
  const name = left.name.localeCompare(right.name);
  const mana = (left.card.mana_value ?? Infinity) - (right.card.mana_value ?? Infinity);
  const type = (left.types[0] ?? "").localeCompare(right.types[0] ?? "");
  if (order === "list") return 0;
  if (order === "name" || order === "name-desc") return order === "name" ? name : -name;
  if (order === "mana" || order === "mana-desc") {
    if (left.card.mana_value === undefined || right.card.mana_value === undefined) return mana || name;
    return (order === "mana" ? mana : -mana) || name;
  }
  if (order === "board") {
    const rank = (face: WorkFace) => face.boards.length ? boardOrder.indexOf(face.boards[0]) : boardOrder.length;
    return rank(left) - rank(right) || type || mana || name;
  }
  // Keep alternate faces and numbered copies together under the front face.
  return compareDeckCards(
    { board: left.boards[0] ?? "mainboard", name: left.card.name },
    { board: right.boards[0] ?? "mainboard", name: right.card.name },
    left.card.type_lines?.[0], right.card.type_lines?.[0],
  );
}

export function loadWork(storageKey: string, first: string): LocalWork | undefined {
  const parsed = readStorageJson<Partial<LocalWork> | null>(storageKey, null);
  if (parsed?.cards && typeof parsed.cards === "object") {
    return { selected: first || parsed.selected || "", height: Math.max(145, Math.min(310, Number(parsed.height) || 218)), cards: parsed.cards };
  }
  return undefined;
}

export function isPending(job?: Job): boolean {
  return job?.status === "pending" || job?.status === "submitting";
}

export function updateJob(job: Job, next: ArtworkGenerationStatus): Job {
  return {
    ...job, status: next.status, failure: next.failure, warning: next.text_check_warning,
    phase: next.queue_state ?? job.phase,
    started: next.queued_at === undefined ? job.started : next.queued_at * 1000,
    renderStarted: next.started_at === undefined ? job.renderStarted : next.started_at * 1000,
  };
}

export function currentArtwork(revision: ArtworkRevision | undefined, face: WorkFace | undefined) {
  if (!revision || !face) return undefined;
  return revision.faces.find(row => row.oracle === face.oracle && row.face === face.index)
    ?? (face.card.shared_print ? revision.faces.find(row => row.oracle === face.oracle) : undefined);
}

export function currentArtworkPath(path: string, revision: ArtworkRevision | undefined, face: WorkFace | undefined) {
  const selected = currentArtwork(revision, face);
  return revision && selected ? path + selectedImage(revision.id, selected.oracle, selected.face) : undefined;
}

export function copyArtwork(revision: ArtworkRevision | undefined, face: WorkFace | undefined) {
  if (!face) return [];
  return revision?.copy_faces?.filter(row => row.oracle === face.oracle && (face.card.shared_print || row.face === face.index)) ?? [];
}

// A queue result is historical. After discard, only current workspace assets and live jobs count.
export function coveredArtwork(cards: ArtworkCard[], candidates: Candidate[], revision?: ArtworkRevision) {
  const shared = new Set(cards.filter(card => card.shared_print).map(card => card.oracle));
  const covered = new Set<string>();
  function add(row: QueueFace) {
    const base = row.oracle + "/" + (shared.has(row.oracle) ? 0 : row.face);
    covered.add(slot(base, row.copy_number));
  }
  revision?.faces.forEach(add);
  revision?.copy_faces?.forEach(add);
  for (const row of candidates) {
    if (row.status === "pending" || row.approved || row.is_selected || row.editable_draft ||
        (row.status === "ready" && row.kind === "full_card" && !row.overart_blank && !row.overart_source)) add(row);
  }
  return covered;
}
