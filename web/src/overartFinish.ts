type Rgb = readonly [number, number, number];

const linear = Array.from({ length: 256 }, (_, i) => {
  const value = i / 255;
  return value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4;
});

function luminance([r, g, b]: Rgb) {
  return .2126 * linear[r] + .7152 * linear[g] + .0722 * linear[b];
}

export function chooseManaOutline(samples: Rgb[]): Rgb {
  if (!samples.length) return [224, 215, 202];
  const average = [0, 0, 0];
  for (const [r, g, b] of samples) {
    average[0] += r;
    average[1] += g;
    average[2] += b;
  }
  const gray = (average[0] + average[1] + average[2]) / (3 * samples.length);
  const tint = average.map(value => Math.max(-13, Math.min(13, (value / samples.length - gray) * .12)));
  const background = samples.map(luminance);
  let best: Rgb = [224, 215, 202];
  let bestScore = -Infinity;
  for (const value of [224, 36, 135]) {
    const candidate: Rgb = [Math.round(value + tint[0]), Math.round(value + tint[1]), Math.round(value + tint[2])];
    const light = luminance(candidate);
    const contrast = background.map(pixel => (Math.max(pixel, light) + .05) / (Math.min(pixel, light) + .05));
    contrast.sort((a, b) => a - b);
    const lower = contrast[Math.floor((contrast.length - 1) * .22)];
    const typical = contrast.reduce((total, ratio) => total + Math.min(5, ratio), 0) / contrast.length;
    const score = .64 * lower + .36 * typical;
    if (score > bestScore) {
      bestScore = score;
      best = candidate;
    }
  }
  return best;
}

export function manaOutlineFromArtwork(ctx: CanvasRenderingContext2D, firstCenter: number, y: number,
  diameter: number, step: number, count: number) {
  const radius = diameter * .78;
  const left = Math.max(0, Math.floor(firstCenter - radius));
  const top = Math.max(0, Math.floor(y - radius));
  const right = Math.min(ctx.canvas.width, Math.ceil(firstCenter + (count - 1) * step + radius + 1));
  const bottom = Math.min(ctx.canvas.height, Math.ceil(y + radius + 1));
  const pixels = ctx.getImageData(left, top, right - left, bottom - top);
  const samples: Rgb[] = [];
  for (let pip = 0; pip < count; pip++) {
    for (const ring of [.61, .75]) {
      for (let angle = 0; angle < 12; angle++) {
        const theta = angle * Math.PI / 6;
        const px = Math.round(firstCenter + pip * step + Math.cos(theta) * diameter * ring);
        const py = Math.round(y + Math.sin(theta) * diameter * ring);
        if (px < left || px >= right || py < top || py >= bottom) continue;
        const offset = ((py - top) * pixels.width + px - left) * 4;
        if (pixels.data[offset + 3] < 128) continue;
        samples.push([pixels.data[offset], pixels.data[offset + 1], pixels.data[offset + 2]]);
      }
    }
  }
  return `rgb(${chooseManaOutline(samples).join(", ")})`;
}

export function roundGoldBevel(ctx: CanvasRenderingContext2D, mask: CanvasRenderingContext2D,
  bounds: { left: number; top: number; right: number; bottom: number }) {
  const left = Math.max(0, Math.floor(bounds.left) - 1), top = Math.max(0, Math.floor(bounds.top) - 1);
  const right = Math.min(ctx.canvas.width, Math.ceil(bounds.right) + 1);
  const bottom = Math.min(ctx.canvas.height, Math.ceil(bounds.bottom) + 1);
  const w = right - left, h = bottom - top;
  if (w <= 0 || h <= 0) return;
  const letters = ctx.getImageData(left, top, w, h);
  const coverage = mask.getImageData(left, top, w, h).data;
  const radius = Math.max(1, Math.min(4, Math.round((bounds.bottom - bounds.top) * .067)));
  const alpha = (x: number, y: number) => x >= 0 && x < w && y >= 0 && y < h ? coverage[(y * w + x) * 4 + 3] : 0;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      if (!coverage[i + 3]) continue;
      // Lighting follows the glyph edge across a soft bevel, with the light above and to the left.
      const inner = alpha(x + 1, y + 1) - alpha(x - 1, y - 1);
      const outer = alpha(x + radius, y + radius) - alpha(x - radius, y - radius);
      const light = (.48 * inner + .52 * outer) / 255;
      const shade = Math.abs(light) * coverage[i + 3] / 255 * (light > 0 ? .47 : .34);
      const target = light > 0 ? [255, 246, 192] : [131, 70, 16];
      for (let c = 0; c < 3; c++) letters.data[i + c] += (target[c] - letters.data[i + c]) * shade;
    }
  }
  ctx.putImageData(letters, left, top);
}
