import type { CommandEnvelope, CommandReceipt, JsonValue, ManaPreviewRequest, ManaPreviewResponse } from "./generated/protocol";
import type { TableColors, TablePreferences } from "./tablePreferences";
import type { EmptyPriorityHolds } from "./tableAutomation";
import type { PriorityPolicyEdit } from "./table/session/priorityHoldPolicy";
import type { TurnClockSnapshot } from "./TurnClock";
import { nativeDisplayRule } from "./nativeBrowserRules.ts";

export type TablePreferenceChanges = {
  preferences?: Partial<TablePreferences>;
  colors?: TableColors;
};
export type PlayerTableSettings = {
  guest_id: string;
  preferences: Partial<TablePreferences> | null;
  colors: TableColors | null;
};

const TAB_STORAGE_KEY = "commander-browser-tab";

function newTabId(): string {
  return crypto.randomUUID().replaceAll("-", "");
}

function browserTabId(): string {
  const existing = sessionStorage.getItem(TAB_STORAGE_KEY);
  if (existing && /^[0-9a-f]{32}$/.test(existing)) return existing;
  const created = newTabId();
  sessionStorage.setItem(TAB_STORAGE_KEY, created);
  return created;
}

let currentDeckEditorInstance: string | undefined;
function deckEditorHeaders() {
  if (!currentDeckEditorInstance) {
    const storageKey = "quorune:deck-editor-instance";
    const navigation = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
    // A reload resumes jobs. A newly opened or duplicated tab starts independently.
    const previous = navigation?.type === "reload" ? sessionStorage.getItem(storageKey) : null;
    currentDeckEditorInstance = previous && /^[0-9a-f]{32}$/.test(previous) ? previous : newTabId();
    sessionStorage.setItem(storageKey, currentDeckEditorInstance);
  }
  return { "X-Deck-Editor-Instance": currentDeckEditorInstance };
}

export function beginGuestSession(): void {
  // A duplicated/incognito tab may inherit sessionStorage. Rotating before an
  // explicit login guarantees that this page selects its own HttpOnly cookie.
  sessionStorage.setItem(TAB_STORAGE_KEY, newTabId());
}

