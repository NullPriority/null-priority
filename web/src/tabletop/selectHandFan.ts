import { record } from "../choices.ts";
import type { JsonValue, LegalAction } from "../generated/protocol";
import type { HandZoneOffer } from "../handZoneOffers";
import { releaseLabel } from "./handDrop.ts";
import { cardActionCost } from "../tablePresentation.ts";
import type { FanEntry } from "./Fan";
import type { ProjectedView } from "../protocol";

export type HandFanEntry = FanEntry & Readonly<{
  card: JsonValue;
  costs: readonly string[];
  seat: string;
  zone?: HandZoneOffer["zone"];
  area?: string;
}>;

function offerArea(offer: HandZoneOffer): string {
  if (offer.zone === "cmd") return "Command";
  if (offer.zone === "gy") return "Graveyard";
  if (offer.zone === "known_top") return "Library";
  if (record(offer.card).foretold === true) return "Foretell";
  const proven = offer.actions.find(action => action.offer_area === "adventure" || action.offer_area === "plot");
  return proven?.offer_area === "adventure" ? "Adventure" : proven?.offer_area === "plot" ? "Plot" : "Exile";
}

function offerOrder(offers: ReadonlyMap<string, HandZoneOffer>, previous: readonly string[]) {
  const refs = new Set(offers.keys());
  const retained = previous.filter(ref => refs.delete(ref));
  return [...retained, ...refs];
}

// A spell without a payable offer has no price quote. Preview only fixed,
// public graveyard reductions. Never use this estimate to authorize a cast.
function graveyardPreview(printed: string, rules: unknown, graveyard: readonly JsonValue[],
  definitions: ProjectedView["definitions"]) {
  const cost = /^\{(\d+)\}((?:\{[WUBRGC]\})*)$/.exec(printed);
  const reduction = typeof rules === "string" &&
    /^This spell costs \{(\d+)\} less to cast for each (artifact|creature|enchantment|instant|land|planeswalker|sorcery) card in your graveyard\.$/im.exec(rules);
  if (!cost || !reduction) return printed;
  const type = reduction[2].toLowerCase();
  let remaining = Number(cost[1]);
  for (const entry of graveyard) {
    const card = record(entry);
    if (card.fd || card.n === "?" || card.tok) continue;
    const definition = typeof card.cid === "string" ? definitions[card.cid] : undefined;
    const front = Array.isArray(definition?.faces) ? record(definition.faces[0]) : {};
    const types = String(front.t ?? card.t ?? definition?.t ?? "").split("—", 1)[0].toLowerCase().split(/\s+/);
    if (types.includes(type)) remaining -= Number(reduction[1]);
    if (remaining <= 0) return cost[2] || "{0}";
  }
  return "{" + remaining + "}" + cost[2];
}

export function selectHandFan(
  hand: readonly JsonValue[],
  offers: ReadonlyMap<string, HandZoneOffer>,
  previousOffers: readonly string[],
  seat: string,
  actionsForCard: (ref: string) => readonly LegalAction[],
  definitions: ProjectedView["definitions"] = {},
  graveyard: readonly JsonValue[] = [],
) {
  const cards: HandFanEntry[] = [];
  const used = new Set<string>();
  function add(card: JsonValue, owner: string, origin: string, actions: readonly LegalAction[], offer?: HandZoneOffer) {
    const row = record(card);
    if (typeof row.id !== "string" || used.has(row.id)) return;
    used.add(row.id);
    const costs = [...new Set(actions.map(action => cardActionCost([action])).filter(Boolean))];
    const faces=actions.length===2 && actions.every(action=>action.action==="cast" && typeof action.face==="string")
      && actions[0].face!==actions[1].face && actions[0].card===actions[1].card;
    const offeredCost = !offer ? "" : faces && costs.length && costs.every(value=>/^(?:\{[\w/]+\})+$/.test(value))
      ? costs.join(" / ") : cardActionCost(actions);
    const availability = offeredCost ? undefined : actions.length === 0 ? "No action available"
      : actions.length > 1 ? "Choose an action" : costs[0] ?? "Action available";
    const definition = typeof row.cid === "string" ? definitions[row.cid] : undefined;
    const face = Array.isArray(definition?.faces) ? record(definition.faces[Number(row.face ?? 0)]) : {};
    const printed = face.m ?? definition?.m ?? row.m;
    // A quote represents this decision only. Keep printed X, hybrid choices,
    // and target-dependent pricing when the rules haven't settled on one cost.
    const casts = actions.filter(action=>action.action==="cast");
    const quote = cardActionCost(casts).split(" · ")[0];
    const cost = !offer && !casts.length && typeof printed === "string"
      ? graveyardPreview(printed, face.o ?? definition?.o ?? row.o, graveyard, definitions)
      : typeof printed==="string" && /^(?:\{[0-9WUBRGC]+\})+$/.test(printed)
      && /^(?:\{[0-9WUBRGC]+\})+$/.test(quote) ? quote : printed;
    cards.push({
      id: row.id,
      name: typeof row.n === "string" && row.n !== "?" ? row.n : "Card",
      origin, availability, card, offered: Boolean(offer), offeredCost: offeredCost || undefined, playable: actions.length > 0,
      dropHint: releaseLabel(actions),
      castable: actions.some(action => action.action === "cast"), zone: offer?.zone, area: offer && offerArea(offer), seat: owner, costs,
      manaCost: !offer && !row.fd && row.n !== "?" && typeof cost === "string" ? cost : undefined,
    });
  }
  for (const card of hand) {
    const ref = record(card).id;
    if (typeof ref === "string") add(card, seat, `${seat} · Hand`, actionsForCard(ref));
  }
  const extras = offerOrder(offers, previousOffers);
  for (const ref of extras) {
    const offer = offers.get(ref);
    // A command-zone activation alone is not permission to cast this
    // commander. The command well still handles its other abilities.
    if (!offer || (offer.zone === "cmd" && !offer.actions.some(action => action.action === "cast"))) continue;
    add(offer.card, offer.seat, `${offer.seat} · ${offerArea(offer)}`, offer.actions, offer);
  }
  return { cards, extras };
}
