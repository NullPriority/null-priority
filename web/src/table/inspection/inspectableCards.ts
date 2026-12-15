import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import type { InspectionScope } from "./inspectionState.ts";

export type InspectableCard = Readonly<{ card: JsonValue; incarnation: string; scope: InspectionScope }>;

// A spectator or an empty-handed player can keep reading a resolved
// spell. Reacquire its current public face on every projection. Never
// retain the old stack value, a log label, or a private preview.
function resolvedFace(view: ProjectedView, publicCards: ReadonlyMap<string, InspectableCard>) {
  for (let i = view.events.length - 1; i >= 0; i--) {
    const event = view.events[i];
    if (event.c !== "stack.resolve" || event.pub !== true) continue;
    const motion = record(event.motion);
    if (record(event.source).kind !== "spell" || motion.v !== 1 || motion.kind !== "stack") return;
    const { ref, seat, zone } = record(motion.arrival);
    if (typeof ref !== "string" || typeof seat !== "string" || !seat
      || typeof zone !== "string" || !["bf", "gy", "ex", "cmd"].includes(zone)) return;
    const card = publicCards.get(ref)?.card;
    if (!card || !record(card).cid || !record(card).n || record(card).phased_out) return;
    const player = record(record(view.state.players)[seat]);
    return list(player[zone]).includes(card) ? card : undefined;
  }
}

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
  return { main, companion, choices, resolved: resolvedFace(view, companion) };
}

// Resolve against this projection on every render. A card disappearing
// during payment or an Alt lock must not leave its previous face behind.
export function readerCards({ inspection, tabletop, visibleCards, stack, pinnedRef, inspected, choice,
  abilityRef, fallback }: {
  inspection: { locked: boolean; card?: JsonValue; readingCard?: JsonValue };
  tabletop: boolean;
  visibleCards: ReadonlyMap<string, JsonValue>;
  stack: readonly JsonValue[];
  pinnedRef?: string | null;
  inspected: JsonValue | null;
  choice?: JsonValue;
  abilityRef?: string;
  fallback?: JsonValue;
}) {
  const row = record(inspected);
  const activity = row.activity === true ? inspected : null;
  const visible = (ref: string) => stack.find(item => record(item).id === ref) ?? visibleCards.get(ref);
  const pinnedCard = pinnedRef ? visible(pinnedRef) ?? (pinnedRef === row.id ? activity : null) : null;
  // A deliberate hover or pin wins. While selecting or paying, keep the
  // source in the reader even if a different spell is on top of the stack.
  const source = tabletop && abilityRef ? visibleCards.get(abilityRef) : undefined;
  const inspectionTarget = inspection.locked ? inspection.card ?? null
    : inspection.card ?? choice ?? source ?? activity ?? (tabletop ? stack[0] : undefined)
    ?? inspection.readingCard ?? (typeof row.id === "string" ? visible(row.id) : undefined)
    ?? fallback ?? null;
  return { pinnedCard, inspectionTarget };
}
