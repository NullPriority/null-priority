import type { DeckBracket, EditableDeckEntry } from "./api";
import policy from "../../server/commander-brackets.json" with { type: "json" };
import { normalize, reference } from "./deckComboReference.ts";

export const bracketNames = policy.names;
export const bracketSource = policy.source;
const fast = "Permanent Fast Mana";
const front = (name: string) => normalize(name.split(/\s*\/\/\s*/, 1)[0]);
const categories = new Map(Object.entries(policy.gameChangers).flatMap(([category, cards]) =>
  cards.map(name => [front(name), category] as const)));

// Illustrative, not exhaustive. Wizards' original examples include Winter Orb and Blood Moon.
// https://magic.wizards.com/en/news/announcements/introducing-commander-brackets-beta
const denial = new Set([
  "Armageddon", "Ruination", "Sunder", "Winter Orb", "Blood Moon", "Magus of the Moon",
  "Ravages of War", "Catastrophe", "Jokulhaups", "Obliterate", "Decree of Annihilation",
  "Boom", "Devastation", "Back to Basics", "Rising Waters", "Static Orb", "Worldfire",
  "Fall of the Thran", "Global Ruin", "Wake of Destruction", "Wildfire", "Destructive Force",
].map(normalize));
const turns = new Set([
  "Time Warp", "Temporal Manipulation", "Capture of Jingzhou", "Walk the Aeons", "Time Stretch",
  "Expropriate", "Nexus of Fate", "Temporal Mastery", "Temporal Trespass", "Alrund's Epiphany",
  "Final Fortune", "Last Chance", "Warrior's Oath", "Time Sieve", "Karn's Temporal Sundering",
  "Beacon of Tomorrows", "Part the Waterveil", "Notorious Throng",
  "Lighthouse Chronologist", "Medomai the Ageless", "Magistrate's Scepter",
  "Gonti's Aether Heart", "Timesifter", "Temporal Extortion",
].map(normalize));
const pairs = [
  ...reference.filter(line => line.cards.length === 2).map(line => line.cards),
  ["Thassa's Oracle", "Tainted Pact"], ["Walking Ballista", "Heliod, Sun-Crowned"],
  ["Exquisite Blood", "Sanguine Bond"], ["Exquisite Blood", "Vito, Thorn of the Dusk Rose"],
  ["Kiki-Jiki, Mirror Breaker", "Zealous Conscripts"], ["Kiki-Jiki, Mirror Breaker", "Pestermite"],
  ["Kiki-Jiki, Mirror Breaker", "Deceiver Exarch"], ["Devoted Druid", "Vizier of Remedies"],
  ["Mikaeus, the Unhallowed", "Triskelion"], ["Painter's Servant", "Grindstone"],
  ["Rest in Peace", "Helm of Obedience"], ["Mindcrank", "Bloodchief Ascension"],
];

export function assessBracket(entries: Pick<EditableDeckEntry, "board" | "name" | "quantity">[]) {
  const names = new Set<string>();
  const hits: {name: string; category: string; quantity: number}[] = [];
  const landDenial: string[] = [];
  const extraTurns: string[] = [];
  let size = 0, commanders = 0, total = 0, fastCount = 0;
  for (const {name, board, quantity} of entries) {
    if ((board !== "commander" && board !== "mainboard") || quantity <= 0 || !name.trim()) continue;
    const key = front(name);
    size += quantity;
    if (board === "commander") commanders += quantity;
    names.add(key);
    const category = categories.get(key);
    if (category) {
      hits.push({name, quantity, category});
      total += quantity;
      if (category === fast) fastCount += quantity;
    }
    if (denial.has(key)) landDenial.push(name);
    if (turns.has(key)) extraTurns.push(name);
  }
  const combos = pairs.filter(pair => pair.every(name => names.has(front(name))));
  if (names.has("panoptic mirror")) {
    for (const card of extraTurns) {
      if (["time warp", "temporal manipulation", "capture of jingzhou"].includes(front(card))) {
        combos.push(["Panoptic Mirror", card]);
      }
    }
  }
  const minimum: DeckBracket = total > 6 || fastCount > 3 ? 5 : fastCount || total > 3 ? 4 : total ? 3 : 1;
  const review: DeckBracket = landDenial.length ? 5 : combos.length || extraTurns.length > 1
    || names.has("time stretch") ? 4 : 1;
  return { size, partial: size !== 100 || !commanders, hits, total, fastCount, minimum, review,
    landDenial, extraTurns, combos };
}
