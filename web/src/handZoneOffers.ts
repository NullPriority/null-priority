import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { list, record } from "./choices.ts";

const zones = [
  ["gy", "Graveyard"], ["ex", "Exile"], ["cmd", "Command zone"], ["known_top", "Library"],
] as const;

export type HandZoneOffer = { card: JsonValue; actions: LegalAction[]; origin: string; seat: string; area?: string; zone: typeof zones[number][0] };

export function handZoneOffers(view: ProjectedView): Map<string, HandZoneOffer> {
  const decision = view.decision;
  const actor = decision?.actor;
  if (!actor || view.principal !== `pilot:${actor}`) return new Map();

  const byRef = new Map<string, LegalAction[]>();
  for (const action of decision.legal_actions) {
    if (!["cast", "activate", "play_land"].includes(action.action)) continue;
    const ref = action.card ?? action.source;
    if (typeof ref !== "string") continue;
    const actions = byRef.get(ref);
    if (actions) actions.push(action);
    else byRef.set(ref, [action]);
  }

  const offers = new Map<string, HandZoneOffer>();
  if (!byRef.size) return offers;
  const players = record(view.state.players);
  const hand = new Set(list(record(players[actor]).hand).map((card) => record(card).id));
  for (const [seat, player] of Object.entries(players)) {
    for (const [zone, label] of zones) {
      for (const card of list(record(player)[zone])) {
        const ref = record(card).id;
        if (typeof ref !== "string" || hand.has(ref) || offers.has(ref)) continue;
        const actions = byRef.get(ref);
        if (actions) offers.set(ref, {
          card, actions, zone, seat, origin: seat === actor ? label : `Seat ${seat}’s ${label.toLowerCase()}`,
        });
      }
    }
  }
  return offers;
}

// Presentation only. Rebuild from this pilot's current projection even
// while someone else holds priority. Never retain a past command or card.
export function tabletopHandZones(view: ProjectedView, issued: ReadonlyMap<string, HandZoneOffer>) {
  const pilot = view.principal.startsWith("pilot:") ? view.principal.slice(6) : "";
  const players = record(view.state.players);
  const visible = new Map<string, HandZoneOffer>();
  if (!pilot || !players[pilot]) return visible;
  const hints = record(view.state.action_explanations);
  for (const [seat, player] of Object.entries(players)) {
    for (const [zone, label] of zones) {
      for (const value of list(record(player)[zone])) {
        const card = record(value);
        if (typeof card.id !== "string" || typeof card.n !== "string" || !card.n || card.n === "?") continue;
        const offer = issued.get(card.id);
        const area = record(hints[card.id]).hand_area;
        const commander = zone === "cmd" && seat === pilot && !card.fd && (card.cmd === 1 || card.cmd === true);
        const persistent = commander || (zone === "gy" && area === "graveyard")
          || (zone === "ex" && ["exile", "adventure", "plot", "foretell"].includes(String(area)));
        if (!offer && !persistent) continue;
        // The command well handles other command-zone activations.
        const actions = zone === "cmd" ? offer?.actions.filter(action => action.action === "cast") : offer?.actions;
        if (!actions?.length && !persistent) continue;
        visible.set(card.id, {
          card: value, actions: actions ?? [], zone, seat, origin: offer?.origin ?? label,
          area: zone === "ex" && area === "adventure" ? "Adventure" :
            zone === "ex" && area === "plot" ? "Plot" : undefined,
        });
      }
    }
  }
  return visible;
}
