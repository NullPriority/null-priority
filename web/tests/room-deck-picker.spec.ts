import { expect, test, type Page } from "@playwright/test";

const commander = "Yargle and Multani";

async function openRoom(page: Page, name: string) {
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await page.getByTestId("room-size").selectOption("2");
  await page.getByTestId("create-room").click();
  return page.getByRole("region", { name: "Validate your deck" });
}

async function submitDeck(page: Page) {
  const submit = page.getByTestId("submit-deck");
  const [response] = await Promise.all([
    page.waitForResponse((item) => /\/api\/v1\/rooms\/[^/]+\/deck$/.test(item.url()) && item.request().method() === "PUT"),
    submit.click(),
  ]);
  expect(response.ok(), await response.text()).toBe(true);
  return response.request().postDataJSON();
}

test("room picker keeps submit reachable while a pasted deck is entered and reopened visually", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 525 });
  const picker = await openRoom(page, "Phone deck picker");
  const submit = page.getByTestId("submit-deck");
  const paste = picker.getByTestId("deck-paste-toggle");
  await expect(picker.getByLabel("Public deck URL")).toBeVisible();
  await expect(picker.getByLabel("Select saved deck")).toBeVisible();
  for (const field of ["deck-name", "deck-list", "commander-name"]) await expect(picker.getByTestId(field)).toBeHidden();
  await expect(submit).toBeDisabled();
  await expect(submit).toBeInViewport({ ratio: 1 });
  await expect(page.getByTestId("room-action-bar")).toHaveCSS("position", "sticky");

  await paste.press("Enter");
  await picker.getByTestId("deck-name").fill("Phone pasted deck");
  await picker.getByTestId("commander-name").fill(commander);
  const list = picker.getByTestId("deck-list");
  await list.evaluate((node) => node.scrollIntoView({ block: "center" }));
  await list.click({ position: { x: 12, y: 12 } });
  await list.fill("99 Swamp");
  await expect(submit).toBeInViewport({ ratio: 1 });
  const button = (await submit.boundingBox())!;
  const start = (await page.getByTestId("start-game").boundingBox())!;
  expect(button.y + button.height).toBeLessThan(start.y);
  const roomWidth = await page.evaluate(() => ({
    contents: document.documentElement.scrollWidth, viewport: document.documentElement.clientWidth,
  }));
  expect(roomWidth.contents).toBeLessThanOrEqual(roomWidth.viewport);
  await paste.click();
  await expect(list).toBeHidden();
  await expect(submit).toBeEnabled();
  const submitted = await submitDeck(page);
  expect(submitted.decklist).toBe("99 Swamp");
  await expect(page.getByTestId("deck-ready-summary")).toContainText("Phone pasted deck");
  await page.getByTestId("unready-deck").click();
  const editor = picker.locator(".visual-deck-editor");
  await expect(editor.getByRole("button", { name: "99 copies Swamp Mainboard" })).toBeVisible();
  await expect(list).toBeHidden();
  await picker.getByRole("button", { name: "Edit as text" }).click();
  await expect(list).toHaveValue(/99 Swamp/);
  await picker.getByRole("button", { name: "Edit visually", exact: true }).click();
  await expect(editor.getByRole("button", { name: "99 copies Swamp Mainboard" })).toBeVisible();
  await expect(submit).toBeInViewport({ ratio: 1 });
  const select = picker.getByLabel("Select saved deck");
  await select.selectOption({ label: "Phone pasted deck" });
  const savedId = await select.inputValue();
  expect((await submitDeck(page)).saved_deck_id).toBe(savedId);
  await page.getByTestId("unready-deck").click();
  await expect(select.locator("option")).toHaveCount(2);
  await select.selectOption(savedId);
  await picker.getByRole("button", { name: "Edit saved list", exact: true }).click();
  await expect(editor.getByRole("button", { name: "99 copies Swamp Mainboard" })).toBeVisible();
  await picker.getByTestId("deck-name").fill("Table-only edit");
  expect((await submitDeck(page)).edited_deck_id).toBe(savedId);
  await page.getByTestId("unready-deck").click();
  await expect(select.locator("option")).toHaveCount(2);
  const library = await page.request.get("/api/v1/me/decks");
  expect(library.ok()).toBe(true);
  expect((await library.json()).decks).toEqual([expect.objectContaining({ id: savedId, name: "Phone pasted deck" })]);
});

test("room public import opens visual editing and submits through the real room route", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 590 });
  const picker = await openRoom(page, "Public deck picker");
  const url = "https://moxfield.com/decks/local-only-test-list";
  const entries = [{ name: commander, quantity: 1, board: "commander", tags: [] },
    { name: "Swamp", quantity: 99, board: "mainboard", tags: [] }];
  let requested = 0;
  await page.route("**/api/v1/me/deck-editor/import", (route) => {
    requested++;
    expect(route.request().postDataJSON()).toMatchObject({ source_url: url });
    return route.fulfill({ json: { deck: { name: "Public import witness", commanders: [commander], entries }, card_details: {} } });
  });
  await picker.getByLabel("Public deck URL").fill(url);
  await expect(picker.getByTestId("deck-paste-toggle")).toBeVisible();
  await expect(picker.getByTestId("deck-list")).toBeHidden();
  await picker.getByRole("button", { name: "Import and edit visually", exact: true }).click();
  await expect(picker.locator(".visual-deck-editor").getByRole("button", { name: "99 copies Swamp Mainboard" })).toBeVisible();
  await expect(picker.getByTestId("deck-name")).toHaveValue("Public import witness");
  await expect(page.getByTestId("submit-deck")).toBeInViewport({ ratio: 1 });
  const submitted = await submitDeck(page);
  expect(submitted.entries).toEqual(entries);
  expect(submitted.decklist).toBe("");
  expect(submitted.source_url).toBeNull();
  expect(requested).toBe(1);
  await expect(page.getByTestId("deck-ready-summary")).toContainText("Public import witness");
});
