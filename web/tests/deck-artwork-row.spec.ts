import { expect, test, type Page } from "@playwright/test";

test.use({ actionTimeout: 15_000 });

async function owned(page: Page, url: string) {
  return page.evaluate(async (path) => {
    const response = await fetch(path, {
      headers: { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab") ?? "" },
    });
    return { status: response.status, body: await response.json() };
  }, url);
}

test("pairs Codex and returns generated artwork to the saved card face", async ({ page, context }) => {
  const canonical = "Yargle and Multani";
  const deckName = "Codex artwork fixture";
  const pairingCode = "fixture-valid";
  const wrongCode = "fixture-invalid";
  const denial = "The Codex pairing code is invalid or expired.";
  const pairingRequired = "Connect this browser to Codex artwork first.";
  const apiDenial = "Artwork access denied.";
  const cookie = "quorune_fixture_codex=connected";
  const candidate = "01010101010101010101010101010101";
  const requests: string[] = [];
  let generated = false;
  let pairingInvalidated = false;
  let workspaceReads = 0;
  let provider: "codex" | "openai" = "codex";

  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Codex artwork reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON")
    .fill("Commander:\n1 " + canonical + "\nMainboard:\n99 Swamp");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();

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
    const headers = await request.allHeaders();
    const paired = !pairingInvalidated && (headers.cookie?.split("; ").includes(cookie) ?? false);
    if (!suffix) {
      workspaceReads++;
      const original = await route.fetch();
      const body = await original.json();
      return route.fulfill({ response: original, json: {
        ...body,
        generation_provider: provider,
        generation_available: provider === "openai" || paired,
        codex_pairing_required: provider === "codex" && !paired,
        candidates: generated ? [...body.candidates, {
          id: candidate, oracle, face: 0, origin: "generation", status: "ready",
          attempt: 1, approved: false, kind: "illustration",
        }] : body.candidates,
      } });
    }
    if (suffix === "/codex/authorize") {
      requests.push(suffix);
      expect(request.method()).toBe("POST");
      expect(headers["x-csrf-token"]).toBeTruthy();
      const body = request.postDataJSON();
      const valid = requests.length !== 1;
      expect(body).toEqual({ code: valid ? pairingCode : wrongCode, deck_revision: deckRevision });
      if (!valid) return route.fulfill({ status: 403, json: { detail: denial } });
      pairingInvalidated = false;
      return route.fulfill({
        headers: { "Set-Cookie": cookie + "; HttpOnly; SameSite=Strict; Path=/" },
        json: { connected: true },
      });
    }
    if (suffix === "/candidates/generate" || suffix === "/candidates/" + candidate + "/retry") {
      requests.push(suffix);
      expect(request.method()).toBe("POST");
      expect(request.postDataJSON()).toEqual(suffix === "/candidates/generate" ? {
        deck_revision: deckRevision, oracle, face: 0, subject: "A bronze lantern", display_name: null,
      } : { deck_revision: deckRevision });
      if (provider === "openai") return route.fulfill({ status: 403, json: { detail: apiDenial } });
      if (!paired) return route.fulfill({ status: 403, json: { detail: pairingRequired } });
      generated = true;
      return route.fulfill({ json: { candidate, status: "ready" } });
    }
    if (suffix === "/candidates/" + candidate + "/image") {
      expect(paired).toBe(true);
      return route.fulfill({ json: { png, card: exactFace.body.card } });
    }
    return route.continue();
  });

  await artwork.click();
  const panel = workspace.getByTestId("deck-artwork");
  const code = panel.getByLabel("Codex pairing code");
  const generate = panel.getByRole("button", { name: "Generate with Codex", exact: true });
  const retry = panel.getByRole("button", { name: "Retry with Codex", exact: true });
  const pair = panel.getByRole("button", { name: "Pair Codex", exact: true });
  await expect(generate).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "Import candidate", exact: true })).toBeVisible();
  await expect(pair).toBeDisabled();
  await expect(code).toHaveAttribute("type", "password");
  await code.fill(wrongCode);
  await code.press("Enter");
  await expect(panel.getByRole("alert")).toHaveText(denial);
  await expect(code).toHaveValue("");

  await panel.getByLabel("Illustration description").fill("A bronze lantern");
  await code.fill(pairingCode);
  await pair.click();
  await expect(code).toHaveCount(0);
  await expect(generate).toBeDisabled();
  await panel.getByLabel("Deck theme").fill("Moonlit lanterns");
  await panel.getByRole("button", { name: "Save theme", exact: true }).click();
  await expect(generate).toBeEnabled();
  await generate.click();
  const preview = panel.getByTestId("artwork-card-face");
  const image = preview.getByRole("img", { name: "Alternate artwork for " + canonical });
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBe(180);
  const ready = panel.getByText("Generated · Ready for review", { exact: true });
  await expect(ready).toBeVisible();
  pairingInvalidated = true;
  await retry.click();
  await expect(panel.getByRole("alert")).toHaveText(pairingRequired);
  await expect(code).toHaveValue("");
  await expect(ready).toBeVisible();
  await expect(retry).toHaveCount(0);
  await code.fill(pairingCode);
  await pair.click();
  await expect(code).toHaveCount(0);
  await retry.click();
  await expect(image).toBeVisible();
  await expect(retry).toBeEnabled();
  expect(requests).toEqual([
    "/codex/authorize", "/codex/authorize", "/candidates/generate", "/candidates/" + candidate + "/retry",
    "/codex/authorize", "/candidates/" + candidate + "/retry",
  ]);
  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }));
  expect(stored.includes(pairingCode) || stored.includes(wrongCode)).toBe(false);
  expect(context.pages()).toHaveLength(1);

  provider = "openai";
  await panel.getByRole("button", { name: "Back to card row" }).click();
  await artwork.click();
  await expect(panel.getByRole("button", { name: "Generate with API credits", exact: true })).toBeVisible();
  const apiRetry = panel.getByRole("button", { name: "Retry with API credits", exact: true });
  await expect(apiRetry).toBeVisible();
  const readsBeforeApiRetry = workspaceReads;
  await apiRetry.click();
  await expect(panel.getByRole("alert")).toHaveText(apiDenial);
  await expect(panel.getByLabel("Deck theme")).toHaveCount(0);
  expect(workspaceReads).toBe(readsBeforeApiRetry);
});

