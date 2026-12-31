import { Duplex, PDFDocument, PrintScaling } from "pdf-lib";
import { readFile } from "node:fs/promises";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { abortDeckEditorMedia } from "./support/deckEditorMocks.ts";

async function join(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("link", { name: "Decks", exact: true })).toBeVisible();
}

async function showFollowed(page: Page) {
  const rail = page.getByRole("complementary", { name: "Your decks" });
  await rail.getByRole("button", { name: "Followed", exact: true }).click();
  return rail;
}

async function saveDraft(page: Page, workspace: Locator, visibility?: "public" | "private") {
  const response = page.waitForResponse((reply) => reply.url().endsWith("/api/v1/me/decks/draft")
    && reply.request().method() === "POST");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  if (visibility) await page.getByRole("button", { name: "Save as " + visibility, exact: true }).click();
  const saved = await response;
  expect(saved.ok(), await saved.text()).toBe(true);
  return (await saved.json()).deck;
}

test("@browser-lifecycle browses public drafts and saves an independent private copy", async ({ page: owner, browser, baseURL }) => {
  const viewerContext = await browser.newContext({ baseURL });
  const viewer = await viewerContext.newPage();
  try {
    for (const page of [owner, viewer]) {
      await abortDeckEditorMedia(page);
    }
    await join(owner, "Discovery deck publisher");
    await owner.getByRole("link", { name: "Decks", exact: true }).click();
    const library = owner.getByRole("complementary", { name: "Your decks", exact: true });
    const workspace = owner.getByRole("region", { name: "Deck workspace", exact: true });
    const visibility = workspace.getByRole("checkbox", { name: "List in Public decks" });
    const privateName = "Private Test Collection Deck";
    const publicName = "Goblins for Discovery Browser";
    const commander = "Krenko, Tin Street Kingpin";

    await library.getByRole("link", { name: "New deck", exact: true }).click();
    await expect(visibility).toBeChecked();
    await visibility.uncheck();
    await workspace.getByLabel("Deck name", { exact: true }).fill(privateName);
    expect((await saveDraft(owner, workspace, "private")).public).toBe(false);
    await workspace.getByRole("link", { name: "Back to Your decks", exact: true }).click();
    await library.getByRole("link", { name: new RegExp(privateName) }).click();
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await expect(visibility).toBeEnabled();
    await expect(visibility).not.toBeChecked();
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    const downloaded = owner.waitForEvent("download");
    await workspace.getByRole("link", { name: "Share & export" }).click();
    await workspace.getByRole("button", { name: "Download Null Priority JSON" }).click();
    const exportFile = JSON.parse(await readFile(await (await downloaded).path(), "utf-8"));
    expect(exportFile.deck.name).toBe(privateName);

    await workspace.getByRole("link", { name: "Back to Your decks", exact: true }).click();
    await library.getByRole("link", { name: "New deck", exact: true }).click();
    await expect(visibility).toBeChecked();
    await workspace.getByLabel("Deck name", { exact: true }).fill(publicName);
    await workspace.getByRole("button", { name: "Build from scratch", exact: true }).click();
    await workspace.getByLabel("Add to section").selectOption("commander");
    await workspace.getByRole("searchbox", { name: "Find a card" }).fill("Tin Street Kingpin");
    await workspace.getByRole("button", { name: "Add " + commander + " to Commander", exact: true }).click();
    const original = await saveDraft(owner, workspace, "public");
    expect(original.public).toBe(true);
    await owner.goto("/#/decks/" + original.id);
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await expect(workspace.getByLabel("Deck name", { exact: true })).toHaveValue(publicName);
    await expect(workspace.getByLabel("Deck name", { exact: true })).toBeEnabled();
    await expect(owner.getByText("Public deck · Read-only", { exact: true })).toHaveCount(0);

    await join(viewer, "Discovery deck recipient");
    const releaseSearch = Promise.withResolvers<void>();
    await viewer.route("**/api/v1/public/decks?*", async (route) => {
      await releaseSearch.promise;
      await route.continue();
    }, { times: 1 });
    await viewer.getByRole("link", { name: "Decks", exact: true }).click();
    const results = viewer.getByRole("complementary", { name: "Discover", exact: true });
    try {
      await expect(results.getByRole("status")).toHaveText("Loading public decks…");
    } finally {
      releaseSearch.resolve();
    }
    const searchbox = results.getByRole("searchbox", { name: "Name or commander" });
    await searchbox.fill(privateName);
    await searchbox.press("Enter");
    await expect(results.getByRole("status")).toHaveText("No decks match your filters.");
    await searchbox.fill("tin street kingpin");
    await searchbox.press("Enter");
    await results.getByRole("link", { name: new RegExp(publicName) }).click();

    const detail = viewer.getByRole("region", { name: publicName, exact: true });
    const visual = detail.getByRole("region", { name: "Visual deck editor" });
    await expect(visual.getByRole("list", { name: "Deck entries" })).toContainText(commander);
    await expect(detail.getByText("Commander · Public deck · Read-only", { exact: true })).toBeVisible();
    await expect(viewer).toHaveURL(owner.url());
    const unauthorizedStatus = await viewer.evaluate(async (id) => {
      const response = await fetch("/api/v1/me/decks/" + id + "?workspace=true", {
        headers: { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab") ?? "" },
      });
      return response.status;
    }, original.id);
    expect(unauthorizedStatus).toBe(404);
    await expect(visual.getByLabel("Quantity", { exact: true })).toHaveCount(0);
    const copyResponse = viewer.waitForResponse((reply) => new URL(reply.url()).pathname.endsWith("/" + original.id + "/copy"));
    await detail.getByRole("button", { name: "Add to Saved decks", exact: true }).click();
    const response = await copyResponse;
    expect(response.status(), await response.text()).toBe(201);
    const copy = (await response.json()).deck;
    expect(copy.id).not.toBe(original.id);
    expect(copy).toMatchObject({ public: false, draft: { revision: 1, previous_id: null } });
    await expect(viewer).toHaveURL(new RegExp("/decks/" + copy.id + "$"));
    const copyWorkspace = viewer.getByRole("region", { name: "Deck workspace", exact: true });
    const copyVisibility = copyWorkspace.getByRole("checkbox", { name: "List in Public decks" });
    await expect(copyWorkspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await expect(copyVisibility).toBeEnabled();
    await expect(copyVisibility).not.toBeChecked();
    await copyWorkspace.getByLabel("Deck name", { exact: true }).fill("Edited Discovery Copy");
    const edited = await saveDraft(viewer, copyWorkspace);
    expect(edited).toMatchObject({ public: false, draft: { revision: 2, previous_id: copy.id } });
    await expect(workspace.getByLabel("Deck name", { exact: true })).toHaveValue(publicName);

    await viewer.goto("/#/decks/" + original.id);
    await expect(detail.getByRole("button", { name: "Add to Saved decks", exact: true })).toBeEnabled();
    await visibility.uncheck();
    const hidden = await saveDraft(owner, workspace, "private");
    expect(hidden.id).toBe(original.id);
    expect(hidden).toMatchObject({ public: false, draft: { revision: 1, previous_id: null } });
    await detail.getByRole("button", { name: "Add to Saved decks", exact: true }).click();
    await expect(viewer.getByRole("alert")).toContainText("This deck is no longer public.");
    await viewer.reload();
    await expect(viewer.getByRole("alert")).toContainText("This deck is no longer public.");
    await viewer.goto("/#/decks/owned");
    const copies = viewer.getByRole("complementary", { name: "Your decks", exact: true });
    await expect(copies.getByRole("link", { name: /Edited Discovery Copy/ })).toBeVisible();
    await expect(copies.getByRole("link", { name: new RegExp(publicName) })).toHaveCount(0);
  } finally {
    await viewerContext.close();
  }
});

test("@browser-lifecycle follows published revisions and keeps followed room selections read-only", async ({ page: owner, browser, baseURL }) => {
  const viewerContext = await browser.newContext({ baseURL });
  const viewer = await viewerContext.newPage();
  try {
    for (const page of [owner, viewer]) {
      await abortDeckEditorMedia(page);
    }
    await join(owner, "Followed deck publisher");
    const initialName = "Public followers test deck";
    const latestName = "Followed public revision";
    const privateName = "Unpublished private revision";
    const workspace = owner.getByRole("region", { name: "Deck workspace", exact: true });
    const visibility = workspace.getByRole("checkbox", { name: "List in Public decks" });
    const name = workspace.getByLabel("Deck name", { exact: true });

    await owner.getByRole("link", { name: "Decks", exact: true }).click();
    await name.fill(initialName);
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    await workspace.getByLabel("Deck text or Null Priority JSON").fill(
      "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain",
    );
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    const original = await saveDraft(owner, workspace, "public");

    await owner.goto("/#/decks/" + original.id);
    const ownDetail = owner.getByRole("region", { name: "Deck workspace", exact: true });
    await expect(name).toHaveValue(initialName);
    const activity = ownDetail.getByRole("list", { name: "Deck activity" });
    await expect(activity.getByRole("listitem")).toHaveText(["0 likes", "0 followers", "0 unique viewers"]);
    await expect(ownDetail.getByRole("button", { name: "Follow", exact: true })).toHaveCount(0);
    await expect(ownDetail.getByRole("button", { name: "Add to Saved decks", exact: true })).toHaveCount(0);

    await join(viewer, "Followed deck reader");
    await viewer.goto("/#/decks/" + original.id);
    const firstDetail = viewer.getByRole("region", { name: initialName, exact: true });
    await firstDetail.getByRole("button", { name: "Follow", exact: true }).click();
    await expect(firstDetail.getByText("1 follower · 1 like", { exact: true })).toBeVisible();
    await expect(firstDetail.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
    await expect(firstDetail.getByRole("button", { name: "Add to Saved decks", exact: true })).toBeVisible();
    await expect(firstDetail.getByText(/unique viewer/)).toHaveCount(0);
    await owner.reload();
    await expect(activity.getByRole("listitem")).toHaveText(["1 like", "1 follower", "1 unique viewer"]);

    await owner.goto("/#/decks/owned");
    await owner.getByRole("complementary", { name: "Your decks" }).getByRole("link", { name: new RegExp(initialName) }).click();
    await expect(name).toHaveValue(initialName);
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await name.fill(latestName);
    const latest = await saveDraft(owner, workspace);
    expect(latest.id).not.toBe(original.id);
    await viewer.goto("/#/decks/owned");
    const followed = await showFollowed(viewer);
    await expect(followed.getByText(latestName, { exact: true })).toBeVisible();
    await expect(followed.getByRole("button", { name: "Edit " + latestName, exact: true })).toHaveCount(0);
    await followed.getByRole("link", { name: new RegExp(latestName) }).click();
    const latestDetail = viewer.getByRole("region", { name: latestName, exact: true });
    await expect(latestDetail).toBeVisible();
    const revision = viewer.getByRole("combobox", { name: "Deck revision", exact: true });
    await expect(revision).toHaveValue(latest.id);
    await revision.selectOption(original.id);
    await expect(firstDetail.getByRole("button", { name: "Add to Saved decks", exact: true })).toBeEnabled();
    await expect(firstDetail.getByRole("button", { name: "Play followed deck", exact: true })).toHaveCount(0);
    await revision.selectOption(latest.id);

    await viewer.getByRole("region", { name: latestName, exact: true })
      .getByRole("button", { name: "Play followed deck", exact: true }).click();
    const picker = viewer.getByRole("region", { name: "Validate your deck", exact: true });
    await expect(picker.getByLabel("Select followed deck")).toHaveValue("followed:" + original.id);
    await expect(picker.getByText("Followed deck · read-only", { exact: true })).toBeVisible();
    await expect(picker.getByRole("button", { name: "Edit saved list", exact: true })).toHaveCount(0);
    const submitted = viewer.waitForResponse((reply) =>
      reply.request().method() === "PUT" && /\/api\/v1\/rooms\/[^/]+\/deck$/.test(new URL(reply.url()).pathname));
    await viewer.getByTestId("submit-deck").click();
    const submittedResponse = await submitted;
    expect(submittedResponse.ok(), await submittedResponse.text()).toBe(true);
    const submission = await submittedResponse.json();
    expect(submission.deck.name).toBe(latestName);
    expect(submittedResponse.request().postDataJSON()).toMatchObject({ followed_deck_id: original.id, saved_deck_id: null });
    await viewer.getByRole("button", { name: "Change deck", exact: true }).click();
    await expect(picker.getByLabel("Select saved deck")).toHaveValue("");
    await expect(picker.getByRole("button", { name: "Edit saved list", exact: true })).toHaveCount(0);

    // Following adds a like for the same public lineage, not a copy of the deck.
    await picker.getByRole("button", { name: "Liked 1" }).click();
    await picker.getByLabel("Select liked deck").selectOption("liked:" + original.id);
    await expect(picker.getByText("Liked deck · read-only", { exact: true })).toBeVisible();
    const likedRequest = viewer.waitForResponse((reply) =>
      reply.request().method() === "PUT" && /\/api\/v1\/rooms\/[^/]+\/deck$/.test(new URL(reply.url()).pathname));
    await viewer.getByTestId("submit-deck").click();
    const likedResponse = await likedRequest;
    expect(likedResponse.ok(), await likedResponse.text()).toBe(true);
    expect((await likedResponse.json()).deck.name).toBe(latestName);
    expect(likedResponse.request().postDataJSON()).toMatchObject({ liked_deck_id: original.id, saved_deck_id: null });
    await viewer.getByRole("button", { name: "Change deck", exact: true }).click();
    await expect(picker.getByLabel("Select saved deck")).toHaveValue("");
    await expect(picker.getByRole("button", { name: "Edit saved list", exact: true })).toHaveCount(0);

    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await name.fill(privateName);
    await visibility.uncheck();
    const hidden = await saveDraft(owner, workspace, "private");
    expect(hidden.public).toBe(false);
    await viewer.getByRole("button", { name: "Home", exact: true }).click();
    await viewer.goto("/#/decks/owned");
    await showFollowed(viewer);
    await expect(followed.getByText("This followed deck is no longer public.", { exact: true })).toBeVisible();
    await expect(followed.getByText(privateName, { exact: true })).toHaveCount(0);
    await expect(followed.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
    await viewer.goto("/#/decks/" + original.id);
    const unavailable = viewer.getByRole("region", { name: "Public deck", exact: true });
    await expect(unavailable.getByText("This deck is no longer public.", { exact: true })).toBeVisible();
    await expect(unavailable.getByText(privateName, { exact: true })).toHaveCount(0);
    await unavailable.getByRole("button", { name: "Unfollow", exact: true }).click();
    await expect(unavailable.getByRole("button", { name: "Unfollow", exact: true })).toHaveCount(0);
    await viewer.goto("/#/decks/owned");
    await expect(followed.getByText("You aren’t following any decks yet.")).toBeVisible();
    await expect(viewer.getByRole("button", { name: "Edit " + latestName, exact: true })).toHaveCount(0);

    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await name.fill(latestName);
    await visibility.check();
    const republished = await saveDraft(owner, workspace, "public");
    await viewer.goto("/#/decks/" + republished.id);
    await viewer.getByRole("button", { name: "Follow", exact: true }).click();
    await expect(viewer.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await visibility.uncheck();
    await saveDraft(owner, workspace, "private");
    await viewer.goto("/#/decks/owned");
    await followed.getByRole("button", { name: "Unfollow", exact: true }).click();
    await expect(followed.getByRole("button", { name: "Unfollow", exact: true })).toHaveCount(0);
    await expect(followed.getByText("Deck unfollowed.", { exact: true })).toBeVisible();
  } finally {
    await viewerContext.close();
  }
});

test("@browser-lifecycle publishes creator notes and downloads an exact public revision", async ({ page: owner, browser, baseURL }) => {
  const viewerContext = await browser.newContext({ baseURL });
  const viewer = await viewerContext.newPage();
  await viewer.route("**/api/v1/me/deck-editor/tokens", (route) => route.fulfill({ json: {
    tokens: [{ oracle_id: "12345678-1234-1234-1234-123456789abc", name: "Goblin", sources: ["Krenko, Tin Street Kingpin"],
      card: { cid: "12345678", mana_value: 0, mana_cost: "", type_line: "Token Creature — Goblin" },
      faces: [{ name: "Goblin", type_line: "Token Creature — Goblin", colors: ["R"], oracle_text: "", power: "1", toughness: "1" }],
    }], unresolved: [],
  } }));
  const submitted: number[] = [];
  let continued = false;
  await viewer.route("**/api/v1/local-print", (route) => route.fulfill({ json: { printer: "Fixture ET-8550" } }));
  await viewer.route("**/api/v1/local-print/authorize", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ sheets: 14, paper: "a4", layout: "2x4" });
    expect(submitted).toEqual([]);
    await route.fulfill({ json: { token: "fixture-local-print-permission", printer: "Fixture ET-8550" } });
  });
  await viewer.route("**/api/v1/local-print/side", async (route) => {
    const { ["x-print-token"]: token, ["x-print-page"]: page } = route.request().headers();
    expect(token).toBe("fixture-local-print-permission");
    const pdf = await PDFDocument.load(route.request().postDataBuffer()!);
    expect(pdf.getPageCount()).toBe(1);
    expect(pdf.catalog.getViewerPreferences()?.getDuplex()).toBe(Duplex.Simplex);
    expect(pdf.getPage(0).getWidth()).toBeCloseTo(210 * 72 / 25.4);
    submitted.push(Number(page));
    await route.fulfill({ json: { next_page: Number(page) + 1, submitted: Number(page) } });
  });
  await viewer.route("**/api/v1/local-print/continue", async (route) => {
    expect(submitted).toEqual([1, 2]);
    continued = true;
    await route.fulfill({ json: { next_page: 3 } });
  });

  try {
    for (const page of [owner, viewer]) {
      await abortDeckEditorMedia(page);
    }
    await join(owner, "Challenge list creator");
    await owner.getByRole("link", { name: "Decks", exact: true }).click();
    const workspace = owner.getByRole("region", { name: "Deck workspace", exact: true });
    const firstTitle = "A library shelf challenge";
    const secondTitle = "Library shelf challenge updated";
    const note = "Build with cards you already own.";
    const title = workspace.getByLabel("Deck name", { exact: true });
    const visibility = workspace.getByLabel("List in Public decks", { exact: true });
    await title.fill(firstTitle);
    await visibility.uncheck();
    await workspace.getByRole("combobox", { name: "Discover label", exact: true }).selectOption({ label: "Challenge list" });
    await workspace.getByLabel("Creator note").fill(note);
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    await workspace.getByLabel("Deck text or Null Priority JSON").fill(
      "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain #private-shelf",
    );
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    const privateDraft = await saveDraft(owner, workspace, "private");
    expect(privateDraft.public).toBe(false);

    await join(viewer, "Challenge list reader");
    expect((await viewer.request.get("/api/v1/public/decks/" + privateDraft.id + "/export")).status()).toBe(404);
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await visibility.check();
    const published = await saveDraft(owner, workspace, "public");
    expect(published.id).toBe(privateDraft.id);
    await viewer.getByRole("link", { name: "Decks", exact: true }).click();
    const row = viewer.getByRole("complementary", { name: "Discover", exact: true })
      .getByRole("listitem").filter({ hasText: firstTitle });
    await expect(row.getByText("Challenge list", { exact: true })).toBeVisible();
    await row.getByRole("link", { name: new RegExp(firstTitle) }).click();

    const detail = viewer.getByRole("region", { name: firstTitle, exact: true });
    const clock = detail.locator("time");
    await expect(clock).toContainText("UTC");
    await expect(detail.getByRole("region", { name: "Creator notes" })).toContainText(note);
    const firstTimestamp = await clock.getAttribute("datetime");
    const downloading = viewer.waitForEvent("download");
    await detail.locator(".deck-export > summary").click();
    await detail.getByRole("button", { name: "Download deck file", exact: true }).click();
    const downloaded = await downloading;
    const bytes = await readFile(await downloaded.path());
    const envelope = JSON.parse(bytes.toString("utf-8"));
    expect(downloaded.suggestedFilename()).toBe("null-priority-deck-" + published.id + ".json");
    expect(envelope.revision).toEqual({ id: published.id, saved_at: firstTimestamp });
    expect(envelope.deck.entries.find((entry: { name: string }) => entry.name === "Mountain")).toMatchObject({ tags: [] });
    expect(envelope.deck).not.toHaveProperty("publication");

    const tinyPng = Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aR90AAAAASUVORK5CYII=", "base64",
    );
    const fullSizes = new Set<string>();
    await viewer.route("**/api/v1/cards/**/image?**", async (route) => {
      const url = new URL(route.request().url());
      if (url.searchParams.get("size") === "png" && !url.searchParams.has("preview")) {
        fullSizes.add(url.pathname);
      }
      await route.fulfill({ contentType: "image/png", body: tinyPng });
    });
    await detail.getByRole("button", { name: "Export PDF", exact: true }).click();
    const print = viewer.getByRole("dialog", { name: "Export print PDF" });
    await print.getByLabel("Card back").selectOption("custom");
    const back = Buffer.from(await viewer.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 126;
      canvas.height = 176;
      const ink = canvas.getContext("2d")!;
      ink.fillStyle = "#21493b";
      ink.fillRect(0, 0, canvas.width, canvas.height);
      return canvas.toDataURL().split(",")[1];
    }), "base64");
    await print.locator("input[type=file]").setInputFiles({ name: "print-back.png", mimeType: "image/png", buffer: back });
    await expect(print.locator("select").last()).toHaveValue("stretch");
    await print.getByText("Token copies · 8 open on last sheet", { exact: true }).click();
    await print.getByRole("spinbutton", { name: /Goblin/ }).fill("8", { timeout: 10_000 });
    await expect(print.getByText("Token copies · 0 open on last sheet", { exact: true })).toBeVisible();
    await expect(print.getByText("108 cards · 12 sheets · 24 PDF pages", { exact: true })).toBeVisible();
    await print.getByLabel("Sheet layout").selectOption("2x4");
    await expect(print.getByRole("img", { name: /2 columns and 4 rows/ })).toBeVisible();
    await expect(print.getByText("108 cards · 14 sheets · 28 PDF pages")).toBeVisible();
    await expect(print.getByText("Token copies · 4 open on last sheet")).toBeVisible();
    await print.getByLabel("Bleed per edge").fill("3.1");
    await expect(print.getByRole("button", { name: "Download PDF" })).toBeDisabled();
    await expect(print.getByRole("button", { name: "Direct print with manual flip" })).toBeDisabled();
    await print.getByLabel("Bleed per edge").fill("2");
    await print.getByLabel("Bleed fill").selectOption("black");
    await print.getByRole("checkbox", { name: "First sheet only" }).check();
    await expect(print.getByText("8 cards · 1 sheet · 2 PDF pages")).toBeVisible();
    const downloadingPdf = viewer.waitForEvent("download");
    await print.getByRole("button", { name: "Download PDF", exact: true }).click();
    const downloadedPdf = await downloadingPdf;
    const pdf = await PDFDocument.load(await readFile(await downloadedPdf.path()));
    expect(downloadedPdf.suggestedFilename()).toMatch(/-first-sheet\.pdf$/);
    expect(pdf.getPages().map((page) => page.getSize())).toEqual([{ width: 612, height: 792 }, { width: 612, height: 792 }]);
    expect(pdf.catalog.getViewerPreferences()?.getPrintScaling()).toBe(PrintScaling.None);
    expect(pdf.catalog.getViewerPreferences()?.getDuplex()).toBe(Duplex.Simplex);
    expect(fullSizes.size).toBe(2);
    await print.getByLabel("Paper").selectOption("a4");
    await print.getByRole("button", { name: "Direct print with manual flip", exact: true }).click();
    await print.getByRole("button", { name: "Allow direct printing for this deck" }).click();
    await expect(print.getByRole("button", { name: "Print test front", exact: true })).toBeVisible();
    expect(submitted).toEqual([]);
    await print.getByRole("button", { name: "Print test front", exact: true }).click();
    await print.getByRole("button", { name: "Print test back", exact: true }).click();
    await expect(print.getByRole("button", { name: "Test sheet is aligned", exact: true })).toBeVisible();
    await expect(print.getByRole("button", { name: "Print sheet 2 front", exact: true })).toHaveCount(0);
    expect(submitted).toEqual([1, 2]);
    await print.getByRole("button", { name: "Test sheet is aligned", exact: true }).click();
    await print.getByRole("button", { name: "Print sheet 2 front", exact: true }).click();
    await expect(print.getByRole("button", { name: "Print sheet 2 back", exact: true })).toBeVisible();
    expect(continued).toBe(true);
    expect(submitted).toEqual([1, 2, 3]);
    await print.getByRole("button", { name: "End print session", exact: true }).click();
    await print.getByRole("button", { name: "Close", exact: true }).click();

    await detail.getByRole("button", { name: "Follow", exact: true }).click();
    await expect(detail.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
    await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
    await title.fill(secondTitle);
    const updated = await saveDraft(owner, workspace);
    expect(updated.id).not.toBe(published.id);
    expect(updated.publication).toEqual({ kind: "challenge", note });

    const stale = viewer.waitForResponse((response) =>
      response.url().endsWith("/" + published.id + "/export"));
    await detail.getByRole("button", { name: "Download deck file", exact: true }).click();
    expect((await stale).status()).toBe(404);
    await expect(detail.getByRole("alert")).toContainText("This deck revision is no longer public.");

    await viewer.goto("/#/decks/owned");
    const followed = await showFollowed(viewer);
    await followed.getByRole("link", { name: new RegExp(secondTitle) }).click();
    const latest = viewer.getByRole("region", { name: secondTitle, exact: true });
    await expect(latest.locator("time")).toContainText("UTC");
    expect(await latest.locator("time").getAttribute("datetime")).not.toBe(firstTimestamp);
    await expect(latest.getByRole("region", { name: "Creator notes" })).toContainText(note);

    await viewer.goto("/#/decks/owned");
    await viewer.getByRole("complementary", { name: "Your decks" }).getByRole("link", { name: "New deck" }).click();
    const imported = viewer.getByRole("region", { name: "Deck workspace", exact: true });
    await imported.getByRole("button", { name: "Text and import", exact: true }).click();
    await imported.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    await imported.getByLabel("Open text or JSON file").setInputFiles({
      name: downloaded.suggestedFilename(), mimeType: "application/json", buffer: bytes,
    });
    await imported.getByRole("button", { name: "Review import", exact: true }).click();
    await expect(imported.getByText("100 cards to import", { exact: true })).toBeVisible();
    await imported.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    await expect(imported.getByLabel("Deck name", { exact: true })).toHaveValue(firstTitle);
    await expect(imported.getByRole("combobox", { name: "Discover label", exact: true })).toHaveValue("");
  } finally {
    await viewerContext.close();
  }
});

