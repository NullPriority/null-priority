import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import type { InspectionScope } from "./inspectionState.ts";

export type InspectableCard = Readonly<{ card: JsonValue; incarnation: string; scope: InspectionScope }>;

export function inspectableCards(view: ProjectedView) {
  const main = new Map<string, InspectableCard>();
  const companion = new Map<string, InspectableCard>();
  const publicZones = ["bf", "cmd", "gy", "ex"];
  const pilot = view.principal.startsWith("pilot:") ? view.principal.slice(6) : "";
  for (const [seat, player] of Object.entries(record(view.state.players))) {
    const zones = seat === pilot
      ? [...publicZones, "hand", "known_top", "known_hand"]
      : [...publicZones, "known_top", "known_hand"];
    for (const zone of zones) {
      for (const card of list(record(player)[zone])) {
        const row = record(card);
        if (typeof row.id !== "string") continue;
        const incarnation = [seat, zone, row.id, row.cid, row.fd ?? false].join(":");
        main.set(row.id, { card, incarnation, scope: "main" });
        if (publicZones.includes(zone) && !row.fd && row.n !== "?") {
          companion.set(row.id, { card, incarnation, scope: "public-companion" });
        }
      }
    }
  }
  for (const card of list(view.state.stack)) {
    const row = record(card);
    if (typeof row.id === "string") {
      main.set(row.id, { card, incarnation: "stack:" + row.id, scope: "main" });
      if (!row.fd && row.n !== "?") companion.set(row.id, { card, incarnation: "stack:" + row.id, scope: "public-companion" });
    }
  }
  const choices = new Map(main);
  if (view.decision) {
    for (const card of list(view.decision.ctx.preview_cards)) {
      const row = record(card);
      if (typeof row.id === "string" && !main.has(row.id)) {
        choices.set(row.id, { card, incarnation: view.decision.id + ":" + row.id, scope: "private-choice" });
      }
    }
  }
  return { main, companion, choices };
}
