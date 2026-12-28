import type { RefObject } from "react";
import type { ThreeEvent } from "@react-three/fiber";
import { Matrix4, type Mesh } from "three";
import type { WebGLRenderer, CanvasTexture, Group, MeshBasicMaterial, MeshStandardMaterial, PlaneGeometry } from "three";
import type { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import type { TableObjectSelection } from "../../../PublicActionDraft";
import type { EntryPlacement } from "../../motion/reflowStarts";
import type { BoardMotion } from "../../motion/planCues";
import type { useResolution } from "../../motion/useResolution";
import { WaterContact } from "../WaterContact";
import { SummoningVortex } from "../SummoningVortex";
import { useLibraryLift } from "../useLibraryLift";
import { SlabStats } from "../SlabStats";
import { PermanentBody, Pucks, type usePermanentClock, type usePuckKit } from "../PermanentBody";
import { samplePrintedFace } from "../cardTextures";
import { observeTop } from "../slabProjection";
import type { useBoardTextures } from "../useBoardTextures";
import type { useSlabDrop } from "../useSlabDrop";
import type { useTapMotion } from "../useTapMotion";
import type { World } from "../worlds";
import {
  pitch,
  placementFace,
  placementHasAction,
  placementLayers,
  placementThickness,
  rectCenter,
  sceneArtworkKey,
  screenToWorld,
  type BoardLayout,
  type CardPlacement,
  type SceneCard,
  type Size,
} from "../boardLayout";
import { slabPainted } from "../../motion/outcomeMotion/slabHandoff";
import { noPicking, skipMeasurement } from "./geometry";

type BoardCardSlabsProps = {
  layout: BoardLayout;
  size: Size;
  world?: World;
  candidates?: readonly string[];
  payment?: { eligible: readonly string[]; selected: readonly string[] };
  highlighted?: string;
  cardTargets?: readonly string[];
  stackSource?: string;
  combatSelection?: TableObjectSelection;
  boardMotion?: BoardMotion;
  traveling?: ReadonlySet<string>;
  zoneFlights?: ReadonlySet<string>;
  resolved: ReturnType<typeof useResolution>;
  textures: ReturnType<typeof useBoardTextures>;
  backsBySeat: Map<string, CanvasTexture>;
  shadowTexture: CanvasTexture;
  slabs: {
    normal: RoundedBoxGeometry;
    highlighted: RoundedBoxGeometry;
    empty: RoundedBoxGeometry;
    material: MeshStandardMaterial;
  };
  commandFaces: PlaneGeometry[];
  hitPlane: PlaneGeometry;
  hitMaterial: MeshBasicMaterial;
  tapNodes: ReturnType<typeof useTapMotion>;
  drops: ReturnType<typeof useSlabDrop>;
  rigCards: Map<string, Group>;
  arrivalSlabs: Map<string, Group>;
  kit: ReturnType<typeof usePuckKit>;
  clock: ReturnType<typeof usePermanentClock>;
  floorTime: { value: number };
  pressed: RefObject<string | null>;
  hoveredMember: RefObject<{ well: string; ref: string } | null>;
  printSettled: (card: SceneCard | undefined) => boolean;
  noteEarlyDraw: () => void;
  notePaint: (card: SceneCard) => void;
  stop: (event: ThreeEvent<PointerEvent>) => void;
  inspect: (placement: CardPlacement, entered: boolean, member?: SceneCard) => void;
  activate: (placement: CardPlacement, detail: number) => void;
};

export function BoardCardSlabs({
  layout,
  size,
  world,
  candidates,
  payment,
  highlighted,
  cardTargets,
  stackSource,
  combatSelection,
  boardMotion,
  traveling,
  zoneFlights,
  resolved,
  textures,
  backsBySeat,
  shadowTexture,
  slabs,
  commandFaces,
  hitPlane,
  hitMaterial,
  tapNodes,
  drops,
  rigCards,
  arrivalSlabs,
  kit,
  clock,
  floorTime,
  pressed,
  hoveredMember,
  printSettled,
  noteEarlyDraw,
  notePaint,
  stop,
  inspect,
  activate,
}: BoardCardSlabsProps) {
  const decks = useLibraryLift(boardMotion?.scope);
  return <>
    {layout.cards.map(live => {
      // The current count and controls remain authoritative. Visually keep
      // the last public top (or an empty well) until the arrival lands.
      const incoming = live.zone && live.card && resolved.heldPiles.has(live.card.id);
      const prior = incoming && live.card ? resolved.heldPiles.get(live.card.id) : undefined;
      const row: EntryPlacement = incoming ? { ...live, card: prior?.card, count: prior?.count ?? 0 } : live;
      const width = row.width;
      const length = row.height / Math.cos(pitch);
      const firstKey = sceneArtworkKey(row.card), secondKey = sceneArtworkKey(row.partner);
      // Do not draw a second copy on the pile while the visible source
      // or its departing target is still travelling across the table.
      const face = firstKey ? textures.get(firstKey)?.texture : undefined;
      const second = secondKey ? textures.get(secondKey)?.texture : undefined;
      const awaitingPrint = !printSettled(row.card) || !printSettled(row.partner);
      const measure = import.meta.env.DEV || import.meta.env.VITE_TABLETOP_METRICS === "1";
      // R3F ignores undefined prop updates. Explicitly retire the pending
      // callback when an ordinary print becomes ready on the same mesh.
      const noReceipt = measure ? skipMeasurement : undefined;
      const paintedFirst = measure && awaitingPrint ? noteEarlyDraw
        : measure && face && row.card?.artKey?.startsWith("approved:") ? () => notePaint(row.card!) : noReceipt;
      const paintedSecond = measure && second && row.partner?.artKey?.startsWith("approved:") ? () => notePaint(row.partner!) : noReceipt;
      const sleeve = backsBySeat.get(row.seat) ?? null;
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
      const sideways = (row.card?.tapped || row.card?.landscape) && !row.zone && !row.relation;
      const center = screenToWorld(rectCenter(row), size, elevation);
      const candidate = !row.zone && ref && candidates?.includes(ref);
      const hitPadding = candidate || combat || (ref && payment?.eligible.includes(ref)) ? 4 : 0;
      const payer = !row.zone && ref && payment?.selected.includes(ref);
      const eligible = !row.zone && ref && payment?.eligible.includes(ref);
      const targeted = Boolean(!row.zone && ref && cardTargets?.includes(ref));
      const airborne = !row.zone && !row.relation && row.card?.abilities?.some(a => a.keyword === "flying");
      const water = !airborne && (world === "lido" || world === "tide") && !row.zone && !row.relation;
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
        <group visible={!(row.zone && !row.count) && (!ref || row.zone !== undefined || !traveling?.has(ref) || Boolean(face && drops.current.has(ref)))} ref={ref && !row.zone && !row.relation ? node => {
          if (node) tapNodes.set(row.key, node); else tapNodes.delete(row.key);
        } : undefined}>
          {water && ref && !traveling?.has(ref) && !show &&
            <WaterContact width={width} length={length} layers={layers} time={floorTime} />}
          {(!world || airborne) && !empty && <mesh position={[2, -.2, airborne ? 4 + .055 * width : 3]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
            <planeGeometry args={[width + 16, length + 17]} />
            <meshBasicMaterial map={shadowTexture} transparent depthWrite={false} opacity={lift ? .52 : .66} />
          </mesh>}
          <group ref={row.zone === "lib" ? node => {
            if (node) decks.set(row.seat, node); else decks.delete(row.seat);
          } : ref && !row.zone && !row.relation ? node => {
            if (node) rigCards.set(ref, node); else rigCards.delete(ref);
          } : undefined}>
            <group ref={ref && !row.zone && !row.relation ? node => {
              if (node) arrivalSlabs.set(row.key, node); else arrivalSlabs.delete(row.key);
            } : undefined}>
              <PermanentBody row={row} width={width} depth={length} elevation={elevation + lift} clock={clock}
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
              {Array.from({ length: layers }, (_, index) => {
                const behind = layers - index - 1;
                const body = <mesh key={index} geometry={slabGeometry} material={slabs.material}
                  onAfterRender={behind ? skipMeasurement : observeTop(row.key)}
                  position={[-behind * 2, thickness / 2 + index + lift, behind * 1.8]}
                  scale={[width, empty ? 1.3 : thickness, length]} raycast={noPicking} castShadow receiveShadow />;
                // Only separate the actual lower layers of an entering
                // identical stack. They fold under its top print at contact.
                const fan = row.entryFan;
                if (!behind || !fan || !face || !row.stack || row.stack[index]?.faceDown) return body;
                const spread = fan * (behind === 1 ? -1 : 1);
                return <group key={index} position={[width * .64 * spread, 0, length * .13 * fan]}
                  rotation={[0, -.23 * spread, 0]}>
                  {body}
                  <mesh position={[-behind * 2, elevation + lift - behind, behind * 1.8]}
                    rotation={faceRotation} raycast={noPicking}>
                    <planeGeometry args={faceSize} />
                    <meshBasicMaterial map={face} toneMapped={false} onBeforeCompile={samplePrintedFace} />
                  </mesh>
                </group>;
              })}
              <group position={[0, elevation + lift, 0]}>
                <mesh rotation={faceRotation} raycast={noPicking} onAfterRender={split ? noReceipt : (renderer: WebGLRenderer) => {
                  paintedFirst?.();
                  if (face && !row.zone && !row.relation && row.card && !row.card.faceDown) {
                    slabPainted(renderer.domElement, row.card.id, row.card.name);
                  }
                }}
                  onBeforeRender={function(this: Mesh) {
                    if (row.zone || row.relation || !row.card || row.card.faceDown) return;
                    const last = resolved.poses.get(row);
                    if (last) last.copy(this.matrixWorld);
                    else resolved.poses.set(row, new Matrix4().copy(this.matrixWorld));
                  }}>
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
