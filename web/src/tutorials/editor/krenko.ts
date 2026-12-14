import type { CatalogDeckCard, EditableDeckEntry } from "../../api";

export const captain = "Krenko, Mob Boss";
export const deckName = "Krenko’s Rally";
export const roles = ["Land", "Ramp", "Draw", "Interaction", "Threat", "Finisher"] as const;

type Role = typeof roles[number] | "Commander";
// A small teaching catalog. Compact costs here contain only generic and red symbols.
import { selectedPrint } from "../selectedPrints.ts";
const picks: [Role, string, string, string, string?][] = [
  ["Commander", captain, "2RR", "Legendary Creature — Goblin Warrior"],
  ["Land", "Mountain", "", "Basic Land — Mountain", "R"],
  ["Ramp", "Sol Ring", "1", "Artifact", "C"],
  ["Ramp", "Arcane Signet", "2", "Artifact", "WUBRG"],
  ["Ramp", "Mind Stone", "2", "Artifact", "C"],
  ["Ramp", "Fire Diamond", "2", "Artifact", "R"],
  ["Ramp", "Fellwar Stone", "2", "Artifact", "WUBRG"],
  ["Ramp", "Wayfarer's Bauble", "1", "Artifact"],
  ["Ramp", "Prismatic Lens", "2", "Artifact", "WUBRGC"],
  ["Ramp", "Worn Powerstone", "3", "Artifact", "C"],
  ["Ramp", "Skirk Prospector", "R", "Creature — Goblin", "R"],
  ["Draw", "Thrill of Possibility", "1R", "Instant"],
  ["Draw", "Faithless Looting", "R", "Sorcery"],
  ["Draw", "Tormenting Voice", "1R", "Sorcery"],
  ["Draw", "Cathartic Reunion", "1R", "Sorcery"],
  ["Draw", "Reckless Impulse", "1R", "Sorcery"],
  ["Draw", "Wrenn's Resolve", "1R", "Sorcery"],
  ["Draw", "Light Up the Stage", "2R", "Sorcery"],
  ["Draw", "Outpost Siege", "3R", "Enchantment"],
  ["Draw", "Goblin Ringleader", "3R", "Creature — Goblin"],
  ["Draw", "Skullclamp", "1", "Artifact — Equipment"],
  ["Interaction", "Lightning Bolt", "R", "Instant"],
  ["Interaction", "Abrade", "1R", "Instant"],
  ["Interaction", "Chaos Warp", "2R", "Instant"],
  ["Interaction", "Vandalblast", "R", "Sorcery"],
  ["Interaction", "Goblin Cratermaker", "1R", "Creature — Goblin Warrior"],
  ["Interaction", "Goblin Trashmaster", "2RR", "Creature — Goblin Warrior"],
  ["Interaction", "Goblin Chainwhirler", "RRR", "Creature — Goblin Warrior"],
  ["Interaction", "Mogg Fanatic", "R", "Creature — Goblin"],
  ["Interaction", "Flame Slash", "R", "Sorcery"],
  ["Interaction", "Shock", "R", "Instant"],
  ["Threat", "Goblin Instigator", "1R", "Creature — Goblin Rogue"],
  ["Threat", "Mogg War Marshal", "1R", "Creature — Goblin Warrior"],
  ["Threat", "Dragon Fodder", "1R", "Sorcery"],
  ["Threat", "Krenko's Command", "1R", "Sorcery"],
  ["Threat", "Hordeling Outburst", "1RR", "Sorcery"],
  ["Threat", "Siege-Gang Commander", "3RR", "Creature — Goblin"],
  ["Threat", "Goblin Piledriver", "1R", "Creature — Goblin Warrior"],
  ["Threat", "Foundry Street Denizen", "R", "Creature — Goblin Warrior"],
  ["Threat", "Goblin Arsonist", "R", "Creature — Goblin Shaman"],
  ["Threat", "Raging Goblin", "R", "Creature — Goblin Berserker"],
  ["Threat", "Goblin Motivator", "R", "Creature — Goblin Warrior"],
  ["Threat", "Goblin Sledder", "R", "Creature — Goblin"],
  ["Threat", "Goblin Bushwhacker", "R", "Creature — Goblin Warrior"],
  ["Threat", "Goblin Warchief", "1RR", "Creature — Goblin Warrior"],
  ["Threat", "Goblin Chieftain", "1RR", "Creature — Goblin"],
  ["Threat", "Goblin King", "1RR", "Creature — Goblin"],
  ["Threat", "Goblin Matron", "2R", "Creature — Goblin"],
  ["Threat", "Goblin Recruiter", "1R", "Creature — Goblin"],
  ["Threat", "Goblin Rabblemaster", "2R", "Creature — Goblin Warrior"],
  ["Threat", "Krenko, Tin Street Kingpin", "2R", "Legendary Creature — Goblin"],
  ["Threat", "Legion Warboss", "2R", "Creature — Goblin Soldier"],
  ["Threat", "Wily Goblin", "RR", "Creature — Goblin Pirate", "WUBRG"],
  ["Threat", "Fanatical Firebrand", "R", "Creature — Goblin Pirate"],
  ["Threat", "Gempalm Incinerator", "2R", "Creature — Goblin"],
  ["Finisher", "Impact Tremors", "1R", "Enchantment"],
  ["Finisher", "Goblin Bombardment", "1R", "Enchantment"],
  ["Finisher", "Raid Bombardment", "2R", "Enchantment"],
  ["Finisher", "Shared Animosity", "2R", "Enchantment"],
  ["Finisher", "Fervor", "2R", "Enchantment"],
  ["Finisher", "Hammer of Purphoros", "1RR", "Legendary Enchantment Artifact"],
  ["Finisher", "Goblin War Strike", "R", "Sorcery"],
  ["Finisher", "Trumpet Blast", "2R", "Instant"],
  ["Finisher", "Burn Bright", "2R", "Instant"],
  ["Finisher", "Rally the Forces", "2R", "Instant"],
];

export const catalog: CatalogDeckCard[] = picks.map(([, name, cost, type_line, mana = ""]) => ({
  name, cid: selectedPrint(name)?.cid ?? "", type_line, produced_mana: [...mana],
  mana_cost: cost.replace(/./g, "{$&}"),
  mana_value: [...cost].reduce((sum, token) => sum + (token === "R" ? 1 : Number(token)), 0),
  color_identity: cost.includes("R") || name === "Mountain" || name === "Fire Diamond" ? ["R"] : [],
}));
export const details = Object.fromEntries(catalog.map((card) => [card.name, card]));

export function krenkoDeck(): EditableDeckEntry[] {
  return picks.map(([role, name]) => ({
    name, printing:selectedPrint(name)?.printing, quantity: name === "Mountain" ? 36 : 1, tags: role === "Commander" ? [] : [role],
    board: role === "Commander" ? "commander" : "mainboard",
  }));
}
