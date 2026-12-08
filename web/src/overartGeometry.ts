import { cardHeightMm, cardWidthMm, portraitPlacement } from "./printPortrait";

export type OverartLetteringLayout = {
  titleLeft: number;
  titleCenterY: number;
  titleHeight: number;
  typeTop: number;
  rulesLeft: number;
  rulesRight: number;
  statsDivider: number;
  sourceDivider?: number;
  manaRight: number;
  manaRow: number;
  subtitleLeft: number;
  subtitleHeight: number;
};

export const defaultOverartLettering: OverartLetteringLayout = {
  titleLeft: 7, titleCenterY: 6.1, titleHeight: 3.6,
  typeTop: 76, rulesLeft: 7.2, rulesRight: 93, statsDivider: 91, manaRight: 93, manaRow: 12,
  subtitleLeft: 7, subtitleHeight: 1.75,
};

export const overartTrimInset = 100 * (1 - 1 / 1.1) / 2;

export function overartTrim(width: number, height: number, inset: number) {
  if (!(inset >= 0 && inset <= 8)) throw new Error("Set the trim inset between 0% and 8% of the expanded canvas.");
  if (inset === 0) return { left: 0, top: 0, width, height };
  const nominal = Math.sqrt(width * height / (cardWidthMm * cardHeightMm)) * (1 - inset / 50);
  const scale = Math.min(nominal, width / cardWidthMm, height / cardHeightMm);
  const trimWidth = cardWidthMm * scale;
  const trimHeight = cardHeightMm * scale;
  return { left: (width - trimWidth) / 2, top: (height - trimHeight) / 2, width: trimWidth, height: trimHeight };
}

function clamp(value: number, minimum: number, maximum: number) {
  return Math.max(minimum, Math.min(maximum, value));
}

function percent(pixel: number, size: number) {
  return Math.round(1000 * pixel / size) / 10;
}