test("@browser-lifecycle opens the exact saved row and carries approved artwork only by request", async ({ page, context }, info) => {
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
  await page.getByRole("button", { name: "New deck", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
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
  await expect(workspace.getByText("Save this deck version to manage artwork for its cards.")).toBeVisible();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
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
  const panel = workspace.getByTestId("deck-artwork");
  await expect(panel.locator("summary")).toBeFocused();
  await expect(panel.getByRole("heading", { name: canonical, exact: true })).toBeVisible();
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
    await panel.getByLabel("Original PNG").setInputFiles({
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
    await panel.getByLabel("Both names and all text are readable and the full frame is visible.").check();
  } else {
    await panel.getByLabel("The alternate title and canonical name are correct.").check();
  }
  await panel.getByRole("button", { name: "Approve for face", exact: true }).click();
  await expect(commanderRow.getByText("Approved artwork available")).toBeVisible();
  await expect(mountainRow.getByText("Approved artwork available")).toHaveCount(0);
  await panel.getByRole("checkbox", { name: realPortrait ? "Include " + alternate + " · complete card" : "Include " + alternate, exact: true }).check();
  await panel.getByLabel("Artwork revision name").fill(artRevisionName);
  await panel.getByRole("button", { name: "Save artwork revision", exact: true }).click();
  await panel.getByRole("button", { name: "Use this artwork revision", exact: true }).click();
  await expect(commanderRow.getByText("Selected artwork · " + artRevisionName)).toBeVisible();
  const active = (await owned(page, savedRoute + "/artwork")).body.selected_revision;
  expect(active).toMatch(/^[0-9a-f]{32}$/);
  await panel.getByRole("button", { name: "Back to card row" }).click();
  await expect(commanderArtwork).toBeFocused();
  await expect(panel).not.toHaveAttribute("open", "");

  await mountainArtwork.click();
  await expect(panel.getByRole("heading", { name: otherCard, exact: true })).toBeVisible();
  await expect(panel.getByRole("region", { name: "Selected artwork" })).toHaveCount(0);
  await expect(portrait).toHaveCount(0);
  await panel.getByRole("button", { name: "Back to card row" }).click();
  await commanderArtwork.click();
  const selected = panel.getByRole("region", { name: "Selected artwork", exact: true });
  await expect(selected.getByRole("heading", { name: alternate, exact: true })).toBeVisible();
  await expect(selected.getByTestId("artwork-card-face")).toBeVisible();
  await expect(commanderRow.getByText(canonical, { exact: true })).toBeVisible();
  expect((await owned(page, savedRoute)).body.deck).toEqual(original.body.deck);
  if (realPortrait) {
    await commanderRow.screenshot({ path: info.outputPath("saved-row-desktop.png") });
    await selected.screenshot({ path: info.outputPath("selected-alt-desktop.png") });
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
    await stale.goto("/");
    await stale.getByRole("button", { name: "Edit " + deckName, exact: true }).click();
    const staleArtwork = stale.getByRole("button", { name: "Artwork for " + canonical, exact: true });
    await expect(staleArtwork).toBeVisible();

    await panel.getByRole("button", { name: "Back to card row" }).click();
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
      await page.getByRole("button", { name: "Add one " + otherCard, exact: true }).click();
      await expect(panel).toHaveCount(0);
    } finally {
      releasePreview();
      await page.unroute(activeImage);
    }
    await expect(panel).toHaveCount(0);
    await expect(commanderArtwork).toHaveCount(0);
    await expect(workspace.getByText("Save this deck version to manage artwork for its cards.")).toBeVisible();
    const carry = workspace.getByRole("checkbox", { name: /Carry selected artwork when saving this draft/ });
    await expect(carry).toBeVisible();
    await expect(carry).not.toBeChecked();
    if (realPortrait) await workspace.locator(".deck-artwork-carry").screenshot({ path: info.outputPath("carry-option.png") });
    await carry.focus();
    await expect(carry).toBeFocused();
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
    await expect(commanderRow.getByText("Selected artwork · " + artRevisionName)).toBeVisible();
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

    await workspace.getByRole("button", { name: "Back to deck library", exact: true }).click();
    await page.getByRole("button", { name: "Edit " + deckName, exact: true }).click();
    await commanderArtwork.click();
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

    await workspace.getByLabel("Tags", { exact: true }).fill("Carry test tag");
    await expect(carry).toBeVisible();
    await expect(carry).not.toBeChecked();
    const plainSave = page.waitForResponse((response) => response.url().endsWith("/api/v1/me/decks/draft")
      && response.request().method() === "POST");
    await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
    const newest = await plainSave;
    expect(newest.ok()).toBe(true);
    expect(await newest.json()).not.toHaveProperty("artwork_carry");
    await expect(workspace.getByText("Saved draft · revision 3")).toBeVisible();
    await expect(commanderArtwork).toBeVisible();
    await expect(commanderRow.getByText("Selected artwork · " + artRevisionName)).toHaveCount(0);
    await expect(workspace.getByLabel("Tags", { exact: true })).toHaveValue("Carry test tag");
  } finally {
    await stale.close();
  }
});
