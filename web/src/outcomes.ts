import type { Outcome } from "./generated/outcome";

export type { Outcome };

function object(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function pairs(value: unknown): value is [string, string][] {
  return Array.isArray(value) && value.length <= 512 && value.every(pair =>
    Array.isArray(pair) && pair.length === 2 && pair.every(item => typeof item === "string"));
}

const integer = (value: unknown): value is number => Number.isSafeInteger(value);
const face = (value: unknown) => value === "heads" || value === "tails";

function valid(result: unknown, id: unknown): result is Outcome {
  if (!object(result) || !integer(id) || id < 1 || id !== result.event_id ||
    !integer(result.revision) || result.revision < 0 || result.stage !== "committed" ||
    result.audience !== "public" || typeof result.group !== "string" || !result.group ||
    !(result.actor === null || typeof result.actor === "string")) return false;
  switch (result.kind) {
    case "die":
      if (result.first_event_id !== undefined && (!integer(result.first_event_id) ||
          result.first_event_id < 1 || result.first_event_id > id ||
          result.group !== "dice:" + result.first_event_id)) return false;
      if (result.payment !== undefined) {
        const payment = result.payment;
        if (!object(payment) || !integer(payment.life_paid) || payment.life_paid < 1 ||
          !integer(payment.delta) || Math.abs(payment.delta) > payment.life_paid ||
          (payment.life_paid - payment.delta) % 2 || !integer(result.modifier)) return false;
      }
      return integer(result.sides) && result.sides > 0 && integer(result.effective) &&
        (result.natural === undefined || (integer(result.natural) &&
          result.natural > 0 && result.natural <= result.sides)) &&
        (result.modifier === undefined || (integer(result.modifier) && integer(result.natural) &&
          result.natural + result.modifier === result.effective));
    case "coin":
      return (result.won === undefined ? face(result.face) : typeof result.won === "boolean") &&
        (result.face === undefined || face(result.face)) && (result.call === undefined || face(result.call)) &&
        [result.winner, result.loser].every(value => value === undefined || typeof value === "string");
    case "public_vote":
      return pairs(result.ballots) && object(result.tally) && Object.keys(result.tally).length > 0 &&
        Object.values(result.tally).every(value => integer(value) && value >= 0) &&
        (result.outcome === undefined || typeof result.outcome === "string");
    case "secret_vote":
      return Array.isArray(result.ballots) && result.ballots.length > 0 && result.ballots.length <= 512 &&
        result.ballots.every(pair => Array.isArray(pair) && pair.length === 2 && typeof pair[0] === "string" &&
          (pair[1] === null || typeof pair[1] === "string")) &&
        object(result.tally) && Object.values(result.tally).every(value => integer(value) && value > 0) &&
        Array.isArray(result.winners) && result.winners.every(ref => typeof ref === "string") &&
        (result.outcome === "draw_all" || result.outcome === "destroy_winners");
    case "secret_numbers":
      return pairs(result.choices) && result.choices.length > 0 &&
        result.choices.every(([seat, number]) => seat && /^[0-9]+$/.test(number));
    default:
      return false;
  }
}

// Input pages are already scoped to one game, principal and timeline. Unknown
// versions still have the normal activity summary and never start playback.
export function readOutcomes(...pages: readonly (readonly unknown[])[]): Outcome[] {
  const results = new Map<number, Outcome>();
  for (const page of pages) {
    for (const row of page) {
      if (object(row) && valid(row.result_v1, row.id)) results.set(row.result_v1.event_id, row.result_v1);
    }
  }
  return [...results.values()].sort((left, right) => left.event_id - right.event_id);
}
