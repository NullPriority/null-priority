import { isEliminatedSeat } from "../table/session/tablePort.ts";
import { record } from "../choices.ts";
import type { ProjectedView } from "../protocol.ts";
import { consecutiveMotion, recentPublicEvents, type BoardMotion } from "./motion/planCues.ts";

export type OutSeat = { id: string; name: string };

export function outSeats(view: Pick<ProjectedView, "state">): OutSeat[] {
  return Object.entries(record(view.state.players)).flatMap(([id, value]) => {
    if (!/^[A-D]$/.test(id) || !isEliminatedSeat(value)) return [];
    const name = record(value).name;
    return [{ id, name: typeof name === "string" && name ? name : "Seat " + id }];
  });
}

export function acceptedSeatDepartures(previous: BoardMotion, current: BoardMotion): Set<string> {
  const old = previous.view, live = current.view;
  const formerSeat = old.principal.startsWith("pilot:") ? old.principal.slice(6) : "";
  const handedOff = formerSeat && live.principal === "spectator" && live.fullSnapshot === true
    && old.timeline === live.timeline && record(old.state.game).id === record(live.state.game).id
    && typeof record(live.state.game).id === "string";
  const continuous = consecutiveMotion(previous, current);
  if (!continuous && !handedOff) return new Set();

  const before = record(old.state.players);
  const after = record(live.state.players);
  return new Set(recentPublicEvents(previous, current).flatMap(row => {
    const seat = row.a;
    if (row.c !== "player.eliminated" || typeof seat !== "string" || !/^[A-D]$/.test(seat)
      || (!continuous && seat !== formerSeat) || !before[seat] || isEliminatedSeat(before[seat])
      || !isEliminatedSeat(after[seat])) return [];
    return [seat];
  }));
}
