import { expect, test } from "@playwright/test";

test("Meridian keeps one library, one details panel and starts private drafts", async ({ page }) => {
  page.setDefaultTimeout(9000);
  const id = "e".repeat(32);
  const deck = { id, name: "Vivi’s Spellbook", commanders: ["Vivi Ornitier"], public: false, draft: { revision: 2 } };
  const entries = ["Vivi Ornitier", "Sol Ring", "Brainstorm", "Island"].map((name, index) => ({
    name, board: index ? "mainboard" : "commander", tags: [], quantity: index === 3 ? 22 : 1,
  }));
  await page.route("**/api/v1/**", (route) => {
    const success = (json: object) => route.fulfill({ json });
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return success({ card_data: { ready: true } });
      case "/api/v1/me": return success({ guest: { guest_id: "8".repeat(32), display_name: "Lee", expires_at: "2099-01-01" } });
      case "/api/v1/me/presence": return success({ invites: [], available: true });
      case "/api/v1/me/table-preferences": return success({ preferences: {} });
      case "/api/v1/me/decks": return success({ decks: [deck] });
      case "/api/v1/me/decks/" + id: return success({ summary: deck, deck: { ...deck, entries }, card_details: {}, primer: null });
      case "/api/v1/me/decks/" + id + "/artwork": return success({
        deck_revision: id, cards: entries.map((entry, index) => ({
          name: entry.name, faces: [entry.name], oracle: String(index + 1).repeat(32), entry_indices: [index],
        })), revisions: [], candidates: [], selected_revision: null,
      });
      case "/api/v1/me/deck-follows": return success({ decks: [] });
      case "/api/v1/public/decks": return success({ decks: [], has_more: false });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  const editor = page.getByRole("region", { name: "Deck workspace", exact: true });
  const library = page.getByRole("complementary", { name: "Your decks" });
  const fit = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  const shot = async (name: string) => {
    if (process.env.NP_FLOW) await page.screenshot({ path: process.env.NP_FLOW + "/" + name + ".png" });
  };
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/tabletop#/decks");
  await expect(library.getByRole("link", { name: /Vivi’s Spellbook/ })).toBeVisible();
  await expect(editor).toHaveCount(0);
  await fit();
  await library.getByRole("link", { name: "New deck" }).click();
  await expect(editor.getByRole("button", { name: "Paste link" })).toBeVisible();
  await shot("new-deck-mobile");
  await editor.getByRole("button", { name: "Paste list or file" }).click();
  await expect(editor.getByLabel("Deck text or Null Priority JSON")).toBeVisible();
  await editor.locator(".deck-properties summary").click();
  await expect(editor.getByRole("checkbox", { name: "List publicly in Discover" })).not.toBeChecked();
  await fit();
  await editor.getByRole("button", { name: "Build from scratch" }).click();
  await expect(editor.getByRole("searchbox", { name: "Find a card" })).toBeVisible();
  await page.getByRole("link", { name: "All decks", exact: true }).click();
  await library.getByRole("button", { name: "Discover" }).click();
  await expect(library.getByText("No public decks yet.")).toBeVisible();
  await page.setViewportSize({width:1440, height:900});
  await expect.poll(() => library.getByRole("search",{name:"Discover decks"}).evaluate(form=>form.clientWidth)).toBeGreaterThan(900);
  await page.setViewportSize({width:390, height:844});
  await library.getByRole("button", { name: "Followed" }).click();
  await expect(library.getByText("You aren’t following any decks yet.")).toBeVisible();
  await library.getByRole("button", { name: "Saved" }).click();
  await library.getByRole("link", { name: /Vivi’s Spellbook/ }).click();
  await expect(editor.getByRole("button", { name: "Save privately" })).toBeVisible();
  await expect(editor.getByRole("button", { name: "Start invite-only table" })).toBeVisible();
  const sharing = editor.locator(".deck-distribution > summary");
  await sharing.click();
  await expect(editor.getByText("Saved revision 2 · Private")).toBeVisible();
  await expect(editor.getByRole("button", { name: "Copy owner URL" })).toBeVisible();
  await sharing.click();
  await expect(editor.getByRole("list", { name: "Deck entries" }).getByRole("button", { name: /^Artwork for/ })).toHaveCount(0);
  await expect(editor.getByRole("region", { name: "Selected card" }).getByRole("button", { name: /^Artwork for/ })).toHaveCount(1);
  const appearance = editor.locator(".deck-inline-style > summary");
  await appearance.click();
  await expect(editor.getByRole("region", { name: "Vivi’s Spellbook" })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await fit();
  await appearance.click();
  await editor.getByRole("button", { name: "Deck overview" }).click();
  await expect(editor.getByRole("heading", { name: "Deck overview" })).toBeVisible();
  await expect(editor.getByRole("region", { name: "Selected card" })).toHaveCount(0);
  await editor.getByRole("list", { name: "Deck entries" }).getByRole("button", { name: /copies Island/ }).click();
  await expect(editor.getByRole("region", { name: "Selected card" })).toBeFocused();
  await editor.getByRole("button", { name: "Back to cards" }).click();
  await expect(editor.getByLabel("Quantity", { exact: true })).toHaveValue("22");
  for (const width of [320, 390, 768, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.evaluate(() => scrollTo(0, 0));
    if (width === 1440 || width === 390) await shot("deck-flow-" + width);
    await fit();
  }
  await page.getByRole("button", { name: "Hide library" }).click();
  await expect(library).toBeHidden();
  await page.getByRole("button", { name: "Show library" }).click();
  await expect(library).toBeVisible();
});
