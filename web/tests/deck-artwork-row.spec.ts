import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test.use({ actionTimeout: 15_000 });

async function owned(page: Page, url: string) {
  return page.evaluate(async (path) => {
    const response = await fetch(path, {
      headers: { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab") ?? "" },
    });
    return { status: response.status, body: await response.json() };
  }, url);
}

test("uses a live Codex grant to generate artwork for the saved card face", async ({ page, context }) => {
  const canonical = "Yargle and Multani";
  const deckName = "Codex artwork fixture";
  const accessDenied = "Permission required: deck.codex_artwork";
  const apiDenial = "Artwork access denied.";
  const candidate = "01010101010101010101010101010101";
  const requests: string[] = [];
  let generated = false;
  let granted = true;
  let workspaceReads = 0;
  let provider: "codex" | "openai" = "codex";

  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Codex artwork reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON")
    .fill("Commander:\n1 " + canonical + "\nMainboard:\n99 Swamp");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();

  const artwork = workspace.getByRole("button", { name: "Artwork for " + canonical, exact: true });
  await expect(artwork).toBeVisible();
  const listed = (await owned(page, "/api/v1/me/decks")).body.decks.find((row: { name: string }) => row.name === deckName);
  const base = "/api/v1/me/decks/" + listed.id + "/artwork";
  const saved = await owned(page, base);
  expect(saved.status).toBe(200);
  const deckRevision = saved.body.deck_revision;
  const oracle = saved.body.cards.find((row: { name: string }) => row.name === canonical).oracle;
  const exactFace = await owned(page, base + "/faces/" + oracle + "/0");
  expect(exactFace.status).toBe(200);
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 180;
    canvas.height = 252;
    const draw = canvas.getContext("2d")!;
    draw.fillStyle = "#192c37";
    draw.fillRect(0, 0, 180, 252);
    return canvas.toDataURL("image/png").split(",")[1];
  });

  await page.route((url) => url.pathname.startsWith(base), async (route) => {
    const request = route.request();
    const suffix = new URL(request.url()).pathname.slice(base.length);
    if (!suffix) {
      workspaceReads++;
      const original = await route.fetch();
      const body = await original.json();
      return route.fulfill({ response: original, json: {
        ...body,
        generation_provider: provider,
        generation_available: provider === "openai" || granted,
        candidates: generated ? [...body.candidates, {
          id: candidate, oracle, face: 0, origin: "generation", status: "ready",
          attempt: 1, approved: false, kind: "illustration",
        }] : body.candidates,
      } });
    }
    if (suffix === "/candidates/generate" || suffix === "/candidates/" + candidate + "/retry") {
      requests.push(suffix);
      expect(request.method()).toBe("POST");
      expect(request.postDataJSON()).toEqual(suffix === "/candidates/generate" ? {
        deck_revision: deckRevision, oracle, face: 0, kind: "illustration", subject: "A bronze lantern", display_name: null,
        submission_id: expect.stringMatching(/^[a-f0-9]{32}$/),
      } : { deck_revision: deckRevision });
      if (provider === "openai") return route.fulfill({ status: 403, json: { detail: apiDenial } });
      if (!granted) return route.fulfill({ status: 403, json: { detail: accessDenied } });
      generated = true;
      return route.fulfill({ json: { candidate, status: "ready" } });
    }
    if (suffix === "/candidates/" + candidate + "/image") {
      return route.fulfill({ json: { png, card: exactFace.body.card } });
    }
    return route.continue();
  });

  await artwork.click();
  const panel = page.getByTestId("deck-artwork");
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  const code = panel.getByLabel("Codex pairing code");
  const generate = panel.getByRole("button", { name: "Generate with Codex", exact: true });
  const retry = panel.getByRole("button", { name: "Retry with Codex", exact: true });
  await expect(panel.getByRole("button", { name: "Import candidate", exact: true })).toBeVisible();
  await expect(code).toHaveCount(0);
  await panel.getByLabel("Art direction", { exact: true }).fill("A bronze lantern");
  await expect(generate).toBeDisabled();
  await panel.getByLabel("Theme brief", { exact: true }).fill("Moonlit lanterns");
  await panel.getByRole("button", { name: "Save theme", exact: true }).click();
  await expect(generate).toBeEnabled();
  await generate.click();
  const preview = panel.getByTestId("artwork-card-face");
  const image = preview.getByRole("img", { name: "Alternate artwork for " + canonical });
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBe(180);
  const ready = panel.getByText("Generated · Ready for review", { exact: true });
  await expect(ready).toBeVisible();
  granted = false;
  await retry.click();
  await expect(panel.getByRole("alert")).toHaveText(accessDenied);
  await expect(code).toHaveCount(0);
  await expect(ready).toBeVisible();
  await expect(retry).toHaveCount(0);
  granted = true;
  await panel.getByRole("link", { name: deckName, exact: true }).click();
  await artwork.click();
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await retry.click();
  await expect(image).toBeVisible();
  await expect(retry).toBeEnabled();
  expect(requests).toEqual([
    "/candidates/generate", "/candidates/" + candidate + "/retry", "/candidates/" + candidate + "/retry",
  ]);
  expect(context.pages()).toHaveLength(1);

  provider = "openai";
  await panel.getByRole("link", { name: deckName, exact: true }).click();
  await artwork.click();
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await expect(panel.getByRole("button", { name: "Generate with API credits", exact: true })).toBeVisible();
  const apiRetry = panel.getByRole("button", { name: "Retry with API credits", exact: true });
  await expect(apiRetry).toBeVisible();
  const readsBeforeApiRetry = workspaceReads;
  await apiRetry.click();
  await expect(panel.getByRole("alert")).toHaveText(apiDenial);
  await expect(panel.getByLabel("Theme brief", { exact: true })).toHaveCount(0);
  expect(workspaceReads).toBe(readsBeforeApiRetry);
});

