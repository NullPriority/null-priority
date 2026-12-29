import type { TownRole } from "./presentation";

export type Focus = "balanced" | "creatures" | "spells" | "artifacts";
export type Slot = "Field" | "Siege" | "Boss";
export type Role = "land" | "ramp" | "draw" | "interaction" | "reset" | "protection" | "threat" | "commander";
export type Kind = "defense" | "liberation" | "raid" | "expedition" | "boss" | "practice";
export type Deck = { name: string; commander: string; cards: Record<string, number> };
export type Card = {
  id: string; name: string; colors: string[]; role: Role; tier: string; focus: string[];
  basic: boolean; limit: number | null; mv: number; mana_cost: string; type_line: string;
  text: string; power?: string | null; toughness?: string | null;
};
export type Starter = { bracket?: 1 | 2 | null; signatures?: string[]; id: string; name: string; archetype?: string; plan: string; deck: Deck; reserves: string[]; compatible: string[] };
export type Town = {
  id: TownRole; name: string; specialty: string; doctrine: string; description: string; roles: Role[]; environment: string;
};
export type Enemy = {
  id: string; name: string; plan: string; commander: string; environment: string;
  signature: string[]; counters: string[]; packages: Record<string, { out: string[]; in: string[] }>;
};
export type Catalog = {
  version: string; chapter: string; refuge: string;
  initial_starters?: string[]; allies: Record<string, Starter & { origins: string[] }>;
  rules: { id: string; life: number; first_player: string; skip_first_draw: boolean; free_mulligans: number;
    mulligan: string; commander_damage: number };
  cards: Record<string, Card>; starters: Record<string, Starter>; towns: Record<string, Town>;
  enemies: Record<string, Enemy>; rewards: string[]; basics: string[];
};
export type Choice = {
  id: string; kind: Kind; title: string; town: string | null; enemy: string; environment: string;
  doctrines: string[]; assisted: boolean; reward: { gold: number; packs: number; choose: number; defeat_gold: number };
};
export type Grant = { id: string; new: boolean; compatible: boolean; converted: number };
export type Pack = {
  id: string; kind: Kind; cards: Grant[]; presented: boolean; shortfall: number; focus: Focus; seal: string | null;
};
export type Receipt = {
  id: string; title: string; kind: Kind; town: string | null; outcome: "win" | "loss" | "draw" | "surrender";
  step: number; doctrines: string[]; gold: number; packs: string[]; assisted: boolean; changes: { town: string; occupied: boolean }[];
};
export type Bridge = {
  available: boolean; reason: string | null; origin_slot: string; lands: number; spells: number;
  swaps: { out: string; in: string; count: number }[];
};
export type Progress = {
  content_version?: string; mentor?: string | null; mentor_choices?: string[];
  bridges?: Record<string, Bridge>;
  origin: string; recruits: string[]; alliance_choices: string[];
  starter: string; step: number; phase: "crisis" | "opportunity" | "boss" | "complete";
  gold: number; focus: Focus; complete: boolean; assisted: boolean;
  towns: Record<string, { occupied: boolean; protected_through: number | null }>;
  choices: Choice[]; boss: Choice; practice: Choice; active: Choice | null;
  shop: { id: string; card: string; price: number; town: string | null; tier: string }[];
  collection: Record<string, number>; loadouts: Record<Slot, { deck: Deck; flex: string[] }>; selected: Slot;
  packs: Pack[]; pending: { id: string; kind: "liberation" | "signature"; count: number; options: string[] } | null;
  claimed: Record<string, Grant[]>; secured: string[];
  history: Receipt[]; last_result: Receipt | null;
};
export type CampaignSave = {
  revision: number; campaign_id: string | null; state: Progress | null;
  game_id: string | null; status: "new" | "ready" | "committed" | "playing" | "interrupted" | "complete";
  issue: string | null;
};
export type Action =
  | { op: "new"; starter: string; confirm?: boolean }
  | { op: "recruit"; starter: string; loadout?: "Field" | "Siege" }
  | { op: "lead" | "mentor"; starter: string }
  | { op: "sync" } | { op: "resume"; restart?: boolean }
  | { op: "commit"; choice_id: string; assisted?: boolean }
  | { op: "focus"; focus: Focus } | { op: "buy"; id: string }
  | { op: "claim"; id: string; cards: string[] } | { op: "present"; id: string }
  | { op: "save_loadout"; name: Slot; deck: Deck; flex: string[] }
  | { op: "select_loadout"; name: Slot } | { op: "restore_starter" };
export type Apply = (action: Action, guestName?: string) => Promise<CampaignSave | null>;
export type Controls = { catalog: Catalog; state: Progress; apply: Apply; busy: boolean };
export type Section = "map" | "deck" | "market" | "rewards" | "scout";
