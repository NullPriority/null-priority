import {
  clip, concatTransformationMatrix, degrees, Duplex, endPath, PDFDocument, popGraphicsState, PrintScaling,
  pushGraphicsState, rectangle, rgb, StandardFonts, type PDFFont, type PDFImage, type PDFPage,
} from "pdf-lib";
import { cardHeightMm, cardWidthMm } from "./printPortrait.ts";
import { errorMessage } from "./browserUtils.ts";
import { sheetLayout, type SheetSettings } from "./deckPrintLayout.ts";

const mm = 72 / 25.4;
const width = cardWidthMm * mm;
const height = cardHeightMm * mm;
type Layout = ReturnType<typeof sheetLayout>;

export type PrintImage = { bytes: Uint8Array; type: "image/png" | "image/jpeg" };
export type PrintCard = { name: string; imageKey: string };
export type PrintBack = "none" | "proxying" | "null-priority" | PrintImage;
export type PrintOptions = SheetSettings & {
  title: string; cards: PrintCard[]; back: PrintBack;
  firstSheet?: boolean; backFit?: "stretch" | "cover"; backOffsetX?: number; backOffsetY?: number;
  side?: "front" | "back"; sheetNumber?: number; totalSheets?: number;
};
export function printSlot(index: number, back = false, offsetX = 0, offsetY = 0, layout = sheetLayout({})) {
  const slot = layout.slot(index, back, offsetX, offsetY);
  return { x: slot.x * mm, y: slot.y * mm, width: slot.width * mm, height: slot.height * mm };
}

function marks(page: PDFPage, count: number, layout: Layout) {
  const { columns, left, bottom, bleedMm } = layout;
  const first = layout.slot(0);
  const last = layout.slot(count - 1);
  const rightmost = layout.slot(Math.min(count, columns) - 1);
  const top = first.y + first.height + bleedMm;
  const lower = last.y - bleedMm;
  const right = rightmost.x + rightmost.width + bleedMm;
  const vertical = Math.min(2.4, bottom - bleedMm - .2);
  const horizontal = Math.min(5.5, left - bleedMm - .2);
  function line(x1: number, y1: number, x2: number, y2: number) {
    page.drawLine({ start: { x: x1 * mm, y: y1 * mm }, end: { x: x2 * mm, y: y2 * mm },
      thickness: .6, color: rgb(0, 0, 0) });
  }
  for (let column = 0; column < Math.min(columns, count); column++) {
    const slot = layout.slot(column);
    for (const x of [slot.x, slot.x + slot.width]) {
      line(x, top + .15, x, top + vertical);
      line(x, lower - .15, x, lower - vertical);
    }
  }
  for (let index = 0; index < count; index += columns) {
    const slot = layout.slot(index);
    for (const y of [slot.y, slot.y + slot.height]) {
      line(left - bleedMm - .15, y, left - bleedMm - horizontal, y);
      line(right + .15, y, right + horizontal, y);
    }
  }
}

function addSide(pdf: PDFDocument, layout: Layout, font: PDFFont, label: string, offsetX = 0, offsetY = 0) {
  const points = (size: number) => Number((size * mm).toFixed(6));
  const page = pdf.addPage([points(layout.pageWidth), points(layout.pageHeight)]);
  const style = { font, size: 7, color: rgb(.34, .36, .37) };
  // Use the middle of a card edge so the label never crosses a cut guide.
  const left = layout.left - layout.bleedMm + offsetX;
  if (left >= 4) {
    page.drawText(label, { ...style, x: Math.min(21, (left - .8) * mm), y: (layout.bottom + 5) * mm, rotate: degrees(90) });
  } else if (layout.bottom - layout.bleedMm + offsetY >= 4) {
    page.drawText(label, { ...style, x: (layout.left + 5) * mm, y: 4 });
  }
  return page;
}

// Work in portrait card coordinates for every kind of artwork. The reverse
// rotates the other way so the tops meet after flipping the long paper edge.
function place(page: PDFPage, layout: Layout, index: number, back = false, x = 0, y = 0) {
  const slot = printSlot(index, back, x, y, layout);
  const transform = !layout.sideways ? concatTransformationMatrix(1, 0, 0, 1, slot.x, slot.y)
    : back ? concatTransformationMatrix(0, 1, -1, 0, slot.x + height, slot.y)
    : concatTransformationMatrix(0, -1, 1, 0, slot.x, slot.y + width);
  page.pushOperators(pushGraphicsState(), transform);
}

