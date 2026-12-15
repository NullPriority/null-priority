import { list, record } from "../../choices.ts";
import type { ProjectedView } from "../../protocol";
import { tableEpoch, type TableEpoch } from "./tablePort.ts";

export type PublicTableSeat = Readonly<{
  seat: string;
  life: number | null;
  hand: number | null;
  battlefield: number;
  active: boolean;
  priority: boolean;
}>;

export type TableSnapshot = Readonly<{
  epoch: TableEpoch;
  turn: number | null;
  phase: string;
  step: string;
  stackDepth: number;
  seats: readonly PublicTableSeat[];
}>;

function count(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function selectTableSnapshot(game: string, view: ProjectedView, stream: number): TableSnapshot {
  const turn = record(view.state.turn);
  return {
    epoch: tableEpoch(game, view, stream),
    turn: count(turn.n),
    phase: typeof turn.phase === "string" ? turn.phase : "",
    step: typeof turn.step === "string" ? turn.step : "",
    stackDepth: list(view.state.stack).length,
    seats: Object.entries(record(view.state.players)).map(([seat, value]) => {
      const row = record(value);
      return {
        seat,
        life: count(row.life),
        hand: count(row.hand_n),
        battlefield: list(row.bf).length,
        active: turn.active === seat,
        priority: turn.priority === seat,
      };
    }),
  };
}
