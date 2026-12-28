import { allowArtwork } from "./support/personalModel";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { abortCardImages, abortDeckEditorMedia, abortDeckPrintings } from "./support/deckEditorMocks.ts";

for (const [provider, deckId, source] of [
  ["mtggoldfish", "7601404", "https://www.mtggoldfish.com/deck/7601404#paper"],
  ["mtgtop8", "847547", "https://www.mtgtop8.com/event?e=85243&d=847547&f=cEDH"],
  ["mtgwtf", "cmm-sliver-swarm", "https://mtg.wtf/deck/cmm/sliver-swarm"],
  ["archidekt", "9011001", "https://archidekt.com/decks/9011001/"],
  ["tappedout", "quorune-workspace-9011001", "https://tappedout.net/mtg-decks/quorune-workspace-9011001/"],
]) {
  test(`@browser-lifecycle a ${provider} link shows the imported list before rules coverage and preserves its source`, async ({ page }) => {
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
    await abortDeckEditorMedia(page);
    await page.goto("/");
    await page.getByTestId("display-name").fill("Public deck importer");
    await page.getByTestId("create-guest").click();
    await page.getByRole("link", { name: "Decks", exact: true }).click();
    const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
    const name = `${provider} draft`;
    await workspace.getByLabel("Deck name", { exact: true }).fill(name);
    await expect(workspace.getByRole("button", { name: "Public deck link", exact: true })).toHaveAttribute("aria-pressed", "true");
    const releaseCoverage = Promise.withResolvers<void>();
    await page.route("**/api/v1/me/deck-editor/check?coverage=true", async (route) => {
      await releaseCoverage.promise;
      await route.fulfill({ json: { issues: [], legality_issues: [], preflight: null } });
    });
    const url = workspace.getByLabel("Public deck URL", { exact: true });
    await expect(url).toHaveAccessibleDescription(/MTGGoldfish.*MTGTop8.*MTG\.WTF/);
    await url.fill(source);
    await workspace.getByRole("button", { name: "Import deck", exact: true }).click();
    try {
      await expect(workspace.getByRole("region", { name: "Visual deck editor" })).toBeVisible();
      await expect(workspace.getByRole("button", { name: /Mountain.*Mainboard/ })).toHaveCount(2);
      await expect(workspace.getByText("Checking Commander legality and rules coverage…")).toBeVisible();
    } finally {
      releaseCoverage.resolve();
    }
    await expect(workspace.getByText("Commander legality passed.")).toBeVisible();
    await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();

    const saved = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks/draft")
      && response.request().method() === "POST");
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    await page.getByRole("button", { name: "Save as public", exact: true }).click();
    const response = await saved;
    expect(response.ok(), await response.text()).toBe(true);
    const { deck } = await response.json();
    await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
    await workspace.getByRole("link", { name: "Back to Your decks", exact: true }).click();
    const savedLink = page.getByRole("complementary", { name: "Your decks" }).getByRole("link", { name: new RegExp(name) })
      .and(page.locator(`a[href="#/decks/${deck.id}"]`));
    await savedLink.click();
    await expect(page).toHaveURL(new RegExp("/decks/" + deck.id + "$"));
    const reopened = await page.evaluate(async (id) => {
      const reply = await fetch("/api/v1/me/decks/" + id + "?workspace=true", {
        headers: { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab") ?? "" },
      });
      return (await reply.json()).deck;
    }, deck.id);
    expect(reopened).toMatchObject({ name, source, metadata: { import_provider: provider }, entries, commanders: [commander] });
    await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();
    await expect(workspace.getByRole("button", { name: /Mountain.*Mainboard/ })).toHaveCount(2);
  });
}

for (const kind of ["txt", "csv"] as const) {
  test("@browser-lifecycle ManaBox file ." + kind + " preserves commander choices and printings after reload", async ({ page }) => {
    const csv = kind === "csv";
    const commanders = csv ? ["Krenko, Tin Street Kingpin"] : ["Thrasios, Triton Hero", "Vial Smasher the Fierce"];
    const name = csv ? "ManaBox goblins" : "ManaBox partners";
    const lines = csv ? [
      "Name,Set code,Collector number,Foil,Quantity,ManaBox ID,Language",
      '"Krenko, Tin Street Kingpin",WAR,137,normal,1,101,en',
      "Mountain,M21,269,foil,99,102,en",
    ] : [
      "// COMMANDER", "1 Thrasios, Triton Hero", "1 Vial Smasher the Fierce", "",
      "// LANDS", "60 Mountain (M21) 269 *F*", "38 Mountain (DMU) 272",
    ];
    const lands = csv ? [
      { name: "Mountain", board: "mainboard", quantity: 99,
        printing: { set_code: "m21", collector_number: "269", finish: "foil", language: "en" } },
    ] : [
      { name: "Mountain", board: "mainboard", quantity: 60,
        printing: { set_code: "m21", collector_number: "269", finish: "foil" } },
      { name: "Mountain", board: "mainboard", quantity: 38,
        printing: { set_code: "dmu", collector_number: "272" } },
    ];
    const leaders = commanders.map(card => ({
      name: card, board: "commander", quantity: 1,
      ...(csv ? { printing: { set_code: "war", collector_number: "137", finish: "nonfoil", language: "en" } } : {}),
    }));

    await page.setViewportSize({ width: 1366, height: 768 });
    await abortDeckEditorMedia(page);
    await page.goto("/");
    await page.getByTestId("display-name").fill("ManaBox importer");
    await page.getByTestId("create-guest").click();
    await page.getByRole("link", { name: "Decks", exact: true }).click();
    await page.getByRole("complementary", { name: "Your decks" }).getByRole("link", { name: "New deck", exact: true }).click();
    const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
    await workspace.getByLabel("Deck name", { exact: true }).fill(name);
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    const file = workspace.getByLabel(/Open .*file/i);
    expect((await file.getAttribute("accept"))?.split(",")).toContain("." + kind);
    if (csv) {
      await file.setInputFiles({
        name: "oversized.csv", mimeType: "text/csv",
        buffer: Buffer.from("Private binder," + "x".repeat(100_000)),
      });
      const invalid = page.waitForResponse(r => r.url().endsWith("/api/v1/me/deck-editor/import")
        && r.request().method() === "POST");
      await workspace.getByRole("button", { name: "Review import", exact: true }).click();
      const rejected = await invalid;
      expect(rejected.status()).toBe(422);
      const message = await rejected.text();
      expect(message).toContain("100,000");
      expect(message).not.toContain("Private binder");
    }
    await file.setInputFiles({
      name: "deck." + kind, mimeType: csv ? "text/csv" : "text/plain",
      buffer: Buffer.from("\uFEFF" + lines.join("\r\n")),
    });
    await expect(workspace.getByLabel("Deck text or Null Priority JSON")).toHaveValue(lines.join("\n"));
    const preview = page.waitForResponse(r => r.url().endsWith("/api/v1/me/deck-editor/import")
      && r.request().method() === "POST");
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    const response = await preview;
    expect(response.ok(), await response.text()).toBe(true);
    expect((await response.json()).deck).toMatchObject({
      commanders: csv ? [] : commanders,
      entries: [...leaders.map(row => ({ ...row, board: csv ? "mainboard" : "commander" })), ...lands],
    });
    const review = workspace.getByRole("region", { name: "Import review" });
    await expect(review.getByRole("heading", { name: "100 cards to import" })).toBeVisible();
    for (const card of commanders) {
      await expect(review.getByRole("listitem").filter({ hasText: card })).toContainText(csv ? "Mainboard" : "Commander");
    }
    await review.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    const editor = workspace.getByRole("region", { name: "Visual deck editor" });
    const rows = editor.getByRole("list", { name: "Deck entries" });
    if (csv) {
      await rows.getByRole("button", { name: /Krenko, Tin Street Kingpin Mainboard/ }).click();
      await workspace.getByRole("region", { name: "Selected card" })
        .getByRole("combobox", { name: "Board", exact: true }).selectOption("commander");
    }
    for (const card of commanders) {
      await expect(rows.getByRole("button", { name: card + " Commander" })).toBeVisible();
    }
    const saved = page.waitForResponse(r => r.url().endsWith("/api/v1/me/decks/draft")
      && r.request().method() === "POST");
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    await page.getByRole("button", { name: "Save as private", exact: true }).click();
    const result = await saved;
    expect(result.ok(), await result.text()).toBe(true);
    const id = (await result.json()).deck.id;
    await expect(page).toHaveURL(new RegExp("/decks/" + id + "$"));
    await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
    const reopened = page.waitForResponse(r => r.url().endsWith("/api/v1/me/decks/" + id + "?workspace=true"));
    await page.reload();
    const loaded = await reopened;
    expect(loaded.ok(), await loaded.text()).toBe(true);
    expect((await loaded.json()).deck).toMatchObject({ name, commanders, entries: [...leaders, ...lands] });
    await expect(rows.getByRole("button", { name: /Mountain Mainboard/ })).toHaveCount(lands.length);
    for (const card of commanders) {
      await expect(rows.getByRole("button", { name: card + " Commander" })).toBeVisible();
    }
  });
}

