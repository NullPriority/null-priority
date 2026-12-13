import { worlds, type World } from "../worlds";

export type Point = [number, number];
type Color = string | CanvasGradient;
export const tau = 2 * Math.PI;
export const around = (n: number, build: (i: number, t: number) => Point): Point[] =>
  Array.from({ length: n }, (_, i) => build(i, (tau * i) / n));
export const polar = (x: number, y: number, r: number, t: number, s = 1): Point => [
  x + Math.cos(t) * r,
  y + Math.sin(t) * r * s,
];

// Coordinates on the prepared floor. Keep decoration visible past the vanishing
// line at the far edge, clear the playing surface in the middle of the table.
export function atelier(c: OffscreenCanvasRenderingContext2D, world: World, aspect: number, rand: () => number) {
  const p = worlds[world];
  const rnd = (max = 1) => rand() * max;
  const j = (r: number) => rnd(2 * r) - r;
  const one = <T>(values: T[]) => values[Math.floor(rnd(values.length))];
  const { sin, cos, PI: pi } = Math;
  function at(x: number, y: number, degrees: number, fn: () => void, scale = 1, sy = scale) {
    c.save();
    c.translate(x, y);
    c.rotate(degrees);
    c.scale(scale, sy);
    fn();
    c.restore();
  }
  function stroke(path: Point[], color: Color, weight = 1, closed = false) {
    c.beginPath();
    for (const [x, y] of path) c.lineTo(x, y);
    if (closed) c.closePath();
    c.strokeStyle = color;
    c.lineWidth = weight;
    c.stroke();
  }
  function shape(path: Point[], fill: Color, ink?: Color, width = 1) {
    c.beginPath();
    for (const [x, y] of path) c.lineTo(x, y);
    c.closePath();
    c.fillStyle = fill;
    c.fill();
    if (ink) {
      c.strokeStyle = ink;
      c.lineWidth = width;
      c.stroke();
    }
  }
  function oval(x: number, y: number, w: number, h: number, fill: Color, ink?: Color, line = 1) {
    c.beginPath();
    c.ellipse(x, y, w, h, 0, 0, tau);
    c.fillStyle = fill;
    c.fill();
    if (ink) {
      c.lineWidth = line;
      c.strokeStyle = ink;
      c.stroke();
    }
  }
  function ring(x: number, y: number, r: number, color: Color, width = 1, from = 0, to = tau) {
    c.beginPath();
    c.arc(x, y, r, from, to);
    c.strokeStyle = color;
    c.lineWidth = width;
    c.stroke();
  }
  function grad(x: number, y: number, xx: number, yy: number, ...colors: string[]) {
    const g = c.createLinearGradient(x, y, xx, yy);
    colors.forEach((s, i) => g.addColorStop(i / (colors.length - 1), s));
    return g;
  }
  function haze(x: number, y: number, r: number, ink: string, strength: number) {
    const g = c.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, ink);
    g.addColorStop(1, ink + "00");
    c.save();
    c.globalAlpha *= strength;
    c.fillStyle = g;
    c.fillRect(x - r, y - r, 2 * r, 2 * r);
    c.restore();
  }
  function gem(x: number, y: number, r: number, ink: string, lit = true) {
    const g = c.createRadialGradient(x - r * 0.4, y - r * 0.4, r * 0.05, x, y, r);
    g.addColorStop(0, lit ? "#ffeebd" : p.pale);
    g.addColorStop(0.35, ink);
    g.addColorStop(1, p.dark);
    oval(x, y, r, r, g, p.edge + "a2", 1.4);
  }
  function leaf(x: number, y: number, len: number, fat: number, angle: number, ink: string, tip: string = p.edge) {
    at(x, y, angle, () => {
      c.beginPath();
      c.moveTo(0, 0);
      c.quadraticCurveTo(len * 0.38, -fat, len, 0);
      c.quadraticCurveTo(len * 0.38, fat, 0, 0);
      c.fillStyle = ink;
      c.fill();
      shape(
        [
          [0, 0],
          [len * 0.41, -fat * 0.45],
          [len, 0],
        ],
        tip + "47",
      );
      stroke(
        [
          [0, 0],
          [len * 0.77, 0],
        ],
        tip + "6a",
        0.8,
      );
    });
  }
  function pebble(x: number, y: number, r: number, color: string, h = 0.75) {
    const pts = around(8, (_, a) => polar(x, y, r * (1 + j(0.18)), a, h));
    shape(
      pts.map(([u, v]) => [u + 1, v + 4]),
      "#050716a8",
    );
    shape(pts, grad(x, y - r, x + r * 0.25, y + 0.74 * r, p.pale, color, p.dark), "#11152691");
    shape([pts[4], pts[5], pts[6], [x, y]], "#ffffff1e");
    stroke(pts.slice(4, 7), p.edge + "54", 0.9);
  }
  function sparks(x: number, y: number, r: number, col: string) {
    haze(x, y, r * 4, col, 0.45);
    shape(
      around(8, (i, a) => polar(x, y, r * (i % 2 ? 0.22 : 1), a, 1.42)),
      col,
    );
    oval(x, y, 0.2 * r, 0.2 * r, "#fffbe5");
  }
  function petalRing(x: number, y: number, r: number, n: number, color: string, edge: string, tilt = 0) {
    at(x, y, tilt, () => {
      for (let i = 0; i < n; i++) leaf(0, 0, r, (r * 2.4) / n, (i * tau) / n, color, edge);
    });
  }
  function spin(n: number, draw: (i: number, a: number) => void, phase = 0) {
    for (let i = 0; i < n; i++) at(0, 0, phase + (tau * i) / n, () => draw(i, phase + (tau * i) / n));
  }
  function centre(draw: () => void, alpha = 0.4) {
    at(
      800,
      538,
      0,
      () => {
        c.globalAlpha = alpha;
        draw();
      },
      1,
      aspect,
    );
  }
  function shore(draw: (side: number, x: (y: number) => number) => void) {
    for (const side of [-1, 1])
      at(
        side === 1 ? 0 : 1600,
        0,
        0,
        () => draw(side, (y: number) => 72 + 0.14 * y + 12 * cos(y / 80 + side)),
        side,
        1,
      );
  }
  function ground() {
    c.fillStyle = grad(0, 0, 380, 1000, p.dark, p.tile, p.dark);
    c.fillRect(0, 0, 1600, 1000);
    haze(812, 530, 735, p.pale, 0.18);
    for (let i = 0; i < 350; i++)
      haze(rnd(1600), rnd(1030), 15 + rnd(82), i % 3 ? p.dark : p.pale, 0.036 + rnd(0.046));
    c.lineCap = "round";
    c.lineJoin = "round";
  }
  function rim(edge: Point[], color: Color) {
    shape([...edge, [-15, 1025], [-15, -25]], color);
  }
  function seal() {
    centre(() => {
      const ink = new Path2D(
        "M62 12A40 40 0 0 0 18 74L25 64A29 29 0 0 1 55 21Z M38 88A40 40 0 0 0 82 26L75 36A29 29 0 0 1 45 79Z M74 5H88L26 95H12Z",
      );
      c.scale(1.65, 1.65);
      c.translate(-50, -50);
      c.fillStyle = p.edge;
      c.fill(ink);
    }, 0.16);
    const g = c.createRadialGradient(800, 500, 45, 800, 500, 950);
    g.addColorStop(0, "#00132816");
    g.addColorStop(0.61, "#02071734");
    g.addColorStop(1, "#020617b9");
    c.fillStyle = g;
    c.fillRect(0, 0, 1600, 1000);
  }
  return {
    c,
    world,
    p,
    pi,
    sin,
    cos,
    rnd,
    j,
    one,
    at,
    stroke,
    shape,
    oval,
    ring,
    grad,
    haze,
    gem,
    leaf,
    pebble,
    sparks,
    petalRing,
    spin,
    centre,
    shore,
    ground,
    rim,
    seal,
  };
}
export type Brush = ReturnType<typeof atelier>;
