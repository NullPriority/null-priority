import { useMemo, useRef, useLayoutEffect } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import {
  AdditiveBlending,
  Color,
  InstancedMesh,
  Object3D,
  Vector3,
  MeshBasicMaterial,
  PlaneGeometry,
  ShaderMaterial,
} from "three";
import { contactArrival, contactLength, contactRecoil } from "../motion/contactPose";
import { clashKick, clashPose } from "../motion/combatClash";
import { pacing } from "../motion/effectLibrary";
import type { Act } from "../motion/useResolution";
import { fracturePaths } from "./fracturePaths";
import { SweepFront } from "./SweepFront";
import { ResolutionCards, spellApproach, type Leases } from "./ResolutionCards";
import { pitch, sceneArtworkKey } from "./boardLayout";
import { streakFragment, streakVertex } from "./arrivalShaders";

const tau = Math.PI * 2;
const noise = (i: number) => {
  const n = Math.sin(i * 13.782 + 9.71) * 43900.21;
  return n - Math.floor(n);
};
const clamp = (v: number) => Math.max(0, Math.min(1, v));
const soft = (t: number) => clamp(t) ** 2 * (3 - 2 * clamp(t));
const inert = () => {};
const budget = 1100;
export function ResolutionEffects({ acts, textures, cards }: { acts: Act[]; textures: Leases; cards: Map<string, Object3D> }) {
  return (
    <>
      {acts.map((a) => (
        <Choreography key={a.plan.key} act={a} textures={textures} cards={cards} />
      ))}
    </>
  );
}
function Choreography({ act, textures, cards }: { act: Act; textures: Leases; cards: Map<string, Object3D> }) {
  const { gl, invalidate } = useThree(),
    canvas = gl.domElement;
  const world = canvas.ownerDocument.defaultView!;
  const clock = useRef({ time: 0, previous: -1, done: false });
  const elapsed = () => clock.current.time;
  const marker = (phase: "start" | "impact" | "cancel") =>
    canvas.dispatchEvent(new CustomEvent("meridian-resolution-marker", { detail: { key: act.plan.key, phase } }));
  const clash = act.clash;
  const clashMarker = (phase: "start" | "impact" | "cancel") => {
    if (!clash) return;
    canvas.dispatchEvent(new CustomEvent("meridian-resolution-marker",
      { detail: { key: "clash-" + clash.event, phase } }));
  };
  const posed = useRef<Object3D[]>([]);
  function resetClash() {
    for (const card of posed.current) {
      card.rotation.set(0, 0, 0);
      card.position.set(0, 0, 0);
      card.scale.setScalar(1);
    }
    posed.current = [];
  }
  useFrame(() => {
    if (!clash) return;
    resetClash();
    const age = elapsed();
    if (age >= contactLength) return;
    const attacker = cards.get(clash.attacker);
    const blocker = cards.get(clash.blocker);
    if (attacker) {
      const pose = clashPose(clash, age);
      const [x, y, z] = clash.from;
      attacker.position.set(pose.point[0] - x, pose.point[1] - y, pose.point[2] - z);
      attacker.rotation.set(0, pose.yaw, pose.bank);
      attacker.scale.set(pose.compression, 1, pose.compression);
      posed.current.push(attacker);
    }
    if (blocker && age >= contactArrival) {
      const force = contactRecoil(age), kick = clashKick(clash, force);
      blocker.position.set(kick.x, 0, kick.z);
      blocker.rotation.set(.125 * force, 0, kick.roll);
      posed.current.push(blocker);
    }
  });
  // All pieces use the same presented frame. A cold shader or a busy browser
  // should not consume the entire lift or skip the moment the front arrives.
  useFrame(() => {
    const now = world.performance.now(),
      step = clock.current;
    if (step.done) return;
    const print = sceneArtworkKey(act.hero?.image.card);
    const lease = print ? textures.get(print) : undefined;
    if (print && !lease?.texture && !lease?.failed && step.time === 0 && now < act.deadline - 5750) {
      step.previous = now;
      invalidate();
      return;
    }
    const before = step.time;
    if (step.previous >= 0) step.time += Math.min(58, Math.max(0, now - step.previous)) * (act.plan.copy ? pacing.copySpeed : 1);
    step.previous = now;
    if (clash && before < contactArrival && step.time >= contactArrival) {
      step.time = contactArrival;
      const { from, target, event, width, attacker, blocker } = clash;
      clashMarker("impact");
      canvas.dispatchEvent(new CustomEvent("meridian-impact-sparks", { detail: {
        key: "clash-" + event, id: event, source: attacker, ref: blocker, point: target, width,
        angle: Math.atan2(target[2] - from[2], target[0] - from[0]),
      }}));
    }
    if (before < act.impact && step.time >= act.impact) marker("impact");
    if (step.time >= act.duration) {
      step.done = true;
      world.queueMicrotask(act.finish);
    }
  }, -1);
  const tubes = useRef<InstancedMesh>(null),
    glows = useRef<InstancedMesh>(null),
    dust = useRef<InstancedMesh>(null);
  const { focus, marks, plan, nonce, palette, scale: u } = act;
  const { hot, light, haze, form } = palette;
  const faults = useMemo(() => fracturePaths(act), [act]);
  const parts = useMemo(
    () => ({
      object: new Object3D(),
      a: new Vector3(),
      b: new Vector3(),
      tmp: new Vector3(),
      d: new Vector3(),
      up: new Vector3(0, 1, 0),
      trace: Array.from({ length: 39 }, () => new Vector3()),
      color: new Color(),
      fade: { fade: { value: 1 } },
    }),
    [],
  );
  const touched = useRef(new Set<string>());
  const jolt = useRef<Animation | undefined>(undefined);
  useLayoutEffect(() => {
    marker("start");
    clashMarker("start");
    canvas.dataset.resolution = plan.family;
    if(act.sourceWidth)canvas.dataset.heroPickup="tableau";
    if(plan.copy)canvas.dataset.copyCue=plan.sourceRef;
    canvas.dataset.skin = form;
    if (plan.family === "pulse" || plan.family === "drain") canvas.dataset.opponentEffect = plan.family;
    if (act.wave) {
      canvas.dataset.sweepSize = String(plan.total);
      canvas.dataset.sweepSlots = String(marks.length);
    }
    invalidate();
    return () => {
      marker("cancel");
      clashMarker("cancel");
      resetClash();
      jolt.current?.cancel();
      if (canvas.dataset.opponentEffect === plan.family) delete canvas.dataset.opponentEffect;
      if (canvas.dataset.resolution === plan.family) {
        delete canvas.dataset.resolution;
        delete canvas.dataset.heroPickup;
        delete canvas.dataset.copyCue;
        delete canvas.dataset.skin;
        delete canvas.dataset.spellStrike;
        delete canvas.dataset.sweepSize;
        delete canvas.dataset.sweepSlots;
      }
      invalidate();
    };
  }, [canvas, plan, form, invalidate]);
  useFrame(() => {
    const rays = tubes.current,
      halos = glows.current,
      stones = dust.current;
    if (!rays || !halos || !stones) return;
    const age = elapsed(),
      { object, a, b, d, up, color, trace, tmp } = parts;
    let n = 0,
      l = 0,
      r = 0;
    function beam(from: Vector3, to: Vector3, rad: number, tint: string, gain: number) {
      if (n >= budget || rad < 0.025 || gain < 0.002) return;
      d.subVectors(to, from);
      object.scale.set(rad, d.length() + 0.64 * rad, rad);
      object.position.copy(from).lerp(to, 0.5);
      object.quaternion.setFromUnitVectors(up, d.normalize());
      object.updateMatrix();
      rays!.setMatrixAt(n, object.matrix);
      rays!.setColorAt(n++, color.set(tint).multiplyScalar(gain));
    }
    function glow(p: Vector3, size: number, tint: string, power = 1, aspect = 1, theta = 0) {
      if (l >= 260 || size <= 0.08 || power <= 0.003) return;
      object.position.copy(p);
      object.rotation.set(pitch - Math.PI / 2, 0, theta);
      object.scale.set(size, size * aspect, 1);
      object.updateMatrix();
      halos!.setMatrixAt(l, object.matrix);
      halos!.setColorAt(l++, color.set(tint).multiplyScalar(power * 0.63));
    }
    function fragment(p: Vector3, size: number, tint: string, rotation: number, length: number) {
      if (r >= 208 || size <= 0.04) return;
      object.position.copy(p);
      object.rotation.set(rotation * 0.7, rotation, -rotation * 0.32);
      object.scale.set(size, size * length, size * 0.58);
      object.updateMatrix();
      stones!.setMatrixAt(r, object.matrix);
      stones!.setColorAt(r++, color.set(tint));
    }
    function line(v: Vector3, w: Vector3, f: number, energy: number) {
      beam(v, w, u * 0.105 * f, haze, 0.115 * energy);
      beam(v, w, u * 0.042 * f, light, 0.57 * energy);
      beam(v, w, u * 0.012 * f, hot, 1.42 * energy);
    }
    function ring(c: Vector3, h: number, rad: number, zRatio: number, alpha: number, broken = false) {
      const segments = 36;
      for (let k = 0; k < segments; k++) {
        if (broken && k % 6 === 5) continue;
        const theta = (tau * k) / segments + age * 0.003;
        a.set(c.x + rad * Math.cos(theta), c.y + h, c.z + rad * zRatio * Math.sin(theta));
        b.set(
          c.x + rad * Math.cos(theta + tau / segments),
          c.y + h,
          c.z + rad * zRatio * Math.sin(theta + tau / segments),
        );
        beam(a, b, 0.011 * u * alpha, light, alpha);
      }
    }
    const impact = act.impact;
    const charging = soft((age - 145) / 207) * (1 - soft((age - (act.wave ? 427 : 710)) / 215));
    if (act.hero && charging > 0) {
      const approach = spellApproach(act, age);
      const centre = tmp.copy(act.source).lerp(focus, approach);
      centre.y += u * (.53 * Math.sin(Math.PI * approach) + .022 * Math.sin(Math.max(0, age - 390) * .006));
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
      glow(centre, u * 2.3, haze, charging * .18);
      if (!act.wave) ring(centre, -0.06 * u, u * (0.68 + 0.12 * charging), 1.31, 0.98 * charging, true);
    }
    if (plan.family === "damage") {
      const phase=age < pacing.gather ? "charging" : age < impact ? "flight" : "afterglow";
      if(canvas.dataset.spellStrike!==phase)canvas.dataset.spellStrike=phase;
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
    const wide = act.wave;
    if (
      plan.family === "sweep" &&
      age >= impact + 90 &&
      !jolt.current &&
      marks.length >= 3 &&
      world.matchMedia("(prefers-reduced-motion: no-preference)").matches
    ) {
      // Only the fracture of a mass destruction can move the tabletop.
      // The rail, input controls, and text anchors never move.
      const weight = Math.min(5.5, act.size.height * 0.0031);
      const kick = (dx: number, dy: number) => ({
        transform: "translate(" + dx * weight + "px," + dy * weight + "px) scale(1.008)",
      });
      jolt.current = canvas.animate(
        [
          { transform: "none" },
          kick(-0.48, 1),
          kick(0.72, -0.62),
          kick(-0.5, 0.33),
          kick(0.25, -0.12),
          { transform: "none" },
        ],
        { duration: 235, easing: "ease-out" },
      );
    }
    if (faults.length && age > impact) {
      for (const cut of faults) {
        const since = age - impact - cut.start;
        if (since < 0 || since >= 445) continue;
        const fade = 1 - soft(since / 445);
        const thickness = cut.width * (.24 + .76 * fade);
        b.copy(cut.from).lerp(cut.to, Math.min(1,since / Math.max(1,cut.end-cut.start)));
        beam(cut.from, b, thickness * 2.6, haze, .21 * fade);
        beam(cut.from, b, thickness, since < 100 ? hot : light, .86 * fade);
      }
    }
    if (plan.family === "pulse" && age < impact) {
      const k = age / impact;
      const power = Math.sin(Math.PI * k);
      glow(focus, u * (1 + k), haze, .68 * power);
      ring(focus, .05 * u, u * (.2 + .96 * k), 1, power);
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
    for (const [j, m] of marks.entries()) {
      if (j >= pacing.maxRows && m.kind === "card") continue;
      const hit = impact + m.delay;
      const t = clamp((age - hit + 349) / 349);
      const effect = m.effect;
      const isDamage = effect === "damage" || Boolean(m.amount);
      const origin = focus,
        target = m.position;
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
          const strength = Math.sin(Math.PI * k / 1.1) * (arc ? .52 : 1);
          const reach = Math.hypot(dx, dz) * k;
          for (let i = 0; i <= 38; i++) {
            const side = (i - 19) / 19;
            const angle = bearing + side * (.76 - .48 * k);
            const gain = strength * (1 - side * side);
            a.set(origin.x + reach * Math.cos(angle),
              origin.y + (target.y - origin.y) * k + u * strength * (.24 + .06 * Math.sin(14 * side + age * .021)),
              origin.z + reach * Math.sin(angle));
            if (i) line(b, a, gain * .74, gain);
            if (i % 3 === 1) glow(a, u * (.3 + .35 * gain), haze, gain * .67);
            b.copy(a);
          }
        }
      }
      if (plan.family === "drain") {
        // A contracting violet halo sheds three curling threads. No damage
        // contact, avatar recoil or hit sound is dispatched for life loss.
        const k = clamp((age - hit + 95) / 710);
        const power = Math.sin(Math.PI * k);
        ring(target, .08 * size, size * (.63 - .5 * k), 1, power * .88, true);
        glow(target, size * 1.42, haze, power * .48);
        for (let strand = 0; strand < 3; strand++) {
          const lead = clamp(1.35 * k - strand * .082);
          const phase = strand * tau / 3 + j;
          for (let i = 0; i <= 20; i++) {
            const t = clamp(lead - i * .018);
            const radius = u * (.12 + .33 * Math.sin(Math.PI * t)) * (1 - t);
            const theta = phase + 9 * t + age * .005;
            a.copy(target).lerp(origin, t);
            a.x += radius * Math.cos(theta);
            a.y += u * .78 * Math.sin(Math.PI * t) + radius * Math.sin(theta);
            a.z += radius * Math.sin(theta + .6);
            const gain = power * (1 - i / 20) * (1 - soft((t - .74) / .26));
            if (!i) glow(a, u * .37, light, gain);
            else if (t > 0) line(b, a, .43 * gain, .73 * gain);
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
          const power = fade * radius * (lightning ? 0.85 : clamp(1.07 - trail * 1.21)) * (figure ? 1 - .46 * soft((s - .91) / .09) : 1);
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
        const core = u * fade * (figure ? 1 - .72 * soft((t - .90) / .1) : 1);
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
      if (!touched.current.has(m.ref)) {
        touched.current.add(m.ref);
        if (isDamage && m.kind === "seat")
          canvas.dispatchEvent(
            new CustomEvent("meridian-effect-contact", {
              bubbles: true,
              detail: { seat: m.ref, revision: act.nonce, direction: Math.sign(target.x - origin.x) },
            }),
          );
      }
      const k = clamp((age - hit) / 650),
        pulse = Math.sin(Math.PI * Math.sqrt(k)),
        fade = (1 - k) ** 1.4;
      const portal = effect === "exile";
      if (k < 1) {
        if (m.kind === "seat") {
          // A hard white core would conceal the expression for the entire recoil.
          // Put the afterglow on the far side of the head. Its silhouette masks
          // the core and only the warm rim reaches the viewer.
          a.copy(target);
          a.y -= size * .44 * Math.cos(pitch);
          a.z -= size * .44 * Math.sin(pitch);
          glow(a, size * (1.16 + .74 * pulse), haze, .78 * fade);
        } else {
          const gain = wide ? portal ? .28 : isDamage ? .72 : .47 : 1;
          glow(target, size * (1.16 + 0.89 * pulse), haze, 0.79 * gain * fade);
          glow(target, size * (0.41 + 0.8 * pulse), light, 0.56 * gain * fade);
        }
        // Each outcome has a silhouette as well as a tint. All line work
        // shares the existing bounded batch, including during a large wipe.
        if (wide && portal) {
          // Draw the light up from the exact footprint. A few fine threads
          // share a narrow shaft; no circles extending onto the next card.
          const rise = soft(k * 1.66);
          const collapse = 1 - soft(k * 1.75);
          const halfWidth = (m.tapped ? m.depth * Math.cos(pitch) : size) * .42;
          for (let strand = 0; strand < 5; strand++) {
            const position = (strand - 2) / 2;
            const h = size * (.30 + .94 * rise) * (.57 + .43 * noise(nonce + j*17 + strand));
            const offset = position * halfWidth * collapse;
            const z = target.z + .14 * size * Math.sin(j*7 + strand);
            a.set(target.x + offset, target.y + .04 * size, z);
            b.set(target.x + offset * .62 + .12 * size * rise, target.y + h, z - .24 * size * rise);
            const weight = pulse * fade;
            beam(a, b, size * (strand===2 ? .024 : .009) * weight, strand===2 ? hot : light, .9*weight);
            glow(b, size * .16 * pulse, light, .63 * fade, .32, Math.PI/2);
          }
          glow(target, size * 1.3 * pulse, haze, .46 * fade, .28, Math.PI/2);
        } else if (wide && effect==="destroy" && !isDamage) {
          // Unequal short spurs let the slab break where the crack lands.
          for(let i=0;i<4;i++){
            const angle = .87 + .5*Math.PI*i + .32*noise(j*61+i);
            const reach = size * (.48 + .51*noise(nonce+j*9+i))*soft(k*5);
            a.set(target.x, target.y, target.z);
            b.set(target.x+reach*Math.cos(angle), target.y+.018*size, target.z+reach*Math.sin(angle));
            beam(a, b, size*.023*fade, i%2 ? light : hot, .82*fade);
          }
        } else if(effect==="counter"&&k<.8){
          for(const side of [-1,1]){
            const sweep=soft(k*7);
            const pt=(v:Vector3,t:number)=>v.set(target.x+size*t,target.y+size*.21,target.z+side*t*size*1.28);
            pt(a,-.73);pt(b,-.73+sweep*1.46);
            line(a,b,.72*fade,fade);
            glow(b,size*.44,light,fade);
          }
        } else if(effect==="destroy" && !wide) {
          for(let i=0;i<7;i++){
            const angle=tau*i/7+nonce;
            a.copy(target);
            for(let q=1;q<=5;q++){
              const theta=angle+.28*(noise(i*13+q+nonce)-.5);
              const distance=size*.30*q*soft(k*6);
              b.set(target.x+Math.cos(theta)*distance,target.y+size*.09,target.z+Math.sin(theta)*distance);
              beam(a,b,size*.034*fade*(1-q/7),q%2?light:hot,fade);
              a.copy(b);
            }
          }
        } else if(portal && !wide) {
          for(const side of [-1,1]){
            for(let i=0;i<=34;i++){
              const f=i/34,theta=side*Math.PI*.5+f*6.27+k*6.8;
              const radius=size*(1.17-.96*f)*(1-.92*k*k);
              b.set(target.x+Math.cos(theta)*radius,target.y+size*(.14+f*.57)*pulse,target.z+Math.sin(theta)*radius);
              if(i)beam(a,b,size*(.012+.028*f)*fade,i%3?light:hot,fade);
              a.copy(b);
            }
          }
        } else if(effect==="restore"||effect==="enhance") {
          for(let i=0;i<7;i++){
            const theta=tau*i/7+k*.87;
            const r=size*(.47+.27*pulse);
            a.set(target.x+r*Math.cos(theta),target.y+size*(.12+k*1.39),target.z+r*Math.sin(theta)-size*.51*k);
            glow(a,size*.42*pulse,light,fade,.16);
            glow(a,size*.76*pulse,hot,fade,.074,Math.PI/2);
            b.copy(a);b.y-=size*.38*pulse;b.z+=size*.18*pulse;
            beam(a,b,size*.018*fade,light,fade*.67);
          }
        }
        if ((effect === "destroy" && !wide) || effect === "counter") {
          for (let n = 0; n < 6; n++) {
            const ray = (tau * n) / 6 + nonce;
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
          const radius = size * (portal ? 0.91 * (1 - k ** 2) : 0.47 + k * 0.51);
          if (m.kind === "card") {
            // The outer trace lies on the same XZ plane as the resting slab.
            const rx = m.tapped ? m.depth * Math.cos(pitch) : m.width;
            const rz = m.tapped ? m.width / Math.cos(pitch) : m.depth;
            const extent = radius * rx / Math.max(1, size);
            const ratio = rz / Math.max(1, rx);
            ring(target, .28 - target.y, extent, ratio, fade * 1.8, true);
            ring(target, .36 - target.y, extent * .88, ratio, fade);
          } else {
            ring(target, 16, radius, 1.23, fade * 1.8, true);
            ring(target, 9, radius * .88, 1.27, fade);
          }
        }
        const amount = wide ? Math.min(portal ? 5 : 16, Math.floor(208 / Math.max(1, marks.length))) : 22;
        for (let i = 0; i < amount; i++) {
          const angle = tau * (i / amount) + nonce * 0.43;
          const launch = m.kind === "seat" ? .22 + .82 * Math.sqrt(k) : Math.sqrt(k);
          const drift = (0.68 + noise(i + j) * 0.72) * size * (portal ? (wide ? .35 : 1) * (1 - k) : launch);
          const rotation = angle + (portal ? 3.53 * k : 0.32 * k);
          a.set(
            target.x + drift * Math.cos(rotation),
            target.y + size * pulse * (0.17 + 0.43 * noise(i + nonce)),
            target.z + drift * Math.sin(rotation),
          );
          b.copy(a).lerp(target, 0.21 * fade);
          if (i % 3 === 0 || portal) glow(a, size * 0.25 * fade, i % 2 ? haze : light, 0.71);
          if (effect === "destroy" || effect === "counter" || form === "ice")
            fragment(a, 0.068 * size * fade, i % 3 ? light : haze, angle + 6 * k, form === "ice" ? 2.5 : 1.47);
          else beam(a, b, 0.017 * size * fade, i % 3 ? light : hot, fade);
        }
      }
      if (m.picture && age >= hit + 244 && age < hit + 703) {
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
    if (act.hero && !marks.length && (plan.family === "counter" || plan.family === "fizzle")) {
      const k = clamp((age - pacing.impact) / 490);
      if (k > 0 && k < 1) {
        const v = 1 - k;
        glow(focus, u * 2, haze, v);
        for (let i = 0; i < 22; i++) {
          const theta = (i * tau) / 22 + k,
            r = u * (plan.family === "counter" ? Math.sqrt(k) : 1 - k);
          a.set(focus.x + r * Math.cos(theta), focus.y + u * 0.19, focus.z + r * Math.sin(theta));
          if(plan.family==="fizzle"){
            a.y+=u*(.4*k+.3*noise(i));
            a.z-=u*.24*k;
            glow(a,u*.13*v,i%3?haze:light,v);
          }else fragment(a, 0.039 * u * v, light, theta + 6 * k, 1.8);
        }
      }
    }
    for (const [mesh, amount] of [
      [rays, n],
      [halos, l],
      [stones, r],
    ] as const) {
      // Three prepares a material even for a zero-count draw. Hide empty
      // batches until their color attribute exists to avoid compiling a
      // second, unused set of uncolored programs on the contact frame.
      mesh.visible = amount > 0;
      mesh.count = amount;
      if (!amount) continue;
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
    if (!clock.current.done) invalidate();
  });
  return (
    <>
      {act.wave && <SweepFront act={act} elapsed={elapsed} />}
      <ResolutionCards act={act} textures={textures} elapsed={elapsed} />
      <instancedMesh
        ref={tubes}
        args={[undefined, undefined, budget]}
        frustumCulled={false}
        raycast={inert}
        renderOrder={12}
      >
        <cylinderGeometry args={[0.53, 0.47, 1, 5, 1, true]} />
        <meshBasicMaterial transparent depthWrite={false} toneMapped={false} blending={AdditiveBlending} />
      </instancedMesh>
      <instancedMesh
        ref={glows}
        args={[undefined, undefined, 260]}
        frustumCulled={false}
        raycast={inert}
        renderOrder={11}
      >
        <planeGeometry args={[1, 1]} />
        <shaderMaterial
          uniforms={parts.fade}
          vertexShader={streakVertex}
          fragmentShader={streakFragment}
          transparent
          depthWrite={false}
          toneMapped={false}
          blending={AdditiveBlending}
        />
      </instancedMesh>
      <instancedMesh ref={dust} args={[undefined, undefined, 208]} frustumCulled={false} raycast={inert}>
        <octahedronGeometry args={[1, 0]} />
        <meshStandardMaterial
          roughness={0.31}
          metalness={0.62}
          emissive={haze}
          emissiveIntensity={0.19}
          flatShading
        />
      </instancedMesh>
    </>
  );
}
