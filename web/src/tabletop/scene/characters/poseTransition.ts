import { Quaternion, type Group } from "three";
import type { Preset } from "../../motion/figureCatalog";
import { figureDurations, perform, type Rig } from "./motion.ts";
import { nodLength } from "../../motion/seatAvatarMotion.ts";

type Action = Preset | "nod" | "hit";
type Request = { name: Preset; received: number };
export type FigureCue = {
  name: Action;
  direction: number;
  start?: number;
  pending?: Request;
  blend?: ReturnType<typeof holdPose>;
};

// Only snapshot moving joints on interruption. Work in parent space so the
// wrist follows the elbow and the arm never stretches between two positions.
function holdPose(rig: Rig, hit: boolean) {
  function capture(joint: Group, ms: number, wrist = false) {
    const { position, quaternion, scale, visible } = joint;
    return { joint, ms, position: position.clone(), rotation: quaternion.clone(),
      scale: scale.clone(), blink: joint.userData.blink as number | undefined, visible,
      offset: wrist ? new Quaternion() : undefined };
  }
  const fast = hit ? 76 : 145;
  const body = hit ? 112 : 165;
  const joints = [capture(rig.head, fast), capture(rig.torso, body)];
  for (const joint of [...rig.eyes, ...rig.brows, rig.jaw, rig.glyph]) {
    if (joint) joints.push(capture(joint, fast));
  }
  for (const joint of [...rig.ears, ...rig.fringe, ...rig.stones, ...rig.wings, rig.spell]) {
    if (joint) joints.push(capture(joint, body + 36));
  }
  for (const arm of rig.arms) {
    for (const joint of [arm.socket, arm.mantle, arm.upper, arm.lower, arm.palm, arm.curl]) {
      joints.push(capture(joint, 254, joint === arm.palm));
    }
  }
  const fade = new Quaternion();
  return (elapsed: number) => {
    let blending = false;
    for (const held of joints) {
      if (elapsed >= held.ms) continue;
      blending = true;
      const { joint, blink } = held;
      const u = elapsed / held.ms;
      const weight = 1 - u * u * (3 - 2 * u);
      joint.position.lerp(held.position, weight);
      if (elapsed === 0) {
        held.offset?.copy(joint.quaternion).invert().multiply(held.rotation);
        joint.quaternion.copy(held.rotation);
      } else if (held.offset) {
        // A moving wrist can cross the 180° boundary. Fade the initial
        // offset along a single arc instead of switching arcs midway.
        joint.quaternion.multiply(fade.identity().slerp(held.offset, weight));
      } else joint.quaternion.slerp(held.rotation, weight);
      joint.scale.lerp(held.scale, weight);
      if (blink !== undefined) {
        const target = joint.userData.blink;
        joint.userData.closeLid(target + (blink - target) * weight);
      }
      if (joint === rig.spell && held.visible && !joint.visible) {
        // The ornament is attached to the hand. Extinguish it as the wrist falls.
        joint.scale.copy(held.scale).multiplyScalar(weight);
        joint.visible = weight > .01;
      }
    }
    if (blending) for (const arm of rig.arms) arm.flex?.(arm.curl.rotation.x);
    return blending;
  };
}

// Protect contact through the peak and first rebound. Only the newest
// greeting can follow a burst of damage, and only while still relevant.
const protectMs = 295;
const freshMs = 400;

export function beginCue(rig: Rig, current: FigureCue | undefined, name: Action,
                         now: number, moving: boolean, direction = 1): FigureCue {
  if (current?.name === "hit" && name !== "hit" && name !== "nod"
    && (current.start === undefined || now - current.start < protectMs)) {
    current.pending = { name, received: now };
    return current;
  }
  return {
    name, direction,
    pending: name === "hit" ? current?.pending : undefined,
    blend: current || moving ? holdPose(rig, name === "hit") : undefined,
  };
}

export function advanceCue(rig: Rig, cue: FigureCue, now: number) {
  // A cue can arrive during shader compilation. Time the reaction from
  // the first frame that can present it, as for nods and priority glints.
  cue.start ??= now;
  let elapsed = now - cue.start;
  if (cue.pending && elapsed >= protectMs) {
    const { received, name } = cue.pending;
    cue.pending = undefined;
    if (now - received <= freshMs) {
      cue.blend = holdPose(rig, false);
      cue.name = name;
      cue.direction = 1;
      cue.start = now;
      elapsed = 0;
    }
  }
  const progress = elapsed / (cue.name === "nod" ? nodLength : figureDurations[cue.name]);
  if (progress >= 1) return;
  const glow = perform(rig, cue.name, progress, cue.direction);
  if (cue.blend && !cue.blend(elapsed)) cue.blend = undefined;
  return glow;
}
