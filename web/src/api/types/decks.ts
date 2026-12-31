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

export type DeckSubmission = {
  deck: { deck_id: string; name: string; commanders: string[]; saved_deck_id?: string };
  preflight: DeckPreflight;
  format_legality: { status: string; issues: LegalityIssue[] };
};
