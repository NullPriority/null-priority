import type { ProjectedView } from "../protocol";
import type { JsonValue } from "../generated/protocol";
import { selectedPrint } from "./selectedPrints.ts";

export function isStarterRoom(room?: string) {
  try { return !!room && localStorage.getItem("np:starter:" + room) === "1"; }
  catch { return false; }
}

// Decorate visible cards only. Preserve raw packets for patching, hashing and replay.
function withArt(value: JsonValue): JsonValue {
  if (!value || typeof value !== "object" || Array.isArray(value)
    || value.fd || value.hidden || value.tok || value.printing || value.custom_art) return value;
  const id = typeof value.cid === "string" ? value.cid : value.n;
  const art = typeof id === "string" && selectedPrint(id);
  return art ? { ...value, printing: art.printing } : value;
}

function zones(record: Record<string, JsonValue>, keys: string[]) {
  const result = { ...record };
  for (const key of keys) {
    const cards = record[key];
    if (Array.isArray(cards)) result[key] = cards.map(withArt);
  }
  return result;
}

export function tutorialView(view: ProjectedView): ProjectedView {
  const state = zones(view.state, ["stack"]);
  const players = state.players;
  if (players && typeof players === "object" && !Array.isArray(players)) {
    state.players = Object.fromEntries(Object.entries(players).map(([seat, player]) => [
      seat, player && typeof player === "object" && !Array.isArray(player)
        ? zones(player, ["bf", "hand", "gy", "ex", "cmd", "known_top", "known_hand"]) : player,
    ]));
  }
  const decision = view.decision;
  return { ...view, state, decision: decision && {
    ...decision, ctx: zones(decision.ctx, ["preview_cards"]),
  } };
}