test("@browser-lifecycle opens the exact saved row and carries selected artwork unless declined", async ({ page, context }, info) => {
  test.setTimeout(150_000);
  const realPortrait = process.env.QUORUNE_ROW_ARTWORK_PNG;
  const desktop = { width: 1440, height: 900 };
  await page.setViewportSize(desktop);
  const canonical = realPortrait ? "Reaper King" : "Yargle and Multani";
  const entry = realPortrait ? "Reaper King (shm) 260 *F*" : canonical;
  const otherCard = realPortrait ? "Mountain" : "Swamp";
  const alternate = realPortrait ? "Sung Jinwoo, Shadow Monarch" : "Lantern Quarter Captain";
  const deckName = "Saved alternate row";
  const artRevisionName = "Moonlit edition";
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Saved artwork reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON")
    .fill("Commander:\n1 " + entry + "\nMainboard:\n99 " + otherCard);
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();

  const commanderArtwork = workspace.getByRole("button", { name: "Artwork for " + canonical, exact: true });
  const mountainArtwork = workspace.getByRole("button", { name: "Artwork for " + otherCard, exact: true });
  const rows = workspace.getByRole("list", { name: "Deck entries" });
  const commanderRow = rows.getByRole("listitem").filter({ has: page.getByRole("button", { name: "Artwork for " + canonical, exact: true }) });
  const mountainRow = rows.getByRole("listitem").filter({ has: page.getByRole("button", { name: "Artwork for " + otherCard, exact: true }) });
  await expect(commanderArtwork).toHaveCount(0);
  await expect(workspace.getByRole("link", { name: "Artwork", exact: true })).toHaveCount(0);
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await expect(commanderArtwork).toBeVisible();
  const listed = (await owned(page, "/api/v1/me/decks")).body.decks.find((row: { name: string }) => row.name === deckName);
  const savedRoute = "/api/v1/me/decks/" + listed.id;
  const original = await owned(page, savedRoute);
  expect(original.status).toBe(200);
  if (realPortrait) {
    expect(original.body.deck.entries.find((row: { name: string }) => row.name === canonical).printing)
      .toMatchObject({ set_code: "shm", collector_number: "260", finish: "foil" });
  }

  await commanderArtwork.focus();
  await commanderArtwork.press("Enter");
  const panel = page.getByTestId("deck-artwork");
  const rail = panel.getByRole("region", { name: "Deck cards", exact: true });
  await expect(panel.getByRole("heading", { name: "Alternate artwork" })).toBeFocused();
  await expect(rail.getByRole("button", { name: "Select " + canonical, exact: true }))
    .toHaveAttribute("aria-pressed", "true");
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await expect(panel.getByLabel("Card", { exact: true })).toHaveCount(0);
  await panel.getByLabel("Alternate display name (optional)").fill(alternate);
  if (realPortrait) {
    await panel.getByLabel("Image format", { exact: true }).selectOption("full_card");
    await panel.getByLabel("Original PNG").setInputFiles(realPortrait);
  } else {
    const data = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 180;
      canvas.height = 252;
      const g = canvas.getContext("2d")!;
      g.fillStyle = "#192c37";
      g.fillRect(0, 0, 180, 252);
      g.fillStyle = "#ead395";
      g.beginPath(); g.arc(90, 90, 40, 0, 2 * Math.PI); g.fill();
      return canvas.toDataURL("image/png").split(",")[1];
    });
    await panel.getByLabel("Image format", { exact: true }).selectOption("illustration");
    await panel.getByLabel("Original image", { exact: true }).setInputFiles({
      name: "lantern.png", mimeType: "image/png", buffer: Buffer.from(data, "base64"),
    });
  }
  await panel.getByRole("button", { name: "Import candidate", exact: true }).click();
  const portrait = panel.getByTestId("artwork-card-face");
  await expect(portrait).toBeVisible();
  if (realPortrait) {
    await panel.getByLabel("Mana symbols you see in the image").fill("{2/W}{2/U}{2/B}{2/R}{2/G}");
    await panel.getByLabel("Rules symbols you see in the image").fill("{2/W}{W}");
    await panel.getByLabel("Mana and other symbols match the canonical face.").check();
    await panel.getByLabel("Both names and all text are readable, and the full card is visible.").check();
  } else {
    await panel.getByLabel("The alternate title and canonical name are correct.").check();
  }
  await panel.getByRole("button", { name: "Approve for face", exact: true }).click();
  await expect(panel.getByRole("button", { name: "Undo approval", exact: true })).toBeEnabled();
  await panel.getByRole("link", { name: deckName, exact: true }).click();
  await expect(commanderRow.getByText("Approved artwork available")).toBeVisible();
  await expect(mountainRow.getByText("Approved artwork available")).toHaveCount(0);
  await commanderArtwork.click();
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await panel.getByRole("checkbox", { name: realPortrait ? "Include " + alternate + " · complete card" : "Include " + alternate, exact: true }).check();
  await panel.getByLabel("Artwork revision name").fill(artRevisionName);
  await panel.getByRole("button", { name: "Save artwork revision", exact: true }).click();
  await panel.getByRole("button", { name: "Use this artwork revision", exact: true }).click();
  const readSelection = async () => (await owned(page, savedRoute + "/artwork")).body.selected_revision;
  await expect.poll(readSelection).toMatch(/^[0-9a-f]{32}$/);
  const active = await readSelection();
  await panel.getByRole("link", { name: deckName, exact: true }).click();
  await expect(commanderArtwork).toBeFocused();
  await expect(panel).toHaveCount(0);
  await expect(commanderRow.locator(".deck-editor-card-label").getByText(alternate, { exact: true })).toBeVisible();
  const selectedDeckCard = workspace.getByRole("region", { name: "Selected card" });
  await expect(selectedDeckCard.locator('[data-custom-ready="true"]')).toBeVisible();
  await selectedDeckCard.getByRole("button", { name: "Show original printing" }).click();
  await expect(selectedDeckCard.locator('[data-custom-ready="true"]')).toHaveCount(0);
  await selectedDeckCard.getByRole("button", { name: "Browse printings" }).click();
  const printings = page.getByRole("dialog", { name: "Printings for " + canonical });
  await expect(printings.getByRole("region", { name: "Current card artwork" })).toBeVisible();
  const customTile = printings.getByRole("list", { name: "Available printings" }).getByRole("button").first();
  await expect(customTile).toContainText(alternate);
  await customTile.click();
  await expect(selectedDeckCard.locator('[data-custom-ready="true"]')).toBeVisible();
  await selectedDeckCard.getByRole("button", { name: "Browse printings" }).click();
  await printings.getByRole("button", { name: "Manage custom artwork" }).click();
  await expect(rail.getByRole("button", { name: "Select " + canonical, exact: true }))
    .toHaveAttribute("aria-pressed", "true");
  await panel.getByRole("link", { name: deckName, exact: true }).click();

  await mountainArtwork.click();
  await expect(rail.getByRole("button", { name: "Select " + otherCard, exact: true }))
    .toHaveAttribute("aria-pressed", "true");
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await expect(panel.getByRole("region", { name: "Selected artwork" })).toHaveCount(0);
  await expect(portrait).toHaveCount(0);
  await panel.getByRole("link", { name: deckName, exact: true }).click();
  await commanderArtwork.click();
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  const selected = panel.getByRole("region", { name: "Selected artwork", exact: true });
  await expect(selected.getByRole("heading", { name: alternate, exact: true })).toBeVisible();
  await expect(selected.getByTestId("artwork-card-face")).toBeVisible();
  await expect(workspace).toHaveCount(0);
  expect((await owned(page, savedRoute)).body.deck).toEqual(original.body.deck);
  if (realPortrait) {
    await selected.screenshot({ path: info.outputPath("selected-alt-desktop.png") });
    await panel.getByRole("link", { name: deckName, exact: true }).click();
    await commanderRow.screenshot({ path: info.outputPath("saved-row-desktop.png") });
    await page.setViewportSize({ width: 390, height: 780 });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const phoneRow = await commanderRow.evaluate((row) => {
      const text = row.querySelector(".deck-editor-card-label")!.getBoundingClientRect();
      const primary = row.querySelector(".deck-editor-row")!.getBoundingClientRect();
      const action = row.querySelector(".workspace-row-artwork")!.getBoundingClientRect();
      return {
        readable: text.width > row.getBoundingClientRect().width / 2,
        actionBelow: action.top >= primary.bottom,
      };
    });
    expect(phoneRow).toEqual({ readable: true, actionBelow: true });
    await commanderRow.screenshot({ path: info.outputPath("saved-row-phone.png") });
    await commanderArtwork.click();
    await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
    await selected.screenshot({ path: info.outputPath("selected-alt-phone.png") });
    await page.setViewportSize(desktop);
  }

  // Replacing this draft in one tab archives the exact ID open in the other tab.
  const stale = await context.newPage();
  try {
    const tab = await page.evaluate(() => sessionStorage.getItem("commander-browser-tab"));
    await stale.addInitScript((value) => {
      if (value) sessionStorage.setItem("commander-browser-tab", value);
    }, tab);
    await stale.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
    await stale.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    await stale.goto("/#/decks/owned/" + listed.id);
    const staleArtwork = stale.getByRole("button", { name: "Artwork for " + canonical, exact: true });
    await expect(staleArtwork).toBeVisible();

    await panel.getByRole("link", { name: deckName, exact: true }).click();
    const activeImage = new RegExp("/artwork/revisions/" + active + "/faces/[^/]+/0/image$");
    let awaitingPreview = false;
    let releasePreview = () => {};
    const previewGate = new Promise<void>((resolve) => { releasePreview = resolve; });
    await page.route(activeImage, async (route) => {
      awaitingPreview = true;
      await previewGate;
      await route.continue().catch(() => {});
    });
    try {
      await commanderArtwork.click();
      await expect.poll(() => awaitingPreview).toBe(true);
      await page.goBack();
      await page.getByRole("button", { name: "Add one " + otherCard, exact: true }).click();
      await expect(panel).toHaveCount(0);
    } finally {
      releasePreview();
      await page.unroute(activeImage);
    }
    await expect(panel).toHaveCount(0);
    await expect(commanderArtwork).toHaveCount(0);
    await expect(workspace.getByRole("link", { name: "Artwork" })).toBeVisible();
    const carry = workspace.getByRole("checkbox", { name: /Carry selected artwork when saving this draft/ });
    await expect(carry).toBeVisible();
    await expect(carry).toBeChecked();
    if (realPortrait) await workspace.locator(".deck-artwork-carry").screenshot({ path: info.outputPath("carry-option.png") });
    await carry.focus();
    await expect(carry).toBeFocused();
    await carry.press("Space");
    await expect(carry).not.toBeChecked();
    await carry.press("Space");
    await expect(carry).toBeChecked();
    const copied = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks/draft")
      && response.request().method() === "POST");
    const saveDraft = workspace.getByRole("button", { name: "Save draft", exact: true });
    await saveDraft.focus();
    await expect(saveDraft).toBeFocused();
    await saveDraft.press("Enter");
    const result = await copied;
    expect(result.ok()).toBe(true);
    const receipt = await result.json();
    expect(receipt.artwork_carry).toMatchObject({ carried: 1, off_deck: 0, unverified: 0 });
    expect(receipt.artwork_carry.revision).not.toBe(active);
    await expect(workspace.getByText("1 face carried forward.")).toBeVisible();
    if (realPortrait) await workspace.getByText("1 face carried forward.").screenshot({ path: info.outputPath("carry-outcome.png") });
    await expect(commanderRow.locator(".deck-editor-card-label").getByText(alternate, { exact: true })).toBeVisible();
    expect((await owned(page, savedRoute + "/artwork")).status).toBe(404);

    const target = "/api/v1/me/decks/" + receipt.deck.id;
    const copiedDeck = await owned(page, target);
    const canonicalRow = (entry: { name: string }) => entry.name === canonical;
    expect(copiedDeck.body.deck.entries.find(canonicalRow)).toEqual(original.body.deck.entries.find(canonicalRow));
    const copiedArt = await owned(page, target + "/artwork");
    expect(copiedArt.body.selected_revision).toBe(receipt.artwork_carry.revision);
    const { oracle, face } = copiedArt.body.revisions[0].faces[0];
    const media = await owned(page, target + "/artwork/revisions/" + copiedArt.body.selected_revision
      + "/faces/" + oracle + "/" + face + "/image");
    expect(media.body.card).toMatchObject({ name: canonical, display_name: alternate, index: 0 });
    expect(media.body.png.length).toBeGreaterThan(50);

    await workspace.getByRole("link", { name: "Back to Your decks", exact: true }).click();
    await page.getByRole("complementary", { name: "Your decks" }).getByRole("link", { name: new RegExp(deckName) }).click();
    await commanderArtwork.click();
    await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
    await expect(selected.getByRole("heading", { name: alternate, exact: true })).toBeVisible();
    if (realPortrait) await selected.screenshot({ path: info.outputPath("carried-artwork-reopened.png") });

    const oldImageReads: string[] = [];
    stale.on("request", (request) => {
      if (/\/artwork\/revisions\/.*\/image$/.test(request.url())) oldImageReads.push(request.url());
    });
    await staleArtwork.click();
    const stalePanel = stale.getByTestId("deck-artwork");
    await expect(stalePanel.getByRole("alert")).toContainText("Saved deck not found");
    await expect(stalePanel.getByTestId("artwork-card-face")).toHaveCount(0);
    await expect(staleArtwork).toHaveCount(0);
    expect(oldImageReads).toEqual([]);

    await panel.getByRole("link", { name: deckName, exact: true }).click();
    await workspace.getByLabel("Tags", { exact: true }).fill("Carry test tag");
    await expect(carry).toBeVisible();
    await expect(carry).toBeChecked();
    await carry.uncheck();
    await expect(carry).not.toBeChecked();
    const plainSave = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks/draft")
      && response.request().method() === "POST");
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    const newest = await plainSave;
    expect(newest.ok()).toBe(true);
    expect(await newest.json()).not.toHaveProperty("artwork_carry");
    await expect(workspace.getByText("Saved draft · revision 3")).toBeVisible();
    await expect(commanderArtwork).toBeVisible();
    await expect(commanderRow.locator(".deck-editor-card-label").getByText(alternate, { exact: true })).toHaveCount(0);
    await expect(workspace.getByLabel("Tags", { exact: true })).toHaveValue("Carry test tag");
    await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
    const restore = panel.getByRole("button", { name: "Restore previous artwork" });
    await expect(restore).toBeEnabled();
    await restore.click();
    await expect(panel.getByRole("status").filter({ hasText: "Restored 1 face" })).toBeVisible();
    await expect(restore).toHaveCount(0);
    await panel.getByRole("link", { name: deckName, exact: true }).click();
    await expect(commanderRow.locator(".deck-editor-card-label").getByText(alternate, { exact: true })).toBeVisible();
  } finally {
    await stale.close();
  }
});

