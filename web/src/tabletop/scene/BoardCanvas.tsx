import type { Volley } from "../../useLoopPlayback";
import { LoopVolley } from "./LoopVolley";
import { usePermanentClock, usePuckKit } from "./PermanentBody";
import { InitialPrograms } from "./InitialPrograms";
import { Daylight, Terrain } from "./atlas/Terrain";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { BufferGeometry, CanvasTexture, Color, Float32BufferAttribute, type Group, MeshBasicMaterial, OrthographicCamera, BasicShadowMap, PCFShadowMap, PerspectiveCamera, PlaneGeometry, SRGBColorSpace } from "three";
import type { Sleeves } from "../sleeveArt";
import { useBoardTextures } from "./useBoardTextures";
import { boardPixelRatio, mainBoardTextureBudget, rgbaTextureBytes } from "./cardTextures";
import { isFirefox } from "../renderingOptions";
import type { TableObjectSelection } from "../../PublicActionDraft";
import type { AvatarPose } from "./SeatAvatar";
import type { Loadout } from "../motion/effectLibrary";
import { useResolution } from "../motion/useResolution";
import { ResolutionEffects } from "./ResolutionEffects";
import { useSlabDrop } from "./useSlabDrop";
import { GroveWatcher } from "./atlas/GroveWatcher";
import { FoxWalker } from "./atlas/FoxWalker";
import { ResidentWatcher } from "./atlas/ResidentWatcher";
import { JadeRiver } from "./atlas/JadeRiver";
import { LivingStage } from "./atlas/LivingStage";
import { RelicStage } from "./atlas/RelicStage";
import { WorldVisitors } from "./atlas/WorldVisitors";
import type { Visit } from "./atlas/visitPath";
import { WorldLife } from "./WorldLife";
import type { World } from "./worlds";
import { useWorldFloor, type LifeRef } from "./useWorldFloor";
import { FaceClearance } from "./FaceClearance";
import { RosterAvatar } from "./characters/RosterAvatar";
import { defaultFigure, isFigure } from "../motion/figureCatalog";
import type { SeatAvatarObservation } from "../motion/seatAvatarMotion";
import type { BoardMotion } from "../motion/planCues";
import { useTapMotion } from "./useTapMotion";
import { ArrivalEffects } from "./ArrivalEffects";
import type { ArrivalStyle } from "../arrivalAppearance";
import type { ActiveArrival } from "../motion/usePermanentArrivals";
import { useCombatContacts, type CombatContactDriver } from "./CombatContacts";
import { fieldOfView, guideHeight, perspectiveDistance, pitch, rectCenter, sceneArtworkKey, screenToWorld, tableSurface, type BoardLayout, type CardPlacement, type SceneCard, type Size } from "./boardLayout";
import { commandHalf, createCardSlab, createCardSlabMaterial, createSurface, noPicking } from "./boardCanvas/geometry";
import { BoardCardSlabs } from "./boardCanvas/BoardCardSlabs";

const defaultEffects: Loadout = {};

type BoardCanvasProps = {
  volley?: Volley;
  candidates?: readonly string[];
  payment?: { eligible: readonly string[]; selected: readonly string[] };
  sleeves: Sleeves;
  matches?: ReadonlyMap<string, import("../../MatchArtwork").BoardPrint>;
  world?: World;
  effects?: Loadout;
  exploring?: boolean;
  size: Size;
  layout: BoardLayout;
  highlighted?: string;
  cardTargets?: readonly string[];
  stackSource?: string;
  sourceSeat?: string;
  combatSelection?: TableObjectSelection;
  inspect: (placement: CardPlacement, entered: boolean, member?: SceneCard) => void;
  activate: (placement: CardPlacement, detail: number) => void;
  seatObservation?: SeatAvatarObservation;
  boardMotion?: BoardMotion;
  traveling?: ReadonlySet<string>;
  zoneFlights?: ReadonlySet<string>;
  arrivals: readonly ActiveArrival[];
  arrivalStyle: ArrivalStyle;
  ready?: () => void;
  waitForTerrain?: boolean;
  unavailable: () => void;
  onArtworkFallbacks: (keys: ReadonlySet<string>) => void;
  perspective?: boolean;
  contactDriver?: RefObject<CombatContactDriver | null>;
};

