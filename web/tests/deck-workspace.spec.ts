import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "@playwright/test";

for (const [provider, deckId, source] of [
  ["archidekt", "9011001", "https://archidekt.com/decks/9011001/"],
  ["tappedout", "quorune-workspace-9011001", "https://tappedout.net/mtg-decks/quorune-workspace-9011001/"],
]) {
  test(`@browser-lifecycle adding a ${provider} link to a new draft keeps source and printings`, async ({ page }) => {
    const runtime = process.env.MTG_E2E_RUNTIME_RESOLVED;
    if (!runtime) throw new Error("The browser test runtime directory is missing.");
    const cache = path.join(runtime, "deck-cache");
    const commander = "Krenko, Tin Street Kingpin";
    const entries = [
      { name: commander, quantity: 1, board: "commander", tags: [] },
      { name: "Mountain", quantity: 60, board: "mainboard", tags: ["Mana"],
        printing: { set_code: "m21", collector_number: "269", language: "ja", finish: "foil" } },
      { name: "Mountain", quantity: 39, board: "mainboard", tags: [],
        printing: { set_code: "dmu", collector_number: "272", language: "en", finish: "nonfoil" } },
    ];
    await mkdir(cache, { recursive: true });
    await writeFile(path.join(cache, `${provider}-${deckId}.json`), JSON.stringify({
      name: "Public deck fixture", entries, commanders: [commander], source,
      metadata: { import_provider: provider },
    }));

    await page.setViewportSize({ width: 1366, height: 768 });
    await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
    await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    await page.goto("/");
    await page.getByTestId("display-name").fill("Public deck importer");
    await page.getByTestId("create-guest").click();
    await page.getByRole("button", { name: "New deck", exact: true }).click();
    const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
    const name = `${provider} draft`;
    await workspace.getByLabel("Deck name", { exact: true }).fill(name);
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Public deck link", exact: true }).click();
    await workspace.getByLabel("Moxfield, Archidekt, or TappedOut link").fill(source);
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    const review = workspace.getByRole("region", { name: "Import review" });
    await expect(review.getByText("100 cards to import", { exact: true })).toBeVisible();
    await expect(review.getByText(/60 × Mountain/)).toContainText("Mainboard");
    await expect(review.getByText(/39 × Mountain/)).toContainText("Mainboard");
    await expect(review.getByText(`1 × ${commander}`, { exact: false })).toContainText("Commander");
    await review.getByRole("button", { name: "Add to current draft", exact: true }).click();
    await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();

    const saved = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks/draft")
      && response.request().method() === "POST");
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    const response = await saved;
    expect(response.ok(), await response.text()).toBe(true);
    const { deck } = await response.json();
    await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
    await workspace.getByRole("button", { name: "Back to deck library", exact: true }).click();
    const opened = page.waitForResponse((reply) => reply.url().endsWith(`/api/v1/me/decks/${deck.id}`)
      && reply.request().method() === "GET");
    await page.getByRole("button", { name: `Edit ${name}`, exact: true }).click();
    const reopened = (await (await opened).json()).deck;
    expect(reopened).toMatchObject({ name, source, metadata: { import_provider: provider }, entries, commanders: [commander] });
    await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();
    await expect(workspace.getByRole("button", { name: /Mountain.*Mainboard/ })).toHaveCount(2);
  });
}