test("@browser-lifecycle cancels remaining deck artwork and resumes with the approved sample", async ({ page }) => {
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Themed artwork owner");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  const deckName = "The observatory draft";
  const name = "Krenko, Tin Street Kingpin";
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n98 Mountain\n1 Valakut Awakening // Valakut Stoneforge",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await expect(workspace.getByRole("link", { name: "Artwork" })).toBeVisible();

  const saved = (await owned(page, "/api/v1/me/decks")).body.decks.find((row: { name: string }) => row.name === deckName);
  const path = "/api/v1/me/decks/" + saved.id + "/artwork";
  const artworkWorkspace = (await owned(page, path)).body;
  const oracle = artworkWorkspace.cards.find((row: { name: string }) => row.name === name).oracle;
  const sampleFace = (await owned(page, path + "/faces/" + oracle + "/0")).body.card;
  const sample = "1".repeat(32);
  const batchId = "2".repeat(32);
  const appliedRevision = "3".repeat(32);
  const theme = "Brass observatories";

  const initial = {
    id: batchId, theme, provider: "openai", total: 3,
    active: false, stopping: false, started: false, cancelled: false, interrupted: false,
    revision: null as string | null, retryable: true, failed_faces: [],
    counts: { ready: 1, skipped: 0, waiting: 2, running: 0, failed: 0 },
    commander: { name, oracle, face: 0, status: "ready", candidate: sample, approved: false, retryable: false },
  };
  let batch: typeof initial | null = null;
  let requestLimit = 2;
  let requestsUsed = 0;
  const commands: string[] = [];
  const batchWorkspace = () => ({ batch, can_plan: true, estimate: {
    sample_requests: batch ? 0 : 1,
    bulk_requests: batch ? batch.counts.waiting : 2,
    reused_faces: 0, exhausted_faces: 0, request_limit: requestLimit,
    requests_used: requestsUsed, requests_remaining: requestLimit - requestsUsed,
  } });

  await page.route("**" + path, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(), generation_available: true, generation_provider: "openai",
    } });
  });
  await page.route("**" + path + "/batch", (route) => route.fulfill({ json: batchWorkspace() }));
  await page.route("**" + path + "/candidates/" + sample + "/image", (route) => route.fulfill({ json: {
    png: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgCP0PAAGtAVWRWINUAAAAAElFTkSuQmCC",
    card: sampleFace,
  } }));
  await page.route("**" + path + "/candidates/" + sample + "/review", (route) => {
    expect(route.request().postDataJSON()).toEqual({ deck_revision: artworkWorkspace.deck_revision, approved: true });
    expect(batch?.commander.candidate).toBe(sample);
    batch = { ...initial, commander: { ...initial.commander, approved: true } };
    commands.push("approve");
    return route.fulfill({ json: { ok: true } });
  });
  await page.route("**" + path + "/batch/*", (route) => {
    const action = new URL(route.request().url()).pathname.split("/").at(-1);
    const payload = route.request().postDataJSON();
    expect(payload.deck_revision).toBe(artworkWorkspace.deck_revision);
    if (action === "sample") {
      batch = initial;
      requestsUsed = 1;
    } else {
      if (!batch) throw new Error("The commander sample is required");
      expect(payload.batch).toBe(batch.id);
      if (action === "run") {
        expect(batch.commander.approved).toBe(true);
        expect(batch.commander.candidate).toBe(sample);
        requestsUsed += batch.cancelled ? 1 : 2;
        batch = batch.cancelled
          ? { ...batch, active: false, cancelled: false, retryable: false,
              counts: { ...batch.counts, ready: 3, waiting: 0, running: 0 } }
          : { ...batch, active: true, started: true, counts: { ...batch.counts, ready: 2, waiting: 0, running: 1 } };
      } else if (action === "cancel") {
        expect(batch.active).toBe(true);
        batch = { ...batch, cancelled: true };
      } else if (action === "apply") {
        batch = { ...batch, revision: appliedRevision };
      } else {
        throw new Error("Unexpected batch action " + action);
      }
    }
    commands.push(action!);
    return route.fulfill({ json: batchWorkspace() });
  });

  const artwork = page.getByTestId("deck-artwork");
  await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
  await artwork.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await artwork.getByLabel("Theme brief", { exact: true }).fill(theme);
  await artwork.getByRole("button", { name: "Save theme", exact: true }).click();
  const themed = artwork.getByRole("region", { name: "Themed deck artwork", exact: true });
  const estimate = themed.getByRole("group", { name: "Provider request estimate", exact: true });
  await expect(estimate).toContainText("1 for the commander sample · 2 for remaining faces");
  await themed.getByRole("button", { name: "Generate commander sample with API credits", exact: true }).click();
  await themed.getByRole("button", { name: "Preview commander sample", exact: true }).click();
  await themed.getByRole("button", { name: "Approve commander sample", exact: true }).click();
  const generateBulk = themed.getByRole("button", { name: "Generate remaining artwork with API credits", exact: true });
  await expect(estimate).toContainText("1 of 2 request slots used or reserved · 1 left");
  await expect(estimate).toContainText("The remaining requests exceed this batch’s allowance.");
  await expect(generateBulk).toBeDisabled();
  expect(commands).toEqual(["sample", "approve"]);
  requestLimit = 4;
  await page.goBack();
  await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
  await artwork.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await generateBulk.click();
  await themed.getByRole("button", { name: "Cancel remaining artwork", exact: true }).click();
  await expect(themed.getByRole("status")).toHaveText("2 of 3 faces ready or kept · Cancelling");
  await expect(themed.getByRole("button", { name: "Cancel remaining artwork", exact: true })).toBeDisabled();
  if (!batch) throw new Error("Expected an active batch");
  const settling: typeof initial = batch;
  batch = { ...settling, active: false, counts: { ...settling.counts, waiting: 1, running: 0 } };
  await expect(themed.getByRole("status")).toHaveText("2 of 3 faces ready or kept · Cancelled");

  await page.reload();
  await artwork.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await expect(themed.getByRole("status")).toHaveText("2 of 3 faces ready or kept · Cancelled");
  await themed.getByRole("button", { name: "Resume deck generation with API credits", exact: true }).click();
  await expect(themed.getByRole("status")).toHaveText("3 of 3 faces ready or kept");
  await expect(estimate).toContainText("4 of 4 request slots used or reserved · 0 left");
  await themed.getByRole("button", { name: "Apply themed artwork", exact: true }).click();
  await expect(themed.getByRole("status")).toHaveText("3 of 3 faces ready or kept · Applied");
  expect(commands).toEqual(["sample", "approve", "run", "cancel", "run", "apply"]);
});

