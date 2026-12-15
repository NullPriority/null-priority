// Authored teaching positions only. There is no match, principal, capability or rules engine here.
function card(name: string, cid: string, cost: string, type: string, lesson: string, stats?: string) {
  return { name, cid, cost, type, lesson, stats };
}

export const cards = {
  forest: card("Forest", "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6", "", "Basic land", "Play this land for free. Once it’s on the battlefield, tap it to make one green mana."),
  elf: card("Llanowar Elves", "68954295-54e3-4303-a6bc-fc4547a4e3a3", "{G}", "Creature", "Costs one green mana. Starting on your next turn, it can tap to make one green mana too.", "1/1"),
  growth: card("Giant Growth", "5748ebf1-24e3-499d-ab7c-c2cebd462a24", "{G}", "Instant", "One creature gets +3/+3 this turn."),
  bear: card("Runeclaw Bear", "ec49dfcf-d16d-4621-af4b-4a6f09043221", "{1}{G}", "Creature", "A simple attacker or blocker.", "2/2"),
  baloth: card("Rumbling Baloth", "3191c6ca-4d25-4ba3-bfe1-4aeab1295573", "{2}{G}{G}", "Creature", "Two green mana plus any two.", "4/4"),
  dino: card("Colossal Dreadmaw", "08c7db90-c0cf-4482-b7ee-bb033e5996d2", "{4}{G}{G}", "Creature", "Trample can push damage past blockers.", "6/6"),
  gore: card("Goreclaw, Terror of Qal Sisma", "befb211f-37ca-4083-98d4-9ff1f28be3f2", "{3}{G}", "Legendary creature", "Discounts big creatures. Attacking boosts your creatures with at least 4 power.", "4/3"),
  mountain: card("Mountain", "a3fb7228-e76b-4e96-a40e-20b5fed75685", "", "Basic land", "Tap for one red mana."),
  bolt: card("Lightning Bolt", "4457ed35-7c10-48c8-9776-456485fdf070", "{R}", "Instant", "Deals 3 damage to any target."),
  piker: card("Goblin Piker", "50608184-90d3-43d2-a221-deb186c78323", "{1}{R}", "Creature", "Two power, just one toughness.", "2/1"),
  krenko: card("Krenko, Mob Boss", "68418069-f615-40ef-ae0d-764192acae00", "{2}{R}{R}", "Legendary creature", "Makes a growing army of Goblins.", "3/3"),
  swamp: card("Swamp", "56719f6a-1a6c-4c0a-8d21-18f7d7350b68", "", "Basic land", "Tap for one black mana."),
  ayara: card("Ayara, First of Locthwain", "388168b3-ec68-4af2-b88c-6a5ec88c15f6", "{B}{B}{B}", "Legendary creature", "Black creatures entering on your side can drain the table.", "2/3"),
  island: card("Island", "b2c6aa39-2d2a-459c-a555-fb48ba993373", "", "Basic land", "Tap for one blue mana."),
  talrand: card("Talrand, Sky Summoner", "ea1eb902-a23c-44ff-9169-19baf71de238", "{2}{U}{U}", "Legendary creature", "Turns instants and sorceries into flying Drakes.", "2/2"),
  ring: card("Sol Ring", "6ad8011d-3471-4369-9d68-b264cc027487", "{1}", "Artifact", "Tap for two colorless mana."),
  bond: card("Sanguine Bond", "73089a39-a2f6-4aa2-a058-e6551475153d", "{3}{B}{B}", "Enchantment", "When you gain life, an opponent loses that much."),
  blood: card("Exquisite Blood", "8f933fae-6c0c-42d7-a817-14760d8285cd", "{4}{B}", "Enchantment", "When an opponent loses life, you gain that much."),
  answer: card("Naturalize", "bdb3ca68-ec1f-4e16-81cc-d23f8f52c728", "{1}{G}", "Instant", "Destroy an artifact or enchantment."),
  overrun: card("Overrun", "204f9afe-c20b-4933-b5cd-aa572784762a", "{2}{G}{G}{G}", "Sorcery", "Your creatures get +3/+3 and trample this turn."),
};

export type Card = keyof typeof cards;
export type Seat = "A" | "B" | "C" | "D";
export const players = {
  A: { name: "You", accent: "#95efc3", commander: "gore", land: "forest" },
  B: { name: "Opponent B", accent: "#ffae86", commander: "krenko", land: "mountain" },
  C: { name: "Vela", accent: "#e9b4fb", commander: "ayara", land: "swamp" },
  D: { name: "Finn", accent: "#94daff", commander: "talrand", land: "island" },
} as const;

