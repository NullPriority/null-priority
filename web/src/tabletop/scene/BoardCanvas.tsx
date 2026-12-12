import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { CanvasTexture, Color, Float32BufferAttribute, type Group, MeshBasicMaterial, MeshStandardMaterial, OrthographicCamera, PCFShadowMap, PerspectiveCamera, PlaneGeometry, RepeatWrapping, SRGBColorSpace, Texture } from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { meridianCardBack } from "../cardBack";
import { mainBoardTextureBudget, rgbaTextureBytes, samplePrintedFace } from "./cardTextures";
import type { TableObjectSelection } from "../../PublicActionDraft";
import { SeatAvatar, type AvatarPose } from "./SeatAvatar";
import type { SeatAvatarObservation } from "../motion/seatAvatarMotion";
import type { BoardMotion } from "../motion/planCues";
import { useTapMotion } from "./useTapMotion";
import { ArrivalEffects } from "./ArrivalEffects";
import type { ArrivalStyle } from "../arrivalAppearance";
import type { ActiveArrival } from "../motion/usePermanentArrivals";
import { useCombatContacts, type CombatContactDriver } from "./CombatContacts";
import { fieldOfView, guideHeight, perspectiveDistance, pitch, placementFace, placementHasAction, placementLayers, placementThickness, rectCenter, sceneArtworkKey, screenToWorld, tableSurface, type BoardLayout, type CardPlacement, type SceneCard, type Size } from "./boardLayout";

type BoardCanvasProps = {
  size: Size;
  layout: BoardLayout;
  highlighted?: string;
  stackSource?: string;
  sourceSeat?: string;
  combatSelection?: TableObjectSelection;
  inspect: (placement: CardPlacement, entered: boolean, member?: SceneCard) => void;
  activate: (placement: CardPlacement) => void;
  seatObservation?: SeatAvatarObservation;
  boardMotion?: BoardMotion;
  traveling?: ReadonlySet<string>;
  arrivals: readonly ActiveArrival[];
  arrivalStyle: ArrivalStyle;
  ready?: () => void;
  unavailable: () => void;
  onArtworkFailures: (keys: ReadonlySet<string>) => void;
  perspective?: boolean;
  contactDriver?: RefObject<CombatContactDriver | null>;
};

type Lease = { image: HTMLImageElement; texture?: Texture; bytes?: number; failed?: boolean };
function useTextures(
  cards: readonly CardPlacement[], anisotropy: number, budget: number, maxDimension: number,
  unavailable: () => void, onArtworkFailures: (keys: ReadonlySet<string>) => void,
) {
  const keep = useRef(new Map<string, Lease>());
  const [, paint] = useState(0);
  const sources = new Map<string, { art: string; fallbackArt?: string }>();
  for (const row of cards) for (const card of [row.card, row.partner]) {
    const key = sceneArtworkKey(card);
    if (key && card?.art) sources.set(key, { art: card.art, fallbackArt: card.fallbackArt });
  }
  const signature = JSON.stringify([...sources.keys()].sort());

  useLayoutEffect(() => {
    const leases = keep.current;
    const requested = new Set(JSON.parse(signature) as string[]);
    function reportArtworkFailures() {
      const failures = new Set<string>();
      for (const [key, lease] of leases) if (lease.failed) failures.add(key);
      onArtworkFailures(failures);
    }
    let removedFailure = false;
    for (const [key, lease] of leases) {
      if (!requested.has(key)) {
        lease.image.onload = null;
        lease.image.onerror = null;
        lease.image.removeAttribute("src");
        lease.texture?.dispose();
        leases.delete(key);
        removedFailure ||= Boolean(lease.failed);
      }
    }
    if (removedFailure) reportArtworkFailures();
    let bytes = [...leases.values()].reduce((total, lease) => total + (lease.bytes ?? 0), 0);
    let stopped = false;
    let loading = 0;
    const queue = [...requested].filter(key => !leases.has(key));
    function fill() {
      while (!stopped && loading < 4 && queue.length) {
        const key = queue.shift()!;
        const { art, fallbackArt } = sources.get(key)!;
        let source = art;
        const image = new Image();
        const lease: Lease = { image };
        leases.set(key, lease);
        loading++;
        image.decoding = "async";
        image.onload = () => {
          if (stopped || leases.get(key) !== lease) return;
          const { naturalWidth, naturalHeight } = image;
          const size = rgbaTextureBytes(naturalWidth, naturalHeight);
          if (bytes + size > budget || Math.max(naturalWidth, naturalHeight) > maxDimension) {
            stopped = true;
            unavailable();
            return;
          }
          const texture = new Texture(image);
          texture.colorSpace = SRGBColorSpace;
          texture.anisotropy = anisotropy;
          texture.needsUpdate = true;
          lease.texture = texture;
          lease.bytes = size;
          bytes += size;
          paint(value => value + 1);
          loading--;
          fill();
        };
        image.onerror = () => {
          if (stopped || leases.get(key) !== lease) return;
          if (fallbackArt && source !== fallbackArt) {
            source = fallbackArt;
            image.src = source;
            return;
          }
          lease.failed = true;
          image.onload = null;
          image.onerror = null;
          reportArtworkFailures();
          paint(value => value + 1);
          loading--;
          fill();
        };
        image.src = source;
      }
    }
    fill();
    return () => {
      stopped = true;
      for (const [url, lease] of leases) {
        if (lease.texture || lease.failed) continue;
        lease.image.onload = null;
        lease.image.onerror = null;
        lease.image.removeAttribute("src");
        leases.delete(url);
      }
    };
  }, [signature, anisotropy, budget, maxDimension, unavailable, onArtworkFailures]);

  useLayoutEffect(() => () => {
    for (const lease of keep.current.values()) lease.texture?.dispose();
    keep.current.clear();
  }, []);
  return keep.current;
}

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

