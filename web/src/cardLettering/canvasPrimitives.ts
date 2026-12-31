export type Glyph = { text: string; family?: string; ink: string; circle: string };
export type WordRun = { text: string; glyph?: Glyph; width: number };

export const ink = "#171109";
export const bodyFont = '"Matrix II Book", "Matrix II", "Times New Roman", Georgia, serif';
export const typeFont = '"ITC Stone Serif", "Times New Roman", Georgia, serif';

export function drawing(width: number, height: number) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser could not create a lettering layer.");
  ctx.fontKerning = "normal";
  return { canvas, ctx };
}

export function smallCaps(ctx: CanvasRenderingContext2D, text: string, size: number, family: string, ratio: number) {
  const runs: { text: string; font: string; x: number; ascent: number }[] = [];
  const fullFont = `bold ${size}px ${family}`;
  const smallFont = `bold ${size * ratio}px ${family}`;
  let width = 0;
  let ascent = 0;
  let descent = 0;
  let inkLeft = Infinity, inkRight = -Infinity;
  for (const span of text.match(/\p{Ll}+|[^\p{Ll}]+/gu) ?? []) {
    const font = /^\p{Ll}/u.test(span) ? smallFont : fullFont;
    const capitals = span.toUpperCase();
    ctx.font = font;
    const metrics = ctx.measureText(capitals);
    const previous = runs.at(-1);
    const previousLetter = previous?.text.at(-1);
    const nextLetter = capitals[0];
    if (previousLetter && /\p{L}/u.test(previousLetter) && /\p{L}/u.test(nextLetter)) {
      ctx.font = smallFont;
      width += ctx.measureText(previousLetter + nextLetter).width
        - ctx.measureText(previousLetter).width - ctx.measureText(nextLetter).width;
    }
    runs.push({ text: capitals, font, x: width, ascent: metrics.actualBoundingBoxAscent });
    inkLeft = Math.min(inkLeft, width - metrics.actualBoundingBoxLeft);
    inkRight = Math.max(inkRight, width + metrics.actualBoundingBoxRight);
    width += metrics.width;
    ascent = Math.max(ascent, metrics.actualBoundingBoxAscent);
    descent = Math.max(descent, metrics.actualBoundingBoxDescent);
  }
  return { runs, width, ascent, descent, inkLeft, inkRight };
}

export function drawGlyph(ctx: CanvasRenderingContext2D, glyph: Glyph, x: number, y: number, size: number, outline?: string) {
  ctx.save();
  const center = x + size / 2;
  const disk = (radius: number, color: string) => {
    ctx.beginPath();
    ctx.arc(center, y, radius * size, 0, 2 * Math.PI);
    ctx.fillStyle = color;
    ctx.fill();
  };
  if (outline) disk(.565, outline);
  const circle = glyph.circle === "rgba(0, 0, 0, 0)" || glyph.circle === "transparent" ? "#eee0c7" : glyph.circle;
  disk(.5, circle);
  if (!outline) {
    ctx.strokeStyle = "#23190f";
    ctx.lineWidth = size * .04;
    ctx.stroke();
  }
  ctx.fillStyle = glyph.ink;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = size * .78 + "px " + (glyph.family ?? bodyFont);
  ctx.fillText(glyph.text, center, y + size * .03);
  ctx.restore();
}

export function layoutRules(ctx: CanvasRenderingContext2D, rules: string, frameWidth: number, size: number,
  glyphs: Map<string, Glyph>) {
  const lines: WordRun[][] = [];
  for (const paragraph of rules.split(/\r?\n/u).filter(line => line.trim())) {
    let line: WordRun[] = [];
    let used = 0;
    for (const word of paragraph.trim().split(/\s+/u)) {
      const segments = word.split(/(\{[^{}]+\})/gu).filter(Boolean).map(text => {
        const glyph = glyphs.get(text);
        return { text, glyph, width: glyph ? size + 2 : ctx.measureText(text).width };
      });
      const wordWidth = segments.reduce((sum, segment) => sum + segment.width, 0);
      if (wordWidth > frameWidth) return undefined;
      const space = ctx.measureText(" ").width;
      if (used && used + space + wordWidth > frameWidth) {
        lines.push(line);
        line = [];
        used = 0;
      }
      if (used) {
        line.push({ text: " ", width: space });
        used += space;
      }
      line.push(...segments);
      used += wordWidth;
    }
    lines.push(line);
  }
  return lines;
}

