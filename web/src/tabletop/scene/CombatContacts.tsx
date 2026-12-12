import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import type { Group, MeshBasicMaterial, Texture } from "three";
import type { CombatCue } from "../motion/planCues";
import { cardContactEdge, contactArrival, contactLength, contactRecoil, sampleContactPose, type ContactPoint } from "../motion/contactPose";
import { pitch, placementFace, rectCenter, screenToWorld, type BoardLayout, type CardPlacement, type Size } from "./boardLayout";
import { avatarFaceSocket, type AvatarPose } from "./SeatAvatar";

export type CombatContactDriver = {
  launch: (cue: CombatCue) => boolean;
  cancel: (key: string) => void;
};

type Rig = {
  avatars: Map<string, AvatarPose>;
  cards: Map<string, Group>;
};

type Flight = {
  cue: CombatCue;
  from: ContactPoint;
  to: ContactPoint;
  target: ContactPoint;
  yaw: number;
  restingYaw: number;
  width: number;
  length: number;
  art: Texture;
  startedAt: number;
  ghost: Group | null;
  face: MeshBasicMaterial | null;
  edge: MeshBasicMaterial | null;
  burst: MeshBasicMaterial | null;
};

const noPicking = () => undefined;
const degrees = Math.PI / 180;

function boardObject(layout: BoardLayout, ref: string) {
  return layout.cards.find(row => !row.zone && !row.relation && row.card?.id === ref && !row.card.faceDown);
}

function cardContactPoint(row: CardPlacement, size: Size) {
  return screenToWorld(rectCenter(row), size, placementFace(row) + .8);
}

function recipientPoint(layout: BoardLayout, size: Size, recipient: CombatCue["recipient"], from: ContactPoint) {
  if (recipient.kind === "seat") {
    const seat = layout.seats.find(candidate => candidate.seat.id === recipient.ref);
    return seat ? avatarFaceSocket(seat, size) : undefined;
  }
  const row = boardObject(layout, recipient.ref);
  if (!row) return undefined;
  const width = row.width / 2;
  const length = row.height / Math.cos(pitch) / 2;
  return cardContactEdge(from, cardContactPoint(row, size), row.card?.tapped ? length : width, row.card?.tapped ? width : length);
}

function orientation(from: number, to: number, age: number) {
  const difference = Math.atan2(Math.sin(to - from), Math.cos(to - from));
  const weight = age <= contactArrival ? Math.max(0, age / contactArrival)
    : Math.max(0, (contactLength - age) / (contactLength - contactArrival));
  return from + difference * Math.min(1, weight);
}