function csrfToken(): string {
  const cookies = document.cookie.split(";").map((value) => value.trim());
  const port = window.location.port;
  const scopedCookie = port
    ? cookies.find((value) => value.startsWith("commander_csrf_" + port + "="))
    : undefined;
  const row = scopedCookie ?? cookies.find((value) => value.startsWith("commander_csrf="));
  return row ? decodeURIComponent(row.split("=", 2)[1]) : "";
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly detail: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function roomJoinRequestPending(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 409 && error.detail !== null
    && typeof error.detail === "object" && "code" in error.detail && error.detail.code === "room_join_approval_requested";
}

function requestResponse(path: string, init: RequestInit) {
  const method = (init.method ?? "GET").toUpperCase();
  return fetch(path, {
    ...init,
    credentials: "include",
    headers: {
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(method !== "GET" ? { "X-CSRF-Token": csrfToken() } : {}),
      "X-Commander-Tab": browserTabId(),
      ...(init.headers ?? {}),
    },
  });
}

export async function requestImage(path: string, signal: AbortSignal): Promise<Blob> {
  const response = await requestResponse(path, { signal, cache: "no-store" });
  if (!response.ok || !response.headers.get("Content-Type")?.startsWith("image/")) {
    throw new ApiError("Couldn’t load the preview.", response.status, null);
  }
  return response.blob();
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await requestResponse(path, init);
  let payload: { detail?: unknown };
  try {
    payload = (await response.json()) as { detail?: unknown };
  } catch {
    throw new ApiError(
      response.ok ? "The server returned an unreadable response." : `Request failed: ${response.status}`,
      response.status, null,
    );
  }
  if (!response.ok) {
    const detail = payload?.detail;
    const message = typeof detail === "string"
      ? detail
      : detail && typeof detail === "object" && "message" in detail
        ? String((detail as { message: unknown }).message)
        : `Request failed: ${response.status}`;
    throw new ApiError(message, response.status, detail);
  }
  return payload as T;
}

function requestJson<T>(
  path: string, method: "POST" | "PUT" | "PATCH", payload: unknown,
  init: Omit<RequestInit, "method" | "body"> = {},
): Promise<T> {
  return request<T>(path, { method, body: JSON.stringify(payload), ...init });
}

async function waitForDeckAdvice<T>(jobId: string, signal?: AbortSignal): Promise<T> {
  const path = "/api/v1/me/deck-editor/codex/jobs/" + encodeURIComponent(jobId);
  while (true) {
    signal?.throwIfAborted();
    await new Promise<void>((resolve, reject) => {
      const abort = () => {
        window.clearTimeout(timer);
        reject(signal?.reason);
      };
      const timer = window.setTimeout(() => {
        signal?.removeEventListener("abort", abort);
        resolve();
      }, 1500);
      signal?.addEventListener("abort", abort, { once: true });
    });
    const result = await request<{ status: "pending" } | { status: "complete"; result: T }>(
      path, { signal, cache: "no-store" },
    );
    if (result.status === "complete") return result.result;
  }
}

async function requestDeckAdvice<T>(purpose: "review" | "primer", draft: CodexDeckInput, signal?: AbortSignal): Promise<T> {
  const response = await requestJson<T | { job_id: string }>(
    "/api/v1/me/deck-editor/codex/" + purpose, "POST", draft, { signal, headers: { ...deckEditorHeaders(), Prefer: "respond-async" } },
  );
  return typeof response === "object" && response !== null && "job_id" in response && typeof response.job_id === "string"
    ? waitForDeckAdvice<T>(response.job_id, signal)
    : response as T;
}

export function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

export function triggerBlobDownload(blob: Blob, filename: string, revokeDelayMs = 1000): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), revokeDelayMs);
}

