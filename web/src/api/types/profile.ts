import { nativeDisplayRule } from "../../nativeBrowserRules.ts";
import type { GameLifecycle } from "./game.ts";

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
export type ProfileFriend = Friendship & { expires_at?: string; display_name: string; profile_id: string | null };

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
  can_use_keeper?: boolean;
  guest_id: string;
  display_name: string;
  expires_at: string;
  discord_linked?: boolean;
  avatar_url?: string | null;
  banner_url?: string | null;
  linked_methods?: ("discord" | "google" | "apple" | "email")[];
}

export interface RecentGame {
  game_id: string;
  room_id: string;
  status: GameLifecycle["status"] | "waiting";
  created_at: string;
  format_profile: string;
  open_block?: GameOpenBlock;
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
  browser: { served_by_server: boolean; show_campaign?: boolean; native_matches?: boolean; native_priority_controls?: boolean };
}
