import { expect, test } from "@playwright/test";

test("@browser-lifecycle Games and Decks load their lists independently", async ({ page }) => {
  let startedCompatibility: () => void = () => {};
  const checking = new Promise<void>(resolve => { startedCompatibility = resolve; });
  let finishCompatibility: () => void = () => {};
  let finishFollows: () => void = () => {};
  const verify = new Promise<void>((resolve) => { finishCompatibility = resolve; });
  const follows = new Promise<void>((resolve) => { finishFollows = resolve; });
  const shared = { created_at: "2026-11-28T12:00:00Z", status: "paused" };
  const recent = [
    { ...shared, game_id: "1".repeat(32), room_id: "2".repeat(32), format_profile: "commander_duel" },
    { ...shared, game_id: "3".repeat(32), room_id: "4".repeat(32), format_profile: "commander_multiplayer" },
  ];
  await page.route("**/api/v1/me/decks", (route) => route.fulfill({ json: {
    decks: [{ id: "5".repeat(32), name: "Deck ready first", commanders: ["Yargle and Multani"] }],
  } }));
  await page.route((url) => url.pathname === "/api/v1/me/games", async (route) => {
    if (new URL(route.request().url()).searchParams.get("availability") === "summary") {
      await route.fulfill({ json: { games: recent } });
      return;
    }
    startedCompatibility();
    await verify;
    await route.fulfill({ json: { games: [{ ...recent[0], open_block: "game_rules_build_required" }, recent[1]] } });
  });
  await page.route("**/api/v1/me/deck-follows", async (route) => {
    await follows;
    await route.fulfill({ json: { decks: [] } });
  });

  try {
    await page.goto("/");
    await page.getByTestId("display-name").fill("Home loading reviewer");
    await page.getByTestId("create-guest").click();
    const history = page.getByRole("region", { name: "Recent games", exact: true });
    await checking;
    const resume = page.getByRole("region", { name: "Resume a game" });
    await expect(history).toHaveCount(0);
    await expect(resume).toHaveCount(0);
    finishCompatibility();
    await expect(resume.getByRole("button", { name: "Resume game" })).toBeEnabled();
    await expect(resume).toContainText("Commander pod");
    await expect(resume).not.toContainText("Commander duel");
    await expect(history).toHaveCount(0);
    await page.getByRole("link", { name: "Decks", exact: true }).click();
    const library = page.getByRole("complementary", { name: "Your decks", exact: true });
    await expect(library.getByRole("link", { name: /Deck ready first/ })).toBeEnabled();
    await expect(resume).toHaveCount(0);
  } finally {
    finishCompatibility();
    finishFollows();
  }
});

