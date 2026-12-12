const phases = ["beginning", "precombat_main", "combat", "postcombat_main", "ending"] as const;
type TurnPhase = typeof phases[number];
export type PriorityDestination = Exclude<TurnPhase, "beginning"> | "next_turn";

export function nextPriorityPhase(phase: string): Readonly<{ label: string; target: PriorityDestination }> | undefined {
  switch (phase) {
    case "beginning": return { label: "First main", target: "precombat_main" };
    case "precombat_main": return { label: "Combat", target: "combat" };
    case "combat": return { label: "Second main", target: "postcombat_main" };
    case "postcombat_main": return { label: "End step", target: "ending" };
  }
}

export function beforePriorityDestination(phase: string, destination: PriorityDestination) {
  const index = phases.findIndex(entry => entry === phase);
  if (index < 0) return false;
  return destination === "next_turn" || index < phases.indexOf(destination);
}