test("@browser-lifecycle saves, reopens and submits the exact library workspace revision", async ({ page }) => {
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Workspace playtester");
  await page.getByTestId("create-guest").click();
  let roomRequests = 0;
  let deckSubmissions = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/rooms") roomRequests++;
    if (request.method() === "PUT" && new URL(request.url()).pathname.endsWith("/deck")) deckSubmissions++;
  });
  const library = page.getByRole("region", { name: "Saved decks", exact: true });
  await library.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("Library-built goblins");
  await workspace.getByLabel("Add to section").selectOption("commander");
  const search = workspace.getByRole("searchbox", { name: "Find a card" });
  await search.fill("Tin Street Kingpin");
  await expect(workspace.getByRole("button", { name: "Add Krenko, Tin Street Kingpin to Commander" })).toBeVisible();
  await search.press("Enter");
  await expect(search).toBeFocused();
  await workspace.getByLabel("Add to section").selectOption("mainboard");
  await search.fill("Mountain");
  await workspace.getByRole("button", { name: "Add Mountain to Mainboard", exact: true }).click();
  const quantity = workspace.getByLabel("Quantity", { exact: true });
  await quantity.fill("99");
  await workspace.getByRole("button", { name: "Remove one Mountain", exact: true }).click();
  await expect(quantity).toHaveValue("98");
  await workspace.getByRole("button", { name: "Add one Mountain", exact: true }).click();
  await workspace.getByLabel("Tags", { exact: true }).fill("Mana base");
  await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();
  const savedDraft = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks/draft")
    && response.request().method() === "POST");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  const savedId = (await (await savedDraft).json()).deck.id;
  await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
  expect(roomRequests).toBe(0);

  await workspace.getByRole("button", { name: "Back to deck library", exact: true }).click();
  await library.getByRole("button", { name: "Edit Library-built goblins", exact: true }).click();
  await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();
  await workspace.getByRole("button", { name: /Mountain.*Mainboard/ }).click();
  await expect(workspace.getByLabel("Tags", { exact: true })).toHaveValue("Mana base");
  await workspace.getByRole("button", { name: "Check deck", exact: true }).click();
  await expect(workspace.getByText("Commander legality passed.", { exact: true })).toBeVisible();
  expect(roomRequests).toBe(0);

  const listRequested = Promise.withResolvers<void>();
  const releaseList = Promise.withResolvers<void>();
  await page.route("**/api/v1/me/decks", async (route) => {
    listRequested.resolve();
    await releaseList.promise;
    await route.continue();
  });
  const submitted = page.waitForResponse((response) => response.url().endsWith("/deck")
    && response.request().method() === "PUT");
  const refreshed = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks")
    && response.request().method() === "GET");
  try {
    await workspace.getByRole("button", { name: "Check and submit", exact: true }).click();
    const first = await Promise.race([
      submitted.then(() => "deck submission"),
      listRequested.promise.then(() => "library refresh"),
    ]);
    expect(first).toBe("deck submission");
  } finally {
    releaseList.resolve();
  }
  const response = await submitted;
  expect(response.ok()).toBe(true);
  expect(response.request().postDataJSON().saved_deck_id).toBe(savedId);
  expect((await refreshed).ok()).toBe(true);
  expect(roomRequests).toBe(1);
  expect(deckSubmissions).toBe(1);
  await expect(page.getByRole("heading", { name: "Commander table", exact: true })).toBeVisible();
});

test("@browser-lifecycle links checked rules reasons to each affected printing and clears stale checks", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.route("**/api/v1/me/deck-editor/check", (route) => {
    const body = route.request().postDataJSON();
    const affected_rows = body.entries.flatMap((entry: { name: string; board: string }, index: number) =>
      entry.name === "Mountain" && entry.board === "mainboard"
        ? [{ index, reasons: ["Casting cost needs additional rules support"] }] : []);
    expect(affected_rows).toHaveLength(2);
    return route.fulfill({
      json: {
        issues: [], legality_issues: [],
        preflight: { trusted_only_ready: false, card_behavior_ready: false, affected_rows },
      },
    });
  });
  await page.goto("/");
  await page.getByTestId("display-name").fill("Deck rules reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Commander:\n1 Krenko, Tin Street Kingpin #Lead\nMainboard:\n60 Mountain (m21) 269\n39 Mountain (dmu) 272\nMaybeboard:\n1 Mountain",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const editor = workspace.getByRole("region", { name: "Visual deck editor", exact: true });
  await editor.getByLabel("Show board").selectOption("commander");
  await editor.getByLabel("Filter by tag").selectOption({ label: "Lead" });
  await editor.getByLabel("Filter cards, types, and tags").fill("Krenko");
  await expect(editor.getByRole("button", { name: /Mountain.*Mainboard/ })).toHaveCount(0);
  await workspace.getByRole("button", { name: "Check deck", exact: true }).click();
  const overview = workspace.getByRole("complementary", { name: "Deck overview" });
  await expect(overview.getByText("Rules review needed", { exact: true })).toBeVisible();
  await overview.getByText("2 entries need rules review", { exact: true }).click();
  const review = overview.getByRole("list", { name: "Deck entries needing rules review" });
  await expect(review.getByText("Casting cost needs additional rules support", { exact: true })).toHaveCount(2);
  const first = review.getByRole("button", { name: "Mountain · Mainboard · M21 #269", exact: true });
  await first.focus();
  await first.press("Enter");
  const selected = editor.getByRole("region", { name: "Selected card", exact: true });
  await expect(selected.getByText("M21 #269", { exact: true })).toBeVisible();
  await expect(editor.locator('[data-deck-entry="1"]')).toBeFocused();
  await expect(editor.getByLabel("Filter cards, types, and tags")).toHaveValue("");
  await expect(editor.getByLabel("Show board")).toHaveValue("all");
  await expect(editor.getByLabel("Filter by tag")).toHaveValue("");
  await review.getByRole("button", { name: "Mountain · Mainboard · DMU #272", exact: true }).click();
  await expect(selected.getByText("DMU #272", { exact: true })).toBeVisible();
  await expect(editor.locator('[data-deck-entry="2"]')).toBeFocused();
  await expect(editor.getByText("Rules review needed", { exact: true })).toHaveCount(2);
  await selected.getByLabel("Quantity", { exact: true }).fill("38");
  await expect(overview.getByText("Rules review needed", { exact: true })).toHaveCount(0);
  await expect(editor.getByText("Rules review needed", { exact: true })).toHaveCount(0);
});