function Field({ size, waitForTerrain, candidates, payment, volley, sleeves, world, effects, matches, exploring, wake, layout, highlighted, cardTargets, stackSource, sourceSeat, combatSelection, inspect, activate, seatObservation, boardMotion, traveling, zoneFlights, arrivals, arrivalStyle, ready, unavailable, onArtworkFallbacks, perspective, contactDriver }: BoardCanvasProps & { wake: LifeRef }) {
  const camera = useThree(state => state.camera) as OrthographicCamera | PerspectiveCamera;
  const gl = useThree(state => state.gl);
  const invalidate = useThree(state => state.invalidate);
  useLayoutEffect(() => {
    const redraw = () => invalidate();
    gl.domElement.addEventListener("meridian-request-projection", redraw);
    return () => gl.domElement.removeEventListener("meridian-request-projection", redraw);
  }, [gl, invalidate]);
  const physical = tableSurface(size, perspective);
  const depth = physical.height / Math.cos(pitch);
  const surfaceCenter = screenToWorld(rectCenter(physical), size, 0);
  const gaze = useRef<Visit | undefined>(undefined);
  const floor = useWorldFloor(world, size, physical.width, depth, surfaceCenter[2], wake,
    Boolean(boardMotion), layout, seatObservation?.turn, Boolean(exploring));
  const materials = useMemo(() => ({ cloth: createSurface("cloth"), shadow: createSurface("shadow") }), []);
  const backs = useMemo(() => {
    const bySeat = new Map<string, CanvasTexture>();
    const prints = new Map<HTMLCanvasElement, CanvasTexture>();
    for (const [seat, { canvas }] of sleeves) {
      const texture = prints.get(canvas) ?? new CanvasTexture(canvas);
      texture.colorSpace = SRGBColorSpace;
      prints.set(canvas, texture);
      bySeat.set(seat, texture);
    }
    return { bySeat, textures: [...prints.values()] };
  }, [sleeves]);
  useEffect(() => () => { for (const texture of backs.textures) texture.dispose(); }, [backs]);
  const sceneTextureBytes = floor.budget + [...Object.values(materials), ...backs.textures].reduce((total, texture) => {
    const canvas = texture.image as HTMLCanvasElement;
    return total + rgbaTextureBytes(canvas.width, canvas.height);
  }, 0);
  const resolved = useResolution(boardMotion, layout, size, effects ?? defaultEffects, !world || Boolean(floor.image), matches, Boolean(contactDriver));
  const textures = useBoardTextures(layout.cards, resolved.extras, Math.max(1, Math.min(8, gl.capabilities.getMaxAnisotropy())),
    mainBoardTextureBudget - sceneTextureBytes, gl.capabilities.maxTextureSize, unavailable, onArtworkFallbacks, candidates ?? payment?.eligible ?? combatSelection?.refs);
  const rig = useMemo(() => ({ avatars: new Map<string, AvatarPose>(), cards: new Map<string, Group>() }), []);
  const departing = resolved.acts.flatMap(act => act.marks.flatMap(m => m.origin ? [m.origin] : []));
  const kit = usePuckKit(departing.length ? [...layout.cards, ...departing] : layout.cards);
  const clock = usePermanentClock(Boolean(boardMotion) && layout.cards.some(row =>
    !row.zone && !row.relation && (row.card?.summoningSick || row.card?.abilities?.some(a => ["flying", "shroud", "hexproof"].includes(a.keyword)))));
  const contacts = useCombatContacts({ layout, size, rig, driver: contactDriver, artFor: row => {
    const key = sceneArtworkKey(row.card);
    return key ? textures.get(key)?.texture : undefined;
  } });
  const slabs = useMemo(() => ({
    normal: createCardSlab(["#a9946d", "#a9946d", "#233740", "#0a141e", "#786851", "#97815c"]),
    highlighted: createCardSlab(["#e5d4ab", "#e5d4ab", "#233740", "#e5d4ab", "#e5d4ab", "#e5d4ab"]),
    empty: createCardSlab(["#34484a", "#34484a", "#112930", "#34484a", "#34484a", "#34484a"]),
    material: createCardSlabMaterial(),
  }), []);
  const commandFaces = useMemo(() => [commandHalf(0), commandHalf(1)], []);
  const hitPlane = useMemo(() => new PlaneGeometry(1, 1), []);
  const hitMaterial = useMemo(() => new MeshBasicMaterial({ visible: false }), []);
  const tapNodes = useTapMotion({ motion: boardMotion, layout, size, perspective });
  // A lease may finish between this React render and the next useFrame.
  // Move only the texture already bound to the committed mesh, never a
  // pending lease whose material is still a blank slab.
  const bound = new Map([...textures].map(([key, { texture, failed }]) => [key, { texture, failed }]));
  const drops = useSlabDrop(layout, size, Boolean(perspective), rig.cards, bound);
  const arrivalSlabs = useMemo(() => new Map<string, Group>(), []);
  const painted = useRef(new Map<string, string>());
  function noteEarlyDraw() {
    gl.domElement.dataset.unreadyPrintDraws = String(Number(gl.domElement.dataset.unreadyPrintDraws ?? 0) + 1);
  }
  function notePaint(card: SceneCard) {
    const key = sceneArtworkKey(card);
    if (!key || painted.current.get(card.id) === key) return;
    painted.current.set(card.id, key);
    gl.domElement.dataset.paintedPrints = [...painted.current.keys()].join(" ");
  }
  useLayoutEffect(() => {
    if (!import.meta.env.DEV && import.meta.env.VITE_TABLETOP_METRICS !== "1") return;
    const current = new Map(layout.cards.flatMap(row => [row.card, row.partner])
      .flatMap(card => {
        const key = sceneArtworkKey(card);
        return key && card ? [[card.id, key] as const] : [];
      }));
    for (const [ref, key] of painted.current) {
      if (current.get(ref) !== key || !textures.get(key)?.texture) painted.current.delete(ref);
    }
    gl.domElement.dataset.paintedPrints = [...painted.current.keys()].join(" ");
    const required = new Set(layout.cards.flatMap(row => [sceneArtworkKey(row.card), sceneArtworkKey(row.partner)].filter(Boolean)));
    const ready = [...textures.values()].filter(lease => lease.texture).length;
    gl.domElement.dataset.textureTarget = String(required.size);
    gl.domElement.dataset.textureReady = String(ready);
    gl.domElement.dataset.approvedTextures = String([...textures.entries()]
      .filter(([key, lease]) => key.startsWith("approved:") && lease.texture).length);
    gl.domElement.dataset.textureWidth = String(Math.max(0, ...[...textures.values()].map(lease => lease.sourceWidth)));
    const widths = [...textures.values()].filter(lease => lease.texture).map(lease => lease.width);
    gl.domElement.dataset.textureMinWidth = String(widths.length ? Math.min(...widths) : 0);
    gl.domElement.dataset.textureMaxWidth = String(Math.max(0, ...widths));
    gl.domElement.dataset.textureBytes = String(sceneTextureBytes + [...textures.values()]
      .reduce((total, lease) => total + (lease.bytes ?? 0), 0));
  });
  const pressed = useRef<string | null>(null);
  const hoveredMember = useRef<{ well: string; ref: string } | null>(null);

  useLayoutEffect(() => {
    if (camera instanceof OrthographicCamera) {
      Object.assign(camera, { left: -size.width / 2, right: size.width / 2, top: size.height / 2, bottom: -size.height / 2 });
    } else {
      camera.fov = fieldOfView;
      camera.aspect = size.width / size.height;
      camera.near = 80;
      camera.far = perspectiveDistance(size.height) + 2 * size.height;
    }
    const distance = perspective ? perspectiveDistance(size.height) : 1000;
    camera.position.set(0, distance * Math.cos(pitch), distance * Math.sin(pitch));
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    materials.cloth.repeat.set(physical.width / 105, depth / 105);
    invalidate();
  }, [camera, size.width, size.height, depth, physical.width, materials.cloth, perspective, invalidate]);

  useLayoutEffect(() => {
    const lost = (event: Event) => { event.preventDefault(); unavailable(); };
    gl.domElement.addEventListener("webglcontextlost", lost);
    if (gl.getContext().isContextLost()) unavailable();
    return () => gl.domElement.removeEventListener("webglcontextlost", lost);
  }, [gl, unavailable]);

  const notifiedReady = useRef(false);
  function printSettled(card: SceneCard | undefined) {
    if (card?.artKey === "waiting-for-print") return false;
    const key = sceneArtworkKey(card);
    if (!key) return true;
    const lease = bound.get(key);
    return Boolean(lease?.texture || lease?.failed);
  }
  const printsReady = () => layout.cards.every(({ card, partner }) => printSettled(card) && printSettled(partner));
  // While the hand is decoding another projection can replace an already
  // painted print. Invalidate its receipt until the new material is drawn.
  const pending = waitForTerrain && (!floor.settled || !printsReady());
  useLayoutEffect(() => {
    if (pending) gl.domElement.dataset.paintPending = "true";
    else if (!waitForTerrain) delete gl.domElement.dataset.paintPending;
  }, [gl, pending, waitForTerrain]);
  function revealScene() {
    floor.painted();
    if (pending) return;
    if (waitForTerrain && gl.domElement.dataset.paintPending) delete gl.domElement.dataset.paintPending;
    if (notifiedReady.current || !printsReady()) return;
    notifiedReady.current = true;
    ready?.();
  }

  useEffect(() => () => {
    for (const resource of Object.values(slabs)) resource.dispose();
    for (const face of commandFaces) face.dispose();
    hitPlane.dispose();
    hitMaterial.dispose();
    materials.shadow.dispose();
    materials.cloth.dispose();
  }, [slabs, commandFaces, hitPlane, hitMaterial, materials]);

  function stop(event: ThreeEvent<PointerEvent>) { event.stopPropagation(); }
  const ring = Math.min(size.width, size.height) * .34;
  const guides = useMemo(() => {
    const positions: number[] = [];
    const colors: number[] = [];
    for (const guide of layout.guides) {
      if (guide.river) continue;
      const color = new Color(guide.tone === "brass" ? "#edc88b" : "#a2b9bd");
      for (const point of [guide.from, guide.to]) {
        positions.push(...screenToWorld(point, size, guideHeight));
        colors.push(color.r, color.g, color.b);
      }
    }
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
    geometry.setAttribute("color", new Float32BufferAttribute(colors, 3));
    return geometry;
  }, [layout.guides, size]);
  // Dispose the old geometry with both attributes still attached so Three
  // releases both GPU buffers when the guide positions change.
  useEffect(() => () => guides.dispose(), [guides]);

  return <>
    <color attach="background" args={["#10232e"]} />
    {boardMotion && <LoopVolley volley={volley} layout={layout} size={size} />}
    <Daylight width={physical.width} depth={depth} world={world} />
    <Terrain breeze={Boolean(boardMotion)} width={physical.width} depth={depth} center={surfaceCenter} world={world}
      ready={revealScene} compile={floor.compile} texture={floor.image} cloth={materials.cloth} signal={floor.splash} light={floor.light} />
    {world && world !== "voyage" && floor.image && <WorldLife phase={floor.splash} world={world} unit={Math.min(3, size.height / 830)} />}
    {!floor.image && <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -.4, 0]} raycast={noPicking}>
      <ringGeometry args={[ring, ring + .7, 96]} />
      <meshBasicMaterial color="#a08256" transparent opacity={.46} />
    </mesh>}
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -.38, 0]} raycast={noPicking}>
      <ringGeometry args={[ring * .96, ring * .96 + .4, 96]} />
      <meshBasicMaterial color="#a08256" transparent opacity={.2} />
    </mesh>
    <lineSegments raycast={noPicking} geometry={guides}>
      <lineBasicMaterial vertexColors transparent opacity={.36} depthWrite={false} />
    </lineSegments>
    {(world === "library" || world === "transit") && floor.image && size.width >= 750 &&
      <ResidentWatcher key={"resident:" + world} world={world} size={size} layout={layout} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)} />}
    {world === "grove" && floor.image && size.width >= 750 && <GroveWatcher size={size} layout={layout} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)} />}
    {world === "jade" && floor.image && <JadeRiver perspective={Boolean(perspective)} size={size} layout={layout} enabled={!!boardMotion} signal={floor.splash} />}
    {world && floor.image && <LivingStage key={"living:" + world} world={world} layout={layout} size={size}
      enabled={Boolean(boardMotion)} motion={boardMotion} perspective={Boolean(perspective)} />}
    {world && floor.image && <RelicStage key={"relic:" + world} world={world} layout={layout} size={size} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)} />}
    {world === "maple" && floor.image && <FoxWalker size={size} layout={layout} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)} />}
    {world && floor.image && <WorldVisitors exploring={Boolean(exploring)} gaze={gaze} size={size} world={world} layout={layout} motion={boardMotion} perspective={Boolean(perspective)} />}
    {layout.seats.map(seat => {
      const choice = seatObservation?.figures?.[seat.seat.id];
      const model = isFigure(choice) ? choice : defaultFigure(seat.seat.id);
      return <RosterAvatar gaze={gaze} displayWidth={seat.avatar.width} key={seat.seat.id + model} model={model} anchor={seat} size={size}
        motion={Boolean(seatObservation) && !seat.seat.retiring} observation={seatObservation}
        illuminated={!seat.seat.retiring && sourceSeat === seat.seat.id} register={pose => {
          if (pose && !seat.seat.retiring) rig.avatars.set(seat.seat.id, pose); else rig.avatars.delete(seat.seat.id);
        }} />;
    })}
    {contacts}
    <ResolutionEffects acts={resolved.acts} textures={textures} cards={rig.cards} kit={kit} shadow={materials.shadow} />
    <FaceClearance />
    <ArrivalEffects placements={layout.cards} active={arrivals} size={size} style={arrivalStyle} slabs={arrivalSlabs} />
    <BoardCardSlabs
      layout={layout}
      size={size}
      world={world}
      candidates={candidates}
      payment={payment}
      highlighted={highlighted}
      cardTargets={cardTargets}
      stackSource={stackSource}
      combatSelection={combatSelection}
      boardMotion={boardMotion}
      traveling={traveling}
      zoneFlights={zoneFlights}
      resolved={resolved}
      textures={textures}
      backsBySeat={backs.bySeat}
      shadowTexture={materials.shadow}
      slabs={slabs}
      commandFaces={commandFaces}
      hitPlane={hitPlane}
      hitMaterial={hitMaterial}
      tapNodes={tapNodes}
      drops={drops}
      rigCards={rig.cards}
      arrivalSlabs={arrivalSlabs}
      kit={kit}
      clock={clock}
      floorTime={floor.time}
      pressed={pressed}
      hoveredMember={hoveredMember}
      printSettled={printSettled}
      noteEarlyDraw={noteEarlyDraw}
      notePaint={notePaint}
      stop={stop}
      inspect={inspect}
      activate={activate}
    />
  </>;
}