function drawImage(page: PDFPage, image: PDFImage, bleed: number, edge: SheetSettings["bleedEdge"],
  fit: "contain" | "cover" | "stretch" = "contain") {
  const scale = (fit === "cover" ? Math.max : Math.min)(width / image.width, height / image.height);
  const shape = fit === "stretch" ? { width, height } : image.scale(scale);
  const bounds = { x: -bleed, y: -bleed, width: width + 2 * bleed, height: height + 2 * bleed };
  page.drawRectangle({ ...bounds, color: rgb(.035, .035, .046) });
  // Clip each reflected copy to its strip (or corner) after fitting, so a
  // cropped custom back cannot overwrite the trim or another card.
  const tiles = bleed && edge !== "black" ? [-1, 0, 1] : [0];
  for (const col of tiles) for (const row of tiles) {
    page.pushOperators(pushGraphicsState(),
      rectangle(col < 0 ? -bleed : col * width, row < 0 ? -bleed : row * height,
        col ? bleed : width, row ? bleed : height), clip(), endPath(),
      concatTransformationMatrix(col ? -1 : 1, 0, 0, row ? -1 : 1, col > 0 ? 2 * width : 0, row > 0 ? 2 * height : 0));
    page.drawImage(image, { x: (width - shape.width) / 2, y: (height - shape.height) / 2, ...shape });
    page.pushOperators(popGraphicsState());
  }
}

export async function createDeckPDF(
  options: PrintOptions,
  readImage: (key: string) => Promise<PrintImage>,
  onProgress?: (complete: number, total: number) => void,
): Promise<Uint8Array> {
  const layout = sheetLayout(options);
  const cardsPerSheet = layout.capacity;
  const bleed = layout.bleedMm * mm;
  const cards = options.firstSheet ? options.cards.slice(0, cardsPerSheet) : options.cards;
  if (!cards.length) throw new Error("Add cards to the deck before exporting.");
  const x = options.backOffsetX ?? 0;
  const y = options.backOffsetY ?? 0;
  const problem = layout.problem(x, y);
  if (problem) throw new Error(problem);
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
      const front = addSide(pdf, layout, text, `Sheet ${number}/${totalSheets}  FRONT  |  63 x 88 mm  |  Actual size`);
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
        place(front, layout, index);
        drawImage(front, image, bleed, options.bleedEdge);
        front.pushOperators(popGraphicsState());
        onProgress?.(++done, cards.length);
      }
      marks(front, sheet.length, layout);
    }
    if (options.side === "front" || options.back === "none") continue;

    const reverse = addSide(pdf, layout, text, `Sheet ${number}/${totalSheets}  BACK  |  Flip on long edge`, x, y);
    for (const [index] of sheet.entries()) {
      place(reverse, layout, index, true, x, y);
      if (customBack) {
        drawImage(reverse, customBack, bleed, options.bleedEdge, options.backFit ?? "stretch");
        reverse.pushOperators(popGraphicsState());
        continue;
      }
      const isProxy = options.back === "proxying";
      const base = isProxy ? rgb(.09, .07, .17) : rgb(.035, .13, .11);
      const trim = isProxy ? rgb(.83, .73, .96) : rgb(.63, .88, .73);
      if (bleed) {
        reverse.drawRectangle({ x: -bleed, y: -bleed, width: width + bleed * 2, height: height + bleed * 2,
          color: options.bleedEdge === "black" ? rgb(.035, .035, .046) : base });
      }
      reverse.drawRectangle({ x: 0, y: 0, width, height, color: base });
      reverse.drawRectangle({ x: 7, y: 7, width: width - 14, height: height - 14,
        borderColor: trim, borderWidth: 1 });
      for (const size of [12, 22, 34, 49]) {
        reverse.drawEllipse({ x: width / 2, y: height * .66,
          xScale: size, yScale: size * .66, borderWidth: .75, borderColor: trim });
      }
      const title = isProxy ? "Magic the Proxying" : "Null Priority";
      reverse.drawText(title, { x: (width - textBold.widthOfTextAtSize(title, 15)) / 2,
        y: height * .34, size: 15, font: textBold, color: trim });
      reverse.drawText("P L A Y T E S T   C A R D", { x: width / 2 - 43, y: height * .25,
        size: 7.5, font: text, color: trim });
      reverse.pushOperators(popGraphicsState());
    }
  }
  return pdf.save();
}
