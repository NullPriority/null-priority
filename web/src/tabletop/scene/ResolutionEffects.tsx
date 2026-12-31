import { useMemo, useRef, useLayoutEffect } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { AdditiveBlending, InstancedMesh, Object3D } from "three";
import { nextResolutionFrame } from "../motion/effectLibrary";
import { contactArrival, contactLength, contactRecoil } from "../motion/contactPose";
import { clashKick, clashPose } from "../motion/combatClash";
import { pacing } from "../motion/effectLibrary";
import { pileFlightKey, type Act } from "../motion/useResolution";
import { fracturePaths } from "./fracturePaths";
import { ease as soft } from "./atlas/motionMath";
import { SweepFront } from "./SweepFront";
import { ResolutionCards, type Leases, type FaceDetails } from "./ResolutionCards";
import { drawWipeTrails } from "./WipeTrails";
import { sceneArtworkKey } from "./boardLayout";
import { streakFragment, streakVertex } from "./arrivalShaders";
import { RESOLUTION_BUDGET, createResolutionDrawer, createResolutionParts } from "./resolutionDraw.ts";
import { drawFallbackOutcome, drawMarkEffects, drawPulseAndBlast, drawSpellChargeAndDeparture } from "./resolutionMarks.ts";

const inert = () => {};

export function ResolutionEffects({ acts, textures, cards, kit, shadow }: FaceDetails & { acts: Act[]; textures: Leases; cards: Map<string, Object3D> }) {
  // A spell can remove a permanent and change life in the same observation.
  // The board's active resolution belongs to that spell for its entire flight.
  // Secondary effects keep their own clocks without replacing its marker.
  const canvas = useThree(state => state.gl.domElement);
  const primary = acts.find(act => act.routes.groups.length) ?? acts.find(act => act.hero) ?? acts[0];
  useLayoutEffect(() => {
    if (!primary) return;
    const { plan, palette, wave, marks, routes } = primary;
    canvas.dataset.resolution = plan.family;
    if (primary.fromPermanent && plan.emitter) canvas.dataset.resolutionEmitter = plan.emitter.ref;
    if (primary.hero) canvas.dataset.resolutionSpell = plan.sourceRef;
    canvas.dataset.resolutionTargets = String(marks.length);
    if (marks.some(mark => mark.kind === "seat" && (mark.effect === "restore" || mark.effect === "drain"))) {
      canvas.dataset.lifeOrigin = primary.lifeOrigin ? plan.lifeSource?.kind ?? "health" : "health";
    }
    if (primary.sourceWidth) canvas.dataset.heroPickup = "tableau";
    if (plan.copy) canvas.dataset.copyCue = plan.sourceRef;
    canvas.dataset.skin = palette.form;
    if (wave) {
      canvas.dataset.sweepSize = String(plan.total);
      canvas.dataset.sweepSlots = String(marks.length);
      if (plan.family === "blast") {
        const cards = marks.filter(m => m.kind === "card" && m.amount);
        canvas.dataset.blastHits = String(cards.length);
        canvas.dataset.blastSurvivors = String(cards.filter(m => !m.to).length);
      }
    }
    if (routes.groups.length) canvas.dataset.wipePiles = String(routes.groups.length);
    return () => {
      delete canvas.dataset.resolution;
      delete canvas.dataset.resolutionEmitter;
      delete canvas.dataset.resolutionSpell;
      delete canvas.dataset.resolutionTargets;
      delete canvas.dataset.lifeOrigin;
      delete canvas.dataset.heroPickup;
      delete canvas.dataset.copyCue;
      delete canvas.dataset.skin;
      delete canvas.dataset.spellStrike;
      delete canvas.dataset.sweepSize;
      delete canvas.dataset.sweepSlots;
      delete canvas.dataset.blastHits;
      delete canvas.dataset.blastSurvivors;
      delete canvas.dataset.wipePiles;
      delete canvas.dataset.wipePhase;
    };
  }, [canvas, primary]);
  return (
    <>
      {acts.map((a) => (
        <Choreography key={a.plan.key} act={a} textures={textures} cards={cards} kit={kit} shadow={shadow} />
      ))}
    </>
  );
}