export function useCombatContacts({
  layout, size, rig, driver, artFor,
}: {
  layout: BoardLayout;
  size: Size;
  rig: Rig;
  driver?: RefObject<CombatContactDriver | null>;
  artFor: (row: CardPlacement) => Texture | undefined;
}) {
  const invalidate = useThree(state => state.invalidate);
  const world = useRef({ layout, size, artFor });
  const tracks = useRef(new Map<string, Flight>());
  const posed = useRef(new Map<string, () => void>());
  const [flights, setFlights] = useState<Flight[]>([]);

  useLayoutEffect(() => {
    world.current = { layout, size, artFor };
  }, [layout, size, artFor]);

  useLayoutEffect(() => {
    if (!driver) return;
    const active = tracks.current;
    const motion = posed.current;
    driver.current = {
      launch(cue) {
        if (active.size >= 3 || active.has(cue.key) || cue.source?.kind !== "card") return false;
        const current = world.current;
        const row = boardObject(current.layout, cue.source.ref);
        const art = row && current.artFor(row);
        if (!row || !art) return false;
        const { recipient } = cue;
        const from = cardContactPoint(row, current.size);
        const target = recipientPoint(current.layout, current.size, recipient, from);
        const receiver = recipient.kind === "seat" ? rig.avatars.get(recipient.ref) : rig.cards.get(recipient.ref);
        if (!target || !receiver) return false;
        const dx = target[0] - from[0], dz = target[2] - from[2];
        const distance = Math.hypot(dx, dz);
        const length = row.height / Math.cos(pitch) - 3;
        if (distance < length * .55) return false;
        const reach = length * .46;
        const to: ContactPoint = [target[0] - dx / distance * reach, target[1], target[2] - dz / distance * reach];
        const flight: Flight = {
          cue, from, to, target, yaw: Math.atan2(dx, dz), restingYaw: row.card?.tapped ? Math.PI / 2 : 0,
          width: row.width - 3, length, art, startedAt: performance.now(), ghost: null, face: null, edge: null, burst: null,
        };
        active.set(cue.key, flight);
        setFlights([...active.values()]);
        invalidate();
        return true;
      },
      cancel(key) {
        const flight = active.get(key);
        if (!flight) return;
        active.delete(key);
        if (flight.ghost) flight.ghost.visible = false;
        if (flight.burst) flight.burst.opacity = 0;
        setFlights([...active.values()]);
        invalidate();
      },
    };
    return () => {
      driver.current = null;
      active.clear();
      for (const reset of motion.values()) reset();
      motion.clear();
    };
  }, [driver, invalidate, rig]);

  useFrame(() => {
    for (const reset of posed.current.values()) reset();
    posed.current.clear();
    if (!tracks.current.size) return;
    let retired = false;
    const current = world.current;
    const now = performance.now();
    for (const flight of tracks.current.values()) {
      const age = now - flight.startedAt;
      const row = flight.cue.source && boardObject(current.layout, flight.cue.source.ref);
      const { recipient } = flight.cue;
      const receiver = recipient.kind === "seat" ? rig.avatars.get(recipient.ref) : rig.cards.get(recipient.ref);
      const target = recipientPoint(current.layout, current.size, recipient, flight.from);
      const moved = target?.some((value, index) => Math.abs(value - flight.target[index]) > 2);
      if (age >= contactLength || !row || current.artFor(row) !== flight.art || !receiver || !target || moved) {
        if (flight.ghost) flight.ghost.visible = false;
        if (flight.burst) flight.burst.opacity = 0;
        tracks.current.delete(flight.cue.key);
        retired = true;
        continue;
      }
      const pose = sampleContactPose(flight.from, flight.to, flight.width, age);
      if (flight.ghost) {
        flight.ghost.position.set(...pose.point);
        flight.ghost.rotation.set(0, orientation(flight.restingYaw, flight.yaw, age), pose.bank);
        flight.ghost.scale.set(pose.compression, 1, pose.compression);
      }
      if (flight.face) flight.face.opacity = pose.opacity;
      if (flight.edge) flight.edge.opacity = pose.opacity;
      const force = contactRecoil(age);
      if (flight.burst) flight.burst.opacity = force * .9;
      if (!force) continue;
      const key = recipient.kind + ":" + recipient.ref;
      if ("head" in receiver) {
        receiver.interruptCue();
        receiver.torso.rotation.x = Math.min(receiver.torso.rotation.x, -3 * degrees * force);
        receiver.head.rotation.x = Math.min(receiver.head.rotation.x, -5 * degrees * force);
        posed.current.set(key, () => { receiver.torso.rotation.x = 0; receiver.head.rotation.x = 0; });
      } else {
        receiver.position.y = Math.min(receiver.position.y, -4 * force);
        receiver.rotation.x = Math.max(receiver.rotation.x, 5 * degrees * force);
        posed.current.set(key, () => { receiver.position.y = 0; receiver.rotation.x = 0; });
      }
    }
    if (retired) setFlights([...tracks.current.values()]);
    if (tracks.current.size) invalidate();
  });

  return <>{flights.map(flight => <group key={flight.cue.key}>
    <group position={flight.from} ref={node => { flight.ghost = node; }}>
      <mesh position={[0, -.45, 0]} raycast={noPicking}>
        <boxGeometry args={[flight.width + 2, 1, flight.length + 2]} />
        <meshBasicMaterial color="#21303b" transparent ref={node => { flight.edge = node; }} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
        <planeGeometry args={[flight.width, flight.length]} />
        <meshBasicMaterial map={flight.art} toneMapped={false} transparent ref={node => { flight.face = node; }} />
      </mesh>
    </group>
    <mesh position={flight.target} rotation={flight.cue.recipient.kind === "seat" ? [0, 0, 0] : [-Math.PI / 2, 0, 0]}
      raycast={noPicking}>
      <ringGeometry args={[flight.width * .11, flight.width * .155, 16]} />
      <meshBasicMaterial color="#fff0c5" transparent opacity={0} depthWrite={false} ref={node => { flight.burst = node; }} />
    </mesh>
  </group>)}</>;
}
