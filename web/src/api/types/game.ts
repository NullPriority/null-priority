import type { JsonValue } from "../../generated/protocol";
import type { TurnClockSnapshot } from "../../TurnClock";
import type { TableVisibility } from "./profile.ts";
import type { CodexSeatSpeed } from "./rooms.ts";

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
  runtime?: "native";
  native_pilot_recovery_required?: boolean;
  native_priority_controls?: boolean;
  campaign?: boolean;
  table_map?: string;
  timeline_id?: string | null;
  rewind?: RewindProposalState;
  practice?: { setup_id: string; name: string; blocked: boolean; lesson?: "duel" | "table" | import("../../tutorials/board/positions").Topic };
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
  can_rewind?: boolean;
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
  time?: { revision: number; turn: number; active?: string; phase: string; step: string };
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