export async function suggestOverartLettering(src: string, defaultRow: number, inset: number) {
  const image = new Image();
  image.src = src;
  await image.decode();
  const canvas = document.createElement("canvas");
  const w = canvas.width = cardWidthMm * 4;
  const h = canvas.height = cardHeightMm * 4;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser could not inspect the blank.");
  const trim = overartTrim(image.naturalWidth, image.naturalHeight, inset);
  const view = portraitPlacement(trim.width, trim.height, w, h);
  ctx.drawImage(image, trim.left, trim.top, trim.width, trim.height, view.left, view.top, view.width, view.height);
  const pixels = ctx.getImageData(0, 0, w, h).data;
  const offset = (x: number, y: number) => (y * w + x) * 4;
  const luminance = (i: number) => .23 * pixels[i] + .65 * pixels[i + 1] + .12 * pixels[i + 2];
  const paper = (i: number) => {
    const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
    return r > 168 && g > 139 && b > 113 && r - b >= 10 && r - g < 64;
  };
  const quietPaper = (i: number) => luminance(i) >= 185;
  const copper = (i: number) => {
    const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
    return r > 116 && r - g > 29 && r - b > 48;
  };
  const rowAverage = (y: number, left: number, right: number, score: (index: number) => number | boolean) => {
    let sum = 0;
    const start = Math.round(left * w), stop = Math.round(right * w);
    for (let x = start; x < stop; x++) sum += Number(score(offset(x, y)));
    return sum / (stop - start);
  };

  const result = { layout: { ...defaultOverartLettering, manaRow: defaultRow }, row: defaultRow };
  let bandBottom = 0, bestEdge = 17;
  for (let y = Math.round(.064 * h); y <= Math.round(.118 * h); y++) {
    if (rowAverage(y - 3, .09, .52, copper) < .52) continue;
    const edge = rowAverage(y - 3, .09, .52, luminance) - rowAverage(y, .09, .52, luminance);
    if (edge > bestEdge) {
      bandBottom = y;
      bestEdge = edge;
    }
  }
  if (bandBottom) {
    let bandTop = Math.max(Math.round(.022 * h), bandBottom - Math.round(.066 * h));
    let bestHighlight = 15;
    for (let y = Math.round(.019 * h); y <= bandBottom - Math.round(.036 * h); y++) {
      if (rowAverage(y + 2, .09, .46, copper) < .54) continue;
      const highlight = rowAverage(y, .09, .46, luminance) - rowAverage(y - 2, .09, .46, luminance);
      if (highlight > bestHighlight) {
        bandTop = y;
        bestHighlight = highlight;
      }
    }
    result.layout.titleCenterY = clamp(percent((bandTop + bandBottom) / 2, h), 4, 9);
    result.layout.titleHeight = clamp(percent(bandBottom - bandTop, h) * .67, 2.4, 3.6);
    let windowTop = bandBottom + Math.round(.032 * h);
    let bestWindowEdge = 15;
    // The left side of the artwork window locates the lower edge of the subtitle lane.
    for (let y = bandBottom + Math.round(.016 * h); y <= Math.min(bandBottom + Math.round(.064 * h), Math.round(.18 * h)); y++) {
      const above = rowAverage(y - 2, .073, .235, copper);
      if (above < .58) continue;
      const below = rowAverage(y + 2, .073, .235, copper);
      const edge = rowAverage(y - 2, .073, .235, luminance) - rowAverage(y, .073, .235, luminance)
        + 28 * (above - below);
      if (edge > bestWindowEdge) {
        windowTop = y;
        bestWindowEdge = edge;
      }
    }
    result.row = clamp(percent((bandBottom + windowTop) / 2, h), 8, 15);
    result.layout.subtitleHeight = clamp(percent(windowTop - bandBottom, h) - .69, 1.05, 1.85);
    result.layout.manaRow = result.row;
  }

  let panelStart = 0;
  for (let y = Math.round(.68 * h); y <= Math.round(.85 * h); y++) {
    if ([0, 3, 6, 9].every(dy => rowAverage(y + dy, .40, .86, paper) > .72)) {
      panelStart = y;
      break;
    }
  }
  if (!panelStart) return result;

  let divider = 0, dividerContrast = 16;
  for (let y = Math.max(panelStart + 27, Math.round(.87 * h)); y <= Math.round(.942 * h); y++) {
    if ([y - 3, y + 3].some(row => rowAverage(row, .4, .89, paper) < .65)) continue;
    const score = (rowAverage(y - 3, .4, .89, luminance) + rowAverage(y + 3, .4, .89, luminance)) / 2
      - rowAverage(y, .4, .89, luminance);
    if (score > dividerContrast) {
      divider = y;
      dividerContrast = score;
    }
  }
  if (divider) result.layout.statsDivider = result.layout.sourceDivider = percent(divider, h);

  if (divider) {
    for (let y = divider + Math.round(.025 * h); y < Math.round(.98 * h); y++) {
      if (rowAverage(y - 3, .36, .82, paper) < .78 || rowAverage(y + 2, .36, .82, paper) >= .35) continue;
      const footerDivider = clamp(percent(y, h) - 3.25, 83, 94.5);
      if (footerDivider > result.layout.statsDivider + 1.15) {
        result.layout.statsDivider = Math.round(footerDivider * 10) / 10;
      }
      break;
    }
  }

  const sampleStart = Math.max(panelStart + 10, Math.round(.825 * h));
  const sampleEnd = Math.min(divider ? divider - 4 : Math.round(.89 * h), sampleStart + 18);
  const panelColumns = (x: number) => {
    let matches = 0, count = 0;
    for (let y = sampleStart; y <= sampleEnd; y += 3) {
      matches += Number(paper(offset(x, y)));
      count++;
    }
    return count > 0 && matches / count >= .8;
  };
  let paperLeft = Math.round(.025 * w), paperRight = Math.round(.975 * w);
  while (paperLeft < .19 * w && !panelColumns(paperLeft)) paperLeft++;
  while (paperRight > .81 * w && !panelColumns(paperRight)) paperRight--;
  const paperInset = 2.2;
  const firstColumn = paperLeft < .16 * w ? clamp(percent(paperLeft, w) + paperInset, 5.2, 11.5) : result.layout.rulesLeft;
  if (paperRight > .86 * w) result.layout.rulesRight = clamp(percent(paperRight, w) - paperInset, 87, 95);
  result.layout.rulesLeft = firstColumn;

  const base = panelStart + Math.round(.014 * h);
  let bestFit = Number.POSITIVE_INFINITY;
  result.layout.typeTop = clamp(percent(base, h), 68, result.layout.statsDivider - 7);
  for (let dy = 0; dy <= Math.round(.035 * h); dy++) {
    const y = base + dy;
    if (percent(y, h) >= result.layout.statsDivider - 8) break;
    for (let x = firstColumn; x <= 23; x += 1.2) {
      const left = x / 100;
      if (![0, 3, 6, 8].every(d =>
        rowAverage(y + d, left, left + .045, quietPaper) >= .92
        && rowAverage(y + d, left + .045, left + .095, quietPaper) >= .88)) continue;
      const shift = dy * 1.35 + (x - firstColumn);
      if (shift < bestFit) {
        result.layout.typeTop = percent(y, h);
        result.layout.rulesLeft = Math.round(x * 10) / 10;
        bestFit = shift;
      }
    }
  }
  if (!Number.isFinite(bestFit)) {
    result.layout.typeTop = clamp(percent(base, h) + 2.4, 68, result.layout.statsDivider - 8);
    result.layout.rulesLeft = Math.max(firstColumn, 12);
  }
  return result;
}
