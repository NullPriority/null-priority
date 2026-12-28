import { DEFAULT_SYSTEM_COLORS } from "../../account/systemColors";
import { useState } from "react";
import { asRecord } from "../../CardSurface";
import type { GameLifecycle, Guest } from "../../api";
import type { ProjectedView } from "../../protocol";
import type { AccountTableSettings } from "../../gameSession/types";
import { DEFAULT_TABLE_COLORS, DEFAULT_TABLE_PREFERENCES, type TableColors, type TablePreferences } from "../../tablePreferences";

export const gameId = "offline-table-review";
const date = "2000-01-01T00:00:00Z";
export const guest: Guest = { guest_id: "offline-review", display_name: "Reviewer", expires_at: date };

export function useReviewPreferences(): AccountTableSettings {
  const [preferences, updatePreferences] = useState<TablePreferences>({ ...DEFAULT_TABLE_PREFERENCES, autoPass: false });
  const [colors, updateColors] = useState<TableColors>(DEFAULT_TABLE_COLORS);
  return { preferences, updatePreferences, colors, updateColors, systemColors: DEFAULT_SYSTEM_COLORS,
    updateSystemColors() {}, ready: true, problem: false, saving: false, retry() {} };
}

export function lifecycleFor(view: ProjectedView): GameLifecycle {
  const turn = asRecord(view.state.turn);
  const seat = view.principal.startsWith("pilot:") ? view.principal.slice(6) : null;
  return {
    game_id: gameId, room_id: gameId, format_profile: "commander", status: "active",
    state_revision: view.viewRevision, seat, spectator: seat === null, role: seat ? "player" : "spectator",
    owner: false, can_stop: false, can_resume: false, can_rewind: false, created_at: date, updated_at: date,
    turn_sequence: Number(turn.seq ?? 1), active_player: String(turn.active ?? view.decision?.actor ?? "A"),
    phase: String(turn.phase ?? "precombat_main"), step: String(turn.step ?? "main"),
    pending_principals: view.decision ? ["pilot:" + view.decision.actor] : [], game_over: false, winner: null,
    draw: false, pause_reason: null, commands: 0, decisions: view.decision ? 1 : 0, events: view.events.length,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
      last_authoritative_seconds: null, last_derived_review_seconds: null },
  };
}