function Field({ size, layout, highlighted, stackSource, sourceSeat, combatSelection, inspect, activate, seatObservation, boardMotion, traveling, arrivals, arrivalStyle, ready, unavailable, onArtworkFailures, perspective, contactDriver }: BoardCanvasProps) {
  const camera = useThree(state => state.camera) as OrthographicCamera | PerspectiveCamera;
  const gl = useThree(state => state.gl);
  const invalidate = useThree(state => state.invalidate);
  const materials = useMemo(() => {
    const back = new CanvasTexture(meridianCardBack());
    back.colorSpace = SRGBColorSpace;
    return { cloth: createSurface("cloth"), shadow: createSurface("shadow"), back };
  }, []);
  const sceneTextureBytes = Object.values(materials).reduce((total, texture) => {
    const canvas = texture.image as HTMLCanvasElement;
    return total + rgbaTextureBytes(canvas.width, canvas.height);
  }, 0);
  const textures = useTextures(layout.cards, Math.max(1, Math.min(8, gl.capabilities.getMaxAnisotropy())),
    mainBoardTextureBudget - sceneTextureBytes, gl.capabilities.maxTextureSize, unavailable, onArtworkFailures);
  const rig = useMemo(() => ({ avatars: new Map<string, AvatarPose>(), cards: new Map<string, Group>() }), []);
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
  const arrivalSlabs = useMemo(() => new Map<string, Group>(), []);
  useLayoutEffect(() => {
    if (!import.meta.env.DEV) return;
    const required = new Set(layout.cards.flatMap(row => [sceneArtworkKey(row.card), sceneArtworkKey(row.partner)].filter(Boolean)));
    const ready = [...textures.values()].filter(lease => lease.texture).length;
    gl.domElement.dataset.textureTarget = String(required.size);
    gl.domElement.dataset.textureReady = String(ready);
    gl.domElement.dataset.approvedTextures = String([...textures.entries()]
      .filter(([key, lease]) => key.startsWith("approved:") && lease.texture).length);
    gl.domElement.dataset.textureWidth = String(Math.max(0, ...[...textures.values()].map(lease => lease.image.naturalWidth)));
    gl.domElement.dataset.textureBytes = String(sceneTextureBytes + [...textures.values()]
      .reduce((total, lease) => total + (lease.bytes ?? 0), 0));
  });
  const physical = tableSurface(size, perspective);
  const depth = physical.height / Math.cos(pitch);
  const surfaceCenter = screenToWorld(rectCenter(physical), size, 0);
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
    const key = sceneArtworkKey(card);
    if (!key) return true;
    const lease = textures.get(key);
    return Boolean(lease?.texture || lease?.failed);
  }
  function revealScene() {
    if (notifiedReady.current || layout.cards.some(({ card, partner }) => !printSettled(card) || !printSettled(partner))) return;
    notifiedReady.current = true;
    ready?.();
  }

  useEffect(() => () => {
    for (const resource of Object.values(slabs)) resource.dispose();
    for (const face of commandFaces) face.dispose();
    hitPlane.dispose();
    hitMaterial.dispose();
    materials.back.dispose();
    materials.shadow.dispose();
    materials.cloth.dispose();
  }, [slabs, commandFaces, hitPlane, hitMaterial, materials]);

  function stop(event: ThreeEvent<PointerEvent>) { event.stopPropagation(); }
  const ring = Math.min(size.width, size.height) * .34;
  const guides = useMemo(() => {
    const positions: number[] = [];
    const colors: number[] = [];
    for (const guide of layout.guides) {
      const color = new Color(guide.tone === "brass" ? "#edc88b" : "#a2b9bd");
      for (const point of [guide.from, guide.to]) {
        positions.push(...screenToWorld(point, size, guideHeight));
        colors.push(color.r, color.g, color.b);
      }
    }
    return { positions: new Float32Array(positions), colors: new Float32Array(colors) };
  }, [layout.guides, size]);

  return <>
    <color attach="background" args={["#10232e"]} />
    <ambientLight intensity={.82} color="#d9eeef" />
    <directionalLight position={[-physical.width * .34, 570, -280]} intensity={1.82} color="#f8d8ad" castShadow
      shadow-mapSize={[1024, 1024]} shadow-camera-left={-physical.width * .68} shadow-camera-right={physical.width * .68}
      shadow-camera-top={depth * .69} shadow-camera-bottom={-depth * .69} shadow-camera-far={2000}
      shadow-bias={-.00015} />
    <directionalLight position={[400, 360, 450]} intensity={.37} color="#b7dfef" />
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[surfaceCenter[0], -.48, surfaceCenter[2]]}
      raycast={noPicking} receiveShadow onAfterRender={revealScene}>
      <planeGeometry args={[physical.width, depth]} />
      <meshStandardMaterial map={materials.cloth} color="#e1e4dc" roughness={.95} />
    </mesh>
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -.4, 0]} raycast={noPicking}>
      <ringGeometry args={[ring, ring + .7, 96]} />
      <meshBasicMaterial color="#a08256" transparent opacity={.46} />
    </mesh>
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -.38, 0]} raycast={noPicking}>
      <ringGeometry args={[ring * .96, ring * .96 + .4, 96]} />
      <meshBasicMaterial color="#a08256" transparent opacity={.2} />
    </mesh>
    <lineSegments raycast={noPicking}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[guides.positions, 3]} />
        <bufferAttribute attach="attributes-color" args={[guides.colors, 3]} />
      </bufferGeometry>
      <lineBasicMaterial vertexColors transparent opacity={.36} depthWrite={false} />
    </lineSegments>
    {layout.seats.map(seat => <SeatAvatar key={seat.seat.id} anchor={seat} size={size}
      motion={Boolean(seatObservation) && !seat.seat.retiring} observation={seatObservation}
      illuminated={!seat.seat.retiring && sourceSeat === seat.seat.id} register={pose => {
        if (pose && !seat.seat.retiring) rig.avatars.set(seat.seat.id, pose); else rig.avatars.delete(seat.seat.id);
      }} />)}
    {contacts}
    <ArrivalEffects active={arrivals} size={size} style={arrivalStyle} slabs={arrivalSlabs} />
    {layout.cards.map(row => {
      const width = row.width;
      const length = row.height / Math.cos(pitch);
      const firstKey = sceneArtworkKey(row.card), secondKey = sceneArtworkKey(row.partner);
      const face = firstKey && !(row.card && traveling?.has(row.card.id)) ? textures.get(firstKey)?.texture : undefined;
      const second = secondKey ? textures.get(secondKey)?.texture : undefined;
      const split = Boolean(row.partner);
      const partnerWidth = (width - 3) / 2;
      const back = row.card?.faceDown || Boolean(row.zone && row.count && !row.card);
      const empty = row.zone && !row.count;
      const show = row.key === highlighted;
      const source = row.key === stackSource;
      const ref = row.card?.id;
      const staged = ref && combatSelection?.selected.includes(ref);
      const combat = ref && combatSelection?.refs.includes(ref);
      const layers = placementLayers(row);
      const slabGeometry = empty ? slabs.empty : show ? slabs.highlighted : slabs.normal;
      const thickness = placementThickness(row);
      const elevation = placementFace(row);
      const sideways = row.card?.tapped && !row.zone && !row.relation;
      const center = screenToWorld(rectCenter(row), size, elevation);
      const lift = show && !row.zone && !row.relation ? 5 : 0;
      function inspectFace(event: ThreeEvent<PointerEvent>) {
        stop(event);
        const member = event.point.x > center[0] && row.partner ? row.partner : row.card;
        if (row.partner && hoveredMember.current?.well === row.key && hoveredMember.current.ref === member?.id) return;
        hoveredMember.current = row.partner && member ? { well: row.key, ref: member.id } : null;
        inspect(row, true, member);
      }
      const faceRotation: [number, number, number] = [-Math.PI / 2, 0, sideways ? Math.PI / 2 : 0];
      const faceSize: [number, number] = sideways ? [length - 3, width - 3] : [width - 3, length - 3];
      return <group key={row.key} position={[center[0], 0, center[2]]}>
        <mesh geometry={hitPlane} material={hitMaterial} scale={[...faceSize, 1]}
          position={[0, elevation + lift, 0]} rotation={faceRotation}
          onPointerOver={inspectFace}
          onPointerMove={row.partner ? inspectFace : undefined}
          onPointerOut={() => { if (hoveredMember.current?.well === row.key) hoveredMember.current = null; inspect(row, false); }}
          onPointerDown={event => { stop(event); if (event.button === 0) pressed.current = row.key; }}
          onClick={event => {
            event.stopPropagation();
            if (event.delta < 7 && pressed.current === row.key) activate(row);
            pressed.current = null;
          }} />
        <group ref={ref && !row.zone && !row.relation ? node => {
          if (node) tapNodes.set(row.key, node); else tapNodes.delete(row.key);
        } : undefined}>
          {(combat || source || placementHasAction(row)) && <mesh position={[0, elevation + lift - .32, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
            <planeGeometry args={[width + (source ? 8 : 3), length + (source ? 8 : 3)]} />
            <meshBasicMaterial color={staged ? "#b0f3e8" : combat ? "#78b9b6" : source ? "#ffe5a4" : "#edc88b"} />
          </mesh>}
          {!empty && <mesh position={[2, -.2, 3]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
            <planeGeometry args={[width + 16, length + 17]} />
            <meshBasicMaterial map={materials.shadow} transparent depthWrite={false} opacity={lift ? .52 : .66} />
          </mesh>}
          <group ref={ref && !row.zone && !row.relation ? node => {
            if (node) rig.cards.set(ref, node); else rig.cards.delete(ref);
          } : undefined}>
            <group ref={ref && !row.zone && !row.relation ? node => {
              if (node) arrivalSlabs.set(row.key, node); else arrivalSlabs.delete(row.key);
            } : undefined}>
              {Array.from({ length: layers }, (_, index) => <mesh key={index} geometry={slabGeometry} material={slabs.material}
                position={[(index - layers + 1) * 2, thickness / 2 + index + lift, (layers - index - 1) * 1.8]}
                scale={[width, empty ? 1.3 : thickness, length]} raycast={noPicking} castShadow receiveShadow />)}
              <group position={[0, elevation + lift, 0]}>
                <mesh rotation={faceRotation} raycast={noPicking}>
                  <planeGeometry args={faceSize} />
                  <meshBasicMaterial key={face?.uuid ?? (back ? "card-back" : "plain")} map={!split ? face ?? (back ? materials.back : null) : null}
                    toneMapped={false} onBeforeCompile={samplePrintedFace}
                    color={split ? "#122630" : face || back ? "#ffffff" : empty ? "#193238" : "#43585d"} />
                </mesh>
                {split && <group>
                  <mesh geometry={commandFaces[0]} scale={[partnerWidth - 0.5, length - 3, 1]}
                    position={[-partnerWidth / 2, .08, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
                    <meshBasicMaterial key={face?.uuid ?? (row.card?.faceDown ? "back" : "plain")}
                      map={face ?? (row.card?.faceDown ? materials.back : null)}
                      color={face || row.card?.faceDown ? "#ffffff" : "#43585d"} toneMapped={false} onBeforeCompile={samplePrintedFace} />
                  </mesh>
                  <mesh geometry={commandFaces[1]} scale={[partnerWidth - 0.5, length - 3, 1]}
                    position={[partnerWidth / 2, .08, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
                    <meshBasicMaterial key={second?.uuid ?? (row.partner?.faceDown ? "back" : "plain")}
                      map={second ?? (row.partner?.faceDown ? materials.back : null)}
                      color={second || row.partner?.faceDown ? "#ffffff" : "#43585d"} toneMapped={false} onBeforeCompile={samplePrintedFace} />
                  </mesh>
                </group>}
              </group>
            </group>
          </group>
        </group>
      </group>;
    })}
  </>;
}

export default function BoardCanvas(props: BoardCanvasProps) {
  const pixels = Math.max(1, props.size.width * props.size.height);
  const dpr = Math.max(1, Math.min(1.5, Math.sqrt(4_000_000 / pixels)));
  return <Canvas orthographic={!props.perspective} shadows={{ type: PCFShadowMap }} frameloop="demand" dpr={dpr}
    camera={{ near: 1, far: 4000, position: [0, 1000, 0] }}
    gl={{ antialias: true, powerPreference: "low-power" }} onPointerMissed={() => undefined}
    fallback={<span>3D board unavailable</span>}>
    <Field {...props} />
  </Canvas>;
}
