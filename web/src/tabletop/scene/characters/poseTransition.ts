import { Quaternion, Vector3, type Group } from "three";
import type { Preset } from "../../motion/figureCatalog";
import { figureDurations, perform, type Rig } from "./motion.ts";
import { nodLength } from "../../motion/seatAvatarMotion.ts";
import { ease } from "../atlas/ease.ts";

const armBlend = 254;

type Action = Preset | "nod" | "hit" | "defeat";
type Request = { name: Preset; received: number };
export type FigureCue = {
  name: Action;
  direction: number;
  start?: number;
  pending?: Request;
  blend?: ReturnType<typeof holdPose>;
};

// Interpolate wrist bend inside the forearm's range. A single offset
// quaternion can add two valid bends together and fold fingers through
// the cuff. Unwrap roll separately to avoid a flip at the half turn.
function holdWrist(rig: Rig, palm: Group) {
  const down = ["hart","ram","drake","owl"].includes(rig.id);
  const axis = new Vector3(0, 1, 0);
  const basis = down ? new Quaternion() : new Quaternion(0, 0, 1, 0);
  const target = new Quaternion(), twist = new Quaternion();
  const split = () => {
    target.multiplyQuaternions(palm.quaternion, basis);
    twist.set(0, target.y, 0, target.w).normalize();
    const roll = 2 * Math.atan2(twist.y, twist.w);
    target.multiply(twist.invert());
    return roll;
  };
  const held = split(), swing = target.clone();
  const waypoint = new Quaternion();
  let goal = held, aimed = false;
  const wrap = (angle: number) => Math.atan2(Math.sin(angle), Math.cos(angle));
  return {
    aim() {
      goal = held + wrap(split() - held);
      aimed = true;
      waypoint.copy(target);
    },
    blend(weight: number, u: number) {
      const incoming = aimed ? ease((u - .54) / .46) : 1;
      const roll = goal + wrap(split() - goal) * incoming;
      target.slerp(waypoint, 1 - incoming);
      twist.setFromAxisAngle(axis, roll + (held - roll) * weight);
      palm.quaternion.copy(target.slerp(swing, weight)).multiply(twist).multiply(basis);
    },
  };
}

// Only snapshot moving joints on interruption. Work in parent space so the
// wrist follows the elbow and the arm never stretches between two positions.
export function holdPose(rig: Rig, hit: boolean, duration = armBlend) {
  function capture(joint: Group, ms: number, wrist = false) {
    const { position, quaternion, scale, visible } = joint;
    return { joint, ms, position: position.clone(), rotation: quaternion.clone(),
      scale: scale.clone(), blink: joint.userData.blink as number | undefined, visible,
      smile: joint.userData.smileWeight as number | undefined,
      wrist: wrist ? holdWrist(rig, joint) : undefined };
  }
  const fast = hit ? 76 : 145;
  const body = hit ? 112 : 165;
  // Let the owl finish unwinding a look over its shoulder before facing
  // the impact. Its neck has roughly twice the travel of the other rigs.
  const neck = rig.id === "owl" && Math.abs(rig.head.rotation.y) > 1 ? fast + 54 : fast;
  const joints = [capture(rig.head, neck), capture(rig.torso, body)];
  for (const joint of [...rig.eyes, ...rig.brows, rig.jaw, rig.glyph]) {
    if (joint) joints.push(capture(joint, fast));
  }
  for (const joint of [...rig.ears, ...rig.fringe, ...rig.stones, ...rig.wings, rig.spell]) {
    if (joint) joints.push(capture(joint, body + 36));
  }
  for (const arm of rig.arms) {
    for (const joint of [arm.socket, arm.mantle, arm.upper, arm.lower, arm.palm, arm.curl]) {
      joints.push(capture(joint, duration, joint === arm.palm));
    }
  }
  function blend(elapsed: number) {
    let blending = false;
    for (const held of joints) {
      if (elapsed >= held.ms) continue;
      blending = true;
      const { joint, blink } = held;
      const u = elapsed / held.ms;
      const weight = 1 - u * u * (3 - 2 * u);
      joint.position.lerp(held.position, weight);
      if (held.wrist) held.wrist.blend(weight, u);
      else joint.quaternion.slerp(held.rotation, weight);
      if (elapsed === 0) joint.quaternion.copy(held.rotation);
      joint.scale.lerp(held.scale, weight);
      if (blink !== undefined) {
        const target = joint.userData.blink;
        const smile = joint.userData.smileWeight;
        joint.userData.closeLid(target + (blink - target) * weight);
        if (held.smile !== undefined) joint.userData.smile(smile + (held.smile - smile) * weight);
      }
      if (joint === rig.spell && held.visible && !joint.visible) {
        // The ornament is attached to the hand. Extinguish it as the wrist falls.
        joint.scale.copy(held.scale).multiplyScalar(weight);
        joint.visible = weight > .01;
      }
    }
    if (blending) for (const arm of rig.arms) arm.flex?.(arm.curl.rotation.x);
    return blending;
  }
  // Choose the roll branch from the destination. Otherwise two similar
  // raised palms can travel almost a full turn via the incoming rest pose.
  return Object.assign(blend, {
    aimWrists() {
      for (const { wrist } of joints) wrist?.aim();
    },
  });
}

// Protect contact through the peak and first rebound. Only the newest
// greeting can follow a burst of damage, and only while still relevant.
const protectMs = 295;
const freshMs = 400;

export function beginCue(rig: Rig, current: FigureCue | undefined, name: Action,
                         now: number, moving: boolean, direction = 1): FigureCue {
  if (current?.name === "hit" && name !== "hit" && name !== "nod" && name !== "defeat"
    && (current.start === undefined || now - current.start < protectMs)) {
    current.pending = { name, received: now };
    return current;
  }
  return {
    name, direction,
    pending: name === "hit" ? current?.pending : undefined,
    blend: current || moving ? holdPose(rig, name === "hit", name === "nod" ? nodLength : armBlend) : undefined,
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
  const duration = cue.name === "nod" ? nodLength : cue.name === "defeat" ? 1960 : figureDurations[cue.name];
  const progress = elapsed / duration;
  if (progress >= 1) return;
  if (cue.blend && elapsed === 0) {
    perform(rig, cue.name, .74 * Math.min(1, armBlend / duration), cue.direction);
    cue.blend.aimWrists();
  }
  const glow = perform(rig, cue.name, progress, cue.direction);
  if (cue.blend && !cue.blend(elapsed)) cue.blend = undefined;
  return glow;
}
