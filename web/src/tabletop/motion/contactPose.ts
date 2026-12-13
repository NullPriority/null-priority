// A card always lands top edge first. Durations are visual only and never
// participate in match commands or rules progression.
export const windupLength = 210;
export const contactArrival = 464;
export const contactPress = 82;
export const contactLength = 830;
export const lateContactLimit = 400;

export type ContactPoint = readonly [number, number, number];
export type ContactTiming = { speed: number; stagger: number };
export function strikeTiming(index: number, count: number): ContactTiming {
  // At most three moving sources at once, even for an army. Six attackers
  // land over one short sequence, with additional bodies grouped as damage.
  const speed = count >= 4 ? Math.min(1.94, 1.36 + (count - 4) * 0.23) : 1;
  const stride = count >= 4 ? (contactLength / 3 + 15) / speed : count === 3 ? 156 : 194;
  return { speed, stagger: index * stride };
}
export function cardContactEdge(
  from: ContactPoint,
  center: ContactPoint,
  halfWidth: number,
  halfLength: number,
): ContactPoint {
  const dx = from[0] - center[0],
    dz = from[2] - center[2];
  if (!dx && !dz) return center;
  const edge = Math.min(halfWidth / Math.abs(dx), halfLength / Math.abs(dz), 1);
  return [center[0] + dx * edge, center[1], center[2] + dz * edge];
}
const clamp = (v: number) => Math.min(1, Math.max(0, v));
const smooth = (v: number) => clamp(v) ** 2 * (3 - 2 * clamp(v));
export function contactRecoil(age: number) {
  const elapsed = age - contactArrival;
  if (elapsed < 0 || age >= contactLength) return 0;
  return elapsed <= contactPress
    ? Math.sin(((elapsed / contactPress) * Math.PI) / 2)
    : (1 - clamp((elapsed - contactPress) / (contactLength - contactArrival - contactPress))) ** 2;
}
export function sampleContactPose(from: ContactPoint, to: ContactPoint, width: number, age: number) {
  const dx = to[0] - from[0],
    dz = to[2] - from[2],
    length = Math.hypot(dx, dz) || 1;
  const pull = Math.min(length * 0.25, width * 0.54);
  const back: ContactPoint = [
    from[0] - (pull * dx) / length,
    from[1] + width * 0.18,
    from[2] - (pull * dz) / length,
  ];
  function travel(a: ContactPoint, b: ContactPoint, v: number, h = 0): ContactPoint {
    return [a[0] + (b[0] - a[0]) * v, a[1] + (b[1] - a[1]) * v + h, a[2] + (b[2] - a[2]) * v];
  }
  const start = smooth(age / windupLength);
  const fraction = clamp((age - windupLength) / (contactArrival - windupLength));
  const progress = fraction * fraction * (1.16 - 0.16 * fraction);
  const returning = clamp((age - contactArrival - contactPress) / (contactLength - contactArrival - contactPress));
  const recover = 1 - (1 - returning) ** 2;
  const arc = age < contactArrival ? Math.sin(progress * Math.PI) : Math.sin(recover * Math.PI);
  const point =
    age < windupLength
      ? travel(from, back, start)
      : age < contactArrival
        ? travel(back, to, progress, arc * width * 0.62)
        : travel(to, from, recover, arc * width * 0.54);
  const bank = Math.sin(Math.PI * clamp(age / contactArrival)) * Math.PI * 0.067;
  return { point, bank, compression: 1 - 0.105 * contactRecoil(age), opacity: 1 - returning, arc };
}

export function strikeTransform(
  from: ContactPoint,
  target: ContactPoint,
  width: number,
  length: number,
  tapped: boolean,
  age: number,
) {
  const dx = target[0] - from[0],
    dz = target[2] - from[2],
    distance = Math.hypot(dx, dz) || 1;
  const travelX = dx / distance,
    travelZ = dz / distance;
  const stop: ContactPoint = [target[0] - travelX * length * 0.5, target[1], target[2] - travelZ * length * 0.5];
  const pose = sampleContactPose(from, stop, width, age);
  const rest = tapped ? Math.PI / 2 : 0;
  const delta = Math.atan2(-dx, -dz) - rest;
  const rotate = smooth(Math.min(age / windupLength, (contactLength - age) / 217));
  const yaw = Math.atan2(Math.sin(delta), Math.cos(delta)) * rotate;
  const shift = length * 0.5 * (1 - pose.compression);
  const bend = pose.arc * Math.min(width * 0.47, distance * 0.071);
  const [x, y, z] = pose.point;
  return {
    ...pose,
    yaw,
    point: [x + travelX * shift - travelZ * bend, y, z + travelZ * shift + travelX * bend] as ContactPoint,
  };
}