test("@browser-lifecycle filters exact saved tag groups alongside board and text", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Tag grouping reviewer");
  await page.getByTestId("create-guest").click();
  const library = page.getByRole("region", { name: "Saved decks", exact: true });
  await library.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("Tagged starter list");
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill([
    "Commander:\n1 Krenko, Tin Street Kingpin #Ramp",
    "Mainboard:\n1 Mountain\n1 Sol Ring #Rampant\n1 Arcane Signet #Draw",
    "Maybeboard:\n1 Island #RAMP",
  ].join("\n"));
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const editor = workspace.getByRole("region", { name: "Visual deck editor" });
  const rows = editor.getByRole("list", { name: "Deck entries" });
  const mountain = rows.getByRole("button", { name: /copies Mountain Mainboard/ });
  const commander = rows.getByRole("button", { name: /copies Krenko.*Commander/ });
  const island = rows.getByRole("button", { name: /copies Island Maybeboard/ });
  const rampant = rows.getByRole("button", { name: /copies Sol Ring Mainboard/ });
  const selected = editor.getByRole("region", { name: "Selected card" });
  await mountain.click();
  await selected.getByLabel("Tags", { exact: true }).fill("ramp, Draw");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
  await workspace.getByRole("button", { name: "Back to deck library", exact: true }).click();
  await library.getByRole("button", { name: "Edit Tagged starter list", exact: true }).click();

  const tag = editor.getByRole("combobox", { name: "Filter by tag", exact: true });
  const rampOption = tag.locator('option[value="ramp"]');
  await expect(rampOption).toHaveCount(1);
  await expect(rampOption).toHaveText("Ramp");
  await tag.selectOption("ramp");
  await expect(mountain).toBeVisible();
  await expect(commander).toBeVisible();
  await expect(island).toBeVisible();
  await expect(rampant).toHaveCount(0);
  await commander.click();
  await expect(selected.getByLabel("Tags", { exact: true })).toHaveValue("#Ramp");

  const board = editor.getByLabel("Show board");
  await board.selectOption("mainboard");
  await expect(rows.getByRole("button", { name: /copies/ })).toHaveCount(1);
  await mountain.click();
  await expect(selected.getByLabel("Tags", { exact: true })).toHaveValue("ramp,Draw");
  const search = editor.getByLabel("Filter cards, types, and tags");
  await search.fill("Forest");
  await expect(mountain).toHaveCount(0);
  await search.fill("Ramp");
  await expect(mountain).toBeVisible();
  await expect(rampant).toHaveCount(0);
  await tag.selectOption({ label: "All tags" });
  await expect(rampant).toBeVisible();
});

