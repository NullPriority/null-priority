import type {
  DeckBracket,
  DeckCardSummary,
  EditableDeckEntry,
  SavedDeckPrimer,
  WorkspaceDeckInput,
} from "./decks.ts";

export type ReviewConfidence = "demonstrated" | "strongly_supported" | "conditional" | "unknown";
export type ReviewEngine = {
  commander: string; supply: string; conversion: string; replenishment: string; support: string; finish: string;
};
export type ReviewFinding = {
  topic: "bottleneck" | "stress_state" | "mana_and_access" | "rules";
  title: string; analysis: string; confidence: ReviewConfidence; cards: string[];
};
type ReviewOracle = {
  name: string; faces: { name: string; type_line: string; mana_cost: string; oracle_text: string }[];
};
export type ReviewPackage = {
  title: string; cuts: EditableDeckEntry[]; adds: EditableDeckEntry[];
  job: string; required_state: string; first_return: string; alternative: string; tradeoff: string;
  confidence: ReviewConfidence; oracle: Record<string, ReviewOracle>;
  cut_rows?: { row: number; quantity: number }[];
};
export type CodexDeckReview = {
  brief: string; thesis: string; engine: ReviewEngine; findings: ReviewFinding[];
  packages: ReviewPackage[]; skipped_packages: { title: string; reason: string }[];
  proposed_entries: EditableDeckEntry[] | null;
  proposed_card_details?: Record<string, DeckCardSummary>;
  validation: { oracle_updated_at: string | null; starting_count: number; original_starting_count?: number; issues: string[];
    built_from_commander?: boolean; target_bracket?: DeckBracket | null };
  deck_tags?: string[];
  row_tags?: ReviewRowTags[];
  win_lines?: { title: string; cards: string[]; prerequisite: string; outcome: string; interruption: string }[];
  saved_review?: DeckReviewIdentity;
};
export type ReviewRowTags = { row: number; name: string; tags: string[] };
type DeckReviewIdentity = { id: string; revision: string; created_at: string };
export type ReviewDecision = "approved" | "rejected";
export type SavedDeckReview = DeckReviewIdentity & { report: CodexDeckReview; decisions?: Record<string, ReviewDecision> };
export type StagedDeckReview = { entries: EditableDeckEntry[]; card_details: Record<string, DeckCardSummary>; target_bracket?: DeckBracket };
export type DeckAdvicePurpose = "review" | "primer";
export type GeneratedDeckPrimer = { markdown: string; saved_primer?: SavedDeckPrimer };
export type DeckAdviceSettings = { model: string; reasoning_effort: string };
export type DeckAdviceModels = {
  models: { id: string; label: string; reasoning_efforts: string[] }[];
  defaults: DeckAdviceSettings | null;
};
export type CodexDeckInput = WorkspaceDeckInput & Partial<DeckAdviceSettings> & {
  brief?: string; review_revision?: string; replacement_row?: number; review_bracket?: DeckBracket; playstyle?: string;
  primer_draft_key?: string; keep_primer_as_draft?: boolean;
};