export async function downloadDeckArtworkArchive(path: string) {
  const response = await fetch(path, { credentials: "include", cache: "no-store", headers: { "X-Commander-Tab": browserTabId() } });
  if (!response.ok) throw new ApiError("Could not download this deck’s artwork.", response.status, null);
  const filename = /filename="?(deck-artwork-[0-9a-f]{32}\.zip)/i.exec(response.headers.get("content-disposition") ?? "")?.[1]
    ?? "deck-artwork.zip";
  triggerBlobDownload(await response.blob(), filename, 30_000);
}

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
type SavedRevision = { revision: number; deck: WorkspaceDeck };
type SavedRevisionPair = { previous: null } | {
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
type SubmittedDeckEditor = DeckEditorPayload & { source_deck_id: string | null };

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
type CodexDeckInput = WorkspaceDeckInput & Partial<DeckAdviceSettings> & {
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

interface RoomStartOptions {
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
  practice?: { setup_id: string; name: string; blocked: boolean; lesson?: "duel" | "table" | import("./tutorials/board/positions").Topic };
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

export const api = {
  reportBug: (report: { report_id: string; game_id?: string; room_id?: string; context?: { section: string; view?: string; display: string; viewport: string; observed_at: string }; title: string; description: string; client_build: string }) =>
    request<{ report_id: string; status: "queued" }>("/api/v1/bug-reports", {
      method: "POST", body: JSON.stringify(report),
    }),
  rewindOptions: (game: string, offset: number, signal: AbortSignal) => request<RewindOptions>(
    "/api/v1/games/" + encodeURIComponent(game) + "/rewind?offset=" + offset, { signal, cache: "no-store" }),
  proposeRewind: (game: string, revision: number, command: number) => request<{ proposal: RewindProposalState }>(
    "/api/v1/games/" + encodeURIComponent(game) + "/rewind", {
      method: "POST", body: JSON.stringify({ revision, command }),
    }),
  voteRewind: (game: string, proposal_id: string, approve: boolean) => request<{ proposal: RewindProposalState }>(
    "/api/v1/games/" + encodeURIComponent(game) + "/rewind/vote", {
      method: "POST", body: JSON.stringify({ proposal_id, approve }),
    }),
  system: () => request<SystemStatus>("/api/v1/system"),
  me: () => request<{ guest: Guest }>("/api/v1/me"),
  signOut: () => request<{ signed_out: boolean }>("/api/v1/auth/logout", { method: "POST" }),
  replayChapters: (gameId: string, signal?: AbortSignal) =>
    request<ReplayChapterIndex>("/api/v1/games/" + encodeURIComponent(gameId) + "/replay-chapters", { cache: "no-store", signal }),
  makeReplayClip: (gameId: string, draft: {
    first_command: number; last_command: number; audience: ClipAudience; expires_minutes: number; consent: boolean;
  }) => request<ReplayClipPreview>("/api/v1/games/" + encodeURIComponent(gameId) + "/replay-clips", {
    method: "POST", body: JSON.stringify(draft),
  }),
  replayClip: (clipId: string) => request<ReplayClipPreview>(
    "/api/v1/replay-clips/" + encodeURIComponent(clipId), { cache: "no-store" },
  ),
  consentReplayClip: (clipId: string, consent: boolean) => requestJson<ReplayClipPreview>(
    "/api/v1/replay-clips/" + encodeURIComponent(clipId) + "/consent", "POST", { consent }
  ),
  dryReplayDelivery: (clipId: string) => requestJson<{ mode: "dry_run"; frames: ReplayClipFrame[] }>(
    "/api/v1/replay-clips/" + encodeURIComponent(clipId) + "/dry-delivery", "POST", {}
  ),
  authenticationProviders: () => request<{ discord: boolean }>("/api/v1/auth/providers"),
  beginDiscordSignIn: (linkCurrent: boolean) => request<{ authorization_url: string }>("/api/v1/auth/discord/start", {
    method: "POST", body: JSON.stringify({ link_current: linkCurrent }),
  }),
  tableSettings: () => request<PlayerTableSettings>("/api/v1/me/table-preferences", { cache: "no-store" }),
  updateTableSettings: (guestId: string, changes: TablePreferenceChanges) =>
    requestJson<PlayerTableSettings>("/api/v1/me/table-preferences", "PATCH",
  { guest_id: guestId, ...changes }, { keepalive: true }),
  savedDecks: (signal?: AbortSignal) => request<{ decks: SavedDeck[] }>("/api/v1/me/decks", { signal }),
  publicDecks: (filters: URLSearchParams, signal: AbortSignal) =>
    request<{ decks: PublicDeckSummary[]; has_more: boolean; filters?: DeckDirectoryFilters }>(
      "/api/v1/public/decks?" + filters, { cache: "no-store", signal },
    ),
  publicDeck: (deckId: string, signal?: AbortSignal) =>
    request<PublicDeckDetailResponse>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "?workspace=true", { cache: "no-store", signal }),
  setPublicDeckFollow: (deckId: string, following: boolean) =>
    request<{ following: boolean }>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "/follow", {
      method: following ? "PUT" : "DELETE",
    }),
  setPublicDeckLike: (deckId: string, liked: boolean) =>
    request<{ liked: boolean }>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "/like", {
      method: liked ? "PUT" : "DELETE",
    }),
  likedDecks: (signal?: AbortSignal) => request<{ decks: FollowedDeck[] }>("/api/v1/me/deck-likes", { cache: "no-store", signal }),
  followedDecks: (signal?: AbortSignal) => request<{ decks: FollowedDeck[] }>("/api/v1/me/deck-follows", { cache: "no-store", signal }),
  copyPublicDeck: (deckId: string) =>
    request<{ deck: SavedDeck }>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "/copy", { method: "POST" }),
  precons: (filters?: URLSearchParams, signal?: AbortSignal) =>
    request<PreconListResponse>(
      "/api/v1/precons" + (filters && filters.toString() ? "?" + filters.toString() : ""),
      { cache: "no-store", signal },
    ),
  precon: (preconId: string, signal?: AbortSignal) =>
    request<PreconDetail>("/api/v1/precons/" + encodeURIComponent(preconId), { cache: "no-store", signal }),
  copyPrecon: (preconId: string, name?: string) =>
    request<{ deck: SavedDeck }>("/api/v1/precons/" + encodeURIComponent(preconId) + "/copy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(name?.trim() ? { name: name.trim() } : {}),
    }),
  deckPerformance: (deckId: string, signal: AbortSignal) => request<DeckPerformance>(
    "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/performance", { signal, cache: "no-store" },
  ),
  previousDeckRevision: (deckId: string, signal: AbortSignal) =>
    request<SavedRevisionPair>(
      "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/previous-revision?workspace=true", { cache: "no-store", signal },
    ),
  previousDeckLegality: (deckId: string, signal: AbortSignal) =>
    request<{ comparison: SavedDeckLegalityComparison | null }>(
      "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/previous-revision/legality", { cache: "no-store", signal },
    ),
  savedDeck: (deckId: string, signal?: AbortSignal) => request<DeckEditorPayload>(
    `/api/v1/me/decks/${encodeURIComponent(deckId)}`, { signal },
  ),
  savedDeckWorkspace: (deckId: string, signal?: AbortSignal) => request<SavedDeckWorkspace>(
    `/api/v1/me/decks/${encodeURIComponent(deckId)}?workspace=true`, { cache: "no-store", signal },
  ),
  searchDeckCards: (query: string, signal?: AbortSignal) => request<{ cards: CatalogDeckCard[] }>(
    `/api/v1/me/deck-editor/search?${new URLSearchParams({ query })}`, { signal },
  ),
  saveDeckDraft: (draft: WorkspaceDeckSave) => request<{ deck: SavedDeck; definition: WorkspaceDeck; artwork_carry?: ArtworkCarryOutcome }>("/api/v1/me/decks/draft", {
    method: "POST", body: JSON.stringify(draft),
  }),
  deckShare: (deckId: string, signal: AbortSignal) => request<{ active: boolean }>(
    `/api/v1/me/deck-editor/share/${encodeURIComponent(deckId)}`, { signal, cache: "no-store" },
  ),
  updateDeckShare: (deckId: string, active: boolean) => request<{ active: boolean; path?: string }>(
    `/api/v1/me/deck-editor/share/${encodeURIComponent(deckId)}`, { method: active ? "POST" : "DELETE" },
  ),
  deckPrimer: (deckId: string, signal?: AbortSignal) =>
    request<SavedDeckPrimer>(`/api/v1/me/decks/${encodeURIComponent(deckId)}/primer`, { signal, cache: "no-store" }),
  saveDeckPrimer: (deckId: string, primer: SavedDeckPrimer) =>
    requestJson<SavedDeckPrimer>(`/api/v1/me/decks/${encodeURIComponent(deckId)}/primer`, "PUT", primer),
  opposingDeckPrimers: (gameId: string, signal?: AbortSignal) =>
    request<{ primers: OpposingDeckPrimer[] }>(`/api/v1/games/${encodeURIComponent(gameId)}/deck-primers`, { signal, cache: "no-store" }),
  deckCodexAccess: (signal?: AbortSignal) =>
    request<{ review: boolean; primer: boolean }>("/api/v1/me/deck-editor/codex", { signal, cache: "no-store" }),
  savedDeckReviews: (deckId: string, offset: number, signal?: AbortSignal) =>
    request<{ reviews: SavedDeckReview[]; next_offset: number | null }>(
      `/api/v1/me/decks/${encodeURIComponent(deckId)}/reviews?offset=${offset}`, { signal, cache: "no-store" }),
  decideDeckReview: (deckId: string, reviewId: string, index: number, decision: ReviewDecision | null) =>
    requestJson<{ decisions: Record<string, ReviewDecision> }>(
      `/api/v1/me/decks/${encodeURIComponent(deckId)}/reviews/${encodeURIComponent(reviewId)}/decision`,
      "PUT", { package: index, decision }),
  stageDeckReview: (deckId: string, reviewId: string, applyAll = false) =>
    requestJson<StagedDeckReview>(
      `/api/v1/me/decks/${encodeURIComponent(deckId)}/reviews/${encodeURIComponent(reviewId)}/proposal` +
      (applyAll ? "?apply_all=true" : ""), "POST", {}),
  activeDeckAdvice: (deckId: string | undefined, signal?: AbortSignal) =>
    request<{ jobs: { job_id: string; purpose: DeckAdvicePurpose; primer_draft_key?: string }[] }>(
      "/api/v1/me/deck-editor/codex/jobs/active" + (deckId ? "?deck_id=" + encodeURIComponent(deckId) : ""),
      { signal, cache: "no-store", headers: deckEditorHeaders() },
    ),
  deckAdviceModels: (signal?: AbortSignal) =>
    request<DeckAdviceModels>("/api/v1/me/deck-editor/codex/models", { signal, cache: "no-store" }),
  waitForDeckAdvice,
  requestDeckReview: (draft: CodexDeckInput, signal?: AbortSignal) =>
    requestDeckAdvice<CodexDeckReview>("review", draft, signal),
  generateDeckPrimer: (draft: CodexDeckInput, signal?: AbortSignal) =>
    requestDeckAdvice<GeneratedDeckPrimer>("primer", draft, signal),
  previewDeckImport: (body: { name: string; text?: string; source_url?: string;
    entries?: EditableDeckEntry[]; origin?: WorkspaceDeckOrigin }) => requestJson<DeckImportPreview>("/api/v1/me/deck-editor/import", "POST", body),
  checkWorkspaceDeck: (draft: WorkspaceDeckInput, signal?: AbortSignal, coverage = false) =>
    request<WorkspaceDeckCheck>("/api/v1/me/deck-editor/check" + (coverage ? "?coverage=true" : ""), {
      method: "POST", body: JSON.stringify(draft), signal,
    }),
  deleteSavedDeck: (deckId: string) => request<{ deleted: boolean }>(
    `/api/v1/me/decks/${encodeURIComponent(deckId)}`, { method: "DELETE" },
  ),
  deckTokens: (names: readonly string[], signal?: AbortSignal) =>
    requestJson<DeckTokenResult>("/api/v1/me/deck-editor/tokens", "POST", { names }, { signal }),
  deckPrintings: (name: string, page: number, includeOtherLanguages: boolean, signal?: AbortSignal, setCode = "", tokenOracleId?: string) =>
    request<DeckPrintingPage>(
      "/api/v1/me/deck-editor/printings?" + new URLSearchParams({
        name, page: String(page), include_other_languages: String(includeOtherLanguages),
        ...(setCode ? { set_code: setCode } : {}),
        ...(tokenOracleId ? { token_oracle_id: tokenOracleId } : {}),
      }), { signal },
    ),
  deckPrintingSets: (name: string, includeOtherLanguages: boolean, signal?: AbortSignal, tokenOracleId?: string) =>
    request<{ sets: DeckPrintingSet[] }>(
      "/api/v1/me/deck-editor/printings?" + new URLSearchParams({
        name, sets_only: "true", include_other_languages: String(includeOtherLanguages),
        ...(tokenOracleId ? { token_oracle_id: tokenOracleId } : {}),
      }), { signal },
    ),
  recentGames: (signal?: AbortSignal, availability: "summary" | "verified" = "verified") =>
    request<{ games: RecentGame[] }>("/api/v1/me/games" + (availability === "summary" ? "?availability=summary" : ""), { signal }),
  profile: (signal?: AbortSignal, availability: "summary" | "verified" = "verified") => request<PlayerProfile>(
    "/api/v1/me/profile" + (availability === "summary" ? "?availability=summary" : ""), { cache: "no-store", signal },
  ),
  profileCommunity: (signal?: AbortSignal) =>
    request<ProfileCommunity>("/api/v1/me/profile/community", { cache: "no-store", signal }),
  setProfileVisibility: (visible: boolean) =>
    requestJson<{ profile: ProfileVisibility }>("/api/v1/me/profile/visibility", "PATCH", { public: visible }),
  discoverProfiles: (query: string, signal?: AbortSignal) =>
    request<{ profiles: ProfileSummary[] }>("/api/v1/profiles?" + new URLSearchParams({ q: query }), {
      cache: "no-store", signal,
    }),
  publicProfile: (id: string, signal?: AbortSignal) =>
    request<{ profile: ProfileSummary; activity: ProfileActivity }>("/api/v1/profiles/" + encodeURIComponent(id), {
      cache: "no-store", signal,
    }),
  followProfile: (id: string, follow: boolean) =>
    request<{ following: boolean }>("/api/v1/profiles/" + encodeURIComponent(id) + "/follow", {
      method: follow ? "PUT" : "DELETE",
    }),
  requestFriend: (id: string) => request<{ friendship: Friendship }>(
    "/api/v1/profiles/" + encodeURIComponent(id) + "/friend", { method: "PUT" },
  ),
  acceptFriend: (id: string) => request<{ friendship: Friendship }>(
    "/api/v1/me/profile/friends/" + encodeURIComponent(id) + "/accept", { method: "PUT" },
  ),
  removeFriend: (id: string) => request<{ friendship: null }>(
    "/api/v1/me/profile/friends/" + encodeURIComponent(id), { method: "DELETE" },
  ),
  publicGames: (gameId?: string, signal?: AbortSignal, availability: "summary" | "verified" = "verified") => request<{ games: PublicGame[] }>(
    "/api/v1/public/games" + (gameId ? "/" + encodeURIComponent(gameId) : "")
      + (availability === "summary" ? "?availability=summary" : ""), { cache: "no-store", signal },
  ),
  watchPublicGame: (gameId: string) => requestJson<{ game_id: string; room_id: string }>(
    "/api/v1/public/games/" + encodeURIComponent(gameId) + "/watch", "POST", {}
  ),
  guest: (display_name: string) =>
    requestJson<{ guest: Guest }>("/api/v1/guests", "POST", { display_name }),
  createRoom: (player_count: 2 | 4 = 4, visibility: TableVisibility = "public") =>
    requestJson<{ room: Room; invite_code: string }>("/api/v1/rooms", "POST", { player_count, visibility }),
  joinRoom: (invite_code: string, seat: string) =>
    requestJson<{ room: Room }>("/api/v1/rooms/join", "POST", { invite_code, seat }),
  watchRoom: (invite_code: string) =>
    requestJson<{ room: Room }>("/api/v1/rooms/watch", "POST", { invite_code }),
  publicRooms: (signal?: AbortSignal) =>
    request<{ rooms: PublicRoom[] }>("/api/v1/public/rooms", { cache: "no-store", signal }),
  joinPublicRoom: (roomId: string) =>
    requestJson<{ room: Room }>("/api/v1/public/rooms/" + encodeURIComponent(roomId) + "/join", "POST", {}),
  playerPresence: (available: boolean, allowPrivateProfile: boolean, signal?: AbortSignal, podReady?: PodReadiness | null) =>
    request<{ invites: PlayerInvitation[]; available: boolean; pod_ready?: PodReadiness | null }>("/api/v1/me/presence", {
      method: "POST",
      body: JSON.stringify({ available, allow_private_profile: allowPrivateProfile, pod_ready: podReady }),
      signal,
    }),
  onlinePlayers: (roomId: string, signal?: AbortSignal, kind?: PlayerInvitation["kind"]) =>
    request<{ players: OnlinePlayer[] }>(
      "/api/v1/rooms/" + encodeURIComponent(roomId) + "/online-players" + (kind ? "?kind=" + kind : ""),
      { cache: "no-store", signal },
    ),
  invitePlayer: (roomId: string, playerId: string, kind: PlayerInvitation["kind"]) =>
    request<{ invited: boolean }>("/api/v1/rooms/" + encodeURIComponent(roomId) + "/player-invites", {
      method: "POST", body: JSON.stringify({ player_id: playerId, kind }),
    }),
  acceptPlayerInvitation: (id: string) =>
    requestJson<{ room: Room }>("/api/v1/me/invites/" + encodeURIComponent(id) + "/accept", "POST", {}),
  dismissPlayerInvitation: (id: string) =>
    request<{ dismissed: boolean }>("/api/v1/me/invites/" + encodeURIComponent(id), { method: "DELETE" }),
  room: (roomId: string) => request<{ room: Room }>(`/api/v1/rooms/${roomId}`),
  updateRoomRuleZero: (roomId: string, checklist: RoomRuleZero) => requestJson<{ room: Room }>(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/rule-zero`, "PUT", checklist
  ),
  codexSeats: (roomId: string, signal?: AbortSignal) =>
    request<CodexSeatConfiguration>(`/api/v1/rooms/${roomId}/codex-seats`, { cache: "no-store", signal }),
  addCodexSeat: (roomId: string, seat: string, settings: CodexSeatInput) =>
    requestJson<{ room: Room }>(`/api/v1/rooms/${roomId}/codex-seats/${seat}`, "PUT", settings),
  changeCodexSeatSpeed: (scope: "rooms" | "games", id: string, seat: string, ultrafast: boolean) =>
    requestJson<{ seat: string; ultrafast: boolean }>("/api/v1/" + scope + "/" + encodeURIComponent(id)
      + "/codex-seats/" + encodeURIComponent(seat) + "/speed", "PATCH", { ultrafast }),
  rotateInvite: (roomId: string) =>
    requestJson<{ invite_code: string }>(`/api/v1/rooms/${roomId}/invite`, "POST", {}),
  setTableMap: (roomId: string, table_map: string | null) =>
    requestJson<{ table_map: string | null }>(`/api/v1/rooms/${roomId}/table-map`, "PUT", { table_map }),
  replaceRoom: (roomId: string, player_count: 2 | 4) =>
    requestJson<{ room: Room; invite_code: string }>(`/api/v1/rooms/${roomId}/replace`, "POST",
  { player_count }),
  removeSeat: (roomId: string, seat: string, expectedToken?: string) =>
    request<{ room: Room }>(`/api/v1/rooms/${roomId}/seats/${seat}${expectedToken ? `?expected_token=${encodeURIComponent(expectedToken)}` : ""}`, {
      method: "DELETE",
    }),
  reviewRoomJoin: (roomId: string, requestId: string, decision: "permit_once" | "ban") =>
    request<{ room: Room }>(`/api/v1/rooms/${roomId}/join-requests/${encodeURIComponent(requestId)}`, {
      method: "PUT", body: JSON.stringify({ decision }),
    }),
  leaveRoom: (roomId: string) =>
    request<{ left: boolean }>(`/api/v1/rooms/${roomId}/membership`, {
      method: "DELETE",
    }),
  deck: (
    roomId: string,
    name: string,
    commander: string,
    decklist: string,
    source_url?: string,
    legality_confirmation?: string,
    source: RoomDeckSource = {},
    edited?: { entries: EditableDeckEntry[]; edited_deck_id?: string },
    reviewImport = false,
    import_visibility?: ImportVisibility,
  ) =>
    requestJson<DeckSubmission>(
      `/api/v1/rooms/${roomId}/deck`, "PUT", {
          name,
          commander,
          decklist,
          source_url: source_url || null,
          import_visibility,
          ...(reviewImport && (source_url || decklist.trim()) && !legality_confirmation ? { review_import: true } : {}),
          legality_confirmation: legality_confirmation || null,
          saved_deck_id: null,
          ...source,
          ...(edited ?? {}),
        }
    ),
  submittedDeckEditor: (roomId: string) =>
    request<SubmittedDeckEditor>(`/api/v1/rooms/${roomId}/deck`, { cache: "no-store" }),
  clearDeck: (roomId: string) =>
    request<{ room: Room; editor: SubmittedDeckEditor | null }>(`/api/v1/rooms/${roomId}/deck`, {
      method: "DELETE",
    }),
  start: (roomId: string, options: RoomStartOptions = {}) =>
    requestJson<{ game_id: string }>(`/api/v1/rooms/${roomId}/start`, "POST", options),
  game: (gameId: string, signal?: AbortSignal) =>
    request<{ game: GameLifecycle }>(`/api/v1/games/${gameId}`, { cache: "no-store", signal }),
  leaveGameRoom: (gameId: string) =>
    request<{ left: boolean }>(`/api/v1/games/${encodeURIComponent(gameId)}/room-membership`, {
      method: "DELETE",
    }),
  rematchRoom: (gameId: string, signal?: AbortSignal) =>
    request<{ room: Room | null }>(`/api/v1/games/${encodeURIComponent(gameId)}/rematch`, {
      cache: "no-store", signal,
    }),
  rematch: (gameId: string) =>
    requestJson<{ room: Room; invite_code: string }>(`/api/v1/games/${gameId}/rematch`, "POST", {}),
  events: (gameId: string, after = 0, limit = 100, signal?: AbortSignal) =>
    request<PublicEventPage>(
      `/api/v1/games/${gameId}/events?after=${after}&limit=${limit}`, { signal },
    ),
  eventHistory: (gameId: string, before: number | null = null, limit = 100, signal?: AbortSignal) => {
    const query = new URLSearchParams({ limit: String(limit) });
    if (before !== null) query.set("before", String(before));
    return request<PublicEventHistoryPage>(
      "/api/v1/games/" + encodeURIComponent(gameId) + "/events/history?" + query, { cache: "no-store", signal },
    );
  },
  stop: (gameId: string, reason: string) =>
    requestJson<{ game: GameLifecycle }>(`/api/v1/games/${gameId}/stop`, "POST", { reason }),
  resume: (gameId: string) =>
    requestJson<{ game: GameLifecycle }>(`/api/v1/games/${gameId}/resume`, "POST", {}),
  priorityHolds: (gameId: string, holds: EmptyPriorityHolds) =>
    requestJson<{ holds: typeof holds }>(`/api/v1/games/${gameId}/priority-holds`, "PUT", holds),
  readPriorityPolicy: (gameId: string) =>
    request<unknown>(`/api/v1/games/${gameId}/priority-holds`, { cache: "no-store" }),
  applyPriorityPolicy: (gameId: string, holds: EmptyPriorityHolds, policy: PriorityPolicyEdit) =>
    requestJson<unknown>(`/api/v1/games/${gameId}/priority-holds`, "PUT", { ...holds, policy }),
  detectedLoop: (gameId: string, signal?: AbortSignal) =>
    request<{ loop: DetectedLoop | null }>(`/api/v1/games/${gameId}/loop-shortcut`, { cache: "no-store", signal }),
  respondToLoop: (gameId: string, response: LoopResponse) =>
    requestJson<{ loop: DetectedLoop | null }>(`/api/v1/games/${gameId}/loop-shortcut`, "POST", response),
  manaPreview: (gameId: string, body: ManaPreviewRequest) =>
    requestJson<ManaPreviewResponse>(`/api/v1/games/${encodeURIComponent(gameId)}/mana-preview`, "POST", body),
  command: (gameId: string, envelope: CommandEnvelope, decisionTiming?: string) =>
    requestJson<{ receipt: CommandReceipt }>(`/api/v1/games/${gameId}/commands`, "POST", envelope,
      decisionTiming ? { headers: { "X-NP-Decision-Timing": decisionTiming } } : {}),
};

export function streamUrl(gameId: string): string {
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${location.host}/api/v1/games/${gameId}/stream`;
}

export function streamProtocols(): string[] {
  return [`commander.tab.${browserTabId()}`];
}