test("@browser-lifecycle compares two owned saved drafts without editing either list", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Saved draft comparison reviewer");
  await page.getByTestId("create-guest").click();
  const library = page.getByRole("region", { name: "Saved decks", exact: true });
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });

  async function saveDraft(name: string, text: string) {
    await library.getByRole("button", { name: "New deck", exact: true }).click();
    await workspace.getByLabel("Deck name", { exact: true }).fill(name);
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByLabel("Deck text or Null Priority JSON").fill(text);
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
    await workspace.getByRole("button", { name: "Back to deck library", exact: true }).click();
  }
  await saveDraft("Current Tower draft", "Mainboard:\n1 Command Tower (cmr) 479\n2 Mountain");
  await saveDraft("Alternate Tower draft", "Mainboard:\n1 Command Tower (sld) 758\n3 Mountain");
  await library.getByRole("button", { name: "Edit Current Tower draft", exact: true }).click();
  const editor = workspace.getByRole("region", { name: "Visual deck editor", exact: true });
  await expect(editor.getByRole("button", { name: /2 copies Mountain Mainboard/ })).toBeVisible();
  const mutations: string[] = [];
  page.on("request", (request) => {
    const pathname = new URL(request.url()).pathname;
    if (pathname.startsWith("/api/v1/") && request.method() !== "GET") mutations.push(pathname);
  });

  await workspace.getByText("Compare saved drafts", { exact: true }).click();
  const comparison = workspace.getByRole("region", { name: "Saved draft comparison", exact: true });
  const comparisonSelect = comparison.getByRole("combobox", { name: "Compare with", exact: true });
  await expect(comparisonSelect.locator("option")).toHaveCount(2);
  await comparisonSelect.selectOption({ label: "Alternate Tower draft · revision 1" });
  const changes = comparison.getByRole("list", { name: "Saved draft differences", exact: true }).getByRole("listitem");
  await expect(changes).toHaveCount(3);
  await expect(changes.filter({ hasText: "−1 × Command Tower" })).toContainText("Mainboard · CMR #479");
  await expect(changes.filter({ hasText: "+1 × Command Tower" })).toContainText("Mainboard · SLD #758");
  await expect(changes.filter({ hasText: "+1 × Mountain" })).toContainText("Mainboard");
  await expect(editor.getByRole("button", { name: /2 copies Mountain Mainboard/ })).toBeVisible();
  await expect(editor.locator(".deck-printing-controls > strong").first()).toHaveText("CMR #479");
  await expect(workspace.getByRole("button", { name: "Save draft", exact: true })).toBeDisabled();
  expect(mutations).toEqual([]);
});

test("@browser-lifecycle counts exact printed colored pips from starting copies", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Mana breakdown reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill([
    "Commander:\n1 Krenko, Tin Street Kingpin",
    "Mainboard:\n2 Boros Recruit\n3 Noxious Revival\n4 Counterspell\n15 Mountain",
    "Sideboard:\n7 Counterspell",
    "Maybeboard:\n5 Noxious Revival",
  ].join("\n"));
  const reviewed = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/deck-editor/import")
    && response.request().method() === "POST");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  expect((await reviewed).status()).toBe(200);
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const overview = workspace.getByRole("complementary", { name: "Deck overview" });
  const histogram = overview.getByRole("list", { name: "Colored mana pips by printed symbol", exact: true });
  await expect(histogram.getByRole("listitem")).toHaveCount(4);
  await expect(histogram.getByRole("listitem", { name: "blue mana, 8 pips", exact: true })).toBeVisible();
  await expect(histogram.getByRole("listitem", { name: "red mana, 1 pip", exact: true })).toBeVisible();
  await expect(histogram.getByRole("listitem", { name: "red mana or white mana, 2 pips", exact: true })).toBeVisible();
  await expect(histogram.getByRole("listitem", { name: "green mana or 2 life, 3 pips", exact: true })).toBeVisible();
  const curve = overview.getByRole("list", { name: "Nonland cards by mana value" });
  await expect(curve.getByRole("listitem", { name: "2 mana, 4 cards", exact: true })).toBeVisible();
  const selected = workspace.getByRole("region", { name: "Selected card", exact: true });
  await selected.getByLabel("Quantity", { exact: true }).fill("2");
  await expect(histogram.getByRole("listitem", { name: "red mana, 2 pips", exact: true })).toBeVisible();
});

