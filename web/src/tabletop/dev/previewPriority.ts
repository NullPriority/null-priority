export const seats = ["A", "B", "C", "D"] as const;
export const scopes = [...seats, "Every"] as const;
export type Seat = typeof seats[number];
export type Scope = typeof scopes[number];

export const steps = [
  { id: "upkeep", label: "Upkeep" },
  { id: "draw", label: "Draw" },
  { id: "main1", label: "First main" },
  { id: "attackers", label: "After attackers" },
  { id: "blockers", label: "After blockers" },
  { id: "damage", label: "After damage" },
  { id: "main2", label: "Second main" },
  { id: "end", label: "End step" },
] as const;

export type Step = typeof steps[number]["id"];
export type Stops = Partial<Record<Step, readonly Scope[]>>;
export type Visit = Readonly<{ turn: number; seat: Seat; step: Step; held?: boolean }>;

export const openingVisit: Visit = { turn: 8, seat: "A", step: "main1" };

export const phases = [
  { label: "Upkeep", steps: ["upkeep"] },
  { label: "Draw", steps: ["draw"] },
  { label: "Main 1", steps: ["main1"] },
  { label: "Combat", steps: ["attackers", "blockers", "damage"] },
  { label: "Main 2", steps: ["main2"] },
  { label: "End", steps: ["end"] },
] as const satisfies readonly { label: string; steps: readonly Step[] }[];

export const generalHolds = [
  "Target my creatures", "Attack me", "New spell", "New ability", "Counterable spell or ability",
] as const;

export function stepLabel(step: Step) {
  return steps.find(item => item.id === step)?.label ?? "";
}

export function togglePreviewStop(stops: Stops, step: Step, seat: Scope): Stops {
  const selected = stops[step] ?? [];
  if (seat === "Every") return { ...stops, [step]: selected.includes(seat) ? [] : [seat] };
  if (selected.includes("Every")) return { ...stops, [step]: [seat] };
  return { ...stops, [step]: selected.includes(seat) ? selected.filter(item => item !== seat) : [...selected, seat] };
}

export function nextPhase(step: Step): { label: string; target: Step } | undefined {
  if (step === "upkeep" || step === "draw") return { label: "First main", target: "main1" };
  if (step === "main1") return { label: "Combat", target: "attackers" };
  if (step === "attackers" || step === "blockers" || step === "damage") return { label: "Second main", target: "main2" };
  if (step === "main2") return { label: "End step", target: "end" };
}

export function nextPreviewVisit(current: Visit, stops: Stops, target?: Step): Visit {
  const from = steps.findIndex(item => item.id === current.step);
  const until = target ? steps.findIndex(item => item.id === target) : steps.length - 1;
  const held = steps.slice(from + 1, until + 1).find(({ id }) =>
    stops[id]?.includes(current.seat) || stops[id]?.includes("Every"),
  );
  if (held) return { ...current, step: held.id, held: true };
  if (target) return { ...current, step: target, held: false };
  const seat = seats[(seats.indexOf(current.seat) + 1) % seats.length];
  return { turn: current.turn + 1, seat, step: "upkeep", held: Boolean(stops.upkeep?.some(scope => scope === seat || scope === "Every")) };
}
