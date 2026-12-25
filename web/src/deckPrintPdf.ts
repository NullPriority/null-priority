import {
  clip, degrees, Duplex, endPath, PageSizes, PDFDocument, popGraphicsState, PrintScaling,
  pushGraphicsState, rectangle, rgb, StandardFonts, type PDFImage, type PDFPage,
} from "pdf-lib";
import { cardHeightMm, cardWidthMm } from "./printPortrait.ts";
import { errorMessage } from "./browserUtils.ts";

const mm = 72 / 25.4;
const [sheetWidth, sheetHeight] = PageSizes.Letter;
const width = cardWidthMm * mm;
const height = cardHeightMm * mm;
const gap = 2 * mm;
const columnPitch = width + gap;
const rowPitch = height + gap;
const left = (sheetWidth - 3 * width - 2 * gap) / 2;
const bottom = (sheetHeight - 3 * height - 2 * gap) / 2;
export const cardsPerSheet = 9;

export type PrintImage = { bytes: Uint8Array; type: "image/png" | "image/jpeg" };
export type PrintCard = { name: string; imageKey: string };
export type PrintBack = "none" | "proxying" | "null-priority" | PrintImage;
export type PrintOptions = {
  title: string; cards: PrintCard[]; back: PrintBack;
  firstSheet?: boolean; backFit?: "stretch" | "cover"; backOffsetX?: number; backOffsetY?: number;
  side?: "front" | "back"; sheetNumber?: number; totalSheets?: number;
};
type Slot = { x: number; y: number; width: number; height: number };

export function printSlot(index: number, back = false, offsetX = 0, offsetY = 0): Slot {
  const x = left + (index % 3) * columnPitch;
  const y = bottom + (2 - Math.floor(index / 3)) * rowPitch;
  return { x: back ? sheetWidth - x - width + offsetX * mm : x,
    y: back ? y + offsetY * mm : y, width, height };
}

function marks(page: PDFPage, count: number) {
  const color = rgb(0, 0, 0);
  const space = .15 * mm;
  const vertical = 2.4 * mm;
  const horizontal = 5.5 * mm;
  const columns = Math.min(3, count);
  const rows = Math.ceil(count / 3);
  const right = left + columns * columnPitch - gap;
  const top = bottom + 3 * rowPitch - gap;
  const lower = top - rows * rowPitch + gap;
  for (let column = 0; column < columns; column++) {
    const edge = left + column * columnPitch;
    for (const x of [edge, edge + width]) {
      page.drawLine({ start: { x, y: top + space }, end: { x, y: top + vertical }, thickness: .6, color });
      page.drawLine({ start: { x, y: lower - space }, end: { x, y: lower - vertical }, thickness: .6, color });
    }
  }
  for (let row = 0; row < rows; row++) {
    const edge = top - row * rowPitch;
    for (const y of [edge, edge - height]) {
      page.drawLine({ start: { x: left - space, y }, end: { x: left - horizontal, y }, thickness: .6, color });
      page.drawLine({ start: { x: right + space, y }, end: { x: right + horizontal, y }, thickness: .6, color });
    }
  }
}

function drawImage(page: PDFPage, image: PDFImage, slot: Slot, fit: "contain" | "cover" | "stretch" = "contain") {
  const { x, y, width: w, height: h } = slot;
  const scale = (fit === "cover" ? Math.max : Math.min)(w / image.width, h / image.height);
  const shape = fit === "stretch" ? { width: w, height: h } : image.scale(scale);
  page.drawRectangle({ x, y, width: w, height: h, color: rgb(.035, .035, .046) });
  page.pushOperators(pushGraphicsState(), rectangle(x, y, w, h), clip(), endPath());
  page.drawImage(image, { x: x + (w - shape.width) / 2, y: y + (h - shape.height) / 2, ...shape });
  page.pushOperators(popGraphicsState());
}

