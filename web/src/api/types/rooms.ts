import type { DeckPreflight, LegalityIssue } from "./decks.ts";
import type { TableVisibility } from "./profile.ts";

export type LocalAiLevel = 1 | 2 | 3 | 4 | 5;

export interface Seat {
  seat: string;
  removal_token?: string;
  codex?: boolean;
  local_ai?: boolean;
  local_ai_difficulty?: LocalAiLevel;
  personal_pilot?: boolean;
  personal_mine?: boolean;
  personal_delegated?: boolean;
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

export interface LocalAiSeatInput extends RoomDeckSource {
  name: string;
  difficulty?: LocalAiLevel;
  commander?: string;
  decklist?: string;
  source_url?: string;
  legality_confirmation?: string;
  replace_own_seat?: true;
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

export type OnlinePlayer = {
  id: string;
  display_name: string;
  friend?: boolean;
  discord_online?: boolean;
  offline?: boolean; // Legacy away-from-app marker, insufficient to confirm Discord presence.
  pod_ready?: PodReadiness;
};

export type StartingPlayer = "random" | "A" | "B" | "C" | "D";
export type MatchRules = "reference" | "native" | "native-priority";

export interface RoomStartOptions {
  first_player?: StartingPlayer;
  starting_life?: number;
  use_reviewed_card_data?: boolean;
  backend?: "reference" | "native";
  native_priority_controls?: boolean;
}

export interface CodexSeatSpeed {
  seat: string;
  ultrafast: boolean;
  ultrafast_available: boolean;
}
