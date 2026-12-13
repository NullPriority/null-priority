import { meridianCardBack, meridianCardBackImage } from "./cardBack";
import { eclipseArt } from "./eclipse";

export const sleeveStyles = ["Meridian", "Moonwake", "Sunbird", "Nightbloom", "Eclipse"] as const;
// Retain saved sleeve IDs independently of the public name.
export const sleeveName = (style: string) => style === "Meridian" ? "Null Priority" : style;
export type SleeveStyle = typeof sleeveStyles[number];
export type Sleeve = Readonly<{ style: SleeveStyle | "Custom"; canvas: HTMLCanvasElement; image: string; rank?: number }>;
export const evolves = (style?: string): style is "Eclipse" | "Nightbloom" =>
  style === "Eclipse" || style === "Nightbloom";
export type Sleeves = ReadonlyMap<string, Sleeve>;

export async function localPrint(source: string): Promise<Sleeve> {
  // Only locally rasterized card-sized images are accepted on restoration.
  if (!/^data:image\/(webp|png);base64,[a-zA-Z0-9+/]+=*$/.test(source) || source.length > 900_000)
    throw new Error("The saved card back is invalid.");
  const img = new Image();
  img.src = source;
  await img.decode();
  if (img.naturalWidth !== 384 || img.naturalHeight !== 536) throw new Error("Invalid sleeve dimensions.");
  const canvas = document.createElement("canvas");
  canvas.width = img.naturalWidth;
  canvas.height = img.naturalHeight;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Artwork preview is unavailable.");
  ctx.drawImage(img, 0, 0);
  return { style: "Custom", image: source, canvas };
}

const cache = new Map<string, Sleeve>();
const tau = 2 * Math.PI;
const palettes = {
  Moonwake: ["#071329", "#143c78", "#72dcff", "#eefcff"],
  Sunbird: ["#250d20", "#942d2b", "#ffa041", "#fff3bd"],
  Nightbloom: ["#180f31", "#442470", "#d384fd", "#f9dfca"],
};

