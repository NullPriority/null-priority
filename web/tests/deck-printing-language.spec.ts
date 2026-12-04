import { expect, test } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

test("@browser-lifecycle keeps the printing language opt-in on its card", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const scopes = new Map<string, boolean>();
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.route("**/api/v1/me/deck-editor/printings?*", async (route) => {
    const query = new URL(route.request().url()).searchParams;
    const name = query.get("name")!;
    const other = query.get("include_other_languages") === "true";
    scopes.set(name, other);
    await route.fulfill({ json: {
      name, cid: name === "Mountain" ? "a3fb7228" : "b2c6aa39",
      mana_cost: "", mana_value: 0, type_line: "Basic Land — " + name, has_more: false,
      printings: [
        { set_name: "English fixture", printing: {
          scryfall_id: "00000000-0000-0000-0000-000000000001", set_code: "tst", collector_number: "1", language: "en",
        }, finishes: ["nonfoil"] },
        ...(other ? [{ set_name: "French fixture", printing: {
          scryfall_id: "00000000-0000-0000-0000-000000000002", set_code: "tst", collector_number: "1", language: "fr",
        }, finishes: ["nonfoil"] }] : []),
      ],
    } });
  });
  await page.goto("/");
  await page.getByTestId("display-name").fill("Printing language reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill("Mainboard:\n1 Mountain\n1 Island");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();

  const editor = workspace.getByRole("region", { name: "Visual deck editor" });
  const browse = editor.getByRole("button", { name: "Browse printings" });
  const mountain = editor.getByRole("button", { name: /copies Mountain Mainboard/ });
  await mountain.focus();
  await mountain.press("Enter");
  await browse.focus();
  await browse.press("Enter");
  const mountainGallery = page.getByRole("dialog", { name: "Printings for Mountain" });
  const toggle = mountainGallery.getByRole("checkbox", { name: "Show alternate languages" });
  await expect(toggle).not.toBeChecked();
  await expect(mountainGallery.getByRole("button", { name: /^English fixture / })).toBeVisible();
  await toggle.focus();
  await toggle.press("Space");
  await expect(toggle).toBeChecked();
  await expect(mountainGallery.getByRole("button", { name: /^French fixture / })).toBeVisible();
  await page.setViewportSize({ width: 1920, height: 1080 });
  await expect(toggle).toBeChecked();
  await page.keyboard.press("Escape");
  await expect(browse).toBeFocused();

  const island = editor.getByRole("button", { name: /copies Island Mainboard/ });
  await island.focus();
  await island.press("Enter");
  await browse.focus();
  await browse.press("Enter");
  const islandGallery = page.getByRole("dialog", { name: "Printings for Island" });
  await expect(islandGallery.getByRole("button", { name: /^English fixture / })).toBeVisible();
  await expect(islandGallery.getByRole("checkbox", { name: "Show alternate languages" })).not.toBeChecked();
  await expect(islandGallery.getByRole("button", { name: /^French fixture / })).toHaveCount(0);
  await expect.poll(() => scopes.get("Island")).toBe(false);
  await page.keyboard.press("Escape");
  await expect(browse).toBeFocused();

  await mountain.focus();
  await mountain.press("Enter");
  await browse.focus();
  await browse.press("Enter");
  await expect(toggle).toBeChecked();
  await expect(mountainGallery.getByRole("button", { name: /^French fixture / })).toBeVisible();
});

