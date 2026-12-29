import { pitch } from "../../tabletop/scene/boardLayout/projection.ts";

/** Times are normalized to a single monotonic clock. Backgrounding and skips can jump to 1. */
export type Speed = "full" | "fast" | "still";
export type Flight = { id: string; start?: number; duration: number; fraction: number };
export const landingMs = 685;

export function openingMs(boss: boolean, speed: Speed) {
  if (speed === "still") return 0;
  if (speed === "fast") return 920;
  return boss ? 6200 : 3650;
}

export const clamp = (x: number) => Math.min(1, Math.max(0, x));
export const range = (t: number, a: number, b: number) => clamp((t - a) / (b - a));
export function ease(t: number, a: number, b: number) {
  const k = range(t, a, b);
  return k * k * (3 - 2 * k);
}

export function landing(t: number) {
  const travel = (1 - clamp(t)) ** 3;
  const fall = range(t, 0, .54);
  const bounce = Math.sin(Math.PI * range(t, .54, .85));
  return {
    x: .82 * travel, y: -.63 * travel,
    lift: .54 * (1 - fall * fall) + .048 * bounce,
    roll: -.065 + .28 * travel - .023 * bounce,
    tilt: .29 * travel + .044 * bounce,
  };
}

/** Widen the hold on the featured print for a boss pack without changing the final fan. */
function ramp(t: number, pivot: number) {
  const d = t - pivot;
  return d <= -.055 ? 0 : d >= .055 ? d : (d + .055) ** 2 / .22;
}

export function phases(t: number, boss: boolean) {
  const move = boss ? clamp(1.5*t - (8/7)*ramp(t,.44) + .5*ramp(t,.72)) : t;
  return {
    seal: ease(move, .006, .185),
    tear: ease(move, .035, .276),
    peel: ease(move, .14, .48),
    discard: ease(move, .32, .584),
    glint: ease(move, 0, .255),
    time: move,
  };
}

export function dealPose(t: number, index: number, count: number, highlight: number, compact: boolean) {
  const spread = index - (count - 1) * .5;
  const rank = (count - index - 1) / Math.max(1, count - 1);
  // Keep all five layers parallel to the moving packet until the last edge is uncovered.
  const start = .361 + .024 * rank;
  const up = ease(t, start, start + .105);
  // Pull the stack clear and get each card into its own lane before turning it over.
  const flip = ease(t, .517 + rank * .064, .656 + rank * .064);
  const fly = range(t, .391 + .018 * rank, .58 + .036 * rank);
  const fan = fly * fly * (3 - 2 * fly);
  const drop = range(t, .69 + .077 * rank, .9 + .08 * rank);
  const hop = Math.sin(Math.PI * range(t, .9 + .08 * rank, .98 + .02 * rank));
  const spotlight = highlight < 0 ? 0 : ease(t,.63,.732) * (1 - ease(t,.776,.908));
  const hero = index === highlight ? spotlight : 0;
  const twoRows = compact && count > 3;
  const row = twoRows ? (index < 3 ? -1 : 1) : 0;
  // Make room for a featured card from any slot, then return every print to receipt order.
  const shift = index === highlight ? -spread :
    index < highlight && spread >= 0 ? 1 : index > highlight && spread <= 0 ? -1 : 0;
  const slot = !twoRows ? spread + shift * spotlight : row === -1 ? index - 1 : index - (count + 2) / 2;
  const curve = Math.sin(Math.PI * fly);
  const side = index === highlight ? 0 : Math.sign(slot) * .089 * spotlight;
  let x = slot * (1.085 + .035 * curve) + (twoRows ? 0 : side);
  let y = row * .74 + slot * slot * .028;
  if (twoRows && spotlight) {
    // Two flanking pairs keep the center clear even on a portrait screen.
    const flank = index < highlight ? index : index - 1;
    const targetX = index === highlight ? 0 : flank%2 ? 1.27 : -1.27;
    const targetY = index === highlight ? 0 : flank<2 ? -.74 : .74;
    x += (targetX-x)*spotlight;
    y += (targetY-y)*spotlight;
  }
  return {
    x: x * fan,
    y: y * fan - .105 * up * (1 - fan) - .073 * curve + .036*hero,
    lift: (1 - drop * drop) * up * (.41 + index * .053) + .85 * hero + hop * .025,
    stack: (index - 1) * .0085,
    tilt: (1 - up) * (-pitch + .16 * ease(t,.14,.48)) - .11 * curve,
    flip: -Math.PI * (1 - flip),
    angle: -.036 * slot * fan * (1-hero) + spread * .025 * curve,
    scale: 1 + hero * .294,
    hero,
    fan,
  };
}