test("@browser-lifecycle uses the theme example and revises the commander sample from its preview", async ({ page }) => {
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Named sample playtester");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  const name = "Zimone and Dina";
  const deckName = "Woodland sample revision";
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByLabel("List in Public decks", { exact: true }).uncheck();
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(`Commander:\n1 ${name}\nMainboard:\n99 Forest`);
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  const panel = page.getByTestId("deck-artwork");
  await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  const themeSection = panel.getByRole("region", { name: "Deck artwork theme", exact: true });
  const themeInput = themeSection.getByRole("textbox", { name: "Theme brief", exact: true });
  await themeSection.getByText("Theme template and example", { exact: true }).click();
  await expect(themeSection.getByRole("textbox", { name: "ChatGPT prompt", exact: true })).toHaveValue(/200 words or fewer/);
  await themeSection.getByText("Zimone and Dina example", { exact: true }).click();
  await themeSection.getByRole("button", { name: "Use Zimone and Dina example", exact: true }).click();
  const suggested = "Princess Bubblegum and Marceline";
  const reference = "Adventure Time";
  await expect(themeInput).toHaveValue(new RegExp(`Cast ${suggested} as ${name}`));
  await expect(themeSection.getByLabel("Reference / franchise", { exact: false })).toHaveValue(reference);
  const initialTheme = await themeInput.inputValue();
  expect(initialTheme.length).toBeGreaterThan(400);

  const saved = (await owned(page, "/api/v1/me/decks")).body.decks.find((row: { name: string }) => row.name === deckName);
  const path = "/api/v1/me/decks/" + saved.id + "/artwork";
  const art = (await owned(page, path)).body;
  expect(art.theme).toBe("");
  expect(art.reference).toBe("");
  const oracle = art.cards.find((row: { name: string }) => row.name === name).oracle;
  const canonical = (await owned(page, path + "/faces/" + oracle + "/0")).body.card;
  const originalSample = "1".repeat(32), retitledSample = "2".repeat(32), regeneratedSample = "3".repeat(32);
  const digest = "4".repeat(64), regeneratedDigest = "5".repeat(64);
  const editedSample = "6".repeat(32), editedDigest = "7".repeat(64);
  const feedback = "Give the flask a warmer glow.";
  let editPending = false, editedApproved = false;
  const revisedTheme = "Keep both subjects close in a teal moonlit woodland. Use silver bevels and candy-glass corners.\n"
    + "Frame template: enamel #18111F #D8D9EB #E868AB #F0E2F6\nRules treatment: glass";
  const override = "Bubblegum and Marceline, Forest Inventors";
  const render = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgCP0PAAGtAVWRWINUAAAAAElFTkSuQmCC";
  const revisedRender = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 20;
    canvas.height = 28;
    const draw = canvas.getContext("2d")!;
    draw.fillStyle = "#cf497c";
    draw.fillRect(0, 0, 20, 28);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  let batch = {
    id: "a".repeat(32), theme: initialTheme, reference, provider: "openai", total: 2,
    active: false, stopping: false, started: false, cancelled: false, interrupted: false,
    revision: null, retryable: true, failed_faces: [], counts: { ready: 1, skipped: 0, waiting: 1, running: 0, failed: 0 },
    commander: { oracle, name, face: 0, candidate: originalSample, approved: false, status: "ready", retryable: true,
      title_configured: false, suggested_display_name: suggested },
  };
  let calls = 0;
  const batchWorkspace = () => ({ batch: { ...batch, reviewable_faces: [
    { oracle, name, face: 0, candidate: batch.commander.candidate },
  ] }, can_plan: true, estimate: {
    sample_requests: 0, bulk_requests: 1, reused_faces: 0, exhausted_faces: 0,
    request_limit: 5, requests_used: 1, requests_remaining: 4,
  } });
  await page.route("**" + path, async (route) => {
    const response = await route.fetch();
    const original = await response.json();
    await route.fulfill({ response, json: { ...original, theme: batch.theme, reference,
      generation_available: true, editing_available: true, generation_provider: "openai",
      candidates: editPending ? [...original.candidates, { id: editedSample, oracle, face: 0, origin: "feedback",
        status: "ready", attempt: 1, approved: editedApproved, kind: "illustration", display_name: override }]
        : original.candidates,
    } });
  });
  await page.route("**" + path + "/batch", (route) => route.fulfill({ json: batchWorkspace() }));
  await page.route("**" + path + "/candidates/*/image", (route) => {
    const id = new URL(route.request().url()).pathname.split("/").at(-2);
    const alternate = id === originalSample ? undefined : override;
    const pixels = id === editedSample ? revisedRender : render;
    const sha = id === editedSample ? editedDigest : id === regeneratedSample ? regeneratedDigest : digest;
    return route.fulfill({ json: { png: pixels, card: { ...canonical, display_name: alternate }, image_sha256: sha } });
  });
  await page.route("**" + path + "/batch/sample/title", (route) => {
    expect(route.request().method()).toBe("PUT");
    expect(route.request().postDataJSON()).toMatchObject({ batch: batch.id, sample: originalSample, display_name: override });
    batch = { ...batch, commander: { ...batch.commander, candidate: retitledSample, title_configured: true } };
    return route.fulfill({ json: batchWorkspace() });
  });
  await page.route("**" + path + "/batch/sample", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ previous_sample: retitledSample, theme: revisedTheme,
      reference, display_name: override });
    calls++;
    batch = { ...batch, theme: revisedTheme, commander: { ...batch.commander, candidate: regeneratedSample } };
    return route.fulfill({ status: 202, json: batchWorkspace() });
  });
  await page.route("**" + path + "/candidates/" + regeneratedSample + "/review", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ approved: true, display_name: override,
      image_sha256: regeneratedDigest, legibility_confirmed: true });
    batch = { ...batch, commander: { ...batch.commander, approved: true } };
    return route.fulfill({ json: { ok: true } });
  });

  await page.route("**" + path + "/candidates/feedback", (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({ deck_revision: art.deck_revision, oracle, face: 0,
      candidate: regeneratedSample, revision: null, image_sha256: regeneratedDigest, feedback });
    editPending = true;
    return route.fulfill({ status: 202, json: { candidate: editedSample, status: "pending" } });
  });
  await page.route("**" + path + "/candidates/" + editedSample + "/status", (route) => {
    expect(editPending).toBe(true);
    return route.fulfill({ json: { status: "ready" } });
  });
  await page.route("**" + path + "/candidates/" + editedSample + "/review", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ approved: true, display_name: override,
      image_sha256: editedDigest, legibility_confirmed: true });
    editedApproved = true;
    return route.fulfill({ json: { ok: true } });
  });
  await page.route("**" + path + "/batch/edited-face", (route) => {
    expect(route.request().method()).toBe("PUT");
    expect(route.request().postDataJSON()).toEqual({ deck_revision: art.deck_revision, batch: batch.id, oracle, face: 0,
      source: regeneratedSample, candidate: editedSample });
    expect(editedApproved).toBe(true);
    batch = { ...batch, commander: { ...batch.commander, candidate: editedSample, approved: true } };
    return route.fulfill({ json: batchWorkspace() });
  });

  const saveTheme = themeSection.getByRole("button", { name: "Save theme", exact: true });
  await themeInput.fill("word ".repeat(201));
  await expect(saveTheme).toBeDisabled();
  await themeInput.fill(initialTheme);
  await saveTheme.click();
  const themed = panel.getByRole("region", { name: "Themed deck artwork", exact: true });
  await themed.getByRole("button", { name: "Preview commander sample", exact: true }).click();
  const face = themed.getByTestId("artwork-card-face");
  const editor = themed.getByRole("group", { name: "Edit commander sample", exact: true });
  await expect(face.locator(".artwork-card-nameplate strong")).toHaveText(suggested);
  await expect(face.getByTestId("artwork-card-original")).toHaveText(name);
  const oldOracleText = await face.getByTestId("artwork-card-rules").textContent();
  const draftTitle = editor.getByLabel("Alternate commander title", { exact: true });
  await draftTitle.fill(override);
  await expect(face.locator(".artwork-card-nameplate strong")).toHaveText(override);
  await editor.getByRole("button", { name: "Update preview title", exact: true }).click();
  await expect(editor).toHaveCount(0);
  expect(calls).toBe(0);
  await themed.getByRole("button", { name: "Edit commander sample", exact: true }).click();
  await editor.getByRole("textbox", { name: "Revised theme brief", exact: true }).fill(revisedTheme);
  await editor.getByRole("button", { name: "Save theme and regenerate sample with API credits", exact: true }).click();
  await expect(editor).toHaveCount(0);
  await expect(face.locator(".artwork-card-nameplate strong")).toHaveText(override);
  await expect(face.getByTestId("artwork-card-original")).toHaveText(name);
  await expect(face.getByTestId("artwork-card-rules")).toHaveText(oldOracleText!);
  await expect(face).toHaveAttribute("data-frame-template", "enamel");
  await expect(face).toHaveCSS("--frame-metal", "#D8D9EB");
  await expect(face).toHaveCSS("--frame-inlay", "#E868AB");
  await expect(face).toHaveAttribute("data-rules-treatment", "glass");
  const illustration = face.getByRole("img", { name: "Alternate artwork for " + name, exact: true });
  const imageSource = await illustration.getAttribute("src");
  const rules = face.getByTestId("artwork-card-rules");
  await expect(face.locator("img")).toHaveCount(1);
  const imageCoversRules = async () => {
    const artBounds = await illustration.boundingBox();
    const rulesBounds = await rules.boundingBox();
    return Boolean(artBounds && rulesBounds && artBounds.y < rulesBounds.y
      && artBounds.y + artBounds.height >= rulesBounds.y + rulesBounds.height - 1);
  };
  await expect.poll(imageCoversRules).toBe(true);
  await themed.getByText("Print, lettering and restoration tools", { exact: true }).click();
  const treatment = themed.getByRole("combobox", { name: "Preview rules treatment", exact: true });
  await treatment.selectOption("over-art");
  await expect(face).toHaveAttribute("data-rules-treatment", "over-art");
  await expect(illustration).toHaveAttribute("src", imageSource!);
  await expect(face.locator("img")).toHaveCount(1);
  await expect.poll(imageCoversRules).toBe(true);
  const cost = face.locator(".artwork-card-nameplate .mana-cost");
  await expect(cost.locator(".ms")).toHaveCount(3);
  await expect(cost.getByRole("img", { name: "black mana", exact: true })).toHaveClass(/\bms-b\b/);
  await expect(cost.getByRole("img", { name: "green mana", exact: true })).toHaveClass(/\bms-g\b/);
  await expect(cost.getByRole("img", { name: "blue mana", exact: true })).toHaveClass(/\bms-u\b/);
  expect(await cost.locator(".ms").evaluateAll((icons) => icons.map((icon) => icon.getAttribute("aria-label"))))
    .toEqual(["black mana", "green mana", "blue mana"]);
  await expect(face.getByTestId("artwork-card-rules").getByRole("img", { name: "tap", exact: true })).toHaveClass(/\bms-tap\b/);
  await treatment.selectOption("paper");
  await expect(face).toHaveAttribute("data-rules-treatment", "paper");
  await expect(illustration).toHaveAttribute("src", imageSource!);
  await expect.poll(imageCoversRules).toBe(false);
  await treatment.selectOption("glass");
  await test.info().attach("named-commander-preview", { body: await face.screenshot(), contentType: "image/png" });
  const approve = themed.getByRole("button", { name: "Approve commander sample", exact: true });
  await expect(approve).toBeDisabled();
  await themed.getByLabel("The alternate title and canonical name are correct.", { exact: true }).check();
  await approve.click();
  await expect(approve).toHaveCount(0);
  expect(calls).toBe(1);

  const review = themed.getByRole("combobox", { name: "Review generated artwork", exact: true });
  await expect(review).toHaveValue(regeneratedSample);
  await themed.getByLabel("Feedback for this image", { exact: true }).fill(feedback);
  await themed.getByRole("button", { name: "Edit this illustration with API credits", exact: true }).click();
  await expect(illustration).toHaveAttribute("src", "data:image/png;base64," + revisedRender);
  await expect(face.getByTestId("artwork-card-rules")).toHaveText(oldOracleText!);
  await themed.getByText("Earlier illustration", { exact: true }).click();
  await expect(themed.getByRole("img", { name: "Earlier illustration for " + name, exact: true })).toHaveAttribute("src", imageSource!);
  const approveEdit = themed.getByRole("button", { name: "Approve edited illustration", exact: true });
  await expect(approveEdit).toBeDisabled();
  await themed.getByLabel("The alternate title and canonical name are correct.", { exact: true }).check();
  await approveEdit.click();
  const useEdit = themed.getByRole("button", { name: "Use edit in themed artwork", exact: true });
  await useEdit.click();
  await expect(review).toHaveValue(editedSample);
  await expect(useEdit).toHaveCount(0);
  expect(calls).toBe(1);
});

