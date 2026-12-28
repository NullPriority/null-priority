import type { Vector3 } from "three";
import type { Act } from "../motion/useResolution.ts";
import { clamp, ease } from "./atlas/motionMath.ts";
import { RESOLUTION_TAU as tau, type ResolutionDrawer, type ResolutionParts } from "./resolutionDraw.ts";

const silver = { core: "#ffffff", edge: "#ffefc9", aura: "#cdeeff" };
const violet = { core: "#ffe4ff", edge: "#cb83ff", aura: "#823dcb" };

// Progress always starts on the issuing card. The tail follows the head
// along the same arc, even for a loss that accompanies a separate gain.
export function lifePoint(out: Vector3, source: Vector3, end: Vector3, q: number, phase: number, scale: number) {
  const arch = Math.sin(Math.PI * q);
  const radius = scale * arch * .066;
  const turn = phase + 7 * q;
  out.copy(source).lerp(end, q);
  out.x += Math.cos(turn) * radius;
  out.y += scale * .48 * arch + Math.sin(turn) * radius;
  out.z += Math.sin(turn + .5) * radius;
  return out;
}

export function drawLifeChange(act: Act, mark: Act["marks"][number], age: number, hit: number,
    parts: ResolutionParts, draw: ResolutionDrawer) {
  const { a, b } = parts;
  const source = act.lifeOrigin, target = mark.position;
  const gain = mark.effect === "restore";
  const { core, edge, aura } = gain ? silver : violet;
  const size = mark.width;
  const travel = Math.min(440, hit - 32);
  const t = (age - hit + travel) / travel;
  if (source && t > -.2 && t < 1.4) {
    const power = Math.sin(Math.PI * clamp((t + .2) / 1.26));
    if (act.marks[0] === mark) {
      draw.glow(source, size * 1.15, aura, .68 * power);
      draw.glow(source, size * .58, core, .58 * power);
    }
    for (let j = 0; j < 3; j++) {
      let started = false;
      for (let i = 0; i <= 20; i++) {
        const q = t - i * .016 - j * .025;
        if (q < 0) break;
        if (q > 1) continue;
        lifePoint(a, source, target, q, tau * j / 3, act.scale);
        const weight = (1 - i / 21) * (1 - ease((t - 1) / .36));
        if (!started) draw.glow(a, size * (j ? .22 : .38), core, weight);
        else {
          draw.beam(b, a, size * .071 * weight, aura, .24 * weight);
          draw.beam(b, a, size * .036 * weight, edge, .81 * weight);
          draw.beam(b, a, size * .013 * weight, core, 1.12 * weight);
        }
        b.copy(a);
        started = true;
      }
    }
  }
  // Non-spatial sources such as emblems have no launch point. Keep the
  // same contact animation anchored on the actual life total.
  const k = clamp((age - hit + 36) / 605);
  if (!k || k >= 1) return;
  const pulse = Math.sin(Math.PI * Math.sqrt(k));
  const radius = size * (gain ? .36 + .51 * ease(k) : .82 - .51 * ease(k));
  draw.glow(target, size * 1.8, aura, .68 * pulse);
  draw.glow(target, size * .8, core, .39 * pulse);
  for (let i = 0; i < 12; i++) {
    const theta = tau * i / 12 + (gain ? 1 : -1) * k * .42;
    a.copy(target);
    a.x += radius * Math.cos(theta);
    a.z += radius * .72 * Math.sin(theta);
    a.y += size * (gain ? .18 + k * .57 : .34 * (1 - k));
    draw.glow(a, size * .33, edge, .78 * pulse, .14, theta);
    if (i % 2 === 0) {
      draw.glow(a, size * .29, core, .98 * pulse, .12, theta + Math.PI / 2);
      b.copy(a);
      b.y += size * (gain ? -.28 : .17) * pulse;
      draw.beam(a, b, size * .014 * pulse, edge, .68 * pulse);
    }
  }
}
