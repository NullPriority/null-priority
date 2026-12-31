import { asList, asRecord } from "../CardSurface";
import { list, record } from "../choices.ts";
import type { JsonValue } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { tableSeat } from "../SeatLabel";

export const reviewTabs = ["cards", "preview"] as const;
export type ReviewTab = (typeof reviewTabs)[number];

export const cardColors = [
  ["W", "White"], ["U", "Blue"], ["B", "Black"], ["R", "Red"], ["G", "Green"],
  ["colorless", "Colorless"], ["multicolor", "Multicolor"],
] as const;

export const searchTypes = ["Artifact", "Battle", "Creature", "Enchantment", "Instant", "Kindred", "Land", "Planeswalker", "Sorcery"];

export type SearchRow = { name: string; colors: readonly JsonValue[] | undefined; types: string[]; mana: number | undefined };
export type CardLocation = { zone: string; owner?: string; controller?: string };

const choiceZones = [
  ["bf", "Battlefield"], ["hand", "Hand"], ["known_hand", "Hand"], ["known_top", "Library"],
  ["gy", "Graveyard"], ["ex", "Exile"], ["cmd", "Command zone"],
] as const;

export function projectedLabels(view: ProjectedView): Map<string, string> {
  const labels = new Map<string, string>();
  function walk(value: JsonValue | undefined) {
    if (Array.isArray(value)) {
      value.forEach(walk);
      return;
    }
    if (!value || typeof value !== "object") return;
    const { id, label, n, name } = value;
    const display = label ?? (n === "?" ? "Face-down card" : n) ?? name;
    if (typeof id === "string" && typeof display === "string") labels.set(id, display);
    Object.values(value).forEach(walk);
  }
  walk(view.state);
  walk(view.decision?.ctx);
  for (const seat of ["A", "B", "C", "D"]) labels.set(seat, `Seat ${seat}`);
  return labels;
}

export function projectedChoiceCards(view: ProjectedView): Map<string, JsonValue> {
  const cards = new Map<string, JsonValue>();
  const rows = Object.values(asRecord(view.state.players)).flatMap((player) =>
    ["bf", "hand", "gy", "ex", "cmd", "known_top", "known_hand"].flatMap((zone) =>
      asList(asRecord(player)[zone])),
  );
  for (const card of [...rows, ...asList(view.decision?.ctx.preview_cards)]) {
    const ref = asRecord(card).id;
    if (typeof ref === "string") cards.set(ref, card);
  }
  return cards;
}

export function choiceLocations(view: ProjectedView): Map<string, CardLocation> {
  const locations = new Map<string, CardLocation>();
  const untapOwnership = view.decision?.ctx.operation === "choose_untap_lands"
    ? record(view.decision.ctx.land_ownership) : {};
  for (const [seat, player] of Object.entries(record(view.state.players))) {
    for (const [zone, label] of choiceZones) {
      for (const value of list(record(player)[zone])) {
        const card = record(value);
        if (typeof card.id !== "string") continue;
        const ownership = record(untapOwnership[card.id]);
        const controller = zone === "bf" ? tableSeat(ownership.controller ?? card.ctl ?? seat) : undefined;
        const owner = tableSeat(ownership.owner ?? card.owner)
          ?? (zone !== "bf" || !tableSeat(card.ctl) ? tableSeat(seat) : undefined);
        locations.set(card.id, { zone: label, owner, controller });
      }
    }
  }
  return locations;
}

export function cardChoiceLabels(card: JsonValue | undefined, location: CardLocation | undefined) {
  const row = record(card);
  const counters = Object.entries(record(row.ctr)).filter(([, count]) => typeof count === "number" && count > 0);
  return [
    location?.owner ? "Owner Seat " + location.owner : "",
    location?.controller && location.controller !== location.owner ? "Controlled by Seat " + location.controller : "",
    location?.zone, location?.zone === "Battlefield" ? row.tap ? "Tapped" : "Untapped" : "",
    typeof row.at === "string" ? "Attached" : "",
    ...counters.slice(0, 2).map(([name, count]) => `${count} × ${name}`),
    counters.length > 2 ? `+${counters.length - 2} counter types` : "",
  ].filter((label): label is string => Boolean(label));
}

export function searchCardMetadata(card: JsonValue | undefined, name: string, definitions: ProjectedView["definitions"]): SearchRow {
  const object = asRecord(card);
  const definition = typeof object.cid === "string" ? definitions[object.cid] : undefined;
  const type = object.t ?? definition?.t;
  const colors = object.colors ?? definition?.colors;
  const mana = object.mv ?? definition?.mv;
  return {
    name, colors: Array.isArray(colors) ? colors : undefined,
    types: typeof type === "string" ? type.split("//").flatMap((face) => face.split(/[—–]/, 1)[0].trim().split(/\s+/)) : [],
    mana: typeof mana === "number" ? mana : undefined,
  };
}

export function matchesColor(colors: SearchRow["colors"], selected: string) {
  if (!selected) return true;
  if (!colors) return false;
  if (selected === "colorless") return colors.length === 0;
  if (selected === "multicolor") return colors.length > 1;
  return colors.includes(selected);
}
