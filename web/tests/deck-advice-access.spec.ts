import { expect, test } from "@playwright/test";

for (const [review, primer] of [[false, false], [true, false], [false, true], [true, true]]) {
  test("deck tools gate review " + review + " and primer " + primer + " independently", async ({ page }) => {
    await page.route("**/api/v1/me/deck-editor/codex", route => route.fulfill({ json: { review, primer } }));
    await page.goto("/#/decks/new");
    await page.getByTestId("display-name").fill("Advice permissions");
    const access = page.waitForResponse(response => response.url().endsWith("/deck-editor/codex"));
    await page.getByTestId("create-guest").click();
    await access;
    const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
    await expect(workspace).toBeVisible();
    await expect(workspace.locator(".deck-codex-tools")).toHaveCount(review || primer ? 1 : 0);
    await expect(workspace.getByRole("button", { name: "Review deck with Codex" })).toHaveCount(review ? 1 : 0);
    await expect(workspace.getByText("Review methodology and references")).toHaveCount(review ? 1 : 0);
    await expect(workspace.getByRole("button", { name: /Generate primer/ })).toHaveCount(primer ? 1 : 0);
    await expect(workspace.getByRole("region", { name: "Deck primer", exact: true })).toHaveCount(primer ? 1 : 0);
    await expect(workspace.getByText(/generation is unavailable/)).toHaveCount(0);
  });
}

test("existing advice remains readable without generation access", async ({ page }) => {
  await page.route("**/api/v1/me/deck-editor/codex", route => route.fulfill({ json: { review: false, primer: false } }));
  await page.goto("/#/decks/new");
  await page.getByTestId("display-name").fill("Advice reader");
  await page.getByTestId("create-guest").click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await expect(workspace).toBeVisible();
  const id = await page.evaluate(async () => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    const { deck } = await api.saveDeckDraft({
      name: "Advice reader deck",
      primer: { markdown: "Keep an early attacker.", visibility: "private" },
      entries: [{ name: "Krenko, Tin Street Kingpin", quantity: 1, board: "commander" },
        { name: "Mountain", quantity: 99, board: "mainboard" }],
    });
    return deck.id;
  });
  await page.route("**/api/v1/me/decks/*/reviews?*", route => route.fulfill({ json: {
    reviews: [{ id: "1", revision: id, created_at: new Date().toISOString(), decisions: {}, report: {
      thesis: "Advice from a previous review.", brief: "", findings: [], packages: [], skipped_packages: [],
      validation: { starting_count: 100, issues: [] }, proposed_entries: null,
      engine: { commander: "", supply: "", conversion: "", replenishment: "", support: "", finish: "" },
    } }], next_offset: null,
  } }));
  await page.goto("/#/decks/" + id);
  await page.reload();
  await expect(workspace.getByText("Keep an early attacker.")).toBeVisible();
  await expect(workspace.getByText("Advice from a previous review.")).toBeVisible();
  await expect(workspace.locator(".deck-codex-tools")).toHaveCount(0);
  await expect(workspace.getByRole("button", { name: /Edit primer|Suggest replacement|Generate primer|Review deck with Codex/ })).toHaveCount(0);
});
