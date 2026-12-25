import { useCallback, useLayoutEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import type { Group, MeshBasicMaterial } from "three";
import type { ContactPoint } from "../motion/contactPose";
import {
  avatarCueProgress, emoteLength, glintLength, nodLength, planSeatAvatar,
  type SeatAvatarObservation, type SeatAvatarVisit,
} from "../motion/seatAvatarMotion";
import { rectCenter, screenToWorld, type SeatPlacement, type Size } from "./boardLayout";
import { prefersReducedMotion, reducedMotionQuery } from "../../reducedMotion";

export type AvatarPose = { handlesRecoil?: boolean; torso: Group; head: Group; interruptCue: () => void };
const noPicking = () => undefined;
const faceTilt = -.68;
const facePivot = .32;

function inwardYaw(anchor: SeatPlacement, size: Size) {
  return size.width ? .3 * (.5 - rectCenter(anchor.avatar).x / size.width) : 0;
}

export function avatarFaceSocket(anchor: SeatPlacement, size: Size): ContactPoint {
  const [x, y, z] = screenToWorld(rectCenter(anchor.avatar), size, 2);
  const width = anchor.avatar.width;
  const faceY = width * (.34 - facePivot);
  const faceZ = width * .267;
  const forward = faceY * Math.sin(faceTilt) + faceZ * Math.cos(faceTilt);
  const height = width * facePivot + faceY * Math.cos(faceTilt) - faceZ * Math.sin(faceTilt);
  const yaw = inwardYaw(anchor, size);
  return [x + Math.sin(yaw) * forward, y + height, z + Math.cos(yaw) * forward];
}

const tones = {
  A: { shade: "#106366", light: "#78cfc1", eye: "#b8fff1" },
  B: { shade: "#203b76", light: "#76b5e4", eye: "#c5f6ff" },
  C: { shade: "#7c3724", light: "#ffac64", eye: "#ffde91" },
  D: { shade: "#4b326b", light: "#bc8cef", eye: "#f7bdff" },
} as const;

function selectTones(seat: string) {
  return seat === "B" || seat === "C" || seat === "D" ? tones[seat] : tones.A;
}

export function SeatAvatar({ anchor, size, illuminated, register, observation, motion }: {
  anchor: SeatPlacement; size: Size; illuminated?: boolean;
  register: (target: AvatarPose | null) => void;
  observation?: SeatAvatarObservation;
  motion: boolean;
}) {
  const { seat, avatar } = anchor;
  const width = avatar.width;
  const origin = screenToWorld(rectCenter(avatar), size, 2);
  const yaw = inwardYaw(anchor, size);
  const invalidate = useThree(state => state.invalidate);
  const canvas = useThree(state => state.gl.domElement);
  const owner = canvas.ownerDocument.defaultView;
  const diagnostic = "data-avatar-cue-" + seat.id.toLowerCase();
  const torso = useRef<Group>(null);
  const head = useRef<Group>(null);
  const gesture = useRef<Group>(null);
  const glint = useRef<MeshBasicMaterial>(null);
  const lastVisit = useRef<SeatAvatarVisit | undefined>(undefined);
  const clocks = useRef<{ nod?: number; priority?: number; emote?: number }>({});
  const { shade, light, eye } = selectTones(seat.id);
  const bird = seat.id === "B", fox = seat.id === "C", ram = seat.id === "D";

  const interruptCue = useCallback(() => {
    clocks.current = {};
    if (gesture.current) { gesture.current.rotation.x = 0; gesture.current.rotation.y = 0; }
    if (glint.current) glint.current.opacity = 0;
    if (import.meta.env.DEV) canvas.removeAttribute(diagnostic);
  }, [canvas, diagnostic]);
  const bind = useCallback(() => {
    register(torso.current && head.current ? { torso: torso.current, head: head.current, interruptCue } : null);
  }, [register, interruptCue]);

  useLayoutEffect(() => {
    if (!observation || !owner) return;
    const next = { ...observation, id: seat.id, active: seat.active === true, priority: seat.priority === true,
      emote: observation.emotes?.find(emote => emote.seat === seat.id) };
    const now = owner.performance.now();
    const cues = planSeatAvatar(lastVisit.current, next, now);
    lastVisit.current = next;
    if (cues.reset || !motion || owner.document.visibilityState === "hidden" || prefersReducedMotion(owner)) {
      interruptCue();
      return;
    }
    if (cues.nod) clocks.current.nod = now;
    if (cues.glint) clocks.current.priority = now;
    if (cues.emote) clocks.current.emote = now;
    if (cues.nod || cues.glint || cues.emote) invalidate();
  }, [motion, observation, owner, seat.id, seat.active, seat.priority, interruptCue, invalidate]);

  useLayoutEffect(() => {
    if (!owner) return;
    function clear() { interruptCue(); invalidate(); }
    const media = reducedMotionQuery(owner);
    owner.document.addEventListener("visibilitychange", clear);
    media.addEventListener("change", clear);
    return () => {
      owner.document.removeEventListener("visibilitychange", clear);
      media.removeEventListener("change", clear);
      interruptCue();
    };
  }, [owner, interruptCue, invalidate]);

  useFrame(() => {
    if (!owner) return;
    const { nod, priority, emote } = clocks.current;
    if (nod === undefined && priority === undefined && emote === undefined) return;
    const now = owner.performance.now();
    const nodAmount = avatarCueProgress(now, nod, nodLength);
    const turnAmount = avatarCueProgress(now, emote, emoteLength);
    const flash = avatarCueProgress(now, priority, glintLength);
    if (gesture.current) {
      gesture.current.rotation.x = nodAmount * .14;
      gesture.current.rotation.y = turnAmount * .24;
    }
    if (glint.current) glint.current.opacity = flash * .75;
    if (import.meta.env.DEV) {
      const description = [nodAmount ? "nod" : "", turnAmount ? "emote" : "", flash ? "priority" : ""].filter(Boolean).join(" ");
      if (description) canvas.setAttribute(diagnostic, description);
      else canvas.removeAttribute(diagnostic);
    }
    if ((nod !== undefined && now - nod < nodLength) || (priority !== undefined && now - priority < glintLength)
        || (emote !== undefined && now - emote < emoteLength)) invalidate();
    else clocks.current = {};
  });

  return <group position={origin} rotation={[0, yaw, 0]}>
    {illuminated && <mesh position={[0, .7, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
      <ringGeometry args={[width * .43, width * .52, 32]} />
      <meshBasicMaterial color="#fbd479" transparent opacity={.86} />
    </mesh>}
    <mesh position={[0, .72, 0]} rotation={[-Math.PI / 2, 0, 0]} raycast={noPicking}>
      <ringGeometry args={[width * .44, width * .54, 32]} />
      <meshBasicMaterial ref={glint} color="#ffe0a5" transparent opacity={0} depthWrite={false} />
    </mesh>
    <mesh position={[0, 1, 0]} raycast={noPicking}>
      <cylinderGeometry args={[width * .41, width * .47, 5, 12]} />
      <meshStandardMaterial color="#111d31" metalness={.24} roughness={.6} />
    </mesh>
    <mesh position={[0, 3.7, 0]} raycast={noPicking}>
      <cylinderGeometry args={[width * .4, width * .42, 1.7, 12]} />
      <meshStandardMaterial color={seat.retiring || observation?.online === false ? "#5b605e" : seat.priority ? "#ebc77a" : "#827052"}
        metalness={.5} roughness={.45} />
    </mesh>
    <group ref={node => { torso.current = node; bind(); }}>
      <mesh position={[0, width * .13, 0]} scale={[1.16, .47, .77]} raycast={noPicking}>
        <icosahedronGeometry args={[width * .31, 0]} />
        <meshStandardMaterial color={shade} flatShading />
      </mesh>
      {[-1, 1].map(side => <mesh key={side} position={[side * width * .27, width * .17, width * .04]}
        rotation={[.22, side * .24, side * .48]} scale={[1, .64, .82]} raycast={noPicking}>
        <octahedronGeometry args={[width * .18]} />
        <meshStandardMaterial color={light} flatShading roughness={.59} />
      </mesh>)}
      <mesh position={[0, width * .13, width * .23]} scale={[.7, 1, .38]} raycast={noPicking}>
        <octahedronGeometry args={[width * .083]} />
        <meshStandardMaterial color="#d6ad71" metalness={.35} roughness={.35} />
      </mesh>
      <group position={[0, width * .14, 0]} ref={node => { head.current = node; bind(); }}>
        <group ref={gesture}>
          <group position={[0, width * (facePivot - .14), 0]} rotation={[faceTilt, 0, 0]}>
            <group position={[0, -width * facePivot, 0]}>
              <mesh position={[0, width * .32, 0]} scale={[1, .86, .78]} raycast={noPicking}>
                <icosahedronGeometry args={[width * .31, 0]} />
                <meshStandardMaterial color={seat.accent} flatShading roughness={.46}
                  emissive="#fbd479" emissiveIntensity={illuminated ? .42 : 0} />
              </mesh>
              {[-1, 1].map(side => <group key={side}>
                {ram ? <mesh position={[side * width * .27, width * .43, -width * .09]}
                  rotation={[.12, side * .27, side * .85]} raycast={noPicking}>
                  <torusGeometry args={[width * .137, width * .042, 5, 9, Math.PI * 1.47]} />
                  <meshStandardMaterial color="#e2c99b" metalness={.22} roughness={.56} />
                </mesh> : <mesh position={[side * width * (fox ? .244 : .218), width * (bird ? .44 : .48), -width * .105]}
                  rotation={[.28, 0, side * (bird ? .85 : .43)]} raycast={noPicking}>
                  <coneGeometry args={[width * (fox ? .12 : .093), width * (bird ? .34 : .45), bird ? 3 : 4]} />
                  <meshStandardMaterial color={light} metalness={.12} roughness={.54} />
                </mesh>}
                {!bird && !ram && <mesh position={[side * width * .228, width * .51, -width * .023]}
                  rotation={[.27, 0, side * .43]} raycast={noPicking}>
                  <coneGeometry args={[width * .051, width * .29, 3]} />
                  <meshStandardMaterial color={shade} roughness={.5} />
                </mesh>}
                <group position={[side * width * .143, width * .36, width * .205]} rotation={[.09, side * .29, side * .22]}>
                  <mesh scale={[1, .5, .34]} raycast={noPicking}>
                    <octahedronGeometry args={[width * .124]} />
                    <meshStandardMaterial color="#101828" roughness={.57} />
                  </mesh>
                  <mesh position={[0, 0, width * .031]} scale={[1.05, .39, .33]} raycast={noPicking}>
                    <octahedronGeometry args={[width * .078]} />
                    <meshStandardMaterial color={eye} emissive={eye} emissiveIntensity={.35} />
                  </mesh>
                  <mesh position={[0, width * .052, width * .015]} scale={[1.15, .19, .35]} raycast={noPicking}>
                    <octahedronGeometry args={[width * .125]} />
                    <meshStandardMaterial color="#d6ad71" roughness={.46} metalness={.31} />
                  </mesh>
                </group>
                {(fox || seat.id === "A") && <mesh position={[side * width * .112, width * .258, width * .172]}
                  rotation={[.14, side * .3, side * .44]} scale={[1.32, .53, .58]} raycast={noPicking}>
                  <octahedronGeometry args={[width * (fox ? .151 : .113)]} />
                  <meshStandardMaterial color="#ebd6b0" roughness={.61} flatShading />
                </mesh>}
              </group>)}
              {bird && <mesh position={[0, width * .52, -width * .10]} rotation={[.3, 0, .12]} raycast={noPicking}>
                <coneGeometry args={[width * .113, width * .39, 4]} />
                <meshStandardMaterial color={light} roughness={.43} metalness={.24} />
              </mesh>}
              <mesh position={[0, width * .445, width * .212]} scale={[.56, 1.17, .43]} raycast={noPicking}>
                <octahedronGeometry args={[width * .087]} />
                <meshStandardMaterial color="#d1a56b" roughness={.38} metalness={.38} />
              </mesh>
              <mesh position={[0, width * .276, width * (bird ? .245 : .246)]} scale={[.83, bird ? 1.25 : .56, .93]} raycast={noPicking}>
                <octahedronGeometry args={[width * .107]} />
                <meshStandardMaterial color={bird ? "#d6ad71" : "#182637"} flatShading />
              </mesh>
            </group>
          </group>
        </group>
      </group>
    </group>
  </group>;
}
