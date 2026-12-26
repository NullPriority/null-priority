import type { JsonValue } from "../generated/protocol";
import type { TurnClockSnapshot } from "../TurnClock";
import { nativeDisplayRule } from "../nativeBrowserRules.ts";

export type ClipAudience = "self" | "table" | "public_preview";
export type ReplayChapter = {
  id: string; label: string; kind: "turn" | "stack" | "bookmark";
  first_command: number; last_command: number;
};
export type ReplayChapterIndex = { chapters: ReplayChapter[]; spectator: boolean; public_table: boolean };
export type ReplayClipFrame = {
  command: number;
  turn: { seq?: number; active?: string; phase?: string; step?: string };
  players: Record<string, { life: number; hand_n: number; hand?: { n?: string }[]; bf?: { n?: string }[] }>;
  stack: { label?: string }[];
};
export type ReplayClipPreview = {
  clip_id: string;
  game_id: string;
  audience: ClipAudience;
  expires_at: string;
  author: boolean;
  consents_required: number;
  consents_given: number;
  can_consent: boolean;
  share_preview: ReplayClipFrame[];
  requester_preview?: ReplayClipFrame[];
};

export type TableVisibility = "invite" | "public";
export type GameOpenBlock = "game_rules_build_required" | "saved_game_unavailable";
export function gameOpenBlockLabel(block: GameOpenBlock): string {
  return nativeDisplayRule("gameOpenBlockLabel", block)
    ?? (block === "game_rules_build_required" ? "Original rules build required" : "Saved game unavailable");
}
export type PublicGame = {
  game_id: string;
  status: "active" | "paused" | "complete" | "waiting";
  created_at: string;
  seat_count: number;
  format_profile: string;
  host: string;
  visibility: TableVisibility;
  can_rejoin: boolean;
  spectator_delay_seconds?: number;
  delayed_watch?: boolean;
  open_block?: GameOpenBlock;
};
export type DeckPerformance = {
  totals: Record<string, number>;
  analyzed_games: number;
  pending_games: number;
  unavailable_games: number;
};
export type ProfileActivity = DeckPerformance & {
  progression: { level: number; xp: number; level_start_xp: number; next_level_xp: number };
};

export type Friendship = { id: string; status: "sent" | "received" | "accepted" };
export type ProfileFriend = Friendship & { display_name: string; profile_id: string | null };

export type ProfileSummary = {
  id: string;
  display_name: string;
  following: boolean;
  mine?: boolean;
  friendship?: Friendship | null;
};

export type ProfileVisibility = { id: string | null; display_name: string; public: boolean };

export type ProfileCommunity = {
  profile: ProfileVisibility;
  following: ProfileSummary[];
  friends?: ProfileFriend[];
};

export type PlayerProfile = {
  activity?: ProfileActivity;
  guest: Guest;
  games: {
    game_id: string;
    room_id: string;
    status: GameLifecycle["status"];
    created_at: string;
    format_profile: string;
    player_count: number | null;
    deck: { id: string; name: string; commanders: string[] } | null;
    seat: string;
    can_open: boolean;
    open_block?: GameOpenBlock;
    outcome: "win" | "loss" | "draw" | null;
  }[];
  stats: { games: number; wins: number; losses: number; draws: number };
  lifetime: {
    completed: number;
    wins: number;
    losses: number;
    draws: number;
    pending: number;
    unavailable: number;
    aborted: number;
    unfinished: number;
  };
};

export interface Guest {
  guest_id: string;
  display_name: string;
  expires_at: string;
  discord_linked?: boolean;
}

export type DeckPublication = { kind: "curated" | "challenge"; note: string };

export type DeckBracket = 1 | 2 | 3 | 4 | 5;
export type DeckTileData = {
  id: string; name: string; commanders: string[]; bracket?: DeckBracket | null;
  format?: string;
  commander_art?: { name: string; cid: string }[]; creator?: string;
  readiness?: PreconReadiness;
};

export interface SavedDeck extends DeckTileData {
  viewer_count?: number;
  follower_count?: number;
  like_count?: number;
  game_changers?: { name: string; quantity: number }[];
  publication?: DeckPublication;
  archived?: boolean;
  draft?: { revision: number; previous_id: string | null };
  public?: boolean;
  precon_source?: PreconProvenance;
}