test("@browser-lifecycle counts catalog mana production by possible output and starting copy", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Mana production reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill([
    "Mainboard:\n2 Llanowar Elves\n2 Island\n3 Mountain\n1 Command Tower\n1 Arcane Signet\n2 Sol Ring",
    "Sideboard:\n6 Mountain",
    "Maybeboard:\n2 Sol Ring",
  ].join("\n"));
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const overview = workspace.getByRole("complementary", { name: "Deck overview" });
  const sources = overview.getByRole("list", { name: "Catalog mana sources by possible output", exact: true });
  await expect(sources.getByRole("listitem")).toHaveCount(6);
  for (const color of ["white", "black", "colorless"]) {
    await expect(sources.getByRole("listitem", { name: `${color} mana, 2 sources`, exact: true })).toBeVisible();
  }
  await expect(sources.getByRole("listitem", { name: "blue mana, 4 sources", exact: true })).toBeVisible();
  await expect(sources.getByRole("listitem", { name: "red mana, 5 sources", exact: true })).toBeVisible();
  await expect(sources.getByRole("listitem", { name: "green mana, 4 sources", exact: true })).toBeVisible();
  const pips = overview.getByRole("list", { name: "Colored mana pips by printed symbol", exact: true });
  await expect(pips.getByRole("listitem", { name: "green mana, 2 pips", exact: true })).toBeVisible();
  await expect(overview.getByText(/Counts use possible outputs listed in the catalog/)).toBeVisible();
  const selected = workspace.getByRole("region", { name: "Selected card", exact: true });
  await selected.getByLabel("Quantity", { exact: true }).fill("3");
  await expect(pips.getByRole("listitem", { name: "green mana, 3 pips", exact: true })).toBeVisible();
  await expect(sources.getByRole("listitem", { name: "green mana, 5 sources", exact: true })).toBeVisible();
  await expect(sources.getByRole("listitem", { name: "red mana, 5 sources", exact: true })).toBeVisible();
});

test("@browser-lifecycle samples seven mainboard copies and computes known opening-hand odds", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Opening hand reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill([
    "Commander:\n1 Krenko, Tin Street Kingpin",
    "Mainboard:\n4 Island\n2 Llanowar Elves\n2 Counterspell",
    "Sideboard:\n3 Mountain",
    "Maybeboard:\n2 Sol Ring",
  ].join("\n"));
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const overview = workspace.getByRole("complementary", { name: "Deck overview" });
  await overview.getByText("Opening hand", { exact: true }).click();
  const sampler = overview.getByRole("region", { name: "Opening hand sampler" });
  const land = sampler.getByRole("region", { name: "Land odds", exact: true });
  const early = sampler.getByRole("region", { name: "Early-source odds", exact: true });
  await expect(land.getByRole("listitem", { name: "3 lands, 50%", exact: true })).toBeVisible();
  await expect(land.getByRole("listitem", { name: "4 lands, 50%", exact: true })).toBeVisible();
  await expect(early.getByRole("listitem", { name: "5 early sources, 75%", exact: true })).toBeVisible();
  await expect(early.getByRole("listitem", { name: "6 early sources, 25%", exact: true })).toBeVisible();
  const sample = sampler.getByRole("button", { name: "Sample seven cards", exact: true });
  await sample.click();
  const list = sampler.getByRole("list", { name: "Sample hand", exact: true });
  await expect(list.getByRole("listitem")).toHaveCount(7);
  const names = (await list.getByRole("listitem").allTextContents()).map((name) => name.trim());
  const available: Record<string, number> = { Island: 4, "Llanowar Elves": 2, Counterspell: 2 };
  for (const name of names) {
    expect(Object.hasOwn(available, name)).toBe(true);
    available[name]--;
    expect(available[name]).toBeGreaterThanOrEqual(0);
  }

  const editor = workspace.getByRole("region", { name: "Visual deck editor", exact: true });
  await editor.getByRole("button", { name: /copies Island Mainboard/ }).click();
  const selected = editor.getByRole("region", { name: "Selected card", exact: true });
  await selected.getByLabel("Card name", { exact: true }).fill("Unloaded draft card");
  await expect(list).toHaveCount(0);
  await expect(land.getByText("Catalog details are incomplete.")).toBeVisible();
  await expect(early.getByText("Catalog details are incomplete.")).toBeVisible();
  await expect(sample).toBeEnabled();
  await selected.getByLabel("Card name", { exact: true }).fill("Island");
  await expect(list).toHaveCount(0);
  await selected.getByLabel("Quantity", { exact: true }).fill("2");
  await expect(sampler.getByText("Add at least seven mainboard copies to sample.")).toBeVisible();
  await expect(sample).toBeDisabled();
  await expect(list).toHaveCount(0);
});

