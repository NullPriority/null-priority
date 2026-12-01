import { readFile } from "node:fs/promises";
import { expect, test, type Locator, type Page } from "@playwright/test";

async function join(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("link", { name: "Decks", exact: true })).toBeVisible();
}

async function saveDraft(page: Page, workspace: Locator) {
  const response = page.waitForResponse((reply) => reply.url().endsWith("/api/v1/me/decks/draft")
    && reply.request().method() === "POST");
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  const saved = await response;
  expect(saved.ok(), await saved.text()).toBe(true);
  return (await saved.json()).deck;
}

test("@browser-lifecycle browses public drafts and saves an independent private copy", async ({ page: owner, browser, baseURL }) => {
  const viewerContext = await browser.newContext({ baseURL });
  const viewer = await viewerContext.newPage();
  try {
    for (const page of [owner, viewer]) {
      await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
      await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    }
    await join(owner, "Discovery deck publisher");
    await owner.getByRole("link", { name: "Decks", exact: true }).click();
    await owner.getByRole("link", { name: /Your decks/ }).click();
    const library = owner.getByRole("region", { name: "Saved decks", exact: true });
    const workspace = owner.getByRole("region", { name: "Deck workspace", exact: true });
    const visibility = workspace.getByRole("checkbox", { name: "List in Public decks" });
    const privateName = "Private Test Collection Deck";
    const publicName = "Goblins for Discovery Browser";
    const commander = "Krenko, Tin Street Kingpin";

    await library.getByRole("button", { name: "New deck", exact: true }).click();
    await expect(visibility).toBeChecked();
    await visibility.uncheck();
    await workspace.getByLabel("Deck name", { exact: true }).fill(privateName);
    expect((await saveDraft(owner, workspace)).public).toBe(false);
    await workspace.getByRole("button", { name: "Back to deck library", exact: true }).click();
    await library.getByRole("button", { name: "Edit " + privateName, exact: true }).click();
    await expect(visibility).toBeEnabled();
    await expect(visibility).not.toBeChecked();
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    const downloaded = owner.waitForEvent("download");
    await workspace.getByRole("button", { name: "Download Null Priority JSON" }).click();
    const exportFile = JSON.parse(await readFile(await (await downloaded).path(), "utf-8"));
    expect(exportFile.deck.name).toBe(privateName);

    await workspace.getByRole("button", { name: "Back to deck library", exact: true }).click();
    await library.getByRole("button", { name: "New deck", exact: true }).click();
    await expect(visibility).toBeChecked();
    await workspace.getByLabel("Deck name", { exact: true }).fill(publicName);
    await workspace.getByRole("button", { name: "Build from scratch", exact: true }).click();
    await workspace.getByLabel("Add to section").selectOption("commander");
    await workspace.getByRole("searchbox", { name: "Find a card" }).fill("Tin Street Kingpin");
    await workspace.getByRole("button", { name: "Add " + commander + " to Commander", exact: true }).click();
    const original = await saveDraft(owner, workspace);
    expect(original.public).toBe(true);

    await join(viewer, "Discovery deck recipient");
    const releaseSearch = Promise.withResolvers<void>();
    await viewer.route("**/api/v1/public/decks?*", async (route) => {
      await releaseSearch.promise;
      await route.continue();
    }, { times: 1 });
    await viewer.getByRole("link", { name: "Decks", exact: true }).click();
    await viewer.getByRole("link", { name: /Discover decks/ }).click();
    const results = viewer.getByRole("region", { name: "Public decks", exact: true });
    try {
      await expect(results.getByRole("status")).toHaveText("Loading public decks…");
    } finally {
      releaseSearch.resolve();
    }
    const searchbox = results.getByRole("searchbox", { name: "Deck name or commander" });
    await searchbox.fill(privateName);
    await searchbox.press("Enter");
    await expect(results.getByRole("status")).toHaveText("No public decks match your search.");
    await searchbox.fill("tin street kingpin");
    await results.getByRole("button", { name: "Search", exact: true }).click();
    await results.getByRole("link", { name: publicName, exact: true }).click();

    const detail = viewer.getByRole("region", { name: publicName, exact: true });
    await expect(detail.getByRole("region", { name: "Commander" })).toContainText(commander);
    const copyResponse = viewer.waitForResponse((reply) => new URL(reply.url()).pathname.endsWith("/" + original.id + "/copy"));
    await detail.getByRole("button", { name: "Add to Saved decks", exact: true }).click();
    const response = await copyResponse;
    expect(response.status(), await response.text()).toBe(201);
    const copy = (await response.json()).deck;
    expect(copy.id).not.toBe(original.id);
    expect(copy).toMatchObject({ public: false, draft: { revision: 1, previous_id: null } });
    await detail.getByRole("link", { name: "Go to Saved decks", exact: true }).click();
    await viewer.getByRole("button", { name: "Edit " + publicName, exact: true }).click();
    const copyWorkspace = viewer.getByRole("region", { name: "Deck workspace", exact: true });
    const copyVisibility = copyWorkspace.getByRole("checkbox", { name: "List in Public decks" });
    await expect(copyVisibility).toBeEnabled();
    await expect(copyVisibility).not.toBeChecked();
    await copyWorkspace.getByLabel("Deck name", { exact: true }).fill("Edited Discovery Copy");
    const edited = await saveDraft(viewer, copyWorkspace);
    expect(edited).toMatchObject({ public: false, draft: { revision: 2, previous_id: copy.id } });
    await expect(workspace.getByLabel("Deck name", { exact: true })).toHaveValue(publicName);

    await viewer.goto("/#/decks/" + original.id);
    await expect(detail.getByRole("button", { name: "Add to Saved decks", exact: true })).toBeEnabled();
    await visibility.uncheck();
    const hidden = await saveDraft(owner, workspace);
    expect(hidden.id).toBe(original.id);
    expect(hidden).toMatchObject({ public: false, draft: { revision: 1, previous_id: null } });
    await detail.getByRole("button", { name: "Add to Saved decks", exact: true }).click();
    await expect(viewer.getByRole("alert")).toContainText("This deck is no longer public.");
    await viewer.reload();
    await expect(viewer.getByRole("alert")).toContainText("This deck is no longer public.");
    await viewer.goto("/#/decks/owned");
    const copies = viewer.getByRole("region", { name: "Saved decks", exact: true });
    await expect(copies.getByRole("button", { name: "Edit Edited Discovery Copy", exact: true })).toBeVisible();
    await expect(copies.getByRole("button", { name: "Edit " + publicName, exact: true })).toHaveCount(0);
  } finally {
    await viewerContext.close();
  }
});