test("@browser-lifecycle saves, reopens and submits the exact library workspace revision", async ({ page }) => {
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Workspace playtester");
  await page.getByTestId("create-guest").click();
  let roomRequests = 0;
  let deckSubmissions = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/rooms") roomRequests++;
    if (request.method() === "PUT" && new URL(request.url()).pathname.endsWith("/deck")) deckSubmissions++;
  });
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const library = page.getByRole("complementary", { name: "Your decks", exact: true });
  await library.getByRole("link", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("Library-built goblins");
  await workspace.getByRole("button", { name: "Build from scratch", exact: true }).click();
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
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  const savedId = (await (await savedDraft).json()).deck.id;
  await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
  expect(roomRequests).toBe(0);

  await workspace.getByRole("link", { name: "Back to Your decks", exact: true }).click();
  await library.getByRole("link", { name: /Library-built goblins/ }).click();
  await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();
  await workspace.getByRole("button", { name: /Mountain.*Mainboard/ }).click();
  await expect(workspace.getByLabel("Tags", { exact: true })).toHaveValue("Mana base");
  await workspace.getByRole("button", { name: "Check legality and card coverage", exact: true }).click();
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
    await workspace.getByRole("button", { name: "Check and start a lobby", exact: true }).click();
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
  await abortDeckEditorMedia(page);
  await page.route("**/api/v1/me/deck-editor/check?coverage=true", (route) => {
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
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Commander:\n1 Krenko, Tin Street Kingpin #Lead\nMainboard:\n60 Mountain (m21) 269\n39 Mountain (dmu) 272\nMaybeboard:\n1 Mountain",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const editor = workspace.getByRole("region", { name: "Visual deck editor", exact: true });
  const sections = editor.getByRole("list", { name: "Visible deck sections" });
  const mainboard = sections.getByRole("button", { name: "Mainboard 99", exact: true });
  await mainboard.click();
  const lead = editor.getByRole("checkbox", { name: "Lead", exact: true });
  await editor.locator("summary", { hasText: "Filter by tags" }).click();
  await lead.check();
  await editor.locator("summary", { hasText: "Filter by tags" }).click();
  await editor.getByLabel("Filter cards, types, and tags").fill("Krenko");
  await expect(editor.getByRole("button", { name: /Mountain.*Mainboard/ })).toHaveCount(0);
  await workspace.getByRole("button", { name: "Check legality and card coverage", exact: true }).click();
  const overview = workspace.getByRole("region", { name: "Current checks" });
  await expect(overview.getByText("Rules review needed", { exact: true })).toBeVisible();
  await expect(overview.getByText("2 entries need rules review", { exact: true })).toBeVisible();
  const review = overview.getByRole("list", { name: "Deck entries needing rules review" });
  await expect(review.getByText("Casting cost needs additional rules support", { exact: true })).toHaveCount(2);
  const first = review.getByRole("button", { name: "Mountain · Mainboard · M21 #269", exact: true });
  await first.focus();
  await first.press("Enter");
  const selected = editor.getByRole("region", { name: "Selected card", exact: true });
  await expect(selected.getByText("M21 #269", { exact: true })).toBeVisible();
  await expect(editor.locator('[data-deck-entry="1"]')).toBeFocused();
  await expect(editor.getByLabel("Filter cards, types, and tags")).toHaveValue("");
  await expect(mainboard).toHaveAttribute("aria-pressed", "true");
  await expect(sections.getByRole("button", { name: "Maybeboard 1", exact: true })).toHaveAttribute("aria-pressed", "false");
  const tagFilter = editor.locator("summary", { hasText: "Filter by tags" });
  await tagFilter.click();
  await expect(lead).not.toBeChecked();
  await tagFilter.click();
  await review.getByRole("button", { name: "Mountain · Mainboard · DMU #272", exact: true }).click();
  await expect(selected.getByText("DMU #272", { exact: true })).toBeVisible();
  await expect(editor.locator('[data-deck-entry="2"]')).toBeFocused();
  await expect(editor.getByText("Rules review needed", { exact: true })).toHaveCount(2);
  await expect(editor.locator("[data-deck-entry]").first()).toHaveAttribute("data-deck-entry", "1");
  await expect(editor.locator("[data-rules-review]")).toHaveCount(2);
  await selected.getByLabel("Quantity", { exact: true }).fill("38");
  await expect(overview.getByText("Rules review needed", { exact: true })).toHaveCount(0);
  await expect(editor.getByText("Rules review needed", { exact: true })).toHaveCount(0);
  await workspace.getByRole("button", { name: "Check legality and card coverage", exact: true }).click();
  await editor.getByRole("button", { name: "Remove Mountain and find a replacement" }).first().click();
  await expect(editor.locator("[data-deck-catalog-search]")).toBeFocused();
  await expect(editor.getByRole("button", { name: "Remove one Mountain" })).toHaveCount(1);
});

test("@browser-lifecycle filters exact saved tag groups alongside board and text", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Tag grouping reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const library = page.getByRole("complementary", { name: "Your decks", exact: true });
  await library.getByRole("link", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("Tagged starter list");
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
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
  const names = rows.locator("[data-deck-entry] .deck-editor-card-label > strong");
  await expect(editor.getByLabel("Order cards")).toHaveValue("type");
  await expect(names).toHaveText(["Krenko, Tin Street Kingpin", "Arcane Signet", "Sol Ring", "Mountain"]);
  await expect(rows.getByRole("button", { name: "Add one Sol Ring" })).toHaveCount(0);
  await expect(rows.getByRole("button", { name: "Add one Mountain" })).toBeVisible();
  await editor.getByRole("button", { name: "Compact", exact: true }).click();
  await editor.getByLabel("Jump to card type").selectOption({ label: "Artifacts (2)" });
  await expect(rows.getByRole("button", { name: /copies Arcane Signet Mainboard/ })).toBeFocused();
  await expect(selected.getByLabel("Card name", { exact: true })).toHaveValue("Arcane Signet");
  await rows.getByRole("button", { name: "Remove one Sol Ring" }).click();
  await expect(rampant).toHaveCount(0);
  await editor.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(rampant).toBeVisible();
  const find = editor.getByRole("searchbox", { name: "Find a card" });
  await find.fill("Sol Ring");
  await editor.getByRole("button", { name: "View Sol Ring in deck" }).click();
  await expect(selected.getByLabel("Quantity", { exact: true })).toHaveValue("1");
  await editor.getByRole("button", { name: "List", exact: true }).click();
  await editor.getByLabel("Order cards").selectOption("list");
  await expect(names).toHaveText(["Krenko, Tin Street Kingpin", "Mountain", "Sol Ring", "Arcane Signet"]);
  await editor.getByLabel("Order cards").selectOption("type");
  await mountain.click();
  await selected.getByLabel("Tags", { exact: true }).fill("ramp, Draw");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
  await workspace.getByRole("link", { name: "Back to Your decks", exact: true }).click();
  await library.getByRole("link", { name: /Tagged starter list/ }).click();

  const sections = editor.getByRole("list", { name: "Visible deck sections" });
  const commanderFilter = sections.getByRole("button", { name: "Commander 1", exact: true });
  const mainboardFilter = sections.getByRole("button", { name: "Mainboard 3", exact: true });
  const maybeboardFilter = sections.getByRole("button", { name: "Maybeboard 1", exact: true });
  await expect(commanderFilter).toHaveAttribute("aria-pressed", "true");
  await expect(mainboardFilter).toHaveAttribute("aria-pressed", "true");
  await expect(maybeboardFilter).toHaveAttribute("aria-pressed", "false");
  await expect(island).toHaveCount(0);
  await maybeboardFilter.click();
  await expect(island).toBeVisible();

  const tagsDisclosure = editor.locator("summary", { hasText: "Filter by tags" });
  await tagsDisclosure.click();
  const rampOption = editor.getByRole("checkbox", { name: "Ramp", exact: true });
  await expect(rampOption).toHaveCount(1);
  await rampOption.check();
  await tagsDisclosure.click();
  await expect(mountain).toBeVisible();
  await expect(commander).toBeVisible();
  await expect(island).toBeVisible();
  await expect(rampant).toHaveCount(0);
  await commander.click();
  await expect(selected.getByLabel("Tags", { exact: true })).toHaveValue("#Ramp");

  await commanderFilter.click();
  await maybeboardFilter.click();
  await expect(rows.getByRole("button", { name: /copies/ })).toHaveCount(1);
  await mountain.click();
  await expect(selected.getByLabel("Tags", { exact: true })).toHaveValue("ramp,Draw");
  const search = editor.getByLabel("Filter cards, types, and tags");
  await search.fill("Forest");
  await expect(mountain).toHaveCount(0);
  await search.fill("Ramp");
  await expect(mountain).toBeVisible();
  await expect(rampant).toHaveCount(0);
  await tagsDisclosure.click();
  await rampOption.uncheck();
  await tagsDisclosure.click();
  await expect(rampant).toBeVisible();
});

test("@browser-lifecycle toggles quick tags without changing custom groups", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Quick tags owner");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  await page.getByRole("button", { name: "Your decks", exact: true }).click();
  const library = page.getByRole("complementary", { name: "Your decks", exact: true });
  await library.getByRole("link", { name: "New deck", exact: true }).click();

  const name = "Quick tags test draft";
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByLabel("Deck name", { exact: true }).fill(name);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Mainboard:\n1 Command Tower #Ramp #utility-mana\n1 Mountain #lands",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();

  const editor = workspace.getByRole("region", { name: "Visual deck editor" });
  const selected = editor.getByRole("region", { name: "Selected card" });
  const tower = editor.getByRole("button", { name: /Command Tower Mainboard/ });
  const mountain = editor.getByRole("button", { name: /Mountain Mainboard/ });
  const filter = editor.locator("summary", { hasText: "Filter by tags" });
  const rampFilter = editor.locator(".deck-editor-tag-filter").getByRole("checkbox", { name: "Ramp", exact: true });
  const group = selected.getByRole("group", { name: "Quick tags" });
  const ramp = group.getByRole("button", { name: "Ramp", exact: true });
  const interaction = group.getByRole("button", { name: "Interaction", exact: true });
  const draw = group.getByRole("button", { name: "Draw", exact: true });
  const tags = selected.getByLabel("Tags", { exact: true });
  await tower.click();
  await expect(ramp).toHaveAttribute("aria-pressed", "true");

  await filter.click();
  await rampFilter.check();
  await filter.click();
  await expect(mountain).toHaveCount(0);
  await tags.fill("#Ramp,  rAmP ,#utility-mana,Custom Label");
  await filter.click();
  await expect(rampFilter).toHaveCount(1);
  await filter.click();
  await ramp.click();
  await expect(ramp).toHaveAttribute("aria-pressed", "false");
  await expect(tags).toHaveValue("#utility-mana,Custom Label");
  await expect(filter).toHaveText("Filter by tags");
  await expect(mountain).toBeVisible();

  await interaction.focus();
  await interaction.press("Space");
  await draw.click();
  await expect(interaction).toHaveAttribute("aria-pressed", "true");
  await expect(draw).toHaveAttribute("aria-pressed", "true");
  await tags.fill("#utility-mana,Custom Label,Interaction,dRaW");
  await expect(draw).toHaveAttribute("aria-pressed", "true");
  await draw.click();
  await expect(draw).toHaveAttribute("aria-pressed", "false");
  await expect(interaction).toHaveAttribute("aria-pressed", "true");
  await draw.click();
  await ramp.click();
  await expect(tags).toHaveValue("#utility-mana,Custom Label,Interaction,Draw,Ramp");
  await filter.click();
  await editor.getByRole("checkbox", { name: "Custom Label", exact: true }).check();
  await filter.click();
  await expect(tower).toBeVisible();
  await expect(mountain).toHaveCount(0);

  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
  await workspace.getByRole("link", { name: "Back to Your decks", exact: true }).click();
  await library.getByRole("link", { name: new RegExp(name) }).click();
  await tower.click();
  await expect(tags).toHaveValue("#utility-mana,Custom Label,Interaction,Draw,Ramp");
  for (const preset of [interaction, draw, ramp]) {
    await expect(preset).toHaveAttribute("aria-pressed", "true");
  }

  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  const downloaded = page.waitForEvent("download");
  await workspace.getByRole("link", { name: "Share & export" }).click();
  await workspace.getByRole("button", { name: "Download Null Priority JSON" }).click();
  const exported = JSON.parse(await readFile(await (await downloaded).path(), "utf-8"));
  expect(exported.deck.entries.map((entry: { name: string; tags: string[] }) => [entry.name, entry.tags])).toEqual([
    ["Command Tower", ["#utility-mana", "Custom Label", "Interaction", "Draw", "Ramp"]],
    ["Mountain", ["#lands"]],
  ]);
});