export interface Side {
  life?: number;
  lands?: number;
  spent?: number;
  creatures?: Card[];
  support?: Card[];
  tapped?: Card[];
  grave?: Card[];
  damage?: number;
  stats?: Partial<Record<Card, string>>;
  tax?: number;
  commanderDamage?: number;
  hiddenCount?: number;
}

export interface Position {
  phase: string;
  active?: Seat;
  hand: Card[];
  A: Side;
  B: Side;
  C?: Side;
  D?: Side;
  stack?: Card[];
  mana?: boolean;
}

export const opening: Position = {
  phase: "Opening hand", hand: ["forest", "elf", "forest", "growth", "bear", "forest", "dino"], A: {}, B: {},
};
export const first = { ...opening, phase: "First main" };
export const land = { ...first, hand: first.hand.slice(1), A: { lands: 1 } };
export const mana = { ...land, A: { lands: 1, spent: 1 }, mana: true };
export const cast: Position = { ...mana, hand: mana.hand.slice(1), mana: false, stack: ["elf"] };
export const resolved: Position = { ...cast, stack: [], A: { ...cast.A, creatures: ["elf"] } };

export const threat: Position = {
  phase: "Opponent’s main phase", active: "B", hand: ["growth", "forest", "dino"], stack: ["bolt"],
  A: { lands: 2, creatures: ["bear", "elf"] }, B: { lands: 2, spent: 1 },
};
export const response: Position = { ...threat, hand: threat.hand.slice(1), A: { ...threat.A, spent: 1 }, stack: ["growth", "bolt"] };
export const boosted: Position = { ...response, stack: ["bolt"], A: { ...response.A, stats: { bear: "5/5" }, grave: ["growth"] } };
export const saved: Position = { ...boosted, stack: [], A: { ...boosted.A, damage: 3 }, B: { ...boosted.B, grave: ["bolt"] } };

export const defend: Position = {
  phase: "Declare blockers", active: "B", hand: ["forest", "dino"],
  A: { lands: 4, life: 2, creatures: ["baloth", "elf"] },
  B: { lands: 3, life: 12, creatures: ["piker"], tapped: ["piker"] },
};
export const defended: Position = { ...defend, phase: "Combat damage", A: { ...defend.A, damage: 2 },
  B: { ...defend.B, creatures: [], grave: ["piker"] } };

export const recast: Position = {
  phase: "First main", hand: ["growth", "forest"],
  A: { life: 9, lands: 6, tax: 2 }, B: { life: 15, lands: 4, commanderDamage: 16 },
};
export const recasting: Position = { ...recast, stack: ["gore"], A: { ...recast.A, spent: 6 } };
export const swing: Position = { ...recast, phase: "Next turn · First main", A: { life: 9, lands: 6, creatures: ["gore"] } };
export const duelWon: Position = { ...swing, phase: "Combat damage", A: { ...swing.A, tapped: ["gore"], stats: { gore: "5/4" } },
  B: { ...swing.B, life: 10, commanderDamage: 21 } };

export const combo: Position = {
  phase: "Vela’s main", active: "C", hand: ["answer", "overrun"], stack: ["blood"],
  A: { life: 16, lands: 5, creatures: ["bear", "elf", "baloth"] },
  B: { life: 7, lands: 3, creatures: ["piker"], support: ["ring"] },
  C: { life: 19, lands: 5, spent: 5, support: ["bond"] }, D: { life: 12, lands: 4, spent: 4, hiddenCount: 5 },
};
export const hold: Position = { ...combo, phase: "Vela’s upkeep", stack: [], C: { ...combo.C, spent: 0 } };
export const removal: Position = { ...combo, hand: ["overrun"], stack: ["answer", "blood"], A: { ...combo.A, spent: 2 } };
export const broken: Position = { ...removal, stack: ["blood"], A: { ...removal.A, grave: ["answer"] },
  C: { ...combo.C, support: [], grave: ["bond"] } };

export const finale: Position = {
  phase: "First main", hand: ["overrun", "dino"], A: { life: 2, lands: 5, creatures: ["bear", "elf", "baloth"] },
  B: { life: 5, lands: 3, spent: 3 }, C: { life: 7, lands: 5, spent: 5 }, D: { life: 4, lands: 4, spent: 4 },
};
export const rally: Position = { ...finale, hand: ["dino"], stack: ["overrun"], A: { ...finale.A, spent: 5 } };
export const raised: Position = { ...rally, stack: [], A: { ...rally.A, grave: ["overrun"], stats: { bear: "5/5", elf: "4/4", baloth: "7/7" } } };
export const victory: Position = { ...raised, phase: "Combat damage", A: { ...raised.A, tapped: raised.A.creatures },
  B: { ...raised.B, life: 0 }, C: { ...raised.C, life: 0 }, D: { ...raised.D, life: 0 } };
