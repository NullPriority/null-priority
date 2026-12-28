import assert from "node:assert/strict";
import { test } from "node:test";
import { decodePDFRawStream, Duplex, PDFArray, PDFDocument, PDFRawStream, PrintScaling } from "pdf-lib";
import { sheetLayout } from "../src/deckPrintLayout.ts";
import { createDeckPDF, printSlot } from "../src/deckPrintPdf.ts";

const png = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aR90AAAAASUVORK5CYII=", "base64",
);
const point = 72 / 25.4;

test("Letter print slots keep 2 mm gaps and mirror positions across the long edge", () => {
  for (let index = 0; index < 9; index++) {
    const front = printSlot(index);
    const back = printSlot(index, true, 1.5, -.4);
    assert.equal(front.width, 63 * point);
    assert.equal(front.height, 88 * point);
    if (index % 3 < 2) assert.ok(Math.abs(front.x + front.width + 2 * point - printSlot(index + 1).x) < 1e-9);
    if (index < 6) assert.ok(Math.abs(front.y - printSlot(index + 3).y - front.height - 2 * point) < 1e-9);
    assert.ok(Math.abs(front.x + back.x + front.width - 612 - 1.5 * point) < 1e-9);
    assert.ok(Math.abs(back.y - front.y + .4 * point) < 1e-9);
  }
});

test("bleed expands gutters without moving the cut inside the image or past the paper", () => {
  for (const paper of ["letter", "a4"] as const) for (const layout of ["3x3", "2x4"] as const) {
    const limit = paper === "letter" && layout === "3x3" ? 2 : 3;
    for (const bleedMm of [0, .5, 1, 1.1, limit]) {
      const grid = sheetLayout({ paper, layout, bleedMm });
      assert.equal(grid.problem(), "");
      assert.equal(grid.maxBleed, limit);
      assert.equal(grid.capacity, layout === "2x4" ? 8 : 9);
      assert.equal(grid.gap, Math.max(2, bleedMm * 2));
      for (let i = 0; i < grid.capacity; i++) {
        const front = printSlot(i, false, 0, 0, grid);
        const back = printSlot(i, true, .5, -.4, grid);
        assert.equal(front.width, (layout === "2x4" ? 88 : 63) * point);
        assert.equal(front.height, (layout === "2x4" ? 63 : 88) * point);
        assert.ok(Math.abs(front.x + front.width + back.x - (grid.pageWidth + .5) * point) < 1e-8);
        assert.ok(Math.abs(back.y - front.y + .4 * point) < 1e-8);
        for (const slot of [front, back]) {
          assert.ok(Math.min(slot.x, slot.y) >= bleedMm * point);
          assert.ok(slot.x + slot.width <= (grid.pageWidth - bleedMm) * point);
          assert.ok(slot.y + slot.height <= (grid.pageHeight - bleedMm) * point);
        }
      }
    }
  }
});

test("sideways sheets rotate eight fronts, pair a partial sheet, and cap first-sheet reads", async () => {
  const cards = Array.from({ length: 9 }, (_, i) => ({ name: "Card", imageKey: String(i) }));
  const options = { title: "Test", back: "null-priority", layout: "2x4", paper: "a4", bleedMm: 3, cards } as const;
  const keys: string[] = [];
  const read = async (key: string) => {
    keys.push(key);
    return { type: "image/png", bytes: png } as const;
  };
  const first = await PDFDocument.load(await createDeckPDF({ ...options, firstSheet: true }, read));
  assert.equal(first.getPageCount(), 2);
  assert.deepEqual(keys, cards.slice(0, 8).map(card => card.imageKey));
  const full = await PDFDocument.load(await createDeckPDF(options, read));
  assert.equal(full.getPageCount(), 4);
  const operators = full.getPages().map(page => {
    const contents = page.node.Contents();
    assert.ok(contents instanceof PDFArray);
    return new TextDecoder().decode(decodePDFRawStream(contents.lookup(0, PDFRawStream)).decode());
  });
  assert.deepEqual(operators.map(stream => stream.match(/^0 -1 1 0 .* cm$/gm)?.length ?? 0), [8, 0, 1, 0]);
  assert.deepEqual(operators.map(stream => stream.match(/^0 1 -1 0 .* cm$/gm)?.length ?? 0), [0, 8, 0, 1]);
  // A reflected face draws the original plus four edges and four corners.
  assert.equal(operators[0].match(/ Do$/gm)?.length, 8 * 9);
  for (const page of full.getPages()) {
    assert.ok(Math.abs(page.getWidth() - 210 * point) < 1e-5);
    assert.ok(Math.abs(page.getHeight() - 297 * point) < 1e-5);
  }
  keys.length = 0;
  const manual = await PDFDocument.load(await createDeckPDF({ ...options, side: "back", cards: cards.slice(8),
    sheetNumber: 2, totalSheets: 2 }, read));
  assert.equal(manual.getPageCount(), 1);
  assert.deepEqual(keys, []);
});