test("@browser-lifecycle compares the stored revision pair despite working edits", async ({ page }) => {
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Saved predecessor reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  const title = "Printing and board history";
  await workspace.getByLabel("Deck name", { exact: true }).fill(title);
  const tower = { name: "Command Tower", quantity: 1, board: "mainboard", tags: ["fixing"] };
  const mountain = { name: "Mountain", quantity: 2, board: "mainboard", tags: [] };
  const plains = { name: "Plains", quantity: 1, board: "sideboard", tags: ["trial"] };
  async function save(revision: number, entries: object[]) {
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    await workspace.getByLabel("Deck text or Null Priority JSON").fill(JSON.stringify({
      format: "quorune-deck", version: 1, deck: { name: title, commanders: [], entries },
    }));
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    if (revision > 1) await workspace.getByRole("button", { name: "Confirm full replacement" }).click();
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    if (revision === 1) await page.getByRole("button", { name: "Save as public", exact: true }).click();
    await expect(workspace.getByText("Saved draft · revision " + revision, { exact: true })).toBeVisible();
  }

  await save(1, [
    { ...tower, printing: { set_code: "cmr", collector_number: "479" } }, mountain, plains,
  ]);
  const comparison = workspace.getByRole("region", { name: "Revision summary" });
  await expect(comparison).toContainText("First saved revision.");
  const historyRequests: string[] = [];
  const deckWrites: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.includes("/previous-revision")) historyRequests.push(request.method() + " " + path);
    if (path.startsWith("/api/v1/me/decks") && request.method() !== "GET") deckWrites.push(path);
  });
  await save(2, [
    { ...tower, printing: { set_code: "sld", collector_number: "758" } },
    { ...mountain, quantity: 3 }, { ...plains, board: "maybeboard", tags: ["consider"] },
  ]);
  await workspace.getByRole("button", { name: "Add one Mountain", exact: true }).click();
  const editor = workspace.getByRole("region", { name: "Visual deck editor" });
  await expect(editor.getByRole("button", { name: /4 copies Mountain Mainboard/ })).toBeVisible();
  await expect(comparison.getByRole("list", { name: "Printings changed" })).toContainText("CMR #479 → SLD #758");
  await expect(comparison.getByRole("list", { name: "Cards added" }).getByRole("listitem")).toHaveText([
    "1 × Mountain · Mainboard", "1 × Plains · Maybeboard",
  ]);
  await expect(comparison.getByRole("list", { name: "Cards removed" })).toContainText("1 × Plains · Sideboard");
  await expect(editor.getByRole("button", { name: /4 copies Mountain Mainboard/ })).toBeVisible();
  expect(historyRequests).toEqual([expect.stringMatching(/^GET .*\/previous-revision$/)]);
  expect(deckWrites).toEqual(["/api/v1/me/decks/draft"]);
  await comparison.getByRole("link", { name: "View revision 1" }).click();
  await page.getByRole("dialog", { name: "Unsaved changes" }).getByRole("button", { name: "Keep local draft" }).click();
  await expect(workspace.getByText("Archived revision 1", { exact: false })).toBeVisible();
  await expect(workspace.getByRole("button", { name: "Save draft", exact: true })).toHaveCount(0);
  await page.goBack();
  await expect(editor.getByRole("button", { name: /4 copies Mountain Mainboard/ })).toBeVisible();
});

