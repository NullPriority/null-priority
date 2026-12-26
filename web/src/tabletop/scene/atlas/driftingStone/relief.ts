import { BufferGeometry, Color, Float32BufferAttribute } from "three";
import { createSeededRng } from "../../../../seededRng.ts";

export const { sin, cos, abs, pow, PI } = Math;
export const tau = PI * 2;
export const fract = (x: number) => x - Math.floor(x);
export const hash = (seed: number) => createSeededRng((seed ^ 0x9e3779b9) >>> 0);
export const path = (count: number) => Array.from({ length: count }, (_, i) => i);
export const paint = (tone: string) => new Color(tone);

export type Vertex = [number, number, number];
export type Surface = (u: number, v: number) => [Vertex, Color, number?];

// Stone, inset veins, damp vegetation and smaller scree are baked into one
// local mesh per rock garden. Each contact patch uses a second, shared shader.
export class Relief {
  positions: number[] = [];
  colors: number[] = [];
  indices: number[] = [];
  translucent: boolean;
  constructor(translucent = false) {
    this.translucent = translucent;
  }
  patch(cols: number, rows: number, point: Surface, loop = true) {
    const first = this.positions.length / 3;
    const n = loop ? cols : cols + 1;
    for (let j = 0; j <= rows; j++)
      for (let i = 0; i < n; i++) {
        const [p, c, alpha] = point(i / cols, j / rows);
        this.positions.push(...p);
        this.colors.push(c.r, c.g, c.b);
        if (this.translucent) this.colors.push(alpha ?? 1);
        if (j === rows || i === cols) continue;
        const a = first + j * n + i,
          b = first + j * n + ((i + 1) % n);
        this.indices.push(a, b, a + n, b, b + n, a + n);
      }
  }
  geometry() {
    const g = new BufferGeometry();
    g.setAttribute("position", new Float32BufferAttribute(this.positions, 3));
    g.setAttribute("color", new Float32BufferAttribute(this.colors, this.translucent ? 4 : 3));
    g.setIndex(this.indices);
    if (!this.translucent) g.computeVertexNormals();
    g.computeBoundingSphere();
    g.computeBoundingBox();
    return g;
  }
}

export const slate = paint("#496177"),
  dusk = paint("#142a3a"),
  granite = paint("#9fb4be"),
  lichen = paint("#758853");
export const stem = paint("#22594b"),
  reed = paint("#8aa568"),
  moon = paint("#b3dfd6"),
  quartz = paint("#7dabad");
export const jade = paint("#276757"),
  silt = paint("#23525b"),
  foam = paint("#99dfd9"),
  deep = paint("#031425");