export async function createDeckPDF(
  options: PrintOptions,
  readImage: (key: string) => Promise<PrintImage>,
  onProgress?: (complete: number, total: number) => void,
): Promise<Uint8Array> {
  const cards = options.firstSheet ? options.cards.slice(0, cardsPerSheet) : options.cards;
  if (!cards.length) throw new Error("Add cards to the deck before exporting.");
  const x = options.backOffsetX ?? 0;
  const y = options.backOffsetY ?? 0;
  if (![x, y].every((offset) => Number.isFinite(offset) && Math.abs(offset) <= 2)) {
    throw new Error("Use a back offset between -2 and 2 mm.");
  }
  const pdf = await PDFDocument.create();
  pdf.setTitle(options.title + " — print sheets");
  pdf.setCreator("Null Priority");
  const preferences = pdf.catalog.getOrCreateViewerPreferences();
  preferences.setPrintScaling(PrintScaling.None);
  preferences.setDuplex(Duplex.Simplex);
  const text = await pdf.embedFont(StandardFonts.Helvetica);
  const textBold = await pdf.embedFont(StandardFonts.HelveticaBold);
  const assets = new Map<string, PDFImage>();

  async function embed({ bytes, type }: PrintImage) {
    const image = await (type === "image/png" ? pdf.embedPng(bytes) : pdf.embedJpg(bytes));
    await image.embed();
    return image;
  }

  const customBack = options.side !== "front" && typeof options.back === "object" ? await embed(options.back) : undefined;
  const totalSheets = options.totalSheets ?? Math.ceil(cards.length / cardsPerSheet);
  let done = 0;
  for (let start = 0; start < cards.length; start += cardsPerSheet) {
    const sheet = cards.slice(start, start + cardsPerSheet);
    const number = start / cardsPerSheet + (options.sheetNumber ?? 1);
    if (options.side !== "back") {
      const front = pdf.addPage(PageSizes.Letter);
      front.drawText(`Sheet ${number}/${totalSheets}  FRONT  |  63 x 88 mm  |  Actual size`,
        { x: 21, y: 35, rotate: degrees(90), font: text, size: 7, color: rgb(.34, .36, .37) });
      for (const [index, card] of sheet.entries()) {
        let image = assets.get(card.imageKey);
        if (!image) {
          try {
            image = await embed(await readImage(card.imageKey));
          } catch (cause) {
            const detail = errorMessage(cause, "The image was unavailable.");
            throw new Error(`Couldn’t add ${card.name} to the PDF. ${detail}`);
          }
          assets.set(card.imageKey, image);
        }
        const slot = printSlot(index);
        drawImage(front, image, slot);
        onProgress?.(++done, cards.length);
      }
      marks(front, sheet.length);
    }
    if (options.side === "front" || options.back === "none") continue;

    const reverse = pdf.addPage(PageSizes.Letter);
    reverse.drawText(`Sheet ${number}/${totalSheets}  BACK  |  Flip on long edge`,
      { x: 21, y: 35, rotate: degrees(90), font: text, size: 7, color: rgb(.34, .36, .37) });
    for (const [index] of sheet.entries()) {
      const slot = printSlot(index, true, x, y);
      if (customBack) {
        drawImage(reverse, customBack, slot, options.backFit ?? "stretch");
        continue;
      }
      const isProxy = options.back === "proxying";
      const base = isProxy ? rgb(.09, .07, .17) : rgb(.035, .13, .11);
      const trim = isProxy ? rgb(.83, .73, .96) : rgb(.63, .88, .73);
      reverse.drawRectangle({ ...slot, color: base });
      reverse.drawRectangle({ x: slot.x + 7, y: slot.y + 7, width: width - 14, height: height - 14,
        borderColor: trim, borderWidth: 1 });
      for (const size of [12, 22, 34, 49]) {
        reverse.drawEllipse({ x: slot.x + width / 2, y: slot.y + height * .66,
          xScale: size, yScale: size * .66, borderWidth: .75, borderColor: trim });
      }
      const title = isProxy ? "Magic the Proxying" : "Null Priority";
      reverse.drawText(title, { x: slot.x + (width - textBold.widthOfTextAtSize(title, 15)) / 2,
        y: slot.y + height * .34, size: 15, font: textBold, color: trim });
      reverse.drawText("P L A Y T E S T   C A R D", { x: slot.x + width / 2 - 43, y: slot.y + height * .25,
        size: 7.5, font: text, color: trim });
    }
  }
  return pdf.save();
}