test("@browser-lifecycle the approved frame, crop and title carry into a real match card viewer", async ({ page, browser, baseURL }) => {
  test.setTimeout(150_000);
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Framed match owner");
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
  const commander = "Adeline, Resplendent Cathar";
  const deckName = "Frame viewer deck";
  const revisionName = "Copper evening";
  const artwork = await page.evaluate(async ({ commander, deckName, revisionName }) => {
    const module = "/src/api.ts";
    const { api, request } = await import(module);
    await api.saveDeckDraft({
      name: deckName, public: true,
      entries: [{ name: commander, quantity: 1, board: "commander" },
        { name: "Plains", quantity: 99, board: "mainboard" }],
    });
    const { decks } = await api.savedDecks();
    const deck = decks.find((row: { name: string }) => row.name === deckName);
    const path = "/api/v1/me/decks/" + encodeURIComponent(deck.id) + "/artwork";
    const ready = await request(path);
    const oracle = ready.cards.find((card: { name: string }) => card.name === commander).oracle;
    const canvas = document.createElement("canvas");
    canvas.width = 360;
    canvas.height = 504;
    const brush = canvas.getContext("2d")!;
    const gradient = brush.createLinearGradient(0, 0, 360, 504);
    gradient.addColorStop(0, "#168679");
    gradient.addColorStop(1, "#792844");
    brush.fillStyle = gradient;
    brush.fillRect(0, 0, 360, 504);
    const png = canvas.toDataURL("image/png").split(",")[1];
    const write = (suffix: string, method: string, data: object) =>
      request(path + suffix, { method, body: JSON.stringify({ deck_revision: ready.deck_revision, ...data }) });
    const theme = "Frame template: enamel #18111F #D8D9EB #E868AB #F0E2F6";
    await write("/theme", "PUT", { theme: theme + "\nRules treatment: over-art" });
    const { candidate } = await write("/candidates/import", "POST", { oracle, face: 0, png });
    await write("/candidates/" + candidate + "/review", "PUT", { approved: true });
    const land = ready.cards.find((card: { name: string }) => card.name === "Plains");
    const plains = await write("/candidates/import", "POST", { oracle: land.oracle, face: 0, png });
    await write("/candidates/" + plains.candidate + "/review", "PUT", { approved: true });
    const { revision } = await write("/revisions", "POST", { name: revisionName, candidates: [candidate, plains.candidate] });
    await write("/theme", "PUT", { theme: theme + "\nRules treatment: glass" });
    await write("/selection", "PUT", { revision });
    const stored = await request(path + "/revisions/" + revision + "/faces/" + oracle + "/0/image");
    return { deckId: deck.id, revision, png: stored.png, oracle, path, digest: ready.deck_revision };
  }, { commander, deckName, revisionName });

  await page.goto("/#/decks/owned/" + artwork.deckId);
  await page.reload();
  await page.getByRole("button", { name: "Artwork for " + commander, exact: true }).click();
  const panel = page.getByTestId("deck-artwork");
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  const revision = panel.getByRole("region", { name: "Selected artwork", exact: true });
  await revision.getByText("Print, lettering and restoration tools", { exact: true }).click();
  await revision.getByRole("button", { name: "Edit crop and title" }).click();
  const controls = revision.getByRole("form", { name: "Crop and title" });
  const alternateTitle = "Lantern Brigade Captain";
  await controls.getByLabel("Alternate title").fill(alternateTitle);
  await controls.getByRole("slider", { name: "Horizontal position" }).fill("75");
  await controls.getByRole("slider", { name: "Zoom" }).fill("150");
  await expect(revision.getByTestId("artwork-card-face")).toContainText(alternateTitle);
  await expect(revision.locator(".artwork-card-scene-image")).toHaveCSS("scale", "1.5");
  await controls.getByRole("button", { name: "Save adjustment" }).click();
  await revision.getByLabel("The crop and card names are correct.").check();
  await revision.getByRole("button", { name: "Approve edited illustration" }).click();
  await revision.getByRole("button", { name: "Use edit in selected artwork" }).click();
  await expect.poll(async () =>
    (await owned(page, artwork.path)).body.selected_revision
  ).not.toBe(artwork.revision);
  const updatedId = (await owned(page, artwork.path)).body.selected_revision;
  const oldImage = (await owned(page, artwork.path + "/revisions/" + artwork.revision
    + "/faces/" + artwork.oracle + "/0/image")).body;
  const newImage = (await owned(page, artwork.path + "/revisions/" + updatedId
    + "/faces/" + artwork.oracle + "/0/image")).body;
  expect(oldImage.crop).toBeUndefined();
  expect(oldImage.card.display_name).toBeUndefined();
  expect(newImage.crop).toEqual({ x: 75, y: 50, zoom: 150 });
  expect(newImage.png).toBe(artwork.png);
  expect(newImage.card.display_name).toBe(alternateTitle);
  await page.evaluate(async ({ path, updatedId, digest }) => {
    const module = "/src/api.ts";
    const { request } = await import(module);
    await request(path + "/publication", {
      method: "PUT", body: JSON.stringify({ deck_revision: digest, revision: updatedId }),
    });
  }, { path: artwork.path, updatedId, digest: artwork.digest });
  const audience = await browser.newContext({ baseURL });
  try {
    const visitor = await audience.newPage();
    await visitor.goto("/");
    await visitor.getByTestId("display-name").fill("Artwork gallery viewer");
    await visitor.getByTestId("create-guest").click();
    await visitor.getByRole("link", { name: "Decks", exact: true }).click();
    const discover = visitor.getByRole("search", { name: "Discover decks" });
    await discover.getByRole("searchbox").fill(deckName);
    await visitor.locator(`a[href="#/decks/${artwork.deckId}"]`).click();
    await visitor.getByText("Shared artwork (2)", { exact: true }).click();
    const selectedPreview = visitor.getByRole("region", { name: "Selected card" }).getByTestId("artwork-card-face");
    await expect(selectedPreview).toContainText(alternateTitle);
    const shared = visitor.locator(".deck-discovery-artwork").getByTestId("artwork-card-face").filter({ hasText: alternateTitle });
    await expect(shared).toContainText(alternateTitle);
    await expect(shared.getByTestId("artwork-card-original")).toHaveText(commander);
    await expect(shared.locator(".artwork-card-scene-image")).toHaveCSS("scale", "1.5");
  } finally {
    await audience.close();
  }
  await page.route(/\/api\/v1\/(?:games\/[^/]+\/artwork|me\/decks\/[^/]+\/artwork\/revisions\/[^/]+\/faces\/[^/]+\/\d+)\/image\?/, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    if (data.webp && data.card?.name === "Plains") data.card.artwork_kind = "full_card";
    await route.fulfill({ response, json: data });
  });
  await page.getByRole("link", { name: "Practice", exact: true }).click();
  const practice = page.getByRole("region", { name: "Solo practice" });
  await practice.getByLabel("Saved deck").selectOption({ label: deckName });
  await practice.getByRole("button", { name: "Save setup and start" }).click();
  await expect(page.getByTestId("action-keep")).toBeVisible({ timeout: 60_000 });
  const opening = await projectedPacket(page);
  const handRef = opening.state.players.A.hand[0].id;
  const handImage = page.locator('.hand-cards [data-card-ref="' + handRef + '"] img');
  await expect(handImage).toHaveAttribute("src", /^data:image\/webp;base64,/);
  await expect(handImage).toHaveAttribute("data-image-size", "normal");
  await openGameMenu(page);
  await page.getByText("Match artwork", { exact: true }).click();
  await page.getByLabel("Match artwork revision", { exact: true }).selectOption(updatedId);
  await page.getByRole("button", { name: "Apply artwork to this match", exact: true }).click();
  await expect(page.getByRole("button", { name: "Apply artwork to this match", exact: true })).toBeDisabled();
  await page.getByTestId("open-game-menu").click();
  const packet = await projectedPacket(page);
  const commandCard = packet.state.players.A.cmd[0];
  expect(commandCard.n).toBe(commander);
  expect(commandCard.cid).toBe(artwork.oracle.slice(0, 8));
  const commandTile = page.locator(`.game-shell [data-card-ref="${commandCard.id}"]`).first();
  await expect(commandTile.locator("img")).toHaveAttribute("src", /^data:image\/webp;base64,/);
  await commandTile.hover();
  const hover = page.getByTestId("hover-card-preview");
  await expect(hover).toContainText(commander);
  await expect(hover.getByLabel("Oracle text")).toContainText("Whenever you attack");
  await expect(hover.locator(".artwork-card-scene-image")).toHaveAttribute("src", /^data:image\/webp;base64,/);
  await expect(page.getByTestId("artwork-hover-preview")).toHaveCount(0);
  const viewer = page.getByTestId("card-inspector").getByTestId("artwork-card-face");
  await expect(viewer).toHaveAttribute("data-rules-treatment", "over-art");
  await expect(viewer).toContainText(alternateTitle);
  await expect(viewer.getByTestId("artwork-card-original")).toHaveText(commander);
  await expect(viewer.locator(".artwork-card-scene-image")).toHaveCSS("scale", "1.5");
  await expect(viewer.locator(".artwork-card-scene-image")).toHaveCSS("object-position", "75% 50%");
  await expect(viewer.locator(".artwork-card-scene-image")).toHaveAttribute("src", /^data:image\/webp;base64,/);
  const bounds = await viewer.locator(".artwork-card-scene-image").boundingBox();
  const rules = await viewer.getByTestId("artwork-card-rules").boundingBox();
  expect(bounds).not.toBeNull();
  expect(rules).not.toBeNull();
  expect(bounds!.y).toBeLessThan(rules!.y);
  expect(bounds!.y + bounds!.height).toBeGreaterThanOrEqual(rules!.y + rules!.height - 1);
  await page.getByTestId("card-inspector").getByRole("button", { name: "Enlarge" }).click();
  const expanded = page.getByRole("dialog", { name: `Card viewer: ${commander}` });
  await expect(expanded.getByLabel("Oracle text")).toContainText("Whenever you attack");
  await expect(expanded.locator(".artwork-card-scene-image")).toHaveAttribute("src", /^data:image\/webp;base64,/);
});


