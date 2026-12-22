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

async function submitDeck(page: Page, choice?: string) {
  const submit = page.getByTestId("submit-deck");
  const [response] = await Promise.all([
    page.waitForResponse((item) => /\/api\/v1\/rooms\/[^/]+\/deck$/.test(item.url()) && item.request().method() === "PUT"),
    submit.click().then(() => choice ? page.getByRole("button", { name: choice, exact: true }).click() : undefined),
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
  await submit.click();
  const visibility = page.getByRole("dialog", { name: "Who can see this deck?" });
  await expect(visibility).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(visibility).toBeHidden();
  const submitted = await submitDeck(page, "Save as public");
  expect(submitted.import_visibility).toBe("public");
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
  expect((await library.json()).decks).toEqual([expect.objectContaining({ id: savedId, name: "Phone pasted deck", public: true })]);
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
  const submitted = await submitDeck(page, "Use without saving");
  expect(submitted.import_visibility).toBe("session");
  expect((await (await page.request.get("/api/v1/me/decks")).json()).decks).toEqual([]);
  expect(submitted.entries).toEqual(entries);
  expect(submitted.decklist).toBe("");
  expect(submitted.source_url).toBeNull();
  expect(requested).toBe(1);
  await expect(page.getByTestId("deck-ready-summary")).toContainText("Public import witness");
  await page.getByTestId("unready-deck").click();
  await expect(picker.getByTestId("deck-name")).toHaveValue("Public import witness");
  const saved = await submitDeck(page, "Save as private");
  expect(saved.import_visibility).toBe("private");
  expect(saved.edited_deck_id).toBeUndefined();
  expect((await (await page.request.get("/api/v1/me/decks")).json()).decks).toEqual([
    expect.objectContaining({ name: "Public import witness", public: false }),
  ]);
});

test("room collections search hundreds of lists and submit exactly one selected source", async ({ page }) => {
  const rows = Array.from({ length: 302 }, (_, i) => ({
    id: (1000 + i).toString().padStart(32, "0"),
    deck: { id: (2000 + i).toString().padStart(32, "0"), name: "Garden " + i,
      commanders: [i === 280 ? commander : "Selvala, Heart of the Wilds"], creator: "Holly " + i },
  }));
  await page.route("**/api/v1/me/decks", route => route.fulfill({ json: { decks: rows.map(row => row.deck) } }));
  await page.route("**/api/v1/me/deck-follows", route => route.fulfill({ json: { decks: [rows[280]] } }));
  await page.route("**/api/v1/me/deck-likes", route => route.fulfill({ json: {
    decks: [...rows, {id: "f".repeat(32), deck: null}],
  } }));
  await page.route("**/api/v1/rooms/*/deck", route => route.fulfill({ json: {
    deck: { deck_id: "e".repeat(32), name: "Garden 280", commanders: [commander] },
    preflight: {trusted_only_ready: true}, format_legality: {status: "legal"},
  } }));
  const picker = await openRoom(page, "Library reviewer");
  const submit = page.getByTestId("submit-deck");
  await picker.getByLabel("Public deck URL").fill("https://moxfield.com/decks/previous");
  const saved = picker.getByLabel("Select saved deck");
  await expect(saved.locator("option")).toHaveCount(25);
  await picker.getByRole("button", {name: "Next decks"}).click();
  await expect(picker.getByText("25–48 of 302")).toBeVisible();
  await saved.selectOption(rows[42].deck.id);
  await expect(picker.getByRole("button", {name: "Edit saved list"})).toBeVisible();
  await picker.getByRole("button", {name: "Followed 1"}).click();
  await expect(submit).toBeDisabled();
  await picker.getByLabel("Select followed deck").selectOption("followed:" + rows[280].id);
  await expect(picker.getByText("Followed deck · read-only")).toBeVisible();
  await page.setViewportSize({width: 390, height: 740});
  await picker.getByRole("button", {name: "Liked 302"}).click();
  await expect(submit).toBeDisabled();
  const search = picker.getByRole("searchbox", {name: "Search liked decks"});
  await search.fill("no match");
  await expect(picker.getByText(/No matching decks/)).toBeVisible();
  await search.fill("HOLLY multani");
  await expect(picker.getByLabel("Select liked deck").locator("option")).toHaveCount(2);
  await search.press("Enter");
  await expect(picker.getByText("Liked deck · read-only")).toBeVisible();
  await expect(picker.getByRole("button", {name: "Edit saved list"})).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  if (process.env.MTG_ROOM_PICKER_EVIDENCE) {
    await picker.screenshot({path: process.env.MTG_ROOM_PICKER_EVIDENCE + "/liked-phone.png"});
    await page.setViewportSize({width: 1440, height: 960});
    await picker.screenshot({path: process.env.MTG_ROOM_PICKER_EVIDENCE + "/liked-desktop.png"});
  }
  const submission = await submitDeck(page);
  expect(submission).toMatchObject({liked_deck_id: rows[280].id, name: "Garden 280", saved_deck_id: null,
    decklist: "", commander: "", source_url: null});
  expect(submission).not.toHaveProperty("entries");
  expect(submission).not.toHaveProperty("followed_deck_id");
  expect(submission).not.toHaveProperty("review_import");
  await picker.getByRole("button", {name: "Saved 302"}).click();
  await expect(saved.locator("option")).toHaveCount(25);
});

test("precons scroll newest first and submit only the last commander swap", async ({ page }) => {
  const precons = Array.from({ length: 35 }, (_, index) => ({
    id: "deck_" + index, name: "Precon " + index, commanders: ["Original"],
    release_date: (1990 + index) + "-01-01", code: "SET",
    readiness: { status: index ? "ready" : "partial", affected_card_count: index ? 0 : 2, format_valid: true },
  }));
  await page.route("**/api/v1/precons", route => route.fulfill({ json: { precons } }));
  await page.route("**/api/v1/precons/deck_0", route => route.fulfill({
    json: { ...precons[0], alternate_commanders: ["Second", "Third"],
      preflight: { affected_cards: [{ name: "Unverified spell", reasons: ["Spell resolution"] }] } },
  }));
  const picker = await openRoom(page, "Precon picker");
  await picker.getByRole("button", { name: /Precons/ }).click();
  const gallery = picker.getByRole("group", { name: "Commander precons" });
  const tiles = gallery.getByRole("button");
  await expect(tiles).toHaveCount(35);
  await expect(tiles.first()).toContainText("Precon 34");
  await expect(tiles.first()).toContainText("Fully covered");
  await expect(tiles.last()).toContainText("2 need review");
  await expect(picker.getByLabel("Public deck URL")).toBeHidden();
  await tiles.last().press("Enter");
  await picker.getByText(/Review gameplay coverage/).click();
  await expect(picker.getByText("Unverified spell")).toBeVisible();
  const swap = picker.getByLabel("Swap commander");
  for (const value of ["Second", "Third", "", "Second"]) {
    await swap.selectOption(value);
    await expect(picker.getByText("Command zone \u00b7 " + (value || "Original"), { exact: false })).toBeVisible();
  }
  await page.route("**/api/v1/rooms/*/deck", route => route.fulfill({ status: 422, json: { detail: "Test rejection" } }));
  const submitted = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/deck"));
  await page.getByTestId("submit-deck").click();
  expect((await submitted).postDataJSON()).toMatchObject({ precon_id: "deck_0", precon_commander: "Second" });
  await expect(swap).toHaveValue("Second");
});