export type PreconReadinessStatus = "ready" | "partial" | "unsupported" | "unresolved";
export type PreconProvenance = {
  provider: "mtgjson";
  precon_id?: string;
  name?: string;
  file_name?: string;
  code: string;
  release_date: string;
  deck_type?: string;
  source_url: string;
  fetched_at: string;
  meta_version?: string;
  copied_at?: string;
};
export type PreconReadiness = {
  status: PreconReadinessStatus;
  programs_ready: boolean;
  playable: boolean;
  fully_playable_cards: number | null;
  partial_cards: number | null;
  unresolved_cards: number | null;
  affected_card_count: number;
  data_integrity_issue: boolean;
  catalog_unresolved_count: number;
  format_valid: boolean;
};
export type PreconSummary = {
  id: string;
  name: string;
  code: string;
  release_date: string;
  year: number | null;
  deck_type: string;
  commanders: string[];
  commander_art?: { name: string; cid: string }[];
  color_identity: string[];
  total_cards: number;
  token_count: number;
  readiness: PreconReadiness;
  source: PreconProvenance;
  immutable: true;
};
export type PreconFacets = {
  sets: string[];
  years: number[];
  readiness: Record<PreconReadinessStatus, number>;
};
export type PreconListResponse = {
  precons: PreconSummary[];
  total: number;
  facets?: PreconFacets;
};
export type PreconDetail = PreconSummary & {
  alternate_commanders?: string[];
  entries: PublicDeckEntry[];
  unresolved_cards: { name: string; board: string; quantity: number; scryfall_oracle_id?: string; scryfall_id?: string }[];
  resolution_methods: Record<string, number>;
  format_issues: string[];
  preflight: DeckPreflight;
  card_details?: Record<string, DeckCardSummary>;
};

export type DeckPrinting = {
  scryfall_id?: string; set_code?: string; collector_number?: string;
  language?: string; finish?: string; provider_id?: string; faces?: string[];
};

export type DeckBoard = "commander" | "mainboard" | "sideboard" | "companion" | "maybeboard" | "tokens";
export type EditableDeckEntry = {
  name: string; quantity: number; board: DeckBoard; tags: string[]; printing?: DeckPrinting; token_oracle_id?: string;
};

export type PublicDeckSummary = DeckTileData & { like_count?: number; publication_kind?: DeckPublication["kind"] };
export type DeckDirectoryFilters = { commanders?: string[]; brackets: DeckBracket[]; creators: string[] };
export type PublicDeckEntry = Omit<EditableDeckEntry, "tags" | "printing"> & {
  printing?: Pick<DeckPrinting, "scryfall_id" | "set_code" | "collector_number" | "language" | "finish">;
};
export type PublicDeck = PublicDeckSummary & {
  entries: PublicDeckEntry[]; saved_at: string; publication?: DeckPublication; primer?: string;
};

export type FollowedDeck = { id: string; deck: PublicDeckSummary | null };
export type PublicDeckSnapshot = { deck: PublicDeck; card_details?: Record<string, DeckCardSummary> };
export type PublicDeckDetailResponse = PublicDeckSnapshot & {
  followed_id?: string;
  revisions?: { id: string; revision: number; name: string; saved_at: string }[];
  is_owner: boolean;
  can_follow: boolean;
  following: boolean;
  liked?: boolean;
  liked_id?: string;
  like_count?: number;
  follower_count: number;
  viewer_count?: number;
} | { deck: null; following: true };

export type DeckCardSummary = {
  cid: string; mana_cost: string; mana_value: number; type_line: string;
  color_identity?: string[];
  colors?: string[];
  produced_mana?: string[];
};

export type CatalogDeckCard = DeckCardSummary & { name: string };
export type DeckTokenFace = {
  name: string; type_line: string; colors: string[]; oracle_text: string; power: string | null; toughness: string | null;
};
export type DeckToken = {
  oracle_id: string; name: string; card: DeckCardSummary; sources: string[]; faces?: DeckTokenFace[];
};
export type DeckTokenResult = { tokens: DeckToken[]; unresolved: string[] };
export type WorkspaceDeck = {
  name: string; commanders: string[]; entries: EditableDeckEntry[];
  source?: string | null; metadata?: { format?: string; import_provider?: string };
};
export type SavedRevision = { revision: number; deck: WorkspaceDeck };
export type SavedRevisionPair = { previous: null } | {
  previous: SavedRevision; current: SavedRevision; primer_changed: boolean | null;
};
export type SavedRevisionLegality = {
  revision: number;
  available: boolean;
  issues: string[];
  problem?: string;
};
export type SavedDeckLegalityComparison = {
  catalog: string;
  checked_on: string;
  previous: SavedRevisionLegality;
  current: SavedRevisionLegality;
};
export type DeckEditorPayload = {
  deck: WorkspaceDeck;
  card_refs: Record<string, string>;
  card_details?: Record<string, DeckCardSummary>;
};
export type ImportVisibility = "public" | "private" | "session";
export type SubmittedDeckEditor = DeckEditorPayload & { source_deck_id: string | null };

