import { Canvas, useThree } from "@react-three/fiber";
import { useLayoutEffect, useState, type ReactNode } from "react";
import { OrthographicCamera, PCFShadowMap, BasicShadowMap } from "three";
import { pitch } from "../../tabletop/scene/boardLayout/projection";
import { boardPixelRatio } from "../../tabletop/scene/cardTextures";
import { InitialPrograms } from "../../tabletop/scene/InitialPrograms";
import { isFirefox } from "../../tabletop/renderingOptions";
import type { World } from "../../tabletop/scene/worlds";
import type { StageEvents } from "./SceneSupport";
import { PackPrograms } from "./PackPrograms";

type StageProps = StageEvents & { world: World; animated?: boolean; onSoftware?: (name:string)=>void; children: ReactNode };

function Lens({ animated, onReady, onUnavailable, software, onScale }: Omit<StageProps, "children"> & {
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
    // Printed inspection stays native resolution. A moving pack needs neither an off-screen
    // shadow pass nor the table's supersampling and antialiasing at the same time.
    const cap = animated ? (software ? .68 : 1.3) : (software ? 1 : 1.65);
    onScale(Math.min(cap, boardPixelRatio(width, height, software)));
    Object.assign(camera, { left: -width / 2, right: width / 2, top: height / 2, bottom: -height / 2 });
    camera.position.set(0, 1600 * Math.cos(pitch), 1600 * Math.sin(pitch));
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    invalidate();
  }, [gl, camera, width, height, invalidate, onScale, animated, software]);

  return null;
}

/** The campaign keeps one Fiber root while the reward identity changes. A hidden route unmounts the root. */
export function CampaignStage({ children, ...settings }: StageProps) {
  const [software, setSoftware] = useState(false);
  const [active, setActive] = useState(!settings.animated);
  const [pixelRatio, setPixelRatio] = useState(1);
  return <div aria-hidden="true" style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
    <Canvas orthographic frameloop="demand" flat dpr={pixelRatio}
      shadows={software || settings.animated ? false : { type: isFirefox() ? BasicShadowMap : PCFShadowMap }}
      camera={{ near: 1, far: 4000, position: [0, 1600, 0] }}
      gl={{ antialias: !settings.animated, alpha: true, powerPreference: "low-power" }}
      onCreated={({ gl }) => {
        const context = gl.getContext();
        const info = isFirefox() ? null : context.getExtension("WEBGL_debug_renderer_info");
        const renderer = context.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? context.RENDERER);
        if (/swiftshader|llvmpipe|softpipe|software rasterizer/i.test(renderer)) {
          gl.shadowMap.enabled = false;
          gl.domElement.dataset.softwareRasterizer = "true";
          setSoftware(true);
          if (settings.onSoftware) {
            settings.onSoftware(renderer);
            return;
          }
        }
        gl.debug.onShaderError = settings.onUnavailable;
        setActive(true);
      }}>
      {active && <>
        <Lens {...settings} software={software} onScale={setPixelRatio} />
        {children}
        {settings.animated ? <PackPrograms /> : <InitialPrograms />}
      </>}
    </Canvas>
  </div>;
}
