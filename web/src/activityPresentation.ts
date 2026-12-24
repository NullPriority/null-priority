import type { JsonValue } from "./generated/protocol";
import type { PublicActivitySource, PublicGameEvent } from "./api";
import type { ProjectedView } from "./protocol";
import { publicEventSummary } from "./tablePresentation.ts";

export type ActivityEvent = PublicGameEvent & { private?: boolean; replaces?: number };

const activitySourceNames = {
  spell: "Spell",
  ability: "Ability",
  copy: "Spell or ability copy",
  permanent: "Permanent",
  card: "Card",
} satisfies Record<PublicActivitySource["kind"], string>;

function activitySource(value: unknown): PublicActivitySource | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return;
  const { v, kind, label } = value as Record<string, unknown>;
  if (v !== 1 || typeof kind !== "string" || !Object.hasOwn(activitySourceNames, kind)) return;
  if (label !== undefined && (typeof label !== "string" || !label.trim())) return;
  return { v: 1, kind: kind as PublicActivitySource["kind"], ...(typeof label === "string" ? { label } : {}) };
}

export function activitySourceLabel(event: ActivityEvent): string | undefined {
  const source = event.private ? undefined : activitySource(event.source);
  return source && (source.label ?? activitySourceNames[source.kind]);
}

export function recordedPublicEventSummary(event: PublicGameEvent) {
  return publicEventSummary(event, ref => {
    const card = event.cards?.find(value => value && typeof value === "object" && !Array.isArray(value) && value.id === ref);
    if (card && typeof card === "object" && !Array.isArray(card) && typeof card.n === "string" && card.n !== "?") return card.n;
  });
}

export function projectedActivityEvents(view: ProjectedView): ActivityEvent[] {
  return view.events.flatMap((row) => {
    if (typeof row.id !== "number" || typeof row.c !== "string") return [];
    const isPublic = row.pub === true;
    if (!isPublic && !["hand.look", "library.look", "card.discard"].includes(row.c)) return [];
    return [{ id: row.id, code: row.c, actor: typeof row.a === "string" ? row.a : null,
      summary: typeof row.s === "string" ? row.s : "", importance: 1, private: !isPublic,
      result_v1: isPublic ? row.result_v1 : undefined,
      replaces: !isPublic && typeof row.replaces === "number" ? row.replaces : undefined,
      cards: isPublic && Array.isArray(row.cards) ? row.cards : undefined,
      detail: isPublic && typeof row.detail === "string" ? row.detail : undefined,
      source: isPublic ? activitySource(row.source) : undefined }];
  });
}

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
  const labels = new Map<number, string>();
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
      labels.set(expected, `Turn ${count} · ${match[2]}${match[3] ?? ""}`);
      counts.set(match[2], count - 1);
    }
    expected -= 1;
  }
  return { starts, byEvent, labels };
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
  if (/^(?:card|zone|land|library|hand|token)\.|^(?:permanent\.destroyed|state\.(?:creatures_died|commander_zone)|(?:cost|choice)\.sacrifice)$/.test(code)) {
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
    && /^(cast|played|drew|left|lost|gained|tapped|untapped|declared|attacked|blocked|discarded|milled|activated|created|conceded|passed|revealed|looked)\b/i.test(seated.slice(rawSpeaker.length))
    ? seated.slice(rawSpeaker.length) : seated;
  const text = action.replace(/^(Declared )(\d+) blocker\(s\)\.$/i,
    (_, verb, count) => verb + count + (count === "1" ? " blocker." : " blockers."));
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}
