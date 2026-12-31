import { useMemo } from "react";

export const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

/** Return the `prefers-reduced-motion: reduce` media query list for `owner`. */
export function reducedMotionQuery(owner: Window): MediaQueryList {
  return owner.matchMedia(REDUCED_MOTION_QUERY);
}

/** Return whether `owner` currently prefers reduced motion. */
export function prefersReducedMotion(owner: Window): boolean {
  return reducedMotionQuery(owner).matches;
}

/** Memoize the `prefers-reduced-motion: reduce` media query list for `owner`. */
export function useReducedMotionQuery(owner: Window): MediaQueryList {
  return useMemo(() => reducedMotionQuery(owner), [owner]);
}