function Choreography({ act, textures, cards, kit, shadow }: FaceDetails & { act: Act; textures: Leases; cards: Map<string, Object3D> }) {
  const { gl, invalidate } = useThree();
  const canvas = gl.domElement;
  const world = canvas.ownerDocument.defaultView!;
  const pickupPrints = useMemo(() => [
    sceneArtworkKey(act.hero?.image.card),
    ...act.marks.filter(m => m.pickup || act.clash).map(m => sceneArtworkKey(m.picture?.image.card)),
  ], [act]);
  const clock = useRef({ time: 0, previous: -1, done: false });
  const elapsed = () => clock.current.time;
  const marker = (phase: "start" | "impact" | "cancel", index = 0) => {
    const key = index ? act.plan.key + "/" + index : act.plan.key;
    canvas.dispatchEvent(new CustomEvent("meridian-resolution-marker", { detail: { key, phase } }));
  };
  const repeated = act.plan.emitter && act.plan.family === "damage" ? act.marks.length : 0;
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
      blocker.rotation.set(0.125 * force, 0, kick.roll);
      posed.current.push(blocker);
    }
  });
  // All pieces use the same presented frame. A cold shader or a busy browser
  // should not consume the entire lift or skip the moment the front arrives.
  useFrame(() => {
    const now = world.performance.now(),
      step = clock.current;
    if (step.done) return;
    if (step.time === 0 && now < act.deadline - 5750 && pickupPrints.some(print => {
      if (!print) return false;
      const lease = textures.get(print);
      return !lease?.texture && !lease?.failed;
    })) {
      step.previous = -1;
      invalidate();
      return;
    }
    const before = step.time;
    if (step.previous >= 0) step.time = nextResolutionFrame(before,
      (now - step.previous) * (act.plan.copy ? pacing.copySpeed : 1), act.impact, Boolean(act.sourceWidth));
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
    for (let i = 1; i < repeated; i++) {
      const due = act.impact + act.marks[i].delay;
      if (before < due && step.time >= due) marker("impact", i);
    }
    if (step.time >= act.duration) {
      step.done = true;
      world.queueMicrotask(act.finish);
    }
  }, -1);

  const tubes = useRef<InstancedMesh>(null);
  const glows = useRef<InstancedMesh>(null);
  const dust = useRef<InstancedMesh>(null);
  const { marks, plan, palette, scale: u } = act;
  const { hot, light, haze, form } = palette;
  const faults = useMemo(() => fracturePaths(act), [act]);
  const parts = useMemo(() => createResolutionParts(), []);
  const touched = useRef(new Set<string>());
  const jolt = useRef<Animation | undefined>(undefined);
  const heldCounts = useRef(new Map<string, AbortController>());

  useLayoutEffect(() => {
    const root = canvas.closest("[data-meridian-frame]");
    const holds = heldCounts.current;
    for (const picture of [act.hero, ...marks.map(m => m.picture)]) {
      if (!picture?.to || picture.pileDepth === undefined || !picture.previousPile) continue;
      const { zone, ref } = picture.to;
      if (zone !== "ex" && zone !== "gy") continue;
      const badge = root?.querySelector('[data-zone-well="' + zone + '"][data-card-ref="' + CSS.escape(ref) + '"] [data-pile-count]');
      if (!badge) continue;
      const controller = new AbortController();
      holds.set(pileFlightKey(act, picture), controller);
      badge.dispatchEvent(new CustomEvent("meridian-pile-flight", {
        detail: { from: picture.previousPile.count ?? 0, signal: controller.signal },
      }));
    }
    return () => {
      for (const controller of holds.values()) controller.abort();
      holds.clear();
    };
  }, [act, canvas, marks]);

  useLayoutEffect(() => {
    marker("start");
    for (let i = 1; i < repeated; i++) marker("start", i);
    clashMarker("start");
    if (plan.family === "pulse" || plan.family === "drain") canvas.dataset.opponentEffect = plan.family;
    invalidate();
    return () => {
      marker("cancel");
      for (let i = 1; i < repeated; i++) marker("cancel", i);
      clashMarker("cancel");
      resetClash();
      jolt.current?.cancel();
      if (canvas.dataset.opponentEffect === plan.family) delete canvas.dataset.opponentEffect;
      invalidate();
    };
  }, [canvas, plan, form, invalidate, repeated]);

  useFrame(() => {
    const rays = tubes.current;
    const halos = glows.current;
    const stones = dust.current;
    if (!rays || !halos || !stones) return;
    const age = elapsed();
    const draw = createResolutionDrawer(rays, halos, stones, parts, u, age, palette);
    const { impact } = act;

    drawSpellChargeAndDeparture(act, age, parts, draw, canvas);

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
        const thickness = cut.width * (0.24 + 0.76 * fade);
        parts.b.copy(cut.from).lerp(cut.to, Math.min(1, since / Math.max(1, cut.end - cut.start)));
        draw.beam(cut.from, parts.b, thickness * 2.6, haze, 0.21 * fade);
        draw.beam(cut.from, parts.b, thickness, since < 100 ? hot : light, 0.86 * fade);
      }
    }

    drawPulseAndBlast(act, age, parts, draw);
    drawWipeTrails(act, age, parts, draw, canvas);
    for (const key of act.landed) heldCounts.current.get(key)?.abort();
    drawMarkEffects(act, age, parts, draw, touched.current, canvas);
    drawFallbackOutcome(act, age, parts, draw);
    draw.commit();

    if (!clock.current.done) invalidate();
  });

  return (
    <>
      {act.wave && <SweepFront act={act} elapsed={elapsed} />}
      <ResolutionCards act={act} textures={textures} elapsed={elapsed} kit={kit} shadow={shadow} />
      <instancedMesh
        ref={tubes}
        args={[undefined, undefined, RESOLUTION_BUDGET]}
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
          // A camera-facing halo crosses the tabletop at its center. Let the
          // additive wash cover both halves for card waves. Seat afterglows
          // still need the figure's depth silhouette to protect the face.
          depthTest={!act.routes.groups.length || marks.some(mark => mark.kind === "seat")}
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
