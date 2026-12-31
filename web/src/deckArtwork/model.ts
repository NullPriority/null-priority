import type { ArtworkFace } from "../ArtworkCardFace";
import type { ArtworkFrameSpec } from "../artwork-frame";
import type { ArtworkGenerationStatus } from "../artworkGeneration";
import type { ArtworkKind, ArtworkWorkspace, Face } from "../deckArtworkWorkspace";

export type ArtworkInput = ArtworkKind | "yugioh_overart";
export type ArtworkEdit = ArtworkKind | "text_free_backing" | "yugioh_overart_blank";
export type GenerationState = ArtworkGenerationStatus;

export const generationErrors: Record<string, string> = {
  original_printing_unavailable: "The original printing could not be loaded. Retry or turn off the printing reference and generate again.",
  text_check_failed: "The complete card failed its layout or text check. Retry the candidate or adjust its art direction.",
  portrait_out_of_ratio: "The renderer could not produce a 63 × 88 mm card. Try generating a new draft.",
  text_check_unavailable: "The local text check is busy. Retry the candidate shortly.",
  layer_proof_failed: "The layered draft stopped. Check the saved proofs or retry with fewer overlapping effects.",
  generation_timeout: "Codex exceeded the complete-card time limit. You can retry this candidate.",
  generation_interrupted: "The previous generation was interrupted. You can retry this candidate.",
};

export type Preview = Face & {
  key: number;
  card: ArtworkFace;
  src: string;
  candidate?: string;
  hash?: string;
  selectedRevision?: string;
  frame?: ArtworkFrameSpec;
};

export type PreviewRequest = Face & {
  name: string | undefined;
  candidate?: string;
  selectedRevision?: string;
  signal?: AbortSignal;
};

export type PortraitPrompt = { prompt: string };

export type ArtworkBatch = {
  id: string;
  theme: string;
  reference: string;
  provider: string;
  active: boolean;
  stopping: boolean;
  started: boolean;
  cancelled: boolean;
  direction_current?: boolean;
  interrupted: boolean;
  retryable: boolean;
  revision: string | null;
  total: number;
  counts: { ready: number; skipped: number; waiting: number; running: number; failed: number };
  commander: Face & {
    name: string;
    candidate: string | null;
    approved: boolean;
    status: string;
    retryable: boolean;
    title_configured: boolean;
    suggested_display_name: string | null;
  };
  reviewable_faces?: (Face & { name: string; candidate: string })[];
  failed_faces: { name: string; attempts: number }[];
};

export type BatchEstimate = {
  sample_requests: number;
  bulk_requests: number;
  reused_faces: number;
  exhausted_faces: number;
  request_limit: number;
  requests_used: number;
  requests_remaining: number;
};

export type BatchWorkspace = {
  batch: ArtworkBatch | null;
  can_plan: boolean;
  estimate: BatchEstimate | null;
  plan_problem?: string;
};

export function selectedFace(data: ArtworkWorkspace, oracle: string, revision = data.selected_revision): { revision: string; face: number } | undefined {
  const selected = data.revisions.find((row) => row.id === revision);
  const faces = selected?.faces.filter((row) => row.oracle === oracle) ?? [];
  if (selected && faces.length) return { revision: selected.id, face: Math.min(...faces.map((row) => row.face)) };
}

export function portraitReviewParts(card: ArtworkFace): ArtworkFace[] {
  return card.shared_print ? [card, ...(card.related_faces ?? [])].sort((first, second) => first.index - second.index) : [card];
}

export function printedPartRules(part: ArtworkFace, shared: readonly string[]) {
  return shared.length ? part.oracle_text.split("\n").filter((line) => !shared.includes(line)).join("\n") : part.oracle_text;
}

export function computeDeckArtworkCounts(cards: ArtworkWorkspace["cards"] | undefined) {
  const list = cards ?? [];
  const faceTypes = list.flatMap((row) => row.type_lines ?? []).map((value) => value.split("—", 1)[0].toLowerCase().split(/\s+/));
  return {
    all: list.reduce((total, item) => total + item.faces.length, 0),
    creatures: faceTypes.filter((types) => types.includes("creature") && !types.includes("token")).length,
    lands: faceTypes.filter((types) => types.includes("land")).length,
    spells: faceTypes.filter((types) => types.includes("instant") || types.includes("sorcery")).length,
    artifacts: faceTypes.filter((types) => types.includes("artifact") && !types.includes("creature") && !types.includes("token")).length,
    enchantments: faceTypes.filter((types) => types.includes("enchantment") && !types.includes("creature") && !types.includes("token")).length,
    tokens: faceTypes.filter((types) => types.includes("token")).length,
  };
}
