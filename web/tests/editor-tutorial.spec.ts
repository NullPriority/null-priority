import { expect, test } from "@playwright/test";

for (const review of [false, true]) {
  test(`@browser-lifecycle Krenko practice edits stay separate from saved decks (review access ${review})`, async ({ page }) => {
    await page.setViewportSize({ width: review ? 1366 : 1920, height: review ? 768 : 1080 });
    await page.goto("/tabletop");
    await page.getByTestId("display-name").fill("Deck student");
    await page.getByTestId("create-guest").click();
    await page.getByRole("link", { name: "Tutorials", exact: true }).click();

    const requests: string[] = [];
    await page.route(/\/api\/v1\/me\/deck/, async route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      requests.push(path);
      if (path.endsWith("/codex")) return route.fulfill({ json: { review, primer: false } });
      if (path.endsWith("/codex/review") || path.endsWith("/check")) {
        const draft = request.postDataJSON();
        expect(draft.previous_id).toBeUndefined();
        expect(draft.review_revision).toBeUndefined();
        expect(draft.entries.reduce((sum: number, row: { quantity: number }) => sum + row.quantity, 0)).toBe(100);
        if (path.endsWith("/check")) return route.fulfill({ json: {
          issues: [], legality_issues: [], preflight: { card_rules_ready: true },
        } });
        return route.fulfill({ json: {
          thesis: "Practice review response", brief: draft.brief, findings: [], packages: [], skipped_packages: [],
          validation: { starting_count: 100, issues: [] }, proposed_entries: null,
          engine: { commander: "", supply: "", conversion: "", replenishment: "", support: "", finish: "" },
        } });
      }
      return route.abort();
    });
    const button = (name: string | RegExp) => page.getByRole("button", { name, exact: typeof name === "string" });
    const advance = button(/Continue →/);
    await page.getByRole("link", { name: "Build a deck", exact: true }).click();
    await button(/Goblin Chieftain/).click();
    await expect(advance).toBeDisabled();
    await expect(page.getByText(/isn’t legendary/)).toBeVisible();
    await button(/Krenko, Mob Boss/).click();
    await advance.click();
    await page.getByLabel("Find a card", { exact: true }).fill("krenko");
    await page.getByRole("combobox", { name: /Add to section/ }).selectOption("commander");
    await button("Add Krenko, Mob Boss to Commander").click();
    await advance.click();
    await button("Interaction").click();
    await expect(page.getByText(/Sol Ring lets you cast/)).toBeVisible();
    await button("Reset step").click();
    await button("Ramp").click();
    await button(/Lightning Bolt/).click();
    await button("Interaction").click();
    await button(/Thrill of Possibility/).click();
    await button("Draw").click();
    await expect(advance).toBeDisabled();
    await button(/Goblin Instigator/).click();
    await page.getByLabel("Tags", { exact: true }).fill("Threat");
    await page.getByLabel("Group by tags").check();
    await expect(page.getByRole("list", { name: "Interaction" })).toContainText("Lightning Bolt");
    await advance.click();
    await button(/Midrange/).click();
    await expect(button(/Fill the deck/)).toBeDisabled();
    await button(/Aggro/).click();
    await button(/Fill the deck/).click();
    await expect(page.getByText("100 cards in deck")).toBeVisible();
    await expect(advance).toBeDisabled();
    await button(/Lightning Bolt/).click();
    await page.getByLabel("Quantity", { exact: true }).fill("1");
    await page.getByLabel("Filter cards, types, and tags").fill("mountain");
    await button(/Mountain/).click();
    await page.getByLabel("Quantity", { exact: true }).fill("36");
    await advance.click();
    await page.locator(".deck-opening-hand summary").click();
    await button("Sample seven cards").click();
    await expect(page.getByRole("list", { name: "Sample hand" }).getByRole("listitem")).toHaveCount(7);
    expect(requests).toEqual([]);
    await advance.click();
    const api = "/api/v1/me/deck-editor/";
    const ask = button("Review deck with Codex");
    if (review) await expect(ask).toBeDisabled();
    else await expect(page.getByRole("heading", { name: "Ask for a second opinion" })).toHaveCount(0);
    await expect.poll(() => requests).toEqual([api + "codex"]);
    await button("Check legality and card coverage").click();
    await expect(page.getByText("Commander legality passed.")).toBeVisible();
    if (review) {
      await page.getByLabel(/Send the practice list/).check();
      expect(requests).toEqual([api + "codex", api + "check"]);
      await ask.click();
      await expect(page.getByText("Practice review response")).toBeVisible();
    } else await expect(ask).toHaveCount(0);
    await page.getByText("View tagged list").click();
    await expect(page.getByLabel("Completed deck list")).toHaveValue(/36 Mountain \(woe\) 265 #Land/i);
    expect(requests).toEqual([api + "codex", api + "check", ...(review ? [api + "codex/review"] : [])]);
    await button(/Finish →/).click();
    await expect(page.getByRole("link", { name: "Tutorials", exact: true })).toBeVisible();
  });
}