test("@browser-lifecycle keeps saved deck rows readable and actionable at desktop and phone widths", async ({ page }) => {
  const name = "Lantern Archive of the Silver Tide";
  const commanders = "Kamahl, Heart of Krosa · Tymna the Weaver";
  const id = "1".repeat(32);
  const deck = { id, name, commanders: ["Kamahl, Heart of Krosa", "Tymna the Weaver"],
    bracket: 3, draft: { revision: 1, previous_id: null } };
  await page.route("**/api/v1/me/decks", (route) => route.fulfill({ json: {
    decks: [deck, { id: "2".repeat(32), name: "Unfinished list", commanders: [] }],
  } }));
  await page.route("**/api/v1/me/decks/" + id + "?workspace=true", (route) =>
    route.fulfill({ json: { deck: { name, entries: [], commanders: deck.commanders }, summary: deck, primer: null } }));
  await page.route("**/api/v1/me/decks/" + id + "/artwork", (route) =>
    route.fulfill({ json: { cards: [] } }));

  await page.setViewportSize({ width: 1366, height: 850 });
  await page.goto("/");
  await page.getByTestId("display-name").fill("Saved Decks reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();

  const library = page.getByRole("complementary", { name: "Your decks", exact: true });
  const discovery = page.getByRole("complementary", { name: "Discover", exact: true });
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  const row = library.getByRole("listitem").filter({ hasText: name });
  const edit = row.getByRole("link", { name: new RegExp(name) });
  await expect(row.getByText(commanders, { exact: true })).toBeVisible();
  await expect(row.getByText("Bracket 3 · Clash")).toBeVisible();
  await expect(discovery).toBeVisible();
  await expect(workspace).toBeVisible();
  await expect(library.getByText(/revision\s+\d+/i)).toHaveCount(0);

  const desktop = await library.boundingBox();
  const center = await workspace.boundingBox();
  expect(desktop?.x).toBeGreaterThan((center?.x ?? 0) + (center?.width ?? 0));
  const railScroll = library.locator(".deck-rail-scroll");
  expect(await railScroll.evaluate((element) => element.scrollHeight)).toBe(await railScroll.evaluate((element) => element.clientHeight));

  await page.setViewportSize({ width: 360, height: 780 });
  await page.getByRole("button", { name: "Your decks", exact: true }).click();
  await expect(row).toBeVisible();
  await expect(workspace).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollWidth
    - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await edit.click();
  await expect(workspace.getByLabel("Deck name", { exact: true })).toHaveValue(name);
  await expect(edit).toBeHidden();
  await expect(page).toHaveURL(new RegExp("/decks/" + id + "$"));

  let removalRequests = 0;
  await page.route("**/api/v1/me/decks/" + id, (route) => {
    if (route.request().method() !== "DELETE") return route.fallback();
    removalRequests++;
    return route.fulfill({ status: 409, json: { detail: "Deck removal temporarily unavailable." } });
  });
  const remove = workspace.getByRole("button", { name: "Remove saved deck", exact: true });
  await remove.click();
  const confirmation = page.getByRole("dialog", { name: "Remove saved deck?" });
  await confirmation.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(remove).toBeVisible();
  expect(removalRequests).toBe(0);
  await remove.click();
  await confirmation.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(confirmation.getByRole("alert")).toHaveText("Deck removal temporarily unavailable.");
  expect(removalRequests).toBe(1);
});

test("@browser-lifecycle restores the exact saved deck row after reload and keeps it account scoped", async ({ page }) => {
  const deckId = "7".repeat(32);
  let guestId = "8".repeat(32);
  const deck = { id: deckId, name: "Synthetic printing deck", commanders: [] };
  const first = { name: "Fixture Lantern", quantity: 1, board: "mainboard", tags: ["First printing"],
    printing: { scryfall_id: "10000000-0000-4000-8000-000000000001" } };
  const selected = { ...first, quantity: 2, tags: ["Selected printing"],
    printing: { scryfall_id: "10000000-0000-4000-8000-000000000002" } };
  let entries = [first, { ...first, name: "Fixture Compass" }, selected];
  await page.route("**/api/v1/**", (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: {
        guest_id: guestId, display_name: "Fixture deck owner", expires_at: "2099-01-01",
      } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [deck] } });
      case "/api/v1/me/decks/" + deckId: return route.fulfill({ json: { summary: deck,
        deck: { name: deck.name, commanders: [], entries }, card_details: {}, primer: null } });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return route.fulfill({ json: { decks: [], has_more: false } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  const deckUrl = "/#/decks/owned/" + deckId;
  await page.goto(deckUrl);
  const editor = page.getByRole("region", { name: "Visual deck editor" });
  const rows = editor.getByRole("list", { name: "Deck entries" });
  await rows.getByRole("button", { name: /Selected printing/ }).click();
  await expect(editor.getByLabel("Quantity", { exact: true })).toHaveValue("2");

  entries = [first, { ...selected, quantity: 3, tags: ["Updated printing"] }, entries[1]];
  await page.reload();
  await expect(page).toHaveURL(new RegExp("/decks/" + deckId + "$"));
  await expect(rows.getByRole("button", { name: /Updated printing/ })).toHaveAttribute("aria-pressed", "true");
  await expect(editor.getByLabel("Quantity", { exact: true })).toHaveValue("3");

  async function switchOwner(next: string) {
    const previousKey = "quorune:deck-selection:v1:" + guestId + ":" + deckId;
    guestId = next;
    await page.reload();
    // An authenticated account switch drops both the private route and the
    // previous selection. Open the same fixture ID as the new owner explicitly.
    await expect(page.getByRole("link", { name: "Decks", exact: true })).toBeVisible();
    expect(await page.evaluate(key => ({
      owner: sessionStorage.getItem("np:active-profile"),
      selection: sessionStorage.getItem(key),
      hash: location.hash,
    }), previousKey)).toEqual({ owner: next, selection: null, hash: "" });
    await expect(editor).toHaveCount(0);
    await page.goto(deckUrl);
    await expect(rows.getByRole("button", { name: /First printing/ }).filter({ hasText: "Fixture Lantern" }))
      .toHaveAttribute("aria-pressed", "true");
    await expect(rows.getByRole("button", { name: /Updated printing/ })).toHaveAttribute("aria-pressed", "false");
  }

  await switchOwner("9".repeat(32));
  await switchOwner("8".repeat(32));
  await rows.getByRole("button", { name: /Updated printing/ }).click();
  await expect(editor.getByLabel("Quantity", { exact: true })).toHaveValue("3");
  entries = [...entries, { ...selected, tags: ["Ambiguous printing"] }];
  await page.reload();
  await expect(editor.getByLabel("Quantity", { exact: true })).toHaveValue("1");
  await expect(rows.getByRole("button", { name: /Updated printing/ })).toHaveAttribute("aria-pressed", "false");

  entries = entries.slice(0, -1);
  await page.reload();
  await expect(rows.getByRole("button", { name: /Updated printing/ })).toHaveAttribute("aria-pressed", "true");
});

test("@browser-lifecycle restores local drafts and keeps the focused grid selection and filters", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 880 });
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Deck focus reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  const library = page.getByRole("complementary", { name: "Your decks" });
  const discover = page.getByRole("complementary", { name: "Discover" });
  const name = workspace.getByLabel("Deck name", { exact: true });
  const visibility = workspace.getByRole("checkbox", { name: "List in Public decks" });
  await expect(visibility).toBeChecked();
  await name.fill("Focused deck");
  await visibility.uncheck();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  const text = workspace.getByLabel("Deck text or Null Priority JSON");
  const input = "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n98 Mountain #ramp\n1 Sol Ring #ramp #artifacts";
  await text.fill(input);
  await page.reload();
  await expect(text).toHaveValue(input);
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await expect(visibility).not.toBeChecked();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(page).toHaveURL(/\/decks\/[0-9a-f]{32}$/);
  const ownedUrl = page.url();
  const railSearch = library.getByRole("searchbox");
  await railSearch.fill("Focused");
  await page.getByRole("button", { name: "Focus mode", exact: true }).click();
  const exit = page.getByRole("button", { name: "Exit focus", exact: true });
  await expect(exit).toHaveCount(1);
  await expect(discover).toBeHidden();
  await expect(library).toBeHidden();
  const visual = workspace.getByRole("region", { name: "Visual deck editor" });
  await visual.getByRole("button", { name: "Card grid", exact: true }).click();
  const entries = visual.getByRole("list", { name: "Deck entries" });
  await expect(entries.getByRole("listitem")).toHaveCount(3);
  await page.setViewportSize({ width: 390, height: 844 });
  const firstTile = entries.getByRole("listitem").first();
  const layout = await firstTile.evaluate((item) => {
    const art = item.querySelector(".deck-editor-tile-art")!.getBoundingClientRect();
    const label = item.querySelector(".deck-editor-card-label")!.getBoundingClientRect();
    return label.width >= art.width * .9 && label.top >= art.bottom;
  });
  expect(layout).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth
    - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await page.setViewportSize({ width: 1440, height: 880 });
  await visual.getByLabel("Order cards").selectOption("quantity");
  await expect(entries.getByRole("listitem").first()).toContainText("Mountain");
  await entries.getByRole("button", { name: /Sol Ring/ }).first().click();
  await expect(visual.getByLabel("Card name", { exact: true })).toHaveValue("Sol Ring");
  await visual.locator("summary", { hasText: "Filter by tags" }).click();
  const filter = visual.locator(".deck-editor-tag-filter");
  await filter.getByRole("checkbox", { name: "artifacts", exact: true }).check();
  await filter.getByRole("checkbox", { name: "ramp", exact: true }).check();
  await visual.locator("summary", { hasText: "Filter by tags" }).click();
  await expect(entries.getByRole("listitem")).toHaveCount(1);
  await visual.getByRole("checkbox", { name: "Group by tags" }).check();
  await expect(visual.getByRole("list", { name: "artifacts" })).toContainText("Sol Ring");
  await expect(visual.getByRole("list", { name: "ramp" })).toContainText("Sol Ring");
  await exit.click();
  await expect(library).toBeVisible();
  await expect(railSearch).toHaveValue("Focused");
  await expect(visual.getByLabel("Card name", { exact: true })).toHaveValue("Sol Ring");
  await expect(visual.getByRole("button", { name: "Card grid", exact: true })).toHaveAttribute("aria-pressed", "true");

  let deckWrites = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/me/decks/draft") deckWrites++;
  });
  await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
  await name.fill("Working name");
  await page.getByRole("link", { name: "Games", exact: true }).click();
  const guard = page.getByRole("dialog", { name: "Unsaved changes" });
  await guard.getByRole("button", { name: "Keep local draft" }).click();
  await page.goBack();
  await expect(name).toHaveValue("Working name");
  expect(deckWrites).toBe(0);
  await page.goForward();
  await guard.getByRole("button", { name: "Discard changes" }).click();
  await page.goBack();
  await expect(page).toHaveURL(ownedUrl);
  await expect(name).toHaveValue("Focused deck");
  expect(deckWrites).toBe(0);
  await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
  await name.fill("Committed name");
  await visibility.check();
  await page.getByRole("link", { name: "Games", exact: true }).click();
  await guard.getByRole("button", { name: "Save and leave" }).click();
  const confirmation = page.getByRole("dialog", { name: "Who can see this deck?" });
  await confirmation.getByRole("button", { name: "Cancel" }).click();
  await expect(guard).toBeVisible();
  expect(deckWrites).toBe(0);
  await guard.getByRole("button", { name: "Save and leave" }).click();
  await confirmation.getByRole("button", { name: "Save as private" }).click();
  await expect(page).toHaveURL(/#\/public$/);
  expect(deckWrites).toBe(1);
  await page.goBack();
  await expect(name).toHaveValue("Committed name");
  await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
  await expect(visibility).not.toBeChecked();
});