test("@browser-lifecycle checks saved revision legality on demand in the current catalog", async ({ page }) => {
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Legality history reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByLabel("Deck name", { exact: true }).fill("Commander legality revisions");

  async function save(manaList: string, revision: number) {
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    await workspace.getByLabel("Deck text or Null Priority JSON")
      .fill("Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n" + manaList);
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    if (revision > 1) await workspace.getByRole("button", { name: "Confirm full replacement" }).click();
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    if (revision === 1) await page.getByRole("button", { name: "Save as public", exact: true }).click();
    await expect(workspace.getByText("Saved draft · revision " + revision, { exact: true })).toBeVisible();
  }

  const legalityMethods: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.endsWith("/previous-revision/legality")) legalityMethods.push(request.method());
  });
  await save("99 Mountain", 1);
  await save("98 Mountain\n1 Island", 2);
  const comparison = workspace.getByRole("region", { name: "Revision summary" });
  const disclosure = comparison.locator("summary", { hasText: "Commander legality" });
  await disclosure.click();
  const legality = comparison.getByRole("region", { name: "Current Commander legality comparison" });
  await expect(legality.getByText("Check both saved revisions against the same current Commander catalog.")).toBeVisible();
  expect(legalityMethods).toEqual([]);
  const release = Promise.withResolvers<void>();
  await page.route("**/previous-revision/legality", async (route) => {
    await release.promise;
    await route.continue();
  });
  try {
    await legality.getByRole("button", { name: "Check Commander legality" }).click();
    await expect(legality.getByRole("button", { name: "Checking legality…" })).toBeDisabled();
  } finally {
    release.resolve();
  }
  const issues = legality.getByRole("list", { name: "Added legality issues" });
  await expect(issues).toContainText("Island");
  await expect(issues).toContainText(/outside commander identity/i);
  await expect(legality.locator("time")).toHaveAttribute("datetime", /^\d{4}-\d{2}-\d{2}$/);
  await expect(legality.getByText("No issues found", { exact: true })).toBeVisible();
  await expect(workspace.getByRole("button", { name: "Save draft", exact: true })).toBeDisabled();
  expect(legalityMethods).toEqual(["GET"]);
  await disclosure.click();
  await expect(legality).toBeHidden();
});

