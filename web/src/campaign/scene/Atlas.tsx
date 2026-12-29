import { useEffect, useMemo } from "react";
import { useThree } from "@react-three/fiber";
import { pitch } from "../../tabletop/scene/boardLayout/projection";
import { CampaignStage } from "./CampaignStage";
import { Lightwork, Masonry, TownPiece } from "./TownPieces";
import { Compass } from "./Compass";
import type { Site } from "./miniatures";
import { depth, lightCrossing, sculptTerrain, span, surfaceGrain } from "./terrain";
import { townSites, type WarTableProps } from "../presentation";
import type { StageEvents } from "./SceneSupport";

type AtlasProps = WarTableProps & { reduced: boolean };

function Coastlands({ occupation, secured, target }: { occupation: string; secured: boolean; target?: Site }) {
  const { width, height } = useThree((state) => state.size);
  const grain = useMemo(surfaceGrain, []);
  useEffect(() => () => grain.dispose(), [grain]);
  const lanterns = useMemo(() => lightCrossing(target), [target]);
  useEffect(() => () => lanterns.dispose(), [lanterns]);
  const terrain = useMemo(() => sculptTerrain(occupation.split(","), secured), [occupation, secured]);
  useEffect(
    () => () => {
      for (const shape of Object.values(terrain)) shape.dispose();
    },
    [terrain],
  );
  // Fixed top-plane anchors, even when the CSS chart switches to portrait.
  return (
    <group scale={[width / span, height / depth, height / depth / Math.cos(pitch)]}>
      <group position={[-span / 2, 0, -depth / 2]}>
        <Masonry shape={terrain.land} grain={grain} />
        <Lightwork shape={terrain.water} />
        <Lightwork shape={terrain.mist} soft />
        <Lightwork shape={lanterns} soft />
      </group>
    </group>
  );
}

function Places({ towns, selectedId, reduced, finale, completed, raid }: AtlasProps) {
  const { width, height } = useThree((state) => state.size);
  const breadth = Math.max(width, height);
  const occupation = towns
    .filter((t) => t.occupied)
    .map((t) => t.role)
    .sort()
    .join(",");
  const bossFocused = selectedId === "boss" || (!selectedId && finale);
  const role = towns.find((town) => town.id === selectedId)?.role;
  const target = bossFocused ? "boss" : selectedId === "refuge" ? "refuge" : role;
  const sky = completed ? "#fff3ca" : finale ? "#fee0ca" : "#fff0d5";
  return (
    <>
      <hemisphereLight color={sky} groundColor="#8194aa" intensity={1.55} />
      <directionalLight
        color="#ffe6bf"
        position={[-breadth * 0.72, breadth * 1.1, -breadth * 0.53]}
        intensity={2.01}
        castShadow
        shadow-mapSize={[1024, 1024]}
        shadow-normalBias={0.41}
        shadow-bias={-0.00013}
        shadow-camera-left={-breadth * 0.83}
        shadow-camera-right={breadth * 0.83}
        shadow-camera-bottom={-breadth * 0.83}
        shadow-camera-top={breadth * 0.83}
        shadow-camera-far={Math.max(2200, breadth * 3)}
        shadow-intensity={0.63}
      />
      <directionalLight
        color="#b1ddff"
        position={[breadth * 0.48, breadth * 0.38, breadth * 0.81]}
        intensity={0.85}
      />
      <Coastlands occupation={occupation} secured={Boolean(completed)} target={target} />
      <Compass selected={selectedId} role={role} reduced={reduced} caravan={Boolean(raid)} />
      {towns.map((town) => {
        const { x, y } = townSites[town.role];
        return (
          <TownPiece
            key={town.id}
            x={x}
            y={y}
            site={town.role}
            occupied={town.occupied}
            front={town.front}
            threatened={town.threatened}
            atRisk={town.atRisk}
            expedition={town.expedition}
            liberated={town.liberated}
            selected={selectedId === town.id}
            protected={town.protected || completed}
            reduced={reduced}
          />
        );
      })}
      <TownPiece
        x={0.5}
        y={width < 550 ? 0.129 : 0.151}
        site="boss"
        reduced={reduced}
        selected={bossFocused}
        safe={completed}
      />
      <TownPiece x={0.5} y={0.762} site="refuge" selected={selectedId === "refuge"} reduced={reduced} />
    </>
  );
}

export default function Atlas({ onReady, onUnavailable, ...props }: AtlasProps & StageEvents) {
  const selected = props.towns.find((town) => town.id === props.selectedId);
  const world = props.completed
    ? "maple"
    : props.finale
      ? "eclipse"
      : selected
        ? townSites[selected.role].world
        : "maple";
  return (
    <CampaignStage world={world} onReady={onReady} onUnavailable={onUnavailable}>
      <Places {...props} />
    </CampaignStage>
  );
}