test("@browser-lifecycle follows published revisions and keeps followed room selections read-only", async ({ page: owner, browser, baseURL }) => {
  const viewerContext = await browser.newContext({ baseURL });
  const viewer = await viewerContext.newPage();
  try {
    for (const page of [owner, viewer]) {
      await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
      await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    }
    await join(owner, "Followed deck publisher");
    const initialName = "Public followers test deck";
    const latestName = "Followed public revision";
    const privateName = "Unpublished private revision";
    const workspace = owner.getByRole("region", { name: "Deck workspace", exact: true });
    const visibility = workspace.getByRole("checkbox", { name: "List in Public decks" });
    const name = workspace.getByLabel("Deck name", { exact: true });

    await owner.getByRole("link", { name: "Decks", exact: true }).click();
    await owner.getByRole("link", { name: /Create a deck/ }).click();
    await name.fill(initialName);
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    await workspace.getByLabel("Deck text or Null Priority JSON").fill(
      "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain",
    );
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    const original = await saveDraft(owner, workspace);

    await owner.goto("/#/decks/" + original.id);
    const ownDetail = owner.getByRole("region", { name: initialName, exact: true });
    await expect(ownDetail.getByText("0 followers · 0 unique viewers", { exact: true })).toBeVisible();
    await expect(ownDetail.getByRole("button", { name: "Follow", exact: true })).toHaveCount(0);
    await expect(ownDetail.getByRole("button", { name: "Add to Saved decks", exact: true })).toHaveCount(0);

    await join(viewer, "Followed deck reader");
    await viewer.goto("/#/decks/" + original.id);
    const firstDetail = viewer.getByRole("region", { name: initialName, exact: true });
    await firstDetail.getByRole("button", { name: "Follow", exact: true }).click();
    await expect(firstDetail.getByText("1 follower", { exact: true })).toBeVisible();
    await expect(firstDetail.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
    await expect(firstDetail.getByRole("button", { name: "Add to Saved decks", exact: true })).toBeVisible();
    await expect(firstDetail.getByText(/unique viewer/)).toHaveCount(0);
    await owner.reload();
    await expect(ownDetail.getByText("1 follower · 1 unique viewer", { exact: true })).toBeVisible();

    await owner.goto("/#/decks/owned");
    await owner.getByRole("button", { name: "Edit " + initialName, exact: true }).click();
    await expect(name).toHaveValue(initialName);
    await name.fill(latestName);
    const latest = await saveDraft(owner, workspace);
    expect(latest.id).not.toBe(original.id);
    await viewer.goto("/#/decks/owned");
    const followed = viewer.getByRole("region", { name: "Followed decks", exact: true });
    await expect(followed.getByText(latestName, { exact: true })).toBeVisible();
    await expect(followed.getByRole("button", { name: "Edit " + latestName, exact: true })).toHaveCount(0);
    await followed.getByRole("link", { name: "View " + latestName, exact: true }).click();
    await expect(viewer.getByRole("region", { name: latestName, exact: true })).toBeVisible();

    await viewer.goto("/#/decks/owned");
    await followed.getByRole("button", { name: `Use ${latestName} in a new table`, exact: true }).click();
    const picker = viewer.getByRole("region", { name: "Validate your deck", exact: true });
    await expect(picker.getByLabel("Select saved deck")).toHaveValue("followed:" + original.id);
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

    await name.fill(privateName);
    await visibility.uncheck();
    const hidden = await saveDraft(owner, workspace);
    expect(hidden.public).toBe(false);
    await viewer.getByRole("button", { name: "Home", exact: true }).click();
    await viewer.goto("/#/decks/owned");
    await expect(followed.getByText("Unavailable deck", { exact: true })).toBeVisible();
    await expect(followed.getByText(privateName, { exact: true })).toHaveCount(0);
    await expect(followed.getByRole("button", { name: "Unfollow unavailable deck", exact: true })).toBeVisible();
    await viewer.goto("/#/decks/" + original.id);
    const unavailable = viewer.getByRole("region", { name: "Public deck", exact: true });
    await expect(unavailable.getByText("This deck is no longer public.", { exact: true })).toBeVisible();
    await expect(unavailable.getByText(privateName, { exact: true })).toHaveCount(0);
    await unavailable.getByRole("button", { name: "Unfollow", exact: true }).click();
    await expect(unavailable.getByRole("button", { name: "Unfollow", exact: true })).toHaveCount(0);
    await viewer.goto("/#/decks/owned");
    await expect(followed).toHaveCount(0);
    await expect(viewer.getByRole("button", { name: "Edit " + latestName, exact: true })).toHaveCount(0);

    await name.fill(latestName);
    await visibility.check();
    const republished = await saveDraft(owner, workspace);
    await viewer.goto("/#/decks/" + republished.id);
    await viewer.getByRole("button", { name: "Follow", exact: true }).click();
    await expect(viewer.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
    await visibility.uncheck();
    await saveDraft(owner, workspace);
    await viewer.goto("/#/decks/owned");
    await followed.getByRole("button", { name: "Unfollow unavailable deck", exact: true }).click();
    await expect(followed).toHaveCount(0);
    await expect(viewer.getByText("Deck unfollowed.", { exact: true })).toBeVisible();
  } finally {
    await viewerContext.close();
  }
});

test("@browser-lifecycle publishes creator notes and downloads an exact public revision", async ({ page: owner, browser, baseURL }) => {
  const viewerContext = await browser.newContext({ baseURL });
  const viewer = await viewerContext.newPage();
  try {
    for (const page of [owner, viewer]) {
      await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
      await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    }
    await join(owner, "Challenge list creator");
    await owner.getByRole("link", { name: "Decks", exact: true }).click();
    await owner.getByRole("link", { name: /Create a deck/ }).click();
    const workspace = owner.getByRole("region", { name: "Deck workspace", exact: true });
    const firstTitle = "A library shelf challenge";
    const secondTitle = "Library shelf challenge updated";
    const note = "Build with cards you already own.";
    const title = workspace.getByLabel("Deck name", { exact: true });
    const visibility = workspace.getByLabel("List in Public decks", { exact: true });
    await title.fill(firstTitle);
    await visibility.uncheck();
    await workspace.getByRole("combobox", { name: "Public deck type", exact: true }).selectOption({ label: "Challenge list" });
    await workspace.getByLabel("Creator note").fill(note);
    await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
    await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
    await workspace.getByLabel("Deck text or Null Priority JSON").fill(
      "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain #private-shelf",
    );
    await workspace.getByRole("button", { name: "Review import", exact: true }).click();
    await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
    const privateDraft = await saveDraft(owner, workspace);
    expect(privateDraft.public).toBe(false);

    await join(viewer, "Challenge list reader");
    expect((await viewer.request.get("/api/v1/public/decks/" + privateDraft.id + "/export")).status()).toBe(404);
    await visibility.check();
    const published = await saveDraft(owner, workspace);
    expect(published.id).toBe(privateDraft.id);
    await viewer.getByRole("link", { name: "Decks", exact: true }).click();
    await viewer.getByRole("link", { name: /Discover decks/ }).click();
    const row = viewer.getByRole("region", { name: "Public decks", exact: true })
      .getByRole("listitem").filter({ hasText: firstTitle });
    await expect(row.getByText("Challenge list", { exact: true })).toBeVisible();
    await row.getByRole("link", { name: firstTitle, exact: true }).click();

    const detail = viewer.getByRole("region", { name: firstTitle, exact: true });
    const clock = detail.locator("time");
    await expect(clock).toContainText("UTC");
    await expect(detail.getByRole("region", { name: "Creator notes" })).toContainText(note);
    const firstTimestamp = await clock.getAttribute("datetime");
    const downloading = viewer.waitForEvent("download");
    await detail.getByRole("button", { name: "Download this revision", exact: true }).click();
    const downloaded = await downloading;
    const bytes = await readFile(await downloaded.path());
    const envelope = JSON.parse(bytes.toString("utf-8"));
    expect(downloaded.suggestedFilename()).toBe("null-priority-deck-" + published.id + ".json");
    expect(envelope.revision).toEqual({ id: published.id, saved_at: firstTimestamp });
    expect(envelope.deck.entries.find((entry: { name: string }) => entry.name === "Mountain")).toMatchObject({ tags: [] });
    expect(envelope.deck).not.toHaveProperty("publication");

    await detail.getByRole("button", { name: "Follow", exact: true }).click();
    await expect(detail.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
    await title.fill(secondTitle);
    const updated = await saveDraft(owner, workspace);
    expect(updated.id).not.toBe(published.id);
    expect(updated.publication).toEqual({ kind: "challenge", note });

    const stale = viewer.waitForResponse((response) =>
      response.url().endsWith("/" + published.id + "/export"));
    await detail.getByRole("button", { name: "Download this revision", exact: true }).click();
    expect((await stale).status()).toBe(404);
    await expect(detail.getByRole("alert")).toContainText("This deck revision is no longer public.");

    await viewer.goto("/#/decks/owned");
    const followed = viewer.getByRole("region", { name: "Followed decks", exact: true });
    await followed.getByRole("link", { name: "View " + secondTitle, exact: true }).click();
    const latest = viewer.getByRole("region", { name: secondTitle, exact: true });
    await expect(latest.locator("time")).toContainText("UTC");
    expect(await latest.locator("time").getAttribute("datetime")).not.toBe(firstTimestamp);
    await expect(latest.getByRole("region", { name: "Creator notes" })).toContainText(note);

    await viewer.goto("/#/decks/owned");
    await viewer.getByRole("link", { name: "Decks", exact: true }).click();
    await viewer.getByRole("link", { name: /Create a deck/ }).click();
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
    await expect(imported.getByRole("combobox", { name: "Public deck type", exact: true })).toHaveValue("");
  } finally {
    await viewerContext.close();
  }
});
