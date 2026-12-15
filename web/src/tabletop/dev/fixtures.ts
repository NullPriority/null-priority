import type { FanEntry } from "../Fan";

const titles = [
  "Salt Flats", "Nacre Bay", "Cloud Keep", "Starling", "Night Veil", "Glass Reef", "Ember Isle",
  "Sun Herald", "Tidecaller", "Mist Vale", "Thornspire", "Dusk Drake", "Beacon", "Moon Gate",
  "Quiet Rain", "Ironwood", "North Wind", "Wild Haven", "Tern", "Sentinel", "Sand Court", "Aurora",
];

const portraitText: Record<number, { type: string; rules: string; stats?: string; manaCost?: string }> = {
  3: { type: "Creature", rules: "", manaCost: "{1}{G}" },
  17: { type: "Legendary creature", rules: "", manaCost: "{3}{G}{W}" },
  8: { type: "Creature — Navigator", rules: "When Tidecaller enters, draw a card.", stats: "3/4", manaCost: "{2}{U}" },
  11: { type: "Creature — Drake", rules: "Flying, ward {2}.", stats: "5/5", manaCost: "{3}{B}{B}" },
  14: { type: "Instant", rules: "Return target creature to its owner’s hand.", manaCost: "{1}{U}" },
};

export const faces = titles.map((name, art) => ({
  art, name,
  ...(portraitText[art] ?? { type: "Sample card", rules: "", manaCost: undefined }),
}));
export type Face = typeof faces[number];

export interface SampleEntry extends FanEntry {
  face: Face;
}

const handOrder = [0, 4, 11, 8, 14, 6, 3, 2, 9, 17, 19, 16, 5, 12, 7, 10, 1, 13, 18, 20, 21, 15];

export function sampleFan(count: number, showOffers: boolean): SampleEntry[] {
  const hand = Array.from({ length: count }, (_, index) => {
    const face = faces[handOrder[index % handOrder.length]];
    return { id: `hand-${index}`, name: face.name, face, manaCost: face.manaCost, origin: "A · Hand", availability: "Sample card" };
  });
  const offers = [
    { id: "exile-5", name: faces[5].name, face: faces[5], origin: "A · Exile", availability: "Sample land offer", offered: true },
    { id: "command-17", name: faces[17].name, face: faces[17], manaCost: faces[17].manaCost, origin: "A · Cmd +2", availability: "Sample cast offer, commander tax 2", offered: true },
  ];
  return showOffers ? [...hand, ...offers] : hand;
}

type Pile = {
  kind: "Command" | "Library" | "Graveyard" | "Exile";
  count: number;
  occupants: readonly Readonly<{ art: number | null; tax?: number }>[];
};

export interface Tile {
  art: number;
  stats?: string;
  count?: string;
  tapped?: boolean;
  missing?: boolean;
}

function piles(
  commanders: readonly { art: number; tax: number }[],
  library: number,
  grave: readonly [number, number],
  exile: readonly [number, number | null],
): Pile[] {
  return [
    { kind: "Exile", count: exile[0], occupants: exile[0] ? [{ art: exile[1] }] : [] },
    { kind: "Command", count: commanders.length, occupants: commanders },
    { kind: "Library", count: library, occupants: [{ art: null }] },
    { kind: "Graveyard", count: grave[0], occupants: [{ art: grave[1] }] },
  ];
}

export interface Seat {
  id: "A" | "B" | "C" | "D";
  name: string;
  life: number;
  hand?: number;
  damage?: { cid: string; owner: string; n: string; amount: number }[];
  portrait: number;
  color: string;
  zones: Pile[];
  creatures: Tile[];
  resources: Tile[];
}

export const seats: Seat[] = [
  {
    id: "A", name: "You", life: 36, portrait: 0, color: "#82e5d0",
    damage: [
      { cid: "showcase-commander-B", owner: "B", n: "Starling", amount: 2 },
      { cid: "showcase-commander-C1", owner: "C", n: "Sun Herald", amount: 4 },
      { cid: "showcase-commander-C2", owner: "C", n: "Dusk Drake", amount: 1 },
    ],
    zones: piles([{ art: 17, tax: 2 }, { art: 16, tax: 0 }], 72, [9, 6], [2, 4]),
    creatures: [{ art: 19, stats: "3/3" }, { art: 11, stats: "5/5", count: "+1" }, { art: 8, stats: "3/4" }, { art: 3, stats: "2/2", count: "×3" }],
    resources: [{ art: 1, count: "×3" }, { art: 9, tapped: true }, { art: 0 }, { art: 4 }, { art: 5 }, { art: 12 }],
  },
  {
    id: "B", name: "Iris", life: 32, hand: 4, portrait: 1, color: "#93c4ff",
    zones: piles([{ art: 3, tax: 0 }], 73, [7, 1], [2, null]),
    creatures: [{ art: 3, stats: "2/2" }, { art: 8, stats: "3/4" }, { art: 4, stats: "1/1" }],
    resources: [{ art: 0, count: "×3" }, { art: 1, tapped: true }, { art: 6 }, { art: 13 }],
  },
  {
    id: "C", name: "Soren", life: 28, hand: 6, portrait: 2, color: "#ffb886",
    zones: piles([{ art: 7, tax: 2 }, { art: 11, tax: 0 }], 69, [12, 9], [0, null]),
    creatures: [{ art: 7, stats: "4/4" }, { art: 11, stats: "5/5" }],
    resources: [{ art: 1, count: "×3" }, { art: 2, tapped: true }, { art: 7 }, { art: 14 }],
  },
  {
    id: "D", name: "Mae", life: 41, hand: 3, portrait: 3, color: "#d6adff",
    zones: piles([{ art: 10, tax: 0 }], 71, [6, 20], [3, 5]),
    creatures: [{ art: 10, stats: "2/3" }, { art: 18, stats: "1/1", count: "×4" }, { art: 15, stats: "3/3", missing: true }],
    resources: [{ art: 2, count: "×3" }, { art: 3, tapped: true }, { art: 8 }, { art: 15 }],
  },
];

export const activity = [
  { seat: "C", text: "Resolved Sun Herald" },
  { seat: "A", text: "Played Nacre Bay" },
  { seat: "A", text: "Drew a card" },
  { seat: "A", text: "Turn 8 began" },
  { seat: "D", text: "Passed priority" },
  { seat: "D", text: "Created four Terns" },
  { seat: "B", text: "Activated Starling" },
  { seat: "D", text: "Played Ironwood" },
];