test("revises the same complete-card draft with Codex before allowing approval", async ({ page }) => {
  const canonical = "Yargle and Multani", title = "The Copper Lantern";
  await page.route("**/api/v1/cards/*/image?*", route => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Card edit reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill("Complete-card feedback fixture");
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill("Commander:\n1 " + canonical + "\nMainboard:\n99 Swamp");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  const art = workspace.getByRole("button", { name: "Artwork for " + canonical, exact: true });
  await expect(art).toBeVisible();

  const decks = (await owned(page, "/api/v1/me/decks")).body.decks;
  const id = decks.find((row: { name: string }) => row.name === "Complete-card feedback fixture").id;
  const path = "/api/v1/me/decks/" + id + "/artwork";
  const initial = (await owned(page, path)).body;
  const oracle = initial.cards.find((row: { name: string }) => row.name === canonical).oracle;
  const face = (await owned(page, path + "/faces/" + oracle + "/0")).body.card;
  const first = "1".repeat(32), second = "2".repeat(32);
  const draftHash = "a".repeat(64), finalHash = "b".repeat(64);
  const image = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 560;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#704c31";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#100d08";
    ctx.fillRect(30, 64, 6, 6);
    return canvas.toDataURL().split(",")[1];
  });

  let sourceId = "", sourceHash = "", submitted = 0, warningApproved = false;
  await page.route(url => url.pathname.startsWith(path), async route => {
    const suffix = new URL(route.request().url()).pathname.slice(path.length);
    if (!suffix) {
      const response = await route.fetch();
      const body = await response.json();
      const rows = [first, second].slice(0, submitted).map((candidate, index) => ({
        id: candidate, oracle, face: 0, origin: "feedback", approved: !index && warningApproved,
        kind: "full_card", display_name: title, status: "ready", text_check_warning: !index,
      }));
      return route.fulfill({ response, json: {
        ...body, candidates: [...rows, ...body.candidates], generation_provider: "codex", generation_available: true,
        full_card_editing_available: true,
      } });
    }
    if (suffix === "/candidates/feedback") {
      const request = route.request().postDataJSON();
      expect(request).toMatchObject({
        deck_revision: initial.deck_revision, oracle, face: 0, kind: "full_card", display_name: title,
        layout: "overframe_title_band", overframe_row_percent: submitted ? 15 : 12,
        candidate: submitted ? first : sourceId, image_sha256: submitted ? draftHash : sourceHash,
        feedback: submitted ? "Correct the spelling only." : "Apply the selected Overframe title-band layout and preserve the source artwork.",
      });
      const candidate = submitted++ ? second : first;
      return route.fulfill({ status: 202, json: { candidate, status: "pending" } });
    }
    if (suffix === "/candidates/" + first + "/status") {
      return route.fulfill({ json: { status: "ready", text_check_warning: true } });
    }
    if (suffix === "/candidates/" + first + "/review") {
      expect(route.request().postDataJSON()).toMatchObject({
        deck_revision: initial.deck_revision, approved: true, image_sha256: draftHash, display_name: title,
        accept_text_check_warning: true, glyphs_confirmed: true, legibility_confirmed: true,
      });
      warningApproved = true;
      return route.fulfill({ json: { ok: true } });
    }
    if (suffix === "/candidates/" + second + "/status") return route.fulfill({ json: { status: "ready" } });
    if (suffix === "/candidates/" + first + "/image" || suffix === "/candidates/" + second + "/image") {
      return route.fulfill({ json: {
        png: image, image_sha256: suffix.includes(first) ? draftHash : finalHash,
        card: { ...face, artwork_kind: "full_card", display_name: title },
      } });
    }
    return route.continue();
  });

  await art.click();
  const panel = page.getByTestId("deck-artwork");
  await panel.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await panel.getByLabel("Image format", { exact: true }).selectOption("illustration");
  await expect(panel.getByRole("link", { name: "Browse the YGOPRODeck card database" })).toHaveAttribute("href", "https://ygoprodeck.com/card-database/?num=24&offset=0");
  const jpeg = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 560;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#704c31";
    ctx.fillRect(0, 0, 400, 560);
    return canvas.toDataURL("image/jpeg").split(",")[1];
  });
  await panel.getByLabel("Original image", { exact: true }).setInputFiles({
    name: "original-lantern.jpg", mimeType: "image/jpeg", buffer: Buffer.from(jpeg, "base64"),
  });
  await panel.getByRole("button", { name: "Import candidate", exact: true }).click();
  const edit = panel.getByLabel("Feedback for this image", { exact: true });
  await expect(edit).toBeVisible();
  sourceId = (await owned(page, path)).body.candidates.find((row: { origin: string }) => row.origin === "import").id;
  sourceHash = (await owned(page, path + "/candidates/" + sourceId + "/image")).body.image_sha256;
  await panel.getByLabel("Alternate title on complete card").fill(title);
  await panel.getByLabel("Complete-card layout").selectOption("overframe_title_band");
  const position = panel.getByLabel("Subtitle and mana row (% from top)", { exact: true });
  await expect(position).toHaveValue("12");
  await panel.getByRole("button", { name: "Compose complete card with Codex", exact: true }).click();
  await expect(panel.getByRole("status").filter({ hasText: "Text check warning." })).toBeVisible();
  await expect(panel.getByRole("img", { name: "Complete card for " + title + " (" + canonical + ")" })).toBeVisible();
  await panel.getByLabel("Mana symbols you see in the image").fill(face.mana_cost);
  await panel.getByLabel("Mana and other symbols match the canonical face.").check();
  await panel.getByLabel("Both names and all text are readable, and the full card is visible.").check();
  const override = panel.getByLabel("I checked the printed text and all layout sections against the card reference.", { exact: true });
  const warnedRow = panel.locator(".deck-artwork-row").filter({ hasText: "Complete card · text check warning" });
  const approve = warnedRow.getByRole("button", { name: "Approve for face", exact: true });
  await expect(override).not.toBeChecked();
  await expect(approve).toBeDisabled();
  await override.check();
  await expect(approve).toBeEnabled();
  await approve.click();
  await expect(panel.getByText(/Complete card · text warning overridden/)).toBeVisible();

  await panel.getByText("Print, lettering and restoration tools", { exact: true }).click();
  await panel.getByText("Restore artwork behind the subtitle", { exact: true }).click();
  const matching = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 560;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#144159";
    ctx.fillRect(0, 0, 400, 560);
    return canvas.toDataURL().split(",")[1];
  });
  await panel.getByLabel("Matching source image").setInputFiles({
    name: "matching.png", mimeType: "image/png", buffer: Buffer.from(matching, "base64"),
  });
  await panel.getByRole("button", { name: "Preview restored subtitle", exact: true }).click();
  const restored = panel.getByRole("img", { name: "Card with restored source artwork behind the subtitle" });
  await expect(restored).toBeVisible();
  const transparentSubtitle = panel.getByRole("link", { name: "Download transparent subtitle PNG", exact: true });
  const alpha = (await transparentSubtitle.getAttribute("href"))!;
  const restoredSamples = await restored.evaluate(async (element, overlay) => {
    async function pixels(src: string) {
      const image = new Image();
      image.src = src;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      const ctx = canvas.getContext("2d")!;
      ctx.drawImage(image, 0, 0);
      return ctx;
    }
    const flat = await pixels((element as HTMLImageElement).src);
    const transparent = await pixels(overlay);
    const data = transparent.getImageData(0, 0, 400, 560).data;
    let ink = 0, top = 560, bottom = 0;
    for (let i = 3; i < data.length; i += 4) {
      if (!data[i]) continue;
      const y = Math.floor((i - 3) / 4 / 400);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
      ink++;
    }
    return { restored: [...flat.getImageData(90, 62, 1, 1).data],
      unedited: [...flat.getImageData(200, 100, 1, 1).data],
      clear: [...transparent.getImageData(200, 100, 1, 1).data], ink, top, bottom };
  }, alpha);
  expect(restoredSamples.restored).toEqual([20, 65, 89, 255]);
  expect(restoredSamples.unedited).toEqual([112, 76, 49, 255]);
  expect(restoredSamples.clear).toEqual([0, 0, 0, 0]);
  expect(restoredSamples.ink).toBeGreaterThan(40);
  expect(restoredSamples.top).toBeGreaterThanOrEqual(63);
  expect(restoredSamples.bottom).toBeLessThanOrEqual(79);

  await panel.getByText("Transparent PNG lettering", { exact: true }).click();
  await panel.getByLabel("Text-free backing image", { exact: true }).setInputFiles({
    name: "backing.png", mimeType: "image/png", buffer: Buffer.from(matching, "base64"),
  });
  const foreground = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 560;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#b83b35";
    ctx.fillRect(0, 0, 400, 100);
    return canvas.toDataURL().split(",")[1];
  });
  await panel.getByLabel("Foreground artwork PNG (optional)", { exact: true }).setInputFiles({
    name: "foreground.png", mimeType: "image/png", buffer: Buffer.from(foreground, "base64"),
  });
  await panel.getByLabel("Layered card title", { exact: true }).fill(title);
  await panel.getByRole("button", { name: "Compose transparent card layers", exact: true }).click();
  const composite = panel.getByRole("img", { name: "Card assembled from separate artwork and lettering layers" });
  await expect(composite).toBeVisible();
  for (const label of ["Artwork backing", "Foreground artwork", "Title", "Subtitle", "Mana cost", "Type", "Printed stats"]) {
    await expect(panel.getByRole("link", { name: label + " PNG", exact: true })).toHaveAttribute("href", /^data:image\/png;base64,/);
  }
  const titleLayer = (await panel.getByRole("link", { name: "Title PNG", exact: true }).getAttribute("href"))!;
  const layering = await composite.evaluate(async (element, titlePng) => {
    async function header(src: string) {
      const image = new Image();
      image.src = src;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = 400; canvas.height = 100;
      const ctx = canvas.getContext("2d")!;
      ctx.drawImage(image, 0, 0);
      return ctx.getImageData(0, 0, 400, 100).data;
    }
    const [image, title] = await Promise.all([header((element as HTMLImageElement).src), header(titlePng)]);
    let ink = 0;
    for (let i = 0; i < title.length; i += 4) {
      if (title[i + 3] === 255 && image[i] === title[i] && image[i + 1] === title[i + 1] && image[i + 2] === title[i + 2]) ink++;
    }
    const inside = (8 * 400 + 8) * 4;
    return { foreground: [...image.slice(inside, inside + 4)], transparent: title[3], ink };
  }, titleLayer);
  expect(layering.foreground).toEqual([184, 59, 53, 255]);
  expect(layering.transparent).toBe(0);
  expect(layering.ink).toBeGreaterThan(100);

  const originalTitle = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 560;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#ffa957";
    ctx.fillRect(0, 0, 400, 560);
    for (let x = 40; x < 200; x += 16) {
      ctx.fillStyle = "#21190b";
      ctx.fillRect(x, 36, 8, 21);
      ctx.fillStyle = "#f8d832";
      ctx.fillRect(x + 2, 38, 4, 17);
    }
    return canvas.toDataURL().split(",")[1];
  });
  await panel.getByLabel("Original printing for the gold title (optional)", { exact: true }).setInputFiles({
    name: "authorized-printing.png", mimeType: "image/png", buffer: Buffer.from(originalTitle, "base64"),
  });
  await panel.getByRole("button", { name: "Compose transparent card layers", exact: true }).click();
  await expect(composite).toBeVisible();
  const sample = await panel.getByRole("link", { name: "Title PNG", exact: true }).evaluate(async element => {
    const image = new Image();
    image.src = (element as HTMLAnchorElement).href;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const ctx = canvas.getContext("2d")!;
    ctx.drawImage(image, 0, 0);
    const pixel = (x: number, y: number) =>
      ctx.getImageData(Math.floor(x * canvas.width / 400), Math.floor(y * canvas.height / 560), 1, 1).data;
    return { gold: [...pixel(43, 44)], outline: pixel(41, 44)[3],
      removedBacking: pixel(39, 44)[3], outsideCrop: pixel(50, 65)[3] };
  });
  // Resampling the title into print trim can move the sample slightly within a gold highlight.
  expect(sample.gold[3]).toBe(255);
  expect(Math.max(...[248, 216, 50].map((channel, i) => Math.abs(channel - sample.gold[i])))).toBeLessThanOrEqual(8);
  expect(sample.outline).toBeGreaterThan(100);
  expect(sample.removedBacking).toBe(0);
  expect(sample.outsideCrop).toBe(0);

  await position.fill("15");
  await edit.fill("Correct the spelling only.");
  await panel.getByRole("button", { name: "Edit this complete card with Codex", exact: true }).click();
  await expect(panel.getByText(/Complete card · text verified/)).toBeVisible();
  await expect(override).toHaveCount(0);
  await expect(panel.getByLabel("Mana symbols you see in the image")).toBeVisible();
  await expect(panel.getByText("Earlier image", { exact: true })).toBeVisible();
  expect(submitted).toBe(2);
  const print = panel.getByRole("button", { name: "Download 609.6 ppi print PNG", exact: true });
  const [download] = await Promise.all([page.waitForEvent("download"), print.click()]);
  expect(download.suggestedFilename()).toBe("The-Copper-Lantern-609.6ppi.png");
  const png = await readFile((await download.path())!);
  expect(png.readUInt32BE(16)).toBe(1512);
  expect(png.readUInt32BE(20)).toBe(2112);
  let density: number[] | undefined;
  for (let offset = 8; offset < png.length; offset += png.readUInt32BE(offset) + 12) {
    if (png.toString("ascii", offset + 4, offset + 8) === "pHYs") {
      expect(density).toBeUndefined();
      density = [png.readUInt32BE(offset + 8), png.readUInt32BE(offset + 12), png[offset + 16]];
    }
  }
  expect(density).toEqual([24000, 24000, 1]);

});


