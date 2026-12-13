import type { CodexSeatInput } from "../api";
import { captain, deckName, krenkoDeck } from "./editor/krenko.ts";

export type Starter = {
  name: string; commander: string; plan: string; style: string; cid: string; list: string;
};

function list(land: string, cards: string[]) {
  return [(99 - cards.length) + " " + land, ...cards.map(card => "1 " + card)].join("\n");
}

// Submit room copies, leaving the player's library and the editor lesson untouched.
export const starters: Starter[] = [
  {
    name: "Tall Timber", commander: "Goreclaw, Terror of Qal Sisma", style: "Ramp", cid: "befb211f",
    plan: "Ramp into creatures with power 4 or greater. Attack with Goreclaw to give them trample.",
    list: list("Forest", [
      "Llanowar Elves", "Elvish Mystic", "Fyndhorn Elves", "Arbor Elf",
      "Sakura-Tribe Elder", "Rampant Growth", "Cultivate", "Kodama's Reach",
      "Explosive Vegetation", "Wood Elves", "Farhaven Elf", "Druid of the Cowl",
      "Elvish Visionary", "Wall of Blossoms", "Garruk's Packleader", "Garruk's Uprising",
      "Beast Whisperer", "Harmonize", "Return of the Wildspeaker", "Shamanic Revelation",
      "Hunter's Insight", "Llanowar Visionary", "Rabid Bite", "Bite Down",
      "Prey Upon", "Naturalize", "Return to Nature", "Broken Wings",
      "Beast Within", "Reclamation Sage", "Giant Growth", "Titanic Growth",
      "Snakeskin Veil", "Overrun", "Colossal Dreadmaw", "Rumbling Baloth",
      "Vorstclaw", "Craw Wurm", "Gigantosaurus", "Leatherback Baloth",
      "Baloth Gorger", "Pelakka Wurm", "Terastodon", "Blanchwood Armor",
      "Garruk's Companion", "Silverback Shaman", "Nessian Courser", "Centaur Courser",
      "Thorn Elemental", "Bristling Boar", "Llanowar Tribe", "Ghalta, Primal Hunger",
      "Rampaging Baloths", "Greater Sandwurm", "Colossal Majesty", "Runeclaw Bear",
      "Sedge Scorpion", "Duskdale Wurm", "Giant Spider",
    ]),
  },
  {
    name: "Skywriting", commander: "Talrand, Sky Summoner", style: "Spells", cid: "ea1eb902",
    plan: "Make a flying Drake each time you cast an instant or sorcery. Keep mana open for responses.",
    list: list("Island", [
      "Opt", "Consider", "Ponder", "Preordain",
      "Brainstorm", "Think Twice", "Anticipate", "Chart a Course",
      "Divination", "Concentrate", "Deep Analysis", "Treasure Cruise",
      "Winged Words", "Quick Study", "Inspiration", "Frantic Search",
      "Fact or Fiction", "Counterspell", "Negate", "Essence Scatter",
      "Cancel", "Disdainful Stroke", "Exclude", "Unwind",
      "Unsummon", "Into the Roil", "Blink of an Eye", "Disperse",
      "Boomerang", "Aetherize", "Whelming Wave", "Evacuation",
      "Resculpt", "Reality Shift", "Rapid Hybridization", "Pongify",
      "Ravenform", "Talrand's Invocation", "Windstorm Drake", "Air Elemental",
      "Cloudkin Seer", "Mulldrifter", "Archaeomancer", "Murmuring Mystic",
      "Sky Diamond", "Sapphire Medallion", "Mind Stone", "Arcane Signet",
      "Sol Ring", "Prismatic Lens", "Thought Vessel", "Wayfarer's Bauble",
      "Worn Powerstone", "Dreamstone Hedron", "Aven Wind Mage", "Air Servant",
      "Welkin Tern", "Wind Drake",
    ]),
  },
  {
    name: "Steel and Sky", commander: "Isamaru, Hound of Konda", style: "Equipment", cid: "cfb756dd",
    plan: "Play your commander early, equip it and clear blockers. A single commander can win through combat damage.",
    list: list("Plains", [
      "Bonesplitter", "Short Sword", "Trusty Machete", "Leonin Scimitar",
      "Darksteel Axe", "Heirloom Blade", "Maul of the Skyclaves", "Sword of Vengeance",
      "Loxodon Warhammer", "Whispersilk Cloak", "Blackblade Reforged", "Explorer's Scope",
      "Mask of Memory", "Skullclamp", "Armory of Iroas", "Vulshok Morningstar",
      "Accorder's Shield", "Kor Duelist", "Sram, Senior Edificer", "Puresteel Paladin",
      "Kor Outfitter", "Danitha Capashen, Paragon", "Stone Haven Outfitter", "Inspiring Overseer",
      "Spirited Companion", "Wall of Omens", "Thraben Inspector", "Welcoming Vampire",
      "Knight of the White Orchid", "Solemn Simulacrum", "Mother of Runes", "Angelic Gift",
      "Ethereal Armor", "All That Glitters", "Holy Strength", "Gods Willing",
      "Shelter", "Blacksmith's Skill", "Disenchant", "Swords to Plowshares",
      "Path to Exile", "Pacifism", "Banishing Light", "Oblivion Ring",
      "Wrath of God", "Day of Judgment", "Generous Gift", "Sol Ring",
      "Marble Diamond", "Mind Stone", "Arcane Signet", "Wayfarer's Bauble",
      "Serra Angel", "Savannah Lions", "White Knight", "Leonin Skyhunter",
      "Youthful Knight", "Inspiring Captain", "Stormfront Pegasus",
    ]),
  },
  {
    name: deckName, commander: captain, style: "Aggro", cid: "68418069",
    plan: "Build a Goblin army. Use Krenko to double it before attacking with the whole team.",
    list: krenkoDeck().filter(e => e.board === "mainboard").map(e => e.quantity + " " + e.name).join("\n"),
  },
];

export const modelId = "gpt-6.3-astra";
export function starterInput(deck: Starter): CodexSeatInput {
  return {
    name: deck.name, commander: deck.commander, decklist: deck.list,
    model: modelId, reasoning_effort: "low", ultrafast: false,
    instructions: "Play a friendly teaching game. " + deck.plan
      + " Make purposeful plays with simple lines. Avoid lockouts and repeated loops. Play to win fairly."
      + " Use priority stops to skip empty windows. Keep meaningful responses available. Never disclose hidden cards.",
  };
}

export function pairings(mine: Starter, opponent: Starter, seats: 2 | 4) {
  if (!starters.includes(mine) || !starters.includes(opponent) || mine === opponent) throw Error("Choose two different decks.");
  return [mine, opponent, ...starters.filter(deck => deck !== mine && deck !== opponent)].slice(0, seats);
}
