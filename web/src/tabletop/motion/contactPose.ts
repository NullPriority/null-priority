export const contactArrival = 160;
export const contactLength = 342;
export const lateContactLimit = 400;

export type ContactPoint = readonly [number, number, number];

export function cardContactEdge(from: ContactPoint, center: ContactPoint, halfWidth: number, halfLength: number): ContactPoint {
  const dx = from[0] - center[0];
  const dz = from[2] - center[2];
  if (!dx && !dz) return center;
  const edge = Math.min(halfWidth / Math.abs(dx), halfLength / Math.abs(dz), 1);
  return [center[0] + dx * edge, center[1], center[2] + dz * edge];
}

const pullback = 45;
const compress = 32;
const clamp = (value: number) => Math.max(0, Math.min(1, value));

export function sampleContactPose(from: ContactPoint, to: ContactPoint, width: number, age: number) {
  const dx = to[0] - from[0], dz = to[2] - from[2];
  const distance = Math.hypot(dx, dz) || 1;
  const retreat = width * .05;
  const origin: ContactPoint = [from[0] - dx / distance * retreat, from[1], from[2] - dz / distance * retreat];
  const travelled = (a: ContactPoint, b: ContactPoint, progress: number, lift = 0): ContactPoint => [
    a[0] + (b[0] - a[0]) * progress,
    a[1] + (b[1] - a[1]) * progress + lift,
    a[2] + (b[2] - a[2]) * progress,
  ];
  const advance = clamp((age - pullback) / (contactArrival - pullback));
  const progress = advance * advance;
  const returnProgress = clamp((age - contactArrival - compress) / (contactLength - contactArrival - compress));
  const recovery = 1 - (1 - returnProgress) ** 2;
  const pressure = age >= contactArrival ? contactRecoil(age) : 0;
  const point = age < pullback ? travelled(from, origin, clamp(age / pullback))
    : age < contactArrival ? travelled(origin, to, progress, Math.sin(Math.PI * progress) * width * .42)
    : travelled(to, from, recovery, Math.sin(Math.PI * recovery) * width * .21);
  return {
    point,
    bank: Math.sin(Math.PI * clamp(age / contactArrival)) * Math.PI * (16 / 180),
    compression: 1 - .08 * pressure,
    opacity: 1 - returnProgress,
  };
}

export function contactRecoil(age: number) {
  const sinceHit = age - contactArrival;
  if (sinceHit < 0 || age >= contactLength) return 0;
  if (sinceHit <= compress) return sinceHit / compress;
  return (1 - clamp((sinceHit - compress) / (contactLength - contactArrival - compress))) ** 2;
}
