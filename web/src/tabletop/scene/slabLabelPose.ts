import type { Group } from "three";

type Pose = { x: number; y: number; z: number; width: number; height: number };
type Label = { rest: Pose; opposite: Pose; puck: boolean };

export function statPose(width: number, depth: number, aspect: number): Pose {
  const short = Math.min(width, depth);
  const height = Math.min(Math.max(16, short * .285), depth * .38, width * .86 / aspect);
  const w = height * aspect;
  const inset = Math.max(2, short * .035);
  return { x: (width - w) / 2 - inset, y: .54, z: (depth - height) / 2 - inset, width: w, height };
}

export function puckPose(width: number, depth: number, count: number, index: number): Pose {
  const split = Math.max(3, Math.ceil(count / 2));
  const side = Math.min(Math.max(14, Math.min(width, depth) * .273), depth * .90 / (split * 1.046), width * .336);
  const pitch = side * 1.046;
  const start = -depth * .5 + Math.min(depth * .193, (depth - (split - 1) * pitch) * .49);
  return {
    x: (index < split ? -1 : 1) * (width * .5 - side * .34),
    y: side * .14, z: start + (index % split) * pitch, width: side, height: side,
  };
}

// The slab already has its destination dimensions. Map the opposite layout
// back into that plane and slide along the face as the slab turns underneath.
// Sampling yaw also follows held frames and a reversal partway through a tap.
export function sampleLabelPose({ rest, opposite }: Label, yaw: number) {
  const t = Math.min(1, Math.abs(yaw) / (Math.PI / 2));
  const sign = Math.sign(yaw);
  return {
    x: rest.x * (1 - t) - sign * opposite.z * t,
    y: rest.y * (1 - t) + opposite.y * t,
    z: rest.z * (1 - t) + sign * opposite.x * t,
    width: rest.width * (1 - t) + opposite.width * t,
    height: rest.height * (1 - t) + opposite.height * t,
    // Allow a small turn with the face, ending upright in either direction.
    rotation: -yaw + .15 * Math.sin(4 * yaw),
  };
}

export function placeSlabLabels(node: Group, yaw: number) {
  node.traverse(child => {
    const label: Label | undefined = child.userData.slabLabel;
    if (!label) return;
    const pose = sampleLabelPose(label, yaw);
    child.position.set(pose.x, pose.y, pose.z);
    child.scale.set(pose.width, pose.height, label.puck ? pose.width : 1);
    if (label.puck) child.rotation.y = pose.rotation;
    else child.rotation.z = pose.rotation;
  });
}
