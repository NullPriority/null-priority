import { cardHeightMm, cardWidthMm } from "./printPortrait.ts";

export type SheetSettings = {
  layout?: "3x3" | "2x4";
  paper?: "letter" | "a4";
  bleedMm?: number;
  bleedEdge?: "mirror" | "black";
};

// All distances here are physical millimetres, measured from the lower left.
// Bleed consumes the existing gutter first. Neighbouring bleeds can touch.
export function sheetLayout({ paper = "letter", layout = "3x3", bleedMm = 0 }: SheetSettings) {
  const [pageWidth, pageHeight] = paper === "a4" ? [210, 297] : [215.9, 279.4];
  const sideways = layout === "2x4";
  const columns = sideways ? 2 : 3;
  const rows = sideways ? 4 : 3;
  const width = sideways ? cardHeightMm : cardWidthMm;
  const height = sideways ? cardWidthMm : cardHeightMm;
  const gap = Math.max(2, 2 * bleedMm);
  const left = (pageWidth - columns * width - (columns - 1) * gap) / 2;
  const bottom = (pageHeight - rows * height - (rows - 1) * gap) / 2;
  // Leave at least 1.5 mm for the outside cut guides on each edge.
  const maxBleed = Math.floor(10 * Math.min(3,
    ((pageWidth - 3) / columns - width) / 2,
    ((pageHeight - 3) / rows - height) / 2,
  ) + 1e-8) / 10;

  function slot(index: number, back = false, offsetX = 0, offsetY = 0) {
    const x = left + (index % columns) * (width + gap);
    const y = bottom + (rows - 1 - Math.floor(index / columns)) * (height + gap);
    return { x: back ? pageWidth - x - width + offsetX : x, y: back ? y + offsetY : y, width, height };
  }

  function problem(offsetX = 0, offsetY = 0) {
    if (!Number.isFinite(bleedMm) || bleedMm < 0 || bleedMm > maxBleed || !Number.isInteger(10 * bleedMm)) {
      return `Use 0 to ${maxBleed} mm of bleed per edge in 0.1 mm steps.`;
    }
    if (![offsetX, offsetY].every(value => Number.isFinite(value) && Math.abs(value) <= 2)) {
      return "Use a back offset between -2 and 2 mm.";
    }
    if (Math.abs(offsetX) + bleedMm > left + 1e-8 || Math.abs(offsetY) + bleedMm > bottom + 1e-8) {
      return "The back extends beyond the paper. Reduce the bleed or back offset.";
    }
    return "";
  }
  return { pageWidth, pageHeight, sideways, columns, rows, capacity: columns * rows,
    width, height, gap, left, bottom, maxBleed, bleedMm, slot, problem };
}
