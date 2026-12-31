import { Color, InstancedMesh, Object3D, Vector3 } from "three";
import { pitch } from "./boardLayout.ts";

export const RESOLUTION_TAU = Math.PI * 2;
export const RESOLUTION_BUDGET = 1100;

export function resolutionNoise(i: number) {
  const n = Math.sin(i * 13.782 + 9.71) * 43900.21;
  return n - Math.floor(n);
}

export function createResolutionParts() {
  return {
    object: new Object3D(),
    a: new Vector3(),
    b: new Vector3(),
    tmp: new Vector3(),
    d: new Vector3(),
    up: new Vector3(0, 1, 0),
    trace: Array.from({ length: 39 }, () => new Vector3()),
    color: new Color(),
    fade: { fade: { value: 1 } },
  };
}

export type ResolutionParts = ReturnType<typeof createResolutionParts>;

export interface ResolutionPalette {
  hot: string;
  light: string;
  haze: string;
  form: string;
}

export function createResolutionDrawer(
  rays: InstancedMesh,
  halos: InstancedMesh,
  stones: InstancedMesh,
  parts: ResolutionParts,
  u: number,
  age: number,
  palette: ResolutionPalette,
) {
  const { object, a, b, d, up, color } = parts;
  const { hot, light, haze } = palette;
  let n = 0;
  let l = 0;
  let r = 0;

  function beam(from: Vector3, to: Vector3, rad: number, tint: string, gain: number) {
    if (n >= RESOLUTION_BUDGET || rad < 0.025 || gain < 0.002) return;
    d.subVectors(to, from);
    object.scale.set(rad, d.length() + 0.64 * rad, rad);
    object.position.copy(from).lerp(to, 0.5);
    object.quaternion.setFromUnitVectors(up, d.normalize());
    object.updateMatrix();
    rays.setMatrixAt(n, object.matrix);
    rays.setColorAt(n++, color.set(tint).multiplyScalar(gain));
  }

  function glow(p: Vector3, size: number, tint: string, power = 1, aspect = 1, theta = 0) {
    if (l >= 260 || size <= 0.08 || power <= 0.003) return;
    object.position.copy(p);
    object.rotation.set(pitch - Math.PI / 2, 0, theta);
    object.scale.set(size, size * aspect, 1);
    object.updateMatrix();
    halos.setMatrixAt(l, object.matrix);
    halos.setColorAt(l++, color.set(tint).multiplyScalar(power * 0.63));
  }

  function fragment(p: Vector3, size: number, tint: string, rotation: number, length: number) {
    if (r >= 208 || size <= 0.04) return;
    object.position.copy(p);
    object.rotation.set(rotation * 0.7, rotation, -rotation * 0.32);
    object.scale.set(size, size * length, size * 0.58);
    object.updateMatrix();
    stones.setMatrixAt(r, object.matrix);
    stones.setColorAt(r++, color.set(tint));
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
      const theta = (RESOLUTION_TAU * k) / segments + age * 0.003;
      a.set(c.x + rad * Math.cos(theta), c.y + h, c.z + rad * zRatio * Math.sin(theta));
      b.set(
        c.x + rad * Math.cos(theta + RESOLUTION_TAU / segments),
        c.y + h,
        c.z + rad * zRatio * Math.sin(theta + RESOLUTION_TAU / segments),
      );
      beam(a, b, 0.011 * u * alpha, light, alpha);
    }
  }

  function commit() {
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
  }

  return { beam, glow, fragment, line, ring, commit };
}

export type ResolutionDrawer = ReturnType<typeof createResolutionDrawer>;
