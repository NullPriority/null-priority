/**
 * Advances a 32-bit linear congruential generator state using Numerical Recipes
 * constants (1664525 / 1013904223).
 */
export function stepSeededLcg(state: number): number {
  return (Math.imul(state, 1664525) + 1013904223) | 0;
}

/**
 * Creates a deterministic LCG pseudo-random generator returning values in [0, 1).
 */
export function createSeededRng(seed: number): () => number {
  let state = seed;
  return () => ((state = stepSeededLcg(state)) >>> 0) / 4294967296;
}
