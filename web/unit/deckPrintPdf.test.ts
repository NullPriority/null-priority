import assert from "node:assert/strict";
import { test } from "node:test";
import { Duplex, PDFDocument, PrintScaling } from "pdf-lib";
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
