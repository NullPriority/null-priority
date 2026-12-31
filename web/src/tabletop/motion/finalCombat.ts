import { record } from "../../choices.ts";
import type { ProjectedView } from "../../protocol.ts";
import { isEliminatedSeat } from "../../table/session/tablePort.ts";
import { combatCueEntities, consecutiveMotion, planCombatCues } from "./planCues.ts";

// Keep a public delivery boundary, never a hand, decision, or prior packet.
export function finishCursor(scope: string, view: ProjectedView) {
  const { packetNumber, viewRevision, viewHash, principal, timeline } = view;
  const seats = new Set(Object.entries(record(view.state.players))
    .flatMap(([id, player]) => isEliminatedSeat(player) ? [] : [id]));
  const seen = view.events.reduce((n, event) =>
    typeof event.id === "number" && Number.isSafeInteger(event.id) ? Math.max(event.id, n) : n, 0);
  return { scope, view: { packetNumber, viewRevision, viewHash, principal, timeline }, seats, seen };
}

// The server decides the result. Life can stay positive after lethal
// commander damage, so link the public strike to the actual elimination.
export function finalStrike(before: ReturnType<typeof finishCursor> | undefined, scope: string,
  view: ProjectedView, winner: string) {
  if (!before || !consecutiveMotion(before, { view, scope })) return;
  const players = record(view.state.players);
  if (!before.seats.has(winner) || !players[winner] || isEliminatedSeat(players[winner])) return;
  const { cues } = planCombatCues(before.seen, view, combatCueEntities(view));
  const hits = cues.filter(({ source, recipient, event }) => source?.kind === "card" && recipient.kind === "seat"
    && before.seats.has(recipient.ref) && isEliminatedSeat(players[recipient.ref])
    && view.events.some(row => row.c === "player.eliminated" && row.a === recipient.ref && row.pub === true
      && typeof row.id === "number" && Number.isSafeInteger(row.id) && row.id > event));
  if (!hits.length) return;
  return {
    id: JSON.stringify([scope, view.viewRevision]), winner,
    keys: hits.map(hit => hit.key), defeated: [...new Set(hits.map(hit => hit.recipient.ref))],
  };
}
