import { Canvas, useThree } from "@react-three/fiber";
import { useLayoutEffect, useState, type ReactNode } from "react";
import { OrthographicCamera, PCFShadowMap, BasicShadowMap } from "three";
import { pitch } from "../../tabletop/scene/boardLayout/projection";
import { boardPixelRatio } from "../../tabletop/scene/cardTextures";
import { InitialPrograms } from "../../tabletop/scene/InitialPrograms";
import { Daylight } from "../../tabletop/scene/atlas/Terrain";
import { isFirefox } from "../../tabletop/renderingOptions";
import type { World } from "../../tabletop/scene/worlds";
import type { StageEvents } from "./SceneSupport";

type StageProps = StageEvents & { world: World; animated?: boolean; children: ReactNode };

function Lens({ world, animated, onReady, onUnavailable, software, onScale }: Omit<StageProps, "children"> & {
  software: boolean; onScale: (ratio: number) => void;
}) {
  const { camera, gl, size, scene, invalidate } = useThree();
  const { width, height } = size;

  useLayoutEffect(() => {
    const canvas = gl.domElement;
    const lose = () => onUnavailable();
    canvas.addEventListener("webglcontextlost", lose);
    const previous = scene.onAfterRender;
    let painted = false;
    scene.onAfterRender = () => {
      if (!painted) {
        painted = true;
        onReady();
      }
      // Counts from the renderer let the browser regression measure real resources.
      if (import.meta.env.DEV) {
        canvas.dataset.textures = String(gl.info.memory.textures);
        canvas.dataset.geometries = String(gl.info.memory.geometries);
        canvas.dataset.programs = String(gl.info.programs?.length ?? 0);
        canvas.dataset.calls = String(gl.info.render.calls);
        canvas.dataset.frame = String(gl.info.render.frame);
      }
    };
    return () => {
      scene.onAfterRender = previous;
      canvas.removeEventListener("webglcontextlost", lose);
    };
  }, [gl, scene, onReady, onUnavailable]);

  useLayoutEffect(() => {
    if (!(camera instanceof OrthographicCamera)) return;
    onScale(Math.min(software ? (animated ? .8 : 1) : 1.65, boardPixelRatio(width, height, software)));
    Object.assign(camera, { left: -width / 2, right: width / 2, top: height / 2, bottom: -height / 2 });
    camera.position.set(0, 1600 * Math.cos(pitch), 1600 * Math.sin(pitch));
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    invalidate();
  }, [gl, camera, width, height, invalidate, onScale, animated, software]);

  return <Daylight world={world} width={width} depth={height / Math.cos(pitch)} />;
}

/** The campaign keeps one Fiber root while the reward identity changes. A hidden route unmounts the root. */
export function CampaignStage({ children, ...settings }: StageProps) {
  const [software, setSoftware] = useState(false);
  const [pixelRatio, setPixelRatio] = useState(1);
  return <div aria-hidden="true" style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
    <Canvas orthographic frameloop="demand" flat dpr={pixelRatio}
      shadows={software ? false : { type: isFirefox() ? BasicShadowMap : PCFShadowMap }}
      camera={{ near: 1, far: 4000, position: [0, 1600, 0] }}
      gl={{ antialias: true, alpha: true, powerPreference: "low-power" }}
      onCreated={({ gl }) => {
        const context = gl.getContext();
        const info = isFirefox() ? null : context.getExtension("WEBGL_debug_renderer_info");
        const renderer = context.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? context.RENDERER);
        if (/swiftshader|llvmpipe|softpipe|software rasterizer/i.test(renderer)) {
          gl.shadowMap.enabled = false;
          gl.domElement.dataset.softwareRasterizer = "true";
          setSoftware(true);
        }
        gl.debug.onShaderError = settings.onUnavailable;
      }}>
      <Lens {...settings} software={software} onScale={setPixelRatio} />
      {children}
      <InitialPrograms />
    </Canvas>
  </div>;
}
