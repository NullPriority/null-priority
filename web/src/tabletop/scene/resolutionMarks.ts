import type { Vector3 } from "three";
import { pacing } from "../motion/effectLibrary.ts";
import type { Act } from "../motion/useResolution.ts";
import { clamp, ease as soft } from "./atlas/motionMath.ts";
import { spellApproach } from "./ResolutionCards.tsx";
import { pitch } from "./boardLayout.ts";
import {
  RESOLUTION_TAU as tau,
  resolutionNoise as noise,
  type ResolutionDrawer,
  type ResolutionParts,
} from "./resolutionDraw.ts";

export function drawSpellChargeAndDeparture(
  act: Act,
  age: number,
  parts: ResolutionParts,
  draw: ResolutionDrawer,
  canvas: HTMLCanvasElement,
) {
  const { a, tmp } = parts;
  const { glow, ring } = draw;
  const { focus, plan, nonce, palette, scale: u, impact } = act;
  const { light, haze } = palette;

  const charging = soft((age - 145) / 207) * (1 - soft((age - (act.wave ? 427 : 710)) / 215));
  if (act.hero && charging > 0) {
    const approach = spellApproach(act, age);
    const centre = tmp.copy(act.source).lerp(focus, approach);
    centre.y += u * (0.53 * Math.sin(Math.PI * approach) + 0.022 * Math.sin(Math.max(0, age - 390) * 0.006));
    const quantity = plan.family === "fizzle" ? 5 : 18;
    for (let i = 0; i < quantity; i++) {
      const angle = (i * tau) / quantity + age * 0.004;
      const mag = 0.76 + 0.25 * noise(i);
      a.set(
        centre.x + Math.cos(angle) * u * mag,
        centre.y + u * (0.18 + 0.39 * Math.sin(angle + age * 0.006)),
        centre.z + u * 1.26 * mag * Math.sin(angle),
      );
      glow(a, u * (0.078 + 0.17 * noise(i + nonce)) * charging, i % 2 ? light : haze, 0.95, 0.51, angle);
    }
    glow(centre, u * 2.3, haze, charging * 0.18);
    if (!act.wave) ring(centre, -0.06 * u, u * (0.68 + 0.12 * charging), 1.31, 0.98 * charging, true);
  }
  if (plan.family === "damage") {
    const phase = age < pacing.gather ? "charging" : age < impact ? "flight" : "afterglow";
    if (canvas.dataset.spellStrike !== phase) canvas.dataset.spellStrike = phase;
  }
  const departing = act.hero ? soft((age - pacing.release) / 409) : 0;
  if (act.hero && departing > 0 && departing < 1 && plan.family !== "fizzle") {
    const e = act.hero.end;
    for (let i = 0; i < 12; i++) {
      const t = clamp(departing - i * 0.027);
      a.copy(focus).lerp(e, t);
      a.y += u * 0.4 * Math.sin(Math.PI * t);
      glow(a, u * 0.54 * (1 - i / 14), i % 3 ? haze : light, 0.62 * (1 - i / 12));
    }
  }
}

export function drawPulseAndBlast(act: Act, age: number, parts: ResolutionParts, draw: ResolutionDrawer) {
  const { a, b } = parts;
  const { beam, glow, ring } = draw;
  const { focus, plan, nonce, palette, scale: u, impact } = act;
  const { hot, light, haze } = palette;

  if (plan.family === "pulse" && age < impact) {
    const k = age / impact;
    const power = Math.sin(Math.PI * k);
    glow(focus, u * (1 + k), haze, 0.68 * power);
    ring(focus, 0.05 * u, u * (0.2 + 0.96 * k), 1, power);
  }
  if (plan.family === "blast" && age > impact - 105 && age < impact + 355) {
    const k = clamp((age - impact + 105) / 460);
    const power = Math.sin(Math.PI * k);
    for (let i = 0; i < 37; i++) {
      const angle = (i * tau) / 37 + noise(i + nonce) * 0.22;
      const travel = (0.64 + noise(i) * 0.72) * u * (0.46 + 2.8 * k);
      a.set(
        focus.x + Math.cos(angle) * travel,
        5 + 0.28 * u * power * noise(i * 17),
        focus.z + Math.sin(angle) * travel,
      );
      b.copy(a).lerp(focus, 0.17 * (1 - k));
      beam(a, b, u * 0.016 * power, i % 4 ? light : hot, 0.65 * power);
      glow(a, u * 0.24 * power, i % 4 ? haze : hot, power * 0.79);
    }
  }
}

