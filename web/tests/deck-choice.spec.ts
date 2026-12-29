import { expect, test, type Locator, type Page } from "@playwright/test";

const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
async function frame(page: Page, gallery: Locator, name: string) {
  const tiles = gallery.locator("[data-deck-choice]");
  await expect(tiles.first()).toBeVisible();
  await expect.poll(() => tiles.first().locator(".deck-art img").evaluateAll(images =>
    images.length > 0 && images.every(image => (image as HTMLImageElement).complete))).toBe(true);
  const measured = await tiles.first().evaluate(tile => {
    const rect = tile.getBoundingClientRect();
    const pane = tile.querySelector(".deck-art")!.getBoundingClientRect();
    const copy = tile.querySelector(".deck-choice-copy")!.getBoundingClientRect();
    return { radius: parseFloat(getComputedStyle(tile).borderTopLeftRadius), ratio: rect.width / rect.height,
      cropped: Math.abs(rect.width - pane.width) + Math.abs(rect.height - pane.height),
      inside: copy.bottom <= pane.bottom + 1 && copy.top > pane.top, width: rect.width };
  });
  expect(measured.radius).toBeGreaterThan(8);
  expect(measured.ratio).toBeGreaterThan(1.08);
  expect(measured.ratio).toBeLessThan(1.5);
  expect(measured.cropped).toBeLessThan(5);
  expect(measured.inside).toBe(true);
  const overlaps = await tiles.evaluateAll(items => {
    const rects = items.map(item => item.getBoundingClientRect());
    return rects.some((a, i) => rects.some((b, j) => j < i && Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
      && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1));
  });
  expect(overlaps).toBe(false);
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  if (evidence) {
    await page.mouse.move(3, 5);
    await page.screenshot({ path: evidence + "/" + name + ".png", animations: "disabled",
      mask: [page.getByTestId("room-invite")], maskColor: "#14262b" });
  }
}

test("The lobby and duel share the same full-art, keyboard-selectable commander tiles", async ({ page }) => {
  test.skip(process.env.MTG_LOCAL_AI_LIVE !== "1", "Uses actual saved starters and card art");
  test.setTimeout(190000);
  await page.setViewportSize({ width: 1536, height: 960 });
  await page.goto("/duel");
  const duel = page.getByTestId("duel").getByRole("region", { name: "Your deck" });
  const first = duel.locator("[data-deck-choice]").first();
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => duel.locator(".deck-art img").evaluateAll(images =>
    images.filter(image => (image as HTMLImageElement).complete).length)).toBe(6);
  await frame(page, duel, "duel-picker");
  await page.setViewportSize({ width: 390, height: 844 });
  await frame(page, duel, "duel-phone");
  await page.setViewportSize({ width: 1536, height: 960 });
  await page.getByRole("button", { name: /Show all 13/ }).click();
  await expect(duel.locator("[data-deck-choice]")).toHaveCount(13);
  await duel.locator("[data-deck-choice]").last().scrollIntoViewIfNeeded();
  if (evidence) {
    await expect.poll(() => duel.locator(".deck-art img").evaluateAll(images =>
      images.filter(image => (image as HTMLImageElement).complete).length)).toBe(13);
    await page.screenshot({ path: evidence + "/duel-all.png", animations: "disabled", fullPage: true });
  }
  await page.getByRole("button", { name: "Back to home" }).click();
  await page.getByTestId("display-name").fill("Tess");
  await page.getByTestId("create-guest").click();
  await expect(page.getByTestId("lobby-profile")).toBeVisible();
  // Save the same lists through the editor in this disposable server.
  const ids = await page.evaluate(async () => {
    const module = "/src/api.ts";
    const { api, request } = await import(module);
    const { decks } = await request("/api/v1/local-ai/decks");
    const ids: string[] = [];
    for (const row of decks.slice(0, 6).reverse()) {
      const entries = row.list.split("\n").map((line: string) => {
        const space = line.indexOf(" ");
        return { name: line.slice(space + 1), quantity: Number(line.slice(0, space)), board: "mainboard" };
      });
      entries.unshift({ name: row.commander, quantity: 1, board: "commander" });
      const { deck } = await api.saveDeckDraft({ name: row.name, public: false, bracket: row.bracket, entries });
      ids.unshift(deck.id);
    }
    return ids;
  });
  await page.getByTestId("create-room").click();
  const panel = page.locator(".room-deck-picker");
  const gallery = panel.getByRole("group", { name: "Saved decks" });
  await expect(gallery.locator("[data-deck-choice]")).toHaveCount(6);
  const choice = gallery.getByRole("button", { name: /The Runebinder/ });
  await choice.focus();
  await choice.press("Enter");
  await expect(choice).toHaveAttribute("aria-pressed", "true");
  await expect(panel.getByLabel("Select saved deck")).toHaveValue(ids[0]);
  await panel.locator("h2").click();
  await panel.evaluate(el => el.scrollIntoView({ block: "start" }));
  await expect.poll(() => gallery.locator(".deck-art img").evaluateAll(images =>
    images.filter(image => (image as HTMLImageElement).complete).length)).toBe(6);
  await frame(page, gallery, "lobby-picker");
  if (evidence) await panel.screenshot({ path: evidence + "/lobby-decks.png", animations: "disabled" });
  await page.setViewportSize({ width: 390, height: 844 });
  await panel.evaluate(el => el.scrollIntoView({ block: "start" }));
  await frame(page, gallery, "lobby-phone");
  await page.setViewportSize({ width: 1280, height: 720 });
  await panel.evaluate(el => el.scrollIntoView({ block: "start" }));
  await frame(page, gallery, "lobby-720");
});