test("shows full-card artwork in the public deck browser and falls back after an image error", async ({ page }) => {
  const deckId = "d".repeat(32);
  const forest = "a".repeat(8);
  const island = "b".repeat(8);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByTestId("display-name").fill("Full card viewer");
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("link", { name: "Decks", exact: true })).toBeVisible();

  const png = Buffer.from(await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 63;
    canvas.height = 88;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#174130";
    context.fillRect(0, 0, 63, 88);
    context.fillStyle = "#f5c368";
    context.fillRect(0, 0, 63, 3);
    return canvas.toDataURL("image/png").split(",")[1];
  }), "base64");
  const printDefaults = await page.evaluate(async (input) => {
    const module = "/src/printPortrait.ts";
    const { fitPortraitToTrim } = await import(module);
    const canvas = document.createElement("canvas");
    canvas.width = 50;
    canvas.height = 70;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#923b30";
    ctx.fillRect(0, 0, 50, 70);
    const fitted = await fitPortraitToTrim(canvas.toDataURL());
    const png = new DataView(await (await fetch(fitted)).arrayBuffer());
    const size = [png.getUint32(16), png.getUint32(20)];
    let density;
    for (let offset = 8; offset < png.byteLength; offset += png.getUint32(offset) + 12) {
      if (png.getUint32(offset + 4) === 0x70485973) {
        density = [png.getUint32(offset + 8), png.getUint32(offset + 12), png.getUint8(offset + 16)];
      }
    }
    return { preservesTrimmedBytes: await fitPortraitToTrim(input) === input, size, density };
  }, "data:image/png;base64," + png.toString("base64"));
  expect(printDefaults).toEqual({ preservesTrimmedBytes: true, size: [63, 88], density: [1000, 1000, 1] });
  const details = (name: string, cid: string) => ({name, cid, type_line: "Basic Land", mana_cost: ""});
  const face = (name: string) => ({
    name, mana_cost: "", type_line: "Basic Land", oracle_text: "", artwork_kind: "full_card",
    colors: [], power: null, toughness: null, loyalty: null, defense: null, index: 0, count: 1,
  });
  await page.route((url) => url.pathname === "/api/v1/public/decks/" + deckId, (route) => route.fulfill({json: {
    deck: { id: deckId, name: "Full card showcase", commanders: [], saved_at: "", entries: [
      { name: "Forest", board: "mainboard", quantity: 1 },
      { name: "Island", board: "mainboard", quantity: 1 },
    ] },
    card_details: {Forest: details("Forest", forest), Island: details("Island", island)},
    following: false, is_owner: false, can_follow: false, follower_count: 0,
  }}));
  const manifest = Promise.withResolvers<void>();
  const image = Promise.withResolvers<void>();
  const imageRequested = Promise.withResolvers<void>();
  await page.route("**/api/v1/public/decks/" + deckId + "/artwork", async (route) => {
    await manifest.promise;
    return route.fulfill({json: {faces: [
      {name: "Forest", oracle: "a".repeat(36), face: 0, image_url: "/fixture-art/forest.png", card: face("Forest")},
      {name: "Island", oracle: "b".repeat(36), face: 0, image_url: "/fixture-art/island.png", card: face("Island")},
    ]}});
  });
  await page.route("**/fixture-art/forest.png", async (route) => {
    imageRequested.resolve();
    await image.promise;
    return route.fulfill({contentType: "image/png", body: png});
  });
  await page.route("**/fixture-art/island.png", (route) => route.fulfill({status: 404}));
  await page.route("**/api/v1/cards/*/image?*", (route) => route.fulfill({contentType: "image/png", body: png}));
  await page.goto("/#/decks/" + deckId);

  const editor = page.getByRole("region", {name: "Visual deck editor"});
  const selected = editor.getByRole("region", {name: "Selected card"});
  const portrait = selected.getByRole("img", {name: "Complete card for Forest"});
  try {
    await expect(selected.getByRole("status")).toHaveText("Loading artwork…");
    await expect(selected.getByRole("img", {name: "Forest", exact: true})).toHaveCount(0);
    manifest.resolve();
    await imageRequested.promise;
    await expect(selected.getByRole("img", {name: "Forest", exact: true})).toHaveCount(0);
  } finally {
    manifest.resolve();
    image.resolve();
  }
  await expect(portrait).toBeVisible();
  await expect(portrait).toHaveCSS("object-fit", "contain");
  await expect(page.locator(".deck-discovery-artwork img")).toHaveCount(0);
  await editor.getByRole("button", {name: "Card grid"}).click();
  const preview = editor.locator('[data-deck-entry="0"] [data-custom-ready="true"]');
  await expect(preview).toBeVisible();
  await preview.hover();
  await expect(page.getByTestId("artwork-hover-preview")).toBeVisible();
  const bounds = (await preview.boundingBox())!;
  expect(bounds.width / bounds.height).toBeCloseTo(63 / 88, 2);
  await editor.locator('[data-deck-entry="1"]').click();
  await expect(selected.getByRole("img", {name: "Island", exact: true})).toBeVisible();
  await expect(selected.locator(".artwork-card-portrait")).toHaveCount(0);
});

