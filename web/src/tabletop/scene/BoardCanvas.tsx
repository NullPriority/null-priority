import type { Volley } from "../../useLoopPlayback";
import { LoopVolley } from "./LoopVolley";
import { WaterContact } from "./WaterContact";
import { SummoningVortex } from "./SummoningVortex";
import { SlabStats } from "./SlabStats";
import { PermanentBody, Pucks, usePermanentClock, usePuckKit } from "./PermanentBody";
import { InitialPrograms } from "./InitialPrograms";
import {Daylight, Terrain} from "./atlas/Terrain";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { BufferGeometry, CanvasTexture, Color, Float32BufferAttribute, type Group, MeshBasicMaterial, MeshStandardMaterial, OrthographicCamera, BasicShadowMap, PCFShadowMap, PerspectiveCamera, PlaneGeometry, RepeatWrapping, SRGBColorSpace } from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import type { Sleeves } from "../sleeveArt";
import { useBoardTextures } from "./useBoardTextures";
import { mainBoardTextureBudget, rgbaTextureBytes, samplePrintedFace } from "./cardTextures";
import { isFirefox } from "../renderingOptions";
import type { TableObjectSelection } from "../../PublicActionDraft";
import type { AvatarPose } from "./SeatAvatar";
import type { Loadout } from "../motion/effectLibrary";
import { useResolution } from "../motion/useResolution";
import { ResolutionEffects } from "./ResolutionEffects";
import {observeTop} from "./slabProjection";
import {useSlabDrop} from "./useSlabDrop";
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
import { fieldOfView, guideHeight, perspectiveDistance, pitch, placementFace, placementHasAction, placementLayers, placementThickness, rectCenter, sceneArtworkKey, screenToWorld, tableSurface, type BoardLayout, type CardPlacement, type SceneCard, type Size } from "./boardLayout";

const defaultEffects: Loadout = {};

type BoardCanvasProps = {
  volley?: Volley;
  candidates?: readonly string[];
  payment?: { eligible: readonly string[]; selected: readonly string[] };
  sleeves: Sleeves;
  matches?:ReadonlyMap<string,import("../../MatchArtwork").BoardPrint>;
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
  unavailable: () => void;
  onArtworkFallbacks: (keys: ReadonlySet<string>) => void;
  perspective?: boolean;
  contactDriver?: RefObject<CombatContactDriver | null>;
};

function createSurface(kind: "cloth" | "shadow") {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 128;
  const brush = canvas.getContext("2d")!;
  if (kind === "cloth") {
    brush.fillStyle = "#2d5056";
    brush.fillRect(0, 0, 128, 128);
    for (let y = 0; y < 128; y += 2) {
      brush.fillStyle = y % 4 ? "#7e9da810" : "#08111815";
      brush.fillRect(0, y, 128, 1);
    }
    for (let x = 0; x < 128; x += 3) {
      brush.fillStyle = x % 2 ? "#bcd9e006" : "#0a131509";
      brush.fillRect(x, 0, 1, 128);
    }
  } else {
    const shadow = brush.createRadialGradient(64, 64, 24, 64, 64, 64);
    shadow.addColorStop(0, "#030911b7");
    shadow.addColorStop(0.67, "#03091197");
    shadow.addColorStop(1, "#03091100");
    brush.fillStyle = shadow;
    brush.fillRect(0, 0, 128, 128);
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  if (kind === "cloth") {
    texture.wrapS = RepeatWrapping;
    texture.wrapT = RepeatWrapping;
  }
  return texture;
}

const noPicking = () => undefined;
const skipMeasurement = () => undefined;

function createCardSlab(palette: readonly string[]) {
  const slab = new RoundedBoxGeometry(1, 1, 1, 1, .045);
  const vertices = slab.attributes.position.count;
  const rgb = new Float32Array(vertices * 3);
  const metalness = new Float32Array(vertices);
  const color = new Color();
  // The rounded box has one non-indexed vertex range per face. Bake
  // the former material groups into attributes for a single draw.
  for (const { start, count, materialIndex = 0 } of slab.groups) {
    color.set(palette[materialIndex]);
    for (let vertex = start; vertex < start + count; vertex++) {
      color.toArray(rgb, vertex * 3);
      metalness[vertex] = materialIndex === 2 ? .05 : .24;
    }
  }
  slab.setAttribute("color", new Float32BufferAttribute(rgb, 3));
  slab.setAttribute("slabMetalness", new Float32BufferAttribute(metalness, 1));
  slab.clearGroups();
  return slab;
}

function createCardSlabMaterial() {
  const material = new MeshStandardMaterial({ roughness: .7, vertexColors: true });
  material.onBeforeCompile = shader => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute float slabMetalness;\nvarying float vSlabMetalness;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvSlabMetalness = slabMetalness;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nvarying float vSlabMetalness;")
      .replace("#include <metalnessmap_fragment>", "float metalnessFactor = vSlabMetalness;");
  };
  return material;
}