function engraved(style: Exclude<SleeveStyle, "Meridian" | "Eclipse">, rank: number) {
  const [ink, mid, glow, light] = palettes[style];
  const canvas = document.createElement("canvas");
  canvas.width = 768;
  canvas.height = 1080;
  const ctx = canvas.getContext("2d", {willReadFrequently:true});
  if (!ctx) return meridianCardBack();
  ctx.scale(3, 3);
  const path = (d: string, fill: string | CanvasGradient, line?: string) => {
    const shape = new Path2D(d);
    ctx.fillStyle = fill;
    ctx.fill(shape);
    if (line) { ctx.strokeStyle = line; ctx.stroke(shape); }
  };
  const disk = (x: number, y: number, radius: number, color: string) => {
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, tau);
    ctx.fillStyle = color;
    ctx.fill();
  };
  const metal = ctx.createLinearGradient(23, 0, 233, 315);
  [light, glow, light, mid, glow, light].forEach((color, i) => metal.addColorStop(i / 5, color));
  const space = ctx.createRadialGradient(128, 150, 4, 128, 150, 173);
  space.addColorStop(0, glow);
  space.addColorStop(.46, mid);
  space.addColorStop(1, ink);
  ctx.fillStyle = space;
  ctx.fillRect(0, 0, 256, 360);
  for (let i = 0; i < 110; i++) {
    disk((i * 163.87) % 256, (i * 61.32 + Math.sin(i) * 27) % 360, .45 + i % 4 * .34, light + (i % 2 ? "67" : "b8"));
  }
  ctx.strokeStyle = metal;
  for (const radius of [82, 87, 106]) {
    ctx.beginPath(); ctx.arc(128, 165, radius, 0, tau); ctx.stroke();
  }
  ctx.save();
  ctx.translate(128, 165);
  for (let i = 0; i < 36; i++) {
    ctx.rotate(tau / 36);
    path("M0 90 L2 94 L0 105 L-2 94Z", i % 3 ? glow : light);
  }
  ctx.restore();
  if (style === "Moonwake") {
    disk(128, 147, 62, light);
    disk(149, 127, 53, mid);
    path("M145 79 Q150 126 188 132 Q151 135 145 171 Q137 135 108 132 Q139 124 145 79Z", light);
    for (let i = 0; i < 6; i++) {
      ctx.save();
      ctx.translate(i % 2 ? 28 : 0, i * 14);
      path("M-40 191 Q4 165 59 194 T154 197 Q222 163 280 192 L280 313 H-40Z", i === 0 ? mid : ink, glow);
      path("M65 195 Q103 208 127 202 Q103 212 65 195Z", i % 2 ? light : glow);
      ctx.restore();
    }
  } else if (style === "Sunbird") {
    disk(128, 151, 51, light);
    for (const direction of [-1, 1]) {
      ctx.save();
      ctx.translate(128, 0); ctx.scale(direction, 1);
      for (let i = 0; i < 5; i++) {
        ctx.save(); ctx.translate(0, 185); ctx.rotate(i * .26);
        path("M0 13 Q-91 -26 -103 -119 Q-81 -71 -29 -58 L-46 -61 Q-22 -32 -8 -37 L8 8Z", i % 2 ? mid : ink, glow);
        path("M-85 -77 Q-68 -44 -34 -33 L-44 -30Z", metal);
        ctx.restore();
      }
      ctx.restore();
    }
    path("M119 162 Q100 111 156 121 L171 141 L150 136 Q131 157 150 189 L128 278 L106 187Z", ink, glow);
    path("M121 168 L128 188 L136 160 L128 233 Z M138 128 L149 130 L138 134Z", light);
  } else {
    // The iris opens in whorls, from an amethyst bud to a luminous orchid.
    ctx.save();
    ctx.translate(128, 165);
    const edge = ["#c8a0ff", "#f199fa", "#ffa0c1", "#ffe399"][rank];
    for (let side = 0; side < 2; side++) {
      ctx.scale(-1, 1);
      path("M0 134 Q-90 101 -102 46 Q-61 91 0 99 Q-47 111 0 134", ink, edge);
      path("M0 134 Q-67 102 -89 68 Q-50 111 0 124Z", metal);
      path("M-105 -135 Q-69 -112 -39 -107 Q-86 -95 -105 -135", ink, glow);
      path("M-101 -130 Q-84 -110 -62 -109Z", metal);
    }
    for (let ring = rank; ring >= 0; ring--) {
      const petals = ring === 0 ? 6 : 12;
      const size = 65 + 17 * ring;
      const enamel = ctx.createLinearGradient(0, -size, 0, -12);
      enamel.addColorStop(0, edge);
      enamel.addColorStop(.34, ["#8854dd", "#cb47d6", "#ea4488", "#e9873c"][rank]);
      enamel.addColorStop(.75, mid);
      enamel.addColorStop(1, ink);
      ctx.save();
      ctx.rotate((ring % 2) * tau / 24);
      ctx.scale(size / 110, size / 110);
      for (let i = 0; i < petals; i++) {
        ctx.rotate(tau / petals);
        path("M0 -10 Q-49 -53 0 -112 Q49 -53 0 -10Z", ink, edge);
        path("M0 -16 Q-36 -56 0 -104 Q36 -56 0 -16Z", enamel);
        path("M0 -18 Q-13 -53 0 -97 L0 -18Z", "#fff4ff52");
        path("M0 -21 L-3 -60 L0 -88 L3 -60 Z", metal);
        disk(0, -98, 1.5, light);
      }
      ctx.restore();
    }
    disk(0, 0, 35, edge); disk(0, 0, 32, ink);
    const iris = ctx.createRadialGradient(0, 0, 1, 0, 0, 25);
    iris.addColorStop(0, "#fffded"); iris.addColorStop(.44, edge); iris.addColorStop(1, mid);
    ctx.scale(1, .38 + rank * .22);
    path("M-32 0 Q0 -43 32 0 Q0 43 -32 0Z", iris, light);
    path("M0 -18 Q-12 0 0 18 Q12 0 0 -18Z", ink);
    disk(5, -7, 3, "#fffdeb");
    ctx.restore();
    for (let i = 0; i < 4; i++) disk(104 + 16 * i, 293, 3, i <= rank ? edge : mid);
  }
  ctx.strokeStyle = metal;
  for (const inset of [6, 13]) {
    ctx.beginPath(); ctx.roundRect(inset, inset, 256 - 2 * inset, 360 - 2 * inset, 11);
    ctx.lineWidth = inset === 6 ? 4 : 1.5;
    ctx.stroke();
  }
  for (const [x, y] of [[27, 27], [229, 27], [27, 333], [229, 333], [128, 37]]) {
    ctx.save(); ctx.translate(x, y);
    path("M0 -13 L4 -4 L13 0 L4 4 L0 13 L-4 4 L-13 0 L-4 -4Z", light);
    ctx.restore();
  }
  ctx.textAlign = "center";
  ctx.fillStyle = light;
  ctx.font = "bold 12px Georgia";
  ctx.fillText("N U L L   P R I O R I T Y", 128, 324);
  return canvas;
}

export function stockSleeve(style: SleeveStyle, rank = 0): Sleeve {
  rank = evolves(style) ? Math.max(0, Math.min(3, Math.trunc(rank))) : 0;
  const key = style + rank;
  const hit = cache.get(key);
  if (hit) return hit;
  const canvas = style === "Meridian" ? meridianCardBack() : style === "Eclipse" ? eclipseArt(rank) : engraved(style, rank);
  const result = { style, rank, canvas, image: style === "Meridian" ? meridianCardBackImage() : canvas.toDataURL() };
  cache.set(key, result);
  return result;
}

// A local cosmetic maps only public seats to backs. It never sees card ids,
// identities, zone histories or an opponent's personal artwork.
export function sleevesFor(seats: string, own: string, custom?: Sleeve, bots?: Record<string, SleeveStyle>): Sleeves {
  return new Map(Array.from(seats, id => [id, own === id && custom ? custom :
    stockSleeve(sleeveStyles.find(name => bots?.[id] === name) ?? sleeveStyles["ABCD".indexOf(id)] ?? "Meridian")]));
}
