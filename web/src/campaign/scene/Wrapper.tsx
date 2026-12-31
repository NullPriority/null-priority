import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { DoubleSide, Group, Mesh, MeshBasicMaterial } from "three";
import { pitch, screenToWorld } from "../../tabletop/scene/boardLayout/projection";
import { createSurface } from "../../tabletop/scene/boardCanvas/geometry";
import type { World } from "../../tabletop/scene/worlds";
import { townSites, type CampaignPack } from "../presentation";
import type { StageEvents } from "./SceneSupport";
import { CampaignStage } from "./CampaignStage";
import RasterPack from "./RasterPack";
import { RewardCards } from "./RewardCards";
import { Sparks } from "./Sparks";
import { Halo } from "./Halo";
import { foilFinish } from "./printFinish";
import { flexPanel, wrapperPanel } from "./foil";
import { clamp, phases, landing, landingMs, type Flight } from "./packMotion";
import { linerPrint, wrapperPrint } from "./packTextures";

type Opening = { pack: CampaignPack; flight?: Flight; pull: RefObject<number>; finished: boolean };
const pieces = [-1,1,"strip"] as const;

// Resolve a software adapter once in the idle module load. A 1×1 probe needs no
// Three scene or shader programs and is released before any pack is displayed.
function softwareAdapter() {
  if (typeof document === "undefined" || typeof WebGL2RenderingContext === "undefined") return;
  const probe = document.createElement("canvas");
  probe.width = probe.height = 1;
  const gl = probe.getContext("webgl2",{antialias:false,powerPreference:"low-power"});
  if (!gl) return;
  try {
    const info = /Firefox\//i.test(navigator.userAgent) ? null : gl.getExtension("WEBGL_debug_renderer_info");
    const name = gl.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER) as string;
    if (/swiftshader|llvmpipe|softpipe|software rasterizer/i.test(name)) return name;
  } finally {
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  }
}
const preparedAdapter = softwareAdapter();

