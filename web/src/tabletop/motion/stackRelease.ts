import type { Vector3 } from "three";
import { ease } from "../scene/atlas/motionMath.ts";
import type { ResolutionDrawer, ResolutionParts } from "../scene/resolutionDraw.ts";

type Point = { x: number; y: number };

// Draw in the source-to-row coordinate system. Two quadratic edges share
// their endpoints, giving one continuous ribbon that tapers at both ends.
export function activationPath(from: Point, to: Point) {
  const dx = to.x - from.x, dy = to.y - from.y;
  const length = Math.hypot(dx, dy);
  if (length < 2) return;
  const rise = Math.min(112, .2 * length, Math.max(0, (from.y + to.y) / 2 - 10));
  const bend = -rise * dx / length;
  const center = Math.ceil(Math.abs(bend) / 2) + 15;
  const width = Math.min(2.5, length / 40);
  const d = `M0 ${center} Q${length / 2} ${center + bend - width} ${length} ${center} `
    + `Q${length / 2} ${center + bend + width} 0 ${center} Z`;
  return { d, length, center, angle: Math.atan2(dy, dx) };
}

export const fizzleLight = "#c18aff";
const violet = "#913bff";

// The face dissolves in place. The beam alone carries its light to the
// confirmed public pile, whose ordinary top card returns on contact.
export function fizzlePhase(hit: number) {
  return {
    erase: 1.08 * ease(hit / 350),
    travel: ease((hit - 302) / 401),
    glow: ease(hit / 275) * (1 - ease((hit - 703) / 135)),
  };
}

export function drawFizzle(hit: number, focus: Vector3, end: Vector3, unit: number,
  { a, b }: ResolutionParts, { glow, beam }: ResolutionDrawer) {
  const phase = fizzlePhase(hit);
  if (phase.glow <= 0) return;
  const at = (point: Vector3, t: number) => {
    point.copy(focus).lerp(end, t);
    point.y += unit * .4 * Math.sin(Math.PI * t);
  };
  at(a, phase.travel);
  glow(a, unit * .95, violet, phase.glow);
  glow(a, unit * .34, "#f4dfff", phase.glow * 1.6);
  for (let i = 1; i <= 16; i++) {
    const t = ease((hit - 302 - i * 9) / 401);
    if (t === phase.travel) continue;
    at(b, t);
    const gain = (1 - i / 17) * phase.glow;
    beam(a, b, unit * .056, violet, .6 * gain);
    beam(a, b, unit * .014, fizzleLight, 1.55 * gain);
    glow(b, unit * .33, violet, .42 * gain);
    a.copy(b);
    if (t === 0) break;
  }
}
