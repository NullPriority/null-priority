import type { JsonValue } from "../generated/protocol";
import { nativeOrderedTableSeats } from "../nativeBrowserRules.ts";

export function projectedKeywords(value: JsonValue | undefined): string[] {
  if (!Array.isArray(value)) return [];
  return [...new Set(value.flatMap((entry) =>
    typeof entry === "string" && entry.trim() ? [entry.trim()] : [],
  ))];
}

export function battlefieldStackShape(row: Readonly<Record<string, JsonValue>>): string {
  const keywords = [...new Set(projectedKeywords(row.k).map((keyword) => keyword.toLowerCase()))].sort();
  return JSON.stringify([
    row.cid, row.face, row.t, row.n, row.p, row.q, row.ctl, row.owner, row.o, row.colors, keywords,
  ]);
}

export function orderedTableSeats(seats: readonly string[], ownSeat: string): string[] {
  const native = nativeOrderedTableSeats(seats, ownSeat);
  if (native !== undefined) return native;
  const ordered = [...seats].sort();
  const own = ordered.indexOf(ownSeat);
  return own < 0 ? ordered : [...ordered.slice(own + 1), ...ordered.slice(0, own + 1)];
}

export const MACRO_PHASES = [
  { id: "untap", label: "Untap" },
  { id: "upkeep", label: "Upkeep" },
  { id: "draw", label: "Draw" },
  { id: "main1", label: "Main 1" },
  { id: "combat", label: "Combat" },
  { id: "main2", label: "Main 2" },
  { id: "end", label: "End" },
] as const;

export type MacroPhase = typeof MACRO_PHASES[number]["id"];

// Sequence numbers identify engine transitions, including extra turns. Never
// divide them by the pod size to infer how many turns a seat has taken.
export function personalTurnNumber(projected: unknown, turnsBegun: unknown): number | undefined {
  return [projected, turnsBegun].find((value): value is number =>
    typeof value === "number" && Number.isSafeInteger(value) && value > 0);
}

export type TurnPresentationInput = {
  turnSequence: number;
  personalTurn?: number;
  activeSeat: string;
  prioritySeat: string;
  phase: string;
  step: string;
  combatDamageStep: number;
  firstStrikeStep: boolean;
  lifecycleStatus: string;
};

export type PhaseRailEntry = {
  id: MacroPhase;
  label: string;
  state: "past" | "current" | "future";
};

export type TurnPresentation = {
  terminal: boolean;
  headline: string;
  priority: string;
  exactStep: string;
  macroPhase: MacroPhase;
  rail: PhaseRailEntry[];
};

function macroPhase(phase: string, step: string): MacroPhase {
  if (phase === "beginning") {
    if (step === "untap") return "untap";
    if (step === "upkeep") return "upkeep";
    return "draw";
  }
  if (phase === "precombat_main") return "main1";
  if (phase === "combat") return "combat";
  if (phase === "postcombat_main") return "main2";
  return "end";
}

export function exactStepLabel(input: Pick<TurnPresentationInput, "phase" | "step" | "firstStrikeStep" | "combatDamageStep">): string {
  const key = `${input.phase}/${input.step}`;
  const labels: Record<string, string> = {
    "beginning/untap": "Untap",
    "beginning/upkeep": "Upkeep",
    "beginning/draw": "Draw",
    "precombat_main/main": "Main Phase 1",
    "combat/beginning_combat": "Beginning of Combat",
    "combat/declare_attackers": "Declare Attackers",
    "combat/declare_blockers": "Declare Blockers",
    "combat/end_combat": "End of Combat",
    "postcombat_main/main": "Main Phase 2",
    "ending/end_step": "End Step",
    "ending/cleanup": "Cleanup",
  };
  if (key === "combat/combat_damage") {
    return input.firstStrikeStep && input.combatDamageStep === 1 ? "First-Strike Damage" : "Combat Damage";
  }
  return labels[key] ?? "Game setup";
}

export function presentTurn(input: TurnPresentationInput): TurnPresentation {
  const terminal = ["complete", "aborted"].includes(input.lifecycleStatus);
  const opening = !terminal && input.turnSequence === 0;
  const current = macroPhase(input.phase, input.step);
  const currentIndex = opening ? -1 : MACRO_PHASES.findIndex((entry) => entry.id === current);
  const turnNumber = input.personalTurn ?? 0;
  const lastTwo = turnNumber % 100;
  const suffix = lastTwo >= 11 && lastTwo <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[turnNumber % 10] ?? "th";
  const liveHeadline = input.activeSeat && turnNumber > 0
    ? `Seat ${input.activeSeat}'s ${turnNumber}${suffix} turn`
    : `${input.activeSeat ? `Seat ${input.activeSeat}'s Turn · ` : ""}Turn ${input.turnSequence}`;
  const livePriority = input.prioritySeat ? `Priority: Seat ${input.prioritySeat}` : "Resolving game actions";
  const finalHeadline = input.lifecycleStatus === "aborted" ? "Game ended" : "Game complete";
  return {
    terminal,
    headline: terminal ? finalHeadline : opening ? "Choosing opening hands" : liveHeadline,
    priority: terminal ? "No live priority" : opening ? "Before the first turn" : livePriority,
    exactStep: terminal ? "Final result" : opening ? "" : exactStepLabel(input),
    macroPhase: current,
    rail: MACRO_PHASES.map((entry, index) => ({
      ...entry,
      state: index === currentIndex
        ? "current"
        : index < currentIndex
          ? "past"
          : "future",
    })),
  };
}
