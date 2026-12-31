// Registry keys are presentation choices only. Neither a skin nor an effect can issue a command.
export const families = {
  cast: "Cast and copy",
  ability: "Activated and triggered abilities",
  resolve: "Spell resolution",
  blast: "Mass damage",
  pulse: "Damage to each opponent",
  drain: "Opponent life loss",
  damage: "Damage",
  restore: "Life gain and recovery",
  enhance: "Counters and characteristics",
  destroy: "Destruction",
  exile: "Exile",
  sweep: "Board-wide destruction",
  banish: "Board-wide exile",
  counter: "Counter a spell",
  fizzle: "No legal targets",
  transfer: "Public zone transfers",
  leave: "Other departures",
  enter: "Permanent entry",
  draw: "Draw cards",
  mill: "Mill",
  land: "Play a land",
  tap: "Tap and untap",
  combat: "Combat and blocks",
  state: "Changes of face, attachment, or controller",
} as const;
export type Family = keyof typeof families;
export const themes = {
  flame: { label: "Wildfire", form: "flame", hot: "#fff7c9", light: "#ffbb41", haze: "#ff4612" },
  ice: { label: "Glacier", form: "ice", hot: "#f6ffff", light: "#8fecff", haze: "#2b78ff" },
  arc: { label: "Storm", form: "arc", hot: "#fcf3ff", light: "#daabff", haze: "#8954ff" },
  stone: { label: "Rupture", form: "stone", hot: "#fff3c6", light: "#ffbf75", haze: "#eb5e29" },
  void: { label: "Rift", form: "void", hot: "#fff1ff", light: "#db91ff", haze: "#793bff" },
  star: { label: "Starlight", form: "star", hot: "#fffdda", light: "#a9e9ff", haze: "#4297ec" },
  grove: { label: "Spring", form: "grove", hot: "#e9ffca", light: "#69f8af", haze: "#109f81" },
  gold: { label: "Null Priority gold", form: "gold", hot: "#fff8ce", light: "#ecbd73", haze: "#b77835" },
} as const;
export type Skin = keyof typeof themes;
export const allowed = {
  damage: ["flame", "ice", "arc"],
  destroy: ["stone", "flame", "ice"],
  exile: ["void", "star"],
  counter: ["arc", "ice", "flame"],
  restore: ["grove", "gold"],
  resolve: ["gold", "star", "grove"],
} as const;
export type StyleSlot = keyof typeof allowed;
export type Loadout = Partial<Record<StyleSlot, Skin>>;
export function styleFor(effect: Family, styles: Loadout = {}): Skin {
  if (effect === "drain") return "void";
  if (effect === "pulse") return "flame";
  const slot: StyleSlot =
    effect === "blast"
      ? "damage"
      : effect === "sweep"
        ? "destroy"
        : effect === "banish"
          ? "exile"
          : effect === "fizzle"
            ? "counter"
            : effect === "enhance"
              ? "restore"
              : Object.hasOwn(allowed, effect)
                ? (effect as StyleSlot)
                : "resolve";
  const choice = styles[slot];
  return choice && (allowed[slot] as readonly string[]).includes(choice) ? choice : allowed[slot][0];
}
export const slots = Object.keys(allowed) as StyleSlot[];
export function readEffects(value: unknown): Loadout {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  return Object.fromEntries(slots.map((slot) => [slot, styleFor(slot, value as Loadout)]));
}

// World X/Z distances normalized to the table diagonal. The same three
// metrics are used in SweepFront, so a card reacts when its local front
// reaches it, including at off-centre seats and in orthographic view.
export function waveDistance(family: Family, x: number, z: number): number {
  if (family === "sweep") return .78 * Math.abs(x) + .63 * Math.abs(z);
  if (family === "banish") return Math.abs(x + .23 * z) + .31 * Math.abs(z);
  return Math.hypot(x, z);
}

export function waveReach(size: {width:number; height:number}) {
  return Math.hypot(size.width, size.height) * .69;
}

// One shared clock governs the visible print, wave front and pile landings.
export const pacing = {
  pulse: 435,
  drain: 510,
  takeoff: 360,
  gather: 490,
  impact: 810,
  abilityImpact: 515,
  aftermath: 1060,
  release: 1270,
  settled: 1710,
  spacing: 42,
  interrupt: 560,
  crumble: 394,
  // Individual sparks and fracture paths have a separate budget from the
  // already visible faces that must stay put until the front reaches them.
  maxRows: 24,
  maxFaces: 72,
  maxRays: 5,
  copySpeed: 2.96,
  sweepStart: 460,
  propagation: 578,
} as const;

export function contactSpacing(count: number) {
  return Math.min(160, 1200 / Math.max(1, count));
}

// A slow first paint can otherwise consume the entire wall-clock watchdog
// while the virtual clock is still lifting the card. Land exactly on the
// impact frame, including after a stall. Never advance a hidden scene.
export function nextResolutionFrame(before: number, delta: number, impact: number, pickup: boolean) {
  const step = Math.min(Math.max(0, delta), delta > 100 ? 205 : pickup && before < 220 ? 40 : 75);
  const next = before + step;
  return before < impact && next >= impact ? impact : next;
}
