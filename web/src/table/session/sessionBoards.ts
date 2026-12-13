import type { CSSProperties } from "react";
import type { JsonValue } from "../../generated/protocol";
import type { TablePreferences } from "../../tablePreferences";
import type { useLoopPlayback } from "../../useLoopPlayback";
import { asList, asRecord } from "../../CardSurface";
import { orderedTableSeats } from "../../tablePresentation";
import { isEliminatedSeat } from "../../combatPresentation";
import { tableSeat } from "../../SeatLabel";

// Keep every view of a seat on the same playback frame. In particular,
// do not eliminate a player until the impact that removed them is visible.
export function sessionBoards({
  players, ownSeat, activeSeat, isSpectator, loopPlayback, showRestoredBattlefields, followedSeat,
  tablePreferences, compactBoards, compactOwnBoard, hasCompanion, detachedSeats,
}: {
  players: Record<string, JsonValue>;
  ownSeat: string;
  activeSeat: string;
  isSpectator: boolean;
  loopPlayback: ReturnType<typeof useLoopPlayback>;
  showRestoredBattlefields: boolean;
  followedSeat: string;
  tablePreferences: Pick<TablePreferences, "opponentView" | "opponentWidths">;
  compactBoards: boolean;
  compactOwnBoard: boolean;
  hasCompanion: boolean;
  detachedSeats: string[];
}) {
  const orderedPlayers = orderedTableSeats(Object.keys(players), ownSeat)
    .map((seat) => [seat, players[seat]] as const);
  const boardPlayer = (seat: string, player: JsonValue) => {
    const life = loopPlayback?.lives.get(seat);
    const mill = loopPlayback?.millProgress;
    const board = asRecord(player);
    const counter = loopPlayback?.counterGain;
    if (life === undefined && !loopPlayback?.hiddenTokens.size && mill?.seat !== seat && !counter) return board;
    return { ...board,
      ...(life === undefined ? {} : { life, in: life > 0 || loopPlayback?.leaving === seat }),
      ...(loopPlayback && (loopPlayback.hiddenTokens.size || counter) ? {
        bf: asList(board.bf).filter(card => !loopPlayback.hiddenTokens.has(String(asRecord(card).id))).map(card => {
          // The result names the counter recipient but supplies no object
          // ref or starting count. Show the gain separately and defer the
          // final counters/stats on matching prints, including duplicates.
          const row = asRecord(card);
          if (!counter || row.n !== counter.target || row.fd) return card;
          const { p, q, ctr, ...visible } = row;
          return visible;
        }),
      } : {}),
      ...(mill?.seat === seat ? {
        lib_n: mill.library,
        gy_n: mill.graveyard,
        gy: asList(board.gy).filter((card) => !mill.hidden.has(String(asRecord(card).id))),
        ...(mill.hidden.size ? { known_top: [] } : {}),
      } : {}),
    };
  };
  const activeBoards = orderedPlayers.filter(([seat, player]) => !isEliminatedSeat(boardPlayer(seat, player)));
  const spectatorSeat = isSpectator && !showRestoredBattlefields
    && activeBoards.some(([seat]) => seat === followedSeat) ? followedSeat : "";
  const opponents = activeBoards.filter(([seat]) => seat !== ownSeat);
  const ownEliminated = Boolean(ownSeat && isEliminatedSeat(players[ownSeat]));
  const opponentView = !showRestoredBattlefields && opponents.some(([seat]) => seat === tablePreferences.opponentView)
    ? tablePreferences.opponentView : "all";
  const compactLayout = !isSpectator && compactBoards && !showRestoredBattlefields;
  const showOwnOnly = compactLayout && compactOwnBoard && !ownEliminated;
  const showOpponentsOnly = compactLayout && (!compactOwnBoard || ownEliminated);
  const detached = new Set(hasCompanion && !showRestoredBattlefields ? detachedSeats : []);
  const mainOpponents = opponents.filter(([seat]) => !detached.has(seat));
  const showOpponentControls = !isSpectator && (opponents.length > 1 || compactBoards || mainOpponents.length > 0);
  const visibleOpponents = mainOpponents.filter(([seat]) => opponentView === "all" || opponentView === seat);
  const mainOpponentWidths = (visibleOpponents.length ? visibleOpponents : mainOpponents).map(([seat]) =>
    `minmax(0, ${(tablePreferences.opponentWidths[tableSeat(seat)!] ?? 100) * (seat === activeSeat ? 1.45 : 1)}fr)`);
  const opponentStyle = mainOpponentWidths.length ? { "--opponent-columns": mainOpponentWidths.join(" ") } as CSSProperties : undefined;
  const singleOpponent = !isSpectator && (mainOpponents.length <= 1 || visibleOpponents.length === 1);
  const isBoardHidden = (seat: string) => {
    if (isSpectator) return Boolean(spectatorSeat && seat !== spectatorSeat);
    if (seat === ownSeat) return showOpponentsOnly && mainOpponents.length > 0;
    return detached.has(seat) || showOwnOnly || (visibleOpponents.length > 0 && !visibleOpponents.some(([id]) => id === seat));
  };
  return { orderedPlayers, boardPlayer, activeBoards, spectatorSeat, opponents, ownEliminated,
    opponentView, showOwnOnly, showOpponentsOnly, detached, mainOpponents, showOpponentControls,
    opponentStyle, singleOpponent, isBoardHidden };
}