test("@browser-lifecycle counts exact printed colored pips from starting copies", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Mana breakdown reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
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
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Mana production reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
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
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Opening hand reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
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
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Narrow workspace playtester");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain\nMaybeboard:\n1 Command Tower (cmr) 479 #Ramp",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  const review = workspace.getByRole("region", { name: "Import review" });
  await expect(review.getByText("101 cards to import")).toBeVisible();
  await expect(workspace.getByRole("region", { name: "Visual deck editor" })).toHaveCount(0);
  await review.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await expect(workspace.getByText("100 / 100", { exact: true })).toBeVisible();
  const sizes = await workspace.evaluate((element) => ({
    workspace: element.scrollWidth <= element.clientWidth,
    page: document.documentElement.scrollWidth <= innerWidth,
  }));
  expect(sizes).toEqual({ workspace: true, page: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  const ready = page.waitForEvent("download");
  await workspace.locator(".deck-export > summary").click();
  await workspace.getByRole("button", { name: "Download Null Priority JSON", exact: true }).click();
  const download = await ready;
  const exported = JSON.parse(await readFile((await download.path())!, "utf8"));
  expect(exported.format).toBe("quorune-deck");
  expect(exported.deck.entries.find((entry: { name: string }) => entry.name === "Command Tower")).toMatchObject({
    board: "maybeboard", quantity: 1, tags: ["#Ramp"], printing: { set_code: "cmr", collector_number: "479" },
  });
});

test("@browser-lifecycle creates and revokes a read-only share of the settled revision", async ({ page, browser }) => {
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Sharing playtester");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("A private draft goes public");
  await workspace.getByRole("button", { name: "Build from scratch", exact: true }).click();
  await workspace.getByRole("searchbox", { name: "Find a card" }).fill("Mountain");
  await workspace.getByRole("button", { name: "Add Mountain to Mainboard", exact: true }).click();
  await workspace.getByRole("checkbox", { name: "List in Public decks" }).uncheck();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await workspace.getByRole("link", { name: "Share & export" }).click();
  const share = workspace.locator(".deck-workspace-sharing");
  await expect(share.getByRole("heading", { name: "Share saved revision" })).toBeVisible();
  await expect(share.getByRole("button", { name: "Copy public URL" })).toHaveCount(0);
  await share.getByRole("button", { name: "Create share link", exact: true }).click();
  await expect(share).toContainText("Read-only link created.");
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

test("@browser-lifecycle automatically shares and revokes selected artwork on one public revision", async ({ page, browser }) => {
  await abortDeckEditorMedia(page);
  await allowArtwork(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Public artwork browser owner");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  const title = "One public artwork revision";
  await workspace.getByLabel("Deck name", { exact: true }).fill(title);
  await workspace.getByRole("button", { name: "Build from scratch", exact: true }).click();
  await workspace.getByRole("searchbox", { name: "Find a card" }).fill("Mountain");
  await workspace.getByRole("button", { name: "Add Mountain to Mainboard", exact: true }).click();
  const listed = workspace.getByLabel("List in Public decks", { exact: true });
  await listed.check();
  const saveButton = workspace.getByRole("button", { name: "Save draft", exact: true });
  const saved = page.waitForResponse((reply) => reply.url().endsWith("/api/v1/me/decks/draft")
    && reply.request().method() === "POST");
  await saveButton.click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  const { deck } = await (await saved).json();
  expect(deck.public).toBe(true);
  const publicPath = "/api/v1/public/decks/" + deck.id + "/artwork";
  const panel = page.getByTestId("deck-artwork");
  await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await panel.getByLabel("Image format").selectOption("illustration");
  await panel.getByLabel("Original image", { exact: true }).setInputFiles({
    name: "original.png", mimeType: "image/png", buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgCP0PAAGtAVWRWINUAAAAAElFTkSuQmCC", "base64",
    ),
  });
  await panel.getByRole("button", { name: "Import candidate", exact: true }).click();
  await panel.getByRole("button", { name: "Approve for face", exact: true }).click();
  await panel.getByRole("checkbox", { name: "Include Mountain", exact: true }).check();
  await panel.getByLabel("Artwork revision name").fill("Private artwork revision name");
  await panel.getByRole("button", { name: "Save artwork revision", exact: true }).click();
  await expect(panel.getByText(/Applying approved art shows it to deck viewers/)).toBeVisible();
  await panel.getByRole("button", { name: "Use this artwork revision", exact: true }).click();
  const sharing = panel.getByRole("region", { name: "Public artwork", exact: true });
  const share = sharing.getByRole("button", { name: "Share selected artwork", exact: true });
  const revoke = sharing.getByRole("button", { name: "Stop sharing artwork", exact: true });

  const origin = new URL(page.url()).origin;
  const visitor = await browser.newContext({ baseURL: origin });
  try {
    const reader = await visitor.newPage();
    await reader.goto("/");
    await reader.getByTestId("display-name").fill("Public artwork browser visitor");
    await reader.getByTestId("create-guest").click();
    await expect(reader.getByRole("link", { name: "Decks", exact: true })).toBeVisible();
    await reader.goto("/#/decks/" + deck.id);
    await expect(reader.getByRole("heading", { name: title, exact: true })).toBeVisible();
    await expect(reader.getByText("Shared artwork (1)", { exact: true })).toBeVisible();
    await expect(revoke).toBeVisible();
    const mediaReads: string[] = [];
    reader.on("request", (request) => {
      const url = new URL(request.url());
      if (url.pathname.startsWith(publicPath + "/") && url.pathname.endsWith("/image")) mediaReads.push(url.pathname);
    });
    await reader.reload();
    await reader.getByText("Shared artwork (1)", { exact: true }).click();
    const image = reader.getByRole("figure", { name: "Mountain", exact: true })
      .getByRole("img", { name: "Mountain artwork", exact: true });
    await expect(reader.getByLabel("Selected card").getByRole("img", { name: "Mountain artwork", exact: true })).toBeVisible();
    await expect(image).toBeVisible();
    await expect.poll(() => image.evaluate((element) => (element as HTMLImageElement).naturalWidth)).toBe(1);
    await expect(reader.getByText("Private artwork revision name", { exact: true })).toHaveCount(0);
    const published = await (await visitor.request.get(publicPath)).json();
    const imagePath = published.faces[0].image_url;
    expect(mediaReads).toEqual([imagePath]);
    expect((await visitor.request.get(imagePath)).headers()["cache-control"]).toBe("private, no-store");

    await revoke.click();
    await expect(share).toBeVisible();
    expect((await visitor.request.get(imagePath)).status()).toBe(404);
    await reader.reload();
    await expect(reader.getByRole("heading", { name: title, exact: true })).toBeVisible();
    await expect(reader.getByText("Shared artwork", { exact: false })).toHaveCount(0);

    await share.click();
    await expect(revoke).toBeVisible();
    await page.goBack();
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await listed.uncheck();
    await saveButton.click();
    await page.getByRole("button", { name: "Save as private", exact: true }).click();
    await expect(workspace).toHaveAttribute("aria-busy", "false");
    await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
    await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
    await expect(sharing).toContainText("Make this saved revision public to share the selected artwork.");
    expect((await visitor.request.get(publicPath)).status()).toBe(404);
    await page.goBack();
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await listed.check();
    await saveButton.click();
    await page.getByRole("button", { name: "Save as public", exact: true }).click();
    await expect(workspace).toHaveAttribute("aria-busy", "false");
    await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
    await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
    await expect(share).toBeVisible();
    expect(await (await visitor.request.get(publicPath)).json()).toEqual({ faces: [] });
  } finally {
    await visitor.close();
  }
});

test("@browser-lifecycle reopens a portable file and keeps its printing through a reviewed text edit", async ({ page }) => {
  await abortDeckEditorMedia(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Portable deck editor");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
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
  await expect(workspace.getByText("Replace the entire draft?", { exact: false })).toBeVisible();
  await workspace.getByRole("button", { name: "Confirm full replacement", exact: true }).click();
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  const downloaded = page.waitForEvent("download");
  await workspace.locator(".deck-export > summary").click();
  await workspace.getByRole("button", { name: "Download Null Priority JSON", exact: true }).click();
  const exported = JSON.parse(await readFile((await (await downloaded).path())!, "utf8"));
  expect(exported.deck.metadata).toEqual({ format: "commander" });
  expect(exported.deck.entries.find((entry: { name: string }) => entry.name === "Command Tower")).toMatchObject({
    printing, tags: ["Mana fixing"],
  });
});


test("@browser-lifecycle reviews and saves a complete portrait artwork card", async ({ page }, info) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await abortDeckEditorMedia(page);
  await allowArtwork(page);
  await page.goto("/");
  await page.getByTestId("display-name").fill("Artwork playtester");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  const artwork = page.getByTestId("deck-artwork");
  await expect(artwork).toHaveCount(0);
  await workspace.getByRole("button", { name: "Build from scratch", exact: true }).click();
  await workspace.getByRole("searchbox", { name: "Find a card" }).fill("Krenko, Tin Street Kingpin");
  await workspace.getByRole("button", { name: "Add Krenko, Tin Street Kingpin to Mainboard", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
  await artwork.getByRole("button", { name: "Edit & publish", exact: true }).click();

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
  await artwork.getByLabel("Image format", { exact: true }).selectOption("illustration");
  await artwork.getByLabel("Original image", { exact: true }).setInputFiles(png);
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
      return Math.abs(box.width / box.height - 63 / 88);
    })).toBeLessThan(.001);
    await expect.poll(() => frame.getByTestId("artwork-card-rules").evaluate((text) =>
      text.scrollHeight - text.clientHeight)).toBeLessThanOrEqual(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth
    - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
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
  await page.goBack();
  await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
  await workspace.getByLabel("Deck name", { exact: true }).fill("Different saved deck revision");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(workspace.getByText("Saved draft · revision 2 · 1 face carried forward.", { exact: true })).toBeVisible();
  await expect(artwork).toHaveCount(0);
  await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
  await artwork.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await expect(artwork.getByText("No candidates for this face.", { exact: true })).toBeVisible();
  await artwork.getByRole("button", { name: "Preview selected artwork", exact: true }).click();
  await expect(frame.getByTestId("artwork-card-rules")).toContainText("Whenever Krenko");
});

test("@browser-lifecycle previews Codex advice and saves the generated Markdown primer", async ({ page, context }) => {
  const markdown = "## Game plan\n\nPlay your lands.\n\n## Mulligans\n\n**Keep** two or three lands."
    + "\n\n## Card roles\n\nUse **[[Sol Ring]]** to ramp. [[Bala Ged Sanctuary]] is a land. [[Missing Research Card]] is unknown."
    + "\n\nThe example `[[Mountain]]` remains code. [[[Mountain]]] is malformed.";
  const commander = { name: "Krenko, Tin Street Kingpin", quantity: 1, board: "commander",
    tags: ["#Commander-Tag"], printing: { set_code: "war", collector_number: "137", finish: "foil" } };
  const land = { name: "Mountain", quantity: 98, board: "mainboard",
    tags: ["#Land-Mana"], printing: { set_code: "m21", collector_number: "269", finish: "foil" } };
  const arcane = { name: "Arcane Signet", quantity: 1, board: "mainboard", tags: [] };
  const ring = { name: "Sol Ring", quantity: 1, board: "mainboard", tags: [] };
  const result = {
    brief: "Use a low budget, keep Krenko, and stay tutorless.",
    thesis: "Use early red sources to establish Krenko, then grow a board of Goblins and convert it into combat pressure.",
    findings: [
      { topic: "bottleneck", title: "The first profitable attack", confidence: "strongly_supported",
        analysis: "Krenko needs to survive to attack. Without another spell, this list can spend its setup turn exposed.",
        cards: [commander.name] },
      { topic: "bottleneck", title: "Board development without Krenko", confidence: "conditional",
        analysis: "When the commander is removed, the current list has no independent token source.",
        cards: [commander.name, arcane.name] },
      { topic: "stress_state", title: "After a sweeper", confidence: "conditional",
        analysis: "Mountains can pay commander tax. The same lands do not replace the lost board.", cards: [land.name] },
    ],
    engine: {
      commander: "Krenko converts its first productive attack into tokens and a larger attacker.",
      supply: "Red sources and a creature that can attack supply the first transaction.",
      conversion: "Declare Krenko as an attacker to grow it and create Goblin tokens.",
      replenishment: "The next attack requires another combat and Krenko surviving the turn.",
      support: "A red source pays the colored portion of the commander cost. Mana rocks alone cannot replace the board.",
      finish: "A surviving board can threaten lethal combat over later turns. This list has no independent finish.",
    },
    packages: [{
      title: "Accelerate the commander earlier",
      cuts: [arcane], adds: [ring], job: "Trade redundant red fixing for early acceleration.",
      required_state: "One mana plus a red source for Krenko on a later turn.",
      first_return: "[[Sol Ring]] can tap for two colorless mana on the turn it enters.",
      alternative: "Keep Arcane Signet if fixing the first red source is the problem.",
      tradeoff: "Lose access to red mana from the rock. This only helps if the commander has a safe attack window.",
      confidence: "strongly_supported",
      oracle: { "Sol Ring": { name: "Sol Ring", faces: [
        { name: "Sol Ring", type_line: "Artifact", mana_cost: "{1}", oracle_text: "{T}: Add {C}{C}." },
      ] } },
    }],
    skipped_packages: [{ title: "Off-color alternative", reason: "Island is outside the designated commanders’ color identity." }],
    proposed_entries: [commander, land, ring],
    validation: { oracle_updated_at: "2026-11-26T04:00:00Z", starting_count: 100, issues: [] },
  };
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.route("**/api/v1/me/deck-editor/codex", (route) =>
    route.fulfill({ json: { review: true, primer: true } }));
  await page.route("**/api/v1/me/deck-editor/codex/models", (route) => route.fulfill({ json: {
    models: [{ id: "gpt-6.3-astra", label: "GPT-6.3-Astra", reasoning_efforts: ["medium"] }],
    defaults: { model: "gpt-6.3-astra", reasoning_effort: "medium" },
  } }));
  await page.route("**/api/v1/me/deck-editor/codex/review", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ model: "gpt-6.3-astra", reasoning_effort: "medium" });
    expect(route.request().postDataJSON().brief).toBe("Keep the deck affordable and tutorless.");
    expect(route.request().postDataJSON().entries).toHaveLength(3);
    return route.fulfill({ json: result });
  });
  await page.route("**/api/v1/me/deck-editor/codex/primer", (route) => route.fulfill({ json: { markdown } }));
  await abortDeckPrintings(page);
  let ringLookups = 0;
  page.on("request", (incoming) => {
    const requested = new URL(incoming.url());
    if (requested.pathname === "/api/v1/cards/reference" && requested.searchParams.get("name") === "Sol Ring") ringLookups++;
  });
  await page.route("**/api/v1/cards/*/image?*", (route) => route.fulfill({
    contentType: "image/png",
    body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+bQ1sAAAAASUVORK5CYII=", "base64"),
  }));
  await page.setViewportSize({ width: 1440, height: 970 });
  await page.goto("/#/decks/new");
  await page.getByTestId("display-name").fill("Primer playtester");
  await page.getByTestId("create-guest").click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Deck text or JSON" }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "1 Krenko, Tin Street Kingpin (WAR) 137 *CMDR* *F* #Commander-Tag\n98 Mountain (M21) 269 *F* #Land-Mana\n1 Arcane Signet",
  );
  await workspace.getByRole("button", { name: "Review import" }).click();
  await workspace.getByRole("button", { name: "Replace draft contents" }).click();
  await expect(workspace.getByRole("region", { name: "Codex deck tools", exact: true })).toBeVisible();
  const brief = workspace.getByLabel("Deck brief (optional)");
  await brief.fill("Keep the deck affordable and tutorless.");
  await workspace.getByRole("button", { name: "Review deck with Codex", exact: true }).click();
  const review = workspace.getByRole("region", { name: "Codex deck review" });
  await expect(review.getByText(result.thesis, { exact: true })).toBeVisible();
  await expect(review.getByRole("region", { name: "Main bottlenecks" })).toContainText("The first profitable attack");
  await expect(review.getByRole("region", { name: "Cut" })).toContainText("1 × Arcane Signet");
  await expect(review.getByRole("region", { name: "Add" })).toContainText("1 × Sol Ring");
  await expect(review.getByText(result.packages[0].tradeoff)).toBeVisible();
  const addition = review.getByRole("region", { name: "Add" }).getByRole("button", { name: "Sol Ring", exact: true });
  await addition.hover();
  const hoverCard = page.getByTestId("hover-card-preview");
  await expect(hoverCard.getByText("Artifact", { exact: true })).toBeVisible();
  await expect(hoverCard.locator(".inspector-art img")).toHaveAttribute("src", /\/api\/v1\/cards\/[a-f0-9-]{36}\/image\?size=large&face=0/);
  await expect(hoverCard.locator(".inspector-text")).toContainText("Add");
  await addition.focus();
  await addition.press("Enter");
  const cardDetails = page.getByRole("dialog", { name: "Sol Ring card details" });
  await expect(cardDetails.getByTestId("card-inspector-expanded")).toContainText("Artifact");
  await cardDetails.getByRole("button", { name: "Close" }).click();
  await expect(cardDetails).toHaveCount(0);
  await expect(review.getByRole("region", { name: "Pinned catalog checks" })).toContainText("2026-11-26");
  await expect(workspace.getByRole("region", { name: "Visual deck editor" })).toContainText("Arcane Signet");

  const visualDir = process.env.QUORUNE_REVIEW_VISUAL_DIR;
  if (visualDir) {
    await mkdir(visualDir, { recursive: true });
    await review.evaluate((element) => element.scrollIntoView({ block: "start", behavior: "instant" }));
    await page.screenshot({ path: path.join(visualDir, "review-desktop.png"), animations: "disabled" });
  }
  await review.getByRole("button", { name: "Copy additions" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("1 Sol Ring");
  await review.getByRole("button", { name: "Copy cuts" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("1 Arcane Signet");
  await review.getByRole("button", { name: "Copy proposed decklist" }).click();
  const list = (await page.evaluate(() => navigator.clipboard.readText())).replace(/\r\n/g, "\n");
  expect(list).toMatch(/^Commander:\n1 Krenko, Tin Street Kingpin \(war\) 137 \*F\* \*CMDR\*\n\nMainboard:/);
  expect(list).toContain("98 Mountain (m21) 269 *F* #Land-Mana");
  expect(list).not.toContain("Commander-Tag");
  const imported = await page.evaluate(async (text) => {
    const cookies = document.cookie.split("; ");
    const csrf = cookies.find((value) => value.startsWith("commander_csrf_" + location.port + "="))
      ?? cookies.find((value) => value.startsWith("commander_csrf="));
    const response = await fetch("/api/v1/me/deck-editor/import", {
      method: "POST",
      headers: {
        "Content-Type": "application/json", "X-CSRF-Token": decodeURIComponent(csrf?.split("=", 2)[1] ?? ""),
        "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab") ?? "",
      },
      body: JSON.stringify({ name: "Proposed deck", text }),
    });
    return { status: response.status, body: await response.json() };
  }, list);
  expect(imported.status).toBe(200);
  expect(imported.body.deck.commanders).toEqual([commander.name]);
  expect(imported.body.deck.entries).toEqual([{ ...commander, tags: [] }, land, ring]);

  await review.getByText("Engine and stress analysis", { exact: true }).click();
  await expect(review.getByRole("region", { name: "Stress states" })).toContainText("After a sweeper");
  await page.setViewportSize({ width: 412, height: 860 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth
    - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  if (visualDir) {
    await review.evaluate((element) => element.scrollIntoView({ block: "start", behavior: "instant" }));
    await page.screenshot({ path: path.join(visualDir, "review-mobile.png"), animations: "disabled" });
    await review.getByRole("region", { name: "Proposed changes" }).evaluate((element) => element.scrollIntoView({ block: "start", behavior: "instant" }));
    await page.screenshot({ path: path.join(visualDir, "review-mobile-package.png"), animations: "disabled" });
  }
  await brief.fill("Keep the existing list.");
  await expect(review).toHaveCount(0);
  await expect(workspace.getByText("The deck or brief changed. Run the request again for this draft.")).toBeVisible();
  await workspace.getByRole("button", { name: "Generate primer draft", exact: true }).click();
  await workspace.getByRole("button", { name: "Open generated primer in editor", exact: true }).click();
  await expect(workspace.getByLabel("Primer Markdown")).toHaveValue(markdown);
  const visibility = workspace.getByLabel("Primer visibility");
  await expect(visibility).toHaveValue("public");
  await visibility.selectOption("Followers only");
  const saved = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks/draft")
    && response.request().method() === "POST");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  const id = (await (await saved).json()).deck.id;
  await expect(workspace.getByLabel("Primer Markdown")).toHaveCount(0);
  await expect(workspace.getByRole("region", { name: "Primer text" })).toBeVisible();
  await workspace.getByRole("navigation", { name: "Primer contents" }).getByRole("button", { name: "Mulligans" }).click();
  await expect(workspace.getByRole("heading", { name: "Mulligans" })).toBeFocused();
  await page.goto("/#/decks/" + id);
  const primer = workspace.getByRole("region", { name: "Deck primer", exact: true });
  await expect(primer.getByRole("region", { name: "Primer text" }).getByText("Keep", { exact: true })).toBeVisible();
  await primer.getByRole("button", { name: "Expand primer" }).click();
  const reader = page.getByRole("dialog", { name: "Read primer" });
  await reader.getByRole("navigation", { name: "Primer contents" }).getByRole("button", { name: "Card roles" }).click();
  await expect(reader.getByRole("heading", { name: "Card roles" })).toBeFocused();
  const primerRing = reader.getByRole("button", { name: "Sol Ring", exact: true });
  await primerRing.focus();
  await expect(reader.getByTestId("hover-card-preview")).toContainText("Add");
  await primerRing.click();
  await expect(cardDetails).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(cardDetails).toHaveCount(0);
  await expect(reader).toBeVisible();
  await reader.getByRole("button", { name: "Bala Ged Sanctuary", exact: true }).click();
  const backFace = page.getByRole("dialog", { name: "Bala Ged Sanctuary card details" });
  await expect(backFace.getByTestId("card-inspector-expanded")).toContainText("This land enters tapped.");
  await expect(backFace.locator(".inspector-art img")).toHaveAttribute("src", /face=1/);
  await backFace.getByRole("button", { name: "Bala Ged Recovery", exact: true }).click();
  await expect(backFace.getByTestId("card-inspector-expanded")).toContainText("Return target card from your graveyard");
  await backFace.getByRole("button", { name: "Close", exact: true }).click();
  await reader.getByRole("button", { name: "Missing Research Card", exact: true }).focus();
  await expect(reader.getByText("Card not found in the local catalog.")).toBeVisible();
  await expect(reader.locator("code")).toHaveText("[[Mountain]]");
  await expect(reader.getByRole("button", { name: "Mountain", exact: true })).toHaveCount(0);
  expect(ringLookups).toBe(1);
});

test("@browser-lifecycle reviews a Commander proposal and stages only approved saved suggestions", async ({ page }) => {
  const commander = { name: "Krenko, Tin Street Kingpin", quantity: 1, board: "commander", tags: ["role:engine"] };
  const land = { name: "Mountain", quantity: 98, board: "mainboard", tags: ["role:mana"] };
  const signet = { name: "Arcane Signet", quantity: 1, board: "mainboard", tags: ["role:ramp"] };
  const ring = { name: "Sol Ring", quantity: 1, board: "mainboard", tags: [] };
  const report = {
    thesis: "Turn Krenko's attacks into a Goblin board.", brief: "Straightforward Goblins",
    engine: { commander: "Krenko", supply: "Land", conversion: "Attack", replenishment: "Untap",
      support: "Mana", finish: "Combat" },
    findings: [], packages: [{ title: "Accelerate Krenko", adds: [ring], cuts: [signet], cut_rows: [{ row: 2, quantity: 1 }],
      job: "Ramp", required_state: "A red source", first_return: "Two colorless mana", alternative: "Keep the Signet",
      tradeoff: "Lose fixing", confidence: "conditional", oracle: {} }], skipped_packages: [], proposed_entries: [commander, land, ring],
    validation: { oracle_updated_at: null, starting_count: 100, issues: [] },
    deck_tags: ["archetype:tokens"], row_tags: [{ row: 2, name: signet.name, tags: ["role:ramp"] }],
  };
  await page.route("**/api/v1/me/deck-editor/codex", (route) => route.fulfill({ json: { review: true, primer: true } }));
  await abortDeckEditorMedia(page);
  let review: { id: string; revision: string; created_at: string; report: typeof report } | undefined;
  let decision: "approved" | "rejected" | null = null;
  let releaseReview = false;
  let releasePrimer = false;
  let primerRequest: { deckId: string; key: string; instance: string } | undefined;
  let editorInstance: string | undefined;
  const generatedMarkdown = "## Mulligans\n\nKeep an early play.\n\n## Finish\n\nAttack with the Goblins.";
  const savedPrimerResult = { markdown: generatedMarkdown, visibility: "public" };
  const reviewJob = "4".repeat(32);
  const primerJob = "5".repeat(32);
  let modelReads = 0;
  await page.route("**/api/v1/me/deck-editor/codex/models", (route) => {
    if (++modelReads === 1) return route.fulfill({ status: 503, json: { detail: "Catalog unavailable." } });
    return route.fulfill({ json: {
      models: [
        { id: "gpt-6.2-sol", label: "GPT-6.2 Sol", reasoning_efforts: ["medium", "high"] },
        { id: "gpt-6.3-astra", label: "GPT-6.3-Astra", reasoning_efforts: ["low", "medium", "xhigh"] },
      ],
      defaults: { model: "gpt-6.2-sol", reasoning_effort: "medium" },
    } });
  });
  await page.route("**/api/v1/me/deck-editor/codex/jobs/active**", (route) => {
    const deckId = new URL(route.request().url()).searchParams.get("deck_id");
    const instance = route.request().headers()["x-deck-editor-instance"];
    const jobs = [];
    if (deckId && review?.revision === deckId && !releaseReview && instance === editorInstance) {
      jobs.push({ job_id: reviewJob, purpose: "review" });
    }
    if (primerRequest && primerRequest.deckId === deckId && primerRequest.instance === instance) {
      jobs.push({ job_id: primerJob, purpose: "primer", primer_draft_key: primerRequest.key });
    }
    return route.fulfill({ json: { jobs } });
  });
  await page.route("**/api/v1/me/decks/*/primer", (route) =>
    releasePrimer ? route.fulfill({ json: savedPrimerResult }) : route.continue());
  await page.route("**/api/v1/me/decks/*/reviews?*", (route) => route.fulfill({ json: {
    reviews: review && releaseReview ? [{ ...review, decisions: decision ? { "0": decision } : {} }] : [], next_offset: null,
  } }));
  await page.route("**/api/v1/me/deck-editor/codex/review", (route) => {
    const request = route.request().postDataJSON();
    if (request.entries.length === 1) {
      expect(request.entries[0]).toMatchObject({ name: commander.name, quantity: 1, board: "commander" });
      expect(request).toMatchObject({ review_bracket: 2, playstyle: "Goblin combat and recovery" });
      return route.fulfill({ json: {
        ...report, packages: [{ ...report.packages[0], title: "Build the mainboard", cuts: [], cut_rows: [], adds: [land, signet] }],
        proposed_entries: [commander, land, signet],
        validation: { ...report.validation, original_starting_count: 1, built_from_commander: true, target_bracket: 2 },
      } });
    }
    expect(request.review_revision).toBe(request.previous_id);
    expect(request).toMatchObject({ model: "gpt-6.3-astra", reasoning_effort: "xhigh",
      review_bracket: 2, playstyle: "Goblin combat and recovery" });
    expect(route.request().headers()["prefer"]).toBe("respond-async");
    editorInstance = route.request().headers()["x-deck-editor-instance"];
    expect(editorInstance).toMatch(/^[a-f0-9]{32}$/);
    review = { id: "8".repeat(32), revision: request.review_revision, created_at: "2026-12-05T12:00:00Z", report };
    return route.fulfill({ status: 202, json: { job_id: reviewJob } });
  });
  await page.route("**/api/v1/me/deck-editor/codex/jobs/" + reviewJob, (route) => {
    if (!releaseReview || !review) return route.fulfill({ json: { status: "pending" } });
    const { report: _, ...identity } = review;
    return route.fulfill({ json: { status: "complete", result: { ...report, saved_review: identity } } });
  });
  await page.route("**/api/v1/me/deck-editor/codex/primer", (route) => {
    expect(route.request().headers()["prefer"]).toBe("respond-async");
    const request = route.request().postDataJSON();
    expect(request).toMatchObject({ model: "gpt-6.3-astra", reasoning_effort: "low", keep_primer_as_draft: false });
    expect(request.primer_draft_key).toMatch(/^[a-f0-9]{64}$/);
    const instance = route.request().headers()["x-deck-editor-instance"];
    expect(instance).toBe(editorInstance);
    primerRequest = { deckId: request.previous_id, key: request.primer_draft_key, instance };
    return route.fulfill({ status: 202, json: { job_id: primerJob } });
  });
  await page.route("**/api/v1/me/deck-editor/codex/jobs/" + primerJob, (route) => {
    return route.fulfill({ json: releasePrimer
      ? { status: "complete", result: { markdown: generatedMarkdown, saved_primer: savedPrimerResult } }
      : { status: "pending" } });
  });
  await page.route("**/api/v1/me/decks/*/reviews/*/decision", (route) => {
    expect(route.request().postDataJSON().package).toBe(0);
    decision = route.request().postDataJSON().decision;
    return route.fulfill({ json: { decisions: decision ? { "0": decision } : {} } });
  });
  await page.route(/\/api\/v1\/me\/decks\/[^/]+\/reviews\/[^/]+\/proposal(?:\?.*)?$/, (route) => {
    expect(new URL(route.request().url()).searchParams.get("apply_all")).toBe("true");
    return route.fulfill({ json: { entries: [commander, land, ring], card_details: {} } });
  });
  await page.goto("/#/decks/new");
  await page.getByTestId("display-name").fill("Revision proposal reviewer");
  await page.getByTestId("create-guest").click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("Goblin march");
  await expect(workspace.getByRole("button", { name: "Review deck with Codex", exact: true })).toBeDisabled();
  await expect(workspace.getByText("Select a commander in the deck editor to continue.")).toBeVisible();
  await expect(workspace.getByText(/Couldn’t load Codex models/)).toBeVisible();
  await expect(workspace.getByRole("button", { name: "Generate primer draft" })).toBeDisabled();
  await workspace.getByRole("button", { name: "Refresh models" }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON" }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill("1 " + commander.name + " *CMDR*");
  await workspace.getByRole("button", { name: "Review import" }).click();
  await workspace.getByRole("button", { name: "Replace draft contents" }).click();
  await workspace.getByLabel("Target bracket").selectOption("2");
  await workspace.getByLabel("Playstyle (optional)").fill("Goblin combat and recovery");
  await expect(workspace.getByRole("button", { name: "Generate deck proposal" })).toHaveCount(0);
  await expect(workspace.getByRole("button", { name: "Review deck with Codex", exact: true })).toHaveCount(0);
  await workspace.getByRole("button", { name: "Build deck with Codex", exact: true }).click();
  await expect(workspace.getByRole("heading", { name: "Proposed Commander deck", exact: true })).toBeVisible();
  await expect(workspace.getByRole("region", { name: "Pinned catalog checks" })).toContainText("100 cards");
  await workspace.getByRole("button", { name: "Apply all changes", exact: true }).click();
  await expect(workspace.getByRole("button", { name: /copies Arcane Signet Mainboard/ })).toBeVisible();
  await expect(workspace.getByRole("button", { name: "Review deck with Codex", exact: true })).toBeEnabled();
  await expect(workspace.getByRole("button", { name: "Build deck with Codex", exact: true })).toHaveCount(0);
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
  const reviewModel = workspace.getByRole("combobox", { name: "Review model" });
  const reviewThought = workspace.getByRole("combobox", { name: "Review thought level" });
  const primerThought = workspace.getByRole("combobox", { name: "Primer thought level" });
  await expect(reviewModel).toHaveValue("gpt-6.2-sol");
  await expect(reviewThought).toHaveValue("medium");
  await reviewModel.selectOption("gpt-6.3-astra");
  await reviewThought.selectOption("xhigh");
  await workspace.getByLabel("Target bracket").selectOption("2");
  await workspace.getByLabel("Playstyle (optional)").fill("Goblin combat and recovery");
  const primerModel = workspace.getByRole("combobox", { name: "Primer model" });
  await expect(primerModel).toHaveValue("gpt-6.2-sol");
  await primerModel.selectOption("gpt-6.3-astra");
  await primerThought.selectOption("low");
  if (process.env.QUORUNE_REVIEW_VISUAL_DIR) {
    await mkdir(process.env.QUORUNE_REVIEW_VISUAL_DIR, { recursive: true });
    await workspace.getByRole("region", { name: "Codex deck tools" }).screenshot({
      path: path.join(process.env.QUORUNE_REVIEW_VISUAL_DIR, "Codex review and primer settings.png"),
    });
  }
  const queued = page.waitForResponse((response) => response.url().endsWith("/codex/review") && response.status() === 202);
  await workspace.getByRole("button", { name: "Review deck with Codex" }).click();
  await queued;
  await expect(workspace.getByRole("button", { name: "Generate primer", exact: true })).toBeEnabled();
  await page.reload();
  await expect(workspace.getByRole("button", { name: "Reviewing deck…" })).toBeDisabled();
  await expect(reviewModel).toHaveValue("gpt-6.3-astra");
  await expect(reviewThought).toHaveValue("xhigh");
  await expect(primerModel).toHaveValue("gpt-6.3-astra");
  await expect(primerThought).toHaveValue("low");
  await workspace.getByRole("button", { name: "Generate primer", exact: true }).click();
  await expect(workspace.getByRole("button", { name: "Generating primer…" })).toBeDisabled();
  releaseReview = true;
  const reviews = workspace.getByRole("region", { name: "Deck reviews · Revision 1" });
  await expect(reviews.getByRole("button", { name: "Stage approved changes" })).toBeDisabled();
  await expect(workspace.getByRole("button", { name: "Review deck with Codex" })).toBeEnabled();
  await expect(workspace.getByRole("button", { name: "Generating primer…" })).toBeDisabled();
  const deckUrl = page.url();
  await page.goto("/#/decks/owned");
  await expect(workspace.getByRole("button", { name: "Generating primer…" })).toHaveCount(0);
  releasePrimer = true;
  await page.goto(deckUrl);
  const primer = workspace.getByRole("region", { name: "Deck primer", exact: true });
  await expect(primer.getByText("Keep an early play.")).toBeVisible();
  await primer.getByRole("button", { name: "Expand primer" }).click();
  const reader = page.getByRole("dialog", { name: "Read primer" });
  await expect(reader).toBeVisible();
  await expect(reader.getByText("Keep an early play.")).toHaveCSS("color", "rgb(241, 245, 248)");
  await expect(reader.getByRole("button", { name: "Finish", exact: true })).toHaveCSS("font-size", "15px");
  if (process.env.QUORUNE_REVIEW_VISUAL_DIR) {
    await reader.screenshot({ path: path.join(process.env.QUORUNE_REVIEW_VISUAL_DIR, "Expanded primer desktop.png") });
    await page.setViewportSize({ width: 390, height: 844 });
    await reader.screenshot({ path: path.join(process.env.QUORUNE_REVIEW_VISUAL_DIR, "Expanded primer mobile.png") });
    await page.setViewportSize({ width: 1440, height: 970 });
  }
  await reader.getByRole("button", { name: "Finish", exact: true }).click();
  await expect(reader.getByRole("heading", { name: "Finish", exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(reader).toHaveCount(0);
  await reviews.getByRole("button", { name: "Reject suggestion" }).click();
  await expect(reviews.getByRole("button", { name: "Reject suggestion" })).toHaveAttribute("aria-pressed", "true");
  await reviews.getByRole("button", { name: "Approve suggestion" }).click();
  await expect(reviews.getByRole("button", { name: "Approve suggestion" })).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(reviews.getByRole("button", { name: "Approve suggestion" })).toHaveAttribute("aria-pressed", "true");
  await reviews.getByRole("button", { name: "Apply all changes", exact: true }).click();
  await expect(reviews.getByText("Review changes applied to the draft. Save to keep them.")).toBeVisible();
  const editor = workspace.getByRole("region", { name: "Visual deck editor" });
  await expect(editor.getByRole("button", { name: /copies Sol Ring Mainboard/ })).toBeVisible();
  await expect(editor.getByRole("button", { name: /copies Arcane Signet Mainboard/ })).toHaveCount(0);
  await expect(workspace.getByText(/Unsaved changes/, { exact: false }).first()).toBeVisible();
  const saving = page.waitForResponse(response => response.url().endsWith("/me/decks/draft"));
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  const saved = await (await saving).json();
  expect(saved.deck.draft.revision).toBe(2);
  const library = await page.evaluate(async () => (await fetch("/api/v1/me/decks")).json());
  expect(library.decks.map((row: { id: string }) => row.id)).toEqual([saved.deck.id]);
});

test("@browser-lifecycle discovers exact token variants and saves a chosen printing", async ({ page }) => {
  const birdId = "ee6f463c-5dd3-4a1d-8543-7f7cf7f27f48";
  const printingId = "2a3d4bf9-2107-4686-8df5-cd7c934d0691";
  const alternate = { name: "Bird", type_line: "Token Creature — Bird", mana_cost: "", mana_value: 0, cid: birdId };
  await page.route("**/api/v1/me/deck-editor/tokens", (route) => route.fulfill({ json: {
    unresolved: [], tokens: [{
      oracle_id: birdId, name: "Bird", card: alternate, sources: ["Swan Song"],
      faces: [{ name: "Bird", type_line: alternate.type_line, colors: ["U"], power: "2", toughness: "2", oracle_text: "Flying" }],
    }],
  } }));
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => {
    const query = new URL(route.request().url()).searchParams;
    if (query.get("token_oracle_id") !== birdId) return route.abort();
    if (query.get("sets_only") === "true") return route.fulfill({ json: { sets: [{ code: "teoc", name: "Fixture printing" }] } });
    return route.fulfill({ json: { ...alternate, has_more: false, printings: [
      { set_name: "Fixture printing", finishes: ["nonfoil"],
        printing: { set_code: "teoc", collector_number: "3", scryfall_id: printingId, language: "en" } },
    ] } });
  });
  await abortCardImages(page);
  await allowArtwork(page);
  await page.goto("/#/decks/new");
  await page.getByTestId("display-name").fill("Token printing reviewer");
  await page.getByTestId("create-guest").click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByRole("button", { name: "Deck text or JSON" }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "1 Krenko, Tin Street Kingpin *CMDR*\n99 Mountain",
  );
  await workspace.getByRole("button", { name: "Review import" }).click();
  await workspace.getByRole("button", { name: "Replace draft contents" }).click();
  const bird = workspace.getByRole("button", { name: /Bird.*Blue 2\/2.*Swan Song/ });
  await bird.click();
  const selected = workspace.getByRole("region", { name: "Selected card" });
  await expect(selected.getByText("Flying", { exact: true })).toBeVisible();
  await selected.getByRole("button", { name: "Add token to deck" }).click();
  await selected.getByRole("button", { name: "Browse printings" }).click();
  const gallery = page.getByRole("dialog", { name: "Printings for Bird" });
  await gallery.getByRole("button", { name: /Fixture printing/ }).click();
  const saved = page.waitForRequest((request) => request.url().endsWith("/api/v1/me/decks/draft") && request.method() === "POST");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  expect((await saved).postDataJSON().entries).toContainEqual(expect.objectContaining({
    name: "Bird", board: "tokens", token_oracle_id: birdId,
    printing: expect.objectContaining({ scryfall_id: printingId }),
  }));
  await expect(workspace.getByText("Saved draft · revision 1", { exact: true })).toBeVisible();
  await bird.click();
  await expect(selected.getByRole("button", { name: "Manage token artwork" })).toBeVisible();
});