export default function BoardCanvas(props: BoardCanvasProps) {
  const wake = useRef<LifeRef["current"]>(undefined);
  const [software, setSoftware] = useState(false);
  const dpr = boardPixelRatio(props.size.width, props.size.height, software);
  // Use the same whole CSS pixels as the field layout, even with a fractional rail.
  return <Canvas orthographic={!props.perspective} shadows={software ? false : { type: isFirefox() ? BasicShadowMap : PCFShadowMap }} frameloop="demand" dpr={dpr}
    onCreated={({ gl }) => {
      const context = gl.getContext();
      // Firefox exposes its renderer through the standard parameter.
      const info = isFirefox() ? null : context.getExtension("WEBGL_debug_renderer_info");
      const renderer = context.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? context.RENDERER);
      if (/swiftshader|llvmpipe|softpipe|software rasterizer/i.test(renderer)) {
        gl.domElement.dataset.softwareRasterizer = "true";
        // Do not render a full-resolution shadow pass before the React
        // update can resize the canvas on the next commit.
        gl.shadowMap.enabled = false;
        gl.setPixelRatio(boardPixelRatio(props.size.width, props.size.height, true));
        setSoftware(true);
      }
    }}
    resize={{ offsetSize: true }}
    camera={{ near: 1, far: 4000, position: [0, 1000, 0] }}
    gl={{ antialias: true, powerPreference: "low-power" }} onPointerMissed={event => wake.current?.(event)}
    fallback={<span>3D board unavailable</span>}>
    <Field {...props} wake={wake} />
    <InitialPrograms />
  </Canvas>;
}
