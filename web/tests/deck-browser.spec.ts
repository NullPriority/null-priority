import { expect, test, type Locator, type Page } from "@playwright/test";
import { allowArtwork } from "./support/personalModel";

const commander = "The Navigator of the Outer Reaches";
const saved = {
  id: "e".repeat(32), name: "Stargazers " + "Beyond".repeat(12), public: false,
  commanders: [commander], commander_art: [{ name: commander, cid: "a".repeat(32) }],
};
const precon = {
  ...saved, id: "orbit", code: "ORB", year: 2026, total_cards: 100,
  name: "Orbital Expedition " + "Beyond".repeat(10), color_identity: ["U", "B", "G"],
  readiness: { status: "ready", catalog_unresolved_count: 0 },
};

async function openLibrary(page: Page) {
  await page.route("**/api/v1/**", route => {
    const ok = (json: object) => route.fulfill({ json });
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return ok({ card_data: { ready: true } });
      case "/api/v1/me": return ok({ guest: { guest_id: "8".repeat(32), display_name: "Lee", expires_at: "2099-01-01" } });
      case "/api/v1/me/presence": return ok({ invites: [], available: true });
      case "/api/v1/me/table-preferences": return ok({ preferences: {} });
      case "/api/v1/me/decks": return ok({ decks: [saved] });
      case "/api/v1/me/decks/" + saved.id: return ok({
        summary: saved, deck: { ...saved, entries: [{ name: commander, quantity: 1, board: "commander", tags: [] }] },
        card_details: {}, primer: null,
      });
      case "/api/v1/me/deck-editor/share/" + saved.id: return ok({ active: false });
      case "/api/v1/me/deck-follows":
      case "/api/v1/me/deck-likes": return ok({ decks: [{ id: saved.id, deck: saved }] });
      case "/api/v1/public/decks": return ok({ decks: [{ ...saved, creator: "Lee", like_count: 2 }], has_more: false });
      case "/api/v1/precons": return ok({ precons: [precon] });
      case "/api/v1/precons/orbit": return ok({
        ...precon, entries: [], unresolved_cards: [], format_issues: [], preflight: {},
      });
      case "/api/v1/cards/" + saved.commander_art[0].cid + "/image": return route.fulfill({
        contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="420"><circle cx="300" cy="210" r="100" fill="teal"/></svg>',
      });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  await allowArtwork(page);
  const production = process.env.MTG_E2E_PRODUCTION_ROOT === "1" || process.env.VITE_TABLETOP_DUAL_RENDERER === "0";
  await page.goto((production ? "/" : "/tabletop") + "#/decks");
}

async function expectSquare(tile: Locator) {
  await expect(tile).toBeVisible();
  const image = tile.locator("img");
  await expect(image).toHaveAttribute("src", /size=art_crop/);
  await expect(image).toHaveCSS("object-fit", "cover");
  await expect(image).toHaveCSS("object-position", "50% 50%");
  await expect.poll(() => image.evaluate(node => (node as HTMLImageElement).naturalWidth)).toBe(600);
  for (const element of [tile, image]) {
    const bounds = (await element.boundingBox())!;
    expect(Math.abs(bounds.width - bounds.height)).toBeLessThanOrEqual(1);
  }
  expect(await tile.evaluate(node => node.scrollHeight - node.clientHeight)).toBeLessThanOrEqual(1);
}

for (const width of [390, 1440]) {
  test("@browser-lifecycle deck directory stays open across lists until a deck is chosen at " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await openLibrary(page);
    const browser = page.locator(".deck-directory");
    const tabs = browser.getByRole("group", { name: "Your deck lists" });
    const tab = (name: string) => tabs.getByRole("button", { name, exact: true });
    const preconTile = browser.getByRole("link", { name: /Orbital Expedition/ });
    const deckTile = browser.getByRole("link", { name: /Stargazers/ });
    await expect(tab("Saved")).toHaveAttribute("aria-pressed", "true");
    await expectSquare(deckTile);
    for (const name of ["Precons", "Discover", "Precons", "Followed", "Liked", "Saved", "Precons"]) {
      await tab(name).press("Enter");
      await expect(tab(name)).toHaveAttribute("aria-pressed", "true");
      await expect(tab(name)).toBeFocused();
      await expect(page.locator(".deck-workspace-main")).toHaveCount(0);
      await expectSquare(name === "Precons" ? preconTile : deckTile);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    }
    await expect(page).toHaveURL(/#\/decks\/precons$/);
    const filter = browser.getByPlaceholder("Search precons");
    await filter.fill("Orbit");
    await expect(preconTile).toContainText("Ready to play");
    await expect(preconTile).toContainText("Read-only");
    await preconTile.press("Enter");
    await expect(browser).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Save to My Decks" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Back to Precons" })).toBeVisible();
    await page.goBack();
    await expect(filter).toHaveValue("Orbit");
    await expect(preconTile).toBeVisible();
    await tab("Saved").click();
    await deckTile.press("Enter");
    await expect(page.locator(".deck-breadcrumb")).toContainText("Editor");
    if (width === 1440) {
      const lists = page.getByRole("group", { name: "Your deck lists" });
      await lists.getByRole("button", { name: "Discover" }).click();
      await expect(page.getByRole("search", { name: "Discover decks" })).toBeVisible();
      await expect(page.locator(".deck-breadcrumb")).toContainText("Editor");
    }
    await page.getByRole("link", { name: "All decks", exact: true }).click();
    await expect(deckTile).toBeVisible();
    await expect(page.locator(".deck-workspace-main")).toHaveCount(0);
  });
}