/** Choreography is a pure function of elapsed time. Frames never change an entitlement. */
function Packet({ pack, flight, pull, world, finished }: Opening & { world: World }) {
  const { size, invalidate, gl } = useThree();
  const position = screenToWorld({ x: size.width * .5, y: size.height * .438 },size,0);
  const width = Math.min(size.width * .5, size.height * .49);
  const arrived = useRef(0);
  const progress = useRef(0);
  const tilt = useRef({ x:0, y:0, aimX:0, aimY:0 });
  const last = useRef({ tear:0, peel:0 });
  const body = useRef<Group>(null);
  const foil = useRef<Group>(null);
  const seal = useRef<Group>(null);
  const strip = useRef<Group>(null);
  const shadow = useRef<MeshBasicMaterial>(null);
  const print = useMemo(() => wrapperPrint(world,!!pack.boss), [world, pack.boss]);
  const liner = useMemo(linerPrint, []);
  const finish = useMemo(() => foilFinish(liner), [liner]);
  const panels = useMemo(() => pieces.map(wrapperPanel), []);
  const contact = useMemo(() => createSurface("shadow"), []);
  useEffect(() => {
    const cancel = print.load(invalidate);
    return () => { cancel(); print.map.dispose(); };
  }, [print, invalidate]);
  useEffect(() => () => {
    contact.dispose();
    liner.dispose();
    panels.forEach(panel => panel.dispose());
  }, [contact,liner,panels]);
  useEffect(() => {
    const surface = gl.domElement.closest<HTMLElement>(".ember-pack-surface");
    if (!surface || finished || flight) return;
    const pointer = (event: PointerEvent) => {
      if (event.pointerType === "touch") { invalidate(); return; }
      const bounds = surface.getBoundingClientRect();
      tilt.current.aimX = clamp(.5 + (event.clientX-bounds.left-size.width/2) / (width*1.7)) * 2 - 1;
      tilt.current.aimY = clamp(.5 + (event.clientY-bounds.top-size.height*.438) / (width*2)) * 2 - 1;
      invalidate();
    };
    const reset = () => { tilt.current.aimX = tilt.current.aimY = 0; invalidate(); };
    surface.addEventListener("pointermove",pointer);
    surface.addEventListener("pointerleave",reset);
    surface.addEventListener("pointercancel",reset);
    return () => {
      surface.removeEventListener("pointermove",pointer);
      surface.removeEventListener("pointerleave",reset);
      surface.removeEventListener("pointercancel",reset);
      tilt.current.aimX = tilt.current.aimY = 0;
    };
  }, [gl,finished,flight,size.width,size.height,width,invalidate]);
  useLayoutEffect(() => {
    arrived.current = 0;
    invalidate();
  }, [pack.id,invalidate]);
  useLayoutEffect(() => { invalidate(); }, [flight,finished,invalidate]);

  useFrame((_,delta) => {
    if (finished || !body.current || !foil.current || !strip.current || !seal.current) return;
    const now = performance.now();
    const landed = arrived.current ? (now - arrived.current) / landingMs : 0;
    const land = flight && !arrived.current ? 1 :
      clamp(landed + (flight?.start ? (now - flight.start)/310 : 0));
    const t = flight?.start ? clamp((now - flight.start) / flight.duration) : pull.current;
    const pose = landing(land);
    const { time, tear, peel, seal: release, discard, glint: sweep } = phases(t, !!pack.boss);
    progress.current = time;
    const lean = tilt.current;
    const follow = 1 - Math.exp(-13*Math.min(.05,delta));
    lean.x += (lean.aimX - lean.x) * follow;
    lean.y += (lean.aimY - lean.y) * follow;
    const shifting = Math.abs(lean.x - lean.aimX) + Math.abs(lean.y - lean.aimY) > .008;
    finish.glint.value = flight ? -.2 + 1.8*sweep : -.4 + 1.46*land + .72*lean.x - .25*lean.y;
    body.current.position.set(pose.x, -pose.y, pose.lift);
    body.current.rotation.set(lean.y*.094,lean.x*.176,pose.roll * (1-peel));
    foil.current.visible = discard < 1;
    foil.current.position.set(.28*discard, -2.4*discard, -.28*discard);
    foil.current.rotation.set(-pitch + pose.tilt + peel*.16, -.46*discard, .35*discard);
    if (last.current.tear !== tear || last.current.peel !== peel) {
      for (let i=0; i<panels.length; i++) flexPanel(panels[i], pieces[i], tear, peel);
      last.current.tear = tear;
      last.current.peel = peel;
    }
    strip.current.visible = peel < .93;
    strip.current.position.set(.69*peel, .74*peel, .35*peel);
    strip.current.rotation.z = -.94*peel;
    seal.current.position.set(-.82*release, -.196 + release*.27 - 1.67*peel, .114 + release*.19);
    seal.current.rotation.set(release*.93, release*1.11, -release*2.28);
    seal.current.scale.setScalar(1-.84*peel);
    if (shadow.current) shadow.current.opacity = (1-discard) * (.87 - pose.lift);
    if ((arrived.current && land < 1) || (flight && t < 1) || shifting) invalidate();
  }, -1); // Publish this frame's time before the foil, prints and flecks sample it.

  return <group position={position} visible={!finished}>
    <group scale={width}>
      <mesh rotation-x={-Math.PI/2} position={[.017,0,.054]}>
        <planeGeometry args={[1.57, 2.21]} />
        <meshBasicMaterial ref={shadow} transparent depthWrite={false} map={contact} />
      </mesh>
      <group rotation-x={pitch - Math.PI / 2}>
        <Halo progress={progress} boss={pack.boss} />
        <group ref={body}>
          <group ref={foil}>
            <mesh position-z={-.031} castShadow onAfterRender={() => {
              if (!arrived.current && !gl.domElement.dataset.preparing) {
                arrived.current = performance.now() - (flight ? landingMs : 0);
                invalidate();
              }
            }}>
              <boxGeometry args={[.998,1.595,.033]} />
              <meshBasicMaterial map={liner} color="#928d8a" />
            </mesh>
            {panels.map((panel,i) => <group key={i} ref={i === 2 ? strip : undefined}>
              <mesh geometry={panel}>
                <meshBasicMaterial map={print.map} side={DoubleSide} onBeforeCompile={finish.compile} />
              </mesh>
            </group>)}
            <group ref={seal}>
              <mesh rotation-x={Math.PI/2} castShadow>
                <cylinderGeometry args={[.139,.142,.028,19]} />
                <meshBasicMaterial color={pack.boss ? "#66294a" : "#9c302c"} />
              </mesh>
              <mesh position-z={.014}>
                <torusGeometry args={[.113,.009,5,28]} />
                <meshBasicMaterial color="#efb95d" />
              </mesh>
              {[0,Math.PI/2].map(angle => <mesh key={angle} position-z={.023} rotation-z={angle} scale={[.036,.099,.018]}>
                <octahedronGeometry /><meshBasicMaterial color="#ffe092" />
              </mesh>)}
            </group>
          </group>
          <RewardCards pack={pack} progress={progress} packWidth={width} />
          <Sparks progress={progress} boss={pack.boss} />
        </group>
      </group>
    </group>
  </group>;
}

export default function Wrapper({ onReady, onUnavailable, ...props }: Opening & StageEvents) {
  const world = props.pack.boss ? "eclipse" : props.pack.theme ? townSites[props.pack.theme].world : "tide";
  const [adapter, setAdapter] = useState(preparedAdapter);
  if (adapter) return <RasterPack {...props} world={world} adapter={adapter} onReady={onReady}
    onUnavailable={onUnavailable} />;
  return <CampaignStage world={world} animated onSoftware={setAdapter} onReady={onReady} onUnavailable={onUnavailable}>
    <Packet {...props} world={world} />
  </CampaignStage>;
}
