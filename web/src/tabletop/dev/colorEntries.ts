import type { ProjectedView } from "../../protocol.ts";
import { scenario } from "./cardMotionScenarios.ts";
import { reviewFace } from "./fixtureRoster.ts";

// The order matches landingFor. The card itself, never this menu label,
// supplies the colors, cost and printed identity to the table.
export const colorEntries = [
  ["WU", "Azorius", "Azorius Guildmage"],
  ["UB", "Dimir", "Silas Renn, Seeker Adept"],
  ["BR", "Rakdos", "Grenzo, Dungeon Warden"],
  ["RG", "Gruul", "Atarka, World Render"],
  ["WG", "Selesnya", "Emmara, Soul of the Accord"],
  ["WB", "Orzhov", "Ashen Rider"],
  ["UR", "Izzet", "Brudiclad, Telchor Engineer"],
  ["BG", "Golgari", "Lathril, Blade of the Elves"],
  ["WR", "Boros", "Jor Kadeen, the Prevailer"],
  ["UG", "Simic", "Coiling Oracle"],
  ["WUG", "Bant", "Rafiq of the Many"],
  ["WUB", "Esper", "Sefris of the Hidden Ways"],
  ["UBR", "Grixis", "Sedris, the Traitor King"],
  ["BRG", "Jund", "Kresh the Bloodbraided"],
  ["WRG", "Naya", "Mayael the Anima"],
  ["WBG", "Abzan", "Anafenza, the Foremost"],
  ["WUR", "Jeskai", "Narset, Enlightened Master"],
  ["UBG", "Sultai", "Sidisi, Brood Tyrant"],
  ["WBR", "Mardu", "Zurgo Helmsmasher"],
  ["URG", "Temur", "Surrak Dragonclaw"],
  ["WUBR", "Artifice", "Breya, Etherium Shaper"],
  ["UBRG", "Chaos", "Yidris, Maelstrom Wielder"],
  ["WBRG", "Aggression", "Saskia the Unyielding"],
  ["WURG", "Altruism", "Kynaios and Tiro of Meletis"],
  ["WUBG", "Growth", "Atraxa, Praetors' Voice"],
  ["WUBRG", "Confluence", "Jodah, the Unifier"],
] as const;

export function returnToTheRanks(base: ProjectedView, lookup = reviewFace): [ProjectedView, ProjectedView] {
  const { before, after, add, event, motion, spell } = scenario(base, "multiple", undefined, lookup);
  const ranks = lookup("Return to the Ranks", "A980");
  const targets = ["Grizzly Bears", "Zulaport Cutthroat", "Emmara, Soul of the Accord", "Azorius Guildmage"]
    .map((name, index) => lookup(name, "A98" + (index + 1)));
  before.state.stack = [{ ...spell(ranks, targets.map(card => card.id)), x: targets.length, graveyard_interaction: true }];
  for (const card of targets) {
    add(before, "gy", card);
    add(after, "bf", { ...card, incarnation: 2, summoning_sick: 1 });
    // Each committed public move has its own receipt. The single entry
    // batch below records simultaneous arrival, independent of these paths.
    event("zone.move", motion("transfer", {
      ref: card.id, from: { seat: "A", zone: "gy" }, to: { seat: "A", zone: "bf" },
    }));
  }
  add(after, "gy", ranks);
  // A single resolution reports all four arrivals, each with its own
  // visible face, instead of a token pile or four sequential cast events.
  event("stack.resolve", {
    s: "Resolved Return to the Ranks.",
    source: { v: 1, kind: "spell", label: ranks.n },
    ...motion("stack", { ref: "S970", arrival: { zone: "gy", seat: "A", ref: ranks.id } }),
    entry_cues: { v: 1, cards: targets.map(card => ({ seat: "A", ref: card.id })) },
  });
  return [before, after];
}