function commandHalf(side: 0 | 1) {
  const geometry = new PlaneGeometry(1, 1);
  const uv = geometry.getAttribute("uv");
  for (let index = 0; index < uv.count; index++) uv.setX(index, (uv.getX(index) + side) / 2);
  return geometry;
}

function Field({ size, candidates, payment, volley, sleeves, world, effects, matches, exploring, wake, layout, highlighted, cardTargets, stackSource, sourceSeat, combatSelection, inspect, activate, seatObservation, boardMotion, traveling, zoneFlights, arrivals, arrivalStyle, ready, unavailable, onArtworkFallbacks, perspective, contactDriver }: BoardCanvasProps & { wake: LifeRef }) {
  const camera = useThree(state => state.camera) as OrthographicCamera | PerspectiveCamera;
  const gl = useThree(state => state.gl);
  const invalidate = useThree(state => state.invalidate);
  useLayoutEffect(()=>{
    const redraw=()=>invalidate();
    gl.domElement.addEventListener("meridian-request-projection",redraw);
    return ()=>gl.domElement.removeEventListener("meridian-request-projection",redraw);
  },[gl,invalidate]);
  const physical = tableSurface(size, perspective);
  const depth = physical.height / Math.cos(pitch);
  const surfaceCenter = screenToWorld(rectCenter(physical), size, 0);
  const gaze=useRef<Visit|undefined>(undefined);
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
  const resolved = useResolution(boardMotion,layout,size,effects ?? defaultEffects,!world || Boolean(floor.image),matches,Boolean(contactDriver));
  const textures = useBoardTextures(layout.cards, resolved.extras, Math.max(1, Math.min(8, gl.capabilities.getMaxAnisotropy())),
    mainBoardTextureBudget - sceneTextureBytes, gl.capabilities.maxTextureSize, unavailable, onArtworkFallbacks, candidates ?? payment?.eligible ?? combatSelection?.refs);
  const rig = useMemo(() => ({ avatars: new Map<string, AvatarPose>(), cards: new Map<string, Group>() }), []);
  const kit = usePuckKit(layout.cards);
  const clock = usePermanentClock(Boolean(boardMotion) && layout.cards.some(row =>
    !row.zone && !row.relation && (row.card?.summoningSick || row.card?.abilities?.some(a=>["flying","shroud","hexproof"].includes(a.keyword)))));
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
  const drops=useSlabDrop(layout,size,Boolean(perspective),rig.cards,bound);
  const arrivalSlabs = useMemo(() => new Map<string, Group>(), []);
  const painted = useRef(new Map<string, string>());
  function noteEarlyDraw() {
    gl.domElement.dataset.unreadyPrintDraws = String(Number(gl.domElement.dataset.unreadyPrintDraws ?? 0) + 1);
  }
  function notePaint(card: SceneCard) {
    if (painted.current.get(card.id) === card.artKey) return;
    painted.current.set(card.id, card.artKey!);
    gl.domElement.dataset.paintedPrints = [...painted.current.keys()].join(" ");
  }
  useLayoutEffect(() => {
    if (!import.meta.env.DEV && import.meta.env.VITE_TABLETOP_METRICS !== "1") return;
    const current = new Map(layout.cards.flatMap(row => [row.card, row.partner])
      .flatMap(card => card?.artKey?.startsWith("approved:") ? [[card.id, card.artKey] as const] : []));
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
    const lease = textures.get(key);
    return Boolean(lease?.texture || lease?.failed);
  }
  function revealScene() {
    floor.painted();
    if (notifiedReady.current || layout.cards.some(({ card, partner }) => !printSettled(card) || !printSettled(partner))) return;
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
      if(guide.river)continue;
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
    {world && world!=="voyage" && floor.image && <WorldLife phase={floor.splash} world={world} unit={Math.min(3, size.height/830)} />}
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
    {(world==="library"||world==="transit")&&floor.image&&size.width>=750&&
      <ResidentWatcher key={"resident:"+world} world={world} size={size} layout={layout} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)}/>}
    {world==="grove" && floor.image && size.width>=750 && <GroveWatcher size={size} layout={layout} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)} />}
    {world==="jade" && floor.image && <JadeRiver perspective={Boolean(perspective)} size={size} layout={layout} enabled={!!boardMotion} signal={floor.splash} />}
    {world && floor.image && <LivingStage key={"living:"+world} world={world} layout={layout} size={size}
      enabled={Boolean(boardMotion)} motion={boardMotion} perspective={Boolean(perspective)} />}
    {world && floor.image && <RelicStage key={"relic:"+world} world={world} layout={layout} size={size} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)}/>}
    {world==="maple" && floor.image && <FoxWalker size={size} layout={layout} enabled={Boolean(boardMotion)} perspective={Boolean(perspective)}/>}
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
    <ResolutionEffects acts={resolved.acts} textures={textures} cards={rig.cards}/>
    <FaceClearance />
    <ArrivalEffects active={arrivals} size={size} style={arrivalStyle} slabs={arrivalSlabs} />
    {layout.cards.map(row => {
      const width = row.width;
      const length = row.height / Math.cos(pitch);
      const firstKey = sceneArtworkKey(row.card), secondKey = sceneArtworkKey(row.partner);
      // Do not draw a second copy on the pile while the visible source
      // or its departing target is still travelling across the table.
      const inFlight = Boolean(row.zone && row.card && resolved.acts.some(act=>
        act.hero?.to?.ref===row.card?.id || act.marks.some(mark=>mark.picture?.to?.ref===row.card?.id)));
      const face = firstKey && !inFlight ? textures.get(firstKey)?.texture : undefined;
      const second = secondKey ? textures.get(secondKey)?.texture : undefined;
      const awaitingPrint = !printSettled(row.card) || !printSettled(row.partner);
      const measure = import.meta.env.DEV || import.meta.env.VITE_TABLETOP_METRICS === "1";
      // R3F ignores undefined prop updates. Explicitly retire the pending
      // callback when an ordinary print becomes ready on the same mesh.
      const noReceipt = measure ? skipMeasurement : undefined;
      const paintedFirst = measure && awaitingPrint ? noteEarlyDraw
        : measure && face && row.card?.artKey?.startsWith("approved:") ? () => notePaint(row.card!) : noReceipt;
      const paintedSecond = measure && second && row.partner?.artKey?.startsWith("approved:") ? () => notePaint(row.partner!) : noReceipt;
      const sleeve = backs.bySeat.get(row.seat) ?? null;
      const split = Boolean(row.partner);
      const partnerWidth = (width - 3) / 2;
      const back = row.card?.faceDown || Boolean(row.zone && row.count && !row.card);
      const empty = row.zone && (!row.count || inFlight && row.count === 1);
      const show = row.key === highlighted;
      const source = row.key === stackSource;
      const ref = row.card?.id;
      const staged = ref && combatSelection?.selected.includes(ref);
      const combat = ref && combatSelection?.refs.includes(ref);
      const layers = placementLayers(row);
      const slabGeometry = empty ? slabs.empty : show ? slabs.highlighted : slabs.normal;
      const thickness = placementThickness(row);
      const elevation = placementFace(row);
      const sideways = (row.card?.tapped || row.card?.landscape) && !row.zone && !row.relation;
      const center = screenToWorld(rectCenter(row), size, elevation);
      const candidate = !row.zone && ref && candidates?.includes(ref);
      const hitPadding = candidate || combat || (ref && payment?.eligible.includes(ref)) ? 4 : 0;
      const payer = !row.zone && ref && payment?.selected.includes(ref);
      const eligible = !row.zone && ref && payment?.eligible.includes(ref);
      const targeted = Boolean(!row.zone && ref && cardTargets?.includes(ref));
      const airborne = !row.zone && !row.relation && row.card?.abilities?.some(a=>a.keyword==="flying");
      const water = !airborne && (world==="lido" || world==="tide") && !row.zone && !row.relation;
      const lift = (row.transferLift ?? 0) + (show && !row.zone && !row.relation ? 5 : 0);
      function inspectFace(event: ThreeEvent<PointerEvent>) {
        stop(event);
        const member = event.point.x > center[0] && row.partner ? row.partner : row.card;
        if (row.partner && hoveredMember.current?.well === row.key && hoveredMember.current.ref === member?.id) return;
        hoveredMember.current = row.partner && member ? { well: row.key, ref: member.id } : null;
        inspect(row, true, member);
      }
      const faceRotation: [number, number, number] = [-Math.PI / 2, 0, sideways ? (row.card?.landscape ? -Math.PI / 2 : Math.PI / 2) : 0];
      const faceSize: [number, number] = sideways ? [length - 3, width - 3] : [width - 3, length - 3];
      return <group key={row.key} position={[center[0], 0, center[2]]}>
        {/* The motion rig controls visibility inside this guard. Cancelling
            an old drop must never unmask a replacement before its texture. */}
        <group visible={(!ref || !zoneFlights?.has(ref)) && !awaitingPrint && !(row.card?.artKey === "withheld-print" && !split)}>
        <group visible={!(row.zone && !row.count) && (!ref || row.zone !== undefined || !traveling?.has(ref) || Boolean(face&&drops.current.has(ref)))} ref={ref && !row.zone && !row.relation ? node => {
          if (node) tapNodes.set(row.key, node); else tapNodes.delete(row.key);
        } : undefined}>
          {water && ref && !traveling?.has(ref) && !show &&
            <WaterContact width={width} length={length} layers={layers} time={floor.time}/>}
          {(!world || airborne) && !empty && <mesh position={[2, -.2, airborne ? 4 + .055 * width : 3]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
            <planeGeometry args={[width + 16, length + 17]} />
            <meshBasicMaterial map={materials.shadow} transparent depthWrite={false} opacity={lift ? .52 : .66} />
          </mesh>}
          <group ref={ref && !row.zone && !row.relation ? node => {
            if (node) rig.cards.set(ref, node); else rig.cards.delete(ref);
          } : undefined}>
            <group ref={ref && !row.zone && !row.relation ? node => {
              if (node) arrivalSlabs.set(row.key, node); else arrivalSlabs.delete(row.key);
            } : undefined}>
              <PermanentBody row={row} width={width} depth={length} elevation={elevation+lift} clock={clock}
                enabled={!ref || !traveling?.has(ref)} target={targeted}>
              {/* Match the whole slab and its targeting rim. Keep picking in the
                  same transform as the face, including flight and tap motion. */}
              <mesh geometry={hitPlane} material={hitMaterial} scale={[width + hitPadding, length + hitPadding, 1]}
                position={[0, elevation + lift, 0]} rotation={[-Math.PI / 2, 0, 0]}
                onPointerOver={inspectFace}
                onPointerMove={row.partner ? inspectFace : undefined}
                onPointerOut={() => { if (hoveredMember.current?.well === row.key) hoveredMember.current = null; inspect(row, false); }}
                onPointerDown={event => { stop(event); if (event.button === 0) pressed.current = row.key; }}
                onClick={event => {
                  event.stopPropagation();
                  if (event.delta < 7 && pressed.current === row.key) activate(row, event.nativeEvent.detail);
                  pressed.current = null;
                }} />
              {(!ref || !traveling?.has(ref)) && (candidate || payer || eligible || combat || source || placementHasAction(row)) && <mesh position={[0, elevation + lift - .32, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
                <planeGeometry args={[width + (source || payer ? 8 : eligible || candidate ? 5 : 3), length + (source || payer ? 8 : eligible || candidate ? 5 : 3)]} />
                <meshBasicMaterial color={payer ? "#ff9266" : eligible ? "#ffd76a" : candidate ? "#6cddfa" : staged ? "#b0f3e8" : combat ? "#78b9b6" : source ? "#ffe5a4" : "#edc88b"} />
              </mesh>}
              {Array.from({ length: layers }, (_, index) => <mesh key={index} geometry={slabGeometry} material={slabs.material}
                onAfterRender={index === layers-1 ? observeTop(row.key) : skipMeasurement}
                position={[(index - layers + 1) * 2, thickness / 2 + index + lift, (layers - index - 1) * 1.8]}
                scale={[width, empty ? 1.3 : thickness, length]} raycast={noPicking} castShadow receiveShadow />)}
              <group position={[0, elevation + lift, 0]}>
                <mesh rotation={faceRotation} raycast={noPicking} onAfterRender={split ? noReceipt : paintedFirst}>
                  <planeGeometry args={faceSize} />
                  <meshBasicMaterial key={face?.uuid ?? (back ? "card-back" : "plain")} map={!split ? face ?? (back ? sleeve : null) : null}
                    toneMapped={false} onBeforeCompile={samplePrintedFace}
                    color={split ? "#122630" : face || back ? "#ffffff" : empty ? "#193238" : "#43585d"} />
                </mesh>
                {row.card && !row.card.faceDown && !row.zone && !row.relation && !traveling?.has(row.card.id) &&
                  <SummoningVortex key={row.card.id} clock={clock} size={faceSize} rotation={faceRotation}
                    active={!!row.card.summoningSick} animate={Boolean(boardMotion)} id={row.card.id} />}
                {row.card?.stats && !row.zone && !row.card.faceDown &&
                  <SlabStats card={row.card} width={width} depth={length} />}
                <Pucks row={row} width={width} depth={length} kit={kit} />
                {split && <group>
                  <mesh geometry={commandFaces[0]} onAfterRender={paintedFirst} scale={[partnerWidth - 0.5, length - 3, 1]}
                    position={[-partnerWidth / 2, .08, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
                    <meshBasicMaterial key={face?.uuid ?? (row.card?.faceDown ? "back" : "plain")}
                      map={face ?? (row.card?.faceDown ? sleeve : null)}
                      color={face || row.card?.faceDown ? "#ffffff" : "#43585d"} toneMapped={false} onBeforeCompile={samplePrintedFace} />
                  </mesh>
                  <mesh geometry={commandFaces[1]} onAfterRender={paintedSecond} scale={[partnerWidth - 0.5, length - 3, 1]}
                    position={[partnerWidth / 2, .08, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
                    <meshBasicMaterial key={second?.uuid ?? (row.partner?.faceDown ? "back" : "plain")}
                      map={second ?? (row.partner?.faceDown ? sleeve : null)}
                      color={second || row.partner?.faceDown ? "#ffffff" : "#43585d"} toneMapped={false} onBeforeCompile={samplePrintedFace} />
                  </mesh>
                </group>}
              </group>
              </PermanentBody>
            </group>
          </group>
        </group>
        </group>
      </group>;
    })}
  </>;
}

export default function BoardCanvas(props: BoardCanvasProps) {
  const wake = useRef<LifeRef["current"]>(undefined);
  const pixels = Math.max(1, props.size.width * props.size.height);
  // CPU WebGL can spend seconds rasterising a full extra shadow pass per
  // frame. Restrict extra sampling to small surfaces on software WebGL.
  // Software WebGL can also exceed the budget at 1x. Keep DOM controls at native resolution.
  const [software, setSoftware] = useState(false);
  const pixelBudget = software ? 640_000 : 4_000_000;
  const dpr = Math.max(software ? .625 : 1, Math.min(1.5, Math.sqrt(pixelBudget / pixels)));
  // Use the same whole CSS pixels as the field layout, even with a fractional rail.
  return <Canvas orthographic={!props.perspective} shadows={software ? false : { type: isFirefox() ? BasicShadowMap : PCFShadowMap }} frameloop="demand" dpr={dpr}
    onCreated={({gl}) => {
      const context = gl.getContext();
      // Firefox exposes its renderer through the standard parameter.
      const info = isFirefox() ? null : context.getExtension("WEBGL_debug_renderer_info");
      const renderer = context.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? context.RENDERER);
      if (/swiftshader|llvmpipe|softpipe|software rasterizer/i.test(renderer)) {
        gl.domElement.dataset.softwareRasterizer="true";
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
