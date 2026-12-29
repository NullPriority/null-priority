import { useEffect, useMemo } from "react";
import { useThree } from "@react-three/fiber";
import { createSurface } from "../../tabletop/scene/boardCanvas/geometry";
import { CampaignStage } from "./CampaignStage";
import { TownPiece } from "./TownPieces";
import { Compass } from "./Compass";
import { townSites, type WarTableProps } from "../presentation";
import type { StageEvents } from "./SceneSupport";

type AtlasProps = WarTableProps & { reduced: boolean };
function Places({ towns, selectedId, reduced, finale, completed }: AtlasProps) {
  const width = useThree(state => state.size.width);
  const shadow = useMemo(() => createSurface("shadow"), []);
  useEffect(() => () => shadow.dispose(), [shadow]);
  return <>
    <hemisphereLight color="#fff3c5" groundColor="#9b867a" intensity={.83} />
    <directionalLight position={[100,180,350]} intensity={.96} color="#c1d7ff" />
    <Compass role={towns.find(town => town.id === selectedId)?.role} reduced={reduced} finale={finale} />
    {towns.map(town => {
      const { x, y } = townSites[town.role];
      return <TownPiece key={town.id} x={x} y={y} site={town.role} occupied={town.occupied}
        front={town.front} selected={selectedId === town.id} safe={town.protected} reduced={reduced} shadow={shadow} />;
    })}
    <TownPiece x={.5} y={width < 550 ? .129 : .151} site="boss"
      shadow={shadow} reduced={reduced} selected={finale} safe={completed} />
    <TownPiece x={.5} y={.762} site="refuge" shadow={shadow} reduced={reduced} />
  </>;
}

export default function Atlas({ onReady, onUnavailable, ...props }: AtlasProps & StageEvents) {
  const selected = props.towns.find(town => town.id === props.selectedId);
  const world = props.completed ? "maple" : props.finale ? "eclipse" : selected ? townSites[selected.role].world : "maple";
  return <CampaignStage world={world} onReady={onReady} onUnavailable={onUnavailable}>
    <Places {...props} />
  </CampaignStage>;
}
