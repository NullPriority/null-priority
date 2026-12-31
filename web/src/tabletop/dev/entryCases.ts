import { list, record } from "../../choices.ts";
import type { ProjectedView } from "../../protocol.ts";
import { entries, arrivalStyles, type ArrivalStyle } from "../arrivalAppearance.ts";
import { landingFor } from "../motion/landingWeight.ts";
import { cardMotionFrames } from "./cardMotionCases.ts";
import { scenario } from "./cardMotionScenarios.ts";
import { colorEntries, returnToTheRanks } from "./colorEntries.ts";
import { reviewFace } from "./fixtureRoster.ts";

type Entry = {
  kind: "Entries"; group: string; key: string; id: string; title: string; durationMs: number;
  card?: string; commander?: boolean; arrival: ArrivalStyle;
};

const natural = [
  ["white", "Daybreak · White", "Serra Angel"],
  ["blue", "Riptide · Blue", "Curator of Mysteries"],
  ["black", "Mire · Black", "Dusk Mangler"],
  ["red", "Firebrand · Red", "Demanding Dragon"],
  ["green", "Wildwood · Green", "Dwynen, Gilt-Leaf Daen"],
  ["colorless", "Clockwork · Colorless", "Universal Automaton"],
] as const;

// Keep color and permanent type constant through the weight comparison.
const weight = [
  [0, "Ornithopter"], [1, "Universal Automaton"], [3, "Darksteel Myr"],
  [5, "Staunch Throneguard"], [7, "Meteor Golem"], [10, "Kozilek, Butcher of Truth"], [12, "Blightsteel Colossus"],
] as const;

function sample(key: string, group: string, title: string, card?: string, arrival: ArrivalStyle = "neutral",
    commander = false): Entry {
  return { key, group, title, card, commander, arrival, kind: "Entries", id: "entry/" + key, durationMs: 2750 };
}

export const entryCases: Entry[] = [
  ...natural.map(([key, title, name]) => sample(key, "Card colors", title, name)),
  ...colorEntries.map(([colors, name, card]) =>
    sample("mix-" + colors.toLowerCase(), ["", "", "Two colors", "Three colors", "Four colors", "Five colors"][colors.length], name + " · " + colors, card)),
  sample("commander-green", "Commanders", "Green commander", "Dwynen, Gilt-Leaf Daen", "neutral", true),
  sample("commander", "Commanders", "Three-color commander", "Sefris of the Hidden Ways", "neutral", true),
  ...weight.map(([mv, name]) => sample("mana-" + mv, "Mana value", mv + " mana · " + name, name)),
  ...arrivalStyles.filter(key => key !== "neutral").map(key =>
    sample("style-" + key, "Entry styles", entries[key].name, "Grizzly Bears", key)),
  sample("battle", "Other arrivals", "Battle · Invasion of Zendikar"),
  sample("land", "Other arrivals", "Land · Plains"),
  sample("multiple", "Other arrivals", "Return to the Ranks · Four creatures"),
  sample("tokens", "Other arrivals", "Token group · Three Soldiers"),
];

// Keep old review bookmarks working without extra copies in the list.
export function canonicalEntryId(id: string): string {
  switch (id) {
    case "entry/two": return "entry/mix-bg";
    case "entry/three": return "entry/mix-wub";
    case "entry/five": return "entry/mix-wubrg";
    default: return id;
  }
}

function entryByKey(key: string) {
  const id = canonicalEntryId("entry/" + key);
  return entryCases.find(c => c.id === id);
}

export function entryFrames(key: string, base: ProjectedView, lookup?: typeof reviewFace): [ProjectedView, ProjectedView] {
  const item = entryByKey(key);
  if (!item) throw Error("Unknown entry " + key);
  if (key === "multiple") return returnToTheRanks(base, lookup);
  if (!item.card) return cardMotionFrames(key, base, lookup);
  const { before, after, set, rows, resolve, spell } = scenario(base, key, item.title, lookup);
  const face = (lookup ?? reviewFace)(item.card, "A980");
  const card = item.commander ? { ...face, cmd: 1 } : face;
  // Keep exactly one copy of the chosen print. The commander has already
  // left the command zone when its spell is waiting on the stack.
  for (const frame of [before, after]) {
    for (const seat of Object.keys(record(frame.state.players))) {
      const zones = ["cmd", "bf", "gy", "ex"];
      if (frame.principal === "pilot:" + seat) zones.push("hand");
      for (const zone of zones) {
        const prior = rows(frame, zone, seat);
        const kept = prior.filter(c => c.n !== face.n && c.id !== face.id);
        if (kept.length !== prior.length) set(frame, zone, kept, seat);
      }
    }
    if (item.commander) set(frame, "cmd", []);
  }
  resolve(card, "bf");
  if (item.commander) before.state.stack = [{ ...spell(card), trace: { origin: "command" } }];
  return [before, after];
}

export function entryCaption(view: ProjectedView, key: string): string {
  const item = entryByKey(key);
  if (key === "multiple") return "Four creatures enter together";
  if (!item?.card) return "Other arrivals";
  const card = record(list(view.state.stack)[0]);
  const landing = landingFor(view, card, false);
  if (item.arrival !== "neutral") return entries[item.arrival].line;
  if (item.commander) return item.card + " · Commander impact";
  if (item.group === "Mana value") return landing.value >= 10 ? "Colorless · Maximum weight" : "Colorless · Mana value " + landing.value;
  return item.card + " · Mana value " + landing.value;
}
