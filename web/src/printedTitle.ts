export type TitleBounds = { left: number; top: number; right: number; bottom: number };

export const overframeTitleBounds: TitleBounds = { left: 7.2, top: 5.9, right: 83.2, bottom: 11.1 };

function clampUnit(value: number) {
  return Math.max(0, Math.min(value, 1));
}

export function extractPrintedGoldTitle(source: HTMLImageElement, target: CanvasRenderingContext2D, bounds: TitleBounds) {
  if (Object.values(bounds).some(value => !Number.isFinite(value) || value < 0 || value > 100)
    || bounds.left >= bounds.right || bounds.top >= bounds.bottom) {
    throw new Error("Enter the edges of the original title as percentages of the card.");
  }
  if (bounds.bottom - bounds.top > 16) throw new Error("Narrow the crop to the original title band.");
  const { naturalWidth: sw, naturalHeight: sh } = source;
  if (Math.abs(sw / sh - target.canvas.width / target.canvas.height) > .015) {
    throw new Error("Use the matching source printing with the same card proportions as the backing.");
  }
  if (sw * sh > 8_000_000 || sw > 4096 || sh > 4096) throw new Error("The original printing exceeds the artwork size limit.");
  const left = Math.floor(sw * bounds.left / 100), top = Math.floor(sh * bounds.top / 100);
  const width = Math.ceil(sw * bounds.right / 100) - left;
  const height = Math.ceil(sh * bounds.bottom / 100) - top;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser could not read the original title.");
  ctx.drawImage(source, -left, -top);
  const sourcePixels = ctx.getImageData(0, 0, width, height).data;
  const isolated = ctx.createImageData(width, height);

  // Find gold ink close to a dark keyline. Include only nearby outline pixels,
  // so the embossing and illustration outside the glyphs retain clear alpha.
  const cores = new Uint8Array(width * height);
  const radius = Math.max(2, Math.min(8, sh * .0029));
  const extent = Math.ceil(radius);
  const nearby: { x: number; y: number; distance: number }[] = [];
  for (let y = -extent; y <= extent; y++) {
    for (let x = -extent; x <= extent; x++) {
      const distance = Math.hypot(x, y);
      if (distance <= radius) nearby.push({ x, y, distance });
    }
  }
  nearby.sort((first, second) => first.distance - second.distance);
  let coreCount = 0;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      const [r, g, b, a] = sourcePixels.subarray(i, i + 4);
      const yellow = g - b;
      if (a < 200 || r < 155 || g < 143 || yellow < 68 || r - g > yellow * .65) continue;
      const outlined = nearby.some(offset => {
        const nx = x + offset.x, ny = y + offset.y;
        if (nx < 0 || nx >= width || ny < 0 || ny >= height) return false;
        const p = (ny * width + nx) * 4;
        return sourcePixels[p] < 100 && sourcePixels[p + 1] < 94 && sourcePixels[p + 2] < 116;
      });
      if (outlined) {
        cores[i / 4] = 1;
        coreCount++;
      }
    }
  }
  if (coreCount < width) throw new Error("The selected area does not contain a clear dark-outlined gold title. Check the crop.");

  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const nearest = nearby.find(offset => {
        const nx = x + offset.x, ny = y + offset.y;
        return nx >= 0 && nx < width && ny >= 0 && ny < height && cores[ny * width + nx];
      });
      if (!nearest) continue;
      const i = (y * width + x) * 4;
      const [r, g, b, a] = sourcePixels.subarray(i, i + 4);
      const darkInk = clampUnit((132 - Math.max(r * .9, g, b * .85)) / 45);
      const goldInk = Math.min(clampUnit((g - b - 29) / 40),
        clampUnit((g - b - 1.18 * Math.max(0, r - g) - 26) / 50),
        clampUnit((2.25 - nearest.distance) / 1.15));
      const proximity = clampUnit((radius + .22 - nearest.distance) / 1.35);
      const alpha = nearest.distance === 0 ? 1 : Math.max(goldInk, darkInk) * proximity;
      if (alpha < .02) continue;
      isolated.data.set([r, g, b, Math.round(a * alpha)], i);
    }
  }
  ctx.putImageData(isolated, 0, 0);
  const scaleX = target.canvas.width / sw, scaleY = target.canvas.height / sh;
  target.imageSmoothingQuality = "high";
  target.drawImage(canvas, left * scaleX, top * scaleY, width * scaleX, height * scaleY);
}