export function erasePrintedDivider(ctx: CanvasRenderingContext2D, source: number, textLeft: number, textRight: number) {
  const { width: w, height: h } = ctx.canvas;
  const radius = Math.max(5, Math.ceil(h * .008));
  const top = Math.round(source * h) - radius;
  const left = Math.max(0, Math.floor(w * (textLeft - .045)));
  const span = Math.min(w, Math.ceil(w * (textRight + .04))) - left;
  const image = ctx.getImageData(left, top, span, 2 * radius + 1);
  const { data, height } = image;
  const rowLightness = (y: number) => {
    let sum = 0;
    const start = Math.floor(span * .29), end = Math.ceil(span * .71);
    for (let x = start; x < end; x++) {
      const i = (y * span + x) * 4;
      sum += .23 * data[i] + .65 * data[i + 1] + .12 * data[i + 2];
    }
    return sum / (end - start);
  };
  const rows = Array.from({ length: height }, (_, y) => rowLightness(y));
  const paper = (rows[0] + rows[height - 1]) / 2;
  const darkest = rows.indexOf(Math.min(...rows));
  let first = darkest, last = first;
  if (first === 0 || first === height - 1 || paper - rows[first] < 22) return false;
  while (first > 1 && rows[first - 1] < paper - 2.5) first--;
  while (last < height - 2 && rows[last + 1] < paper - 2.5) last++;
  if (last - first > Math.ceil(.005 * h)) return false;
  const halo = Math.max(2, Math.round(.0033 * h));
  first = Math.max(1, first - halo);
  last = Math.min(height - 2, last + halo);
  for (let x = 0; x < span; x++) {
    const before = x * 4;
    const after = ((height - 1) * span + x) * 4;
    const core = (darkest * span + x) * 4;
    if (data[before + 1] < 132 || data[after + 1] < 132
      || data[core + 1] > Math.min(data[before + 1], data[after + 1]) - 11) continue;
    for (let y = first; y <= last; y++) {
      const blend = y / (height - 1);
      const pixel = (y * span + x) * 4;
      for (let c = 0; c < 3; c++) data[pixel + c] = data[before + c] + (data[after + c] - data[before + c]) * blend;
    }
  }
  ctx.putImageData(image, left, top);
  return true;
}

export const studioTypefaces: Record<string, string> = {
  engraved: "Georgia, serif",
  humanist: "Georgia, serif",
  "blackletter-initial": '"Old English Text MT", Georgia, serif',
  monoline: '"Segoe UI", sans-serif',
  "foil-title": "Georgia, serif",
  "wood-type": '"Rockwell", Georgia, serif',
  museum: '"Segoe UI", sans-serif',
  outlined: '"Segoe UI", sans-serif',
};

export function studioInk(context: CanvasRenderingContext2D, top: number, bottom: number, left = .064, span = .8) {
  const { width, height } = context.canvas;
  const samples = context.getImageData(Math.floor(width * left), Math.floor(height * top),
    Math.floor(width * span), Math.floor(height * (bottom - top))).data;
  let light = 0, total = 0;
  for (let i = 0; i < samples.length; i += 44) {
    light += .21 * samples[i] + .72 * samples[i + 1] + .07 * samples[i + 2] > 148 ? 1 : 0;
    total++;
  }
  return light * 2 > total ? { fill: "#171713", edge: "#fff7e8" } : { fill: "#fff7e8", edge: "#111416" };
}

export function studioLine(ctx: CanvasRenderingContext2D, text: string, width: number, size: number, family: string,
  x: number, center: number, color: ReturnType<typeof studioInk>, outline = false, fontWeight: number | string = 650, minScale = 0, rightAlign = false) {
  ctx.font = `${fontWeight} ${size}px ${family}`;
  let metrics = ctx.measureText(text);
  if (metrics.width > width) {
    const fitted = size * width / metrics.width;
    if (fitted < size * minScale) throw new Error("A printed line exceeds the deck’s maximum shrink. Reduce the size or allow more shrink.");
    ctx.font = `${fontWeight} ${minScale ? fitted : Math.max(12, Math.floor(fitted))}px ${family}`;
    metrics = ctx.measureText(text);
  }
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  if (rightAlign) x -= Math.min(width, metrics.actualBoundingBoxRight);
  const y = center + (metrics.actualBoundingBoxAscent - metrics.actualBoundingBoxDescent) / 2;
  if (outline) {
    ctx.lineWidth = Math.max(1, size * .055);
    ctx.lineJoin = "round";
    ctx.strokeStyle = color.edge;
    ctx.strokeText(text, x, y, width);
  }
  ctx.fillStyle = color.fill;
  ctx.fillText(text, x, y, width);
}
