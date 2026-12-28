import type { Act } from "../motion/useResolution";
import { damageHoldMs, energyPoint, pilePoint, smoothUnit } from "../motion/wipePaths";
import type { ResolutionDrawer, ResolutionParts } from "./resolutionDraw";

// A damage death retains the spell color through the last ember.
// Direct destruction and exile each have their own destination light.
const exile = { hot: "#ffffff", light: "#f6fdff", haze: "#afdfff" };
const grave = { hot: "#f8dfff", light: "#c283ff", haze: "#7217ec" };

// Draw into the resolution's bounded instanced batches. Every receipt
// contributes light to its own owner's well, even the face on top.
export function drawWipeTrails(act: Act, age: number, parts: ResolutionParts, draw: ResolutionDrawer, canvas: HTMLCanvasElement) {
  const { groups, byRef } = act.routes;
  if (!groups.length) return;
  const { a, b } = parts;
  let phase = "hold";
  for (const group of groups) {
    const { hot, light, haze } = group.exile ? exile : group.damage ? act.palette : grave;
    const { width, merge, land } = group;
    const radius = width * Math.min(.93, .54 + Math.sqrt(group.count) * .14);
    if (age >= land) act.reveal(group.key);
    if (age < merge - 160 || age > land + 125) continue;
    phase = age < merge ? "gather" : age < land ? "travel" : "land";
    const power = smoothUnit((age - merge + 160) / 160) * (1 - smoothUnit((age - land) / 125));
    const t = pilePoint(a, group, age);
    const size = radius * (1 + .18 * Math.cos(t * Math.PI * 2)) * Math.sqrt(power);
    draw.glow(a, size * 2.2, haze, power * .74);
    draw.glow(a, size, light, power);
    draw.glow(a, size * .54, hot, power);
    for (let j = 1; j <= 12 && age - 10 * (j - 1) > merge; j++) {
      const fade = (1 - j / 13) * power;
      pilePoint(b, group, age - j * 10);
      draw.beam(a, b, size * .16 * fade, haze, .47 * fade);
      draw.beam(a, b, size * .077 * fade, j < 3 ? hot : light, .87 * fade);
      draw.glow(b, size * .65 * fade, haze, .41 * fade);
      a.copy(b);
    }
  }
  for (const mark of act.marks) {
    const group = byRef.get(mark.ref);
    if (!group || age > group.merge) continue;
    const hit = act.impact + mark.delay;
    if (age < hit) continue;
    const start = hit + (mark.amount && !group.exile ? damageHoldMs : 0);
    if (age < start) {
      if (phase === "hold") phase = "damage";
      continue;
    }
    if (phase === "hold" || phase === "damage") phase = "gather";
    // A lone departure forms the pile-bound orb directly at its old slot.
    if (group.count === 1) continue;
    const strength = energyPoint(a, mark.position, group, start, age);
    if (!strength) continue;
    const { hot, light, haze } = group.exile ? exile : mark.amount ? act.palette : grave;
    const orb = mark.width * Math.sqrt(strength);
    draw.glow(a, orb * 1.22, haze, .85 * strength);
    draw.glow(a, orb * .51, light, strength);
    draw.glow(a, orb * .23, hot, strength);
    if (a.equals(mark.position)) continue;
    for (let j = 1; j <= 7; j++) {
      const weight = (1 - j / 8) * strength;
      energyPoint(b, mark.position, group, start, age - j * 13);
      draw.beam(a, b, mark.width * .048 * weight, j < 2 ? hot : light, weight);
      draw.beam(a, b, mark.width * .112 * weight, haze, .64 * weight);
      a.copy(b);
    }
  }
  if (groups.every(group => act.landed.has(group.key))) phase = "land";
  if (canvas.dataset.wipePhase !== phase) canvas.dataset.wipePhase = phase;
}
