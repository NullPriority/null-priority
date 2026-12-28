import { BufferGeometry, Color, Float32BufferAttribute } from "three";

/** Table-space x, z, elevation in units of the resting print width. */
export type Point = readonly [number, number, number];
export type Motif = (b: EntryMesh) => void;
type Trio = readonly [string, string, string];
const average = (a: Point, b: Point, c: Point): Point =>
  [(a[0]+b[0]+c[0])/3, (a[1]+b[1]+c[1])/3, (a[2]+b[2]+c[2])/3];

// One compact geometry per landing. Shape authors provide local key poses;
// the GPU reveals the growth in one pass and no per-frame mesh rebuild.
export class EntryMesh {
  private readonly positions: number[] = [];
  private readonly sources: number[] = [];
  private readonly pigments: number[] = [];
  private readonly clocks: number[] = [];
  private readonly colors = new Map<string, Color>();
  readonly aspect: number;
  readonly seed: number;
  private sequence: number;
  constructor(seed: number, aspect: number) {
    this.aspect = aspect;
    this.seed = seed - Math.floor(seed);
    this.sequence = 1 + Math.floor(this.seed * 2147483646);
  }
  random = () => {
    this.sequence = (16807 * this.sequence) % 2147483647;
    return (this.sequence - 1) / 2147483646;
  };

  edge(angle: number, extra = 0, h = .02): Point {
    const x = Math.cos(angle), z = Math.sin(angle);
    const radius = .5 / Math.max(Math.abs(x), Math.abs(z) / this.aspect) + extra;
    return [radius*x, radius*z, h];
  }

  vertex(p: Point, color: string, start = 0, span = .25, origin: Point = p, lift = .03) {
    let rgb = this.colors.get(color);
    if (!rgb) { rgb = new Color(color); this.colors.set(color, rgb); }
    this.positions.push(p[0], p[2], p[1]);
    this.sources.push(origin[0], origin[2], origin[1]);
    this.pigments.push(rgb.r, rgb.g, rgb.b);
    this.clocks.push(Math.max(0,start), Math.max(.012,span), lift);
  }

  tri(a: Point, b: Point, c: Point, color: string | Trio, start = 0, span = .25,
      origin: Point = average(a,b,c), lift = .03) {
    this.vertex(a, typeof color === "string" ? color : color[0], start, span, origin, lift);
    this.vertex(b, typeof color === "string" ? color : color[1], start, span, origin, lift);
    this.vertex(c, typeof color === "string" ? color : color[2], start, span, origin, lift);
  }

  ribbon(path: readonly Point[], widths: number | readonly number[], colors: string | readonly string[],
      start = 0, span = .32, lift = .03) {
    if (path.length < 2) return;
    const n = path.length - 1;
    const sides = path.map((p,i) => {
      const f = i/n;
      const a = path[Math.max(0,i-1)], b = path[Math.min(n,i+1)];
      const dx = b[0]-a[0], dz = b[1]-a[1];
      const len = Math.hypot(dx,dz);
      const width = (typeof widths === "number" ? widths : widths[Math.round((widths.length-1)*f)]) * .5;
      const x = len ? -dz / len * width : width, z = len ? dx / len * width : 0;
      const color = typeof colors === "string" ? colors : colors[Math.round((colors.length-1)*f)];
      const point = (sign: number): Point => [p[0]+sign*x,p[1]+sign*z,p[2]];
      return (sign: number) => this.vertex(point(sign),color,start+f*span*.59,span*.41,path[0],lift*f);
    });
    for(let i=1;i<=n;i++) {
      sides[i-1](-1); sides[i-1](1); sides[i](1);
      sides[i-1](-1); sides[i](1); sides[i](-1);
    }
  }

  jewel(p: Point, radius: number, color: string, start=0, span=.28, origin: Point=p, lift=.09) {
    const [x,z,h] = p;
    const side = (i: number): Point => [x+radius*Math.cos(i*Math.PI/2), z+radius*Math.sin(i*Math.PI/2), h];
    for (let i=0; i<4; i++) {
      this.tri(side(i), side(i+1), [x,z,h+radius], color,start,span,origin,lift);
      this.tri(side(i+1), side(i), [x,z,h-radius], color,start,span,origin,lift);
    }
  }

  leaf(root: Point, tip: Point, width: number, baseColor: string, tipColor: string,
      start=0, span=.22, lift=.04) {
    const dx=tip[0]-root[0], dz=tip[1]-root[1], len=Math.hypot(dx,dz);
    const ridge: Point = [root[0]+dx*.49,root[1]+dz*.49,root[2]*.51+tip[2]*.49+width*.21];
    for (const sign of [-1,1]) {
      const offset = width * sign * .5;
      const p: Point = [ridge[0]+(len?dz/len:1)*offset,ridge[1]-(len?dx/len:0)*offset,ridge[2]-width*.21];
      this.tri(root,p,ridge,[baseColor,baseColor,tipColor],start,span,root,lift);
      this.tri(p,tip,ridge,[baseColor,tipColor,tipColor],start,span,root,lift);
    }
  }

  finish() {
    const geometry = new BufferGeometry();
    for (const [name,data] of [["position",this.positions],["sprout",this.sources],
      ["pigment",this.pigments],["clock",this.clocks]] as const) {
      geometry.setAttribute(name,new Float32BufferAttribute(data,3));
    }
    return geometry;
  }
}