export const deckProviderNames = {
  moxfield: "Moxfield", archidekt: "Archidekt", tappedout: "TappedOut",
  mtggoldfish: "MTGGoldfish", mtgtop8: "MTGTop8", mtgwtf: "MTG.WTF",
} as const;
export const deckProviderHint = "Supported sites include " + new Intl.ListFormat("en").format(Object.values(deckProviderNames)) + ".";
export type DeckImportMatch = { id: string; name: string; revision: number | null; provider: keyof typeof deckProviderNames | null };
export type DeckImportPreview = { deck: WorkspaceDeck; card_details: Record<string, DeckCardSummary>; matches?: DeckImportMatch[] };
export type WorkspaceDeckOrigin = { source_url: string | null; format: string | null };
export type WorkspaceDeckInput = { name: string; entries: EditableDeckEntry[]; previous_id?: string; origin?: WorkspaceDeckOrigin };
export type ArtworkCarrySelection = { deck_revision: string; artwork_revision: string };
export type ArtworkCarryOutcome = { revision: string | null; carried: number; off_deck: number; unverified: number };
export type WorkspaceDeckSave = WorkspaceDeckInput & {
  carry_artwork?: ArtworkCarrySelection; public?: boolean; bracket?: DeckBracket | null; primer?: SavedDeckPrimer;
  publication?: { kind: DeckPublication["kind"] | null; note: string };
};
export type DeckPrimerVisibility = "public" | "private" | "followers";
export type SavedDeckPrimer = { markdown: string; visibility: DeckPrimerVisibility };
export type SavedDeckWorkspace = {
  deck: WorkspaceDeck; summary: SavedDeck; primer: SavedDeckPrimer | null;
  card_details?: Record<string, DeckCardSummary>;
};
export type OpposingDeckPrimer = { seat: string; deck_name: string; markdown: string };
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
export type WorkspaceDeckCheck = {
  issues: string[];
  legality_issues: { message: string; confirmable: boolean }[];
  preflight: DeckPreflight | null;
};
export type DeckPrintingSet = { code: string; name: string };
export type DeckPrintingPage = DeckCardSummary & {
  name: string; has_more: boolean;
  printings: { printing: DeckPrinting; set_name: string; finishes: string[] }[];
};

export interface RecentGame {
  game_id: string;
  room_id: string;
  status: GameLifecycle["status"] | "waiting";
  created_at: string;
  format_profile: string;
  open_block?: GameOpenBlock;
}

export interface DeckPreflight {
  trusted_only_ready: boolean;
  card_rules_ready?: boolean;
  data_integrity_issue?: boolean;
  programs_ready?: boolean;
  problem_card_names?: string[];
  card_behavior_ready?: boolean;
  format_verification_pending?: boolean;
  affected_cards?: { name: string; reasons: string[] }[];
  affected_rows?: { index: number; reasons: string[] }[];
  affected_card_count?: number;
  data_integrity_blockers?: CardDataMismatch[];
}

export interface CardSourceExcerpt {
  text: string;
  published_at?: string;
  source?: string;
}

export interface CardDataMismatch {
  diagnostic_id: string;
  kind: string;
  card: string;
  oracle_id: string;
  programs: { key: string; origin: string; oracle_hash: string | null; rulings_hash: string | null }[];
  comparison?: {
    reviewed_date: string | null;
    current_date: string | null;
    changes: { kind: "added" | "removed" | "changed" | "formatting"; before?: CardSourceExcerpt; after?: CardSourceExcerpt }[];
  };
}

export interface Seat {
  seat: string;
  removal_token?: string;
  codex?: boolean;
  codex_replaceable?: boolean;
  codex_speed?: Omit<CodexSeatSpeed, "seat">;
  guest_id: string | null;
  display_name: string | null;
  ready: boolean;
  mine: boolean;
  deck: {
    deck_id: string;
    name: string;
    deck_list_fingerprint?: string;
    followed?: boolean;
    liked?: boolean;
    discovered?: boolean;
    precon?: boolean;
    preflight?: DeckPreflight;
    coverage_complete?: boolean;
    format_legality: {
      status: string;
      issue_count: number;
      issues: LegalityIssue[];
    };
  } | null;
}

