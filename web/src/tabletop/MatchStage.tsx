import { useContext, useLayoutEffect, useRef, type ComponentProps } from "react";
import { record } from "../choices";
import MeridianFrame from "./MeridianFrame";
import type { SceneSeat } from "./scene/boardLayout";
import { sceneCommanderDamage } from "./scene/selectSceneSeats";
import { FinalCombat } from "./useFinalCombat";

type Props = ComponentProps<typeof MeridianFrame> & { finished: boolean };

// Keep only visible board placements from this connection, never the hand,
// action packet, or a different spectator / rewind context.
export default function MatchStage({finished, ...props}: Props) {
  const finish = useContext(FinalCombat);
  const prior = useRef<{scope: string; seats: SceneSeat[]} | null>(null);
  const scope = props.boardMotion?.scope;
  useLayoutEffect(() => {
    if (!scope) prior.current = null;
    else if (!finished && !props.playback) {
      prior.current = {scope, seats: props.seats.map(seat => ({
        ...seat, active: false, priority: false, hand: 0, knownHandCount: 0,
      }))};
    }
  }, [finished, props.playback, props.seats, scope]);
  if (!finished) return <MeridianFrame {...props}/>;
  const previous = scope && prior.current?.scope === scope ? prior.current.seats : [];
  const current = new Map(props.seats.map(row => [row.id, row]));
  const rows = previous.length ? previous.map(row => {
    const live = current.get(row.id);
    if (!live) {
      const final = record(record(props.boardMotion?.view.state.players)[row.id]);
      return {...row, life: typeof final.life === "number" ? final.life : row.life,
        damage: finish?.phase !== "strike" && final.cmd_dmg ? sceneCommanderDamage(final.cmd_dmg) : row.damage};
    }
    return {...live, lanes: props.playback ? row.lanes : live.lanes};
  }) : props.seats;
  if (props.playback) return <MeridianFrame {...props} seats={rows}/>;
  const empty = !rows.some(row => Object.values(row.lanes).some(lane => lane.length));
  const pose = finish && (finish.phase === "defeat" || finish.phase === "celebrate") ? {
    defeated: finish.defeated, winner: finish.phase === "celebrate" ? finish.winner : undefined,
  } : undefined;
  return <MeridianFrame {...props} finished seats={rows.map(row => ({...row, priority: false}))} hand={null} hasHandEntries={false}
    finalScenery={empty}
    handControls={null} controls={null} compactStack={undefined}
    seatObservation={props.seatObservation && { ...props.seatObservation, online: Boolean(finish), emotes: [], pose }}
    boardMotion={finish ? props.boardMotion : undefined} out={[]} />;
}
