import { list, record } from "../../choices.ts";
import type { BoardMotion } from "./planCues.ts";
import type { PublicCard, Sequence, Target } from "./resolutionPlan.ts";

export type LifeSource = { kind: "spell" | "permanent"; ref: string };

function visible(row: PublicCard) {
  return !row.fd && !row.phased_out && typeof row.id === "string" && typeof row.n === "string" && !!row.n && row.n !== "?";
}

// A public attribution and a single matching resolution are both required.
// No latest-spell heuristic, inferred target, or private history.
function origin(row: PublicCard, previous: BoardMotion, current: BoardMotion, resolved: ReadonlySet<string>): LifeSource | undefined {
  const cause = record(row.source);
  if (cause.v !== 1 || !["spell", "ability"].includes(String(cause.kind)) ||
      typeof cause.label !== "string" || !cause.label || cause.label === "?") return;
  const matching = list(previous.view.state.stack).map(record).filter(s =>
    visible(s) && s.ctl === row.a && resolved.has(String(s.id)) &&
    (s.n === cause.label || (cause.kind === "ability" && record(record(s.trace).source).label === cause.label)));
  if (matching.length !== 1) return;
  const spell = matching[0];
  if (cause.kind === "spell" && spell.kind === "spell") return { kind: "spell", ref: String(spell.id) };
  if (cause.kind !== "ability" || !["activated_ability", "triggered_ability"].includes(String(spell.kind))) return;
  const ref = record(record(spell.trace).source).ref;
  if (typeof ref !== "string" || !ref) return;
  const field = (motion: BoardMotion) => Object.values(record(motion.view.state.players))
    .flatMap(seat => list(record(seat).bf).map(record)).filter(c => visible(c) && c.id === ref && c.n === cause.label);
  const before = field(previous), after = field(current);
  if (before.length === 1 && after.length === 1 && before[0].cid === after[0].cid &&
      before[0].incarnation === after[0].incarnation) return { kind: "permanent", ref };
}

export function lifeSequence(row: PublicCard, previous: BoardMotion, current: BoardMotion,
    resolved: ReadonlySet<string>): Sequence | undefined {
  if (row.c !== "effect.life" || row.pub !== true || typeof row.a !== "string" || typeof row.id !== "number") return;
  const cues = record(row.life_cues), players = record(current.view.state.players);
  if (cues.v !== 1 || !Object.hasOwn(players, row.a)) return;
  const targets: Target[] = [];
  for (const kind of ["losses", "gains"] as const) {
    const values = cues[kind];
    if (!values || typeof values !== "object" || Array.isArray(values)) return;
    for (const [seat, amount] of Object.entries(values)) {
      if (!Object.hasOwn(players, seat) || typeof amount !== "number" || !Number.isSafeInteger(amount) || amount <= 0) return;
      targets.push({ kind: "seat", seat, ref: seat, ...(kind === "gains"
        ? { effect: "restore" as const, gain: amount } : { effect: "drain" as const, loss: amount }) });
    }
  }
  if (!targets.length) return;
  const lifeSource = origin(row, previous, current, resolved);
  return { key: current.view.viewRevision + "-life-" + row.id, family: targets[0].effect,
    seat: row.a, sourceRef: "", lifeSource, targets, total: targets.length };
}

// Retain a resolving spell's existing pickup, travel and graveyard landing.
// Its gain or drain starts from that same moving print, never a second card.
export function attachLife(plan: Sequence[], results: Sequence[]) {
  for (const life of results) {
    const source = life.lifeSource;
    const spell = source?.kind === "spell" && plan.find(s => s.source && s.sourceRef === source.ref);
    if (!spell) {
      if (source?.kind === "spell") life.lifeSource = undefined;
      plan.push(life);
      continue;
    }
    if (spell.family === "resolve") spell.family = life.family;
    spell.lifeSource = source;
    spell.targets.push(...life.targets);
    spell.total = spell.targets.length;
  }
}