test("@browser-lifecycle compares Command Tower printings before applying a draft change", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const localArt = process.env.MTG_DECK_COMPARE_ART_ROOT;
  const cachedImages: Record<string, string> = {
    cmr: "printing-56fc30c7acddb3e644d41c3e947d",
    sld: "printing-53f666a91c7920b507cb6bae7d8c",
  };
  await page.route("**/api/v1/cards/*/image?*", (route) => {
    const edition = new URL(route.request().url()).searchParams.get("edition");
    if (localArt && edition && Object.hasOwn(cachedImages, edition)) {
      return route.fulfill({ contentType: "image/jpeg", path: path.join(localArt, cachedImages[edition], "0-normal.jpg") });
    }
    return route.fulfill({
      contentType: "image/gif",
      body: Buffer.from("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7", "base64"),
    });
  });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.fulfill({ json: {
    name: "Command Tower", cid: "e8065e1d", mana_cost: "", mana_value: 0, type_line: "Land", has_more: false,
    printings: [
      { set_name: "Commander Legends", printing: {
        scryfall_id: "64e72ac3-2b4f-43d8-9708-afe1b67c5d00", set_code: "cmr", collector_number: "479", language: "en",
      }, finishes: ["nonfoil"] },
      { set_name: "Secret Lair Drop", printing: {
        scryfall_id: "bdbf73e9-91ff-4c25-b618-62d652e75587", set_code: "sld", collector_number: "758", language: "en",
      }, finishes: ["nonfoil"] },
    ],
  } }));
  await page.goto("/");
  await page.getByTestId("display-name").fill("Printing comparison reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill("Mainboard:\n1 Command Tower");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const editor = workspace.getByRole("region", { name: "Visual deck editor" });
  const browse = editor.getByRole("button", { name: "Browse printings" });
  const gallery = page.getByRole("dialog", { name: "Printings for Command Tower" });
  const currentLabel = editor.locator(".deck-printing-controls > strong").first();
  await browse.click();
  await gallery.getByRole("button", { name: /Commander Legends.*CMR #479/ }).click();
  await expect(gallery).toBeHidden();
  await expect(currentLabel).toHaveText("CMR #479 · English · Nonfoil");

  async function compare() {
    await browse.click();
    await gallery.getByRole("button", { name: "Compare printings", exact: true }).click();
    const use = gallery.getByRole("button", { name: "Use this printing", exact: true });
    await expect(use).toBeDisabled();
    const alternative = gallery.getByRole("button", { name: /Secret Lair Drop.*SLD #758/ });
    await alternative.focus();
    await alternative.press("Enter");
    await expect(alternative).toHaveAttribute("aria-pressed", "true");
    await expect(gallery).toBeVisible();
    return use;
  }

  await compare();
  const tray = gallery.getByRole("region", { name: "Printing comparison", exact: true });
  const current = tray.getByRole("figure", { name: "Current printing", exact: true });
  const alternate = tray.getByRole("figure", { name: "Comparison printing", exact: true });
  await expect(current).toContainText("CMR #479 · English · Nonfoil");
  await expect(alternate).toContainText("SLD #758 · English · Nonfoil");
  await expect.poll(() => tray.locator("img").evaluateAll((images) =>
    images.filter((image) => image instanceof HTMLImageElement && image.naturalWidth > 0).length)).toBe(2);
  const first = await current.boundingBox();
  const second = await alternate.boundingBox();
  expect(first).not.toBeNull();
  expect(second).not.toBeNull();
  expect(first!.x + first!.width).toBeLessThanOrEqual(second!.x);
  expect(Math.abs(first!.y - second!.y)).toBeLessThanOrEqual(1);
  const geometry = testInfo.outputPath("comparison-geometry.json");
  await mkdir(path.dirname(geometry), { recursive: true });
  await writeFile(geometry, JSON.stringify({
    viewport: { width: 1440, height: 900 }, first, second, approvedLocalArt: Boolean(localArt),
  }, null, 2));
  if (localArt) await gallery.screenshot({ path: testInfo.outputPath("command-tower-printing-comparison.png") });

  await page.keyboard.press("Escape");
  await expect(gallery).toBeHidden();
  await expect(browse).toBeFocused();
  await expect(currentLabel).toHaveText("CMR #479 · English · Nonfoil");
  const use = await compare();
  await use.click();
  await expect(gallery).toBeHidden();
  await expect(browse).toBeFocused();
  await expect(currentLabel).toHaveText("SLD #758 · English · Nonfoil");
});

test("@browser-lifecycle fits eight printings and turns pages with the wheel", async ({ page }) => {
  const printings = Array.from({ length: 10 }, (_, index) => ({
    set_name: "Example printing " + (index + 1),
    printing: { scryfall_id: "fixture-" + index, set_code: "cmd", collector_number: String(index + 1), language: "en" },
    finishes: ["nonfoil"],
  }));
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.fulfill({ json: {
    name: "Command Tower", cid: "e8065e1d", mana_cost: "", mana_value: 0, type_line: "Land", has_more: false, printings,
  } }));
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Printing gallery layout");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill("Mainboard:\n1 Command Tower");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Browse printings" }).click();
  const gallery = page.getByRole("dialog", { name: "Printings for Command Tower" });
  const tiles = gallery.getByRole("list", { name: "Available printings" });
  await expect(tiles.getByRole("button")).toHaveCount(8);
  const body = gallery.locator(".deck-gallery-body");
  for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(viewport);
    await expect.poll(() => body.evaluate((region) => {
      const bounds = region.getBoundingClientRect();
      return [...region.querySelectorAll(".deck-gallery-choice-details")].every((label) => {
        const rect = label.getBoundingClientRect();
        return rect.top >= bounds.top && rect.bottom <= bounds.bottom;
      }) && region.scrollHeight <= region.clientHeight + 1;
    })).toBe(true);
  }
  await body.hover();
  await page.mouse.wheel(0, 120);
  await expect(gallery.getByText("9–10 of 10", { exact: true })).toBeVisible();
  await expect(tiles.getByRole("button")).toHaveCount(2);
  await gallery.getByRole("button", { name: "Previous", exact: true }).click();
  await expect(tiles.getByRole("button")).toHaveCount(8);
});
