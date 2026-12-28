export const roster = {
  keeper: { name: "Null Keeper", accent: "#60edac", line: "Sentinel of the void" },
  rook: { name: "Iron Rook", accent: "#e6a96a", line: "Knight of the last watch" },
  golem: { name: "Vault Golem", accent: "#ffc978", line: "Guardian of the lost vault" },
  goblin: { name: "Glim", accent: "#aec96b", line: "Goblin of the night market" },
  elf: { name: "Ilyra", accent: "#88e3d7", line: "Spellweaver of the deep wood" },
  hart: { name: "Frost Hart", accent: "#8fdaed", line: "Regent of the winter court" },
  moth: { name: "Veilwing", accent: "#c0a4ff", line: "Oracle of the night sky" },
  drake: { name: "Cinder Drake", accent: "#ff864d", line: "Warden of the caldera" },
  ram: { name: "Amethyst Ram", accent: "#c194fc", line: "Keeper of the mountain pass" },
  owl: { name: "Azure Owl", accent: "#80bcff", line: "Scholar of the stars" },
  lynx: { name: "Jade Lynx", accent: "#72e2ca", line: "Scout of the sunken city" },
  fox: { name: "Amber Fox", accent: "#ffc36a", line: "Trickster of the autumn woods" },
  sprout: { name: "Pip", accent: "#bbec75", line: "Courier of the first bloom" },
  orrery: { name: "Eclipse Golem", accent: "#55e4ff", line: "Timekeeper of the drowned sun" },
} as const;

export type Figure = keyof typeof roster;
export const figures = Object.keys(roster) as Figure[];
export const isFigure = (id: unknown): id is Figure =>
  typeof id === "string" && Object.hasOwn(roster, id);
// Keep the full catalog for rendering other players' server-approved figures.
const publicFigures = figures.filter(id => id !== "keeper");
export const availableFigures = (canUseKeeper = false): readonly Figure[] =>
  canUseKeeper === true ? figures : publicFigures;
export const defaultFigure = (seat: string): Figure =>
  seat === "B" ? "golem" : seat === "C" ? "sprout" : seat === "D" ? "drake" : "rook";
export const gestures = {
  hello: "Hello", nice_play: "Nice play", thanks: "Thanks", good_game: "Good game", think: "Think",
  taunt: "Taunt", laugh: "Laugh", surprise: "Surprise", celebrate: "Celebrate", challenge: "Challenge",
} as const;
export type Preset = keyof typeof gestures;
export const presets = Object.keys(gestures) as Preset[];
export const captions:Record<Preset,string> = {
  ...gestures, think: "Hmm…", taunt: "Is that all?", laugh: "Ha ha!", surprise: "Whoa!", celebrate: "Yes!", challenge: "Your move!",
};