test("out-of-bounds bleed or shifted backs fail before reading artwork", async () => {
  const options = { title: "Test", back: "proxying", cards: [{ name: "Card", imageKey: "a" }] } as const;
  const read = async () => assert.fail("unexpected image load");
  for (const bleedMm of [-.1, .15, 2.1, Infinity, NaN]) {
    await assert.rejects(createDeckPDF({ ...options, bleedMm }, read), /bleed/);
  }
  await assert.rejects(createDeckPDF({ ...options, layout: "2x4", bleedMm: 3, backOffsetY: -2 }, read), /paper/);
  await assert.rejects(createDeckPDF({ ...options, paper: "a4", bleedMm: 3, backOffsetX: 2 }, read), /paper/);
});

test("duplex export keeps a partial sheet paired and only embeds repeated art once", async () => {
  const cards = Array.from({ length: 10 }, (_, index) => ({ name: "Card " + index, imageKey: "same" }));
  let loads = 0;
  const read = async () => {
    loads++;
    return { bytes: png, type: "image/png" } as const;
  };
  const options = { title: "Fixture deck", cards, back: { bytes: png, type: "image/png" } } as const;
  const full = await PDFDocument.load(await createDeckPDF(options, read));
  assert.equal(loads, 1);
  assert.equal(full.getPageCount(), 4);
  assert.equal(full.catalog.getViewerPreferences()?.getPrintScaling(), PrintScaling.None);
  assert.equal(full.catalog.getViewerPreferences()?.getDuplex(), Duplex.Simplex);
  const testSheet = await PDFDocument.load(await createDeckPDF({ ...options, firstSheet: true }, read));
  assert.equal(testSheet.getPageCount(), 2);
  const simplex = await PDFDocument.load(await createDeckPDF({ ...options, back: "none" }, read));
  assert.equal(simplex.getPageCount(), 2);
  assert.equal(simplex.catalog.getViewerPreferences()?.getDuplex(), Duplex.Simplex);
});

test("PDF order leads with every commander and keeps original artwork indices", async () => {
  const { orderedDeckRows, sortDeckRows } = await import("../src/deckReviewLayout.ts");
  const entries = [
    ["Mountain", "mainboard", "Basic Land", 0], ["Relic 10", "mainboard", "Artifact", 1],
    ["Relic 2", "mainboard", "Artifact", 5], ["Goblin", "tokens", "Token Creature", 0],
    ["Zeta", "commander", "Legendary Creature", 1], ["Alpha", "commander", "Legendary Creature", 4],
    ["Relic 2", "mainboard", "Artifact", 5], ["Ornithopter", "mainboard", "Artifact Creature", 0],
  ] as const;
  const cards = entries.map(([name, board], i) => ({ name, board, tags: [], quantity: i ? 1 : 12 }));
  const details = Object.fromEntries(entries.map(([name, , type_line, mana_value]) =>
    [name, { type_line, mana_value, cid: name, mana_cost: "" }]));
  const printed = orderedDeckRows(cards, details);
  assert.deepEqual(printed.map(row => row.index), [5, 4, 7, 2, 6, 1, 0, 3]);
  const displayed = sortDeckRows(cards.map((value, index) => ({ value, index })), "type", details, [], () => undefined);
  assert.deepEqual(printed, displayed);
  assert.equal(cards[0].name, "Mountain");
  assert.equal(printed.flatMap(({ value }) => Array(value.quantity).fill(value.name)).length, 19);
});