test("uses the published Oracle identity for two same-named Bird artwork rows", async ({ page }) => {
  const deck = "d".repeat(32);
  const blue = "00000000-0000-4000-8000-000000000001";
  const red = "00000000-0000-4000-8000-000000000002";
  await page.goto("/");
  await page.getByTestId("display-name").fill("Exact token artwork reader");
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("link", { name: "Decks", exact: true })).toBeVisible();
  const png = Buffer.from(await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 63;
    canvas.height = 88;
    return canvas.toDataURL().split(",")[1];
  }), "base64");
  const token = (oracle_id: string, color: string, oracle_text: string, display_name: string) => ({
    name: "Bird", oracle_id, color, oracle_text, display_name,
    board: "tokens", quantity: 1, token_oracle_id: oracle_id,
  });
  const variants = [token(blue, "U", "Flying", "Sky Patrol"), token(red, "R", "Haste", "Flame Patrol")];
  await page.route((url) => url.pathname === "/api/v1/public/decks/" + deck, (route) => route.fulfill({json: {
    deck: { id: deck, name: "Exact Bird gallery", commanders: [], saved_at: "", entries: variants.map(row => ({
      board: row.board, name: row.name, quantity: row.quantity, token_oracle_id: row.token_oracle_id,
    })) },
    following: false, is_owner: false, can_follow: false, follower_count: 0,
  }}));
  await page.route("**/api/v1/public/decks/" + deck + "/artwork", (route) => route.fulfill({json: {
    faces: variants.map(row => ({name: "Bird", oracle: row.oracle_id, face: 0, image_url: "/fixture-token/" + row.color + ".png",
      card: {name: "Bird", artwork_kind: "full_card", display_name: row.display_name, mana_cost: "",
        type_line: "Token Creature — Bird", oracle_text: row.oracle_text, colors: [row.color],
        power: "2", toughness: "2", loyalty: null, defense: null, index: 0, count: 1}})),
  }}));
  await page.route("**/api/v1/me/deck-editor/tokens", (route) =>
    route.fulfill({json: {tokens: [], unresolved: []}}));
  const changedPixel = Buffer.from(await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 63;
    canvas.height = 88;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#bf3a37";
    context.fillRect(0, 0, 63, 88);
    return canvas.toDataURL().split(",")[1];
  }), "base64");
  const bytesByColor = { U: png, R: changedPixel };
  await page.route("**/fixture-token/*.png", (route) => route.fulfill({
    contentType: "image/png", body: route.request().url().endsWith("/R.png") ? bytesByColor.R : bytesByColor.U,
  }));
  await page.goto("/#/decks/" + deck);
  const editor = page.getByRole("region", {name: "Visual deck editor"});
  await expect(editor.getByRole("button", {name: "Tokens 2", exact: true})).toHaveAttribute("aria-pressed", "true");
  await expect(editor.getByRole("list", {name: "Tokens", exact: true}).locator("[data-deck-entry]")).toHaveCount(2);
  const preview = editor.getByRole("region", {name: "Selected card"});
  for (const [index, variant] of variants.entries()) {
    await editor.locator('[data-deck-entry="' + index + '"]').click();
    const portrait = preview.getByRole("img", {name: "Complete card for " + variant.display_name + " (Bird)"});
    await expect(portrait).toBeVisible();
    await expect(portrait).toHaveAttribute("src", "data:image/png;base64," + bytesByColor[variant.color as keyof typeof bytesByColor].toString("base64"));
  }
});
