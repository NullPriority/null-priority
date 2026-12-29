import { BufferGeometry, Color, Float32BufferAttribute } from "three";
import type { TownRole } from "../presentation";

export type Site = TownRole | "boss" | "refuge";
export type Point = [number, number, number];
export type Paint = string | Color;
export const tau = 2 * Math.PI;
export const gold = "#f2bd63",
  ivory = "#ffebbd",
  tile = "#1f465a",
  slate = "#263243";
export const wood = "#874a2d",
  iron = "#303343",
  ink = "#141c2c";

const pigments = new Map<string, Color>();
function color(paint: Paint) {
  if (typeof paint !== "string") return paint;
  let value = pigments.get(paint);
  if (!value) {
    value = new Color(paint);
    pigments.set(paint, value);
  }
  return value;
}

export function shade(paint: Paint, amount: number) {
  return color(paint).clone().multiplyScalar(amount);
}

export function random(seed: number) {
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

export function orbit(x: number, y: number, z: number, r: number, angle: number, rz = r): Point {
  return [x + r * Math.cos(angle), y, z + rz * Math.sin(angle)];
}

/** A batch owns positions and linear-space pigments only. No temporary Three objects per primitive. */
export class Model {
  private readonly positions: number[] = [];
  private readonly colors: number[] = [];
  constructor(private readonly translucent = false) {}

  private vertex(p: Point, tint: Paint, alpha: number) {
    this.positions.push(p[0], p[1], p[2]);
    const rgb = color(tint);
    this.colors.push(rgb.r, rgb.g, rgb.b);
    if (this.translucent) this.colors.push(alpha);
  }

  triangle(
    a: Point,
    b: Point,
    c: Point,
    tint: Paint,
    bPaint: Paint = tint,
    cPaint: Paint = tint,
    alpha = 1,
    bAlpha = alpha,
    cAlpha = alpha,
  ) {
    this.vertex(a, tint, alpha);
    this.vertex(b, bPaint, bAlpha);
    this.vertex(c, cPaint, cAlpha);
  }

  quad(a: Point, b: Point, c: Point, d: Point, tint: Paint, top: Paint = tint, alpha = 1, topAlpha = alpha) {
    this.triangle(a, b, c, tint, tint, top, alpha, alpha, topAlpha);
    this.triangle(a, c, d, tint, top, top, alpha, topAlpha, topAlpha);
  }

  block(
    paint: Paint,
    x: number,
    y: number,
    z: number,
    w: number,
    h: number,
    d: number,
    yaw = 0,
    roof: Paint = paint,
  ) {
    const u = Math.cos(yaw),
      v = Math.sin(yaw);
    const point = (a: number, b: number, c: number): Point => [
      x + u * a * w + v * c * d,
      y + b * h,
      z - v * a * w + u * c * d,
    ];
    const a = point(-0.5, -0.5, -0.5),
      b = point(0.5, -0.5, -0.5),
      c = point(0.5, -0.5, 0.5),
      e = point(-0.5, -0.5, 0.5);
    const f = point(-0.5, 0.5, -0.5),
      g = point(0.5, 0.5, -0.5),
      j = point(0.5, 0.5, 0.5),
      k = point(-0.5, 0.5, 0.5);
    this.quad(a, b, c, e, paint);
    this.quad(a, f, g, b, paint);
    this.quad(b, g, j, c, paint);
    this.quad(c, j, k, e, paint);
    this.quad(e, k, f, a, paint);
    this.quad(k, j, g, f, roof);
  }

  drum(
    paint: Paint,
    x: number,
    y: number,
    z: number,
    r: number,
    h: number,
    top = r,
    sides = 10,
    ratio = 1,
    cap: Paint = paint,
  ) {
    const origin: Point = [x, y + h * 0.5, z];
    let a = orbit(x, y - h * 0.5, z, r, 0, r * ratio);
    let b = orbit(x, y + h * 0.5, z, top, 0, top * ratio);
    for (let i = 1; i <= sides; i++) {
      const angle = (tau * i) / sides;
      const c = orbit(x, y - h * 0.5, z, r, angle, r * ratio);
      const d = orbit(x, y + h * 0.5, z, top, angle, top * ratio);
      if (top > 0) {
        this.quad(a, b, d, c, paint);
        this.triangle(origin, d, b, cap);
      } else this.triangle(a, origin, c, paint);
      a = c;
      b = d;
    }
  }

  /** A beam between two points, also used for braces and faceted metalwork. */
  beam(paint: Paint, a: Point, b: Point, radius: number, end = radius) {
    const dx = b[0] - a[0],
      dy = b[1] - a[1],
      dz = b[2] - a[2];
    const span = Math.hypot(dx, dz),
      length = Math.hypot(span, dy);
    if (!length) return;
    const ux = span ? -dz / span : 1,
      uz = span ? dx / span : 0;
    const vx = (dy * uz) / length,
      vy = (dz * ux - dx * uz) / length,
      vz = (-dy * ux) / length;
    const corner = (p: Point, r: number, s: number, t: number): Point => [
      p[0] + r * (ux * s + vx * t),
      p[1] + r * vy * t,
      p[2] + r * (uz * s + vz * t),
    ];
    const aa = corner(a, radius, 1, 1),
      ab = corner(a, radius, 1, -1);
    const ac = corner(a, radius, -1, -1),
      ad = corner(a, radius, -1, 1);
    const ba = corner(b, end, 1, 1),
      bb = corner(b, end, 1, -1);
    const bc = corner(b, end, -1, -1),
      bd = corner(b, end, -1, 1);
    this.quad(aa, ab, bb, ba, paint);
    this.quad(ab, ac, bc, bb, paint);
    this.quad(ac, ad, bd, bc, paint);
    this.quad(ad, aa, ba, bd, paint);
    this.quad(ad, ac, ab, aa, paint);
    this.quad(ba, bb, bc, bd, paint);
  }

  /** An open or closed ring in a plane tilted up from the ground. */
  arc(
    paint: Paint,
    x: number,
    y: number,
    z: number,
    r: number,
    width: number,
    tilt = 0,
    start = 0,
    stop = tau,
    yaw = 0,
    segments = 24,
  ) {
    let last: Point | undefined;
    for (let i = 0; i <= segments; i++) {
      const a = start + ((stop - start) * i) / segments;
      const u = r * Math.cos(a),
        v = r * Math.sin(a);
      const next: Point = [
        x + u * Math.cos(yaw) + v * Math.cos(tilt) * Math.sin(yaw),
        y + v * Math.sin(tilt),
        z - u * Math.sin(yaw) + v * Math.cos(tilt) * Math.cos(yaw),
      ];
      if (last) this.beam(paint, last, next, width);
      last = next;
    }
  }

  gem(paint: Paint, x: number, y: number, z: number, r: number, h = r, depth = r, n = 6) {
    const root: Point = [x, y - h, z],
      tip: Point = [x, y + h, z];
    let a = orbit(x, y, z, r, 0, depth);
    for (let i = 1; i <= n; i++) {
      const b = orbit(x, y, z, r, (tau * i) / n, depth);
      this.triangle(a, b, root, paint);
      this.triangle(a, tip, b, paint);
      a = b;
    }
  }

  /** Vertex alpha gives contact shadows and soft light without a texture or another renderer. */
  haze(tint: Paint, x: number, y: number, z: number, rx: number, rz: number, opacity: number, upright = false) {
    const center: Point = [x, y, z];
    const edge = (angle: number): Point => {
      const d = Math.sin(angle) * rz;
      return [x + Math.cos(angle) * rx, y + (upright ? d : 0), z + (upright ? -0.73 * d : d)];
    };
    let a = edge(0);
    for (let i = 1; i <= 16; i++) {
      const b = edge((tau * i) / 16);
      this.triangle(center, b, a, tint, tint, tint, opacity, 0, 0);
      a = b;
    }
  }

  finish() {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(this.positions, 3));
    geometry.setAttribute("color", new Float32BufferAttribute(this.colors, this.translucent ? 4 : 3));
    if (!this.translucent) geometry.computeVertexNormals();
    geometry.computeBoundingSphere();
    return geometry;
  }
}