export function drawMarkEffects(
  act: Act,
  age: number,
  parts: ResolutionParts,
  draw: ResolutionDrawer,
  touched: Set<string>,
  canvas: HTMLCanvasElement,
) {
  const { a, b, tmp, trace } = parts;
  const { beam, glow, fragment, line, ring } = draw;
  const { focus, marks, plan, nonce, palette, scale: u, impact, wave: wide } = act;
  if (plan.combat) return; // The contact rig supplies impact. The intact face travels to its well.
  const { hot, light, haze, form } = palette;

  for (const [j, m] of marks.entries()) {
    if (j >= pacing.maxRows && m.kind === "card") continue;
    const hit = impact + m.delay;
    const t = clamp((age - hit + 349) / 349);
    const effect = m.effect;
    const isDamage = effect === "damage" || Boolean(m.amount);
    const origin = focus;
    const target = m.position;
    const size = m.width;
    const radius = Math.min(0.98, Math.max(0.5, size / u));
    if (plan.family === "pulse") {
      // Broad, curved fronts share a launch and a contact frame regardless
      // of seating distance. Only confirmed recipients get a contact.
      const dx = target.x - origin.x, dz = target.z - origin.z;
      const bearing = Math.atan2(dz, dx);
      for (let arc = 0; arc < 2; arc++) {
        const k = (age - arc * 59) / impact;
        if (k < 0 || k > 1.1) continue;
        const strength = Math.sin(Math.PI * k / 1.1) * (arc ? 0.52 : 1);
        const reach = Math.hypot(dx, dz) * k;
        for (let i = 0; i <= 38; i++) {
          const side = (i - 19) / 19;
          const angle = bearing + side * (0.76 - 0.48 * k);
          const gain = strength * (1 - side * side);
          a.set(
            origin.x + reach * Math.cos(angle),
            origin.y + (target.y - origin.y) * k + u * strength * (0.24 + 0.06 * Math.sin(14 * side + age * 0.021)),
            origin.z + reach * Math.sin(angle),
          );
          if (i) line(b, a, gain * 0.74, gain);
          if (i % 3 === 1) glow(a, u * (0.3 + 0.35 * gain), haze, gain * 0.67);
          b.copy(a);
        }
      }
    }
    if (plan.family === "drain") {
      // A contracting violet halo sheds three curling threads. No damage
      // contact, avatar recoil or hit sound is dispatched for life loss.
      const k = clamp((age - hit + 95) / 710);
      const power = Math.sin(Math.PI * k);
      ring(target, 0.08 * size, size * (0.63 - 0.5 * k), 1, power * 0.88, true);
      glow(target, size * 1.42, haze, power * 0.48);
      for (let strand = 0; strand < 3; strand++) {
        const lead = clamp(1.35 * k - strand * 0.082);
        const phase = strand * tau / 3 + j;
        for (let i = 0; i <= 20; i++) {
          const q = clamp(lead - i * 0.018);
          const r = u * (0.12 + 0.33 * Math.sin(Math.PI * q)) * (1 - q);
          const theta = phase + 9 * q + age * 0.005;
          a.copy(target).lerp(origin, q);
          a.x += r * Math.cos(theta);
          a.y += u * 0.78 * Math.sin(Math.PI * q) + r * Math.sin(theta);
          a.z += r * Math.sin(theta + 0.6);
          const gain = power * (1 - i / 20) * (1 - soft((q - 0.74) / 0.26));
          if (!i) glow(a, u * 0.37, light, gain);
          else if (q > 0) line(b, a, 0.43 * gain, 0.73 * gain);
          b.copy(a);
        }
      }
      continue;
    }
    const shot = act.hero && j < pacing.maxRays && !wide && age >= hit - 349 && age < hit + 240;
    if (shot) {
      // Keep the arrival bright, then expose the figure's actual recoil.
      const figure = m.kind === "seat";
      const fade = 1 - soft((age - hit) / (figure ? 142 : 238));
      const hotPoint = clamp(t * t * 1.1);
      const chaos = nonce + j * 31 + Math.floor(age / 48) * 7;
      const flame = form === "flame",
        ice = form === "ice",
        lightning = form === "arc";
      const vortex = form === "void";
      const last = trace.length - 1;
      for (let i = 0; i <= last; i++) {
        const s = i / last,
          h = Math.sin(s * Math.PI);
        const p = trace[i];
        p.copy(origin).lerp(target, s);
        const swing = flame ? 0.33 : vortex ? 0.56 : 0.24;
        p.y += u * h * (0.41 + Math.cos(s * 13) * 0.045);
        p.z += u * h * (swing * Math.sin(4 * s + 0.41 * j) + 0.033 * Math.cos(28 * s - age * 0.024));
        if (lightning || ice) {
          p.z += h * u * (noise(chaos + i) - 0.5) * (lightning ? 0.34 : 0.146);
          p.y += h * u * (noise(chaos + i * 7) - 0.5) * 0.23;
        }
        const trail = hotPoint - s;
        if (i === 0 || trail < 0) continue;
        const power = fade * radius * (lightning ? 0.85 : clamp(1.07 - trail * 1.21)) * (figure ? 1 - 0.46 * soft((s - 0.91) / 0.09) : 1);
        line(trace[i - 1], p, power * (flame ? 1.52 : 0.84), power * 0.74);
        if (flame && trail < 0.48) {
          const theta = s * 47 - age * 0.023;
          a.copy(p);
          b.copy(trace[i - 1]);
          a.z += Math.cos(theta) * u * 0.11 * power;
          a.y += Math.sin(theta) * u * 0.11 * power;
          b.z += Math.cos(theta - 1.24) * u * 0.11 * power;
          b.y += Math.sin(theta - 1.24) * u * 0.11 * power;
          beam(a, b, u * 0.058 * power, haze, power);
          glow(a, u * 0.31 * power, haze, power * 0.82);
        }
        if (flame || vortex || ice) {
          const swirl = s * 21 - age * 0.019;
          a.copy(p);
          a.z += u * power * (0.13 * Math.sin(swirl));
          a.y += u * power * (0.13 * Math.cos(swirl));
          if (i > 1) beam(tmp, a, power * u * 0.026, light, power * 0.68);
          tmp.copy(a);
          glow(p, u * power * 0.62, haze, 0.51);
          if (ice && i % 2 === 0) fragment(a, 0.025 * u * power, light, swirl, 2.7);
        }
        if (lightning && i % 5 === 1) {
          b.copy(p);
          b.x += u * 0.25 * (noise(chaos + i) - 0.85);
          b.z += u * (noise(i + 21) - 0.5) * 1.06;
          line(p, b, 0.5 * power, 0.73 * power);
        }
      }
      const head = trace[Math.floor(hotPoint * last)];
      const core = u * fade * (figure ? 1 - 0.72 * soft((t - 0.90) / 0.1) : 1);
      glow(head, 0.81 * core, haze, 1.12);
      glow(head, 0.43 * core, light, 1.23);
      glow(head, 0.18 * core, hot, 1.41);
      if (flame || ice) {
        for (let i = 0; i < 17; i++) {
          const from = trace[Math.floor(Math.max(0, hotPoint - 0.28 * noise(i * 2)) * last)];
          a.copy(from);
          a.y += u * 0.44 * (noise(chaos + i) - 0.5);
          a.z += u * 0.33 * (noise(i * 13) - 0.5);
          b.copy(a).lerp(head, 0.1);
          beam(a, b, 0.011 * u * fade, hot, 0.87);
        }
      }
    }
    if (age < hit) continue;
    if (!touched.has(m.ref)) {
      touched.add(m.ref);
      if (isDamage && m.kind === "seat") {
        canvas.dispatchEvent(
          new CustomEvent("meridian-effect-contact", {
            bubbles: true,
            detail: { seat: m.ref, revision: act.nonce, direction: Math.sign(target.x - origin.x) },
          }),
        );
      }
    }
    const gathering = act.routes.byRef.has(m.ref);
    const k = clamp((age - hit) / (gathering ? 244 : 650)),
      pulse = Math.sin(Math.PI * Math.sqrt(k)),
      fade = (1 - k) ** 1.4;
    const portal = effect === "exile";
    if (k < 1) {
      if (m.kind === "seat") {
        // A hard white core would conceal the expression for the entire recoil.
        // Put the afterglow on the far side of the head. Its silhouette masks
        // the core and only the warm rim reaches the viewer.
        a.copy(target);
        a.y -= size * 0.44 * Math.cos(pitch);
        a.z -= size * 0.44 * Math.sin(pitch);
        glow(a, size * (1.16 + 0.74 * pulse), haze, 0.78 * fade);
      } else {
        const gain = wide ? portal ? 0.28 : isDamage ? 0.72 : 0.47 : 1;
        const footprint = gathering ? size * (1 - soft(k)) : size;
        glow(target, footprint * (1.16 + 0.89 * pulse), haze, 0.79 * gain * fade);
        glow(target, footprint * (0.41 + 0.8 * pulse), light, 0.56 * gain * fade);
      }
      // Each outcome has a silhouette as well as a tint. All line work
      // shares the existing bounded batch, including during a large wipe.
      if (wide && portal) {
        // Draw the light up from the exact footprint. A few fine threads
        // share a narrow shaft; no circles extending onto the next card.
        const rise = soft(k * 1.66);
        const collapse = 1 - soft(k * 1.75);
        const halfWidth = (m.tapped ? m.depth * Math.cos(pitch) : size) * 0.42;
        for (let strand = 0; strand < 5; strand++) {
          const position = (strand - 2) / 2;
          const h = size * (0.30 + 0.94 * rise) * (0.57 + 0.43 * noise(nonce + j * 17 + strand));
          const offset = position * halfWidth * collapse;
          const z = target.z + 0.14 * size * Math.sin(j * 7 + strand);
          a.set(target.x + offset, target.y + 0.04 * size, z);
          b.set(target.x + offset * 0.62 + 0.12 * size * rise, target.y + h, z - 0.24 * size * rise);
          const weight = pulse * fade;
          beam(a, b, size * (strand === 2 ? 0.024 : 0.009) * weight, strand === 2 ? hot : light, 0.9 * weight);
          glow(b, size * 0.16 * pulse, light, 0.63 * fade, 0.32, Math.PI / 2);
        }
        glow(target, size * 1.3 * pulse, haze, 0.46 * fade, 0.28, Math.PI / 2);
      } else if (wide && effect === "destroy" && !isDamage) {
        // Unequal short spurs let the slab break where the crack lands.
        for (let i = 0; i < 4; i++) {
          const angle = 0.87 + 0.5 * Math.PI * i + 0.32 * noise(j * 61 + i);
          const reach = size * (0.48 + 0.51 * noise(nonce + j * 9 + i)) * soft(k * 5);
          a.set(target.x, target.y, target.z);
          b.set(target.x + reach * Math.cos(angle), target.y + 0.018 * size, target.z + reach * Math.sin(angle));
          beam(a, b, size * 0.023 * fade, i % 2 ? light : hot, 0.82 * fade);
        }
      } else if (effect === "counter" && k < 0.8) {
        for (const side of [-1, 1]) {
          const sweep = soft(k * 7);
          const pt = (v: Vector3, q: number) => v.set(target.x + size * q, target.y + size * 0.21, target.z + side * q * size * 1.28);
          pt(a, -0.73);
          pt(b, -0.73 + sweep * 1.46);
          line(a, b, 0.72 * fade, fade);
          glow(b, size * 0.44, light, fade);
        }
      } else if (effect === "destroy" && !wide) {
        for (let i = 0; i < 7; i++) {
          const angle = tau * i / 7 + nonce;
          a.copy(target);
          for (let q = 1; q <= 5; q++) {
            const theta = angle + 0.28 * (noise(i * 13 + q + nonce) - 0.5);
            const distance = size * 0.30 * q * soft(k * 6);
            b.set(target.x + Math.cos(theta) * distance, target.y + size * 0.09, target.z + Math.sin(theta) * distance);
            beam(a, b, size * 0.034 * fade * (1 - q / 7), q % 2 ? light : hot, fade);
            a.copy(b);
          }
        }
      } else if (portal && !wide) {
        for (const side of [-1, 1]) {
          for (let i = 0; i <= 34; i++) {
            const f = i / 34, theta = side * Math.PI * 0.5 + f * 6.27 + k * 6.8;
            const r = size * (1.17 - 0.96 * f) * (1 - 0.92 * k * k);
            b.set(target.x + Math.cos(theta) * r, target.y + size * (0.14 + f * 0.57) * pulse, target.z + Math.sin(theta) * r);
            if (i) beam(a, b, size * (0.012 + 0.028 * f) * fade, i % 3 ? light : hot, fade);
            a.copy(b);
          }
        }
      } else if (effect === "restore" || effect === "enhance") {
        for (let i = 0; i < 7; i++) {
          const theta = tau * i / 7 + k * 0.87;
          const r = size * (0.47 + 0.27 * pulse);
          a.set(target.x + r * Math.cos(theta), target.y + size * (0.12 + k * 1.39), target.z + r * Math.sin(theta) - size * 0.51 * k);
          glow(a, size * 0.42 * pulse, light, fade, 0.16);
          glow(a, size * 0.76 * pulse, hot, fade, 0.074, Math.PI / 2);
          b.copy(a);
          b.y -= size * 0.38 * pulse;
          b.z += size * 0.18 * pulse;
          beam(a, b, size * 0.018 * fade, light, fade * 0.67);
        }
      }
      if ((effect === "destroy" && !wide) || effect === "counter") {
        for (let idx = 0; idx < 6; idx++) {
          const ray = (tau * idx) / 6 + nonce;
          a.copy(target);
          b.set(
            target.x + Math.cos(ray) * size * pulse,
            target.y + size * 0.37 * pulse,
            target.z + Math.sin(ray) * size * pulse,
          );
          beam(a, b, size * 0.021 * fade, light, fade);
        }
      }
      if ((portal && !wide) || effect === "restore" || effect === "enhance") {
        const r = size * (portal ? 0.91 * (1 - k ** 2) : 0.47 + k * 0.51);
        if (m.kind === "card") {
          // The outer trace lies on the same XZ plane as the resting slab.
          const rx = m.tapped ? m.depth * Math.cos(pitch) : m.width;
          const rz = m.tapped ? m.width / Math.cos(pitch) : m.depth;
          const extent = r * rx / Math.max(1, size);
          const ratio = rz / Math.max(1, rx);
          ring(target, 0.28 - target.y, extent, ratio, fade * 1.8, true);
          ring(target, 0.36 - target.y, extent * 0.88, ratio, fade);
        } else {
          ring(target, 16, r, 1.23, fade * 1.8, true);
          ring(target, 9, r * 0.88, 1.27, fade);
        }
      }
      const amount = wide ? Math.min(portal ? 5 : 16, Math.floor(208 / Math.max(1, marks.length))) : 22;
      for (let i = 0; i < amount; i++) {
        const angle = tau * (i / amount) + nonce * 0.43;
        const launch = m.kind === "seat" ? 0.22 + 0.82 * Math.sqrt(k) : Math.sqrt(k);
        const drift = (0.68 + noise(i + j) * 0.72) * size * (portal ? (wide ? 0.35 : 1) * (1 - k) : launch);
        const rotation = angle + (portal ? 3.53 * k : 0.32 * k);
        a.set(
          target.x + drift * Math.cos(rotation),
          target.y + size * pulse * (0.17 + 0.43 * noise(i + nonce)),
          target.z + drift * Math.sin(rotation),
        );
        b.copy(a).lerp(target, 0.21 * fade);
        if (i % 3 === 0 || portal) glow(a, size * 0.25 * fade, i % 2 ? haze : light, 0.71);
        if (effect === "destroy" || effect === "counter" || form === "ice") {
          fragment(a, 0.068 * size * fade, i % 3 ? light : haze, angle + 6 * k, form === "ice" ? 2.5 : 1.47);
        } else {
          beam(a, b, 0.017 * size * fade, i % 3 ? light : hot, fade);
        }
      }
    }
    if (m.picture && !gathering && age >= hit + 244 && age < hit + 703) {
      const q = soft((age - hit - 244) / 459);
      a.copy(target).lerp(m.picture.end, q);
      a.y += u * 0.4 * Math.sin(Math.PI * q);
      const dim = 1 - soft((q - 0.68) / 0.32);
      glow(a, u * 0.23, haze, 0.46 * dim);
      glow(a, u * 0.075, light, 0.87 * dim);
      b.copy(target).lerp(m.picture.end, Math.max(0, q - 0.082));
      b.y += u * 0.4 * Math.sin(Math.PI * Math.max(0, q - 0.082));
      beam(a, b, u * 0.019, light, dim);
    }
  }
}

export function drawFallbackOutcome(act: Act, age: number, parts: ResolutionParts, draw: ResolutionDrawer) {
  const { a } = parts;
  const { glow, fragment } = draw;
  const { focus, marks, plan, palette, scale: u } = act;
  const { light, haze } = palette;
  if (!act.hero || marks.length || (plan.family !== "counter" && plan.family !== "fizzle")) return;
  const k = clamp((age - pacing.impact) / 490);
  if (k <= 0 || k >= 1) return;
  const v = 1 - k;
  glow(focus, u * 2, haze, v);
  for (let i = 0; i < 22; i++) {
    const theta = (i * tau) / 22 + k;
    const r = u * (plan.family === "counter" ? Math.sqrt(k) : 1 - k);
    a.set(focus.x + r * Math.cos(theta), focus.y + u * 0.19, focus.z + r * Math.sin(theta));
    if (plan.family === "fizzle") {
      a.y += u * (0.4 * k + 0.3 * noise(i));
      a.z -= u * 0.24 * k;
      glow(a, u * 0.13 * v, i % 3 ? haze : light, v);
    } else {
      fragment(a, 0.039 * u * v, light, theta + 6 * k, 1.8);
    }
  }
}
