import type { JsonValue } from "./generated/protocol";

type TurnEvent = { id: number; code: string; summary: string };
type SeatTurn = { number: number; extra: boolean };

export function activityTurns(
  events: readonly TurnEvent[], players: Record<string, JsonValue>, latestTurn: number,
) {
  const counts = new Map<string, number>();
  for (const [seat, player] of Object.entries(players)) {
    if (player && typeof player === "object" && !Array.isArray(player)
      && typeof player.turns_begun === "number") counts.set(seat, player.turns_begun);
  }
  const starts = new Map<number, SeatTurn>();
  const byEvent = new Map<number, number>();
  const pending: number[] = [];
  let expected = latestTurn;
  for (const event of [...events].sort((a, b) => b.id - a.id)) {
    pending.push(event.id);
    if (event.code !== "turn.begin") continue;
    const match = /^Turn (\d+) began for ([ABCD])( \(extra\))?\.$/.exec(event.summary);
    if (!match || Number(match[1]) !== expected) break;
    for (const id of pending.splice(0)) byEvent.set(id, expected);
    const count = counts.get(match[2]);
    if (count !== undefined && count > 0) {
      starts.set(event.id, { number: count, extra: Boolean(match[3]) });
      counts.set(match[2], count - 1);
    }
    expected -= 1;
  }
  return { starts, byEvent };
}

export const activityActions = {
  turns: "Turns & phases",
  combat: "Combat",
  spells: "Spells & abilities",
  mana: "Mana",
  movement: "Card movement",
  outcomes: "Damage, life & outcomes",
  other: "Other actions",
};

export function activityAction(code: string): keyof typeof activityActions {
  if (/^(?:turn|phase|step)\./.test(code)) return "turns";
  if (code.startsWith("combat.")) return "combat";
  if (/^(?:mana|cost\.mana)\./.test(code)) return "mana";
  if (/^(?:stack|cascade|suspend\.cast)\./.test(code)) return "spells";
  if (/^(?:effect\.(?:damage|life|life_gain|life_loss)(?:\.|$)|player\.|game\.)/.test(code)) return "outcomes";
  if (/^(?:card|zone|land|library)\.|^(?:permanent\.destroyed|state\.(?:creatures_died|commander_zone)|(?:cost|choice)\.sacrifice)$/.test(code)) {
    return "movement";
  }
  return "other";
}

export function activityRowSummary(summary: string, seat?: string): string {
  if (!seat) return summary;
  const speaker = "Seat " + seat + " ";
  const seated = summary.startsWith(speaker) ? summary.slice(speaker.length) : summary;
  const rawSpeaker = seat + " ";
  const action = seated.startsWith(rawSpeaker)
    && /^(cast|played|drew|left|lost|gained|tapped|untapped|declared|attacked|blocked|discarded|milled|activated|created|conceded|passed)\b/i.test(seated.slice(rawSpeaker.length))
    ? seated.slice(rawSpeaker.length) : seated;
  const text = action.replace(/^(Declared )(\d+) blocker\(s\)\.$/i,
    (_, verb, count) => verb + count + (count === "1" ? " blocker." : " blockers."));
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}