test("@browser-lifecycle reviews bulk changes and exports structured metadata at phone width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 760 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Narrow workspace playtester");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain\nMaybeboard:\n1 Command Tower (cmr) 479 #Ramp",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  const review = workspace.getByRole("region", { name: "Import review" });
  await expect(review.getByText("101 cards to import")).toBeVisible();
  await expect(workspace.getByText("0 / 100", { exact: true })).toBeVisible();
  await review.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();
  const sizes = await workspace.evaluate((element) => ({
    workspace: element.scrollWidth <= element.clientWidth,
    page: document.documentElement.scrollWidth <= innerWidth,
  }));
  expect(sizes).toEqual({ workspace: true, page: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  const ready = page.waitForEvent("download");
  await workspace.getByRole("button", { name: "Download Null Priority JSON", exact: true }).click();
  const download = await ready;
  const exported = JSON.parse(await readFile((await download.path())!, "utf8"));
  expect(exported.format).toBe("quorune-deck");
  expect(exported.deck.entries.find((entry: { name: string }) => entry.name === "Command Tower")).toMatchObject({
    board: "maybeboard", quantity: 1, tags: ["#Ramp"], printing: { set_code: "cmr", collector_number: "479" },
  });
});

test("@browser-lifecycle creates and revokes a read-only share of the settled revision", async ({ page, browser }) => {
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Sharing playtester");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("A private draft goes public");
  await workspace.getByRole("searchbox", { name: "Find a card" }).fill("Mountain");
  await workspace.getByRole("button", { name: "Add Mountain to Mainboard", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  const share = workspace.locator(".deck-workspace-sharing");
  await share.locator("summary").click();
  await expect(share).toContainText("Private");
  await share.getByRole("button", { name: "Create share link", exact: true }).click();
  await expect(share).toContainText("Link active");
  const url = await share.getByLabel("Read-only URL", { exact: true }).inputValue();
  const guestless = await browser.newContext();
  try {
    const reader = await guestless.newPage();
    expect((await reader.goto(url))?.ok()).toBe(true);
    await expect(reader.getByRole("heading", { name: "A private draft goes public", exact: true })).toBeVisible();
    await expect(reader.getByText("Mountain", { exact: true })).toBeVisible();
    await expect(reader.getByRole("button", { name: "Save draft", exact: true })).toHaveCount(0);
    await share.getByRole("button", { name: "Revoke link", exact: true }).click();
    await expect(share).toContainText("Link revoked.");
    expect((await reader.reload())?.status()).toBe(404);
  } finally {
    await guestless.close();
  }
});

test("@browser-lifecycle reopens a portable file and keeps its printing through a reviewed text edit", async ({ page }) => {
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Portable deck editor");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  const printing = { set_code: "cmr", collector_number: "350", language: "ja", finish: "etched",
    scryfall_id: "ba96faa9-2e4f-45b8-851a-0cdb7b40270b" };
  const envelope = { format: "quorune-deck", version: 1, deck: {
    name: "Portable Commander", metadata: { format: "commander" }, entries: [
      { name: "Krenko, Tin Street Kingpin", quantity: 1, board: "commander", tags: [] },
      { name: "Mountain", quantity: 98, board: "mainboard", tags: [] },
      { name: "Command Tower", quantity: 1, board: "mainboard", tags: ["Mana fixing"], printing },
    ],
  } };
  await workspace.getByLabel("Open text or JSON file").setInputFiles({
    name: "portable-commander.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(envelope)),
  });
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Edit current deck text", exact: true }).click();
  const text = workspace.getByLabel("Deck text or Null Priority JSON");
  await text.fill((await text.inputValue()).replace("98 Mountain", "97 Mountain"));
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByText("Changes if replaced", { exact: true }).click();
  await expect(workspace.getByText(/−1 × Mountain/)).toBeVisible();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  const downloaded = page.waitForEvent("download");
  await workspace.getByRole("button", { name: "Download Null Priority JSON", exact: true }).click();
  const exported = JSON.parse(await readFile((await (await downloaded).path())!, "utf8"));
  expect(exported.deck.metadata).toEqual({ format: "commander" });
  expect(exported.deck.entries.find((entry: { name: string }) => entry.name === "Command Tower")).toMatchObject({
    printing, tags: ["Mana fixing"],
  });
});


test("@browser-lifecycle reviews and saves a complete portrait artwork card", async ({ page }, info) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Artwork playtester");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  const artwork = workspace.getByTestId("deck-artwork");
  await expect(artwork).toHaveCount(0);
  await workspace.getByRole("searchbox", { name: "Find a card" }).fill("Krenko, Tin Street Kingpin");
  await workspace.getByRole("button", { name: "Add Krenko, Tin Street Kingpin to Mainboard", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await artwork.locator("summary").click();

  const sample = process.env.QUORUNE_ARTWORK_PROOF_SAMPLE;
  // Public CI creates a tiny original illustration locally; visual QA can supply a larger one.
  const png = sample ?? {
    name: "artwork.png", mimeType: "image/png",
    buffer: Buffer.from(await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 96;
      canvas.height = 64;
      const paint = canvas.getContext("2d")!;
      paint.fillStyle = "#36615a";
      paint.fillRect(0, 0, 96, 64);
      paint.fillStyle = "#c79654";
      paint.fillRect(28, 8, 40, 48);
      return canvas.toDataURL("image/png").split(",")[1];
    }), "base64"),
  };
  await artwork.getByLabel("Original PNG", { exact: true }).setInputFiles(png);
  await artwork.getByRole("button", { name: "Import candidate", exact: true }).click();
  const frame = artwork.getByTestId("artwork-card-face");
  await expect(frame.getByText("Krenko, Tin Street Kingpin", { exact: true })).toBeVisible();
  await expect(frame.getByRole("img", { name: "red mana", exact: true })).toBeVisible();
  await expect(frame.getByText("Legendary Creature — Goblin", { exact: true })).toBeVisible();
  await expect(frame.getByTestId("artwork-card-rules")).toContainText("create a number of 1/1 red Goblin creature tokens");
  await expect(frame.getByText("1/2", { exact: true })).toBeVisible();
  const image = frame.getByRole("img", { name: "Alternate artwork for Krenko, Tin Street Kingpin" });
  await expect.poll(() => image.evaluate((value) => (value as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);

  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect.poll(() => frame.evaluate((element) => {
      const box = element.getBoundingClientRect();
      return Math.abs(box.width / box.height - 5 / 7);
    })).toBeLessThan(.001);
    await expect.poll(() => frame.getByTestId("artwork-card-rules").evaluate((text) =>
      text.scrollHeight - text.clientHeight)).toBeLessThanOrEqual(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    if (sample) await frame.screenshot({ path: info.outputPath("themed-card-" + width + ".png") });
  }

  await artwork.getByRole("button", { name: "Preview", exact: true }).click();
  await artwork.getByRole("button", { name: "Approve for face", exact: true }).click();
  await artwork.getByLabel("Include Krenko, Tin Street Kingpin", { exact: true }).check();
  await artwork.getByLabel("Artwork revision name", { exact: true }).fill("Lantern glow");
  await artwork.getByRole("button", { name: "Save artwork revision", exact: true }).click();
  await artwork.getByRole("button", { name: "Use this artwork revision", exact: true }).click();
  await artwork.getByRole("button", { name: "Preview selected artwork", exact: true }).click();
  await expect(frame.getByTestId("artwork-card-rules")).toContainText("Whenever Krenko");
  await workspace.getByLabel("Deck name", { exact: true }).fill("Different saved deck revision");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(workspace.getByText("Saved draft · revision 2", { exact: true })).toBeVisible();
  await expect(artwork).toHaveCount(1);
  await expect(artwork).not.toHaveAttribute("open", "");
  await artwork.locator("summary").click();
  await expect(artwork.getByText("No candidates for this face.", { exact: true })).toBeVisible();
  await expect(artwork.getByRole("button", { name: "Preview selected artwork", exact: true })).toHaveCount(0);
});