test("@browser-lifecycle likes remain independent of follows and rank discovery", async ({page: owner, browser, baseURL}) => {
  const context = await browser.newContext({baseURL});
  try {
    const viewer = await context.newPage();
    await join(owner, "Likes publisher");
    await owner.getByRole("link", {name:"Decks", exact:true}).click();
    const workspace = owner.getByRole("region", {name: "Deck workspace", exact:true});
    const name = "Likes test collection";
    await workspace.getByLabel("Deck name", {exact:true}).fill(name);
    const draft = await saveDraft(owner, workspace, "public");
    await viewer.goto("/tabletop");
    await viewer.getByTestId("display-name").fill("Likes reader");
    await viewer.getByTestId("create-guest").click();
    await expect(viewer.getByRole("link", {name:"Decks", exact:true})).toBeVisible();
    await viewer.goto("/tabletop#/decks/" + draft.id);
    const detail = viewer.getByRole("region", {name, exact:true});
    const action = (label: string) => detail.getByRole("button", {name:label, exact:true});
    await action("Follow").click();
    await expect(action("Unlike")).toBeVisible();
    await action("Unlike").click();
    await expect(action("Unfollow")).toBeEnabled();
    await expect(action("Like")).toBeVisible();
    await action("Like").click();
    await action("Unfollow").click();
    await expect(action("Play liked deck")).toBeVisible();
    await viewer.getByRole("link", {name:"Decks", exact:true}).click();
    const rail = viewer.getByRole("complementary", {name:"Your decks"});
    await rail.getByRole("button", {name:"Liked", exact:true}).click();
    await expect(rail.getByRole("link", {name:new RegExp(name)})).toBeVisible();
    await rail.getByRole("button", {name:"Followed", exact:true}).click();
    await expect(rail.getByRole("link", {name:new RegExp(name)})).toHaveCount(0);
    await rail.getByRole("button", {name:"Discover", exact:true}).click();
    const sorted = viewer.waitForResponse(r => r.url().includes("most_liked=true"), {timeout:15000});
    await viewer.getByRole("combobox", {name:"Sort by", exact:true}).selectOption("likes");
    expect((await sorted).ok()).toBeTruthy();
    await expect(viewer.getByRole("link", {name:new RegExp(name)})).toContainText("1 like");
  } finally {
    await context.close();
  }
});
