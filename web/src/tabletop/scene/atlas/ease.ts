/** Clamped cubic smoothstep easing on `[0, 1]`. */
export function ease(t: number): number {
  const u = Math.max(0, Math.min(1, t));
  return u * u * (3 - 2 * u);
}

/** Clamped cubic smoothstep easing across `[a, b]`. */
export function easeRange(t: number, a: number, b: number): number {
  return ease((t - a) / (b - a));
}
