import { useLayoutEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { AdditiveBlending, CanvasTexture, Color, InstancedMesh, Object3D, PlaneGeometry, Vector3 } from "three";
import type { Volley } from "../../useLoopPlayback";
import { avatarFaceSocket } from "./SeatAvatar";
import { hash } from "./atlas/motionMath";
import { placementFace, rectCenter, screenToWorld, type BoardLayout, type Size } from "./boardLayout";

function falloff() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 96;
  const ctx = canvas.getContext("2d")!;
  const glow = ctx.createRadialGradient(48, 48, 0, 48, 48, 48);
  for (const [offset, alpha] of [[0, 1], [.12, .88], [.33, .38], [.68, .08], [1, 0]])
    glow.addColorStop(offset, "rgba(255,255,255," + alpha + ")");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, 96, 96);
  return new CanvasTexture(canvas);
}

const capacity = 480;
const tail = 570;

// One bounded particle pool for all overlapping trails and sparks. Every
// destination is a public result segment and every launch is a visible slab.
export function LoopVolley({ volley, layout, size }: { volley?: Volley; layout: BoardLayout; size: Size }) {
  const particles = useRef<InstancedMesh>(null);
  const pool = useMemo(() => ({
    shape: new PlaneGeometry(), texture: falloff(), scratch: new Object3D(), color: new Color(),
    start: new Vector3(), end: new Vector3(), pos: new Vector3(), next: new Vector3(),
    right: new Vector3(), up: new Vector3(), previous: new Vector3(), delta: new Vector3(),
  }), []);
  const invalidate = useThree(s => s.invalidate);
  const cursor = useRef(0);
  // The first impact used to compile two variants (plain and instanced
  // color) synchronously. Prepare only the colored variant off the hot path.
  const { gl, camera, scene } = useThree();
  useLayoutEffect(() => {
    const mesh = particles.current!;
    mesh.count = 0;
    mesh.setColorAt(0, pool.color);
    const host = gl.domElement.ownerDocument.defaultView!;
    const prepare = () => {
      if (mesh === particles.current && !gl.getContext().isContextLost() && gl.extensions.has("KHR_parallel_shader_compile")) {
        void gl.compileAsync(mesh, camera, scene).catch(() => { /* Normal rendering can retry. */ });
      }
    };
    const timer = host.setTimeout(prepare, 680);
    return () => {
      host.clearTimeout(timer);
      pool.shape.dispose();
      pool.texture.dispose();
    };
  }, [pool, gl, camera, scene]);
  useLayoutEffect(() => {
    cursor.current = 0;
    if (volley) invalidate();
    else if (particles.current) particles.current.count = 0;
  }, [volley?.id, invalidate]);
  useFrame(({ camera, gl }) => {
    const mesh = particles.current;
    if (!mesh || !volley) return;
    const host = gl.domElement.ownerDocument.defaultView!;
    const elapsed = host.performance.now() - volley.start;
    const { start, end, pos, color, scratch, next, previous, right, up, delta } = pool;
    const card = layout.cards.find(row => !row.zone && row.card?.id === volley.source && !row.card.faceDown);
    mesh.count = 0;
    if (!card || host.document.hidden || !volley.hits.length) return;
    right.set(1, 0, 0).applyQuaternion(camera.quaternion);
    up.set(0, 1, 0).applyQuaternion(camera.quaternion);
    const unit = Math.max(.75, Math.min(3.5, size.height / 800));
    start.set(...screenToWorld(rectCenter(card), size, placementFace(card) + unit * 7));
    const dot = (point: Vector3, width: number, shade: number, energy = 1, height = width, angle = 0) => {
      if (mesh.count >= capacity || energy <= 0) return;
      scratch.position.copy(point);
      scratch.quaternion.copy(camera.quaternion);
      if (angle) scratch.rotateZ(angle);
      scratch.scale.set(width * unit, height * unit, 1);
      scratch.updateMatrix();
      mesh.setMatrixAt(mesh.count, scratch.matrix);
      mesh.setColorAt(mesh.count++, color.setHex(shade).multiplyScalar(energy * energy));
    };
    // Reactions follow the exact public deadlines, even if the renderer
    // misses a frame or the approved prefix is compressed into 13 seconds.
    const hits = volley.hits;
    let accent = -1;
    while (cursor.current < hits.length && hits[cursor.current].at <= elapsed) {
      const n = cursor.current++;
      const hit = hits[n];
      if (elapsed - hit.at < 130 && (hit.first || hit.end || n % 7 === 3)) accent = n;
      gl.domElement.dataset.loopImpacts = String(n + 1);
    }

    // Keep the pool independent of repeat count. Reserve the first draws
    // for the newest impacts, and thin only overlapping trails on fast runs.
    const draw = (i: number) => {
      const hit = hits[i], time = elapsed - hit.at;
      const length = hit.first ? 431 : hit.end ? 326 : 265;
      if (time < -length || time >= (hit.end ? tail : 328)) return;
      const strong = hit.first || hit.end;
      // Absolute buckets keep a bolt on its own path when another lands.
      if (!strong && i !== accent && i > 0 && Math.floor(hit.at / 61) === Math.floor(hits[i - 1].at / 61)) return;
      const anchor = layout.seats.find(s => s.seat.id === hit.seat);
      if (!anchor) return;
      end.set(...avatarFaceSocket(anchor, size));
      delta.subVectors(end, start);
      const x = delta.dot(right), y = delta.dot(up);
      const span = Math.max(1, Math.hypot(x, y));
      const dx = x / span, dy = y / span;
      const phase = hash(i + 3);
      const accentScale = hit.end ? 1.5 : hit.first ? 1.26 : 1;
      if (i === accent) {
        gl.domElement.dispatchEvent(new CustomEvent("meridian-effect-contact", {
          detail: { seat: hit.seat, direction: dx < 0 ? -1 : 1 },
        }));
      }
      // Let the tail run into the impact instead of blinking out across
      // half the board when the tip reaches the target.
      const afterglow = 1 - Math.max(0, time) / (strong ? 94 : 66);
      if (afterglow > 0) {
        const progress = Math.min(1, 1 + time / length);
        // A staggered pair of banks bends out of the source, then cuts
        // back towards the actual face socket. The last shot pulls wider.
        const bend = (i % 2 ? 1 : -1) * (33 + 62 * phase) * accentScale * unit;
        const arc = Math.min(span * .19, unit * 75) * (.61 + .55 * phase);
        const path = (point: Vector3, t: number) => {
          const u = t * (.72 + .28 * t);
          const spring = 4 * u * (1 - u);
          const sway = spring * (bend + 7 * unit * Math.sin(t * 12 + 5 * phase));
          point.lerpVectors(start, end, u);
          point.addScaledVector(right, -dy * sway);
          point.addScaledVector(up, dx * sway + spring * arc);
        };
        if (progress < .4) {
          const pulse = (1 - progress / .4) * accentScale;
          dot(start, 128, 0xff6e28, pulse * .57);
          dot(start, 86, 0xffba58, pulse, 8, .12);
          dot(start, 38, 0xfffcb8, pulse);
        }
        // Join the evaluated arc with overlapping tapered strokes. Align
        // both layers to the tangent so even a long diagonal stays solid.
        path(previous, progress);
        const segments = 14;
        const trail = Math.min(progress, strong ? .36 : .29) * afterglow;
        for (let j = 0; j < segments; j++) {
          path(next, progress - trail * (j + 1) / segments);
          delta.subVectors(previous, next);
          const tx = delta.dot(right), ty = delta.dot(up);
          const angle = Math.atan2(ty, tx);
          const step = Math.hypot(tx, ty) / unit;
          const s = (1 - j / segments) * afterglow;
          pos.lerpVectors(previous, next, .5);
          dot(pos, step * 3 + 6, 0xff4511, .65 * s, (9 + 24 * s) * accentScale, angle);
          dot(pos, step * 2.9 + 1, j < 5 ? 0xffeba0 : 0xff8b20, 1.17 * s, (2 + 8 * s) * accentScale, angle);
          if (j === 0 && time < 0) {
            dot(previous, 61 * accentScale, 0xff6c19, .69);
            dot(previous, 27 * accentScale, 0xfff9ce, 1.42, 16 * accentScale, angle);
          }
          // An ember peels away from the head into a thin, twisted wake.
          const curl = 1.3 * phase + progress * 7 - j * .53;
          const offset = (4 + j * 1.5) * Math.sin(curl) * unit * accentScale * afterglow;
          pos.addScaledVector(right, -Math.sin(angle) * offset);
          pos.addScaledVector(up, Math.cos(angle) * offset);
          dot(pos, step * 3 + 4, 0xff7a1b, s * .86, 4.6 * accentScale, angle + .27 * Math.cos(curl));
          if (j % 3 === 1) {
            pos.addScaledVector(right, dy * (offset + unit * 12));
            pos.addScaledVector(up, -dx * (offset + unit * 12));
            dot(pos, (step + 18) * s, 0xffce67, s, 4.6, angle - .07);
          }
          previous.copy(next);
        }
        if (time < 0) return;
      }

      const t = time / (hit.end ? tail : 328);
      const fade = (1 - t) ** 2;
      // A sustained amber reflection carries between contacts. One hot
      // contact at a time keeps the head and the life number legible.
      if (i === cursor.current - 1 || hit.end) {
        const impulse = Math.max(0, 1 - time / (strong ? 173 : 101));
        dot(end, 206 * accentScale, 0xff4514, .54 * fade);
        dot(end, 94 * accentScale, 0xff922e, .53 * impulse);
        dot(end, 39 * accentScale, 0xffde94, (strong ? 1.18 : .81) * impulse);
        dot(end, 149 * accentScale, 0xffbf67, .87 * impulse, 8, phase * .39 - .2);
        dot(end, 87 * accentScale, 0xfff4be, impulse, 5, Math.atan2(dy, dx));
      }
      // Hot splinters ricochet in two tangential sprays, then fall under
      // gravity. The first and last contacts scatter longer-lived fragments.
      for (let s = 0; s < (strong ? 26 : 10); s++) {
        const grain = hash(i * 43 + s);
        const u = t * (1.04 + hash(i + s * 37) * .67);
        if (u >= 1) continue;
        const across = (s % 2 ? 1 : -1) * (38 + grain * 74);
        const along = (hash(i * 7 + s * 17) - .73) * 136;
        const vx = dx * along - dy * across;
        const vy = dy * along + dx * across;
        const travel = .075 + (1.84 - u) * u;
        pos.copy(end).addScaledVector(right, vx * travel * accentScale * unit);
        pos.addScaledVector(up, (vy * travel - u * u * 54) * accentScale * unit);
        const heat = 1 - u * u;
        const tangent = Math.atan2(vy * (1.84 - 2 * u) - 108 * u, vx * (1.84 - 2 * u));
        dot(pos, (8 + 34 * heat * grain) * accentScale, s % 3 ? 0xff9b35 : 0xfff3b4, heat * 1.5, 4 + heat * 4, tangent);
        if (s % 3 === 0) dot(pos, 26, 0xff5517, heat * .65);
      }
    };
    for (let i = cursor.current - 1; i >= 0 && elapsed - hits[i].at < tail; i--) draw(i);
    for (let i = cursor.current; i < hits.length && hits[i].at - elapsed <= 431; i++) draw(i);
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    if (elapsed < hits[hits.length - 1].at + tail) invalidate();
  });
  return <instancedMesh ref={particles} visible={!!volley} args={[pool.shape, undefined, capacity]} frustumCulled={false}
    raycast={() => {}} renderOrder={101}>
    <meshBasicMaterial transparent depthTest={false} depthWrite={false} toneMapped={false}
      blending={AdditiveBlending} map={pool.texture} />
  </instancedMesh>;
}