export interface LegalityIssue {
  code: string;
  message: string;
  card: string;
  board: string;
  legality: string;
  released_at: string | null;
  confirmable: boolean;
}

export interface LegalityConfirmationRequired {
  code: "legality_confirmation_required";
  message: string;
  confirmation: string;
  deck_list_fingerprint: string;
  issues: LegalityIssue[];
}

export type RoomRuleZero = {
  bracket: number | null;
  proxy_policy: "allowed" | "ask_first" | "disallowed" | null;
  house_rules: string;
  expected_minutes: number | null;
};

export interface Room {
  table_map?: string;
  room_id: string;
  visibility?: TableVisibility;
  owner_guest_id: string;
  status: string;
  game_id: string | null;
  format_profile: string;
  seat_count: 2 | 4;
  spectator: boolean;
  seats: Seat[];
  needs_deck_repair?: boolean;
  restarting?: boolean;
  rule_zero?: RoomRuleZero;
  spectator_delay_seconds?: number;
  join_requests?: { id: string; display_name: string }[];
}

export interface CodexSeatConfiguration {
  enabled: boolean;
  connected: boolean;
  models: { id: string; label: string; reasoning_efforts: string[]; ultrafast: boolean }[];
  default_call_limit: number;
  max_call_limit: number;
}

export interface RoomDeckSource {
  precon_commander?: string;
  saved_deck_id?: string;
  followed_deck_id?: string;
  liked_deck_id?: string;
  public_deck_id?: string;
  precon_id?: string;
}

export interface CodexSeatInput extends RoomDeckSource {
  model: string;
  reasoning_effort: string;
  ultrafast: boolean;
  call_limit?: number;
  name?: string;
  commander?: string;
  decklist?: string;
  source_url?: string;
  instructions?: string;
  replace_own_seat?: true;
  backfill?: true;
}

export type PublicRoom = {
  room_id: string;
  host_name: string;
  seat_count: number;
  occupied: number;
  joinable?: boolean;
  status: string;
  format_profile: string;
  visibility: TableVisibility;
};

export type PlayerInvitation = {
  id: string;
  host_name: string;
  format_profile: string;
  kind: "seat" | "watch";
  expires_at: string;
};

export type PodReadiness = {
  format_profile: "commander_duel" | "commander_multiplayer";
  expected_minutes: number;
};

export type OnlinePlayer = { id: string; display_name: string; friend?: boolean; pod_ready?: PodReadiness };

export type StartingPlayer = "random" | "A" | "B" | "C" | "D";

export interface RoomStartOptions {
  first_player?: StartingPlayer;
  starting_life?: number;
  use_reviewed_card_data?: boolean;
}

export interface CodexSeatSpeed {
  seat: string;
  ultrafast: boolean;
  ultrafast_available: boolean;
}

export interface LoopResult {
  id: string;
  selected: number;
  completed: number;
  reason: string | null;
  playback?: readonly { seat: string; starting_life: number; repeats: number }[];
  damage_motion?: { source: string; feeder: string };
  turn_playback?: { seat: string; per_repeat: number; advances?: boolean };
  life_playback?: readonly { seat: string; starting_life: number; delta: number }[];
  mana_playback?: { seat: string; gain: Record<string, number> };
  token_playback?: { per_repeat: number; refs: readonly string[] };
  counter_playback?: { target: string; counter: string };
  mill_playback?: { seat: string; per_repeat: number; starting_library: number; starting_graveyard: number; refs: readonly string[] };
}

export type RewindTarget = {
  command: number; revision: number; turn: number; active_seat: string | null;
  phase: string; step: string; seat?: string; decision?: string; action?: string;
  turn_start: boolean; resolved: string[]; public_cast?: string;
};
export type RewindProposalState = {
  id: string; timeline_id?: string | null; status: "freezing" | "pending" | "applying" | "complete" | "declined" | "failed";
  from_revision: number; from_turn: number; proposer: string; target: RewindTarget;
  voters: { seat: string; name: string }[]; votes: Record<string, boolean>;
};
export type RewindOptions = { enabled: boolean; revision?: number; turn?: number; targets: RewindTarget[] };

