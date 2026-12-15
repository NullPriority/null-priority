import type { ProjectedView } from "../../protocol";
import type { JsonValue } from "../../generated/protocol.ts";
import { record } from "../../choices.ts";

export function isEliminatedSeat(player: JsonValue | undefined): boolean {
  const inGame = record(player).in;
  return inGame === 0 || inGame === false;
}

export type TableRenderer = "classic" | "tabletop";

export type TableEpoch = Readonly<{
  game: string;
  principal: string;
  timeline?: string;
  stream: number;
  revision: number;
  decision?: string;
}>;

export function tableEpoch(game: string, view: ProjectedView, stream: number): TableEpoch {
  return {
    game,
    principal: view.principal,
    timeline: view.timeline,
    stream,
    revision: view.viewRevision,
    decision: view.decision?.id,
  };
}

export function sameTableEpoch(left: TableEpoch, right: TableEpoch): boolean {
  return left.game === right.game && left.principal === right.principal && left.timeline === right.timeline
    && left.stream === right.stream && left.revision === right.revision && left.decision === right.decision;
}
