import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { DoubleSide, Group, type BufferGeometry, type Texture } from "three";
import { screenToWorld } from "../../tabletop/scene/boardLayout/projection";
import { sculptSite, type Signals } from "./landmarks";
import type { Site } from "./miniatures";

export function Masonry({ shape, dim = false, grain }: { shape: BufferGeometry; dim?: boolean; grain?: Texture }) {
  const software = useThree((state) => state.gl.domElement.dataset.softwareRasterizer === "true");
  const paint = {
    side: DoubleSide,
    vertexColors: true,
    color: dim ? "#d4acb1" : "#fff",
    map: grain ?? null,
  } as const;
  // Keep the same directional shading with fewer fragment operations on software WebGL.
  return (
    <mesh geometry={shape} castShadow receiveShadow>
      {software ? (
        <meshLambertMaterial {...paint} />
      ) : (
        <meshStandardMaterial {...paint} roughness={0.77} metalness={0.055} />
      )}
    </mesh>
  );
}

export function Lightwork({ shape, soft = false }: { shape: BufferGeometry; soft?: boolean }) {
  if (!shape.getAttribute("position").count) return null;
  return (
    <mesh geometry={shape} renderOrder={soft ? 2 : 0}>
      <meshBasicMaterial side={DoubleSide} vertexColors transparent={soft} depthWrite={!soft} forceSinglePass />
    </mesh>
  );
}

export function TownPiece({
  site,
  x,
  y,
  reduced,
  ...signal
}: Signals & {
  site: Site;
  x: number;
  y: number;
  reduced: boolean;
}) {
  const { size, invalidate } = useThree();
  const root = useRef<Group>(null);
  const steam = useRef<Group>(null);
  const started = useRef(0);
  const { occupied, front, threatened, atRisk, selected, safe, protected: guarded, liberated, expedition } = signal;
  const model = useMemo(() => {
    const town = sculptSite(site, {
      occupied,
      front,
      threatened,
      atRisk,
      selected,
      safe,
      protected: guarded,
      liberated,
      expedition,
    });
    return {
      solid: town.stone.finish(),
      lamps: town.lamps.finish(),
      mist: town.veil.finish(),
      smoke: town.drift.finish(),
    };
  }, [site, occupied, front, threatened, atRisk, selected, safe, guarded, liberated, expedition]);
  useEffect(
    () => () => {
      for (const shape of Object.values(model)) shape.dispose();
    },
    [model],
  );
  const center = site === "refuge" || site === "boss";
  const scale = Math.min(
    size.width * (center ? 0.097 : 0.134),
    size.height * (site === "boss" ? 0.111 : center ? 0.119 : 0.157),
  );
  const yaw = site === "boss" ? 0.036 : site === "refuge" ? -0.123 : x < 0.5 ? 0.188 : -0.213;
  useLayoutEffect(() => {
    started.current = performance.now();
    invalidate();
  }, [model, reduced, invalidate]);

  useFrame(() => {
    if (!root.current) return;
    const t = Math.max(0, (performance.now() - started.current) / 1000);
    const impulse = reduced || t > 0.72 ? 0 : Math.sin((Math.PI * t) / 0.72) * (1 - t / 0.72);
    root.current.rotation.y = yaw + (selected ? 0.056 - impulse * 0.085 : 0);
    root.current.scale.setScalar(selected ? 1.042 + impulse * 0.058 : 1);
    if (steam.current) {
      const lift = reduced ? 0 : Math.sin((Math.min(t, 1.9) * Math.PI) / 1.9);
      steam.current.position.set(lift * 0.065, lift * 0.126, -lift * 0.052);
    }
    // Finite acknowledgement, then the scene sleeps until another map change.
    if (!reduced && ((selected && t < 0.72) || (model.smoke.getAttribute("position").count && t < 1.9))) invalidate();
  });
  // Leave the eclipse corona above the tallest spire clear of the chart frame.
  const vertical = site === "boss" ? (size.width < 550 ? 0.995 : 1.115) : 1.223;
  return (
    <group
      position={screenToWorld({ x: size.width * x, y: size.height * y }, size, 0)}
      scale={[scale, scale * vertical, scale * 0.754]}
    >
      <group ref={root}>
        <Masonry shape={model.solid} dim={occupied} />
        <Lightwork shape={model.lamps} />
        <Lightwork shape={model.mist} soft />
        <group ref={steam}>
          <Lightwork shape={model.smoke} soft />
        </group>
      </group>
    </group>
  );
}