test("Commander bracket advice explains a mismatch and respects an override", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("display-name").fill("Bracket editor");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", {name: "Decks", exact: true}).click();
  const editor = page.getByRole("region", {name: "Deck workspace", exact: true});
  await editor.getByRole("button", {name: "Text and import", exact: true}).click();
  await editor.getByRole("button", {name: "Deck text or JSON", exact: true}).click();
  await editor.getByLabel("Deck text or Null Priority JSON").fill("Commander:\n1 Yargle and Multani\nMainboard:\n98 Swamp\n1 Mana Vault");
  await editor.getByRole("button", {name: "Review import", exact: true}).click();
  await editor.getByRole("button", {name: "Replace draft contents", exact: true}).click();
  const bracket = editor.getByLabel("Commander bracket");
  await expect(editor.getByRole("region", {name: "Deck settings"})).toBeVisible();
  await bracket.selectOption("3");
  await editor.getByRole("button", {name: "Explain this deck’s bracket"}).click();
  const advice = editor.getByRole("region", {name: "Bracket guidance"});
  await expect(advice.getByText(/Mana Vault · Permanent Fast Mana/)).toBeVisible();
  await expect(advice.getByText(/Check bracket 3/)).toBeVisible();
  await advice.getByRole("button", {name: "Use bracket 4"}).click();
  await expect(bracket).toHaveValue("4");
  await bracket.selectOption("3");
  await expect(bracket).toHaveValue("3");
});