export interface GameLifecycle {
  table_map?: string;
  timeline_id?: string | null;
  rewind?: RewindProposalState;
  practice?: { setup_id: string; name: string; blocked: boolean; lesson?: "duel" | "table" | import("../tutorials/board/positions").Topic };
  codex_seats?: CodexSeatSpeed[];
  reconnecting_seats?: string[];
  turn_clock?: TurnClockSnapshot;
  spectator_delay_seconds?: number;
  game_id: string;
  room_id: string;
  visibility?: TableVisibility;
  status: "active" | "paused" | "complete" | "aborted";
  state_revision: number;
  loop_version?: number;
  loop_pending?: boolean;
  loop_holds?: string[];
  loop_result?: LoopResult | null;
  format_profile: string;
  seat: string | null;
  spectator: boolean;
  role: "player" | "spectator";
  owner: boolean;
  can_stop: boolean;
  can_resume: boolean;
  created_at: string;
  updated_at: string;
  turn_sequence: number;
  active_player: string;
  phase: string;
  step: string;
  pending_principals: string[];
  game_over: boolean;
  winner: string | null;
  draw: boolean;
  pause_reason: { kind?: string; label?: string } | null;
  commands: number;
  decisions: number;
  events: number;
  persistence: {
    pending: boolean;
    pending_seconds: number | null;
    last_total_seconds: number | null;
    last_authoritative_seconds: number | null;
    last_derived_review_seconds: number | null;
  };
}

export interface DetectedLoop {
  id: string;
  revision: number;
  proposer: string;
  target: string | null;
  kind?: "damage" | "mana" | "tokens" | "recast" | "life" | "counter_tokens" | "combat" | "mill" | "sacrifice_tokens" | "draw" | "extra_turns";
  deferred_abilities?: number;
  queued_damage?: number;
  mill_count?: number;
  recast_card?: string;
  life_loss?: number;
  life_gain?: number;
  draw_count?: number;
  turns_per_repeat?: number;
  advances_turns?: boolean;
  mana_gain?: Record<string, number>;
  entry_damage?: { source: string; amount: number; opponents: string[] };
  casts_per_repeat?: number;
  tokens?: string[];
  max_repeats: number;
  repeat_count: number | null;
  eligible_targets?: string[];
  segments?: { target: string; repeats: number }[];
  steps?: { source: string; description: string; window?: string }[];
  hold_steps?: Record<string, string>;
  boundary_holds?: string[];
  interval_consent?: boolean;
  responses: Record<string, number>;
  stage: "offer" | "consent" | "executing" | "finished";
  held: string[];
}

export type LoopResponse =
  | { id: string; repeat_count: number; approve_interval?: true }
  | { id: string; targets: string[]; approve_interval?: true }
  | { id: string; pass_repeats: number; hold_after?: true; approve_interval?: true }
  | { id: string; pass_repeats: number; hold_step: string; approve_interval?: true }
  | { id: string; cancel: true }
  | { release_hold: true };

export type PublicActivitySource = {
  v: 1;
  kind: "spell" | "ability" | "copy" | "permanent" | "card";
  label?: string;
};

export interface PublicGameEvent {
  result_v1?: unknown;
  id: number;
  code: string;
  actor: string | null;
  summary: string;
  importance: number;
  cards?: JsonValue[];
  detail?: string;
  source?: PublicActivitySource;
}

export interface PublicEventPage {
  events: PublicGameEvent[];
  next_after: number;
  has_more: boolean;
}

export interface PublicEventHistoryPage {
  events: PublicGameEvent[];
  next_before: number | null;
  has_more: boolean;
}

export interface SystemStatus {
  server: string;
  protocol: string;
  build?: string;
  card_data: {
    ready: boolean;
    phase: string;
    detail: string;
    updating: boolean;
    automatic_updates: boolean;
    update_interval_hours: number;
    restart_required: boolean;
    last_checked_at: string | null;
    next_check_at: string | null;
    last_error: string | null;
    database: {
      cards: number;
      rulings: number;
      image_references: number;
      retained_game_snapshots: number;
      oracle_updated_at: string | null;
      rulings_updated_at: string | null;
    };
  };
  images: {
    mode: string;
    downloaded: number;
    ready: boolean;
  };
  browser: { served_by_server: boolean };
}

export type DeckSubmission = {
  deck: { deck_id: string; name: string; commanders: string[]; saved_deck_id?: string };
  preflight: DeckPreflight;
  format_legality: { status: string; issues: LegalityIssue[] };
};
