/** The static well is masked until the last member of the resolution finishes. */
export function pileLanding(progress: number, top: boolean) {
  const t = Math.max(0, Math.min(1, progress));
  const fade = Math.max(0, (t - .8) / .2);
  return {
    alpha: top ? 1 : 1 - fade * fade * (3 - 2 * fade),
    // Keep enough of the face intact to trace a broken or exiled card.
    fracture: top ? .32 * (1 - t) : 1,
    erase: top ? .46 * (1 - t) : 1.12,
    shrink: top ? 1 : 1 - .38 * t,
  };
}
